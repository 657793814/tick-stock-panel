"""新浪财经数据源插件契约测试。

覆盖: 代码映射、行情 GB18030 行解析、股本/财务时点字段、报表 TSV / 指标 HTML /
股本结构 / 公告日期解析、K 线单位与窗口过滤、公告门控财务 canonical、估值字段透传、
百分数→小数、五档量股→手、时间戳北京墙钟、全市场分页、按标的补拉、指数补拉失败语义、
请求失败 fail-closed、datasets 边界、能力矩阵候选归属、qfq/hfq → 单事件 ex_factor 反推。
全部使用固定样本与假客户端, 不依赖真实网络。
"""
from __future__ import annotations

from datetime import date, datetime

import polars as pl
import pytest

from app.data_providers import custom as custom_sources
from app.data_providers.base import ProviderRequestError
from app.data_providers.capabilities import build_capability_matrix
from app.plugins.sina import provider as sina_provider
from app.plugins.sina.client import (
    SinaClient,
    SinaError,
    _to_float,
    from_code,
    parse_bulletin_dates,
    parse_indicator_html,
    parse_kline_rows,
    parse_profile_line,
    parse_quote_line,
    parse_share_history_html,
    parse_share_structure_html,
    parse_statement_tsv,
    profile_fields,
    quote_timestamp_ms,
    to_code,
    valuation_fields,
)
from app.plugins.sina.provider import (
    SinaProvider,
    _depth_row,
    _ex_factors_from_sina,
    _market_row,
    _quote_row,
)

# 2026-11-27 真实样本 (hq.sinajs.cn, 已转 UTF-8)
_QUOTE_TEXT = (
    '安徽凤凰,9.100,8.980,9.590,9.640,8.890,9.580,9.590,916788,8545484.280,'
    '10000,9.580,2918,9.570,2713,9.550,8614,9.500,1000,9.470,'
    '23217,9.590,10665,9.600,4600,9.650,7700,9.660,2000,9.670,'
    '2026-11-27,15:30:01,00,12.4497,0.0000,0,8300000,B,T'
)
_PROFILE_TEXT = (
    'A,ahfh,0.7200,0.5981,0.4764,7.5499,17.7826,9168,5759.3925,5759.3925,0,CNY,'
    '0.6613,0.5483,7.2000,1,6.4200,3.2391,0.4368,21.48,8.87,0.3,安徽凤凰'
)
_MARKET_SAMPLE = {
    "symbol": "bj920000", "code": "920000", "name": "安徽凤凰",
    "trade": "9.590", "pricechange": 0.61, "changepercent": 6.793,
    "settlement": "8.980", "open": "9.100", "high": "9.640", "low": "8.890",
    "volume": 916788, "amount": 8545484, "ticktime": "15:30:01",
    "per": 13.319, "pb": 1.27, "mktcap": 87921.12, "nmc": 55232.57,
    "turnoverratio": 1.59181,
}


class _FakeClient:
    """可编程假客户端: 避免任何真实网络请求。"""

    def __init__(self, *, quotes=None, pages=None, profiles=None, raise_on=None,
                 klines=None, statements=None, indicators=None, announcements=None,
                 share_history=None, universe=None):
        self.quotes = quotes or []
        self.pages = pages or []
        self.profiles = profiles or {}
        self.raise_on = raise_on
        self.klines = klines or {}
        self.statements = statements or {}
        self._indicators = indicators or {}
        self._announcements = announcements or {}
        self._share_history = share_history or {}
        self.universe = universe or []
        self.closed = False

    def quote(self, symbols):
        if self.raise_on == "quote":
            raise SinaError("模拟请求失败")
        return self.quotes

    def market_page(self, page, num=80):
        if self.raise_on == "market":
            raise SinaError("模拟请求失败")
        return self.pages[page - 1] if page - 1 < len(self.pages) else []

    def profile(self, symbol):
        return self.profiles.get(symbol, {})

    def kline(self, symbol, freq, datalen):
        if self.raise_on == "kline":
            raise SinaError("模拟请求失败")
        return self.klines.get((symbol, freq), [])

    def statement(self, table, symbol):
        if self.raise_on == "statement":
            raise SinaError("模拟请求失败")
        return self.statements.get((table, symbol), {})

    def indicators(self, symbol, year):
        return self._indicators.get((symbol, year), {})

    def announcements(self, symbol):
        return self._announcements.get(symbol, {})

    def share_history(self, symbol):
        return self._share_history.get(symbol, [])

    def close(self):
        self.closed = True


