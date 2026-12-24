# 开发文档：考研辅导 AI 双核框架、领域数据包、前端 UI 与 ZCode 接入骨架

## 0. 元信息

- **任务名称**：研途 — 考研辅导 AI 全栈框架（双核知识库 + 26 表业务库 + ZCode 多 Agent 接入骨架 + React/Vite 前端 UI）
- **日期 / 版本**：`2026-12-24 / v1.0`
- **目标仓库**：`<PROJECT_ROOT>`
- **配套测试文档**：`./test-spec.md`（与本文档 `REQ-01..REQ-10` 1:1 映射）
- **外部只读参考红线（严禁写入/修改/删除）**：
  - `UKB v3.1 上游参考实现`（仅参考架构与表结构，绝不修改）
  - `<ZCODE_UPSTREAM_REPO>`（仅参考 ZCode CLI / 插件 / MCP 规范，绝不修改）
- **Windows 工具链约束**：PowerShell 禁用了 `.ps1`，命令中必须使用 `pnpm.cmd`、`npm.cmd`、`npx.cmd`、`py -3.10`。

---

## 1. 目标与非目标

### 1.1 目标
1. 落地领域数据包 `config/kaoyan_domain_pack.json` 与可调建议阈值 `config/advisory_thresholds.json`；
2. 落地业务状态库 `backend/db/app_schema.sql`（精确 26 张表，启用 `WAL + foreign_keys=ON`，含考情溯源硬约束）、连接管理与丰富演示种子数据；
3. 落地领域无关的 `backend/ukb_core/`（兼容 UKB v3.1 的 35 基础表 + 4 旁路生长表、事务写入引擎、去外壳双语概念归一化、跨措辞缺口合并、L3 跨域桥零误触门禁、`5A+5B` 混合自进化、K1-K4 索引构建与 `CategoryGuard` 双盲门禁、`KaoyanUkbFacade` 双实例联邦）；
4. 落地无 RAG 四槽位上下文编译器 `backend/kb/context_compiler.py`；
5. 落地 `backend/agent_bridge/`（`AgentGateway`、`DemoRuleAdapter`、`ZCodeOpenSourceAdapter`）、零依赖 stdio MCP 服务 `backend/mcp_server/kaoyan_mcp.py` 及 `zcode-plugin/` 本地插件骨架；
6. 落地 FastAPI 服务 `backend/main.py`（REST + SSE 流式 + 静态前端托管）；
7. 落地 React + TypeScript + Vite 前端工程 `frontend/`（7 大工作台、砚白墨青日/夜双主题、专注模式、右侧流式 AI 导师抽屉、严格遵守 `clean-ui-copy` 与现代 Web 语义化规范）；
8. 落地 `README.md` 与 `tests/` 全部 4 个测试文件并全部通过。

### 1.2 非目标（严禁越界）
- **不实现**复杂多 Agent 内部编排 Prompt 链或外部大模型真实 API 调用（外部多 Agent 由协作者后续基于开源 ZCode 接入）；
- **不引入**向量数据库 / Embedding / 固定长度切片 RAG；
- **不修改** `<PROJECT_ROOT>\功能全景设计方案.md`、`知识库与自进化设计方案.md`、`UKB复用与改造适配方案.md` 及 `docs/` 已有设计文档；
- **不修改**任何仓库外路径。

---

## 2. 编号需求清单（REQ-01..REQ-10）

- **REQ-01**：领域数据包与建议阈值配置（`config/kaoyan_domain_pack.json`、`config/advisory_thresholds.json`）
  - `pack_id == "kaoyan-ukb-pack/1.0"`；含 6 大类 `categories`（`rules`, `memory`, `syllabus`, `exams`, `templates`, `references`）；
  - 含 4 组 `blind_presets`（`normal_study`, `socratic_hint`, `feynman_challenger`, `mock_exam_strict`）；
  - 含 `registry`（14 个 `domains`、7 个 `stages`、8 个 `condition_keys`、9 类 `source_types` 含默认 `grade`）；
  - 含 `growth_lexicon`（中英 `shell_words`、16 组 `@...` `mechanism_families`、12 条 `controlled_mechanism_anchors`，基底限 `mathematical|linguistic|cognitive|strategy`，每条含非空 `disqualifier` 与 `>=2` 个 `role_slots` 和高区分度 `triggers`）。
  - `advisory_thresholds.json` 承载非阻断建议阈值（`daily_score_weights`, `stage_gate_hint_score`, `math_stoploss_minutes`, `english_reading_pace_minutes`, `ukb_evolution`, `fake_effort_hints`）。

