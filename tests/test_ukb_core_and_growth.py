"""TC-03（UKB 核心表与事务防覆写/密钥拦截/审计链）与 TC-04（动态生长图谱、5A 验证、L3 桥）。"""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.ukb_core import growth as G  # noqa: E402
from backend.ukb_core import writer as W  # noqa: E402
from backend.ukb_core.domain_pack import (  # noqa: E402
    load_advisory_thresholds,
    open_ukb,
    resolve_db_path,
)


CORE_TABLES = {
    "entry", "entry_revision", "entry_condition", "entry_tag", "entry_source", "relation",
    "doc_file", "doc_section", "blob", "intake", "audit_log", "usage_log", "source", "tag",
    "tag_alias", "checkout_log", "consumer_profile", "reinforcement", "rev_approval",
    "review_decision", "review_task", "reviewer", "risk_rule", "schema_meta",
    "reg_artifact_role", "reg_condition_key", "reg_facet", "reg_file_deny", "reg_file_format",
    "reg_relation", "reg_setting", "reg_source_type", "reg_type", "reg_type_version",
}
GROWTH_TABLES = {"ukb_topic_state", "ukb_gap", "ukb_bridge", "ukb_bridge_binding"}


def _fresh_ukb(tmp_path: Path) -> Path:
    db = tmp_path / "ukb.sqlite"
    from backend.ukb_core.domain_pack import init_ukb_database
    init_ukb_database(db)
    return db


def _payload(title: str = "测试规则卡", **extra) -> dict:
    p = {
        "type_id": "rule",
        "title": title,
        "fields": {"statement": "先看定义域再动笔", "rationale": "防边界疏漏"},
        "tags": [{"facet": "category", "tag": "rules"}, {"facet": "domain", "tag": "math2"}],
        "sources": [{"source_type_id": "official_syllabus", "title": "2027 数学二大纲",
                     "locator": "syllabus-2027-math2", "role": "supports"}],
    }
    p.update(extra)
    return p


# ------------------------------------------------------------------ TC-03
def test_tc03_ukb_core_and_growth_tables(tmp_path):
    db = _fresh_ukb(tmp_path)
    con = open_ukb(db, readonly=False)
    try:
        tables = {r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()}
        assert CORE_TABLES <= tables, CORE_TABLES - tables
        assert GROWTH_TABLES <= tables, GROWTH_TABLES - tables
        assert len(tables) == 38
        triggers = {r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger'"
        ).fetchall()}
        assert {"audit_no_update", "rev_immutable", "intake_raw_immutable"} <= triggers
        # 注册表已注入
        assert con.execute("SELECT COUNT(*) FROM reg_type").fetchone()[0] == 15
        assert con.execute("SELECT COUNT(*) FROM reg_source_type").fetchone()[0] == 9
        assert con.execute("SELECT COUNT(*) FROM reg_condition_key").fetchone()[0] == 8
    finally:
        con.close()


def test_tc03_negative_invalid_status_and_secret(tmp_path):
    db = _fresh_ukb(tmp_path)
    with pytest.raises(W.UKBWriteError) as exc:
        W.commit_entry(db, _payload(), status="active")
    assert exc.value.code == "INVALID_STATUS"

    with pytest.raises(W.UKBWriteError) as exc2:
        W.commit_entry(db, _payload("泄露测试 sk-abcdefghijklmnop123456"), status="trial")
    assert exc2.value.code == "BLIND_OR_SECRET_LEAK"

    with pytest.raises(W.UKBWriteError) as exc3:
        W.commit_entry(db, _payload("Bearer eyJhbGciOiJIUzI1NiJ9abcdefgh"), status="trial")
    assert exc3.value.code == "BLIND_OR_SECRET_LEAK"

    # candidate / quarantined 允许
    r1 = W.commit_entry(db, _payload("候选卡"), status="candidate")
    assert r1["ok"] and r1["status"] == "candidate"
    r2 = W.commit_entry(db, _payload("隔离卡"), status="quarantined")
    assert r2["ok"] and r2["status"] == "quarantined"


