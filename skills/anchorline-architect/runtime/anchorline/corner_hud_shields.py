"""Per-session impact propagation and anti-drift shields for the multi-session corner HUD."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .corner_hud_parity import boundary_hits, forbidden_dependency_hits
from .schema import normalize_rel_path, path_matches_pattern

LOCAL_SESSION_ID = "__local__"
ALL_SESSIONS_ID = "__all__"
_DRIFT = ("LIVE_DRIFT_DETECTED", "SOURCE_MISSING", "SYMBOL_MISSING", "SYNTAX_ERROR")


def _owned_patterns(node: dict[str, Any]) -> list[str]:
    return [str(p) for p in list(node.get("owned_paths") or []) + list(node.get("test_paths") or []) if str(p).strip()]
def map_code_ids(paths: list[str] | set[str], state: dict[str, Any]) -> dict[str, list[str]]:
    """Map each changed file to the CD-* modules owning (or testing) that path."""
    code_nodes = state.get("code_nodes") or []
    mapping: dict[str, list[str]] = {}
    for path in sorted({normalize_rel_path(p) for p in paths if normalize_rel_path(p)}):
        mapping[path] = sorted(
            {
                str(cd.get("id"))
                for cd in code_nodes
                if isinstance(cd, dict) and cd.get("id")
                and any(path_matches_pattern(path, pat) for pat in _owned_patterns(cd))
            }
        )
    return mapping

def impacted_nodes(paths: list[str] | set[str], state: dict[str, Any]) -> dict[str, list[str]]:
    """CD -> FN -> PRD propagation plus direct WF/PRM bindings touched by this session only."""
    path_set = {normalize_rel_path(p) for p in paths if normalize_rel_path(p)}
    code_nodes = [cd for cd in state.get("code_nodes") or [] if isinstance(cd, dict) and cd.get("id")]
    cd_ids = {cid for values in map_code_ids(path_set, state).values() for cid in values}
    fn_nodes = [fn for fn in state.get("function_nodes") or [] if isinstance(fn, dict) and fn.get("id")]
    fn_ids = {
        str(fn.get("id"))
        for fn in fn_nodes
        if str(fn.get("id")) in {str(x) for cid in cd_ids for cd in code_nodes if str(cd.get("id")) == cid for x in cd.get("function_ids") or []}
        or set(fn.get("code_ids") or []) & cd_ids
    }
    prd_ids: set[str] = set()
    for fn in fn_nodes:
        if str(fn.get("id")) in fn_ids:
            prd_ids.update(str(x) for x in fn.get("product_ids") or [])
    wf_ids = {
        str(wf.get("id"))
        for wf in state.get("workflows") or []
        if isinstance(wf, dict) and normalize_rel_path(((wf.get("source_anchor") or {}).get("path") or "")) in path_set
    }
    prm_ids = {
        str(pr.get("id"))
        for pr in state.get("prompts") or []
        if isinstance(pr, dict) and normalize_rel_path(((pr.get("source_binding") or {}).get("path") or "")) in path_set
    }
    return {
        "code_ids": sorted(cd_ids),
        "function_ids": sorted(fn_ids),
        "product_ids": sorted(prd_ids),
        "workflow_ids": sorted(wf_ids),
        "prompt_ids": sorted(prm_ids),
    }

def decorate_changed_files(changed_files: dict[str, Any], state: dict[str, Any]) -> list[dict[str, Any]]:
    """Normalize the per-session ledger into the list shape consumed by the HUD views."""
    mapping = map_code_ids(set((changed_files or {}).keys()), state)
    rows: list[dict[str, Any]] = []
    for path in sorted(changed_files or {}):
        entry = changed_files[path] if isinstance(changed_files[path], dict) else {}
        rows.append(
            {
                "path": path,
                "status": str(entry.get("status", "M")),
                "additions": int(entry.get("additions", 0) or 0),
                "deletions": int(entry.get("deletions", 0) or 0),
                "updated_at": str(entry.get("updated_at", "")),
                "sha": str(entry.get("sha", "")),
                "mapped_code_ids": mapping.get(path, []),
            }
        )
    return rows

def build_usage_shield(
    state: dict[str, Any],
    paths: list[str] | set[str],
    impacted: dict[str, list[str]],
    hits: list[str],
    base_changed_files: list[dict[str, Any]] | None = None,
    ref: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Product usage-logic shield: locked PRD public entrypoints and BND-* redlines."""
    prd_by_id = {str(p.get("id")): p for p in state.get("product_nodes") or [] if isinstance(p, dict)}
    touched_prds = set(impacted.get("product_ids") or [])
    locked_touched = sorted(pid for pid in touched_prds if bool(prd_by_id.get(pid, {}).get("locked")))
    path_set = {normalize_rel_path(p) for p in paths}
    entry_breaks: list[str] = []
    for entry in base_changed_files or []:
        if not isinstance(entry, dict) or normalize_rel_path(str(entry.get("path", ""))) not in path_set:
            continue
        for surface in entry.get("surface_changes") or []:
            text = str(surface)
            if "移除/变更公共签名" not in text:
                continue
            for pid in locked_touched:
                for public in prd_by_id.get(pid, {}).get("public_entrypoints") or []:
                    symbol = str(public).split(":")[-1].strip()
                    if symbol and symbol in text:
                        entry_breaks.append(f"锁定产品节点 {pid} 公共入口 `{public}` 被改动: {text}")
    current_version = str((state.get("meta") or {}).get("baseline_version", "v1.0"))
    ref_drift = [item for item in (ref or {}).get("drifted_items") or [] if isinstance(item, dict)]
    ref_note = "；".join(f"{item.get('id', '')}: {item.get('diagnosis', '')}" for item in ref_drift[:3])
    amended = {
        str(tid)
        for amd in state.get("amendments") or []
        if isinstance(amd, dict) and amd.get("baseline_version_to") == current_version
        for tid in amd.get("target_ids") or []
    }
    uncovered = [pid for pid in locked_touched if pid not in amended]
    if hits:
        return {
            "status": "FAIL",
            "title": "产品使用逻辑",
            "label": "● 擅自漂移",
            "detail": "；".join((hits + ([ref_note] if ref_note else []))[:3]),
            "drifted_items": ref_drift + entry_breaks,
            "locked_prd_ids": locked_touched,
        }
    if ref_drift and not entry_breaks:
        return {
            "status": "WARN",
            "title": "产品使用逻辑",
            "label": f"◐ 参照漂移({len(ref_drift)})",
            "detail": ref_note,
            "drifted_items": ref_drift,
            "locked_prd_ids": locked_touched,
        }
    if entry_breaks:
        detail = "；".join(entry_breaks[:3])
        if ref_note:
            detail += "；" + ref_note
        if all(pid in amended for pid in locked_touched):
            return {
                "status": "PASS",
                "title": "产品使用逻辑",
                "label": "● 受控推进",
                "detail": f"受保护入口变更已关联当前版本修订单 ({current_version})",
                "drifted_items": entry_breaks + ref_drift,
                "locked_prd_ids": locked_touched,
            }
        return {
            "status": "WARN",
            "title": "产品使用逻辑",
            "label": f"◐ 待拍板({len(uncovered) or len(entry_breaks)})",
            "detail": detail,
            "drifted_items": entry_breaks + ref_drift,
            "locked_prd_ids": locked_touched,
        }
    if touched_prds:
        active = [pid for pid in sorted(touched_prds) if prd_by_id.get(pid, {}).get("status") in ("planned", "active")]
        detail = (
            f"沿既定路线推进产品节点 {active}，未破坏锁定公共入口或红线"
            if active
            else "内部实现演进，锁定公共入口与红线均未变化"
        )
        return {"status": "PASS", "title": "产品使用逻辑", "label": "● 受控推进", "detail": detail, "locked_prd_ids": locked_touched}
    return {"status": "PASS", "title": "产品使用逻辑", "label": "● 未变", "detail": "本会话未触碰任何产品节点或红线", "locked_prd_ids": []}

