"""Win32 process liveness and foreground-window sensing for the corner HUD (lazy-safe)."""

from __future__ import annotations

import ctypes
import os
from pathlib import Path
from typing import Any

_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_STILL_ACTIVE = 259


class _RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


class _MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_ulong), ("rcMonitor", _RECT), ("rcWork", _RECT), ("dwFlags", ctypes.c_ulong)]


def query_process_name(pid: int) -> str:
    if os.name != "nt":
        return ""
    try:
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        if not handle:
            return ""
        try:
            buf = ctypes.create_unicode_buffer(1024)
            size = ctypes.c_ulong(1024)
            if not kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
                return ""
            return Path(buf.value).name
        finally:
            kernel32.CloseHandle(handle)
    except (OSError, AttributeError):
        return ""


def is_pid_alive(pid: int, require_python: bool = True) -> bool:
    """Precisely detect a live HUD PID; optionally require a python process name."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if os.name == "nt":
        try:
            kernel32 = ctypes.windll.kernel32
            handle = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
            if not handle:
                return False
            try:
                code = ctypes.c_ulong(0)
                if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                    return False
                if int(code.value) != _STILL_ACTIVE:
                    return False
            finally:
                kernel32.CloseHandle(handle)
        except (OSError, AttributeError):
            return False
        if require_python:
            name = query_process_name(pid).lower()
            return bool(name) and "python" in name
        return True
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def _is_fullscreen_cover(hwnd: int) -> bool:
    try:
        user32 = ctypes.windll.user32
        rect = _RECT()
        if not user32.GetWindowRect(int(hwnd), ctypes.byref(rect)):
            return False
        monitor = user32.MonitorFromWindow(int(hwnd), 2)
        if not monitor:
            return False
        info = _MONITORINFO()
        info.cbSize = ctypes.sizeof(_MONITORINFO)
        if not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            return False
        win_w, win_h = rect.right - rect.left, rect.bottom - rect.top
        mon_w = info.rcMonitor.right - info.rcMonitor.left
        mon_h = info.rcMonitor.bottom - info.rcMonitor.top
        return win_w >= mon_w and win_h >= mon_h
    except (OSError, AttributeError):
        return False


def inspect_foreground_window() -> dict[str, Any]:
    """Return the foreground window record; safe non-Windows default keeps the HUD alive."""
    default = {"hwnd": 0, "pid": os.getpid(), "process_name": "", "title": "", "is_fullscreen_cover": False}
    if os.name != "nt":
        return default
    try:
        user32 = ctypes.windll.user32
        hwnd = int(user32.GetForegroundWindow() or 0)
        if not hwnd:
            return default
        pid = ctypes.c_ulong(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        buf = ctypes.create_unicode_buffer(512)
        user32.GetWindowTextW(hwnd, buf, 512)
        return {
            "hwnd": hwnd,
            "pid": int(pid.value),
            "process_name": query_process_name(int(pid.value)),
            "title": buf.value,
            "is_fullscreen_cover": _is_fullscreen_cover(hwnd),
        }
    except (OSError, AttributeError):
        return default
