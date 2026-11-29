"""参考数据同步: 申万/估值/ST/上市退市 的归一、落盘与点时门控测试。

全部使用固定样本与假取数器, 不联网。重点验证:
- 申万 XLS 列名/代码补位/一级二级派生/市场后缀;
- 估值空值、坏日期、北交所跳过的解析口径;
- 上市/退市事件的前一日/当日 announce_date 设计;
- 落盘合并幂等、空拉取不覆盖历史;
- 经 attach_fundamental_factors 后 T+1 生效、报告期前向填充、ST fill 只从覆盖日起。
"""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import polars as pl
import pytest

from app.backtest.fundamentals import (
    FUNDAMENTAL_FACTOR_NAMES,
    attach_fundamental_factors,
    load_fundamental_snapshots,
)
from app.services import reference_sync as ref


@pytest.fixture()
def data_dir(tmp_path: Path) -> Path:
    return tmp_path


def _panel(start: date, days: int, symbols: tuple[str, ...] = ("600000.SH",)) -> pl.DataFrame:
    rows = []
    for offset in range(days):
        for symbol in symbols:
            rows.append({
                "symbol": symbol,
                "date": start + timedelta(days=offset),
                "close": 10.0,
                "volume": 1000.0,
            })
    return pl.DataFrame(rows).sort(["symbol", "date"])


# ---------------------------------------------------------------------------
# 解析
# ---------------------------------------------------------------------------

def test_parse_sw_industry_normalizes_codes_and_markets():
    raw = pl.DataFrame({
        "股票代码": ["000001", "600519", "830799"],
        "计入日期": ["1991-04-03", "2001-08-27", "2023-05-04"],
        "行业代码": ["440101", "480101", "801010"],
        "更新日期": ["2014-02-21", None, "2023-05-05"],
    })
    frame = ref.parse_sw_industry(raw)

    assert frame.height == 3
    assert set(frame["symbol"].to_list()) == {"000001.SZ", "600519.SH", "830799.BJ"}
    row = frame.filter(pl.col("symbol") == "000001.SZ").row(0, named=True)
    assert row["industry_code"] == 440101
    assert row["l1_code"] == 440000
    assert row["l2_code"] == 440100
    assert row["announce_date"] == date(1991, 4, 3)


def test_parse_sw_industry_accepts_numeric_codes():
    """Excel 常把代码读成整数: 1 → 000001, 不能因补位丢失前导零。"""
    raw = pl.DataFrame({
        "股票代码": [1, 600519],
        "计入日期": ["1991-04-03", "2001-08-27"],
        "行业代码": [440101, 480101],
    })
    frame = ref.parse_sw_industry(raw)
    assert set(frame["symbol"].to_list()) == {"000001.SZ", "600519.SH"}


def test_parse_sw_industry_rejects_schema_drift():
    with pytest.raises(ref.ReferenceSourceError, match="缺列"):
        ref.parse_sw_industry(pl.DataFrame({"股票代码": ["600519"], "行业代码": [480101]}))


def test_parse_valuation_rows_drops_bad_dates_and_keeps_nulls():
    fields = ["date", "code", "close", "peTTM", "pbMRQ", "psTTM", "pcfNcfTTM", "tradestatus", "isST"]
    rows = [
        ["2026-09-01", "sh.600000", "10.5", "12.3", "", "3.1", "-8.0", "1", "0"],
        ["", "sh.600000", "10.6", "12.4", "1.2", "3.2", "-8.1", "1", "0"],
        ["2026-09-02", "sh.600000", "10.7", "12.5", "1.3", "3.3", "-8.2", "0", "1"],
    ]
    parsed = ref.parse_valuation_rows("600000.SH", fields, rows)

    assert [r["announce_date"] for r in parsed] == [date(2026, 9, 1), date(2026, 9, 2)]
    assert parsed[0]["pb_mrq"] is None
    assert parsed[1]["trade_status"] == 0.0
    assert parsed[1]["is_st"] == 1.0


