"""TC-05（联邦门面/双盲/考季过滤/目录构建）、TC-06（四槽位上下文编译）、TC-07（Agent 适配器）。"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.agent_bridge.contracts import AgentTurnRequest, CompiledContextPacket  # noqa: E402
from backend.agent_bridge.demo_adapter import DemoRuleAdapter  # noqa: E402
from backend.agent_bridge.gateway import AgentGateway, create_gateway  # noqa: E402
from backend.agent_bridge.zcode_adapter import (  # noqa: E402
    ZCodeOpenSourceAdapter,
    build_launch_spec,
    parse_stream_json_line,
)
from backend.db.seed_demo import (  # noqa: E402
    PUBLIC_EXAMS_ENTRY_ID,
    PUBLIC_EXPIRED_ENTRY_ID,
    PUBLIC_MEMORY_ENTRY_ID,
    PUBLIC_SYLLABUS_ENTRY_ID,
    ensure_data_initialized,
)
from backend.kb.context_compiler import compile_context  # noqa: E402
from backend.ukb_core import growth as G  # noqa: E402
from backend.ukb_core.facade import KaoyanUkbFacade  # noqa: E402
from backend.ukb_core.hierarchy import CategoryGuard  # noqa: E402


@pytest.fixture()
def seeded_root(tmp_path, monkeypatch):
    ensure_data_initialized(tmp_path)
    monkeypatch.setenv("KAOYAN_DATA_ROOT", str(tmp_path))
    return tmp_path


# ------------------------------------------------------------------ TC-05
def test_tc05_facade_federation_and_blind_scope(seeded_root):
    facade = KaoyanUkbFacade(seeded_root, "u_demo", current_exam_cycle=2027)
    assert facade.public_db.is_file() and facade.personal_db.is_file()

    pub = facade.read_entry("e_pub_rule_source", scope="public")
    assert pub.get("found_in") == "public" and pub["category"] == "rules"
    per = facade.read_entry("e_per_rule_def_first", scope="personal")
    assert per.get("found_in") == "personal" and per["type_id"] == "rule"

    # 写操作严格只落 personal
    pub_before = facade.get_glassbox_snapshot()["public"]["total"]
    res = facade.stage_personal_evolution({
        "domain": "math2", "gap_kind": "blocker",
        "pillar": "gap", "title": "TC05 新盲区：中值定理前提未验",
        "goal": "中值定理前先验端点连续与开区间可导",
        "missing_mechanism": "没有检查罗尔定理三个条件",
    })
    assert res["ok"] and res.get("gap_id")
    gaps = G.list_gaps(facade.personal_db)
    assert any(g["gap_id"] == res["gap_id"] for g in gaps)
    assert facade.get_glassbox_snapshot()["public"]["total"] == pub_before

    # mock_exam_strict 下读取 exams 大类返回 OUT_OF_BLIND_SCOPE
    blocked = facade.read_entry(PUBLIC_EXAMS_ENTRY_ID, blind_preset="mock_exam_strict")
    assert blocked["error"] == "OUT_OF_BLIND_SCOPE"
    assert "exams" in blocked["excluded_categories"]
    assert set(blocked["excluded_categories"]) == {"syllabus", "exams", "templates", "memory"}
    # memory/syllabus 同样被屏蔽
    for eid, cat in ((PUBLIC_MEMORY_ENTRY_ID, "memory"), (PUBLIC_SYLLABUS_ENTRY_ID, "syllabus")):
        r = facade.read_entry(eid, blind_preset="mock_exam_strict")
        assert r["error"] == "OUT_OF_BLIND_SCOPE" and cat in r["excluded_categories"]

    consult_mock = facade.consult_topic("二重积分极坐标", domain="math2", blind_preset="mock_exam_strict")
    assert consult_mock["topic_cards"], "rules/references 仍应可读"
    assert all(c["category"] not in {"syllabus", "exams", "templates", "memory"}
               for c in consult_mock["topic_cards"])
    assert consult_mock["open_gaps"] == [] and consult_mock["cross_domain_bridges"] == []

    # CategoryGuard 只能加严，不能放宽服务下限
    strict_guard = CategoryGuard(base_preset="mock_exam_strict")
    relaxed = strict_guard.effective("normal_study")
    assert set(relaxed["excluded_categories"]) == {"syllabus", "exams", "templates", "memory"}
    assert relaxed["include_trial"] is False
    tight = strict_guard.effective("normal_study", extra_exclude=["references"])
    assert "references" in tight["excluded_categories"]
    assert "syllabus" in tight["excluded_categories"]


def test_tc05_exam_cycle_filter_and_hierarchy(seeded_root):
    facade = KaoyanUkbFacade(seeded_root, "u_demo", current_exam_cycle=2027)
    consult = facade.consult_topic("数学二 考纲 政策", domain="math2", exam_cycle=2027)
    ids = [c["entry_id"] for c in consult["topic_cards"]]
    assert PUBLIC_EXPIRED_ENTRY_ID not in ids
    assert consult["exam_cycle"] == 2027

    expired = facade.read_entry(PUBLIC_EXPIRED_ENTRY_ID)
    assert expired["error"] == "EXAM_CYCLE_EXPIRED"
    assert expired["exam_cycle"] == 2024 and expired["current_exam_cycle"] == 2027
    # 历史考季显式查询可见
    old = facade.read_entry(PUBLIC_EXPIRED_ENTRY_ID, exam_cycle=2024)
    assert old["entry_id"] == PUBLIC_EXPIRED_ENTRY_ID
    # 默认 2027 查询下，无年份限制与 2027 条目正常返回
    assert facade.read_entry("e_pub_rule_source")["entry_id"] == "e_pub_rule_source"
    assert facade.read_entry(PUBLIC_SYLLABUS_ENTRY_ID)["entry_id"] == PUBLIC_SYLLABUS_ENTRY_ID

    res = facade.build_hierarchy(out_dir=seeded_root / "public_kb" / "hierarchy")
    assert res["errors"] == []
    cat_md = Path(res["categories_md"])
    manifest_path = Path(res["manifest_path"])
    assert cat_md.is_file() and manifest_path.is_file()
    assert "六大类目录" in cat_md.read_text(encoding="utf-8")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["errors"] == []
    assert set(manifest["categories"].keys()) == {
        "rules", "memory", "syllabus", "exams", "templates", "references"
    }
    for cid in ("rules", "syllabus", "exams"):
        assert manifest["categories"][cid]["entry_count"] >= 1


# ------------------------------------------------------------------ TC-06
def test_tc06_compile_context_slots_and_stable_hash(seeded_root):
    p1 = compile_context("u_demo", "math_tutor", "math2", "二重积分极坐标怎么定限",
                         target_node_id="math2_double_integral")
    p2 = compile_context("u_demo", "math_tutor", "math2", "二重积分极坐标怎么定限",
                         target_node_id="math2_double_integral")
    assert isinstance(p1, CompiledContextPacket)
    assert len(p1.context_hash) == 64
    assert p1.context_hash == p2.context_hash

    assert p1.slot1_hard_constraints["exam_cycle"] == 2027
    assert p1.slot1_hard_constraints["anti_hallucination_rules"]
    assert p1.slot1_hard_constraints["advisory_thresholds"]["stage_gate_hint_score"] == 65
    assert p1.slot1_hard_constraints["target_schools"], "应有目标院校考情"
    for t in p1.slot1_hard_constraints["target_schools"]:
        if t.get("admission_fact"):
            assert t["admission_fact"]["source_ref"].strip()
    assert p1.slot2_target_knowledge["topic_cards"], "正常模式应有知识卡"
    assert p1.slot2_target_knowledge["target_node"] is not None
    assert p1.slot2_target_knowledge["target_node"]["node_id"] == "math2_double_integral"
    assert p1.slot3_student_twin["weak_nodes"]
    assert p1.slot3_student_twin["open_gap_titles"]
    assert p1.slot4_drilldown_index["entries"]
    assert p1.total_chars <= 12000
    d = p1.to_dict()
    for key in ("slot1_hard_constraints", "slot2_target_knowledge",
                "slot3_student_twin", "slot4_drilldown_index", "context_hash"):
        assert key in d


def test_tc06_mock_exam_strict_no_leak(seeded_root):
    packet = compile_context(
        "u_demo", "math_tutor", "math2", "二重积分极坐标定限",
        target_node_id="math2_double_integral", blind_preset="mock_exam_strict",
    )
    assert set(packet.excluded_categories) == {"syllabus", "exams", "templates", "memory"}
    slot2 = packet.slot2_target_knowledge
    slot4 = packet.slot4_drilldown_index
    assert slot2["target_node"] is None
    assert slot2["open_gaps"] == []
    assert slot2["cross_domain_bridges"] == []
    assert slot4["open_gap_ids"] == []

    blob = json.dumps({
        "slot2": {k: v for k, v in slot2.items() if k not in ("query", "domain")},
        "slot4": slot4,
    }, ensure_ascii=False)
    forbidden_markers = [
        "2026 数学二真题第 18 题",
        "二重积分极坐标定限",
        "画区域草图",
        "面积元 dxdy = r dr dθ",
        "分式极限忘记查分母为零",
        "数学 L1-L3 变式出题骨架",
        PUBLIC_EXAMS_ENTRY_ID,
        PUBLIC_SYLLABUS_ENTRY_ID,
        PUBLIC_MEMORY_ENTRY_ID,
        "e_pub_tpl_math_variant",
        "math2_double_integral",
    ]
    for marker in forbidden_markers:
        assert marker not in blob, f"mock_exam_strict 泄漏了被屏蔽内容: {marker}"
    allowed = {"rules", "references"}
    assert all(c["category"] in allowed for c in slot2["topic_cards"])
    assert all(c["category"] in allowed for c in slot4["entries"])
    # 正常模式与盲测模式 context_hash 必须不同
    normal = compile_context("u_demo", "math_tutor", "math2", "二重积分极坐标定限",
                             target_node_id="math2_double_integral")
    assert normal.context_hash != packet.context_hash


# ------------------------------------------------------------------ TC-07
def _fake_packet() -> CompiledContextPacket:
    return CompiledContextPacket(
        user_id="u_demo", agent_role="math_tutor", subject_domain="math2",
        query="二重积分极坐标怎么定限", blind_preset="normal_study",
        target_node_id=None, max_chars=12000, context_hash="a" * 64,
        slot1_hard_constraints={"exam_cycle": 2027, "identity": {}},
        slot2_target_knowledge={"topic_cards": []},
        slot3_student_twin={}, slot4_drilldown_index={"entries": []},
        excluded_categories=[], generated_at="2026-12-24T00:00:00+00:00",
    )


def test_tc07_demo_adapter_full_event_chain(seeded_root):
    packet = compile_context("u_demo", "math_tutor", "math2", "二重积分极坐标怎么定限")
    req = AgentTurnRequest(user_id="u_demo", role="math_tutor", subject_domain="math2",
                           query="二重积分极坐标怎么定限")
    adapter = DemoRuleAdapter()
    assert isinstance(adapter, AgentGateway)

    async def collect():
        return [ev async for ev in adapter.stream_turn(req, packet)]

    events = asyncio.run(collect())
    types = [e.type for e in events]
    assert types[0] == "meta" and types[-1] == "done"
    for required in ("meta", "text_delta", "latex_block", "artifact",
                     "action_chips", "writeback_proposal", "done"):
        assert required in types, f"缺少事件 {required}"
    assert types.index("meta") < types.index("text_delta") < types.index("latex_block")
    assert types.index("latex_block") < types.index("artifact") < types.index("action_chips")
    assert types.index("action_chips") < types.index("writeback_proposal") < types.index("done")

    meta = events[0].data
    assert meta["adapter"] == "demo"
    assert meta["context_hash"] == packet.context_hash
    assert meta["blind_preset"] == "normal_study"
    assert "slots_summary" in meta

    latex_events = [e for e in events if e.type == "latex_block"]
    assert len(latex_events) == 1
    assert len(latex_events[0].data["latex"]) > 10
    assert "\\" in latex_events[0].data["latex"]
    # 公式不拆散到 text_delta 里
    text_joined = "".join(e.data["text"] for e in events if e.type == "text_delta")
    assert "\\lim" not in text_joined and "\\frac" not in text_joined

    artifact = next(e for e in events if e.type == "artifact")
    assert artifact.data["kind"] and artifact.data["title"] and isinstance(artifact.data["payload"], dict)
    chips = next(e for e in events if e.type == "action_chips")
    assert len(chips.data["chips"]) >= 3
    proposal = next(e for e in events if e.type == "writeback_proposal")
    assert proposal.data["status"] == "staged"
    for item in proposal.data["items"]:
        assert item["target_status"] in ("trial", "candidate", "quarantined")
    done = events[-1].data
    assert done["status"] == "ok" and done["context_hash"] == packet.context_hash


def test_tc07_zcode_launch_spec_and_stream_parser(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOYAN_DATA_ROOT", str(tmp_path))
    monkeypatch.delenv("ZCODE_DATA_ROOT", raising=False)
    fake_cli = tmp_path / "fake-zcode.exe"
    fake_cli.write_text("stub", encoding="utf-8")
    monkeypatch.setenv("ZCODE_CLI_CMD", str(fake_cli))
    monkeypatch.setenv("OPENAI_API_KEY", "sk-should-not-leak-123456789")
    req = AgentTurnRequest(user_id="u_demo", role="examiner", subject_domain="math2",
                           query="出一题变式", blind_preset="socratic_hint",
                           session_id="sess-resume-01")
    packet = _fake_packet()
    adapter = ZCodeOpenSourceAdapter()
    spec = adapter.build_launch_spec(req, packet)
    assert isinstance(spec["args"], list)
    assert spec["shell"] is False
    assert all(isinstance(a, str) for a in spec["args"])
    args = spec["args"]
    assert "--output-format" in args
    assert args[args.index("--output-format") + 1] == "stream-json"
    assert "--no-color" in args
    assert "--resume" in args
    assert args[args.index("--resume") + 1] == "sess-resume-01"
    assert "--prompt" in args
    assert "--cwd" in args
    assert "--disallowed-tools" in args and "AskUserQuestion" in args[args.index("--disallowed-tools") + 1]
    assert spec["executable"] == str(fake_cli)
    assert spec["cli_configured"] is True

    env = spec["env"]
    iso = spec["isolated_home"]
    assert env["HOME"] == iso and env["USERPROFILE"] == iso
    assert env["ZCODE_DATA_BASE_DIR"] == iso
    assert iso.startswith(str(tmp_path / "zcode_runs" / "u_demo"))
    assert "OPENAI_API_KEY" not in env
    assert "ZCODE_CLI_CMD" not in env
    # 仅保留系统白名单变量
    allowed_system = {"path", "systemroot", "windir", "comspec", "pathext", "temp", "tmp", "tmpdir"}
    for key in env:
        if key not in {"HOME", "USERPROFILE", "ZCODE_DATA_BASE_DIR", "ZCODE_STORAGE_DIR",
                       "PYTHONIOENCODING", "PYTHONUTF8"}:
            assert key.lower() in allowed_system, f"环境变量越界: {key}"

    # 每次独立运行的隔离目录不同
    spec2 = build_launch_spec(req, packet, cli_cmd=str(fake_cli), data_root=tmp_path)
    assert spec2["isolated_home"] != iso
    assert req.session_id == "sess-resume-01"

    # stream-json 行解析：文本 + sessionId/traceId
    line_text = json.dumps({
        "type": "assistant",
        "message": {"content": [{"type": "text", "text": "先看分母是否为零"}]},
        "sessionId": "sess-abc", "traceId": "trace-xyz",
    }, ensure_ascii=False)
    evs = parse_stream_json_line(line_text, run_id="run_t1")
    assert any(e.type == "text_delta" and e.data["text"] == "先看分母是否为零" for e in evs)
    assert all(e.data.get("session_id") == "sess-abc" for e in evs)
    assert all(e.data.get("trace_id") == "trace-xyz" for e in evs)

    line_result = json.dumps({
        "type": "result", "result": "最终回答", "sessionId": "sess-abc",
        "traceId": "trace-xyz", "is_error": False,
    }, ensure_ascii=False)
    evs2 = parse_stream_json_line(line_result, run_id="run_t1")
    assert any(e.type == "text_delta" and e.data["text"] == "最终回答" for e in evs2)
    done = next(e for e in evs2 if e.type == "done")
    assert done.data["session_id"] == "sess-abc"
    assert done.data["trace_id"] == "trace-xyz"
    assert done.data["status"] == "ok"

    line_err = json.dumps({"type": "error", "code": "E_CLI", "message": "模型调用失败"})
    evs3 = parse_stream_json_line(line_err)
    assert evs3 and evs3[0].type == "error"
    assert evs3[0].data["code"] == "E_CLI"
    assert parse_stream_json_line("") == []
    assert parse_stream_json_line("not-json") == []


def test_tc07_negative_unconfigured_cli_returns_error(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOYAN_DATA_ROOT", str(tmp_path))
    monkeypatch.delenv("ZCODE_CLI_CMD", raising=False)
    monkeypatch.delenv("ZCODE_CJS_PATH", raising=False)
    monkeypatch.delenv("ZCODE_DATA_ROOT", raising=False)
    adapter = ZCodeOpenSourceAdapter()
    req = AgentTurnRequest(user_id="u_demo", role="math_tutor", subject_domain="math2", query="测试")
    packet = _fake_packet()

    async def collect():
        return [ev async for ev in adapter.stream_turn(req, packet)]

    events = asyncio.run(collect())
    types = [e.type for e in events]
    assert "error" in types, types
    err = next(e for e in events if e.type == "error")
    assert err.data["code"] == "ZCODE_CLI_NOT_CONFIGURED"
    assert err.data.get("message")
    # 绝不静默伪造成功：不得产生 text_delta，done 必须标记 error
    assert "text_delta" not in types
    assert events[-1].type == "done"
    assert events[-1].data["status"] == "error"
    desc = adapter.describe()
    assert desc["configured"] is False

    # 工厂按环境变量切换
    monkeypatch.setenv("KAOYAN_AGENT_BACKEND", "demo")
    assert isinstance(create_gateway(), DemoRuleAdapter)
    monkeypatch.setenv("KAOYAN_AGENT_BACKEND", "zcode")
    assert isinstance(create_gateway(), ZCodeOpenSourceAdapter)
