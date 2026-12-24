---
name: anchorline-architect
description: Build and lock a project's Supreme Baseline (.anchorline) across Product Usage Logic (PRD-*), Function/Workflow/System Prompt Contracts (FN-*/WF-*/PRM-*) with V2.0 invariants/anti_regression_cases/test_anchors bayonet contracts, Code Architecture Boundaries (CD-*/BND-*), V1.1 plain-language node guides and product_design_philosophy; generate the audit-focus-driven three-view baseline workbench (online 127.0.0.1:18920 multi-project live write-back / offline .anchorline/WORKBENCH.html identical read-only snapshot), SVG+Mermaid diagrams, companion explanatory docs, and the multi-session-following desktop Corner HUD. Use when starting a project baseline, onboarding an existing repo (including .project-to-act or product.yaml), or finalizing architecture boundaries and the three-view workbench.
---

# AnchorLine Architect · 最高基线建图与三维定界技能（V2.0 三视角基线工作台定版）

把模糊需求或既有代码仓转化为**不可擅自漂移的 AI 开发最高基线**（`.anchorline/`）：从 **产品使用逻辑 (`PRD-*`) ↔ 功能·工作流·系统提示词 (`FN-*` / `WF-*` / `PRM-*`) ↔ 代码架构模块 (`CD-*` / `BND-*`)** 三维完整划定路线、设计思路与禁区，并同源生成 **审核焦点驱动三视角基线工作台**、V1.1 双行白话可点击 SVG + Mermaid 图档、`00`～`04` 配套解释文档与桌面 `Corner HUD`。

## 〇、基线工作台定版规范（唯一界面基准）

### 1. 三宿主同源运行架构（严禁分裂前端）

1. **在线交互总台（`hub` 模式）**
   `http://127.0.0.1:18920/?project=<id>[&session=<sid>&view=last_turn]`
   - 多项目切换、SSE 实时热刷新（签名含 `.anchorline/session_tracks.json` 的 `(mtime_ns, size)`，Session 结束一轮改动后自动热刷）；
   - 四类 `X-AnchorLine-Token` CSRF 写回：① 定锁最高基线 `lock`；② 节点焦点增删 `focus` 的 `replace/add/remove`；③ 待审变更单 `PAMD-*` 批准升版 / 驳回重做 `amendments/decide`；④ 人工批注 `ANN-*` 新增与归档恢复 `annotations`；
   - 同源只读 `/source` 与 `/diff`：回环 `Host` 校验、CSRF Token、路径沙箱防越界（禁 `.git/`）、敏感文件拦截（`.env` / `*.key` / `*.kdbx` / `*secret*`）；
   - `?session=<sid>&view=last_turn` 深链自动切到架构全景画布并点亮「本 Session 上一轮」模块聚光灯。
2. **离线单文件快照（`offline` 模式）**
   `.anchorline/WORKBENCH.html`：零服务、零外部 CDN 的同源静态只读快照；所有写回按钮显式禁用并提示切换在线总台。**严禁 Agent 用 `read_file` 直读该大体积 HTML**。
3. **MCP 宿主内嵌视图与桌面常驻 `Corner HUD`**
   - MCP：`ui://anchorline/capsule.html` 与 `open_workbench` 内嵌同源视图；
   - 桌面：`open_corner_hud` / `anchorline hud`。M 档 4 列模块热力色块矩阵 + `CD ➜ FN ➜ PRD` 传导胶囊条；L 档四页签含三列贝塞尔模块改动拓扑图；S 紧凑条；Dock 贴边耳标；`WindowDoesNotAcceptFocus` 零抢焦点；100%～175% 缩放；点击「全景大屏 ↗」自动携带 `?session=<sid>&view=last_turn` 深链。严禁默认霸占 IDE 右侧辅助栏。

### 2. 固定「顶栏审核总纲 + 一级三视角 + 二级五底账 + 全局右侧源码抽屉」结构

