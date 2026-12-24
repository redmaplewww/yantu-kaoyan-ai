<!-- anchorline-source-sha256: d5f27aa70658b79afeafa5a42439ee953de52cf9f9f08e2024fdc9ab29dc6aee -->
<!-- anchorline-doc-sha256: 46bc32acdf777aa91ab7212ab195808d3e69bbb674980577a2b3147c3f059a36 -->
# 03 · 代码维度规范与模块解耦边界 (`CD-*`)

> **所属项目**：研途 (Yantu · 考研全流程辅导 AI) ｜ **基线状态**：已锁定 (v1.6) ｜ **Revision**：`r33` ｜ **同源渲染**：由 `.anchorline/baseline.json` 自动生成，严禁手改本文档


本文档对应架构流程图 [`../diagrams/project-flowchart.svg`](../diagrams/project-flowchart.svg) 底层 **L3 代码架构泳道**。静态依赖审计器会自动扫描源码 `import`，凡命中 `forbidden_dependencies` 跨层逆向引用的改动直接判为路径违规。

## `CD-001` （分层：`domain` · 已验真）

- **白话一句话职责 (`plain_summary`)**：领域本体数据包与可调建议阈值配置
- **通俗详解 (`plain_detail`)**：集中收口 6 大 K1 分类、4 组双盲预设、14 学科域、8 条件键、9 来源等级、16 概念簇与 12 条跨域原理桥。
- **设计初衷 (`design_rationale`)**：把所有领域概念簇、双盲预设与 L3 桥定义外置 JSON，确保 UKB 核心可跨领域复用。
- **归属路径 (`owned_paths`)**：`config/**`
- **核心入口符号 (`entrypoints`)**：`config/kaoyan_domain_pack.json`, `config/advisory_thresholds.json`
- **承接功能节点 (`function_ids`)**：`FN-002`, `FN-003`, `FN-005`
- **允许依赖模块**：仅标准库/基础层
- **严禁依赖模块 (`forbidden_dependencies`)**：`frontend/**`
- **配套测试路径 (`test_paths`)**：`tests/test_domain_and_schema.py`

## `CD-002` （分层：`infra` · 已验真）

- **白话一句话职责 (`plain_summary`)**：业务状态库 26 表与演示种子初始化
- **通俗详解 (`plain_detail`)**：管理用户画像、目标志愿、强溯源考情、任务、习惯、番茄钟、五维打分、错题本、词库阅读池、模考与复试流水。
- **设计初衷 (`design_rationale`)**：将高频交易数据与强溯源考情放入关系库并启用 WAL + CHECK 约束，和 UKB 知识库解耦。
- **归属路径 (`owned_paths`)**：`backend/__init__.py`, `backend/settings.py`, `backend/db/**`
- **核心入口符号 (`entrypoints`)**：`backend/settings.py`, `backend/db/connection.py`, `backend/db/seed_demo.py`
- **承接功能节点 (`function_ids`)**：`FN-001`, `FN-002`, `FN-003`
- **允许依赖模块**：`CD-001`
- **严禁依赖模块 (`forbidden_dependencies`)**：`frontend/**`
- **配套测试路径 (`test_paths`)**：`tests/test_domain_and_schema.py`

## `CD-003` （分层：`domain` · 已验真）

- **白话一句话职责 (`plain_summary`)**：双实例 UKB 核心引擎与自进化门面
- **通俗详解 (`plain_detail`)**：实现 active 防覆写、SHA-256 审计哈希链、秘钥泄露拦截、跨措辞盲区合并、5A+5B 三轮验证晋升及 L3 原理桥双域点火。
- **设计初衷 (`design_rationale`)**：保持与上游 UKB v3.1 39 表同构，新增 Public 只读 + Personal 每生独立读写联邦架构。
- **归属路径 (`owned_paths`)**：`backend/ukb_core/**`
- **核心入口符号 (`entrypoints`)**：`backend/ukb_core/facade.py`, `backend/ukb_core/writer.py`, `backend/ukb_core/growth.py`, `backend/ukb_core/hierarchy.py`
- **承接功能节点 (`function_ids`)**：`FN-004`, `FN-005`
- **允许依赖模块**：`CD-001`, `CD-002`
- **严禁依赖模块 (`forbidden_dependencies`)**：`frontend/**`
- **配套测试路径 (`test_paths`)**：`tests/test_ukb_core_and_growth.py`, `tests/test_facade_context_bridge.py`

## `CD-004` （分层：`plugin` · 已验真）

- **白话一句话职责 (`plain_summary`)**：四槽编译器、ZCode 桥接与 MCP 服务
- **通俗详解 (`plain_detail`)**：包含 DemoRuleAdapter 默认演示通道、ZCodeOpenSourceAdapter 隔离启动协议及 4 个 stdio MCP 知识库工具。
- **设计初衷 (`design_rationale`)**：让外部多 Agent 协作者无需修改底座即可通过环境变量与 MCP 协议接入开源 ZCode。
- **归属路径 (`owned_paths`)**：`backend/kb/**`, `backend/agent_bridge/**`, `backend/mcp_server/**`, `zcode-plugin/**`
- **核心入口符号 (`entrypoints`)**：`backend/kb/context_compiler.py`, `backend/agent_bridge/gateway.py`, `backend/agent_bridge/zcode_adapter.py`, `backend/mcp_server/kaoyan_mcp.py`
- **承接功能节点 (`function_ids`)**：`FN-004`, `FN-005`, `FN-006`
- **允许依赖模块**：`CD-001`, `CD-002`, `CD-003`
- **严禁依赖模块 (`forbidden_dependencies`)**：`frontend/**`
- **配套测试路径 (`test_paths`)**：`tests/test_facade_context_bridge.py`, `tests/test_mcp_api.py`

