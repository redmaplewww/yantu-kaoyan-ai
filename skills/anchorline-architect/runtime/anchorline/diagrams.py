"""Deterministic SVG Architecture Flowchart, 3D Mindmap, Change Delta Diagram, and Geometry Validator."""

from __future__ import annotations

import hashlib
import math
import re
import xml.etree.ElementTree as ET
from html import escape as xml_esc
from pathlib import Path
from typing import Any

from .schema import STATUS_LABELS_ZH, compute_progress_and_direction, utc_now_iso
from .store import baseline_source_sha256, diagrams_dir
from .diagrams_v11 import render_rich_flowchart_svg, render_rich_mindmap_svg

FLOWCHART_FILE = "project-flowchart.svg"
MINDMAP_FILE = "master-mindmap.svg"
DELTA_FILE = "change-delta.svg"
FLOWCHART_MMD_FILE = "project-flowchart.mmd"
MINDMAP_MMD_FILE = "master-mindmap.mmd"

PALETTE = {
    "paper": "#FAFAFA",
    "surface": "#FFFFFF",
    "lane_prd": "#F0FDFA",
    "lane_prd_stroke": "#99F6E4",
    "lane_fn": "#EEF2FF",
    "lane_fn_stroke": "#C7D2FE",
    "lane_cd": "#F8FAFC",
    "lane_cd_stroke": "#CBD5E1",
    "ink": "#18181B",
    "muted": "#52525B",
    "faint": "#71717A",
    "rule": "#D4D4D8",
    "accent": "#0F766E",       # Primary brand accent (deep teal, 5.4:1 on white)
    "accent_tint": "#CCFBF1",
    "indigo": "#4338CA",
    "indigo_tint": "#E0E7FF",
    "verified": "#15803D",
    "verified_tint": "#DCFCE7",
    "active": "#B45309",
    "active_tint": "#FEF3C7",
    "drift": "#B91C1C",
    "drift_tint": "#FEE2E2",
    "planned": "#52525B",
    "planned_tint": "#F4F4F5",
    "polish": "#7C3AED",
    "polish_tint": "#EDE9FE",
}


def _status_colors(status: str) -> tuple[str, str]:
    if status == "verified":
        return PALETTE["verified"], PALETTE["verified_tint"]
    if status == "polish":
        return PALETTE["polish"], PALETTE["polish_tint"]
    if status in ("active", "implemented"):
        return PALETTE["active"], PALETTE["active_tint"]
    if status in ("drifted", "blocked"):
        return PALETTE["drift"], PALETTE["drift_tint"]
    return PALETTE["planned"], PALETTE["planned_tint"]


def _effective_node_status(item: dict[str, Any], kind: str = "") -> str:
    """Derive WF-*/PRM-* status from the lock when a legacy node has no explicit legal status."""
    status = str(item.get("status") or "")
    allowed = ("planned", "active", "implemented", "verified", "blocked", "drifted", "polish")
    if kind in ("workflow", "prompt") and status not in allowed:
        return "verified" if item.get("locked") else "implemented"
    return status or "planned"


def _trunc(text: str, max_units: int = 22) -> str:
    """Truncate counting CJK chars as 2 units and ASCII as 1 unit so text never overflows SVG boxes."""
    text = (text or "").strip()
    units = 0
    out: list[str] = []
    for ch in text:
        w = 2 if ord(ch) > 127 else 1
        if units + w > max_units:
            return "".join(out).rstrip() + "…"
        out.append(ch)
        units += w
    return "".join(out)


def _ortho_elbow_path(x1: float, y1: float, x2: float, y2: float, mid_y: float, r: float = 8.0) -> str:
    """Generate a clean rounded orthogonal vertical-horizontal-vertical path."""
    if abs(x1 - x2) < 1.5:
        return f"M {x1:.1f} {y1:.1f} L {x2:.1f} {y2:.1f}"
    dy1 = mid_y - y1
    dy2 = y2 - mid_y
    dx = x2 - x1
    rr = min(r, abs(dy1) / 2.0, abs(dy2) / 2.0, abs(dx) / 2.0)
    if rr < 2.0:
        return f"M {x1:.1f} {y1:.1f} L {x1:.1f} {mid_y:.1f} L {x2:.1f} {mid_y:.1f} L {x2:.1f} {y2:.1f}"
    sy1 = 1.0 if dy1 >= 0 else -1.0
    sx = 1.0 if dx >= 0 else -1.0
    sy2 = 1.0 if dy2 >= 0 else -1.0
    return (
        f"M {x1:.1f} {y1:.1f} "
        f"L {x1:.1f} {mid_y - sy1 * rr:.1f} "
        f"Q {x1:.1f} {mid_y:.1f} {x1 + sx * rr:.1f} {mid_y:.1f} "
        f"L {x2 - sx * rr:.1f} {mid_y:.1f} "
        f"Q {x2:.1f} {mid_y:.1f} {x2:.1f} {mid_y + sy2 * rr:.1f} "
        f"L {x2:.1f} {y2:.1f}"
    )


def _svg_body_hash(svg_text: str) -> str:
    stripped = re.sub(r'data-svg-sha256="[0-9a-f_A-Z]*"', 'data-svg-sha256=""', svg_text)
    return hashlib.sha256(stripped.encode("utf-8")).hexdigest()


