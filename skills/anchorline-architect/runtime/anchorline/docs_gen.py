"""Companion Explanatory Markdown Document Suite & Index/Freshness Verifier."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

from .diagrams import (
    DELTA_FILE,
    FLOWCHART_FILE,
    FLOWCHART_MMD_FILE,
    MINDMAP_FILE,
    MINDMAP_MMD_FILE,
    check_mmd_freshness,
    check_svg_freshness,
)
from .extractor import infer_extraction_mode
from .schema import STATUS_LABELS_ZH, compute_progress_and_direction, utc_now_iso
from .store import baseline_source_sha256, diagrams_dir, docs_dir

DOC_MANIFEST = [
    ("00-SUPREME-BASELINE.md", "最高基线宪章与阶段路线", "每次会话开工前必读；核查北极星目标、禁区红线与当前焦点"),
    ("01-PRODUCT-USAGE-LOGIC.md", "产品维度与使用逻辑图解", "涉及交互入口、用户步骤、界面状态或产品验收时必读"),
    ("02-FUNCTION-WORKFLOW-PROMPT.md", "功能契约·软件工作流·系统提示词参照册", "修改业务逻辑、排查工作流或怀疑系统提示词偏离时必读"),
    ("03-CODE-ARCHITECTURE-BOUNDARY.md", "代码架构边界与解耦门禁", "新增/修改源码模块、核查允许/禁止跨层依赖与测试门禁时必读"),
    ("04-COUPLING-MATRIX-AND-ADR.md", "三维耦合矩阵与受控变更日志", "评估某次改动跨层冲击面、查阅历次基线修订单(AMD-*)时必读"),
]


def _doc_header(src_sha: str, doc_title: str, state: dict[str, Any]) -> str:
    meta = state["meta"]
    lock = meta.get("baseline_lock", {})
    lock_str = f"已锁定 ({meta.get('baseline_version', 'v1.0')})" if lock.get("locked") else "草案未锁定"
    return (
        f"<!-- anchorline-source-sha256: {src_sha} -->\n"
        f"<!-- anchorline-doc-sha256: __DOC_HASH__ -->\n"
        f"# {doc_title}\n\n"
        f"> **所属项目**：{meta['project_name']} ｜ **基线状态**：{lock_str} ｜ "
        f"**Revision**：`r{meta.get('revision', 1)}` ｜ **同源渲染**：由 `.anchorline/baseline.json` 自动生成，严禁手改本文档\n\n"
    )


def _seal_doc(raw_md: str) -> str:
    stripped = re.sub(r"<!-- anchorline-doc-sha256: [0-9a-f_A-Z]* -->", "<!-- anchorline-doc-sha256:  -->", raw_md)
    doc_hash = hashlib.sha256(stripped.encode("utf-8")).hexdigest()
    return raw_md.replace("__DOC_HASH__", doc_hash)


def _active_annotations(state: dict[str, Any], target_id: str) -> list[dict[str, Any]]:
    return [
        a
        for a in state.get("annotations", [])
        if isinstance(a, dict) and a.get("active", True) and str(a.get("target_id", "")) == target_id
    ]


def _render_annotations(state: dict[str, Any], target_id: str) -> list[str]:
    anns = _active_annotations(state, target_id)
    if not anns:
        return []
    lines = ["- **生效中人工批注 (`ANN-*`)**："]
    for ann in anns:
        badge = "🔒 must_obey" if ann.get("severity") == "must_obey" else "📝 note"
        lines.append(
            f"  - `{ann.get('id', '')}` [{badge}] {ann.get('content', '')}"
            f"（作者：{ann.get('author', 'owner')} · 更新：{ann.get('updated_at', '')}）"
        )
    return lines


def _render_anti_regression(node: dict[str, Any]) -> list[str]:
    cases = node.get("anti_regression_cases", [])
    lines = ["- **防复发典型反例 (`anti_regression_cases`)**："]
    if not cases:
        lines.append("  - 暂无登记反例（建议至少补齐 1 条历史踩坑场景）")
        return lines
    lines.append("")
    lines.append("| 反例 ID | 触发场景 | 严禁重蹈的禁止行为 | 引入版本 |")
    lines.append("| --- | --- | --- | --- |")
    for idx, case in enumerate(cases, start=1):
        if not isinstance(case, dict):
            case = {}
        # Two historical schemas are both supported:
        #   {case_id, scenario, forbidden_behavior, added_in_version}
        #   {id, title, expected_guard, version}
        case_id = _md_cell(case.get("case_id") or case.get("id") or f"REG-{idx}")
        scenario = _md_cell(case.get("scenario") or case.get("title") or "")
        forbidden = _md_cell(case.get("forbidden_behavior") or "")
        guard = _md_cell(case.get("expected_guard") or "")
        if forbidden and guard and guard not in forbidden:
            forbidden = f"{forbidden}（期望守卫：{guard}）"
        elif not forbidden:
            forbidden = guard
        version_raw = case.get("added_in_version", case.get("version", 1))
        version = str(version_raw if version_raw not in (None, "") else 1).strip()
        if version.lower().startswith("v"):
            version = version[1:]
        lines.append(f"| `{case_id}` | {scenario} | {forbidden} | v{_md_cell(version)} |")
    return lines


def _render_extraction_binding(binding: dict[str, Any], label: str) -> list[str]:
    if not isinstance(binding, dict) or not str(binding.get("path", "")).strip():
        return []
    mode = infer_extraction_mode(binding, str(binding.get("path", "")))
    symbol = str(binding.get("symbol", "")).strip() or str(binding.get("marker", "")).strip() or "-"
    return [f"- **{label}**：mode=`{mode}` · path=`{binding.get('path')}` · symbol=`{symbol}`"]


def _md_cell(value: Any) -> str:
    return str(value if value is not None else "").replace("\r", " ").replace("\n", " ").replace("|", "\\|")


def _render_philosophy(state: dict[str, Any]) -> list[str]:
    """Render the project's own ``product_design_philosophy`` block (empty sub-blocks skipped)."""
    phil = state.get("product_design_philosophy")
    if not isinstance(phil, dict) or not phil:
        return []
    headline = str(phil.get("headline", "")).strip()
    lead = str(phil.get("lead", "")).strip()
    core = phil.get("core_principles")
    core_list = [c for c in core if isinstance(c, dict)] if isinstance(core, list) else []
    policy = phil.get("controlled_evolution_policy")
    policy = policy if isinstance(policy, dict) else {}
    gates = policy.get("gates")
    gate_list = [g for g in gates if isinstance(g, dict)] if isinstance(gates, list) else []
    synth = phil.get("feature_synthesis")
    synth_list = [s for s in synth if isinstance(s, dict)] if isinstance(synth, list) else []

    if not (headline or lead or core_list or policy or synth_list):
        return []

    out = ["\n## 7. 产品设计思路与受控演进 (`product_design_philosophy`)\n"]
    if headline:
        out.append(f"### {headline}\n")
    if lead:
        out.append(f"{lead}\n")
    if core_list:
        out.append("| 原则 ID | 原则名称 | 解决的真实痛点 | 设计做法 |")
        out.append("| --- | --- | --- | --- |")
        for dp in core_list:
            out.append(
                f"| `{_md_cell(dp.get('id', '-'))}` | {_md_cell(dp.get('title', ''))} | "
                f"{_md_cell(dp.get('pain', '-'))} | {_md_cell(dp.get('idea', '-'))} |"
            )
        out.append("")
    if policy:
        badge = str(policy.get("badge", "")).strip()
        p_title = str(policy.get("title", "")).strip()
        summary = str(policy.get("summary", "")).strip()
        if badge or p_title:
            out.append(f"**{p_title or '设计演进治理原则'}**" + (f"（{badge}）" if badge else "") + "\n")
        if summary:
            out.append(f"{summary}\n")
        for idx, gate in enumerate(gate_list, start=1):
            out.append(f"{idx}. **{gate.get('step', f'第 {idx} 步')}**：{gate.get('detail', '')}")
        if gate_list:
            out.append("")
    if synth_list:
        out.append("| 层级 | 全系统功能总结 |")
        out.append("| --- | --- |")
        for row in synth_list:
            out.append(f"| {_md_cell(row.get('layer', '-'))} | {_md_cell(row.get('prose', ''))} |")
        out.append("")
    return out


