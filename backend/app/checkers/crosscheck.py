"""交叉校验：把“规则命中”升级为“逻辑矛盾”（本项目差异化的核心）。

三项校验：
1. README 里写的命令 ↔ manifest/Makefile 里真实存在的东西
2. 脚本依赖链 ↔ 文件系统（断链检测）
3. 代码 import ↔ 声明的依赖
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

from .. import rules
from ..context import ScanContext
from ..parsers import script_paths

FENCE_RE = re.compile(r"```([\w+-]*)\n(.*?)```", re.S)


@dataclass
class Mismatch:
    command: str
    line: int
    reason: str
    blocking: bool


def readme_code_lines(ctx: ScanContext) -> list[tuple[int, str]]:
    """README 里的命令行（含代码块内的行与行内 code）。"""
    text = ctx.readme_text
    if not text:
        return []
    lines = text.splitlines()
    out: list[tuple[int, str]] = []
    for idx, line in enumerate(lines, 1):
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        out.append((idx, line))
    return out


def _known_scripts(ctx: ScanContext) -> dict[str, str]:
    return {name: src for name, (_, src) in ctx.scripts.items()}


def readme_command_mismatches(ctx: ScanContext) -> list[Mismatch]:
    """README 中声称的命令，在仓库里是否真的可用。"""
    scripts = _known_scripts(ctx)
    makefile_targets = set()
    mk = ctx.find_name("Makefile", "makefile", "GNUmakefile")
    if mk:
        from ..parsers import parse_makefile

        makefile_targets = set(parse_makefile(ctx.text(mk.path) or "").keys())

    found: list[Mismatch] = []
    seen: set[str] = set()
    for line_no, raw in readme_code_lines(ctx):
        for tool, pattern in rules.COMMAND_PATTERNS:
            for hit in re.finditer(pattern, raw):
                name = hit.group(1)
                if name.startswith("-"):
                    continue
                key = f"{tool}:{name}"
                if key in seen:
                    continue
                seen.add(key)
                if tool == "make":
                    ok = name in makefile_targets or name in scripts
                else:
                    ok = name in scripts
                if not ok:
                    blocking = name in rules.START_SCRIPT_KEYS or name in rules.BUILD_SCRIPT_KEYS
                    found.append(
                        Mismatch(
                            command=f"{tool} {name}",
                            line=line_no,
                            reason=f"README 里写了 `{tool} {name}`，但 {'Makefile' if tool == 'make' else '依赖清单'} 中没有该命令",
                            blocking=blocking,
                        )
                    )
        for pattern in rules.COMMAND_FILE_PATTERNS:
            for hit in re.finditer(pattern, raw):
                rel = hit.group(1).strip()
                if any(ch in rel for ch in "$%{}<>*") or rel.startswith(("http", "-")):
                    continue
                if rel in seen:
                    continue
                seen.add(rel)
                if not ctx.exists(rel):
                    found.append(
                        Mismatch(
                            command=rel,
                            line=line_no,
                            reason=f"README 引用了 `{rel}`，但仓库中不存在该文件",
                            blocking=True,
                        )
                    )
    return found


def broken_script_refs(ctx: ScanContext) -> list[tuple[str, str, str]]:
    """脚本断链：脚本命令里引用的相对文件是否存在。返回 (脚本名, 来源, 缺失路径)。"""
    broken: list[tuple[str, str, str]] = []
    for name, (cmd, source) in ctx.scripts.items():
        for rel in script_paths(cmd):
            if any(ch in rel for ch in "$%{}<>*"):
                continue
            if ctx.exists(rel):
                continue
            # 脚本里常见 `node ./x` 之外的相对引用，只报带目录或明确扩展名的
            if "/" not in rel and not rel.startswith("./"):
                continue
            broken.append((name, source, rel))
    return broken


BUILD_TOOLS = {
    "setuptools", "pkg_resources", "distutils", "pip", "wheel", "pipenv",
    "poetry", "uv", "tox", "nox", "pytest", "black", "ruff", "mypy", "flake8",
}


LANG_TO_ECOSYSTEM = {
    "python": "python",
    "javascript": "node",
    "typescript": "node",
    "jsx": "node",
    "tsx": "node",
    "go": "go",
    "rust": "rust",
    "php": "php",
    "ruby": "ruby",
    "java": "java",
}


def undeclared_imports(ctx: ScanContext) -> list[dict]:
    """代码里 import 了、但依赖清单里没有的第三方包。

    每条带 optional 标记：写在 try/except ImportError 里的是"可选依赖"，
    只影响部分功能，不该按 P0 阻塞接入。

    只比对"有对应清单的生态"：仓库只有 package.json 时，不去评判 python 的 import。
    """
    declared = ctx.declared_deps
    if not declared:
        return []
    local = local_module_names(ctx)
    by_norm = ctx.normalized_imports()
    self_names = {ctx.snapshot.name.lower(), ctx.snapshot.owner.lower()}
    unresolved: list[dict] = []
    contexts = ctx.import_context
    ecosystems = ctx.ecosystems

    for module, details in ctx.import_details.items():
        relevant = [
            (path, line)
            for path, line, lang in details
            if LANG_TO_ECOSYSTEM.get(lang, "") in ecosystems
        ]
        if not relevant:
            continue
        locs = relevant
        top = module.split("/")[0].split(".")[0]
        if not top or top.startswith("_"):
            continue
        if top.lower() in BUILD_TOOLS or top.lower() in self_names:
            continue
        if top in local or module in local:
            continue
        norm = by_norm.get(module, "")
        if not norm or norm in declared:
            continue
        if any(loc[0] in local for loc in locs):
            continue

        optional, typing_only = False, True
        for path, line in locs:
            opt_lines, tc_lines = contexts.get(path, (set(), set()))
            if line in opt_lines:
                optional = True
            if line not in tc_lines:
                typing_only = False
        if typing_only:
            continue
        unresolved.append({"module": module, "locs": locs, "optional": optional})
    return unresolved


def local_module_names(ctx: ScanContext) -> set[str]:
    """仓库自己的模块名，避免把自引用当成未声明依赖。"""
    names: set[str] = set()
    for f in ctx.files:
        parts = f.path.split("/")
        if parts[0] in {"src", "lib", "packages", "app"} and len(parts) > 2:
            names.add(parts[1])
        if len(parts) >= 2:
            names.add(parts[0])
    for f in ctx.files:
        if f.lang == "python" and f.path.count("/") == 0:
            names.add(f.path[:-3] if f.path.endswith(".py") else f.path)
    return names


def unused_deps(ctx: ScanContext) -> list[tuple[str, str]]:
    """声明了但没有被任何代码引用（噪声提示，不阻塞接入）。"""
    used = set()
    for module in ctx.imported_modules:
        used.add(re.split(r"[/.]", module)[0].lower().replace("-", ""))
    out: list[tuple[str, str]] = []
    for name, ver, path in ctx.declared_deps.values():
        key = name.lower().replace("-", "").replace("_", "")
        if key in used:
            continue
        if name.lower() in {"python", "pip", "setuptools", "wheel"}:
            continue
        out.append((name, path))
    return out


def env_key_gaps(ctx: ScanContext) -> tuple[set[str], set[str]]:
    """(代码用到但示例没列的键, 示例列了但代码没用的键)。"""
    used = ctx.env_keys_used
    sample = ctx.env_example_keys
    if not used:
        return set(), set()
    return used - sample, sample - used