def test_parse_lifecycle_events_use_announce_offsets():
    events = ref.parse_lifecycle_row("600519.SH", {
        "ipoDate": "2001-08-27", "outDate": "", "status": "1",
    })
    assert len(events) == 1
    assert events[0]["announce_date"] == date(2001, 8, 26)
    assert events[0]["is_listed"] == 1.0

    delisted = ref.parse_lifecycle_row("000003.SZ", {
        "ipoDate": "1991-01-01", "outDate": "2007-06-01", "status": "0",
    })
    assert [e["is_listed"] for e in delisted] == [1.0, 0.0]
    assert delisted[1]["announce_date"] == date(2007, 6, 1)


def test_parse_st_rows_filters_bj_and_derives_type():
    rows = [
        {"f12": "600001", "f13": 1, "f14": "*ST测试"},
        {"f12": "000002", "f13": 0, "f14": "ST测试"},
    ]
    parsed = ref.parse_st_rows(rows, date(2026, 9, 1), bj=False)
    assert [r["symbol"] for r in parsed] == ["600001.SH", "000002.SZ"]
    assert [r["st_type"] for r in parsed] == ["*ST", "ST"]

    bj = ref.parse_st_rows(
        [{"f12": "830001", "f13": 0, "f14": "*ST北证"}, {"f12": "830002", "f13": 0, "f14": "正常股"}],
        date(2026, 9, 1), bj=True,
    )
    assert [r["symbol"] for r in bj] == ["830001.BJ"]


def test_parse_st_rows_rejects_unknown_identity():
    with pytest.raises(ref.ReferenceSourceError, match="认不出"):
        ref.parse_st_rows([{"f12": "60001", "f13": 1, "f14": "ST"}], date(2026, 9, 1), bj=False)
    with pytest.raises(ref.ReferenceSourceError, match="名称"):
        ref.parse_st_rows([{"f12": "600001", "f13": 1, "f14": ""}], date(2026, 9, 1), bj=False)


def test_em_clist_paginates_until_total_even_below_page_size(monkeypatch):
    """东财单页硬上限 100: 不能因返回 100 < pz 就提前结束 (会把 375 只截成 100)。"""
    pages = {1: 100, 2: 100, 3: 50}
    seen: list[int] = []

    class _Resp:
        def __init__(self, payload):
            self._payload = payload

        def raise_for_status(self):
            return None

        def json(self):
            return self._payload

    def _fake_get(url, params=None, timeout=None, headers=None):
        page = int(params["pn"])
        seen.append(page)
        count = pages.get(page, 0)
        start = sum(pages.get(i, 0) for i in range(1, page))
        diff = [{"f12": f"{start + i:06d}", "f13": 1, "f14": "ST"} for i in range(count)]
        return _Resp({"data": {"total": sum(pages.values()), "diff": diff}})

    monkeypatch.setattr(ref.httpx, "get", _fake_get)
    monkeypatch.setattr(ref.time, "sleep", lambda _s: None)
    rows = ref._em_clist_all("m:0+f:4", "f12,f13,f14")

    assert len(rows) == 250
    assert seen == [1, 2, 3]


# ---------------------------------------------------------------------------
# 落盘与同步
# ---------------------------------------------------------------------------

def test_sync_valuation_merges_and_skips_bj(data_dir, monkeypatch):
    calls: list[list[str]] = []

    def _fake(symbols, start, end):
        calls.append(list(symbols))
        frame = pl.DataFrame([
            {"symbol": "600000.SH", "announce_date": date(2026, 9, 1),
             "close": 10.0, "pe_ttm": 12.0, "pb_mrq": 1.2,
             "ps_ttm": 3.0, "pcf_ttm": 8.0, "trade_status": 1.0, "is_st": 0.0},
        ])
        return ref._cast_schema(frame, ref._VALUATION_SCHEMA), {
            "requested": len(symbols), "skipped": 1, "failed": 0,
        }

    monkeypatch.setattr(ref, "fetch_valuation", _fake)
    result = ref.sync_valuation(
        data_dir, symbols=["600000.SH", "830001.BJ"], start=date(2026, 9, 1), end=date(2026, 9, 2),
    )
    assert calls == [["600000.SH", "830001.BJ"]]
    assert result["rows"] == 1 and result["skipped"] == 1

    # 再同步同一行: 幂等, 不产生重复
    ref.sync_valuation(
        data_dir, symbols=["600000.SH"], start=date(2026, 9, 1), end=date(2026, 9, 2),
    )
    stored = ref.load_table(data_dir, ref.VALUATION_TABLE)
    assert stored.height == 1


