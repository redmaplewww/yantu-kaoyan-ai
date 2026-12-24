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


def init_app_db(db_path: Path | str) -> Path:
    """幂等创建 26 张业务表。"""
    path = Path(db_path)
    con = connect(path)
    try:
        con.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        con.commit()
    finally:
        con.close()
    return path


def list_tables(con: sqlite3.Connection) -> list[str]:
    rows = con.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    ).fetchall()
    return [r[0] for r in rows]
