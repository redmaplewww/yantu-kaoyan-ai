---
name: clean-yourself
description: >-
  AI-led multi-agent token audit & diet (Antigravity/Claude/Codex/Cursor/Windsurf/OpenCode/ZCode/Cline):
  self-inspects static tax, cache busts, polling, and outsourcing leaks + fast local scan. Trigger: token审计, 省token, clean-yourself.
---

# `clean-yourself` — AI-Led Multi-Agent Token Audit & Self-Diet

You are auditing **yourself** (the currently active AI coding agent) and the user's local agent ecosystem.
**Core principle**: Scripts only count what is hardcoded; **YOU** are the primary detective. Use self-introspection + a fast quantitative scan + targeted file reading to uncover *every* real token bleed, then propose safe, reversible fixes.

## 4-Phase Audit & Diet Protocol

### Phase 1 · Mirror Introspection (Zero-Tool Self-Check — Mandatory First)
Before running any shell command, inspect what is **already injected into your own active context right now**:
1. Count active **always-on rules**, **skills**, **MCP servers/tools**, and **subagents** visible in your system prompt.
2. Flag immediately: duplicate skills, deprecated/tombstone skills, bloated descriptions (>80 tokens), always-on rules for niche tools/plugins not used in this repo, and massive MCP tool lists (>15 tools) rarely needed.
3. Note your own **current model & thinking/reasoning tier** vs task difficulty.

### Phase 2 · Fast Quantitative Scan (1 Command, 2 Seconds)
Run the zero-dependency scanner to get exact telemetry across installed agents (if Python or telemetry logs are unavailable, skip gracefully and inspect config files directly using [references/agent-matrix.md](./references/agent-matrix.md)):
```bash
python -B "<SKILL_DIR>/scripts/audit.py" --agent auto --days 14 --format compact --save-baseline "<TMP_OR_HOME>/baseline.json"
```
- Pass `--all` to audit **every** detected agent on this machine in one shot.
- Never dump raw logs into context; use the `<800 tok` compact summary as your quantitative map.
- ⚠️ **The scanner does NOT reliably measure MCP/tool-schema injection** — it reads config names, not the schemas actually sent. Its MCP number is a lower bound. **Run Phase 2b before making any MCP judgment.**

### Phase 2b · Measure Real Injection (MANDATORY for MCP / tools / prompts)
Estimating `tools × average_tokens` is **forbidden as evidence**. Read the payload the agent actually sent:
```bash
python -B "<SKILL_DIR>/scripts/measure_injection.py" --agent zcode --format compact
# add --save <path> to keep a baseline, --diff <path> to compare before/after
```
- The script parses real request bodies (ZCode: `~/.zcode/cli/rollout/model-io-*.jsonl` → `request.body.tools` / `toolNames`), reports per-MCP-server measured **chars** + a token **range** (CJK-dense ≈2–2.5 chars/tok, English ≈4), and flags `defer_loading` / `LocalToolSearch` / `DeferredToolCall`.
- It also counts `mcp__` mentions **inside the prompt messages** (`prompt_mcp_mentions`) to catch "deferral theatre" (schemas leaving `tools` but being re-injected as text).
- Other agents: use their logs per [references/agent-matrix.md](./references/agent-matrix.md). If no payload log exists, report **"unverified"** — never fall back to a guess and call it a measured result.

