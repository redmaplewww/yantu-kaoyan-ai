"""TC-08（stdio MCP 真实子进程 E2E 与本地插件清单）与 TC-09（FastAPI REST + SSE 集成）。"""
from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.db.seed_demo import PUBLIC_EXAMS_ENTRY_ID, ensure_data_initialized  # noqa: E402
from backend.settings import personal_ukb_db  # noqa: E402

MCP_SERVER = REPO_ROOT / "backend" / "mcp_server" / "kaoyan_mcp.py"


# ------------------------------------------------------------------ TC-08
def test_tc08_mcp_real_subprocess_e2e(tmp_path):
    ensure_data_initialized(tmp_path)
    env = dict(os.environ)
    env["KAOYAN_DATA_ROOT"] = str(tmp_path)
    env["KAOYAN_USER_ID"] = "u_demo"
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"

    messages = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                    "clientInfo": {"name": "pytest", "version": "1.0"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
         "params": {"name": "kaoyan_consult_kb",
                    "arguments": {"query": "二重积分极坐标定限", "domain": "math2"}}},
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
         "params": {"name": "kaoyan_stage_evolution",
                    "arguments": {"user_id": "u_demo", "payload": {
                        "domain": "math2", "pillar": "gap", "gap_kind": "blocker",
                        "title": "MCP 子进程测试盲区：积分次序判断",
                        "goal": "交换积分次序前先画区域",
                        "missing_mechanism": "未画区域草稿直接定限"}}}},
        {"jsonrpc": "2.0", "id": 5, "method": "tools/call",
         "params": {"name": "kaoyan_read_kb",
                    "arguments": {"entry_id": PUBLIC_EXAMS_ENTRY_ID,
                                  "blind_preset": "mock_exam_strict"}}},
        {"jsonrpc": "2.0", "id": 6, "method": "ping"},
        {"jsonrpc": "2.0", "id": 7, "method": "tools/call",
         "params": {"name": "kaoyan_consult_kb",
                    "arguments": {"query": "二重积分极坐标定限", "domain": "math2",
                                  "blind_preset": "mock_exam_strict"}}},
    ]
    stdin_text = "\n".join(json.dumps(m, ensure_ascii=False) for m in messages) + "\n"
    proc = subprocess.run(
        [sys.executable, "-I", str(MCP_SERVER)],
        input=stdin_text, text=True, capture_output=True, encoding="utf-8",
        env=env, cwd=str(REPO_ROOT), timeout=90,
    )
    assert proc.returncode == 0, f"stderr={proc.stderr[:500]}"
    lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
    assert len(lines) == 7, f"stdout 帧数应为 7（通知无响应）: {lines[:2]}"
    responses = {}
    for ln in lines:
        frame = json.loads(ln)  # stdout 必须全部是合法 JSON 帧
        assert frame.get("jsonrpc") == "2.0"
        responses[frame["id"]] = frame

    init = responses[1]["result"]
    assert init["serverInfo"]["name"] == "kaoyan_kb"
    assert init["protocolVersion"] == "2024-11-05"
    assert "tools" in init["capabilities"]

    tools = responses[2]["result"]["tools"]
    assert {t["name"] for t in tools} == {
        "kaoyan_consult_kb", "kaoyan_read_kb",
        "kaoyan_get_student_twin", "kaoyan_stage_evolution",
    }

    consult_payload = json.loads(responses[3]["result"]["content"][0]["text"])
    assert consult_payload["ok"] is True
    assert consult_payload["topic_cards"]
    assert "open_gaps" in consult_payload and "cross_domain_bridges" in consult_payload
    assert all(c["category"] in {"rules", "memory", "syllabus", "exams", "templates", "references"}
               for c in consult_payload["topic_cards"])

    mock_consult = json.loads(responses[7]["result"]["content"][0]["text"])
    assert mock_consult["ok"] is True
    assert set(mock_consult["excluded_categories"]) == {"syllabus", "exams", "templates", "memory"}
    assert mock_consult["topic_cards"], "盲测下仍应保留 rules/references 可读卡片"
    assert all(c["category"] not in {"syllabus", "exams", "templates", "memory"}
               for c in mock_consult["topic_cards"])
    assert mock_consult["open_gaps"] == [] and mock_consult["cross_domain_bridges"] == []

    evo_payload = json.loads(responses[4]["result"]["content"][0]["text"])
    assert evo_payload["ok"] is True
    assert evo_payload.get("gap_id") or evo_payload.get("entry_id")
    assert "active" != evo_payload.get("status")
    con = sqlite3.connect(str(personal_ukb_db("u_demo", tmp_path)))
    try:
        assert con.execute(
            "SELECT COUNT(*) FROM ukb_gap WHERE title LIKE 'MCP 子进程测试盲区%'"
        ).fetchone()[0] == 1
    finally:
        con.close()

    blind_payload = json.loads(responses[5]["result"]["content"][0]["text"])
    assert blind_payload["error"] == "OUT_OF_BLIND_SCOPE"
    assert "exams" in blind_payload["excluded_categories"]

    assert responses[6]["result"] == {}

    # 额外负向：stage_evolution 直写 active 必须被拒绝
    proc2 = subprocess.run(
        [sys.executable, "-I", str(MCP_SERVER)],
        input=json.dumps({
            "jsonrpc": "2.0", "id": 9, "method": "tools/call",
            "params": {"name": "kaoyan_stage_evolution", "arguments": {"payload": {
                "domain": "math2", "type_id": "rule", "title": "非法直写",
                "fields": {"statement": "x"}, "status": "active"}}},
        }, ensure_ascii=False) + "\n",
        text=True, capture_output=True, encoding="utf-8", env=env, cwd=str(REPO_ROOT), timeout=90,
    )
    assert proc2.returncode == 0
    resp2 = json.loads([ln for ln in proc2.stdout.splitlines() if ln.strip()][0])
    payload2 = json.loads(resp2["result"]["content"][0]["text"])
    assert payload2["ok"] is False and payload2["error"] == "INVALID_STATUS"


