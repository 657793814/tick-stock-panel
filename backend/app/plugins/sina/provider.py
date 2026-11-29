"""新浪财经 provider（免 token 公开接口, 能力以新浪实际 API 为准）。

路由数据集:
  - realtime:     Market_Center 分页枚举全市场 (沪深北, 含原生市值/PE/PB), hq 按标的补拉;
  - depth5:       hq 行 [10..29] 自带买卖五档, 量单位股 → 项目契约手;
  - daily/minute: CN_MarketData.getKLineData 单标的 count 模式 (原始价, 股→手);
  - full_minute:  逐标的 1m 当日窗口 (无批量端点, 修复轮 + 增量轮);
  - financial:    三大报表 + 财务指标 + 股本历史, 报告期按财报公告日门控;
  - adj_factor:   新浪 qfq/hfq 累计因子 → 项目单事件 ex_factor (仅沪深个股, 北交所无因子)。

口径 (CONTRIBUTING §3):
  - hq 行 [8]/[9] 成交量股/成交额元; [10..29] 五档量股 → /100 转手;
  - Market_Center.changepercent / turnoverratio 为百分数数值 → /100 转小数制;
  - K 线 volume 为股 → /100 转手; 分钟 amount 为元原值透传, 日线 amount 由股数×收盘价推算;
  - 财务因子严格晚于 announce_date 生效 → 无公告映射的报告期不产出, 不拿报告期冒充公告日;
  - 股本结构万股 → 股 (×10000), 变动日期作 period_end, 公告日期作门控;
  - 新浪 qfq 是累计除数、hfq 是累计乘数, 两者同日乘积为全期总因子;
    项目 ex_factor 为单事件前收/除权参考价比, 由相邻 qfq 因子反推, 首事件用总因子推得;
  - 上游失败抛 ProviderRequestError, 不跨源静默回退, 不返回伪空数据。
"""
from __future__ import annotations

import contextlib
import logging
import math
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

import polars as pl

from app.data_providers.base import ProviderRequestError
from app.market_time import cn_today
from app.plugins.sina.client import (
    SinaClient,
    SinaError,
    _to_float,
    from_code,
    parse_kline_rows,
    profile_fields,
    quote_timestamp_ms,
    to_code,
    valuation_fields,
)

logger = logging.getLogger(__name__)

_DATASETS = ("realtime", "depth5", "daily", "minute", "full_minute", "financial", "adj_factor")
_BATCH_LIMIT = 50
_MARKET_NUM = 80
_MARKET_MAX_PAGES = 200  # 200×80=16000 只, 超出即停止并告警, 防止上游异常导致无限循环
_INTERVAL_S = 0.08       # 公开接口无 SLA, 逐批保守节流
_KLINE_INTERVAL_S = 0.12  # 逐标的 K 线节流
_DEPTH_BID_IDX = ((10, 11), (12, 13), (14, 15), (16, 17), (18, 19))   # 买一~买五: (量, 价)
_DEPTH_ASK_IDX = ((20, 21), (22, 23), (24, 25), (26, 27), (28, 29))   # 卖一~卖五: (量, 价)
_DAILY_SCHEMA = {
    "symbol": pl.String, "date": pl.Date,
    "open": pl.Float64, "high": pl.Float64, "low": pl.Float64, "close": pl.Float64,
    "volume": pl.Float64, "amount": pl.Float64,
}
_MINUTE_SCHEMA = {
    "symbol": pl.String, "datetime": pl.Datetime("us"),
    "open": pl.Float64, "high": pl.Float64, "low": pl.Float64, "close": pl.Float64,
    "volume": pl.Float64, "amount": pl.Float64,
}
_ADJ_SCHEMA = {
    "symbol": pl.String, "trade_date": pl.Date, "ex_factor": pl.Float64,
}
_DAILY_SLICE_DAYS = 360    # 约 250 根/片, 避免 datalen 截断 (实测上限 1800)
_DAILY_MAX_COUNT = 400
_DAILY_OUTPUT_SYMBOLS = 50
_DAILY_OUTPUT_ROWS = 50_000
_MINUTE_DEFAULT_BARS = 500
_MINUTE_MAX_BARS = 1500    # 实测 1m datalen>1500 返回空
_MINUTE_OUTPUT_SYMBOLS = 50
_MINUTE_OUTPUT_ROWS = 100_000
_TODAY_BARS = 240          # 1m 全日理论根数

