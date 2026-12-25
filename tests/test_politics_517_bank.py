"""考研政治 · 帽子题 500 题库接入与防冲突全量测试。"""
from __future__ import annotations

import sys
from pathlib import Path

from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.db.connection import APP_TABLES, connect, list_tables  # noqa: E402
from backend.db.seed_demo import DEMO_USER_ID, ensure_data_initialized  # noqa: E402
from backend.kb import politics_bank as PB  # noqa: E402
from backend.main import app  # noqa: E402
from backend.settings import app_db_path  # noqa: E402


def _make_client(monkeypatch, tmp_path) -> TestClient:
    monkeypatch.setenv("KAOYAN_DATA_ROOT", str(tmp_path))
    ensure_data_initialized(tmp_path)
    return TestClient(app)


def test_politics_517_bank_integrity():
    bank = PB.load_bank()
    assert bank["title"] == "帽子题 500 题库"
    assert "一页纸" not in bank["title"] and "一页纸" not in bank["source_note"]
    assert bank["total_questions"] == 517
    assert len(bank["questions"]) == 517
    assert len(bank["chapters"]) == 15
    assert sum(c["count"] for c in bank["chapters"]) == 517
    types = {q["type"] for q in bank["questions"]}
    assert types == {"单选", "多选"}
    for q in bank["questions"]:
        assert q["answer"]
        assert all(ch in q["options"] for ch in q["answer"])


def test_politics_517_api_full_loop_and_anti_spoiler(monkeypatch, tmp_path):
    client = _make_client(monkeypatch, tmp_path)

    # 1. 获取题库：未作答题严禁剧透答案与解析
    r0 = client.get("/api/politics/bank")
    assert r0.status_code == 200, r0.text
    b0 = r0.json()
    assert b0["ok"] is True
    assert b0["total_questions"] == 517
    assert len(b0["chapters"]) == 15
    assert len(b0["questions"]) == 517
    assert b0["revealed"] == {}
    assert all("answer" not in q and "explanation" not in q for q in b0["questions"])
    assert b0["stats"]["done"] == 0

    # 2. 反向校验：不存在题号、空选项、单选多投、非法选项字母
    assert client.post("/api/politics/bank/submit", json={"id": 9999, "selected": ["A"]}).status_code == 404
    assert client.post("/api/politics/bank/submit", json={"id": 1, "selected": []}).status_code == 400
    assert client.post("/api/politics/bank/submit", json={"id": 1, "selected": ["A", "B"]}).status_code == 400
    assert client.post("/api/politics/bank/submit", json={"id": 1, "selected": ["Z"]}).status_code == 400

    # 3. 题目 #1（单选，正确为 A）：先答错 B → 进入错题本且去重同步全局 error_questions
    s1 = client.post("/api/politics/bank/submit", json={"id": 1, "selected": ["B"]}).json()
    assert s1["ok"] is True
    assert s1["correct"] is False
    assert s1["answer"] == "A"
    assert s1["wrongEntry"]["count"] == 1 and s1["wrongEntry"]["mastered"] is False
    assert s1["stats"]["done"] == 1 and s1["stats"]["wrong_unmastered"] == 1

    # 再次答错同一题：计数累加至 2，全局 error_questions 不产生重复行
    s1_again = client.post("/api/politics/bank/submit", json={"id": 1, "selected": ["C"]}).json()
    assert s1_again["wrongEntry"]["count"] == 2
    con = connect(app_db_path(tmp_path))
    try:
        rows = con.execute(
            "SELECT error_id, status FROM error_questions WHERE error_id = ?",
            (f"err_pol517_{DEMO_USER_ID}_001",),
        ).fetchall()
        assert len(rows) == 1 and rows[0]["status"] == "active"
        # 确认 26 张表未被破坏
        assert set(list_tables(con)) == set(APP_TABLES)
    finally:
        con.close()

    # 4. 重做题目 #1 并答对 A → wrongBook 标记 mastered=True，全局错题自动 graduated
    s1_ok = client.post("/api/politics/bank/submit", json={"id": 1, "selected": ["A"]}).json()
    assert s1_ok["correct"] is True
    assert s1_ok["wrongEntry"]["mastered"] is True
    assert s1_ok["stats"]["wrong_unmastered"] == 0
    assert s1_ok["stats"]["wrong_total"] == 1

    con = connect(app_db_path(tmp_path))
    try:
        row = con.execute(
            "SELECT status, strike_pass_count FROM error_questions WHERE error_id = ?",
            (f"err_pol517_{DEMO_USER_ID}_001",),
        ).fetchone()
        assert row["status"] == "graduated" and row["strike_pass_count"] >= 1
    finally:
        con.close()

    # 5. 多选题 #13（正确 ABC）判题与解析回显
    s13 = client.post("/api/politics/bank/submit", json={"id": 13, "selected": ["C", "A", "B"]}).json()
    assert s13["correct"] is True
    assert s13["selected"] == "ABC"
    assert s13["answer"] == "ABC"
    assert len(s13["explanation"]) >= 1

    # 6. 已作答题在重新拉取 /api/politics/bank 时仅揭晓已答过的题目
    b1 = client.get("/api/politics/bank").json()
    assert set(b1["revealed"].keys()) == {"1", "13"}

    # 7. 收藏、偏好、单题重做
    fav = client.post("/api/politics/bank/favorite", json={"id": 13}).json()
    assert fav["favorite"] is True and fav["stats"]["favorites"] == 1

    pref = client.patch("/api/politics/bank/prefs", json={"prefs": {"chapter": 1, "type": "多选", "autoNext": True}}).json()
    assert pref["prefs"]["chapter"] == 1 and pref["prefs"]["type"] == "多选" and pref["prefs"]["autoNext"] is True

    redo = client.post("/api/politics/bank/redo", json={"id": 13, "wrong_mode": False}).json()
    assert redo["ok"] is True and redo["stats"]["done"] == 1

    # 8. 清空记录默认保留收藏，并清理 517 同步的全局错题
    rst = client.post("/api/politics/bank/reset", json={"clear_favorites": False}).json()
    assert rst["stats"]["done"] == 0 and rst["stats"]["wrong_total"] == 0 and rst["stats"]["favorites"] == 1
    con = connect(app_db_path(tmp_path))
    try:
        leftover = con.execute(
            "SELECT COUNT(*) FROM error_questions WHERE error_id LIKE ?",
            (f"err_pol517_{DEMO_USER_ID}_%",),
        ).fetchone()[0]
        assert leftover == 0
    finally:
        con.close()


