"""领域数据包加载与 UKB 注册表注入（领域无关内核 + 外部领域包）。"""
from __future__ import annotations

import json
import sqlite3
from functools import lru_cache
from pathlib import Path
from typing import Any

from backend.settings import DEFAULT_PACK_PATH, DEFAULT_THRESHOLDS_PATH

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"

_TYPE_LABELS = [
    ("case", "案例", "一次完整任务、真题拆解或模考案例；摘要层供阅读，原文供核对", {"fields": {"summary": {"kind": "text", "required": True}}, "require_sources": False}),
    ("checklist", "检查清单", "审查、验收或考前核对清单", {"fields": {"title": {"kind": "text", "required": True}, "items": {"kind": "list", "required": True}}, "require_sources": False}),
    ("claim", "断言", "可被证实或证伪的判断", {"fields": {"statement": {"kind": "text", "required": True}}, "require_sources": True}),
    ("correction", "纠正", "对某个条目或常见错误的纠正", {"fields": {"target": {"kind": "text", "required": True}, "right": {"kind": "text", "required": True}}, "require_sources": False}),
    ("definition", "术语定义", "考纲术语、概念与定义", {"fields": {"term": {"kind": "text", "required": True}, "definition": {"kind": "text", "required": True}}, "require_sources": True}),
    ("document", "文档", "教材章节、讲义等长文档：摘要层 + 原文", {"fields": {"summary": {"kind": "text", "required": True}}, "require_sources": False}),
    ("failure_pattern", "失败模式", "顽固错因病灶：现象、原因与处理", {"fields": {"signature": {"kind": "text", "required": True}, "causes": {"kind": "list", "required": False}, "fixes": {"kind": "list", "required": False}}, "require_sources": False}),
    ("faq", "问答", "常见问题与回答", {"fields": {"question": {"kind": "text", "required": True}, "answer": {"kind": "text", "required": True}}, "require_sources": True}),
    ("lesson", "经验教训", "情境 → 风险 → 对策", {"fields": {"context": {"kind": "text", "required": False}, "risk": {"kind": "text", "required": False}, "fix": {"kind": "text", "required": True}}, "require_sources": False}),
    ("observation", "观察", "一次观察到的事实，尚未上升为规律", {"fields": {"statement": {"kind": "text", "required": True}}, "require_sources": False}),
    ("parameter", "参数/取值", "某个量的取值或范围", {"fields": {"value": {"kind": "text", "required": True}}, "require_sources": False}),
    ("procedure", "做法/流程", "步骤化解题方法或复习流程", {"fields": {"goal": {"kind": "text", "required": True}, "steps": {"kind": "list", "required": False}, "pitfalls": {"kind": "list", "required": False}}, "require_sources": False}),
    ("reference", "参考文献", "参考书、官方公告、考情底本索引", {"fields": {"citation": {"kind": "text", "required": True}}, "require_sources": True}),
    ("rule", "规则", "约束、禁则或必须项", {"fields": {"statement": {"kind": "text", "required": True}, "rationale": {"kind": "text", "required": False}}, "require_sources": False}),
    ("template", "模板片段", "可复用的短片段或出题骨架", {"fields": {"content": {"kind": "text", "required": True}}, "require_sources": False}),
]

_FACETS = [
    ("domain", "领域", "条目所属学科或业务领域。", 1, 1, 60000, 1),
    ("category", "大类", "K1 六大类归属：rules/memory/syllabus/exams/templates/references。", 0, 1, 60000, 2),
    ("topic", "主题", "条目讨论的主题或问题类别。每条至少一个。", 1, 0, 40000, 3),
    ("stage", "工作阶段", "条目适用于备考流程的哪个阶段。", 1, 1, 60000, 4),
    ("subject", "科目", "数学、英语、政治、专业课等科目归属。", 1, 0, 40000, 5),
    ("method", "方法", "所用的解题方法或复习策略。", 1, 0, 40000, 6),
    ("consumer", "使用方", "条目主要面向哪个 Agent 角色或审阅环节。", 1, 1, None, 7),
    ("rule_state", "规则状态", "个人教学规则的管理状态：pinned / disabled。", 0, 0, None, 8),
]

_RELATIONS = [
    ("supersedes", "取代", "被取代", 0, 1),
    ("contradicts", "矛盾", "矛盾", 1, 0),
    ("refines", "细化", "被细化", 0, 1),
    ("depends_on", "依赖", "被依赖", 0, 1),
    ("example_of", "是其示例", "示例", 0, 1),
    ("adapted_from", "改编自", "被改编为", 0, 1),
    ("duplicate_of", "重复于", "有重复", 0, 1),
    ("cites", "引用", "被引用", 0, 0),
    ("related", "相关", "相关", 1, 0),
]

