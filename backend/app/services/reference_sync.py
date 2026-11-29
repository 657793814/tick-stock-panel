"""申万行业变迁 / 估值历史 / ST 名单 / 上市退市日 —— 点时因子快照同步。

落盘契约与财务、东财日频表保持一致：``data/financials/{table}/part.parquet``，
``announce_date`` 是「信息可得日」。``backtest/fundamentals.py`` 对日频表按
「T 日数据 → T+1 生效」精确对齐，对报告期式表按公告日次日起前向填充，
因此本模块不做任何 T-1 平移，滞后由因子侧统一保证。

数据集与口径：

- ``valuation_metrics``（日频，baostock）：日频 PE/PB/PS/PCF、停牌状态、ST 标记。
  ``adjustflag="3"`` 不复权，与项目日 K 原始价同口径；``pe_ttm`` 等负值代表亏损，
  不做截断。**baostock 不支持北交所**（服务端 10004011），登录前即跳过并计数，
  绝不产出伪值。
- ``sw_industry_metrics``（报告期式，申万公开 XLS）：行业归属变迁史，
  ``announce_date`` = 计入日期。申万官方只发代码不发中文名，本表只存 6 位
  行业代码，不做名称推测（东财/同花顺的分类体系不同，代码不可互换）。
- ``lifecycle_metrics``（报告期式，baostock）：上市/退市事件。``is_listed=1``
  自 ``ipo_date`` 起生效（announce_date 取前一日，使上市首日即可见），
  ``is_listed=0`` 自 ``out_date`` 次日起生效（退市日为最后交易日口径）。
- ``st_metrics``（日频，东财风险警示板）：沪深京当日 ST / *ST 名单，逐日累积。
  北交所在东财不进入风险警示板过滤，改为拉北交所全表按名称筛，避免把
  「未覆盖」说成「北交所没有 ST」。

失败语义：上游请求失败 / 解析异常一律 fail-closed —— 保留旧数据、把失败计数
返回给调用方，绝不写空表覆盖历史。
"""
from __future__ import annotations

import contextlib
import io
import logging
import threading
import time
from datetime import date, timedelta
from pathlib import Path

import httpx
import polars as pl

from app.market_time import cn_today
from app.services.fs_utils import atomic_write_parquet

logger = logging.getLogger(__name__)

VALUATION_TABLE = "valuation_metrics"
SW_TABLE = "sw_industry_metrics"
LIFECYCLE_TABLE = "lifecycle_metrics"
ST_TABLE = "st_metrics"

TABLES: dict[str, str] = {
    VALUATION_TABLE: "估值历史",
    SW_TABLE: "申万行业变迁",
    LIFECYCLE_TABLE: "上市退市状态",
    ST_TABLE: "ST 名单",
}

# 因子表 → 前端/文档里对应的同步说明
TABLE_HINTS: dict[str, str] = {
    VALUATION_TABLE: "baostock 日频估值 (沪深, 不支持北交所)",
    SW_TABLE: "申万研究公开 XLS (仅行业代码)",
    LIFECYCLE_TABLE: "baostock 标的基本信息 (上市日/退市日)",
    ST_TABLE: "东财风险警示板 + 北交所全表名称筛",
}

_DEFAULT_VALUATION_DAYS = 365
# 单次回补上限: 10 年。更长的历史请分段拉取, 避免一次请求把界面拖死。
_MAX_VALUATION_DAYS = 3650
_ST_INTERVAL_S = 0.2
_BS_INTERVAL_S = 0.02

_SW_URL = "https://www.swsresearch.com/swindex/pdf/SwClass2021/StockClassifyUse_stock.xls"
_SW_MIN_COLUMNS = ("股票代码", "计入日期", "行业代码")

