"""Atomic baseline storage, optimistic concurrency, Supreme Baseline Lock guard, and read-only p2a/product.yaml bridges."""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from .extractor import extract_source_content
from .schema import (
    ANCHOR_DIR_NAME,
    BASELINE_FILE_NAME,
    DIAGRAMS_SUBDIR,
    DOCS_SUBDIR,
    ID_PREFIXES,
    NODE_STATUSES,
    compute_constitution_fingerprint,
    compute_progress_and_direction,
    create_empty_baseline,
    dir_can_match_any_pattern,
    normalize_rel_path,
    path_matches_pattern,
    sha256_obj,
    sha256_text,
    upgrade_baseline_in_memory,
    utc_now_iso,
    validate_baseline_state,
)


class BaselineError(Exception):
    """Base exception for AnchorLine baseline operations."""


class BaselineLockError(BaselineError):
    """Raised when an operation attempts to silently mutate locked Supreme Baseline contracts without an AMD-* amendment."""


class RevisionConflictError(BaselineError):
    """Raised when optimistic concurrency expected_revision does not match disk state."""


def anchor_dir(project_root: str | Path) -> Path:
    return Path(project_root).resolve() / ANCHOR_DIR_NAME


def baseline_path(project_root: str | Path) -> Path:
    return anchor_dir(project_root) / BASELINE_FILE_NAME


def docs_dir(project_root: str | Path) -> Path:
    return anchor_dir(project_root) / DOCS_SUBDIR


def diagrams_dir(project_root: str | Path) -> Path:
    return anchor_dir(project_root) / DIAGRAMS_SUBDIR



def baseline_exists(project_root: str | Path) -> bool:
    return baseline_path(project_root).is_file()


def baseline_source_sha256(state: dict[str, Any]) -> str:
    """Deterministic content hash of the baseline excluding transient render metadata."""
    clean = copy.deepcopy(state)
    return sha256_obj(clean)


@contextmanager
def exclusive_write_lock(project_root: str | Path, timeout_sec: float = 8.0) -> Iterator[None]:
    adir = anchor_dir(project_root)
    adir.mkdir(parents=True, exist_ok=True)
    lock_file = adir / "write.lock"
    deadline = time.monotonic() + timeout_sec
    fd: int | None = None
    while True:
        try:
            fd = os.open(str(lock_file), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, f"{os.getpid()} {utc_now_iso()}\n".encode("utf-8"))
            break
        except FileExistsError:
            # Reclaim stale lock older than 60s
            try:
                if time.time() - lock_file.stat().st_mtime > 60.0:
                    lock_file.unlink(missing_ok=True)
                    continue
            except OSError:
                pass
            if time.monotonic() >= deadline:
                raise BaselineError(f"无法获取基线写入锁: {lock_file}（请检查是否有并发会话正在写入）")
            time.sleep(0.08)
    try:
        yield
    finally:
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
        try:
            lock_file.unlink(missing_ok=True)
        except OSError:
            pass


def _load_baseline_raw(project_root: str | Path) -> dict[str, Any]:
    """Read baseline.json from disk without hub registration (used to avoid recursion)."""
    path = baseline_path(project_root)
    if not path.is_file():
        raise BaselineError(f"项目尚未初始化最高基线：{path} 不存在。请先运行 init 初始化。")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise BaselineError(f"baseline.json 格式损坏: {exc}") from exc
    if not isinstance(data, dict):
        raise BaselineError("baseline.json 顶层必须是 JSON 对象")
    return upgrade_baseline_in_memory(data)


def load_baseline(project_root: str | Path) -> dict[str, Any]:
    data = _load_baseline_raw(project_root)
    try:
        register_project_in_hub(project_root, data)
    except Exception:
        # Multi-project registry must never block the primary baseline workflow.
        pass
    return data


def _atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=".baseline-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(payload)
        for attempt in range(8):
            try:
                os.replace(tmp_name, str(path))
                break
            except PermissionError:
                if attempt == 7:
                    raise
                time.sleep(0.025 * (attempt + 1))
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def next_id(state: dict[str, Any], collection: str, width: int = 3) -> str:
    prefix = ID_PREFIXES[collection]
    if collection == "milestones":
        width = 2
    max_num = 0
    pat = re.compile(r"^" + re.escape(prefix) + r"(\d+)$")
    for item in state.get(collection, []):
        m = pat.match(str(item.get("id", "")))
        if m:
            max_num = max(max_num, int(m.group(1)))
    return f"{prefix}{max_num + 1:0{width}d}"


def _normalize_item_hashes(collection: str, item: dict[str, Any]) -> dict[str, Any]:
    item = copy.deepcopy(item)
    if collection == "prompts":
        txt = item.get("canonical_text", "")
        item["content_sha256"] = sha256_text(txt)
        item.setdefault("version", 1)
        item.setdefault("history", [])
        if item.get("status") not in NODE_STATUSES:
            item["status"] = "verified" if item.get("locked") else "implemented"
    elif collection == "workflows":
        snap_payload = {
            "steps": item.get("steps", []),
            "invariants": item.get("invariants", []),
        }
        item["snapshot_sha256"] = sha256_obj(snap_payload)
        item.setdefault("version", 1)
        item.setdefault("history", [])
        if item.get("status") not in NODE_STATUSES:
            item["status"] = "verified" if item.get("locked") else "implemented"
    elif collection in ("product_nodes", "function_nodes"):
        item.setdefault("version", 1)
        item.setdefault("status", "planned")
        item.setdefault("invariants", [])
        item.setdefault("anti_regression_cases", [])
        item.setdefault("test_anchors", [])
    elif collection == "code_nodes":
        item.setdefault("status", "planned")
        item["owned_paths"] = [normalize_rel_path(p) for p in item.get("owned_paths", []) if normalize_rel_path(p)]
        item["test_paths"] = [normalize_rel_path(p) for p in item.get("test_paths", []) if normalize_rel_path(p)]
    return item


def _check_protected_mutation(
    collection: str,
    existing: dict[str, Any],
    incoming: dict[str, Any],
) -> list[str]:
    """Return list of protected fields silently mutated on a locked entity."""
    if not existing.get("locked", False):
        return []
    protected_map = {
        "boundaries": ("rule", "forbidden_patterns", "category"),
        "product_nodes": (
            "usage_logic", "public_entrypoints", "non_goals", "user_goal",
            "invariants", "anti_regression_cases", "test_anchors",
        ),
        "function_nodes": (
            "inputs", "outputs", "state_transitions", "failure_recovery",
            "product_ids", "workflow_ids", "prompt_ids",
            "invariants", "anti_regression_cases", "test_anchors",
        ),
        "workflows": (
            "steps", "invariants", "trigger", "source_anchor",
            "canonical_source_excerpt", "anti_regression_cases",
        ),
        "prompts": (
            "canonical_text", "must_keep_invariants", "must_never_patterns",
            "output_contract", "source_binding", "anti_regression_cases",
        ),
    }
    changed: list[str] = []
    for field in protected_map.get(collection, ()):
        if field in incoming and incoming[field] != existing.get(field):
            changed.append(field)
    if "locked" in incoming and incoming["locked"] is False:
        changed.append("locked")
    return changed


def _check_code_node_lock(
    state: dict[str, Any],
    existing: dict[str, Any],
    incoming: dict[str, Any],
    global_locked: bool,
) -> list[str]:
    """CD-* owned_paths / forbidden_dependencies are frozen while a locked FN-* still claims them."""
    if not global_locked:
        return []
    cd_id = str(existing.get("id", ""))
    claimed = any(
        fn.get("locked") is True and cd_id in [str(x) for x in fn.get("code_ids", [])]
        for fn in state.get("function_nodes", [])
        if isinstance(fn, dict)
    )
    if not claimed:
        return []
    changed: list[str] = []
    for field in ("owned_paths", "forbidden_dependencies"):
        if field in incoming and incoming[field] != existing.get(field):
            changed.append(field)
    return changed


def _save_baseline_locked(
    project_root: str | Path,
    state: dict[str, Any],
    *,
    expected_revision: int | None = None,
    allow_constitution_rehash: bool = False,
) -> dict[str, Any]:
    """Validate and persist a baseline while the caller already owns exclusive_write_lock()."""
    path = baseline_path(project_root)
    if path.is_file():
        current_disk = _load_baseline_raw(project_root)
        disk_rev = int(current_disk.get("meta", {}).get("revision", 1))
        if expected_revision is not None and disk_rev != expected_revision:
            raise RevisionConflictError(
                f"版本并发冲突：期望 revision={expected_revision}，但磁盘已为 revision={disk_rev}。请重新读取最新基线后再修改。"
            )
        state["meta"]["revision"] = disk_rev + 1
    else:
        state["meta"]["revision"] = int(state.get("meta", {}).get("revision", 1))

    state["meta"]["updated_at"] = utc_now_iso()
    if allow_constitution_rehash and state["meta"].get("baseline_lock", {}).get("locked"):
        state["meta"]["baseline_lock"]["constitution_sha256"] = compute_constitution_fingerprint(state)

    errors, _ = validate_baseline_state(state)
    if errors:
        raise BaselineError("基线校验未通过，拒绝落盘：\n- " + "\n- ".join(errors))

    _atomic_write_json(path, state)
    try:
        register_project_in_hub(project_root, state)
    except Exception:
        pass
    return state


