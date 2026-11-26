"""清单/源码解析工具：依赖清单、脚本、import、环境变量。

全部为纯函数，便于单测；不依赖第三方库（tomllib 为 3.11+ 标准库）。
"""

from __future__ import annotations

import ast
import json
import re
import sys
from typing import Iterable, Iterator, Optional

from .models import Manifest

try:  # Python 3.11+
    import tomllib
except ModuleNotFoundError:  # pragma: no cover
    tomllib = None  # type: ignore[assignment]

# ---------------------------------------------------------------- 名称归一
_NORM_RE = re.compile(r"[-_.]+")


def norm_dist(name: str) -> str:
    return _NORM_RE.sub("", name.strip().lower())


# import 名 → PyPI 分发包名（常见别名，缺失时会误报“未声明”，所以这份表必须够用）
PY_IMPORT_ALIASES = {
    "dotenv": "python-dotenv",
    "yaml": "pyyaml",
    "pil": "pillow",
    "cv2": "opencv-python",
    "bs4": "beautifulsoup4",
    "sklearn": "scikit-learn",
    "skimage": "scikit-image",
    "dateutil": "python-dateutil",
    "jwt": "pyjwt",
    "jose": "python-jose",
    "OpenSSL": "pyopenssl",
    "crypto": "pycryptodome",
    "Crypto": "pycryptodome",
    "google": "google-api-python-client",
    "grpc": "grpcio",
    "git": "gitpython",
    "magic": "python-magic",
    "jose_": "python-jose",
    "mysql": "pymysql",
    "MySQLdb": "mysqlclient",
    "psycopg2": "psycopg2-binary",
    "django": "django",
    "rest_framework": "djangorestframework",
    "flask": "flask",
    "fastapi": "fastapi",
    "uvicorn": "uvicorn",
    "pydantic": "pydantic",
    "requests": "requests",
    "aiohttp": "aiohttp",
    "httpx": "httpx",
    "pandas": "pandas",
    "numpy": "numpy",
    "scipy": "scipy",
    "matplotlib": "matplotlib",
    "seaborn": "seaborn",
    "torch": "torch",
    "torchvision": "torchvision",
    "transformers": "transformers",
    "openai": "openai",
    "langchain": "langchain",
    "tiktoken": "tiktoken",
    "sqlalchemy": "sqlalchemy",
    "alembic": "alembic",
    "celery": "celery",
    "redis": "redis",
    "pymongo": "pymongo",
    "boto3": "boto3",
    "botocore": "botocore",
    "click": "click",
    "typer": "typer",
    "rich": "rich",
    "loguru": "loguru",
    "toml": "toml",
    "tomli": "tomli",
    "tomlkit": "tomlkit",
    "pytest": "pytest",
    "sqlmodel": "sqlmodel",
    "tqdm": "tqdm",
    "arrow": "arrow",
    "pendulum": "pendulum",
    "pytz": "pytz",
    "zoneinfo": "tzdata",
    "docx": "python-docx",
    "pptx": "python-pptx",
    "openpyxl": "openpyxl",
    "xlsxwriter": "xlsxwriter",
    "lxml": "lxml",
    "bson": "pymongo",
    "fire": "fire",
    "gradio": "gradio",
    "streamlit": "streamlit",
    "sentencepiece": "sentencepiece",
    "safetensors": "safetensors",
    "einops": "einops",
    "accelerate": "accelerate",
    "datasets": "datasets",
    "huggingface_hub": "huggingface-hub",
}

# ---------------------------------------------------------------- 依赖清单
REQ_LINE_RE = re.compile(
    r"^\s*(?:-e\s+)?([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[[^\]]*\])?\s*(?:[=<>!~]=?.*)?$"
)


def parse_requirements(text: str, path: str = "requirements.txt") -> Manifest:
    m = Manifest(kind="requirements.txt", path=path)
    for line in text.splitlines():
        raw = line.split("#", 1)[0].strip()
        if not raw or raw.startswith(("-", "git+", "http")):
            if raw.startswith(("-", "git+")):
                m.raw.setdefault("flags", []).append(raw)
            continue
        hit = REQ_LINE_RE.match(raw)
        if hit:
            m.deps[hit.group(1)] = raw
    return m


