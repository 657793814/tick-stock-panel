"""参考数据后端扩展: 申万行业变迁 / 估值历史 / ST 名单 / 上市退市状态。

沿用东财扩展的编排方式: 取数与落盘在 ``services/reference_sync``, 这里只做
参数校验、后台线程编排与响应映射; 不改 ``app/main.py``。

这些表落在 ``data/financials/{table}/part.parquet``, 由
``backtest/fundamentals`` 的点时机制注册为「估值」「风险警示」「行业变迁」
「上市状态」因子组, 与龙虎榜/两融同一套门控。
"""
from __future__ import annotations

import logging
import threading
from datetime import date

from fastapi import APIRouter, HTTPException, Query, Request

from app.extensions import BACKEND_EXTENSION_API_VERSION, BackendExtensionRegistrar
from app.services import reference_sync as sync_service

EXTENSION_ID = "official.reference_data"
EXTENSION_API_VERSION = BACKEND_EXTENSION_API_VERSION

logger = logging.getLogger(__name__)

_SYNC_LOCK = threading.Lock()
_SYNC_STATE: dict = {"running": False, "table": None, "result": None, "error": None}


def _parse_day(value: object) -> date | None:
    if value in (None, ""):
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"非法日期: {value!r}") from exc


def _stock_symbols(request: Request) -> list[str]:
    repo = request.app.state.repo
    frame = repo.get_instruments()
    if frame.is_empty() or "symbol" not in frame.columns:
        return []
    if "asset_type" in frame.columns:
        frame = frame.filter(frame["asset_type"] == "stock")
    return sorted(str(s) for s in frame["symbol"].to_list())


def setup(registrar: BackendExtensionRegistrar) -> None:
    router = APIRouter(prefix="/api/reference", tags=["reference"])

    def _data_dir(request: Request):
        return request.app.state.repo.store.data_dir

    def _require_table(table: str) -> str:
        if table not in sync_service.TABLES:
            raise HTTPException(status_code=404, detail=f"未知参考数据表: {table}")
        return table

    @router.get("/status")
    def status(request: Request) -> dict:
        return {
            "source": "reference",
            "display_name": "参考数据",
            "available": True,
            "tables": sync_service.table_status(_data_dir(request)),
            "syncing": bool(_SYNC_STATE["running"]),
            "sync": {k: v for k, v in _SYNC_STATE.items() if k != "result"},
        }

    @router.get("/data/{table}")
    def data(table: str, request: Request, symbol: str | None = None,
             limit: int = 200) -> dict:
        _require_table(table)
        frame = sync_service.load_table(_data_dir(request), table)
        if frame.is_empty():
            return {"table": table, "columns": [], "rows": []}
        if symbol:
            frame = frame.filter(frame["symbol"] == symbol)
        limit = max(1, min(int(limit), 5000))
        if "announce_date" in frame.columns:
            frame = frame.sort("announce_date", descending=True)
        frame = frame.head(limit)
        return {"table": table, "columns": list(frame.columns), "rows": frame.to_dicts()}

    @router.get("/sw")
    def sw(request: Request, symbol: str,
           date_: str | None = Query(None, alias="date")) -> dict:
        """申万行业 as-of 查询; 缺省取今天。"""
        day = _parse_day(date_) or date.today()
        row = sync_service.sw_as_of(_data_dir(request), symbol, day)
        if row is None:
            raise HTTPException(status_code=404, detail="该标的在该日期没有申万归属记录")
        return row

    @router.get("/st")
    def st(request: Request, date_: str | None = Query(None, alias="date")) -> dict:
        frame = sync_service.st_list(_data_dir(request), _parse_day(date_))
        return {
            "columns": list(frame.columns),
            "rows": frame.to_dicts(),
            "date": str(frame["announce_date"].max()) if not frame.is_empty() else None,
        }

    @router.get("/lifecycle")
    def lifecycle(request: Request, symbol: str) -> dict:
        row = sync_service.lifecycle_of(_data_dir(request), symbol)
        if row is None:
            raise HTTPException(status_code=404, detail="该标的没有上市退市记录")
        return row

    @router.post("/sync/{table}")
    def sync(table: str, request: Request, body: dict | None = None) -> dict:
        """后台线程同步一张参考表; 估值/生命周期默认覆盖全市场。

        body 可选: symbols(受限标的) / start / end / days / limit。
        全市场估值首次回补耗时较长 (逐标的串行), 用 limit 可先小批量验证。
        """
        _require_table(table)
        body = body or {}
        if not _SYNC_LOCK.acquire(blocking=False):
            return {"status": "running", "message": "已有参考数据同步任务在执行"}
        data_dir = _data_dir(request)
        start = _parse_day(body.get("start"))
        end = _parse_day(body.get("end"))
        days = body.get("days")
        limit = body.get("limit")
        symbols = body.get("symbols")
        if not isinstance(symbols, list) or not symbols:
            symbols = _stock_symbols(request)
        symbols = [str(s) for s in symbols]

        def _run() -> None:
            _SYNC_STATE.update(running=True, table=table, result=None, error=None)
            try:
                result = sync_service.sync_table(
                    data_dir, table, symbols=symbols, start=start, end=end,
                    days=int(days) if days else None,
                    limit=int(limit) if limit else None,
                )
                _SYNC_STATE["result"] = result
            except Exception as exc:  # noqa: BLE001 — 后台线程必须自吞异常
                logger.warning("参考数据 %s 同步失败: %s", table, exc)
                _SYNC_STATE["error"] = f"{type(exc).__name__}: {exc}"
            finally:
                _SYNC_STATE["running"] = False
                _SYNC_LOCK.release()

        threading.Thread(target=_run, name=f"reference-{table}-sync", daemon=True).start()
        # limit 只是先跑一小批验证上游, 响应里报「实际会处理的标的数」, 不虚报全市场
        planned = min(len(symbols), int(limit)) if limit else len(symbols)
        return {"status": "started", "table": table, "symbols": planned}

    registrar.include_router(router)
