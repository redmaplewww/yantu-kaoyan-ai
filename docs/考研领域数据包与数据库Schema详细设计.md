# 考研领域数据包与双核数据库 Schema 详细设计

> 本方案将《功能全景设计方案》与《UKB 复用与改造适配方案》落地为精确、可直接编码的数据契约。遵循三大原则：
> 1. **双核分层**：知识与认知生长归双实例 UKB（`Public UKB` 只读联邦 + `Personal UKB` 每生独立读写）；高频流水、时序打分与SQL筛选归业务状态库（`app_state.sqlite`）。
> 2. **强溯源防幻觉**：考情与政策记录必须具备非空官方出处，UKB 自动写入严禁直写 `active`。
> 3. **配置化建议阈值**：阶段考核分、止损分钟数、日常打分权重、`5A+5B` 晋升轮数均为 `config/advisory_thresholds.json` 可调参数，不作死锁式硬阻断。

---

## 一、 考研领域数据包（`config/kaoyan_domain_pack.json`）

`pack_id`: `kaoyan-ukb-pack/1.0`。所有领域知识本体、概念簇、L3 桥锚点与双盲防剧透预设均收口于此 JSON，确保 `ukb_core/` 引擎源码零领域硬编码。

### 1.1 K1 六大类与渲染路由

| 大类 `category_id` | 承载 `type_id` / 路径前缀 | 典型内容 | 盲测默认策略 |
| :--- | :--- | :--- | :--- |
| `rules` | `rule`, `checklist` | 考纲边界约束、防幻觉溯源红线、考场止损规则、个体教学策略 | 始终可见 |
| `memory` | `lesson`, `failure_pattern`, `correction` | 顽固错因病灶、多选排雷教训、阅读干扰项归因、费曼直觉类比 | 模考严格模式屏蔽 |
| `syllabus` | `definition`, `procedure`, `syllabus/*` | 五套数学考纲概念卡、语法骨架、政治五科条文与时政、专业课知识卡 | 模考严格模式屏蔽 |
| `exams` | `case`, `faq`, `exams/*` | 历年真题完整拆解、母题通法与巧法标本、五档范文、复试压力面试案例 | 启发讲题与模考均屏蔽 |
| `templates` | `template` | 数学 L1–L3 变式出题骨架、英语去撞车功能段、政治采分框架 | 费曼追问与模考屏蔽 |
| `references` | `reference` | 参考书目录与页码索引、外刊待读索引、研招网与目标校官方考情底本 | 始终可溯源查验 |

### 1.2 双盲防剧透预设（`blind_presets` → `CategoryGuard`）

| 预设名 | `exclude_categories` | `include_trial` | 典型场景 |
| :--- | :--- | :---: | :--- |
| `normal_study` | `[]` | `true` | 日常答疑、知识浏览、错题复盘 |
| `socratic_hint` | `["exams"]` | `true` | 苏格拉底渐进提示（屏蔽标准答案，防剧透） |
| `feynman_challenger` | `["templates"]` | `true` | 费曼较真追问（屏蔽套路模板，检验真理解） |
| `mock_exam_strict` | `["syllabus", "exams", "templates", "memory"]` | `false` | 全真模考与阶段结业考核强隔离 |

### 1.3 注册表扩展定义（`registry`）

- **`domains`（14 域）**：`math1`、`math2`、`math3`、`math396`、`math199`、`eng1`、`eng2`、`politics`、`major_408`、`major_312`、`major_333`、`major_custom`、`macro_policy`、`reexam_adjust`。
- **`stages`（7 阶段）**：`choose`、`foundation`、`intensive`、`real_exam`、`sprint`、`reexam`、`adjust`。
- **`condition_keys`（8 键）**：
  - `exam_cycle`（`integer`，如 `2026`、`2027`）
  - `math_type`（`enum`: `math1|math2|math3|math396|math199|none`）
  - `eng_type`（`enum`: `eng1|eng2`）
  - `source_tier`（`enum`: `L1_official|L2_public_stats|L3_candidate_exp`）
  - `school_code`（`text`）
  - `major_code`（`text`）
  - `difficulty`（`integer`，`1..5`）
  - `exam_weight_tier`（`enum`: `core_3star|common_2star|minor_1star`）
