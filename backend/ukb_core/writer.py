"""UKB v3.1 事务写入引擎（零第三方依赖、append-only、审计哈希链、密钥拦截）。"""
from __future__ import annotations

import hashlib
import json
import re
import secrets
import sqlite3
from pathlib import Path
from typing import Any

from backend.ukb_core.domain_pack import now_iso, open_ukb, resolve_db_path

WRITABLE_STATUSES = ("trial", "candidate", "quarantined")
VALID_CHANNELS = ("mcp", "cli", "webui", "import", "api")
VALID_SOURCE_ROLES = ("supports", "contradicts", "derived_from", "example")
VALID_CONDITION_OPS = ("eq", "ne", "lt", "le", "gt", "ge", "in", "range", "exists")
GENESIS_HASH = "0" * 64

_SECRET_PATTERNS = (
    re.compile(r"(?i)\bsk-[A-Za-z0-9_\-]{8,}\b"),
    re.compile(r"(?i)\bsk_(live|test)_[A-Za-z0-9]{8,}\b"),
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._\-]{8,}"),
    re.compile(r"(?i)(api[_-]?key|secret[_-]?key|access[_-]?token)\s*[:=]\s*['\"]?[A-Za-z0-9_\-]{12,}"),
)


class UKBWriteError(Exception):
    """事务写入错误：code 为机器可读错误码（如 INVALID_STATUS / BLIND_OR_SECRET_LEAK）。"""

    def __init__(self, code: str, detail: str = "", extra: dict | None = None):
        self.code = code
        self.detail = detail
        self.extra = extra or {}
        message = f"{code}: {detail}" if detail else code
        super().__init__(message)


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _canon(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _new_id(prefix: str, nbytes: int = 9) -> str:
    return prefix + secrets.token_hex(nbytes)


def _walk_strings(obj: Any):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for key, value in obj.items():
            if key == "forbidden_secrets":
                continue
            yield from _walk_strings(value)
    elif isinstance(obj, (list, tuple, set)):
        for item in obj:
            yield from _walk_strings(item)


def assert_clean_text(text: str, where: str = "") -> None:
    for pat in _SECRET_PATTERNS:
        if pat.search(text or ""):
            raise UKBWriteError("BLIND_OR_SECRET_LEAK", f"{where} contains an API-key/token shaped secret")


def assert_clean_payload(payload: Any, forbidden_secrets: list | None = None, where: str = "payload") -> None:
    blob = " ".join(_walk_strings(payload))
    assert_clean_text(blob, where=where)
    for literal in forbidden_secrets or []:
        if isinstance(literal, str) and literal and literal in blob:
            raise UKBWriteError("BLIND_OR_SECRET_LEAK", f"{where} contains a forbidden literal")


def append_audit(con: sqlite3.Connection, actor: str, action: str,
                 object_kind: str, object_id: str, detail: dict | None = None) -> str:
    """向 audit_log 追加一条记录，维持 SHA-256 哈希链连续性。"""
    last = con.execute("SELECT hash FROM audit_log ORDER BY seq DESC LIMIT 1").fetchone()
    prev_hash = last["hash"] if last and last["hash"] else GENESIS_HASH
    ts = now_iso()
    detail_json = _canon(detail or {})
    record = "|".join([prev_hash, ts, actor, action, object_kind, object_id, detail_json])
    digest = _sha256(record)
    con.execute(
        """INSERT INTO audit_log(ts, actor, action, object_kind, object_id, detail_json, prev_hash, hash)
           VALUES (?,?,?,?,?,?,?,?)""",
        (ts, actor, action, object_kind, object_id, detail_json, prev_hash, digest),
    )
    return digest


def verify_audit_chain(con: sqlite3.Connection) -> bool:
    """校验整条 audit_log 哈希链（测试与自检使用）。"""
    prev = GENESIS_HASH
    rows = con.execute("SELECT * FROM audit_log ORDER BY seq ASC").fetchall()
    for row in rows:
        record = "|".join([prev, row["ts"], row["actor"], row["action"],
                           row["object_kind"], row["object_id"], row["detail_json"]])
        if row["prev_hash"] != prev or _sha256(record) != row["hash"]:
            return False
        prev = row["hash"]
    return True


def _write_intake(con: sqlite3.Connection, *, channel: str, submitter: str, mode: str,
                  payload: dict, raw_state: str, target_entry_id: str | None = None,
                  result_entry_id: str | None = None, context: dict | None = None,
                  issues: list | None = None) -> str:
    intake_id = _new_id("in", 9)
    raw_json = _canon(payload)
    con.execute(
        """INSERT INTO intake(intake_id, received_at, channel, submitter, mode, context_json,
               raw_json, raw_hash, state, target_entry_id, result_entry_id, issues_json)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        (intake_id, now_iso(), channel, submitter, mode,
         _canon(context or {}), raw_json, _sha256(raw_json), raw_state,
         target_entry_id, result_entry_id,
         _canon(issues) if issues is not None else None),
    )
    return intake_id


def _ensure_source(con: sqlite3.Connection, submitter: str, spec: dict) -> str:
    if not isinstance(spec, dict):
        raise UKBWriteError("SOURCE_INVALID", "source must be an object")
    stype = str(spec.get("source_type_id") or "knowledge_entry").strip()
    st_row = con.execute("SELECT * FROM reg_source_type WHERE source_type_id=?", (stype,)).fetchone()
    if st_row is None:
        raise UKBWriteError("SOURCE_INVALID", f"unknown source_type_id {stype!r}")
    title = str(spec.get("title") or stype).strip()
    locator = str(spec.get("locator") or "").strip()
    if not locator:
        raise UKBWriteError("SOURCE_INVALID", "source.locator is required (非空出处)")
    existing = con.execute(
        "SELECT source_id FROM source WHERE source_type_id=? AND locator=?", (stype, locator)
    ).fetchone()
    if existing:
        return existing["source_id"]
    grade = spec.get("grade")
    grade = int(st_row["default_grade"]) if grade is None else int(grade)
    grade = max(0, min(9, grade))
    sid = _new_id("src", 8)
    con.execute(
        """INSERT INTO source(source_id, source_type_id, title, locator, grade, independence_key, added_at)
           VALUES (?,?,?,?,?,?,?)""",
        (sid, stype, title, locator, grade, spec.get("independence_key"), now_iso()),
    )
    return sid


def _ensure_tag(con: sqlite3.Connection, submitter: str, facet_id: str, slug: str,
                label: str | None = None) -> int:
    facet_id = facet_id.strip()
    slug = slug.strip()
    if con.execute("SELECT 1 FROM reg_facet WHERE facet_id=?", (facet_id,)).fetchone() is None:
        raise UKBWriteError("TAG_INVALID", f"unknown facet_id {facet_id!r}")
    row = con.execute("SELECT tag_id FROM tag WHERE facet_id=? AND slug=?", (facet_id, slug)).fetchone()
    if row:
        return int(row["tag_id"])
    nxt = con.execute("SELECT COALESCE(MAX(tag_id), 0) + 1 AS n FROM tag").fetchone()["n"]
    con.execute(
        """INSERT INTO tag(tag_id, facet_id, slug, label, description, parent_tag_id, status,
               merged_into, created_by, created_at)
           VALUES (?,?,?,?,?,NULL,'active',NULL,?,?)""",
        (int(nxt), facet_id, slug, label or slug, f"{facet_id}:{slug}", submitter, now_iso()),
    )
    return int(nxt)


def _find_by_entry_key(con: sqlite3.Connection, entry_key: str) -> str | None:
    row = con.execute(
        """SELECT es.rev_id, er.entry_id FROM source s
           JOIN entry_source es ON es.source_id = s.source_id
           JOIN entry_revision er ON er.rev_id = es.rev_id
           JOIN entry e ON e.entry_id = er.entry_id
           WHERE s.locator = ? AND es.locator_detail = 'entry_key'
           ORDER BY er.rev_no DESC LIMIT 1""",
        (f"entry_key:{entry_key}",),
    ).fetchone()
    if row:
        return row["entry_id"]
    return None


def _normalize_tag(tspec: Any) -> tuple[str, str]:
    if isinstance(tspec, str):
        if ":" in tspec:
            facet, slug = tspec.split(":", 1)
            return facet.strip(), slug.strip()
        return "topic", tspec.strip()
    if isinstance(tspec, dict):
        facet = str(tspec.get("facet") or tspec.get("facet_id") or "topic").strip()
        slug = str(tspec.get("tag") or tspec.get("slug") or "").strip()
        if not slug:
            raise UKBWriteError("TAG_INVALID", "tag slug is required")
        return facet, slug
    raise UKBWriteError("TAG_INVALID", "tag spec must be string or object")


def _fields_char_count(fields: Any) -> int:
    total = 0
    for s in _walk_strings(fields):
        total += len(s)
    return total


def validate_payload(con: sqlite3.Connection, payload: dict) -> dict:
    if not isinstance(payload, dict):
        raise UKBWriteError("PAYLOAD_INVALID", "payload must be an object")
    type_id = str(payload.get("type_id") or "").strip()
    if not type_id:
        raise UKBWriteError("FIELD_MISSING", "payload.type_id is required")
    if con.execute("SELECT 1 FROM reg_type WHERE type_id=?", (type_id,)).fetchone() is None:
        raise UKBWriteError("TYPE_INVALID", f"unknown type_id {type_id!r}")
    title = payload.get("title")
    if not isinstance(title, str) or not title.strip():
        raise UKBWriteError("FIELD_MISSING", "payload.title is required")
    fields = payload.get("fields")
    if fields is None:
        fields = {}
    if not isinstance(fields, dict):
        raise UKBWriteError("FIELD_INVALID", "payload.fields must be an object")
    return {"type_id": type_id, "title": title.strip(), "fields": fields}


def commit_entry(root: str | Path, payload: dict, *, status: str = "trial",
                 submitter: str = "kaoyan:evolver", channel: str = "mcp",
                 auto_rebuild: bool = False) -> dict:
    """事务写入入口：仅 trial/candidate/quarantined；命中 active 转 intake 待审。"""
    if status not in WRITABLE_STATUSES:
        raise UKBWriteError(
            "INVALID_STATUS",
            f"auto-write status must be one of {WRITABLE_STATUSES}, got {status!r}",
        )
    if channel not in VALID_CHANNELS:
        raise UKBWriteError("INVALID_CHANNEL", f"channel must be one of {VALID_CHANNELS}")
    if not isinstance(payload, dict):
        raise UKBWriteError("PAYLOAD_INVALID", "payload must be an object")
    assert_clean_payload(payload, payload.get("forbidden_secrets"), where="entry")

    db_path = resolve_db_path(root)
    if not db_path.is_file():
        raise UKBWriteError("KB_MISSING", f"database not found: {db_path}")
    con = open_ukb(db_path, readonly=False)
    try:
        con.execute("BEGIN IMMEDIATE")
        normalized = validate_payload(con, payload)
        type_id = normalized["type_id"]
        title = normalized["title"]
        fields = normalized["fields"]
        fields_json = _canon(fields)

        entry_key = payload.get("entry_key")
        if entry_key is not None:
            if not isinstance(entry_key, str) or not entry_key.strip():
                raise UKBWriteError("PAYLOAD_INVALID", "entry_key must be non-empty string")
            entry_key = entry_key.strip()
        target_entry_id = payload.get("target_entry_id")
        if target_entry_id is not None:
            if not isinstance(target_entry_id, str) or not target_entry_id.strip():
                raise UKBWriteError("PAYLOAD_INVALID", "target_entry_id must be non-empty string")
            target_entry_id = target_entry_id.strip()

        key_hit = _find_by_entry_key(con, entry_key) if entry_key else None
        if target_entry_id and key_hit and target_entry_id != key_hit:
            raise UKBWriteError("TARGET_CONFLICT", "target_entry_id and entry_key point at different entries")
        existing_id = target_entry_id or key_hit
        existing = None
        if existing_id:
            existing = con.execute("SELECT * FROM entry WHERE entry_id=?", (existing_id,)).fetchone()
            if existing is None:
                raise UKBWriteError("ENTRY_NOT_FOUND", f"entry {existing_id!r} does not exist")
        mode = payload.get("mode") or ("revise" if existing is not None else "new")

        # --- active 及非 trial 条目保护：不修改原 entry / entry_revision ---
        if existing is not None and existing["status"] != "trial":
            intake_id = _write_intake(
                con, channel=channel, submitter=submitter, mode=mode, payload=payload,
                raw_state="queued", target_entry_id=existing["entry_id"],
                context={"reason": "existing entry is not trial; revision requires review"},
            )
            action = "entry.active_protected" if existing["status"] == "active" else "entry.protected_status"
            append_audit(con, submitter, action, "entry", existing["entry_id"],
                         {"status": existing["status"], "entry_key": entry_key,
                          "intake_id": intake_id})
            con.execute("COMMIT")
            return {
                "ok": True, "action": "queued_for_active_review",
                "entry_id": existing["entry_id"], "intake_id": intake_id,
                "status": "queued", "protected_active": existing["status"] == "active",
                "protected_status": existing["status"],
            }

        type_row = con.execute("SELECT current_version FROM reg_type WHERE type_id=?", (type_id,)).fetchone()
        type_version = int(type_row["current_version"])
        now = now_iso()

        if existing is None:
            entry_id = payload.get("entry_id")
            if entry_id:
                entry_id = str(entry_id).strip()
                if not re.fullmatch(r"[A-Za-z0-9_\-]{3,80}", entry_id):
                    raise UKBWriteError("PAYLOAD_INVALID", "entry_id format invalid")
                if con.execute("SELECT 1 FROM entry WHERE entry_id=?", (entry_id,)).fetchone():
                    raise UKBWriteError("ENTRY_EXISTS", f"entry_id {entry_id!r} already exists")
            else:
                entry_id = _new_id("e", 9)
            con.execute(
                """INSERT INTO entry(entry_id,type_id,status,head_rev,status_note,created_by,created_at,updated_at)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (entry_id, type_id, status, None, payload.get("status_note"), submitter, now, now),
            )
            rev_no, parent_rev = 1, None
            action = "entry.created"
        else:
            entry_id = existing["entry_id"]
            if type_id != existing["type_id"]:
                raise UKBWriteError("TYPE_MISMATCH", f"cannot revise {existing['type_id']} as {type_id}")
            head = con.execute("SELECT rev_id, rev_no FROM entry_revision WHERE rev_id=?",
                               (existing["head_rev"],)).fetchone()
            if head is None:
                raise UKBWriteError("ENTRY_CORRUPT", f"entry {entry_id} has no head revision")
            rev_no = int(head["rev_no"]) + 1
            parent_rev = head["rev_id"]
            action = "entry.revised"

        rev_id = _new_id("r", 9)
        body_hash = _sha256(title + "\n" + fields_json)
        content_hash = _sha256(_canon({"title": title, "fields": fields, "type_id": type_id}))
        con.execute(
            """INSERT INTO entry_revision(rev_id,entry_id,rev_no,type_id,type_version,title,
                   fields_json,char_count,manifest_hash,body_hash,content_hash,parent_rev,
                   author,change_note,created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (rev_id, entry_id, rev_no, type_id, type_version, title, fields_json,
             _fields_char_count(fields), None, body_hash, content_hash, parent_rev,
             submitter, payload.get("change_note"), now),
        )
        con.execute("UPDATE entry SET head_rev=?, updated_at=? WHERE entry_id=?", (rev_id, now, entry_id))

        # --- 溯源 sources ---
        for i, s in enumerate(payload.get("sources") or []):
            if not isinstance(s, dict):
                raise UKBWriteError("SOURCE_INVALID", f"sources[{i}] must be an object")
            source_id = _ensure_source(con, submitter, s)
            role = s.get("role") or "supports"
            if role not in VALID_SOURCE_ROLES:
                raise UKBWriteError("SOURCE_INVALID", f"source role must be one of {VALID_SOURCE_ROLES}")
            con.execute(
                """INSERT OR REPLACE INTO entry_source(rev_id,source_id,role,locator_detail,excerpt)
                   VALUES (?,?,?,?,?)""",
                (rev_id, source_id, role, s.get("locator_detail"), s.get("excerpt")),
            )
        if entry_key:
            key_source_id = _ensure_source(con, submitter, {
                "source_type_id": "knowledge_entry",
                "title": f"entry_key:{entry_key}",
                "locator": f"entry_key:{entry_key}",
            })
            con.execute(
                """INSERT OR REPLACE INTO entry_source(rev_id,source_id,role,locator_detail,excerpt)
                   VALUES (?,?,'derived_from','entry_key',?)""",
                (rev_id, key_source_id, entry_key),
            )

        # --- 条件条件 ---
        for i, c in enumerate(payload.get("conditions") or []):
            if not isinstance(c, dict):
                raise UKBWriteError("CONDITION_INVALID", f"conditions[{i}] must be an object")
            key_id = c.get("key") or c.get("key_id")
            op = c.get("op") or "eq"
            if con.execute("SELECT 1 FROM reg_condition_key WHERE key_id=?", (key_id,)).fetchone() is None:
                raise UKBWriteError("CONDITION_INVALID", f"unknown condition key {key_id!r}")
            if op not in VALID_CONDITION_OPS:
                raise UKBWriteError("CONDITION_INVALID", f"bad condition op {op!r}")
            con.execute(
                """INSERT OR REPLACE INTO entry_condition(rev_id,key_id,op,value_json,unit,note)
                   VALUES (?,?,?,?,?,?)""",
                (rev_id, key_id, op, _canon(c.get("value")), c.get("unit"), c.get("note")),
            )

        # --- 标签 ---
        for tspec in payload.get("tags") or []:
            facet_id, slug = _normalize_tag(tspec)
            tag_id = _ensure_tag(con, submitter, facet_id, slug)
            con.execute(
                """INSERT OR REPLACE INTO entry_tag(entry_id,tag_id,state,origin,reason,decided_by,updated_at)
                   VALUES (?,?,'confirmed','plugin','ukb_writer auto-confirm',?,?)""",
                (entry_id, tag_id, submitter, now),
            )

        # --- 关系 ---
        for i, rel in enumerate(payload.get("relations") or []):
            if not isinstance(rel, dict):
                raise UKBWriteError("RELATION_INVALID", f"relations[{i}] must be an object")
            rel_id = rel.get("rel_id")
            target = rel.get("target_entry_id")
            if con.execute("SELECT 1 FROM reg_relation WHERE rel_id=?", (rel_id,)).fetchone() is None:
                raise UKBWriteError("RELATION_INVALID", f"unknown rel_id {rel_id!r}")
            if not target or con.execute("SELECT 1 FROM entry WHERE entry_id=?", (target,)).fetchone() is None:
                raise UKBWriteError("RELATION_INVALID", f"target {target!r} does not exist")
            if target == entry_id:
                raise UKBWriteError("RELATION_INVALID", "self-relations are forbidden")
            direction = rel.get("direction") or "out"
            src, dst = (entry_id, target) if direction == "out" else (target, entry_id)
            con.execute(
                """INSERT OR IGNORE INTO relation(src_entry,rel_id,dst_entry,note,task_id,created_at)
                   VALUES (?,?,?,?,NULL,?)""",
                (src, rel_id, dst, rel.get("note"), now),
            )

        intake_id = _write_intake(
            con, channel=channel, submitter=submitter, mode=mode, payload=payload,
            raw_state="committed", result_entry_id=entry_id,
            context={"type_id": type_id, "rev_no": rev_no},
        )
        append_audit(con, submitter, action, "entry", entry_id,
                     {"type_id": type_id, "status": status, "rev_no": rev_no,
                      "rev_id": rev_id, "title": title, "intake_id": intake_id})
        append_audit(con, submitter, "intake.committed", "intake", intake_id,
                     {"entry_id": entry_id, "rev_no": rev_no})
        con.execute("COMMIT")
        return {
            "ok": True, "action": "created" if existing is None else "revised",
            "entry_id": entry_id, "rev_id": rev_id, "rev_no": rev_no,
            "parent_rev": parent_rev, "intake_id": intake_id,
            "status": status if existing is None else existing["status"],
            "type_id": type_id, "protected_active": False,
        }
    except Exception:
        try:
            con.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    finally:
        con.close()


def promote_entry(root: str | Path, entry_id: str, *, status: str = "active",
                  actor: str = "admin:publisher", note: str = "") -> dict:
    """受信任发布流：人工/发布流程变更条目状态（自动写入不走此口）。"""
    allowed = ("active", "deprecated", "superseded", "revoked", "rejected", "trial")
    if status not in allowed:
        raise UKBWriteError("INVALID_STATUS", f"promote_entry status must be one of {allowed}")
    db_path = resolve_db_path(root)
    con = open_ukb(db_path, readonly=False)
    try:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT status FROM entry WHERE entry_id=?", (entry_id,)).fetchone()
        if row is None:
            raise UKBWriteError("ENTRY_NOT_FOUND", f"entry {entry_id!r} not found")
        old_status = row["status"]
        con.execute(
            "UPDATE entry SET status=?, status_note=COALESCE(NULLIF(?, ''), status_note), updated_at=? WHERE entry_id=?",
            (status, note, now_iso(), entry_id),
        )
        append_audit(con, actor, "entry.status_changed", "entry", entry_id,
                     {"from": old_status, "to": status, "note": note})
        con.execute("COMMIT")
        return {"ok": True, "entry_id": entry_id, "from_status": old_status,
                "status": status, "note": note}
    except Exception:
        try:
            con.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    finally:
        con.close()


def add_entry_tag(root: str | Path, entry_id: str, facet_id: str, slug: str, *,
                  actor: str = "kaoyan:user", reason: str = "") -> dict:
    """给条目补打 confirmed 标签（如 rule_state:pinned）。"""
    db_path = resolve_db_path(root)
    con = open_ukb(db_path, readonly=False)
    try:
        con.execute("BEGIN IMMEDIATE")
        if con.execute("SELECT 1 FROM entry WHERE entry_id=?", (entry_id,)).fetchone() is None:
            raise UKBWriteError("ENTRY_NOT_FOUND", f"entry {entry_id!r} not found")
        tag_id = _ensure_tag(con, actor, facet_id, slug)
        con.execute(
            """INSERT OR REPLACE INTO entry_tag(entry_id,tag_id,state,origin,reason,decided_by,updated_at)
               VALUES (?,?,'confirmed','human',?,?,?)""",
            (entry_id, tag_id, reason, actor, now_iso()),
        )
        append_audit(con, actor, "entry.tag_added", "entry", entry_id,
                     {"facet": facet_id, "slug": slug, "reason": reason})
        con.execute("COMMIT")
        return {"ok": True, "entry_id": entry_id, "facet": facet_id, "slug": slug, "tag_id": tag_id}
    except Exception:
        try:
            con.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    finally:
        con.close()


def remove_entry_tag(root: str | Path, entry_id: str, facet_id: str, slug: str, *,
                     actor: str = "kaoyan:user") -> dict:
    db_path = resolve_db_path(root)
    con = open_ukb(db_path, readonly=False)
    try:
        con.execute("BEGIN IMMEDIATE")
        con.execute(
            """DELETE FROM entry_tag WHERE entry_id=? AND tag_id IN
               (SELECT tag_id FROM tag WHERE facet_id=? AND slug=?)""",
            (entry_id, facet_id, slug),
        )
        append_audit(con, actor, "entry.tag_removed", "entry", entry_id,
                     {"facet": facet_id, "slug": slug})
        con.execute("COMMIT")
        return {"ok": True, "entry_id": entry_id, "facet": facet_id, "slug": slug}
    except Exception:
        try:
            con.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    finally:
        con.close()
