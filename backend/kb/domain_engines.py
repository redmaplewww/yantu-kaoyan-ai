"""研途十域深度交互业务引擎：题库、批改、校准、对比、模拟与防假努力识别。"""
from __future__ import annotations

import difflib
import math
import re
from datetime import date, timedelta
from typing import Any

# ===================================================================== 1. 宏观决策与扩充院校池
EXTENDED_SCHOOLS_PRESET: list[dict[str, Any]] = [
    {
        "school_code": "10247", "school_name": "同济大学", "province": "上海", "zone": "A",
        "tier_tags": ["985", "双一流", "reach"], "heat_level": 5,
        "offering": {"id": "off_10247_085404", "major_code": "085404", "major_name": "计算机技术",
                     "degree_type": "professional", "exam_subjects": ["101", "204", "302", "408"], "has_reexam_warning": 0},
        "facts": [
            (2027, 45, 368, 55, 1.3, "L1_official", "同济大学研招网 2027 硕士招生专业目录"),
            (2026, 42, 360, 52, 1.3, "L1_official", "同济大学 2026 硕士复试基本分数线公告"),
        ],
    },
    {
        "school_code": "10487", "school_name": "华中科技大学", "province": "湖北", "zone": "A",
        "tier_tags": ["985", "双一流", "match"], "heat_level": 4,
        "offering": {"id": "off_10487_085404", "major_code": "085404", "major_name": "计算机技术",
                     "degree_type": "professional", "exam_subjects": ["101", "204", "302", "408"], "has_reexam_warning": 0},
        "facts": [
            (2027, 58, 355, 50, 1.4, "L1_official", "华中科技大学研招网 2027 招生简章与目录"),
            (2026, 54, 348, 50, 1.3, "L1_official", "华中科技大学 2026 复试分数线公告"),
        ],
    },
    {
        "school_code": "10294", "school_name": "河海大学", "province": "江苏", "zone": "A",
        "tier_tags": ["211", "双一流", "match"], "heat_level": 3,
        "offering": {"id": "off_10294_085404", "major_code": "085404", "major_name": "计算机技术",
                     "degree_type": "professional", "exam_subjects": ["101", "204", "302", "408"], "has_reexam_warning": 0},
        "facts": [
            (2027, 48, 332, 48, 1.2, "L1_official", "河海大学研招网 2027 硕士招生专业目录"),
            (2026, 44, 325, 46, 1.2, "L2_public_stats", "河海大学 2026 计算机复试公开统计"),
        ],
    },
    {
        "school_code": "10698", "school_name": "西安交通大学", "province": "陕西", "zone": "A",
        "tier_tags": ["985", "双一流", "reach"], "heat_level": 4,
        "offering": {"id": "off_10698_085404", "major_code": "085404", "major_name": "计算机技术",
                     "degree_type": "professional", "exam_subjects": ["101", "201", "301", "408"], "has_reexam_warning": 0},
        "facts": [
            (2027, 40, 362, 55, 1.3, "L1_official", "西安交通大学研招网 2027 招生目录"),
            (2026, 38, 355, 55, 1.3, "L1_official", "西安交通大学 2026 复试分数线公告"),
        ],
    },
    {
        "school_code": "10759", "school_name": "石河子大学", "province": "新疆", "zone": "B",
        "tier_tags": ["211", "双一流", "safe"], "heat_level": 2,
        "offering": {"id": "off_10759_085404", "major_code": "085404", "major_name": "计算机技术",
                     "degree_type": "professional", "exam_subjects": ["101", "204", "302", "408"], "has_reexam_warning": 0},
        "facts": [
            (2027, 42, 295, 42, 1.2, "L1_official", "石河子大学研招网 2027 招生目录与B区线说明"),
            (2026, 39, 288, 40, 1.2, "L2_public_stats", "石河子大学 2026 复试录取统计"),
        ],
    },
    {
        "school_code": "10533", "school_name": "中南大学", "province": "湖南", "zone": "A",
        "tier_tags": ["985", "双一流", "match"], "heat_level": 4,
        "offering": {"id": "off_10533_025100", "major_code": "025100", "major_name": "金融专硕",
                     "degree_type": "professional", "exam_subjects": ["101", "204", "396", "431"], "has_reexam_warning": 0},
        "facts": [
            (2027, 36, 378, 55, 1.3, "L1_official", "中南大学研招网 2027 经济类招生专业目录"),
            (2026, 34, 370, 52, 1.3, "L1_official", "中南大学 2026 金融复试基本线"),
        ],
    },
]

DEMO_SYLLABUS_2026 = (
    "函数、极限、连续：理解函数概念，掌握等价无穷小替换。\n"
    "一元函数微分学：掌握洛必达法则与罗尔中值定理。\n"
    "一元函数积分学：掌握换元积分与分部积分法。\n"
    "多元函数微积分学：掌握二重积分直角与极坐标计算。\n"
    "常微分方程：会解可分离变量与二阶常系数齐次方程。"
)
DEMO_SYLLABUS_2027 = (
    "函数、极限、连续：理解函数概念，掌握等价无穷小替换及泰勒高阶展开误差估计。\n"
    "一元函数微分学：掌握洛必达法则、罗尔与柯西中值定理及辅助函数构造。\n"
    "一元函数积分学：掌握换元积分、分部积分法与反常积分敛散性比较判别。\n"
    "多元函数微积分学：掌握二重积分直角与极坐标定限及交换积分次序。\n"
    "常微分方程：会解可分离变量、一阶线性与二阶常系数非齐次方程。"
)


