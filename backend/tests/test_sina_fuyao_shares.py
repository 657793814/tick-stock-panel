"""同花顺财务路由的股本补齐契约：shares 委托新浪，其他表不动。"""
from __future__ import annotations

import polars as pl
import pytest

from app.data_providers.base import ProviderRequestError
from app.plugins.fuyao.provider import FuyaoProvider
from app.plugins.sina import provider as sina_provider


def test_fuyao_shares_delegates_to_sina(monkeypatch):
    calls: list[tuple[str, list[str], bool]] = []

    class FakeSina:
        def get_financials(self, table, symbols, latest_only=True, on_progress=None):
            calls.append((table, symbols, latest_only))
            return pl.DataFrame({
                "symbol": symbols,
                "period_end": ["2026-10-26"],
                "announce_date": ["2026-10-21"],
                "float_shares": [100.0],
            })

        def close(self):
            pass

    monkeypatch.setattr(sina_provider, "SinaProvider", FakeSina)
    frame = FuyaoProvider().get_financials("shares", ["601998.SH"], latest_only=False)
    assert frame["symbol"].to_list() == ["601998.SH"]
    assert calls == [("shares", ["601998.SH"], False)]


def test_fuyao_shares_delegation_failure_is_fail_closed(monkeypatch):
    class FailingSina:
        def get_financials(self, table, symbols, latest_only=True, on_progress=None):
            raise ProviderRequestError("模拟新浪股本失败")

        def close(self):
            pass

    monkeypatch.setattr(sina_provider, "SinaProvider", FailingSina)
    with pytest.raises(ProviderRequestError):
        FuyaoProvider().get_financials("shares", ["601998.SH"])
