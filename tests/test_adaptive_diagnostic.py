"""自适应知识摸底引擎（需求表 通用功能 #16）三轨自动化测试。

覆盖范围：
- 代码轨：题库/前置图无环与受控锚点校验、EAP 极值数值稳定性、防答案泄露、异常边界处理。
- 功能轨：5–8 题动态升难/降难、前置薄弱根因顺藤摸瓜溯源、跳题与提前交卷（BND-004）、
          个人 UKB trial/candidate 安全暂存与 active 严拒（BND-002）、FastAPI 全路由往返、CLI 隔离演练。
- 产品轨：全学科端到端体验、去 AI 味文案与零工程黑话巡检（BND-003）。
"""
from __future__ import annotations

import copy
import re
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.db.seed_demo import ensure_data_initialized  # noqa: E402
from backend.kb.adaptive_diagnostic import (  # noqa: E402
    AdaptiveDiagnosticEngine,
    DiagnosticBank,
    DiagnosticError,
    estimate_ability_eap,
    theta_to_mastery_score,
)
from backend.kb.diagnostic_routes import create_diagnostic_app  # noqa: E402
from backend.settings import personal_ukb_db, public_ukb_db  # noqa: E402
from backend.ukb_core.domain_pack import open_ukb  # noqa: E402
from backend.ukb_core.writer import verify_audit_chain  # noqa: E402


# ===================================================================== 1. 题库与前置图完整性
def test_bank_loads_and_validates_zero_errors():
    bank = DiagnosticBank.load()
    errors = bank.validate()
    assert errors == [], f"题库配置校验发现错误：{errors}"

    domains = {d["domain"] for d in bank.list_domains_summary()}
    assert {"math2", "math1", "math3", "eng2", "eng1", "politics", "major_408"} <= domains
    for dom in domains:
        assert len(bank.items_for_domain(dom)) >= 8, f"{dom} 题量应满足 8 题上限"


def test_bank_validator_detects_prerequisite_cycle():
    bank = DiagnosticBank.load()
    broken = copy.deepcopy(bank.raw)
    # 制造 math_prereq_func -> math2_limit -> math_prereq_func 循环依赖
    for node in broken["knowledge_nodes"]:
        if node["node_id"] == "math_prereq_func":
            node["prerequisites"] = ["math2_limit"]
            break
    cyclic_bank = DiagnosticBank(broken)
    errors = cyclic_bank.validate()
    assert any("循环依赖" in e for e in errors)


def test_question_payload_never_leaks_answer_or_misconception(tmp_path):
    engine = AdaptiveDiagnosticEngine(data_root=tmp_path)
    started = engine.start_session(user_id="u_noleak", domain="math2")
    q1 = started["question"]
    for secret_key in ("answer", "explanation", "irt_a", "irt_b", "mechanism_anchor"):
        assert secret_key not in q1
    for opt in q1["options"]:
        assert set(opt.keys()) == {"key", "text"}

    resumed = engine.get_session("u_noleak", started["session_id"])
    assert "answer" not in resumed["question"]
    assert all(set(o.keys()) == {"key", "text"} for o in resumed["question"]["options"])


# ===================================================================== 2. 贝叶斯 EAP 与动态调难度
def test_eap_ability_never_diverges_on_extremes():
    all_right = [{"irt_a": 1.3, "irt_b": b, "is_correct": True} for b in (-1.0, 0.0, 0.5, 1.0, 1.5)]
    all_wrong = [{"irt_a": 1.3, "irt_b": b, "is_correct": False} for b in (-1.0, 0.0, 0.5, 1.0, 1.5)]
    mixed = [
        {"irt_a": 1.3, "irt_b": -0.8, "is_correct": True},
        {"irt_a": 1.3, "irt_b": 0.2, "is_correct": True},
        {"irt_a": 1.3, "irt_b": 1.0, "is_correct": False},
        {"irt_a": 1.3, "irt_b": 0.5, "is_correct": False},
        {"irt_a": 1.3, "irt_b": 0.0, "is_correct": True},
    ]
    _, se_0 = estimate_ability_eap([])
    th_right, se_right = estimate_ability_eap(all_right)
    th_wrong, se_wrong = estimate_ability_eap(all_wrong)
    th_mix, se_mix = estimate_ability_eap(mixed)

    assert -3.0 <= th_wrong < th_mix < th_right <= 3.0
    assert se_right < se_0 and se_wrong < se_0 and se_mix < se_0
    assert 8.0 <= theta_to_mastery_score(th_wrong) < theta_to_mastery_score(th_right) <= 96.0


