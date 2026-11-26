"""解析与降噪的基础能力（这些是所有检测器的地基）。"""

from __future__ import annotations

from backend.app.parsers import (
    extract_imports,
    is_probably_binary,
    parse_package_json,
    parse_requirements,
    python_import_context,
    shannon_entropy,
)

CHINESE_CODE = '''# 中文注释：读取配置并返回
import os

def load():
    """文档字符串也含中文。"""
    return os.getenv("HOME")
'''


def test_chinese_source_is_not_binary() -> None:
    """中文注释是 UTF-8 多字节，绝不能判成二进制（早期版本踩过）。"""
    assert is_probably_binary(CHINESE_CODE.encode("utf-8")) is False


def test_real_binary_detected() -> None:
    assert is_probably_binary(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR") is True
    assert is_probably_binary(b"\x00\x01\x02\x03") is True


def test_parse_requirements() -> None:
    text = "requests==2.31.0\nflask>=2.0\n# 注释\npyyaml\n-r other.txt\n"
    manifest = parse_requirements(text)
    assert set(manifest.deps) == {"requests", "flask", "pyyaml"}


def test_parse_package_json() -> None:
    text = """
    {"scripts": {"dev": "vite", "build": "vite build"},
     "dependencies": {"react": "^18.2.0"},
     "engines": {"node": ">=18"}}
    """
    manifest = parse_package_json(text)
    assert manifest.scripts["dev"] == "vite"
    assert manifest.deps["react"] == "^18.2.0"
    assert manifest.runtime["node"] == ">=18"


def test_python_imports_skip_stdlib_and_relative() -> None:
    text = "import os\nimport requests\nfrom . import local\nfrom typing import Any\n"
    modules = {name for name, _ in extract_imports("python", text)}
    assert "requests" in modules
    assert "os" not in modules
    assert "typing" not in modules


def test_js_builtins_are_not_dependencies() -> None:
    text = "const fs = require('fs');\nimport path from 'path';\nimport axios from 'axios';\n"
    modules = {name for name, _ in extract_imports("javascript", text)}
    assert modules == {"axios"}


def test_optional_import_lines() -> None:
    text = (
        "import json\n"
        "try:\n"
        "    import simplejson as json\n"
        "except ImportError:\n"
        "    pass\n"
        "else:\n"
        "    import cryptography\n"
        "\n"
        "from typing import TYPE_CHECKING\n"
        "if TYPE_CHECKING:\n"
        "    import _typeshed\n"
    )
    optional, typing_only = python_import_context(text)
    assert 3 in optional, "try 里的导入应标为可选"
    assert 7 in optional, "try 成功后的 else 分支也应标为可选"
    assert 11 in typing_only, "TYPE_CHECKING 块应被识别"


def test_entropy_separates_random_from_words() -> None:
    assert shannon_entropy("aaaaaaaaaaaaaaaa") < 1.0
    assert shannon_entropy("9f3aB7xQ2LmZ8kR4tY6wN1pC5vH0jD") > 4.0