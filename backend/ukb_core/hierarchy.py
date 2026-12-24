"""K1-K4 目录构建与 CategoryGuard 双盲门禁。"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from backend.ukb_core.domain_pack import (
    get_blind_preset,
    get_category_definition,
    load_domain_pack,
    now_iso,
    open_ukb,
    resolve_db_path,
)

ALL_CATEGORY_IDS = ("rules", "memory", "syllabus", "exams", "templates", "references")


class GuardResolution(dict):
    """简单可序列化的门禁解析结果。"""

    @property
    def excluded_categories(self) -> frozenset[str]:
        return frozenset(self["excluded_categories"])

    @property
    def include_trial(self) -> bool:
        return bool(self["include_trial"])


class CategoryGuard:
    """按 blind_presets 严格加严过滤；调用方只能叠加屏蔽，永不能放宽服务下限。"""

    def __init__(self, pack: dict | None = None, base_preset: str = "normal_study",
                 base_exclude: list[str] | None = None):
        self.pack = pack or load_domain_pack()
        self.presets = self.pack.get("blind_presets", {})
        if base_preset not in self.presets:
            base_preset = "normal_study"
        self.base_preset = base_preset
        base = self.presets.get(base_preset, {"exclude_categories": [], "include_trial": True})
        base_excluded = {str(x).strip().lower() for x in base.get("exclude_categories", []) if str(x).strip()}
        for x in base_exclude or []:
            base_excluded.add(str(x).strip().lower())
        self.base_excluded = frozenset(base_excluded)
        self.base_include_trial = bool(base.get("include_trial", True))

    def effective(self, preset: str | None = None, extra_exclude: list[str] | str | None = None,
                  include_trial: bool | None = None) -> GuardResolution:
        excluded = set(self.base_excluded)
        trial_ok = self.base_include_trial
        chosen = self.base_preset
        if preset:
            chosen = preset
            spec = self.presets.get(preset)
            if spec is None:
                # 未知预设按最严格处理，绝不降级
                excluded = set(ALL_CATEGORY_IDS)
                trial_ok = False
            else:
                for x in spec.get("exclude_categories", []):
                    excluded.add(str(x).strip().lower())
                trial_ok = trial_ok and bool(spec.get("include_trial", True))
        if extra_exclude:
            items = extra_exclude.split(",") if isinstance(extra_exclude, str) else list(extra_exclude)
            for x in items:
                s = str(x).strip().lower()
                if s:
                    excluded.add(s)
        if include_trial is not None:
            trial_ok = trial_ok and bool(include_trial)
        return GuardResolution({
            "preset": chosen,
            "excluded_categories": sorted(excluded),
            "include_trial": trial_ok,
        })

    def allowed_categories(self, preset: str | None = None,
                           extra_exclude: list[str] | str | None = None) -> set[str]:
        res = self.effective(preset, extra_exclude)
        return {c for c in ALL_CATEGORY_IDS if c not in res.excluded_categories}

    @staticmethod
    def out_of_scope(entry_id: str, excluded: frozenset[str] | set[str]) -> dict:
        return {
            "error": "OUT_OF_BLIND_SCOPE",
            "entry_id": entry_id,
            "excluded_categories": sorted(excluded),
            "message": "该知识大类在当前双盲模式下不可见",
        }


def classify_category(type_id: str, fields: dict | None = None,
                      tags: list[dict] | None = None, pack: dict | None = None) -> str:
    """将条目归入 K1 六大类：优先显式 category 标签/字段，其次类型与路径前缀映射。"""
    pack = pack or load_domain_pack()
    cats = get_category_definition(pack)
    for tag in tags or []:
        if isinstance(tag, dict):
            facet = tag.get("facet") or tag.get("facet_id") or ""
            slug = tag.get("tag") or tag.get("slug") or ""
        else:
            facet, _, slug = str(tag).partition(":")
        if facet == "category" and slug in cats:
            return slug
    fields = fields or {}
    for key in ("category", "category_id"):
        val = fields.get(key)
        if isinstance(val, str) and val in cats:
            return val
    candidate_paths = [fields.get("path"), fields.get("doc_path"), fields.get("file_path")]
    for p in candidate_paths:
        if isinstance(p, str):
            for cid, spec in cats.items():
                for prefix in spec.get("path_prefixes", []):
                    if p.startswith(prefix):
                        return cid
    for cid, spec in cats.items():
        if type_id in spec.get("types", []):
            return cid
    return "references"


def _entry_tags(con: sqlite3.Connection, entry_id: str) -> list[dict]:
    rows = con.execute(
        """SELECT t.facet_id AS facet, t.slug AS slug, t.label AS label
           FROM entry_tag et JOIN tag t ON t.tag_id = et.tag_id
           WHERE et.entry_id=? AND et.state='confirmed'""",
        (entry_id,),
    ).fetchall()
    return [{"facet": r["facet"], "slug": r["slug"], "label": r["label"]} for r in rows]


def _entry_conditions(con: sqlite3.Connection, rev_id: str) -> list[dict]:
    rows = con.execute(
        "SELECT key_id, op, value_json, unit, note FROM entry_condition WHERE rev_id=?", (rev_id,)
    ).fetchall()
    out = []
    for r in rows:
        try:
            val = json.loads(r["value_json"])
        except (TypeError, ValueError):
            val = r["value_json"]
        out.append({"key": r["key_id"], "op": r["op"], "value": val})
    return out


def entry_exam_cycle(conditions: list[dict]) -> int | None:
    for c in conditions:
        if c.get("key") == "exam_cycle" and c.get("op") == "eq":
            try:
                return int(c.get("value"))
            except (TypeError, ValueError):
                return None
    return None


def entry_matches_exam_cycle(conditions: list[dict], current_cycle: int | None) -> bool:
    """exam_cycle 过滤器：无年份限制的通用条目始终可见；带年份条目仅当前考季可见。"""
    if current_cycle is None:
        return True
    cyc = entry_exam_cycle(conditions)
    if cyc is None:
        return True
    return cyc == int(current_cycle)


def load_entry_bundle(con: sqlite3.Connection, entry_id: str, *,
                      pack: dict | None = None) -> dict | None:
    """读取条目完整视图（head 修订 + 标签 + 条件 + 来源）。"""
    row = con.execute(
        """SELECT e.entry_id, e.type_id, e.status, e.status_note, e.head_rev,
                  e.created_by, e.created_at, e.updated_at,
                  er.rev_id, er.rev_no, er.title, er.fields_json, er.char_count,
                  er.author, er.change_note, er.created_at AS rev_created_at
           FROM entry e JOIN entry_revision er ON er.rev_id = e.head_rev
           WHERE e.entry_id=?""",
        (entry_id,),
    ).fetchone()
    if row is None:
        return None
    try:
        fields = json.loads(row["fields_json"])
    except (TypeError, ValueError):
        fields = {}
    tags = _entry_tags(con, entry_id)
    conditions = _entry_conditions(con, row["rev_id"])
    sources = []
    for s in con.execute(
        """SELECT s.source_id, s.source_type_id, s.title, s.locator, s.grade,
                  es.role, es.locator_detail, es.excerpt
           FROM entry_source es JOIN source s ON s.source_id = es.source_id
           WHERE es.rev_id=? ORDER BY s.source_id""",
        (row["rev_id"],),
    ):
        sources.append(dict(s))
    category = classify_category(row["type_id"], fields, tags, pack)
    return {
        "entry_id": row["entry_id"], "type_id": row["type_id"], "status": row["status"],
        "status_note": row["status_note"], "rev_id": row["rev_id"], "rev_no": row["rev_no"],
        "title": row["title"], "fields": fields, "char_count": row["char_count"],
        "category": category, "tags": tags, "conditions": conditions,
        "sources": sources, "author": row["author"], "change_note": row["change_note"],
        "created_at": row["created_at"], "updated_at": row["updated_at"],
    }


def build_hierarchy(db_path_or_root: str | Path, out_dir: str | Path | None = None,
                    pack: dict | None = None) -> dict:
    """构建 K1 目录：生成 hierarchy/00-categories.md 与 manifest.json，返回校验结果。"""
    pack = pack or load_domain_pack()
    cats = get_category_definition(pack)
    db_path = resolve_db_path(db_path_or_root)
    out = Path(out_dir) if out_dir else db_path.parent / "hierarchy"
    out.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    category_map: dict[str, list[dict]] = {cid: [] for cid in cats}
    con = open_ukb(db_path, readonly=True)
    try:
        rows = con.execute(
            "SELECT entry_id FROM entry WHERE status IN ('active','trial') ORDER BY entry_id"
        ).fetchall()
        for r in rows:
            try:
                bundle = load_entry_bundle(con, r["entry_id"], pack=pack)
                if bundle is None:
                    errors.append(f"missing_bundle:{r['entry_id']}")
                    continue
                cid = bundle["category"]
                category_map.setdefault(cid, []).append({
                    "entry_id": bundle["entry_id"], "type_id": bundle["type_id"],
                    "title": bundle["title"], "status": bundle["status"],
                    "char_count": bundle["char_count"],
                    "exam_cycle": entry_exam_cycle(bundle["conditions"]),
                })
            except Exception as exc:  # pragma: no cover - 防御性聚合
                errors.append(f"{r['entry_id']}:{exc}")
    finally:
        con.close()

    manifest_categories = {}
    for cid, spec in cats.items():
        entries = category_map.get(cid, [])
        manifest_categories[cid] = {
            "category_id": cid,
            "label": spec.get("label", cid),
            "blind_default": spec.get("blind_default", ""),
            "entry_count": len(entries),
            "entries": entries,
        }
    lines = ["# 研途知识库 · 六大类目录", ""]
    lines.append(f"生成时间：{now_iso()}")
    lines.append("")
    for cid, info in manifest_categories.items():
        lines.append(f"## {cid} · {info['label']}")
        lines.append("")
        lines.append(f"- 条目数：{info['entry_count']}")
        for e in info["entries"]:
            cycle = f"（考季 {e['exam_cycle']}）" if e["exam_cycle"] else ""
            lines.append(f"  - `{e['entry_id']}` [{e['status']}] {e['title']}{cycle}")
        lines.append("")
    (out / "00-categories.md").write_text("\n".join(lines), encoding="utf-8")

    manifest = {
        "schema_version": "3.1",
        "pack_id": pack.get("pack_id", ""),
        "generated_at": now_iso(),
        "db_path": str(db_path),
        "categories": manifest_categories,
        "errors": errors,
    }
    (out / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return {
        "ok": not errors,
        "errors": errors,
        "out_dir": str(out),
        "categories_md": str(out / "00-categories.md"),
        "manifest_path": str(out / "manifest.json"),
        "manifest": manifest,
        "categories": manifest_categories,
    }
