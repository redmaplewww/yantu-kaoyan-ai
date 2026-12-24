"""Corner HUD runtime: daemon lifecycle, code fingerprint hot-upgrade and HUD record IO."""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from .corner_hud_tracks import (
    ACTIVE_WORKSPACE_FILE,
    DEFAULT_HUD_PREFS,
    HUD_COMMAND_FILE,
    HUD_PREFS_FILE,
    active_workspace_path,
    hud_command_path,
    hud_prefs_path,
    load_hud_prefs,
    plugin_path,
    read_active_workspace,
    read_json,
    save_hud_prefs,
    send_hud_command,
    write_active_workspace,
    write_json_atomic,
)
from .corner_hud_win32 import inspect_foreground_window, is_pid_alive, query_process_name as _query_process_name
from .store import baseline_exists, list_registered_projects, register_project_in_hub, utc_now_iso

HUD_RECORD_FILE = "hud.json"
HUD_PIDS_FILE = "hud_pids.json"
_SINGLETON_HANDLE: Any = None
_SINGLETON_PREFIX = "Local\\AnchorLineCornerHud_"
__all__ = [
    "ACTIVE_WORKSPACE_FILE", "DEFAULT_HUD_PREFS", "HUD_COMMAND_FILE", "HUD_CODE_FINGERPRINT",
    "HUD_PREFS_FILE", "active_workspace_path", "ensure_corner_hud_running", "hud_command_path",
    "hud_prefs_path", "hud_record_path", "inspect_foreground_window", "is_pid_alive", "load_hud_prefs",
    "read_active_workspace", "read_hud_record", "run_corner_hud", "save_hud_prefs", "send_hud_command",
    "spawn_corner_hud_nonblocking", "stop_corner_hud", "write_active_workspace",
]


def _compute_hud_code_fingerprint() -> str:
    digest = hashlib.sha256()
    for path in sorted(Path(__file__).resolve().parent.glob("corner_hud*.py")):
        try:
            payload = path.read_bytes()
        except OSError:
            continue
        digest.update(path.name.encode("utf-8"))
        digest.update(str(len(payload)).encode("ascii"))
        digest.update(payload)
    return digest.hexdigest()[:12]


HUD_CODE_FINGERPRINT = _compute_hud_code_fingerprint()


def hud_record_path() -> Path:
    return plugin_path(HUD_RECORD_FILE)


def hud_pids_path() -> Path:
    return plugin_path(HUD_PIDS_FILE)


def _read_hud_pids() -> list[int]:
    raw = read_json(hud_pids_path()).get("pids")
    return [int(x) for x in raw if str(x).isdigit()] if isinstance(raw, list) else []


def _alive_hud_pids() -> list[int]:
    return [pid for pid in _read_hud_pids() if pid > 0 and is_pid_alive(pid)]


def _register_hud_pid(pid: int | None = None) -> None:
    pids = [p for p in _read_hud_pids() if p != os.getpid() and is_pid_alive(p)] + [int(pid or os.getpid())]
    write_json_atomic(hud_pids_path(), {"pids": pids, "updated_at": utc_now_iso()})


def _unregister_hud_pid(pid: int | None = None) -> None:
    pids = [p for p in _read_hud_pids() if p != int(pid or os.getpid())]
    if pids:
        write_json_atomic(hud_pids_path(), {"pids": pids, "updated_at": utc_now_iso()})
    else:
        try: hud_pids_path().unlink(missing_ok=True)
        except OSError: pass


def _acquire_hud_singleton() -> bool:
    """One HUD per Windows session; a named mutex survives record-file loss and spawn races."""
    global _SINGLETON_HANDLE
    if os.name != "nt":
        return True
    try:
        import ctypes; kernel32 = ctypes.windll.kernel32
        key = hashlib.sha1(str(hud_record_path().parent).encode("utf-8")).hexdigest()[:12]
        handle = kernel32.CreateMutexW(None, False, _SINGLETON_PREFIX + key)
        if not handle: return True
        if int(kernel32.GetLastError()) == 183:  # ERROR_ALREADY_EXISTS
            kernel32.CloseHandle(handle); return False
        _SINGLETON_HANDLE = handle
        return True
    except Exception:
        return True


def read_hud_record() -> dict[str, Any]:
    return read_json(hud_record_path())


def _spawn_lock_path() -> Path:
    return plugin_path("hud_spawn.lock")


def _acquire_spawn_lock(timeout_sec: float = 3.0) -> bool:
    lock, deadline = _spawn_lock_path(), time.monotonic() + max(0.0, float(timeout_sec))
    while True:
        try:
            fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            try:
                os.write(fd, f"{os.getpid()} {time.time()}".encode("ascii"))
            finally:
                os.close(fd)
            return True
        except FileExistsError:
            try:
                if time.time() - lock.stat().st_mtime > 30:
                    lock.unlink(missing_ok=True)
                    continue
            except OSError:
                pass
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.05)


