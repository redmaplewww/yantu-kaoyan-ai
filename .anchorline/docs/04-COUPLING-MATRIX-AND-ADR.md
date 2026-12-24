<!-- anchorline-source-sha256: d5f27aa70658b79afeafa5a42439ee953de52cf9f9f08e2024fdc9ab29dc6aee -->
<!-- anchorline-doc-sha256: 2764d9ee0854c385cd67abd2432367867674137cb6592d2b054abe53e4842277 -->
# 04 · 代码·功能·产品三维耦合矩阵与受控变更日志

> **所属项目**：研途 (Yantu · 考研全流程辅导 AI) ｜ **基线状态**：已锁定 (v1.6) ｜ **Revision**：`r33` ｜ **同源渲染**：由 `.anchorline/baseline.json` 自动生成，严禁手改本文档


## 1. 全链路三维耦合追踪表 (`Product ↔ Function ↔ Workflow/Prompt ↔ Code`)

| 产品节点 (PRD) | 功能契约 (FN) | 工作流 / 提示词 (WF / PRM) | 代码模块与归属路径 (CD) | 当前状态 |
| --- | --- | --- | --- | --- |
| `PRD-001` 今日书桌与个人资料工作台 | `FN-001` 今日书桌聚合与三维画像读写 | - | `CD-002`  (`backend/__init__.py`)<br>`CD-005`  (`backend/main.py`)<br>`CD-006`  (`frontend/index.html`) | 已验真 |
| `PRD-002` 择校与规划工作台 | `FN-002` 强溯源择校筛选与阶段规划 | - | `CD-001`  (`config/**`)<br>`CD-002`  (`backend/__init__.py`)<br>`CD-005`  (`backend/main.py`)<br>`CD-006`  (`frontend/index.html`) | 已验真 |
| `PRD-003` 四科提分工坊集群 | `FN-003` 四科工坊数据与练习闭环 | - | `CD-001`  (`config/**`)<br>`CD-002`  (`backend/__init__.py`)<br>`CD-005`  (`backend/main.py`)<br>`CD-006`  (`frontend/index.html`) | 已验真 |
| `PRD-004` 全真模考舱与复试调剂工作台 | `FN-004` 双盲全真模考与复试调剂研判 | `WF-001`, `PRM-001` | `CD-003`  (`backend/ukb_core/**`)<br>`CD-004`  (`backend/kb/**`)<br>`CD-005`  (`backend/main.py`)<br>`CD-006`  (`frontend/index.html`) | 已验真 |
| `PRD-005` 双实例知识库中心 | `FN-005` 双实例 UKB 联邦与自进化治理 | `WF-001`, `WF-002`, `WF-003` | `CD-001`  (`config/**`)<br>`CD-003`  (`backend/ukb_core/**`)<br>`CD-004`  (`backend/kb/**`)<br>`CD-005`  (`backend/main.py`)<br>`CD-006`  (`frontend/index.html`) | 已验真 |
| `PRD-006` AI 认知档案与流式导师抽屉 | `FN-006` 四槽编译流式导师与 ZCode MCP 桥接 | `WF-001`, `WF-004`, `PRM-001` | `CD-004`  (`backend/kb/**`)<br>`CD-005`  (`backend/main.py`)<br>`CD-006`  (`frontend/index.html`) | 已验真 |

## 2. 待审变更单台账 (`PAMD-*`)

_暂无待审或已裁决的 `PAMD-*` 变更单。_

## 3. 受控基线变更台账 (`AMD-*`)

