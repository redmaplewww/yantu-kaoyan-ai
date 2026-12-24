---
name: tri-track-qa
description: "轻量三轨验收工作流：代码轨（bug/隔离/反假测）+ 功能轨（端到端/边界/回归）+ 产品轨（首用流程/UI合理性）。交付前 QA 与审查触发。"
---

# Three-Track Lightweight QA (`tri-track-qa`)

Verify work across **three orthogonal lines**—**Code (Bug)**, **Function (Usability)**, and **Product (User Rationality)**—without heavyweight test-plan bureaucracy.

- **Action over paperwork**: Do not invent standalone Markdown test-plan/report files unless explicitly requested (or when pairing `test-spec.md` for `zcode-subordinate`). Fix defects in-place during coding tasks, and deliver final `S1–S3` verification or audit results concisely in Markdown directly in chat.
- **Capture once, inspect directly**: When GUI/Web/visual surfaces exist, capture real states **once** (via [qt_grab_helper.py](./scripts/qt_grab_helper.py) for PySide/OpenGL or the `browser` subagent for Web) and inspect them with `read_file` for Function & Product QA.
- Stack-specific pitfalls & `S3` audit mapping: [references/stack-gotchas-and-report.md](./references/stack-gotchas-and-report.md).

---

## 1. Scope Triage (`S0`–`S3`)

Match testing weight strictly to blast radius:

| Tier | Scope | Required Depth |
| :--- | :--- | :--- |
| **`S0` Skip** | Pure Q&A, docs, comments, 1-line typo/config | Skip this skill. |
| **`S1` Quick** | Localized bug fix, single helper, minor style tweak | Syntax check + 1 real happy path + 1–2 targeted edge cases + quick UX sanity check on touched entry. |
| **`S2` Standard** | New feature, multi-file change, UI edit, `ZCode`/subagent review | Full **Code + Function + Product** pass on affected flow + repo regression suite + real visual/output inspection. |
| **`S3` Audit** | Explicit "全面测试 / 验收走查 / 发版体检" request | Full sweep across core user journeys + prioritized `P0 / P1 / P2` issue bill (see [references/stack-gotchas-and-report.md](./references/stack-gotchas-and-report.md)). |

---

## 2. The Three Testing Tracks (三线核心规范)

### Track 1: 代码线（Code — 抓 Bug · 防崩 · 反假测）
Ask: **"代码会不会崩、漏、脏、假？"** (Focus on `git diff` and its immediate call chain)
1. **Static & Syntax Baseline**: Pass `compileall` / `py_compile` / `node --check` / `tsc --noEmit` / project linter; verify zero import cycles or undefined symbols.
2. **High-Risk Runtime Defects**:
   - Null/`None`/empty-collection indexing, division-by-zero, Windows backslash/space paths, and UTF-8 vs `cp936` encoding traps.
   - Async/thread race conditions, C++/OpenGL re-entrancy, callbacks firing on destroyed UI objects, and bare `except: pass` swallowing real errors.
   - Resource leaks: unclosed file handles, stale lock files, or orphaned child processes (`QProcess`, worker pools, background threads) after exit.
3. **Isolation, Clean Workspace & Anti-Cheating**:
   - Redirect all test writes to `TemporaryDirectory`, `<ArtifactDir>/scratch`, or env-var overrides—**never** pollute real `%LOCALAPPDATA%`, user configs, production DBs, or hardcoded repo asset paths (verify via `git status --porcelain` before/after pure QA runs), and **never** write plaintext API keys.
   - **Ban hollow tests**: Never mock away the core unit under test, comment out failing assertions, or `skip` broken gates to manufacture a green pass.

### Track 2: 功能线（Function — 验真可用 · 边界兜底 · 核心回归）
Ask: **"功能真跑起来能用吗？往返会丢状态吗？异常输入会挂吗？旧功能坏了吗？"**
1. **End-to-End Happy Path & Round-Trip**: Exercise the **real entry point** (CLI run, instantiated GUI signal/slot action, live Web click flow, or real API call) across **Input → Processing → State/Persistence → Output/UI**; for stateful toggles, mode switches, or save/load features, verify `A → B → A` round-trip integrity.
2. **Top 2–3 Edge & Negative Cases**: Verify realistic failure modes—empty state/blank input, invalid params/missing file, repeated rapid triggers or mid-run cancellation—confirming graceful recovery or clear error handling rather than crashes or hangs.
3. **Targeted Regression**: Run affected test suites and mandatory gates listed in repo `AGENTS.md` / `HANDOFF.md` to confirm public interfaces and existing workflows remain intact.

### Track 3: 产品线（Product — 站在真实用户视角审实现合理性）
Ask: **"假如我是第一次用它的真实用户，不看源码能顺手用完吗？"**
1. **Entry & Flow Rationality (找得到 · 不绕弯)**: Is the entry point where a user naturally expects it? Can the goal be completed in minimal steps with sensible out-of-the-box defaults (never force users to fill parameters the app can infer)?
2. **State Visibility & Self-Rescue Feedback (有反馈 · 能自救)**:
   - Does clicking/running give immediate feedback (loading/progress/button lock/completion cue) instead of feeling like a dead no-op button?
   - Are empty states guided rather than blank? Do error messages state *cause + how to fix* in plain human language (zero raw tracebacks or `KeyError`s exposed to users)?
3. **Visual & Spec Sanity (看实拍 · 零违和 — Mandatory `read_file` check when UI/Web/HTML/Plot exists)**:
   - Inspect real rendered pixels (never guess from code): check for text clipping/overlap, cramped splitters, unreadable dark/light contrast, QSS parent `border-*` cascade leaks, missing glyphs (`□`), broken offline `.html` assets (must open directly via `file://` with zero `localhost` ports or external CDN failures), and repo design rules (e.g., zero-Emoji constraints).
4. **Intent Fit (解真痛点 · 不画蛇添足)**: Did the implementation solve the user's actual scenario without cutting obvious corners or cluttering the UI with unrequested knobs?

---

## 3. Four-Step Execution Loop

1. **Anchor & Triage (≤30s)**: Check repo `AGENTS.md` / `HANDOFF.md` for redlines, isolation env vars, and mandatory regression commands; pick `S1`, `S2`, or `S3`.
2. **Execute Code + Function Tracks**: Run static check → run isolated happy/round-trip + edge/negative verification → run targeted regressions → confirm clean process teardown and untouched repo state (`git status`).
3. **Execute Product Walkthrough**: Walk the flow from first-time user entry to outcome. When visual surfaces exist, capture real state once (`qt_grab_helper.py` or `browser`) and inspect via `read_file`; for non-GUI tools, critique CLI flags, defaults, stdout clarity, and error copy.
4. **Close the Loop**:
   - **Self-Implementation Mode**: Fix `P0` (crash/unusable/leak) and clear `P1` (boundary failure/dead-end UX/visual glitch) **immediately in-place** and re-verify affected gates; surface only genuine product-direction trade-offs; report concrete verification results concisely in chat.
   - **Standalone Audit / Subordinate Review Mode**: Keep business code untouched and report findings ranked strictly as **`P0 阻断` / `P1 严重` / `P2 打磨`** (`file:line` + repro trigger + user impact / fix) concisely in chat (or return rework instructions to the bound `ZCode` session).