def test_tc03_active_protection_and_audit_chain(tmp_path):
    db = _fresh_ukb(tmp_path)
    original = _payload("原始生效规则", entry_key="rule-active-001")
    created = W.commit_entry(db, original, status="trial", submitter="tester")
    entry_id = created["entry_id"]
    W.promote_entry(db, entry_id, status="active", actor="admin:test", note="publish")

    con = open_ukb(db, readonly=False)
    try:
        before_revs = con.execute(
            "SELECT COUNT(*) FROM entry_revision WHERE entry_id=?", (entry_id,)
        ).fetchone()[0]
        before_head = con.execute("SELECT head_rev FROM entry WHERE entry_id=?", (entry_id,)).fetchone()[0]
        before_title = con.execute(
            "SELECT title FROM entry_revision WHERE rev_id=?", (before_head,)
        ).fetchone()[0]
    finally:
        con.close()

    revise = _payload("试图覆盖生效规则", entry_key="rule-active-001")
    result = W.commit_entry(db, revise, status="trial", submitter="tester")
    assert result["ok"] is True
    assert result["protected_active"] is True
    assert result["action"] == "queued_for_active_review"
    assert result["status"] == "queued"
    assert result["entry_id"] == entry_id
    assert result["protected_status"] == "active"

    con = open_ukb(db, readonly=False)
    try:
        after_revs = con.execute(
            "SELECT COUNT(*) FROM entry_revision WHERE entry_id=?", (entry_id,)
        ).fetchone()[0]
        after_head = con.execute("SELECT head_rev FROM entry WHERE entry_id=?", (entry_id,)).fetchone()[0]
        after_title = con.execute(
            "SELECT title FROM entry_revision WHERE rev_id=?", (after_head,)
        ).fetchone()[0]
        assert after_revs == before_revs == 1
        assert after_head == before_head
        assert after_title == before_title == "原始生效规则"

        intake = con.execute(
            "SELECT * FROM intake WHERE intake_id=?", (result["intake_id"],)
        ).fetchone()
        assert intake["state"] == "queued"
        assert intake["target_entry_id"] == entry_id
        assert intake["raw_hash"]

        audited = con.execute(
            "SELECT COUNT(*) FROM audit_log WHERE action='entry.active_protected' AND object_id=?",
            (entry_id,),
        ).fetchone()[0]
        assert audited == 1

        # 审计哈希链连续
        assert W.verify_audit_chain(con) is True
        rows = con.execute("SELECT * FROM audit_log ORDER BY seq ASC").fetchall()
        assert len(rows) >= 4
        assert rows[0]["prev_hash"] == "0" * 64
        prev = "0" * 64
        for row in rows:
            record = "|".join([prev, row["ts"], row["actor"], row["action"],
                               row["object_kind"], row["object_id"], row["detail_json"]])
            assert row["prev_hash"] == prev
            assert row["hash"] == W._sha256(record)
            prev = row["hash"]
    finally:
        con.close()


# ------------------------------------------------------------------ TC-04
def test_tc04_gap_merge_cross_phrasing(tmp_path):
    db = _fresh_ukb(tmp_path)
    tokens1 = G.concept_tokens("求极限时忽略分母为零")
    tokens2 = G.concept_tokens("分式极限没有讨论分母为0的限制")
    assert "@math_domain_bound" in tokens1
    assert "@math_domain_bound" in tokens2
    assert "数学" not in G.concept_tokens("数学 题目 极限")

    g1 = G.upsert_gap(db, {
        "domain": "math2", "gap_kind": "blocker",
        "title": "求极限时忽略分母为零",
        "goal": "先检查定义域与分母",
        "missing_mechanism": "忘记检查分母为零",
    })
    assert g1["action"] == "gap_created" and g1["hit_count"] == 1
    g2 = G.upsert_gap(db, {
        "domain": "math2", "gap_kind": "blocker",
        "title": "分式极限没有讨论分母为0的限制",
        "goal": "确认分母不为零",
        "missing_mechanism": "分母为零的条件没分析",
    })
    assert g2["action"] == "gap_updated"
    assert g2["gap_id"] == g1["gap_id"]
    assert g2["hit_count"] == 2

    # 不同非空锚点严禁合并
    a1 = G.upsert_gap(db, {
        "domain": "math2", "gap_kind": "blocker", "title": "前提条件核查不稳",
        "goal": "核查前提", "missing_mechanism": "前提条件漏检",
        "mechanism_anchor": "cog:boundary_condition_audit",
    })
    a2 = G.upsert_gap(db, {
        "domain": "math2", "gap_kind": "blocker", "title": "前提条件核查不稳",
        "goal": "核查前提", "missing_mechanism": "前提条件漏检",
        "mechanism_anchor": "strat:sunk_cost_stop_loss",
    })
    assert a1["gap_id"] != a2["gap_id"]

    # slugify 保留中文
    assert "二重积分" in G.slugify("二重积分 极坐标!! 定限")


