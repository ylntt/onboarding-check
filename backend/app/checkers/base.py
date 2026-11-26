"""检测器公共设施：检查项构造、事实脱敏、严重度降级。"""

from __future__ import annotations

import re

from .. import rules
from ..models import CheckResult, Fact

CATEGORY_BY_PREFIX = {
    "DOC": "docs",
    "DEP": "deps",
    "RUN": "run",
    "WIN": "windows",
    "PATH": "paths",
    "SEC": "secrets",
}

SEVERITY_LADDER = ["P0", "P1", "P2", "INFO"]


def category_of(check_id: str) -> str:
    return CATEGORY_BY_PREFIX.get(check_id.split("-")[0], "other")


def downgrade(severity: str, steps: int = 1) -> str:
    try:
        idx = SEVERITY_LADDER.index(severity)
    except ValueError:
        return severity
    return SEVERITY_LADDER[min(idx + steps, len(SEVERITY_LADDER) - 1)]


def new_check(check_id: str, detail: str = "") -> CheckResult:
    spec = rules.check_spec(check_id)
    return CheckResult(
        id=check_id, title=spec["title"], weight=float(spec["weight"]), detail=detail
    )


def make_fact(
    check_id: str,
    *,
    file: str = "",
    line: int | None = None,
    snippet: str = "",
    fix: str | None = None,
    severity: str | None = None,
    gate: bool = False,
    title: str | None = None,
    confidence: str = "high",
    path_weight: float = 1.0,
) -> Fact:
    spec = rules.check_spec(check_id)
    sev = severity or spec["severity"]
    # 测试/示例/文档目录里的同类问题降一级：它们不影响“能否接入”
    if path_weight < 0.6:
        sev = downgrade(sev)
        confidence = "medium" if confidence == "high" else confidence
    return Fact(
        rule_id=check_id,
        category=category_of(check_id),
        severity=sev,
        title=title or spec["title"],
        file=file,
        line=line,
        snippet=snippet[:160],
        fix=fix or "",
        gate=gate,
        confidence=confidence,
    )


def clip(text: str, limit: int = 150) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def redact_secret(value: str) -> str:
    """永不回传完整凭据：保留首 6 末 4，中间打码。"""
    value = value.strip().strip("'\"")
    if len(value) <= 12:
        return value[:2] + "*" * max(0, len(value) - 2)
    return f"{value[:6]}{'*' * min(24, len(value) - 10)}{value[-4:]}"


def looks_like_placeholder(value: str) -> bool:
    low = value.lower()
    if any(word in low for word in rules.SECRET_PLACEHOLDER_WORDS):
        return True
    if re.fullmatch(r"(.)\1{5,}", value):
        return True
    if re.fullmatch(r"[0-9]+", value) or re.fullmatch(r"[a-z]+", value):
        return True
    return False


URL_HINT_RE = re.compile(r"https?://|ftp://|wss?://|git@")


def is_comment(line: str, lang: str) -> bool:
    stripped = line.strip()
    if stripped.startswith(("#", "//", "/*", "*", "--", ";")):
        return True
    if lang in {"python", "shell", "yaml", "toml", "ini", "dotenv"} and stripped.startswith("#"):
        return True
    return False