def build_ref_shield(
    paths: list[str] | set[str],
    forensics: dict[str, Any] | None,
    *,
    all_view: bool = False,
) -> dict[str, Any]:
    """Workflow/prompt reference shield, scoped to this session's own bound-file edits."""
    path_set = {normalize_rel_path(p) for p in paths}
    data = forensics or {}
    reports: list[dict[str, Any]] = []
    for prompt in data.get("prompts") or []:
        bind = normalize_rel_path(str(prompt.get("source_path", "")))
        if all_view or (bind and bind in path_set):
            reports.append(prompt)
    for workflow in data.get("workflows") or []:
        bind = normalize_rel_path(str((workflow.get("source_anchor") or {}).get("path", "")))
        if all_view or (bind and bind in path_set):
            reports.append(workflow)
    drifted = [
        {
            "id": str(item.get("id", "")),
            "title": str(item.get("title", "")),
            "status": str(item.get("live_status", "")),
            "path": normalize_rel_path(
                str(item.get("source_path") or (item.get("source_anchor") or {}).get("path") or "")
            ),
            "diagnosis": str(item.get("diagnosis", "")),
        }
        for item in reports
        if str(item.get("live_status", "")) in _DRIFT
    ]
    if drifted:
        return {
            "status": "WARN",
            "title": "提示词/工作流",
            "label": f"◐ {len(drifted)} 处偏离",
            "drifted_items": drifted,
            "checked_count": len(reports),
        }
    return {
        "status": "PASS",
        "title": "提示词/工作流",
        "label": "● 零偏离",
        "drifted_items": [],
        "checked_count": len(reports),
    }