def diagnose_major_direction(payload: dict[str, Any]) -> dict[str, Any]:
    goal = str(payload.get("goal") or "employment").lower()  # employment | phd | both
    math_comfort = int(payload.get("math_comfort") or 3)  # 1..5
    interest = str(payload.get("interest") or "engineering").lower()  # engineering | econ | mgmt | humanities
    cross_exam = bool(payload.get("is_cross_exam", False))

    if goal == "phd":
        degree_rec = "academic"
        degree_label = "学硕优先"
        degree_reason = "有读博/科研规划，学硕直博通道更顺畅且基础理论训练更扎实。"
    elif goal == "employment":
        degree_rec = "professional"
        degree_label = "专硕优先"
        degree_reason = "就业导向优先专硕，通常实习窗口更充裕，初试英语二/数学二难度更均衡。"
    else:
        degree_rec = "professional"
        degree_label = "专硕/学硕双评估"
        degree_reason = "兼顾就业与深造可优先对比目标校学硕与专硕复试比及奖助差异。"

    if interest == "humanities" or (math_comfort <= 1 and interest != "engineering"):
        math_rec, eng_rec, math_label = "none", "eng1", "不考数学（两门专业课）"
    elif interest == "mgmt" and math_comfort <= 3:
        math_rec, eng_rec, math_label = "math199", "eng2", "199 管理类联考"
    elif interest == "econ" and math_comfort <= 3:
        math_rec, eng_rec, math_label = "math396", "eng2", "396 经济类联考"
    elif interest == "econ":
        math_rec, eng_rec, math_label = "math3", "eng1", "数学三（303）"
    elif degree_rec == "academic":
        math_rec, eng_rec, math_label = "math1", "eng1", "数学一（301）"
    else:
        math_rec, eng_rec, math_label = "math2", "eng2", "数学二（302）"

    cross_risk = "中等（建议预留 2–4 周先修补课）" if cross_exam else "低（本专业直考）"
    return {
        "degree_type": degree_rec,
        "degree_label": degree_label,
        "degree_reason": degree_reason,
        "recommended_math_type": math_rec,
        "recommended_math_label": math_label,
        "recommended_eng_type": eng_rec,
        "cross_exam_risk": cross_risk,
        "action_plan": [
            f"在个人资料中将卷种切换为「{math_label}」与「{'英语一' if eng_rec == 'eng1' else '英语二'}」。",
            "在择校漏斗筛选 2–4 所冲/稳/保院校，务必逐一核对官方招生专业目录的统考代码。",
            "若跨考，先前往「专业课工坊 → 跨考生护航」完成先修补课清单。",
        ],
    }


def compute_syllabus_diff(old_text: str, new_text: str) -> dict[str, Any]:
    old_lines = [ln.strip() for ln in (old_text or DEMO_SYLLABUS_2026).splitlines() if ln.strip()]
    new_lines = [ln.strip() for ln in (new_text or DEMO_SYLLABUS_2027).splitlines() if ln.strip()]
    matcher = difflib.SequenceMatcher(None, old_lines, new_lines)
    changes: list[dict[str, str]] = []
    added = removed = modified = 0
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for ln in old_lines[i1:i2]:
                changes.append({"kind": "same", "old": ln, "new": ln})
        elif tag == "insert":
            for ln in new_lines[j1:j2]:
                added += 1
                changes.append({"kind": "added", "old": "", "new": ln})
        elif tag == "delete":
            for ln in old_lines[i1:i2]:
                removed += 1
                changes.append({"kind": "removed", "old": ln, "new": ""})
        elif tag == "replace":
            span = max(i2 - i1, j2 - j1)
            for k in range(span):
                o = old_lines[i1 + k] if i1 + k < i2 else ""
                n = new_lines[j1 + k] if j1 + k < j2 else ""
                modified += 1
                changes.append({"kind": "modified", "old": o, "new": n})
    return {
        "summary": {"added": added, "removed": removed, "modified": modified},
        "changes": changes,
    }


# ===================================================================== 2. 数学计算力热身与讲解库
CALC_WARMUP_BANK: list[dict[str, Any]] = [
    {"id": "cw_1", "math_types": ["math1", "math2", "math3", "math396"], "prompt": "求 ∫ x·e^x dx 的一个原函数（写标准形式即可）",
     "latex": r"\int x e^x\,dx", "answer": "(x-1)e^x", "accept": ["(x-1)e^x", "xe^x-e^x", "e^x(x-1)"],
     "hint": "分部积分：u=x, dv=e^x dx。"},
    {"id": "cw_2", "math_types": ["math1", "math2", "math3"], "prompt": "计算 lim(x→0) (sin 3x) / x",
     "latex": r"\lim_{x\to 0}\frac{\sin 3x}{x}", "answer": "3", "accept": ["3", "3.0"],
     "hint": "等价无穷小 sin(3x) ~ 3x。"},
    {"id": "cw_3", "math_types": ["math1", "math2", "math3", "math396"], "prompt": "矩阵 A = [[2,1],[1,2]] 的两个特征值之和是多少？",
     "latex": r"\mathrm{tr}(A),\ A=\begin{pmatrix}2&1\\1&2\end{pmatrix}", "answer": "4", "accept": ["4", "4.0"],
     "hint": "特征值之和等于矩阵迹 tr(A)=2+2。"},
    {"id": "cw_4", "math_types": ["math1", "math2", "math3"], "prompt": "设 z = ln(x²+y²)，求点 (1,0) 处的 ∂z/∂x",
     "latex": r"\left.\frac{\partial}{\partial x}\ln(x^2+y^2)\right|_{(1,0)}", "answer": "2", "accept": ["2", "2.0"],
     "hint": "∂z/∂x = 2x/(x²+y²)，代入 (1,0)。"},
    {"id": "cw_5", "math_types": ["math199"], "prompt": "等差数列 a1=3, d=4，求前 5 项和 S5",
     "latex": r"S_5 = \frac{5(a_1+a_5)}{2}", "answer": "55", "accept": ["55", "55.0"],
     "hint": "a5=3+4×4=19，S5=5×(3+19)/2。"},
    {"id": "cw_6", "math_types": ["math199", "math396"], "prompt": "从 5 人中选 2 人分别担任正副班长，有多少种选法？",
     "latex": r"A_5^2 = 5 \times 4", "answer": "20", "accept": ["20"],
     "hint": "有顺序用排列 A(5,2)。"},
]

