"""业务状态库（app_state.sqlite）连接与初始化。"""
from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA_PATH = Path(__file__).resolve().parent / "app_schema.sql"

APP_TABLES = (
    "users", "user_profiles", "user_target_schools",
    "schools_catalog", "school_major_offerings", "admission_yearly_facts", "exam_affair_milestones",
    "study_stage_plans", "daily_tasks", "habit_definitions", "habit_checkins",
    "pomodoro_sessions", "daily_reviews", "growth_curve_snapshots",
    "syllabus_nodes_index", "user_node_mastery", "vocab_words", "user_vocab_progress",
    "error_questions", "variant_drills", "feynman_sessions", "english_reading_items",
    "subjective_submissions", "major_doc_imports",
    "exam_sessions", "agent_runs_and_staging",
)


def connect(db_path: Path | str) -> sqlite3.Connection:
    """建立业务库连接，强制外键开启与 WAL 日志模式。"""
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(path), timeout=30.0)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA journal_mode = WAL")
    con.execute("PRAGMA busy_timeout = 5000")
    return con


def _migrate_agent_runs_check(con: sqlite3.Connection) -> None:
    """幂等升级既有库 agent_runs_and_staging 的 adapter_backend CHECK 约束以支持 llm。"""
    row = con.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='agent_runs_and_staging'"
    ).fetchone()
    if not row or not row[0]:
        return
    ddl = row[0]
    if "'llm'" in ddl:
        return
    con.execute("PRAGMA foreign_keys = OFF")
    try:
        con.execute("ALTER TABLE agent_runs_and_staging RENAME TO _agent_runs_old")
        con.execute(
            """CREATE TABLE agent_runs_and_staging (
                run_id                    TEXT PRIMARY KEY,
                user_id                   TEXT NOT NULL DEFAULT '',
                agent_role                TEXT NOT NULL DEFAULT '',
                adapter_backend           TEXT NOT NULL DEFAULT 'demo' CHECK (adapter_backend IN ('demo', 'zcode', 'llm')),
                zcode_session_id          TEXT NOT NULL DEFAULT '',
                zcode_trace_id            TEXT NOT NULL DEFAULT '',
                compiled_context_hash     TEXT NOT NULL DEFAULT '',
                blind_preset              TEXT NOT NULL DEFAULT 'normal_study',
                evolution_candidates_json TEXT NOT NULL DEFAULT '[]',
                status                    TEXT NOT NULL DEFAULT 'ok',
                created_at                TEXT NOT NULL DEFAULT ''
            )"""
        )
        con.execute(
            """INSERT INTO agent_runs_and_staging(
                   run_id, user_id, agent_role, adapter_backend, zcode_session_id,
                   zcode_trace_id, compiled_context_hash, blind_preset,
                   evolution_candidates_json, status, created_at
               )
               SELECT run_id, user_id, agent_role, adapter_backend, zcode_session_id,
                      zcode_trace_id, compiled_context_hash, blind_preset,
                      evolution_candidates_json, status, created_at
               FROM _agent_runs_old"""
        )
        con.execute("DROP TABLE _agent_runs_old")
    finally:
        con.execute("PRAGMA foreign_keys = ON")


def _migrate_error_questions_count(con: sqlite3.Connection) -> None:
    """幂等为既有库 error_questions 补 error_count 列。"""
    cols = {row[1] for row in con.execute("PRAGMA table_info(error_questions)").fetchall()}
    if not cols or "error_count" in cols:
        return
    con.execute("ALTER TABLE error_questions ADD COLUMN error_count INTEGER NOT NULL DEFAULT 1")


def init_app_db(db_path: Path | str) -> Path:
    """幂等创建 26 张业务表并执行平滑约束升级。"""
    path = Path(db_path)
    con = connect(path)
    try:
        con.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        _migrate_agent_runs_check(con)
        _migrate_error_questions_count(con)
        con.commit()
    finally:
        con.close()
    return path


def list_tables(con: sqlite3.Connection) -> list[str]:
    rows = con.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    ).fetchall()
    return [r[0] for r in rows]
