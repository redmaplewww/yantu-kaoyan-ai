"""AnchorLine PySide6 corner HUD: M/L/S/dock modes, one-click zoom and multi-session follow."""
from __future__ import annotations
import json
import os
import threading
import time
from pathlib import Path
from typing import Any
from .corner_hud import (
    hud_command_path,
    hud_display_fields,
    load_hud_prefs,
    save_hud_prefs,
)
from .corner_hud_qt_popover import (
    ZOOM_STEPS,
    _qt,
    accent_color,
    build_hud_qss,
    bundle_key,
    ensure_app,
    geometry_pair,
    grab_composite,
    has_pyside6,
    normalize_bundle,
    palette,
    place_anchored,
    place_dock,
    resolve_root,
    screen_for,
    setup_tray,
    snap_zoom,
    theme_name,
)
from .corner_hud_qt_shell import (
    apply_mode,
    apply_scale_owner,
    build_body,
    open_l_tab,
    refresh_style,
    resize_for_mode,
    set_theme,
    switch_root,
    tick_agy,
    tick_visibility,
    tick_zcode,
)
from .corner_hud_qt_surface import _button, _label, apply_scale, populate_m_surface, render_surface
from .corner_hud_shields import ALL_SESSIONS_ID, LOCAL_SESSION_ID
from .corner_hud_tracks import latest_ide_host, norm_root
from .store import list_registered_projects
def _build_hud_class():
    """Build (once) the HUD QWidget subclass; PySide6 is imported only here."""
    QtCore, QtGui, QtWidgets = _qt()
    flags = QtCore.Qt.WindowType
    class AnchorLineCornerHud(QtWidgets.QWidget):
        def __init__(self, initial_root: Path | None = None, enable_tray: bool = True, enable_timers: bool = True):
            super().__init__(None, flags.FramelessWindowHint | flags.WindowStaysOnTopHint | flags.Tool | flags.WindowDoesNotAcceptFocus)
            self.setObjectName("cornerPill")
            for attribute in (QtCore.Qt.WidgetAttribute.WA_TranslucentBackground, QtCore.Qt.WidgetAttribute.WA_ShowWithoutActivating, QtCore.Qt.WidgetAttribute.WA_AlwaysShowToolTips):
                self.setAttribute(attribute)
            prefs = load_hud_prefs()
            self._root = Path(initial_root).resolve() if initial_root else resolve_root()
            self._bundle, self._accent_color = {}, "#B4472F"
            self._theme = theme_name(prefs.get("theme"))
            self._visibility_mode = str(prefs.get("visibility_mode", "always"))
            mode = str(prefs.get("view_mode", "m") or "m").lower(); mode = {"pill": "s", "popover": "l"}.get(mode, mode)
            self._mode = "dock" if prefs.get("docked") else mode if mode in ("s", "m", "l") else "m"
            self._zoom_pct = snap_zoom(prefs.get("zoom_pct", 100))
            self._margin_right, self._margin_bottom = int(prefs.get("margin_right", 20) or 20), int(prefs.get("margin_bottom", 22) or 22); self._screen_name = str(prefs.get("screen_name") or "")
            self._selected_map = dict(prefs.get("selected_session_by_project") or {}) if isinstance(prefs.get("selected_session_by_project"), dict) else {}
            persisted = str(prefs.get("selected_session_id") or "")
            self._selected_sid = str(self._selected_map.get(norm_root(self._root)) or persisted or "")
            self._manual_session = bool(self._selected_sid)
            self._active_sid, self._zcode_sid, self._agy_sid, self._active_host = "", "", "", ""
            self._last_ide_host = latest_ide_host()
            self._enable_tray, self._enable_timers = bool(enable_tray), bool(enable_timers)
            self._press_global = self._drag_origin = None; self._dragged = self._hud_interacting = False
            self._pending_bundle, self._bundle_lock = None, threading.Lock()
            self._stop_refresh, self._wake_refresh = threading.Event(), threading.Event()
            try:
                _cmd0 = json.loads(hud_command_path().read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                _cmd0 = {}
            _stale_exit = isinstance(_cmd0, dict) and str(_cmd0.get("action") or "") in ("quit", "restart")
            self._last_command_seq = int(_cmd0.get("seq", 0) or 0) if _stale_exit else 0
            self._timers, self._tray, self._tray_menu = [], None, None
            MiniProgressBar, EdgeDockTab = self._mini_factory(); self._dock_tab = EdgeDockTab()
            self._dock_tab._on_click = lambda: self.set_view_mode("m")
            self.dock_tab = self._dock_tab
            self._popover = self._popover_factory()(self)
            self._popover.on_collapse = lambda: self.set_view_mode("m")
            self._popover.on_edge_dock = lambda: self.set_view_mode("dock")
            self._popover.on_open_hub = self._open_hub
            self.popover = self._popover
            self.tray_icon = None
            self._build_body()
            self._apply_scale()
            self._apply_mode(show_window=False)
            if self._enable_timers: self._start_timers()
            if self._enable_tray: self._setup_tray()
        def _mini_factory(self):
            from .corner_hud_qt_popover import build_small_widgets
            widgets = build_small_widgets(); self._mini_class = widgets[0]; return widgets
        def _popover_factory(self):
            from .corner_hud_qt_popover import build_popover_class
            return build_popover_class()
        def _build_body(self) -> None:
            build_body(self)
        def _apply_scale(self) -> None:
            apply_scale_owner(self)
        def _apply_mode(self, show_window: bool = True) -> None:
            apply_mode(self, show_window)
        def _resize_for_mode(self) -> None:
            resize_for_mode(self)
        # -- public API -------------------------------------------------------
        def set_view_mode(self, mode: str) -> None:
            raw = str(mode or "m").lower(); raw = {"pill": "s", "popover": "l"}.get(raw, raw)
            self._mode = "dock" if raw == "dock" else raw if raw in ("s", "m", "l") else "m"
            try: save_hud_prefs({"view_mode": self._mode, "docked": self._mode == "dock", "x": self.x(), "y": self.y()})
            except Exception: pass
            apply_mode(self)
            # Immediate synchronization: never wait for the next tick to flip the toggle label.
            render_surface(self, self._bundle, self._root)
            self.btnToggleExpand.setText("收起" if self._mode == "l" else "展开")
            refresh_style(self)
            if self._mode == "l":
                self._popover.apply_bundle(self._bundle, self._root)
                self._resize_for_mode(); place_anchored(self)
        def zoom_in(self) -> None:
            self.set_zoom_pct(ZOOM_STEPS[min(ZOOM_STEPS.index(self._zoom_pct) + 1, len(ZOOM_STEPS) - 1)])
        def zoom_out(self) -> None:
            self.set_zoom_pct(ZOOM_STEPS[max(ZOOM_STEPS.index(self._zoom_pct) - 1, 0)])
        def set_zoom_pct(self, pct: Any) -> None:
            self._zoom_pct = snap_zoom(pct); self._apply_scale(); self._apply_mode()
            try: save_hud_prefs({"zoom_pct": self._zoom_pct})
            except Exception: pass
        def set_theme(self, theme: str) -> None:
            set_theme(self, theme)
        def apply_bundle(self, bundle: dict[str, Any] | None) -> None:
            data = normalize_bundle(bundle)
            data_root = str(data.get("project_root") or "")
            if data_root:
                switch_root(self, data_root)
            active = str(data.get("active_session_id") or "")
            if active and self._active_sid and active != self._active_sid and self._manual_session:
                self._manual_session, self._selected_sid = False, ""
            self._active_sid = active or self._active_sid
            self._bundle = data
            views = data.get("session_views") if isinstance(data.get("session_views"), dict) else {}
            if self._manual_session and self._selected_sid and views and self._selected_sid not in views:
                # Ghost pinned session from another project: fall back to auto-follow.
                self._manual_session, self._selected_sid = False, ""
                try: save_hud_prefs({"selected_session_id": ""})
                except Exception: pass
            fields = hud_display_fields(data)
            self.lblLock.setText(fields["lock"]); self.lblPct.setText(fields["pct"])
            self.lblFocusChip.setText(fields["focus"]); self.lblGateLamp.setText(fields["gate"])
            pending = int(data.get("pending_amendment_count", 0) or 0); drift = data.get("path_compliance_verdict") == "NON_COMPLIANT_DRIFT_BLOCKED"
            self.lblFocusChip.setStyleSheet(f"color:{palette(self._theme)['AMBER'] if pending else palette(self._theme)['TEXT_MAIN']};")
            self.lblGateLamp.setStyleSheet(f"color:{palette(self._theme)['RED'] if drift else palette(self._theme)['TEXT_MAIN']};")
            self.miniProgressBar.set_values(fields["verified_pct"], fields["overall_pct"])
            self._accent_color = accent_color(data, self._theme)
            render_surface(self, data, self._root)
            self._popover.apply_bundle(data, self._root)
            self._dock_tab.set_metrics(fields["overall_pct"], self._accent_color, palette(self._theme)["GREEN"])
            self.update()
            if self._mode == "l": self._popover.show()
            if self._mode != "dock": self._resize_for_mode(); place_anchored(self)
        def select_session(self, sid: str) -> None:
            sid = str(sid or "")
            if not sid: return
            self._selected_sid, self._manual_session = sid, True
            self._selected_map = dict(self._selected_map); self._selected_map[norm_root(self._root)] = sid
            try: save_hud_prefs({"selected_session_id": sid, "selected_session_by_project": self._selected_map})
            except Exception: pass
            views = self._bundle.get("session_views") if isinstance(self._bundle.get("session_views"), dict) else {}
            view = views.get(sid)
            if isinstance(view, dict):
                merged = dict(self._bundle); merged["current_session_view"] = view; merged["selected_session_id"] = sid
                self.apply_bundle(merged)
            else:
                render_surface(self, self._bundle, self._root)
            self._wake_refresh.set()
        def follow_session(self) -> None:
            self._manual_session, self._selected_sid = False, ""
            self._selected_map = dict(self._selected_map); self._selected_map.pop(norm_root(self._root), None)
            try: save_hud_prefs({"selected_session_id": "", "selected_session_by_project": self._selected_map})
            except Exception: pass
            views = self._bundle.get("session_views") if isinstance(self._bundle.get("session_views"), dict) else {}
            view = views.get(str(self._bundle.get("active_session_id") or ""))
            if isinstance(view, dict):
                merged = dict(self._bundle); merged["current_session_view"] = view
                self.apply_bundle(merged)
            else:
                render_surface(self, self._bundle, self._root)
            self._wake_refresh.set()
        def _on_session_combo(self, sid: Any) -> None:
            target = str(sid or "")
            if not target: return
            current = str(((self._bundle.get("current_session_view") or {}).get("session_id")) or self._bundle.get("selected_session_id") or "")
            if target == current and not self._manual_session: return
            self.select_session(target)
        def _quick_sessions(self) -> None:
            current = str(((self._bundle.get("current_session_view") or {}).get("session_id")) or self._bundle.get("selected_session_id") or "")
            if current == ALL_SESSIONS_ID:
                self.follow_session()
            else:
                self.select_session(ALL_SESSIONS_ID)
        def _open_l_tab(self, index: int) -> None:
            open_l_tab(self, index)
        def _switch_root(self, new_root: str | Path) -> None:
            switch_root(self, new_root)
        # -- interaction ------------------------------------------------------
        def _screen(self): return screen_for(self, self._screen_name)
        def paintEvent(self, event):
            QtCore, QtGui, _ = _qt(); p = palette(self._theme)
            painter = QtGui.QPainter(self); painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
            rect = QtCore.QRectF(self.rect()).adjusted(0.7, 0.7, -0.7, -0.7)
            painter.setBrush(QtGui.QColor(p["BASE_BG"])); painter.setPen(QtGui.QPen(QtGui.QColor(self._accent_color), 1.4))
            radius = 19 if self._mode == "s" else 14; painter.drawRoundedRect(rect, radius, radius)
        def mousePressEvent(self, event):
            if event.button() == QtCore.Qt.MouseButton.LeftButton:
                self._press_global = event.globalPosition().toPoint(); self._drag_origin = self.pos()
                self._dragged = False; self._hud_interacting = True
        def mouseMoveEvent(self, event):
            if self._press_global is None or not (event.buttons() & QtCore.Qt.MouseButton.LeftButton): return
            delta = event.globalPosition().toPoint() - self._press_global
            self._dragged = self._dragged or delta.manhattanLength() >= 5
            if self._dragged:
                self.move(self._drag_origin + delta)
        def mouseReleaseEvent(self, event):
            if event.button() != QtCore.Qt.MouseButton.LeftButton: return
            dragged, self._dragged = self._dragged, False
            self._press_global = self._hud_interacting = False
            if not dragged:
                return  # A plain click must never collapse/expand the L drawer by accident.
            screen, geo = geometry_pair(self)
            frame = self.frameGeometry()
            self._margin_right = geo.right() - (frame.x() + frame.width())
            self._margin_bottom = geo.bottom() - (frame.y() + frame.height())
            self._screen_name = screen.name() if screen is not None else ""
            try: save_hud_prefs({"x": self.x(), "y": self.y(), "margin_right": self._margin_right, "margin_bottom": self._margin_bottom, "screen_name": self._screen_name})
            except Exception: pass
            if frame.x() + frame.width() >= geo.right() - 2: self.set_view_mode("dock")
        # -- timers / daemon refresh ------------------------------------------
        def _start_timers(self) -> None:
            self._tick_count = 0; threading.Thread(target=self._refresh_loop, name="anchorline-hud-refresh", daemon=True).start()
            timer = QtCore.QTimer(self); timer.timeout.connect(self._tick); timer.start(350)
            self._timers.append(timer)
        def _tick(self) -> None:
            temp_root = os.environ.get("TEMP") or os.environ.get("TMP") or ""
            if temp_root and self._root and not self._root.exists() and str(self._root).lower().startswith(temp_root.lower()): self._quit(); return
            self._consume_bundle(); self._tick_zcode(); self._tick_agy(); self._tick_count += 1
            if self._tick_count % 2 == 0: self._tick_commands()
            if self._tick_count % 3 == 0: self._tick_visibility()
        def _tick_zcode(self) -> None:
            tick_zcode(self)
        def _tick_agy(self) -> None:
            tick_agy(self)
        def _refresh_loop(self) -> None:
            last_key, last_build = None, 0.0
            while not self._stop_refresh.is_set():
                root = self._root; key = bundle_key(root); now = time.monotonic()
                if root and (key != last_key or self._wake_refresh.is_set() or now - last_build >= 4.0):
                    self._wake_refresh.clear(); bundle = None
                    try:
                        from .corner_hud_sessions import build_multisession_hud_bundle
                        try:
                            bundle = build_multisession_hud_bundle(Path(root), self._selected_sid if self._manual_session else "", host=self._last_ide_host or self._active_host)
                        except TypeError:
                            bundle = build_multisession_hud_bundle(Path(root))
                    except ImportError:
                        try:
                            from .capsule_ui import build_capsule_bundle
                            bundle = build_capsule_bundle(Path(root))
                        except Exception: bundle = None
                    except Exception: bundle = None
                    if isinstance(bundle, dict):
                        with self._bundle_lock:
                            self._pending_bundle = (str(root), bundle)
                        last_key, last_build = key, time.monotonic()
                self._wake_refresh.wait(1.2)
        def _consume_bundle(self) -> None:
            with self._bundle_lock:
                pending, self._pending_bundle = self._pending_bundle, None
            if pending and (not self._root or pending[0] == str(self._root)):
                self.apply_bundle(pending[1])
        def _tick_commands(self) -> None:
            try:
                data = json.loads(hud_command_path().read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                return
            if not isinstance(data, dict) or int(data.get("seq", 0) or 0) <= self._last_command_seq:
                return
            self._last_command_seq = int(data.get("seq", 0) or 0)
            action = str(data.get("action") or "")
            if action == "quit":
                try: hud_command_path().unlink(missing_ok=True)
                except OSError: pass
                self._quit()
            elif action == "restart":
                try: hud_command_path().unlink(missing_ok=True)
                except OSError: pass
                self._restart_self()
            elif action == "set_zoom":
                self.set_zoom_pct(data.get("zoom", data.get("zoom_pct", self._zoom_pct)))
            elif action == "select_session":
                self.select_session(str(data.get("session_id") or ""))
            elif action in ("set_mode", "apply_controls"):
                if data.get("mode"):
                    self.set_view_mode(str(data.get("mode")))
                zoom = data.get("zoom") if data.get("zoom") is not None else data.get("zoom_pct")
                if zoom is not None:
                    self.set_zoom_pct(zoom)
                if data.get("session_id"):
                    self.select_session(str(data.get("session_id")))
        def _tick_visibility(self) -> None:
            tick_visibility(self)
        # -- tray / hub / shutdown -------------------------------------------
        def _setup_tray(self) -> None:
            if (result := setup_tray(self)): self._tray, self._tray_menu = result; self.tray_icon = self._tray
        def _on_tray_activated(self, reason) -> None:
            if reason == QtWidgets.QSystemTrayIcon.ActivationReason.Trigger: self.set_view_mode("l" if self._mode == "m" else "m")
        def _set_visibility_mode(self, mode: str) -> None:
            self._visibility_mode = mode
            try: save_hud_prefs({"visibility_mode": mode})
            except Exception: pass
            if self._tray is not None: self.actSmart.setChecked(mode == "smart"); self.actAlways.setChecked(mode == "always")
        def _open_hub(self) -> None:
            from .corner_hud_qt_popover import open_hub_async
            current = self._bundle.get("current_session_view") if isinstance(self._bundle.get("current_session_view"), dict) else {}
            sid = str(current.get("session_id") or self._bundle.get("selected_session_id") or "")
            if sid in (ALL_SESSIONS_ID, LOCAL_SESSION_ID):
                sid = ""
            open_hub_async(str(self._root) if self._root else None, session_id=sid, view="last_turn")
        def grab_composite_snapshot(self, out_path: str | Path) -> Path:
            widgets = [widget for widget in (self, self._dock_tab) if widget.isVisible()] or [self]
            return grab_composite(widgets, out_path, self._theme)
        def _cleanup(self) -> None:
            self._stop_refresh.set(); self._wake_refresh.set()
            for timer in self._timers: timer.stop()
            if self._tray is not None: self._tray.hide()
            self._popover.hide(); self._dock_tab.hide()
        def _quit(self) -> None:
            self._cleanup(); self.close(); app = QtWidgets.QApplication.instance()
            if app is not None: app.quit()
        def _restart_self(self) -> None:
            import subprocess, sys
            script = Path(__file__).resolve().parent.parent / "scripts" / "run_corner_hud.py"
            flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
            try:
                args = [sys.executable, str(script)] + (["--root", str(self._root)] if self._root else [])
                subprocess.Popen(args, cwd=str(script.parent.parent), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags, close_fds=True)
            except Exception:
                pass
            self._quit()
        def closeEvent(self, event):
            self._cleanup(); super().closeEvent(event)
    return AnchorLineCornerHud
def create_qt_hud_widget(initial_root: str | Path | None = None, enable_tray: bool = True, enable_timers: bool = True):
    """Create the real Qt HUD widget; the caller owns showing, exec and cleanup."""
    ensure_app()
    root = Path(initial_root) if initial_root else None
    return _build_hud_class()(initial_root=root, enable_tray=enable_tray, enable_timers=enable_timers)
def run_qt_corner_hud(initial_root: str | Path | None = None) -> int:
    """Run the Qt HUD event loop (returns 0 on a clean quit)."""
    if not has_pyside6():
        raise RuntimeError("PySide6 is not available; use the tkinter fallback HUD")
    app = ensure_app()
    widget = create_qt_hud_widget(initial_root, enable_tray=True, enable_timers=True)
    widget.set_view_mode(widget._mode)
    try:
        return int(app.exec())
    finally:
        try:
            from .corner_hud_runtime import _clear_hud_record_if_own
            _clear_hud_record_if_own()
        except Exception:
            pass
def __getattr__(name: str):
    if name == "AnchorLineCornerHud":
        return _build_hud_class()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