MATH_EXPLAIN_LIBRARY: dict[str, dict[str, str]] = {
    "default": {
        "latex": r"\lim_{x\to 0}\frac{e^x - 1 - x - ax^2}{x^3} = b",
        "intuitive": "泰勒展开就是用多项式去贴合曲线，低阶项没抵消干净，除以高阶 x³ 一定会趋于无穷。",
        "standard": "把 e^x 展开至 x³ 项并逐项匹配系数：由 1/2 - a = 0 得 a = 1/2，再读出 x³ 系数 b = 1/6。",
        "advanced": "遇到分母高阶幂且分子含复合函数时，优先泰勒展开到同阶而非反复洛必达，防止二阶求导算错符号。",
    },
    "math1_triple_integral": {
        "latex": r"\iiint_\Omega \nabla\cdot\mathbf{F}\,dV = \oiint_{\partial\Omega} \mathbf{F}\cdot d\mathbf{S}",
        "intuitive": "高斯公式把“边界表面流出的总量”转成“内部散度的总和”，像统计一个水箱的净漏水量。",
        "standard": "核验三前提：① Ω 为空间闭区域；② ∂Ω 取外侧；③ P,Q,R 在 Ω 上有一阶连续偏导。",
        "advanced": "若区域含奇点（如原点），需挖去小球面补面再用高斯公式，切记补面方向与外法向相反。",
    },
    "math3_series": {
        "latex": r"\sum_{n=0}^{\infty} a_n x^n,\quad R = \lim_{n\to\infty}\left|\frac{a_n}{a_{n+1}}\right|",
        "intuitive": "幂级数像多项式，但只有在收敛半径内部才不会“炸掉”，边界点必须单独试探。",
        "standard": "先用比值/根值法求收敛半径 R，再分别将 x=±R 代回常数项级数判别敛散性。",
        "advanced": "求经济学现值或和函数时，常用先导后积或先积后导配出等比级数，注意每次变换后补常数项。",
    },
    "math396_logic": {
        "latex": r"P \rightarrow Q \equiv \neg Q \rightarrow \neg P",
        "intuitive": "做逻辑题先抓“肯前必肯后、否后必否前”，遇到削弱题优先断因果或举反例。",
        "standard": "把题干论证拆为“前提 → 结论”，检查隐含假设、幸存者偏差与因果倒置。",
        "advanced": "396 综合推理先找确定条件与出现频次最高的元素，列表排除比脑想快三倍。",
    },
    "math199_comb": {
        "latex": r"C_n^k = \frac{n!}{k!(n-k)!},\quad A_n^k = C_n^k \cdot k!",
        "intuitive": "先问“选出来的人有没有区别”，有区别排顺序，没区别只打包。",
        "standard": "相邻问题用捆绑法，不相邻用插空法，相同元素分配用隔板法，最后校验是否重复计数。",
        "advanced": "遇到“至少/至多”超过 3 种情况时，优先正难则反用总数减去对立事件。",
    },
}


# ===================================================================== 3. 英语四模式词测、阅读题与精批
ENGLISH_READING_QUIZZES: dict[str, list[dict[str, Any]]] = {
    "read_1": [
        {
            "id": "rq_1_1",
            "question": "According to the passage, what reliably produces more durable memory?",
            "options": [
                {"key": "A", "text": "Repeated passive rereading of fluent notes", "distractor_type": "偷换概念"},
                {"key": "B", "text": "Active retrieval practice after closing the book", "distractor_type": ""},
                {"key": "C", "text": "Eliminating digital note-taking completely", "distractor_type": "过度推断"},
                {"key": "D", "text": "Highlighting unfamiliar words in bold colors", "distractor_type": "无中生有"},
            ],
            "answer": "B",
            "analysis": "原文 yet 之后明确提出 retrieval practice—closing the book and reconstructing the argument—reliably produces more durable memory。",
        },
        {
            "id": "rq_1_2",
            "question": "The word \"novel\" in the passage most probably means:",
            "options": [
                {"key": "A", "text": "A long fictional story", "distractor_type": "熟词常义陷阱"},
                {"key": "B", "text": "Completely harmful", "distractor_type": "态度反转"},
                {"key": "C", "text": "New or unusual", "distractor_type": ""},
                {"key": "D", "text": "Easy to forget", "distractor_type": "因果倒置"},
            ],
            "answer": "C",
            "analysis": "此处 novel 作形容词修饰 illusion，意为“新奇的、虚假的”，属于典型熟词僻义。",
        },
    ],
    "read_2": [
        {
            "id": "rq_2_1",
            "question": "What is the author's attitude toward setting stop-loss thresholds in exams?",
            "options": [
                {"key": "A", "text": "Skeptical", "distractor_type": "态度反转"},
                {"key": "B", "text": "Supportive", "distractor_type": ""},
                {"key": "C", "text": "Indifferent", "distractor_type": "态度反转"},
                {"key": "D", "text": "Critical", "distractor_type": "过度推断"},
            ],
            "answer": "B",
            "analysis": "尾句 however 强调 a strict pacing rule protects the highest-value items later in the exam，表明作者支持止损。",
        },
    ],
    "read_eng1_1": [
        {
            "id": "rq_e1_1",
            "question": "Critics cited in the passage worry that effortless automated output may:",
            "options": [
                {"key": "A", "text": "Replace all physical textbooks", "distractor_type": "无中生有"},
                {"key": "B", "text": "Weaken deep judgment", "distractor_type": ""},
                {"key": "C", "text": "Increase exam duration", "distractor_type": "无中生有"},
                {"key": "D", "text": "Guarantee original scholarship", "distractor_type": "态度反转"},
            ],
            "answer": "B",
            "analysis": "首句明确写明 compromise deep judgment，compromise 在此作“损害、削弱”。",
        },
    ],
}

ENGLISH_CLICHE_PATTERNS = [
    ("with the development of society", "改写为具体背景变化，如 as digital study tools become ubiquitous"),
    ("more and more people", "改写为具体群体，如 a growing share of undergraduates"),
    ("every coin has two sides", "删去陈词滥调，直接点出具体两面收益与代价"),
    ("in a word", "可替换为 taken together / on balance"),
    ("nowadays", "直接以具体数据或现象句开篇"),
]


