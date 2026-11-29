"""趋势研判与智能选股的口径测试。

只测纯计算: 打分方向、状态分档、样本窗口边界、风险过滤与涨跌幅口径。
不触网、不读 parquet, 用合成 K 线覆盖。
"""
from __future__ import annotations

from datetime import date, timedelta

import polars as pl
import pytest

from app.services import recommend, trend


def _series(n: int, *, step: float, start: float = 10.0, ma_gap: float = 0.02) -> list[dict]:
    """构造单边走势的 K 线: step>0 上行, step<0 下行。"""
    rows: list[dict] = []
    price = start
    for i in range(n):
        rows.append({
            "date": (date(2025, 1, 1) + timedelta(days=i)).isoformat(),
            "open": price,
            "high": price * 1.01,
            "low": price * 0.99,
            "close": price,
            "volume": 1_000_000.0,
            "ma5": price * (1 + ma_gap * 0.5),
            "ma20": price * (1 - ma_gap * 0.5),
            "ma60": price * (1 - ma_gap * 1.5),
            "macd_hist": price * 0.004 * (1 if step > 0 else -1),
            "rsi_14": 62.0 if step > 0 else 38.0,
            "vol_ratio_5d": 1.3 if step > 0 else 0.8,
            "turnover_rate": 3.0,
            "change_pct": step,
            "atr_14": price * 0.02,
            "amount": 2e8,
            "consecutive_limit_ups": 0.0,
            "market_cap": 8e9,
        })
        price *= 1 + step
    return rows


def test_uptrend_scores_positive_and_downtrend_negative():
    up = trend.analyze_frame(pl.DataFrame(_series(160, step=0.004)), "600519.SH")
    down = trend.analyze_frame(pl.DataFrame(_series(160, step=-0.004)), "600519.SH")

    assert up["score"] is not None and up["score"] > 20
    assert up["state"] in {"weak_bull", "strong_bull"}
    assert down["score"] is not None and down["score"] < -20
    assert down["state"] in {"weak_bear", "strong_bear"}


def test_component_contributions_sum_to_score():
    result = trend.analyze_frame(pl.DataFrame(_series(160, step=0.004)), "600519.SH")
    total = sum(item["contribution"] for item in result["components"])
    assert total == pytest.approx(result["score"], abs=0.1)


def test_missing_ma_columns_returns_no_state_instead_of_guessing():
    rows = _series(160, step=0.004)
    for row in rows:
        for col in ("ma5", "ma20", "ma60"):
            row.pop(col)
    result = trend.analyze_frame(pl.DataFrame(rows), "600519.SH")
    # 没有均线就不打分, 不拿其它因子硬凑一个状态
    assert result["state"] is None
    assert any("均线" in w for w in result["warnings"])


def test_empty_frame_is_explicitly_unavailable():
    result = trend.analyze_frame(pl.DataFrame(), "600519.SH")
    assert result["bars"] == 0
    assert result["score"] is None
    assert result["warnings"]


def test_bucket_stats_excludes_unfinished_windows():
    rows = _series(120, step=0.004)
    five = trend.bucket_stats(rows, horizons=(5,), min_samples=1)["strong_bull"]["5"]
    # 最后 5 根没有走完 5 日窗口, 必须被排除
    assert five["samples"] <= len(rows) - 5
    assert five["up_prob"] > 0.5  # 单边上行时, 同状态后 5 日多数上涨


def test_bucket_stats_reports_unavailable_below_min_samples():
    rows = _series(60, step=0.004)
    stats = trend.bucket_stats(rows, horizons=(20,), min_samples=10_000)
    assert all(not item["available"] for state in stats.values() for item in state.values())


def test_classify_thresholds():
    assert trend.classify(60) == "strong_bull"
    assert trend.classify(20) == "weak_bull"
    assert trend.classify(0) == "neutral"
    assert trend.classify(-20) == "weak_bear"
    assert trend.classify(-60) == "strong_bear"


# ============ 智能选股 ============


def _pick_row(**overrides):
    base = {
        "symbol": "600519.SH", "name": "贵州茅台", "close": 100.0,
        "change_pct": 0.021, "amount": 3e8, "turnover_rate": 3.2,
        "vol_ratio_5d": 1.4, "ma5": 101.0, "ma20": 96.0, "ma60": 90.0,
        "macd_hist": 0.35, "atr_14": 2.0, "consecutive_limit_ups": 0.0,
        "market_cap": 1e10,
    }
    base.update(overrides)
    return base


def test_change_pct_fraction_is_normalized_to_percent():
    scored = recommend.score_candidate(_pick_row(change_pct=0.021))
    assert scored["detail"]["change_pct"] == pytest.approx(2.1, abs=1e-6)
    # 已是百分数时不再乘 100
    scored2 = recommend.score_candidate(_pick_row(change_pct=2.1))
    assert scored2["detail"]["change_pct"] == pytest.approx(2.1)

    board = recommend.build_board(
        pl.DataFrame([_pick_row(symbol="600519.SH", change_pct=0.021)]),
        as_of=date(2026, 11, 27),
    )
    item = board["groups"]["attack"]["items"][0]
    assert item["change_pct"] == pytest.approx(2.1, abs=1e-6)


def test_score_is_bounded_and_explainable():
    scored = recommend.score_candidate(_pick_row())
    assert 0 <= scored["score"] <= 100
    assert scored["components"]
    total = sum(c["contribution"] for c in scored["components"])
    assert total == pytest.approx(scored["score"] - 50, abs=0.5)


def test_st_and_illiquid_names_are_not_recommended():
    rows = [
        _pick_row(symbol="000001.SZ", name="*ST测试", amount=3e8),
        _pick_row(symbol="000002.SZ", name="小额成交", amount=1e7),
        _pick_row(symbol="000003.SZ", name="正常标的", amount=3e8),
    ]
    board = recommend.build_board(pl.DataFrame(rows), as_of=date(2026, 11, 27))
    picked = {item["symbol"] for group in board["groups"].values() for item in group["items"]}
    assert "000001.SZ" not in picked
    assert "000002.SZ" not in picked
    assert "000003.SZ" in picked


def test_consecutive_limit_up_goes_to_watch_with_risk_tag():
    row = _pick_row(symbol="000004.SZ", name="连板标的", consecutive_limit_ups=4.0, change_pct=0.10)
    board = recommend.build_board(pl.DataFrame([row]), as_of=date(2026, 11, 27))
    watch = board["groups"]["watch"]["items"]
    assert watch and watch[0]["symbol"] == "000004.SZ"
    assert any("涨停" in risk for risk in watch[0]["risks"])


def test_board_is_empty_and_explicit_when_snapshot_missing():
    board = recommend.build_board(pl.DataFrame(), as_of=date(2026, 11, 27))
    assert board["universe"] == 0
    assert board["warnings"]


def test_listing_date_map_tolerates_missing_columns():
    frame = pl.DataFrame({"symbol": ["600519.SH"]})
    assert recommend.listing_date_map(frame) == {}
