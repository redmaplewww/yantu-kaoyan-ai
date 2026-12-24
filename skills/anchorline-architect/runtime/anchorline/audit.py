"""Change Impact Analyzer, Product Usage-Logic Drift Detector, 8-Gate Work Path Auditor, and Workflow/Prompt Reference Vault."""

from __future__ import annotations

import ast
import difflib
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any

from .docs_gen import check_artifacts_freshness
from .extractor import build_side_by_side_diff, extract_source_content, infer_extraction_mode
from .schema import (
    ANCHOR_DIR_NAME,
    PATH_COMPLIANCE_VERDICTS,
    USAGE_LOGIC_VERDICTS,
    dir_matches_sandbox,
    normalize_rel_path,
    path_matches_pattern,
    sha256_text,
    utc_now_iso,
    validate_baseline_state,
)
from .store import compute_target_code_sha256, load_baseline, next_id, reconcile_physical_anchors, save_baseline

DRIFT_STATUSES = ("LIVE_DRIFT_DETECTED", "SOURCE_MISSING", "SYMBOL_MISSING", "SYNTAX_ERROR")

IGNORED_PREFIXES = (
    f"{ANCHOR_DIR_NAME}/",
    ".git/",
    ".agents/",
    ".project-to-act/",
    "__pycache__/",
    ".pytest_cache/",
    ".mypy_cache/",
    ".ruff_cache/",
    "node_modules/",
    ".venv/",
    "venv/",
    "dist/",
    "build/",
)
IGNORED_EXACT_FILES = {"AGENTS.md", "CLAUDE.md"}
IGNORED_SUFFIXES = (".pyc", ".pyo", ".pyd", ".DS_Store")
IGNORED_DIR_NAMES = {
    ".git",
    ".anchorline",
    ".agents",
    ".project-to-act",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "node_modules",
    ".venv",
    "venv",
    "dist",
    "build",
}
BINARY_SUFFIXES = (
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".zip", ".tar", ".gz", ".7z",
    ".exe", ".dll", ".so", ".dylib", ".pyd", ".woff", ".woff2", ".ttf", ".db", ".sqlite",
    ".sqlite3", ".pt", ".onnx", ".bin", ".mp4", ".mp3",
)
MAX_SCAN_FILE_BYTES = 512 * 1024


def _looks_binary(path: Path) -> bool:
    try:
        if path.stat().st_size > MAX_SCAN_FILE_BYTES:
            return True
        with path.open("rb") as fh:
            return b"\x00" in fh.read(4096)
    except OSError:
        return True


def _is_ignored_path(rp: str, root: Path | None = None) -> bool:
    if not rp or rp in IGNORED_EXACT_FILES:
        return True
    if any(rp.startswith(p) for p in IGNORED_PREFIXES):
        return True
    padded = f"/{rp}"
    if "/__pycache__/" in padded or "/.agents/" in padded or "/.project-to-act/" in padded or ".egg-info/" in rp:
        return True
    if rp.endswith(IGNORED_SUFFIXES):
        return True
    if rp.endswith(("/AGENTS.md", "/CLAUDE.md")) and root is not None:
        parent_dir = (root / rp).parent
        if (parent_dir / ".agents").is_dir():
            return True
    return False


def _run_git(root: Path, args: list[str]) -> tuple[int, str]:
    kwargs: dict[str, Any] = {}
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.run(
            # core.quotepath=false keeps UTF-8 paths verbatim instead of octal-escaped mojibake.
            ["git", "-c", "core.quotepath=false", *args],
            cwd=str(root),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            **kwargs,
        )
        return proc.returncode, proc.stdout
    except (OSError, subprocess.SubprocessError):
        return 1, ""


def _is_git_repo(root: Path) -> bool:
    code, out = _run_git(root, ["rev-parse", "--is-inside-work-tree"])
    return code == 0 and out.strip() == "true"


def _extract_python_ast_info(source: str) -> dict[str, Any]:
    """Extract symbols, signatures, CLI commands, routes, and imports from Python source."""
    symbols: dict[str, str] = {}
    imports: list[str] = []
    public_surfaces: set[str] = set()
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return {"symbols": symbols, "imports": imports, "public_surfaces": sorted(public_surfaces)}

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            arg_names = [a.arg for a in node.args.args]
            sig = f"def {node.name}({', '.join(arg_names)})"
            symbols[node.name] = sig
            if not node.name.startswith("_"):
                public_surfaces.add(sig)
        elif isinstance(node, ast.ClassDef):
            methods = [
                f"{m.name}({', '.join(a.arg for a in m.args.args)})"
                for m in node.body
                if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)) and not m.name.startswith("_")
            ]
            sig = f"class {node.name}[{'; '.join(methods)}]"
            symbols[node.name] = sig
            public_surfaces.add(node.name)

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            prefix = "." * int(node.level or 0)
            module = node.module or ""
            imports.append(prefix + module)
            # ``from . import cli`` must resolve to ``.cli`` / ``anchorline/cli.py``; recording only
            # the package prefix lets forbidden_dependencies (CD-011) checks be silently bypassed.
            for alias in node.names:
                if alias.name == "*":
                    continue
                imports.append(f"{prefix}{module}.{alias.name}" if module else f"{prefix}{alias.name}")
        elif isinstance(node, ast.Call):
            # Detect argparse subparsers: add_parser("cmd")
            if isinstance(node.func, ast.Attribute) and node.func.attr == "add_parser" and node.args:
                first = node.args[0]
                if isinstance(first, ast.Constant) and isinstance(first.value, str):
                    public_surfaces.add(f"cli:{first.value}")

    # MCP public tools: module-level TOOLS_SCHEMA = [{"name": "..."}, ...]
    for node in tree.body:
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if not any(isinstance(t, ast.Name) and t.id == "TOOLS_SCHEMA" for t in targets):
                continue
            value = node.value
            if not isinstance(value, (ast.List, ast.Tuple)):
                continue
            for element in value.elts:
                if not isinstance(element, ast.Dict):
                    continue
                for key, val in zip(element.keys, element.values):
                    if (
                        isinstance(key, ast.Constant)
                        and key.value == "name"
                        and isinstance(val, ast.Constant)
                        and isinstance(val.value, str)
                        and val.value.strip()
                    ):
                        public_surfaces.add(f"mcp:{val.value.strip()}")

    return {"symbols": symbols, "imports": imports, "public_surfaces": sorted(public_surfaces)}


def _extract_js_ts_info(source: str) -> dict[str, Any]:
    symbols: dict[str, str] = {}
    imports: list[str] = []
    public_surfaces: set[str] = set()
    for m in re.finditer(r"\bexport\s+(?:async\s+)?(?:function|class|const)\s+([A-Za-z0-9_$]+)", source):
        name = m.group(1)
        symbols[name] = f"export {name}"
        public_surfaces.add(name)
    for m in re.finditer(r"\bimport\s+.*?\bfrom\s+['\"]([^'\"]+)['\"]", source):
        imports.append(m.group(1))
    return {"symbols": symbols, "imports": imports, "public_surfaces": sorted(public_surfaces)}


