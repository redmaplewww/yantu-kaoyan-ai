"""考研政治 · 帽子题 500 题库引擎、判题与每用户持久化。"""
from __future__ import annotations

import copy
import datetime
import json
import os
import re
import time
import uuid
from functools import lru_cache
from pathlib import Path
from typing import Any

from backend.db.connection import connect
from backend.settings import CONFIG_DIR, app_db_path, get_data_root
from backend.ukb_core.domain_pack import now_iso

BANK_DATA_PATH = CONFIG_DIR / "politics_517_bank.json"
STATE_FILENAME = "politics_517_state.json"

_VALID_TYPES = {"all", "单选", "多选"}
_VALID_STATUSES = {"all", "unanswered", "wrong", "fav"}
_LETTERS_RE = re.compile(r"^[A-E]+$")

_SUBJECT_NODE_MAP = {
    "马原": "pol_maoyuan",
    "史纲": "pol_shi_gang",
    "其他": "pol_hat",
}


def _default_state() -> dict[str, Any]:
    return {
        "records": {},
        "wrongBook": {},
        "favorites": {},
        "prefs": {
            "chapter": "all",
            "type": "all",
            "status": "all",
            "wrongShowAll": False,
            "autoNext": False,
            "currentId": None,
        },
    }


@lru_cache(maxsize=1)
def _load_bank_cached(path_str: str) -> dict[str, Any]:
    raw = json.loads(Path(path_str).read_text(encoding="utf-8"))
    questions: list[dict[str, Any]] = []
    by_id: dict[int, dict[str, Any]] = {}
    for q in raw.get("questions", []):
        qid = int(q["id"])
        ans = "".join(sorted(str(q.get("answer", "")).upper()))
        item = {
            "id": qid,
            "type": str(q.get("type", "单选")),
            "subject": str(q.get("subject", "其他")),
            "chapterNo": int(q.get("chapterNo", 0)),
            "chapter": str(q.get("chapter", "")),
            "knowledge": list(q.get("knowledge") or []),
            "kpDirection": str(q.get("kpDirection") or ""),
            "kpPrefix": str(q.get("kpPrefix") or ""),
            "source": str(q.get("source") or ""),
            "isMock": bool(q.get("isMock", False)),
            "stem": str(q.get("stem") or ""),
            "options": dict(q.get("options") or {}),
            "optionLabels": list(q.get("optionLabels") or list((q.get("options") or {}).keys())),
            "answer": ans,
            "explanation": list(q.get("explanation") or []),
            "explanationTags": list(q.get("explanationTags") or []),
        }
        questions.append(item)
        by_id[qid] = item
    chapters = list(raw.get("chapters") or [])
    chapter_nos = {int(c["no"]) for c in chapters}
    return {
        "bank_id": str(raw.get("bank_id") or "politics_hat_500"),
        "title": str(raw.get("title") or "帽子题 500 题库"),
        "source_note": str(raw.get("source_note") or ""),
        "total_questions": len(questions),
        "chapters": chapters,
        "chapter_nos": chapter_nos,
        "questions": questions,
        "by_id": by_id,
    }


def load_bank(path: Path | None = None) -> dict[str, Any]:
    target = (path or BANK_DATA_PATH).resolve()
    return _load_bank_cached(str(target))


def _state_path(user_id: str, data_root: Path | None = None) -> Path:
    root = data_root or get_data_root()
    p = root / "users" / user_id
    p.mkdir(parents=True, exist_ok=True)
    return p / STATE_FILENAME


