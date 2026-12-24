#!/usr/bin/env python3
"""Isolated PySide6 / PyQt6 real-window & OpenGL framebuffer screenshot helper for Antigravity."""

from __future__ import annotations

import argparse
import contextlib
import importlib
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from typing import Iterator, Sequence


DEFAULT_ISOLATED_ENVS = (
    "OVITO_STUDIO_WORKSPACE_DIR",
    "OVITO_STUDIO_HISTORY_DIR",
    "OVITO_STUDIO_AGENT_DATA",
)


@contextlib.contextmanager
def isolated_env(env_names: Sequence[str] = DEFAULT_ISOLATED_ENVS) -> Iterator[Path]:
    """Point app state environment variables at a temporary directory so user data stays untouched."""
    old_vals = {k: os.environ.get(k) for k in env_names}
    with tempfile.TemporaryDirectory(prefix="agy_qt_evidence_") as tmp_root_str:
        tmp_root = Path(tmp_root_str)
        for k in env_names:
            sub = tmp_root / k.lower()
            sub.mkdir(parents=True, exist_ok=True)
            os.environ[k] = str(sub)
        try:
            yield tmp_root
        finally:
            for k, v in old_vals.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


def _load_qt():
    """Import Qt classes from PySide6 or PyQt6 seamlessly."""
    try:
        from PySide6 import QtCore, QtGui, QtWidgets
        try:
            from PySide6.QtOpenGLWidgets import QOpenGLWidget
        except ImportError:
            QOpenGLWidget = None
        return "PySide6", QtCore, QtGui, QtWidgets, QOpenGLWidget
    except ImportError:
        from PyQt6 import QtCore, QtGui, QtWidgets
        try:
            from PyQt6.QtOpenGLWidgets import QOpenGLWidget
        except ImportError:
            QOpenGLWidget = None
        return "PyQt6", QtCore, QtGui, QtWidgets, QOpenGLWidget


def settle_events(app, wait_ms: int = 600, step_ms: int = 30) -> None:
    """Pump Qt event loop in short slices so deferred QTimers, QSS polish, and GL viewports settle."""
    deadline = time.monotonic() + (wait_ms / 1000.0)
    while time.monotonic() < deadline:
        app.processEvents()
        time.sleep(step_ms / 1000.0)
    app.processEvents()


def grab_window_with_gl(window, out_path: str | Path | None = None):
    """Grab full QWidget window and composite any visible QOpenGLWidget framebuffers onto it."""
    _, QtCore, QtGui, _, QOpenGLWidget = _load_qt()
    pixmap = window.grab()
    base_img = pixmap.toImage().convertToFormat(QtGui.QImage.Format.Format_ARGB32)
    dpr = base_img.devicePixelRatio() or window.devicePixelRatioF() or 1.0

    if QOpenGLWidget is not None:
        gl_children = window.findChildren(QOpenGLWidget)
        if gl_children:
            painter = QtGui.QPainter(base_img)
            # Temporarily reset devicePixelRatio to paint in raw physical pixel coordinates
            base_img.setDevicePixelRatio(1.0)
            for glw in gl_children:
                if not glw.isVisible() or glw.width() <= 0 or glw.height() <= 0:
                    continue
                try:
                    fb = glw.grabFramebuffer()
                except Exception:
                    continue
                if fb.isNull():
                    continue
                top_left = glw.mapTo(window, QtCore.QPoint(0, 0))
                px = int(round(top_left.x() * dpr))
                py = int(round(top_left.y() * dpr))
                pw = int(round(glw.width() * dpr))
                ph = int(round(glw.height() * dpr))
                fb.setDevicePixelRatio(1.0)
                target_rect = QtCore.QRect(px, py, pw, ph)
                painter.drawImage(target_rect, fb)
            painter.end()
            base_img.setDevicePixelRatio(dpr)

    if out_path is not None:
        out_p = Path(out_path)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        base_img.save(str(out_p), "PNG")
    return base_img


def resolve_target_widget(window, name: str):
    """Locate a child widget by Qt objectName first, then Python attribute name on window."""
    _, _, _, QtWidgets, _ = _load_qt()
    w = window.findChild(QtWidgets.QWidget, name)
    if w is not None:
        return w
    attr = getattr(window, name, None)
    if isinstance(attr, QtWidgets.QWidget):
        return attr
    return None


