"""Idempotent ZCode hook installer (user/workspace scope) plus ``zcode-doctor`` diagnostics."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import time
from pathlib import Path
from typing import Any

from . import zcode_leveldb, zcode_meta
from .corner_hud_win32 import inspect_foreground_window
from .store import BaselineError, list_registered_projects

HOOK_SCRIPT_NAME = "anchorline_zcode_hook.py"
REPO_ROOT = Path(__file__).resolve().parent.parent
TIMEOUT_MS = 8000
STATUS_MESSAGE = "AnchorLine 会话同步"
EVENTS: tuple[tuple[str, str], ...] = (
    ("SessionStart", "session-start"),
    ("UserPromptSubmit", "user-prompt-submit"),
    ("PreToolUse", "pre-tool-use"),
    ("Stop", "stop"),
)


def zcode_cli_dir() -> Path:
    """User-level ZCode CLI dir; ANCHORLINE_ZCODE_CLI_DIR redirects it for tests."""
    raw = os.environ.get("ANCHORLINE_ZCODE_CLI_DIR", "").strip()
    return Path(raw).expanduser() if raw else Path.home() / ".zcode" / "cli"


def plugin_root() -> Path:
    """Installed AnchorLine plugin root (AGY + ZCode share one bundle)."""
    raw = os.environ.get("ANCHORLINE_ZCODE_PLUGIN_DIR", "").strip()
    return Path(raw).expanduser() if raw else Path.home() / ".gemini" / "config" / "plugins" / "anchorline"


def hook_script_path() -> Path:
    return plugin_root() / "hooks" / HOOK_SCRIPT_NAME


def repo_hook_script_path() -> Path:
    return REPO_ROOT / "hooks" / HOOK_SCRIPT_NAME


def _sha256_file(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return ""


def hook_script_fresh() -> bool:
    """True when no repo baseline exists or the installed hook exactly matches the repo source."""
    source = repo_hook_script_path()
    if not source.is_file():
        return True
    target = hook_script_path()
    return target.is_file() and _sha256_file(target) == _sha256_file(source)


def _sync_hook_script() -> bool:
    """Copy the repo's latest hook over a missing/stale installed copy. Returns True when rewrote."""
    source = repo_hook_script_path()
    if not source.is_file():
        return False
    target = hook_script_path()
    if target.is_file() and _sha256_file(target) == _sha256_file(source):
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)
    return True


def config_paths(scope: str, root: str | Path | None = None) -> list[Path]:
    """Paths to merge: workspace config, or user config + the settings mirror when it mirrors hooks."""
    if str(scope).lower() == "workspace":
        return [Path(root or ".").resolve() / ".zcode" / "config.json"]
    cli = zcode_cli_dir()
    paths = [cli / "config.json"]
    mirror = cli / "setting.json"
    try:
        mirror_data = json.loads(mirror.read_text(encoding="utf-8")) if mirror.is_file() else None
    except (OSError, ValueError):
        mirror_data = None
    if isinstance(mirror_data, dict) and "hooks" in mirror_data:
        paths.append(mirror)
    return paths


def _read_config(path: Path) -> dict[str, Any]:
    try:
        if not path.is_file():
            return {}
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BaselineError(f"ZCode 配置不是合法 JSON，已拒绝改写：{path.as_posix()} ({exc})")
    if not isinstance(data, dict):
        raise BaselineError(f"ZCode 配置顶层不是 JSON 对象：{path.as_posix()}")
    return data


def _hook_entry(event_arg: str) -> dict[str, Any]:
    return {
        "type": "process",
        "command": sys.executable,
        "args": [hook_script_path().as_posix(), event_arg],
        "timeoutMs": TIMEOUT_MS,
        "statusMessage": STATUS_MESSAGE,
    }


