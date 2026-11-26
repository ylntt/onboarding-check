"""清点层：遍历解压目录，给每个文件打上语言/类别/权重标签。"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

from . import config
from .models import FileEntry
from .parsers import is_probably_binary

LANG_BY_SUFFIX = {
    ".py": "python", ".pyi": "python",
    ".js": "javascript", ".mjs": "javascript", ".cjs": "javascript",
    ".jsx": "jsx", ".ts": "typescript", ".tsx": "tsx",
    ".go": "go", ".rs": "rust", ".java": "java", ".kt": "kotlin",
    ".rb": "ruby", ".php": "php", ".cs": "csharp", ".c": "c", ".h": "c",
    ".cpp": "cpp", ".cc": "cpp", ".hpp": "cpp", ".m": "objectivec",
    ".swift": "swift", ".scala": "scala", ".lua": "lua", ".pl": "perl",
    ".sh": "shell", ".bash": "shell", ".zsh": "shell", ".fish": "shell",
    ".bat": "batch", ".cmd": "batch", ".ps1": "powershell", ".psm1": "powershell",
    ".vbs": "vbscript", ".sql": "sql",
    ".md": "markdown", ".markdown": "markdown", ".rst": "rst", ".txt": "text",
    ".json": "json", ".json5": "json", ".yaml": "yaml", ".yml": "yaml",
    ".toml": "toml", ".ini": "ini", ".cfg": "ini", ".conf": "ini",
    ".env": "dotenv", ".xml": "xml", ".html": "html", ".htm": "html",
    ".css": "css", ".scss": "css", ".less": "css",
    ".dockerfile": "dockerfile", ".gradle": "gradle",
    ".ipynb": "notebook", ".proto": "proto", ".graphql": "graphql",
}

ASSET_SUFFIXES = {
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".ico", ".webp", ".svg", ".tif",
    ".ttf", ".otf", ".woff", ".woff2", ".eot", ".mp3", ".wav", ".mp4", ".mov",
    ".avi", ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
    ".zip", ".gz", ".tgz", ".bz2", ".7z", ".rar", ".jar", ".war", ".whl",
    ".so", ".dll", ".dylib", ".exe", ".bin", ".pyc", ".pyo", ".o", ".a",
    ".pkl", ".pt", ".pth", ".onnx", ".safetensors", ".ckpt", ".h5", ".db",
    ".sqlite", ".sqlite3", ".mo", ".class", ".node", ".wasm",
}

DOC_NAMES = {"readme", "readme.md", "readme.rst", "readme.txt", "contributing.md",
             "changelog.md", "changes.md", "history.md", "license", "license.md",
             "license.txt", "copying", "notice", "authors", "code_of_conduct.md"}
CONFIG_SUFFIXES = {".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".conf", ".env", ".xml", ".properties"}
CI_DIR_MARKERS = (".github/workflows", ".gitlab-ci", "azure-pipelines", ".circleci", "Jenkinsfile")


def categorize(path: str, suffix: str, name: str) -> str:
    low = path.lower()
    base = name.lower()
    if base in DOC_NAMES or base.startswith("readme") or low.startswith("docs/"):
        return "doc"
    if any(marker in low for marker in CI_DIR_MARKERS):
        return "ci"
    if base == "dockerfile" or base.startswith("dockerfile.") or base in {"docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml"}:
        return "ci"
    if suffix in {".sh", ".bash", ".zsh", ".bat", ".cmd", ".ps1", ".psm1", ".vbs"}:
        return "script"
    if "/test" in low or "/spec" in low or base.startswith(("test_", "conftest")) or low.endswith(("_test.py", ".test.js", ".spec.ts")):
        return "test"
    if low.startswith(("tests/", "test/", "spec/", "__tests__/")):
        return "test"
    if suffix in {".py", ".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".go", ".rs", ".java",
                  ".kt", ".rb", ".php", ".cs", ".c", ".h", ".cpp", ".cc", ".hpp", ".swift",
                  ".scala", ".lua", ".pl", ".m", ".sql"}:
        return "code"
    if suffix in ASSET_SUFFIXES:
        return "asset"
    if suffix in CONFIG_SUFFIXES or base in {"makefile", "cmakelists.txt", "procfile", ".gitignore", ".dockerignore"}:
        return "config"
    return "other"


def path_weight(path: str) -> float:
    """运行时代码权重 1.0，测试/示例/文档 0.35（决定问题严重度）。"""
    low = path.lower()
    if any(marker in low for marker in config.LOW_WEIGHT_MARKERS):
        return 0.35
    return 1.0


def scan(root: Path, subdir: Optional[str]) -> tuple[list[FileEntry], bool, dict[str, int]]:
    files: list[FileEntry] = []
    skipped: dict[str, int] = {}
    truncated = False
    base = Path(root)
    if subdir:
        candidate = base / subdir
        if candidate.is_dir():
            base = candidate

    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = [
            d for d in dirnames
            if d.lower() not in config.EXCLUDED_DIRS and not d.startswith(".git")
        ]
        rel_dir = Path(dirpath).relative_to(base).as_posix()
        for fname in filenames:
            full = Path(dirpath) / fname
            rel = fname if rel_dir == "." else f"{rel_dir}/{fname}"
            try:
                size = full.stat().st_size
            except OSError:
                skipped["unreadable"] = skipped.get("unreadable", 0) + 1
                continue
            suffix = ("." + fname.rsplit(".", 1)[-1].lower()) if "." in fname else ""
            if len(files) >= config.MAX_FILES:
                truncated = True
                skipped["max_files"] = skipped.get("max_files", 0) + 1
                continue
            # 二进制/资源文件仍登记在册（用于按文件名做凭据检测），但标记为非文本
            if suffix in ASSET_SUFFIXES:
                files.append(
                    FileEntry(
                        path=rel, size=size, lang="binary", category="asset",
                        is_text=False, weight=path_weight(rel),
                    )
                )
                continue
            is_text = True
            if size > config.MAX_SCAN_FILE_BYTES:
                is_text = size <= config.MAX_SCAN_FILE_BYTES * 8  # 允许略超的文件仍按文本处理
            if is_text:
                try:
                    with open(full, "rb") as fh:
                        head = fh.read(512)
                    if is_probably_binary(head):
                        is_text = False
                        skipped["binary"] = skipped.get("binary", 0) + 1
                except OSError:
                    skipped["unreadable"] = skipped.get("unreadable", 0) + 1
                    continue
            category = categorize(rel, suffix, fname)
            # 文档与测试里的问题不影响"能否接入"，统一降权
            weight = 0.35 if category in {"doc", "test"} else path_weight(rel)
            files.append(
                FileEntry(
                    path=rel,
                    size=size,
                    lang=LANG_BY_SUFFIX.get(suffix, "other")
                    if suffix != ".dockerfile" and fname.lower() != "dockerfile"
                    else "dockerfile",
                    category=category,
                    is_text=is_text,
                    weight=weight,
                )
            )
    files.sort(key=lambda f: f.path)
    return files, truncated, skipped