def test_tc04_evolve_four_paths_and_auto_resolve(tmp_path):
    db = _fresh_ukb(tmp_path)
    gap = G.upsert_gap(db, {
        "domain": "math2", "gap_kind": "blocker",
        "title": "求极限时忽略分母为零",
        "goal": "先检查定义域与分母",
        "missing_mechanism": "忘记检查分母为零",
    })

    def _entry_payload(title: str, **fields):
        f = {"goal": "分式极限稳定拿分", "steps": ["写分母不为零", "判未定式", "等价替换", "回代验证"]}
        f.update(fields)
        return {
            "type_id": "procedure", "title": title, "fields": f,
            "sources": [{"source_type_id": "designated_textbook", "title": "高数教材",
                         "locator": "textbook-ch1-limit"}],
        }

    # Path D: 新建主题卡并自动填坑
    ev1 = G.evolve_knowledge(db, {
        "domain": "math2", "pillar": "method", "topic_slug": gap["topic_slug"],
        "cognitive_gain": "new_method_or_insight",
        "entry_payload": _entry_payload("分式极限先查分母为零"),
    })
    assert ev1["ok"] and ev1["evolution_action"] == "created_topic_card"
    assert gap["gap_id"] in ev1["resolved_gaps"]
    con = open_ukb(db, readonly=False)
    try:
        row = con.execute("SELECT * FROM ukb_gap WHERE gap_id=?", (gap["gap_id"],)).fetchone()
        assert row["status"] == "resolved"
        assert row["resolved_by_entry_id"] == ev1["entry_id"]
        state = con.execute("SELECT * FROM ukb_topic_state WHERE entry_id=?", (ev1["entry_id"],)).fetchone()
        assert state is not None and state["pillar"] == "method"
    finally:
        con.close()

    # Path B: 融合进已存在主题卡（同 topic_slug）
    ev2 = G.evolve_knowledge(db, {
        "domain": "math2", "pillar": "method", "topic_slug": gap["topic_slug"],
        "cognitive_gain": "method_refinement",
        "task_ref": "task-merge-1",
        "entry_payload": _entry_payload("分式极限先查分母为零（补充回代校验）"),
    })
    assert ev2["evolution_action"] == "merged_into_topic_card"
    assert ev2["entry_id"] == ev1["entry_id"]
    assert ev2["rev_no"] == 2

    # Path A: 验证既有主题卡
    ev3 = G.evolve_knowledge(db, {
        "domain": "math2", "pillar": "method", "topic_slug": gap["topic_slug"],
        "cognitive_gain": "none", "task_ref": "task-verify-1",
    })
    assert ev3["evolution_action"] == "verified_existing"
    assert ev3["entry_id"] == ev1["entry_id"]
    assert ev3["verified_tasks_count"] >= 1

    # Path C: 边界冲突 → 分化新卡 + contradicts 关系
    ev4 = G.evolve_knowledge(db, {
        "domain": "math2", "pillar": "method", "topic_slug": gap["topic_slug"],
        "cognitive_gain": "boundary_or_pitfall", "boundary_conflict": True,
        "entry_payload": _entry_payload("分母为零时不可约分的例外情形"),
    })
    assert ev4["evolution_action"] == "differentiated_boundary"
    assert ev4["entry_id"] != ev1["entry_id"]
    con = open_ukb(db, readonly=False)
    try:
        rel = con.execute(
            "SELECT * FROM relation WHERE src_entry=? AND rel_id='contradicts' AND dst_entry=?",
            (ev4["entry_id"], ev1["entry_id"]),
        ).fetchone()
        assert rel is not None
    finally:
        con.close()