def _is_anchorline_hook(hook: Any) -> bool:
    if not isinstance(hook, dict):
        return False
    args = hook.get("args") if isinstance(hook.get("args"), list) else []
    return HOOK_SCRIPT_NAME in str(hook.get("command") or "") or any(HOOK_SCRIPT_NAME in str(arg) for arg in args)


def _prune_groups(groups: Any) -> list[dict[str, Any]]:
    """Drop AnchorLine hooks while preserving every foreign hook group (e.g. Orca)."""
    cleaned: list[dict[str, Any]] = []
    for group in groups if isinstance(groups, list) else []:
        if not isinstance(group, dict):
            continue
        hooks = [hook for hook in (group.get("hooks") or []) if isinstance(hook, dict) and not _is_anchorline_hook(hook)]
        if hooks:
            kept = dict(group)
            kept["hooks"] = hooks
            cleaned.append(kept)
    return cleaned


def _anchorline_count(data: dict[str, Any]) -> int:
    hooks = data.get("hooks") if isinstance(data.get("hooks"), dict) else {}
    events = hooks.get("events") if isinstance(hooks.get("events"), dict) else {}
    total = 0
    for groups in events.values():
        for group in groups if isinstance(groups, list) else []:
            for hook in (group.get("hooks") or []) if isinstance(group, dict) else []:
                if _is_anchorline_hook(hook):
                    total += 1
    return total


def _write_config(path: Path, data: dict[str, Any]) -> Path:
    """Backup -> atomic replace -> JSON re-validation, restoring the backup on failure."""
    path.parent.mkdir(parents=True, exist_ok=True)
    backup = Path()
    if path.is_file():
        stamp = time.strftime("%Y%m%d_%H%M%S")
        backup = path.with_name(f"{path.name}.bak.{stamp}")
        suffix = 1
        while backup.exists():
            backup = path.with_name(f"{path.name}.bak.{stamp}-{suffix}")
            suffix += 1
        shutil.copy2(path, backup)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, path)
        json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        if backup.is_file():
            try:
                shutil.copy2(backup, path)
            except OSError:
                pass
        raise BaselineError(f"写入 ZCode Hook 配置失败并已回滚：{path.as_posix()} ({exc})")
    return backup


def install(scope: str = "user", root: str | Path | None = None, uninstall: bool = False,
            dry_run: bool = False, plugin_installed: bool = False) -> dict[str, Any]:
    """Merge (or remove) AnchorLine hook groups in ZCode config; idempotent and backup-safe.

    Plugin sync belongs to the CLI layer (``install-zcode-hooks``) so this module never imports
    ``anchorline.cli`` (CD-011) from its CD-009 ownership.
    """
    scope = "workspace" if str(scope).lower() == "workspace" else "user"
    synced = False
    if not uninstall and not dry_run:
        synced = _sync_hook_script()
    if not uninstall and not hook_script_path().is_file():
        raise BaselineError(
            f"ZCode Hook 运行时缺失：{hook_script_path().as_posix()}。"
            "请先运行 anchorline install-plugin 同步插件包（install-zcode-hooks CLI 会自动同步一次）。"
        )
    files: list[dict[str, Any]] = []
    for path in config_paths(scope, root):
        if uninstall and not path.is_file():
            files.append({"path": path.as_posix(), "skipped": "not_found", "anchorline_hooks": 0})
            continue
        data = _read_config(path)
        hooks = data.get("hooks") if isinstance(data.get("hooks"), dict) else {}
        data["hooks"] = hooks
        if not uninstall:
            hooks["enabled"] = True
        events = hooks.get("events") if isinstance(hooks.get("events"), dict) else {}
        hooks["events"] = events
        for event, event_arg in EVENTS:
            groups = _prune_groups(events.get(event))
            if not uninstall:
                groups.append({"hooks": [_hook_entry(event_arg)]})
            events[event] = groups
        record = {"path": path.as_posix(), "anchorline_hooks": _anchorline_count(data), "dry_run": bool(dry_run)}
        if not dry_run:
            backup = _write_config(path, data)
            record["backup"] = backup.as_posix() if backup else ""
        files.append(record)
    return {
        "ok": True,
        "scope": scope,
        "uninstall": bool(uninstall),
        "dry_run": bool(dry_run),
        "installed": (not uninstall) and (not dry_run),
        "plugin_installed": bool(plugin_installed),
        "hook_script": hook_script_path().as_posix(),
        "hook_script_synced": bool(synced),
        "files": files,
    }


