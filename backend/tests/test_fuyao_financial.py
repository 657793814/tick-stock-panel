"""fuyao 财务适配测试 (不依赖真实网络)。

覆盖: 三大报表字段映射 (canonical 列名 + 扩展列透传 + ISO 日期口径)、
latest_only 分档 (limit 1 vs 8)、metrics 组装 (eps_basic 顺带 / bps 估值反推 /
指标 index_id 映射与未知 id 透传 / 单股指标失败不弃行)、shares 恒空、
报告期合并写入的逐列填空语义 (并集共存, 新行缺列不覆盖旧值)。
"""

from __future__ import annotations

import polars as pl
import pytest

from app.plugins.fuyao import client as fc
from app.plugins.fuyao import provider as fp
from app.plugins.fuyao.provider import FuyaoProvider
from app.services.financial_sync import _merge_report_history


class _FakeFinClient:
    """财务端点假客户端: 记录调用入参, 按表返回预置行。"""

    def __init__(
        self,
        statements: dict[str, list[dict]] | None = None,
        indicators: dict[str, list[dict]] | None = None,
        indicator_error: Exception | None = None,
        valuations: list[dict] | None = None,
        prices: list[dict] | None = None,
    ):
        self.statements = statements or {}
        self.indicators = indicators or {}
        self.indicator_error = indicator_error
        self.valuations = valuations or []
        self.prices = prices or []
        self.stmt_calls: list[tuple] = []
        self.ind_calls: list[str] = []

    def financial_statements(self, stmt, thscode, limit=1):
        self.stmt_calls.append((stmt, thscode, limit))
        return [dict(r, thscode=thscode) for r in self.statements.get(stmt, [])]

    def financial_indicators(self, thscode, report):
        self.ind_calls.append(f"{thscode}@{report}")
        if self.indicator_error:
            raise self.indicator_error
        return self.indicators.get(report, [])

    def valuations_snapshot(self, thscodes):
        return [r for r in self.valuations if r.get("thscode") in thscodes]

    def price_snapshot_batch(self, thscodes):
        return [r for r in self.prices if r.get("thscode") in thscodes]


def _provider_with(monkeypatch, fake):
    monkeypatch.setattr(
        fp, "fuyao_client", type("M", (), {"FuyaoClient": lambda **kw: fake})
    )
    monkeypatch.setattr(fp, "get_api_key", lambda: "test-key")
    monkeypatch.setattr(fp, "_HIST_INTERVAL_S", 0)
    return FuyaoProvider()


# period_end_ms: 2026-06-30 上海零点; report_date_ms: 2026-08-15 上海零点
_INCOME_ROW = {
    "period": "quarterly",
    "fiscal_year": 2026,
    "fiscal_period": "Q2",
    "report_date_ms": 1786723200000,
    "period_end_ms": 1782748800000,
    "currency": "CNY",
    "operating_income": 90703260964.48,
    "net_profit": 46033330566.78,
    "parent_holder_net_profit": 44516880421.86,
    "basic_eps": 35.57,
    "operating_expenses": 50000000000.0,  # 扶摇独有 → 扩展列
}


def test_income_mapping_canonical_columns(monkeypatch):
    fake = _FakeFinClient(statements={"income": [_INCOME_ROW]})
    provider = _provider_with(monkeypatch, fake)
    df = provider.get_financials("income", ["600519.SH"], latest_only=True)
    row = df.to_dicts()[0]
    assert row["symbol"] == "600519.SH"
    assert row["period_end"] == "2026-06-30"
    assert row["announce_date"] == "2026-08-15"
    assert row["revenue"] == pytest.approx(_INCOME_ROW["operating_income"])
    assert row["net_income"] == pytest.approx(_INCOME_ROW["net_profit"])
    assert row["net_income_attributable"] == pytest.approx(
        _INCOME_ROW["parent_holder_net_profit"]
    )
    assert row["basic_eps"] == 35.57
    # 扩展列: 扶摇独有数字字段原名透传; 字符串元数据不透传
    assert row["operating_expenses"] == 50000000000.0
    assert "thscode" not in df.columns and "ticker" not in df.columns
    # 原始名不残留 (已映射字段)
    assert "operating_income" not in df.columns and "net_profit" not in df.columns


