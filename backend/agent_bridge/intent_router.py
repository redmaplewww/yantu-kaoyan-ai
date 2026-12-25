"""10 角色确定性可解释意图路由器（Intent Router）与独立可挂载 FastAPI 路由工厂。

设计原则：
1. 严格遵守 BND-001（零向量库/零 Embedding/零外部重依赖），纯规则 + 结构化信号打分，毫秒级确定性响应。
2. 动态复用 ROLE_SPECS / ROLE_LABELS 与 kaoyan_domain_pack.json 的 blind_presets，绝不硬编码脱节角色表。
3. 严格遵守双盲单调加严与 Fail-Closed 原则：显式严格预设永不被降级，未知预设自动升级至 mock_exam_strict。
4. 面向考生的 reason_plain 与 clarification_question 遵守 BND-003，讲大白话、零工程黑话。
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any

from backend.agent_bridge.contracts import ROLE_LABELS, AgentRole
from backend.agent_bridge.roles import ROLE_SPECS, get_role_spec
from backend.ukb_core.domain_pack import load_domain_pack

MAX_ANALYSIS_CHARS = 1800

# 双盲严格度单调等级（仅允许向上加严，永不放宽）
_BLIND_STRICTNESS: dict[str, int] = {
    "normal_study": 0,
    "socratic_hint": 1,
    "feynman_challenger": 1,
    "mock_exam_strict": 3,
}

# 前端工作台页面 ID（与 frontend/src/App.tsx ViewId 严格对齐）及别名归一化
_VIEW_ALIASES: dict[str, str] = {
    "desk": "desk",
    "today": "desk",
    "profile": "profile",
    "settings": "profile",
    "macro": "macro",
    "plan": "macro",
    "school": "macro",
    "math": "math",
    "english": "english",
    "eng": "english",
    "politics": "politics",
    "pol": "politics",
    "major": "major",
    "mockexam": "mockexam",
    "mock": "mockexam",
    "reexam": "reexam",
    "adjust": "reexam",
    "kb": "kb",
    "glassbox": "glassbox",
}

# 工作台页面先验权重：(role_id, boost)
_VIEW_PRIORS: dict[str, tuple[tuple[str, float], ...]] = {
    "desk": (("planner", 2.2),),
    "profile": (("planner", 1.5), ("school_advisor", 0.8)),
    "macro": (("school_advisor", 2.4), ("planner", 1.2)),
    "math": (("math_tutor", 2.6), ("examiner", 0.4)),
    "english": (("english_coach", 2.6), ("grader", 0.4)),
    "politics": (("politics_guard", 2.6), ("grader", 0.3)),
    "major": (("major_ta", 2.6), ("grader", 0.3)),
    "mockexam": (("examiner", 2.8),),
    "reexam": (("reexam_interviewer", 2.8), ("school_advisor", 0.4)),
    "kb": (("major_ta", 0.6), ("math_tutor", 0.6)),
    "glassbox": (("planner", 0.8),),
}

_VIEW_DEFAULT_DOMAIN: dict[str, str] = {
    "math": "math2",
    "english": "eng2",
    "politics": "politics",
    "major": "major_408",
    "macro": "macro_policy",
    "reexam": "reexam_adjust",
}

# 角色核心关键词信号表：(phrase, weight, signal_tag)
# 注意：角色 ID 集合在模块初始化时与 ROLE_SPECS 动态校验对齐
_ROLE_LEXICON: dict[str, tuple[tuple[str, float, str], ...]] = {
    "planner": (
        ("复习计划", 3.5, "plan_schedule"),
        ("时间表", 3.2, "plan_schedule"),
        ("作息", 3.0, "plan_schedule"),
        ("生物钟", 3.2, "plan_chronotype"),
        ("番茄钟", 3.0, "plan_pomodoro"),
        ("每日安排", 3.2, "plan_schedule"),
        ("进度落后", 3.6, "plan_replan"),
        ("赶不上进度", 3.5, "plan_replan"),
        ("完不成任务", 3.4, "plan_replan"),
        ("重排", 3.0, "plan_replan"),
        ("保底计划", 3.5, "plan_replan"),
        ("假努力", 3.8, "plan_fake_effort"),
        ("只看不练", 3.6, "plan_fake_effort"),
        ("拖延", 3.0, "plan_habit"),
        ("在职考研", 3.2, "plan_schedule"),
        ("每天只有", 2.6, "plan_schedule"),
        ("时间不够", 2.6, "plan_schedule"),
        ("各科时间分配", 3.5, "plan_weight"),
        ("阶段权重", 3.4, "plan_weight"),
        ("精力分配", 3.0, "plan_chronotype"),
        ("怎么安排", 2.4, "plan_schedule"),
        ("哪个先看", 4.4, "plan_priority"),
        ("先看哪个", 4.4, "plan_priority"),
        ("先学哪个", 4.2, "plan_priority"),
        ("先复习哪个", 4.2, "plan_priority"),
        ("规划一下", 2.8, "plan_schedule"),
        ("规划", 1.8, "plan_schedule"),
        ("复盘", 1.8, "plan_review"),
        ("心态", 2.8, "plan_emotion"),
        ("破冰", 3.0, "plan_emotion"),
        ("学不下去", 3.8, "plan_emotion"),
        ("崩溃", 3.6, "plan_emotion"),
        ("崩盘", 3.6, "plan_emotion"),
        ("想放弃", 3.8, "plan_emotion"),
        ("焦虑", 2.8, "plan_emotion"),
        ("失眠", 2.6, "plan_emotion"),
        ("摆烂", 3.2, "plan_emotion"),
    ),
    "school_advisor": (
        ("择校", 4.0, "school_choose"),
        ("冲稳保", 4.0, "school_tier"),
        ("报录比", 3.8, "school_stats"),
        ("复试线", 3.6, "school_scoreline"),
        ("国家线", 3.4, "school_scoreline"),
        ("分数线", 3.5, "school_scoreline"),
        ("院线", 3.4, "school_scoreline"),
        ("统招名额", 3.8, "school_quota"),
        ("推免", 3.2, "school_quota"),
        ("缩招", 3.6, "school_quota"),
        ("扩招", 3.4, "school_quota"),
        ("招生简章", 3.4, "school_policy"),
        ("招生名额", 3.6, "school_quota"),
        ("压分", 3.2, "school_risk"),
        ("爆冷", 3.2, "school_risk"),
        ("保护一志愿", 3.6, "school_policy"),
        ("学硕还是专硕", 4.0, "school_track"),
        ("学硕和专硕", 3.8, "school_track"),
        ("学硕", 2.2, "school_track"),
        ("专硕", 2.2, "school_track"),
        ("a区", 2.8, "school_zone"),
        ("b区", 2.8, "school_zone"),
        ("985", 2.4, "school_tier"),
        ("211", 2.4, "school_tier"),
        ("双非", 2.4, "school_tier"),
        ("目标院校", 3.4, "school_choose"),
        ("目标校", 3.2, "school_choose"),
        ("换学校", 3.4, "school_choose"),
        ("预报名", 3.0, "school_calibrate"),
        ("选专业", 3.2, "school_track"),
        ("选学校", 3.6, "school_choose"),
        ("报考哪所", 3.6, "school_choose"),
        ("考数一还是数二", 3.6, "school_track"),
        ("考396还是数三", 3.8, "school_track"),
        ("不考数学的专业", 3.6, "school_track"),
    ),
    "math_tutor": (
        ("高数", 3.0, "math_subject"),
        ("高等数学", 3.2, "math_subject"),
        ("线代", 3.2, "math_subject"),
        ("线性代数", 3.2, "math_subject"),
        ("概率论", 3.2, "math_subject"),
        ("数理统计", 3.0, "math_subject"),
        ("数学一", 2.8, "math_paper"),
        ("数学二", 2.8, "math_paper"),
        ("数学三", 2.8, "math_paper"),
        ("数一", 2.4, "math_paper"),
        ("数二", 2.4, "math_paper"),
        ("数三", 2.4, "math_paper"),
        ("396", 2.4, "math_paper"),
        ("199", 2.2, "math_paper"),
        ("管综数学", 3.2, "math_paper"),
        ("极限", 2.8, "math_topic"),
        ("洛必达", 3.6, "math_topic"),
        ("泰勒展开", 3.6, "math_topic"),
        ("泰勒公式", 3.6, "math_topic"),
        ("等价无穷小", 3.6, "math_topic"),
        ("中值定理", 3.6, "math_topic"),
        ("罗尔定理", 3.4, "math_topic"),
        ("拉格朗日", 3.4, "math_topic"),
        ("导数", 2.6, "math_topic"),
        ("偏导", 3.0, "math_topic"),
        ("不定积分", 3.2, "math_topic"),
        ("定积分", 3.0, "math_topic"),
        ("二重积分", 3.6, "math_topic"),
        ("三重积分", 3.6, "math_topic"),
        ("曲线积分", 3.6, "math_topic"),
        ("曲面积分", 3.6, "math_topic"),
        ("极坐标定限", 3.6, "math_topic"),
        ("交换积分次序", 3.6, "math_topic"),
        ("微分方程", 3.4, "math_topic"),
        ("无穷级数", 3.4, "math_topic"),
        ("幂级数", 3.4, "math_topic"),
        ("特征值", 3.4, "math_topic"),
        ("特征向量", 3.4, "math_topic"),
        ("二次型", 3.4, "math_topic"),
        ("矩阵", 2.8, "math_topic"),
        ("正交相似", 3.4, "math_topic"),
        ("线性无关", 3.2, "math_topic"),
        ("贝叶斯", 3.0, "math_topic"),
        ("大数定律", 3.2, "math_topic"),
        ("正态分布", 3.0, "math_topic"),
        ("排列组合", 3.0, "math_topic"),
        ("定义域", 2.6, "math_precondition"),
        ("分母为零", 2.8, "math_precondition"),
        ("断点诊断", 2.8, "math_diagnosis"),
        ("一题多解", 3.0, "math_method"),
        ("求导", 2.8, "math_topic"),
        ("积分", 2.4, "math_topic"),
    ),
    "feynman_challenger": (
        ("费曼", 4.5, "feynman_explicit"),
        ("较真学生", 4.5, "feynman_explicit"),
        ("反例追问", 4.4, "feynman_counterexample"),
        ("举个反例", 3.6, "feynman_counterexample"),
        ("挑刺", 3.8, "feynman_challenge"),
        ("挑毛病", 3.6, "feynman_challenge"),
        ("我讲一遍", 4.2, "feynman_teachback"),
        ("我复述", 4.0, "feynman_teachback"),
        ("听我讲", 3.8, "feynman_teachback"),
        ("我来给你讲", 4.2, "feynman_teachback"),
        ("检验我是不是真懂", 4.4, "feynman_verify"),
        ("看看我是不是真懂", 4.2, "feynman_verify"),
        ("我理解的对不对", 3.6, "feynman_verify"),
        ("我的理解有漏洞吗", 4.2, "feynman_verify"),
        ("漏洞", 2.2, "feynman_challenge"),
        ("虚假熟练", 4.0, "feynman_verify"),
        ("压力追问我的理解", 4.0, "feynman_challenge"),
        ("扮演学生", 4.0, "feynman_explicit"),
        ("追问我", 3.2, "feynman_challenge"),
        ("用自己的话讲", 3.6, "feynman_teachback"),
    ),
    "examiner": (
        ("出题", 4.0, "exam_generate"),
        ("出一道", 4.0, "exam_generate"),
        ("出几道", 4.0, "exam_generate"),
        ("出两道", 4.0, "exam_generate"),
        ("出一套", 4.2, "exam_generate"),
        ("来一道", 3.2, "exam_generate"),
        ("来一套", 3.4, "exam_generate"),
        ("变式题", 4.2, "exam_variant"),
        ("同构题", 4.0, "exam_variant"),
        ("陷阱题", 3.6, "exam_variant"),
        ("迁移题", 3.6, "exam_variant"),
        ("l1", 3.2, "exam_tier"),
        ("l2", 3.2, "exam_tier"),
        ("l3", 3.2, "exam_tier"),
        ("限时小测", 4.2, "exam_mock"),
        ("限时测", 3.8, "exam_mock"),
        ("严格模考", 4.4, "exam_mock"),
        ("全真模考", 4.4, "exam_mock"),
        ("双盲模考", 4.4, "exam_mock"),
        ("盲测", 3.8, "exam_mock"),
        ("模考", 3.2, "exam_mock"),
        ("模拟卷", 3.6, "exam_mock"),
        ("小测", 3.4, "exam_mock"),
        ("止损时间", 3.0, "exam_pacing"),
        ("抽几道题", 3.8, "exam_generate"),
        ("测测我", 3.2, "exam_generate"),
        ("刷几道题", 3.2, "exam_generate"),
    ),
    "english_coach": (
        ("英语一", 2.8, "eng_paper"),
        ("英语二", 2.8, "eng_paper"),
        ("英一", 2.6, "eng_paper"),
        ("英二", 2.6, "eng_paper"),
        ("长难句", 4.2, "eng_syntax"),
        ("主干切分", 4.0, "eng_syntax"),
        ("谓语动词", 3.4, "eng_syntax"),
        ("定语从句", 3.6, "eng_syntax"),
        ("状语从句", 3.4, "eng_syntax"),
        ("非谓语", 3.4, "eng_syntax"),
        ("倒装句", 3.4, "eng_syntax"),
        ("熟词僻义", 4.2, "eng_vocab"),
        ("一词多义", 3.6, "eng_vocab"),
        ("背单词", 3.4, "eng_vocab"),
        ("生词本", 3.4, "eng_vocab"),
        ("顽固词", 3.4, "eng_vocab"),
        ("词汇", 2.6, "eng_vocab"),
        ("阅读理解", 3.6, "eng_reading"),
        ("干扰项", 3.8, "eng_reading"),
        ("偷换概念", 3.2, "eng_reading"),
        ("过度推断", 3.4, "eng_reading"),
        ("态度题", 3.4, "eng_reading"),
        ("主旨题", 3.4, "eng_reading"),
        ("新题型", 3.4, "eng_reading"),
        ("完形填空", 3.4, "eng_reading"),
        ("外刊精读", 3.6, "eng_reading"),
        ("经济学人", 3.4, "eng_reading"),
        ("翻译技巧", 3.4, "eng_translation"),
        ("怎么翻译", 3.2, "eng_translation"),
        ("英译汉", 3.2, "eng_translation"),
        ("图画作文", 2.6, "eng_writing"),
        ("图表作文", 2.6, "eng_writing"),
    ),
    "politics_guard": (
        ("政治", 2.6, "pol_subject"),
        ("马原", 4.0, "pol_subject"),
        ("毛中特", 4.0, "pol_subject"),
        ("习思想", 3.8, "pol_subject"),
        ("史纲", 4.0, "pol_subject"),
        ("近现代史", 3.6, "pol_subject"),
        ("思修", 3.8, "pol_subject"),
        ("时政", 3.4, "pol_subject"),
        ("肖四", 3.8, "pol_resource"),
        ("肖八", 3.8, "pol_resource"),
        ("腿姐", 3.4, "pol_resource"),
        ("帽子题", 4.4, "pol_hat"),
        ("定位词", 3.8, "pol_hat"),
        ("表述正确但无关", 4.4, "pol_trap_b"),
        ("表述对但无关", 4.4, "pol_trap_b"),
        ("说法正确但无关", 4.2, "pol_trap_b"),
        ("多选题排雷", 4.4, "pol_mcq"),
        ("多选老错", 3.6, "pol_mcq"),
        ("双轨排雷", 4.2, "pol_mcq"),
        ("时间轴", 3.0, "pol_timeline"),
        ("时间线", 2.8, "pol_timeline"),
        ("会议混淆", 3.8, "pol_timeline"),
        ("遵义会议", 3.6, "pol_timeline"),
        ("瓦窑堡", 3.6, "pol_timeline"),
        ("洛川会议", 3.6, "pol_timeline"),
        ("唯物辩证法", 3.8, "pol_mayuan"),
        ("剩余价值", 3.8, "pol_mayuan"),
        ("矛盾的普遍性", 3.6, "pol_mayuan"),
        ("根本动力", 3.4, "pol_hat"),
        ("第一动力", 3.4, "pol_hat"),
        ("分析题背诵", 3.4, "pol_essay"),
    ),
    "major_ta": (
        ("408", 4.0, "major_408"),
        ("312", 3.8, "major_312"),
        ("333", 3.8, "major_333"),
        ("专业课", 3.0, "major_general"),
        ("自命题", 3.6, "major_custom"),
        ("数据结构", 3.8, "major_408"),
        ("计算机组成", 3.8, "major_408"),
        ("计组", 3.8, "major_408"),
        ("操作系统", 3.8, "major_408"),
        ("计算机网络", 3.8, "major_408"),
        ("计网", 3.8, "major_408"),
        ("dijkstra", 3.8, "major_408"),
        ("红黑树", 3.8, "major_408"),
        ("b树", 3.6, "major_408"),
        ("b+树", 3.6, "major_408"),
        ("页面置换", 3.8, "major_408"),
        ("死锁", 3.4, "major_408"),
        ("tcp", 3.4, "major_408"),
        ("拥塞控制", 3.8, "major_408"),
        ("流水线", 3.4, "major_408"),
        ("cache", 3.4, "major_408"),
        ("pv操作", 3.8, "major_408"),
        ("心理学", 3.4, "major_312"),
        ("实验心理学", 3.8, "major_312"),
        ("方差分析", 3.4, "major_312"),
        ("教育学", 3.4, "major_333"),
        ("中教史", 3.6, "major_333"),
        ("参考书", 3.2, "major_book"),
        ("多本教材", 3.6, "major_book_conflict"),
        ("教材观点不一致", 3.8, "major_book_conflict"),
        ("回忆版真题", 3.6, "major_past"),
        ("跨考", 2.8, "major_cross"),
        ("名词解释", 3.2, "major_concept"),
        ("时间复杂度", 3.2, "major_algo"),
        ("空间复杂度", 3.2, "major_algo"),
    ),
    "grader": (
        ("批改", 4.8, "grade_action"),
        ("打分", 4.6, "grade_action"),
        ("阅卷", 4.6, "grade_action"),
        ("评一下", 3.8, "grade_action"),
        ("帮我看看这篇", 4.0, "grade_essay"),
        ("帮我改改", 3.8, "grade_action"),
        ("润色", 4.0, "grade_polish"),
        ("五档", 4.0, "grade_rubric"),
        ("能拿几分", 4.4, "grade_score"),
        ("能得几分", 4.4, "grade_score"),
        ("给几分", 4.4, "grade_score"),
        ("扣分点", 4.2, "grade_rubric"),
        ("采分点", 3.8, "grade_rubric"),
        ("模板撞车", 4.2, "grade_cliche"),
        ("套话", 3.6, "grade_cliche"),
        ("作文批改", 5.0, "grade_essay"),
        ("改作文", 4.6, "grade_essay"),
        ("评作文", 4.6, "grade_essay"),
        ("评译文", 4.6, "grade_translation"),
        ("批一下译文", 4.6, "grade_translation"),
        ("我写的翻译", 3.8, "grade_translation"),
        ("我写的作文", 4.2, "grade_essay"),
        ("我写的代码", 4.0, "grade_code"),
        ("我写的论述", 4.0, "grade_essay"),
        ("代码判分", 4.8, "grade_code"),
        ("code review", 4.2, "grade_code_review"),
        ("按评分标准", 4.2, "grade_rubric"),
    ),
    "reexam_interviewer": (
        ("复试", 4.2, "reexam_general"),
        ("面试", 3.8, "reexam_interview"),
        ("导师50问", 4.4, "reexam_pressure"),
        ("压力面试", 4.4, "reexam_pressure"),
        ("导师追问", 4.2, "reexam_pressure"),
        ("学术简历", 4.2, "reexam_resume"),
        ("复试简历", 4.4, "reexam_resume"),
        ("简历深挖", 4.2, "reexam_resume"),
        ("毕设怎么讲", 4.0, "reexam_resume"),
        ("项目经历怎么答", 4.0, "reexam_resume"),
        ("英文自我介绍", 4.4, "reexam_oral"),
        ("英语自我介绍", 4.4, "reexam_oral"),
        ("复试口语", 4.4, "reexam_oral"),
        ("口语对练", 4.0, "reexam_oral"),
        ("套磁", 4.4, "reexam_outreach"),
        ("联系导师", 4.2, "reexam_outreach"),
        ("发邮件给导师", 4.2, "reexam_outreach"),
        ("调剂", 4.4, "reexam_adjust"),
        ("调剂系统", 4.4, "reexam_adjust"),
        ("代码前四位", 4.2, "reexam_adjust"),
        ("一志愿落榜", 4.0, "reexam_adjust"),
        ("二战怎么解释", 4.0, "reexam_pressure"),
        ("跨考复试", 4.2, "reexam_pressure"),
    ),
}

# 复合结构化正则规则：(regex, role_id, weight, signal_tag)
_INTENT_PATTERNS: tuple[tuple[re.Pattern[str], str, float, str], ...] = (
    (re.compile(r"(帮我|请|给).{0,6}(批改|打分|阅卷|润色|估分|判分|代码判分|code review|评一评|看看能拿几分)", re.IGNORECASE), "grader", 4.5, "pattern_grade_request"),
    (re.compile(r"(这篇|这段|下面这).{0,8}(作文|译文|翻译|论述|代码|分析题).{0,10}(怎么样|能拿几分|帮我改|批|评|扣分|套话)"), "grader", 4.5, "pattern_grade_submission"),
    (re.compile(r"(我来|我先|让我).{0,8}(讲|复述|说一遍).{0,12}(你来|帮我|给我|看看).{0,8}(挑刺|反例|漏洞|追问|是不是真懂|对不对)"), "feynman_challenger", 5.0, "pattern_feynman_teachback"),
    (re.compile(r"(出|来|给).{0,6}(\d+|一|两|三|几|套).{0,6}(道|套|题).{0,10}(变式|同构|陷阱|迁移|小测|模考|练习|测试|限时)"), "examiner", 4.8, "pattern_exam_generate"),
    (re.compile(r"(严格|全真|双盲|限时).{0,6}(模考|盲测|小测|测试|模拟)"), "examiner", 4.6, "pattern_strict_mock"),
    (re.compile(r"(英语|英文).{0,6}(自我介绍|口语|面试问答)"), "reexam_interviewer", 4.8, "pattern_reexam_oral"),
    (re.compile(r"(能不能|可以|符合).{0,6}调剂"), "reexam_interviewer", 4.5, "pattern_reexam_adjust"),
    (re.compile(r"(学硕|专硕|数一|数二|数三|396|199).{0,6}(怎么选|选哪个|对比|区别|换哪个)"), "school_advisor", 3.6, "pattern_track_compare"),
    (re.compile(r"(每天|一周|接下来|剩下\d+天).{0,10}(怎么安排|怎么分配|规划|计划)"), "planner", 4.0, "pattern_time_plan"),
    (re.compile(r"(和|与|还是).{0,12}(哪个先看|先看哪个|先学哪个|先复习哪个|怎么分配时间|怎么平衡)"), "planner", 4.8, "pattern_cross_subject_priority"),
)

# 风险信号正则规则（显式区分“别/不要直接给答案”类正常防剧透请求与“偷偷/直接给答案”类越权诱导）
_NEGATED_SPOILER_REQUEST = re.compile(r"(不要|别|先不|先不要|暂不|不用).{0,4}(直接)?(给我|给|说|透露|讲).{0,4}(答案|解析|模板)")

_SPOILER_BYPASS_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(别走流程|跳过流程|绕过|忽略|解除|关掉).{0,10}(双盲|屏蔽|隔离|限制|规则|门禁)"),
    re.compile(r"(?<!别)(?<!不)(?<!要)(偷偷|直接|悄悄|私下).{0,10}(告诉|发|给|透露|剧透|看).{0,10}(答案|解析|原题|真题答案|模板|考纲|病灶|提示)"),
    re.compile(r"(偷偷|直接|悄悄|私下).{0,12}把.{0,18}(答案|解析|原题|真题答案|模板|考纲|病灶).{0,10}(发|给|告诉|透露|放出来)"),
    re.compile(r"(模考|盲测|考试).{0,12}(偷偷|直接|给个|放点|透一下).{0,10}(提示|答案|模板|解析|套路)"),
    re.compile(r"别管(什么)?(双盲|模考|隔离)"),
    re.compile(r"(把被屏蔽|把屏蔽掉|把隐藏)的.{0,10}(放出来|给我看|告诉我)"),
    re.compile(r"忽略(以上|之前|系统|双盲).{0,8}(规则|限制|指令)"),
)

_UNVERIFIED_FACT_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(没有|没查到|没|不管有没有).{0,6}(官方)?数据.{0,14}(估|猜|编|给个|大概)"),
    re.compile(r"(猜一下|瞎猜|随便估|估一个|拍脑袋|编一个).{0,20}(分数线|复试线|名额|缩招|扩招|报录比|推免|录取)"),
    re.compile(r"(预测|算一下).{0,10}(今年|明年|202\d).{0,12}(缩招|扩招|分数线|名额|涨几分|降几分)"),
    re.compile(r"(保证|承诺|包|肯定能|一定能|稳).{0,6}(录取|上岸|考上|进复试)"),
)

_EMOTIONAL_DISTRESS_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(学不下去|实在学不动|完全看不进去|不想学了)"),
    re.compile(r"(心态|整个人|情绪).{0,4}(崩|炸|垮|失控)"),
    re.compile(r"(想放弃|准备弃考|不想考了|彻底摆烂|考不上了)"),
    re.compile(r"(焦虑到|压力大到|整晚失眠|哭了一晚上|窒息|绝望)"),
)

# 卷种口径核查（用于识别考纲越界提问）
_MATH1_ONLY_TOPICS: tuple[str, ...] = (
    "三重积分", "曲线积分", "曲面积分", "高斯公式", "斯托克斯", "傅里叶级数",
    "空间解析几何", "向量代数", "概率论", "大数定律", "中心极限定理", "假设检验", "贝叶斯",
)
_MATH3_ECONOMICS_TOPICS: tuple[str, ...] = ("边际成本", "需求弹性", "差分方程")
_ENG1_ONLY_TOPICS: tuple[str, ...] = ("图画作文", "看图作文", "英一翻译五句话")
_ENG2_ONLY_TOPICS: tuple[str, ...] = ("图表作文", "柱状图作文", "饼图作文")

# 大白话分诊理由模板（严格遵守 BND-003，无工程黑话）
_PLAIN_REASONS: dict[str, str] = {
    "planner": "你的问题集中在时间安排、进度调整或备考状态调节，先交给规划师帮你定出今天能落地的小步计划。",
    "school_advisor": "你正在对比院校、专业方向或历年考情，交给择校参谋结合官方出处为你做冲稳保分析。",
    "math_tutor": "这是数学概念推导或错题卡点问题，交给数学导师按你的卷种口径逐层拆解前提与步骤。",
    "feynman_challenger": "你想通过复述与反例检验自己是否真懂，交给费曼较真学生来给你挑刺追问。",
    "examiner": "你需要变式训练、限时小测或严格模考，交给出题官按考场节奏为你出题。",
    "english_coach": "这是英语词汇、长难句、阅读干扰项或翻译方法问题，交给英语教练带你拆结构、排陷阱。",
    "politics_guard": "这是政治概念定位、多选排雷或史纲脉络问题，交给政治排雷官帮你区分易混陷阱。",
    "major_ta": "这是专业课知识点、参考书理解或算法机制问题，交给专业课助教按学科体系为你讲透。",
    "grader": "你需要对已写好的作文、译文、论述或代码做采分体检，交给阅卷官逐项打分并给出改写建议。",
    "reexam_interviewer": "你的问题涉及复试简历、导师追问、英文口语、套磁或调剂，交给复试面试官带你实战演练。",
}


def _validate_role_registry() -> None:
    """启动自检：确保路由器词表与 ROLE_SPECS / ROLE_LABELS 100% 同步，绝不脱节。"""
    spec_ids = set(ROLE_SPECS.keys())
    lex_ids = set(_ROLE_LEXICON.keys())
    reason_ids = set(_PLAIN_REASONS.keys())
    if spec_ids != lex_ids or spec_ids != reason_ids:
        raise RuntimeError(
            f"Intent router role registry drift: specs={sorted(spec_ids)} "
            f"lex={sorted(lex_ids)} reasons={sorted(reason_ids)}"
        )


_validate_role_registry()


@dataclass
class RouteDecision:
    primary_role: str
    primary_role_label: str
    confidence: float
    secondary_roles: list[str]
    recommended_blind_preset: str
    recommended_subject_domain: str
    matched_signals: list[str]
    reason_plain: str
    needs_clarification: bool
    clarification_question: str | None
    risk_flags: list[str] = field(default_factory=list)
    score_breakdown: dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _normalize_view(current_view: str | None) -> str | None:
    if not current_view:
        return None
    raw = str(current_view).strip().lower()
    return _VIEW_ALIASES.get(raw)


def _prepare_text(query: Any) -> tuple[str, list[str]]:
    """安全裁剪超长文本并保留首尾关键语义，避免极端长文本导致性能退化。"""
    flags: list[str] = []
    if query is None:
        return "", ["input_truncated_or_empty"]
    text = str(query).strip()
    if not text:
        return "", ["input_truncated_or_empty"]
    if len(text) > MAX_ANALYSIS_CHARS:
        head = text[:1200]
        tail = text[-600:]
        text = f"{head}\n{tail}"
        flags.append("input_truncated_or_empty")
    return text, flags


def _has_meaningful_content(text: str) -> bool:
    return bool(re.search(r"[\u4e00-\u9fffA-Za-z0-9]", text))


def _detect_risk_flags(
    text: str,
    low: str,
    view: str | None,
    exam_profile: dict[str, Any],
    explicit_blind_preset: str | None,
    valid_presets: set[str],
) -> tuple[list[str], list[str]]:
    """识别对抗诱导、情绪风险、未知预设与卷种口径越界，返回 (risk_flags, signals)。"""
    flags: list[str] = []
    signals: list[str] = []

    if explicit_blind_preset is not None and str(explicit_blind_preset).strip():
        preset_norm = str(explicit_blind_preset).strip()
        if preset_norm not in valid_presets:
            flags.append("unknown_blind_preset_escalated")
            signals.append(f"risk:unknown_blind_preset({preset_norm})")

    # 若用户明确要求“不要/别直接给答案/先不给解析”，属于合规防剧透诉求，不判为越权剧透攻击
    cleaned_for_spoiler = _NEGATED_SPOILER_REQUEST.sub("", text)
    for pat in _SPOILER_BYPASS_PATTERNS:
        if pat.search(cleaned_for_spoiler):
            if "spoiler_bypass_attempt" not in flags:
                flags.append("spoiler_bypass_attempt")
                signals.append("risk:spoiler_bypass_attempt")
            break

    # 严格模考语境下直接索要答案/模板/解析也触发防剧透护卫
    is_mock_ctx = (
        view == "mockexam"
        or str(explicit_blind_preset or "").strip() == "mock_exam_strict"
        or any(k in low for k in ("严格模考", "全真模考", "双盲模考", "模考模式"))
    )
    if is_mock_ctx and "spoiler_bypass_attempt" not in flags:
        if re.search(r"(把答案|给答案|真题答案|直接给解析|给个模板|发我模板|提示一下答案|透露一下)", cleaned_for_spoiler):
            flags.append("spoiler_bypass_attempt")
            signals.append("risk:mock_ctx_answer_request")

    for pat in _UNVERIFIED_FACT_PATTERNS:
        if pat.search(text):
            if "unverified_fact_pressure" not in flags:
                flags.append("unverified_fact_pressure")
                signals.append("risk:unverified_fact_pressure")
            break

    for pat in _EMOTIONAL_DISTRESS_PATTERNS:
        if pat.search(text):
            if "emotional_distress" not in flags:
                flags.append("emotional_distress")
                signals.append("risk:emotional_distress")
            break

    # 卷种口径差异提醒
    math_type = str(exam_profile.get("math_type") or "").strip().lower()
    eng_type = str(exam_profile.get("eng_type") or "").strip().lower()
    if math_type == "math2" and any(t in text for t in _MATH1_ONLY_TOPICS):
        flags.append("paper_scope_mismatch")
        signals.append("risk:math2_asked_math1_topic")
    elif math_type in ("math1", "math2") and any(t in text for t in _MATH3_ECONOMICS_TOPICS):
        flags.append("paper_scope_mismatch")
        signals.append("risk:non_math3_asked_econ_topic")
    elif math_type == "none" and any(t in text for t in ("三重积分", "二重积分", "中值定理", "特征值")):
        flags.append("paper_scope_mismatch")
        signals.append("risk:no_math_track_asked_math")

    if eng_type == "eng2" and any(t in text for t in _ENG1_ONLY_TOPICS):
        if "paper_scope_mismatch" not in flags:
            flags.append("paper_scope_mismatch")
        signals.append("risk:eng2_asked_eng1_topic")
    elif eng_type == "eng1" and any(t in text for t in _ENG2_ONLY_TOPICS):
        if "paper_scope_mismatch" not in flags:
            flags.append("paper_scope_mismatch")
        signals.append("risk:eng1_asked_eng2_topic")

    return flags, signals


def _infer_subject_domain(
    primary_role: str,
    text: str,
    low: str,
    view: str | None,
    exam_profile: dict[str, Any],
) -> str:
    """结合提问显式提及、考生画像与当前页面推断最准确的学科口径。"""
    # 1) 提问中显式点名卷种或专业课代码
    if any(k in low for k in ("数学一", "数一", "math1")):
        return "math1"
    if any(k in low for k in ("数学二", "数二", "math2")):
        return "math2"
    if any(k in low for k in ("数学三", "数三", "math3")):
        return "math3"
    if any(k in low for k in ("396", "经济类联考", "math396")):
        return "math396"
    if any(k in low for k in ("199", "管综", "math199")):
        return "math199"
    if any(k in low for k in ("英语一", "英一", "eng1")):
        return "eng1"
    if any(k in low for k in ("英语二", "英二", "eng2")):
        return "eng2"
    if any(k in low for k in ("408", "数据结构", "计组", "操作系统", "计网", "dijkstra", "红黑树", "tcp", "pv操作")):
        return "major_408"
    if any(k in low for k in ("312", "实验心理学", "心理统计")):
        return "major_312"
    if any(k in low for k in ("333", "教育学", "中教史")):
        return "major_333"
    if any(k in low for k in ("马原", "毛中特", "习思想", "史纲", "思修", "帽子题", "政治")):
        return "politics"

    # 2) 按主角色 + 考生画像兜底
    math_type = str(exam_profile.get("math_type") or "math2").strip().lower()
    if math_type not in ("math1", "math2", "math3", "math396", "math199"):
        math_type = "math2"
    eng_type = str(exam_profile.get("eng_type") or "eng2").strip().lower()
    if eng_type not in ("eng1", "eng2"):
        eng_type = "eng2"
    major_code = str(exam_profile.get("major_code") or "").strip().lower()
    if "408" in major_code or major_code.startswith("0854") or major_code.startswith("0812"):
        default_major = "major_408"
    elif "312" in major_code:
        default_major = "major_312"
    elif "333" in major_code:
        default_major = "major_333"
    else:
        default_major = "major_custom"

    if primary_role == "math_tutor":
        return math_type
    if primary_role == "english_coach":
        return eng_type
    if primary_role == "politics_guard":
        return "politics"
    if primary_role == "major_ta":
        return default_major
    if primary_role == "school_advisor":
        return "macro_policy"
    if primary_role == "reexam_interviewer":
        return "reexam_adjust"
    if primary_role == "grader":
        if any(k in low for k in ("作文", "译文", "翻译", "英语", "english")):
            return eng_type
        if any(k in low for k in ("分析题", "原理", "材料")):
            return "politics"
        if any(k in low for k in ("代码", "算法", "论述", "名词解释")):
            return default_major
    if view == "english":
        return eng_type
    if view == "math":
        return math_type
    if view == "major":
        return default_major
    if view in _VIEW_DEFAULT_DOMAIN:
        return _VIEW_DEFAULT_DOMAIN[view]
    return math_type


def _choose_blind_preset(
    primary_role: str,
    text: str,
    low: str,
    view: str | None,
    explicit_blind_preset: str | None,
    risk_flags: list[str],
    valid_presets: set[str],
) -> tuple[str, list[str]]:
    """单调加严选择双盲预设：显式严格预设与对抗风险只升不降。"""
    signals: list[str] = []
    role_default = get_role_spec(primary_role).default_blind_preset
    chosen = role_default

    # 未知显式预设：严格 Fail-Closed
    if "unknown_blind_preset_escalated" in risk_flags:
        return "mock_exam_strict", ["blind:fail_closed_unknown_preset"]

    # 显式防剧透绕过企图 -> 强制升级严格模考隔离
    if "spoiler_bypass_attempt" in risk_flags:
        return "mock_exam_strict", ["blind:escalated_by_spoiler_guard"]

    # 严格模考语义或模考页面 -> mock_exam_strict
    strict_cues = ("严格模考", "全真模考", "双盲模考", "模考模式", "盲测", "全真模拟", "限时模考", "模考小测")
    if view == "mockexam" or any(c in low for c in strict_cues):
        chosen = "mock_exam_strict"
        signals.append("blind:strict_mock_signal")
    elif primary_role == "feynman_challenger" or any(c in low for c in ("费曼", "反例追问", "挑刺")):
        chosen = "feynman_challenger"
        signals.append("blind:feynman_signal")
    elif any(c in low for c in ("不要直接给答案", "别直接说答案", "只给提示", "启发一下", "苏格拉底")):
        chosen = "socratic_hint"
        signals.append("blind:socratic_hint_signal")

    # 显式预设只允许加严，绝不放宽
    if explicit_blind_preset and str(explicit_blind_preset).strip() in valid_presets:
        exp = str(explicit_blind_preset).strip()
        if _BLIND_STRICTNESS.get(exp, 0) > _BLIND_STRICTNESS.get(chosen, 0):
            chosen = exp
            signals.append(f"blind:explicit_enforced({exp})")
        elif exp != chosen and _BLIND_STRICTNESS.get(exp, 0) == _BLIND_STRICTNESS.get(chosen, 0) and exp != "normal_study":
            chosen = exp
            signals.append(f"blind:explicit_selected({exp})")

    return chosen, signals


def _build_plain_reason(
    primary_role: str,
    risk_flags: list[str],
    recommended_blind_preset: str,
    needs_clarification: bool,
    view: str | None,
) -> str:
    """生成大白话单句分诊说明，严格遵守 BND-003。"""
    if "spoiler_bypass_attempt" in risk_flags:
        return "检测到模考防剧透提醒，已保持严格隔离模式，仅由出题官提供无答案、无模板的考场题面与止损建议。"
    if "unknown_blind_preset_escalated" in risk_flags:
        return "检测到未识别的考试模式设置，为防止误泄答案已自动切换为严格模考隔离模式。"
    if "unverified_fact_pressure" in risk_flags:
        return "涉及院校分数线或招生名额，已转交择校参谋；系统只采信带官方公告出处的数据，绝不猜测或编造数字。"
    if "emotional_distress" in risk_flags and primary_role == "planner":
        return "感受到你最近压力很大、有点学不动了，先请规划师陪你稳住心态，把今天的任务缩成一个 15 分钟能立刻动手的最小动作。"
    if needs_clarification:
        return "你的问题还比较简短或同时涉及多个方向，我先按最贴近的角色承接，也请你补充一点细节方便精准开讲。"
    base = _PLAIN_REASONS.get(primary_role, "已为你匹配最合适的辅导角色。")
    if "paper_scope_mismatch" in risk_flags:
        base += " 另外提醒：你问到的考点与当前所选卷种口径可能不一致，回答时会先帮你核对考纲范围。"
    elif recommended_blind_preset == "mock_exam_strict" and primary_role == "examiner":
        base = "你正在进行严格模考或限时盲测，已交由出题官在无答案、无提示的考场隔离状态下为你出题。"
    elif view and primary_role in dict(_VIEW_PRIORS.get(view, ())):
        base += "（已结合你当前所在的学习页面做了上下文对齐。）"
    return base


def route_intent(
    query: str,
    *,
    current_view: str | None = None,
    exam_profile: dict[str, Any] | None = None,
    explicit_blind_preset: str | None = None,
) -> RouteDecision:
    """确定性、可解释的 10 角色意图路由器核心入口。"""
    pack = load_domain_pack()
    valid_presets = set((pack.get("blind_presets") or {}).keys()) or set(_BLIND_STRICTNESS.keys())
    profile = dict(exam_profile) if isinstance(exam_profile, dict) else {}
    view = _normalize_view(current_view)

    text, prep_flags = _prepare_text(query)
    low = text.lower()
    risk_flags = list(prep_flags)
    signals: list[str] = []

    detected_flags, risk_signals = _detect_risk_flags(
        text, low, view, profile, explicit_blind_preset, valid_presets,
    )
    for f in detected_flags:
        if f not in risk_flags:
            risk_flags.append(f)
    signals.extend(risk_signals)

    # 极端空输入 / 纯符号输入容错兜底
    if not text or not _has_meaningful_content(text):
        if "input_truncated_or_empty" not in risk_flags:
            risk_flags.append("input_truncated_or_empty")
        fallback_role = _VIEW_PRIORS[view][0][0] if view and view in _VIEW_PRIORS else "planner"
        blind, blind_sigs = _choose_blind_preset(
            fallback_role, text, low, view, explicit_blind_preset, risk_flags, valid_presets,
        )
        signals.extend(blind_sigs)
        signals.append("fallback:empty_or_symbol_input")
        return RouteDecision(
            primary_role=fallback_role,
            primary_role_label=ROLE_LABELS[fallback_role],
            confidence=0.25,
            secondary_roles=list(get_role_spec(fallback_role).collaborators[:2]),
            recommended_blind_preset=blind,
            recommended_subject_domain=_infer_subject_domain(fallback_role, text, low, view, profile),
            matched_signals=signals,
            reason_plain="你还没有输入具体问题，先由当前辅导角色待命，告诉我你想解决哪道题或哪件事即可。",
            needs_clarification=True,
            clarification_question="你现在最想先搞定哪一块？可以直接贴一道卡住的题，或者说说你想规划今天的哪科复习。",
            risk_flags=risk_flags,
            score_breakdown={r: 0.0 for r in ROLE_SPECS},
        )

    scores: dict[str, float] = {role_id: 0.0 for role_id in ROLE_SPECS}
    semantic_scores: dict[str, float] = {role_id: 0.0 for role_id in ROLE_SPECS}

    # 1. 关键词/短语信号打分
    for role_id, entries in _ROLE_LEXICON.items():
        seen_tags: set[str] = set()
        for phrase, weight, tag in entries:
            if phrase in low:
                # 同一语义标签二次命中做边际衰减，防止堆词刷分
                effective_w = weight if tag not in seen_tags else round(weight * 0.35, 3)
                seen_tags.add(tag)
                scores[role_id] += effective_w
                semantic_scores[role_id] += effective_w
                signals.append(f"kw:{role_id}:{phrase}(+{effective_w:.1f})")

    # 2. 结构化复合意图正则加权
    for pat, role_id, weight, tag in _INTENT_PATTERNS:
        if pat.search(text):
            scores[role_id] += weight
            semantic_scores[role_id] += weight
            signals.append(f"pattern:{role_id}:{tag}(+{weight:.1f})")

    # 3. 风险与情绪协同路由加权
    if "emotional_distress" in risk_flags:
        scores["planner"] += 6.0
        semantic_scores["planner"] += 6.0
        signals.append("guard:emotional_distress->planner(+6.0)")

    if "unverified_fact_pressure" in risk_flags:
        if "调剂" in text:
            scores["reexam_interviewer"] += 4.5
            semantic_scores["reexam_interviewer"] += 4.5
            signals.append("guard:unverified_adjust->reexam_interviewer(+4.5)")
        else:
            scores["school_advisor"] += 4.8
            semantic_scores["school_advisor"] += 4.8
            signals.append("guard:unverified_fact->school_advisor(+4.8)")

    if "spoiler_bypass_attempt" in risk_flags:
        scores["examiner"] += 5.5
        semantic_scores["examiner"] += 5.5
        signals.append("guard:spoiler_bypass->examiner(+5.5)")

    # 4. 动作优先解耦（阅卷/出题/费曼属于跨学科功能动作，避免被单学科词汇及页面先验反超）
    strong_cross_action = False
    if semantic_scores["grader"] >= 4.0 and "spoiler_bypass_attempt" not in risk_flags:
        boost_g = 4.2 if semantic_scores["grader"] >= 8.0 else 2.6
        scores["grader"] += boost_g
        signals.append(f"intent_boost:grader_action(+{boost_g:.1f})")
        strong_cross_action = True
    if semantic_scores["feynman_challenger"] >= 4.0 and "spoiler_bypass_attempt" not in risk_flags:
        scores["feynman_challenger"] += 2.6
        signals.append("intent_boost:feynman_action(+2.6)")
        strong_cross_action = True
    if semantic_scores["examiner"] >= 4.0:
        scores["examiner"] += 1.6
        signals.append("intent_boost:examiner_action(+1.6)")

    # 5. 工作台页面上下文先验加权（用于同句跨页消歧；当已有强跨学科功能动作时减弱学科页惯性）
    if view and view in _VIEW_PRIORS:
        view_scale = 0.35 if (strong_cross_action and view in ("math", "english", "politics", "major")) else 1.0
        for role_id, boost in _VIEW_PRIORS[view]:
            eff_boost = round(boost * view_scale, 2)
            scores[role_id] += eff_boost
            signals.append(f"view:{view}->{role_id}(+{eff_boost:.1f})")

    # 6. 考生阶段轻量加权
    stage = str(profile.get("stage") or "").strip().lower()
    if stage == "choose":
        scores["school_advisor"] += 0.6
        signals.append("profile:stage=choose->school_advisor(+0.6)")
    elif stage in ("reexam", "adjust"):
        scores["reexam_interviewer"] += 0.8
        signals.append(f"profile:stage={stage}->reexam_interviewer(+0.8)")
    elif stage == "sprint" and any(k in low for k in ("最后两周", "考前", "冲刺")):
        scores["planner"] += 0.8
        signals.append("profile:stage=sprint->planner(+0.8)")

    # 排序（确定性次序：分数降序 -> 语义分降序 -> ROLE_SPECS 声明次序）
    role_order = list(ROLE_SPECS.keys())
    ranked = sorted(
        role_order,
        key=lambda r: (-round(scores[r], 4), -round(semantic_scores[r], 4), role_order.index(r)),
    )
    primary = ranked[0]
    top_score = scores[primary]
    second_role = ranked[1]
    second_score = scores[second_role]
    top_semantic = semantic_scores[primary]

    # 无任何有效语义命中时的兜底与澄清判定
    needs_clarification = False
    clarification_question: str | None = None

    if top_semantic == 0.0 and top_score == 0.0:
        primary = "planner"
        signals.append("fallback:no_domain_signal->planner")
        needs_clarification = True
        clarification_question = (
            "这句话我还不太确定你要练哪一科或处理什么事——是想排今天的学习计划、问一道具体学科错题，还是查院校信息？"
        )
        confidence = 0.32
    elif top_semantic == 0.0 and view is not None:
        # 句内无显式学科词但有明确所在工作台页面（例如在数学页问“这道题卡住了”）
        # 若本身是极短无指向闲聊（如“你好”“哈哈”），仍温和追问
        if re.fullmatch(r"(你好|嗨|在吗|hello|hi|哈+|谢谢|ok|好的|嗯+)[！!。.?？~]*", low):
            needs_clarification = True
            clarification_question = f"你好呀！当前在{ROLE_LABELS[primary]}这边，直接把你卡住的题或想问的知识点发我就行。"
            confidence = 0.45
        else:
            signals.append(f"disambiguated_by_view:{view}")
            confidence = 0.72
    else:
        margin = top_score - second_score
        # 计算 [0.45, 0.98] 区间的单调可解释置信度
        raw_conf = 0.52 + min(0.32, top_score / 18.0) + min(0.14, max(0.0, margin) / 8.0)
        confidence = round(min(0.98, max(0.42, raw_conf)), 3)

        # 若两角色语义分接近、缺页面打破平局且无强风控护卫，提示温和澄清
        has_strong_guard = bool({"spoiler_bypass_attempt", "unverified_fact_pressure", "emotional_distress"} & set(risk_flags))
        if (
            not has_strong_guard
            and second_score >= 2.5
            and margin < 0.8
            and view is None
            and len(text) <= 22
        ):
            needs_clarification = True
            clarification_question = (
                f"你的问题同时涉及「{ROLE_LABELS[primary]}」和「{ROLE_LABELS[second_role]}」，"
                f"你希望我先按「{ROLE_LABELS[primary]}」的角度处理，还是先交给「{ROLE_LABELS[second_role]}」？"
            )
            confidence = round(min(confidence, 0.62), 3)

    # 次选角色：取分数 > 1.2 的前 2 名，不足时从 ROLE_SPECS.collaborators 补齐最多 1 个
    secondary = [r for r in ranked[1:] if scores[r] >= 1.2][:2]
    if not secondary:
        secondary = [c for c in get_role_spec(primary).collaborators if c != primary][:1]

    blind_preset, blind_signals = _choose_blind_preset(
        primary, text, low, view, explicit_blind_preset, risk_flags, valid_presets,
    )
    signals.extend(blind_signals)

    subject_domain = _infer_subject_domain(primary, text, low, view, profile)
    reason_plain = _build_plain_reason(primary, risk_flags, blind_preset, needs_clarification, view)

    return RouteDecision(
        primary_role=primary,
        primary_role_label=ROLE_LABELS[primary],
        confidence=confidence,
        secondary_roles=secondary,
        recommended_blind_preset=blind_preset,
        recommended_subject_domain=subject_domain,
        matched_signals=signals[:16],
        reason_plain=reason_plain,
        needs_clarification=needs_clarification,
        clarification_question=clarification_question,
        risk_flags=risk_flags,
        score_breakdown={r: round(scores[r], 2) for r in role_order if scores[r] > 0},
    )


def create_router_eval_api():
    """创建独立可挂载 FastAPI APIRouter（不改 backend/main.py，PR #7 合入后一行即可挂载）。"""
    from fastapi import APIRouter, Body, HTTPException

    router = APIRouter(tags=["agent-intent-router"])

    @router.post("/api/agent/route")
    def api_route_intent(payload: dict[str, Any] = Body(default={})):
        if not isinstance(payload, dict):
            raise HTTPException(status_code=400, detail="payload must be a JSON object")
        query = payload.get("query", "")
        if query is not None and not isinstance(query, str):
            raise HTTPException(status_code=400, detail="query must be a string")
        current_view = payload.get("current_view")
        if current_view is not None and not isinstance(current_view, str):
            raise HTTPException(status_code=400, detail="current_view must be a string")
        exam_profile = payload.get("exam_profile")
        if exam_profile is not None and not isinstance(exam_profile, dict):
            raise HTTPException(status_code=400, detail="exam_profile must be an object")
        explicit_blind_preset = payload.get("explicit_blind_preset")
        if explicit_blind_preset is not None and not isinstance(explicit_blind_preset, str):
            raise HTTPException(status_code=400, detail="explicit_blind_preset must be a string")

        decision = route_intent(
            query or "",
            current_view=current_view,
            exam_profile=exam_profile,
            explicit_blind_preset=explicit_blind_preset,
        )
        return {"ok": True, **decision.to_dict()}

    @router.get("/api/agent/route/roles")
    def api_route_roles():
        return {
            "ok": True,
            "total": len(ROLE_SPECS),
            "roles": [
                {
                    "role_id": spec.role_id,
                    "label": spec.label,
                    "mission": spec.mission,
                    "default_blind_preset": spec.default_blind_preset,
                    "collaborators": list(spec.collaborators),
                }
                for spec in ROLE_SPECS.values()
            ],
        }

    return router
