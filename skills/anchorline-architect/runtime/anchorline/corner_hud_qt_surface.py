"""M-mode navigator surface, single-row session bar, shield badges and shared HUD widget primitives."""

from __future__ import annotations

from typing import Any

from .corner_hud_qt_modmap import create_module_matrix_widget
from .corner_hud_qt_popover import (
    AMBER, BASE_BG, BORDER_TEAL, GREEN, LINE, PANEL_BG, RED, TEXT_MAIN, TEXT_MUTED, TRACK_SPECS,
    build_hud_qss, extract_gates, extract_tracks, lock_badge, make_anchor_pixmap, make_hud_icon,
    paint_dual_bar, palette, project_name, status_color,
)
from .corner_hud_shields import ALL_SESSIONS_ID, LOCAL_SESSION_ID

_CACHE: dict[str, Any] = {}
ROLE_BY_COLOR = {TEXT_MAIN: "main", TEXT_MUTED: "muted", GREEN: "ok", AMBER: "warn", RED: "err", BORDER_TEAL: "accent"}


def _qt():
    from PySide6 import QtCore, QtGui, QtWidgets
    return QtCore, QtGui, QtWidgets


def _font(widget, px: int, family: str = ""):
    widget.setProperty("basePx", int(px)); font = widget.font()
    font.setFamily(family or "Microsoft YaHei UI"); font.setPixelSize(int(px)); widget.setFont(font); return widget


def _label(parent, text="", *, color=None, px=13, bold=False, wrap=False, obj="", family="", role=""):
    _, _, QtWidgets = _qt()
    widget = QtWidgets.QLabel(text, parent)
    _font(widget, px, family)
    role = role or ROLE_BY_COLOR.get(color or "", "")
    if role:
        widget.setProperty("role", role)
    elif color:
        widget.setStyleSheet(f"color:{color};")
    widget.setWordWrap(wrap)
    if bold:
        font = widget.font(); font.setBold(True); widget.setFont(font)
    if obj: widget.setObjectName(obj)
    return widget


def _button(parent, text: str, obj="", px=12, family=""):
    _, _, QtWidgets = _qt()
    widget = QtWidgets.QPushButton(text, parent)
    _font(widget, px, family)
    if obj: widget.setObjectName(obj)
    return widget


def apply_scale(root, scale: float) -> None:
    """Scale every marked widget font / fixed size so zoom feels truly proportional."""
    _, _, QtWidgets = _qt()
    for widget in [root, *root.findChildren(QtWidgets.QWidget)]:
        base = widget.property("basePx")
        if base:
            font = widget.font(); font.setPixelSize(max(11, int(round(float(base) * scale)))); widget.setFont(font)
        height, width = widget.property("baseH"), widget.property("baseW")
        if height: widget.setFixedHeight(max(2, int(round(float(height) * scale))))
        if width: widget.setFixedWidth(max(4, int(round(float(width) * scale))))


def item_text(item: Any) -> str:
    if not isinstance(item, dict):
        return str(item)
    content = (
        item.get("content") or item.get("detail") or item.get("summary") or item.get("reason")
        or item.get("title") or item.get("label") or ""
    )
    head = str(item.get("id") or "").strip()
    target = str(item.get("target_id") or "").strip()
    if target:
        head = f"{head} [{target}]" if head else f"[{target}]"
    if head and content:
        return f"{head}: {content}"
    return head or str(content)


def session_view(data: dict[str, Any] | None) -> dict[str, Any]:
    """Current-session view; legacy capsule bundles fall back to top-level fields gracefully."""
    bundle = data or {}
    view = bundle.get("current_session_view")
    if isinstance(view, dict):
        return view
    focus = bundle.get("focus") if isinstance(bundle.get("focus"), dict) else {}
    return {"session_id": bundle.get("active_session_id") or "__all__", "short_id": "ALL", "title": project_name(bundle),
            "focus": focus, "focus_inherited": True, "changed_files": [], "impacted_nodes": {}, "shields": {},
            "gate_results": extract_gates(bundle), "gate_counts": bundle.get("gate_counts") or {}}


