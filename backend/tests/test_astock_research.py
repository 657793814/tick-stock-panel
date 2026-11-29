"""研究数据服务定向测试: 端点口径、单位、缓存、失败隔离。全部使用固定样本, 不访问网络。"""
from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from app.services import astock_research as research


@pytest.fixture(autouse=True)
def _isolated_cache(monkeypatch):
    """用进程内字典替代真实缓存, 避免残留 Redis 命中影响断言。"""
    store: dict = {}
    monkeypatch.setattr(research.cache_store, "get_json", lambda ns, key: store.get(key))
    monkeypatch.setattr(
        research.cache_store, "set_json",
        lambda ns, key, value, ttl: store.__setitem__(key, value),
    )
    yield


def test_reports_normalizes_and_caches(monkeypatch):
    calls: list[dict] = []
    store: dict = {}
    monkeypatch.setattr(research.cache_store, "get_json", lambda ns, key: store.get(key))
    monkeypatch.setattr(
        research.cache_store, "set_json",
        lambda ns, key, value, ttl: store.__setitem__(key, value),
    )

    def fake_get(url, params, headers, timeout=15.0, retries=2):
        calls.append(params)
        return SimpleNamespace(json=lambda: {
            "data": [{
                "publishDate": "2026-11-20 00:00:00", "title": "景气向上", "orgSName": "中信",
                "emRatingName": "买入", "predictThisYearEps": "1.20", "predictNextYearEps": "1.50",
                "infoCode": "ABC123", "indvInduName": "电子",
            }],
        })

    monkeypatch.setattr(research, "_throttled_get", fake_get)
    first = research.query("reports", {"symbol": "600519.SH", "page": 1, "size": 50})
    second = research.query("reports", {"symbol": "600519.SH", "page": 1, "size": 50})
    assert calls == [calls[0]]
    assert first == second
    row = first["rows"][0]
    assert row["code"] == "600519"
    assert row["date"] == "2026-11-20"
    assert row["eps_current"] == 1.2
    assert row["pdf_url"] == "https://pdf.dfcfw.com/pdf/H3_ABC123_1.pdf"
    assert first["source"] == "eastmoney"


def test_reports_reject_bad_symbol():
    with pytest.raises(ValueError):
        research.query("reports", {"symbol": "abc"})


def test_limit_pool_price_unit_and_empty_day(monkeypatch):
    monkeypatch.setattr(research, "_throttled_get", lambda *a, **k: SimpleNamespace(json=lambda: {
        "data": {"pool": [{
            "c": "600519", "n": "贵州茅台", "p": 1472360, "zdp": 10.0,
            "amount": 1e8, "ltsz": 2e11, "hs": 1.2, "lbc": 2,
            "fbt": 92500, "lbt": 143000, "fund": 5e7, "zbc": 1,
            "hybk": "白酒", "zttj": {"days": 3, "ct": 2},
        }]},
    }))
    result = research.query("limit_pool", {"pool": "zt", "date": "20261127"})
    row = result["rows"][0]
    assert row["price"] == pytest.approx(1472.36)   # 原始值 /1000
    assert row["first_seal"] == "09:25:00"
    assert row["seal_fund"] == 5e7
    assert row["zt_stat"] == "3天2板"

    monkeypatch.setattr(research, "_throttled_get", lambda *a, **k: SimpleNamespace(json=lambda: {"data": None}))
    empty = research.query("limit_pool", {"pool": "zt", "date": "20261128"})
    assert empty["rows"] == []


def test_events_builds_filter_and_distinguishes_failure(monkeypatch):
    captured: dict = {}

    def fake_datacenter(report, filter_expr, **kwargs):
        captured.update(report=report, filter=filter_expr, kwargs=kwargs)
        return [{
            "SECURITY_CODE": "600519", "SECURITY_NAME_ABBR": "贵州茅台",
            "NOTICE_DATE": "2026-11-01T00:00:00", "REPORT_DATE": "2026-09-30T00:00:00",
            "PREDICT_FINANCE": "营业收入", "PREDICT_TYPE": "略增",
            "INCREASE_JZ": "25.91", "PREDICT_AMT_LOWER": 3.8e8, "PREDICT_AMT_UPPER": 4.2e8,
        }]

    monkeypatch.setattr(research, "fetch_datacenter", fake_datacenter)
    result = research.query("events", {
        "event": "forecast", "symbol": "600519.SH",
        "start": "2026-01-01", "end": "2026-12-31", "limit": 20,
    })
    assert captured["report"] == "RPT_PUBLIC_OP_NEWPREDICT"
    assert "(SECURITY_CODE='600519')" in captured["filter"]
    # 预告的区间过滤必须走公告日: REPORT_DATE 是报告期 (季度末), 用它会把
    # 「最近一周披露的预告」全部筛掉 (实测 2026-11-20~28 返回 0 行)。
    assert "(NOTICE_DATE>='2026-01-01')" in captured["filter"]
    assert "(NOTICE_DATE<='2026-12-31')" in captured["filter"]
    row = result["rows"][0]
    assert row["notice_date"] == "2026-11-01"
    assert row["metric"] == "营业收入"
    assert row["predict_type"] == "略增"
    assert row["yoy_mid"] == pytest.approx(25.91)
    assert row["amount_low"] == pytest.approx(3.8e8)

    monkeypatch.setattr(research, "fetch_datacenter", lambda *a, **k: None)
    with pytest.raises(research.ResearchSourceError):
        research.query("events", {"event": "survey", "start": "2026-11-01"})


def test_macro_calendar_slices_dedupes_and_filters(monkeypatch):
    base = int(datetime(2026, 11, 20, tzinfo=timezone.utc).timestamp())  # noqa: UP017 — 兼容 3.11

    def fake_get(url, params, headers, timeout=15.0, retries=2):
        return SimpleNamespace(json=lambda: {
            "code": 20000,
            "data": {"items": [
                {"id": 1, "public_date": base + 3600, "importance": 3, "country": "中国",
                 "title": "PMI", "calendar_type": "FD", "actual": "50.1"},
                {"id": 2, "public_date": base + 7200, "importance": 1, "country": "美国",
                 "title": "CPI", "calendar_type": "FE"},
            ]},
        })

    monkeypatch.setattr(research, "_throttled_get", fake_get)
    result = research.query("macro_calendar", {
        "start": "2026-11-20", "end": "2026-11-20", "country": "中国", "min_importance": 2,
    })
    assert len(result["rows"]) == 1
    assert result["rows"][0]["title"] == "PMI"
    assert result["rows"][0]["kind"] == "data"


def test_macro_calendar_rejects_long_window():
    with pytest.raises(ValueError):
        research.query("macro_calendar", {"start": "2026-01-01", "end": "2026-12-31"})


def test_extension_registers_router():
    from app.custom import astock_research as extension

    registered = []

    class Registrar:
        def include_router(self, router):
            registered.append(router)

    extension.setup(Registrar())
    assert registered and registered[0].prefix == "/api/astock-research"
