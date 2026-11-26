"""AI 层：只送"结构化画像"，不送源码；输出强校验，错了就拦下来。

设计立场：**AI 不参与硬判定**，只做「第二意见 + 行动计划」。
规则算分、AI 给解释，两者分歧时并排展示并以规则为准——这比让 AI 打个分更可信。
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from typing import Any, Optional

import httpx

from . import config
from .context import ScanContext
from .models import Fact, Snapshot

SYSTEM_PROMPT = (
    "你是一名资深研发效能顾问，负责评估一个开源仓库能否被外部团队快速接入。"
    "你只能依据用户提供的 JSON 事实作答，不得引入事实之外的信息。"
    "只输出 JSON，不要输出 markdown 代码块或任何解释文字。"
)

USER_TEMPLATE = """下面是某个 Git 仓库的体检事实（结构化画像）。请据此给出接入评估。

要求：
1. top_risks_ranked 里的每一项，evidence_id 必须来自 evidence_index 的键，禁止编造。
2. onboarding_estimate 给出人天区间，并说明主要依据。
3. fix_plan 按天排，第一天必须处理 P0。
4. 不要复述分数，直接给结论与行动。
5. 严格按 schema 输出 JSON：
{{
  "executive_summary": "不超过 120 字的中文总结",
  "onboarding_estimate": {{"days_min": 1, "days_max": 3, "reason": "依据"}},
  "top_risks_ranked": [{{"evidence_id": "SEC-003@src/x.py:12", "why_it_matters": "为什么这条最要紧"}}],
  "fix_plan": [{{"day": 1, "tasks": ["具体动作"]}}],
  "confidence": "high|medium|low",
  "caveats": ["你判断的局限"]
}}

