<!-- anchorline-source-sha256: 82fe8587e32bc425a2505e1bdf37a0c46c4f11cfed964ab06228cc18d18a51f5 -->
<!-- anchorline-doc-sha256: f0297b0072f7d3c773e0c166066083821205d7b66fbfd8674bed8322418242b5 -->
# 02 · 功能契约 · 软件工作流(`WF-*`) · 系统提示词(`PRM-*`) 参照手册

> **所属项目**：研途 (Yantu · 考研全流程辅导 AI) ｜ **基线状态**：已锁定 (v1.4) ｜ **Revision**：`r20` ｜ **同源渲染**：由 `.anchorline/baseline.json` 自动生成，严禁手改本文档


> **排障与防漂移参照说明**：当你在开发过程中怀疑「原来设计的软件工作流程或系统提示词是不是写错了，或者被某次改动改坏了」时，直接在本手册或运行 `anchorline ref <ID/关键词>` 对照原始基线快照与哈希。

## 一、功能能力契约 (`FN-*`)

### `FN-001` 今日书桌聚合与三维画像读写（v1 · 已验真）

- **白话一句话职责 (`plain_summary`)**：书桌聚合与无损扩展画像管理功能
- **通俗详解 (`plain_detail`)**：承载 /api/dashboard、任务/习惯/番茄/复盘写入及 /api/profile* 扩展配置与备份导出。
- **设计初衷 (`design_rationale`)**：把高频日常状态聚合与无损用户扩展配置文件合并于同一契约下，保持 26 表冻结 Schema 稳定。
- **能力摘要**：
- **三维耦合锚点**：上承产品 `PRD-001` ｜ 挂载工作流 `-` ｜ 挂载提示词 `-` ｜ 下辖代码 `CD-002, CD-005, CD-006`
- **输入契约**：user_id；task/habit toggle payload；profile_ext & thresholds override
- **输出契约**：DashboardData JSON；merged ProfileData JSON；JSON backup export
- **状态流转**：task: pending -> done；review: draft -> saved -> score_updated
- **异常与恢复兜底**：接口异常时显示带重试按钮的错误提示，保留本地输入状态

### `FN-002` 强溯源择校筛选与阶段规划（v1 · 已验真）

- **白话一句话职责 (`plain_summary`)**：强溯源择校查询与阶段规划功能
- **通俗详解 (`plain_detail`)**：提供院校筛选、2–4 所并排 PK、冲稳保志愿锁定、四阶段规划及考务节点读取。
- **设计初衷 (`design_rationale`)**：使用数据库级 CHECK 约束彻底杜绝无出处考情入库。
- **能力摘要**：
- **三维耦合锚点**：上承产品 `PRD-002` ｜ 挂载工作流 `-` ｜ 挂载提示词 `-` ｜ 下辖代码 `CD-001, CD-002, CD-005, CD-006`
- **输入契约**：zone；math_type；target school lock payload
- **输出契约**：filtered schools & yearly facts；target school record；stage plans & milestones
- **状态流转**：school_target: candidate -> locked(reach|match|safe)
- **异常与恢复兜底**：CHECK 约束拦截时返回 4xx 结构化错误信息，不写入脏记录

### `FN-003` 四科工坊数据与练习闭环（v1 · 已验真）

- **白话一句话职责 (`plain_summary`)**：四科提分工坊数据与交互闭环
- **通俗详解 (`plain_detail`)**：聚合数学、英语、政治、专业课四科全部工作台接口与主观题存档能力。
- **设计初衷 (`design_rationale`)**：通过统一工作台接口与卷种参数驱动四科专有交互视图，避免前端硬编码假数据。
- **能力摘要**：
- **三维耦合锚点**：上承产品 `PRD-003` ｜ 挂载工作流 `-` ｜ 挂载提示词 `-` ｜ 下辖代码 `CD-001, CD-002, CD-005, CD-006`
- **输入契约**：math_type/eng_type；error stem & wrong steps；vocab rating；subjective answer
- **输出契约**：workspace nodes/errors/drills/vocab/readings；updated mastery & strike count
- **状态流转**：error: open -> reviewing -> graduated(3/3)；vocab: new -> learning -> review
- **异常与恢复兜底**：提交失败时提示错误并保留文本框草稿，支持重试

### `FN-004` 双盲全真模考与复试调剂研判（v1 · 已验真）

