#!/usr/bin/env python
"""命令行入口（不启动 Web 也能跑）：

    python -m backend.cli https://github.com/psf/requests
    python -m backend.cli --local fixtures/trap-repo
    python -m backend.cli https://github.com/owner/repo --json > report.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .app import export_md, pipeline


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Git 仓库接入体检 CLI")
    parser.add_argument("url", nargs="?", help="公开仓库地址")
    parser.add_argument("--local", help="分析本地目录（用于回归测试）")
    parser.add_argument("--json", action="store_true", help="输出 JSON 而不是 Markdown")
    args = parser.parse_args(argv)

    def progress(stage: str, detail: str = "", pct: int = 0) -> None:
        print(f"[{pct:3d}%] {stage:9s} {detail}", file=sys.stderr)

    try:
        if args.local:
            report = pipeline.analyze_dir(Path(args.local), progress)
        elif args.url:
            report = pipeline.analyze_url(args.url, progress)
        else:
            parser.print_help()
            return 2
    except Exception as exc:  # noqa: BLE001
        print(f"分析失败：{exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(export_md.render(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())