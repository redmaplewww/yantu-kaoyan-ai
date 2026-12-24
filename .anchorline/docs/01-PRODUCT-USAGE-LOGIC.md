<!-- anchorline-source-sha256: d5f27aa70658b79afeafa5a42439ee953de52cf9f9f08e2024fdc9ab29dc6aee -->
<!-- anchorline-doc-sha256: abe08473785498f41f92aabfaeda4e03db37e15c2137ddf77a757b43990ee09d -->
# 01 · 产品维度规范与使用逻辑图解说明 (`PRD-*`)

> **所属项目**：研途 (Yantu · 考研全流程辅导 AI) ｜ **基线状态**：已锁定 (v1.6) ｜ **Revision**：`r33` ｜ **同源渲染**：由 `.anchorline/baseline.json` 自动生成，严禁手改本文档


本文档对应架构流程图 [`../diagrams/project-flowchart.svg`](../diagrams/project-flowchart.svg) 顶层 **L1 产品维度泳道**。任何代码或功能修改若在未获 `AMD-*` 批准的情况下改变了下述已锁定节点的 `usage_logic`（用户操作序列、系统反馈契约或公共入口），均将被审计器判定为 **`UNAPPROVED_USAGE_DRIFT`**。

## `PRD-001` 今日书桌与个人资料工作台（v1 · 已验真 · 🔒 已锁定基线）

- **白话一句话职责 (`plain_summary`)**：日常备考排程、专注打分与考生画像管理
- **通俗详解 (`plain_detail`)**：提供生物钟日程、微习惯印章打卡、SVG 番茄专注表盘、五维能力雷达、预估总分成长折线、晚间复盘时间线、心晴急救箱，以及三维考生画像、防囤积主线书单与 JSON 备份。
- **设计初衷 (`design_rationale`)**：将高频日常节奏、打分雷达与个人画像集中于书斋首组，降低长周期备考认知负担。
- **目标角色与场景**：考研备考考生 — 建立稳定的每日复习节奏，透明掌握成长趋势并维护个人备考档案。
- **交互入口面**：左侧导航 · 日常与个人（今日书桌 / 个人资料）
- **受保护公共入口标识**：`/api/dashboard`, `/api/tasks`, `/api/habits/toggle`, `/api/pomodoro/complete`, `/api/reviews`, `/api/profile`
- **明确非目标**：不强制锁死用户学习时间或把经验阈值设为硬门槛

### 产品使用逻辑契约（User-Observable Usage Logic）

| 步序 | 用户触发动作 (User Action) | 系统必有反馈 (System Response) | 出口状态 (Exit State) |
| --- | --- | --- | --- |
| Step  | 打开今日书桌，勾选任务/微习惯并完成一次番茄专注或晚间复盘 | 更新任务状态、计算五维打分并重绘雷达与成长折线 | 任务/习惯/番茄记录落库并刷新综合分 |
| Step  | 进入个人资料维护三维画像、志愿目标与建议阈值 | 校验并持久化用户扩展画像与阈值，同步影响后续规划与建议 | 画像、书单与阈值覆盖生效并可导出备份 |

### 验收标准 (Acceptance Criteria)

- [x] 可勾选任务与微习惯、运行 SVG 番茄表盘并持久化今日复盘与综合分
- [x] 可读写三维考生画像、书单、场景模式、可调建议阈值并导出 JSON 备份

## `PRD-002` 择校与规划工作台（v1 · 已验真 · 🔒 已锁定基线）

- **白话一句话职责 (`plain_summary`)**：强溯源择校漏斗、PK 台与四阶段规划
- **通俗详解 (`plain_detail`)**：覆盖专业方向诊断、强溯源择校漏斗与并排 PK 台、四节点动态择校校准器、四阶段动态规划与考务关键日历时间轴。
- **设计初衷 (`design_rationale`)**：考情决策直接决定上岸概率，必须在数据库底层强约束溯源来源。
- **目标角色与场景**：考研备考考生 — 用可核验的官方考情数据完成专业选择、目标锁定与阶段规划。
- **交互入口面**：左侧导航 · 宏观规划（择校与规划）
- **受保护公共入口标识**：`/api/schools`, `/api/schools/target`, `/api/macro/plan`, `/api/macro/milestones`
- **明确非目标**：不编造未经研招网或目标校公告证实的招生数据

### 产品使用逻辑契约（User-Observable Usage Logic）

