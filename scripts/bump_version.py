"""发版时改版本号 — 一条命令完成「五处版本文件 + CHANGELOG」的机械改动。

手工发版的痛点: 版本号在五处文件、CHANGELOG 里还有一个标题要挪、日期要填。
漏一处, CI 的 check_version.py 才会告诉你, 而那时往往已经在 tag 上。

本脚本只做机械部分:
  1. 校验目标版本是合法 semver 且大于当前版本
  2. 写 frontend/package.json (唯一权威)
  3. 调用 sync_versions.py 派生 VERSION / backend/pyproject.toml /
     _FALLBACK_VERSION / mcp-server/pyproject.toml
  4. 把 CHANGELOG 的 [Unreleased] 段整体改名为 ## [X.Y.Z] - YYYY-MM-DD,
     并在顶部重开一个空的 [Unreleased]

条目归到哪个分类、哪条改动算一个版本, 仍然由人决定 —— 脚本只搬标题, 不改内容。

用法:
    python3 scripts/bump_version.py 1.1.0              # 用今天作为发布日期
    python3 scripts/bump_version.py 1.1.0 --date 2026-12-01
    python3 scripts/bump_version.py 1.1.0 --dry-run    # 只看会改什么
    python3 scripts/bump_version.py 1.1.0 --no-changelog  # 只改版本号 (不推荐)

之后:
    python3 scripts/check_version.py
    git add -A && git commit -m "chore(release): v1.1.0"
    git tag v1.1.0 && git push origin main v1.1.0
"""
from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import sync_versions as sv  # noqa: E402

CHANGELOG = ROOT / "CHANGELOG.md"
SEMVER = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
UNRELEASED = re.compile(r"^## \[Unreleased\]\s*$", re.MULTILINE)
EMPTY_TEMPLATE = (
    "## [Unreleased]\n\n"
    "### 新增\n\n### 变更\n\n### 修复\n\n### 文档\n\n### 工程\n\n---\n\n"
)


def parse_ver(text: str) -> tuple[int, int, int]:
    m = SEMVER.match(text.strip())
    if not m:
        raise SystemExit(f"✗ 版本号 {text!r} 不是 X.Y.Z 形式 (如 1.1.0)")
    return int(m.group(1)), int(m.group(2)), int(m.group(3))


def set_pkg_version(ver: str) -> None:
    """只改 version 这一行, 保留 package.json 原有排版 (缩进/键顺序/换行)。"""
    pkg = sv.PKG
    text = pkg.read_text(encoding="utf-8")
    new, n = re.subn(r'("version"\s*:\s*")[^"]*(")', rf"\g<1>{ver}\g<2>", text, count=1)
    if n != 1:
        raise SystemExit("✗ frontend/package.json 里找不到 version 字段")
    pkg.write_text(new, encoding="utf-8")


def promote_changelog(ver: str, date: str) -> str:
    """把 [Unreleased] 段改名成正式版本, 顶部重开空段。返回提示信息。"""
    if not CHANGELOG.is_file():
        raise SystemExit("✗ 缺少 CHANGELOG.md")
    text = CHANGELOG.read_text(encoding="utf-8")

    m = UNRELEASED.search(text)
    if not m:
        raise SystemExit("✗ CHANGELOG.md 里没有 `## [Unreleased]` 段, 无法确定本次要发布的条目")

    head, tail = text[: m.start()], text[m.end():]
    # Unreleased 的内容止于紧随其后的分隔线 `---`
    sep = re.search(r"^---\s*$", tail, re.MULTILINE)
    if not sep:
        raise SystemExit("✗ CHANGELOG.md 的 [Unreleased] 段后面没有 `---` 分隔线")
    body = tail[: sep.start()].strip()
    rest = tail[sep.end():].lstrip("\n")

    # 判断是否只有空分类骨架 (没有实际条目)
    meaningful = [
        line for line in body.splitlines()
        if line.strip() and not line.startswith("###") and not line.startswith("<!--")
    ]

    section = f"## [{ver}] - {date}\n"
    if body:
        section += "\n" + body + "\n"
    # 版本段之间统一用 `---` 分隔, 与文件既有排版保持一致
    section += "\n---\n\n"
    new_text = head + EMPTY_TEMPLATE + section + rest
    CHANGELOG.write_text(new_text, encoding="utf-8")
    if meaningful:
        return f"CHANGELOG: [Unreleased] → [{ver}] - {date} ({len(meaningful)} 条)"
    return f"CHANGELOG: [Unreleased] → [{ver}] - {date} ⚠ 该段没有任何条目, 请确认是否漏记"


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description="改版本号并整理 CHANGELOG")
    parser.add_argument("version", help="目标版本, 如 1.1.0 (不带 v)")
    parser.add_argument("--date", default=dt.date.today().isoformat(), help="发布日期 YYYY-MM-DD, 默认今天")
    parser.add_argument("--dry-run", action="store_true", help="只显示将要做的改动")
    parser.add_argument("--no-changelog", action="store_true", help="只改版本号, 不动 CHANGELOG")
    args = parser.parse_args()

    target = args.version.lstrip("v")
    cur = sv.pkg_version()
    if parse_ver(target) <= parse_ver(cur):
        raise SystemExit(f"✗ 目标版本 {target} 必须大于当前版本 {cur}")
    try:
        dt.date.fromisoformat(args.date)
    except ValueError:
        raise SystemExit(f"✗ 日期 {args.date} 不是合法的 YYYY-MM-DD")

    print(f"版本: {cur} → {target}  (发布日期 {args.date})")
    if args.dry_run:
        print("  - frontend/package.json  version")
        print("  - VERSION / backend/pyproject.toml / _FALLBACK_VERSION / mcp-server/pyproject.toml")
        if not args.no_changelog:
            print(f"  - CHANGELOG.md: [Unreleased] → [{target}] - {args.date}, 顶部重开空段")
        print("(dry-run, 未写入)")
        return 0

    set_pkg_version(target)
    changed = sv.sync(target)
    print("  ✓ 版本文件: frontend/package.json" + (f", {', '.join(changed)}" if changed else " (其余四处已一致)"))
    if not args.no_changelog:
        print("  ✓ " + promote_changelog(target, args.date))

    print(
        "\n下一步:\n"
        "  python3 scripts/check_version.py\n"
        f'  git add -A && git commit -m "chore(release): v{target}"\n'
        f"  git tag v{target} && git push origin main v{target}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
