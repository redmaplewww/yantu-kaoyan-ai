"""Shared HUD/session state IO and multi-session workspace ledger primitives."""
from __future__ import annotations
import hashlib
import json
import os
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable
from .schema import dir_matches_sandbox, normalize_rel_path, path_matches_pattern, utc_now_iso
from .store import guard_repo_wide_focus, resolve_plugin_data_dir
SESSION_TRACKS_FILE = "session_tracks.json"
HUD_PREFS_FILE, HUD_COMMAND_FILE, ACTIVE_WORKSPACE_FILE = "hud_prefs.json", "hud_command.json", "active_workspace.json"
DEFAULT_HUD_PREFS: dict[str, Any] = {
    "prefs_version": 2,
    "visibility_mode": "smart",
    "view_mode": "m",
    "zoom_pct": 100,
    "screen_name": "",
    "margin_right": 20,
    "margin_bottom": 22,
    "x": None,
    "y": None,
    "docked": False,
    "follow_session": True,
    "selected_session_id": "",
    "selected_session_by_project": {},
    "theme": "dark",
}
_SKIP_DIRS = {
    ".git", ".anchorline", ".agents", ".project-to-act", "__pycache__", ".pytest_cache",
    ".mypy_cache", ".ruff_cache", "node_modules", ".venv", "venv", "dist", "build",
}
_SKIP_FILES = {"AGENTS.md", "CLAUDE.md"}; _BINARY_SUFFIXES = (
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".zip", ".tar", ".gz", ".7z",
    ".exe", ".dll", ".so", ".dylib", ".pyd", ".woff", ".woff2", ".ttf", ".db", ".sqlite",
    ".sqlite3", ".pt", ".onnx", ".bin", ".mp4", ".mp3", ".pyc", ".pyo",
)
_MAX_FILE_BYTES = 512 * 1024
EMPTY_FOCUS = {"active_node_ids": [], "active_summary": "", "editing_scope_paths": [], "immediate_next": []}
def plugin_path(name: str) -> Path:
    return resolve_plugin_data_dir() / name
def hud_prefs_path() -> Path:
    return plugin_path(HUD_PREFS_FILE)
def hud_command_path() -> Path:
    return plugin_path(HUD_COMMAND_FILE)
def active_workspace_path() -> Path:
    return plugin_path(ACTIVE_WORKSPACE_FILE)
