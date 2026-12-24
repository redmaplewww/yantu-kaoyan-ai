"""Foreground ZCode session detector: UI workspace -> LevelDB/DB last session -> project root."""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any

from . import zcode_leveldb, zcode_meta
from .corner_hud_win32 import inspect_foreground_window
from .store import baseline_exists

TTL_SECONDS = 0.25
_CACHE: dict[str, Any] = {"at": 0.0, "value": None}


def _norm(raw: str) -> str:
    text = str(raw or "").strip()
    return os.path.normcase(os.path.normpath(text)) if text else ""


def _valid_roots(registered_projects: Any) -> list[str]:
    roots: list[str] = []
    for item in registered_projects or []:
        if not isinstance(item, dict):
            continue
        root = str(item.get("project_root") or "").strip()
        if not root:
            continue
        if "baseline_exists" in item:
            if not item.get("baseline_exists"):
                continue
        elif not baseline_exists(Path(root)):
            continue
        roots.append(root)
    return roots


def _match_project(workspace: str, roots: list[str]) -> str:
    """Exact normcase root first, then the longest ancestor prefix."""
    target = _norm(workspace)
    if not target:
        return ""
    for root in roots:
        if _norm(root) == target:
            return root
    best, best_len = "", -1
    for root in roots:
        norm_root = _norm(root)
        if norm_root and (target == norm_root or target.startswith(norm_root + os.sep)) and len(norm_root) > best_len:
            best, best_len = root, len(norm_root)
    return best


def _compute_active(registered_projects: Any, fg_info: dict[str, Any] | None = None) -> dict[str, Any] | None:
    fg = fg_info if isinstance(fg_info, dict) else inspect_foreground_window()
    if "zcode" not in str((fg or {}).get("process_name") or "").lower():
        return None
    ui_state = zcode_meta.read_ui_state()
    workspace = str(ui_state.get("workspace_path") or "").strip()
    if not workspace:
        return None
    roots = _valid_roots(registered_projects)
    root = _match_project(workspace, roots)
    if not root:
        return None
    session_id = zcode_leveldb.read_last_session(workspace)
    source = "ui"
    if not session_id:
        session_id = zcode_meta.latest_session_in_workspace(workspace)
        source = "db"
    if not session_id:
        return None
    meta = zcode_meta.read_session_meta(session_id)
    directory = str(meta.get("directory") or "").strip()
    if directory:
        other = _match_project(directory, roots)
        if other and _norm(other) != _norm(root):
            root, workspace = other, directory
    return {
        "project_root": str(Path(root).resolve()),
        "session_id": session_id,
        "title": str(meta.get("title") or ""),
        "workspace": workspace,
        "source": source,
    }


def read_active_session(registered_projects: Any) -> dict[str, Any] | None:
    """Return the ZCode session in front, or None; cheap foreground gate + 250ms positive TTL."""
    try:
        foreground = inspect_foreground_window()
    except Exception:
        return None
    if "zcode" not in str((foreground or {}).get("process_name") or "").lower():
        return None
    now = time.monotonic()
    cached = _CACHE.get("value")
    if cached is not None and now - float(_CACHE.get("at") or 0.0) < TTL_SECONDS:
        return cached
    try:
        active = _compute_active(registered_projects, foreground)
    except Exception:
        active = None
    if active is not None:
        _CACHE["at"], _CACHE["value"] = now, active
    return active


def probe_zcode_status(registered_projects: Any) -> dict[str, Any]:
    """Diagnostics for ``zcode-doctor``: every layer's raw observation plus collected errors."""
    errors: list[str] = []
    foreground: dict[str, Any] = {}
    ui_state: dict[str, Any] = {}
    leveldb_session = db_session = matched = ""
    try:
        foreground = inspect_foreground_window()
    except Exception as exc:
        errors.append(f"foreground: {exc}")
    try:
        ui_state = zcode_meta.read_ui_state()
    except Exception as exc:
        errors.append(f"ui_state: {exc}")
    ui_public = {key: ui_state.get(key) for key in ("workspace_path", "tab_index")} if isinstance(ui_state, dict) else {}
    workspace = str(ui_state.get("workspace_path") or "").strip()
    if workspace:
        try:
            leveldb_session = zcode_leveldb.read_last_session(workspace)
        except Exception as exc:
            errors.append(f"leveldb: {exc}")
        try:
            db_session = zcode_meta.latest_session_in_workspace(workspace)
        except Exception as exc:
            errors.append(f"db: {exc}")
    try:
        matched = _match_project(workspace, _valid_roots(registered_projects))
    except Exception as exc:
        errors.append(f"projects: {exc}")
    active = None
    if "zcode" in str((foreground or {}).get("process_name") or "").lower():
        try:
            active = _compute_active(registered_projects, foreground)
        except Exception as exc:
            errors.append(f"active: {exc}")
    return {
        "foreground": foreground,
        "ui_state": ui_public,
        "leveldb_session": leveldb_session,
        "db_session": db_session,
        "matched_project": matched,
        "active": active,
        "errors": errors,
    }


def clear_cache() -> None:
    _CACHE["at"], _CACHE["value"] = 0.0, None
