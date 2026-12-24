"""Corner HUD shared painting helpers, cache key and embedded drawer factory (PySide6 stays lazy)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .corner_hud_theme import (
    FONT_DISPLAY, FONT_MONO, FONT_UI, HUD_THEMES, THEME_LABELS, build_hud_qss, make_anchor_pixmap,
    make_hud_icon, palette, status_color, theme_name,
)

_DARK = HUD_THEMES["dark"]
BASE_BG, PANEL_BG, LINE = _DARK["BASE_BG"], _DARK["PANEL_BG"], _DARK["LINE"]
BORDER_TEAL, BORDER_AMBER, BORDER_RED = _DARK["ACCENT"], _DARK["AMBER"], _DARK["RED"]
TEXT_MAIN, TEXT_MUTED = _DARK["TEXT_MAIN"], _DARK["TEXT_MUTED"]
GREEN, AMBER, RED, TRACK_BG = _DARK["GREEN"], _DARK["AMBER"], _DARK["RED"], _DARK["TRACK_BG"]
TRACK_SPECS = (("overall", "综合进度"), ("prd", "产品 PRD"), ("fn", "功能 FN"), ("cd", "代码 CD"))
ZOOM_STEPS = (100, 125, 150, 175)
STYLE = build_hud_qss("dark", 1.0)  # legacy import kept for external callers
_CACHE: dict[str, Any] = {}

def _qt():
    from PySide6 import QtCore, QtGui, QtWidgets
    return QtCore, QtGui, QtWidgets

def has_pyside6() -> bool:
    """Non-throwing probe so zero-dependency environments fall back to the Tk HUD."""
    try:
        from PySide6 import QtCore, QtGui, QtWidgets  # noqa: F401
        return True
    except Exception:
        return False

def ensure_app():
    """Return the singleton QApplication, creating it on first use."""
    import sys
    QtWidgets = _qt()[2]
    app = QtWidgets.QApplication.instance()
    if app is None:
        app = QtWidgets.QApplication(sys.argv[:1] or ["anchorline-hud"])
        app.setApplicationName("AnchorLine Corner HUD")
    return app

def resolve_root() -> Path | None:
    """Pick the best registered project root that still has a baseline."""
    from .corner_hud import read_active_workspace
    from .store import baseline_exists, list_registered_projects
    try:
        roots = [str(read_active_workspace().get("project_root", "") or "").strip()]
        roots += [str(item.get("project_root", "") or "").strip() for item in list_registered_projects()]
        for raw in roots:
            if raw and baseline_exists(Path(raw)):
                return Path(raw)
    except Exception:
        pass
    return None

def snap_zoom(value: Any) -> int:
    try:
        value = int(value)
    except (TypeError, ValueError):
        value = 100
    return min(ZOOM_STEPS, key=lambda step: abs(step - value))

def geometry_pair(widget):
    """(screen, availableGeometry) for the saved screen name, with a 1920x1080 fallback."""
    QtCore = _qt()[0]
    screen = screen_for(widget, getattr(widget, "_screen_name", ""))
    return screen, screen.availableGeometry() if screen is not None else QtCore.QRect(0, 0, 1920, 1080)

def place_anchored(widget) -> None:
    """Keep the window's bottom-right corner anchored to the margin while resizing."""
    _, geo = geometry_pair(widget)
    x = geo.right() - widget.width() - widget._margin_right
    y = geo.bottom() - widget.height() - widget._margin_bottom
    widget.move(max(geo.left(), x), max(geo.top() + 8, y))

def place_dock(widget) -> None:
    """Pin the edge dock tab against the right screen edge."""
    _, geo = geometry_pair(widget)
    y = max(geo.top(), min(widget.y(), geo.bottom() - widget._dock_tab.height() + 1))
    widget._dock_tab.move(geo.right() - widget._dock_tab.width() + 1, y)

def accent_color(bundle: dict[str, Any] | None, theme: str = "dark") -> str:
    data, p = bundle or {}, palette(theme)
    if data.get("path_compliance_verdict") == "NON_COMPLIANT_DRIFT_BLOCKED":
        return p["RED"]
    return p["AMBER"] if int(data.get("pending_amendment_count", 0) or 0) > 0 else p["ACCENT"]

