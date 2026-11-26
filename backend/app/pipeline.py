"""编排层：采集 → 清点 → 六路检测 → 评分 → AI → 入库。

单个仓库同一时刻只跑一份分析（单飞锁），避免重复请求打爆 API 配额。
"""

from __future__ import annotations

import secrets
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

from . import acquire, ai, checkers, config, score as scoring, store
from .context import ScanContext
from .models import Snapshot

STAGES = [
    ("fetching", "采集仓库"),
    ("listing", "清点文件"),
    ("scanning", "规则扫描"),
    ("scoring", "计算评分"),
    ("ai", "AI 解读"),
    ("done", "完成"),
]

_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


def _lock_for(key: str) -> threading.Lock:
    with _locks_guard:
        if key not in _locks:
            _locks[key] = threading.Lock()
        return _locks[key]


def new_report_id() -> str:
    return secrets.token_hex(5)


def build_report(snapshot: Snapshot, on_progress: Optional[Callable[..., None]] = None) -> dict[str, Any]:
    started = time.time()

    def emit(stage: str, detail: str = "", pct: int = 0) -> None:
        if on_progress:
            on_progress(stage, detail, pct)

    emit("listing", f"清点文件（{len(snapshot.files)} 个）", 40)
    ctx = ScanContext(snapshot)

    emit("scanning", "运行文档/依赖/脚本/跨平台/路径/密钥检测", 55)
    checks = checkers.run_all(ctx)

    emit("scoring", "汇总维度分与风险清单", 70)
    score_info = scoring.evaluate(ctx, checks)
    facts = score_info.pop("facts")
    fact_dicts = scoring.sort_facts(facts)

    emit("ai", "生成接入建议", 82)
    ai_result = ai.analyze(ctx, facts, score_info, snapshot)

    report = {
        "id": new_report_id(),
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "repo": {
            "key": snapshot.key,
            "owner": snapshot.owner,
            "name": snapshot.name,
            "html_url": snapshot.html_url,
            "branch": snapshot.branch,
            "default_branch": snapshot.default_branch,
            "base_commit": snapshot.base_commit,
            "base_commit_short": snapshot.base_commit[:7],
            "commit_date": snapshot.commit_date,
            "size_kb": snapshot.size_kb,
            "stars": snapshot.stars,
            "description": snapshot.description,
            "subdir": snapshot.subdir,
            "file_count": len(snapshot.files),
            "truncated": snapshot.truncated,
            "languages": list(ctx.language_summary.items())[:6],
            "is_local": snapshot.branch == "local",
        },
        "score": score_info,
        "facts": fact_dicts,
        "files_risk": scoring.file_heatmap(facts),
        "ai": ai_result,
        "stats": {
            "duration_ms": int((time.time() - started) * 1000),
            "files_scanned": len([f for f in snapshot.files if f.is_text]),
            "files_skipped": snapshot.skipped,
            "checks_total": len(checks),
            "checks_failed": len([c for c in checks if c.status == "fail"]),
        },
        "tool": {
            "name": "git-onboarding-check",
            "version": config.TOOL_VERSION,
            "ruleset_version": config.RULESET_VERSION,
        },
    }
    emit("done", "报告已生成", 100)
    return report


def analyze_url(url: str, on_progress: Optional[Callable[..., None]] = None) -> dict[str, Any]:
    from .acquire import RepoError

    ref = acquire.parse_url(url)
    lock = _lock_for(ref.key)
    if not lock.acquire(timeout=120):
        raise RepoError("busy", "该仓库正在分析中，请稍后查看结果")
    try:
        snapshot = acquire.fetch_snapshot(url, on_progress)
        report = build_report(snapshot, on_progress)
        store.save_report(report)
        return report
    finally:
        lock.release()


def analyze_dir(path: str | Path, on_progress: Optional[Callable[..., None]] = None) -> dict[str, Any]:
    snapshot = acquire.snapshot_from_dir(path)
    report = build_report(snapshot, on_progress)
    store.save_report(report)
    return report