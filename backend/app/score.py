"""评分模型：Gate 一票否决 + 子项通过率加权 + 四档结论。

为什么不是"拍脑袋扣分"：
每个维度的分 = 通过子项的权重之和 / 适用子项的权重之和（na 不进分母），
所以任何一分都能追溯到具体哪几条检查没过、证据是哪个文件的哪一行。
"""

from __future__ import annotations

from typing import Any, Optional

from . import config, rules
from .context import ScanContext
from .models import CheckResult, Fact

SEVERITY_WEIGHT = {"P0": 5.0, "P1": 2.0, "P2": 1.0, "INFO": 0.2}


def _verdict_for(total: float) -> tuple[str, str, str]:
    for threshold, code, label, color in config.VERDICT_BANDS:
        if total >= threshold:
            return code, label, color
    return config.VERDICT_BANDS[-1][1], config.VERDICT_BANDS[-1][2], config.VERDICT_BANDS[-1][3]


def evaluate(ctx: ScanContext, checks: list[CheckResult]) -> dict[str, Any]:
    facts: list[Fact] = [f for c in checks for f in c.facts]
    blockers = [f.to_dict() for f in facts if f.gate]

    dimensions: list[dict[str, Any]] = []
    weighted_sum = 0.0
    weight_used = 0.0

    for key, label, weight in config.DIMENSIONS:
        dim_checks = [c for c in checks if _dimension_of(c.id) == key]
        applicable = [c for c in dim_checks if c.status != "na"]
        passed = [c for c in applicable if c.status == "pass"]
        total_w = sum(c.weight for c in applicable)
        passed_w = sum(c.weight for c in passed)
        score: Optional[float] = (passed_w / total_w) if total_w > 0 else None
        if score is not None:
            weighted_sum += score * weight
            weight_used += weight
        dimensions.append(
            {
                "key": key,
                "label": label,
                "weight": weight,
                "score": None if score is None else round(score * 100, 1),
                "ratio": score,
                "passed": len(passed),
                "applicable": len(applicable),
                "total": len(dim_checks),
                "confidence": round(len(applicable) / len(dim_checks), 2) if dim_checks else 0.0,
                "checks": [c.to_dict() for c in dim_checks],
            }
        )

    total = round(weighted_sum / weight_used * 100, 1) if weight_used else 0.0
    code, label, color = _verdict_for(total)
    blocked = bool(blockers)
    if blocked:
        code, label, color = config.BLOCKED_VERDICT

    # 样本不足：文件太少时不允许给"可直接接入"
    file_count = len([f for f in ctx.files if f.category in {"code", "script", "config"}])
    insufficient = file_count < 5
    if insufficient and code == "READY":
        code, label, _ = config.VERDICT_BANDS[1]
        label = label + "（样本不足，证据偏少）"

    summary = {"P0": 0, "P1": 0, "P2": 0, "INFO": 0}
    for f in facts:
        summary[f.severity] = summary.get(f.severity, 0) + 1

    return {
        "total": total,
        "verdict": code,
        "verdict_label": label,
        "verdict_color": color,
        "blocked": blocked,
        "blockers": blockers,
        "dimensions": dimensions,
        "summary": summary,
        "insufficient": insufficient,
        "file_count": file_count,
        "facts": facts,
    }


def _dimension_of(check_id: str) -> str:
    prefix = check_id.split("-")[0]
    return {
        "DOC": "docs",
        "DEP": "deps",
        "RUN": "run",
        "WIN": "windows",
        "PATH": "paths",
        "SEC": "secrets",
    }.get(prefix, "other")


def sort_facts(facts: list[Fact]) -> list[dict]:
    """风险清单排序：严重度优先，其次运行时代码（权重高）优先。"""
    ordered = sorted(
        facts,
        key=lambda f: (
            config.SEVERITY_ORDER.get(f.severity, 9),
            0 if f.gate else 1,
            -f.id.count("/"),
            f.rule_id,
            f.file,
            f.line or 0,
        ),
    )
    return [f.to_dict() for f in ordered]


def file_heatmap(facts: list[Fact], top: int = 12) -> list[dict[str, Any]]:
    scores: dict[str, float] = {}
    for f in facts:
        if not f.file:
            continue
        scores[f.file] = scores.get(f.file, 0.0) + SEVERITY_WEIGHT.get(f.severity, 0)
    ranked = sorted(scores.items(), key=lambda kv: -kv[1])[:top]
    return [{"path": path, "score": round(value, 1)} for path, value in ranked]