def paint_dual_bar(painter: Any, rect: Any, verified_pct: float, total_pct: float, theme: str = "dark") -> None:
    """Green verified core over an amber total tail inside one rounded track."""
    QtCore, QtGui, _ = _qt(); p = palette(theme)
    radius = max(1.0, rect.height() / 2.0)
    painter.setPen(QtCore.Qt.PenStyle.NoPen)
    painter.setBrush(QtGui.QColor(p["TRACK_BG"]))
    painter.drawRoundedRect(rect, radius, radius)
    total = max(0.0, min(100.0, float(total_pct or 0.0)))
    verified = max(0.0, min(total, float(verified_pct or 0.0)))
    if total <= 0:
        return
    painter.setBrush(QtGui.QColor(p["AMBER"]))
    painter.drawRoundedRect(QtCore.QRectF(rect.left(), rect.top(), rect.width() * total / 100.0, rect.height()), radius, radius)
    if verified > 0:
        painter.setBrush(QtGui.QColor(p["GREEN"]))
        painter.drawRoundedRect(QtCore.QRectF(rect.left(), rect.top(), rect.width() * verified / 100.0, rect.height()), radius, radius)

def normalize_bundle(bundle: dict[str, Any] | None) -> dict[str, Any]:
    data = dict(bundle or {})
    metrics = dict(data.get("metrics") or {})
    for key in ("overall_pct", "overall_verified_pct"):
        if key in data and key not in metrics:
            metrics[key] = data[key]
    if metrics:
        data["metrics"] = metrics
    if not isinstance(data.get("focus"), dict) and data.get("active_node_ids"):
        data["focus"] = {"active_node_ids": data.get("active_node_ids")}
    data.setdefault("initialized", bool(data.get("baseline_version") or metrics))
    return data

def bundle_key(root: Path | None) -> str:
    """Fingerprint every file that can change the HUD; missing files are skipped, never fatal."""
    if not root:
        return "none"
    try:
        base = Path(root)
    except Exception:
        return "invalid"
    parts = [f"root:{base}"]
    candidates = [base / ".anchorline" / name for name in ("baseline.json", "session_tracks.json", "runtime_warnings.json")]
    try:
        from .store import resolve_plugin_data_dir
        try:
            plugin_data = Path(resolve_plugin_data_dir())
        except TypeError:
            plugin_data = Path(resolve_plugin_data_dir(None))
        candidates += [plugin_data / "active_workspace.json", plugin_data / "session_state.json", plugin_data / "hud_prefs.json"]
    except Exception:
        pass
    for path in candidates:
        try:
            stat = path.stat()
        except OSError:
            continue
        parts.append(f"{path}:{stat.st_mtime_ns}:{stat.st_size}")
    return "|".join(parts)

def screen_for(widget=None, name: str = "") -> Any:
    _, _, QtWidgets = _qt()
    try:
        for screen in QtWidgets.QApplication.screens():
            if name and screen.name() == name:
                return screen
        if widget is not None:
            screen = QtWidgets.QApplication.screenAt(widget.frameGeometry().center())
            if screen is not None:
                return screen
        return QtWidgets.QApplication.primaryScreen()
    except Exception:
        return None

def screen_geometry(widget, name: str = "") -> Any:
    QtCore, _, _ = _qt()
    screen = screen_for(widget, name)
    return screen.availableGeometry() if screen is not None else QtCore.QRect(0, 0, 1920, 1080)

