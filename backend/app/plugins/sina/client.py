"""新浪财经公开数据客户端（免注册 / 免 token）。

能力边界以新浪财经实际 API 为准（2026-11-28 实测，需 Referer: https://finance.sina.com.cn）:
  - hq.sinajs.cn/list=<code>[,<code>_i]        实时快照 + 五档 + 时点股本/财务附行, GB18030
  - Market_Center.getHQNodeData                 全市场分页枚举 + 行情 + 市值/PE/PB, JSON (沪深北)
  - vDOWN_{BalanceSheet,ProfitStatement,CashFlow}  三大报表 (报告期列 + 中文科目), TSV GB18030
  - vFD_FinancialGuideLine                      财务指标 (EPS/BPS/ROE 等, 报告期列), HTML GB18030
  - vCI_StockStructure(/History)                股本结构与历史变动, HTML GB18030
  - vCB_Bulletin (page_type=ndbg/yjdbg/sjdbg/zqbg)  财报公告日, HTML GB18030
  - CN_MarketData.getKLineData                  日 K / 分钟 K (scale=240 / 1, 逐标的)

字段口径（见 docs/external-project-capability-analysis/sina-data-source-plan.md）:
  - 行情行: [0]名称 [1]今开 [2]昨收 [3]现价 [4]高 [5]低 [8]量(股) [9]额(元)
            [10..29]五档(偶位量/奇位价, **量单位股**) [30]日期 [31]时间 [32]状态;
  - 附发行 _i: [0]类型 [1]拼音 [2/3]EPS [5]每股净资产 [7..10]股本(万股)
            [12/13]净利润(亿元) [17/18]营收/净利润(亿元), 无报告期/公告日;
  - 全市场行: changepercent/turnoverratio 为**百分数数值**, volume/amount 为股/元,
            mktcap/nmc 为**万元**, per/pb 为市盈率/市净率;
  - 报表 TSV: 首行 "报表日期"(YYYYMMDD 列), 次行 "单位"(元/万元), 中文科目逐行;
  - 财务指标 HTML: 首行 "报告日期"(YYYY-MM-DD 列), 后续每行 指标名 + typecode + 各期值;
  - 股本结构 HTML: "·总股本"/"流通A股" 等行, 单位万股, 含变动原因/日期。

本模块只做请求与原始解析, 单位/口径转换由 provider 在数据边界完成。
"""
from __future__ import annotations

import json
import logging
import math
import re
from html import unescape
from typing import Any

import httpx

logger = logging.getLogger(__name__)

QUOTE_URL = "https://hq.sinajs.cn/list="
MARKET_CENTER_URL = (
    "https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/"
    "Market_Center.getHQNodeData"
)
KLINE_URL = (
    "https://quotes.sina.cn/cn/api/json_v2.php/CN_MarketData.getKLineData"
)
_F10_HOST = "https://money.finance.sina.com.cn/corp/go.php"
_STATEMENT_NAMES = {
    "balance_sheet": "vDOWN_BalanceSheet",
    "income": "vDOWN_ProfitStatement",
    "cash_flow": "vDOWN_CashFlow",
}
_INDICATOR_URL = _F10_HOST + "/vFD_FinancialGuideLine/stockid/{code}/ctrl/{year}/displaytype/4.phtml"
_SHARE_STRUCTURE_URL = _F10_HOST + "/vCI_StockStructure/stockid/{code}.phtml"
_BULLETIN_URL = (
    "https://vip.stock.finance.sina.com.cn/corp/go.php/vCB_Bulletin/"
    "stockid/{code}/page_type/{kind}.phtml"
)
_ADJUST_URL = "https://finance.sina.com.cn/realstock/company/{code}/{kind}.js"
_REFERER = "https://finance.sina.com.cn"
_QUOTE_RE = re.compile(r'hq_str_([a-z]{2})(\d{4,6})(_i)?="([^"]*)"')
_BATCH_LIMIT = 50
_MARKET_NODE = "hs_a"

# 行情行最小字段数: 含状态位 [32]; 附发行最小字段数: 含营收/净利润 [18]
_QUOTE_MIN_FIELDS = 33
_PROFILE_MIN_FIELDS = 19

