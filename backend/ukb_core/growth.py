"""考研版动态生长图谱与 5A+5B 混合自进化（领域词表全部来自 domain_pack）。"""
from __future__ import annotations

import json
import re
import secrets
import sqlite3
from functools import lru_cache
from pathlib import Path
from typing import Any

from backend.ukb_core import writer as W
from backend.ukb_core.domain_pack import (
    load_advisory_thresholds,
    load_domain_pack,
    now_iso,
    open_ukb,
    resolve_db_path,
)
from backend.ukb_core.writer import UKBWriteError

PILLARS = ("method", "insight", "pitfall")
GAP_KINDS = ("blocker", "precision_or_insight")
SPOKE_KINDS = ("ukb_entry", "external_smem")
COGNITIVE_GAINS = (
    "none",
    "new_method_or_insight",
    "boundary_or_pitfall",
    "reuse",
    "method_refinement",
    "insight",
)

_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_CJK_RUN_RE = re.compile(r"[\u4e00-\u9fff]{2,}")
_LATIN_TOKEN_RE = re.compile(r"[a-z][a-z0-9_]*")
_SLUG_RE = re.compile(r"[^a-z0-9\u4e00-\u9fff]+")

_GROWTH_DDL = """
CREATE TABLE IF NOT EXISTS ukb_topic_state (
    entry_id             TEXT PRIMARY KEY,
    topic_slug           TEXT NOT NULL,
    domain               TEXT NOT NULL DEFAULT '',
    pillar               TEXT NOT NULL CHECK(pillar IN ('method','insight','pitfall')),
    mechanism_anchor     TEXT NOT NULL DEFAULT '',
    superseded_by        TEXT DEFAULT NULL,
    verified_tasks_json  TEXT NOT NULL DEFAULT '[]',
    helped_count         INTEGER NOT NULL DEFAULT 0,
    boundary_miss_count  INTEGER NOT NULL DEFAULT 0,
    recent_outcomes_json TEXT NOT NULL DEFAULT '[]',
    needs_boundary_split INTEGER NOT NULL DEFAULT 0,
    updated_at           TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ukb_gap (
    gap_id                   TEXT PRIMARY KEY,
    topic_slug               TEXT NOT NULL,
    domain                   TEXT NOT NULL,
    gap_kind                 TEXT NOT NULL CHECK(gap_kind IN ('blocker','precision_or_insight')),
    title                    TEXT NOT NULL,
    goal                     TEXT NOT NULL,
    tried_and_observed_json  TEXT NOT NULL DEFAULT '[]',
    missing_mechanism        TEXT NOT NULL,
    mechanism_anchor         TEXT NOT NULL DEFAULT '',
    hit_count                INTEGER NOT NULL DEFAULT 1,
    status                   TEXT NOT NULL CHECK(status IN ('open','partial','resolved')) DEFAULT 'open',
    resolved_by_entry_id     TEXT DEFAULT NULL,
    resolution_note          TEXT NOT NULL DEFAULT '',
    source_locators_json     TEXT NOT NULL DEFAULT '[]',
    created_at               TEXT NOT NULL,
    updated_at               TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ukb_bridge (
    bridge_id           TEXT PRIMARY KEY,
    substrate           TEXT NOT NULL,
    mechanism_anchor    TEXT NOT NULL UNIQUE,
    title               TEXT NOT NULL,
    abstract_principle  TEXT NOT NULL,
    role_slots_json     TEXT NOT NULL,
    invariant_or_recipe TEXT NOT NULL,
    disqualifier        TEXT NOT NULL,
    domains_json        TEXT NOT NULL DEFAULT '[]',
    status              TEXT NOT NULL CHECK(status IN ('candidate','active')) DEFAULT 'candidate',
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ukb_bridge_binding (
    bridge_id         TEXT NOT NULL,
    spoke_domain      TEXT NOT NULL,
    ref_id            TEXT NOT NULL,
    spoke_kind        TEXT NOT NULL CHECK(spoke_kind IN ('ukb_entry','external_smem')),
    pillar            TEXT NOT NULL DEFAULT 'method',
    title             TEXT NOT NULL,
    slot_mapping_json TEXT NOT NULL DEFAULT '{}',
    summary_hint      TEXT NOT NULL DEFAULT '',
    locator           TEXT NOT NULL DEFAULT '',
    created_at        TEXT NOT NULL,
    PRIMARY KEY (bridge_id, spoke_domain, ref_id)
);
"""


def ensure_growth_schema(con: sqlite3.Connection) -> None:
    con.executescript(_GROWTH_DDL)


# ------------------------------------------------------------------ lexicon
@lru_cache(maxsize=8)
def _lexicon_lookup(pack_key: tuple) -> dict:
    """从领域包构造词表查表结构（缓存键使用 pack_id + 内容摘要）。"""
    pack = load_domain_pack()
    lex = pack.get("growth_lexicon", {})
    shell = lex.get("shell_words", {})
    shell_en = {str(w).lower() for w in shell.get("en", [])}
    shell_zh = {str(w) for w in shell.get("zh", [])}
    stop_en = {str(w).lower() for w in shell.get("en_stopwords", [])}
    stop_zh_grams = {str(w) for w in shell.get("zh_stop_grams", [])}
    stop_zh_chars = set(str(shell.get("zh_stop_chars", "")))
    families: dict[str, list[str]] = {
        str(k): [str(w) for w in v] for k, v in lex.get("mechanism_families", {}).items()
    }
    word_to_family: dict[str, str] = {}
    cjk_word_to_family: dict[str, str] = {}
    for canon, words in families.items():
        for w in words:
            if _CJK_RE.search(w):
                cjk_word_to_family[w] = canon
            else:
                word_to_family[w.lower()] = canon
    anchors = pack.get("growth_lexicon", {}).get("controlled_mechanism_anchors", {}) or {}
    return {
        "shell_en": shell_en,
        "shell_zh": shell_zh,
        "stop_en": stop_en,
        "stop_zh_grams": stop_zh_grams,
        "stop_zh_chars": stop_zh_chars,
        "families": families,
        "word_to_family": word_to_family,
        "cjk_word_to_family": cjk_word_to_family,
        "anchors": anchors,
    }


