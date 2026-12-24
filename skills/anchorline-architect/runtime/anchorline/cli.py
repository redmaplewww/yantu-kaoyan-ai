"""Command-Line Interface & Multi-Agent Plugin Installer for AnchorLine."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any

from . import DISPLAY_NAME, __version__
from .audit import audit_project_changes, inspect_references_and_forensics
from .docs_gen import check_artifacts_freshness
from .mcp_server import run_stdio_server
from .schema import compute_progress_and_direction, validate_baseline_state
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
    set_annotation_active,
    set_current_focus,
    upsert_annotation,
    upsert_entity,
)
from .corner_hud import (
    ensure_corner_hud_running,
    is_pid_alive,
    load_hud_prefs,
    read_active_workspace,
    read_hud_record,
    record_session_focus,
    save_hud_prefs,
    send_hud_command,
    stop_corner_hud,
)
from .web_hub import DEFAULT_PORT, ensure_web_hub_running, read_hub_record
from .workbench import render_all_project_artifacts


def _configure_utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconf = getattr(stream, "reconfigure", None)
        if callable(reconf):
            try:
                reconf(encoding="utf-8", errors="replace")
            except Exception:
                pass


def _split_csv(val: str | None) -> list[str]:
    if not val:
        return []
    return [x.strip() for x in val.split(",") if x.strip()]


def _load_json_arg(inline_json: str | None, file_path: str | None) -> dict[str, Any]:
    raw = ""
    if file_path:
        raw = Path(file_path).read_text(encoding="utf-8")
    elif inline_json:
        raw = inline_json
    else:
        raise BaselineError("必须提供 JSON 字符串或 --file JSON 文件路径")
    obj = json.loads(raw)
    if not isinstance(obj, dict):
        raise BaselineError("输入 JSON 顶层必须是对象 (dict)")
    return obj


def _plugin_bundle_root() -> Path:
    return Path(__file__).resolve().parent.parent


def _copy_clean_tree(src: Path, dst: Path, items: list[str]) -> list[str]:
    copied: list[str] = []
    dst.mkdir(parents=True, exist_ok=True)
    def _ignore_dir_entries(cur_dir: str, names: list[str]) -> set[str]:
        ignored = set(shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo", ".DS_Store", ".agents")(cur_dir, names))
        if ".agents" in names:
            for mname in ("AGENTS.md", "CLAUDE.md"):
                if mname in names:
                    ignored.add(mname)
        return ignored
    for rel in items:
        s = src / rel
        if not s.exists():
            continue
        d = dst / rel
        if s.is_dir():
            if d.exists():
                shutil.rmtree(d)
            shutil.copytree(s, d, ignore=_ignore_dir_entries)
        else:
            d.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(s, d)
        copied.append(rel)
    return copied


def install_plugin_bundle(target: str, custom_dest: str | None = None) -> dict[str, Any]:
    """Install AnchorLine into one or more agent host plugin directories safely.

    Follows host safety rules strictly: never edits ~/.gemini/config/config.json or private host state DBs.
    """
    src_root = _plugin_bundle_root()
    home = Path.home()
    installed: dict[str, str] = {}

    targets = ["antigravity", "skills"] if target == "default" else [target]

    antigravity_items = [
        "plugin.json",
        "mcp_config.json",
        "hooks.json",
        "README.md",
        "assets",
        "rules",
        "skills",
        "agents",
        "scripts",
        "anchorline",
        "hooks/anchorline_hook.py",
        "hooks/anchorline_zcode_hook.py",
    ]

    for t in targets:
        if t == "antigravity":
            dest = Path(custom_dest).resolve() if custom_dest else (home / ".gemini" / "config" / "plugins" / "anchorline")
            _copy_clean_tree(src_root, dest, antigravity_items)
            installed["antigravity"] = dest.as_posix()
        elif t == "skills":
            skills_root = Path(custom_dest).resolve() if custom_dest else (home / ".agents" / "skills")
            skills_root.mkdir(parents=True, exist_ok=True)
            for sdir in ("anchorline-architect", "anchorline-governor"):
                s_src = src_root / "skills" / sdir
                if s_src.is_dir():
                    s_dst = skills_root / sdir
                    if s_dst.exists():
                        shutil.rmtree(s_dst)
                    shutil.copytree(s_src, s_dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
                    # Bundle portable engine inside installed skill scripts fallback
                    _copy_clean_tree(src_root, s_dst / "runtime", ["anchorline", "scripts"])
            installed["skills"] = skills_root.as_posix()
        else:
            raise BaselineError(f"未知安装目标: {t}")

    return {"target": target, "installed": installed}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="anchorline",
        description=f"{DISPLAY_NAME} v{__version__} — AI 开发最高基线 · 三维耦合架构 · 改动漂移与路径合规治理引擎",
    )
    parser.add_argument("--root", default=".", help="目标项目根目录（默认当前目录）")
    sub = parser.add_subparsers(dest="command", required=True)

    # init
    p_init = sub.add_parser("init", help="初始化项目最高基线 (.anchorline/baseline.json)")
    p_init.add_argument("--name", required=True, help="项目名称")
    p_init.add_argument("--one-liner", default="", help="一句话核心定位")
    p_init.add_argument("--vision", default="", help="最高愿景与主线边界")
    p_init.add_argument("--force", action="store_true", help="强制覆盖已有基线")
    p_init.add_argument(
        "--sandbox-whitelist",
        dest="sandbox_whitelist",
        default="",
        help="逗号分隔的实验沙盒白名单通配路径，如 'scratch/**,exp/**'",
    )
    p_init.add_argument(
        "--design-philosophy-file",
        dest="design_philosophy_file",
        default="",
        help="项目级 product_design_philosophy JSON 文件路径（headline/lead/core_principles/...）",
    )

    # status
    p_st = sub.add_parser("status", help="查看当前项目百分比进度、当前修改焦点与下一步方向")
    p_st.add_argument("--json", action="store_true", help="输出 JSON 格式")

    # upsert
    p_up = sub.add_parser("upsert", help="写入或更新三维基线节点/红线/工作流/系统提示词")
    p_up.add_argument(
        "--collection",
        required=True,
        choices=["boundaries", "milestones", "product_nodes", "function_nodes", "code_nodes", "workflows", "prompts"],
    )
    p_up.add_argument("--json", dest="inline_json", help="节点 JSON 字符串")
    p_up.add_argument("--file", dest="json_file", help="节点 JSON 文件路径")
    p_up.add_argument("--no-render", action="store_true", help="跳过自动重绘 SVG 与解释文档")

    # lock
    p_lock = sub.add_parser("lock", help="定锁最高基线宪章指纹 (constitution_sha256)")
    p_lock.add_argument("--by", default="project-owner", help="定锁责任人")
    p_lock.add_argument("--version", default=None, help="基线版本号，如 v1.0")
    p_lock.add_argument("--no-render", action="store_true", help="跳过自动重绘")

    # focus
    p_foc = sub.add_parser("focus", help="声明当前修改内容、认领节点与下一步航向")
    p_foc.add_argument("--nodes", required=True, help="逗号分隔的节点 ID，如 PRD-001,FN-001,CD-001")
    p_foc.add_argument("--summary", required=True, help="当前修改内容摘要")
    p_foc.add_argument("--next", dest="next_steps", action="append", default=[], help="下一步推进项（可重复传入）")
    p_foc.add_argument("--scope", default=None, help="可选逗号分隔的允许修改路径列表")
    p_foc.add_argument("--intent", default="", help="本次开发意图说明")
    p_foc.add_argument("--milestone", default="", help="关联里程碑 ID")
    p_foc.add_argument("--session", default=None, help="可选：会话 ID（默认取 ANTIGRAVITY_CONVERSATION_ID 或 active_workspace.json）")
    p_foc.add_argument("--allow-repo-wide", dest="allow_repo_wide", action="store_true",
                       help="显式允许 editing_scope_paths 使用全仓通配符 '**' / '*'（默认禁止）")
    p_foc.add_argument("--no-render", action="store_true", help="跳过自动重绘")

    # amend
    p_amd = sub.add_parser("amend", help="发起受控基线修订单 (AMD-*) 更新锁定契约并归档历史快照")
    p_amd.add_argument(
        "--collection",
        required=True,
        choices=["boundaries", "product_nodes", "function_nodes", "workflows", "prompts", "product_design_philosophy"],
    )
    p_amd.add_argument("--target", required=True, help="目标锁定节点 ID")
    p_amd.add_argument("--patch", dest="inline_json", help="补丁 JSON 字符串")
    p_amd.add_argument("--patch-file", dest="json_file", help="补丁 JSON 文件路径")
    p_amd.add_argument("--reason", required=True, help="修订原因")
    p_amd.add_argument("--impact", required=True, help="对产品使用逻辑与下游耦合的影响说明")
    p_amd.add_argument("--approved-by", default="user-explicit", help="批准方标识")
    p_amd.add_argument("--no-render", action="store_true", help="跳过自动重绘")

    # propose-amend (PAMD)
    p_pamd = sub.add_parser("propose-amend", help="提交待审基线变更单 (PAMD-*)，由用户在本机 Web 大屏审批")
    p_pamd.add_argument(
        "--collection",
        required=True,
        choices=["boundaries", "product_nodes", "function_nodes", "workflows", "prompts", "product_design_philosophy"],
    )
    p_pamd.add_argument("--target", required=True, help="目标锁定节点 ID")
    p_pamd.add_argument("--patch", dest="inline_json", help="拟应用补丁 JSON 字符串")
    p_pamd.add_argument("--patch-file", dest="json_file", help="拟应用补丁 JSON 文件路径")
    p_pamd.add_argument("--reason", required=True, help="变更原因")
    p_pamd.add_argument("--impact", required=True, help="对产品使用逻辑的影响说明")
    p_pamd.add_argument("--regression-notes", default="", help="防复发反例逐条自检说明")
    p_pamd.add_argument("--by", default="agent", help="申请人标识")
    p_pamd.add_argument("--no-render", action="store_true", help="跳过自动重绘")

    # decide-amend
    p_damd = sub.add_parser("decide-amend", help="批准或驳回待审基线变更单 (PAMD-*)")
    p_damd.add_argument("pamd_id", help="PAMD-* 变更单 ID")
    p_damd.add_argument("--action", required=True, choices=["approve", "reject"], help="批准升版或驳回重做")
    p_damd.add_argument("--comment", default="", help="审批意见")
    p_damd.add_argument("--by", default="user-cli", help="审批人标识")
    p_damd.add_argument("--no-render", action="store_true", help="跳过自动重绘")

    # annotate (ANN)
    p_ann = sub.add_parser("annotate", help="新增/修改/归档节点人工批注 (ANN-*)")
    p_ann.add_argument("--target", default="", help="节点 ID 或 GLOBAL")
    p_ann.add_argument("--content", default="", help="批注全文")
    p_ann.add_argument("--severity", default="must_obey", choices=["must_obey", "note"], help="严重级别")
    p_ann.add_argument("--author", default="owner", help="作者标识")
    p_ann.add_argument("--id", dest="annotation_id", default="", help="既有批注 ID（修改/归档时提供）")
    p_ann.add_argument("--archive", action="store_true", help="归档既有批注（active=false）")
    p_ann.add_argument("--no-render", action="store_true", help="跳过自动重绘")

    # hub
    p_hub = sub.add_parser("hub", help="启动或查询本机 127.0.0.1 多项目全景 Web 大屏")
    p_hub.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"首选端口（默认 {DEFAULT_PORT}，0=系统分配）")
    p_hub.add_argument("--open", action="store_true", help="启动后自动打开系统浏览器")
    p_hub.add_argument("--status", action="store_true", help="仅查询当前守护进程状态，不启动")

    # hud
    p_hud = sub.add_parser("hud", help="管理桌面右下角常驻胶囊状态栏 (Corner HUD)")
    p_hud.add_argument("--status", action="store_true", help="仅查询运行状态，不启动")
    p_hud.add_argument("--stop", action="store_true", help="优雅停止运行中的角落状态栏")
    p_hud.add_argument("--mode", choices=["m", "l", "s", "pill", "popover", "dock"], default=None, help="切换显示形态")
    p_hud.add_argument("--zoom", type=int, choices=[100, 125, 150, 175], default=None, help="缩放倍率百分比")
    p_hud.add_argument("--session", default=None, help="锁定查看的 Session ID")
    p_hud.add_argument("--visibility", choices=["smart", "always"], default=None, help="显隐模式")
    p_hud.add_argument("--json", action="store_true", help="输出 JSON 格式")

    # evidence
    p_evd = sub.add_parser("evidence", help="记录代码·功能·产品三线实测验真证据 (EVD-*)")
    p_evd.add_argument("--track", required=True, choices=["code", "function", "product"])
    p_evd.add_argument("--targets", required=True, help="逗号分隔的目标节点 ID")
    p_evd.add_argument("--cmd", required=True, help="执行的验证命令或实测方法")
    p_evd.add_argument("--summary", required=True, help="验证输出结论摘要")
    p_evd.add_argument("--artifact", default="", help="证据截图或报告相对路径")
    p_evd.add_argument("--fail", action="store_true", help="标记该次验证未通过")
    p_evd.add_argument("--no-promote", action="store_true", help="不自动将节点晋升为 verified")
    p_evd.add_argument("--no-render", action="store_true", help="跳过自动重绘")

    # audit
    p_aud = sub.add_parser("audit", help="可视化改动内容、核查产品使用逻辑漂移与 8 项工作路径合规门禁")
    p_aud.add_argument("--scope", default="working", choices=["working", "staged", "commit_range"])
    p_aud.add_argument("--git-ref", default="HEAD~1..HEAD", help="commit_range 时的 Git 引用范围")
    p_aud.add_argument("--files", default=None, help="显式逗号分隔文件路径列表")
    p_aud.add_argument("--record", action="store_true", help="将审计结果写入 CHG-* 台账")
    p_aud.add_argument("--note", default="", help="审计摘要备注")
    p_aud.add_argument("--no-render", action="store_true", help="跳过刷新 change-delta.svg、SVG/MMD 与配套文档")
    p_aud.add_argument("--strict", action="store_true", help="若路径判定为 NON_COMPLIANT_DRIFT_BLOCKED 则返回退出码 2")
    p_aud.add_argument("--json", action="store_true", help="输出 JSON 格式")

    # ref
    p_ref = sub.add_parser("ref", help="查询软件工作流(WF-*)与系统提示词(PRM-*)参照库及实盘漂移 Diff")
    p_ref.add_argument("query", nargs="?", default="", help="节点 ID 或检索关键词")
    p_ref.add_argument("--json", action="store_true", help="输出 JSON 格式")

    # render
    sub.add_parser("render", help="同源生成 SVG 流程图、全景思维导图、MMD 与 5 份配套解释文档")

    # check
    p_chk = sub.add_parser("check", help="执行基线结构完整性、文档/SVG 新鲜度与 8 项路径门禁体检")
    p_chk.add_argument("--strict", action="store_true", help="存在 FAIL 或非 fresh 项时返回非零退出码")
    p_chk.add_argument("--json", action="store_true", help="输出 JSON 格式")

    # import-external
    p_imp = sub.add_parser("import-external", help="只读桥接导入 .project-to-act 与 product/*/product.yaml")
    p_imp.add_argument("--no-render", action="store_true", help="跳过自动重绘")

    # install-plugin
    p_ins = sub.add_parser("install-plugin", help="安装 AnchorLine 插件到各 Agent 宿主目录")
    p_ins.add_argument(
        "--target",
        default="default",
        choices=["default", "antigravity", "skills"],
        help="安装目标宿主（default = antigravity + skills）",
    )
    p_ins.add_argument("--dest", default=None, help="可选自定义输出目录")

    # install-zcode-hooks
    p_zh = sub.add_parser(
        "install-zcode-hooks",
        help="安装/卸载 ZCode 会话 Hook（会话记账 + 胶囊无条件跟随 + PreToolUse 守卫）",
    )
    p_zh.add_argument("--scope", choices=["user", "workspace"], default="user", help="安装范围（默认用户级）")
    p_zh.add_argument("--uninstall", action="store_true", help="仅移除 AnchorLine Hook 条目，保留其它 Agent Hook")
    p_zh.add_argument("--dry-run", action="store_true", help="只计算将写入的配置，不落盘")
    p_zh.add_argument("--json", action="store_true", help="输出 JSON 格式")

    # zcode-doctor
    p_zd = sub.add_parser("zcode-doctor", help="诊断 ZCode Hook、DB/LevelDB 与前台会话匹配")
    p_zd.add_argument("--json", action="store_true", help="输出 JSON 格式")

    # mcp
    sub.add_parser("mcp", help="启动 Stdio MCP Server (含 ui://anchorline/capsule.html 侧边栏应用视图)")

    return parser


def main(argv: list[str] | None = None) -> int:
    args_list = list(sys.argv[1:] if argv is None else argv)
    if args_list == ["mcp"] or (len(args_list) >= 1 and args_list[-1] == "mcp"):
        return run_stdio_server()

    _configure_utf8_stdio()
    parser = build_parser()
    args = parser.parse_args(args_list)
    root = Path(args.root).resolve()

    try:
        if args.command == "init":
            sandbox_raw = str(getattr(args, "sandbox_whitelist", "") or "").strip()
            sw = [p.strip() for p in sandbox_raw.split(",") if p.strip()] if sandbox_raw else None
            philosophy = None
            phil_file = str(getattr(args, "design_philosophy_file", "") or "").strip()
            if phil_file:
                phil_path = Path(phil_file).expanduser()
                try:
                    philosophy = json.loads(phil_path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError) as exc:
                    print(f"[ERROR] 读取产品设计思路文件失败：{phil_path} ({exc})", file=sys.stderr)
                    return 1
                if not isinstance(philosophy, dict):
                    print("[ERROR] 产品设计思路文件顶层必须是 JSON 对象", file=sys.stderr)
                    return 1
            state = init_project_baseline(
                root,
                project_name=args.name,
                one_liner=args.one_liner,
                vision=args.vision,
                force=args.force,
                sandbox_whitelist=sw,
                product_design_philosophy=philosophy,
            )
            out = render_all_project_artifacts(root)
            print(f"[OK] 已初始化最高基线：{state['meta']['project_name']} -> {(root / '.anchorline').as_posix()}")
            print(f"[OK] 已生成架构图/导图：{list(out['diagrams'].keys())}，配套文档 {len(out['docs'])} 份")
            return 0

        if args.command == "status":
            if not baseline_exists(root):
                if args.json:
                    print(json.dumps({"initialized": False, "project_root": root.as_posix()}, ensure_ascii=False, indent=2))
                else:
                    print(f"[未初始化] {root.as_posix()} 下未发现 .anchorline/baseline.json")
                return 1
            state = load_baseline(root)
            metrics = compute_progress_and_direction(state)
            fresh = check_artifacts_freshness(root, state)
            if args.json:
                print(
                    json.dumps(
                        {
                            "initialized": True,
                            "meta": state["meta"],
                            "metrics": metrics,
                            "current_focus": state.get("current_focus", {}),
                            "freshness": fresh,
                        },
                        ensure_ascii=False,
                        indent=2,
                    )
                )
                return 0
            meta = state["meta"]
            lock = meta.get("baseline_lock", {})
            foc = state.get("current_focus", {})
            print(f"=== {meta['project_name']} · 最高基线状态 ({meta.get('baseline_version')}) ===")
            print(f"定锁状态 : {'LOCKED (' + lock.get('constitution_sha256', '')[:12] + ')' if lock.get('locked') else 'DRAFT (未定锁)'}")
            print(
                f"综合进度 : {metrics['overall_pct']}% (三线已验真 {metrics['overall_verified_pct']}% | "
                f"PRD {metrics['dimensions']['product']['score_pct']}% / "
                f"FN {metrics['dimensions']['function']['score_pct']}% / "
                f"CD {metrics['dimensions']['code']['score_pct']}%)"
            )
            print(f"当前焦点 : {', '.join(foc.get('active_node_ids', [])) or '无'} — {foc.get('active_summary') or '未声明'}")
            print(f"下一步向 : {'；'.join(foc.get('next_direction', {}).get('immediate_next', [])) or '待补充'}")
            print(f"视图同步 : {'ALL FRESH' if fresh['all_fresh'] else 'STALE (请运行 anchorline render)'}")
            return 0

        if args.command == "upsert":
            item_obj = _load_json_arg(args.inline_json, args.json_file)
            _, saved_item = upsert_entity(root, args.collection, item_obj)
            if not args.no_render:
                render_all_project_artifacts(root)
            print(f"[OK] 已写入 {args.collection}: {saved_item['id']} ({saved_item.get('title', '')})")
            return 0

        if args.command == "lock":
            state = lock_supreme_baseline(root, locked_by=args.by, baseline_version=args.version)
            if not args.no_render:
                render_all_project_artifacts(root)
            lk = state["meta"]["baseline_lock"]
            print(f"[LOCKED] 最高基线已定锁：{lk['locked_version']} | SHA256={lk['constitution_sha256']}")
            return 0

        if args.command == "focus":
            nodes = _split_csv(args.nodes)
            scopes = _split_csv(args.scope) if args.scope is not None else None
            state = set_current_focus(
                root,
                active_node_ids=nodes,
                active_summary=args.summary,
                editing_scope_paths=scopes,
                intent_statement=args.intent,
                immediate_next=args.next_steps or None,
                upcoming_milestone_id=args.milestone,
                allow_repo_wide=bool(getattr(args, "allow_repo_wide", False)),
            )
            sid = str(args.session or os.environ.get("ANTIGRAVITY_CONVERSATION_ID") or "").strip()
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
            if not args.no_render:
                render_all_project_artifacts(root)
            foc = state["current_focus"]
            print(f"[FOCUS] 已认领节点 {', '.join(foc['active_node_ids'])}: {foc['active_summary']}")
            return 0

        if args.command == "amend":
            patch_obj = _load_json_arg(args.inline_json, args.json_file)
            _, amd = amend_locked_baseline(
                root,
                collection=args.collection,
                target_id=args.target,
                patch=patch_obj,
                reason=args.reason,
                usage_logic_impact=args.impact,
                approved_by=args.approved_by,
            )
            if not args.no_render:
                render_all_project_artifacts(root)
            print(f"[AMENDED] {amd['id']}: {amd['target_ids']} ({amd['baseline_version_from']} -> {amd['baseline_version_to']})")
            return 0

        if args.command == "propose-amend":
            patch_obj = _load_json_arg(args.inline_json, args.json_file)
            _, pamd = propose_baseline_amendment(
                root,
                collection=args.collection,
                target_id=args.target,
                proposed_patch=patch_obj,
                reason=args.reason,
                usage_logic_impact=args.impact,
                regression_check_notes=args.regression_notes,
                proposed_by=args.by,
            )
            if not args.no_render:
                render_all_project_artifacts(root)
            print(f"[PAMD] {pamd['id']} -> {pamd['target_id']} 已提交待审；请在本机 Web 大屏审批。")
            return 0

        if args.command == "decide-amend":
            _, decision = decide_pending_amendment(
                root,
                args.pamd_id,
                action=args.action,
                comment=args.comment,
                decided_by=args.by,
            )
            if not args.no_render:
                render_all_project_artifacts(root)
            status = decision.get("status", args.action)
            print(f"[PAMD {status.upper()}] {decision.get('id', args.pamd_id)}")
            return 0

        if args.command == "annotate":
            if args.annotation_id and not args.content:
                _, ann = set_annotation_active(root, args.annotation_id, not args.archive)
            else:
                _, ann = upsert_annotation(
                    root,
                    target_id=args.target or "GLOBAL",
                    content=args.content,
                    severity=args.severity,
                    author=args.author,
                    annotation_id=args.annotation_id or None,
                    active=not args.archive,
                )
            if not args.no_render:
                render_all_project_artifacts(root)
            print(f"[ANN] {ann['id']} -> {ann['target_id']} ({ann.get('severity')}, active={ann.get('active', True)})")
            return 0

        if args.command == "hub":
            if args.status:
                rec = read_hub_record()
                if not rec:
                    print("[HUB] 未发现运行中的 Web 大屏记录 (hub.json)")
                    return 1
                print(json.dumps(rec, ensure_ascii=False, indent=2))
                return 0
            hub = ensure_web_hub_running(root, preferred_port=args.port, launch_browser=args.open)
            print(f"[HUB] {hub['url']} (port={hub['port']}, pid={hub['pid']}, started={hub['started']})")
            return 0

        if args.command == "hud":
            rec = read_hud_record()
            pid = int(rec.get("pid", 0) or 0)
            running = pid > 0 and is_pid_alive(pid)

            if args.stop:
                result = stop_corner_hud()
                if args.json:
                    print(json.dumps(result, ensure_ascii=False, indent=2))
                else:
                    print(
                        f"[HUD] 已停止角落状态栏 (pid={result.get('pid', 0)}, "
                        f"terminated={result.get('terminated', False)})"
                    )
                return 0

            if args.status:
                payload = {
                    "ok": True,
                    "running": running,
                    "pid": pid if running else 0,
                    "backend": str(rec.get("backend", "")) if running else "",
                    "project_root": str(rec.get("project_root", "")) if running else "",
                    "started_at": str(rec.get("started_at", "")) if running else "",
                    "prefs": load_hud_prefs(),
                }
                if args.json:
                    print(json.dumps(payload, ensure_ascii=False, indent=2))
                elif running:
                    print(
                        f"[HUD] 运行中 (pid={pid}, backend={payload['backend']}, "
                        f"project={payload['project_root'] or '-'})"
                    )
                else:
                    print("[HUD] 未运行")
                return 0

            if args.mode or args.visibility or args.zoom or args.session:
                patch: dict[str, Any] = {}
                if args.mode:
                    patch["view_mode"] = args.mode
                if args.visibility:
                    patch["visibility_mode"] = args.visibility
                if args.zoom:
                    patch["zoom_pct"] = int(args.zoom)
                prefs = save_hud_prefs(patch) if patch else load_hud_prefs()
                if running:
                    controls: dict[str, Any] = {}
                    if args.mode:
                        controls["mode"] = args.mode
                    if args.zoom:
                        controls["zoom_pct"] = int(args.zoom)
                    if args.session:
                        controls["session_id"] = args.session
                    if controls:
                        send_hud_command("apply_controls", **controls)
                    if args.visibility:
                        send_hud_command("set_visibility", mode=args.visibility)
                    result: dict[str, Any] = {"ok": True, "running": True, "pid": pid, "spawned": False, "prefs": prefs}
                else:
                    result = ensure_corner_hud_running(
                        root,
                        show_mode=args.mode,
                        visibility_mode=args.visibility,
                        zoom_pct=args.zoom,
                        session_id=args.session,
                    )
                    result["prefs"] = prefs
                if args.json:
                    print(json.dumps(result, ensure_ascii=False, indent=2))
                else:
                    print(
                        f"[HUD] mode={prefs.get('view_mode')} zoom={prefs.get('zoom_pct')}% "
                        f"visibility={prefs.get('visibility_mode')} session={args.session or 'follow'} "
                        f"running={result.get('running', False)} pid={result.get('pid', 0)}"
                    )
                return 0

            hud = ensure_corner_hud_running(root)
            if args.json:
                print(json.dumps(hud, ensure_ascii=False, indent=2))
            elif hud.get("running"):
                print(
                    f"[HUD] 运行中 (pid={hud.get('pid')}, spawned={hud.get('spawned', False)}, "
                    f"project={hud.get('project_root') or '-'})"
                )
            else:
                print(f"[HUD] 未启动：{hud.get('reason', 'unknown')}")
            return 0

        if args.command == "evidence":
            targets = _split_csv(args.targets)
            _, evd = record_verification_evidence(
                root,
                track=args.track,
                target_ids=targets,
                command_or_method=args.cmd,
                result_summary=args.summary,
                passed=not args.fail,
                artifact_path=args.artifact,
                promote_verified=not args.no_promote,
            )
            if not args.no_render:
                render_all_project_artifacts(root)
            print(f"[EVIDENCE] {evd['id']} ({evd['track']}) -> {', '.join(evd['target_ids'])} passed={evd['passed']}")
            return 0

        if args.command == "audit":
            exp_files = _split_csv(args.files) if args.files is not None else None
            aud = audit_project_changes(
                root,
                diff_scope=args.scope,
                git_ref=args.git_ref,
                explicit_files=exp_files,
                record_to_ledger=args.record,
                summary_note=args.note,
            )
            if not args.no_render:
                render_all_project_artifacts(root, live_audit=aud)
                if not args.record:
                    aud = audit_project_changes(
                        root,
                        diff_scope=args.scope,
                        git_ref=args.git_ref,
                        explicit_files=exp_files,
                        record_to_ledger=False,
                        summary_note=args.note,
                    )
            if args.json:
                print(json.dumps(aud, ensure_ascii=False, indent=2))
            else:
                gc = aud["gate_counts"]
                print(f"=== 改动冲击与路径合规审计 ({aud['id']}) ===")
                print(f"变更文件数       : {len(aud['changed_files'])}")
                print(f"产品使用逻辑判定 : {aud['usage_logic_verdict']} — {aud['usage_logic_verdict_label']}")
                print(f"工作路径合规判定 : {aud['path_compliance_verdict']} ({gc['pass']}/{gc['total']} PASS, {gc['warn']} WARN, {gc['fail']} FAIL)")
                for g in aud["gate_results"]:
                    print(f"  [{g['status']:4s}] {g['id']} {g['name']}: {g['detail']}")
            if args.strict and aud["path_compliance_verdict"] == "NON_COMPLIANT_DRIFT_BLOCKED":
                return 2
            return 0

        if args.command == "ref":
            res = inspect_references_and_forensics(root, query=args.query)
            if args.json:
                print(json.dumps(res, ensure_ascii=False, indent=2))
                return 0
            print(f"=== 软件工作流与系统提示词基线参照库 (漂移数: {res['drift_count']}) ===")
            for w in res["workflows"]:
                print(f"\n[WF] {w['id']} {w['title']} (v{w['version']} | {w['live_status']})")
                print(f"  初衷 : {w['design_rationale']}")
                print(f"  诊断 : {w['diagnosis']}")
            for p in res["prompts"]:
                print(f"\n[PRM] {p['id']} {p['title']} (v{p['version']} | {p['live_status']})")
                print(f"  初衷 : {p['design_rationale']}")
                print(f"  路径 : {p['source_path'] or '内置快照'} (基线={p['baseline_sha256'][:12]} / 实盘={(p['live_sha256'] or '-')[:12]})")
                print(f"  诊断 : {p['diagnosis']}")
                if p.get("unified_diff"):
                    print(p["unified_diff"])
            return 0

        if args.command == "render":
            out = render_all_project_artifacts(root)
            print(f"[OK] 已生成流程图/导图/差异图：{list(out['diagrams'].keys())}")
            print(f"[OK] 已生成配套解释文档：{list(out['docs'].keys())}")
            print(f"[OK] 全部产物同源保鲜：all_fresh={out['freshness']['all_fresh']}")
            return 0

        if args.command == "check":
            state = load_baseline(root)
            errs, warns = validate_baseline_state(state)
            fresh = check_artifacts_freshness(root, state)
            aud = audit_project_changes(root, diff_scope="working", record_to_ledger=False)
            report = {
                "schema_errors": errs,
                "schema_warnings": warns,
                "freshness": fresh,
                "path_compliance_verdict": aud["path_compliance_verdict"],
                "usage_logic_verdict": aud["usage_logic_verdict"],
                "gate_counts": aud["gate_counts"],
                "gate_results": aud["gate_results"],
            }
            if args.json:
                print(json.dumps(report, ensure_ascii=False, indent=2))
            else:
                print(f"Schema Errors   : {len(errs)}")
                print(f"All Views Fresh : {fresh['all_fresh']} (Index Consistent={fresh['index_consistent']})")
                print(f"Usage Logic     : {aud['usage_logic_verdict']}")
                print(f"Path Compliance : {aud['path_compliance_verdict']} ({aud['gate_counts']['pass']}/8 PASS)")
            if args.strict and (errs or not fresh["all_fresh"] or aud["path_compliance_verdict"] == "NON_COMPLIANT_DRIFT_BLOCKED"):
                return 2
            return 0

        if args.command == "import-external":
            imp = import_readonly_external_sources(root)
            if not args.no_render:
                render_all_project_artifacts(root)
            print(f"[OK] 已只读导入外部项目治理源：{json.dumps(imp['imported_counts'], ensure_ascii=False)}")
            return 0

        if args.command == "install-zcode-hooks":
            from .zcode_hooks_install import hook_script_path, install as install_zcode_hooks, plugin_root

            plugin_installed = False
            if not args.uninstall and not args.dry_run and not os.environ.get("ANCHORLINE_ZCODE_PLUGIN_DIR", "").strip():
                # Always refresh the full bundle on real hosts so upgrades do not leave stale hooks.
                install_plugin_bundle("default")
                plugin_installed = hook_script_path().is_file()
            res = install_zcode_hooks(
                scope=args.scope, root=root, uninstall=args.uninstall,
                dry_run=args.dry_run, plugin_installed=plugin_installed,
            )
            if not res.get("plugin_installed") and not args.uninstall and not args.dry_run:
                res["plugin_installed"] = hook_script_path().is_file()
            if args.json:
                print(json.dumps(res, ensure_ascii=False, indent=2))
            else:
                print(
                    f"[ZCODE] scope={res['scope']} installed={res['installed']} "
                    f"plugin_installed={res['plugin_installed']} dry_run={res['dry_run']}"
                )
                print(f"  hook: {res['hook_script']}")
                for item in res.get("files", []):
                    print(f"  - {item['path']} anchorline_hooks={item.get('anchorline_hooks', 0)}")
            return 0

        if args.command == "zcode-doctor":
            from .zcode_hooks_install import zcode_doctor

            report = zcode_doctor(root)
            if args.json:
                print(json.dumps(report, ensure_ascii=False, indent=2))
            else:
                print(f"=== ZCode Hook 体检：{'OK' if report['ok'] else 'ATTENTION'} ===")
                for check in report["checks"]:
                    print(f"  [{'OK' if check['ok'] else 'WARN'}] {check['name']}: {check['detail']}")
            return 0

        if args.command == "install-plugin":
            res = install_plugin_bundle(args.target, args.dest)
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0

        return 1
    except BaselineError as exc:
        sys.stderr.write(f"[AnchorLine 阻断] {exc}\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
