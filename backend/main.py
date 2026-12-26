"""研途 FastAPI 服务端：REST + SSE 流式 + 静态前端托管。"""
from __future__ import annotations

import asyncio
import copy
import json
import os
import re
import uuid
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from backend.agent_bridge.contracts import ROLE_LABELS, AgentTurnRequest
from backend.agent_bridge.gateway import create_gateway, normalize_backend_name
from backend.agent_bridge.llm_adapter import is_llm_configured, resolve_llm_config
from backend.agent_bridge.memory_store import (
    append_message,
    delete_session,
    ensure_session,
    get_session_messages,
    list_sessions,
    load_history_window,
)
from backend.agent_bridge.roles import list_role_specs_payload
from backend.agent_bridge.zcode_adapter import _resolve_cli
from backend.db.connection import connect
from backend.db.seed_demo import DEMO_USER_ID, ensure_data_initialized
from backend.kb.context_compiler import compile_context
from backend.kb.domain_engines import detect_fake_effort_and_score, grade_subjective_text
from backend.kb.v2_routes import router as v2_router
from backend.settings import (
    FRONTEND_DIST,
    PLUGIN_DIR,
    app_db_path,
    get_data_root,
    personal_ukb_db,
    public_ukb_db,
)
from backend.ukb_core import growth as G
from backend.ukb_core.domain_pack import (
    load_advisory_thresholds,
    load_domain_pack,
    now_iso,
    open_ukb,
)
from backend.ukb_core.facade import KaoyanUkbFacade
from backend.ukb_core.writer import UKBWriteError, WRITABLE_STATUSES

MATH_TYPE_CODES = {"math1": "301", "math2": "302", "math3": "303", "math396": "396", "math199": "199"}
MATH_CODES = set(MATH_TYPE_CODES.values())


# --------------------------------------------------------------------- 启动
@asynccontextmanager
async def lifespan(_app: FastAPI):
    ensure_data_initialized()
    yield


app = FastAPI(title="研途", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware, allow_origins=["*"], allow_credentials=True,
    allow_methods=["*"], allow_headers=["*"],
)


def _ensure_ready() -> Path:
    root = get_data_root()
    if not app_db_path(root).is_file():
        ensure_data_initialized(root)
    return root


def _conn():
    root = _ensure_ready()
    return connect(app_db_path(root))


def _row_to_dict(row) -> dict | None:
    return dict(row) if row is not None else None


def _parse_json(text, default):
    if text is None:
        return default
    if isinstance(text, (dict, list)):
        return text
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return default


def _today() -> str:
    return date.today().isoformat()


def _days_left(target: str | None) -> int | None:
    if not target:
        return None
    try:
        return (date.fromisoformat(target[:10]) - date.today()).days
    except ValueError:
        return None


def _facade(user_id: str | None = None) -> KaoyanUkbFacade:
    root = _ensure_ready()
    uid = user_id or DEMO_USER_ID
    con = _conn()
    try:
        row = con.execute("SELECT exam_cycle FROM user_profiles WHERE user_id=?", (uid,)).fetchone()
        cycle = int(row["exam_cycle"]) if row else 2027
    finally:
        con.close()
    return KaoyanUkbFacade(root, uid, current_exam_cycle=cycle)


def _weights(user_id: str = DEMO_USER_ID) -> dict:
    return _effective_thresholds(user_id).get("daily_score_weights", {})


def _compute_total(scores: dict, weights: dict) -> float:
    return round(
        scores["score_execution"] * weights.get("execution", 25) / 100
        + scores["score_focus"] * weights.get("focus", 20) / 100
        + scores["score_net_gain"] * weights.get("net_gain", 25) / 100
        + scores["score_habits"] * weights.get("habits", 15) / 100
        + scores["score_reflection"] * weights.get("reflection", 15) / 100,
        1,
    )


# --------------------------------------------------------------------- 个人资料与扩展配置
THRESHOLD_KEYS = (
    "daily_score_weights",
    "stage_gate_hint_score",
    "math_stoploss_minutes",
    "english_reading_pace_minutes",
    "ukb_evolution",
    "fake_effort_hints",
)

PROFILE_IDENTITY_TYPES = ("fresh", "second_war", "working")
PROFILE_MATH_TYPES = ("math1", "math2", "math3", "math396", "math199", "none")
PROFILE_ENG_TYPES = ("eng1", "eng2")
PROFILE_EXPLANATION_LEVELS = ("intuitive", "standard", "advanced")
PROFILE_SCENARIO_MODES = ("fresh_conflict", "second_war_blind", "working_fragment")
BOOKLIST_SUBJECTS = ("math", "english", "politics", "major")

PROFILE_EXT_DEFAULTS = {
    "undergrad_school": "",
    "undergrad_major": "",
    "cet4_score": None,
    "cet6_score": None,
    "golden_hours": "上午 08:30-11:30",
    "explanation_level": "standard",
    "scenario_mode": "fresh_conflict",
    "major_mode": "",
    "booklist": {
        "math": {"textbook": "", "workbook": ""},
        "english": {"textbook": "", "workbook": ""},
        "politics": {"textbook": "", "workbook": ""},
        "major": {"textbook": "", "workbook": ""},
    },
    "account_mode": "local_user",
}


def _api_error(status_code: int, code: str, message: str = "", **extra) -> JSONResponse:
    body = {
        "ok": False,
        "error": code,
        "message": message,
        "detail": {"error": code, "message": message},
    }
    body.update(extra)
    return JSONResponse(status_code=status_code, content=body)


def _user_dir(user_id: str = DEMO_USER_ID) -> Path:
    return _ensure_ready() / "users" / user_id


def _read_json_file(path: Path, default):
    try:
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    return copy.deepcopy(default)


