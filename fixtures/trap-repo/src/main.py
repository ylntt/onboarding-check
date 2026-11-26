import os
import sys
import yaml  # 未在 requirements 中声明
from pathlib import Path

# 硬编码 macOS 用户目录
CONFIG_PATH = "/Users/bob/work/trap/config.yaml"

# 硬编码 Linux 用户目录
LOG_DIR = "/home/deploy/logs/trap"

# 读取了环境变量，但没有 .env.example
DB_HOST = os.getenv("TRAP_DB_HOST")
API_TOKEN = os.getenv("TRAP_API_TOKEN")


def load():
    with open(CONFIG_PATH) as fh:
        cfg = yaml.safe_load(fh)
    return cfg