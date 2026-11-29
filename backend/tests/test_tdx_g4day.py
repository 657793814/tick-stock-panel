"""通达信官网盘后包插件：二进制口径、404 语义、provider 契约与能力声明。

测试全部使用内存构造的 zip 样本和假 fetch，不访问官网。
"""
from __future__ import annotations

import io
import struct
import zipfile
from datetime import date, datetime, timedelta

import polars as pl
import pytest

from app.data_providers.base import ProviderRequestError
from app.data_providers.capabilities import build_capability_matrix
from app.plugins.tdx_g4day import client as g4_client
from app.plugins.tdx_g4day.provider import TdxG4DayProvider


def _cod_record(code: str, seq: int, name: str) -> bytes:
    rec = bytearray(150)
    rec[0:6] = code.encode("ascii")
    struct.pack_into("<H", rec, 32, seq)
    rec[40:40 + len(name.encode("gbk"))] = name.encode("gbk")
    return bytes(rec)


def _md1_block(prev_close: float, open_: float, high: float, low: float, close: float,
               volume: int, amount: float) -> bytes:
    block = bytearray(512)
    struct.pack_into("<d", block, 4, prev_close)
    struct.pack_into("<4d", block, 12, open_, high, low, close)
    struct.pack_into("<Q", block, 56, volume)
    struct.pack_into("<d", block, 72, amount)
    return bytes(block)


def _make_zip(day: date, *, markets: tuple[str, ...] = ("sh", "sz", "bj"),
              include_zero_price: bool = True, corrupt_code: bool = False) -> bytes:
    tag = day.strftime("%Y%m%d")[2:]  # 官网文件名用 YYMMDD
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for market in markets:
            codes = {
                "sh": [("600519", "贵州茅台", 10.0, 11.0, 12.0, 9.5, 11.5, 123_456, 1_420_000.0)],
                "sz": [("000001", "平安银行", 10.0, 10.1, 10.5, 9.9, 10.2, 234_567, 2_380_000.0)],
                "bj": [("920000", "北证样本", 5.0, 5.1, 5.2, 4.9, 5.05, 12_345, 62_000.0)],
            }[market]
            if include_zero_price:
                # 通达信自编板块指数：整块为 0，不是可交易证券
                codes = [*codes, ("880001", "自编板块", 0.0, 0.0, 0.0, 0.0, 0.0, 0, 0.0)]
            cod = b"".join(_cod_record(code, i, name)
                           for i, (code, name, *_values) in enumerate(codes))
            if corrupt_code and market == "sh":
                cod = b"60\xff519" + cod[6:]  # 正确写入 zip，再让代码解码校验失败
            md1 = b"".join(_md1_block(*values) for _code, _name, *values in codes)
            zf.writestr(f"{market}{tag}.cod", cod)
            zf.writestr(f"{market}{tag}.md1", md1)
    return buf.getvalue()


@pytest.fixture(autouse=True)
def _small_market_floor(monkeypatch):
    """样本只放几条记录，测试期下调官网实测下限，不改变生产常量。"""
    monkeypatch.setattr(g4_client, "_MIN_PRICED", {"sh": 1, "sz": 1, "bj": 1})


def test_parse_package_normalizes_symbols_and_skips_zero_price():
    day = date(2026, 9, 18)
    rows = g4_client.parse_package(_make_zip(day), day)
    assert [r.symbol for r in rows] == ["600519.SH", "000001.SZ", "920000.BJ"]
    maotai = rows[0]
    assert maotai.name == "贵州茅台"
    assert maotai.close == 11.5
    assert maotai.volume == 123_456  # 股，转换在 provider 边界
    assert maotai.amount == 1_420_000.0