_ROLES = [
    ("input", "输入/控制文件", "可直接复用的输入、控制、配置文件", 1),
    ("script", "脚本", "运行、前处理、后处理脚本", 1),
    ("config", "配置", "环境或作业配置", 1),
    ("structure", "题目结构文件", "题干结构、知识树定义（文本格式）", 1),
    ("parameter_file", "参数文件", "参数集与公式表", 1),
    ("data", "结果数据（小）", "汇总后的小体量结果表", 0),
    ("log", "日志摘录", "模考与练习过程记录摘录", 0),
    ("figure", "图", "结果图、示意图", 0),
    ("report", "报告/说明", "复盘报告、讲解说明", 0),
    ("fulltext", "全文", "教材、讲义、真题原文全文", 0),
    ("supplement", "补充材料", "真题答案、补充解析", 0),
    ("excerpt", "摘录", "原文的节选或转写文本", 0),
]

_FORMATS = [
    ("markdown", "Markdown 文档", ["*.md", "*.markdown"], "text", None, None),
    ("plain_text", "纯文本", ["*.txt", "*.rst"], "text", None, None),
    ("tabular_text", "表格文本", ["*.csv", "*.tsv"], "text", None, 5242880),
    ("structured_text", "结构化文本", ["*.json", "*.yaml", "*.yml", "*.xml"], "text", None, None),
    ("script", "脚本与源码", ["*.py", "*.js", "*.ts"], "text", None, None),
    ("input_text", "题目/模型输入文本", ["*.tex", "*.mmd"], "text", None, 5242880),
    ("log_text", "运行日志（文本）", ["*.log", "*.out", "*.err"], "text", None, 2097152),
    ("parameter_text", "公式表与参数集", ["*.param", "*.tbl"], "text", None, 10485760),
    ("pdf", "PDF 文档", ["*.pdf"], "pdf", "25504446", 31457280),
    ("png", "PNG 图片", ["*.png"], "binary", "89504e47", 5242880),
    ("jpeg", "JPEG 图片", ["*.jpg", "*.jpeg"], "binary", "ffd8ff", 5242880),
    ("svg", "SVG 矢量图", ["*.svg"], "text", None, 5242880),
]

_RISK_RULES = [
    ("ky-unverified-admission", "keyword", "未核实分数线", "flag", "涉及分数线/名额但缺少官方出处的陈述需核对后再用"),
    ("ky-secret", "regex", r"(?i)(api[_-]?key|password|token)\s*[:=]\s*\S{8,}", "quarantine", "疑似凭证或密钥片段"),
    ("ky-guaranteed-score", "keyword", "保过", "flag", "承诺保过类表述需人工复核"),
]

_CONSUMER_PROFILES = [
    ("agent", "默认 Agent 口径", {"catalog_limit": 30, "include_suggested_tags": False, "label": "默认 Agent 口径", "must_read": {}, "read_budget_chars": 12000, "read_max_entries": 3, "visible_statuses": ["active", "trial"]}),
    ("agent_wide", "宽口径（含已过时）", {"catalog_limit": 30, "include_suggested_tags": True, "label": "宽口径", "must_read": {}, "read_budget_chars": 12000, "read_max_entries": 5, "visible_statuses": ["active", "trial", "deprecated"]}),
    ("reviewer", "审核口径（全部状态）", {"include_suggested_tags": True, "label": "审核口径", "must_read": {}, "read_budget_chars": 60000, "visible_statuses": ["candidate", "trial", "active", "deprecated", "superseded", "revoked", "rejected", "quarantined"]}),
]


@lru_cache(maxsize=4)
def _load_json_cached(path_str: str, mtime_ns: int) -> dict:
    return json.loads(Path(path_str).read_text(encoding="utf-8"))


def load_domain_pack(path: str | Path | None = None) -> dict:
    """读取领域数据包（带 mtime 缓存失效）。"""
    p = Path(path) if path else DEFAULT_PACK_PATH
    return _load_json_cached(str(p.resolve()), p.stat().st_mtime_ns)


def load_advisory_thresholds(path: str | Path | None = None) -> dict:
    p = Path(path) if path else DEFAULT_THRESHOLDS_PATH
    return _load_json_cached(str(p.resolve()), p.stat().st_mtime_ns)