def parse_package_json(text: str, path: str = "package.json") -> Manifest:
    m = Manifest(kind="package.json", path=path)
    try:
        data = json.loads(text)
    except ValueError:
        m.raw["parse_error"] = True
        return m
    m.raw = data
    scripts = data.get("scripts") or {}
    if isinstance(scripts, dict):
        m.scripts = {str(k): str(v) for k, v in scripts.items()}
    for key in ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies"):
        block = data.get(key) or {}
        if isinstance(block, dict):
            for name, ver in block.items():
                m.deps[str(name)] = str(ver)
    engines = data.get("engines") or {}
    if isinstance(engines, dict):
        m.runtime = {str(k): str(v) for k, v in engines.items()}
    return m


def parse_pyproject(text: str, path: str = "pyproject.toml") -> Manifest:
    m = Manifest(kind="pyproject.toml", path=path)
    if tomllib is None:  # pragma: no cover
        return m
    try:
        data = tomllib.loads(text)
    except Exception:
        m.raw["parse_error"] = True
        return m
    m.raw = data
    project = data.get("project") or {}
    for spec in project.get("dependencies") or []:
        name = re.split(r"[<>=!~\[; ]", str(spec).strip(), 1)[0]
        if name:
            m.deps[name] = str(spec)
    opt = project.get("optional-dependencies") or {}
    if isinstance(opt, dict):
        for group in opt.values():
            for spec in group or []:
                name = re.split(r"[<>=!~\[; ]", str(spec).strip(), 1)[0]
                if name:
                    m.deps[name] = str(spec)
    requires = project.get("requires-python")
    if requires:
        m.runtime["python"] = str(requires)
    poetry = (data.get("tool") or {}).get("poetry") or {}
    for block in ("dependencies", "dev-dependencies"):
        for name, ver in (poetry.get(block) or {}).items():
            if name.lower() != "python":
                m.deps[str(name)] = str(ver)
    if poetry.get("scripts"):
        m.scripts = {str(k): json.dumps(v) for k, v in poetry["scripts"].items()}
    scripts = project.get("scripts")
    if isinstance(scripts, dict):
        m.scripts.update({str(k): str(v) for k, v in scripts.items()})
    return m


def parse_setup_py(text: str, path: str = "setup.py") -> Manifest:
    m = Manifest(kind="setup.py", path=path)
    for block in re.findall(r"install_requires\s*=\s*\[(.*?)\]", text, re.S):
        for name in re.findall(r"[\"']([A-Za-z0-9][A-Za-z0-9._-]*)", block):
            m.deps[name] = name
    return m


def parse_go_mod(text: str, path: str = "go.mod") -> Manifest:
    m = Manifest(kind="go.mod", path=path)
    for line in text.splitlines():
        hit = re.match(r"\s*(?:require\s+)?([a-z0-9.-]+\.[a-z]{2,}/[\w./-]+)\s+(v[\w.\-+]+)", line)
        if hit:
            m.deps[hit.group(1)] = hit.group(2)
    ver = re.search(r"^go\s+([\d.]+)", text, re.M)
    if ver:
        m.runtime["go"] = ver.group(1)
    return m


def parse_cargo_toml(text: str, path: str = "Cargo.toml") -> Manifest:
    m = Manifest(kind="Cargo.toml", path=path)
    if tomllib is None:  # pragma: no cover
        return m
    try:
        data = tomllib.loads(text)
    except Exception:
        return m
    for block in ("dependencies", "dev-dependencies", "build-dependencies"):
        for name, ver in (data.get(block) or {}).items():
            m.deps[str(name)] = str(ver)
    return m


def parse_gemfile(text: str, path: str = "Gemfile") -> Manifest:
    m = Manifest(kind="Gemfile", path=path)
    for name, ver in re.findall(r"^\s*gem\s+[\"']([\w.-]+)[\"']\s*(?:,\s*[\"']([^\"']+)[\"'])?", text, re.M):
        m.deps[name] = ver or "*"
    return m


def parse_composer(text: str, path: str = "composer.json") -> Manifest:
    m = Manifest(kind="composer.json", path=path)
    try:
        data = json.loads(text)
    except ValueError:
        return m
    for block in ("require", "require-dev"):
        for name, ver in (data.get(block) or {}).items():
            m.deps[str(name)] = str(ver)
    if data.get("scripts"):
        m.scripts = {str(k): " ".join(v) if isinstance(v, list) else str(v) for k, v in data["scripts"].items()}
    return m


