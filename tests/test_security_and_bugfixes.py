"""后端路径穿越防护、多用户操作隔离、双盲上下文规则过滤与个人阈值覆盖回归测试。"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.db.seed_demo import PERSONAL_RULE_PINNED_ID, ensure_data_initialized  # noqa: E402
from backend.kb.context_compiler import compile_context  # noqa: E402
from backend.settings import personal_kb_dir, validate_user_id  # noqa: E402
from backend.ukb_core.facade import KaoyanUkbFacade  # noqa: E402


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOYAN_DATA_ROOT", str(tmp_path))
    ensure_data_initialized(tmp_path)
    from fastapi.testclient import TestClient
    from backend.main import app

    with TestClient(app) as c:
        yield c, tmp_path


def test_user_id_path_traversal_rejected(client):
    c, data_root = client
    for bad_uid in ("../public_kb", "../../etc", "a/b", "a\\b", "..", "."):
        with pytest.raises(ValueError, match="INVALID_USER_ID"):
            validate_user_id(bad_uid)
        with pytest.raises(ValueError, match="INVALID_USER_ID"):
            personal_kb_dir(bad_uid, data_root)
        assert c.get("/api/profile", headers={"X-Kaoyan-User": bad_uid}).status_code == 400
        assert c.get("/api/reviews/auto-score", headers={"X-Kaoyan-User": bad_uid}).status_code == 400


def test_cross_user_mutation_isolation(client):
    c, _ = client
    guest = c.post("/api/auth/guest").json()
    g_hdr = {"X-Kaoyan-User": guest["user_id"]}

    # 游客不得操作 u_demo 的任务、习惯、变式题或重生成变式
    demo_dash = c.get("/api/dashboard").json()
    demo_task_id = demo_dash["tasks"][0]["id"]
    demo_habit_id = demo_dash["habits"][0]["id"]
    demo_math = c.get("/api/math/workspace").json()
    demo_err = demo_math["errors"][0]
    demo_drill_id = demo_err["variants"][0]["drill_id"]

    assert c.post("/api/tasks/toggle", headers=g_hdr, json={"task_id": demo_task_id}).status_code == 404
    assert c.post("/api/habits/toggle", headers=g_hdr, json={"habit_id": demo_habit_id}).status_code == 404
    assert c.post("/api/math/drills/submit", headers=g_hdr, json={"drill_id": demo_drill_id, "is_correct": True}).status_code == 404
    assert c.post(f"/api/math/errors/{demo_err['error_id']}/variants", headers=g_hdr).status_code == 404


def test_context_compiler_pinned_rules_and_strict_blind_trial_filter(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOYAN_DATA_ROOT", str(tmp_path))
    ensure_data_initialized(tmp_path)

    # 写入一条 trial 规则，确保严格模考模式不会把它漏进 slot1.personal_teaching_rules
    facade = KaoyanUkbFacade(tmp_path, "u_demo", current_exam_cycle=2027)
    trial_res = facade.stage_personal_evolution({
        "domain": "math2",
        "pillar": "insight",
        "topic_slug": "trial-rule-blind-check",
        "status": "trial",
        "entry_payload": {
            "type_id": "rule",
            "title": "试用态规则不应出现在严格模考",
            "fields": {"statement": "先核查试用态隔离"},
            "tags": [{"facet": "category", "tag": "rules"}, {"facet": "domain", "tag": "math2"}],
        },
    })
    trial_id = trial_res["entry_id"]

    normal_pkt = compile_context("u_demo", "math_tutor", "math2", "极限求法", blind_preset="normal_study")
    normal_rules = normal_pkt.slot1_hard_constraints["personal_teaching_rules"]
    assert normal_rules[0]["entry_id"] == PERSONAL_RULE_PINNED_ID and normal_rules[0]["pinned"] is True
    assert any(r["entry_id"] == trial_id for r in normal_rules)

    strict_pkt = compile_context("u_demo", "math_tutor", "math2", "极限求法", blind_preset="mock_exam_strict")
    strict_rules = strict_pkt.slot1_hard_constraints["personal_teaching_rules"]
    assert all(r["status"] == "active" for r in strict_rules)
    assert all(r["entry_id"] != trial_id for r in strict_rules)


def test_user_threshold_overrides_and_invalid_node_id_handling(client):
    c, _ = client
    # 覆盖阶段考核建议分与日常打分权重
    r = c.put("/api/profile/thresholds", json={
        "stage_gate_hint_score": 90,
        "daily_score_weights": {"execution": 60, "focus": 10, "net_gain": 10, "habits": 10, "reflection": 10},
    })
    assert r.status_code == 200

    paper = c.get("/api/macro/stage-gate/paper").json()
    assert paper["pass_hint_score"] == 90

    # 3 题答对 2 题 = 66.7 分，低于个人覆盖后的 90 分应判定未达标
    sg = c.post("/api/macro/stage-gate/submit", json={
        "answers": {"sg_1": "乘除因子", "sg_2": "r dr dθ", "sg_3": "A 类表述错"},
    }).json()
    assert sg["hint_score"] == 90 and sg["passed_hint"] is False

    # 自动打分应使用覆盖后的权重，与 /api/reviews 一致
    auto = c.get("/api/reviews/auto-score").json()
    scores = auto["scores"]
    expected = round(
        scores["score_execution"] * 0.6
        + scores["score_focus"] * 0.1
        + scores["score_net_gain"] * 0.1
        + scores["score_habits"] * 0.1
        + scores["score_reflection"] * 0.1,
        1,
    )
    assert auto["total_score"] == expected

    # 非法或不存在的 node_id 返回 400/404，而非 500 IntegrityError
    assert c.post("/api/major/nodes/mastery", json={"node_id": "", "state": "learning"}).status_code == 400
    assert c.post("/api/major/nodes/mastery", json={"node_id": "nonexistent_node_xyz", "state": "learning"}).status_code == 404
    assert c.post("/api/math/radar-quiz/submit", json={"node_id": "nonexistent_node_xyz", "answers": {}}).status_code == 404