- **REQ-02**：业务状态库 26 张表 Schema 与反幻觉硬约束（`backend/db/app_schema.sql`, `connection.py`）
  - 精确创建 26 张业务表：
    1. `users`, `user_profiles`, `user_target_schools`
    2. `schools_catalog`, `school_major_offerings`, `admission_yearly_facts`, `exam_affair_milestones`
    3. `study_stage_plans`, `daily_tasks`, `habit_definitions`, `habit_checkins`, `pomodoro_sessions`, `daily_reviews`, `growth_curve_snapshots`
    4. `syllabus_nodes_index`, `user_node_mastery`, `vocab_words`, `user_vocab_progress`
    5. `error_questions`, `variant_drills`, `feynman_sessions`, `english_reading_items`, `subjective_submissions`, `major_doc_imports`
    6. `exam_sessions`, `agent_runs_and_staging`
  - `admission_yearly_facts` 强制 `CHECK(length(trim(source_ref)) > 0)` 与 `CHECK(source_tier IN ('L1_official','L2_public_stats','L3_candidate_exp'))`；
  - 所有连接启用 `PRAGMA foreign_keys = ON` 与 `PRAGMA journal_mode = WAL`。

- **REQ-03**：双实例 UKB v3.1 兼容核心与事务防覆写（`backend/ukb_core/schema.sql`, `domain_pack.py`, `writer.py`）
  - `schema.sql` 建齐 UKB v3.1 的 35 张基础表（`entry`, `entry_revision`, `entry_condition`, `entry_tag`, `entry_source`, `relation`, `doc_file`, `doc_section`, `blob`, `intake`, `audit_log`, `usage_log`, `source`, `tag`, `tag_alias`, `checkout_log`, `consumer_profile`, `reinforcement`, `rev_approval`, `review_decision`, `review_task`, `reviewer`, `risk_rule`, `schema_meta`, `reg_artifact_role`, `reg_condition_key`, `reg_facet`, `reg_file_deny`, `reg_file_format`, `reg_relation`, `reg_setting`, `reg_source_type`, `reg_type`, `reg_type_version`, `sqlite_sequence` 除外按需计为 34+1 基础表）+ 4 张生长旁路表（`ukb_topic_state`, `ukb_gap`, `ukb_bridge`, `ukb_bridge_binding`）；
  - `writer.py` 实现零第三方依赖事务写入：`commit_entry()` 仅允许 `trial|candidate|quarantined`，传入 `active` 抛 `UKBWriteError('INVALID_STATUS')`；
  - 命中既有 `active` 键时严禁修改原 `entry`/`entry_revision`，转写 `intake(state='queued', target_entry_id=...)` 与 `audit_log` 并返回 `protected_active=True, action='queued_for_active_review'`；
  - `audit_log` 维持 SHA-256 哈希链续链；检测 `sk-...`、`Bearer ...` 等密钥时抛 `UKBWriteError('BLIND_OR_SECRET_LEAK')`。

- **REQ-04**：考研版动态生长图谱与 `5A+5B` 混合自进化（`backend/ukb_core/growth.py`）
  - 读取 `domain_pack` 中的 `shell_words`、`mechanism_families`、`controlled_mechanism_anchors`；
  - 实现 `slugify(text)`（保留中文连续块）、`concept_tokens(text, mechanism_anchor='')`（去外壳 + 归一为 `@...` 簇）；
  - `upsert_gap()` 实现本域未决缺口跨措辞自动合并（精确 slug / 同锚点+交集>=1 / 含概念簇且交集>=2 或重叠系数>=0.5，不同非空锚点禁合并），命中后 `hit_count += 1`；
  - `evolve_knowledge()` 支持四路决策（`verified_existing` / `merged_into_topic_card` / `differentiated_boundary` / `created_topic_card`）及自动填坑（`resolved`）；
  - `validate_trial_round()` 实现 `5A` 3 轮验证晋升（阈值取 `advisory_thresholds.json` 默认 3，满轮自动晋升 `active` 并记 `ai_auto_approved`，任一轮 `fail` 则置 `revoked`）；
  - `register_bridge_binding()` 实现双域点火（`>=2` 个不同 `spoke_domain` 自动从 `candidate` 晋升 `active`）；
  - `consult_bridges()` 实现零误触门禁（严禁裸子串匹配，无显式锚点时须命中高区分度触发词或概念簇且分数达标，无关日常查询返回 `[]`）。

