# `clean-yourself`

**AI-led multi-agent token consumption audit & reversible self-diet skill.**  
**跨主流 AI Coding Agent 的“AI 主动追凶 + 快速量化扫描” Token 消耗审计与可逆瘦身 Skill。**

Works across **Antigravity · Claude Code · Codex CLI · Cursor · Windsurf · OpenCode · ZCode · Cline / Roo Code · Gemini CLI / Copilot**.

---

## Why `clean-yourself`?

Most token-saving checklists only count lines in `CLAUDE.md` or `GEMINI.md`. In real multi-turn agent workflows, **static injection tax is only the entry fee** — the biggest token drains are usually:

1. **Prompt Cache TTL & Prefix Busts (40%–75% of full-price input)** — waiting >4 minutes on external jobs while holding a 200k+ context, or hooks injecting dynamic text into the system prefix.
2. **200k Long-Context Snowball** — mega-sessions crossing the 2x pricing cliff without compaction or task resets.
3. **Fake Outsourcing / Delegation Escape** — even when you delegate coding to cheaper models, heavy spec gates cause the expensive frontier model to silently edit small files directly, scout codebases with 30+ `read_file` calls, run pre-dispatch ceremonies, or leave subagents on `inherit`.
4. **Polling Loops & Output Bloat** — repeatedly checking background job status instead of waiting for completion events, re-reading unchanged files, and dumping >4KB logs into context.
5. **Static Bloat** — 0-usage zombie skills, duplicate skills across shared folders & plugins, always-on rules for niche plugins, and 100+ tool MCP servers used in <2% of sessions.

**How `clean-yourself` solves it — Hybrid Two-Engine Architecture**:
- **Primary Engine (Prompt-Led AI Detective)**: `SKILL.md` + `references/bleed-hunting-guide.md` guides the *host agent itself* to introspect its own active system prompt, inspect your actual rules/hooks/delegation workflows, and hunt non-obvious, bespoke token leaks that rigid scripts miss.
- **Secondary Engine (2-Second Zero-Dependency Fast Scanner)**: `scripts/audit.py` (Python 3.10+ stdlib only) extracts hard quantitative telemetry across installed agents, computes a 0–100 health score, renders a `<800 tok` compact summary (or standalone HTML dashboard), and tracks **Before/After `--diff`** benchmarks.
- **Measurement Engine (Anti-Estimation Gate)**: `scripts/measure_injection.py` parses the **real request body** the agent sent (e.g. ZCode `rollout/model-io-*.jsonl` → `request.body.tools`) and reports measured per-server characters, a token range, and whether tool deferral is *real* (`tools` lost the MCP entries **and** `prompt_mcp_mentions == 0`) or merely theatre. **Estimates are never accepted as evidence.**

```mermaid
flowchart LR
    U["User: clean yourself / 省token"] --> P1["Phase 1: Mirror Introspection\nAI inspects own active prompt"]
    P1 --> P2["Phase 2: Fast Scan (2s)\naudit.py --agent auto / --all"]
    P2 --> P3["Phase 3: AI Bleed Hunt\nHooks, Cache TTL, Outsourcing Leaks"]
    P3 --> P4["Phase 4: P0/P1/P2 Plan\nDry-Run -> Atomic Backup -> Apply -> --diff"]
```

---

## Supported Agents & Installation

| Agent | Install Path / Method | Static Audit | Telemetry Audit |
|---|---|---:|---:|
| **Antigravity (AGY)** | `~/.agents/skills/clean-yourself` or `~/.gemini/config/skills/clean-yourself` | Yes | Exact (`transcript.jsonl`) |
| **Claude Code** | `~/.claude/skills/clean-yourself` + optional `adapters-templates/claude-command-clean-yourself.md` -> `~/.claude/commands/clean-yourself.md` | Yes | Exact (`projects/*/*.jsonl`) |
| **Codex CLI** | `~/.agents/skills/clean-yourself` (includes `agents/openai.yaml`) | Yes | Exact (`sessions/**/*.jsonl`) |
| **ZCode** | `~/.agents/skills/clean-yourself` | Yes | SQLite (`db.sqlite`) + real request bodies (`rollout/model-io-*.jsonl`) |
| **Cursor** | `.cursor/skills/clean-yourself` + optional `adapters-templates/cursor-clean-yourself.mdc` -> `.cursor/rules/` | Yes | AI-led + static |
| **Windsurf / OpenCode / Cline / Roo / Copilot** | `.agents/skills/clean-yourself` (or workspace clone) | Yes | AI-led + static |

### Quick Install

```bash
# Shared global install (works simultaneously for Antigravity, Codex CLI, ZCode, OpenCode)
git clone https://github.com/redmaplewww/clean-yourself.git ~/.agents/skills/clean-yourself

# Claude Code (also add slash command if desired)
git clone https://github.com/redmaplewww/clean-yourself.git ~/.claude/skills/clean-yourself
```

Once installed, simply ask your agent:
> `"Run clean-yourself to audit my token consumption and propose a P0/P1/P2 diet plan."`  
> 或直接说：`"用 clean-yourself 帮我做一次全链路 token 消耗体检和瘦身"`

---

## Fast Scanner & Reversible Optimizer CLI

Zero external dependencies (Python 3.10+ stdlib only):