def _gate(gate_id: str, name: str, status: str, detail: str) -> dict[str, Any]:
    return {"id": gate_id, "name": name, "status": status, "detail": detail}

def build_gate_shield(
    paths: list[str] | set[str],
    focus: dict[str, Any],
    mapping: dict[str, list[str]],
    usage: dict[str, Any],
    ref: dict[str, Any],
    hits: list[str],
    base_gates: list[dict[str, Any]] | None,
    state: dict[str, Any] | None = None,
    root: Path | None = None,
) -> dict[str, Any]:
    """Recompose the 8 PATH gates with PATH-03/04/05/06 scoped to one session."""
    active_ids = [str(x) for x in focus.get("active_node_ids") or []]
    scope = [str(p) for p in focus.get("editing_scope_paths") or []]
    changed = sorted(mapping)
    orphan = [path for path in changed if not mapping.get(path)]
    out_of_scope = [
        path for path in changed
        if active_ids and scope and not any(path_matches_pattern(path, pat) for pat in scope)
    ]
    if not changed:
        p3_status, p3_detail = ("PASS", f"无本会话代码改动；认领焦点: {', '.join(active_ids)}") if active_ids else (
            "WARN", "本会话无代码改动；建议开工前通过 focus 认领节点"
        )
    elif not active_ids:
        p3_status, p3_detail = "FAIL", f"本会话未认领焦点即修改了 {len(changed)} 个文件"
    elif orphan:
        p3_status, p3_detail = "FAIL", f"未映射进 CD-* 的孤儿文件: {', '.join(orphan[:5])}"
    elif out_of_scope:
        p3_status, p3_detail = "WARN", f"超出本会话认领范围的文件: {', '.join(out_of_scope[:5])}"
    else:
        p3_status, p3_detail = "PASS", f"全部 {len(changed)} 个改动文件均收敛在本会话焦点内"

    coupling_hits = forbidden_dependency_hits(root, paths, state)
    overrides = {
        "PATH-03": _gate("PATH-03", "焦点认领与代码改动收敛", p3_status, p3_detail),
        "PATH-04": _gate(
            "PATH-04", "非目标红线与模块解耦边界",
            "FAIL" if (hits or coupling_hits) else "PASS",
            "；".join(hits + coupling_hits) if (hits or coupling_hits) else "零 BND-* 禁区触碰，零跨模块禁止依赖违规",
        ),
        "PATH-05": _gate(
            "PATH-05", "产品使用逻辑防漂移门禁",
            {"FAIL": "FAIL", "WARN": "WARN"}.get(str(usage.get("status")), "PASS"),
            f"{usage.get('label', '')} — {usage.get('detail', '')}",
        ),
        "PATH-06": _gate(
            "PATH-06", "软件工作流与系统提示词参照一致性",
            "FAIL" if ref.get("drifted_items") else "PASS",
            "；".join(str(item.get("id")) for item in ref.get("drifted_items") or []) or "本会话触碰的提示词/工作流全部与基线一致",
        ),
    }
    base_map = {str(item.get("id")): item for item in base_gates or [] if isinstance(item, dict)}
    gates: list[dict[str, Any]] = []
    for index in range(1, 9):
        gate_id = f"PATH-{index:02d}"
        gates.append(overrides.get(gate_id) or base_map.get(gate_id) or _gate(gate_id, "", "UNKNOWN", ""))
    passed = sum(1 for gate in gates if gate.get("status") == "PASS")
    warned = sum(1 for gate in gates if gate.get("status") == "WARN")
    failed = sum(1 for gate in gates if gate.get("status") == "FAIL")
    if failed:
        status, label = "FAIL", f"● {passed}/8 ({', '.join(str(g.get('id')) for g in gates if g.get('status') == 'FAIL')})"
    elif warned:
        status, label = "WARN", f"◐ {passed}/8 (待核)"
    else:
        status, label = "PASS", "● 8/8 合规"
    return {
        "status": status,
        "title": "路径 8 关",
        "label": label,
        "gates": gates,
        "gate_counts": {"pass": passed, "warn": warned, "fail": failed, "total": len(gates)},
    }

