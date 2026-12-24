# 增量开发文档：补齐个人资料、知识库中心与 11 大工作台完整框架

## 0. 元信息

- **任务名称**：研途 — 个人资料 + 知识库中心 + 11 大工作台（51 个二级功能页签）全框架补齐
- **日期 / 版本**：`2026-12-24 / v2.0`
- **目标仓库**：`<PROJECT_ROOT>`
- **配套测试文档**：`./test-spec.md`（与本文档 `REQ-11..REQ-18` 1:1 映射）
- **向后兼容约束**：
  - 严禁破坏或删除既有 26 条 API 路由与既有 26 张业务表结构（如需扩展个人资料字段、书单、反馈等，统一持久化到 `data/users/<uid>/profile_ext.json` 与 `data/users/<uid>/feedback.jsonl` 及 `config/advisory_thresholds.json`）；
  - 既有 21 项 pytest 用例必须 100% 继续通过。
- **外部只读红线**：严禁触碰 `UKB v3.1 上游参考实现` 与 `<ZCODE_UPSTREAM_REPO>`。
- **Windows 工具链约束**：PowerShell 5.1 下使用 `pnpm.cmd`、`npx.cmd`、`py -3.10`，语句分隔用 `;`（禁止 `&&`）。

---

## 1. 编号需求清单（REQ-11..REQ-18）

### REQ-11：个人资料与扩展配置 API（后端）
- `GET /api/profile`：返回合并后的完整档案（来自 `user_profiles` + `users` + `user_target_schools` + `data/users/<uid>/profile_ext.json` + 当前 `advisory_thresholds.json`）：
  - 含昵称、身份（`fresh|second_war|working`）、本科院校/专业、四六级、跨考标记、目标考季与日期、数学卷种（`math1|math2|math3|math396|math199|none`）、英语卷种（`eng1|eng2`）、专业课模式与代码、每日可用分钟数、黄金精力时段、讲解档位偏好（`intuitive|standard|advanced`）、心态自评、场景模式（`fresh_conflict|second_war_blind|working_fragment`）、四科主线书单（每科 1 套主线教材 + 1 套主线习题册）、账号模式标记（`local_user`）。
- `PUT /api/profile`：更新基础 `user_profiles`（严格保留原有枚举约束）并原子写入 `profile_ext.json`，同步返回更新后的完整档案。
- `PUT /api/profile/thresholds`：更新可配置建议阈值（`daily_score_weights`, `stage_gate_hint_score`, `math_stoploss_minutes`, `english_reading_pace_minutes`, `ukb_evolution`, `fake_effort_hints`），写回 `data/users/<uid>/thresholds_override.json`（不污染仓库默认模板，确保测试隔离安全！），并在 `GET /api/profile` 中生效合并。
- `GET /api/profile/export`：返回个人全量学习数据 JSON 备份包（画像、目标院校、任务、习惯、复盘、错题、背词进度、个人 UKB 认知快照），设置 `Content-Disposition: attachment`。
- `POST /api/feedback`：接收 `{category, content, contact}`，追加写入 `data/users/<uid>/feedback.jsonl` 并返回记录 ID 与状态。

### REQ-12：双实例知识库中心管理 API（后端）
在 `backend/ukb_core/facade.py` 新增 `list_entries(scope="all", category="", domain="", status="", query="", exam_cycle=None, blind_preset="normal_study", limit=100)` 与 `get_overview()` 方法（遵守 `CategoryGuard` 与 `exam_cycle`），并在 `backend/main.py` 暴露：
- `GET /api/kb/overview`：返回 Public UKB 与 Personal UKB 统计（条目总数、各状态计数、K1 六大类分布、`ukb_topic_state` 三柱分布、`ukb_gap` 未销/已销计数、`ukb_bridge` 点火/候选计数、`intake` 待审数）。
- `GET /api/kb/entries`：支持 `scope=all|public|personal`, `category`, `domain`, `status`, `query`, `blind_preset` 检索，返回 K2 卡片摘要列表。
- `GET /api/kb/entries/{entry_id}`：返回 K3 完整字段、K4 附件底本、`sources[]`、`conditions[]`、`relations[]` 与修订历史；盲测越界返回 HTTP 403 且含 `{"error": "OUT_OF_BLIND_SCOPE"}`。
- `POST /api/kb/entries`：手动新建个人知识卡（允许 `lesson|procedure|definition|correction|rule|template`，**强制经 `stage_personal_evolution` / `writer.commit_entry` 以 `trial` 写入 Personal UKB**；若请求显式传 `status="active"` 则返回 HTTP 400 `INVALID_STATUS`）。
- `POST /api/kb/compile-doc`：接收 `{filename, subject_domain, extract_mode, content_text}`，插入 `major_doc_imports` 并在 `Personal UKB` 以 `trial` 写入结构化章节知识卡骨架（返回编译节点数与 `entry_id`）。
- `GET /api/kb/living-graph`：返回 `topic_states`（三柱 `insight|method|pitfall`）、`gaps`（未销项与已销项）、`bridges`（L3 跨域原理桥及槽位绑定）。
- `POST /api/kb/trials/{entry_id}/validate`：接收 `{round_ref, outcome, note}`，调用 `facade.validate_trial_round()` 执行 `5A` 3 轮验证（满轮自动晋升 `active` 并标 `ai_auto_approved`，`fail` 即 `revoked`）。
- `POST /api/kb/context-preview`：调用 `context_compiler.compile_context()`，实时返回四槽位 JSON、`context_hash`、`total_chars` 与 `excluded_categories`（供前端“盲测防剧透沙盒”交互）。