def grade_subjective_text(subject: str, user_input: str, prompt_title: str = "") -> dict[str, Any]:
    """多维主观题采分精批引擎（翻译/作文/政治分析题/专业论述/代码复杂度）。"""
    text = (user_input or "").strip()
    length = len(text)
    words_en = re.findall(r"[A-Za-z]+", text)
    lower = text.lower()

    if subject == "eng_essay":
        cliche_hits = [{"phrase": p, "tip": t} for p, t in ENGLISH_CLICHE_PATTERNS if p in lower]
        connectors = sum(1 for c in ("however", "therefore", "moreover", "whereas", "consequently", "meanwhile", "specifically") if c in lower)
        content_s = min(7.0, round(2.5 + min(len(words_en), 160) / 160 * 4.2, 1))
        struct_s = min(6.0, round(2.5 + min(connectors, 3) * 0.9 + (0.6 if "\n" in text else 0), 1))
        lang_s = min(7.0, round(max(2.0, 5.8 - len(cliche_hits) * 0.8 + min(len(set(words_en)), 80) / 80 * 1.2), 1))
        total = round(content_s + struct_s + lang_s, 1)
        tier = "第五档(17-20)" if total >= 17 else ("第四档(13-16)" if total >= 13 else ("第三档(9-12)" if total >= 9 else "第二档(5-8)"))
        fb = f"预估档位：{tier}（共 {len(words_en)} 词）。"
        if cliche_hits:
            fb += " 检测到模板套话：" + "；".join(f"「{h['phrase']}」→ {h['tip']}" for h in cliche_hits) + "。"
        else:
            fb += " 未见常见撞车模板句，表达较自然。"
        if len(words_en) < 100:
            fb += " 篇幅偏短，建议补一条具体例证或对照数据。"
        return {
            "estimated_score": total,
            "tier": tier,
            "cliche_hits": cliche_hits,
            "rubric_breakdown": [
                {"point": "内容要点", "score": content_s, "max": 7, "status": "graded", "comment": f"词数 {len(words_en)}，覆盖基础要点"},
                {"point": "结构衔接", "score": struct_s, "max": 6, "status": "graded", "comment": f"命中 {connectors} 个逻辑衔接词"},
                {"point": "语言准确", "score": lang_s, "max": 7, "status": "graded", "comment": f"模板警示 {len(cliche_hits)} 处"},
            ],
            "annotated_feedback_md": fb,
        }

    if subject == "eng_trans":
        zh_chars = len(re.findall(r"[\u4e00-\u9fff]", text))
        key_hits = sum(1 for k in ("习惯", "持续", "预期", "意识", "过程", "记忆", "处理", "影响", "研究") if k in text)
        s1 = min(5.0, round(2.0 + min(key_hits, 4) * 0.7, 1))
        s2 = min(5.0, round(2.0 + min(zh_chars, 40) / 40 * 2.5, 1))
        s3 = min(5.0, round(2.2 + (1.8 if "，" in text or "。" in text else 0.6), 1))
        total = round(s1 + s2 + s3, 1)
        return {
            "estimated_score": total,
            "rubric_breakdown": [
                {"point": "词义准确", "score": s1, "max": 5, "status": "graded", "comment": f"核心关键词命中 {key_hits} 处"},
                {"point": "主干切分", "score": s2, "max": 5, "status": "graded", "comment": f"译文中文长度 {zh_chars} 字"},
                {"point": "语境通顺", "score": s3, "max": 5, "status": "graded", "comment": "检查长定语是否前置或拆句"},
            ],
            "annotated_feedback_md": "四步检查：主干是否清晰、定语从句是否符合汉语表达顺序、熟词是否按语境义翻译。",
        }

    if subject == "pol_essay":
        kw_hits = sum(1 for k in ("矛盾", "发展", "人民", "创新", "协调", "绿色", "开放", "共享", "材料", "坚持", "制度", "实践", "新质生产力") if k in text)
        s1 = min(15.0, round(6.0 + min(kw_hits, 5) * 1.6, 1))
        s2 = min(20.0, round(7.0 + min(length, 220) / 220 * 11.0, 1))
        s3 = min(15.0, round(7.0 + (4.5 if ("①" in text or "第一" in text or "\n" in text) else 1.5), 1))
        total = round(s1 + s2 + s3, 1)
        return {
            "estimated_score": total,
            "rubric_breakdown": [
                {"point": "原理定位", "score": s1, "max": 15, "status": "graded", "comment": f"采分关键词命中 {kw_hits} 个"},
                {"point": "材料结合", "score": s2, "max": 20, "status": "graded", "comment": "建议每条原理后附一句材料转述"},
                {"point": "逻辑表达", "score": s3, "max": 15, "status": "graded", "comment": "分点清晰度评估"},
            ],
            "annotated_feedback_md": "按“原理定位 → 材料对应 → 方法论落脚”检查是否缺层，避免大段堆砌无标号。",
        }

    if subject == "major_code":
        has_loop = any(k in text for k in ("for ", "while ", "def ", "int ", "void ", "return"))
        nested = text.count("for ") >= 2 or text.count("while ") >= 2
        has_complexity = ("o(" in lower) or ("复杂度" in text)
        has_edge = any(k in text for k in ("null", "none", "empty", "边界", "len(", "if not"))
        s1 = min(40.0, round(18.0 + (12.0 if has_loop else 4.0) + (6.0 if has_edge else 0), 1))
        s2 = min(30.0, round(12.0 + (14.0 if has_complexity else 3.0), 1))
        s3 = min(30.0, round(15.0 + min(length, 200) / 200 * 12.0, 1))
        total = round(s1 + s2 + s3, 1)
        est_tc = "O(n²)（检测到双层循环，核查能否用哈希/堆优化）" if nested else "O(n) 或 O((V+E)logV) 量级（视内部数据结构而定）"
        return {
            "estimated_score": total,
            "complexity_estimate": est_tc,
            "rubric_breakdown": [
                {"point": "算法正确性", "score": s1, "max": 40, "status": "graded", "comment": "已检查循环结构与边界判空"},
                {"point": "复杂度分析", "score": s2, "max": 30, "status": "graded", "comment": est_tc},
                {"point": "代码规范", "score": s3, "max": 30, "status": "graded", "comment": "建议补全关键变量注释"},
            ],
            "annotated_feedback_md": f"复杂度估算：{est_tc}。" + ("未检测到空输入/边界条件判断，建议补齐。" if not has_edge else "已包含基础边界防护。"),
        }

    # major_essay (6 维摘要归入 3 槽)
    kw = sum(1 for k in ("定义", "特征", "机制", "影响", "例子", "例如", "比较", "适用", "局限", "总结") if k in text)
    s1 = min(6.0, round(2.5 + min(kw, 4) * 0.8, 1))
    s2 = min(5.0, round(1.8 + (2.5 if ("例" in text or "如" in text) else 0.6), 1))
    s3 = min(4.0, round(2.0 + min(length, 150) / 150 * 1.8, 1))
    total = round(s1 + s2 + s3, 1)
    return {
        "estimated_score": total,
        "rubric_breakdown": [
            {"point": "采分点覆盖", "score": s1, "max": 6, "status": "graded", "comment": f"结构信号词命中 {kw} 项"},
            {"point": "举例说明", "score": s2, "max": 5, "status": "graded", "comment": "补一句典型案例可稳拿满档"},
            {"point": "语言简洁", "score": s3, "max": 4, "status": "graded", "comment": "分点作答层次核验"},
        ],
        "annotated_feedback_md": "论述建议按“概念界定 → 核心机制 → 典型案例 → 边界评价”四段展开。",
    }


