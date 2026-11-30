"""发版一致性校验 — 版本号、CHANGELOG 与 tag 三者的唯一检查入口。

为什么需要它: 版本号散落在多处文件 + 一份变更日志 + 一个 git tag 上, 任何一处
漏改都会产生「界面显示 1.0.0、镜像标签 1.0.1、Release 说明写着 1.0.2」这类无法
自证的漂移。发版出错后回滚成本高, 所以在 CI/CD 的第一道门就拦住。

校验项:
  1. frontend/package.json 的 version 是合法 semver
  2. VERSION / 两份 pyproject.toml / _FALLBACK_VERSION / 两份 uv.lock 与它完全一致
     (委托 scripts/sync_versions.py)
  3. CHANGELOG.md 存在 ## [<version>] - YYYY-MM-DD 条目, 日期合法且不在未来
     (「今天」按北京时间 Asia/Shanghai 判定, CI runner 默认 UTC 时会差 8 小时)
  4. CHANGELOG.md 最新的正式版本就是当前 version (防止发了版却没写日志)
  5. CHANGELOG.md 保留 ## [Unreleased] 段 (下一个版本的工作区)
  6. 传了 --tag 时, tag (vX.Y.Z) 必须与 version 一致

用法:
    python3 scripts/check_version.py                 # 本地 / CI 常规检查
    python3 scripts/check_version.py --tag v1.0.0    # 发版流水线额外校验 tag
    python3 scripts/check_version.py --quiet         # 只在失败时输出

退出码: 0 全部通过 / 1 有不一致 / 2 环境问题 (文件缺失等)。
"""
from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import sync_versions as sv  # noqa: E402  (同目录脚本, 复用版本读取与派生校验)

CHANGELOG = ROOT / "CHANGELOG.md"
SEMVER = re.compile(r"^(?P<major>0|[1-9]\d*)\.(?P<minor>0|[1-9]\d*)\.(?P<patch>0|[1-9]\d*)$")
# 只认正式版本条目; [Unreleased] 与预发布条目单独处理
RELEASE_HEADING = re.compile(r"^## \[(?P<ver>\d+\.\d+\.\d+)\] - (?P<date>\d{4}-\d{2}-\d{2})$")
UNRELEASED_HEADING = re.compile(r"^## \[Unreleased\]", re.MULTILINE)
BEIJING_TZ = ZoneInfo("Asia/Shanghai")


def beijing_today() -> dt.date:
    """发版日志的「今天」口径: 北京时间, 不受 CI runner 的 UTC 时区影响。"""
    return dt.datetime.now(BEIJING_TZ).date()


def read_changelog() -> tuple[list[tuple[str, str]], bool]:
    """返回 ([(version, date), ...] 按文件顺序), 是否存在 Unreleased 段。"""
    text = CHANGELOG.read_text(encoding="utf-8")
    rows = []
    for line in text.splitlines():
        m = RELEASE_HEADING.match(line.strip())
        if m:
            rows.append((m.group("ver"), m.group("date")))
    return rows, bool(UNRELEASED_HEADING.search(text))


def check_tag(tag: str, ver: str) -> str | None:
    want = f"v{ver}"
    if tag != want:
        return f"tag 为 {tag}, 但 frontend/package.json 是 {want}。发版 tag 必须与版本号一致"
    return None


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description="版本号 / CHANGELOG / tag 一致性校验")
    parser.add_argument("--tag", help="待校验的发版 tag, 如 v1.0.0")
    parser.add_argument("--quiet", action="store_true", help="只在失败时输出")
    args = parser.parse_args()

    problems: list[str] = []

    # 1. 权威版本号格式
    try:
        ver = sv.pkg_version()
    except Exception as e:  # noqa: BLE001
        print(f"✗ 读不到 frontend/package.json 的 version: {e}", file=sys.stderr)
        return 2
    if not SEMVER.match(ver):
        problems.append(f"frontend/package.json 的 version={ver!r} 不是 X.Y.Z 形式")

    # 2. 各处伴生标记 (pyproject / VERSION / 回退值 / uv.lock)
    changed = sv.sync(ver, check=True)
    if changed:
        problems.append("以下文件版本与 frontend/package.json 不一致: " + ", ".join(changed))

    # 3-5. CHANGELOG
    if not CHANGELOG.is_file():
        problems.append("缺少 CHANGELOG.md")
    else:
        rows, has_unreleased = read_changelog()
        if not has_unreleased:
            problems.append("CHANGELOG.md 缺少 `## [Unreleased]` 段, 下个版本的改动将无处记录")
        hits = [(v, d) for v, d in rows if v == ver]
        if not hits:
            problems.append(
                f"CHANGELOG.md 没有 `## [{ver}] - YYYY-MM-DD` 条目。"
                f"发版前把 [Unreleased] 改成当前版本并补日期"
            )
        else:
            _, date = hits[0]
            try:
                day = dt.date.fromisoformat(date)
                today = beijing_today()
                if day > today:
                    problems.append(f"CHANGELOG 里 {ver} 的日期 {date} 晚于今天, 不允许预填未来日期")
            except ValueError:
                problems.append(f"CHANGELOG 里 {ver} 的日期 {date} 不是合法的 YYYY-MM-DD")
        if rows and rows[0][0] != ver:
            problems.append(
                f"CHANGELOG 最新的正式版本是 {rows[0][0]}, 但当前版本是 {ver}; "
                f"按时间倒序排列, 最新版本必须在最上面"
            )

    # 6. tag
    if args.tag:
        msg = check_tag(args.tag, ver)
        if msg:
            problems.append(msg)

    if problems:
        print(f"✗ 版本一致性校验未通过 (当前 version={ver}):")
        for p in problems:
            print(f"  - {p}")
        print("\n修复: 改 frontend/package.json → python3 scripts/sync_versions.py"
              " → 补 CHANGELOG → 重试。")
        return 1

    if not args.quiet:
        print(f"✓ 版本一致: v{ver} (package.json / VERSION / backend / mcp-server / CHANGELOG)")
        if args.tag:
            print(f"✓ tag 匹配: {args.tag}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
