"""M-mode module heat-tile matrix and L-mode three-layer topology widgets.

Public widgets only: the low-level QPainter engines live in ``corner_hud_qt_modpaint`` so both
files honour the corner-HUD line caps. PySide6 stays lazy (BND-001).
"""

from __future__ import annotations

from typing import Any

from .corner_hud_qt_modpaint import _file_lines, chain_class, tiles_class, topology_canvas_class
from .corner_hud_qt_popover import palette, theme_name

_CACHE: dict[str, Any] = {}


def _qt():
    from PySide6 import QtCore, QtGui, QtWidgets
    return QtCore, QtGui, QtWidgets


def _mk_label(parent, text: str, px: int = 12, bold: bool = False, mono: bool = False):
    label = _qt()[2].QLabel(text, parent); label.setProperty("basePx", int(px))
    font = label.font(); font.setFamily("Cascadia Mono" if mono else "Microsoft YaHei UI")
    font.setPixelSize(int(px)); font.setBold(bool(bold)); label.setFont(font)
    return label


def _mk_button(parent, text: str, obj: str = ""):
    button = _qt()[2].QPushButton(text, parent)
    button.setProperty("basePx", 12); button.setCursor(_qt()[0].Qt.CursorShape.PointingHandCursor)
    if obj:
        button.setObjectName(obj)
    return button


def _matrix_class():
    if "matrix" in _CACHE:
        return _CACHE["matrix"]
    QtCore, _, QtWidgets = _qt()
    Tiles, Chain = tiles_class(), chain_class()

    class ModuleMatrixWidget(QtWidgets.QWidget):
        def __init__(self, parent=None):
            super().__init__(parent)
            self._matrix: dict[str, Any] = {}; self._theme, self._scale, self._scope, self._selected = "dark", 1.0, "last", ""
            self.on_resize = None
            self.setObjectName("moduleMatrix")
            box = QtWidgets.QVBoxLayout(self); box.setContentsMargins(0, 0, 0, 0); box.setSpacing(3)
            top = QtWidgets.QHBoxLayout(); top.setSpacing(4)
            self.lblTurnBadge = _mk_label(self, "⚪ 本会话暂无改动", px=11, bold=True); self.lblTurnBadge.setObjectName("lblTurnBadge")
            self.btnScopeLast = _mk_button(self, "上一轮", "btnScopeLast"); self.btnScopeSession = _mk_button(self, "本会话", "btnScopeSession")
            top.addWidget(self.lblTurnBadge, 1); top.addWidget(self.btnScopeLast); top.addWidget(self.btnScopeSession)
            self.tiles = Tiles(self); self.tiles._on_select = self._toggle_module
            self.chain = Chain(self)
            self.lblSelectedFiles = _mk_label(self, "", px=10, mono=True)
            self.lblSelectedFiles.setObjectName("lblSelectedFiles"); self.lblSelectedFiles.setWordWrap(True); self.lblSelectedFiles.hide()
            bottom = QtWidgets.QHBoxLayout(); bottom.setSpacing(4)
            self.lblLegend = _mk_label(self, "", px=10); self.lblLegend.setObjectName("lblModuleLegend")
            self.btnOpenHub = _mk_button(self, "全景大屏", "btnOpenHub")
            bottom.addWidget(self.lblLegend, 1); bottom.addWidget(self.btnOpenHub)
            box.addLayout(top); box.addWidget(self.tiles); box.addWidget(self.chain); box.addWidget(self.lblSelectedFiles); box.addLayout(bottom)
            self.btnScopeLast.clicked.connect(lambda: self.set_scope("last"))
            self.btnScopeSession.clicked.connect(lambda: self.set_scope("session"))
            self._refresh_style()

        def set_scope(self, scope):
            self._scope = "session" if scope == "session" else "last"
            self.tiles.set_scope(self._scope); self._refresh_style(); self._refresh_selected()

        def apply_matrix(self, matrix, view=None):
            self._matrix = matrix if isinstance(matrix, dict) else {}
            self.lblTurnBadge.setText(self._badge_text()); self.tiles.set_matrix(self._matrix, self._scope); self.chain.set_matrix(self._matrix)
            if self._selected and not any(str(item.get("id")) == self._selected for item in self._matrix.get("modules") or []):
                self._selected = ""; self.lblSelectedFiles.hide()
            self._refresh_style()

        def _badge_text(self):
            state = str(self._matrix.get("turn_state") or "empty")
            if state == "running":
                return f"⚡ 实时修改中 · {int(self._matrix.get('last_turn_module_count', 0) or 0)} 模块"
            if state == "edited":
                return f"🔥 T#{int(self._matrix.get('display_turn_seq', 0) or 0)} 上一轮 · {int(self._matrix.get('last_turn_module_count', 0) or 0)} 模块"
            if state == "noop_with_prev":
                return f"💬 T#{int(self._matrix.get('turn_seq', 0) or 0)} 纯问答 · 回显 T#{int(self._matrix.get('display_turn_seq', 0) or 0)}"
            return "⚪ 本会话暂无改动"

        def _refresh_style(self):
            p = palette(self._theme); state = str(self._matrix.get("turn_state") or "empty")
            accent = p["AMBER"] if state == "running" else p["ACCENT"] if state == "edited" else p["TEXT_MUTED"]
            self.lblTurnBadge.setStyleSheet(f"QLabel {{ color:{accent}; border:1px solid {accent}; border-radius:9px; padding:2px 8px; background:transparent; }}")
            for button, active in ((self.btnScopeLast, self._scope == "last"), (self.btnScopeSession, self._scope == "session")):
                color = p["ACCENT"] if active else p["LINE"]
                button.setStyleSheet(f"QPushButton {{ border:1px solid {color}; border-radius:6px; padding:1px 7px; color:{p['TEXT_MAIN'] if active else p['TEXT_MUTED']}; background:transparent; }}")
            self.lblLegend.setText(f"<span style='color:{p['ACCENT']}'>●</span> 上一轮刚改 &nbsp; <span style='color:{p['ACCENT']}'>◌</span> 早先 &nbsp; <span style='color:{p['TEXT_MUTED']}'>○</span> 未改")
            self.tiles.set_theme(self._theme); self.chain.set_theme(self._theme)

        def _toggle_module(self, module_id):
            self._selected = "" if self._selected == module_id else str(module_id)
            self.tiles._selected = self._selected; self.tiles.update(); self._refresh_selected()

        def _refresh_selected(self):
            module = next((item for item in self._matrix.get("modules") or [] if str(item.get("id")) == self._selected), None)
            if not module:
                self.lblSelectedFiles.hide()
                if callable(self.on_resize): self.on_resize()
                return
            files = module.get("session_files" if self._scope == "session" else "last_files") or []
            self.lblSelectedFiles.setText(f"{module.get('id')} · {module.get('short_name')}\n{_file_lines(files) or '本轮未改动该模块'}")
            self.lblSelectedFiles.show()
            if callable(self.on_resize): self.on_resize()

        def set_theme(self, theme):
            self._theme = theme_name(theme); self._refresh_style()

        def set_scale(self, scale):
            self._scale = float(scale or 1.0); self.tiles.set_scale(self._scale); self.chain.set_scale(self._scale)

    _CACHE["matrix"] = ModuleMatrixWidget
    return ModuleMatrixWidget