_VALUATION_FIELDS = "date,code,close,peTTM,pbMRQ,psTTM,pcfNcfTTM,tradestatus,isST"
_VALUATION_SCHEMA = {
    "symbol": pl.Utf8,
    "announce_date": pl.Date,
    "close": pl.Float64,
    "pe_ttm": pl.Float64,
    "pb_mrq": pl.Float64,
    "ps_ttm": pl.Float64,
    "pcf_ttm": pl.Float64,
    "trade_status": pl.Float64,
    "is_st": pl.Float64,
}
_SW_SCHEMA = {
    "symbol": pl.Utf8,
    "announce_date": pl.Date,
    "industry_code": pl.Int32,
    "l1_code": pl.Int32,
    "l2_code": pl.Int32,
    "update_date": pl.Date,
}
_LIFECYCLE_SCHEMA = {
    "symbol": pl.Utf8,
    "announce_date": pl.Date,
    "ipo_date": pl.Date,
    "out_date": pl.Date,
    "is_listed": pl.Float64,
}
_ST_SCHEMA = {
    "symbol": pl.Utf8,
    "announce_date": pl.Date,
    "name": pl.Utf8,
    "st_type": pl.Utf8,
    "is_st": pl.Float64,
}

# baostock 的全局会话不是线程安全的; 同步入口本身串行, 这里再加一把锁防止
# 手动触发的两个任务 (估值/生命周期) 同时 login 互相踢掉。
_BS_LOCK = threading.Lock()


class ReferenceSourceError(RuntimeError):
    """上游数据源不可用 / 返回结构异常 (调用方不得当作「没有数据」)。"""


# ---------------------------------------------------------------------------
# 落盘
# ---------------------------------------------------------------------------

def table_path(data_dir: Path, table: str) -> Path:
    return Path(data_dir) / "financials" / table / "part.parquet"


def load_table(data_dir: Path, table: str) -> pl.DataFrame:
    path = table_path(data_dir, table)
    if not path.exists():
        return pl.DataFrame()
    try:
        return pl.read_parquet(path)
    except Exception as exc:  # noqa: BLE001 — 读失败按无数据处理, 下次同步重建
        logger.warning("读取参考数据表 %s 失败: %s", table, exc)
        return pl.DataFrame()


def _merge_events(existing: pl.DataFrame, fetched: pl.DataFrame) -> pl.DataFrame:
    """按 (symbol, announce_date) 去重合并: 新抓的整行覆盖旧值。

    同一 (标的, 日期) 在一次同步内只会产出一条记录, 因此整行覆盖是安全的;
    不做逐列 coalesce, 避免把"新值为空"误当成"保留旧值"。
    """
    if existing.is_empty():
        return fetched.unique(subset=["symbol", "announce_date"], keep="last").sort(
            ["symbol", "announce_date"]
        )
    if fetched.is_empty():
        return existing
    keep = fetched.select(["symbol", "announce_date"]).unique()
    base = existing.join(keep, on=["symbol", "announce_date"], how="anti")
    merged = pl.concat([base, fetched], how="diagonal_relaxed")
    return merged.unique(subset=["symbol", "announce_date"], keep="last").sort(
        ["symbol", "announce_date"]
    )


def _write_table(data_dir: Path, table: str, frame: pl.DataFrame) -> int:
    """合并写盘并返回写后总行数; 空帧不覆盖已有数据。"""
    if frame.is_empty():
        return len(load_table(data_dir, table))
    existing = load_table(data_dir, table)
    merged = _merge_events(existing, frame)
    path = table_path(data_dir, table)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_parquet(merged, path)
    return len(merged)


def _replace_table(data_dir: Path, table: str, frame: pl.DataFrame) -> int:
    """整表替换并返回行数; 空帧保留旧数据。

    申万分类文件是完整历史快照, 合并会留下上游已删除/纠正的旧归属,
    因此必须整表替换; 解析层已校验必需列与 6 位代码, 结构异常会在写盘前抛出。
    """
    if frame.is_empty():
        return len(load_table(data_dir, table))
    path = table_path(data_dir, table)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_parquet(frame.sort(["symbol", "announce_date"]), path)
    return len(frame)


def _cast_schema(frame: pl.DataFrame, schema: dict) -> pl.DataFrame:
    """只保留契约列并按目标 dtype 收敛; 缺列补 null, 多余列丢弃。"""
    exprs = []
    for name, dtype in schema.items():
        if name in frame.columns:
            exprs.append(pl.col(name).cast(dtype, strict=False).alias(name))
        else:
            exprs.append(pl.lit(None, dtype=dtype).alias(name))
    return frame.select(exprs)


def _num(value: object) -> float | None:
    text = str(value).strip() if value is not None else ""
    if not text or text.lower() in {"none", "nan", "null"}:
        return None
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# baostock
# ---------------------------------------------------------------------------

