# Stack Gotchas & Audit Delivery Mapping (`tri-track-qa`)

Load this reference on demand when testing specific tech stacks or compiling a standalone **`S3` Audit / Review** deliverable.

---

## 1. High-Yield Stack Gotchas (分栈高频踩坑速查)

### A. Desktop GUI (`PySide6` / `PyQt` / OpenGL)
- **Code Line**:
  - Run with `py -3.10 -X faulthandler` (or project Python) to catch native C++/OpenGL segfaults instead of silent exits.
  - Guard against C++/OpenGL re-entrancy during resize, playback, or `closeEvent`; verify no `RuntimeError: wrapped C/C++ object has been deleted` on delayed timers/signals.
  - Ensure spawned `QProcess` / worker pools terminate cleanly on window close (use `--hard-exit` in `qt_grab_helper.py` when background pools keep non-daemon threads alive).
  - Watch out for existing E2E scripts that hardcode repo screenshot paths (e.g., `docs/screenshots/`); override output paths or check `git status --porcelain` so QA runs never dirty workspace assets.
- **Function & Product Lines**:
  - **Never** rely on `QT_QPA_PLATFORM=offscreen` when `QOpenGLWidget` / 3D viewports exist (causes false black viewports and skipped font hinting). Capture real sandbox-desktop pixels via [qt_grab_helper.py](../scripts/qt_grab_helper.py) and inspect with `read_file`.
  - Check QSS scoping: parent `border-*` rules without `#objectName` selectors bleed onto child `QLabel`/`QPushButton` widgets.
  - Check high-DPI / splitter squeeze: labels truncating without tooltips, buttons clipped by `1px`, or long tasks freezing the main UI event loop without a progress indicator.

### B. Web Apps & Self-Contained HTML
- **Code & Function Lines**:
  - For interactive web apps, exercise real click/input flows via the `browser` subagent (`Model: "flash"`); check for uncaught console errors, failed requests, and double-submit races.
  - **Zero-Port Direct-Open Rule for HTML Deliverables**: Never spin up `http.server` or `localhost` / `127.0.0.1` ports to preview HTML. Every `.html` deliverable must inline 100% of CSS, JS, and Base64 images (zero external CDNs or runtime `fetch`), register via `ArtifactMetadata(UserFacing: true)` when placed in `<ArtifactDir>`, and render cleanly when opened directly via `file:///...`.
- **Product Line**:
  - Check empty/loading/error states, narrow-pane wrapping, contrast readability, zero missing Chinese glyphs (`□`), and clear visual hierarchy between primary and secondary actions.

### C. CLI, Backend, Data & Agent Pipelines
- **Code & Function Lines**:
  - Test paths containing spaces, Chinese characters, and Windows backslashes; force explicit `encoding="utf-8"` on file/pipe I/O.
  - Confirm non-zero exit codes on failure, idempotent re-runs (running twice leaves zero corrupt state or stale locks), and strict credential hygiene (no keys echoed in logs or temp snapshots).
- **Product Line**:
  - Inspect `--help` clarity, sensible default flags (zero mandatory boilerplate flags for the 80% case), progress cues on >3s operations, and human-actionable error messages instead of raw tracebacks.

---

## 2. Severity Rubric (`P0` / `P1` / `P2`)

| Level | Criteria | Action in Dev Mode | Action in Audit Mode |
| :--- | :--- | :--- | :--- |
| **`P0` 阻断** | Crash/segfault, core feature unusable, data/rule violation, fake/broken test | **Must fix & re-test before delivery** | Set `badge_tone: "fail"`; rank first |
| **`P1` 严重** | Edge/negative failure, dead-end or counter-intuitive UX, silent no-op button, visual clipping/style bleed | **Fix in-place if within scope**; else escalate | Set `badge_tone: "warn"`; require rework |
| **`P2` 打磨** | Minor copy tweak, extra shortcut/default convenience, subtle alignment polish | Apply if trivial (<5 lines); skip bloat | Include concisely as optional polish |

---

## 3. Reporting `S3` Standalone Audits in Chat

When the user asks for a standalone QA/test audit (no code edits to business logic), report findings cleanly in Markdown:

- **Overall Verdict**: `PASS · 三线实测通过` / `WARN · 检出 P1 体验/边界问题` / `BLOCKED · 检出 P0 阻断缺陷`, plus total `P0 / P1 / P2` counts.
- **Three-Track Summary Table**: 3 rows (`代码线` / `功能线` / `产品线`) summarizing exact checks executed, pass/fail counts, and key evidence.
- **Prioritized Issue Ledger**: Group by `[P0 阻断]` / `[P1 严重]` / `[P2 打磨]`, stating `file:line`, repro trigger, user impact, and concrete fix suggestion.
