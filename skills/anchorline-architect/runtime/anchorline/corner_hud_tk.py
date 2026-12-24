"""Tkinter fallback corner HUD: single-line capsule, click micro card, command polling."""

from __future__ import annotations

import json
import tkinter as tk
from pathlib import Path
from typing import Any

from .corner_hud_runtime import hud_command_path, load_hud_prefs, read_hud_record, save_hud_prefs

POLL_MS = 400
PILL_MODE = "pill"
CARD_MODE = "card"
FONT = ("Microsoft YaHei UI", 9)
BG = "#1f2430"
FG = "#e6e9ef"
BORDER = "#3a4356"


def normalize_view_mode(value: Any) -> str:
    """Map modern HUD mode names to the two Tk fallback layouts (never silently ignore)."""
    mode = str(value or "").strip().lower()
    if mode in ("s", "dock", "pill", "compact"):
        return PILL_MODE
    if mode in ("m", "l", "popover", "card", "expanded"):
        return CARD_MODE
    return ""


def _read_command() -> dict[str, Any]:
    try:
        path = hud_command_path()
        if not path.is_file():
            return {}
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


class _TkHud:
    """Borderless single-line capsule; click toggles the compact micro card."""

    def __init__(self, root: tk.Tk, initial_root: str | Path | None) -> None:
        self.root = root
        self.initial_root = str(initial_root or "")
        self.mode = normalize_view_mode(load_hud_prefs().get("view_mode")) or PILL_MODE
        self.last_seq = int(_read_command().get("seq", 0) or 0)
        self.pos = (0, 0)
        self.drag: tuple[int, int] | None = None
        self.moved = False

        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.configure(bg=BG)
        self.panel = tk.Frame(root, bg=BG, bd=0, highlightthickness=1, highlightbackground=BORDER)
        self.panel.pack(fill="both", expand=True)
        self.label = tk.Label(self.panel, font=FONT, bg=BG, fg=FG, padx=10, pady=5, justify="left")
        self.label.pack()
        for widget in (self.panel, self.label):
            widget.bind("<ButtonPress-1>", self._press)
            widget.bind("<B1-Motion>", self._drag)
            widget.bind("<ButtonRelease-1>", self._release)
        root.bind("<Escape>", lambda _event: self.close())

        self._render()
        prefs = load_hud_prefs()
        px, py = prefs.get("x"), prefs.get("y")
        if isinstance(px, int) and isinstance(py, int):
            self.pos = (px, py)
        else:
            self.pos = (
                root.winfo_screenwidth() - root.winfo_reqwidth() - 24,
                root.winfo_screenheight() - root.winfo_reqheight() - 72,
            )
        self._fit()
        root.after(POLL_MS, self._poll)

    # -- rendering ---------------------------------------------------------

    def _fields(self) -> dict[str, Any]:
        from .corner_hud import hud_display_fields  # lazy: avoids import cycle

        return hud_display_fields(read_hud_record())

    def _text(self) -> str:
        fields = self._fields()
        if self.mode == CARD_MODE:
            lines = [f"{fields['lock']}   {fields['pct']}", str(fields["focus"]), f"Gate: {fields['gate']}"]
            if self.initial_root:
                lines.append(Path(self.initial_root).name)
            return "\n".join(lines)
        return f"{fields['lock']}  ·  {fields['pct']}  ·  {fields['focus']}  ·  {fields['gate']}"

    def _render(self) -> None:
        self.label.configure(text=self._text())
        self._fit()

    def _fit(self) -> None:
        self.root.update_idletasks()
        width = self.root.winfo_reqwidth()
        height = self.root.winfo_reqheight()
        self.root.geometry(f"{width}x{height}+{int(self.pos[0])}+{int(self.pos[1])}")

    # -- interaction -------------------------------------------------------

    def _press(self, event: tk.Event) -> None:
        self.drag = (event.x_root - self.root.winfo_x(), event.y_root - self.root.winfo_y())
        self.moved = False

    def _drag(self, event: tk.Event) -> None:
        if self.drag is None:
            return
        self.moved = True
        self.pos = (event.x_root - self.drag[0], event.y_root - self.drag[1])
        self._fit()

    def _release(self, _event: tk.Event) -> None:
        self.drag = None
        if self.moved:
            save_hud_prefs({"x": int(self.pos[0]), "y": int(self.pos[1])})
            return
        self.mode = PILL_MODE if self.mode == CARD_MODE else CARD_MODE
        save_hud_prefs({"view_mode": self.mode})
        self._render()

    # -- polling -----------------------------------------------------------

    def _poll(self) -> None:
        command = _read_command()
        seq = int(command.get("seq", 0) or 0)
        if seq > self.last_seq:
            self.last_seq = seq
            action = str(command.get("action", ""))
            if action == "quit":
                self.close()
                return
            if action == "set_mode":
                mode = normalize_view_mode(command.get("mode", ""))
                if mode:
                    self.mode = mode
                    save_hud_prefs({"view_mode": mode})
        self._render()
        self.root.after(POLL_MS, self._poll)

    def close(self) -> None:
        try:
            self.root.destroy()
        except tk.TclError:
            pass


def run_tk_fallback_hud(initial_root: str | Path | None = None) -> int:
    """Run the capsule HUD until quit; returns 0 on clean exit, 1 when Tk is unavailable."""
    try:
        root = tk.Tk()
    except tk.TclError:
        return 1
    try:
        hud = _TkHud(root, initial_root)
        root.hud = hud  # keep the controller alive for the whole mainloop
        root.mainloop()
    except Exception:
        try:
            root.destroy()
        except tk.TclError:
            pass
        return 1
    return 0