def _lex() -> dict:
    pack = load_domain_pack()
    key = (pack.get("pack_id", ""), len(json.dumps(pack, ensure_ascii=False, sort_keys=True)))
    return _lexicon_lookup(key)


def _json_load(text: Any, default: Any) -> Any:
    if text is None:
        return default
    if isinstance(text, (dict, list)):
        return text
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return default


def _dedupe(seq: list) -> list:
    seen, out = set(), []
    for item in seq:
        key = json.dumps(item, ensure_ascii=False, sort_keys=True) if isinstance(item, (dict, list)) else str(item)
        if key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out


def canonical_anchor(anchor: Any) -> str:
    return str(anchor or "").strip().lower()


def slugify(text: str, limit: int = 64) -> str:
    """归一化主题 slug（保留中文连续块，纯符号输入才退化为 topic）。"""
    s = (text or "").strip().lower()
    s = _SLUG_RE.sub("-", s).strip("-")
    s = re.sub(r"-{2,}", "-", s)
    return (s or "topic")[:limit].strip("-") or "topic"


def concept_tokens(text: str, mechanism_anchor: str = "") -> set[str]:
    """去外壳双语概念归一化：英文词 + 中文 2/3-gram + 规范 @概念簇。"""
    lx = _lex()
    low = (text or "").lower()
    tokens: set[str] = set()
    for raw in _LATIN_TOKEN_RE.findall(low):
        tok = raw.strip("_")
        if not tok or (len(tok) < 2 and not tok.isdigit()):
            continue
        canon = lx["word_to_family"].get(tok)
        if canon:
            tokens.add(canon)
            tokens.add(tok)
            continue
        if tok in lx["stop_en"] or tok in lx["shell_en"]:
            continue
        tokens.add(tok)
    for word, canon in lx["cjk_word_to_family"].items():
        if word and word in low:
            tokens.add(canon)
            tokens.add(word)
    for run in _CJK_RUN_RE.findall(low):
        for size in (2, 3):
            for i in range(len(run) - size + 1):
                gram = run[i:i + size]
                if gram in lx["stop_zh_grams"] or gram in lx["shell_zh"]:
                    continue
                if any(ch in lx["stop_zh_chars"] for ch in gram):
                    continue
                tokens.add(gram)
    if mechanism_anchor:
        tokens.add("@anchor:" + canonical_anchor(mechanism_anchor))
    return tokens


