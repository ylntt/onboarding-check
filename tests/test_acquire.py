"""URL 解析与安全校验（SSRF 白名单）。"""

from __future__ import annotations

import pytest

from backend.app.acquire import RepoError, parse_url


@pytest.mark.parametrize(
    "url,owner,repo",
    [
        ("https://github.com/psf/requests", "psf", "requests"),
        ("https://github.com/psf/requests/", "psf", "requests"),
        ("https://github.com/psf/requests.git", "psf", "requests"),
        ("github.com/psf/requests", "psf", "requests"),
        ("git@github.com:psf/requests.git", "psf", "requests"),
        ("https://www.github.com/psf/requests?tab=readme", "psf", "requests"),
    ],
)
def test_parse_ok(url: str, owner: str, repo: str) -> None:
    ref = parse_url(url)
    assert (ref.owner, ref.repo) == (owner, repo)


def test_parse_tree_and_subdir() -> None:
    ref = parse_url("https://github.com/psf/requests/tree/main/docs")
    assert ref.branch == "main"
    assert ref.subdir == "docs"


@pytest.mark.parametrize(
    "url",
    [
        "",
        "http://localhost:8000/x/y",
        "http://169.254.169.254/latest/meta-data",
        "https://gitlab.com/foo/bar",
        "https://github.com.evil.com/a/b",
    ],
)
def test_parse_rejected(url: str) -> None:
    with pytest.raises(RepoError) as exc:
        parse_url(url)
    assert exc.value.kind == "invalid_url"