| 修订单 ID | 版本跃迁 | 变更目标 | 变更原因 | 产品使用逻辑影响说明 | 批准来源 | 时间 |
| --- | --- | --- | --- | --- | --- | --- |
| `AMD-001` | `v1.0` → `v1.1` | `PRM-001` | 修正初始化时 JSON 转义导致的字面量 \n 换行符，使 PRM-001 canonical_text 与实盘 SKILL.md 逐字节一致 | 零业务或使用逻辑变更，仅还原 SKILL.md 真实换行符并对齐 content_sha256 | redmaple | 2026-12-24T07:32:36+00:00 |
| `AMD-002` | `v1.1` → `v1.2` | `PRM-001` | 将 PRM-001 的 must_never_patterns 改为精确禁止字面量，避免匹配到 SKILL.md 正文中的禁令声明（如「严禁直写 active」）造成假阳性漂移告警 | 零业务逻辑变更，仅消除 AnchorLine 字面量正则误报，保持全部防剧透与防直写 active 约束不变 | redmaple | 2026-12-24T07:33:44+00:00 |
| `AMD-003` | `v1.2` → `v1.3` | `PRM-001` | 将 PRM-001 的 must_keep_invariants 对齐为 SKILL.md 中真实存在的精确锚点字面量，以启用严格实盘子串防漂移核验 | 零业务逻辑变更，强化 AnchorLine 对真实提示词锚点的精确防漂移检测 | redmaple | 2026-12-24T07:34:26+00:00 |
| `AMD-004` | `v1.3` → `v1.4` | `BND-003` | 内置 skills/clean-ui-copy/SKILL.md 包含反例教学文本（SECTION 02 // 与 PRO / EDITION），将 BND-003 静态拦截正则收窄至真实前端 JSX/HTML 代码特征，避免误伤技能规范文档 | 零产品使用逻辑变更，仍严格执行考生端去 AI 味规范与禁 .view-sub 复读副标题红线 | redmaple | 2026-12-24T07:54:16+00:00 |
| `AMD-005` | `v1.4` → `v1.5` | `PRD-003` | 用户明确授权全量自研，将四科工坊由框架态升级为完整交互、多格式文档/草稿解析与纸电 docx 导出闭环 | 扩展四科工坊真实交互与导出能力，保留既有五卷种/双英语隔离与三振圆点不变量 | user-explicit | 2026-12-24T17:59:55+00:00 |
| `AMD-006` | `v1.5` → `v1.6` | `PRD-006` | 用户明确授权本仓直接实现完整 10 角色多 Agent 编排与 OpenAI 兼容 LLM/ZCode/本地专家三通道网关 | 补齐 10 角色编排、实时 LLM 流式通道与动作芯片写回闭环，保留 latex_block 整块输出与 ZCode shell=False 隔离不变量 | user-explicit | 2026-12-24T17:59:55+00:00 |

## 4. 三线验证证据台账 (`EVD-*`)