def test_tc08_zcode_plugin_manifest():
    manifest_path = REPO_ROOT / "zcode-plugin" / ".zcode-plugin" / "plugin.json"
    assert manifest_path.is_file()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["name"] == "kaoyan-tutor"
    assert manifest["skills"] == "skills"
    assert manifest["version"]
    skill_md = REPO_ROOT / "zcode-plugin" / "skills" / "kaoyan-tutor-protocol" / "SKILL.md"
    assert skill_md.is_file()
    text = skill_md.read_text(encoding="utf-8")
    assert text.startswith("---")
    assert "name: kaoyan-tutor-protocol" in text
    assert "description:" in text
    for keyword in ("kaoyan_consult_kb", "kaoyan_read_kb", "kaoyan_get_student_twin",
                    "kaoyan_stage_evolution", "mock_exam_strict", "OUT_OF_BLIND_SCOPE"):
        assert keyword in text


# ------------------------------------------------------------------ TC-09
def test_tc09_fastapi_rest_and_sse(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOYAN_DATA_ROOT", str(tmp_path))
    monkeypatch.setenv("KAOYAN_AGENT_BACKEND", "demo")
    monkeypatch.delenv("ZCODE_CLI_CMD", raising=False)
    monkeypatch.delenv("ZCODE_CJS_PATH", raising=False)
    ensure_data_initialized(tmp_path)

    from fastapi.testclient import TestClient
    from backend.main import app

    with TestClient(app) as client:
        # ---- GET 只读接口 ----
        r = client.get("/api/health")
        assert r.status_code == 200
        health = r.json()
        assert health["status"] == "ok" and health["app_db"] and health["public_ukb"]

        r = client.get("/api/dashboard")
        assert r.status_code == 200
        dash = r.json()
        assert dash["profile"]["user_id"] == "u_demo"
        assert len(dash["tasks"]) >= 6
        assert len(dash["habits"]) >= 4
        assert len(dash["growth_curve"]) >= 7
        assert dash["metrics"]["open_errors"] >= 3
        assert dash["metrics"]["due_vocab"] >= 1
        assert dash["metrics"]["open_gaps"] >= 1
        assert dash["target_schools"]

        r = client.get("/api/schools")
        assert r.status_code == 200
        schools = r.json()["schools"]
        assert len(schools) == 5
        for s in schools:
            assert s["offerings"]
            for o in s["offerings"]:
                assert o["facts"], "每所院校应有近三年考情"
                for f in o["facts"]:
                    assert str(f["source_ref"]).strip(), "考情必须带非空 source_ref"
                    assert f["source_tier"] in ("L1_official", "L2_public_stats", "L3_candidate_exp")
        r_zone = client.get("/api/schools", params={"zone": "A"}).json()["schools"]
        assert r_zone and all(s["zone"] == "A" for s in r_zone)
        r_math = client.get("/api/schools", params={"math_type": "math2"}).json()["schools"]
        assert r_math and all(any("302" in o["exam_subjects"] for o in s["offerings"]) for s in r_math)
        r_tier = client.get("/api/schools", params={"tier": "match"}).json()["schools"]
        assert r_tier and all(s["recommended_tier"] == "match" for s in r_tier)

        r = client.get("/api/macro/plan")
        assert r.status_code == 200
        plan = r.json()
        assert len(plan["stages"]) == 4
        assert plan["active_stage"]["stage_name"] == "intensive"
        assert plan["gate"]["hint_score"] == 65
        assert plan["replan_hint"]

        r = client.get("/api/macro/milestones")
        assert r.status_code == 200
        assert len(r.json()["milestones"]) == 7

        r = client.get("/api/math/workspace")
        assert r.status_code == 200
        math_ws = r.json()
        assert len(math_ws["nodes"]) == 5
        assert len(math_ws["errors"]) >= 3
        for e in math_ws["errors"]:
            if e["subject"] == "math":
                assert len(e["variants"]) == 3
                assert {v["tier"] for v in e["variants"]} == {"L1_isomorphic", "L2_trap_tweak", "L3_transfer"}
        assert len(math_ws["feynman_sessions"]) >= 2
        assert math_ws["stoploss_minutes"]["choice_fill"] == 5

        r = client.get("/api/english/workspace")
        assert r.status_code == 200
        eng_ws = r.json()
        assert len(eng_ws["vocab"]) >= 6
        assert eng_ws["vocab"][0]["polysemy_senses"]
        assert len(eng_ws["reading_items"]) >= 1
        assert len(eng_ws["submissions"]) >= 2
        assert eng_ws["reading_pace_minutes"] == 20

        r = client.get("/api/pol-major/workspace")
        assert r.status_code == 200
        pol_ws = r.json()
        assert len(pol_ws["politics"]["nodes"]) == 3
        assert pol_ws["politics"]["errors"]
        tracks = {c.get("track") for e in pol_ws["politics"]["errors"] for c in e["error_causes"]}
        assert {"A", "B"} <= tracks, "政治多选应包含 A/B 双轨排雷"
        assert len(pol_ws["major"]["nodes"]) == 3
        assert len(pol_ws["major"]["imports"]) == 2

        r = client.get("/api/exam-reexam/workspace")
        assert r.status_code == 200
        exam_ws = r.json()
        assert len(exam_ws["sessions"]) == 4
        assert len(exam_ws["mocks"]) >= 3
        assert len(exam_ws["reexam_sessions"]) == 1
        for t in exam_ws["targets"]:
            assert t["admission_fact"]["source_ref"].strip()

        r = client.get("/api/ukb/glassbox")
        assert r.status_code == 200
        glass = r.json()
        assert glass["public"]["total"] > 0
        assert glass["personal"]["open_gaps"]
        assert len(glass["personal"]["topic_cards"]) >= 3
        assert len(glass["personal"]["rules"]) >= 3
        active_bridges = [b for b in glass["personal"]["bridges"]
                          if b["status"] == "active" and len(b["bindings"]) >= 2]
        assert active_bridges, "应有双域点火的 L3 原理桥"

        r = client.get("/api/agent/status")
        assert r.status_code == 200
        status = r.json()
        assert status["current_backend"] == "demo"
        assert len(status["roles"]) == 10
        assert len(status["mcp_server"]["tools"]) == 4
        assert status["plugin"]["exists"] is True

        # ---- SSE 流式接口 ----
        with client.stream("POST", "/api/agent/stream", json={
            "user_id": "u_demo", "role": "math_tutor", "subject_domain": "math2",
            "query": "二重积分极坐标怎么定限", "blind_preset": "normal_study",
        }) as resp:
            assert resp.status_code == 200
            assert resp.headers["content-type"].startswith("text/event-stream")
            events = []
            for line in resp.iter_lines():
                if line.startswith("data: "):
                    events.append(json.loads(line[6:]))
        types = [e["type"] for e in events]
        assert "meta" in types and "text_delta" in types
        assert "latex_block" in types and "artifact" in types
        assert "action_chips" in types and "writeback_proposal" in types
        assert types[-1] == "done"
        meta = next(e for e in events if e["type"] == "meta")
        assert meta["data"]["adapter"] == "demo"
        assert len(meta["data"]["context_hash"]) == 64
        latex = next(e for e in events if e["type"] == "latex_block")
        assert latex["data"]["latex"]
        done = events[-1]["data"]
        assert done["status"] == "ok"
        run_id = meta["data"]["run_id"]
        con = sqlite3.connect(str(tmp_path / "app_state.sqlite"))
        try:
            row = con.execute("SELECT * FROM agent_runs_and_staging WHERE run_id=?", (run_id,)).fetchone()
            assert row is not None, "SSE 回合应落盘 agent_runs_and_staging"
            assert row[3] == "demo" and row[7] == "normal_study"
        finally:
            con.close()

        # ---- POST / PATCH 写操作闭环 ----
        r = client.post("/api/habits/toggle", json={"habit_id": "hab_vocab"})
        assert r.status_code == 200 and r.json()["completed"] is False
        r = client.post("/api/tasks/toggle", json={"task_id": "task_deep_2"})
        assert r.status_code == 200 and r.json()["task"]["status"] == "done"
        r = client.post("/api/pomodoro/complete", json={
            "task_id": "task_deep_2", "subject": "数学", "planned_minutes": 25,
            "actual_minutes": 25, "interrupted_count": 0,
        })
        assert r.status_code == 200 and r.json()["today_total_actual_minutes"] >= 52
        r = client.post("/api/reviews", json={
            "score_execution": 80, "score_focus": 80, "score_net_gain": 80,
            "score_habits": 80, "score_reflection": 80, "mood": "平稳",
            "blocker_text": "测试复盘", "next_day_fix": "先写定义域",
        })
        assert r.status_code == 200 and r.json()["total_score"] == 80.0
        r = client.post("/api/schools/target", json={
            "school_code": "10730", "major_code": "085404", "tier": "safe", "target_score": 340,
        })
        assert r.status_code == 200
        target_resp = r.json()
        assert target_resp["ok"] and target_resp["calibration"]["source_ref"].strip()

        r = client.post("/api/math/errors", json={
            "stem_md": "求 $\\lim_{x\\to 0}\\frac{\\sin x}{x}$",
            "node_id": "math2_limit",
            "user_wrong_process": "直接约分未说明 x≠0",
            "breakpoint_diagnosis": "未先检查分母为零的前提",
            "error_causes": ["@math_domain_bound"],
        })
        assert r.status_code == 200
        created_err = r.json()
        assert created_err["ok"] and len(created_err["variants"]) == 3
        assert created_err["gap_id"]
        drill_id = next(v["drill_id"] for v in created_err["variants"] if v["tier"] == "L1_isomorphic")
        r = client.post("/api/math/drills/submit", json={"drill_id": drill_id, "is_correct": True})
        assert r.status_code == 200
        drill_res = r.json()
        assert drill_res["passed"] and drill_res["strike_pass_count"] >= 1
        r = client.post("/api/math/feynman/submit", json={
            "node_id": "math2_limit", "mode": "concept",
            "transcript": "先说前提和条件，分母不为零时再用等价无穷小，步骤是先判定义域再验证边界，并举例说明反例。",
        })
        assert r.status_code == 200
        fey = r.json()
        assert fey["ok"] and fey["score"]["total"] > 0 and 0 <= fey["score"]["correctness"] <= 100

        r = client.post("/api/english/vocab/rate", json={"word_id": "w_minute", "rating": "good"})
        assert r.status_code == 200 and r.json()["progress"]["reps"] >= 1
        r = client.post("/api/english/notebook", json={"word_id": "w_minute", "in_notebook": True})
        assert r.status_code == 200 and r.json()["in_notebook"] is True

        r = client.post("/api/exam-reexam/estimate", json={
            "math_score": 125, "eng_score": 72, "pol_score": 68, "major_score": 95,
            "target_school_code": "10335",
        })
        assert r.status_code == 200
        est = r.json()["estimate"]
        assert est["total"] == 360.0
        assert {"optimistic", "neutral", "conservative"} <= set(est["bands"].keys())
        assert est["reference"]["source_ref"].strip()
        assert est["reference"]["score_line_total"] == 365

        r = client.patch("/api/ukb/rules/e_per_rule_diagnose", json={"action": "disable"})
        assert r.status_code == 200 and r.json()["status"] == "deprecated"
        r = client.patch("/api/ukb/rules/e_per_rule_diagnose", json={"action": "enable"})
        assert r.status_code == 200 and r.json()["status"] == "active"
        r = client.patch("/api/ukb/rules/e_per_rule_diagnose", json={"action": "pin"})
        assert r.status_code == 200 and r.json()["ok"]

        gap_id = glass["personal"]["open_gaps"][0]["gap_id"]
        r = client.post(f"/api/ukb/gaps/{gap_id}/resolve", json={"resolution_note": "已能稳定写出分母不为零"})
        assert r.status_code == 200
        resolve_res = r.json()
        assert resolve_res["ok"] and resolve_res["gap"]["status"] == "resolved"
        assert resolve_res["gap"]["resolved_by_entry_id"]
