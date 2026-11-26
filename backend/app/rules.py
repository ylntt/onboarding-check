"""规则集：所有判定标准的单一来源（权重、严重度、正则、关键词）。

设计原则：**规则即数据**。检查器只负责"取证据"，判定阈值与权重集中在此处，
改规则不影响扫描逻辑，也方便评审逐条核对。
"""

from __future__ import annotations

# ============================================================ 子检查项定义
# weight 仅在同一维度内比较，最终按“通过权重 / 适用权重”归一化。
CHECKS: dict[str, list[dict]] = {
    "docs": [
        {"id": "DOC-001", "title": "存在 README", "weight": 5, "severity": "P0"},
        {"id": "DOC-002", "title": "README 内容量足够（>=300 字）", "weight": 2, "severity": "P1"},
        {"id": "DOC-003", "title": "说明安装方式", "weight": 1, "severity": "P1"},
        {"id": "DOC-004", "title": "说明启动/运行方式", "weight": 1, "severity": "P1"},
        {"id": "DOC-005", "title": "说明配置项与环境变量", "weight": 1, "severity": "P1"},
        {"id": "DOC-006", "title": "说明依赖或运行环境版本", "weight": 1, "severity": "P2"},
        {"id": "DOC-007", "title": "文档中的命令与仓库实际一致", "weight": 4, "severity": "P0"},
        {"id": "DOC-008", "title": "提供环境变量示例文件", "weight": 2, "severity": "P1"},
        {"id": "DOC-009", "title": "存在 LICENSE", "weight": 1, "severity": "P2"},
        {"id": "DOC-010", "title": "README 引用的相对资源真实存在", "weight": 1, "severity": "P2"},
    ],
    "deps": [
        {"id": "DEP-001", "title": "存在依赖清单", "weight": 5, "severity": "P0"},
        {"id": "DEP-002", "title": "存在锁定文件（lockfile）", "weight": 3, "severity": "P1"},
        {"id": "DEP-003", "title": "代码引用的第三方包都已声明", "weight": 5, "severity": "P0"},
        {"id": "DEP-004", "title": "约束了运行时版本", "weight": 2, "severity": "P2"},
        {"id": "DEP-005", "title": "依赖版本被有效固定", "weight": 2, "severity": "P1"},
        {"id": "DEP-006", "title": "无内网/私有源依赖", "weight": 2, "severity": "P0"},
        {"id": "DEP-007", "title": "无声明了却未使用的依赖", "weight": 1, "severity": "INFO"},
        {"id": "DEP-008", "title": "直接依赖规模合理（<=120）", "weight": 1, "severity": "P2"},
    ],
    "run": [
        {"id": "RUN-001", "title": "存在明确的启动入口", "weight": 5, "severity": "P0"},
        {"id": "RUN-002", "title": "脚本引用链完整（无断链）", "weight": 4, "severity": "P0"},
        {"id": "RUN-003", "title": "声明的入口文件真实存在", "weight": 3, "severity": "P0"},
        {"id": "RUN-004", "title": "存在构建命令（编译型/前端项目）", "weight": 2, "severity": "P1"},
        {"id": "RUN-005", "title": "存在测试命令", "weight": 2, "severity": "P2"},
        {"id": "RUN-006", "title": "外部依赖服务有编排或说明", "weight": 2, "severity": "P1"},
        {"id": "RUN-007", "title": "存在一键启动路径（Makefile/compose/entry）", "weight": 2, "severity": "P2"},
    ],
    "windows": [
        {"id": "WIN-001", "title": "启动入口不是 Windows 专属脚本", "weight": 6, "severity": "P0"},
        {"id": "WIN-002", "title": "Windows 脚本有跨平台等价物", "weight": 4, "severity": "P1"},
        {"id": "WIN-003", "title": "包管理脚本中无内联 Windows 命令", "weight": 3, "severity": "P1"},
        {"id": "WIN-004", "title": "不依赖 MSVC 独占工程", "weight": 3, "severity": "P0"},
        {"id": "WIN-005", "title": "脚本无编码/换行隐患", "weight": 1, "severity": "P2"},
    ],
    "paths": [
        {"id": "PATH-001", "title": "运行时代码中无 Windows 绝对路径", "weight": 5, "severity": "P1"},
        {"id": "PATH-002", "title": "无 /Users/ 或 /home/ 绝对路径", "weight": 3, "severity": "P1"},
        {"id": "PATH-003", "title": "无 UNC 网络路径", "weight": 2, "severity": "P1"},
        {"id": "PATH-004", "title": "配置与 CI 中无硬编码工作目录", "weight": 2, "severity": "P1"},
    ],
    "secrets": [
        {"id": "SEC-001", "title": "无私钥内容或私钥文件", "weight": 5, "severity": "P0"},
        {"id": "SEC-002", "title": "无云厂商 AK/SK", "weight": 4, "severity": "P0"},
        {"id": "SEC-003", "title": "无硬编码大模型 API Key", "weight": 4, "severity": "P0"},
        {"id": "SEC-004", "title": "无平台令牌（GitHub/Slack/Google）", "weight": 3, "severity": "P0"},
        {"id": "SEC-005", "title": "无带密码的连接串", "weight": 3, "severity": "P0"},
        {"id": "SEC-006", "title": "未把 .env 提交进仓库", "weight": 4, "severity": "P0"},
        {"id": "SEC-007", "title": ".gitignore 覆盖敏感文件模式", "weight": 2, "severity": "P1"},
        {"id": "SEC-008", "title": "无凭据类文件入库", "weight": 3, "severity": "P0"},
        {"id": "SEC-009", "title": "无高熵可疑字面量", "weight": 1, "severity": "P2"},
        {"id": "SEC-010", "title": "无硬编码 Bearer/JWT", "weight": 2, "severity": "P1"},
    ],
}