def apply_domain_pack(con: sqlite3.Connection, pack: dict | None = None) -> None:
    """把领域包注入 UKB 注册表（幂等 INSERT OR IGNORE）。"""
    pack = pack or load_domain_pack()
    registry = pack.get("registry", {})
    now = "2026-12-24T00:00:00+00:00"
    con.executemany(
        "INSERT OR IGNORE INTO reg_type(type_id,label,description,current_version,status) VALUES (?,?,?,1,'active')",
        [(t, label, desc) for t, label, desc, _schema in _TYPE_LABELS],
    )
    con.executemany(
        "INSERT OR IGNORE INTO reg_type_version(type_id,version,schema_json,created_at) VALUES (?,1,?,?)",
        [(t, json.dumps(schema, ensure_ascii=False), now) for t, _l, _d, schema in _TYPE_LABELS],
    )
    con.executemany(
        "INSERT OR IGNORE INTO reg_facet(facet_id,label,description,multi,governing,scope_budget_chars,ord,status) "
        "VALUES (?,?,?,?,?,?,?,'active')",
        _FACETS,
    )
    for key in registry.get("condition_keys", []):
        enum_json = json.dumps(key["enum_json"], ensure_ascii=False) if key.get("enum_json") is not None else None
        con.execute(
            "INSERT OR IGNORE INTO reg_condition_key(key_id,label,value_type,unit,enum_json,status) VALUES (?,?,?,?,?,'active')",
            (key["key_id"], key["label"], key["value_type"], key.get("unit"), enum_json),
        )
    for st in registry.get("source_types", []):
        con.execute(
            "INSERT OR IGNORE INTO reg_source_type(source_type_id,label,default_grade,status) VALUES (?,?,?,'active')",
            (st["source_type_id"], st["label"], int(st.get("default_grade", 0))),
        )
    con.executemany(
        "INSERT OR IGNORE INTO reg_relation(rel_id,label,inverse_label,symmetric,acyclic,status) VALUES (?,?,?,?,?,'active')",
        _RELATIONS,
    )
    con.executemany(
        "INSERT OR IGNORE INTO reg_artifact_role(role_id,label,description,default_reusable,formats_json,status) "
        "VALUES (?,?,?,?,NULL,'active')",
        _ROLES,
    )
    con.executemany(
        "INSERT OR IGNORE INTO reg_file_format(format_id,label,patterns_json,kind,magic_hex,max_bytes,status) "
        "VALUES (?,?,?,?,?,?,'active')",
        [(fid, label, json.dumps(pats, ensure_ascii=False), kind, magic, maxb)
         for fid, label, pats, kind, magic, maxb in _FORMATS],
    )
    con.executemany(
        "INSERT OR IGNORE INTO risk_rule(rule_id,match_kind,pattern,action,note,status) VALUES (?,?,?,?,?,'active')",
        _RISK_RULES,
    )
    for pid, label, spec in _CONSUMER_PROFILES:
        spec = dict(spec)
        spec["label"] = label
        con.execute(
            "INSERT OR IGNORE INTO consumer_profile(profile_id,spec_json,status) VALUES (?,?,'active')",
            (pid, json.dumps(spec, ensure_ascii=False)),
        )
    con.execute("INSERT OR REPLACE INTO schema_meta(key,value) VALUES ('schema_version','3.1')")
    con.execute("INSERT OR REPLACE INTO schema_meta(key,value) VALUES ('pack_id',?)", (pack.get("pack_id", ""),))


def init_ukb_database(db_path: str | Path, pack: dict | None = None, seed_registry: bool = True) -> Path:
    """幂等创建 UKB 内核 38 表并注入注册表种子。"""
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(path), timeout=30.0)
    try:
        con.execute("PRAGMA foreign_keys = ON")
        con.execute("PRAGMA journal_mode = WAL")
        con.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        if seed_registry:
            apply_domain_pack(con, pack)
        con.commit()
    finally:
        con.close()
    return path


def open_ukb(db_path: str | Path, readonly: bool = False) -> sqlite3.Connection:
    """打开 UKB 连接（只读模式使用 mode=ro URI，禁写）。"""
    path = Path(db_path).resolve()
    if readonly:
        con = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, timeout=30.0)
    else:
        con = sqlite3.connect(str(path), timeout=30.0)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    if not readonly:
        con.execute("PRAGMA journal_mode = WAL")
    con.execute("PRAGMA busy_timeout = 5000")
    return con


def resolve_db_path(root_or_db: str | Path) -> Path:
    """接受目录（其下 ukb.sqlite）或直接的 .sqlite 文件路径。"""
    p = Path(root_or_db)
    if p.suffix in (".sqlite", ".db") and p.is_file() or p.suffix in (".sqlite", ".db"):
        return p
    return p / "ukb.sqlite"


def now_iso() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def get_category_definition(pack: dict | None = None) -> dict[str, dict[str, Any]]:
    pack = pack or load_domain_pack()
    return {c["category_id"]: c for c in pack.get("categories", [])}


def get_blind_preset(preset_name: str, pack: dict | None = None) -> dict:
    pack = pack or load_domain_pack()
    presets = pack.get("blind_presets", {})
    if preset_name not in presets:
        raise KeyError(f"UNKNOWN_BLIND_PRESET:{preset_name}")
    return presets[preset_name]