def build_session_view(
    root: Path,
    state: dict[str, Any],
    *,
    session_id: str,
    short_id: str,
    title: str,
    focus: dict[str, Any],
    changed_map: dict[str, Any],
    base_gates: list[dict[str, Any]] | None,
    base_changed_files: list[dict[str, Any]] | None,
    forensics: dict[str, Any] | None,
    all_view: bool = False,
    focus_inherited: bool = False,
    updated_at: str = "",
    run_state: str = "",
) -> dict[str, Any]:
    """Build one fully isolated session view (changed files, impact chain and three shields)."""
    rows = decorate_changed_files(changed_map, state)
    paths = {row["path"] for row in rows}
    mapping = {row["path"]: row["mapped_code_ids"] for row in rows}
    impacted = impacted_nodes(paths, state)
    hits = boundary_hits(root, paths, state)
    ref = build_ref_shield(paths, forensics, all_view=all_view)
    usage = build_usage_shield(state, paths, impacted, hits, base_changed_files, ref=ref)
    gates = build_gate_shield(paths, focus, mapping, usage, ref, hits, base_gates, state=state, root=root)
    return {
        "session_id": session_id,
        "short_id": short_id,
        "title": title,
        "updated_at": updated_at,
        "run_state": run_state,
        "focus": focus,
        "focus_inherited": bool(focus_inherited),
        "changed_files": rows,
        "changed_count": len(rows),
        "impacted_nodes": impacted,
        "shields": {"usage_shield": usage, "ref_shield": ref, "gate_shield": gates},
        "gate_results": gates["gates"],
        "gate_counts": gates["gate_counts"],
        "gate_label": gates["label"],
    }

def merge_changed_files(*maps: dict[str, Any] | None) -> dict[str, Any]:
    """Union per-session ledgers, keeping the most recently updated record per path."""
    merged: dict[str, Any] = {}
    for changed in maps:
        for path, entry in (changed or {}).items():
            if not isinstance(entry, dict):
                continue
            previous = merged.get(path)
            if previous is None or str(entry.get("updated_at", "")) >= str(previous.get("updated_at", "")):
                merged[path] = dict(entry)
    return merged