def test_adaptive_all_correct_escalates_difficulty_and_stops_within_5_to_8(tmp_path):
    engine = AdaptiveDiagnosticEngine(data_root=tmp_path)
    started = engine.start_session(user_id="u_strong", domain="math2", self_level="standard")
    sid = started["session_id"]
    cur_q = started["question"]
    seen_ids: list[str] = []
    diffs: list[int] = []
    report = None

    while cur_q is not None:
        seen_ids.append(cur_q["item_id"])
        diffs.append(cur_q["difficulty_level"])
        correct_key = engine.bank.items_by_id[cur_q["item_id"]]["answer"]
        step = engine.submit_answer(
            user_id="u_strong", session_id=sid, item_id=cur_q["item_id"],
            selected_option=correct_key, elapsed_seconds=45,
        )
        assert step["feedback"]["is_correct"] is True
        if step["status"] == "completed":
            report = step["report"]
            break
        cur_q = step["next_question"]

    assert report is not None
    assert 5 <= report["answered_count"] <= 8
    assert len(seen_ids) == len(set(seen_ids)), "同一场摸底不得重复出题"
    assert max(diffs) >= 4, f"连对后应升难至 4–5 星，实际轨迹：{diffs}"
    assert report["accuracy_rate"] == 1.0
    assert report["weaknesses"] == []
    assert report["readiness_tier"] in ("基础较扎实", "具备拔高潜力")


def test_adaptive_all_wrong_steps_down_and_traces_root_causes(tmp_path):
    engine = AdaptiveDiagnosticEngine(data_root=tmp_path)
    started = engine.start_session(user_id="u_weak", domain="math2", self_level="standard")
    sid = started["session_id"]
    cur_q = started["question"]
    diffs: list[int] = []
    report = None

    while cur_q is not None:
        diffs.append(cur_q["difficulty_level"])
        raw = engine.bank.items_by_id[cur_q["item_id"]]
        wrong_key = next(o["key"] for o in raw["options"] if o["key"] != raw["answer"])
        step = engine.submit_answer(
            user_id="u_weak", session_id=sid, item_id=cur_q["item_id"],
            selected_option=wrong_key, elapsed_seconds=65,
        )
        assert step["feedback"]["is_correct"] is False
        if step["status"] == "completed":
            report = step["report"]
            break
        cur_q = step["next_question"]

    assert report is not None
    assert 5 <= report["answered_count"] <= 8
    assert min(diffs) <= 2, f"连续答错应降难至 1–2 星，实际轨迹：{diffs}"
    assert report["readiness_tier"] == "起步夯实期"
    assert len(report["root_causes"]) >= 1
    assert len(report["root_cause_chains"]) >= 1, "连续错到下游与前置节点时应给出清晰前置根因链"
    # 排序验证：前置根因必须排在受牵连薄弱点之前
    roles = [w["role"] for w in report["weaknesses"]]
    if "root_cause" in roles and "downstream_symptom" in roles:
        assert roles.index("root_cause") < roles.index("downstream_symptom")


