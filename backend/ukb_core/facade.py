"""KaoyanUkbFacade：Public（只读）+ Personal（读写）双实例联邦门面。"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from backend.settings import personal_ukb_db, public_ukb_db, get_data_root
from backend.ukb_core import growth as G
from backend.ukb_core import hierarchy as H
from backend.ukb_core import writer as W
from backend.ukb_core.domain_pack import (
    init_ukb_database,
    load_domain_pack,
    now_iso,
    open_ukb,
    resolve_db_path,
)
from backend.ukb_core.hierarchy import (
    ALL_CATEGORY_IDS,
    CategoryGuard,
    entry_exam_cycle,
    entry_matches_exam_cycle,
    load_entry_bundle,
)
from backend.ukb_core.writer import UKBWriteError

_MOCK_EXCLUDED_RE = {"memory", "syllabus"}


def _fields_text(fields: dict) -> str:
    parts: list[str] = []

    def walk(v):
        if isinstance(v, str):
            parts.append(v)
        elif isinstance(v, (list, tuple)):
            for x in v:
                walk(x)
        elif isinstance(v, dict):
            for x in v.values():
                walk(x)
    walk(fields)
    return " ".join(parts)


def _summary_of(fields: dict) -> str:
    for key in ("summary", "statement", "definition", "content", "fix", "goal",
                "answer", "result", "rationale", "excerpt"):
        val = fields.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()[:400]
    text = _fields_text(fields).strip()
    return text[:400]


class KaoyanUkbFacade:
    """并行检索公共库与个人库，写操作严格只落个人库。"""

    def __init__(self, data_root: str | Path | None = None, user_id: str = "u_demo",
                 current_exam_cycle: int = 2027, pack: dict | None = None,
                 base_preset: str = "normal_study", base_exclude: list[str] | None = None):
        self.data_root = Path(data_root) if data_root else get_data_root()
        self.user_id = user_id
        self.current_exam_cycle = int(current_exam_cycle)
        self.pack = pack or load_domain_pack()
        self.public_db = public_ukb_db(self.data_root)
        self.personal_db = personal_ukb_db(user_id, self.data_root)
        self._ensure_dbs()
        self.guard = CategoryGuard(self.pack, base_preset=base_preset, base_exclude=base_exclude)

    def _ensure_dbs(self) -> None:
        if not self.public_db.is_file():
            init_ukb_database(self.public_db, self.pack)
        if not self.personal_db.is_file():
            init_ukb_database(self.personal_db, self.pack)

    # ------------------------------------------------------------ connections
    def _open_public(self) -> sqlite3.Connection:
        return open_ukb(self.public_db, readonly=True)

    def _open_personal(self) -> sqlite3.Connection:
        return open_ukb(self.personal_db, readonly=False)

    def _collect_entries(self, con: sqlite3.Connection, scope: str, guard_res: H.GuardResolution,
                         exam_cycle: int | None) -> list[dict]:
        statuses = ["active"] + (["trial"] if guard_res.include_trial else [])
        placeholders = ",".join("?" for _ in statuses)
        rows = con.execute(
            f"SELECT entry_id FROM entry WHERE status IN ({placeholders}) ORDER BY entry_id",
            statuses,
        ).fetchall()
        out: list[dict] = []
        for r in rows:
            bundle = load_entry_bundle(con, r["entry_id"], pack=self.pack)
            if bundle is None:
                continue
            if bundle["category"] in guard_res.excluded_categories:
                continue
            if not entry_matches_exam_cycle(bundle["conditions"], exam_cycle):
                continue
            bundle["scope"] = scope
            bundle["found_in"] = scope
            bundle["exam_cycle"] = entry_exam_cycle(bundle["conditions"])
            out.append(bundle)
        return out

    @staticmethod
    def _tags_of(bundle: dict, facet: str) -> list[str]:
        return [t["slug"] for t in bundle.get("tags", []) if t.get("facet") == facet]

    @staticmethod
    def _score_bundle(bundle: dict, q_tokens: set[str], query: str) -> float:
        title = bundle.get("title", "")
        fields_text = _fields_text(bundle.get("fields", {}))
        tag_text = " ".join(t["slug"].replace("-", " ").replace("_", " ") for t in bundle.get("tags", []))
        hay = f"{title} {fields_text} {tag_text}".lower()
        hay_concepts = G.concept_tokens(hay)
        score = 0.0
        for tok in q_tokens:
            if tok.startswith("@anchor:"):
                continue
            if tok.startswith("@"):
                if tok in hay_concepts:
                    score += 3.0
            elif tok in hay:
                score += 1.0
        qlow = (query or "").strip().lower()
        if qlow and qlow in hay:
            score += 4.0
        if bundle.get("status") == "active":
            score += 0.2
        return score

    # ------------------------------------------------------------ read APIs
    def consult_topic(self, query: str, *, domain: str = "", mode: str = "plan",
                      blind_preset: str = "normal_study", extra_exclude: list[str] | None = None,
                      exam_cycle: int | None = None, mechanism_anchor: str = "",
                      include_open_gaps: bool = True) -> dict:
        guard_res = self.guard.effective(blind_preset, extra_exclude)
        cycle = self.current_exam_cycle if exam_cycle is None else int(exam_cycle)
        q_tokens = G.concept_tokens(query or "", mechanism_anchor)

        cards: list[dict] = []
        for scope, con in (("public", self._open_public()), ("personal", self._open_personal())):
            try:
                bundles = self._collect_entries(con, scope, guard_res, cycle)
            finally:
                con.close()
            for b in bundles:
                if domain:
                    b_domains = set(self._tags_of(b, "domain"))
                    if b_domains and domain not in b_domains:
                        continue
                score = self._score_bundle(b, q_tokens, query) if (query or "").strip() else 0.5
                if (query or "").strip() and score <= 0:
                    continue
                fields = b.get("fields", {})
                cards.append({
                    "entry_id": b["entry_id"], "scope": scope, "type_id": b["type_id"],
                    "status": b["status"], "title": b["title"], "category": b["category"],
                    "summary": _summary_of(fields), "fields": fields,
                    "domains": self._tags_of(b, "domain"), "topics": self._tags_of(b, "topic"),
                    "tags": b["tags"], "sources": b["sources"], "conditions": b["conditions"],
                    "exam_cycle": b["exam_cycle"],
                    "mechanism_anchor": str(fields.get("mechanism_anchor") or ""),
                    "maturity_tier": (
                        "authoritative" if b["status"] == "active" and any(s["grade"] >= 7 for s in b["sources"])
                        else ("established" if b["status"] == "active" else "trial")
                    ),
                    "score": round(score, 3),
                })
        cards.sort(key=lambda c: (-c["score"], 0 if c["status"] == "active" else 1, c["entry_id"]))
        cards = cards[:8]

        open_gaps: list[dict] = []
        bridges: list[dict] = []
        excluded = guard_res.excluded_categories
        hide_memory_like = bool(excluded & _MOCK_EXCLUDED_RE)
        pcon = self._open_personal()
        try:
            if include_open_gaps and not hide_memory_like:
                sql = "SELECT * FROM ukb_gap WHERE status IN ('open','partial')"
                params: list[Any] = []
                if domain:
                    sql += " AND domain=?"
                    params.append(domain)
                sql += " ORDER BY hit_count DESC, updated_at DESC LIMIT 12"
                rows = pcon.execute(sql, params).fetchall()
                open_gaps = [{
                    "gap_id": r["gap_id"], "topic_slug": r["topic_slug"], "domain": r["domain"],
                    "gap_kind": r["gap_kind"], "title": r["title"], "goal": r["goal"],
                    "missing_mechanism": r["missing_mechanism"],
                    "mechanism_anchor": r["mechanism_anchor"], "hit_count": r["hit_count"],
                    "status": r["status"],
                } for r in rows]
            if not hide_memory_like:
                seen: set[str] = set()
                for b in G.consult_bridges(pcon, query, domain=domain, mode=mode,
                                           mechanism_anchor=mechanism_anchor, card_count=len(cards)):
                    seen.add(b["bridge_id"])
                    bridges.append(b)
                pub = self._open_public()
                try:
                    for b in G.consult_bridges(pub, query, domain=domain, mode=mode,
                                               mechanism_anchor=mechanism_anchor, card_count=len(cards)):
                        if b["bridge_id"] not in seen:
                            seen.add(b["bridge_id"])
                            bridges.append(b)
                finally:
                    pub.close()
        finally:
            pcon.close()

        return {
            "ok": True, "query": query, "mode": mode, "domain": domain,
            "blind_preset": guard_res["preset"],
            "topic_cards": cards, "open_gaps": open_gaps,
            "cross_domain_bridges": bridges,
            "excluded_categories": sorted(excluded),
            "exam_cycle": cycle,
        }

    def read_entry(self, entry_id: str, *, blind_preset: str = "normal_study",
                   scope: str = "auto", extra_exclude: list[str] | None = None,
                   exam_cycle: int | None = None) -> dict:
        guard_res = self.guard.effective(blind_preset, extra_exclude)
        cycle = self.current_exam_cycle if exam_cycle is None else int(exam_cycle)
        scope = (scope or "auto").strip().lower()
        search_order: list[tuple[str, Path, bool]]
        if scope == "public":
            search_order = [("public", self.public_db, True)]
        elif scope == "personal":
            search_order = [("personal", self.personal_db, False)]
        else:
            search_order = [("public", self.public_db, True), ("personal", self.personal_db, False)]
        for scope_name, db_path, readonly in search_order:
            con = open_ukb(db_path, readonly=readonly)
            try:
                bundle = load_entry_bundle(con, entry_id, pack=self.pack)
                if bundle is None:
                    continue
                if bundle["category"] in guard_res.excluded_categories:
                    return CategoryGuard.out_of_scope(entry_id, guard_res.excluded_categories)
                if bundle["status"] == "trial" and not guard_res.include_trial:
                    return {
                        "error": "OUT_OF_BLIND_SCOPE", "entry_id": entry_id,
                        "excluded_categories": sorted(guard_res.excluded_categories),
                        "message": "试运行条目在该双盲模式下不可见",
                    }
                if bundle["status"] in ("revoked", "rejected"):
                    return {"error": "ENTRY_NOT_VISIBLE", "entry_id": entry_id,
                            "status": bundle["status"]}
                if not entry_matches_exam_cycle(bundle["conditions"], cycle):
                    return {
                        "error": "EXAM_CYCLE_EXPIRED", "entry_id": entry_id,
                        "exam_cycle": entry_exam_cycle(bundle["conditions"]),
                        "current_exam_cycle": cycle,
                    }
                bundle["scope"] = scope_name
                bundle["found_in"] = scope_name
                bundle["exam_cycle"] = entry_exam_cycle(bundle["conditions"])
                bundle["blind_preset"] = guard_res["preset"]
                bundle["excluded_categories"] = sorted(guard_res.excluded_categories)
                extras = self._entry_extras(con, entry_id, bundle["rev_id"])
                bundle.update(extras)
                return bundle
            finally:
                con.close()
        return {"error": "ENTRY_NOT_FOUND", "entry_id": entry_id}

    @staticmethod
    def _entry_extras(con: sqlite3.Connection, entry_id: str, rev_id: str) -> dict:
        """补充 K3/K4 明细：修订历史、附件底本与关系。"""
        revisions = []
        for r in con.execute(
            """SELECT rev_id, rev_no, title, author, change_note, char_count,
                      content_hash, parent_rev, created_at
               FROM entry_revision WHERE entry_id=? ORDER BY rev_no DESC""",
            (entry_id,),
        ).fetchall():
            revisions.append(dict(r))
        attachments = []
        for r in con.execute(
            """SELECT df.path, df.role_id, df.format_id, df.description, df.sha256,
                      df.size, df.char_count, df.line_count, df.page_count, df.reusable,
                      df.license_note, b.created_at AS blob_created_at,
                      ar.label AS role_label, ff.label AS format_label
               FROM doc_file df
               JOIN blob b ON b.sha256 = df.sha256
               LEFT JOIN reg_artifact_role ar ON ar.role_id = df.role_id
               LEFT JOIN reg_file_format ff ON ff.format_id = df.format_id
               WHERE df.rev_id=? ORDER BY df.path""",
            (rev_id,),
        ).fetchall():
            item = dict(r)
            item["reusable"] = bool(item.get("reusable"))
            attachments.append(item)
        relations = []
        for r in con.execute(
            """SELECT rel.src_entry, rel.rel_id, reg.label AS rel_label,
                      reg.inverse_label, reg.symmetric, rel.dst_entry, rel.note, rel.created_at
               FROM relation rel JOIN reg_relation reg ON reg.rel_id = rel.rel_id
               WHERE rel.src_entry=? OR rel.dst_entry=?
               ORDER BY rel.created_at, rel.rel_id""",
            (entry_id, entry_id),
        ).fetchall():
            item = dict(r)
            item["direction"] = "out" if item["src_entry"] == entry_id else "in"
            item["related_entry_id"] = (
                item["dst_entry"] if item["direction"] == "out" else item["src_entry"]
            )
            relations.append(item)
        return {
            "revision_history": revisions,
            "attachments": attachments,
            "doc_attachments": attachments,
            "relations": relations,
        }

    def list_entries(self, scope: str = "all", category: str = "", domain: str = "",
                     status: str = "", query: str = "", exam_cycle: int | None = None,
                     blind_preset: str = "normal_study", limit: int = 100) -> list[dict]:
        """按双盲与考季约束检索联邦条目摘要（K2 卡片列表）。"""
        guard_res = self.guard.effective(blind_preset)
        cycle = self.current_exam_cycle if exam_cycle is None else int(exam_cycle)
        scope = (scope or "all").strip().lower()
        if scope == "public":
            scopes = [("public", self.public_db, True)]
        elif scope == "personal":
            scopes = [("personal", self.personal_db, False)]
        else:
            scopes = [("public", self.public_db, True), ("personal", self.personal_db, False)]

        visible_statuses = {"active"} | ({"trial"} if guard_res.include_trial else set())
        requested_status = str(status or "").strip().lower()
        if requested_status in ("", "all"):
            statuses = sorted(visible_statuses)
        elif requested_status in visible_statuses:
            statuses = [requested_status]
        else:
            return []

        category = str(category or "").strip().lower()
        domain = str(domain or "").strip()
        q = str(query or "").strip()
        q_low = q.lower()
        q_tokens = G.concept_tokens(q) if q else set()
        try:
            max_items = max(1, min(int(limit or 100), 500))
        except (TypeError, ValueError):
            max_items = 100

        out: list[dict] = []
        placeholders = ",".join("?" for _ in statuses)
        for scope_name, db_path, readonly in scopes:
            con = open_ukb(db_path, readonly=readonly)
            try:
                rows = con.execute(
                    f"SELECT entry_id FROM entry WHERE status IN ({placeholders}) ORDER BY entry_id",
                    statuses,
                ).fetchall()
                for r in rows:
                    bundle = load_entry_bundle(con, r["entry_id"], pack=self.pack)
                    if bundle is None:
                        continue
                    if bundle["category"] in guard_res.excluded_categories:
                        continue
                    if not entry_matches_exam_cycle(bundle["conditions"], cycle):
                        continue
                    if category and bundle["category"] != category:
                        continue
                    domains = self._tags_of(bundle, "domain")
                    if domain and domains and domain not in domains:
                        continue
                    fields = bundle.get("fields", {})
                    if q:
                        tag_text = " ".join(t["slug"] for t in bundle.get("tags", []))
                        hay = f"{bundle['title']} {_fields_text(fields)} {tag_text}".lower()
                        matched = q_low in hay
                        if not matched and q_tokens:
                            hay_concepts = G.concept_tokens(hay)
                            matched = any(
                                tok in hay_concepts for tok in q_tokens
                                if not tok.startswith("@anchor:")
                            )
                        if not matched:
                            continue
                    cyc = entry_exam_cycle(bundle["conditions"])
                    domains_list = domains
                    out.append({
                        "entry_id": bundle["entry_id"], "scope": scope_name,
                        "found_in": scope_name, "type_id": bundle["type_id"],
                        "status": bundle["status"], "title": bundle["title"],
                        "category": bundle["category"], "summary": _summary_of(fields),
                        "domains": domains_list,
                        "topics": self._tags_of(bundle, "topic"),
                        "tags": bundle["tags"], "sources": bundle["sources"],
                        "conditions": bundle["conditions"], "exam_cycle": cyc,
                        "char_count": bundle["char_count"], "rev_no": bundle["rev_no"],
                        "mechanism_anchor": str(fields.get("mechanism_anchor") or ""),
                        "maturity_tier": (
                            "authoritative" if bundle["status"] == "active"
                            and any(s["grade"] >= 7 for s in bundle["sources"])
                            else ("established" if bundle["status"] == "active" else "trial")
                        ),
                        "updated_at": bundle["updated_at"],
                        "created_at": bundle["created_at"],
                    })
            finally:
                con.close()
        out.sort(key=lambda c: (0 if c["status"] == "active" else 1, c["entry_id"]))
        return out[:max_items]

    def get_overview(self) -> dict:
        """双实例知识库总览统计（公共库 + 个人库）。"""
        def _scope_stats(db_path: Path, readonly: bool, is_public: bool) -> dict:
            con = open_ukb(db_path, readonly=readonly)
            try:
                rows = con.execute(
                    "SELECT entry_id, status FROM entry ORDER BY entry_id"
                ).fetchall()
                status_counts: dict[str, int] = {}
                category_counts = {cid: 0 for cid in ALL_CATEGORY_IDS}
                for r in rows:
                    status_counts[r["status"]] = status_counts.get(r["status"], 0) + 1
                    bundle = load_entry_bundle(con, r["entry_id"], pack=self.pack)
                    if bundle:
                        cid = bundle["category"]
                        category_counts[cid] = category_counts.get(cid, 0) + 1
                intake_pending = con.execute(
                    "SELECT COUNT(*) AS n FROM intake WHERE state IN ('queued','changes_requested')"
                ).fetchone()["n"]
                stats = {
                    "total": len(rows),
                    "status_counts": status_counts,
                    "categories": category_counts,
                    "intake_pending": int(intake_pending or 0),
                }
                if not is_public:
                    pillars = {"method": 0, "insight": 0, "pitfall": 0}
                    for r in con.execute(
                        "SELECT pillar, COUNT(*) AS n FROM ukb_topic_state GROUP BY pillar"
                    ).fetchall():
                        if r["pillar"] in pillars:
                            pillars[r["pillar"]] = int(r["n"])
                    gap_open = con.execute(
                        "SELECT COUNT(*) AS n FROM ukb_gap WHERE status IN ('open','partial')"
                    ).fetchone()["n"]
                    gap_resolved = con.execute(
                        "SELECT COUNT(*) AS n FROM ukb_gap WHERE status='resolved'"
                    ).fetchone()["n"]
                    bridge_active = con.execute(
                        "SELECT COUNT(*) AS n FROM ukb_bridge WHERE status='active'"
                    ).fetchone()["n"]
                    bridge_candidate = con.execute(
                        "SELECT COUNT(*) AS n FROM ukb_bridge WHERE status='candidate'"
                    ).fetchone()["n"]
                    stats.update({
                        "pillars": pillars,
                        "pillar_counts": pillars,
                        "gaps": {"open": int(gap_open or 0), "resolved": int(gap_resolved or 0)},
                        "gaps_open": int(gap_open or 0),
                        "gaps_resolved": int(gap_resolved or 0),
                        "bridges": {
                            "active": int(bridge_active or 0),
                            "candidate": int(bridge_candidate or 0),
                        },
                        "bridges_active": int(bridge_active or 0),
                        "bridges_candidate": int(bridge_candidate or 0),
                    })
                return stats
            finally:
                con.close()

        public_stats = _scope_stats(self.public_db, True, True)
        personal_stats = _scope_stats(self.personal_db, False, False)
        total_intake = public_stats["intake_pending"] + personal_stats["intake_pending"]
        return {
            "user_id": self.user_id,
            "exam_cycle": self.current_exam_cycle,
            "public": public_stats,
            "personal": personal_stats,
            "categories": {
                cid: public_stats["categories"].get(cid, 0) + personal_stats["categories"].get(cid, 0)
                for cid in ALL_CATEGORY_IDS
            },
            "pillars": personal_stats["pillars"],
            "gaps": {
                "open": personal_stats["gaps"]["open"],
                "resolved": personal_stats["gaps"]["resolved"],
            },
            "bridges": {
                "active": personal_stats["bridges"]["active"],
                "candidate": personal_stats["bridges"]["candidate"],
            },
            "intake": {
                "public": public_stats["intake_pending"],
                "personal": personal_stats["intake_pending"],
                "total": total_intake,
                "pending": total_intake,
            },
            "intake_pending": total_intake,
        }

    def consult_bridges(self, query: str, *, domain: str = "", mode: str = "plan",
                        mechanism_anchor: str = "", blind_preset: str = "normal_study",
                        extra_exclude: list[str] | None = None) -> list[dict]:
        guard_res = self.guard.effective(blind_preset, extra_exclude)
        excluded = guard_res.excluded_categories
        if "memory" in excluded or "syllabus" in excluded:
            return []
        out, seen = [], set()
        pcon = self._open_personal()
        try:
            for b in G.consult_bridges(pcon, query, domain=domain, mode=mode,
                                       mechanism_anchor=mechanism_anchor):
                seen.add(b["bridge_id"])
                out.append(b)
        finally:
            pcon.close()
        pub = self._open_public()
        try:
            for b in G.consult_bridges(pub, query, domain=domain, mode=mode,
                                       mechanism_anchor=mechanism_anchor):
                if b["bridge_id"] not in seen:
                    seen.add(b["bridge_id"])
                    out.append(b)
        finally:
            pub.close()
        return out

    # ------------------------------------------------------------ personal write APIs
    def stage_personal_evolution(self, payload: dict, *, submitter: str = "kaoyan:evolver",
                                 channel: str = "api") -> dict:
        if not isinstance(payload, dict):
            raise UKBWriteError("PAYLOAD_INVALID", "payload must be an object")
        candidate_status = str(payload.get("status") or "trial").strip()
        if isinstance(payload.get("entry_payload"), dict):
            candidate_status = str(payload.get("status") or payload["entry_payload"].get("status") or "trial")
        if candidate_status not in W.WRITABLE_STATUSES:
            raise UKBWriteError(
                "INVALID_STATUS",
                f"auto-write status must be one of {W.WRITABLE_STATUSES}, got {candidate_status!r}",
            )
        payload = dict(payload)
        payload["status"] = candidate_status
        return G.evolve_knowledge(self.personal_db, payload, submitter=submitter, channel=channel)

    def stage_gap(self, payload: dict, *, submitter: str = "kaoyan:evolver") -> dict:
        return G.upsert_gap(self.personal_db, payload, submitter=submitter)

    def resolve_gap(self, gap_id: str, resolution_note: str = "",
                    resolving_entry_id: str = "user:manual", partial: bool = False) -> dict:
        return G.resolve_gap(self.personal_db, gap_id=gap_id,
                             resolving_entry_id=resolving_entry_id,
                             resolution_note=resolution_note, partial=partial,
                             actor="kaoyan:user")

    def validate_trial_round(self, entry_id: str, round_ref: str, outcome: str = "pass",
                             reviewer: str = "ai:validator", note: str = "") -> dict:
        return G.validate_trial_round(self.personal_db, entry_id=entry_id, round_ref=round_ref,
                                      outcome=outcome, reviewer=reviewer, note=note)

    def manage_personal_rule(self, entry_id: str, action: str, note: str = "") -> dict:
        action = (action or "").strip().lower()
        if action not in ("pin", "unpin", "disable", "enable", "delete", "edit"):
            raise UKBWriteError("FIELD_ENUM", "action must be pin/unpin/disable/enable/delete/edit")
        con = self._open_personal()
        try:
            row = con.execute("SELECT entry_id, status, type_id FROM entry WHERE entry_id=?", (entry_id,)).fetchone()
            if row is None:
                raise UKBWriteError("ENTRY_NOT_FOUND", f"entry {entry_id!r} not in personal KB")
            current_status = row["status"]
        finally:
            con.close()
        new_status = current_status
        if action == "pin":
            W.add_entry_tag(self.personal_db, entry_id, "rule_state", "pinned", actor=self.user_id, reason=note)
        elif action == "unpin":
            W.remove_entry_tag(self.personal_db, entry_id, "rule_state", "pinned", actor=self.user_id)
        elif action == "disable":
            W.add_entry_tag(self.personal_db, entry_id, "rule_state", "disabled", actor=self.user_id, reason=note)
            if current_status != "deprecated":
                W.promote_entry(self.personal_db, entry_id, status="deprecated",
                                actor=self.user_id, note=note or "disabled_by_user")
                new_status = "deprecated"
        elif action == "enable":
            W.remove_entry_tag(self.personal_db, entry_id, "rule_state", "disabled", actor=self.user_id)
            if current_status == "deprecated":
                W.promote_entry(self.personal_db, entry_id, status="active",
                                actor=self.user_id, note=note or "enabled_by_user")
                new_status = "active"
        elif action == "delete":
            W.remove_entry_tag(self.personal_db, entry_id, "rule_state", "pinned", actor=self.user_id)
            W.remove_entry_tag(self.personal_db, entry_id, "rule_state", "disabled", actor=self.user_id)
            if current_status != "revoked":
                W.promote_entry(self.personal_db, entry_id, status="revoked",
                                actor=self.user_id, note=note or "deleted_by_user")
                new_status = "revoked"
        elif action == "edit":
            # 规则正文编辑走 append-only 新修订（仅 trial 可直接改；active 走队列待审）
            pass
        bundle = None
        con = self._open_personal()
        try:
            bundle = load_entry_bundle(con, entry_id, pack=self.pack)
        finally:
            con.close()
        return {
            "ok": True, "entry_id": entry_id, "action": action,
            "status": new_status, "entry": bundle,
        }

    # ------------------------------------------------------------ glass-box
    def get_glassbox_snapshot(self) -> dict:
        public_info = {"total": 0, "entry_counts": {}, "categories": {}}
        pub = self._open_public()
        try:
            bundles = []
            for r in pub.execute("SELECT entry_id FROM entry ORDER BY entry_id").fetchall():
                b = load_entry_bundle(pub, r["entry_id"], pack=self.pack)
                if b:
                    bundles.append(b)
            counts = {cid: 0 for cid in ALL_CATEGORY_IDS}
            status_counts: dict[str, int] = {}
            for b in bundles:
                counts[b["category"]] = counts.get(b["category"], 0) + 1
                status_counts[b["status"]] = status_counts.get(b["status"], 0) + 1
            public_info = {
                "total": len(bundles),
                "entry_counts": status_counts,
                "categories": counts,
            }
        finally:
            pub.close()

        pcon = self._open_personal()
        try:
            topic_cards = []
            rows = pcon.execute(
                """SELECT ts.*, e.type_id, e.status, er.title
                   FROM ukb_topic_state ts
                   JOIN entry e ON e.entry_id = ts.entry_id
                   LEFT JOIN entry_revision er ON er.rev_id = e.head_rev
                   ORDER BY ts.updated_at DESC"""
            ).fetchall()
            for r in rows:
                try:
                    verified = json.loads(r["verified_tasks_json"] or "[]")
                except ValueError:
                    verified = []
                topic_cards.append({
                    "entry_id": r["entry_id"], "topic_slug": r["topic_slug"],
                    "domain": r["domain"], "pillar": r["pillar"],
                    "mechanism_anchor": r["mechanism_anchor"],
                    "verified_tasks_count": len(verified),
                    "helped_count": r["helped_count"],
                    "boundary_miss_count": r["boundary_miss_count"],
                    "needs_boundary_split": bool(r["needs_boundary_split"]),
                    "title": r["title"] or "",
                    "status": r["status"], "type_id": r["type_id"],
                    "updated_at": r["updated_at"],
                })
            open_gaps = [g for g in G.list_gaps(self.personal_db) if g["status"] in ("open", "partial")]
            resolved_gaps = [g for g in G.list_gaps(self.personal_db) if g["status"] == "resolved"]
            bridges = []
            for b in pcon.execute("SELECT * FROM ukb_bridge ORDER BY mechanism_anchor").fetchall():
                bindings = []
                for bb in pcon.execute(
                    """SELECT spoke_domain, ref_id, spoke_kind, pillar, title, summary_hint, locator
                       FROM ukb_bridge_binding WHERE bridge_id=? ORDER BY spoke_domain, ref_id""",
                    (b["bridge_id"],),
                ).fetchall():
                    bindings.append(dict(bb))
                try:
                    role_slots = json.loads(b["role_slots_json"] or "{}")
                    domains = json.loads(b["domains_json"] or "[]")
                except ValueError:
                    role_slots, domains = {}, []
                bridges.append({
                    "bridge_id": b["bridge_id"], "substrate": b["substrate"],
                    "mechanism_anchor": b["mechanism_anchor"], "title": b["title"],
                    "abstract_principle": b["abstract_principle"],
                    "role_slots": role_slots,
                    "invariant_or_recipe": b["invariant_or_recipe"],
                    "disqualifier": b["disqualifier"], "status": b["status"],
                    "domains": domains, "bindings": bindings,
                    "updated_at": b["updated_at"],
                })
            rules = []
            for r in pcon.execute(
                """SELECT e.entry_id, e.status FROM entry e WHERE e.type_id='rule'
                   AND e.status NOT IN ('rejected','quarantined') ORDER BY e.entry_id"""
            ).fetchall():
                b = load_entry_bundle(pcon, r["entry_id"], pack=self.pack)
                if not b:
                    continue
                tag_slugs = [t["slug"] for t in b["tags"] if t["facet"] == "rule_state"]
                rules.append({
                    "entry_id": b["entry_id"], "title": b["title"], "status": b["status"],
                    "fields": b["fields"], "summary": _summary_of(b["fields"]),
                    "tags": b["tags"], "pinned": "pinned" in tag_slugs,
                    "disabled": "disabled" in tag_slugs,
                    "scope": "personal", "updated_at": b["updated_at"],
                })
            entries_summary = []
            for r in pcon.execute(
                """SELECT e.entry_id, e.status, e.type_id, er.title
                   FROM entry e JOIN entry_revision er ON er.rev_id = e.head_rev
                   WHERE e.status NOT IN ('rejected') ORDER BY e.updated_at DESC LIMIT 24"""
            ).fetchall():
                entries_summary.append(dict(r))
            audits = [dict(r) for r in pcon.execute(
                """SELECT seq, ts, actor, action, object_kind, object_id
                   FROM audit_log ORDER BY seq DESC LIMIT 12"""
            ).fetchall()]
        finally:
            pcon.close()

        return {
            "user_id": self.user_id,
            "exam_cycle": self.current_exam_cycle,
            "pack_id": self.pack.get("pack_id", ""),
            "blind_presets": {
                k: {"label": v.get("label", k), "exclude_categories": v.get("exclude_categories", []),
                    "include_trial": v.get("include_trial", True)}
                for k, v in self.pack.get("blind_presets", {}).items()
            },
            "base_preset": self.guard.base_preset,
            "public": public_info,
            "personal": {
                "topic_cards": topic_cards,
                "open_gaps": open_gaps,
                "resolved_gaps": resolved_gaps,
                "bridges": bridges,
                "rules": rules,
                "entries_summary": entries_summary,
                "recent_audit": audits,
            },
        }

    def build_hierarchy(self, out_dir: str | Path | None = None) -> dict:
        out = Path(out_dir) if out_dir else self.public_db.parent / "hierarchy"
        return H.build_hierarchy(self.public_db, out, pack=self.pack)
