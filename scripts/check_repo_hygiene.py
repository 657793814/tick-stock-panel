#!/usr/bin/env python3
"""仓库洁净检查 — 拦住「测试/运行产物被 git add -A 带进仓库」。

背景: 曾用 `pytest --basetemp=.pytest-tmp-all` 跑用例, 跑完留下 140M / 3 万
个假数据文件, 一次 `git add -A` 全部入库。这些文件对仓库零价值, 却会永久
留在 git 历史里, 每次 clone 都要拖着。

用法:
    python scripts/check_repo_hygiene.py            # 查已跟踪文件 + 磁盘残留
    python scripts/check_repo_hygiene.py --dirty    # 额外要求工作区干净(跑完测试后用)
    python scripts/check_repo_hygiene.py --quiet    # 只在有问题时输出

退出码: 0 干净 / 1 有垃圾 / 2 无法执行(git 不可用等)。
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

# 磁盘残留扫描: 这些目录名一旦出现就一定是 pytest --basetemp 的产物, 不存在
# 「正常情况」。即使 .gitignore 已覆盖, 也要提示清掉 —— 140M 的假数据留在
# 工作区, 下次 git add -A 又会重演。
WORKTREE_JUNK_DIR = re.compile(r"^\.pytest[-_]?(tmp|basetemp)")
WORKTREE_SKIP_DIR = {".git", ".venv", "node_modules", "__pycache__", "data", "dist", ".workbuddy"}

# (正则, 说明, 修复建议)
RULES: list[tuple[re.Pattern[str], str, str]] = [
    (
        re.compile(r"(^|/)\.pytest[-_]?tmp"),
        "pytest --basetemp 临时目录",
        "它只是用例隔离用的假 data, 删掉即可",
    ),
    (
        re.compile(r"(^|/)\.pytest[-_]?basetemp"),
        "pytest basetemp 目录",
        "它只是用例隔离用的假 data, 删掉即可",
    ),
    (
        re.compile(r"(^|/)\.pytest_cache(/|$)"),
        "pytest 缓存目录",
        "已被 .gitignore 覆盖, 不该入库",
    ),
    (
        re.compile(r"(^|/)__pycache__(/|$)|\.py[co]$"),
        "Python 字节码",
        "编译产物, 不该入库",
    ),
    (
        re.compile(r"(^|/)MagicMock(/|$)"),
        "测试把 MagicMock 当 data_dir 生成的目录",
        "测试副产物, 不该入库",
    ),
    (
        re.compile(r"(^|/)\.DS_Store$"),
        "macOS 目录元数据",
        "不该入库",
    ),
    (
        re.compile(r"(^|/)node_modules/"),
        "Node 依赖目录",
        "不该入库",
    ),
    (
        re.compile(r"^backend/(app/)?static/"),
        "后端静态构建产物",
        "前端构建产出, 不该入库",
    ),
    (
        re.compile(r"^(backend/)?data/(?!\.gitkeep$)"),
        "运行时数据目录",
        "K线/财务/自选等运行时数据, 不该入库",
    ),
]


def _git(*args: str) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} 失败: {proc.stderr.strip()}")
    return proc.stdout


def tracked_junk() -> dict[str, list[str]]:
    """返回 {规则说明: [路径...]}, 只统计确实对得上的条目。"""
    paths = [p for p in _git("ls-files", "-z").split("\0") if p]
    hits: dict[str, list[str]] = {}
    for path in paths:
        for pattern, label, _hint in RULES:
            if pattern.search(path):
                hits.setdefault(label, []).append(path)
                break
    return hits


def dirty_paths() -> list[str]:
    out = _git("status", "--porcelain", "-uall")
    return [line for line in out.splitlines() if line.strip()]


def worktree_junk() -> list[Path]:
    """扫工作区里残留的 pytest basetemp 目录 (含已被 .gitignore 覆盖的)。"""
    found: list[Path] = []
    for root, dirs, _files in os.walk(REPO_ROOT):
        keep: list[str] = []
        for name in dirs:
            if name in WORKTREE_SKIP_DIR:
                continue
            if WORKTREE_JUNK_DIR.match(name):
                found.append(Path(root) / name)
                continue  # 不再往里走
            keep.append(name)
        dirs[:] = keep
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description="仓库洁净检查")
    parser.add_argument(
        "--dirty",
        action="store_true",
        help="额外要求工作区干净(跑完测试后应无任何改动/新增)",
    )
    parser.add_argument("--quiet", action="store_true", help="只在有问题时输出")
    parser.add_argument(
        "--no-worktree",
        action="store_true",
        help="跳过磁盘残留扫描 (CI 只有 checkout, 扫了也没意义, 可省几毫秒)",
    )
    args = parser.parse_args()

    if not (REPO_ROOT / ".git").exists():
        print(f"✗ 不是 git 仓库: {REPO_ROOT}", file=sys.stderr)
        return 2

    try:
        hits = tracked_junk()
        dirty = dirty_paths() if args.dirty else []
    except RuntimeError as e:  # git 缺失 / 仓库损坏
        print(f"✗ {e}", file=sys.stderr)
        return 2

    left = [] if args.no_worktree else worktree_junk()

    failed = False

    if hits:
        failed = True
        total = sum(len(v) for v in hits.values())
        print(f"✗ 已跟踪的构建/测试产物: {total} 个文件")
        for label, paths in sorted(hits.items(), key=lambda kv: -len(kv[1])):
            hint = next(h for p, l, h in RULES if l == label)
            print(f"  - {label}: {len(paths)} 个 ({hint})")
            for p in paths[:5]:
                print(f"      {p}")
            if len(paths) > 5:
                print(f"      ... 还有 {len(paths) - 5} 个")
        top = sorted(hits.items(), key=lambda kv: -len(kv[1]))[0][1][0]
        prefix = "/".join(top.split("/")[:2])
        print("\n  修复: git rm -r --cached <目录>   # 只取消跟踪, 本地文件保留")
        print(f"        例: git rm -r --cached {prefix}")

    if args.dirty and dirty:
        failed = True
        print(f"✗ 工作区不干净: {len(dirty)} 项 (跑测试/构建不应改动仓库)")
        for line in dirty[:10]:
            print(f"    {line}")
        if len(dirty) > 10:
            print(f"    ... 还有 {len(dirty) - 10} 项")
        print("\n  多为测试把临时数据写进了仓库; 改成 tmp_path / 仓库外临时目录。")

    if left:
        failed = True
        print(f"✗ 工作区残留 pytest basetemp 目录: {len(left)} 个 (未入库但会越积越大)")
        for p in left[:5]:
            print(f"    {p.relative_to(REPO_ROOT)}")
        if len(left) > 5:
            print(f"    ... 还有 {len(left) - 5} 个")
        print("\n  修复: 删掉即可, 下次用 --basetemp=\"$(mktemp -d)/pytest\"。")

    if failed:
        return 1

    if not args.quiet:
        print("✓ 仓库洁净: 无构建/测试产物, 工作区无残留")
    return 0


if __name__ == "__main__":
    sys.exit(main())