# ===================================================================== 3. 前置根因溯源精准性
def test_localized_gap_when_prerequisite_passed(tmp_path):
    """前置基础与下游章节均掌握、仅单一中游章节答错时，应精准判定为本节独立薄弱点。"""
    engine = AdaptiveDiagnosticEngine(data_root=tmp_path)
    started = engine.start_session(user_id="u_local", domain="math2", self_level="standard")
    sid = started["session_id"]
    cur_q = started["question"]
    report = None

    # 设定策略：仅 math2_double_integral（或末梢节点 math2_diff_eq）答错，其余前置全部答对
    weak_target = {"math2_double_integral", "math2_diff_eq"}
    while cur_q is not None:
        raw = engine.bank.items_by_id[cur_q["item_id"]]
        if raw["node_id"] in weak_target:
            chosen = next(o["key"] for o in raw["options"] if o["key"] != raw["answer"])
        else:
            chosen = raw["answer"]
        step = engine.submit_answer(
            user_id="u_local", session_id=sid, item_id=cur_q["item_id"],
            selected_option=chosen, elapsed_seconds=50,
        )
        if step["status"] == "completed":
            report = step["report"]
            break
        cur_q = step["next_question"]

    assert report is not None
    strength_ids = {s["node_id"] for s in report["strengths"]}
    weak_by_id = {w["node_id"]: w for w in report["weaknesses"]}
    # 若仅中下游节点错而其前置 math2_integral 已过关，必须判为 localized_gap 且不误怪前置
    for target in weak_target:
        if target in weak_by_id and "math2_integral" in strength_ids:
            assert weak_by_id[target]["role"] == "localized_gap"
            assert "前置基础没问题" in weak_by_id[target]["diagnosis_note"]


def test_midstream_root_cause_chain_when_downstream_also_fails(tmp_path):
    """前置极限已过关，但微分与积分均未通过时，应将微分判为根因并给出「微分 → 积分」链条。"""
    engine = AdaptiveDiagnosticEngine(data_root=tmp_path)
    started = engine.start_session(user_id="u_chain", domain="math2", self_level="beginner")
    sid = started["session_id"]
    cur_q = started["question"]
    report = None

    solid_nodes = {"math_prereq_func", "math2_limit", "math1_linalg"}
    while cur_q is not None:
        raw = engine.bank.items_by_id[cur_q["item_id"]]
        if raw["node_id"] in solid_nodes:
            chosen = raw["answer"]
        else:
            chosen = next(o["key"] for o in raw["options"] if o["key"] != raw["answer"])
        step = engine.submit_answer(
            user_id="u_chain", session_id=sid, item_id=cur_q["item_id"],
            selected_option=chosen, elapsed_seconds=50,
        )
        if step["status"] == "completed":
            report = step["report"]
            break
        cur_q = step["next_question"]

    assert report is not None
    weak_by_id = {w["node_id"]: w for w in report["weaknesses"]}
    if "math2_derivative" in weak_by_id and "math2_integral" in weak_by_id:
        assert weak_by_id["math2_derivative"]["role"] == "root_cause"
        assert weak_by_id["math2_integral"]["role"] == "downstream_symptom"
        assert any(
            "math2_derivative" in c["chain_node_ids"] and "math2_integral" in c["chain_node_ids"]
            for c in report["root_cause_chains"]
        )
    # 极大链去重：不应存在某条链是另一条链的严格前缀
    chains = [c["chain_node_ids"] for c in report["root_cause_chains"]]
    for ch in chains:
        assert not any(len(other) > len(ch) and other[: len(ch)] == ch for other in chains)


# ===================================================================== 4. 软阈值原则（BND-004）
def test_skip_question_early_finish_and_soft_pacing_tip(tmp_path):
    engine = AdaptiveDiagnosticEngine(data_root=tmp_path)
    started = engine.start_session(user_id="u_soft", domain="math2")
    sid = started["session_id"]
    q1 = started["question"]

    # 第 1 题：选择跳过且耗时较长，应返回温和提示与软耗时提醒，不阻断
    s1 = engine.submit_answer(
        user_id="u_soft", session_id=sid, item_id=q1["item_id"],
        skipped=True, elapsed_seconds=320,
    )
    assert s1["ok"] is True
    assert s1["feedback"]["skipped"] is True
    assert s1["feedback"]["soft_pacing_tip"]
    assert s1["next_question"] is not None

    # 第 2 题：正常作答
    q2 = s1["next_question"]
    ans2 = engine.bank.items_by_id[q2["item_id"]]["answer"]
    s2 = engine.submit_answer(
        user_id="u_soft", session_id=sid, item_id=q2["item_id"],
        selected_option=ans2, elapsed_seconds=40,
    )
    assert s2["ok"] is True

    # 软阈值：允许仅做 2 题就提前结束查看当前摸底报告
    fin = engine.finish_early(user_id="u_soft", session_id=sid)
    assert fin["ok"] is True
    assert fin["status"] == "completed"
    rep = fin["report"]
    assert rep["finish_reason"] == "user_early_finish"
    assert rep["answered_count"] == 2
    assert rep["skipped_count"] == 1
    assert any("5 分钟" in note or "思考耗时" in note for note in rep["pacing_notes"])


