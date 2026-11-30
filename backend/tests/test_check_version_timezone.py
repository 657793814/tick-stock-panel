"""版本一致性校验的时区回归: CI runner 默认 UTC, 不能把北京时间当天的
CHANGELOG 日期误判为未来日期。
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_check_version_accepts_beijing_today_under_utc_runner() -> None:
    """TZ=UTC 下跑校验应通过 (北京时间当天在 UTC 还是前一天)。"""
    env = os.environ.copy()
    env["TZ"] = "UTC"
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "check_version.py"), "--quiet"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
