"""Session-Level Change Traceability Ledger & Product Design Rationale Enricher for AnchorLine.

This module is intentionally project-agnostic: it never injects AnchorLine's own capture copy or
AnchorLine's own historical session ledger onto an external project. Every plain-language field is
derived from the target node's own fields, and every session frame is derived from the target
project's real artifacts (``sessions.json`` / ``change_audits`` / git commits / live workspace scan).
"""

from __future__ import annotations

import ast
import copy
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from .schema import dir_matches_sandbox, normalize_rel_path, path_matches_pattern, utc_now_iso

# Backwards-compatible module exports. AnchorLine's own plain copy now lives in the project's
# baseline data (scripts/self_baseline_data.py) instead of being a global override here.
PLAIN_NODE_GUIDES: dict[str, dict[str, str]] = {}
PRODUCT_DESIGN_PHILOSOPHY: dict[str, Any] = {}

_IGNORED_DIR_NAMES = {
    ".git",
    ".anchorline",
    ".agents",
    ".project-to-act",
    "__pycache__",
    "node_modules",
    ".venv",
    "venv",
    "dist",
    "build",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
}

_BINARY_SUFFIXES = (
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".zip", ".tar", ".gz", ".7z",
    ".exe", ".dll", ".so", ".dylib", ".pyd", ".woff", ".woff2", ".ttf", ".db", ".sqlite",
    ".sqlite3", ".pt", ".onnx", ".bin", ".mp4", ".mp3",
)

_MAX_SCAN_FILE_BYTES = 512 * 1024
_MAX_SCAN_FILES = 3000
_MAX_GIT_COMMITS = 5


def _node_prefix(node_id: str) -> str:
    head = str(node_id or "").split("-", 1)[0].upper()
    return head


def _text(value: Any) -> str:
    return str(value).strip() if value is not None else ""


def _first_str(items: Any) -> str:
    if isinstance(items, list):
        for item in items:
            txt = _text(item if isinstance(item, str) else (item.get("user_action") if isinstance(item, dict) else item))
            if txt:
                return txt
    return ""


def _derive_plain_fields(node: dict[str, Any], collection: str) -> dict[str, str]:
    """Derive V1.1 plain-language fields purely from the node's own fields (never global copy)."""
    nid = str(node.get("id", ""))
    prefix = _node_prefix(nid)
    title = _text(node.get("title"))
    fields: dict[str, str] = {}

    if title:
        fields["short_title"] = title

    if prefix == "PRD" or collection == "product_nodes":
        goal = _text(node.get("user_goal"))
        summary = goal if goal and goal != title else ""
        if not summary:
            summary = _first_str(node.get("acceptance_criteria"))
        if not summary:
            usage = node.get("usage_logic")
            if isinstance(usage, list) and usage:
                summary = f"共 {len(usage)} 步产品使用动线"
        if summary:
            fields["plain_summary"] = summary
        # plain_detail stays empty unless the node explicitly provides it: the drawer already
        # renders usage_logic below, so re-joining the same text here caused visible duplication.

    elif prefix == "FN" or collection == "function_nodes":
        summary = _text(node.get("summary"))
        if not summary:
            code_ids = node.get("code_ids")
            if isinstance(code_ids, list) and code_ids:
                summary = f"关联 {len(code_ids)} 个代码模块"
        if summary and summary != title:
            fields["plain_summary"] = summary
        # No derived plain_detail: inputs/outputs/failure_recovery are rendered as their own rows.

    elif prefix == "CD" or collection == "code_nodes":
        owned = node.get("owned_paths")
        owned_paths = [p for p in owned if _text(p)] if isinstance(owned, list) else []
        if owned_paths:
            summary = f"负责模块路径：{', '.join(owned_paths[:2])}"
        else:
            layer = _text(node.get("layer")) or "code"
            summary = f"{layer} 层核心模块"
        fields["plain_summary"] = summary
        # No derived plain_detail: owned_paths / entrypoints are rendered separately below.

    elif prefix == "BND":
        # Never echo the raw ``rule`` back as the card sub-title.
        category = _text(node.get("category")) or "边界"
        fields["short_title"] = title or f"{category}红线"

    return fields