# 财务指标行: <td>指标名<a href=...typecode=XXX>...</a> 或纯文本</td><td>值</td>...
_TYPEDCODE_RE = re.compile(r"typecode=([\w]+)")
_NUM_RE = re.compile(r"^-?\d+(?:\.\d+)?$")
_TAG_RE = re.compile(r"<[^>]+>")
_WAN_RE = re.compile(r"([\d,.]+)\s*万股")
_KLINE_SCALES = {"1d": 240, "1m": 1, "5m": 5, "15m": 15, "30m": 30, "60m": 60}
_SHARE_HISTORY_LABELS = {
    "变动日期": "change_date",
    "公告日期": "announce_date",
    "总股本": "total_shares_wan",
    "流通A股": "float_a_shares_wan",
    "流通B股": "float_b_shares_wan",
    "流通H股": "float_h_shares_wan",
}


class SinaError(RuntimeError):
    """新浪上游请求或响应异常。"""


def _to_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        result = float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def to_code(symbol: str, asset_type: str = "stock") -> str | None:
    """项目 symbol → 新浪代码。裸代码按交易所/资产类型规则推断; 非法返回 None。"""
    raw = str(symbol or "").strip().upper()
    if not raw:
        return None
    if "." in raw:
        bare, _, market = raw.partition(".")
        prefix = {"SH": "sh", "SZ": "sz", "BJ": "bj"}.get(market)
        if prefix is None or not bare.isdigit():
            return None
        return f"{prefix}{bare}"
    bare = raw
    if not bare.isdigit():
        return None
    if asset_type == "index":
        if bare.startswith(("000", "880")):
            return f"sh{bare}"
        if bare.startswith("399"):
            return f"sz{bare}"
        return None
    # 北交所 920/4/8 段必须先于 "9"→sh 判定, 否则 920002 会被误判为沪市
    if bare.startswith("920") or bare.startswith(("4", "8")):
        return f"bj{bare}"
    if bare.startswith(("6", "5", "9")):
        return f"sh{bare}"
    if bare.startswith(("0", "1", "2", "3")):
        return f"sz{bare}"
    return None


def from_code(code: str) -> tuple[str, str] | None:
    """新浪代码 → (项目 symbol, asset_type)。指数按代码段判定, 不按代码格式猜测股票。"""
    match = re.fullmatch(r"(sh|sz|bj)(\d{4,6})", str(code or "").strip().lower())
    if match is None:
        return None
    market, bare = match.groups()
    if market == "bj":
        return f"{bare}.BJ", "stock"
    if market == "sh":
        asset_type = "index" if bare.startswith(("000", "880")) else "stock"
        if bare.startswith("5"):
            asset_type = "etf"
        return f"{bare}.SH", asset_type
    asset_type = "index" if bare.startswith("399") else "stock"
    return f"{bare}.SZ", asset_type


def parse_quote_line(text: str) -> list[str]:
    """行情行 payload → 逗号分隔字段; 字段数不足抛 SinaError。"""
    fields = str(text or "").split(",")
    if len(fields) < _QUOTE_MIN_FIELDS:
        raise SinaError(f"新浪行情字段数异常: {len(fields)}")
    return fields


def parse_profile_line(text: str) -> list[str] | None:
    """附发行 payload → 字段列表; 缺失/异常返回 None (不伪造财务数据)。"""
    fields = str(text or "").split(",")
    return fields if len(fields) >= _PROFILE_MIN_FIELDS else None


def profile_fields(fields: list[str] | None) -> dict:
    """时点股本/财务字段（原单位, 仅 raw 使用, 不进财务路由）。"""
    if not fields or len(fields) < _PROFILE_MIN_FIELDS:
        return {}
    return {
        "type": fields[0] or None,
        "pinyin": fields[1] or None,
        "last_year_eps": _to_float(fields[2]),
        "last_4q_eps": _to_float(fields[3]),
        "recent_naps": _to_float(fields[5]),
        "total_capital_wan_shares": _to_float(fields[7]),
        "negotiable_capital_wan_shares": _to_float(fields[8]),
        "negotiable_capital_a_wan_shares": _to_float(fields[9]),
        "negotiable_capital_b_wan_shares": _to_float(fields[10]),
        "currency": fields[11] or None,
        "last_year_profit_yi_yuan": _to_float(fields[12]),
        "last_4q_profit_yi_yuan": _to_float(fields[13]),
        "recent_revenue_yi_yuan": _to_float(fields[17]),
        "recent_profit_yi_yuan": _to_float(fields[18]),
    }


