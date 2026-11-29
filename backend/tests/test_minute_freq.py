"""多周期分钟仓储与路由：1m 兼容、独立分区、周期隔离与非法周期拒绝。"""
from __future__ import annotations

from datetime import date, datetime

import polars as pl
import pytest

from app.data_providers.base import ProviderRequestError
from app.services import kline_sync
from app.tickflow.repository import DataStore, KlineRepository

_DAY = date(2026, 9, 18)


def _bars(freq: str) -> pl.DataFrame:
    step = int(freq[:-1])
    times = pl.datetime_range(
        datetime(2026, 9, 18, 9, 30), datetime(2026, 9, 18, 9, 30) + pl.duration(minutes=step * 2),
        f"{step}m", eager=True,
    )
    return pl.DataFrame({
        "symbol": ["600000.SH"] * 3,
        "datetime": times,
        "open": [10.0] * 3, "high": [10.1] * 3, "low": [9.9] * 3, "close": [10.05] * 3,
        "volume": [100.0] * 3, "amount": [1005.0] * 3,
    })


@pytest.fixture()
def repo(tmp_path):
    return KlineRepository(DataStore(tmp_path))


def test_freq_partitions_are_separate_and_1m_schema_unchanged(tmp_path):
    base = tmp_path / "kline_minute"
    assert kline_sync._write_minute_partition(_bars("1m"), base) == 3
    assert kline_sync._write_minute_partition(_bars("5m"), base, freq="5m") == 3

    one = base / "date=2026-09-18" / "part.parquet"
    five = tmp_path / "kline_minute_multi" / "freq=5m" / "date=2026-09-18" / "part.parquet"
    assert one.exists() and five.exists()
    assert "freq" not in pl.read_parquet(one).columns
    stored = pl.read_parquet(five)
    assert set(stored["freq"].to_list()) == {"5m"}


def test_repository_reads_only_requested_freq(repo):
    base = repo.store.data_dir / "kline_minute"
    kline_sync._write_minute_partition(_bars("1m"), base)
    kline_sync._write_minute_partition(_bars("5m"), base, freq="5m")

    one = repo.get_minute("600000.SH", _DAY)
    five = repo.get_minute("600000.SH", _DAY, freq="5m")
    assert one.height == 3 and "freq" not in one.columns
    assert five.height == 3 and set(five["freq"].to_list()) == {"5m"}
    assert repo.get_minute_batch(["600000.SH"], _DAY, freq="5m").height == 3
    assert repo.get_minute_range(
        ["600000.SH"], _DAY, _DAY, freq="5m",
    ).height == 3
    assert repo.get_minute_by_dates(["600000.SH"], [_DAY], freq="5m").height == 3


def test_invalid_freq_fails_closed(tmp_path):
    with pytest.raises(ValueError, match="不支持的分钟周期"):
        kline_sync._normalize_minute_freq("7m")
    with pytest.raises(ValueError, match="不支持的分钟周期"):
        kline_sync._write_minute_partition(_bars("1m"), tmp_path / "kline_minute", freq="7m")


def test_custom_provider_receives_requested_freq(monkeypatch):
    calls: list[str] = []

    class _Provider:
        def get_minute(self, symbols, start_time, end_time, asset_type, freq, on_chunk_done):
            calls.append(freq)
            return _bars("5m")

    monkeypatch.setattr(kline_sync, "_selected_minute_provider_name", lambda: "fake")
    monkeypatch.setattr(
        kline_sync, "_resolve_minute_provider", lambda _name: (_Provider(), False, None),
    )
    frame, fallback = kline_sync._try_custom_minute(
        ["600000.SH"], None, None, asset_type="stock", freq="5m",
    )
    assert calls == ["5m"]
    assert fallback is False
    assert frame.height == 3


def test_tickflow_fallback_rejects_non_1m(monkeypatch):
    monkeypatch.setattr(kline_sync, "_selected_minute_provider_name", lambda: "tickflow")
    with pytest.raises(ProviderRequestError, match="不支持 5m"):
        kline_sync.sync_minute_batch(
            ["600000.SH"], start_time=datetime(2026, 9, 18, 9, 30),
            end_time=datetime(2026, 9, 18, 15, 0), freq="5m",
        )