- **REQ-05**：双实例联邦门面、K1-K4 目录构建与双盲门禁（`backend/ukb_core/hierarchy.py`, `facade.py`）
  - `CategoryGuard` 按 `blind_presets` 严格加严过滤，永不允许调用方放宽服务下限；越界读返回 `{"error": "OUT_OF_BLIND_SCOPE", "excluded_categories": [...]}`；
  - `KaoyanUkbFacade` 挂载 `public_kb/ukb.sqlite`（只读 `mode=ro`）与 `users/<uid>/personal_kb/ukb.sqlite`（读写），合并 `consult_topic()`、`read_entry()`、`get_glassbox_snapshot()`、`stage_personal_evolution()`、`manage_personal_rule()`（置顶/禁用/删除），并提供 `build_hierarchy()` 生成 `hierarchy/00-categories.md` 与 `manifest.json`；
  - `exam_cycle` 年份过滤器确保默认只返回当前考季及无年份限制通用条目。

- **REQ-06**：无 RAG 四槽位情境上下文编译器（`backend/kb/context_compiler.py`）
  - 函数 `compile_context(user_id, agent_role, subject_domain, query, target_node_id=None, blind_preset="normal_study", max_chars=12000)`；
  - 输出结构化 `CompiledContextPacket`（含 `context_hash` SHA-256、四槽位 `slot1_hard_constraints`、`slot2_target_knowledge`、`slot3_student_twin`、`slot4_drilldown_index`）；
  - `mock_exam_strict` 模式下 `slot2_target_knowledge` 与 `slot4_drilldown_index` 零泄漏 `exams / syllabus / templates / memory` 内容。

- **REQ-07**：开源 ZCode 多 Agent 接入桥接层（`backend/agent_bridge/`）
  - `contracts.py`：Pydantic/dataclass 定义 `AgentRole`, `CompiledContextPacket`, `AgentTurnRequest`, `AgentStreamEvent`, `WritebackProposal`；
  - `gateway.py`：`AgentGateway` 抽象基类与 `create_gateway()` 工厂（按 `KAOYAN_AGENT_BACKEND=demo|zcode` 切换）；
  - `demo_adapter.py`：基于真实 `CompiledContextPacket` 流式输出 `meta` → `text_delta` → `latex_block`（整块公式不拆散）→ `artifact` → `action_chips` → `writeback_proposal` → `done`；
  - `zcode_adapter.py`：参考 `zcode-upstream/apps/zcode-cli/docs/usage/13-automation.md`，实现 `build_launch_spec(req, packet)` 构造严格参数数组（`shell=False`）、受控环境白名单（含独立 `ZCODE_DATA_BASE_DIR` / `HOME` / `USERPROFILE`、`--output-format stream-json --no-color`、可选 `--resume <session_id>`）、stream-json 行解析器 `parse_stream_json_line()` 与会话落盘记录；未配置真实 CLI 路径时返回明确结构化 `error` 事件（绝不静默伪造成功）。

- **REQ-08**：零依赖 stdio MCP 服务与 ZCode 本地插件包（`backend/mcp_server/kaoyan_mcp.py`, `zcode-plugin/`）
  - 纯标准库 JSON-RPC 2.0 stdio 服务（兼容 `python -I`，stdout 仅输出协议帧，诊断走 stderr）；
  - 支持 `initialize`, `ping`, `tools/list`, `tools/call`；暴露 4 工具：`kaoyan_consult_kb`, `kaoyan_read_kb`, `kaoyan_get_student_twin`, `kaoyan_stage_evolution`；
  - `zcode-plugin/.zcode-plugin/plugin.json` 与 `zcode-plugin/skills/kaoyan-tutor-protocol/SKILL.md` 符合开源 ZCode 本地插件规范。

