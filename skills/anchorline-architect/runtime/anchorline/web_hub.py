"""Single-port, multi-project local real-time Web hub (127.0.0.1 only) for AnchorLine.

Pure Python 3.10+ standard library. Provides REST bundle/query APIs, four CSRF-protected write-back
endpoints, an SSE live channel and a background daemon bootstrap helper.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from fnmatch import fnmatch
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, unquote, urlsplit

from . import __version__ as ANCHORLINE_VERSION
from .audit import audit_project_changes, build_file_diff_hunk, inspect_references_and_forensics
from .capsule_ui import build_capsule_bundle  # noqa: F401  (re-exported convenience)
from .corner_hud_turns import build_web_live_sessions_payload
from .diagrams import (
    build_interactive_graph_data,
    render_flowchart_mermaid,
    render_mindmap_mermaid,
)
from .diagrams_v11 import render_rich_flowchart_svg, render_rich_mindmap_svg
from .docs_gen import check_artifacts_freshness
from .schema import (
    PATH_COMPLIANCE_VERDICTS,
    STATUS_LABELS_ZH,
    USAGE_LOGIC_VERDICTS,
    compute_progress_and_direction,
    dir_matches_sandbox,
    normalize_rel_path,
    utc_now_iso,
)
from .session_trace import build_session_history_ledger, enrich_state_plain_metadata
from .store import (
    BaselineError,
    baseline_exists,
    decide_pending_amendment,
    list_registered_projects,
    load_baseline,
    lock_supreme_baseline,
    reconcile_physical_anchors,
    register_project_in_hub,
    resolve_plugin_data_dir,
    set_annotation_active,
    set_current_focus,
    upsert_annotation,
)
from .workbench import render_all_project_artifacts

HUB_HOST = "127.0.0.1"
DEFAULT_PORT = 18920
PORT_SCAN_END = 18935
HUB_FILE_NAME = "hub.json"
HUB_LOCK_FILE_NAME = "hub.lock"
HUB_INSTANCE_ID = secrets.token_hex(6)
SSE_HEARTBEAT_SEC = 15.0
SOURCE_MAX_BYTES = 131072
SOURCE_WINDOW_LINES = 160
SENSITIVE_SOURCE_PATTERNS = (
    ".env", ".env.*", "*.pem", "*.key", "*.pfx", "*.p12", "*.kdbx", "*secret*", "*credential*",
)


# Every hot module that can change rendered HTML/JS/CSS must invalidate a running hub.
# Includes all six ``workbench*.py`` modules so the online console and the offline
# ``.anchorline/WORKBENCH.html`` can never drift apart while a stale daemon stays alive.
CODE_FINGERPRINT_FILES: tuple[str, ...] = (
    "web_hub.py",
    "web_hub_ui.py",
    "web_hub_views.py",
    "workbench.py",
    "workbench_bundle.py",
    "workbench_styles.py",
    "workbench_canvas_js.py",
    "workbench_views_core_js.py",
    "workbench_views_gov_js.py",
    "diagrams_v11.py",
    "session_trace.py",
)


def code_fingerprint() -> str:
    """Content fingerprint of the hot UI/engine modules so stale hubs can be detected."""
    here = Path(__file__).resolve().parent
    digest = hashlib.sha256()
    for name in CODE_FINGERPRINT_FILES:
        path = here / name
        try:
            digest.update(name.encode("utf-8"))
            digest.update(path.read_bytes())
        except OSError:
            digest.update(b"<missing>")
    return digest.hexdigest()[:12]


# ---------------------------------------------------------------------------
# Small IO helpers
# ---------------------------------------------------------------------------

def _atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=".hub-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(payload)
        for attempt in range(8):
            try:
                os.replace(tmp_name, str(path))
                return
            except PermissionError:
                if attempt == 7:
                    raise
                time.sleep(0.025 * (attempt + 1))
    finally:
        try:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
        except OSError:
            pass


def hub_record_path() -> Path:
    return resolve_plugin_data_dir() / HUB_FILE_NAME


def read_hub_record() -> dict[str, Any]:
    path = hub_record_path()
    try:
        if not path.is_file():
            return {}
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _write_hub_record(record: dict[str, Any]) -> None:
    _atomic_write_json(hub_record_path(), record)


def _hub_health(port: int, timeout: float = 0.8) -> dict[str, Any]:
    if not port:
        return {}
    try:
        with urllib.request.urlopen(f"http://{HUB_HOST}:{port}/api/health", timeout=timeout) as resp:
            if resp.status != 200:
                return {}
            payload = json.loads(resp.read().decode("utf-8", errors="replace"))
            return payload if isinstance(payload, dict) and payload.get("ok") else {}
    except (OSError, urllib.error.URLError, ValueError, json.JSONDecodeError):
        return {}


def _health_ok(port: int, timeout: float = 0.8) -> bool:
    return bool(_hub_health(port, timeout=timeout))


@contextmanager
def _hub_start_lock(timeout_sec: float = 25.0):
    """Cross-process lock so concurrent MCP clients never spawn two hub daemons."""
    lock_file = resolve_plugin_data_dir() / HUB_LOCK_FILE_NAME
    deadline = time.monotonic() + timeout_sec
    fd: int | None = None
    while True:
        try:
            fd = os.open(str(lock_file), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, f"{os.getpid()} {utc_now_iso()}\n".encode("utf-8"))
            break
        except FileExistsError:
            try:
                if time.time() - lock_file.stat().st_mtime > 120.0:
                    lock_file.unlink(missing_ok=True)
                    continue
            except OSError:
                pass
            if time.monotonic() >= deadline:
                raise RuntimeError(f"无法获取 Web Hub 启动锁: {lock_file}（请检查是否有并发启动进程）")
            time.sleep(0.2)
    try:
        yield
    finally:
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
        try:
            lock_file.unlink(missing_ok=True)
        except OSError:
            pass


def _terminate_hub_process(pid: int) -> None:
    if not pid or pid == os.getpid():
        return
    try:
        os.kill(int(pid), signal.SIGTERM)
    except (OSError, ValueError):
        return


# ---------------------------------------------------------------------------
# Project bundle
# ---------------------------------------------------------------------------

def _project_record(project_root: Path) -> dict[str, Any]:
    for record in list_registered_projects():
        try:
            if Path(str(record.get("project_root", ""))).resolve() == project_root:
                return record
        except OSError:
            continue
    return {}


def resolve_project_by_id(project_id: str) -> tuple[Path | None, dict[str, Any]]:
    pid = unquote(str(project_id or "")).strip()
    if not pid:
        return None, {}
    for record in list_registered_projects():
        if str(record.get("project_id", "")) == pid:
            raw_root = str(record.get("project_root", "")).strip()
            if not raw_root:
                continue
            root = Path(raw_root)
            try:
                root = root.resolve()
            except OSError:
                continue
            if baseline_exists(root):
                return root, record
    return None, {}


def _companion_docs_summary(root: Path, freshness: dict[str, Any]) -> dict[str, Any]:
    docs_root = root / ".anchorline" / "docs"
    entries: dict[str, Any] = {}
    for name, status in (freshness.get("docs") or {}).items():
        entries[name] = {"status": status, "path": (docs_root / name).as_posix()}
    return {
        "root": docs_root.as_posix(),
        "index": (docs_root / "README.md").as_posix(),
        "documents": entries,
    }


_MAX_COMPANION_DOC_BYTES = 200 * 1024


def _companion_docs_text(root: Path) -> dict[str, str]:
    """Read ``.anchorline/docs/*.md`` bodies (single file capped at 200KB) for Tab 2 inline reading."""
    docs_text: dict[str, str] = {}
    docs_root = root / ".anchorline" / "docs"
    if not docs_root.is_dir():
        return docs_text
    for md_file in sorted(docs_root.glob("*.md")):
        try:
            if md_file.stat().st_size > _MAX_COMPANION_DOC_BYTES:
                continue
            docs_text[md_file.name] = md_file.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
    return docs_text


def build_project_bundle(project_root: str | Path) -> dict[str, Any]:
    """Full real-time data package consumed by the five-view Web console."""
    root = Path(project_root).resolve()
    if not baseline_exists(root):
        return {"ok": False, "initialized": False, "project_root": root.as_posix(), "error": "baseline.json missing"}

    raw_state = load_baseline(root)
    state = enrich_state_plain_metadata(raw_state)
    metrics = compute_progress_and_direction(state)
    live_audit = audit_project_changes(root, diff_scope="working", record_to_ledger=False)
    forensics = inspect_references_and_forensics(root, state)
    # Freshness/`source_sha256` must stay bound to the RAW baseline snapshot (display-only plain
    # fields are not persisted and must never make PATH-02 report a false stale).
    freshness = check_artifacts_freshness(root, raw_state)
    anchor_reconcile = live_audit.get("anchor_reconcile") or reconcile_physical_anchors(root, state)
    interactive_graph = build_interactive_graph_data(
        state,
        delta_audit=live_audit,
        anchor_reconcile=anchor_reconcile,
    )

    flowchart_svg = render_rich_flowchart_svg(
        state, slug="hub-flowchart", anchor_reconcile=anchor_reconcile
    )
    mindmap_svg = render_rich_mindmap_svg(
        state, slug="hub-mindmap", anchor_reconcile=anchor_reconcile
    )
    delta_svg = render_rich_flowchart_svg(
        state,
        delta_audit=live_audit,
        slug="hub-delta",
        anchor_reconcile=anchor_reconcile,
    )
    sessions = build_session_history_ledger(root, state, metrics)

    return {
        "ok": True,
        "initialized": True,
        "project_id": state.get("meta", {}).get("project_id", ""),
        "project_root": root.as_posix(),
        "project_record": _project_record(root),
        "generated_at": utc_now_iso(),
        "source_sha256": freshness.get("source_sha256", ""),
        "state": state,
        "raw_revision": raw_state.get("meta", {}).get("revision", 1),
        "meta": state.get("meta", {}),
        "metrics": metrics,
        "live_audit": live_audit,
        "forensics": forensics,
        "freshness": freshness,
        "anchor_reconcile": anchor_reconcile,
        "interactive_graph": interactive_graph,
        "sessions": sessions,
        "live_sessions": build_web_live_sessions_payload(root, state),
        "svgs": {
            "flowchart": flowchart_svg,
            "mindmap": mindmap_svg,
            "delta": delta_svg,
        },
        "mermaids": {
            "flowchart": render_flowchart_mermaid(state, delta_audit=live_audit),
            "mindmap": render_mindmap_mermaid(state),
        },
        "companion_docs": _companion_docs_summary(root, freshness),
        "companion_docs_text": _companion_docs_text(root),
        "labels": {
            "status": STATUS_LABELS_ZH,
            "usage_verdicts": USAGE_LOGIC_VERDICTS,
            "path_verdicts": PATH_COMPLIANCE_VERDICTS,
        },
    }


def _project_signature(root: Path) -> tuple[Any, ...]:
    """Cheap fingerprint: baseline stat + revision + bounded worktree metadata scan."""
    baseline = root / ".anchorline" / "baseline.json"
    sandbox_patterns: list[str] = []
    try:
        st = baseline.stat()
        revision = 0
        try:
            baseline_data = json.loads(baseline.read_text(encoding="utf-8"))
            revision = int(baseline_data.get("meta", {}).get("revision", 0))
            sandbox_patterns = [
                str(p) for p in (baseline_data.get("meta", {}).get("sandbox_whitelist") or [])
                if str(p).strip()
            ]
        except (OSError, json.JSONDecodeError, ValueError):
            revision = 0
        parts: list[Any] = [st.st_mtime_ns, st.st_size, revision]
    except OSError:
        parts = [0, 0, 0]

    # Git ref/index and rendered docs must also invalidate the live view.
    for extra in (root / ".git" / "HEAD", root / ".git" / "index", root / ".anchorline" / "session_tracks.json"):
        try:
            est = extra.stat()
            parts.append((extra.as_posix(), est.st_mtime_ns, est.st_size))
        except OSError:
            parts.append((extra.as_posix(), 0, 0))
    try:
        parts.append(("docs-mtime", (root / ".anchorline" / "docs").stat().st_mtime_ns))
    except OSError:
        parts.append(("docs-mtime", 0))

    skip_dirs = {".git", ".anchorline", "__pycache__", ".agents", "node_modules", ".venv", "venv", "dist", "build"}
    scanned = 0
    for current, dirnames, filenames in os.walk(root):
        current_path = Path(current)
        dirnames[:] = sorted(
            d for d in dirnames
            if d not in skip_dirs
            and not dir_matches_sandbox(normalize_rel_path(str((current_path / d).relative_to(root))), sandbox_patterns)
        )
        for fname in sorted(filenames):
            full = Path(current) / fname
            try:
                rel = normalize_rel_path(str(full.relative_to(root)))
                fst = full.stat()
            except (OSError, ValueError):
                continue
            parts.append((rel, fst.st_mtime_ns, fst.st_size))
            scanned += 1
            if scanned >= 2000:
                break
        if scanned >= 2000:
            break
    return tuple(parts)


# ---------------------------------------------------------------------------
# HTTP server
# ---------------------------------------------------------------------------

class WebHubServer(ThreadingHTTPServer):
    """ThreadingHTTPServer bound to loopback with a per-instance CSRF token."""

    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, server_address: tuple[str, int], handler_class: type[BaseHTTPRequestHandler] | None = None):
        super().__init__(server_address, handler_class or HubRequestHandler)
        self.csrf_token = secrets.token_hex(24)
        self.started_at = utc_now_iso()
        self.stop_event = threading.Event()
        self._record = {
            "pid": os.getpid(),
            "host": HUB_HOST,
            "port": int(self.server_address[1]),
            "url": f"http://{HUB_HOST}:{int(self.server_address[1])}",
            "csrf_token": self.csrf_token,
            "started_at": self.started_at,
            "version": ANCHORLINE_VERSION,
            "instance_id": HUB_INSTANCE_ID,
            "code_fingerprint": code_fingerprint(),
            "data_dir": str(resolve_plugin_data_dir()),
        }
        _write_hub_record(self._record)

    def shutdown(self) -> None:  # pragma: no cover - exercised by tests
        self.stop_event.set()
        super().shutdown()


class HubRequestHandler(BaseHTTPRequestHandler):
    server_version = "AnchorLineHub/1.0"
    protocol_version = "HTTP/1.1"

    # -- low level helpers -------------------------------------------------
    def log_message(self, fmt: str, *args: Any) -> None:  # silence test output
        return

    @property
    def _hub(self) -> WebHubServer:
        return self.server  # type: ignore[return-value]

    def _json(self, payload: dict[str, Any], status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _html(self, html: str) -> None:
        body = html.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _read_json_body(self) -> dict[str, Any]:
        try:
            length = int(self.headers.get("Content-Length", "0") or "0")
        except ValueError:
            length = 0
        if length <= 0 or length > 2 * 1024 * 1024:
            return {}
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
            return data if isinstance(data, dict) else {}
        except (UnicodeDecodeError, json.JSONDecodeError):
            return {}

    def _csrf_ok(self) -> bool:
        token = self.headers.get("X-AnchorLine-Token", "")
        if not token or token != self._hub.csrf_token:
            return False
        origin = self.headers.get("Origin")
        if origin:
            try:
                host = urlsplit(origin).hostname
            except ValueError:
                return False
            if host not in ("127.0.0.1", "localhost", "::1"):
                return False
        return True

    def _reject_csrf(self) -> None:
        # Drain the request body before responding: an unread POST body on Windows loopback
        # makes the client see WinError 10053 / ConnectionAbortedError when the socket closes.
        try:
            length = int(self.headers.get("Content-Length", "0") or "0")
        except (TypeError, ValueError):
            length = 0
        remaining = max(0, min(length, 65536))
        try:
            while remaining > 0:
                chunk = self.rfile.read(min(remaining, 16384))
                if not chunk:
                    break
                remaining -= len(chunk)
        except (OSError, ValueError):
            pass
        self._json({"ok": False, "error": "CSRF or Origin rejected"}, status=403)

    def _host_ok(self) -> bool:
        """Loopback-only Host allow-list (defeats DNS-rebinding style cross-host reads)."""
        raw = str(self.headers.get("Host", "") or "").strip()
        if not raw:
            return False
        try:
            hostname = urlsplit("//" + raw).hostname
        except ValueError:
            return False
        return hostname in ("127.0.0.1", "localhost", "::1")

    def _resolve_safe_source(self, root: Path, raw_path: str) -> tuple[str, Path] | None:
        """Return (normalized rel path, resolved target) or None when any sandbox rule rejects it."""
        if not raw_path or "\x00" in raw_path:
            return None
        candidate = Path(raw_path)
        if candidate.is_absolute() or raw_path.startswith(("/", "\\")):
            return None
        rel = normalize_rel_path(raw_path)
        if not rel:
            return None
        parts = rel.split("/")
        if ".git" in parts:
            return None
        lowered = rel.lower()
        name = Path(rel).name.lower()
        if any(fnmatch(name, pat) or fnmatch(lowered, pat) for pat in SENSITIVE_SOURCE_PATTERNS):
            return None
        try:
            target = (root / rel).resolve()
            target.relative_to(root.resolve())
        except (OSError, ValueError):
            return None
        return rel, target

    def _serve_source(self, root: Path, raw_path: str, line_no: int) -> None:
        resolved = self._resolve_safe_source(root, raw_path)
        if resolved is None:
            self._json({"ok": False, "error": "source path rejected"}, status=403)
            return
        rel, target = resolved
        if not target.is_file():
            self._json({"ok": False, "error": "source not found"}, status=404)
            return
        try:
            raw = target.read_bytes()[:SOURCE_MAX_BYTES]
        except OSError:
            self._json({"ok": False, "error": "source unreadable"}, status=404)
            return
        if b"\x00" in raw[:4096]:
            self._json(
                {"ok": True, "path": rel, "abs_path": target.as_posix(), "binary": True,
                 "total_lines": 0, "focus_line": 1, "lines": []}
            )
            return
        text = raw.decode("utf-8", errors="replace")
        all_lines = text.splitlines()
        total = len(all_lines)
        focus = max(1, min(int(line_no or 1), total or 1))
        if line_no:
            start = max(1, focus - SOURCE_WINDOW_LINES // 2)
        else:
            start = 1
        end = min(total, start + SOURCE_WINDOW_LINES - 1)
        start = max(1, end - SOURCE_WINDOW_LINES + 1)
        window = [[idx, all_lines[idx - 1]] for idx in range(start, end + 1)]
        self._json(
            {
                "ok": True,
                "path": rel,
                "abs_path": target.as_posix(),
                "total_lines": total,
                "focus_line": focus,
                "lines": window,
            }
        )

    def _serve_diff(self, root: Path, raw_path: str) -> None:
        resolved = self._resolve_safe_source(root, raw_path)
        if resolved is None:
            self._json({"ok": False, "error": "diff path rejected"}, status=403)
            return
        rel, target = resolved
        if not target.is_file():
            self._json({"ok": False, "error": "diff source not found"}, status=404)
            return
        self._json({"ok": True, "path": rel, "diff_hunk": build_file_diff_hunk(root, rel)})

    # -- routing -----------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802
        parsed = urlsplit(self.path)
        path = parsed.path
        try:
            if path == "/":
                from .web_hub_ui import render_hub_html

                projects = list_registered_projects()
                query = parse_qs(parsed.query)
                initial = (query.get("project") or [""])[0]
                self._html(render_hub_html(projects, self._hub.csrf_token, initial_project_id=initial))
                return
            if path == "/api/health":
                self._json(
                    {
                        "ok": True,
                        "pid": os.getpid(),
                        "port": int(self._hub.server_address[1]),
                        "version": ANCHORLINE_VERSION,
                        "instance_id": HUB_INSTANCE_ID,
                        "code_fingerprint": code_fingerprint(),
                        "data_dir": str(resolve_plugin_data_dir()),
                    }
                )
                return
            if path == "/api/projects":
                self._json({"ok": True, "projects": list_registered_projects()})
                return
            if path == "/api/events":
                query = parse_qs(parsed.query)
                project_id = (query.get("project") or [""])[0]
                self._serve_events(project_id)
                return

            segments = [unquote(s) for s in path.strip("/").split("/")]
            if len(segments) == 4 and segments[:2] == ["api", "projects"] and segments[3] in ("source", "diff"):
                if not self._host_ok() or not self._csrf_ok():
                    self._json({"ok": False, "error": "host or CSRF rejected"}, status=403)
                    return
                root, _record = resolve_project_by_id(segments[2])
                if root is None:
                    self._json({"ok": False, "error": "project not found"}, status=404)
                    return
                query = parse_qs(parsed.query)
                raw_path = (query.get("path") or [""])[0]
                try:
                    line_no = int((query.get("line") or ["0"])[0] or 0)
                except (TypeError, ValueError):
                    line_no = 0
                if segments[3] == "source":
                    self._serve_source(root, raw_path, line_no)
                else:
                    self._serve_diff(root, raw_path)
                return
            if len(segments) == 4 and segments[:2] == ["api", "projects"] and segments[3] == "bundle":
                root, record = resolve_project_by_id(segments[2])
                if root is None:
                    self._json({"ok": False, "error": "project not found"}, status=404)
                    return
                try:
                    bundle = build_project_bundle(root)
                except BaselineError as exc:
                    self._json({"ok": False, "error": str(exc)}, status=422)
                    return
                self._json(
                    {
                        "ok": True,
                        "project": record,
                        "bundle": bundle,
                        "project_id": bundle.get("project_id", ""),
                        "project_root": bundle.get("project_root", ""),
                        "source_sha256": bundle.get("source_sha256", ""),
                        "generated_at": bundle.get("generated_at", ""),
                    }
                )
                return
            self._json({"ok": False, "error": "not found"}, status=404)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except Exception as exc:  # keep local server alive
            self._json({"ok": False, "error": f"internal error: {exc}"}, status=500)

    def do_POST(self) -> None:  # noqa: N802
        path = urlsplit(self.path).path
        if not self._csrf_ok():
            self._reject_csrf()
            return
        body = self._read_json_body()
        try:
            if path == "/api/projects/register":
                self._post_register(body)
                return
            segments = [unquote(s) for s in path.strip("/").split("/")]
            if len(segments) == 4 and segments[:2] == ["api", "projects"] and segments[3] == "lock":
                self._post_lock(segments[2], body)
                return
            if len(segments) == 6 and segments[:2] == ["api", "projects"] and segments[3] == "amendments" and segments[5] == "decide":
                self._post_decide(segments[2], segments[4], body)
                return
            if len(segments) == 4 and segments[:2] == ["api", "projects"] and segments[3] == "focus":
                self._post_focus(segments[2], body)
                return
            if len(segments) == 4 and segments[:2] == ["api", "projects"] and segments[3] == "annotations":
                self._post_annotations(segments[2], body)
                return
            self._json({"ok": False, "error": "not found"}, status=404)
        except BaselineError as exc:
            self._json({"ok": False, "error": str(exc)}, status=400)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except Exception as exc:
            self._json({"ok": False, "error": f"internal error: {exc}"}, status=500)

    # -- GET /api/events ---------------------------------------------------
    def _serve_events(self, project_id: str) -> None:
        root, _record = resolve_project_by_id(project_id)
        if root is None:
            self._json({"ok": False, "error": "project not found"}, status=404)
            return

        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
        try:
            revision = 0
            try:
                revision = int(load_baseline(root).get("meta", {}).get("revision", 0))
            except Exception:
                revision = 0
            self._sse_send(
                "connected",
                {
                    "project_id": project_id,
                    "revision": revision,
                    "instance_id": HUB_INSTANCE_ID,
                    "version": ANCHORLINE_VERSION,
                },
            )
            signature = _project_signature(root)
            projects_file = resolve_plugin_data_dir() / "projects.json"

            def projects_mtime() -> int:
                try:
                    return projects_file.stat().st_mtime_ns
                except OSError:
                    return 0

            def projects_snapshot() -> list[tuple[Any, ...]]:
                try:
                    projects = list_registered_projects()
                except Exception:
                    projects = []
                return [
                    (
                        str(p.get("project_id", "")),
                        str(p.get("project_root", "")),
                        str(p.get("project_name", "")),
                        str(p.get("baseline_version", "")),
                        bool(p.get("locked", False)),
                    )
                    for p in projects
                ]

            projects_stamp = projects_mtime()
            projects_state = projects_snapshot()
            last_ping = time.monotonic()
            while not self._hub.stop_event.is_set():
                time.sleep(1.0)
                if self._hub.stop_event.is_set():
                    break
                now = time.monotonic()
                if now - last_ping >= SSE_HEARTBEAT_SEC:
                    # Comment frames keep the connection alive and let dead threads exit on write failure.
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
                    last_ping = now
                new_projects_stamp = projects_mtime()
                if new_projects_stamp != projects_stamp:
                    projects_stamp = new_projects_stamp
                    new_projects_state = projects_snapshot()
                    if new_projects_state != projects_state:
                        projects_state = new_projects_state
                        try:
                            projects = list_registered_projects()
                        except Exception:
                            projects = []
                        self._sse_send("projects_updated", {"projects": projects})
                new_sig = _project_signature(root)
                if new_sig == signature:
                    continue
                signature = new_sig
                try:
                    revision = int(load_baseline(root).get("meta", {}).get("revision", revision))
                except Exception:
                    pass
                self._sse_send("bundle_updated", {"project_id": project_id, "revision": revision})
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            self.close_connection = True

    def _sse_send(self, event: str, payload: dict[str, Any]) -> None:
        body = f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n".encode("utf-8")
        self.wfile.write(body)
        self.wfile.flush()

    # -- POST handlers -----------------------------------------------------
    def _post_register(self, body: dict[str, Any]) -> None:
        raw = str(body.get("project_root") or body.get("path") or "").strip()
        if not raw:
            self._json({"ok": False, "error": "project_root is required"}, status=400)
            return
        candidate = Path(raw).expanduser()
        if not candidate.is_absolute():
            self._json({"ok": False, "error": "project_root must be an absolute path"}, status=400)
            return
        root = candidate.resolve()
        if not baseline_exists(root):
            self._json({"ok": False, "error": ".anchorline/baseline.json not found"}, status=400)
            return
        record = register_project_in_hub(root)
        self._json({"ok": True, "project": record})

    def _render(self, root: Path) -> dict[str, Any]:
        try:
            out = render_all_project_artifacts(root)
            return {"rendered": True, "freshness": out.get("freshness", {})}
        except Exception as exc:
            return {"rendered": False, "render_error": str(exc)}

    def _post_lock(self, project_id: str, body: dict[str, Any]) -> None:
        root, _record = resolve_project_by_id(project_id)
        if root is None:
            self._json({"ok": False, "error": "project not found"}, status=404)
            return
        existing = load_baseline(root)
        if existing.get("meta", {}).get("baseline_lock", {}).get("locked"):
            # Idempotent UI behaviour: re-clicking Lock on an already-locked project returns the
            # current state without re-sealing (the store API still rejects duplicate locks).
            rendered = self._render(root)
            self._json({"ok": True, "state": existing, "already_locked": True, **rendered})
            return
        state = lock_supreme_baseline(
            root,
            locked_by=str(body.get("locked_by") or "user-web-hub"),
            baseline_version=body.get("baseline_version") or None,
        )
        rendered = self._render(root)
        self._json({"ok": True, "state": state, **rendered})

    def _post_decide(self, project_id: str, pamd_id: str, body: dict[str, Any]) -> None:
        root, _record = resolve_project_by_id(project_id)
        if root is None:
            self._json({"ok": False, "error": "project not found"}, status=404)
            return
        state, pamd = decide_pending_amendment(
            root,
            pamd_id,
            action=str(body.get("action") or ""),
            comment=str(body.get("comment") or ""),
            decided_by=str(body.get("decided_by") or "user-web-hub"),
        )
        rendered = self._render(root)
        self._json({"ok": True, "pamd": pamd, "state": state, **rendered})

    def _post_focus(self, project_id: str, body: dict[str, Any]) -> None:
        root, _record = resolve_project_by_id(project_id)
        if root is None:
            self._json({"ok": False, "error": "project not found"}, status=404)
            return

        mode = str(body.get("mode") or "replace").strip().lower()
        if mode not in ("replace", "add", "remove"):
            self._json({"ok": False, "error": "mode 必须是 replace / add / remove 之一"}, status=400)
            return

        raw_active = body.get("active_node_ids")
        if raw_active is None:
            raw_active = []
        if not isinstance(raw_active, list):
            self._json({"ok": False, "error": "active_node_ids 必须是节点 ID 数组"}, status=400)
            return
        requested = [str(x).strip() for x in raw_active if str(x).strip()]
        invalid = [nid for nid in requested if not nid.startswith(("PRD-", "FN-", "CD-"))]
        if invalid:
            self._json(
                {
                    "ok": False,
                    "error": f"焦点仅支持 PRD-* / FN-* / CD-* 节点，收到非法节点: {invalid}",
                },
                status=400,
            )
            return

        existing = load_baseline(root)
        current_focus = existing.get("current_focus") if isinstance(existing.get("current_focus"), dict) else {}
        prev_ids = [str(x) for x in current_focus.get("active_node_ids") or [] if str(x)]
        prev_summary = str(current_focus.get("active_summary") or "").strip()
        prev_scope = current_focus.get("editing_scope_paths")

        deduped: list[str] = []
        for nid in requested:
            if nid not in deduped:
                deduped.append(nid)

        if mode == "replace":
            active_node_ids = deduped
        elif mode == "add":
            active_node_ids = list(prev_ids)
            for nid in deduped:
                if nid not in active_node_ids:
                    active_node_ids.append(nid)
        else:  # remove
            active_node_ids = [nid for nid in prev_ids if nid not in set(deduped)]
            if not active_node_ids:
                self._json(
                    {
                        "ok": False,
                        "error": "不能移除到焦点列表为空；如确需切换主攻方向请使用 mode=replace 显式指定新焦点",
                    },
                    status=400,
                )
                return

        explicit_summary = str(body.get("active_summary") or "").strip()
        active_summary = explicit_summary or prev_summary or "网页端切换主攻焦点"

        scope_provided = "editing_scope_paths" in body and body.get("editing_scope_paths") is not None
        if scope_provided:
            raw_scope = body.get("editing_scope_paths")
            if not isinstance(raw_scope, list):
                self._json({"ok": False, "error": "editing_scope_paths 必须是路径数组"}, status=400)
                return
            if not raw_scope:
                self._json(
                    {
                        "ok": False,
                        "error": "不能显式清空 editing_scope_paths（避免静默放开全部路径）；如需改范围请显式传入新路径",
                    },
                    status=400,
                )
                return
            editing_scope_paths: list[str] | None = [str(p) for p in raw_scope if str(p).strip()]
        elif mode in ("add", "remove") and isinstance(prev_scope, list) and prev_scope:
            # Never silently re-derive (and thus overwrite e.g. ``["**"]``) on incremental focus changes.
            editing_scope_paths = [str(p) for p in prev_scope if str(p).strip()]
        else:
            editing_scope_paths = None

        state = set_current_focus(
            root,
            active_node_ids=active_node_ids,
            active_summary=active_summary,
            editing_scope_paths=editing_scope_paths,
            intent_statement=str(body.get("intent_statement") or ""),
            immediate_next=body.get("immediate_next"),
            upcoming_milestone_id=str(body.get("upcoming_milestone_id") or ""),
            owner=str(body.get("owner") or "user-web-hub"),
        )
        rendered = self._render(root)
        self._json({"ok": True, "mode": mode, "state": state, **rendered})

    def _post_annotations(self, project_id: str, body: dict[str, Any]) -> None:
        root, _record = resolve_project_by_id(project_id)
        if root is None:
            self._json({"ok": False, "error": "project not found"}, status=404)
            return
        annotation_id = str(body.get("annotation_id") or "").strip() or None
        content = str(body.get("content") or "").strip()
        if annotation_id and not content:
            state, record = set_annotation_active(root, annotation_id, bool(body.get("active", False)))
        else:
            state, record = upsert_annotation(
                root,
                target_id=str(body.get("target_id") or ""),
                content=content,
                severity=str(body.get("severity") or "must_obey"),
                author=str(body.get("author") or "owner"),
                annotation_id=annotation_id,
                active=bool(body.get("active", True)),
            )
        rendered = self._render(root)
        self._json({"ok": True, "annotation": record, "state": state, **rendered})


# ---------------------------------------------------------------------------
# Server lifecycle
# ---------------------------------------------------------------------------

def create_hub_server(host: str = HUB_HOST, port: int = DEFAULT_PORT) -> WebHubServer:
    """Bind a hub server; port=0 lets the OS pick a free port. Never binds non-loopback addresses."""
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("AnchorLine Web Hub is restricted to loopback addresses")
    bind_host = HUB_HOST
    if port == 0:
        return WebHubServer((bind_host, 0))
    last_exc: Exception | None = None
    for candidate in range(port, PORT_SCAN_END + 1):
        try:
            return WebHubServer((bind_host, candidate))
        except OSError as exc:
            last_exc = exc
            continue
    raise OSError(f"无法在 {port}..{PORT_SCAN_END} 找到空闲端口: {last_exc}")


def run_web_hub(port: int = DEFAULT_PORT, host: str = HUB_HOST) -> int:
    server = create_hub_server(host=host, port=port)
    try:
        server.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        pass
    finally:
        try:
            server.server_close()
        except Exception:
            pass
    return 0


def _project_direct_url(base_url: str, project_id: str, session_id: str = "", view: str = "") -> str:
    if not project_id:
        return f"{base_url}/"
    url = f"{base_url}/?project={quote(project_id, safe='')}"
    if session_id and str(session_id) not in ("__all__", "__local__"):
        url += f"&session={quote(str(session_id), safe='')}"
    if view:
        url += f"&view={quote(str(view), safe='')}"
    return url


def _open_browser(url: str) -> None:
    if os.environ.get("ANCHORLINE_NO_BROWSER") == "1":
        return
    try:
        webbrowser.open(url)
    except Exception:
        pass


def ensure_web_hub_running(
    project_root: str | Path | None = None,
    *,
    preferred_port: int = DEFAULT_PORT,
    launch_browser: bool = False,
    session_id: str = "",
    view: str = "",
) -> dict[str, Any]:
    """Ensure a single local hub daemon is alive, optionally launch it and open its browser URL."""
    project_id = ""
    root: Path | None = None
    if project_root:
        root = Path(project_root).resolve()
        if baseline_exists(root):
            state = load_baseline(root)
            project_id = str(state.get("meta", {}).get("project_id", ""))
            try:
                register_project_in_hub(root, state)
            except Exception:
                pass

    with _hub_start_lock():
        record = read_hub_record()
        running_port = int(record.get("port", 0) or 0)
        health = _hub_health(running_port) if record else {}
        if health:
            expected_data_dir = str(resolve_plugin_data_dir())
            expected_fp = code_fingerprint()
            stale = (
                str(health.get("data_dir", "")) != expected_data_dir
                or str(health.get("code_fingerprint", "")) != expected_fp
            )
            if not stale:
                url = _project_direct_url(
                    str(record.get("url", f"http://{HUB_HOST}:{record.get('port')}")), project_id, session_id, view
                )
                if launch_browser:
                    _open_browser(url)
                return {
                    "ok": True,
                    "url": url,
                    "port": running_port,
                    "pid": int(record.get("pid", 0) or 0),
                    "csrf_token": str(record.get("csrf_token", "")),
                    "version": str(health.get("version", ANCHORLINE_VERSION)),
                    "instance_id": str(health.get("instance_id", "")),
                    "started": False,
                }
            # Stale hub from an older data dir / code version: gracefully terminate and respawn.
            old_pid = int(health.get("pid") or record.get("pid") or 0)
            _terminate_hub_process(old_pid)
            grace_deadline = time.monotonic() + 6.0
            while time.monotonic() < grace_deadline and _hub_health(running_port, timeout=0.3):
                time.sleep(0.15)
            try:
                hub_record_path().unlink(missing_ok=True)
            except OSError:
                pass

        script = Path(__file__).resolve().parent.parent / "scripts" / "run_web_hub.py"
        if not script.is_file():
            raise FileNotFoundError(f"Web hub launcher missing: {script}")

        env = os.environ.copy()
        cmd = [sys.executable, str(script), "--port", str(int(preferred_port))]
        creationflags = 0
        if os.name == "nt":
            creationflags = (
                getattr(subprocess, "DETACHED_PROCESS", 0)
                | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                | getattr(subprocess, "CREATE_NO_WINDOW", 0)
            )
        proc = subprocess.Popen(
            cmd,
            cwd=str(script.parent.parent),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creationflags,
            close_fds=True,
        )

        deadline = time.monotonic() + 10.0
        started_record: dict[str, Any] = {}
        while time.monotonic() < deadline:
            time.sleep(0.1)
            candidate = read_hub_record()
            if not candidate:
                continue
            port = int(candidate.get("port", 0) or 0)
            if port and _health_ok(port, timeout=0.5):
                started_record = candidate
                break
            if proc.poll() is not None and proc.returncode not in (None, 0):
                break

        if not started_record:
            raise RuntimeError("AnchorLine Web Hub 启动超时（请检查 127.0.0.1:18920..18935 端口占用与 Python 环境）")

        url = _project_direct_url(
            str(started_record.get("url", f"http://{HUB_HOST}:{started_record.get('port')}")), project_id, session_id, view
        )
        if launch_browser:
            _open_browser(url)
        return {
            "ok": True,
            "url": url,
            "port": int(started_record.get("port", 0) or 0),
            "pid": int(started_record.get("pid", 0) or 0),
            "csrf_token": str(started_record.get("csrf_token", "")),
            "version": str(started_record.get("version", ANCHORLINE_VERSION)),
            "instance_id": str(started_record.get("instance_id", "")),
            "started": True,
        }