def test_empty_fetch_does_not_wipe_history(data_dir, monkeypatch):
    frame = pl.DataFrame([{
        "symbol": "600000.SH", "announce_date": date(2026, 9, 1),
        "name": "*ST测试", "st_type": "*ST", "is_st": 1.0,
    }])
    ref._write_table(data_dir, ref.ST_TABLE, ref._cast_schema(frame, ref._ST_SCHEMA))

    monkeypatch.setattr(
        ref, "fetch_st_list",
        lambda day: (pl.DataFrame(schema=ref._ST_SCHEMA), {"rows": 0}),
    )
    result = ref.sync_st_list(data_dir, date(2026, 9, 2))
    assert result["rows"] == 1
    assert ref.load_table(data_dir, ref.ST_TABLE).height == 1


def test_table_status_reports_ranges(data_dir):
    frame = pl.DataFrame([{
        "symbol": "600000.SH", "announce_date": date(2026, 9, 1),
        "industry_code": 480101, "l1_code": 480000, "l2_code": 480100,
        "update_date": None,
    }])
    ref._write_table(data_dir, ref.SW_TABLE, ref._cast_schema(frame, ref._SW_SCHEMA))
    status = ref.table_status(data_dir)[ref.SW_TABLE]
    assert status["rows"] == 1 and status["start"] == "2026-09-01"


# ---------------------------------------------------------------------------
# 点时门控 (与 backtest/fundamentals 同一口径)
# ---------------------------------------------------------------------------

def test_sw_sync_replaces_stale_rows(data_dir, monkeypatch):
    """申万是完整历史快照: 上游删除/纠正的旧归属必须被清掉, 不能合并残留。"""
    first = pl.DataFrame([
        {"symbol": "600000.SH", "announce_date": date(2020, 1, 1),
         "industry_code": 440101, "l1_code": 440000, "l2_code": 440100, "update_date": None},
        {"symbol": "000001.SZ", "announce_date": date(2020, 1, 1),
         "industry_code": 480101, "l1_code": 480000, "l2_code": 480100, "update_date": None},
    ])
    monkeypatch.setattr(
        ref, "fetch_sw_industry",
        lambda url=ref._SW_URL: ref._cast_schema(first, ref._SW_SCHEMA),
    )
    ref.sync_sw_industry(data_dir)
    assert ref.load_table(data_dir, ref.SW_TABLE).height == 2

    second = first.head(1)
    monkeypatch.setattr(
        ref, "fetch_sw_industry",
        lambda url=ref._SW_URL: ref._cast_schema(second, ref._SW_SCHEMA),
    )
    ref.sync_sw_industry(data_dir)
    stored = ref.load_table(data_dir, ref.SW_TABLE)
    assert stored.height == 1
    assert stored["symbol"].to_list() == ["600000.SH"]


def test_valuation_factor_is_t_plus_one(data_dir, monkeypatch):
    rows = [
        {"symbol": "600000.SH", "announce_date": date(2026, 9, 1), "close": 10.0,
         "pe_ttm": 10.0, "pb_mrq": None, "ps_ttm": None, "pcf_ttm": None,
         "trade_status": 1.0, "is_st": 0.0},
        {"symbol": "600000.SH", "announce_date": date(2026, 9, 2), "close": 10.0,
         "pe_ttm": 11.0, "pb_mrq": None, "ps_ttm": None, "pcf_ttm": None,
         "trade_status": 1.0, "is_st": 0.0},
    ]
    ref._write_table(
        data_dir, ref.VALUATION_TABLE,
        ref._cast_schema(pl.DataFrame(rows), ref._VALUATION_SCHEMA),
    )
    panel = _panel(date(2026, 9, 1), 3)
    snapshots = load_fundamental_snapshots(data_dir, ["valuation_metrics"])
    out = attach_fundamental_factors(panel, snapshots, ["pe_ttm"]).sort("date")

    assert out["pe_ttm"].to_list() == [None, 10.0, 11.0]