- **REQ-09**：FastAPI 服务端与完整种子数据（`backend/main.py`, `backend/db/seed_demo.py`）
  - 启动自动幂等初始化 `data/app_state.sqlite`、`data/public_kb/ukb.sqlite` 与演示用户 `u_demo` 的 `data/users/u_demo/personal_kb/ukb.sqlite`，注入覆盖全部 7 大工作台的逼真考研种子数据（5 所院校及近 3 年带 `source_ref` 的考情、考务节点、四阶段计划、当日任务与微习惯、7 天日常五维打分与成长曲线、数学五考纲节点/手写断点错题/L1-L3 变式题/费曼记录、英语熟词僻义词库/待读长难句文章、政治多选 A/B 排雷与专业课知识树、模考与复试记录、Personal UKB 病灶 `gap` 与已点火 L3 原理桥）；
  - 核心 REST + SSE 接口：
    - `GET /api/health`
    - `GET /api/dashboard`
    - `POST /api/habits/toggle`、`POST /api/tasks/toggle`、`POST /api/pomodoro/complete`、`POST /api/reviews`
    - `GET /api/schools`（支持 `zone / math_type / tier` 筛选）、`POST /api/schools/target`、`GET /api/macro/plan`、`GET /api/macro/milestones`
    - `GET /api/math/workspace`、`POST /api/math/errors`、`POST /api/math/drills/submit`、`POST /api/math/feynman/submit`
    - `GET /api/english/workspace`、`POST /api/english/vocab/rate`、`POST /api/english/notebook`
    - `GET /api/pol-major/workspace`
    - `GET /api/exam-reexam/workspace`、`POST /api/exam-reexam/estimate`
    - `GET /api/ukb/glassbox`、`PATCH /api/ukb/rules/{entry_id}`、`POST /api/ukb/gaps/{gap_id}/resolve`
    - `GET /api/agent/status`、`POST /api/agent/stream`（真实 SSE `text/event-stream`）
  - 若 `frontend/dist` 存在，自动托管静态前端 SPA。

- **REQ-10**：React + TypeScript + Vite 高颜值前端 UI（`frontend/`）
  - 使用 `pnpm.cmd` 安装依赖（`react`, `react-dom`, `lucide-react` 等精简依赖）并构建出 `frontend/dist`；
  - 视觉风格：「砚白墨青 · 纸感学术书桌」（暖宣纸 `#F7F6F2` + 纯白卡片 `#FFFFFF` + 墨青 `#234E70`；夜间玄墨 `#16181C` 主题一键切换；顶栏一键专注模式收起侧栏）；
  - 完整实现 7 大工作台视图：`DeskTodayView`, `MacroPlanView`, `MathWorkshopView`, `EnglishWorkshopView`, `PolMajorView`, `ExamReexamView`, `GlassBoxMemoryView` 及右侧 `TutorDrawer` 流式抽屉（含上下文四槽折叠透视与整块公式渲染）；
  - **UI 文案与反 AI 味硬红线（`clean-ui-copy` 白名单纪律，必须 100% 遵守）**：
    - 产品名仅写 `研途`；严禁添加 `V1.0 / V3.1 / PRO / EDITION / AI 驱动引擎` 等后缀与装饰徽章堆砌；
    - 严禁出现全大写英文眉标（如 `SECTION 01 // OVERVIEW`、`DAILY DASHBOARD`）及伪编号；
    - 严禁向考生页面泄露工程实现术语（如“无 RAG”“SQLite WAL”“确定性评分”“端到端架构”等）；仅在 `AI 认知档案 -> 多智能体接入` 子标签用极简事实展示运行引擎；
    - 严禁静态常量凑数指标卡；顶部/卡片数据全部来自后端真实状态；
    - 严禁在控件下方堆砌复读机式 `helperText` 与 `·` 串联卖点条。
  - **现代 Web 规范**：单页唯一 `<h1>`；语义化 `<header>/<nav>/<main>/<aside>/<search>`；页内 tab 使用 `role="tablist"` + `role="tab"` + `aria-selected` 与 `::after` 3px 底边线指示（不改变尺寸/字重防抖动）；弹窗（晚间复盘、录错题、导出错题卷）使用原生 `<dialog>` + `.showModal()` + 显式关闭按钮；分步提示/排雷解析使用原生 `<details>`/`<summary>`；使用 `100dvh`（禁 `100vw`）、`scrollbar-gutter: stable`、`overscroll-behavior: contain`。

---

## 3. 安全与回滚约束

- **密钥红线**：严禁硬编码 API Key / Token；MCP 与日志均脱敏。
- **数据隔离**：`seed_demo.py` 与运行数据统一落 `<PROJECT_ROOT>\data\`（可通过环境变量 `KAOYAN_DATA_ROOT` 覆写），测试必须使用 `tmp_path`。
- **遇阻上报**：若 npm 镜像不可达或任何前提与文档冲突，立即停止猜测并汇报裁决。