def _bs_code(symbol: str) -> str | None:
    """项目符号 → baostock 代码; 北交所/未知市场返回 None (跳过, 不伪造)。"""
    code, _, market = str(symbol).partition(".")
    code = code.strip().zfill(6)
    if not code.isdigit() or len(code) != 6:
        return None
    if market.upper() == "SH" or code[:2] in {"60", "68", "90"}:
        return f"sh.{code}"
    if market.upper() == "SZ" or code[:2] in {"00", "30", "20"}:
        return f"sz.{code}"
    return None


@contextlib.contextmanager
def bs_session():
    """baostock 登录会话（全局串行 + 异常路径也保证 logout）。"""
    try:
        import baostock as bs
    except ImportError as exc:  # pragma: no cover - 依赖缺失时给出可操作指引
        raise ReferenceSourceError(
            "未安装 baostock，无法同步估值历史/上市退市日；请安装 baostock 后重试"
        ) from exc
    with _BS_LOCK:
        login = bs.login()
        if str(getattr(login, "error_code", "")) != "0":
            raise ReferenceSourceError(
                f"baostock 登录失败: {getattr(login, 'error_code', '')} "
                f"{getattr(login, 'error_msg', '')}"
            )
        try:
            yield bs
        finally:
            with contextlib.suppress(Exception):
                bs.logout()


def _rs_rows(rs) -> tuple[list[str], list[list[str]]]:
    if str(getattr(rs, "error_code", "")) != "0":
        raise ReferenceSourceError(
            f"baostock 查询失败: {getattr(rs, 'error_code', '')} "
            f"{getattr(rs, 'error_msg', '')}"
        )
    rows: list[list[str]] = []
    while rs.next():
        rows.append(list(rs.get_row_data()))
    return list(rs.fields), rows


def parse_valuation_rows(symbol: str, fields: list[str], rows: list[list[str]]) -> list[dict]:
    """baostock 估值行 → 契约行; 空日期行丢弃, 数值空串按 null。"""
    index = {name: i for i, name in enumerate(fields)}
    out: list[dict] = []
    for row in rows:
        raw_date = row[index["date"]] if "date" in index else ""
        try:
            day = date.fromisoformat(str(raw_date)[:10])
        except ValueError:
            continue
        out.append({
            "symbol": symbol,
            "announce_date": day,
            "close": _num(row[index["close"]]),
            "pe_ttm": _num(row[index["peTTM"]]),
            "pb_mrq": _num(row[index["pbMRQ"]]),
            "ps_ttm": _num(row[index["psTTM"]]),
            "pcf_ttm": _num(row[index["pcfNcfTTM"]]),
            "trade_status": _num(row[index["tradestatus"]]),
            "is_st": _num(row[index["isST"]]),
        })
    return out


def fetch_valuation(
    symbols: list[str], start: date, end: date,
) -> tuple[pl.DataFrame, dict]:
    """逐标的拉取日频估值 (串行)。返回 (帧, 统计)。"""
    pairs = [(s, _bs_code(s)) for s in symbols]
    skipped = [s for s, code in pairs if code is None]
    valid = [(s, code) for s, code in pairs if code is not None]
    frames: list[pl.DataFrame] = []
    failed: list[str] = []
    if not valid:
        return pl.DataFrame(schema=_VALUATION_SCHEMA), {
            "requested": len(symbols), "skipped": len(skipped), "failed": 0,
        }
    with bs_session() as bs:
        for index, (symbol, code) in enumerate(valid):
            if index:
                time.sleep(_BS_INTERVAL_S)
            try:
                rs = bs.query_history_k_data_plus(
                    code, _VALUATION_FIELDS,
                    start_date=start.isoformat(), end_date=end.isoformat(),
                    frequency="d", adjustflag="3",
                )
                fields, rows = _rs_rows(rs)
            except Exception as exc:  # noqa: BLE001 — 单标的失败不拖垮整批
                logger.warning("估值历史 %s 拉取失败: %s", symbol, exc)
                failed.append(symbol)
                continue
            parsed = parse_valuation_rows(symbol, fields, rows)
            if parsed:
                frames.append(_cast_schema(pl.DataFrame(parsed), _VALUATION_SCHEMA))
    frame = pl.concat(frames, how="vertical") if frames else pl.DataFrame(schema=_VALUATION_SCHEMA)
    return frame, {"requested": len(symbols), "skipped": len(skipped), "failed": len(failed)}