def _provider_with(client: _FakeClient) -> SinaProvider:
    provider = SinaProvider()
    provider._get_client = lambda: client  # type: ignore[method-assign]
    return provider


# ---- 代码映射 ----
@pytest.mark.parametrize("symbol,asset_type,expected", [
    ("600519.SH", "stock", "sh600519"),
    ("000001.SZ", "stock", "sz000001"),
    ("920002.BJ", "stock", "bj920002"),
    ("000001.SH", "index", "sh000001"),
    ("399001.SZ", "index", "sz399001"),
    ("000001", "stock", "sz000001"),
    ("000001", "index", "sh000001"),
    ("600519", "stock", "sh600519"),
    ("920002", "stock", "bj920002"),
    ("BR0001", "stock", None),
    ("600519.XX", "stock", None),
])
def test_to_code(symbol, asset_type, expected):
    assert to_code(symbol, asset_type) == expected


@pytest.mark.parametrize("code,expected", [
    ("sh600519", ("600519.SH", "stock")),
    ("sz000001", ("000001.SZ", "stock")),
    ("bj920002", ("920002.BJ", "stock")),
    ("sh000001", ("000001.SH", "index")),
    ("sz399001", ("399001.SZ", "index")),
    ("sh510300", ("510300.SH", "etf")),
    ("xx123456", None),
])
def test_from_code(code, expected):
    assert from_code(code) == expected


# ---- 原始解析与口径 ----
def test_parse_quote_line_and_profile_fields():
    fields = parse_quote_line(_QUOTE_TEXT)
    assert fields[0] == "安徽凤凰"
    assert fields[8] == "916788"          # 成交量(股)
    assert fields[9] == "8545484.280"     # 成交额(元)
    assert _to_float(fields[10]) == 10000  # 买一量(股)
    assert quote_timestamp_ms(fields[30], fields[31]) is not None

    profile = profile_fields(parse_profile_line(_PROFILE_TEXT))
    assert profile["pinyin"] == "ahfh"
    assert profile["total_capital_wan_shares"] == 9168.0
    assert profile["negotiable_capital_wan_shares"] == pytest.approx(5759.3925)
    assert profile["last_4q_profit_yi_yuan"] == 0.5483  # 保留上游原单位, 不混入口径


def test_quote_skips_empty_codes_in_batch(monkeypatch):
    """批量请求中不存在代码返回空串, 不得拖垮整批 (真实接口复现)。"""
    from app.plugins.sina import client as sina_client

    text = (
        f'var hq_str_sh600000="{_QUOTE_TEXT}";\n'
        'var hq_str_sh600001="";\n'
        f'var hq_str_sh600000_i="{_PROFILE_TEXT}";\n'
    )

    class FakeResp:
        content = text.encode("gb18030")

    monkeypatch.setattr(
        sina_client.SinaClient, "_get",
        lambda self, url, params=None: FakeResp(),
    )
    client = sina_client.SinaClient()
    rows = client.quote(["600000.SH", "600001.SH"])
    assert [row["code"] for row in rows] == ["sh600000"]
    assert rows[0]["profile"] is not None
    client.close()


def test_parse_quote_line_rejects_short_row():
    with pytest.raises(SinaError):
        parse_quote_line("名字,1,2,3")
    assert parse_profile_line("A,abc,1") is None
    assert profile_fields(None) == {}


def test_market_row_units_and_turnover(monkeypatch):
    monkeypatch.setattr(sina_provider, "cn_today", lambda: date(2026, 11, 27))
    row = _market_row(_MARKET_SAMPLE)
    assert row["symbol"] == "920000.BJ"
    assert row["last_price"] == 9.59
    assert row["prev_close"] == 8.98
    assert row["volume"] == 916788          # 股, 未做启发式换算
    assert row["amount"] == 8545484         # 元
    assert row["change_pct"] == pytest.approx(0.06793)   # 6.793% → 小数制
    assert row["turnover_rate"] == pytest.approx(0.0159181)
    assert row["timestamp"] == quote_timestamp_ms("2026-11-27", "15:30:01")
    # 估值四字段原值透传 (万元 / 倍数), 不参与财务因子
    assert row["market_cap_wan_yuan"] == 87921.12
    assert row["float_market_cap_wan_yuan"] == 55232.57
    assert row["pe"] == 13.319
    assert row["pb"] == 1.27