### Phase 3 · AI-Led Deep Bleed Hunt (Go Beyond What Scripts Catch)
Read [references/bleed-hunting-guide.md](./references/bleed-hunting-guide.md) and actively investigate the **5 hidden hemorrhage classes** in the user's real configs, hooks, delegation skills, and recent workflow:
1. **Prompt Cache Saboteurs**: Check hooks/rules for dynamic prefix text (timestamps, counters, changing status) that busts cache every turn; check long waits (>4 min) while holding >100k context (TTL expiry re-prefill).
2. **Outsourcing & Subagent Escape**: Even if the user delegates coding to cheaper models (Flash / Haiku / Mini / Codex / ZCode / local models), check where the expensive main model *still* leaks tokens: blind `read_file` codebase scouting, bypassing heavy spec gates for small (<30-line) fixes, verbose test/diff dumps, pre-dispatch metadata ceremonies, or subagents left on default `inherit`.
3. **Context Snowball & Polling Loops**: Mega-sessions running >=120k / >=200k (2x long-context pricing cliff) without compaction; polling background tasks/timers instead of waiting for completion events; re-reading unchanged files; high shell error/retry rates.
4. **Static Injection & Cross-Agent Duplication**: Zero-usage zombie skills, duplicate copies across shared (`~/.agents/skills`) and agent-specific directories, low-ROI MCP servers, plugin always-on rules. **MCP injection MUST be measured with `measure_injection.py` (Phase 2b) — never estimated from tool counts.**
5. **Thinking / Model Tier Mismatch**: High/Max/Opus thinking locked onto routine orchestration, status checks, or mechanical edits.

### Phase 4 · Prescribe → Backup & Apply → Verify Diff
1. Present a **prioritized P0 / P1 / P2 remediation plan** with real evidence and estimated token/cost savings. **Wait for user approval before modifying files.**
2. Apply only approved changes using dry-run + automatic backup (`scripts/optimizers/`):
   - Cold-archive zombie/duplicate skills (never delete; generate `INDEX.md` + `--restore`).
   - Move low-ROI MCP servers to on-demand profiles (`mcp-profile off|on|list`); disable unused plugins.
   - Slim bloated rules/descriptions (always YAML-escape strings properly) and install a **purely static** `<=220 tok` workflow guardrail (`install_guardrails.py`).
   - Upgrade delegation/subordinate flows per [references/delegation-playbook.md](./references/delegation-playbook.md) (add lightweight Tier-1 quick-fix lane, watchdog, compact stdout).
3. Run `audit.py --diff baseline.json` immediately for measured static savings, and re-run after 3–7 days to verify runtime reduction **without increasing error/rework rates**.
4. **Effectiveness gate (mandatory — this is the anti-"surface cleaning" rule)**:
   - A config/settings edit is **NOT** evidence of savings. Re-run `measure_injection.py` against a **fresh runtime** and confirm the *actual injected payload* changed.
   - Many settings load only at **app startup** (e.g. ZCode `toolSearchMode` ∈ `off|auto|local`, default `off`) — writing the file does nothing until a full restart. Verify by re-reading the next real request body, not the config file.
   - Check the whole picture: `tools` count/characters **and** `prompt_mcp_mentions`. If schemas merely moved from `tools` into prompt text, that is **not** a win.
   - If measured payload is unchanged, state plainly that the change did **not** take effect — do not report the planned saving as if achieved.
5. **Close the loop with a scheduled re-test (3–7 days, read-only)**:
   - Schedule `scripts/retest.py --days 3` on the host scheduler (ZCode: `CronCreate` with `delayMinutes=4320`, `recurring=false`; or OS cron / Task Scheduler). It re-measures the real payload, writes `~/.clean-yourself/retest-*.md`, and returns **PASS/WARN/FAIL**.
   - The re-test must be **read-only** — report regressions, never auto-apply config changes.
   - Only a measured PASS (MCP still deferred + tool chars near the low baseline + improved ≥200k/cache stats) closes the diet; otherwise return to Phase 3.

## Non-Negotiable Redlines
- **Zero credential leakage**: Never print, log, or commit API keys, tokens, cookies, auth headers, or PII.
- **Zero destructive deletion**: Always cold-archive skills and snapshot backups before writing.
- **Zero prefix cache sabotage**: Never add dynamic text to system rules or `PreInvocation` prefixes (see [references/cache-safety-rules.md](./references/cache-safety-rules.md)).
- **Zero estimation-as-evidence**: Never present `tool_count × average_tokens` (or any guess) as a measured result. Measure the actual request payload (Phase 2b); if you cannot measure, say **"unverified"** and do not downgrade to a guess.
- **Zero surface-only cleaning**: A config edit the runtime never reloaded, or a "saving" the next request body disproves, is a **failed run**. Re-measure after every change and report the delta honestly — even when it is zero.