def _bar_class():
    if "bar" in _CACHE:
        return _CACHE["bar"]
    QtCore, QtGui, QtWidgets = _qt()
    class DualTrackBar(QtWidgets.QWidget):
        def __init__(self, parent=None, height=12):
            super().__init__(parent)
            self.setProperty("baseH", int(height)); self.setFixedHeight(int(height))
            self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Fixed)
            self.verified_pct = self.total_pct = 0.0; self._theme = "dark"
        def set_values(self, verified_pct, total_pct):
            self.verified_pct, self.total_pct = float(verified_pct or 0.0), float(total_pct or 0.0)
            self.update()
        def set_theme(self, theme: str) -> None:
            self._theme = theme; self.update()
        def paintEvent(self, event):
            painter = QtGui.QPainter(self)
            painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
            paint_dual_bar(painter, QtCore.QRectF(self.rect()).adjusted(0.5, 1.0, -0.5, -1.0), self.verified_pct, self.total_pct, palette(self._theme))
    _CACHE["bar"] = DualTrackBar
    return DualTrackBar


def _shield_class():
    if "shield" in _CACHE:
        return _CACHE["shield"]
    QtCore, QtGui, QtWidgets = _qt()
    class ShieldBadge(QtWidgets.QFrame):
        def __init__(self, parent=None, title="护栏"):
            super().__init__(parent)
            self._accent, self._title, self._theme, self._scale = LINE, title, "dark", 1.0
            self._on_click = None
            self.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
            self._box = QtWidgets.QVBoxLayout(self); self._box.setContentsMargins(10, 7, 10, 7); self._box.setSpacing(3)
            self.lblTitle = _label(self, title, color=TEXT_MUTED, px=12)
            self.lblLabel = _label(self, "—", px=14, bold=True)
            self.lblDetail = _label(self, "", color=TEXT_MUTED, px=12)
            self._box.addWidget(self.lblTitle); self._box.addWidget(self.lblLabel); self._box.addWidget(self.lblDetail)
        def set_theme(self, theme: str) -> None:
            self._theme = theme; self.update()
        def set_scale(self, scale: float) -> None:
            self._scale = float(scale or 1.0)
            self._box.setSpacing(max(1, int(round(2 * self._scale))))
            margin = max(5, int(round(6 * self._scale)))
            self._box.setContentsMargins(margin, max(3, int(round(4 * self._scale))), margin, max(3, int(round(4 * self._scale))))
        def set_shield(self, shield: dict[str, Any] | None) -> None:
            data = shield if isinstance(shield, dict) else {}
            self._accent = status_color(data.get("status"), self._theme)
            self.lblTitle.setText(str(data.get("title") or self._title))
            self.lblLabel.setText(str(data.get("label") or "—"))
            detail = str(data.get("detail") or "")
            counts = data.get("gate_counts") if isinstance(data.get("gate_counts"), dict) else {}
            if not detail and counts:
                detail = f"{counts.get('pass', 0)}/{counts.get('total', 8)}"
            if detail:
                detail = self.lblDetail.fontMetrics().elidedText(detail, QtCore.Qt.TextElideMode.ElideRight, max(60, self.width() - 26))
            self.lblDetail.setText(detail)
            self.lblDetail.setToolTip(str(data.get("detail") or ""))
            self.update()
        def mousePressEvent(self, event):
            if event.button() == QtCore.Qt.MouseButton.LeftButton and callable(self._on_click):
                self._on_click()
            event.accept()
        def paintEvent(self, event):
            painter = QtGui.QPainter(self)
            painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
            rect = QtCore.QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
            p = palette(self._theme)
            painter.setBrush(QtGui.QColor(p["PANEL_BG"]))
            painter.setPen(QtGui.QPen(QtGui.QColor(p["LINE"]), 1.0))
            painter.drawRoundedRect(rect, 8, 8)
            painter.setPen(QtCore.Qt.PenStyle.NoPen); painter.setBrush(QtGui.QColor(self._accent))
            painter.drawRoundedRect(QtCore.QRectF(rect.left(), rect.top() + 2, 3.0, max(2.0, rect.height() - 4)), 1.5, 1.5)
    _CACHE["shield"] = ShieldBadge
    return ShieldBadge


def _session_label(item: dict[str, Any]) -> str:
    sid = str(item.get("session_id") or "")
    count = int(item.get("changed_count", item.get("changed_file_count", 0)) or 0)
    if sid == ALL_SESSIONS_ID:
        return f"∑全局 · 合并视图 ({count})"
    if sid == LOCAL_SESSION_ID:
        return f"本地 · 本地手动编辑 ({count})"
    short, title = str(item.get("short_id") or sid[:6]), str(item.get("title") or "").strip()
    placeholder = title == sid[:6] or (sid.startswith("sess_") and len(sid) >= 9 and title == sid[5:9])
    if not title or title in (short, sid) or placeholder:
        title = f"新会话 · {short}"
    return f"[{short}] {title} ({count})"


