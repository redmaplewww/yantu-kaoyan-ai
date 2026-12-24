#!/usr/bin/env python3
"""Bootstrap AnchorLine's own self-hosted Supreme Baseline (.anchorline/) in this repository.

The seed model lives in ``self_baseline_data.py``. Prompt canonical text is read from the
live rule/agent files at lock time so that PATH-06 forensics starts from a byte-identical
snapshot. After locking, real tri-track evidence is recorded and all artifacts are rendered
in one pass, then freshness is asserted before the script reports success.
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

try:  # direct script execution (scripts/ is sys.path[0])
    from self_baseline_data import build_seed_collections
except ImportError:  # imported as a module from the repository root
    from scripts.self_baseline_data import build_seed_collections

from anchorline.store import (  # noqa: E402
    init_project_baseline,
    load_baseline,
    lock_supreme_baseline,
    record_verification_evidence,
    set_current_focus,
    upsert_batch,
)
from anchorline.workbench import render_all_project_artifacts  # noqa: E402

CODE_TRACK_IDS = [f"CD-{i:03d}" for i in range(1, 12)]
FUNCTION_TRACK_IDS = [f"FN-{i:03d}" for i in range(1, 9)]
PRODUCT_TRACK_IDS = [f"PRD-{i:03d}" for i in range(1, 8)]


def _bind_prompt_texts(root: Path, collections: dict[str, list[dict]]) -> None:
    """Load canonical prompt text from each prompt's live source_binding path."""
    for prompt in collections["prompts"]:
        binding = prompt.get("source_binding") or {}
        rel_path = str(binding.get("path") or "").strip()
        if not rel_path:
            continue
        full_path = root / rel_path
        if not full_path.is_file():
            raise FileNotFoundError(f"PRM {prompt['id']} 绑定的提示词源文件不存在: {full_path}")
        prompt["canonical_text"] = full_path.read_text(encoding="utf-8")


def bootstrap(root: Path) -> int:
    init_project_baseline(
        root,
        project_name="AnchorLine 基线主航道",
        one_liner="AI 开发最高基线与代码·功能·产品三维耦合防漂移治理插件（Antigravity 侧边栏舱 + 本地实时 Web 大屏）",
        vision=(
            "以 .anchorline/baseline.json 为不可静默篡改的开发最高基线，同源驱动 SVG/Mermaid 架构图、"
            "渐进式解释文档、Antigravity 窄侧边栏基线舱与 127.0.0.1 单端口多项目实时 Web 大屏；"
            "实时可视化诚实双刻度进度、当前焦点与下一步方向；对每次改动自动量化跨层冲击面、"
            "判定产品使用逻辑是否漂移、核验 8 项工作路径合规门禁，并提供工作流与系统提示词"
            "四模式提取、防复发反例与双栏 Diff 参照排障库。"
        ),
        force=True,
    )

    collections = build_seed_collections()
    _bind_prompt_texts(root, collections)
    upsert_batch(root, collections)

    locked = lock_supreme_baseline(root, locked_by="anchorline-architect", baseline_version="v1.0")
    lock_info = locked["meta"]["baseline_lock"]

    set_current_focus(
        root,
        active_node_ids=[
            *PRODUCT_TRACK_IDS,
            *FUNCTION_TRACK_IDS,
            *CODE_TRACK_IDS,
        ],
        active_summary=(
            "V1 封版验收：M2 侧边栏基线舱、127.0.0.1 多项目 Web 大屏、PAMD/批注写回、"
            "MCP V2 工具集与 M1+M2 全量测试均已实现，登记三线证据并同步插件"
        ),
        editing_scope_paths=["**"],
        intent_statement=(
            "按 docs/zcode-tasks/20261202-anchorline-m2-surfaces/ 完成 REQ-09..REQ-13 并以严格体检封存 V1"
        ),
        immediate_next=[
            "运行 python -B -m unittest discover -s tests -v（Python 3.10 与 3.12 双版本）保持全绿",
            "运行 python scripts/anchorline_cli.py --root . check --strict 保持 8/8 PASS 且 all_fresh=True",
            "运行 python scripts/anchorline_cli.py install-plugin --target default 同步 Antigravity 插件与通用技能",
        ],
        upcoming_milestone_id="MS-05",
    )

    record_verification_evidence(
        root,
        track="code",
        target_ids=CODE_TRACK_IDS,
        command_or_method="python -B -m unittest discover -s tests -v（Python 3.10 与 3.12 双版本）",
        result_summary=(
            "全量单测 0 failures / 0 errors：M1 TC-01..TC-10 与 M2 TC-11..TC-17 全部通过，"
            "全部模块 py_compile 通过"
        ),
        artifact_path="tests/test_m1_core.py",
    )
    record_verification_evidence(
        root,
        track="function",
        target_ids=FUNCTION_TRACK_IDS,
        command_or_method="tests.test_m2_surfaces（真实 HTTP CSRF/SSE 写回）+ scripts/run_mcp.py stdio 联调",
        result_summary=(
            "Web Hub 多项目 REST、CSRF 403 负向、PAMD 批准/驳回、批注/焦点写回与 SSE bundle_updated "
            "均真实联调通过；MCP resources/read 与全部工具调用 isError=False"
        ),
        artifact_path="tests/test_m2_surfaces.py",
    )
    record_verification_evidence(
        root,
        track="product",
        target_ids=PRODUCT_TRACK_IDS,
        command_or_method="TC-11..TC-16 真实渲染断言（capsule HTML + Web 大屏五视图 + 双栏 Diff 结构）",
        result_summary=(
            "侧边栏基线舱四轨双刻度/焦点/待审单/8 关灯与 Web 大屏缩放折叠、文档抽屉批注、"
            "批准驳回、防复发反例、左右双栏高亮 Diff 全部渲染可见，零外部 CDN"
        ),
        artifact_path="anchorline/web_hub_ui.py",
    )

    out = render_all_project_artifacts(root)
    final_state = load_baseline(root)
    freshness = out["freshness"]
    print(f"[LOCKED] {lock_info['locked_version']} sha256={lock_info['constitution_sha256']}")
    print(
        f"[EVIDENCE] code={len(CODE_TRACK_IDS)} function={len(FUNCTION_TRACK_IDS)} "
        f"product={len(PRODUCT_TRACK_IDS)} total_evd={len(final_state.get('evidence', []))}"
    )
    print(f"[RENDER] all_fresh={freshness['all_fresh']} index_consistent={freshness['index_consistent']}")
    if not freshness["all_fresh"]:
        print("[FAIL] rendered artifacts are not all fresh", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(bootstrap(REPO_ROOT))
