"""研究数据只读查询服务（研报 / 涨停池 / 事件驱动 / 宏观日历）。

数据端点与口径参考 a-stock-data v3.10.5，实现为本仓库独立编写；不复制上游代码。
归属 docs/data-source-map.md 的「专有服务」通道：不参与行情能力路由，
不落用户数据目录，只做参数校验、限流、归一化与分级缓存。
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any

import httpx

from app import cache_store
from app.plugins.eastmoney.client import fetch_datacenter

logger = logging.getLogger(__name__)

CACHE_NAMESPACE = "astock_research"
KINDS = ("reports", "limit_pool", "events", "macro_calendar")
EVENT_KINDS = ("forecast", "survey", "holder_trades", "pledge", "ipo")
POOL_KINDS = ("zt", "zb", "dt", "yzt")

_REPORT_URL = "https://reportapi.eastmoney.com/report/list"
_PDF_TPL = "https://pdf.dfcfw.com/pdf/H3_{info_code}_1.pdf"
_ZT_URL = "https://push2ex.eastmoney.com/{endpoint}"
_WSCN_URL = "https://api-one-wscn.awtmt.com/apiv1/finance/macrodatas"
_UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"
_EAST_REFERER = "https://data.eastmoney.com/"
_QT_REFERER = "https://quote.eastmoney.com/"
_ZT_UT = "7eea3edcaed734bea9cbfc24409ed989"
_BEIJING = timezone(timedelta(hours=8))
_MIN_INTERVAL_S = 1.0  # 东财公开接口保守限流; 睡眠在锁外, 不持锁做网络请求
_MAX_MACRO_DAYS = 92

_POOL_ENDPOINTS = {
    "zt": ("getTopicZTPool", "fbt:asc"),
    "zb": ("getTopicZBPool", "fbt:asc"),
    "dt": ("getTopicDTPool", "fund:asc"),
    "yzt": ("getYesterdayZTPool", "zs:desc"),
}
_EVENT_REPORTS = {
    # 过滤/排序都按「公告日」: 业绩预告的 REPORT_DATE 是报告期 (季度末),
    # 用报告期做区间筛选会把「最近一周披露的预告」全部筛掉。
    "forecast": ("RPT_PUBLIC_OP_NEWPREDICT", "NOTICE_DATE", "NOTICE_DATE,SECURITY_CODE", "-1,1"),
    "survey": ("RPT_ORG_SURVEYNEW", "NOTICE_DATE", "NOTICE_DATE,SECURITY_CODE", "-1,1"),
    "holder_trades": ("RPT_SHARE_HOLDER_INCREASE", "NOTICE_DATE", "NOTICE_DATE,SECURITY_CODE", "-1,1"),
    "pledge": ("RPT_CSDC_LIST", "TRADE_DATE", "TRADE_DATE,SECURITY_CODE", "-1,1"),
    "ipo": ("RPTA_APP_IPOAPPLY", "APPLY_DATE", "APPLY_DATE,SECURITY_CODE", "-1,1"),
}

# 事件明细列: 上游字段名 → 项目语义键。只收「口径确定」的字段,
# 拿不准单位的宁可不展示, 也不把万元当元喂给前端。
_EVENT_FIELDS: dict[str, tuple[tuple[str, str], ...]] = {
    "forecast": (
        ("metric", "PREDICT_FINANCE"),
        ("predict_type", "PREDICT_TYPE"),
        ("yoy_mid", "INCREASE_JZ"),
        ("amount_low", "PREDICT_AMT_LOWER"),
        ("amount_high", "PREDICT_AMT_UPPER"),
    ),
    "survey": (
        ("receive_way", "RECEIVE_WAY_EXPLAIN"),
        ("receive_object", "RECEIVE_OBJECT"),
        ("receive_place", "RECEIVE_PLACE"),
        ("org_num", "NUM"),
    ),
    "holder_trades": (
        ("direction", "DIRECTION"),
        ("holder", "HOLDER_NAME"),
        ("change_ratio", "CHANGE_RATE"),
        ("after_ratio", "AFTER_CHANGE_RATE"),
    ),
    "pledge": (
        ("pledge_ratio", "PLEDGE_RATIO"),
        ("pledge_deals", "PLEDGE_DEAL_NUM"),
        ("pledge_cap", "PLEDGE_MARKET_CAP"),
        ("industry", "INDUSTRY"),
    ),
    "ipo": (
        ("issue_price", "ISSUE_PRICE"),
        ("issue_shares", "ISSUE_NUM"),
        ("issue_pe", "AFTER_ISSUE_PE"),
        ("industry", "INDUSTRY_NAME"),
    ),
}

_time_lock = threading.Lock()
_next_slot = 0.0


class ResearchSourceError(RuntimeError):
    """上游请求失败, 与「确实没有数据」区分。"""


def _throttled_get(url: str, params: dict[str, Any], headers: dict[str, str],
                   timeout: float = 15.0, retries: int = 2) -> httpx.Response:
    global _next_slot
    last_error: Exception | None = None
    for attempt in range(retries + 1):
        with _time_lock:
            now = time.monotonic()
            slot = max(now, _next_slot)
            _next_slot = slot + _MIN_INTERVAL_S
        delay = slot - now
        if delay > 0:
            time.sleep(delay)
        try:
            response = httpx.get(url, params=params, headers=headers, timeout=timeout)
            response.raise_for_status()
            return response
        except (httpx.HTTPError, ValueError) as exc:
            last_error = exc
            if attempt < retries:
                time.sleep(0.4 * (attempt + 1))
    raise ResearchSourceError(f"研究数据请求失败: {type(last_error).__name__}")


def _bare_code(value: Any) -> str:
    text = str(value or "").strip().upper()
    match = re.fullmatch(r"(\d{6})(?:\.(SH|SZ|BJ))?", text)
    if match is None:
        raise ValueError("股票代码必须是 6 位数字或带 .SH/.SZ/.BJ 后缀")
    return match.group(1)


def _day(value: Any) -> str | None:
    text = str(value or "").strip()
    return text[:10] if text else None


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool) or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _event_value(value: Any) -> float | str | None:
    """事件明细值: 能转数值的转数值 (前端按列口径格式化), 否则保留原文。"""
    if value is None or isinstance(value, bool) or value == "":
        return None
    number = _number(value)
    if number is not None:
        return number
    text = str(value).strip()
    return text or None


def _envelope(kind: str, source: str, url: str, rows: list[dict]) -> dict:
    return {
        "kind": kind,
        "source": source,
        "source_url": url,
        "fetched_at": datetime.now(_BEIJING).replace(microsecond=0).isoformat(),
        "rows": rows,
    }


def _reports(params: dict) -> dict:
    code = _bare_code(params.get("symbol"))
    page = int(params.get("page") or 1)
    size = int(params.get("size") or 50)
    if page < 1 or not 1 <= size <= 100:
        raise ValueError("page 需 ≥1, size 需在 1~100")
    query = {
        "industryCode": "*", "industry": "*", "rating": "*", "ratingChange": "*",
        "beginTime": "2000-01-01", "endTime": "2030-01-01",
        "pageNo": page, "pageSize": size, "fields": "", "qType": "0",
        "orgCode": "", "code": code, "rcode": "",
    }
    response = _throttled_get(_REPORT_URL, query, {"User-Agent": _UA, "Referer": _EAST_REFERER})
    payload = response.json()
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise ResearchSourceError("东财研报返回结构异常")
    rows: list[dict] = []
    for item in payload["data"]:
        if not isinstance(item, dict):
            continue
        info_code = str(item.get("infoCode") or "")
        rows.append({
            "code": code,
            "date": _day(item.get("publishDate")),
            "title": item.get("title") or None,
            "org": item.get("orgSName") or None,
            "rating": item.get("emRatingName") or None,
            "rating_change": item.get("ratingChange") or None,
            "eps_current": _number(item.get("predictThisYearEps")),
            "eps_next": _number(item.get("predictNextYearEps")),
            "eps_next2": _number(item.get("predictNextTwoYearEps")),
            "industry": item.get("indvInduName") or None,
            "info_code": info_code or None,
            "pdf_url": _PDF_TPL.format(info_code=info_code) if info_code else None,
        })
    return _envelope("reports", "eastmoney", _REPORT_URL, rows)


def _fmt_zt_time(value: Any) -> str | None:
    digits = str(value or "").zfill(6)
    if not digits.isdigit():
        return None
    return f"{digits[:2]}:{digits[2:4]}:{digits[4:6]}"


def _limit_pool(params: dict) -> dict:
    kind = str(params.get("pool") or "zt")
    if kind not in _POOL_ENDPOINTS:
        raise ValueError(f"未知涨停池类型: {kind}")
    day = str(params.get("date") or "")
    if not re.fullmatch(r"\d{8}", day):
        raise ValueError("date 需为 YYYYMMDD 交易日")
    endpoint, sort = _POOL_ENDPOINTS[kind]
    url = _ZT_URL.format(endpoint=endpoint)
    query = {"ut": _ZT_UT, "dpt": "wz.ztzt", "Pageindex": 0,
             "pagesize": 10000, "sort": sort, "date": day}
    response = _throttled_get(url, query, {"User-Agent": _UA, "Referer": _QT_REFERER})
    payload = response.json()
    node = payload.get("data") if isinstance(payload, dict) else None
    pool = node.get("pool") if isinstance(node, dict) else None
    if pool is None:
        # 非交易日 data=null: 明确无数据, 不伪造成接口失败
        return _envelope("limit_pool", "eastmoney", url, [])
    if not isinstance(pool, list):
        raise ResearchSourceError("东财涨停池返回结构异常")
    rows: list[dict] = []
    for item in pool:
        if not isinstance(item, dict):
            continue
        stat = item.get("zttj") if isinstance(item.get("zttj"), dict) else {}
        rows.append({
            "date": day,
            "pool": kind,
            "code": item.get("c") or None,
            "name": item.get("n") or None,
            "price": (_number(item.get("p")) or 0) / 1000 or None,
            "pct": _number(item.get("zdp")),
            "amount": _number(item.get("amount")),
            "float_cap": _number(item.get("ltsz")),
            "turnover": _number(item.get("hs")),
            "limit_days": item.get("lbc"),
            "first_seal": _fmt_zt_time(item.get("fbt")),
            "last_seal": _fmt_zt_time(item.get("lbt")),
            "seal_fund": _number(item.get("fund")),
            "break_times": item.get("zbc"),
            "industry": item.get("hybk") or None,
            "zt_stat": f"{stat.get('days', '?')}天{stat.get('ct', '?')}板",
        })
    return _envelope("limit_pool", "eastmoney", url, rows)


def _filter_value(value: Any, *, digits: bool = False) -> str:
    text = str(value or "").strip()
    if digits and not re.fullmatch(r"\d{4,8}", text):
        raise ValueError(f"非法代码/日期参数: {value!r}")
    if not re.fullmatch(r"[\w.\-：: ]{0,64}", text):
        raise ValueError(f"过滤参数含非法字符: {value!r}")
    return text


def _filter_date(value: Any) -> str:
    text = str(value or "").strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        raise ValueError(f"非法日期参数: {value!r}")
    return text


def _events(params: dict) -> dict:
    kind = str(params.get("event") or "forecast")
    if kind not in _EVENT_REPORTS:
        raise ValueError(f"未知事件类型: {kind}")
    report, date_field, sort_columns, sort_types = _EVENT_REPORTS[kind]
    filters: list[str] = []
    code = params.get("symbol")
    if code:
        filters.append(f"(SECURITY_CODE='{_filter_value(_bare_code(code), digits=True)}')")
    start = params.get("start")
    end = params.get("end")
    if start and end and str(start) > str(end):
        raise ValueError("start 不能晚于 end")
    if start:
        filters.append(f"({date_field}>='{_filter_date(start)}')")
    if end:
        filters.append(f"({date_field}<='{_filter_date(end)}')")
    limit = int(params.get("limit") or 100)
    if not 1 <= limit <= 500:
        raise ValueError("limit 需在 1~500")
    raw = fetch_datacenter(
        report, "".join(filters), sort_columns=sort_columns, sort_types=sort_types,
        page_size=limit, max_pages=1,
    )
    if raw is None:
        raise ResearchSourceError(f"东财事件报表 {report} 请求失败")
    rows: list[dict] = []
    extras = _EVENT_FIELDS.get(kind, ())
    for item in raw:
        if not isinstance(item, dict):
            continue
        row = {
            "report": report,
            "code": item.get("SECURITY_CODE"),
            "name": item.get("SECURITY_NAME_ABBR"),
            "notice_date": _day(item.get("NOTICE_DATE")),
            "report_date": _day(item.get("REPORT_DATE")),
            "apply_date": _day(item.get("APPLY_DATE")),
            "trade_date": _day(item.get("TRADE_DATE")),
            "raw": item,
        }
        for target, source in extras:
            row[target] = _event_value(item.get(source))
        rows.append(row)
    url = f"https://datacenter-web.eastmoney.com/api/data/v1/get?reportName={report}"
    return _envelope("events", "eastmoney", url, rows)


def _macro_calendar(params: dict) -> dict:
    start = date.fromisoformat(str(params.get("start") or ""))
    end = date.fromisoformat(str(params.get("end") or start.isoformat()))
    if start > end or (end - start).days > _MAX_MACRO_DAYS - 1:
        raise ValueError(f"宏观日历区间需 start ≤ end 且不超过 {_MAX_MACRO_DAYS} 天")
    importance = int(params.get("min_importance") or 1)
    if importance not in (0, 1, 2, 3, 4):
        raise ValueError("min_importance 只能是 0~4")
    country = str(params.get("country") or "").strip() or None
    collected: dict[Any, dict] = {}
    cursor = start
    while cursor <= end:
        stop = min(cursor + timedelta(days=6), end)
        begin = int(datetime(cursor.year, cursor.month, cursor.day, tzinfo=_BEIJING).timestamp())
        finish = int(datetime(stop.year, stop.month, stop.day, 23, 59, 59, tzinfo=_BEIJING).timestamp())
        response = _throttled_get(
            _WSCN_URL, {"start": begin, "end": finish}, {"User-Agent": _UA},
        )
        payload = response.json()
        if not isinstance(payload, dict) or payload.get("code") != 20000:
            raise ResearchSourceError("华尔街见闻宏观日历返回错误")
        node = payload.get("data")
        items = node.get("items") if isinstance(node, dict) else None
        if items is None:
            items = []
        if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
            raise ResearchSourceError("宏观日历 items 结构异常")
        for item in items:
            stamp = item.get("public_date")
            if "id" not in item or isinstance(stamp, bool) or not isinstance(stamp, (int, float)):
                raise ResearchSourceError("宏观日历条目缺 id 或时间戳异常")
            when = datetime.fromtimestamp(stamp, _BEIJING)
            if not cursor <= when.date() <= stop:
                raise ResearchSourceError("宏观日历返回了请求区间外的条目")
            level = item.get("importance")
            if isinstance(level, bool) or not isinstance(level, int) or level not in (0, 1, 2, 3, 4):
                raise ResearchSourceError("宏观日历 importance 超出 0~4")
            if item["id"] in collected:
                raise ResearchSourceError("宏观日历出现重复 id")
            collected[item["id"]] = {
                "time": when.strftime("%Y-%m-%d %H:%M"),
                "country": item.get("country"),
                "title": item.get("title"),
                "kind": {"FD": "data", "FE": "event"}.get(item.get("calendar_type"), item.get("calendar_type")),
                "importance": level,
                "actual": item.get("actual") or None,
                "forecast": item.get("forecast") or None,
                "previous": item.get("previous") or None,
                "unit": item.get("unit") or None,
            }
        cursor = stop + timedelta(days=1)
    rows = sorted(collected.values(), key=lambda row: row["time"])
    if country:
        rows = [row for row in rows if row["country"] == country]
    rows = [row for row in rows if row["importance"] >= importance]
    return _envelope("macro_calendar", "wallstreetcn", _WSCN_URL, rows)


_FETCHERS = {
    "reports": _reports,
    "limit_pool": _limit_pool,
    "events": _events,
    "macro_calendar": _macro_calendar,
}


def query(kind: str, params: dict) -> dict:
    """校验 → 缓存 → 取数归一化。空结果与失败分开, 失败不写入缓存。"""
    if kind not in _FETCHERS:
        raise ValueError(f"未知研究数据类型: {kind}")
    clean = {key: value for key, value in params.items() if value is not None and value != ""}
    key = json.dumps({"kind": kind, "params": clean}, sort_keys=True, ensure_ascii=False)
    cached = cache_store.get_json(CACHE_NAMESPACE, key)
    if cached is not None:
        return cached
    result = _FETCHERS[kind](clean)
    ttl = 30 if kind == "limit_pool" else 600
    cache_store.set_json(CACHE_NAMESPACE, key, result, ttl)
    return result