def generate_stubborn_word_story(words: list[dict]) -> dict[str, Any]:
    chosen = words[:6] if words else []
    if not chosen:
        return {"words": [], "story_en": "", "story_zh": ""}
    lemmas = [str(w.get("lemma") or "") for w in chosen if w.get("lemma")]
    parts = [
        f"In the course of preparing for a demanding exam, students often **harbor** doubts when early practice fails to **yield** instant progress.",
        "Yet trying to take shortcuts can **compromise** deep understanding.",
        "Scholars who **frame** every mistake as diagnostic feedback **account** for steady breakthroughs,",
        "because checking subtle assumptions with **reserve** remains **critical** to turning stubborn terms into lasting memory.",
    ]
    extra = [f"Key target: **{lm}** ({w.get('base_meaning', '')})" for lm, w in zip(lemmas, chosen)]
    return {
        "words": lemmas,
        "story_en": " ".join(parts),
        "story_zh": "在备考攻坚的过程中，当初期练习没能立刻产生效果时，考生往往心怀怀疑。但企图走捷径会损害深度理解。把每次错题当成诊断反馈的学者，往往实现了稳定突破——因为带着审慎态度核查细微前提，是将顽固生词转化为长期记忆的关键。",
        "glossary": extra,
    }


def analyze_sentence_syntax(sentence: str) -> dict[str, Any]:
    text = (sentence or "").strip()
    if not text:
        return {"main_clause": "", "clauses": [], "pivots": [], "note": ""}
    pivots = re.findall(r"\b(however|yet|but|although|though|while|therefore|rather|whereas)\b", text, re.I)
    clause_markers = re.findall(r"\b(that|which|who|whom|whose|where|when|because|if|unless|as)\b", text, re.I)
    segments = [seg.strip() for seg in re.split(r"([,;:]|\b(?:however|yet|but|although|that|which|who)\b)", text, flags=re.I) if seg.strip()]
    return {
        "sentence": text,
        "main_clause": segments[0] if segments else text,
        "segments": segments,
        "pivots": sorted({p.lower() for p in pivots}),
        "clauses": sorted({c.lower() for c in clause_markers}),
        "note": "先看转折词后的核心立场，再剥离定语/状语从句锁定主句谓语动词。",
    }


ENGLISH_MATERIALS_CATALOG: list[dict[str, str]] = [
    {"id": "mat_vocab", "name": "单词归类", "summary": "熟词僻义、形近易混、情感态度词、高频同义替换四表合集"},
    {"id": "mat_grammar", "name": "语法专题", "summary": "定语/状语/同位语从句识别、非谓语作后置定语、倒装与虚拟"},
    {"id": "mat_reading", "name": "阅读技巧", "summary": "题干定位法、六类干扰项排雷口诀与 18 分钟单篇止损节奏"},
    {"id": "mat_writing", "name": "写作模板", "summary": "去撞车功能段骨架（现象/对比/双因/建议）与个性化替换词"},
    {"id": "mat_trans", "name": "翻译技巧", "summary": "四步翻译法：划干 → 直译 → 重组 → 查漏"},
    {"id": "mat_cloze", "name": "完形填空", "summary": "逻辑衔接词红花词与复现关系快速锁定"},
    {"id": "mat_newtype", "name": "新题型", "summary": "七选五/排序/小标题三种题型指代词与段落首尾衔接技巧"},
    {"id": "mat_full", "name": "3 小时全真套卷", "summary": "按考场 14:00–17:00 时间分配：阅读 70m + 新题型翻译 40m + 写作 50m + 检查 20m"},
]


# ===================================================================== 4. 政治多选 A/B 排雷题库与抽背
POLITICS_MCQ_BANK: list[dict[str, Any]] = [
    {
        "id": "pmcq_1", "kind": "multi", "subject": "毛中特与习思想",
        "stem": "关于新发展理念，下列说法正确的有（ ）。",
        "options": [
            {"key": "A", "text": "创新是引领发展的第一动力", "correct": True, "track": "", "note": "定位词准确。"},
            {"key": "B", "text": "协调是持续健康发展的内在要求", "correct": True, "track": "", "note": "定位词准确。"},
            {"key": "C", "text": "绿色是永续发展的必要条件", "correct": True, "track": "", "note": "定位词准确。"},
            {"key": "D", "text": "共享是国家繁荣发展的必由之路", "correct": False, "track": "A", "note": "A 类定位词错位：开放才是必由之路，共享是本质要求。"},
        ],
    },
    {
        "id": "pmcq_2", "kind": "multi", "subject": "马克思主义基本原理",
        "stem": "关于实践与认识的关系，下列选项中符合题干“实践是检验真理的唯一标准”这一论断的有（ ）。",
        "options": [
            {"key": "A", "text": "实践具有直接现实性品格", "correct": True, "track": "", "note": "正是直接现实性使实践成为唯一标准。"},
            {"key": "B", "text": "逻辑证明可以作为检验真理的补充手段", "correct": False, "track": "B", "note": "B 类表述本身正确但与“为何是唯一标准”无关，易误选。"},
            {"key": "C", "text": "实践标准的确定性与不确定性是辩证统一的", "correct": True, "track": "", "note": "直接阐明实践标准的特性。"},
            {"key": "D", "text": "大多数人同意的观点即为真理", "correct": False, "track": "A", "note": "A 类表述本身错误：真理具有客观性，不以人数决定。"},
        ],
    },
    {
        "id": "pmcq_3", "kind": "single", "subject": "中国近现代史纲要",
        "stem": "在党的历史上，事实上确立了毛泽东在党中央和红军领导地位的会议是（ ）。",
        "options": [
            {"key": "A", "text": "八七会议", "correct": False, "track": "A", "note": "八七会议确立土地革命和武装反抗国民党反动派方针。"},
            {"key": "B", "text": "遵义会议", "correct": True, "track": "", "note": "1935 年 1 月遵义会议挽救了党、红军和中国革命。"},
            {"key": "C", "text": "古田会议", "correct": False, "track": "A", "note": "古田会议确立思想建党、政治建军原则。"},
            {"key": "D", "text": "瓦窑堡会议", "correct": False, "track": "A", "note": "瓦窑堡会议确立建立抗日民族统一战线策略。"},
        ],
    },
    {
        "id": "pmcq_4", "kind": "multi", "subject": "思想道德与法治",
        "stem": "全面依法治国的基本格局包括（ ）。",
        "options": [
            {"key": "A", "text": "科学立法", "correct": True, "track": "", "note": "前提。"},
            {"key": "B", "text": "严格执法", "correct": True, "track": "", "note": "关键。"},
            {"key": "C", "text": "公正司法", "correct": True, "track": "", "note": "防线。"},
            {"key": "D", "text": "全民守法", "correct": True, "track": "", "note": "基础。"},
        ],
    },
]