def build_small_widgets():
    """Build (once) the mini dual-track bar and the right-edge dock tab."""
    if "small" in _CACHE:
        return _CACHE["small"]
    QtCore, QtGui, QtWidgets = _qt()
    flags = QtCore.Qt.WindowType
    class MiniProgressBar(QtWidgets.QWidget):
        def __init__(self, parent=None):
            super().__init__(parent)
            self.setProperty("baseW", 56); self.setProperty("baseH", 8); self.setFixedSize(56, 8)
            self.verified_pct = self.total_pct = 0.0; self._theme = "dark"
        def set_values(self, verified_pct, total_pct=None) -> None:
            if total_pct is None:
                total_pct = verified_pct
            self.verified_pct, self.total_pct = float(verified_pct or 0.0), float(total_pct or 0.0)
            self.update()
        def set_theme(self, theme: str) -> None:
            self._theme = theme; self.update()
        def paintEvent(self, event):
            painter = QtGui.QPainter(self)
            painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
            paint_dual_bar(painter, QtCore.QRectF(self.rect()), self.verified_pct, self.total_pct, self._theme)
    class EdgeDockTab(QtWidgets.QWidget):
        def __init__(self):
            super().__init__(None, flags.FramelessWindowHint | flags.WindowStaysOnTopHint | flags.Tool | flags.WindowDoesNotAcceptFocus)
            self.setObjectName("edgeDockTab")
            self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground)
            self.setAttribute(QtCore.Qt.WidgetAttribute.WA_ShowWithoutActivating)
            self.setAttribute(QtCore.Qt.WidgetAttribute.WA_AlwaysShowToolTips)
            self.setProperty("baseW", 42); self.setProperty("baseH", 126); self.setFixedSize(42, 126)
            self.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
            self._pct, self._dot, self._on_click, self._theme = 0.0, GREEN, None, "dark"
            self.hide()
        def set_metrics(self, pct, accent, dot) -> None:
            self._pct, self._dot = float(pct or 0.0), dot
            self.update()
        def set_theme(self, theme: str) -> None:
            self._theme = theme; self.update()
        def paintEvent(self, event):
            QtCore, QtGui, _ = _qt(); p = palette(self._theme)
            painter = QtGui.QPainter(self)
            painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
            rect = QtCore.QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
            painter.setBrush(QtGui.QColor(p["BASE_BG"])); painter.setPen(QtGui.QPen(QtGui.QColor(p["ACCENT"]), 1.2))
            painter.drawRoundedRect(rect, 10, 10)
            scale = max(0.85, self.width() / 42.0)
            font = QtGui.QFont(FONT_UI); font.setPixelSize(max(11, int(round(13 * scale)))); font.setBold(True)
            painter.setFont(font); painter.setPen(QtGui.QColor(p["TEXT_MAIN"]))
            painter.drawText(QtCore.QRectF(0, 6, self.width(), 20), QtCore.Qt.AlignmentFlag.AlignCenter, f"{self._pct:.0f}%")
            painter.setPen(QtGui.QColor(self._dot)); painter.setBrush(QtGui.QColor(self._dot))
            painter.drawEllipse(QtCore.QPointF(self.width() / 2.0, 34 * scale), 3.0, 3.0)
            font = QtGui.QFont(FONT_UI); font.setPixelSize(max(8, int(round(9 * scale))))
            font.setLetterSpacing(QtGui.QFont.SpacingType.AbsoluteSpacing, 1.0)
            painter.setFont(font); painter.setPen(QtGui.QColor(p["TEXT_MUTED"]))
            painter.save(); painter.translate(self.width() / 2.0, (42.0 * scale + self.height() - 6.0 * scale) / 2.0); painter.rotate(-90)
            span = max(24.0, self.height() - 46.0)
            painter.drawText(QtCore.QRectF(-span / 2.0, -10, span, 20), QtCore.Qt.AlignmentFlag.AlignCenter, "ANCHORLINE")
            painter.restore()
        def mousePressEvent(self, event):
            if event.button() == QtCore.Qt.MouseButton.LeftButton and callable(self._on_click):
                self._on_click()
            event.accept()
    _CACHE["small"] = (MiniProgressBar, EdgeDockTab)
    return _CACHE["small"]

def _metric_pair(metrics: dict[str, Any], key: str) -> tuple[float, float]:
    if key == "overall":
        return float(metrics.get("overall_verified_pct", 0.0) or 0.0), float(metrics.get("overall_pct", 0.0) or 0.0)
    return float(metrics.get(f"{key}_verified_pct", 0.0) or 0.0), float(metrics.get(f"{key}_pct", 0.0) or 0.0)
