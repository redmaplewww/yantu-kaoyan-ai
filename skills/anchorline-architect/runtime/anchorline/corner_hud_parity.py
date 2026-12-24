"""Per-session parity helpers shared by the HUD gates (BND scans and forbidden dependencies)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .schema import normalize_rel_path, path_matches_pattern

_MAX_READ_BYTES = 512 * 1024


def _read_text(root: Path, rel_path: str) -> str:
    try:
        path = root / rel_path
        if not path.is_file() or path.stat().st_size > _MAX_READ_BYTES:
            return ""
        raw = path.read_bytes()
        if b"\x00" in raw[:4096]:
            return ""
        return raw.decode("utf-8", errors="replace")
    except OSError:
        return ""


def _pure_test_paths(paths: list[str] | set[str], state: dict[str, Any]) -> set[str]:
    """Files matched only by CD.test_paths are exempt from source-body BND regex scans."""
    pure: set[str] = set()
    for path in {normalize_rel_path(p) for p in paths if normalize_rel_path(p)}:
        owned = False
        tested = False
        for cd in state.get("code_nodes") or []:
            if not isinstance(cd, dict):
                continue
            if any(path_matches_pattern(path, str(pat)) for pat in cd.get("owned_paths") or []):
                owned = True
                break
            if any(path_matches_pattern(path, str(pat)) for pat in cd.get("test_paths") or []):
                tested = True
        if tested and not owned:
            pure.add(path)
    return pure


def boundary_hits(root: Path, paths: list[str] | set[str], state: dict[str, Any]) -> list[str]:
    """Evaluate BND-* redlines against only the files touched by one session."""
    hits: list[str] = []
    seen: set[str] = set()
    cache: dict[str, str] = {}
    pure_tests = _pure_test_paths(paths, state)
    for bnd in state.get("boundaries") or []:
        if not isinstance(bnd, dict):
            continue
        for raw_pat in bnd.get("forbidden_patterns") or []:
            pat = str(raw_pat or "")
            if not pat:
                continue
            for rel_path in sorted({normalize_rel_path(p) for p in paths if normalize_rel_path(p)}):
                matched = path_matches_pattern(rel_path, pat)
                if not matched and rel_path not in pure_tests:
                    if pat.startswith("re:"):
                        text = cache.setdefault(rel_path, _read_text(root, rel_path))
                        matched = bool(text and re.search(pat[3:], text))
                    elif "/" not in pat and "*" not in pat and len(pat) >= 4:
                        text = cache.setdefault(rel_path, _read_text(root, rel_path))
                        matched = bool(text and pat in text)
                if matched:
                    message = f"命中最高基线红线 {bnd.get('id', 'BND-*')} ({bnd.get('title', '')}): `{rel_path}` 匹配 `{pat}`"
                    if message not in seen:
                        seen.add(message)
                        hits.append(message)
    return hits


def forbidden_dependency_hits(
    root: Path | None,
    paths: list[str] | set[str],
    state: dict[str, Any] | None,
) -> list[str]:
    """Per-session PATH-04 parity: CD.forbidden_dependencies on real production files only."""
    if root is None or not isinstance(state, dict):
        return []
    from .audit import _extract_python_ast_info, _resolve_import_to_code_ids

    code_nodes = [cd for cd in state.get("code_nodes") or [] if isinstance(cd, dict) and cd.get("id")]
    issues: list[str] = []
    for rel_path in sorted({normalize_rel_path(p) for p in paths if normalize_rel_path(p)}):
        if not rel_path.endswith(".py"):
            continue
        owned = [
            cd for cd in code_nodes
            if any(path_matches_pattern(rel_path, str(pat)) for pat in cd.get("owned_paths") or [])
        ]
        if not owned:
            continue
        try:
            source = (root / rel_path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        imports = _extract_python_ast_info(source).get("imports", [])
        for cd in owned:
            forbidden = set(str(x) for x in cd.get("forbidden_dependencies") or [])
            for imp in imports:
                for target in sorted(_resolve_import_to_code_ids(str(imp), rel_path, code_nodes) & forbidden):
                    issues.append(f"{rel_path} ({cd.get('id')}) 违规引入禁止依赖模块 {target} (`import {imp}`)")
    return issues