def render_flowchart_svg(
    state: dict[str, Any],
    *,
    delta_audit: dict[str, Any] | None = None,
    slug: str = "flowchart",
) -> str:
    """Render 3-layer (Product -> Function/Workflow/Prompt -> Code) orthogonal architecture flowchart SVG."""
    metrics = compute_progress_and_direction(state)
    src_sha = baseline_source_sha256(state)
    now = utc_now_iso()

    prds = state.get("product_nodes", [])
    fns = state.get("function_nodes", [])
    cds = state.get("code_nodes", [])
    bnds = state.get("boundaries", [])
    active_focus = set(state.get("current_focus", {}).get("active_node_ids", []))

    delta_cds = set((delta_audit or {}).get("impacted_nodes", {}).get("code_ids", []))
    delta_fns = set((delta_audit or {}).get("impacted_nodes", {}).get("function_ids", []))
    delta_prds = set((delta_audit or {}).get("impacted_nodes", {}).get("product_ids", []))
    is_drift = (delta_audit or {}).get("usage_logic_verdict") == "UNAPPROVED_USAGE_DRIFT"

    max_cols = max(len(prds), len(fns), len(cds), 1)
    card_w = 224
    card_h = 92
    col_gap = 36
    margin_x = 48
    inner_w = max(980, max_cols * card_w + max(0, max_cols - 1) * col_gap + 80)
    vb_w = inner_w + margin_x * 2

    header_h = 92
    lane_h = 156
    corridor_h = 68
    lane1_y = header_h + 16
    lane2_y = lane1_y + lane_h + corridor_h
    lane3_y = lane2_y + lane_h + corridor_h
    bnd_y = lane3_y + lane_h + 24
    bnd_h = 68 if bnds else 0
    legend_y = bnd_y + (bnd_h + 16 if bnds else 0)
    vb_h = legend_y + 56

    all_scores = {
        **metrics["dimensions"]["product"]["node_scores"],
        **metrics["dimensions"]["function"]["node_scores"],
        **metrics["dimensions"]["code"]["node_scores"],
    }

    def place_row(items: list[dict[str, Any]], lane_top: float) -> dict[str, dict[str, float]]:
        boxes: dict[str, dict[str, float]] = {}
        n = len(items)
        if n == 0:
            return boxes
        row_w = n * card_w + (n - 1) * col_gap
        start_x = margin_x + (inner_w - row_w) / 2.0
        cy = lane_top + 44
        for idx, it in enumerate(items):
            x = round((start_x + idx * (card_w + col_gap)) / 4.0) * 4.0
            y = round(cy / 4.0) * 4.0
            boxes[it["id"]] = {"x": x, "y": y, "w": card_w, "h": card_h}
        return boxes

    prd_boxes = place_row(prds, lane1_y)
    fn_boxes = place_row(fns, lane2_y)
    cd_boxes = place_row(cds, lane3_y)

    title_str = (
        f"{state['meta']['project_name']} · 改动冲击与合规差异图"
        if delta_audit
        else f"{state['meta']['project_name']} · 三维耦合架构流程图"
    )
    desc_str = "从产品使用逻辑(PRD)、功能契约与工作流提示词(FN/WF/PRM)到代码模块边界(CD)的全链路受控架构图。"

    lines: list[str] = []
    lines.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {vb_w} {vb_h}" '
        f'width="{vb_w}" height="{vb_h}" role="img" aria-labelledby="{slug}-title {slug}-desc" '
        f'data-source-sha256="{src_sha}" data-svg-sha256="__SVG_HASH__" data-generated-at="{now}">'
    )
    lines.append(f'  <title id="{slug}-title">{xml_esc(title_str[:60])}</title>')
    lines.append(f'  <desc id="{slug}-desc">{xml_esc(desc_str)}</desc>')
    lines.append("  <defs>")
    lines.append(
        "    <style>"
        "text { font-family: 'Segoe UI', 'PingFang SC', 'Microsoft YaHei', system-ui, sans-serif; } "
        ".mono { font-family: 'Cascadia Mono', Consolas, 'SFMono-Regular', monospace; }"
        "</style>"
    )
    for m_id, m_col in (
        ("arrow-muted", PALETTE["muted"]),
        ("arrow-accent", PALETTE["accent"]),
        ("arrow-indigo", PALETTE["indigo"]),
        ("arrow-drift", PALETTE["drift"]),
        ("arrow-active", PALETTE["active"]),
    ):
        lines.append(
            f'    <marker id="{m_id}" viewBox="0 0 10 8" refX="9" refY="4" '
            f'markerWidth="8" markerHeight="6" orient="auto-start-reverse">'
            f'<path d="M 0 1 L 9 4 L 0 7 z" fill="{m_col}"/></marker>'
        )
    lines.append("  </defs>")

    # 1. Canvas background
    lines.append(f'  <rect x="0" y="0" width="{vb_w}" height="{vb_h}" fill="{PALETTE["paper"]}"/>')

    # Header bar
    lock_info = state["meta"].get("baseline_lock", {})
    lock_txt = f"LOCKED {state['meta'].get('baseline_version', 'v1.0')}" if lock_info.get("locked") else "UNLOCKED DRAFT"
    lock_bg = PALETTE["accent_tint"] if lock_info.get("locked") else PALETTE["active_tint"]
    lock_fg = PALETTE["accent"] if lock_info.get("locked") else PALETTE["active"]

    lines.append(
        f'  <rect x="{margin_x}" y="16" width="{inner_w}" height="68" rx="6" '
        f'fill="{PALETTE["surface"]}" stroke="{PALETTE["rule"]}" stroke-width="1"/>'
    )
    lines.append(
        f'  <text x="{margin_x + 20}" y="44" font-size="18" font-weight="700" fill="{PALETTE["ink"]}">'
        f'{xml_esc(title_str)}</text>'
    )
    sub_hdr = (
        f"总进度 {metrics['overall_pct']}%（已验真 {metrics['overall_verified_pct']}%） · "
        f"产品 {metrics['dimensions']['product']['score_pct']}% · "
        f"功能 {metrics['dimensions']['function']['score_pct']}% · "
        f"代码 {metrics['dimensions']['code']['score_pct']}%"
    )
    lines.append(
        f'  <text x="{margin_x + 20}" y="68" font-size="12" fill="{PALETTE["muted"]}">{xml_esc(sub_hdr)}</text>'
    )
    badge_x = margin_x + inner_w - 196
    lines.append(
        f'  <rect x="{badge_x}" y="30" width="176" height="32" rx="4" fill="{lock_bg}" stroke="{lock_fg}" stroke-width="1"/>'
    )
    lines.append(
        f'  <text x="{badge_x + 88}" y="50" text-anchor="middle" class="mono" font-size="12" font-weight="700" fill="{lock_fg}">'
        f'{xml_esc(lock_txt)}</text>'
    )

    # 2. Swimlane containers
    lanes = [
        (lane1_y, "L1 产品维度 (Product Usage Logic · PRD-*)", PALETTE["lane_prd"], PALETTE["lane_prd_stroke"]),
        (lane2_y, "L2 功能契约 · 工作流 · 系统提示词层 (FN-* / WF-* / PRM-*)", PALETTE["lane_fn"], PALETTE["lane_fn_stroke"]),
        (lane3_y, "L3 代码模块边界与测试层 (Code Architecture · CD-*)", PALETTE["lane_cd"], PALETTE["lane_cd_stroke"]),
    ]
    for ly, ltitle, lfill, lstroke in lanes:
        lines.append(
            f'  <rect x="{margin_x}" y="{ly}" width="{inner_w}" height="{lane_h}" rx="6" '
            f'fill="{lfill}" stroke="{lstroke}" stroke-width="1" stroke-dasharray="6,4"/>'
        )
        lines.append(
            f'  <text x="{margin_x + 16}" y="{ly + 24}" font-size="12" font-weight="700" fill="{PALETTE["muted"]}">'
            f'{xml_esc(ltitle)}</text>'
        )

    # 3. Orthogonal connectors BEFORE node boxes (painter's model)
    # Corridor 1: PRD -> FN
    c1_edges: list[tuple[str, str]] = []
    for fn in fns:
        fid = fn["id"]
        for pid in fn.get("product_ids", []):
            if pid in prd_boxes and fid in fn_boxes:
                c1_edges.append((pid, fid))

    out_deg_prd: dict[str, list[str]] = {}
    in_deg_fn: dict[str, list[str]] = {}
    for pid, fid in c1_edges:
        out_deg_prd.setdefault(pid, []).append(fid)
        in_deg_fn.setdefault(fid, []).append(pid)

    c1_top = lane1_y + lane_h
    for idx_e, (pid, fid) in enumerate(c1_edges):
        pb = prd_boxes[pid]
        fb = fn_boxes[fid]
        outs = out_deg_prd[pid]
        ins = in_deg_fn[fid]
        k_out = outs.index(fid) + 1
        k_in = ins.index(pid) + 1
        x1 = pb["x"] + pb["w"] * k_out / (len(outs) + 1)
        y1 = pb["y"] + pb["h"]
        x2 = fb["x"] + fb["w"] * k_in / (len(ins) + 1)
        y2 = fb["y"]
        mid_y = c1_top + 14 + (idx_e % 4) * 11

        edge_impacted = pid in delta_prds and fid in delta_fns
        if edge_impacted and is_drift:
            col, marker, sw, dash = PALETTE["drift"], "arrow-drift", "2.2", ""
        elif edge_impacted or (pid in active_focus or fid in active_focus):
            col, marker, sw, dash = PALETTE["accent"], "arrow-accent", "2.0", ""
        else:
            col, marker, sw, dash = PALETTE["muted"], "arrow-muted", "1.4", ""
        dash_attr = f' stroke-dasharray="{dash}"' if dash else ""
        d = _ortho_elbow_path(x1, y1, x2, y2, mid_y)
        lines.append(
            f'  <path d="{d}" fill="none" stroke="{col}" stroke-width="{sw}"{dash_attr} marker-end="url(#{marker})"/>'
        )

    # Corridor 2: FN -> CD
    c2_edges: list[tuple[str, str]] = []
    seen_c2: set[tuple[str, str]] = set()
    for fn in fns:
        fid = fn["id"]
        for cid in fn.get("code_ids", []):
            if fid in fn_boxes and cid in cd_boxes and (fid, cid) not in seen_c2:
                c2_edges.append((fid, cid))
                seen_c2.add((fid, cid))
    for cd in cds:
        cid = cd["id"]
        for fid in cd.get("function_ids", []):
            if fid in fn_boxes and cid in cd_boxes and (fid, cid) not in seen_c2:
                c2_edges.append((fid, cid))
                seen_c2.add((fid, cid))

    out_deg_fn: dict[str, list[str]] = {}
    in_deg_cd: dict[str, list[str]] = {}
    for fid, cid in c2_edges:
        out_deg_fn.setdefault(fid, []).append(cid)
        in_deg_cd.setdefault(cid, []).append(fid)

    c2_top = lane2_y + lane_h
    for idx_e, (fid, cid) in enumerate(c2_edges):
        fb = fn_boxes[fid]
        cb = cd_boxes[cid]
        outs = out_deg_fn[fid]
        ins = in_deg_cd[cid]
        k_out = outs.index(cid) + 1
        k_in = ins.index(fid) + 1
        x1 = fb["x"] + fb["w"] * k_out / (len(outs) + 1)
        y1 = fb["y"] + fb["h"]
        x2 = cb["x"] + cb["w"] * k_in / (len(ins) + 1)
        y2 = cb["y"]
        mid_y = c2_top + 14 + (idx_e % 4) * 11

        edge_impacted = fid in delta_fns and cid in delta_cds
        if edge_impacted and is_drift:
            col, marker, sw = PALETTE["drift"], "arrow-drift", "2.2"
        elif edge_impacted:
            col, marker, sw = PALETTE["active"], "arrow-active", "2.2"
        elif fid in active_focus or cid in active_focus:
            col, marker, sw = PALETTE["indigo"], "arrow-indigo", "1.9"
        else:
            col, marker, sw = PALETTE["muted"], "arrow-muted", "1.4"
        d = _ortho_elbow_path(x1, y1, x2, y2, mid_y)
        lines.append(
            f'  <path d="{d}" fill="none" stroke="{col}" stroke-width="{sw}" marker-end="url(#{marker})"/>'
        )

    # 4. Node Cards
    def draw_card(
        item: dict[str, Any],
        box: dict[str, float],
        subtitle: str,
        meta_tag: str,
        is_delta_hit: bool,
    ) -> None:
        nid = item["id"]
        st = item.get("status", "planned")
        st_fg, st_bg = _status_colors(st)
        pct = all_scores.get(nid, 0.0)
        is_focus = nid in active_focus
        x, y, w, h = box["x"], box["y"], box["w"], box["h"]

        stroke_col = PALETTE["rule"]
        stroke_w = "1.2"
        if is_delta_hit:
            stroke_col = PALETTE["drift"] if is_drift else PALETTE["active"]
            stroke_w = "2.4"
        elif is_focus:
            stroke_col = PALETTE["accent"]
            stroke_w = "2.2"

        # Opaque paper backing + main card
        lines.append(
            f'  <rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" '
            f'fill="{PALETTE["surface"]}" stroke="{stroke_col}" stroke-width="{stroke_w}"/>'
        )
        # Top status accent bar
        lines.append(f'  <rect x="{x}" y="{y}" width="{w}" height="4" rx="2" fill="{st_fg}"/>')

        # ID chip + Status label
        lock_mark = " [LOCK]" if item.get("locked") else ""
        lines.append(
            f'  <text x="{x + 10}" y="{y + 21}" class="mono" font-size="11" font-weight="700" fill="{PALETTE["ink"]}">'
            f'{xml_esc(nid + lock_mark)}</text>'
        )
        st_text = STATUS_LABELS_ZH.get(st, st)
        lines.append(
            f'  <rect x="{x + w - 78}" y="{y + 9}" width="68" height="16" rx="3" fill="{st_bg}"/>'
        )
        lines.append(
            f'  <text x="{x + w - 44}" y="{y + 20}" text-anchor="middle" font-size="10" font-weight="600" fill="{st_fg}">'
            f'{xml_esc(_trunc(st_text, 10))}</text>'
        )

        # Title
        lines.append(
            f'  <text x="{x + 10}" y="{y + 42}" font-size="13" font-weight="700" fill="{PALETTE["ink"]}">'
            f'{xml_esc(_trunc(item.get("title", nid), 24))}</text>'
        )
        # Subtitle
        lines.append(
            f'  <text x="{x + 10}" y="{y + 60}" font-size="11" fill="{PALETTE["muted"]}">'
            f'{xml_esc(_trunc(subtitle, 28))}</text>'
        )

        # Progress micro-bar + meta_tag
        bar_x = x + 10
        bar_y = y + 74
        bar_w = 104
        fill_w = max(0.0, min(bar_w, bar_w * (pct / 100.0)))
        lines.append(f'  <rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="6" rx="3" fill="{PALETTE["planned_tint"]}"/>')
        if fill_w > 0:
            lines.append(f'  <rect x="{bar_x}" y="{bar_y}" width="{fill_w:.1f}" height="6" rx="3" fill="{st_fg}"/>')
        lines.append(
            f'  <text x="{bar_x + bar_w + 6}" y="{bar_y + 6}" class="mono" font-size="10" fill="{PALETTE["muted"]}">'
            f'{int(pct)}%</text>'
        )
        if meta_tag:
            lines.append(
                f'  <text x="{x + w - 10}" y="{bar_y + 6}" text-anchor="end" class="mono" font-size="10" fill="{PALETTE["indigo"]}">'
                f'{xml_esc(_trunc(meta_tag, 12))}</text>'
            )

    for p in prds:
        steps_n = len(p.get("usage_logic", []))
        draw_card(
            p,
            prd_boxes[p["id"]],
            subtitle=f"动线 {steps_n} 步 · {p.get('entry_surface', '主界面')}",
            meta_tag="FOCUS" if p["id"] in active_focus else f"v{p.get('version', 1)}",
            is_delta_hit=p["id"] in delta_prds,
        )

    for f in fns:
        wf_c = len(f.get("workflow_ids", []))
        prm_c = len(f.get("prompt_ids", []))
        tag_parts = []
        if wf_c:
            tag_parts.append(f"WF×{wf_c}")
        if prm_c:
            tag_parts.append(f"PRM×{prm_c}")
        draw_card(
            f,
            fn_boxes[f["id"]],
            subtitle=f.get("summary", ""),
            meta_tag="/".join(tag_parts) if tag_parts else ("FOCUS" if f["id"] in active_focus else ""),
            is_delta_hit=f["id"] in delta_fns,
        )

    for c in cds:
        paths = c.get("owned_paths", [])
        p_str = paths[0] if paths else c.get("layer", "module")
        draw_card(
            c,
            cd_boxes[c["id"]],
            subtitle=p_str,
            meta_tag=c.get("layer", "code"),
            is_delta_hit=c["id"] in delta_cds,
        )

    if not prds and not fns and not cds:
        lines.append(
            f'  <text x="{vb_w / 2}" y="{lane2_y + 80}" text-anchor="middle" font-size="14" fill="{PALETTE["muted"]}">'
            "尚未录入三维节点 — 请通过 anchorline upsert 或 architect 技能建立基线</text>"
        )

    # 5. Boundary Non-Goal Strip
    if bnds:
        lines.append(
            f'  <rect x="{margin_x}" y="{bnd_y}" width="{inner_w}" height="{bnd_h}" rx="6" '
            f'fill="{PALETTE["drift_tint"]}" stroke="{PALETTE["drift"]}" stroke-width="1"/>'
        )
        lines.append(
            f'  <text x="{margin_x + 16}" y="{bnd_y + 24}" font-size="12" font-weight="700" fill="{PALETTE["drift"]}">'
            "最高基线禁区与非目标边界 (Non-Goals &amp; Redlines · 越界即阻断)</text>"
        )
        bnd_summary = "  |  ".join(f"{b['id']}: {_trunc(b.get('title') or b.get('rule', ''), 28)}" for b in bnds[:4])
        lines.append(
            f'  <text x="{margin_x + 16}" y="{bnd_y + 48}" font-size="12" fill="{PALETTE["ink"]}">'
            f'{xml_esc(bnd_summary)}</text>'
        )

    # 6. Bottom Legend Strip
    lines.append(
        f'  <rect x="{margin_x}" y="{legend_y}" width="{inner_w}" height="40" rx="4" '
        f'fill="{PALETTE["surface"]}" stroke="{PALETTE["rule"]}" stroke-width="1"/>'
    )
    legend_items = [
        (PALETTE["verified"], "已验真 (100%)"),
        (PALETTE["active"], "进行中 / 本次改动触及"),
        (PALETTE["polish"], "已完成待优化 (Polish)"),
        (PALETTE["accent"], "当前认领焦点 (Focus)"),
        (PALETTE["drift"], "基线漂移 / 禁区红线"),
        (PALETTE["planned"], "待开发规划"),
    ]
    lx = margin_x + 20
    for lcol, ltxt in legend_items:
        lines.append(f'  <rect x="{lx}" y="{legend_y + 14}" width="12" height="12" rx="2" fill="{lcol}"/>')
        lines.append(f'  <text x="{lx + 18}" y="{legend_y + 24}" font-size="11" fill="{PALETTE["muted"]}">{xml_esc(ltxt)}</text>')
        lx += 188

    lines.append("</svg>")
    raw_svg = "\n".join(lines)
    svg_hash = _svg_body_hash(raw_svg)
    return raw_svg.replace("__SVG_HASH__", svg_hash)