def _analyze_file_symbols_and_imports(
    root: Path,
    rel_path: str,
    old_source: str | None,
) -> dict[str, Any]:
    full = root / rel_path
    new_source = full.read_text(encoding="utf-8", errors="replace") if full.is_file() else ""
    ext = full.suffix.lower()

    if ext == ".py":
        new_info = _extract_python_ast_info(new_source)
        old_info = _extract_python_ast_info(old_source) if old_source is not None else {"symbols": {}, "public_surfaces": []}
    elif ext in (".ts", ".tsx", ".js", ".jsx", ".mjs"):
        new_info = _extract_js_ts_info(new_source)
        old_info = _extract_js_ts_info(old_source) if old_source is not None else {"symbols": {}, "public_surfaces": []}
    else:
        return {"changed_symbols": [], "imports": [], "surface_changes": [], "new_source": new_source}

    changed_syms: list[str] = []
    old_syms = old_info.get("symbols", {})
    new_syms = new_info.get("symbols", {})
    if old_source is None:
        changed_syms = [f"+{k}" for k in sorted(new_syms.keys())[:12]]
    else:
        for k, v in new_syms.items():
            if k not in old_syms:
                changed_syms.append(f"+{k}")
            elif old_syms[k] != v:
                changed_syms.append(f"~{k}")
        for k in old_syms:
            if k not in new_syms:
                changed_syms.append(f"-{k}")

    surface_changes: list[str] = []
    if old_source is not None:
        old_pub = set(old_info.get("public_surfaces", []))
        new_pub = set(new_info.get("public_surfaces", []))
        for removed in sorted(old_pub - new_pub):
            surface_changes.append(f"移除/变更公共签名: {removed}")
        for added in sorted(new_pub - old_pub):
            surface_changes.append(f"新增公共签名: {added}")

    return {
        "changed_symbols": changed_syms[:16],
        "imports": new_info.get("imports", []),
        "surface_changes": surface_changes[:12],
        "new_source": new_source,
    }


def collect_change_delta(
    project_root: str | Path,
    *,
    diff_scope: str = "working",
    git_ref: str = "HEAD~1..HEAD",
    explicit_files: list[str] | None = None,
    sandbox_whitelist: list[str] | None = None,
) -> dict[str, Any]:
    """Collect changed files, +/- line counts, AST symbol changes, and imports.

    Files matching ``sandbox_whitelist`` are reported separately in ``sandbox_files`` and never
    contribute to business ``changed_files`` / orphan detection.
    """
    root = Path(project_root).resolve()
    raw_entries: dict[str, dict[str, Any]] = {}
    anchor_files_touched: list[str] = []
    sandbox_files: set[str] = set()
    whitelist = [str(p) for p in (sandbox_whitelist or []) if str(p).strip()]

    def is_sandbox(rel_path: str) -> bool:
        return bool(whitelist) and any(path_matches_pattern(rel_path, pat) for pat in whitelist)

    if explicit_files is not None:
        for f in explicit_files:
            rp = normalize_rel_path(f)
            if not rp:
                continue
            if rp.startswith(f"{ANCHOR_DIR_NAME}/"):
                anchor_files_touched.append(rp)
                continue
            if _is_ignored_path(rp, root):
                continue
            if is_sandbox(rp):
                sandbox_files.add(rp)
                continue
            full = root / rp
            lines_n = len(full.read_text(encoding="utf-8", errors="replace").splitlines()) if full.is_file() else 0
            raw_entries[rp] = {"path": rp, "status": "M" if full.is_file() else "D", "additions": lines_n, "deletions": 0}
        return _enrich_delta_entries(
            root,
            raw_entries,
            anchor_files_touched,
            sandbox_files=sorted(sandbox_files),
            diff_scope="explicit",
            git_ref="explicit",
        )

    if not _is_git_repo(root):
        # Non-git fallback: pruned walk over workspace business files only. When the project keeps a
        # session-track baseline snapshot, compare against it so untouched files are not reported as
        # brand-new changes (otherwise PATH-03 flags every file outside the claimed focus scope).
        prior: dict[str, dict[str, Any]] = {}
        try:
            tracks_file = root / ANCHOR_DIR_NAME / "session_tracks.json"
            if tracks_file.is_file():
                snapshot = json.loads(tracks_file.read_text(encoding="utf-8")).get("baseline_snapshot")
                prior = snapshot if isinstance(snapshot, dict) else {}
        except (OSError, json.JSONDecodeError):
            prior = {}
        prior_texts = _load_baseline_texts(root)
        seen: set[str] = set()
        for dirpath, dirnames, filenames in os.walk(root):
            base = Path(dirpath)
            dirnames[:] = sorted(
                d for d in dirnames
                if d not in IGNORED_DIR_NAMES and not d.endswith(".egg-info")
                and not dir_matches_sandbox(normalize_rel_path(str((base / d).relative_to(root))), whitelist)
            )
            for fname in sorted(filenames):
                p = base / fname
                if not p.is_file():
                    continue
                rp = normalize_rel_path(str(p.relative_to(root)))
                if rp.startswith(f"{ANCHOR_DIR_NAME}/"):
                    anchor_files_touched.append(rp)
                    continue
                if _is_ignored_path(rp, root):
                    continue
                if is_sandbox(rp):
                    sandbox_files.add(rp)
                    continue
                if rp.lower().endswith(BINARY_SUFFIXES) or _looks_binary(p):
                    continue
                seen.add(rp)
                if prior:
                    record = prior.get(rp) if isinstance(prior.get(rp), dict) else None
                    if record is not None:
                        raw = p.read_bytes()
                        same = hashlib.sha256(raw).hexdigest()[:12] == str(record.get("sha", ""))
                        same = same and len(raw.decode("utf-8", errors="replace").splitlines()) == int(record.get("lines", 0) or 0)
                        if same:
                            continue
                        raw_entries[rp] = {"path": rp, "status": "M", "additions": 0, "deletions": 0}
                        continue
                raw_entries[rp] = {"path": rp, "status": "A", "additions": 0, "deletions": 0}
        if prior_texts:
            # Non-git scans have no numstat; recover true +/- counts from the sealed-text hunk.
            for rp, entry in raw_entries.items():
                if entry["additions"] or entry["deletions"]:
                    continue
                hunk = build_file_diff_hunk(root, rp, baseline_texts=prior_texts)
                if "@@" in hunk:
                    entry["additions"], entry["deletions"] = _count_diff_hunk_changes(hunk)
        if prior:
            for rp in sorted(set(prior) - seen):
                if _is_ignored_path(rp, root) or is_sandbox(rp):
                    continue
                raw_entries[rp] = {"path": rp, "status": "D", "additions": 0, "deletions": 0}
        return _enrich_delta_entries(
            root,
            raw_entries,
            anchor_files_touched,
            sandbox_files=sorted(sandbox_files),
            diff_scope="non-git-scan",
            git_ref="workspace",
        )

    # Git repository diff extraction
    base_ref_for_old = "HEAD"
    if diff_scope == "staged":
        _, numstat = _run_git(root, ["diff", "--cached", "--numstat"])
        _, namestat = _run_git(root, ["diff", "--cached", "--name-status"])
    elif diff_scope == "commit_range":
        base_ref_for_old = git_ref.split("..")[0] if ".." in git_ref else f"{git_ref}~1"
        _, numstat = _run_git(root, ["diff", git_ref, "--numstat"])
        _, namestat = _run_git(root, ["diff", git_ref, "--name-status"])
    else:
        # working tree (staged + unstaged + untracked)
        code_h, _ = _run_git(root, ["rev-parse", "--verify", "HEAD"])
        if code_h == 0:
            _, numstat = _run_git(root, ["diff", "HEAD", "--numstat"])
            _, namestat = _run_git(root, ["diff", "HEAD", "--name-status"])
        else:
            base_ref_for_old = ""
            _, numstat = _run_git(root, ["diff", "--numstat"])
            _, namestat = _run_git(root, ["diff", "--name-status"])
        _, untracked = _run_git(root, ["ls-files", "--others", "--exclude-standard"])
        for uline in untracked.splitlines():
            rp = normalize_rel_path(uline)
            if not rp:
                continue
            if rp.startswith(f"{ANCHOR_DIR_NAME}/"):
                anchor_files_touched.append(rp)
                continue
            if _is_ignored_path(rp, root):
                continue
            if is_sandbox(rp):
                sandbox_files.add(rp)
                continue
            full = root / rp
            lc = len(full.read_text(encoding="utf-8", errors="replace").splitlines()) if full.is_file() else 0
            raw_entries[rp] = {"path": rp, "status": "A", "additions": lc, "deletions": 0}

    status_map: dict[str, str] = {}
    for line in namestat.splitlines():
        parts = line.split("\t")
        if len(parts) >= 2:
            st_code = parts[0][0]
            rp = normalize_rel_path(parts[-1])
            status_map[rp] = st_code

    for line in numstat.splitlines():
        parts = line.split("\t")
        if len(parts) >= 3:
            add_s, del_s, rp_raw = parts[0], parts[1], parts[2]
            rp = normalize_rel_path(rp_raw)
            if rp.startswith(f"{ANCHOR_DIR_NAME}/"):
                anchor_files_touched.append(rp)
                continue
            if _is_ignored_path(rp, root):
                continue
            if is_sandbox(rp):
                sandbox_files.add(rp)
                continue
            adds = int(add_s) if add_s.isdigit() else 0
            dels = int(del_s) if del_s.isdigit() else 0
            raw_entries[rp] = {
                "path": rp,
                "status": status_map.get(rp, "M"),
                "additions": adds,
                "deletions": dels,
            }

    return _enrich_delta_entries(
        root,
        raw_entries,
        anchor_files_touched,
        sandbox_files=sorted(sandbox_files),
        diff_scope=diff_scope,
        git_ref=git_ref if diff_scope == "commit_range" else base_ref_for_old,
    )