def _write_json_atomic(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp-{uuid.uuid4().hex[:8]}")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _deep_merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def _effective_thresholds(user_id: str = DEMO_USER_ID) -> dict:
    base = load_advisory_thresholds()
    override = _read_json_file(_user_dir(user_id) / "thresholds_override.json", {})
    if not isinstance(override, dict):
        override = {}
    merged = copy.deepcopy(base)
    for key in THRESHOLD_KEYS:
        if key in override:
            if isinstance(merged.get(key), dict) and isinstance(override[key], dict):
                merged[key] = _deep_merge(merged[key], override[key])
            else:
                merged[key] = copy.deepcopy(override[key])
    return merged


def _booklist_merged(raw, existing: dict | None = None) -> dict:
    base = copy.deepcopy(PROFILE_EXT_DEFAULTS["booklist"])
    if isinstance(existing, dict):
        for subj in BOOKLIST_SUBJECTS:
            val = existing.get(subj)
            if isinstance(val, dict):
                base[subj] = {
                    "textbook": str(val.get("textbook") or val.get("main_textbook") or ""),
                    "workbook": str(val.get("workbook") or val.get("main_workbook") or ""),
                }
    if not isinstance(raw, dict):
        return base
    aliases = {
        "math": "math", "数学": "math",
        "english": "english", "eng": "english", "英语": "english",
        "politics": "politics", "pol": "politics", "政治": "politics",
        "major": "major", "major_course": "major", "专业课": "major",
    }
    for key, value in raw.items():
        canon = aliases.get(str(key))
        if not canon:
            continue
        if isinstance(value, dict):
            base[canon] = {
                "textbook": str(value.get("textbook") or value.get("main_textbook") or ""),
                "workbook": str(value.get("workbook") or value.get("main_workbook") or ""),
            }
        elif isinstance(value, str):
            base[canon] = {"textbook": value, "workbook": base[canon].get("workbook", "")}
    return base


def _profile_ext_path(user_id: str = DEMO_USER_ID) -> Path:
    return _user_dir(user_id) / "profile_ext.json"


def _read_profile_ext(user_id: str = DEMO_USER_ID) -> dict:
    stored = _read_json_file(_profile_ext_path(user_id), {})
    if not isinstance(stored, dict):
        stored = {}
    ext = copy.deepcopy(PROFILE_EXT_DEFAULTS)
    for key, value in stored.items():
        if key == "booklist":
            continue
        ext[key] = value
    ext["booklist"] = _booklist_merged(stored.get("booklist"), PROFILE_EXT_DEFAULTS["booklist"])
    ext["account_mode"] = str(ext.get("account_mode") or "local_user")
    return ext


def _build_full_profile(user_id: str = DEMO_USER_ID) -> dict | None:
    con = _conn()
    try:
        row = con.execute(
            """SELECT p.*, u.username, u.display_name, u.role
               FROM user_profiles p JOIN users u ON u.user_id=p.user_id
               WHERE p.user_id=?""",
            (user_id,),
        ).fetchone()
        if row is None:
            return None
        targets = []
        for r in con.execute(
            """SELECT uts.id, uts.school_code, sc.school_name, uts.major_code, uts.tier,
                      uts.target_score, uts.calibration_note, uts.created_at
               FROM user_target_schools uts
               LEFT JOIN schools_catalog sc ON sc.school_code=uts.school_code
               WHERE uts.user_id=?
               ORDER BY CASE uts.tier WHEN 'reach' THEN 0 WHEN 'match' THEN 1 ELSE 2 END, uts.id""",
            (user_id,),
        ).fetchall():
            targets.append(dict(r))
    finally:
        con.close()
    prof = dict(row)
    ext = _read_profile_ext(user_id)
    merged = {
        **prof,
        "undergrad_school": ext.get("undergrad_school", ""),
        "undergrad_major": ext.get("undergrad_major", ""),
        "cet4_score": ext.get("cet4_score"),
        "cet6_score": ext.get("cet6_score"),
        "golden_hours": ext.get("golden_hours", ""),
        "explanation_level": ext.get("explanation_level", "standard"),
        "scenario_mode": ext.get("scenario_mode", "fresh_conflict"),
        "major_mode": ext.get("major_mode", ""),
        "booklist": ext.get("booklist", PROFILE_EXT_DEFAULTS["booklist"]),
        "account_mode": ext.get("account_mode", "local_user"),
        "target_schools": targets,
        "thresholds": _effective_thresholds(user_id),
        "profile_ext": ext,
    }
    return merged


def _header_uid(request: Request | None, explicit: str | None = None) -> str:
    if explicit and str(explicit).strip():
        return str(explicit).strip()
    if request is not None:
        hdr = request.headers.get("X-Kaoyan-User", "").strip()
        if hdr:
            return hdr
    return DEMO_USER_ID


@app.get("/api/profile")
def get_profile(request: Request, user_id: str | None = Query(default=None)):
    uid = _header_uid(request, user_id)
    prof = _build_full_profile(uid)
    if prof is None:
        return _api_error(404, "USER_NOT_FOUND", f"user {uid!r} not found")
    return prof


@app.put("/api/profile")
def update_profile(request: Request, payload: dict = Body(default={}),
                   user_id: str | None = Query(default=None)):
    if not isinstance(payload, dict):
        return _api_error(400, "PAYLOAD_INVALID", "payload must be an object")
    uid = _header_uid(request, payload.get("user_id") or user_id)
    con = _conn()
    try:
        if con.execute("SELECT 1 FROM user_profiles WHERE user_id=?", (uid,)).fetchone() is None:
            return _api_error(404, "USER_NOT_FOUND", f"user {uid!r} not found")
        updates: dict = {}
        if "identity_type" in payload:
            val = str(payload["identity_type"] or "")
            if val not in PROFILE_IDENTITY_TYPES:
                return _api_error(400, "FIELD_ENUM", f"identity_type must be one of {PROFILE_IDENTITY_TYPES}")
            updates["identity_type"] = val
        if "math_type" in payload:
            val = str(payload["math_type"] or "")
            if val not in PROFILE_MATH_TYPES:
                return _api_error(400, "FIELD_ENUM", f"math_type must be one of {PROFILE_MATH_TYPES}")
            updates["math_type"] = val
        if "eng_type" in payload:
            val = str(payload["eng_type"] or "")
            if val not in PROFILE_ENG_TYPES:
                return _api_error(400, "FIELD_ENUM", f"eng_type must be one of {PROFILE_ENG_TYPES}")
            updates["eng_type"] = val
        if "major_code" in payload:
            updates["major_code"] = str(payload.get("major_code") or "")
        if "is_cross_exam" in payload:
            val = payload.get("is_cross_exam")
            if isinstance(val, bool):
                updates["is_cross_exam"] = 1 if val else 0
            else:
                try:
                    iv = int(val)
                except (TypeError, ValueError):
                    return _api_error(400, "FIELD_INVALID", "is_cross_exam must be boolean or 0/1")
                if iv not in (0, 1):
                    return _api_error(400, "FIELD_INVALID", "is_cross_exam must be 0 or 1")
                updates["is_cross_exam"] = iv
        if "target_date" in payload:
            val = str(payload.get("target_date") or "").strip()
            try:
                date.fromisoformat(val[:10])
            except ValueError:
                return _api_error(400, "FIELD_INVALID", "target_date must be YYYY-MM-DD")
            updates["target_date"] = val[:10]
        if "daily_minutes" in payload:
            try:
                iv = int(payload["daily_minutes"])
            except (TypeError, ValueError):
                return _api_error(400, "FIELD_INVALID", "daily_minutes must be an integer")
            if iv <= 0:
                return _api_error(400, "FIELD_INVALID", "daily_minutes must be > 0")
            updates["daily_minutes"] = iv
        if "exam_cycle" in payload:
            try:
                iv = int(payload["exam_cycle"])
            except (TypeError, ValueError):
                return _api_error(400, "FIELD_INVALID", "exam_cycle must be an integer")
            updates["exam_cycle"] = iv
        if "nickname" in payload:
            updates["nickname"] = str(payload.get("nickname") or "")
        if "anxiety_level" in payload:
            try:
                iv = int(payload["anxiety_level"])
            except (TypeError, ValueError):
                return _api_error(400, "FIELD_INVALID", "anxiety_level must be an integer")
            if not 1 <= iv <= 5:
                return _api_error(400, "FIELD_RANGE", "anxiety_level must be between 1 and 5")
            updates["anxiety_level"] = iv
        if updates:
            cols = ", ".join(f"{k}=?" for k in updates)
            con.execute(f"UPDATE user_profiles SET {cols} WHERE user_id=?",
                        (*updates.values(), uid))
            con.commit()
    finally:
        con.close()

    # 扩展配置原子写入 profile_ext.json（保留未提交字段）
    ext = _read_profile_ext(uid)
    ext_input = payload.get("profile_ext") if isinstance(payload.get("profile_ext"), dict) else {}
    combined = {**ext_input}
    if "booklist" in payload:
        combined["booklist"] = payload["booklist"]
    for key in (
        "undergrad_school", "undergrad_major", "cet4_score", "cet6_score",
        "golden_hours", "golden_time", "explanation_level", "scenario_mode",
        "major_mode", "account_mode",
    ):
        if key in payload:
            combined[key] = payload[key]
    aliases = {
        "undergraduate_school": "undergrad_school",
        "undergraduate_major": "undergrad_major",
        "golden_time": "golden_hours",
        "golden_energy_window": "golden_hours",
        "explanation_preference": "explanation_level",
        "scenario": "scenario_mode",
        "cet4": "cet4_score",
        "cet6": "cet6_score",
    }
    for src, dst in aliases.items():
        if src in combined and dst not in combined:
            combined[dst] = combined.pop(src)
    if "undergrad_school" in combined:
        ext["undergrad_school"] = str(combined["undergrad_school"] or "")
    if "undergrad_major" in combined:
        ext["undergrad_major"] = str(combined["undergrad_major"] or "")
    for key in ("cet4_score", "cet6_score"):
        if key in combined:
            val = combined[key]
            if val in (None, ""):
                ext[key] = None
            else:
                try:
                    ext[key] = int(val)
                except (TypeError, ValueError):
                    return _api_error(400, "FIELD_INVALID", f"{key} must be an integer")
    if "golden_hours" in combined:
        ext["golden_hours"] = str(combined["golden_hours"] or "")
    if "explanation_level" in combined:
        val = str(combined["explanation_level"] or "")
        if val not in PROFILE_EXPLANATION_LEVELS:
            return _api_error(400, "FIELD_ENUM",
                              f"explanation_level must be one of {PROFILE_EXPLANATION_LEVELS}")
        ext["explanation_level"] = val
    if "scenario_mode" in combined:
        val = str(combined["scenario_mode"] or "")
        if val not in PROFILE_SCENARIO_MODES:
            return _api_error(400, "FIELD_ENUM",
                              f"scenario_mode must be one of {PROFILE_SCENARIO_MODES}")
        ext["scenario_mode"] = val
    if "major_mode" in combined:
        ext["major_mode"] = str(combined["major_mode"] or "")
    if "account_mode" in combined:
        ext["account_mode"] = str(combined["account_mode"] or "local_user")
    if "booklist" in combined:
        ext["booklist"] = _booklist_merged(combined["booklist"], ext.get("booklist"))
    ext["updated_at"] = now_iso()
    _write_json_atomic(_profile_ext_path(uid), ext)
    return _build_full_profile(uid)


@app.put("/api/profile/thresholds")
def update_profile_thresholds(request: Request, payload: dict = Body(default={}),
                              user_id: str | None = Query(default=None)):
    if not isinstance(payload, dict):
        return _api_error(400, "PAYLOAD_INVALID", "payload must be an object")
    uid = _header_uid(request, payload.get("user_id") or user_id)
    raw = payload.get("thresholds") if isinstance(payload.get("thresholds"), dict) else payload
    changes: dict = {}
    for key in THRESHOLD_KEYS:
        if key not in raw:
            continue
        val = raw[key]
        if key in ("daily_score_weights", "math_stoploss_minutes", "ukb_evolution", "fake_effort_hints"):
            if not isinstance(val, dict):
                return _api_error(400, "FIELD_INVALID", f"{key} must be an object")
            changes[key] = copy.deepcopy(val)
        else:
            if isinstance(val, bool) or not isinstance(val, (int, float)):
                return _api_error(400, "FIELD_INVALID", f"{key} must be a number")
            if val < 0:
                return _api_error(400, "FIELD_RANGE", f"{key} must be >= 0")
            changes[key] = val
    if not changes:
        return _api_error(400, "FIELD_MISSING",
                          f"provide at least one of {list(THRESHOLD_KEYS)}")
    path = _user_dir(uid) / "thresholds_override.json"
    existing = _read_json_file(path, {})
    if not isinstance(existing, dict):
        existing = {}
    merged_override = copy.deepcopy(existing)
    for key, val in changes.items():
        if isinstance(val, dict) and isinstance(merged_override.get(key), dict):
            merged_override[key] = _deep_merge(merged_override[key], val)
        else:
            merged_override[key] = copy.deepcopy(val)
    merged_override["updated_at"] = now_iso()
    _write_json_atomic(path, merged_override)
    return {
        "ok": True,
        "user_id": uid,
        "thresholds": _effective_thresholds(uid),
        "override": merged_override,
        "override_path": str(path),
    }


@app.get("/api/profile/export")
def export_profile(request: Request, user_id: str | None = Query(default=None)):
    uid = _header_uid(request, user_id)
    full = _build_full_profile(uid)
    if full is None:
        return _api_error(404, "USER_NOT_FOUND", f"user {uid!r} not found")
    con = _conn()
    try:
        tasks = [dict(r) for r in con.execute(
            "SELECT * FROM daily_tasks WHERE user_id=? ORDER BY task_date DESC, id", (uid,)
        ).fetchall()]
        habit_defs = [dict(r) for r in con.execute(
            "SELECT * FROM habit_definitions WHERE user_id=? ORDER BY id", (uid,)
        ).fetchall()]
        habit_checkins = [dict(r) for r in con.execute(
            """SELECT hc.* FROM habit_checkins hc
               JOIN habit_definitions h ON h.id=hc.habit_id
               WHERE h.user_id=? ORDER BY hc.checkin_date DESC""", (uid,)
        ).fetchall()]
        reviews = []
        for r in con.execute(
            "SELECT * FROM daily_reviews WHERE user_id=? ORDER BY review_date DESC", (uid,)
        ).fetchall():
            d = dict(r)
            d["fake_effort_flags"] = _parse_json(d.pop("fake_effort_flags_json", "[]"), [])
            reviews.append(d)
        errors = []
        for r in con.execute(
            "SELECT * FROM error_questions WHERE user_id=? ORDER BY created_at DESC", (uid,)
        ).fetchall():
            e = dict(r)
            e["error_causes"] = _parse_json(e.pop("error_causes_json", "[]"), [])
            e["socratic_hints"] = _parse_json(e.pop("socratic_hints_json", "[]"), [])
            e["media_refs"] = _parse_json(e.pop("media_refs_json", "[]"), [])
            errors.append(e)
        vocab_progress = []
        for r in con.execute(
            """SELECT p.*, w.lemma, w.base_meaning, w.exam_sentence
               FROM user_vocab_progress p JOIN vocab_words w ON w.word_id=p.word_id
               WHERE p.user_id=? ORDER BY p.word_id""", (uid,)
        ).fetchall():
            vocab_progress.append(dict(r))
        snapshots = [dict(r) for r in con.execute(
            "SELECT * FROM growth_curve_snapshots WHERE user_id=? ORDER BY snapshot_date",
            (uid,),
        ).fetchall()]
        stages = []
        for r in con.execute(
            "SELECT * FROM study_stage_plans WHERE user_id=? ORDER BY start_date", (uid,)
        ).fetchall():
            st = dict(r)
            st["subject_weights"] = _parse_json(st.pop("subject_weights_json", "{}"), {})
            stages.append(st)
        sessions = []
        for r in con.execute(
            "SELECT * FROM exam_sessions WHERE user_id=? ORDER BY created_at DESC", (uid,)
        ).fetchall():
            s = dict(r)
            s["pacing_heatmap"] = _parse_json(s.pop("pacing_heatmap_json", "[]"), [])
            s["summary"] = _parse_json(s.pop("summary_json", "{}"), {})
            sessions.append(s)
    finally:
        con.close()
    facade = _facade(uid)
    personal_snapshot = facade.get_glassbox_snapshot()
    backup = {
        "format": "yantu_profile_backup",
        "exported_at": now_iso(),
        "user_id": uid,
        "profile": full,
        "target_schools": full.get("target_schools", []),
        "tasks": tasks,
        "habits": {"definitions": habit_defs, "checkins": habit_checkins},
        "reviews": reviews,
        "errors": errors,
        "vocab_progress": vocab_progress,
        "growth_curve": snapshots,
        "stage_plans": stages,
        "exam_sessions": sessions,
        "personal_ukb": personal_snapshot,
    }
    filename = f"yantu-backup-{uid}-{_today()}.json"
    return Response(
        content=json.dumps(backup, ensure_ascii=False, indent=2),
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.post("/api/feedback")
def submit_feedback(request: Request, payload: dict = Body(default={})):
    if not isinstance(payload, dict):
        return _api_error(400, "PAYLOAD_INVALID", "payload must be an object")
    content = str(payload.get("content") or "").strip()
    if not content:
        return _api_error(400, "FIELD_MISSING", "content is required")
    uid = _header_uid(request, payload.get("user_id"))
    category = str(payload.get("category") or "general").strip() or "general"
    contact = str(payload.get("contact") or "").strip()
    rid = "fb_" + uuid.uuid4().hex[:12]
    record = {
        "id": rid,
        "user_id": uid,
        "category": category,
        "content": content,
        "contact": contact,
        "created_at": now_iso(),
    }
    path = _user_dir(uid) / "feedback.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    return {
        "ok": True, "id": rid, "record_id": rid,
        "status": "received", "created_at": record["created_at"], "record": record,
    }


# --------------------------------------------------------------------- 健康与总览
@app.get("/api/health")
def health():
    root = _ensure_ready()
    return {
        "status": "ok", "service": "研途",
        "data_root": str(root),
        "app_db": app_db_path(root).is_file(),
        "public_ukb": public_ukb_db(root).is_file(),
        "personal_ukb": personal_ukb_db(DEMO_USER_ID, root).is_file(),
        "agent_backend": normalize_backend_name(),
        "frontend_built": (FRONTEND_DIST / "index.html").is_file(),
    }


@app.get("/api/dashboard")
def dashboard(request: Request, user_id: str | None = Query(default=None)):
    user_id = _header_uid(request, user_id)
    today = _today()
    con = _conn()
    try:
        profile = _row_to_dict(con.execute(
            """SELECT p.*, u.username, u.display_name FROM user_profiles p
               JOIN users u ON u.user_id=p.user_id WHERE p.user_id=?""", (user_id,)
        ).fetchone())
        if profile is None:
            raise HTTPException(status_code=404, detail="USER_NOT_FOUND")
        tasks = [dict(r) for r in con.execute(
            """SELECT * FROM daily_tasks WHERE user_id=? AND task_date=?
               ORDER BY CASE slot_type WHEN 'deep' THEN 0 ELSE 1 END, id""", (user_id, today)
        ).fetchall()]
        habits = [dict(r) for r in con.execute(
            """SELECT h.id, h.subject, h.title, h.target_per_day,
                      COALESCE(c.completed, 0) AS completed,
                      COALESCE(c.rest_voucher_used, 0) AS rest_voucher_used,
                      c.checkin_date
               FROM habit_definitions h
               LEFT JOIN habit_checkins c ON c.habit_id=h.id AND c.checkin_date=?
               WHERE h.user_id=? AND h.is_enabled=1 ORDER BY h.id""", (today, user_id)
        ).fetchall()]
        pom_today = dict(con.execute(
            """SELECT COUNT(*) AS count, COALESCE(SUM(actual_minutes),0) AS actual_minutes,
                      COALESCE(SUM(planned_minutes),0) AS planned_minutes
               FROM pomodoro_sessions WHERE user_id=? AND started_at LIKE ?""",
            (user_id, f"{today}%"),
        ).fetchone())
        today_review = _row_to_dict(con.execute(
            "SELECT * FROM daily_reviews WHERE user_id=? AND review_date=?", (user_id, today)
        ).fetchone())
        recent_reviews = [dict(r) for r in con.execute(
            "SELECT * FROM daily_reviews WHERE user_id=? ORDER BY review_date DESC LIMIT 7", (user_id,)
        ).fetchall()]
        growth = [dict(r) for r in con.execute(
            "SELECT * FROM growth_curve_snapshots WHERE user_id=? ORDER BY snapshot_date ASC LIMIT 14", (user_id,)
        ).fetchall()]
        targets = [dict(r) for r in con.execute(
            """SELECT uts.*, sc.school_name FROM user_target_schools uts
               LEFT JOIN schools_catalog sc ON sc.school_code=uts.school_code
               WHERE uts.user_id=? ORDER BY CASE uts.tier WHEN 'reach' THEN 0 WHEN 'match' THEN 1 ELSE 2 END""",
            (user_id,),
        ).fetchall()]
        active_stage = _row_to_dict(con.execute(
            "SELECT * FROM study_stage_plans WHERE user_id=? AND is_active=1 LIMIT 1", (user_id,)
        ).fetchone())
        if active_stage:
            active_stage["subject_weights"] = _parse_json(active_stage.pop("subject_weights_json", "{}"), {})
        open_errors = con.execute(
            "SELECT COUNT(*) AS n FROM error_questions WHERE user_id=? AND status='active'", (user_id,)
        ).fetchone()["n"]
        due_vocab = con.execute(
            "SELECT COUNT(*) AS n FROM user_vocab_progress WHERE user_id=? AND (due_at IS NULL OR due_at <= ?)",
            (user_id, today),
        ).fetchone()["n"]
        milestone = _row_to_dict(con.execute(
            """SELECT * FROM exam_affair_milestones WHERE exam_cycle=? AND event_date >= ?
               ORDER BY event_date ASC LIMIT 1""", (profile["exam_cycle"], today)
        ).fetchone())
        if milestone:
            milestone["checklist"] = _parse_json(milestone.pop("checklist_json", "[]"), [])
            milestone["days_left"] = _days_left(milestone["event_date"])
    finally:
        con.close()

    facade = _facade(user_id)
    gaps = [g for g in G.list_gaps(facade.personal_db) if g["status"] in ("open", "partial")]
    for t in tasks:
        t["done"] = t["status"] == "done"
    for h in habits:
        h["completed"] = bool(h["completed"])
    return {
        "user_id": user_id,
        "profile": profile,
        "today": today,
        "days_to_exam": _days_left(profile.get("target_date")),
        "metrics": {
            "days_to_exam": _days_left(profile.get("target_date")),
            "today_total_score": today_review["total_score"] if today_review else None,
            "open_errors": open_errors,
            "due_vocab": due_vocab,
            "open_gaps": len(gaps),
        },
        "tasks": tasks,
        "habits": habits,
        "pomodoro_today": pom_today,
        "today_review": today_review,
        "recent_reviews": recent_reviews,
        "growth_curve": growth,
        "target_schools": targets,
        "active_stage": active_stage,
        "next_milestone": milestone,
    }


# --------------------------------------------------------------------- 日常动作
@app.post("/api/habits/toggle")
def toggle_habit(payload: dict = Body(default={})):
    habit_id = str(payload.get("habit_id") or "").strip()
    if not habit_id:
        raise HTTPException(status_code=400, detail="habit_id required")
    d = str(payload.get("checkin_date") or _today())
    con = _conn()
    try:
        habit = con.execute("SELECT * FROM habit_definitions WHERE id=?", (habit_id,)).fetchone()
        if habit is None:
            raise HTTPException(status_code=404, detail="HABIT_NOT_FOUND")
        existing = con.execute(
            "SELECT * FROM habit_checkins WHERE habit_id=? AND checkin_date=?", (habit_id, d)
        ).fetchone()
        if existing is None:
            completed = 1
            con.execute(
                "INSERT INTO habit_checkins(id,habit_id,checkin_date,completed,rest_voucher_used) VALUES (?,?,?,?,0)",
                (f"hc_{habit_id}_{d}", habit_id, d, completed),
            )
        else:
            completed = 1 - int(existing["completed"])
            con.execute("UPDATE habit_checkins SET completed=? WHERE id=?", (completed, existing["id"]))
        con.commit()
        return {"ok": True, "habit_id": habit_id, "checkin_date": d, "completed": bool(completed)}
    finally:
        con.close()


@app.post("/api/tasks/toggle")
def toggle_task(payload: dict = Body(default={})):
    task_id = str(payload.get("task_id") or "").strip()
    if not task_id:
        raise HTTPException(status_code=400, detail="task_id required")
    con = _conn()
    try:
        task = con.execute("SELECT * FROM daily_tasks WHERE id=?", (task_id,)).fetchone()
        if task is None:
            raise HTTPException(status_code=404, detail="TASK_NOT_FOUND")
        new_status = payload.get("status")
        if new_status not in (None, "pending", "done", "skipped"):
            raise HTTPException(status_code=400, detail="invalid status")
        if new_status is None:
            new_status = "done" if task["status"] != "done" else "pending"
        con.execute("UPDATE daily_tasks SET status=? WHERE id=?", (new_status, task_id))
        con.commit()
        updated = dict(con.execute("SELECT * FROM daily_tasks WHERE id=?", (task_id,)).fetchone())
        updated["done"] = updated["status"] == "done"
        return {"ok": True, "task": updated}
    finally:
        con.close()


@app.post("/api/pomodoro/complete")
def complete_pomodoro(request: Request, payload: dict = Body(default={})):
    uid = _header_uid(request, payload.get("user_id"))
    subject = str(payload.get("subject") or "数学")
    planned = int(payload.get("planned_minutes") or 25)
    actual = int(payload.get("actual_minutes") if payload.get("actual_minutes") is not None else planned)
    interrupted = int(payload.get("interrupted_count") or 0)
    task_id = payload.get("task_id")
    today = _today()
    pid = "pom_" + uuid.uuid4().hex[:10]
    con = _conn()
    try:
        if task_id and con.execute("SELECT 1 FROM daily_tasks WHERE id=?", (task_id,)).fetchone() is None:
            task_id = None
        con.execute(
            """INSERT INTO pomodoro_sessions(id,user_id,task_id,subject,planned_minutes,actual_minutes,
                   interrupted_count,started_at) VALUES (?,?,?,?,?,?,?,?)""",
            (pid, uid, task_id, subject, planned, actual, interrupted,
             datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")),
        )
        con.commit()
        total = con.execute(
            "SELECT COALESCE(SUM(actual_minutes),0) AS n FROM pomodoro_sessions WHERE user_id=? AND started_at LIKE ?",
            (uid, f"{today}%"),
        ).fetchone()["n"]
        session = dict(con.execute("SELECT * FROM pomodoro_sessions WHERE id=?", (pid,)).fetchone())
        return {"ok": True, "session": session, "today_total_actual_minutes": total}
    finally:
        con.close()


@app.post("/api/reviews")
def submit_review(request: Request, payload: dict = Body(default={})):
    required = ["score_execution", "score_focus", "score_net_gain", "score_habits", "score_reflection"]
    uid = _header_uid(request, payload.get("user_id"))
    d = str(payload.get("review_date") or _today())
    flags = payload.get("fake_effort_flags") or []
    if isinstance(flags, str):
        flags = [flags]
    auto_compute = bool(payload.get("auto_compute"))
    scores = {}
    if auto_compute and any(payload.get(k) is None for k in required):
        con_tmp = _conn()
        try:
            tasks = [dict(r) for r in con_tmp.execute(
                "SELECT * FROM daily_tasks WHERE user_id=? AND task_date=?", (uid, d)
            ).fetchall()]
            pom = con_tmp.execute(
                "SELECT COUNT(*) AS cnt, COALESCE(SUM(actual_minutes),0) AS mins FROM pomodoro_sessions WHERE user_id=? AND started_at LIKE ?",
                (uid, f"{d}%"),
            ).fetchone()
            habits = [dict(r) for r in con_tmp.execute(
                """SELECT h.id, COALESCE(c.completed,0) AS completed, COALESCE(c.rest_voucher_used,0) AS rest_voucher_used
                   FROM habit_definitions h LEFT JOIN habit_checkins c ON c.habit_id=h.id AND c.checkin_date=?
                   WHERE h.user_id=? AND h.is_enabled=1""", (d, uid)
            ).fetchall()]
            err_cnt = con_tmp.execute(
                "SELECT COUNT(*) AS n FROM error_questions WHERE user_id=? AND created_at LIKE ?",
                (uid, f"{d}%"),
            ).fetchone()["n"]
        finally:
            con_tmp.close()
        auto_res = detect_fake_effort_and_score(
            tasks, int(pom["mins"]), int(pom["cnt"]), habits, int(err_cnt),
            reflection_text=str(payload.get("blocker_text") or "") + str(payload.get("next_day_fix") or ""),
            weights=_weights(uid),
        )
        for key in required:
            scores[key] = max(0, min(100, int(payload[key]) if payload.get(key) is not None else int(auto_res["scores"][key])))
        if not flags:
            flags = auto_res["fake_effort_flags"]
    else:
        for key in required:
            if payload.get(key) is None:
                raise HTTPException(status_code=400, detail=f"{key} required")
            try:
                scores[key] = max(0, min(100, int(payload[key])))
            except (TypeError, ValueError):
                raise HTTPException(status_code=400, detail=f"{key} must be integer")
    weights = _weights(uid)
    total = _compute_total(scores, weights)
    con = _conn()
    try:
        con.execute(
            """INSERT INTO daily_reviews(id,user_id,review_date,score_execution,score_focus,
                   score_net_gain,score_habits,score_reflection,total_score,mood,blocker_text,
                   next_day_fix,fake_effort_flags_json)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(user_id, review_date) DO UPDATE SET
                   score_execution=excluded.score_execution, score_focus=excluded.score_focus,
                   score_net_gain=excluded.score_net_gain, score_habits=excluded.score_habits,
                   score_reflection=excluded.score_reflection, total_score=excluded.total_score,
                   mood=excluded.mood, blocker_text=excluded.blocker_text,
                   next_day_fix=excluded.next_day_fix, fake_effort_flags_json=excluded.fake_effort_flags_json""",
            (f"rev_{uid}_{d}" if uid != DEMO_USER_ID else f"rev_{d}", uid, d,
             scores["score_execution"], scores["score_focus"],
             scores["score_net_gain"], scores["score_habits"], scores["score_reflection"], total,
             str(payload.get("mood") or ""), str(payload.get("blocker_text") or ""),
             str(payload.get("next_day_fix") or ""), json.dumps(flags, ensure_ascii=False)),
        )
        con.commit()
        review = dict(con.execute(
            "SELECT * FROM daily_reviews WHERE user_id=? AND review_date=?", (uid, d)
        ).fetchone())
        review["fake_effort_flags"] = _parse_json(review["fake_effort_flags_json"], [])
        return {"ok": True, "review": review, "total_score": total, "weights": weights}
    finally:
        con.close()


# --------------------------------------------------------------------- 择校与宏观规划
@app.get("/api/schools")
def list_schools(request: Request, zone: str | None = None, math_type: str | None = None,
                 tier: str | None = None, province: str | None = None,
                 user_id: str | None = Query(default=None)):
    user_id = _header_uid(request, user_id)
    con = _conn()
    try:
        targets = [dict(r) for r in con.execute(
            "SELECT * FROM user_target_schools WHERE user_id=?", (user_id,)
        ).fetchall()]
        target_map = {t["school_code"]: t for t in targets}
        schools = [dict(r) for r in con.execute("SELECT * FROM schools_catalog ORDER BY heat_level DESC, school_code").fetchall()]
        offerings_rows = [dict(r) for r in con.execute("SELECT * FROM school_major_offerings ORDER BY id").fetchall()]
        facts_rows = [dict(r) for r in con.execute(
            "SELECT * FROM admission_yearly_facts ORDER BY offering_id, exam_cycle DESC"
        ).fetchall()]
        facts_by_off: dict[str, list[dict]] = {}
        for f in facts_rows:
            facts_by_off.setdefault(f["offering_id"], []).append(f)
        offers_by_school: dict[str, list[dict]] = {}
        for o in offerings_rows:
            o["exam_subjects"] = _parse_json(o.pop("exam_subjects_json", "[]"), [])
            o["facts"] = facts_by_off.get(o["id"], [])
            offers_by_school.setdefault(o["school_code"], []).append(o)
        result = []
        for s in schools:
            s["tier_tags"] = _parse_json(s.pop("tier_tags_json", "[]"), [])
            s["offerings"] = offers_by_school.get(s["school_code"], [])
            t = target_map.get(s["school_code"])
            if t:
                rec_tier = t["tier"]
            else:
                tags = [x for x in s["tier_tags"] if x in ("reach", "match", "safe")]
                rec_tier = tags[0] if tags else "match"
            s["recommended_tier"] = rec_tier
            s["is_target"] = bool(t)
            s["target"] = t
            # 筛选：zone
            if zone and s["zone"] != zone:
                continue
            if province and province not in s["province"]:
                continue
            if math_type:
                code = MATH_TYPE_CODES.get(math_type)
                if math_type == "none":
                    ok = any(not (set(o["exam_subjects"]) & MATH_CODES) for o in s["offerings"])
                else:
                    ok = any(code in o["exam_subjects"] for o in s["offerings"]) if code else True
                if not ok:
                    continue
            if tier and rec_tier != tier:
                continue
            result.append(s)
        return {
            "schools": result,
            "targets": targets,
            "filters": {"zone": zone, "math_type": math_type, "tier": tier, "province": province},
            "facets": {
                "zones": ["A", "B"], "math_types": list(MATH_TYPE_CODES.keys()) + ["none"],
                "tiers": ["reach", "match", "safe"],
            },
        }
    finally:
        con.close()


@app.post("/api/schools/target")
def set_target_school(request: Request, payload: dict = Body(default={})):
    uid = _header_uid(request, payload.get("user_id"))
    school_code = str(payload.get("school_code") or "").strip()
    tier = str(payload.get("tier") or "").strip()
    if not school_code:
        raise HTTPException(status_code=400, detail="school_code required")
    if tier not in ("reach", "match", "safe"):
        raise HTTPException(status_code=400, detail="tier must be reach/match/safe")
    con = _conn()
    try:
        school = con.execute("SELECT * FROM schools_catalog WHERE school_code=?", (school_code,)).fetchone()
        if school is None:
            raise HTTPException(status_code=404, detail="SCHOOL_NOT_FOUND")
        major_code = str(payload.get("major_code") or "")
        target_score = int(payload.get("target_score") or 0)
        note = str(payload.get("calibration_note") or "")
        existing = con.execute(
            "SELECT id FROM user_target_schools WHERE user_id=? AND school_code=?",
            (uid, school_code),
        ).fetchone()
        if existing:
            con.execute(
                "UPDATE user_target_schools SET major_code=?, tier=?, target_score=?, calibration_note=? WHERE id=?",
                (major_code, tier, target_score, note, existing["id"]),
            )
            tid = existing["id"]
        else:
            tid = "uts_" + uuid.uuid4().hex[:10]
            con.execute(
                """INSERT INTO user_target_schools(id,user_id,school_code,major_code,tier,target_score,
                       calibration_note,created_at) VALUES (?,?,?,?,?,?,?,?)""",
                (tid, uid, school_code, major_code, tier, target_score, note, now_iso()),
            )
        # 动态校准建议：取该校最新 admission fact
        fact = con.execute(
            """SELECT ayf.*, smo.major_code FROM admission_yearly_facts ayf
               JOIN school_major_offerings smo ON smo.id=ayf.offering_id
               WHERE smo.school_code=? ORDER BY ayf.exam_cycle DESC LIMIT 1""",
            (school_code,),
        ).fetchone()
        con.commit()
        target = dict(con.execute(
            """SELECT uts.*, sc.school_name FROM user_target_schools uts
               LEFT JOIN schools_catalog sc ON sc.school_code=uts.school_code WHERE uts.id=?""",
            (tid,),
        ).fetchone())
        calibration = None
        if fact:
            line = fact["score_line_total"]
            gap = (target_score - line) if (target_score and line) else None
            if gap is None:
                suggestion = "尚未填写目标分，建议按最新复试线 +10 至 +15 设置目标总分。"
            elif gap < 10:
                suggestion = f"目标分距 {fact['exam_cycle']} 考季复试线仅 {gap} 分，建议上调至少 +15 分以对冲复试波动。"
            elif gap > 45:
                suggestion = f"目标分高于最新复试线 {gap} 分，可结合单科线与复习时长评估是否需要调整。"
            else:
                suggestion = f"目标分高于 {fact['exam_cycle']} 考季复试线 {gap} 分，区间较合理，继续关注单科线。"
            calibration = {
                "latest_line": line, "exam_cycle": fact["exam_cycle"], "gap": gap,
                "suggestion": suggestion, "source_ref": fact["source_ref"],
                "source_tier": fact["source_tier"], "reexam_ratio": fact["reexam_ratio"],
            }
        return {"ok": True, "target": target, "calibration": calibration}
    finally:
        con.close()


@app.get("/api/macro/plan")
def macro_plan(request: Request, user_id: str | None = Query(default=None)):
    user_id = _header_uid(request, user_id)
    thresholds = _effective_thresholds(user_id)
    con = _conn()
    try:
        stages = []
        for r in con.execute(
            "SELECT * FROM study_stage_plans WHERE user_id=? ORDER BY start_date, id", (user_id,)
        ).fetchall():
            s = dict(r)
            s["subject_weights"] = _parse_json(s.pop("subject_weights_json", "{}"), {})
            s["is_active"] = bool(s["is_active"])
            stages.append(s)
        active = next((s for s in stages if s["is_active"]), None)
        gates = [dict(r) for r in con.execute(
            "SELECT * FROM exam_sessions WHERE user_id=? AND exam_kind='stage_gate' ORDER BY created_at DESC LIMIT 3",
            (user_id,),
        ).fetchall()]
        for g in gates:
            g["summary"] = _parse_json(g.pop("summary_json", "{}"), {})
        reviews = [dict(r) for r in con.execute(
            "SELECT review_date,total_score,fake_effort_flags_json FROM daily_reviews WHERE user_id=? ORDER BY review_date DESC LIMIT 3",
            (user_id,),
        ).fetchall()]
        avg_score = round(sum(r["total_score"] for r in reviews) / len(reviews), 1) if reviews else 0
        flags = []
        for r in reviews:
            flags.extend(_parse_json(r["fake_effort_flags_json"], []))
        hint_score = thresholds.get("stage_gate_hint_score", 65)
        latest_gate = gates[0] if gates else None
        passed = (latest_gate["total_score"] >= hint_score) if latest_gate else None
        if len(flags) >= 2:
            replan = "近三天出现多次假努力信号，建议把每日任务压缩为 2 个深度块 + 1 个碎片块，先保证完成率。"
        elif avg_score and avg_score < 70:
            replan = f"近三天日均综合分 {avg_score}，低于建议线，建议针对最低分维度补一个 15 分钟最小动作，无需重排全部计划。"
        else:
            replan = "当前执行节奏稳定，维持四阶段计划；阶段门禁低于建议值时仅弹出补短板专项包，是否进入下一阶段由你确认。"
        return {
            "stages": stages, "active_stage": active,
            "gate": {
                "hint_score": hint_score, "recent_gates": gates,
                "latest_gate": latest_gate, "passed_hint": passed,
            },
            "replan_hint": replan,
            "avg_recent_score": avg_score,
            "thresholds": thresholds,
        }
    finally:
        con.close()


@app.get("/api/macro/milestones")
def macro_milestones(request: Request, exam_cycle: int | None = None, user_id: str | None = Query(default=None)):
    user_id = _header_uid(request, user_id)
    con = _conn()
    try:
        if exam_cycle is None:
            row = con.execute("SELECT exam_cycle FROM user_profiles WHERE user_id=?", (user_id,)).fetchone()
            exam_cycle = int(row["exam_cycle"]) if row else 2027
        milestones = []
        for r in con.execute(
            "SELECT * FROM exam_affair_milestones WHERE exam_cycle=? ORDER BY event_date ASC",
            (exam_cycle,),
        ).fetchall():
            m = dict(r)
            m["checklist"] = _parse_json(m.pop("checklist_json", "[]"), [])
            m["days_left"] = _days_left(m["event_date"])
            m["is_past"] = bool(m["days_left"] is not None and m["days_left"] < 0)
            milestones.append(m)
        return {"exam_cycle": exam_cycle, "milestones": milestones, "today": _today()}
    finally:
        con.close()


# --------------------------------------------------------------------- 数学工坊
_MATH_DOMAIN_BY_PREFIX = {
    "math1": "math1", "math2": "math2", "math3": "math3", "math396": "math396", "math199": "math199",
}


def _node_workspace(con, user_id: str, domain: str) -> list[dict]:
    rows = con.execute(
        """SELECT n.*, m.state, m.fsrs_stability, m.fsrs_difficulty, m.due_at,
                  m.accuracy_rate, m.feynman_best_score
           FROM syllabus_nodes_index n
           LEFT JOIN user_node_mastery m ON m.node_id=n.node_id AND m.user_id=?
           WHERE n.domain=? ORDER BY n.node_id""",
        (user_id, domain),
    ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["state"] = d.get("state") or "unseen"
        d["accuracy_rate"] = d.get("accuracy_rate") or 0
        d["feynman_best_score"] = d.get("feynman_best_score") or 0
        out.append(d)
    return out


@app.get("/api/math/workspace")
def math_workspace(request: Request, math_type: str | None = None, user_id: str | None = Query(default=None)):
    user_id = _header_uid(request, user_id)
    thresholds = _effective_thresholds(user_id)
    con = _conn()
    try:
        profile = _row_to_dict(con.execute(
            "SELECT math_type, exam_cycle FROM user_profiles WHERE user_id=?", (user_id,)
        ).fetchone()) or {}
        selected = math_type or profile.get("math_type") or "math2"
        nodes = _node_workspace(con, user_id, selected)
        fallback_math2 = False
        if not nodes and selected != "math2":
            nodes = _node_workspace(con, user_id, "math2")
            fallback_math2 = True
        errors = []
        for r in con.execute(
            """SELECT * FROM error_questions WHERE user_id=? AND subject='math'
               ORDER BY created_at DESC, error_id""", (user_id,)
        ).fetchall():
            e = dict(r)
            e["error_causes"] = _parse_json(e.pop("error_causes_json", "[]"), [])
            e["socratic_hints"] = _parse_json(e.pop("socratic_hints_json", "[]"), [])
            e["media_refs"] = _parse_json(e.pop("media_refs_json", "[]"), [])
            e["variants"] = []
            for v in con.execute(
                "SELECT * FROM variant_drills WHERE source_error_id=? ORDER BY tier", (e["error_id"],)
            ).fetchall():
                e["variants"].append(dict(v))
            errors.append(e)
        feynmans = []
        for r in con.execute(
            "SELECT * FROM feynman_sessions WHERE user_id=? ORDER BY created_at DESC", (user_id,)
        ).fetchall():
            feynmans.append(dict(r))
        return {
            "profile": profile,
            "selected_math_type": selected,
            "fallback_math2": fallback_math2,
            "available_math_types": list(MATH_TYPE_CODES.keys()),
            "nodes": nodes,
            "errors": errors,
            "feynman_sessions": feynmans,
            "stoploss_minutes": thresholds.get("math_stoploss_minutes", {}),
            "variant_tiers": ["L1_isomorphic", "L2_trap_tweak", "L3_transfer"],
        }
    finally:
        con.close()


def _domain_from_node(node_id: str | None, subject: str = "math") -> str:
    nid = str(node_id or "")
    for prefix in ("math1_", "math2_", "math3_", "math396_", "math199_"):
        if nid.startswith(prefix):
            return prefix.rstrip("_")
    if nid.startswith("eng1_"):
        return "eng1"
    if nid.startswith("eng2_"):
        return "eng2"
    if nid.startswith("pol_"):
        return "politics"
    for prefix in ("major_408_", "major_312_", "major_333_"):
        if nid.startswith(prefix):
            return prefix.rstrip("_")
    if subject == "politics":
        return "politics"
    if subject == "major":
        return "major_408"
    if subject == "eng":
        return "eng2"
    return "math2"


@app.post("/api/math/errors")
def create_error(request: Request, payload: dict = Body(default={})):
    stem = str(payload.get("stem_md") or "").strip()
    if not stem:
        raise HTTPException(status_code=400, detail="stem_md required")
    user_id = _header_uid(request, payload.get("user_id"))
    node_id = payload.get("node_id")
    subject = str(payload.get("subject") or "math")
    wrong = str(payload.get("user_wrong_process") or "")
    breakpoint = str(payload.get("breakpoint_diagnosis") or "断点未填写：需补写具体卡壳步骤")
    causes = payload.get("error_causes") or []
    if isinstance(causes, str):
        causes = [causes]
    solution = str(payload.get("correct_solution_md") or "")
    hints = payload.get("socratic_hints") or [
        f"先回看断点：{breakpoint}",
        "如果遮住答案，你会在哪一步停下来？先只写这一步需要用到的条件。",
        "找出一个缺失前提时结论失效的反例，再重新走一遍。",
    ]
    media = payload.get("media_refs") or []
    if isinstance(media, str):
        media = [media]
    error_id = "err_" + uuid.uuid4().hex[:10]
    domain = _domain_from_node(node_id, subject)
    # 同步沉淀个人盲区 gap
    facade = _facade(user_id)
    gap_title = breakpoint[:48] or f"错题断点：{stem[:24]}"
    gap_res = facade.stage_gap({
        "domain": domain, "gap_kind": "blocker", "title": gap_title,
        "goal": f"在下次同类题中不再触发：{breakpoint[:60]}",
        "missing_mechanism": breakpoint,
        "tried_and_observed": [wrong[:160]] if wrong else [],
        "topic_slug": gap_title,
        "source_locators": [error_id],
    })
    gap_id = gap_res.get("gap_id")
    now = now_iso()
    con = _conn()
    try:
        con.execute(
            """INSERT INTO error_questions(error_id,user_id,subject,node_id,stem_md,user_wrong_process,
                   breakpoint_diagnosis,error_causes_json,correct_solution_md,socratic_hints_json,
                   media_refs_json,strike_pass_count,status,personal_ukb_gap_id,created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,0,'active',?,?)""",
            (error_id, user_id, subject, node_id, stem, wrong, breakpoint,
             json.dumps(causes, ensure_ascii=False), solution,
             json.dumps(hints, ensure_ascii=False), json.dumps(media, ensure_ascii=False),
             gap_id, now),
        )
        variants = [
            ("L1_isomorphic", f"【L1 同构】基于原题「{stem[:40]}」，只改变数字或符号，写出完整解题步骤与成立条件。",
             "按原题方法重算并注明每一步前提。", "同构练手：只替换外壳，检验方法是否真正会做。"),
            ("L2_trap_tweak", f"【L2 陷阱微调】在原题基础上加入一个边界条件扰动（如分母为零/定义域端点/参数符号），判断结论是否变化并说明理由。",
             "先核查前提是否被破坏，再决定结论。", "针对断点「" + breakpoint[:40] + "」设置陷阱。"),
            ("L3_transfer", f"【L3 迁移】把原题的核心方法迁移到另一章节或专业课模型，说明共同机制与失效边界。",
             "写出跨域共同不变量与不适用条件。", "迁移到 L3 原理桥，检验可迁移理解。"),
        ]
        drill_rows = []
        for tier, question_md, answer_md, analysis_md in variants:
            did = "drill_" + uuid.uuid4().hex[:10]
            con.execute(
                """INSERT INTO variant_drills(drill_id,source_error_id,tier,question_md,answer_md,analysis_md,user_result)
                   VALUES (?,?,?,?,?,?,'')""",
                (did, error_id, tier, question_md, answer_md, analysis_md),
            )
            drill_rows.append({"drill_id": did, "source_error_id": error_id, "tier": tier,
                               "question_md": question_md, "answer_md": answer_md,
                               "analysis_md": analysis_md, "user_result": ""})
        con.commit()
        error = dict(con.execute("SELECT * FROM error_questions WHERE error_id=?", (error_id,)).fetchone())
        error["error_causes"] = causes
        error["socratic_hints"] = hints
        error["media_refs"] = media
        error["variants"] = drill_rows
        return {"ok": True, "error": error, "variants": drill_rows, "gap": gap_res, "gap_id": gap_id}
    finally:
        con.close()


@app.post("/api/math/drills/submit")
def submit_drill(payload: dict = Body(default={})):
    drill_id = str(payload.get("drill_id") or "").strip()
    if not drill_id:
        raise HTTPException(status_code=400, detail="drill_id required")
    thresholds = load_advisory_thresholds().get("ukb_evolution", {})
    streak_need = int(thresholds.get("conquered_pass_streak", 3))
    con = _conn()
    try:
        drill = con.execute("SELECT * FROM variant_drills WHERE drill_id=?", (drill_id,)).fetchone()
        if drill is None:
            raise HTTPException(status_code=404, detail="DRILL_NOT_FOUND")
        if payload.get("is_correct") is not None:
            passed = bool(payload["is_correct"])
        else:
            raw = str(payload.get("user_result") or "").strip().lower()
            passed = raw in ("passed", "correct", "true", "1", "对", "正确", "✓")
        user_result = "passed" if passed else "failed"
        con.execute("UPDATE variant_drills SET user_result=? WHERE drill_id=?", (user_result, drill_id))
        error = con.execute("SELECT * FROM error_questions WHERE error_id=?", (drill["source_error_id"],)).fetchone()
        gap_resolved = None
        strike = int(error["strike_pass_count"] or 0)
        status = error["status"]
        if passed:
            strike += 1
            if strike >= streak_need:
                status = "graduated"
                if error["personal_ukb_gap_id"]:
                    G.resolve_gap(
                        _facade(error["user_id"]).personal_db,
                        gap_id=error["personal_ukb_gap_id"],
                        resolving_entry_id=error["error_id"],
                        resolution_note=f"连续 {strike} 次变式题全对，自动填坑",
                    )
                    gap_resolved = error["personal_ukb_gap_id"]
        else:
            strike = 0
        con.execute(
            "UPDATE error_questions SET strike_pass_count=?, status=? WHERE error_id=?",
            (strike, status, error["error_id"]),
        )
        con.commit()
        return {
            "ok": True, "drill_id": drill_id, "user_result": user_result,
            "passed": passed, "strike_pass_count": strike, "streak_required": streak_need,
            "error_id": error["error_id"], "error_status": status,
            "gap_resolved": gap_resolved,
        }
    finally:
        con.close()


@app.post("/api/math/feynman/submit")
def submit_feynman(request: Request, payload: dict = Body(default={})):
    user_id = _header_uid(request, payload.get("user_id"))
    node_id = payload.get("node_id")
    mode = str(payload.get("mode") or "concept")
    if mode not in ("concept", "problem"):
        raise HTTPException(status_code=400, detail="mode must be concept or problem")
    transcript = str(payload.get("transcript") or "").strip()
    if not transcript:
        raise HTTPException(status_code=400, detail="transcript required")
    con = _conn()
    try:
        node = None
        if node_id:
            node = con.execute("SELECT * FROM syllabus_nodes_index WHERE node_id=?", (node_id,)).fetchone()
        node_title = node["node_title"] if node else "当前知识点"
        challenger = str(payload.get("challenger_question") or f"如果前提条件不满足，{node_title} 的结论还成立吗？")
        self_scores = payload.get("self_scores") if isinstance(payload.get("self_scores"), dict) else {}
        length = len(transcript)
        keywords = ["前提", "条件", "定义", "步骤", "验证", "边界", "反例", "因为", "所以", "先"]
        hits = sum(1 for k in keywords if k in transcript)
        # 确定性积分：长度覆盖 + 关键论证要素 + 自评校准（不输出打分算法）
        base_correct = 48 + min(length, 260) / 260 * 34 + min(hits, 4) * 3
        correctness = max(35, min(96, round(base_correct * 0.7 + float(self_scores.get("correctness", base_correct)) * 0.3, 1)))
        clarity = max(35, min(96, round((45 + min(length, 220) / 220 * 38 + min(hits, 3) * 2) * 0.7 + float(self_scores.get("clarity", 70)) * 0.3, 1)))
        authenticity = max(30, min(96, round(88 - (6 if len(set(transcript)) < 40 else 0) * 1.0 + min(hits, 3) * 1.5, 1)))
        if "照抄" in transcript or "模板" in transcript:
            authenticity = max(30, authenticity - 20)
        total = round((correctness + clarity + authenticity) / 3, 1)
        fb_parts = [f"正确性 {correctness} / 清晰度 {clarity} / 真实理解 {authenticity}。"]
        if length < 40:
            fb_parts.append("复述偏短，建议补一句“前提条件是什么”。")
        if "前提" not in transcript and "条件" not in transcript:
            fb_parts.append("没有提到前提/条件，容易在边界题上翻车。")
        if hits >= 3 and length >= 80:
            fb_parts.append("论证要素覆盖较好，可以尝试用一道变式题验证迁移。")
        feedback = " ".join(fb_parts)
        existing = con.execute(
            "SELECT * FROM user_node_mastery WHERE user_id=? AND node_id=?", (user_id, node_id)
        ).fetchone() if node_id else None
        best = max(float(existing["feynman_best_score"] or 0) if existing else 0.0, total)
        if existing and node_id:
            new_state = "mastered" if best >= 80 else ("learning" if existing["state"] == "unseen" else existing["state"])
            con.execute(
                "UPDATE user_node_mastery SET feynman_best_score=?, state=? WHERE user_id=? AND node_id=?",
                (best, new_state, user_id, node_id),
            )
        session_id = "fey_" + uuid.uuid4().hex[:10]
        now = now_iso()
        con.execute(
            """INSERT INTO feynman_sessions(id,user_id,node_id,mode,transcript,challenger_question,
                   score_correctness,score_clarity,score_authenticity,feedback_md,created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (session_id, user_id, node_id, mode, transcript, challenger,
             correctness, clarity, authenticity, feedback, now),
        )
        con.commit()
        session = dict(con.execute("SELECT * FROM feynman_sessions WHERE id=?", (session_id,)).fetchone())
        return {
            "ok": True, "session": session,
            "score": {"correctness": correctness, "clarity": clarity,
                      "authenticity": authenticity, "total": total},
            "feynman_best_score": best,
            "challenger_question": challenger,
        }
    finally:
        con.close()


# --------------------------------------------------------------------- 英语工坊
@app.get("/api/english/workspace")
def english_workspace(request: Request, eng_type: str | None = None, user_id: str | None = Query(default=None)):
    user_id = _header_uid(request, user_id)
    thresholds = _effective_thresholds(user_id)
    eng = eng_type or "eng2"
    con = _conn()
    try:
        profile = _row_to_dict(con.execute(
            "SELECT eng_type, exam_cycle FROM user_profiles WHERE user_id=?", (user_id,)
        ).fetchone()) or {}
        selected = eng_type or profile.get("eng_type") or "eng2"
        vocab = []
        for r in con.execute(
            """SELECT w.*, p.in_notebook, p.reps, p.lapses, p.fsrs_stability, p.fsrs_difficulty, p.due_at
               FROM vocab_words w
               LEFT JOIN user_vocab_progress p ON p.word_id=w.word_id AND p.user_id=?
               ORDER BY COALESCE(p.due_at,'1970-01-01'), w.word_id""", (user_id,)
        ).fetchall():
            v = dict(r)
            v["polysemy_senses"] = _parse_json(v.pop("polysemy_senses_json", "[]"), [])
            v["collocations"] = _parse_json(v.pop("collocations_json", "[]"), [])
            v["in_notebook"] = bool(v.get("in_notebook"))
            vocab.append(v)
        items = []
        for r in con.execute(
            """SELECT * FROM english_reading_items WHERE user_id=? AND eng_type=?
               ORDER BY CASE status WHEN 'reading' THEN 0 WHEN 'queued' THEN 1 ELSE 2 END, id""",
            (user_id, selected),
        ).fetchall():
            it = dict(r)
            it["sentence_analysis"] = _parse_json(it.pop("sentence_analysis_json", "[]"), [])
            it["logic_map"] = _parse_json(it.pop("logic_map_json", "[]"), [])
            it["distractor_notes"] = _parse_json(it.pop("distractor_notes_json", "[]"), [])
            items.append(it)
        if not items:
            for r in con.execute(
                "SELECT * FROM english_reading_items WHERE user_id=? ORDER BY id", (user_id,)
            ).fetchall():
                it = dict(r)
                it["sentence_analysis"] = _parse_json(it.pop("sentence_analysis_json", "[]"), [])
                it["logic_map"] = _parse_json(it.pop("logic_map_json", "[]"), [])
                it["distractor_notes"] = _parse_json(it.pop("distractor_notes_json", "[]"), [])
                items.append(it)
        submissions = []
        for r in con.execute(
            "SELECT * FROM subjective_submissions WHERE user_id=? AND subject IN ('eng_trans','eng_essay') ORDER BY created_at DESC",
            (user_id,),
        ).fetchall():
            s = dict(r)
            s["rubric_breakdown"] = _parse_json(s.pop("rubric_breakdown_json", "[]"), [])
            submissions.append(s)
        today = _today()
        due = con.execute(
            "SELECT COUNT(*) AS n FROM user_vocab_progress WHERE user_id=? AND (due_at IS NULL OR due_at <= ?)",
            (user_id, today),
        ).fetchone()["n"]
        notebook = con.execute(
            "SELECT COUNT(*) AS n FROM user_vocab_progress WHERE user_id=? AND in_notebook=1", (user_id,)
        ).fetchone()["n"]
        return {
            "profile": profile, "selected_eng_type": selected,
            "available_eng_types": ["eng1", "eng2"],
            "vocab": vocab, "reading_items": items, "submissions": submissions,
            "stats": {"vocab_total": len(vocab), "due_vocab": due, "notebook_count": notebook,
                      "reading_count": len(items)},
            "reading_pace_minutes": thresholds.get("english_reading_pace_minutes", 20),
        }
    finally:
        con.close()


@app.post("/api/english/vocab/rate")
def rate_vocab(request: Request, payload: dict = Body(default={})):
    uid = _header_uid(request, payload.get("user_id"))
    word_id = str(payload.get("word_id") or "").strip()
    rating = str(payload.get("rating") or "").strip().lower()
    if not word_id:
        raise HTTPException(status_code=400, detail="word_id required")
    if rating not in ("again", "hard", "good", "easy"):
        raise HTTPException(status_code=400, detail="rating must be again/hard/good/easy")
    con = _conn()
    try:
        if con.execute("SELECT 1 FROM vocab_words WHERE word_id=?", (word_id,)).fetchone() is None:
            raise HTTPException(status_code=404, detail="WORD_NOT_FOUND")
        row = con.execute(
            "SELECT * FROM user_vocab_progress WHERE user_id=? AND word_id=?", (uid, word_id)
        ).fetchone()
        reps = int(row["reps"]) if row else 0
        lapses = int(row["lapses"]) if row else 0
        stab = float(row["fsrs_stability"] or 0) if row else 0.0
        diff = float(row["fsrs_difficulty"] or 0) if row else 5.0
        in_nb = int(row["in_notebook"] or 0) if row else 0
        delta_days = {"again": 0, "hard": 1, "good": 3, "easy": 7}[rating]
        if rating == "again":
            lapses += 1
            stab = max(0.5, round((stab or 1.0) * 0.5, 2))
            diff = min(10.0, round(diff + 0.8, 2))
        elif rating == "hard":
            stab = max(1.0, round((stab or 1.0) * 1.3, 2))
            diff = min(10.0, round(diff + 0.3, 2))
        elif rating == "good":
            stab = max(1.0, round((stab or 1.0) * 1.8, 2))
            diff = max(1.0, round(diff - 0.1, 2))
        else:
            stab = max(2.0, round((stab or 1.0) * 2.5, 2))
            diff = max(1.0, round(diff - 0.3, 2))
        due = (date.today() + timedelta(days=delta_days)).isoformat()
        con.execute(
            """INSERT INTO user_vocab_progress(user_id,word_id,in_notebook,reps,lapses,
                   fsrs_stability,fsrs_difficulty,due_at) VALUES (?,?,?,?,?,?,?,?)
               ON CONFLICT(user_id, word_id) DO UPDATE SET
                   reps=excluded.reps, lapses=excluded.lapses,
                   fsrs_stability=excluded.fsrs_stability, fsrs_difficulty=excluded.fsrs_difficulty,
                   due_at=excluded.due_at""",
            (uid, word_id, in_nb, reps + 1, lapses, stab, diff, due),
        )
        con.commit()
        progress = dict(con.execute(
            "SELECT * FROM user_vocab_progress WHERE user_id=? AND word_id=?", (uid, word_id)
        ).fetchone())
        progress["in_notebook"] = bool(progress["in_notebook"])
        return {"ok": True, "word_id": word_id, "rating": rating, "progress": progress}
    finally:
        con.close()


@app.post("/api/english/notebook")
def toggle_notebook(request: Request, payload: dict = Body(default={})):
    uid = _header_uid(request, payload.get("user_id"))
    word_id = str(payload.get("word_id") or "").strip()
    if not word_id:
        raise HTTPException(status_code=400, detail="word_id required")
    con = _conn()
    try:
        if con.execute("SELECT 1 FROM vocab_words WHERE word_id=?", (word_id,)).fetchone() is None:
            raise HTTPException(status_code=404, detail="WORD_NOT_FOUND")
        row = con.execute(
            "SELECT * FROM user_vocab_progress WHERE user_id=? AND word_id=?", (uid, word_id)
        ).fetchone()
        if payload.get("in_notebook") is not None:
            new_val = 1 if payload["in_notebook"] else 0
        else:
            new_val = 0 if (row and row["in_notebook"]) else 1
        if row is None:
            con.execute(
                "INSERT INTO user_vocab_progress(user_id,word_id,in_notebook,reps,lapses,fsrs_stability,fsrs_difficulty,due_at) VALUES (?,?,?,0,0,0,0,?)",
                (uid, word_id, new_val, _today()),
            )
        else:
            con.execute(
                "UPDATE user_vocab_progress SET in_notebook=? WHERE user_id=? AND word_id=?",
                (new_val, uid, word_id),
            )
        con.commit()
        count = con.execute(
            "SELECT COUNT(*) AS n FROM user_vocab_progress WHERE user_id=? AND in_notebook=1", (uid,)
        ).fetchone()["n"]
        return {"ok": True, "word_id": word_id, "in_notebook": bool(new_val), "notebook_count": count}
    finally:
        con.close()


# --------------------------------------------------------------------- 政治与专业课
@app.get("/api/pol-major/workspace")
def pol_major_workspace(request: Request, user_id: str | None = Query(default=None)):
    user_id = _header_uid(request, user_id)
    con = _conn()
    try:
        profile = _row_to_dict(con.execute(
            "SELECT math_type, eng_type, major_code, exam_cycle FROM user_profiles WHERE user_id=?",
            (user_id,),
        ).fetchone()) or {}
        pol_nodes = _node_workspace(con, user_id, "politics")

        def _errors(subjects: tuple[str, ...]) -> list[dict]:
            out = []
            for r in con.execute(
                f"SELECT * FROM error_questions WHERE user_id=? AND subject IN ({','.join('?' for _ in subjects)}) ORDER BY created_at DESC",
                (user_id, *subjects),
            ).fetchall():
                e = dict(r)
                e["error_causes"] = _parse_json(e.pop("error_causes_json", "[]"), [])
                e["socratic_hints"] = _parse_json(e.pop("socratic_hints_json", "[]"), [])
                e["media_refs"] = _parse_json(e.pop("media_refs_json", "[]"), [])
                out.append(e)
            return out

        def _subs(subjects: tuple[str, ...]) -> list[dict]:
            out = []
            for r in con.execute(
                f"SELECT * FROM subjective_submissions WHERE user_id=? AND subject IN ({','.join('?' for _ in subjects)}) ORDER BY created_at DESC",
                (user_id, *subjects),
            ).fetchall():
                s = dict(r)
                s["rubric_breakdown"] = _parse_json(s.pop("rubric_breakdown_json", "[]"), [])
                s["media_refs"] = _parse_json(s.pop("media_refs_json", "[]"), [])
                out.append(s)
            return out

        major_nodes = []
        for dom in ("major_408", "major_312", "major_333", "major_custom"):
            major_nodes.extend(_node_workspace(con, user_id, dom))
        imports = []
        for r in con.execute(
            "SELECT * FROM major_doc_imports WHERE user_id=? ORDER BY created_at DESC", (user_id,)
        ).fetchall():
            imports.append(dict(r))
        hat_cards = [n for n in pol_nodes if n["node_id"] == "pol_hat"]
        timeline = [n for n in pol_nodes if n["node_id"] == "pol_shi_gang"]
        return {
            "profile": profile,
            "politics": {
                "nodes": pol_nodes,
                "hat_cards": hat_cards,
                "timeline_nodes": timeline,
                "errors": _errors(("politics",)),
                "submissions": _subs(("pol_essay",)),
                "recite_essay": _subs(("pol_essay",)),
            },
            "major": {
                "nodes": major_nodes,
                "errors": _errors(("major",)),
                "imports": imports,
                "submissions": _subs(("major_essay", "major_code")),
            },
        }
    finally:
        con.close()


# --------------------------------------------------------------------- 模考与复试
@app.get("/api/exam-reexam/workspace")
def exam_reexam_workspace(request: Request, user_id: str | None = Query(default=None)):
    user_id = _header_uid(request, user_id)
    thresholds = _effective_thresholds(user_id)
    con = _conn()
    try:
        profile = _row_to_dict(con.execute(
            "SELECT * FROM user_profiles WHERE user_id=?", (user_id,)
        ).fetchone()) or {}
        sessions = []
        for r in con.execute(
            "SELECT * FROM exam_sessions WHERE user_id=? ORDER BY created_at DESC", (user_id,)
        ).fetchall():
            s = dict(r)
            s["pacing_heatmap"] = _parse_json(s.pop("pacing_heatmap_json", "[]"), [])
            s["summary"] = _parse_json(s.pop("summary_json", "{}"), {})
            sessions.append(s)
        mocks = [s for s in sessions if s["exam_kind"] in ("mock_single", "mock_full", "stage_gate")]
        reexams = [s for s in sessions if s["exam_kind"] == "reexam_sim"]
        targets = [dict(r) for r in con.execute(
            """SELECT uts.tier, uts.target_score, uts.major_code, sc.school_code, sc.school_name
               FROM user_target_schools uts LEFT JOIN schools_catalog sc ON sc.school_code=uts.school_code
               WHERE uts.user_id=?""", (user_id,)
        ).fetchall()]
        for t in targets:
            fact = con.execute(
                """SELECT ayf.exam_cycle, ayf.enroll_quota_excl_tui, ayf.score_line_total,
                          ayf.score_line_single_min, ayf.reexam_ratio, ayf.source_tier, ayf.source_ref
                   FROM admission_yearly_facts ayf JOIN school_major_offerings smo ON smo.id=ayf.offering_id
                   WHERE smo.school_code=? ORDER BY ayf.exam_cycle DESC LIMIT 1""", (t["school_code"],)
            ).fetchone()
            t["admission_fact"] = dict(fact) if fact else None
        submissions = []
        for r in con.execute(
            "SELECT * FROM subjective_submissions WHERE user_id=? AND subject IN ('major_code','major_essay','eng_essay') ORDER BY created_at DESC",
            (user_id,),
        ).fetchall():
            s = dict(r)
            s["rubric_breakdown"] = _parse_json(s.pop("rubric_breakdown_json", "[]"), [])
            submissions.append(s)
        latest_mock = next((s for s in mocks if s["exam_kind"] == "mock_full"), mocks[0] if mocks else None)
        return {
            "profile": profile,
            "sessions": sessions,
            "mocks": mocks,
            "reexam_sessions": reexams,
            "latest_mock": latest_mock,
            "targets": targets,
            "submissions": submissions,
            "stoploss_minutes": thresholds.get("math_stoploss_minutes", {}),
            "reading_pace_minutes": thresholds.get("english_reading_pace_minutes", 20),
            "exam_kind_labels": {
                "stage_gate": "阶段考核", "mock_single": "单科模考",
                "mock_full": "全真模考", "reexam_sim": "复试模拟",
            },
        }
    finally:
        con.close()


@app.post("/api/exam-reexam/estimate")
def exam_estimate(request: Request, payload: dict = Body(default={})):
    user_id = _header_uid(request, payload.get("user_id"))
    con = _conn()
    try:
        profile = _row_to_dict(con.execute(
            "SELECT * FROM user_profiles WHERE user_id=?", (user_id,)
        ).fetchone()) or {}
        latest = con.execute(
            "SELECT * FROM growth_curve_snapshots WHERE user_id=? ORDER BY snapshot_date DESC LIMIT 1",
            (user_id,),
        ).fetchone()
        math_score = payload.get("math_score") if payload.get("math_score") is not None else payload.get("math")
        eng_score = payload.get("eng_score") if payload.get("eng_score") is not None else payload.get("english")
        pol_score = payload.get("pol_score") if payload.get("pol_score") is not None else payload.get("politics")
        major_score = payload.get("major_score") if payload.get("major_score") is not None else payload.get("major")

        def _num(v, default):
            if v is None:
                return float(default)
            try:
                return float(v)
            except (TypeError, ValueError):
                return float(default)
        scores = {
            "math": _num(math_score, latest["math_score"] if latest else 110),
            "eng": _num(eng_score, latest["eng_score"] if latest else 65),
            "pol": _num(pol_score, latest["pol_score"] if latest else 62),
            "major": _num(major_score, latest["major_score"] if latest else 80),
        }
        total = round(sum(scores.values()), 1)
        school_code = payload.get("target_school_code")
        fact = None
        school_name = ""
        if school_code:
            row = con.execute(
                """SELECT ayf.*, sc.school_name FROM admission_yearly_facts ayf
                   JOIN school_major_offerings smo ON smo.id=ayf.offering_id
                   JOIN schools_catalog sc ON sc.school_code=smo.school_code
                   WHERE smo.school_code=? ORDER BY ayf.exam_cycle DESC LIMIT 1""",
                (school_code,),
            ).fetchone()
            fact = dict(row) if row else None
            school_name = fact["school_name"] if fact else ""
        if fact is None:
            row = con.execute(
                """SELECT ayf.*, sc.school_name FROM user_target_schools uts
                   JOIN schools_catalog sc ON sc.school_code=uts.school_code
                   JOIN school_major_offerings smo ON smo.school_code=uts.school_code
                   JOIN admission_yearly_facts ayf ON ayf.offering_id=smo.id
                   WHERE uts.user_id=? AND uts.tier='match' ORDER BY ayf.exam_cycle DESC LIMIT 1""",
                (user_id,),
            ).fetchone()
            fact = dict(row) if row else None
            school_name = fact["school_name"] if fact else ""
        line = fact["score_line_total"] if fact and fact.get("score_line_total") else 360
        reexam_ratio = fact["reexam_ratio"] if fact and fact.get("reexam_ratio") else 1.5
        optimistic = round(total + 6, 1)
        neutral = total
        conservative = round(total - 8, 1)
        gap = round(total - line, 1)
        if gap >= 15:
            verdict = "稳进复试"
            advice = "按现有估分高于参考复试线，保持单科线与复试口语准备；重点练 30 秒自我陈述与项目追问。"
        elif gap >= -5:
            verdict = "复试边缘"
            advice = "估分贴近复试线，建议立即准备复试专业课与英语口语，并同步保留 1 所调剂备选院校核查。"
        else:
            verdict = "需调剂预案"
            advice = "估分低于参考复试线，优先启动调剂信息核查与复试基础问答，同时复盘单科短板是否可能提分。"
        reexam_est = max(0.0, min(100.0, round(72 + gap * 0.4, 1)))
        return {
            "ok": True,
            "estimate": {
                "scores": scores, "total": total,
                "bands": {"optimistic": optimistic, "neutral": neutral, "conservative": conservative},
                "verdict": verdict, "advice": advice,
                "reexam_readiness_estimate": reexam_est,
                "reference": {
                    "school_name": school_name, "exam_cycle": fact["exam_cycle"] if fact else None,
                    "score_line_total": line, "reexam_ratio": reexam_ratio,
                    "source_tier": fact["source_tier"] if fact else None,
                    "source_ref": fact["source_ref"] if fact else None,
                },
                "disclaimer": "估分为区间参考，最终以官方成绩与复试线为准。",
            },
        }
    finally:
        con.close()


# --------------------------------------------------------------------- AI 认知档案
@app.get("/api/ukb/glassbox")
def ukb_glassbox(request: Request, user_id: str | None = Query(default=None)):
    user_id = _header_uid(request, user_id)
    facade = _facade(user_id)
    snapshot = facade.get_glassbox_snapshot()
    snapshot["agent"] = _agent_status_payload()
    return snapshot


@app.patch("/api/ukb/rules/{entry_id}")
def patch_rule(entry_id: str, request: Request, payload: dict = Body(default={})):
    uid = _header_uid(request, payload.get("user_id"))
    action = str(payload.get("action") or "").strip().lower()
    if not action:
        if payload.get("pinned") is True:
            action = "pin"
        elif payload.get("pinned") is False:
            action = "unpin"
        elif payload.get("disabled") is True:
            action = "disable"
        elif payload.get("disabled") is False:
            action = "enable"
    if action not in ("pin", "unpin", "disable", "enable", "delete"):
        raise HTTPException(status_code=400, detail="action must be pin/unpin/disable/enable/delete")
    try:
        res = _facade(uid).manage_personal_rule(entry_id, action, note=str(payload.get("note") or ""))
        return res
    except UKBWriteError as exc:
        status_code = 404 if exc.code == "ENTRY_NOT_FOUND" else 400
        raise HTTPException(status_code=status_code, detail={"error": exc.code, "message": str(exc)})


@app.post("/api/ukb/gaps/{gap_id}/resolve")
def resolve_gap_endpoint(gap_id: str, request: Request, payload: dict = Body(default={})):
    facade = _facade(_header_uid(request, payload.get("user_id")))
    try:
        res = facade.resolve_gap(
            gap_id, resolution_note=str(payload.get("resolution_note") or "考生手动确认已掌握"),
            partial=bool(payload.get("partial", False)),
        )
    except UKBWriteError as exc:
        raise HTTPException(status_code=404 if exc.code == "GAP_NOT_FOUND" else 400,
                            detail={"error": exc.code, "message": str(exc)})
    gap = next((g for g in G.list_gaps(facade.personal_db) if g["gap_id"] == gap_id), None)
    return {"ok": True, "resolved_gap_ids": res["resolved_gap_ids"], "gap": gap}


@app.post("/api/ukb/gaps")
def create_gap_endpoint(request: Request, payload: dict = Body(default={})):
    try:
        res = _facade(_header_uid(request, payload.get("user_id"))).stage_gap(payload)
        return res
    except UKBWriteError as exc:
        raise HTTPException(status_code=400, detail={"error": exc.code, "message": str(exc)})


# --------------------------------------------------------------------- Agent 接入
def _agent_status_payload() -> dict:
    import os
    backend = normalize_backend_name()
    pack = load_domain_pack()
    env_cli = os.environ.get("ZCODE_CLI_CMD", "")
    env_cjs = os.environ.get("ZCODE_CJS_PATH", "")
    _exe, _args, zcode_ready = _resolve_cli(env_cli or None, env_cjs or None)
    llm_ready = is_llm_configured()
    llm_cfg = resolve_llm_config()
    if backend == "llm":
        engine_label = f"当前引擎：{llm_cfg['model']}" if llm_ready else "当前引擎：大模型直连（未配置密钥）"
    elif backend == "zcode":
        engine_label = "当前引擎：开源 ZCode" if zcode_ready else "当前引擎：开源 ZCode（未配置 CLI 路径）"
    else:
        engine_label = "当前引擎：本地演示（10 角色专家引擎）"
    return {
        "current_backend": backend,
        "env_backend": os.environ.get("KAOYAN_AGENT_BACKEND", "demo") or "demo",
        "engine_label": engine_label,
        "adapters": [
            {"id": "demo", "label": "本地演示（10 角色专家）", "configured": True},
            {"id": "llm", "label": f"大模型直连（{llm_cfg['model']}）", "configured": llm_ready},
            {"id": "zcode", "label": "开源 ZCode", "configured": bool(zcode_ready),
             "env": {"ZCODE_CLI_CMD": bool(env_cli), "ZCODE_CJS_PATH": bool(env_cjs)}},
        ],
        "roles": [{"id": k, "label": v} for k, v in ROLE_LABELS.items()],
        "multi_agent_roles": list_role_specs_payload(),
        "blind_presets": [
            {"id": k, "label": v.get("label", k),
             "exclude_categories": v.get("exclude_categories", []),
             "include_trial": v.get("include_trial", True)}
            for k, v in pack.get("blind_presets", {}).items()
        ],
        "mcp_server": {
            "path": "backend/mcp_server/kaoyan_mcp.py",
            "exists": (Path(__file__).resolve().parent / "mcp_server" / "kaoyan_mcp.py").is_file(),
            "tools": ["kaoyan_consult_kb", "kaoyan_read_kb", "kaoyan_get_student_twin", "kaoyan_stage_evolution"],
        },
        "plugin": {
            "path": "zcode-plugin",
            "exists": (PLUGIN_DIR / ".zcode-plugin" / "plugin.json").is_file(),
            "skills": ["kaoyan-tutor-protocol"],
        },
    }


@app.get("/api/agent/status")
def agent_status():
    return _agent_status_payload()


@app.get("/api/agent/sessions")
def agent_list_sessions(request: Request, user_id: str | None = Query(default=None)):
    uid = _header_uid(request, user_id)
    root = _ensure_ready()
    return {"ok": True, "sessions": list_sessions(root, uid)}


@app.get("/api/agent/sessions/{session_id}/messages")
def agent_session_messages(session_id: str, request: Request, user_id: str | None = Query(default=None)):
    uid = _header_uid(request, user_id)
    root = _ensure_ready()
    data = get_session_messages(root, session_id, uid)
    if data is None:
        return _api_error(404, "SESSION_NOT_FOUND", "会话不存在或无权访问", session_id=session_id)
    return {"ok": True, **data}


@app.delete("/api/agent/sessions/{session_id}")
def agent_delete_session(session_id: str, request: Request, user_id: str | None = Query(default=None)):
    uid = _header_uid(request, user_id)
    root = _ensure_ready()
    if not delete_session(root, session_id, uid):
        return _api_error(404, "SESSION_NOT_FOUND", "会话不存在或无权访问", session_id=session_id)
    return {"ok": True, "deleted_session_id": session_id}


@app.post("/api/agent/stream")
async def agent_stream(request: Request, payload: dict = Body(default={})):
    query = str(payload.get("query") or "").strip()
    if not query:
        query = "请结合我的薄弱点做一次简洁梳理并给出一道最小验证题"
    uid = _header_uid(request, payload.get("user_id"))
    req = AgentTurnRequest.from_dict({**payload, "query": query, "user_id": uid})
    root = _ensure_ready()
    requested_session_id = payload.get("session_id") or req.session_id
    try:
        active_session = ensure_session(
            root, req.user_id, session_id=requested_session_id,
            role=req.role, subject_domain=req.subject_domain, title=query[:28],
        )
    except PermissionError:
        return _api_error(
            403, "SESSION_OWNERSHIP_MISMATCH", "无权访问该会话",
            session_id=requested_session_id,
        )
    history_window = load_history_window(
        root, active_session["session_id"], req.user_id,
        blind_preset=req.blind_preset, max_messages=8, max_chars=4000,
    )
    req.session_id = active_session["session_id"]
    req.history = history_window
    packet = compile_context(
        req.user_id, req.role, req.subject_domain, req.query,
        target_node_id=req.target_node_id, blind_preset=req.blind_preset,
        max_chars=req.max_chars,
    )
    gateway = create_gateway()
    gateway_req = req
    if gateway.backend_name == "zcode":
        zcode_resume = (
            str(requested_session_id)
            if requested_session_id and not str(requested_session_id).startswith("sess_")
            else None
        )
        gateway_req = AgentTurnRequest(**{**req.to_dict(), "session_id": zcode_resume})

    async def event_gen():
        run_id = ""
        session_id = ""
        trace_id = ""
        status = "ok"
        proposal_items: list[dict] = []
        assistant_parts: list[str] = []
        event_count = 0
        async for ev in gateway.stream_turn(gateway_req, packet):
            event_count += 1
            if ev.type == "meta":
                run_id = run_id or str(ev.data.get("run_id") or "")
                upstream_sid = str(ev.data.get("session_id") or "")
                if upstream_sid and upstream_sid != active_session["session_id"]:
                    ev.data.setdefault("zcode_session_id", upstream_sid)
                ev.data["session_id"] = active_session["session_id"]
                ev.data["history_turns"] = len(history_window)
            if ev.type in ("done",) and not run_id:
                run_id = run_id or str(ev.data.get("run_id") or "")
            if ev.type == "text_delta":
                assistant_parts.append(str(ev.data.get("text") or ""))
            elif ev.type == "latex_block":
                latex = str(ev.data.get("latex") or "").strip()
                if latex:
                    assistant_parts.append(f"\n$$\n{latex}\n$$\n")
            if ev.data.get("zcode_session_id"):
                session_id = session_id or str(ev.data["zcode_session_id"])
            elif ev.data.get("session_id"):
                session_id = session_id or str(ev.data["session_id"])
            if ev.data.get("trace_id"):
                trace_id = trace_id or str(ev.data["trace_id"])
            if ev.type == "error":
                status = "error"
            if ev.type == "writeback_proposal":
                proposal_items = list(ev.data.get("items") or [])
            yield f"data: {json.dumps(ev.to_dict(), ensure_ascii=False)}\n\n"
            await asyncio.sleep(0)

        assistant_reply = "".join(assistant_parts).strip()
        if status == "ok" and assistant_reply:
            try:
                append_message(
                    root, active_session["session_id"], req.user_id,
                    "user", req.query, blind_preset=req.blind_preset,
                )
                append_message(
                    root, active_session["session_id"], req.user_id,
                    "assistant", assistant_reply, blind_preset=req.blind_preset,
                )
            except Exception:
                pass

        session_id = session_id or active_session["session_id"]
        run_id = run_id or ("run_" + uuid.uuid4().hex[:10])
        staged_results = []
        facade = _facade(req.user_id)
        for item in proposal_items:
            payload_item = item.get("payload") if isinstance(item, dict) else None
            if not isinstance(payload_item, dict):
                continue
            target_status = str(item.get("target_status") or "trial")
            if target_status not in WRITABLE_STATUSES:
                continue
            p = dict(payload_item)
            p["status"] = target_status
            try:
                staged = facade.stage_personal_evolution(p, submitter=f"agent:{req.role}", channel="api")
                staged_results.append({"title": item.get("title", ""), "result": staged.get("evolution_action"),
                                       "entry_id": staged.get("entry_id"), "gap_id": staged.get("gap_id")})
            except UKBWriteError as exc:
                staged_results.append({"title": item.get("title", ""), "error": exc.code})
        try:
            con = _conn()
            try:
                con.execute(
                    """INSERT OR REPLACE INTO agent_runs_and_staging(run_id,user_id,agent_role,adapter_backend,
                           zcode_session_id,zcode_trace_id,compiled_context_hash,blind_preset,
                           evolution_candidates_json,status,created_at)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                    (run_id, req.user_id, req.role, gateway.backend_name, session_id, trace_id,
                     packet.context_hash, req.blind_preset,
                     json.dumps({"proposal": proposal_items, "staged": staged_results}, ensure_ascii=False),
                     status, now_iso()),
                )
                con.commit()
            finally:
                con.close()
        except Exception:
            pass

    return StreamingResponse(
        event_gen(), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"},
    )


# --------------------------------------------------------------------- 知识库中心
KB_MANUAL_TYPES = ("lesson", "procedure", "definition", "correction", "rule", "template")
KB_TYPE_CATEGORY = {
    "rule": "rules", "lesson": "memory", "correction": "memory",
    "procedure": "syllabus", "definition": "syllabus", "template": "templates",
    "document": "references",
}
KB_TYPE_PILLAR = {
    "rule": "insight", "lesson": "insight", "procedure": "method",
    "template": "method", "definition": "method", "correction": "pitfall",
    "document": "method",
}


def _normalize_kb_tags(raw_tags) -> tuple[list[dict], set[tuple[str, str]]]:
    out: list[dict] = []
    seen: set[tuple[str, str]] = set()
    if isinstance(raw_tags, str):
        raw_tags = [raw_tags]
    for item in raw_tags or []:
        if isinstance(item, str):
            if ":" in item:
                facet, slug = item.split(":", 1)
            else:
                facet, slug = "topic", item
        elif isinstance(item, dict):
            facet = str(item.get("facet") or item.get("facet_id") or "topic")
            slug = str(item.get("tag") or item.get("slug") or "")
        else:
            continue
        facet, slug = facet.strip(), slug.strip()
        if not facet or not slug:
            continue
        key = (facet, slug)
        if key in seen:
            continue
        seen.add(key)
        out.append({"facet": facet, "tag": slug})
    return out, seen


@app.get("/api/kb/overview")
def kb_overview(request: Request, user_id: str | None = Query(default=None)):
    return _facade(_header_uid(request, user_id)).get_overview()


@app.get("/api/kb/entries")
def kb_entries(
    request: Request,
    scope: str = "all",
    category: str = "",
    domain: str = "",
    status: str = "",
    query: str = "",
    blind_preset: str = "normal_study",
    exam_cycle: int | None = None,
    limit: int = 100,
    user_id: str | None = Query(default=None),
):
    facade = _facade(_header_uid(request, user_id))
    entries = facade.list_entries(
        scope=scope, category=category, domain=domain, status=status,
        query=query, exam_cycle=exam_cycle, blind_preset=blind_preset, limit=limit,
    )
    guard = facade.guard.effective(blind_preset)
    return {
        "ok": True,
        "entries": entries,
        "items": entries,
        "total": len(entries),
        "blind_preset": guard["preset"],
        "excluded_categories": sorted(guard["excluded_categories"]),
        "filters": {
            "scope": scope, "category": category, "domain": domain,
            "status": status, "query": query, "exam_cycle": exam_cycle,
        },
    }


@app.get("/api/kb/entries/{entry_id}")
def kb_entry_detail(
    entry_id: str,
    request: Request,
    blind_preset: str = "normal_study",
    scope: str = Query(default="auto"),
    user_id: str | None = Query(default=None),
):
    facade = _facade(_header_uid(request, user_id))
    res = facade.read_entry(entry_id, blind_preset=blind_preset, scope=scope)
    err = res.get("error") if isinstance(res, dict) else None
    if err == "OUT_OF_BLIND_SCOPE":
        return _api_error(
            403, "OUT_OF_BLIND_SCOPE", res.get("message", "该知识大类在当前双盲模式下不可见"),
            entry_id=entry_id, excluded_categories=res.get("excluded_categories", []),
        )
    if err in ("ENTRY_NOT_FOUND", "ENTRY_NOT_VISIBLE"):
        return _api_error(404, err, "条目不存在或当前不可见", entry_id=entry_id)
    if err == "EXAM_CYCLE_EXPIRED":
        return _api_error(
            404, err, "条目已超出当前考季范围", entry_id=entry_id,
            exam_cycle=res.get("exam_cycle"), current_exam_cycle=res.get("current_exam_cycle"),
        )
    out = dict(res)
    out.setdefault("ok", True)
    return out


@app.post("/api/kb/entries")
def kb_create_entry(request: Request, payload: dict = Body(default={})):
    if not isinstance(payload, dict):
        return _api_error(400, "PAYLOAD_INVALID", "payload must be an object")
    uid = _header_uid(request, payload.get("user_id"))
    explicit_status = payload.get("status")
    if explicit_status not in (None, ""):
        st = str(explicit_status).strip()
        if st not in WRITABLE_STATUSES:
            return _api_error(
                400, "INVALID_STATUS",
                f"自动写入仅允许 trial/candidate/quarantined，禁止直接写入 {st!r}",
            )
    type_id = str(payload.get("type_id") or payload.get("type") or "").strip()
    if type_id not in KB_MANUAL_TYPES:
        return _api_error(400, "TYPE_INVALID", f"type_id must be one of {list(KB_MANUAL_TYPES)}")
    title = str(payload.get("title") or "").strip()
    if not title:
        return _api_error(400, "FIELD_MISSING", "title is required")
    raw_fields = payload.get("fields")
    if raw_fields is not None and not isinstance(raw_fields, dict):
        return _api_error(400, "FIELD_INVALID", "fields must be an object")
    fields = dict(raw_fields or {})
    if not fields:
        fallback_key = {
            "rule": "statement", "procedure": "goal", "definition": "definition",
            "lesson": "fix", "correction": "right", "template": "content",
        }.get(type_id, "summary")
        fields = {fallback_key: str(payload.get(fallback_key) or title)}
    tags, tag_seen = _normalize_kb_tags(payload.get("tags"))
    domain = str(payload.get("domain") or "").strip()
    if not domain:
        for facet, slug in tag_seen:
            if facet == "domain":
                domain = slug
                break
    if not domain:
        domain = "math2"
    category = str(payload.get("category") or KB_TYPE_CATEGORY.get(type_id, "references")).strip().lower()
    pillar = str(payload.get("pillar") or KB_TYPE_PILLAR.get(type_id, "insight")).strip()
    if pillar not in ("method", "insight", "pitfall"):
        pillar = "insight"
    if ("category", category) not in tag_seen:
        tags.append({"facet": "category", "tag": category})
        tag_seen.add(("category", category))
    if ("domain", domain) not in tag_seen:
        tags.append({"facet": "domain", "tag": domain})
        tag_seen.add(("domain", domain))
    topic_tag = str(payload.get("topic") or "").strip()
    if topic_tag and ("topic", topic_tag) not in tag_seen:
        tags.append({"facet": "topic", "tag": topic_tag})
    entry_payload = {
        "type_id": type_id,
        "title": title,
        "fields": fields,
        "tags": tags,
    }
    if isinstance(payload.get("conditions"), list):
        entry_payload["conditions"] = payload["conditions"]
    if isinstance(payload.get("sources"), list):
        entry_payload["sources"] = payload["sources"]
    if isinstance(payload.get("relations"), list):
        entry_payload["relations"] = payload["relations"]
    evo_payload = {
        "domain": domain,
        "pillar": pillar,
        "topic_slug": str(payload.get("topic_slug") or G.slugify(title)),
        "cognitive_gain": str(payload.get("cognitive_gain") or "new_method_or_insight"),
        "status": "trial",
        "entry_payload": entry_payload,
    }
    if payload.get("mechanism_anchor"):
        evo_payload["mechanism_anchor"] = str(payload["mechanism_anchor"])
    if payload.get("task_ref"):
        evo_payload["task_ref"] = str(payload["task_ref"])
    facade = _facade(uid)
    try:
        res = facade.stage_personal_evolution(evo_payload, submitter=f"user:{uid}", channel="api")
    except UKBWriteError as exc:
        return _api_error(400, exc.code, str(exc))
    entry_id = res.get("entry_id")
    entry = facade.read_entry(entry_id, scope="personal") if entry_id else None
    return {
        "ok": True,
        "entry_id": entry_id,
        "status": res.get("status") or "trial",
        "evolution_action": res.get("evolution_action"),
        "entry": entry,
        "result": res,
    }


def _split_compiled_sections(content_text: str) -> list[dict]:
    text = (content_text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return []
    lines = text.split("\n")
    heading_re = re.compile(r"^\s{0,3}(#{1,4})\s+(.+?)\s*#*\s*$")
    sections: list[dict] = []
    current_title: str | None = None
    buffer: list[str] = []

    def _flush():
        nonlocal current_title, buffer
        body = "\n".join(buffer).strip()
        if current_title is not None or body:
            sections.append({"title": (current_title or "正文").strip(), "content": body})
        current_title = None
        buffer = []

    for line in lines:
        m = heading_re.match(line)
        if m:
            if current_title is not None or any(x.strip() for x in buffer):
                _flush()
            current_title = m.group(2).strip()
        else:
            buffer.append(line)
    _flush()
    if len(sections) <= 1:
        blocks = [b.strip() for b in re.split(r"\n\s*\n+", text) if b.strip()]
        if len(blocks) > 1:
            sections = []
            for idx, block in enumerate(blocks):
                first = block.splitlines()[0].strip()
                title = first[:40] if len(first) <= 40 else f"第 {idx + 1} 节"
                sections.append({"title": title or f"第 {idx + 1} 节", "content": block})
    if not sections:
        sections = [{"title": "正文", "content": text}]
    return sections[:24]


@app.post("/api/kb/compile-doc")
def kb_compile_doc(request: Request, payload: dict = Body(default={})):
    if not isinstance(payload, dict):
        return _api_error(400, "PAYLOAD_INVALID", "payload must be an object")
    uid = _header_uid(request, payload.get("user_id"))
    filename = str(payload.get("filename") or "").strip()
    content_text = str(payload.get("content_text") or "").strip()
    if not filename:
        return _api_error(400, "FIELD_MISSING", "filename is required")
    if not content_text:
        return _api_error(400, "FIELD_MISSING", "content_text is required")
    subject_domain = str(payload.get("subject_domain") or payload.get("domain") or "major_408").strip()
    extract_mode = str(payload.get("extract_mode") or "text").strip() or "text"
    sections = _split_compiled_sections(content_text)
    compiled_count = len(sections)
    skeleton = [
        {
            "node_id": f"doc_{idx + 1:02d}",
            "title": sec["title"],
            "excerpt": sec["content"][:280],
        }
        for idx, sec in enumerate(sections)
    ]
    summary = (
        f"{filename} 已按 {extract_mode} 方式编译为 {compiled_count} 个章节知识节点："
        + "、".join(sec["title"] for sec in sections[:8])
    )
    fields = {
        "summary": summary,
        "source_file": filename,
        "extract_mode": extract_mode,
        "compiled_nodes": compiled_count,
        "sections": skeleton,
    }
    tags = [
        {"facet": "category", "tag": "references"},
        {"facet": "domain", "tag": subject_domain},
        {"facet": "topic", "tag": G.slugify(filename)},
    ]
    evo_payload = {
        "domain": subject_domain,
        "pillar": "insight",
        "topic_slug": G.slugify(f"{filename}-{uuid.uuid4().hex[:4]}"),
        "cognitive_gain": "new_method_or_insight",
        "status": "trial",
        "entry_payload": {
            "type_id": "document",
            "title": f"{filename} 编译知识卡",
            "fields": fields,
            "tags": tags,
        },
    }
    facade = _facade(uid)
    try:
        res = facade.stage_personal_evolution(evo_payload, submitter=f"user:{uid}", channel="api")
    except UKBWriteError as exc:
        return _api_error(400, exc.code, str(exc))
    entry_id = res.get("entry_id")
    import_id = "imp_" + uuid.uuid4().hex[:10]
    created_at = now_iso()
    con = _conn()
    try:
        con.execute(
            """INSERT INTO major_doc_imports(id,user_id,filename,extract_mode,status,
                   compiled_nodes_count,personal_ukb_entry_id,created_at)
               VALUES (?,?,?,?,?,?,?,?)""",
            (import_id, uid, filename, extract_mode, "ready", compiled_count, entry_id, created_at),
        )
        con.commit()
    finally:
        con.close()
    entry = facade.read_entry(entry_id, scope="personal") if entry_id else None
    return {
        "ok": True,
        "import_id": import_id,
        "entry_id": entry_id,
        "status": "ready",
        "filename": filename,
        "extract_mode": extract_mode,
        "compiled_nodes_count": compiled_count,
        "compiled_nodes": compiled_count,
        "sections": skeleton,
        "entry": entry,
        "result": res,
    }


def _living_graph_payload(user_id: str) -> dict:
    facade = _facade(user_id)
    con = open_ukb(facade.personal_db, readonly=True)
    try:
        topic_states = []
        for r in con.execute(
            """SELECT ts.*, er.title, e.status, e.type_id
               FROM ukb_topic_state ts
               LEFT JOIN entry e ON e.entry_id=ts.entry_id
               LEFT JOIN entry_revision er ON er.rev_id=e.head_rev
               ORDER BY CASE ts.pillar WHEN 'insight' THEN 0 WHEN 'method' THEN 1 ELSE 2 END,
                        ts.updated_at DESC, ts.entry_id"""
        ).fetchall():
            verified = _parse_json(r["verified_tasks_json"], [])
            topic_states.append({
                "entry_id": r["entry_id"], "topic_slug": r["topic_slug"],
                "domain": r["domain"], "pillar": r["pillar"],
                "mechanism_anchor": r["mechanism_anchor"],
                "title": r["title"] or "", "status": r["status"] or "",
                "type_id": r["type_id"] or "",
                "verified_tasks_count": len(verified) if isinstance(verified, list) else 0,
                "helped_count": r["helped_count"],
                "boundary_miss_count": r["boundary_miss_count"],
                "needs_boundary_split": bool(r["needs_boundary_split"]),
                "updated_at": r["updated_at"],
            })
        bridges = []
        for b in con.execute("SELECT * FROM ukb_bridge ORDER BY mechanism_anchor").fetchall():
            bindings = []
            for bb in con.execute(
                """SELECT spoke_domain, ref_id, spoke_kind, pillar, title, summary_hint, locator
                   FROM ukb_bridge_binding WHERE bridge_id=? ORDER BY spoke_domain, ref_id""",
                (b["bridge_id"],),
            ).fetchall():
                binding = dict(bb)
                bindings.append(binding)
            role_slots = _parse_json(b["role_slots_json"], {})
            domains = _parse_json(b["domains_json"], [])
            bridges.append({
                "bridge_id": b["bridge_id"], "substrate": b["substrate"],
                "mechanism_anchor": b["mechanism_anchor"], "title": b["title"],
                "abstract_principle": b["abstract_principle"],
                "role_slots": role_slots,
                "invariant_or_recipe": b["invariant_or_recipe"],
                "disqualifier": b["disqualifier"], "status": b["status"],
                "domains": domains, "bindings": bindings,
                "updated_at": b["updated_at"],
            })
        pillar_counts = {"insight": 0, "method": 0, "pitfall": 0}
        for ts in topic_states:
            if ts["pillar"] in pillar_counts:
                pillar_counts[ts["pillar"]] += 1
    finally:
        con.close()
    gaps = G.list_gaps(facade.personal_db)
    open_gaps = [g for g in gaps if g["status"] in ("open", "partial")]
    resolved_gaps = [g for g in gaps if g["status"] == "resolved"]
    return {
        "ok": True,
        "user_id": user_id,
        "topic_states": topic_states,
        "pillars": pillar_counts,
        "gaps": {
            "open": open_gaps,
            "resolved": resolved_gaps,
            "open_count": len(open_gaps),
            "resolved_count": len(resolved_gaps),
        },
        "open_gaps": open_gaps,
        "resolved_gaps": resolved_gaps,
        "bridges": bridges,
        "bridge_counts": {
            "active": len([b for b in bridges if b["status"] == "active"]),
            "candidate": len([b for b in bridges if b["status"] == "candidate"]),
        },
    }


@app.get("/api/kb/living-graph")
def kb_living_graph(request: Request, user_id: str | None = Query(default=None)):
    return _living_graph_payload(_header_uid(request, user_id))


@app.post("/api/kb/trials/{entry_id}/validate")
def kb_validate_trial(entry_id: str, request: Request, payload: dict = Body(default={})):
    if not isinstance(payload, dict):
        return _api_error(400, "PAYLOAD_INVALID", "payload must be an object")
    uid = _header_uid(request, payload.get("user_id"))
    round_ref = str(payload.get("round_ref") or payload.get("round") or "").strip()
    if not round_ref:
        return _api_error(400, "FIELD_MISSING", "round_ref is required")
    outcome = str(payload.get("outcome") or "pass").strip().lower()
    if outcome not in ("pass", "fail"):
        return _api_error(400, "FIELD_ENUM", "outcome must be 'pass' or 'fail'")
    note = str(payload.get("note") or "")
    try:
        res = _facade(uid).validate_trial_round(
            entry_id, round_ref=round_ref, outcome=outcome, note=note,
        )
    except UKBWriteError as exc:
        status_code = 404 if exc.code == "ENTRY_NOT_FOUND" else 400
        return _api_error(status_code, exc.code, str(exc), entry_id=entry_id)
    return res


@app.post("/api/kb/context-preview")
def kb_context_preview(request: Request, payload: dict = Body(default={})):
    if not isinstance(payload, dict):
        return _api_error(400, "PAYLOAD_INVALID", "payload must be an object")
    uid = _header_uid(request, payload.get("user_id"))
    role = str(payload.get("agent_role") or payload.get("role") or "math_tutor")
    subject_domain = str(payload.get("subject_domain") or payload.get("domain") or "math2")
    query = str(payload.get("query") or "")
    target_node_id = payload.get("target_node_id") or None
    blind_preset = str(payload.get("blind_preset") or "normal_study")
    try:
        max_chars = int(payload.get("max_chars") or 12000)
    except (TypeError, ValueError):
        return _api_error(400, "FIELD_INVALID", "max_chars must be an integer")
    try:
        packet = compile_context(
            uid, role, subject_domain, query,
            target_node_id=target_node_id, blind_preset=blind_preset, max_chars=max_chars,
        )
    except Exception as exc:  # 防御性：参数异常统一返回 400
        return _api_error(400, "CONTEXT_COMPILE_FAILED", str(exc))
    out = packet.to_dict()
    out["ok"] = True
    out["slots"] = {
        "slot1": out.get("slot1_hard_constraints"),
        "slot2": out.get("slot2_target_knowledge"),
        "slot3": out.get("slot3_student_twin"),
        "slot4": out.get("slot4_drilldown_index"),
    }
    out["slots_summary"] = packet.slots_summary()
    return out


# --------------------------------------------------------------------- 全模块框架支撑 API
def _parsed_errors(con, user_id: str, subjects: tuple[str, ...]) -> list[dict]:
    out: list[dict] = []
    if not subjects:
        return out
    ph = ",".join("?" for _ in subjects)
    for r in con.execute(
        f"SELECT * FROM error_questions WHERE user_id=? AND subject IN ({ph}) ORDER BY created_at DESC",
        (user_id, *subjects),
    ).fetchall():
        e = dict(r)
        e["error_causes"] = _parse_json(e.pop("error_causes_json", "[]"), [])
        e["socratic_hints"] = _parse_json(e.pop("socratic_hints_json", "[]"), [])
        e["media_refs"] = _parse_json(e.pop("media_refs_json", "[]"), [])
        out.append(e)
    return out


def _parsed_submissions(con, user_id: str, subjects: tuple[str, ...]) -> list[dict]:
    out: list[dict] = []
    if not subjects:
        return out
    ph = ",".join("?" for _ in subjects)
    for r in con.execute(
        f"SELECT * FROM subjective_submissions WHERE user_id=? AND subject IN ({ph}) ORDER BY created_at DESC",
        (user_id, *subjects),
    ).fetchall():
        s = dict(r)
        s["rubric_breakdown"] = _parse_json(s.pop("rubric_breakdown_json", "[]"), [])
        s["media_refs"] = _parse_json(s.pop("media_refs_json", "[]"), [])
        out.append(s)
    return out


@app.post("/api/tasks")
def create_task(request: Request, payload: dict = Body(default={})):
    if not isinstance(payload, dict):
        return _api_error(400, "PAYLOAD_INVALID", "payload must be an object")
    uid = _header_uid(request, payload.get("user_id"))
    title = str(payload.get("title") or "").strip()
    if not title:
        return _api_error(400, "FIELD_MISSING", "title is required")
    slot_type = str(payload.get("slot_type") or "deep").strip()
    if slot_type not in ("deep", "fragment"):
        return _api_error(400, "FIELD_ENUM", "slot_type must be deep or fragment")
    priority = str(payload.get("priority_tier") or "common").strip()
    if priority not in ("core", "common", "minor"):
        return _api_error(400, "FIELD_ENUM", "priority_tier must be core/common/minor")
    try:
        est_minutes = int(payload.get("est_minutes") or 30)
    except (TypeError, ValueError):
        return _api_error(400, "FIELD_INVALID", "est_minutes must be an integer")
    if est_minutes <= 0:
        return _api_error(400, "FIELD_RANGE", "est_minutes must be > 0")
    task_date = str(payload.get("task_date") or _today()).strip()
    try:
        date.fromisoformat(task_date[:10])
    except ValueError:
        return _api_error(400, "FIELD_INVALID", "task_date must be YYYY-MM-DD")
    task_id = "task_" + uuid.uuid4().hex[:10]
    con = _conn()
    try:
        con.execute(
            """INSERT INTO daily_tasks(id,user_id,task_date,slot_type,period_label,subject,title,
                   node_id,est_minutes,status,priority_tier)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (
                task_id, uid, task_date[:10], slot_type,
                str(payload.get("period_label") or ""), str(payload.get("subject") or ""),
                title, payload.get("node_id") or None, est_minutes, "pending", priority,
            ),
        )
        con.commit()
        row = dict(con.execute("SELECT * FROM daily_tasks WHERE id=?", (task_id,)).fetchone())
    finally:
        con.close()
    row["done"] = row["status"] == "done"
    return {"ok": True, "task_id": task_id, "task": row}


@app.post("/api/english/reading/import")
def import_english_reading(request: Request, payload: dict = Body(default={})):
    if not isinstance(payload, dict):
        return _api_error(400, "PAYLOAD_INVALID", "payload must be an object")
    uid = _header_uid(request, payload.get("user_id"))
    title = str(payload.get("title") or "").strip()
    if not title:
        return _api_error(400, "FIELD_MISSING", "title is required")
    con = _conn()
    try:
        profile = _row_to_dict(con.execute(
            "SELECT eng_type FROM user_profiles WHERE user_id=?", (uid,)
        ).fetchone()) or {}
        eng_type = str(payload.get("eng_type") or profile.get("eng_type") or "eng2").strip()
        if eng_type not in ("eng1", "eng2"):
            return _api_error(400, "FIELD_ENUM", "eng_type must be eng1 or eng2")
        try:
            difficulty = int(payload.get("difficulty_stars") or 3)
        except (TypeError, ValueError):
            return _api_error(400, "FIELD_INVALID", "difficulty_stars must be an integer")
        if not 1 <= difficulty <= 5:
            return _api_error(400, "FIELD_RANGE", "difficulty_stars must be between 1 and 5")
        try:
            est_minutes = int(
                payload.get("est_minutes")
                or _effective_thresholds(uid).get("english_reading_pace_minutes", 20)
            )
        except (TypeError, ValueError):
            return _api_error(400, "FIELD_INVALID", "est_minutes must be an integer")
        rid = "read_" + uuid.uuid4().hex[:10]
        con.execute(
            """INSERT INTO english_reading_items(id,user_id,title,source_label,eng_type,
                   difficulty_stars,est_minutes,status,content_en,sentence_analysis_json,
                   logic_map_json,distractor_notes_json)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                rid, uid, title, str(payload.get("source_label") or "自导入"), eng_type,
                difficulty, max(1, est_minutes), "queued", str(payload.get("content_en") or ""),
                json.dumps(payload.get("sentence_analysis") or [], ensure_ascii=False),
                json.dumps(payload.get("logic_map") or [], ensure_ascii=False),
                json.dumps(payload.get("distractor_notes") or [], ensure_ascii=False),
            ),
        )
        con.commit()
        row = dict(con.execute("SELECT * FROM english_reading_items WHERE id=?", (rid,)).fetchone())
        row["sentence_analysis"] = _parse_json(row.pop("sentence_analysis_json", "[]"), [])
        row["logic_map"] = _parse_json(row.pop("logic_map_json", "[]"), [])
        row["distractor_notes"] = _parse_json(row.pop("distractor_notes_json", "[]"), [])
    finally:
        con.close()
    return {"ok": True, "id": rid, "item": row, "reading_item": row}


SUBJECTIVE_RUBRIC_SLOTS = {
    "eng_trans": ([("词义准确", 5), ("主干切分", 5), ("语境通顺", 5)], "english_coach"),
    "eng_essay": ([("内容要点", 7), ("结构衔接", 6), ("语言准确", 7)], "grader"),
    "pol_essay": ([("原理定位", 15), ("材料结合", 20), ("逻辑表达", 15)], "politics_guard"),
    "major_essay": ([("采分点覆盖", 6), ("举例说明", 5), ("语言简洁", 4)], "major_ta"),
    "major_code": ([("算法正确性", 40), ("复杂度分析", 30), ("代码规范", 30)], "major_ta"),
}


@app.post("/api/subjective/submit")
def submit_subjective(request: Request, payload: dict = Body(default={})):
    if not isinstance(payload, dict):
        return _api_error(400, "PAYLOAD_INVALID", "payload must be an object")
    uid = _header_uid(request, payload.get("user_id"))
    subject = str(payload.get("subject") or "").strip()
    if subject not in SUBJECTIVE_RUBRIC_SLOTS:
        return _api_error(
            400, "FIELD_ENUM",
            f"subject must be one of {list(SUBJECTIVE_RUBRIC_SLOTS)}",
        )
    slots_def, reviewer_role = SUBJECTIVE_RUBRIC_SLOTS[subject]
    sid = "sub_" + uuid.uuid4().hex[:10]
    created_at = now_iso()
    prompt_title = str(payload.get("prompt_title") or "")
    user_input = str(payload.get("user_input") or "")
    media_refs = payload.get("media_refs") if isinstance(payload.get("media_refs"), list) else []
    auto_grade = bool(payload.get("auto_grade", False))
    est_score = 0.0
    status_label = "submitted"
    if auto_grade and user_input.strip():
        graded = grade_subjective_text(subject, user_input, prompt_title)
        slots = graded["rubric_breakdown"]
        est_score = float(graded["estimated_score"])
        feedback = str(graded["annotated_feedback_md"])
        status_label = "graded"
    else:
        slots = [
            {
                "point": point, "max": max_score, "score": None,
                "status": "pending_review", "reviewer_role": reviewer_role,
                "reviewer_label": ROLE_LABELS.get(reviewer_role, reviewer_role),
            }
            for point, max_score in slots_def
        ]
        feedback = f"作答已存档，等待{ROLE_LABELS.get(reviewer_role, '阅卷')}按采分槽位评阅。"
    con = _conn()
    try:
        con.execute(
            """INSERT INTO subjective_submissions(id,user_id,subject,prompt_title,user_input,
                   media_refs_json,estimated_score,rubric_breakdown_json,annotated_feedback_md,created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (
                sid, uid, subject, prompt_title, user_input,
                json.dumps(media_refs, ensure_ascii=False), est_score,
                json.dumps(slots, ensure_ascii=False), feedback, created_at,
            ),
        )
        con.commit()
        row = dict(con.execute("SELECT * FROM subjective_submissions WHERE id=?", (sid,)).fetchone())
    finally:
        con.close()
    row["rubric_breakdown"] = _parse_json(row.pop("rubric_breakdown_json", "[]"), [])
    row["media_refs"] = _parse_json(row.pop("media_refs_json", "[]"), [])
    return {
        "ok": True,
        "id": sid,
        "submission_id": sid,
        "subject": subject,
        "status": status_label,
        "reviewer_role": reviewer_role,
        "reviewer_role_label": ROLE_LABELS.get(reviewer_role, reviewer_role),
        "next_role": reviewer_role,
        "rubric_slots": slots,
        "rubric_breakdown": slots,
        "review_slots": slots,
        "estimated_score": est_score,
        "annotated_feedback_md": feedback,
        "submission": row,
    }


POL_FIVE_SUBJECTS = [
    ("mayuan", "马克思主义基本原理"),
    ("maozhongte", "毛泽东思想和中国特色社会主义理论体系概论"),
    ("shigang", "中国近现代史纲要"),
    ("sifa", "思想道德与法治"),
    ("shizheng", "当代世界经济与政治与时政"),
]


def _pol_subject_of(chapter: str) -> str:
    ch = chapter or ""
    if "马克思" in ch or "马原" in ch:
        return "mayuan"
    if "毛" in ch or "习" in ch or "中特" in ch:
        return "maozhongte"
    if "史" in ch or "近现代" in ch:
        return "shigang"
    if "思想道德" in ch or "法治" in ch or "法基" in ch:
        return "sifa"
    return "shizheng"


@app.get("/api/politics/workspace")
def politics_workspace(request: Request, user_id: str | None = Query(default=None)):
    user_id = _header_uid(request, user_id)
    con = _conn()
    try:
        profile = _row_to_dict(con.execute(
            "SELECT math_type, eng_type, major_code, exam_cycle FROM user_profiles WHERE user_id=?",
            (user_id,),
        ).fetchone()) or {}
        nodes = _node_workspace(con, user_id, "politics")
        today = _today()
        habits = []
        for r in con.execute(
            """SELECT h.id, h.subject, h.title, h.target_per_day,
                      COALESCE(c.completed, 0) AS completed,
                      COALESCE(c.rest_voucher_used, 0) AS rest_voucher_used, c.checkin_date
               FROM habit_definitions h
               LEFT JOIN habit_checkins c ON c.habit_id=h.id AND c.checkin_date=?
               WHERE h.user_id=? AND h.is_enabled=1 AND h.subject='政治' ORDER BY h.id""",
            (today, user_id),
        ).fetchall():
            item = dict(r)
            item["completed"] = bool(item["completed"])
            habits.append(item)
        errors = _parsed_errors(con, user_id, ("politics",))
        submissions = _parsed_submissions(con, user_id, ("pol_essay",))
        milestones = []
        for r in con.execute(
            """SELECT * FROM exam_affair_milestones WHERE exam_cycle=?
               ORDER BY event_date ASC""", (profile.get("exam_cycle", 2027),)
        ).fetchall():
            ms = dict(r)
            ms["checklist"] = _parse_json(ms.pop("checklist_json", "[]"), [])
            milestones.append(ms)
    finally:
        con.close()

    subject_nodes: dict[str, list[dict]] = {sid: [] for sid, _ in POL_FIVE_SUBJECTS}
    for node in nodes:
        sid = _pol_subject_of(node.get("chapter_title", ""))
        subject_nodes.setdefault(sid, []).append(node)
    five_subjects = []
    for sid, label in POL_FIVE_SUBJECTS:
        items = subject_nodes.get(sid, [])
        accs = [float(n.get("accuracy_rate") or 0) for n in items]
        five_subjects.append({
            "subject_id": sid, "label": label,
            "node_count": len(items),
            "mastered_count": len([n for n in items if n.get("state") == "mastered"]),
            "learning_count": len([n for n in items if n.get("state") == "learning"]),
            "degraded_count": len([n for n in items if n.get("state") == "degraded"]),
            "unseen_count": len([n for n in items if n.get("state") in ("unseen", None)]),
            "avg_accuracy": round(sum(accs) / len(accs), 3) if accs else 0,
            "nodes": [
                {
                    "node_id": n["node_id"], "chapter_title": n["chapter_title"],
                    "node_title": n["node_title"], "weight_stars": n["weight_stars"],
                    "state": n.get("state"), "accuracy_rate": n.get("accuracy_rate", 0),
                }
                for n in items
            ],
        })
    timeline = [
        {
            "node_id": n["node_id"], "chapter_title": n["chapter_title"],
            "node_title": n["node_title"], "weight_stars": n["weight_stars"],
            "state": n.get("state"), "accuracy_rate": n.get("accuracy_rate", 0),
            "feynman_best_score": n.get("feynman_best_score", 0),
        }
        for n in nodes if _pol_subject_of(n.get("chapter_title", "")) == "shigang"
    ]
    hat_cards = [n for n in nodes if n["node_id"] == "pol_hat"]
    red_black_cards = [
        {
            "node_id": n["node_id"], "title": n["node_title"],
            "chapter_title": n["chapter_title"],
            "kind": "red" if (float(n.get("accuracy_rate") or 0) >= 0.6 and n.get("state") != "unseen") else "black",
            "state": n.get("state"), "accuracy_rate": n.get("accuracy_rate", 0),
            "weight_stars": n["weight_stars"],
        }
        for n in nodes
    ]
    track_a = 0
    track_b = 0
    for e in errors:
        for cause in e.get("error_causes", []):
            if isinstance(cause, dict):
                if cause.get("track") == "A":
                    track_a += 1
                elif cause.get("track") == "B":
                    track_b += 1
    current_affairs = [
        {
            "exam_cycle": ms.get("exam_cycle"), "phase_name": ms.get("phase_name"),
            "event_date": ms.get("event_date"), "checklist": ms.get("checklist", []),
            "source_ref": ms.get("source_ref", ""),
            "mapped_node_ids": [n["node_id"] for n in nodes],
        }
        for ms in milestones
    ]
    recite_stages = [
        {
            "stage": "一阶·关键词提纲",
            "instruction": "只看题干写出原理定位词与 3 条采分关键词",
            "submission_ids": [s["id"] for s in submissions],
        },
        {
            "stage": "二阶·完整口述",
            "instruction": "合上材料，按原理与材料结合两层完整口述",
            "submission_ids": [s["id"] for s in submissions],
        },
        {
            "stage": "三阶·限时默写",
            "instruction": "8 分钟内默写采分点并对照批改反馈补漏",
            "submission_ids": [s["id"] for s in submissions],
        },
    ]
    return {
        "ok": True,
        "profile": profile,
        "nodes": nodes,
        "five_subjects": five_subjects,
        "timeline": timeline,
        "timeline_nodes": timeline,
        "hat_cards": hat_cards,
        "red_black_cards": red_black_cards,
        "habits": habits,
        "micro_habits": habits,
        "errors": errors,
        "track_counts": {"A": track_a, "B": track_b},
        "current_affairs": current_affairs,
        "affairs_mapping": current_affairs,
        "recite_essay": submissions,
        "recite_stages": recite_stages,
        "submissions": submissions,
    }


@app.get("/api/major/workspace")
def major_workspace(request: Request, user_id: str | None = Query(default=None)):
    user_id = _header_uid(request, user_id)
    con = _conn()
    try:
        profile = _row_to_dict(con.execute(
            "SELECT math_type, eng_type, major_code, is_cross_exam, exam_cycle FROM user_profiles WHERE user_id=?",
            (user_id,),
        ).fetchone()) or {}
        nodes = []
        for dom in ("major_408", "major_312", "major_333", "major_custom"):
            nodes.extend(_node_workspace(con, user_id, dom))
        imports = [dict(r) for r in con.execute(
            "SELECT * FROM major_doc_imports WHERE user_id=? ORDER BY created_at DESC", (user_id,)
        ).fetchall()]
        errors = _parsed_errors(con, user_id, ("major",))
        subs = _parsed_submissions(con, user_id, ("major_essay", "major_code"))
        freq_samples = []
        for r in con.execute(
            """SELECT n.node_id, n.domain, n.chapter_title, n.node_title, n.weight_stars,
                      n.exam_cycle, COALESCE(m.state, 'unseen') AS state,
                      COALESCE(m.accuracy_rate, 0) AS accuracy_rate
               FROM syllabus_nodes_index n
               LEFT JOIN user_node_mastery m ON m.node_id=n.node_id AND m.user_id=?
               WHERE n.domain LIKE 'major_%'
               ORDER BY n.weight_stars DESC, n.node_id""", (user_id,)
        ).fetchall():
            freq_samples.append(dict(r))
    finally:
        con.close()

    chapters_map: dict[str, list[dict]] = {}
    for node in nodes:
        chap = node.get("chapter_title") or "未分章"
        chapters_map.setdefault(chap, []).append(node)
    chapters = [
        {"chapter_title": title, "node_count": len(items), "nodes": items}
        for title, items in chapters_map.items()
    ]
    essay_subs = [s for s in subs if s["subject"] == "major_essay"]
    code_subs = [s for s in subs if s["subject"] == "major_code"]
    is_cross = bool(profile.get("is_cross_exam"))
    prerequisite_plan = []
    if is_cross:
        for node in sorted(nodes, key=lambda n: (-(n.get("weight_stars") or 0), n["node_id"])):
            state = node.get("state") or "unseen"
            prerequisite_plan.append({
                "node_id": node["node_id"], "chapter_title": node.get("chapter_title", ""),
                "node_title": node.get("node_title", ""),
                "weight_stars": node.get("weight_stars", 3), "state": state,
                "needs_makeup": state in ("unseen", "learning", "degraded"),
                "suggested_minutes": 60 if (node.get("weight_stars") or 3) >= 4 else 40,
                "accuracy_rate": node.get("accuracy_rate", 0),
            })
    modes = [
        {"mode_id": "major_408", "label": "408 计算机统考", "code": "408",
         "subjects": ["数据结构", "计算机组成原理", "操作系统", "计算机网络"]},
        {"mode_id": "major_312", "label": "312 心理学统考", "code": "312",
         "subjects": ["普通心理学", "发展与教育心理学", "实验心理学", "心理统计与测量"]},
        {"mode_id": "major_333", "label": "333 教育综合", "code": "333",
         "subjects": ["教育学原理", "中国教育史", "外国教育史", "教育心理学"]},
        {"mode_id": "major_custom", "label": "院校自命题", "code": "自命题",
         "subjects": ["按目标校招生目录与参考书单"]},
    ]
    return {
        "ok": True,
        "profile": profile,
        "major_code": profile.get("major_code", ""),
        "is_cross_exam": is_cross,
        "modes": modes,
        "mode_definitions": modes,
        "imports": imports,
        "compiled_docs": imports,
        "nodes": nodes,
        "chapters": chapters,
        "chapter_tree": chapters,
        "exam_frequency_samples": freq_samples,
        "frequency_samples": freq_samples,
        "errors": errors,
        "submissions": subs,
        "essay_submissions": essay_subs,
        "code_submissions": code_subs,
        "prerequisite_plan": prerequisite_plan,
        "cross_exam_support": {
            "is_cross_exam": is_cross,
            "plan": prerequisite_plan,
            "note": "跨考生按高权重章节优先补齐前置概念，已掌握节点自动跳过。"
                    if is_cross else "非跨考无需额外前置补课单。",
        },
    }


@app.get("/api/mockexam/workspace")
def mockexam_workspace(request: Request, user_id: str | None = Query(default=None)):
    user_id = _header_uid(request, user_id)
    thresholds = _effective_thresholds(user_id)
    con = _conn()
    try:
        profile = _row_to_dict(con.execute(
            "SELECT * FROM user_profiles WHERE user_id=?", (user_id,)
        ).fetchone()) or {}
        sessions = []
        for r in con.execute(
            "SELECT * FROM exam_sessions WHERE user_id=? ORDER BY created_at DESC", (user_id,)
        ).fetchall():
            s = dict(r)
            s["pacing_heatmap"] = _parse_json(s.pop("pacing_heatmap_json", "[]"), [])
            s["summary"] = _parse_json(s.pop("summary_json", "{}"), {})
            sessions.append(s)
        stage = con.execute(
            "SELECT * FROM study_stage_plans WHERE user_id=? AND is_active=1 LIMIT 1", (user_id,)
        ).fetchone()
        active_weights = {}
        if stage is not None:
            active_weights = _parse_json(dict(stage).get("subject_weights_json", "{}"), {})
    finally:
        con.close()

    mocks = [s for s in sessions if s["exam_kind"] in ("mock_single", "mock_full", "stage_gate")]
    latest_mock = next((s for s in mocks if s["exam_kind"] == "mock_full"), mocks[0] if mocks else None)
    presets = load_domain_pack().get("blind_presets", {})
    preset_list = [
        {"id": k, "label": v.get("label", k),
         "exclude_categories": v.get("exclude_categories", []),
         "include_trial": v.get("include_trial", True)}
        for k, v in presets.items()
    ]
    latest_preset = latest_mock["blind_preset"] if latest_mock else "normal_study"
    strict_count = len([s for s in mocks if s.get("blind_preset") == "mock_exam_strict"])
    total_alerts = sum(int(s.get("stoploss_alerts_count") or 0) for s in mocks)
    math_stop = thresholds.get("math_stoploss_minutes", {})
    pacing = latest_mock.get("pacing_heatmap", []) if latest_mock else []

    templates = {
        "single_subject": [
            {"subject": "数学", "duration_minutes": 180, "suggested_blocks": ["选择填空 60 分钟", "解答题 100 分钟", "检查 20 分钟"]},
            {"subject": "英语", "duration_minutes": 180, "suggested_blocks": ["阅读 70 分钟", "新题型与翻译 40 分钟", "作文 50 分钟", "检查 20 分钟"]},
            {"subject": "政治", "duration_minutes": 180, "suggested_blocks": ["选择题 50 分钟", "分析题 120 分钟", "检查 10 分钟"]},
            {"subject": "专业课", "duration_minutes": 180, "suggested_blocks": ["客观题 50 分钟", "主观题 110 分钟", "检查 20 分钟"]},
        ],
        "two_day_four": [
            {"day": 1, "slot": "上午", "subject": "政治", "duration_minutes": 180},
            {"day": 1, "slot": "下午", "subject": "英语", "duration_minutes": 180},
            {"day": 2, "slot": "上午", "subject": "数学", "duration_minutes": 180},
            {"day": 2, "slot": "下午", "subject": "专业课", "duration_minutes": 180},
        ],
    }

    target_date_raw = str(profile.get("target_date") or "")
    try:
        target_date = date.fromisoformat(target_date_raw[:10])
    except ValueError:
        target_date = date.today() + timedelta(days=30)
    days_to_exam = (target_date - date.today()).days
    focus_map = {
        "math": ("数学", "数学错题限时重做 30 分钟 + 公式与边界条件回顾"),
        "eng": ("英语", "阅读限时 1 篇 + 熟词僻义翻卡 15 分钟"),
        "pol": ("政治", "帽子题定位词 15 条 + 分析题提纲口述"),
        "major": ("专业课", "目标校真题 1 题 + 章节知识树快速过一遍"),
    }
    ordered_subjects = sorted(
        active_weights.items(), key=lambda kv: -float(kv[1] or 0)
    ) if active_weights else [("math", 40), ("eng", 25), ("major", 25), ("pol", 10)]
    sprint_14_days = []
    for i in range(14):
        d = target_date - timedelta(days=14 - i)
        left = (target_date - d).days
        checklist = []
        for subj_key, _w in ordered_subjects[:3]:
            if subj_key in focus_map:
                checklist.append(f"{focus_map[subj_key][0]}：{focus_map[subj_key][1]}")
        if left <= 3:
            checklist.append("核对准考证、证件与考场路线，23:00 前入睡")
        sprint_14_days.append({
            "day_index": i + 1, "date": d.isoformat(), "days_left": left,
            "focus": "考前收口与作息固定" if left <= 3 else "高频错题与整卷节奏",
            "checklist": checklist,
        })
    return {
        "ok": True,
        "profile": profile,
        "sessions": sessions,
        "mocks": mocks,
        "latest_mock": latest_mock,
        "templates": templates,
        "blind_status": {
            "latest_preset": latest_preset,
            "strict_session_count": strict_count,
            "total_mock_count": len(mocks),
            "presets": preset_list,
        },
        "blind_presets": preset_list,
        "stoploss": {
            "math_stoploss_minutes": math_stop,
            "english_reading_pace_minutes": thresholds.get("english_reading_pace_minutes", 20),
            "total_alerts": total_alerts,
        },
        "stoploss_minutes": math_stop,
        "reading_pace_minutes": thresholds.get("english_reading_pace_minutes", 20),
        "pacing_heatmap": pacing,
        "latest_pacing_heatmap": pacing,
        "days_to_exam": days_to_exam,
        "sprint_14_days": sprint_14_days,
        "sprint_checklist": sprint_14_days,
    }


@app.get("/api/reexam/workspace")
def reexam_workspace(request: Request, user_id: str | None = Query(default=None)):
    user_id = _header_uid(request, user_id)
    con = _conn()
    try:
        profile = _row_to_dict(con.execute(
            "SELECT * FROM user_profiles WHERE user_id=?", (user_id,)
        ).fetchone()) or {}
        snapshots = [dict(r) for r in con.execute(
            "SELECT * FROM growth_curve_snapshots WHERE user_id=? ORDER BY snapshot_date DESC",
            (user_id,),
        ).fetchall()]
        targets = [dict(r) for r in con.execute(
            """SELECT uts.tier, uts.target_score, uts.major_code, sc.school_code, sc.school_name
               FROM user_target_schools uts
               LEFT JOIN schools_catalog sc ON sc.school_code=uts.school_code
               WHERE uts.user_id=?
               ORDER BY CASE uts.tier WHEN 'reach' THEN 0 WHEN 'match' THEN 1 ELSE 2 END""",
            (user_id,),
        ).fetchall()]
        for t in targets:
            fact = con.execute(
                """SELECT ayf.exam_cycle, ayf.enroll_quota_excl_tui, ayf.score_line_total,
                          ayf.score_line_single_min, ayf.reexam_ratio, ayf.source_tier, ayf.source_ref
                   FROM admission_yearly_facts ayf
                   JOIN school_major_offerings smo ON smo.id=ayf.offering_id
                   WHERE smo.school_code=? ORDER BY ayf.exam_cycle DESC LIMIT 1""",
                (t["school_code"],),
            ).fetchone()
            t["admission_fact"] = dict(fact) if fact else None
        sessions = []
        for r in con.execute(
            "SELECT * FROM exam_sessions WHERE user_id=? ORDER BY created_at DESC", (user_id,)
        ).fetchall():
            s = dict(r)
            s["pacing_heatmap"] = _parse_json(s.pop("pacing_heatmap_json", "[]"), [])
            s["summary"] = _parse_json(s.pop("summary_json", "{}"), {})
            sessions.append(s)
        submissions = _parsed_submissions(con, user_id, ("major_code", "major_essay", "eng_essay"))
        major_subs = [s for s in submissions if s["subject"] in ("major_essay", "major_code")]
    finally:
        con.close()

    reexam_sessions = [s for s in sessions if s["exam_kind"] == "reexam_sim"]
    estimate_history = [
        {
            "snapshot_date": s["snapshot_date"],
            "total_score": s["total_pred_score"],
            "scores": {
                "math": s["math_score"], "eng": s["eng_score"],
                "pol": s["pol_score"], "major": s["major_score"],
            },
            "mastery_ratio": s["mastery_ratio"],
            "source": "生长曲线预测",
        }
        for s in snapshots
    ]
    latest_estimate = None
    if snapshots:
        latest = snapshots[0]
        total = latest["total_pred_score"]
        latest_estimate = {
            "snapshot_date": latest["snapshot_date"],
            "total": total,
            "bands": {
                "optimistic": round(total + 6, 1),
                "neutral": round(total, 1),
                "conservative": round(total - 8, 1),
            },
            "scores": {
                "math": latest["math_score"], "eng": latest["eng_score"],
                "pol": latest["pol_score"], "major": latest["major_score"],
            },
            "disclaimer": "估分为区间参考，最终以官方成绩与复试线为准。",
        }
    target_match = next((t for t in targets if t.get("tier") == "match"), targets[0] if targets else None)
    prefill_school = target_match.get("school_name", "") if target_match else ""
    prefill_major = profile.get("major_code", "")
    nickname = profile.get("nickname") or profile.get("display_name") or ""
    resume_template = {
        "title": "复试学术简历",
        "sections": [
            {"key": "basic_info", "title": "基本信息与报考意向",
             "guide": "一行写清姓名、本科专业、报考院校与专业代码",
             "prefill": f"{nickname} · 报考 {prefill_school}（{prefill_major}）".strip()},
            {"key": "education", "title": "教育背景",
             "guide": "列出本科院校、专业、核心课程与成绩排名",
             "prefill": "本科院校 / 专业 / 绩点与排名 / 与报考方向相关的核心课程"},
            {"key": "projects", "title": "科研与项目经历",
             "guide": "按情境—任务—行动—结果四句话描述一个最能代表你的项目",
             "prefill": f"项目经历（参考已提交代码/论述：{len(major_subs)} 条）"},
            {"key": "skills", "title": "专业能力与技能",
             "guide": "写与导师方向直接相关的工具、语言与实验能力",
             "prefill": "编程语言 / 专业工具 / 英语读写水平"},
            {"key": "motivation", "title": "报考动机与研究兴趣",
             "guide": "把本科经历与导师研究方向连成一条线，避免空泛表态",
             "prefill": "研究兴趣方向 / 为什么选择该院校与导师"},
        ],
    }
    interview_questions = []
    seen_q = set()
    for s in reexam_sessions:
        for q in s.get("summary", {}).get("questions", []) or []:
            if isinstance(q, str) and q not in seen_q:
                seen_q.add(q)
                interview_questions.append({
                    "id": f"seed_{len(interview_questions) + 1}",
                    "category": "复试压力问答", "question": q,
                    "source": f"模拟记录 {s['id']}",
                    "tips": "先给结论，再补一条项目或课程证据，控制在 90 秒内。",
                })
    framework_questions = [
        ("学术动机", "为什么报考本专业而不是直接工作？", "把兴趣来源、能力匹配与目标校方向连成一条线。"),
        ("专业基础", "讲一个你最熟悉的专业核心概念，并说明它在实际系统或研究中的应用。", "定义 → 适用条件 → 一个反例或不适用边界。"),
        ("项目追问", "你简历中的项目遇到的最大卡点是什么？如何定位并解决的？", "用断点诊断的结构说清现象、原因、验证与结果。"),
        ("研究方向", "最近读过哪篇论文或哪本专业书？它解决了什么问题？", "给出问题背景、方法、结论与你的一点评价。"),
        ("读研规划", "如果入学后发现研究方向与预期不同，你会怎么调整？", "展示可迁移能力与主动沟通，避免空泛承诺。"),
        ("抗压与节奏", "备考期间最严重的一次崩盘是什么？后来怎么恢复的？", "诚实描述触发点与可复用的复盘动作。"),
    ]
    for cat, q, tip in framework_questions:
        if q in seen_q:
            continue
        seen_q.add(q)
        interview_questions.append({
            "id": f"bank_{len(interview_questions) + 1}",
            "category": cat, "question": q, "source": "题库框架", "tips": tip,
        })
    oral_questions = [
        {"id": "oral_1", "category": "自我介绍", "question": "Please introduce yourself in about one minute.", "hint": "姓名专业 → 报考方向 → 一段代表经历 → 研究兴趣。"},
        {"id": "oral_2", "category": "报考动机", "question": "Why do you choose this university and this major?", "hint": "结合目标校方向与课程资源，避免只说学校名气。"},
        {"id": "oral_3", "category": "专业兴趣", "question": "What is the most interesting topic in your major?", "hint": "选一个具体概念，说明它为什么重要。"},
        {"id": "oral_4", "category": "项目经历", "question": "Could you describe a project you are proud of?", "hint": "背景 → 你的职责 → 关键动作 → 结果与复盘。"},
        {"id": "oral_5", "category": "读研规划", "question": "What do you plan to do during your graduate study?", "hint": "课程打底 → 方向阅读 → 参与项目 → 输出论文或系统。"},
        {"id": "oral_6", "category": "临场压力", "question": "What if your research direction changes after enrollment?", "hint": "先确认问题，再说明可迁移能力与主动沟通。"},
    ]
    etiquette_rules = [
        {"rule_id": "mail_subject", "title": "邮件主题", "detail": "写明“姓名+本科院校+报考专业+联系事由”，不要只写“老师您好”。"},
        {"rule_id": "attachment_name", "title": "附件命名", "detail": "统一命名为“姓名-报考专业-个人简历.pdf”，控制在 1 个简历附件内。"},
        {"rule_id": "send_window", "title": "发送时段", "detail": "工作日 09:00–11:30 或 14:30–17:30 发送，避免深夜与节假日。"},
        {"rule_id": "salutation", "title": "称呼与落款", "detail": "首行写明导师姓名与研究方向，结尾附手机号、邮箱与初试成绩单间。"},
        {"rule_id": "follow_up", "title": "跟进节奏", "detail": "未回复 5–7 个工作日后可简短跟进一次，不连续催促。"},
    ]
    adjustment_rules = [
        {"rule_id": "major_code", "title": "专业代码匹配", "detail": "调剂专业代码前两位或四位需符合目标校调剂公告范围，禁止跨门类硬填。", "field": "major_code", "hard": True},
        {"rule_id": "exam_subjects", "title": "初试科目匹配", "detail": "初试科目需与调入专业初试科目相同或相近，统考科目原则上须一致。", "field": "exam_subjects", "hard": True},
        {"rule_id": "zone_line", "title": "地区线与单科线", "detail": "总分与单科均须达到调入地区国家线及院校复试线要求。", "field": "score_line", "hard": True},
        {"rule_id": "degree_type", "title": "学位类型一致", "detail": "学术型与专业型一般不得逆向调剂，须核对招生简章说明。", "field": "degree_type", "hard": True},
        {"rule_id": "source_ref", "title": "出处可核验", "detail": "所有调剂条件以目标校研招网与调剂系统公告为准，并保留出处。", "field": "source_ref", "hard": True},
    ]
    baseline_facts = [
        {
            "school_name": t.get("school_name", ""), "tier": t.get("tier"),
            "major_code": t.get("major_code", ""), "target_score": t.get("target_score"),
            "latest_fact": t.get("admission_fact"),
        }
        for t in targets
    ]
    return {
        "ok": True,
        "profile": profile,
        "targets": targets,
        "sessions": sessions,
        "reexam_sessions": reexam_sessions,
        "submissions": submissions,
        "estimate_history": estimate_history,
        "history_estimates": estimate_history,
        "latest_estimate": latest_estimate,
        "resume_template": resume_template,
        "interview_questions": interview_questions,
        "pressure_questions": interview_questions,
        "oral_questions": oral_questions,
        "etiquette_rules": etiquette_rules,
        "adjustment_rules": adjustment_rules,
        "adjustment_self_check": {
            "fields": ["major_code", "exam_subjects", "zone", "score_line", "degree_type", "source_ref"],
            "rules": adjustment_rules,
            "baseline_facts": baseline_facts,
        },
        "baseline_facts": baseline_facts,
    }


@app.get("/api/admin/overview")
def admin_overview(request: Request, user_id: str | None = Query(default=None)):
    user_id = _header_uid(request, user_id)
    facade = _facade(user_id)
    pub = open_ukb(facade.public_db, readonly=True)
    try:
        state_counts = {}
        for r in pub.execute("SELECT state, COUNT(*) AS n FROM intake GROUP BY state").fetchall():
            state_counts[r["state"]] = int(r["n"])
        queue_rows = pub.execute(
            """SELECT intake_id, received_at, channel, submitter, mode, state,
                      target_entry_id, result_entry_id, raw_hash, context_json
               FROM intake WHERE state IN ('queued','changes_requested')
               ORDER BY received_at ASC LIMIT 50"""
        ).fetchall()
        intake_queue = []
        for r in queue_rows:
            item = dict(r)
            ctx = _parse_json(item.pop("context_json", "{}"), {})
            item["context"] = ctx
            intake_queue.append(item)
        recent_intake = [dict(r) for r in pub.execute(
            """SELECT intake_id, received_at, channel, submitter, mode, state,
                      target_entry_id, result_entry_id
               FROM intake ORDER BY received_at DESC LIMIT 10"""
        ).fetchall()]
    finally:
        pub.close()
    con = _conn()
    try:
        runs = []
        for r in con.execute(
            "SELECT * FROM agent_runs_and_staging ORDER BY created_at DESC LIMIT 20"
        ).fetchall():
            run = dict(r)
            run["evolution_candidates"] = _parse_json(run.pop("evolution_candidates_json", "[]"), [])
            runs.append(run)
    finally:
        con.close()
    role_slots = []
    for idx, (rid, label) in enumerate(ROLE_LABELS.items(), start=1):
        role_slots.append({
            "slot_index": idx, "slot_id": f"agent_slot_{idx:02d}",
            "role_id": rid, "label": label,
            "status": "reserved", "runtime": "zcode_multi_agent",
        })
    pack = load_domain_pack()
    presets = [
        {"id": k, "label": v.get("label", k),
         "exclude_categories": v.get("exclude_categories", []),
         "include_trial": v.get("include_trial", True)}
        for k, v in pack.get("blind_presets", {}).items()
    ]
    safety_guardrails = [
        {"rule_id": "secret_scan", "label": "密钥与凭证拦截", "status": "active",
         "scope": "写入前扫描 payload 中的密钥形态文本"},
        {"rule_id": "active_protect", "label": "生效条目保护", "status": "active",
         "scope": "active 条目修改必须进入 intake 待审队列"},
        {"rule_id": "blind_guard", "label": "双盲大类隔离", "status": "active",
         "scope": f"按 {len(presets)} 套预设屏蔽不可见大类"},
        {"rule_id": "source_trace", "label": "考情出处溯源", "status": "active",
         "scope": "招生事实必须携带非空 source_ref 与可信等级"},
        {"rule_id": "audit_chain", "label": "不可变审计链", "status": "active",
         "scope": "audit_log 追加写入并校验哈希链"},
    ]
    return {
        "ok": True,
        "public_intake_queue": intake_queue,
        "intake_queue": intake_queue,
        "intake_pending_count": len(intake_queue),
        "intake_state_counts": state_counts,
        "recent_intake": recent_intake,
        "agent_role_slots": role_slots,
        "role_slots": role_slots,
        "role_count": len(role_slots),
        "safety_guardrails": safety_guardrails,
        "guardrails": safety_guardrails,
        "blind_presets": presets,
        "recent_agent_runs": runs,
        "agent_runs": runs,
        "multi_agent_roles": list_role_specs_payload(),
        "engine_runtime": {
            "current_backend": normalize_backend_name(),
            "llm_configured": is_llm_configured(),
            "llm_model": resolve_llm_config()["model"],
        },
    }


app.include_router(v2_router)

# --------------------------------------------------------------------- 静态前端托管
if (FRONTEND_DIST / "index.html").is_file():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIST), html=True), name="frontend")