def parse_pom(text: str, path: str = "pom.xml") -> Manifest:
    m = Manifest(kind="pom.xml", path=path)
    for gid, aid in re.findall(
        r"<dependency>.*?<groupId>(.*?)</groupId>.*?<artifactId>(.*?)</artifactId>", text, re.S
    ):
        m.deps[f"{gid.strip()}:{aid.strip()}"] = "*"
    return m


def parse_gradle(text: str, path: str = "build.gradle") -> Manifest:
    m = Manifest(kind="build.gradle", path=path)
    for conf, g, a in re.findall(
        r"(\w+)\s*\(?\s*[\"']([\w.\-]+):([\w.\-]+)(?::[^\"']*)?[\"']", text
    ):
        m.deps[f"{g}:{a}"] = conf
    return m


def parse_makefile(text: str) -> dict[str, str]:
    """返回目标名 → 第一个命令行。"""
    targets: dict[str, str] = {}
    current = None
    for line in text.splitlines():
        if line.startswith("\t"):
            if current and current not in targets:
                targets[current] = line.strip()
            continue
        hit = re.match(r"^([A-Za-z0-9][\w./-]*)\s*:(?!=)", line)
        if hit:
            current = hit.group(1)
            targets.setdefault(current, "")
        elif line and not line.startswith((" ", "#")):
            current = None
    return targets


