"""路径与运行配置解析（全部基于环境变量 KAOYAN_DATA_ROOT 可覆写）。"""
from __future__ import annotations

import os
import re
from pathlib import Path

_SAFE_USER_ID_RE = re.compile(r"^[A-Za-z0-9_.\-]{1,64}$")


def validate_user_id(user_id: str) -> str:
    """校验 user_id 为安全路径片段，防止目录穿越。"""
    uid = str(user_id or "").strip()
    if not uid or uid in (".", "..") or ".." in uid or not _SAFE_USER_ID_RE.fullmatch(uid):
        raise ValueError("INVALID_USER_ID")
    return uid

PROJECT_ROOT = Path(__file__).resolve().parents[1]
CONFIG_DIR = PROJECT_ROOT / "config"
DEFAULT_PACK_PATH = CONFIG_DIR / "kaoyan_domain_pack.json"
DEFAULT_THRESHOLDS_PATH = CONFIG_DIR / "advisory_thresholds.json"
MPC_SERVER_PATH = PROJECT_ROOT / "backend" / "mcp_server" / "kaoyan_mcp.py"
PLUGIN_DIR = PROJECT_ROOT / "zcode-plugin"
FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"


def get_data_root() -> Path:
    """返回当前数据根目录（可由 KAOYAN_DATA_ROOT 覆写，测试用 tmp_path）。"""
    raw = os.environ.get("KAOYAN_DATA_ROOT", "").strip()
    root = Path(raw) if raw else PROJECT_ROOT / "data"
    return root.resolve()


def app_db_path(data_root: Path | None = None) -> Path:
    root = data_root or get_data_root()
    return root / "app_state.sqlite"


def public_kb_dir(data_root: Path | None = None) -> Path:
    root = data_root or get_data_root()
    return root / "public_kb"


def personal_kb_dir(user_id: str, data_root: Path | None = None) -> Path:
    root = data_root or get_data_root()
    return root / "users" / validate_user_id(user_id) / "personal_kb"


def public_ukb_db(data_root: Path | None = None) -> Path:
    return public_kb_dir(data_root) / "ukb.sqlite"


def personal_ukb_db(user_id: str, data_root: Path | None = None) -> Path:
    return personal_kb_dir(user_id, data_root) / "ukb.sqlite"


def zcode_runs_root(data_root: Path | None = None) -> Path:
    raw = os.environ.get("ZCODE_DATA_ROOT", "").strip()
    if raw:
        p = Path(raw)
        if not p.is_absolute():
            p = (data_root or get_data_root()) / p
        return p.resolve()
    return (data_root or get_data_root()) / "zcode_runs"
