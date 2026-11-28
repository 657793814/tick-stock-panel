"""财务同步进度的回归: /status 的 progress 必须能回答「现在在同步哪张表、哪一步、多少只」。

此前前端只能靠 last_sync 时间戳推断"已同步 x/5 张表", 单张表内部 (全市场拉取动辄
数分钟) 完全没有可观测信息。本组用例锁定进度快照的语义:
  - 阶段与标的数由拉取层逐批上报, 不是按时间猜的;
  - pct 单调不减, 单表同步覆盖 0-100;
  - 数据源不支持 on_progress 时不报错 (旧插件兼容);
  - 同步结束后进度清空, 不留过期快照。
"""
from __future__ import annotations

from types import SimpleNamespace

import polars as pl
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import financials as financials_api
from app.services import financial_sync, preferences
from app.tickflow.capabilities import CapabilitySet


def _write_instruments(data_dir, symbols: list[str]) -> None:
    path = data_dir / "instruments" / "instruments.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    pl.DataFrame({"symbol": symbols}).write_parquet(path)


def _frame(symbols: list[str]) -> pl.DataFrame:
    return pl.DataFrame({
        "symbol": symbols,
        "period_end": ["2024-06-30"] * len(symbols),
        "revenue": [1.0] * len(symbols),
    })


class _StepRecorder(financial_sync.SyncProgress):
    """记录每次进度上报, 便于断言阶段序列与 pct 走向。"""

    def __init__(self) -> None:
        super().__init__()
        self.steps: list[dict] = []

    def step(self, table, phase, message, *, done=0, total=0):
        super().step(table, phase, message, done=done, total=total)
        snap = self.snapshot()
        if snap is not None:
            self.steps.append(snap)


@pytest.fixture
def scheduler(tmp_path, monkeypatch):
    """不落偏好文件、按 custom 源放行的调度器。"""
    monkeypatch.setattr(financial_sync, "_financial_is_custom", lambda: True)
    monkeypatch.setattr(preferences, "get_financial_sync_times", lambda: {})
    monkeypatch.setattr(preferences, "set_financial_sync_time", lambda table, ts: None)
    fs = financial_sync.FinancialScheduler()
    fs.start(tmp_path, CapabilitySet(), auto_schedule=False)
    fs._progress = _StepRecorder()
    return fs


def test_full_sync_reports_table_phase_and_symbol_counts(scheduler, tmp_path, monkeypatch):
    _write_instruments(tmp_path, ["600000.SH", "000001.SZ"])

    def fake_fetch(table, symbols, capset, latest_only=True, on_progress=None):
        if on_progress is not None:
            on_progress(0, len(symbols), "")
            on_progress(len(symbols), len(symbols), "")
        return _frame(symbols[:1])

    monkeypatch.setattr(financial_sync, "_fetch_table", fake_fetch)

    result = scheduler._run_body(None)

    assert set(result) == set(financial_sync.FINANCIAL_TABLES)
    steps = scheduler._progress.steps
    # 进度快照覆盖了每张表, 且带上「在干什么」的文字 (不是只有百分比)
    assert {s["table"] for s in steps} == set(financial_sync.FINANCIAL_TABLES)
    assert all(s["message"] for s in steps)
    assert all(s["table_total"] == len(financial_sync.FINANCIAL_TABLES) for s in steps)
    # 拉取阶段的 done/total 来自数据源的逐批上报
    assert any(s["done"] == 2 and s["total"] == 2 for s in steps)
    # pct 单调不减, 每张表都走到 done, 结束时到达 100
    pcts = [s["pct"] for s in steps]
    assert pcts == sorted(pcts)
    assert {"metrics", "income", "balance_sheet", "cash_flow", "shares"} <= {
        s["table"] for s in steps if s["phase"] == "done"
    }
    assert pcts[-1] == 100
    # 同步结束: 进度清空, 不留过期快照
    assert scheduler.progress is None
    assert set(scheduler.last_sync) == set(financial_sync.FINANCIAL_TABLES)


def test_single_table_sync_spans_full_range(scheduler, tmp_path, monkeypatch):
    _write_instruments(tmp_path, ["600000.SH"])

    def fake_fetch(table, symbols, capset, latest_only=True, on_progress=None):
        assert table == "income"
        on_progress(0, 1, "")
        on_progress(1, 1, "")
        return _frame(symbols)

    monkeypatch.setattr(financial_sync, "_fetch_table", fake_fetch)

    assert scheduler._run_body("income") == {"income": 1}
    steps = scheduler._progress.steps
    # 单表同步没有其它表可分摊, pct 必须覆盖到 100
    assert steps[0]["pct"] < steps[-1]["pct"]
    assert steps[-1]["pct"] == 100
    assert all(s["table_total"] == 1 for s in steps)


