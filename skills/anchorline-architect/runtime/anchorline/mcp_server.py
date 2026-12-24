"""Pure-Python Stdio MCP Server + Antigravity MCP App (SEP-1865 ui://) for AnchorLine."""

from __future__ import annotations

import json
import os
import sys
import traceback
from pathlib import Path
from typing import Any

from . import DISPLAY_NAME, __version__
from .audit import audit_project_changes, inspect_references_and_forensics
from .corner_hud import (
    ensure_corner_hud_running,
    read_active_workspace,
    record_session_focus,
    stop_corner_hud,
    write_active_workspace,
)
from .capsule_ui import (
    CAPSULE_MIME_TYPE,
    CAPSULE_RESOURCE_URI,
    build_capsule_bundle,
    render_capsule_html,
)
from .docs_gen import check_artifacts_freshness
from .schema import ID_PREFIXES, compute_progress_and_direction, validate_baseline_state
from .store import (
    BaselineError,
    amend_locked_baseline,
    baseline_exists,
    decide_pending_amendment,
    import_readonly_external_sources,
    init_project_baseline,
    load_baseline,
    lock_supreme_baseline,
    propose_baseline_amendment,
    record_verification_evidence,
    resolve_plugin_data_dir,
    set_annotation_active,
    set_current_focus,
    update_project_metadata,
    upsert_annotation,
    upsert_batch,
    upsert_entity,
)
from .web_hub import ensure_web_hub_running
from .workbench import (
    build_workbench_bundle,
    render_all_project_artifacts,
    render_workbench_html,
)

UI_RESOURCE_URI = CAPSULE_RESOURCE_URI
WORKBENCH_ALIAS_URI = "ui://anchorline/workbench.html"
UI_MIME_TYPE = CAPSULE_MIME_TYPE
SUPPORTED_PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
_LAST_ACTIVE_ROOT: Path | None = None


def _active_ws_state_file() -> Path:
    return resolve_plugin_data_dir() / "active_workspace.json"


def _host_from_env() -> str:
    """Infer the calling host: AGY env markers win, ZCode only when no AGY marker exists."""
    if os.environ.get("ANTIGRAVITY_CONVERSATION_ID", "").strip() or os.environ.get("ANTIGRAVITY_LS_ADDRESS", "").strip():
        return "antigravity"
    if os.environ.get("ZCODE_PROJECT_DIR", "").strip():
        return "zcode"
    return "antigravity"


def _persist_active_root(root: Path) -> None:
    global _LAST_ACTIVE_ROOT
    if not baseline_exists(root):
        return
    _LAST_ACTIVE_ROOT = root
    try:
        write_active_workspace(
            root, True,
            active_session_id=os.environ.get("ANTIGRAVITY_CONVERSATION_ID", "").strip(),
            host=_host_from_env(),
        )
    except Exception:
        pass


def _resolve_root(raw_root: str | None) -> Path:
    if raw_root and str(raw_root).strip():
        r = Path(str(raw_root).strip()).resolve()
        _persist_active_root(r)
        return r
    env_root = os.environ.get("ANCHORLINE_PROJECT_ROOT", "").strip()
    if env_root:
        r = Path(env_root).resolve()
        _persist_active_root(r)
        return r
    cwd_r = Path.cwd().resolve()
    if baseline_exists(cwd_r):
        return cwd_r
    if _LAST_ACTIVE_ROOT is not None and baseline_exists(_LAST_ACTIVE_ROOT):
        return _LAST_ACTIVE_ROOT
    sf = _active_ws_state_file()
    if sf is not None and sf.is_file():
        try:
            saved = json.loads(sf.read_text(encoding="utf-8")).get("project_root", "")
            if saved:
                sr = Path(saved).resolve()
                if baseline_exists(sr):
                    return sr
        except (OSError, json.JSONDecodeError):
            pass
    return cwd_r


def _format_status_markdown(root: Path) -> tuple[str, dict[str, Any]]:
    if not baseline_exists(root):
        msg = (
            f"当前工作区 `{root.as_posix()}` 尚未初始化 AnchorLine 最高基线。\n"
            "- 请调用 `baseline_init` 创建 `.anchorline/baseline.json`；\n"
            "- 若工作区已有 `.project-to-act` 或 `product/*/product.yaml`，可调用 `baseline_import_existing` 只读导入。"
        )
        return msg, {"initialized": False, "project_root": root.as_posix()}

    state = load_baseline(root)
    metrics = compute_progress_and_direction(state)
    freshness = check_artifacts_freshness(root, state)
    meta = state.get("meta", {})
    lock = meta.get("baseline_lock", {})
    focus = state.get("current_focus", {})
    next_dir = focus.get("next_direction", {})

    lines = [
        f"## {meta.get('project_name', root.name)} · 最高基线状态 ({meta.get('baseline_version', 'v0.1-draft')})",
        f"- **基线定锁**: {'LOCKED (' + str(lock.get('constitution_sha256', ''))[:12] + ')' if lock.get('locked') else 'DRAFT (未定锁)'}",
        f"- **综合进度**: **{metrics['overall_pct']}%**（三线已验真 **{metrics['overall_verified_pct']}%** ｜ 已实现 {metrics['overall_implemented_pct']}%）",
        f"  - 产品 (`PRD-*`): {metrics['dimensions']['product']['score_pct']}% (验真 {metrics['dimensions']['product']['verified_pct']}%)",
        f"  - 功能 (`FN-*`): {metrics['dimensions']['function']['score_pct']}% (验真 {metrics['dimensions']['function']['verified_pct']}%)",
        f"  - 代码 (`CD-*`): {metrics['dimensions']['code']['score_pct']}% (验真 {metrics['dimensions']['code']['verified_pct']}%)",
        f"- **当前修改焦点**: `{', '.join(focus.get('active_node_ids', [])) or '未认领'}` — {focus.get('active_summary') or '暂无说明'}",
        f"- **下一步推进方向**: {'；'.join(next_dir.get('immediate_next', [])) or '待补充'}",
        f"- **拓扑推荐下一节点**: {', '.join(r['id'] + ' ' + r['title'] for r in metrics.get('recommended_next', [])) or '无待解锁节点'}",
        f"- **视图与解释文档新鲜度**: {'ALL FRESH' if freshness['all_fresh'] else 'STALE (请运行 baseline_render)'}",
    ]
    payload = {
        "initialized": True,
        "project_root": root.as_posix(),
        "meta": meta,
        "metrics": metrics,
        "current_focus": focus,
        "freshness": freshness,
    }
    return "\n".join(lines), payload