def render_mindmap_svg(state: dict[str, Any], *, slug: str = "mindmap") -> str:
    """Render balanced two-wing 4-branch Master Mindmap SVG (Product / Function+WF+PRM / Code / Boundaries+Milestones)."""
    metrics = compute_progress_and_direction(state)
    src_sha = baseline_source_sha256(state)
    now = utc_now_iso()

    left_top = [
        (p["id"], p.get("title", ""), p.get("status", "planned"), f"动线 {len(p.get('usage_logic', []))} 步")
        for p in state.get("product_nodes", [])
    ]
    left_bot = [
        (f["id"], f.get("title", ""), f.get("status", "planned"), "功能契约")
        for f in state.get("function_nodes", [])
    ] + [
        (w["id"], w.get("title", ""), _effective_node_status(w, "workflow"), "软件工作流")
        for w in state.get("workflows", [])
    ] + [
        (prm["id"], prm.get("title", ""), _effective_node_status(prm, "prompt"), "系统提示词")
        for prm in state.get("prompts", [])
    ]

    right_top = [
        (c["id"], c.get("title", ""), c.get("status", "planned"), (c.get("owned_paths") or ["module"])[0])
        for c in state.get("code_nodes", [])
    ]
    right_bot = [
        (b["id"], b.get("title") or b.get("rule", ""), "drifted", "禁区红线")
        for b in state.get("boundaries", [])
    ] + [
        (m["id"], m.get("title", ""), "verified" if m.get("status") == "completed" else "active", f"里程碑 {m.get('target_date', '')}")
        for m in state.get("milestones", [])
    ]

    leaf_h = 40
    leaf_gap = 12
    wing_gap = 44

    def branch_height(items: list[Any]) -> int:
        cnt = max(len(items), 1)
        return cnt * leaf_h + (cnt - 1) * leaf_gap

    lt_h = branch_height(left_top)
    lb_h = branch_height(left_bot)
    rt_h = branch_height(right_top)
    rb_h = branch_height(right_bot)

    content_h = max(lt_h + wing_gap + lb_h, rt_h + wing_gap + rb_h, 360)
    vb_w = 1280
    top_pad = 88
    vb_h = top_pad + content_h + 76

    cx = vb_w / 2.0
    cy = top_pad + content_h / 2.0
    core_w, core_h = 236, 96

    title_str = f"{state['meta']['project_name']} · 最高基线全景思维导图"
    desc_str = "涵盖产品使用逻辑、功能与工作流提示词、代码模块边界及反漂移禁区的四象限基线导图。"

    lines: list[str] = []
    lines.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {vb_w} {vb_h}" '
        f'width="{vb_w}" height="{vb_h}" role="img" aria-labelledby="{slug}-title {slug}-desc" '
        f'data-source-sha256="{src_sha}" data-svg-sha256="__SVG_HASH__" data-generated-at="{now}">'
    )
    lines.append(f'  <title id="{slug}-title">{xml_esc(title_str[:60])}</title>')
    lines.append(f'  <desc id="{slug}-desc">{xml_esc(desc_str)}</desc>')
    lines.append(
        "  <defs><style>"
        "text { font-family: 'Segoe UI', 'PingFang SC', 'Microsoft YaHei', system-ui, sans-serif; } "
        ".mono { font-family: 'Cascadia Mono', Consolas, monospace; }"
        "</style></defs>"
    )
    lines.append(f'  <rect x="0" y="0" width="{vb_w}" height="{vb_h}" fill="{PALETTE["paper"]}"/>')
    lines.append(
        f'  <text x="48" y="44" font-size="18" font-weight="700" fill="{PALETTE["ink"]}">{xml_esc(title_str)}</text>'
    )
    lines.append(
        f'  <text x="48" y="66" font-size="12" fill="{PALETTE["muted"]}">'
        f'主线版本 {xml_esc(state["meta"].get("baseline_version", "v1.0"))} · '
        f'综合进度 {metrics["overall_pct"]}% · 焦点 {", ".join(state.get("current_focus", {}).get("active_node_ids", [])) or "未指定"}</text>'
    )

    curve_paths: list[str] = []
    node_elems: list[str] = []

    def render_quadrant(
        label: str,
        accent_col: str,
        items: list[tuple[str, str, str, str]],
        side: str,
        y_start: float,
        block_h: float,
    ) -> None:
        hub_w, hub_h = 148, 36
        hub_y = y_start + block_h / 2.0 - hub_h / 2.0
        if side == "left":
            hub_x = cx - core_w / 2.0 - 52 - hub_w
            p_x1 = cx - core_w / 2.0
            p_x2 = hub_x + hub_w
        else:
            hub_x = cx + core_w / 2.0 + 52
            p_x1 = cx + core_w / 2.0
            p_x2 = hub_x

        p_y1 = cy
        p_y2 = hub_y + hub_h / 2.0
        ctrl_dx = (p_x2 - p_x1) * 0.55
        curve_paths.append(
            f'  <path d="M {p_x1:.1f} {p_y1:.1f} C {p_x1 + ctrl_dx:.1f} {p_y1:.1f}, '
            f'{p_x2 - ctrl_dx:.1f} {p_y2:.1f}, {p_x2:.1f} {p_y2:.1f}" '
            f'fill="none" stroke="{accent_col}" stroke-width="2.2"/>'
        )
        node_elems.append(
            f'  <rect x="{hub_x:.1f}" y="{hub_y:.1f}" width="{hub_w}" height="{hub_h}" rx="6" '
            f'fill="{PALETTE["surface"]}" stroke="{accent_col}" stroke-width="1.8"/>'
        )
        node_elems.append(
            f'  <text x="{hub_x + hub_w / 2.0:.1f}" y="{hub_y + 22:.1f}" text-anchor="middle" '
            f'font-size="12" font-weight="700" fill="{accent_col}">{xml_esc(label)}</text>'
        )

        leaf_w = 276
        rows = items or [("EMPTY", "待补充节点", "planned", "")]
        for i, (lid, ltitle, lst, lsub) in enumerate(rows):
            ly = y_start + i * (leaf_h + leaf_gap)
            if side == "left":
                lx = hub_x - 44 - leaf_w
                lx1 = hub_x
                lx2 = lx + leaf_w
            else:
                lx = hub_x + hub_w + 44
                lx1 = hub_x + hub_w
                lx2 = lx

            ly1 = hub_y + hub_h / 2.0
            ly2 = ly + leaf_h / 2.0
            ldx = (lx2 - lx1) * 0.5
            st_fg, _ = _status_colors(lst)
            curve_paths.append(
                f'  <path d="M {lx1:.1f} {ly1:.1f} C {lx1 + ldx:.1f} {ly1:.1f}, '
                f'{lx2 - ldx:.1f} {ly2:.1f}, {lx2:.1f} {ly2:.1f}" '
                f'fill="none" stroke="{PALETTE["rule"]}" stroke-width="1.5"/>'
            )
            node_elems.append(
                f'  <rect x="{lx:.1f}" y="{ly:.1f}" width="{leaf_w}" height="{leaf_h}" rx="5" '
                f'fill="{PALETTE["surface"]}" stroke="{PALETTE["rule"]}" stroke-width="1"/>'
            )
            node_elems.append(f'  <rect x="{lx:.1f}" y="{ly:.1f}" width="5" height="{leaf_h}" rx="2" fill="{st_fg}"/>')
            node_elems.append(
                f'  <text x="{lx + 12:.1f}" y="{ly + 17:.1f}" class="mono" font-size="10" font-weight="700" fill="{st_fg}">'
                f'{xml_esc(lid)} · {xml_esc(_trunc(lsub, 14))}</text>'
            )
            node_elems.append(
                f'  <text x="{lx + 12:.1f}" y="{ly + 32:.1f}" font-size="12" font-weight="600" fill="{PALETTE["ink"]}">'
                f'{xml_esc(_trunc(ltitle, 28))}</text>'
            )

    left_total = lt_h + wing_gap + lb_h
    left_y0 = cy - left_total / 2.0
    render_quadrant("产品与动线 (PRD)", PALETTE["accent"], left_top, "left", left_y0, lt_h)
    render_quadrant("功能·工作流·提示词", PALETTE["indigo"], left_bot, "left", left_y0 + lt_h + wing_gap, lb_h)

    right_total = rt_h + wing_gap + rb_h
    right_y0 = cy - right_total / 2.0
    render_quadrant("代码架构边界 (CD)", "#0369A1", right_top, "right", right_y0, rt_h)
    render_quadrant("红线边界与里程碑", PALETTE["drift"], right_bot, "right", right_y0 + rt_h + wing_gap, rb_h)

    lines.extend(curve_paths)

    # Central Core Node
    core_x = cx - core_w / 2.0
    core_y = cy - core_h / 2.0
    lines.append(
        f'  <rect x="{core_x:.1f}" y="{core_y:.1f}" width="{core_w}" height="{core_h}" rx="8" '
        f'fill="{PALETTE["surface"]}" stroke="{PALETTE["accent"]}" stroke-width="2.6"/>'
    )
    lines.append(
        f'  <rect x="{core_x:.1f}" y="{core_y:.1f}" width="{core_w}" height="6" rx="3" fill="{PALETTE["accent"]}"/>'
    )
    lines.append(
        f'  <text x="{cx:.1f}" y="{core_y + 34:.1f}" text-anchor="middle" font-size="15" font-weight="700" fill="{PALETTE["ink"]}">'
        f'{xml_esc(_trunc(state["meta"]["project_name"], 20))}</text>'
    )
    lines.append(
        f'  <text x="{cx:.1f}" y="{core_y + 56:.1f}" text-anchor="middle" class="mono" font-size="11" fill="{PALETTE["accent"]}">'
        f'基线 {xml_esc(state["meta"].get("baseline_version", "v1.0"))} · 进度 {metrics["overall_pct"]}%</text>'
    )
    lines.append(
        f'  <text x="{cx:.1f}" y="{core_y + 76:.1f}" text-anchor="middle" font-size="11" fill="{PALETTE["muted"]}">'
        f'PRD {len(state.get("product_nodes", []))} · FN {len(state.get("function_nodes", []))} · CD {len(state.get("code_nodes", []))}</text>'
    )

    lines.extend(node_elems)

    # Bottom Legend
    leg_y = vb_h - 48
    lines.append(
        f'  <rect x="48" y="{leg_y}" width="{vb_w - 96}" height="32" rx="4" '
        f'fill="{PALETTE["surface"]}" stroke="{PALETTE["rule"]}" stroke-width="1"/>'
    )
    lines.append(
        f'  <text x="64" y="{leg_y + 20}" font-size="11" fill="{PALETTE["muted"]}">'
        "图例：绿条=已验真 · 琥珀条=进行中/已实现待验 · 红条=最高基线禁区/漂移 · 灰条=待开发规划（同源由 baseline.json 自动渲染，禁止手改 SVG）</text>"
    )
    lines.append("</svg>")

    raw_svg = "\n".join(lines)
    svg_hash = _svg_body_hash(raw_svg)
    return raw_svg.replace("__SVG_HASH__", svg_hash)


