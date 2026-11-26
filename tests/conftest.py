"""pytest 公共配置：隔离数据目录、关闭 AI 调用。"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# 必须在 import backend.app.config 之前设置：config 在导入时就会创建目录
os.environ.setdefault("LLM_DISABLED", "1")
os.environ["DATA_DIR"] = str(ROOT / ".pytest-data")
sys.path.insert(0, str(ROOT))

import pytest  # noqa: E402


@pytest.fixture(scope="session")
def trap_dir() -> Path:
    return ROOT / "fixtures" / "trap-repo"


@pytest.fixture(scope="session")
def trap_report(trap_dir: Path) -> dict:
    from backend.app import pipeline

    return pipeline.analyze_dir(trap_dir)


@pytest.fixture()
def rule_ids(trap_report: dict) -> set[str]:
    return {f["rule_id"] for f in trap_report["facts"]}