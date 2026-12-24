"""Low-level QPainter engines for the module matrix (tiles / impact chain / topology canvas).

PySide6 stays lazy (BND-001). Kept separate from ``corner_hud_qt_modmap`` so both files honour the
corner-HUD line caps; the public widgets live in ``corner_hud_qt_modmap``.
"""

from __future__ import annotations

from typing import Any

from .corner_hud_qt_popover import palette, theme_name

_CACHE: dict[str, Any] = {}
_ORDER = {"untouched": 0, "earlier": 1, "last_turn": 2, "running": 3}


def _qt():
    from PySide6 import QtCore, QtGui, QtWidgets
    return QtCore, QtGui, QtWidgets


def _color(raw: str, alpha: float | None = None):
    color = _qt()[1].QColor(raw)
    if alpha is not None:
        color.setAlphaF(max(0.0, min(1.0, alpha)))
    return color


def _scope_state(module: dict[str, Any], scope: str) -> str:
    state = str(module.get("state") or "untouched")
    return "last_turn" if scope == "session" and state == "earlier" else state


def _file_lines(files: list[dict[str, Any]], limit: int = 3) -> str:
    return "\n".join(f"▪ {item.get('path')} +{item.get('additions', 0)} -{item.get('deletions', 0)}" for item in files[:limit])


