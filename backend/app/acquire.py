"""采集层：URL 解析 → GitHub 元信息 → tar 包下载与安全解压。

只发 3 个网络请求：
1. GET /repos/{owner}/{repo}            元信息（1 次 API 配额）
2. GET /repos/{owner}/{repo}/commits/{branch}  拿到精确 commit（1 次配额）
3. GET codeload.github.com/.../tar.gz   全量内容（**不计 API 配额**）

不用 git clone：未认证 API 只有 60 次/小时，逐文件取 raw 必然被限流；
tar 包一次拿全、可缓存、且不占用配额。
"""

from __future__ import annotations

import os
import re
import shutil
import tarfile
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

import httpx

from . import config
from .models import FileEntry, Snapshot

GITHUB_RE = re.compile(
    r"^(?:https?://)?(?:www\.)?github\.com/(?P<owner>[\w.-]+)/(?P<repo>[\w.-]+)"
    r"(?:/tree/(?P<branch>[^/]+)(?:/(?P<subdir>.+?))?)?/?$"
)


class RepoError(Exception):
    """采集失败。kind 用于前端给出可读提示。"""

    def __init__(self, kind: str, message: str, retry_after: int = 0):
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.retry_after = retry_after


@dataclass
class RepoRef:
    owner: str
    repo: str
    branch: Optional[str] = None
    subdir: Optional[str] = None

    @property
    def key(self) -> str:
        return f"{self.owner}/{self.repo}"


def parse_url(url: str) -> RepoRef:
    """解析并校验仓库地址。域名白名单是 SSRF 防护的第一道门。"""
    raw = (url or "").strip()
    if not raw:
        raise RepoError("invalid_url", "请输入仓库地址")
    if raw.startswith("git@"):
        m = re.match(r"git@github\.com:(?P<o>[\w.-]+)/(?P<r>[\w.-]+?)(?:\.git)?$", raw)
        if not m:
            raise RepoError("invalid_url", "只支持 GitHub 公开仓库地址")
        return RepoRef(m.group("o"), m.group("r"))
    if not raw.startswith(("http://", "https://")):
        raw = "https://" + raw
    parsed = urlparse(raw)
    if parsed.hostname not in config.ALLOWED_HOSTS:
        raise RepoError(
            "invalid_url",
            f"只允许 github.com（收到 {parsed.hostname or '空域名'}），这是 SSRF 防护白名单",
        )
    m = GITHUB_RE.match(raw.split("?")[0].rstrip("/"))
    if not m:
        raise RepoError("invalid_url", "无法识别的仓库地址，示例：https://github.com/psf/requests")
    repo = m.group("repo")
    if repo.endswith(".git"):
        repo = repo[:-4]
    return RepoRef(m.group("owner"), repo, m.group("branch"), m.group("subdir"))


