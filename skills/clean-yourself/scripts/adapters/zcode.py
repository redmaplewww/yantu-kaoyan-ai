"""ZCode adapter: ~/.zcode AGENTS.md, shared skills, read-only db.sqlite."""
from __future__ import annotations

import glob
import os
import sqlite3
import time
from pathlib import Path

from scripts.adapters.base import AgentSnapshot, RuleRecord, SessionRecord, SkillRecord, TurnRecord
from scripts.common import est_tokens, parse_skill_md


def collect_zcode(
    home_dir: str | Path | None = None,
    workspace_dir: str | Path | None = None,
    days: int = 14,
) -> AgentSnapshot:
    home = Path(home_dir) if home_dir else Path.home()
    ws = Path(workspace_dir) if workspace_dir else Path.cwd()
    zdir = home / ".zcode"
    detected = zdir.is_dir()

    snap = AgentSnapshot(
        agent_name="zcode",
        detected=detected,
        home_dir=str(home),
        workspace_dir=str(ws),
        has_telemetry=False,
        days_filter=days,
    )
    if not detected:
        return snap

    for rpath, src in [(zdir / "AGENTS.md", "user_global"), (ws / "AGENTS.md", "workspace")]:
        if rpath.is_file():
            txt = rpath.read_text(encoding="utf-8", errors="ignore")
            snap.rules.append(RuleRecord(source=src, path=str(rpath), tokens=est_tokens(txt), chars=len(txt), always_on=True))

    sroot = home / ".agents" / "skills"
    if sroot.is_dir():
        for d in sorted(sroot.iterdir(), key=lambda p: p.name.lower()):
            sk = d / "SKILL.md"
            if d.is_dir() and sk.is_file():
                info = parse_skill_md(sk, source="agents_global")
                snap.skills.append(
                    SkillRecord(
                        source="agents_global", dir_name=info["dir_name"], name=info["name"], path=info["path"],
                        description=info["description"], desc_chars=info["desc_chars"],
                        desc_tokens=info["desc_tokens"], injected_tokens=info["injected_tokens"],
                        full_tokens=info["full_tokens"], is_tombstone=info["is_tombstone"],
                    )
                )

    # Read-only probe of db.sqlite — prefer the real CLI DB and tolerate schema drift.
    candidates = [p for p in glob.glob(str(zdir / "**" / "db.sqlite"), recursive=True) if os.path.getsize(p) > 0]
    preferred = zdir / "cli" / "db" / "db.sqlite"
    if preferred.is_file() and os.path.getsize(preferred) > 0:
        candidates = [str(preferred)] + [p for p in candidates if Path(p) != preferred]
    if candidates:
        db_path = Path(candidates[0])
        try:
            conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
            cur = conn.cursor()
            tables = {r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            snap.notes.append(f"ZCode SQLite detected: {db_path}")
            cutoff = int((time.time() - days * 86400) * 1000) if days and days > 0 else None
            parsed = False

            # Modern ZCode: per-request rows in model_usage (epoch-ms started_at).
            if "model_usage" in tables:
                cols = {r[1] for r in cur.execute("PRAGMA table_info(model_usage)")}
                if {"session_id", "input_tokens", "output_tokens"}.issubset(cols):
                    ts_col = "started_at" if "started_at" in cols else ("completed_at" if "completed_at" in cols else None)
                    cr_col = "cache_read_input_tokens" if "cache_read_input_tokens" in cols else None
                    cw_col = "cache_creation_input_tokens" if "cache_creation_input_tokens" in cols else None
                    md_col = "model_id" if "model_id" in cols else ("model" if "model" in cols else None)
                    sel = [
                        "session_id",
                        f"COALESCE({md_col},'zcode')" if md_col else "'zcode'",
                        "COALESCE(input_tokens,0)",
                        "COALESCE(output_tokens,0)",
                        f"COALESCE({cr_col},0)" if cr_col else "0",
                        f"COALESCE({cw_col},0)" if cw_col else "0",
                    ]
                    if ts_col:
                        sel.append(ts_col)
                    sql = "SELECT " + ", ".join(sel) + " FROM model_usage"
                    params = ()
                    if cutoff is not None and ts_col:
                        sql += f" WHERE {ts_col} >= ?"
                        params = (cutoff,)
                    rows = cur.execute(sql, params).fetchall()
                    by_sid: dict[str, SessionRecord] = {}
                    for row in rows:
                        sid, mdl, tin, tout, cr, cw = row[:6]
                        if int(tin or 0) == 0 and int(tout or 0) == 0:
                            continue
                        sr = by_sid.setdefault(str(sid), SessionRecord(session_id=str(sid)))
                        sr.turns.append(
                            TurnRecord(
                                turn_index=len(sr.turns) + 1,
                                timestamp=None,
                                model=str(mdl),
                                fresh_input_tokens=int(tin or 0),
                                cache_read_tokens=int(cr or 0),
                                cache_write_tokens=int(cw or 0),
                                output_tokens=int(tout or 0),
                            )
                        )
                    if by_sid:
                        snap.sessions.extend(by_sid.values())
                        snap.has_telemetry = True
                        parsed = True
                        snap.notes.append(f"ZCode telemetry: model_usage ({len(rows)} requests, {len(by_sid)} sessions)")

            # Legacy fallback: messages table carrying token columns.
            if not parsed and "messages" in tables:
                cols = {r[1] for r in cur.execute("PRAGMA table_info(messages)")}
                if {"session_id", "input_tokens", "output_tokens"}.issubset(cols):
                    rows = cur.execute(
                        "SELECT session_id, COALESCE(model,'zcode'), COALESCE(input_tokens,0), COALESCE(output_tokens,0) FROM messages LIMIT 5000"
                    ).fetchall()
                    by_sid: dict[str, SessionRecord] = {}
                    for sid, mdl, tin, tout in rows:
                        if tin == 0 and tout == 0:
                            continue
                        sr = by_sid.setdefault(str(sid), SessionRecord(session_id=str(sid)))
                        sr.turns.append(
                            TurnRecord(
                                turn_index=len(sr.turns) + 1,
                                timestamp=None,
                                model=str(mdl),
                                fresh_input_tokens=int(tin),
                                cache_read_tokens=0,
                                cache_write_tokens=0,
                                output_tokens=int(tout),
                            )
                        )
                        snap.has_telemetry = True
                    snap.sessions.extend(by_sid.values())
            conn.close()
        except Exception:
            snap.notes.append("ZCode SQLite present but schema unavailable for direct token telemetry.")

    return snap
