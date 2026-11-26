"""检测器注册表。"""

from __future__ import annotations

from ..context import ScanContext
from ..models import CheckResult
from . import deps, docs, paths, secrets, windows
from . import run as run_checker

RUNNERS = [
    ("docs", docs.run),
    ("deps", deps.run),
    ("run", run_checker.run),
    ("windows", windows.run),
    ("paths", paths.run),
    ("secrets", secrets.run),
]


def run_all(ctx: ScanContext) -> list[CheckResult]:
    checks: list[CheckResult] = []
    for _, fn in RUNNERS:
        checks.extend(fn(ctx))
    return checks