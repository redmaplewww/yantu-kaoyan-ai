---
name: anchorline-governor
description: Enforce Supreme Baseline governance during active development — visualize dual-scale honest progress, claim precise editing focus and next steps, keep V1.1 plain-language node guides and product_design_philosophy in sync, audit code changes for four-level Product Usage Logic drift and PATH-01..08 work-path compliance, inspect WF-*/PRM-* four-mode references and side-by-side diffs, drive the PAMD-* approval loop and ANN-* annotation governance in the audit-focus-driven three-view baseline workbench (online 127.0.0.1:18920 live write-back / offline .anchorline/WORKBENCH.html read-only snapshot) and the multi-session-following desktop Corner HUD, issue user-approved AMD-* amendments, and record tri-track EVD-* evidence bound to code_tree_sha256. Use whenever developing, reviewing changes, checking progress, or troubleshooting workflow/prompt drift in an AnchorLine project.
---

# AnchorLine Governor · 主航道执行、改动漂移审阅与三视角审核治理技能（V2.0 定版）

在日常迭代、代码修改、Code Review 或排障时，以 `.anchorline/baseline.json` 为**最高基线**约束开发全过程：实时可视化「双刻度诚实进度 + 当前焦点 + 下一步方向 + 多轮 Session 差异冲击」，量化判定「改了什么、产品使用逻辑变没变、8 项路径门禁合不合格」，并在怀疑软件工作流或系统提示词异常时提供权威基线参照与双栏 Diff。

## 〇、唯一界面基准（三视角基线工作台）与三端协同边界

### 1. 固定结构（在线 / 离线 / MCP / `Corner HUD` 同源）

1. **`🎯 1. 本轮重点审核台`（`data-tab="triage"` · 默认首屏）**：
   - P0 `PAMD-*` 契约变更拍板卡（原值 vs `proposed_patch` + 审批意见草稿保护 + 批准/驳回）；
   - P0 越界 / 门禁阻断卡（跨焦点、孤儿文件、`PATH-01/04/05/06 FAIL`，支持在线一键「+ 补纳入当前焦点」）；
   - P1 代码抽查与 `stale_verified_nodes` 待重验卡（左 `invariants` / `usage_logic` / `test_anchors` ⟷ 右 `diff_hunk`）；
   - 免审绿条 `.triage-autopass` 默认折叠；右栏 `#triage-spotlight` 架构位置聚光灯；
   - 顶栏审核总纲 `#triage-banner` 汇总待拍板、门禁 `FAIL`、焦点内实改与待重验节点数。
2. **`🗺️ 2. 架构全景画布`（`data-tab="architecture"`）**：
   - **架构图与导图**四种同源视图：`flowchart` 三维分层正交流程图、`mindmap` 四翼思维导图、`delta` Session 改动冲击图、`tree` 可折叠树形大纲；支持滚轮缩放、拖拽平移与导出 `.svg` / `.mmd`；
   - **`🔦 审核聚光灯`**（`#btn-spotlight-toggle`）与 **`🔥 本 Session 上一轮`** 模块聚光灯条（`#live-session-select` + `#btn-live-session-spotlight` + `[上一轮 | 本会话]` 范围切换 + 顶部 `CD → FN → PRD` 模块胶囊条；未触碰节点自动半透明降噪）。
3. **`📚 3. 全量基线底账`（`data-main-ledger="1"`）**，二级导航 `#ledger-nav` 统管五张底账子页：
   - `主线进度与航向`（`roadmap`）：四维双刻度诚实进度、当前焦点、里程碑路线图、全三维节点台账与在线焦点增删；
   - `产品设计思路与三维耦合`（`coupling`）：项目自有 `product_design_philosophy`、受控演进准则与 `PRD ↔ FN/WF/PRM ↔ CD` 耦合透视；
   - `改动冲击与 Session 追溯`（`audit`）：工作区 `changed_files`、`in_focus_scope` 标记、孤儿文件清单、`PATH-01`～`PATH-08` 八关流水线与多轮 Session 区间对比；
   - `参照排障库`（`vault`）：`WF-*` 逐阶段 Guard/On-Fail 守卫表与 `extracted_text` 实盘函数源码兜底、`PRM-*` 四模式提取 / `output_contract` / 防复发反例 / 历史版本与双栏行级对齐红绿 Diff；
   - `红线·变更单·证据`（`docs`）：`BND-*` 红线、`PAMD-*` 审批台、`ANN-*` 批注治理、`AMD-*` 历史归档、`EVD-*` 三线证据保鲜（`FRESH` / `待重验↻`）与 `00`～`04` 配套解释文档。