CHECKS_BY_ID: dict[str, dict] = {
    c["id"]: c for group in CHECKS.values() for c in group
}


def check_spec(check_id: str) -> dict:
    return CHECKS_BY_ID[check_id]


# ============================================================ README 章节关键词
# 中英双语，命中任一即算该章节存在。
README_SECTIONS = {
    "install": (
        "install", "installation", "setup", "getting started", "quick start",
        "quickstart", "安装", "部署安装", "环境准备", "准备工作", "快速开始", "快速上手",
    ),
    "run": (
        "usage", "run", "running", "start", "startup", "how to use", "example",
        "使用", "运行", "启动", "如何使用", "用法", "示例", "跑起来",
    ),
    "config": (
        "config", "configuration", "environment variable", "env var", "settings",
        ".env", "环境变量", "配置", "参数说明", "设置",
    ),
    "requirement": (
        "requirement", "prerequisite", "dependencies", "requires", "python 3",
        "node", "版本要求", "前置条件", "依赖", "环境要求",
    ),
}

# README 中可识别的“可执行命令”前缀
COMMAND_PATTERNS = [
    ("npm", r"\bnpm\s+run\s+([\w:.-]+)"),
    ("pnpm", r"\bpnpm\s+(?:run\s+)?([\w:.-]+)"),
    ("yarn", r"\byarn\s+(?:run\s+)?([\w:.-]+)"),
    ("bun", r"\bbun\s+run\s+([\w:.-]+)"),
    ("make", r"\bmake\s+([\w:.-]+)"),
]
COMMAND_FILE_PATTERNS = [
    r"python3?\s+([\w./-]+\.py)",
    r"bash\s+([\w./-]+\.sh)",
    r"sh\s+([\w./-]+\.sh)",
    r"node\s+([\w./-]+\.m?js)",
    r"\.\/?([\w./-]+\.sh)",
]

# ============================================================ Windows 特征
WINDOWS_SCRIPT_SUFFIXES = {".bat", ".cmd", ".ps1", ".psm1", ".vbs", ".reg", ".lnk"}
CROSS_PLATFORM_COUNTERPARTS = (".sh", ".bash", ".zsh", ".command", ".py", "makefile", ".mk")

# package.json / Makefile 脚本里出现的 Windows 内联命令
WINDOWS_INLINE_PATTERNS = [
    (r"\bset\s+\w+=", "set VAR= 形式的批处理变量"),
    (r"%[A-Za-z_][A-Za-z0-9_]*%", "cmd 变量展开 %VAR%"),
    (r"%~d[pf]", "批处理路径参数展开 %~dp0"),
    (r"\b(?:copy|xcopy|move|del|rd|md|dir|type|taskkill|chcp|cls)\b\s", "cmd 内建命令"),
    (r"\bcd\s+/d\b", "cd /d 跨盘符切换目录"),
    (r"\bpowershell(?:\.exe)?\s+-", "调用 powershell"),
    (r"\.(?:bat|cmd|ps1)\b", "引用 Windows 脚本"),
    (r"(?<![\w])[A-Za-z]:\\\\", "反斜杠转义的盘符路径"),
    (r"\bstart\s+\"", "start 命令启动窗口"),
]

MSVC_SUFFIXES = {".sln", ".vcxproj", ".vcproj", ".filters", ".props"}