def test_quote_row_change_and_turnover():
    fields = parse_quote_line(_QUOTE_TEXT)
    profile = parse_profile_line(_PROFILE_TEXT)
    row = _quote_row("bj920000", fields, profile)
    assert row["symbol"] == "920000.BJ"
    assert row["change_pct"] == pytest.approx((9.59 - 8.98) / 8.98)
    assert row["turnover_rate"] == pytest.approx(916788 / (5759.3925 * 10000))
    assert row["timestamp"] == quote_timestamp_ms("2026-11-27", "15:30:01")
    # 缺股本时不猜换手率
    assert _quote_row("bj920000", fields, None)["turnover_rate"] is None


def test_depth_row_volume_shares_to_lots():
    fields = parse_quote_line(_QUOTE_TEXT)
    row = _depth_row("bj920000", fields)
    assert row["bid_prices"][0] == 9.58
    assert row["bid_volumes"][0] == pytest.approx(100.0)  # 10000 股 → 100 手
    assert row["ask_prices"][0] == 9.59
    assert row["ask_volumes"][0] == pytest.approx(232.17)
    price_idx = (11, 13, 15, 17, 19, 21, 23, 25, 27, 29)
    empty = [f if i not in price_idx else "0" for i, f in enumerate(fields)]
    assert _depth_row("bj920000", empty) is None  # 全部价格为空时不造数


# ---- provider 契约 ----
def test_datasets_and_raw_profile():
    provider = SinaProvider()
    assert provider.name == "sina"
    assert provider.builtin is True
    assert set(provider.config.datasets) == {
        "realtime", "depth5", "daily", "minute", "full_minute", "financial", "adj_factor",
    }
    # raw 为原始解析直取接口, 路由能力由 plugin.yaml 的 datasets 声明
    client = _FakeClient(profiles={"600519.SH": {"pinyin": "gzmt"}})
    assert provider._get_client is not None
    wrapped = _provider_with(client)
    assert wrapped.raw("profile", {"symbol": "600519.SH"}) == {"pinyin": "gzmt"}
    with pytest.raises(SinaError):
        wrapped.raw("unknown", {})


def test_get_realtime_market_pagination(monkeypatch):
    monkeypatch.setattr(sina_provider, "cn_today", lambda: date(2026, 11, 27))
    monkeypatch.setattr(sina_provider.time, "sleep", lambda _s: None)
    client = _FakeClient(pages=[[_MARKET_SAMPLE], []])
    rows = _provider_with(client).get_realtime()
    assert len(rows) == 1
    assert rows[0]["change_pct"] == pytest.approx(0.06793)


def test_get_realtime_by_symbols_and_fail_closed(monkeypatch):
    monkeypatch.setattr(sina_provider.time, "sleep", lambda _s: None)
    item = {
        "code": "bj920000",
        "fields": parse_quote_line(_QUOTE_TEXT),
        "profile": parse_profile_line(_PROFILE_TEXT),
    }
    client = _FakeClient(quotes=[item])
    rows = _provider_with(client).get_realtime(symbols=["920000.BJ"])
    assert rows[0]["last_price"] == 9.59
    failed = _provider_with(_FakeClient(raise_on="quote"))
    with pytest.raises(Exception) as exc:
        failed.get_realtime(symbols=["920000.BJ"])
    assert "新浪快照请求失败" in str(exc.value)


def test_indices_failure_keeps_cache_semantics(monkeypatch):
    monkeypatch.setattr(sina_provider.time, "sleep", lambda _s: None)
    item = {"code": "sh000001", "fields": parse_quote_line(
        "上证指数,3482.3752,3476.8816,3606.4868,3610.7227,3467.4079,0,0,634626966,"
        "929777242144,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,"
        "2026-11-27,15:35:57,00,"
    ), "profile": None}
    rows = _provider_with(_FakeClient(quotes=[item])).get_realtime_indices(["000001.SH"])
    assert rows and rows[0]["symbol"] == "000001.SH"
    assert _provider_with(_FakeClient(raise_on="quote")).get_realtime_indices(["000001.SH"]) is None


