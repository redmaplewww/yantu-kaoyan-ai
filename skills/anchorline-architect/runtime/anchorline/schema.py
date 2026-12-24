"""Canonical data structures, status vocabularies, progress calculator, and schema validators for AnchorLine."""

from __future__ import annotations

import copy
import fnmatch
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import PurePosixPath
from typing import Any

SCHEMA_VERSION = 2
ANCHOR_DIR_NAME = ".anchorline"
BASELINE_FILE_NAME = "baseline.json"
DOCS_SUBDIR = "docs"
DIAGRAMS_SUBDIR = "diagrams"

DEFAULT_SANDBOX_WHITELIST = ["scratch/**", "playground/**", "tmp/**", "scripts/tmp/**"]

NODE_STATUSES = {
    "planned",      # 已规划，待开工
    "active",       # 当前进行中
    "implemented",  # 代码/功能已实现，待三线验真
    "verified",     # 代码+功能+产品三线证据齐备，已验真
    "blocked",      # 外部依赖或待确认决策阻塞
    "drifted",      # 检测到偏离锁定基线
    "polish",       # 已交付待优化（功能闭环，允许打磨，不再新增功能）
}

STATUS_BASE_PROGRESS = {
    "planned": 0,
    "blocked": 15,
    "active": 45,
    "drifted": 50,
    "polish": 70,
    "implemented": 75,
    "verified": 100,
}

STATUS_LABELS_ZH = {
    "planned": "待开发",
    "active": "进行中",
    "implemented": "已实现·待验真",
    "verified": "已验真",
    "blocked": "已阻塞",
    "drifted": "基线漂移",
    "polish": "已完成待优化",
}

USAGE_LOGIC_VERDICTS = {
    "PRESERVED": "产品使用逻辑未变（纯内部实现/修复）",
    "PLANNED_PROGRESSION": "按基线推进使用逻辑（符合既定路线）",
    "AMENDED_WITH_APPROVAL": "受控变更（已登记批准修订单 AMD-*）",
    "UNAPPROVED_USAGE_DRIFT": "擅自改变产品使用逻辑 / 路线漂移阻断",
}

PATH_COMPLIANCE_VERDICTS = {
    "COMPLIANT": "工作路径合格（8/8 门禁通过）",
    "WARN_NEEDS_SYNC": "工作路径基本受控（存在待同步项）",
    "NON_COMPLIANT_DRIFT_BLOCKED": "工作路径不合格（触发最高基线阻断）",
}

ID_PREFIXES = {
    "boundaries": "BND-",
    "milestones": "MS-",
    "product_nodes": "PRD-",
    "function_nodes": "FN-",
    "code_nodes": "CD-",
    "workflows": "WF-",
    "prompts": "PRM-",
    "annotations": "ANN-",
    "pending_amendments": "PAMD-",
    "evidence": "EVD-",
    "amendments": "AMD-",
    "change_audits": "CHG-",
}


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def canonical_json_bytes(obj: Any) -> bytes:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sha256_obj(obj: Any) -> str:
    return hashlib.sha256(canonical_json_bytes(obj)).hexdigest()


def sha256_text(text: str) -> str:
    normalized = text.replace("\r\n", "\n").strip()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def normalize_rel_path(path_str: str) -> str:
    cleaned = path_str.strip().replace("\\", "/")
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    return str(PurePosixPath(cleaned)) if cleaned and cleaned != "." else ""


def _glob_to_regex(pattern: str) -> str:
    parts = pattern.split("/")
    out: list[str] = []
    for idx, part in enumerate(parts):
        if part == "**":
            # Recursive wildcard: zero or more directory segments (may also match a file tail).
            out.append(".*" if idx == len(parts) - 1 else "(?:[^/]+/)*")
            continue
        seg = re.escape(part).replace(r"\*", "[^/]*").replace(r"\?", "[^/]")
        out.append(seg)
        if idx != len(parts) - 1:
            out.append("/")
    return "^" + "".join(out) + "$"


def path_matches_pattern(rel_path: str, pattern: str) -> bool:
    norm_path = normalize_rel_path(rel_path)
    norm_pat = normalize_rel_path(pattern)
    if not norm_path or not norm_pat:
        return False
    if norm_path == norm_pat:
        return True
    if "**" in norm_pat:
        if norm_pat.endswith("/**"):
            prefix = norm_pat[:-3].rstrip("/")
            return norm_path == prefix or norm_path.startswith(prefix + "/")
        return bool(re.match(_glob_to_regex(norm_pat), norm_path))
    if "*" in norm_pat or "?" in norm_pat:
        regex = "^" + re.escape(norm_pat).replace(r"\*", "[^/]*").replace(r"\?", "[^/]") + "$"
        return bool(re.match(regex, norm_path))
    # Directory prefix convenience
    return norm_path.startswith(norm_pat.rstrip("/") + "/")


def _normalize_dir(rel_dir: str) -> str:
    return normalize_rel_path(str(rel_dir or "")).strip("/")