def _concept_overlap(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / min(len(a), len(b))


def _mechanism_hits(a: set[str], b: set[str]) -> set[str]:
    return {t for t in (a & b) if t.startswith("@") and not t.startswith("@anchor:")}


def _pillar_for_type(type_id: str) -> str:
    if type_id in ("procedure", "template", "case"):
        return "method"
    if type_id == "rule":
        return "insight"
    if type_id in ("failure_pattern", "correction"):
        return "pitfall"
    if type_id == "lesson":
        return "insight"
    return "method"


# ------------------------------------------------------------------ gaps
def _gap_required(payload: dict) -> dict:
    if not isinstance(payload, dict):
        raise UKBWriteError("PAYLOAD_INVALID", "gap payload must be an object")
    domain = str(payload.get("domain") or "").strip()
    title = str(payload.get("title") or "").strip()
    goal = str(payload.get("goal") or "").strip()
    missing = str(payload.get("missing_mechanism") or "").strip()
    kind = str(payload.get("gap_kind") or "").strip()
    if not domain:
        raise UKBWriteError("FIELD_MISSING", "gap.domain is required")
    if not title:
        raise UKBWriteError("FIELD_MISSING", "gap.title is required")
    if not goal:
        raise UKBWriteError("FIELD_MISSING", "gap.goal is required")
    if not missing:
        raise UKBWriteError("FIELD_MISSING", "gap.missing_mechanism is required")
    if kind not in GAP_KINDS:
        raise UKBWriteError("FIELD_ENUM", f"gap.gap_kind must be one of {GAP_KINDS}, got {kind!r}")
    topic_slug = str(payload.get("topic_slug") or "").strip()
    if not topic_slug:
        topic_slug = slugify(title)
    return {
        "domain": domain, "title": title, "goal": goal,
        "missing_mechanism": missing, "gap_kind": kind,
        "topic_slug": slugify(topic_slug),
        "mechanism_anchor": canonical_anchor(payload.get("mechanism_anchor") or ""),
    }


def _gap_blob(row) -> str:
    tried = _json_load(row["tried_and_observed_json"], [])
    return " ".join([row["topic_slug"] or "", row["title"] or "",
                     row["goal"] or "", row["missing_mechanism"] or "",
                     " ".join(str(x) for x in tried)])


def _match_open_gaps(con: sqlite3.Connection, domain: str, topic_slug: str, title: str,
                     text_blob: str, mechanism_anchor: str, gap_kind: str = ""):
    """跨措辞缺口匹配：精确 slug / 同锚点+交集>=1 / 概念簇+交集>=2 或重叠系数>=0.5。"""
    anchor = canonical_anchor(mechanism_anchor)
    rows = con.execute(
        """SELECT * FROM ukb_gap WHERE domain=? AND status IN ('open','partial')
           ORDER BY hit_count DESC, updated_at DESC""",
        (domain,),
    ).fetchall()
    if not rows:
        return None
    if gap_kind:
        rows = [r for r in rows if r["gap_kind"] == gap_kind]
        if not rows:
            return None
    slug = slugify(topic_slug) if topic_slug else ""
    if slug:
        for row in rows:
            if row["topic_slug"] == slug:
                return row
    wanted = concept_tokens(" ".join([topic_slug or "", title or "", text_blob or ""]), anchor)
    if anchor:
        for row in rows:
            row_anchor = canonical_anchor(row["mechanism_anchor"] or "")
            if row_anchor != anchor:
                continue
            if _mechanism_hits(wanted, concept_tokens(_gap_blob(row), row_anchor)):
                return row
    for row in rows:
        row_anchor = canonical_anchor(row["mechanism_anchor"] or "")
        if anchor and row_anchor and anchor != row_anchor:
            continue  # 不同非空锚点严禁合并
        other = concept_tokens(_gap_blob(row), row_anchor)
        inter = wanted & other
        if len(inter) < 2:
            continue
        if _mechanism_hits(wanted, other):
            return row
        if _concept_overlap(wanted, other) >= 0.5:
            return row
    return None


def upsert_gap(root: str | Path, payload: dict, *, submitter: str = "kaoyan:evolver") -> dict:
    """记录或合并知识缺口（同一本域未决缺口跨措辞自动合并并 hit_count += 1）。"""
    fields = _gap_required(payload)
    W.assert_clean_payload(payload, payload.get("forbidden_secrets"), where="gap")
    tried = [str(x) for x in (payload.get("tried_and_observed") or []) if str(x).strip()]
    locators = [str(x) for x in (payload.get("source_locators") or []) if str(x).strip()]
    db_path = resolve_db_path(root)
    con = open_ukb(db_path, readonly=False)
    try:
        ensure_growth_schema(con)
        con.execute("BEGIN IMMEDIATE")
        now = now_iso()
        row = _match_open_gaps(
            con, fields["domain"], fields["topic_slug"], fields["title"],
            " ".join([fields["goal"], fields["missing_mechanism"]]),
            fields["mechanism_anchor"], gap_kind=fields["gap_kind"],
        )
        if row is not None:
            old_tried = _json_load(row["tried_and_observed_json"], [])
            old_locs = _json_load(row["source_locators_json"], [])
            merged_tried = _dedupe([str(x) for x in old_tried] + tried)
            merged_locs = _dedupe([str(x) for x in old_locs] + locators)
            missing = fields["missing_mechanism"]
            old_missing = row["missing_mechanism"] or ""
            if old_missing and missing and missing not in old_missing:
                missing = old_missing + "；" + missing
            anchor = fields["mechanism_anchor"] or (row["mechanism_anchor"] or "")
            hit_count = int(row["hit_count"]) + 1
            con.execute(
                """UPDATE ukb_gap SET tried_and_observed_json=?, missing_mechanism=?,
                          mechanism_anchor=?, hit_count=?, source_locators_json=?, updated_at=?
                   WHERE gap_id=?""",
                (json.dumps(merged_tried, ensure_ascii=False), missing, anchor,
                 hit_count, json.dumps(merged_locs, ensure_ascii=False), now, row["gap_id"]),
            )
            gap_id, status, action = row["gap_id"], row["status"], "gap_updated"
            stored_slug = row["topic_slug"]
        else:
            gap_id = "g" + secrets.token_hex(9)
            hit_count, status, action = 1, "open", "gap_created"
            stored_slug = fields["topic_slug"]
            con.execute(
                """INSERT INTO ukb_gap(gap_id,topic_slug,domain,gap_kind,title,goal,
                          tried_and_observed_json,missing_mechanism,mechanism_anchor,hit_count,
                          status,resolved_by_entry_id,resolution_note,source_locators_json,
                          created_at,updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (gap_id, fields["topic_slug"], fields["domain"], fields["gap_kind"],
                 fields["title"], fields["goal"],
                 json.dumps(tried, ensure_ascii=False), fields["missing_mechanism"],
                 fields["mechanism_anchor"], 1, "open", None, "",
                 json.dumps(locators, ensure_ascii=False), now, now),
            )
        W.append_audit(con, submitter, "gap." + action, "gap", gap_id,
                       {"domain": fields["domain"], "topic_slug": fields["topic_slug"],
                        "gap_kind": fields["gap_kind"], "hit_count": hit_count})
        con.execute("COMMIT")
        return {"ok": True, "action": action, "gap_id": gap_id,
                "hit_count": hit_count, "status": status,
                "topic_slug": stored_slug, "domain": fields["domain"]}
    except Exception:
        try:
            con.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    finally:
        con.close()


def resolve_gap(root: str | Path, *, gap_id: str = "", domain: str = "",
                topic_slug: str = "", resolving_entry_id: str,
                resolution_note: str = "", partial: bool = False,
                actor: str = "kaoyan:evolver") -> dict:
    """关闭（或部分推进）盲区缺口，记录填补它的条目。"""
    if not resolving_entry_id:
        raise UKBWriteError("FIELD_MISSING", "resolving_entry_id is required")
    db_path = resolve_db_path(root)
    con = open_ukb(db_path, readonly=False)
    try:
        ensure_growth_schema(con)
        con.execute("BEGIN IMMEDIATE")
        now = now_iso()
        new_status = "partial" if partial else "resolved"
        rows = []
        if gap_id:
            row = con.execute("SELECT * FROM ukb_gap WHERE gap_id=?", (gap_id,)).fetchone()
            if row is None:
                raise UKBWriteError("GAP_NOT_FOUND", f"gap {gap_id!r} not found")
            rows = [row]
        else:
            if not domain or not topic_slug:
                raise UKBWriteError("FIELD_MISSING", "gap_id or domain+topic_slug is required")
            rows = con.execute(
                "SELECT * FROM ukb_gap WHERE domain=? AND topic_slug=? AND status IN ('open','partial')",
                (domain, slugify(topic_slug)),
            ).fetchall()
        ids = []
        for row in rows:
            if row["status"] == "resolved":
                continue
            con.execute(
                """UPDATE ukb_gap SET status=?, resolved_by_entry_id=?, resolution_note=?, updated_at=?
                   WHERE gap_id=?""",
                (new_status, resolving_entry_id, resolution_note, now, row["gap_id"]),
            )
            W.append_audit(con, actor, "gap.resolved", "gap", row["gap_id"],
                           {"resolved_by_entry_id": resolving_entry_id, "status": new_status})
            ids.append(row["gap_id"])
        con.execute("COMMIT")
        return {"ok": True, "resolved_gap_ids": ids, "status": new_status,
                "resolving_entry_id": resolving_entry_id}
    except Exception:
        try:
            con.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    finally:
        con.close()


# ------------------------------------------------------------------ topic state
def _ensure_state_row(con: sqlite3.Connection, entry_id: str, *, topic_slug: str,
                      domain: str, pillar: str, mechanism_anchor: str, now: str) -> sqlite3.Row:
    row = con.execute("SELECT * FROM ukb_topic_state WHERE entry_id=?", (entry_id,)).fetchone()
    if row is not None:
        return row
    con.execute(
        """INSERT INTO ukb_topic_state(entry_id,topic_slug,domain,pillar,mechanism_anchor,
               superseded_by,verified_tasks_json,helped_count,boundary_miss_count,
               recent_outcomes_json,needs_boundary_split,updated_at)
           VALUES (?,?,?,?,?,NULL,'[]',0,0,'[]',0,?)""",
        (entry_id, topic_slug, domain, pillar, mechanism_anchor, now),
    )
    return con.execute("SELECT * FROM ukb_topic_state WHERE entry_id=?", (entry_id,)).fetchone()


def _load_entry(con: sqlite3.Connection, entry_id: str):
    return con.execute(
        """SELECT e.*, er.title, er.fields_json, er.rev_no
           FROM entry e JOIN entry_revision er ON er.rev_id = e.head_rev
           WHERE e.entry_id=?""",
        (entry_id,),
    ).fetchone()


def _find_topic_card(con: sqlite3.Connection, domain: str, topic_slug: str,
                     pillar: str, *, mechanism_anchor: str = ""):
    if mechanism_anchor:
        row = con.execute(
            """SELECT ts.*, e.type_id, e.status FROM ukb_topic_state ts
               JOIN entry e ON e.entry_id = ts.entry_id
               WHERE ts.domain=? AND ts.mechanism_anchor=? AND e.status NOT IN ('revoked','rejected','deprecated')
               ORDER BY ts.updated_at DESC LIMIT 1""",
            (domain, mechanism_anchor),
        ).fetchone()
        if row:
            return row
    rows = con.execute(
        """SELECT ts.*, e.type_id, e.status FROM ukb_topic_state ts
           JOIN entry e ON e.entry_id = ts.entry_id
           WHERE ts.domain=? AND ts.topic_slug=? AND e.status NOT IN ('revoked','rejected','deprecated')
           ORDER BY (ts.pillar=?) DESC, ts.updated_at DESC LIMIT 1""",
        (domain, slugify(topic_slug), pillar),
    ).fetchone()
    return rows


def _update_state_verified(con: sqlite3.Connection, entry_id: str, task_ref: str,
                           outcome: str = "helpful", now: str | None = None):
    now = now or now_iso()
    row = con.execute("SELECT * FROM ukb_topic_state WHERE entry_id=?", (entry_id,)).fetchone()
    if row is None:
        return {"verified_tasks_count": 0}
    tasks = _json_load(row["verified_tasks_json"], [])
    if task_ref and task_ref not in tasks:
        tasks.append(task_ref)
    outcomes = _json_load(row["recent_outcomes_json"], [])
    outcomes.append({"task_ref": task_ref, "outcome": outcome, "ts": now})
    outcomes = outcomes[-20:]
    con.execute(
        """UPDATE ukb_topic_state SET verified_tasks_json=?, helped_count=helped_count+1,
               recent_outcomes_json=?, updated_at=? WHERE entry_id=?""",
        (json.dumps(tasks, ensure_ascii=False), json.dumps(outcomes, ensure_ascii=False), now, entry_id),
    )
    return {"verified_tasks_count": len(tasks)}


def _auto_resolve_gaps(con: sqlite3.Connection, *, domain: str, topic_slug: str,
                       title: str, new_entry_id: str, mechanism_anchor: str,
                       actor: str, now: str) -> list[str]:
    rows = con.execute(
        "SELECT * FROM ukb_gap WHERE domain=? AND status IN ('open','partial')", (domain,)
    ).fetchall()
    resolved = []
    wanted_text = " ".join([topic_slug, title])
    wanted_tokens = concept_tokens(wanted_text, mechanism_anchor)
    for row in rows:
        row_anchor = canonical_anchor(row["mechanism_anchor"] or "")
        match = row["topic_slug"] == slugify(topic_slug)
        if not match and mechanism_anchor and row_anchor == mechanism_anchor:
            match = True
        if not match:
            other = concept_tokens(_gap_blob(row), row_anchor)
            inter = wanted_tokens & other
            if len(inter) >= 2 and (_mechanism_hits(wanted_tokens, other) or _concept_overlap(wanted_tokens, other) >= 0.5):
                match = True
        if match and not (mechanism_anchor and row_anchor and mechanism_anchor != row_anchor):
            con.execute(
                """UPDATE ukb_gap SET status='resolved', resolved_by_entry_id=?,
                       resolution_note=?, updated_at=? WHERE gap_id=?""",
                (new_entry_id, "由新沉淀知识卡自动填坑", now, row["gap_id"]),
            )
            W.append_audit(con, actor, "gap.resolved", "gap", row["gap_id"],
                           {"resolved_by_entry_id": new_entry_id, "auto": True})
            resolved.append(row["gap_id"])
    return resolved


def evolve_knowledge(root: str | Path, payload: dict, *, submitter: str = "kaoyan:evolver",
                     channel: str = "mcp") -> dict:
    """检索优先的生长写入：验证既有 / 融卡 / 边界分化 / 新建主题卡 + 自动填坑。"""
    if not isinstance(payload, dict):
        raise UKBWriteError("PAYLOAD_INVALID", "payload must be an object")
    W.assert_clean_payload(payload, payload.get("forbidden_secrets"), where="evolution")
    pillar = str(payload.get("pillar") or "").strip()
    domain = str(payload.get("domain") or "").strip()
    if not domain:
        raise UKBWriteError("FIELD_MISSING", "payload.domain is required")
    topic_slug = slugify(payload.get("topic_slug") or payload.get("title") or "")
    if not topic_slug:
        raise UKBWriteError("FIELD_MISSING", "payload.topic_slug is required")
    if pillar == "gap":
        gap_payload = dict(payload)
        gap_payload.setdefault("topic_slug", topic_slug)
        out = upsert_gap(root, gap_payload, submitter=submitter)
        out["evolution_action"] = "gap_recorded"
        return out
    if not pillar:
        entry_guess = payload.get("entry_payload") if isinstance(payload.get("entry_payload"), dict) else payload
        pillar = _pillar_for_type(str(entry_guess.get("type_id") or ""))
    if pillar not in PILLARS:
        raise UKBWriteError("FIELD_ENUM", f"payload.pillar must be one of {PILLARS + ('gap',)}")

    cognitive_gain = str(payload.get("cognitive_gain") or "new_method_or_insight").strip()
    if cognitive_gain not in COGNITIVE_GAINS:
        raise UKBWriteError("FIELD_ENUM", f"cognitive_gain must be one of {COGNITIVE_GAINS}")
    anchor = canonical_anchor(payload.get("mechanism_anchor") or "")
    anchors = _lex()["anchors"]
    if anchor and anchor not in anchors:
        raise UKBWriteError("MECHANISM_ANCHOR_INVALID",
                            f"mechanism_anchor {anchor!r} is not in the controlled dictionary")
    task_ref = str(payload.get("task_ref") or "").strip()
    db_path = resolve_db_path(root)
    con = open_ukb(db_path, readonly=False)
    try:
        ensure_growth_schema(con)
        con.execute("BEGIN IMMEDIATE")
        now = now_iso()

        # ---- Path A: 只验证既有主题卡，不新建/修改卡片 ----
        if cognitive_gain == "none":
            target = str(payload.get("target_entry_id") or "").strip()
            card = None
            if target:
                row = _load_entry(con, target)
                if row is None:
                    raise UKBWriteError("ENTRY_NOT_FOUND", f"entry {target!r} missing")
                card = {"entry_id": target, "type_id": row["type_id"], "status": row["status"]}
            else:
                card = _find_topic_card(con, domain, topic_slug, pillar, mechanism_anchor=anchor)
            if card is None:
                con.execute("COMMIT")
                return {"ok": False, "evolution_action": "no_target_card",
                        "message": "cognitive_gain='none' needs an existing topic card",
                        "topic_slug": topic_slug, "domain": domain}
            entry_id = card["entry_id"]
            _ensure_state_row(con, entry_id, topic_slug=topic_slug, domain=domain,
                              pillar=pillar, mechanism_anchor=anchor, now=now)
            stats = _update_state_verified(con, entry_id, task_ref or f"verify:{now}")
            W.append_audit(con, submitter, "knowledge.verified_existing", "entry", entry_id,
                           {"topic_slug": topic_slug, "task_ref": task_ref})
            con.execute("COMMIT")
            return {"ok": True, "evolution_action": "verified_existing",
                    "entry_id": entry_id, "type_id": card["type_id"],
                    "topic_slug": topic_slug, "domain": domain, "pillar": pillar,
                    "verified_tasks_count": stats["verified_tasks_count"],
                    "resolved_gaps": []}

        entry = dict(payload["entry_payload"]) if isinstance(payload.get("entry_payload"), dict) else dict(payload)
        type_id = str(entry.get("type_id") or "").strip()
        title = str(entry.get("title") or "").strip()
        if not type_id:
            raise UKBWriteError("FIELD_MISSING", "entry_payload.type_id is required")
        if not title:
            raise UKBWriteError("FIELD_MISSING", "entry_payload.title is required")
        card = _find_topic_card(con, domain, topic_slug, pillar, mechanism_anchor=anchor)
        card_entry_id = card["entry_id"] if card else None
        con.execute("COMMIT")
    except Exception:
        try:
            con.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    finally:
        con.close()

    boundary_conflict = bool(payload.get("boundary_conflict"))
    relation_specs = []
    write_payload = dict(entry)
    write_payload.setdefault("tags", [])
    tags = list(write_payload.get("tags") or [])
    if not any((t.get("facet") if isinstance(t, dict) else str(t).split(":")[0]) == "domain" for t in tags):
        tags.append({"facet": "domain", "tag": domain})
    if not any((t.get("facet") if isinstance(t, dict) else str(t).split(":")[0]) == "topic" for t in tags):
        tags.append({"facet": "topic", "tag": topic_slug})
    write_payload["tags"] = tags
    if "conditions" not in write_payload and payload.get("conditions"):
        write_payload["conditions"] = payload.get("conditions")

    if card_entry_id and (boundary_conflict or cognitive_gain == "boundary_or_pitfall"):
        evolution_action = "differentiated_boundary"
        relation_specs.append({
            "rel_id": "contradicts" if boundary_conflict else "refines",
            "target_entry_id": card_entry_id,
        })
    elif card_entry_id:
        evolution_action = "merged_into_topic_card"
        write_payload["target_entry_id"] = card_entry_id
    else:
        evolution_action = "created_topic_card"

    if relation_specs:
        write_payload["relations"] = list(write_payload.get("relations") or []) + relation_specs

    requested_status = str(payload.get("status") or entry.get("status") or "trial").strip()
    if requested_status not in W.WRITABLE_STATUSES:
        raise UKBWriteError("INVALID_STATUS",
                            f"evolution status must be one of {W.WRITABLE_STATUSES}, got {requested_status!r}")
    result = W.commit_entry(root, write_payload, status=requested_status,
                            submitter=submitter, channel=channel)
    entry_id = result["entry_id"]

    con = open_ukb(db_path, readonly=False)
    try:
        con.execute("BEGIN IMMEDIATE")
        now = now_iso()
        _ensure_state_row(con, entry_id, topic_slug=topic_slug, domain=domain,
                          pillar=pillar, mechanism_anchor=anchor, now=now)
        resolved_gaps: list[str] = []
        if result["action"] != "queued_for_active_review":
            resolved_gaps = _auto_resolve_gaps(
                con, domain=domain, topic_slug=topic_slug, title=title,
                new_entry_id=entry_id, mechanism_anchor=anchor, actor=submitter, now=now,
            )
        W.append_audit(con, submitter, "knowledge." + evolution_action, "entry", entry_id,
                       {"topic_slug": topic_slug, "domain": domain, "pillar": pillar,
                        "mechanism_anchor": anchor, "resolved_gaps": resolved_gaps})
        con.execute("COMMIT")
        state = con.execute("SELECT * FROM ukb_topic_state WHERE entry_id=?", (entry_id,)).fetchone()
    except Exception:
        try:
            con.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    finally:
        con.close()

    return {
        "ok": True, "evolution_action": evolution_action,
        "entry_id": entry_id, "type_id": result["type_id"],
        "topic_slug": topic_slug, "domain": domain, "pillar": pillar,
        "status": result["status"], "rev_no": result["rev_no"],
        "protected_active": result.get("protected_active", False),
        "verified_tasks_count": len(_json_load(state["verified_tasks_json"], [])) if state else 0,
        "resolved_gaps": resolved_gaps,
    }


# ------------------------------------------------------------------ 5A trial validation
def validate_trial_round(root: str | Path, *, entry_id: str, round_ref: str,
                         outcome: str = "pass", reviewer: str = "ai:validator",
                         note: str = "") -> dict:
    """5A 3 轮验证晋升：满轮自动 active（ai_auto_approved），任一轮 fail 即 revoked。"""
    if outcome not in ("pass", "fail"):
        raise UKBWriteError("FIELD_ENUM", "outcome must be 'pass' or 'fail'")
    if not round_ref.strip():
        raise UKBWriteError("FIELD_MISSING", "round_ref is required")
    thresholds = load_advisory_thresholds().get("ukb_evolution", {})
    required_rounds = int(thresholds.get("trial_validation_rounds", 3))
    db_path = resolve_db_path(root)
    con = open_ukb(db_path, readonly=False)
    try:
        ensure_growth_schema(con)
        con.execute("BEGIN IMMEDIATE")
        now = now_iso()
        entry = con.execute("SELECT * FROM entry WHERE entry_id=?", (entry_id,)).fetchone()
        if entry is None:
            raise UKBWriteError("ENTRY_NOT_FOUND", f"entry {entry_id!r} not found")
        if entry["status"] != "trial":
            raise UKBWriteError("NOT_TRIAL", f"entry {entry_id} status is {entry['status']}, not trial")
        rev = con.execute(
            "SELECT title FROM entry_revision WHERE rev_id=?", (entry["head_rev"],)
        ).fetchone()
        title = rev["title"] if rev else ""
        domain_rows = con.execute(
            """SELECT t.slug FROM entry_tag et JOIN tag t ON t.tag_id = et.tag_id
               WHERE et.entry_id=? AND t.facet_id='domain'""", (entry_id,)
        ).fetchall()
        domain = domain_rows[0]["slug"] if domain_rows else ""
        state = _ensure_state_row(
            con, entry_id, topic_slug=slugify(title), domain=domain,
            pillar=_pillar_for_type(entry["type_id"]), mechanism_anchor="", now=now,
        )
        verified = _json_load(state["verified_tasks_json"], [])
        outcomes = _json_load(state["recent_outcomes_json"], [])

        if outcome == "fail":
            outcomes.append({"round_ref": round_ref, "outcome": "fail",
                             "reviewer": reviewer, "note": note, "ts": now})
            con.execute(
                """UPDATE ukb_topic_state SET recent_outcomes_json=?, updated_at=? WHERE entry_id=?""",
                (json.dumps(outcomes, ensure_ascii=False), now, entry_id),
            )
            con.execute(
                "UPDATE entry SET status='revoked', status_note=?, updated_at=? WHERE entry_id=?",
                ("trial_validation_failed", now, entry_id),
            )
            W.append_audit(con, reviewer, "entry.trial_round_failed", "entry", entry_id,
                           {"round_ref": round_ref, "outcome": "fail", "note": note})
            con.execute("COMMIT")
            return {"ok": True, "entry_id": entry_id, "status": "revoked",
                    "action": "revoked", "verified_rounds": len(verified),
                    "required_rounds": required_rounds, "promoted": False,
                    "round_ref": round_ref, "outcome": "fail"}

        if round_ref not in verified:
            verified.append(round_ref)
            outcomes.append({"round_ref": round_ref, "outcome": "pass",
                             "reviewer": reviewer, "note": note, "ts": now})
        count = len(verified)
        promoted = count >= required_rounds
        new_status = "active" if promoted else "trial"
        con.execute(
            """UPDATE ukb_topic_state SET verified_tasks_json=?, recent_outcomes_json=?, updated_at=?
               WHERE entry_id=?""",
            (json.dumps(verified, ensure_ascii=False), json.dumps(outcomes[-30:], ensure_ascii=False),
             now, entry_id),
        )
        if promoted:
            con.execute(
                "UPDATE entry SET status='active', status_note='ai_auto_approved', updated_at=? WHERE entry_id=?",
                (now, entry_id),
            )
            tag_id = W._ensure_tag(con, reviewer, "consumer", "ai-auto-approved")
            con.execute(
                """INSERT OR REPLACE INTO entry_tag(entry_id,tag_id,state,origin,reason,decided_by,updated_at)
                   VALUES (?,?,'confirmed','plugin','ai_auto_approved',?,?)""",
                (entry_id, tag_id, reviewer, now),
            )
            action = "promoted_active"
        else:
            action = "round_recorded"
        W.append_audit(con, reviewer, "entry.trial_validation_round", "entry", entry_id,
                       {"round_ref": round_ref, "outcome": "pass", "verified_rounds": count,
                        "required_rounds": required_rounds, "status": new_status})
        con.execute("COMMIT")
        return {"ok": True, "entry_id": entry_id, "status": new_status,
                "action": action, "verified_rounds": count,
                "required_rounds": required_rounds, "promoted": promoted,
                "round_ref": round_ref, "outcome": "pass", "provenance": "ai_auto_approved" if promoted else "ai_trial"}
    except Exception:
        try:
            con.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    finally:
        con.close()


# ------------------------------------------------------------------ L3 bridges
def _anchor_spec(anchor: str) -> dict:
    return _lex()["anchors"].get(anchor) or {}


def _ensure_bridge(con: sqlite3.Connection, anchor: str, bridge_spec: dict | None, now: str) -> str:
    row = con.execute("SELECT bridge_id FROM ukb_bridge WHERE mechanism_anchor=?", (anchor,)).fetchone()
    if row:
        return row["bridge_id"]
    spec = dict(_anchor_spec(anchor))
    if bridge_spec:
        spec.update(bridge_spec)
    if not spec:
        raise UKBWriteError("MECHANISM_ANCHOR_INVALID",
                            f"mechanism_anchor {anchor!r} is not in the controlled dictionary")
    bridge_id = "br_" + secrets.token_hex(8)
    con.execute(
        """INSERT INTO ukb_bridge(bridge_id,substrate,mechanism_anchor,title,abstract_principle,
               role_slots_json,invariant_or_recipe,disqualifier,domains_json,status,created_at,updated_at)
           VALUES (?,?,?,?,?,?,?,?,'[]','candidate',?,?)""",
        (bridge_id, spec.get("substrate", "cognitive"), anchor,
         spec.get("title", anchor), spec.get("abstract_principle", ""),
         json.dumps(spec.get("role_slots", {}), ensure_ascii=False),
         spec.get("invariant_or_recipe", ""), spec.get("disqualifier", ""), now, now),
    )
    return bridge_id


def register_bridge_binding(root: str | Path, *, mechanism_anchor: str, spoke_domain: str,
                            ref_id: str, spoke_kind: str = "ukb_entry",
                            pillar: str = "method", title: str,
                            slot_mapping: dict | None = None, summary_hint: str = "",
                            locator: str = "", bridge_spec: dict | None = None,
                            actor: str = "kaoyan:evolver") -> dict:
    """注册 L3 桥的一个域节点；≥2 个不同 spoke_domain 自动从 candidate 点火为 active。"""
    anchor = canonical_anchor(mechanism_anchor)
    if spoke_kind not in SPOKE_KINDS:
        raise UKBWriteError("FIELD_ENUM", f"spoke_kind must be one of {SPOKE_KINDS}")
    if not spoke_domain.strip() or not ref_id.strip() or not title.strip():
        raise UKBWriteError("FIELD_MISSING", "spoke_domain, ref_id and title are required")
    db_path = resolve_db_path(root)
    con = open_ukb(db_path, readonly=False)
    try:
        ensure_growth_schema(con)
        con.execute("BEGIN IMMEDIATE")
        now = now_iso()
        bridge_id = _ensure_bridge(con, anchor, bridge_spec, now)
        con.execute(
            """INSERT INTO ukb_bridge_binding(bridge_id,spoke_domain,ref_id,spoke_kind,pillar,title,
                   slot_mapping_json,summary_hint,locator,created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(bridge_id,spoke_domain,ref_id) DO UPDATE SET
                   pillar=excluded.pillar, title=excluded.title,
                   slot_mapping_json=excluded.slot_mapping_json,
                   summary_hint=excluded.summary_hint, locator=excluded.locator""",
            (bridge_id, spoke_domain.strip(), ref_id.strip(), spoke_kind, pillar or "method",
             title.strip(), json.dumps(slot_mapping or {}, ensure_ascii=False),
             summary_hint or "", locator or "", now),
        )
        domains = [r["spoke_domain"] for r in con.execute(
            "SELECT DISTINCT spoke_domain FROM ukb_bridge_binding WHERE bridge_id=? ORDER BY spoke_domain",
            (bridge_id,),
        )]
        status = "active" if len(domains) >= 2 else "candidate"
        con.execute(
            "UPDATE ukb_bridge SET domains_json=?, status=?, updated_at=? WHERE bridge_id=?",
            (json.dumps(domains, ensure_ascii=False), status, now, bridge_id),
        )
        W.append_audit(con, actor, "bridge.binding", "bridge", bridge_id,
                       {"mechanism_anchor": anchor, "spoke_domain": spoke_domain,
                        "ref_id": ref_id, "status": status})
        con.execute("COMMIT")
        return {"ok": True, "bridge_id": bridge_id, "mechanism_anchor": anchor,
                "status": status, "spoke_domains": domains, "ignited": status == "active"}
    except Exception:
        try:
            con.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    finally:
        con.close()


def _term_hits(low: str, term: str) -> bool:
    t = term.strip().lower()
    if not t:
        return False
    if _CJK_RE.search(t):
        return t in low
    return re.search(r"(?<![a-z0-9_])" + re.escape(t) + r"(?![a-z0-9_])", low) is not None


def _bridge_trigger_terms(anchor: str) -> list[str]:
    spec = _anchor_spec(anchor)
    terms = list(spec.get("triggers") or []) + list(spec.get("keywords") or [])
    seen, out = set(), []
    for t in terms:
        s = str(t).strip()
        if s and s.lower() not in seen:
            seen.add(s.lower())
            out.append(s)
    return out


def _bridge_relevance(query: str, anchor: str, q_concepts: set[str]) -> tuple[float, int]:
    """高区分度桥相关度：整词触发词命中 + 概念簇；无显式锚点时须 hits>=1 且 score>=4.0。"""
    low = (query or "").lower()
    score, hits = 0.0, 0
    for term in _bridge_trigger_terms(anchor):
        t = term.strip().lower()
        if len(t) < 2:
            continue
        if not _term_hits(low, t):
            continue
        if _CJK_RE.search(t):
            score += 3.0 + min(len(t), 6) * 0.5
        else:
            score += 3.0 + min(len(t), 10) * 0.3
        hits += 1
    # 概念簇命中（只认受控 @ 概念簇，不做裸子串）
    for fam in q_concepts:
        if not fam.startswith("@"):
            continue
        if fam in concept_tokens(" ".join(_bridge_trigger_terms(anchor)), anchor):
            score += 1.5
    return score, hits


def consult_bridges(root: str | Path | sqlite3.Connection, query: str, *,
                    domain: str = "", mode: str = "plan", mechanism_anchor: str = "",
                    card_count: int = 0) -> list[dict]:
    """L3 跨域原理桥咨询（零误触门禁：无显式锚点必须命中高区分度触发词且分数达标）。"""
    anchor = canonical_anchor(mechanism_anchor)
    own_con = not isinstance(root, sqlite3.Connection)
    con = open_ukb(resolve_db_path(root), readonly=False) if own_con else root
    try:
        try:
            rows = con.execute(
                "SELECT * FROM ukb_bridge WHERE status='active' ORDER BY mechanism_anchor"
            ).fetchall()
        except sqlite3.Error:
            return []
        if not rows:
            return []
        triggered_by_anchor = bool(anchor)
        need_bridge = triggered_by_anchor or card_count < 2 or mode == "rescue"
        if not need_bridge:
            return []
        q_concepts = concept_tokens(query or "", anchor)
        ranked: list[tuple[float, Any]] = []
        for row in rows:
            if anchor:
                if canonical_anchor(row["mechanism_anchor"]) != anchor:
                    continue
                ranked.append((float("inf"), row))
                continue
            score, hits = _bridge_relevance(query, row["mechanism_anchor"], q_concepts)
            if hits < 1 or score < 4.0:
                continue
            ranked.append((score, row))
        if not ranked:
            return []
        ranked.sort(key=lambda item: (-item[0], item[1]["mechanism_anchor"]))
        out: list[dict] = []
        for _score, row in ranked[:2]:
            bindings = con.execute(
                """SELECT spoke_domain,pillar,title,slot_mapping_json,summary_hint,locator
                   FROM ukb_bridge_binding WHERE bridge_id=? ORDER BY spoke_domain, ref_id""",
                (row["bridge_id"],),
            ).fetchall()
            peers = []
            for b in bindings:
                if domain and b["spoke_domain"] == domain:
                    continue
                peers.append({
                    "spoke_domain": b["spoke_domain"], "pillar": b["pillar"],
                    "title": b["title"],
                    "slot_mapping": _json_load(b["slot_mapping_json"], {}),
                    "summary_hint": b["summary_hint"],
                })
                if len(peers) >= 4:
                    break
            out.append({
                "bridge_id": row["bridge_id"], "substrate": row["substrate"],
                "mechanism_anchor": row["mechanism_anchor"], "title": row["title"],
                "abstract_principle": row["abstract_principle"],
                "role_slots": _json_load(row["role_slots_json"], {}),
                "invariant_or_recipe": row["invariant_or_recipe"],
                "disqualifier": row["disqualifier"],
                "domains": _json_load(row["domains_json"], []),
                "peer_examples": peers,
                "requires_local_domain_translation": True,
            })
            if len(out) >= 2:
                break
        return out
    finally:
        if own_con:
            con.close()


def list_gaps(root: str | Path, *, domain: str = "", status: str = "") -> list[dict]:
    con = open_ukb(resolve_db_path(root), readonly=False)
    try:
        sql = "SELECT * FROM ukb_gap WHERE 1=1"
        params: list[Any] = []
        if domain:
            sql += " AND domain=?"
            params.append(domain)
        if status:
            sql += " AND status=?"
            params.append(status)
        sql += " ORDER BY CASE status WHEN 'open' THEN 0 WHEN 'partial' THEN 1 ELSE 2 END, hit_count DESC, updated_at DESC"
        rows = con.execute(sql, params).fetchall()
        return [{
            "gap_id": r["gap_id"], "topic_slug": r["topic_slug"], "domain": r["domain"],
            "gap_kind": r["gap_kind"], "title": r["title"], "goal": r["goal"],
            "tried_and_observed": _json_load(r["tried_and_observed_json"], []),
            "missing_mechanism": r["missing_mechanism"],
            "mechanism_anchor": r["mechanism_anchor"], "hit_count": r["hit_count"],
            "status": r["status"], "resolved_by_entry_id": r["resolved_by_entry_id"],
            "resolution_note": r["resolution_note"],
            "created_at": r["created_at"], "updated_at": r["updated_at"],
        } for r in rows]
    finally:
        con.close()