## `CD-005` （分层：`entry` · 已验真）

- **白话一句话职责 (`plain_summary`)**：FastAPI 47 路由服务与静态托管
- **通俗详解 (`plain_detail`)**：承载今日书桌、个人资料、择校规划、四科工坊、模考复试、知识库中心、认知档案与流式 AI 导师接口。
- **设计初衷 (`design_rationale`)**：统一前后端同源入口，首次启动自动初始化演示库与双实例 UKB，提供无损扩展用户配置合并。
- **归属路径 (`owned_paths`)**：`backend/main.py`
- **核心入口符号 (`entrypoints`)**：`backend/main.py`
- **承接功能节点 (`function_ids`)**：`FN-001`, `FN-002`, `FN-003`, `FN-004`, `FN-005`, `FN-006`
- **允许依赖模块**：`CD-001`, `CD-002`, `CD-003`, `CD-004`
- **严禁依赖模块 (`forbidden_dependencies`)**：无特定禁止
- **配套测试路径 (`test_paths`)**：`tests/test_mcp_api.py`, `tests/test_profile_and_kb_center.py`

## `CD-006` （分层：`ui` · 已验真）

- **白话一句话职责 (`plain_summary`)**：书院纸感 11 工作台前端与全套文档
- **通俗详解 (`plain_detail`)**：含 5 分组 11 工作台 49 二级页签 UI、原生 SVG 图表/表盘/雷达/热力格与全套脱敏文档。
- **设计初衷 (`design_rationale`)**：采用宣纸暖底、黛青主色、朱砂印记与原生零依赖 SVG 可视化组件，同时收口全套可公开文档与许可协议。
- **归属路径 (`owned_paths`)**：`frontend/index.html`, `frontend/package.json`, `frontend/pnpm-lock.yaml`, `frontend/tsconfig.json`, `frontend/vite.config.ts`, `frontend/src/**`, `README.md`, `LICENSE`, `.gitignore`, `requirements.txt`, `UKB复用与改造适配方案.md`, `功能全景设计方案.md`, `知识库与自进化设计方案.md`, `docs/*.md`
- **核心入口符号 (`entrypoints`)**：`frontend/src/App.tsx`, `frontend/src/components/ShellLayout.tsx`, `frontend/src/components/TutorDrawer.tsx`
- **承接功能节点 (`function_ids`)**：`FN-001`, `FN-002`, `FN-003`, `FN-004`, `FN-005`, `FN-006`
- **允许依赖模块**：`CD-005`
- **严禁依赖模块 (`forbidden_dependencies`)**：无特定禁止
- **配套测试路径 (`test_paths`)**：`tests/test_profile_and_kb_center.py`

## `CD-007` （分层：`plugin` · 已验真）

- **白话一句话职责 (`plain_summary`)**：内置必备 Skills、基线工作台引擎与多宿主配置
- **通俗详解 (`plain_detail`)**：内置 anchorline-architect/governor、kaoyan-tutor-protocol、clean-ui-copy、modern-web-guidance、agy-dev-discipline、tri-track-qa、clean-yourself 与一键引导脚本。
- **设计初衷 (`design_rationale`)**：让协作者克隆仓库即可开箱获得完整基线工作台、研发纪律与多 Agent 自动挂载配置，无需手动拼接本机路径。
- **归属路径 (`owned_paths`)**：`skills/**`, `.agents/**`, `.zcode/**`, `.mcp.json`, `AGENTS.md`, `pyproject.toml`, `scripts/**`
- **核心入口符号 (`entrypoints`)**：`scripts/bootstrap_dev.py`, `skills/anchorline-architect/runtime/scripts/anchorline_cli.py`, `skills/anchorline-architect/runtime/scripts/run_web_hub.py`, `skills/anchorline-architect/runtime/scripts/run_corner_hud.py`, `skills/anchorline-architect/runtime/scripts/run_mcp.py`
- **承接功能节点 (`function_ids`)**：`FN-005`, `FN-006`
- **允许依赖模块**：仅标准库/基础层
- **严禁依赖模块 (`forbidden_dependencies`)**：`frontend/**`
- **配套测试路径 (`test_paths`)**：`scripts/bootstrap_dev.py`

## `CD-008` （分层：`plugin` · 已验真）

- **白话一句话职责 (`plain_summary`)**：覆盖双核底座、四槽编译、10角色多Agent、十域交互与纸电导出的自动化测试套件
- **通俗详解 (`plain_detail`)**：统一归口 tests/** 下全部既有回归测试与 v2.0 全量功能闭环测试，防止产生未归属孤儿测试文件。
- **设计初衷 (`design_rationale`)**：将 tests/** 显式纳入独立测试代码节点，确保新增测试套件通过 PATH-03 归属门禁且不反向污染生产层依赖。
- **归属路径 (`owned_paths`)**：`tests/**`
- **核心入口符号 (`entrypoints`)**：`tests/test_domain_and_schema.py`, `tests/test_mcp_api.py`, `tests/test_full_scale_features.py`
- **承接功能节点 (`function_ids`)**：`FN-001`, `FN-002`, `FN-003`, `FN-004`, `FN-005`, `FN-006`
- **允许依赖模块**：`CD-001`, `CD-002`, `CD-003`, `CD-004`, `CD-005`
- **严禁依赖模块 (`forbidden_dependencies`)**：`frontend/**`
- **配套测试路径 (`test_paths`)**：`tests/test_domain_and_schema.py`, `tests/test_facade_context_bridge.py`, `tests/test_mcp_api.py`, `tests/test_profile_and_kb_center.py`, `tests/test_ukb_core_and_growth.py`, `tests/test_full_scale_features.py`