def eval_politics_recitation(stage: str, topic: str, text: str) -> dict[str, Any]:
    target_keywords = ["新质生产力", "高质量发展", "创新", "协调", "绿色", "开放", "共享", "人民", "实践", "材料", "坚持"]
    if "矛盾" in topic or "马原" in topic:
        target_keywords = ["对立统一", "矛盾", "普遍性", "特殊性", "主要矛盾", "具体问题具体分析", "实践", "材料"]
    hit = [k for k in target_keywords if k in (text or "")]
    missed = [k for k in target_keywords if k not in (text or "")]
    coverage = round(len(hit) / max(1, len(target_keywords)) * 100, 1)
    level = "扎扎实实" if coverage >= 70 else ("骨架已成型" if coverage >= 40 else "建议先补关键词")
    return {
        "stage": stage,
        "topic": topic,
        "coverage_score": coverage,
        "level": level,
        "hit_keywords": hit,
        "missed_keywords": missed[:5],
        "advice": "已覆盖核心采分词，建议把未命中的词串联进一句材料转述中。" if missed else "关键词全部命中！",
    }


# ===================================================================== 5. 专业课术语闪卡与黑话翻译
MAJOR_TERM_CARDS: list[dict[str, str]] = [
    {"domain": "major_408", "term": "局部性原理（Locality）", "definition": "时间局部性与空间局部性，是 Cache 与虚拟内存命中率的理论基础。",
     "analogy": "就像把最常翻的真题集放在书桌手边，而不是每次跑去图书馆书库拿。"},
    {"domain": "major_408", "term": "死锁四个必要条件", "definition": "互斥、占有并等待、不可抢占、循环等待；破坏任一条件即可预防死锁。",
     "analogy": "四辆车在狭窄十字路口头尾相接互不倒车，只要有一辆肯退半步就解开了。"},
    {"domain": "major_408", "term": "TCP 拥塞窗口与慢开始", "definition": "拥塞窗口按指数增长直至慢开始门限，之后转为加法线性增长，丢包时重置。",
     "analogy": "开车上高速先快速提速到限速标志附近，再稳步微调，遇堵车立刻减半车速。"},
    {"domain": "major_312", "term": "最近发展区（ZPD）", "definition": "维果茨基提出：独立完成水平与在他人帮助下可完成水平之间的差距。",
     "analogy": "跳一跳够得着的果子，既不无聊也不让人绝望。"},
    {"domain": "major_333", "term": "有教无类与因材施教", "definition": "前者强调教育对象无贵贱之分，后者强调教学方法须匹配学习者差异。",
     "analogy": "大门向所有人敞开，但进来后给不同基础的同学发不同难度的练习册。"},
]

JARGON_GLOSSARY: dict[str, str] = {
    "进程": "正在运行的一份独立程序，就像厨房里一位拥有自己案板和厨具的厨师。",
    "线程": "进程里的执行流，就像同一张案板上协同切菜和翻炒的两个帮厨，共享食材。",
    "信号量": "管理共享资源的号码牌，初值代表空位数量，小于零时排队的任务先歇着。",
    "哈希表": "给每条数据发一个门牌号计算公式，查东西直接走门牌号不用从头翻书。",
    "卷积": "拿一个小窗口滑过整张图，逐块做加权总结，把局部特征抽出来。",
    "特征值": "矩阵变换里只被拉长或缩短、方向不变的那个特殊缩放倍数。",
    "等价无穷小": "在 x 趋近 0 的瞬间长得几乎一模一样的两个替身，乘除时可以互换。",
}


def translate_jargon(term: str) -> dict[str, str]:
    key = (term or "").strip()
    for k, v in JARGON_GLOSSARY.items():
        if k in key or (key and key in k):
            return {"term": key, "analogy": v, "formal_tip": f"答卷时须写回「{k}」的教材规范定义与适用条件，类比仅用于理解记忆。"}
    return {
        "term": key or "专业术语",
        "analogy": f"可以把「{key or '该概念'}」理解为：输入什么条件 → 内部按什么规则转换 → 输出什么结果，用日常事物做一次类比。",
        "formal_tip": "可唤起右侧「专业课助教」针对你的具体教材版本做通俗拆解。",
    }


# ===================================================================== 6. 双盲限时模考与复试调剂
MOCK_EXAM_PAPERS: dict[str, list[dict[str, Any]]] = {
    "math": [
        {"id": "mq_1", "kind": "choice", "title": "第 1 题（选填·建议 5 分钟）", "stem": "求 lim(x→0) (sin 2x) / x 的值。",
         "options": ["1", "2", "1/2", "0"], "answer": "2", "score": 30, "stoploss_min": 5},
        {"id": "mq_2", "kind": "choice", "title": "第 2 题（选填·建议 5 分钟）", "stem": "矩阵 [[3,1],[1,3]] 的特征值之和为？",
         "options": ["3", "4", "6", "8"], "answer": "6", "score": 30, "stoploss_min": 5},
        {"id": "mq_3", "kind": "calc", "title": "第 3 题（解答·建议 15 分钟）", "stem": "简述在 [0,1] 使用罗尔定理前必须核查哪三个前提，并给出一个反例说明缺端点连续时结论可能失效。",
         "options": [], "answer": "闭区间连续、开区间可导、端点值相等", "score": 40, "stoploss_min": 15},
    ],
    "english": [
        {"id": "eq_1", "kind": "choice", "title": "第 1 题（熟词僻义）", "stem": "In \"address the root cause\", \"address\" means:",
         "options": ["deliver a speech", "deal with", "write an envelope", "ignore"], "answer": "deal with", "score": 50, "stoploss_min": 5},
        {"id": "eq_2", "kind": "choice", "title": "第 2 题（阅读干扰项识别）", "stem": "将原文 \"may contribute to\" 改为 \"definitely causes\" 属于哪类干扰？",
         "options": ["无中生有", "绝对化表述", "态度反转", "偷换主语"], "answer": "绝对化表述", "score": 50, "stoploss_min": 5},
    ],
    "politics": [
        {"id": "pq_1", "kind": "choice", "title": "第 1 题（定位词单选）", "stem": "创新是引领发展的（ ）。",
         "options": ["第一动力", "内在要求", "必要条件", "必由之路"], "answer": "第一动力", "score": 50, "stoploss_min": 3},
        {"id": "pq_2", "kind": "choice", "title": "第 2 题（史纲单选）", "stem": "事实上确立毛泽东在党中央和红军领导地位的是（ ）。",
         "options": ["八七会议", "遵义会议", "古田会议", "瓦窑堡会议"], "answer": "遵义会议", "score": 50, "stoploss_min": 3},
    ],
    "major": [
        {"id": "jq_1", "kind": "choice", "title": "第 1 题（408 基础）", "stem": "进程互斥信号量的初值通常设为（ ）。",
         "options": ["0", "1", "-1", "资源总数"], "answer": "1", "score": 50, "stoploss_min": 4},
        {"id": "jq_2", "kind": "calc", "title": "第 2 题（简答）", "stem": "简述时间片轮转调度中时间片过大与过小的权衡影响。",
         "options": [], "answer": "过小切换开销大吞吐下降，过大退化为先来先服务响应变慢", "score": 50, "stoploss_min": 12},
    ],
}