def dir_matches_sandbox(rel_dir: str, sandbox_patterns: list[str] | tuple[str, ...]) -> bool:
    """True only when a whitelist pattern covers every file under ``rel_dir``.

    Conservative by design: suffix-only or single-level patterns (``00-Raw/*.pdf``,
    ``*.log``) never prune a directory, so non-sandbox files can never be silently skipped.
    """
    rel = _normalize_dir(rel_dir)
    if not rel:
        return False
    for raw in sandbox_patterns or []:
        pat = normalize_rel_path(str(raw or ""))
        if not pat:
            continue
        if pat == "**":
            return True
        if pat.endswith("/**"):
            prefix = pat[:-3].rstrip("/")
            if not prefix:
                return True
            if "**" in prefix:
                sub = prefix.strip("*/")
                if sub and (f"/{sub}/" in f"/{rel}/"):
                    return True
                continue
            if "*" in prefix or "?" in prefix or "[" in prefix:
                continue
            if rel == prefix or rel.startswith(prefix + "/"):
                return True
            continue
        if "*" in pat or "?" in pat or "[" in pat:
            continue
        if rel == pat or rel.startswith(pat + "/"):
            return True
    return False


def dir_can_match_any_pattern(rel_dir: str, patterns: list[str] | tuple[str, ...]) -> bool:
    """True when a file below ``rel_dir`` could still match at least one glob pattern."""
    rel = _normalize_dir(rel_dir)
    if not rel:
        return True
    dir_parts = rel.split("/")
    for raw in patterns or []:
        pat = normalize_rel_path(str(raw or ""))
        if not pat:
            continue
        if "/" not in pat:
            if "**" in pat:
                return True
            continue
        pat_parts = pat.split("/")
        matched = True
        for index, part in enumerate(dir_parts):
            if index >= len(pat_parts):
                matched = "**" in pat_parts
                break
            target = pat_parts[index]
            if target == "**":
                return True
            has_glob = any(ch in target for ch in "*?[")
            if not (fnmatch.fnmatchcase(part, target) if has_glob else part == target):
                matched = False
                break
        if not matched:
            continue
        if len(dir_parts) >= len(pat_parts) and "**" not in pat_parts:
            continue
        return True
    return False


def compute_constitution_fingerprint(state: dict[str, Any]) -> str:
    """Fingerprint of all locked baseline contracts.

    ``meta.baseline_lock.fingerprint_version`` selects the payload generation. V1 (missing or < 2)
    is preserved byte-for-byte so repositories sealed before V2.1 keep validating without a re-lock.
    V2.1 additionally seals the blade-contract slots (PRD/FN invariants, anti-regression cases,
    test anchors, FN state machine, WF source anchors and PRM source/output bindings).
    """
    meta = state.get("meta", {}) if isinstance(state.get("meta"), dict) else {}
    lock = meta.get("baseline_lock", {}) if isinstance(meta.get("baseline_lock"), dict) else {}
    try:
        fingerprint_version = int(lock.get("fingerprint_version") or 1)
    except (TypeError, ValueError):
        fingerprint_version = 1
    v2 = fingerprint_version >= 2

    def _product(p: dict[str, Any]) -> dict[str, Any]:
        item = {
            "id": p.get("id"),
            "version": p.get("version", 1),
            "usage_logic": p.get("usage_logic", []),
            "public_entrypoints": p.get("public_entrypoints", []),
            "non_goals": p.get("non_goals", []),
        }
        if v2:
            item.update(
                {
                    "invariants": p.get("invariants", []),
                    "anti_regression_cases": p.get("anti_regression_cases", []),
                    "test_anchors": p.get("test_anchors", []),
                }
            )
        return item

    def _function(fn: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": fn.get("id"),
            "version": fn.get("version", 1),
            "inputs": fn.get("inputs", []),
            "outputs": fn.get("outputs", []),
            "state_transitions": fn.get("state_transitions", []),
            "failure_recovery": fn.get("failure_recovery", []),
            "product_ids": fn.get("product_ids", []),
            "workflow_ids": fn.get("workflow_ids", []),
            "prompt_ids": fn.get("prompt_ids", []),
            "invariants": fn.get("invariants", []),
            "anti_regression_cases": fn.get("anti_regression_cases", []),
            "test_anchors": fn.get("test_anchors", []),
        }

    def _workflow(w: dict[str, Any]) -> dict[str, Any]:
        item = {
            "id": w.get("id"),
            "version": w.get("version", 1),
            "steps": w.get("steps", []),
            "invariants": w.get("invariants", []),
            "anti_regression_cases": w.get("anti_regression_cases", []),
        }
        if v2:
            item.update(
                {
                    "source_anchor": w.get("source_anchor", {}),
                    "canonical_source_excerpt": w.get("canonical_source_excerpt", ""),
                }
            )
        return item

    def _prompt(prm: dict[str, Any]) -> dict[str, Any]:
        item = {
            "id": prm.get("id"),
            "version": prm.get("version", 1),
            "content_sha256": prm.get("content_sha256") or sha256_text(prm.get("canonical_text", "")),
            "must_keep_invariants": prm.get("must_keep_invariants", []),
            "must_never_patterns": prm.get("must_never_patterns", []),
            "anti_regression_cases": prm.get("anti_regression_cases", []),
        }
        if v2:
            item.update(
                {
                    "source_binding": prm.get("source_binding", {}),
                    "output_contract": prm.get("output_contract", ""),
                }
            )
        return item

    payload: dict[str, Any] = {
        "project_name": meta.get("project_name", ""),
        "one_liner": meta.get("one_liner", ""),
        "vision": meta.get("vision", ""),
        "boundaries": [
            {
                "id": b.get("id"),
                "rule": b.get("rule"),
                "forbidden_patterns": b.get("forbidden_patterns", []),
            }
            for b in state.get("boundaries", [])
            if b.get("locked", True)
        ],
        "locked_products": [_product(p) for p in state.get("product_nodes", []) if p.get("locked", False)],
        "locked_workflows": [_workflow(w) for w in state.get("workflows", []) if w.get("locked", False)],
        "locked_prompts": [_prompt(prm) for prm in state.get("prompts", []) if prm.get("locked", False)],
    }
    if v2:
        payload["locked_functions"] = [
            _function(fn) for fn in state.get("function_nodes", []) if fn.get("locked", False)
        ]
    return sha256_obj(payload)