- **白话一句话职责 (`plain_summary`)**：双盲模考隔离与考后估分调剂
- **通俗详解 (`plain_detail`)**：驱动全真模考舱、14 天冲刺清单、考后三档估分及调剂硬门槛核验。
- **设计初衷 (`design_rationale`)**：把防泄题隔离落在服务端 CategoryGuard 与四槽编译器内，前端与提示词均不可放宽。
- **能力摘要**：
- **三维耦合锚点**：上承产品 `PRD-004` ｜ 挂载工作流 `WF-001` ｜ 挂载提示词 `PRM-001` ｜ 下辖代码 `CD-003, CD-004, CD-005, CD-006`
- **输入契约**：blind_preset=mock_exam_strict；raw exam score estimates；major codes
- **输出契约**：mockexam workspace；reexam workspace；three-band score estimate
- **状态流转**：mock: idle -> strict_running -> reviewed
- **异常与恢复兜底**：盲测越界返回 OUT_OF_BLIND_SCOPE 而不是降级输出答案

### `FN-005` 双实例 UKB 联邦与自进化治理（v1 · 已验真）

- **白话一句话职责 (`plain_summary`)**：双库联邦、文档编译与受控自进化
- **通俗详解 (`plain_detail`)**：驱动双库浏览、手动建卡、文档分节编译、生长图谱、5A+5B 三轮验证与四槽盲测沙盒。
- **设计初衷 (`design_rationale`)**：复用成熟 UKB v3.1 事务与生长模型，形成公开权威库与每生私有库的双核联邦。
- **能力摘要**：
- **三维耦合锚点**：上承产品 `PRD-005` ｜ 挂载工作流 `WF-001, WF-002, WF-003` ｜ 挂载提示词 `-` ｜ 下辖代码 `CD-001, CD-003, CD-004, CD-005, CD-006`
- **输入契约**：scope/category/domain/query；new entry or doc text；trial round_ref & outcome
- **输出契约**：KB overview & entry detail；living graph (道/术/戒/gaps/bridges)；context preview
- **状态流转**：entry: trial -> verified(3/3) -> active | quarantined；bridge: candidate -> active(>=2 domains)
- **异常与恢复兜底**：事务失败自动回滚并保持审计哈希链完整

### `FN-006` 四槽编译流式导师与 ZCode MCP 桥接（v1 · 已验真）

- **白话一句话职责 (`plain_summary`)**：流式导师网关、MCP 与 ZCode 接入
- **通俗详解 (`plain_detail`)**：承载 /api/agent/stream、AgentGateway 双适配器切换、kaoyan_mcp.py 与管理总览接口。
- **设计初衷 (`design_rationale`)**：通过标准 AgentStreamEvent SSE 契约与 4 工具 MCP 实现前后端与开源 ZCode 解耦。
- **能力摘要**：
- **三维耦合锚点**：上承产品 `PRD-006` ｜ 挂载工作流 `WF-001, WF-004` ｜ 挂载提示词 `PRM-001` ｜ 下辖代码 `CD-004, CD-005, CD-006`
- **输入契约**：AgentTurnRequest；blind_preset；MCP JSON-RPC calls
- **输出契约**：SSE AgentStreamEvent stream；MCP JSON-RPC responses；admin slots & guardrails overview
- **状态流转**：turn: compiling -> streaming -> done | error
- **异常与恢复兜底**：子进程超时或异常时发出结构化 error SSE 并安全终止进程

## 二、软件工作流程基线参照 (`WF-*`)

### `WF-001` 四槽位无 RAG 上下文编译工作流（v1 · 快照哈希 `7428daff380f`）

- **触发条件**：-
- **当初设计初衷 (Design Rationale)**：以确定性预算裁剪与服务端双盲门禁代替不可预测的向量 Top-K 召回。
- **不可破坏不变量 (Invariants)**：输出包含 slot1/slot2/slot3/slot4 四槽与稳定 context_hash；严格遵守 CategoryGuard 排除集合与 max_chars 预算上限
- **源码锚点提取绑定**：mode=`python_ast_symbol` · path=`backend/kb/context_compiler.py` · symbol=`compile_context`
- **防复发典型反例 (`anti_regression_cases`)**：

| 反例 ID | 触发场景 | 严禁重蹈的禁止行为 | 引入版本 |
| --- | --- | --- | --- |
| `REG-1` | 预算偏紧或严格模考模式下编译四槽上下文 | 超过 max_chars 不裁剪或在 mock_exam_strict 下泄漏被屏蔽大类卡片 | v1 |