TRACK_KEY_ALIASES = {"prd": "product", "fn": "function", "cd": "code"}
def _pair_from_item(item: dict[str, Any]) -> tuple[float, float]:
    total = item.get("score_pct", item.get("pct", item.get("total_pct", item.get("overall_pct", 0.0))))
    verified = item.get("verified_pct", item.get("verified", item.get("overall_verified_pct", 0.0)))
    return float(verified or 0.0), float(total or 0.0)

def extract_tracks(bundle: dict[str, Any] | None) -> list[tuple[str, float, float]]:
    """[(label, verified_pct, total_pct)] for 综合/PRD/FN/CD with tolerant source probing."""
    data = bundle or {}
    metrics = data.get("metrics") or {}
    source = data.get("tracks") or data.get("track_metrics") or data.get("dimensions") or metrics.get("dimensions") or {}
    tracks = []
    for key, label in TRACK_SPECS:
        keys = (key, TRACK_KEY_ALIASES.get(key, key))
        names = (key, *keys, label.casefold(), label.replace(" ", "").casefold())
        item, found = None, False
        if isinstance(source, dict):
            for candidate in keys:
                if isinstance(source.get(candidate), dict):
                    item, found = source[candidate], True
                    break
        elif isinstance(source, list):
            item = next((entry for entry in source if isinstance(entry, dict) and str(entry.get("key") or entry.get("id") or entry.get("name") or entry.get("label") or "").casefold() in names), None)
            found = item is not None
        verified, total = _pair_from_item(item) if found else _metric_pair(metrics, key)
        tracks.append((label, verified, total))
    return tracks

def _gate_status(item: dict[str, Any]) -> str:
    status = str(item.get("status") or item.get("verdict") or item.get("state") or "").upper()
    if "PASS" in status or status in {"OK", "GREEN", "SUCCESS"}:
        return "PASS"
    if "WARN" in status or "PENDING" in status or "AMBER" in status:
        return "WARN"
    if "FAIL" in status or "BLOCK" in status or "RED" in status or "ERROR" in status:
        return "FAIL"
    return "UNKNOWN"

def extract_gates(bundle: dict[str, Any] | None) -> list[dict[str, str]]:
    """Normalize the eight PATH gates, synthesizing dots from gate_counts when needed."""
    data = bundle or {}
    counts = data.get("gate_counts") or {}
    raw = data.get("gates") or data.get("gate_items") or data.get("gate_results") or data.get("path_gates")
    if not raw and isinstance(data.get("compliance"), dict):
        raw = data["compliance"].get("gates")
    items = []
    for index, item in enumerate(raw[:8] if isinstance(raw, list) else []):
        if not isinstance(item, dict):
            continue
        path = str(item.get("id") or item.get("path_id") or item.get("gate_id") or item.get("path") or item.get("gate") or "")
        items.append({
            "path": path if path.upper().startswith("PATH") else f"PATH-{index + 1:02d}",
            "name": str(item.get("name") or item.get("title") or item.get("label") or ""),
            "status": _gate_status(item),
            "detail": str(item.get("detail") or item.get("message") or item.get("summary") or ""),
        })
    total, passed, warned = (int(counts.get(key, 0) or 0) for key in ("total", "pass", "warn"))
    while len(items) < 8:
        index = len(items)
        status = "UNKNOWN" if total <= 0 else "PASS" if index < passed else "WARN" if index < passed + warned else "FAIL"
        items.append({"path": f"PATH-{index + 1:02d}", "name": "", "status": status, "detail": ""})
    return items[:8]

def project_name(bundle: dict[str, Any] | None, root: str | Path | None = None) -> str:
    data = bundle or {}
    project = data.get("project")
    if data.get("project_name"):
        return str(data["project_name"])
    if isinstance(project, dict) and project.get("name"):
        return str(project["name"])
    return Path(root).name if root else "AnchorLine"