def _sanitize_state(raw: Any, bank: dict[str, Any]) -> dict[str, Any]:
    state = _default_state()
    if not isinstance(raw, dict):
        return state
    by_id: dict[int, dict[str, Any]] = bank["by_id"]
    chapter_nos: set[int] = bank["chapter_nos"]

    raw_records = raw.get("records")
    if isinstance(raw_records, dict):
        for k, rec in raw_records.items():
            try:
                qid = int(k)
            except (TypeError, ValueError):
                continue
            if qid not in by_id or not isinstance(rec, dict):
                continue
            sel = "".join(sorted(set(str(rec.get("selected") or "").upper())))
            if not sel or not _LETTERS_RE.match(sel):
                continue
            q = by_id[qid]
            if not all(ch in q["options"] for ch in sel):
                continue
            state["records"][str(qid)] = {
                "selected": sel,
                "correct": sel == q["answer"],
                "ts": int(rec.get("ts") or 0),
            }

    raw_wrong = raw.get("wrongBook")
    if isinstance(raw_wrong, dict):
        for k, entry in raw_wrong.items():
            try:
                qid = int(k)
            except (TypeError, ValueError):
                continue
            if qid not in by_id or not isinstance(entry, dict):
                continue
            try:
                cnt = int(entry.get("count") or 0)
            except (TypeError, ValueError):
                continue
            if cnt < 1:
                continue
            state["wrongBook"][str(qid)] = {
                "count": cnt,
                "lastAt": int(entry.get("lastAt") or 0),
                "mastered": bool(entry.get("mastered", False)),
            }

    # 保持 records 与 wrongBook 一致
    for k, rec in state["records"].items():
        if rec["correct"]:
            if k in state["wrongBook"]:
                state["wrongBook"][k]["mastered"] = True
        else:
            if k not in state["wrongBook"]:
                state["wrongBook"][k] = {
                    "count": 1,
                    "lastAt": rec["ts"],
                    "mastered": False,
                }
            else:
                state["wrongBook"][k]["mastered"] = False

    raw_favs = raw.get("favorites")
    if isinstance(raw_favs, dict):
        for k, on in raw_favs.items():
            try:
                qid = int(k)
            except (TypeError, ValueError):
                continue
            if qid in by_id and bool(on):
                state["favorites"][str(qid)] = True

    prefs = state["prefs"]
    raw_prefs = raw.get("prefs") if isinstance(raw.get("prefs"), dict) else {}
    raw_filters = raw.get("filters") if isinstance(raw.get("filters"), dict) else {}

    chap = raw_prefs.get("chapter", raw_filters.get("chapter", "all"))
    if chap == "all":
        prefs["chapter"] = "all"
    else:
        try:
            chap_int = int(chap)
            prefs["chapter"] = chap_int if chap_int in chapter_nos else "all"
        except (TypeError, ValueError):
            prefs["chapter"] = "all"

    qtype = raw_prefs.get("type", raw_filters.get("type", "all"))
    prefs["type"] = qtype if qtype in _VALID_TYPES else "all"

    status = raw_prefs.get("status", raw_filters.get("status", "all"))
    prefs["status"] = status if status in _VALID_STATUSES else "all"

    prefs["wrongShowAll"] = bool(raw_prefs.get("wrongShowAll", raw.get("wrongShowAll", False)))
    prefs["autoNext"] = bool(raw_prefs.get("autoNext", raw.get("autoNext", False)))

    cur = raw_prefs.get("currentId", raw.get("currentId"))
    if cur is not None:
        try:
            cid = int(cur)
            prefs["currentId"] = cid if cid in by_id else None
        except (TypeError, ValueError):
            prefs["currentId"] = None

    return state


def load_user_state(user_id: str, data_root: Path | None = None) -> dict[str, Any]:
    bank = load_bank()
    path = _state_path(user_id, data_root)
    if not path.is_file():
        return _default_state()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return _default_state()
    return _sanitize_state(raw, bank)