def test_statements_limit_latest_vs_history(monkeypatch):
    fake = _FakeFinClient(statements={"income": [_INCOME_ROW]})
    provider = _provider_with(monkeypatch, fake)
    provider.get_financials("income", ["600519.SH"], latest_only=True)
    assert fake.stmt_calls == [("income", "600519.SH", 1)]
    provider.get_financials("income", ["600519.SH"], latest_only=False)
    assert fake.stmt_calls[-1] == ("income", "600519.SH", fp._FINANCIAL_HISTORY_PERIODS)


def test_balance_and_cashflow_mapping(monkeypatch):
    balance = {
        "period_end_ms": 1782748800000,
        "report_date_ms": 1786723200000,
        "assets_total": 309050784569.31,
        "total_debt": 46954432394.95,
        "holder_equity_total": 262096352174.36,
    }
    cashflow = {
        "period_end_ms": 1782748800000,
        "report_date_ms": 1786723200000,
        "act_cash_flow_net": 92000000000.0,
        "invest_cash_flow_net": -3000000000.0,
        "pay_dividends_profits_interest_cash": 64000000000.0,  # 扶摇独有 → 扩展列
    }
    fake = _FakeFinClient(
        statements={"balance_sheet": [balance], "cash_flow": [cashflow]}
    )
    provider = _provider_with(monkeypatch, fake)
    bal = provider.get_financials("balance_sheet", ["600519.SH"]).to_dicts()[0]
    assert bal["total_assets"] == pytest.approx(balance["assets_total"])
    assert bal["total_liabilities"] == pytest.approx(balance["total_debt"])
    assert bal["total_equity"] == pytest.approx(balance["holder_equity_total"])
    cf = provider.get_financials("cash_flow", ["600519.SH"]).to_dicts()[0]
    assert cf["net_operating_cash_flow"] == pytest.approx(92000000000.0)
    assert cf["net_investing_cash_flow"] == pytest.approx(-3000000000.0)
    assert cf["pay_dividends_profits_interest_cash"] == pytest.approx(64000000000.0)


class _PerSymbolIncomeClient(_FakeFinClient):
    """按标的返回不同利润表行, 模拟全市场同步的逐股请求。"""

    def __init__(self, rows_by_symbol: dict[str, dict]):
        super().__init__()
        self.rows_by_symbol = rows_by_symbol

    def financial_statements(self, stmt, thscode, limit=1):
        self.stmt_calls.append((stmt, thscode, limit))
        return [dict(self.rows_by_symbol[thscode], thscode=thscode)]


def test_income_sparse_column_after_100_null_rows(monkeypatch):
    """前 100 只标的某映射列全空、之后才出现数值时, 整表仍须构建成功。

    真实场景: interest_expenses→financial_expense 仅银行等少数标的有值,
    全市场按代码顺序同步时前 100 行全为 None, Polars 默认按前 100 行推断出
    Null 列, 遇到中信银行的 6.1199e10 即 append 失败, income 整表从未写入。
    """
    rows_by_symbol = {
        f"{600000 + i:06d}.SH": dict(_INCOME_ROW, interest_expenses=None)
        for i in range(100)
    }
    rows_by_symbol["601998.SH"] = dict(_INCOME_ROW, interest_expenses=6.1199e10)
    provider = _provider_with(monkeypatch, _PerSymbolIncomeClient(rows_by_symbol))

    df = provider.get_financials("income", list(rows_by_symbol), latest_only=True)

    assert df.height == 101
    assert df.schema["financial_expense"] == pl.Float64
    bank = df.filter(pl.col("symbol") == "601998.SH").row(0, named=True)
    assert bank["financial_expense"] == pytest.approx(6.1199e10)
    assert df.filter(pl.col("symbol") != "601998.SH")["financial_expense"].null_count() == 100


_METRICS_ABILITIES = [
    {
        "ability": "profitability",
        "indicators": [
            {"index_id": "index_weighted_avg_roe", "value": "16.7500"},
            {"index_id": "sale_gross_margin", "value": "89.5552"},
        ],
    },
    {
        "ability": "growth",
        # 实测 index_id 与文档有出入; 未映射 id 原名透传
        "indicators": [{"index_id": "fixed_asset_invest_expansion_ratio", "value": "2.12587300"}],
    },
    {
        "ability": "solvency",
        "indicators": [{"index_id": "earned_interest_multiple", "value": None}],  # null → 不写列
    },
]


