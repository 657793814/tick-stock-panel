"""AI 生成策略通用约束 — 对应 docs/ai-strategy-constraints-plan.md §4/§6。

覆盖 P0 提示词通用约束落点、P1 AST 硬校验（负向 shift / 非确定性当前时间）
以及合法策略不被误伤。新增测试须证明：约束在、硬校验拦截、合法写法放行。
"""
from __future__ import annotations

import pytest

from app.strategy.ai_generator import (
    _SYSTEM_PREFIX,
    AIStrategyGenerator,
)
from app.strategy.prompt_builder import build_step2


def _validate(code: str, **kwargs) -> None:
    AIStrategyGenerator._validate_ai_constraints(code)


def _strategy_skeleton(code_body: str) -> str:
    """拼一个合法结构：可 import 模块 + 含 META 与 filter 入口的骨架。"""
    meta = 'META = {"id": "ai_shift", "scoring": {}}'
    return f"import polars as pl\n\n{meta}\n\ndef filter(df, params):\n    return {code_body}\n"


# ================================================================
# P0: 系统提示包含通用约束
# ================================================================
def test_system_prefix_contains_common_constraints():
    for keyword in (
        "通用约束",
        "禁止未来函数",
        "确定性",
        "A股制度",
        "鲁棒性",
        "数据口径",
        "克制过拟合",
        "性能",
    ):
        assert keyword in _SYSTEM_PREFIX
    # 约束插入在「要求」之后、「策略开发指南」之前
    assert _SYSTEM_PREFIX.index("通用约束") < _SYSTEM_PREFIX.index("--- 策略开发指南 ---")


# ================================================================
# P1: 负向 shift 被 AST 硬校验拦截
# ================================================================
def test_negative_shift_literal_rejected():
    code = _strategy_skeleton("pl.col('close').shift(-1)")
    with pytest.raises(ValueError, match="通用约束"):
        _validate(code)


def test_negative_shift_periods_rejected():
    code = _strategy_skeleton("pl.col('close').shift(periods=-1)")
    with pytest.raises(ValueError, match="通用约束"):
        _validate(code)


def test_negative_shift_n_keyword_rejected():
    code = _strategy_skeleton("pl.col('close').shift(n=-1)")
    with pytest.raises(ValueError, match="通用约束"):
        _validate(code)


def test_positive_shift_legal_not_rejected():
    code = _strategy_skeleton("pl.col('close').shift(1)")
    # 合法正向 shift 不应触发通用约束拦截
    _validate(code)
    # 且整条策略经完整校验链路仍可通过
    assert AIStrategyGenerator().validate_code(code)["valid"] is True


# ================================================================
# P1: 非确定性当前时间被拦截（仅按 datetime 导入识别，避免误伤同名方法）
# ================================================================
def test_datetime_now_alias_rejected():
    code = (
        "import datetime\n"
        "import polars as pl\n"
        "META = {\"id\": \"ai_time\", \"scoring\": {}}\n"
        "def filter(df, params):\n"
        "    return datetime.now()\n"
    )
    with pytest.raises(ValueError, match="通用约束"):
        _validate(code)


def test_datetime_utcnow_alias_rejected():
    code = (
        "import datetime as dt\n"
        "import polars as pl\n"
        "META = {\"id\": \"ai_time\", \"scoring\": {}}\n"
        "def filter(df, params):\n"
        "    return dt.utcnow()\n"
    )
    with pytest.raises(ValueError, match="通用约束"):
        _validate(code)


def test_date_today_import_rejected():
    code = (
        "from datetime import date, datetime\n"
        "import polars as pl\n"
        "META = {\"id\": \"ai_time\", \"scoring\": {}}\n"
        "def filter(df, params):\n"
        "    return date.today()\n"
    )
    with pytest.raises(ValueError, match="通用约束"):
        _validate(code)


def test_datetime_attribute_without_call_not_rejected():
    """只拦调用，不拦把方法当值引用的写法。"""
    code = (
        "import datetime\n"
        "import polars as pl\n"
        "META = {\"id\": \"ai_time\", \"scoring\": {}}\n"
        "def filter(df, params):\n"
        "    return datetime.now\n"
    )
    _validate(code)


def test_non_datetime_now_alias_not_rejected():
    """仅当调用方来自 datetime 导入的别名时判定，避免误伤普通对象同名方法。"""
    code = (
        "import polars as pl\n"
        "META = {\"id\": \"ai_time\", \"scoring\": {}}\n"
        "def filter(df, params):\n"
        "    return other.now()\n"
    )
    _validate(code)  # other.now() 不是 datetime 别名，不应被拦截


# ================================================================
# 端到端：needs_structural_repair 将通用约束错误视为需重写
# ================================================================
def test_ai_constraint_error_triggers_repair_decision():
    result = AIStrategyGenerator().validate_code(
        _strategy_skeleton("pl.col('close').shift(-1)")
    )
    assert not result["valid"]
    assert result["error"].startswith("通用约束：")
    # 该错误应触发 needs_structural_repair（让模型获得一次完整重写机会）
    assert AIStrategyGenerator().needs_structural_repair(result) is True


# ================================================================
# 第二步修改提示同样包含通用约束（文档同步 §5）
# ================================================================
def test_step2_prompt_contains_common_constraints():
    prompt = build_step2("META = {}", "调整参数和评分")
    assert "通用约束" in prompt