def build_pressure_questions_50(profile: dict[str, Any]) -> list[dict[str, str]]:
    """按考生本科专业、跨考/二战属性与目标专业动态生成 50 道复试压力追问。"""
    major = str(profile.get("major_code") or "目标专业")
    undergrad = str(profile.get("undergrad_major") or "本科专业")
    is_cross = bool(profile.get("is_cross_exam"))
    is_second = str(profile.get("identity_type") or "") == "second_war"
    target_school = str((profile.get("target_schools") or [{}])[0].get("school_name") or "目标院校")

    templates = [
        ("动机与规划", f"你本科是{undergrad}，为什么选择报考{target_school}的 {major} 而不是直接就业？"),
        ("动机与规划", f"如果今年未被录取，你的下一步规划是什么？"),
        ("动机与规划", f"你了解{target_school}该方向近三年的主要研究课题吗？"),
        ("动机与规划", "研究生三年你最希望交付的成果是什么（论文/专利/开源系统）？"),
        ("动机与规划", "你平时如何阅读英文文献？最近精读过哪一篇？"),
        ("跨考/经历" if is_cross else "专业衔接",
         f"作为跨考生，你如何弥补{undergrad}与 {major} 之间的课程差距？" if is_cross else f"本科哪门课程对你报考 {major} 帮助最大？"),
        ("跨考/经历" if is_second else "抗压节奏",
         "二战期间心态最低谷的时候你是怎么走出来的？这说明了什么？" if is_second else "大学期间遇到过最棘手的一次学业或团队挫折是什么？"),
        ("项目深挖", "用 90 秒讲清你最得意的一个课程设计或科研项目：你的独立贡献占多少？"),
        ("项目深挖", "如果重新做一次那个项目，你会改掉哪一个关键设计决策？"),
        ("项目深挖", "你项目中用到的核心指标是如何测试验证的？有无对照基线？"),
    ]
    core_topics = [
        "时间复杂度与空间复杂度的工程权衡", "进程与线程的调度与资源隔离", "TCP 三次握手与四次挥手边界",
        "死锁预防与银行家算法前提", "过拟合识别与正则化直觉", "最小二乘与最大似然估计联系",
        "概率论中的贝叶斯更新思想", "数据库事务 ACID 与隔离级别", "缓存击穿、穿透与雪崩应对",
        "实验设计中的控制变量与误差来源",
    ]
    questions: list[dict[str, str]] = []
    for idx, (cat, q) in enumerate(templates, start=1):
        questions.append({"id": f"pq50_{idx:02d}", "category": cat, "question": q, "tips": "结论先行 + 具体证据 + 边界反思（60-90 秒）。"})
    for idx in range(len(questions) + 1, 51):
        topic = core_topics[(idx - 1) % len(core_topics)]
        cat = ["专业深挖", "实验与逻辑", "综合压力", "科研素养"][idx % 4]
        stem_variants = [
            f"请解释「{topic}」的适用条件，并举一个失效反例。",
            f"如果导师要求你在两周内复现与「{topic}」相关的实验，你如何排期？",
            f"「{topic}」在实际工程或研究中常见哪些误用？",
            f"请对比「{topic}」的经典方案与改进方案各自优缺点。",
        ]
        questions.append({
            "id": f"pq50_{idx:02d}",
            "category": cat,
            "question": stem_variants[idx % 4],
            "tips": "先给定义与前提，再补一个具体场景或反例，切忌空谈。",
        })
    return questions


def evaluate_mock_interview(question: str, answer: str) -> dict[str, Any]:
    txt = (answer or "").strip()
    length = len(txt)
    star_hits = sum(1 for k in ("背景", "当时", "负责", "排查", "验证", "结果", "指标", "提升", "复盘", "改进") if k in txt)
    clarity = min(96, round(52 + min(length, 220) / 220 * 38, 1))
    evidence = min(96, round(48 + min(star_hits, 5) * 9, 1))
    depth = min(96, round(50 + min(length, 180) / 180 * 30 + (8 if any(k in txt for k in ("边界", "前提", "反例", "局限")) else 0), 1))
    total = round((clarity + evidence + depth) / 3, 1)
    followup = "听起来结论比较顺，但我想再追问一句：你当时怎么排除其他可能的原因？如果数据量放大十倍，这套方案还扛得住吗？"
    return {
        "scores": {"clarity": clarity, "evidence": evidence, "depth": depth, "total": total},
        "followup_question": followup,
        "advice": "回答已包含项目证据，建议把“我的独立动作”与“验证数据”放在前 30 秒讲完。" if star_hits >= 2 else "缺少可验证结果或动作细节，建议按 STAR 结构重写一遍。",
    }


def generate_english_self_intro(profile: dict[str, Any], minutes: int = 2) -> dict[str, Any]:
    name = str(profile.get("nickname") or "Candidate")
    undergrad_school = str(profile.get("undergrad_school") or "my undergraduate university")
    undergrad_major = str(profile.get("undergrad_major") or "my major")
    major_code = str(profile.get("major_code") or "Computer Technology")
    target = str((profile.get("target_schools") or [{}])[0].get("school_name") or "your esteemed university")
    minutes = 1 if minutes <= 1 else (3 if minutes >= 3 else 2)

    p1 = f"Good morning, dear professors. My name is {name}, and I am graduating from {undergrad_school} majoring in {undergrad_major}. I am honored to have this opportunity to apply for the {major_code} program at {target}."
    p2 = f"During my undergraduate studies, I built solid foundations in core courses and completed a hands-on project where I learned to isolate root causes, verify assumptions with baseline tests, and document trade-offs clearly."
    p3 = f"If admitted, I plan to spend my first year strengthening theoretical depth and reading primary literature, then contribute to rigorous lab projects and deliver reproducible research results. Thank you for your time."

    if minutes == 1:
        script = p1 + " " + p3
    elif minutes == 2:
        script = p1 + " " + p2 + " " + p3
    else:
        p_extra = "What draws me most to your department is the close alignment between your research problems and my systematic habit of breaking down complex tasks into verifiable steps. Even when I encountered setbacks during preparation, deliberate error diagnosis helped me steadily refine both my analytical rigor and communication clarity."
        script = p1 + " " + p2 + " " + p_extra + " " + p3

    return {
        "minutes": minutes,
        "word_count": len(re.findall(r"[A-Za-z]+", script)),
        "script_en": script,
        "delivery_tips": [
            "语速控制在每分钟 110–130 词，停顿放在句号与转折处。",
            "避免把姓名和学校读成背诵腔，关键项目词放重音。",
            "可将脚本用页面上的朗读按钮按 0.8x / 1.0x 跟读三遍。",
        ],
    }