def save_baseline(
    project_root: str | Path,
    state: dict[str, Any],
    *,
    expected_revision: int | None = None,
    allow_constitution_rehash: bool = False,
) -> dict[str, Any]:
    with exclusive_write_lock(project_root):
        return _save_baseline_locked(
            project_root,
            state,
            expected_revision=expected_revision,
            allow_constitution_rehash=allow_constitution_rehash,
        )


def init_project_baseline(
    project_root: str | Path,
    project_name: str,
    one_liner: str = "",
    vision: str = "",
    *,
    force: bool = False,
    sandbox_whitelist: list[str] | None = None,
    product_design_philosophy: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if not str(project_name or "").strip():
        raise BaselineError("项目名称 project_name 不能为空")
    root = Path(project_root).resolve()
    if baseline_exists(root) and not force:
        raise BaselineError(f"基线已存在：{baseline_path(root)}（如需重置请显式传入 force=True）")
    state = create_empty_baseline(
        project_name=str(project_name).strip(),
        one_liner=one_liner,
        vision=vision,
        sandbox_whitelist=sandbox_whitelist,
        product_design_philosophy=product_design_philosophy,
    )
    for d in (anchor_dir(root), docs_dir(root), diagrams_dir(root)):
        d.mkdir(parents=True, exist_ok=True)
    with exclusive_write_lock(root):
        _atomic_write_json(baseline_path(root), state)
    try:
        register_project_in_hub(root, state)
    except Exception:
        pass
    return state


def upsert_entity(
    project_root: str | Path,
    collection: str,
    item: dict[str, Any],
    *,
    expected_revision: int | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    with exclusive_write_lock(project_root):
        return _upsert_entity_impl(project_root=project_root, collection=collection, item=item, expected_revision=expected_revision)


def _upsert_entity_impl(
    project_root: str | Path,
    collection: str,
    item: dict[str, Any],
    *,
    expected_revision: int | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Insert or update one entity while strictly enforcing Supreme Baseline locks."""
    if collection not in ID_PREFIXES:
        raise BaselineError(f"未知集合类型: {collection}")
    state = _load_baseline_raw(project_root)
    global_locked = bool(state.get("meta", {}).get("baseline_lock", {}).get("locked", False))

    items = state.setdefault(collection, [])
    item_copy = copy.deepcopy(item)
    if not item_copy.get("id"):
        item_copy["id"] = next_id(state, collection)

    target_id = item_copy["id"]
    existing_idx = next((i for i, x in enumerate(items) if x.get("id") == target_id), None)

    if existing_idx is not None:
        existing = items[existing_idx]
        if global_locked or existing.get("locked", False):
            violated = _check_protected_mutation(collection, existing, item_copy)
            if collection == "code_nodes":
                violated += _check_code_node_lock(state, existing, item_copy, global_locked)
            if violated:
                raise BaselineLockError(
                    f"防漂移阻断：节点 {target_id} 已锁定为最高基线，禁止直接修改受保护契约字段 {violated}。"
                    "若确需调整产品使用逻辑、边界、工作流或系统提示词，请调用 amend 发起受控基线变更单 (AMD-*)。"
                )
        merged = copy.deepcopy(existing)
        merged.update(item_copy)
        normalized = _normalize_item_hashes(collection, merged)
        items[existing_idx] = normalized
    else:
        normalized = _normalize_item_hashes(collection, item_copy)
        items.append(normalized)

    # Bidirectional sync: when FN declares code_ids, keep CD.function_ids aligned automatically
    if collection == "function_nodes":
        fid = normalized["id"]
        declared_cids = set(normalized.get("code_ids", []))
        for cd in state.get("code_nodes", []):
            f_list = list(cd.get("function_ids", []))
            if cd.get("id") in declared_cids and fid not in f_list:
                f_list.append(fid)
                cd["function_ids"] = f_list

    # Recompute constitution hash only when a brand-new locked item was added; editing any existing
    # node under the global lock must never silently reseal the charter fingerprint.
    saved = _save_baseline_locked(
        project_root,
        state,
        expected_revision=expected_revision,
        allow_constitution_rehash=not (existing_idx is not None and global_locked),
    )
    return saved, normalized


def upsert_batch(
    project_root: str | Path,
    collections_payload: dict[str, list[dict[str, Any]]],
    *,
    expected_revision: int | None = None,
) -> dict[str, Any]:
    with exclusive_write_lock(project_root):
        return _upsert_batch_impl(project_root=project_root, collections_payload=collections_payload, expected_revision=expected_revision)


def _upsert_batch_impl(
    project_root: str | Path,
    collections_payload: dict[str, list[dict[str, Any]]],
    *,
    expected_revision: int | None = None,
) -> dict[str, Any]:
    """Atomically insert/update multiple collections in a single validated transaction."""
    state = _load_baseline_raw(project_root)
    global_locked = bool(state.get("meta", {}).get("baseline_lock", {}).get("locked", False))
    has_existing_update = False

    for collection, item_list in collections_payload.items():
        if collection not in ID_PREFIXES:
            raise BaselineError(f"未知集合类型: {collection}")
        items = state.setdefault(collection, [])
        for raw_item in item_list:
            item_copy = copy.deepcopy(raw_item)
            if not item_copy.get("id"):
                item_copy["id"] = next_id(state, collection)
            target_id = item_copy["id"]
            existing_idx = next((i for i, x in enumerate(items) if x.get("id") == target_id), None)
            if existing_idx is not None:
                has_existing_update = True
                existing = items[existing_idx]
                if global_locked or existing.get("locked", False):
                    violated = _check_protected_mutation(collection, existing, item_copy)
                    if collection == "code_nodes":
                        violated += _check_code_node_lock(state, existing, item_copy, global_locked)
                    if violated:
                        raise BaselineLockError(
                            f"防漂移阻断：节点 {target_id} 已锁定为最高基线，禁止直接修改受保护契约字段 {violated}。"
                            "若确需调整，请调用 amend 发起受控基线变更单 (AMD-*)。"
                        )
                merged = copy.deepcopy(existing)
                merged.update(item_copy)
                items[existing_idx] = _normalize_item_hashes(collection, merged)
            else:
                items.append(_normalize_item_hashes(collection, item_copy))

    # Sync bidirectional FN <-> CD links across batch
    cd_map = {cd["id"]: cd for cd in state.get("code_nodes", []) if "id" in cd}
    for fn in state.get("function_nodes", []):
        fid = fn.get("id", "")
        for cid in fn.get("code_ids", []):
            if cid in cd_map:
                flist = list(cd_map[cid].get("function_ids", []))
                if fid and fid not in flist:
                    flist.append(fid)
                    cd_map[cid]["function_ids"] = flist

    return _save_baseline_locked(
        project_root,
        state,
        expected_revision=expected_revision,
        allow_constitution_rehash=not (has_existing_update and global_locked),
    )


def lock_supreme_baseline(
    project_root: str | Path,
    locked_by: str = "project-owner",
    baseline_version: str | None = None,
    lock_all_current_contracts: bool = True,
) -> dict[str, Any]:
    with exclusive_write_lock(project_root):
        return _lock_supreme_baseline_impl(project_root=project_root, locked_by=locked_by, baseline_version=baseline_version, lock_all_current_contracts=lock_all_current_contracts)


def _lock_supreme_baseline_impl(
    project_root: str | Path,
    locked_by: str = "project-owner",
    baseline_version: str | None = None,
    lock_all_current_contracts: bool = True,
) -> dict[str, Any]:
    """Lock the Supreme Baseline and seal constitution_sha256."""
    state = _load_baseline_raw(project_root)
    if state.get("meta", {}).get("baseline_lock", {}).get("locked"):
        raise BaselineError(
            "最高基线已处于定锁状态，禁止重复定锁洗白。若确需调整锁定契约，请通过受控变更单 (PAMD-*/AMD-*) 审批升版。"
        )
    if not state.get("product_nodes") or not state.get("function_nodes") or not state.get("code_nodes"):
        raise BaselineError("锁定最高基线前，产品(PRD-*)、功能(FN-*)、代码(CD-*)三个维度均至少需要 1 个已定义节点。")

    if lock_all_current_contracts:
        for coll in ("boundaries", "product_nodes", "function_nodes", "workflows", "prompts"):
            for item in state.get(coll, []):
                item["locked"] = True
                if coll in ("prompts", "workflows"):
                    idx_item = _normalize_item_hashes(coll, item)
                    item.update(idx_item)

    ver = baseline_version or state["meta"].get("baseline_version") or "v1.0"
    state["meta"]["baseline_version"] = ver
    state["meta"]["baseline_lock"] = {
        "locked": True,
        "locked_version": ver,
        "locked_at": utc_now_iso(),
        "locked_by": locked_by,
        "constitution_sha256": "",
        "unlock_policy": "amendment_required",
        "fingerprint_version": 2,
    }
    state["meta"]["baseline_lock"]["constitution_sha256"] = compute_constitution_fingerprint(state)
    saved = _save_baseline_locked(project_root, state, allow_constitution_rehash=True)
    try:
        snapshot_owned_source_texts(project_root, saved)
    except Exception:
        pass
    return saved


def amend_locked_baseline(
    project_root: str | Path,
    *,
    collection: str,
    target_id: str,
    patch: dict[str, Any],
    reason: str,
    usage_logic_impact: str,
    approved_by: str = "user-explicit",
    new_baseline_version: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    with exclusive_write_lock(project_root):
        return _amend_locked_baseline_impl(project_root=project_root, collection=collection, target_id=target_id, patch=patch, reason=reason, usage_logic_impact=usage_logic_impact, approved_by=approved_by, new_baseline_version=new_baseline_version)


def _amend_locked_baseline_impl(
    project_root: str | Path,
    *,
    collection: str,
    target_id: str,
    patch: dict[str, Any],
    reason: str,
    usage_logic_impact: str,
    approved_by: str = "user-explicit",
    new_baseline_version: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Controlled Baseline Amendment (AMD-*): archives prior snapshot, applies change, bumps version, and reseals lock."""
    if not reason.strip():
        raise BaselineError("受控基线变更必须填写明确变更原因 (reason)")
    if collection not in ("boundaries", "product_nodes", "function_nodes", "workflows", "prompts", "product_design_philosophy"):
        raise BaselineError(f"集合 {collection} 不需要走 AMD-* 修订单")
    clean_patch = _sanitize_controlled_patch(patch)

    state = _load_baseline_raw(project_root)

    if collection == "product_design_philosophy":
        if target_id != "product_design_philosophy":
            raise BaselineError("顶层设计思路单例的 target_id 必须为 product_design_philosophy")
        before_phil = state.get("product_design_philosophy")
        before = copy.deepcopy(before_phil) if isinstance(before_phil, dict) else {}
        after = copy.deepcopy(before)
        after.update(clean_patch)
        state["product_design_philosophy"] = after
        old_bver = state["meta"].get("baseline_version", "v1.0")
        next_bver = new_baseline_version or _increment_baseline_version(state)
        amd_record = {
            "id": next_id(state, "amendments"),
            "baseline_version_from": old_bver,
            "baseline_version_to": next_bver,
            "target_ids": [target_id],
            "collection": collection,
            "reason": reason,
            "before_summary": f"{target_id} · {str(before.get('headline', '未定义'))[:40]}",
            "after_summary": f"{target_id} · {str(after.get('headline', '未定义'))[:40]}",
            "usage_logic_impact": usage_logic_impact or "已审阅产品使用逻辑与下游耦合影响",
            "approved_by": approved_by,
            "approved_at": utc_now_iso(),
        }
        state.setdefault("amendments", []).append(amd_record)
        state["meta"]["baseline_version"] = next_bver
        if state["meta"].get("baseline_lock", {}).get("locked"):
            state["meta"]["baseline_lock"]["locked_version"] = next_bver
            state["meta"]["baseline_lock"]["fingerprint_version"] = 2
        saved = _save_baseline_locked(project_root, state, allow_constitution_rehash=True)
        return saved, amd_record

    items = state.get(collection, [])
    idx = next((i for i, x in enumerate(items) if x.get("id") == target_id), None)
    if idx is None:
        raise BaselineError(f"在 {collection} 中未找到目标节点 {target_id}")

    before = copy.deepcopy(items[idx])
    old_ver = int(before.get("version", 1))
    after = copy.deepcopy(before)

    # Preserve full forensic history for workflows and prompts!
    if collection in ("workflows", "prompts"):
        hist_entry = {
            "version": old_ver,
            "archived_at": utc_now_iso(),
            "reason": reason,
        }
        if collection == "prompts":
            hist_entry["canonical_text"] = before.get("canonical_text", "")
            hist_entry["content_sha256"] = before.get("content_sha256", "")
            hist_entry["must_keep_invariants"] = before.get("must_keep_invariants", [])
            hist_entry["source_binding"] = copy.deepcopy(before.get("source_binding", {}))
            hist_entry["output_contract"] = before.get("output_contract", "")
            hist_entry["anti_regression_cases"] = copy.deepcopy(before.get("anti_regression_cases", []))
        else:
            hist_entry["steps"] = before.get("steps", [])
            hist_entry["invariants"] = before.get("invariants", [])
            hist_entry["snapshot_sha256"] = before.get("snapshot_sha256", "")
            hist_entry["source_anchor"] = copy.deepcopy(before.get("source_anchor", {}))
            hist_entry["canonical_source_excerpt"] = before.get("canonical_source_excerpt", "")
            hist_entry["anti_regression_cases"] = copy.deepcopy(before.get("anti_regression_cases", []))
        after.setdefault("history", []).append(hist_entry)
    else:
        after.setdefault("history", []).append(_build_history_entry(collection, before, reason))

    after.update(copy.deepcopy(clean_patch))
    after["version"] = old_ver + 1
    after["locked"] = True
    after = _normalize_item_hashes(collection, after)
    items[idx] = after

    old_bver = state["meta"].get("baseline_version", "v1.0")
    if new_baseline_version:
        next_bver = new_baseline_version
    else:
        m = re.match(r"^v(\d+)\.(\d+)$", old_bver)
        next_bver = f"v{m.group(1)}.{int(m.group(2)) + 1}" if m else f"{old_bver}.1"

    amd_record = {
        "id": next_id(state, "amendments"),
        "baseline_version_from": old_bver,
        "baseline_version_to": next_bver,
        "target_ids": [target_id],
        "collection": collection,
        "reason": reason,
        "before_summary": f"{target_id} v{old_ver}",
        "after_summary": f"{target_id} v{after['version']}",
        "usage_logic_impact": usage_logic_impact or "已审阅产品使用逻辑与下游耦合影响",
        "approved_by": approved_by,
        "approved_at": utc_now_iso(),
    }
    state.setdefault("amendments", []).append(amd_record)
    state["meta"]["baseline_version"] = next_bver
    if state["meta"].get("baseline_lock", {}).get("locked"):
        state["meta"]["baseline_lock"]["locked_version"] = next_bver
        state["meta"]["baseline_lock"]["fingerprint_version"] = 2

    saved = _save_baseline_locked(project_root, state, allow_constitution_rehash=True)
    return saved, amd_record


def guard_repo_wide_focus(editing_scope_paths: list[str] | None, allow_repo_wide: bool = False) -> None:
    """Reject the lazy whole-repository wildcard focus unless the caller explicitly opts in."""
    if allow_repo_wide:
        return
    for raw in editing_scope_paths or []:
        if normalize_rel_path(str(raw)) in ("**", "*"):
            raise BaselineError(
                "禁止将 editing_scope_paths 设为全仓通配符 '**' 或 '*'；"
                "请省略该参数由所选节点自动推导归属路径，或显式开启 allow_repo_wide=True"
            )


def set_current_focus(
    project_root: str | Path,
    *,
    active_node_ids: list[str],
    active_summary: str,
    editing_scope_paths: list[str] | None = None,
    intent_statement: str | None = None,
    immediate_next: list[str] | None = None,
    upcoming_milestone_id: str = "",
    blockers: list[str] | None = None,
    owner: str = "agent",
    mark_nodes_active: bool = True,
    allow_repo_wide: bool = False,
) -> dict[str, Any]:
    with exclusive_write_lock(project_root):
        return _set_current_focus_impl(project_root=project_root, active_node_ids=active_node_ids, active_summary=active_summary, editing_scope_paths=editing_scope_paths, intent_statement=intent_statement, immediate_next=immediate_next, upcoming_milestone_id=upcoming_milestone_id, blockers=blockers, owner=owner, mark_nodes_active=mark_nodes_active, allow_repo_wide=allow_repo_wide)


def _set_current_focus_impl(
    project_root: str | Path,
    *,
    active_node_ids: list[str],
    active_summary: str,
    editing_scope_paths: list[str] | None = None,
    intent_statement: str = "",
    immediate_next: list[str] | None = None,
    upcoming_milestone_id: str = "",
    blockers: list[str] | None = None,
    owner: str = "agent",
    mark_nodes_active: bool = True,
    allow_repo_wide: bool = False,
) -> dict[str, Any]:
    state = _load_baseline_raw(project_root)
    known_ids = {
        item["id"]
        for coll in ("product_nodes", "function_nodes", "code_nodes")
        for item in state.get(coll, [])
        if "id" in item
    }
    unknown = [nid for nid in active_node_ids if nid not in known_ids]
    if unknown:
        raise BaselineError(f"focus 引用了不存在的节点 ID: {unknown}")

    # Auto-derive editing_scope_paths from coupled CD-* nodes if not explicitly given
    if editing_scope_paths is None:
        derived_paths: list[str] = []
        active_set = set(active_node_ids)
        linked_cds: set[str] = {nid for nid in active_node_ids if nid.startswith("CD-")}
        for fn in state.get("function_nodes", []):
            if fn.get("id") in active_set or (set(fn.get("product_ids", [])) & active_set):
                linked_cds.update(fn.get("code_ids", []))
        for cd in state.get("code_nodes", []):
            if cd.get("id") in linked_cds:
                derived_paths.extend(cd.get("owned_paths", []))
                derived_paths.extend(cd.get("test_paths", []))
        editing_scope_paths = sorted(set(derived_paths))
    else:
        editing_scope_paths = [normalize_rel_path(p) for p in editing_scope_paths if normalize_rel_path(p)]
    guard_repo_wide_focus(editing_scope_paths, allow_repo_wide=allow_repo_wide)

    if mark_nodes_active:
        for coll in ("product_nodes", "function_nodes", "code_nodes"):
            for node in state.get(coll, []):
                if node.get("id") in active_node_ids and node.get("status") == "planned":
                    node["status"] = "active"

    prev_focus = state.get("current_focus", {}) if isinstance(state.get("current_focus"), dict) else {}
    prev_next = prev_focus.get("next_direction", {}) if isinstance(prev_focus.get("next_direction"), dict) else {}
    declared_intent = str(intent_statement).strip() if intent_statement is not None else ""
    if not declared_intent:
        declared_intent = str(prev_focus.get("intent_statement", "")).strip() or active_summary
    state["current_focus"] = {
        "active_node_ids": list(active_node_ids),
        "active_summary": active_summary,
        "editing_scope_paths": editing_scope_paths,
        "intent_statement": declared_intent,
        "next_direction": {
            "immediate_next": immediate_next if immediate_next is not None else prev_next.get("immediate_next", []),
            "recommended_node_ids": prev_next.get("recommended_node_ids", []),
            "upcoming_milestone_id": upcoming_milestone_id or prev_next.get("upcoming_milestone_id", ""),
            "blockers": blockers if blockers is not None else prev_next.get("blockers", []),
        },
        "owner": owner,
        "updated_at": utc_now_iso(),
    }
    return _save_baseline_locked(project_root, state)


def update_project_metadata(
    project_root: str | Path,
    *,
    sandbox_whitelist: list[str] | None = None,
    product_design_philosophy: dict[str, Any] | None = None,
    one_liner: str | None = None,
    vision: str | None = None,
) -> dict[str, Any]:
    """Controlled metadata configuration.

    ``sandbox_whitelist`` is safe to adjust even on a locked baseline (it is an audit-scope knob).
    ``one_liner`` / ``vision`` / ``product_design_philosophy`` change the supreme baseline narrative and
    therefore require an approved PAMD-*/AMD-* amendment once the baseline is locked.
    """
    with exclusive_write_lock(project_root):
        return _update_project_metadata_impl(
            project_root=project_root,
            sandbox_whitelist=sandbox_whitelist,
            product_design_philosophy=product_design_philosophy,
            one_liner=one_liner,
            vision=vision,
        )


def _update_project_metadata_impl(
    project_root: str | Path,
    *,
    sandbox_whitelist: list[str] | None = None,
    product_design_philosophy: dict[str, Any] | None = None,
    one_liner: str | None = None,
    vision: str | None = None,
) -> dict[str, Any]:
    state = _load_baseline_raw(project_root)
    meta = state.get("meta")
    if not isinstance(meta, dict):
        raise BaselineError("baseline.json 缺少 meta 对象，无法更新项目元配置")
    locked = bool(meta.get("baseline_lock", {}).get("locked", False))

    if sandbox_whitelist is not None:
        if not isinstance(sandbox_whitelist, list):
            raise BaselineError("sandbox_whitelist 必须是数组")
        meta["sandbox_whitelist"] = [str(p) for p in sandbox_whitelist if str(p).strip()]

    protected_changes = {
        key: value
        for key, value in (
            ("one_liner", one_liner),
            ("vision", vision),
            ("product_design_philosophy", product_design_philosophy),
        )
        if value is not None
    }
    if protected_changes and locked:
        raise BaselineLockError(
            "最高基线已定锁，one_liner / vision / product_design_philosophy 属于受保护基线契约，"
            "必须通过受控变更单 (PAMD-*/AMD-*) 审批升版后修改。"
        )
    if product_design_philosophy is not None and not isinstance(product_design_philosophy, dict):
        raise BaselineError("product_design_philosophy 必须是对象")
    if "one_liner" in protected_changes:
        meta["one_liner"] = str(protected_changes["one_liner"])
    if "vision" in protected_changes:
        meta["vision"] = str(protected_changes["vision"])
    if "product_design_philosophy" in protected_changes:
        state["product_design_philosophy"] = copy.deepcopy(protected_changes["product_design_philosophy"])

    return _save_baseline_locked(project_root, state)


def record_verification_evidence(
    project_root: str | Path,
    *,
    track: str,
    target_ids: list[str],
    command_or_method: str,
    result_summary: str,
    passed: bool = True,
    artifact_path: str = "",
    promote_verified: bool = True,
    code_tree_sha256: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    with exclusive_write_lock(project_root):
        return _record_verification_evidence_impl(project_root=project_root, track=track, target_ids=target_ids, command_or_method=command_or_method, result_summary=result_summary, passed=passed, artifact_path=artifact_path, promote_verified=promote_verified, code_tree_sha256=code_tree_sha256)


def _record_verification_evidence_impl(
    project_root: str | Path,
    *,
    track: str,
    target_ids: list[str],
    command_or_method: str,
    result_summary: str,
    passed: bool = True,
    artifact_path: str = "",
    promote_verified: bool = True,
    code_tree_sha256: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    if track not in ("code", "function", "product"):
        raise BaselineError("track 必须是 code | function | product 之一")
    state = _load_baseline_raw(project_root)
    evd = {
        "id": next_id(state, "evidence"),
        "track": track,
        "target_ids": list(target_ids),
        "command_or_method": command_or_method,
        "result_summary": result_summary,
        "artifact_path": normalize_rel_path(artifact_path) if artifact_path else "",
        "passed": bool(passed),
        "recorded_at": utc_now_iso(),
    }
    if passed:
        evd["code_tree_sha256"] = (
            code_tree_sha256
            if code_tree_sha256 is not None
            else compute_target_code_sha256(project_root, state, list(target_ids))
        )
        if code_tree_sha256 is None:
            evd["code_sha_by_target"] = {
                str(tid): compute_target_code_sha256(project_root, state, [str(tid)])
                for tid in target_ids
                if str(tid).strip()
            }
    state.setdefault("evidence", []).append(evd)

    if passed and promote_verified:
        track_to_coll = {
            "product": "product_nodes",
            "function": "function_nodes",
            "code": "code_nodes",
        }
        coll = track_to_coll[track]
        for node in state.get(coll, []):
            if node.get("id") in target_ids:
                node["status"] = "verified"

    saved = _save_baseline_locked(project_root, state)
    if passed:
        try:
            snapshot_owned_source_texts(project_root, saved)
        except Exception:
            pass
    return saved, evd


def import_readonly_external_sources(project_root: str | Path) -> dict[str, Any]:
    """Read-only bridge from `.project-to-act` (including project-manager state.json) and `product/*/product.yaml`.

    NEVER mutates `.project-to-act` or `product.yaml` (strictly read-only base rule).
    """
    root = Path(project_root).resolve()
    state = load_baseline(root) if baseline_exists(root) else create_empty_baseline(project_name=root.name)
    imported_counts = {"product_nodes": 0, "function_nodes": 0, "code_nodes": 0, "milestones": 0}

    existing_prd_titles = {p.get("title") for p in state.get("product_nodes", [])}
    existing_fn_titles = {f.get("title") for f in state.get("function_nodes", [])}
    existing_cd_paths = {p for c in state.get("code_nodes", []) for p in c.get("owned_paths", [])}

    # 1. Check project-manager state.json under .project-to-act/docs/project-manager/state.json
    pm_state_path = root / ".project-to-act" / "docs" / "project-manager" / "state.json"
    if pm_state_path.is_file():
        pm_data = json.loads(pm_state_path.read_text(encoding="utf-8"))
        proj = pm_data.get("project", {})
        if proj.get("name") and state["meta"]["project_name"] == root.name:
            state["meta"]["project_name"] = proj["name"]
        if proj.get("goal"):
            state["meta"]["one_liner"] = proj["goal"]
        for i, ms in enumerate(pm_data.get("milestones", []), start=1):
            ms_id = next_id(state, "milestones")
            state["milestones"].append(
                {
                    "id": ms_id,
                    "title": ms.get("title", ms_id),
                    "order": i,
                    "goal": ms.get("summary", ""),
                    "exit_criteria": ms.get("acceptance", ""),
                    "target_date": ms.get("due_date", ""),
                    "depends_on": [],
                    "status": "completed" if ms.get("status") == "reached" else "planned",
                }
            )
            imported_counts["milestones"] += 1

        for req in pm_data.get("requirements", []):
            title = req.get("title", "")
            if not title or title in existing_prd_titles:
                continue
            prd_id = next_id(state, "product_nodes")
            state["product_nodes"].append(
                {
                    "id": prd_id,
                    "title": title,
                    "milestone_id": state["milestones"][0]["id"] if state["milestones"] else "",
                    "actor": "核心用户",
                    "user_goal": req.get("user_value", title),
                    "entry_surface": "主入口",
                    "usage_logic": [
                        {
                            "step": 1,
                            "user_action": req.get("trigger", "触发入口"),
                            "system_response": req.get("behavior", title),
                            "exit_state": req.get("outcome", "完成预期输出"),
                        }
                    ],
                    "states_covered": ["empty", "loading", "error", "normal"],
                    "non_goals": req.get("boundaries", []) if isinstance(req.get("boundaries"), list) else [],
                    "acceptance_criteria": req.get("acceptance_criteria", []),
                    "public_entrypoints": [],
                    "status": "verified" if req.get("status") == "confirmed" else "planned",
                    "locked": req.get("status") == "confirmed",
                    "version": int(req.get("version", 1)),
                    "depends_on": [],
                }
            )
            existing_prd_titles.add(title)
            imported_counts["product_nodes"] += 1

            # Map code_mapping if present
            cm_list = req.get("code_mapping", [])
            linked_cds: list[str] = []
            if isinstance(cm_list, list):
                for cm in cm_list:
                    if not isinstance(cm, dict):
                        continue
                    cpath = normalize_rel_path(str(cm.get("path") or cm.get("file") or ""))
                    if cpath and cpath not in existing_cd_paths:
                        cd_id = next_id(state, "code_nodes")
                        state["code_nodes"].append(
                            {
                                "id": cd_id,
                                "title": cm.get("module") or Path(cpath).stem,
                                "milestone_id": "",
                                "layer": "domain",
                                "owned_paths": [cpath],
                                "entrypoints": [cm["entrypoint"]] if cm.get("entrypoint") else [],
                                "function_ids": [],
                                "allowed_dependencies": [],
                                "forbidden_dependencies": [],
                                "test_paths": [normalize_rel_path(cm["test"])] if cm.get("test") else [],
                                "status": "planned",
                                "depends_on": [],
                            }
                        )
                        existing_cd_paths.add(cpath)
                        linked_cds.append(cd_id)
                        imported_counts["code_nodes"] += 1

            fn_id = next_id(state, "function_nodes")
            state["function_nodes"].append(
                {
                    "id": fn_id,
                    "title": f"{title} 能力实现",
                    "milestone_id": "",
                    "summary": req.get("behavior", title),
                    "inputs": [req.get("trigger", "用户输入")],
                    "outputs": [req.get("outcome", "处理结果")],
                    "state_transitions": ["idle -> executing -> completed"],
                    "failure_recovery": ["异常输入返回明确可恢复提示"],
                    "product_ids": [prd_id],
                    "workflow_ids": [],
                    "prompt_ids": [],
                    "code_ids": linked_cds,
                    "status": "planned",
                    "locked": False,
                    "version": 1,
                    "depends_on": [],
                }
            )
            imported_counts["function_nodes"] += 1

    # 2. Check product-manager product/*/product.yaml if PyYAML is available
    product_dir = root / "product"
    if product_dir.is_dir():
        try:
            import yaml  # type: ignore

            for yml in sorted(product_dir.glob("*/product.yaml")):
                pdata = yaml.safe_load(yml.read_text(encoding="utf-8")) or {}
                if not isinstance(pdata, dict):
                    continue
                for flow in pdata.get("flows", []) or []:
                    if not isinstance(flow, dict):
                        continue
                    ftitle = flow.get("name") or flow.get("title") or ""
                    if not ftitle or ftitle in existing_prd_titles:
                        continue
                    steps_raw = flow.get("steps", []) or []
                    usage_steps = []
                    for idx_s, s in enumerate(steps_raw, start=1):
                        if isinstance(s, dict):
                            usage_steps.append(
                                {
                                    "step": idx_s,
                                    "user_action": str(s.get("action") or s.get("do") or f"步骤 {idx_s}"),
                                    "system_response": str(s.get("system") or s.get("see") or "系统响应"),
                                    "exit_state": str(s.get("next") or s.get("exit") or "进入下一步"),
                                }
                            )
                    prd_id = next_id(state, "product_nodes")
                    state["product_nodes"].append(
                        {
                            "id": prd_id,
                            "title": ftitle,
                            "milestone_id": "",
                            "actor": str(flow.get("actor", "核心用户")),
                            "user_goal": str(flow.get("goal", ftitle)),
                            "entry_surface": str(flow.get("entry", "产品界面")),
                            "usage_logic": usage_steps
                            or [{"step": 1, "user_action": "进入动线", "system_response": ftitle, "exit_state": "完成"}],
                            "states_covered": ["empty", "loading", "error", "normal"],
                            "non_goals": [],
                            "acceptance_criteria": [f"走通 {ftitle} 全部步骤与异常恢复"],
                            "public_entrypoints": [],
                            "status": "planned",
                            "locked": False,
                            "version": 1,
                            "depends_on": [],
                        }
                    )
                    existing_prd_titles.add(ftitle)
                    imported_counts["product_nodes"] += 1

                for cap in pdata.get("capabilities", []) or []:
                    if not isinstance(cap, dict):
                        continue
                    ctitle = cap.get("name") or cap.get("title") or ""
                    if not ctitle or ctitle in existing_fn_titles:
                        continue
                    fn_id = next_id(state, "function_nodes")
                    state["function_nodes"].append(
                        {
                            "id": fn_id,
                            "title": ctitle,
                            "milestone_id": "",
                            "summary": str(cap.get("description") or cap.get("output") or ctitle),
                            "inputs": [str(cap.get("entry", "入口输入"))],
                            "outputs": [str(cap.get("output", "能力产物"))],
                            "state_transitions": [],
                            "failure_recovery": [],
                            "product_ids": [state["product_nodes"][0]["id"]] if state["product_nodes"] else [],
                            "workflow_ids": [],
                            "prompt_ids": [],
                            "code_ids": [],
                            "status": "planned",
                            "locked": False,
                            "version": 1,
                            "depends_on": [],
                        }
                    )
                    existing_fn_titles.add(ctitle)
                    imported_counts["function_nodes"] += 1
        except ImportError:
            pass

    saved = save_baseline(root, state, allow_constitution_rehash=True)
    return {"state": saved, "imported_counts": imported_counts}


# ---------------------------------------------------------------------------
# V2: pending amendment state machine, annotations, physical anchor reconcile
# ---------------------------------------------------------------------------

_AMENDABLE_COLLECTIONS = (
    "boundaries",
    "product_nodes",
    "function_nodes",
    "workflows",
    "prompts",
    "product_design_philosophy",
)

_RESERVED_PATCH_KEYS = ("id", "history", "locked")


def _sanitize_controlled_patch(patch: dict[str, Any]) -> dict[str, Any]:
    """Reject empty patches / system-reserved keys for controlled amendments."""
    if not isinstance(patch, dict):
        raise BaselineError("受控基线变更补丁 patch 必须是对象")
    cleaned = {k: copy.deepcopy(v) for k, v in patch.items() if k not in _RESERVED_PATCH_KEYS}
    if not cleaned:
        raise BaselineError(
            "受控基线变更补丁不能为空，且不得只包含 id / history / locked 等系统保留字段"
        )
    return cleaned


def _known_annotation_targets(state: dict[str, Any]) -> set[str]:
    targets: set[str] = {"GLOBAL", "product_design_philosophy"}
    for coll in (
        "boundaries",
        "milestones",
        "product_nodes",
        "function_nodes",
        "code_nodes",
        "workflows",
        "prompts",
    ):
        for item in state.get(coll, []):
            if isinstance(item, dict) and item.get("id"):
                targets.add(str(item["id"]))
    return targets


def _increment_baseline_version(state: dict[str, Any], new_version: str | None = None) -> str:
    old = str(state.get("meta", {}).get("baseline_version", "v1.0"))
    if new_version:
        return new_version
    match = re.match(r"^v(\d+)\.(\d+)$", old)
    return f"v{match.group(1)}.{int(match.group(2)) + 1}" if match else f"{old}.1"


def _build_history_entry(collection: str, before: dict[str, Any], reason: str) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "version": int(before.get("version", 1)),
        "archived_at": utc_now_iso(),
        "reason": reason,
    }
    if collection == "prompts":
        entry["canonical_text"] = before.get("canonical_text", "")
        entry["content_sha256"] = before.get("content_sha256", "")
        entry["must_keep_invariants"] = before.get("must_keep_invariants", [])
        entry["anti_regression_cases"] = copy.deepcopy(before.get("anti_regression_cases", []))
        entry["source_binding"] = copy.deepcopy(before.get("source_binding", {}))
        entry["output_contract"] = before.get("output_contract", "")
    elif collection == "workflows":
        entry["steps"] = copy.deepcopy(before.get("steps", []))
        entry["invariants"] = copy.deepcopy(before.get("invariants", []))
        entry["anti_regression_cases"] = copy.deepcopy(before.get("anti_regression_cases", []))
        entry["snapshot_sha256"] = before.get("snapshot_sha256", "")
        entry["source_anchor"] = copy.deepcopy(before.get("source_anchor", {}))
        entry["canonical_source_excerpt"] = before.get("canonical_source_excerpt", "")
    else:
        # Strip any nested history snapshot before archiving: otherwise every generation would
        # re-embed all previous generations and grow the baseline exponentially (2^N blow-up).
        snapshot = copy.deepcopy(before)
        snapshot.pop("history", None)
        entry["snapshot"] = snapshot
        if collection in ("product_nodes", "function_nodes"):
            entry["invariants"] = copy.deepcopy(before.get("invariants", []))
            entry["anti_regression_cases"] = copy.deepcopy(before.get("anti_regression_cases", []))
            entry["test_anchors"] = copy.deepcopy(before.get("test_anchors", []))
    return entry


def propose_baseline_amendment(
    project_root: str | Path,
    *,
    collection: str,
    target_id: str,
    proposed_patch: dict[str, Any],
    reason: str,
    usage_logic_impact: str,
    regression_check_notes: str = "",
    proposed_by: str = "agent",
) -> tuple[dict[str, Any], dict[str, Any]]:
    with exclusive_write_lock(project_root):
        return _propose_baseline_amendment_impl(project_root=project_root, collection=collection, target_id=target_id, proposed_patch=proposed_patch, reason=reason, usage_logic_impact=usage_logic_impact, regression_check_notes=regression_check_notes, proposed_by=proposed_by)


def _propose_baseline_amendment_impl(
    project_root: str | Path,
    *,
    collection: str,
    target_id: str,
    proposed_patch: dict[str, Any],
    reason: str,
    usage_logic_impact: str,
    regression_check_notes: str = "",
    proposed_by: str = "agent",
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Create a PAMD-* pending amendment for user approval in the local Web hub."""
    if collection not in _AMENDABLE_COLLECTIONS:
        raise BaselineError(f"集合 {collection} 不支持提交待审变更单（仅 {list(_AMENDABLE_COLLECTIONS)}）")
    if not str(target_id).strip():
        raise BaselineError("待审变更单必须指定 target_id")
    cleaned_patch = _sanitize_controlled_patch(proposed_patch)
    if not str(reason).strip():
        raise BaselineError("待审变更单必须填写变更原因 reason")
    if not str(usage_logic_impact).strip():
        raise BaselineError("待审变更单必须填写产品使用逻辑影响说明 usage_logic_impact")

    state = _load_baseline_raw(project_root)
    if collection == "product_design_philosophy":
        if target_id != "product_design_philosophy":
            raise BaselineError("顶层设计思路单例的 target_id 必须为 product_design_philosophy")
        phil = state.get("product_design_philosophy")
        if not isinstance(phil, dict) or not phil:
            raise BaselineError("当前项目尚未配置 product_design_philosophy，无法对其提交受控变更单")
    else:
        target = next(
            (x for x in state.get(collection, []) if isinstance(x, dict) and x.get("id") == target_id),
            None,
        )
        if target is None:
            raise BaselineError(f"在 {collection} 中未找到目标节点 {target_id}")

    pamd = {
        "id": next_id(state, "pending_amendments"),
        "collection": collection,
        "target_id": target_id,
        "proposed_patch": cleaned_patch,
        "reason": str(reason).strip(),
        "usage_logic_impact": str(usage_logic_impact).strip(),
        "regression_check_notes": str(regression_check_notes).strip(),
        "status": "pending",
        "proposed_by": proposed_by,
        "proposed_at": utc_now_iso(),
        "decision_by": "",
        "decision_comment": "",
        "decided_at": "",
    }
    state.setdefault("pending_amendments", []).append(pamd)
    saved = _save_baseline_locked(project_root, state)
    return saved, copy.deepcopy(pamd)


def decide_pending_amendment(
    project_root: str | Path,
    pamd_id: str,
    *,
    action: str,
    comment: str = "",
    decided_by: str = "user-web-hub",
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Approve (archive + patch + version bump + AMD-* + reseal) or reject a PAMD-* record.

    Both branches run inside one exclusive write-lock transaction.
    """
    act = str(action or "").strip().lower()
    if act not in ("approve", "reject"):
        raise BaselineError("action 必须为 approve 或 reject")
    if act == "reject" and not str(comment or "").strip():
        raise BaselineError("驳回待审变更单必须填写明确的驳回理由 (comment)")

    with exclusive_write_lock(project_root):
        state = _load_baseline_raw(project_root)
        pamds = state.setdefault("pending_amendments", [])
        idx = next((i for i, x in enumerate(pamds) if x.get("id") == pamd_id), None)
        if idx is None:
            raise BaselineError(f"未找到待审变更单 {pamd_id}")
        pamd = copy.deepcopy(pamds[idx])
        if pamd.get("status") != "pending":
            raise BaselineError(f"待审变更单 {pamd_id} 当前状态为 {pamd.get('status')}，不能再裁决")

        now = utc_now_iso()
        pamd["decision_by"] = decided_by
        pamd["decision_comment"] = str(comment or "")
        pamd["decided_at"] = now

        if act == "reject":
            pamd["status"] = "rejected"
            pamds[idx] = pamd
            # revision increments via save, which lets the next PreInvocation push a rejection notice.
            saved = _save_baseline_locked(project_root, state, allow_constitution_rehash=False)
            return saved, copy.deepcopy(pamd)

        collection = str(pamd.get("collection", ""))
        target_id = str(pamd.get("target_id", ""))
        if collection not in _AMENDABLE_COLLECTIONS:
            raise BaselineError(f"待审变更单 {pamd_id} 的集合 {collection} 不受支持")
        clean_patch = _sanitize_controlled_patch(pamd.get("proposed_patch", {}))

        old_bver = str(state.get("meta", {}).get("baseline_version", "v1.0"))
        next_bver = _increment_baseline_version(state)

        if collection == "product_design_philosophy":
            if target_id != "product_design_philosophy":
                raise BaselineError("顶层设计思路单例的 target_id 必须为 product_design_philosophy")
            before_phil = state.get("product_design_philosophy")
            before_map = copy.deepcopy(before_phil) if isinstance(before_phil, dict) else {}
            after_map = copy.deepcopy(before_map)
            after_map.update(clean_patch)
            state["product_design_philosophy"] = after_map
            amd_record = {
                "id": next_id(state, "amendments"),
                "baseline_version_from": old_bver,
                "baseline_version_to": next_bver,
                "target_ids": [target_id],
                "collection": collection,
                "reason": pamd.get("reason", ""),
                "before_summary": f"{target_id} · {str(before_map.get('headline', '未定义'))[:40]}",
                "after_summary": f"{target_id} · {str(after_map.get('headline', '未定义'))[:40]}",
                "usage_logic_impact": pamd.get("usage_logic_impact", ""),
                "approved_by": decided_by,
                "approved_at": now,
                "pamd_id": pamd_id,
            }
            state.setdefault("amendments", []).append(amd_record)
            state["meta"]["baseline_version"] = next_bver
            if state["meta"].get("baseline_lock", {}).get("locked"):
                state["meta"]["baseline_lock"]["locked_version"] = next_bver
                state["meta"]["baseline_lock"]["fingerprint_version"] = 2
            pamd["status"] = "approved"
            pamds[idx] = pamd
            saved = _save_baseline_locked(project_root, state, allow_constitution_rehash=True)
            return saved, copy.deepcopy(pamd)

        items = state.get(collection, [])
        target_idx = next((i for i, x in enumerate(items) if x.get("id") == target_id), None)
        if target_idx is None:
            raise BaselineError(f"待审变更单 {pamd_id} 的目标节点 {target_id} 已不存在")

        before = copy.deepcopy(items[target_idx])
        old_version = int(before.get("version", 1))
        after = copy.deepcopy(before)
        after.setdefault("history", []).append(_build_history_entry(collection, before, pamd.get("reason", "")))
        after.update(copy.deepcopy(clean_patch))
        after["version"] = old_version + 1
        after["locked"] = True
        after = _normalize_item_hashes(collection, after)
        items[target_idx] = after

        amd_record = {
            "id": next_id(state, "amendments"),
            "baseline_version_from": old_bver,
            "baseline_version_to": next_bver,
            "target_ids": [target_id],
            "collection": collection,
            "reason": pamd.get("reason", ""),
            "before_summary": f"{target_id} v{old_version}",
            "after_summary": f"{target_id} v{after['version']}",
            "usage_logic_impact": pamd.get("usage_logic_impact", ""),
            "approved_by": decided_by,
            "approved_at": now,
            "pamd_id": pamd_id,
        }
        state.setdefault("amendments", []).append(amd_record)
        state["meta"]["baseline_version"] = next_bver
        if state["meta"].get("baseline_lock", {}).get("locked"):
            state["meta"]["baseline_lock"]["locked_version"] = next_bver
            state["meta"]["baseline_lock"]["fingerprint_version"] = 2

        pamd["status"] = "approved"
        pamds[idx] = pamd
        saved = _save_baseline_locked(project_root, state, allow_constitution_rehash=True)
        return saved, copy.deepcopy(pamd)


def upsert_annotation(
    project_root: str | Path,
    *,
    target_id: str,
    content: str,
    severity: str = "must_obey",
    author: str = "owner",
    annotation_id: str | None = None,
    active: bool = True,
) -> tuple[dict[str, Any], dict[str, Any]]:
    with exclusive_write_lock(project_root):
        return _upsert_annotation_impl(project_root=project_root, target_id=target_id, content=content, severity=severity, author=author, annotation_id=annotation_id, active=active)


def _upsert_annotation_impl(
    project_root: str | Path,
    *,
    target_id: str,
    content: str,
    severity: str = "must_obey",
    author: str = "owner",
    annotation_id: str | None = None,
    active: bool = True,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Create or update an ANN-* human annotation bound to a node or GLOBAL."""
    tid = str(target_id or "").strip()
    if not tid:
        raise BaselineError("人工批注必须指定 target_id（节点 ID 或 GLOBAL）")
    if severity not in ("must_obey", "note"):
        raise BaselineError("severity 必须为 must_obey 或 note")
    if not str(content or "").strip():
        raise BaselineError("人工批注内容 content 不能为空")

    state = _load_baseline_raw(project_root)
    if tid not in _known_annotation_targets(state):
        raise BaselineError(f"target_id {tid} 不存在于任何已知节点，也不是 GLOBAL")

    annotations = state.setdefault("annotations", [])
    now = utc_now_iso()
    if annotation_id:
        idx = next((i for i, x in enumerate(annotations) if x.get("id") == annotation_id), None)
        if idx is None:
            raise BaselineError(f"未找到人工批注 {annotation_id}")
        record = copy.deepcopy(annotations[idx])
        record.update(
            {
                "target_id": tid,
                "content": str(content).strip(),
                "severity": severity,
                "author": author,
                "active": bool(active),
                "updated_at": now,
            }
        )
        record.setdefault("created_at", now)
        annotations[idx] = record
    else:
        record = {
            "id": next_id(state, "annotations"),
            "target_id": tid,
            "author": author,
            "severity": severity,
            "content": str(content).strip(),
            "active": bool(active),
            "created_at": now,
            "updated_at": now,
        }
        annotations.append(record)

    saved = _save_baseline_locked(project_root, state)
    return saved, copy.deepcopy(record)


def set_annotation_active(
    project_root: str | Path,
    annotation_id: str,
    active: bool,
) -> tuple[dict[str, Any], dict[str, Any]]:
    with exclusive_write_lock(project_root):
        return _set_annotation_active_impl(project_root=project_root, annotation_id=annotation_id, active=active)


def _set_annotation_active_impl(
    project_root: str | Path,
    annotation_id: str,
    active: bool,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Archive (active=False) or reactivate an ANN-* annotation."""
    state = _load_baseline_raw(project_root)
    annotations = state.setdefault("annotations", [])
    idx = next((i for i, x in enumerate(annotations) if x.get("id") == annotation_id), None)
    if idx is None:
        raise BaselineError(f"未找到人工批注 {annotation_id}")
    record = copy.deepcopy(annotations[idx])
    record["active"] = bool(active)
    record["updated_at"] = utc_now_iso()
    annotations[idx] = record
    saved = _save_baseline_locked(project_root, state)
    return saved, copy.deepcopy(record)


def _iter_matching_owned_files(root: Path, patterns: list[str]) -> list[tuple[str, Path]]:
    """Resolve owned-path exact files O(1) and prune glob walks at the directory level."""
    exact: list[str] = []
    globs: list[str] = []
    for raw in patterns or []:
        pat = normalize_rel_path(str(raw or ""))
        if not pat:
            continue
        if any(ch in pat for ch in "*?["):
            globs.append(pat)
        else:
            exact.append(pat)
    matched: dict[str, Path] = {}
    for pat in exact:
        full = root / pat
        if full.is_file():
            matched[pat] = full
        elif full.is_dir():
            # Preserve the historical exact-directory prefix semantics.
            globs.append(pat.rstrip("/") + "/**")
    if globs:
        skip_dirs = {".git", "__pycache__", ".anchorline", ".agents", "node_modules", ".venv", "venv", "dist", "build"}
        for current, dirnames, filenames in os.walk(root):
            current_path = Path(current)
            dirnames[:] = [
                d for d in dirnames
                if d not in skip_dirs
                and dir_can_match_any_pattern(
                    normalize_rel_path(str((current_path / d).relative_to(root))), globs
                )
            ]
            for fname in filenames:
                full = current_path / fname
                try:
                    rel = normalize_rel_path(str(full.relative_to(root)))
                except ValueError:
                    continue
                if any(path_matches_pattern(rel, pat) for pat in globs):
                    matched[rel] = full
    return sorted(matched.items(), key=lambda item: item[0])


def snapshot_owned_source_texts(project_root: str | Path, state: dict[str, Any]) -> None:
    """Persist the pre-lock source text of every CD-* owned file for git-less unified diffs.

    Per-file cap 128KB, total cap 2MB. The snapshot lives in ``.anchorline/baseline_texts.json``
    and is intentionally overwritten on each lock / passed verification so it always represents
    the last sealed code state.
    """
    root = Path(project_root).resolve()
    patterns: list[str] = []
    for cd in state.get("code_nodes", []) or []:
        if isinstance(cd, dict):
            patterns.extend(str(p) for p in cd.get("owned_paths", []) if str(p).strip())
    if not patterns:
        return
    texts: dict[str, str] = {}
    total = 0
    for rel, full in _iter_matching_owned_files(root, patterns):
        try:
            raw = full.read_bytes()
        except OSError:
            continue
        if len(raw) > 128 * 1024 or b"\x00" in raw[:4096]:
            continue
        if total + len(raw) > 2 * 1024 * 1024:
            break
        total += len(raw)
        texts[rel] = raw.decode("utf-8", errors="replace")
    try:
        _atomic_write_json(anchor_dir(root) / "baseline_texts.json", texts)
    except OSError:
        pass


def compute_target_code_sha256(
    project_root: str | Path,
    state: dict[str, Any],
    target_ids: list[str],
) -> str:
    """Aggregate fingerprint of every real file owned by the CD-* modules behind ``target_ids``.

    Direct CD-* targets, their FN-* parents and PRD-* targets all resolve to the same owned-path
    file set. Returns ``""`` when no owned file currently exists on disk (honest fallback).
    """
    root = Path(project_root).resolve()
    targets = [str(x) for x in target_ids or [] if str(x).strip()]
    target_set = set(targets)
    code_ids: set[str] = {t for t in targets if t.startswith("CD-")}
    for fn in state.get("function_nodes", []) or []:
        if not isinstance(fn, dict):
            continue
        if str(fn.get("id", "")) in target_set or (set(str(x) for x in fn.get("product_ids", [])) & target_set):
            code_ids.update(str(x) for x in fn.get("code_ids", []) if str(x).strip())
    patterns: list[str] = []
    for cd in state.get("code_nodes", []) or []:
        if isinstance(cd, dict) and str(cd.get("id", "")) in code_ids:
            patterns.extend(str(p) for p in cd.get("owned_paths", []) if str(p).strip())
    if not patterns:
        return ""

    matched = _iter_matching_owned_files(root, patterns)
    if not matched:
        return ""
    digests: list[str] = []
    for rel, full in matched:
        try:
            digests.append(rel + "\0" + hashlib.sha256(full.read_bytes()).hexdigest())
        except OSError:
            continue
    if not digests:
        return ""
    return hashlib.sha256("\n".join(digests).encode("utf-8")).hexdigest()[:16]


def _count_matching_files(root: Path, patterns: list[str]) -> int:
    if not patterns:
        return 0
    return len(_iter_matching_owned_files(root, patterns))


def reconcile_physical_anchors(
    project_root: str | Path,
    state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Read-only physical drift check: missing owned files or missing bound symbols/files."""
    root = Path(project_root).resolve()
    st = state if state is not None else load_baseline(root)
    drifted: list[dict[str, Any]] = []

    for cd in st.get("code_nodes", []):
        if cd.get("status") not in ("implemented", "verified"):
            continue
        owned = [str(p) for p in cd.get("owned_paths", []) if str(p).strip()]
        if owned and _count_matching_files(root, owned) == 0:
            drifted.append(
                {
                    "id": cd.get("id", ""),
                    "kind": "code_node",
                    "anchor_status": "MISSING_FILES",
                    "hint": "声明的归属源码文件当前不存在（可能已回滚或切换分支），建议核对并更新进度",
                }
            )

    for coll, kind in (("workflows", "workflow"), ("prompts", "prompt")):
        for node in st.get(coll, []):
            binding = node.get("source_anchor") if kind == "workflow" else node.get("source_binding")
            if not isinstance(binding, dict) or not str(binding.get("path", "")).strip():
                continue
            extracted = extract_source_content(root, binding)
            if extracted.get("status") in ("SOURCE_MISSING", "SYMBOL_MISSING", "SYNTAX_ERROR"):
                drifted.append(
                    {
                        "id": node.get("id", ""),
                        "kind": kind,
                        "anchor_status": "MISSING_SYMBOL_OR_FILE",
                        "status": str(extracted.get("status", "")),
                        "locked": bool(node.get("locked", False)),
                        "hint": (
                            f"物理源码锚点失步（{extracted.get('status')}）：{extracted.get('error') or extracted.get('path')}，"
                            "建议核对并更新节点进度或恢复源码"
                        ),
                    }
                )

    return {
        "ok": len(drifted) == 0,
        "drifted_count": len(drifted),
        "drifted_anchors": drifted,
        "by_id": {x["id"]: x for x in drifted},
    }


# ---------------------------------------------------------------------------
# V2: machine-global multi-project registry & session watermarks
# ---------------------------------------------------------------------------

def _migrate_legacy_projects(target: Path) -> None:
    """One-way, non-destructive migration of the legacy ~/.anchorline-hub/projects.json."""
    new_file = target / "projects.json"
    if new_file.exists():
        return
    legacy = (Path.home() / ".anchorline-hub" / "projects.json").resolve()
    if not legacy.is_file():
        return
    try:
        data = json.loads(legacy.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return
        projects = data.get("projects")
        if isinstance(projects, list):
            # Tag entries coming from the legacy hub so they remain visible before a baseline is
            # (re)created on disk; freshly registered projects are still filtered when stale.
            for item in projects:
                if isinstance(item, dict):
                    item.setdefault("_legacy_migrated", True)
        _atomic_write_json(new_file, data)
    except (OSError, json.JSONDecodeError):
        return


def resolve_plugin_data_dir() -> Path:
    """Resolve the plugin-global data directory: ANCHORLINE_DATA_DIR -> PLUGIN_DATA -> ~/.gemini/antigravity/plugin_data/anchorline."""
    for env_name in ("ANCHORLINE_DATA_DIR", "PLUGIN_DATA"):
        raw = os.environ.get(env_name, "").strip()
        if raw:
            path = Path(raw).expanduser().resolve()
            path.mkdir(parents=True, exist_ok=True)
            return path
    fallback = (Path.home() / ".gemini" / "antigravity" / "plugin_data" / "anchorline").resolve()
    fallback.mkdir(parents=True, exist_ok=True)
    _migrate_legacy_projects(fallback)
    return fallback


def _plugin_json_path(name: str) -> Path:
    return resolve_plugin_data_dir() / name


@contextmanager
def _plugin_registry_lock(timeout_sec: float = 8.0) -> Iterator[None]:
    """Cross-process lock for plugin-global registries (projects.json / session_state.json)."""
    lock_file = _plugin_json_path("registry.lock")
    deadline = time.monotonic() + timeout_sec
    fd: int | None = None
    while True:
        try:
            fd = os.open(str(lock_file), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, f"{os.getpid()} {utc_now_iso()}\n".encode("utf-8"))
            break
        except FileExistsError:
            try:
                if time.time() - lock_file.stat().st_mtime > 60.0:
                    lock_file.unlink(missing_ok=True)
                    continue
            except OSError:
                pass
            if time.monotonic() >= deadline:
                raise BaselineError(f"无法获取项目注册表锁: {lock_file}（请检查是否有并发会话正在写入）")
            time.sleep(0.05)
    try:
        yield
    finally:
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
        try:
            lock_file.unlink(missing_ok=True)
        except OSError:
            pass


def _norm_root_key(value: Any) -> str:
    """Canonical comparison key for project roots (resolve + normcase)."""
    raw = str(value or "").strip()
    if not raw:
        return ""
    try:
        return os.path.normcase(str(Path(raw).resolve()))
    except OSError:
        return os.path.normcase(raw)


def _read_plugin_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def register_project_in_hub(
    project_root: str | Path,
    state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Atomically upsert one project into <plugin_data_dir>/projects.json."""
    root = Path(project_root).resolve()
    if state is None:
        if not baseline_exists(root):
            return {}
        st = _load_baseline_raw(root)
    else:
        st = state

    meta = st.get("meta", {}) if isinstance(st, dict) else {}
    metrics = compute_progress_and_direction(st) if isinstance(st, dict) else {}
    lock = meta.get("baseline_lock", {}) if isinstance(meta, dict) else {}
    record = {
        "project_id": str(meta.get("project_id", "")),
        "project_name": str(meta.get("project_name", root.name)),
        "project_root": str(root),
        "baseline_version": str(meta.get("baseline_version", "v1.0")),
        "locked": bool(lock.get("locked", False)),
        "overall_pct": float(metrics.get("overall_pct", 0.0)),
        "updated_at": utc_now_iso(),
    }

    path = _plugin_json_path("projects.json")
    with _plugin_registry_lock():
        data = _read_plugin_json(path)
        projects = data.get("projects")
        if not isinstance(projects, list):
            projects = []

        norm_root = _norm_root_key(root)
        existing_idx = None
        for i, item in enumerate(projects):
            if not isinstance(item, dict):
                continue
            if norm_root and _norm_root_key(item.get("project_root", "")) == norm_root:
                existing_idx = i
                break
            if record["project_id"] and str(item.get("project_id", "")) == record["project_id"]:
                existing_idx = i
                break

        if existing_idx is None:
            projects.append(record)
        else:
            merged = dict(projects[existing_idx])
            merged.update(record)
            merged["project_root"] = str(root)
            projects[existing_idx] = merged

        data["projects"] = projects
        data["updated_at"] = utc_now_iso()
        _atomic_write_json(path, data)
    return record


def list_registered_projects() -> list[dict[str, Any]]:
    """Return hub-registered projects whose project_root still exists on disk."""
    data = _read_plugin_json(_plugin_json_path("projects.json"))
    projects = data.get("projects")
    if not isinstance(projects, list):
        return []
    alive: list[dict[str, Any]] = []
    for item in projects:
        if not isinstance(item, dict):
            continue
        raw_root = str(item.get("project_root", "")).strip()
        if not raw_root or not Path(raw_root).is_dir():
            continue
        if not baseline_exists(raw_root) and not item.get("_legacy_migrated"):
            # Drop stale registrations whose baseline.json has been removed.
            continue
        item["project_root"] = str(Path(raw_root).resolve())
        alive.append(item)
    return alive


def list_effective_projects() -> list[dict[str, Any]]:
    """HUD-safe registry view: deduped by normalized root, never leaks vanished %TEMP% test dirs."""
    seen: set[str] = set()
    effective: list[dict[str, Any]] = []
    for item in list_registered_projects():
        key = os.path.normcase(str(item.get("project_root", ""))).lower()
        if key and key not in seen:
            seen.add(key)
            effective.append(item)
    return effective


def get_session_watermark(conversation_id: str) -> dict[str, Any]:
    data = _read_plugin_json(_plugin_json_path("session_state.json"))
    sessions = data.get("sessions")
    if not isinstance(sessions, dict):
        return {}
    record = sessions.get(str(conversation_id))
    return copy.deepcopy(record) if isinstance(record, dict) else {}


def update_session_watermark(conversation_id: str, **fields: Any) -> None:
    """Atomically update one conversation watermark, retaining the most recent 200 sessions."""
    cid = str(conversation_id)
    path = _plugin_json_path("session_state.json")
    with _plugin_registry_lock():
        data = _read_plugin_json(path)
        sessions = data.get("sessions")
        if not isinstance(sessions, dict):
            sessions = {}

        record = sessions.pop(cid, {})
        if not isinstance(record, dict):
            record = {}
        record.update(fields)
        record.setdefault("updated_at", utc_now_iso())
        sessions[cid] = record

        if len(sessions) > 200:
            drop_count = len(sessions) - 200
            for old_key in list(sessions.keys())[:drop_count]:
                sessions.pop(old_key, None)

        data["sessions"] = sessions
        data["updated_at"] = utc_now_iso()
        _atomic_write_json(path, data)
