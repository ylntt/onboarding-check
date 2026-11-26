"""启动脚本完整度检测（run 维度）。"""

from __future__ import annotations

import json
import re

from .. import rules
from ..context import ScanContext
from ..models import CheckResult
from . import crosscheck
from .base import clip, make_fact, new_check

COMPILED_LANGS = {"typescript", "c", "cpp", "java", "kotlin", "rust", "go", "csharp", "scala"}


def _start_scripts(ctx: ScanContext) -> list[str]:
    out = []
    for name in ctx.scripts:
        low = name.lower()
        if low in rules.START_SCRIPT_KEYS or low.startswith(("start", "dev", "serve", "run")):
            out.append(name)
    return out


def _has_section(ctx: ScanContext, key: str) -> bool:
    text = ctx.readme_text.lower()
    return any(k in text for k in rules.README_SECTIONS[key])


def run(ctx: ScanContext) -> list[CheckResult]:
    results: list[CheckResult] = []
    has_code = any(f.category == "code" for f in ctx.files)

    # RUN-001 启动入口
    c = new_check("RUN-001")
    starts = _start_scripts(ctx)
    entries = ctx.entry_candidates_present()
    documented = _has_section(ctx, "run")
    if starts or entries:
        c.detail = "、".join((starts or entries)[:4])
    elif ctx.is_library:
        c.na("库/工具包项目，没有独立启动入口")
    elif documented:
        c.detail = "脚本中没有 start，但 README 给出了运行方式"
    elif not has_code:
        c.na("没有可执行代码")
    else:
        c.fail("找不到任何启动入口")
        c.add(
            make_fact(
                "RUN-001",
                file="",
                title="缺少启动入口",
                fix="提供明确的入口：package.json 的 scripts.start/dev、pyproject 的 [project.scripts]、Makefile 目标或 docker compose。",
            )
        )
    results.append(c)

    # RUN-002 脚本断链（交叉校验）
    c = new_check("RUN-002")
    broken = crosscheck.broken_script_refs(ctx)
    if broken:
        c.fail(f"{len(broken)} 条脚本引用了不存在的文件")
        for name, source, rel in broken[:8]:
            c.add(
                make_fact(
                    "RUN-002",
                    file=source,
                    line=1,
                    snippet=f"{name}: {rel}",
                    severity="P0",
                    title="脚本断链",
                    fix=f"脚本 {name} 调用了 {rel}，但仓库里没有这个文件；修好或删除该脚本。",
                )
            )
    results.append(c)

    # RUN-003 声明的入口文件存在
    c = new_check("RUN-003")
    declared: list[tuple[str, str]] = []
    for m in ctx.manifests:
        raw = m.raw or {}
        if m.kind == "package.json":
            for key in ("main", "module"):
                if isinstance(raw.get(key), str):
                    declared.append((raw[key], m.path))
            bin_block = raw.get("bin")
            if isinstance(bin_block, str):
                declared.append((bin_block, m.path))
            elif isinstance(bin_block, dict):
                for _, v in bin_block.items():
                    if isinstance(v, str):
                        declared.append((v, m.path))
        if m.kind == "pyproject.toml":
            scripts = (raw.get("project") or {}).get("scripts") or {}
            for _, target in scripts.items():
                target = str(target).split(":")[0].replace(".", "/")
                if target:
                    declared.append((target + ".py", m.path))
    missing = [(path, src) for path, src in declared if path and not ctx.exists(path)]
    if not declared:
        c.na("清单未声明入口文件")
    elif missing:
        c.fail(f"{len(missing)} 个声明的入口文件不存在")
        for path, src in missing[:6]:
            c.add(
                make_fact(
                    "RUN-003",
                    file=src,
                    line=1,
                    snippet=path,
                    severity="P0",
                    title="清单声明的入口文件缺失",
                    fix=f"{src} 里声明的入口 {path} 不存在，装完依赖也启动不了。",
                )
            )
    results.append(c)

    # RUN-004 构建命令
    c = new_check("RUN-004")
    needs_build = ctx.is_frontend or bool(COMPILED_LANGS & set(ctx.language_summary))
    builds = [n for n in ctx.scripts if n.lower().split(":")[0] in rules.BUILD_SCRIPT_KEYS]
    if not needs_build:
        c.na("纯解释型项目，无需构建")
    elif not builds:
        c.fail("需要构建但没有任何构建命令")
        c.add(
            make_fact(
                "RUN-004",
                file=ctx.manifests[0].path if ctx.manifests else "",
                title="缺少构建命令",
                fix="提供 build 脚本（scripts.build / make build / docker build），否则无法产出可运行产物。",
            )
        )
    results.append(c)

    # RUN-005 测试命令
    c = new_check("RUN-005")
    tests = [n for n in ctx.scripts if n.lower().split(":")[0] in rules.TEST_SCRIPT_KEYS]
    has_test_dir = any(f.category == "test" for f in ctx.files)
    cfg = any(
        ctx.find_name(n)
        for n in ("pytest.ini", "tox.ini", "jest.config.js", "vitest.config.ts", ".mocharc.yml")
    )
    if tests or cfg:
        c.detail = "、".join(tests[:3])
    elif not has_test_dir:
        c.fail("没有测试命令，也没有测试目录")
        c.add(
            make_fact(
                "RUN-005",
                file="",
                fix="补一个测试入口（npm test / pytest），接入方至少能确认环境装对了。",
            )
        )
    else:
        c.fail("有测试文件但没有统一的测试命令")
        c.add(
            make_fact(
                "RUN-005",
                file="",
                fix="在清单里加 test 脚本（如 pytest -q / vitest run），别让人猜怎么跑测试。",
            )
        )
    results.append(c)

    # RUN-006 外部依赖服务
    c = new_check("RUN-006")
    if not _needs_external(ctx):
        c.na("未发现外部服务依赖")
    elif ctx.compose_services:
        c.detail = "compose 服务：" + "、".join(ctx.compose_services[:5])
    else:
        c.fail("代码依赖外部服务，但没有编排也没有说明")
        c.add(
            make_fact(
                "RUN-006",
                file="",
                title="缺少外部服务编排",
                fix="提供 docker-compose（数据库/缓存等）或明确写清需要预先启动哪些服务。",
            )
        )
    results.append(c)

    # RUN-007 一键启动路径
    c = new_check("RUN-007")
    one_click = bool(ctx.compose_files) or any(
        ctx.find_name(n) for n in ("Makefile", "makefile", "GNUmakefile")
    ) or bool(starts)
    if not one_click and has_code and not ctx.is_library:
        c.fail("没有一键启动路径")
        c.add(
            make_fact(
                "RUN-007",
                file="",
                title="缺少一键启动路径",
                fix="加 Makefile / docker compose / start 脚本之一，把依赖安装到启动的命令收敛成一条。",
            )
        )
    results.append(c)

    return results


