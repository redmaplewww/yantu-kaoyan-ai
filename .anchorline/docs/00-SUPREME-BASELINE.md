<!-- anchorline-source-sha256: d5f27aa70658b79afeafa5a42439ee953de52cf9f9f08e2024fdc9ab29dc6aee -->
<!-- anchorline-doc-sha256: 5044b891b6a4e7cf9084ad40290af970a0c7c0ce45297a77e0588fd3b992303c -->
# 00 · 最高基线宪章与开发路线 (Supreme Baseline)

> **所属项目**：研途 (Yantu · 考研全流程辅导 AI) ｜ **基线状态**：已锁定 (v1.6) ｜ **Revision**：`r33` ｜ **同源渲染**：由 `.anchorline/baseline.json` 自动生成，严禁手改本文档


## 1. 北极星定位与开发主线

- **一句话定义**：基于无 RAG 双实例 UKB 知识库与开源 ZCode 多 Agent 接入协议的考研全流程学习书桌
- **最高愿景与主线原则**：覆盖择校规划、日常五维打分与成长曲线、数英政专四科提分闭环、双盲全真模考与复试调剂；坚持无向量切片确定性上下文装配、考情强溯源防幻觉与个人认知受控自进化。
- **综合完成度**：**100.0%**（其中三线证据齐备已验真：**100.0%**；已实现含待验：**100.0%**）
  - 产品维度 (`PRD-*`)：100.0%（已验真 100.0%）
  - 功能维度 (`FN-*`)：100.0%（已验真 100.0%）
  - 代码维度 (`CD-*`)：100.0%（已验真 100.0%）

## 2. 当前修改焦点与下一步航向

- **当前认领节点**：`PRD-001, PRD-002, PRD-003, PRD-004, PRD-005, PRD-006, FN-001, FN-002, FN-003, FN-004, FN-005, FN-006, CD-001, CD-002, CD-004, CD-005, CD-006, CD-008`
- **当前修改内容说明**：执行 v2.0 全量开发：数据层微升级、10角色多Agent与LLM通道、零依赖docx/文档解析/十域引擎、FastAPI全路由与11工作台全交互闭环
- **允许触碰的代码范围**：`.gitignore, LICENSE, README.md, UKB复用与改造适配方案.md, backend/__init__.py, backend/agent_bridge/**, backend/db/**, backend/kb/**, backend/main.py, backend/mcp_server/**, backend/settings.py, backend/ukb_core/**, config/**, docs/*.md, frontend/index.html, frontend/package.json, frontend/pnpm-lock.yaml, frontend/src/**, frontend/tsconfig.json, frontend/vite.config.ts, requirements.txt, tests/**, tests/test_domain_and_schema.py, tests/test_facade_context_bridge.py, tests/test_mcp_api.py, tests/test_profile_and_kb_center.py, tests/test_ukb_core_and_growth.py, zcode-plugin/**, 功能全景设计方案.md, 知识库与自进化设计方案.md`
- **受牵连耦合面**：产品 `PRD-001, PRD-002, PRD-003, PRD-004, PRD-005, PRD-006` ｜ 功能 `FN-001, FN-002, FN-003, FN-004, FN-005, FN-006` ｜ 工作流 `WF-001, WF-002, WF-003, WF-004` ｜ 提示词 `PRM-001`
- **下一步推进方向**：
  1. 升级 app_schema.sql CHECK 约束与幂等迁移，补齐五卷种与双英语种子数据
  1. 新建 backend/agent_bridge/roles.py、llm_adapter.py 与 zcode-plugin 角色技能包
  1. 新建 backend/kb/export_center.py、doc_ingestor.py、domain_engines.py
  1. 扩展 backend/main.py 与全部 11 个前端工作台

## 3. 严禁漂移红线与非目标边界 (`BND-*`)

| ID | 类别 | 红线规则（违反即判定路线漂移） | 自动拦截特征 | 设立依据 |
| --- | --- | --- | --- | --- |
| `BND-001` | scope_non_goal | 禁止引入向量切片 Embedding RAG，所有知识检索须经由 UKB K0–K4 结构化卡片与四槽位 ContextCompiler 确定性装配。 | `re:(sentence_transformers|chromadb|pinecone|milvus|qdrant|faiss)` | 数学推导、考纲前提与政策事实要求严格完整与可溯源，向量切片相似度召回会导致漏条件与幻觉。 |
| `BND-002` | scope_non_goal | 禁止自动进化写入直写 active 状态；考情事实表 admission_yearly_facts 必须具备非空 source_ref。 | `re:INSERT INTO admission_yearly_facts.*''` | 保护公共权威考纲与考情不被模型幻觉污染，个人经验必须经独立验证轮次后方可晋升为正式规则。 |
| `BND-003` | scope_non_goal | 禁止考生端界面出现全大写英文眉标、版本号徽章后缀、静态凑数 KPI 或工程实现黑话（无 RAG / SQLite / WAL）。 | `re:className="[^"]*view-sub`, `re:data-version-badge=` | 面向备考用户的界面须保持书院纸感护眼体验，不泄露内部实现术语或填充无意义微文案。 |
| `BND-004` | scope_non_goal | 禁止将 config/advisory_thresholds.json 中的阶段参考分、止损分钟数、五维权重等经验阈值硬编码为阻断门禁。 | - | 经验参数因考生基础与备考阶段而异，只作温和提醒与参考，不作死锁式硬阻断。 |

## 4. 阶段里程碑路线图 (`MS-*`)

