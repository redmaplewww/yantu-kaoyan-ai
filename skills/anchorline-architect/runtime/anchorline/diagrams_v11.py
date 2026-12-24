"""Enhanced SVG Architecture Flowchart & Mindmap Renderer with 2-line untruncated titles, plain summaries, and clickable data-node-id / data-edge anchors."""

from __future__ import annotations

import hashlib
import re
import xml.etree.ElementTree as ET
from html import escape as xml_esc
from typing import Any

from .schema import STATUS_LABELS_ZH, compute_progress_and_direction, utc_now_iso
from .store import baseline_source_sha256

_HEX_PALETTE: dict[str, str] = {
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
    "accent": "#0F766E",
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

# Every colour is emitted as a scoped CSS variable with an inline fallback, so the SVG renders
# correctly standalone (fallback hex) and respects a host `[data-theme="dark"]` without leaking
# variables onto the host's `:root` / `.mono`.
PALETTE: dict[str, str] = {key: f"var(--al-{key}, {val})" for key, val in _HEX_PALETTE.items()}

_DARK_OVERRIDES: dict[str, str] = {
    "paper": "#0B1220",
    "surface": "#111827",
    "lane_prd": "#0E2A28",
    "lane_prd_stroke": "#134E4A",
    "lane_fn": "#1E1B4B",
    "lane_fn_stroke": "#3730A3",
    "lane_cd": "#0F172A",
    "lane_cd_stroke": "#334155",
    "ink": "#E5E7EB",
    "muted": "#9CA3AF",
    "faint": "#94A3B8",
    "rule": "#374151",
    "accent": "#2DD4BF",
    "accent_tint": "#134E4A",
    "indigo": "#818CF8",
    "indigo_tint": "#312E81",
    "verified": "#4ADE80",
    "verified_tint": "#14532D",
    "active": "#FBBF24",
    "active_tint": "#78350F",
    "drift": "#F87171",
    "drift_tint": "#7F1D1D",
    "planned": "#9CA3AF",
    "planned_tint": "#1F2937",
    "polish": "#A78BFA",
    "polish_tint": "#312E81",
}


def _theme_css() -> str:
    light = " ".join(f"--al-{k}: {v};" for k, v in _HEX_PALETTE.items())
    dark = " ".join(f"--al-{k}: {v};" for k, v in _DARK_OVERRIDES.items())
    return (
        f".al-svg-root {{ {light} }} "
        f'[data-theme="dark"] .al-svg-root {{ {dark} }} '
        ".al-svg-root text { font-family: 'Segoe UI', 'PingFang SC', 'Microsoft YaHei', system-ui, sans-serif; } "
        ".al-svg-root .mono { font-family: 'Cascadia Mono', Consolas, 'SFMono-Regular', monospace; } "
    )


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


def _char_w(ch: str) -> int:
    return 2 if ord(ch) > 127 else 1


def _trunc_units(text: str, max_units: int) -> str:
    text = (text or "").strip()
    u = 0
    out: list[str] = []
    for ch in text:
        w = _char_w(ch)
        if u + w > max_units:
            return "".join(out).rstrip() + "…"
        out.append(ch)
        u += w
    return "".join(out)


def _wrap_two_lines(text: str, line_units: int = 30) -> tuple[str, str]:
    """Split text cleanly into up to 2 lines without mid-phrase mystery truncation."""
    clean = (text or "").strip()
    if not clean:
        return ("未命名节点", "")
    line1: list[str] = []
    u1 = 0
    rest_idx = len(clean)
    for i, ch in enumerate(clean):
        w = _char_w(ch)
        if u1 + w > line_units:
            rest_idx = i
            break
        line1.append(ch)
        u1 += w
    l1 = "".join(line1).strip()
    rem = clean[rest_idx:].strip()
    if not rem:
        return (l1, "")
    return (l1, _trunc_units(rem, line_units))


def _ortho_elbow_path(x1: float, y1: float, x2: float, y2: float, mid_y: float, r: float = 8.0) -> str:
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


def render_rich_flowchart_svg(
    state: dict[str, Any],
    *,
    delta_audit: dict[str, Any] | None = None,
    anchor_reconcile: dict[str, Any] | None = None,
    slug: str = "flowchart",
    source_sha256: str | None = None,
) -> str:
    """Render 3-layer interactive SVG with 2-line full titles, plain-language gist, and clickable node/edge hooks."""
    metrics = compute_progress_and_direction(state)
    src_sha = source_sha256 or baseline_source_sha256(state)
    now = utc_now_iso()

    prds = state.get("product_nodes", [])
    fns = state.get("function_nodes", [])
    cds = state.get("code_nodes", [])
    bnds = state.get("boundaries", [])
    active_focus = set(state.get("current_focus", {}).get("active_node_ids", []))

    ann_counts: dict[str, int] = {}
    for ann in state.get("annotations", []) or []:
        if isinstance(ann, dict) and ann.get("active", True):
            tid = str(ann.get("target_id", ""))
            if tid:
                ann_counts[tid] = ann_counts.get(tid, 0) + 1
    reconcile_by_id = (anchor_reconcile or {}).get("by_id") if isinstance(anchor_reconcile, dict) else {}
    if not isinstance(reconcile_by_id, dict):
        reconcile_by_id = {}

    def anchor_missing(nid: str) -> bool:
        info = reconcile_by_id.get(nid)
        if not isinstance(info, dict):
            return False
        return str(info.get("anchor_status", "OK")) not in ("OK", "")

    delta_cds = set((delta_audit or {}).get("impacted_nodes", {}).get("code_ids", []))
    delta_fns = set((delta_audit or {}).get("impacted_nodes", {}).get("function_ids", []))
    delta_prds = set((delta_audit or {}).get("impacted_nodes", {}).get("product_ids", []))
    is_drift = (delta_audit or {}).get("usage_logic_verdict") == "UNAPPROVED_USAGE_DRIFT"

    max_cols = max(len(prds), len(fns), len(cds), 1)
    card_w = 256
    card_h = 114
    col_gap = 32
    margin_x = 48
    inner_w = max(1080, max_cols * card_w + max(0, max_cols - 1) * col_gap + 80)
    vb_w = inner_w + margin_x * 2

    header_h = 96
    lane_h = 182
    corridor_h = 72
    lane1_y = header_h + 16
    lane2_y = lane1_y + lane_h + corridor_h
    lane3_y = lane2_y + lane_h + corridor_h
    bnd_y = lane3_y + lane_h + 24
    bnd_per_row = 2
    bnd_rows = (len(bnds) + bnd_per_row - 1) // bnd_per_row if bnds else 0
    bnd_h = (56 + bnd_rows * 22) if bnds else 0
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
        cy = lane_top + 48
        for idx, it in enumerate(items):
            x = round((start_x + idx * (card_w + col_gap)) / 4.0) * 4.0
            y = round(cy / 4.0) * 4.0
            boxes[it["id"]] = {"x": x, "y": y, "w": card_w, "h": card_h}
        return boxes

    prd_boxes = place_row(prds, lane1_y)
    fn_boxes = place_row(fns, lane2_y)
    cd_boxes = place_row(cds, lane3_y)

    title_str = (
        f"{state['meta']['project_name']} · Session 跨轮次改动冲击追溯图"
        if delta_audit
        else f"{state['meta']['project_name']} · 三维耦合架构流程图（点击任意节点查看白话详解）"
    )
    desc_str = "顶层管用户怎么用(PRD)，中层管规则与提示词怎么编排(FN/WF/PRM)，底层管哪些代码文件负责落地且禁止逆向乱引(CD)。"

    lines: list[str] = []
    lines.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" class="al-svg-root" viewBox="0 0 {vb_w} {vb_h}" '
        f'width="{vb_w}" height="{vb_h}" role="img" aria-labelledby="{slug}-title {slug}-desc" '
        f'data-source-sha256="{src_sha}" data-svg-sha256="__SVG_HASH__" data-generated-at="{now}">'
    )
    lines.append(f'  <title id="{slug}-title">{xml_esc(title_str[:80])}</title>')
    lines.append(f'  <desc id="{slug}-desc">{xml_esc(desc_str)}</desc>')
    lines.append("  <defs>")
    lines.append(
        "    <style>"
        + _theme_css()
        + ".al-svg-root .svg-node { cursor: pointer; transition: opacity 0.16s ease; } "
        ".al-svg-root .svg-node:hover rect.card-main { stroke-width: 2.8px; filter: drop-shadow(0 2px 6px rgba(15,118,110,0.18)); } "
        ".al-svg-root .svg-node.node-selected rect.card-main { stroke: #0F766E !important; stroke-width: 3.2px !important; } "
        ".al-svg-root .svg-node.node-dimmed { opacity: 0.25; } "
        ".al-svg-root .svg-edge { transition: opacity 0.16s ease, stroke-width 0.16s ease; } "
        ".al-svg-root .svg-edge.edge-dimmed { opacity: 0.16; } "
        ".al-svg-root .svg-edge.edge-hit { stroke: #D97706 !important; stroke-width: 2.8px !important; opacity: 1 !important; }"
        "</style>"
    )
    marker_names = ("muted", "accent", "indigo", "drift", "active")
    marker_ids = {name: f"{slug}-arrow-{name}" for name in marker_names}
    for name, m_col in (
        ("muted", PALETTE["muted"]),
        ("accent", PALETTE["accent"]),
        ("indigo", PALETTE["indigo"]),
        ("drift", PALETTE["drift"]),
        ("active", PALETTE["active"]),
    ):
        lines.append(
            f'    <marker id="{marker_ids[name]}" viewBox="0 0 10 8" refX="9" refY="4" '
            f'markerWidth="8" markerHeight="6" orient="auto-start-reverse">'
            f'<path d="M 0 1 L 9 4 L 0 7 z" fill="{m_col}"/></marker>'
        )
    lines.append("  </defs>")

    lines.append(f'  <rect x="0" y="0" width="{vb_w}" height="{vb_h}" fill="{PALETTE["paper"]}"/>')

    lock_info = state["meta"].get("baseline_lock", {})
    lock_txt = f"LOCKED {state['meta'].get('baseline_version', 'v1.0')}" if lock_info.get("locked") else f"DRAFT {state['meta'].get('baseline_version', 'v1.0')}"
    lock_bg = PALETTE["accent_tint"] if lock_info.get("locked") else PALETTE["active_tint"]
    lock_fg = PALETTE["accent"] if lock_info.get("locked") else PALETTE["active"]

    lines.append(
        f'  <rect x="{margin_x}" y="16" width="{inner_w}" height="72" rx="6" '
        f'fill="{PALETTE["surface"]}" stroke="{PALETTE["rule"]}" stroke-width="1"/>'
    )
    badge_x = margin_x + inner_w - 206
    title_avail_px = max(120.0, badge_x - 84 - (margin_x + 20))
    title_disp = _trunc_units(title_str, max(20, int(title_avail_px / 9.0)))
    lines.append(
        f'  <text x="{margin_x + 20}" y="44" font-size="18" font-weight="700" fill="{PALETTE["ink"]}">'
        f'{xml_esc(title_disp)}</text>'
    )
    sub_hdr = (
        f"一句话读图：{desc_str}  ｜  "
        f"综合 {metrics['overall_pct']}%（已验真 {metrics['overall_verified_pct']}%）"
    )
    sub_disp = _trunc_units(sub_hdr, max(20, int(title_avail_px / 6.0)))
    lines.append(
        f'  <text x="{margin_x + 20}" y="69" font-size="12" fill="{PALETTE["muted"]}">{xml_esc(sub_disp)}</text>'
    )
    lines.append(
        f'  <rect x="{badge_x}" y="30" width="186" height="34" rx="4" fill="{lock_bg}" stroke="{lock_fg}" stroke-width="1"/>'
    )
    lines.append(
        f'  <text x="{badge_x + 93}" y="52" text-anchor="middle" class="mono" font-size="12" font-weight="700" fill="{lock_fg}">'
        f'{xml_esc(lock_txt)}</text>'
    )

    lanes = [
        (lane1_y, "L1 产品动线层 (PRD-*) —— 用户在什么入口点什么、系统必须给出什么反馈（改此层须严审）", PALETTE["lane_prd"], PALETTE["lane_prd_stroke"]),
        (lane2_y, "L2 功能与编排层 (FN-* / WF-* / PRM-*) —— 承上启下的核心业务规则、工作流与系统提示词契约", PALETTE["lane_fn"], PALETTE["lane_fn_stroke"]),
        (lane3_y, "L3 代码模块边界层 (CD-*) —— 具体落地的源码文件归属、测试门禁与禁止逆向依赖红线", PALETTE["lane_cd"], PALETTE["lane_cd_stroke"]),
    ]
    for ly, ltitle, lfill, lstroke in lanes:
        lines.append(
            f'  <rect x="{margin_x}" y="{ly}" width="{inner_w}" height="{lane_h}" rx="6" '
            f'fill="{lfill}" stroke="{lstroke}" stroke-width="1" stroke-dasharray="6,4"/>'
        )
        lines.append(
            f'  <text x="{margin_x + 16}" y="{ly + 26}" font-size="12.5" font-weight="700" fill="{PALETTE["muted"]}">'
            f'{xml_esc(ltitle)}</text>'
        )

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
        x1 = pb["x"] + pb["w"] * (outs.index(fid) + 1) / (len(outs) + 1)
        y1 = pb["y"] + pb["h"]
        x2 = fb["x"] + fb["w"] * (ins.index(pid) + 1) / (len(ins) + 1)
        y2 = fb["y"]
        mid_y = c1_top + 14 + (idx_e % 4) * 12

        edge_impacted = pid in delta_prds and fid in delta_fns
        if edge_impacted and is_drift:
            col, marker, sw = PALETTE["drift"], marker_ids["drift"], "2.4"
        elif edge_impacted or (pid in active_focus and fid in active_focus):
            col, marker, sw = PALETTE["accent"], marker_ids["accent"], "2.1"
        else:
            col, marker, sw = PALETTE["muted"], marker_ids["muted"], "1.4"
        d = _ortho_elbow_path(x1, y1, x2, y2, mid_y)
        lines.append(
            f'  <path class="svg-edge" data-edge-from="{pid}" data-edge-to="{fid}" '
            f'd="{d}" fill="none" stroke="{col}" stroke-width="{sw}" marker-end="url(#{marker})"/>'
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
        x1 = fb["x"] + fb["w"] * (outs.index(cid) + 1) / (len(outs) + 1)
        y1 = fb["y"] + fb["h"]
        x2 = cb["x"] + cb["w"] * (ins.index(fid) + 1) / (len(ins) + 1)
        y2 = cb["y"]
        mid_y = c2_top + 14 + (idx_e % 4) * 12

        edge_impacted = fid in delta_fns and cid in delta_cds
        if edge_impacted and is_drift:
            col, marker, sw = PALETTE["drift"], marker_ids["drift"], "2.4"
        elif edge_impacted:
            col, marker, sw = PALETTE["active"], marker_ids["active"], "2.4"
        elif fid in active_focus and cid in active_focus:
            col, marker, sw = PALETTE["indigo"], marker_ids["indigo"], "1.9"
        else:
            col, marker, sw = PALETTE["muted"], marker_ids["muted"], "1.4"
        d = _ortho_elbow_path(x1, y1, x2, y2, mid_y)
        lines.append(
            f'  <path class="svg-edge" data-edge-from="{fid}" data-edge-to="{cid}" '
            f'd="{d}" fill="none" stroke="{col}" stroke-width="{sw}" marker-end="url(#{marker})"/>'
        )

    def draw_card(
        item: dict[str, Any],
        box: dict[str, float],
        plain_gist: str,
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
        stroke_w = "1.3"
        if is_delta_hit:
            stroke_col = PALETTE["drift"] if is_drift else PALETTE["active"]
            stroke_w = "2.6"
        elif is_focus:
            stroke_col = PALETTE["accent"]
            stroke_w = "2.2"

        t_line1, t_line2 = _wrap_two_lines(item.get("short_title") or item.get("title", nid), 32)
        gist_txt = _trunc_units(plain_gist, 36)

        lines.append(f'  <g class="svg-node" data-node-id="{xml_esc(nid)}">')
        lines.append(f'    <title>{xml_esc(nid + " · " + item.get("title", "") + " — 点击查看完整白话说明与契约")}</title>')
        lines.append(
            f'    <rect class="card-main" x="{x}" y="{y}" width="{w}" height="{h}" rx="6" '
            f'fill="{PALETTE["surface"]}" stroke="{stroke_col}" stroke-width="{stroke_w}"/>'
        )
        lines.append(f'    <rect x="{x}" y="{y}" width="{w}" height="4" rx="2" fill="{st_fg}"/>')

        lock_mark = " 🔒" if item.get("locked") else ""
        lines.append(
            f'    <text x="{x + 10}" y="{y + 20}" class="mono" font-size="11" font-weight="700" fill="{PALETTE["ink"]}">'
            f'{xml_esc(nid + lock_mark)}</text>'
        )
        st_text = STATUS_LABELS_ZH.get(st, st)
        lines.append(f'    <rect x="{x + w - 84}" y="{y + 8}" width="74" height="16" rx="3" fill="{st_bg}"/>')
        lines.append(
            f'    <text x="{x + w - 47}" y="{y + 19}" text-anchor="middle" font-size="10" font-weight="600" fill="{st_fg}">'
            f'{xml_esc(_trunc_units(st_text, 12))}</text>'
        )

        lines.append(
            f'    <text x="{x + 10}" y="{y + 41}" font-size="12.5" font-weight="700" fill="{PALETTE["ink"]}">'
            f'{xml_esc(t_line1)}</text>'
        )
        if t_line2:
            lines.append(
                f'    <text x="{x + 10}" y="{y + 58}" font-size="12" font-weight="700" fill="{PALETTE["ink"]}">'
                f'{xml_esc(t_line2)}</text>'
            )
            gist_y = y + 77
        else:
            gist_y = y + 62

        lines.append(
            f'    <text x="{x + 10}" y="{gist_y}" font-size="11" fill="{PALETTE["muted"]}">'
            f'{xml_esc(gist_txt)}</text>'
        )

        bar_x = x + 10
        bar_y = y + h - 18
        bar_w = 100
        fill_w = max(0.0, min(bar_w, bar_w * (pct / 100.0)))
        lines.append(f'    <rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="6" rx="3" fill="{PALETTE["planned_tint"]}"/>')
        if fill_w > 0:
            lines.append(f'    <rect x="{bar_x}" y="{bar_y}" width="{fill_w:.1f}" height="6" rx="3" fill="{st_fg}"/>')
        lines.append(
            f'    <text x="{bar_x + bar_w + 6}" y="{bar_y + 6}" class="mono" font-size="10" fill="{PALETTE["muted"]}">'
            f'{int(pct)}%</text>'
        )
        ann_badge = f"📌{ann_counts[nid]} " if ann_counts.get(nid) else ""
        anchor_badge = "⚠️ " if anchor_missing(nid) else ""
        badge_text = f"{ann_badge}{anchor_badge}{meta_tag or '点此看详情 ›'}"
        lines.append(
            f'    <text class="card-badge-txt" x="{x + w - 10}" y="{bar_y + 6}" text-anchor="end" font-size="10" font-weight="600" fill="{PALETTE["accent"]}">'
            f'{xml_esc(_trunc_units(badge_text, 22))}</text>'
        )
        lines.append("  </g>")

    for p in prds:
        gist = p.get("plain_summary") or p.get("user_goal") or f"共 {len(p.get('usage_logic', []))} 步交互动线"
        draw_card(
            p,
            prd_boxes[p["id"]],
            plain_gist=gist,
            meta_tag="点此看详情 ›",
            is_delta_hit=p["id"] in delta_prds,
        )

    for f in fns:
        gist = f.get("plain_summary") or f.get("summary") or ""
        wf_prm = f.get("workflow_ids", []) + f.get("prompt_ids", [])
        draw_card(
            f,
            fn_boxes[f["id"]],
            plain_gist=gist,
            meta_tag=(",".join(wf_prm[:2]) if wf_prm else "点此看详情 ›"),
            is_delta_hit=f["id"] in delta_fns,
        )

    for c in cds:
        gist = c.get("plain_summary") or ", ".join(c.get("owned_paths", [])[:2])
        draw_card(
            c,
            cd_boxes[c["id"]],
            plain_gist=gist,
            meta_tag=f"{c.get('layer', 'code')} · 详情 ›",
            is_delta_hit=c["id"] in delta_cds,
        )

    if bnds:
        lines.append(
            f'  <rect x="{margin_x}" y="{bnd_y}" width="{inner_w}" height="{bnd_h}" rx="6" '
            f'fill="{PALETTE["drift_tint"]}" stroke="{PALETTE["drift"]}" stroke-width="1"/>'
        )
        lines.append(
            f'  <text x="{margin_x + 16}" y="{bnd_y + 25}" font-size="12" font-weight="700" fill="{PALETTE["drift"]}">'
            "最高基线禁区红线（点击下方任意红线条目可查看设立原因与拦截规则）：</text>"
        )
        bx_cur = margin_x + 16
        col_w = (inner_w - 32) / max(bnd_per_row, 1)
        for i, b in enumerate(bnds):
            row = i // bnd_per_row
            col = i % bnd_per_row
            bx_cur = margin_x + 16 + col * col_w
            by = bnd_y + 52 + row * 22
            lines.append(f'  <g class="svg-node" data-node-id="{xml_esc(b["id"])}">')
            lines.append(
                f'    <text x="{bx_cur:.1f}" y="{by}" font-size="12" font-weight="600" fill="{PALETTE["ink"]}">'
                f'🚫 {xml_esc(b["id"])}: {xml_esc(_trunc_units(b.get("title") or b.get("rule", ""), 38))}</text>'
            )
            lines.append("  </g>")

    lines.append(
        f'  <rect x="{margin_x}" y="{legend_y}" width="{inner_w}" height="40" rx="4" '
        f'fill="{PALETTE["surface"]}" stroke="{PALETTE["rule"]}" stroke-width="1"/>'
    )
    legend_items = [
        (PALETTE["verified"], "已实测验真 (100%)"),
        (PALETTE["active"], "已写代码待验 / 推进中"),
        (PALETTE["polish"], "已完成待优化 (Polish)"),
        (PALETTE["accent"], "当前认领焦点 / 选中高亮"),
        (PALETTE["drift"], "禁区红线 / 未审漂移"),
        (PALETTE["planned"], "待开发规划 (0%)"),
    ]
    lx = margin_x + 20
    for lcol, ltxt in legend_items:
        lines.append(f'  <rect x="{lx}" y="{legend_y + 14}" width="12" height="12" rx="2" fill="{lcol}"/>')
        lines.append(f'  <text x="{lx + 18}" y="{legend_y + 24}" font-size="11" fill="{PALETTE["muted"]}">{xml_esc(ltxt)}</text>')
        lx += 205

    lines.append("</svg>")
    raw_svg = "\n".join(lines)
    return raw_svg.replace("__SVG_HASH__", _svg_body_hash(raw_svg))


def render_rich_mindmap_svg(
    state: dict[str, Any],
    *,
    anchor_reconcile: dict[str, Any] | None = None,
    slug: str = "mindmap",
    source_sha256: str | None = None,
) -> str:
    """Render 4-quadrant Master Mindmap SVG with 2-line clear labels, plain summaries, and clickable data-node-id."""
    metrics = compute_progress_and_direction(state)
    src_sha = source_sha256 or baseline_source_sha256(state)
    now = utc_now_iso()

    ann_counts: dict[str, int] = {}
    for ann in state.get("annotations", []) or []:
        if isinstance(ann, dict) and ann.get("active", True):
            tid = str(ann.get("target_id", ""))
            if tid:
                ann_counts[tid] = ann_counts.get(tid, 0) + 1
    reconcile_by_id = (anchor_reconcile or {}).get("by_id") if isinstance(anchor_reconcile, dict) else {}
    if not isinstance(reconcile_by_id, dict):
        reconcile_by_id = {}

    def anchor_missing(nid: str) -> bool:
        info = reconcile_by_id.get(nid)
        if not isinstance(info, dict):
            return False
        return str(info.get("anchor_status", "OK")) not in ("OK", "")

    left_top = [
        (
            p["id"],
            p.get("short_title") or p.get("title", ""),
            p.get("status", "planned"),
            p.get("plain_summary") or f"用户动线 {len(p.get('usage_logic', []))} 步",
        )
        for p in state.get("product_nodes", [])
    ]
    left_bot = (
        [
            (
                f["id"],
                f.get("short_title") or f.get("title", ""),
                f.get("status", "planned"),
                f.get("plain_summary") or f.get("summary", "核心功能引擎"),
            )
            for f in state.get("function_nodes", [])
        ]
        + [
            (
                w["id"],
                w.get("title", ""),
                "verified" if w.get("locked") else "active",
                f"工作流 · {len(w.get('steps', []))} 阶段守卫",
            )
            for w in state.get("workflows", [])
        ]
        + [
            (
                prm["id"],
                prm.get("title", ""),
                "verified" if prm.get("locked") else "active",
                f"系统提示词 · 绑定 {(prm.get('source_binding') or {}).get('path', '基线库')}",
            )
            for prm in state.get("prompts", [])
        ]
    )

    right_top = [
        (
            c["id"],
            c.get("short_title") or c.get("title", ""),
            c.get("status", "planned"),
            c.get("plain_summary") or ", ".join((c.get("owned_paths") or ["module"])[:2]),
        )
        for c in state.get("code_nodes", [])
    ]
    right_bot = [
        (
            b["id"],
            b.get("title") or b.get("rule", ""),
            "drifted",
            f"红线禁区 · {b.get('rule', '')}",
        )
        for b in state.get("boundaries", [])
    ] + [
        (
            m["id"],
            m.get("title", ""),
            "verified" if m.get("status") == "completed" else ("active" if m.get("status") == "in_progress" else "planned"),
            m.get("goal", ""),
        )
        for m in state.get("milestones", [])
    ]

    leaf_h = 76
    leaf_gap = 12
    wing_gap = 44

    def branch_height(items: list[Any]) -> int:
        cnt = max(len(items), 1)
        return cnt * leaf_h + (cnt - 1) * leaf_gap

    lt_h = branch_height(left_top)
    lb_h = branch_height(left_bot)
    rt_h = branch_height(right_top)
    rb_h = branch_height(right_bot)

    content_h = max(lt_h + wing_gap + lb_h, rt_h + wing_gap + rb_h, 420)
    vb_w = 1440
    top_pad = 96
    vb_h = top_pad + content_h + 80

    cx = vb_w / 2.0
    cy = top_pad + content_h / 2.0
    core_w, core_h = 248, 108

    title_str = f"{state['meta']['project_name']} · 全景思维导图（点击任一节点查看完整白话说明）"
    desc_str = "左翼看『对用户的产品价值与核心编排规则』，右翼看『落地的代码模块划分、阶段里程碑与不可逾越红线』。"

    lines: list[str] = []
    lines.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" class="al-svg-root" viewBox="0 0 {vb_w} {vb_h}" '
        f'width="{vb_w}" height="{vb_h}" role="img" aria-labelledby="{slug}-title {slug}-desc" '
        f'data-source-sha256="{src_sha}" data-svg-sha256="__SVG_HASH__" data-generated-at="{now}">'
    )
    lines.append(f'  <title id="{slug}-title">{xml_esc(title_str[:80])}</title>')
    lines.append(f'  <desc id="{slug}-desc">{xml_esc(desc_str)}</desc>')
    lines.append(
        "  <defs><style>"
        + _theme_css()
        + ".al-svg-root .svg-node { cursor: pointer; transition: opacity 0.16s ease; } "
        ".al-svg-root .svg-node:hover rect.card-main { stroke-width: 2.4px; filter: drop-shadow(0 2px 6px rgba(15,118,110,0.16)); } "
        ".al-svg-root .svg-node.node-selected rect.card-main { stroke: #0F766E !important; stroke-width: 3px !important; }"
        "</style></defs>"
    )
    lines.append(f'  <rect x="0" y="0" width="{vb_w}" height="{vb_h}" fill="{PALETTE["paper"]}"/>')
    lines.append(
        f'  <text x="48" y="42" font-size="18" font-weight="700" fill="{PALETTE["ink"]}">{xml_esc(title_str)}</text>'
    )
    lines.append(
        f'  <text x="48" y="66" font-size="12" fill="{PALETTE["muted"]}">{xml_esc(desc_str)}</text>'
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
        hub_w, hub_h = 160, 40
        hub_y = y_start + block_h / 2.0 - hub_h / 2.0
        if side == "left":
            hub_x = cx - core_w / 2.0 - 48 - hub_w
            p_x1 = cx - core_w / 2.0
            p_x2 = hub_x + hub_w
        else:
            hub_x = cx + core_w / 2.0 + 48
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
            f'  <text x="{hub_x + hub_w / 2.0:.1f}" y="{hub_y + 25:.1f}" text-anchor="middle" '
            f'font-size="12.5" font-weight="700" fill="{accent_col}">{xml_esc(label)}</text>'
        )

        leaf_w = 336
        rows = items or [("EMPTY", "待补充节点", "planned", "")]
        for i, (lid, ltitle, lst, lgist) in enumerate(rows):
            ly = y_start + i * (leaf_h + leaf_gap)
            if side == "left":
                lx = hub_x - 40 - leaf_w
                lx1 = hub_x
                lx2 = lx + leaf_w
            else:
                lx = hub_x + hub_w + 40
                lx1 = hub_x + hub_w
                lx2 = lx

            ly1 = hub_y + hub_h / 2.0
            ly2 = ly + leaf_h / 2.0
            ldx = (lx2 - lx1) * 0.5
            st_fg, st_bg = _status_colors(lst)
            st_lbl = STATUS_LABELS_ZH.get(lst, lst) if lid[:3] not in ("BND",) else "禁区红线"
            t1, t2 = _wrap_two_lines(ltitle, 42)
            badges = ""
            if ann_counts.get(lid):
                badges += f"📌{ann_counts[lid]} "
            if anchor_missing(lid):
                badges += "⚠️ "

            curve_paths.append(
                f'  <path d="M {lx1:.1f} {ly1:.1f} C {lx1 + ldx:.1f} {ly1:.1f}, '
                f'{lx2 - ldx:.1f} {ly2:.1f}, {lx2:.1f} {ly2:.1f}" '
                f'fill="none" stroke="{PALETTE["rule"]}" stroke-width="1.5"/>'
            )
            node_elems.append(f'  <g class="svg-node" data-node-id="{xml_esc(lid)}">')
            node_elems.append(f'    <title>{xml_esc(lid + " · " + ltitle + " — 点击查看详细解释")}</title>')
            node_elems.append(
                f'    <rect class="card-main" x="{lx:.1f}" y="{ly:.1f}" width="{leaf_w}" height="{leaf_h}" rx="6" '
                f'fill="{PALETTE["surface"]}" stroke="{PALETTE["rule"]}" stroke-width="1.1"/>'
            )
            node_elems.append(f'    <rect x="{lx:.1f}" y="{ly:.1f}" width="5" height="{leaf_h}" rx="2" fill="{st_fg}"/>')
            node_elems.append(
                f'    <text x="{lx + 12:.1f}" y="{ly + 18:.1f}" class="mono" font-size="10.5" font-weight="700" fill="{st_fg}">'
                f'{xml_esc(lid)}</text>'
            )
            node_elems.append(
                f'    <rect x="{lx + leaf_w - 78:.1f}" y="{ly + 6:.1f}" width="68" height="15" rx="3" fill="{st_bg}"/>'
            )
            node_elems.append(
                f'    <text x="{lx + leaf_w - 44:.1f}" y="{ly + 17:.1f}" text-anchor="middle" font-size="9.5" font-weight="600" fill="{st_fg}">'
                f'{xml_esc(_trunc_units(st_lbl, 12))}</text>'
            )
            node_elems.append(
                f'    <text x="{lx + 12:.1f}" y="{ly + 36:.1f}" font-size="12" font-weight="700" fill="{PALETTE["ink"]}">'
                f'{xml_esc(t1)}</text>'
            )
            if t2:
                node_elems.append(
                    f'    <text x="{lx + 12:.1f}" y="{ly + 52:.1f}" font-size="11.5" font-weight="700" fill="{PALETTE["ink"]}">'
                    f'{xml_esc(t2)}</text>'
                )
                gist_y = ly + 69
            else:
                gist_y = ly + 53
            node_elems.append(
                f'    <text x="{lx + 12:.1f}" y="{gist_y:.1f}" font-size="10.5" fill="{PALETTE["muted"]}">'
                f'{xml_esc(_trunc_units(badges + lgist, 48))}</text>'
            )
            node_elems.append("  </g>")

    left_total = lt_h + wing_gap + lb_h
    left_y0 = cy - left_total / 2.0
    render_quadrant("1. 产品场景与动线", PALETTE["accent"], left_top, "left", left_y0, lt_h)
    render_quadrant("2. 功能·工作流·提示词", PALETTE["indigo"], left_bot, "left", left_y0 + lt_h + wing_gap, lb_h)

    right_total = rt_h + wing_gap + rb_h
    right_y0 = cy - right_total / 2.0
    render_quadrant("3. 代码模块归属 (CD)", "#0369A1", right_top, "right", right_y0, rt_h)
    render_quadrant("4. 阶段路线与禁区红线", PALETTE["drift"], right_bot, "right", right_y0 + rt_h + wing_gap, rb_h)

    lines.extend(curve_paths)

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
        f'{xml_esc(_trunc_units(state["meta"]["project_name"], 24))}</text>'
    )
    lines.append(
        f'  <text x="{cx:.1f}" y="{core_y + 56:.1f}" text-anchor="middle" class="mono" font-size="11.5" font-weight="700" fill="{PALETTE["accent"]}">'
        f'综合 {metrics["overall_pct"]}% (验真 {metrics["overall_verified_pct"]}%)</text>'
    )
    lines.append(
        f'  <text x="{cx:.1f}" y="{core_y + 76:.1f}" text-anchor="middle" font-size="11" fill="{PALETTE["muted"]}">'
        f'产品 {len(state.get("product_nodes", []))} · 功能 {len(state.get("function_nodes", []))} · 代码 {len(state.get("code_nodes", []))}</text>'
    )
    lines.append(
        f'  <text x="{cx:.1f}" y="{core_y + 94:.1f}" text-anchor="middle" font-size="10.5" fill="{PALETTE["accent"]}">'
        "滚轮缩放 · 按住拖拽 · 点击节点看详解</text>"
    )

    lines.extend(node_elems)

    leg_y = vb_h - 48
    lines.append(
        f'  <rect x="48" y="{leg_y}" width="{vb_w - 96}" height="32" rx="4" '
        f'fill="{PALETTE["surface"]}" stroke="{PALETTE["rule"]}" stroke-width="1"/>'
    )
    lines.append(
        f'  <text x="64" y="{leg_y + 20}" font-size="11" fill="{PALETTE["muted"]}">'
        "操作提示：鼠标滚轮无级缩放 · 按住空白处拖动平移 · 点击任意卡片立即在下方/侧栏展开该节点的完整白话解释、设计初衷与代码契约</text>"
    )
    lines.append("</svg>")

    raw_svg = "\n".join(lines)
    return raw_svg.replace("__SVG_HASH__", _svg_body_hash(raw_svg))
