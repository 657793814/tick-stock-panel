"""趋势研判 + 智能选股后端扩展。

- ``/api/trend/analysis``   单只标的的趋势分、五档状态、历史同状态概率分布（只读, 可缓存）
- ``/api/trend/interpret``  基于上述结果的 AI 流式解读（NDJSON, 与个股分析同一协议）
- ``/api/recommend/list``   全市场快照 → 进攻 / 稳健 / 观察三组榜单

沿用参考数据扩展的编排方式: 计算在 ``services.trend`` / ``services.recommend``,
这里只做参数校验、数据装配与响应; 不改 ``app/main.py``。
"""
from __future__ import annotations

import logging
import time
from datetime import date, timedelta

import polars as pl
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from app.extensions import BACKEND_EXTENSION_API_VERSION, BackendExtensionRegistrar
from app.market_time import cn_today
from app.services import recommend as recommend_service
from app.services import reference_sync
from app.services import trend as trend_service
from app.services.ndjson_heartbeat import with_heartbeat

EXTENSION_ID = "official.smart_picks"
EXTENSION_API_VERSION = BACKEND_EXTENSION_API_VERSION

logger = logging.getLogger(__name__)

# 榜单是全市场快照计算, 同一交易日内结果稳定; 120s 缓存挡住页面反复刷新。
_BOARD_TTL_SECONDS = 120.0
_BOARD_CACHE: dict[str, object] = {"key": None, "at": 0.0, "data": None}

_MAX_TREND_DAYS = 1500
_MIN_TREND_DAYS = 180


def _clean_symbol(value: str) -> str:
    symbol = (value or "").strip().upper()
    if not symbol or len(symbol) > 16:
        raise HTTPException(status_code=400, detail="非法的标的代码")
    return symbol


def _asset_type(repo, symbol: str) -> str:
    try:
        return repo.resolve_asset_type(symbol) or "stock"
    except Exception:  # noqa: BLE001 — 维表缺失时按股票处理, 由取数结果兜底
        return "stock"


def _load_daily(request: Request, symbol: str, days: int) -> tuple[pl.DataFrame, str, str | None]:
    repo = request.app.state.repo
    asset_type = _asset_type(repo, symbol)
    end = cn_today()
    start = end - timedelta(days=days)
    frame = pl.DataFrame()
    # 优先用进程内 enriched 历史缓存(300 天, 与回测/选股同源): 单只过滤是内存操作,
    # 冷启动后首个请求也不会去扫 289 个分区。缓存不覆盖时再走通用取数。
    if asset_type == "stock":
        cache_start = max(start, end - timedelta(days=320))
        try:
            cached = repo.get_enriched_range(cache_start, end, symbols=[symbol])
        except Exception:  # noqa: BLE001 — 缓存只是加速, 失败照常走通用路径
            cached = None
        if cached is not None and not cached.is_empty():
            frame = cached
    if frame.is_empty():
        frame = repo.get_daily_asset(asset_type, symbol, start, end)
    name = None
    try:
        names = repo.get_name_map([symbol]) or {}
        name = names.get(symbol)
    except Exception:  # noqa: BLE001
        name = None
    return frame, asset_type, name


def _analyze(request: Request, symbol: str, days: int) -> dict:
    frame, asset_type, name = _load_daily(request, symbol, days)
    if frame.is_empty():
        raise HTTPException(
            status_code=503,
            detail=f"标的 {symbol} 没有日 K 数据, 请先同步行情后再做趋势研判",
        )
    result = trend_service.analyze_frame(frame, symbol, name=name)
    result["asset_type"] = asset_type
    return result


def _snapshot(request: Request) -> tuple[pl.DataFrame, date]:
    """取最新交易日全市场快照。

    走 ScreenerService 的取数路径(与 /api/screener/market-snapshot 同源), 而不是
    repo.get_enriched_latest: 后者在后台预热期间会刻意返回空表, 而选股页此刻
    仍应可用。
    """
    from app.services.screener import ScreenerService

    repo = request.app.state.repo
    svc = ScreenerService(repo, asset_type="stock", market="cn")
    as_of = svc.latest_date()
    if not as_of:
        raise HTTPException(status_code=503, detail="没有可用的全市场日线快照, 请先同步行情")
    frame = svc._load_enriched_for_date(as_of)
    if frame.is_empty():
        raise HTTPException(status_code=503, detail="没有可用的全市场日线快照, 请先同步行情")
    if "market_cap" not in frame.columns and "total_shares" in frame.columns:
        frame = frame.with_columns(
            (pl.col("close") * pl.col("total_shares")).alias("market_cap")
        )
    return frame, as_of


def setup(registrar: BackendExtensionRegistrar) -> None:
    trend_router = APIRouter(prefix="/api/trend", tags=["trend"])
    pick_router = APIRouter(prefix="/api/recommend", tags=["recommend"])

    def _days(value: int) -> int:
        return max(_MIN_TREND_DAYS, min(int(value), _MAX_TREND_DAYS))

    @trend_router.get("/analysis")
    def trend_analysis(
        request: Request,
        symbol: str = Query(..., description="标的代码, 如 600519.SH"),
        days: int = Query(730, description="回看的自然日数, 用于历史样本统计"),
    ) -> dict:
        return _analyze(request, _clean_symbol(symbol), _days(days))

    @trend_router.get("/interpret")
    def trend_interpret(
        request: Request,
        symbol: str = Query(..., description="标的代码"),
        days: int = Query(730),
    ) -> StreamingResponse:
        """AI 解读趋势结论。与 /api/stock-analysis/analyze 同协议: 每行一个 JSON。"""
        result = _analyze(request, _clean_symbol(symbol), _days(days))

        async def stream_gen():
            async for chunk in with_heartbeat(trend_service.interpret_stream(result)):
                yield chunk + "\n"

        return StreamingResponse(
            stream_gen(),
            media_type="application/x-ndjson",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @pick_router.get("/list")
    def recommend_list(
        request: Request,
        per_group: int = Query(15, ge=1, le=30, description="每组条数"),
    ) -> dict:
        snapshot, as_of = _snapshot(request)
        data_dir = request.app.state.repo.store.data_dir
        cache_key = f"{as_of}:{per_group}:{snapshot.height}"
        now = time.monotonic()
        if _BOARD_CACHE["key"] == cache_key and now - float(_BOARD_CACHE["at"] or 0) < _BOARD_TTL_SECONDS:
            return _BOARD_CACHE["data"]  # type: ignore[return-value]

        valuation = reference_sync.load_table(data_dir, reference_sync.VALUATION_TABLE)
        st_table = reference_sync.load_table(data_dir, reference_sync.ST_TABLE)
        try:
            instruments = request.app.state.repo.get_instruments()
        except Exception:  # noqa: BLE001
            instruments = None

        board = recommend_service.build_board(
            snapshot,
            as_of=as_of,
            valuation=valuation,
            st_table=st_table,
            listing_dates=recommend_service.listing_date_map(instruments),
            per_group=per_group,
        )
        _BOARD_CACHE.update(key=cache_key, at=now, data=board)
        return board

    registrar.include_router(trend_router)
    registrar.include_router(pick_router)