def _default_product_design_philosophy(state: dict[str, Any]) -> dict[str, Any]:
    meta = state.get("meta") if isinstance(state.get("meta"), dict) else {}
    project_name = _text(meta.get("project_name")) or "当前项目"
    lead = _text(meta.get("one_liner")) or _text(meta.get("vision"))
    return {
        "headline": f"{project_name} · 产品设计思路与架构边界",
        "lead": lead,
        "core_principles": [],
        "feature_synthesis": [],
    }


def enrich_state_plain_metadata(state: dict[str, Any]) -> dict[str, Any]:
    """Attach human-readable short_title/plain_summary/plain_detail/design_rationale onto a state copy.

    Missing fields are derived only from the node's own fields. No AnchorLine-specific copy is ever
    written onto an arbitrary project, so opening an external project can never show AnchorLine data.
    """
    st = copy.deepcopy(state)
    for coll in ("product_nodes", "function_nodes", "code_nodes"):
        nodes = st.get(coll)
        if not isinstance(nodes, list):
            continue
        for node in nodes:
            if not isinstance(node, dict):
                continue
            for key, value in _derive_plain_fields(node, coll).items():
                if value and not node.get(key):
                    node[key] = value

    boundaries = st.get("boundaries")
    if isinstance(boundaries, list):
        for bnd in boundaries:
            if not isinstance(bnd, dict):
                continue
            for key, value in _derive_plain_fields(bnd, "boundaries").items():
                if value and not bnd.get(key):
                    bnd[key] = value

    existing = st.get("product_design_philosophy")
    if isinstance(existing, dict) and existing:
        st["product_design_philosophy"] = copy.deepcopy(existing)
    else:
        st["product_design_philosophy"] = _default_product_design_philosophy(st)
    return st


