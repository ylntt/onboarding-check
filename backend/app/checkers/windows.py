"""跨平台性检测（windows 维度）。

分级不看数量，看语义：同样是 .bat，"辅助清理脚本"和"唯一安装入口"
对「能否在 Linux/CI 上接入」的影响差一个数量级。
"""

from __future__ import annotations

import re

from .. import rules
from ..context import ScanContext
from ..models import CheckResult
from .base import clip, make_fact, new_check

PRIMARY_STEMS = {"run", "start", "setup", "install", "build", "dev", "start", "launch", "main", "init"}


def _cross_platform_entry(ctx: ScanContext) -> list[str]:
    """真正的跨平台入口：shell 脚本、Makefile、compose，或命令本身跨平台的 script。"""
    alts: list[str] = []
    for f in ctx.files:
        if f.suffix in {".sh", ".bash", ".zsh"} and f.path.count("/") <= 1:
            alts.append(f.path)
    for name in ("Makefile", "makefile", "GNUmakefile"):
        if ctx.find_name(name):
            alts.append(name)
            break
    if ctx.compose_files:
        alts.append(ctx.compose_files[0].path)
    for name, (cmd, _) in ctx.scripts.items():
        if not name.lower().startswith(("start", "dev", "run")):
            continue
        # 命令本身用了 Windows 专有语法的，不算跨平台替代
        if any(re.search(pattern, cmd) for pattern, _label in rules.WINDOWS_INLINE_PATTERNS):
            continue
        alts.append(name)
    return alts


def _counterpart_exists(ctx: ScanContext, script: str) -> bool:
    stem = script.rsplit("/", 1)[-1].rsplit(".", 1)[0].lower()
    directory = script.rsplit("/", 1)[0] if "/" in script else ""
    for name in ("Makefile", "makefile", "GNUmakefile"):
        if ctx.exists(f"{directory}/{name}" if directory else name):
            return True
    for f in ctx.files:
        if f.suffix in rules.CROSS_PLATFORM_COUNTERPARTS and f.path.rsplit("/", 1)[-1].lower().startswith(stem):
            return True
    # 同名脚本只有在命令本身跨平台时才算等价物
    if stem in {k.lower() for k in ctx.scripts}:
        cmd = next(v[0] for k, v in ctx.scripts.items() if k.lower() == stem)
        if not any(re.search(pattern, cmd) for pattern, _ in rules.WINDOWS_INLINE_PATTERNS):
            return True
    return False


def run(ctx: ScanContext) -> list[CheckResult]:
    results: list[CheckResult] = []
    wins = ctx.windows_scripts
    alternatives = _cross_platform_entry(ctx)

    # WIN-001 启动入口是否 Windows 专属
    c = new_check("WIN-001")
    if not wins:
        c.detail = "未发现 Windows 专用脚本"
    elif alternatives:
        c.detail = "有 Windows 脚本，但同时存在跨平台入口：" + "、".join(alternatives[:3])
    else:
        primary = sorted(
            wins, key=lambda f: (f.path.rsplit("/", 1)[-1].rsplit(".", 1)[0].lower() not in PRIMARY_STEMS, f.path)
        )
        c.fail(f"仓库只有 Windows 脚本入口（{len(wins)} 个），没有跨平台入口")
        for f in primary[:6]:
            c.add(
                make_fact(
                    "WIN-001",
                    file=f.path,
                    line=1,
                    snippet=f.path,
                    severity="P0",
                    title="唯一入口是 Windows 脚本",
                    fix=f"补一个等价入口（{f.name.rsplit('.', 1)[0]}.sh 或 Makefile 目标），否则 Linux/CI 上无法启动。",
                )
            )
    results.append(c)

    # WIN-002 Windows 脚本是否有跨平台等价物
    c = new_check("WIN-002")
    if not wins:
        c.na("无 Windows 脚本")
    else:
        orphans = [f for f in wins if not _counterpart_exists(ctx, f.path)]
        if orphans:
            c.fail(f"{len(orphans)} 个 Windows 脚本没有跨平台等价物")
            for f in orphans[:8]:
                c.add(
                    make_fact(
                        "WIN-002",
                        file=f.path,
                        line=1,
                        snippet=f.name,
                        title="Windows 脚本缺少跨平台等价物",
                        fix=f"为 {f.name} 提供 .sh 版本或 Makefile 等效目标，避免只有 Windows 同事能跑。",
                    )
                )
    results.append(c)

    # WIN-003 包管理脚本内联 Windows 命令
    c = new_check("WIN-003")
    offenders: list[tuple[str, str, str]] = []
    for name, (cmd, source) in ctx.scripts.items():
        for pattern, label in rules.WINDOWS_INLINE_PATTERNS:
            if re.search(pattern, cmd):
                offenders.append((name, source, label))
                break
    if offenders:
        c.fail(f"{len(offenders)} 条脚本使用 Windows 专有命令")
        for name, source, label in offenders[:8]:
            cmd = ctx.scripts[name][0]
            c.add(
                make_fact(
                    "WIN-003",
                    file=source,
                    line=1,
                    snippet=f"{name}: {clip(cmd, 90)}",
                    title="脚本内联 Windows 命令",
                    fix=f"`{label}` 在 Linux/macOS 上不可用；改用跨平台工具（如 rimraf、cross-env、node 脚本）。",
                )
            )
    results.append(c)

    # WIN-004 MSVC 独占工程
    c = new_check("WIN-004")
    msvc = [f for f in ctx.files if f.suffix in rules.MSVC_SUFFIXES]
    if not msvc:
        c.na("无 MSVC 工程文件")
    elif ctx.find_name("CMakeLists.txt"):
        c.detail = "存在 .sln，但也提供 CMake，可跨平台构建"
    else:
        c.fail(f"{len(msvc)} 个 MSVC 工程文件，且没有 CMake 等跨平台构建配置")
        for f in msvc[:5]:
            c.add(
                make_fact(
                    "WIN-004",
                    file=f.path,
                    line=1,
                    snippet=f.path,
                    title="只有 Visual Studio 构建路径",
                    fix="补一个 CMakeLists.txt 或说明构建机要求（需要 MSVC + Windows SDK）。",
                )
            )
    results.append(c)

    # WIN-005 编码/换行隐患
    c = new_check("WIN-005")
    if not wins:
        c.na("无 Windows 脚本")
    else:
        suspicious = []
        for f in wins:
            text = ctx.text(f.path) or ""
            if "\ufffd" in text:
                suspicious.append((f, "含非 UTF-8 字节（多为 GBK 编码）"))
            elif re.search(r"chcp\s+\d+", text):
                suspicious.append((f, "依赖 chcp 切换代码页"))
        if suspicious:
            c.fail(f"{len(suspicious)} 个脚本存在编码隐患")
            for f, why in suspicious[:5]:
                c.add(
                    make_fact(
                        "WIN-005",
                        file=f.path,
                        line=1,
                        snippet=why,
                        title="脚本编码不可移植",
                        fix="统一存为 UTF-8（无 BOM），或显式设置代码页，避免中文在别的机器上变乱码。",
                    )
                )
    results.append(c)

    return results