def test_metrics_assembly(monkeypatch):
    fake = _FakeFinClient(
        statements={"income": [_INCOME_ROW]},
        indicators={"2026-2": _METRICS_ABILITIES},
        valuations=[{"thscode": "600519.SH", "pb_mrq": 6.455055}],
        prices=[{"thscode": "600519.SH", "last_price": 1297.4}],
    )
    provider = _provider_with(monkeypatch, fake)
    df = provider.get_financials("metrics", ["600519.SH"], latest_only=True)
    row = df.to_dicts()[0]
    assert row["period_end"] == "2026-06-30"
    assert row["announce_date"] == "2026-08-15"
    assert row["eps_basic"] == 35.57  # 顺带取自利润表
    assert row["bps"] == pytest.approx(1297.4 / 6.455055)  # 估值反推
    assert row["roe"] == pytest.approx(16.75)  # 字符串 → float
    assert row["gross_margin"] == pytest.approx(89.5552)
    assert row["fixed_asset_invest_expansion_ratio"] == pytest.approx(2.125873)
    assert "earned_interest_multiple" not in df.columns  # 全空指标不成列
    assert fake.ind_calls == ["600519.SH@2026-2"]  # report 由利润表最新期反推


def test_metrics_indicator_failure_keeps_row(monkeypatch):
    """指标端点单股失败 (如未披露期 code=5003) → 行仍写入 (eps/bps 保留)。"""
    fake = _FakeFinClient(
        statements={"income": [_INCOME_ROW]},
        indicator_error=fc.FuyaoError("code=5003"),
        valuations=[{"thscode": "600519.SH", "pb_mrq": 6.455055}],
        prices=[{"thscode": "600519.SH", "last_price": 1297.4}],
    )
    provider = _provider_with(monkeypatch, fake)
    df = provider.get_financials("metrics", ["600519.SH"], latest_only=True)
    row = df.to_dicts()[0]
    assert row["symbol"] == "600519.SH"
    assert row["eps_basic"] == 35.57
    assert "roe" not in df.columns


class _PerSymbolMetricsClient(_FakeFinClient):
    """按标的返回不同利润表行与指标, 模拟全市场同步的逐股稀疏出现。"""

    def __init__(
        self,
        rows_by_symbol: dict[str, dict],
        indicators_by_symbol: dict[str, list[dict]],
    ):
        super().__init__()
        self.rows_by_symbol = rows_by_symbol
        self.indicators_by_symbol = indicators_by_symbol

    def financial_statements(self, stmt, thscode, limit=1):
        self.stmt_calls.append((stmt, thscode, limit))
        return [dict(self.rows_by_symbol[thscode], thscode=thscode)]

    def financial_indicators(self, thscode, report):
        self.ind_calls.append(f"{thscode}@{report}")
        return self.indicators_by_symbol.get(thscode, [])