def _topology_class():
    if "topology" in _CACHE:
        return _CACHE["topology"]
    _, _, QtWidgets = _qt()
    Canvas = topology_canvas_class()

    class ModuleTopologyWidget(QtWidgets.QWidget):
        def __init__(self, parent=None):
            super().__init__(parent)
            self._matrix: dict[str, Any] = {}; self._theme, self._scale = "dark", 1.0
            self.setObjectName("moduleTopology")
            box = QtWidgets.QVBoxLayout(self); box.setContentsMargins(0, 0, 0, 0); box.setSpacing(4)
            self.canvas = Canvas(self); self.canvas._on_select = self.select_module
            self.lblSelectedFiles = _mk_label(self, "", px=10, mono=True)
            self.lblSelectedFiles.setObjectName("lblSelectedFiles"); self.lblSelectedFiles.setWordWrap(True); self.lblSelectedFiles.hide()
            box.addWidget(self.canvas, 1); box.addWidget(self.lblSelectedFiles)

        @property
        def node_rects(self):
            return self.canvas.node_rects

        @property
        def edges(self):
            return self.canvas.edges

        def apply_matrix(self, matrix, view=None):
            self._matrix = matrix if isinstance(matrix, dict) else {}; self.canvas.set_matrix(self._matrix)
            if not any(str(item.get("id")) == self.canvas._selected for item in self._matrix.get("modules") or []):
                self.canvas._selected = ""; self.lblSelectedFiles.hide()
            else:
                self._show_files(self.canvas._selected)

        def select_module(self, module_id):
            self.canvas._selected = str(module_id or ""); self.canvas.update(); self._show_files(self.canvas._selected)

        def _show_files(self, module_id):
            module = next((item for item in self._matrix.get("modules") or [] if str(item.get("id")) == module_id), None)
            if not module:
                self.lblSelectedFiles.hide(); return
            files = module.get("last_files") or module.get("session_files") or []
            self.lblSelectedFiles.setText(f"{module.get('id')} · {module.get('short_name')}\n{_file_lines(files, 4) or '上一轮未改动该模块'}")
            self.lblSelectedFiles.show()

        def set_theme(self, theme):
            self._theme = theme_name(theme); self.canvas.set_theme(self._theme)

        def set_scale(self, scale):
            self._scale = float(scale or 1.0); self.canvas.set_scale(self._scale)

    _CACHE["topology"] = ModuleTopologyWidget
    return ModuleTopologyWidget


def create_module_matrix_widget(parent=None):
    return _matrix_class()(parent)


def create_module_topology_widget(parent=None):
    return _topology_class()(parent)