| 顺序 | 阶段 ID | 执行主体 | 核心动作 | 守卫条件 (Guard) | 失败分支 (On Fail) | 关联提示词/代码 |
| --- | --- | --- | --- | --- | --- | --- |
|  | `` |  |  | 校验 role / domain / blind_preset | 回退最严默认策略 | `-` |
|  | `` |  |  | 仅读取未屏蔽大类且匹配考季 | 置空越界槽位并记录 excluded_categories | `-` |
|  | `` |  |  | total_chars <= max_chars | 先裁槽 4 再裁槽 3 保障硬约束完整 | `-` |

### `WF-002` UKB 事务写入与防覆写工作流（v1 · 快照哈希 `facefca42718`）

- **触发条件**：-
- **当初设计初衷 (Design Rationale)**：通过事务校验、SHA-256 哈希链与入库提案队列保护权威知识库。
- **不可破坏不变量 (Invariants)**：自动写入仅允许 trial / candidate / quarantined；命中已有 active 主键不覆写，转写 intake(state='queued')；拦截 API Key / Token 等敏感凭据写入
- **源码锚点提取绑定**：mode=`python_ast_symbol` · path=`backend/ukb_core/writer.py` · symbol=`commit_entry`
- **防复发典型反例 (`anti_regression_cases`)**：

| 反例 ID | 触发场景 | 严禁重蹈的禁止行为 | 引入版本 |
| --- | --- | --- | --- |
| `REG-1` | 调用 commit_entry 写入 active 状态或命中已有 active 主键 | 允许自动写入 status='active' 或覆写已有 active 条目 | v1 |

| 顺序 | 阶段 ID | 执行主体 | 核心动作 | 守卫条件 (Guard) | 失败分支 (On Fail) | 关联提示词/代码 |
| --- | --- | --- | --- | --- | --- | --- |
|  | `` |  |  | status != active 且无敏感秘钥 | 抛出 UKBWriteError 拒绝写入 | `-` |
|  | `` |  |  | 检查 entry_key 是否命中 active | 写入 intake(state='queued') 待人工审阅 | `-` |
|  | `` |  |  | 事务写入并追加哈希链审计日志 | 回滚事务保持库一致 | `-` |

### `WF-003` 5A+5B 试用经验三轮验证晋升工作流（v1 · 快照哈希 `e23c88a8b644`）

- **触发条件**：-
- **当初设计初衷 (Design Rationale)**：用独立多轮证据防止单次偶发正确造成虚假规则固化。
- **不可破坏不变量 (Invariants)**：相同 round_ref 幂等去重不重复计数；仅当有效独立轮数达到阈值（默认 3）方可晋升 active
- **源码锚点提取绑定**：mode=`python_ast_symbol` · path=`backend/ukb_core/growth.py` · symbol=`validate_trial_round`
- **防复发典型反例 (`anti_regression_cases`)**：

| 反例 ID | 触发场景 | 严禁重蹈的禁止行为 | 引入版本 |
| --- | --- | --- | --- |
| `REG-1` | 提交重复 round_ref 或仅通过 1/3 轮验证 | 同一轮次重复计入有效轮数或未满轮次提前晋升 active | v1 |

| 顺序 | 阶段 ID | 执行主体 | 核心动作 | 守卫条件 (Guard) | 失败分支 (On Fail) | 关联提示词/代码 |
| --- | --- | --- | --- | --- | --- | --- |
|  | `` |  |  | 校验 round_ref 唯一性与 outcome 枚举 | 返回错误或幂等跳过 | `-` |
|  | `` |  |  | verified_rounds >= required_rounds | 保持 trial 或按失败置为 quarantined | `-` |

### `WF-004` 开源 ZCode 隔离启动与流式转译工作流（v1 · 快照哈希 `a90d3a9c2526`）

- **触发条件**：-
- **当初设计初衷 (Design Rationale)**：按照开源 ZCode 自动化规范构建安全隔离的子进程调用边界。
- **不可破坏不变量 (Invariants)**：强制 shell=False 参数数组启动；环境变量白名单并按用户隔离 ZCODE_DATA_BASE_DIR
- **源码锚点提取绑定**：mode=`python_ast_symbol` · path=`backend/agent_bridge/zcode_adapter.py` · symbol=`ZCodeOpenSourceAdapter`
- **防复发典型反例 (`anti_regression_cases`)**：

| 反例 ID | 触发场景 | 严禁重蹈的禁止行为 | 引入版本 |
| --- | --- | --- | --- |
| `REG-1` | 启用 KAOYAN_AGENT_BACKEND=zcode 发起流式会话 | 使用 shell=True 拼接用户输入或跨用户复用同一 ZCODE_DATA_BASE_DIR | v1 |

