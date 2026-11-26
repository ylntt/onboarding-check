#!/usr/bin/env python
"""服务入口：python app.py

默认监听 127.0.0.1:8000；用 PORT / HOST 环境变量覆盖。
"""

from __future__ import annotations

import os

import uvicorn

if __name__ == "__main__":
    uvicorn.run(
        "backend.app.api:app",
        host=os.getenv("HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "8000")),
        log_level=os.getenv("LOG_LEVEL", "info"),
        reload=False,
    )