-- 研途业务状态库 Schema（精确 26 张表）
-- 连接建立后统一执行 PRAGMA foreign_keys = ON; PRAGMA journal_mode = WAL;

-- ============ 组 1：用户与画像（3） ============
CREATE TABLE IF NOT EXISTS users (
    user_id      TEXT PRIMARY KEY,
    username     TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL DEFAULT '',
    role         TEXT NOT NULL DEFAULT 'student' CHECK (role IN ('student', 'admin')),
    created_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS user_profiles (
    user_id        TEXT PRIMARY KEY REFERENCES users(user_id) ON DELETE CASCADE,
    identity_type  TEXT NOT NULL DEFAULT 'fresh' CHECK (identity_type IN ('fresh', 'second_war', 'working')),
    math_type      TEXT NOT NULL DEFAULT 'math2' CHECK (math_type IN ('math1', 'math2', 'math3', 'math396', 'math199', 'none')),
    eng_type       TEXT NOT NULL DEFAULT 'eng2' CHECK (eng_type IN ('eng1', 'eng2')),
    major_code     TEXT NOT NULL DEFAULT '',
    is_cross_exam  INTEGER NOT NULL DEFAULT 0 CHECK (is_cross_exam IN (0, 1)),
    target_date    TEXT NOT NULL,
    daily_minutes  INTEGER NOT NULL DEFAULT 480 CHECK (daily_minutes > 0),
    exam_cycle     INTEGER NOT NULL,
    nickname       TEXT NOT NULL DEFAULT '',
    anxiety_level  INTEGER NOT NULL DEFAULT 2 CHECK (anxiety_level BETWEEN 1 AND 5)
);

CREATE TABLE IF NOT EXISTS user_target_schools (
    id               TEXT PRIMARY KEY,
    user_id          TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    school_code      TEXT NOT NULL REFERENCES schools_catalog(school_code),
    major_code       TEXT NOT NULL DEFAULT '',
    tier             TEXT NOT NULL CHECK (tier IN ('reach', 'match', 'safe')),
    target_score     INTEGER NOT NULL DEFAULT 0,
    calibration_note TEXT NOT NULL DEFAULT '',
    created_at       TEXT NOT NULL
);

-- ============ 组 2：考情与考务（4） ============
CREATE TABLE IF NOT EXISTS schools_catalog (
    school_code    TEXT PRIMARY KEY,
    school_name    TEXT NOT NULL,
    province       TEXT NOT NULL DEFAULT '',
    zone           TEXT NOT NULL CHECK (zone IN ('A', 'B')),
    tier_tags_json TEXT NOT NULL DEFAULT '[]',
    heat_level     INTEGER NOT NULL DEFAULT 3 CHECK (heat_level BETWEEN 1 AND 5)
);

CREATE TABLE IF NOT EXISTS school_major_offerings (
    id                 TEXT PRIMARY KEY,
    school_code        TEXT NOT NULL REFERENCES schools_catalog(school_code),
    major_code         TEXT NOT NULL,
    major_name         TEXT NOT NULL DEFAULT '',
    degree_type        TEXT NOT NULL CHECK (degree_type IN ('academic', 'professional')),
    exam_subjects_json TEXT NOT NULL DEFAULT '[]',
    has_reexam_warning INTEGER NOT NULL DEFAULT 0 CHECK (has_reexam_warning IN (0, 1))
);

CREATE TABLE IF NOT EXISTS admission_yearly_facts (
    id                    TEXT PRIMARY KEY,
    offering_id           TEXT NOT NULL REFERENCES school_major_offerings(id) ON DELETE CASCADE,
    exam_cycle            INTEGER NOT NULL,
    enroll_quota_excl_tui INTEGER,
    score_line_total      INTEGER,
    score_line_single_min INTEGER,
    reexam_ratio          REAL,
    source_tier           TEXT NOT NULL CHECK (source_tier IN ('L1_official', 'L2_public_stats', 'L3_candidate_exp')),
    source_ref            TEXT NOT NULL CHECK (length(trim(source_ref)) > 0),
    public_ukb_entry_id   TEXT,
    UNIQUE (offering_id, exam_cycle)
);

CREATE TABLE IF NOT EXISTS exam_affair_milestones (
    id             TEXT PRIMARY KEY,
    exam_cycle     INTEGER NOT NULL,
    phase_name     TEXT NOT NULL,
    event_date     TEXT NOT NULL,
    checklist_json TEXT NOT NULL DEFAULT '[]',
    source_ref     TEXT NOT NULL DEFAULT ''
);

-- ============ 组 3：规划与成长（7） ============
CREATE TABLE IF NOT EXISTS study_stage_plans (
    id                   TEXT PRIMARY KEY,
    user_id              TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    stage_name           TEXT NOT NULL CHECK (stage_name IN ('choose', 'foundation', 'intensive', 'real_exam', 'sprint', 'reexam', 'adjust')),
    subject_weights_json TEXT NOT NULL DEFAULT '{}',
    pass_gate_score_hint INTEGER NOT NULL DEFAULT 65,
    status               TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'active', 'completed')),
    is_active            INTEGER NOT NULL DEFAULT 0 CHECK (is_active IN (0, 1)),
    start_date           TEXT NOT NULL DEFAULT '',
    end_date             TEXT NOT NULL DEFAULT '',
    note                 TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS daily_tasks (
    id            TEXT PRIMARY KEY,
    user_id       TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    task_date     TEXT NOT NULL,
    slot_type     TEXT NOT NULL CHECK (slot_type IN ('deep', 'fragment')),
    period_label  TEXT NOT NULL DEFAULT '',
    subject       TEXT NOT NULL DEFAULT '',
    title         TEXT NOT NULL,
    node_id       TEXT,
    est_minutes   INTEGER NOT NULL DEFAULT 30,
    status        TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'done', 'skipped')),
    priority_tier TEXT NOT NULL DEFAULT 'common' CHECK (priority_tier IN ('core', 'common', 'minor'))
);