def save_user_state(user_id: str, state: dict[str, Any], data_root: Path | None = None) -> None:
    path = _state_path(user_id, data_root)
    tmp = path.with_name(f"{path.name}.tmp-{uuid.uuid4().hex[:6]}")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def compute_stats(state: dict[str, Any], total_questions: int) -> dict[str, Any]:
    records = state["records"]
    done = len(records)
    correct = sum(1 for r in records.values() if r.get("correct"))
    wrong_entries = list(state["wrongBook"].values())
    wrong_unmastered = sum(1 for e in wrong_entries if not e.get("mastered"))
    wrong_total = len(wrong_entries)
    accuracy = round((correct / done) * 100) if done else 0
    return {
        "total": total_questions,
        "done": done,
        "correct": correct,
        "accuracy": accuracy,
        "wrong_unmastered": wrong_unmastered,
        "wrong_total": wrong_total,
        "favorites": len(state["favorites"]),
    }


def _public_question(q: dict[str, Any]) -> dict[str, Any]:
    """返回不含标准答案与解析的题目，防刷题前剧透。"""
    return {
        "id": q["id"],
        "type": q["type"],
        "subject": q["subject"],
        "chapterNo": q["chapterNo"],
        "chapter": q["chapter"],
        "knowledge": q["knowledge"],
        "kpDirection": q["kpDirection"],
        "kpPrefix": q["kpPrefix"],
        "source": q["source"],
        "isMock": q["isMock"],
        "stem": q["stem"],
        "options": q["options"],
        "optionLabels": q["optionLabels"],
        "explanationTags": q["explanationTags"],
    }


def _revealed_entry(q: dict[str, Any]) -> dict[str, Any]:
    return {
        "answer": q["answer"],
        "explanation": q["explanation"],
        "explanationTags": q["explanationTags"],
    }


def build_bank_payload(user_id: str, data_root: Path | None = None) -> dict[str, Any]:
    bank = load_bank()
    state = load_user_state(user_id, data_root)
    revealed: dict[str, dict[str, Any]] = {}
    for k in state["records"]:
        qid = int(k)
        q = bank["by_id"].get(qid)
        if q:
            revealed[k] = _revealed_entry(q)
    return {
        "ok": True,
        "bank_id": bank["bank_id"],
        "title": bank["title"],
        "source_note": bank["source_note"],
        "total_questions": bank["total_questions"],
        "chapters": bank["chapters"],
        "questions": [_public_question(q) for q in bank["questions"]],
        "revealed": revealed,
        "state": state,
        "stats": compute_stats(state, bank["total_questions"]),
    }


def _deterministic_error_id(user_id: str, qid: int) -> str:
    return f"err_pol517_{user_id}_{qid:03d}"