| 步序 | 用户触发动作 (User Action) | 系统必有反馈 (System Response) | 出口状态 (Exit State) |
| --- | --- | --- | --- |
| Step  | 按 A/B 区与卷种筛选院校，勾选 2–4 所 PK 并锁定稳妥目标 | 按地区与数学卷种过滤强溯源院校并渲染并排对比卡 | 目标志愿落库并关联来源出处 |

### 验收标准 (Acceptance Criteria)

- [x] 无 source_ref 的考情记录被数据库 CHECK 约束拒绝入库
- [x] 支持勾选 2–4 所院校展开并排 PK 对比与考务时间轴展示

## `PRD-003` 四科提分工坊集群（v2 · 已验真 · 🔒 已锁定基线）

- **白话一句话职责 (`plain_summary`)**：数英政专四科全闭环提分工坊
- **通俗详解 (`plain_detail`)**：包含数学（五卷种考纲与三层讲解/错题断点与草稿分离/L1-L3变式/费曼追问/热力雷达微测/10分钟计算力热身/纸质docx导出）、英语（四模式立体翻卡与顽固词串词短文/点词精读与六类干扰雷达/四步翻译与作文精批/反模板语料/TTS意群跟读/模拟资料）、政治（五科图谱与史纲时间轴/微习惯/单选与多选A-B双轨排雷刷题/时政映射/分析题三阶抽背评测/模拟卷）与专业课（多格式文件上传编译与多书观点并存/知识树/回忆版真题溯源推导/文理双轨闪卡与精批/跨考先修清单与术语翻译）。
- **设计初衷 (`design_rationale`)**：四科认知规律不同，分设专用交互工作台以消除通用聊天框低效感。
- **目标角色与场景**：考研备考考生 — 针对四科不同提分规律执行高频闭环练习与错题彻底销项。
- **交互入口面**：左侧导航 · 四科工坊（数学/英语/政治/专业课）
- **受保护公共入口标识**：`/api/math/workspace`, `/api/english/workspace`, `/api/politics/workspace`, `/api/major/workspace`, `/api/subjective/submit`
- **明确非目标**：不强制绑定单一付费云端 OCR/ASR 供应商；采用零依赖本地文档解析、结构化草稿分离与浏览器原生语音能力渐进增强

### 产品使用逻辑契约（User-Observable Usage Logic）

| 步序 | 用户触发动作 (User Action) | 系统必有反馈 (System Response) | 出口状态 (Exit State) |
| --- | --- | --- | --- |
| Step  | 在对应学科工坊切换卷种并执行录错题、刷变式、翻词卡、精读或编译讲义 | 按卷种加载对应考纲、错题、词卡与资料，提供稿纸公式块、热力格与立体翻卡交互 | 错题、变式结果、单词评分与主观题草稿持久保存 |

### 验收标准 (Acceptance Criteria)

- [x] 数学五卷种与英语二卷种经 SegmentedControl 切换且无双层 Tab 堆叠
- [x] 数学含热力矩阵与三振圆点，英语含居中翻卡台与句法切分，政治含双轨排雷与时间轴，专业课含参考书编译

## `PRD-004` 全真模考舱与复试调剂工作台（v1 · 已验真 · 🔒 已锁定基线）

- **白话一句话职责 (`plain_summary`)**：双盲全真模考、14 天冲刺与复试调剂
- **通俗详解 (`plain_detail`)**：提供两天四科连考日程、耗时热力与止损线、考前 14 天极简冲刺清单，以及考后三档估分、学术简历结构与导师 50 问、英文口语定制和调剂硬门槛交互自查器。
- **设计初衷 (`design_rationale`)**：真实考场无提示无资料，须通过服务端盲测门禁还原压力并衔接考后决策。
- **目标角色与场景**：考研备考考生 — 提前适应考场节奏并平滑完成考后估分、复试准备与调剂决策。
- **交互入口面**：左侧导航 · 实战与考后（全真模考舱 / 复试与调剂）
- **受保护公共入口标识**：`/api/mockexam/workspace`, `/api/reexam/workspace`, `/api/exam-reexam/estimate`
- **明确非目标**：不预测或承诺真实录取分数线

### 产品使用逻辑契约（User-Observable Usage Logic）

| 步序 | 用户触发动作 (User Action) | 系统必有反馈 (System Response) | 出口状态 (Exit State) |
| --- | --- | --- | --- |
| Step  | 启动严格盲测或录入回忆估分与调剂专业代码进行自查 | 隔离答案与模板大类，计算保守/中性/乐观三档估分并校验调剂代码前缀 | 完成盲测小测、冲刺勾选与估分/调剂资格自查 |