def _enrich_delta_entries(
    root: Path,
    raw_entries: dict[str, dict[str, Any]],
    anchor_files_touched: list[str],
    *,
    sandbox_files: list[str] | None = None,
    diff_scope: str,
    git_ref: str,
) -> dict[str, Any]:
    enriched: list[dict[str, Any]] = []
    base_commit = git_ref.split("..")[0] if ".." in git_ref else git_ref
    can_git_show = _is_git_repo(root) and bool(base_commit) and base_commit not in ("explicit", "workspace")

    for rp in sorted(raw_entries.keys()):
        entry = dict(raw_entries[rp])
        old_src: str | None = None
        if can_git_show and entry["status"] != "A":
            code, out = _run_git(root, ["show", f"{base_commit}:{rp}"])
            if code == 0:
                old_src = out
        info = _analyze_file_symbols_and_imports(root, rp, old_src)
        entry["symbols"] = info["changed_symbols"]
        entry["imports"] = info["imports"]
        entry["surface_changes"] = info["surface_changes"]
        entry["_new_source"] = info["new_source"]
        enriched.append(entry)

    return {
        "diff_scope": diff_scope,
        "git_ref": git_ref,
        "changed_files": enriched,
        "anchor_files_touched": sorted(set(anchor_files_touched)),
        "sandbox_files": sorted(set(sandbox_files or [])),
    }


