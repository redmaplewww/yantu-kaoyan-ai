"""研途零依赖 stdio MCP 服务（JSON-RPC 2.0，兼容 python -I）。

stdout 仅输出协议帧；所有诊断信息走 stderr。
"""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import json
import os
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from backend.db.connection import connect  # noqa: E402
from backend.settings import (  # noqa: E402
    MPC_SERVER_PATH,  # noqa: F401  (re-export handy in diagnostics)
    app_db_path,  # noqa: E402
    get_data_root,
)
from backend.ukb_core.facade import KaoyanUkbFacade  # noqa: E402
from backend.ukb_core import growth as G  # noqa: E402
from backend.ukb_core.writer import UKBWriteError, WRITABLE_STATUSES  # noqa: E402

SERVER_NAME = "kaoyan_kb"
SERVER_VERSION = "1.0.0"
DEFAULT_PROTOCOL_VERSION = "2024-11-05"

INSTRUCTIONS = """研途考研知识库 MCP 服务（双实例 UKB：公共库只读 + 个人库读写）。
使用规则：
1. kaoyan_consult_kb：先立体定位相关主题卡、未销项盲区与 L3 原理桥；
2. kaoyan_read_kb：按 entry_id 精读知识卡；全真模考/阶段门禁须传 blind_preset="mock_exam_strict"，越界会返回 OUT_OF_BLIND_SCOPE；
3. kaoyan_get_student_twin：读取考生画像、掌握度、顽固病灶与近期打分；
4. kaoyan_stage_evolution：提交沉疴/经验提案，仅允许 trial / candidate / quarantined，严禁直写 active；
5. 涉及分数线、招生名额、政策条文必须携带 source_ref，无出处时明确说明暂无官方数据并以目标校研招网为准。"""

TOOLS = [
    {
        "name": "kaoyan_consult_kb",
        "description": "立体检索公共库与个人库：返回主题知识卡、未销项盲区 open_gaps 与 L3 跨域原理桥，严格遵守盲测预设。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "检索问题或考点描述"},
                "domain": {"type": "string", "description": "学科域，如 math2 / eng2 / politics / major_408"},
                "mode": {"type": "string", "enum": ["plan", "rescue", "study"], "default": "plan"},
                "blind_preset": {"type": "string", "enum": ["normal_study", "socratic_hint", "feynman_challenger", "mock_exam_strict"], "default": "normal_study"},
                "user_id": {"type": "string", "description": "可选，覆盖默认考生 ID"},
            },
            "required": ["query"],
        },
    },
    {
        "name": "kaoyan_read_kb",
        "description": "按 entry_id 读取完整知识卡；盲测越界返回 OUT_OF_BLIND_SCOPE。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "entry_id": {"type": "string", "description": "规范条目 ID"},
                "scope": {"type": "string", "enum": ["auto", "public", "personal"], "default": "auto"},
                "blind_preset": {"type": "string", "enum": ["normal_study", "socratic_hint", "feynman_challenger", "mock_exam_strict"], "default": "normal_study"},
            },
            "required": ["entry_id"],
        },
    },
    {
        "name": "kaoyan_get_student_twin",
        "description": "获取考生画像、考纲锁、薄弱考点、顽固病灶、未销项盲区与近期五维打分。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "user_id": {"type": "string", "description": "考生 ID，默认取环境变量 KAOYAN_USER_ID"},
                "subject": {"type": "string", "description": "可选学科域过滤"},
            },
        },
    },
    {
        "name": "kaoyan_stage_evolution",
        "description": "将错因病灶、方法或教学偏好作为 trial/candidate 提案写入个人库（硬禁止直写 active）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "user_id": {"type": "string", "description": "考生 ID"},
                "payload": {"type": "object", "description": "进化提案 payload（domain/pillar/status/type_id/title/fields/...）"},
            },
            "required": ["payload"],
        },
    },
]


def _now_user() -> str:
    return os.environ.get("KAOYAN_USER_ID", "u_demo").strip() or "u_demo"


def _cycle() -> int:
    try:
        return int(os.environ.get("KAOYAN_EXAM_CYCLE", "2027"))
    except ValueError:
        return 2027


def _base_preset() -> str:
    preset = os.environ.get("KAOYAN_BLIND_PRESET", "normal_study").strip()
    return preset or "normal_study"


def _ensure_ready() -> None:
    root = get_data_root()
    db = app_db_path(root)
    if not db.is_file():
        try:
            from backend.db.seed_demo import ensure_data_initialized
            ensure_data_initialized(root)
        except Exception as exc:  # pragma: no cover - 诊断走 stderr
            print(f"[kaoyan_mcp] lazy init failed: {exc}", file=sys.stderr)


def _facade(user_id: str | None = None) -> KaoyanUkbFacade:
    _ensure_ready()
    return KaoyanUkbFacade(
        get_data_root(), (user_id or _now_user()), current_exam_cycle=_cycle(),
        base_preset=_base_preset(),
    )