事实：
{profile}
"""

VALID_CONFIDENCE = {"high", "medium", "low"}


# ------------------------------------------------------------------ 画像
def build_profile(ctx: ScanContext, facts: list[Fact], score_info: dict) -> dict[str, Any]:
    facts_by_rule: dict[str, list[Fact]] = {}
    for f in facts:
        facts_by_rule.setdefault(f.rule_id, []).append(f)

    evidence_index: dict[str, str] = {}
    summary = []
    for rule_id, items in sorted(facts_by_rule.items()):
        samples = []
        for f in items[:2]:
            evidence_index[f.id] = f"{f.title}（{f.file or '仓库结构'}{':' + str(f.line) if f.line else ''}）"
            samples.append(f.id)
        summary.append(
            {
                "rule_id": rule_id,
                "severity": items[0].severity,
                "count": len(items),
                "title": items[0].title,
                "samples": samples,
            }
        )

    readme_excerpt = re.sub(r"\n{3,}", "\n\n", ctx.readme_text)[:2000]

    return {
        "repo": {
            "name": f"{ctx.snapshot.owner}/{ctx.snapshot.name}",
            "description": ctx.snapshot.description[:200],
            "stars": ctx.snapshot.stars,
            "size_kb": ctx.snapshot.size_kb,
            "languages": dict(list(ctx.language_summary.items())[:6]),
            "file_count": len(ctx.files),
            "has_readme": ctx.readme is not None,
            "readme_excerpt": readme_excerpt,
        },
        "manifests": [
            {
                "kind": m.kind,
                "path": m.path,
                "deps_count": len(m.deps),
                "scripts": list(m.scripts)[:12],
                "runtime": m.runtime,
            }
            for m in ctx.manifests[:6]
        ],
        "signals": {
            "windows_scripts": len(ctx.windows_scripts),
            "has_cross_platform_entry": bool(ctx.compose_files or ctx.scripts),
            "env_keys_used": len(ctx.env_keys_used),
            "has_env_example": ctx.env_example is not None,
            "has_compose": bool(ctx.compose_files),
            "has_makefile": bool(ctx.find_name("Makefile", "makefile")),
        },
        "score": {
            "total": score_info["total"],
            "verdict": score_info["verdict"],
            "blocked": score_info["blocked"],
            "dimensions": [
                {"key": d["key"], "score": d["score"]} for d in score_info["dimensions"]
            ],
        },
        "facts_summary": summary,
        "evidence_index": evidence_index,
    }


# ------------------------------------------------------------------ 调用
def call_llm(messages: list[dict[str, str]]) -> tuple[str, dict]:
    url = f"{config.LLM_BASE_URL}/chat/completions"
    payload = {
        "model": config.LLM_MODEL,
        "messages": messages,
        "temperature": 0.2,
        "max_tokens": 2400,
        "response_format": {"type": "json_object"},
        "stream": False,
    }
    started = time.time()
    with httpx.Client(timeout=config.LLM_TIMEOUT) as client:
        resp = client.post(
            url,
            json=payload,
            headers={
                "Authorization": f"Bearer {config.LLM_API_KEY}",
                "Content-Type": "application/json",
            },
        )
        resp.raise_for_status()
        data = resp.json()
    text = (data.get("choices") or [{}])[0].get("message", {}).get("content", "")
    usage = data.get("usage") or {}
    return text, {"latency_ms": int((time.time() - started) * 1000), "usage": usage}


def _strip_fences(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[\w]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    first, last = text.find("{"), text.rfind("}")
    if first > 0 or (last != len(text) - 1 and last > first):
        text = text[first : last + 1]
    return text


def _loads_lenient(text: str) -> tuple[dict, str]:
    """先严格解析，失败则截到最后一个闭合花括号再试一次。

    模型偶尔会把 JSON 写成 markdown、或在 max_tokens 边缘被截断，
    这里先自救一次，实在不行才降级 —— 降级要留在真正失败的时候。
    """
    body = _strip_fences(text)
    try:
        return json.loads(body), ""
    except ValueError as exc:
        error = str(exc)
    cut = body.rfind("}")
    if cut > 0:
        try:
            return json.loads(body[: cut + 1]), ""
        except ValueError as exc:
            error = str(exc)
    return {}, f"JSON 解析失败：{error}"


def validate_output(raw: str, valid_ids: set[str], score_info: dict) -> dict[str, Any]:
    """解析 + 逐字段校验 + 证据回溯。校验不过的条目会被拦下并计数。"""
    data: dict[str, Any] = {}
    data, error = _loads_lenient(raw)

    blocked: list[dict[str, str]] = []
    if not isinstance(data, dict):
        data = {}
        error = error or "输出不是 JSON 对象"

    risks = []
    for item in data.get("top_risks_ranked") or []:
        if not isinstance(item, dict):
            continue
        eid = str(item.get("evidence_id", ""))
        if eid not in valid_ids:
            blocked.append({"evidence_id": eid, "reason": "证据不存在于本次扫描结果，已拦截"})
            continue
        risks.append({"evidence_id": eid, "why_it_matters": str(item.get("why_it_matters", ""))[:300]})

    estimate = data.get("onboarding_estimate") or {}
    try:
        days_min = float(estimate.get("days_min", 0.5))
        days_max = float(estimate.get("days_max", 3))
    except (TypeError, ValueError):
        days_min, days_max = 0.5, 3.0
    days_min = max(0.1, min(days_min, 60))
    days_max = max(days_min, min(days_max, 90))

    plan = []
    for item in data.get("fix_plan") or []:
        if not isinstance(item, dict):
            continue
        try:
            day = int(item.get("day", 1))
        except (TypeError, ValueError):
            day = 1
        tasks = [str(t)[:160] for t in (item.get("tasks") or [])][:6]
        if tasks:
            plan.append({"day": max(1, min(day, 30)), "tasks": tasks})

    confidence = str(data.get("confidence", "medium")).lower()
    if confidence not in VALID_CONFIDENCE:
        confidence = "medium"

    caveats = [str(c)[:200] for c in (data.get("caveats") or [])][:5]
    summary = str(data.get("executive_summary", "")).strip()[:300]

    # ---- 与规则结论的一致性检查（分歧要展示出来，而不是悄悄抹平）
    disagreements: list[str] = []
    if score_info["blocked"] and confidence == "high":
        disagreements.append("规则判定为「凭据泄露，禁止接入」，但 AI 给出了 high 置信度，请以规则结论为准。")
    if score_info["summary"].get("P0", 0) > 0 and days_min < 0.5:
        disagreements.append("存在 P0 阻塞项，但 AI 估计的工时不足半天，明显低估。")
    if not risks and score_info["summary"].get("P0", 0) > 0:
        disagreements.append("存在 P0 问题，但 AI 未给出任何风险排序，建议参考规则清单。")

    ok = bool(summary) and not error
    return {
        "status": "ok" if ok else "invalid",
        "error": error,
        "executive_summary": summary,
        "onboarding_estimate": {
            "days_min": round(days_min, 1),
            "days_max": round(days_max, 1),
            "reason": str(estimate.get("reason", ""))[:300],
        },
        "top_risks_ranked": risks,
        "fix_plan": plan,
        "confidence": confidence,
        "caveats": caveats,
        "blocked_claims": blocked,
        "disagreements": disagreements,
    }


# ------------------------------------------------------------------ 降级
def fallback(reason: str, facts: list[Fact], score_info: dict) -> dict[str, Any]:
    counts = score_info["summary"]
    p0 = [f for f in facts if f.severity == "P0"]
    p1 = [f for f in facts if f.severity == "P1"]
    days_min = max(0.5, len(p0) * 0.5)
    days_max = max(days_min + 0.5, len(p0) * 1.5 + len(p1) * 0.25)

    plan = []
    if p0:
        plan.append({"day": 1, "tasks": [f"处理阻塞项：{f.title}（{f.file or f.rule_id}）" for f in p0[:5]]})
    if p1:
        plan.append({"day": 2, "tasks": [f"补齐：{f.title}（{f.file or f.rule_id}）" for f in p1[:5]]})
    if not plan:
        plan.append({"day": 1, "tasks": ["按风险清单逐条确认，无阻塞项可直接进入联调。"]})

    summary = (
        f"共检出 {int(counts.get('P0', 0))} 个阻塞项、{int(counts.get('P1', 0))} 个重要问题。"
        + ("存在凭据风险，需先轮换再谈接入。" if score_info["blocked"] else "按 P0→P1 顺序修复即可。")
    )
    return {
        "status": "fallback",
        "reason": reason,
        "executive_summary": summary,
        "onboarding_estimate": {
            "days_min": round(days_min, 1),
            "days_max": round(days_max, 1),
            "reason": "由规则命中的严重度粗略估算（AI 未参与）",
        },
        "top_risks_ranked": [
            {"evidence_id": f.id, "why_it_matters": f.impact or f.title} for f in p0[:3]
        ],
        "fix_plan": plan,
        "confidence": "low",
        "caveats": ["本次未使用大模型，结论由规则模板生成。"],
        "blocked_claims": [],
        "disagreements": [],
    }


# ------------------------------------------------------------------ 入口
def analyze(ctx: ScanContext, facts: list[Fact], score_info: dict, snapshot: Snapshot) -> dict[str, Any]:
    if not config.LLM_ENABLED:
        return fallback("未配置 LLM_API_KEY", facts, score_info)

    profile = build_profile(ctx, facts, score_info)
    cache_key = hashlib.sha256(
        json.dumps(
            {
                "profile": profile,
                "model": config.LLM_MODEL,
                "prompt": config.PROMPT_VERSION,
            },
            ensure_ascii=False,
            sort_keys=True,
        ).encode()
    ).hexdigest()

    from . import store

    cached = store.ai_cache_get(cache_key)
    if cached:
        cached = dict(cached)
        cached["cached"] = True
        return cached

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": USER_TEMPLATE.format(
                profile=json.dumps(profile, ensure_ascii=False, indent=None)[:12000]
            ),
        },
    ]
    valid_ids = set(profile["evidence_index"].keys())
    attempts: list[dict[str, Any]] = []
    parsed: dict[str, Any] = {}
    meta: dict[str, Any] = {}

    for attempt in range(2):
        messages_to_send = list(messages)
        if attempt > 0:
            messages_to_send.append(
                {
                    "role": "user",
                    "content": "上一次输出被截断或不是合法 JSON。请重新输出：严格遵守 schema，"
                    "总长度控制在 700 字以内，不要输出 markdown。",
                }
            )
        try:
            raw, meta = call_llm(messages_to_send)
        except Exception as exc:  # 网络/额度/超时统一降级，绝不影响主报告
            result = fallback(f"大模型调用失败：{type(exc).__name__}", facts, score_info)
            result["model"] = config.LLM_MODEL
            return result

        parsed = validate_output(raw, valid_ids, score_info)
        attempts.append({"status": parsed["status"], "error": parsed.get("error", "")})
        if parsed["status"] == "ok":
            break

    parsed["model"] = config.LLM_MODEL
    parsed["latency_ms"] = meta.get("latency_ms")
    parsed["usage"] = meta.get("usage") or {}
    parsed["profile_chars"] = len(json.dumps(profile, ensure_ascii=False))
    parsed["attempts"] = attempts

    if parsed["status"] != "ok":
        # 校验失败也降级，但把原始输出留一点痕迹便于复盘（不缓存失败结果）
        degraded = fallback(f"AI 输出未通过校验（{parsed.get('error') or '结构不完整'}）", facts, score_info)
        degraded["invalid_output_preview"] = raw[:300]
        degraded["model"] = config.LLM_MODEL
        degraded["attempts"] = attempts
        return degraded

    store.ai_cache_put(cache_key, parsed)
    return parsed