def _mmd_body_hash(mmd_text: str) -> str:
    stripped = re.sub(r"^%% anchorline-mmd-sha256:.*$", "%% anchorline-mmd-sha256:", mmd_text, flags=re.MULTILINE)
    return hashlib.sha256(stripped.encode("utf-8")).hexdigest()


def _mmd_id(node_id: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_]", "_", str(node_id or "NODE"))
    if not cleaned or cleaned[0].isdigit():
        cleaned = f"N_{cleaned}"
    return cleaned


def _mmd_label(text: str, max_len: int = 60) -> str:
    """Sanitise a Mermaid quoted label: no HTML tags, no double quotes, single line."""
    value = str(text or "").replace("\r", " ").replace("\n", " ").replace('"', "'")
    value = value.replace("<", "《").replace(">", "》").replace("&", "＆")
    value = value.strip()
    return value[:max_len] if len(value) > max_len else value


def _mmd_header(src_sha: str) -> list[str]:
    return [f"%% anchorline-source-sha256: {src_sha}", "%% anchorline-mmd-sha256: __MMD_HASH__"]


def render_flowchart_mermaid(state: dict[str, Any], *, delta_audit: dict[str, Any] | None = None) -> str:
    """Render a syntax-legal Mermaid flowchart TB mirroring the SVG 3-layer + redline architecture."""
    src_sha = baseline_source_sha256(state)
    prds = state.get("product_nodes", [])
    fns = state.get("function_nodes", [])
    cds = state.get("code_nodes", [])
    wfs = state.get("workflows", [])
    prms = state.get("prompts", [])
    bnds = state.get("boundaries", [])

    delta_cds = set((delta_audit or {}).get("impacted_nodes", {}).get("code_ids", []))
    delta_fns = set((delta_audit or {}).get("impacted_nodes", {}).get("function_ids", []))
    delta_prds = set((delta_audit or {}).get("impacted_nodes", {}).get("product_ids", []))
    delta_prms = set((delta_audit or {}).get("impacted_nodes", {}).get("prompt_ids", []))
    delta_wfs = set((delta_audit or {}).get("impacted_nodes", {}).get("workflow_ids", []))
    is_drift = (delta_audit or {}).get("usage_logic_verdict") == "UNAPPROVED_USAGE_DRIFT"

    lines = _mmd_header(src_sha)
    lines.append("flowchart TB")

    def node_line(item: dict[str, Any], extra: str = "") -> str:
        nid = _mmd_id(item.get("id", "NODE"))
        label = _mmd_label(f"{item.get('id', '')} · {item.get('title', '')}")
        return f'    {nid}["{label}"]{extra}'

    # L1 Product
    lines.append('  subgraph L1_PRD["L1 产品使用逻辑 · PRD-*"]')
    if prds:
        for item in prds:
            lines.append(node_line(item))
    else:
        lines.append('    L1_EMPTY["（暂无产品节点）"]')
    lines.append("  end")

    # L2 Function / Workflow / Prompt
    lines.append('  subgraph L2_FN["L2 功能契约 · 工作流 · 系统提示词 · FN-* / WF-* / PRM-*"]')
    if fns or wfs or prms:
        for item in fns:
            lines.append(node_line(item))
        for item in wfs:
            lines.append(node_line(item))
        for item in prms:
            lines.append(node_line(item))
    else:
        lines.append('    L2_EMPTY["（暂无功能/工作流/提示词节点）"]')
    lines.append("  end")

    # L3 Code
    lines.append('  subgraph L3_CD["L3 代码模块边界 · CD-*"]')
    if cds:
        for item in cds:
            lines.append(node_line(item))
    else:
        lines.append('    L3_EMPTY["（暂无代码模块）"]')
    lines.append("  end")

    # Boundaries
    if bnds:
        lines.append('  subgraph BND["禁区红线与非目标边界 · BND-*"]')
        for item in bnds:
            nid = _mmd_id(item.get("id", "BND"))
            label = _mmd_label(f"{item.get('id', '')} · {item.get('title') or item.get('rule', '')}")
            lines.append(f'    {nid}["{label}"]')
        lines.append("  end")

    # Coupling edges
    prd_ids = {_mmd_id(x.get("id", "")) for x in prds}
    fn_ids = {_mmd_id(x.get("id", "")) for x in fns}
    cd_ids = {_mmd_id(x.get("id", "")) for x in cds}
    wf_ids = {_mmd_id(x.get("id", "")) for x in wfs}
    prm_ids = {_mmd_id(x.get("id", "")) for x in prms}
    seen_edges: set[tuple[str, str, str]] = set()

    def add_edge(src: str, dst: str, kind: str) -> None:
        if not src or not dst or (src, dst, kind) in seen_edges:
            return
        seen_edges.add((src, dst, kind))
        arrow = "-.->" if kind in ("workflow", "prompt") else "-->"
        lines.append(f"  {src} {arrow} {dst}")

    for fn in fns:
        fid = _mmd_id(fn.get("id", ""))
        if fid not in fn_ids:
            continue
        for pid in fn.get("product_ids", []):
            src = _mmd_id(pid)
            if src in prd_ids:
                add_edge(src, fid, "coupling")
        for wid in fn.get("workflow_ids", []):
            src = _mmd_id(wid)
            if src in wf_ids:
                add_edge(fid, src, "workflow")
        for pid in fn.get("prompt_ids", []):
            src = _mmd_id(pid)
            if src in prm_ids:
                add_edge(fid, src, "prompt")
        for cid in fn.get("code_ids", []):
            dst = _mmd_id(cid)
            if dst in cd_ids:
                add_edge(fid, dst, "coupling")
    for cd in cds:
        cid = _mmd_id(cd.get("id", ""))
        for fid in cd.get("function_ids", []):
            src = _mmd_id(fid)
            if src in fn_ids and cid in cd_ids:
                add_edge(src, cid, "coupling")

    # classDefs + class assignments (status colouring + delta impact override)
    lines.extend(
        [
            "  classDef st_verified fill:#DCFCE7,stroke:#15803D,color:#18181B",
            "  classDef st_active fill:#FEF3C7,stroke:#B45309,color:#18181B",
            "  classDef st_drift fill:#FEE2E2,stroke:#B91C1C,color:#18181B",
            "  classDef st_planned fill:#F4F4F5,stroke:#52525B,color:#18181B",
            "  classDef st_delta fill:#FFEDD5,stroke:#C2410C,color:#18181B,stroke-width:2px",
        ]
    )

    def status_class(status: str) -> str:
        if status == "verified":
            return "st_verified"
        if status in ("active", "implemented"):
            return "st_active"
        if status in ("drifted", "blocked"):
            return "st_drift"
        return "st_planned"

    status_groups: dict[str, list[str]] = {}
    delta_nodes: list[str] = []
    for item in [*prds, *fns, *cds, *wfs, *prms, *bnds]:
        nid = _mmd_id(item.get("id", ""))
        status_groups.setdefault(status_class(item.get("status", "planned")), []).append(nid)
    for item in prds:
        if item.get("id") in delta_prds:
            delta_nodes.append(_mmd_id(item.get("id", "")))
    for item in fns:
        if item.get("id") in delta_fns:
            delta_nodes.append(_mmd_id(item.get("id", "")))
    for item in cds:
        if item.get("id") in delta_cds:
            delta_nodes.append(_mmd_id(item.get("id", "")))
    for item in wfs:
        if item.get("id") in delta_wfs:
            delta_nodes.append(_mmd_id(item.get("id", "")))
    for item in prms:
        if item.get("id") in delta_prms:
            delta_nodes.append(_mmd_id(item.get("id", "")))

    for cls_name, ids in status_groups.items():
        if ids:
            lines.append(f"  class {','.join(sorted(set(ids)))} {cls_name}")
    if delta_nodes:
        lines.append(f"  class {','.join(sorted(set(delta_nodes)))} st_delta")
    if is_drift and delta_nodes:
        lines.append(f"  class {','.join(sorted(set(delta_nodes)))} st_drift")

    raw = "\n".join(lines) + "\n"
    return raw.replace("__MMD_HASH__", _mmd_body_hash(raw))