def _sync_global_error(
    user_id: str,
    q: dict[str, Any],
    selected: str,
    is_correct: bool,
    data_root: Path | None = None,
) -> None:
    """将题库错题按固定 ID 去重同步到全局 error_questions，重做答对时自动标为已攻克。"""
    db_path = app_db_path(data_root)
    if not db_path.is_file():
        return
    eid = _deterministic_error_id(user_id, q["id"])
    kp_titles = " / ".join(f"{k['title']}" for k in (q.get("knowledge") or []) if k.get("title"))
    node_id = _SUBJECT_NODE_MAP.get(q["subject"], "pol_hat")
    con = connect(db_path)
    try:
        user_exists = con.execute("SELECT 1 FROM users WHERE user_id=?", (user_id,)).fetchone()
        if not user_exists:
            return
        existing = con.execute(
            "SELECT error_id, strike_pass_count FROM error_questions WHERE error_id=?",
            (eid,),
        ).fetchone()
        if is_correct:
            if existing:
                con.execute(
                    """UPDATE error_questions
                       SET strike_pass_count = strike_pass_count + 1,
                           status = 'graduated'
                       WHERE error_id = ?""",
                    (eid,),
                )
                con.commit()
            return

        wrong_proc = f"误选 {selected}，正确答案：{q['answer']}"
        diag = f"{q['subject']} · 第{q['chapterNo']:02d}章 {q['chapter']}" + (f" · {kp_titles}" if kp_titles else "")
        track = "A" if q["type"] == "单选" else "B"
        causes = json.dumps(
            [{"track": track, "cause": kp_titles or f"{q['chapter']}易混辨析"}],
            ensure_ascii=False,
        )
        if q["explanation"]:
            sol = f"正确答案：{q['answer']}\n" + "\n".join(q["explanation"])
        elif "帽子题" in (q.get("explanationTags") or []):
            sol = f"正确答案：{q['answer']}（帽子题，建议直接背记核心定位词）"
        else:
            sol = f"正确答案：{q['answer']}"

        if existing:
            con.execute(
                """UPDATE error_questions
                   SET user_wrong_process = ?,
                       breakpoint_diagnosis = ?,
                       error_causes_json = ?,
                       correct_solution_md = ?,
                       status = 'active',
                       created_at = ?
                   WHERE error_id = ?""",
                (wrong_proc, diag, causes, sol, now_iso(), eid),
            )
        else:
            con.execute(
                """INSERT INTO error_questions(
                       error_id, user_id, subject, node_id, stem_md, user_wrong_process,
                       breakpoint_diagnosis, error_causes_json, correct_solution_md,
                       socratic_hints_json, media_refs_json, strike_pass_count,
                       status, personal_ukb_gap_id, created_at
                   )
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,0,'active',NULL,?)""",
                (
                    eid,
                    user_id,
                    "politics",
                    node_id,
                    f"[帽子题库 #{q['id']:03d}] {q['stem']}",
                    wrong_proc,
                    diag,
                    causes,
                    sol,
                    "[]",
                    "[]",
                    now_iso(),
                ),
            )
        con.commit()
    finally:
        con.close()


def _normalize_selection(raw_selected: Any, q: dict[str, Any]) -> str:
    if isinstance(raw_selected, str):
        letters = [ch.upper() for ch in raw_selected.strip() if ch.strip()]
    elif isinstance(raw_selected, list):
        letters = [str(ch).strip().upper() for ch in raw_selected if str(ch).strip()]
    else:
        letters = []
    uniq = sorted(set(letters))
    sel = "".join(uniq)
    if not sel or not _LETTERS_RE.match(sel):
        raise ValueError("INVALID_SELECTION")
    if not all(ch in q["options"] for ch in sel):
        raise ValueError("INVALID_OPTION_KEY")
    if q["type"] == "单选" and len(sel) != 1:
        raise ValueError("SINGLE_CHOICE_ONLY")
    return sel


def submit_answer(
    user_id: str,
    question_id: int,
    raw_selected: Any,
    *,
    sync_global_error: bool = True,
    data_root: Path | None = None,
) -> dict[str, Any]:
    bank = load_bank()
    q = bank["by_id"].get(int(question_id))
    if not q:
        raise KeyError("QUESTION_NOT_FOUND")
    selected = _normalize_selection(raw_selected, q)
    is_correct = selected == q["answer"]
    now_ms = int(time.time() * 1000)

    state = load_user_state(user_id, data_root)
    key = str(q["id"])
    rec = {"selected": selected, "correct": is_correct, "ts": now_ms}
    state["records"][key] = rec

    if is_correct:
        if key in state["wrongBook"]:
            state["wrongBook"][key]["mastered"] = True
    else:
        prev = state["wrongBook"].get(key)
        state["wrongBook"][key] = {
            "count": int(prev["count"]) + 1 if prev and prev.get("count") else 1,
            "lastAt": now_ms,
            "mastered": False,
        }

    state["prefs"]["currentId"] = q["id"]
    save_user_state(user_id, state, data_root)

    if sync_global_error:
        _sync_global_error(user_id, q, selected, is_correct, data_root)

    return {
        "ok": True,
        "id": q["id"],
        "selected": selected,
        "correct": is_correct,
        "answer": q["answer"],
        "explanation": q["explanation"],
        "explanationTags": q["explanationTags"],
        "record": rec,
        "wrongEntry": state["wrongBook"].get(key),
        "stats": compute_stats(state, bank["total_questions"]),
    }


