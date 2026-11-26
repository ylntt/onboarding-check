"""密钥与敏感信息检测（secrets 维度）。

三层判定：
1. 高置信令牌正则
2. 弱信号 + 香农熵校验（只有“变量名可疑 + 值确实随机”才报）
3. 结构层面（.env 入库、凭据文件、.gitignore 覆盖）——对“能否接入”影响最大

安全约束：命中的值一律脱敏后再回传，绝不把完整凭据写进报告或日志。
"""

from __future__ import annotations

import re

from .. import rules
from ..context import ScanContext
from ..models import CheckResult
from .base import clip, downgrade, make_fact, new_check, redact_secret
from ..parsers import shannon_entropy

TRIGGERS = (
    "sk-", "akia", "asia", "akid", "ltai", "private key", "ghp_", "gho_", "ghu_",
    "ghs_", "github_pat_", "xox", "aiza", "://", "bearer", "eyj",
)
WEAK_TRIGGERS = (
    "secret", "token", "passwd", "password", "pwd", "api_key", "apikey",
    "access_key", "accesskey", "private_key", "auth_key", "credential",
)
SAFE_SUFFIXES = (".example", ".sample", ".template", ".dist", ".md.example")
SAFE_NAMES = {".env.example", ".env.sample", ".env.template", "env.example", ".env.dist"}
LOCKISH = (".lock", "-lock.json", "package-lock.json", "yarn.lock", "pnpm-lock.yaml")

ENV_FILE_NAMES = {".env", ".env.local", ".env.production", ".env.prod", ".env.development", ".env.staging"}
CRED_NAMES = {
    "id_rsa", "id_dsa", "id_ecdsa", "id_ed25519", ".netrc", "_netrc", ".pypirc",
    ".pgpass", ".htpasswd", "keystore", "keystore.p12", "keystore.jks",
    "credentials.json", "secrets.yml", "secrets.yaml", "secrets.json",
}
CRED_SUFFIXES = {".p12", ".pfx", ".jks"}

MAX_FACTS = 10


def _is_safe(path: str) -> bool:
    name = path.rsplit("/", 1)[-1].lower()
    if name in SAFE_NAMES or name.endswith(SAFE_SUFFIXES):
        return True
    if any(name.endswith(s) for s in LOCKISH):
        return True
    if name.endswith((".min.js", ".min.css", ".map")):
        return True
    return False