def inspect_references_and_forensics(
    project_root: str | Path,
    state: dict[str, Any] | None = None,
    query: str = "",
) -> dict[str, Any]:
    """Forensics & Reference Vault for Workflows (WF-*) and System Prompts (PRM-*).

    Compares locked baseline snapshots against live repository files so developers can immediately
    find references and diagnose whether live code drifted or the baseline itself needs amendment.
    """
    root = Path(project_root).resolve()
    st = state or load_baseline(root)
    q = query.strip().lower()

    prompt_reports: list[dict[str, Any]] = []
    for prm in st.get("prompts", []):
        pid = prm.get("id", "")
        haystack = " ".join(
            [
                pid,
                prm.get("title", ""),
                prm.get("role", ""),
                prm.get("purpose", ""),
                prm.get("design_rationale", ""),
                (prm.get("source_binding") or {}).get("path", ""),
            ]
        ).lower()
        if q and q not in haystack and q not in prm.get("canonical_text", "").lower():
            continue

        canonical = prm.get("canonical_text", "")
        expected_sha = prm.get("content_sha256") or sha256_text(canonical)
        binding = prm.get("source_binding") or {}
        bind_path = normalize_rel_path(binding.get("path", ""))
        binding_mode = infer_extraction_mode(binding, bind_path)
        symbol = str(binding.get("symbol", "") or "")
        line_start: int | None = None
        line_end: int | None = None
        extracted_text = ""
        side_by_side: list[dict[str, Any]] = []

        live_status = "SNAPSHOT_ONLY"
        live_sha = ""
        diff_text = ""
        missing_invariants: list[str] = []
        triggered_forbidden: list[str] = []
        output_contract = str(prm.get("output_contract") or "").strip()
        output_contract_missing = False
        diagnosis = "基线参照快照完好（未绑定外部独立文件，可直接作为权威提示词源引用）。"

        if bind_path:
            extracted = extract_source_content(root, binding)
            binding_mode = str(extracted.get("mode", binding_mode))
            symbol = str(extracted.get("symbol") or symbol)
            line_start = extracted.get("line_start")
            line_end = extracted.get("line_end")
            ex_status = extracted.get("status", "")
            if ex_status in ("SOURCE_MISSING", "SYMBOL_MISSING", "SYNTAX_ERROR"):
                live_status = ex_status
                diagnosis = f"提示词源码提取失败（{ex_status}）：{extracted.get('error', '')}"
            elif ex_status == "OK":
                extracted_text = str(extracted.get("text", ""))
                live_sha = sha256_text(extracted_text)
                for inv in prm.get("must_keep_invariants", []):
                    if inv and inv not in extracted_text:
                        missing_invariants.append(inv)
                for forb in prm.get("must_never_patterns", []):
                    if forb and forb in extracted_text:
                        triggered_forbidden.append(forb)
                output_contract_missing = bool(
                    output_contract
                    and extracted_text
                    and output_contract not in extracted_text
                    and canonical.strip()
                    and live_sha != expected_sha
                    and not missing_invariants
                    and not triggered_forbidden
                )
                side_by_side = build_side_by_side_diff(canonical, extracted_text)

                if (
                    live_sha == expected_sha
                    and not missing_invariants
                    and not triggered_forbidden
                    and not output_contract_missing
                ):
                    live_status = "MATCHED_BASELINE"
                    diagnosis = (
                        "当前源码与最高基线完全一致（哈希与全部语义不变量均吻合）。"
                        "若运行表现仍异常，说明问题出在当初基线设计假设本身，请审阅下方设计初衷并通过 amend 迭代版本。"
                    )
                elif (
                    (canonical.strip() in extracted_text if canonical.strip() else True)
                    and not missing_invariants
                    and not triggered_forbidden
                    and not output_contract_missing
                ):
                    live_status = "MATCHED_BASELINE"
                    diagnosis = "源码完整包含基线提示词核心段落且全部 must_keep 不变量均在线。"
                else:
                    live_status = "LIVE_DRIFT_DETECTED"
                    diff_lines = list(
                        difflib.unified_diff(
                            canonical.strip().splitlines(),
                            extracted_text.strip().splitlines(),
                            fromfile=f"baseline:{pid}@v{prm.get('version', 1)}",
                            tofile=f"live:{bind_path}",
                            lineterm="",
                        )
                    )
                    diff_text = "\n".join(diff_lines[:80])
                    diagnosis = (
                        f"检测到实现漂移：源码 `{bind_path}` 中的提示词已偏离锁定基线 v{prm.get('version', 1)}！"
                        "请核对下方逐行差异：若属误改请按基线回滚；若属有意优化请补交 AMD-* 受控变更单。"
                    )
                    if output_contract_missing:
                        diagnosis += f" 另外 output_contract 未在源码中兑现：{output_contract[:80]}"
            else:
                live_status = "SOURCE_MISSING"
                diagnosis = f"提示词源码绑定无法解析（{ex_status}）：{extracted.get('error', '')}"

        prompt_reports.append(
            {
                "id": pid,
                "title": prm.get("title", ""),
                "role": prm.get("role", ""),
                "version": prm.get("version", 1),
                "locked": bool(prm.get("locked", False)),
                "design_rationale": prm.get("design_rationale") or prm.get("purpose", ""),
                "source_path": bind_path,
                "binding_mode": binding_mode,
                "symbol": symbol,
                "line_start": line_start,
                "line_end": line_end,
                "baseline_sha256": expected_sha,
                "live_sha256": live_sha,
                "live_status": live_status,
                "must_keep_invariants": prm.get("must_keep_invariants", []),
                "must_never_patterns": prm.get("must_never_patterns", []),
                "missing_invariants": missing_invariants,
                "triggered_forbidden": triggered_forbidden,
                "output_contract_missing": output_contract_missing,
                "anti_regression_cases": prm.get("anti_regression_cases", []),
                "canonical_text": canonical,
                "extracted_text": extracted_text,
                "output_contract": prm.get("output_contract", ""),
                "diff_text": diff_text,
                "unified_diff": diff_text,
                "side_by_side_diff": side_by_side,
                "history_count": len(prm.get("history", [])),
                "history": prm.get("history", []),
                "diagnosis": diagnosis,
            }
        )

    workflow_reports: list[dict[str, Any]] = []
    prompt_status_map = {r["id"]: r["live_status"] for r in prompt_reports}
    for wf in st.get("workflows", []):
        wid = wf.get("id", "")
        haystack = " ".join(
            [
                wid,
                wf.get("title", ""),
                wf.get("trigger", ""),
                wf.get("purpose", ""),
                wf.get("design_rationale", ""),
                json_steps := " ".join(str(s.get("action", "")) + " " + str(s.get("code_anchor", "")) for s in wf.get("steps", [])),
            ]
        ).lower()
        if q and q not in haystack:
            continue

        anc = wf.get("source_anchor") or {}
        anc_path = normalize_rel_path(anc.get("path", ""))
        binding_mode = infer_extraction_mode(anc, anc_path)
        symbol = str(anc.get("symbol") or "")
        wf_status = "MATCHED_BASELINE"
        wf_issues: list[str] = []
        extracted_text = ""
        wf_unified = ""
        side_by_side: list[dict[str, Any]] = []
        line_start: int | None = None
        line_end: int | None = None

        if anc_path:
            extracted = extract_source_content(root, anc)
            binding_mode = str(extracted.get("mode", binding_mode))
            symbol = str(extracted.get("symbol") or symbol)
            line_start = extracted.get("line_start")
            line_end = extracted.get("line_end")
            ex_status = extracted.get("status", "")
            if ex_status in ("SOURCE_MISSING", "SYMBOL_MISSING", "SYNTAX_ERROR"):
                wf_status = ex_status
                wf_issues.append(f"工作流源码锚点提取失败（{ex_status}）：{extracted.get('error', '')}")
            elif ex_status == "OK":
                extracted_text = str(extracted.get("text", ""))
                canonical_excerpt = wf.get("canonical_source_excerpt", "")
                if canonical_excerpt.strip():
                    side_by_side = build_side_by_side_diff(canonical_excerpt, extracted_text)
                    wf_unified = "\n".join(
                        list(
                            difflib.unified_diff(
                                canonical_excerpt.strip().splitlines(),
                                extracted_text.strip().splitlines(),
                                fromfile=f"baseline:{wid}@v{wf.get('version', 1)}",
                                tofile=f"live:{anc_path}",
                                lineterm="",
                            )
                        )[:80]
                    )
                    if sha256_text(canonical_excerpt) != sha256_text(extracted_text):
                        wf_status = "LIVE_DRIFT_DETECTED"
                        wf_issues.append(f"源码 `{anc_path}` 的函数实现已偏离基线快照 `canonical_source_excerpt`")

        # Check step code_anchors and prompt_ids
        for stp in wf.get("steps", []):
            p_ref = stp.get("prompt_id", "")
            if p_ref and prompt_status_map.get(p_ref) in DRIFT_STATUSES:
                wf_status = "LIVE_DRIFT_DETECTED"
                wf_issues.append(f"步骤 {stp.get('id')} 关联的系统提示词 {p_ref} 发生漂移或丢失")

        wf_diag = (
            "工作流源码锚点与关联提示词均符合基线设计。若怀疑流程逻辑缺陷，请对照下方各步守卫条件(Guard)与失败分支。"
            if wf_status == "MATCHED_BASELINE"
            else "；".join(wf_issues)
        )
        workflow_reports.append(
            {
                "id": wid,
                "title": wf.get("title", ""),
                "version": wf.get("version", 1),
                "locked": bool(wf.get("locked", False)),
                "trigger": wf.get("trigger", ""),
                "design_rationale": wf.get("design_rationale") or wf.get("purpose", ""),
                "invariants": wf.get("invariants", []),
                "steps": wf.get("steps", []),
                "source_anchor": anc,
                "binding_mode": binding_mode,
                "symbol": symbol,
                "line_start": line_start,
                "line_end": line_end,
                "canonical_source_excerpt": wf.get("canonical_source_excerpt", ""),
                "excerpt_anchored": bool(str(wf.get("canonical_source_excerpt", "")).strip()),
                "extracted_text": extracted_text,
                "anti_regression_cases": wf.get("anti_regression_cases", []),
                "side_by_side_diff": side_by_side,
                "unified_diff": wf_unified,
                "live_status": wf_status,
                "issues": wf_issues,
                "history_count": len(wf.get("history", [])),
                "history": wf.get("history", []),
                "diagnosis": wf_diag,
            }
        )

    drift_items = [
        r for r in prompt_reports + workflow_reports if r["live_status"] in DRIFT_STATUSES
    ]
    return {
        "query": query,
        "prompts": prompt_reports,
        "workflows": workflow_reports,
        "drift_count": len(drift_items),
        "has_drift": len(drift_items) > 0,
    }