| 里程碑 | 名称 | 状态 | 进度 | 核心目标 | 目标日期 |
| --- | --- | --- | --- | --- | --- |
| `MS-001` | 双核数据底座与领域包 | completed | 100.0% (3/3 已验) | 完成领域数据包、26 表业务状态库与双实例 UKB 39 表内核及生长机制 | - |
| `MS-002` | 四槽编译与 ZCode/MCP 接入层 | completed | 100.0% (4/4 已验) | 完成四槽确定性上下文编译器、双适配器 AgentGateway、stdio MCP 服务与 FastAPI 47 路由 | - |
| `MS-003` | 书院纸感 UI 与 v1.0 基线封板 | completed | 100.0% (12/12 已验) | 完成书院纸感 11 工作台 49 页签视觉重构、全套文档脱敏收口与 v1.0 基线正式封板 | - |
| `MS-004` | v2.0 全量十域闭环、10角色多Agent引擎与纸电导出 | completed | 100.0% (1/1 已验) | 完成 10 角色多 Agent 编排、demo/llm/zcode 三通道网关、零依赖 docx/HTML 导出、多格式文档/草稿解析以及全部 11 个工作台十域完整交互闭环 | - |

## 5. 实验沙盒豁免白名单 (`meta.sandbox_whitelist`)

以下目录内的临时实验文件不计入业务改动、不参与孤儿文件阻断，可放心用于技术验证：

| 通配路径 | 审计语义 |
| --- | --- |
| `scratch/**` | 归入 `sandbox_files[]` 温和展示，不触发 `PATH-03` |
| `playground/**` | 归入 `sandbox_files[]` 温和展示，不触发 `PATH-03` |
| `tmp/**` | 归入 `sandbox_files[]` 温和展示，不触发 `PATH-03` |
| `scripts/tmp/**` | 归入 `sandbox_files[]` 温和展示，不触发 `PATH-03` |
| `data/**` | 归入 `sandbox_files[]` 温和展示，不触发 `PATH-03` |
| `frontend/node_modules/**` | 归入 `sandbox_files[]` 温和展示，不触发 `PATH-03` |
| `frontend/dist/**` | 归入 `sandbox_files[]` 温和展示，不触发 `PATH-03` |
| `docs/zcode-tasks/**` | 归入 `sandbox_files[]` 温和展示，不触发 `PATH-03` |

## 6. 全局最高优先级人工批注 (`GLOBAL · must_obey`)

_暂无全局 must_obey 人工批注。_

## 7. 产品设计思路与受控演进 (`product_design_philosophy`)

### 无 RAG 双核知识库 + 书院纸感考研全流程学习书桌

解决考生备考中资料割裂、假努力、AI 幻觉编造考情、模考泄题与千篇一律后台界面五大痛点，构建可溯源、可盲测、可自进化的全周期辅导底座。

| 原则 ID | 原则名称 | 解决的真实痛点 | 设计做法 |
| --- | --- | --- | --- |
| `DP-01` | 零向量切片确定性知识装配 | 传统向量切片 RAG 在数学公式、考纲前提与跨章节推理中易出现断章取义、漏条件与不可控幻觉。 | 采用 K0–K4 结构化卡片、考纲编号与四槽位 ContextCompiler 确定性装配上下文，每条结论可溯源至原卡片与页码。 |
| `DP-02` | 双核联邦与每生隔离演化 | 单一数据库既难以隔离每生私有错题演化，又容易污染公共权威考纲与真题。 | Public UKB 只读挂载权威考纲/真题/考情；Personal UKB 每生独立读写，沉淀错因、道术戒三柱与 L3 跨域原理桥；高频交易落 app_state.sqlite。 |
| `DP-03` | 服务端双盲防剧透门禁 | 普通提示词约束容易被诱导绕过，在模考或苏格拉底讲题时提前剧透标准答案。 | 服务端 CategoryGuard 在模考、启发讲题、费曼盲测模式下物理屏蔽真题/模板/病灶大类，防模型凭上下文泄题。 |
| `DP-04` | 书院纸感护眼书桌与软阈值提醒 | 传统后台灰框堆砌与死板硬门禁会加重备考焦虑，削弱长周期专注感。 | 前端采用宣纸暖底、黛青主色、朱砂印记与衬线标题，清除一切工程黑话与废话小字；将所有经验阈值外置为可调提醒。 |

允许随考研教研认知与多 Agent 能力受控演进，但必须保持无向量切片 RAG、强溯源防幻觉与双盲防剧透底线。

1. **第 1 步**：
2. **第 2 步**：

| 层级 | 全系统功能总结 |
| --- | --- |
| L1 产品体验层 | 围绕 5 分组 11 工作台 49 二级页签提供从择校、规划、四科提分、全真模考到复试调剂与知识库透明治理的一体化书院纸感书桌，配合可停靠流式 AI 导师抽屉。 |
| L2 功能与编排层 | 由四槽位 ContextCompiler、双实例 UKB 事务写入与生长引擎、可切换 AgentGateway（默认 Demo / 可切开源 ZCode CLI）与 4 工具 stdio MCP 构成确定性编排层。 |
| L3 代码架构层 | 前端 React 18 + TS + Vite 原生 SVG 可视化组件，后端 FastAPI 47 路由托管 SPA 并连接 app_state.sqlite（26 表）与双实例 ukb.sqlite（39 表），领域本体外置 config/kaoyan_domain_pack.json。 |

