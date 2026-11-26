"""扫描上下文：对检测器暴露"已经整理好的仓库事实"，避免每个检测器重复解析。"""

from __future__ import annotations

import re
from functools import cached_property
from pathlib import Path
from typing import Iterable, Iterator, Optional

from . import config, rules
from .models import FileEntry, Manifest, Snapshot
from .parsers import (
    PY_IMPORT_ALIASES,
    extract_imports,
    norm_dist,
    parse_cargo_toml,
    parse_composer,
    parse_compose,
    parse_dockerfile,
    parse_env_file,
    parse_gemfile,
    parse_gitignore,
    parse_go_mod,
    parse_gradle,
    parse_makefile,
    parse_package_json,
    parse_pom,
    parse_pyproject,
    parse_requirements,
    parse_setup_py,
    python_import_context,
)

MANIFEST_BASENAMES = {k.lower(): v for k, v in rules.MANIFESTS.items()}


class ScanContext:
    def __init__(self, snapshot: Snapshot) -> None:
        self.snapshot = snapshot
        self.root = Path(snapshot.root)
        self.files: list[FileEntry] = snapshot.files
        self.by_path: dict[str, FileEntry] = {f.path: f for f in self.files}
        self._text: dict[str, Optional[str]] = {}
        self._lines: dict[str, Optional[list[str]]] = {}

    # ------------------------------------------------------------ 基础读取
    def text(self, path: str) -> Optional[str]:
        if path in self._text:
            return self._text[path]
        entry = self.by_path.get(path)
        value: Optional[str] = None
        if entry is not None and entry.is_text:
            try:
                with open(self.root / path, "rb") as fh:
                    raw = fh.read(config.MAX_SCAN_FILE_BYTES)
                value = raw.decode("utf-8", errors="replace")
                if value.startswith("\ufeff"):
                    value = value[1:]
            except OSError:
                value = None
        self._text[path] = value
        return value

    def lines(self, path: str) -> Optional[list[str]]:
        if path not in self._lines:
            txt = self.text(path)
            self._lines[path] = txt.splitlines() if txt is not None else None
        return self._lines[path]

    def exists(self, rel: str) -> bool:
        rel = rel.strip().lstrip("./")
        if rel in self.by_path:
            return True
        return (self.root / rel).exists()

    def find_name(self, *names: str) -> Optional[FileEntry]:
        wanted = {n.lower() for n in names}
        for f in self.files:
            if f.path.rsplit("/", 1)[-1].lower() in wanted and "/" not in f.path:
                return f
        for f in self.files:
            if f.path.rsplit("/", 1)[-1].lower() in wanted:
                return f
        return None

    def iter_text(
        self,
        categories: Optional[set[str]] = None,
        langs: Optional[set[str]] = None,
        exclude_categories: Optional[set[str]] = None,
    ) -> Iterator[FileEntry]:
        for f in self.files:
            if not f.is_text:
                continue
            if categories and f.category not in categories:
                continue
            if exclude_categories and f.category in exclude_categories:
                continue
            if langs and f.lang not in langs:
                continue
            yield f

    # ------------------------------------------------------------ README
    @cached_property
    def readme(self) -> Optional[FileEntry]:
        candidates = [
            f for f in self.files
            if f.path.rsplit("/", 1)[-1].lower().startswith("readme")
            and f.path.count("/") == 0
        ]
        if not candidates:
            candidates = [
                f for f in self.files
                if f.path.rsplit("/", 1)[-1].lower().startswith("readme")
            ]
            candidates.sort(key=lambda f: f.path.count("/"))
        if not candidates:
            for name in ("docs/index.md", "docs/README.md", "readme/index.md"):
                hit = self.by_path.get(name)
                if hit:
                    return hit
            return None
        return candidates[0]

    @cached_property
    def readme_text(self) -> str:
        f = self.readme
        return self.text(f.path) or "" if f else ""

    # ------------------------------------------------------------ 依赖清单
    @cached_property
    def manifests(self) -> list[Manifest]:
        out: list[Manifest] = []
        for f in self.files:
            base = f.path.rsplit("/", 1)[-1]
            base_low = base.lower()
            if base_low not in MANIFEST_BASENAMES:
                continue
            if f.size > config.MAX_SCAN_FILE_BYTES:
                continue
            txt = self.text(f.path)
            if txt is None:
                continue
            kind = MANIFEST_BASENAMES[base_low]
            if kind == "lock":
                continue
            try:
                if base_low == "package.json":
                    out.append(parse_package_json(txt, f.path))
                elif base_low.startswith("requirements") or base_low == "requirements-dev.txt":
                    out.append(parse_requirements(txt, f.path))
                elif base_low == "pyproject.toml":
                    out.append(parse_pyproject(txt, f.path))
                elif base_low == "setup.py":
                    out.append(parse_setup_py(txt, f.path))
                elif base_low == "go.mod":
                    out.append(parse_go_mod(txt, f.path))
                elif base_low == "cargo.toml":
                    out.append(parse_cargo_toml(txt, f.path))
                elif base_low == "gemfile":
                    out.append(parse_gemfile(txt, f.path))
                elif base_low == "composer.json":
                    out.append(parse_composer(txt, f.path))
                elif base_low == "pom.xml":
                    out.append(parse_pom(txt, f.path))
                elif base_low.startswith("build.gradle"):
                    out.append(parse_gradle(txt, f.path))
            except Exception:  # 单个清单解析失败不应拖垮整份报告
                continue
        return out

    @cached_property
    def primary_manifest(self) -> Optional[Manifest]:
        """最靠前的清单（用于在提示里指出"改哪个文件"）。"""
        if not self.manifests:
            return None
        return sorted(self.manifests, key=lambda m: (m.path.count("/"), len(m.path)))[0]

    @cached_property
    def lockfiles(self) -> list[str]:
        wanted = {
            "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "bun.lockb",
            "poetry.lock", "uv.lock", "pipfile.lock", "go.sum", "cargo.lock",
            "composer.lock", "gemfile.lock", "pdm.lock",
        }
        return [
            f.path for f in self.files
            if f.path.rsplit("/", 1)[-1].lower() in wanted and f.path.count("/") == 0
        ]

    @cached_property
    def declared_deps(self) -> dict[str, tuple[str, str, str]]:
        """归一化包名 → (原始名, 版本约束, 清单路径)。"""
        table: dict[str, tuple[str, str, str]] = {}
        for m in self.manifests:
            for name, ver in m.deps.items():
                key = norm_dist(name)
                if key and key not in table:
                    table[key] = (name, ver, m.path)
        return table

    @cached_property
    def runtime_constraints(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for m in self.manifests:
            out.update(m.runtime)
        for name in (".nvmrc", ".python-version", ".tool-versions", "runtime.txt", ".ruby-version"):
            hit = self.find_name(name)
            if hit:
                txt = (self.text(hit.path) or "").strip().splitlines()
                if txt:
                    out.setdefault(name, txt[0].strip())
        return out

    @cached_property
    def scripts(self) -> dict[str, tuple[str, str]]:
        """所有可用脚本：名字 → (命令, 来源文件)。"""
        out: dict[str, tuple[str, str]] = {}
        for m in self.manifests:
            for name, cmd in m.scripts.items():
                out.setdefault(name, (cmd, m.path))
        mk = self.find_name("Makefile", "makefile", "GNUmakefile")
        if mk:
            txt = self.text(mk.path) or ""
            for target, cmd in parse_makefile(txt).items():
                if target.startswith(".") or "%" in target:
                    continue
                out.setdefault(target, (cmd or "make " + target, mk.path))
        pf = self.find_name("Procfile")
        if pf:
            for line in (self.text(pf.path) or "").splitlines():
                if ":" in line:
                    name, _, cmd = line.partition(":")
                    out.setdefault(name.strip(), (cmd.strip(), pf.path))
        return out

    # ------------------------------------------------------------ import
    @cached_property
    def imported_modules(self) -> dict[str, list[tuple[str, int]]]:
        table: dict[str, list[tuple[str, int]]] = {}
        for module, locs in self.import_details.items():
            table[module] = [(path, line) for path, line, _ in locs]
        return table

    @cached_property
    def import_details(self) -> dict[str, list[tuple[str, int, str]]]:
        """module → [(文件, 行号, 语言)]，跨语言判断"该用哪份清单比对"。"""
        table: dict[str, list[tuple[str, int, str]]] = {}
        for f in self.iter_text(categories={"code"}):
            txt = self.text(f.path)
            if not txt:
                continue
            try:
                for module, line in extract_imports(f.lang, txt):
                    table.setdefault(module, []).append((f.path, line, f.lang))
            except Exception:
                continue
        return table

    @cached_property
    def ecosystems(self) -> set[str]:
        """把清单类型映射成语言生态，用于"只用对应清单比对 import"。"""
        mapping = {
            "package.json": "node",
            "requirements.txt": "python",
            "pyproject.toml": "python",
            "setup.py": "python",
            "go.mod": "go",
            "Cargo.toml": "rust",
            "Gemfile": "ruby",
            "composer.json": "php",
            "pom.xml": "java",
            "build.gradle": "java",
        }
        return {mapping.get(m.kind, "") for m in self.manifests} - {""}

    @cached_property
    def import_context(self) -> dict[str, tuple[set[int], set[int]]]:
        """Python 文件内的 (可选导入行号, 仅类型检查行号)，用于收敛误报。"""
        out: dict[str, tuple[set[int], set[int]]] = {}
        for f in self.iter_text(categories={"code"}):
            if f.lang != "python":
                continue
            txt = self.text(f.path)
            if txt:
                out[f.path] = python_import_context(txt)
        return out

    def normalized_imports(self) -> dict[str, str]:
        """import 名 → 归一化分发包名（Python 别名映射后）。"""
        out: dict[str, str] = {}
        for module in self.imported_modules:
            top = module.split("/")[0].split(".")[0]
            if not top or top.startswith("."):
                continue
            alias = PY_IMPORT_ALIASES.get(top) or PY_IMPORT_ALIASES.get(module)
            out[module] = norm_dist(alias or top)
        return out

    # ------------------------------------------------------------ 环境变量
    @cached_property
    def env_keys_used(self) -> set[str]:
        found: set[str] = set()
        patterns = [re.compile(p) for p in rules.ENV_REF_PATTERNS]
        for f in self.iter_text(categories={"code"}):
            txt = self.text(f.path)
            if not txt:
                continue
            for pat in patterns:
                found.update(pat.findall(txt))
        return found

    @cached_property
    def env_example(self) -> Optional[FileEntry]:
        return self.find_name(
            ".env.example", ".env.sample", ".env.template", "env.example",
            ".env.dist", "env.sample",
        )

    @cached_property
    def env_example_keys(self) -> set[str]:
        f = self.env_example
        if not f:
            return set()
        return set(parse_env_file(self.text(f.path) or "").keys())

    # ------------------------------------------------------------ 杂项
    @cached_property
    def gitignore(self) -> list[str]:
        f = self.find_name(".gitignore")
        return parse_gitignore(self.text(f.path) or "") if f else []

    @cached_property
    def dockerfiles(self) -> list[FileEntry]:
        return [f for f in self.files if f.path.rsplit("/", 1)[-1].lower().startswith("dockerfile")]

    @cached_property
    def compose_files(self) -> list[FileEntry]:
        names = {"docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml"}
        return [f for f in self.files if f.path.rsplit("/", 1)[-1].lower() in names]

    @cached_property
    def windows_scripts(self) -> list[FileEntry]:
        return [f for f in self.files if f.suffix in rules.WINDOWS_SCRIPT_SUFFIXES]

    @cached_property
    def language_summary(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for f in self.files:
            if f.category in {"code", "script"}:
                counts[f.lang] = counts.get(f.lang, 0) + 1
        return dict(sorted(counts.items(), key=lambda kv: -kv[1]))

    @cached_property
    def is_frontend(self) -> bool:
        return any(
            m.kind == "package.json" and m.path.count("/") == 0 for m in self.manifests
        ) and bool({"javascript", "typescript", "jsx", "tsx"} & set(self.language_summary))

    @cached_property
    def is_library(self) -> bool:
        """库/工具包：没有可执行入口，因此"启动方式"这类检查应为不适用而不是扣分。"""
        has_package = any(f.path.endswith("__init__.py") for f in self.files)
        if not has_package:
            return False
        if self.entry_candidates_present() or self.compose_files or self.dockerfiles:
            return False
        for m in self.manifests:
            if m.kind == "package.json" and ({"start", "dev", "serve"} & set(m.scripts)):
                return False
            raw = m.raw or {}
            if (raw.get("project") or {}).get("scripts") or raw.get("bin"):
                return False
        return True

    @cached_property
    def compose_services(self) -> list[str]:
        services: list[str] = []
        for f in self.compose_files:
            services.extend(parse_compose(self.text(f.path) or ""))
        return services

    def entry_candidates_present(self) -> list[str]:
        present = []
        for name in rules.ENTRY_CANDIDATES:
            parts = name.split("/")
            if len(parts) == 1:
                if any(f.path == name for f in self.files):
                    present.append(name)
            elif self.exists(name):
                present.append(name)
        return present

    def iter_lines(self, entry: FileEntry) -> Iterable[tuple[int, str]]:
        lines = self.lines(entry.path) or []
        for idx, line in enumerate(lines, 1):
            yield idx, line