TOOLS_SCHEMA: list[dict[str, Any]] = [
    {
        "name": "open_workbench",
        "title": "打开 AnchorLine 审核焦点驱动三视角基线工作台",
        "description": (
            "打开审核焦点驱动三视角基线工作台（与在线 127.0.0.1:18920 多项目实时写回、离线 "
            ".anchorline/WORKBENCH.html 同源快照完全一致）：一级三视角（1. 本轮重点审核台；"
            "2. 架构全景画布 [架构图与导图 + 双聚光灯]；3. 全量基线底账 [主线进度与航向 / "
            "产品设计思路与三维耦合 / 改动冲击与 Session 追溯 / 参照排障库 / 红线·变更单·证据]）"
            "与全局右侧源码预览抽屉；支持节点白话详情与人工批注。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_root": {
                    "type": "string",
                    "description": "可选项目根目录路径；留空时默认使用当前工作区目录。",
                }
            },
            "required": [],
        },
        "_meta": {
            "ui": {
                "resourceUri": UI_RESOURCE_URI,
            },
        },
    },
    {
        "name": "open_web_canvas",
        "title": "打开本地多项目三视角基线工作台总台",
        "description": (
            "按需后台拉起 127.0.0.1:18920 本地多项目实时总台，渲染与离线 .anchorline/WORKBENCH.html 同源的"
            "审核焦点驱动三视角基线工作台（多项目切换、SSE 实时热刷新、定锁/焦点/PAMD 审批/人工批注 CSRF 写回），"
            "返回带当前项目定位参数的直达 URL，并可选自动打开系统浏览器。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_root": {"type": "string", "description": "项目根目录路径（可选）。"},
                "open_browser": {"type": "boolean", "description": "是否自动在系统浏览器打开，默认 true。"},
            },
            "required": [],
        },
    },
    {
        "name": "open_corner_hud",
        "title": "打开或控制桌面多 Session 跟随 Corner HUD",
        "description": "在桌面右下角以单实例常驻无边框领航卡（M 档 4 列模块热力色块矩阵 + CD ➜ FN ➜ PRD 传导胶囊条、L 档四页签含三列贝塞尔模块改动拓扑、S 紧凑条、Dock 贴边耳标；多 Session 跟随、双刻度进度与 8 关门禁），可切换 m/l/s/pill/popover/dock 形态、按 100~175% 缩放、锁定会话或停止运行。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_root": {"type": "string", "description": "项目根目录路径（可选）。"},
                "mode": {
                    "type": "string",
                    "enum": ["m", "l", "s", "pill", "popover", "dock", "stop"],
                    "description": "目标显示形态（pill 等价 s，popover 等价 l）；stop 表示优雅停止角落状态栏。",
                },
                "zoom": {
                    "type": "integer",
                    "enum": [100, 125, 150, 175],
                    "description": "可选：缩放倍率百分比（100/125/150/175）。",
                },
                "session_id": {"type": "string", "description": "可选：锁定查看的 Session ID（不传则跟随最新活跃会话）。"},
            },
            "required": [],
        },
    },
    {
        "name": "app_refresh_capsule",
        "title": "刷新侧边栏基线舱实时状态",
        "description": "供侧边栏 MCP App 刷新实时进度、焦点、待审单、物理锚点失步与 8 关门禁。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_root": {"type": "string", "description": "项目根目录路径（可选）。"}
            },
            "required": [],
        },
        "_meta": {"ui": {"resourceUri": UI_RESOURCE_URI, "visibility": ["app"]}},
    },
    {
        "name": "app_ensure_web_hub",
        "title": "确保本地 Web 大屏守护进程运行",
        "description": "供 MCP App 调用：确保 127.0.0.1 本地 Web 总台存活并返回带 project 定位参数的直达 URL。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_root": {"type": "string", "description": "项目根目录路径（可选）。"},
                "launch_browser": {"type": "boolean", "description": "是否自动打开系统浏览器，默认 false。"},
            },
            "required": [],
        },
        "_meta": {"ui": {"visibility": ["app"]}},
    },
    {
        "name": "app_refresh_bundle",
        "title": "刷新基线舱实时数据包",
        "description": "兼容旧版 App 的实时数据包刷新入口，等价于 app_refresh_capsule。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_root": {"type": "string", "description": "项目根目录路径（可选）。"},
                "diff_scope": {
                    "type": "string",
                    "enum": ["working", "staged", "commit_range"],
                    "description": "Git 差异扫描范围，默认 working。",
                },
            },
            "required": [],
        },
        "_meta": {"ui": {"resourceUri": UI_RESOURCE_URI, "visibility": ["app"]}},
    },
    {
        "name": "baseline_status",
        "title": "查询项目进度、当前焦点与最高基线状态",
        "description": "读取最高基线进度百分比（综合/验真/产品/功能/代码）、当前认领节点、下一步方向与视图新鲜度。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_root": {"type": "string", "description": "项目根目录路径（可选）。"}
            },
            "required": [],
        },
    },
    {
        "name": "baseline_init",
        "title": "初始化项目最高基线 (.anchorline)",
        "description": (
            "在项目根目录创建 .anchorline/baseline.json，作为防意图漂移的最高开发基线。"
            "PRD-*/FN-* 契约节点支持 invariants / anti_regression_cases / test_anchors 三个 V2.1 刀刃契约槽位。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_name": {"type": "string", "description": "项目名称。"},
                "one_liner": {"type": "string", "description": "一句话核心定位。"},
                "vision": {"type": "string", "description": "最高愿景与主线开发边界说明。"},
                "project_root": {"type": "string", "description": "项目根目录路径（可选）。"},
                "force": {"type": "boolean", "description": "若已存在是否覆盖重置，默认 false。"},
                "sandbox_whitelist": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "可选：实验沙盒白名单通配路径（如 ['scratch/**']），命中文件不参与业务审计。",
                },
                "product_design_philosophy": {
                    "type": "object",
                    "description": (
                        "可选：项目级产品设计思路（headline / lead / core_principles / "
                        "controlled_evolution_policy / feature_synthesis）。"
                    ),
                },
            },
            "required": ["project_name"],
        },
    },
    {
        "name": "baseline_upsert",
        "title": "新增或更新三维基线节点/红线/工作流/提示词",
        "description": (
            "向 boundaries | milestones | product_nodes | function_nodes | code_nodes | workflows | prompts "
            "写入或更新节点。PRD-*/FN-* 支持 invariants / anti_regression_cases / test_anchors 刀刃契约槽位。"
            "注意：已锁定(locked)节点的受保护契约禁止通过此工具静默修改，违者将触发防漂移阻断。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "collection": {
                    "type": "string",
                    "enum": [
                        "boundaries",
                        "milestones",
                        "product_nodes",
                        "function_nodes",
                        "code_nodes",
                        "workflows",
                        "prompts",
                    ],
                    "description": "单条写入时的目标集合名称（批量写入时可省略）。",
                },
                "item": {
                    "type": "object",
                    "description": (
                        "节点对象（若省略 id 将按前缀自动分配递增 ID）。PRD-*/FN-* 支持 V2.1 刀刃契约槽位："
                        "invariants (string[])、anti_regression_cases ({scenario, forbidden_behavior}[])、test_anchors (string[])。"
                    ),
                },
                "batch": {
                    "type": "object",
                    "description": "批量原子写入：{collection: [item, ...], ...}，与 item 二选一。",
                },
                "project_root": {"type": "string", "description": "项目根目录路径（可选）。"},
                "auto_render": {
                    "type": "boolean",
                    "description": "写入后是否立即重绘 SVG/MMD 架构图与解释文档（默认 true）。",
                },
            },
            "required": [],
        },
    },
    {
        "name": "baseline_lock",
        "title": "定锁最高基线宪章指纹",
        "description": "锁定当前所有 PRD/FN/BND/WF/PRM 契约并生成 constitution_sha256，防止后续开发擅自改变意图或产品使用逻辑。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "locked_by": {"type": "string", "description": "定锁责任人或角色，默认 project-owner。"},
                "baseline_version": {"type": "string", "description": "基线版本号，如 v1.0。"},
                "project_root": {"type": "string", "description": "项目根目录路径（可选）。"},
                "auto_render": {"type": "boolean", "description": "定锁后是否重绘全部架构图与文档（默认 true）。"},
            },
            "required": [],
        },
    },
    {
        "name": "baseline_set_focus",
        "title": "声明当前修改内容与下一步方向",
        "description": "开工修改源码前必须调用：声明当前正在推进的节点 ID、修改摘要、允许触碰路径与下一步方向。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "active_node_ids": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "当前认领推进的节点 ID 列表（如 ['PRD-001', 'FN-001', 'CD-001']）。",
                },
                "active_summary": {"type": "string", "description": "当前正在修改什么内容。"},
                "immediate_next": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "紧接着的下一步推进方向列表。",
                },
                "editing_scope_paths": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "可选：允许修改的路径通配列表；不传则根据认领节点耦合关系自动推导。",
                },
                "intent_statement": {"type": "string", "description": "本次修改意图陈述。"},
                "upcoming_milestone_id": {"type": "string", "description": "当前冲刺里程碑 ID（如 MS-01）。"},
                "blockers": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "当前已知阻塞项列表。",
                },
                "session_id": {"type": "string", "description": "可选：会话 ID（默认取环境变量 ANTIGRAVITY_CONVERSATION_ID 或 active_workspace.json）。"},
                "allow_repo_wide": {
                    "type": "boolean",
                    "description": "默认 false；显式允许 editing_scope_paths 使用全仓通配符 '**' / '*'（通常应省略 scope 由节点自动推导）。",
                },
                "project_root": {"type": "string", "description": "项目根目录路径（可选）。"},
                "auto_render": {"type": "boolean", "description": "更新后是否同步重绘视图（默认 true）。"},
            },
            "required": ["active_node_ids", "active_summary"],
        },
    },
    {
        "name": "baseline_audit_change",
        "title": "审计改动冲击面、产品使用逻辑漂移与工作路径合规性",
        "description": (
            "对当前工作区/暂存区/提交范围进行全量三维审计：可视化改了哪些文件与 AST 符号、逆向传导影响了哪些 "
            "CD/FN/WF/PRM/PRD、判定『产品使用逻辑变没变』、逐项核查『8 项工作路径门禁 (PATH-01..08) 合不合格』。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_root": {"type": "string", "description": "项目根目录路径（可选）。"},
                "diff_scope": {
                    "type": "string",
                    "enum": ["working", "staged", "commit_range"],
                    "description": "差异范围：working(默认) | staged | commit_range。",
                },
                "git_ref": {"type": "string", "description": "当 diff_scope=commit_range 时的 Git 范围，默认 HEAD~1..HEAD。"},
                "explicit_files": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "可选显式指定待审计相对路径列表。",
                },
                "record_to_ledger": {"type": "boolean", "description": "是否将该次审计记入 CHG-* 历史台账（默认 false）。"},
                "summary_note": {"type": "string", "description": "本次改动审计备注。"},
                "render_delta": {"type": "boolean", "description": "是否同步刷新 change-delta.svg、SVG/MMD 与配套文档（默认 true）。"},
            },
            "required": [],
        },
    },
    {
        "name": "baseline_lookup_reference",
        "title": "检索软件工作流(WF-*)与系统提示词(PRM-*)基线参照库",
        "description": (
            "当怀疑软件工作流程或系统提示词出错、漂移或需要对照最初设计意图时调用：返回原始基线快照、"
            "设计初衷、不变量契约、历史修订链以及与当前仓库实盘文件的 SHA256/Unified Diff 对比诊断。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "节点 ID（如 WF-001、PRM-001）或关键词；留空返回全部参照项。"},
                "project_root": {"type": "string", "description": "项目根目录路径（可选）。"},
            },
            "required": [],
        },
    },
    {
        "name": "baseline_propose_amendment",
        "title": "提交待审基线变更单 (PAMD-*) 请用户在大屏拍板",
        "description": (
            "当需要调整已锁定的产品使用逻辑、功能契约、边界、软件工作流或系统提示词时，先提交 PAMD-* 待审变更单，"
            "由用户在本机 Web 大屏审批（批准升版或驳回重做）。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "collection": {
                    "type": "string",
                    "enum": ["boundaries", "product_nodes", "function_nodes", "workflows", "prompts", "product_design_philosophy"],
                    "description": "受控修订目标集合。",
                },
                "target_id": {"type": "string", "description": "目标锁定节点 ID。"},
                "proposed_patch": {"type": "object", "description": "拟应用的字段补丁。"},
                "reason": {"type": "string", "description": "变更原因（必填）。"},
                "usage_logic_impact": {"type": "string", "description": "对产品使用逻辑的影响说明（必填）。"},
                "regression_check_notes": {"type": "string", "description": "防复发反例逐条自检说明。"},
                "proposed_by": {"type": "string", "description": "申请人标识，默认 agent。"},
                "project_root": {"type": "string", "description": "项目根目录路径（可选）。"},
            },
            "required": ["collection", "target_id", "proposed_patch", "reason", "usage_logic_impact"],
        },
    },
    {
        "name": "baseline_annotate",
        "title": "新增/修改/归档节点人工批注 (ANN-*)",
        "description": "在任意节点（或 GLOBAL）上新增硬约束/备忘批注，或按 annotation_id 归档/恢复既有批注。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target_id": {"type": "string", "description": "节点 ID 或 GLOBAL。"},
                "content": {"type": "string", "description": "批注全文（归档既有批注时可省略）。"},
                "severity": {"type": "string", "enum": ["must_obey", "note"], "description": "严重级别，默认 must_obey。"},
                "author": {"type": "string", "description": "作者标识，默认 owner。"},
                "annotation_id": {"type": "string", "description": "既有批注 ID（修改或归档时提供）。"},
                "active": {"type": "boolean", "description": "是否生效，默认 true；归档时传 false。"},
                "project_root": {"type": "string", "description": "项目根目录路径（可选）。"},
            },
            "required": ["target_id"],
        },
    },
    {
        "name": "baseline_amend",
        "title": "发起受控最高基线修订单 (AMD-*)",
        "description": (
            "当用户明确批准调整已锁定的产品使用逻辑(PRD-*)、边界(BND-*)、功能契约(FN-*)、软件工作流(WF-*)或"
            "系统提示词(PRM-*)时调用：自动归档旧版快照、递增版本号、写入 AMD-* 审计单并重新定锁。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "collection": {
                    "type": "string",
                    "enum": ["boundaries", "product_nodes", "function_nodes", "workflows", "prompts", "product_design_philosophy"],
                    "description": "受控修订目标集合。",
                },
                "target_id": {"type": "string", "description": "要修订的锁定节点 ID（如 PRD-001 / WF-001 / PRM-001）。"},
                "patch": {"type": "object", "description": "要更新的字段字典。"},
                "reason": {"type": "string", "description": "变更原因说明（必填）。"},
                "usage_logic_impact": {"type": "string", "description": "对产品使用逻辑与上下游耦合的具体影响评估（必填）。"},
                "approved_by": {"type": "string", "description": "批准方标识，默认 user-explicit。"},
                "project_root": {"type": "string", "description": "项目根目录路径（可选）。"},
                "auto_render": {"type": "boolean", "description": "修订后是否立即重绘架构图与解释文档（默认 true）。"},
            },
            "required": ["collection", "target_id", "patch", "reason", "usage_logic_impact"],
        },
    },
    {
        "name": "baseline_configure_meta",
        "title": "受控更新项目元配置（沙盒白名单 / 设计思路 / 定位愿景）",
        "description": (
            "更新项目级元配置。`sandbox_whitelist` 可在已定锁状态下调整（审计范围旋钮）；"
            "`one_liner` / `vision` / `product_design_philosophy` 属于受保护最高基线契约，"
            "定锁后必须走 PAMD-*/AMD-* 受控变更单。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "sandbox_whitelist": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "实验沙盒白名单通配路径（如 ['scratch/**']）；传 [] 表示显式清空。",
                },
                "product_design_philosophy": {
                    "type": "object",
                    "description": "项目级产品设计思路对象（未定锁时可直接更新）。",
                },
                "one_liner": {"type": "string", "description": "一句话核心定位（未定锁时可直接更新）。"},
                "vision": {"type": "string", "description": "最高愿景与主线边界（未定锁时可直接更新）。"},
                "project_root": {"type": "string", "description": "项目根目录路径（可选）。"},
                "auto_render": {"type": "boolean", "description": "更新后是否重绘视图（默认 true）。"},
            },
            "required": [],
        },
    },
    {
        "name": "baseline_record_evidence",
        "title": "登记代码·功能·产品三线实测验真证据 (EVD-*)",
        "description": "记录真实测试命令或视觉验真结论，通过后自动将对应节点晋升为 verified 并更新真实进度百分比。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "track": {
                    "type": "string",
                    "enum": ["code", "function", "product"],
                    "description": "验证轨道：code | function | product。",
                },
                "target_ids": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "本次验证覆盖的节点 ID 列表。",
                },
                "command_or_method": {"type": "string", "description": "实际执行的测试命令或交互验证手段。"},
                "result_summary": {"type": "string", "description": "关键输出与验真结论摘要。"},
                "passed": {"type": "boolean", "description": "是否通过验证（默认 true）。"},
                "artifact_path": {"type": "string", "description": "可选截图或报告相对路径。"},
                "promote_verified": {"type": "boolean", "description": "通过后是否将对应轨道节点标为 verified（默认 true）。"},
                "project_root": {"type": "string", "description": "项目根目录路径（可选）。"},
                "auto_render": {"type": "boolean", "description": "记录后是否同步重绘视图（默认 true）。"},
            },
            "required": ["track", "target_ids", "command_or_method", "result_summary"],
        },
    },
    {
        "name": "baseline_render",
        "title": "同源渲染 SVG 架构流程图、全景思维导图、配套文档与工作台",
        "description": "一键生成/刷新 .anchorline/diagrams/*.svg、*.mmd 与 .anchorline/docs/*.md，并通过 SHA256 新鲜度校验。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_root": {"type": "string", "description": "项目根目录路径（可选）。"}
            },
            "required": [],
        },
    },
    {
        "name": "baseline_import_existing",
        "title": "只读桥接导入 .project-to-act 与 product.yaml",
        "description": "从现有项目的 .project-to-act/docs/project-manager/state.json 或 product/*/product.yaml 只读提取节点建立基线（绝不修改源账本）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_root": {"type": "string", "description": "项目根目录路径（可选）。"},
                "auto_render": {"type": "boolean", "description": "导入后是否立即渲染视图与解释文档（默认 true）。"},
            },
            "required": [],
        },
    },
]