def parse_lifecycle_row(symbol: str, row: dict) -> list[dict]:
    """标的基本信息 → 上市/退市事件行。

    announce_date 取事件前一日/当日: 报告期式因子在"严格晚于公告日"才生效,
    上市日 -1 让上市首日可见 is_listed=1, 退市日当日仍可见 1、次日起翻 0。
    """
    ipo = str(row.get("ipoDate") or "")[:10]
    out = str(row.get("outDate") or "")[:10]
    events: list[dict] = []
    try:
        ipo_date = date.fromisoformat(ipo) if ipo else None
    except ValueError:
        ipo_date = None
    try:
        out_date = date.fromisoformat(out) if out else None
    except ValueError:
        out_date = None
    if ipo_date is not None:
        events.append({
            "symbol": symbol,
            "announce_date": ipo_date - timedelta(days=1),
            "ipo_date": ipo_date,
            "out_date": out_date,
            "is_listed": 1.0,
        })
    if out_date is not None:
        events.append({
            "symbol": symbol,
            "announce_date": out_date,
            "ipo_date": ipo_date,
            "out_date": out_date,
            "is_listed": 0.0,
        })
    return events


def fetch_lifecycle(symbols: list[str]) -> tuple[pl.DataFrame, dict]:
    pairs = [(s, _bs_code(s)) for s in symbols]
    skipped = [s for s, code in pairs if code is None]
    valid = [(s, code) for s, code in pairs if code is not None]
    rows: list[dict] = []
    failed: list[str] = []
    if valid:
        with bs_session() as bs:
            for index, (symbol, code) in enumerate(valid):
                if index:
                    time.sleep(_BS_INTERVAL_S)
                try:
                    fields, data = _rs_rows(bs.query_stock_basic(code=code))
                except Exception as exc:  # noqa: BLE001
                    logger.warning("标的基本信息 %s 拉取失败: %s", symbol, exc)
                    failed.append(symbol)
                    continue
                if not data:
                    continue
                rows.extend(parse_lifecycle_row(symbol, dict(zip(fields, data[0], strict=False))))
    frame = _cast_schema(pl.DataFrame(rows), _LIFECYCLE_SCHEMA) if rows else pl.DataFrame(
        schema=_LIFECYCLE_SCHEMA
    )
    return frame, {"requested": len(symbols), "skipped": len(skipped), "failed": len(failed)}


# ---------------------------------------------------------------------------
# 申万行业变迁
# ---------------------------------------------------------------------------

def _date_column(df: pl.DataFrame, name: str) -> pl.DataFrame:
    """把 Excel 里的日期列 (可能是字符串/日期/时间戳) 统一为 Date。"""
    dtype = df.schema[name]
    if dtype == pl.Date:
        return df
    if isinstance(dtype, pl.Datetime):
        return df.with_columns(pl.col(name).dt.date().alias(name))
    return df.with_columns(
        pl.col(name).cast(pl.Utf8).str.slice(0, 10).str.to_date(strict=False).alias(name)
    )


