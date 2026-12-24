"""Read-only Antigravity click-to-session watcher (annotations/*.pbtxt + conversation_summaries.db).

BND-002: the AGY profile is read-only — SQLite opens with ``?mode=ro`` + ``PRAGMA query_only=ON``.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import time
import urllib.parse
from pathlib import Path
from typing import Any

from .corner_hud_win32 import inspect_foreground_window
from .store import baseline_exists

TTL_SECONDS = 0.25
_CACHE: dict[str, Any] = {"at": 0.0, "value": None}
_TIME_RE = re.compile(rb"last_user_view_time\s*:\s*\{\s*seconds\s*:\s*(\d+)\s*(?:nanos\s*:\s*(\d+)\s*)?\}")
_TITLE_RE = re.compile(rb'title\s*:\s*"((?:[^"\\]|\\.)*)"', re.S)
_ESC_RE = re.compile(rb"\\(?:([0-7]{1,3})|(.))", re.S)
_ESCAPES = {ord("a"): 7, ord("b"): 8, ord("f"): 12, ord("n"): 10, ord("r"): 13, ord("t"): 9, ord("v"): 11, ord('"'): 34, ord("'"): 39, ord("\\"): 92}
_DB_COLUMNS = ("conversation_id", "title", "workspace_uris", "status", "parent_conversation_id", "last_modified_time")


def agy_data_dir() -> Path:
    """ANCHORLINE_AGY_DATA_DIR override first (tests), then the real Antigravity profile."""
    raw = os.environ.get("ANCHORLINE_AGY_DATA_DIR", "").strip()
    if not raw:
        return Path.home() / ".gemini" / "antigravity"
    try:
        return Path(raw).expanduser().resolve()
    except (OSError, ValueError):
        return Path(raw).expanduser()


def _norm(raw: Any) -> str:
    text = str(raw or "").strip()
    return os.path.normcase(os.path.normpath(text)) if text else ""


def _decode_proto(raw: bytes) -> str:
    """Decode a protobuf text string body: raw UTF-8 plus ``\\NNN`` octal / escape sequences."""
    def repl(match: re.Match[bytes]) -> bytes:
        octal, char = match.group(1), match.group(2)
        return bytes([int(octal, 8) & 0xFF]) if octal else bytes([_ESCAPES.get(char[0], char[0])])
    return _ESC_RE.sub(repl, raw).decode("utf-8", errors="replace").strip()


def _annotation_files(limit: int = 8) -> list[tuple[int, Path]]:
    """Newest ``*.pbtxt`` by mtime_ns, capped at ``limit`` (cheap <1ms scandir)."""
    rows: list[tuple[int, Path]] = []
    try:
        with os.scandir(agy_data_dir() / "annotations") as entries:
            for entry in entries:
                if not entry.name.endswith(".pbtxt"):
                    continue
                try:
                    if entry.is_file():
                        rows.append((entry.stat().st_mtime_ns, Path(entry.path)))
                except OSError:
                    continue
    except OSError:
        return []
    rows.sort(key=lambda row: row[0], reverse=True)
    return rows[:limit]


def _read_annotation(path: Path, mtime_ns: int) -> tuple[str, str, int]:
    try:
        payload = path.read_bytes()
    except OSError:
        return path.stem, "", int(mtime_ns)
    stamp = _TIME_RE.search(payload)
    view_ns = int(stamp.group(1)) * 1_000_000_000 + int(stamp.group(2) or 0) if stamp else int(mtime_ns)
    title = _TITLE_RE.search(payload)
    return path.stem, _decode_proto(title.group(1)) if title else "", view_ns


def _latest_annotation() -> dict[str, Any] | None:
    """The conversation clicked most recently: (view_seconds, view_nanos, mtime_ns) descending."""
    rows = []
    for mtime_ns, path in _annotation_files():
        conversation_id, title, view_ns = _read_annotation(path, mtime_ns)
        rows.append((view_ns, int(mtime_ns), conversation_id, title))
    if not rows:
        return None
    view_ns, _mtime_ns, conversation_id, title = max(rows, key=lambda row: (row[0], row[1]))
    return {"conversation_id": conversation_id, "title": title, "view_time_ns": view_ns}


def _db_row(conversation_id: str) -> dict[str, Any]:
    db = agy_data_dir() / "conversation_summaries.db"
    if not conversation_id or not db.is_file():
        return {}
    try:
        connection = sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True, timeout=0.3)
    except sqlite3.Error:
        return {}
    try:
        connection.execute("PRAGMA query_only=ON")
        cursor = connection.execute(
            "SELECT conversation_id, title, workspace_uris, status, parent_conversation_id, "
            "last_modified_time FROM conversation_summaries WHERE conversation_id = ?", (str(conversation_id),))
        row = cursor.fetchone()
        return dict(zip(_DB_COLUMNS, row)) if row else {}
    except sqlite3.Error:
        return {}
    finally:
        connection.close()


def _annotation_title(conversation_id: str) -> str:
    direct = agy_data_dir() / "annotations" / f"{conversation_id}.pbtxt"
    if direct.is_file():
        try: return _read_annotation(direct, direct.stat().st_mtime_ns)[1]
        except OSError: pass
    return next((_read_annotation(p, mt)[1] for mt, p in _annotation_files() if p.stem == conversation_id), "")


def _workspace_paths(raw: Any) -> list[str]:
    """Decode ``workspace_uris`` (JSON array or one ``file:///f%3A/...`` URI) into local paths."""
    items: Any = raw
    if isinstance(raw, str):
        text = raw.strip()
        try:
            parsed = json.loads(text)
            items = parsed if isinstance(parsed, list) else [text]
        except json.JSONDecodeError:
            items = [text] if text else []
    paths: list[str] = []
    for item in items if isinstance(items, list) else []:
        text = str(item or "").strip()
        if not text:
            continue
        if text.startswith("file:"):
            text = urllib.parse.unquote(text[5:]).lstrip("/")
            if len(text) > 1 and text[0].islower() and text[1] == ":":
                text = text[0].upper() + text[1:]
        paths.append(os.path.normpath(text))
    return paths


def read_agy_session_meta(conversation_id: str) -> dict[str, Any]:
    """Read-only conversation metadata with subagent -> root collapse (max 8 hops)."""
    cid = str(conversation_id or "").strip()
    empty = {"root_id": cid, "title": "", "workspace_uris": [], "workspace": "", "status": "",
             "parent_conversation_id": "", "last_modified_time": 0}
    row = _db_row(cid)
    if not row:
        empty["title"] = _annotation_title(cid)
        return empty
    root_id, root_row, parent = cid, row, str(row.get("parent_conversation_id") or "").strip()
    for _ in range(8):
        if not parent or parent == root_id:
            break
        parent_row = _db_row(parent)
        root_id, parent = parent, str(parent_row.get("parent_conversation_id") or "").strip()
        if not parent_row:
            break
        root_row = parent_row
    title = str(row.get("title") or "").strip()
    if root_id != cid:
        title = title or str((root_row or {}).get("title") or "").strip()
    title = title or _annotation_title(root_id)
    workspaces = _workspace_paths(row.get("workspace_uris")) or _workspace_paths((root_row or {}).get("workspace_uris"))
    return {"root_id": root_id, "title": title, "workspace_uris": workspaces,
            "workspace": workspaces[0] if workspaces else "", "status": str(row.get("status") or ""),
            "parent_conversation_id": str(row.get("parent_conversation_id") or ""),
            "last_modified_time": row.get("last_modified_time") or 0}


def _registered_roots(registered_projects: Any) -> list[str]:
    roots: list[str] = []
    for item in registered_projects or []:
        if not isinstance(item, dict):
            continue
        root = str(item.get("project_root") or "").strip()
        if root and item.get("baseline_exists", baseline_exists(root)):
            roots.append(root)
    return roots


def _is_under(child: Any, parent: Any) -> bool:
    child_key, parent_key = _norm(child), _norm(parent)
    return bool(child_key and parent_key and (child_key == parent_key or child_key.startswith(parent_key + os.sep)))


def _tracks_has(child_root: str, conversation_id: str) -> bool:
    try:
        data = json.loads((Path(child_root) / ".anchorline" / "session_tracks.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    sessions = data.get("sessions") if isinstance(data, dict) else {}
    return isinstance(sessions, dict) and str(conversation_id) in sessions


def _title_hit(child: str, project_name: str, folded: str) -> bool:
    for raw in (Path(child).name, project_name):
        key = re.sub(r"[-_]+", " ", str(raw or "").casefold()).strip()
        if key and (key in folded or (len(folded) >= 4 and folded in key) or any(len(t) >= 4 and t in folded for t in key.split())):
            return True
    return False


def _match_project(workspaces: Any, registered_projects: Any, conversation_id: str = "", title: str = "") -> str:
    """Tier 1 exact root -> Tier 2 ancestor -> Tier 3 parent-dir workspace -> Tier 4 self-baseline."""
    roots = _registered_roots(registered_projects)
    names = {_norm(item.get("project_root")): str(item.get("project_name") or "") for item in (registered_projects or []) if isinstance(item, dict)}
    candidates = [str(ws) for ws in (workspaces or []) if str(ws or "").strip()]
    for ws in candidates:
        for root in roots:
            if _norm(root) == _norm(ws): return root
    best, best_len = "", -1
    for ws in candidates:
        for root in roots:
            if _is_under(ws, root) and len(_norm(root)) > best_len: best, best_len = root, len(_norm(root))
    if best: return best
    for ws in candidates:
        children = [root for root in roots if not _is_under(ws, root) and _is_under(root, ws)]
        if not children: continue
        for child in children:
            if conversation_id and _tracks_has(child, conversation_id): return child
        if len(children) == 1: return children[0]
        folded = re.sub(r"[-_]+", " ", str(title or "").casefold()).strip()
        if folded:
            named = [child for child in children if _title_hit(child, names.get(_norm(child), ""), folded)]
            if named: return max(named, key=lambda child: len(Path(child).name))
    return next((ws for ws in candidates if baseline_exists(ws)), "")


def _compute_active(registered_projects: Any, fg_info: dict[str, Any] | None = None) -> dict[str, Any] | None:
    fg = fg_info if isinstance(fg_info, dict) else inspect_foreground_window()
    if "antigravity" not in str((fg or {}).get("process_name") or "").lower():
        return None
    hit = _latest_annotation()
    if not hit:
        return None
    conversation_id = str(hit.get("conversation_id") or "")
    if not conversation_id:
        return None
    meta = read_agy_session_meta(conversation_id)
    workspaces = list(meta.get("workspace_uris") or [])
    title = str(meta.get("title") or hit.get("title") or "")
    root = _match_project(workspaces, registered_projects, conversation_id, title)
    if not root:
        return None
    return {"project_root": str(Path(root).resolve()), "session_id": str(meta.get("root_id") or conversation_id),
            "title": title, "workspace": workspaces[0] if workspaces else "",
            "view_time_ns": int(hit.get("view_time_ns") or 0), "source": "annotations+db"}


def read_active_session(registered_projects: Any, fg_info: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """Return the AGY conversation the user just clicked, or None; foreground gate + 250ms TTL."""
    if fg_info is None:
        try:
            fg_info = inspect_foreground_window()
        except Exception:
            return None
    if "antigravity" not in str((fg_info or {}).get("process_name") or "").lower():
        return None
    now = time.monotonic()
    cached = _CACHE.get("value")
    if cached is not None and now - float(_CACHE.get("at") or 0.0) < TTL_SECONDS:
        return cached
    try:
        active = _compute_active(registered_projects, fg_info)
    except Exception:
        active = None
    if active is not None:
        _CACHE["at"], _CACHE["value"] = now, active
    return active


def probe_agy_status(registered_projects: Any) -> dict[str, Any]:
    """Diagnostics: raw annotations/DB observations plus collected errors."""
    errors: list[str] = []

    def safe(label: str, call) -> Any:
        try:
            return call()
        except Exception as exc:
            errors.append(f"{label}: {exc}")
            return None

    foreground = safe("foreground", inspect_foreground_window) or {}
    latest = safe("annotations", _latest_annotation) or {}
    conversation_id = str(latest.get("conversation_id") or "")
    meta = safe("db", lambda: read_agy_session_meta(conversation_id)) or {} if conversation_id else {}
    matched = safe("projects", lambda: _match_project(meta.get("workspace_uris") or [], registered_projects,
                                                      conversation_id, str(meta.get("title") or ""))) or ""
    return {"agy_data_dir": str(agy_data_dir()), "foreground": foreground, "latest_annotation": latest,
            "session_meta": meta, "matched_project": matched, "errors": errors}


def clear_cache() -> None:
    _CACHE["at"], _CACHE["value"] = 0.0, None