def grab_widget_crop(window, full_qimage, target_name: str, out_path: str | Path | None = None) -> dict | None:
    """Crop a target child widget from the composited full-window QImage in physical pixel coords."""
    _, QtCore, _, _, _ = _load_qt()
    w = resolve_target_widget(window, target_name)
    if w is None or not w.isVisible() or w.width() <= 0 or w.height() <= 0:
        return None

    dpr = full_qimage.devicePixelRatio() or window.devicePixelRatioF() or 1.0
    top_left = w.mapTo(window, QtCore.QPoint(0, 0))
    px = max(0, int(round(top_left.x() * dpr)))
    py = max(0, int(round(top_left.y() * dpr)))
    pw = min(full_qimage.width() - px, int(round(w.width() * dpr)))
    ph = min(full_qimage.height() - py, int(round(w.height() * dpr)))
    if pw <= 0 or ph <= 0:
        return None

    cropped = full_qimage.copy(QtCore.QRect(px, py, pw, ph))
    saved_str = ""
    if out_path is not None:
        out_p = Path(out_path)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        cropped.save(str(out_p), "PNG")
        saved_str = str(out_p.resolve())

    return {
        "name": target_name,
        "object_name": w.objectName() or target_name,
        "class_name": type(w).__name__,
        "crop_path": saved_str,
        "bbox_px": {"x": px, "y": py, "w": pw, "h": ph},
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Isolated Qt + OpenGL real-window capture helper")
    parser.add_argument("--cwd", default=".", help="Project working directory added to sys.path")
    parser.add_argument("--app-setup", default="", help="Optional 'pkg.mod:func[:arg1,arg2]' called as func(app, *args)")
    parser.add_argument("--factory", required=True, help="Import spec 'pkg.module:ClassOrFunc'")
    parser.add_argument("--size", default="1440x900", help="Window WxH in logical pixels")
    parser.add_argument("--wait-ms", type=int, default=700, help="Event settle duration in ms")
    parser.add_argument("--targets", default="", help="Comma-separated widget objectNames or window attributes")
    parser.add_argument("--isolate-env", default=",".join(DEFAULT_ISOLATED_ENVS))
    parser.add_argument("--hard-exit", action="store_true", help="Flush manifest/images and os._exit(0) to avoid background worker hangs")
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args(argv)

    cwd = Path(args.cwd).resolve()
    os.chdir(cwd)
    if str(cwd) not in sys.path:
        sys.path.insert(0, str(cwd))

    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    env_list = [e.strip() for e in args.isolate_env.split(",") if e.strip()]
    w_str, h_str = args.size.lower().split("x", 1)
    win_w, win_h = int(w_str), int(h_str)

    mod_name, sym_name = args.factory.split(":", 1)

    with isolated_env(env_list):
        binding, QtCore, _, QtWidgets, _ = _load_qt()
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([sys.argv[0]])
        if args.app_setup:
            parts = args.app_setup.split(":")
            s_mod, s_fn = parts[0], parts[1]
            extra_args = [a for a in parts[2].split(",") if a] if len(parts) > 2 else []
            getattr(importlib.import_module(s_mod), s_fn)(app, *extra_args)
        mod = importlib.import_module(mod_name)
        factory = getattr(mod, sym_name)
        win = factory()
        win.resize(win_w, win_h)
        win.show()
        settle_events(app, wait_ms=args.wait_ms)

        full_path = out_dir / "full_window.png"
        full_img = grab_window_with_gl(win, full_path)

        targets_manifest: dict[str, dict] = {}
        for tname in [t.strip() for t in args.targets.split(",") if t.strip()]:
            info = grab_widget_crop(win, full_img, tname, out_dir / f"target_{tname}.png")
            if info is not None:
                info["label"] = tname
                targets_manifest[tname] = info

        manifest = {
            "qt_binding": binding,
            "full_window": str(full_path),
            "width_px": full_img.width(),
            "height_px": full_img.height(),
            "dpr": float(full_img.devicePixelRatio() or 1.0),
            "targets": targets_manifest,
        }
        manifest_path = out_dir / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

        win.close()
        app.processEvents()
        payload = json.dumps(manifest, ensure_ascii=False)
        print(f"===AGY_QT_MANIFEST_START===\n{payload}\n===AGY_QT_MANIFEST_END===", flush=True)
        if args.hard_exit:
            os._exit(0)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