# ============================================================ 硬编码路径
# (名称, 正则, 严重度基准)
PATH_PATTERNS = [
    (
        "windows-drive",
        r"(?<![A-Za-z0-9])[A-Za-z]:[\\/](?![\\/])[^\s\"'`<>|]*",
        "P1",
    ),
    ("macos-home", r"/Users/[A-Za-z0-9._-]+/[^\s\"'`<>]*", "P1"),
    ("linux-home", r"/home/[A-Za-z0-9._-]+/[^\s\"'`<>]*", "P1"),
    ("unc", r"\\\\[A-Za-z0-9][A-Za-z0-9._$-]*\\[A-Za-z0-9$._-]+", "P1"),
    ("wsl-mount", r"/mnt/[c-h]/[^\s\"'`<>]*", "P1"),
    ("windows-env", r"%USERPROFILE%|%APPDATA%|%LOCALAPPDATA%|%HOMEPATH%", "P2"),
    ("file-url", r"file:///(?:[A-Za-z]:)?/[^\s\"'`]*", "P2"),
]

# 仅出现在文档里的这些路径视为说明性内容，不算问题
PATH_DOC_WHITELIST = (
    "c:\\program files", "c:\\windows", "c:/program files", "c:/windows",
    "c:\\users\\<", "c:\\path\\to", "c:/path/to", "d:\\path\\to",
)

# ============================================================ 密钥与敏感信息
# (规则号, 名称, 正则, 严重度, 是否 Gate, 修复建议)
SECRET_PATTERNS = [
    (
        "SEC-001", "PEM 私钥", r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY-----",
        "P0", True, "立即吊销该密钥对；从仓库与历史提交中移除（git filter-repo），改用密钥管理服务或环境变量注入。",
    ),
    (
        "SEC-002", "云厂商 AccessKey",
        r"\b(?:AKIA[0-9A-Z]{16}|ASIA[0-9A-Z]{16}|AKID[A-Za-z0-9]{13,}|LTAI[A-Za-z0-9]{12,})\b",
        "P0", True, "在云控制台禁用该 AK 并轮换，改用 IAM 角色或 Secrets Manager。",
    ),
    (
        "SEC-003", "大模型 API Key",
        r"\b(?:sk-(?:proj-|ant-|or-)?[A-Za-z0-9_-]{20,})",
        "P0", True, "立即在服务商后台吊销并重新签发，改为从环境变量读取。",
    ),
    (
        "SEC-004", "平台令牌",
        r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|xox[baprs]-[A-Za-z0-9-]{10,}|AIza[0-9A-Za-z_-]{35})\b",
        "P0", True, "吊销该令牌并重新签发，改用 CI Secret 或环境变量。",
    ),
    (
        "SEC-005", "带密码的连接串",
        r"\b(?:mysql|postgres(?:ql)?|mongodb(?:\+srv)?|redis|amqp|mssql|clickhouse)://[^\s:/@\"']+:[^\s@/\"']{3,}@[^\s\"']+",
        "P0", True, "轮换数据库口令，改用环境变量或连接配置中心。",
    ),
    (
        "SEC-010", "Bearer / JWT",
        r"(?:\bBearer\s+[A-Za-z0-9._-]{20,})|(?:\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,})",
        "P1", False, "该令牌应通过请求头动态注入，不要把真实值写进代码或配置。",
    ),
]

# 弱信号：变量名 + 高熵字面量（需同时满足熵与长度阈值）
WEAK_SECRET_NAME_RE = (
    r"(?:secret|token|passwd|password|pwd|api[_-]?key|apikey|access[_-]?key|"
    r"secret[_-]?key|private[_-]?key|auth[_-]?key|credential)"
)
WEAK_SECRET_ASSIGN_RE = (
    r"(?i)\b[\w.]*" + WEAK_SECRET_NAME_RE + r"[\w.]*\s*[:=]\s*[\"']([^\"'\s]{16,})[\"']"
)
WEAK_SECRET_ENTROPY_MIN = 4.0
WEAK_SECRET_MIN_LEN = 16

# 占位符/示例值白名单：命中即不报
SECRET_PLACEHOLDER_WORDS = (
    "xxx", "your", "yours", "example", "sample", "dummy", "placeholder", "changeme",
    "faketoken", "test", "todo", "redacted", "none", "null", "false", "true",
    "apikey", "token", "secret", "password", "passwd", "${", "{{", "}}", "<", ">",
    "os.getenv", "os.environ", "process.env", "getenv", "env[", "config.", "settings.",
    "***", "...", "localhost", "127.0.0.1", "0.0.0.0",
)

