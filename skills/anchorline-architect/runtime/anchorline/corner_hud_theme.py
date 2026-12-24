"""HUD theme palettes, scaled QSS builder and code-drawn vector icons (zero external assets)."""

from __future__ import annotations

from typing import Any

FONT_UI = "Microsoft YaHei UI"
FONT_MONO = "Cascadia Mono"
FONT_DISPLAY = "Segoe UI"

HUD_THEMES: dict[str, dict[str, str]] = {
    "dark": {
        "BASE_BG": "#161A21", "PANEL_BG": "#1E232D", "SUBTLE_BG": "#252B37", "LINE": "#2F3746",
        "ACCENT": "#2DD4BF", "ACCENT_SOFT": "rgba(45,212,191,0.14)", "TEXT_MAIN": "#F4F4F5",
        "TEXT_MUTED": "#9CA3AF", "GREEN": "#4ADE80", "AMBER": "#FBBF24", "RED": "#F87171",
        "TRACK_BG": "#2A3140",
    },
    "light": {
        "BASE_BG": "#FAFAFA", "PANEL_BG": "#FFFFFF", "SUBTLE_BG": "#F4F4F5", "LINE": "#D4D4D8",
        "ACCENT": "#0F766E", "ACCENT_SOFT": "#CCFBF1", "TEXT_MAIN": "#18181B",
        "TEXT_MUTED": "#52525B", "GREEN": "#15803D", "AMBER": "#B45309", "RED": "#B91C1C",
        "TRACK_BG": "#E4E4E7",
    },
    "paper": {
        "BASE_BG": "#F6F1E7", "PANEL_BG": "#FDFBF7", "SUBTLE_BG": "#EDE5D5", "LINE": "#D2C4AD",
        "ACCENT": "#B4472F", "ACCENT_SOFT": "rgba(180,71,47,0.12)", "TEXT_MAIN": "#1D1A16",
        "TEXT_MUTED": "#6B5E4F", "GREEN": "#3D6B4F", "AMBER": "#A9762E", "RED": "#A63A2A",
        "TRACK_BG": "#DFD4C0",
    },
}
DEFAULT_THEME = "dark"
THEME_LABELS = {"dark": "蓝图深色", "light": "蓝图浅色", "paper": "纸墨精修"}


def theme_name(value: Any) -> str:
    return str(value) if str(value) in HUD_THEMES else DEFAULT_THEME


def palette(theme: Any = None) -> dict[str, str]:
    return HUD_THEMES[theme_name(theme)]


def status_color(status: Any, theme: Any = None) -> str:
    p, text = palette(theme), str(status or "").upper()
    if "FAIL" in text or "BLOCK" in text or "RED" in text:
        return p["RED"]
    if "WARN" in text or "PENDING" in text or "AMBER" in text or "POLISH" in text:
        return p["AMBER"]
    if "PASS" in text or "OK" in text or "GREEN" in text:
        return p["GREEN"]
    return p["TEXT_MUTED"]


def _px(value: float, scale: float, floor: int = 10) -> int:
    return max(floor, int(round(float(value) * float(scale or 1.0))))


