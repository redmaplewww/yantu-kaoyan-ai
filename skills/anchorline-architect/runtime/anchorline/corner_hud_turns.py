"""Per-turn change ledger, module change matrix and Web live-session payload (pure stdlib)."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .corner_hud_shields import ALL_SESSIONS_ID, LOCAL_SESSION_ID, decorate_changed_files, impacted_nodes, map_code_ids
from .corner_hud_tracks import (
    diff_snapshots, local_dirty_files, read_active_workspace, read_session_tracks,
    sandbox_whitelist, snapshot_workspace_files,
)

_PREFIX_RE = re.compile(
    r"^\s*(?:(?:REQ|UL)[-_ ]?\d+(?:[/\-]\d+)*|V\d+(?:\.\d+)?|127\.0\.0\.1(?::\d+)?)\s*[·:：\-\s]*",
    re.I,
)
_PAREN_RE = re.compile(r"[（(][^）)]*[）)]")
_CLAUSE_RE = re.compile(r"[·—、]|与|及")
_FILLER_PREFIXES = (
    "多 Session 跟随可缩放常驻", "多 Session 独立归因", "多 Session 跟随常驻", "多 Session ",
    "审核焦点驱动三视角", "审核焦点驱动", "双向锚定", "正交 ", "可缩放常驻", "多项目实时 ",
    "日常会话", "受控基线", "轻量", "四模式",
)
_SUFFIXES = ("模块", "套件", "引擎", "系统")
_SEVERITY = {"untouched": 0, "earlier": 1, "last_turn": 2, "running": 3}


def _stamp(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _display_width(text: str) -> int:
    return sum(2 if ord(ch) > 127 else 1 for ch in text)


def _fit_width(text: str, max_cols: int = 14) -> str:
    """Right-trim by visual column width (CJK=2, ASCII=1); never left-chop a word."""
    clean = re.sub(r"\s+", " ", str(text or "")).strip(" -·—:：,，。/")
    if not clean:
        return "未命名"
    compact = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[A-Za-z0-9])|(?<=[A-Za-z0-9])\s+(?=[\u4e00-\u9fff])", "", clean)
    if _display_width(compact) <= max_cols:
        return compact
    out, cols = [], 0
    for ch in compact:
        w = 2 if ord(ch) > 127 else 1
        if cols + w > max_cols:
            break
        out.append(ch); cols += w
    return "".join(out).rstrip(" -·—:：,，。/") or "未命名"


def _strip_boilerplate(text: str) -> str:
    cur = _PAREN_RE.sub(" ", str(text or "")).strip()
    while True:
        nxt = _PREFIX_RE.sub("", cur).strip()
        if nxt == cur:
            break
        cur = nxt
    for prefix in _FILLER_PREFIXES:
        if cur.startswith(prefix) and len(cur) > len(prefix) + 1:
            cur = cur[len(prefix):].strip()
    return cur


def short_module_label(node: dict[str, Any]) -> str:
    """Human-readable module label: explicit short_label > clean first clause, never left-chopped."""
    node = node if isinstance(node, dict) else {}
    if str(node.get("short_label") or "").strip():
        return _fit_width(str(node["short_label"]), 14)
    cleaned = _strip_boilerplate(str(node.get("title") or node.get("id") or ""))
    clauses = [part.strip() for part in _CLAUSE_RE.split(cleaned) if part.strip()]
    core = clauses[0] if clauses else cleaned
    for suffix in _SUFFIXES:
        if core.endswith(suffix) and _display_width(core[: -len(suffix)]) >= 6:
            core = core[: -len(suffix)].strip()
            break
    if _display_width(core) > 14 and "/" in core:
        first_slash = core.split("/", 1)[0].strip()
        if _display_width(first_slash) >= 6:
            core = first_slash
    return _fit_width(core, 14)


def _file_record(path: str, entry: Any, now: str = "") -> dict[str, Any]:
    entry = entry if isinstance(entry, dict) else {}
    return {"path": str(path), "status": str(entry.get("status") or "M"),
            "additions": int(entry.get("additions", 0) or 0), "deletions": int(entry.get("deletions", 0) or 0),
            "updated_at": str(entry.get("updated_at") or now), "sha": str(entry.get("sha") or "")}


def record_turn_delta(session: dict, changes: dict[str, dict], now: str) -> dict:
    """Append one turn record; a pure Q&A turn keeps the previous edit turn intact."""
    seq = int(session.get("turn_seq", 0) or 0) + 1
    files = {str(path): _file_record(str(path), entry, now) for path, entry in (changes or {}).items()}
    record = {"turn_seq": seq, "ended_at": str(now), "changed_files": files,
              "changed_count": len(files), "is_noop": not files}
    session["turn_seq"] = seq
    session["last_turn"] = record
    if files:
        session["last_edit_turn"] = record
    history = [item for item in (session.get("turn_history") or []) if isinstance(item, dict)]
    history.append({"turn_seq": seq, "ended_at": str(now), "changed_count": len(files),
                    "is_noop": not files, "paths": sorted(files)})
    session["turn_history"] = history[-5:]
    return record


def live_turn_changes(root: Path, session: dict, tracks: dict) -> dict[str, dict]:
    """In-flight diff for a running turn; never writes or mutates the tracks ledger."""
    if str(session.get("run_state") or "") != "running":
        return {}
    pre = session.get("pre_turn_snapshot")
    if not isinstance(pre, dict) or not pre:
        return {}
    root = Path(root)
    current = snapshot_workspace_files(root, sandbox_whitelist(root), stat_cache=dict((tracks or {}).get("stat_cache") or {}))
    return diff_snapshots(pre, current, (tracks or {}).get("baseline_snapshot") or {})


def synthesize_legacy_last_turn(session: dict) -> dict:
    """Infer a last turn for legacy sessions: newest batch within 10s of the max updated_at."""
    existing = session.get("last_turn")
    if isinstance(existing, dict):
        return existing
    entries = {str(path): entry for path, entry in (session.get("changed_files") or {}).items() if isinstance(entry, dict)}
    if not entries:
        return {}
    stamps = [str(entry.get("updated_at") or "") for entry in entries.values() if str(entry.get("updated_at") or "")]
    latest = max(stamps) if stamps else ""
    latest_dt = _stamp(latest)
    picked: dict[str, Any] = {}
    for path, entry in entries.items():
        stamp = str(entry.get("updated_at") or "")
        keep = bool(latest) and stamp == latest
        if not keep and latest_dt is not None:
            delta = _stamp(stamp)
            keep = delta is not None and 0 <= (latest_dt - delta).total_seconds() <= 10
        if keep:
            picked[path] = _file_record(path, entry)
    if not picked:
        return {}
    return {"turn_seq": 0, "ended_at": latest, "changed_files": picked,
            "changed_count": len(picked), "is_noop": False, "inferred": True}


def _linked_fn_ids(cd: dict[str, Any], fn_nodes: list[dict[str, Any]]) -> set[str]:
    ids = {str(x) for x in cd.get("function_ids") or [] if str(x)}
    ids.update(str(fn.get("id")) for fn in fn_nodes if str(cd.get("id")) in {str(x) for x in fn.get("code_ids") or []})
    return ids


def build_module_change_matrix(state: dict, session: dict, changed_rows: list[dict],
                               live_changes: dict | None = None, all_view: bool = False) -> dict:
    """Unified CD/FN/PRD change matrix for one session view (HUD tiles + Web spotlight)."""
    state, session = state if isinstance(state, dict) else {}, session if isinstance(session, dict) else {}
    changed_rows = [row for row in (changed_rows or []) if isinstance(row, dict) and row.get("path")]
    live = live_changes if isinstance(live_changes, dict) else {}
    last_turn = synthesize_legacy_last_turn(session)
    last_edit = session.get("last_edit_turn") if isinstance(session.get("last_edit_turn"), dict) else {}
    running = str(session.get("run_state") or "") == "running" and bool(live)
    if running:
        turn_state, highlight = "running", live
    elif last_turn.get("changed_files"):
        turn_state, highlight = "edited", last_turn["changed_files"]
    elif last_edit.get("changed_files"):
        turn_state, highlight = "noop_with_prev", {}
    elif changed_rows:
        turn_state, highlight = "edited", {str(row["path"]): row for row in changed_rows}
    else:
        turn_state, highlight = "empty", {}
    session_map = {str(row["path"]): row for row in changed_rows}
    last_map = map_code_ids(set(highlight), state)
    session_map_cd = map_code_ids(set(session_map), state)
    last_cd = {cid for ids in last_map.values() for cid in ids}
    session_cd = {cid for ids in session_map_cd.values() for cid in ids}
    fn_nodes = [fn for fn in state.get("function_nodes") or [] if isinstance(fn, dict) and fn.get("id")]
    prd_nodes = [prd for prd in state.get("product_nodes") or [] if isinstance(prd, dict) and prd.get("id")]
    modules: list[dict[str, Any]] = []
    cd_by_id: dict[str, dict[str, Any]] = {}
    for cd in state.get("code_nodes") or []:
        if not isinstance(cd, dict) or not cd.get("id"):
            continue
        cid = str(cd["id"])
        cd_by_id[cid] = cd
        last_files = [_file_record(path, highlight.get(path)) for path, ids in last_map.items() if cid in ids]
        session_files = [_file_record(path, session_map.get(path)) for path, ids in session_map_cd.items() if cid in ids]
        state_name = "running" if cid in last_cd and running else "last_turn" if cid in last_cd else "earlier" if cid in session_cd else "untouched"
        fn_ids = sorted(_linked_fn_ids(cd, fn_nodes))
        prd_ids: set[str] = set()
        for fn in fn_nodes:
            if str(fn.get("id")) in fn_ids:
                prd_ids.update(str(x) for x in fn.get("product_ids") or [])
        modules.append({"id": cid, "short_name": short_module_label(cd), "title": str(cd.get("title") or cid),
                        "state": state_name, "last_files": last_files, "session_files": session_files,
                        "last_file_count": len(last_files), "session_file_count": len(session_files),
                        "last_additions": sum(item["additions"] for item in last_files),
                        "last_deletions": sum(item["deletions"] for item in last_files),
                        "session_additions": sum(item["additions"] for item in session_files),
                        "session_deletions": sum(item["deletions"] for item in session_files),
                        "function_ids": fn_ids, "product_ids": sorted(prd_ids)})
    cd_state = {row["id"]: row["state"] for row in modules}
    fn_rows: list[dict[str, Any]] = []
    for fn in fn_nodes:
        fid = str(fn["id"])
        linked = {cid for cid, cd in cd_by_id.items() if fid in _linked_fn_ids(cd, fn_nodes)}
        states = [cd_state.get(cid, "untouched") for cid in linked]
        best = max(states, key=lambda name: _SEVERITY.get(name, 0), default="untouched")
        fn_rows.append({"id": fid, "short_name": short_module_label(fn), "title": str(fn.get("title") or fid),
                        "state": best, "code_ids": sorted(linked), "product_ids": [str(x) for x in fn.get("product_ids") or []]})
    fn_state = {row["id"]: row["state"] for row in fn_rows}
    prd_rows: list[dict[str, Any]] = []
    for prd in prd_nodes:
        pid = str(prd["id"])
        linked = [fn_state.get(str(fn.get("id")), "untouched") for fn in fn_nodes if pid in {str(x) for x in fn.get("product_ids") or []}]
        best = max(linked, key=lambda name: _SEVERITY.get(name, 0), default="untouched")
        prd_rows.append({"id": pid, "short_name": short_module_label(prd), "title": str(prd.get("title") or pid),
                         "locked": bool(prd.get("locked")), "state": best})
    prd_state = {row["id"]: row["state"] for row in prd_rows}
    edges: list[dict[str, str]] = []
    for cd in modules:
        for fid in cd["function_ids"]:
            edges.append({"from": cd["id"], "to": fid,
                          "state": cd_state[cd["id"]] if _SEVERITY.get(cd_state[cd["id"]], 0) >= _SEVERITY.get(fn_state.get(fid, "untouched"), 0) else fn_state[fid]})
    for fn in fn_rows:
        for pid in fn["product_ids"]:
            edges.append({"from": fn["id"], "to": pid,
                          "state": fn_state[fn["id"]] if _SEVERITY.get(fn_state[fn["id"]], 0) >= _SEVERITY.get(prd_state.get(pid, "untouched"), 0) else prd_state[pid]})
    if turn_state == "noop_with_prev":
        display_seq = int(last_edit.get("turn_seq", 0) or 0)
    elif last_turn:
        display_seq = int(last_turn.get("turn_seq", 0) or 0)
    else:
        display_seq = int(session.get("turn_seq", 0) or 0)
    return {"turn_seq": int(session.get("turn_seq", 0) or 0), "display_turn_seq": display_seq, "turn_state": turn_state,
            "ended_at": str((last_turn or {}).get("ended_at") or ""),
            "last_turn_count": len(highlight), "last_turn_module_count": len(last_cd),
            "session_module_count": len(session_cd), "all_view": bool(all_view),
            "modules": modules, "fn_nodes": fn_rows, "prd_nodes": prd_rows, "edges": edges,
            "impact_chain": {"last": impacted_nodes(set(highlight), state), "session": impacted_nodes(set(session_map), state)}}


def attach_module_matrices(root: Path, state: dict, session_views: dict[str, dict],
                           sessions: dict[str, dict], selected_sid: str, tracks: dict) -> None:
    """Attach ``module_matrix`` to every view; live diffs only for the selected running session."""
    for sid, view in (session_views or {}).items():
        if not isinstance(view, dict):
            continue
        session = sessions.get(sid) if isinstance(sessions, dict) else None
        session = session if isinstance(session, dict) else {}
        live = live_turn_changes(root, session, tracks) if sid == selected_sid and str(session.get("run_state") or "") == "running" else {}
        view["module_matrix"] = build_module_change_matrix(state, session, view.get("changed_files") or [], live,
                                                           all_view=str(sid) == ALL_SESSIONS_ID)


def build_web_live_sessions_payload(root: Path, state: dict) -> dict:
    """Web workbench payload: real sessions (max 12, newest first) plus dirty ``__local__``."""
    root = Path(root).resolve()
    tracks = read_session_tracks(root)
    rows: list[dict[str, Any]] = []
    for sid, session in (tracks.get("sessions") or {}).items():
        if not isinstance(session, dict) or str(sid) in ("", "default", "unknown"):
            continue
        changed = decorate_changed_files(session.get("changed_files") or {}, state)
        rows.append({"session_id": str(sid), "short_id": str(session.get("short_id") or str(sid)[:6]),
                     "title": str(session.get("title") or str(sid)[:6]), "run_state": str(session.get("run_state") or ""),
                     "updated_at": str(session.get("updated_at") or ""),
                     "module_matrix": build_module_change_matrix(state, session, changed)})
    rows.sort(key=lambda row: row["updated_at"], reverse=True)
    rows = rows[:12]
    local = local_dirty_files(root, tracks)
    if local:
        local_rows = decorate_changed_files(local, state)
        rows.append({"session_id": LOCAL_SESSION_ID, "short_id": "LOCAL", "title": "本地手动编辑", "run_state": "local",
                     "updated_at": max((str((entry or {}).get("updated_at") or "") for entry in local.values()), default=""),
                     "module_matrix": build_module_change_matrix(state, {}, local_rows, all_view=True)})
    workspace = read_active_workspace()
    active = str(workspace.get("active_session_id") or "")
    known = {row["session_id"] for row in rows}
    followed = active if active in known else (rows[0]["session_id"] if rows else "")
    return {"active_session_id": active, "followed_session_id": followed, "sessions": rows}
