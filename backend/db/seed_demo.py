"""演示数据与幂等初始化：业务库 26 表 + Public/Personal 双实例 UKB。"""
from __future__ import annotations

import json
import sqlite3
from datetime import date, timedelta
from pathlib import Path

from backend.db.connection import connect, init_app_db
from backend.settings import app_db_path, get_data_root, personal_ukb_db, public_ukb_db
from backend.ukb_core import growth as G
from backend.ukb_core import writer as W
from backend.ukb_core.domain_pack import (
    init_ukb_database,
    load_advisory_thresholds,
    load_domain_pack,
    open_ukb,
)

DEMO_USER_ID = "u_demo"
PUBLIC_EXAMS_ENTRY_ID = "e_pub_exam_math_2026_t18"
PUBLIC_EXPIRED_ENTRY_ID = "e_pub_exam_expired_2024"
PUBLIC_WHITELIST_ENTRY_ID = "e_pub_rule_source"
PUBLIC_MEMORY_ENTRY_ID = "e_pub_mem_limit"
PUBLIC_SYLLABUS_ENTRY_ID = "e_pub_syl_math_limit"
PERSONAL_RULE_PINNED_ID = "e_per_rule_def_first"
PERSONAL_GAP_TITLE = "分式求极限未讨论分母为零"


def _d(offset: int = 0) -> str:
    return (date.today() + timedelta(days=offset)).isoformat()


def _j(obj) -> str:
    return json.dumps(obj, ensure_ascii=False)


def _insert_ignore(con: sqlite3.Connection, table: str, row: dict) -> None:
    cols = ", ".join(row.keys())
    ph = ", ".join("?" for _ in row)
    con.execute(f"INSERT OR IGNORE INTO {table}({cols}) VALUES ({ph})", tuple(row.values()))