- **`source_types`（9 类，含默认可信等级 `grade 0..9`）**：
  - `official_syllabus (9)`、`official_admission_notice (9)`、`past_exam_paper (8)`、`designated_textbook (8)`、`verified_mock_run (7)`、`error_diagnosis (6)`、`feynman_transcript (6)`、`knowledge_entry (5)`、`candidate_experience (3)`。

### 1.4 去外壳双语概念归一化词典（`growth_lexicon`）

剥离题号、年份、函数代号与具体文章题材等非机制外壳词后，将跨题面/跨措辞的同类本质问题映射至 **16 组规范概念簇**：

- **数学（6 簇）**：`@math_domain_bound`（定义域/闭区间/连续可导/分母为零）、`@math_aux_construct`（辅助函数/中值定理/双中值）、`@math_limit_equiv`（等价无穷小/洛必达/泰勒展开）、`@math_case_split`（分类讨论/漏解/含参）、`@math_calc_precision`（符号/移项/求导错/积分限）、`@math_coord_bound`（极坐标/定限/交换积分次序）。
- **英语（4 簇）**：`@eng_polysemy_trap`（熟词僻义/语境义）、`@eng_syntax_nesting`（长难句/倒装/从句嵌套）、`@eng_distractor_swap`（偷换概念/过度推断/无中生有/因果倒置）、`@eng_template_cliche`（套话/模板撞车/中式表达）。
- **政治与专业课（4 簇）**：`@pol_hat_confusion`（根本/首要/本质/核心/关键/帽子题）、`@pol_valid_irrelevant`（表述正确但无关/答非所问/扩大范围）、`@pol_timeline_shift`（时间错位/会议混淆/史纲节点）、`@major_rubric_miss`（采分点遗漏/名词解释不全/论证单薄）。
- **元认知与习惯（2 簇）**：`@exam_pacing_stoploss`（超时/卡题/死磕/做不完）、`@habit_fake_effort`（假努力/只看不练/反复刷简单题）。

### 1.5 L3 跨域原理桥（`controlled_mechanism_anchors`，12 条）

覆盖 4 大基底（`mathematical` / `linguistic` / `cognitive` / `strategy`），每条含 `role_slots`（≥2）、`invariant_or_recipe`、`disqualifier`（非空）与高区分度触发词。**单域绑定为 `candidate`，出现 ≥2 个不同 `spoke_domain` 自动晋升 `active`；日常无关查询严禁裸子串误触。**

代表性原理桥：
1. `math:taylor_local_linearization`（`mathematical`）：高数泰勒展开 ↔ 电路小信号模型 / 自控非线性线性化
2. `cog:boundary_condition_audit`（`cognitive`）：数学定理前提核查 ↔ 政治题干限定词 ↔ 英语选项绝对化
3. `strat:sunk_cost_stop_loss`（`strategy`）：数学选填超时跳过 ↔ 英语阅读难题止损
4. `ling:cohesion_reference_trace`（`linguistic`）：英语指代回指链 ↔ 政治材料主语追踪 ↔ 专业课简答逻辑衔接
5. `math:symmetry_invariance`（`mathematical`）：奇偶/轮换对称化简积分 ↔ 概率二维联合分布对称性
6. `cog:active_retrieval_vs_fluency`（`cognitive`）：费曼口述验证 ↔ 英语脱提示拼写 ↔ 政治关键词盲背
7. （其余 6 条完整定义见 `config/kaoyan_domain_pack.json`：`math:dual_representation_transform`、`math:conservation_sanity_check`、`ling:concession_pivot_signal`、`cog:contrastive_confusion_matrix`、`strat:spaced_three_strike_graduation`、`strat:energy_chronotype_alignment`）

---

## 二、 双实例 UKB Schema（`backend/ukb_core/schema.sql`）