- **顶栏审核总纲横幅 `#triage-banner`**：动态汇总待拍板 `PAMD-*`、跨焦点/门禁 `FAIL` 文件、焦点内实改抽查与 `stale_verified_nodes` 待重验节点数；零待审时绿底提示免人工介入。
- **视角 1：`🎯 1. 本轮重点审核台`（`data-tab="triage"` · 默认首屏）**
  按风险优先级生成单卡自足「左规则契约 ⟷ 右代码 Diff」配对卡 `.review-card`：
  ① **P0 契约变更拍板卡**：待审 `PAMD-*` 原值 vs `proposed_patch`，内嵌审批意见草稿保护与批准/驳回；
  ② **P0 越界/门禁阻断卡**：跨焦点 / 孤儿 / `PATH-01/04/05/06 FAIL`，附红绿 `diff_hunk` 与在线一键「+ 补纳入当前焦点」；
  ③ **P1 代码抽查与待重验卡**：焦点内实改与 `EVD-*` 改码失鲜节点，左列 `invariants` / `usage_logic` / `test_anchors` 回归命令，右列兼容有/无 `.git` 的 `.anchorline/baseline_texts.json` 快照 Unified Diff 与「✓ 标记已抽查」；
  底部默认折叠免审绿条 `.triage-autopass`，右栏 `#triage-spotlight` 架构位置聚光灯。
- **视角 2：`🗺️ 2. 架构全景画布`（`data-tab="architecture"` · 架构图与导图 + 双聚光灯）**
  四种同源视图：三维分层正交流程图 `flowchart`、四翼思维导图 `mindmap`、Session 改动冲击图 `delta`、可折叠树形大纲 `tree`；支持滚轮缩放、拖拽平移与导出 `.svg` / `.mmd`。内置：
  - `🔦 审核聚光灯`（`#btn-spotlight-toggle`）；
  - `🔥 本 Session 上一轮` 模块聚光灯条：`#live-session-select` 会话切换 + `#btn-live-session-spotlight` + `[上一轮 | 本会话]` 范围切换 + 顶部 `CD → FN → PRD` 模块胶囊条；未触碰节点自动半透明降噪。
- **视角 3：`📚 3. 全量基线底账`（`data-main-ledger="1"` · 展开二级导航 `#ledger-nav` 五子页）**
  1. `主线进度与航向`（`roadmap`）：四维双刻度诚实进度、当前焦点、里程碑路线图、全三维节点台账与在线焦点增删；
  2. `产品设计思路与三维耦合`（`coupling`）：项目自有 `product_design_philosophy`、受控演进准则与 `PRD ↔ FN/WF/PRM ↔ CD` 耦合透视；
  3. `改动冲击与 Session 追溯`（`audit`）：工作区 `changed_files`（点击行展开内联红绿 `diff_hunk`、`in_focus_scope` 标记、孤儿文件清单）、`PATH-01`～`PATH-08` 八关流水线与多轮 Session 区间对比；
  4. `参照排障库`（`vault`）：`WF-*`（含 `steps` 逐阶段 Guard/On-Fail 守卫表与 `extracted_text` 实盘函数源码兜底）与 `PRM-*`（四模式源码提取、`output_contract`、防复发反例、历史版本差异与双栏行级对齐红绿 Diff）；
  5. `红线·变更单·证据`（`docs`）：`BND-*` 禁区红线、`PAMD-*` 审批台、`ANN-*` 人工批注治理、`AMD-*` 历史归档、`EVD-*` 三线证据保鲜表（`FRESH` / `待重验↻`）及 `00`～`04` 配套解释文档。
- **全局右侧源码预览抽屉 `#source-preview-drawer`**：点击任意源码路径或行号锚点，右侧滑出带行号高亮的 160 行聚焦窗口（离线自动回退内嵌 `diff_hunk` / `extracted_text` / 文档），附 `vscode://file/<abs_path>:<line>` 编辑器跳行与复制路径。

## 一、调用通道优先级与跨宿主便携运行时

1. **首选 MCP 工具链**：
   `baseline_init` → `baseline_import_existing` → `baseline_upsert` → `baseline_configure_meta` → `baseline_set_focus` → `baseline_render` → `open_web_canvas` / `open_corner_hud` → 用户审阅拍板后 `baseline_lock`。
