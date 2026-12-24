"""Multi-session ledger hooks, AGY/ZCode conversation following and per-session HUD bundle assembly."""
from __future__ import annotations
import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Iterable
from . import zcode_meta
from .audit import inspect_references_and_forensics
from .capsule_ui import build_capsule_bundle
from .corner_hud_shields import ALL_SESSIONS_ID, LOCAL_SESSION_ID, build_session_view, merge_changed_files
from .corner_hud_turns import attach_module_matrices, record_turn_delta
from .corner_hud_tracks import (
    diff_snapshots, ensure_session, get_session_focus, local_dirty_files, normalize_focus,
    read_active_workspace, read_session_tracks, record_session_focus, sandbox_whitelist,
    session_tracks_path, snapshot_workspace_files, tracks_lock, write_json_atomic,
)
from .corner_hud_win32 import inspect_foreground_window
from .schema import utc_now_iso
from .store import load_baseline
def _snake(name: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()
def _first_path(data: Any, paths: Iterable[str]) -> str:
    for dotted in paths:
        current = data
        for key in dotted.split("."):
            current = current.get(key) if isinstance(current, dict) else None
        if isinstance(current, str) and current.strip():
            return current.strip()
    return ""
def _parse_json_loose(raw: bytes) -> dict[str, Any]:
    text = raw.decode("utf-8", errors="replace")
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            return {}
        try:
            data = json.loads(text[start : end + 1])
        except json.JSONDecodeError:
            return {}
    return data if isinstance(data, dict) else {}
def _post_conversation_service(address: str, token: str, method: str, payload: dict[str, Any]) -> dict[str, Any]:
    base = address if "://" in address else "http://" + address
    url = base.rstrip("/") + f"/product.v1.ConversationService/{method}"
    headers = {"Content-Type": "application/json", "Connect-Protocol-Version": "1",
               "x-antigravity-csrf-token": token, "x-codeium-csrf-token": token}
    def call(body: dict[str, Any]) -> dict[str, Any]:
        request = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")
        with urllib.request.urlopen(request, timeout=1.0) as response:
            return _parse_json_loose(response.read())
    try:
        return call(payload)
    except urllib.error.HTTPError as exc:
        snake = {_snake(key): value for key, value in payload.items()}
        if exc.code == 400 and snake != payload:
            return call(snake)
        raise
def _sibling_conversations(listing: dict[str, Any]) -> list[dict[str, str]]:
    items: Any = None
    for key in ("conversations", "conversationList", "conversationsList", "items"):
        if isinstance(listing.get(key), list):
            items = listing[key]
            break
    if items is None and isinstance(listing.get("data"), dict):
        return _sibling_conversations(listing["data"])
    siblings: list[dict[str, str]] = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        metadata = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
        if str(item.get("parentConversationId") or metadata.get("parentConversationId") or "").strip():
            continue
        cid = str(item.get("conversationId") or item.get("id") or metadata.get("conversationId") or "").strip()
        annotations = item.get("annotations") if isinstance(item.get("annotations"), dict) else {}
        state = item.get("state") if isinstance(item.get("state"), dict) else {}
        title = str(item.get("title") or annotations.get("title") or state.get("summary") or metadata.get("title") or "").strip()
        if cid:
            siblings.append({"conversation_id": cid, "title": title})
    return siblings
def resolve_agy_conversation_meta(conversation_id: str) -> dict[str, Any]:
    """Resolve subagent -> root conversation/title in memory only; never persist tokens."""
    cid = str(conversation_id or "").strip()
    fallback = {"root_id": cid, "title": "", "run_state": "", "sibling_conversations": [], "sibling_Conversations": []}
    if not cid:
        return fallback
    try:
        from .corner_hud_agy_watch import read_agy_session_meta
        local = read_agy_session_meta(cid)
    except Exception:
        local = {}
    fallback.update(root_id=str(local.get("root_id") or cid), title=str(local.get("title") or ""))
    address = os.environ.get("ANTIGRAVITY_LS_ADDRESS", "").strip()
    token = os.environ.get("ANTIGRAVITY_CSRF_TOKEN", "").strip()
    if not address or not token:
        return fallback
    try:
        data = _post_conversation_service(address, token, "GetConversation", {"conversationId": cid})
    except (OSError, ValueError, urllib.error.URLError, TimeoutError):
        return fallback
    root = _first_path(data, (
        "metadata.rootConversationId", "metadata.root_conversation_id", "rootConversationId", "conversation.rootConversationId",
        "conversation.metadata.rootConversationId", "conversation.metadata.root_conversation_id",
    ))
    title_paths = ("annotations.title", "conversation.annotations.title", "state.summary",
                   "conversation.state.summary", "metadata.title", "title")
    title = _first_path(data, title_paths)
    run_state = _first_path(data, ("state.runState", "conversation.state.runState", "metadata.runState", "runState"))
    if root and root != cid and not title:
        try:
            parent = _post_conversation_service(address, token, "GetConversation", {"conversationId": root})
            title = _first_path(parent, title_paths)
        except (OSError, ValueError, urllib.error.URLError, TimeoutError):
            pass
    project_id = _first_path(data, ("metadata.projectId", "projectId", "conversation.projectId", "conversation.metadata.projectId"))
    siblings: list[dict[str, str]] = []
    if project_id:
        try:
            listing = _post_conversation_service(address, token, "ListConversations", {"projectId": project_id, "pageSize": 30})
            siblings = _sibling_conversations(listing)
        except (OSError, ValueError, urllib.error.URLError, TimeoutError):
            siblings = []
    return {"root_id": root or str(local.get("root_id") or cid), "title": title or str(local.get("title") or ""), "run_state": run_state,
            "sibling_conversations": siblings, "sibling_Conversations": siblings}
def adopt_external_session(project_root: str | Path, session_id: str, title: str = "", host: str = "zcode") -> dict[str, Any]:
    """Adopt a foreign (ZCode) session id without clobbering its focus/changed_files or timestamps."""
    root = Path(project_root).resolve()
    sid = str(session_id or "").strip()
    if not sid:
        return {}
    with tracks_lock(root):
        tracks = read_session_tracks(root)
        existing = (tracks.get("sessions") or {}).get(sid)
        if isinstance(existing, dict):
            fresh, current = str(title or "").strip(), str(existing.get("title") or "").strip()
            short = str(existing.get("short_id") or "")
            placeholder = not current or current in (short, sid[:6]) or (current.startswith("sess_") and len(current) <= 8)
            if fresh and placeholder and fresh != current:
                existing["title"], existing["updated_at"] = fresh, utc_now_iso()
                tracks["updated_at"] = existing["updated_at"]
                write_json_atomic(session_tracks_path(root), tracks)
            return dict(existing)
        if not tracks.get("baseline_snapshot"):
            cache = tracks["stat_cache"] if isinstance(tracks.get("stat_cache"), dict) else tracks.setdefault("stat_cache", {})
            tracks["baseline_snapshot"] = snapshot_workspace_files(root, sandbox_whitelist(root), stat_cache=cache)
        session = ensure_session(tracks, sid, title)
        if not session.get("pre_turn_snapshot"):
            session["pre_turn_snapshot"] = dict(tracks.get("baseline_snapshot") or {})
        if sid.startswith("sess_") and len(sid) >= 9: session["short_id"] = sid[5:9]
        session.update(host=str(host or "zcode"), updated_at=utc_now_iso())
        tracks["updated_at"] = session["updated_at"]
        write_json_atomic(session_tracks_path(root), tracks)
        return dict(session)
def record_zcode_turn_start(project_root: str | Path, raw_cid: str, prompt: str = "") -> tuple[str, str]:
    """Fast ZCode turn start: reuse the post-Stop snapshot instead of re-hashing the whole tree."""
    root = Path(project_root).resolve()
    cid = str(raw_cid or "").strip()
    meta = zcode_meta.resolve_zcode_conversation_meta(cid)
    root_id = str(meta.get("root_id") or cid or "unknown")
    title = str(meta.get("title") or "").strip() or str(prompt or "").strip()[:28]
    with tracks_lock(root):
        tracks = read_session_tracks(root)
        cache = tracks.get("stat_cache") if isinstance(tracks.get("stat_cache"), dict) else {}
        tracks["stat_cache"] = cache
        session = ensure_session(tracks, root_id)
        if root_id.startswith("sess_") and len(root_id) >= 9: session["short_id"] = root_id[5:9]
        if title and str(session.get("title") or "").strip() in ("", str(session.get("short_id") or "")):
            session["title"] = title
        pre = session.get("pre_turn_snapshot") if isinstance(session.get("pre_turn_snapshot"), dict) else {}
        running = str(session.get("run_state") or "") == "running"
        if not tracks.get("baseline_snapshot") or not pre or running:
            snapshot = snapshot_workspace_files(root, sandbox_whitelist(root), stat_cache=cache)
            tracks.setdefault("baseline_snapshot", dict(snapshot))
            if not pre or running:
                session["pre_turn_snapshot"] = snapshot
        session["run_state"] = "running"; session["updated_at"] = utc_now_iso()
        tracks["updated_at"] = session["updated_at"]
        write_json_atomic(session_tracks_path(root), tracks)
        return root_id, title or str(session.get("title") or "")
def record_session_turn_start(project_root: str | Path, raw_cid: str, last_user_input: str = "") -> str:
    root = Path(project_root).resolve()
    cid = str(raw_cid or "").strip() or os.environ.get("ANTIGRAVITY_CONVERSATION_ID", "").strip()
    meta = resolve_agy_conversation_meta(cid)
    root_id = str(meta.get("root_id") or cid or "unknown")
    title = str(meta.get("title") or "").strip()
    with tracks_lock(root):
        tracks = read_session_tracks(root)
        cache = tracks.get("stat_cache") if isinstance(tracks.get("stat_cache"), dict) else {}
        tracks["stat_cache"] = cache
        snapshot = snapshot_workspace_files(root, sandbox_whitelist(root), stat_cache=cache)
        if not tracks.get("baseline_snapshot"):
            tracks["baseline_snapshot"] = dict(snapshot)
        session = ensure_session(tracks, root_id, title)
        if not title and str(last_user_input or "").strip() and str(session.get("title", "")).strip() in ("", str(session.get("short_id", ""))):
            session["title"] = str(last_user_input or "").strip()[:28]
        for sibling in meta.get("sibling_conversations") or []:
            sib_id = str((sibling or {}).get("conversation_id") or "").strip()
            sib_title = str((sibling or {}).get("title") or "").strip()
            if sib_id and sib_title:
                ensure_session(tracks, sib_id, sib_title)
        session["pre_turn_snapshot"] = snapshot
        session["run_state"] = str(meta.get("run_state") or "running")
        session["updated_at"] = utc_now_iso()
        tracks["updated_at"] = session["updated_at"]
        write_json_atomic(session_tracks_path(root), tracks)
    return root_id
def record_session_turn_end(project_root: str | Path, raw_cid: str, *, host: str = "antigravity") -> dict[str, Any]:
    root = Path(project_root).resolve()
    cid = str(raw_cid or "").strip() or os.environ.get("ANTIGRAVITY_CONVERSATION_ID", "").strip()
    # ZCode must never inherit ANTIGRAVITY_LS_ADDRESS and fire AGY HTTP requests on stop.
    meta: dict[str, Any] = {} if str(host or "") == "zcode" else resolve_agy_conversation_meta(cid)
    root_id = str(meta.get("root_id") or cid or "unknown")
    now = utc_now_iso()
    with tracks_lock(root):
        tracks = read_session_tracks(root)
        cache = tracks.get("stat_cache") if isinstance(tracks.get("stat_cache"), dict) else {}
        tracks["stat_cache"] = cache
        snapshot = snapshot_workspace_files(root, sandbox_whitelist(root), stat_cache=cache)
        if not tracks.get("baseline_snapshot"):
            tracks["baseline_snapshot"] = dict(snapshot)
        session = ensure_session(tracks, root_id, str(meta.get("title") or ""))
        before = session.get("pre_turn_snapshot") if isinstance(session.get("pre_turn_snapshot"), dict) else {}
        if not before:
            session["pre_turn_snapshot"] = snapshot
            session["run_state"], session["updated_at"] = "idle", now
            tracks["updated_at"] = now
            write_json_atomic(session_tracks_path(root), tracks)
            return {"session_id": root_id, "changed_files": [], "changes": {}, "changed_count": 0}
        changes = diff_snapshots(before, snapshot, tracks.get("baseline_snapshot") or {}, now)
        changed_files = session.setdefault("changed_files", {})
        for path, entry in changes.items():
            previous = changed_files.get(path) if isinstance(changed_files.get(path), dict) else {}
            changed_files[path] = {"path": path, "status": entry["status"], "additions": int(previous.get("additions", 0) or 0) + int(entry["additions"] or 0),
                                   "deletions": int(previous.get("deletions", 0) or 0) + int(entry["deletions"] or 0), "updated_at": now, "sha": entry["sha"]}
        record_turn_delta(session, changes, now)
        session["pre_turn_snapshot"] = snapshot
        session["run_state"], session["updated_at"] = "idle", now
        tracks["updated_at"] = now
        write_json_atomic(session_tracks_path(root), tracks)
    return {"session_id": root_id, "changed_files": sorted(changes), "changes": changes, "changed_count": len(changes)}
def _rows(sessions_list: Any) -> list[dict[str, Any]]:
    rows = sessions_list.values() if isinstance(sessions_list, dict) else sessions_list or []
    return [row for row in rows if isinstance(row, dict)]
def resolve_followed_session(
    sessions_list: Any,
    fg_info: dict[str, Any] | None = None,
    active_ws: dict[str, Any] | None = None,
    manual_session_id: str = "",
    follow_session: bool = True,
) -> str:
    rows = _rows(sessions_list)
    known = {str(row.get("session_id", "")) for row in rows if row.get("session_id")}
    if manual_session_id and not follow_session and manual_session_id in known:
        return manual_session_id
    workspace = active_ws if isinstance(active_ws, dict) else read_active_workspace()
    active = str(workspace.get("active_session_id", "") or "").strip()
    if follow_session and rows:
        fg = fg_info if isinstance(fg_info, dict) else inspect_foreground_window()
        title = str(fg.get("title") or "")
        process = str(fg.get("process_name") or "").lower()
        if (not process or "antigravity" in process) and title:
            matches = []
            for row in rows:
                sid = str(row.get("session_id", ""))
                if sid in (LOCAL_SESSION_ID, ALL_SESSIONS_ID):
                    continue
                candidate = str(row.get("title") or "").strip()
                if len(candidate) >= 4 and candidate.casefold() in title.casefold():
                    matches.append((len(candidate), str(row.get("updated_at", "")), sid))
            if matches:
                best = max(matches)
                # A very short *stale* title must not steal the HUD from the explicitly active
                # session; a newer short match (real switch) or any full long title still wins.
                best_row = next((row for row in rows if str(row.get("session_id", "")) == best[2]), {})
                active_row = next((row for row in rows if str(row.get("session_id", "")) == active), {})
                stale_short = (
                    best[0] < 8
                    and active
                    and active in known
                    and active != best[2]
                    and str(best_row.get("updated_at", "")) <= str(active_row.get("updated_at", ""))
                )
                if not stale_short:
                    return best[2]
    if active and active in known:
        return active
    if rows:
        real = [row for row in rows if str(row.get("session_id", "")) not in (LOCAL_SESSION_ID, ALL_SESSIONS_ID)]
        if real:
            recent = max(real, key=lambda row: str(row.get("updated_at", "")))
            return str(recent.get("session_id", "")) or ALL_SESSIONS_ID
    return ALL_SESSIONS_ID
def _effective_focus(session_focus: dict[str, Any] | None, global_focus: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    local, base = normalize_focus(session_focus), normalize_focus(global_focus)
    if not (local["active_node_ids"] or local["editing_scope_paths"] or local["active_summary"]):
        if local["immediate_next"] and not base["immediate_next"]: base["immediate_next"] = local["immediate_next"]
        return base, True
    union = list(dict.fromkeys(local["editing_scope_paths"] + base["editing_scope_paths"]))
    if union: local["editing_scope_paths"] = union
    return local, False
def build_multisession_hud_bundle(
    project_root: str | Path | None,
    selected_session_id: str = "",
    fg_info: dict[str, Any] | None = None,
    follow_session: bool = True, host: str = "",
) -> dict[str, Any]:
    """Build the multi-session bundle on top of the canonical capsule audit payload."""
    if not project_root:
        return {"initialized": False, "project_root": "", "sessions_list": [], "session_views": {},
                "active_session_id": "", "selected_session_id": "", "current_session_view": {}, "shields": {}}
    root = Path(project_root).resolve()
    base = build_capsule_bundle(root)
    if not base.get("initialized"):
        base.update({"sessions_list": [], "session_views": {}, "active_session_id": "",
                     "selected_session_id": "", "current_session_view": {}, "shields": {}})
        return base
    tracks = read_session_tracks(root)
    try:
        state = load_baseline(root)
    except Exception:
        state = {}
    try:
        forensics = inspect_references_and_forensics(root, state) if state else {}
    except Exception:
        forensics = {}
    global_focus = normalize_focus(base.get("focus") or state.get("current_focus"))
    base_gates = base.get("gate_results") or base.get("gates") or []
    base_changed = base.get("changed_files") or []
    views: list[dict[str, Any]] = []
    session_views: dict[str, dict[str, Any]] = {}
    sessions = {k: v for k, v in (tracks.get("sessions") or {}).items() if str(k) not in ("", "default", "unknown")}
    for sid, session in sorted(sessions.items(), key=lambda item: str((item[1] or {}).get("updated_at", "")), reverse=True):
        session = session if isinstance(session, dict) else {}
        focus, inherited = _effective_focus(session.get("focus"), global_focus)
        view = build_session_view(
            root, state, session_id=str(sid), short_id=str(session.get("short_id") or str(sid)[:6]),
            title=str(session.get("title") or str(sid)[:6]), focus=focus,
            changed_map=session.get("changed_files") or {}, base_gates=base_gates,
            base_changed_files=base_changed, forensics=forensics, focus_inherited=inherited,
            updated_at=str(session.get("updated_at", "")), run_state=str(session.get("run_state", "")),
        )
        view["kind"] = "session"
        views.append(view)
        session_views[str(sid)] = view
    local = local_dirty_files(root, tracks)
    local_updated = max((str((entry or {}).get("updated_at", "")) for entry in local.values() if isinstance(entry, dict)), default="")
    if local:
        view = build_session_view(
            root, state, session_id=LOCAL_SESSION_ID, short_id="LOCAL", title="本地手动编辑",
            focus=global_focus, changed_map=local, base_gates=base_gates,
            base_changed_files=base_changed, forensics=forensics, focus_inherited=True,
            updated_at=local_updated, run_state="local",
        )
        view["kind"] = "local"
        views.append(view)
        session_views[LOCAL_SESSION_ID] = view
    all_map = merge_changed_files(*[((session or {}).get("changed_files") or {}) for session in sessions.values()], local)
    all_updated = max([str((session or {}).get("updated_at", "")) for session in sessions.values()] + [local_updated], default="")
    all_view = build_session_view(
        root, state, session_id=ALL_SESSIONS_ID, short_id="ALL", title="项目全局合并",
        focus=global_focus, changed_map=all_map, base_gates=base_gates,
        base_changed_files=base_changed, forensics=forensics, all_view=True,
        updated_at=all_updated, run_state="all",
    )
    all_view["kind"] = "all"
    views.append(all_view)
    session_views[ALL_SESSIONS_ID] = all_view
    workspace = read_active_workspace(host) if host else read_active_workspace()
    active = str(workspace.get("active_session_id", "") or "")
    followed = resolve_followed_session(views, fg_info=fg_info, active_ws=workspace, follow_session=follow_session)
    selected = str(selected_session_id or "").strip()
    if selected not in session_views:
        selected = followed if followed in session_views else ALL_SESSIONS_ID
    current = session_views[selected]
    attach_module_matrices(root, state, session_views, sessions, selected, tracks)
    base.update({"sessions_list": views, "session_views": session_views, "active_session_id": active,
                 "selected_session_id": selected, "current_session_view": current,
                 "shields": current.get("shields", {}), "followed_session_id": followed})
    return base