def render_mindmap_mermaid(state: dict[str, Any]) -> str:
    """Render a syntax-legal Mermaid mindmap with the four baseline wings."""
    src_sha = baseline_source_sha256(state)
    meta = state.get("meta", {})
    lines = _mmd_header(src_sha)
    lines.append("mindmap")
    lines.append(f'  root(("{_mmd_label(meta.get("project_name", "AnchorLine"), 40)}"))')

    def sanitize_branch(text: str) -> str:
        return _mmd_label(text, 40).replace("(", "").replace(")", "").replace("[", "").replace("]", "")

    def sanitize_leaf(text: str) -> str:
        cleaned = _mmd_label(text, 54)
        cleaned = cleaned.replace("(", "").replace(")", "").replace("[", "").replace("]", "")
        cleaned = cleaned.replace("（", "").replace("）", "").replace("【", "").replace("】", "")
        return re.sub(r"\s{2,}", " ", cleaned).strip()

    def add_leaf(node_id: str, title: str) -> None:
        lines.append(f'      {_mmd_id(node_id)}["{sanitize_leaf(f"{node_id} · {title}")}"]')

    lines.append(f"    {sanitize_branch('产品与动线 (PRD)')}")
    for p in state.get("product_nodes", []):
        add_leaf(p.get("id", ""), p.get("title", ""))
    if not state.get("product_nodes"):
        lines.append("      EMPTY_PRD[（暂无产品节点）]")

    lines.append(f"    {sanitize_branch('功能 · 工作流 · 提示词 (FN/WF/PRM)')}")
    for fn in state.get("function_nodes", []):
        add_leaf(fn.get("id", ""), fn.get("title", ""))
    for wf in state.get("workflows", []):
        add_leaf(wf.get("id", ""), wf.get("title", ""))
    for prm in state.get("prompts", []):
        add_leaf(prm.get("id", ""), prm.get("title", ""))
    if not (state.get("function_nodes") or state.get("workflows") or state.get("prompts")):
        lines.append("      EMPTY_L2[（暂无功能/工作流/提示词）]")

    lines.append(f"    {sanitize_branch('代码架构边界 (CD)')}")
    for cd in state.get("code_nodes", []):
        add_leaf(cd.get("id", ""), cd.get("title", ""))
    if not state.get("code_nodes"):
        lines.append("      EMPTY_CD[（暂无代码模块）]")

    lines.append(f"    {sanitize_branch('红线边界与里程碑 (BND/MS)')}")
    for bnd in state.get("boundaries", []):
        add_leaf(bnd.get("id", ""), bnd.get("title") or bnd.get("rule", ""))
    for ms in state.get("milestones", []):
        add_leaf(ms.get("id", ""), ms.get("title", ""))
    if not (state.get("boundaries") or state.get("milestones")):
        lines.append("      EMPTY_BND[（暂无红线/里程碑）]")

    raw = "\n".join(lines) + "\n"
    return raw.replace("__MMD_HASH__", _mmd_body_hash(raw))