def _resolve_import_to_code_ids(
    imp: str,
    importer_path: str,
    code_nodes: list[dict[str, Any]],
) -> set[str]:
    """Map a Python/TS import string to matching CD-* module IDs."""
    matched: set[str] = set()
    imp_clean = imp.strip()
    if not imp_clean:
        return matched

    importer_dir = str(Path(importer_path).parent).replace("\\", "/")
    candidate_paths: list[str] = []
    if imp_clean.startswith("."):
        dots = len(imp_clean) - len(imp_clean.lstrip("."))
        rel_tail = imp_clean.lstrip(".").replace(".", "/")
        base_parts = [p for p in importer_dir.split("/") if p and p != "."]
        up = max(0, dots - 1)
        kept = base_parts[: max(0, len(base_parts) - up)]
        joined = "/".join([*kept, rel_tail]).strip("/")
        if joined:
            candidate_paths.extend([joined, f"{joined}.py", f"{joined}/__init__.py", f"{joined}.ts"])
    else:
        slash_form = imp_clean.replace(".", "/")
        candidate_paths.extend([slash_form, f"{slash_form}.py", f"{slash_form}/__init__.py", f"{slash_form}.ts"])

    candidate_paths = [normalize_rel_path(c.replace("//", "/")) for c in candidate_paths if c]
    for cd in code_nodes:
        cid = cd.get("id", "")
        for pat in cd.get("owned_paths", []):
            for cand in candidate_paths:
                if path_matches_pattern(cand, pat):
                    matched.add(cid)
    return matched


def evaluate_evidence_freshness(project_root: str | Path, state: dict[str, Any]) -> dict[str, Any]:
    """Detect verified nodes whose latest EVD-* code_tree_sha256 no longer matches disk.

    Legacy evidence recorded before V2.1 carries an empty ``code_tree_sha256`` and is exempt so the
    historical baseline remains 100% backward compatible instead of suddenly turning stale.
    """
    root = Path(project_root).resolve()
    evidence = [e for e in state.get("evidence", []) if isinstance(e, dict) and e.get("passed") is True]
    stale: list[dict[str, Any]] = []
    total_verified = 0
    for coll, track in (
        ("product_nodes", "product"),
        ("function_nodes", "function"),
        ("code_nodes", "code"),
    ):
        for node in state.get(coll, []) or []:
            if not isinstance(node, dict) or node.get("status") != "verified":
                continue
            total_verified += 1
            nid = str(node.get("id", ""))
            matched = [
                evd for evd in evidence
                if str(evd.get("track", "")) == track and nid in [str(x) for x in evd.get("target_ids", [])]
            ]
            if not matched:
                continue
            latest = matched[-1]
            by_target = latest.get("code_sha_by_target") if isinstance(latest.get("code_sha_by_target"), dict) else {}
            if nid in by_target:
                recorded = str(by_target.get(nid) or "")
                current = compute_target_code_sha256(root, state, [nid]) if recorded else ""
            else:
                recorded = str(latest.get("code_tree_sha256") or "")
                scope_ids = [str(x) for x in (latest.get("target_ids") or [nid]) if str(x).strip()]
                current = compute_target_code_sha256(root, state, scope_ids) if recorded else ""
            if not recorded:
                continue
            if current and current != recorded:
                stale.append(
                    {
                        "id": nid,
                        "evd_id": str(latest.get("id", "")),
                        "recorded_sha": recorded,
                        "current_sha": current,
                        "test_anchors": list(node.get("test_anchors") or []),
                    }
                )
    stale_ids = {item["id"] for item in stale}
    honest_pct = round(((total_verified - len(stale_ids)) / total_verified) * 100.0, 1) if total_verified else 100.0
    return {
        "stale_verified_nodes": stale,
        "honest_verified_pct": honest_pct,
        "verified_node_count": total_verified,
    }


def _load_baseline_texts(root: Path) -> dict[str, str]:
    path = root / ANCHOR_DIR_NAME / "baseline_texts.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    except (OSError, json.JSONDecodeError):
        return {}
    return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}


def build_file_diff_hunk(
    project_root: str | Path,
    rel_path: str,
    *,
    new_source: str | None = None,
    baseline_texts: dict[str, str] | None = None,
    max_lines: int = 120,
) -> str:
    """Unified diff hunk for one file: git first, then sealed baseline text, then line preview."""
    root = Path(project_root).resolve()
    rel = normalize_rel_path(rel_path)
    if not rel:
        return ""
    if new_source is None:
        full = root / rel
        try:
            raw = full.read_bytes() if full.is_file() else b""
        except OSError:
            raw = b""
        new_source = raw[:128 * 1024].decode("utf-8", errors="replace") if b"\x00" not in raw[:4096] else ""
    new_source = new_source or ""

    if (root / ".git").exists():
        code, out = _run_git(root, ["diff", "-U3", "--", rel])
        if code == 0 and out.strip():
            return "\n".join(out.splitlines()[:max_lines])

    texts = baseline_texts if baseline_texts is not None else _load_baseline_texts(root)
    old_text = texts.get(rel)
    if old_text is not None:
        hunk = list(
            difflib.unified_diff(
                old_text.splitlines(),
                new_source.splitlines(),
                fromfile=f"a/{rel}",
                tofile=f"b/{rel}",
                lineterm="",
                n=3,
            )
        )
        if hunk:
            return "\n".join(hunk[:max_lines])

    if new_source.strip():
        preview = [f"{idx:>4} | {line}" for idx, line in enumerate(new_source.splitlines()[:40], start=1)]
        return "\n".join(preview[:max_lines])
    return ""


def _count_diff_hunk_changes(diff_hunk: str) -> tuple[int, int]:
    """Count real +/- lines in a unified diff hunk (file headers excluded)."""
    additions = deletions = 0
    for line in str(diff_hunk or "").splitlines():
        if line.startswith("+") and not line.startswith("+++"):
            additions += 1
        elif line.startswith("-") and not line.startswith("---"):
            deletions += 1
    return additions, deletions


