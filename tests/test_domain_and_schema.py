"""TC-01（领域数据包与建议阈值）与 TC-02（业务状态库 26 表 Schema 与反幻觉硬约束）。"""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.db.connection import APP_TABLES, connect, init_app_db, list_tables  # noqa: E402
from backend.settings import DEFAULT_PACK_PATH, DEFAULT_THRESHOLDS_PATH  # noqa: E402


# ------------------------------------------------------------------ TC-01
def test_tc01_domain_pack_structure():
    pack = json.loads(DEFAULT_PACK_PATH.read_text(encoding="utf-8"))
    assert pack["pack_id"] == "kaoyan-ukb-pack/1.0"

    # 6 大类
    categories = pack["categories"]
    assert len(categories) == 6
    assert {c["category_id"] for c in categories} == {
        "rules", "memory", "syllabus", "exams", "templates", "references"
    }
    for c in categories:
        assert c["types"], c["category_id"]

    # 4 组盲测预设
    presets = pack["blind_presets"]
    assert set(presets.keys()) == {
        "normal_study", "socratic_hint", "feynman_challenger", "mock_exam_strict"
    }
    assert presets["normal_study"]["exclude_categories"] == []
    assert presets["normal_study"]["include_trial"] is True
    assert presets["socratic_hint"]["exclude_categories"] == ["exams"]
    assert presets["feynman_challenger"]["exclude_categories"] == ["templates"]
    assert set(presets["mock_exam_strict"]["exclude_categories"]) == {
        "syllabus", "exams", "templates", "memory"
    }
    assert presets["mock_exam_strict"]["include_trial"] is False

    # registry：14 域 / 7 阶段 / 8 条件键 / 9 源类型
    reg = pack["registry"]
    assert len(reg["domains"]) == 14 and len(set(reg["domains"])) == 14
    assert {"math1", "math2", "math3", "math396", "math199", "eng1", "eng2",
            "politics", "major_408", "major_312", "major_333", "major_custom",
            "macro_policy", "reexam_adjust"} == set(reg["domains"])
    assert len(reg["stages"]) == 7
    assert {"choose", "foundation", "intensive", "real_exam", "sprint", "reexam", "adjust"} == set(reg["stages"])
    assert len(reg["condition_keys"]) == 8
    assert {k["key_id"] for k in reg["condition_keys"]} == {
        "exam_cycle", "math_type", "eng_type", "source_tier",
        "school_code", "major_code", "difficulty", "exam_weight_tier"
    }
    assert len(reg["source_types"]) == 9
    for st in reg["source_types"]:
        assert isinstance(st["default_grade"], int) and 0 <= st["default_grade"] <= 9
    grades = {st["source_type_id"]: st["default_grade"] for st in reg["source_types"]}
    assert grades["official_syllabus"] == 9
    assert grades["candidate_experience"] == 3

    # growth_lexicon：shell_words / 16 概念簇 / 12 锚点
    lex = pack["growth_lexicon"]
    assert lex["shell_words"]["en"] and lex["shell_words"]["zh"]
    families = lex["mechanism_families"]
    assert len(families) == 16
    assert all(k.startswith("@") for k in families)
    for fam, words in families.items():
        assert len(words) >= 4, fam
    anchors = lex["controlled_mechanism_anchors"]
    assert len(anchors) == 12
    for name, spec in anchors.items():
        assert spec["substrate"] in ("mathematical", "linguistic", "cognitive", "strategy"), name
        assert str(spec["disqualifier"]).strip(), f"{name} disqualifier empty"
        assert len(spec["role_slots"]) >= 2, f"{name} role_slots < 2"
        assert len(spec["triggers"]) >= 2, f"{name} triggers too few"
        assert str(spec["invariant_or_recipe"]).strip()
        assert str(spec["abstract_principle"]).strip()


def test_tc01_advisory_thresholds():
    thresholds = json.loads(DEFAULT_THRESHOLDS_PATH.read_text(encoding="utf-8"))
    weights = thresholds["daily_score_weights"]
    assert {"execution", "focus", "net_gain", "habits", "reflection"} <= set(weights.keys())
    assert sum(weights.values()) == 100
    assert thresholds["stage_gate_hint_score"] == 65
    assert thresholds["math_stoploss_minutes"] == {"choice_fill": 5, "calculation": 15}
    assert thresholds["english_reading_pace_minutes"] == 20
    evo = thresholds["ukb_evolution"]
    assert evo["trial_validation_rounds"] == 3
    assert evo["auto_gap_hit_threshold"] == 2
    assert evo["conquered_pass_streak"] == 3
    hints = thresholds["fake_effort_hints"]
    assert hints["consecutive_zero_practice_days"] == 3
    assert hints["low_completion_replan_days"] == 3


# ------------------------------------------------------------------ TC-02
def test_tc02_app_schema_26_tables_and_pragmas(tmp_path):
    db_path = tmp_path / "app_state.sqlite"
    init_app_db(db_path)
    con = connect(db_path)
    try:
        tables = list_tables(con)
        assert len(tables) == 26, tables
        assert set(tables) == set(APP_TABLES)
        assert con.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert con.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        # 关键表存在反幻觉约束
        ddl = con.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='admission_yearly_facts'"
        ).fetchone()[0]
        assert "length(trim(source_ref)) > 0" in ddl
        assert "L1_official" in ddl and "L2_public_stats" in ddl and "L3_candidate_exp" in ddl
    finally:
        con.close()


def test_tc02_negative_source_ref_and_tier(tmp_path):
    db_path = tmp_path / "app_state.sqlite"
    init_app_db(db_path)
    con = connect(db_path)
    try:
        con.execute(
            "INSERT INTO users(user_id,username,display_name,role,created_at) VALUES ('u1','tester','测试','student','2026-12-24')"
        )
        con.execute(
            "INSERT INTO schools_catalog(school_code,school_name,province,zone,tier_tags_json,heat_level) "
            "VALUES ('90001','测试大学','北京','A','[]',3)"
        )
        con.execute(
            "INSERT INTO school_major_offerings(id,school_code,major_code,major_name,degree_type,exam_subjects_json,has_reexam_warning) "
            "VALUES ('off_test','90001','085404','计算机技术','professional','[]',0)"
        )
        con.commit()
        base = {
            "id": "fact_bad_ref", "offering_id": "off_test", "exam_cycle": 2027,
            "enroll_quota_excl_tui": 10, "score_line_total": 360,
            "score_line_single_min": 55, "reexam_ratio": 1.5,
            "source_tier": "L1_official", "source_ref": "   ",
        }
        cols = ", ".join(base.keys())
        placeholders = ", ".join("?" for _ in base)
        with pytest.raises(sqlite3.IntegrityError):
            con.execute(f"INSERT INTO admission_yearly_facts({cols}) VALUES ({placeholders})", tuple(base.values()))
        con.rollback()

        bad_tier = dict(base, id="fact_bad_tier", source_tier="L9_rumor", source_ref="研招网公告")
        with pytest.raises(sqlite3.IntegrityError):
            con.execute(f"INSERT INTO admission_yearly_facts({cols}) VALUES ({placeholders})", tuple(bad_tier.values()))
        con.rollback()

        ok = dict(base, id="fact_ok", source_ref="研招网 2027 招生目录")
        con.execute(f"INSERT INTO admission_yearly_facts({cols}) VALUES ({placeholders})", tuple(ok.values()))
        con.commit()
        assert con.execute("SELECT COUNT(*) FROM admission_yearly_facts").fetchone()[0] == 1
    finally:
        con.close()