def redo_question(
    user_id: str,
    question_id: int,
    *,
    wrong_mode: bool = False,
    data_root: Path | None = None,
) -> dict[str, Any]:
    bank = load_bank()
    qid = int(question_id)
    if qid not in bank["by_id"]:
        raise KeyError("QUESTION_NOT_FOUND")
    state = load_user_state(user_id, data_root)
    if not wrong_mode:
        state["records"].pop(str(qid), None)
        save_user_state(user_id, state, data_root)
    return {
        "ok": True,
        "id": qid,
        "wrong_mode": bool(wrong_mode),
        "stats": compute_stats(state, bank["total_questions"]),
    }


def toggle_favorite(
    user_id: str,
    question_id: int,
    *,
    favorite: bool | None = None,
    data_root: Path | None = None,
) -> dict[str, Any]:
    bank = load_bank()
    qid = int(question_id)
    if qid not in bank["by_id"]:
        raise KeyError("QUESTION_NOT_FOUND")
    state = load_user_state(user_id, data_root)
    key = str(qid)
    next_val = (not bool(state["favorites"].get(key))) if favorite is None else bool(favorite)
    if next_val:
        state["favorites"][key] = True
    else:
        state["favorites"].pop(key, None)
    save_user_state(user_id, state, data_root)
    return {
        "ok": True,
        "id": qid,
        "favorite": next_val,
        "stats": compute_stats(state, bank["total_questions"]),
    }


def update_prefs(
    user_id: str,
    patch: dict[str, Any],
    *,
    data_root: Path | None = None,
) -> dict[str, Any]:
    bank = load_bank()
    state = load_user_state(user_id, data_root)
    merged = copy.deepcopy(state)
    merged["prefs"].update(patch or {})
    clean = _sanitize_state(merged, bank)
    save_user_state(user_id, clean, data_root)
    return {"ok": True, "prefs": clean["prefs"]}


def reset_progress(
    user_id: str,
    *,
    clear_favorites: bool = False,
    data_root: Path | None = None,
) -> dict[str, Any]:
    bank = load_bank()
    state = load_user_state(user_id, data_root)
    state["records"] = {}
    state["wrongBook"] = {}
    state["prefs"]["wrongShowAll"] = False
    if clear_favorites:
        state["favorites"] = {}
    save_user_state(user_id, state, data_root)

    # 同步清理该用户由帽子题库自动产生的错题记录，避免残留幽灵数据
    db_path = app_db_path(data_root)
    if db_path.is_file():
        con = connect(db_path)
        try:
            con.execute(
                "DELETE FROM error_questions WHERE user_id=? AND error_id LIKE ?",
                (user_id, f"err_pol517_{user_id}_%"),
            )
            con.commit()
        finally:
            con.close()

    return {
        "ok": True,
        "state": state,
        "stats": compute_stats(state, bank["total_questions"]),
    }


