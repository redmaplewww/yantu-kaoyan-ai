# 架构与接口参考手册

本文档提供「研途」当前 v2.0 代码基线的精确目录职责、数据边界、REST/SSE 路由清单及 stdio MCP 协议速查。

---

## 1. 目录结构

```text
.
├── backend/
│   ├── main.py                      # FastAPI 入口、基础 REST/SSE 路由与 SPA 静态托管
│   ├── settings.py                  # 数据目录与双实例 UKB 路径解析
│   ├── db/
│   │   ├── app_schema.sql           # 26 张关系型业务状态表（WAL + 外键约束）
│   │   ├── connection.py            # SQLite 连接与初始化
│   │   └── seed_demo.py             # 首次启动演示数据（u_demo / 2027 考季）
│   ├── ukb_core/
│   │   ├── schema.sql               # UKB v3.1 同构 35 基础表 + 4 生长旁路表
│   │   ├── domain_pack.py           # 领域包与可调阈值加载器
│   │   ├── writer.py                # 事务写入、active 防覆写、审计哈希链、脱敏校验
│   │   ├── growth.py                # 双语去外壳、盲区合并、5A+5B 三轮验证、L3 原理桥
│   │   ├── hierarchy.py             # K1–K4 层级构建与 CategoryGuard 双盲拦截
│   │   └── facade.py                # Public + Personal 双实例联邦门面
│   ├── kb/
│   │   └── context_compiler.py      # 无 RAG 四槽位确定性上下文编译器
│   ├── agent_bridge/
│   │   ├── contracts.py             # AgentRole / ContextPacket / StreamEvent 契约
│   │   ├── gateway.py               # 适配器工厂与网关
│   │   ├── demo_adapter.py          # 默认零依赖演示适配器
│   │   └── zcode_adapter.py         # 开源 ZCode CLI 隔离启动与 stream-json 解析
│   └── mcp_server/
│       └── kaoyan_mcp.py            # 零依赖 stdio JSON-RPC 2.0 MCP 服务（4 工具）
├── config/
│   ├── kaoyan_domain_pack.json      # kaoyan-ukb-pack/1.0 领域本体数据包
│   └── advisory_thresholds.json     # 非阻断建议阈值配置
├── frontend/                        # React 18 + TypeScript + Vite（书院纸感 11 工作台）
│   └── src/
│       ├── styles/{tokens.css,app.css}
│       ├── components/{ShellLayout.tsx,TutorDrawer.tsx,ui.tsx}
│       └── views/                   # 11 个工作台视图
├── zcode-plugin/                    # 开源 ZCode 本地插件骨架与辅导协议 Skill
├── tests/                           # 6 个测试模块（29 项自动化用例）
├── docs/                            # 设计方案、交接手册与接口文档
└── .anchorline/                     # 最高基线 v1.0（baseline.json / 图档 / 00–04 文档 / 离线工作台）
```

---

## 2. 数据边界与持久化

- **`data/public_kb/ukb.sqlite`**：公共权威知识库（只读联邦挂载，保护官方考纲/真题/考情不被自动流程覆写）。
- **`data/users/<user_id>/personal_kb/ukb.sqlite`**：每生独立私有知识库（读写隔离，自动写入仅允许 `trial / candidate / quarantined`）。
- **`data/app_state.sqlite`**：26 张关系型业务表（用户画像、强溯源考情、四阶段规划、日程任务、番茄钟、微习惯、日常五维打分、成长曲线、考纲节点、错题本、三阶变式、费曼记录、词库与阅读池、专业课导入、模考与复试记录、多 Agent 运行轨迹）。
- **无损用户扩展文件**（`data/users/<user_id>/`）：为保持 26 表冻结 Schema 兼容性，补充画像、个人阈值覆盖与反馈日志落盘至：
  - `profile_ext.json`：本科院校、四六级成绩、黄金精力时段、讲解风格、场景模式、主线书单。
  - `thresholds_override.json`：用户自定义的非阻断建议阈值覆盖。
  - `feedback.jsonl`：问题与建议反馈记录。

---

## 3. FastAPI 基础 REST 与 SSE 路由速查