# 三表中文科目 → 项目 canonical 列 (与 fuyao / TickFlow 口径对齐, 未命中保留中文字段名)
_INCOME_FIELDS = {
    "一、营业收入": "revenue", "营业收入": "revenue",
    "减：营业成本": "operating_cost", "营业成本": "operating_cost",
    "研发费用": "rd_expense",
    "三、营业利润": "operating_profit", "营业利润": "operating_profit",
    "四、利润总额": "total_profit", "利润总额": "total_profit",
    "减:所得税": "income_tax", "所得税费用": "income_tax",
    "五、净利润": "net_income", "净利润": "net_income",
    "归属于母公司的净利润": "net_income_attributable",
    "基本每股收益(元/股)": "basic_eps",
}
_BALANCE_FIELDS = {
    "资产总计": "total_assets",
    "流动资产合计": "total_current_assets",
    "非流动资产合计": "total_non_current_assets",
    "货币资金": "cash_and_equivalents", "现金及存放中央银行款项": "cash_and_equivalents",
    "应收账款": "accounts_receivable", "应收票据及应收账款": "accounts_receivable",
    "负债合计": "total_liabilities",
    "股东权益合计": "total_equity",
}
_CASHFLOW_FIELDS = {
    "经营活动产生的现金流量净额": "net_operating_cash_flow",
    "经营活动现金流量净额": "net_operating_cash_flow",
    "投资活动产生的现金流量净额": "net_investing_cash_flow",
    "投资活动现金流量净额": "net_investing_cash_flow",
    "筹资活动产生的现金流量净额": "net_financing_cash_flow",
    "筹资活动现金流量净额": "net_financing_cash_flow",
    "购建固定资产、无形资产和其他长期资产支付的现金": "capex",
    "五、现金及现金等价物净增加额": "net_cash_change",
    "现金及现金等价物净增加额": "net_cash_change",
}
_STATEMENT_FIELDS = {
    "income": _INCOME_FIELDS,
    "balance_sheet": _BALANCE_FIELDS,
    "cash_flow": _CASHFLOW_FIELDS,
}
# 财务指标 typecode → canonical 列 (实测新浪 F10; 未命中不猜测)
_METRICS_FIELDS = {
    "financialratios40": "basic_eps",       # 摊薄每股收益(元)
    "financialratios85": "bps",             # 每股净资产_调整前(元)
    "financialratios62": "roe",             # 加权净资产收益率(%)
    "financialratios28": "roa",             # 总资产净利润率(%)
    "financialratios36": "gross_margin",    # 销售毛利率(%)
    "financialratios32": "net_margin",      # 销售净利率(%)
    "financialratios43": "revenue_yoy",     # 主营业务收入增长率(%)
    "financialratios44": "net_income_yoy",  # 净利润增长率(%)
    "financialratios19": "inventory_turnover",
}
_METRICS_FALLBACK = {
    "bps": ("financialratios54",),           # 每股净资产_调整后
    "roe": ("financialratios59",),           # 净资产收益率(未加权)
}
# 派生财务因子 (与 fuyao 同口径), 分母为空/0 时不产值
_DERIVED_METRIC_FIELDS: dict[str, tuple[str, str, float]] = {
    "rd_ratio": ("rd_expense", "revenue", 100.0),
    "operating_margin": ("operating_profit", "revenue", 100.0),
    "cash_asset_ratio": ("cash_and_equivalents", "total_assets", 100.0),
    "receivable_asset_ratio": ("accounts_receivable", "total_assets", 100.0),
    "ocf_to_net_income": ("net_operating_cash_flow", "net_income", 1.0),
    "capex_to_revenue": ("capex", "revenue", 100.0),
    "debt_to_asset_ratio": ("total_liabilities", "total_assets", 100.0),
}


@dataclass(frozen=True)
class _SinaConfig:
    datasets: dict[str, int]


def availability() -> tuple[bool, str]:
    """免 token / 无本地依赖: 常驻可用; 取数失败由 provider fail-closed。"""
    return True, "ok"


def probe_api_key(_api_key: str) -> tuple[bool, str]:
    return True, "该数据源无需 API Key"


def _pct(value: Any) -> float | None:
    """上游百分数数值 → 项目小数制。"""
    parsed = _to_float(value)
    return parsed / 100.0 if parsed is not None else None