def build_hud_qss(theme: Any = None, scale: float = 1.0) -> str:
    """Scale-aware stylesheet: tab/button/combo font sizes are written explicitly every zoom step."""
    p = palette(theme)
    tab_fs, btn_fs = _px(12, scale), _px(11, scale)
    pad_v, pad_h = max(3, _px(4, scale, 3)), max(6, _px(10, scale, 6))
    tab_pv, tab_ph = max(4, _px(8, scale, 4)), max(8, _px(12, scale, 8))
    return (
        f"QPushButton {{ color:{p['TEXT_MAIN']}; background:{p['SUBTLE_BG']}; border:1px solid {p['LINE']};"
        f" border-radius:7px; padding:{pad_v}px {pad_h}px; font-size:{btn_fs}px; }}"
        f"QPushButton:hover {{ background:{p['PANEL_BG']}; }}"
        f"QLabel {{ background:transparent; color:{p['TEXT_MAIN']}; }}"
        f"QLabel[role=\"muted\"] {{ color:{p['TEXT_MUTED']}; }}"
        f"QLabel[role=\"accent\"] {{ color:{p['ACCENT']}; }}"
        f"QLabel[role=\"ok\"] {{ color:{p['GREEN']}; }}"
        f"QLabel[role=\"warn\"] {{ color:{p['AMBER']}; }}"
        f"QLabel[role=\"err\"] {{ color:{p['RED']}; }}"
        f"QTabWidget::pane {{ border:1px solid {p['LINE']}; background:{p['BASE_BG']}; border-radius:8px; }}"
        f"QTabBar::tab {{ color:{p['TEXT_MUTED']}; background:{p['SUBTLE_BG']}; padding:{tab_pv}px {tab_ph}px;"
        f" border-radius:8px 8px 0 0; margin-right:4px; font-size:{tab_fs}px; }}"
        f"QTabBar::tab:selected {{ color:{p['TEXT_MAIN']}; background:{p['BASE_BG']}; border:1px solid {p['LINE']};"
        f" border-bottom-color:{p['BASE_BG']}; font-weight:600; font-size:{tab_fs}px; }}"
        f"QComboBox {{ color:{p['TEXT_MAIN']}; background:{p['PANEL_BG']}; border:1px solid {p['LINE']};"
        f" border-radius:6px; padding:{max(2, pad_v - 1)}px {max(5, pad_h - 2)}px; font-size:{btn_fs}px; }}"
        f"QComboBox QAbstractItemView {{ background:{p['PANEL_BG']}; color:{p['TEXT_MAIN']};"
        f" selection-background-color:{p['ACCENT']}; selection-color:{p['BASE_BG']}; }}"
        f"QScrollArea {{ border:none; background:transparent; }}"
        f"QScrollArea, QScrollArea > QWidget, QScrollArea > QWidget > QWidget {{ background:transparent; border:none; }}"
        f"QScrollBar:vertical {{ background:transparent; width:{max(6, _px(8, scale, 6))}px; margin:0; }}"
        f"QScrollBar::handle:vertical {{ background:{p['LINE']}; border-radius:3px; min-height:18px; }}"
        f"QToolTip {{ background:{p['TEXT_MAIN']}; color:{p['BASE_BG']}; border:1px solid {p['LINE']};"
        f" padding:6px 8px; font-size:{_px(12, scale)}px; }}"
    )


def _qt():
    from PySide6 import QtCore, QtGui, QtWidgets
    return QtCore, QtGui, QtWidgets