def parse_sw_industry(raw: pl.DataFrame) -> pl.DataFrame:
    """申万公开 XLS 的 DataFrame → 契约行 (纯函数, 便于固定样本测试)。

    必需列: 股票代码 / 计入日期 / 行业代码; 更新日期可选。
    行业代码补足 6 位后取前 2 位 + "0000" 为一级、前 4 位 + "00" 为二级
    (申万一级 480000 / 二级 480300), 直接截断无法与官方指数 join。
    """
    rename = {
        "股票代码": "symbol_code", "计入日期": "announce_date",
        "行业代码": "industry_code", "更新日期": "update_date",
    }
    df = raw.rename({k: v for k, v in rename.items() if k in raw.columns})
    missing = [name for name in ("symbol_code", "announce_date", "industry_code")
               if name not in df.columns]
    if missing:
        raise ReferenceSourceError(
            f"申万表结构变了, 缺列 {missing}; 实际列={list(raw.columns)}"
        )
    df = df.with_columns(
        pl.col("symbol_code").cast(pl.Int64, strict=False).cast(pl.Utf8).str.zfill(6).alias("symbol"),
        pl.col("industry_code").cast(pl.Int64, strict=False).cast(pl.Utf8).str.zfill(6).alias("industry"),
    )
    df = _date_column(df, "announce_date")
    if "update_date" in df.columns:
        df = _date_column(df, "update_date")
    df = df.filter(
        pl.col("symbol").str.contains(r"^\d{6}$")
        & pl.col("industry").str.contains(r"^\d{6}$")
        & pl.col("announce_date").is_not_null()
    )
    if df.is_empty():
        return pl.DataFrame(schema=_SW_SCHEMA)
    first = pl.col("symbol").str.slice(0, 1)
    df = df.with_columns(
        pl.col("industry").str.slice(0, 2).add("0000").cast(pl.Int32).alias("l1_code"),
        pl.col("industry").str.slice(0, 4).add("00").cast(pl.Int32).alias("l2_code"),
        pl.col("industry").cast(pl.Int32).alias("industry_code"),
        pl.format(
            "{}.{}",
            pl.col("symbol"),
            pl.when(first.is_in(["6", "9"])).then(pl.lit("SH"))
            .when(first.is_in(["4", "8"])).then(pl.lit("BJ"))
            .otherwise(pl.lit("SZ")),
        ).alias("symbol"),
    )
    columns = ["symbol", "announce_date", "industry_code", "l1_code", "l2_code"]
    if "update_date" in df.columns:
        columns.append("update_date")
    out = df.select(columns)
    return _cast_schema(out, _SW_SCHEMA).unique(
        subset=["symbol", "announce_date"], keep="last"
    ).sort(["symbol", "announce_date"])


def fetch_sw_industry(url: str = _SW_URL) -> pl.DataFrame:
    """下载并解析申万行业分类 XLS。"""
    try:
        response = httpx.get(
            url, timeout=60.0, follow_redirects=True,
            headers={"User-Agent": "Mozilla/5.0"},
        )
        response.raise_for_status()
    except httpx.HTTPError as exc:
        raise ReferenceSourceError(
            f"申万分类文件下载失败: {type(exc).__name__}: {exc}。"
            "若为本机 CA 过旧导致的 SSL 握手失败, 先升级 certifi 或检查代理"
        ) from exc
    try:
        raw = pl.read_excel(io.BytesIO(response.content), engine="calamine")
    except Exception as exc:  # 二进制结构异常必须显式报错
        raise ReferenceSourceError(f"申万分类文件解析失败: {exc}") from exc
    return parse_sw_industry(raw)


# ---------------------------------------------------------------------------
# ST 名单 (东财风险警示板 + 北交所名称筛)
# ---------------------------------------------------------------------------

_EM_CLIST_URL = "https://push2.eastmoney.com/api/qt/clist/get"
# 东财服务端单页硬上限 100, 传更大的 pz 也只回 100 条; 必须按 total 翻页,
# 不能用「返回条数 < pz」判断结束 (会把 375 只 ST 截成 100 只)。
_EM_PAGE_SIZE = 100
_EM_MAX_PAGES = 200


def _em_clist_all(fs: str, fields: str) -> list[dict]:
    rows: list[dict] = []
    page = 1
    while page <= _EM_MAX_PAGES:
        params = {
            "pn": page, "pz": _EM_PAGE_SIZE, "po": 1, "np": 1,
            "fltt": 2, "invt": 2, "fid": "f12", "fs": fs, "fields": fields,
        }
        try:
            response = httpx.get(
                _EM_CLIST_URL, params=params, timeout=20.0,
                headers={"User-Agent": "Mozilla/5.0", "Referer": "https://quote.eastmoney.com/"},
            )
            response.raise_for_status()
            payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise ReferenceSourceError(f"东财 ST 名单请求失败: {exc}") from exc
        data = payload.get("data") or {}
        diff = data.get("diff") or []
        if isinstance(diff, dict):
            diff = list(diff.values())
        if not diff:
            break
        rows.extend(item for item in diff if isinstance(item, dict))
        total = int(data.get("total") or 0)
        if total and len(rows) >= total:
            break
        page += 1
        time.sleep(_ST_INTERVAL_S)
    return rows