def _render_node_plain_fields(node: dict[str, Any]) -> list[str]:
    """Render V1.1 plain-language fields for a node, only when the project actually filled them."""
    out: list[str] = []
    summary = str(node.get("plain_summary", "")).strip()
    detail = str(node.get("plain_detail", "")).strip()
    rationale = str(node.get("design_rationale", "")).strip()
    if summary:
        out.append(f"- **白话一句话职责 (`plain_summary`)**：{summary}")
    if detail:
        out.append(f"- **通俗详解 (`plain_detail`)**：{detail}")
    if rationale:
        out.append(f"- **设计初衷 (`design_rationale`)**：{rationale}")
    return out


def check_doc_freshness(doc_path: Path, expected_source_sha: str) -> str:
    if not doc_path.is_file():
        return "missing"
    txt = doc_path.read_text(encoding="utf-8")
    m_src = re.search(r"<!-- anchorline-source-sha256: ([0-9a-f]+) -->", txt)
    m_doc = re.search(r"<!-- anchorline-doc-sha256: ([0-9a-f]+) -->", txt)
    if not m_src or not m_doc:
        return "untracked"
    stripped = re.sub(r"<!-- anchorline-doc-sha256: [0-9a-f]+ -->", "<!-- anchorline-doc-sha256:  -->", txt)
    actual_hash = hashlib.sha256(stripped.encode("utf-8")).hexdigest()
    if actual_hash != m_doc.group(1):
        return "edited"
    if m_src.group(1) != expected_source_sha:
        return "stale"
    return "fresh"