```bash
# 1. Fast scan auto-detected agent (compact <800 tok output)
python -B scripts/audit.py --agent auto --days 14 --format compact --save-baseline baseline.json

# 2. Scan ALL installed agents on this machine at once
python -B scripts/audit.py --all --days 14 --format compact

# 3. Generate standalone zero-CDN HTML report
python -B scripts/audit.py --agent auto --days 14 --html token_audit.html

# 3b. MEASURE the real injected tool/MCP schema footprint (mandatory before MCP cleanup — never estimate)
python -B scripts/measure_injection.py --agent zcode --format compact
python -B scripts/measure_injection.py --agent zcode --save mcp_baseline.json   # later: add --diff mcp_baseline.json

# 4. Safe optimizers (dry-run by default; --apply creates atomic backup first)
python -B scripts/optimizers/slim_skills.py --dry-run
python -B scripts/optimizers/slim_rules_mcp.py mcp-profile list --agent antigravity
python -B scripts/optimizers/slim_rules_mcp.py mcp-profile off <server_name> --agent antigravity
python -B scripts/optimizers/slim_rules_mcp.py slim-rule --target ~/.claude/CLAUDE.md --dry-run
python -B scripts/optimizers/install_guardrails.py --target ~/.claude/CLAUDE.md --lang en --dry-run

# 5. Restore archived skills or rollback any change atomically
python -B scripts/optimizers/slim_skills.py --restore <skill_name>
python -B scripts/optimizers/backup.py list
python -B scripts/optimizers/backup.py rollback <timestamp>

# 6. Verify measured savings (and check error rate guard) after 3-7 days
python -B scripts/audit.py --agent auto --days 7 --diff baseline.json --format markdown

# 7. Automated read-only re-test (3-day loop) — schedule via host cron / Task Scheduler
python -B scripts/retest.py --days 3
```

### 3-Day Verification Loop

A diet is not closed by a config edit — it is closed by a **measured** re-test. Schedule the read-only check so regressions surface automatically:

```bash
# Run now / or schedule via the host scheduler:
python -B scripts/retest.py --days 3
```

- Re-measures the **real** request payload over the window, writes `~/.clean-yourself/retest-<timestamp>.md`, and returns **PASS / WARN / FAIL**.
- Never mutates configuration. On WARN/FAIL it reports evidence and hands control back to Phase 3.
- ZCode: create a one-shot automation with `CronCreate(delayMinutes=4320, recurring=false, prompt="run scripts/retest.py --days 3 …")`. Other hosts: OS cron / Task Scheduler.

---

## Case Study · Why MCP Must Be Measured, Not Estimated (ZCode, 2026-12)

A real audit on a ZCode install exposed the exact failure mode this skill now hard-forbids. The first report claimed **MCP ≈ 9.5k tok/turn** (85 tok × 112 tools) and recommended disabling a few servers for **−3.4k–4.9k tok**. Both numbers were wrong by **2–4×**, because they were *estimates*, not measurements.

**What actually happened**

1. The scanner reported `mcp=0` — it read config server *names*, not the schemas sent. Treated as "no MCP tax".
2. Nobody read `~/.zcode/cli/rollout/model-io-*.jsonl`, where the **real request body** lives (`request.body.tools`).
3. `toolSearchMode` defaulted to `off` (full schema injection) and is loaded **at app startup** — editing the settings file alone changed nothing.

**Measured reality (per request)**

| Stage | Tools | MCP tools | Total tool chars | MCP chars | ~MCP tokens |
|---|---:|---:|---:|---:|---:|
| Before (estimate) | — | 112 | — | — | **~9.5k (wrong)** |
| Before (measured) | 126–148 | 91–112 | 125.3k–143.0k | **60.8k–82.2k** | **~15k–40k** |
| After `toolSearchMode=auto` + full restart | 11 | **0** | 19.6k | **0** | **0** |

After the restart, `tools` contained `LocalToolSearch` + `DeferredToolCall`, and `prompt_mcp_mentions == 0` — proving the MCP schemas were **deferred**, not relocated into prompt text. Single-request tool payload dropped **−84%** (125.3k → 19.6k chars).

**Lessons now encoded as hard rules**

- **Estimate ≠ evidence.** Read the real request body; report measured chars + a token range (CJK-dense ≈ 2–2.5 chars/token, so `chars/4` undercounts 2–4×).
- **Config ≠ result.** Settings that load at startup (`toolSearchMode`) require a full restart; verify with a *post-restart* request, not the config file.
- **Deferral theatre check.** A schema that leaves `tools` but reappears as text in the prompt is **not** a saving — hence `prompt_mcp_mentions`.
- **Report the delta honestly, even if it is zero.** A clean config with an unchanged payload is a failed run.

Reproduce it yourself:

```bash
python -B scripts/measure_injection.py --agent zcode --save mcp_baseline.json
# ... change the setting, restart the app ...
python -B scripts/measure_injection.py --agent zcode --diff mcp_baseline.json
```

---

## Privacy, Safety & Design Guarantees

- **Zero Credential Leakage**: All config/log readers run through `redact_secrets()` (automatically scrubbing `Authorization`, `api_key`, `access_token`, `secret`, `password`, `cookie`, `env`, and inline bearer/key patterns).
- **Non-Destructive by Default**: Optimizers default to `--dry-run`; `--apply` writes an atomic snapshot to `~/.clean-yourself/backups/<timestamp>/manifest.json` with one-command `rollback`. Unused skills are cold-archived to `~/.agents/skills-archive/` with an `INDEX.md`, never deleted.
- **Anti-Bloat Itself**: `SKILL.md` description is `<= 60` tokens; installed static guardrails are `<= 220` tokens with **zero dynamic text** so they never bust your prompt cache.

## Run Tests

```bash
python -B -m unittest discover -s tests -v
```

## License

[MIT](./LICENSE)