def _ok_result(text: str, structured: dict[str, Any] | None = None) -> dict[str, Any]:
    res: dict[str, Any] = {
        "content": [{"type": "text", "text": text}],
        "isError": False,
    }
    if structured is not None:
        res["structuredContent"] = structured
    return res


def _err_result(message: str) -> dict[str, Any]:
    return {
        "content": [{"type": "text", "text": f"[AnchorLine 阻断/错误] {message}"}],
        "isError": True,
    }


def dispatch_tool_call(name: str, args: dict[str, Any] | None) -> dict[str, Any]:
    params = args or {}
    root = _resolve_root(params.get("project_root"))

    try:
        if name == "open_workbench":
            bundle = build_workbench_bundle(root)
            summary_md, _ = _format_status_markdown(root)
            if os.environ.get("ANCHORLINE_DISABLE_HUD") != "1":
                try:
                    ensure_corner_hud_running(root)
                except Exception:
                    pass
            hint = (
                "已在 Antigravity 右侧边栏装载交互式基线台（支持架构图/导图拖拽缩放、点节点看白话详情、"
                "多轮 Session 差异追溯与产品设计思路审阅）；点击「本地大屏」亦可唤醒 127.0.0.1 实时总台。"
            )
            return _ok_result(summary_md + "\n\n" + hint, structured=bundle)

        if name == "open_corner_hud":
            mode = str(params.get("mode") or "").strip()
            if mode == "stop":
                result = stop_corner_hud()
                return _ok_result("角落状态栏已停止。", structured=result)
            raw_zoom = params.get("zoom")
            try:
                zoom_pct = int(raw_zoom) if raw_zoom not in (None, "") else None
            except (TypeError, ValueError):
                zoom_pct = None
            if zoom_pct not in (None, 100, 125, 150, 175):
                zoom_pct = None
            session_id = str(params.get("session_id") or "").strip() or None
            result = ensure_corner_hud_running(root, show_mode=mode or None, zoom_pct=zoom_pct, session_id=session_id)
            if not result.get("running"):
                return _err_result(f"角落状态栏未能启动：{result.get('reason', 'unknown')}")
            return _ok_result(
                f"角落状态栏已就绪：pid={result.get('pid')}，mode={mode or 'm'}，zoom={zoom_pct or 100}%，"
                f"session={session_id or 'follow'}，project={result.get('project_root', '') or str(root)}。",
                structured=result,
            )

        if name in ("app_refresh_capsule", "app_refresh_bundle"):
            bundle = build_workbench_bundle(root)
            summary_md, _ = _format_status_markdown(root)
            payload = dict(bundle)
            payload["capsule"] = build_capsule_bundle(root)
            return _ok_result(summary_md, structured=payload)

        if name == "open_web_canvas":
            hub = ensure_web_hub_running(root, launch_browser=bool(params.get("open_browser", True)))
            return _ok_result(
                f"本地多项目全景 Web 大屏已就绪：`{hub['url']}`（port {hub['port']}，pid {hub['pid']}）。",
                structured=hub,
            )

        if name == "app_ensure_web_hub":
            hub = ensure_web_hub_running(
                root,
                launch_browser=bool(params.get("launch_browser", False)),
            )
            return _ok_result(
                f"本地 Web 大屏守护已就绪：`{hub['url']}`。",
                structured=hub,
            )

        if name == "baseline_status":
            summary_md, payload = _format_status_markdown(root)
            return _ok_result(summary_md, structured=payload)

        if name == "baseline_init":
            sw = params.get("sandbox_whitelist")
            phil = params.get("product_design_philosophy")
            state = init_project_baseline(
                root,
                project_name=str(params["project_name"]),
                one_liner=str(params.get("one_liner", "")),
                vision=str(params.get("vision", "")),
                force=bool(params.get("force", False)),
                sandbox_whitelist=sw if isinstance(sw, list) else None,
                product_design_philosophy=phil if isinstance(phil, dict) else None,
            )
            rendered = render_all_project_artifacts(root)
            return _ok_result(
                f"已在 `{root.as_posix()}` 初始化最高基线 `{state['meta']['project_name']}`，并生成初始架构图、解释文档与工作台。",
                structured={"meta": state["meta"], "rendered": rendered},
            )

        if name == "baseline_upsert":
            batch = params.get("batch")
            if batch:
                if not isinstance(batch, dict):
                    raise BaselineError("batch 必须是 {collection: [item, ...]} 形式的 JSON 对象")
                out = upsert_batch(root, batch)
                rendered = None
                if params.get("auto_render", True):
                    rendered = render_all_project_artifacts(root)
                counts = {str(k): len(v) for k, v in batch.items() if isinstance(v, list)}
                return _ok_result(
                    "已完成原子批量写入：" + ", ".join(f"`{k}` x{v}" for k, v in counts.items()) + "。",
                    structured={"batch": out, "written_counts": counts, "rendered": bool(rendered)},
                )
            coll = str(params.get("collection") or "")
            if coll not in ID_PREFIXES:
                raise BaselineError(f"不支持的集合: {coll or '(empty)'}")
            item_obj = params.get("item")
            if not isinstance(item_obj, dict):
                raise BaselineError("item 必须是 JSON 对象（或改用 batch 批量写入）")
            _, saved_item = upsert_entity(root, coll, item_obj)
            rendered = None
            if params.get("auto_render", True):
                rendered = render_all_project_artifacts(root)
            return _ok_result(
                f"已写入 `{coll}` 节点 `{saved_item['id']}` ({saved_item.get('title', '')})。",
                structured={"item": saved_item, "rendered": bool(rendered)},
            )

        if name == "baseline_lock":
            state = lock_supreme_baseline(
                root,
                locked_by=str(params.get("locked_by", "project-owner")),
                baseline_version=params.get("baseline_version"),
            )
            rendered = None
            if params.get("auto_render", True):
                rendered = render_all_project_artifacts(root)
            lock_info = state["meta"]["baseline_lock"]
            return _ok_result(
                f"最高基线已定锁：版本 `{lock_info['locked_version']}`，宪章指纹 `{lock_info['constitution_sha256'][:16]}...`。"
                "后续任何对锁定 PRD/FN/BND/WF/PRM 的静默篡改都将被拦截。",
                structured={"baseline_lock": lock_info, "rendered": bool(rendered)},
            )

        if name == "baseline_set_focus":
            state = set_current_focus(
                root,
                active_node_ids=list(params["active_node_ids"]),
                active_summary=str(params["active_summary"]),
                editing_scope_paths=params.get("editing_scope_paths"),
                intent_statement=str(params.get("intent_statement", "")),
                immediate_next=params.get("immediate_next"),
                upcoming_milestone_id=str(params.get("upcoming_milestone_id", "")),
                blockers=params.get("blockers"),
                allow_repo_wide=bool(params.get("allow_repo_wide", False)),
            )
            sid = str(params.get("session_id") or os.environ.get("ANTIGRAVITY_CONVERSATION_ID") or "").strip()
            if not sid:
                try:
                    sid = str(read_active_workspace().get("active_session_id") or "").strip()
                except Exception:
                    sid = ""
            if sid:
                try:
                    record_session_focus(root, sid, state["current_focus"])
                except Exception:
                    pass
            if params.get("auto_render", True):
                render_all_project_artifacts(root)
            focus = state["current_focus"]
            return _ok_result(
                f"已认领当前焦点 `{', '.join(focus['active_node_ids'])}`：{focus['active_summary']}\n"
                f"允许修改路径范围：`{', '.join(focus['editing_scope_paths']) or '未限制'}`",
                structured={"current_focus": focus},
            )

        if name == "baseline_audit_change":
            record = bool(params.get("record_to_ledger", False))
            audit_res = audit_project_changes(
                root,
                diff_scope=str(params.get("diff_scope", "working")),
                git_ref=str(params.get("git_ref", "HEAD~1..HEAD")),
                explicit_files=params.get("explicit_files"),
                record_to_ledger=record,
                summary_note=str(params.get("summary_note", "")),
            )
            if params.get("render_delta", True):
                render_all_project_artifacts(root, live_audit=audit_res)
                # Re-audit PATH-02 freshness if record was false so returned gate view reflects fresh render
                if not record:
                    audit_res = audit_project_changes(
                        root,
                        diff_scope=str(params.get("diff_scope", "working")),
                        git_ref=str(params.get("git_ref", "HEAD~1..HEAD")),
                        explicit_files=params.get("explicit_files"),
                        record_to_ledger=False,
                        summary_note=str(params.get("summary_note", "")),
                    )
            gc = audit_res["gate_counts"]
            imp = audit_res["impacted_nodes"]
            md_lines = [
                f"## 改动冲击与合规审计结论 (`{audit_res['id']}`)",
                f"- **产品使用逻辑判定**: **{audit_res['usage_logic_verdict']}** — {audit_res['usage_logic_verdict_label']}",
                f"- **工作路径合规判定**: **{audit_res['path_compliance_verdict']}** ({gc['pass']}/{gc['total']} PASS, {gc['warn']} WARN, {gc['fail']} FAIL)",
                f"- **变更文件数**: {len(audit_res['changed_files'])} 个",
                f"- **三维受牵连节点**: 代码 `{', '.join(imp['code_ids']) or '-'}` → 功能 `{', '.join(imp['function_ids']) or '-'}` "
                f"(工作流 `{', '.join(imp['workflow_ids']) or '-'}` / 提示词 `{', '.join(imp['prompt_ids']) or '-'}`) → 产品 `{', '.join(imp['product_ids']) or '-'}`",
                "",
                "### 8 项工作路径门禁明细",
            ]
            for g in audit_res["gate_results"]:
                md_lines.append(f"- **[{g['status']}] `{g['id']}` {g['name']}**: {g['detail']}")
            return _ok_result("\n".join(md_lines), structured=audit_res)

        if name == "baseline_lookup_reference":
            ref_res = inspect_references_and_forensics(root, query=str(params.get("query", "")))
            lines = [
                f"## 工作流与系统提示词参照诊断（查询：`{ref_res['query'] or 'ALL'}` · 漂移数：{ref_res['drift_count']}）"
            ]
            for w in ref_res["workflows"]:
                lines.append(
                    f"\n### 工作流 `{w['id']}` {w['title']} (v{w['version']} · `{w['live_status']}`)\n"
                    f"- **当初设计初衷**: {w['design_rationale'] or '-'}\n"
                    f"- **不变量契约**: {'；'.join(w['invariants']) or '-'}\n"
                    f"- **诊断结论**: {w['diagnosis']}"
                )
            for p in ref_res["prompts"]:
                lines.append(
                    f"\n### 系统提示词 `{p['id']}` {p['title']} (v{p['version']} · `{p['live_status']}`)\n"
                    f"- **当初设计初衷**: {p['design_rationale'] or '-'}\n"
                    f"- **绑定源码**: `{p['source_path'] or '未绑定外部文件'}` (基线 SHA `{p['baseline_sha256'][:12]}` / 实盘 SHA `{(p['live_sha256'] or '-')[:12]}`)\n"
                    f"- **必留锚点**: {'；'.join(p['must_keep_invariants']) or '-'}\n"
                    f"- **诊断结论**: {p['diagnosis']}"
                )
                if p.get("unified_diff"):
                    lines.append(f"```diff\n{p['unified_diff']}\n```")
            return _ok_result("\n".join(lines), structured=ref_res)

        if name == "baseline_propose_amendment":
            _, pamd = propose_baseline_amendment(
                root,
                collection=str(params["collection"]),
                target_id=str(params["target_id"]),
                proposed_patch=dict(params["proposed_patch"]),
                reason=str(params["reason"]),
                usage_logic_impact=str(params["usage_logic_impact"]),
                regression_check_notes=str(params.get("regression_check_notes", "")),
                proposed_by=str(params.get("proposed_by", "agent")),
            )
            if params.get("auto_render", True):
                render_all_project_artifacts(root)
            return _ok_result(
                f"已提交待审基线变更单 `{pamd['id']}` 目标 `{pamd['target_id']}`；"
                "请在 AnchorLine Web 大屏「审计与修订审批」页由用户拍板批准升版或驳回重做。",
                structured={"pending_amendment": pamd},
            )

        if name == "baseline_annotate":
            ann_id = str(params.get("annotation_id", "") or "")
            if ann_id and "content" not in params:
                _, ann = set_annotation_active(root, ann_id, bool(params.get("active", True)))
                action = "恢复" if ann.get("active", True) else "归档"
            else:
                _, ann = upsert_annotation(
                    root,
                    target_id=str(params["target_id"]),
                    content=str(params.get("content", "")),
                    severity=str(params.get("severity", "must_obey")),
                    author=str(params.get("author", "owner")),
                    annotation_id=ann_id or None,
                    active=bool(params.get("active", True)),
                )
                action = "更新" if ann_id else "新增"
            if params.get("auto_render", True):
                render_all_project_artifacts(root)
            return _ok_result(
                f"已{action}人工批注 `{ann['id']}` ({ann.get('severity', 'must_obey')}) 于 `{ann['target_id']}`。",
                structured={"annotation": ann},
            )

        if name == "baseline_amend":
            _, amd = amend_locked_baseline(
                root,
                collection=str(params["collection"]),
                target_id=str(params["target_id"]),
                patch=dict(params["patch"]),
                reason=str(params["reason"]),
                usage_logic_impact=str(params["usage_logic_impact"]),
                approved_by=str(params.get("approved_by", "user-explicit")),
            )
            if params.get("auto_render", True):
                render_all_project_artifacts(root)
            return _ok_result(
                f"已完成受控基线修订 `{amd['id']}` (`{amd['baseline_version_from']} -> {amd['baseline_version_to']}`)，"
                f"旧版快照已归档并重签宪章哈希。",
                structured={"amendment": amd},
            )

        if name == "baseline_configure_meta":
            sw = params.get("sandbox_whitelist")
            phil = params.get("product_design_philosophy")
            state = update_project_metadata(
                root,
                sandbox_whitelist=sw if isinstance(sw, list) else None,
                product_design_philosophy=phil if isinstance(phil, dict) else None,
                one_liner=params.get("one_liner") if isinstance(params.get("one_liner"), str) else None,
                vision=params.get("vision") if isinstance(params.get("vision"), str) else None,
            )
            rendered = None
            if params.get("auto_render", True):
                rendered = render_all_project_artifacts(root)
            return _ok_result(
                "已更新项目元配置：沙盒白名单 "
                f"`{state['meta'].get('sandbox_whitelist', [])}`，设计思路已"
                f"{'存在' if isinstance(state.get('product_design_philosophy'), dict) else '未设置'}。",
                structured={
                    "meta": state.get("meta", {}),
                    "product_design_philosophy": state.get("product_design_philosophy", {}),
                    "rendered": bool(rendered),
                },
            )

        if name == "baseline_record_evidence":
            _, evd = record_verification_evidence(
                root,
                track=str(params["track"]),
                target_ids=list(params["target_ids"]),
                command_or_method=str(params["command_or_method"]),
                result_summary=str(params["result_summary"]),
                passed=bool(params.get("passed", True)),
                artifact_path=str(params.get("artifact_path", "")),
                promote_verified=bool(params.get("promote_verified", True)),
            )
            if params.get("auto_render", True):
                render_all_project_artifacts(root)
            return _ok_result(
                f"已登记 `{evd['track']}` 轨道实测证据 `{evd['id']}` -> `{', '.join(evd['target_ids'])}` (passed={evd['passed']})。",
                structured={"evidence": evd},
            )

        if name == "baseline_render":
            out = render_all_project_artifacts(root)
            return _ok_result(
                f"已同源生成全部 SVG 架构流程图、思维导图与 5 份配套解释文档（all_fresh={out['freshness']['all_fresh']}）。"
                "侧边栏基线舱与 Web 大屏读取同一份状态，无需额外静态副本。",
                structured=out,
            )

        if name == "baseline_import_existing":
            imp_out = import_readonly_external_sources(root)
            if params.get("auto_render", True):
                render_all_project_artifacts(root)
            return _ok_result(
                f"已从外部只读源导入基线节点：{json.dumps(imp_out['imported_counts'], ensure_ascii=False)}。",
                structured={"imported_counts": imp_out["imported_counts"]},
            )

        return _err_result(f"未知工具名: {name}")
    except BaselineError as exc:
        return _err_result(str(exc))
    except Exception as exc:
        return _err_result(f"内部执行异常: {exc}")