def generate_companion_docs(project_root: str | Path, state: dict[str, Any]) -> dict[str, str]:
    """Generate progressive-disclosure explanatory docs explaining the architecture diagrams & 3D contracts."""
    d_dir = docs_dir(project_root)
    d_dir.mkdir(parents=True, exist_ok=True)
    src_sha = baseline_source_sha256(state)
    metrics = compute_progress_and_direction(state)
    meta = state["meta"]
    focus = state.get("current_focus", {})

    written: dict[str, str] = {}

    # ---------------- README.md (Progressive Disclosure Index) ----------------
    readme_lines = [
        _doc_header(src_sha, f"{meta['project_name']} · 架构图与最高基线文档总索引", state),
        "## 1. 核心架构视图（先看图，再按需读文档）\n",
        f"- **三维分层架构流程图**：[`../diagrams/{FLOWCHART_FILE}`](../diagrams/{FLOWCHART_FILE}) — 展示 `PRD(产品使用逻辑) → FN/WF/PRM(功能·工作流·提示词) → CD(代码模块)` 全链路正交架构。",
        f"- **同源 Mermaid 流程图源码**：[`../diagrams/{FLOWCHART_MMD_FILE}`](../diagrams/{FLOWCHART_MMD_FILE}) — 可直接在 Markdown / Git PR 中预览的 `flowchart TB` 文本图。",
        f"- **最高基线全景思维导图**：[`../diagrams/{MINDMAP_FILE}`](../diagrams/{MINDMAP_FILE}) — 展示项目四象限路线（产品、功能编排、代码架构、禁区红线与里程碑）。",
        f"- **同源 Mermaid 思维导图源码**：[`../diagrams/{MINDMAP_MMD_FILE}`](../diagrams/{MINDMAP_MMD_FILE}) — 四翼可折叠导图的文本镜像。",
        f"- **最近一次改动冲击差异图**：[`../diagrams/{DELTA_FILE}`](../diagrams/{DELTA_FILE}) — 高亮最近一次改动的源码模块及逆向传导的产品/功能影响。",
        "- **实时双端工作台**：侧边栏 MCP App `ui://anchorline/capsule.html` 与本地 Web 大屏总台 `http://127.0.0.1:18920`（按需启动）。\n",
        "## 2. 配套解释文档目录（双向索引校验）\n",
        "| 文档路径 | 核心解释职责 | 何时必须查阅 |",
        "| --- | --- | --- |",
    ]
    for fname, role, when in DOC_MANIFEST:
        readme_lines.append(f"| [`{fname}`](./{fname}) | {role} | {when} |")
    readme_md = _seal_doc("\n".join(readme_lines) + "\n")
    (d_dir / "README.md").write_text(readme_md, encoding="utf-8", newline="\n")
    written["README.md"] = str(d_dir / "README.md")

    # ---------------- 00-SUPREME-BASELINE.md ----------------
    b0 = [
        _doc_header(src_sha, "00 · 最高基线宪章与开发路线 (Supreme Baseline)", state),
        "## 1. 北极星定位与开发主线\n",
        f"- **一句话定义**：{meta.get('one_liner', '')}",
        f"- **最高愿景与主线原则**：{meta.get('vision', '')}",
        f"- **综合完成度**：**{metrics['overall_pct']}%**（其中三线证据齐备已验真：**{metrics['overall_verified_pct']}%**；已实现含待验：**{metrics['overall_implemented_pct']}%**）",
        f"  - 产品维度 (`PRD-*`)：{metrics['dimensions']['product']['score_pct']}%（已验真 {metrics['dimensions']['product']['verified_pct']}%）",
        f"  - 功能维度 (`FN-*`)：{metrics['dimensions']['function']['score_pct']}%（已验真 {metrics['dimensions']['function']['verified_pct']}%）",
        f"  - 代码维度 (`CD-*`)：{metrics['dimensions']['code']['score_pct']}%（已验真 {metrics['dimensions']['code']['verified_pct']}%）\n",
        "## 2. 当前修改焦点与下一步航向\n",
        f"- **当前认领节点**：`{', '.join(focus.get('active_node_ids', [])) or '无'}`",
        f"- **当前修改内容说明**：{focus.get('active_summary', '未声明')}",
        f"- **允许触碰的代码范围**：`{', '.join(focus.get('editing_scope_paths', [])) or '按认领节点耦合推导'}`",
        "- **受牵连耦合面**："
        f"产品 `{', '.join(metrics['focus_coupling']['product_ids']) or '-'}` ｜ "
        f"功能 `{', '.join(metrics['focus_coupling']['function_ids']) or '-'}` ｜ "
        f"工作流 `{', '.join(metrics['focus_coupling']['workflow_ids']) or '-'}` ｜ "
        f"提示词 `{', '.join(metrics['focus_coupling']['prompt_ids']) or '-'}`",
        "- **下一步推进方向**：",
    ]
    for step in focus.get("next_direction", {}).get("immediate_next", []):
        b0.append(f"  1. {step}")
    if metrics["recommended_next"]:
        b0.append("- **拓扑就绪推荐节点**：" + "、".join(f"`{r['id']}` {r['title']}" for r in metrics["recommended_next"]))

    b0.append("\n## 3. 严禁漂移红线与非目标边界 (`BND-*`)\n")
    if state.get("boundaries"):
        b0.append("| ID | 类别 | 红线规则（违反即判定路线漂移） | 自动拦截特征 | 设立依据 |")
        b0.append("| --- | --- | --- | --- | --- |")
        for b in state["boundaries"]:
            pats = ", ".join(f"`{p}`" for p in b.get("forbidden_patterns", [])) or "-"
            b0.append(
                f"| `{b['id']}` | {b.get('category', 'scope_non_goal')} | {b.get('rule', '')} | {pats} | {b.get('rationale', '')} |"
            )
    else:
        b0.append("_暂未登记非目标红线（建议至少补齐 2 条防范围蔓延红线）。_")

    b0.append("\n## 4. 阶段里程碑路线图 (`MS-*`)\n")
    if metrics["milestones"]:
        b0.append("| 里程碑 | 名称 | 状态 | 进度 | 核心目标 | 目标日期 |")
        b0.append("| --- | --- | --- | --- | --- | --- |")
        for ms in metrics["milestones"]:
            b0.append(
                f"| `{ms['id']}` | {ms['title']} | {ms['status']} | {ms['progress_pct']}% ({ms['verified_count']}/{ms['node_count']} 已验) | {ms['goal']} | {ms['target_date'] or '-'} |"
            )
    else:
        b0.append("_暂未划分里程碑。_")

    b0.append("\n## 5. 实验沙盒豁免白名单 (`meta.sandbox_whitelist`)\n")
    sandbox = meta.get("sandbox_whitelist", []) if isinstance(meta.get("sandbox_whitelist"), list) else []
    if sandbox:
        b0.append("以下目录内的临时实验文件不计入业务改动、不参与孤儿文件阻断，可放心用于技术验证：\n")
        b0.append("| 通配路径 | 审计语义 |")
        b0.append("| --- | --- |")
        for pattern in sandbox:
            b0.append(f"| `{pattern}` | 归入 `sandbox_files[]` 温和展示，不触发 `PATH-03` |")
    else:
        b0.append("_未配置沙盒白名单（所有改动均按业务文件严格审计）。_")

    b0.append("\n## 6. 全局最高优先级人工批注 (`GLOBAL · must_obey`)\n")
    global_anns = [
        a
        for a in _active_annotations(state, "GLOBAL")
        if a.get("severity") == "must_obey"
    ]
    if global_anns:
        b0.append("| 批注 ID | 硬约束全文 | 作者 | 更新时间 |")
        b0.append("| --- | --- | --- | --- |")
        for ann in global_anns:
            b0.append(
                f"| `{ann.get('id', '')}` | **{ann.get('content', '')}** | {ann.get('author', '')} | {ann.get('updated_at', '')} |"
            )
    else:
        b0.append("_暂无全局 must_obey 人工批注。_")

    b0.extend(_render_philosophy(state))

    doc0 = _seal_doc("\n".join(b0) + "\n")
    (d_dir / "00-SUPREME-BASELINE.md").write_text(doc0, encoding="utf-8", newline="\n")
    written["00-SUPREME-BASELINE.md"] = str(d_dir / "00-SUPREME-BASELINE.md")

    # ---------------- 01-PRODUCT-USAGE-LOGIC.md ----------------
    b1 = [
        _doc_header(src_sha, "01 · 产品维度规范与使用逻辑图解说明 (`PRD-*`)", state),
        f"本文档对应架构流程图 [`../diagrams/{FLOWCHART_FILE}`](../diagrams/{FLOWCHART_FILE}) 顶层 **L1 产品维度泳道**。"
        "任何代码或功能修改若在未获 `AMD-*` 批准的情况下改变了下述已锁定节点的 `usage_logic`（用户操作序列、系统反馈契约或公共入口），均将被审计器判定为 **`UNAPPROVED_USAGE_DRIFT`**。\n",
    ]
    for p in state.get("product_nodes", []):
        lock_tag = "🔒 已锁定基线" if p.get("locked") else "📝 演进中"
        st_zh = STATUS_LABELS_ZH.get(p.get("status", "planned"), p.get("status", ""))
        b1.append(f"## `{p['id']}` {p.get('title', '')}（v{p.get('version', 1)} · {st_zh} · {lock_tag}）\n")
        b1.extend(_render_node_plain_fields(p))
        b1.append(f"- **目标角色与场景**：{p.get('actor', '用户')} — {p.get('user_goal', '')}")
        b1.append(f"- **交互入口面**：{p.get('entry_surface', '-')}")
        b1.append(f"- **受保护公共入口标识**：{', '.join(f'`{e}`' for e in p.get('public_entrypoints', [])) or '无'}")
        b1.append(f"- **明确非目标**：{'；'.join(p.get('non_goals', [])) or '继承全局红线'}\n")
        b1.append("### 产品使用逻辑契约（User-Observable Usage Logic）\n")
        b1.append("| 步序 | 用户触发动作 (User Action) | 系统必有反馈 (System Response) | 出口状态 (Exit State) |")
        b1.append("| --- | --- | --- | --- |")
        for s in p.get("usage_logic", []):
            b1.append(
                f"| Step {s.get('step', '')} | {s.get('user_action', '')} | {s.get('system_response', '')} | {s.get('exit_state', '')} |"
            )
        b1.append("\n### 验收标准 (Acceptance Criteria)\n")
        for ac in p.get("acceptance_criteria", []):
            b1.append(f"- [x] {ac}" if p.get("status") == "verified" else f"- [ ] {ac}")
        b1.extend(_render_annotations(state, p["id"]))
        b1.append("")

    doc1 = _seal_doc("\n".join(b1) + "\n")
    (d_dir / "01-PRODUCT-USAGE-LOGIC.md").write_text(doc1, encoding="utf-8", newline="\n")
    written["01-PRODUCT-USAGE-LOGIC.md"] = str(d_dir / "01-PRODUCT-USAGE-LOGIC.md")

    # ---------------- 02-FUNCTION-WORKFLOW-PROMPT.md ----------------
    b2 = [
        _doc_header(src_sha, "02 · 功能契约 · 软件工作流(`WF-*`) · 系统提示词(`PRM-*`) 参照手册", state),
        "> **排障与防漂移参照说明**：当你在开发过程中怀疑「原来设计的软件工作流程或系统提示词是不是写错了，或者被某次改动改坏了」时，直接在本手册或运行 `anchorline ref <ID/关键词>` 对照原始基线快照与哈希。\n",
        "## 一、功能能力契约 (`FN-*`)\n",
    ]
    for fn in state.get("function_nodes", []):
        st_zh = STATUS_LABELS_ZH.get(fn.get("status", "planned"), fn.get("status", ""))
        b2.append(f"### `{fn['id']}` {fn.get('title', '')}（v{fn.get('version', 1)} · {st_zh}）\n")
        b2.extend(_render_node_plain_fields(fn))
        b2.append(f"- **能力摘要**：{fn.get('summary', '')}")
        b2.append(
            f"- **三维耦合锚点**：上承产品 `{', '.join(fn.get('product_ids', [])) or '-'}` ｜ "
            f"挂载工作流 `{', '.join(fn.get('workflow_ids', [])) or '-'}` ｜ "
            f"挂载提示词 `{', '.join(fn.get('prompt_ids', [])) or '-'}` ｜ "
            f"下辖代码 `{', '.join(fn.get('code_ids', [])) or '-'}`"
        )
        b2.append(f"- **输入契约**：{'；'.join(fn.get('inputs', [])) if isinstance(fn.get('inputs'), list) else fn.get('inputs', '-')}")
        b2.append(f"- **输出契约**：{'；'.join(fn.get('outputs', [])) if isinstance(fn.get('outputs'), list) else fn.get('outputs', '-')}")
        b2.append(f"- **状态流转**：{'；'.join(fn.get('state_transitions', [])) or '-'}")
        b2.append(f"- **异常与恢复兜底**：{'；'.join(fn.get('failure_recovery', [])) or '-'}")
        b2.extend(_render_annotations(state, fn["id"]))
        b2.append("")

    b2.append("## 二、软件工作流程基线参照 (`WF-*`)\n")
    if state.get("workflows"):
        for wf in state["workflows"]:
            b2.append(
                f"### `{wf['id']}` {wf.get('title', '')}（v{wf.get('version', 1)} · "
                f"快照哈希 `{wf.get('snapshot_sha256', '')[:12]}`）\n"
            )
            b2.append(f"- **触发条件**：{wf.get('trigger', '-')}")
            b2.append(f"- **当初设计初衷 (Design Rationale)**：{wf.get('design_rationale', wf.get('purpose', '-'))}")
            b2.append(f"- **不可破坏不变量 (Invariants)**：{'；'.join(wf.get('invariants', [])) or '-'}")
            src_anc = wf.get("source_anchor", {})
            if src_anc.get("path"):
                b2.extend(_render_extraction_binding(src_anc, "源码锚点提取绑定"))
            b2.extend(_render_anti_regression(wf))
            b2.extend(_render_annotations(state, wf["id"]))
            b2.append("")
            b2.append("| 顺序 | 阶段 ID | 执行主体 | 核心动作 | 守卫条件 (Guard) | 失败分支 (On Fail) | 关联提示词/代码 |")
            b2.append("| --- | --- | --- | --- | --- | --- | --- |")
            for stp in wf.get("steps", []):
                ref_col = " / ".join(x for x in (stp.get("prompt_id", ""), stp.get("code_anchor", "")) if x) or "-"
                b2.append(
                    f"| {stp.get('seq', '')} | `{stp.get('id', '')}` | {stp.get('actor', '')} | "
                    f"{stp.get('action', '')} | {stp.get('guard', '-')} | {stp.get('on_fail', '-')} | `{ref_col}` |"
                )
            b2.append("")
    else:
        b2.append("_当前项目暂未登记独立 `WF-*` 软件工作流快照。_\n")

    b2.append("## 三、系统提示词与 Agent 指令基线参照 (`PRM-*`)\n")
    if state.get("prompts"):
        for prm in state["prompts"]:
            b2.append(
                f"### `{prm['id']}` {prm.get('title', '')}（角色：{prm.get('role', 'agent')} · "
                f"v{prm.get('version', 1)} · SHA256 `{prm.get('content_sha256', '')[:12]}`）\n"
            )
            b2.append(f"- **设计初衷与防坑背景**：{prm.get('design_rationale', prm.get('purpose', '-'))}")
            bind = prm.get("source_binding", {})
            if bind.get("path"):
                b2.extend(_render_extraction_binding(bind, "源码绑定提取模式"))
            b2.append(f"- **输入插槽变量**：`{', '.join(prm.get('input_variables', [])) or '无'}`")
            b2.append(f"- **输出结构契约**：{prm.get('output_contract', '-')}")
            b2.append(f"- **必须保留的语义锚点 (`must_keep_invariants`)**：{'；'.join(f'`{x}`' for x in prm.get('must_keep_invariants', [])) or '-'}")
            b2.append(f"- **严禁出现的诱导/越界词 (`must_never_patterns`)**：{'；'.join(f'`{x}`' for x in prm.get('must_never_patterns', [])) or '-'}")
            b2.extend(_render_anti_regression(prm))
            b2.extend(_render_annotations(state, prm["id"]))
            b2.append("")
            b2.append("```text\n" + prm.get("canonical_text", "").strip() + "\n```\n")
    else:
        b2.append("_当前项目暂未登记独立 `PRM-*` 系统提示词快照。_\n")

    doc2 = _seal_doc("\n".join(b2) + "\n")
    (d_dir / "02-FUNCTION-WORKFLOW-PROMPT.md").write_text(doc2, encoding="utf-8", newline="\n")
    written["02-FUNCTION-WORKFLOW-PROMPT.md"] = str(d_dir / "02-FUNCTION-WORKFLOW-PROMPT.md")

    # ---------------- 03-CODE-ARCHITECTURE-BOUNDARY.md ----------------
    b3 = [
        _doc_header(src_sha, "03 · 代码维度规范与模块解耦边界 (`CD-*`)", state),
        f"本文档对应架构流程图 [`../diagrams/{FLOWCHART_FILE}`](../diagrams/{FLOWCHART_FILE}) 底层 **L3 代码架构泳道**。"
        "静态依赖审计器会自动扫描源码 `import`，凡命中 `forbidden_dependencies` 跨层逆向引用的改动直接判为路径违规。\n",
    ]
    for cd in state.get("code_nodes", []):
        st_zh = STATUS_LABELS_ZH.get(cd.get("status", "planned"), cd.get("status", ""))
        b3.append(f"## `{cd['id']}` {cd.get('title', '')}（分层：`{cd.get('layer', 'domain')}` · {st_zh}）\n")
        b3.extend(_render_node_plain_fields(cd))
        b3.append(f"- **归属路径 (`owned_paths`)**：{', '.join(f'`{p}`' for p in cd.get('owned_paths', [])) or '-'}")
        b3.append(f"- **核心入口符号 (`entrypoints`)**：{', '.join(f'`{e}`' for e in cd.get('entrypoints', [])) or '-'}")
        b3.append(f"- **承接功能节点 (`function_ids`)**：{', '.join(f'`{f}`' for f in cd.get('function_ids', [])) or '由 FN 反向声明'}")
        b3.append(f"- **允许依赖模块**：{', '.join(f'`{d}`' for d in cd.get('allowed_dependencies', [])) or '仅标准库/基础层'}")
        b3.append(f"- **严禁依赖模块 (`forbidden_dependencies`)**：{', '.join(f'`{d}`' for d in cd.get('forbidden_dependencies', [])) or '无特定禁止'}")
        b3.append(f"- **配套测试路径 (`test_paths`)**：{', '.join(f'`{t}`' for t in cd.get('test_paths', [])) or '待补齐'}")
        b3.extend(_render_annotations(state, cd["id"]))
        b3.append("")

    doc3 = _seal_doc("\n".join(b3) + "\n")
    (d_dir / "03-CODE-ARCHITECTURE-BOUNDARY.md").write_text(doc3, encoding="utf-8", newline="\n")
    written["03-CODE-ARCHITECTURE-BOUNDARY.md"] = str(d_dir / "03-CODE-ARCHITECTURE-BOUNDARY.md")

    # ---------------- 04-COUPLING-MATRIX-AND-ADR.md ----------------
    b4 = [
        _doc_header(src_sha, "04 · 代码·功能·产品三维耦合矩阵与受控变更日志", state),
        "## 1. 全链路三维耦合追踪表 (`Product ↔ Function ↔ Workflow/Prompt ↔ Code`)\n",
        "| 产品节点 (PRD) | 功能契约 (FN) | 工作流 / 提示词 (WF / PRM) | 代码模块与归属路径 (CD) | 当前状态 |",
        "| --- | --- | --- | --- | --- |",
    ]
    cd_map = {c["id"]: c for c in state.get("code_nodes", [])}
    prd_map = {p["id"]: p for p in state.get("product_nodes", [])}
    for fn in state.get("function_nodes", []):
        p_cell = "<br>".join(f"`{pid}` {prd_map.get(pid, {}).get('title', '')}" for pid in fn.get("product_ids", [])) or "-"
        wp_list = [f"`{wid}`" for wid in fn.get("workflow_ids", [])] + [f"`{pid}`" for pid in fn.get("prompt_ids", [])]
        wp_cell = ", ".join(wp_list) or "-"
        c_lines = []
        for cid in fn.get("code_ids", []):
            c_obj = cd_map.get(cid, {})
            first_p = (c_obj.get("owned_paths") or [""])[0]
            c_lines.append(f"`{cid}` {c_obj.get('title', '')} (`{first_p}`)")
        c_cell = "<br>".join(c_lines) or "-"
        st_zh = STATUS_LABELS_ZH.get(fn.get("status", "planned"), fn.get("status", ""))
        b4.append(f"| {p_cell} | `{fn['id']}` {fn.get('title', '')} | {wp_cell} | {c_cell} | {st_zh} |")

    b4.append("\n## 2. 待审变更单台账 (`PAMD-*`)\n")
    pamds = state.get("pending_amendments", [])
    if pamds:
        b4.append("| 变更单 ID | 状态 | 目标节点 | 变更原因 | 使用逻辑影响 | 防复发核对 | 申请人 / 时间 | 用户裁决意见 |")
        b4.append("| --- | --- | --- | --- | --- | --- | --- | --- |")
        for pamd in pamds:
            status = str(pamd.get("status", "pending"))
            status_cell = {"pending": "⏳ 待拍板", "approved": "✅ 已批准", "rejected": "❌ 已驳回"}.get(status, status)
            b4.append(
                f"| `{pamd.get('id', '')}` | {status_cell} | `{pamd.get('collection', '')}` / `{pamd.get('target_id', '')}` | "
                f"{pamd.get('reason', '')} | {pamd.get('usage_logic_impact', '')} | "
                f"{pamd.get('regression_check_notes', '') or '-'} | {pamd.get('proposed_by', '')} / {pamd.get('proposed_at', '')} | "
                f"{pamd.get('decision_comment', '') or '-'} |"
            )
    else:
        b4.append("_暂无待审或已裁决的 `PAMD-*` 变更单。_")

    b4.append("\n## 3. 受控基线变更台账 (`AMD-*`)\n")
    if state.get("amendments"):
        b4.append("| 修订单 ID | 版本跃迁 | 变更目标 | 变更原因 | 产品使用逻辑影响说明 | 批准来源 | 时间 |")
        b4.append("| --- | --- | --- | --- | --- | --- | --- |")
        for amd in state["amendments"]:
            b4.append(
                f"| `{amd['id']}` | `{amd.get('baseline_version_from')}` → `{amd.get('baseline_version_to')}` | "
                f"`{', '.join(amd.get('target_ids', []))}` | {amd.get('reason', '')} | "
                f"{amd.get('usage_logic_impact', '')} | {amd.get('approved_by', '')} | {amd.get('approved_at', '')} |"
            )
    else:
        b4.append("_自最高基线锁定以来，尚无基线修订单记录。_")

    b4.append("\n## 4. 三线验证证据台账 (`EVD-*`)\n")
    if state.get("evidence"):
        b4.append("| 证据 ID | 验证轨道 | 覆盖节点 | 执行命令 / 验证方法 | 结果摘要 | 结论 |")
        b4.append("| --- | --- | --- | --- | --- | --- |")
        for evd in state["evidence"][-20:]:
            verdict_s = "PASS" if evd.get("passed") else "FAIL"
            b4.append(
                f"| `{evd['id']}` | `{evd.get('track')}` | `{', '.join(evd.get('target_ids', []))}` | "
                f"`{evd.get('command_or_method', '')}` | {evd.get('result_summary', '')} | **{verdict_s}** |"
            )
    else:
        b4.append("_暂无验证证据记录。_")

    doc4 = _seal_doc("\n".join(b4) + "\n")
    (d_dir / "04-COUPLING-MATRIX-AND-ADR.md").write_text(doc4, encoding="utf-8", newline="\n")
    written["04-COUPLING-MATRIX-AND-ADR.md"] = str(d_dir / "04-COUPLING-MATRIX-AND-ADR.md")

    return written


