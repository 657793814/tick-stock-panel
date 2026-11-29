"""通达信官网盘后包 provider — 按交易日一次取全市场日 K。

与 tdxquant（TCP + Key，逐标的 count 模式）互补：本源免注册、HTTP zip，
适合收盘后按日增量回填沪深北；不支持盘中实时，也不提供复权因子。

路由契约（CONTRIBUTING §4）：
- 只声明 daily；get_daily / iter_daily 返回项目标准帧（不复权原始价）；
- 官网 volume=股 → 项目 volume=手（取整），amount 已是元；
- 官网 404 表示非交易日/未发布/超出保留范围：区间迭代跳过，整段都拿不到则
  fail-closed 抛 ProviderRequestError，不把「没有包」说成「市场没有数据」；
- 早于 2021-08-16 直接拒绝，避免把空结果当历史数据落库。
"""
from __future__ import annotations

import logging
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

import polars as pl

from app.data_providers.base import ProviderRequestError
from app.plugins.tdx_g4day.client import (
    TdxG4DayError,
    TdxG4DayUnavailableError,
    fetch_package,
    parse_package,
)

logger = logging.getLogger(__name__)

_DATASETS = ("daily",)
_EARLIEST = date(2021, 8, 16)
_DAILY_SCHEMA = {
    "symbol": pl.String, "date": pl.Date,
    "open": pl.Float64, "high": pl.Float64, "low": pl.Float64, "close": pl.Float64,
    "volume": pl.Float64, "amount": pl.Float64,
}


@dataclass(frozen=True)
class _G4Config:
    datasets: dict[str, int]


def availability() -> tuple[bool, str]:
    """公开 HTTP + stdlib 解析，无 Key/无额外依赖。"""
    return True, "ok"


def probe_api_key(_api_key: str) -> tuple[bool, str]:
    return True, "该数据源无需 API Key"


def _asset_type(symbol: str) -> str | None:
    """从交易所+代码判别证券大类；无法判别一律跳过，不按代码格式猜资产类型。"""
    code, _, market = symbol.partition(".")
    if market == "SH":
        if code[:2] in {"60", "68", "90"}:
            return "stock"
        if code[:2] in {"51", "52", "56", "58"}:
            return "etf"
        if code.startswith(("000", "999")):
            return "index"
    elif market == "SZ":
        if code[:2] in {"00", "30", "20"}:
            return "stock"
        if code[:2] in {"15", "16", "18"}:
            return "etf"
        if code.startswith("399"):
            return "index"
    elif market == "BJ" and code[:1] in {"4", "8", "9"}:
        return "stock"
    return None


def _standard_rows(rows, *, start: date | None, end: date | None,
                   asset_type: str, wanted: set[str]) -> list[dict]:
    out: list[dict] = []
    for row in rows:
        day = row.trade_date
        if (start is not None and day < start) or (end is not None and day > end):
            continue
        if wanted and row.symbol not in wanted:
            continue
        if _asset_type(row.symbol) != asset_type:
            continue
        out.append({
            "symbol": row.symbol, "date": day,
            "open": row.open, "high": row.high, "low": row.low, "close": row.close,
            # 官网给股，项目日 K 契约是手；整数股向下取整为手，不伪造小数手。
            "volume": float(row.volume // 100),
            "amount": row.amount,
        })
    return out


def _date_range(start: date | None, end: date | None) -> list[date]:
    last = end or date.today()
    first = max(start or _EARLIEST, _EARLIEST)
    if first > last:
        return []
    days: list[date] = []
    cursor = first
    while cursor <= last:
        days.append(cursor)
        cursor += timedelta(days=1)
    return days


class TdxG4DayProvider:
    """按交易日读取官网盘后包，输出统一日 K 帧。"""

    name = "tdx_g4day"
    builtin = True

    def __init__(self) -> None:
        self.config = _G4Config({name: 1 for name in _DATASETS})

    @staticmethod
    def _load(day: date, *, strict: bool):
        try:
            content = fetch_package(day)
        except TdxG4DayUnavailableError:
            if strict:
                raise
            logger.debug("通达信盘后包 %s 不可用（非交易日或未发布），跳过", day)
            return None
        try:
            return parse_package(content, day)
        except TdxG4DayError as exc:
            raise ProviderRequestError(f"通达信盘后包 {day} 解析失败: {exc}") from exc

    def iter_daily(
        self,
        symbols: list[str],
        start_time: datetime | None,
        end_time: datetime | None,
        asset_type: str = "stock",
        on_chunk_done: Callable[[int, int], None] | None = None,
    ) -> Iterator[pl.DataFrame]:
        """逐交易日取包 → 按标的/资产过滤 → 分帧吐出，调用方按帧落盘。"""
        if asset_type not in {"stock", "etf", "index"}:
            if on_chunk_done:
                on_chunk_done(0, 0)
            return
        start = max(start_time.date(), _EARLIEST) if start_time else None
        end = end_time.date() if end_time else None
        days = _date_range(start, end)
        if not days:
            if on_chunk_done:
                on_chunk_done(0, 0)
            return
        if start is None and (end or date.today()) < _EARLIEST:
            raise ProviderRequestError(f"通达信盘后包不覆盖 {end}，最早可用日为 {_EARLIEST}")

        wanted = {s for s in symbols if s}
        total = len(days)
        delivered = False
        for i, day in enumerate(days, 1):
            # 单日显式请求（start==end）必须 fail-closed；区间迭代跳过周末/未发布。
            rows = self._load(day, strict=total == 1)
            if rows is not None:
                # 包成功解析即视为「有数据」；标的/资产过滤后为空是正常空结果，
                # 不能与整段拿不到包混为一谈。
                delivered = True
                data = _standard_rows(rows, start=None, end=None, asset_type=asset_type, wanted=wanted)
                yield pl.DataFrame(data, schema=_DAILY_SCHEMA)
            if on_chunk_done:
                on_chunk_done(i, total)
        if not delivered:
            raise ProviderRequestError(
                f"通达信盘后包在 {days[0]} ~ {days[-1]} 没有可用数据："
                "可能全是非交易日、当日包尚未发布，或早于官网保留范围"
            )

    def get_daily(
        self,
        symbols: list[str],
        start_time: datetime | None,
        end_time: datetime | None,
        asset_type: str = "stock",
        on_chunk_done: Callable[[int, int], None] | None = None,
    ) -> pl.DataFrame:
        frames = [f for f in self.iter_daily(
            symbols, start_time, end_time, asset_type=asset_type, on_chunk_done=on_chunk_done,
        ) if not f.is_empty()]
        return pl.concat(frames, how="diagonal_relaxed") if frames else pl.DataFrame(schema=_DAILY_SCHEMA)

    def raw(self, kind: str, params: dict[str, Any] | None = None) -> Any:
        """诊断直取：package 返回含市场/名称/股数的原始行，不进路由。"""
        params = params or {}
        if kind != "package":
            raise ValueError(f"未知通达信盘后包接口类型: {kind}")
        day = date.fromisoformat(str(params["date"]))
        rows = self._load(day, strict=True)
        if rows is None:  # pragma: no cover - strict=True 不会返回 None
            raise ProviderRequestError(f"通达信盘后包 {day} 不可用")
        return [
            {
                "symbol": r.symbol, "code": r.code, "name": r.name, "date": r.trade_date,
                "prev_close": r.prev_close, "open": r.open, "high": r.high,
                "low": r.low, "close": r.close, "volume_shares": r.volume,
                "amount_yuan": r.amount,
            }
            for r in rows
        ]
