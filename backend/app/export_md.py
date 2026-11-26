"""导出 Markdown 报告（可直接贴进 Issue / PR）。"""

from __future__ import annotations

from typing import Any

SEV_ICON = {"P0": "🔴", "P1": "🟠", "P2": "🟡", "INFO": "⚪"}
VERDICT_ICON = {
    "READY": "🟢",
    "MINOR_FIX": "🟡",
    "NEEDS_WORK": "🟠",
    "NOT_READY": "🔴",
    "BLOCKED": "⛔",
}


def render(report: dict[str, Any]) -> str:
    repo = report["repo"]
    score = report["score"]
    ai = report.get("ai") or {}
    lines: list[str] = []

    lines.append(f"# 接入体检报告 · {repo['key']}")
    lines.append("")
    lines.append(
        f"{VERDICT_ICON.get(score['verdict'], '')} **{score['verdict_label']}** ｜ "
        f"接入就绪度 **{score['total']} / 100**"
    )
    lines.append("")
    commit = repo.get("base_commit_short") or ""
    lines.append(
        f"> 基于 `{repo['branch']}@{commit}` · 提交于 {repo.get('commit_date') or '未知'} · "
        f"分析时间 {report['created_at']} · 规则集 v{report['tool']['ruleset_version']}"
    )
    if repo.get("truncated"):
        lines.append("> ⚠️ 仓库过大已截断，本报告未覆盖全部文件。")
    lines.append("")

    if score.get("blocked"):
        lines.append("## ⛔ 阻塞项（必须先处理）")
        lines.append("")
        for b in score["blockers"][:10]:
            lines.append(f"- **{b['title']}** — `{b['file']}:{b['line'] or 1}`")
            lines.append(f"  - 片段：`{b['snippet']}`")
            lines.append(f"  - 处理：{b['fix']}")
        lines.append("")
        lines.append("> 检出即按已泄露处理：先轮换凭据，再清理提交历史。")
        lines.append("")

    lines.append("## 维度得分")
    lines.append("")
    lines.append("| 维度 | 得分 | 通过/适用 | 权重 |")
    lines.append("| --- | --- | --- | --- |")
    for dim in score["dimensions"]:
        value = "—" if dim["score"] is None else f"{dim['score']}"
        lines.append(
            f"| {dim['label']} | {value} | {dim['passed']}/{dim['applicable']} | {dim['weight']} |"
        )
    lines.append("")

    counts = score["summary"]
    lines.append(
        f"问题统计：🔴 P0 **{counts.get('P0', 0)}** ｜ 🟠 P1 **{counts.get('P1', 0)}** ｜ "
        f"🟡 P2 **{counts.get('P2', 0)}** ｜ ⚪ INFO **{counts.get('INFO', 0)}**"
    )
    lines.append("")

    for sev in ("P0", "P1", "P2", "INFO"):
        items = [f for f in report["facts"] if f["severity"] == sev]
        if not items:
            continue
        lines.append(f"## {SEV_ICON[sev]} {sev} 风险（{len(items)}）")
        lines.append("")
        for f in items[:25]:
            loc = f"`{f['file']}:{f['line']}`" if f.get("line") else (f"`{f['file']}`" if f.get("file") else "仓库结构")
            lines.append(f"- **{f['title']}**（{f['rule_id']}）— {loc}")
            if f.get("snippet"):
                lines.append(f"  - 证据：`{f['snippet']}`")
            if f.get("fix"):
                lines.append(f"  - 建议：{f['fix']}")
        if len(items) > 25:
            lines.append(f"- ……另有 {len(items) - 25} 条，见 Web 报告。")
        lines.append("")

    if ai.get("executive_summary"):
        lines.append("## 🤖 AI 接入建议")
        lines.append("")
        lines.append(ai["executive_summary"])
        lines.append("")
        est = ai.get("onboarding_estimate") or {}
        if est:
            lines.append(
                f"**预计接入工时**：{est.get('days_min')} – {est.get('days_max')} 人天"
                + (f"（{est.get('reason')}）" if est.get("reason") else "")
            )
            lines.append("")
        for item in ai.get("fix_plan") or []:
            lines.append(f"- **第 {item['day']} 天**：" + "；".join(item["tasks"]))
        if ai.get("fix_plan"):
            lines.append("")
        blocked = ai.get("blocked_claims") or []
        if blocked:
            lines.append(f"> 已拦截 {len(blocked)} 条无证据支撑的 AI 结论。")
            lines.append("")
        if ai.get("disagreements"):
            lines.append("> ⚠️ 与规则结论存在分歧，以规则为准：")
            for d in ai["disagreements"]:
                lines.append(f"> - {d}")
            lines.append("")
        lines.append(f"> AI 状态：`{ai.get('status')}`")
        if ai.get("status") != "ok":
            lines.append(f"> 降级原因：{ai.get('reason') or '未启用'}")
        lines.append("")

    lines.append("---")
    lines.append(
        f"由 git-onboarding-check v{report['tool']['version']} 生成 · "
        f"规则集 v{report['tool']['ruleset_version']} · 耗时 {report['stats']['duration_ms']} ms"
    )
    return "\n".join(lines)