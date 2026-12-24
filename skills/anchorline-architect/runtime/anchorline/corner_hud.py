"""Corner HUD public facade: pure visibility routing, display fields and runtime re-exports."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from .store import baseline_exists

DEV_PROCESS_NAMES = frozenset(
    {
        "antigravity.exe",
        "code.exe",
        "cursor.exe",
        "windsurf.exe",
        "zcode.exe",
        "pycharm64.exe",
        "idea64.exe",
        "devenv.exe",
        "windowsterminal.exe",
        "wt.exe",
        "powershell.exe",
        "pwsh.exe",
        "cmd.exe",
        "wezterm-gui.exe",
        "alacritty.exe",
        "mintty.exe",
        "claude.exe",
        "codex.exe",
    }
)
BROWSER_PROCESS_NAMES = frozenset({"chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "arc.exe", "opera.exe"})
IDE_CORE_PROCESS_NAMES = frozenset(
    {"antigravity.exe", "code.exe", "cursor.exe", "zcode.exe", "windsurf.exe", "pycharm64.exe", "idea64.exe"}
)
DEV_TITLE_MARKERS = ("antigravity", "zcode", "cursor", "visual studio code")
BROWSER_DEV_TITLE_MARKERS = ("anchorline", "127.0.0.1:189", "localhost:189")


def host_for_process(process_name: str) -> str:
    """Map a foreground process to the hook host that owns its active workspace."""
    low = str(process_name or "").lower()
    if "zcode" in low:
        return "zcode"
    if "antigravity" in low:
        return "antigravity"
    return ""


# ---------------------------------------------------------------------------
# Pure visibility / project routing decision engine
# ---------------------------------------------------------------------------

def _entry_is_valid(entry: dict[str, Any]) -> bool:
    if "baseline_exists" in entry:
        return bool(entry.get("baseline_exists"))
    raw = str(entry.get("project_root", "")).strip()
    return bool(raw) and baseline_exists(Path(raw))


def _valid_roots(registered: list[dict[str, Any]]) -> list[str]:
    roots: list[str] = []
    for item in registered:
        if not isinstance(item, dict):
            continue
        raw = str(item.get("project_root", "")).strip()
        if raw and _entry_is_valid(item):
            roots.append(raw)
    return roots


def _same_root(left: str, right: str) -> bool:
    if not left or not right:
        return False
    try:
        return os.path.normcase(str(Path(left).resolve())) == os.path.normcase(str(Path(right).resolve()))
    except (OSError, ValueError):
        return os.path.normcase(left) == os.path.normcase(right)


def _recent_valid_root(registered: list[dict[str, Any]]) -> str:
    valid = [p for p in registered if isinstance(p, dict) and _entry_is_valid(p)]
    valid.sort(key=lambda p: str(p.get("updated_at", "")), reverse=True)
    return str(valid[0].get("project_root", "")) if valid else ""


def _match_title_project(title: str, registered: list[dict[str, Any]]) -> str:
    low = title.casefold()
    best_root = ""
    best_len = 0
    for item in registered:
        if not isinstance(item, dict) or not _entry_is_valid(item):
            continue
        root = str(item.get("project_root", "")).strip()
        names = [Path(root).name if root else "", str(item.get("project_name", "")).strip()]
        for name in names:
            if name and name.casefold() in low and len(name) > best_len:
                best_root, best_len = root, len(name)
    return best_root


def _is_dev_process(process_name: str, title: str) -> bool:
    proc = process_name.lower()
    low_title = title.casefold()
    if proc in DEV_PROCESS_NAMES:
        return True
    if proc == "electron.exe" and any(marker in low_title for marker in DEV_TITLE_MARKERS):
        return True
    if proc in BROWSER_PROCESS_NAMES:
        return any(marker in low_title for marker in BROWSER_DEV_TITLE_MARKERS)
    return False


def evaluate_visibility_and_project(
    fg_info: dict[str, Any],
    *,
    self_pid: int,
    hud_interacting: bool,
    visibility_mode: str,
    registered_projects: list[dict[str, Any]],
    active_ws: dict[str, Any],
    current_root: str = "",
) -> dict[str, Any]:
    """Pure decision helper returning {'should_show', 'project_root', 'reason'}."""
    valid_roots = _valid_roots(registered_projects)
    active_root = str(active_ws.get("project_root", "")).strip()
    active_valid = (
        bool(active_root)
        and (active_ws.get("has_baseline") is True or baseline_exists(Path(active_root)))
    ) or any(_same_root(active_root, root) for root in valid_roots)
    current_valid = any(_same_root(current_root, root) for root in valid_roots) or (
        bool(current_root) and baseline_exists(Path(current_root))
    )
    recent_root = _recent_valid_root(registered_projects)

    def preferred_root() -> str:
        if active_valid and active_root:
            return active_root
        if current_valid:
            return current_root
        return recent_root

    pid = int(fg_info.get("pid") or 0)
    if hud_interacting or (pid > 0 and pid == int(self_pid)):
        return {"should_show": True, "project_root": preferred_root(), "reason": "self_exempt"}

    process_name = str(fg_info.get("process_name", "")).lower()
    title = str(fg_info.get("title", ""))
    is_dev = _is_dev_process(process_name, title)
    if is_dev:
        matched = _match_title_project(title, registered_projects)
        if matched:
            return {"should_show": True, "project_root": matched, "reason": "title_project_match"}

    if active_ws.get("has_baseline") is False:
        return {"should_show": False, "project_root": "", "reason": "no_baseline_workspace"}

    if bool(fg_info.get("is_fullscreen_cover")) and process_name not in IDE_CORE_PROCESS_NAMES:
        return {"should_show": False, "project_root": preferred_root(), "reason": "fullscreen_external"}

    if is_dev:
        root = preferred_root()
        return {"should_show": bool(root), "project_root": root, "reason": "dev_window" if root else "no_project"}

    if str(visibility_mode).lower() == "always":
        root = preferred_root()
        return {"should_show": bool(root), "project_root": root, "reason": "always_mode" if root else "no_project"}

    root = preferred_root()
    return {
        "should_show": False,
        "project_root": root,
        "reason": "non_dev_foreground" if root else "no_project",
    }


# ---------------------------------------------------------------------------
# Shared compact display fields (Qt widget and Tk fallback)
# ---------------------------------------------------------------------------

def hud_display_fields(bundle: dict[str, Any] | None) -> dict[str, Any]:
    """Derive the compact pill strings shared by the Qt widget and the Tk fallback."""
    data = bundle or {}
    if not data.get("initialized"):
        return {
            "lock": "AnchorLine",
            "pct": "--",
            "focus": "焦点未认领",
            "gate": "门禁 0/8",
            "overall_pct": 0.0,
            "verified_pct": 0.0,
        }
    metrics = data.get("metrics", {}) or {}
    overall = float(metrics.get("overall_pct", 0.0) or 0.0)
    verified = float(metrics.get("overall_verified_pct", 0.0) or 0.0)
    lock = f"{data.get('baseline_version', 'v1.0')} · LOCKED" if data.get("locked") else "草稿 DRAFT"
    pending = int(data.get("pending_amendment_count", 0) or 0)
    active = list((data.get("focus", {}) or {}).get("active_node_ids", []) or [])
    if pending > 0:
        focus = f"待拍板({pending})"
    elif active:
        focus = "焦点 " + str(active[0]) + (f" +{len(active) - 1}" if len(active) > 1 else "")
    else:
        focus = "焦点未认领"
    counts = data.get("gate_counts", {}) or {}
    total = int(counts.get("total", 8) or 8)
    passed = int(counts.get("pass", 0) or 0)
    if data.get("path_compliance_verdict") == "NON_COMPLIANT_DRIFT_BLOCKED":
        gate = "漂移阻断"
    else:
        gate = f"门禁 {passed}/{total}"
    return {
        "lock": lock,
        "pct": f"{overall:.0f}% · 验{verified:.0f}%",
        "focus": focus,
        "gate": gate,
        "overall_pct": overall,
        "verified_pct": verified,
    }


# ---------------------------------------------------------------------------
# Runtime re-exports (implementation in corner_hud_runtime / corner_hud_tk)
# ---------------------------------------------------------------------------

from .corner_hud_runtime import (  # noqa: E402,F401  (late import avoids cycles)
    DEFAULT_HUD_PREFS,
    HUD_CODE_FINGERPRINT,
    active_workspace_path,
    ensure_corner_hud_running,
    hud_command_path,
    hud_prefs_path,
    hud_record_path,
    inspect_foreground_window,
    is_pid_alive,
    load_hud_prefs,
    read_active_workspace,
    read_hud_record,
    run_corner_hud,
    save_hud_prefs,
    send_hud_command,
    spawn_corner_hud_nonblocking,
    stop_corner_hud,
    write_active_workspace,
)
from .corner_hud_sessions import (  # noqa: E402,F401
    build_multisession_hud_bundle,
    get_session_focus,
    read_session_tracks,
    record_session_focus,
    record_session_turn_end,
    record_session_turn_start,
    resolve_agy_conversation_meta,
    resolve_followed_session,
    session_tracks_path,
    snapshot_workspace_files,
)
from .corner_hud_tk import run_tk_fallback_hud  # noqa: E402,F401