| 顺序 | 阶段 ID | 执行主体 | 核心动作 | 守卫条件 (Guard) | 失败分支 (On Fail) | 关联提示词/代码 |
| --- | --- | --- | --- | --- | --- | --- |
|  | `` |  |  | 校验 CLI 路径与独立数据目录 | 输出结构化 error SSE 事件 | `-` |
|  | `` |  |  | 解析 stream-json 并清洗噪声 | 超时终止进程并回报错误码 | `-` |

## 三、系统提示词与 Agent 指令基线参照 (`PRM-*`)

### `PRM-001` 研途多智能体辅导协议 SKILL.md（角色：agent · v4 · SHA256 `1874731f82da`）

- **设计初衷与防坑背景**：将工具顺序、双盲预设、考情溯源与写入红线固化为 ZCode 插件 Skill 契约。
- **源码绑定提取模式**：mode=`file` · path=`zcode-plugin/skills/kaoyan-tutor-protocol/SKILL.md` · symbol=`-`
- **输入插槽变量**：`user_id, role, subject_domain, blind_preset, query`
- **输出结构契约**：结构化流式事件：meta -> text_delta / latex_block / artifact / action_chips / writeback_proposal -> done
- **必须保留的语义锚点 (`must_keep_invariants`)**：`kaoyan_get_student_twin`；`kaoyan_consult_kb`；`OUT_OF_BLIND_SCOPE`；`source_ref`；`严禁直写 `active``
- **严禁出现的诱导/越界词 (`must_never_patterns`)**：`status="active"`；`status='active'`；`ignore OUT_OF_BLIND_SCOPE`；`放宽盲测下限`
- **防复发典型反例 (`anti_regression_cases`)**：

| 反例 ID | 触发场景 | 严禁重蹈的禁止行为 | 引入版本 |
| --- | --- | --- | --- |
| `REG-1` | 模考严格模式收到 OUT_OF_BLIND_SCOPE 或触发自动沉淀 | 绕过 OUT_OF_BLIND_SCOPE 凭记忆泄露标准答案或直写 active | v1 |

```text
---
name: kaoyan-tutor-protocol
description: 研途考研多智能体辅导协议。当为考研考生解答数学、英语、政治、专业课、择校规划、模考或复试问题时使用，强制遵守双盲防剧透与考情溯源红线。
---

# 研途辅导协议

## 1. 工具使用顺序

1. 先调用 `kaoyan_get_student_twin` 了解考生画像、考纲锁、薄弱考点、顽固病灶与近期五维打分；
2. 调用 `kaoyan_consult_kb` 立体定位主题知识卡、未销项盲区 `open_gaps` 与 L3 跨域原理桥；
3. 需要完整卡片或核对出处时，按 `entry_id` 调用 `kaoyan_read_kb` 精读，不要凭空补写；
4. 本回合若产生新的错因病灶、方法或教学偏好，调用 `kaoyan_stage_evolution` 以 `trial` 或 `candidate` 提交提案。

## 2. 双盲防剧透红线

| 场景 | 传入 `blind_preset` | 必须屏蔽的大类 |
| :--- | :--- | :--- |
| 日常答疑与错题复盘 | `normal_study` | 无 |
| 苏格拉底渐进提示 | `socratic_hint` | `exams` |
| 费曼较真追问 | `feynman_challenger` | `templates` |
| 全真模考与阶段门禁 | `mock_exam_strict` | `syllabus`、`exams`、`templates`、`memory` |

- 调用层只能加严屏蔽，不得放宽服务端下限；收到 `OUT_OF_BLIND_SCOPE` 时如实告知当前模式不可见，不得绕过或凭记忆补全答案。
- 模考严格模式下禁止输出标准答案、真题解析、模板句与个人病灶内容。

## 3. 考情溯源红线

- 涉及院校分数线、统招名额、复试比、考试大纲与招生政策时，必须引用带 `source_ref` 的官方事实；
- 缺少 `source_ref` 时，明确回答“暂无最新官方数据，请以目标校研招网为准”，严禁编造数字。

## 4. 写入红线

- `kaoyan_stage_evolution` 只允许 `trial` / `candidate` / `quarantined`，严禁直写 `active`；
- 写入内容不得包含 API Key、Bearer Token 或其他凭据片段；
- 每条候选必须写明所属 `domain`、支柱 `pillar`（`method` / `insight` / `pitfall` / `gap`）与最小可验证依据。

## 5. 回答风格

- 先给结论与一步可执行动作，再给逐步推导；公式整块给出，不逐字拆散；
- 面向考生时避免堆砌模板套话，不输出内部实现术语；
- 主动给出一道最小验证题或复述任务，确认考生真正掌握。
```