def _tool_consult_kb(args: dict) -> dict:
    facade = _facade(args.get("user_id"))
    query = str(args.get("query") or "").strip()
    if not query:
        return {"ok": False, "error": "FIELD_MISSING", "message": "query is required"}
    domain = str(args.get("domain") or args.get("subject_domain") or "")
    mode = str(args.get("mode") or "plan")
    preset = str(args.get("blind_preset") or "normal_study")
    return facade.consult_topic(query, domain=domain, mode=mode, blind_preset=preset)


def _tool_read_kb(args: dict) -> dict:
    facade = _facade(args.get("user_id"))
    entry_id = str(args.get("entry_id") or "").strip()
    if not entry_id:
        return {"ok": False, "error": "FIELD_MISSING", "message": "entry_id is required"}
    scope = str(args.get("scope") or "auto")
    preset = str(args.get("blind_preset") or "normal_study")
    return facade.read_entry(entry_id, blind_preset=preset, scope=scope)


def _tool_student_twin(args: dict) -> dict:
    _ensure_ready()
    user_id = str(args.get("user_id") or _now_user())
    subject = str(args.get("subject") or "")
    root = get_data_root()
    con = connect(app_db_path(root))
    try:
        profile = con.execute(
            "SELECT p.*, u.username, u.display_name FROM user_profiles p JOIN users u ON u.user_id=p.user_id WHERE p.user_id=?",
            (user_id,),
        ).fetchone()
        targets = con.execute(
            """SELECT uts.tier, uts.target_score, uts.major_code, uts.calibration_note,
                      sc.school_code, sc.school_name
               FROM user_target_schools uts LEFT JOIN schools_catalog sc ON sc.school_code=uts.school_code
               WHERE uts.user_id=?""", (user_id,)
        ).fetchall()
        stage = con.execute(
            "SELECT stage_name, subject_weights_json, pass_gate_score_hint, status FROM study_stage_plans WHERE user_id=? AND is_active=1 LIMIT 1",
            (user_id,),
        ).fetchone()
        mastery_sql = """
            SELECT n.node_id, n.domain, n.chapter_title, n.node_title, n.weight_stars,
                   m.state, m.accuracy_rate, m.feynman_best_score
            FROM syllabus_nodes_index n
            LEFT JOIN user_node_mastery m ON m.node_id=n.node_id AND m.user_id=?
            WHERE 1=1
        """
        params: list = [user_id]
        if subject:
            mastery_sql += " AND n.domain=?"
            params.append(subject)
        mastery_sql += " ORDER BY CASE COALESCE(m.state,'unseen') WHEN 'degraded' THEN 0 WHEN 'learning' THEN 1 WHEN 'unseen' THEN 2 ELSE 3 END, COALESCE(m.accuracy_rate,0) ASC LIMIT 12"
        mastery = con.execute(mastery_sql, params).fetchall()
        errors = con.execute(
            """SELECT error_id, subject, node_id, breakpoint_diagnosis, error_causes_json,
                      strike_pass_count, status FROM error_questions
               WHERE user_id=? AND status='active' ORDER BY created_at DESC LIMIT 8""",
            (user_id,),
        ).fetchall()
        reviews = con.execute(
            """SELECT review_date, total_score, score_execution, score_focus, score_net_gain,
                      score_habits, score_reflection, mood, blocker_text, next_day_fix
               FROM daily_reviews WHERE user_id=? ORDER BY review_date DESC LIMIT 5""",
            (user_id,),
        ).fetchall()
        due_vocab = con.execute(
            "SELECT COUNT(*) AS n FROM user_vocab_progress WHERE user_id=? AND (due_at IS NULL OR due_at <= date('now','localtime'))",
            (user_id,),
        ).fetchone()
    finally:
        con.close()

    def parse_json(text, default):
        try:
            return json.loads(text or "null") if text else default
        except ValueError:
            return default

    personal_db = _facade(user_id).personal_db
    gaps = [g for g in G.list_gaps(personal_db) if g["status"] in ("open", "partial")]
    return {
        "ok": True, "user_id": user_id,
        "profile": dict(profile) if profile else None,
        "target_schools": [dict(t) for t in targets],
        "active_stage": (
            {"stage_name": stage["stage_name"],
             "subject_weights": parse_json(stage["subject_weights_json"], {}),
             "pass_gate_score_hint": stage["pass_gate_score_hint"],
             "status": stage["status"]}
            if stage else None
        ),
        "weak_nodes": [dict(m) for m in mastery],
        "active_errors": [
            {**dict(e), "error_causes": parse_json(e["error_causes_json"], [])}
            for e in errors
        ],
        "open_gaps": gaps,
        "recent_reviews": [dict(r) for r in reviews],
        "due_vocab_count": int(due_vocab["n"]) if due_vocab else 0,
    }