def test_metrics_sparse_column_after_100_rows(monkeypatch):
    """前 100 只只有公共指标、之后才出现行业特有指标时, 列不得丢失或崩溃。

    真实场景 (#458): custom 数据源全市场同步一次传入数千只, 不分批;
    行业特有指标 (如仅银行披露的 financial_expense) 前 100 行的 row 里完全
    没有该键 (值非 None 才写列), 裸 pl.DataFrame 默认按前 100 行采样推断,
    该列被静默丢弃 —— 指标值消失且无任何异常; 公共列 (eps_basic) 前 100 行
    为 None、之后才有值时则直接 ComputeError 整表构建失败。本用例同时覆盖
    两种形态。
    """
    common = {
        "ability": "profitability",
        "indicators": [{"index_id": "index_weighted_avg_roe", "value": "10.5"}],
    }
    # 前 100 只: 无 basic_eps (eps_basic=None), 仅公共指标 roe
    rows_by_symbol = {
        f"{600000 + i:06d}.SH": dict(_INCOME_ROW, basic_eps=None)
        for i in range(100)
    }
    indicators_by_symbol = {
        f"{600000 + i:06d}.SH": [common] for i in range(100)
    }
    # 第 101 只 (银行): basic_eps 有值 + 行业特有指标首次出现
    rows_by_symbol["601998.SH"] = dict(_INCOME_ROW, basic_eps=2.31)
    indicators_by_symbol["601998.SH"] = [
        {
            "ability": "profitability",
            "indicators": [
                {"index_id": "index_weighted_avg_roe", "value": "11.2"},
                {"index_id": "financial_expense", "value": "61199000000.0"},
            ],
        },
    ]
    provider = _provider_with(
        monkeypatch, _PerSymbolMetricsClient(rows_by_symbol, indicators_by_symbol)
    )

    df = provider.get_financials("metrics", list(rows_by_symbol), latest_only=True)

    assert df.height == 101
    # 稀疏列不再被静默丢弃 (修复前: 该列直接从结果中消失, 无异常)
    assert "financial_expense" in df.columns
    assert df.schema["financial_expense"] == pl.Float64
    bank = df.filter(pl.col("symbol") == "601998.SH").row(0, named=True)
    assert bank["financial_expense"] == pytest.approx(6.1199e10)
    assert (
        df.filter(pl.col("symbol") != "601998.SH")["financial_expense"].null_count()
        == 100
    )
    # 公共列 None→值 不再触发 ComputeError (修复前: "could not append value")
    assert df.schema["eps_basic"] == pl.Float64
    assert bank["eps_basic"] == 2.31


def test_metrics_skips_symbol_without_income(monkeypatch):
    fake = _FakeFinClient(statements={"income": []})
    provider = _provider_with(monkeypatch, fake)
    assert provider.get_financials("metrics", ["600519.SH"]).is_empty()


def test_shares_returns_empty_when_sina_has_no_history(monkeypatch):
    """同花顺自身无股本接口; 委托新浪后若新浪也无历史则为空, 不伪造股本。"""
    from app.plugins.sina import provider as sina_provider

    class EmptySina:
        def get_financials(self, table, symbols, latest_only=True, on_progress=None):
            return pl.DataFrame()

        def close(self):
            pass

    monkeypatch.setattr(sina_provider, "SinaProvider", EmptySina)
    provider = _provider_with(monkeypatch, _FakeFinClient())
    assert provider.get_financials("shares", ["600519.SH"]).is_empty()


# ---- 批量报表端点 (2026-11-28) ----

class _BatchFinClient(_FakeFinClient):
    """实现 financial_statements_batch 的假客户端, 记录批量与单标的调用。"""

    def __init__(self, groups: dict[str, list[dict]], *, fail_batch: bool = False):
        super().__init__()
        self.groups = groups
        self.fail_batch = fail_batch
        self.batch_calls: list[tuple] = []

    def financial_statements(self, stmt, thscode, limit=1):
        self.stmt_calls.append((stmt, thscode, limit))
        return [dict(r, thscode=thscode) for r in self.groups.get(thscode, [])]

    def financial_statements_batch(self, stmt, thscodes, limit=1):
        self.batch_calls.append((stmt, tuple(thscodes), limit))
        if self.fail_batch:
            raise fc.FuyaoError("code=1003: batch unavailable")
        return {
            code: [dict(r, thscode=code) for r in self.groups.get(code, [])]
            for code in thscodes if code in self.groups
        }


def test_batch_endpoint_used_for_statements(monkeypatch):
    """多标的走批量端点 (满足 10 只上限), 大幅减少请求数。"""
    symbols = [f"{600000 + i:06d}.SH" for i in range(12)]
    fake = _BatchFinClient({sym: [_INCOME_ROW] for sym in symbols})
    provider = _provider_with(monkeypatch, fake)

    df = provider.get_financials("income", symbols, latest_only=True)

    assert df.height == 12
    assert [len(call[1]) for call in fake.batch_calls] == [10, 2]
    assert all(call[2] == 1 for call in fake.batch_calls)
    assert fake.stmt_calls == []  # 全部命中批量, 无单标的回退