def test_depth_batch_fail_closed(monkeypatch):
    monkeypatch.setattr(sina_provider.time, "sleep", lambda _s: None)
    item = {"code": "bj920000", "fields": parse_quote_line(_QUOTE_TEXT), "profile": None}
    result = _provider_with(_FakeClient(quotes=[item])).get_depth_batch(["920000.BJ"])
    assert result["920000.BJ"]["bid_volumes"][0] == pytest.approx(100.0)
    with pytest.raises(Exception) as exc:
        _provider_with(_FakeClient(raise_on="quote")).get_depth_batch(["920000.BJ"])
    assert "新浪五档请求失败" in str(exc.value)


# ---- F10 财务 / 股本 / 估值直取解析 ----
def test_parse_statement_tsv_periods_and_units():
    """报表 TSV: 报告期列 + 单位行归一到元, -- 缺值不造数。"""
    text = (
        "报表日期\t20260930\t20260630\n"
        "单位\t元\t元\n"
        "一、营业收入\t162641000000.00\t109408000000.00\n"
        "归属于母公司的净利润\t55293000000.00\t--\n"
        "基本每股收益(元/股)\t0.920000\t0.630000\n"
    )
    parsed = parse_statement_tsv(text)
    assert set(parsed) == {"2026-09-30", "2026-06-30"}
    assert parsed["2026-09-30"]["一、营业收入"] == 162641000000.0
    assert parsed["2026-09-30"]["归属于母公司的净利润"] == 55293000000.0
    assert "归属于母公司的净利润" not in parsed["2026-06-30"]  # -- 不写键
    # 每股类指标按单位行 "元/股" 归一时保留原值 (scale 1.0)
    assert parsed["2026-09-30"]["基本每股收益(元/股)"] == 0.92
    with pytest.raises(SinaError):
        parse_statement_tsv("报表日期\t20260930")


def test_parse_statement_tsv_wan_unit_scales_to_yuan():
    text = (
        "报表日期\t20251231\n单位\t万元\n资产总计\t100.50\n"
    )
    assert parse_statement_tsv(text)["2025-12-31"]["资产总计"] == pytest.approx(1_005_000.0)


def test_parse_indicator_html_typecode_and_missing():
    html = (
        "<table><thead><tr><th>中信银行 财务指标</th></tr></thead><tbody>"
        "<tr><td>报告日期</td><td>2025-12-31</td><td>2025-09-30</td></tr>"
        "<tr><td><a href='/corp/view/vFD_FinancialGuideLineHistory.php?typecode=financialratios40'>"
        "摊薄每股收益(元)</a></td><td>1.2847</td><td>--</td></tr>"
        "<tr><td>每股净资产_调整前(元)</td><td>15.2328</td><td>15.135</td></tr>"
        "</tbody></table>"
    )
    parsed = parse_indicator_html(html)
    assert parsed["2025-12-31"]["financialratios40"] == 1.2847
    assert parsed["2025-12-31"]["每股净资产_调整前(元)"] == 15.2328
    assert "financialratios40" not in parsed["2025-09-30"]  # -- 不写键


def test_parse_share_structure_html():
    html = (
        "<div><a href='...alertdate/20250225.phtml'>点击查看明细</a></div>"
        "<table>"
        "<tr><td>·总股本<a>(历史记录)</a></td><td>5564516.226 万股</td></tr>"
        "<tr><td>&nbsp;&nbsp;流通A股</td><td>5563686.212 万股</td></tr>"
        "<tr><td>&nbsp;&nbsp;流通H股</td><td>1488216.298 万股</td></tr>"
        "<tr><td>&nbsp;&nbsp;高管股</td><td>--</td></tr>"
        "</table>"
    )
    parsed = parse_share_structure_html(html)
    assert parsed["change_date"] == "2025-02-25"
    assert parsed["total_shares_wan"] == pytest.approx(5564516.226)
    assert parsed["float_a_shares_wan"] == pytest.approx(5563686.212)
    assert parsed["float_h_shares_wan"] == pytest.approx(1488216.298)
    assert "高管股" not in parsed