def parse_st_rows(rows: list[dict], day: date, *, bj: bool) -> list[dict]:
    """东财 clist 行 → ST 名单行; 身份字段异常直接报错, 不静默漏标的。"""
    out: list[dict] = []
    for rec in rows:
        code = str(rec.get("f12") or "").strip()
        market_id = rec.get("f13")
        name = str(rec.get("f14") or "").strip()
        if len(code) != 6 or not code.isdigit() or isinstance(market_id, bool) \
                or market_id not in (0, 1):
            raise ReferenceSourceError(
                f"东财 clist 返回了认不出的代码/市场号: f12={code!r} f13={market_id!r}"
            )
        if not name:
            raise ReferenceSourceError(f"东财 clist 里 {code} 没有名称, ST 判定不能继续")
        if bj and "ST" not in name.upper():
            continue
        # 风险警示板除 ST/*ST 外还含退市整理等「风险警示」标的; 名称里没有 ST
        # 时保留但标注类型, 不能因为名称不含 ST 就静默漏掉整只标的。
        market = "BJ" if bj else ("SH" if market_id == 1 else "SZ")
        out.append({
            "symbol": f"{code}.{market}",
            "announce_date": day,
            "name": name,
            "st_type": (
                "*ST" if name.startswith("*")
                else "ST" if "ST" in name.upper()
                else "风险警示"
            ),
            "is_st": 1.0,
        })
    return out


def fetch_st_list(day: date) -> tuple[pl.DataFrame, dict]:
    shsz = _em_clist_all("m:0+f:4,m:1+f:4", "f12,f13,f14")
    bj_rows = _em_clist_all("m:0+t:81+s:2048", "f12,f13,f14")
    if not shsz or not bj_rows:
        raise ReferenceSourceError(
            f"东财风险警示板 {len(shsz)} 条、北交所全表 {len(bj_rows)} 条, "
            "有一边为空, 不能当成沪深京完整名单"
        )
    rows = parse_st_rows(shsz, day, bj=False) + parse_st_rows(bj_rows, day, bj=True)
    if not rows:
        raise ReferenceSourceError("ST 名单为空, 不能当成完整快照")
    if len({row["symbol"] for row in rows}) != len(rows):
        raise ReferenceSourceError("ST 名单代码重复, 不能当成完整快照")
    return _cast_schema(pl.DataFrame(rows), _ST_SCHEMA), {"rows": len(rows)}


# ---------------------------------------------------------------------------
# 同步编排
# ---------------------------------------------------------------------------

def _symbol_list(symbols: list[str] | None) -> list[str]:
    return sorted({str(s).strip().upper() for s in (symbols or []) if str(s).strip()})


def sync_valuation(
    data_dir: Path, *, symbols: list[str] | None, start: date | None = None,
    end: date | None = None, days: int | None = None, limit: int | None = None,
) -> dict:
    end = end or cn_today()
    window = max(1, min(int(days or _DEFAULT_VALUATION_DAYS), _MAX_VALUATION_DAYS))
    start = start or end - timedelta(days=window)
    if (end - start).days > _MAX_VALUATION_DAYS:
        start = end - timedelta(days=_MAX_VALUATION_DAYS)
    if start > end:
        raise ValueError("start 不能晚于 end")
    wanted = _symbol_list(symbols)
    if limit and limit > 0:
        wanted = wanted[: int(limit)]
    if not wanted:
        raise ValueError("估值同步需要标的列表")
    frame, stats = fetch_valuation(wanted, start, end)
    total = _write_table(data_dir, VALUATION_TABLE, frame)
    logger.info(
        "估值历史同步完成: %s~%s 请求 %d / 跳过 %d / 失败 %d → %d 行",
        start, end, stats["requested"], stats["skipped"], stats["failed"], total,
    )
    return {
        "table": VALUATION_TABLE, "rows": total, "fetched": len(frame),
        "start": str(start), "end": str(end), **stats,
    }


def sync_sw_industry(data_dir: Path, url: str = _SW_URL) -> dict:
    frame = fetch_sw_industry(url)
    total = _replace_table(data_dir, SW_TABLE, frame)
    logger.info("申万行业变迁同步完成: %d 行 → %d 行", len(frame), total)
    return {"table": SW_TABLE, "rows": total, "fetched": len(frame)}


def sync_lifecycle(
    data_dir: Path, *, symbols: list[str] | None, limit: int | None = None,
) -> dict:
    wanted = _symbol_list(symbols)
    if limit and limit > 0:
        wanted = wanted[: int(limit)]
    if not wanted:
        raise ValueError("上市退市状态同步需要标的列表")
    frame, stats = fetch_lifecycle(wanted)
    total = _write_table(data_dir, LIFECYCLE_TABLE, frame)
    logger.info(
        "上市退市状态同步完成: 请求 %d / 跳过 %d / 失败 %d → %d 行",
        stats["requested"], stats["skipped"], stats["failed"], total,
    )
    return {"table": LIFECYCLE_TABLE, "rows": total, "fetched": len(frame), **stats}