保持与 `UKB v3.1 上游参考实现`（UKB v3.1）的 39 表完全同构：
- **核心治理表**：`entry`、`entry_revision`（`append-only`）、`entry_condition`、`entry_tag`、`entry_source`、`relation`、`doc_file`、`doc_section`、`blob`、`intake`、`audit_log`（SHA-256 哈希链）、`usage_log`、`source`、`tag`、`tag_alias` 及全部 `reg_*` 注册表与审查表（共 35 张基础表）。
- **生长旁路 4 表**：`ukb_topic_state`（道/术/戒三柱 + `superseded_by` 折叠 + `needs_boundary_split`）、`ukb_gap`（`blocker | precision_or_insight` + 跨措辞合并 + `resolved_by_entry_id`）、`ukb_bridge`、`ukb_bridge_binding`。
- **双实例联邦挂载**：
  - `data/public_kb/ukb.sqlite`：只读挂载，仅允许发布流程更新；
  - `data/users/<user_id>/personal_kb/ukb.sqlite`：每生独立读写，严禁跨用户混写。
- **写安全红线**：自动写入接口仅允许 `trial / candidate / quarantined`；传入 `active` 抛出 `UKBWriteError("INVALID_STATUS")`；命中已有 `active` 主键不覆写，转写 `intake(state='queued')`。

---

## 三、 业务状态库 Schema（`backend/db/app_schema.sql`，26 张表）

启用 `PRAGMA foreign_keys = ON; PRAGMA journal_mode = WAL;`。

