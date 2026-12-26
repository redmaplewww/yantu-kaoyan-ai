"""研途 v2.0 全量十域闭环 FastAPI 路由模块（挂载于 backend/main.py）。"""
from __future__ import annotations

import copy
import json
import os
import re
import uuid
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response

from backend.agent_bridge.gateway import normalize_backend_name, set_backend_override
from backend.agent_bridge.llm_adapter import is_llm_configured, resolve_llm_config, set_runtime_llm_config
from backend.agent_bridge.roles import list_role_specs_payload
from backend.db.connection import connect
from backend.db.seed_demo import DEMO_USER_ID, ensure_data_initialized, seed_personal_ukb
from backend.kb.doc_ingestor import (
    detect_multibook_perspectives,
    extract_text_from_bytes,
    separate_stem_and_handwriting,
)
from backend.kb.domain_engines import (
    CALC_WARMUP_BANK,
    DEMO_SYLLABUS_2026,
    DEMO_SYLLABUS_2027,
    ENGLISH_MATERIALS_CATALOG,
    ENGLISH_READING_QUIZZES,
    EXTENDED_SCHOOLS_PRESET,
    MAJOR_TERM_CARDS,
    MATH_EXPLAIN_LIBRARY,
    MOCK_EXAM_PAPERS,
    POLITICS_MCQ_BANK,
    analyze_sentence_syntax,
    build_pressure_questions_50,
    check_adjustment_eligibility,
    compute_syllabus_diff,
    detect_fake_effort_and_score,
    diagnose_major_direction,
    eval_politics_recitation,
    evaluate_mock_interview,
    generate_english_self_intro,
    generate_outreach_email,
    generate_stubborn_word_story,
    grade_subjective_text,
    translate_jargon,
)
from backend.kb.export_center import render_error_paper, render_pocket_cards, render_resume_doc
from backend.settings import app_db_path, get_data_root, personal_ukb_db
from backend.ukb_core import growth as G
from backend.ukb_core.domain_pack import load_advisory_thresholds, now_iso, open_ukb
from backend.ukb_core.facade import KaoyanUkbFacade

router = APIRouter()


def _root() -> Path:
    root = get_data_root()
    if not app_db_path(root).is_file():
        ensure_data_initialized(root)
    return root


def _con():
    return connect(app_db_path(_root()))


def _uid(request: Request | None = None, payload: dict | None = None, explicit: str | None = None) -> str:
    if explicit and str(explicit).strip():
        return str(explicit).strip()
    if isinstance(payload, dict) and payload.get("user_id"):
        return str(payload["user_id"]).strip()
    if request is not None:
        hdr = request.headers.get("X-Kaoyan-User", "").strip()
        if hdr:
            return hdr
    return DEMO_USER_ID


def _user_dir(user_id: str) -> Path:
    p = _root() / "users" / user_id
    p.mkdir(parents=True, exist_ok=True)
    return p


def _read_json(path: Path, default: Any) -> Any:
    try:
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    return copy.deepcopy(default)


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp-{uuid.uuid4().hex[:6]}")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _facade(user_id: str) -> KaoyanUkbFacade:
    root = _root()
    con = _con()
    try:
        row = con.execute("SELECT exam_cycle FROM user_profiles WHERE user_id=?", (user_id,)).fetchone()
        cycle = int(row["exam_cycle"]) if row else 2027
    finally:
        con.close()
    return KaoyanUkbFacade(root, user_id, current_exam_cycle=cycle)


def _load_profile_ctx(user_id: str) -> dict[str, Any]:
    con = _con()
    try:
        row = con.execute(
            """SELECT p.*, u.username, u.display_name FROM user_profiles p
               JOIN users u ON u.user_id=p.user_id WHERE p.user_id=?""",
            (user_id,),
        ).fetchone()
        prof = dict(row) if row else {"user_id": user_id, "nickname": "考生", "major_code": "085404"}
        targets = [dict(r) for r in con.execute(
            """SELECT uts.*, sc.school_name FROM user_target_schools uts
               LEFT JOIN schools_catalog sc ON sc.school_code=uts.school_code
               WHERE uts.user_id=? ORDER BY CASE uts.tier WHEN 'reach' THEN 0 WHEN 'match' THEN 1 ELSE 2 END""",
            (user_id,),
        ).fetchall()]
    finally:
        con.close()
    ext = _read_json(_user_dir(user_id) / "profile_ext.json", {})
    if isinstance(ext, dict):
        prof.update({k: v for k, v in ext.items() if k not in ("booklist", "updated_at")})
    prof["target_schools"] = targets
    return prof


def _safe_split_sections(content_text: str) -> list[dict[str, str]]:
    text = (content_text or "").replace("\r\n", "\n").strip()
    if not text:
        return []
    blocks: list[dict[str, str]] = []
    cur_title: str | None = None
    buf: list[str] = []
    for line in text.splitlines():
        m = re.match(r"^\s{0,3}(#{1,4})\s+(.+?)\s*$", line)
        if m:
            if cur_title is not None or any(x.strip() for x in buf):
                blocks.append({"title": (cur_title or "导读").strip(), "content": "\n".join(buf).strip()})
            cur_title = m.group(2).strip()
            buf = []
        else:
            buf.append(line)
    if cur_title is not None or any(x.strip() for x in buf):
        blocks.append({"title": (cur_title or "正文").strip(), "content": "\n".join(buf).strip()})
    if len(blocks) <= 1:
        paras = [p.strip() for p in re.split(r"\n\s*\n+", text) if p.strip()]
        if len(paras) > 1:
            blocks = [{"title": p.splitlines()[0][:36], "content": p} for p in paras[:24]]
    return blocks[:24] or [{"title": "正文", "content": text}]


# ===================================================================== 1. 多 Agent 配置与动作芯片写回
@router.post("/api/agent/config")
def configure_agent_backend(payload: dict = Body(default={})):
    backend = str(payload.get("backend") or "").strip().lower()
    if backend and backend not in ("demo", "llm", "zcode", "auto", "env"):
        raise HTTPException(status_code=400, detail="backend must be demo/llm/zcode/auto/env")
    if backend == "env":
        set_backend_override(None)
    elif backend:
        set_backend_override(backend)
    if any(k in payload for k in ("base_url", "api_key", "model")):
        set_runtime_llm_config(
            base_url=payload.get("base_url"),
            api_key=payload.get("api_key"),
            model=payload.get("model"),
        )
    cfg = resolve_llm_config()
    return {
        "ok": True,
        "current_backend": normalize_backend_name(),
        "llm_configured": is_llm_configured(),
        "llm_model": cfg["model"],
        "llm_base_url": cfg["base_url"],
        "roles": list_role_specs_payload(),
    }


