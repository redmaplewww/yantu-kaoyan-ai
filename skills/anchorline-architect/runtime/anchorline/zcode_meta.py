"""Read-only ZCode metadata: session rows, UI v2 state and AGY-shaped conversation meta."""

from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path
from typing import Any

MAX_PARENT_HOPS = 8
EMPTY_SESSION_META: dict[str, Any] = {
    "session_id": "",
    "root_id": "",
    "title": "",
    "directory": "",
    "parent_id": "",
    "updated_at": "",
    "alive": False,
}


def zcode_db_path() -> Path:
    """ZCode CLI sqlite path; ANCHORLINE_ZCODE_DB overrides (tests MUST point it at a temp copy)."""
    raw = os.environ.get("ANCHORLINE_ZCODE_DB", "").strip()
    return Path(raw).expanduser() if raw else Path.home() / ".zcode" / "cli" / "db" / "db.sqlite"


def zcode_v2_dir() -> Path:
    """ZCode desktop UI state dir; ANCHORLINE_ZCODE_V2_DIR overrides."""
    raw = os.environ.get("ANCHORLINE_ZCODE_V2_DIR", "").strip()
    return Path(raw).expanduser() if raw else Path.home() / ".zcode" / "v2"


def _norm_path(raw: str) -> str:
    text = str(raw or "").strip()
    return os.path.normcase(os.path.normpath(text)) if text else ""


def _connect() -> sqlite3.Connection | None:
    """Open the ZCode DB strictly read-only (URI ro + query_only); None on any failure."""
    path = zcode_db_path()
    try:
        if not path.is_file():
            return None
        connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=0.3)
        connection.execute("PRAGMA query_only=ON")
        return connection
    except (sqlite3.Error, OSError, ValueError):
        return None


def _fetch_row(connection: sqlite3.Connection, session_id: str) -> dict[str, Any] | None:
    try:
        row = connection.execute(
            "select id, parent_id, title, directory, time_updated, time_deleted "
            "from session where id = ?",
            (session_id,),
        ).fetchone()
    except sqlite3.Error:
        return None
    if not row:
        return None
    return {
        "session_id": str(row[0] or ""),
        "parent_id": str(row[1] or ""),
        "title": str(row[2] or ""),
        "directory": str(row[3] or ""),
        "updated_at": str(row[4] or ""),
        "time_deleted": row[5],
    }


def read_session_meta(session_id: str) -> dict[str, Any]:
    """Resolve child -> root session (max 8 hops), preferring root title/directory."""
    sid = str(session_id or "").strip()
    meta = dict(EMPTY_SESSION_META)
    meta["session_id"] = meta["root_id"] = sid
    if not sid:
        return meta
    connection = _connect()
    if connection is None:
        return meta
    try:
        chain: list[dict[str, Any]] = []
        current, seen = sid, set()
        for _ in range(MAX_PARENT_HOPS + 1):
            if not current or current in seen:
                break
            seen.add(current)
            row = _fetch_row(connection, current)
            if row is None:
                break
            chain.append(row)
            current = row["parent_id"]
        if not chain:
            return meta
        head, root = chain[0], chain[-1]
        title = next((row["title"] for row in reversed(chain) if row["title"]), "")
        directory = next((row["directory"] for row in reversed(chain) if row["directory"]), "")
        return {
            "session_id": sid,
            "root_id": root["session_id"] or sid,
            "title": title,
            "directory": directory,
            "parent_id": head["parent_id"],
            "updated_at": head["updated_at"],
            "alive": not head["time_deleted"],
        }
    except (sqlite3.Error, OSError, ValueError):
        return meta
    finally:
        try:
            connection.close()
        except (sqlite3.Error, OSError):
            pass


def latest_session_in_workspace(workspace_path: str) -> str:
    """Newest top-level session living in ``workspace_path`` (exact SQL, then normcase scan)."""
    raw = str(workspace_path or "").strip()
    target = _norm_path(raw)
    if not raw or not target:
        return ""
    connection = _connect()
    if connection is None:
        return ""
    try:
        try:
            row = connection.execute(
                "select id from session where time_deleted is null and parent_id is null "
                "and directory = ? order by time_updated desc limit 1",
                (raw,),
            ).fetchone()
            if row and row[0]:
                return str(row[0])
        except sqlite3.Error:
            pass
        try:
            rows = connection.execute(
                "select id, directory from session where time_deleted is null and parent_id is null "
                "order by time_updated desc limit 300"
            ).fetchall()
        except sqlite3.Error:
            return ""
        for row in rows:
            if row[1] and _norm_path(str(row[1])) == target:
                return str(row[0] or "")
        return ""
    except (sqlite3.Error, OSError, ValueError):
        return ""
    finally:
        try:
            connection.close()
        except (sqlite3.Error, OSError):
            pass


def read_ui_state() -> dict[str, Any]:
    """Parse ``<v2>/setting.json`` -> workspace_path/tab_index/raw; broken JSON yields blanks."""
    state: dict[str, Any] = {"workspace_path": "", "tab_index": 0, "raw": {}}
    path = zcode_v2_dir() / "setting.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return state
    if not isinstance(data, dict):
        return state
    last = data.get("lastActiveWorkspace") if isinstance(data.get("lastActiveWorkspace"), dict) else {}
    state["workspace_path"] = str(last.get("workspacePath") or "").strip()
    try:
        state["tab_index"] = int(data.get("lastActiveTabIndex", 0) or 0)
    except (TypeError, ValueError):
        state["tab_index"] = 0
    state["raw"] = data
    return state


def resolve_zcode_conversation_meta(session_id: str) -> dict[str, Any]:
    """AGY-compatible minimal meta so existing hook helpers can consume it unchanged."""
    meta = read_session_meta(session_id)
    return {
        "root_id": str(meta.get("root_id") or str(session_id or "")),
        "title": str(meta.get("title") or ""),
        "run_state": "",
        "sibling_conversations": [],
        "sibling_Conversations": [],
    }


def probe_db() -> dict[str, Any]:
    """Doctor helper: {'ok','path','sessions','detail'} without ever raising."""
    path = zcode_db_path()
    connection = _connect()
    if connection is None:
        return {"ok": False, "path": path.as_posix(), "sessions": 0, "detail": "无法以只读方式打开 ZCode 数据库"}
    try:
        sessions = int(connection.execute("select count(*) from session").fetchone()[0])
    except (sqlite3.Error, TypeError, IndexError, ValueError):
        return {"ok": False, "path": path.as_posix(), "sessions": 0, "detail": "session 表不可查询"}
    finally:
        try:
            connection.close()
        except (sqlite3.Error, OSError):
            pass
    return {"ok": True, "path": path.as_posix(), "sessions": sessions, "detail": f"{sessions} 个会话"}