def valuation_fields(row: dict) -> dict:
    """Market_Center 原生估值字段（万元 / 倍数, 原值透传, 不进因子）。"""
    return {
        "market_cap_wan_yuan": _to_float(row.get("mktcap")),
        "float_market_cap_wan_yuan": _to_float(row.get("nmc")),
        "pe": _to_float(row.get("per")),
        "pb": _to_float(row.get("pb")),
    }


def quote_timestamp_ms(date_text: str, time_text: str) -> int | None:
    """行情行 [30]+[31] 北京墙钟 → epoch 毫秒; 解析失败返回 None。"""
    from datetime import datetime, timedelta, timezone

    text = f"{str(date_text or '').strip()} {str(time_text or '').strip()}"
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            dt = datetime.strptime(text, fmt)
        except ValueError:
            continue
        return int(dt.replace(tzinfo=timezone(timedelta(hours=8))).timestamp() * 1000)
    return None


def _iso_date(text: str) -> str | None:
    """YYYYMMDD / YYYY-MM-DD → ISO 日期字符串; 非法返回 None。"""
    value = str(text or "").strip()
    match = re.fullmatch(r"(\d{4})-?(\d{2})-?(\d{2})", value)
    if match is None:
        return None
    year, month, day = match.groups()
    return f"{year}-{month}-{day}"


def _unit_scale(unit: str) -> float | None:
    """报表单位行 → 归一到"元"的乘数; 未知单位返回 None (不猜口径)。"""
    text = str(unit or "").strip()
    return {"元": 1.0, "万元": 10000.0, "千元": 1000.0, "百万元": 1_000_000.0}.get(text)


def parse_statement_tsv(text: str) -> dict:
    """三大报表 TSV → {period_end: {字段: 数值}}。

    首行 "报表日期" 提供报告期列; 次行 "单位" 给出每列单位归一到元;
    后续每行中文科目 + 各期值。缺值("--"/空) 不写键, 不伪造 0。
    """
    lines = [line for line in str(text or "").splitlines() if line.strip()]
    if len(lines) < 3:
        raise SinaError(f"新浪报表字段数异常: {len(lines)} 行")
    header = lines[0].split("\t")
    periods = [_iso_date(cell) for cell in header[1:]]
    if not any(periods):
        raise SinaError("新浪报表缺少报告期列")
    unit_cells = lines[1].split("\t")[1:]
    scales = [_unit_scale(cell) for cell in unit_cells]
    result: dict[str, dict] = {}
    for line in lines[2:]:
        cells = line.split("\t")
        label = cells[0].strip()
        if not label or label in {"单位", "报表日期"}:
            continue
        values = cells[1:]
        for index, raw in enumerate(values):
            if index >= len(periods) or periods[index] is None:
                continue
            number = _to_float(raw)
            if number is None:
                continue
            scale = scales[index] if index < len(scales) else None
            if scale is None:
                # 每股类指标单位 "元/股", 不做金额归一
                scale = 1.0
            result.setdefault(periods[index], {})[label] = number * scale
    return result


def parse_indicator_html(text: str) -> dict:
    """财务指标 HTML → {period_end: {typecode: 数值}}。

    报告期来自 "报告日期" 行; 指标键优先 typecode, 无 typecode 用指标名。
    "--"/空值不写键, 不伪造 0。
    """
    html = str(text or "")
    rows = re.findall(r"<tr[^>]*>(.*?)</tr>", html, flags=re.DOTALL | re.IGNORECASE)
    periods: list[str | None] = []
    result: dict[str, dict] = {}
    for row in rows:
        cells = re.findall(r"<td[^>]*>(.*?)</td>", row, flags=re.DOTALL | re.IGNORECASE)
        if not cells:
            continue
        label = unescape(_TAG_RE.sub("", cells[0])).strip()
        values = [unescape(_TAG_RE.sub("", cell)).strip() for cell in cells[1:]]
        if label == "报告日期":
            periods = [_iso_date(v) for v in values]
            continue
        if not periods or not values:
            continue
        match = _TYPEDCODE_RE.search(row)
        key = match.group(1) if match else label
        if not key:
            continue
        for index, raw in enumerate(values):
            if index >= len(periods) or periods[index] is None:
                continue
            number = _to_float(raw)
            if number is None:
                continue
            result.setdefault(periods[index], {})[key] = number
    return result


