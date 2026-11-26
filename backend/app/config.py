"""全局配置：路径、限额、评分权重、外部服务凭据。

所有可调参数集中在这里，便于评审快速判断设计的取舍点。
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent.parent
load_dotenv(BASE_DIR / ".env")

DATA_DIR = Path(os.getenv("DATA_DIR") or (BASE_DIR / "data"))
CACHE_DIR = DATA_DIR / "cache"
SRC_DIR = CACHE_DIR / "src"
TAR_DIR = CACHE_DIR / "tar"
DB_PATH = DATA_DIR / "reports.db"
FRONTEND_DIST = BASE_DIR / "frontend" / "dist"

for _d in (DATA_DIR, CACHE_DIR, SRC_DIR, TAR_DIR):
    _d.mkdir(parents=True, exist_ok=True)

TOOL_VERSION = "1.0.0"
RULESET_VERSION = "1.0.0"

# ---------------------------------------------------------------- 采集限额
MAX_REPO_KB = int(os.getenv("MAX_REPO_KB", "150000"))       # GitHub 返回的 size（KB）
MAX_EXTRACT_BYTES = int(os.getenv("MAX_EXTRACT_BYTES", str(400 * 1024 * 1024)))
MAX_FILES = int(os.getenv("MAX_FILES", "20000"))
MAX_SCAN_FILE_BYTES = int(os.getenv("MAX_SCAN_FILE_BYTES", str(1024 * 1024)))
HTTP_TIMEOUT = float(os.getenv("HTTP_TIMEOUT", "25"))

GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "").strip()
ALLOWED_HOSTS = {"github.com", "www.github.com"}

# 演示模式：允许分析仓库内的 fixtures 目录（陷阱仓），便于离线演示与回归。
# 公网部署时请保持 0。
ALLOW_LOCAL_DEMO = os.getenv("ALLOW_LOCAL_DEMO", "1").lower() in {"1", "true", "yes"}
DEMO_TARGET = "fixtures/trap-repo"

# ---------------------------------------------------------------- 评分模型
# 维度权重：合计 100
DIMENSIONS = [
    ("docs", "文档完整度", 20),
    ("deps", "依赖清单", 20),
    ("run", "启动脚本", 20),
    ("windows", "跨平台性", 15),
    ("paths", "硬编码路径", 10),
    ("secrets", "密钥与敏感信息", 15),
]

VERDICT_BANDS = [
    (85.0, "READY", "可直接接入", "#16a34a"),
    (70.0, "MINOR_FIX", "轻微修补即可", "#65a30d"),
    (50.0, "NEEDS_WORK", "需要改造", "#d97706"),
    (0.0, "NOT_READY", "不建议直接接入", "#dc2626"),
]
BLOCKED_VERDICT = ("BLOCKED", "存在凭据泄露，禁止直接接入", "#991b1b")

SEVERITY_ORDER = {"P0": 0, "P1": 1, "P2": 2, "INFO": 3}

# ---------------------------------------------------------------- AI
LLM_BASE_URL = (
    os.getenv("LLM_BASE_URL")
    or os.getenv("DEEPSEEK_BASE_URL")
    or "https://api.deepseek.com"
).rstrip("/")
LLM_MODEL = os.getenv("LLM_MODEL") or os.getenv("DEEPSEEK_MODEL") or "deepseek-chat"
LLM_API_KEY = (
    os.getenv("LLM_API_KEY")
    or os.getenv("DEEPSEEK_API_KEY")
    or os.getenv("OPENAI_API_KEY")
    or ""
).strip()
LLM_TIMEOUT = float(os.getenv("LLM_TIMEOUT", "30"))
LLM_ENABLED = bool(LLM_API_KEY) and os.getenv("LLM_DISABLED", "").lower() not in {"1", "true"}
PROMPT_VERSION = "p1"

# ---------------------------------------------------------------- 目录降权
# 命中这些片段视为“非运行时代码”，问题的严重度下调
LOW_WEIGHT_MARKERS = (
    "test", "tests", "spec", "fixtures", "fixture", "testdata", "example",
    "examples", "sample", "samples", "demo", "docs", "doc", "mocks", "vendor",
)
EXCLUDED_DIRS = {
    "node_modules", "vendor", ".git", "dist", "build", "target", "out",
    ".next", ".nuxt", "__pycache__", ".venv", "venv", "site-packages",
    "third_party", ".idea", ".vscode", "coverage", ".pytest_cache", ".gradle",
    "bower_components", ".terraform", "Pods",
}