def test_politics_517_legacy_import_and_user_isolation(monkeypatch, tmp_path):
    client = _make_client(monkeypatch, tmp_path)

    # 旧版单文件 HTML (politics517_quiz_v1) 结构导入
    legacy = {
        "records": {
            "1": {"selected": "A", "correct": True, "ts": 1735000000000},
            "13": {"selected": "AB", "correct": False, "ts": 1735000005000},
            "9999": {"selected": "A", "correct": True, "ts": 1},  # 无效题号应自动忽略
        },
        "wrongBook": {
            "13": {"count": 3, "lastAt": 1735000005000, "mastered": False},
        },
        "favorites": {"13": True, "bad": True},
        "filters": {"chapter": 1, "type": "all", "status": "all"},
    }
    imp = client.post("/api/politics/bank/import-legacy", json={"data": legacy}).json()
    assert imp["ok"] is True
    assert imp["stats"]["done"] == 2
    assert imp["stats"]["wrong_unmastered"] == 1
    assert imp["stats"]["favorites"] == 1
    assert imp["import_summary"]["imported_records"] == 2

    # 切换到另一个用户：数据严格隔离
    other = client.get("/api/politics/bank", headers={"X-Kaoyan-User": "u_other_student"}).json()
    assert other["stats"]["done"] == 0
    assert other["stats"]["favorites"] == 0

    # 原有政治接口保持 100% 兼容
    old_mcq = client.get("/api/politics/mcq").json()
    assert len(old_mcq["items"]) == 4
    old_ws = client.get("/api/politics/workspace").json()
    assert len(old_ws["five_subjects"]) == 5


def test_politics_517_analytics_and_ai_context_injection(monkeypatch, tmp_path):
    from backend.kb.context_compiler import compile_context

    client = _make_client(monkeypatch, tmp_path)

    # 制造真实的单选/多选错题与正确作答
    assert client.post("/api/politics/bank/submit", json={"id": 1, "selected": ["B"]}).json()["correct"] is False
    assert client.post("/api/politics/bank/submit", json={"id": 1, "selected": ["C"]}).json()["correct"] is False
    assert client.post("/api/politics/bank/submit", json={"id": 13, "selected": ["A", "B", "C"]}).json()["correct"] is True
    assert client.post("/api/politics/bank/submit", json={"id": 2, "selected": ["D"]}).status_code == 200

    res = client.get("/api/politics/bank/analytics")
    assert res.status_code == 200, res.text
    an = res.json()
    assert an["ok"] is True
    assert an["title"] == "帽子题 500 题库"
    assert an["summary"]["done"] == 3
    assert an["summary"]["wrong_unmastered"] >= 1
    assert an["summary"]["wrong_hits_total"] >= 2
    assert len(an["by_chapter"]) == 15
    assert len(an["by_type"]) == 2
    assert an["weakest_chapters"] and an["weakest_chapters"][0]["no"] == 1
    assert an["top_wrong_questions"] and an["top_wrong_questions"][0]["id"] == 1
    assert an["top_wrong_questions"][0]["wrong_count"] == 2
    assert an["by_knowledge"]
    assert an["daily_trend"] and an["daily_trend"][-1]["done"] == 3
    assert set(an["error_cause_breakdown"]["track_counts"].keys()) == {"A", "B", "other"}
    assert an["error_cause_breakdown"]["track_counts"]["A"] >= 1

    # AI 上下文：政治日常模式注入个人统计；严格双盲模式不泄露；非政治学科不污染
    pkt_pol = compile_context(
        user_id=DEMO_USER_ID, agent_role="politics_guard", subject_domain="politics",
        query="帮我诊断政治错题", blind_preset="normal_study",
    )
    pol_stats = pkt_pol.slot3_student_twin.get("politics_bank_stats")
    assert pol_stats and pol_stats["summary"]["done"] == 3
    assert pol_stats["weakest_chapters"]

    pkt_mock = compile_context(
        user_id=DEMO_USER_ID, agent_role="politics_guard", subject_domain="politics",
        query="政治模考", blind_preset="mock_exam_strict",
    )
    assert "politics_bank_stats" not in pkt_mock.slot3_student_twin

    pkt_math = compile_context(
        user_id=DEMO_USER_ID, agent_role="math_tutor", subject_domain="math2",
        query="二重积分", blind_preset="normal_study",
    )
    assert "politics_bank_stats" not in pkt_math.slot3_student_twin