def parse_share_structure_html(text: str) -> dict:
    """股本结构 HTML → {字段: 万股}。

    取 "·总股本" / "流通A股" / "流通B股" / "流通H股" 等行首列数值;
    变动日期从 alertdate=<YYYYMMDD> 提取（可能为空）。
    """
    html = str(text or "")
    rows = re.findall(r"<tr[^>]*>(.*?)</tr>", html, flags=re.DOTALL | re.IGNORECASE)
    result: dict[str, Any] = {}
    dates = re.findall(r"alertdate[/=](\d{6,8})", html)
    if dates:
        result["change_date"] = _iso_date(dates[0])
    keys = {
        "总股本": "total_shares_wan",
        "流通A股": "float_a_shares_wan",
        "流通B股": "float_b_shares_wan",
        "流通H股": "float_h_shares_wan",
        "限售A股": "restricted_a_shares_wan",
    }
    for row in rows:
        cells = re.findall(r"<td[^>]*>(.*?)</td>", row, flags=re.DOTALL | re.IGNORECASE)
        if len(cells) < 2:
            continue
        label = unescape(_TAG_RE.sub("", cells[0])).replace("\xa0", " ").strip()
        plain = label.lstrip("·").strip()
        # 标签带 "(历史记录)" 链接文本后缀, 去掉括号内容再匹配
        plain = re.sub(r"[（(][^）)]*[）)]", "", plain).strip()
        key = keys.get(plain)
        if key is None:
            continue
        first = unescape(_TAG_RE.sub("", cells[1])).strip()
        match = _WAN_RE.search(first)
        if match:
            result[key] = _to_float(match.group(1))
    return result


def parse_bulletin_dates(text: str) -> dict[str, str]:
    """财报公告列表 → {报告期ISO: 公告日ISO}。

    标题形如 "2026年第三季度报告" / "2025年年度报告" / "2025年中期报告";
    仅识别这三类, 其余公告忽略。同一报告期有多条时取最早公告日（首披）。
    """
    html = str(text or "")
    # 分两步: 先取 "日期&nbsp;<a...>标题", 再从标题提报告期。
    # 不用单一复合正则 —— HTML 中 &nbsp;/实体与链接属性会破坏贪婪边界。
    entry_re = re.compile(
        r"(20\d{2}-\d{2}-\d{2})\s*(?:&nbsp;|\s)*<a[^>]*>([^<]+)</a>",
        flags=re.IGNORECASE,
    )
    title_re = re.compile(r"(20\d{2})年(第?一季度|第?三季度|半年度|中期|年度)(报告|報告)")
    result: dict[str, str] = {}
    for announce_text, raw_title in entry_re.findall(html):
        title = unescape(raw_title)
        match = title_re.search(title)
        if match is None:
            continue
        year_text, kind, _tail = match.groups()
        announce = _iso_date(announce_text)
        period: str | None = None
        if kind == "年度":
            period = f"{year_text}-12-31"
        elif "一季度" in kind:
            period = f"{year_text}-03-31"
        elif kind in ("半年度", "中期"):
            period = f"{year_text}-06-30"
        elif "三季度" in kind:
            period = f"{year_text}-09-30"
        if period is None or announce is None:
            continue
        if period not in result or announce < result[period]:
            result[period] = announce
    return result


def _naive_bj(value: Any) -> Any:
    """带时区时间 → 北京墙钟 naive; 已是 naive 原样返回。"""
    from datetime import datetime, timedelta, timezone

    if value is None or not isinstance(value, datetime):
        return value
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone(timedelta(hours=8))).replace(tzinfo=None)