def _stable_project_id(seed: str) -> str:
    """Stable V2 project identifier: proj_<8 hex chars> derived from a stable seed."""
    digest = hashlib.sha256(seed.encode("utf-8")).hexdigest()[:8]
    return f"proj_{digest}"


def is_valid_project_id(value: Any) -> bool:
    return isinstance(value, str) and bool(re.fullmatch(r"proj_[0-9a-f]{8}", value.strip()))


def upgrade_baseline_in_memory(state: dict[str, Any]) -> dict[str, Any]:
    """Return a V2-complete copy of a possibly legacy baseline (never mutates the input).

    Legacy V1 baselines are migrated by filling ``meta.schema_version``, ``meta.project_id``,
    ``meta.sandbox_whitelist``, top-level ``annotations``/``pending_amendments`` and per-node
    ``anti_regression_cases``. A locked V1 constitution seal is re-sealed exactly once during the
    migration because the V2 fingerprint payload adds the anti-regression contract fields.
    """
    upgraded = copy.deepcopy(state) if isinstance(state, dict) else {}
    meta = upgraded.setdefault("meta", {})
    if not isinstance(meta, dict):
        meta = {}
        upgraded["meta"] = meta

    previous_schema = meta.get("schema_version")
    migrated = previous_schema != SCHEMA_VERSION

    for coll in (
        "boundaries",
        "milestones",
        "product_nodes",
        "function_nodes",
        "code_nodes",
        "workflows",
        "prompts",
        "annotations",
        "pending_amendments",
        "evidence",
        "amendments",
        "change_audits",
    ):
        current = upgraded.get(coll)
        if not isinstance(current, list):
            upgraded[coll] = []

    if not isinstance(upgraded.get("current_focus"), dict):
        upgraded["current_focus"] = {}

    existing_pid = str(meta.get("project_id") or "").strip()
    if not is_valid_project_id(existing_pid):
        meta["project_id"] = _stable_project_id(existing_pid or str(meta.get("project_name") or "anchorline"))

    whitelist = meta.get("sandbox_whitelist")
    if not isinstance(whitelist, list):
        # An explicit empty list is a deliberate choice and must be preserved; only a missing /
        # non-list value falls back to the default sandbox whitelist.
        meta["sandbox_whitelist"] = list(DEFAULT_SANDBOX_WHITELIST)

    lock = meta.get("baseline_lock")
    if not isinstance(lock, dict):
        meta["baseline_lock"] = {
            "locked": False,
            "locked_version": "",
            "locked_at": "",
            "locked_by": "",
            "constitution_sha256": "",
            "unlock_policy": "amendment_required",
        }

    for coll in ("workflows", "prompts"):
        for node in upgraded.get(coll, []):
            if isinstance(node, dict) and not isinstance(node.get("anti_regression_cases"), list):
                node["anti_regression_cases"] = []

    if migrated:
        meta["schema_version"] = SCHEMA_VERSION
        if meta.get("baseline_lock", {}).get("locked"):
            # One-time migration re-seal: V2 fingerprint includes anti_regression_cases.
            meta["baseline_lock"]["constitution_sha256"] = compute_constitution_fingerprint(upgraded)

    return upgraded


