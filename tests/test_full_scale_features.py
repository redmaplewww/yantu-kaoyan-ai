"""v2.0 全量十域闭环、10 角色多 Agent 编排、OpenAI 兼容适配器、docx 导出与多格式解析回归套件。"""
from __future__ import annotations

import asyncio
import io
import json
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.agent_bridge.contracts import AgentRole, AgentTurnRequest  # noqa: E402
from backend.agent_bridge.gateway import create_gateway, set_backend_override  # noqa: E402
from backend.agent_bridge.llm_adapter import (  # noqa: E402
    OpenAICompatibleMultiAgentAdapter,
    set_runtime_llm_config,
    split_text_and_latex,
    strip_think_blocks,
)
from backend.agent_bridge.roles import list_role_specs_payload, run_local_specialist_turn  # noqa: E402
from backend.db.seed_demo import ensure_data_initialized  # noqa: E402
from backend.kb.context_compiler import compile_context  # noqa: E402
from backend.kb.doc_ingestor import extract_text_from_bytes, separate_stem_and_handwriting  # noqa: E402
from backend.kb.export_center import build_docx_bytes  # noqa: E402


@pytest.fixture()
def seeded_root(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOYAN_DATA_ROOT", str(tmp_path))
    monkeypatch.delenv("KAOYAN_LLM_API_KEY", raising=False)
    set_backend_override(None)
    set_runtime_llm_config(api_key="", model="deepseek-chat")
    ensure_data_initialized(tmp_path)
    return tmp_path


@pytest.fixture()
def client(seeded_root):
    from fastapi.testclient import TestClient
    from backend.main import app

    with TestClient(app) as c:
        yield c


def test_roles_aliases_and_10_role_differentiation(seeded_root):
    assert AgentRole.coerce("feynman_coach") == AgentRole.feynman_challenger
    assert AgentRole.coerce("politics_tutor") == AgentRole.politics_guard
    assert AgentRole.coerce("major_tutor") == AgentRole.major_ta
    assert AgentRole.coerce("drill_generator") == AgentRole.examiner
    assert AgentRole.coerce("exam_grader") == AgentRole.grader

    specs = list_role_specs_payload()
    assert len(specs) == 10
    outputs = {}
    for s in specs:
        rid = s["role_id"]
        req = AgentTurnRequest(user_id="u_demo", role=rid, subject_domain="math2", query="测试当前角色")
        pkt = compile_context("u_demo", rid, "math2", "测试当前角色")
        out = run_local_specialist_turn(req, pkt)
        outputs[rid] = out["deltas"][2]
    assert len(set(outputs.values())) >= 9, "各角色本地专家输出应具备明显差异化"


def test_llm_adapter_helpers_and_unconfigured_error(seeded_root):
    assert strip_think_blocks("<think>内部推理</think>正式回复") == "正式回复"
    segs = split_text_and_latex("先看前提：$$\\lim_{x\\to 0}\\frac{\\sin x}{x}=1$$再算结果。")
    assert any(t == "latex_block" and "\\lim" in v for t, v in segs)
    assert all("\\lim" not in v for t, v in segs if t == "text_delta")

    pkt = compile_context("u_demo", "math_tutor", "math2", "极限怎么求")
    req = AgentTurnRequest(user_id="u_demo", role="math_tutor", subject_domain="math2", query="极限怎么求")
    adapter = OpenAICompatibleMultiAgentAdapter(data_root=str(seeded_root))

    async def collect():
        return [ev async for ev in adapter.stream_turn(req, pkt)]

    evs = asyncio.run(collect())
    assert any(e.type == "error" and e.data["code"] == "LLM_API_NOT_CONFIGURED" for e in evs)
    assert evs[-1].type == "done" and evs[-1].data["status"] == "error"

    set_backend_override("llm")
    assert isinstance(create_gateway(), OpenAICompatibleMultiAgentAdapter)
    set_backend_override(None)


def test_exports_docx_and_multiformat_ingestor(client):
    # 纸质错题卷 DOCX 校验
    r = client.get("/api/export/error-paper", params={"subject": "math", "format": "docx"})
    assert r.status_code == 200
    assert zipfile.is_zipfile(io.BytesIO(r.content))
    with zipfile.ZipFile(io.BytesIO(r.content)) as zf:
        assert "word/document.xml" in zf.namelist()
        xml_text = zf.read("word/document.xml").decode("utf-8")
        ET.fromstring(xml_text)
        assert "研途" in xml_text and "无答案自测卷" in xml_text

    # 口袋背诵卡 DOCX 与 HTML
    r2 = client.get("/api/export/pocket-cards", params={"format": "docx"})
    assert r2.status_code == 200 and zipfile.is_zipfile(io.BytesIO(r2.content))
    r3 = client.get("/api/export/error-paper", params={"format": "html"})
    assert r3.status_code == 200 and "text/html" in r3.headers["content-type"]

    # DOCX 解析 & 上传编译
    docx_bytes = build_docx_bytes(
        "操作系统笔记", "第 3 章",
        [{"heading": "进程与线程", "lines": ["进程是资源分配基本单位，线程是调度基本单位。"]}],
    )
    extracted, mode = extract_text_from_bytes("os_note.docx", docx_bytes)
    assert mode == "docx_xml" and "进程是资源分配基本单位" in extracted

    up = client.post(
        "/api/kb/upload-doc",
        files={"file": ("os_note.docx", docx_bytes, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        data={"subject_domain": "major_408", "extract_mode": "auto"},
    )
    assert up.status_code == 200 and up.json()["compiled_nodes_count"] >= 1

    # OCR 草稿分离
    ocr = separate_stem_and_handwriting("求 lim(x→0) sin x / x\n我的步骤：直接对分子分母求导忘记判断 0/0 型")
    assert "sin x" in ocr["stem_md"]
    assert "忘记判断" in ocr["user_wrong_process"]
    assert ocr["error_causes"]


def test_ten_domain_end_to_end_flows(client):
    # Agent action 写回闭环
    act = client.post("/api/agent/action", json={"action": "add_to_review", "domain": "math2", "title": "测试复习任务"})
    assert act.status_code == 200 and act.json()["task_id"]

    # 多用户游客读写隔离（确保 X-Kaoyan-User 不会串写 u_demo）
    guest = client.post("/api/auth/guest")
    assert guest.status_code == 200
    g_uid = guest.json()["user_id"]
    prof_g = client.get("/api/profile", headers={"X-Kaoyan-User": g_uid})
    assert prof_g.status_code == 200 and prof_g.json()["user_id"] == g_uid
    g_hdr = {"X-Kaoyan-User": g_uid}
    g_task = client.post("/api/tasks", headers=g_hdr, json={"title": "游客隔离任务", "slot_type": "deep", "est_minutes": 25})
    assert g_task.status_code == 200 and g_task.json()["task"]["user_id"] == g_uid
    demo_tasks = client.get("/api/dashboard").json()["tasks"]
    assert all(t["title"] != "游客隔离任务" for t in demo_tasks)
    g_pom = client.post("/api/pomodoro/complete", headers=g_hdr, json={"subject": "数学", "planned_minutes": 25, "actual_minutes": 25})
    assert g_pom.status_code == 200 and g_pom.json()["session"]["user_id"] == g_uid
    g_nb = client.post("/api/english/notebook", headers=g_hdr, json={"word_id": "w_frame", "in_notebook": True})
    assert g_nb.status_code == 200 and g_nb.json()["in_notebook"] is True
    assert g_nb.json()["notebook_count"] == 1
    g_tgt = client.post("/api/schools/target", headers=g_hdr, json={"school_code": "10730", "major_code": "085404", "tier": "safe", "target_score": 335})
    assert g_tgt.status_code == 200 and g_tgt.json()["target"]["user_id"] == g_uid

    # 宏观：专业诊断 / 扩展院校导入 / 四节点校准 / 新旧大纲对比 / 防崩盘重排 / 阶段微考
    diag = client.post("/api/macro/diagnose-major", json={"goal": "employment", "interest": "econ", "math_comfort": 2})
    assert diag.status_code == 200 and diag.json()["diagnosis"]["recommended_math_type"] == "math396"
    imp = client.post("/api/schools/import-preset")
    assert imp.status_code == 200 and imp.json()["total_schools"] >= 10
    cal = client.post("/api/macro/calibrate", json={"node": "sep_prereg"})
    assert cal.status_code == 200 and cal.json()["recommendations"]
    diff = client.post("/api/macro/syllabus-diff", json={})
    assert diff.status_code == 200 and diff.json()["summary"]["modified"] >= 1
    replan = client.post("/api/macro/replan", json={"mode": "meltdown"})
    assert replan.status_code == 200 and replan.json()["ok"] is True
    sg = client.post("/api/macro/stage-gate/submit", json={"answers": {"sg_1": "乘除因子", "sg_2": "r dr dθ", "sg_3": "B 类无关项"}})
    assert sg.status_code == 200 and sg.json()["score"] == 100.0

    # 习惯休息券 & 自动五维打分 & auto_compute 复盘
    rv = client.post("/api/habits/rest-voucher", json={"habit_id": "hab_hat"})
    assert rv.status_code == 200 and rv.json()["rest_voucher_used"] is True
    auto = client.get("/api/reviews/auto-score")
    assert auto.status_code == 200 and "scores" in auto.json()
    rev_auto = client.post("/api/reviews", json={"auto_compute": True, "mood": "平稳"})
    assert rev_auto.status_code == 200 and rev_auto.json()["total_score"] >= 0

    # 数学五卷种独立节点（不再回退 math2！）+ 计算力热身 + 雷达微测
    for mt in ("math1", "math2", "math3", "math396", "math199"):
        ws = client.get("/api/math/workspace", params={"math_type": mt}).json()
        assert ws["fallback_math2"] is False and len(ws["nodes"]) == 5
    cw = client.get("/api/math/calc-warmup", params={"math_type": "math2"}).json()
    assert len(cw["items"]) >= 3
    cw_sub = client.post("/api/math/calc-warmup/submit", json={"answers": {"cw_2": "3", "cw_3": "4"}}).json()
    assert cw_sub["accuracy"] == 100.0
    rq = client.post("/api/math/radar-quiz/submit", json={"node_id": "math2_series", "answers": {"rq1": "定义域与定理适用前提", "rq2": "标记跳过先拿稳后面的基础分"}}).json()
    assert rq["state"] == "mastered"

    # 英语：16 词 + 顽固词微短文 + 点词查询 + 阅读测验干扰归因 + 作文精批 + 语料库
    eng_ws = client.get("/api/english/workspace", params={"eng_type": "eng1"}).json()
    assert len(eng_ws["vocab"]) >= 16 and len(eng_ws["reading_items"]) >= 2
    story = client.post("/api/english/vocab/story", json={}).json()
    assert story["story_en"] and story["story_zh"]
    lk = client.post("/api/english/reading/lookup", json={"word": "compromise"}).json()
    assert lk["found"] is True
    rq_sub = client.post("/api/english/reading/quiz/submit", json={"item_id": "read_1", "answers": {"rq_1_1": "A"}}).json()
    assert rq_sub["distractor_radar"].get("偷换概念", 0) >= 1
    gr = client.post("/api/subjective/grade", json={
        "subject": "eng_essay", "user_input": "With the development of society, more and more people read digitally. However, focused reading matters."
    }).json()
    assert gr["cliche_hits"] and gr["estimated_score"] > 0
    cp = client.post("/api/english/corpus", json={"expr": "deliberate rest consolidates durable insight"}).json()
    assert any("deliberate rest" in x["expr"] for x in cp["items"])

    # 政治：多选 A/B 排雷刷题 + 三阶抽背 + 模拟卷
    pmcq = client.post("/api/politics/mcq/submit", json={"id": "pmcq_2", "picked": ["A", "B", "C"]}).json()
    assert pmcq["correct"] is False and any(t["track"] == "B" for t in pmcq["trap_tracks"])
    rec = client.post("/api/politics/recite-eval", json={"stage": "L1", "topic": "新质生产力与高质量发展", "text": "以新质生产力推动高质量发展，落实创新协调绿色开放共享。"}).json()
    assert rec["coverage_score"] > 50

    # 专业课：回忆真题推导 + 黑话翻译 + 代码复杂度精批
    der = client.post("/api/major/past-exam/derive", json={"question": "进程调度与死锁预防"}).json()
    assert len(der["framework"]) == 4
    jar = client.post("/api/major/jargon-translate", json={"term": "信号量"}).json()
    assert "号码牌" in jar["analogy"]
    code_gr = client.post("/api/subjective/grade", json={"subject": "major_code", "user_input": "for i in a:\n  for j in a:\n    pass"}).json()
    assert "O(n²)" in code_gr["complexity_estimate"]

    # 严格双盲模考开考 + 交卷错题下沉 + 冲刺勾选持久化
    mk_start = client.post("/api/mockexam/start", json={"subject": "math"}).json()
    assert mk_start["blind_preset"] == "mock_exam_strict"
    assert all("answer" not in q for q in mk_start["questions"])
    mk_sub = client.post("/api/mockexam/submit", json={"subject": "math", "answers": {"mq_1": "2", "mq_2": "3"}, "timings": {"mq_1": 4, "mq_2": 6}}).json()
    assert mk_sub["wrong_count"] >= 1
    sp = client.post("/api/mockexam/sprint-state", json={"checked": {"1-0": True}}).json()
    assert sp["checked"]["1-0"] is True

    # 复试：50 问 + 模拟追问 + 英文自述 + 套磁信 + 调剂核验 + 简历 DOCX
    p50 = client.get("/api/reexam/pressure-questions").json()
    assert p50["total"] == 50
    iv = client.post("/api/reexam/mock-interview", json={"question": "项目最大卡点", "answer": "当时负责排查指标异常，通过对照验证定位原因并提升结果。"}).json()
    assert iv["scores"]["total"] > 60
    intro = client.post("/api/reexam/oral-intro", json={"minutes": 2}).json()
    assert intro["word_count"] >= 60
    mail = client.post("/api/reexam/outreach-email", json={"mentor_name": "李", "direction": "操作系统"}).json()
    assert "李老师" in mail["body"]
    adj = client.post("/api/reexam/adjust-check", json={"my_code": "085404", "target_code": "081200", "my_degree": "professional", "target_degree": "academic"}).json()
    assert adj["eligible"] is False and len(adj["issues"]) >= 2
    res_doc = client.get("/api/export/resume", params={"format": "docx"})
    assert res_doc.status_code == 200 and zipfile.is_zipfile(io.BytesIO(res_doc.content))

    # 管理后台引擎切换与 config
    cfg = client.post("/api/agent/config", json={"backend": "demo"}).json()
    assert cfg["current_backend"] == "demo" and len(cfg["roles"]) == 10
    # 兼容别名 math/english/politics/major 估分
    est_alias = client.post("/api/exam-reexam/estimate", json={"math": 120, "english": 70, "politics": 65, "major": 100}).json()
    assert est_alias["estimate"]["total"] == 355.0


def test_llm_execute_kb_tool_twin_and_blind_guard(seeded_root):
    from backend.agent_bridge.llm_adapter import _execute_kb_tool
    from backend.db.seed_demo import PERSONAL_RULE_PINNED_ID, PUBLIC_EXAMS_ENTRY_ID
    from backend.ukb_core.facade import KaoyanUkbFacade

    facade = KaoyanUkbFacade(seeded_root, "u_demo", current_exam_cycle=2027)
    staged: list[dict] = []
    req = AgentTurnRequest(
        user_id="u_demo", role="math_tutor", subject_domain="math2",
        query="查看画像", blind_preset="normal_study",
    )

    twin = _execute_kb_tool("kaoyan_get_student_twin", {}, req, facade, staged)
    assert twin["open_gaps"], "正常模式应真实返回未销项盲区"
    assert twin["personal_rules"], "正常模式应真实返回个人规则"
    assert twin["blind_preset"] == "normal_study"
    assert twin["excluded_categories"] == []
    assert all(not r.get("disabled") for r in twin["personal_rules"])
    assert twin["personal_rules"][0]["pinned"] is True, "置顶规则应优先排在前面"
    assert all(
        set(r.keys()) == {"entry_id", "title", "summary", "pinned", "status"}
        for r in twin["personal_rules"]
    )

    # 禁用规则后不再返回
    facade.manage_personal_rule(PERSONAL_RULE_PINNED_ID, "disable", note="test disable")
    twin_after = _execute_kb_tool("kaoyan_get_student_twin", {}, req, facade, staged)
    assert all(r["entry_id"] != PERSONAL_RULE_PINNED_ID for r in twin_after["personal_rules"])

    # 严格双盲：屏蔽盲区、排除 trial 规则、附说明
    strict_req = AgentTurnRequest(
        user_id="u_demo", role="math_tutor", subject_domain="math2",
        query="模考中查看画像", blind_preset="mock_exam_strict",
    )
    strict_twin = _execute_kb_tool("kaoyan_get_student_twin", {}, strict_req, facade, staged)
    assert strict_twin["open_gaps"] == []
    assert "memory" in strict_twin["excluded_categories"]
    assert "syllabus" in strict_twin["excluded_categories"]
    assert strict_twin["blind_preset"] == "mock_exam_strict"
    assert strict_twin.get("note") == "双盲模式下已隐藏未销项盲区"
    assert all(r["status"] != "trial" for r in strict_twin["personal_rules"])
    assert all(r["status"] == "active" for r in strict_twin["personal_rules"])

    # 严格双盲精读真题被门禁拦截
    blocked = _execute_kb_tool(
        "kaoyan_read_kb", {"entry_id": PUBLIC_EXAMS_ENTRY_ID}, strict_req, facade, staged,
    )
    assert blocked["error"] == "OUT_OF_BLIND_SCOPE"

    # 进化暂存禁止直写 active，trial 只入 staged_proposals
    bad = _execute_kb_tool(
        "kaoyan_stage_evolution",
        {"title": "直写测试", "domain": "math2", "summary": "应被拒绝", "status": "active"},
        req, facade, staged,
    )
    assert bad["ok"] is False and bad["error"] == "INVALID_STATUS"
    assert staged == []

    good = _execute_kb_tool(
        "kaoyan_stage_evolution",
        {"title": "候选规则", "domain": "math2", "summary": "待验证候选", "status": "trial"},
        req, facade, staged,
    )
    assert good["ok"] is True and good["status"] == "trial"
    assert len(staged) == 1 and staged[0]["target_status"] == "trial"
    assert staged[0]["target_status"] != "active"

    # 未知工具
    unknown = _execute_kb_tool("kaoyan_nonexistent", {}, req, facade, staged)
    assert unknown["ok"] is False and unknown["error"] == "UNKNOWN_TOOL"