def _naive_bj(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.astimezone(timedelta(hours=8)).replace(tzinfo=None) if value.tzinfo else value


def _today() -> date:
    """北京日期 (兼容测试注入的 ISO 字符串)。"""
    value = cn_today()
    return value if isinstance(value, date) else date.fromisoformat(str(value))


def _today_iso() -> str:
    return _today().isoformat()


def _daily_slices(start_d: date, end_d: date) -> list[tuple[date, date]]:
    slices: list[tuple[date, date]] = []
    cursor = start_d
    while cursor <= end_d:
        slice_end = min(cursor + timedelta(days=_DAILY_SLICE_DAYS - 1), end_d)
        slices.append((cursor, slice_end))
        cursor = slice_end + timedelta(days=1)
    return slices


def _ex_factors_from_sina(qfq: list[dict], hfq: list[dict]) -> list[tuple[date, float]]:
    """把新浪累计 qfq/hfq 因子反推为项目单事件 ex_factor。

    新浪口径: 前复权价 = raw / qfq(d), 后复权价 = raw × hfq(d), 同日 qfq×hfq = 全期总因子 T。
    项目口径: 前复权价 = raw × cum(d) / T, cum(d) = 截至该日的 ex_factor 连乘。

    因此 cum(d) = T / qfq(d), 且:
      首事件 ex = T / qfq(d1)
      后续事件 ex = qfq(d_prev) / qfq(d)
    """
    if not qfq or not hfq:
        return []
    hfq_by_date = {row["date"]: row["factor"] for row in hfq}
    products = sorted(
        row["factor"] * hfq_by_date[row["date"]]
        for row in qfq if row["date"] in hfq_by_date
    )
    if not products:
        raise ValueError("新浪 qfq/hfq 因子没有可比对的日期")
    mid = len(products) // 2
    total = products[mid] if len(products) % 2 else (products[mid - 1] + products[mid]) / 2
    if not math.isfinite(total) or total <= 0:
        raise ValueError("新浪复权因子总系数为非法值")
    out: list[tuple[date, float]] = []
    prev_factor: float | None = None
    for row in qfq:
        factor = row["factor"]
        ex = total / factor if prev_factor is None else prev_factor / factor
        if not math.isfinite(ex) or ex <= 0:
            raise ValueError(f"新浪复权因子推导异常: date={row['date']} ex={ex}")
        try:
            trade_date = date.fromisoformat(row["date"])
        except ValueError as exc:
            raise ValueError(f"新浪复权因子日期异常: {row['date']}") from exc
        out.append((trade_date, ex))
        prev_factor = factor
    return out


def _market_row(row: dict) -> dict | None:
    """Market_Center 行 → 项目 realtime 行。"""
    code = str(row.get("symbol") or "").strip().lower()
    mapped = from_code(code)
    if mapped is None:
        return None
    symbol, _asset_type = mapped
    last = _to_float(row.get("trade"))
    prev = _to_float(row.get("settlement"))
    high, low = _to_float(row.get("high")), _to_float(row.get("low"))
    pricechange = _to_float(row.get("pricechange"))
    change_pct = _pct(row.get("changepercent"))
    if change_pct is None and pricechange is not None and prev:
        change_pct = pricechange / prev
    timestamp = quote_timestamp_ms(_today_iso(), str(row.get("ticktime") or ""))
    return {
        "symbol": symbol,
        "name": row.get("name") or None,
        "last_price": last,
        "prev_close": prev,
        "open": _to_float(row.get("open")),
        "high": high,
        "low": low,
        "volume": _to_float(row.get("volume")),       # 股
        "amount": _to_float(row.get("amount")),       # 元
        "change_pct": change_pct,
        "change_amount": pricechange,
        "amplitude": (high - low) / prev if high is not None and low is not None and prev else None,
        "turnover_rate": _pct(row.get("turnoverratio")),
        "timestamp": timestamp,
        "session": None,
        **valuation_fields(row),   # 万元 / 倍数, 展示列, 不进财务因子
    }


def _quote_row(code: str, fields: list[str], profile: list[str] | None) -> dict | None:
    """hq.sinajs.cn 行情行 → 项目 realtime 行 (按标的补拉/指数)。"""
    mapped = from_code(code)
    if mapped is None or len(fields) < 33:
        return None
    symbol, _asset_type = mapped
    last = _to_float(fields[3])
    prev = _to_float(fields[2])
    high, low = _to_float(fields[4]), _to_float(fields[5])
    extra = profile_fields(profile)
    capital = extra.get("negotiable_capital_wan_shares")
    volume = _to_float(fields[8])
    turnover = volume / (capital * 10000.0) if volume is not None and capital else None
    return {
        "symbol": symbol,
        "name": fields[0] or None,
        "last_price": last,
        "prev_close": prev,
        "open": _to_float(fields[1]),
        "high": high,
        "low": low,
        "volume": volume,
        "amount": _to_float(fields[9]),
        "change_pct": (last - prev) / prev if last is not None and prev else None,
        "change_amount": last - prev if last is not None and prev is not None else None,
        "amplitude": (high - low) / prev if high is not None and low is not None and prev else None,
        "turnover_rate": turnover,
        "timestamp": quote_timestamp_ms(fields[30], fields[31]),
        "session": None,
        "market_cap_wan_yuan": (
            extra.get("total_capital_wan_shares") * last
            if extra.get("total_capital_wan_shares") is not None and last is not None
            else None
        ),
        "float_market_cap_wan_yuan": capital * last if capital is not None and last is not None else None,
        "pe": None,   # hq 附行无上游 PE 口径, 留空不猜
        "pb": last / extra["recent_naps"] if last is not None and extra.get("recent_naps") else None,
    }


def _depth_row(code: str, fields: list[str]) -> dict | None:
    """hq 五档 → 项目五档行。上游量为股, /100 转手; 全空不造数。"""
    mapped = from_code(code)
    if mapped is None or len(fields) < 30:
        return None
    symbol, _asset_type = mapped

    def level(vol_idx: int, price_idx: int) -> tuple[float | None, float | None]:
        raw_vol = _to_float(fields[vol_idx])
        return _to_float(fields[price_idx]), raw_vol / 100.0 if raw_vol is not None else None

    bid = [level(v, p) for v, p in _DEPTH_BID_IDX]
    ask = [level(v, p) for v, p in _DEPTH_ASK_IDX]
    if all(not p for p, _ in bid) and all(not p for p, _ in ask):
        return None
    return {
        "symbol": symbol,
        "bid_prices": [p for p, _ in bid],
        "bid_volumes": [v for _, v in bid],
        "ask_prices": [p for p, _ in ask],
        "ask_volumes": [v for _, v in ask],
        "timestamp": quote_timestamp_ms(fields[30], fields[31]),
    }


class SinaProvider:
    """新浪内置插件 provider。六项能力走路由, _i 时点财务档案走 raw 直取。"""

    name = "sina"
    builtin = True
    minute_history_days = 5  # 实测 1m 深度约 6 交易日 (每日偶缺分钟), 保守声明 5

    def __init__(self) -> None:
        self.config = _SinaConfig({name: 1 for name in _DATASETS})
        self._client: SinaClient | None = None
        self._cache_day = _today()
        self._statement_cache: dict[tuple[str, str], dict] = {}
        self._announce_cache: dict[str, dict[str, str]] = {}
        self._indicator_cache: dict[tuple[str, int], dict] = {}

    def close(self) -> None:
        if self._client is not None:
            with contextlib.suppress(Exception):
                self._client.close()
            self._client = None

    def _get_client(self) -> SinaClient:
        if self._client is None:
            self._client = SinaClient()
        return self._client

    def _check_cache_day(self) -> None:
        today = _today()
        if today != self._cache_day:
            self._cache_day = today
            self._statement_cache.clear()
            self._announce_cache.clear()
            self._indicator_cache.clear()

    def _statement_rows(self, table: str, symbol: str) -> dict[str, dict]:
        self._check_cache_day()
        key = (table, symbol)
        if key not in self._statement_cache:
            try:
                self._statement_cache[key] = self._get_client().statement(table, symbol)
            except SinaError as exc:
                raise ProviderRequestError(f"新浪财务 {table} {symbol} 请求失败: {exc}") from None
        return self._statement_cache[key]

    def _announcements(self, symbol: str) -> dict[str, str]:
        self._check_cache_day()
        if symbol not in self._announce_cache:
            try:
                self._announce_cache[symbol] = self._get_client().announcements(symbol)
            except SinaError as exc:
                raise ProviderRequestError(f"新浪财报公告 {symbol} 请求失败: {exc}") from None
        return self._announce_cache[symbol]

    def _indicators(self, symbol: str, year: int) -> dict[str, dict]:
        self._check_cache_day()
        key = (symbol, year)
        if key not in self._indicator_cache:
            try:
                self._indicator_cache[key] = self._get_client().indicators(symbol, year)
            except SinaError as exc:
                raise ProviderRequestError(f"新浪财务指标 {symbol} {year} 请求失败: {exc}") from None
        return self._indicator_cache[key]

    def _share_history(self, symbol: str) -> list[dict]:
        try:
            return self._get_client().share_history(symbol)
        except SinaError as exc:
            raise ProviderRequestError(f"新浪股本历史 {symbol} 请求失败: {exc}") from None

    def raw(self, kind: str, params: dict[str, Any] | None = None) -> Any:
        """非路由直取 (不写 parquet / 不进因子路由):

        - profile/_i, valuation, financial (原始报告期字典), shares (原始快照),
          announcements (公告映射), financial_canonical (canonical 帧)。
        """
        params = params or {}
        symbol = str(params.get("symbol") or "")
        if kind == "profile":
            return self._get_client().profile(symbol)
        if kind == "valuation":
            return self._get_client().valuation(symbol)
        if kind == "shares":
            return self._get_client().share_structure(symbol)
        if kind == "announcements":
            return self._announcements(symbol)
        if kind == "financial":
            table = str(params.get("table") or "")
            if table == "metrics":
                year = params.get("year") or _today_iso()[:4]
                return self._indicators(symbol, int(year))
            return self._statement_rows(table, symbol)
        if kind == "financial_canonical":
            table = str(params.get("table") or "")
            return self.get_financials(table, [symbol] if symbol else [], latest_only=False)
        if kind == "adjust_factors":
            client = self._get_client()
            return {
                "qfq": client.adjust_factors(symbol, "qfq"),
                "hfq": client.adjust_factors(symbol, "hfq"),
            }
        raise SinaError(f"未知新浪接口类型: {kind}")

    # ---- realtime / depth5 ----

    def _market_rows(self) -> list[dict]:
        client = self._get_client()
        rows: list[dict] = []
        for page in range(1, _MARKET_MAX_PAGES + 1):
            try:
                batch = client.market_page(page, _MARKET_NUM)
            except SinaError as exc:
                raise ProviderRequestError(f"新浪全市场快照第 {page} 页失败: {exc}") from None
            if not batch:
                break
            rows.extend(row for item in batch if (row := _market_row(item)) is not None)
            if page < _MARKET_MAX_PAGES:
                time.sleep(_INTERVAL_S)
        else:
            logger.warning("新浪全市场枚举达到页数上限 %d, 结果可能不完整", _MARKET_MAX_PAGES)
        return rows

    def _universe(self) -> list[str]:
        """全市场股票池 (full_minute 增量轮缺省标的)。失败返回空, 由调用方按空轮处理。"""
        client = self._get_client()
        symbols: list[str] = []
        try:
            for page in range(1, _MARKET_MAX_PAGES + 1):
                batch = client.market_page(page, _MARKET_NUM)
                if not batch:
                    break
                symbols.extend(
                    symbol for row in batch
                    if (mapped := from_code(str(row.get("symbol") or "").strip().lower())) is not None
                    and mapped[1] == "stock"
                    and (symbol := mapped[0])
                )
                time.sleep(_INTERVAL_S)
        except SinaError as exc:
            logger.warning("新浪股票池枚举失败: %s", exc)
            return []
        return list(dict.fromkeys(symbols))

    def _quote_rows(self, symbols: list[str]) -> list[dict]:
        client = self._get_client()
        targets = list(dict.fromkeys(s for s in symbols if s))
        rows: list[dict] = []
        for i in range(0, len(targets), _BATCH_LIMIT):
            batch = targets[i:i + _BATCH_LIMIT]
            try:
                raw = client.quote(batch)
            except SinaError as exc:
                raise ProviderRequestError(f"新浪快照请求失败 (批 {i // _BATCH_LIMIT + 1}): {exc}") from None
            rows.extend(row for item in raw if (row := _quote_row(
                item["code"], item["fields"], item.get("profile")
            )) is not None)
            if i + _BATCH_LIMIT < len(targets):
                time.sleep(_INTERVAL_S)
        return rows

    def get_realtime(
        self,
        universes: list[str] | None = None,
        symbols: list[str] | None = None,
    ) -> list[dict]:
        """全市场快照 (无标的) 或按标的批量补拉。"""
        targets = [s for s in (*(symbols or []), *(universes or [])) if s]
        return self._quote_rows(targets) if targets else self._market_rows()

    def get_realtime_symbols(
        self, symbols: list[str], *, asset_type: str = "stock"
    ) -> list[dict]:
        if not symbols:
            return []
        return self._quote_rows(list(dict.fromkeys(symbols)))

    def get_realtime_indices(self, symbols: list[str]) -> list[dict] | None:
        """核心指数补拉; 失败返回 None 保留上轮有效缓存 (调用方兜底)。"""
        if not symbols:
            return None
        try:
            return self._quote_rows(list(dict.fromkeys(symbols)))
        except ProviderRequestError as exc:
            logger.warning("新浪指数快照失败: %s", exc)
            return None

    def get_depth_batch(self, symbols: list[str]) -> dict[str, dict]:
        """五档盘口。单请求 ≤50 只, 逐批节流; 失败 fail-closed。"""
        targets = list(dict.fromkeys(s for s in symbols if s))
        if not targets:
            return {}
        client = self._get_client()
        result: dict[str, dict] = {}
        for i in range(0, len(targets), _BATCH_LIMIT):
            batch = targets[i:i + _BATCH_LIMIT]
            try:
                raw = client.quote(batch)
            except SinaError as exc:
                raise ProviderRequestError(f"新浪五档请求失败 (批 {i // _BATCH_LIMIT + 1}): {exc}") from None
            for item in raw:
                row = _depth_row(item["code"], item["fields"])
                if row is not None:
                    result[row["symbol"]] = row
            if i + _BATCH_LIMIT < len(targets):
                time.sleep(_INTERVAL_S)
        return result

    # ---- daily ----

    def get_daily(
        self,
        symbols: list[str],
        start_time: datetime | None,
        end_time: datetime | None,
        asset_type: str = "stock",
        on_chunk_done: Callable[[int, int], None] | None = None,
    ) -> pl.DataFrame:
        chunks = list(self.iter_daily(
            symbols, start_time=start_time, end_time=end_time,
            asset_type=asset_type, on_chunk_done=on_chunk_done,
        ))
        parts = [df for df in chunks if not df.is_empty()]
        return pl.concat(parts, how="diagonal_relaxed") if parts else pl.DataFrame(schema=_DAILY_SCHEMA)

    def iter_daily(
        self,
        symbols: list[str],
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        asset_type: str = "stock",
        freq: str = "1d",
        on_chunk_done: Callable[[int, int], None] | None = None,
    ) -> Iterator[pl.DataFrame]:
        """单标的日 K (原始价), 窗口按日历日切片, 逐标的节流流式产出。"""
        if not symbols or asset_type not in ("stock", "etf", "index"):
            if on_chunk_done:
                on_chunk_done(0, 0)
            return
        end_d = end_time.date() if end_time is not None else _today()
        start_d = start_time.date() if start_time is not None else end_d - timedelta(days=365)
        start_d = min(start_d, end_d)
        slices = _daily_slices(start_d, end_d)
        client = self._get_client()
        parts: list[pl.DataFrame] = []
        pending = 0
        for i, symbol in enumerate(symbols):
            code = to_code(symbol, asset_type)
            if code is None:
                if on_chunk_done:
                    on_chunk_done(i + 1, len(symbols))
                continue
            rows: list[dict] = []
            for slice_start, slice_end in slices:
                count = min((slice_end - slice_start).days + 15, _DAILY_MAX_COUNT)
                try:
                    raw = client.kline(code, "1d", count)
                except SinaError as exc:
                    raise ProviderRequestError(f"新浪日 K {symbol} 请求失败: {exc}") from None
                rows.extend(parse_kline_rows(raw, symbol, slice_start, slice_end, "1d"))
                time.sleep(_KLINE_INTERVAL_S)
            part = pl.DataFrame(rows, schema=_DAILY_SCHEMA)
            if not part.is_empty():
                parts.append(part)
                pending += part.height
            if len(parts) >= _DAILY_OUTPUT_SYMBOLS or pending >= _DAILY_OUTPUT_ROWS:
                yield pl.concat(parts, how="diagonal_relaxed")
                parts, pending = [], 0
            if on_chunk_done:
                on_chunk_done(i + 1, len(symbols))
        if parts:
            yield pl.concat(parts, how="diagonal_relaxed")

    # ---- minute / full_minute ----

    def get_minute(
        self,
        symbols: list[str],
        start_time: datetime | None,
        end_time: datetime | None,
        asset_type: str = "stock",
        freq: str = "1m",
        on_chunk_done: Callable[[int, int], None] | None = None,
    ) -> pl.DataFrame:
        chunks = list(self.iter_minute(
            symbols, start_time=start_time, end_time=end_time,
            asset_type=asset_type, freq=freq, on_chunk_done=on_chunk_done,
        ))
        parts = [df for df in chunks if not df.is_empty()]
        return pl.concat(parts, how="diagonal_relaxed") if parts else pl.DataFrame(schema=_MINUTE_SCHEMA)

    def iter_minute(
        self,
        symbols: list[str],
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        asset_type: str = "stock",
        freq: str = "1m",
        on_chunk_done: Callable[[int, int], None] | None = None,
    ) -> Iterator[pl.DataFrame]:
        if not symbols or freq != "1m" or asset_type not in ("stock", "etf", "index"):
            if on_chunk_done:
                on_chunk_done(0, 0)
            return
        start_dt, end_dt = _naive_bj(start_time), _naive_bj(end_time)
        if start_dt is not None and end_dt is not None:
            bars = min(_MINUTE_MAX_BARS, max(60, int((end_dt - start_dt).total_seconds() // 60) + 30))
        else:
            bars = _MINUTE_DEFAULT_BARS
        client = self._get_client()
        parts: list[pl.DataFrame] = []
        pending = 0
        for i, symbol in enumerate(symbols):
            code = to_code(symbol, asset_type)
            if code is None:
                if on_chunk_done:
                    on_chunk_done(i + 1, len(symbols))
                continue
            try:
                raw = client.kline(code, "1m", bars)
            except SinaError as exc:
                raise ProviderRequestError(f"新浪分钟源 {symbol} 请求失败: {exc}") from None
            rows = parse_kline_rows(raw, symbol, start_dt, end_dt, "1m")
            part = pl.DataFrame(rows, schema=_MINUTE_SCHEMA)
            if not part.is_empty():
                parts.append(part)
                pending += part.height
            if len(parts) >= _MINUTE_OUTPUT_SYMBOLS or pending >= _MINUTE_OUTPUT_ROWS:
                yield pl.concat(parts, how="diagonal_relaxed")
                parts, pending = [], 0
            if on_chunk_done:
                on_chunk_done(i + 1, len(symbols))
            time.sleep(_KLINE_INTERVAL_S)
        if parts:
            yield pl.concat(parts, how="diagonal_relaxed")

    def get_intraday_batch(
        self, symbols: list[str], count: int = 300, asset_type: str = "stock",
    ) -> pl.DataFrame:
        """全量分钟修复轮: 逐标的当日 1m K (无批量端点), 失败标的跳过不毁整轮。"""
        if not symbols or asset_type != "stock":
            return pl.DataFrame(schema=_MINUTE_SCHEMA)
        today = _today()
        fetch = min(_MINUTE_MAX_BARS, max(_TODAY_BARS, int(count)) + 60)
        client = self._get_client()
        out: list[pl.DataFrame] = []
        failures = 0
        first_error = ""
        for symbol in symbols:
            code = to_code(symbol, asset_type)
            if code is None:
                continue
            try:
                raw = client.kline(code, "1m", fetch)
            except SinaError as exc:
                failures += 1
                first_error = first_error or str(exc)
                time.sleep(_KLINE_INTERVAL_S)
                continue
            rows = parse_kline_rows(raw, symbol, None, None, "1m", today_only=today)
            if rows:
                out.append(pl.DataFrame(rows, schema=_MINUTE_SCHEMA))
            time.sleep(_KLINE_INTERVAL_S)
        if failures:
            logger.warning(
                "新浪全量分钟修复轮: %d/%d 只标的失败 (首个错误: %s)", failures, len(symbols), first_error,
            )
        return pl.concat(out, how="diagonal_relaxed") if out else pl.DataFrame(schema=_MINUTE_SCHEMA)

    def get_intraday_latest(self, symbols: list[str] | None = None, count: int = 3) -> pl.DataFrame:
        """全量分钟增量轮: 全市场 (或给定标的) 最新 count 根当日 1m。"""
        targets = list(dict.fromkeys(symbols)) if symbols else self._universe()
        if not targets:
            return pl.DataFrame(schema=_MINUTE_SCHEMA)
        today = _today()
        limit = max(1, min(int(count), 30))
        fetch = min(_MINUTE_MAX_BARS, limit + 20)
        client = self._get_client()
        out: list[pl.DataFrame] = []
        for j, symbol in enumerate(targets):
            code = to_code(symbol)
            if code is None:
                continue
            try:
                raw = client.kline(code, "1m", fetch)
            except SinaError as exc:
                logger.debug("新浪全量分钟增量 %s 失败: %s", symbol, exc)
                time.sleep(_KLINE_INTERVAL_S)
                continue
            rows = parse_kline_rows(raw, symbol, None, None, "1m", today_only=today)
            if rows:
                out.append(pl.DataFrame(rows[-limit:], schema=_MINUTE_SCHEMA))
            if j % 1000 == 999:
                logger.info("新浪全量分钟增量进度: %d/%d", j + 1, len(targets))
            time.sleep(_KLINE_INTERVAL_S)
        return pl.concat(out, how="diagonal_relaxed") if out else pl.DataFrame(schema=_MINUTE_SCHEMA)

    # ---- adj_factor ----

    def get_adj_factors(
        self,
        symbols: list[str],
        start_time: datetime | None,
        end_time: datetime | None,
        asset_type: str = "stock",
        on_chunk_done: Callable[[int, int], None] | None = None,
    ) -> pl.DataFrame:
        """新浪 qfq/hfq → 项目单事件 ex_factor (仅沪深个股)。

        北交所上游无复权因子文件 (404), 明确跳过并告警, 不用沪深因子顶替。
        基金的 s/u 等差折算口径与项目等比因子不同, 同样不产出。
        """
        if not symbols or asset_type != "stock":
            if on_chunk_done:
                on_chunk_done(0, 0)
            return pl.DataFrame(schema=_ADJ_SCHEMA)
        client = self._get_client()
        start_d = start_time.date() if start_time is not None else None
        end_d = end_time.date() if end_time is not None else None
        rows: list[dict] = []
        for i, symbol in enumerate(symbols):
            code = to_code(symbol, asset_type)
            if code is None or code.startswith("bj"):
                logger.warning("新浪复权因子不支持该标的, 跳过: %s", symbol)
            else:
                try:
                    qfq = client.adjust_factors(symbol, "qfq")
                    hfq = client.adjust_factors(symbol, "hfq")
                except SinaError as exc:
                    raise ProviderRequestError(f"新浪复权因子 {symbol} 请求失败: {exc}") from None
                try:
                    events = _ex_factors_from_sina(qfq, hfq)
                except ValueError as exc:
                    raise ProviderRequestError(f"新浪复权因子 {symbol} 口径异常: {exc}") from None
                for trade_date, ex_factor in events:
                    if start_d is not None and trade_date < start_d:
                        continue
                    if end_d is not None and trade_date > end_d:
                        continue
                    rows.append({
                        "symbol": symbol,
                        "trade_date": trade_date,
                        "ex_factor": ex_factor,
                    })
                time.sleep(_KLINE_INTERVAL_S)
            if on_chunk_done:
                on_chunk_done(i + 1, len(symbols))
        return pl.DataFrame(rows, schema=_ADJ_SCHEMA)

    # ---- financial ----

    @staticmethod
    def _available(announce: dict[str, str], period: str, today: str) -> bool:
        value = announce.get(period)
        return bool(value and value <= today)

    def get_financials(
        self,
        table: str,
        symbols: list[str],
        latest_only: bool = True,
        *,
        on_progress: Callable[[int, int, str], None] | None = None,
    ) -> pl.DataFrame:
        """项目 canonical 财务帧。只有公告日已确认的报告期才产出（防未来函数）。

        on_progress: 可选进度回调（已处理标的数, 总标的数, 动作描述）。本源的财务
        是逐只抓取历史页, 全市场同步很慢, 逐只上报让前端知道处理到第几只。
        """
        if table not in {*_STATEMENT_FIELDS, "metrics", "shares"} or not symbols:
            return pl.DataFrame()
        today = _today_iso()
        rows: list[dict] = []
        for i, symbol in enumerate(symbols):
            if on_progress is not None:
                on_progress(i, len(symbols), "")
            if table == "shares":
                history = [
                    item for item in self._share_history(symbol)
                    if self._available({"x": item["announce_date"]}, "x", today)
                ]
                if latest_only and history:
                    history = sorted(history, key=lambda x: x["period_end"])[-1:]
                for item in history:
                    rows.append({
                        "symbol": symbol,
                        "period_end": item["period_end"],
                        "announce_date": item["announce_date"],
                        "total_shares": item.get("total_shares"),
                        "float_shares": item.get("float_shares"),
                    })
                continue

            announce = self._announcements(symbol)
            if table in _STATEMENT_FIELDS:
                parsed = self._statement_rows(table, symbol)
                periods = [
                    p for p in sorted(parsed)
                    if self._available(announce, p, today) and parsed[p]
                ]
                if latest_only:
                    periods = periods[-1:]
                for period in periods:
                    values = {
                        canonical: _to_float(value)
                        for label, canonical in _STATEMENT_FIELDS[table].items()
                        if (value := parsed[period].get(label)) is not None
                    }
                    for label, value in parsed[period].items():
                        if label in _STATEMENT_FIELDS[table]:
                            continue
                        values.setdefault(label, value)
                    rows.append({
                        "symbol": symbol,
                        "period_end": period,
                        "announce_date": announce[period],
                        **values,
                    })
                continue

            # metrics: 指标 typecode + 三表派生比率, 年度页按报告期取数
            income = self._statement_rows("income", symbol)
            years = sorted({p[:4] for p in income}) or [today[:4]]
            if latest_only:
                years = years[-1:]
            raw_metrics: dict[str, dict] = {}
            for year in years:
                raw_metrics.update(self._indicators(symbol, int(year)))
            periods = [
                p for p in sorted(raw_metrics) if self._available(announce, p, today)
            ]
            if latest_only:
                periods = periods[-1:]
            for period in periods:
                values: dict[str, Any] = {}
                for typecode, canonical in _METRICS_FIELDS.items():
                    value = _to_float(raw_metrics[period].get(typecode))
                    if value is not None:
                        values[canonical] = value
                for canonical, fallbacks in _METRICS_FALLBACK.items():
                    if values.get(canonical) is not None:
                        continue
                    for typecode in fallbacks:
                        value = _to_float(raw_metrics[period].get(typecode))
                        if value is not None:
                            values[canonical] = value
                            break
                merged: dict[str, float] = {}
                for stmt in _STATEMENT_FIELDS:
                    for label, canonical in _STATEMENT_FIELDS[stmt].items():
                        value = _to_float(self._statement_rows(stmt, symbol).get(period, {}).get(label))
                        if value is not None:
                            merged[canonical] = value
                if values.get("basic_eps") is None and merged.get("basic_eps") is not None:
                    values["basic_eps"] = merged["basic_eps"]
                for name, (num_key, den_key, scale) in _DERIVED_METRIC_FIELDS.items():
                    numerator, denominator = merged.get(num_key), merged.get(den_key)
                    if numerator is not None and denominator not in (None, 0):
                        values[name] = numerator / denominator * scale
                rows.append({
                    "symbol": symbol,
                    "period_end": period,
                    "announce_date": announce[period],
                    **values,
                })
        if on_progress is not None:
            on_progress(len(symbols), len(symbols), "")
        return pl.DataFrame(rows, infer_schema_length=None) if rows else pl.DataFrame()