def make_hud_icon(name: str, color: str = "", size: int = 16):
    """Vector QIcon factory: anchor / edge / collapse / expand / external / card / detail."""
    QtCore, QtGui, _ = _qt()
    p = palette()
    tint = QtGui.QColor(color or p["ACCENT"])
    pm = QtGui.QPixmap(int(size), int(size))
    pm.fill(QtCore.Qt.GlobalColor.transparent)
    painter = QtGui.QPainter(pm)
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    pen = QtGui.QPen(tint, max(1.4, size / 10.0))
    pen.setCapStyle(QtCore.Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(QtCore.Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
    s = float(size)
    if name == "anchor":
        painter.drawEllipse(QtCore.QRectF(s * 0.36, s * 0.12, s * 0.28, s * 0.28))
        painter.drawLine(QtCore.QPointF(s * 0.5, s * 0.4), QtCore.QPointF(s * 0.5, s * 0.86))
        painter.drawLine(QtCore.QPointF(s * 0.26, s * 0.52), QtCore.QPointF(s * 0.74, s * 0.52))
        painter.drawArc(QtCore.QRectF(s * 0.18, s * 0.56, s * 0.64, s * 0.42), 200 * 16, 140 * 16)
    elif name == "edge":
        painter.drawLine(QtCore.QPointF(s * 0.66, s * 0.16), QtCore.QPointF(s * 0.66, s * 0.84))
        painter.drawLine(QtCore.QPointF(s * 0.66, s * 0.16), QtCore.QPointF(s * 0.34, s * 0.16))
        painter.drawLine(QtCore.QPointF(s * 0.66, s * 0.84), QtCore.QPointF(s * 0.34, s * 0.84))
        painter.drawLine(QtCore.QPointF(s * 0.34, s * 0.16), QtCore.QPointF(s * 0.34, s * 0.36))
        painter.drawLine(QtCore.QPointF(s * 0.34, s * 0.64), QtCore.QPointF(s * 0.34, s * 0.84))
    elif name == "collapse":
        painter.drawLine(QtCore.QPointF(s * 0.2, s * 0.5), QtCore.QPointF(s * 0.8, s * 0.5))
    elif name == "expand":
        painter.drawLine(QtCore.QPointF(s * 0.22, s * 0.62), QtCore.QPointF(s * 0.5, s * 0.34))
        painter.drawLine(QtCore.QPointF(s * 0.5, s * 0.34), QtCore.QPointF(s * 0.78, s * 0.62))
    elif name == "collapse_down":
        painter.drawLine(QtCore.QPointF(s * 0.22, s * 0.38), QtCore.QPointF(s * 0.5, s * 0.66))
        painter.drawLine(QtCore.QPointF(s * 0.5, s * 0.66), QtCore.QPointF(s * 0.78, s * 0.38))
    elif name == "external":
        painter.drawLine(QtCore.QPointF(s * 0.28, s * 0.72), QtCore.QPointF(s * 0.72, s * 0.28))
        painter.drawLine(QtCore.QPointF(s * 0.44, s * 0.24), QtCore.QPointF(s * 0.76, s * 0.24))
        painter.drawLine(QtCore.QPointF(s * 0.76, s * 0.24), QtCore.QPointF(s * 0.76, s * 0.56))
    elif name == "card":
        painter.drawRoundedRect(QtCore.QRectF(s * 0.16, s * 0.24, s * 0.68, s * 0.52), 2.0, 2.0)
        painter.drawLine(QtCore.QPointF(s * 0.26, s * 0.42), QtCore.QPointF(s * 0.74, s * 0.42))
    elif name == "detail":
        for offset in (0.3, 0.5, 0.7):
            painter.drawEllipse(QtCore.QPointF(s * 0.24, s * offset), 1.2, 1.2)
            painter.drawLine(QtCore.QPointF(s * 0.38, s * offset), QtCore.QPointF(s * 0.78, s * offset))
    else:
        painter.drawEllipse(QtCore.QRectF(s * 0.26, s * 0.26, s * 0.48, s * 0.48))
    painter.end()
    return QtGui.QIcon(pm)


def make_anchor_pixmap(size: int = 64, color: str = "", bg: str = "") -> Any:
    """Code-drawn anchor tray icon tinted by the active theme (zero external image dependency)."""
    QtCore, QtGui, _ = _qt()
    p = palette()
    tint, base = color or p["ACCENT"], bg or p["BASE_BG"]
    pm = QtGui.QPixmap(size, size)
    pm.fill(QtCore.Qt.GlobalColor.transparent)
    painter = QtGui.QPainter(pm)
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    painter.setPen(QtGui.QPen(QtGui.QColor(tint), max(2.0, size * 0.05)))
    painter.setBrush(QtGui.QColor(base))
    painter.drawEllipse(QtCore.QRectF(2, 2, size - 4, size - 4))
    pen = QtGui.QPen(QtGui.QColor(tint), max(2, size // 11))
    pen.setCapStyle(QtCore.Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
    cx = size / 2.0
    painter.drawEllipse(QtCore.QRectF(cx - size * 0.10, size * 0.15, size * 0.20, size * 0.20))
    painter.drawLine(QtCore.QPointF(cx, size * 0.34), QtCore.QPointF(cx, size * 0.74))
    painter.drawLine(QtCore.QPointF(cx - size * 0.17, size * 0.44), QtCore.QPointF(cx + size * 0.17, size * 0.44))
    painter.drawArc(QtCore.QRectF(cx - size * 0.27, size * 0.47, size * 0.54, size * 0.42), 200 * 16, 140 * 16)
    painter.end()
    return pm