SERVICE_DRIVERS = {
    "pymongo", "redis", "psycopg2", "pymysql", "mysqlclient", "sqlalchemy",
    "mongoose", "ioredis", "kafkajs", "amqplib", "elasticsearch", "prisma",
    "typeorm", "sequelize", "mysql2", "pg", "clickhouse_driver", "pika",
}
SERVICE_ENV_HINTS = ("DATABASE_URL", "DB_HOST", "REDIS_URL", "MONGO_URI", "MYSQL_HOST", "MQ_HOST")


def _needs_external(ctx: ScanContext) -> bool:
    """是否需要外部服务才能跑起来。

    只认「驱动依赖」和「连接类环境变量」这类硬信号：
    代码里出现一句 mongodb:// 连接串是凭据问题，不代表它要连数据库。
    """
    imported = {m.split("/")[0].split(".")[0].lower() for m in ctx.imported_modules}
    if imported & SERVICE_DRIVERS:
        return True
    env_keys = {k.upper() for k in ctx.env_keys_used}
    if any(hint in key for key in env_keys for hint in SERVICE_ENV_HINTS):
        return True
    for f in ctx.iter_text(categories={"config"}):
        if f.size > 100_000:
            continue
        text = (ctx.text(f.path) or "").lower()
        if any(h in text for h in rules.EXTERNAL_SERVICE_HINTS) and "://" in text:
            return True
    return False