def test_parse_bulletin_dates_period_mapping():
    html = (
        "2026-04-22&nbsp;<a href='x'>中信银行：H股公告-二零二五年年度報告</a><br>"
        "2026-03-21&nbsp;<a href='x'>中信银行：2025年年度报告</a><br>"
        "2026-10-30&nbsp;<a href='x'>中信银行：2026年第三季度报告</a><br>"
        "2026-04-20&nbsp;<a href='x'>中信银行：2026年一季度报告</a><br>"
        "2026-08-27&nbsp;<a href='x'>中信银行：2026年中期报告</a><br>"
        "2026-11-13&nbsp;<a href='x'>中信银行：分红派息实施公告</a><br>"
    )
    parsed = parse_bulletin_dates(html)
    assert parsed["2025-12-31"] == "2026-03-21"  # H 股 annual 不算"年度报告"匹配, 取 A 股首披
    assert parsed["2026-09-30"] == "2026-10-30"
    assert parsed["2026-03-31"] == "2026-04-20"
    assert parsed["2026-06-30"] == "2026-08-27"
    assert len(parsed) == 4  # 临时公告不映射


def test_valuation_fields_passthrough():
    values = valuation_fields(_MARKET_SAMPLE)
    assert values == {
        "market_cap_wan_yuan": 87921.12,
        "float_market_cap_wan_yuan": 55232.57,
        "pe": 13.319,
        "pb": 1.27,
    }
    assert valuation_fields({}) == {
        "market_cap_wan_yuan": None,
        "float_market_cap_wan_yuan": None,
        "pe": None,
        "pb": None,
    }


def test_raw_financial_shares_valuation_passthrough(monkeypatch):
    """原始直取接口返回结构化数据 (路由声明由 datasets 单独管理)。"""
    class F10Client(_FakeClient):
        def valuation(self, symbol):
            return {"symbol": symbol, "pb": 1.27}

        def statement(self, table, symbol):
            return {"2026-09-30": {"营业收入": 100.0}}

        def indicators(self, symbol, year):
            return {"2026-09-30": {"financialratios40": 1.2}}

        def share_structure(self, symbol):
            return {"total_shares_wan": 5564516.226}

        def bulletin_dates(self, symbol, kind):
            return {"2026-09-30": "2026-10-30"}

        def announcements(self, symbol):
            return {"2026-09-30": "2026-10-30"}

    wrapped = _provider_with(F10Client())
    assert wrapped.raw("financial", {"symbol": "601998.SH", "table": "income"}) == {
        "2026-09-30": {"营业收入": 100.0}
    }
    assert wrapped.raw("financial", {"symbol": "601998.SH", "table": "metrics", "year": 2026}) == {
        "2026-09-30": {"financialratios40": 1.2}
    }
    assert wrapped.raw("shares", {"symbol": "601998.SH"})["total_shares_wan"] == pytest.approx(5564516.226)
    assert wrapped.raw("valuation", {"symbol": "601998.SH"})["pb"] == 1.27
    assert wrapped.raw("announcements", {"symbol": "601998.SH", "report_kind": "sjdbg"}) == {
        "2026-09-30": "2026-10-30"
    }
    assert "financial" in wrapped.config.datasets


def test_capability_matrix_candidates(monkeypatch):
    """新浪七项能力进候选 (含除权因子), 事件类能力不进。"""
    monkeypatch.setattr(
        custom_sources, "list_plugins",
        lambda: [{
            "name": "sina", "display_name": "新浪财经",
            "datasets": [
                "realtime", "depth5", "daily", "minute", "full_minute", "financial", "adj_factor",
            ],
            "available": True, "status": "ok",
        }],
    )
    monkeypatch.setattr(custom_sources, "list_sources", lambda: [])
    current = {
        "daily_data_provider": "tickflow",
        "adj_factor_provider": "tickflow",
        "minute_data_provider": "tickflow",
        "full_minute_data_provider": "tickflow",
        "depth5_data_provider": "sina",
        "realtime_data_provider": "sina",
        "financial_data_provider": "tickflow",
        "moneyflow_data_provider": "eastmoney",
        "lhb_data_provider": "eastmoney",
        "margin_data_provider": "eastmoney",
    }
    caps = {c["id"]: c for c in build_capability_matrix(current, tickflow_tier="none")["capabilities"]}
    for cap_id in ("realtime", "depth5", "daily", "minute", "full_minute", "financial", "adj_factor"):
        assert "sina" in [c["name"] for c in caps[cap_id]["candidates"]]
    for cap_id in ("moneyflow", "lhb", "margin"):
        assert "sina" not in [c["name"] for c in caps[cap_id]["candidates"]]
    assert caps["realtime"]["usable"] is True
    assert caps["depth5"]["usable"] is True