def test_batch_failure_falls_back_to_single(monkeypatch):
    """批量失败时逐标的回退, 不让一只坏标的毁掉整批数据。"""
    symbols = ["600519.SH", "000001.SZ"]
    fake = _BatchFinClient({sym: [_INCOME_ROW] for sym in symbols}, fail_batch=True)
    provider = _provider_with(monkeypatch, fake)

    df = provider.get_financials("income", symbols, latest_only=True)

    assert df.height == 2
    assert fake.stmt_calls == [("income", sym, 1) for sym in symbols]


def test_batch_missing_group_falls_back_to_single(monkeypatch):
    """上游省略的标的 (未知代码) 单标的补查, 合法空组保留为空。"""
    symbols = ["600519.SH", "000001.SZ"]
    fake = _BatchFinClient({"600519.SH": [_INCOME_ROW]})
    provider = _provider_with(monkeypatch, fake)

    df = provider.get_financials("income", symbols, latest_only=True)

    assert df.height == 1  # 000001.SZ 单标的也无数据
    assert fake.stmt_calls == [("income", "000001.SZ", 1)]


def test_batch_client_validates_groups():
    """客户端拒绝未知/重复分组, 防止把错标的报表写入本地。"""
    client = fc.FuyaoClient(api_key="test-key")
    calls: list[tuple] = []

    class _Transport:
        def close(self):
            pass

        def get(self, path, params):
            calls.append((path, params))
            class _Resp:
                status_code = 200
                @staticmethod
                def json():
                    return {"code": 0, "data": {"item": [
                        {"thscode": "600519.SH", "timestamp": 1, "item": []},
                        {"thscode": "000858.SZ", "timestamp": None, "item": []},
                    ]}}
            return _Resp()

    client._http = _Transport()
    out = client.financial_statements_batch("income", ["600519.SH", "000858.SZ"], limit=3)
    assert out == {"600519.SH": [], "000858.SZ": []}
    assert calls[0][0] == "/api/a-share/financials/income-statements-batch"
    assert calls[0][1]["thscodes"] == "600519.SH,000858.SZ"
    assert calls[0][1]["limit"] == 3

    with pytest.raises(fc.FuyaoError, match="最多10"):
        client.financial_statements_batch("income", [f"{i}.SH" for i in range(11)])
    client.close()


# ---- 派生财务因子 (三表 canonical 列, 2026-11-28) ----

_BALANCE_ROW = {
    "period_end_ms": 1782748800000,
    "report_date_ms": 1786723200000,
    "assets_total": 200000000000.0,
    "cash": 20000000000.0,
    "accounts_receivable": 10000000000.0,
}
_CASHFLOW_ROW = {
    "period_end_ms": 1782748800000,
    "report_date_ms": 1786723200000,
    "act_cash_flow_net": 23000000000.0,
    "pay_fixed_assets_etc_cash": 5000000000.0,
}
# 利润表补上派生所需字段 (营业利润/研发费用)
_DERIVED_INCOME_ROW = dict(
    _INCOME_ROW,
    operating_profit=20000000000.0,
    research_and_development_expenses=5000000000.0,
)


def test_derived_metrics_from_three_statements(monkeypatch):
    """派生因子由三表同报告期 canonical 列计算, 分母为 0 时不产值。"""
    fake = _FakeFinClient(statements={
        "income": [_DERIVED_INCOME_ROW],
        "balance_sheet": [_BALANCE_ROW],
        "cash_flow": [_CASHFLOW_ROW],
    })
    provider = _provider_with(monkeypatch, fake)
    df = provider.get_financials("metrics", ["600519.SH"], latest_only=True)
    row = df.to_dicts()[0]

    revenue = _DERIVED_INCOME_ROW["operating_income"]
    assert row["rd_ratio"] == pytest.approx(5e9 / revenue * 100)
    assert row["operating_margin"] == pytest.approx(2e10 / revenue * 100)
    assert row["cash_asset_ratio"] == pytest.approx(10.0)  # 2e10 / 2e11
    assert row["receivable_asset_ratio"] == pytest.approx(5.0)
    assert row["ocf_to_net_income"] == pytest.approx(
        23e9 / _DERIVED_INCOME_ROW["net_profit"]
    )
    assert row["capex_to_revenue"] == pytest.approx(5e9 / revenue * 100)