def test_tc04_trial_rounds_promotion_and_revoke(tmp_path):
    db = _fresh_ukb(tmp_path)
    thresholds = load_advisory_thresholds()["ukb_evolution"]
    assert thresholds["trial_validation_rounds"] == 3

    e1 = W.commit_entry(db, _payload("5A 经验卡"), status="trial", submitter="tester")
    eid = e1["entry_id"]
    r1 = G.validate_trial_round(db, entry_id=eid, round_ref="round-1", outcome="pass")
    assert r1["status"] == "trial" and r1["verified_rounds"] == 1 and not r1["promoted"]
    r1_dup = G.validate_trial_round(db, entry_id=eid, round_ref="round-1", outcome="pass")
    assert r1_dup["verified_rounds"] == 1  # 同轮幂等
    r2 = G.validate_trial_round(db, entry_id=eid, round_ref="round-2", outcome="pass")
    assert r2["status"] == "trial" and r2["verified_rounds"] == 2
    r3 = G.validate_trial_round(db, entry_id=eid, round_ref="round-3", outcome="pass")
    assert r3["status"] == "active" and r3["promoted"] is True
    assert r3["verified_rounds"] == 3
    con = open_ukb(db, readonly=False)
    try:
        entry = con.execute("SELECT * FROM entry WHERE entry_id=?", (eid,)).fetchone()
        assert entry["status"] == "active"
        assert entry["status_note"] == "ai_auto_approved"
        tag = con.execute(
            """SELECT t.slug FROM entry_tag et JOIN tag t ON t.tag_id=et.tag_id
               WHERE et.entry_id=? AND t.facet_id='consumer' AND t.slug='ai-auto-approved'""",
            (eid,),
        ).fetchone()
        assert tag is not None
    finally:
        con.close()

    # 任一轮 fail 即 revoked
    e2 = W.commit_entry(db, _payload("5A 待验证卡2"), status="trial", submitter="tester")
    f1 = G.validate_trial_round(db, entry_id=e2["entry_id"], round_ref="r-1", outcome="pass")
    assert f1["status"] == "trial"
    f2 = G.validate_trial_round(db, entry_id=e2["entry_id"], round_ref="r-2", outcome="fail", note="模考误用")
    assert f2["status"] == "revoked" and f2["action"] == "revoked" and not f2["promoted"]
    con = open_ukb(db, readonly=False)
    try:
        assert con.execute("SELECT status FROM entry WHERE entry_id=?", (e2["entry_id"],)).fetchone()[0] == "revoked"
    finally:
        con.close()
    with pytest.raises(W.UKBWriteError) as exc:
        G.validate_trial_round(db, entry_id=e2["entry_id"], round_ref="r-3", outcome="pass")
    assert exc.value.code == "NOT_TRIAL"


def test_tc04_bridge_ignition_and_zero_false_trigger(tmp_path):
    db = _fresh_ukb(tmp_path)
    b1 = G.register_bridge_binding(
        db, mechanism_anchor="strat:sunk_cost_stop_loss", spoke_domain="math2",
        ref_id="e_math_1", title="数学选填止损 5 分钟", pillar="method",
    )
    assert b1["status"] == "candidate" and b1["ignited"] is False
    assert b1["spoke_domains"] == ["math2"]
    b2 = G.register_bridge_binding(
        db, mechanism_anchor="strat:sunk_cost_stop_loss", spoke_domain="eng2",
        ref_id="e_eng_1", title="英语阅读单篇限时止损", pillar="method",
    )
    assert b2["status"] == "active" and b2["ignited"] is True
    assert b2["bridge_id"] == b1["bridge_id"]
    assert b2["spoke_domains"] == ["eng2", "math2"]

    con = open_ukb(db, readonly=False)
    try:
        row = con.execute("SELECT * FROM ukb_bridge WHERE bridge_id=?", (b1["bridge_id"],)).fetchone()
        assert row["status"] == "active"
        assert json.loads(row["domains_json"]) == ["eng2", "math2"]
    finally:
        con.close()

    # 无关日常查询零误触
    assert G.consult_bridges(db, "今天食堂吃什么") == []
    # 明确触发词命中
    hits = G.consult_bridges(db, "这道题卡住了要不要止损跳过", domain="math2", mode="rescue")
    assert len(hits) >= 1
    assert hits[0]["mechanism_anchor"] == "strat:sunk_cost_stop_loss"
    assert any(p["spoke_domain"] == "eng2" for p in hits[0]["peer_examples"])
    # 显式锚点直接命中
    hits_explicit = G.consult_bridges(db, "任意问题", mechanism_anchor="strat:sunk_cost_stop_loss")
    assert len(hits_explicit) == 1