# ===================================================================== 业务库
def seed_app_db(db_path: Path | str) -> None:
    con = connect(db_path)
    today = _d(0)
    try:
        _insert_ignore(con, "users", {
            "user_id": DEMO_USER_ID, "username": "demo_student", "display_name": "林知夏",
            "role": "student", "created_at": "2026-09-01T08:00:00+00:00",
        })
        _insert_ignore(con, "user_profiles", {
            "user_id": DEMO_USER_ID, "identity_type": "fresh", "math_type": "math2",
            "eng_type": "eng2", "major_code": "085404", "is_cross_exam": 1,
            "target_date": "2027-12-25", "daily_minutes": 540, "exam_cycle": 2027,
            "nickname": "知夏", "anxiety_level": 2,
        })

        schools = [
            ("10003", "清华大学", "北京", "A", ["985", "双一流", "reach"], 5),
            ("10001", "北京大学", "北京", "A", ["985", "双一流", "reach"], 5),
            ("10335", "浙江大学", "浙江", "A", ["985", "双一流", "reach"], 5),
            ("10284", "南京大学", "江苏", "A", ["985", "双一流", "match"], 4),
            ("10730", "兰州大学", "甘肃", "B", ["985", "双一流", "safe"], 2),
        ]
        for code, name, prov, zone, tags, heat in schools:
            _insert_ignore(con, "schools_catalog", {
                "school_code": code, "school_name": name, "province": prov, "zone": zone,
                "tier_tags_json": _j(tags), "heat_level": heat,
            })

        offerings = [
            ("off_10003_085404", "10003", "085404", "计算机技术", "professional", ["101", "204", "301", "408"], 1),
            ("off_10001_081200", "10001", "081200", "计算机科学与技术", "academic", ["101", "201", "301", "408"], 1),
            ("off_10335_085404", "10335", "085404", "计算机技术", "professional", ["101", "204", "302", "408"], 0),
            ("off_10284_085404", "10284", "085404", "计算机技术", "professional", ["101", "204", "302", "408"], 1),
            ("off_10730_085404", "10730", "085404", "计算机技术", "professional", ["101", "204", "302", "408"], 0),
        ]
        for oid, code, major, mname, deg, subj, warn in offerings:
            _insert_ignore(con, "school_major_offerings", {
                "id": oid, "school_code": code, "major_code": major, "major_name": mname,
                "degree_type": deg, "exam_subjects_json": _j(subj), "has_reexam_warning": warn,
            })

        facts = [
            # (offering_id, cycle, quota, total, single, ratio, tier, source_ref, publich_ukb)
            ("off_10003_085404", 2027, 28, 395, 60, 1.5, "L1_official", "清华大学研招网 2027 硕士招生专业目录", None),
            ("off_10003_085404", 2026, 26, 390, 58, 1.5, "L1_official", "清华大学研招网 2026 复试基本分数线公告", None),
            ("off_10003_085404", 2025, 24, 385, 55, 1.4, "L2_public_stats", "清华大学 2025 年硕士研究生录取统计公报", None),
            ("off_10001_081200", 2027, 32, 400, 60, 1.6, "L1_official", "北京大学研招网 2027 招生专业目录", None),
            ("off_10001_081200", 2026, 30, 395, 58, 1.6, "L1_official", "北京大学 2026 硕士复试分数线公告", None),
            ("off_10001_081200", 2025, 28, 388, 56, 1.5, "L2_public_stats", "北京大学 2025 研究生录取数据统计", None),
            ("off_10335_085404", 2027, 46, 365, 55, 1.5, "L1_official", "浙江大学研招网 2027 招生目录与复试说明", "e_pub_ref_school_zju"),
            ("off_10335_085404", 2026, 44, 358, 54, 1.5, "L1_official", "浙江大学 2026 硕士研究生复试分数线", "e_pub_ref_school_zju"),
            ("off_10335_085404", 2025, 40, 350, 52, 1.4, "L2_public_stats", "浙江大学 2025 报录比公开统计", "e_pub_ref_school_zju"),
            ("off_10284_085404", 2027, 38, 375, 58, 1.5, "L1_official", "南京大学研招网 2027 招生专业目录", None),
            ("off_10284_085404", 2026, 36, 370, 56, 1.5, "L1_official", "南京大学 2026 硕士复试基本分数线", None),
            ("off_10284_085404", 2025, 34, 364, 54, 1.4, "L2_public_stats", "南京大学 2025 录取统计公报", None),
            ("off_10730_085404", 2027, 52, 315, 48, 1.3, "L1_official", "兰州大学研招网 2027 招生专业目录", None),
            ("off_10730_085404", 2026, 50, 310, 46, 1.3, "L1_official", "兰州大学 2026 硕士复试分数线公告", None),
            ("off_10730_085404", 2025, 48, 305, 45, 1.2, "L3_candidate_exp", "兰州大学 2025 拟录取名单与考生经验汇总", None),
        ]
        for oid, cyc, quota, total, single, ratio, tier, ref, ukb in facts:
            _insert_ignore(con, "admission_yearly_facts", {
                "id": f"fact_{oid}_{cyc}", "offering_id": oid, "exam_cycle": cyc,
                "enroll_quota_excl_tui": quota, "score_line_total": total,
                "score_line_single_min": single, "reexam_ratio": ratio,
                "source_tier": tier, "source_ref": ref, "public_ukb_entry_id": ukb,
            })

        milestones = [
            ("ms_choose", 2027, "确定目标院校与专业", "2027-06-30", ["核对 2027 招生目录", "完成冲稳保三档组合"]),
            ("ms_syllabus", 2027, "新大纲发布与对比", "2027-09-15", ["下载数学二新大纲", "标注新增与删减考点"]),
            ("ms_prereg", 2027, "预报名", "2027-09-24", ["核对报考点要求", "核对定向/非定向"]),
            ("ms_register", 2027, "正式报名", "2027-10-15", ["提交报名信息", "网上缴费"]),
            ("ms_confirm", 2027, "网上确认", "2027-11-05", ["上传证件照", "提交学籍校验材料"]),
            ("ms_ticket", 2027, "准考证打印", "2027-12-10", ["打印两份准考证", "预订考点附近住宿"]),
            ("ms_exam", 2027, "初试", "2027-12-25", ["提前一天踩点", "备好证件与文具"]),
        ]
        for mid, cyc, phase, d, checklist in milestones:
            _insert_ignore(con, "exam_affair_milestones", {
                "id": mid, "exam_cycle": cyc, "phase_name": phase, "event_date": d,
                "checklist_json": _j(checklist), "source_ref": "中国研究生招生信息网 2027 年硕士研究生招生考试公告",
            })

        _insert_ignore(con, "user_target_schools", {
            "id": "uts_zju", "user_id": DEMO_USER_ID, "school_code": "10335", "major_code": "085404",
            "tier": "match", "target_score": 370,
            "calibration_note": "近三年复试线 350→358→365，建议目标分按复试线 +10 校准",
            "created_at": "2026-09-10T09:00:00+00:00",
        })
        _insert_ignore(con, "user_target_schools", {
            "id": "uts_nju", "user_id": DEMO_USER_ID, "school_code": "10284", "major_code": "085404",
            "tier": "reach", "target_score": 385,
            "calibration_note": "热度较高，建议数学二至少 125+ 保持竞争力",
            "created_at": "2026-09-10T09:00:00+00:00",
        })
        _insert_ignore(con, "user_target_schools", {
            "id": "uts_lzu", "user_id": DEMO_USER_ID, "school_code": "10730", "major_code": "085404",
            "tier": "safe", "target_score": 345,
            "calibration_note": "B 区院校，建议作为稳妥兜底档",
            "created_at": "2026-09-10T09:00:00+00:00",
        })

        stages = [
            ("sp_choose", "choose", {"math": 40, "eng": 40, "major": 20}, "completed", 0,
             "2026-09-01", "2026-09-30", "完成择校与基础诊断"),
            ("sp_foundation", "foundation", {"math": 40, "eng": 30, "major": 30}, "completed", 0,
             "2026-10-01", "2027-06-30", "数学二轮基础与英语长难句"),
            ("sp_intensive", "intensive", {"math": 40, "eng": 25, "pol": 10, "major": 25}, "active", 1,
             "2027-07-01", "2027-10-31", "强化刷题与政治启动"),
            ("sp_real_exam", "real_exam", {"math": 35, "eng": 20, "pol": 20, "major": 25}, "pending", 0,
             "2027-11-01", "2027-12-24", "全真模考与冲刺"),
        ]
        for sid, sname, weights, status, active, sd, ed, note in stages:
            _insert_ignore(con, "study_stage_plans", {
                "id": sid, "user_id": DEMO_USER_ID, "stage_name": sname,
                "subject_weights_json": _j(weights), "pass_gate_score_hint": 65,
                "status": status, "is_active": active, "start_date": sd, "end_date": ed, "note": note,
            })

        tasks = [
            ("task_deep_1", "deep", "上午 08:30-10:30", "数学", "二重积分极坐标定限专项 8 题", "math2_double_integral", 120, "done", "core"),
            ("task_deep_2", "deep", "上午 10:45-12:00", "数学", "中值定理辅助函数构造复盘", "math2_derivative", 75, "pending", "core"),
            ("task_deep_3", "deep", "下午 14:00-15:30", "专业课", "408 操作系统进程调度真题拆解", "major_408_os", 90, "pending", "core"),
            ("task_frag_1", "fragment", "午间 12:30-12:50", "英语", "熟词僻义 20 词翻卡", None, 20, "done", "common"),
            ("task_frag_2", "fragment", "傍晚 17:30-17:50", "政治", "帽子题易混关键词 15 条", "pol_hat", 20, "pending", "common"),
            ("task_frag_3", "fragment", "晚间 21:30-21:45", "英语", "长难句主干切分 3 句", "eng2_long_sentence", 15, "pending", "minor"),
        ]
        for tid, slot, period, subj, title, node, mins, status, prio in tasks:
            _insert_ignore(con, "daily_tasks", {
                "id": tid, "user_id": DEMO_USER_ID, "task_date": today, "slot_type": slot,
                "period_label": period, "subject": subj, "title": title, "node_id": node,
                "est_minutes": mins, "status": status, "priority_tier": prio,
            })

        habits = [
            ("hab_vocab", "英语", "晨间熟词僻义翻卡", 1, 1),
            ("hab_error", "数学", "错题断点二刷", 1, 1),
            ("hab_hat", "政治", "帽子题关键词过一遍", 1, 1),
            ("hab_review", "综合", "睡前 3 分钟复盘", 1, 1),
        ]
        for hid, subj, title, target, enabled in habits:
            _insert_ignore(con, "habit_definitions", {
                "id": hid, "user_id": DEMO_USER_ID, "subject": subj, "title": title,
                "target_per_day": target, "is_enabled": enabled,
            })
        _insert_ignore(con, "habit_checkins", {
            "id": f"hc_hab_vocab_{today}", "habit_id": "hab_vocab", "checkin_date": today,
            "completed": 1, "rest_voucher_used": 0,
        })
        _insert_ignore(con, "habit_checkins", {
            "id": f"hc_hab_error_{today}", "habit_id": "hab_error", "checkin_date": today,
            "completed": 1, "rest_voucher_used": 0,
        })
        _insert_ignore(con, "habit_checkins", {
            "id": f"hc_hab_hat_{today}", "habit_id": "hab_hat", "checkin_date": today,
            "completed": 0, "rest_voucher_used": 0,
        })
        _insert_ignore(con, "habit_checkins", {
            "id": f"hc_hab_review_{today}", "habit_id": "hab_review", "checkin_date": today,
            "completed": 0, "rest_voucher_used": 0,
        })

        poms = [
            ("pom_1", "task_deep_1", "数学", 25, 25, 0, f"{today}T08:32:00+08:00"),
            ("pom_2", "task_deep_1", "数学", 25, 27, 1, f"{today}T09:05:00+08:00"),
            ("pom_3", "task_deep_2", "数学", 25, 0, 0, f"{today}T11:00:00+08:00"),
        ]
        for pid, task_id, subj, planned, actual, interrupted, started in poms:
            _insert_ignore(con, "pomodoro_sessions", {
                "id": pid, "user_id": DEMO_USER_ID, "task_id": task_id, "subject": subj,
                "planned_minutes": planned, "actual_minutes": actual,
                "interrupted_count": interrupted, "started_at": started,
            })

        weights = load_advisory_thresholds().get("daily_score_weights", {})
        reviews = [
            (-6, 72, 70, 68, 75, 74, 68, "平静", "下午专业课走神 20 分钟", "手机放客厅，番茄钟 25+5"),
            (-5, 78, 76, 72, 80, 78, 72, "专注", "二重积分定限总把上下限写反", "先画区域再看射线穿入穿出"),
            (-4, 68, 65, 62, 70, 70, 66, "略疲惫", "晚上刷手机拖延复盘", "21:30 闹钟弹起立刻复盘"),
            (-3, 80, 82, 78, 82, 80, 76, "进入状态", "洛必达前忘记判断极限类型", "先写 0/0 或 ∞/∞ 再考虑洛必达"),
            (-2, 76, 74, 72, 78, 76, 72, "平稳", "英语阅读第 3 篇超时 5 分钟", "单篇限时 18 分钟，超时先标记跳过"),
            (-1, 84, 86, 82, 85, 84, 80, "心流", "政治帽子题根本与首要混淆", "用对照矩阵区分根本/首要/本质"),
            (0, 82, 80, 78, 84, 82, 78, "平稳", "极坐标交换积分次序时漏画草图", "动笔前先画区域草图再定限"),
        ]
        for off, ex, fo, net, hab, refl, reflection_score, mood, blocker, fix in reviews:
            # 上表：ex=执行，fo=专注，net=净增益，hab=习惯，reflection_score=复盘自评
            d = _d(off)
            total = round(
                ex * weights.get("execution", 25) / 100
                + fo * weights.get("focus", 20) / 100
                + net * weights.get("net_gain", 25) / 100
                + hab * weights.get("habits", 15) / 100
                + reflection_score * weights.get("reflection", 15) / 100, 1)
            flags = ["只看不练"] if off in (-4, -6) else []
            _insert_ignore(con, "daily_reviews", {
                "id": f"rev_{d}", "user_id": DEMO_USER_ID, "review_date": d,
                "score_execution": ex, "score_focus": fo, "score_net_gain": net,
                "score_habits": hab, "score_reflection": reflection_score,
                "total_score": total, "mood": mood, "blocker_text": blocker,
                "next_day_fix": fix, "fake_effort_flags_json": _j(flags),
            })

        snapshots = [
            (-6, 316, 102, 62, 58, 78, 0.42, 4, 2),
            (-5, 321, 105, 64, 60, 79, 0.45, 4, 3),
            (-4, 318, 104, 63, 59, 79, 0.46, 5, 3),
            (-3, 326, 109, 65, 62, 81, 0.49, 4, 4),
            (-2, 330, 111, 66, 64, 82, 0.52, 3, 4),
            (-1, 336, 115, 68, 66, 83, 0.55, 3, 5),
            (0, 341, 118, 70, 68, 84, 0.58, 3, 5),
        ]
        for off, total, math_s, eng_s, pol_s, maj_s, ratio, open_e, cleared in snapshots:
            _insert_ignore(con, "growth_curve_snapshots", {
                "id": f"snap_{_d(off)}", "user_id": DEMO_USER_ID, "snapshot_date": _d(off),
                "total_pred_score": total, "math_score": math_s, "eng_score": eng_s,
                "pol_score": pol_s, "major_score": maj_s, "mastery_ratio": ratio,
                "open_error_count": open_e, "cleared_error_count": cleared,
            })

        nodes = [
            ("math2_limit", "math2", "函数极限与连续", "等价无穷小与洛必达适用前提", 5, "e_pub_syl_math_limit", 2027),
            ("math2_derivative", "math2", "一元微分学", "中值定理与辅助函数构造", 5, "e_pub_syl_math_derivative", 2027),
            ("math2_integral", "math2", "一元积分学", "定积分换元与反常积分敛散性", 4, "e_pub_syl_math_integral", 2027),
            ("math2_double_integral", "math2", "多元积分学", "二重积分极坐标定限与交换次序", 5, "e_pub_syl_math_double", 2027),
            ("math2_series", "math2", "无穷级数", "幂级数收敛半径与和函数", 3, "e_pub_syl_math_series", 2027),
            ("eng2_long_sentence", "eng2", "阅读理解", "长难句主干切分与指代追踪", 4, "e_pub_syl_eng_long", 2027),
            ("eng2_polysemy", "eng2", "词汇基础", "熟词僻义与语境义判断", 5, "e_pub_syl_eng_poly", 2027),
            ("pol_hat", "politics", "毛中特与习思想", "根本·首要·本质·核心帽子题对照", 5, "e_pub_syl_pol_hat", 2027),
            ("pol_maoyuan", "politics", "马克思主义基本原理", "唯物辩证法三大规律与时政映射", 4, "e_pub_syl_pol_maoyuan", 2027),
            ("pol_shi_gang", "politics", "中国近现代史纲要", "重要会议与时间线节点", 4, "e_pub_syl_pol_shigang", 2027),
            ("major_408_os", "major_408", "操作系统", "进程调度与同步互斥", 5, "e_pub_syl_major_os", 2027),
            ("major_408_net", "major_408", "计算机网络", "TCP 拥塞控制与可靠传输", 4, "e_pub_syl_major_net", 2027),
            ("major_408_ds", "major_408", "数据结构", "树与图的遍历及复杂度分析", 5, "e_pub_syl_major_ds", 2027),
            # 数学一（5 节点，保持 math2 精确 5 节点不变）
            ("math1_limit", "math1", "高等数学·极限与连续", "等价无穷小、洛必达与泰勒展开", 5, "e_pub_syl_math_limit", 2027),
            ("math1_triple_integral", "math1", "高等数学·三重积分与曲面积分", "高斯公式、斯托克斯公式与定向曲面", 5, None, 2027),
            ("math1_series", "math1", "高等数学·无穷级数", "常数项级数判别法与傅里叶级数", 4, None, 2027),
            ("math1_linalg", "math1", "线性代数·二次型", "正交变换化标准形与正定性判定", 5, None, 2027),
            ("math1_prob", "math1", "概率论与数理统计", "二维随机变量分布与最大似然估计", 5, None, 2027),
            # 数学三（5 节点）
            ("math3_limit", "math3", "微积分·极限与经济应用", "边际弹性分析与未定式极限", 5, "e_pub_syl_math_limit", 2027),
            ("math3_derivative", "math3", "微积分·微分中值定理", "最优化经济建模与泰勒展开", 5, None, 2027),
            ("math3_series", "math3", "微积分·幂级数与差分方程", "收敛域判定与一阶线性差分方程", 4, None, 2027),
            ("math3_linalg", "math3", "线性代数·特征值与二次型", "相似对角化与合同矩阵", 4, None, 2027),
            ("math3_prob", "math3", "概率论·数字特征与参数估计", "期望方差性质与区间估计", 5, None, 2027),
            # 396 经济类联考（5 节点）
            ("math396_calculus", "math396", "微积分基础", "一元函数求导、积分与边际应用", 5, None, 2027),
            ("math396_linalg", "math396", "线性代数基础", "向量线性相关与齐次方程组解结构", 4, None, 2027),
            ("math396_prob", "math396", "概率论基础", "条件概率、全概率与贝叶斯公式", 4, None, 2027),
            ("math396_logic", "math396", "逻辑推理", "形式逻辑削弱加强与综合推理", 5, None, 2027),
            ("math396_writing", "math396", "中文写作", "论证有效性分析与论说文审题立意", 5, None, 2027),
            # 199 管理类联考（5 节点）
            ("math199_arith", "math199", "初等数学·应用题与数列", "工程行程利润与等差等比数列", 5, None, 2027),
            ("math199_geometry", "math199", "初等数学·平面与解析几何", "相似三角形面积比与直线圆位置", 4, None, 2027),
            ("math199_comb", "math199", "初等数学·排列组合与概率", "捆绑插空分组分配与古典概型", 5, None, 2027),
            ("math199_logic", "math199", "逻辑推理", "复言命题推理与分析推理快速排表", 5, None, 2027),
            ("math199_writing", "math199", "写作", "论证漏洞识别与商业案例论说", 5, None, 2027),
            # 英语一（4 节点）
            ("eng1_long_sentence", "eng1", "阅读理解 Part A", "多层嵌套长难句骨架切分", 5, None, 2027),
            ("eng1_new_type", "eng1", "阅读理解 Part B", "七选五与排序题逻辑衔接线索", 4, None, 2027),
            ("eng1_translation", "eng1", "英译汉（Part C）", "划线长难句结构重组与信达雅", 5, None, 2027),
            ("eng1_essay", "eng1", "图画大作文", "寓意提炼、双层论证与去模板表达", 5, None, 2027),
        ]
        for nid, dom, chap, ntitle, stars, ukb, cyc in nodes:
            _insert_ignore(con, "syllabus_nodes_index", {
                "node_id": nid, "domain": dom, "chapter_title": chap, "node_title": ntitle,
                "weight_stars": stars, "public_ukb_entry_id": ukb, "exam_cycle": cyc,
            })

        masteries = [
            ("math2_limit", "learning", 3.5, 6.2, "degraded", 0.62, 61),
            ("math2_derivative", "learning", 2.8, 6.8, "learning", 0.58, 55),
            ("math2_integral", "learning", 2.2, 7.0, "learning", 0.51, 48),
            ("math2_double_integral", "degraded", 1.8, 7.4, "degraded", 0.44, 42),
            ("math2_series", "unseen", 0.0, 0.0, None, 0.0, 0),
            ("eng2_long_sentence", "learning", 3.0, 5.8, "learning", 0.66, 64),
            ("eng2_polysemy", "learning", 2.5, 6.0, "learning", 0.59, 58),
            ("pol_hat", "learning", 2.0, 6.5, "learning", 0.53, 50),
            ("pol_maoyuan", "unseen", 0.0, 0.0, None, 0.0, 0),
            ("pol_shi_gang", "learning", 2.4, 6.1, "learning", 0.55, 52),
            ("major_408_os", "learning", 2.6, 6.4, "learning", 0.57, 54),
            ("major_408_net", "unseen", 0.0, 0.0, None, 0.0, 0),
            ("major_408_ds", "learning", 2.1, 6.7, "learning", 0.5, 49),
            ("math1_limit", "learning", 3.1, 5.9, None, 0.61, 58),
            ("math1_triple_integral", "degraded", 1.5, 7.6, None, 0.39, 36),
            ("math1_series", "unseen", 0.0, 0.0, None, 0.0, 0),
            ("math1_linalg", "learning", 2.7, 6.1, None, 0.64, 62),
            ("math1_prob", "learning", 2.2, 6.5, None, 0.54, 50),
            ("math3_limit", "mastered", 4.5, 4.8, None, 0.82, 81),
            ("math3_derivative", "learning", 2.9, 6.0, None, 0.63, 60),
            ("math3_series", "degraded", 1.6, 7.2, None, 0.45, 40),
            ("math3_linalg", "learning", 2.5, 5.9, None, 0.59, 55),
            ("math3_prob", "unseen", 0.0, 0.0, None, 0.0, 0),
            ("math396_calculus", "mastered", 4.2, 5.0, None, 0.8, 78),
            ("math396_linalg", "learning", 3.0, 5.6, None, 0.68, 66),
            ("math396_prob", "learning", 2.4, 6.0, None, 0.6, 58),
            ("math396_logic", "degraded", 1.9, 6.9, None, 0.49, 44),
            ("math396_writing", "unseen", 0.0, 0.0, None, 0.0, 0),
            ("math199_arith", "mastered", 4.6, 4.5, None, 0.85, 83),
            ("math199_geometry", "learning", 2.8, 6.0, None, 0.62, 59),
            ("math199_comb", "degraded", 1.4, 7.5, None, 0.42, 38),
            ("math199_logic", "learning", 2.6, 6.3, None, 0.58, 55),
            ("math199_writing", "unseen", 0.0, 0.0, None, 0.0, 0),
            ("eng1_long_sentence", "learning", 2.5, 6.5, None, 0.58, 54),
            ("eng1_new_type", "learning", 2.2, 6.2, None, 0.55, 52),
            ("eng1_translation", "degraded", 1.6, 7.3, None, 0.43, 41),
            ("eng1_essay", "unseen", 0.0, 0.0, None, 0.0, 0),
        ]
        for nid, state, stab, diff, _x, acc, fey in masteries:
            _insert_ignore(con, "user_node_mastery", {
                "user_id": DEMO_USER_ID, "node_id": nid, "state": state,
                "fsrs_stability": stab, "fsrs_difficulty": diff,
                "due_at": today, "accuracy_rate": acc, "feynman_best_score": fey,
            })

        words = [
            ("w_address", "address", "/əˈdres/", 4, 5, "地址；v. 处理，解决",
             [{"pos": "v.", "meaning": "处理，解决（问题）", "example": "address the root cause of errors"},
              {"pos": "n.", "meaning": "地址；演讲", "example": "an inaugural address"}],
             ["address the issue", "address a concern"], "Researchers must address the bias hidden in the dataset.", "2024 英语二 Text 2"),
            ("w_course", "course", "/kɔːs/", 5, 5, "课程；n. 过程，进程",
             [{"pos": "n.", "meaning": "过程，发展进程", "example": "in the course of the experiment"},
              {"pos": "n.", "meaning": "一道菜；航线", "example": "the main course"}],
             ["in the course of", "over the course of time"], "In the course of the study, several variables were redefined.", "2023 英语一 Text 4"),
            ("w_novel", "novel", "/ˈnɒvl/", 4, 5, "小说；adj. 新奇的，新颖的",
             [{"pos": "adj.", "meaning": "新颖的，前所未有的", "example": "a novel approach to memory"},
              {"pos": "n.", "meaning": "长篇小说", "example": "a best-selling novel"}],
             ["a novel method", "novel insight"], "The team proposed a novel way to measure attention span.", "2022 英语二 Text 3"),
            ("w_minute", "minute", "/maɪˈnjuːt/", 4, 4, "分钟；adj. 微小的，细微的",
             [{"pos": "adj.", "meaning": "微小的，细致的", "example": "minute changes in temperature"},
              {"pos": "n.", "meaning": "分钟；会议纪要", "example": "the minutes of the meeting"}],
             ["minute detail", "minute difference"], "Even minute shifts in policy can alter outcomes.", "2021 英语一 Text 1"),
            ("w_school", "school", "/skuːl/", 5, 4, "学校；n. 学派，流派",
             [{"pos": "n.", "meaning": "学派，流派", "example": "the Chicago school of economics"},
              {"pos": "n.", "meaning": "鱼群", "example": "a school of fish"}],
             ["a school of thought", "the classical school"], "Economists of the Austrian school emphasize incentives.", "2020 英语一 Text 4"),
            ("w_subject", "subject", "/səbˈdʒekt/", 4, 5, "科目；v. 使遭受；adj. 易受影响的",
             [{"pos": "v.", "meaning": "使遭受，使经历", "example": "subject the data to rigorous tests"},
              {"pos": "adj.", "meaning": "易受……影响的", "example": "subject to change"}],
             ["be subject to", "subject to review"], "All samples were subjected to the same protocol.", "2025 英语二 Text 1"),
            ("w_compromise", "compromise", "/ˈkɒmprəmaɪz/", 5, 4, "妥协；v. 损害，危及",
             [{"pos": "v.", "meaning": "损害，危及（声誉/安全）", "example": "compromise the integrity of the study"},
              {"pos": "n.", "meaning": "妥协，折中方案", "example": "reach a compromise"}],
             ["compromise integrity", "a workable compromise"], "Rushing the peer review may compromise the credibility of the journal.", "2024 英语一 Text 3"),
            ("w_yield", "yield", "/jiːld/", 4, 5, "产量；v. 产生，屈服",
             [{"pos": "v.", "meaning": "产生（结果/收益）", "example": "yield significant improvements"},
              {"pos": "v.", "meaning": "屈服，让步", "example": "yield to public pressure"}],
             ["yield results", "yield to"], "Consistent retrieval practice yields far better retention than passive review.", "2023 英语二 Text 1"),
            ("w_account", "account", "/əˈkaʊnt/", 5, 5, "账户；n. 解释，叙述；v. 占，解释",
             [{"pos": "v.", "meaning": "解释；占（比例）", "example": "account for 40% of the total"},
              {"pos": "n.", "meaning": "描述，解释", "example": "a detailed account of the event"}],
             ["account for", "take into account"], "External factors account for only a small fraction of the variance.", "2022 英语一 Text 2"),
            ("w_frame", "frame", "/freɪm/", 4, 4, "框架；v. 制定，表述，陷害",
             [{"pos": "v.", "meaning": "表述，构想", "example": "frame the question clearly"},
              {"pos": "n.", "meaning": "框架，结构", "example": "a theoretical frame"}],
             ["frame a policy", "frame of reference"], "How policymakers frame the issue often determines which solutions survive.", "2025 英语一 Text 4"),
            ("w_reserve", "reserve", "/rɪˈzɜːv/", 4, 4, "保留；n. 保留意见，克制；储量",
             [{"pos": "n.", "meaning": "矜持，谨慎；保留意见", "example": "accept the conclusion with reserve"},
              {"pos": "v.", "meaning": "保留，预订", "example": "reserve the right to revise"}],
             ["with reserve", "reserve judgment"], "Scholars greeted the bold forecast with considerable reserve.", "2021 英语二 Text 2"),
            ("w_harbor", "harbor", "/ˈhɑːbə(r)/", 4, 3, "港口；v. 心怀，藏匿",
             [{"pos": "v.", "meaning": "心怀（怀疑/偏见）", "example": "harbor doubts about the plan"},
              {"pos": "n.", "meaning": "海港，避风港", "example": "a safe harbor"}],
             ["harbor doubts", "harbor illusions"], "Many applicants still harbor illusions that memorizing templates guarantees high marks.", "2020 英语二 Text 3"),
            ("w_measure", "measure", "/ˈmeʒə(r)/", 5, 5, "测量；n. 措施，程度",
             [{"pos": "n.", "meaning": "措施，办法", "example": "adopt effective measures"},
              {"pos": "n.", "meaning": "程度，分量", "example": "in large measure"}],
             ["in large measure", "take measures"], "Exam performance depends in large measure on pacing discipline.", "2023 英语一 Text 1"),
            ("w_check", "check", "/tʃek/", 4, 4, "检查；v. 抑制，遏制；n. 制约",
             [{"pos": "v.", "meaning": "遏制，制止", "example": "check the rapid spread"},
              {"pos": "n.", "meaning": "制约因素", "example": "checks and balances"}],
             ["keep in check", "check inflation"], "Strict timing rules help keep perfectionism in check during a mock test.", "2024 英语二 Text 4"),
            ("w_credit", "credit", "/ˈkredɪt/", 4, 5, "信用；v. 把……归功于；n. 认可，功劳",
             [{"pos": "v.", "meaning": "把……归功于；相信", "example": "credit her success to persistence"},
              {"pos": "n.", "meaning": "赞扬，荣誉", "example": "give credit to"}],
             ["credit A to B", "to one's credit"], "Researchers credit the dramatic improvement to structured error diagnosis.", "2022 英语二 Text 1"),
            ("w_critical", "critical", "/ˈkrɪtɪkl/", 5, 5, "批评的；adj. 至关重要的，临界的",
             [{"pos": "adj.", "meaning": "至关重要的，决定性的", "example": "a critical factor"},
              {"pos": "adj.", "meaning": "挑剔的，批判性的", "example": "critical thinking"}],
             ["critical to", "critical juncture"], "Boundary verification is critical to solving parameterized limit problems.", "2021 英语一 Text 3"),
        ]
        for wid, lemma, ph, f1, f2, base, senses, colls, sent, src in words:
            _insert_ignore(con, "vocab_words", {
                "word_id": wid, "lemma": lemma, "phonetic": ph, "exam_freq_eng1": f1,
                "exam_freq_eng2": f2, "base_meaning": base,
                "polysemy_senses_json": _j(senses), "collocations_json": _j(colls),
                "exam_sentence": sent, "exam_source": src,
            })
        progress = [
            ("w_address", 1, 3, 0, 4.2, 5.5, today),
            ("w_course", 0, 2, 1, 3.1, 6.2, today),
            ("w_novel", 1, 1, 0, 2.0, 6.8, today),
            ("w_minute", 0, 0, 0, 0.0, 0.0, today),
            ("w_school", 0, 2, 0, 3.6, 5.9, today),
            ("w_subject", 1, 1, 1, 1.6, 7.1, today),
            ("w_compromise", 1, 2, 2, 1.2, 7.8, today),
            ("w_yield", 0, 1, 0, 2.4, 5.8, today),
            ("w_account", 0, 3, 0, 4.8, 4.9, today),
            ("w_frame", 0, 0, 0, 0.0, 0.0, today),
            ("w_reserve", 1, 1, 2, 1.1, 7.9, today),
            ("w_harbor", 1, 0, 1, 0.9, 8.1, today),
            ("w_measure", 0, 2, 0, 3.4, 5.2, today),
            ("w_check", 0, 1, 1, 1.8, 6.4, today),
            ("w_credit", 0, 2, 0, 3.8, 5.0, today),
            ("w_critical", 0, 1, 0, 2.6, 5.6, today),
        ]
        for wid, nb, reps, lapses, stab, diff, due in progress:
            _insert_ignore(con, "user_vocab_progress", {
                "user_id": DEMO_USER_ID, "word_id": wid, "in_notebook": nb,
                "reps": reps, "lapses": lapses, "fsrs_stability": stab,
                "fsrs_difficulty": diff, "due_at": due,
            })

        errors = [
            {
                "error_id": "err_math_limit", "user_id": DEMO_USER_ID, "subject": "math",
                "node_id": "math2_limit",
                "stem_md": "求 $\\lim_{x\\to 1}\\frac{x^2-1}{x-1}$，并说明每一步成立条件。",
                "user_wrong_process": "直接对分子分母求导后代入 x=1，得到 2，但没有先判断 0/0 型且漏写 x≠1。",
                "breakpoint_diagnosis": "看到分式极限直接套洛必达，忘记先讨论分母为零与未定式类型。",
                "error_causes_json": [
                    {"cluster": "@math_domain_bound", "cause": "分母为零条件未讨论"},
                    {"cluster": "@math_limit_equiv", "cause": "洛必达适用前提未先验证"},
                ],
                "correct_solution_md": "首先由分母不为零得 x≠1；分子分母同因子约去后代入得 2，或先判 0/0 型再用洛必达。",
                "socratic_hints_json": [
                    "先看分母：x=1 时分母等于多少？函数还有定义吗？",
                    "如果要用洛必达，必须先确认哪种未定式？",
                    "约分前后定义域是否发生变化？",
                ],
                "media_refs_json": [{"sha256": "demo-media-limit-001", "kind": "handwriting", "caption": "手写断点草稿"}],
                "strike_pass_count": 1, "status": "active", "personal_ukb_gap_id": None,
                "created_at": f"{_d(-4)}T10:20:00+08:00",
            },
            {
                "error_id": "err_math_double", "user_id": DEMO_USER_ID, "subject": "math",
                "node_id": "math2_double_integral",
                "stem_md": "计算 $\\iint_D \\frac{y}{x} dxdy$，其中 $D$ 由 $x^2+y^2\\le 1$、$x\\ge 0$、$y\\ge 0$ 围成。",
                "user_wrong_process": "极坐标下把 r 的上下限写成 0 到 1，θ 写成 0 到 π/2，但漏了雅可比因子 r，且未说明区域边界。",
                "breakpoint_diagnosis": "极坐标变换时先定限顺序混乱，遗漏面积元里的 r。",
                "error_causes_json": [
                    {"cluster": "@math_coord_bound", "cause": "极坐标定限与雅可比遗漏"},
                    {"cluster": "@math_calc_precision", "cause": "面积元少乘 r"},
                ],
                "correct_solution_md": "画第一象限单位圆扇形，θ∈[0, π/2]，r∈[0,1]，dxdy=r dr dθ，被积函数化为 tanθ·r，积分得 1/2。",
                "socratic_hints_json": [
                    "直角坐标换成极坐标时面积元变成了什么？",
                    "先定 θ 还是先定 r？画一条从原点出发的射线试试。",
                ],
                "media_refs_json": [{"sha256": "demo-media-double-002", "kind": "handwriting", "caption": "极坐标区域草图"}],
                "strike_pass_count": 0, "status": "active", "personal_ukb_gap_id": None,
                "created_at": f"{_d(-2)}T15:40:00+08:00",
            },
            {
                "error_id": "err_math_derivative", "user_id": DEMO_USER_ID, "subject": "math",
                "node_id": "math2_derivative",
                "stem_md": "设 $f(x)$ 在 $[0,1]$ 连续、$(0,1)$ 可导，且 $f(0)=f(1)=0$，证明存在 $\\xi\\in(0,1)$ 使 $f'(\\xi)=f(\\xi)$。",
                "user_wrong_process": "直接对 f 用罗尔定理得 f'(ξ)=0，没有构造辅助函数 e^{-x}f(x)。",
                "breakpoint_diagnosis": "中值定理未识别结论形式需要构造辅助函数，直接套用原始 f。",
                "error_causes_json": [
                    {"cluster": "@math_aux_construct", "cause": "未构造辅助函数 e^{-x}f(x)"},
                ],
                "correct_solution_md": "令 F(x)=e^{-x}f(x)，验证 F(0)=F(1)=0，由罗尔定理得 F'(ξ)=0，化简即得 f'(ξ)=f(ξ)。",
                "socratic_hints_json": [
                    "结论 f'(ξ)-f(ξ)=0 像哪个乘积的导数？",
                    "乘以 e^{-x} 后求导会得到什么？",
                ],
                "media_refs_json": [],
                "strike_pass_count": 2, "status": "active", "personal_ukb_gap_id": None,
                "created_at": f"{_d(-6)}T09:10:00+08:00",
            },
            {
                "error_id": "err_pol_hat", "user_id": DEMO_USER_ID, "subject": "politics",
                "node_id": "pol_hat",
                "stem_md": "【多选】下列关于新发展理念的说法正确的有（ ）。A. 创新是引领发展的第一动力 B. 协调是持续健康发展的内在要求 C. 绿色是永续发展的必要条件 D. 开放是国家繁荣发展的必由之路",
                "user_wrong_process": "选了 A、B、C、D 项中正确但无关的干扰项组合，把“基础/核心/根本”位置记混。",
                "breakpoint_diagnosis": "帽子题定位词混淆：把“第一动力/内在要求/必要条件/必由之路”与其他定位词混搭。",
                "error_causes_json": [
                    {"track": "A", "cluster": "@pol_hat_confusion", "cause": "位置词与选项错配"},
                    {"track": "B", "cluster": "@pol_valid_irrelevant", "cause": "表述正确但无关项误选"},
                ],
                "correct_solution_md": "逐项核对定位词：创新—第一动力；协调—内在要求；绿色—必要条件；开放—必由之路，四项均对应正确。",
                "socratic_hints_json": [
                    "把每个选项里的“定位词”圈出来，再对照原文。",
                    "有没有选项本身表述正确，但题干问的是另一组关系？",
                ],
                "media_refs_json": [],
                "strike_pass_count": 1, "status": "active", "personal_ukb_gap_id": None,
                "created_at": f"{_d(-1)}T20:00:00+08:00",
            },
            {
                "error_id": "err_major_os", "user_id": DEMO_USER_ID, "subject": "major", "node_id": "major_408_os",
                "stem_md": "简述时间片轮转调度中时间片大小对系统性能的影响。",
                "user_wrong_process": "只答了“时间片小切换多、时间片大响应慢”，未分点给采分关键词。",
                "breakpoint_diagnosis": "简答题采分点展开不足，缺少进程切换开销与响应时间两维度的因果链。",
                "error_causes_json": [
                    {"cluster": "@major_rubric_miss", "cause": "采分点遗漏（切换开销、响应时间、吞吐量）"},
                ],
                "correct_solution_md": "时间片过小：上下文切换频繁，开销占比上升，吞吐量下降；时间片过大：退化为先来先服务，响应时间变长，交互性差；需折中取值。",
                "socratic_hints_json": ["从切换开销、响应时间、吞吐量三个维度分别说一句。", "时间片趋于无穷时退化成什么算法？"],
                "media_refs_json": [],
                "strike_pass_count": 0, "status": "active", "personal_ukb_gap_id": None,
                "created_at": f"{_d(-3)}T16:10:00+08:00",
            },
        ]
        for e in errors:
            e2 = dict(e)
            for key in ("error_causes_json", "socratic_hints_json", "media_refs_json"):
                if isinstance(e2[key], list):
                    e2[key] = _j(e2[key])
            _insert_ignore(con, "error_questions", e2)

        variants = [
            ("drill_limit_l1", "err_math_limit", "L1_isomorphic",
             "求 $\\lim_{x\\to 2}\\frac{x^2-4}{x-2}$，并写出每一步成立条件。",
             "4", "约分或洛必达前先确认 x≠2 与 0/0 型。", "passed"),
            ("drill_limit_l2", "err_math_limit", "L2_trap_tweak",
             "求 $\\lim_{x\\to 1}\\frac{\\ln x}{x-1}$，说明能否直接约分，需先验证什么？",
             "1", "先判 0/0 型，再洛必达或等价无穷小 ln x ~ x-1。", ""),
            ("drill_limit_l3", "err_math_limit", "L3_transfer",
             "已知 $\\lim_{x\\to 0}\\frac{f(x)}{x}=1$，分析 $f(x)$ 在 x=0 处的可导性与连续性。",
             "f(0)=0 且 f'(0)=1", "由分母趋于 0 推分子趋于 0，再构造导数定义。", ""),
            ("drill_double_l1", "err_math_double", "L1_isomorphic",
             "计算 $\\iint_{x^2+y^2\\le 4} (x^2+y^2)\\,dxdy$。",
             "$8\\pi$", "极坐标：r∈[0,2]，θ∈[0,2π]，面积元 r dr dθ。", "passed"),
            ("drill_double_l2", "err_math_double", "L2_trap_tweak",
             "将 $\\int_0^1dx\\int_x^1 f(x,y)dy$ 交换积分次序。",
             "$\\int_0^1dy\\int_0^y f(x,y)dx$", "先画 y=x 与区域边界，再判断是 X 型还是 Y 型。", ""),
            ("drill_double_l3", "err_math_double", "L3_transfer",
             "结合二重积分对称性，说明 $\\iint_{x^2+y^2\\le1} xy\\,dxdy=0$ 的理由。",
             "0", "区域关于 x 轴、y 轴对称，被积函数关于 x（或 y）为奇函数。", ""),
            ("drill_deriv_l1", "err_math_derivative", "L1_isomorphic",
             "证明：若 f 在 [0,1] 连续、(0,1) 可导且 f(0)=f(1)=0，则存在 ξ 使 f'(ξ)=2ξf(ξ)。",
             "构造 F(x)=e^{-x^2}f(x)，用罗尔定理。", "辅助函数按结论 f'-2xf=0 还原。", "passed"),
            ("drill_deriv_l2", "err_math_derivative", "L2_trap_tweak",
             "若把区间改为 (0,1) 且 f 只在 (0,1) 可导、在 0 或 1 不连续，罗尔定理还能直接用吗？举例说明。",
             "不能直接使用；需补充端点连续条件。", "定理三条件缺一不可，构造反例。", ""),
            ("drill_deriv_l3", "err_math_derivative", "L3_transfer",
             "在电路小信号模型中，如何用“局部线性化”解释泰勒一阶展开的误差边界？",
             "在工作点附近取一阶项，扰动过大时高阶项不可忽略。", "对应 L3 原理桥 math:taylor_local_linearization。", ""),
        ]
        for did, src, tier, q, ans, analysis, result in variants:
            _insert_ignore(con, "variant_drills", {
                "drill_id": did, "source_error_id": src, "tier": tier,
                "question_md": q, "answer_md": ans, "analysis_md": analysis, "user_result": result,
            })

        feynmans = [
            ("fey_1", "math2_limit", "concept",
             "极限不是把数代进去，而是看无限靠近时函数值往哪走；洛必达只是 0/0 或无穷比无穷时的换道工具，用之前必须验类型。",
             "如果分母在趋近点不为零，你还需要洛必达吗？", 78, 72, 80,
             "核心逻辑清楚，建议补一句“等价无穷小替换必须乘除因子才可直接换”。", f"{_d(-3)}T20:30:00+08:00"),
            ("fey_2", "math2_double_integral", "problem",
             "极坐标先画区域，再从原点发射线找穿入和穿出，r 是半径范围，θ 是扫过的角度，别忘了面积元多一个 r。",
             "交换积分次序时，先画 X 型还是 Y 型区域？", 65, 70, 74,
             "区域草图意识好；定限时先说明射线穿过哪两条曲线。", f"{_d(-1)}T21:10:00+08:00"),
        ]
        for fid, nid, mode, transcript, challenger, sc, scl, sau, fb, ts in feynmans:
            _insert_ignore(con, "feynman_sessions", {
                "id": fid, "user_id": DEMO_USER_ID, "node_id": nid, "mode": mode,
                "transcript": transcript, "challenger_question": challenger,
                "score_correctness": sc, "score_clarity": scl, "score_authenticity": sau,
                "feedback_md": fb, "created_at": ts,
            })

        readings = [
            ("read_1", "Why We Remember Less Than We Think", "The Atlantic · 2025 改编", "eng2", 4, 18, "reading",
             "We often mistake the ease of rereading for mastery. In the course of a single study session, fluent recognition can create a novel illusion of competence, yet retrieval practice—closing the book and reconstructing the argument—reliably produces more durable memory. Researchers have therefore begun to address how digital notes shape attention, subjecting students' habits to minute observation.",
             [
                 {"sentence": "In the course of a single study session, fluent recognition can create a novel illusion of competence.",
                  "analysis": "主干 recognition can create an illusion；In the course of 为时间状语，fluent 与 novel 为定语。",
                  "key_points": ["course 在此为“过程”", "novel 为形容词“新颖的、虚假的”"]},
                 {"sentence": "Researchers have therefore begun to address how digital notes shape attention, subjecting students' habits to minute observation.",
                  "analysis": "主干 Researchers have begun to address...；how 引导宾语从句，subjecting 为现在分词伴生状语。",
                  "key_points": ["address 作动词“处理”", "minute 作形容词“细致的”"]},
             ],
             [{"step": "先看首句主旨", "summary": "重读带来熟悉感错觉，主动提取才更牢。"},
              {"step": "转折定位", "summary": "yet 之后提出 retrieval practice 的对比。"}],
             [{"option": "A", "type": "偷换概念", "note": "把实际提取偷换成反复重读。"},
              {"option": "B", "type": "过度推断", "note": "原文未说数字笔记一定损害记忆。"}]),
            ("read_2", "The Sunk-Cost Trap in High-Stakes Exams", "The Economist · 2024 改编", "eng2", 5, 22, "queued",
             "Although candidates often spend far too long on a single difficult item, the time already invested is a textbook example of a sunk cost. Candidates who set a stop-loss threshold—five minutes for fill-in items, fifteen for full calculations—tend to finish more of the paper. The concession is obvious: abandoning a question feels like losing points, however a strict pacing rule protects the highest-value items later in the exam.",
             [
                 {"sentence": "Although candidates often spend far too long on a single difficult item, the time already invested is a textbook example of a sunk cost.",
                  "analysis": "Although 引导让步状语从句，主句为 the time already invested is an example；invested 为后置定语。",
                  "key_points": ["Although 让步后主句是重心", "already invested 过去分词后置定语"]},
                 {"sentence": "The concession is obvious: abandoning a question feels like losing points, however a strict pacing rule protects the highest-value items later in the exam.",
                  "analysis": "冒号后解释 concession；however 转折引出作者真正立场：pacing rule protects...。",
                  "key_points": ["however 后才是主张", "protect 与 feels like 形成对比"]},
             ],
             [{"step": "让步转折", "summary": "Although 让步 → 主句止损线有效；however 转折强调守时保护高分题。"},
              {"step": "态度判断", "summary": "作者支持设定止损阈值。"}],
             [{"option": "C", "type": "因果倒置", "note": "把完成度高归因于题目简单，原文归因于止损规则。"},
              {"option": "D", "type": "无中生有", "note": "原文没有比较不同科目的难度。"}]),
            ("read_eng1_1", "When Automation Compromises Craft", "Harvard Business Review · 2025 改编", "eng1", 5, 20, "reading",
             "As automated tools account for a growing share of intellectual labor, critics harbor doubts that effortless output may compromise deep judgment. Scholars who frame mastery in terms of struggle argue that friction is not a flaw to be eliminated; rather, it checks superficial fluency and yields durable insight that remains critical to original scholarship.",
             [
                 {"sentence": "Scholars who frame mastery in terms of struggle argue that friction is not a flaw to be eliminated; rather, it checks superficial fluency and yields durable insight.",
                  "analysis": "主干 Scholars argue that...；who 引导定语从句修饰 Scholars；分号后 rather 引出正面立场，checks 与 yields 为并列谓语。",
                  "key_points": ["frame ... in terms of 把……表述为", "check 在此为动词“遏制”", "yield 为“产生”"]},
             ],
             [{"step": "识别批评立场", "summary": "自动化减少阻力，可能削弱深度判断。"},
              {"step": "把握转折核心", "summary": "适度阻力能遏制虚假流畅感并催生持久洞见。"}],
             [{"option": "A", "type": "偷换概念", "note": "将适度认知阻力偷换为低效重复劳动。"},
              {"option": "B", "type": "态度反转", "note": "原文作者对盲目消除阻力持审慎批判态度。"}]),
            ("read_eng1_2", "Memory Consolidation and Deliberate Rest", "Nature Reviews · 2024 改编", "eng1", 4, 18, "queued",
             "Although ambitious candidates often equate longer hours with higher yields, cognitive evidence credits genuine retention in large measure to deliberate rest. Without periodic consolidation, working memory becomes saturated, leaving learners vulnerable to subtle traps even when they recognize familiar terms with reserve.",
             [
                 {"sentence": "Although ambitious candidates often equate longer hours with higher yields, cognitive evidence credits genuine retention in large measure to deliberate rest.",
                  "analysis": "Although 引导让步状语从句，主句主干 evidence credits retention to rest；in large measure 为方式状语“在很大程度上”。",
                  "key_points": ["credit A to B 把 A 归功于 B", "in large measure 在很大程度上"]},
             ],
             [{"step": "让步对比", "summary": "长时间堆积并不等同于高产出。"},
              {"step": "因果结论", "summary": "刻意休息是记忆巩固的关键条件。"}],
             [{"option": "C", "type": "绝对化表述", "note": "将“在很大程度上”夸大为“唯一因素”。"},
              {"option": "D", "type": "无中生有", "note": "未提及具体睡眠小时数对比实验。"}]),
        ]
        for rid, title, src, et, diff, mins, status, content, sent_an, logic, distract in readings:
            _insert_ignore(con, "english_reading_items", {
                "id": rid, "user_id": DEMO_USER_ID, "title": title, "source_label": src,
                "eng_type": et, "difficulty_stars": diff, "est_minutes": mins,
                "status": status, "content_en": content,
                "sentence_analysis_json": _j(sent_an), "logic_map_json": _j(logic),
                "distractor_notes_json": _j(distract),
            })

        subjectives = [
            ("sub_eng_trans_1", "eng_trans", "2025 英语二翻译真题段落", "Research shows that the course of memory consolidation is subject to sleep quality...", 9.5,
             [{"point": "词义准确", "score": 4.0, "max": 5}, {"point": "主干通顺", "score": 3.5, "max": 5}, {"point": "语境衔接", "score": 2.0, "max": 5}],
             "整体准确；course 译为“过程”而非“课程”，minute 漏译“细微的”。", f"{_d(-5)}T16:00:00+08:00"),
            ("sub_eng_essay_1", "eng_essay", "图表作文：大学生阅读时长变化", "The chart illustrates the change in college students' reading time from 2020 to 2025...", 12.5,
             [{"point": "内容要点", "score": 5.0, "max": 7}, {"point": "结构衔接", "score": 4.0, "max": 6}, {"point": "语言准确", "score": 3.5, "max": 7}],
             "数据描述完整；第二段原因分析单薄，建议补一条对照数据；避免模板句堆砌。", f"{_d(-4)}T17:00:00+08:00"),
            ("sub_pol_essay_1", "pol_essay", "分析题：新发展理念的内在联系", "新发展理念是一个系统的理论体系，创新、协调、绿色、开放、共享相互贯通...", 32.0,
             [{"point": "原理定位", "score": 12.0, "max": 15}, {"point": "材料结合", "score": 11.0, "max": 20}, {"point": "逻辑表达", "score": 9.0, "max": 15}],
             "原理定位准确；材料结合不足，需每点配一句材料转述。", f"{_d(-2)}T21:30:00+08:00"),
            ("sub_major_essay_1", "major_essay", "408 简答：进程同步与互斥的区别", "互斥是竞争关系，同步是协作关系；互斥信号量初值通常为 1，同步信号量初值取决于资源数...", 11.0,
             [{"point": "采分点覆盖", "score": 5.0, "max": 6}, {"point": "举例说明", "score": 3.0, "max": 5}, {"point": "语言简洁", "score": 3.0, "max": 4}],
             "定义准确；缺少生产者-消费者例子，补一句即可满分。", f"{_d(-3)}T18:00:00+08:00"),
            ("sub_reexam_code_1", "major_code", "复试机试：最短路径与拓扑排序综合题", "def shortest_path(graph, src): ...", 72.0,
             [{"point": "算法正确性", "score": 35.0, "max": 40}, {"point": "复杂度分析", "score": 20.0, "max": 30}, {"point": "代码规范", "score": 17.0, "max": 30}],
             "Dijkstra 实现正确；未说明堆优化复杂度 O((V+E)logV)，变量命名可更清晰。", f"{_d(-7)}T15:20:00+08:00"),
        ]
        for sid, subj, title, user_input, est, rubric, fb, ts in subjectives:
            _insert_ignore(con, "subjective_submissions", {
                "id": sid, "user_id": DEMO_USER_ID, "subject": subj, "prompt_title": title,
                "user_input": user_input, "media_refs_json": "[]", "estimated_score": est,
                "rubric_breakdown_json": _j(rubric), "annotated_feedback_md": fb, "created_at": ts,
            })

        imports = [
            ("imp_1", "数据结构高分笔记_第6章_树与图.pdf", "pdf_text", "ready", 18, "e_per_major_ds_import", f"{_d(-8)}T10:00:00+08:00"),
            ("imp_2", "408_操作系统真题解析_2020-2025.pdf", "pdf_ocr", "compiling", 0, None, f"{_d(-1)}T14:00:00+08:00"),
        ]
        for iid, fname, mode, status, nodes_count, entry_id, ts in imports:
            _insert_ignore(con, "major_doc_imports", {
                "id": iid, "user_id": DEMO_USER_ID, "filename": fname, "extract_mode": mode,
                "status": status, "compiled_nodes_count": nodes_count,
                "personal_ukb_entry_id": entry_id, "created_at": ts,
            })

        sessions = [
            ("ex_stage_gate_1", "stage_gate", "数学二阶段门禁", "normal_study", 68.0, 120,
             [72, 68, 64, 70, 66, 60, 62, 58, 55, 65], 1,
             {"pass_hint": 65, "note": "触发阶段门禁建议值，补二重积分专项 6 题"}, f"{_d(-5)}T10:00:00+08:00"),
            ("ex_mock_single_1", "mock_single", "数学二全真限时", "mock_exam_strict", 112.0, 180,
             [70, 72, 68, 65, 64, 60, 62, 59, 64, 66, 61, 58, 62, 64, 60, 55, 52, 58], 2,
             {"objective_score": 72, "subjective_score": 40, "stoploss_note": "选择填空卡题 2 次"}, f"{_d(-2)}T08:30:00+08:00"),
            ("ex_mock_full_1", "mock_full", "四科全真模考", "mock_exam_strict", 328.0, 480,
             [70] * 24, 3,
             {"math": 112, "eng": 68, "pol": 66, "major": 82, "note": "数学二用时超 8 分钟"}, f"{_d(-1)}T08:30:00+08:00"),
            ("ex_reexam_sim_1", "reexam_sim", "综合面试压力模拟", "normal_study", 76.0, 40,
             [80, 78, 76, 74, 72, 70, 76, 74], 0,
             {"interviewer": "复试面试官", "questions": ["讲一个你做过的项目", "为什么报考本专业", "操作系统中进程与线程区别"]},
             f"{_d(-7)}T15:00:00+08:00"),
        ]
        for sid, kind, subj, preset, score, dur, heat, alerts, summary, ts in sessions:
            _insert_ignore(con, "exam_sessions", {
                "id": sid, "user_id": DEMO_USER_ID, "exam_kind": kind, "subject": subj,
                "blind_preset": preset, "total_score": score, "duration_minutes": dur,
                "pacing_heatmap_json": _j(heat), "stoploss_alerts_count": alerts,
                "summary_json": _j(summary), "created_at": ts,
            })

        _insert_ignore(con, "agent_runs_and_staging", {
            "run_id": "run_seed_demo_001", "user_id": DEMO_USER_ID, "agent_role": "math_tutor",
            "adapter_backend": "demo", "zcode_session_id": "", "zcode_trace_id": "",
            "compiled_context_hash": "", "blind_preset": "normal_study",
            "evolution_candidates_json": "[]", "status": "ok", "created_at": f"{_d(-1)}T22:00:00+08:00",
        })
        con.commit()
    finally:
        con.close()