def sync_st_list(data_dir: Path, day: date | None = None) -> dict:
    target = day or cn_today()
    frame, stats = fetch_st_list(target)
    total = _write_table(data_dir, ST_TABLE, frame)
    logger.info("ST 名单同步完成: %s → %d 只 / 表内 %d 行", target, stats["rows"], total)
    return {"table": ST_TABLE, "rows": total, "fetched": len(frame), "date": str(target)}


def sync_table(
    data_dir: Path, table: str, *, symbols: list[str] | None = None,
    start: date | None = None, end: date | None = None,
    days: int | None = None, limit: int | None = None, url: str | None = None,
) -> dict:
    """统一入口; 未知表名直接拒绝, 不做模糊匹配。"""
    if table == VALUATION_TABLE:
        return sync_valuation(
            data_dir, symbols=symbols, start=start, end=end, days=days, limit=limit,
        )
    if table == SW_TABLE:
        return sync_sw_industry(data_dir, url=url or _SW_URL)
    if table == LIFECYCLE_TABLE:
        return sync_lifecycle(data_dir, symbols=symbols, limit=limit)
    if table == ST_TABLE:
        return sync_st_list(data_dir, day=end or start)
    raise ValueError(f"未知参考数据表: {table!r}")


# ---------------------------------------------------------------------------
# 查询
# ---------------------------------------------------------------------------

def sw_as_of(data_dir: Path, symbol: str, as_of: date) -> dict | None:
    """某只股票在 as_of 日所属的申万行业 (取不晚于该日的最后一次调整)。"""
    frame = load_table(data_dir, SW_TABLE)
    if frame.is_empty():
        return None
    sub = frame.filter(
        (pl.col("symbol") == symbol) & (pl.col("announce_date") <= as_of)
    ).sort("announce_date")
    if sub.is_empty():
        return None
    row = sub.tail(1).row(0, named=True)
    return {
        "symbol": symbol,
        "as_of": str(as_of),
        "industry_code": row.get("industry_code"),
        "l1_code": row.get("l1_code"),
        "l2_code": row.get("l2_code"),
        "since": str(row.get("announce_date")),
    }


def st_list(data_dir: Path, day: date | None = None) -> pl.DataFrame:
    """某日 ST 名单; 缺日取表内最新一天 (不把空当成「没有 ST」)。"""
    frame = load_table(data_dir, ST_TABLE)
    if frame.is_empty():
        return frame
    target = day or frame["announce_date"].max()
    return frame.filter(pl.col("announce_date") == target).sort("symbol")


def lifecycle_of(data_dir: Path, symbol: str) -> dict | None:
    frame = load_table(data_dir, LIFECYCLE_TABLE)
    if frame.is_empty():
        return None
    sub = frame.filter(pl.col("symbol") == symbol).sort("announce_date")
    if sub.is_empty():
        return None
    ipo = sub["ipo_date"].drop_nulls()
    out = sub["out_date"].drop_nulls()
    latest = sub.tail(1)
    return {
        "symbol": symbol,
        "ipo_date": str(ipo.min()) if len(ipo) else None,
        "out_date": str(out.max()) if len(out) else None,
        "listed": bool((latest["is_listed"][0] or 0) > 0),
    }


def table_status(data_dir: Path) -> dict[str, dict]:
    """各表覆盖情况 (行数/标的数/日期范围), 供状态卡展示。"""
    out: dict[str, dict] = {}
    for table, label in TABLES.items():
        frame = load_table(data_dir, table)
        info = {
            "label": label, "hint": TABLE_HINTS.get(table, ""),
            "rows": 0, "symbols": 0, "start": None, "end": None,
        }
        if not frame.is_empty() and "announce_date" in frame.columns:
            dates = frame["announce_date"].drop_nulls()
            info.update(
                rows=len(frame),
                symbols=int(frame["symbol"].n_unique()) if "symbol" in frame.columns else 0,
                start=str(dates.min()) if len(dates) else None,
                end=str(dates.max()) if len(dates) else None,
            )
        out[table] = info
    return out