def test_parse_package_beijing_boundary_and_corruption(monkeypatch):
    before = date(2022, 5, 5)
    after = date(2022, 5, 6)
    assert [r.symbol for r in g4_client.parse_package(
        _make_zip(before, markets=("sh", "sz")), before,
    )] == ["600519.SH", "000001.SZ"]
    with pytest.raises(g4_client.TdxG4DayError, match="缺少"):
        g4_client.parse_package(_make_zip(after, markets=("sh", "sz")), after)

    with pytest.raises(g4_client.TdxG4DayError, match=r"ASCII|代码"):
        g4_client.parse_package(_make_zip(after, corrupt_code=True), after)

    with pytest.raises(g4_client.TdxG4DayError, match="zip"):
        g4_client.parse_package(b"not a zip", after)


def test_fetch_package_404_is_explicit_unavailable(monkeypatch):
    class _Resp:
        status_code = 404

        def raise_for_status(self):
            raise AssertionError("404 must not be treated as HTTP success")

    monkeypatch.setattr(g4_client.httpx, "get", lambda *a, **k: _Resp())
    with pytest.raises(g4_client.TdxG4DayUnavailableError, match="没有盘后包"):
        g4_client.fetch_package(date(2026, 9, 19))
    with pytest.raises(g4_client.TdxG4DayUnavailableError, match="保留范围"):
        g4_client.fetch_package(date(2020, 1, 2))


def test_provider_filters_symbols_and_converts_volume_to_lots(monkeypatch):
    monkeypatch.setattr(
        "app.plugins.tdx_g4day.provider.fetch_package", lambda d: _make_zip(d),
    )
    provider = TdxG4DayProvider()
    start = datetime(2026, 9, 18)
    frame = provider.get_daily(
        ["600519.SH", "920000.BJ"], start, datetime(2026, 9, 18, 23, 59),
        asset_type="stock",
    )
    assert frame.height == 2
    assert frame["symbol"].to_list() == ["600519.SH", "920000.BJ"]
    # 123456 股 → 1234 手；12345 股 → 123 手，向下取整
    assert frame["volume"].to_list() == [1234.0, 123.0]
    assert frame["amount"].to_list() == [1_420_000.0, 62_000.0]
    assert frame.schema["date"] == pl.Date

    etf = provider.get_daily([], start, start + timedelta(days=1), asset_type="etf")
    assert etf.is_empty()


def test_provider_skips_unavailable_days_in_range_but_fails_when_all_missing(monkeypatch):
    day1, day2 = date(2026, 9, 18), date(2026, 9, 19)

    def _fetch(day):
        if day == day1:
            raise g4_client.TdxG4DayUnavailableError("非交易日")
        return _make_zip(day2)

    monkeypatch.setattr("app.plugins.tdx_g4day.provider.fetch_package", _fetch)
    provider = TdxG4DayProvider()
    frame = provider.get_daily(
        [], datetime(2026, 9, 18), datetime(2026, 9, 19, 23, 59), asset_type="stock",
    )
    assert set(frame["date"].to_list()) == {day2}

    monkeypatch.setattr(
        "app.plugins.tdx_g4day.provider.fetch_package",
        lambda d: (_ for _ in ()).throw(g4_client.TdxG4DayUnavailableError("没有包")),
    )
    with pytest.raises(ProviderRequestError, match="没有可用数据"):
        provider.get_daily([], datetime(2026, 9, 18), datetime(2026, 9, 19), asset_type="stock")


def test_single_day_request_fails_closed_on_404(monkeypatch):
    def _fetch(_day):
        raise g4_client.TdxG4DayUnavailableError("当日包未发布")

    monkeypatch.setattr("app.plugins.tdx_g4day.provider.fetch_package", _fetch)
    with pytest.raises(g4_client.TdxG4DayUnavailableError):
        TdxG4DayProvider().get_daily([], datetime(2026, 9, 19), datetime(2026, 9, 19, 23, 59))


def test_declares_daily_in_capability_matrix():
    matrix = build_capability_matrix({"daily_data_provider": "tdx_g4day"}, "none")
    daily = next(c for c in matrix["capabilities"] if c["id"] == "daily")
    assert "tdx_g4day" in [c["name"] for c in daily["candidates"]]
    assert daily["usable"] is True