4. **全局右侧源码预览抽屉 `#source-preview-drawer`**：同源四重防护（回环 Host + CSRF Token + 路径沙箱 + 敏感文件拦截）的带行号源码/Diff 预览，附 `vscode://file/<abs_path>:<line>` 编辑器跳行与复制路径。

### 2. 三端边界

- **在线写回**：`http://127.0.0.1:18920/?project=<id>[&session=<sid>&view=last_turn]` —— 多项目切换、SSE 实时热刷新（含 `.anchorline/session_tracks.json` 轮次签名联动）、四类 `X-AnchorLine-Token` CSRF 写回（定锁 `lock`、焦点 `focus` 增删、`PAMD-*` 审批 `amendments/decide`、`ANN-*` 批注 `annotations`）与 `/source`、`/diff` 只读接口；深链 `view=last_turn` 自动点亮「本 Session 上一轮」聚光灯。
- **离线只读**：`.anchorline/WORKBENCH.html` —— 零服务、零外部 CDN 的同源静态快照；所有写回按钮显式禁用并提示切换在线总台；**严禁 Agent 用 `read_file` 直读该大体积 HTML**。
- **桌面多 Session 跟随 `Corner HUD`**（`open_corner_hud` / `anchorline hud`）：M 档 4 列模块热力色块矩阵 + `CD ➜ FN ➜ PRD` 传导胶囊条；L 档四页签含三列贝塞尔模块改动拓扑图；S 紧凑条；Dock 贴边耳标；`WindowDoesNotAcceptFocus` 零抢焦点；100%～175% 缩放；点击「全景大屏 ↗」自动携带 `?session=<sid>&view=last_turn` 深链点亮工作台 Session 上一轮聚光灯；严禁默认霸占 IDE 右侧辅助栏。
- **便携 CLI**：`python "<SKILL_DIR>/runtime/scripts/anchorline_cli.py" --root "<project_root>" <subcommand>`（跨 Agent 零安装）。

## 一、双宿主生命周期防漂移卡口

### 1. Antigravity 五事件 + ZCode 四事件

- `SessionStart` / `PreInvocation`（ZCode `UserPromptSubmit`）：按 `revision` 与焦点水位自动注入当前焦点耦合子图硬契约（`invariants`、`usage_logic`、`test_anchors`、`must_obey` `ANN-*`）；上下文已有 `[AnchorLine 最高基线已激活]` 简报时免重调 `baseline_status`。
- `PreToolUse` / `PostInvocation`：`read` / `grep` 等只读工具零打扰放行；触碰锁定契约源码触发确认；跨焦点写文件实时入队提醒；`active_workspace.json` 按 `hosts.{antigravity,zcode}` 严格宿主隔离，ZCode 事件严禁串写 `hosts.antigravity`。
- `Stop` 收尾硬门禁：存在未认领焦点的跨界业务改动、或未归属孤儿文件（`scratch/**` 等 `sandbox_whitelist` 豁免）时直接 `block` 阻断收尾。

### 2. 挂载与自检

- `install-zcode-hooks --scope user` 挂载 ZCode 四事件钩子；`zcode-doctor` 自检配置与 HUD 会话跟随；
- `install-plugin --target default` 同步 AGY 插件与 `~/.agents/skills` 双技能便携包。

## 二、日常开发主航道四步闭环

### 1. 开工对齐与精准焦点认领（动代码前必做）

1. `baseline_status`（或在线三视角工作台 / `Corner HUD`）核查综合与三维分项进度、定锁版本、待审 `PAMD-*` 与生效 `ANN-*`。
2. `baseline_set_focus(active_node_ids=[...], active_summary="...", immediate_next=[...])` 认领最小必要 `PRD-*` / `FN-*` / `CD-*`；范围由节点自动推导，**禁止常规传 `editing_scope_paths=['**']`**；每个 Session 独立隔离焦点。
3. 新增 / 演进节点时同步维护 `short_title`、`plain_summary`、`plain_detail`、`design_rationale` 与 V2.0 `invariants` / `anti_regression_cases` / `test_anchors`；调整沙盒走 `baseline_configure_meta(sandbox_whitelist=[...])`，严禁手改 `baseline.json`。

### 2. 工作流 (`WF-*`) 与系统提示词 (`PRM-*`) 四模式参照排障