def run(ctx: ScanContext) -> list[CheckResult]:
    compiled = [
        (rule_id, label, re.compile(pattern), sev, gate, fix)
        for rule_id, label, pattern, sev, gate, fix in rules.SECRET_PATTERNS
    ]
    weak_re = re.compile(rules.WEAK_SECRET_ASSIGN_RE)
    buckets: dict[str, list[dict]] = {f"SEC-{i:03d}": [] for i in range(1, 11)}
    seen_values: set[str] = set()

    for entry in ctx.iter_text():
        if _is_safe(entry.path) or entry.size > 500_000:
            continue
        text = ctx.text(entry.path)
        if not text:
            continue
        for line_no, line in enumerate(text.splitlines(), 1):
            low = line.lower()
            spans: list[tuple[int, int]] = []
            if any(t in low for t in TRIGGERS):
                for rule_id, label, regex, sev, gate, fix in compiled:
                    for m in regex.finditer(line):
                        value = m.group(0)
                        if not value or _placeholderish(value):
                            continue
                        # 先登记 span：同一凭据在多处出现时只报一次，
                        # 但其它检测（高熵弱信号）要跳过同一位置，避免重复报。
                        spans.append(m.span())
                        fingerprint = value[-8:]
                        if fingerprint in seen_values:
                            continue
                        seen_values.add(fingerprint)
                        final_sev = downgrade(sev) if entry.weight < 0.6 else sev
                        buckets[rule_id].append(
                            {
                                "file": entry.path,
                                "line": line_no,
                                "snippet": f"{label}: {redact_secret(value)}",
                                "severity": final_sev,
                                "gate": gate and final_sev == "P0",
                                "label": label,
                                "fix": fix,
                                "weight": entry.weight,
                            }
                        )
            if any(t in low for t in WEAK_TRIGGERS):
                for m in weak_re.finditer(line):
                    value = m.group(1)
                    if not _weak_hit(value):
                        continue
                    if any(s <= m.start(1) < e for s, e in spans):
                        continue
                    final_sev = "INFO" if entry.weight < 0.6 else "P2"
                    buckets["SEC-009"].append(
                        {
                            "file": entry.path,
                            "line": line_no,
                            "snippet": f"高熵字面量: {redact_secret(value)}",
                            "severity": final_sev,
                            "gate": False,
                            "label": "可疑硬编码值",
                            "fix": "确认这是不是真实凭据；若是，立即轮换并改为从环境变量读取。",
                            "weight": entry.weight,
                        }
                    )

    # ---------------------------------------------------------- 结构层面
    for entry in ctx.files:
        name = entry.path.rsplit("/", 1)[-1].lower()
        if name in ENV_FILE_NAMES:
            buckets["SEC-006"].append(
                {
                    "file": entry.path,
                    "line": 1,
                    "snippet": f"{name} 已被提交进仓库",
                    "severity": "P0",
                    "gate": True,
                    "label": ".env 入库",
                    "fix": "删除该文件、加进 .gitignore、轮换其中所有凭据，并用 git filter-repo 清理历史。",
                    "weight": 1.0,
                }
            )
        elif name in CRED_NAMES or entry.suffix in CRED_SUFFIXES:
            content = (ctx.text(entry.path) or "").lower()
            if name in {".npmrc", ".netrc", "_netrc", ".pypirc", ".pgpass"} and not any(
                token in content for token in ("authtoken", "_auth", "password", "machine", "token")
            ):
                continue
            buckets["SEC-008"].append(
                {
                    "file": entry.path,
                    "line": 1,
                    "snippet": f"凭据文件 {name}",
                    "severity": "P0",
                    "gate": True,
                    "label": "凭据文件入库",
                    "fix": "从仓库移除该文件、加入 .gitignore、轮换对应凭据。",
                    "weight": 1.0,
                }
            )

    results: list[CheckResult] = []
    for cid in [f"SEC-{i:03d}" for i in range(1, 11)]:
        c = new_check(cid)
        records = buckets.get(cid, [])
        if records:
            c.fail(f"{len(records)} 处命中")
            for rec in records[:MAX_FACTS]:
                c.add(
                    make_fact(
                        cid,
                        file=rec["file"],
                        line=rec["line"],
                        snippet=rec["snippet"],
                        severity=rec["severity"],
                        gate=rec["gate"],
                        title=rec["label"],
                        fix=rec["fix"],
                        path_weight=rec["weight"],
                    )
                )
            if len(records) > MAX_FACTS:
                c.detail = f"另有 {len(records) - MAX_FACTS} 处未列出"
        results.append(c)

    # SEC-007 .gitignore 覆盖度（单独判定，不依赖是否已有其他命中）
    c = new_check("SEC-007")
    gi = ctx.gitignore
    if not gi:
        c.fail("没有 .gitignore")
        c.add(
            make_fact(
                "SEC-007",
                file=".gitignore",
                title="缺少 .gitignore",
                fix="添加 .gitignore 并覆盖 .env、*.pem、*.key、id_rsa、.aws/ 等敏感文件。",
            )
        )
    elif not _covered(gi, ".env"):
        # .env 是唯一"必须覆盖"的项：漏了它等于随时可能把凭据推上去
        c.fail(".gitignore 没有忽略 .env")
        c.add(
            make_fact(
                "SEC-007",
                file=".gitignore",
                line=1,
                snippet=".env",
                title=".gitignore 未忽略 .env",
                fix="在 .gitignore 中加入 .env / .env.*，这是成本最低的一道防线。",
            )
        )
    else:
        suggested = [p for p in ("*.pem", "*.key", "*.p12", "id_rsa", ".netrc") if not _covered(gi, p)]
        if suggested:
            c.detail = "建议补充：" + "、".join(suggested)
    results[6] = c
    # 顺序稳定：SEC-001..SEC-010
    return sorted(results, key=lambda r: r.id)


def _covered(patterns: list[str], target: str) -> bool:
    target = target.lower()
    stem = target.lstrip("*.")
    for p in patterns:
        p_low = p.lower().strip()
        if p_low in {target, target + "/", "**/" + target}:
            return True
        if p_low.strip("/") == stem:
            return True
        if p_low.endswith(stem) and p_low.startswith(("*", "**", "/")):
            return True
    return False


def _placeholderish(value: str) -> bool:
    low = value.lower()
    if any(word in low for word in rules.SECRET_PLACEHOLDER_WORDS):
        return True
    if len(value) < 12:
        return True
    if re.fullmatch(r"([a-z])\1+", low):
        return True
    if low in {"sk-", "sk-proj-"}:
        return True
    return False


def _weak_hit(value: str) -> bool:
    if len(value) < rules.WEAK_SECRET_MIN_LEN:
        return False
    if _placeholderish(value):
        return False
    if value.startswith(("$", "{", "<", "%")) or " " in value:
        return False
    if re.fullmatch(r"[\d.]+", value):
        return False
    return shannon_entropy(value) >= rules.WEAK_SECRET_ENTROPY_MIN