def parse_kline_rows(
    raw: list[dict],
    symbol: str,
    start: Any = None,
    end: Any = None,
    freq: str = "1m",
    today_only: Any = None,
) -> list[dict]:
    """K 线 JSON → 项目标准行。上游量为股 → 手; 分钟 amount 元透传, 日线 amount 推算。"""
    from datetime import date as date_cls
    from datetime import datetime

    start_d = start.date() if hasattr(start, "date") else start
    end_d = end.date() if hasattr(end, "date") else end
    start_dt, end_dt = _naive_bj(start), _naive_bj(end)
    out: list[dict] = []
    for row in raw or []:
        if not isinstance(row, dict):
            continue
        day = str(row.get("day") or "").strip()
        if not day:
            continue
        close = _to_float(row.get("close"))
        volume_shares = _to_float(row.get("volume"))
        if close is None or volume_shares is None:
            continue
        high, low = _to_float(row.get("high")), _to_float(row.get("low"))
        if freq == "1d":
            try:
                trade_date = date_cls.fromisoformat(day[:10])
            except ValueError:
                continue
            if (start_d is not None and trade_date < start_d) or (end_d is not None and trade_date > end_d):
                continue
            amount = _to_float(row.get("amount"))
            out.append({
                "symbol": symbol,
                "date": trade_date,
                "open": _to_float(row.get("open")),
                "high": high if high is not None else close,
                "low": low if low is not None else close,
                "close": close,
                "volume": volume_shares / 100.0,
                # 日线端点不返回 amount: 按股数×收盘价推算, 不伪称上游原值
                "amount": amount if amount is not None else volume_shares * close,
            })
            continue
        try:
            dt = datetime.strptime(day[:19], "%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
        if today_only is not None and dt.date() != today_only:
            continue
        if start_dt is not None and dt < start_dt:
            continue
        if end_dt is not None and dt > end_dt:
            continue
        amount = _to_float(row.get("amount"))
        out.append({
            "symbol": symbol,
            "datetime": dt,
            "open": _to_float(row.get("open")),
            "high": high if high is not None else close,
            "low": low if low is not None else close,
            "close": close,
            "volume": volume_shares / 100.0,
            "amount": amount if amount is not None else volume_shares * close,
        })
    return out


def parse_share_history_html(text: str) -> list[dict]:
    """股本结构 HTML → 历史行 [{period_end, announce_date, total_shares, float_shares}]。

    页面每个表格区块 5 列（最近的变动在前）,"变动日期" 作报告期, "公告日期" 作门控;
    万股 → 股。缺公告日或两种股本皆无的行跳过, 不伪造。
    """
    html = str(text or "")
    out: list[dict] = []
    for table in re.findall(r"<table[^>]*>(.*?)</table>", html, flags=re.DOTALL | re.IGNORECASE):
        block: dict[str, list[str]] = {}
        for row in re.findall(r"<tr[^>]*>(.*?)</tr>", table, flags=re.DOTALL | re.IGNORECASE):
            cells = re.findall(r"<td[^>]*>(.*?)</td>", row, flags=re.DOTALL | re.IGNORECASE)
            if len(cells) < 2:
                continue
            label = unescape(_TAG_RE.sub("", cells[0])).replace("\xa0", " ").strip()
            plain = re.sub(r"[（(][^）)]*[）)]", "", label.lstrip("·").strip()).strip()
            key = _SHARE_HISTORY_LABELS.get(plain)
            if key is not None:
                block[key] = [
                    unescape(_TAG_RE.sub("", cell)).replace("\xa0", " ").strip()
                    for cell in cells[1:]
                ]
        if not block or _SHARE_HISTORY_LABELS["变动日期"] not in block:
            continue

        def cell(key: str, index: int, values_by_label: dict[str, list[str]] = block) -> Any:
            values = values_by_label.get(key) or []
            return values[index] if index < len(values) else ""

        width = max(len(values) for values in block.values())
        for index in range(width):
            period = _iso_date(cell(_SHARE_HISTORY_LABELS["变动日期"], index))
            announce = _iso_date(cell(_SHARE_HISTORY_LABELS["公告日期"], index))
            if period is None or announce is None:
                continue

            def shares(key: str, position: int = index, read: Any = cell) -> float | None:
                match = _WAN_RE.search(str(read(key, position)))
                value = _to_float(match.group(1)) if match else None
                return value * 10000.0 if value is not None else None

            total, float_a = shares("total_shares_wan"), shares("float_a_shares_wan")
            if total is None and float_a is None:
                continue
            out.append({
                "period_end": period,
                "announce_date": announce,
                "total_shares": total,
                "float_shares": float_a,
            })
    return out


class SinaClient:
    """轻量客户端: 复用一个 httpx 连接池, 所有异常归一为 SinaError。"""

    def __init__(self, timeout: float = 10.0) -> None:
        self._http = httpx.Client(
            timeout=timeout,
            follow_redirects=False,
            headers={"Referer": _REFERER},
        )

    def close(self) -> None:
        self._http.close()

    def _get(self, url: str, params: dict[str, Any] | None = None) -> httpx.Response:
        try:
            response = self._http.get(url, params=params)
        except httpx.HTTPError as exc:
            raise SinaError(f"新浪接口网络异常: {type(exc).__name__}") from None
        if response.status_code >= 400:
            raise SinaError(f"新浪接口 HTTP {response.status_code}")
        return response

    def _get_gb18030(self, url: str, params: dict[str, Any] | None = None) -> str:
        return self._get(url, params=params).content.decode("gb18030", errors="replace")

    def quote(self, symbols: list[str]) -> list[dict]:
        """按项目 symbol 批量拉快照; 返回 [{code, fields, profile}]。

        上游无标的/全非法代码时返回空列表; 有效请求但解析不到行情行时抛 SinaError,
        由 provider 转成 ProviderRequestError (fail-closed)。
        """
        codes = [code for s in symbols if (code := to_code(s)) is not None]
        if not codes:
            return []
        codes = list(dict.fromkeys(codes))[:_BATCH_LIMIT]
        response = self._get(QUOTE_URL + ",".join(codes + [f"{c}_i" for c in codes]))
        text = response.content.decode("gb18030", errors="replace")
        rows: dict[str, dict] = {}
        for match in _QUOTE_RE.finditer(text):
            market, bare, suffix, payload = match.groups()
            code = f"{market}{bare}"
            if suffix:
                if code in rows:
                    rows[code]["profile"] = parse_profile_line(payload)
                continue
            # 不存在/停牌代码返回空串; 批量中跳过坏行, 不能让一只拖垮整批。
            if not payload.strip():
                continue
            if code not in rows:
                try:
                    fields = parse_quote_line(payload)
                except SinaError:
                    logger.warning("新浪行情字段数异常, 跳过: code=%s", code)
                    continue
                rows[code] = {"code": code, "fields": fields, "profile": None}
        if not rows:
            raise SinaError("新浪快照未解析到任何行情行")
        return list(rows.values())

    def market_page(self, page: int, num: int = 80, symbol: str | None = None) -> list[dict]:
        """全市场 A 股分页枚举 (含沪深北); 传 symbol 时为单标的估值查询。

        空列表表示分页结束。
        """
        params = {
            "page": page,
            "num": num,
            "sort": "symbol",
            "asc": 1,
            "node": _MARKET_NODE,
            "symbol": symbol or "",
            "_s_r_a": "page" if symbol is None else "",
        }
        payload = self._get(MARKET_CENTER_URL, params=params).json()
        if not isinstance(payload, list):
            raise SinaError("新浪全市场接口返回格式异常")
        return [row for row in payload if isinstance(row, dict)]

    def profile(self, symbol: str) -> dict:
        """单标的 _i 附行解析（时点股本/财务档案, 仅 raw 直取）。"""
        code = to_code(symbol)
        if code is None:
            return {}
        text = self._get_gb18030(QUOTE_URL + f"{code}_i")
        match = re.search(r'hq_str_' + re.escape(code) + r'_i="([^"]*)"', text)
        return profile_fields(parse_profile_line(match.group(1))) if match else {}

    def valuation(self, symbol: str) -> dict:
        """单标的市值/PE/PB 快照（Market_Center 原生, 仅 raw 直取）。"""
        code = to_code(symbol)
        if code is None:
            return {}
        rows = self.market_page(1, 1, symbol=code)
        if not rows:
            return {}
        values = valuation_fields(rows[0])
        return {"symbol": symbol, **values} if any(v is not None for v in values.values()) else {}

    def statement(self, table: str, symbol: str) -> dict:
        """三大报表: {period_end: {科目: 数值}}; 数值按单位行归一到元。"""
        endpoint = _STATEMENT_NAMES.get(table)
        code = to_code(symbol)
        if endpoint is None or code is None:
            return {}
        bare = code[2:]
        text = self._get_gb18030(
            f"{_F10_HOST}/{endpoint}/displaytype/4/stockid/{bare}/ctrl/all.phtml"
        )
        return parse_statement_tsv(text)

    def indicators(self, symbol: str, year: int) -> dict:
        """财务指标: {period_end: {typecode: 数值}}; 每年一页。"""
        code = to_code(symbol)
        if code is None:
            return {}
        text = self._get_gb18030(
            _INDICATOR_URL.format(code=code[2:], year=year)
        )
        return parse_indicator_html(text)

    def share_structure(self, symbol: str) -> dict:
        """股本结构: {字段: 万股}; 含变动日期。"""
        code = to_code(symbol)
        if code is None:
            return {}
        text = self._get_gb18030(_SHARE_STRUCTURE_URL.format(code=code[2:]))
        return parse_share_structure_html(text)

    def bulletin_dates(self, symbol: str, kind: str) -> dict[str, str]:
        """财报公告日: {报告期: 公告日}; kind = ndbg/yjdbg/sjdbg/zqbg。"""
        if kind not in {"ndbg", "yjdbg", "sjdbg", "zqbg"}:
            return {}
        code = to_code(symbol)
        if code is None:
            return {}
        text = self._get_gb18030(_BULLETIN_URL.format(code=code[2:], kind=kind))
        return parse_bulletin_dates(text)

    def announcements(self, symbol: str) -> dict[str, str]:
        """四类财报公告合并; 同一报告期取最早公告日（首披）。"""
        result: dict[str, str] = {}
        for kind in ("ndbg", "yjdbg", "sjdbg", "zqbg"):
            for period, announce in self.bulletin_dates(symbol, kind).items():
                if period not in result or announce < result[period]:
                    result[period] = announce
        return result

    def share_history(self, symbol: str) -> list[dict]:
        """股本历史 [{period_end, announce_date, total_shares, float_shares}], 单位股。"""
        code = to_code(symbol)
        if code is None:
            return []
        text = self._get_gb18030(_SHARE_STRUCTURE_URL.format(code=code[2:]))
        return parse_share_history_html(text)

    def kline(self, symbol: str, freq: str, datalen: int) -> list[dict]:
        """单标的 K 线原始 JSON 行; freq = 1d/1m/5m/15m/30m/60m。"""
        scale = _KLINE_SCALES.get(str(freq or "").strip().lower())
        code = str(symbol or "").strip().lower()
        # provider 传入已映射的新浪代码; 外部直取也可传项目 symbol
        if not re.fullmatch(r"(sh|sz|bj)\d{4,6}", code):
            code = to_code(symbol) or ""
        if scale is None or not code:
            return []
        payload = self._get(KLINE_URL, params={
            "symbol": code,
            "scale": scale,
            "ma": "no",
            "datalen": max(1, min(int(datalen), 1800)),
        }).json()
        if not isinstance(payload, list):
            raise SinaError("新浪 K 线接口返回格式异常")
        return [row for row in payload if isinstance(row, dict)]

    def adjust_factors(self, symbol: str, kind: str) -> list[dict]:
        """新浪复权因子序列: [{date, factor, split?, dividend?}], 升序。

        响应形如 `var sh600519qfq={...}` 且尾部可能挂注释块, 必须从第一个 `{`
        起用 JSONDecoder.raw_decode 解析, 不能用 $ 锚定正则。
        """
        if kind not in ("qfq", "hfq"):
            raise SinaError(f"不支持的复权因子类型: {kind}")
        code = to_code(symbol)
        if code is None:
            raise SinaError(f"无法识别的标的代码: {symbol}")
        text = self._get(_ADJUST_URL.format(code=code, kind=kind)).text
        brace = text.find("{")
        if brace < 0:
            raise SinaError(f"新浪复权因子响应无 JSON ({code}/{kind})")
        try:
            payload, _ = json.JSONDecoder().raw_decode(text[brace:])
        except json.JSONDecodeError as exc:
            raise SinaError(f"新浪复权因子 JSON 解析失败 ({code}/{kind})") from exc
        rows_raw = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(rows_raw, list):
            raise SinaError(f"新浪复权因子 data 结构异常 ({code}/{kind})")
        rows: list[dict] = []
        for item in rows_raw:
            if not isinstance(item, dict):
                continue
            try:
                factor = float(item["f"])
                row = {"date": str(item["d"])[:10], "factor": factor}
                if "s" in item or "u" in item:
                    row.update(split=float(item["s"]), dividend=float(item["u"]))
            except (KeyError, TypeError, ValueError) as exc:
                raise SinaError(f"新浪复权因子行格式异常 ({code}/{kind})") from exc
            if factor > 0:
                rows.append(row)
        rows.sort(key=lambda row: row["date"])
        return rows