| 域 | 方法与路径 | 说明 |
| :--- | :--- | :--- |
| 系统 | `GET /api/health` | 健康检查与后端适配器标识 |
| 今日书桌 | `GET /api/dashboard` | 仪表盘聚合（倒计时、任务、习惯、五维打分、成长曲线） |
| 今日书桌 | `POST /api/tasks`、`POST /api/tasks/toggle` | 新增/勾选日程任务 |
| 今日书桌 | `POST /api/habits/toggle`、`POST /api/pomodoro/complete`、`POST /api/reviews` | 习惯打卡、完成番茄钟、晚间复盘 |
| 个人资料 | `GET /api/profile`、`PUT /api/profile` | 三维画像与书单读取/更新 |
| 个人资料 | `PUT /api/profile/thresholds`、`GET /api/profile/export`、`POST /api/feedback` | 建议阈值覆盖、JSON 备份导出、反馈提交 |
| 择校规划 | `GET /api/schools`、`POST /api/schools/target` | 强溯源院校筛选与冲稳保目标锁定 |
| 择校规划 | `GET /api/macro/plan`、`GET /api/macro/milestones` | 四阶段规划与考务节点 |
| 数学工坊 | `GET /api/math/workspace`、`POST /api/math/errors`、`POST /api/math/drills/submit`、`POST /api/math/feynman/submit` | 五套考纲、错题断点、三阶变式、费曼记录 |
| 英语工坊 | `GET /api/english/workspace`、`POST /api/english/vocab/rate`、`POST /api/english/vocab/notebook/toggle`、`POST /api/english/reading/import` | 词库 FSRS 评分、生词本、待读导入 |
| 政治与专业课 | `GET /api/politics/workspace`、`GET /api/major/workspace`、`GET /api/pol-major/workspace`、`POST /api/subjective/submit` | 五科图谱、参考书编译、主观题存档 |
| 模考与复试 | `GET /api/mockexam/workspace`、`GET /api/reexam/workspace`、`GET /api/exam-reexam/workspace`、`POST /api/exam-reexam/estimate` | 模考舱、14 天冲刺、三档估分与调剂 |
| 知识库中心 | `GET /api/kb/overview`、`GET /api/kb/entries`、`GET /api/kb/entries/{entry_id}` | 双库统计、过滤检索与详情溯源 |
| 知识库中心 | `POST /api/kb/entries`、`POST /api/kb/compile-doc` | 新建个人知识卡（`trial`）、文档编译 |
| 知识库中心 | `GET /api/kb/living-graph`、`POST /api/kb/trials/{entry_id}/validate`、`POST /api/kb/context-preview` | 道/术/戒图谱、三轮验证晋升、四槽盲测沙盒 |
| 认知档案 | `GET /api/ukb/glassbox`、`PATCH /api/ukb/rules/{entry_id}`、`POST /api/ukb/gaps`、`POST /api/ukb/gaps/{gap_id}/resolve` | 盲区与个人规则治理 |
| 多 Agent 与后台 | `GET /api/agent/status`、`POST /api/agent/stream`、`GET /api/admin/overview` | 角色与盲测状态、SSE 流式辅导、10 角色插槽与护栏 |

> 非 `/api/*` 路径自动回退托管 `frontend/dist/index.html`（SPA 路由兜底）。

---

## 4. stdio MCP 服务（`backend/mcp_server/kaoyan_mcp.py`）

零第三方依赖实现 JSON-RPC 2.0 MCP 协议，提供 4 个标准工具：

| 工具名 | 参数概要 | 安全门禁 |
| :--- | :--- | :--- |
| `kaoyan_consult_kb` | `query`, `domain`, `mode`, `blind_preset` | 服务端执行 `CategoryGuard` 盲测过滤 |
| `kaoyan_read_kb` | `scope`, `entry_id`, `blind_preset` | 越界返回 `OUT_OF_BLIND_SCOPE` |
| `kaoyan_get_student_twin` | `user_id`, `subject` | 隔离读取指定学生画像与薄弱盲区 |
| `kaoyan_stage_evolution` | `user_id`, `payload` | 仅允许 `trial / candidate / quarantined`，硬拒 `active` |

---

## 5. v2.0 新增闭环模块与核心路由

- **`backend/agent_bridge/roles.py`**：10 角色专业编排器（系统提示词、协同路由、离线专家推理与可执行动作芯片）。
- **`backend/agent_bridge/llm_adapter.py`**：OpenAI 兼容流式 `/chat/completions` 适配器（`<think>` 剥离、整块 `latex_block` 拆分、受双盲守卫保护的 4 工具循环）。
- **`backend/kb/export_center.py`**：纯 Python 零依赖 Word OOXML `.docx` 与 A4 可打印 HTML 导出（无答案错题卷+解析卷、三科口袋卡、复试学术简历）。
- **`backend/kb/doc_ingestor.py`**：`.txt / .md / .docx / .pdf` 多格式解析、多参考书冲突并存检测与 OCR/草稿题干错步分离器。
- **`backend/kb/domain_engines.py`**：专业方向诊断、扩充院校池、新旧大纲对比、防崩盘重排、假努力识别、五卷种计算力热身、英语四模式词测与顽固词微短文/精批、政治 A/B 双轨多选刷题与三阶抽背、专业课回忆真题推导与黑话翻译、严格双盲模考运行器、复试导师 50 问/英文自述/套磁信/调剂核验。
- **`backend/kb/v2_routes.py`**：挂载全部 v2.0 REST 路由（`/api/agent/{config,action}`、`/api/auth/{users,register,guest}`、`/api/export/{error-paper,pocket-cards,resume}`、`/api/kb/upload-doc`、`/api/ocr/parse`、`/api/macro/{diagnose-major,calibrate,syllabus-diff,replan,stage-gate/*}`、`/api/schools/import-preset`、`/api/habits/rest-voucher`、`/api/reviews/auto-score`、`/api/math/{explain,calc-warmup*,radar-quiz*,errors/*/variants}`、`/api/english/{vocab/*,reading/*,corpus,materials}`、`/api/politics/{mcq*,recite-eval,mock-paper}`、`/api/major/{nodes/mastery,past-exam/derive,terms,jargon-translate}`、`/api/subjective/grade`、`/api/mockexam/{start,submit,sprint-state}`、`/api/reexam/{resume,pressure-questions,mock-interview,oral-intro,outreach-email,adjust-check}`、`/api/admin/intake/{id}/decide`）。