def audit_project_changes(
    project_root: str | Path,
    *,
    diff_scope: str = "working",
    git_ref: str = "HEAD~1..HEAD",
    explicit_files: list[str] | None = None,
    record_to_ledger: bool = False,
    summary_note: str = "",
    session_id: str = "",
    strict_focus: bool = False,
) -> dict[str, Any]:
    """Full 3D Change Impact + Product Usage-Logic Drift + 8-Gate Work Path Compliance Audit."""
    root = Path(project_root).resolve()
    state = load_baseline(root)
    struct_errors, struct_warnings = validate_baseline_state(state)
    freshness = check_artifacts_freshness(root, state)
    forensics = inspect_references_and_forensics(root, state)
    sandbox_whitelist = state.get("meta", {}).get("sandbox_whitelist")
    delta = collect_change_delta(
        root,
        diff_scope=diff_scope,
        git_ref=git_ref,
        explicit_files=explicit_files,
        sandbox_whitelist=sandbox_whitelist if isinstance(sandbox_whitelist, list) else None,
    )
    pending_amendments = [p for p in state.get("pending_amendments", []) if p.get("status") == "pending"]
    anchor_reconcile = reconcile_physical_anchors(root, state)

    code_nodes = state.get("code_nodes", [])
    fn_nodes = state.get("function_nodes", [])
    prd_nodes = state.get("product_nodes", [])
    boundaries = state.get("boundaries", [])
    focus = state.get("current_focus", {})
    active_ids = set(focus.get("active_node_ids", []))
    allowed_edit_paths = focus.get("editing_scope_paths", [])

    # Per-session focus takes precedence over the global current_focus. In a workspace-wide audit,
    # files already attributed to a session with its own exclusive focus must never be treated as
    # out-of-focus just because a later session overwrote the global focus.
    session_id = str(session_id or "").strip()
    attributed_scopes: list[tuple[set[str], list[str]]] = []
    try:
        tracks_file = root / ANCHOR_DIR_NAME / "session_tracks.json"
        tracks_data = json.loads(tracks_file.read_text(encoding="utf-8")) if tracks_file.is_file() else {}
    except (OSError, json.JSONDecodeError):
        tracks_data = {}
    sessions_map = tracks_data.get("sessions") if isinstance(tracks_data.get("sessions"), dict) else {}
    if session_id:
        session = sessions_map.get(session_id) if isinstance(sessions_map.get(session_id), dict) else {}
        sf = session.get("focus") if isinstance(session.get("focus"), dict) else {}
        sf_ids = [str(x) for x in sf.get("active_node_ids") or []]
        if sf_ids:
            active_ids = set(sf_ids)
            allowed_edit_paths = [str(p) for p in sf.get("editing_scope_paths") or []]
    else:
        for session in sessions_map.values():
            if not isinstance(session, dict):
                continue
            sf = session.get("focus") if isinstance(session.get("focus"), dict) else {}
            sf_ids = [str(x) for x in sf.get("active_node_ids") or []]
            sf_scope = [str(p) for p in sf.get("editing_scope_paths") or []]
            if sf_ids and sf_scope:
                attributed_scopes.append((set(str(p) for p in (session.get("changed_files") or {})), sf_scope))

    # Map files -> CD-*
    impacted_cds: set[str] = set()
    orphan_files: list[str] = []
    out_of_focus_files: list[str] = []
    forbidden_coupling_hits: list[str] = []
    boundary_hits: list[str] = []
    surface_shift_hits: list[str] = []

    cd_by_id = {c["id"]: c for c in code_nodes if "id" in c}
    baseline_texts = _load_baseline_texts(root)
    file_summaries: list[dict[str, Any]] = []

    for fentry in delta["changed_files"]:
        rp = fentry["path"]
        owned_matched_cds: list[str] = []
        matched_cds: list[str] = []
        for cd in code_nodes:
            cid = cd["id"]
            in_owned = any(path_matches_pattern(rp, pat) for pat in cd.get("owned_paths", []))
            in_tests = any(path_matches_pattern(rp, pat) for pat in cd.get("test_paths", []))
            if in_owned:
                owned_matched_cds.append(cid)
            if in_owned or in_tests:
                matched_cds.append(cid)
                impacted_cds.add(cid)

        is_pure_test_file = bool(matched_cds) and not owned_matched_cds
        is_orphan = len(matched_cds) == 0
        if is_orphan:
            orphan_files.append(rp)

        in_focus_scope = True
        if active_ids and allowed_edit_paths:
            in_focus_scope = any(path_matches_pattern(rp, pat) for pat in allowed_edit_paths)
            if not in_focus_scope and not session_id:
                for attributed_paths, attributed_scope in attributed_scopes:
                    if rp in attributed_paths and any(path_matches_pattern(rp, pat) for pat in attributed_scope):
                        in_focus_scope = True
                        break
            if not in_focus_scope:
                out_of_focus_files.append(rp)

        # Check forbidden module dependencies strictly on production module owned_paths
        for cid in owned_matched_cds:
            forb_ids = set(cd_by_id[cid].get("forbidden_dependencies", []))
            if forb_ids:
                for imp in fentry.get("imports", []):
                    target_cds = _resolve_import_to_code_ids(imp, rp, code_nodes)
                    violated = sorted(target_cds & forb_ids)
                    for v_cid in violated:
                        forbidden_coupling_hits.append(f"{rp} ({cid}) 违规引入禁止依赖模块 {v_cid} (`import {imp}`)")

        # Check BND-* forbidden patterns against path (always) and production source content (non-pure-test files)
        src_txt = "" if is_pure_test_file else fentry.get("_new_source", "")
        for bnd in boundaries:
            for bpat in bnd.get("forbidden_patterns", []):
                if not bpat:
                    continue
                if path_matches_pattern(rp, bpat) or (bpat.startswith("re:") and re.search(bpat[3:], src_txt)):
                    boundary_hits.append(f"命中最高基线红线 {bnd['id']} ({bnd.get('title', '')}): `{rp}` 匹配 `{bpat}`")
                elif "/" not in bpat and "*" not in bpat and len(bpat) >= 4 and bpat in src_txt:
                    boundary_hits.append(f"命中最高基线红线 {bnd['id']} ({bnd.get('title', '')}): `{rp}` 出现禁用特征 `{bpat}`")

        for sc in fentry.get("surface_changes", []):
            surface_shift_hits.append(f"{rp}: {sc}")

        file_summaries.append(
            {
                "path": rp,
                "status": fentry["status"],
                "additions": fentry["additions"],
                "deletions": fentry["deletions"],
                "symbols": fentry["symbols"],
                "surface_changes": fentry["surface_changes"],
                "diff_hunk": build_file_diff_hunk(
                    root,
                    rp,
                    new_source=fentry.get("_new_source", ""),
                    baseline_texts=baseline_texts,
                ),
                "mapped_code_ids": matched_cds,
                "is_orphan": is_orphan,
                "in_focus_scope": in_focus_scope,
            }
        )

    # Propagate CD-* -> FN-* / WF-* / PRM-* -> PRD-*
    impacted_fns: set[str] = set()
    impacted_wfs: set[str] = set()
    impacted_prms: set[str] = set()
    impacted_prds: set[str] = set()

    for cid in impacted_cds:
        impacted_fns.update(cd_by_id[cid].get("function_ids", []))

    for fn in fn_nodes:
        fid = fn["id"]
        if fid in impacted_fns or (set(fn.get("code_ids", [])) & impacted_cds):
            impacted_fns.add(fid)
            impacted_prds.update(fn.get("product_ids", []))
            impacted_wfs.update(fn.get("workflow_ids", []))
            impacted_prms.update(fn.get("prompt_ids", []))

    # Also detect direct file edits to PRM-* or WF-* bound files
    changed_path_set = {f["path"] for f in file_summaries}
    prompt_workflow_drift: list[str] = []
    for pr in forensics["prompts"]:
        if pr["source_path"] and pr["source_path"] in changed_path_set:
            impacted_prms.add(pr["id"])
        if pr["live_status"] in DRIFT_STATUSES:
            prompt_workflow_drift.append(f"{pr['id']} ({pr['title']}): {pr['diagnosis']}")
            impacted_prms.add(pr["id"])
    for wr in forensics["workflows"]:
        anc_p = normalize_rel_path((wr.get("source_anchor") or {}).get("path", ""))
        if anc_p and anc_p in changed_path_set:
            impacted_wfs.add(wr["id"])
        if wr["live_status"] in DRIFT_STATUSES:
            prompt_workflow_drift.append(f"{wr['id']} ({wr['title']}): {wr['diagnosis']}")
            impacted_wfs.add(wr["id"])

    # Propagate drifted PRM/WF up to FN and PRD
    for fn in fn_nodes:
        if (set(fn.get("prompt_ids", [])) & impacted_prms) or (set(fn.get("workflow_ids", [])) & impacted_wfs):
            impacted_fns.add(fn["id"])
            impacted_prds.update(fn.get("product_ids", []))

    # Determine Product Usage Logic Verdict
    prd_by_id = {p["id"]: p for p in prd_nodes if "id" in p}
    locked_prd_touched = [pid for pid in sorted(impacted_prds) if prd_by_id.get(pid, {}).get("locked", False)]

    # Check if any public_entrypoints declared on locked PRD were removed/modified
    locked_entrypoint_breaks: list[str] = []
    for pid in locked_prd_touched:
        pnode = prd_by_id[pid]
        for ep in pnode.get("public_entrypoints", []):
            for sc in surface_shift_hits:
                if "移除/变更公共签名" in sc and ep in sc:
                    locked_entrypoint_breaks.append(f"锁定产品节点 {pid} 的公共入口 `{ep}` 被改动: {sc}")

    cur_bver = state["meta"].get("baseline_version", "v1.0")
    recent_amd_targets = {
        tid
        for amd in state.get("amendments", [])
        if amd.get("baseline_version_to") == cur_bver
        for tid in amd.get("target_ids", [])
    }

    usage_logic_details: list[str] = []
    if prompt_workflow_drift or boundary_hits or locked_entrypoint_breaks:
        unapproved = True
        # Check if all touched targets are covered by recent amendment
        if not prompt_workflow_drift and not boundary_hits and locked_entrypoint_breaks:
            if all(pid in recent_amd_targets for pid in locked_prd_touched):
                unapproved = False
        if unapproved:
            usage_verdict = "UNAPPROVED_USAGE_DRIFT"
            usage_logic_details.extend(prompt_workflow_drift)
            usage_logic_details.extend(boundary_hits)
            usage_logic_details.extend(locked_entrypoint_breaks)
        else:
            usage_verdict = "AMENDED_WITH_APPROVAL"
            usage_logic_details.append(f"受保护入口变更已关联当前版本修订单 ({cur_bver})")
    elif impacted_prds & recent_amd_targets:
        usage_verdict = "AMENDED_WITH_APPROVAL"
        usage_logic_details.append(f"本次改动对应已批准的基线修订目标: {sorted(impacted_prds & recent_amd_targets)}")
    elif any(prd_by_id.get(pid, {}).get("status") in ("planned", "active") for pid in impacted_prds):
        usage_verdict = "PLANNED_PROGRESSION"
        usage_logic_details.append(
            f"改动沿既定路线推进建设中产品节点 {sorted(impacted_prds)}，未破坏任何已锁定公共入口、工作流或提示词契约。"
        )
    else:
        usage_verdict = "PRESERVED"
        usage_logic_details.append(
            "内部代码/测试实现演进，所有已锁定产品使用逻辑入口、软件工作流与系统提示词哈希均保持不变。"
        )

    # ---------------- 8-Gate Work Path Compliance Evaluation ----------------
    is_locked = bool(state["meta"].get("baseline_lock", {}).get("locked", False))
    gates: list[dict[str, Any]] = []

    # PATH-01: Baseline Lock & Structural Integrity + physical anchor reconciliation
    anchor_critical: list[str] = []
    anchor_drafts: list[str] = []
    for drift in anchor_reconcile.get("drifted_anchors", []) or []:
        status = str(drift.get("status", "") or "")
        locked = bool(drift.get("locked", False))
        label = f"{drift.get('id', '')}: {drift.get('anchor_status', '')} — {drift.get('hint', '')}"
        if status == "SYNTAX_ERROR" or (locked and status in ("SOURCE_MISSING", "SYMBOL_MISSING")):
            anchor_critical.append(label)
        else:
            anchor_drafts.append(label)
    p1_status = "FAIL" if struct_errors else ("FAIL" if anchor_critical else ("PASS" if is_locked else "WARN"))
    if anchor_drafts and p1_status == "PASS":
        p1_status = "WARN"
    if struct_errors:
        p1_detail = "；".join(struct_errors)
    elif anchor_critical:
        p1_detail = "物理源码锚点失步（阻断）：" + "；".join(anchor_critical[:5])
    elif anchor_drafts:
        p1_detail = "存在未定锁草稿节点物理锚点失步（待同步）：" + "；".join(anchor_drafts[:5])
    else:
        p1_detail = (
            f"基线已定锁 ({cur_bver})，宪章指纹校验通过"
            if is_locked
            else "基线结构合法，但尚未执行 lock 定锁（开发前建议先锁定最高基线）"
        )
    gates.append(
        {
            "id": "PATH-01",
            "name": "最高基线结构与定锁门禁",
            "status": p1_status,
            "detail": p1_detail,
        }
    )

    # PATH-02: Diagram, Mermaid & Companion Docs Freshness
    freshness_items = {**freshness["diagrams"], **freshness["docs"]}
    stale_items = [k for k, v in freshness_items.items() if v != "fresh"]
    gates.append(
        {
            "id": "PATH-02",
            "name": "架构图与解释文档同源新鲜度",
            "status": "PASS" if freshness["all_fresh"] else ("FAIL" if "edited" in freshness_items.values() else "WARN"),
            "detail": (
                "全部架构图 (SVG / Mermaid .mmd) 与双向索引解释文档均与 baseline.json 哈希一致 (fresh)"
                if freshness["all_fresh"]
                else f"需重跑 render 同步视图（非 fresh 项: {', '.join(stale_items[:6])}；索引一致={freshness['index_consistent']}）"
            ),
        }
    )

    # PATH-03: Active Focus Claimed & Scope Convergence
    if not file_summaries:
        p3_status = "PASS" if active_ids else "WARN"
        p3_detail = f"当前认领焦点: {', '.join(sorted(active_ids))}" if active_ids else "工作区无代码改动；建议开工前通过 focus 认领节点"
    elif not active_ids:
        p3_status = "FAIL"
        p3_detail = f"未通过 focus 声明当前推进节点即修改了 {len(file_summaries)} 个文件（违反先认领后改动纪律）"
    elif orphan_files or out_of_focus_files:
        if orphan_files:
            p3_status = "FAIL"
        else:
            p3_status = "FAIL" if strict_focus else "WARN"
        parts = []
        if orphan_files:
            parts.append(f"未映射进 CD-* 的孤儿文件: {', '.join(orphan_files[:5])}")
        if out_of_focus_files:
            parts.append(f"超出当前认领节点范围的文件: {', '.join(out_of_focus_files[:5])}")
        p3_detail = "；".join(parts)
    else:
        p3_status = "PASS"
        p3_detail = f"全部 {len(file_summaries)} 个改动文件均收敛在当前认领节点 ({', '.join(sorted(active_ids))}) 归属范围内"
    gates.append({"id": "PATH-03", "name": "焦点认领与代码改动收敛", "status": p3_status, "detail": p3_detail})

    # PATH-04: Non-Goals & Module Decoupling Redlines
    p4_issues = boundary_hits + forbidden_coupling_hits
    gates.append(
        {
            "id": "PATH-04",
            "name": "非目标红线与模块解耦边界",
            "status": "FAIL" if p4_issues else "PASS",
            "detail": "；".join(p4_issues) if p4_issues else "零 BND-* 禁区触碰，零跨模块禁止依赖 (forbidden_dependencies) 违规",
        }
    )

    # PATH-05: Product Usage Logic Anti-Drift Guard
    p5_status = "FAIL" if usage_verdict == "UNAPPROVED_USAGE_DRIFT" else ("WARN" if pending_amendments else "PASS")
    p5_detail = f"{USAGE_LOGIC_VERDICTS[usage_verdict]} — {'；'.join(usage_logic_details)}"
    if pending_amendments:
        p5_detail += f"；存在 {len(pending_amendments)} 条待用户拍板的 PAMD-* 变更单"
    gates.append(
        {
            "id": "PATH-05",
            "name": "产品使用逻辑防漂移门禁",
            "status": p5_status,
            "detail": p5_detail,
        }
    )

    # PATH-06: Software Workflow & System Prompt Integrity
    gates.append(
        {
            "id": "PATH-06",
            "name": "软件工作流与系统提示词参照一致性",
            "status": "FAIL" if prompt_workflow_drift else "PASS",
            "detail": (
                "；".join(prompt_workflow_drift)
                if prompt_workflow_drift
                else f"已核验 {len(forensics['workflows'])} 条工作流与 {len(forensics['prompts'])} 条系统提示词，全部与基线一致"
            ),
        }
    )

    # PATH-07: Tri-Track Verification Evidence Gate (honest freshness included)
    freshness_eval = evaluate_evidence_freshness(root, state)
    stale_verified_nodes = freshness_eval["stale_verified_nodes"]
    unverified_warnings = [w for w in struct_warnings if "缺少 passed 的" in w]
    if unverified_warnings:
        p7_status = "FAIL"
        p7_detail = "；".join(unverified_warnings)
    elif stale_verified_nodes:
        p7_status = "WARN"
        stale_bits = []
        for item in stale_verified_nodes[:6]:
            anchors = " ".join(str(x) for x in item.get("test_anchors") or [])
            hint = f"pytest {anchors}" if anchors else "重新记录 EVD-* 证据"
            stale_bits.append(f"{item['id']} (EVD {item['evd_id']} 待重验；{hint})")
        p7_detail = "已验真节点归属源码已变更，待重验: " + "；".join(stale_bits)
    else:
        p7_status = "PASS"
        p7_detail = f"所有标为 verified 的节点均具备对应轨道实测证据（累计 {len(state.get('evidence', []))} 条 EVD-*）"
    gates.append(
        {
            "id": "PATH-07",
            "name": "代码·功能·产品三线验真证据门",
            "status": p7_status,
            "detail": p7_detail,
        }
    )

    # PATH-08: Next-Step Continuity
    imm_next = focus.get("next_direction", {}).get("immediate_next", [])
    gates.append(
        {
            "id": "PATH-08",
            "name": "下一步航向与交接连续性",
            "status": "PASS" if imm_next else "WARN",
            "detail": f"已明确 {len(imm_next)} 项下一步推进指令" if imm_next else "尚未登记下一步推进方向 (next_direction.immediate_next)",
        }
    )

    fail_count = sum(1 for g in gates if g["status"] == "FAIL")
    warn_count = sum(1 for g in gates if g["status"] == "WARN")
    if fail_count > 0:
        path_verdict = "NON_COMPLIANT_DRIFT_BLOCKED"
    elif warn_count > 0:
        path_verdict = "WARN_NEEDS_SYNC"
    else:
        path_verdict = "COMPLIANT"

    audit_record = {
        "id": next_id(state, "change_audits"),
        "created_at": utc_now_iso(),
        "diff_scope": delta["diff_scope"],
        "git_ref": delta["git_ref"],
        "summary": summary_note or f"审计 {len(file_summaries)} 个变更文件（{delta['diff_scope']}）",
        "changed_files": file_summaries,
        "anchor_files_touched": delta["anchor_files_touched"],
        "impacted_nodes": {
            "code_ids": sorted(impacted_cds),
            "function_ids": sorted(impacted_fns),
            "workflow_ids": sorted(impacted_wfs),
            "prompt_ids": sorted(impacted_prms),
            "product_ids": sorted(impacted_prds),
        },
        "usage_logic_verdict": usage_verdict,
        "usage_logic_verdict_label": USAGE_LOGIC_VERDICTS[usage_verdict],
        "usage_logic_details": usage_logic_details,
        "path_compliance_verdict": path_verdict,
        "path_compliance_verdict_label": PATH_COMPLIANCE_VERDICTS[path_verdict],
        "gate_counts": {
            "pass": sum(1 for g in gates if g["status"] == "PASS"),
            "warn": warn_count,
            "fail": fail_count,
            "total": len(gates),
        },
        "gate_results": gates,
        "prompt_workflow_drift": prompt_workflow_drift,
        "orphan_files": orphan_files,
        "out_of_focus_files": out_of_focus_files,
        "forbidden_coupling_hits": forbidden_coupling_hits,
        "boundary_hits": boundary_hits,
        "sandbox_files": delta.get("sandbox_files", []),
        "pending_amendments": pending_amendments,
        "anchor_reconcile": anchor_reconcile,
        "stale_verified_nodes": stale_verified_nodes,
        "honest_verified_pct": freshness_eval["honest_verified_pct"],
    }

    if record_to_ledger:
        state.setdefault("change_audits", []).append(audit_record)
        # Keep bounded latest 25 change audits in active baseline
        if len(state["change_audits"]) > 25:
            state["change_audits"] = state["change_audits"][-25:]
        save_baseline(root, state)

    return audit_record