# ===================================================================== 5. UKB 写安全暂存（BND-002）
def test_stage_to_ukb_trial_candidate_and_forbid_active(tmp_path):
    ensure_data_initialized(tmp_path)
    engine = AdaptiveDiagnosticEngine(data_root=tmp_path)

    # 跑一场带薄弱点的数学二摸底
    started = engine.start_session(user_id="u_demo", domain="math2", self_level="standard")
    sid = started["session_id"]
    cur_q = started["question"]
    while cur_q is not None:
        raw = engine.bank.items_by_id[cur_q["item_id"]]
        wrong_key = next(o["key"] for o in raw["options"] if o["key"] != raw["answer"])
        step = engine.submit_answer(
            user_id="u_demo", session_id=sid, item_id=cur_q["item_id"],
            selected_option=wrong_key, elapsed_seconds=60,
        )
        if step["status"] == "completed":
            report = step["report"]
            break
        cur_q = step["next_question"]

    assert report["weaknesses"], "全错会话必须产出薄弱点"
    # 验证只读公共库考纲参考关联有效
    assert isinstance(report["public_references"], list)

    # 记录公共库与个人库基线计数
    pub_con = open_ukb(public_ukb_db(tmp_path), readonly=True)
    per_con = open_ukb(personal_ukb_db("u_demo", tmp_path), readonly=True)
    try:
        pub_count_before = pub_con.execute("SELECT COUNT(*) FROM entry").fetchone()[0]
        per_active_before = per_con.execute("SELECT COUNT(*) FROM entry WHERE status='active'").fetchone()[0]
        per_total_before = per_con.execute("SELECT COUNT(*) FROM entry").fetchone()[0]
    finally:
        pub_con.close()
        per_con.close()

    # 1) 严禁直写 active（BND-002）
    with pytest.raises(DiagnosticError) as exc:
        engine.stage_weaknesses_to_ukb(user_id="u_demo", session_id=sid, staging_status="active")
    assert exc.value.code == "BND_002_ACTIVE_FORBIDDEN"

    # 2) dry_run 预览不得落库
    preview = engine.stage_weaknesses_to_ukb(user_id="u_demo", session_id=sid, staging_status="trial", dry_run=True)
    assert preview["ok"] is True and preview["dry_run"] is True and preview["staged"] is False
    assert preview["planned_count"] == len(report["weaknesses"])

    per_con = open_ukb(personal_ukb_db("u_demo", tmp_path), readonly=True)
    try:
        assert per_con.execute("SELECT COUNT(*) FROM entry").fetchone()[0] == per_total_before
    finally:
        per_con.close()

    # 3) 正式以 trial 状态暂存到个人库
    receipt = engine.stage_weaknesses_to_ukb(user_id="u_demo", session_id=sid, staging_status="trial")
    assert receipt["ok"] is True
    assert receipt["staged"] is True
    assert receipt["idempotent_replay"] is False
    assert receipt["public_untouched"] is True
    assert receipt["audit_chain_valid"] is True
    assert len(receipt["staged_entries"]) == len(report["weaknesses"])
    assert len(receipt["staged_gaps"]) == len(report["weaknesses"])
    assert all(e["status"] == "trial" for e in receipt["staged_entries"])
    assert all(g["status"] == "open" for g in receipt["staged_gaps"]), "新登记的摸底缺口必须保持 open，不能被自动关闭"

    # 实库核查：公共库零改动、个人库 active 数量零增长、新增条目均为 trial、审计哈希链完好
    pub_con = open_ukb(public_ukb_db(tmp_path), readonly=True)
    per_con = open_ukb(personal_ukb_db("u_demo", tmp_path), readonly=True)
    try:
        assert pub_con.execute("SELECT COUNT(*) FROM entry").fetchone()[0] == pub_count_before
        assert per_con.execute("SELECT COUNT(*) FROM entry WHERE status='active'").fetchone()[0] == per_active_before
        assert verify_audit_chain(per_con) is True
        for e in receipt["staged_entries"]:
            row = per_con.execute("SELECT status, type_id FROM entry WHERE entry_id=?", (e["entry_id"],)).fetchone()
            assert row["status"] == "trial"
            assert row["type_id"] == "failure_pattern"
        for g in receipt["staged_gaps"]:
            grow = per_con.execute("SELECT status FROM ukb_gap WHERE gap_id=?", (g["gap_id"],)).fetchone()
            assert grow["status"] == "open"
    finally:
        pub_con.close()
        per_con.close()

    # 4) 幂等重放不重复写库
    replay = engine.stage_weaknesses_to_ukb(user_id="u_demo", session_id=sid, staging_status="trial")
    assert replay["ok"] is True and replay["idempotent_replay"] is True

    # 5) 另一场会话使用 candidate 状态同样合法且不写 active
    s_cand = engine.start_session(user_id="u_cand", domain="politics", min_questions=5, max_questions=6)
    cid = s_cand["session_id"]
    cq = s_cand["question"]
    while cq is not None:
        raw = engine.bank.items_by_id[cq["item_id"]]
        wrong_key = next(o["key"] for o in raw["options"] if o["key"] != raw["answer"])
        st = engine.submit_answer(user_id="u_cand", session_id=cid, item_id=cq["item_id"], selected_option=wrong_key)
        if st["status"] == "completed":
            break
        cq = st["next_question"]
    cand_receipt = engine.stage_weaknesses_to_ukb(user_id="u_cand", session_id=cid, staging_status="candidate")
    assert cand_receipt["ok"] is True
    assert cand_receipt["staged_entries"]
    assert all(e["status"] == "candidate" for e in cand_receipt["staged_entries"])
    cand_con = open_ukb(personal_ukb_db("u_cand", tmp_path), readonly=True)
    try:
        assert cand_con.execute("SELECT COUNT(*) FROM entry WHERE status='active'").fetchone()[0] == 0
        assert verify_audit_chain(cand_con) is True
    finally:
        cand_con.close()


