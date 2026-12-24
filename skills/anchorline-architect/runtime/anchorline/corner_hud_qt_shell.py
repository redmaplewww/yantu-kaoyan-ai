"""HUD shell composition and mode/theme orchestration (PySide6 stays lazy, public API lives on the widget)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from .corner_hud import (
    evaluate_visibility_and_project,
    host_for_process,
    inspect_foreground_window,
    write_active_workspace,
)
from .corner_hud_qt_popover import (
    build_hud_qss,
    make_anchor_pixmap,
    make_hud_icon,
    palette,
    place_anchored,
    place_dock,
    theme_name,
)
from .corner_hud_qt_surface import _button, _label, apply_scale, populate_m_surface, render_surface
from .corner_hud_tracks import latest_ide_host, norm_root, read_active_workspace, save_hud_prefs
from .store import list_registered_projects


def _qt():
    from PySide6 import QtCore, QtGui, QtWidgets
    return QtCore, QtGui, QtWidgets


def build_body(owner) -> None:
    """Compose the S pill bar, M navigator card and embedded L drawer on the owner widget."""
    QtCore, QtGui, QtWidgets = _qt()
    owner._pillBar = QtWidgets.QWidget(owner); owner._pillBar.setObjectName("pillBar")
    bar = QtWidgets.QHBoxLayout(owner._pillBar); bar.setContentsMargins(14, 0, 12, 0); bar.setSpacing(8)
    owner.lblProjectShort = _label(owner._pillBar, "AnchorLine", bold=True, px=12, obj="lblProjectName")
    owner.lblLock = _label(owner._pillBar, "AnchorLine", bold=True, px=12)
    owner.miniProgressBar = owner._mini_class(owner._pillBar)
    owner.lblPct = _label(owner._pillBar, "--", px=12, bold=True)
    owner.lblFocusChip = _label(owner._pillBar, "焦点未认领", px=12)
    owner.lblGateLamp = _label(owner._pillBar, "门禁 0/8", px=12)
    owner.btnPillZoomOut = _button(owner._pillBar, "−", "btnPillZoomOut", px=11)
    owner.lblPillZoom = _label(owner._pillBar, "100%", px=11, obj="lblPillZoom")
    owner.btnPillZoomIn = _button(owner._pillBar, "+", "btnPillZoomIn", px=11)
    owner.btnPillToM = _button(owner._pillBar, "卡", "btnPillToM", px=11)
    owner.btnPillExpand = _button(owner._pillBar, "详", "btnPillExpand", px=11)
    for widget in (owner.lblProjectShort, owner.lblLock, owner.miniProgressBar, owner.lblPct, owner.lblFocusChip,
                   owner.lblGateLamp, owner.btnPillZoomOut, owner.lblPillZoom, owner.btnPillZoomIn,
                   owner.btnPillToM, owner.btnPillExpand):
        bar.addWidget(widget)
    owner._cardPanel = populate_m_surface(owner)
    owner._cardPanel.layout().addWidget(owner._popover)
    outer = QtWidgets.QVBoxLayout(owner); outer.setContentsMargins(0, 0, 0, 0); outer.setSpacing(0)
    outer.addWidget(owner._pillBar); outer.addWidget(owner._cardPanel)
    owner._pillBar.setVisible(owner._mode == "s"); owner._cardPanel.setVisible(owner._mode in ("m", "l")); owner._popover.setVisible(owner._mode == "l")
    owner.setStyleSheet(build_hud_qss(owner._theme, owner._zoom_pct / 100.0))
    owner.btnZoomIn.clicked.connect(owner.zoom_in); owner.btnZoomOut.clicked.connect(owner.zoom_out)
    owner.btnToggleExpand.clicked.connect(lambda: owner.set_view_mode("m" if owner._mode == "l" else "l"))
    owner.btnCompactS.clicked.connect(lambda: owner.set_view_mode("s"))
    owner.btnEdgeDock.clicked.connect(lambda: owner.set_view_mode("dock"))
    owner.btnPillZoomIn.clicked.connect(owner.zoom_in); owner.btnPillZoomOut.clicked.connect(owner.zoom_out)
    owner.btnPillToM.clicked.connect(lambda: owner.set_view_mode("m"))
    owner.btnPillExpand.clicked.connect(lambda: owner.set_view_mode("l"))
    owner.btnFollow.clicked.connect(owner.follow_session)
    owner.btnQuickAll.clicked.connect(owner._quick_sessions)
    owner.sessionCombo.currentIndexChanged.connect(lambda _i: owner._on_session_combo(owner.sessionCombo.currentData()))
    owner.shieldUsage._on_click = lambda: owner._open_l_tab(0)
    owner.shieldRef._on_click = lambda: owner._open_l_tab(1)
    owner.shieldGate._on_click = lambda: owner._open_l_tab(2)


def refresh_style(owner) -> None:
    """Re-apply scaled QSS, palette and vector icons after every zoom/theme change."""
    QtCore, _, _ = _qt()
    scale = owner._zoom_pct / 100.0
    qss = build_hud_qss(owner._theme, scale)
    for widget in (owner, owner._popover, owner._dock_tab):
        widget.setStyleSheet(qss)
    for widget in (owner._popover, owner._dock_tab, owner.miniProgressBar, getattr(owner, "moduleMatrix", None)):
        if widget is None:
            continue
        if hasattr(widget, "set_theme"):
            widget.set_theme(owner._theme)
        if hasattr(widget, "set_scale"):
            widget.set_scale(scale)
    for badge in (owner.shieldUsage, owner.shieldRef, owner.shieldGate):
        badge.set_theme(owner._theme); badge.set_scale(scale)
    p = palette(owner._theme)
    owner.anchorIcon.setPixmap(make_anchor_pixmap(18, p["ACCENT"], p["BASE_BG"]))
    size = max(12, int(round(14 * scale)))
    icons = ((owner.btnEdgeDock, "edge"), (owner.btnCompactS, "collapse"),
             (owner.btnToggleExpand, "collapse_down" if owner._mode == "l" else "expand"),
             (owner.btnPillToM, "card"), (owner.btnPillExpand, "expand"),
             (owner.btnOpenHub, "external"), (owner._popover.btnOpenHub, "external"))
    for btn, name in icons:
        btn.setIcon(make_hud_icon(name, p["ACCENT"], size)); btn.setIconSize(QtCore.QSize(size, size))
    owner._popover.btnEdgeDock.hide()
    owner.update(); owner._popover.update(); owner._dock_tab.update()


def apply_scale_owner(owner) -> None:
    scale = owner._zoom_pct / 100.0
    apply_scale(owner, scale); apply_scale(owner._dock_tab, scale)
    owner.lblZoomPct.setText(f"{owner._zoom_pct}%"); owner.lblPillZoom.setText(f"{owner._zoom_pct}%")
    refresh_style(owner)


def resize_for_mode(owner) -> None:
    """S 38px, M 540px wide / <=340px tall, L 580px wide / <=82% screen, dock 42x126."""
    scale = owner._zoom_pct / 100.0
    if owner._mode == "s":
        owner.layout().activate()
        width = max(int(540 * scale), int(owner._pillBar.sizeHint().width()) + 18)
        owner.setFixedWidth(width); owner.setFixedHeight(int(38 * scale))
    elif owner._mode == "dock":
        owner.setFixedWidth(int(42 * scale)); owner.setFixedHeight(int(126 * scale))
    else:
        owner.setFixedWidth(int((540 if owner._mode == "m" else 580) * scale))
        owner.layout().activate()
        if hasattr(owner, "_cardPanel"):
            owner._cardPanel.layout().activate()
        hint = int(owner.layout().sizeHint().height()) + 2
        if owner._mode == "m":
            owner.setFixedHeight(min(max(int(292 * scale), hint), int(440 * scale)))
        else:
            screen = owner._screen()
            cap = int(screen.availableGeometry().height() * 0.82) if screen is not None else int(900 * scale)
            owner.setFixedHeight(min(max(int(300 * scale), hint), cap))


def apply_mode(owner, show_window: bool = True) -> None:
    mode = owner._mode
    owner._pillBar.setVisible(mode == "s"); owner._cardPanel.setVisible(mode in ("m", "l"))
    owner._popover.setVisible(mode == "l"); owner._dock_tab.hide()
    for widget in (getattr(owner, "shieldsRow", None), getattr(owner, "boxFocusSummary", None)):
        if widget is not None:
            widget.setVisible(mode == "m")
    if mode == "dock":
        place_dock(owner); owner._dock_tab.show()
        if show_window:
            owner.hide()
        return
    resize_for_mode(owner)
    if show_window:
        owner.show()
    if mode == "l":
        owner._popover.show(); owner._popover.raise_()
    place_anchored(owner)


def set_theme(owner, theme: str) -> None:
    owner._theme = theme_name(theme)
    try:
        save_hud_prefs({"theme": owner._theme})
    except Exception:
        pass
    refresh_style(owner)
    render_surface(owner, owner._bundle, owner._root)
    owner._popover.apply_bundle(owner._bundle, owner._root)
    tray = getattr(owner, "_tray", None)
    if tray is not None:
        QtGui = _qt()[1]; p = palette(owner._theme)
        tray.setIcon(QtGui.QIcon(make_anchor_pixmap(64, p["ACCENT"], p["BASE_BG"])))
    for name, action in (getattr(owner, "_theme_actions", {}) or {}).items():
        action.setChecked(name == owner._theme)
    owner.update()


def open_l_tab(owner, index: int) -> None:
    owner.set_view_mode("l")
    try:
        owner._popover.tabs.setCurrentIndex(int(index))
    except (TypeError, ValueError):
        pass


def switch_root(owner, new_root: str | Path) -> None:
    """Adopt a project root; a manual session pin never survives crossing projects."""
    if not new_root or norm_root(new_root) == norm_root(owner._root):
        return
    owner._root = Path(new_root)
    if owner._manual_session or owner._selected_sid:
        owner._manual_session, owner._selected_sid = False, ""
        try:
            save_hud_prefs({"selected_session_id": ""})
        except Exception:
            pass
    owner._wake_refresh.set()


def tick_visibility(owner) -> None:
    """Foreground routing with a stable _last_ide_host so the other host cannot hijack the HUD."""
    try:
        registered = list_registered_projects()
    except Exception:
        registered = []
    foreground = inspect_foreground_window()
    host = host_for_process(str(foreground.get("process_name") or ""))
    if host in ("antigravity", "zcode"):
        owner._last_ide_host = host
    owner._active_host = host or owner._last_ide_host
    active_ws = read_active_workspace(owner._last_ide_host) if owner._last_ide_host else read_active_workspace()
    decision = evaluate_visibility_and_project(
        foreground, self_pid=os.getpid(), hud_interacting=bool(owner._popover.isVisible() or owner._dragged),
        visibility_mode=owner._visibility_mode, registered_projects=registered, active_ws=active_ws,
        current_root=str(owner._root or ""))
    root = str(decision.get("project_root") or "")
    if root:
        switch_root(owner, root)
    if not decision.get("should_show"):
        owner.hide(); owner._popover.hide(); owner._dock_tab.hide()
    elif owner._mode == "dock":
        owner.hide(); owner._popover.hide(); place_dock(owner); owner._dock_tab.show()
    else:
        owner._dock_tab.hide(); owner.show()
        if owner._mode == "l":
            owner._popover.show()


def tick_agy(owner) -> None:
    """Follow the Antigravity conversation the user just clicked; never steal from ZCode."""
    if os.environ.get("ANCHORLINE_DISABLE_AGY_FOLLOW") == "1" or owner._active_host == "zcode":
        return
    try:
        from .corner_hud_agy_watch import read_active_session
        active = read_active_session(list_registered_projects())
    except Exception:
        return
    root = str((active or {}).get("project_root") or "")
    sid = str((active or {}).get("session_id") or "")
    if not root or not sid:
        return
    if (norm_root(root), sid) == (norm_root(owner._root), owner._agy_sid) and not owner._manual_session:
        return
    title = str(active.get("title") or "")
    try:
        from .corner_hud_sessions import adopt_external_session
        adopt_external_session(root, sid, title, host="antigravity")
    except Exception:
        pass
    try:
        write_active_workspace(root, True, active_session_id=sid, session_title=title, host="antigravity")
    except Exception:
        pass
    switch_root(owner, root)
    owner._manual_session, owner._selected_sid = False, sid
    owner._agy_sid, owner._last_ide_host, owner._active_host = sid, "antigravity", "antigravity"
    owner._wake_refresh.set()


def tick_zcode(owner) -> None:
    """Unconditionally follow the ZCode session in front; a manual pin never survives a switch."""
    if os.environ.get("ANCHORLINE_DISABLE_ZCODE_FOLLOW") == "1" or owner._active_host == "antigravity":
        return
    try:
        from .corner_hud_sessions import adopt_external_session
        from .zcode_session_watch import read_active_session
        active = read_active_session(list_registered_projects())
    except Exception:
        return
    root, sid = str((active or {}).get("project_root") or ""), str((active or {}).get("session_id") or "")
    if not root or not sid or (norm_root(root), sid) == (norm_root(owner._root), owner._zcode_sid):
        return
    title = str(active.get("title") or "")
    try:
        adopt_external_session(root, sid, title)
    except Exception:
        pass
    try:
        write_active_workspace(root, True, active_session_id=sid, session_title=title, host="zcode")
    except Exception:
        pass
    switch_root(owner, root)
    owner._manual_session, owner._selected_sid = False, sid
    owner._zcode_sid = sid
    owner._wake_refresh.set()