# ---- K 线 / 全量分钟 ----
_DAILY_RAW = [
    {"day": "2026-11-26", "open": "10.0", "high": "11.0", "low": "9.5", "close": "10.5", "volume": "100000"},
    {"day": "2026-11-27", "open": "10.5", "high": "10.8", "low": "10.2", "close": "10.6", "volume": "200000"},
]
_MINUTE_RAW = [
    {"day": "2026-11-27 14:59:00", "open": "10", "high": "10", "low": "10", "close": "10", "volume": "1000", "amount": "10000"},
    {"day": "2026-11-28 09:31:00", "open": "10", "high": "11", "low": "9.5", "close": "10.5", "volume": "3000", "amount": "31500"},
]


def test_parse_kline_rows_units_and_filters():
    daily = parse_kline_rows(_DAILY_RAW, "600519.SH", date(2026, 11, 27), None, "1d")
    assert len(daily) == 1
    assert daily[0]["volume"] == pytest.approx(2000.0)  # 200000 股 → 2000 手
    assert daily[0]["amount"] == pytest.approx(2_120_000.0)  # 股×收盘价推算
    assert daily[0]["date"] == date(2026, 11, 27)

    minute = parse_kline_rows(_MINUTE_RAW, "600519.SH", None, None, "1m", date(2026, 11, 28))
    assert len(minute) == 1
    assert minute[0]["datetime"] == datetime(2026, 11, 28, 9, 31)
    assert minute[0]["volume"] == pytest.approx(30.0)
    assert minute[0]["amount"] == 31500.0  # 上游元值原样透传


def test_kline_provider_daily_and_minute(monkeypatch):
    monkeypatch.setattr(sina_provider, "cn_today", lambda: "2026-11-28")
    monkeypatch.setattr(sina_provider.time, "sleep", lambda _s: None)
    client = _FakeClient(klines={
        ("sh600519", "1d"): _DAILY_RAW,
        ("sh600519", "1m"): _MINUTE_RAW,
    })
    provider = _provider_with(client)
    daily = provider.get_daily(["600519.SH"], datetime(2026, 11, 26), datetime(2026, 11, 27))
    assert daily.height == 2
    assert daily["volume"].to_list() == pytest.approx([1000.0, 2000.0])
    minute = provider.get_minute(["600519.SH"], None, None)
    assert minute.height == 2
    assert minute["datetime"].dtype == pl.Datetime("us")
    assert minute["amount"].to_list() == pytest.approx([10000.0, 31500.0])
    with pytest.raises(Exception) as exc:
        _provider_with(_FakeClient(raise_on="kline")).get_daily(
            ["600519.SH"], datetime(2026, 11, 26), datetime(2026, 11, 27),
        )
    assert "新浪日 K" in str(exc.value) and "请求失败" in str(exc.value)


def test_provider_minute_accepts_tz_aware_range(monkeypatch):
    """回归: tz-aware 起止时间要走 _naive_bj; 之前误把 timedelta 当 tzinfo 传给
    astimezone 会抛 TypeError, 让整条盘后管道在分钟阶段中断 (模拟盘结算不执行)。"""
    from datetime import timedelta, timezone

    monkeypatch.setattr(sina_provider, "cn_today", lambda: "2026-11-28")
    monkeypatch.setattr(sina_provider.time, "sleep", lambda _s: None)
    client = _FakeClient(klines={("sh600519", "1m"): _MINUTE_RAW})
    provider = _provider_with(client)
    tz = timezone(timedelta(hours=8))
    frame = provider.get_minute(
        ["600519.SH"],
        datetime(2026, 11, 28, 9, 25, tzinfo=tz),
        datetime(2026, 11, 28, 15, 5, tzinfo=tz),
    )
    assert frame.height == 1  # 仅 11-28 09:31 落在区间内