def _scan_live_workspace_files(root: Path, state: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Scan current workspace business files with line counts, SHA-256, AST symbols, and mapped CD-* IDs.

    Uses a pruned ``os.walk`` (skipping VCS/cache/build dirs), honours ``meta.sandbox_whitelist``,
    skips binary extensions / >512KB files / files containing NUL bytes, and caps at 3000 files.
    """
    ignored_exact = {"AGENTS.md", "CLAUDE.md"}
    ignored_suffixes = (".pyc", ".pyo", ".pyd", ".DS_Store")

    meta = state.get("meta") if isinstance(state.get("meta"), dict) else {}
    sandbox = meta.get("sandbox_whitelist")
    sandbox_patterns = [str(p) for p in sandbox if str(p).strip()] if isinstance(sandbox, list) else []

    code_nodes = state.get("code_nodes", []) if isinstance(state.get("code_nodes"), list) else []

    def map_cds(rel_p: str) -> list[str]:
        hits: list[str] = []
        for cd in code_nodes:
            if not isinstance(cd, dict):
                continue
            for pat in (cd.get("owned_paths") or []) + (cd.get("test_paths") or []):
                if path_matches_pattern(rel_p, str(pat)):
                    hits.append(str(cd.get("id", "")))
                    break
        return sorted({h for h in hits if h})

    files_map: dict[str, dict[str, Any]] = {}
    if not root.is_dir():
        return files_map

    candidates: list[tuple[str, Path]] = []
    for dirpath, dirnames, filenames in os.walk(root):
        base = Path(dirpath)
        dirnames[:] = sorted(
            d
            for d in dirnames
            if d not in _IGNORED_DIR_NAMES and not d.endswith(".egg-info")
            and not dir_matches_sandbox(normalize_rel_path(str((base / d).relative_to(root))), sandbox_patterns)
        )
        for fname in sorted(filenames):
            p = base / fname
            try:
                if not p.is_file():
                    continue
            except OSError:
                continue
            rp = normalize_rel_path(str(p.relative_to(root)))
            if not rp or rp in ignored_exact or rp.endswith(ignored_suffixes):
                continue
            if fname == "AGENTS.md" and (p.parent / ".agents").is_dir():
                continue
            low = rp.lower()
            if low.endswith(_BINARY_SUFFIXES):
                continue
            if any(path_matches_pattern(rp, pat) for pat in sandbox_patterns):
                continue
            try:
                if p.stat().st_size > _MAX_SCAN_FILE_BYTES:
                    continue
            except OSError:
                continue
            candidates.append((rp, p))
            if len(candidates) >= _MAX_SCAN_FILES:
                break
        if len(candidates) >= _MAX_SCAN_FILES:
            break

    for rp, p in sorted(candidates, key=lambda item: item[0]):
        try:
            raw = p.read_bytes()
        except OSError:
            continue
        if b"\x00" in raw:
            continue
        txt = raw.decode("utf-8", errors="replace")
        lines_cnt = len(txt.splitlines())
        f_hash = hashlib.sha256(txt.encode("utf-8")).hexdigest()[:12]
        syms: list[str] = []
        if p.suffix.lower() == ".py":
            try:
                tree = ast.parse(txt)
                for n in tree.body:
                    if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and not n.name.startswith("_"):
                        syms.append(n.name)
            except SyntaxError:
                pass
        files_map[rp] = {
            "lines": lines_cnt,
            "sha": f_hash,
            "symbols": syms[:10],
            "code_ids": map_cds(rp),
        }
    return files_map


def _empty_session_frame() -> dict[str, Any]:
    return {
        "id": "SES-000",
        "label": "SES-000 · 立项起点（空仓基座）",
        "short_label": "SES-000 立项起点",
        "timestamp": "",
        "agent": "Project Init",
        "conversation_id": "proj-init",
        "overall_pct": 0.0,
        "verified_pct": 0.0,
        "summary": "项目立项空白起点（用于查看从 0 到当前任意阶段的全量新增冲击）。",
        "files": {},
    }


def _frame_label(idx: int) -> tuple[str, str]:
    return (f"SES-{idx:03d} · 历史快照", f"SES-{idx:03d} 历史快照")


def _load_persisted_sessions(root: Path) -> list[dict[str, Any]]:
    path = root / ".anchorline" / "sessions.json"
    if not path.is_file():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    raw_frames = payload.get("sessions") if isinstance(payload, dict) else payload
    if not isinstance(raw_frames, list):
        return []
    frames: list[dict[str, Any]] = []
    for idx, frame in enumerate(raw_frames):
        if not isinstance(frame, dict):
            continue
        files = frame.get("files")
        if not isinstance(files, dict):
            continue
        fid = _text(frame.get("id")) or f"SES-{idx:03d}"
        if fid == "SES-000":
            continue
        frames.append(frame)
    return frames


def _coerce_line_count(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value)
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def _meta_for_history_path(
    rp: str,
    entry: dict[str, Any],
    live_files: dict[str, dict[str, Any]],
    fallback_sha: str,
) -> dict[str, Any]:
    """Prefer the historical snapshot's own ``sha``/``lines``; only fall back to live metadata.

    Audit entries may be slim (no sha/lines), while persisted session frames carry their own
    authoritative snapshot metadata. Checking ``live_files`` first would silently rewrite history
    with today's file hash, so the historical fields win whenever they are present and non-empty.
    """
    entry = entry if isinstance(entry, dict) else {}
    live = live_files.get(rp) if isinstance(live_files, dict) else None
    live = live if isinstance(live, dict) else {}

    entry_sha = _text(entry.get("sha")) or _text(entry.get("sha256"))
    entry_lines = _coerce_line_count(entry.get("lines"))
    live_lines = _coerce_line_count(live.get("lines"))

    sha = entry_sha or _text(live.get("sha")) or fallback_sha
    lines = entry_lines if entry_lines is not None else (live_lines if live_lines is not None else 0)

    entry_symbols = entry.get("symbols") if isinstance(entry.get("symbols"), list) else None
    live_symbols = live.get("symbols") if isinstance(live.get("symbols"), list) else []
    symbols = entry_symbols if entry_symbols is not None else live_symbols

    entry_code_ids = entry.get("mapped_code_ids") if isinstance(entry.get("mapped_code_ids"), list) else None
    live_code_ids = live.get("code_ids") if isinstance(live.get("code_ids"), list) else []
    code_ids = entry_code_ids if entry_code_ids is not None else live_code_ids

    return {
        "lines": lines,
        "sha": sha,
        "symbols": [_text(s) for s in symbols[:10] if _text(s)],
        "code_ids": sorted({_text(c) for c in code_ids if _text(c)}),
    }


def _load_track_sessions(root: Path, live_files: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Convert real ``session_tracks.json`` sessions into chronological ledger frames."""
    path = root / ".anchorline" / "session_tracks.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    except (OSError, ValueError):
        return []
    sessions = payload.get("sessions") if isinstance(payload, dict) else None
    if not isinstance(sessions, dict):
        return []
    rows: list[tuple[str, dict[str, Any]]] = []
    for sid, session in sessions.items():
        sid_text = _text(sid)
        if not sid_text or sid_text in ("default", "unknown", "__local__", "__all__"):
            continue
        if not isinstance(session, dict):
            continue
        changed = session.get("changed_files") if isinstance(session.get("changed_files"), dict) else {}
        if not changed and not _text(session.get("title")):
            continue
        rows.append((sid_text, session))
    rows.sort(key=lambda item: _text(item[1].get("updated_at")))

    frames: list[dict[str, Any]] = []
    for idx, (sid, session) in enumerate(rows, start=1):
        changed = session.get("changed_files") if isinstance(session.get("changed_files"), dict) else {}
        files = copy.deepcopy(live_files)
        for rp_raw, entry in changed.items():
            rp = normalize_rel_path(_text(rp_raw))
            if not rp or not isinstance(entry, dict):
                continue
            if _text(entry.get("status")).upper() == "D":
                files.pop(rp, None)
                continue
            files[rp] = _meta_for_history_path(rp, entry, live_files, "")
        title = _text(session.get("title")) or sid[:8]
        frames.append(
            {
                "id": f"TRK-{idx:03d}",
                "label": f"真实会话 · {title}",
                "short_label": f"TRK-{idx:03d}",
                "timestamp": _text(session.get("updated_at"))[:16].replace("T", " "),
                "agent": _text(session.get("host")) or "session-tracks",
                "conversation_id": sid,
                "overall_pct": None,
                "verified_pct": None,
                "summary": f"会话 {sid[:12]}：{len(changed)} 个实改文件",
                "files": files,
            }
        )
    return frames


def _frames_from_audits(
    audits: list[Any],
    live_files: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    ordered = [a for a in audits if isinstance(a, dict)]
    ordered.sort(key=lambda a: _text(a.get("created_at")))
    frames: list[dict[str, Any]] = []
    # Seed the cumulative base with today's known business files so files that predate every audit
    # record are not falsely presented as newly added (A) in the final frame.
    cumulative: dict[str, dict[str, Any]] = {
        rp: _meta_for_history_path(rp, meta, live_files, "")
        for rp, meta in (live_files or {}).items()
        if normalize_rel_path(rp)
    }
    for idx, audit in enumerate(ordered, start=1):
        for entry in audit.get("changed_files") or []:
            if not isinstance(entry, dict):
                continue
            rp = normalize_rel_path(_text(entry.get("path")))
            if not rp:
                continue
            if _text(entry.get("status")).upper() == "D":
                # A deleted file must disappear from every subsequent cumulative frame.
                cumulative.pop(rp, None)
                continue
            cumulative[rp] = _meta_for_history_path(rp, entry, live_files, "")
        label, short = _frame_label(idx)
        frames.append(
            {
                "id": f"SES-{idx:03d}",
                "label": label,
                "short_label": short,
                "timestamp": _text(audit.get("created_at"))[:16].replace("T", " "),
                "agent": "Change Audit",
                "conversation_id": _text(audit.get("id")) or f"audit-{idx}",
                "overall_pct": None,
                "verified_pct": None,
                "summary": _text(audit.get("summary")) or f"第 {idx} 次改动审计快照",
                "files": copy.deepcopy(cumulative),
            }
        )
    return frames


def _run_git(root: Path, args: list[str]) -> str | None:
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
    cmd = ["git", "-c", "core.quotepath=false", *args]
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(root),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            creationflags=creationflags,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout


def _frames_from_git(root: Path, live_files: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    inside = _run_git(root, ["rev-parse", "--is-inside-work-tree"])
    if inside is None or inside.strip().lower() != "true":
        return []
    toplevel = _run_git(root, ["rev-parse", "--show-toplevel"])
    if not toplevel:
        return []
    try:
        if os.path.normcase(str(Path(toplevel.strip()).resolve())) != os.path.normcase(str(root.resolve())):
            return []  # Do not borrow an ancestor repository's history.
    except OSError:
        return []
    log_out = _run_git(
        root,
        ["log", f"-n{_MAX_GIT_COMMITS}", "--format=%H%x1f%cI%x1f%s"],
    )
    if not log_out:
        return []
    commits: list[tuple[str, str, str]] = []
    for line in log_out.splitlines():
        if not line.strip():
            continue
        parts = line.split("\x1f", 2)
        if len(parts) < 3:
            continue
        commits.append((parts[0].strip(), parts[1].strip(), parts[2].strip()))
    commits.reverse()  # chronological order

    frames: list[dict[str, Any]] = []
    cumulative: dict[str, dict[str, Any]] = {}
    for idx, (sha, committed_at, subject) in enumerate(commits, start=1):
        names_out = _run_git(root, ["show", "--pretty=format:", "--name-status", "--diff-filter=ACMRD", sha])
        for raw_line in (names_out or "").splitlines():
            parts = [p for p in raw_line.strip().split("\t") if p != ""]
            if len(parts) < 2:
                # Older git versions may omit the status when only names are shown.
                rp = normalize_rel_path(raw_line.strip())
                if not rp:
                    continue
                status = ""
            else:
                status = parts[0].strip().upper()[:1]
                rp = normalize_rel_path(parts[-1].strip())
                if not rp:
                    continue
            if status == "D":
                cumulative.pop(rp, None)
                continue
            if rp in live_files:
                cumulative[rp] = copy.deepcopy(live_files[rp])
            else:
                cumulative[rp] = {"lines": 0, "sha": sha[:12], "symbols": [], "code_ids": []}
        label, short = _frame_label(idx)
        frames.append(
            {
                "id": f"SES-{idx:03d}",
                "label": label,
                "short_label": short,
                "timestamp": committed_at[:16].replace("T", " "),
                "agent": "Git Commit",
                "conversation_id": sha[:12],
                "overall_pct": None,
                "verified_pct": None,
                "summary": subject or f"commit {sha[:8]}",
                "files": copy.deepcopy(cumulative),
            }
        )
    return frames


def build_session_history_ledger(root: Path, state: dict[str, Any], metrics: dict[str, Any]) -> list[dict[str, Any]]:
    """Build a Session Snapshot Ledger strictly from the target project's real artifacts.

    Frames always start at ``SES-000`` (empty origin) and end with a live workspace scan frame.
    No AnchorLine-specific historical session data is ever returned for an external project.
    """
    root = Path(root)
    live_files = _scan_live_workspace_files(root, state)

    overall = metrics.get("overall_pct", 0.0) if isinstance(metrics, dict) else 0.0
    verified = metrics.get("overall_verified_pct", 0.0) if isinstance(metrics, dict) else 0.0
    overall = float(overall) if isinstance(overall, (int, float)) else 0.0
    verified = float(verified) if isinstance(verified, (int, float)) else 0.0

    persisted = _load_persisted_sessions(root)
    track_frames = _load_track_sessions(root, live_files)
    if persisted:
        history = persisted + track_frames
    else:
        audits = state.get("change_audits") if isinstance(state.get("change_audits"), list) else []
        history = _frames_from_audits(audits, live_files) if audits else []
        if not history:
            history = _frames_from_git(root, live_files)
        seen_ids = {_text(frame.get("conversation_id")) for frame in history}
        history.extend(frame for frame in track_frames if _text(frame.get("conversation_id")) not in seen_ids)

    sessions: list[dict[str, Any]] = [_empty_session_frame()]
    sessions.extend(history)

    live_idx = len(sessions)
    live_label, live_short = _frame_label(live_idx)
    sessions.append(
        {
            "id": f"SES-{live_idx:03d}",
            "label": f"{live_label} · 当前工作区实时快照",
            "short_label": f"{live_short} 当前实时",
            "timestamp": utc_now_iso()[:16].replace("T", " "),
            "agent": "Live Workspace Scan",
            "conversation_id": "live-workspace-scan",
            "overall_pct": overall,
            "verified_pct": verified,
            "summary": f"当前工作区实时扫描快照（{len(live_files)} 个业务文件，综合 {round(overall, 1)}%）。",
            "files": live_files,
        }
    )
    return sessions
