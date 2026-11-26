"""依赖清单检测（deps 维度）。"""

from __future__ import annotations

import re

from .. import rules
from ..context import ScanContext
from ..models import CheckResult
from . import crosscheck
from .base import clip, make_fact, new_check

MAX_FACTS = 10


def _unpinned(version: str) -> bool:
    v = (version or "").strip()
    if v in {"", "*", "latest", "x", "any"}:
        return True
    if v.startswith(">=") and "<" not in v:
        return True
    if re.fullmatch(r"[A-Za-z0-9._-]+", v) and not re.search(r"\d", v):
        return True
    return False


def run(ctx: ScanContext) -> list[CheckResult]:
    results: list[CheckResult] = []
    manifests = ctx.manifests
    primary = ctx.primary_manifest or (manifests[0] if manifests else None)
    has_code = any(f.category == "code" for f in ctx.files)
    total_deps = len(ctx.declared_deps)

    # DEP-001 存在依赖清单
    c = new_check("DEP-001")
    if not manifests:
        if has_code:
            c.fail("有代码但没有任何依赖清单")
            c.add(
                make_fact(
                    "DEP-001",
                    file="",
                    title="缺少依赖清单",
                    fix="补 package.json / requirements.txt / pyproject.toml 等清单，接入方才能复现环境。",
                )
            )
        else:
            c.na("仓库没有可识别的代码文件")
    results.append(c)

    # DEP-002 lockfile
    c = new_check("DEP-002")
    if not manifests:
        c.na("无依赖清单")
    elif not ctx.lockfiles:
        c.fail("有依赖清单但没有锁定文件")
        c.add(
            make_fact(
                "DEP-002",
                file=primary.path if primary else "",
                title="缺少锁定文件 lockfile",
                fix="提交 lockfile（package-lock.json / poetry.lock / go.sum 等），否则每次安装都可能拉到不同版本。",
            )
        )
    results.append(c)

    # DEP-003 未声明的第三方包（交叉校验）
    c = new_check("DEP-003")
    undeclared = crosscheck.undeclared_imports(ctx)
    required = [u for u in undeclared if not u["optional"]]
    optional_only = [u for u in undeclared if u["optional"]]
    if not manifests:
        c.na("无依赖清单，无法比对")
    elif required or optional_only:
        c.fail(
            f"{len(required)} 个必需依赖未声明"
            + (f"，另有 {len(optional_only)} 个可选依赖未声明" if optional_only else "")
        )
        for item in (required + optional_only)[:MAX_FACTS]:
            module = item["module"]
            path, line_no = item["locs"][0]
            entry = ctx.by_path.get(path)
            weight = entry.weight if entry else 1.0
            if item["optional"]:
                severity, title = "P2", "未声明的可选依赖"
                fix = f"{module} 写在 try/except 里，属于可选功能；建议在清单里加 extra/dev 分组声明，并在 README 说明缺失时的影响。"
            else:
                severity, title = "P0", "使用了未声明的依赖"
                manifest_path = primary.path if primary else "依赖清单"
                fix = f"把 {module} 加进依赖清单（{manifest_path}），否则按清单装完环境会 ModuleNotFoundError。"
            c.add(
                make_fact(
                    "DEP-003",
                    file=path,
                    line=line_no,
                    snippet=f"import {module}",
                    severity=severity,
                    title=title,
                    fix=fix,
                    path_weight=weight,
                )
            )
        if len(undeclared) > MAX_FACTS:
            c.detail = f"另有 {len(undeclared) - MAX_FACTS} 个未列出"
    results.append(c)

    # DEP-004 运行时版本约束
    c = new_check("DEP-004")
    if not manifests:
        c.na("无依赖清单")
    elif not ctx.runtime_constraints:
        c.fail("没有约束运行时版本")
        c.add(
            make_fact(
                "DEP-004",
                file=primary.path if primary else "",
                title="缺少运行时版本约束",
                fix="写明 Python/Node 版本（engines 字段、.nvmrc、requires-python 或 README），否则装错版本会出玄学问题。",
            )
        )
    results.append(c)

    # DEP-005 版本是否被有效固定
    c = new_check("DEP-005")
    if not manifests:
        c.na("无依赖清单")
    else:
        loose = [
            (name, ver, path)
            for name, ver, path in ctx.declared_deps.values()
            if _unpinned(ver) and name.lower() not in {"python"}
        ]
        if loose:
            c.fail(f"{len(loose)} 个依赖没有固定版本")
            for name, ver, path in loose[:MAX_FACTS]:
                c.add(
                    make_fact(
                        "DEP-005",
                        file=path,
                        line=1,
                        snippet=name if ver.strip() == name else f"{name} {clip(ver, 40)}",
                        title="依赖版本未固定",
                        fix=f"给 {name} 指定具体版本或合理区间（如 ==x.y.z / ^x.y.z），否则构建不可复现。",
                    )
                )
        elif not ctx.lockfiles:
            c.detail = "版本区间较明确，但仍建议提交 lockfile"
    results.append(c)

    # DEP-006 内网/私有源依赖
    c = new_check("DEP-006")
    private_hits: list[tuple[str, str, str]] = []
    for m in manifests:
        text = ctx.text(m.path) or ""
        for pattern, label in rules.PRIVATE_DEP_PATTERNS:
            for hit in re.finditer(pattern, text):
                private_hits.append((m.path, label, hit.group(0)[:80]))
                break
    if private_hits:
        c.fail(f"{len(private_hits)} 处依赖指向非公网源")
        for path, label, sample in private_hits[:6]:
            c.add(
                make_fact(
                    "DEP-006",
                    file=path,
                    line=1,
                    snippet=clip(sample),
                    severity="P0",
                    title="依赖不可公网安装",
                    fix=f"{label}：外部环境无法拉取，接入前需要换成公网源或提供镜像仓库。",
                )
            )
    results.append(c)

    # DEP-007 未使用的依赖（噪声提示）
    c = new_check("DEP-007")
    if not manifests or not ctx.imported_modules:
        c.na("无法比对")
    else:
        unused = crosscheck.unused_deps(ctx)
        if unused:
            c.fail(f"{len(unused)} 个依赖没有被引用")
            for name, path in unused[:MAX_FACTS]:
                c.add(
                    make_fact(
                        "DEP-007",
                        file=path,
                        line=1,
                        snippet=name,
                        title="声明了但未使用的依赖",
                        fix=f"确认 {name} 是否真的需要；如不需要可删除，减少安装体积与漏洞面。",
                    )
                )
    results.append(c)

    # DEP-008 依赖规模
    c = new_check("DEP-008")
    if not manifests:
        c.na("无依赖清单")
    elif total_deps > 120:
        c.fail(f"直接依赖 {total_deps} 个")
        c.add(
            make_fact(
                "DEP-008",
                file=primary.path if primary else "",
                title="依赖数量过多",
                snippet=f"total deps = {total_deps}",
                fix="依赖过多会显著拉长接入与环境一致性成本；可考虑合并/裁剪。",
            )
        )
    results.append(c)

    return results