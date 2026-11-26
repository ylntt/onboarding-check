"""数据模型：文件条目、检出事实、检查项结果、报告快照。"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Optional

SEVERITY_IMPACT = {
    "P0": "阻塞接入：不修就无法在新环境跑起来或存在安全风险",
    "P1": "影响接入效率：需要额外沟通或手工绕开",
    "P2": "体验问题：可以带着上线，但会反复困扰接入者",
    "INFO": "提示信息",
}


@dataclass
class FileEntry:
    path: str
    size: int
    lang: str = "other"
    category: str = "other"   # code/doc/config/script/ci/test/data/asset
    is_text: bool = True
    weight: float = 1.0       # 1.0 运行时代码；0.35 测试/示例/文档

    @property
    def name(self) -> str:
        return self.path.rsplit("/", 1)[-1]

    @property
    def suffix(self) -> str:
        n = self.name
        return ("." + n.rsplit(".", 1)[-1].lower()) if "." in n else ""


@dataclass
class Fact:
    rule_id: str
    category: str
    severity: str
    title: str
    file: str = ""
    line: Optional[int] = None
    snippet: str = ""
    impact: str = ""
    fix: str = ""
    gate: bool = False
    confidence: str = "high"
    _seq: int = 0

    @property
    def id(self) -> str:
        loc = f"{self.file}:{self.line}" if self.line else (self.file or "-")
        return f"{self.rule_id}@{loc}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "rule_id": self.rule_id,
            "category": self.category,
            "severity": self.severity,
            "title": self.title,
            "file": self.file,
            "line": self.line,
            "snippet": self.snippet,
            "impact": self.impact or SEVERITY_IMPACT.get(self.severity, ""),
            "fix": self.fix,
            "gate": self.gate,
            "confidence": self.confidence,
        }


@dataclass
class CheckResult:
    """一个子检查项的结论，直接参与维度分计算。"""

    id: str
    title: str
    weight: float
    status: str = "pass"          # pass / fail / na
    detail: str = ""
    facts: list[Fact] = field(default_factory=list)

    def fail(self, detail: str = "") -> "CheckResult":
        self.status = "fail"
        if detail:
            self.detail = detail
        return self

    def na(self, detail: str = "") -> "CheckResult":
        self.status = "na"
        if detail:
            self.detail = detail
        return self

    def add(self, fact: Fact) -> "CheckResult":
        self.facts.append(fact)
        return self

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "weight": self.weight,
            "status": self.status,
            "detail": self.detail,
        }


@dataclass
class Manifest:
    """解析后的依赖/脚本清单。"""

    kind: str                     # package.json / requirements.txt / pyproject.toml ...
    path: str
    scripts: dict[str, str] = field(default_factory=dict)
    deps: dict[str, str] = field(default_factory=dict)
    runtime: dict[str, str] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class Snapshot:
    """一次采集得到的仓库快照。"""

    owner: str
    name: str
    ref: str
    base_commit: str
    commit_date: str
    branch: str
    default_branch: str
    html_url: str
    size_kb: int
    stars: int
    description: str
    subdir: Optional[str]
    root: str                     # 解压后的根目录
    files: list[FileEntry]
    truncated: bool = False
    skipped: dict[str, int] = field(default_factory=dict)
    fetched_at: str = ""

    @property
    def key(self) -> str:
        return f"{self.owner}/{self.name}"


def content_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def iter_subdir(entries: Iterable[FileEntry], prefix: Optional[str]) -> Iterable[FileEntry]:
    if not prefix:
        return entries
    return [e for e in entries if e.path.startswith(prefix.rstrip("/") + "/")]


Reader = Callable[[str], Optional[str]]