def create_empty_baseline(
    project_name: str,
    one_liner: str = "",
    vision: str = "",
    project_id: str | None = None,
    *,
    sandbox_whitelist: list[str] | None = None,
    product_design_philosophy: dict[str, Any] | None = None,
) -> dict[str, Any]:
    now = utc_now_iso()
    pid = project_id.strip() if isinstance(project_id, str) and project_id.strip() else ""
    if not pid:
        pid = _stable_project_id(project_name)
    if isinstance(sandbox_whitelist, list):
        whitelist = [str(p) for p in sandbox_whitelist if str(p).strip()]
    else:
        whitelist = list(DEFAULT_SANDBOX_WHITELIST)
    state: dict[str, Any] = {
        "meta": {
            "schema_version": SCHEMA_VERSION,
            "project_id": pid,
            "project_name": project_name,
            "one_liner": one_liner or f"{project_name} — 受最高基线约束的三线（产品·功能·代码）开发项目",
            "vision": vision or "以架构图与三维耦合契约为最高基线，杜绝开发意图变更与路线漂移。",
            "revision": 1,
            "baseline_version": "v1.0",
            "sandbox_whitelist": whitelist,
            "baseline_lock": {
                "locked": False,
                "locked_version": "",
                "locked_at": "",
                "locked_by": "",
                "constitution_sha256": "",
                "unlock_policy": "amendment_required",
            },
            "created_at": now,
            "updated_at": now,
        },
        "boundaries": [],
        "milestones": [],
        "product_nodes": [],
        "function_nodes": [],
        "code_nodes": [],
        "workflows": [],
        "prompts": [],
        "annotations": [],
        "current_focus": {
            "active_node_ids": [],
            "active_summary": "尚未认领开发节点（请先构建三线基线并锁定，再通过 focus 命令声明当前推进节点）",
            "editing_scope_paths": [],
            "intent_statement": "",
            "next_direction": {
                "immediate_next": ["完善产品(PRD)·功能(FN)·代码(CD)三维节点与工作流/提示词基线", "审阅架构图与配套文档后执行 lock 锁定最高基线"],
                "recommended_node_ids": [],
                "upcoming_milestone_id": "",
                "blockers": [],
            },
            "owner": "agent",
            "updated_at": now,
        },
        "pending_amendments": [],
        "evidence": [],
        "amendments": [],
        "change_audits": [],
    }
    if isinstance(product_design_philosophy, dict):
        state["product_design_philosophy"] = copy.deepcopy(product_design_philosophy)
    return state


def build_node_index(state: dict[str, Any]) -> dict[str, dict[str, Any]]:
    idx: dict[str, dict[str, Any]] = {}
    for coll in (
        "boundaries",
        "milestones",
        "product_nodes",
        "function_nodes",
        "code_nodes",
        "workflows",
        "prompts",
        "evidence",
        "amendments",
        "change_audits",
    ):
        for item in state.get(coll, []):
            item_id = item.get("id")
            if item_id:
                idx[item_id] = item
    return idx