def lock_badge(bundle: dict[str, Any] | None) -> str:
    data = bundle or {}
    version = str(data.get("baseline_version") or data.get("version") or "v1.0")
    return f"LOCKED {version}" if data.get("locked") else f"DRAFT {version}"

def setup_tray(hud) -> tuple[Any, Any] | None:
    """Install the AnchorLine tray icon/menu (incl. appearance themes); returns (tray, menu) or None."""
    _, QtGui, QtWidgets = _qt()
    if not QtWidgets.QSystemTrayIcon.isSystemTrayAvailable():
        return None
    p = palette(getattr(hud, "_theme", "dark"))
    tray = QtWidgets.QSystemTrayIcon(QtGui.QIcon(make_anchor_pixmap(64, p["ACCENT"], p["BASE_BG"])), hud)
    tray.setToolTip("AnchorLine 角落状态栏")
    menu = QtWidgets.QMenu()
    hud.actOpenHub = menu.addAction("打开全景架构大屏 (127.0.0.1)"); hud.actOpenHub.triggered.connect(hud._open_hub)
    theme_menu = menu.addMenu("外观主题"); hud._theme_actions = {}
    for name in ("dark", "light", "paper"):
        action = theme_menu.addAction(THEME_LABELS[name]); action.setCheckable(True)
        action.setChecked(theme_name(getattr(hud, "_theme", "dark")) == name)
        action.triggered.connect(lambda _=False, n=name: hud.set_theme(n))
        hud._theme_actions[name] = action
    menu.addSeparator()
    hud.actSmart = menu.addAction("智能显隐：仅开发窗口前台时显示"); hud.actAlways = menu.addAction("始终常驻显示")
    for action, mode in ((hud.actSmart, "smart"), (hud.actAlways, "always")):
        action.setCheckable(True); action.setChecked(hud._visibility_mode == mode)
        action.triggered.connect(lambda _=False, m=mode: hud._set_visibility_mode(m))
    hud.actQuit = menu.addAction("退出角落状态栏"); hud.actQuit.triggered.connect(hud._quit)
    tray.setContextMenu(menu); tray.activated.connect(hud._on_tray_activated); tray.show()
    return tray, menu

def grab_composite(widgets, out_path: str | Path, theme: str = "dark") -> Path:
    """Grab multiple visible HUD windows into one opaque PNG snapshot."""
    QtCore, QtGui, QtWidgets = _qt()
    app = QtWidgets.QApplication.instance()
    if app is not None:
        app.processEvents()
    for widget in widgets:
        widget.ensurePolished()
    rects = [QtCore.QRect(widget.mapToGlobal(QtCore.QPoint(0, 0)), widget.size()) for widget in widgets]
    union = rects[0]
    for rect in rects[1:]:
        union = union.united(rect)
    pixmap = QtGui.QPixmap(union.size()); pixmap.fill(QtGui.QColor(palette(theme)["BASE_BG"]))
    painter = QtGui.QPainter(pixmap); painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    for widget, rect in zip(widgets, rects):
        painter.drawPixmap(rect.topLeft() - union.topLeft(), widget.grab())
    painter.end()
    output = Path(out_path); output.parent.mkdir(parents=True, exist_ok=True)
    pixmap.save(str(output), "PNG")
    return output

def open_hub_async(root: str | None, session_id: str = "", view: str = "") -> None:
    """Launch the web hub in a daemon thread, tolerating older/newer signatures."""
    import threading
    def worker():
        try:
            from .web_hub import ensure_web_hub_running
        except Exception:
            return
        for kwargs in ({"open_browser": True, "session_id": session_id, "view": view},
                       {"open_browser": True}, {"launch_browser": True}, {}):
            try:
                ensure_web_hub_running(root, **kwargs); return
            except TypeError:
                continue
            except Exception:
                return
    threading.Thread(target=worker, name="anchorline-hud-open-hub", daemon=True).start()

def build_popover_class():
    """Build the embedded four-tab drawer class used as widget.popover."""
    if "popover" in _CACHE:
        return _CACHE["popover"]
    from .corner_hud_qt_views import build_drawer_class
    _CACHE["popover"] = build_drawer_class()
    return _CACHE["popover"]