def generate_outreach_email(payload: dict[str, Any]) -> dict[str, str]:
    student = str(payload.get("student_name") or "张三").strip()
    school = str(payload.get("undergrad_school") or "本科院校").strip()
    major = str(payload.get("major_name") or "报考专业").strip()
    mentor = str(payload.get("mentor_name") or "张").strip()
    direction = str(payload.get("direction") or "您课题组关注的方向").strip()
    score = str(payload.get("score") or "总分 XXX").strip()
    project = str(payload.get("project") or "本科期间完成过相关课程设计与文献阅读").strip()

    subject = f"{student}-{school}-报考{major}-希望了解课题组招生情况"
    body = (
        f"尊敬的{mentor}老师：\n\n"
        f"您好！冒昧打扰。我是来自{school}的应届生{student}，今年一志愿报考贵院{major}，初试成绩为{score}。"
        f"此前拜读了您关于「{direction}」的相关工作，对该方向非常感兴趣。\n\n"
        f"在个人基础方面，{project}。附件中附上我的个人简历（命名：{student}-{major}-个人简历.pdf），供您审阅。"
        f"想请问老师今年是否还有硕士招生名额，以及我后续可以提前阅读哪些基础论文或资料。\n\n"
        f"感谢老师在百忙之中阅读邮件，祝您工作顺利！\n\n"
        f"此致\n敬礼！\n{student}\n手机 / 邮箱：请在发送前补全"
    )
    return {
        "subject": subject,
        "body": body,
        "attachment_name": f"{student}-{major}-个人简历.pdf",
        "send_window": "建议工作日 09:00–11:30 或 14:30–17:30 发送",
    }


def check_adjustment_eligibility(payload: dict[str, Any]) -> dict[str, Any]:
    my_code = str(payload.get("my_code") or "").strip()
    target_code = str(payload.get("target_code") or "").strip()
    my_degree = str(payload.get("my_degree") or "professional")
    target_degree = str(payload.get("target_degree") or "professional")
    pass_line = bool(payload.get("pass_line", True))
    same_subject = bool(payload.get("same_subject", True))
    my_zone = str(payload.get("my_zone") or "A").upper()
    target_zone = str(payload.get("target_zone") or "B").upper()

    issues: list[str] = []
    warnings: list[str] = []
    if len(my_code) < 4 or len(target_code) < 4 or my_code[:4] != target_code[:4]:
        issues.append("专业代码前四位不匹配（跨学科门类/一级学科通常不可直接调剂，请核对具体招生公告）。")
    if not pass_line:
        issues.append("未达调入地区国家总分线或单科线，无法进入调剂系统。")
    if not same_subject:
        issues.append("初试全国统考科目差异过大，一般不满足调入条件。")
    if my_degree == "professional" and target_degree == "academic":
        issues.append("专业型学位一般不得逆向调剂至学术型学位。")
    if my_zone == "B" and target_zone == "A":
        warnings.append("由 B 区调往 A 区须确认总分与单科同时达到 A 区国家线。")
    warnings.append("填报志愿后锁定期间（通常最长 36 小时）无法修改，建议搭配“1 稳 + 1 保 + 1 冲”节奏。")

    eligible = len(issues) == 0
    return {
        "eligible": eligible,
        "verdict": "初步满足常见调剂硬条件" if eligible else "存在硬门槛风险",
        "issues": issues,
        "warnings": warnings,
        "strategy": [
            "开系统前先整理 5 所历史有调剂缺额且代码一致的备选院校清单。",
            "务必核对目标校当年官方调剂细则与研招网调剂系统公告，保留来源记录。",
        ],
    }


def detect_fake_effort_and_score(
    tasks: list[dict],
    pom_minutes: int,
    pom_count: int,
    habits: list[dict],
    errors_updated_today: int,
    reflection_text: str = "",
    weights: dict[str, int] | None = None,
) -> dict[str, Any]:
    w = weights or {"execution": 25, "focus": 20, "net_gain": 25, "habits": 15, "reflection": 15}
    total_tasks = max(1, len(tasks))
    done_tasks = len([t for t in tasks if t.get("status") == "done" or t.get("done")])
    score_exec = max(20, min(100, round(done_tasks / total_tasks * 100)))

    score_focus = max(20, min(100, round(min(pom_minutes, 180) / 180 * 80 + min(pom_count, 4) * 5)))
    score_net = max(20, min(100, round(45 + min(errors_updated_today, 4) * 12 + done_tasks * 5)))

    total_h = max(1, len(habits))
    done_h = len([h for h in habits if h.get("completed") or h.get("rest_voucher_used")])
    score_hab = max(20, min(100, round(done_h / total_h * 100)))

    refl_len = len((reflection_text or "").strip())
    score_refl = max(40, min(100, round(50 + min(refl_len, 80) / 80 * 48)))

    flags: list[str] = []
    if pom_minutes >= 60 and errors_updated_today == 0 and done_tasks == 0:
        flags.append("只看不练（有专注时长但无产出任务与错题复盘）")
    if done_tasks >= 3 and pom_count == 0:
        flags.append("秒勾打卡（完成多项任务但未记录番茄专注）")
    if refl_len == 0 and done_tasks == 0:
        flags.append("节奏停摆（今日尚未破冰，建议先做 1 个 5 分钟微任务）")

    total = round(
        score_exec * w.get("execution", 25) / 100
        + score_focus * w.get("focus", 20) / 100
        + score_net * w.get("net_gain", 25) / 100
        + score_hab * w.get("habits", 15) / 100
        + score_refl * w.get("reflection", 15) / 100,
        1,
    )
    return {
        "scores": {
            "score_execution": score_exec,
            "score_focus": score_focus,
            "score_net_gain": score_net,
            "score_habits": score_hab,
            "score_reflection": score_refl,
        },
        "total_score": total,
        "fake_effort_flags": flags,
        "gentle_tip": "检测到疑似假努力信号，建议明日先压缩任务量，确保至少 1 道题独立写到终稿。" if flags else "今日产出与专注较匹配，保持节奏即可。",
    }