| 分组 | 表名 | 关键字段与完整性约束 |
| :--- | :--- | :--- |
| **用户与画像 (3)** | `users` | `user_id PK`, `username UNIQUE`, `role(student\|admin)`, `created_at` |
| | `user_profiles` | `user_id PK FK`, `identity_type(fresh\|second_war\|working)`, `math_type`, `eng_type`, `major_code`, `is_cross_exam`, `target_date`, `daily_minutes`, `exam_cycle` |
| | `user_target_schools` | `id PK`, `user_id FK`, `school_code`, `major_code`, `tier(reach\|match\|safe)`, `target_score`, `calibration_note` |
| **考情与考务 (4)** | `schools_catalog` | `school_code PK`, `school_name`, `province`, `zone(A\|B)`, `tier_tags_json`, `heat_level` |
| | `school_major_offerings` | `id PK`, `school_code FK`, `major_code`, `degree_type(academic\|professional)`, `exam_subjects_json`, `has_reexam_warning` |
| | `admission_yearly_facts` | `id PK`, `offering_id FK`, `exam_cycle`, `enroll_quota_excl_tui`, `score_line_total`, `score_line_single_min`, `reexam_ratio`, `source_tier CHECK IN ('L1_official','L2_public_stats','L3_candidate_exp')`, **`source_ref CHECK(length(trim(source_ref)) > 0)`**, `public_ukb_entry_id` |
| | `exam_affair_milestones` | `id PK`, `exam_cycle`, `phase_name`, `event_date`, `checklist_json`, `source_ref` |
| **规划与成长 (7)** | `study_stage_plans` | `id PK`, `user_id FK`, `stage_name`, `subject_weights_json`, `pass_gate_score_hint`, `status`, `is_active` |
| | `daily_tasks` | `id PK`, `user_id FK`, `task_date`, `slot_type(deep\|fragment)`, `period_label`, `subject`, `title`, `node_id`, `est_minutes`, `status`, `priority_tier` |
| | `habit_definitions` | `id PK`, `user_id FK`, `subject`, `title`, `target_per_day`, `is_enabled` |
| | `habit_checkins` | `id PK`, `habit_id FK`, `checkin_date`, `completed`, `rest_voucher_used`, `UNIQUE(habit_id, checkin_date)` |
| | `pomodoro_sessions` | `id PK`, `user_id FK`, `task_id`, `subject`, `planned_minutes`, `actual_minutes`, `interrupted_count`, `started_at` |
| | `daily_reviews` | `id PK`, `user_id FK`, `review_date`, `score_execution`, `score_focus`, `score_net_gain`, `score_habits`, `score_reflection`, `total_score`, `mood`, `blocker_text`, `next_day_fix`, `fake_effort_flags_json`, `UNIQUE(user_id, review_date)` |
| | `growth_curve_snapshots` | `id PK`, `user_id FK`, `snapshot_date`, `total_pred_score`, `math_score`, `eng_score`, `pol_score`, `major_score`, `mastery_ratio`, `open_error_count`, `cleared_error_count` |
| **考纲与词库 (4)** | `syllabus_nodes_index` | `node_id PK`, `domain`, `chapter_title`, `node_title`, `weight_stars`, `public_ukb_entry_id`, `exam_cycle` |
| | `user_node_mastery` | `user_id`, `node_id`, `state(unseen\|learning\|mastered\|degraded)`, `fsrs_stability`, `fsrs_difficulty`, `due_at`, `accuracy_rate`, `feynman_best_score`, `PK(user_id, node_id)` |
| | `vocab_words` | `word_id PK`, `lemma`, `phonetic`, `exam_freq_eng1`, `exam_freq_eng2`, `base_meaning`, `polysemy_senses_json`, `collocations_json`, `exam_sentence`, `exam_source` |
| | `user_vocab_progress` | `user_id`, `word_id`, `in_notebook`, `reps`, `lapses`, `fsrs_stability`, `fsrs_difficulty`, `due_at`, `PK(user_id, word_id)` |
| **四科闭环 (6)** | `error_questions` | `error_id PK`, `user_id FK`, `subject`, `node_id`, `stem_md`, `user_wrong_process`, `breakpoint_diagnosis`, `error_causes_json`, `correct_solution_md`, `socratic_hints_json`, `media_refs_json`, `strike_pass_count`, `status(active\|graduated)`, `personal_ukb_gap_id` |
| | `variant_drills` | `drill_id PK`, `source_error_id FK`, `tier(L1_isomorphic\|L2_trap_tweak\|L3_transfer)`, `question_md`, `answer_md`, `analysis_md`, `user_result` |
| | `feynman_sessions` | `id PK`, `user_id FK`, `node_id`, `mode(concept\|problem)`, `transcript`, `challenger_question`, `score_correctness`, `score_clarity`, `score_authenticity`, `feedback_md` |
| | `english_reading_items` | `id PK`, `user_id`, `title`, `source_label`, `eng_type`, `difficulty_stars`, `est_minutes`, `status(queued\|reading\|done)`, `content_en`, `sentence_analysis_json`, `logic_map_json`, `distractor_notes_json` |
| | `subjective_submissions` | `id PK`, `user_id FK`, `subject(eng_trans\|eng_essay\|pol_essay\|major_essay\|major_code)`, `prompt_title`, `user_input`, `media_refs_json`, `estimated_score`, `rubric_breakdown_json`, `annotated_feedback_md` |
| | `major_doc_imports` | `id PK`, `user_id FK`, `filename`, `extract_mode`, `status(queued\|compiling\|ready\|failed)`, `compiled_nodes_count`, `personal_ukb_entry_id`, `created_at` |
| **模考复试与Agent (2)** | `exam_sessions` | `id PK`, `user_id FK`, `exam_kind(stage_gate\|mock_single\|mock_full\|reexam_sim)`, `subject`, `blind_preset`, `total_score`, `duration_minutes`, `pacing_heatmap_json`, `stoploss_alerts_count`, `summary_json` |
| | `agent_runs_and_staging` | `run_id PK`, `user_id`, `agent_role`, `adapter_backend(demo\|zcode)`, `zcode_session_id`, `zcode_trace_id`, `compiled_context_hash`, `blind_preset`, `evolution_candidates_json`, `status`, `created_at` |

> **说明**：原规划中 `reexam_prep_sessions` 已统一整合进 `exam_sessions(exam_kind='reexam_sim')` 与 `subjective_submissions`，精确收口为 **26 张核心业务表**，零冗余多真源。

---

## 四、 可配置建议阈值（`config/advisory_thresholds.json`）

以下参数仅作界面提示与排序参考，不构成不可绕过的硬锁：
- `daily_score_weights`：`execution=25, focus=20, net_gain=25, habits=15, reflection=15`
- `stage_gate_hint_score`：`65`（低于建议值时弹出“补短板专项包”推荐，仍允许用户自主确认进入下一阶段）
- `math_stoploss_minutes`：`choice_fill=5, calculation=15`
- `english_reading_pace_minutes`：`20`
- `ukb_evolution`：`trial_validation_rounds=3, auto_gap_hit_threshold=2, conquered_pass_streak=3`
- `fake_effort_hints`：`consecutive_zero_practice_days=3, low_completion_replan_days=3`