def read_json(path: Path) -> dict[str, Any]:
    try:
        if not path.is_file():
            return {}
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}
def write_json_atomic(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        for attempt in range(6):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:
                if attempt == 5:
                    raise
                time.sleep(0.03 * (attempt + 1))
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
def read_active_workspace(host: str = "") -> dict[str, Any]:
    data = read_json(active_workspace_path())
    if not host:
        return data
    hosts = data.get("hosts") if isinstance(data.get("hosts"), dict) else {}
    record = hosts.get(str(host))
    return record if isinstance(record, dict) else (data if not hosts and str(data.get("host") or "") in ("", str(host)) else {})
def norm_root(value: Any) -> str:
    raw = str(value or "").strip()
    if not raw:
        return ""
    try:
        return os.path.normcase(str(Path(raw).resolve()))
    except (OSError, ValueError):
        return os.path.normcase(raw)
def latest_ide_host(data: dict[str, Any] | None = None) -> str:
    """Most recently updated real IDE host (antigravity/zcode) from active_workspace hosts."""
    payload = data if isinstance(data, dict) else read_json(active_workspace_path())
    hosts = payload.get("hosts") if isinstance(payload.get("hosts"), dict) else {}
    best, stamp = "", ""
    for name in ("antigravity", "zcode"):
        record = hosts.get(name) if isinstance(hosts.get(name), dict) else {}
        if record.get("updated_at") and str(record["updated_at"]) > stamp:
            best, stamp = name, str(record["updated_at"])
    return best
def write_active_workspace(
    project_root: str | Path,
    has_baseline: bool = True,
    active_session_id: str = "",
    session_title: str = "",
    host: str = "",
) -> dict[str, Any]:
    raw = str(project_root or "").strip(); root = str(Path(raw).resolve()) if raw else ""
    previous = read_active_workspace(); same_root = bool(root) and str(previous.get("project_root", "")) == root
    data = dict(previous); data.update(project_root=root, has_baseline=bool(has_baseline), updated_at=utc_now_iso())
    carried = bool(root) and has_baseline and same_root and not active_session_id
    data["active_session_id"] = str(previous.get("active_session_id", "")) if carried else str(active_session_id or "")
    data["session_title"] = str(previous.get("session_title", "")) if carried else str(session_title or "")
    if not root or not has_baseline:
        data["active_session_id"], data["session_title"] = "", ""
    if host:
        hosts = dict(previous.get("hosts") or {}) if isinstance(previous.get("hosts"), dict) else {}
        prior = hosts.get(str(host)) if isinstance(hosts.get(str(host)), dict) else {}
        carried = bool(root) and has_baseline and str(prior.get("project_root", "")) == root
        hosts[str(host)] = {
            "project_root": root, "has_baseline": bool(has_baseline),
            "active_session_id": str(prior.get("active_session_id", "")) if carried and not active_session_id else str(active_session_id or ""),
            "session_title": str(prior.get("session_title", "")) if carried and not active_session_id else str(session_title or ""),
            "updated_at": utc_now_iso(), "host": str(host),
        }
        data["hosts"], data["host"] = hosts, str(host)
    write_json_atomic(active_workspace_path(), data)
    return data
def load_hud_prefs() -> dict[str, Any]:
    prefs = dict(DEFAULT_HUD_PREFS)
    prefs.update(read_json(hud_prefs_path()))
    try:
        version = int(prefs.get("prefs_version", 1) or 1)
    except (TypeError, ValueError):
        version = 1
    if version < 2:
        if str(prefs.get("view_mode", "")).lower() == "pill":
            prefs["view_mode"] = "m"
        prefs["prefs_version"] = 2
    return prefs
def save_hud_prefs(patch: dict[str, Any]) -> dict[str, Any]:
    prefs = load_hud_prefs()
    prefs.update({key: value for key, value in (patch or {}).items() if key in DEFAULT_HUD_PREFS})
    prefs["prefs_version"] = 2
    prefs["updated_at"] = utc_now_iso()
    write_json_atomic(hud_prefs_path(), prefs)
    return prefs
def send_hud_command(action: str, **kwargs: Any) -> dict[str, Any]:
    previous = read_json(hud_command_path())
    payload: dict[str, Any] = {
        "action": str(action),
        "seq": int(previous.get("seq", 0) or 0) + 1,
        "issued_at": utc_now_iso(),
    }
    payload.update(kwargs)
    write_json_atomic(hud_command_path(), payload)
    return payload
def session_tracks_path(project_root: str | Path) -> Path:
    raw = str(project_root or "").strip()
    return Path(raw).resolve() / ".anchorline" / SESSION_TRACKS_FILE if raw else Path()
def read_session_tracks(project_root: str | Path) -> dict[str, Any]:
    data = read_json(session_tracks_path(project_root))
    if not isinstance(data.get("sessions"), dict):
        data["sessions"] = {}
    if not isinstance(data.get("baseline_snapshot"), dict):
        data["baseline_snapshot"] = {}
    return data
@contextmanager
def tracks_lock(root: Path):
    lock = root / ".anchorline" / "session_tracks.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    deadline, fd = time.monotonic() + 5.0, None
    while True:
        try:
            fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, f"{os.getpid()} {time.time()}".encode("ascii"))
            break
        except FileExistsError:
            try:
                if time.time() - lock.stat().st_mtime > 30:
                    lock.unlink(missing_ok=True)
                    continue
            except OSError:
                pass
            if time.monotonic() >= deadline:
                break
            time.sleep(0.05)
    try:
        yield
    finally:
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
        try:
            lock.unlink(missing_ok=True)
        except OSError:
            pass
def sandbox_whitelist(root: Path) -> list[str]:
    try:
        state = json.loads((root / ".anchorline" / "baseline.json").read_text(encoding="utf-8"))
        raw = (state.get("meta") or {}).get("sandbox_whitelist")
        return [str(x) for x in raw] if isinstance(raw, list) else []
    except (OSError, json.JSONDecodeError):
        return []
def _trim_stat_cache(stat_cache: dict[str, Any], snapshot: dict[str, Any]) -> None:
    """Prune vanished paths; never persist a cache for trees above 5000 files."""
    if len(snapshot) > 5000:
        stat_cache.clear(); return
    for rel in [key for key in stat_cache if key not in snapshot]:
        stat_cache.pop(rel, None)