def test_full_minute_today_only_and_failure_isolation(monkeypatch):
    monkeypatch.setattr(sina_provider, "cn_today", lambda: "2026-11-28")
    monkeypatch.setattr(sina_provider.time, "sleep", lambda _s: None)
    client = _FakeClient(klines={("sh600519", "1m"): _MINUTE_RAW})

    class PartialFailureClient(_FakeClient):
        def kline(self, symbol, freq, datalen):
            if symbol == "sh600001":
                raise SinaError("模拟单只失败")
            return super().kline(symbol, freq, datalen)

    frame = _provider_with(PartialFailureClient(klines={
        ("sh600519", "1m"): _MINUTE_RAW,
    })).get_intraday_batch(["600519.SH", "600001.SH"], count=300)
    assert frame.height == 1  # 仅当日行, 失败标的跳过不影响其他标的
    assert frame["datetime"].to_list() == [datetime(2026, 11, 28, 9, 31)]

    latest = _provider_with(client).get_intraday_latest(["600519.SH"], count=3)
    assert latest.height == 1
    assert latest["symbol"].to_list() == ["600519.SH"]


# ---- 财务路由（公告门控）----
_SHARE_HISTORY_HTML = (
    "<table>"
    "<tr><td>·变动日期</td><td>20261026</td><td>20250225</td><td>20240225</td></tr>"
    "<tr><td>·公告日期</td><td>20261021</td><td>20250227</td><td>--</td></tr>"
    "<tr><td>·总股本<a>(历史记录)</a></td><td>5564516.226 万股</td><td>5549688.378 万股</td><td>5000000 万股</td></tr>"
    "<tr><td>&nbsp;&nbsp;流通A股</td><td>5564516.226 万股</td><td>5549688.378 万股</td><td>4000000 万股</td></tr>"
    "</table>"
)


def test_parse_share_history_html_uses_change_and_announce_dates():
    rows = parse_share_history_html(_SHARE_HISTORY_HTML)
    assert [r["period_end"] for r in rows] == ["2026-10-26", "2025-02-25"]
    assert rows[0]["announce_date"] == "2026-10-21"
    assert rows[0]["total_shares"] == pytest.approx(55_645_162_260.0)  # 万股 → 股
    assert rows[0]["float_shares"] == pytest.approx(55_645_162_260.0)


def test_financials_are_gated_by_announce_date(monkeypatch):
    monkeypatch.setattr(sina_provider, "cn_today", lambda: "2026-11-28")
    client = _FakeClient(
        statements={
            ("income", "601998.SH"): {
                "2026-09-30": {"一、营业收入": 1000.0, "研发费用": 100.0, "基本每股收益(元/股)": 0.5},
                "2026-06-30": {"一、营业收入": 800.0},
                "2025-12-31": {"一、营业收入": 3000.0},  # 无公告映射 → 不产出
            },
            ("balance_sheet", "601998.SH"): {
                "2026-09-30": {"资产总计": 5000.0, "负债合计": 2000.0, "货币资金": 500.0},
            },
            ("cash_flow", "601998.SH"): {
                "2026-09-30": {"经营活动产生的现金流量净额": 200.0},
            },
        },
        indicators={("601998.SH", 2026): {
            "2026-09-30": {
                "financialratios40": 0.5, "financialratios85": 12.0,
                "financialratios62": 9.5, "financialratios36": 30.0,
            },
        }},
        announcements={"601998.SH": {
            "2026-09-30": "2026-10-30", "2026-06-30": "2026-08-27",
        }},
        share_history={"601998.SH": parse_share_history_html(_SHARE_HISTORY_HTML)},
    )
    provider = _provider_with(client)

    income = provider.get_financials("income", ["601998.SH"], latest_only=False)
    assert income["period_end"].to_list() == ["2026-06-30", "2026-09-30"]
    assert income["announce_date"].to_list() == ["2026-08-27", "2026-10-30"]
    assert income.filter(pl.col("period_end") == "2026-09-30")["revenue"][0] == 1000.0

    metrics = provider.get_financials("metrics", ["601998.SH"], latest_only=True)
    assert metrics.height == 1
    row = metrics.row(0, named=True)
    assert row["period_end"] == "2026-09-30"
    assert row["announce_date"] == "2026-10-30"
    assert row["basic_eps"] == 0.5
    assert row["bps"] == 12.0
    assert row["roe"] == 9.5
    assert row["gross_margin"] == 30.0
    assert row["rd_ratio"] == pytest.approx(10.0)          # 100/1000×100
    assert row["debt_to_asset_ratio"] == pytest.approx(40.0)  # 2000/5000×100

    shares = provider.get_financials("shares", ["601998.SH"], latest_only=False)
    assert shares["period_end"].to_list() == ["2026-10-26", "2025-02-25"]
    assert shares["announce_date"].to_list() == ["2026-10-21", "2025-02-27"]
    assert shares["float_shares"][0] == pytest.approx(55_645_162_260.0)