1. `baseline_lookup_reference(query="<WF-ID | PRM-ID | 关键词>")`（或 `anchorline ref <关键词>`），或在工作台「参照排障库」用 `#vault-search` 与「仅看漂移/告警」精确定位（仅搜索编号、标题、设计初衷、源码路径、符号与不变量）。
2. 对照三项核心证据：
   - 最初设计初衷 `design_rationale` 与不变量 `invariants` / `must_keep_invariants`；
   - 锁定快照原文 `canonical_text` / `steps`、防复发反例 `anti_regression_cases` 与历史版本链 `history`；
   - 实盘 SHA-256 比对状态（`MATCHED_BASELINE` vs `LIVE_DRIFT_DETECTED`）与逐行双栏 Diff（`.diff-del` 红底左栏基线删行、`.diff-ins` 绿底右栏实盘新增、`.diff-rep` 琥珀底修改行）。
3. 实盘误改按快照恢复；确属设计缺陷则走下方受控修订流程。

### 3. 受控基线变更协议 (`PAMD-*` → `AMD-*`) 与人工批注 (`ANN-*`)

- **红线**：已锁定 `PRD-*`、`BND-*`、`FN-*`、`WF-*`、`PRM-*` 及顶层 `product_design_philosophy` 严禁通过 `baseline_upsert` 覆盖受保护字段（系统抛 `BaselineLockError`）。设计思路允许演进，但必须受控审批入库。
- **标准路径**：`baseline_propose_amendment(collection=..., target_id=..., proposed_patch=..., reason=..., usage_logic_impact=..., regression_check_notes=...)` 提交 `PAMD-*`；由用户在 **`1. 本轮重点审核台`（P0 契约变更拍板卡）** 或底账 **`红线·变更单·证据`** 填写审批意见后「批准升版定锁」/「驳回重做」（驳回前必须填写意见）。批准后自动归档旧版快照至 `history`、递增版本、记录 `AMD-*` 并重签 `constitution_sha256`。
- **对话当场授权**：仅当用户在对话中明确同意时，才可 `baseline_amend(..., approved_by="user-explicit")` 立即生效。
- **人工批注**：`ANN-*`（尤其 `severity="must_obey"`）优先级高于 AI 推断，必须逐条落实；过时批注须显式请求归档（在线支持归档/恢复切换），禁止静默忽略。

### 4. 三线证据保鲜、使用逻辑四级裁决与 8 关门禁验收（完工必做）

1. **记录三线实测证据**：按 `code`（单测/编译）、`function`（CLI/MCP/E2E）、`product`（真实界面交互与视觉巡检）运行真实命令，通过后 `baseline_record_evidence(track="code|function|product", ...)`；自动绑定归属源码聚合指纹 `code_tree_sha256` 并刷新 `.anchorline/baseline_texts.json`，后续改码自动降级为 `待重验↻`，防虚标 100%。
2. **执行改动与路径合规审计并同源刷新**：`baseline_audit_change(diff_scope="working", record_to_ledger=true, render_delta=true)`（必要时补 `baseline_render`），核验：
   - **四级使用逻辑裁决**：`PRESERVED`（内部演进未变）/ `PLANNED_PROGRESSION`（按路线推进待建节点）/ `AMENDED_WITH_APPROVAL`（匹配已批准 `AMD-*`）/ `UNAPPROVED_USAGE_DRIFT`（阻断交付，必须回滚或补审批）；
   - **`PATH-01`～`PATH-08`**：`Schema Errors = 0`、无 `FAIL`、`All Views Fresh = True`、路径合规 `COMPLIANT`；
   - 向用户清晰汇报改了哪些文件与 `+/-`、`CD → FN/WF/PRM → PRD` 传导、焦点内外标记、Session 区间差异与待重验证据。
3. 交付前确认在线三视角工作台、离线 `.anchorline/WORKBENCH.html` 与 `Corner HUD` 展示同源一致，写回/只读边界正确。

## 三、治理红线速查

- 未认领焦点即改源码 → `PATH-03` 阻断；跨焦点 / 孤儿改动在 `Stop` 阶段可被硬阻断。
- 禁手改 `.anchorline/baseline.json`；禁直读 `.anchorline/WORKBENCH.html`；禁反向修改 `.project-to-act` / `product/*/product.yaml`。
- 已锁定契约与 `product_design_philosophy` 的任何变更必须走 `PAMD-*` 或用户当场明确授权；`ANN-*` 高于 AI 推断。
- 证据必须绑定真实命令与 `code_tree_sha256`；无证据不得标记 100%。
