"""TC-11..TC-14：个人资料扩展、知识库中心管理 API 与全模块框架支撑 API。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.db.seed_demo import (  # noqa: E402
    PUBLIC_EXAMS_ENTRY_ID,
    PUBLIC_SYLLABUS_ENTRY_ID,
    ensure_data_initialized,
)
from backend.settings import DEFAULT_THRESHOLDS_PATH  # noqa: E402


@pytest.fixture()
def seeded_root(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOYAN_DATA_ROOT", str(tmp_path))
    ensure_data_initialized(tmp_path)
    return tmp_path


@pytest.fixture()
def client(seeded_root, monkeypatch):
    from fastapi.testclient import TestClient
    from backend.main import app

    with TestClient(app) as c:
        yield c


# ------------------------------------------------------------------ TC-11
def test_tc11_profile_persistence_export_and_feedback(client, seeded_root):
    r = client.get("/api/profile")
    assert r.status_code == 200
    prof = r.json()
    assert prof["user_id"] == "u_demo"
    assert prof["nickname"] == "知夏"
    assert prof["math_type"] == "math2" and prof["eng_type"] == "eng2"
    assert prof["identity_type"] == "fresh"
    assert prof["account_mode"] == "local_user"
    assert set(prof["booklist"].keys()) == {"math", "english", "politics", "major"}
    assert len(prof["target_schools"]) >= 3
    assert prof["thresholds"]["stage_gate_hint_score"] == 65
    assert prof["thresholds"]["daily_score_weights"]["execution"] == 25

    update_payload = {
        "nickname": "知夏·二战版",
        "identity_type": "second_war",
        "math_type": "math1",
        "eng_type": "eng1",
        "major_code": "085404",
        "is_cross_exam": True,
        "target_date": "2028-12-23",
        "daily_minutes": 600,
        "exam_cycle": 2028,
        "anxiety_level": 3,
        "undergrad_school": "江南理工大学",
        "undergrad_major": "软件工程",
        "cet4_score": 560,
        "cet6_score": 512,
        "golden_hours": "上午 08:00-11:00",
        "explanation_level": "intuitive",
        "scenario_mode": "second_war_blind",
        "major_mode": "408",
        "booklist": {
            "math": {"textbook": "高等数学同济上下册", "workbook": "1800题"},
            "english": {"textbook": "考研英语真题超精读", "workbook": "阅读专项 80 篇"},
            "politics": {"textbook": "核心考案", "workbook": "1000题"},
            "major": {"textbook": "计算机组成原理唐朔飞", "workbook": "408 真题分类精讲"},
        },
    }
    r = client.put("/api/profile", json=update_payload)
    assert r.status_code == 200, r.text
    updated = r.json()
    assert updated["nickname"] == "知夏·二战版"
    assert updated["identity_type"] == "second_war"
    assert updated["math_type"] == "math1" and updated["eng_type"] == "eng1"
    assert updated["daily_minutes"] == 600 and updated["exam_cycle"] == 2028
    assert updated["is_cross_exam"] in (1, True)
    assert updated["undergrad_school"] == "江南理工大学"
    assert updated["undergrad_major"] == "软件工程"
    assert updated["cet4_score"] == 560 and updated["cet6_score"] == 512
    assert updated["golden_hours"] == "上午 08:00-11:00"
    assert updated["explanation_level"] == "intuitive"
    assert updated["scenario_mode"] == "second_war_blind"
    assert updated["major_mode"] == "408"
    assert updated["booklist"]["math"]["textbook"] == "高等数学同济上下册"
    assert updated["booklist"]["politics"]["workbook"] == "1000题"

    # 二次读取一致
    again = client.get("/api/profile").json()
    assert again["nickname"] == "知夏·二战版"
    assert again["math_type"] == "math1"
    assert again["scenario_mode"] == "second_war_blind"
    assert again["booklist"]["major"]["textbook"] == "计算机组成原理唐朔飞"

    ext_path = seeded_root / "users" / "u_demo" / "profile_ext.json"
    assert ext_path.is_file()
    ext_disk = json.loads(ext_path.read_text(encoding="utf-8"))
    assert ext_disk["scenario_mode"] == "second_war_blind"
    assert ext_disk["booklist"]["english"]["workbook"] == "阅读专项 80 篇"
    assert ext_disk["account_mode"] == "local_user"

    # 非法枚举拒绝
    bad = client.put("/api/profile", json={"identity_type": "alien"})
    assert bad.status_code == 400
    assert bad.json()["error"] == "FIELD_ENUM"

    # 阈值覆盖写入用户目录且不污染仓库默认模板
    default_before = DEFAULT_THRESHOLDS_PATH.read_text(encoding="utf-8")
    r = client.put("/api/profile/thresholds", json={
        "stage_gate_hint_score": 72,
        "daily_score_weights": {"execution": 30},
        "math_stoploss_minutes": {"calculation": 18},
        "english_reading_pace_minutes": 22,
        "ukb_evolution": {"trial_validation_rounds": 3},
        "fake_effort_hints": {"consecutive_zero_practice_days": 4},
    })
    assert r.status_code == 200, r.text
    threshold_res = r.json()
    merged = threshold_res["thresholds"]
    assert merged["stage_gate_hint_score"] == 72
    assert merged["daily_score_weights"]["execution"] == 30
    assert merged["daily_score_weights"]["focus"] == 20  # 未覆盖项保留默认
    assert merged["math_stoploss_minutes"]["calculation"] == 18
    assert merged["math_stoploss_minutes"]["choice_fill"] == 5
    assert merged["english_reading_pace_minutes"] == 22
    assert merged["fake_effort_hints"]["consecutive_zero_practice_days"] == 4
    assert DEFAULT_THRESHOLDS_PATH.read_text(encoding="utf-8") == default_before

    override_path = seeded_root / "users" / "u_demo" / "thresholds_override.json"
    assert override_path.is_file()
    override_disk = json.loads(override_path.read_text(encoding="utf-8"))
    assert override_disk["stage_gate_hint_score"] == 72
    assert DEFAULT_THRESHOLDS_PATH.read_text(encoding="utf-8") == default_before

    prof_after = client.get("/api/profile").json()
    assert prof_after["thresholds"]["stage_gate_hint_score"] == 72
    assert prof_after["thresholds"]["english_reading_pace_minutes"] == 22
    # 阈值在实际工作台也生效
    mw = client.get("/api/math/workspace").json()
    assert mw["stoploss_minutes"]["calculation"] == 18

    # 全量导出
    r = client.get("/api/profile/export")
    assert r.status_code == 200
    cd = r.headers.get("content-disposition", "")
    assert "attachment" in cd.lower() and ".json" in cd.lower()
    backup = r.json()
    for key in ("profile", "target_schools", "tasks", "habits", "reviews",
                "errors", "vocab_progress", "personal_ukb"):
        assert key in backup, f"导出缺失 {key}"
    assert backup["profile"]["nickname"] == "知夏·二战版"
    assert len(backup["tasks"]) >= 6 and len(backup["errors"]) >= 3
    assert backup["personal_ukb"]["personal"]["rules"]

    # 反馈落盘 jsonl
    r = client.post("/api/feedback", json={
        "category": "功能建议", "content": "希望增加复试口语跟读调速。", "contact": "student@example.test",
    })
    assert r.status_code == 200
    fb = r.json()
    assert fb["ok"] is True and fb["id"] and fb["status"]
    fb_path = seeded_root / "users" / "u_demo" / "feedback.jsonl"
    assert fb_path.is_file()
    lines = [ln for ln in fb_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert any("希望增加复试口语跟读调速" in ln for ln in lines)
    assert json.loads(lines[-1])["id"] == fb["id"]

    # 负向：空反馈拒绝
    assert client.post("/api/feedback", json={"content": "  "}).status_code == 400


# ------------------------------------------------------------------ TC-12
def test_tc12_kb_center_overview_entries_and_blind_scope(client):
    r = client.get("/api/kb/overview")
    assert r.status_code == 200, r.text
    ov = r.json()
    assert ov["public"]["total"] > 0 and ov["personal"]["total"] > 0
    assert set(ov["public"]["categories"].keys()) == {
        "rules", "memory", "syllabus", "exams", "templates", "references",
    }
    assert set(ov["personal"]["pillars"].keys()) == {"method", "insight", "pitfall"}
    assert sum(ov["personal"]["pillars"].values()) > 0
    assert ov["personal"]["gaps"]["open"] >= 1
    assert ov["personal"]["bridges"]["active"] >= 1
    assert isinstance(ov["intake_pending"], int)

    # 列表过滤
    r = client.get("/api/kb/entries", params={"scope": "all"})
    assert r.status_code == 200
    body = r.json()
    entries = body["entries"]
    assert len(entries) >= 5
    assert all("entry_id" in e and "title" in e and "category" in e for e in entries)
    assert {e["scope"] for e in entries} <= {"public", "personal"}

    r = client.get("/api/kb/entries", params={"scope": "public", "category": "rules"})
    rules_entries = r.json()["entries"]
    assert rules_entries and all(e["scope"] == "public" and e["category"] == "rules" for e in rules_entries)

    r = client.get("/api/kb/entries", params={"scope": "personal"})
    assert all(e["scope"] == "personal" for e in r.json()["entries"])

    r = client.get("/api/kb/entries", params={"scope": "public", "domain": "math2", "query": "极限"})
    filtered = r.json()["entries"]
    assert filtered, "domain+query 应命中数学极限相关条目"
    assert all("math2" in e.get("domains", []) for e in filtered)

    # 详情含 K3/K4/来源/条件/关系/修订历史
    r = client.get(f"/api/kb/entries/{PUBLIC_SYLLABUS_ENTRY_ID}", params={"scope": "public"})
    assert r.status_code == 200, r.text
    detail = r.json()
    assert detail["entry_id"] == PUBLIC_SYLLABUS_ENTRY_ID
    assert detail["fields"] and detail["category"]
    for key in ("sources", "conditions", "relations", "revision_history", "attachments"):
        assert key in detail and isinstance(detail[key], list)

    # 盲测越界：列表过滤 + 详情 403 OUT_OF_BLIND_SCOPE
    r = client.get("/api/kb/entries", params={"scope": "all", "blind_preset": "mock_exam_strict"})
    mock_entries = r.json()["entries"]
    excluded = {"syllabus", "exams", "templates", "memory"}
    assert mock_entries
    assert all(e["category"] not in excluded for e in mock_entries)
    assert set(r.json()["excluded_categories"]) == excluded

    r = client.get(
        f"/api/kb/entries/{PUBLIC_EXAMS_ENTRY_ID}",
        params={"blind_preset": "mock_exam_strict"},
    )
    assert r.status_code == 403, r.text
    err = r.json()
    assert err["error"] == "OUT_OF_BLIND_SCOPE"
    assert "exams" in err["excluded_categories"]

    # 新建个人知识卡强制 trial
    create_payload = {
        "type_id": "lesson",
        "title": "TC12 新建个人知识卡：定限前先画区域草图",
        "fields": {
            "context": "二重积分换序时上下限写反",
            "risk": "未画区域就套公式",
            "fix": "先在草稿区画边界曲线，再从 X 型或 Y 型定限。",
        },
        "domain": "math2",
        "category": "memory",
        "tags": [{"facet": "topic", "tag": "double_integral"}],
    }
    r = client.post("/api/kb/entries", json=create_payload)
    assert r.status_code == 200, r.text
    created = r.json()
    assert created["ok"] is True and created["entry_id"]
    assert created["status"] == "trial"
    new_id = created["entry_id"]

    r = client.get(f"/api/kb/entries/{new_id}")
    assert r.status_code == 200
    new_detail = r.json()
    assert new_detail["status"] == "trial"
    assert new_detail["found_in"] == "personal"
    assert new_detail["category"] == "memory"
    assert new_detail["title"] == create_payload["title"]

    # 列表可查
    r = client.get("/api/kb/entries", params={"scope": "personal", "query": "TC12 新建个人知识卡"})
    assert any(e["entry_id"] == new_id and e["status"] == "trial" for e in r.json()["entries"])

    # 负向：显式 status=active 必须 400 INVALID_STATUS
    active_payload = dict(create_payload)
    active_payload["title"] = "TC12 非法直写 active 卡"
    active_payload["status"] = "active"
    r = client.post("/api/kb/entries", json=active_payload)
    assert r.status_code == 400, r.text
    assert r.json()["error"] == "INVALID_STATUS"

    # 负向：非法类型
    r = client.post("/api/kb/entries", json={
        "type_id": "failure_pattern", "title": "非法手动类型", "domain": "math2",
        "fields": {"signature": "x"},
    })
    assert r.status_code == 400 and r.json()["error"] == "TYPE_INVALID"


# ------------------------------------------------------------------ TC-13
def test_tc13_compile_doc_living_graph_trials_and_context_preview(client):
    # 文档编译
    content = (
        "# 第 1 节 进程与 PCB\n"
        "进程是资源分配的基本单位，PCB 是进程存在的唯一标志。\n\n"
        "## 第 2 节 线程与调度\n"
        "线程是 CPU 调度的基本单位，同一进程内线程共享地址空间。\n\n"
        "## 第 3 节 同步与互斥\n"
        "互斥信号量初值通常为 1，同步信号量初值由资源数决定。\n"
    )
    r = client.post("/api/kb/compile-doc", json={
        "filename": "TC13_操作系统_第3章.md",
        "subject_domain": "major_408",
        "extract_mode": "text",
        "content_text": content,
    })
    assert r.status_code == 200, r.text
    comp = r.json()
    assert comp["ok"] is True
    assert comp["compiled_nodes_count"] >= 3
    assert comp["entry_id"] and comp["import_id"]
    entry_id = comp["entry_id"]

    r = client.get(f"/api/kb/entries/{entry_id}", params={"scope": "personal"})
    assert r.status_code == 200, r.text
    doc_entry = r.json()
    assert doc_entry["status"] == "trial"
    assert doc_entry["type_id"] == "document"
    assert doc_entry["fields"]["compiled_nodes"] == comp["compiled_nodes_count"]
    assert doc_entry["fields"]["source_file"] == "TC13_操作系统_第3章.md"

    # 导入记录写入数据表并能被专业课工坊看到
    major_ws = client.get("/api/major/workspace").json()
    assert any(imp["filename"] == "TC13_操作系统_第3章.md" and imp["status"] == "ready"
               for imp in major_ws["imports"])

    # 动态生长图谱
    r = client.get("/api/kb/living-graph")
    assert r.status_code == 200, r.text
    graph = r.json()
    assert graph["topic_states"]
    assert all(t["pillar"] in ("method", "insight", "pitfall") for t in graph["topic_states"])
    assert graph["gaps"]["open"] and graph["open_gaps"]
    assert isinstance(graph["gaps"]["resolved"], list)
    assert graph["bridges"]
    for b in graph["bridges"]:
        assert b["status"] in ("active", "candidate")
        assert "bindings" in b and "role_definition" not in b
        assert "disqualifier" in b and b["disqualifier"]
    assert graph["bridge_counts"]["active"] >= 1
    assert graph["bridge_counts"]["candidate"] >= 1

    # 5A 3 轮验证：连过 3 轮自动晋升 active + ai_auto_approved
    r = client.post("/api/kb/entries", json={
        "type_id": "procedure",
        "title": "TC13 三轮回晋升验证卡：极坐标定限四步法",
        "fields": {"goal": "稳定定限", "steps": ["画区域", "定射线", "定角度", "写面积元"]},
        "domain": "math2",
        "category": "syllabus",
    })
    assert r.status_code == 200, r.text
    trial_id = r.json()["entry_id"]
    assert r.json()["status"] == "trial"

    for idx, ref in enumerate(("r1", "r2", "r3"), start=1):
        r = client.post(f"/api/kb/trials/{trial_id}/validate", json={
            "round_ref": ref, "outcome": "pass", "note": f"第 {idx} 轮独立验证通过",
        })
        assert r.status_code == 200, r.text
        vr = r.json()
        assert vr["ok"] is True
        assert vr["verified_rounds"] == idx
        assert vr["required_rounds"] == 3
        if idx < 3:
            assert vr["promoted"] is False and vr["status"] == "trial"
        else:
            assert vr["promoted"] is True and vr["status"] == "active"
            assert vr["provenance"] == "ai_auto_approved"

    detail = client.get(f"/api/kb/entries/{trial_id}", params={"scope": "personal"}).json()
    assert detail["status"] == "active"
    assert detail["status_note"] == "ai_auto_approved"
    assert any(t["facet"] == "consumer" and t["slug"] == "ai-auto-approved" for t in detail["tags"])

    # 负向：fail 轮直接 revoked
    r = client.post("/api/kb/entries", json={
        "type_id": "rule",
        "title": "TC13 驳回验证卡：未验定理前提",
        "fields": {"statement": "使用中值定理前必须检查三条件"},
        "domain": "math2",
        "category": "rules",
    })
    assert r.status_code == 200
    fail_id = r.json()["entry_id"]
    r = client.post(f"/api/kb/trials/{fail_id}/validate", json={
        "round_ref": "fail_1", "outcome": "fail", "note": "验证失败",
    })
    assert r.status_code == 200
    assert r.json()["status"] == "revoked" and r.json()["promoted"] is False
    assert client.get(f"/api/kb/entries/{fail_id}", params={"scope": "personal"}).status_code == 404

    # 盲测四槽位上下文预览
    r = client.post("/api/kb/context-preview", json={
        "user_id": "u_demo", "agent_role": "math_tutor",
        "subject_domain": "math2", "query": "二重积分极坐标定限",
        "blind_preset": "mock_exam_strict", "max_chars": 12000,
    })
    assert r.status_code == 200, r.text
    preview = r.json()
    excluded = {"syllabus", "exams", "templates", "memory"}
    assert set(preview["excluded_categories"]) == excluded
    assert preview["context_hash"] and len(preview["context_hash"]) == 64
    assert preview["total_chars"] <= 12000
    for key in ("slot1_hard_constraints", "slot2_target_knowledge",
                "slot3_student_twin", "slot4_drilldown_index"):
        assert key in preview
    assert set(preview["slots"].keys()) == {"slot1", "slot2", "slot3", "slot4"}
    cards = preview["slot2_target_knowledge"].get("topic_cards", [])
    assert cards and all(c["category"] not in excluded for c in cards)
    drill = preview["slot4_drilldown_index"].get("entries", [])
    assert drill and all(e.get("category") not in excluded for e in drill)
    assert preview["slot1_hard_constraints"] and "exam_cycle" in preview["slot1_hard_constraints"]
    assert preview["slot2_target_knowledge"]["excluded_categories"]
    assert preview["slot3_student_twin"]

    # 负向：缺 round_ref 返回 400
    r = client.post(f"/api/kb/trials/{trial_id}/validate", json={"outcome": "pass"})
    assert r.status_code == 400 and r.json()["error"] == "FIELD_MISSING"


# ------------------------------------------------------------------ TC-14
def test_tc14_framework_support_routes_and_legacy_workspaces(client):
    # 新增任务
    r = client.post("/api/tasks", json={
        "slot_type": "deep", "period_label": "晚间 21:00-21:30", "subject": "数学",
        "title": "TC14 新增任务：错题二刷", "est_minutes": 30, "priority_tier": "core",
    })
    assert r.status_code == 200, r.text
    task = r.json()["task"]
    assert task["title"] == "TC14 新增任务：错题二刷"
    assert task["status"] == "pending" and task["slot_type"] == "deep"
    dash = client.get("/api/dashboard").json()
    assert any(t["id"] == task["id"] for t in dash["tasks"])
    # 负向：缺 title / 非法 slot_type
    assert client.post("/api/tasks", json={"slot_type": "deep"}).status_code == 400
    assert client.post("/api/tasks", json={"title": "x", "slot_type": "weird"}).status_code == 400

    # 英语待读导入
    r = client.post("/api/english/reading/import", json={
        "title": "TC14 Imported Passage on Sleep and Memory",
        "source_label": "自导入测试",
        "eng_type": "eng2",
        "content_en": "Sleep consolidates memory and stabilizes what we learn during the day.",
        "difficulty_stars": 4,
    })
    assert r.status_code == 200, r.text
    imp = r.json()
    assert imp["ok"] is True and imp["id"]
    r = client.get("/api/english/workspace", params={"eng_type": "eng2"})
    assert r.status_code == 200
    eng = r.json()
    matched = [it for it in eng["reading_items"] if it["id"] == imp["id"]]
    assert matched and matched[0]["title"].startswith("TC14 Imported Passage")
    assert matched[0]["content_en"].startswith("Sleep consolidates memory")
    assert matched[0]["sentence_analysis"] == [] and matched[0]["logic_map"] == []
    # 负向
    assert client.post("/api/english/reading/import", json={"title": "x", "difficulty_stars": 9}).status_code == 400
    assert client.post("/api/english/reading/import", json={"content_en": "x"}).status_code == 400

    # 主观题存档与评阅槽位
    r = client.post("/api/subjective/submit", json={
        "subject": "eng_trans", "prompt_title": "TC14 翻译提交",
        "user_input": "Researchers have begun to address how digital notes shape attention.",
    })
    assert r.status_code == 200, r.text
    sub = r.json()
    assert sub["ok"] is True and sub["id"] and sub["submission_id"] == sub["id"]
    assert sub["reviewer_role"] and len(sub["rubric_slots"]) >= 3
    assert all(slot["status"] == "pending_review" for slot in sub["rubric_slots"])
    assert sub["submission"]["subject"] == "eng_trans"
    eng2 = client.get("/api/english/workspace", params={"eng_type": "eng2"}).json()
    assert any(s["id"] == sub["id"] for s in eng2["submissions"])
    # 负向
    assert client.post("/api/subjective/submit", json={"subject": "bad_subject"}).status_code == 400

    # 5 个新增聚合路由 + 既有旧路由兼容
    old_pol = client.get("/api/pol-major/workspace")
    assert old_pol.status_code == 200
    assert "politics" in old_pol.json() and "major" in old_pol.json()
    old_er = client.get("/api/exam-reexam/workspace")
    assert old_er.status_code == 200
    assert "sessions" in old_er.json() and "targets" in old_er.json()

    pol = client.get("/api/politics/workspace")
    assert pol.status_code == 200, pol.text
    pj = pol.json()
    assert len(pj["five_subjects"]) == 5
    assert isinstance(pj["timeline"], list)
    assert pj["hat_cards"] and pj["red_black_cards"]
    assert pj["habits"] and pj["errors"] and pj["current_affairs"]
    assert len(pj["recite_stages"]) == 3 and pj["recite_essay"]
    assert set(pj["track_counts"].keys()) == {"A", "B"}
    assert pj["track_counts"]["A"] >= 1 and pj["track_counts"]["B"] >= 1

    major = client.get("/api/major/workspace")
    assert major.status_code == 200, major.text
    mj = major.json()
    assert len(mj["modes"]) >= 3
    assert mj["imports"] and mj["chapters"] and mj["exam_frequency_samples"]
    assert mj["errors"] and mj["essay_submissions"] and mj["code_submissions"]
    assert mj["is_cross_exam"] is True and mj["prerequisite_plan"]

    mock = client.get("/api/mockexam/workspace")
    assert mock.status_code == 200, mock.text
    mkj = mock.json()
    assert len(mkj["templates"]["single_subject"]) == 4
    assert len(mkj["templates"]["two_day_four"]) == 4
    assert mkj["blind_status"]["latest_preset"]
    assert mkj["stoploss"]["math_stoploss_minutes"]
    assert mkj["pacing_heatmap"] and len(mkj["sprint_14_days"]) == 14
    assert mkj["sprint_14_days"][-1]["days_left"] == 1

    reexam = client.get("/api/reexam/workspace")
    assert reexam.status_code == 200, reexam.text
    rj = reexam.json()
    assert rj["estimate_history"] and rj["latest_estimate"]["bands"]
    assert len(rj["resume_template"]["sections"]) >= 4
    assert rj["interview_questions"] and rj["oral_questions"]
    assert rj["etiquette_rules"] and rj["adjustment_rules"]
    assert rj["baseline_facts"] and rj["adjustment_self_check"]["rules"]

    admin = client.get("/api/admin/overview")
    assert admin.status_code == 200, admin.text
    aj = admin.json()
    assert len(aj["agent_role_slots"]) == 10
    assert all(s["status"] == "reserved" for s in aj["agent_role_slots"])
    assert aj["safety_guardrails"] and all(g["status"] == "active" for g in aj["safety_guardrails"])
    assert isinstance(aj["public_intake_queue"], list)
    assert isinstance(aj["recent_agent_runs"], list) and aj["recent_agent_runs"]