def validate_baseline_state(state: dict[str, Any]) -> tuple[list[str], list[str]]:
    """Return (errors, warnings) for structural, coupling, and evidence integrity."""
    errors: list[str] = []
    warnings: list[str] = []

    meta = state.get("meta")
    if not isinstance(meta, dict):
        return ["缺少 meta 元数据对象"], []
    if meta.get("schema_version") != SCHEMA_VERSION:
        errors.append(f"不支持的 schema_version: {meta.get('schema_version')}（期望 {SCHEMA_VERSION}）")
    if not str(meta.get("project_name", "")).strip():
        errors.append("meta.project_name 不能为空")

    philosophy = state.get("product_design_philosophy")
    if philosophy is not None:
        if not isinstance(philosophy, dict):
            errors.append("product_design_philosophy 必须是对象")
        else:
            for list_key in ("core_principles", "feature_synthesis"):
                if list_key in philosophy and not isinstance(philosophy.get(list_key), list):
                    errors.append(f"product_design_philosophy.{list_key} 必须是数组")
            policy = philosophy.get("controlled_evolution_policy")
            if policy is not None:
                if not isinstance(policy, dict):
                    errors.append("product_design_philosophy.controlled_evolution_policy 必须是对象")
                elif "gates" in policy and not isinstance(policy.get("gates"), list):
                    errors.append("product_design_philosophy.controlled_evolution_policy.gates 必须是数组")

    def _items(coll: str) -> list[dict[str, Any]]:
        raw = state.get(coll, [])
        if not isinstance(raw, list):
            return []
        return [x for x in raw if isinstance(x, dict)]

    def _ensure_list_fields(coll: str, keys: tuple[str, ...]) -> None:
        raw = state.get(coll, [])
        if not isinstance(raw, list):
            return
        for node in raw:
            if not isinstance(node, dict):
                errors.append(f"{coll} 存在非对象条目（应为 dict）")
                continue
            nid = str(node.get("id", "<unknown>"))
            for key in keys:
                if key in node and node.get(key) is not None and not isinstance(node.get(key), list):
                    errors.append(f"{nid}: {key} 必须是数组")

    _ensure_list_fields(
        "product_nodes",
        (
            "usage_logic", "public_entrypoints", "non_goals", "acceptance_criteria", "depends_on",
            "invariants", "anti_regression_cases", "test_anchors",
        ),
    )
    _ensure_list_fields(
        "function_nodes",
        (
            "product_ids", "code_ids", "workflow_ids", "prompt_ids",
            "inputs", "outputs", "failure_recovery", "depends_on",
            "invariants", "anti_regression_cases", "test_anchors",
        ),
    )
    _ensure_list_fields(
        "code_nodes",
        (
            "owned_paths", "test_paths", "function_ids", "entrypoints",
            "allowed_dependencies", "forbidden_dependencies", "depends_on",
        ),
    )
    _ensure_list_fields("workflows", ("steps", "invariants", "anti_regression_cases"))
    _ensure_list_fields("prompts", ("input_variables", "must_keep_invariants", "must_never_patterns", "anti_regression_cases"))

    seen_ids: dict[str, str] = {}
    for coll, prefix in ID_PREFIXES.items():
        items = state.get(coll, [])
        if not isinstance(items, list):
            errors.append(f"{coll} 必须是数组")
            continue
        for item in items:
            if not isinstance(item, dict):
                errors.append(f"{coll} 存在非对象条目（应为 dict）")
                continue
            item_id = str(item.get("id", "")).strip()
            if not item_id:
                errors.append(f"{coll} 存在缺少 id 的条目")
                continue
            if not item_id.startswith(prefix):
                warnings.append(f"{coll} 条目 {item_id} 未使用推荐前缀 {prefix}")
            if item_id in seen_ids:
                errors.append(f"全局 ID 冲突: {item_id} 同时出现在 {seen_ids[item_id]} 与 {coll}")
            seen_ids[item_id] = coll

    # Check statuses and 3D coupling links
    prd_ids = {p["id"] for p in _items("product_nodes") if "id" in p}
    fn_ids = {f["id"] for f in _items("function_nodes") if "id" in f}
    cd_ids = {c["id"] for c in _items("code_nodes") if "id" in c}
    wf_ids = {w["id"] for w in _items("workflows") if "id" in w}
    prm_ids = {p["id"] for p in _items("prompts") if "id" in p}
    ms_ids = {m["id"] for m in _items("milestones") if "id" in m}
    all_work_ids = prd_ids | fn_ids | cd_ids

    # Evidence coverage map
    evd_by_target: dict[str, set[str]] = {}
    for evd in _items("evidence"):
        if not evd.get("passed", False):
            continue
        track = evd.get("track", "")
        for tid in evd.get("target_ids", []):
            evd_by_target.setdefault(tid, set()).add(track)

    for p in _items("product_nodes"):
        pid = p.get("id", "<unknown>")
        st = p.get("status", "planned")
        if st not in NODE_STATUSES:
            errors.append(f"{pid}: 非法状态 {st}")
        if not p.get("usage_logic"):
            warnings.append(f"{pid}: 尚未定义具体产品使用逻辑步骤 (usage_logic)")
        if p.get("milestone_id") and p["milestone_id"] not in ms_ids:
            errors.append(f"{pid}: 引用了不存在的里程碑 {p['milestone_id']}")
        if st == "verified" and "product" not in evd_by_target.get(pid, set()):
            warnings.append(f"{pid}: 标记为 verified 但缺少 passed 的 product 轨道验收证据 (EVD-*)")

    # Track orphan product nodes not realized by any function
    linked_prds_from_fn: set[str] = set()
    linked_cds_from_fn: set[str] = set()

    for fn in _items("function_nodes"):
        fid = fn.get("id", "<unknown>")
        st = fn.get("status", "planned")
        if st not in NODE_STATUSES:
            errors.append(f"{fid}: 非法状态 {st}")
        pids = fn.get("product_ids", [])
        cids = fn.get("code_ids", [])
        if not pids:
            warnings.append(f"{fid}: 功能节点未向上绑定任何产品节点 (product_ids 为空，存在无需求开发风险)")
        if not cids:
            warnings.append(f"{fid}: 功能节点未向下绑定任何代码模块 (code_ids 为空)")
        for ref_p in pids:
            if ref_p not in prd_ids:
                errors.append(f"{fid}: 引用了不存在的产品节点 {ref_p}")
            else:
                linked_prds_from_fn.add(ref_p)
        for ref_c in cids:
            if ref_c not in cd_ids:
                errors.append(f"{fid}: 引用了不存在的代码节点 {ref_c}")
            else:
                linked_cds_from_fn.add(ref_c)
        for ref_w in fn.get("workflow_ids", []):
            if ref_w not in wf_ids:
                errors.append(f"{fid}: 引用了不存在的工作流 {ref_w}")
        for ref_prm in fn.get("prompt_ids", []):
            if ref_prm not in prm_ids:
                errors.append(f"{fid}: 引用了不存在的系统提示词 {ref_prm}")
        if st == "verified" and "function" not in evd_by_target.get(fid, set()):
            warnings.append(f"{fid}: 标记为 verified 但缺少 passed 的 function 轨道验证证据 (EVD-*)")

    for pid in prd_ids - linked_prds_from_fn:
        warnings.append(f"{pid}: 产品节点尚未被任何功能节点 (FN-*) 承接实现")

    for cd in _items("code_nodes"):
        cid = cd.get("id", "<unknown>")
        st = cd.get("status", "planned")
        if st not in NODE_STATUSES:
            errors.append(f"{cid}: 非法状态 {st}")
        if not cd.get("owned_paths"):
            warnings.append(f"{cid}: 代码节点未声明归属路径 (owned_paths)")
        fids = cd.get("function_ids", [])
        for ref_f in fids:
            if ref_f not in fn_ids:
                errors.append(f"{cid}: 引用了不存在的功能节点 {ref_f}")
        if cid not in linked_cds_from_fn and not fids:
            warnings.append(f"{cid}: 孤立代码模块，未关联任何功能节点 (FN-*)")
        overlap = set(cd.get("allowed_dependencies", [])) & set(cd.get("forbidden_dependencies", []))
        if overlap:
            errors.append(f"{cid}: allowed_dependencies 与 forbidden_dependencies 冲突: {sorted(overlap)}")
        if st == "verified" and "code" not in evd_by_target.get(cid, set()):
            warnings.append(f"{cid}: 标记为 verified 但缺少 passed 的 code 轨道测试证据 (EVD-*)")

    # Cycle check on depends_on across work nodes
    dep_graph: dict[str, list[str]] = {}
    for coll in ("product_nodes", "function_nodes", "code_nodes"):
        for node in _items(coll):
            nid = node.get("id")
            if nid:
                deps = node.get("depends_on", [])
                for d in deps:
                    if d not in all_work_ids and d not in ms_ids:
                        errors.append(f"{nid}: depends_on 引用了不存在的节点 {d}")
                dep_graph[nid] = [d for d in deps if d in all_work_ids]

    visiting: set[str] = set()
    visited: set[str] = set()

    def dfs(nid: str) -> bool:
        visiting.add(nid)
        for nxt in dep_graph.get(nid, []):
            if nxt in visiting:
                return True
            if nxt not in visited and dfs(nxt):
                return True
        visiting.remove(nid)
        visited.add(nid)
        return False

    for nid in dep_graph:
        if nid not in visited and dfs(nid):
            errors.append(f"节点依赖图存在循环依赖，涉及节点: {nid}")
            break

    # Prompt hash sanity
    for prm in _items("prompts"):
        pid = prm.get("id", "<unknown>")
        txt = prm.get("canonical_text", "")
        if not txt.strip():
            warnings.append(f"{pid}: 系统提示词基线缺少 canonical_text 原文快照")
        recorded_hash = prm.get("content_sha256", "")
        actual_hash = sha256_text(txt)
        if recorded_hash and recorded_hash != actual_hash:
            errors.append(f"{pid}: content_sha256 与 canonical_text 实际哈希不一致")

    # V2 anti-regression cases contract (locked and unlocked nodes alike)
    for coll, label in (("workflows", "工作流"), ("prompts", "系统提示词")):
        for node in _items(coll):
            nid = node.get("id", "<unknown>")
            cases = node.get("anti_regression_cases", [])
            if not isinstance(cases, list):
                errors.append(f"{nid}: {label} anti_regression_cases 必须是数组")
                continue
            for idx, case in enumerate(cases):
                if not isinstance(case, dict):
                    errors.append(f"{nid}: anti_regression_cases[{idx}] 必须是对象")
                    continue
                if not str(case.get("scenario", "")).strip():
                    errors.append(f"{nid}: anti_regression_cases[{idx}] 缺少 scenario 反例场景")
                if not str(case.get("forbidden_behavior", "")).strip():
                    errors.append(f"{nid}: anti_regression_cases[{idx}] 缺少 forbidden_behavior 禁止行为")

    # V2.1 blade-contract slots on PRD-* and FN-*
    for coll, label in (("product_nodes", "产品节点"), ("function_nodes", "功能节点")):
        for node in _items(coll):
            nid = node.get("id", "<unknown>")
            for key in ("invariants", "test_anchors"):
                field = node.get(key)
                if field is None:
                    continue
                if not isinstance(field, list):
                    errors.append(f"{nid}: {label} {key} 必须是字符串数组")
                elif any(not isinstance(entry, str) for entry in field):
                    errors.append(f"{nid}: {label} {key} 必须只包含字符串")
            cases = node.get("anti_regression_cases", [])
            if cases is None:
                continue
            if not isinstance(cases, list):
                errors.append(f"{nid}: {label} anti_regression_cases 必须是对象数组")
                continue
            for idx, case in enumerate(cases):
                if not isinstance(case, dict):
                    errors.append(f"{nid}: anti_regression_cases[{idx}] 必须是对象")
                    continue
                if not str(case.get("scenario", "")).strip():
                    errors.append(f"{nid}: anti_regression_cases[{idx}] 缺少 scenario 反例场景")
                if not str(case.get("forbidden_behavior", "")).strip():
                    errors.append(f"{nid}: anti_regression_cases[{idx}] 缺少 forbidden_behavior 禁止行为")

    # V2 manual annotations (ANN-*)
    known_annotation_targets = (
        set(all_work_ids)
        | set(wf_ids)
        | set(prm_ids)
        | set(ms_ids)
        | {str(b.get("id")) for b in _items("boundaries") if b.get("id")}
        | {"GLOBAL", "product_design_philosophy"}
    )
    for ann in _items("annotations"):
        aid = str(ann.get("id", "<unknown>"))
        severity = ann.get("severity", "")
        if severity not in ("must_obey", "note"):
            errors.append(f"{aid}: severity 必须为 must_obey 或 note（当前: {severity!r}）")
        target_id = str(ann.get("target_id", "")).strip()
        if not target_id:
            errors.append(f"{aid}: 人工批注缺少 target_id")
        elif target_id not in known_annotation_targets:
            errors.append(f"{aid}: target_id {target_id} 不存在于任何已知节点，也不是 GLOBAL")
        if not str(ann.get("content", "")).strip():
            errors.append(f"{aid}: 人工批注 content 不能为空")

    # V2 pending amendment state machine records (PAMD-*)
    for pamd in _items("pending_amendments"):
        pid = str(pamd.get("id", "<unknown>"))
        status = pamd.get("status", "")
        if status not in ("pending", "approved", "rejected"):
            errors.append(f"{pid}: status 必须为 pending / approved / rejected（当前: {status!r}）")
        if not str(pamd.get("collection", "")).strip():
            errors.append(f"{pid}: 待审变更单缺少 collection")
        if not str(pamd.get("target_id", "")).strip():
            errors.append(f"{pid}: 待审变更单缺少 target_id")
        if not isinstance(pamd.get("proposed_patch"), dict) or not pamd.get("proposed_patch"):
            errors.append(f"{pid}: 待审变更单缺少非空 proposed_patch")
        if not str(pamd.get("reason", "")).strip():
            errors.append(f"{pid}: 待审变更单缺少变更原因 reason")
        if not str(pamd.get("usage_logic_impact", "")).strip():
            errors.append(f"{pid}: 待审变更单缺少产品使用逻辑影响说明 usage_logic_impact")

    # Constitution hash check when locked
    lock = meta.get("baseline_lock", {})
    if lock.get("locked"):
        expected_fp = compute_constitution_fingerprint(state)
        if lock.get("constitution_sha256") and lock["constitution_sha256"] != expected_fp:
            errors.append(
                "最高基线锁指纹不匹配 (constitution_sha256 失配)：存在未经受控修订单 (AMD-*) 擅自修改的锁定基线字段！"
            )

    return errors, warnings