def snapshot_workspace_files(project_root: str | Path, whitelist: Iterable[str] | None = None,
                             stat_cache: dict[str, Any] | None = None) -> dict[str, dict[str, Any]]:
    """Pruned {rel_path: {sha12, lines}} fingerprint with an optional (mtime_ns, size) shortcut.
    A supplied ``stat_cache`` reuses unchanged rows and is trimmed to surviving files afterwards.
    """
    raw = str(project_root or "").strip()
    if not raw:
        return {}
    root = Path(raw).resolve()
    patterns = [str(p) for p in whitelist or [] if str(p).strip()]
    cache = stat_cache if isinstance(stat_cache, dict) else None
    snapshot: dict[str, dict[str, Any]] = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in _SKIP_DIRS and not d.endswith(".egg-info") and not dir_matches_sandbox(normalize_rel_path(str((Path(dirpath) / d).relative_to(root))), patterns))
        for filename in sorted(filenames):
            path = Path(dirpath) / filename
            rel = normalize_rel_path(str(path.relative_to(root)))
            if not rel or rel in _SKIP_FILES or any(rel.startswith(prefix + "/") for prefix in _SKIP_DIRS):
                continue
            if patterns and any(path_matches_pattern(rel, pat) for pat in patterns):
                continue
            if rel.lower().endswith(_BINARY_SUFFIXES):
                continue
            try:
                if not path.is_file():
                    continue
                stat = path.stat()
                if stat.st_size > _MAX_FILE_BYTES:
                    continue
                cached = cache.get(rel) if cache is not None else None
                if isinstance(cached, dict) and cached.get("mtime_ns") == stat.st_mtime_ns and cached.get("size") == stat.st_size:
                    snapshot[rel] = {"sha": str(cached.get("sha", "")), "lines": int(cached.get("lines", 0) or 0)}
                    continue
                payload = path.read_bytes()
            except OSError:
                continue
            if b"\x00" in payload[:4096]:
                continue
            entry = {"sha": hashlib.sha256(payload).hexdigest()[:12], "lines": len(payload.decode("utf-8", errors="replace").splitlines())}
            snapshot[rel] = entry
            if cache is not None:
                cache[rel] = {"mtime_ns": stat.st_mtime_ns, "size": stat.st_size, "sha": entry["sha"], "lines": entry["lines"]}
    if cache is not None:
        _trim_stat_cache(cache, snapshot)
    return snapshot
workspace_fingerprint = snapshot_workspace_files
def diff_snapshots(old: dict[str, Any], new: dict[str, Any], baseline: dict[str, Any], updated_at: str = "") -> dict[str, dict[str, Any]]:
    now = updated_at or utc_now_iso()
    changes: dict[str, dict[str, Any]] = {}
    for path in sorted(set(old) | set(new)):
        before, after = old.get(path), new.get(path)
        if before is None and after is not None:
            status = "M" if path in baseline else "A"
            additions, deletions = int(after.get("lines", 0) or 0), 0
        elif after is None and before is not None:
            status, additions, deletions = "D", 0, int(before.get("lines", 0) or 0)
        elif str((before or {}).get("sha", "")) != str((after or {}).get("sha", "")):
            status = "M"
            additions = max(0, int((after or {}).get("lines", 0) or 0) - int((before or {}).get("lines", 0) or 0))
            deletions = max(0, int((before or {}).get("lines", 0) or 0) - int((after or {}).get("lines", 0) or 0))
        else:
            continue
        changes[path] = {
            "path": path, "status": status, "additions": additions, "deletions": deletions,
            "updated_at": now, "sha": str((after or {}).get("sha", "")),
        }
    return changes
def normalize_focus(focus: dict[str, Any] | None) -> dict[str, Any]:
    data = focus if isinstance(focus, dict) else {}
    next_dir = data.get("next_direction") if isinstance(data.get("next_direction"), dict) else {}
    return {
        "active_node_ids": [str(x) for x in data.get("active_node_ids") or []],
        "active_summary": str(data.get("active_summary") or ""),
        "editing_scope_paths": [str(x) for x in data.get("editing_scope_paths") or []],
        "immediate_next": [str(x) for x in (data.get("immediate_next") or next_dir.get("immediate_next") or [])],
    }