# 入库即高危的凭据类文件名
CREDENTIAL_FILES = {
    ".env", ".env.local", ".env.production", ".env.prod", ".env.development",
    ".netrc", "_netrc", ".npmrc", ".pypirc", ".pgpass", ".htpasswd",
    "id_rsa", "id_dsa", "id_ecdsa", "id_ed25519", "credentials", "credentials.json",
    "secrets.yml", "secrets.yaml", "secrets.json", "keystore.jks", "keystore.p12",
}

GITIGNORE_REQUIRED = (
    ".env", "*.pem", "*.key", "*.p12", "*.pfx", "id_rsa", ".aws", ".netrc", ".npmrc",
)

# ============================================================ 依赖清单
MANIFESTS = {
    "package.json": "node",
    "pnpm-lock.yaml": "lock",
    "yarn.lock": "lock",
    "package-lock.json": "lock",
    "bun.lockb": "lock",
    "requirements.txt": "python",
    "requirements-dev.txt": "python",
    "pyproject.toml": "python",
    "pipfile": "python",
    "poetry.lock": "lock",
    "uv.lock": "lock",
    "setup.py": "python",
    "setup.cfg": "python",
    "go.mod": "go",
    "go.sum": "lock",
    "cargo.toml": "rust",
    "cargo.lock": "lock",
    "gemfile": "ruby",
    "gemfile.lock": "lock",
    "composer.json": "php",
    "pom.xml": "java",
    "build.gradle": "java",
    "build.gradle.kts": "java",
    "environment.yml": "python",
    "environment.yaml": "python",
    "vcpkg.json": "cpp",
    "conanfile.txt": "cpp",
}

LOCKFILE_PAIRS = {
    "node": ("package-lock.json", "yarn.lock", "pnpm-lock.yaml", "bun.lockb"),
    "python": ("poetry.lock", "uv.lock", "pipfile.lock", "requirements.txt", "pip-tools"),
    "go": ("go.sum",),
    "rust": ("cargo.lock",),
    "php": ("composer.lock",),
    "ruby": ("gemfile.lock",),
}

# 声明了但几乎可以确定是“内网不可达”的信号
PRIVATE_DEP_PATTERNS = [
    (r"--(?:extra-)?index-url\s+https?://(?!pypi\.org)", "requirements 指向非公网 PyPI 源"),
    (r"--trusted-host\s+", "requirements 使用 --trusted-host（内网源特征）"),
    (r"[\"']@[a-z0-9-]+/[a-z0-9-]+[\"']\s*:", "npm 私有 scope 依赖"),
    (r"https?://(?:git|gitlab|nexus|artifactory)\.[^\s\"']+", "直接从内网 Git/制品库安装"),
    (r"\"(?:file|link):", "npm file:/link: 本地路径依赖"),
]

# 启动脚本里“启动”语义的键名
START_SCRIPT_KEYS = (
    "start", "dev", "develop", "serve", "run", "start:dev", "start:prod",
    "dev:server", "server", "launch", "up",
)
BUILD_SCRIPT_KEYS = ("build", "compile", "bundle", "dist", "package", "tsc")
TEST_SCRIPT_KEYS = ("test", "tests", "spec", "pytest", "jest", "vitest", "coverage")

# 需要外部服务的信号（用于 RUN-006）
EXTERNAL_SERVICE_HINTS = (
    "mysql", "postgres", "postgresql", "mongodb", "redis", "rabbitmq", "kafka",
    "elasticsearch", "clickhouse", "minio", "etcd", "zookeeper", "sqlserver",
)

# 常见“入口文件”命名
ENTRY_CANDIDATES = (
    "main.py", "app.py", "__main__.py", "manage.py", "run.py", "server.py",
    "index.js", "main.js", "server.js", "app.js", "index.ts", "main.ts", "server.ts",
    "main.go", "cmd/main.go", "src/main.rs", "Program.cs", "main.cpp", "main.c",
)

# 收集环境变量引用的正则
ENV_REF_PATTERNS = [
    r"os\.getenv\(\s*[\"']([A-Z][A-Z0-9_]{2,})[\"']",
    r"os\.environ(?:\.get)?\[\s*[\"']([A-Z][A-Z0-9_]{2,})[\"']\s*\]",
    r"os\.environ\.get\(\s*[\"']([A-Z][A-Z0-9_]{2,})[\"']",
    r"process\.env\.([A-Z][A-Z0-9_]{2,})\b",
    r"process\.env\[\s*[\"']([A-Z][A-Z0-9_]{2,})[\"']\s*\]",
    r"(?:ENV|env)\[\s*[\"']([A-Z][A-Z0-9_]{2,})[\"']\s*\]",
    r"\$\{([A-Z][A-Z0-9_]{2,})\}",
]