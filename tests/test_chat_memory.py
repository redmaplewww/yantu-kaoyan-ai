"""多轮会话记忆 MVP：独立 chat_memory.sqlite 存储、滑动窗口、双盲隔离与 API 闭环。"""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.agent_bridge.memory_store import (  # noqa: E402
    append_message,
    delete_session,
    ensure_session,
    get_session_messages,
    list_sessions,
    load_history_window,
)
from backend.db.seed_demo import ensure_data_initialized  # noqa: E402


def _stream_events(client, payload: dict, headers: dict | None = None) -> list[dict]:
    events: list[dict] = []
    with client.stream("POST", "/api/agent/stream", json=payload, headers=headers or {}) as resp:
        assert resp.status_code == 200
        for line in resp.iter_lines():
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))
    return events


def test_memory_store_sessions_window_and_deletion(tmp_path):
    session = ensure_session(
        tmp_path, "u_demo", role="math_tutor", subject_domain="math2",
        title="二重积分极坐标怎么定限",
    )
    sid = session["session_id"]
    assert sid.startswith("sess_") and len(sid) == len("sess_") + 10
    assert session["user_id"] == "u_demo"
    assert session["title"] == "二重积分极坐标怎么定限"
    assert session["created_at"] and session["updated_at"]

    # 复用本人会话并刷新 updated_at；空标题可补写
    blank = ensure_session(tmp_path, "u_demo", title="")
    blank_filled = ensure_session(
        tmp_path, "u_demo", session_id=blank["session_id"], title="后来补上的标题",
    )
    assert blank_filled["session_id"] == blank["session_id"]
    assert blank_filled["title"] == "后来补上的标题"
    reused = ensure_session(tmp_path, "u_demo", session_id=sid, title="不应覆盖已有标题")
    assert reused["session_id"] == sid and reused["title"] == "二重积分极坐标怎么定限"

    # 标题截断至前 28 字符
    long_session = ensure_session(tmp_path, "u_demo", title="题" * 40)
    assert len(long_session["title"]) == 28

    # 追加 10 条消息，默认滑动窗口只取最近 8 条且正序返回
    for i in range(10):
        sender = "user" if i % 2 == 0 else "assistant"
        append_message(tmp_path, sid, "u_demo", sender, f"消息{i}", blind_preset="normal_study")
    window = load_history_window(tmp_path, sid, "u_demo")
    assert len(window) == 8
    assert [m["content"] for m in window] == [f"消息{i}" for i in range(2, 10)]
    assert [m["role"] for m in window] == [
        "user" if i % 2 == 0 else "assistant" for i in range(2, 10)
    ]

    # max_chars 预算：由新到旧累加，超预算立即停止，最后保持正序
    char_session = ensure_session(tmp_path, "u_demo", title="字符预算")
    csid = char_session["session_id"]
    for idx in range(4):
        append_message(
            tmp_path, csid, "u_demo", "user" if idx % 2 == 0 else "assistant",
            chr(ord("a") + idx) * 4,
        )
    char_window = load_history_window(tmp_path, csid, "u_demo", max_chars=10)
    assert [m["content"] for m in char_window] == ["cccc", "dddd"]
    assert [m["role"] for m in char_window] == ["user", "assistant"]

    # 单条超过 max_chars 时截断到上限
    big_session = ensure_session(tmp_path, "u_demo", title="单条超长")
    append_message(tmp_path, big_session["session_id"], "u_demo", "user", "x" * 50)
    big_window = load_history_window(tmp_path, big_session["session_id"], "u_demo", max_chars=12)
    assert big_window == [{"role": "user", "content": "x" * 12}]

    # 会话列表含 message_count 且按 updated_at 倒序
    sessions = list_sessions(tmp_path, "u_demo")
    by_id = {s["session_id"]: s for s in sessions}
    assert by_id[sid]["message_count"] == 10
    assert by_id[csid]["message_count"] == 4
    assert sessions[0]["session_id"] == big_session["session_id"]

    # 详情校验归属并返回全部消息
    detail = get_session_messages(tmp_path, sid, "u_demo")
    assert detail is not None
    assert detail["session"]["session_id"] == sid
    assert len(detail["messages"]) == 10
    assert [m["content"] for m in detail["messages"]] == [f"消息{i}" for i in range(10)]

    # 删除会话并级联清理消息
    assert delete_session(tmp_path, sid, "u_demo") is True
    assert get_session_messages(tmp_path, sid, "u_demo") is None
    assert delete_session(tmp_path, sid, "u_demo") is False
    assert all(s["session_id"] != sid for s in list_sessions(tmp_path, "u_demo"))


