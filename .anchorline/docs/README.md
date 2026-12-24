<!-- anchorline-source-sha256: d5f27aa70658b79afeafa5a42439ee953de52cf9f9f08e2024fdc9ab29dc6aee -->
<!-- anchorline-doc-sha256: 596fafe25962653eb2a081abbe68ce563c4a2887c62381b58a26e39313619453 -->
# 研途 (Yantu · 考研全流程辅导 AI) · 架构图与最高基线文档总索引

> **所属项目**：研途 (Yantu · 考研全流程辅导 AI) ｜ **基线状态**：已锁定 (v1.6) ｜ **Revision**：`r33` ｜ **同源渲染**：由 `.anchorline/baseline.json` 自动生成，严禁手改本文档


## 1. 核心架构视图（先看图，再按需读文档）

- **三维分层架构流程图**：[`../diagrams/project-flowchart.svg`](../diagrams/project-flowchart.svg) — 展示 `PRD(产品使用逻辑) → FN/WF/PRM(功能·工作流·提示词) → CD(代码模块)` 全链路正交架构。
- **同源 Mermaid 流程图源码**：[`../diagrams/project-flowchart.mmd`](../diagrams/project-flowchart.mmd) — 可直接在 Markdown / Git PR 中预览的 `flowchart TB` 文本图。
- **最高基线全景思维导图**：[`../diagrams/master-mindmap.svg`](../diagrams/master-mindmap.svg) — 展示项目四象限路线（产品、功能编排、代码架构、禁区红线与里程碑）。
- **同源 Mermaid 思维导图源码**：[`../diagrams/master-mindmap.mmd`](../diagrams/master-mindmap.mmd) — 四翼可折叠导图的文本镜像。
- **最近一次改动冲击差异图**：[`../diagrams/change-delta.svg`](../diagrams/change-delta.svg) — 高亮最近一次改动的源码模块及逆向传导的产品/功能影响。
- **实时双端工作台**：侧边栏 MCP App `ui://anchorline/capsule.html` 与本地 Web 大屏总台 `http://127.0.0.1:18920`（按需启动）。

## 2. 配套解释文档目录（双向索引校验）

| 文档路径 | 核心解释职责 | 何时必须查阅 |
| --- | --- | --- |
| [`00-SUPREME-BASELINE.md`](./00-SUPREME-BASELINE.md) | 最高基线宪章与阶段路线 | 每次会话开工前必读；核查北极星目标、禁区红线与当前焦点 |
| [`01-PRODUCT-USAGE-LOGIC.md`](./01-PRODUCT-USAGE-LOGIC.md) | 产品维度与使用逻辑图解 | 涉及交互入口、用户步骤、界面状态或产品验收时必读 |
| [`02-FUNCTION-WORKFLOW-PROMPT.md`](./02-FUNCTION-WORKFLOW-PROMPT.md) | 功能契约·软件工作流·系统提示词参照册 | 修改业务逻辑、排查工作流或怀疑系统提示词偏离时必读 |
| [`03-CODE-ARCHITECTURE-BOUNDARY.md`](./03-CODE-ARCHITECTURE-BOUNDARY.md) | 代码架构边界与解耦门禁 | 新增/修改源码模块、核查允许/禁止跨层依赖与测试门禁时必读 |
| [`04-COUPLING-MATRIX-AND-ADR.md`](./04-COUPLING-MATRIX-AND-ADR.md) | 三维耦合矩阵与受控变更日志 | 评估某次改动跨层冲击面、查阅历次基线修订单(AMD-*)时必读 |