### REQ-13：全模块框架支撑 API（后端）
- `POST /api/tasks`：新增当日/指定日期任务（`slot_type`, `period_label`, `subject`, `title`, `est_minutes`, `priority_tier`）。
- `POST /api/english/reading/import`：向 `english_reading_items` 插入用户导入的待读文章（`title`, `source_label`, `eng_type`, `content_en`, `difficulty_stars`）。
- `POST /api/subjective/submit`：向 `subjective_submissions` 提交翻译、大小作文、政治分析题、专业课论述/代码作答，返回存档 ID 与结构化评阅槽位反馈（标注后续可接真实 ZCode 阅卷角色）。
- 拆分独立工作台聚合接口（**同时保留旧 `/api/pol-major/workspace` 与 `/api/exam-reexam/workspace` 兼容不变**）：
  - `GET /api/politics/workspace`（含五科图谱、史纲时间轴、帽子题红黑卡、习惯微任务、多选 A/B 排雷、年度时政映射、分析题三阶抽背素材）
  - `GET /api/major/workspace`（含模式定义、编译文档列表、章节知识树、真题考频样本、文理双轨错题/论述/代码练习、跨考生前置补课单）
  - `GET /api/mockexam/workspace`（含单科/两天四科连考模板、盲测状态、止损线、题型耗时热力、考前 14 天冲刺清单）
  - `GET /api/reexam/workspace`（含历史估分记录、复试学术简历模板、导师深挖压力面试题库、口语题库、套磁礼仪与调剂硬规则核验基准）
  - `GET /api/admin/overview`（含公共库 `intake` 待审队列、10 大预留 ZCode Agent 角色插槽表、内容安全护栏规则状态、近期 `agent_runs_and_staging` 记录）

### REQ-14：前端导航壳升级（5 分组 11 工作台 + 全局联动）
- 更新 `frontend/src/api.ts`（新增 `put<T>`）、`frontend/src/types.ts`、`frontend/src/components/ui.tsx`：
  - `Tabs` / `TabPanel` **必须使用 `useId()` 或 `idPrefix` 生成唯一 DOM ID**，彻底避免同页多组 `Tabs` 冲突；
  - 新增 `FrameSection` / `TutorActionButton` 轻量组件，支持在任意模块点击“唤起 AI 导师”时打开 `TutorDrawer` 并预填对应 `agent_role`、`subject_domain`、`blind_preset` 与提示词。
- 更新 `frontend/src/components/ShellLayout.tsx` 与 `frontend/src/App.tsx`：
  - 左侧导航组织为 5 个分组、11 个一级工作台：
    - `日常与个人`：`今日书桌` (`desk`)、`个人资料` (`profile`)
    - `宏观规划`：`择校与规划` (`macro`)
    - `四科工坊`：`数学工坊` (`math`)、`英语工坊` (`english`)、`政治工坊` (`politics`)、`专业课工坊` (`major`)
    - `实战与考后`：`全真模考舱` (`mockexam`)、`复试与调剂` (`reexam`)
    - `知识库与底座`：`知识库中心` (`kb`)、`AI 认知与接入` (`glassbox`)
  - 顶栏展示实时倒计时、目标院校、当前卷种、专注模式、主题切换、个人资料快捷入口与 AI 导师开关。

### REQ-15：新增「个人资料」与「知识库中心」一级工作台
- **`frontend/src/views/ProfileSettingsView.tsx`**（4 页签）：
  1. `三维考生画像`（完整编辑表单 + 保存按钮 + `PUT /api/profile`）
  2. `志愿目标与主线书单`（冲/稳/保目标 + 四科“1套主线教材 + 1套主线习题册”防囤积书单）
  3. `场景模式与建议阈值`（应届/二战/在职模式卡片切换 + 五维权重/止损线/阶段分/验证轮数 `PUT /api/profile/thresholds`）
  4. `纸电导出、备份与反馈`（纸电导出清单 + 一键下载 JSON 备份 + 意见反馈 `POST /api/feedback`）