def import_legacy_state(
    user_id: str,
    raw_legacy: dict[str, Any],
    *,
    sync_global_error: bool = True,
    data_root: Path | None = None,
) -> dict[str, Any]:
    """合并导入旧版单文件本地刷题记录。"""
    bank = load_bank()
    incoming = _sanitize_state(raw_legacy, bank)
    current = load_user_state(user_id, data_root)

    imported_records = 0
    for k, rec in incoming["records"].items():
        prev = current["records"].get(k)
        if not prev or rec["ts"] >= prev.get("ts", 0):
            current["records"][k] = rec
            imported_records += 1

    imported_wrong = 0
    for k, entry in incoming["wrongBook"].items():
        prev = current["wrongBook"].get(k)
        if not prev:
            current["wrongBook"][k] = entry
            imported_wrong += 1
        else:
            prev["count"] = max(int(prev.get("count", 1)), int(entry.get("count", 1)))
            if entry["lastAt"] >= prev.get("lastAt", 0):
                prev["lastAt"] = entry["lastAt"]
                prev["mastered"] = entry["mastered"]
            imported_wrong += 1

    imported_favs = 0
    for k in incoming["favorites"]:
        if k not in current["favorites"]:
            imported_favs += 1
        current["favorites"][k] = True

    clean = _sanitize_state(current, bank)
    save_user_state(user_id, clean, data_root)

    if sync_global_error:
        for k, entry in clean["wrongBook"].items():
            q = bank["by_id"].get(int(k))
            if not q:
                continue
            rec = clean["records"].get(k)
            sel = rec["selected"] if rec else ""
            _sync_global_error(user_id, q, sel or "未选", bool(entry.get("mastered")), data_root)

    payload = build_bank_payload(user_id, data_root)
    payload["import_summary"] = {
        "imported_records": imported_records,
        "imported_wrong": imported_wrong,
        "imported_favorites": imported_favs,
    }
    return payload


def _load_politics_error_causes(user_id: str, data_root: Path | None = None) -> dict[str, Any]:
    """读取既有 error_questions 中的政治错题 A/B 轨道与错因分类统计。"""
    db_path = app_db_path(data_root)
    result = {
        "total_count": 0,
        "active_count": 0,
        "graduated_count": 0,
        "track_counts": {"A": 0, "B": 0, "other": 0},
        "top_causes": [],
    }
    if not db_path.is_file():
        return result
    con = connect(db_path)
    try:
        rows = con.execute(
            """SELECT status, error_causes_json
               FROM error_questions
               WHERE user_id=? AND subject='politics'""",
            (user_id,),
        ).fetchall()
    finally:
        con.close()

    cause_counts: dict[str, int] = {}
    for row in rows:
        result["total_count"] += 1
        if row["status"] == "graduated":
            result["graduated_count"] += 1
        else:
            result["active_count"] += 1
        try:
            causes = json.loads(row["error_causes_json"] or "[]")
        except ValueError:
            causes = []
        for item in causes:
            if not isinstance(item, dict):
                continue
            track = str(item.get("track") or "").upper()
            if track in ("A", "B"):
                result["track_counts"][track] += 1
            else:
                result["track_counts"]["other"] += 1
            label = str(item.get("cause") or "").strip()
            if label:
                cause_counts[label] = cause_counts.get(label, 0) + 1

    result["top_causes"] = [
        {"cause": k, "count": v}
        for k, v in sorted(cause_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:8]
    ]
    return result