def populate_m_surface(owner) -> Any:
    """Build the persistent M-mode navigator card and expose its widgets on the owner."""
    QtCore, _, QtWidgets = _qt()
    DualTrackBar, ShieldBadge = _bar_class(), _shield_class()
    panel = QtWidgets.QWidget(owner); panel.setObjectName("mCard")
    box = QtWidgets.QVBoxLayout(panel); box.setContentsMargins(12, 10, 12, 10); box.setSpacing(6)
    top = QtWidgets.QHBoxLayout(); top.setSpacing(4)
    owner.anchorIcon = QtWidgets.QLabel(panel); owner.anchorIcon.setPixmap(make_anchor_pixmap(18))
    owner.lblProjectTitle = _label(panel, "AnchorLine", px=14, bold=True, obj="lblProjectTitle")
    owner.lblProjectTitle.setMinimumWidth(0)
    owner.lblLockBadge = _label(panel, "LOCKED", color=TEXT_MUTED, px=11)
    owner.lblWarningBadge = _label(panel, "", color=AMBER, px=12, bold=True)
    top.addWidget(owner.anchorIcon); top.addWidget(owner.lblProjectTitle, 1); top.addWidget(owner.lblLockBadge); top.addWidget(owner.lblWarningBadge)
    owner.btnZoomOut = _button(panel, "−", "btnZoomOut")
    owner.lblZoomPct = _label(panel, "100%", px=12, obj="lblZoomPct")
    owner.btnZoomIn = _button(panel, "+", "btnZoomIn")
    owner.btnToggleExpand = _button(panel, "展开", "btnToggleExpand")
    owner.btnCompactS = _button(panel, "", "btnCompactS")
    owner.btnCompactS.setToolTip("收窄为 S 紧凑条")
    owner.btnEdgeDock = _button(panel, "", "btnEdgeDock")
    owner.btnEdgeDock.setToolTip("贴边隐藏")
    for compact, width in ((owner.btnZoomOut, 26), (owner.lblZoomPct, 40), (owner.btnZoomIn, 26),
                           (owner.btnCompactS, 28), (owner.btnEdgeDock, 26)):
        compact.setProperty("baseW", width)
    for widget in (owner.btnZoomOut, owner.lblZoomPct, owner.btnZoomIn, owner.btnToggleExpand, owner.btnCompactS, owner.btnEdgeDock):
        top.addWidget(widget)
    box.addLayout(top)
    owner.sessionTabBar = QtWidgets.QWidget(panel); owner.sessionTabBar.setObjectName("sessionTabBar")
    owner.sessionTabLayout = QtWidgets.QHBoxLayout(owner.sessionTabBar)
    owner.sessionTabLayout.setContentsMargins(0, 0, 0, 0); owner.sessionTabLayout.setSpacing(6)
    owner.btnFollow = _button(owner.sessionTabBar, "跟随中", "btnFollow", px=11)
    owner.sessionCombo = QtWidgets.QComboBox(owner.sessionTabBar); owner.sessionCombo.setObjectName("sessionCombo")
    owner.sessionCombo.setProperty("baseH", 30); owner.sessionCombo.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Fixed)
    owner.btnQuickAll = _button(owner.sessionTabBar, "∑ 全局", "btnQuickAll", px=11)
    owner.sessionTabLayout.addWidget(owner.btnFollow); owner.sessionTabLayout.addWidget(owner.sessionCombo, 1); owner.sessionTabLayout.addWidget(owner.btnQuickAll)
    box.addWidget(owner.sessionTabBar)
    progress = QtWidgets.QHBoxLayout(); progress.setSpacing(10)
    owner.mainProgressBar = DualTrackBar(panel, 16)
    owner.lblPctMain = _label(panel, "0%", px=26, bold=True, family="Segoe UI", obj="lblPctMain")
    progress.addWidget(owner.mainProgressBar, 1); progress.addWidget(owner.lblPctMain)
    box.addLayout(progress)
    owner.lblDims = _label(panel, "PRD 0% · FN 0% · CD 0%", color=TEXT_MUTED, px=12, obj="lblDims")
    owner.lblDims.hide()
    box.addWidget(owner.lblDims)
    owner.shieldsRow = QtWidgets.QWidget(panel); owner.shieldsRow.setObjectName("shieldsRow")
    shield_layout = QtWidgets.QHBoxLayout(owner.shieldsRow); shield_layout.setContentsMargins(0, 0, 0, 0); shield_layout.setSpacing(4)
    owner.shieldUsage = ShieldBadge(owner.shieldsRow, "产品使用逻辑")
    owner.shieldRef = ShieldBadge(owner.shieldsRow, "提示词/工作流")
    owner.shieldGate = ShieldBadge(owner.shieldsRow, "路径 8 关")
    for badge in (owner.shieldUsage, owner.shieldRef, owner.shieldGate):
        shield_layout.addWidget(badge, 1)
    box.addWidget(owner.shieldsRow)
    owner.boxFocusSummary = QtWidgets.QFrame(panel); owner.boxFocusSummary.setObjectName("boxFocusSummary")
    card = QtWidgets.QVBoxLayout(owner.boxFocusSummary); card.setContentsMargins(8, 6, 8, 6); card.setSpacing(2)
    owner.moduleMatrix = create_module_matrix_widget(owner.boxFocusSummary)
    owner.moduleMatrix.on_resize = lambda: owner._resize_for_mode() if hasattr(owner, "_resize_for_mode") else None
    owner.btnOpenHub = owner.moduleMatrix.btnOpenHub
    owner.btnOpenHub.clicked.connect(owner._open_hub)
    owner.lblFocusTitle = _label(owner.boxFocusSummary, "—", px=13, bold=True, wrap=True)
    owner.lblFocusSummary = _label(owner.boxFocusSummary, "当前修改：—", px=13, wrap=True)
    owner.lblFocusNodes = _label(owner.boxFocusSummary, "传导节点：—", color=TEXT_MUTED, px=12, wrap=True)
    owner.lblFocusFiles = _label(owner.boxFocusSummary, "", px=12, wrap=True, family="Cascadia Mono")
    owner.lblNext = _label(owner.boxFocusSummary, "下一步：—", color=TEXT_MUTED, px=12, wrap=True)
    for widget in (owner.lblFocusTitle, owner.lblFocusSummary, owner.lblFocusNodes, owner.lblFocusFiles, owner.lblNext):
        widget.hide()
    card.addWidget(owner.moduleMatrix)
    box.addWidget(owner.boxFocusSummary)
    return panel