- **`frontend/src/views/KnowledgeBaseView.tsx`**（4 页签）：
  1. `四级知识库浏览`（联邦/公共/个人切换、K1 六大类与学科筛选、关键词搜索、左列 K2 索引卡、右列 K3 正文/K4 附件/来源四元组/条件/关系）
  2. `知识入库与文档编译`（新建个人知识卡 `POST /api/kb/entries` + 专业课教材/大纲/真题 4 模式编译 `POST /api/kb/compile-doc`）
  3. `动态生长图谱`（道/术/戒三柱过滤 + `ukb_gap` 新建与销项 + 12 条 L3 跨域原理桥状态）
  4. `自进化验证与盲测沙盒`（`trial` 0/3→3/3 验证/驳回按钮 + 四槽位上下文编译器实时盲测防剧透预览 `POST /api/kb/context-preview`）

### REQ-16：升级「今日书桌」「择校与规划」「AI 认知与接入」
- **`DeskTodayView.tsx`**（4 页签）：`今日排程与打卡`（含新增任务表单 `POST /api/tasks`）/ `番茄专注与心流` / `五维打分与成长曲线`（含假努力预警与掌握度/错题水位）/ `晚间复盘与心晴急救`（复盘时间线 + 崩盘排雷/5分钟微启动/呼吸放松引导）
- **`MacroPlanView.tsx`**（5 页签）：`专业选择与方向诊断` / `智能择校漏斗与 PK 台`（支持勾选 2–4 所院校并排 PK）/ `动态择校校准器` / `四阶段规划与微习惯`（含落后熔断重排按钮框架）/ `阶段通关考核与考务雷达`
- **`GlassBoxMemoryView.tsx`**（3 页签）：`AI 脑中的我` / `开源 ZCode 多 Agent 接入台`（展示 10 大预留 Agent 角色插槽表）/ `安全护栏与管理后台框架`（强溯源规则、大纲版本更新入口、公共库 `intake` 审批台框架）

### REQ-17：升级数学/英语并拆出独立「政治工坊」「专业课工坊」
- **`MathWorkshopView.tsx`**（6 页签）：`分层知识点讲解` / `错题收集与断点诊所` / `针对性三阶变式` / `费曼讲题与追问台` / `考纲查漏补缺雷达` / `计算力特训与资料导出`
- **`EnglishWorkshopView.tsx`**（6 页签）：`语境背单词引擎` / `待读池与精读工作台`（含导入待读文章表单 `POST /api/english/reading/import`）/ `四步翻译教练`（接入 `POST /api/subjective/submit`）/ `写作习惯与真题精批` / `语感培养工坊`（变速音频/影子跟读槽位/交互式意群视读推进器/搭配练习）/ `英语模拟题与 7 类资料`
- **`PoliticsWorkshopView.tsx`**（5 页签）：`五科图谱与专题对比` / `政治习惯微任务` / `选择题刷题与多选排雷` / `年度时政热点映射` / `分析题抽背与模拟卷`
- **`MajorWorkshopView.tsx`**（5 页签）：`科目模式与参考书编译` / `章节知识树与复习记录` / `目标校真题深挖` / `文理双轨错题与论述代码` / `跨考生零基础护航`

### REQ-18：拆出独立「全真模考舱」「复试与调剂」
- **`MockExamView.tsx`**（3 页签）：`单科与两天四科连考` / `考场策略与耗时止损` / `考前 14 天冲刺驾驶舱`
- **`ReexamAdjustView.tsx`**（4 页签）：`考后三档估分与研判` / `复试简历与导师 50 问模拟` / `复试英语口语与听力陪练` / `导师套磁与调剂参谋`（含调剂专业代码与科目匹配硬规则交互自查器）

---

## 2. UI 文案与反 AI 味纪律（`clean-ui-copy`，全文件强制）
- 产品名仅写 `研途`；
- 严禁全大写英文眉标（如 `SECTION 01 // ...`）、伪工业编号、版本胶囊（`V2.0 / PRO / EDITION`）；
- 严禁向考生页面泄露工程实现术语（`无 RAG` / `SQLite` / `WAL` / `确定性评分` / `端到端` / `赋能` / `一站式` / `全链路`）；
- 所有框架页签均展示真实可交互结构（表格/表单/切换器/唤起导师动作），不留空白黑洞，不堆废话复读机小字。