def _tool_stage_evolution(args: dict) -> dict:
    user_id = str(args.get("user_id") or _now_user())
    payload = args.get("payload")
    if not isinstance(payload, dict):
        payload = {k: v for k, v in args.items() if k != "user_id"}
    if not payload:
        return {"ok": False, "error": "FIELD_MISSING", "message": "payload is required"}
    # 硬约束：入口先校验状态，禁止直写 active
    if isinstance(payload.get("entry_payload"), dict):
        status = payload.get("status") or payload["entry_payload"].get("status") or "trial"
    else:
        status = payload.get("status") or "trial"
    status = str(status).strip()
    if status not in WRITABLE_STATUSES:
        return {"ok": False, "error": "INVALID_STATUS",
                "message": f"自动写入仅允许 {WRITABLE_STATUSES}，已拒绝 {status!r}"}
    payload = dict(payload)
    payload["status"] = status
    facade = _facade(user_id)
    try:
        result = facade.stage_personal_evolution(payload, submitter="mcp:agent", channel="mcp")
        result.setdefault("ok", True)
        return result
    except UKBWriteError as exc:
        return {"ok": False, "error": exc.code, "detail": exc.detail}
    except Exception as exc:  # pragma: no cover
        return {"ok": False, "error": "EVOLUTION_FAILED", "detail": str(exc)}


_DISPATCH = {
    "kaoyan_consult_kb": _tool_consult_kb,
    "kaoyan_read_kb": _tool_read_kb,
    "kaoyan_get_student_twin": _tool_student_twin,
    "kaoyan_stage_evolution": _tool_stage_evolution,
}


def handle_request(msg: dict) -> dict | None:
    """处理单条 JSON-RPC 消息；通知无 id 时返回 None。"""
    if not isinstance(msg, dict):
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}}
    method = msg.get("method")
    req_id = msg.get("id")
    params = msg.get("params") or {}
    if "id" not in msg:
        # notification (e.g. notifications/initialized) — no response
        return None
    if method == "initialize":
        proto = params.get("protocolVersion") or DEFAULT_PROTOCOL_VERSION
        return {
            "jsonrpc": "2.0", "id": req_id,
            "result": {
                "protocolVersion": proto,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                "instructions": INSTRUCTIONS,
            },
        }
    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}
    if method == "tools/call":
        name = params.get("name")
        arguments = params.get("arguments") or {}
        if name not in _DISPATCH:
            return {"jsonrpc": "2.0", "id": req_id,
                    "error": {"code": -32602, "message": f"Unknown tool: {name}"}}
        try:
            result = _DISPATCH[name](arguments if isinstance(arguments, dict) else {})
            text = json.dumps(result, ensure_ascii=False)
            return {
                "jsonrpc": "2.0", "id": req_id,
                "result": {"content": [{"type": "text", "text": text}], "isError": False},
            }
        except Exception as exc:
            err = {"ok": False, "error": "TOOL_EXECUTION_ERROR", "detail": str(exc)}
            return {
                "jsonrpc": "2.0", "id": req_id,
                "result": {"content": [{"type": "text", "text": json.dumps(err, ensure_ascii=False)}],
                           "isError": True},
            }
    return {"jsonrpc": "2.0", "id": req_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"}}


def _read_frame(stream) -> bytes | None:
    """读取下一帧：支持 LSP 风格 Content-Length 与换行分隔 JSON。"""
    while True:
        line = stream.readline()
        if not line:
            return None
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.lower().startswith(b"content-length:"):
            try:
                length = int(stripped.split(b":", 1)[1].strip())
            except ValueError:
                continue
            while True:
                hdr = stream.readline()
                if not hdr or hdr.strip() == b"":
                    break
            body = stream.read(length)
            if body:
                return body
            return None
        return stripped


def _write_frame(stream, msg: dict) -> None:
    data = (json.dumps(msg, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
    stream.write(data)
    stream.flush()


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    in_stream = sys.stdin.buffer
    out_stream = sys.stdout.buffer
    while True:
        frame = _read_frame(in_stream)
        if frame is None:
            break
        try:
            msg = json.loads(frame.decode("utf-8", errors="replace"))
        except ValueError:
            _write_frame(out_stream, {"jsonrpc": "2.0", "id": None,
                                      "error": {"code": -32700, "message": "Parse error"}})
            continue
        try:
            resp = handle_request(msg)
        except Exception as exc:  # pragma: no cover - 防御性
            print(f"[kaoyan_mcp] internal error: {exc}", file=sys.stderr)
            if isinstance(msg, dict) and "id" in msg:
                resp = {"jsonrpc": "2.0", "id": msg.get("id"),
                        "error": {"code": -32603, "message": "Internal error"}}
            else:
                resp = None
        if resp is not None:
            _write_frame(out_stream, resp)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