def test_memory_store_blind_isolation_and_ownership(tmp_path):
    session = ensure_session(tmp_path, "u_demo", title="双盲测试")
    sid = session["session_id"]
    append_message(tmp_path, sid, "u_demo", "user", "普通答疑秘密", blind_preset="normal_study")
    append_message(tmp_path, sid, "u_demo", "assistant", "普通回复", blind_preset="normal_study")

    # 严格模考绝不读取普通答疑历史
    assert load_history_window(tmp_path, sid, "u_demo", blind_preset="mock_exam_strict") == []

    # 严格模考可读取同属 mock_exam_strict 的历史
    append_message(tmp_path, sid, "u_demo", "user", "模考题目一", blind_preset="mock_exam_strict")
    append_message(tmp_path, sid, "u_demo", "assistant", "模考讲评一", blind_preset="mock_exam_strict")
    strict_window = load_history_window(
        tmp_path, sid, "u_demo", blind_preset="mock_exam_strict",
    )
    assert [m["content"] for m in strict_window] == ["模考题目一", "模考讲评一"]
    assert [m["role"] for m in strict_window] == ["user", "assistant"]

    # 跨用户隔离：会话归属、写入、读取、列表、详情、删除全部拒绝
    with pytest.raises(PermissionError, match="SESSION_OWNERSHIP_MISMATCH"):
        ensure_session(tmp_path, "u_other", session_id=sid)
    with pytest.raises(PermissionError, match="SESSION_OWNERSHIP_MISMATCH"):
        append_message(tmp_path, sid, "u_other", "user", "越权写入")
    assert load_history_window(tmp_path, sid, "u_other") == []
    assert get_session_messages(tmp_path, sid, "u_other") is None
    assert delete_session(tmp_path, sid, "u_other") is False
    assert list_sessions(tmp_path, "u_other") == []


def test_agent_stream_memory_api_flow(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOYAN_DATA_ROOT", str(tmp_path))
    monkeypatch.setenv("KAOYAN_AGENT_BACKEND", "demo")
    monkeypatch.delenv("ZCODE_CLI_CMD", raising=False)
    monkeypatch.delenv("ZCODE_CJS_PATH", raising=False)
    ensure_data_initialized(tmp_path)

    from fastapi.testclient import TestClient
    from backend.main import app

    demo_headers = {"X-Kaoyan-User": "u_demo"}
    other_headers = {"X-Kaoyan-User": "u_other"}

    with TestClient(app) as client:
        # 第一轮：服务端自动创建会话
        round1 = _stream_events(client, {
            "user_id": "u_demo", "role": "math_tutor", "subject_domain": "math2",
            "query": "二重积分极坐标怎么定限", "blind_preset": "normal_study",
        }, headers=demo_headers)
        meta1 = next(e for e in round1 if e["type"] == "meta")["data"]
        sid = meta1["session_id"]
        assert sid.startswith("sess_")
        assert meta1["history_turns"] == 0
        assert "slots_summary" in meta1  # 原有字段未被覆盖

        # 第二轮：复用同一 session_id，历史窗口应带上首轮 2 条消息
        round2 = _stream_events(client, {
            "user_id": "u_demo", "role": "math_tutor", "subject_domain": "math2",
            "query": "那三重积分怎么定限", "blind_preset": "normal_study",
            "session_id": sid,
        }, headers=demo_headers)
        meta2 = next(e for e in round2 if e["type"] == "meta")["data"]
        assert meta2["session_id"] == sid
        assert meta2["history_turns"] == 2

        # 会话列表可查到该会话
        r = client.get("/api/agent/sessions", headers=demo_headers)
        assert r.status_code == 200
        sessions_payload = r.json()
        assert sessions_payload["ok"] is True
        session_item = next(s for s in sessions_payload["sessions"] if s["session_id"] == sid)
        assert session_item["message_count"] == 4
        assert session_item["title"] == "二重积分极坐标怎么定限"

        # 详情返回 2 问 2 答共 4 条消息
        r = client.get(f"/api/agent/sessions/{sid}/messages", headers=demo_headers)
        assert r.status_code == 200
        detail = r.json()
        assert detail["ok"] is True
        assert detail["session"]["session_id"] == sid
        msgs = detail["messages"]
        assert len(msgs) == 4
        assert [m["sender"] for m in msgs] == ["user", "assistant", "user", "assistant"]
        assert msgs[0]["content"] == "二重积分极坐标怎么定限"
        assert msgs[2]["content"] == "那三重积分怎么定限"
        assert all(m["content"].strip() for m in msgs)
        assert all(m["blind_preset"] == "normal_study" for m in msgs)

        # 同一 session_id 切到严格模考：绝不读取普通答疑历史
        round3 = _stream_events(client, {
            "user_id": "u_demo", "role": "math_tutor", "subject_domain": "math2",
            "query": "限时模考第一题", "blind_preset": "mock_exam_strict",
            "session_id": sid,
        }, headers=demo_headers)
        meta3 = next(e for e in round3 if e["type"] == "meta")["data"]
        assert meta3["session_id"] == sid
        assert meta3["history_turns"] == 0

        # 主库 agent_runs_and_staging 记入 session_id
        run_id = meta1["run_id"]
        con = sqlite3.connect(str(tmp_path / "app_state.sqlite"))
        try:
            row = con.execute(
                "SELECT zcode_session_id FROM agent_runs_and_staging WHERE run_id=?", (run_id,)
            ).fetchone()
            assert row is not None and row[0] == sid
        finally:
            con.close()

        # 跨用户读/删返回 404；复用他人 session_id 发流返回 403
        assert client.get(f"/api/agent/sessions/{sid}/messages", headers=other_headers).status_code == 404
        assert client.delete(f"/api/agent/sessions/{sid}", headers=other_headers).status_code == 404
        r = client.post("/api/agent/stream", headers=other_headers, json={
            "role": "math_tutor", "subject_domain": "math2",
            "query": "越权复用会话", "blind_preset": "normal_study",
            "session_id": sid,
        })
        assert r.status_code == 403

        # 本人删除成功，再次读取 404
        r = client.delete(f"/api/agent/sessions/{sid}", headers=demo_headers)
        assert r.status_code == 200
        assert r.json() == {"ok": True, "deleted_session_id": sid}
        assert client.get(f"/api/agent/sessions/{sid}/messages", headers=demo_headers).status_code == 404

        # 主库契约仍严格为 26 张表
        con = sqlite3.connect(str(tmp_path / "app_state.sqlite"))
        try:
            tables = [
                row[0] for row in con.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                ).fetchall()
            ]
        finally:
            con.close()
        assert len(tables) == 26
        assert (tmp_path / "chat_memory.sqlite").is_file()