CREATE TABLE IF NOT EXISTS habit_definitions (
    id             TEXT PRIMARY KEY,
    user_id        TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    subject        TEXT NOT NULL DEFAULT '',
    title          TEXT NOT NULL,
    target_per_day INTEGER NOT NULL DEFAULT 1,
    is_enabled     INTEGER NOT NULL DEFAULT 1 CHECK (is_enabled IN (0, 1))
);

CREATE TABLE IF NOT EXISTS habit_checkins (
    id                 TEXT PRIMARY KEY,
    habit_id           TEXT NOT NULL REFERENCES habit_definitions(id) ON DELETE CASCADE,
    checkin_date       TEXT NOT NULL,
    completed          INTEGER NOT NULL DEFAULT 0 CHECK (completed IN (0, 1)),
    rest_voucher_used  INTEGER NOT NULL DEFAULT 0 CHECK (rest_voucher_used IN (0, 1)),
    UNIQUE (habit_id, checkin_date)
);

CREATE TABLE IF NOT EXISTS pomodoro_sessions (
    id                TEXT PRIMARY KEY,
    user_id           TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    task_id           TEXT,
    subject           TEXT NOT NULL DEFAULT '',
    planned_minutes   INTEGER NOT NULL DEFAULT 25,
    actual_minutes    INTEGER NOT NULL DEFAULT 0,
    interrupted_count INTEGER NOT NULL DEFAULT 0,
    started_at        TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS daily_reviews (
    id                    TEXT PRIMARY KEY,
    user_id               TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    review_date           TEXT NOT NULL,
    score_execution       INTEGER NOT NULL DEFAULT 0 CHECK (score_execution BETWEEN 0 AND 100),
    score_focus           INTEGER NOT NULL DEFAULT 0 CHECK (score_focus BETWEEN 0 AND 100),
    score_net_gain        INTEGER NOT NULL DEFAULT 0 CHECK (score_net_gain BETWEEN 0 AND 100),
    score_habits          INTEGER NOT NULL DEFAULT 0 CHECK (score_habits BETWEEN 0 AND 100),
    score_reflection      INTEGER NOT NULL DEFAULT 0 CHECK (score_reflection BETWEEN 0 AND 100),
    total_score           REAL NOT NULL DEFAULT 0,
    mood                  TEXT NOT NULL DEFAULT '',
    blocker_text          TEXT NOT NULL DEFAULT '',
    next_day_fix          TEXT NOT NULL DEFAULT '',
    fake_effort_flags_json TEXT NOT NULL DEFAULT '[]',
    UNIQUE (user_id, review_date)
);

CREATE TABLE IF NOT EXISTS growth_curve_snapshots (
    id                TEXT PRIMARY KEY,
    user_id           TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    snapshot_date     TEXT NOT NULL,
    total_pred_score  REAL NOT NULL DEFAULT 0,
    math_score        REAL NOT NULL DEFAULT 0,
    eng_score         REAL NOT NULL DEFAULT 0,
    pol_score         REAL NOT NULL DEFAULT 0,
    major_score       REAL NOT NULL DEFAULT 0,
    mastery_ratio     REAL NOT NULL DEFAULT 0,
    open_error_count  INTEGER NOT NULL DEFAULT 0,
    cleared_error_count INTEGER NOT NULL DEFAULT 0
);

-- ============ 组 4：考纲与词库（4） ============
CREATE TABLE IF NOT EXISTS syllabus_nodes_index (
    node_id             TEXT PRIMARY KEY,
    domain              TEXT NOT NULL,
    chapter_title       TEXT NOT NULL,
    node_title          TEXT NOT NULL,
    weight_stars        INTEGER NOT NULL DEFAULT 3 CHECK (weight_stars BETWEEN 1 AND 5),
    public_ukb_entry_id TEXT,
    exam_cycle          INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS user_node_mastery (
    user_id             TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    node_id             TEXT NOT NULL REFERENCES syllabus_nodes_index(node_id) ON DELETE CASCADE,
    state               TEXT NOT NULL DEFAULT 'unseen' CHECK (state IN ('unseen', 'learning', 'mastered', 'degraded')),
    fsrs_stability      REAL NOT NULL DEFAULT 0,
    fsrs_difficulty     REAL NOT NULL DEFAULT 0,
    due_at              TEXT,
    accuracy_rate       REAL NOT NULL DEFAULT 0,
    feynman_best_score  REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, node_id)
);

CREATE TABLE IF NOT EXISTS vocab_words (
    word_id              TEXT PRIMARY KEY,
    lemma                TEXT NOT NULL,
    phonetic             TEXT NOT NULL DEFAULT '',
    exam_freq_eng1       INTEGER NOT NULL DEFAULT 0,
    exam_freq_eng2       INTEGER NOT NULL DEFAULT 0,
    base_meaning         TEXT NOT NULL DEFAULT '',
    polysemy_senses_json TEXT NOT NULL DEFAULT '[]',
    collocations_json    TEXT NOT NULL DEFAULT '[]',
    exam_sentence        TEXT NOT NULL DEFAULT '',
    exam_source          TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS user_vocab_progress (
    user_id         TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    word_id         TEXT NOT NULL REFERENCES vocab_words(word_id) ON DELETE CASCADE,
    in_notebook     INTEGER NOT NULL DEFAULT 0 CHECK (in_notebook IN (0, 1)),
    reps            INTEGER NOT NULL DEFAULT 0,
    lapses          INTEGER NOT NULL DEFAULT 0,
    fsrs_stability  REAL NOT NULL DEFAULT 0,
    fsrs_difficulty REAL NOT NULL DEFAULT 0,
    due_at          TEXT,
    PRIMARY KEY (user_id, word_id)
);

-- ============ 组 5：四科闭环（6） ============
CREATE TABLE IF NOT EXISTS error_questions (
    error_id               TEXT PRIMARY KEY,
    user_id                TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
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
    error_count            INTEGER NOT NULL DEFAULT 1,
    status                 TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'graduated')),
    personal_ukb_gap_id    TEXT,
    created_at             TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS variant_drills (
    drill_id        TEXT PRIMARY KEY,
    source_error_id TEXT NOT NULL REFERENCES error_questions(error_id) ON DELETE CASCADE,
    tier            TEXT NOT NULL CHECK (tier IN ('L1_isomorphic', 'L2_trap_tweak', 'L3_transfer')),
    question_md     TEXT NOT NULL,
    answer_md       TEXT NOT NULL DEFAULT '',
    analysis_md     TEXT NOT NULL DEFAULT '',
    user_result     TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS feynman_sessions (
    id                   TEXT PRIMARY KEY,
    user_id              TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    node_id              TEXT,
    mode                 TEXT NOT NULL DEFAULT 'concept' CHECK (mode IN ('concept', 'problem')),
    transcript           TEXT NOT NULL DEFAULT '',
    challenger_question  TEXT NOT NULL DEFAULT '',
    score_correctness    REAL NOT NULL DEFAULT 0,
    score_clarity        REAL NOT NULL DEFAULT 0,
    score_authenticity   REAL NOT NULL DEFAULT 0,
    feedback_md          TEXT NOT NULL DEFAULT '',
    created_at           TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS english_reading_items (
    id                     TEXT PRIMARY KEY,
    user_id                TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    title                  TEXT NOT NULL,
    source_label           TEXT NOT NULL DEFAULT '',
    eng_type               TEXT NOT NULL DEFAULT 'eng2' CHECK (eng_type IN ('eng1', 'eng2')),
    difficulty_stars       INTEGER NOT NULL DEFAULT 3 CHECK (difficulty_stars BETWEEN 1 AND 5),
    est_minutes            INTEGER NOT NULL DEFAULT 20,
    status                 TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'reading', 'done')),
    content_en             TEXT NOT NULL DEFAULT '',
    sentence_analysis_json TEXT NOT NULL DEFAULT '[]',
    logic_map_json         TEXT NOT NULL DEFAULT '[]',
    distractor_notes_json  TEXT NOT NULL DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS subjective_submissions (
    id                     TEXT PRIMARY KEY,
    user_id                TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    subject                TEXT NOT NULL CHECK (subject IN ('eng_trans', 'eng_essay', 'pol_essay', 'major_essay', 'major_code')),
    prompt_title           TEXT NOT NULL DEFAULT '',
    user_input             TEXT NOT NULL DEFAULT '',
    media_refs_json        TEXT NOT NULL DEFAULT '[]',
    estimated_score        REAL NOT NULL DEFAULT 0,
    rubric_breakdown_json  TEXT NOT NULL DEFAULT '[]',
    annotated_feedback_md  TEXT NOT NULL DEFAULT '',
    created_at             TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS major_doc_imports (
    id                     TEXT PRIMARY KEY,
    user_id                TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    filename               TEXT NOT NULL,
    extract_mode           TEXT NOT NULL DEFAULT 'text',
    status                 TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'compiling', 'ready', 'failed')),
    compiled_nodes_count   INTEGER NOT NULL DEFAULT 0,
    personal_ukb_entry_id  TEXT,
    created_at             TEXT NOT NULL DEFAULT ''
);

-- ============ 组 6：模考复试与 Agent（2） ============
CREATE TABLE IF NOT EXISTS exam_sessions (
    id                    TEXT PRIMARY KEY,
    user_id               TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    exam_kind             TEXT NOT NULL CHECK (exam_kind IN ('stage_gate', 'mock_single', 'mock_full', 'reexam_sim')),
    subject               TEXT NOT NULL DEFAULT '',
    blind_preset          TEXT NOT NULL DEFAULT 'normal_study',
    total_score           REAL NOT NULL DEFAULT 0,
    duration_minutes      INTEGER NOT NULL DEFAULT 0,
    pacing_heatmap_json   TEXT NOT NULL DEFAULT '[]',
    stoploss_alerts_count INTEGER NOT NULL DEFAULT 0,
    summary_json          TEXT NOT NULL DEFAULT '{}',
    created_at            TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS agent_runs_and_staging (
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
);

-- 常用查询索引
CREATE INDEX IF NOT EXISTS ix_daily_tasks_user_date ON daily_tasks(user_id, task_date);
CREATE INDEX IF NOT EXISTS ix_reviews_user_date ON daily_reviews(user_id, review_date);
CREATE INDEX IF NOT EXISTS ix_snapshots_user_date ON growth_curve_snapshots(user_id, snapshot_date);
CREATE INDEX IF NOT EXISTS ix_errors_user_status ON error_questions(user_id, status);
CREATE INDEX IF NOT EXISTS ix_milestones_cycle_date ON exam_affair_milestones(exam_cycle, event_date);
CREATE INDEX IF NOT EXISTS ix_facts_offering_cycle ON admission_yearly_facts(offering_id, exam_cycle);
