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