### 验收标准 (Acceptance Criteria)

- [x] mock_exam_strict 模式下上下文编译器物理屏蔽 syllabus/exams/templates/memory 四大类
- [x] 调剂自查器实时校验国家线、统考科目与专业代码前四位硬门槛

## `PRD-005` 双实例知识库中心（v1 · 已验真 · 🔒 已锁定基线）

- **白话一句话职责 (`plain_summary`)**：双实例知识库浏览、编译与盲测沙盒
- **通俗详解 (`plain_detail`)**：支持公共/个人双库 K1–K4 过滤浏览、手动建卡与四模式文档编译、道/术/戒三柱与盲区/L3 原理桥可视化、试用验证圆点队列与四槽盲测沙盒。
- **设计初衷 (`design_rationale`)**：将双核知识库、生长图谱与盲测沙盒完全透明化，使学生理解并掌控自己的知识资产。
- **目标角色与场景**：考研备考考生 — 透明浏览、沉淀、验证并管控公共权威知识与个人演化知识。
- **交互入口面**：左侧导航 · 知识库与底座（知识库中心）
- **受保护公共入口标识**：`/api/kb/overview`, `/api/kb/entries`, `/api/kb/compile-doc`, `/api/kb/living-graph`, `/api/kb/trials/{entry_id}/validate`, `/api/kb/context-preview`
- **明确非目标**：不使用向量切片 embedding 作为检索机制

### 产品使用逻辑契约（User-Observable Usage Logic）

| 步序 | 用户触发动作 (User Action) | 系统必有反馈 (System Response) | 出口状态 (Exit State) |
| --- | --- | --- | --- |
| Step  | 浏览双库条目、提交文档编译、登记盲区并在沙盒检验盲测隔离 | 按 scope/category/domain 检索双库详情，执行文档分节编译与四槽沙盒预览 | 个人知识卡进入试用队列，通过验证后晋升正式态 |

### 验收标准 (Acceptance Criteria)

- [x] 手动新建知识卡默认进入 personal 库 trial 状态，绝不直写 public 或 active
- [x] 沙盒在 mock_exam_strict 下返回完整 excluded_categories 且无泄题条目

## `PRD-006` AI 认知档案与流式导师抽屉（v2 · 已验真 · 🔒 已锁定基线）

- **白话一句话职责 (`plain_summary`)**：流式导师抽屉、认知治理与 ZCode 接入台
- **通俗详解 (`plain_detail`)**：提供宽屏并排停靠流式 AI 导师抽屉（含动作芯片一键写回与候选沉淀采纳）、个人活跃盲区与规则治理、内建 10 角色专业编排引擎、demo/llm/zcode 三通道网关切换、安全护栏与公共待审提案审批台。
- **设计初衷 (`design_rationale`)**：通过统一网关契约把 UI 与底层多 Agent 编排彻底解耦，方便外部团队无缝接入开源 ZCode。
- **目标角色与场景**：考研备考考生 / 多 Agent 开发者 — 在透明可控的盲测策略下获得分步讲解，并查看 AI 认知状态与多 Agent 接入情况。
- **交互入口面**：右侧 AI 导师抽屉 & 左侧导航 · AI 认知与接入
- **受保护公共入口标识**：`/api/ukb/glassbox`, `/api/ukb/rules/{entry_id}`, `/api/agent/status`, `/api/agent/config`, `/api/agent/stream`, `/api/agent/action`, `/api/admin/overview`, `/api/admin/intake/{intake_id}/decide`
- **明确非目标**：不在仓库内硬编码任何真实模型 API Key；外部 LLM/ZCode 凭据仅在运行时通过环境变量或本地内存配置注入

### 产品使用逻辑契约（User-Observable Usage Logic）

| 步序 | 用户触发动作 (User Action) | 系统必有反馈 (System Response) | 出口状态 (Exit State) |
| --- | --- | --- | --- |
| Step  | 唤起右侧 AI 导师抽屉，选择角色/学科/盲测预设并提问 | 编译四槽上下文经 AgentGateway 输出 SSE 流，默认由 DemoRuleAdapter 响应 | 获得带上下文透视的流式辅导结果并记录运行轨迹 |

### 验收标准 (Acceptance Criteria)

- [x] 流式 SSE 输出包含 meta、text_delta、完整 latex_block 与 action_chips
- [x] 后台完整列出 10 大预留 ZCode 角色插槽、安全护栏与公共待审提案队列