def render_surface(owner, data: dict[str, Any] | None, root=None) -> None:
    """Update the M-mode top bar, single-row session bar, dual track, shields and focus card."""
    bundle = data or {}; view = session_view(bundle); p = palette(owner._theme)
    owner.lblProjectTitle.setText(project_name(bundle, root)); owner.lblLockBadge.setText(lock_badge(bundle))
    if hasattr(owner, "lblProjectShort"):
        short = project_name(bundle, root)
        owner.lblProjectShort.setText(short if len(short) <= 10 else short[:10] + "…")
    pending = int(bundle.get("pending_amendment_count", 0) or 0)
    drift = bundle.get("path_compliance_verdict") == "NON_COMPLIANT_DRIFT_BLOCKED"
    owner.lblWarningBadge.setText(("漂移阻断" if drift else f"待拍板 {pending}") if (pending or drift) else "")
    owner.lblWarningBadge.setStyleSheet(f"color:{status_color('FAIL' if drift else 'WARN', owner._theme)};")
    sessions = [item for item in (bundle.get("sessions_list") or []) if isinstance(item, dict)]
    views_map = bundle.get("session_views") if isinstance(bundle.get("session_views"), dict) else {}
    selected = str(view.get("session_id") or bundle.get("selected_session_id") or ALL_SESSIONS_ID)
    by_id = {str(item.get("session_id") or ALL_SESSIONS_ID): item for item in sessions}
    if selected not in by_id and isinstance(views_map.get(selected), dict):
        by_id[selected] = views_map[selected]
    normal = [item for item in sessions if str(item.get("session_id") or ALL_SESSIONS_ID) not in (ALL_SESSIONS_ID, LOCAL_SESSION_ID)][:8]
    if selected not in {str(item.get("session_id") or "") for item in normal} and selected in by_id and selected not in (ALL_SESSIONS_ID, LOCAL_SESSION_ID):
        if len(normal) >= 8:
            normal[-1] = by_id[selected]
        else:
            normal.append(by_id[selected])
    normal.sort(key=lambda item: 0 if str(item.get("session_id") or "") == selected else 1)
    entries = [by_id.get(ALL_SESSIONS_ID) or {"session_id": ALL_SESSIONS_ID, "short_id": "ALL"}] + normal
    if LOCAL_SESSION_ID in by_id:
        entries.append(by_id[LOCAL_SESSION_ID])
    combo = owner.sessionCombo
    combo.blockSignals(True); combo.clear()
    for item in entries:
        combo.addItem(_session_label(item), str(item.get("session_id") or ALL_SESSIONS_ID))
    target = next((i for i in range(combo.count()) if combo.itemData(i) == selected), 0)
    combo.setCurrentIndex(target)
    combo.blockSignals(False)
    manual = bool(getattr(owner, "_manual_session", False))
    owner.btnFollow.setText("↩ 恢复跟随" if manual else "● 跟随中")
    owner.btnFollow.setStyleSheet(
        f"QPushButton {{ color:{p['AMBER']}; background:transparent; border:1px dashed {p['AMBER']}; border-radius:6px; padding:3px 8px; }}"
        if manual else
        f"QPushButton {{ color:{p['GREEN']}; background:transparent; border:1px solid transparent; padding:3px 8px; }}"
    )
    owner.btnQuickAll.setText("回当前" if selected == ALL_SESSIONS_ID else "∑ 全局")
    tracks = extract_tracks(bundle); overall = tracks[0]
    owner.mainProgressBar.set_values(overall[1], overall[2])
    owner.lblPctMain.setText(f"{overall[2]:.0f}%")
    owner.lblDims.setText(f"验真 {overall[1]:.0f}% · PRD {tracks[1][2]:.0f}% · FN {tracks[2][2]:.0f}% · CD {tracks[3][2]:.0f}%")
    owner.mainProgressBar.setToolTip(owner.lblDims.text())
    owner.lblZoomPct.setText(f"{owner._zoom_pct}%")
    shields = view.get("shields") if isinstance(view.get("shields"), dict) else {}
    owner.shieldUsage.set_shield(shields.get("usage_shield")); owner.shieldRef.set_shield(shields.get("ref_shield")); owner.shieldGate.set_shield(shields.get("gate_shield"))
    focus = view.get("focus") if isinstance(view.get("focus"), dict) else {}
    inherited = "（继承全局）" if view.get("focus_inherited") else ""
    owner.lblFocusSummary.setText("当前修改：" + str(focus.get("active_summary") or bundle.get("active_summary") or "暂无进行中的修改"))
    nodes = view.get("impacted_nodes") if isinstance(view.get("impacted_nodes"), dict) else {}
    bits = [f"{key.split('_')[0].upper()}:{','.join(map(str, (nodes.get(key) or [])[:3]))}" for key in ("product_ids", "function_ids", "code_ids", "workflow_ids", "prompt_ids") if nodes.get(key)]
    owner.lblFocusNodes.setText("传导节点：" + (" · ".join(bits) if bits else "—"))
    files = [item for item in (view.get("changed_files") or []) if isinstance(item, dict)]
    count_hint = f" · {len(files)} 文件" if files else ""
    owner.lblFocusTitle.setText(f"{view.get('short_id') or 'ALL'} · {view.get('title') or ''}{count_hint} {inherited}".rstrip())
    rows = []
    for item in files[:1]:
        mapped = item.get("mapped_code_ids") or []
        tail = " → " + "/".join(map(str, mapped[:2])) if mapped else ""
        rows.append(f"▪ {item.get('path', '?')} <span style='color:{p['GREEN']}'>+{int(item.get('additions', 0) or 0)}</span> <span style='color:{p['RED']}'>-{int(item.get('deletions', 0) or 0)}</span>{tail}")
    owner.lblFocusFiles.setText("<br>".join(rows) if rows else f"<span style='color:{p['TEXT_MUTED']}'>本 Session 无实改文件</span>")
    next_dir = focus.get("next_direction") if isinstance(focus.get("next_direction"), dict) else {}
    nxt = next_dir.get("immediate_next") or focus.get("immediate_next") or bundle.get("immediate_next") or "—"
    nxt = nxt[0] if isinstance(nxt, (list, tuple)) and nxt else nxt
    owner.lblNext.setText(f"下一步：{nxt}")
    matrix = view.get("module_matrix") if isinstance(view.get("module_matrix"), dict) else {}
    owner.moduleMatrix.apply_matrix(matrix, view)
    note = focus.get("active_node_ids") or []
    owner.lblDims.setToolTip("焦点: " + (", ".join(map(str, note)) if note else "未认领"))
    border = p["RED"] if drift else p["AMBER"] if pending else p["LINE"]
    owner.boxFocusSummary.setStyleSheet(f"QFrame#boxFocusSummary {{ border:1px solid {border}; border-radius:8px; background:{p['PANEL_BG']}; }}")
    owner.btnToggleExpand.setText("收起" if owner._mode == "l" else "展开")