def test_invalid_table_is_rejected_without_progress(scheduler):
    assert scheduler._run_body("nope") == {}
    assert scheduler.progress is None


def test_progress_passed_to_provider_that_supports_it(tmp_path, monkeypatch):
    from app.data_providers import custom as custom_sources

    received: list[tuple[int, int, str]] = []

    class Provider:
        def get_financials(self, table, symbols, latest_only=True, *, on_progress=None):
            on_progress(1, 2, "按批拉取")
            received.append(("called", 1, 2))
            return _frame(symbols)

    monkeypatch.setattr(financial_sync, "_financial_is_custom", lambda: True)
    monkeypatch.setattr(preferences, "get_financial_provider", lambda: "custom-test")
    monkeypatch.setattr(custom_sources, "get_provider", lambda _name: Provider())

    calls: list[tuple[int, int, str]] = []
    df = financial_sync._fetch_table(
        "income", ["600000.SH", "000001.SZ"], CapabilitySet(),
        on_progress=lambda done, total, label: calls.append((done, total, label)),
    )

    assert df.height == 2
    assert calls == [(1, 2, "按批拉取")]


def test_progress_skipped_for_provider_without_callback(tmp_path, monkeypatch):
    """旧插件/第三方源不知道 on_progress: 不得因此拉取失败。"""
    from app.data_providers import custom as custom_sources

    class LegacyProvider:
        def get_financials(self, table, symbols, latest_only=True):
            return _frame(symbols)

    monkeypatch.setattr(financial_sync, "_financial_is_custom", lambda: True)
    monkeypatch.setattr(preferences, "get_financial_provider", lambda: "legacy")
    monkeypatch.setattr(custom_sources, "get_provider", lambda _name: LegacyProvider())

    df = financial_sync._fetch_table(
        "income", ["600000.SH"], CapabilitySet(),
        on_progress=lambda done, total, label: None,
    )

    assert df.height == 1


def test_fuyao_metrics_reports_per_symbol_progress(monkeypatch):
    """扶摇 metrics 逐只取指标是最慢的一段, 必须按标的数上报。"""
    from app.plugins.fuyao import provider as fp

    provider = fp.FuyaoProvider.__new__(fp.FuyaoProvider)
    monkeypatch.setattr(provider, "_get_client", lambda: SimpleNamespace(
        financial_indicators=lambda sym, report: [],
    ))
    monkeypatch.setattr(provider, "_fetch_statement_rows", lambda stmt, symbols, limit, *a: {
        sym: [{"period_end_ms": 0, "fiscal_period": "Q2", "fiscal_year": 2024}]
        for sym in symbols
    })
    monkeypatch.setattr(provider, "_derive_bps", lambda symbols: {})

    events: list[tuple[int, int, str]] = []
    provider._financial_metrics(
        ["600000.SH", "000001.SZ"],
        lambda done, total, label: events.append((done, total, label)),
    )

    assert events[0][2] == "预取利润表"
    assert events[-1] == (2, 2, "逐只取指标")
    assert any(label == "预取现金流量表" for _, _, label in events)


def test_status_exposes_progress(tmp_path):
    app = FastAPI()
    app.include_router(financials_api.router)
    app.state.capabilities = SimpleNamespace(has=lambda cap: True)
    app.state.repo = SimpleNamespace(store=SimpleNamespace(data_dir=tmp_path))
    app.state.financial_scheduler = SimpleNamespace(
        last_sync={"metrics": "2026-11-28T00:00:00+00:00"},
        is_syncing=True,
        progress={
            "table": "metrics",
            "table_index": 0,
            "table_total": 5,
            "phase": "fetch",
            "message": "拉取最新报告期 120/5400 只",
            "done": 120,
            "total": 5400,
            "pct": 18,
            "indeterminate": False,
            "started_at": "2026-11-28T00:00:00+00:00",
            "updated_at": "2026-11-28T00:00:05+00:00",
        },
    )

    body = TestClient(app).get("/api/financials/status").json()

    assert body["syncing"] is True
    assert body["progress"]["table"] == "metrics"
    assert body["progress"]["message"] == "拉取最新报告期 120/5400 只"
    assert body["progress"]["pct"] == 18


def test_status_progress_is_null_when_idle(tmp_path):
    app = FastAPI()
    app.include_router(financials_api.router)
    app.state.capabilities = SimpleNamespace(has=lambda cap: True)
    app.state.repo = SimpleNamespace(store=SimpleNamespace(data_dir=tmp_path))
    app.state.financial_scheduler = SimpleNamespace(
        last_sync={}, is_syncing=False, progress=None,
    )

    body = TestClient(app).get("/api/financials/status").json()

    assert body["syncing"] is False
    assert body["progress"] is None
