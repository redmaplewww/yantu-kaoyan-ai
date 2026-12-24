"""Embedded L four-tab drawer with per-tab scroll areas (single outer frame owned by the HUD)."""

from __future__ import annotations

from typing import Any

from .corner_hud_qt_modmap import create_module_topology_widget
from .corner_hud_qt_popover import (
    AMBER, BASE_BG, BORDER_TEAL, GREEN, LINE, PANEL_BG, RED, TEXT_MAIN, TEXT_MUTED, TRACK_SPECS,
    build_hud_qss, extract_gates, extract_tracks, lock_badge, project_name, status_color, theme_name,
)
from .corner_hud_qt_surface import (
    _bar_class, _button, _label, apply_scale, item_text, populate_m_surface, render_surface, session_view,
)

_CACHE: dict[str, Any] = {}


def _qt():
    from PySide6 import QtCore, QtGui, QtWidgets
    return QtCore, QtGui, QtWidgets


def _scrollable(inner):
    """Wrap a tab body in a frameless, fully transparent QScrollArea (theme pane shows through)."""
    QtCore, _, QtWidgets = _qt()
    area = QtWidgets.QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
    area.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    area.setAutoFillBackground(False)
    area.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground)
    viewport = area.viewport()
    if viewport is not None:
        viewport.setAutoFillBackground(False)
        viewport.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground)
    inner.setAutoFillBackground(False)
    inner.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground)
    area.setWidget(inner)
    container = QtWidgets.QWidget()
    container.setAutoFillBackground(False)
    container.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground)
    layout = QtWidgets.QVBoxLayout(container); layout.setContentsMargins(0, 0, 0, 0); layout.addWidget(area)
    return container


