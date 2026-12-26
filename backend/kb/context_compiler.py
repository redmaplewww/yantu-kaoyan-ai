"""无 RAG 四槽位情境上下文编译器。"""
from __future__ import annotations

import hashlib
import json
from datetime import date
from typing import Any

from backend.agent_bridge.contracts import AgentRole, CompiledContextPacket
from backend.db.connection import connect
from backend.settings import app_db_path, get_data_root
from backend.ukb_core.domain_pack import (
    load_advisory_thresholds,
    load_domain_pack,
    now_iso,
    open_ukb,
)
from backend.ukb_core.facade import KaoyanUkbFacade
from backend.ukb_core.hierarchy import (
    CategoryGuard,
    entry_exam_cycle,
    entry_matches_exam_cycle,
    load_entry_bundle,
)


def _canon(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _row_to_dict(row) -> dict:
    return dict(row) if row is not None else {}


def _safe_rows(con, sql: str, params: tuple = ()) -> list[dict]:
    try:
        return [dict(r) for r in con.execute(sql, params).fetchall()]
    except Exception:
        return []


def _days_to(target_date: str, today: date | None = None) -> int | None:
    if not target_date:
        return None
    try:
        d = date.fromisoformat(target_date[:10])
    except ValueError:
        return None
    return (d - (today or date.today())).days


def _pinned_personal_rules(facade: KaoyanUkbFacade, mock: bool, *, include_trial: bool | None = None) -> list[dict]:
    allow_trial = (not mock) if include_trial is None else bool(include_trial)
    statuses = ("active", "trial") if allow_trial else ("active",)
    ph = ",".join("?" for _ in statuses)
    con = open_ukb(facade.personal_db, readonly=False)
    try:
        rows = con.execute(
            f"SELECT e.entry_id FROM entry e WHERE e.type_id='rule' AND e.status IN ({ph}) ORDER BY e.updated_at DESC",
            statuses,
        ).fetchall()
        out = []
        for r in rows:
            b = load_entry_bundle(con, r["entry_id"], pack=facade.pack)
            if not b:
                continue
            tag_slugs = [t["slug"] for t in b["tags"] if t["facet"] == "rule_state"]
            if "disabled" in tag_slugs:
                continue
            fields = b["fields"]
            out.append({
                "entry_id": b["entry_id"], "title": b["title"],
                "statement": str(fields.get("statement") or fields.get("content") or b["title"]),
                "pinned": "pinned" in tag_slugs, "status": b["status"],
            })
        out.sort(key=lambda item: not item["pinned"])
        return out[:6]
    finally:
        con.close()


def _drilldown_entries(facade: KaoyanUkbFacade, guard_res, exam_cycle: int) -> list[dict]:
    entries: list[dict] = []
    statuses = ["active"] + (["trial"] if guard_res.include_trial else [])
    ph = ",".join("?" for _ in statuses)
    for scope, db_path, readonly in (
        ("public", facade.public_db, True),
        ("personal", facade.personal_db, False),
    ):
        con = open_ukb(db_path, readonly=readonly)
        try:
            rows = con.execute(
                f"SELECT entry_id FROM entry WHERE status IN ({ph}) ORDER BY entry_id", statuses
            ).fetchall()
            for r in rows:
                b = load_entry_bundle(con, r["entry_id"], pack=facade.pack)
                if b is None or b["category"] in guard_res.excluded_categories:
                    continue
                if not entry_matches_exam_cycle(b["conditions"], exam_cycle):
                    continue
                entries.append({
                    "entry_id": b["entry_id"], "scope": scope, "category": b["category"],
                    "type_id": b["type_id"], "status": b["status"], "title": b["title"],
                })
                if len(entries) >= 30:
                    return entries
        finally:
            con.close()
    return entries


def _build_slots(user_id: str, agent_role: str, subject_domain: str, query: str,
                 target_node_id: str | None, blind_preset: str) -> tuple[dict, dict, dict, dict, list[str], dict]:
    data_root = get_data_root()
    thresholds = load_advisory_thresholds()
    pack = load_domain_pack()

    app_con = connect(app_db_path(data_root))
    try:
        profile = _row_to_dict(app_con.execute(
            "SELECT p.*, u.username, u.display_name FROM user_profiles p JOIN users u ON u.user_id=p.user_id WHERE p.user_id=?",
            (user_id,),
        ).fetchone())
        if not profile:
            profile = {"user_id": user_id, "exam_cycle": 2027, "math_type": "math2", "eng_type": "eng2",
                       "identity_type": "fresh", "target_date": "2027-12-25", "daily_minutes": 480}
        exam_cycle = int(profile.get("exam_cycle") or 2027)
        facade = KaoyanUkbFacade(data_root, user_id, current_exam_cycle=exam_cycle, pack=pack)
        guard_res = facade.guard.effective(blind_preset)
        excluded = guard_res.excluded_categories
        mock = blind_preset == "mock_exam_strict" or "syllabus" in excluded

        # ---------------- Slot 1: 硬约束与溯源 ----------------
        targets = _safe_rows(app_con, """
            SELECT uts.id, uts.tier, uts.target_score, uts.major_code, uts.calibration_note,
                   sc.school_code, sc.school_name, sc.province, sc.zone
            FROM user_target_schools uts
            LEFT JOIN schools_catalog sc ON sc.school_code = uts.school_code
            WHERE uts.user_id=? ORDER BY CASE uts.tier WHEN 'reach' THEN 0 WHEN 'match' THEN 1 ELSE 2 END
        """, (user_id,))
        for t in targets:
            facts = _safe_rows(app_con, """
                SELECT ayf.exam_cycle, ayf.enroll_quota_excl_tui, ayf.score_line_total,
                       ayf.score_line_single_min, ayf.reexam_ratio, ayf.source_tier,
                       ayf.source_ref, ayf.public_ukb_entry_id
                FROM admission_yearly_facts ayf
                JOIN school_major_offerings smo ON smo.id = ayf.offering_id
                WHERE smo.school_code=? AND ayf.exam_cycle <= ?
                ORDER BY ayf.exam_cycle DESC LIMIT 1
            """, (t["school_code"], exam_cycle))
            t["admission_fact"] = facts[0] if facts else None
            if not facts:
                t["source_note"] = "暂无最新官方数据，请以目标校研招网为准"
        stage_plan = _safe_rows(app_con, """
            SELECT stage_name, subject_weights_json, pass_gate_score_hint, status, start_date, end_date
            FROM study_stage_plans WHERE user_id=? AND is_active=1 LIMIT 1
        """, (user_id,))
        if stage_plan:
            try:
                stage_plan[0]["subject_weights"] = json.loads(stage_plan[0].pop("subject_weights_json") or "{}")
            except ValueError:
                stage_plan[0]["subject_weights"] = {}
        rules = _pinned_personal_rules(facade, mock, include_trial=guard_res.include_trial)
        preset_spec = pack.get("blind_presets", {}).get(blind_preset, {})
        slot1 = {
            "product": "研途",
            "role": agent_role,
            "subject_domain": subject_domain,
            "exam_cycle": exam_cycle,
            "identity": {
                "identity_type": profile.get("identity_type"), "math_type": profile.get("math_type"),
                "eng_type": profile.get("eng_type"), "major_code": profile.get("major_code"),
                "is_cross_exam": bool(profile.get("is_cross_exam")), "daily_minutes": profile.get("daily_minutes"),
                "target_date": profile.get("target_date"),
                "days_to_exam": _days_to(str(profile.get("target_date") or "")),
            },
            "blind_policy": {
                "preset": guard_res["preset"], "label": preset_spec.get("label", guard_res["preset"]),
                "excluded_categories": list(excluded), "include_trial": guard_res["include_trial"],
                "policy": "双盲模式下严禁泄露被屏蔽大类的任何内容；不得绕过门禁",
            },
            "anti_hallucination_rules": [
                "涉及分数线、招生名额、政策条文时必须引用 slot1 中的 source_ref；无 source_ref 时明确说明暂无官方数据并请以目标校研招网为准",
                "禁止编造院校考情与录取数据",
                "提示性建议需遵循个体教学规则，不替代考生决策",
            ],
            "advisory_thresholds": thresholds,
            "target_schools": targets,
            "active_stage_plan": stage_plan[0] if stage_plan else None,
            "personal_teaching_rules": rules,
        }

        # ---------------- Slot 2: 目标知识 ----------------
        consult = facade.consult_topic(
            query, domain=subject_domain if subject_domain not in ("", "general") else "",
            mode="plan", blind_preset=blind_preset, exam_cycle=exam_cycle,
        )
        target_node = None
        if target_node_id and not mock:
            node = _safe_rows(app_con, """
                SELECT n.node_id, n.domain, n.chapter_title, n.node_title, n.weight_stars,
                       m.state, m.accuracy_rate, m.feynman_best_score, m.accuracy_rate AS mastered_hint
                FROM syllabus_nodes_index n
                LEFT JOIN user_node_mastery m ON m.node_id = n.node_id AND m.user_id = ?
                WHERE n.node_id = ?
            """, (user_id, target_node_id))
            target_node = node[0] if node else None
        topic_cards = []
        for c in consult["topic_cards"]:
            if c["category"] in excluded:
                continue
            if mock:
                topic_cards.append({
                    "entry_id": c["entry_id"], "scope": c["scope"], "category": c["category"],
                    "type_id": c["type_id"], "title": c["title"], "summary": c["summary"],
                    "sources": [{"source_type_id": s["source_type_id"], "title": s["title"],
                                 "locator": s["locator"], "grade": s["grade"]} for s in c["sources"]],
                })
            else:
                topic_cards.append(c)
        slot2 = {
            "query": query,
            "domain": subject_domain,
            "target_node": target_node,
            "topic_cards": topic_cards,
            "open_gaps": [] if mock else consult["open_gaps"],
            "cross_domain_bridges": [] if mock else consult["cross_domain_bridges"],
            "excluded_categories": list(excluded),
        }

        # ---------------- Slot 3: 学生数字孪生 ----------------
        mastery_summary = _safe_rows(app_con, """
            SELECT m.state, COUNT(*) AS cnt FROM user_node_mastery m
            JOIN syllabus_nodes_index n ON n.node_id = m.node_id
            WHERE m.user_id=? AND n.domain=? GROUP BY m.state
        """, (user_id, subject_domain))
        reviews = _safe_rows(app_con, """
            SELECT review_date, total_score, score_execution, score_focus, score_net_gain,
                   score_habits, score_reflection, mood, blocker_text, next_day_fix
            FROM daily_reviews WHERE user_id=? ORDER BY review_date DESC LIMIT 5
        """, (user_id,))
        due_vocab_row = _safe_rows(app_con, """
            SELECT COUNT(*) AS cnt FROM user_vocab_progress p
            WHERE p.user_id=? AND (p.due_at IS NULL OR p.due_at <= ?)
        """, (user_id, date.today().isoformat()))
        due_vocab = int(due_vocab_row[0]["cnt"]) if due_vocab_row else 0
        tasks = _safe_rows(app_con, """
            SELECT id, slot_type, subject, title, est_minutes, status FROM daily_tasks
            WHERE user_id=? ORDER BY CASE slot_type WHEN 'deep' THEN 0 ELSE 1 END, id LIMIT 12
        """, (user_id,))
        habits = _safe_rows(app_con, """
            SELECT COUNT(*) AS total, SUM(CASE WHEN c.completed=1 THEN 1 ELSE 0 END) AS done
            FROM habit_definitions h
            LEFT JOIN habit_checkins c ON c.habit_id=h.id AND c.checkin_date=?
            WHERE h.user_id=? AND h.is_enabled=1
        """, (date.today().isoformat(), user_id))
        habits_today = habits[0] if habits else {"total": 0, "done": 0}
        open_gaps = consult["open_gaps"] if not mock else []
        if mock:
            slot3 = {
                "profile_summary": {
                    "identity_type": profile.get("identity_type"),
                    "math_type": profile.get("math_type"),
                    "eng_type": profile.get("eng_type"),
                    "daily_minutes": profile.get("daily_minutes"),
                },
                "mastery_summary": mastery_summary,
                "recent_review_scores": [
                    {"review_date": r["review_date"], "total_score": r["total_score"]} for r in reviews
                ],
                "open_error_count": len(_safe_rows(
                    app_con, "SELECT error_id FROM error_questions WHERE user_id=? AND status='active'", (user_id,))),
                "due_vocab_count": due_vocab,
                "today_task_completion": {
                    "total": len(tasks),
                    "done": sum(1 for t in tasks if t["status"] == "done"),
                },
                "habits_today": {"total": int(habits_today.get("total") or 0),
                                 "done": int(habits_today.get("done") or 0)},
                "note": "双盲模式下不提供病灶、错题题干与知识卡内容",
            }
        else:
            weak_nodes = _safe_rows(app_con, """
                SELECT n.node_id, n.chapter_title, n.node_title, n.weight_stars,
                       m.state, m.accuracy_rate, m.feynman_best_score
                FROM syllabus_nodes_index n
                LEFT JOIN user_node_mastery m ON m.node_id=n.node_id AND m.user_id=?
                WHERE n.domain=?
                ORDER BY CASE COALESCE(m.state,'unseen') WHEN 'degraded' THEN 0 WHEN 'learning' THEN 1 WHEN 'unseen' THEN 2 ELSE 3 END,
                         COALESCE(m.accuracy_rate,0) ASC LIMIT 8
            """, (user_id, subject_domain))
            errors = _safe_rows(app_con, """
                SELECT error_id, subject, node_id, breakpoint_diagnosis, error_causes_json,
                       strike_pass_count, status, substr(stem_md, 1, 180) AS stem_excerpt
                FROM error_questions WHERE user_id=? AND status='active' ORDER BY created_at DESC LIMIT 6
            """, (user_id,))
            for e in errors:
                try:
                    e["error_causes"] = json.loads(e.pop("error_causes_json") or "[]")
                except ValueError:
                    e["error_causes"] = []
            slot3 = {
                "profile_summary": {
                    "identity_type": profile.get("identity_type"),
                    "math_type": profile.get("math_type"),
                    "eng_type": profile.get("eng_type"),
                    "major_code": profile.get("major_code"),
                    "is_cross_exam": bool(profile.get("is_cross_exam")),
                    "daily_minutes": profile.get("daily_minutes"),
                },
                "mastery_summary": mastery_summary,
                "weak_nodes": weak_nodes,
                "open_gap_titles": [{
                    "gap_id": g["gap_id"], "title": g["title"], "domain": g["domain"],
                    "gap_kind": g["gap_kind"], "hit_count": g["hit_count"],
                    "missing_mechanism": g["missing_mechanism"],
                } for g in open_gaps],
                "recent_reviews": reviews,
                "active_errors": errors,
                "due_vocab_count": due_vocab,
                "today_tasks": tasks,
                "habits_today": {"total": int(habits_today.get("total") or 0),
                                 "done": int(habits_today.get("done") or 0)},
                "personal_rules": [r["title"] for r in rules],
            }

        # ---------------- Slot 4: 可下钻目录 ----------------
        drill = _drilldown_entries(facade, guard_res, exam_cycle)
        slot4 = {
            "entries": drill,
            "open_gap_ids": [] if mock else [g["gap_id"] for g in open_gaps],
            "excluded_categories": list(excluded),
            "note": "按 entry_id 通过 kaoyan_read_kb 精读；双盲模式仅暴露允许大类",
        }
        meta = {"exam_cycle": exam_cycle, "guard": dict(guard_res)}
        return slot1, slot2, slot3, slot4, list(excluded), meta
    finally:
        app_con.close()


def compile_context(user_id: str, agent_role: str | AgentRole, subject_domain: str,
                    query: str, target_node_id: str | None = None,
                    blind_preset: str = "normal_study", max_chars: int = 12000) -> CompiledContextPacket:
    """编译四槽位上下文包；context_hash 对同一状态稳定可复现。"""
    role = AgentRole.coerce(agent_role).value if isinstance(agent_role, AgentRole) else str(agent_role)
    slot1, slot2, slot3, slot4, excluded, meta = _build_slots(
        user_id, role, subject_domain or "", query or "", target_node_id, blind_preset,
    )

    def _size() -> int:
        return len(_canon([slot1, slot2, slot3, slot4]))

    total = _size()
    # 超长预算时先做批量折叠，再逐项收紧，保证最终不超过 max_chars 且结果确定可复现
    if total > max_chars and len(slot4.get("entries", [])) > 12:
        slot4["entries"] = slot4["entries"][:12]
        total = _size()
    if total > max_chars:
        for c in slot2.get("topic_cards", []):
            c.pop("fields", None)
        total = _size()
    if total > max_chars and len(slot4.get("entries", [])) > 6:
        slot4["entries"] = slot4["entries"][:6]
        total = _size()
    if total > max_chars:
        for c in slot2.get("topic_cards", []):
            if isinstance(c.get("summary"), str) and len(c["summary"]) > 160:
                c["summary"] = c["summary"][:160]
        total = _size()
    if total > max_chars and len(slot2.get("topic_cards", [])) > 4:
        slot2["topic_cards"] = slot2["topic_cards"][:4]
        total = _size()
    if total > max_chars:
        for c in slot2.get("topic_cards", []):
            if isinstance(c.get("summary"), str) and len(c["summary"]) > 80:
                c["summary"] = c["summary"][:80]
        total = _size()

    def _pop_while(container: dict, key: str, min_len: int) -> bool:
        items = container.get(key)
        if isinstance(items, list) and len(items) > min_len:
            items.pop()
            return True
        return False

    shrink_steps = [
        lambda: _pop_while(slot4, "entries", 2),
        lambda: _pop_while(slot2, "topic_cards", 1),
        lambda: _pop_while(slot3, "active_errors", 1),
        lambda: _pop_while(slot3, "today_tasks", 2),
        lambda: _pop_while(slot3, "recent_reviews", 1),
        lambda: _pop_while(slot3, "weak_nodes", 1),
        lambda: _pop_while(slot3, "open_gap_titles", 1),
        lambda: _pop_while(slot2, "open_gaps", 0),
        lambda: _pop_while(slot2, "cross_domain_bridges", 0),
    ]
    iterations = 0
    while total > max_chars and iterations < 200:
        iterations += 1
        progressed = False
        for step in shrink_steps:
            if total <= max_chars:
                break
            if step():
                progressed = True
                total = _size()
        if not progressed:
            break

    hash_payload = {
        "user_id": user_id, "agent_role": role, "subject_domain": subject_domain,
        "query": query, "target_node_id": target_node_id, "blind_preset": blind_preset,
        "slot1_hard_constraints": slot1, "slot2_target_knowledge": slot2,
        "slot3_student_twin": slot3, "slot4_drilldown_index": slot4,
    }
    context_hash = hashlib.sha256(_canon(hash_payload).encode("utf-8")).hexdigest()
    return CompiledContextPacket(
        user_id=user_id, agent_role=role, subject_domain=subject_domain or "",
        query=query or "", blind_preset=blind_preset, target_node_id=target_node_id,
        max_chars=int(max_chars), context_hash=context_hash,
        slot1_hard_constraints=slot1, slot2_target_knowledge=slot2,
        slot3_student_twin=slot3, slot4_drilldown_index=slot4,
        excluded_categories=excluded, generated_at=now_iso(), total_chars=total,
    )