def build_error_analytics(user_id: str, data_root: Path | None = None) -> dict[str, Any]:
    """按个人维度聚合帽子题 500 题库错题统计、章节/题型/考点分布、每日趋势与 A/B 错因分类。"""
    bank = load_bank()
    state = load_user_state(user_id, data_root)
    records = state["records"]
    wrong_book = state["wrongBook"]
    favorites = state["favorites"]

    total_q = bank["total_questions"]
    done = len(records)
    correct = sum(1 for r in records.values() if r.get("correct"))
    wrong_unique = len(wrong_book)
    wrong_unmastered = sum(1 for w in wrong_book.values() if not w.get("mastered"))
    wrong_mastered = wrong_unique - wrong_unmastered
    wrong_hits_total = sum(int(w.get("count") or 0) for w in wrong_book.values())
    accuracy = round((correct / done) * 100, 1) if done else 0.0
    mastery_rate = round((wrong_mastered / wrong_unique) * 100, 1) if wrong_unique else 0.0

    # 按题型与科目桶
    type_buckets: dict[str, dict[str, Any]] = {}
    for t in ("单选", "多选"):
        type_buckets[t] = {
            "type": t, "total": 0, "done": 0, "correct": 0,
            "wrong_unique": 0, "wrong_unmastered": 0, "wrong_hits": 0,
        }

    subj_order: list[str] = []
    subj_buckets: dict[str, dict[str, Any]] = {}
    chap_buckets: dict[int, dict[str, Any]] = {}
    for ch in bank["chapters"]:
        subj = ch["subject"]
        if subj not in subj_buckets:
            subj_order.append(subj)
            subj_buckets[subj] = {
                "subject": subj, "total": 0, "done": 0, "correct": 0,
                "wrong_unique": 0, "wrong_unmastered": 0, "wrong_hits": 0,
            }
        chap_buckets[int(ch["no"])] = {
            "no": int(ch["no"]),
            "subject": subj,
            "title": ch["title"],
            "total": int(ch["count"]),
            "done": 0,
            "correct": 0,
            "wrong_unique": 0,
            "wrong_unmastered": 0,
            "wrong_hits": 0,
        }

    kp_buckets: dict[str, dict[str, Any]] = {}
    daily_buckets: dict[str, dict[str, int]] = {}
    top_wrong_items: list[dict[str, Any]] = []

    for q in bank["questions"]:
        qid = q["id"]
        key = str(qid)
        qtype = q["type"]
        subj = q["subject"]
        cno = int(q["chapterNo"])

        if qtype not in type_buckets:
            type_buckets[qtype] = {
                "type": qtype, "total": 0, "done": 0, "correct": 0,
                "wrong_unique": 0, "wrong_unmastered": 0, "wrong_hits": 0,
            }
        type_buckets[qtype]["total"] += 1
        subj_buckets[subj]["total"] += 1

        rec = records.get(key)
        if rec:
            type_buckets[qtype]["done"] += 1
            subj_buckets[subj]["done"] += 1
            chap_buckets[cno]["done"] += 1
            if rec.get("correct"):
                type_buckets[qtype]["correct"] += 1
                subj_buckets[subj]["correct"] += 1
                chap_buckets[cno]["correct"] += 1
            ts_ms = int(rec.get("ts") or 0)
            if ts_ms > 0:
                day_str = datetime.datetime.fromtimestamp(ts_ms / 1000.0).strftime("%Y-%m-%d")
                db = daily_buckets.setdefault(day_str, {"done": 0, "correct": 0, "wrong": 0})
                db["done"] += 1
                if rec.get("correct"):
                    db["correct"] += 1
                else:
                    db["wrong"] += 1

        wb = wrong_book.get(key)
        if wb:
            cnt = int(wb.get("count") or 1)
            mastered = bool(wb.get("mastered", False))
            for b in (type_buckets[qtype], subj_buckets[subj], chap_buckets[cno]):
                b["wrong_unique"] += 1
                b["wrong_hits"] += cnt
                if not mastered:
                    b["wrong_unmastered"] += 1

            for kp in (q.get("knowledge") or []):
                kp_no = int(kp.get("no") or 0)
                kp_title = str(kp.get("title") or "").strip()
                if not kp_title:
                    continue
                kp_key = f"{kp_no}:{kp_title}"
                kb = kp_buckets.get(kp_key)
                if not kb:
                    kb = {
                        "kp_no": kp_no,
                        "title": kp_title,
                        "subject": subj,
                        "chapter_no": cno,
                        "chapter": q["chapter"],
                        "wrong_unique": 0,
                        "wrong_unmastered": 0,
                        "wrong_hits": 0,
                    }
                    kp_buckets[kp_key] = kb
                kb["wrong_unique"] += 1
                kb["wrong_hits"] += cnt
                if not mastered:
                    kb["wrong_unmastered"] += 1

            top_wrong_items.append({
                "id": qid,
                "type": qtype,
                "subject": subj,
                "chapterNo": cno,
                "chapter": q["chapter"],
                "stem": q["stem"],
                "knowledge": q["knowledge"],
                "wrong_count": cnt,
                "mastered": mastered,
                "last_at": int(wb.get("lastAt") or 0),
                "last_selected": rec["selected"] if rec else "",
            })

    def _finalize_bucket(b: dict[str, Any]) -> dict[str, Any]:
        d = b["done"]
        c = b["correct"]
        b["accuracy"] = round((c / d) * 100, 1) if d else 0.0
        b["error_rate"] = round(((d - c) / d) * 100, 1) if d else 0.0
        return b

    by_type = [_finalize_bucket(type_buckets[t]) for t in ("单选", "多选") if t in type_buckets]
    by_subject = [_finalize_bucket(subj_buckets[s]) for s in subj_order]
    by_chapter = [_finalize_bucket(chap_buckets[int(ch["no"])]) for ch in sorted(bank["chapters"], key=lambda x: int(x["no"]))]

    weakest_chapters = [
        c for c in sorted(
            by_chapter,
            key=lambda x: (-x["wrong_unmastered"], -x["wrong_hits"], -x["error_rate"], x["no"]),
        )
        if c["wrong_unique"] > 0
    ][:5]

    by_knowledge = sorted(
        kp_buckets.values(),
        key=lambda x: (-x["wrong_unmastered"], -x["wrong_hits"], -x["wrong_unique"], x["kp_no"]),
    )[:10]

    top_wrong_items.sort(key=lambda x: (x["mastered"], -x["wrong_count"], -x["last_at"], x["id"]))

    daily_trend = []
    for iso_day in sorted(daily_buckets.keys())[-14:]:
        db = daily_buckets[iso_day]
        acc = round((db["correct"] / db["done"]) * 100, 1) if db["done"] else 0.0
        daily_trend.append({
            "iso_date": iso_day,
            "date": iso_day[5:],
            "done": db["done"],
            "correct": db["correct"],
            "wrong": db["wrong"],
            "accuracy": acc,
        })

    error_cause_breakdown = _load_politics_error_causes(user_id, data_root)

    return {
        "ok": True,
        "bank_id": bank["bank_id"],
        "title": bank["title"],
        "summary": {
            "total_questions": total_q,
            "done": done,
            "correct": correct,
            "accuracy": accuracy,
            "wrong_unique": wrong_unique,
            "wrong_unmastered": wrong_unmastered,
            "wrong_mastered": wrong_mastered,
            "wrong_hits_total": wrong_hits_total,
            "mastery_rate": mastery_rate,
            "favorites": len(favorites),
        },
        "by_type": by_type,
        "by_subject": by_subject,
        "by_chapter": by_chapter,
        "weakest_chapters": weakest_chapters,
        "by_knowledge": by_knowledge,
        "top_wrong_questions": top_wrong_items[:15],
        "daily_trend": daily_trend,
        "error_cause_breakdown": error_cause_breakdown,
    }


def build_ai_summary(user_id: str, data_root: Path | None = None) -> dict[str, Any]:
    """供 ContextCompiler 注入学生数字孪生槽（Slot 3）的精简个人政治错题统计画像。"""
    analytics = build_error_analytics(user_id, data_root)
    return {
        "bank_title": analytics["title"],
        "summary": analytics["summary"],
        "by_type": [
            {"type": t["type"], "done": t["done"], "accuracy": t["accuracy"], "wrong_unmastered": t["wrong_unmastered"]}
            for t in analytics["by_type"]
        ],
        "weakest_chapters": [
            {
                "chapter": f"第{c['no']:02d}章 {c['title']}",
                "subject": c["subject"],
                "wrong_unmastered": c["wrong_unmastered"],
                "wrong_hits": c["wrong_hits"],
                "accuracy": c["accuracy"],
            }
            for c in analytics["weakest_chapters"][:3]
        ],
        "weakest_knowledge": [
            {"title": k["title"], "chapter": k["chapter"], "wrong_hits": k["wrong_hits"]}
            for k in analytics["by_knowledge"][:5]
        ],
        "cause_tracks": analytics["error_cause_breakdown"]["track_counts"],
    }