def check_artifacts_freshness(project_root: str | Path, state: dict[str, Any]) -> dict[str, Any]:
    """Verify freshness & integrity across SVG diagrams, Mermaid sources and explanatory docs."""
    src_sha = baseline_source_sha256(state)
    ddir = diagrams_dir(project_root)
    doc_root = docs_dir(project_root)

    diagram_status = {
        FLOWCHART_FILE: check_svg_freshness(ddir / FLOWCHART_FILE, src_sha),
        MINDMAP_FILE: check_svg_freshness(ddir / MINDMAP_FILE, src_sha),
        DELTA_FILE: check_svg_freshness(ddir / DELTA_FILE, src_sha),
        FLOWCHART_MMD_FILE: check_mmd_freshness(ddir / FLOWCHART_MMD_FILE, src_sha),
        MINDMAP_MMD_FILE: check_mmd_freshness(ddir / MINDMAP_MMD_FILE, src_sha),
    }

    doc_files = ["README.md"] + [fname for fname, _, _ in DOC_MANIFEST]
    doc_status = {fname: check_doc_freshness(doc_root / fname, src_sha) for fname in doc_files}

    # Check bidirectional README index consistency
    readme_file = doc_root / "README.md"
    index_consistent = False
    if readme_file.is_file():
        readme_txt = readme_file.read_text(encoding="utf-8")
        actual_mds = {p.name for p in doc_root.glob("*.md") if p.name != "README.md"}
        expected_mds = {fname for fname, _, _ in DOC_MANIFEST}
        all_linked = all(f"](./{fname})" in readme_txt for fname in expected_mds)
        index_consistent = (actual_mds == expected_mds) and all_linked

    all_fresh = (
        all(v == "fresh" for v in diagram_status.values())
        and all(v == "fresh" for v in doc_status.values())
        and index_consistent
    )
    return {
        "source_sha256": src_sha,
        "all_fresh": all_fresh,
        "diagrams": diagram_status,
        "docs": doc_status,
        "index_consistent": index_consistent,
    }