# ===================================================================== UKB 种子
def _seed_entry(db_path: Path, payload: dict, *, status: str = "active",
                submitter: str = "seed:public") -> str:
    entry_id = payload.get("entry_id")
    con = open_ukb(db_path, readonly=False)
    try:
        if entry_id and con.execute("SELECT 1 FROM entry WHERE entry_id=?", (entry_id,)).fetchone():
            return entry_id
        existing = None
        if payload.get("entry_key"):
            existing = W._find_by_entry_key(con, payload["entry_key"])
        if existing:
            return existing
    finally:
        con.close()
    res = W.commit_entry(db_path, payload, status="trial", submitter=submitter, channel="import")
    if status != "trial":
        W.promote_entry(db_path, res["entry_id"], status=status, actor=submitter,
                        note="demo seed published" if status == "active" else status)
    return res["entry_id"]


def _src(source_type_id: str, title: str, locator: str, role: str = "supports") -> dict:
    return {"source_type_id": source_type_id, "title": title, "locator": locator, "role": role}


def seed_public_ukb(db_path: Path) -> None:
    pack = load_domain_pack()
    init_ukb_database(db_path, pack)

    def P(entry_id, type_id, title, fields, category, sources, *, domain=None, conditions=None, topic=None):
        tags = [{"facet": "category", "tag": category}]
        if domain:
            tags.append({"facet": "domain", "tag": domain})
        if topic:
            tags.append({"facet": "topic", "tag": topic})
        payload = {
            "entry_id": entry_id, "type_id": type_id, "title": title, "fields": fields,
            "tags": tags, "sources": sources,
        }
        if conditions:
            payload["conditions"] = conditions
        return _seed_entry(db_path, payload, status="active", submitter="seed:public")

    # rules（始终可见）
    P("e_pub_rule_source", "rule", "考情数字必须带官方出处",
      {"statement": "涉及分数线、招生名额、复试比、政策条文时必须给出 source_ref；无出处时明确说明暂无官方数据，请以目标校研招网为准。",
       "rationale": "考情高时效且影响择校决策，未溯源数字不得进入回答。"},
      "rules", [_src("official_admission_notice", "研招网 2027 硕士招生考试公告", "研招网-2027-招考公告")],
      domain="macro_policy", topic="source_trace_rule")
    P("e_pub_rule_stoploss", "rule", "数学选填单题止损 5 分钟",
      {"statement": "数学选择填空单题超过 5 分钟没有明确突破口就标记跳过，先拿稳会做的分，最后回头补。",
       "rationale": "沉没成本止损策略，参考 advisory_thresholds.math_stoploss_minutes。"},
      "rules", [_src("knowledge_entry", "研途教研组止损规则", "yantu-rules-stoploss")],
      domain="math2", topic="stoploss")
    P("e_pub_rule_blind", "checklist", "全真模考双盲隔离检查清单",
      {"title": "模考双盲隔离", "items": ["屏蔽考纲知识卡", "屏蔽真题解析", "屏蔽模板与病灶", "仅保留规则与审题提示"]},
      "rules", [_src("knowledge_entry", "研途双盲模式规范", "yantu-rules-blind")],
      domain="macro_policy", topic="blind_exam")

    # memory（模考屏蔽）
    P("e_pub_mem_limit", "failure_pattern", "洛必达未验极限类型",
      {"signature": "看到分式极限直接求导套洛必达", "causes": ["未先判断是否为 0/0 或 ∞/∞ 型", "忽略分母为零的定义域限制"],
       "fixes": ["先写定义域与未定式类型", "优先等价无穷小替换乘除因子", "最后回代验证"]},
      "memory", [_src("error_diagnosis", "历年错题断面统计", "yantu-error-diagnosis-limit")],
      domain="math2", topic="limit")
    P("e_pub_mem_eng_distractor", "lesson", "英语阅读干扰项四件套",
      {"context": "阅读选择题定位正确仍选错", "risk": "偷换概念、过度推断、无中生有、因果倒置", "fix": "回原文逐句核对主语与程度词，标记绝对化选项"},
      "memory", [_src("past_exam_paper", "英语二历年阅读干扰项分析", "yantu-eng-distractor")],
      domain="eng2", topic="reading")

    # syllabus（模考屏蔽）
    P(PUBLIC_SYLLABUS_ENTRY_ID, "definition", "极限与等价无穷小",
      {"term": "等价无穷小", "definition": "当 x→0 时，若 lim α/β=1，则称 α 与 β 为等价无穷小；乘除因子可直接替换，加减需谨慎。常见：sin x~x、ln(1+x)~x、1-cos x~x²/2。",
       "exam_cycle": 2027},
      "syllabus", [_src("official_syllabus", "2027 考研数学二考试大纲", "2027-math2-syllabus-limit")],
      domain="math2", topic="limit", conditions=[{"key": "exam_cycle", "op": "eq", "value": 2027}])
    P("e_pub_syl_math_derivative", "definition", "中值定理与辅助函数构造",
      {"term": "罗尔定理", "definition": "若 f 在 [a,b] 连续、(a,b) 可导且 f(a)=f(b)，则存在 ξ∈(a,b) 使 f'(ξ)=0；结论出现 f'+g(x)f 形式时考虑乘积分因子 e^{∫g}。",
       "exam_cycle": 2027},
      "syllabus", [_src("official_syllabus", "2027 考研数学二考试大纲", "2027-math2-syllabus-derivative")],
      domain="math2", topic="derivative", conditions=[{"key": "exam_cycle", "op": "eq", "value": 2027}])
    P("e_pub_syl_math_integral", "definition", "定积分换元与反常积分敛散性",
      {"term": "反常积分", "definition": "无穷区间或无界函数积分；判断敛散性常用比较判别法、p 积分基准与等价无穷小替换。",
       "exam_cycle": 2027},
      "syllabus", [_src("official_syllabus", "2027 考研数学二考试大纲", "2027-math2-syllabus-integral")],
      domain="math2", topic="integral", conditions=[{"key": "exam_cycle", "op": "eq", "value": 2027}])
    P("e_pub_syl_math_double", "procedure", "二重积分极坐标定限",
      {"goal": "把直角坐标二重积分转换为极坐标并按区域定限",
       "steps": ["画区域草图", "从原点发射线找 θ 范围", "同一条射线上找穿入/穿出曲线定 r 范围", "面积元 dxdy = r dr dθ"],
       "pitfalls": ["遗漏雅可比因子 r", "θ 与 r 定限顺序混乱", "区域边界不完整"]},
      "syllabus", [_src("official_syllabus", "2027 考研数学二考试大纲", "2027-math2-syllabus-double")],
      domain="math2", topic="double_integral", conditions=[{"key": "exam_cycle", "op": "eq", "value": 2027}])
    P("e_pub_syl_math_series", "definition", "幂级数收敛半径与和函数",
      {"term": "收敛半径", "definition": "对 ∑a_n(x-x0)^n，R=1/limsup|a_n|^(1/n)；先求 R 再分别检查两端点敛散性，和函数可用逐项求导/积分法。",
       "exam_cycle": 2027},
      "syllabus", [_src("official_syllabus", "2027 考研数学二考试大纲", "2027-math2-syllabus-series")],
      domain="math2", topic="series", conditions=[{"key": "exam_cycle", "op": "eq", "value": 2027}])
    P("e_pub_syl_eng_long", "procedure", "长难句主干切分与指代追踪",
      {"goal": "在 20 秒内找到英语长难句主干并确定指代对象",
       "steps": ["划掉介词短语与从句", "标出谓语动词锁定主干", "回溯代词最近且语法语义匹配的先行词", "用连接词核对逻辑"],
       "pitfalls": ["被插入语带偏", "指代回溯过远", "把同位语当主干"]},
      "syllabus", [_src("official_syllabus", "2027 考研英语二考试大纲", "2027-eng2-syllabus-long")],
      domain="eng2", topic="long_sentence", conditions=[{"key": "exam_cycle", "op": "eq", "value": 2027}])
    P("e_pub_syl_eng_poly", "definition", "熟词僻义与语境义判断",
      {"term": "熟词僻义", "definition": "考研高频词在特定语境下的第二义项，如 address v.处理、course n.过程、novel adj.新颖的、minute adj.细微的、subject v.使遭受。",
       "exam_cycle": 2027},
      "syllabus", [_src("official_syllabus", "2027 考研英语二考试大纲词汇附表", "2027-eng2-syllabus-poly")],
      domain="eng2", topic="polysemy", conditions=[{"key": "exam_cycle", "op": "eq", "value": 2027}])
    P("e_pub_syl_pol_hat", "definition", "帽子题定位词对照：根本·首要·本质·核心",
      {"term": "帽子题", "definition": "政治选择题中同一知识点对应不同定位词的易混题。根本/首要/本质/核心/关键需按题干限定词逐一比对，常见混淆：根本=根基性，首要=排在第一位，本质=区别于其他事物的内在规定性。",
       "exam_cycle": 2027},
      "syllabus", [_src("official_syllabus", "2027 考研政治考试大纲", "2027-pol-syllabus-hat")],
      domain="politics", topic="hat", conditions=[{"key": "exam_cycle", "op": "eq", "value": 2027}])
    P("e_pub_syl_pol_maoyuan", "definition", "唯物辩证法三大规律与时政映射",
      {"term": "对立统一规律", "definition": "矛盾是事物发展的根本动力；分析题需按“原理定位—材料对应—方法论”三步展开。",
       "exam_cycle": 2027},
      "syllabus", [_src("official_syllabus", "2027 考研政治考试大纲", "2027-pol-syllabus-maoyuan")],
      domain="politics", topic="maoyuan", conditions=[{"key": "exam_cycle", "op": "eq", "value": 2027}])
    P("e_pub_syl_pol_shigang", "definition", "重要会议与时间线节点",
      {"term": "史纲时间线", "definition": "按时间顺序串联重要会议与结论，防止时间错位与会议混淆；常考节点包括八七会议、遵义会议、七届二中全会等。",
       "exam_cycle": 2027},
      "syllabus", [_src("official_syllabus", "2027 考研政治考试大纲", "2027-pol-syllabus-shigang")],
      domain="politics", topic="shigang", conditions=[{"key": "exam_cycle", "op": "eq", "value": 2027}])
    P("e_pub_syl_major_os", "definition", "进程调度与同步互斥",
      {"term": "时间片轮转", "definition": "时间片过小切换开销大吞吐下降；过大退化为先来先服务响应变慢。互斥初值通常为 1，同步按资源数设定。",
       "exam_cycle": 2027},
      "syllabus", [_src("official_syllabus", "2027 考研计算机 408 考试大纲", "2027-408-syllabus-os")],
      domain="major_408", topic="os", conditions=[{"key": "exam_cycle", "op": "eq", "value": 2027}])
    P("e_pub_syl_major_net", "definition", "TCP 拥塞控制与可靠传输",
      {"term": "拥塞控制", "definition": "慢开始、拥塞避免、快重传、快恢复；发送窗口取拥塞窗口与接收窗口的较小值。",
       "exam_cycle": 2027},
      "syllabus", [_src("official_syllabus", "2027 考研计算机 408 考试大纲", "2027-408-syllabus-net")],
      domain="major_408", topic="net", conditions=[{"key": "exam_cycle", "op": "eq", "value": 2027}])
    P("e_pub_syl_major_ds", "definition", "树与图的遍历及复杂度分析",
      {"term": "拓扑排序", "definition": "有向无环图的拓扑序列不唯一；DFS 与 BFS 遍历复杂度均为 O(V+E)，邻接矩阵为 O(V²)。",
       "exam_cycle": 2027},
      "syllabus", [_src("official_syllabus", "2027 考研计算机 408 考试大纲", "2027-408-syllabus-ds")],
      domain="major_408", topic="ds", conditions=[{"key": "exam_cycle", "op": "eq", "value": 2027}])

    # exams（提示与模考屏蔽）
    P(PUBLIC_EXAMS_ENTRY_ID, "case", "2026 数学二真题第 18 题：二重积分极坐标定限",
      {"summary": "2026 年数学二第 18 题考二重积分极坐标转换，区域为第一象限单位圆扇形，失分点集中在漏雅可比因子 r 与定限顺序。",
       "exam_cycle": 2027, "difficulty": 4, "solution_outline": ["画区域", "定 θ 与 r", "合计被积函数", "校验面积元"]},
      "exams", [_src("past_exam_paper", "2026 年全国硕士研究生招生考试数学二真题", "2026-math2-paper-q18")],
      domain="math2", topic="double_integral", conditions=[{"key": "exam_cycle", "op": "eq", "value": 2027}])
    P(PUBLIC_EXPIRED_ENTRY_ID, "case", "2024 考季旧版政策：数学二多元函数微分管线",
      {"summary": "2024 考季旧版政策与题量分布，已被 2027 考纲替代，仅作历史留存。", "exam_cycle": 2024},
      "exams", [_src("official_syllabus", "2024 考研数学二考试大纲", "2024-math2-syllabus-old")],
      domain="math2", topic="old_policy", conditions=[{"key": "exam_cycle", "op": "eq", "value": 2024}])
    P("e_pub_exam_eng_2026", "case", "2026 英语二阅读 Text2 干扰项拆解",
      {"summary": "Text2 第 28 题 C 项用偷换概念把 retrieval practice 换成反复重读；D 项无中生有引入数字笔记损害记忆。", "exam_cycle": 2027},
      "exams", [_src("past_exam_paper", "2026 年全国硕士研究生招生考试英语二真题", "2026-eng2-paper-text2")],
      domain="eng2", topic="reading", conditions=[{"key": "exam_cycle", "op": "eq", "value": 2027}])
    P("e_pub_exam_pol_2026", "case", "2026 政治多选第 22 题：帽子题定位词",
      {"summary": "新增发展理念多选，通过 4 个定位词混搭考查，A/B 双轨排雷先查表述正确但无关项。", "exam_cycle": 2027},
      "exams", [_src("past_exam_paper", "2026 年全国硕士研究生招生考试政治真题", "2026-pol-paper-q22")],
      domain="politics", topic="hat", conditions=[{"key": "exam_cycle", "op": "eq", "value": 2027}])

    # templates（费曼与模考屏蔽）
    P("e_pub_tpl_math_variant", "template", "数学 L1-L3 变式出题骨架",
      {"content": "L1 同构：只换数字与符号；L2 陷阱微调：加入定义域/分母为零/分类讨论陷阱；L3 跨章迁移：与几何或专业课模型连接。",
       "placeholders": ["核心公式", "原题条件", "陷阱点"], "usage": "错题二刷与阶段专项出题"},
      "templates", [_src("knowledge_entry", "研途变式题骨架模板", "yantu-template-math-variant")],
      domain="math2", topic="variant")
    P("e_pub_tpl_eng_essay", "template", "英语作文去撞车功能段骨架",
      {"content": "现象句 + 对照数据句 + 原因双维度句 + 建议句；避免万能模板句堆砌，每段至少一处具体语境词。",
       "placeholders": ["图表对象", "数据对比", "原因一", "原因二"], "usage": "英一/英二作文批改"},
      "templates", [_src("knowledge_entry", "研途英语写作功能段模板", "yantu-template-eng-essay")],
      domain="eng2", topic="essay")

    # references（始终可溯源）
    P("e_pub_ref_math2_syllabus", "reference", "2027 数学二考试大纲原文",
      {"citation": "教育部教育考试院. 2027 年全国硕士研究生招生考试数学考试大纲（数学二）[Z]. 2026.",
       "locator": "https://yz.chsi.com.cn/2027-math2-syllabus"},
      "references", [_src("official_syllabus", "中国研究生招生信息网 2027 数学二大纲", "https://yz.chsi.com.cn/2027-math2-syllabus")],
      domain="math2", topic="syllabus_ref")
    P("e_pub_ref_school_zju", "reference", "浙江大学 2027 硕士招生目录与近三年复试线",
      {"citation": "浙江大学研究生招生网. 2027 年硕士研究生招生专业目录[EB/OL]. 2026.",
       "facts": "2025 复试线 350；2026 358；2027 365（均为官方公告，详见 admission_yearly_facts）"},
      "references", [_src("official_admission_notice", "浙江大学研究生招生网 2027 招生目录", "http://www.grs.zju.edu.cn/2027-zs")],
      domain="macro_policy", topic="zju_admission", conditions=[{"key": "exam_cycle", "op": "eq", "value": 2027}])
    P("e_pub_ref_408_syllabus", "reference", "2027 计算机学科专业基础 408 考试大纲",
      {"citation": "教育部教育考试院. 2027 年全国硕士研究生招生考试计算机学科专业基础考试大纲[Z]. 2026.",
       "locator": "https://yz.chsi.com.cn/2027-408-syllabus"},
      "references", [_src("official_syllabus", "中国研究生招生信息网 2027 408 大纲", "https://yz.chsi.com.cn/2027-408-syllabus")],
      domain="major_408", topic="syllabus_ref")


