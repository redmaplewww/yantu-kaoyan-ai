#!/usr/bin/env python3
"""3-day (or N-day) re-test for the clean-yourself token diet.

Measures the ACTUAL injected tool payload over the recent window and summarizes
whether MCP schemas stayed deferred. Writes a Markdown report under
``~/.clean-yourself/retest-<timestamp>.md`` and prints a compact verdict.

This is the automated counterpart of the "re-run after 3–7 days" Phase 4 step.
It performs no configuration changes.
"""
from __future__ import annotations

import argparse
import os
import statistics
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL_DIR / "scripts"))

from measure_injection import config_hints, default_files, iter_requests, summarize  # noqa: E402

# Pre-tool-search reference (measured 2026-12-03): full schema injection.
PRE_TOTAL_CHARS = 125_300
PRE_MCP_CHARS = 60_800


def parse_dt(s):
    if not s:
        return None
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None


def recent_summaries(files, days):
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    out = []
    for f, d, body, tools, msgs in iter_requests(files):
        dt = parse_dt(d.get("startedAt"))
        if dt is not None and dt < cutoff:
            continue
        s = summarize(tools, msgs)
        s["startedAt"] = d.get("startedAt")
        s["sessionId"] = d.get("sessionId")
        s["model"] = (d.get("model") or {}).get("modelId")
        out.append(s)
    return out


def verdict(stats):
    if not stats["n"]:
        return "INCONCLUSIVE", "window 内没有捕获到任何请求（应用可能未运行）"
    med = stats["total_median"]
    max_mcp = stats["mcp_max"]
    if max_mcp >= PRE_MCP_CHARS * 0.5 or med >= 60_000:
        return "FAIL", "MCP schema 仍大量进入 tools（延迟未生效或被回滚）"
    if max_mcp >= 10_000 or med >= 30_000:
        return "WARN", "个别请求 MCP schema 偏大，建议抽查"
    return "PASS", "MCP 保持延迟，工具注入维持在低位"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Re-test actual token injection (no config changes)")
    ap.add_argument("--agent", default="zcode", choices=["zcode"])
    ap.add_argument("--days", type=int, default=3)
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)

    files = default_files(args.agent)
    rows = recent_summaries(files, args.days)
    totals = [r["total_chars"] for r in rows]
    mcps = [r["mcp_chars"] for r in rows]
    with_mcp = sum(1 for r in rows if r["mcp_chars"] > 0)
    with_defer = sum(1 for r in rows if r["tool_search_tools"])

    stats = {
        "n": len(rows),
        "total_median": int(statistics.median(totals)) if totals else 0,
        "total_min": min(totals) if totals else 0,
        "total_max": max(totals) if totals else 0,
        "mcp_max": max(mcps) if mcps else 0,
        "mcp_median": int(statistics.median(mcps)) if mcps else 0,
        "with_mcp": with_mcp,
        "with_defer": with_defer,
        "prompt_mcp_max": max((r["prompt_mcp_mentions"] for r in rows), default=0),
    }
    code, reason = verdict(stats)

    hints = config_hints(Path.home())
    audit_out = ""
    try:
        audit = SKILL_DIR / "scripts" / "audit.py"
        audit_out = subprocess.run(
            [sys.executable, "-B", str(audit), "--agent", args.agent, "--days", str(args.days), "--format", "compact"],
            capture_output=True, text=True, timeout=120,
        ).stdout.strip()
    except Exception as e:  # noqa: BLE001
        audit_out = f"(audit failed: {e})"

    now = datetime.now()
    out_path = args.out or str(Path.home() / ".clean-yourself" / f"retest-{now.strftime('%Y%m%d-%H%M')}.md")
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    md = f"""# clean-yourself retest — {now.strftime('%Y-%m-%d %H:%M')}

- window: last {args.days} day(s)
- verdict: **{code}** — {reason}
- requests analyzed: {stats['n']}

## Measured injection (tool payload)

| metric | value |
|---|---:|
| total tool-schema chars (median / min / max) | {stats['total_median']:,} / {stats['total_min']:,} / {stats['total_max']:,} |
| MCP schema chars (median / max) | {stats['mcp_median']:,} / {stats['mcp_max']:,} |
| requests carrying MCP schemas | {stats['with_mcp']} / {stats['n']} |
| requests with deferral markers | {stats['with_defer']} / {stats['n']} |
| prompt_mcp_mentions (max) | {stats['prompt_mcp_max']} |

Pre-tool-search reference: total ≈{PRE_TOTAL_CHARS:,} chars, MCP ≈{PRE_MCP_CHARS:,} chars.

## Config hints (not proof)
- enabled MCP: {hints.get('mcp_servers_enabled')}
- disabled MCP: {hints.get('mcp_servers_disabled')}
- toolSearchMode: {hints.get('toolSearchMode')!r}

## Audit (last {args.days}d)

```
{audit_out}
```
"""
    Path(out_path).write_text(md, encoding="utf-8")

    print(f"[retest] verdict={code} — {reason}")
    print(f"[retest] requests={stats['n']} total_med={stats['total_median']:,} mcp_max={stats['mcp_max']:,} "
          f"with_mcp={stats['with_mcp']}/{stats['n']} with_defer={stats['with_defer']}/{stats['n']}")
    print(f"[retest] report -> {out_path}")
    return 0 if code == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