2. **跨 Agent 零安装便携 CLI 回退**（三种标准入口）：
   - 通用 Skill 内置便携引擎：`python "<SKILL_DIR>/runtime/scripts/anchorline_cli.py" --root "<project_root>" <subcommand>`
   - Antigravity 插件目录：`python "~/.gemini/config/plugins/anchorline/scripts/anchorline_cli.py" --root "<project_root>" <subcommand>`
   - 已安装 Python 包：`python -m anchorline --root "<project_root>" <subcommand>`
3. **双宿主挂载与自检**：
   - `install-plugin --target default`：同步安装 AGY 插件与 `~/.agents/skills` 双技能便携包；
   - `install-zcode-hooks --scope user` + `zcode-doctor`：挂载 ZCode 四事件防漂移钩子与 HUD 会话跟随。
4. **绝对红线**：严禁手改 `.anchorline/baseline.json`；严禁直读 `.anchorline/WORKBENCH.html`；严禁反向修改 `.project-to-act` 或 `product/*/product.yaml`。

## 二、五步建线标准作业流 (SOP)

### Step 1：初始化、实验沙盒白名单与产品设计思路落盘
1. 检查目标工作区是否已有 `.project-to-act/docs/project-manager/state.json` 或 `product/*/product.yaml`：
   - 存在：先 `baseline_init`，再 `baseline_import_existing`（严格只读提取，绝不修改源文件），随后补齐白话字段与三维耦合；
   - 不存在：`baseline_init(project_name, one_liner, vision, sandbox_whitelist=[...], product_design_philosophy={...})`。
2. `sandbox_whitelist`：默认含 `scratch/**, playground/**, tmp/**, scripts/tmp/**`，豁免 `PATH-03` 孤儿文件阻断；遗留参考目录与临时实验目录一并声明。
3. `product_design_philosophy` 必须结合本项目定位填写，禁止串台：
   - `headline`：设计思路总标题；
   - `lead`：1～2 句核心痛点与设计主线；
   - `core_principles`：`[{"id": "DP-01", "title": "...", "pain": "...", "idea": "..."}]`（2～4 条）；
   - `controlled_evolution_policy`：允许随认知演进但须经 `PAMD-*` → `AMD-*` 严审入库；
   - `feature_synthesis`：`[{"layer": "L1 产品体验层", "prose": "..."}, {"layer": "L2 功能与编排层", "prose": "..."}, {"layer": "L3 代码架构层", "prose": "..."}]`。

### Step 2：划定最高禁区红线 (`BND-*`) 与阶段里程碑 (`MS-*`)
- 至少录入 2 条 `BND-*` 非目标红线，配置 `forbidden_patterns`（路径通配 / `re:` 正则 / 特征字面量）供审计器静态拦截；流程图底栏超过 4 条自动换行完整展示。
- 按拓扑先后录入 `MS-01`、`MS-02`…，明确 `goal` 与 `exit_criteria`。

### Step 3：构建三维耦合、V1.1 白话字段与 V2.0 刀刃契约
按自顶向下顺序调用 `baseline_upsert`（可 `auto_render=false` 批量写入后统一渲染）。所有 `PRD-*`、`FN-*`、`CD-*` 节点同步填写：
- `short_title`：简洁中文短标题（建议 ≤ 18 字，双行 SVG 卡片首行不截断）；
- `plain_summary`：一句话大白话职责（面向非代码读者，禁止复读 `title`）；
- `plain_detail`：完整白话背景与价值（节点抽屉展示）；
- `design_rationale`：为什么这样设计（取舍与架构边界）；
- 可选 `short_label`：`≤ 6` 汉字核心短名，供 HUD 模块热力色块矩阵零截断展示。

