"""陷阱仓端到端回归：该报的必须报，不该报的绝不能报。

这个文件就是"防止改规则把工具改坏"的护栏。
"""

from __future__ import annotations

import pytest

# 陷阱仓里故意埋的问题，必须全部命中
EXPECTED = {
    "SEC-002": "app.js 里的云厂商 AK",
    "SEC-003": "app.js / .env 里的 LLM Key",
    "SEC-006": ".env 已入库",
    "SEC-007": ".gitignore 没忽略 .env",
    "SEC-010": "硬编码 Bearer",
    "DEP-003": "未声明依赖 axios",
    "DEP-005": "express 版本写成 *",
    "DOC-003": "README 缺安装说明",
    "DOC-005": "README 缺配置说明",
    "DOC-007": "README 命令与仓库不一致",
    "DOC-008": "缺 .env.example",
    "DOC-009": "缺 LICENSE",
    "PATH-001": "Windows 绝对路径",
    "PATH-002": "/Users/ 与 /home/ 路径",
    "RUN-002": "脚本断链",
    "WIN-002": "Windows 脚本无跨平台等价物",
    "WIN-003": "package.json 里的 Windows 命令",
}

# 陷阱仓里没有的问题，误报就是回归
FORBIDDEN = {"SEC-004", "SEC-005", "WIN-004", "DEP-006"}


@pytest.mark.parametrize("rule_id,why", sorted(EXPECTED.items()))
def test_expected_findings(rule_ids: set[str], rule_id: str, why: str) -> None:
    assert rule_id in rule_ids, f"漏报：{rule_id}（{why}）"


@pytest.mark.parametrize("rule_id", sorted(FORBIDDEN))
def test_no_false_positives(rule_ids: set[str], rule_id: str) -> None:
    assert rule_id not in rule_ids, f"误报：{rule_id}"


def test_gate_blocks_the_report(trap_report: dict) -> None:
    score = trap_report["score"]
    assert score["blocked"] is True
    assert score["verdict"] == "BLOCKED"
    assert any(b["rule_id"] in {"SEC-002", "SEC-003", "SEC-006"} for b in score["blockers"])


def test_placeholders_are_not_reported(trap_report: dict) -> None:
    """tests/ 里的 sk-your-key-here / changeme 属于占位符，不得报成泄露。"""
    joined = " ".join(f["snippet"] for f in trap_report["facts"])
    assert "your-key" not in joined
    assert "changeme" not in joined


def test_docs_examples_are_not_hardcoded_paths(trap_report: dict) -> None:
    """docs/NOTES.md 里的 C:\\Program Files 只是说明文字。"""
    doc_facts = [f for f in trap_report["facts"] if f["file"] == "docs/NOTES.md"]
    assert not [f for f in doc_facts if f["rule_id"].startswith("PATH")]


def test_test_files_are_downgraded(trap_report: dict) -> None:
    test_facts = [f for f in trap_report["facts"] if f["file"].startswith("tests/")]
    assert all(f["severity"] in {"P2", "INFO"} for f in test_facts)


def test_secrets_are_redacted(trap_report: dict) -> None:
    """报告里绝不允许出现完整凭据。"""
    for fact in trap_report["facts"]:
        assert "AKIA7QZ3XK2LMNOP4RST" not in fact["snippet"]
        assert "sk-proj-9f3aB7xQ2LmZ8kR4tY6wN1pC5vH0jD" not in fact["snippet"]


def test_score_is_traceable(trap_report: dict) -> None:
    """每一维度分都能由子项还原，且 na 不进分母。"""
    for dim in trap_report["score"]["dimensions"]:
        applicable = [c for c in dim["checks"] if c["status"] != "na"]
        passed = [c for c in applicable if c["status"] == "pass"]
        if not applicable:
            assert dim["score"] is None
            continue
        expected = sum(c["weight"] for c in passed) / sum(c["weight"] for c in applicable) * 100
        assert abs(dim["score"] - round(expected, 1)) < 0.05


def test_report_has_commit_and_tool_version(trap_report: dict) -> None:
    assert trap_report["repo"]["base_commit"]
    assert trap_report["tool"]["ruleset_version"]
    assert trap_report["stats"]["duration_ms"] >= 0


def test_ai_falls_back_without_key(trap_report: dict) -> None:
    ai = trap_report["ai"]
    assert ai["status"] in {"fallback", "disabled"}
    assert ai["executive_summary"]