def check_mmd_freshness(mmd_path: Path, expected_source_sha: str) -> str:
    """Return 'fresh' | 'stale' | 'edited' | 'missing' | 'untracked' for a generated .mmd file."""
    path = Path(mmd_path)
    if not path.is_file():
        return "missing"
    try:
        txt = path.read_text(encoding="utf-8")
    except OSError:
        return "missing"
    m_src = re.search(r"^%% anchorline-source-sha256: ([0-9a-f]+)$", txt, flags=re.MULTILINE)
    m_mmd = re.search(r"^%% anchorline-mmd-sha256: ([0-9a-f]+)$", txt, flags=re.MULTILINE)
    if not m_src or not m_mmd:
        return "untracked"
    if _mmd_body_hash(txt) != m_mmd.group(1):
        return "edited"
    if m_src.group(1) != expected_source_sha:
        return "stale"
    return "fresh"


def build_interactive_graph_data(
    state: dict[str, Any],
    *,
    delta_audit: dict[str, Any] | None = None,
    anchor_reconcile: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Structured node coordinates / collapsible mindmap tree / orthogonal edges for the Web canvas."""
    metrics = compute_progress_and_direction(state)
    prds = state.get("product_nodes", [])
    fns = state.get("function_nodes", [])
    wfs = state.get("workflows", [])
    prms = state.get("prompts", [])
    cds = state.get("code_nodes", [])
    bnds = state.get("boundaries", [])
    mss = state.get("milestones", [])

    active_annotations = [a for a in state.get("annotations", []) if a.get("active", True)]
    ann_counts: dict[str, int] = {}
    for ann in active_annotations:
        tid = str(ann.get("target_id", ""))
        ann_counts[tid] = ann_counts.get(tid, 0) + 1

    anchor_by_id = (anchor_reconcile or {}).get("by_id", {}) if isinstance(anchor_reconcile, dict) else {}
    delta_impacted = set((delta_audit or {}).get("impacted_nodes", {}).get("code_ids", []))
    delta_impacted |= set((delta_audit or {}).get("impacted_nodes", {}).get("function_ids", []))
    delta_impacted |= set((delta_audit or {}).get("impacted_nodes", {}).get("product_ids", []))
    delta_impacted |= set((delta_audit or {}).get("impacted_nodes", {}).get("workflow_ids", []))
    delta_impacted |= set((delta_audit or {}).get("impacted_nodes", {}).get("prompt_ids", []))

    all_scores = {
        **metrics["dimensions"]["product"]["node_scores"],
        **metrics["dimensions"]["function"]["node_scores"],
        **metrics["dimensions"]["code"]["node_scores"],
    }

    card_w = 224
    card_h = 92
    col_gap = 36
    margin_x = 48
    lane_h = 156
    corridor_h = 68
    header_h = 92
    l2_items = [*fns, *wfs, *prms]
    max_cols = max(len(prds), len(l2_items), len(cds), 1)
    inner_w = max(980, max_cols * card_w + max(0, max_cols - 1) * col_gap + 80)
    canvas_w = inner_w + margin_x * 2

    lane1_y = header_h + 16
    lane2_y = lane1_y + lane_h + corridor_h
    lane3_y = lane2_y + lane_h + corridor_h
    bnd_y = lane3_y + lane_h + 24
    bnd_h = 68 if bnds else 0
    canvas_h = bnd_y + (bnd_h + 24 if bnds else 24)

    def place(items: list[dict[str, Any]], lane_top: float) -> dict[str, dict[str, float]]:
        boxes: dict[str, dict[str, float]] = {}
        if not items:
            return boxes
        row_w = len(items) * card_w + (len(items) - 1) * col_gap
        start_x = margin_x + (inner_w - row_w) / 2.0
        for idx, item in enumerate(items):
            boxes[str(item.get("id", ""))] = {
                "x": round((start_x + idx * (card_w + col_gap)) / 4.0) * 4.0,
                "y": round((lane_top + 44) / 4.0) * 4.0,
                "w": card_w,
                "h": card_h,
            }
        return boxes

    prd_boxes = place(prds, lane1_y)
    l2_boxes = place(l2_items, lane2_y)
    cd_boxes = place(cds, lane3_y)

    nodes: list[dict[str, Any]] = []

    def register_node(item: dict[str, Any], kind: str, layer: str, box: dict[str, float]) -> None:
        nid = str(item.get("id", ""))
        nodes.append(
            {
                "id": nid,
                "title": item.get("title", ""),
                "kind": kind,
                "layer": layer,
                "status": _effective_node_status(item, kind.rstrip("-")),
                "locked": bool(item.get("locked", False)),
                "version": int(item.get("version", 1) or 1),
                "x": box.get("x", 0.0),
                "y": box.get("y", 0.0),
                "w": box.get("w", card_w),
                "h": box.get("h", card_h),
                "progress_pct": all_scores.get(nid, 0.0),
                "annotations_count": ann_counts.get(nid, 0),
                "anchor_status": "OK",
                "delta_impacted": nid in delta_impacted,
            }
        )

    for item in prds:
        register_node(item, "product", "L1_PRD", prd_boxes.get(str(item.get("id", "")), {}))
    for item in fns:
        register_node(item, "function", "L2_FN", l2_boxes.get(str(item.get("id", "")), {}))
    for item in wfs:
        register_node(item, "workflow", "L2_FN", l2_boxes.get(str(item.get("id", "")), {}))
    for item in prms:
        register_node(item, "prompt", "L2_FN", l2_boxes.get(str(item.get("id", "")), {}))
    for item in cds:
        register_node(item, "code", "L3_CD", cd_boxes.get(str(item.get("id", "")), {}))
    for item in bnds:
        nid = str(item.get("id", ""))
        nodes.append(
            {
                "id": nid,
                "title": item.get("title") or item.get("rule", ""),
                "kind": "boundary",
                "layer": "BND",
                "status": "drifted" if item.get("locked", True) else "planned",
                "locked": bool(item.get("locked", True)),
                "version": 1,
                "x": margin_x,
                "y": bnd_y,
                "w": inner_w,
                "h": bnd_h,
                "progress_pct": 0.0,
                "annotations_count": ann_counts.get(nid, 0),
                "anchor_status": "OK",
                "delta_impacted": False,
            }
        )

    for node in nodes:
        drift = anchor_by_id.get(node["id"])
        if isinstance(drift, dict):
            node["anchor_status"] = str(drift.get("anchor_status", "OK"))
            node["anchor_hint"] = str(drift.get("hint", ""))

    # Orthogonal edges
    edges: list[dict[str, Any]] = []
    seen_edges: set[tuple[str, str]] = set()
    node_by_id = {n["id"]: n for n in nodes}

    def add_edge(src: str, dst: str, kind: str) -> None:
        if src not in node_by_id or dst not in node_by_id or (src, dst) in seen_edges:
            return
        seen_edges.add((src, dst))
        s = node_by_id[src]
        t = node_by_id[dst]
        x1 = s["x"] + s["w"] / 2.0
        y1 = s["y"] + s["h"]
        x2 = t["x"] + t["w"] / 2.0
        y2 = t["y"]
        mid_y = (y1 + y2) / 2.0
        edges.append(
            {
                "from": src,
                "to": dst,
                "kind": kind,
                "orthogonal": [{"x": x1, "y": y1}, {"x": x1, "y": mid_y}, {"x": x2, "y": mid_y}, {"x": x2, "y": y2}],
            }
        )

    for fn in fns:
        fid = str(fn.get("id", ""))
        for pid in fn.get("product_ids", []):
            add_edge(str(pid), fid, "product_function")
        for wid in fn.get("workflow_ids", []):
            add_edge(fid, str(wid), "function_workflow")
        for pid in fn.get("prompt_ids", []):
            add_edge(fid, str(pid), "function_prompt")
        for cid in fn.get("code_ids", []):
            add_edge(fid, str(cid), "function_code")
    for cd in cds:
        cid = str(cd.get("id", ""))
        for fid in cd.get("function_ids", []):
            add_edge(str(fid), cid, "function_code")

    # Collapsible four-wing mindmap tree
    def leaf(item: dict[str, Any], kind: str, layer: str) -> dict[str, Any]:
        nid = str(item.get("id", ""))
        return {
            "id": nid,
            "label": f"{nid} · {item.get('title', '')}",
            "kind": kind,
            "layer": layer,
            "status": _effective_node_status(item, kind),
            "locked": bool(item.get("locked", False)),
            "annotations_count": ann_counts.get(nid, 0),
            "anchor_status": (anchor_by_id.get(nid) or {}).get("anchor_status", "OK"),
            "delta_impacted": nid in delta_impacted,
            "children": [],
        }

    mindmap_tree = {
        "id": "ROOT",
        "label": state.get("meta", {}).get("project_name", "AnchorLine"),
        "kind": "root",
        "collapsed": False,
        "children": [
            {
                "id": "WING_PRD",
                "label": "产品与动线 (PRD)",
                "kind": "wing",
                "collapsed": False,
                "children": [leaf(p, "product", "L1_PRD") for p in prds],
            },
            {
                "id": "WING_L2",
                "label": "功能 · 工作流 · 提示词",
                "kind": "wing",
                "collapsed": False,
                "children": [leaf(fn, "function", "L2_FN") for fn in fns]
                + [leaf(wf, "workflow", "L2_FN") for wf in wfs]
                + [leaf(prm, "prompt", "L2_FN") for prm in prms],
            },
            {
                "id": "WING_CD",
                "label": "代码架构边界 (CD)",
                "kind": "wing",
                "collapsed": False,
                "children": [leaf(cd, "code", "L3_CD") for cd in cds],
            },
            {
                "id": "WING_BND",
                "label": "红线边界与里程碑",
                "kind": "wing",
                "collapsed": False,
                "children": [leaf(b, "boundary", "BND") for b in bnds] + [leaf(m, "milestone", "MS") for m in mss],
            },
        ],
    }

    return {
        "project": state.get("meta", {}).get("project_name", ""),
        "project_id": state.get("meta", {}).get("project_id", ""),
        "baseline_version": state.get("meta", {}).get("baseline_version", "v1.0"),
        "overall_pct": metrics["overall_pct"],
        "canvas": {"width": canvas_w, "height": canvas_h},
        "layers": [
            {"id": "L1_PRD", "label": "L1 产品使用逻辑", "y": lane1_y, "height": lane_h},
            {"id": "L2_FN", "label": "L2 功能·工作流·提示词", "y": lane2_y, "height": lane_h},
            {"id": "L3_CD", "label": "L3 代码模块边界", "y": lane3_y, "height": lane_h},
            {"id": "BND", "label": "禁区红线", "y": bnd_y, "height": bnd_h},
        ],
        "nodes": nodes,
        "edges": edges,
        "mindmap_tree": mindmap_tree,
        "annotations_active": len(active_annotations),
        "anchor_drift_count": len(anchor_by_id),
    }


def validate_svg_document(svg_text: str) -> tuple[bool, list[str]]:
    """Validate XML well-formedness, accessible SVG contract, marker integrity, and non-overlapping node rects."""
    issues: list[str] = []
    try:
        root = ET.fromstring(svg_text)
    except ET.ParseError as exc:
        return False, [f"SVG XML 语法错误: {exc}"]

    if root.attrib.get("role") != "img":
        issues.append("缺少 role='img' 无障碍契约属性")
    vb = root.attrib.get("viewBox", "")
    vb_parts = [float(p) for p in vb.split()] if len(vb.split()) == 4 else []
    if not vb_parts:
        issues.append("缺少合法的四元 viewBox")

    ns_strip = lambda tag: tag.split("}", 1)[-1]
    children = list(root)
    if not children or ns_strip(children[0].tag) != "title":
        issues.append("<title> 必须是 <svg> 的第一个子元素")

    defined_ids = {el.attrib["id"] for el in root.iter() if "id" in el.attrib}
    for el in root.iter():
        for attr in ("marker-start", "marker-mid", "marker-end"):
            val = el.attrib.get(attr, "")
            m = re.match(r"^url\(#([^)]+)\)$", val)
            if m and m.group(1) not in defined_ids:
                issues.append(f"引用了未定义的 marker: #{m.group(1)}")

    # Check primary node card rects (height >= 36 and width <= 320, excluding full-width containers/bars)
    card_rects: list[tuple[float, float, float, float]] = []
    for el in root.iter():
        if ns_strip(el.tag) == "rect":
            w = float(el.attrib.get("width", "0"))
            h = float(el.attrib.get("height", "0"))
            x = float(el.attrib.get("x", "0"))
            y = float(el.attrib.get("y", "0"))
            if vb_parts and (x + w > vb_parts[2] + 1 or y + h > vb_parts[3] + 1 or x < -1 or y < -1):
                issues.append(f"元素超出 viewBox 边界: rect({x},{y},{w},{h}) vs {vb}")
            if 120 <= w <= 360 and 35 <= h <= 130:
                card_rects.append((x, y, w, h))

    for i in range(len(card_rects)):
        x1, y1, w1, h1 = card_rects[i]
        for j in range(i + 1, len(card_rects)):
            x2, y2, w2, h2 = card_rects[j]
            if x1 < x2 + w2 - 1 and x1 + w1 - 1 > x2 and y1 < y2 + h2 - 1 and y1 + h1 - 1 > y2:
                issues.append(f"检测到节点卡片几何重叠: ({x1},{y1},{w1},{h1}) 与 ({x2},{y2},{w2},{h2})")

    return len(issues) == 0, issues


def check_svg_freshness(svg_path: Path, expected_source_sha: str) -> str:
    """Return 'fresh' | 'stale' | 'edited' | 'missing' (mirrors product-manager integrity anchor)."""
    if not svg_path.is_file():
        return "missing"
    txt = svg_path.read_text(encoding="utf-8")
    m_src = re.search(r'data-source-sha256="([0-9a-f]+)"', txt)
    m_svg = re.search(r'data-svg-sha256="([0-9a-f]+)"', txt)
    if not m_src or not m_svg:
        return "untracked"
    actual_body_hash = _svg_body_hash(txt)
    if actual_body_hash != m_svg.group(1):
        return "edited"
    if m_src.group(1) != expected_source_sha:
        return "stale"
    return "fresh"


def write_project_diagrams(
    project_root: str | Path,
    state: dict[str, Any],
    *,
    delta_audit: dict[str, Any] | None = None,
    enriched_state: dict[str, Any] | None = None,
    anchor_reconcile: dict[str, Any] | None = None,
) -> dict[str, str]:
    """Write the canonical diagram artifacts using the V1.1 renderer.

    ``state`` is the raw baseline snapshot (used for ``data-source-sha256`` so freshness checks stay
    stable); ``enriched_state`` (optional) carries display-only plain-language fields and never
    affects the source hash.
    """
    ddir = diagrams_dir(project_root)
    ddir.mkdir(parents=True, exist_ok=True)

    display_state = enriched_state if isinstance(enriched_state, dict) else state
    src_sha = baseline_source_sha256(state)

    flow_svg = render_rich_flowchart_svg(
        display_state,
        slug="project-flowchart",
        source_sha256=src_sha,
        anchor_reconcile=anchor_reconcile,
    )
    ok_f, issues_f = validate_svg_document(flow_svg)
    if not ok_f:
        raise ValueError(f"架构流程图几何自检失败: {issues_f}")
    flow_path = ddir / FLOWCHART_FILE
    flow_path.write_text(flow_svg, encoding="utf-8", newline="\n")

    mm_svg = render_rich_mindmap_svg(
        display_state,
        slug="master-mindmap",
        source_sha256=src_sha,
        anchor_reconcile=anchor_reconcile,
    )
    ok_m, issues_m = validate_svg_document(mm_svg)
    if not ok_m:
        raise ValueError(f"思维导图几何自检失败: {issues_m}")
    mm_path = ddir / MINDMAP_FILE
    mm_path.write_text(mm_svg, encoding="utf-8", newline="\n")

    latest_audit = delta_audit or (state.get("change_audits")[-1] if state.get("change_audits") else None)
    delta_svg = render_rich_flowchart_svg(
        display_state,
        delta_audit=latest_audit,
        slug="change-delta",
        source_sha256=src_sha,
        anchor_reconcile=anchor_reconcile,
    )
    ok_d, issues_d = validate_svg_document(delta_svg)
    if not ok_d:
        raise ValueError(f"改动差异图几何自检失败: {issues_d}")
    delta_path = ddir / DELTA_FILE
    delta_path.write_text(delta_svg, encoding="utf-8", newline="\n")

    flow_mmd = render_flowchart_mermaid(state, delta_audit=delta_audit)
    flow_mmd_path = ddir / FLOWCHART_MMD_FILE
    flow_mmd_path.write_text(flow_mmd, encoding="utf-8", newline="\n")

    mm_mmd = render_mindmap_mermaid(state)
    mm_mmd_path = ddir / MINDMAP_MMD_FILE
    mm_mmd_path.write_text(mm_mmd, encoding="utf-8", newline="\n")

    return {
        "flowchart": str(flow_path),
        "mindmap": str(mm_path),
        "delta": str(delta_path),
        "flowchart_mmd": str(flow_mmd_path),
        "mindmap_mmd": str(mm_mmd_path),
    }
