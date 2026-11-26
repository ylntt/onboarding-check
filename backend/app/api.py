"""HTTP API：FastAPI。

约定：
- 分析是异步任务：POST /api/analyze 立刻返回 task_id，前端轮询 /api/tasks/{id}。
  （不用 SSE：轮询在反向代理与容器网络下更稳，进度体验没有差别。）
- 报告 JSON 自包含，可直接分享链接。
"""

from __future__ import annotations

import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from . import acquire, config, export_md, pipeline, store
from .acquire import RepoError

app = FastAPI(title="Git 仓库接入体检", version=config.TOOL_VERSION)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

TASKS: dict[str, dict[str, Any]] = {}
_tasks_lock = threading.Lock()
MAX_TASKS = 200


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _update(task_id: str, **fields: Any) -> None:
    with _tasks_lock:
        task = TASKS.setdefault(task_id, {})
        task.update(fields)
        task["updated_at"] = _now()


def _progress_cb(task_id: str):
    def cb(stage: str, detail: str = "", pct: int = 0) -> None:
        _update(task_id, stage=stage, detail=detail, pct=pct)

    return cb


def _run(task_id: str, url: str) -> None:
    try:
        _update(task_id, status="running", stage="fetching", pct=2)
        report = pipeline.analyze_url(url, _progress_cb(task_id))
        _update(
            task_id,
            status="done",
            stage="done",
            pct=100,
            report_id=report["id"],
            score=report["score"]["total"],
            verdict=report["score"]["verdict"],
        )
    except RepoError as exc:
        _update(
            task_id,
            status="error",
            error={"kind": exc.kind, "message": exc.message, "retry_after": exc.retry_after},
        )
    except Exception as exc:  # 兜底：任何未预期异常都要变成可读提示
        _update(task_id, status="error", error={"kind": "internal", "message": f"分析失败：{exc}"})


def _run_local(task_id: str, path: Path) -> None:
    try:
        _update(task_id, status="running", stage="listing", pct=10, detail="读取本地快照")
        report = pipeline.analyze_dir(path, _progress_cb(task_id))
        _update(
            task_id,
            status="done",
            stage="done",
            pct=100,
            report_id=report["id"],
            score=report["score"]["total"],
            verdict=report["score"]["verdict"],
        )
    except Exception as exc:  # noqa: BLE001
        _update(task_id, status="error", error={"kind": "internal", "message": f"分析失败：{exc}"})


def _resolve_demo_path(rel: str) -> Path:
    """把演示路径限制在仓库目录内，防止被拿来读任意文件。"""
    base = config.BASE_DIR.resolve()
    target = (base / rel).resolve()
    if not str(target).startswith(str(base)) or not target.is_dir():
        raise HTTPException(
            status_code=400, detail={"kind": "invalid_path", "message": "演示路径不合法"}
        )
    return target