def parse_dockerfile(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for key in ("CMD", "ENTRYPOINT", "WORKDIR", "EXPOSE"):
        hit = re.search(rf"^\s*{key}\s+(.+)$", text, re.M | re.I)
        if hit:
            out[key.lower()] = hit.group(1).strip()
    return out


def parse_compose(text: str) -> list[str]:
    if tomllib is None:
        return []
    try:
        data = tomllib.loads(text)
    except Exception:
        return []
    services = data.get("services")
    return list(services.keys()) if isinstance(services, dict) else []


# ---------------------------------------------------------------- import 抽取
JS_IMPORT_RE = re.compile(
    r"(?:import\s+(?:[^'\"]*?\s+from\s+)?|require\s*\(\s*|import\s*\(\s*)['\"]([^'\"]+)['\"]"
)
GO_IMPORT_BLOCK_RE = re.compile(r"import\s*\(([^)]*)\)", re.S)
GO_IMPORT_LINE_RE = re.compile(r"import\s+\"([^\"]+)\"")
RUST_USE_RE = re.compile(r"^\s*(?:pub\s+)?use\s+([a-zA-Z_][\w]*)", re.M)
RUST_EXT_RE = re.compile(r"^\s*extern\s+crate\s+([a-zA-Z_][\w]*)", re.M)

JS_BUILTINS = {
    "fs", "path", "os", "http", "https", "url", "util", "crypto", "stream", "events",
    "child_process", "zlib", "net", "tty", "dns", "assert", "buffer", "querystring",
    "readline", "string_decoder", "timers", "tls", "v8", "vm", "worker_threads",
    "cluster", "dgram", "diagnostics_channel", "async_hooks", "perf_hooks", "process",
}


def _js_pkg(spec: str) -> Optional[str]:
    if spec.startswith((".", "/", "~", "#", "$")):
        return None
    if spec.startswith("node:"):
        spec = spec[5:]
        return None
    if spec.startswith("@/"):  # 常见路径别名
        return None
    parts = spec.split("/")
    top = parts[0]
    if top in JS_BUILTINS:  # 内置模块不能当第三方依赖
        return None
    if spec.startswith("@"):
        return "/".join(parts[:2]) if len(parts) >= 2 else None
    return top


def extract_imports(lang: str, text: str) -> Iterator[tuple[str, int]]:
    """产出 (顶层模块名, 行号)。已过滤标准库、相对路径与本地文件。"""
    if lang == "python":
        yield from _python_imports(text)
    elif lang in {"javascript", "typescript", "jsx", "tsx"}:
        for hit in JS_IMPORT_RE.finditer(text):
            pkg = _js_pkg(hit.group(1))
            if pkg:
                yield pkg, text.count("\n", 0, hit.start()) + 1
    elif lang == "go":
        for block in GO_IMPORT_BLOCK_RE.findall(text):
            for path in re.findall(r"[\"']([^\"']+)[\"']", block):
                yield path, 1
        for path in GO_IMPORT_LINE_RE.findall(text):
            yield path, 1
    elif lang == "rust":
        for name in RUST_EXT_RE.findall(text):
            yield name, 1


STDLIB = set(getattr(sys, "stdlib_module_names", set())) | {"__future__"}


def _python_imports(text: str) -> Iterator[tuple[str, int]]:
    try:
        tree = ast.parse(text)
    except SyntaxError:
        # 语法错误时退回正则，保证仍能给出近似结果
        for hit in re.finditer(r"^\s*(?:from|import)\s+([\w.]+)", text, re.M):
            root = hit.group(1).split(".")[0]
            if root not in STDLIB:
                yield root, text.count("\n", 0, hit.start()) + 1
        return
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                if root and root not in STDLIB:
                    yield alias.name, node.lineno
        elif isinstance(node, ast.ImportFrom):
            if node.level:  # 相对导入
                continue
            root = (node.module or "").split(".")[0]
            if root and root not in STDLIB:
                yield node.module or root, node.lineno


# ---------------------------------------------------------------- 环境变量
ENV_NAME_RE = re.compile(r"\b([A-Z][A-Z0-9_]{2,})\b")


def parse_env_file(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        key = key.strip().removeprefix("export ").strip()
        if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
            out[key] = val.strip().strip("'\"")
    return out


def parse_gitignore(text: str) -> list[str]:
    return [
        line.strip()
        for line in text.splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]


# ---------------------------------------------------------------- 杂项
def script_paths(cmd: str) -> Iterable[str]:
    """从一条脚本命令里抽出可能被引用的相对文件路径。"""
    for hit in re.finditer(r"[\w./@-]+\.(?:sh|py|js|mjs|cjs|ts|bat|cmd|ps1|rb|pl)\b", cmd):
        token = hit.group(0)
        if token.startswith(("-", "/")) or "://" in cmd[max(0, hit.start() - 8): hit.start()]:
            continue
        yield token


def python_import_context(text: str) -> tuple[set[int], set[int]]:
    """返回 (try/except ImportError 内的行号, TYPE_CHECKING 块内的行号)。

    用途：区分「必需依赖缺失」（P0）与「可选依赖未声明」（P2）。
    真实项目里 cryptography / simplejson 这类包常写在 try/except 里，
    一律按 P0 报会把报告淹掉——这是误报率最重要的一处收敛。
    """
    optional: set[int] = set()
    typing_only: set[int] = set()
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return optional, typing_only

    def span(node: ast.AST) -> range:
        end = getattr(node, "end_lineno", None) or getattr(node, "lineno", 0)
        return range(getattr(node, "lineno", 0), end + 1)

    for node in ast.walk(tree):
        if isinstance(node, ast.Try):
            soft = False
            for handler in node.handlers:
                types = handler.type
                names: list[str] = []
                if types is None:
                    soft = True
                elif isinstance(types, ast.Name):
                    names = [types.id]
                elif isinstance(types, ast.Tuple):
                    names = [e.id for e in types.elts if isinstance(e, ast.Name)]
                if any(n in {"ImportError", "ModuleNotFoundError", "Exception", "BaseException"} for n in names):
                    soft = True
            if soft:
                for child in node.body:
                    optional.update(span(child))
                # try 成功后的 else 分支（请求里常见 `else: import cryptography`）
                for child in node.orelse:
                    optional.update(span(child))
        elif isinstance(node, ast.If):
            test = node.test
            is_tc = (isinstance(test, ast.Name) and test.id == "TYPE_CHECKING") or (
                isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING"
            )
            if is_tc:
                for child in node.body:
                    typing_only.update(span(child))
    return optional, typing_only


def is_probably_binary(head: bytes) -> bool:
    """二进制嗅探。

    注意：不能按"非 ASCII 字节比例"判断——中文注释是 UTF-8 多字节，
    那样会把一大半中文仓库当成二进制文件跳过（本项目早期版本就踩了这个坑）。
    正确做法是先试解码，只有出现 NUL 或控制字符才判定为二进制。
    """
    if not head:
        return False
    if b"\x00" in head:
        return True
    try:
        head.decode("utf-8")
        return False
    except UnicodeDecodeError as exc:
        # 文件头被截断在多字节字符中间，不算二进制
        if exc.start >= len(head) - 4:
            return False
    control = sum(1 for b in head if b < 32 and b not in (9, 10, 13, 12, 8))
    return control / max(len(head), 1) > 0.10


def shannon_entropy(value: str) -> float:
    from math import log2

    if not value:
        return 0.0
    counts: dict[str, int] = {}
    for ch in value:
        counts[ch] = counts.get(ch, 0) + 1
    total = len(value)
    return -sum((c / total) * log2(c / total) for c in counts.values())