def test_derived_metrics_skip_zero_denominator(monkeypatch):
    """分母 0/空不伪造 0 值 (会污染截面排名)。"""
    income = dict(_DERIVED_INCOME_ROW, operating_income=0.0)
    fake = _FakeFinClient(statements={
        "income": [income],
        "balance_sheet": [dict(_BALANCE_ROW, assets_total=0.0)],
        "cash_flow": [dict(_CASHFLOW_ROW, act_cash_flow_net=None)],
    })
    provider = _provider_with(monkeypatch, fake)
    df = provider.get_financials("metrics", ["600519.SH"], latest_only=True)

    for col in ("rd_ratio", "operating_margin", "cash_asset_ratio", "capex_to_revenue"):
        assert col not in df.columns or df[col].null_count() == df.height
    assert "ocf_to_net_income" not in df.columns  # 分子空 → 不写列


def test_derived_metrics_with_batch_endpoint(monkeypatch):
    """批量端点同样为派生因子提供三表数据。"""
    symbols = ["600519.SH", "000858.SZ"]
    fake = _BatchFinClient({
        sym: [_DERIVED_INCOME_ROW] for sym in symbols
    })
    # 让批量客户端按 stmt 返回三表
    def _batch(stmt, thscodes, limit=1):
        rows = {
            "income": [_DERIVED_INCOME_ROW],
            "balance_sheet": [_BALANCE_ROW],
            "cash_flow": [_CASHFLOW_ROW],
        }[stmt]
        fake.batch_calls.append((stmt, tuple(thscodes), limit))
        return {code: [dict(r, thscode=code) for r in rows] for code in thscodes}

    fake.financial_statements_batch = _batch
    provider = _provider_with(monkeypatch, fake)

    df = provider.get_financials("metrics", symbols, latest_only=True)

    assert df.height == 2
    assert all(df["rd_ratio"].to_list())
    stmt_set = {call[0] for call in fake.batch_calls}
    assert stmt_set == {"income", "balance_sheet", "cash_flow"}


def test_merge_fills_missing_cells_from_old_rows():
    """逐列填空: 同报告期新行缺的列由旧行补齐, 有值则覆盖 (并集共存语义)。"""
    old = pl.DataFrame({
        "symbol": ["600519.SH", "600519.SH"],
        "period_end": ["2026-03-31", "2026-06-30"],
        "announce_date": ["2026-04-20", "2026-08-10"],
        "diluted_eps": [68.1, 70.2],       # tickflow 提供, fuyao 没有
        "net_income": [280.0, 460.0],
    })
    new = pl.DataFrame({
        "symbol": ["600519.SH"],
        "period_end": ["2026-06-30"],
        "announce_date": ["2026-08-15"],   # 更晚公告 → 该期以新行为基准
        "net_income": [461.5],             # 修正值覆盖
        # diluted_eps 缺失 → 由旧行 70.2 补齐
        "bps": [200.99],                   # fuyao 扩展列, 旧行没有
    })
    merged = _merge_report_history(old, new).to_dicts()
    assert len(merged) == 2
    q2 = next(r for r in merged if r["period_end"] == "2026-06-30")
    assert q2["net_income"] == pytest.approx(461.5)   # 新值覆盖
    assert q2["diluted_eps"] == pytest.approx(70.2)   # 旧行补齐
    assert q2["bps"] == pytest.approx(200.99)         # 扩展列并入
    q1 = next(r for r in merged if r["period_end"] == "2026-03-31")
    assert q1["diluted_eps"] == pytest.approx(68.1)   # 未触碰期原样保留
    # 旧公告覆盖新公告的倒序场景: announce 早的行不覆盖晚的
    reversed_new = pl.DataFrame({
        "symbol": ["600519.SH"],
        "period_end": ["2026-06-30"],
        "announce_date": ["2026-08-01"],
        "net_income": [999.0],
    })
    q2b = _merge_report_history(old, reversed_new).to_dicts()[1]
    # 公告更晚的 old 行 (08-10) 胜出, 早公告的新行不覆盖 → 业绩修正以最新公告为准
    assert q2b["net_income"] == pytest.approx(460.0)