@app.post("/api/analyze")
def analyze(payload: dict[str, Any]) -> dict[str, Any]:
    local = str(payload.get("local") or "").strip()
    if local:
        if not config.ALLOW_LOCAL_DEMO:
            raise HTTPException(
                status_code=403,
                detail={"kind": "disabled", "message": "本地演示已关闭（ALLOW_LOCAL_DEMO=0）"},
            )
        target = _resolve_demo_path(local)
        task_id = pipeline.new_report_id() + pipeline.new_report_id()[:4]
        with _tasks_lock:
            TASKS[task_id] = {
                "id": task_id,
                "url": str(target),
                "repo_key": local,
                "status": "queued",
                "stage": "queued",
                "detail": "排队中",
                "pct": 0,
                "created_at": _now(),
            }
        threading.Thread(target=_run_local, args=(task_id, target), daemon=True).start()
        return {"task_id": task_id, "repo_key": local}

    url = str(payload.get("url") or "").strip()
    try:
        ref = acquire.parse_url(url)
    except RepoError as exc:
        raise HTTPException(status_code=400, detail={"kind": exc.kind, "message": exc.message})

    task_id = pipeline.new_report_id() + pipeline.new_report_id()[:4]
    with _tasks_lock:
        if len(TASKS) > MAX_TASKS:
            for key in sorted(TASKS, key=lambda k: TASKS[k].get("updated_at", ""))[: MAX_TASKS // 2]:
                TASKS.pop(key, None)
        TASKS[task_id] = {
            "id": task_id,
            "url": url,
            "repo_key": ref.key,
            "status": "queued",
            "stage": "queued",
            "detail": "排队中",
            "pct": 0,
            "created_at": _now(),
        }
    threading.Thread(target=_run, args=(task_id, url), daemon=True).start()
    return {"task_id": task_id, "repo_key": ref.key}


@app.get("/api/tasks/{task_id}")
def task_status(task_id: str) -> dict[str, Any]:
    with _tasks_lock:
        task = TASKS.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在或已过期")
    return task


@app.get("/api/reports")
def reports(limit: int = Query(20, ge=1, le=100), repo: Optional[str] = None) -> dict[str, Any]:
    return {"items": store.list_reports(limit=limit, repo_key=repo)}


@app.get("/api/reports/{report_id}")
def report_detail(report_id: str) -> dict[str, Any]:
    report = store.get_report(report_id)
    if not report:
        raise HTTPException(status_code=404, detail="报告不存在")
    return report


@app.get("/api/reports/{report_id}/export")
def report_export(report_id: str, format: str = "md") -> Any:
    report = store.get_report(report_id)
    if not report:
        raise HTTPException(status_code=404, detail="报告不存在")
    if format == "json":
        return JSONResponse(report)
    body = export_md.render(report)
    filename = f"onboarding-report-{report['repo']['name']}-{report['repo']['base_commit_short']}.md"
    return PlainTextResponse(
        body,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "ok": True,
        "version": config.TOOL_VERSION,
        "ruleset": config.RULESET_VERSION,
        "llm": {
            "enabled": config.LLM_ENABLED,
            "model": config.LLM_MODEL if config.LLM_ENABLED else None,
            "base_url": config.LLM_BASE_URL if config.LLM_ENABLED else None,
        },
        "github_token": bool(config.GITHUB_TOKEN),
        "demo": {
            "local": config.ALLOW_LOCAL_DEMO,
            "target": config.DEMO_TARGET if config.ALLOW_LOCAL_DEMO else None,
        },
        "time": _now(),
    }


# ---------------------------------------------------------------- 静态前端
_DIST = config.FRONTEND_DIST
if (_DIST / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=_DIST / "assets"), name="assets")


def _index() -> Optional[Path]:
    index = _DIST / "index.html"
    return index if index.is_file() else None


PLACEHOLDER = """<!doctype html><html lang="zh"><meta charset="utf-8">
<title>Git 接入体检</title>
<body style="font-family:system-ui;max-width:640px;margin:80px auto;line-height:1.7;color:#111">
<h1>后端已启动，前端还没构建</h1>
<p>在仓库根目录执行：</p>
<pre style="background:#f4f4f5;padding:12px;border-radius:8px">cd frontend &amp;&amp; npm install &amp;&amp; npm run build</pre>
<p>然后刷新本页。接口文档见 <a href="/docs">/docs</a>，健康检查 <a href="/api/health">/api/health</a>。</p>
</body></html>"""


@app.get("/", response_class=HTMLResponse)
def index() -> Any:
    target = _index()
    if target:
        return FileResponse(target)
    return HTMLResponse(PLACEHOLDER)


@app.get("/{full_path:path}", response_class=HTMLResponse)
def spa_fallback(full_path: str, request: Request) -> Any:
    if full_path.startswith(("api/", "assets/", "docs", "openapi.json", "redoc")):
        raise HTTPException(status_code=404, detail="Not Found")
    static_file = _DIST / full_path
    if full_path and static_file.is_file():
        return FileResponse(static_file)
    target = _index()
    if target:
        return FileResponse(target)
    return HTMLResponse(PLACEHOLDER)