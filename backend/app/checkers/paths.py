"""硬编码路径检测（paths 维度）。

降噪的三层处理是重点：
1. 路径语义分级（src/ 与 docs/ 差一个严重度）
2. 上下文排除（注释、说明性路径、URL）
3. 目录权重（测试/示例/文档降级）
"""

from __future__ import annotations

import re
from collections import defaultdict

from .. import rules
from ..context import ScanContext
from ..models import CheckResult
from .base import clip, downgrade, is_comment, make_fact, new_check

PATTERN_TO_CHECK = {
    "windows-drive": "PATH-001",
    "macos-home": "PATH-002",
    "linux-home": "PATH-002",
    "unc": "PATH-003",
    "wsl-mount": "PATH-001",
    "windows-env": "PATH-001",
    "file-url": "PATH-001",
}

LABELS = {
    "windows-drive": "Windows 盘符绝对路径",
    "macos-home": "macOS 用户目录绝对路径",
    "linux-home": "Linux 用户目录绝对路径",
    "unc": "UNC 网络共享路径",
    "wsl-mount": "WSL 挂载路径",
    "windows-env": "Windows 环境变量写法",
    "file-url": "file:// 绝对地址",
}

FIX_HINT = {
    "windows-drive": "改用相对路径 / pathlib / os.path.join，或从配置或环境变量读取根目录。",
    "macos-home": "改用 os.path.expanduser('~') 或 Path.home()，不要写死用户名。",
    "linux-home": "改用 os.path.expanduser('~') 或 Path.home()，不要写死用户名。",
    "unc": "改为可配置的挂载点，或通过环境变量注入共享目录。",
    "wsl-mount": "改为参数化路径，避免只能在 WSL 环境运行。",
    "windows-env": "改用 os.environ / process.env 读取，兼容各平台。",
    "file-url": "改为相对路径或运行时拼装，避免换机器即失效。",
}

MAX_FACTS_PER_CHECK = 8
MAX_FACTS_PER_FILE = 2


def run(ctx: ScanContext) -> list[CheckResult]:
    compiled = [(name, re.compile(pattern), sev) for name, pattern, sev in rules.PATH_PATTERNS]
    hits: dict[str, list[dict]] = defaultdict(list)
    config_hits: list[dict] = []

    for entry in ctx.iter_text(categories={"code", "config", "script", "ci", "doc"}):
        if entry.size > 400_000:
            continue
        text = ctx.text(entry.path)
        if not text:
            continue
        per_file: dict[str, int] = defaultdict(int)
        for line_no, line in enumerate(text.splitlines(), 1):
            low = line.lower()
            if any(white in low for white in rules.PATH_DOC_WHITELIST):
                continue
            has_url = "http://" in low or "https://" in low
            for name, regex, base_sev in compiled:
                if has_url and name in {"unc", "windows-drive", "file-url"}:
                    continue
                m = regex.search(line)
                if not m:
                    continue
                if per_file[name] >= MAX_FACTS_PER_FILE:
                    continue
                per_file[name] += 1
                sev = base_sev
                if is_comment(line, entry.lang):
                    sev = downgrade(sev)
                if entry.category == "doc":
                    sev = "INFO"  # 文档里提到某个路径只是说明，不是硬编码
                record = {
                    "file": entry.path,
                    "line": line_no,
                    "snippet": clip(m.group(0), 100),
                    "severity": sev,
                    "weight": entry.weight,
                    "kind": name,
                    "category": entry.category,
                }
                hits[PATTERN_TO_CHECK[name]].append(record)
                if entry.category in {"config", "ci"}:
                    config_hits.append(record)

    results: list[CheckResult] = []
    for cid in ("PATH-001", "PATH-002", "PATH-003"):
        c = new_check(cid)
        records = hits.get(cid, [])
        if records:
            c.fail(f"{len(records)} 处硬编码路径")
            for rec in records[:MAX_FACTS_PER_CHECK]:
                c.add(
                    make_fact(
                        cid,
                        file=rec["file"],
                        line=rec["line"],
                        snippet=rec["snippet"],
                        severity=rec["severity"],
                        title=LABELS[rec["kind"]],
                        fix=FIX_HINT[rec["kind"]],
                        path_weight=rec["weight"],
                    )
                )
            if len(records) > MAX_FACTS_PER_CHECK:
                c.detail = f"另有 {len(records) - MAX_FACTS_PER_CHECK} 处未列出"
        results.append(c)

    # PATH-004 配置/CI 里的硬编码工作目录
    c = new_check("PATH-004")
    if config_hits:
        c.fail(f"{len(config_hits)} 处出现在配置或 CI 中")
        for rec in config_hits[:MAX_FACTS_PER_CHECK]:
            c.add(
                make_fact(
                    "PATH-004",
                    file=rec["file"],
                    line=rec["line"],
                    snippet=rec["snippet"],
                    severity=rec["severity"],
                    title="配置/CI 中硬编码路径",
                    fix="CI 与配置应使用工作目录变量（$PWD、${{ github.workspace }}）而不是绝对路径。",
                    path_weight=rec["weight"],
                )
            )
    results.append(c)

    return results