def _release_spawn_lock() -> None:
    try:
        _spawn_lock_path().unlink(missing_ok=True)
    except OSError:
        pass


def _spawn_hud_process(project_root: Path | None) -> subprocess.Popen[Any]:
    script = Path(__file__).resolve().parent.parent / "scripts" / "run_corner_hud.py"
    if not script.is_file():
        raise FileNotFoundError(f"corner hud launcher missing: {script}")
    exe = sys.executable
    pythonw = Path(exe).with_name("pythonw.exe")
    if pythonw.is_file():
        exe = str(pythonw)
    cmd = [exe, str(script)] + (["--root", str(project_root)] if project_root is not None else [])
    flags = 0
    if os.name == "nt":
        flags = (
            getattr(subprocess, "DETACHED_PROCESS", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            | getattr(subprocess, "CREATE_NO_WINDOW", 0)
        )
    return subprocess.Popen(
        cmd, cwd=str(script.parent.parent), env=os.environ.copy(),
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=flags, close_fds=True,
    )


def _live_hud() -> tuple[int, dict[str, Any]]:
    record = read_hud_record()
    pid = int(record.get("pid", 0) or 0)
    return (pid, record) if pid > 0 and is_pid_alive(pid) else (0, record)


def _send_controls(show_mode: str | None, zoom_pct: int | None, session_id: str | None) -> None:
    if show_mode and not (zoom_pct or session_id):
        send_hud_command("set_mode", mode=show_mode)
        return
    if show_mode or zoom_pct or session_id:
        payload: dict[str, Any] = {}
        if show_mode:
            payload["mode"] = show_mode
        if zoom_pct:
            payload["zoom_pct"] = int(zoom_pct)
        if session_id:
            payload["session_id"] = str(session_id)
        send_hud_command("apply_controls", **payload)


def _await_live_record(timeout_sec: float, spawned: bool) -> dict[str, Any] | None:
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        time.sleep(0.1)
        pid, live = _live_hud()
        if pid and str(live.get("code_fingerprint", "")) == HUD_CODE_FINGERPRINT:
            return {
                "ok": True, "running": True, "pid": pid, "spawned": spawned,
                "backend": str(live.get("backend", "")), "project_root": str(live.get("project_root", "")),
                "code_fingerprint": HUD_CODE_FINGERPRINT,
            }
    return None


def ensure_corner_hud_running(
    project_root: str | Path | None = None,
    show_mode: str | None = None,
    visibility_mode: str | None = None,
    zoom_pct: int | None = None,
    session_id: str | None = None,
) -> dict[str, Any]:
    """Ensure one current-code HUD daemon; replace a stale daemon after code fingerprint changes."""
    if os.environ.get("ANCHORLINE_DISABLE_HUD") == "1":
        return {"ok": False, "running": False, "reason": "disabled_by_env"}
    root: Path | None = None
    if project_root:
        candidate = Path(project_root)
        if baseline_exists(candidate):
            root = candidate.resolve()
            try:
                register_project_in_hub(root)
            except Exception:
                pass
            from .corner_hud import host_for_process
            host = host_for_process(str(inspect_foreground_window().get("process_name") or ""))
            write_active_workspace(root, True, active_session_id=session_id or "", host=host)
    if visibility_mode:
        save_hud_prefs({"visibility_mode": visibility_mode})
    if zoom_pct:
        save_hud_prefs({"zoom_pct": int(zoom_pct)})
    if not _acquire_spawn_lock(3.0):
        waited = _await_live_record(2.5, spawned=False)
        if waited:
            return waited
        return {"ok": False, "running": False, "reason": "spawn_lock_busy"}
    try:
        pid, live = _live_hud()
        if not pid and _alive_hud_pids():
            stop_corner_hud()
            pid, live = _live_hud()
        if pid and str(live.get("code_fingerprint", "")) == HUD_CODE_FINGERPRINT:
            _send_controls(show_mode, zoom_pct, session_id)
            return {
                "ok": True, "running": True, "pid": pid, "spawned": False,
                "backend": str(live.get("backend", "")), "project_root": str(live.get("project_root", "")),
                "code_fingerprint": HUD_CODE_FINGERPRINT,
            }
        if pid:
            stop_corner_hud()
        _send_controls(show_mode, zoom_pct, session_id)
        try:
            proc = _spawn_hud_process(root)
        except (OSError, FileNotFoundError) as exc:
            return {"ok": False, "running": False, "reason": f"spawn_failed: {exc}"}
        waited = _await_live_record(2.5, spawned=True)
        if waited:
            return waited
        if proc.poll() is None:
            return {"ok": True, "running": True, "pid": proc.pid, "spawned": True, "backend": "", "project_root": str(root or "")}
        return {"ok": False, "running": False, "reason": "spawn_exited", "returncode": proc.returncode}
    finally:
        _release_spawn_lock()


def spawn_corner_hud_nonblocking(project_root: Path) -> None:
    """Hook fast-path: never waits for readiness; hot-replaces stale code fingerprints."""
    try:
        if os.environ.get("ANCHORLINE_DISABLE_HUD") == "1":
            return
        pid, live = _live_hud()
        if pid and str(live.get("code_fingerprint", "")) == HUD_CODE_FINGERPRINT:
            return
        if _alive_hud_pids():
            return
        if not _acquire_spawn_lock(0.0):
            return
        try:
            pid, live = _live_hud()
            if pid and str(live.get("code_fingerprint", "")) == HUD_CODE_FINGERPRINT:
                return
            if pid:
                stop_corner_hud()
            _spawn_hud_process(Path(project_root) if project_root else None)
        finally:
            _release_spawn_lock()
    except Exception:
        return


def stop_corner_hud() -> dict[str, Any]:
    """Stop every AnchorLine HUD process we registered, plus the recorded PID fallback."""
    record = read_hud_record()
    recorded = int(record.get("pid", 0) or 0)
    targets = {p for p in _read_hud_pids() if p > 0 and p != os.getpid()} | ({recorded} if recorded > 0 and recorded != os.getpid() else set())
    alive = [p for p in targets if is_pid_alive(p)]
    if recorded > 0 and is_pid_alive(recorded):
        send_hud_command("quit")
    deadline = time.monotonic() + 1.0
    while alive and time.monotonic() < deadline:
        alive = [p for p in alive if is_pid_alive(p)]; time.sleep(0.05)
    terminated = False
    for pid in alive:
        try:
            os.kill(pid, 15)
            terminated = True
        except OSError:
            pass
    deadline = time.monotonic() + 1.0
    while alive and time.monotonic() < deadline:
        alive = [p for p in alive if is_pid_alive(p)]; time.sleep(0.05)
    for path in (hud_record_path(), hud_command_path(), hud_pids_path()):
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
    return {"ok": True, "running": False, "pid": recorded, "terminated": terminated, "stopped_pids": sorted(targets)}



def _pick_initial_root(initial_root: str | Path | None) -> Path | None:
    if initial_root:
        return Path(initial_root).resolve()
    ws_root = str(read_active_workspace().get("project_root", "")).strip()
    if ws_root and baseline_exists(Path(ws_root)):
        return Path(ws_root).resolve()
    for item in list_registered_projects():
        raw = str(item.get("project_root", "")).strip()
        if raw and baseline_exists(Path(raw)):
            return Path(raw).resolve()
    return None


def _write_hud_record(backend: str, root: Path | None) -> None:
    previous = read_hud_record()
    write_json_atomic(
        hud_record_path(),
        {
            "pid": os.getpid(),
            "started_at": utc_now_iso(),
            "backend": backend,
            "project_root": root.as_posix() if root else "",
            "code_fingerprint": HUD_CODE_FINGERPRINT,
            "control_seq": int(previous.get("control_seq", 0) or 0),
        },
    )


def _clear_hud_record_if_own() -> None:
    record = read_hud_record()
    if int(record.get("pid", 0) or 0) == os.getpid():
        try:
            hud_record_path().unlink()
        except OSError:
            pass


def run_corner_hud(initial_root: str | Path | None = None) -> int:
    """Run exactly one HUD per Windows session; duplicate or stale launches exit quietly."""
    if not _acquire_hud_singleton():
        return 0
    _register_hud_pid()
    try:
        return _run_corner_hud_backend(initial_root)
    finally:
        _clear_hud_record_if_own()
        _unregister_hud_pid()


def _run_corner_hud_backend(initial_root: str | Path | None = None) -> int:
    """Run the HUD; prefer the PySide6 widget and fall back to the tkinter capsule on failure."""
    root = _pick_initial_root(initial_root)
    try:
        from .corner_hud_qt import run_qt_corner_hud
    except Exception:
        run_qt_corner_hud = None
    if run_qt_corner_hud is not None:
        _write_hud_record("qt", root)
        try:
            return int(run_qt_corner_hud(root))
        except Exception:
            pass
    from .corner_hud_tk import run_tk_fallback_hud
    _write_hud_record("tk", root)
    return int(run_tk_fallback_hud(root))
