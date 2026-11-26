"""文档完整度检测（docs 维度）。"""

from __future__ import annotations

import re

from .. import rules
from ..context import ScanContext
from ..models import CheckResult
from . import crosscheck
from .base import clip, make_fact, new_check

HEADING_RE = re.compile(r"^\s{0,3}#{1,6}\s*(.+?)\s*#*\s*$")
LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)\)")


def _section_hit(text: str, keywords) -> tuple[bool, bool]:
    """返回 (标题命中, 结构化提及)。

    标题命中比正文命中可信。正文命中只认"像标签"的行（短行、带冒号），
    否则一句"本项目已修复硬编码路径问题"就会被当成存在该章节——这是误判的主要来源。
    """
    heading_hit = False
    label_hit = False
    for line in text.splitlines():
        m = HEADING_RE.match(line)
        if m:
            low = m.group(1).lower()
            if any(k in low for k in keywords):
                heading_hit = True
                continue
        stripped = line.strip().lstrip("-*+> ").strip()
        if not stripped or len(stripped) > 40:
            continue
        if ":" not in stripped and "：" not in stripped:
            continue
        label = re.split(r"[:：]", stripped, maxsplit=1)[0].lower()
        if any(k in label for k in keywords):
            label_hit = True
    return heading_hit, label_hit


def run(ctx: ScanContext) -> list[CheckResult]:
    results: list[CheckResult] = []
    readme = ctx.readme
    text = ctx.readme_text or ""
    has_readme = readme is not None

    # DOC-001 README 存在
    c = new_check("DOC-001")
    if not has_readme:
        c.fail("仓库根目录没有 README")
        c.add(
            make_fact(
                "DOC-001",
                file="",
                title="缺少 README",
                fix="补一份 README：项目定位、安装、启动、配置、常见问题。接入方第一眼看的就是它。",
            )
        )
    results.append(c)

    # DOC-002 内容量
    c = new_check("DOC-002")
    if not has_readme:
        c.na("无 README")
    else:
        body = re.sub(r"[`#>*\-|\s]", "", text)
        if len(body) < 300:
            c.fail(f"README 有效正文仅 {len(body)} 字")
            c.add(
                make_fact(
                    "DOC-002",
                    file=readme.path,
                    title="README 内容过短",
                    line=1,
                    snippet=clip(text),
                    fix="补充环境要求、安装步骤、启动命令与配置说明；少于 300 字的 README 通常接不动。",
                )
            )
    results.append(c)

    # DOC-003/004/005/006 章节
    section_specs = [
        ("DOC-003", "install", "安装方式", "补充安装步骤：依赖安装命令 + 环境要求"),
        ("DOC-004", "run", "启动/运行方式", "补充启动命令，并给出预期输出或访问地址"),
        ("DOC-005", "config", "配置项与环境变量", "补充配置项清单，并说明哪些必填、默认值是什么"),
        ("DOC-006", "requirement", "依赖或运行环境版本", "写明运行时版本要求（如 Python 3.11+ / Node 20+）"),
    ]
    for cid, key, label, fix in section_specs:
        c = new_check(cid)
        if not has_readme:
            c.na("无 README")
        else:
            heading_hit, body_hit = _section_hit(text, rules.README_SECTIONS[key])
            if not heading_hit and not body_hit:
                c.fail(f"未找到「{label}」相关内容")
                c.add(
                    make_fact(
                        cid,
                        file=readme.path,
                        line=1,
                        snippet=f"缺章节：{label}",
                        title=f"缺少「{label}」说明",
                        fix=fix,
                    )
                )
            elif not heading_hit:
                c.detail = f"仅在正文提及「{label}」，建议单独成节"
        results.append(c)

    # DOC-007 文档命令 ↔ 仓库实际（交叉校验）
    c = new_check("DOC-007")
    mismatches = crosscheck.readme_command_mismatches(ctx) if has_readme else []
    if mismatches:
        blocking = [m for m in mismatches if m.blocking]
        c.fail(f"{len(mismatches)} 条命令/路径在仓库中不成立")
        for m in mismatches[:8]:
            c.add(
                make_fact(
                    "DOC-007",
                    file=readme.path,
                    line=m.line,
                    snippet=m.command,
                    severity="P0" if m.blocking else "P1",
                    title="文档里的命令跑不起来",
                    fix=f"{m.reason}；请把文档与实际脚本对齐。",
                )
            )
        if blocking:
            c.detail = f"其中 {len(blocking)} 条是启动/构建命令"
    elif not has_readme:
        c.na("无 README")
    results.append(c)

    # DOC-008 环境变量示例文件
    c = new_check("DOC-008")
    used = ctx.env_keys_used
    if not used:
        c.na("代码未读取环境变量")
    elif not ctx.env_example:
        c.fail(f"代码读取了 {len(used)} 个环境变量，但没有 .env.example")
        c.add(
            make_fact(
                "DOC-008",
                file=readme.path if readme else "",
                title="缺少环境变量示例文件",
                fix="提供 .env.example：列出全部键名与示例值（不要放真实值），接入方据此判断要配什么。",
            )
        )
    else:
        missing, _extra = crosscheck.env_key_gaps(ctx)
        if missing:
            c.fail(f".env.example 缺少 {len(missing)} 个代码实际用到的键")
            for key in sorted(missing)[:8]:
                c.add(
                    make_fact(
                        "DOC-008",
                        file=ctx.env_example.path,
                        line=1,
                        snippet=key,
                        title="环境变量示例不完整",
                        fix=f"在 .env.example 中补充 {key}，否则接入方启动时必然报 KeyError。",
                    )
                )
    results.append(c)

    # DOC-009 LICENSE
    c = new_check("DOC-009")
    license_file = ctx.find_name("LICENSE", "LICENSE.md", "LICENSE.txt", "COPYING", "NOTICE")
    if not license_file:
        c.fail("没有 LICENSE 文件")
        c.add(
            make_fact(
                "DOC-009",
                file="",
                title="缺少 LICENSE",
                fix="明确开源协议（MIT/Apache-2.0 等），否则企业内接入需要走法务确认。",
            )
        )
    results.append(c)

    # DOC-010 README 中的相对链接
    c = new_check("DOC-010")
    if not has_readme:
        c.na("无 README")
    else:
        broken = []
        for line_no, line in enumerate(text.splitlines(), 1):
            for target in LINK_RE.findall(line):
                t = target.split("#")[0].strip()
                if not t or t.startswith(("http://", "https://", "mailto:", "#", "data:")):
                    continue
                if ctx.exists(t.lstrip("./")):
                    continue
                broken.append((line_no, t))
        if broken:
            c.fail(f"{len(broken)} 个相对链接失效")
            for line_no, target in broken[:6]:
                c.add(
                    make_fact(
                        "DOC-010",
                        file=readme.path,
                        line=line_no,
                        snippet=target,
                        fix=f"链接 {target} 指向的文件不存在，删掉或修正路径。",
                    )
                )
    results.append(c)

    return results