| 证据 ID | 验证轨道 | 覆盖节点 | 执行命令 / 验证方法 | 结果摘要 | 结论 |
| --- | --- | --- | --- | --- | --- |
| `EVD-001` | `code` | `CD-001, CD-002, CD-003, CD-004, CD-005, CD-006` | `py -3.10 -m pytest tests -q --tb=short && pnpm.cmd --dir frontend run build` | 25 passed in 19.69s; tsc --noEmit exit 0; vite build 1598 modules (dist CSS 31.00 kB, JS 278.54 kB). | **PASS** |
| `EVD-002` | `function` | `FN-001, FN-002, FN-003, FN-004, FN-005, FN-006` | `FastAPI TestClient 12 core routes + pytest MCP subprocess & CategoryGuard E2E` | All 12 routes returned HTTP 200 OK; mock_exam_strict blind guard, active overwrite protection, 3-round validation, and stdio MCP subprocess passed. | **PASS** |
| `EVD-003` | `product` | `PRD-001, PRD-002, PRD-003, PRD-004, PRD-005, PRD-006` | `clean-ui-copy regex audit + editorial 书院纸感 11-workbench build + AGY preview artifact sync` | 0 clean-ui-copy violations across frontend/src/; 5 groups / 11 workbenches / 49 tabs aligned with native SVG charts, tomato dial, radar, heatmap, flashcards, and timelines. | **PASS** |
| `EVD-004` | `code` | `CD-001, CD-002, CD-003, CD-004, CD-005, CD-006` | `py -3.10 -m pytest tests -q --tb=short && pnpm.cmd --dir frontend run build` | 25 passed in 19.75s on final committed tree 798726a; frontend dist built cleanly (CSS 31.00 kB, JS 278.54 kB). | **PASS** |
| `EVD-005` | `function` | `FN-001, FN-002, FN-003, FN-004, FN-005, FN-006` | `py -3.10 -m pytest tests -q --tb=short (incl. FastAPI TestClient & MCP subprocess E2E)` | 25 passed in 19.75s on final tree 798726a; mock_exam_strict blind guard, active overwrite protection, 3-round validation, and MCP E2E verified. | **PASS** |
| `EVD-006` | `product` | `PRD-001, PRD-002, PRD-003, PRD-004, PRD-005, PRD-006` | `clean-ui-copy audit + editorial 书院纸感 11-workbench build + AGY preview sync (post .gitignore update)` | 0 clean-ui-copy violations; 25/25 pytest passed; frontend/dist/index.html present; 5 groups / 11 workbenches / 49 tabs verified on final tree 798726a. | **PASS** |
| `EVD-007` | `code` | `CD-001, CD-002, CD-003, CD-004, CD-005, CD-006, CD-007` | `py -3.10 -m pytest tests -q --tb=short && pnpm.cmd --dir frontend run build && bundled anchorline CLI` | 25 passed; frontend build exit 0 (1598 modules); all 8 skills bundled; both architect runtime and governor forwarder CLIs verified. | **PASS** |
| `EVD-008` | `function` | `FN-001, FN-002, FN-003, FN-004, FN-005, FN-006` | `py -3.10 -m pytest tests -q --tb=short && scripts/bootstrap_dev.py --check (config/skills/runtime)` | 25/25 backend/UKB/MCP tests passed; 4 JSON configs valid; all 8 skills present and discoverable. | **PASS** |
| `EVD-009` | `product` | `PRD-001, PRD-002, PRD-003, PRD-004, PRD-005, PRD-006` | `clean-ui-copy audit + bundled skills/AGENTS/README documentation + privacy scan` | 8 essential skills (incl. AnchorLine 3-view workbench runtime) bundled under skills/, multi-host configs committed, README/handoff synced. | **PASS** |
| `EVD-010` | `code` | `CD-002, CD-004, CD-005, CD-006, CD-008` | `py -3.10 -m pytest tests -q --tb=short; pnpm.cmd --dir frontend run build` | 29 passed (25 既有回归 + 4 组全量 v2.0 端到端测试)；frontend tsc --noEmit && vite build 0 errors (1598 modules, 9.82s) | **PASS** |
| `EVD-011` | `function` | `FN-001, FN-002, FN-003, FN-004, FN-005, FN-006` | `py -3.10 -m pytest tests/test_full_scale_features.py tests/test_mcp_api.py -q --tb=short` | 全量十域闭环（专业诊断/扩充院校/校准/大纲对比/防崩盘重排/阶段微考/五卷种独立节点/计算热身/英语四模式与精批/政治A-B排雷/专业课文件上传与黑话翻译/严格双盲模考/复试50问与调剂/docx导出与解析/多用户隔离）全部通过 | **PASS** |
| `EVD-012` | `product` | `PRD-001, PRD-002, PRD-003, PRD-004, PRD-005, PRD-006` | `Select-String clean-ui-copy scan + pnpm.cmd --dir frontend run build + kaoyan_ui_preview.html Artifact sync` | 11 个工作台全部移除占位文案并接入真实交互与 DOCX/HTML 导出；clean-ui-copy 静态扫描 0 命中；书院纸感视觉保持一致且同步 AGY 侧边栏预览 Artifact | **PASS** |
| `EVD-013` | `code` | `CD-001, CD-002, CD-003, CD-004, CD-005, CD-006, CD-007, CD-008` | `py -3.10 -m pytest tests -q --tb=short; pnpm.cmd --dir frontend run build` | pytest 29 passed (含跨账号 X-Kaoyan-User 写隔离与 v2.0 全量 E2E); tsc --noEmit && vite build 0 errors | **PASS** |
| `EVD-014` | `function` | `FN-001, FN-002, FN-003, FN-004, FN-005, FN-006` | `py -3.10 -m pytest tests/test_full_scale_features.py tests/test_mcp_api.py -q --tb=short` | 十域 API、10角色三通道 AgentGateway、Word/A4 纸电导出、多书冲突/OCR 草稿入库与双盲防剧透全绿通过 | **PASS** |
| `EVD-015` | `product` | `PRD-001, PRD-002, PRD-003, PRD-004, PRD-005, PRD-006` | `clean-ui-copy 静态扫描 frontend/src/**/*.tsx + Vite 生产包与 AGY 预览 Artifact 核验` | 11 工作台交互闭环、TutorDrawer 动作芯片一键写回、多账号/访客隔离与 clean-ui-copy 零违规验收通过 | **PASS** |