# ------------------------------------------------------------------ 网络
def _headers() -> dict[str, str]:
    h = {
        "User-Agent": f"git-onboarding-check/{config.TOOL_VERSION}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if config.GITHUB_TOKEN:
        h["Authorization"] = f"Bearer {config.GITHUB_TOKEN}"
    return h


def _check_status(resp) -> None:
    """把 GitHub 的状态码翻译成可读的 RepoError（含限流退避提示）。"""
    if resp.status_code == 403 or resp.status_code == 429:
        remaining = resp.headers.get("x-ratelimit-remaining")
        retry_after = resp.headers.get("retry-after")
        reset = resp.headers.get("x-ratelimit-reset")
        wait = int(retry_after) if (retry_after or "").isdigit() else 0
        if not wait and reset and reset.isdigit():
            wait = max(0, int(reset) - int(time.time()))
        if remaining == "0" or resp.status_code == 429 or wait:
            raise RepoError(
                "rate_limited",
                "GitHub API 触发限流（未认证 60 次/小时）。可配置 GITHUB_TOKEN 提升到 5000 次/小时。",
                retry_after=min(wait, 3600),
            )
    if resp.status_code == 404:
        raise RepoError("not_found", "仓库不存在、或已转为私有、或无访问权限")
    if resp.status_code == 451:
        raise RepoError("unavailable", "仓库因法律原因不可访问")
    if resp.status_code >= 400:
        raise RepoError("network", f"GitHub 返回 {resp.status_code}")


def _request(method: str, url: str, **kwargs) -> httpx.Response:
    kwargs.setdefault("timeout", config.HTTP_TIMEOUT)
    kwargs.setdefault("follow_redirects", True)
    kwargs.setdefault("headers", _headers())
    try:
        resp = httpx.request(method, url, **kwargs)
    except httpx.HTTPError as exc:  # 网络不可达 / DNS / TLS
        raise RepoError("network", f"网络请求失败：{type(exc).__name__}") from exc
    _check_status(resp)
    return resp


def _api(path: str) -> dict:
    resp = _request("GET", f"https://api.github.com{path}")
    try:
        return resp.json()
    except ValueError as exc:  # pragma: no cover
        raise RepoError("network", "GitHub 返回了非 JSON 响应") from exc


# ------------------------------------------------------------------ 主流程
def fetch_snapshot(url: str, progress=None) -> Snapshot:
    def emit(stage: str, detail: str = "", pct: int = 0) -> None:
        if progress:
            progress(stage, detail, pct)

    ref = parse_url(url)
    emit("fetching", f"读取 {ref.key} 元信息", 5)
    meta = _api(f"/repos/{ref.owner}/{ref.repo}")

    size_kb = int(meta.get("size") or 0)
    if size_kb > config.MAX_REPO_KB:
        raise RepoError(
            "too_large",
            f"仓库体积 {size_kb / 1024:.1f} MB 超过上限 {config.MAX_REPO_KB / 1024:.0f} MB，"
            "请改用 /tree/{branch}/{subdir} 只分析子目录",
        )

    branch = ref.branch or meta.get("default_branch") or "main"
    emit("fetching", f"定位 {branch} 分支的最新提交", 10)
    commit = _api(f"/repos/{ref.owner}/{ref.repo}/commits/{branch}")
    sha = commit.get("sha") or ""
    commit_date = ((commit.get("commit") or {}).get("committer") or {}).get("date") or ""

    tar_path = config.TAR_DIR / f"{ref.owner}__{ref.repo}__{sha}.tar.gz"
    if not tar_path.exists():
        emit("fetching", "下载仓库快照 (codeload)", 20)
        _download_tarball(ref, sha, tar_path)
    else:
        emit("fetching", "命中本地快照缓存", 20)

    root = config.SRC_DIR / f"{ref.owner}__{ref.repo}__{sha}"
    if root.exists():
        emit("listing", "复用已解压目录", 35)
        root = _content_root(root)
    else:
        emit("listing", "解压并安全校验", 35)
        root = _extract(tar_path, root)

    from .inventory import scan
    files, truncated, skipped = scan(root, ref.subdir)

    return Snapshot(
        owner=ref.owner,
        name=ref.repo,
        ref=branch,
        base_commit=sha,
        commit_date=commit_date,
        branch=branch,
        default_branch=meta.get("default_branch") or branch,
        html_url=meta.get("html_url") or f"https://github.com/{ref.key}",
        size_kb=size_kb,
        stars=int(meta.get("stargazers_count") or 0),
        description=meta.get("description") or "",
        subdir=ref.subdir,
        root=str(root),
        files=files,
        truncated=truncated,
        skipped=skipped,
        fetched_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )


def _download_tarball(ref: RepoRef, sha: str, dest: Path) -> None:
    url = f"https://codeload.github.com/{ref.owner}/{ref.repo}/tar.gz/{sha}"
    tmp = dest.with_name(dest.name + ".part")
    try:
        with httpx.stream(
            "GET",
            url,
            headers=_headers(),
            timeout=httpx.Timeout(180.0, connect=20.0),
            follow_redirects=True,
        ) as resp:
            _check_status(resp)
            with open(tmp, "wb") as fh:
                for chunk in resp.iter_bytes(1024 * 256):
                    fh.write(chunk)
        os.replace(tmp, dest)
    except httpx.HTTPError as exc:
        raise RepoError("network", f"下载仓库快照失败：{type(exc).__name__}") from exc
    finally:
        tmp.unlink(missing_ok=True)


def _safe_member(name: str) -> bool:
    if name.startswith("/") or name.startswith("\\"):
        return False
    parts = name.replace("\\", "/").split("/")
    return not any(p in {"..", ""} for p in parts if p not in {"."})


def _extract(tar_path: Path, dest: Path) -> Path:
    """解压并做安全校验：拒绝路径穿越、符号链接，限制总量。"""
    staging = dest.with_name(dest.name + ".part")
    if staging.exists():
        shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True, exist_ok=True)
    total = 0
    count = 0
    with tarfile.open(tar_path, "r:gz") as tar:
        for member in tar:
            if not member.isfile() or not _safe_member(member.name):
                continue
            total += member.size
            count += 1
            if total > config.MAX_EXTRACT_BYTES or count > config.MAX_FILES * 2:
                raise RepoError(
                    "too_large",
                    "仓库解压后体积/文件数超过上限，已中止（请用 /tree/{branch}/{subdir} 缩小范围）",
                )
            target = staging / member.name
            target.parent.mkdir(parents=True, exist_ok=True)
            src = tar.extractfile(member)
            if src is None:
                continue
            with open(target, "wb") as fh:
                shutil.copyfileobj(src, fh, 1024 * 256)
    if dest.exists():
        shutil.rmtree(dest, ignore_errors=True)
    os.replace(staging, dest)
    return _content_root(dest)


