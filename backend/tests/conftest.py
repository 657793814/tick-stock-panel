"""后端测试全局配置 — 只放「防呆」守卫, 不放夹具。

守卫一: 禁止把 pytest 的 basetemp 指到仓库内。
    曾有人用 `--basetemp=.pytest-tmp-all` 做用例隔离, 跑完留下一份完整的假
    data 快照 (140M / 3 万文件), 随后 `git add -A` 把它们整批提交进仓库。
    这类目录一定不是产物, 一律拒在仓库外: 想隔离就用 `mktemp -d` 指到 /tmp。
"""
from __future__ import annotations

from pathlib import Path

import pytest

# tests/conftest.py → tests → backend → 仓库根
REPO_ROOT = Path(__file__).resolve().parents[2]


def pytest_configure(config: pytest.Config) -> None:
    """--basetemp 落在仓库内时直接用法报错, 不留任何运行时目录。"""
    given = config.option.basetemp
    if not given:
        return
    path = Path(given).expanduser()
    if not path.is_absolute():
        path = Path.cwd() / path
    path = path.resolve()
    try:
        path.relative_to(REPO_ROOT)
    except ValueError:
        return  # 仓库外, 允许
    raise pytest.UsageError(
        f"--basetemp 不能指向仓库内: {path}\n"
        "pytest 会在里面生成整份 data 假数据, 极易被 git add -A 误提交。\n"
        "改用仓库外的临时目录, 例如:\n"
        "  uv run pytest tests -q --basetemp=\"$(mktemp -d)/pytest\""
    )
