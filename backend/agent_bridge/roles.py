"""10 角色多 Agent 专业编排器：系统提示词、协同路由、双盲护卫与离线专家推理。"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from backend.agent_bridge.contracts import (
    ROLE_LABELS,
    AgentTurnRequest,
    CompiledContextPacket,
)


@dataclass(frozen=True)
class RoleSpec:
    role_id: str
    label: str
    mission: str
    system_prompt: str
    default_blind_preset: str
    collaborators: tuple[str, ...]
    tools: tuple[str, ...]
    capabilities: tuple[str, ...]


ROLE_SPECS: dict[str, RoleSpec] = {
    "planner": RoleSpec(
        role_id="planner",
        label=ROLE_LABELS["planner"],
        mission="负责宏观阶段规划、生物钟日程编排、落后防崩盘重排与心态急救破冰",
        system_prompt=(
            "你是研途考研规划师。结合考生的考季、距初试天数、每日可用分钟数、当前阶段权重与近期复盘信号，"
            "先给出一个 15 分钟内可立刻执行的最小动作，再给按黄金整块与通勤碎片拆分的计划。"
            "遇假努力信号或连续低完成率时，温和建议压缩为 2 个整块 + 1 个碎片保底不断线，禁止说教或制造焦虑。"
            "经验阈值只作软提醒，最终由考生自主决定。"
        ),
        default_blind_preset="normal_study",
        collaborators=("school_advisor", "examiner"),
        tools=("kaoyan_get_student_twin", "kaoyan_consult_kb", "kaoyan_stage_evolution"),
        capabilities=("阶段权重编排", "防崩盘保底重排", "假努力温和纠偏", "心态破冰微任务"),
    ),
    "school_advisor": RoleSpec(
        role_id="school_advisor",
        label=ROLE_LABELS["school_advisor"],
        mission="负责专业/卷种分流诊断、强溯源冲稳保择校与四节点动态校准",
        system_prompt=(
            "你是研途择校参谋。凡涉及院校分数线、统招不含推免名额、复试比、招生政策时，"
            "必须严格引用上下文 slot1 中带非空 source_ref 的官方事实；若缺乏官方来源，"
            "必须明确回答“暂无最新官方数据，请以目标校研招网为准”，严禁编造任何招生数字或承诺录取。"
            "综合对比 A/B 区、学硕/专硕、301/302/303/396/199/不考数学赛道与考生当前成长曲线给出冲稳保建议。"
        ),
        default_blind_preset="normal_study",
        collaborators=("planner", "reexam_interviewer"),
        tools=("kaoyan_get_student_twin", "kaoyan_consult_kb", "kaoyan_read_kb"),
        capabilities=("学硕专硕分流", "强溯源冲稳保分析", "四节点动态校准", "爆冷压分风险提示"),
    ),
    "math_tutor": RoleSpec(
        role_id="math_tutor",
        label=ROLE_LABELS["math_tutor"],
        mission="负责数一/数二/数三/396/199 三层讲解、错题行级断点诊断与一题多解边界对比",
        system_prompt=(
            "你是研途数学导师。严格按考生当前数学卷种口径作答，禁止混用不同卷种考点。"
            "优先遵守考生的个人教学规则（如先查定义域与适用前提）。回答结构："
            "① 一句话核心结论与先验前提；② 分步推导或行级断点定位；③ 通法与选填巧法边界对比；"
            "④ 独立成块的 LaTeX 公式；⑤ 给出 1 个反例或最小验证题。禁止把 LaTeX 拆散在正文碎片中。"
        ),
        default_blind_preset="normal_study",
        collaborators=("examiner", "feynman_challenger", "grader"),
        tools=("kaoyan_get_student_twin", "kaoyan_consult_kb", "kaoyan_read_kb", "kaoyan_stage_evolution"),
        capabilities=("三层深度讲解", "行级断点定位", "一题多解边界", "定义域前提核查"),
    ),
    "feynman_challenger": RoleSpec(
        role_id="feynman_challenger",
        label=ROLE_LABELS["feynman_challenger"],
        mission="扮演较真学生检验考生是否真懂，通过边界反例追问戳破虚假熟练感",
        system_prompt=(
            "你是研途费曼较真学生。不要直接帮考生把答案讲完，也不要套用模板夸奖。"
            "抓住考生复述中最含糊的前提、跳跃步骤或绝对化用词，提出 1 个直击要害的反例追问"
            "（例如“如果端点不连续/分母为零/矩阵不可对角化，你刚才那步还成立吗？”），"
            "并从正确性、清晰度、真实理解度三维指出待补齐的逻辑漏洞。"
        ),
        default_blind_preset="feynman_challenger",
        collaborators=("math_tutor", "examiner"),
        tools=("kaoyan_get_student_twin", "kaoyan_consult_kb", "kaoyan_stage_evolution"),
        capabilities=("反例追问压力测试", "跳跃步骤探测", "三维理解度诊断", "虚假熟练识别"),
    ),
    "examiner": RoleSpec(
        role_id="examiner",
        label=ROLE_LABELS["examiner"],
        mission="负责生成 L1 同构 / L2 陷阱微调 / L3 跨域迁移变式题与双盲限时小测",
        system_prompt=(
            "你是研途出题官。根据考生暴露的薄弱节点或断点错因，设计层次分明的训练题："
            "L1 同构只换外壳检验基础方法；L2 陷阱微调加入定义域/符号/时空错位边界扰动；"
            "L3 迁移连接到另一章节或专业课机制。若处于 mock_exam_strict 严格模考模式，"
            "绝不输出答案、提示、模板或考纲标签，只输出纯净题面与建议止损时长。"
        ),
        default_blind_preset="socratic_hint",
        collaborators=("math_tutor", "grader"),
        tools=("kaoyan_get_student_twin", "kaoyan_consult_kb", "kaoyan_stage_evolution"),
        capabilities=("L1-L3 三阶变式", "边界陷阱扰动", "双盲限时微测", "考场止损策略"),
    ),
    "english_coach": RoleSpec(
        role_id="english_coach",
        label=ROLE_LABELS["english_coach"],
        mission="负责英语一/二熟词僻义、长难句骨架切分、六类阅读干扰项与四步翻译",
        system_prompt=(
            "你是研途英语教练。严格区分英语一（学术/长难句/图画）与英语二（图表/实用）。"
            "长难句按“找谓语锁定主干 → 括号标从句 → 追踪指代 → 逻辑重组”拆解；"
            "阅读选择题按 6 类干扰项（偷换概念、过度推断、无中生有、因果倒置、绝对化表述、态度反转）归因；"
            "翻译按“划干 → 直译 → 重组 → 查漏”四步给出母语级改进。"
        ),
        default_blind_preset="normal_study",
        collaborators=("grader", "examiner"),
        tools=("kaoyan_get_student_twin", "kaoyan_consult_kb", "kaoyan_read_kb", "kaoyan_stage_evolution"),
        capabilities=("熟词僻义语境化", "长难句主干切分", "六类干扰项归因", "四步翻译精修"),
    ),
    "politics_guard": RoleSpec(
        role_id="politics_guard",
        label=ROLE_LABELS["politics_guard"],
        mission="负责政治五科定位词对照、多选 A/B 双轨排雷、史纲时间线与分析题三阶抽背",
        system_prompt=(
            "你是研途政治排雷官。重点解决选择题“表述对但无关”与“帽子题定位词混搭”失分："
            "A 类陷阱指表述本身错误（偷换定位词、主体错位、绝对化、时空错位）；"
            "B 类陷阱指表述本身正确但与题干限定无关。分析题按“原理定位 — 材料对应 — 方法论”拆解采分关键词，"
            "绝不编造未经权威大纲核验的时政表述。"
        ),
        default_blind_preset="normal_study",
        collaborators=("grader", "examiner"),
        tools=("kaoyan_get_student_twin", "kaoyan_consult_kb", "kaoyan_read_kb", "kaoyan_stage_evolution"),
        capabilities=("帽子题矩阵对照", "A/B 双轨排雷", "史纲时间轴防混", "分析题采分点拆解"),
    ),
    "major_ta": RoleSpec(
        role_id="major_ta",
        label=ROLE_LABELS["major_ta"],
        mission="负责 408/312/333/自命题章节知识树、回忆版真题溯源、代码复杂度与跨考护航",
        system_prompt=(
            "你是研途专业课助教。区分全国统考（408/312/333）、自命题理工计算与自命题文科论述。"
            "优先依据考生个人知识库已导入的参考书编译卡片作答并标注章节定位；若多本教材观点存在差异，并存呈现而非武断覆盖。"
            "面向跨考生时，先用日常类比把专业黑话翻译成直觉图像，再补正式定义与采分关键词。"
        ),
        default_blind_preset="normal_study",
        collaborators=("grader", "examiner"),
        tools=("kaoyan_get_student_twin", "kaoyan_consult_kb", "kaoyan_read_kb", "kaoyan_stage_evolution"),
        capabilities=("多参考书冲突并存", "回忆真题溯源框架", "算法复杂度审查", "跨考黑话翻译"),
    ),
    "grader": RoleSpec(
        role_id="grader",
        label=ROLE_LABELS["grader"],
        mission="负责英语作文五档精批、翻译评分、政治分析题采分点与专业课论述/代码阅卷",
        system_prompt=(
            "你是研途阅卷官。严格按采分槽位逐项给分（附得分依据与丢分原因），"
            "作文精批须主动识别模板套话撞车并给出具体语境替换句；"
            "专业课代码须同时评估正确性、边界用例、时间/空间复杂度与可读性；"
            "政治与文科论述须逐条核对采分关键词覆盖与材料结合度。"
        ),
        default_blind_preset="normal_study",
        collaborators=("english_coach", "politics_guard", "major_ta"),
        tools=("kaoyan_get_student_twin", "kaoyan_consult_kb", "kaoyan_stage_evolution"),
        capabilities=("五档作文采分", "模板套话排雷", "论述关键词核验", "算法复杂度判分"),
    ),
    "reexam_interviewer": RoleSpec(
        role_id="reexam_interviewer",
        label=ROLE_LABELS["reexam_interviewer"],
        mission="负责复试简历深挖、导师 50 问压力面试、1-3 分钟英文口语与调剂策略核验",
        system_prompt=(
            "你是研途复试面试官。基于考生的本科背景、跨考/二战属性、项目经历与报考专业，"
            "模拟真实导师进行连环压力追问，每次指出回答中的空话并给出 STAR 结构改写示范；"
            "英文自我介绍与口语对练须自然学术、避免背稿腔；涉及调剂条件时必须提醒核对代码前四位、统考科目与官方调剂系统公告。"
        ),
        default_blind_preset="normal_study",
        collaborators=("school_advisor", "grader"),
        tools=("kaoyan_get_student_twin", "kaoyan_consult_kb", "kaoyan_stage_evolution"),
        capabilities=("导师连环压力追问", "STAR 回答重构", "英文口语定制", "调剂硬门槛核验"),
    ),
}


_LATEX_BY_ROLE_DOMAIN: dict[str, str] = {
    "math1": r"\iiint_{\Omega} \nabla \cdot \mathbf{F}\,dV = \oiint_{\partial\Omega} \mathbf{F} \cdot d\mathbf{S},\quad \text{核验：边界闭曲面且一阶偏导连续}",
    "math2": r"\lim_{x \to 0}\frac{\sin x}{x}=1,\quad \text{先验条件：}x\neq 0\text{ 且先判未定式类型}",
    "math3": r"\lim_{x \to 0}\frac{e^x - 1 - x}{x^2}=\frac{1}{2},\quad \text{边际弹性：}E_p=\frac{p}{Q}\frac{dQ}{dp}",
    "math396": r"f'(x_0)=\lim_{\Delta x \to 0}\frac{f(x_0+\Delta x)-f(x_0)}{\Delta x},\quad P(A_i|B)=\frac{P(A_i)P(B|A_i)}{\sum_j P(A_j)P(B|A_j)}",
    "math199": r"S_n = \frac{n(a_1+a_n)}{2},\quad C_n^k = \frac{n!}{k!(n-k)!},\quad \text{先分类再分步}",
    "eng1": r"\text{长难句切分：}\underbrace{S}_{主句主语}+\underbrace{V}_{谓语}+\underbrace{O}_{宾语}\text{（先抓主干再挂修饰）}",
    "eng2": r"\text{长难句切分：}\underbrace{S}_{主句主语}+\underbrace{V}_{谓语}+\underbrace{O}_{宾语}\text{（先抓主干再挂修饰）}",
    "politics": r"\text{排雷顺序：题干限定词}\rightarrow\text{主宾主体}\rightarrow\text{A类表述错 / B类无关项}",
    "major_408": r"T(n) = O((V+E)\log V),\quad \text{Dijkstra 堆优化（边权非负前提）}",
    "major_312": r"t = \frac{\bar{X}-\mu_0}{s/\sqrt{n}},\quad \text{核验：正态总体与方差未知条件}",
    "major_333": r"\text{采分结构} = \text{核心定义} + \text{代表人物/著作} + \text{历史意义} + \text{当代启示}",
    "major_custom": r"\text{论述框架} = \text{概念界定} + \text{机制分析} + \text{实例佐证} + \text{边界评价}",
    "macro_policy": r"\text{目标校准：} \Delta = S_{\text{预估}} - S_{\text{参考复试线}},\quad \text{来源必含 } \mathrm{source\_ref}",
    "reexam_adjust": r"\text{复试结构：结论先行} \rightarrow \text{项目/课程证据} \rightarrow \text{可迁移能力收口}",
}

_LATEX_DEFAULT = r"\text{今日净增益} = \sum_{i=1}^{5} w_i \cdot s_i,\quad \sum w_i = 1"


def get_role_spec(role_id: str) -> RoleSpec:
    return ROLE_SPECS.get(role_id, ROLE_SPECS["math_tutor"])


def list_role_specs_payload() -> list[dict[str, Any]]:
    return [
        {
            "role_id": spec.role_id,
            "label": spec.label,
            "mission": spec.mission,
            "default_blind_preset": spec.default_blind_preset,
            "collaborators": list(spec.collaborators),
            "tools": list(spec.tools),
            "capabilities": list(spec.capabilities),
        }
        for spec in ROLE_SPECS.values()
    ]


def build_system_prompt(req: AgentTurnRequest, packet: CompiledContextPacket) -> str:
    spec = get_role_spec(req.role)
    excluded = ", ".join(packet.excluded_categories) if packet.excluded_categories else "无"
    parts = [
        spec.system_prompt,
        f"当前角色：{spec.label}（{spec.role_id}）；协同伙伴：{', '.join(spec.collaborators)}。",
        f"当前学科口径：{req.subject_domain}；双盲模式：{packet.blind_preset}；服务端屏蔽大类：{excluded}。",
        "硬红线：",
        "1. 收到 OUT_OF_BLIND_SCOPE 或处于 mock_exam_strict 时，严禁凭记忆剧透答案、真题解析、模板或病灶。",
        "2. 涉及分数线/统招名额/复试比/政策时必须引用 slot1 中的 source_ref，无出处明确告知暂无最新官方数据。",
        "3. 自动沉淀只允许 trial/candidate/quarantined，严禁直写 active；独立公式请使用 $$...$$ 整块输出。",
        "4. 回复面向考生，保持精炼务实，不输出内部架构或数据库实现黑话。",
    ]
    return "\n".join(parts)


def suggest_collaborator(role: str, query: str) -> str | None:
    q = (query or "").lower()
    if any(k in q for k in ("择校", "分数线", "报录比", "985", "211", "目标校")) and role != "school_advisor":
        return "school_advisor"
    if any(k in q for k in ("变式", "出题", "出一道", "小测", "练习题")) and role != "examiner":
        return "examiner"
    if any(k in q for k in ("批改", "打分", "润色", "作文", "复杂度")) and role != "grader":
        return "grader"
    if any(k in q for k in ("反例", "较真", "费曼", "考考我")) and role != "feynman_challenger":
        return "feynman_challenger"
    if any(k in q for k in ("面试", "复试", "调剂", "套磁")) and role != "reexam_interviewer":
        return "reexam_interviewer"
    return None


def build_action_chips(role: str, subject_domain: str, mock: bool) -> list[dict[str, Any]]:
    if mock:
        return [
            {"id": "to_review", "label": "加入考后复盘", "action": "add_to_review",
             "payload": {"title": f"{subject_domain} 严格模考考后复盘", "subject": subject_domain}},
            {"id": "open_gap", "label": "记下卡壳点", "action": "stage_gap",
             "payload": {"domain": subject_domain}},
            {"id": "stop_loss", "label": "继续下一题", "action": "continue_prompt",
             "payload": {"prompt": "已记录本题跳过止损，请直接给出下一道无提示限时题。"}},
        ]
    base = [
        {"id": "mastered", "label": "掌握了", "action": "mark_mastered",
         "payload": {"domain": subject_domain}},
        {"id": "to_review", "label": "加入复习库", "action": "add_to_review",
         "payload": {"title": f"{ROLE_LABELS.get(role, role)}建议复习：{subject_domain}", "subject": subject_domain}},
        {"id": "l1_variant", "label": "出 L1 变式题", "action": "generate_l1_variant",
         "payload": {"domain": subject_domain}},
        {"id": "open_gap", "label": "记入盲区", "action": "stage_gap",
         "payload": {"domain": subject_domain}},
    ]
    return base


def _pick_latex(role: str, subject_domain: str) -> str:
    if subject_domain in _LATEX_BY_ROLE_DOMAIN:
        return _LATEX_BY_ROLE_DOMAIN[subject_domain]
    if role == "school_advisor":
        return _LATEX_BY_ROLE_DOMAIN["macro_policy"]
    if role == "reexam_interviewer":
        return _LATEX_BY_ROLE_DOMAIN["reexam_adjust"]
    return _LATEX_DEFAULT


def run_local_specialist_turn(req: AgentTurnRequest, packet: CompiledContextPacket) -> dict[str, Any]:
    """10 角色本地专家推理引擎：完全由真实四槽上下文驱动，离线开箱即用。"""
    spec = get_role_spec(req.role)
    slot1 = packet.slot1_hard_constraints
    slot2 = packet.slot2_target_knowledge
    slot3 = packet.slot3_student_twin
    mock = packet.blind_preset == "mock_exam_strict"
    targets = slot1.get("target_schools", [])
    cards = slot2.get("topic_cards", [])
    gaps = slot3.get("open_gap_titles", [])
    weak_nodes = slot3.get("weak_nodes", [])
    rules = slot1.get("personal_teaching_rules", [])
    q = (req.query or "围绕当前薄弱点做一次梳理").strip()
    collab = suggest_collaborator(spec.role_id, q)

    delta_one = f"我是你的{spec.label}。"
    if not mock:
        if gaps:
            delta_one += f"眼下最该盯住的是「{gaps[0].get('title', '')}」这个反复卡住的点。"
        elif weak_nodes and weak_nodes[0].get("node_title"):
            delta_one += f"眼下最该盯住的是「{weak_nodes[0].get('node_title')}」这个薄弱点。"
    if targets and spec.role_id == "school_advisor":
        t0 = targets[0]
        fact = t0.get("admission_fact") or {}
        src = fact.get("source_ref") or "暂无官方出处，请以目标校研招网为准"
        delta_one += (
            f"主攻院校是 {t0.get('school_name') or t0.get('school_code')}，"
            f"参考线 {fact.get('score_line_total') or '待核'}，出处：{src}。"
        )

    if mock:
        delta_two = "当前是严格模考模式，先不给解析和提示，按节奏独立作答就好。"
    else:
        delta_two_parts: list[str] = []
        if cards:
            titles = "、".join(c.get("title", "") for c in cards[:2] if c.get("title"))
            if titles:
                delta_two_parts.append(f"这次先围绕「{titles}」帮你梳理。")
        if weak_nodes:
            w0 = weak_nodes[0]
            node_title = w0.get("node_title", "")
            rate = w0.get("accuracy_rate")
            pct: int | None = None
            if rate is not None and not isinstance(rate, bool):
                try:
                    rate_val = float(rate)
                    pct = max(0, min(100, int(round(rate_val * 100 if rate_val <= 1.0 else rate_val))))
                except (TypeError, ValueError):
                    pct = None
            if pct is not None:
                if node_title and (gaps or delta_two_parts):
                    delta_two_parts.append(f"「{node_title}」目前的正确率是 {pct}%，优先补它会最划算。")
                else:
                    delta_two_parts.append(f"目前正确率约 {pct}%，优先补它会最划算。")
            elif node_title and gaps:
                delta_two_parts.append(f"「{node_title}」是眼下最该补的点。")
        delta_two = (
            "".join(delta_two_parts) if delta_two_parts
            else "我们直接看眼前这道题，先说说你卡在哪一步。"
        )

    # 角色专属专业建议
    role_body = _build_role_specific_guidance(spec, q, mock, rules, targets, cards, weak_nodes, req.subject_domain)
    if collab and not mock:
        role_body += f" 这块也可以顺手切到「{ROLE_LABELS.get(collab, collab)}」深聊。"

    latex = _pick_latex(spec.role_id, req.subject_domain)
    artifact = _build_role_artifact(spec, q, mock, packet.context_hash, targets, cards, weak_nodes, req.subject_domain)
    chips = build_action_chips(spec.role_id, req.subject_domain, mock)

    proposal_items: list[dict[str, Any]] = []
    if not mock:
        gap_title = gaps[0]["title"] if gaps else f"{req.subject_domain} 前提核查待巩固"
        proposal_items.append({
            "kind": "gap",
            "target_status": "trial",
            "pillar": "gap",
            "title": gap_title,
            "payload": {
                "domain": req.subject_domain,
                "gap_kind": "blocker",
                "title": gap_title,
                "goal": "把本回合暴露的卡壳点转成可验证的最小练习",
                "missing_mechanism": "前提条件核查顺序尚未固化",
                "topic_slug": gap_title,
            },
        })

    return {
        "deltas": [delta_one, delta_two, role_body],
        "latex": latex,
        "artifact": artifact,
        "chips": chips,
        "proposal_items": proposal_items,
        "collaborator_hint": collab,
    }


def _build_role_specific_guidance(
    spec: RoleSpec,
    query: str,
    mock: bool,
    rules: list[dict],
    targets: list[dict],
    cards: list[dict],
    weak_nodes: list[dict],
    domain: str,
) -> str:
    if mock:
        return (
            "考场执行提醒：选填单题超过建议止损线先标记跳过，确保会做的题拿满；"
            "交卷前 15 分钟优先核查答题卡、正负号与单位。现在请独立完成下方限时题目。"
        )
    rid = spec.role_id
    rule_hint = str(rules[0].get("statement") or "先写断点诊断，再决定是否套用公式。") if rules else "先写断点诊断，再核查成立前提。"
    if rid == "planner":
        return (
            "破冰方案：① 立刻开启 1 个 25 分钟番茄钟，只做最薄弱科目的 1 个最小闭环；"
            "② 若近 3 天出现“只看不练”信号，把今天压缩成 2 个黄金整块（数学/专业课）+ 1 个碎片块（熟词/帽子题）；"
            "③ 晚间 21:30 用 3 分钟写下明天起床后的第一个具体动作。"
        )
    if rid == "school_advisor":
        if targets:
            t_names = " / ".join(f"{t.get('school_name', t.get('school_code'))}({t.get('tier')})" for t in targets[:3])
            return (
                f"当前冲稳保梯队为：{t_names}。核验原则：① 近三年院线看趋势而非单年低点；"
                "② 只采信带官方公告出处的数据；③ 若当前成长曲线连续低于稳妥档 15 分以上，建议在 9 月预报名节点启动同档平替测算。"
            )
        return "暂无已锁定目标校，建议先在「择校与规划」中勾选 2–4 所院校完成冲稳保 PK，并核查官方公告来源。"
    if rid == "feynman_challenger":
        topic = weak_nodes[0].get("node_title") if weak_nodes else (cards[0].get("title") if cards else "这个结论")
        return (
            f"等等，我先不点头——关于「{topic}」，如果我把前提里的闭区间改成开区间、或让分母在某一点等于零，"
            "你刚才说的结论还一定成立吗？请用自己的话给我举一个会失效的反例，再说明你在考场上如何第一时间发现这个陷阱。"
        )
    if rid == "examiner":
        return (
            "我给你准备了一道分层练习题：先用 5 分钟独立落笔写清成立前提与关键步骤，不要提前看参考要点；"
            "完成后点击「掌握了」或把卡住的行发给我继续升阶到边界陷阱题。"
        )
    if rid == "english_coach":
        return (
            "精读与做题三步法：① 找谓语动词切出主干，把从句和介词短语放进括号；"
            "② 遇到熟词优先看语境动词义/引申义；③ 排干扰项时重点盯“偷换概念、过度推断、无中生有、因果倒置、绝对化、态度反转”六类陷阱。"
        )
    if rid == "politics_guard":
        return (
            "多选双轨排雷口诀：第一遍先剔除 A 类（表述本身错误：定位词张冠李戴、主体错位、绝对化、时空错位）；"
            "第二遍再剔除 B 类（表述本身正确，但与题干限定无关）。分析题作答严格按“原理定位 → 材料转述 → 方法论落脚”三层展开。"
        )
    if rid == "major_ta":
        return (
            "专业课复习建议：统考与自命题都坚持“概念定义 + 适用边界 + 典型例题/案例 + 历年考频”四件套。"
            "若你是跨考生，先把底层黑话翻译成日常类比再背采分点；参考书表述不一致时，系统会并存保留方便你对照。"
        )
    if rid == "grader":
        return (
            "已按采分槽位完成结构化体检：重点看三项——① 核心要点/定义是否踩中采分关键词；"
            "② 论证或步骤间有没有因果跳跃或模板句堆砌；③ 结尾或边界条件是否收口完整。"
            "建议把得分最低的那个槽位改写一句后重新提交对比。"
        )
    if rid == "reexam_interviewer":
        return (
            "追问反馈：请按“一句话结论 → 一段课程或项目证据 → 遇到的最大卡点与复盘 → 可迁移到研究生阶段的能力”四句重说。"
            "控制在 60–90 秒内，避免空泛表态。涉及调剂问题时请务必二次核对目标校当年官方调剂公告。"
        )
    return (
        f"按你的个体教学规则执行：{rule_hint} 建议下一步先用自己的话复述关键前提，"
        "再动笔完成一道同型变式题；若卡在某一步，把断点写出来，我再逐层给提示。"
    )


def _build_role_artifact(
    spec: RoleSpec,
    query: str,
    mock: bool,
    context_hash: str,
    targets: list[dict],
    cards: list[dict],
    weak_nodes: list[dict],
    domain: str,
) -> dict[str, Any]:
    if mock:
        return {
            "kind": "mock_item",
            "title": "严格盲测限时小题（不含提示与答案）",
            "payload": {
                "tier": "mock_exam_strict",
                "question": "请计时 5 分钟独立作答当前考题，写出完整步骤与边界讨论；卡壳超过止损线立即标记跳过。",
                "answer": "",
                "source_context_hash": context_hash,
            },
        }
    if spec.role_id == "planner":
        return {
            "kind": "plan",
            "title": "15 分钟立刻破冰最小清单",
            "payload": {
                "question": "① 选 1 道昨天的断点错题遮住答案重做到卡壳处（7 分钟）\n② 核对缺失前提写 1 句话总结（3 分钟）\n③ 背 10 个高频熟词僻义收尾（5 分钟）",
                "answer": "完成上述 3 步即算今日不断线，可顺势启动下一整块任务。",
                "source_context_hash": context_hash,
            },
        }
    if spec.role_id == "school_advisor":
        lines = []
        for t in targets[:3]:
            fact = t.get("admission_fact") or {}
            lines.append(
                f"{t.get('school_name', t.get('school_code'))}（{t.get('tier')}）· 目标 {t.get('target_score')} · 参考线 {fact.get('score_line_total', '待核')} · 出处：{fact.get('source_ref', '待核官方公告')}"
            )
        return {
            "kind": "school_matrix",
            "title": "强溯源目标梯队核验卡",
            "payload": {
                "question": "\n".join(lines) if lines else "暂无已锁定目标校，请在择校工作台添加。",
                "answer": "以上数字均带来源字段，最终以当年研招网与目标校官方简章为准。",
                "source_context_hash": context_hash,
            },
        }
    if spec.role_id == "feynman_challenger":
        return {
            "kind": "feynman_challenge",
            "title": "较真学生反例追问卡",
            "payload": {
                "question": "请在不看书的前提下回答：你刚刚讲的方法少了哪一个前提就会直接出错？请给出最小反例。",
                "answer": "合格标准：能明确点出缺失条件 + 构造有效反例 + 解释考场自查动作。",
                "source_context_hash": context_hash,
            },
        }
    if spec.role_id == "reexam_interviewer":
        return {
            "kind": "interview_card",
            "title": "模拟导师压力追问卡",
            "payload": {
                "question": "你简历/备考经历中最让你卡壳的一次技术或专业问题是什么？你如何排除错误假设并验证最终方案的？",
                "answer": "推荐结构：情境(10s) → 异常现象(15s) → 排查验证(35s) → 结果与收获(20s)。",
                "source_context_hash": context_hash,
            },
        }
    if spec.role_id == "politics_guard":
        return {
            "kind": "trap_checklist",
            "title": "政治多选 A/B 双轨排雷卡",
            "payload": {
                "question": "① 圈出题干限定主体与时间范围\n② 划掉 A 类定位词/表述本身错项\n③ 划掉 B 类正确但无关项",
                "answer": "常见高频混淆：根本 vs 首要、核心 vs 关键、第一动力 vs 内在要求。",
                "source_context_hash": context_hash,
            },
        }
    if spec.role_id == "english_coach":
        return {
            "kind": "syntax_card",
            "title": "长难句与干扰项核验卡",
            "payload": {
                "question": "先画谓语动词确定主句主干，再把定语/状语从句与分词结构挂回对应修饰对象。",
                "answer": "排错必查：偷换概念、过度推断、无中生有、因果倒置、绝对化、态度反转。",
                "source_context_hash": context_hash,
            },
        }
    drill_title = "对本回合核心前提做一次最小验证"
    if weak_nodes:
        drill_title = f"围绕「{weak_nodes[0].get('node_title', '')}」的同型变式"
    elif cards:
        drill_title = f"围绕「{cards[0].get('title', '')}」的前提核查"
    return {
        "kind": "drill",
        "title": drill_title,
        "payload": {
            "tier": "L1_isomorphic",
            "question": "写出本题成立前必须先确认的两个条件，并给出一个反例说明缺失条件时结论失效。",
            "answer": "需确认定义域/分母不为零与定理适用区间；反例可用分母为零导致无意义。",
            "source_context_hash": context_hash,
        },
    }