def compute_progress_and_direction(state: dict[str, Any]) -> dict[str, Any]:
    """Compute transparent multi-dimensional progress %, verified %, active focus, and topological next steps."""
    evd_by_target: dict[str, set[str]] = {}
    for evd in state.get("evidence", []):
        if evd.get("passed", False):
            for tid in evd.get("target_ids", []):
                evd_by_target.setdefault(tid, set()).add(evd.get("track", ""))

    def dim_metrics(items: list[dict[str, Any]], required_track: str) -> dict[str, Any]:
        total = len(items)
        if total == 0:
            return {
                "total": 0,
                "score_pct": 0.0,
                "verified_pct": 0.0,
                "implemented_or_verified_pct": 0.0,
                "counts": {k: 0 for k in NODE_STATUSES},
                "node_scores": {},
            }
        counts = {k: 0 for k in NODE_STATUSES}
        score_sum = 0.0
        verified_count = 0
        impl_count = 0
        node_scores: dict[str, float] = {}
        for item in items:
            nid = item.get("id", "")
            st = item.get("status", "planned")
            counts[st] = counts.get(st, 0) + 1
            override = item.get("progress_override")
            if isinstance(override, (int, float)) and st not in ("verified", "planned"):
                raw = max(0.0, min(95.0, float(override)))
            else:
                raw = float(STATUS_BASE_PROGRESS.get(st, 0))
            # Honest gate: if marked verified without passing evidence on required track, cap at 85%
            has_track_evd = required_track in evd_by_target.get(nid, set())
            if st == "verified":
                if has_track_evd:
                    verified_count += 1
                    impl_count += 1
                    raw = 100.0
                else:
                    impl_count += 1
                    raw = 85.0
            elif st == "implemented":
                impl_count += 1
            node_scores[nid] = round(raw, 1)
            score_sum += raw

        return {
            "total": total,
            "score_pct": round(score_sum / total, 1),
            "verified_pct": round((verified_count / total) * 100.0, 1),
            "implemented_or_verified_pct": round((impl_count / total) * 100.0, 1),
            "counts": counts,
            "node_scores": node_scores,
        }

    prd_m = dim_metrics(state.get("product_nodes", []), "product")
    fn_m = dim_metrics(state.get("function_nodes", []), "function")
    cd_m = dim_metrics(state.get("code_nodes", []), "code")

    # Weighted overall: Product 30%, Function 35%, Code 35% (normalized over populated dimensions)
    weights = [("product", prd_m, 0.30), ("function", fn_m, 0.35), ("code", cd_m, 0.35)]
    active_weights = [(name, m, w) for name, m, w in weights if m["total"] > 0]
    if active_weights:
        w_sum = sum(w for _, _, w in active_weights)
        overall_pct = round(sum(m["score_pct"] * w for _, m, w in active_weights) / w_sum, 1)
        overall_verified_pct = round(sum(m["verified_pct"] * w for _, m, w in active_weights) / w_sum, 1)
        overall_impl_pct = round(
            sum(m["implemented_or_verified_pct"] * w for _, m, w in active_weights) / w_sum, 1
        )
    else:
        overall_pct = 0.0
        overall_verified_pct = 0.0
        overall_impl_pct = 0.0

    # Milestone progress
    all_nodes = (
        state.get("product_nodes", [])
        + state.get("function_nodes", [])
        + state.get("code_nodes", [])
    )
    all_scores = {
        **prd_m["node_scores"],
        **fn_m["node_scores"],
        **cd_m["node_scores"],
    }
    milestone_summaries: list[dict[str, Any]] = []
    for ms in sorted(state.get("milestones", []), key=lambda x: x.get("order", 999)):
        ms_id = ms.get("id", "")
        ms_nodes = [n for n in all_nodes if n.get("milestone_id") == ms_id]
        if ms_nodes:
            ms_pct = round(sum(all_scores.get(n["id"], 0.0) for n in ms_nodes) / len(ms_nodes), 1)
            verified_n = sum(1 for n in ms_nodes if all_scores.get(n["id"], 0.0) >= 100.0)
        else:
            ms_pct = 100.0 if ms.get("status") == "completed" else 0.0
            verified_n = 0
        milestone_summaries.append(
            {
                "id": ms_id,
                "title": ms.get("title", ""),
                "status": ms.get("status", "planned"),
                "target_date": ms.get("target_date", ""),
                "goal": ms.get("goal", ""),
                "node_count": len(ms_nodes),
                "verified_count": verified_n,
                "progress_pct": ms_pct,
            }
        )

    # Topological Next-Step Engine: find nodes whose dependencies are implemented/verified and aren't done yet
    done_like = {"implemented", "verified"}
    status_by_id = {n["id"]: n.get("status", "planned") for n in all_nodes if "id" in n}
    ms_order = {m["id"]: m.get("order", 999) for m in state.get("milestones", []) if "id" in m}

    ready_candidates: list[dict[str, Any]] = []
    blocked_nodes: list[dict[str, Any]] = []
    drifted_nodes: list[dict[str, Any]] = []
    needs_verification: list[dict[str, Any]] = []

    for node in all_nodes:
        nid = node.get("id", "")
        st = node.get("status", "planned")
        deps = [d for d in node.get("depends_on", []) if d in status_by_id]
        unmet_deps = [d for d in deps if status_by_id.get(d) not in done_like]
        if st == "drifted":
            drifted_nodes.append({"id": nid, "title": node.get("title", ""), "reason": "节点处于基线漂移状态，需优先对齐修复"})
        elif st == "blocked":
            blocked_nodes.append({"id": nid, "title": node.get("title", ""), "unmet_deps": unmet_deps})
        elif st == "implemented":
            needs_verification.append({"id": nid, "title": node.get("title", "")})
        elif st in ("active", "planned") and not unmet_deps:
            ready_candidates.append(
                {
                    "id": nid,
                    "title": node.get("title", ""),
                    "status": st,
                    "milestone_order": ms_order.get(node.get("milestone_id", ""), 999),
                }
            )

    ready_candidates.sort(key=lambda x: (0 if x["status"] == "active" else 1, x["milestone_order"], x["id"]))

    # Coupled blast radius of current active focus
    focus = copy.deepcopy(state.get("current_focus", {}))
    active_ids = set(focus.get("active_node_ids", []))
    coupled_prd: set[str] = set()
    coupled_fn: set[str] = set()
    coupled_cd: set[str] = set()
    coupled_wf: set[str] = set()
    coupled_prm: set[str] = set()

    for fn in state.get("function_nodes", []):
        fid = fn.get("id", "")
        fn_prds = set(fn.get("product_ids", []))
        fn_cds = set(fn.get("code_ids", []))
        if fid in active_ids or (fn_prds & active_ids) or (fn_cds & active_ids):
            coupled_fn.add(fid)
            coupled_prd.update(fn_prds)
            coupled_cd.update(fn_cds)
            coupled_wf.update(fn.get("workflow_ids", []))
            coupled_prm.update(fn.get("prompt_ids", []))

    for p in state.get("product_nodes", []):
        if p.get("id") in active_ids:
            coupled_prd.add(p["id"])
    for c in state.get("code_nodes", []):
        if c.get("id") in active_ids:
            coupled_cd.add(c["id"])
            coupled_fn.update(c.get("function_ids", []))

    return {
        "overall_pct": overall_pct,
        "overall_verified_pct": overall_verified_pct,
        "overall_implemented_pct": overall_impl_pct,
        "dimensions": {
            "product": prd_m,
            "function": fn_m,
            "code": cd_m,
        },
        "milestones": milestone_summaries,
        "focus_coupling": {
            "active_node_ids": sorted(active_ids),
            "product_ids": sorted(coupled_prd),
            "function_ids": sorted(coupled_fn),
            "code_ids": sorted(coupled_cd),
            "workflow_ids": sorted(coupled_wf),
            "prompt_ids": sorted(coupled_prm),
        },
        "recommended_next": ready_candidates[:6],
        "needs_verification": needs_verification[:6],
        "drifted_nodes": drifted_nodes,
        "blocked_nodes": blocked_nodes,
    }