def seed_personal_ukb(db_path: Path, user_id: str = DEMO_USER_ID) -> None:
    pack = load_domain_pack()
    init_ukb_database(db_path, pack)

    def P(entry_id, type_id, title, fields, category, tags_extra, sources, *, conditions=None, status="active"):
        tags = [{"facet": "category", "tag": category}] + tags_extra
        payload = {
            "entry_id": entry_id, "type_id": type_id, "title": title, "fields": fields,
            "tags": tags, "sources": sources,
        }
        if conditions:
            payload["conditions"] = conditions
        return _seed_entry(db_path, payload, status=status, submitter="seed:personal")

    # 个人教学规则
    P(PERSONAL_RULE_PINNED_ID, "rule", "动笔前先写定义域与适用前提",
      {"statement": "每道数学题动笔前先写出定义域、分母不为零与定理适用前提，再进入计算。",
       "rationale": "该生高频病灶集中在边界条件与分母为零，先写前提可显著降低断点。"},
      "rules",
      [{"facet": "domain", "tag": "math2"}, {"facet": "rule_state", "tag": "pinned"}, {"facet": "consumer", "tag": "math_tutor"}],
      [_src("error_diagnosis", "个人错题断点统计", "user-error-breakpoint-001")])
    P("e_per_rule_diagnose", "rule", "每道错题必须写断点诊断",
      {"statement": "录入错题时必须填写“具体卡在哪一步”的断点诊断，不允许只抄标准答案。"},
      "rules",
      [{"facet": "domain", "tag": "math2"}, {"facet": "consumer", "tag": "grader"}],
      [_src("error_diagnosis", "晚间复盘共识", "user-review-consensus-002")])
    P("e_per_rule_night_review", "rule", "复盘先写一个明日最小动作",
      {"statement": "晚间复盘只写一个明天起床后 15 分钟内能完成的最小动作，避免宏大计划导致拖延。",
       "rationale": "待三轮独立验证后转为生效规则。"},
      "rules",
      [{"facet": "domain", "tag": "macro_policy"}, {"facet": "consumer", "tag": "planner"}],
      [_src("feynman_transcript", "个人复盘对话记录", "user-review-trial-003")],
      status="trial")

    # 个人病灶与主题卡（道 / 术 / 戒）
    P("e_per_mem_breakpoint_limit", "failure_pattern", "分式极限忘记查分母为零",
      {"signature": "看到分式极限直接套洛必达或约分，未先讨论分母为零", "causes": ["定义域前提缺失", "未判未定式类型"],
       "fixes": ["先写分母不为零", "判断 0/0 或 ∞/∞", "约分后回代验证"], "mechanism_anchor": "cog:boundary_condition_audit"},
      "memory",
      [{"facet": "domain", "tag": "math2"}, {"facet": "topic", "tag": "limit"}, {"facet": "method", "tag": "boundary_check"}],
      [_src("error_diagnosis", "个人错题 err_math_limit", "user-error-math-limit")])
    P("e_per_topic_limit_method", "procedure", "分式求极限四步卡",
      {"goal": "稳定拿下分式极限题并避免定义域疏漏",
       "steps": ["写分母不为零", "判断未定式类型", "优先等价无穷小替换乘除因子", "必要时洛必达并回代验证"],
       "pitfalls": ["直接求导不验类型", "约分后忽略原定义域"], "mechanism_anchor": "cog:boundary_condition_audit"},
      "syllabus",
      [{"facet": "domain", "tag": "math2"}, {"facet": "topic", "tag": "limit"}, {"facet": "method", "tag": "checklist"}],
      [_src("designated_textbook", "高等数学同济版上册", "textbook-tongji-ch1")])
    P("e_per_topic_double_insight", "lesson", "极坐标定限的几何面积直觉",
      {"context": "二重积分极坐标定限总写反", "risk": "遗漏 r 或 θ 范围不完整",
       "fix": "先画区域，用“射线穿入穿出”定 r，用“原点扫过”定 θ，面积元必带 r。", "mechanism_anchor": "math:dual_representation_transform"},
      "memory",
      [{"facet": "domain", "tag": "math2"}, {"facet": "topic", "tag": "double_integral"}, {"facet": "method", "tag": "geometric"}],
      [_src("feynman_transcript", "费曼记录 fey_2", "user-feynman-double-002")])
    P("e_per_eng_reading_stop", "procedure", "英语阅读单篇限时止损",
      {"goal": "把英语阅读单篇控制在 18 分钟内", "steps": ["先读题干定位词", "超 18 分钟标记跳过", "先保主旨题与细节定位题"], "pitfalls": ["逐词翻译耗时间"]},
      "syllabus",
      [{"facet": "domain", "tag": "eng2"}, {"facet": "topic", "tag": "reading"}],
      [_src("verified_mock_run", "英语二模考 id ex_mock_full_1", "user-mock-eng-001")])
    P("e_per_major_ds_import", "document", "数据结构高分笔记 第6章 树与图（编译产物）",
      {"summary": "个人导入教材第 6 章编译为 18 个知识节点：树的遍历、线索树、AVL、图遍历、拓扑排序、最短路径等。",
       "source_file": "数据结构高分笔记_第6章_树与图.pdf", "compiled_nodes": 18},
      "references",
      [{"facet": "domain", "tag": "major_408"}, {"facet": "topic", "tag": "ds"}],
      [_src("designated_textbook", "数据结构高分笔记第 6 章", "pdf-data-structure-ch6")])

    con = open_ukb(db_path, readonly=False)
    try:
        con.execute("PRAGMA foreign_keys = ON")
        now = "2026-12-24T02:00:00+00:00"
        # ukb_topic_state 三柱
        states = [
            ("e_per_topic_limit_method", "分式求极限四步卡", "math2", "method", "cog:boundary_condition_audit", 2, 3, 0, 0),
            ("e_per_topic_double_insight", "极坐标定限的几何面积直觉", "math2", "insight", "math:dual_representation_transform", 1, 2, 1, 0),
            ("e_per_mem_breakpoint_limit", "分式极限忘记查分母为零", "math2", "pitfall", "cog:boundary_condition_audit", 0, 2, 1, 0),
            ("e_per_eng_reading_stop", "英语阅读单篇限时止损", "eng2", "method", "", 1, 1, 0, 0),
            ("e_per_rule_diagnose", "每道错题必须写断点诊断", "math2", "insight", "", 1, 1, 0, 0),
        ]
        for eid, slug, dom, pillar, anchor, vcount, helped, bmiss, needs in states:
            if con.execute("SELECT 1 FROM ukb_topic_state WHERE entry_id=?", (eid,)).fetchone():
                continue
            verified = [f"seed_verify_{i}" for i in range(vcount)]
            con.execute(
                """INSERT INTO ukb_topic_state(entry_id,topic_slug,domain,pillar,mechanism_anchor,
                       superseded_by,verified_tasks_json,helped_count,boundary_miss_count,
                       recent_outcomes_json,needs_boundary_split,updated_at)
                   VALUES (?,?,?,?,?,NULL,?,?,?,?,?,?)""",
                (eid, slug, dom, pillar, anchor, _j(verified), helped, bmiss, "[]", needs, now),
            )
        con.commit()
    finally:
        con.close()

    # 未销项盲区（幂等：按 title 判断）
    existing_gaps = {g["title"] for g in G.list_gaps(db_path)}
    if PERSONAL_GAP_TITLE not in existing_gaps:
        G.upsert_gap(db_path, {
            "domain": "math2", "gap_kind": "blocker", "title": PERSONAL_GAP_TITLE,
            "goal": "任何分式极限先讨论分母为零并说明函数定义域",
            "missing_mechanism": "直接套洛必达，未先检查分母为零与未定式类型",
            "tried_and_observed": ["直接对分子分母求导并代入 x=1", "隐藏断点：无意识忽略原定义域"],
            "mechanism_anchor": "", "source_locators": ["user-error-math-limit"],
            "topic_slug": "分式求极限未讨论分母为零",
        }, submitter="seed:personal")
        G.upsert_gap(db_path, {
            "domain": "math2", "gap_kind": "blocker", "title": "分式求极限未讨论分母为零",
            "goal": "巩固分母为零核查", "missing_mechanism": "定义域核查顺序未固化",
            "topic_slug": "分式求极限未讨论分母为零",
        }, submitter="seed:personal")
    if "极坐标交换积分次序定限混乱" not in existing_gaps:
        G.upsert_gap(db_path, {
            "domain": "math2", "gap_kind": "precision_or_insight",
            "title": "极坐标交换积分次序定限混乱",
            "goal": "交换积分次序时先画区域再定限",
            "missing_mechanism": "X 型与 Y 型区域转换时上下限写反",
            "mechanism_anchor": "math:dual_representation_transform",
            "topic_slug": "极坐标交换积分次序定限混乱",
        }, submitter="seed:personal")

    # L3 原理桥：双域点火 active + 单域 candidate
    G.register_bridge_binding(
        db_path, mechanism_anchor="strat:sunk_cost_stop_loss", spoke_domain="math2",
        ref_id="e_per_topic_limit_method", pillar="method", title="数学选填单题止损 5 分钟",
        summary_hint="超过 5 分钟无突破口就标记跳过", locator="personal_kb:method:stoploss",
        actor="seed:personal",
    )
    G.register_bridge_binding(
        db_path, mechanism_anchor="strat:sunk_cost_stop_loss", spoke_domain="eng2",
        ref_id="e_per_eng_reading_stop", pillar="method", title="英语阅读单篇限时止损",
        summary_hint="单篇 18 分钟超时先做标记跳过", locator="personal_kb:method:eng_stop",
        actor="seed:personal",
    )
    G.register_bridge_binding(
        db_path, mechanism_anchor="cog:active_retrieval_vs_fluency", spoke_domain="math2",
        ref_id="e_per_topic_double_insight", pillar="insight", title="费曼口述极坐标定限直觉",
        summary_hint="合上书口述射线穿入穿出", locator="personal_kb:insight:feynman",
        actor="seed:personal",
    )
    G.register_bridge_binding(
        db_path, mechanism_anchor="cog:active_retrieval_vs_fluency", spoke_domain="politics",
        ref_id="e_pub_syl_pol_hat", pillar="method", title="政治帽子题关键词盲背自测",
        summary_hint="遮住选项口述定位词", locator="public_kb:syllabus:pol_hat",
        actor="seed:personal",
    )
    G.register_bridge_binding(
        db_path, mechanism_anchor="cog:boundary_condition_audit", spoke_domain="math2",
        ref_id="e_per_mem_breakpoint_limit", pillar="pitfall", title="分式极限定义域前提核查",
        summary_hint="先查分母为零与定理前提", locator="personal_kb:pitfall:boundary",
        actor="seed:personal",
    )


def ensure_data_initialized(data_root: str | Path | None = None,
                            user_id: str = DEMO_USER_ID) -> dict:
    """启动时幂等初始化业务库与双实例 UKB 并注入演示种子。"""
    root = Path(data_root) if data_root else get_data_root()
    root.mkdir(parents=True, exist_ok=True)
    app_db = app_db_path(root)
    pub_db = public_ukb_db(root)
    per_db = personal_ukb_db(user_id, root)
    init_app_db(app_db)
    seed_app_db(app_db)
    seed_public_ukb(pub_db)
    seed_personal_ukb(per_db, user_id)
    return {
        "data_root": str(root), "app_db": str(app_db),
        "public_ukb": str(pub_db), "personal_ukb": str(per_db), "user_id": user_id,
    }


if __name__ == "__main__":  # pragma: no cover
    import sys
    target = sys.argv[1] if len(sys.argv) > 1 else None
    print(json.dumps(ensure_data_initialized(target), ensure_ascii=False, indent=2))