def tiles_class():
    if "tiles" in _CACHE:
        return _CACHE["tiles"]
    QtCore, QtGui, QtWidgets = _qt()

    class ModuleTilesCanvas(QtWidgets.QWidget):
        def __init__(self, parent=None):
            super().__init__(parent)
            self._matrix: dict[str, Any] = {}; self._scope, self._theme, self._scale = "last", "dark", 1.0
            self._rects: list[tuple[str, Any, dict[str, Any]]] = []; self._overflow = 0
            self._on_select = None; self._selected = ""
            self.setMouseTracking(True); self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground)
            self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Fixed)

        def set_matrix(self, matrix, scope):
            self._matrix = matrix if isinstance(matrix, dict) else {}; self._scope = scope
            self.updateGeometry(); self.update()

        def set_scope(self, scope):
            self._scope = scope; self.update()

        def set_theme(self, theme):
            self._theme = theme_name(theme); self.update()

        def set_scale(self, scale):
            self._scale = float(scale or 1.0); self.updateGeometry(); self.update()

        def _items(self):
            modules = [item for item in (self._matrix.get("modules") or []) if isinstance(item, dict)]
            modules.sort(key=lambda item: _ORDER.get(str(item.get("state") or "untouched"), 0), reverse=True)
            return (modules[:11], len(modules) - 11) if len(modules) > 12 else (modules, 0)

        def _rows(self):
            items, overflow = self._items()
            total = len(items) + (1 if overflow else 0)
            return max(1, min(3, (total + 3) // 4))

        def sizeHint(self):
            rows = self._rows()
            return QtCore.QSize(120, int((rows * 42 + max(0, rows - 1) * 6 + 2) * self._scale))

        def minimumSizeHint(self):
            return self.sizeHint()

        def _style(self, state):
            p = palette(self._theme)
            if state == "last_turn":
                return _color(p["ACCENT"], 0.16), _color(p["ACCENT"]), 1.6, False
            if state == "running":
                return _color(p["AMBER"], 0.16), _color(p["AMBER"]), 1.6, False
            if state == "earlier":
                return _color(p["ACCENT"], 0.06), _color(p["ACCENT"], 0.45), 1.4, True
            return _color(p["SUBTLE_BG"], 0.55), _color(p["LINE"], 0.85), 1.0, False

        def paintEvent(self, event):
            painter = QtGui.QPainter(self); painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
            p, scale = palette(self._theme), self._scale; items, overflow = self._items(); self._rects = []
            gap, cell_h = 6.0 * scale, 42.0 * scale; cell_w = max(10.0, (self.width() - gap * 3) / 4.0)
            name_font = QtGui.QFont("Microsoft YaHei UI"); name_font.setPixelSize(max(9, int(11 * scale)))
            id_font = QtGui.QFont("Cascadia Mono"); id_font.setPixelSize(max(8, int(9 * scale)))
            badge_font = QtGui.QFont("Cascadia Mono"); badge_font.setPixelSize(max(8, int(8 * scale)))
            for index, module in enumerate(items):
                row, col = divmod(index, 4); rect = QtCore.QRectF(col * (cell_w + gap), row * (cell_h + gap), cell_w, cell_h)
                state = _scope_state(module, self._scope); fill, border, width, dashed = self._style(state)
                if str(module.get("id")) == self._selected:
                    border, width = _color(p["TEXT_MAIN"]), 2.2
                pen = QtGui.QPen(border, width); pen.setStyle(QtCore.Qt.PenStyle.DashLine if dashed else QtCore.Qt.PenStyle.SolidLine)
                painter.setPen(pen); painter.setBrush(fill); painter.drawRoundedRect(rect, 7 * scale, 7 * scale)
                count = int(module.get("session_file_count" if self._scope == "session" else "last_file_count", 0) or 0)
                badge_color = p["ACCENT"] if state == "last_turn" else p["AMBER"] if state == "running" else p["TEXT_MUTED"]
                painter.setFont(id_font); painter.setPen(_color(badge_color))
                node_id = painter.fontMetrics().elidedText(str(module.get("id") or ""), QtCore.Qt.TextElideMode.ElideRight, int(cell_w * 0.62))
                painter.drawText(QtCore.QRectF(rect.left() + 6 * scale, rect.top() + 3 * scale, cell_w - 12 * scale, 10 * scale),
                                 QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter, node_id)
                if count > 0:
                    painter.setFont(badge_font)
                    painter.drawText(QtCore.QRectF(rect.left() + 6 * scale, rect.top() + 3 * scale, cell_w - 12 * scale, 10 * scale),
                                     QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter, f"{count}f")
                painter.setFont(name_font)
                text = painter.fontMetrics().elidedText(str(module.get("short_name") or module.get("id") or ""), QtCore.Qt.TextElideMode.ElideRight, int(cell_w - 10 * scale))
                painter.setPen(_color(p["TEXT_MAIN"] if state != "untouched" else p["TEXT_MUTED"]))
                painter.drawText(QtCore.QRectF(rect.left() + 6 * scale, rect.top() + 14 * scale, cell_w - 10 * scale, cell_h - 23 * scale),
                                 QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter, text)
                adds = int(module.get("session_additions" if self._scope == "session" else "last_additions", 0) or 0)
                dels = int(module.get("session_deletions" if self._scope == "session" else "last_deletions", 0) or 0)
                if adds + dels > 0:
                    bar = QtCore.QRectF(rect.left() + 5 * scale, rect.bottom() - 5 * scale, rect.width() - 10 * scale, 2.4 * scale); total = max(1, adds + dels)
                    painter.setPen(QtCore.Qt.PenStyle.NoPen); painter.setBrush(_color(p["GREEN"], 0.9))
                    painter.drawRect(QtCore.QRectF(bar.left(), bar.top(), bar.width() * adds / total, bar.height()))
                    painter.setBrush(_color(p["RED"], 0.9))
                    painter.drawRect(QtCore.QRectF(bar.left() + bar.width() * adds / total, bar.top(), bar.width() * dels / total, bar.height()))
                self._rects.append((str(module.get("id") or ""), rect, module))
            if overflow:
                row, col = divmod(len(items), 4); rect = QtCore.QRectF(col * (cell_w + gap), row * (cell_h + gap), cell_w, cell_h)
                painter.setPen(QtGui.QPen(_color(p["LINE"], 0.8), 1.0)); painter.setBrush(_color(p["SUBTLE_BG"], 0.35)); painter.drawRoundedRect(rect, 7 * scale, 7 * scale)
                painter.setPen(_color(p["TEXT_MUTED"])); painter.drawText(rect, QtCore.Qt.AlignmentFlag.AlignCenter, f"+{overflow}")

        def _hit(self, pos):
            for node_id, rect, module in self._rects:
                if rect.contains(float(pos.x()), float(pos.y())):
                    return node_id, module
            return "", None

        def mouseMoveEvent(self, event):
            _node_id, module = self._hit(event.position())
            if module:
                files = module.get("session_files" if self._scope == "session" else "last_files") or []
                rows = "\n".join(f"{item.get('path')} +{item.get('additions', 0)} -{item.get('deletions', 0)}" for item in files[:6])
                QtWidgets.QToolTip.showText(event.globalPosition().toPoint(), f"{module.get('id')} · {module.get('title')}\n{rows or '本轮未改动该模块'}", self)
            super().mouseMoveEvent(event)

        def mousePressEvent(self, event):
            if event.button() == QtCore.Qt.MouseButton.LeftButton:
                node_id, module = self._hit(event.position())
                if module and str(module.get("state") or "") != "untouched" and callable(self._on_select):
                    self._on_select(node_id)
            super().mousePressEvent(event)

    _CACHE["tiles"] = ModuleTilesCanvas
    return ModuleTilesCanvas


def chain_class():
    if "chain" in _CACHE:
        return _CACHE["chain"]
    QtCore, QtGui, QtWidgets = _qt()

    class ImpactChainBar(QtWidgets.QWidget):
        def __init__(self, parent=None):
            super().__init__(parent)
            self._matrix: dict[str, Any] = {}; self._theme, self._scale = "dark", 1.0
            self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground)

        def set_matrix(self, matrix):
            self._matrix = matrix if isinstance(matrix, dict) else {}; self.update()

        def set_theme(self, theme):
            self._theme = theme_name(theme); self.update()

        def set_scale(self, scale):
            self._scale = float(scale or 1.0); self.updateGeometry(); self.update()

        def sizeHint(self):
            return QtCore.QSize(120, int(28 * self._scale))

        def minimumSizeHint(self):
            return self.sizeHint()

        def _chain(self):
            modules = [item for item in (self._matrix.get("modules") or []) if isinstance(item, dict) and item.get("state") in ("running", "last_turn", "earlier")]
            if not modules:
                return []
            modules.sort(key=lambda item: _ORDER.get(str(item.get("state")), 0), reverse=True); cd = modules[0]
            fn = next((item for item in self._matrix.get("fn_nodes") or [] if item.get("id") in (cd.get("function_ids") or [])), None)
            prd = next((item for item in self._matrix.get("prd_nodes") or [] if fn and item.get("id") in (fn.get("product_ids") or [])), None)
            return [cd] + ([fn] if fn else []) + ([prd] if prd else [])

        def paintEvent(self, event):
            painter = QtGui.QPainter(self); painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
            p, scale = palette(self._theme), self._scale
            font = QtGui.QFont("Microsoft YaHei UI"); font.setPixelSize(max(9, int(11 * scale))); painter.setFont(font)
            metrics = painter.fontMetrics(); x, mid = 2.0, self.height() / 2.0
            for index, node in enumerate(self._chain()):
                label = f"{node.get('id')} {node.get('short_name') or ''}".strip()
                if str(node.get("id", "")).startswith("PRD-") and node.get("locked"):
                    label = "🔒 " + label
                width = metrics.horizontalAdvance(label) + 14 * scale
                arrow_w = 16 * scale if index else 0.0
                if x + arrow_w + width > self.width() - 2:
                    break
                if index:
                    painter.setPen(_color(p["TEXT_MUTED"]))
                    painter.drawText(QtCore.QRectF(x, 0, arrow_w, self.height()), QtCore.Qt.AlignmentFlag.AlignCenter, "➜")
                    x += arrow_w
                rect = QtCore.QRectF(x, mid - 10 * scale, width, 20 * scale)
                accent = p["AMBER"] if node.get("state") == "running" else p["ACCENT"] if node.get("state") == "last_turn" else p["LINE"]
                painter.setPen(QtGui.QPen(_color(accent, 0.9), 1.2)); painter.setBrush(_color(accent, 0.13)); painter.drawRoundedRect(rect, 9 * scale, 9 * scale)
                painter.setPen(_color(p["TEXT_MAIN"] if node.get("state") != "earlier" else p["TEXT_MUTED"]))
                painter.drawText(rect, QtCore.Qt.AlignmentFlag.AlignCenter, label); x += width + 4 * scale

    _CACHE["chain"] = ImpactChainBar
    return ImpactChainBar


def topology_canvas_class():
    if "topology_canvas" in _CACHE:
        return _CACHE["topology_canvas"]
    QtCore, QtGui, QtWidgets = _qt()

    class TopologyCanvas(QtWidgets.QWidget):
        def __init__(self, parent=None):
            super().__init__(parent)
            self._matrix: dict[str, Any] = {}; self._theme, self._scale, self._selected = "dark", 1.0, ""
            self.node_rects: dict[str, Any] = {}; self.edges: list[dict[str, str]] = []; self._on_select = None
            self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground)

        def set_matrix(self, matrix):
            self._matrix = matrix if isinstance(matrix, dict) else {}; self.updateGeometry(); self.update()

        def set_theme(self, theme):
            self._theme = theme_name(theme); self.update()

        def set_scale(self, scale):
            self._scale = float(scale or 1.0); self.updateGeometry(); self.update()

        def _cds(self):
            modules = [item for item in (self._matrix.get("modules") or []) if isinstance(item, dict)]
            modules.sort(key=lambda item: _ORDER.get(str(item.get("state") or "untouched"), 0), reverse=True)
            return (modules[:8], max(0, len(modules) - 8))

        def _rows(self):
            return max(4, min(8, len(self._cds()[0])))

        def sizeHint(self):
            return QtCore.QSize(140, int(self._rows() * 34 * self._scale + 26 * self._scale))

        def minimumSizeHint(self):
            return self.sizeHint()

        def _pen(self, state):
            p = palette(self._theme)
            if state == "last_turn":
                return _color(p["ACCENT"]), 2.2, QtCore.Qt.PenStyle.SolidLine
            if state == "running":
                return _color(p["AMBER"]), 2.2, QtCore.Qt.PenStyle.SolidLine
            if state == "earlier":
                return _color(p["ACCENT"], 0.5), 1.4, QtCore.Qt.PenStyle.DashLine
            return _color(p["LINE"], 0.55), 1.0, QtCore.Qt.PenStyle.SolidLine

        def paintEvent(self, event):
            painter = QtGui.QPainter(self); painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
            p, scale = palette(self._theme), self._scale
            font = QtGui.QFont("Microsoft YaHei UI"); font.setPixelSize(max(8, int(10 * scale))); painter.setFont(font)
            metrics = painter.fontMetrics(); cds, overflow = self._cds(); self.node_rects, self.edges = {}, []
            if not cds:
                painter.setPen(_color(p["TEXT_MUTED"])); painter.drawText(self.rect(), QtCore.Qt.AlignmentFlag.AlignCenter, "本 Session 暂无模块改动"); return
            fn_ids = sorted({fid for cd in cds for fid in cd.get("function_ids") or []})
            fns = [item for item in self._matrix.get("fn_nodes") or [] if item.get("id") in fn_ids]
            prd_ids = sorted({pid for fn in fns for pid in fn.get("product_ids") or []})
            prds = [item for item in self._matrix.get("prd_nodes") or [] if item.get("id") in prd_ids]
            cols, col_w, row_h = (0.02, 0.355, 0.69), 0.29 * self.width(), 30.0 * scale
            title_font = QtGui.QFont("Microsoft YaHei UI"); title_font.setPixelSize(max(8, int(9 * scale))); title_font.setBold(True)
            painter.setFont(title_font); painter.setPen(_color(p["TEXT_MUTED"]))
            for col, title in enumerate(("代码模块 CD", "功能契约 FN", "产品逻辑 PRD")):
                painter.drawText(QtCore.QRectF(cols[col] * self.width(), 0, col_w, 14 * scale),
                                 QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter, title)
            painter.setFont(font)
            top, usable = 16.0 * scale, max(1.0, self.height() - 24 * scale)

            def place(items, col):
                step = usable / max(1, len(items)); placed = []
                for index, item in enumerate(items):
                    rect = QtCore.QRectF(cols[col] * self.width(), top + index * step + (step - row_h) / 2.0, col_w, max(8 * scale, min(row_h, step - 1.0)))
                    self.node_rects[str(item.get("id"))] = rect; placed.append((item, rect))
                return placed
            left, middle, right = place(cds, 0), place(fns, 1), place(prds, 2)
            by_id = {str(item.get("id")): rect for item, rect in left + middle + right}
            edge_state = {f"{edge.get('from')}>{edge.get('to')}": str(edge.get("state") or "untouched") for edge in self._matrix.get("edges") or []}
            for items, link_key in ((left, "function_ids"), (middle, "product_ids")):
                for item, rect in items:
                    for target in [str(x) for x in item.get(link_key) or []]:
                        if target not in by_id:
                            continue
                        state = edge_state.get(f"{item.get('id')}>{target}", item.get("state") or "untouched")
                        self.edges.append({"from": str(item.get("id")), "to": target, "state": state})
                        color, width, style = self._pen(state); pen = QtGui.QPen(color, width); pen.setStyle(style); painter.setPen(pen)
                        end = by_id[target]; c1 = rect.right() + (end.left() - rect.right()) * 0.45; c2 = end.left() - (end.left() - rect.right()) * 0.45
                        path = QtGui.QPainterPath(QtCore.QPointF(rect.right(), rect.center().y()))
                        path.cubicTo(QtCore.QPointF(c1, rect.center().y()), QtCore.QPointF(c2, end.center().y()), QtCore.QPointF(end.left(), end.center().y()))
                        painter.drawPath(path)
            for layer_items, is_prd in ((left, False), (middle, False), (right, True)):
                for item, rect in layer_items:
                    state = str(item.get("state") or "untouched"); color, width, style = self._pen(state)
                    if str(item.get("id")) == self._selected:
                        color, width, style = _color(p["TEXT_MAIN"]), 2.4, QtCore.Qt.PenStyle.SolidLine
                    pen = QtGui.QPen(color, width); pen.setStyle(style if state != "untouched" else QtCore.Qt.PenStyle.SolidLine)
                    painter.setPen(pen); painter.setBrush(_color(p["SUBTLE_BG"], 0.75 if state == "untouched" else 0.30)); painter.drawRoundedRect(rect, 6 * scale, 6 * scale)
                    label = f"{item.get('id')} {item.get('short_name') or ''}".strip()
                    if is_prd and item.get("locked"):
                        label = "🔒 " + label
                    painter.setPen(_color(p["TEXT_MAIN"] if state != "untouched" else p["TEXT_MUTED"]))
                    painter.drawText(rect.adjusted(5 * scale, 0, -4 * scale, 0), QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter,
                                     metrics.elidedText(label, QtCore.Qt.TextElideMode.ElideRight, int(rect.width() - 9 * scale)))
            if overflow:
                painter.setPen(_color(p["TEXT_MUTED"]))
                painter.drawText(QtCore.QRectF(2, self.height() - 9 * scale, self.width() * 0.3, 8 * scale), QtCore.Qt.AlignmentFlag.AlignLeft, f"+{overflow} 其余未改模块")

        def mousePressEvent(self, event):
            if event.button() == QtCore.Qt.MouseButton.LeftButton:
                for node_id, rect in self.node_rects.items():
                    if node_id.startswith("CD-") and rect.contains(float(event.position().x()), float(event.position().y())):
                        if callable(self._on_select):
                            self._on_select(node_id)
                        break
            super().mousePressEvent(event)

    _CACHE["topology_canvas"] = TopologyCanvas
    return TopologyCanvas
