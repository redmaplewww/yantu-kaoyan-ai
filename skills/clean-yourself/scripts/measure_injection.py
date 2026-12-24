#!/usr/bin/env python3
"""Measure the ACTUAL injected tool/MCP schema footprint from real request bodies.

Estimation is NOT evidence. This reads the payload the agent actually sent
(e.g. ZCode's ``~/.zcode/cli/rollout/model-io-*.jsonl`` → ``request.body.tools``)
and reports, per MCP server, the measured character size and a token range,
plus whether tool deferral / tool-search is actually active.

It also reads config hints (enabled servers, toolSearchMode) but clearly marks
them as "configured, not proven effective" — a config flip is not a result.

Safety: only tool *names* and byte/char counts are emitted or saved. Message
content is never printed, so credentials/PII in chat logs are not leaked.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path


def _cjk_ratio(text: str) -> float:
    if not text:
        return 0.0
    cjk = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    return cjk / len(text)


def _tok_range(chars: int, cjk: float) -> dict:
    # English/JSON ≈ 4 chars/token; CJK-dense ≈ 2–2.5 chars/token.
    # Report a range instead of a single misleading number.
    return {
        "chars": chars,
        "tok_min": round(chars / 4),          # English-heavy lower bound
        "tok_max": round(chars / 2.0),        # CJK-heavy upper bound
        "tok_mid": round(chars / (2.5 if cjk >= 0.2 else 4.0)),
    }


def iter_requests(files):
    for f in files:
        try:
            with open(f, encoding="utf-8", errors="ignore") as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        d = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    body = (d.get("request") or {}).get("body") or {}
                    tools = body.get("tools")
                    msgs = (d.get("request") or {}).get("messages") or body.get("messages") or []
                    if tools:
                        yield f, d, body, tools, msgs
        except OSError:
            continue


def _msg_text(m):
    c = m.get("content")
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return " ".join(x.get("text", "") if isinstance(x, dict) else str(x) for x in c)
    return ""


def summarize(tools, msgs=()):
    groups = defaultdict(lambda: {"n": 0, "chars": 0, "cjk": 0})
    total_chars = 0
    mcp_chars = 0
    defer = 0
    tsearch = []
    for t in tools:
        fn = t.get("function") or {}
        name = fn.get("name") or t.get("name") or "?"
        raw = json.dumps(t, ensure_ascii=False)
        c = len(raw)
        total_chars += c
        if t.get("defer_loading") is True or fn.get("defer_loading") is True:
            defer += 1
        low = name.lower()
        if "toolsearch" in low or "tool_search" in low or "search_tool" in low or low in ("deferredtoolcall",):
            tsearch.append(name)
        if name.startswith("mcp__"):
            srv = name.split("__")[1] if name.count("__") >= 2 else "mcp_other"
            g = groups[srv]
            mcp_chars += c
        else:
            g = groups["<builtin>"]
        g["n"] += 1
        g["chars"] += c
        g["cjk"] += _cjk_ratio(raw)
    # Guard against "deferral theatre": MCP schemas leaving `tools` but being
    # re-injected as text into the prompt. Count mentions, never print content.
    prompt_text = " ".join(_msg_text(m) for m in (msgs or []))
    prompt_mcp_mentions = prompt_text.count("mcp__")
    return {
        "tool_count": len(tools),
        "mcp_tool_count": sum(g["n"] for k, g in groups.items() if k != "<builtin>"),
        "total_chars": total_chars,
        "mcp_chars": mcp_chars,
        "defer_loading": defer,
        "tool_search_tools": tsearch,
        "prompt_mcp_mentions": prompt_mcp_mentions,
        "servers": {
            k: {
                "tools": v["n"],
                "chars": v["chars"],
                **_tok_range(v["chars"], v["cjk"] / max(v["n"], 1)),
            }
            for k, v in sorted(groups.items(), key=lambda x: -x[1]["chars"])
        },
    }


def config_hints(home: Path) -> dict:
    hints = {}
    cfg = home / ".zcode" / "cli" / "config.json"
    if cfg.is_file():
        try:
            d = json.loads(cfg.read_text(encoding="utf-8-sig", errors="ignore"))
            servers = ((d.get("mcp") or {}).get("servers") or {})
            hints["mcp_servers_configured"] = list(servers.keys())
            hints["mcp_servers_enabled"] = [k for k, v in servers.items() if v.get("enabled", True)]
            hints["mcp_servers_disabled"] = [k for k, v in servers.items() if not v.get("enabled", True)]
        except Exception:
            pass
    setting = home / ".zcode" / "v2" / "setting.json"
    if setting.is_file():
        try:
            d = json.loads(setting.read_text(encoding="utf-8-sig", errors="ignore"))
            hints["toolSearchMode"] = d.get("toolSearchMode")
        except Exception:
            pass
    return hints


def default_files(agent: str) -> list[str]:
    home = Path.home()
    pats = []
    if agent in ("zcode", "auto"):
        pats.append(str(home / ".zcode" / "cli" / "rollout" / "model-io-*.jsonl"))
    if agent in ("claude", "auto"):
        pats.append(str(home / ".claude" / "projects" / "*" / "*.jsonl"))
    if agent in ("codex", "auto"):
        pats.append(str(home / ".codex" / "sessions" / "**" / "*.jsonl"))
    files = []
    for p in pats:
        files.extend(glob.glob(p, recursive=True))
    return sorted(set(files), key=os.path.getmtime, reverse=True)


def pick_latest(files):
    """Return (file, record, summary) for the newest request across files."""
    best = None
    for f, d, body, tools, msgs in iter_requests(files):
        ts = d.get("startedAt") or ""
        if best is None or ts > best[0]:
            best = (ts, f, d, summarize(tools, msgs))
    return best


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Measure actual injected tool/MCP schema footprint from real request bodies")
    ap.add_argument("--agent", default="auto", choices=["auto", "zcode", "claude", "codex"])
    ap.add_argument("--file", default=None, help="Explicit request-log file (jsonl)")
    ap.add_argument("--all-files", action="store_true", help="Scan every log and report each session's latest request")
    ap.add_argument("--format", default="compact", choices=["compact", "json"])
    ap.add_argument("--save", default=None, help="Save measured metrics JSON as baseline")
    ap.add_argument("--diff", default=None, help="Compare against a saved baseline JSON")
    ap.add_argument("--home", default=None, help="Override home dir")
    args = ap.parse_args(argv)

    home = Path(args.home) if args.home else Path.home()
    files = [args.file] if args.file else default_files(args.agent)
    if not files:
        print("[measure] no request log found for agent=%s" % args.agent)
        return 2

    hints = config_hints(home)
    results = []
    picked = pick_latest(files)
    if picked is None:
        print("[measure] request logs found but no tool payloads parsed")
        return 2

    if args.all_files:
        seen = set()
        for f, d, body, tools, msgs in iter_requests(files):
            sid = d.get("sessionId") or f
            if sid in seen:
                continue
            seen.add(sid)
            results.append({"file": f, "startedAt": d.get("startedAt"), "summary": summarize(tools, msgs)})
    else:
        _, f, d, summary = picked
        results.append({"file": f, "startedAt": d.get("startedAt"), "summary": summary})

    payload = {
        "agent": args.agent,
        "measuredAt": datetime.now().isoformat(timespec="seconds"),
        "config_hints": hints,
        "sessions": results,
    }

    if args.save:
        Path(args.save).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        print("[measure] baseline saved -> %s" % args.save)

    if args.diff and os.path.isfile(args.diff):
        try:
            base = json.loads(Path(args.diff).read_text(encoding="utf-8"))
            base_mcp = base["sessions"][0]["summary"]["mcp_chars"]
            cur_mcp = results[0]["summary"]["mcp_chars"]
            delta = cur_mcp - base_mcp
            pct = (delta / base_mcp * 100) if base_mcp else 0
            print("[measure] DIFF mcp_chars: %d -> %d (%+d, %+.1f%%)" % (base_mcp, cur_mcp, delta, pct))
        except Exception as e:  # noqa: BLE001
            print("[measure] diff failed:", e)

    if args.format == "json":
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    # compact (guaranteed to stay small)
    for r in results:
        s = r["summary"]
        tot = _tok_range(s["total_chars"], 0.4)
        mcp = _tok_range(s["mcp_chars"], 0.4)
        print("[measure] agent=%s file=%s" % (args.agent, os.path.basename(r["file"])))
        print("  startedAt=%s | tools=%d mcp=%d" % (r["startedAt"], s["tool_count"], s["mcp_tool_count"]))
        print("  total=%d chars (~%d-%d tok) | mcp=%d chars (~%d-%d tok)" % (
            s["total_chars"], tot["tok_min"], tot["tok_max"], s["mcp_chars"], mcp["tok_min"], mcp["tok_max"]))
        print("  defer_loading=%d | tool_search=%s | prompt_mcp_mentions=%d" % (
            s["defer_loading"], s["tool_search_tools"] or "none", s["prompt_mcp_mentions"]))
        if s["mcp_tool_count"] == 0 and s["tool_search_tools"] and s["prompt_mcp_mentions"] == 0:
            print("  verdict: MCP schemas DEFERRED (%s present; 0 mcp in tools; 0 mcp in prompt)" % ",".join(s["tool_search_tools"]))
        elif s["prompt_mcp_mentions"] > 0:
            print("  verdict: WARNING — MCP text appears in prompt; deferral may be theatre, re-check total input tokens")
        for name, g in list(s["servers"].items())[:20]:
            print("    %-34s n=%-3d chars=%-7d ~%d-%d tok" % (name, g["tools"], g["chars"], g["tok_min"], g["tok_max"]))
        if hints:
            print("  config: enabled=%s disabled=%s toolSearchMode=%r" % (
                hints.get("mcp_servers_enabled", []), hints.get("mcp_servers_disabled", []), hints.get("toolSearchMode")))
            print("  NOTE: config is only a hint; verify the request body above actually changed (restart may be required).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