def _check(name: str, ok: bool, detail: str) -> dict[str, Any]:
    return {"name": name, "ok": bool(ok), "detail": str(detail)}


def zcode_doctor(root: str | Path | None = None) -> dict[str, Any]:
    """Eight read-only health checks for the ZCode hook chain; never raises."""
    from .zcode_session_watch import probe_zcode_status

    checks: list[dict[str, Any]] = []
    script = hook_script_path()
    fresh = hook_script_fresh()
    checks.append(_check("hook_script", script.is_file(), script.as_posix()))
    checks.append(_check("hook_script_fresh", fresh, "已安装脚本与本仓源码一致" if fresh else "已安装脚本与本仓源码失步（需重跑 install-zcode-hooks）"))
    checks.append(_check("python", Path(sys.executable).is_file(), sys.executable))

    config = zcode_cli_dir() / "config.json"
    try:
        data = _read_config(config)
    except BaselineError:
        data = {}
    hooks = data.get("hooks") if isinstance(data.get("hooks"), dict) else {}
    events = hooks.get("events") if isinstance(hooks.get("events"), dict) else {}
    missing = [
        event for event, _arg in EVENTS
        if not any(_is_anchorline_hook(hook) for group in (events.get(event) or []) if isinstance(group, dict)
                   for hook in (group.get("hooks") or []))
    ]
    checks.append(_check("config_hooks", bool(hooks) and not missing,
                         "四个事件均已安装" if not missing else f"缺少事件：{', '.join(missing) or '无 hooks 配置'}"))

    mirror = zcode_cli_dir() / "setting.json"
    if not mirror.is_file():
        checks.append(_check("setting_json", True, "未发现（可选镜像）"))
    else:
        try:
            json.loads(mirror.read_text(encoding="utf-8"))
            checks.append(_check("setting_json", True, "可读"))
        except (OSError, ValueError) as exc:
            checks.append(_check("setting_json", False, f"解析失败：{exc}"))

    db = zcode_meta.probe_db()
    checks.append(_check("db", db["ok"], f"{db['detail']} ({db['path']})"))

    ui_state = zcode_meta.read_ui_state()
    workspace = str(ui_state.get("workspace_path") or "")
    leveldb = zcode_leveldb.leveldb_dir()
    session = ""
    try:
        session = zcode_leveldb.read_last_session(workspace) if workspace else ""
    except Exception:
        session = ""
    checks.append(_check("leveldb", leveldb.is_dir(), f"{leveldb.as_posix()} → {session or '未命中会话键'}"))

    foreground = inspect_foreground_window()
    process = str(foreground.get("process_name") or "")
    checks.append(_check("foreground", "zcode" in process.lower(), f"{process or '-'}：{str(foreground.get('title') or '')[:80]}"))

    probe = probe_zcode_status(list_registered_projects())
    active = probe.get("active")
    checks.append(_check("project", bool(active), json.dumps(active, ensure_ascii=False) if active else "未匹配已注册项目"))
    if probe.get("errors"):
        checks.append(_check("probe_errors", False, "；".join(str(item) for item in probe["errors"])))

    mirror_path = zcode_cli_dir() / "setting.json"
    return {
        "ok": all(check["ok"] for check in checks),
        "root": Path(root or ".").resolve().as_posix(),
        "hook_script": script.as_posix(),
        "cli_config": config.as_posix(),
        "setting_json": mirror_path.as_posix(),
        "hook_script_fresh": bool(fresh),
        "checks": checks,
        "probe": probe,
    }