def _content_root(dest: Path) -> Path:
    """GitHub tar 包外层有一层 `repo-sha/` 目录，剥掉它，让文件路径就是仓库内路径。"""
    try:
        entries = list(dest.iterdir())
    except OSError:
        return dest
    if len(entries) == 1 and entries[0].is_dir():
        return entries[0]
    return dest


# ------------------------------------------------------------------ 本地目录（测试/离线）
def snapshot_from_dir(path: str | Path, name: str = "local/repo") -> Snapshot:
    root = Path(path).resolve()
    if not root.is_dir():
        raise RepoError("not_found", f"目录不存在：{root}")
    from .inventory import scan

    files, truncated, skipped = scan(root, None)
    owner, _, repo = name.partition("/")
    return Snapshot(
        owner=owner or "local",
        name=repo or name,
        ref="local",
        base_commit="0" * 40,
        commit_date="",
        branch="local",
        default_branch="local",
        html_url=str(root),
        size_kb=sum(f.size for f in files) // 1024,
        stars=0,
        description="本地目录快照",
        subdir=None,
        root=str(root),
        files=files,
        truncated=truncated,
        skipped=skipped,
        fetched_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )


def cleanup_cache(keep_bytes: int = 2 * 1024**3) -> None:
    """简单的 LRU 清理：按修改时间从旧到新删除，直到低于阈值。"""
    entries: list[tuple[float, int, Path]] = []
    for d in (config.TAR_DIR, config.SRC_DIR):
        for p in d.iterdir():
            try:
                size = p.stat().st_size if p.is_file() else _dir_size(p)
                entries.append((p.stat().st_mtime, size, p))
            except OSError:
                continue
    total = sum(e[1] for e in entries)
    for _, size, p in sorted(entries):
        if total <= keep_bytes:
            break
        if p.is_dir():
            shutil.rmtree(p, ignore_errors=True)
        else:
            p.unlink(missing_ok=True)
        total -= size


def _dir_size(p: Path) -> int:
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file())