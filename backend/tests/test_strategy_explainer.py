"""策略大白话解读：服务层提示词契约 + API 只读/失败路径。"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api.strategy import explain_strategy
from app.services import ai_provider, strategy_explainer
from app.strategy.engine import StrategyEngine

_CODE = '''"""解读测试策略"""
import polars as pl

META = {
    "id": "explain_demo",
    "name": "解读测试策略",
    "description": "用于大白话解读测试",
    "params": [],
    "scoring": {},
}

ENTRY_SIGNALS = []
EXIT_SIGNALS = []

def filter_history(df: pl.DataFrame, params: dict) -> pl.DataFrame:
    return df.filter(pl.col("close") > 10)
'''


@pytest.fixture
def request_with_strategy(tmp_path):
    custom_dir = tmp_path / "strategies" / "custom"
    custom_dir.mkdir(parents=True)
    (custom_dir / "explain_demo.py").write_text(_CODE, encoding="utf-8")
    engine = StrategyEngine(strategy_dirs=[custom_dir])
    repo = SimpleNamespace(store=SimpleNamespace(data_dir=tmp_path))
    return SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(repo=repo, strategy_engine=engine))
    )


def _enable_ai(monkeypatch):
    """与 /api/strategies/ai/status 同一套配置判定，避免测试依赖本机 AI 设置。"""
    monkeypatch.setattr(ai_provider, "ai_configured", lambda provider=None: True)
    monkeypatch.setattr(ai_provider, "current_ai_provider", lambda: "openai_compat")
    monkeypatch.setattr(ai_provider, "current_ai_model", lambda: "test-model")


@pytest.mark.asyncio
async def test_explain_strategy_sends_code_with_plain_language_rules(monkeypatch):
    captured: dict = {}

    async def fake_generate(messages, **kwargs):
        captured["messages"] = messages
        captured["kwargs"] = kwargs
        return "  一、挑股票\n它会看收盘价。\nAI 解读仅供参考，不构成投资建议。  "

    monkeypatch.setattr(strategy_explainer, "generate_ai_text", fake_generate)
    result = await strategy_explainer.explain_strategy(_CODE)

    assert result.startswith("一、挑股票") and result.endswith("不构成投资建议。")
    prompt = captured["messages"][0]["content"]
    for heading in ("挑什么样的股票", "按什么顺序排名", "什么时候买", "参数怎么调"):
        assert heading in prompt
    assert "不要脑补" in prompt
    assert _CODE in captured["messages"][1]["content"]
    assert captured["kwargs"]["temperature"] == 0.2


@pytest.mark.asyncio
async def test_explain_strategy_rejects_empty_ai_response(monkeypatch):
    async def fake_generate(messages, **kwargs):
        return "  \n  "

    monkeypatch.setattr(strategy_explainer, "generate_ai_text", fake_generate)
    with pytest.raises(RuntimeError, match="未返回解读内容"):
        await strategy_explainer.explain_strategy(_CODE)


@pytest.mark.asyncio
async def test_explain_endpoint_reads_saved_code(monkeypatch, request_with_strategy):
    seen: dict = {}

    async def fake_explain(code):
        seen["code"] = code
        return "大白话解读"

    _enable_ai(monkeypatch)
    monkeypatch.setattr(strategy_explainer, "explain_strategy", fake_explain)

    result = await explain_strategy("explain_demo", request_with_strategy)

    assert result == {"explanation": "大白话解读"}
    assert "filter_history" in seen["code"]


@pytest.mark.asyncio
async def test_explain_endpoint_requires_ai_config(monkeypatch, request_with_strategy):
    monkeypatch.setattr(ai_provider, "ai_configured", lambda provider=None: False)
    with pytest.raises(HTTPException) as exc:
        await explain_strategy("explain_demo", request_with_strategy)
    assert exc.value.status_code == 400
    assert "AI 未配置" in exc.value.detail


@pytest.mark.asyncio
async def test_explain_endpoint_requires_model_for_non_codex(monkeypatch, request_with_strategy):
    _enable_ai(monkeypatch)
    monkeypatch.setattr(ai_provider, "current_ai_model", lambda: "")
    with pytest.raises(HTTPException) as exc:
        await explain_strategy("explain_demo", request_with_strategy)
    assert exc.value.status_code == 400


@pytest.mark.asyncio
async def test_explain_endpoint_unknown_strategy_404(monkeypatch, request_with_strategy):
    _enable_ai(monkeypatch)
    with pytest.raises(HTTPException) as exc:
        await explain_strategy("missing_strategy", request_with_strategy)
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_explain_endpoint_does_not_leak_provider_error(monkeypatch, request_with_strategy):
    async def failing_explain(code):
        raise RuntimeError("sk-secret-leaked-by-provider")

    _enable_ai(monkeypatch)
    monkeypatch.setattr(strategy_explainer, "explain_strategy", failing_explain)
    with pytest.raises(HTTPException) as exc:
        await explain_strategy("explain_demo", request_with_strategy)
    assert exc.value.status_code == 502
    assert "sk-secret-leaked-by-provider" not in str(exc.value.detail)