def test_financials_without_announce_mapping_are_empty(monkeypatch):
    monkeypatch.setattr(sina_provider, "cn_today", lambda: "2026-11-28")
    client = _FakeClient(
        statements={("income", "601998.SH"): {"2026-09-30": {"一、营业收入": 1000.0}}},
        announcements={},
    )
    frame = _provider_with(client).get_financials("income", ["601998.SH"], latest_only=False)
    assert frame.is_empty()


# ---- 复权因子: 新浪 qfq/hfq → 项目单事件 ex_factor ----

_QFQ_SAMPLE = [
    {"date": "2020-01-02", "factor": 1.5},
    {"date": "2022-01-02", "factor": 1.2},
    {"date": "2024-01-02", "factor": 1.0},
]
_HFQ_SAMPLE = [
    {"date": "2020-01-02", "factor": 2.6666667},
    {"date": "2022-01-02", "factor": 3.3333333},
    {"date": "2024-01-02", "factor": 4.0},
]


def test_ex_factors_from_sina_matches_forward_adjustment():
    events = _ex_factors_from_sina(_QFQ_SAMPLE, _HFQ_SAMPLE)
    assert [d.isoformat() for d, _ in events] == ["2020-01-02", "2022-01-02", "2024-01-02"]
    ex = [factor for _, factor in events]
    assert ex[0] == pytest.approx(4.0 / 1.5)
    assert ex[1] == pytest.approx(1.25)
    assert ex[2] == pytest.approx(1.2)

    # 项目前复权比例 cum/T 应逐点等于 1/qfq, 否则口径反推错误
    cum = 1.0
    for factor, qfq in zip(ex, _QFQ_SAMPLE, strict=True):
        cum *= factor
        assert cum / 4.0 == pytest.approx(1.0 / qfq["factor"])


def test_ex_factors_rejects_unpaired_series():
    with pytest.raises(ValueError):
        _ex_factors_from_sina(_QFQ_SAMPLE, [{"date": "1990-01-01", "factor": 1.0}])


def test_sina_client_adjust_factors_parses_trailing_comment(monkeypatch):
    from types import SimpleNamespace

    payload = (
        'var sh600519qfq={"data":[{"d":"2024-01-02","f":"1.0"},'
        '{"d":"2022-01-02","f":"1.2"}]}; /* base64 */ noise'
    )
    monkeypatch.setattr(SinaClient, "_get", lambda self, url, params=None: SimpleNamespace(text=payload))
    rows = SinaClient().adjust_factors("600519.SH", "qfq")
    assert [row["date"] for row in rows] == ["2022-01-02", "2024-01-02"]
    assert rows[0]["factor"] == 1.2


def test_provider_adj_factors_filters_and_skips_unsupported(monkeypatch):
    class AdjustClient:
        def adjust_factors(self, symbol, kind):
            assert symbol in {"600519.SH", "920000.BJ"}
            if symbol.endswith(".BJ"):
                raise SinaError("404")
            return _QFQ_SAMPLE if kind == "qfq" else _HFQ_SAMPLE

    provider = SinaProvider()
    monkeypatch.setattr(provider, "_get_client", lambda: AdjustClient())
    frame = provider.get_adj_factors(
        ["600519.SH", "920000.BJ"],
        datetime(2019, 1, 1), datetime(2023, 12, 31),
    )
    assert frame["symbol"].to_list() == ["600519.SH", "600519.SH"]
    assert frame["trade_date"].to_list() == [date(2020, 1, 2), date(2022, 1, 2)]
    assert frame["ex_factor"][0] == pytest.approx(4.0 / 1.5)
    assert frame["ex_factor"][1] == pytest.approx(1.25)

    # 基金/指数不走等比因子口径, 直接给空帧, 不伪造
    assert provider.get_adj_factors(["510300.SH"], None, None, asset_type="etf").is_empty()


def test_provider_adj_factor_request_error_fails_closed(monkeypatch):
    class BrokenClient:
        def adjust_factors(self, symbol, kind):
            raise SinaError("boom")

    provider = SinaProvider()
    monkeypatch.setattr(provider, "_get_client", lambda: BrokenClient())
    with pytest.raises(ProviderRequestError):
        provider.get_adj_factors(["600519.SH"], None, None)
