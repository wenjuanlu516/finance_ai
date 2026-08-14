"""全局配置：环境变量 + 项目路径。

使用 python-dotenv 自动加载项目根目录的 .env。
"""
from __future__ import annotations

import os
from pathlib import Path


def _project_root() -> Path:
    """返回项目根目录（app/ 的父级）。"""
    return Path(__file__).resolve().parent.parent


PROJECT_ROOT: Path = _project_root()

# 可选：加载 .env
try:
    from dotenv import load_dotenv  # type: ignore

    load_dotenv(PROJECT_ROOT / ".env")
except ImportError:
    pass


def _env(key: str, default: str = "") -> str:
    return os.environ.get(key, default)


# ---------- 基础 ----------
ENV: str = _env("ENV", "development").lower()
DEBUG: bool = ENV != "production"

# ---------- LLM / Judge ----------
OPENAI_API_KEY: str = _env("OPENAI_API_KEY")
OPENAI_BASE_URL: str = _env("OPENAI_BASE_URL") or None  # type: ignore
JUDGE_MODEL: str = _env("JUDGE_MODEL", "gpt-4o")
JUDGE_MOCK: bool = _env("JUDGE_MOCK") == "1"
JUDGE_MODELS: list[str] = [
    m.strip() for m in _env("JUDGE_MODELS").split(",") if m.strip()
]

# ---------- Rubric ----------
RUBRIC_PATH: Path = Path(_env("RUBRIC_PATH") or PROJECT_ROOT / "rubric" / "finance_rubric_v1.0.yaml")
if not RUBRIC_PATH.is_absolute():
    RUBRIC_PATH = PROJECT_ROOT / RUBRIC_PATH

# ---------- 服务 ----------
HOST: str = _env("HOST", "127.0.0.1")
PORT: int = int(_env("PORT", "8000"))
RELOAD: bool = _env("RELOAD", "true").lower() in {"1", "true", "yes", "on"}

# ---------- 日志 ----------
LOG_LEVEL: str = _env("LOG_LEVEL", "INFO").upper()
LOG_DIR: Path = Path(_env("LOG_DIR") or PROJECT_ROOT / "logs")
if not LOG_DIR.is_absolute():
    LOG_DIR = PROJECT_ROOT / LOG_DIR

# 运行时确保目录存在
LOG_DIR.mkdir(parents=True, exist_ok=True)
(PROJECT_ROOT / "data").mkdir(parents=True, exist_ok=True)
(PROJECT_ROOT / "config").mkdir(parents=True, exist_ok=True)