各层必填契约：
1. **产品维度 (`PRD-*`)**：`actor`、`user_goal`、`entry_surface`、`public_entrypoints`、`non_goals`、`acceptance_criteria`、`usage_logic`（逐步 `user_action` / `system_response` / `exit_state`），以及 V2.0 `invariants`、`anti_regression_cases`、`test_anchors` 三槽位。
2. **软件工作流 (`WF-*`) 与系统提示词 (`PRM-*`)**：`WF-*` 必含 `design_rationale`、`invariants`、`steps`（逐阶段 Guard / On-Fail 守卫）、`anti_regression_cases`、`source_anchor`（优先 `python_ast_symbol` 精确提取目标函数体，避免同文件改无关函数误报漂移）；`PRM-*` 必含 `canonical_text`、`design_rationale`、`must_keep_invariants`、`must_never_patterns`、`anti_regression_cases`、`source_binding`。`anti_regression_cases` 同时兼容 `{case_id, added_in_version}` 与 `{id, expected_guard}`。
3. **代码维度 (`CD-*`)**：`layer`（`entry` / `domain` / `infra` / `ui` / `plugin`）、`owned_paths`、`test_paths`、`entrypoints`、`allowed_dependencies`、`forbidden_dependencies` 及白话字段。
4. **功能维度 (`FN-*`)**：在 `PRD-*`、`WF-*`、`PRM-*`、`CD-*` 之后录入（系统自动双向同步 `CD.function_ids`），必填 `inputs`、`outputs`、`state_transitions`、`failure_recovery`，显式关联 `product_ids`、`workflow_ids`、`prompt_ids`、`code_ids`，并填写 `invariants` / `anti_regression_cases` / `test_anchors`。

### Step 4：声明首轮焦点与「草稿待审 vs 正式定锁」分支
1. `baseline_set_focus` 声明首轮 `active_node_ids`、`active_summary` 与 `immediate_next`；范围由节点自动推导，**禁止常规使用 `editing_scope_paths=['**']` 全仓通配符**。
2. 按用户指令二选一：
   - **草稿待审**：暂不 `baseline_lock`，保留 `DRAFT` 先开三视角基线工作台供用户核对白话图谱、设计思路与三维边界，待拍板后再审批或定锁；
   - **直接定锁**：用户已明确同意时 `baseline_lock(baseline_version=...)` 封存 `PRD-*` / `FN-*` / `BND-*` / `WF-*` / `PRM-*` 与 `product_design_philosophy`，签发 `constitution_sha256` 并自动固化 `.anchorline/baseline_texts.json` 源码快照。

### Step 5：同源生成图档、解释文档并拉起三视角工作台
1. `baseline_render` 生成：
   - `.anchorline/diagrams/project-flowchart.svg` & `.mmd`（V1.1 双行白话可点击正交流程图 + Mermaid）；
   - `.anchorline/diagrams/master-mindmap.svg` & `.mmd`（四翼双行全景导图 + 标准缩进 Mermaid）；
   - `.anchorline/diagrams/change-delta.svg`（改动冲击差异图）；
   - `.anchorline/docs/README.md` 与 `00`～`04` 五份配套图解文档；
   - `.anchorline/WORKBENCH.html`（离线单文件三视角只读快照）。
2. 运行 `check --strict` 确认 `Schema Errors = 0` 且 `All Views Fresh = True`。
3. `open_web_canvas(project_root=..., open_browser=true)` 打开 `127.0.0.1:18920` 在线三视角基线工作台；按需 `open_workbench` 打开 MCP 内嵌视图，或 `open_corner_hud` / `anchorline hud` 拉起桌面 `Corner HUD` 交付审阅。

## 三、交付验收清单

- 三维节点、V1.1 白话字段、V2.0 刀刃契约（`invariants` / `anti_regression_cases` / `test_anchors`）与 `product_design_philosophy` 全部落盘；
- `check --strict`：`Schema Errors = 0`、`All Views Fresh = True`、`PATH-01`～`PATH-08` 无 `FAIL`；
- `.anchorline/WORKBENCH.html`、在线 `127.0.0.1:18920`、MCP 内嵌视图与 `Corner HUD` 同源一致，写回/只读边界清晰；
- 交付时说明当前进度、锁定版本、焦点范围、下一步方向与待审 `PAMD-*`。
