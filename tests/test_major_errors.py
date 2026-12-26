"""专业课错题本闭环与 error_count 幂等迁移测试。"""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.db.connection import init_app_db  # noqa: E402
from backend.db.seed_demo import ensure_data_initialized  # noqa: E402
from backend.settings import app_db_path, personal_ukb_db  # noqa: E402
from backend.ukb_core import growth as G  # noqa: E402


def test_error_count_migration_idempotent(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOYAN_DATA_ROOT", str(tmp_path))
    app_db = app_db_path(tmp_path)

    con = sqlite3.connect(str(app_db))
    con.execute(
        """CREATE TABLE error_questions (
            error_id               TEXT PRIMARY KEY,
            user_id                TEXT NOT NULL,
            subject                TEXT NOT NULL DEFAULT 'math',
            node_id                TEXT,
            stem_md                TEXT NOT NULL,
            user_wrong_process     TEXT NOT NULL DEFAULT '',
            breakpoint_diagnosis   TEXT NOT NULL DEFAULT '',
            error_causes_json      TEXT NOT NULL DEFAULT '[]',
            correct_solution_md    TEXT NOT NULL DEFAULT '',
            socratic_hints_json    TEXT NOT NULL DEFAULT '[]',
            media_refs_json        TEXT NOT NULL DEFAULT '[]',
            strike_pass_count      INTEGER NOT NULL DEFAULT 0,
            status                 TEXT NOT NULL DEFAULT 'active',
            personal_ukb_gap_id    TEXT,
            created_at             TEXT NOT NULL DEFAULT ''
        )"""
    )
    con.execute(
        "INSERT INTO error_questions(error_id,user_id,stem_md) VALUES ('err_old','u_demo','旧版错题')"
    )
    con.commit()
    con.close()

    init_app_db(app_db)
    init_app_db(app_db)

    con = sqlite3.connect(str(app_db))
    try:
        cols = [row[1] for row in con.execute("PRAGMA table_info(error_questions)").fetchall()]
        assert "error_count" in cols
        row = con.execute(
            "SELECT error_count FROM error_questions WHERE error_id='err_old'"
        ).fetchone()
        assert row is not None and row[0] == 1
    finally:
        con.close()


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("KAOYAN_DATA_ROOT", str(tmp_path))
    ensure_data_initialized(tmp_path)
    from fastapi.testclient import TestClient
    from backend.main import app

    with TestClient(app) as c:
        yield c, tmp_path


def test_major_errors_crud_closed_loop(client):
    c, data_root = client

    # 空题干与非法 error_count / 不存在用户拒绝
    bad = c.post("/api/major/errors", json={"stem_md": "   "})
    assert bad.status_code == 400
    assert c.post("/api/major/errors", json={"stem_md": "合法题干", "error_count": 0}).status_code == 400
    assert c.post("/api/major/errors", json={"stem_md": "合法题干", "error_count": True}).status_code == 400
    assert c.post(
        "/api/major/errors",
        headers={"X-Kaoyan-User": "u_nonexistent_999"},
        json={"stem_md": "不存在用户题干"},
    ).status_code == 404

    # 正常创建并同步个人 UKB 盲区
    created = c.post(
        "/api/major/errors",
        json={
            "stem_md": "TCP 三次握手为什么需要第三次？",
            "user_wrong_process": "只答了两次就能确认双方收发能力",
            "correct_solution_md": "第三次握手让客户端确认服务端的初始序号并防止历史连接请求",
            "breakpoint_diagnosis": "混淆确认号与序号的作用",
            "error_count": 1,
        },
    )
    assert created.status_code == 200
    created_body = created.json()
    error = created_body["error"]
    error_id = error["error_id"]
    gap_id = created_body["gap_id"]
    assert error_id.startswith("err_")
    assert error["subject"] == "major"
    assert error["status"] == "active"
    assert error["error_count"] == 1
    assert error["personal_ukb_gap_id"]
    assert gap_id and error["personal_ukb_gap_id"] == gap_id
    assert error["error_causes_json"] == []
    assert error["socratic_hints_json"] == []
    assert error["media_refs_json"] == []

    gaps = G.list_gaps(personal_ukb_db("u_demo", data_root))
    gap_ids = {g["gap_id"] for g in gaps}
    assert gap_id in gap_ids
    gap = next(g for g in gaps if g["gap_id"] == gap_id)
    assert gap["gap_kind"] == "blocker"
    assert "混淆确认号与序号的作用" in gap["title"]

    # 状态筛选与关键词筛选
    active = c.get("/api/major/errors", params={"status": "active"})
    assert active.status_code == 200
    assert active.json()["ok"] is True
    assert error_id in {it["error_id"] for it in active.json()["items"]}

    hit_kw = c.get("/api/major/errors", params={"q": "三次握手"})
    assert hit_kw.status_code == 200
    assert error_id in {it["error_id"] for it in hit_kw.json()["items"]}

    miss_kw = c.get("/api/major/errors", params={"q": "绝对搜不到的关键词"})
    assert miss_kw.status_code == 200
    assert miss_kw.json()["total"] == 0

    assert c.get("/api/major/errors", params={"status": "bogus"}).status_code == 400

    # 部分更新与状态流转
    patched = c.patch(
        f"/api/major/errors/{error_id}",
        json={
            "user_wrong_process": "补充为只记得两次握手",
            "correct_solution_md": "第三次确认客户端接收能力并完成序号同步",
            "status": "graduated",
        },
    )
    assert patched.status_code == 200
    patched_error = patched.json()["error"]
    assert patched_error["user_wrong_process"] == "补充为只记得两次握手"
    assert patched_error["correct_solution_md"] == "第三次确认客户端接收能力并完成序号同步"
    assert patched_error["status"] == "graduated"

    assert c.patch(f"/api/major/errors/{error_id}", json={"status": "bad"}).status_code == 400
    assert c.patch(f"/api/major/errors/{error_id}", json={"stem_md": "  "}).status_code == 400
    assert c.patch(f"/api/major/errors/{error_id}", json={"error_count": 0}).status_code == 400

    # 又错一次：次数 +1 且已掌握自动打回待攻克
    hit = c.post(f"/api/major/errors/{error_id}/hit", json={})
    assert hit.status_code == 200
    hit_body = hit.json()
    assert hit_body["reopened"] is True
    assert hit_body["error"]["error_count"] == 2
    assert hit_body["error"]["status"] == "active"

    graduated = c.get("/api/major/errors", params={"status": "graduated"})
    assert graduated.status_code == 200
    assert error_id not in {it["error_id"] for it in graduated.json()["items"]}

    # 跨用户越权访问全部 404 / 不可见
    other = {"X-Kaoyan-User": "u_other"}
    other_list = c.get("/api/major/errors", headers=other)
    assert other_list.status_code == 200
    assert error_id not in {it["error_id"] for it in other_list.json()["items"]}
    assert c.patch(f"/api/major/errors/{error_id}", headers=other, json={"stem_md": "越权改"}).status_code == 404
    assert c.post(f"/api/major/errors/{error_id}/hit", headers=other, json={}).status_code == 404
    assert c.delete(f"/api/major/errors/{error_id}", headers=other).status_code == 404

    # 归属用户删除成功，重复删除 404
    deleted = c.delete(f"/api/major/errors/{error_id}")
    assert deleted.status_code == 200
    assert deleted.json() == {"ok": True, "deleted_error_id": error_id}
    assert c.delete(f"/api/major/errors/{error_id}").status_code == 404