def handle_jsonrpc_request(req: dict[str, Any]) -> dict[str, Any] | None:
    """Process a single JSON-RPC 2.0 message and return response dict (or None for notifications)."""
    method = req.get("method", "")
    req_id = req.get("id")
    params = req.get("params") or {}

    # Notifications do not carry 'id' and must not receive a response
    if req_id is None:
        return None

    def reply(result: Any) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": req_id, "result": result}

    def reply_err(code: int, message: str) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}

    if method == "initialize":
        client_ver = str(params.get("protocolVersion") or "")
        negotiated = client_ver if client_ver in SUPPORTED_PROTOCOL_VERSIONS else SUPPORTED_PROTOCOL_VERSIONS[0]
        return reply(
            {
                "protocolVersion": negotiated,
                "capabilities": {
                    "tools": {"listChanged": False},
                    "resources": {"subscribe": False, "listChanged": False},
                },
                "serverInfo": {
                    "name": "anchorline",
                    "title": DISPLAY_NAME,
                    "version": __version__,
                },
            }
        )

    if method == "ping":
        return reply({})

    if method == "tools/list":
        return reply({"tools": TOOLS_SCHEMA})

    if method == "tools/call":
        tname = str(params.get("name") or "")
        targs = params.get("arguments") or {}
        return reply(dispatch_tool_call(tname, targs))

    if method == "resources/list":
        return reply(
            {
                "resources": [
                    {
                        "uri": UI_RESOURCE_URI,
                        "name": "AnchorLine 审核焦点驱动三视角基线工作台",
                        "description": (
                            "审核焦点驱动三视角基线工作台（与在线 127.0.0.1:18920 多项目实时写回、离线 "
                            ".anchorline/WORKBENCH.html 同源快照一致）：1. 本轮重点审核台；"
                            "2. 架构全景画布（架构图与导图 + 双聚光灯）；3. 全量基线底账（主线进度与航向 / "
                            "产品设计思路与三维耦合 / 改动冲击与 Session 追溯 / 参照排障库 / 红线·变更单·证据）"
                            "与右侧源码预览抽屉。"
                        ),
                        "mimeType": UI_MIME_TYPE,
                        "_meta": {"ui": {"prefersBorder": False}},
                    }
                ]
            }
        )

    if method == "resources/templates/list":
        return reply({"resourceTemplates": []})

    if method == "resources/read":
        uri = str(params.get("uri") or "")
        if uri in (UI_RESOURCE_URI, WORKBENCH_ALIAS_URI):
            root = _resolve_root(None)
            try:
                bundle = build_workbench_bundle(root)
                html = render_workbench_html(bundle)
            except BaselineError as exc:
                return reply_err(-32000, f"基线读取失败：{exc}（请检查 .anchorline/baseline.json 或重新 init）")
            except Exception as exc:  # pragma: no cover - defensive boundary
                return reply_err(-32000, f"工作台渲染异常：{exc}")
            return reply(
                {
                    "contents": [
                        {
                            "uri": uri,
                            "mimeType": UI_MIME_TYPE,
                            "text": html,
                            "_meta": {"ui": {"prefersBorder": False}},
                        }
                    ]
                }
            )
        return reply_err(-32602, f"Unknown resource URI: {uri}")

    if method == "prompts/list":
        return reply({"prompts": []})

    return reply_err(-32601, f"Method not found: {method}")