# ===================================================================== 6. 去 AI 味文案巡检（BND-003）
def test_clean_ui_copy_no_engineering_jargon_in_user_facing_text(tmp_path):
    forbidden_jargon = re.compile(
        r"\b(SQLite|WAL|RAG|IRT|EAP|DAG|theta|PAMD|UUID|FastAPI|JSON|UKB|Chroma|FAISS)\b",
        re.IGNORECASE,
    )
    bank = DiagnosticBank.load()
    # 扫描题库里所有面向考生的文本
    for dom in bank.list_domains_summary():
        assert not forbidden_jargon.search(dom["description"]), dom["description"]
    for node in bank.nodes_by_id.values():
        assert not forbidden_jargon.search(node["title"]), node["title"]
        assert not forbidden_jargon.search(node["remedy_tip"]), node["remedy_tip"]
    for item in bank.items_by_id.values():
        assert not forbidden_jargon.search(item["stem"]), item["stem"]
        assert not forbidden_jargon.search(item["explanation"]), item["explanation"]

    # 扫描生成报告的所有面向考生文案
    engine = AdaptiveDiagnosticEngine(data_root=tmp_path, bank=bank)
    started = engine.start_session(user_id="u_copy", domain="eng2")
    sid = started["session_id"]
    cq = started["question"]
    while cq is not None:
        raw = bank.items_by_id[cq["item_id"]]
        wrong_key = next(o["key"] for o in raw["options"] if o["key"] != raw["answer"])
        st = engine.submit_answer(user_id="u_copy", session_id=sid, item_id=cq["item_id"], selected_option=wrong_key)
        if st["status"] == "completed":
            rep = st["report"]
            break
        cq = st["next_question"]

    user_texts = [
        rep["readiness_tier"],
        rep["headline_summary"],
        rep["stage_hint_note"],
        *rep["pacing_notes"],
        *rep["action_plan"],
        *(w["diagnosis_note"] for w in rep["weaknesses"]),
        *(w["remedy_tip"] for w in rep["weaknesses"]),
    ]
    for txt in user_texts:
        assert not forbidden_jargon.search(txt), f"面向考生文案中出现工程黑话：{txt}"