def test_agent_stream_memory_preserves_latex_skips_errors_and_isolates_zcode_resume(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOYAN_DATA_ROOT", str(tmp_path))
    monkeypatch.setenv("KAOYAN_AGENT_BACKEND", "demo")
    monkeypatch.delenv("ZCODE_CLI_CMD", raising=False)
    monkeypatch.delenv("ZCODE_CJS_PATH", raising=False)
    ensure_data_initialized(tmp_path)

    from fastapi.testclient import TestClient
    from backend.main import app
    from backend.agent_bridge.gateway import set_backend_override
    from backend.agent_bridge.zcode_adapter import ZCodeOpenSourceAdapter

    headers = {"X-Kaoyan-User": "u_demo"}
    with TestClient(app) as client:
        # 1. demo 回合包含 latex_block，持久化回复中必须保留公式块
        round1 = _stream_events(client, {
            "role": "math_tutor", "subject_domain": "math2",
            "query": "洛必达法则怎么用", "blind_preset": "normal_study",
        }, headers=headers)
        sid = next(e for e in round1 if e["type"] == "meta")["data"]["session_id"]
        msgs = client.get(f"/api/agent/sessions/{sid}/messages", headers=headers).json()["messages"]
        assert len(msgs) == 2
        assert "$$" in msgs[1]["content"] and "\\lim" in msgs[1]["content"]

        # 2. 切换至未配置的 zcode 后端：本地 sess_ 不应传入 --resume，且失败回合不污染记忆
        seen_resume_ids: list[str | None] = []
        orig_build = ZCodeOpenSourceAdapter.build_launch_spec

        def spy_build(self, req, packet):
            seen_resume_ids.append(req.session_id)
            return orig_build(self, req, packet)

        monkeypatch.setattr(ZCodeOpenSourceAdapter, "build_launch_spec", spy_build)
        set_backend_override("zcode")
        try:
            err_events = _stream_events(client, {
                "role": "math_tutor", "subject_domain": "math2",
                "query": "测试 zcode 错误不落盘", "blind_preset": "normal_study",
                "session_id": sid,
            }, headers=headers)
        finally:
            set_backend_override(None)

        assert seen_resume_ids == [None], f"本地 sess_ ID 不应作为 zcode --resume 传入: {seen_resume_ids}"
        assert any(e["type"] == "error" for e in err_events)
        msgs_after = client.get(f"/api/agent/sessions/{sid}/messages", headers=headers).json()["messages"]
        assert len(msgs_after) == 2, "失败回合不应写入聊天历史"