def test_sw_industry_forward_fills_from_effective_date(data_dir):
    rows = [
        {"symbol": "600000.SH", "announce_date": date(2020, 1, 1),
         "industry_code": 440101, "l1_code": 440000, "l2_code": 440100, "update_date": None},
        {"symbol": "600000.SH", "announce_date": date(2021, 1, 1),
         "industry_code": 480101, "l1_code": 480000, "l2_code": 480100, "update_date": None},
    ]
    ref._write_table(data_dir, ref.SW_TABLE, ref._cast_schema(pl.DataFrame(rows), ref._SW_SCHEMA))
    panel = _panel(date(2020, 12, 31), 3)
    snapshots = load_fundamental_snapshots(data_dir, ["sw_industry_metrics"])
    out = attach_fundamental_factors(panel, snapshots, ["sw_l1_code"]).sort("date")

    # 1-1 计入, 1-2 起生效; 此前沿用 2020 年的一级行业
    assert out["sw_l1_code"].to_list() == [440000, 440000, 480000]


def test_lifecycle_is_listed_starts_on_ipo_and_ends_after_out(data_dir):
    rows = [
        {"symbol": "600000.SH", "announce_date": date(2026, 8, 31),
         "ipo_date": date(2026, 9, 1), "out_date": date(2026, 9, 3), "is_listed": 1.0},
        {"symbol": "600000.SH", "announce_date": date(2026, 9, 3),
         "ipo_date": date(2026, 9, 1), "out_date": date(2026, 9, 3), "is_listed": 0.0},
    ]
    ref._write_table(
        data_dir, ref.LIFECYCLE_TABLE,
        ref._cast_schema(pl.DataFrame(rows), ref._LIFECYCLE_SCHEMA),
    )
    panel = _panel(date(2026, 8, 31), 5)
    snapshots = load_fundamental_snapshots(data_dir, ["lifecycle_metrics"])
    out = attach_fundamental_factors(panel, snapshots, ["is_listed"]).sort("date")

    # 8-31 上市前 null; 9-1 上市日起 1; 9-3 退市日仍为 1; 9-4 起 0
    assert out["is_listed"].to_list() == [None, 1.0, 1.0, 1.0, 0.0]


def test_st_flag_fills_zero_only_after_coverage(data_dir):
    rows = [
        {"symbol": "600000.SH", "announce_date": date(2026, 9, 2),
         "name": "*ST测试", "st_type": "*ST", "is_st": 1.0},
    ]
    ref._write_table(data_dir, ref.ST_TABLE, ref._cast_schema(pl.DataFrame(rows), ref._ST_SCHEMA))
    panel = _panel(date(2026, 9, 1), 4)
    snapshots = load_fundamental_snapshots(data_dir, ["st_metrics"])
    out = attach_fundamental_factors(panel, snapshots, ["st_flag"]).sort("date")

    # 覆盖前 null (不能把"没同步"当成"不是 ST"); 9-3 起为 1, 其余覆盖日为 0
    assert out["st_flag"].to_list() == [None, 0.0, 1.0, 0.0]


def test_new_factors_are_registered():
    from app.factors.registry import get_factor

    for name in ("pe_ttm", "pb_mrq", "ps_ttm", "pcf_ttm", "st_flag",
                 "sw_l1_code", "sw_l2_code", "is_listed"):
        assert name in FUNDAMENTAL_FACTOR_NAMES
        assert get_factor(name) is not None


def test_extension_api_status_and_unknown_table(data_dir):
    from types import SimpleNamespace

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.custom import reference_data

    app = FastAPI()

    class _Registrar:
        def include_router(self, router):
            app.include_router(router)

    reference_data.setup(_Registrar())
    app.state.repo = SimpleNamespace(
        store=SimpleNamespace(data_dir=data_dir),
        get_instruments=lambda: pl.DataFrame(),
    )
    client = TestClient(app)

    status = client.get("/api/reference/status")
    assert status.status_code == 200
    assert set(status.json()["tables"]) == set(ref.TABLES)

    assert client.get("/api/reference/data/nope").status_code == 404
    assert client.post("/api/reference/sync/nope", json={}).status_code == 404
    assert client.get("/api/reference/sw?symbol=600000.SH").status_code == 404
    assert client.get("/api/reference/lifecycle?symbol=600000.SH").status_code == 404
