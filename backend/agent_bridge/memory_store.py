"""多轮会话记忆轻量存储：独立 chat_memory.sqlite（不污染 app_state.sqlite 26 表契约）。"""
from __future__ import annotations

import secrets
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

MEMORY_DB_NAME = "chat_memory.sqlite"
MOCK_EXAM_STRICT = "mock_exam_strict"
DEFAULT_BLIND_PRESET = "normal_study"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS chat_sessions (
    session_id     TEXT PRIMARY KEY,
    user_id        TEXT NOT NULL,
    role           TEXT NOT NULL,
    subject_domain TEXT NOT NULL,
    title          TEXT NOT NULL,
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chat_messages (
    msg_id       TEXT PRIMARY KEY,
    session_id   TEXT NOT NULL REFERENCES chat_sessions(session_id) ON DELETE CASCADE,
    user_id      TEXT NOT NULL,
    sender       TEXT NOT NULL CHECK (sender IN ('user', 'assistant')),
    content      TEXT NOT NULL,
    blind_preset TEXT NOT NULL DEFAULT 'normal_study',
    created_at   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_chat_sessions_user_updated
    ON chat_sessions(user_id, updated_at);
CREATE INDEX IF NOT EXISTS ix_chat_messages_session_created
    ON chat_messages(session_id, created_at);
"""


_INITIALIZED_DBS: set[str] = set()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _conn(data_root) -> sqlite3.Connection:
    path = (Path(data_root) / MEMORY_DB_NAME).resolve()
    key = str(path)
    need_init = key not in _INITIALIZED_DBS or not path.is_file()
    if need_init:
        path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(key, timeout=30.0)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA busy_timeout = 5000")
    if need_init:
        con.execute("PRAGMA journal_mode = WAL")
        con.executescript(_SCHEMA)
        _INITIALIZED_DBS.add(key)
    return con


def _new_session_id() -> str:
    return "sess_" + secrets.token_hex(5)


def _clean_title(title: str | None) -> str:
    return str(title or "").strip()[:28]


def ensure_session(
    data_root,
    user_id: str,
    session_id: str | None = None,
    role: str = "math_tutor",
    subject_domain: str = "math2",
    title: str = "",
) -> dict:
    """返回有效会话：复用本人既有会话并刷新 updated_at，否则新建 sess_ 会话。"""
    uid = str(user_id)
    con = _conn(data_root)
    try:
        now = _now_iso()
        clean_title = _clean_title(title)
        if session_id:
            sid = str(session_id)
            row = con.execute(
                "SELECT * FROM chat_sessions WHERE session_id=?", (sid,)
            ).fetchone()
            if row is not None:
                if row["user_id"] != uid:
                    raise PermissionError("SESSION_OWNERSHIP_MISMATCH")
                updates = ["updated_at=?"]
                params: list = [now]
                if not str(row["title"] or "").strip() and clean_title:
                    updates.append("title=?")
                    params.append(clean_title)
                params.append(sid)
                con.execute(
                    f"UPDATE chat_sessions SET {', '.join(updates)} WHERE session_id=?",
                    params,
                )
                con.commit()
                return dict(con.execute(
                    "SELECT * FROM chat_sessions WHERE session_id=?", (sid,)
                ).fetchone())

        new_sid = _new_session_id()
        con.execute(
            """INSERT INTO chat_sessions(session_id, user_id, role, subject_domain,
                   title, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (new_sid, uid, str(role), str(subject_domain), clean_title, now, now),
        )
        con.commit()
        return dict(con.execute(
            "SELECT * FROM chat_sessions WHERE session_id=?", (new_sid,)
        ).fetchone())
    finally:
        con.close()


def append_message(
    data_root,
    session_id: str,
    user_id: str,
    sender: str,
    content: str,
    blind_preset: str = DEFAULT_BLIND_PRESET,
) -> dict:
    """追加一条消息并刷新所属会话 updated_at。"""
    if sender not in ("user", "assistant"):
        raise ValueError("INVALID_SENDER")
    sid = str(session_id)
    uid = str(user_id)
    con = _conn(data_root)
    try:
        row = con.execute(
            "SELECT user_id FROM chat_sessions WHERE session_id=?", (sid,)
        ).fetchone()
        if row is None:
            raise ValueError("SESSION_NOT_FOUND")
        if row["user_id"] != uid:
            raise PermissionError("SESSION_OWNERSHIP_MISMATCH")
        now = _now_iso()
        msg_id = "msg_" + secrets.token_hex(6)
        con.execute(
            """INSERT INTO chat_messages(msg_id, session_id, user_id, sender,
                   content, blind_preset, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (msg_id, sid, uid, sender, str(content),
             str(blind_preset or DEFAULT_BLIND_PRESET), now),
        )
        con.execute(
            "UPDATE chat_sessions SET updated_at=? WHERE session_id=?",
            (now, sid),
        )
        con.commit()
        return dict(con.execute(
            "SELECT * FROM chat_messages WHERE msg_id=?", (msg_id,)
        ).fetchone())
    finally:
        con.close()


def load_history_window(
    data_root,
    session_id: str,
    user_id: str,
    *,
    blind_preset: str = DEFAULT_BLIND_PRESET,
    max_messages: int = 8,
    max_chars: int = 4000,
) -> list[dict[str, str]]:
    """读取最近历史：严格按用户隔离，严格模考仅读模考历史，按字符预算由新到旧裁剪后正序返回。"""
    if not session_id:
        return []
    limit = max(0, int(max_messages))
    budget = max(0, int(max_chars))
    if limit == 0 or budget == 0:
        return []
    con = _conn(data_root)
    try:
        sql = (
            "SELECT sender, content FROM chat_messages "
            "WHERE session_id=? AND user_id=?"
        )
        params: list = [str(session_id), str(user_id)]
        if str(blind_preset or DEFAULT_BLIND_PRESET) == MOCK_EXAM_STRICT:
            sql += " AND blind_preset=?"
            params.append(MOCK_EXAM_STRICT)
        sql += " ORDER BY created_at DESC, rowid DESC LIMIT ?"
        params.append(limit)
        rows = con.execute(sql, params).fetchall()

        picked: list[dict[str, str]] = []
        total_chars = 0
        for row in rows:
            content = str(row["content"] or "")
            if not content:
                continue
            if len(content) > budget:
                content = content[:budget]
            if total_chars + len(content) > budget:
                break
            picked.append({"role": str(row["sender"]), "content": content})
            total_chars += len(content)
        picked.reverse()
        return picked
    finally:
        con.close()


def list_sessions(data_root, user_id: str, limit: int = 30) -> list[dict]:
    """返回该用户历史会话（含 message_count），按 updated_at 倒序。"""
    con = _conn(data_root)
    try:
        rows = con.execute(
            """SELECT s.session_id, s.user_id, s.role, s.subject_domain, s.title,
                      s.created_at, s.updated_at,
                      (SELECT COUNT(*) FROM chat_messages m
                       WHERE m.session_id=s.session_id) AS message_count
               FROM chat_sessions s
               WHERE s.user_id=?
               ORDER BY s.updated_at DESC, s.rowid DESC
               LIMIT ?""",
            (str(user_id), int(limit)),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        con.close()


def get_session_messages(data_root, session_id: str, user_id: str) -> dict | None:
    """校验归属后返回会话与全部消息；不存在或非本人返回 None。"""
    sid = str(session_id)
    uid = str(user_id)
    con = _conn(data_root)
    try:
        session = con.execute(
            "SELECT * FROM chat_sessions WHERE session_id=? AND user_id=?",
            (sid, uid),
        ).fetchone()
        if session is None:
            return None
        messages = con.execute(
            """SELECT * FROM chat_messages
               WHERE session_id=? AND user_id=?
               ORDER BY created_at ASC, rowid ASC""",
            (sid, uid),
        ).fetchall()
        return {"session": dict(session), "messages": [dict(m) for m in messages]}
    finally:
        con.close()


def delete_session(data_root, session_id: str, user_id: str) -> bool:
    """按本人归属删除会话（消息级联删除），返回是否删到记录。"""
    con = _conn(data_root)
    try:
        cur = con.execute(
            "DELETE FROM chat_sessions WHERE session_id=? AND user_id=?",
            (str(session_id), str(user_id)),
        )
        con.commit()
        return cur.rowcount > 0
    finally:
        con.close()
