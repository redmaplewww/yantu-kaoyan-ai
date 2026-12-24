"""Self-contained data bundle builder and lossless payload slimmer for AnchorLine Workbench."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

from .audit import audit_project_changes, inspect_references_and_forensics
from .diagrams import (
    build_interactive_graph_data,
    render_flowchart_mermaid,
    render_mindmap_mermaid,
)
from .diagrams_v11 import render_rich_flowchart_svg, render_rich_mindmap_svg
from .docs_gen import check_artifacts_freshness
from .schema import (
    PATH_COMPLIANCE_VERDICTS,
    STATUS_LABELS_ZH,
    USAGE_LOGIC_VERDICTS,
    compute_progress_and_direction,
    utc_now_iso,
)
from .session_trace import build_session_history_ledger, enrich_state_plain_metadata
from .store import (
    baseline_exists,
    baseline_source_sha256,
    load_baseline,
    reconcile_physical_anchors,
)


def _slim_forensics_for_workbench(raw_forensics: dict[str, Any]) -> dict[str, Any]:
    """Strip redundant matched full-file diffs while keeping 100% of drift diagnostics & search anchors.

    ``anti_regression_cases`` is always preserved verbatim (the JS side normalises both the
    ``{case_id, added_in_version}`` and ``{id, expected_guard}`` shapes). ``history`` stays in
    ``BUNDLE.state.workflows`` / ``BUNDLE.state.prompts`` so the Tab 5 history selector can fall back
    to the authoritative baseline copy instead of duplicating it here.
    """
    slim_wfs: list[dict[str, Any]] = []
    for wf in raw_forensics.get("workflows", []):
        w_copy = {k: copy.deepcopy(v) for k, v in wf.items() if k != "history"}
        # ``canonical_source_excerpt`` is duplicated in BUNDLE.state.workflows[*].
        w_copy.pop("canonical_source_excerpt", None)
        excerpt_empty = not str(wf.get("canonical_source_excerpt", "") or "").strip()
        if w_copy.get("live_status") == "MATCHED_BASELINE":
            w_copy.pop("side_by_side_diff", None)
            if excerpt_empty and str(wf.get("extracted_text", "") or "").strip():
                w_copy["extracted_text"] = "\n".join(
                    str(wf.get("extracted_text", "")).splitlines()[:160]
                )
            else:
                w_copy.pop("extracted_text", None)
        slim_wfs.append(w_copy)

    slim_prms: list[dict[str, Any]] = []
    for prm in raw_forensics.get("prompts", []):
        p_copy = {k: copy.deepcopy(v) for k, v in prm.items() if k != "history"}
        # canonical_text is already stored once in BUNDLE.state.prompts[*].canonical_text
        p_copy.pop("canonical_text", None)
        if p_copy.get("live_status") == "MATCHED_BASELINE":
            p_copy.pop("side_by_side_diff", None)
            p_copy.pop("extracted_text", None)
        slim_prms.append(p_copy)

    return {
        "drift_count": raw_forensics.get("drift_count", 0),
        "workflows": slim_wfs,
        "prompts": slim_prms,
    }


def _slim_state_for_workbench(enriched_state: dict[str, Any]) -> dict[str, Any]:
    """Drop only the largest historical blob while keeping pending amendments and version history.

    ``change_audits`` is the only heavy duplicate (``sessions`` already carries the timeline), while
    ``pending_amendments`` feeds the Tab 6 approval desk and ``workflows[*].history`` /
    ``prompts[*].history`` feed the Tab 5 history selector.
    """
    st = copy.deepcopy(enriched_state)
    st.pop("change_audits", None)
    return st


def _empty_live_sessions() -> dict[str, Any]:
    """Neutral payload so CD-005 never imports the CD-009 session ledger (PATH-04)."""
    return {"active_session_id": "", "followed_session_id": "", "sessions": []}


def build_workbench_bundle(
    project_root: str | Path | None,
    *,
    live_audit: dict[str, Any] | None = None,
    live_sessions: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Assemble complete self-contained JSON payload for the Workbench UI.

    ``live_sessions`` is supplied by the CD-010 Web hub (which owns the direct call to
    ``build_web_live_sessions_payload``); CD-005 keeps only a neutral empty structure by default.
    """
    if not project_root or not baseline_exists(project_root):
        return {
            "initialized": False,
            "project_root": str(Path(project_root).resolve()) if project_root else "",
            "generated_at": utc_now_iso(),
        }

    root = Path(project_root).resolve()
    raw_state = load_baseline(root)
    enriched_state = enrich_state_plain_metadata(raw_state)
    metrics = compute_progress_and_direction(enriched_state)
    audit_res = live_audit if live_audit is not None else audit_project_changes(root, diff_scope="working", record_to_ledger=False)
    # Independent shallow copy: callers' live_audit dict is NEVER mutated. ``changed_files`` and
    # ``anchor_reconcile`` are intentionally retained for Tab 4 and physical anchor badges.
    slim_audit = dict(audit_res)
    anchor_reconcile = slim_audit.get("anchor_reconcile") or reconcile_physical_anchors(root, raw_state)

    raw_forensics = inspect_references_and_forensics(root, raw_state)
    slim_forensics = _slim_forensics_for_workbench(raw_forensics)
    slim_state = _slim_state_for_workbench(enriched_state)
    sessions = build_session_history_ledger(root, enriched_state, metrics)

    flowchart_svg = render_rich_flowchart_svg(
        enriched_state, slug="wb-flowchart", anchor_reconcile=anchor_reconcile
    )
    mindmap_svg = render_rich_mindmap_svg(
        enriched_state, slug="wb-mindmap", anchor_reconcile=anchor_reconcile
    )
    delta_svg = render_rich_flowchart_svg(
        enriched_state,
        delta_audit=audit_res,
        slug="wb-delta",
        anchor_reconcile=anchor_reconcile,
    )
    freshness = check_artifacts_freshness(root, raw_state)

    companion_docs: dict[str, str] = {}
    ddir = root / ".anchorline" / "docs"
    if ddir.is_dir():
        for md_file in sorted(ddir.glob("*.md")):
            try:
                companion_docs[md_file.name] = md_file.read_text(encoding="utf-8", errors="replace")
            except OSError:
                pass

    return {
        "initialized": True,
        "project_root": str(root).replace("\\", "/"),
        "source_sha256": baseline_source_sha256(raw_state),
        "generated_at": utc_now_iso(),
        "state": slim_state,
        "metrics": metrics,
        "live_audit": slim_audit,
        "anchor_reconcile": anchor_reconcile,
        "interactive_graph": build_interactive_graph_data(
            enriched_state,
            delta_audit=audit_res,
            anchor_reconcile=anchor_reconcile,
        ),
        "forensics": slim_forensics,
        "freshness": freshness,
        "sessions": sessions,
        "live_sessions": live_sessions if isinstance(live_sessions, dict) else _empty_live_sessions(),
        "companion_docs": companion_docs,
        "labels": {
            "status": STATUS_LABELS_ZH,
            "usage_verdicts": USAGE_LOGIC_VERDICTS,
            "path_verdicts": PATH_COMPLIANCE_VERDICTS,
        },
        "mermaids": {
            "flowchart": render_flowchart_mermaid(enriched_state, delta_audit=audit_res),
            "mindmap": render_mindmap_mermaid(enriched_state),
        },
        "svgs": {
            "flowchart": flowchart_svg,
            "mindmap": mindmap_svg,
            "delta": delta_svg,
        },
    }