def ensure_session(tracks: dict[str, Any], session_id: str, title: str = "") -> dict[str, Any]:
    sessions = tracks.setdefault("sessions", {})
    session = sessions.get(session_id)
    if not isinstance(session, dict):
        session = {}
        sessions[session_id] = session
    session.setdefault("session_id", session_id)
    session.setdefault("short_id", session_id[:6] if not session_id.startswith("__") else session_id.strip("_")[:6].upper())
    session.setdefault("title", title or session["short_id"])
    session.setdefault("updated_at", utc_now_iso())
    session.setdefault("run_state", "idle")
    if not isinstance(session.get("focus"), dict):
        session["focus"] = dict(EMPTY_FOCUS)
    if not isinstance(session.get("pre_turn_snapshot"), dict):
        session["pre_turn_snapshot"] = {}
    if not isinstance(session.get("changed_files"), dict):
        session["changed_files"] = {}
    if title:
        session["title"] = title
    return session
def record_session_focus(project_root: str | Path, session_id: str, focus_dict: dict[str, Any],
                         *, allow_repo_wide: bool = False) -> None:
    root = Path(project_root).resolve()
    sid = str(session_id or "").strip() or os.environ.get("ANTIGRAVITY_CONVERSATION_ID", "").strip()
    if not sid:
        return
    focus_obj = normalize_focus(focus_dict)
    guard_repo_wide_focus(focus_obj.get("editing_scope_paths"), allow_repo_wide=allow_repo_wide)
    with tracks_lock(root):
        tracks = read_session_tracks(root)
        if not tracks.get("baseline_snapshot"):
            tracks["baseline_snapshot"] = snapshot_workspace_files(root, sandbox_whitelist(root))
        session = ensure_session(tracks, sid)
        session["focus"] = focus_obj
        session["updated_at"] = utc_now_iso()
        tracks["updated_at"] = session["updated_at"]
        write_json_atomic(session_tracks_path(root), tracks)
def get_session_focus(project_root: str | Path, session_id: str) -> dict[str, Any]:
    session = (read_session_tracks(project_root).get("sessions") or {}).get(str(session_id or ""))
    return normalize_focus((session or {}).get("focus")) if isinstance(session, dict) and session.get("focus") else {}
def git_dirty(root: Path) -> dict[str, str]:
    probe = Path(root)
    while not (probe / ".git").exists():
        if probe.parent == probe:
            return {}
        probe = probe.parent
    try:
        result = subprocess.run(
            ["git", "-C", str(root), "status", "--porcelain"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=3,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
        )
    except (OSError, subprocess.TimeoutExpired):
        return {}
    if result.returncode != 0:
        return {}
    dirty: dict[str, str] = {}
    for line in result.stdout.splitlines():
        if len(line) < 4:
            continue
        code, path = line[:2], normalize_rel_path(line[3:].split(" -> ")[-1].strip().strip('"'))
        if path and not path.startswith(".anchorline/"):
            dirty[path] = "D" if "D" in code else "A" if "??" in code or "A" in code else "M"
    return dirty
def local_dirty_files(root: Path, tracks: dict[str, Any]) -> dict[str, Any]:
    baseline = tracks.get("baseline_snapshot") or {}
    current = snapshot_workspace_files(root, sandbox_whitelist(root), stat_cache=dict(tracks.get("stat_cache") or {}))
    changes = diff_snapshots(baseline, current, baseline)
    sandbox_patterns = sandbox_whitelist(root)
    for path, status in git_dirty(root).items():
        name = path.rsplit("/", 1)[-1]
        if name in _SKIP_FILES or any(part in _SKIP_DIRS for part in path.split("/")):
            continue
        if any(path_matches_pattern(path, str(pat)) for pat in sandbox_patterns if str(pat).strip()):
            continue
        if path not in changes:
            changes[path] = {
                "path": path, "status": status, "additions": 0, "deletions": 0,
                "updated_at": utc_now_iso(), "sha": str(current.get(path, {}).get("sha", "")),
            }
    attributed: dict[str, list[dict[str, Any]]] = {}
    for session in (tracks.get("sessions") or {}).values():
        for path, entry in ((session or {}).get("changed_files") or {}).items():
            if isinstance(entry, dict):
                attributed.setdefault(path, []).append(entry)
    local: dict[str, Any] = {}
    for path, entry in changes.items():
        owners = attributed.get(path) or []
        if owners:
            recorded = {str(owner.get("sha", "")) for owner in owners if owner.get("sha")}
            current_sha = str(current.get(path, {}).get("sha", ""))
            if not recorded or (current_sha and current_sha in recorded):
                continue
            if not current_sha and any(str(owner.get("status", "")) == "D" for owner in owners):
                continue
        local[path] = entry
    return local