def build_drawer_class():
    """Embedded L-mode drawer with four scrollable tabs; exposed as widget.popover for test_m3 compatibility."""
    if "drawer" in _CACHE:
        return _CACHE["drawer"]
    QtCore, QtGui, QtWidgets = _qt()
    DualTrackBar, align_right = _bar_class(), QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter

    class EmbeddedDrawer(QtWidgets.QWidget):
        def __init__(self, parent=None):
            super().__init__(parent)
            self.setObjectName("cornerDrawer")
            self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground)
            self._accent, self._theme, self._scale = BORDER_TEAL, "dark", 1.0
            self.on_collapse = self.on_edge_dock = self.on_open_hub = None
            self._build(); self.setStyleSheet(build_hud_qss(self._theme, 1.0))

        def _build(self):
            outer = QtWidgets.QVBoxLayout(self); outer.setContentsMargins(14, 12, 14, 12); outer.setSpacing(9)
            top = QtWidgets.QHBoxLayout()
            self.lblProject = _label(self, "AnchorLine", px=16, bold=True, obj="lblProjectTitle")
            self.lblLockBadge = _label(self, "LOCKED", color=TEXT_MUTED, px=12, obj="lblLockBadge")
            self.btnCollapsePopover = _button(self, "收起", "btnCollapsePopover")
            self.btnCollapsePopover.clicked.connect(lambda: self.on_collapse and self.on_collapse())
            self.btnCollapsePopover.hide()
            top.addWidget(self.lblProject, 1); top.addWidget(self.lblLockBadge); top.addStretch(1); top.addWidget(self.btnCollapsePopover)
            self.lblProject.hide(); self.lblLockBadge.hide()
            outer.addLayout(top)
            self.tabs = QtWidgets.QTabWidget(self); self.tabs.setObjectName("drawerTabs")
            self.tabs.setProperty("baseH", 330); self.tabs.tabBar().setProperty("basePx", 13)
            tab1 = QtWidgets.QWidget(); v1 = QtWidgets.QVBoxLayout(tab1); v1.setContentsMargins(12, 12, 12, 12); v1.setSpacing(7)
            self.moduleTopology = create_module_topology_widget(tab1)
            v1.addWidget(self.moduleTopology, 1)
            self.track_bars, self.track_values, self._track_labels = [], [], []
            for _key, title in TRACK_SPECS:
                row = QtWidgets.QHBoxLayout(); row.setSpacing(8)
                label = _label(tab1, title, color=TEXT_MUTED, px=13)
                label.setProperty("baseW", 72); label.setFixedWidth(72)
                label.setAlignment(QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter)
                bar = DualTrackBar(tab1, 10)
                value = _label(tab1, "0% (验0%)", px=13)
                value.setProperty("baseW", 96); value.setFixedWidth(96); value.setAlignment(align_right)
                row.addWidget(label); row.addWidget(bar, 1); row.addWidget(value)
                self.track_bars.append(bar); self.track_values.append(value); self._track_labels.append(label); v1.addLayout(row)
            self.lblChangedFiles = _label(tab1, "本 Session 无实改文件", px=13, wrap=True)
            self.lblImpactedNodes = _label(tab1, "传导节点：—", color=TEXT_MUTED, px=12, wrap=True)
            v1.addWidget(self.lblChangedFiles); v1.addWidget(self.lblImpactedNodes)
            # Kept in the object tree and still fed by apply_bundle for old assertions, but the
            # topology canvas is now the only Tab-1 visual (no file-path wall under it).
            self.lblChangedFiles.hide(); self.lblImpactedNodes.hide()
            v1.addStretch(1)
            tab2 = QtWidgets.QWidget(); v2 = QtWidgets.QVBoxLayout(tab2); v2.setContentsMargins(12, 12, 12, 12); v2.setSpacing(8)
            self.lblRefShield = _label(tab2, "零偏离", px=14, bold=True, wrap=True)
            self.lblDriftedItems = _label(tab2, "未发现提示词/工作流参照偏离。", color=TEXT_MUTED, px=13, wrap=True)
            v2.addWidget(self.lblRefShield); v2.addWidget(self.lblDriftedItems); v2.addStretch(1)
            tab3 = QtWidgets.QWidget(); v3 = QtWidgets.QVBoxLayout(tab3); v3.setContentsMargins(12, 12, 12, 12); v3.setSpacing(5)
            self.gate_labels = []
            for index in range(8):
                line = _label(tab3, f"PATH-{index + 1:02d} · —", color=TEXT_MUTED, px=13, wrap=True)
                self.gate_labels.append(line); v3.addWidget(line)
            v3.addStretch(1)
            tab4 = QtWidgets.QWidget(); v4 = QtWidgets.QVBoxLayout(tab4); v4.setContentsMargins(12, 12, 12, 12); v4.setSpacing(8)
            self.lblPending = _label(tab4, "待拍板：—", px=13, wrap=True)
            self.lblMustObey = _label(tab4, "人工铁律：—", color=TEXT_MUTED, px=12, wrap=True)
            v4.addWidget(self.lblPending); v4.addWidget(self.lblMustObey); v4.addStretch(1)
            for tab, title in ((tab1, "模块改动拓扑"), (tab2, "提示词·工作流参照"), (tab3, "8 关门禁逐条"), (tab4, "待拍板与人工铁律")):
                self.tabs.addTab(_scrollable(tab), title)
            outer.addWidget(self.tabs)
            self.lblCurrent = _label(self, "当前修改：—", px=13, wrap=True, obj="lblDrawerCurrent")
            self.lblNext = _label(self, "下一步：—", color=TEXT_MUTED, px=12, wrap=True, obj="lblDrawerNext")
            outer.addWidget(self.lblCurrent); outer.addWidget(self.lblNext)
            self.lblCurrent.hide()
            bottom = QtWidgets.QHBoxLayout(); bottom.addStretch(1)
            self.btnEdgeDock = _button(self, "贴边", "btnEdgeDock")
            self.btnEdgeDock.clicked.connect(lambda: self.on_edge_dock and self.on_edge_dock())
            self.btnEdgeDock.hide()
            self.btnOpenHub = _button(self, "全景大屏", "btnOpenHub"); self.btnOpenHub.clicked.connect(lambda: self.on_open_hub and self.on_open_hub())
            bottom.addWidget(self.btnOpenHub); outer.addLayout(bottom)

        def set_theme(self, theme: str) -> None:
            self._theme = theme_name(theme)
            self.setStyleSheet(build_hud_qss(self._theme, self._scale))
            self.moduleTopology.set_theme(self._theme)

        def set_scale(self, scale: float) -> None:
            self._scale = float(scale or 1.0)
            self.setStyleSheet(build_hud_qss(self._theme, self._scale))
            self.moduleTopology.set_scale(self._scale)

        def apply_bundle(self, bundle: dict[str, Any] | None, root=None) -> None:
            data = bundle or {}; view = session_view(data); focus = view.get("focus") if isinstance(view.get("focus"), dict) else {}
            self.lblProject.setText(project_name(data, root)); self.lblLockBadge.setText(lock_badge(data))
            for bar, value, (title, verified, total) in zip(self.track_bars, self.track_values, extract_tracks(data)):
                bar.set_values(verified, total); value.setText(f"{total:.0f}% (验{verified:.0f}%)"); value.setToolTip(title)
            inherited = "（继承全局焦点）" if view.get("focus_inherited") else ""
            current = focus.get("active_summary") or data.get("active_summary") or "暂无进行中的修改"
            next_dir = focus.get("next_direction") if isinstance(focus.get("next_direction"), dict) else {}
            nxt = next_dir.get("immediate_next") or focus.get("immediate_next") or data.get("immediate_next") or "—"
            nxt = nxt[0] if isinstance(nxt, (list, tuple)) and nxt else nxt
            self.lblCurrent.setText(f"当前修改{inherited}：{current}"); self.lblNext.setText(f"下一步：{nxt}")
            self.moduleTopology.apply_matrix(view.get("module_matrix") or {}, view)
            rows = []; changed = [item for item in (view.get("changed_files") or []) if isinstance(item, dict)]
            for item in changed:
                mapped = item.get("mapped_code_ids") or []
                tail = f" → {'/'.join(map(str, mapped))}" if mapped else ""
                rows.append(f"▪ {item.get('path', '?')} +{int(item.get('additions', 0) or 0)} -{int(item.get('deletions', 0) or 0)}{tail}")
            self.lblChangedFiles.setText((f"本 Session {len(changed)} 个实改文件\n" + "\n".join(rows)) if rows else "本 Session 无实改文件")
            nodes = view.get("impacted_nodes") if isinstance(view.get("impacted_nodes"), dict) else {}
            impact_ids: list[str] = []
            for key in ("product_ids", "function_ids", "code_ids", "workflow_ids", "prompt_ids"):
                impact_ids.extend(str(x) for x in nodes.get(key) or [] if str(x))
            if impact_ids:
                shown = " · ".join(impact_ids[:8]) + (" …" if len(impact_ids) > 8 else "")
                self.lblImpactedNodes.setText(f"传导节点（{len(impact_ids)}）：{shown}")
            else:
                self.lblImpactedNodes.setText("传导节点：—")
            shields = view.get("shields") if isinstance(view.get("shields"), dict) else {}; ref = shields.get("ref_shield") if isinstance(shields.get("ref_shield"), dict) else {}
            self.lblRefShield.setText(str(ref.get("label") or "零偏离"))
            self.lblRefShield.setStyleSheet(f"color:{status_color(ref.get('status'), self._theme)};")
            drifted = ref.get("drifted_items") or data.get("drifted_items") or []
            if drifted:
                self.lblDriftedItems.setText("\n".join("◐ " + item_text(item) for item in drifted))
            else:
                state = data.get("state") if isinstance(data.get("state"), dict) else data
                monitored = [str(x.get("id")) for x in (state.get("workflows") or []) if isinstance(x, dict) and x.get("id")]
                monitored += [str(x.get("id")) for x in (state.get("prompts") or []) if isinstance(x, dict) and x.get("id")]
                self.lblDriftedItems.setText(
                    f"✓ {', '.join(monitored[:12])} 均与基线一致" if monitored else "未发现提示词/工作流参照偏离。"
                )
            gates = view.get("gate_results") or extract_gates(data)
            for index, line in enumerate(self.gate_labels):
                gate = gates[index] if index < len(gates) and isinstance(gates[index], dict) else {}; status = str(gate.get("status") or "UNKNOWN")
                gate_id = gate.get("id") or gate.get("path") or f"PATH-{index + 1:02d}"
                text = f"{gate_id} · {gate.get('name') or ''} — {status} {gate.get('detail') or ''}".strip()
                line.setText(text); line.setStyleSheet(f"color:{status_color(status, self._theme)};")
            pending = data.get("pending_amendments") or view.get("pending_amendments") or []
            must = data.get("must_obey") or data.get("must_obey_annotations") or data.get("active_annotations") or []
            self.lblPending.setText("待拍板：\n" + ("\n".join(item_text(item) for item in pending) if pending else "—"))
            self.lblMustObey.setText("人工铁律：\n" + ("\n".join(item_text(item) for item in must) if must else "—"))
            gate_shield = shields.get("gate_shield") if isinstance(shields.get("gate_shield"), dict) else {}
            self._accent = status_color(gate_shield.get("status"), self._theme)
            self.update()

        def show_above(self, anchor_rect=None) -> None:
            self.show(); self.raise_()

    _CACHE["drawer"] = EmbeddedDrawer
    return EmbeddedDrawer