@router.post("/api/agent/action")
def execute_agent_action(request: Request, payload: dict = Body(default={})):
    uid = _uid(request, payload)
    action = str(payload.get("action") or "").strip()
    domain = str(payload.get("domain") or "math2").strip()
    title = str(payload.get("title") or "").strip()
    node_id = payload.get("node_id")
    if not action:
        raise HTTPException(status_code=400, detail="action required")

    today = date.today().isoformat()
    con = _con()
    try:
        if action == "mark_mastered":
            target_nid = node_id
            if not target_nid:
                row = con.execute(
                    "SELECT node_id FROM syllabus_nodes_index WHERE domain=? ORDER BY weight_stars DESC LIMIT 1",
                    (domain,),
                ).fetchone()
                target_nid = row["node_id"] if row else None
            if target_nid:
                con.execute(
                    """INSERT INTO user_node_mastery(user_id,node_id,state,fsrs_stability,fsrs_difficulty,due_at,accuracy_rate,feynman_best_score)
                       VALUES (?,?, 'mastered', 5.0, 4.0, ?, 0.9, 85.0)
                       ON CONFLICT(user_id, node_id) DO UPDATE SET state='mastered', accuracy_rate=MAX(accuracy_rate, 0.85)""",
                    (uid, target_nid, (date.today() + timedelta(days=7)).isoformat()),
                )
                con.commit()
            return {"ok": True, "action": action, "node_id": target_nid, "message": "已标记为掌握并安排 7 天后复习"}

        if action == "add_to_review":
            tid = "task_" + uuid.uuid4().hex[:10]
            task_title = title or f"{domain} 导师建议复习"
            con.execute(
                """INSERT INTO daily_tasks(id,user_id,task_date,slot_type,period_label,subject,title,node_id,est_minutes,status,priority_tier)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (tid, uid, today, "fragment", "复习巩固", domain, task_title, node_id, 20, "pending", "core"),
            )
            con.commit()
            return {"ok": True, "action": action, "task_id": tid, "message": f"已加入今日日程：{task_title}"}

        if action == "generate_l1_variant":
            err = con.execute(
                "SELECT * FROM error_questions WHERE user_id=? ORDER BY created_at DESC LIMIT 1",
                (uid,),
            ).fetchone()
            if err is None:
                return {"ok": True, "action": action, "message": "请先在错题本录入 1 道错题以生成关联变式"}
            did = "drill_" + uuid.uuid4().hex[:10]
            q_md = f"【L1 即时变式】针对「{err['stem_md'][:36]}」，保持解题骨架不变，替换关键系数后重写完整前提与步骤。"
            con.execute(
                """INSERT INTO variant_drills(drill_id,source_error_id,tier,question_md,answer_md,analysis_md,user_result)
                   VALUES (?,?,?,?,?,?,'')""",
                (did, err["error_id"], "L1_isomorphic", q_md, "先核验前提条件，再按同构步骤计算。", "由 AI 导师即时生成。"),
            )
            con.commit()
            return {"ok": True, "action": action, "drill_id": did, "question_md": q_md, "message": "已生成 1 道 L1 变式题并入错题池"}

        if action == "stage_gap":
            facade = _facade(uid)
            gtitle = title or f"{domain} 对话暴露待巩固盲区"
            res = facade.stage_gap({
                "domain": domain,
                "gap_kind": "blocker",
                "title": gtitle,
                "goal": f"消除盲区：{gtitle}",
                "missing_mechanism": str(payload.get("missing_mechanism") or "步骤前提核查待强化"),
                "topic_slug": gtitle,
            })
            return {"ok": True, "action": action, "gap_id": res.get("gap_id"), "message": f"已记入盲区：{gtitle}"}

        if action == "accept_proposal":
            facade = _facade(uid)
            gtitle = title or f"{domain} 候选经验沉淀"
            res = facade.stage_personal_evolution({
                "domain": domain,
                "pillar": "insight",
                "topic_slug": G.slugify(gtitle),
                "cognitive_gain": "new_method_or_insight",
                "status": "trial",
                "entry_payload": {
                    "type_id": "lesson",
                    "title": gtitle,
                    "fields": {"context": gtitle, "risk": "易在考场疏漏", "fix": str(payload.get("fix") or gtitle)},
                    "tags": [{"facet": "category", "tag": "memory"}, {"facet": "domain", "tag": domain}],
                },
            }, submitter=f"user:{uid}", channel="api")
            return {"ok": True, "action": action, "entry_id": res.get("entry_id"), "status": "trial",
                    "message": "已采纳并写入个人库试用队列（满 3 轮验证后转正式）"}
    finally:
        con.close()

    return {"ok": True, "action": action, "message": "动作已记录"}


# ===================================================================== 2. 多用户与游客隔离
@router.get("/api/auth/users")
def list_users():
    con = _con()
    try:
        rows = [dict(r) for r in con.execute(
            """SELECT u.user_id, u.username, u.display_name, u.role, p.nickname, p.math_type, p.eng_type, p.exam_cycle
               FROM users u LEFT JOIN user_profiles p ON p.user_id=u.user_id ORDER BY u.created_at"""
        ).fetchall()]
    finally:
        con.close()
    return {"ok": True, "users": rows}


def _create_isolated_user(username: str, display_name: str, *, account_mode: str = "local_user") -> dict[str, Any]:
    uid = ("u_guest_" if account_mode == "guest" else "u_") + uuid.uuid4().hex[:8]
    now = now_iso()
    con = _con()
    try:
        con.execute(
            "INSERT INTO users(user_id,username,display_name,role,created_at) VALUES (?,?,?,?,?)",
            (uid, username, display_name, "student", now),
        )
        con.execute(
            """INSERT INTO user_profiles(user_id,identity_type,math_type,eng_type,major_code,is_cross_exam,
                   target_date,daily_minutes,exam_cycle,nickname,anxiety_level)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (uid, "fresh", "math2", "eng2", "085404", 0, "2027-12-25", 480, 2027, display_name, 2),
        )
        con.execute(
            """INSERT INTO habit_definitions(id,user_id,subject,title,target_per_day,is_enabled)
               VALUES (?,?,?,?,1,1)""",
            (f"hab_{uid}_1", uid, "英语", "熟词僻义 20 词"),
        )
        con.execute(
            """INSERT INTO study_stage_plans(id,user_id,stage_name,subject_weights_json,pass_gate_score_hint,
                   status,is_active,start_date,end_date,note)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (f"sp_{uid}_1", uid, "foundation", json.dumps({"math": 40, "eng": 30, "major": 30}), 65,
             "active", 1, date.today().isoformat(), "2027-06-30", "基础入门阶段"),
        )
        con.commit()
    finally:
        con.close()
    seed_personal_ukb(personal_ukb_db(uid, _root()), uid)
    _write_json(_user_dir(uid) / "profile_ext.json", {"account_mode": account_mode, "updated_at": now})
    return {"ok": True, "user_id": uid, "username": username, "display_name": display_name, "account_mode": account_mode}


@router.post("/api/auth/register")
def register_local_user(payload: dict = Body(default={})):
    username = str(payload.get("username") or "").strip()
    display = str(payload.get("display_name") or username).strip()
    if not username:
        raise HTTPException(status_code=400, detail="username required")
    con = _con()
    try:
        exists = con.execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone()
        if exists:
            raise HTTPException(status_code=409, detail="USERNAME_EXISTS")
    finally:
        con.close()
    return _create_isolated_user(username, display, account_mode="local_user")


@router.post("/api/auth/guest")
def create_guest_user():
    tag = uuid.uuid4().hex[:6]
    return _create_isolated_user(f"guest_{tag}", f"游客-{tag}", account_mode="guest")


# ===================================================================== 3. 零依赖导出center & 多格式文档/OCR解析
@router.get("/api/export/error-paper")
def export_error_paper(
    request: Request,
    subject: str = Query(default="all"),
    include_answers: bool = Query(default=True),
    include_variants: bool = Query(default=True),
    format: str = Query(default="docx"),
    user_id: str | None = Query(default=None),
):
    uid = _uid(request, explicit=user_id)
    fmt = "html" if format.lower() == "html" else "docx"
    prof = _load_profile_ctx(uid)
    con = _con()
    try:
        if subject and subject != "all":
            rows = con.execute(
                "SELECT * FROM error_questions WHERE user_id=? AND subject=? ORDER BY created_at DESC",
                (uid, subject),
            ).fetchall()
        else:
            rows = con.execute(
                "SELECT * FROM error_questions WHERE user_id=? ORDER BY created_at DESC",
                (uid,),
            ).fetchall()
        errors: list[dict] = []
        for r in rows:
            e = dict(r)
            e["variants"] = [dict(v) for v in con.execute(
                "SELECT * FROM variant_drills WHERE source_error_id=? ORDER BY tier",
                (e["error_id"],),
            ).fetchall()]
            errors.append(e)
    finally:
        con.close()
    content, media_type, fname = render_error_paper(
        errors,
        nickname=str(prof.get("nickname") or prof.get("display_name") or "考生"),
        subject_label="全科" if subject == "all" else subject,
        include_answers=include_answers,
        include_variants=include_variants,
        fmt=fmt,
    )
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@router.get("/api/export/pocket-cards")
def export_pocket_cards(
    request: Request,
    format: str = Query(default="docx"),
    user_id: str | None = Query(default=None),
):
    uid = _uid(request, explicit=user_id)
    fmt = "html" if format.lower() == "html" else "docx"
    con = _con()
    try:
        vocab = [dict(r) for r in con.execute("SELECT * FROM vocab_words ORDER BY exam_freq_eng2 DESC LIMIT 16").fetchall()]
        math_nodes = [dict(r) for r in con.execute(
            "SELECT * FROM syllabus_nodes_index WHERE domain LIKE 'math%' ORDER BY weight_stars DESC LIMIT 12"
        ).fetchall()]
        pol_nodes = [dict(r) for r in con.execute(
            """SELECT n.*, COALESCE(m.accuracy_rate,0) AS accuracy_rate
               FROM syllabus_nodes_index n LEFT JOIN user_node_mastery m ON m.node_id=n.node_id AND m.user_id=?
               WHERE n.domain='politics' ORDER BY n.weight_stars DESC LIMIT 10""",
            (uid,),
        ).fetchall()]
    finally:
        con.close()
    content, media_type, fname = render_pocket_cards(vocab, math_nodes, pol_nodes, fmt=fmt)
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@router.get("/api/export/resume")
def export_resume_docx(
    request: Request,
    format: str = Query(default="docx"),
    user_id: str | None = Query(default=None),
):
    uid = _uid(request, explicit=user_id)
    fmt = "html" if format.lower() == "html" else "docx"
    resume = _read_json(_user_dir(uid) / "reexam_resume.json", None)
    if not resume:
        prof = _load_profile_ctx(uid)
        resume = {
            "title": "复试学术简历",
            "sections": [
                {"title": "基本信息", "content": f"{prof.get('nickname', '考生')} · 报考专业 {prof.get('major_code', '')}"},
                {"title": "教育背景", "content": f"{prof.get('undergrad_school', '本科院校')} · {prof.get('undergrad_major', '本科专业')}"},
                {"title": "科研与项目经历", "content": "请先在复试工作台填写项目与成果。"},
            ],
        }
    content, media_type, fname = render_resume_doc(resume, fmt=fmt)
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@router.post("/api/kb/upload-doc")
async def upload_and_compile_doc(
    request: Request,
    file: UploadFile = File(...),
    subject_domain: str = Form(default="major_408"),
    extract_mode: str = Form(default="auto"),
):
    uid = _uid(request)
    raw = await file.read()
    filename = file.filename or "uploaded_doc.txt"
    extracted_text, detected_mode = extract_text_from_bytes(filename, raw)
    mode = detected_mode if extract_mode == "auto" else extract_mode
    sections = _safe_split_sections(extracted_text)

    # 读取已有文档做多参考书冲突并存检测
    facade = _facade(uid)
    existing_docs = []
    for e in facade.list_entries(scope="personal", domain=subject_domain, limit=30):
        if e.get("type_id") == "document":
            detail = facade.read_entry(e["entry_id"], scope="personal")
            fields = detail.get("fields") or {}
            existing_docs.append({"filename": fields.get("source_file", e.get("title")), "sections": fields.get("sections", [])})
    perspectives = detect_multibook_perspectives(sections, existing_docs)

    skeleton = [
        {"node_id": f"doc_{idx + 1:02d}", "title": s["title"], "excerpt": s["content"][:280]}
        for idx, s in enumerate(sections)
    ]
    evo = facade.stage_personal_evolution({
        "domain": subject_domain,
        "pillar": "insight",
        "topic_slug": G.slugify(f"{filename}-{uuid.uuid4().hex[:4]}"),
        "cognitive_gain": "new_method_or_insight",
        "status": "trial",
        "entry_payload": {
            "type_id": "document",
            "title": f"{filename} 编译知识卡",
            "fields": {
                "summary": f"{filename} 已按 {mode} 编译为 {len(skeleton)} 个章节节点；多书并存观点 {len(perspectives)} 处。",
                "source_file": filename,
                "extract_mode": mode,
                "compiled_nodes": len(skeleton),
                "sections": skeleton,
                "perspective_notes": perspectives,
            },
            "tags": [
                {"facet": "category", "tag": "references"},
                {"facet": "domain", "tag": subject_domain},
                {"facet": "topic", "tag": G.slugify(filename)},
            ],
        },
    }, submitter=f"user:{uid}", channel="api")
    entry_id = evo.get("entry_id")
    import_id = "imp_" + uuid.uuid4().hex[:10]
    con = _con()
    try:
        con.execute(
            """INSERT INTO major_doc_imports(id,user_id,filename,extract_mode,status,compiled_nodes_count,personal_ukb_entry_id,created_at)
               VALUES (?,?,?,?,?,?,?,?)""",
            (import_id, uid, filename, mode, "ready", len(skeleton), entry_id, now_iso()),
        )
        con.commit()
    finally:
        con.close()
    return {
        "ok": True,
        "import_id": import_id,
        "entry_id": entry_id,
        "filename": filename,
        "extract_mode": mode,
        "compiled_nodes_count": len(skeleton),
        "extracted_preview": extracted_text[:400],
        "sections": skeleton,
        "perspective_notes": perspectives,
    }


@router.post("/api/ocr/parse")
def parse_ocr_draft(payload: dict = Body(default={})):
    raw = str(payload.get("raw_text") or "").strip()
    if not raw:
        raise HTTPException(status_code=400, detail="raw_text required")
    return {"ok": True, **separate_stem_and_handwriting(raw)}


# ===================================================================== 4. 宏观决策与阶段考核
@router.post("/api/macro/diagnose-major")
def api_diagnose_major(payload: dict = Body(default={})):
    return {"ok": True, "diagnosis": diagnose_major_direction(payload)}


@router.post("/api/schools/import-preset")
def import_extended_schools():
    con = _con()
    added = 0
    try:
        for item in EXTENDED_SCHOOLS_PRESET:
            exists = con.execute("SELECT 1 FROM schools_catalog WHERE school_code=?", (item["school_code"],)).fetchone()
            if not exists:
                added += 1
            con.execute(
                """INSERT OR IGNORE INTO schools_catalog(school_code,school_name,province,zone,tier_tags_json,heat_level)
                   VALUES (?,?,?,?,?,?)""",
                (item["school_code"], item["school_name"], item["province"], item["zone"],
                 json.dumps(item["tier_tags"], ensure_ascii=False), item["heat_level"]),
            )
            off = item["offering"]
            con.execute(
                """INSERT OR IGNORE INTO school_major_offerings(id,school_code,major_code,major_name,degree_type,exam_subjects_json,has_reexam_warning)
                   VALUES (?,?,?,?,?,?,?)""",
                (off["id"], item["school_code"], off["major_code"], off["major_name"], off["degree_type"],
                 json.dumps(off["exam_subjects"], ensure_ascii=False), off["has_reexam_warning"]),
            )
            for cyc, quota, total, single, ratio, tier, ref in item["facts"]:
                con.execute(
                    """INSERT OR IGNORE INTO admission_yearly_facts(id,offering_id,exam_cycle,enroll_quota_excl_tui,
                           score_line_total,score_line_single_min,reexam_ratio,source_tier,source_ref,public_ukb_entry_id)
                       VALUES (?,?,?,?,?,?,?,?,?,NULL)""",
                    (f"fact_{off['id']}_{cyc}", off["id"], cyc, quota, total, single, ratio, tier, ref),
                )
        con.commit()
        total_cnt = con.execute("SELECT COUNT(*) AS n FROM schools_catalog").fetchone()["n"]
    finally:
        con.close()
    return {"ok": True, "added": added, "total_schools": total_cnt}


@router.post("/api/macro/calibrate")
def api_macro_calibrate(request: Request, payload: dict = Body(default={})):
    uid = _uid(request, payload)
    node = str(payload.get("node") or "sep_prereg")
    con = _con()
    try:
        latest = con.execute(
            "SELECT * FROM growth_curve_snapshots WHERE user_id=? ORDER BY snapshot_date DESC LIMIT 1",
            (uid,),
        ).fetchone()
        pred = float(latest["total_pred_score"]) if latest else 330.0
        targets = [dict(r) for r in con.execute(
            """SELECT uts.*, sc.school_name FROM user_target_schools uts
               LEFT JOIN schools_catalog sc ON sc.school_code=uts.school_code WHERE uts.user_id=?""",
            (uid,),
        ).fetchall()]
        results = []
        for t in targets:
            fact = con.execute(
                """SELECT ayf.* FROM admission_yearly_facts ayf
                   JOIN school_major_offerings smo ON smo.id=ayf.offering_id
                   WHERE smo.school_code=? ORDER BY ayf.exam_cycle DESC LIMIT 1""",
                (t["school_code"],),
            ).fetchone()
            line = float(fact["score_line_total"]) if fact and fact["score_line_total"] else 350.0
            gap = round(pred - line, 1)
            if gap >= 5:
                action, reason = "维持", f"当前预估 {pred} 分高于参考线 {gap} 分，保持节奏。"
            elif gap >= -15:
                action, reason = "同档替换或补强", f"预估低于参考线 {abs(gap)} 分，建议核查同档低热度院校并重点补数学/专业课。"
            else:
                action, reason = "降档求稳", f"预估落后参考线 {abs(gap)} 分，建议在保底档增补稳妥院校降低风险。"
            results.append({
                "school_code": t["school_code"], "school_name": t.get("school_name") or t["school_code"],
                "tier": t["tier"], "latest_line": line, "pred_score": pred, "gap": gap,
                "action": action, "reason": reason,
                "source_ref": fact["source_ref"] if fact else "待核官方公告",
            })
    finally:
        con.close()
    return {"ok": True, "node": node, "pred_score": pred, "recommendations": results}


@router.post("/api/macro/syllabus-diff")
def api_syllabus_diff(payload: dict = Body(default={})):
    old_t = str(payload.get("old_text") or DEMO_SYLLABUS_2026)
    new_t = str(payload.get("new_text") or DEMO_SYLLABUS_2027)
    return {"ok": True, "old_text": old_t, "new_text": new_t, **compute_syllabus_diff(old_t, new_t)}


@router.post("/api/macro/replan")
def api_macro_replan(request: Request, payload: dict = Body(default={})):
    uid = _uid(request, payload)
    mode = str(payload.get("mode") or "meltdown")  # meltdown | conflict_week | switch_stage
    stage_id = payload.get("stage_id")
    today = date.today().isoformat()
    con = _con()
    try:
        if mode == "switch_stage" and stage_id:
            con.execute("UPDATE study_stage_plans SET is_active=0 WHERE user_id=?", (uid,))
            con.execute("UPDATE study_stage_plans SET is_active=1, status='active' WHERE user_id=? AND id=?", (uid, stage_id))
            con.commit()
            return {"ok": True, "mode": mode, "message": "已切换当前备考阶段"}

        # 熔断压缩：取消堆积，只保留 2 个核心整块 + 1 个碎片保底不断线
        pending = con.execute(
            "SELECT * FROM daily_tasks WHERE user_id=? AND task_date=? AND status='pending' ORDER BY priority_tier, id",
            (uid, today),
        ).fetchall()
        kept = []
        deferred = 0
        deep_kept = 0
        frag_kept = 0
        for t in pending:
            if t["slot_type"] == "deep" and deep_kept < 2:
                deep_kept += 1
                kept.append(t["title"])
            elif t["slot_type"] == "fragment" and frag_kept < 1:
                frag_kept += 1
                kept.append(t["title"])
            else:
                con.execute("UPDATE daily_tasks SET status='skipped' WHERE id=?", (t["id"],))
                deferred += 1
        con.commit()
    finally:
        con.close()
    label = "冲突周保底压缩" if mode == "conflict_week" else "落后防崩盘重排"
    return {
        "ok": True, "mode": mode, "deferred_count": deferred, "kept_tasks": kept,
        "message": f"已完成{label}：今日聚焦 {len(kept)} 项保底不断线，其余 {deferred} 项已温和顺延（不堆逾期红字）。",
    }


@router.get("/api/macro/stage-gate/paper")
def get_stage_gate_paper():
    return {
        "ok": True,
        "title": "阶段过关微考核（3 题限时测）",
        "pass_hint_score": load_advisory_thresholds().get("stage_gate_hint_score", 65),
        "questions": [
            {"id": "sg_1", "stem": "等价无穷小替换在什么运算下可以直接使用？",
             "options": ["乘除因子", "任意加减项", "无条件使用", "仅指数位置"], "answer": "乘除因子"},
            {"id": "sg_2", "stem": "二重积分换极坐标时，面积元 dxdy 等于什么？",
             "options": ["dr dθ", "r dr dθ", "r² dr dθ", "2r dr dθ"], "answer": "r dr dθ"},
            {"id": "sg_3", "stem": "政治多选排雷中，表述本身正确但与题干限定无关的选项属于哪类陷阱？",
             "options": ["A 类表述错", "B 类无关项", "C 类计算错", "正确选项"], "answer": "B 类无关项"},
        ],
    }


@router.post("/api/macro/stage-gate/submit")
def submit_stage_gate(request: Request, payload: dict = Body(default={})):
    uid = _uid(request, payload)
    answers = payload.get("answers") or {}
    key = {"sg_1": "乘除因子", "sg_2": "r dr dθ", "sg_3": "B 类无关项"}
    correct = sum(1 for qid, ans in key.items() if str(answers.get(qid) or "") == ans)
    score = round(correct / len(key) * 100, 1)
    hint = load_advisory_thresholds().get("stage_gate_hint_score", 65)
    passed = score >= hint
    remedial = []
    if not passed:
        remedial = [
            "第 1 天：重温等价无穷小乘除替换前提 + 5 题微练",
            "第 2 天：极坐标画区域草图与 r dr dθ 专项 4 题",
            "第 3 天：政治多选 A/B 双轨排雷 6 题复盘",
        ]
    sid = "ex_sg_" + uuid.uuid4().hex[:8]
    con = _con()
    try:
        con.execute(
            """INSERT INTO exam_sessions(id,user_id,exam_kind,subject,blind_preset,total_score,
                   duration_minutes,pacing_heatmap_json,stoploss_alerts_count,summary_json,created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (sid, uid, "stage_gate", "阶段过关微考核", "mock_exam_strict", score, 10,
             json.dumps([int(score)] * 3), 0, json.dumps({"passed_hint": passed, "remedial": remedial}, ensure_ascii=False), now_iso()),
        )
        con.commit()
    finally:
        con.close()
    return {
        "ok": True, "score": score, "correct": correct, "total": len(key),
        "hint_score": hint, "passed_hint": passed, "remedial_plan": remedial,
        "message": f"得分 {score} 分（参考建议线 {hint} 分，不作硬阻断；{'已达标可推进' if passed else '已生成 3 天补短板专项包'}）。",
    }


# ===================================================================== 5. 习惯休息券 & 自动五维打分
@router.post("/api/habits/rest-voucher")
def use_rest_voucher(request: Request, payload: dict = Body(default={})):
    uid = _uid(request, payload)
    habit_id = str(payload.get("habit_id") or "").strip()
    if not habit_id:
        raise HTTPException(status_code=400, detail="habit_id required")
    d = str(payload.get("checkin_date") or date.today().isoformat())
    con = _con()
    try:
        if con.execute("SELECT 1 FROM habit_definitions WHERE id=? AND user_id=?", (habit_id, uid)).fetchone() is None:
            raise HTTPException(status_code=404, detail="HABIT_NOT_FOUND")
        con.execute(
            """INSERT INTO habit_checkins(id,habit_id,checkin_date,completed,rest_voucher_used)
               VALUES (?,?,?,0,1)
               ON CONFLICT(habit_id, checkin_date) DO UPDATE SET rest_voucher_used=1""",
            (f"hc_{habit_id}_{d}", habit_id, d),
        )
        con.commit()
    finally:
        con.close()
    return {"ok": True, "habit_id": habit_id, "checkin_date": d, "rest_voucher_used": True, "message": "已使用休息券保住今日不断签"}


@router.get("/api/reviews/auto-score")
def get_auto_review_score(request: Request, user_id: str | None = Query(default=None)):
    uid = _uid(request, explicit=user_id)
    today = date.today().isoformat()
    con = _con()
    try:
        tasks = [dict(r) for r in con.execute(
            "SELECT * FROM daily_tasks WHERE user_id=? AND task_date=?", (uid, today)
        ).fetchall()]
        pom = con.execute(
            "SELECT COUNT(*) AS cnt, COALESCE(SUM(actual_minutes),0) AS mins FROM pomodoro_sessions WHERE user_id=? AND started_at LIKE ?",
            (uid, f"{today}%"),
        ).fetchone()
        habits = [dict(r) for r in con.execute(
            """SELECT h.id, COALESCE(c.completed,0) AS completed, COALESCE(c.rest_voucher_used,0) AS rest_voucher_used
               FROM habit_definitions h LEFT JOIN habit_checkins c ON c.habit_id=h.id AND c.checkin_date=?
               WHERE h.user_id=? AND h.is_enabled=1""",
            (today, uid),
        ).fetchall()]
        err_cnt = con.execute(
            "SELECT COUNT(*) AS n FROM error_questions WHERE user_id=? AND created_at LIKE ?",
            (uid, f"{today}%"),
        ).fetchone()["n"]
    finally:
        con.close()
    weights = load_advisory_thresholds().get("daily_score_weights", {})
    return {"ok": True, **detect_fake_effort_and_score(tasks, int(pom["mins"]), int(pom["cnt"]), habits, int(err_cnt), weights=weights)}


# ===================================================================== 6. 数学工坊深水区
@router.get("/api/math/explain")
def get_math_explain(node_id: str = Query(default="default")):
    data = MATH_EXPLAIN_LIBRARY.get(node_id, MATH_EXPLAIN_LIBRARY["default"])
    return {"ok": True, "node_id": node_id, **data}


@router.post("/api/math/errors/{error_id}/variants")
def regenerate_error_variants(error_id: str):
    con = _con()
    try:
        err = con.execute("SELECT * FROM error_questions WHERE error_id=?", (error_id,)).fetchone()
        if not err:
            raise HTTPException(status_code=404, detail="ERROR_NOT_FOUND")
        stem = err["stem_md"]
        bp = err["breakpoint_diagnosis"]
        created = []
        for tier, prefix, tip in [
            ("L1_isomorphic", "【L1 新同构】", "保持解法不变，重设数值或系数。"),
            ("L2_trap_tweak", "【L2 新陷阱】", f"专门扰动断点「{bp[:24]}」边界条件。"),
            ("L3_transfer", "【L3 新迁移】", "将原题方法迁移至综合应用场景。"),
        ]:
            did = "drill_" + uuid.uuid4().hex[:10]
            q = f"{prefix}围绕「{stem[:32]}」，{tip}"
            con.execute(
                """INSERT INTO variant_drills(drill_id,source_error_id,tier,question_md,answer_md,analysis_md,user_result)
                   VALUES (?,?,?,?,?,?,'')""",
                (did, error_id, tier, q, "请先独立列出成立前提，再写出完整解题流程。", tip),
            )
            created.append({"drill_id": did, "tier": tier, "question_md": q})
        con.commit()
    finally:
        con.close()
    return {"ok": True, "error_id": error_id, "created": created}


@router.get("/api/math/calc-warmup")
def get_calc_warmup(math_type: str = Query(default="math2")):
    items = [q for q in CALC_WARMUP_BANK if math_type in q["math_types"]] or CALC_WARMUP_BANK[:3]
    return {"ok": True, "math_type": math_type, "duration_minutes": 10,
            "items": [{k: v for k, v in q.items() if k not in ("answer", "accept")} for q in items]}


@router.post("/api/math/calc-warmup/submit")
def submit_calc_warmup(payload: dict = Body(default={})):
    answers = payload.get("answers") or {}
    details = []
    right = 0
    for q in CALC_WARMUP_BANK:
        if q["id"] not in answers:
            continue
        user_ans = re.sub(r"\s+", "", str(answers[q["id"]] or "")).lower()
        ok = user_ans in [re.sub(r"\s+", "", a).lower() for a in q["accept"]]
        if ok:
            right += 1
        details.append({"id": q["id"], "ok": ok, "expected": q["answer"], "hint": q["hint"]})
    total = len(details)
    return {"ok": True, "correct": right, "total": total, "accuracy": round(right / max(1, total) * 100, 1), "details": details}


@router.get("/api/math/radar-quiz")
def get_math_radar_quiz(node_id: str = Query(default="")):
    con = _con()
    try:
        node = con.execute("SELECT * FROM syllabus_nodes_index WHERE node_id=?", (node_id,)).fetchone()
        ntitle = node["node_title"] if node else "当前考点"
    finally:
        con.close()
    return {
        "ok": True,
        "node_id": node_id,
        "node_title": ntitle,
        "questions": [
            {"id": "rq1", "stem": f"关于「{ntitle}」，动笔前第一步最应该核查什么？",
             "options": ["定义域与定理适用前提", "直接套记忆公式", "看选项长度猜答案", "跳过条件先求导"], "answer": "定义域与定理适用前提"},
            {"id": "rq2", "stem": f"若「{ntitle}」在考场卡住超过建议止损线，应该怎么做？",
             "options": ["继续死磕到底", "标记跳过先拿稳后面的基础分", "直接交白卷", "反复擦改草稿"], "answer": "标记跳过先拿稳后面的基础分"},
        ],
    }


@router.post("/api/math/radar-quiz/submit")
def submit_math_radar_quiz(request: Request, payload: dict = Body(default={})):
    uid = _uid(request, payload)
    node_id = str(payload.get("node_id") or "").strip()
    answers = payload.get("answers") or {}
    key = {"rq1": "定义域与定理适用前提", "rq2": "标记跳过先拿稳后面的基础分"}
    right = sum(1 for k, v in key.items() if str(answers.get(k) or "") == v)
    acc = round(right / len(key), 2)
    state = "mastered" if acc >= 1.0 else ("learning" if acc >= 0.5 else "degraded")
    if node_id:
        con = _con()
        try:
            con.execute(
                """INSERT INTO user_node_mastery(user_id,node_id,state,fsrs_stability,fsrs_difficulty,due_at,accuracy_rate,feynman_best_score)
                   VALUES (?,?,?,3.0,5.0,?,?,0)
                   ON CONFLICT(user_id, node_id) DO UPDATE SET state=excluded.state, accuracy_rate=excluded.accuracy_rate""",
                (uid, node_id, state, (date.today() + timedelta(days=3 if state == "mastered" else 1)).isoformat(), acc),
            )
            con.commit()
        finally:
            con.close()
    return {"ok": True, "node_id": node_id, "accuracy_rate": acc, "state": state, "correct": right, "total": len(key)}


# ===================================================================== 7. 英语四模式词测、精读查词与语料库
@router.get("/api/english/vocab/quiz")
def get_vocab_quiz(mode: str = Query(default="choice")):
    con = _con()
    try:
        words = [dict(r) for r in con.execute("SELECT * FROM vocab_words ORDER BY word_id").fetchall()]
    finally:
        con.close()
    items = []
    for idx, w in enumerate(words[:10]):
        distractors = [words[(idx + k) % len(words)]["base_meaning"] for k in (1, 2, 3) if len(words) >= 4]
        opts = [w["base_meaning"]] + distractors
        # 简单确定性打乱
        opts = opts[idx % len(opts):] + opts[:idx % len(opts)] if opts else []
        sent_blank = re.sub(re.escape(w["lemma"]), "______", w.get("exam_sentence") or "", flags=re.I)
        items.append({
            "word_id": w["word_id"], "lemma": w["lemma"], "phonetic": w["phonetic"],
            "mode": mode, "options": opts, "answer_meaning": w["base_meaning"],
            "sentence_blank": sent_blank, "exam_sentence": w.get("exam_sentence", ""),
            "exam_source": w.get("exam_source", ""),
        })
    return {"ok": True, "mode": mode, "items": items}


@router.post("/api/english/vocab/story")
def api_stubborn_story(request: Request, payload: dict = Body(default={})):
    uid = _uid(request, payload)
    con = _con()
    try:
        rows = con.execute(
            """SELECT w.* FROM vocab_words w LEFT JOIN user_vocab_progress p ON p.word_id=w.word_id AND p.user_id=?
               ORDER BY COALESCE(p.lapses,0) DESC, COALESCE(p.in_notebook,0) DESC LIMIT 6""",
            (uid,),
        ).fetchall()
    finally:
        con.close()
    return {"ok": True, **generate_stubborn_word_story([dict(r) for r in rows])}


@router.post("/api/english/reading/lookup")
def lookup_english_word(payload: dict = Body(default={})):
    word = re.sub(r"[^A-Za-z'-]", "", str(payload.get("word") or "")).lower().strip()
    if not word:
        raise HTTPException(status_code=400, detail="word required")
    con = _con()
    try:
        row = con.execute(
            "SELECT * FROM vocab_words WHERE lower(lemma)=? OR lower(lemma) LIKE ?",
            (word, f"{word[:5]}%"),
        ).fetchone()
    finally:
        con.close()
    if row:
        return {"ok": True, "found": True, "word": dict(row)}
    return {
        "ok": True, "found": False,
        "word": {"word_id": "", "lemma": word, "phonetic": "", "base_meaning": "暂未在高频核心词库命中，建议结合上下文猜测词性与感情色彩"},
    }


@router.post("/api/english/reading/analyze")
def analyze_english_sentence(payload: dict = Body(default={})):
    return {"ok": True, **analyze_sentence_syntax(str(payload.get("sentence") or ""))}


@router.get("/api/english/reading/quiz")
def get_reading_quiz(item_id: str = Query(default="read_1")):
    return {"ok": True, "item_id": item_id, "questions": ENGLISH_READING_QUIZZES.get(item_id, ENGLISH_READING_QUIZZES["read_1"])}


@router.post("/api/english/reading/quiz/submit")
def submit_reading_quiz(request: Request, payload: dict = Body(default={})):
    uid = _uid(request, payload)
    item_id = str(payload.get("item_id") or "read_1")
    answers = payload.get("answers") or {}
    qs = ENGLISH_READING_QUIZZES.get(item_id, ENGLISH_READING_QUIZZES["read_1"])
    radar_path = _user_dir(uid) / "eng_distractor_stats.json"
    radar = _read_json(radar_path, {})
    results = []
    right = 0
    for q in qs:
        picked = str(answers.get(q["id"]) or "")
        is_ok = picked == q["answer"]
        if is_ok:
            right += 1
        dtype = ""
        if not is_ok and picked:
            opt = next((o for o in q["options"] if o["key"] == picked), None)
            if opt and opt.get("distractor_type"):
                dtype = opt["distractor_type"]
                radar[dtype] = int(radar.get(dtype, 0)) + 1
        results.append({"id": q["id"], "picked": picked, "answer": q["answer"], "ok": is_ok, "distractor_type": dtype, "analysis": q["analysis"]})
    _write_json(radar_path, radar)
    return {"ok": True, "correct": right, "total": len(qs), "results": results, "distractor_radar": radar}


@router.get("/api/english/corpus")
def get_english_corpus(request: Request, user_id: str | None = Query(default=None)):
    uid = _uid(request, explicit=user_id)
    corpus = _read_json(_user_dir(uid) / "eng_corpus.json", [
        {"id": "c_1", "category": "数据描述", "expr": "account for a growing share of", "note": "替代常见的 take up / occupy"},
        {"id": "c_2", "category": "让步转折", "expr": "Whereas passive rereading fosters an illusion of fluency, retrieval practice yields lasting mastery.", "note": "去模板双分句对比"},
    ])
    return {"ok": True, "items": corpus}


@router.post("/api/english/corpus")
def add_english_corpus(request: Request, payload: dict = Body(default={})):
    uid = _uid(request, payload)
    expr = str(payload.get("expr") or "").strip()
    if not expr:
        raise HTTPException(status_code=400, detail="expr required")
    path = _user_dir(uid) / "eng_corpus.json"
    items = _read_json(path, [])
    rec = {"id": "c_" + uuid.uuid4().hex[:8], "category": str(payload.get("category") or "自建句型"),
           "expr": expr, "note": str(payload.get("note") or "")}
    items.insert(0, rec)
    _write_json(path, items)
    return {"ok": True, "item": rec, "items": items}


@router.get("/api/english/materials")
def get_english_materials():
    return {"ok": True, "items": ENGLISH_MATERIALS_CATALOG}


@router.post("/api/subjective/grade")
def grade_subjective_endpoint(request: Request, payload: dict = Body(default={})):
    uid = _uid(request, payload)
    subject = str(payload.get("subject") or "eng_essay").strip()
    text = str(payload.get("user_input") or "").strip()
    prompt_title = str(payload.get("prompt_title") or "主观题精批")
    if not text:
        raise HTTPException(status_code=400, detail="user_input required")
    graded = grade_subjective_text(subject, text, prompt_title)
    sid = "sub_" + uuid.uuid4().hex[:10]
    con = _con()
    try:
        con.execute(
            """INSERT INTO subjective_submissions(id,user_id,subject,prompt_title,user_input,media_refs_json,
                   estimated_score,rubric_breakdown_json,annotated_feedback_md,created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (sid, uid, subject, prompt_title, text, "[]", graded["estimated_score"],
             json.dumps(graded["rubric_breakdown"], ensure_ascii=False), graded["annotated_feedback_md"], now_iso()),
        )
        con.commit()
    finally:
        con.close()
    return {"ok": True, "id": sid, "subject": subject, **graded}


# ===================================================================== 8. 政治刷题排雷 & 三阶抽背
@router.get("/api/politics/mcq")
def get_politics_mcq():
    safe_items = []
    for q in POLITICS_MCQ_BANK:
        safe_items.append({
            "id": q["id"], "kind": q["kind"], "subject": q["subject"], "stem": q["stem"],
            "options": [{"key": o["key"], "text": o["text"]} for o in q["options"]],
        })
    return {"ok": True, "items": safe_items}


@router.post("/api/politics/mcq/submit")
def submit_politics_mcq(request: Request, payload: dict = Body(default={})):
    uid = _uid(request, payload)
    qid = str(payload.get("id") or "")
    picked = sorted({str(x).upper() for x in (payload.get("picked") or [])})
    q = next((x for x in POLITICS_MCQ_BANK if x["id"] == qid), None)
    if not q:
        raise HTTPException(status_code=404, detail="QUESTION_NOT_FOUND")
    answer = sorted([o["key"] for o in q["options"] if o["correct"]])
    is_ok = picked == answer
    trap_tracks = []
    for o in q["options"]:
        if o["key"] in picked and not o["correct"] and o["track"]:
            trap_tracks.append({"track": o["track"], "option": o["key"], "note": o["note"]})
    if not is_ok:
        con = _con()
        try:
            con.execute(
                """INSERT INTO error_questions(error_id,user_id,subject,node_id,stem_md,user_wrong_process,
                       breakpoint_diagnosis,error_causes_json,correct_solution_md,socratic_hints_json,
                       media_refs_json,strike_pass_count,status,personal_ukb_gap_id,created_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,0,'active',NULL,?)""",
                ("err_pol_" + uuid.uuid4().hex[:8], uid, "politics", "pol_hat", q["stem"],
                 f"误选 {''.join(picked) or '未选'}，正确为 {''.join(answer)}",
                 " / ".join(t["note"] for t in trap_tracks) or "漏选或定位词记忆偏差",
                 json.dumps([{"track": t["track"], "cause": t["note"]} for t in trap_tracks] or [{"track": "A", "cause": "漏选"}], ensure_ascii=False),
                 "；".join(f"{o['key']}: {o['note']}" for o in q["options"]), "[]", "[]", now_iso()),
            )
            con.commit()
        finally:
            con.close()
    return {"ok": True, "id": qid, "correct": is_ok, "picked": picked, "answer": answer,
            "options_detail": q["options"], "trap_tracks": trap_tracks}


@router.post("/api/politics/recite-eval")
def api_politics_recite_eval(payload: dict = Body(default={})):
    return {"ok": True, **eval_politics_recitation(
        str(payload.get("stage") or "L1"),
        str(payload.get("topic") or "新质生产力与高质量发展"),
        str(payload.get("text") or ""),
    )}


@router.get("/api/politics/mock-paper")
def get_politics_mock_paper(kind: str = Query(default="mcq_40m")):
    return {
        "ok": True, "kind": kind,
        "duration_minutes": 40 if kind == "mcq_40m" else 180,
        "title": "政治选择题 40 分钟限时卷" if kind == "mcq_40m" else "政治 3 小时全真模拟卷",
        "mcq": POLITICS_MCQ_BANK,
        "essay": [
            "结合材料说明如何以新质生产力推动高质量发展（马原/中特综合，10 分）",
            "论述全面依法治国四个基本格局的内在联系（思修法基，10 分）",
        ] if kind != "mcq_40m" else [],
    }


# ===================================================================== 9. 专业课闪卡、回忆版真题推导与跨考翻译
@router.post("/api/major/nodes/mastery")
def update_major_node_mastery(request: Request, payload: dict = Body(default={})):
    uid = _uid(request, payload)
    node_id = str(payload.get("node_id") or "").strip()
    state = str(payload.get("state") or "learning").strip()
    if state not in ("unseen", "learning", "mastered", "degraded"):
        raise HTTPException(status_code=400, detail="invalid state")
    acc = {"unseen": 0.0, "learning": 0.6, "mastered": 0.92, "degraded": 0.35}[state]
    con = _con()
    try:
        con.execute(
            """INSERT INTO user_node_mastery(user_id,node_id,state,fsrs_stability,fsrs_difficulty,due_at,accuracy_rate,feynman_best_score)
               VALUES (?,?,?,3.0,5.0,?,?,0)
               ON CONFLICT(user_id, node_id) DO UPDATE SET state=excluded.state, accuracy_rate=excluded.accuracy_rate""",
            (uid, node_id, state, date.today().isoformat(), acc),
        )
        con.commit()
    finally:
        con.close()
    return {"ok": True, "node_id": node_id, "state": state, "accuracy_rate": acc}


@router.post("/api/major/past-exam/derive")
def derive_past_exam_answer(request: Request, payload: dict = Body(default={})):
    uid = _uid(request, payload)
    question = str(payload.get("question") or "").strip()
    if not question:
        raise HTTPException(status_code=400, detail="question required")
    facade = _facade(uid)
    hits = facade.list_entries(scope="all", domain="major_408", query=question[:12], limit=3)
    refs = [{"entry_id": h["entry_id"], "title": h["title"], "scope": h["scope"]} for h in hits]
    return {
        "ok": True,
        "question": question,
        "framework": [
            "① 概念界定：先用一句规范定义点明题干核心术语。",
            "② 机制/步骤展开：分 3–4 点写清因果链、数据结构或适用条件。",
            "③ 典型案例或反例：补一句工程/实验例证稳拿满档分。",
            "④ 边界与复杂度：理工题补时间/空间复杂度，文科题补局限与启示。",
        ],
        "matched_references": refs,
    }


@router.get("/api/major/terms")
def get_major_terms(domain: str = Query(default="")):
    items = [t for t in MAJOR_TERM_CARDS if not domain or t["domain"] == domain]
    return {"ok": True, "items": items}


@router.post("/api/major/jargon-translate")
def api_jargon_translate(payload: dict = Body(default={})):
    return {"ok": True, **translate_jargon(str(payload.get("term") or ""))}


# ===================================================================== 10. 双盲限时模考与复试调剂
@router.post("/api/mockexam/start")
def start_mock_exam(payload: dict = Body(default={})):
    subject = str(payload.get("subject") or "math").lower()
    paper = MOCK_EXAM_PAPERS.get(subject, MOCK_EXAM_PAPERS["math"])
    return {
        "ok": True,
        "session_token": "mk_" + uuid.uuid4().hex[:8],
        "subject": subject,
        "blind_preset": "mock_exam_strict",
        "excluded_categories": ["syllabus", "exams", "templates", "memory"],
        "questions": [{k: v for k, v in q.items() if k != "answer"} for q in paper],
    }


@router.post("/api/mockexam/submit")
def submit_mock_exam(request: Request, payload: dict = Body(default={})):
    uid = _uid(request, payload)
    subject = str(payload.get("subject") or "math").lower()
    answers = payload.get("answers") or {}
    timings = payload.get("timings") or {}
    stoploss_alerts = int(payload.get("stoploss_alerts") or 0)
    paper = MOCK_EXAM_PAPERS.get(subject, MOCK_EXAM_PAPERS["math"])

    total_score = 0.0
    wrong_items = []
    pacing: list[dict] = []
    for q in paper:
        ua = str(answers.get(q["id"]) or "").strip()
        spent = int(timings.get(q["id"]) or q["stoploss_min"])
        if q["kind"] == "choice":
            is_ok = ua == q["answer"]
            got = float(q["score"]) if is_ok else 0.0
        else:
            hits = sum(1 for kw in re.split(r"[、，,]", q["answer"]) if kw and kw[:2] in ua)
            ratio = min(1.0, hits / max(1, len(re.split(r"[、，,]", q["answer"]))))
            got = round(q["score"] * max(ratio, 0.35 if len(ua) >= 12 else 0.0), 1)
            is_ok = got >= q["score"] * 0.7
        total_score += got
        pacing.append({"question": q["id"], "minutes": spent, "stoploss": q["stoploss_min"], "ok": is_ok})
        if not is_ok:
            wrong_items.append((q, ua))

    sid = "ex_live_" + uuid.uuid4().hex[:8]
    duration = sum(p["minutes"] for p in pacing)
    con = _con()
    try:
        con.execute(
            """INSERT INTO exam_sessions(id,user_id,exam_kind,subject,blind_preset,total_score,
                   duration_minutes,pacing_heatmap_json,stoploss_alerts_count,summary_json,created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (sid, uid, "mock_single", f"{subject} 严格双盲限时模考", "mock_exam_strict",
             round(total_score, 1), duration, json.dumps(pacing, ensure_ascii=False), stoploss_alerts,
             json.dumps({"wrong_count": len(wrong_items), "auto_sunk_errors": len(wrong_items)}, ensure_ascii=False),
             now_iso()),
        )
        for q, ua in wrong_items:
            con.execute(
                """INSERT INTO error_questions(error_id,user_id,subject,node_id,stem_md,user_wrong_process,
                       breakpoint_diagnosis,error_causes_json,correct_solution_md,socratic_hints_json,
                       media_refs_json,strike_pass_count,status,personal_ukb_gap_id,created_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,0,'active',NULL,?)""",
                ("err_mk_" + uuid.uuid4().hex[:8], uid, subject if subject in ("math", "politics", "major") else "math",
                 None, q["stem"], f"模考作答：{ua or '未填'}", "严格模考失分自动下沉，需补写断点步骤",
                 "[]", f"参考要点：{q['answer']}", "[]", "[]", now_iso()),
            )
        con.commit()
    finally:
        con.close()
    return {
        "ok": True, "session_id": sid, "total_score": round(total_score, 1),
        "duration_minutes": duration, "wrong_count": len(wrong_items),
        "pacing_heatmap": pacing, "stoploss_alerts_count": stoploss_alerts,
    }


@router.get("/api/mockexam/sprint-state")
def get_sprint_state(request: Request, user_id: str | None = Query(default=None)):
    uid = _uid(request, explicit=user_id)
    return {"ok": True, "checked": _read_json(_user_dir(uid) / "sprint_checked.json", {})}


@router.post("/api/mockexam/sprint-state")
def save_sprint_state(request: Request, payload: dict = Body(default={})):
    uid = _uid(request, payload)
    checked = payload.get("checked") if isinstance(payload.get("checked"), dict) else {}
    _write_json(_user_dir(uid) / "sprint_checked.json", checked)
    return {"ok": True, "checked": checked}


@router.get("/api/reexam/resume")
def get_reexam_resume(request: Request, user_id: str | None = Query(default=None)):
    uid = _uid(request, explicit=user_id)
    stored = _read_json(_user_dir(uid) / "reexam_resume.json", None)
    if stored:
        return {"ok": True, "resume": stored}
    prof = _load_profile_ctx(uid)
    return {
        "ok": True,
        "resume": {
            "title": "复试学术简历",
            "sections": [
                {"key": "basic_info", "title": "基本信息与报考意向", "content": f"{prof.get('nickname', '')} · 报考 {prof.get('major_code', '')}"},
                {"key": "education", "title": "教育背景", "content": f"{prof.get('undergrad_school', '')} · {prof.get('undergrad_major', '')}"},
                {"key": "projects", "title": "科研与项目经历", "content": ""},
                {"key": "skills", "title": "专业能力与技能", "content": ""},
                {"key": "motivation", "title": "报考动机与研究兴趣", "content": ""},
            ],
        },
    }


@router.post("/api/reexam/resume")
def save_reexam_resume(request: Request, payload: dict = Body(default={})):
    uid = _uid(request, payload)
    resume = payload.get("resume") if isinstance(payload.get("resume"), dict) else payload
    _write_json(_user_dir(uid) / "reexam_resume.json", resume)
    return {"ok": True, "resume": resume, "message": "学术简历已保存，可一键导出 DOCX"}


@router.get("/api/reexam/pressure-questions")
def get_pressure_questions(request: Request, user_id: str | None = Query(default=None)):
    uid = _uid(request, explicit=user_id)
    qs = build_pressure_questions_50(_load_profile_ctx(uid))
    return {"ok": True, "total": len(qs), "items": qs}


@router.post("/api/reexam/mock-interview")
def api_mock_interview(payload: dict = Body(default={})):
    return {"ok": True, **evaluate_mock_interview(str(payload.get("question") or ""), str(payload.get("answer") or ""))}


@router.post("/api/reexam/oral-intro")
def api_oral_intro(request: Request, payload: dict = Body(default={})):
    uid = _uid(request, payload)
    minutes = int(payload.get("minutes") or 2)
    return {"ok": True, **generate_english_self_intro(_load_profile_ctx(uid), minutes)}


@router.post("/api/reexam/outreach-email")
def api_outreach_email(request: Request, payload: dict = Body(default={})):
    uid = _uid(request, payload)
    prof = _load_profile_ctx(uid)
    merged = {
        "student_name": payload.get("student_name") or prof.get("nickname") or "考生",
        "undergrad_school": payload.get("undergrad_school") or prof.get("undergrad_school") or "本科院校",
        "major_name": payload.get("major_name") or prof.get("major_code") or "目标专业",
        **payload,
    }
    return {"ok": True, **generate_outreach_email(merged)}


@router.post("/api/reexam/adjust-check")
def api_adjust_check(payload: dict = Body(default={})):
    return {"ok": True, **check_adjustment_eligibility(payload)}


# ===================================================================== 11. 后台公共待审队列审批
@router.post("/api/admin/intake/{intake_id}/decide")
def decide_public_intake(intake_id: str, payload: dict = Body(default={})):
    decision = str(payload.get("decision") or "").strip().lower()
    if decision not in ("approve", "reject", "request_changes"):
        raise HTTPException(status_code=400, detail="decision must be approve/reject/request_changes")
    new_state = {"approve": "accepted", "reject": "rejected", "request_changes": "changes_requested"}[decision]
    facade = _facade(DEMO_USER_ID)
    con = open_ukb(facade.public_db, readonly=False)
    try:
        row = con.execute("SELECT 1 FROM intake WHERE intake_id=?", (intake_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="INTAKE_NOT_FOUND")
        con.execute("UPDATE intake SET state=? WHERE intake_id=?", (new_state, intake_id))
        con.commit()
    finally:
        con.close()
    return {"ok": True, "intake_id": intake_id, "decision": decision, "state": new_state}


# ===================================================================== 12. 专业课错题本
def _parse_major_error_row(row: Any) -> dict[str, Any]:
    d = dict(row)
    for key in ("error_causes_json", "socratic_hints_json", "media_refs_json"):
        raw = d.get(key)
        parsed: list[Any] = []
        if isinstance(raw, list):
            parsed = raw
        elif isinstance(raw, str) and raw.strip():
            try:
                val = json.loads(raw)
                if isinstance(val, list):
                    parsed = val
            except (TypeError, ValueError):
                parsed = []
        d[key] = parsed
    try:
        ec = int(d.get("error_count") or 1)
    except (TypeError, ValueError):
        ec = 1
    d["error_count"] = max(1, ec)
    return d


def _major_domain_for_node(node_id: Any) -> str:
    nid = str(node_id or "").strip()
    if not nid:
        return "major_408"
    con = _con()
    try:
        row = con.execute("SELECT domain FROM syllabus_nodes_index WHERE node_id=?", (nid,)).fetchone()
        if row and row["domain"]:
            return str(row["domain"])
    finally:
        con.close()
    for prefix in ("major_408", "major_312", "major_333", "major_custom"):
        if nid.startswith(prefix):
            return prefix
    return "major_408"


@router.get("/api/major/errors")
def list_major_errors(
    request: Request,
    status: str = Query(default="all"),
    q: str = Query(default=""),
    user_id: str | None = Query(default=None),
):
    if status not in ("all", "active", "graduated"):
        raise HTTPException(status_code=400, detail="invalid status")
    uid = _uid(request, explicit=user_id)
    sql = "SELECT * FROM error_questions WHERE user_id=? AND subject='major'"
    params: list[Any] = [uid]
    if status != "all":
        sql += " AND status=?"
        params.append(status)
    kw = q.strip()
    if kw:
        like = f"%{kw}%"
        sql += (" AND (stem_md LIKE ? OR user_wrong_process LIKE ?"
                " OR correct_solution_md LIKE ? OR breakpoint_diagnosis LIKE ?)")
        params.extend([like, like, like, like])
    sql += " ORDER BY status ASC, error_count DESC, created_at DESC"
    con = _con()
    try:
        items = [_parse_major_error_row(r) for r in con.execute(sql, params).fetchall()]
    finally:
        con.close()
    return {"ok": True, "items": items, "total": len(items)}


@router.post("/api/major/errors")
def create_major_error(request: Request, payload: dict = Body(default={})):
    uid = _uid(request, payload)
    stem_md = str(payload.get("stem_md") or "").strip()
    if not stem_md:
        raise HTTPException(status_code=400, detail="stem_md required")
    wrong = str(payload.get("user_wrong_process") or "")
    solution = str(payload.get("correct_solution_md") or "")
    diagnosis = str(payload.get("breakpoint_diagnosis") or "").strip()
    node_id = str(payload.get("node_id") or "").strip() or None
    raw_count = payload.get("error_count")
    if raw_count is None:
        error_count = 1
    else:
        if isinstance(raw_count, bool):
            raise HTTPException(status_code=400, detail="error_count must be >= 1")
        try:
            error_count = int(raw_count)
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail="error_count must be >= 1")
        if error_count < 1:
            raise HTTPException(status_code=400, detail="error_count must be >= 1")

    con_chk = _con()
    try:
        if con_chk.execute("SELECT 1 FROM users WHERE user_id=?", (uid,)).fetchone() is None:
            raise HTTPException(status_code=404, detail="USER_NOT_FOUND")
    finally:
        con_chk.close()

    error_id = "err_" + uuid.uuid4().hex[:10]
    gap_title = (diagnosis or stem_md)[:48]
    try:
        gap_res = _facade(uid).stage_gap({
            "domain": _major_domain_for_node(node_id),
            "gap_kind": "blocker",
            "title": gap_title,
            "goal": f"攻克专业课错题：{stem_md[:36]}",
            "missing_mechanism": diagnosis or "专业课错题解题断点待强化",
            "topic_slug": error_id,
        })
        gap_id = gap_res.get("gap_id")
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"BLIND_SPOT_SYNC_FAILED: {exc}") from exc

    con = _con()
    try:
        con.execute(
            """INSERT INTO error_questions(
                   error_id,user_id,subject,node_id,stem_md,user_wrong_process,breakpoint_diagnosis,
                   error_causes_json,correct_solution_md,socratic_hints_json,media_refs_json,
                   strike_pass_count,error_count,status,personal_ukb_gap_id,created_at)
               VALUES (?,?,?,?,?,?,?,'[]',?,'[]','[]',0,?,'active',?,?)""",
            (error_id, uid, "major", node_id, stem_md, wrong, diagnosis,
             solution, error_count, gap_id, now_iso()),
        )
        con.commit()
        row = con.execute("SELECT * FROM error_questions WHERE error_id=?", (error_id,)).fetchone()
    finally:
        con.close()
    return {"ok": True, "error": _parse_major_error_row(row), "gap_id": gap_id}


@router.patch("/api/major/errors/{error_id}")
def update_major_error(error_id: str, request: Request, payload: dict = Body(default={})):
    uid = _uid(request, payload)
    con = _con()
    try:
        existing = con.execute(
            "SELECT * FROM error_questions WHERE error_id=? AND user_id=? AND subject='major'",
            (error_id, uid),
        ).fetchone()
        if existing is None:
            raise HTTPException(status_code=404, detail="ERROR_NOT_FOUND")

        updates: dict[str, Any] = {}
        if "stem_md" in payload:
            stem = str(payload.get("stem_md") or "").strip()
            if not stem:
                raise HTTPException(status_code=400, detail="stem_md required")
            updates["stem_md"] = stem
        if "user_wrong_process" in payload:
            updates["user_wrong_process"] = str(payload.get("user_wrong_process") or "")
        if "correct_solution_md" in payload:
            updates["correct_solution_md"] = str(payload.get("correct_solution_md") or "")
        if "breakpoint_diagnosis" in payload:
            updates["breakpoint_diagnosis"] = str(payload.get("breakpoint_diagnosis") or "")
        if "node_id" in payload:
            updates["node_id"] = str(payload.get("node_id") or "").strip() or None
        if "status" in payload:
            new_status = str(payload.get("status") or "").strip()
            if new_status not in ("active", "graduated"):
                raise HTTPException(status_code=400, detail="invalid status")
            updates["status"] = new_status
        if "error_count" in payload:
            raw_ec = payload.get("error_count")
            if isinstance(raw_ec, bool):
                raise HTTPException(status_code=400, detail="error_count must be >= 1")
            try:
                ec = int(raw_ec)
            except (TypeError, ValueError):
                raise HTTPException(status_code=400, detail="error_count must be >= 1")
            if ec < 1:
                raise HTTPException(status_code=400, detail="error_count must be >= 1")
            updates["error_count"] = ec

        if updates:
            cols = ", ".join(f"{k}=?" for k in updates)
            con.execute(
                f"UPDATE error_questions SET {cols} WHERE error_id=? AND user_id=? AND subject='major'",
                (*updates.values(), error_id, uid),
            )
            con.commit()
        row = con.execute(
            "SELECT * FROM error_questions WHERE error_id=? AND user_id=? AND subject='major'",
            (error_id, uid),
        ).fetchone()
    finally:
        con.close()
    return {"ok": True, "error": _parse_major_error_row(row)}


@router.post("/api/major/errors/{error_id}/hit")
def hit_major_error(error_id: str, request: Request):
    uid = _uid(request)
    con = _con()
    try:
        existing = con.execute(
            "SELECT status FROM error_questions WHERE error_id=? AND user_id=? AND subject='major'",
            (error_id, uid),
        ).fetchone()
        if existing is None:
            raise HTTPException(status_code=404, detail="ERROR_NOT_FOUND")
        was_graduated = existing["status"] == "graduated"
        con.execute(
            """UPDATE error_questions
               SET error_count = COALESCE(error_count, 1) + 1,
                   status = CASE WHEN status='graduated' THEN 'active' ELSE status END
               WHERE error_id=? AND user_id=? AND subject='major'""",
            (error_id, uid),
        )
        con.commit()
        row = con.execute(
            "SELECT * FROM error_questions WHERE error_id=? AND user_id=? AND subject='major'",
            (error_id, uid),
        ).fetchone()
    finally:
        con.close()
    return {"ok": True, "error": _parse_major_error_row(row), "reopened": was_graduated}


@router.delete("/api/major/errors/{error_id}")
def delete_major_error(error_id: str, request: Request):
    uid = _uid(request)
    con = _con()
    try:
        cur = con.execute(
            "DELETE FROM error_questions WHERE error_id=? AND user_id=? AND subject='major'",
            (error_id, uid),
        )
        con.commit()
        deleted = cur.rowcount
    finally:
        con.close()
    if deleted == 0:
        raise HTTPException(status_code=404, detail="ERROR_NOT_FOUND")
    return {"ok": True, "deleted_error_id": error_id}