# ===================================================================== 7. FastAPI 路由端到端测试
def test_fastapi_routes_full_lifecycle_and_negative_cases(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOYAN_DATA_ROOT", str(tmp_path))
    app = create_diagnostic_app()
    client = TestClient(app)

    # 1) 学科列表
    r_dom = client.get("/api/diagnostic/domains")
    assert r_dom.status_code == 200
    assert any(d["domain"] == "major_408" for d in r_dom.json()["domains"])

    # 2) 非法学科返回 400
    r_bad = client.post("/api/diagnostic/sessions", json={"domain": "unknown_subj", "user_id": "u_api"})
    assert r_bad.status_code == 400
    assert r_bad.json()["detail"]["code"] == "UNKNOWN_DOMAIN"

    # 3) 正常开局
    r_start = client.post("/api/diagnostic/sessions", json={
        "domain": "major_408", "user_id": "u_api", "self_level": "standard",
    })
    assert r_start.status_code == 200
    body = r_start.json()
    sid = body["session_id"]
    cur_q = body["question"]
    assert "answer" not in cur_q

    # 4) 负向用例：非法选项 / 错题号
    r_inv_opt = client.post(f"/api/diagnostic/sessions/{sid}/answer", json={
        "user_id": "u_api", "item_id": cur_q["item_id"], "selected_option": "Z",
    })
    assert r_inv_opt.status_code == 400
    assert r_inv_opt.json()["detail"]["code"] == "INVALID_OPTION"

    r_mismatch = client.post(f"/api/diagnostic/sessions/{sid}/answer", json={
        "user_id": "u_api", "item_id": "wrong_item_id", "selected_option": "A",
    })
    assert r_mismatch.status_code == 400
    assert r_mismatch.json()["detail"]["code"] == "ITEM_MISMATCH"

    # 5) 断点恢复会话
    r_get = client.get(f"/api/diagnostic/sessions/{sid}", params={"user_id": "u_api"})
    assert r_get.status_code == 200
    assert r_get.json()["question"]["item_id"] == cur_q["item_id"]

    # 6) 逐题作答直至自动完成（交替对错）
    bank = DiagnosticBank.load()
    idx = 0
    report = None
    while cur_q is not None:
        raw = bank.items_by_id[cur_q["item_id"]]
        if idx % 2 == 0:
            choice = raw["answer"]
        else:
            choice = next(o["key"] for o in raw["options"] if o["key"] != raw["answer"])
        r_ans = client.post(f"/api/diagnostic/sessions/{sid}/answer", json={
            "user_id": "u_api", "item_id": cur_q["item_id"],
            "selected_option": choice, "elapsed_seconds": 55,
        })
        assert r_ans.status_code == 200
        step = r_ans.json()
        idx += 1
        if step["status"] == "completed":
            report = step["report"]
            break
        cur_q = step["next_question"]

    assert report is not None
    assert 5 <= report["answered_count"] <= 8

    # 7) 结束后再次提交答案返回 400
    r_after = client.post(f"/api/diagnostic/sessions/{sid}/answer", json={
        "user_id": "u_api", "selected_option": "A",
    })
    assert r_after.status_code == 400
    assert r_after.json()["detail"]["code"] == "SESSION_ALREADY_FINISHED"

    # 8) 读取报告
    r_rep = client.get(f"/api/diagnostic/sessions/{sid}/report", params={"user_id": "u_api"})
    assert r_rep.status_code == 200
    assert r_rep.json()["report"]["session_id"] == sid

    # 9) 暂存到个人库：先拒 active -> 再 dry_run -> 再 trial 正式落盘
    r_act = client.post(f"/api/diagnostic/sessions/{sid}/stage-ukb", json={
        "user_id": "u_api", "staging_status": "active",
    })
    assert r_act.status_code == 400
    assert r_act.json()["detail"]["code"] == "BND_002_ACTIVE_FORBIDDEN"

    r_dry = client.post(f"/api/diagnostic/sessions/{sid}/stage-ukb", json={
        "user_id": "u_api", "staging_status": "trial", "dry_run": True,
    })
    assert r_dry.status_code == 200 and r_dry.json()["dry_run"] is True

    r_stg = client.post(f"/api/diagnostic/sessions/{sid}/stage-ukb", json={
        "user_id": "u_api", "staging_status": "trial",
    })
    assert r_stg.status_code == 200
    stg_body = r_stg.json()
    assert stg_body["staged"] is True
    assert stg_body["public_untouched"] is True
    assert stg_body["audit_chain_valid"] is True

    # 10) 会话列表查询
    r_list = client.get("/api/diagnostic/sessions", params={"user_id": "u_api"})
    assert r_list.status_code == 200
    sessions = r_list.json()["sessions"]
    assert any(s["session_id"] == sid and s["staged_to_ukb"] is True for s in sessions)

    # 11) 提前交卷接口
    r_early_start = client.post("/api/diagnostic/sessions", json={"domain": "eng1", "user_id": "u_api"})
    esid = r_early_start.json()["session_id"]
    r_early_fin = client.post(f"/api/diagnostic/sessions/{esid}/finish", json={"user_id": "u_api"})
    assert r_early_fin.status_code == 200
    assert r_early_fin.json()["report"]["finish_reason"] == "user_early_finish"


# ===================================================================== 8. 全学科回归与 CLI 冒烟
@pytest.mark.parametrize("domain", ["math2", "math1", "math3", "eng2", "eng1", "politics", "major_408"])
def test_all_domains_complete_cleanly_end_to_end(tmp_path, domain):
    engine = AdaptiveDiagnosticEngine(data_root=tmp_path)
    started = engine.start_session(user_id=f"u_{domain}", domain=domain)
    sid = started["session_id"]
    cq = started["question"]
    step_idx = 0
    while cq is not None:
        raw = engine.bank.items_by_id[cq["item_id"]]
        choice = raw["answer"] if step_idx % 3 == 0 else next(
            o["key"] for o in raw["options"] if o["key"] != raw["answer"]
        )
        res = engine.submit_answer(
            user_id=f"u_{domain}", session_id=sid, item_id=cq["item_id"],
            selected_option=choice, elapsed_seconds=45,
        )
        step_idx += 1
        if res["status"] == "completed":
            assert 5 <= res["report"]["answered_count"] <= 8
            break
        cq = res["next_question"]
    stg = engine.stage_weaknesses_to_ukb(user_id=f"u_{domain}", session_id=sid, staging_status="trial")
    assert stg["ok"] is True and stg["public_untouched"] is True and stg["audit_chain_valid"] is True


def test_cli_validate_and_simulate_isolated():
    p1 = subprocess.run(
        [sys.executable, "-m", "backend.kb.diagnostic_cli", "--mode", "validate-bank"],
        cwd=str(REPO_ROOT), capture_output=True, text=True, encoding="utf-8", timeout=30,
    )
    assert p1.returncode == 0, f"stderr={p1.stderr}\nstdout={p1.stdout}"
    assert "[PASS]" in p1.stdout

    p2 = subprocess.run(
        [sys.executable, "-m", "backend.kb.diagnostic_cli", "--mode", "simulate", "--domain", "math2"],
        cwd=str(REPO_ROOT), capture_output=True, text=True, encoding="utf-8", timeout=60,
    )
    assert p2.returncode == 0, f"stderr={p2.stderr}\nstdout={p2.stdout}"
    assert "[PASS]" in p2.stdout
    assert "BND-002" in p2.stdout