def run_stdio_server() -> int:
    """Run MCP stdio server supporting both standard newline-delimited JSON and Content-Length framing."""
    in_stream = sys.stdin.buffer
    out_stream = sys.stdout.buffer

    while True:
        first_line = in_stream.readline()
        if not first_line:
            break
        stripped = first_line.strip()
        if not stripped:
            continue

        use_content_length = False
        raw_body: bytes
        if stripped.lower().startswith(b"content-length:"):
            use_content_length = True
            length = int(stripped.split(b":", 1)[1].strip())
            # Consume remaining headers until empty line
            while True:
                hline = in_stream.readline()
                if not hline or hline in (b"\r\n", b"\n"):
                    break
            raw_body = in_stream.read(length)
        else:
            raw_body = stripped

        try:
            msg = json.loads(raw_body.decode("utf-8"))
        except Exception as exc:
            err_resp = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"Parse error: {exc}"},
            }
            payload = json.dumps(err_resp, ensure_ascii=False).encode("utf-8")
            out_stream.write(payload + b"\n")
            out_stream.flush()
            continue

        try:
            if isinstance(msg, list):
                responses = [r for item in msg if (r := handle_jsonrpc_request(item)) is not None]
                resp_obj: Any = responses if responses else None
            else:
                resp_obj = handle_jsonrpc_request(msg)
        except Exception as exc:
            sys.stderr.write(traceback.format_exc() + "\n")
            sys.stderr.flush()
            resp_obj = {
                "jsonrpc": "2.0",
                "id": msg.get("id") if isinstance(msg, dict) else None,
                "error": {"code": -32603, "message": f"Internal error: {exc}"},
            }

        if resp_obj is not None:
            out_bytes = json.dumps(resp_obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            if use_content_length:
                header = f"Content-Length: {len(out_bytes)}\r\n\r\n".encode("ascii")
                out_stream.write(header + out_bytes)
            else:
                out_stream.write(out_bytes + b"\n")
            out_stream.flush()

    return 0


if __name__ == "__main__":
    raise SystemExit(run_stdio_server())
