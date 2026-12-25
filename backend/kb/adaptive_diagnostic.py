"""自适应知识摸底引擎（需求表 通用功能 #16）。

职责边界：
- 零外部重依赖（BND-001）：纯标准库实现 2PL 贝叶斯 EAP 能力估计、Fisher 信息选题与前置知识图谱溯源。
- 严格写安全（BND-002）：摸底薄弱点仅写入个人 UKB 的 trial / candidate 状态及 open 缺口，绝不直写 active 或公共库。
- 文案去 AI 味（BND-003）：面向考生的题目解析、水平画像与补漏建议全部采用温和通俗的中文，不泄露内部实现术语。
- 软阈值原则（BND-004）：参考 config/advisory_thresholds.json 提供温和耗时提醒与随时提前查看结果能力，不设死锁硬门禁。
"""
from __future__ import annotations

import copy
import json
import math
import os
import secrets
from collections import deque
from pathlib import Path
from typing import Any

from backend.settings import CONFIG_DIR, get_data_root
from backend.ukb_core.domain_pack import (
    load_advisory_thresholds,
    load_domain_pack,
    now_iso,
    open_ukb,
)
from backend.ukb_core.facade import KaoyanUkbFacade
from backend.ukb_core.writer import verify_audit_chain

DEFAULT_DIAGNOSTIC_BANK_PATH = CONFIG_DIR / "adaptive_diagnostic_bank.json"
ALLOWED_STAGING_STATUSES = ("trial", "candidate")

# 41 点均匀离散网格覆盖 [-3.0, +3.0]，用于无依赖精确数值积分（EAP 后验估计）
_THETA_GRID: tuple[float, ...] = tuple(round(-3.0 + 0.15 * i, 4) for i in range(41))

_DIFFICULTY_LABELS: dict[int, str] = {
    1: "入门基础",
    2: "核心巩固",
    3: "标准真题感",
    4: "综合进阶",
    5: "易错拔高",
}


class DiagnosticError(Exception):
    """自适应摸底引擎业务异常，携带稳定错误码与考生可读说明。"""

    def __init__(self, code: str, detail: str, http_status: int = 400):
        self.code = code
        self.detail = detail
        self.http_status = http_status
        super().__init__(f"{code}: {detail}")


# ===================================================================== 1. 题库与前置图谱加载/校验
class DiagnosticBank:
    """加载并校验自适应摸底题库与前置知识依赖图。"""

    def __init__(self, raw: dict[str, Any], source_path: Path | None = None):
        self.raw = raw
        self.source_path = source_path
        self.defaults: dict[str, Any] = dict(raw.get("diagnostic_defaults") or {})
        self.domains: dict[str, dict[str, Any]] = dict(raw.get("domains") or {})
        self.nodes_by_id: dict[str, dict[str, Any]] = {}
        for node in raw.get("knowledge_nodes") or []:
            nid = str(node["node_id"]).strip()
            self.nodes_by_id[nid] = dict(node)
        self.items_by_id: dict[str, dict[str, Any]] = {}
        for item in raw.get("items") or []:
            iid = str(item["item_id"]).strip()
            self.items_by_id[iid] = dict(item)

        self._children_map: dict[str, list[str]] = {nid: [] for nid in self.nodes_by_id}
        for nid, node in self.nodes_by_id.items():
            for pre in node.get("prerequisites") or []:
                if pre in self._children_map:
                    self._children_map[pre].append(nid)

    @classmethod
    def load(cls, path: str | Path | None = None) -> "DiagnosticBank":
        target = Path(path) if path else DEFAULT_DIAGNOSTIC_BANK_PATH
        if not target.is_file():
            raise DiagnosticError("BANK_NOT_FOUND", f"未找到摸底题库配置文件：{target}", http_status=500)
        try:
            raw = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise DiagnosticError("BANK_INVALID", f"摸底题库解析失败：{exc}", http_status=500) from exc
        return cls(raw, source_path=target)

    def validate(self, domain_pack: dict[str, Any] | None = None) -> list[str]:
        """全面校验题库一致性：无环前置图、受控锚点对齐、选项/答案完整、学科覆盖充足。"""
        pack = domain_pack or load_domain_pack()
        valid_domains = set((pack.get("registry") or {}).get("domains") or [])
        valid_anchors = set(((pack.get("growth_lexicon") or {}).get("controlled_mechanism_anchors") or {}).keys())
        errors: list[str] = []

        if not self.domains:
            errors.append("domains 不能为空")
        for dom in self.domains:
            if valid_domains and dom not in valid_domains:
                errors.append(f"未知学科域：{dom}")

        # 节点与 DAG 无环检查（Kahn 拓扑排序）
        in_degree: dict[str, int] = {nid: 0 for nid in self.nodes_by_id}
        for nid, node in self.nodes_by_id.items():
            anchor = str(node.get("mechanism_anchor") or "").strip()
            if anchor and anchor not in valid_anchors:
                errors.append(f"节点 {nid} 使用了未登记的锚点：{anchor}")
            for pre in node.get("prerequisites") or []:
                if pre not in self.nodes_by_id:
                    errors.append(f"节点 {nid} 引用了不存在的前置节点：{pre}")
                else:
                    in_degree[nid] += 1

        q = deque(nid for nid, deg in in_degree.items() if deg == 0)
        visited = 0
        while q:
            cur = q.popleft()
            visited += 1
            for child in self._children_map.get(cur, []):
                in_degree[child] -= 1
                if in_degree[child] == 0:
                    q.append(child)
        if visited != len(self.nodes_by_id):
            errors.append("前置知识依赖图存在循环依赖，无法完成根因回溯")

        # 题目完整性校验
        domain_item_counts: dict[str, int] = {dom: 0 for dom in self.domains}
        for iid, item in self.items_by_id.items():
            nid = str(item.get("node_id") or "")
            if nid not in self.nodes_by_id:
                errors.append(f"题目 {iid} 指向未知节点：{nid}")
            diff = int(item.get("difficulty_level") or 0)
            if diff not in (1, 2, 3, 4, 5):
                errors.append(f"题目 {iid} 难度星级越界：{diff}")
            anchor = str(item.get("mechanism_anchor") or "").strip()
            if anchor and anchor not in valid_anchors:
                errors.append(f"题目 {iid} 使用了未登记的锚点：{anchor}")
            opts = item.get("options") or []
            opt_keys = [str(o.get("key") or "") for o in opts]
            if len(opts) < 2 or len(set(opt_keys)) != len(opt_keys):
                errors.append(f"题目 {iid} 选项不完整或存在重复键")
            ans = str(item.get("answer") or "")
            if ans not in opt_keys:
                errors.append(f"题目 {iid} 答案 {ans!r} 不在选项键中")
            for opt in opts:
                tp = str(opt.get("target_prereq_node") or "").strip()
                if tp and tp not in self.nodes_by_id:
                    errors.append(f"题目 {iid} 选项 {opt.get('key')} 引用了未知前置节点：{tp}")
            for dom in item.get("domains") or []:
                if dom in domain_item_counts:
                    domain_item_counts[dom] += 1

        min_q = int(self.defaults.get("min_questions", 5))
        for dom, cnt in domain_item_counts.items():
            if cnt < min_q:
                errors.append(f"学科 {dom} 题量仅 {cnt} 道，不足最低摸底题数 {min_q}")
        return errors

    def items_for_domain(self, domain: str) -> list[dict[str, Any]]:
        return [
            item for item in self.items_by_id.values()
            if domain in (item.get("domains") or [])
        ]

    def nodes_for_domain(self, domain: str) -> list[dict[str, Any]]:
        return [
            node for node in self.nodes_by_id.values()
            if domain in (node.get("domains") or [])
        ]

    def direct_prerequisites(self, node_id: str, domain: str | None = None) -> list[str]:
        node = self.nodes_by_id.get(node_id) or {}
        pres = list(node.get("prerequisites") or [])
        if domain is None:
            return pres
        return [
            p for p in pres
            if p in self.nodes_by_id and domain in (self.nodes_by_id[p].get("domains") or [])
        ]

    def ancestors(self, node_id: str, domain: str | None = None) -> list[str]:
        """按广度优先返回所有前置祖先节点（从直接前置到最底层根基）。"""
        seen: list[str] = []
        queue = deque(self.direct_prerequisites(node_id, domain))
        while queue:
            cur = queue.popleft()
            if cur in seen:
                continue
            seen.append(cur)
            for nxt in self.direct_prerequisites(cur, domain):
                if nxt not in seen:
                    queue.append(nxt)
        return seen

    def topo_rank(self, node_ids: list[str], domain: str | None = None) -> dict[str, int]:
        """计算前置深度（越基础、越先学的节点排位越小）。"""
        depth_cache: dict[str, int] = {}

        def _depth(nid: str) -> int:
            if nid in depth_cache:
                return depth_cache[nid]
            pres = self.direct_prerequisites(nid, domain)
            d = 0 if not pres else 1 + max(_depth(p) for p in pres)
            depth_cache[nid] = d
            return d

        return {nid: _depth(nid) for nid in node_ids}

    def list_domains_summary(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for dom_id, info in self.domains.items():
            items = self.items_for_domain(dom_id)
            nodes = self.nodes_for_domain(dom_id)
            out.append({
                "domain": dom_id,
                "label": info.get("label", dom_id),
                "subject_group": info.get("subject_group", ""),
                "description": info.get("description", ""),
                "item_count": len(items),
                "node_count": len(nodes),
                "recommended_questions": f"{self.defaults.get('min_questions', 5)}–{self.defaults.get('max_questions', 8)} 题",
            })
        return out


# ===================================================================== 2. 2PL 贝叶斯 EAP 能力估计与选题
def _sigmoid(x: float) -> float:
    clamped = max(-35.0, min(35.0, x))
    return 1.0 / (1.0 + math.exp(-clamped))


def irt_prob_correct(theta: float, irt_a: float, irt_b: float) -> float:
    """2PL 模型在给定能力值 theta 下的答对概率。"""
    return _sigmoid(irt_a * (theta - irt_b))


def irt_fisher_info(theta: float, irt_a: float, irt_b: float) -> float:
    """2PL 题目在能力值 theta 处的 Fisher 信息量。"""
    p = irt_prob_correct(theta, irt_a, irt_b)
    return (irt_a ** 2) * p * (1.0 - p)


def estimate_ability_eap(
    responses: list[dict[str, Any]],
    prior_mean: float = 0.0,
    prior_sd: float = 1.0,
) -> tuple[float, float]:
    """零依赖贝叶斯 EAP 能力估计：即使全对或全错也绝不发散，返回 (theta_hat, posterior_se)。"""
    log_weights: list[float] = []
    inv_var = 1.0 / max(0.04, prior_sd ** 2)

    for theta in _THETA_GRID:
        # 高斯先验对数密度（省去常数项）
        lw = -0.5 * ((theta - prior_mean) ** 2) * inv_var
        for resp in responses:
            a = float(resp.get("irt_a", 1.25))
            b = float(resp.get("irt_b", 0.0))
            p = irt_prob_correct(theta, a, b)
            p = max(1e-9, min(1.0 - 1e-9, p))
            if resp.get("is_correct"):
                lw += math.log(p)
            else:
                lw += math.log(1.0 - p)
        log_weights.append(lw)

    max_lw = max(log_weights)
    weights = [math.exp(lw - max_lw) for lw in log_weights]
    total_w = sum(weights) or 1.0
    norm_w = [w / total_w for w in weights]

    theta_hat = sum(w * t for w, t in zip(norm_w, _THETA_GRID))
    var = sum(w * ((t - theta_hat) ** 2) for w, t in zip(norm_w, _THETA_GRID))
    se = math.sqrt(max(0.0, var))
    return round(theta_hat, 4), round(se, 4)


def theta_to_mastery_score(theta: float) -> float:
    """把能力值映射为温和直观的 0–100 掌握度参考分（区间控制在 8–96 避免极端挫败或盲目自信）。"""
    raw = 100.0 * _sigmoid(0.95 * theta)
    return round(max(8.0, min(96.0, raw)), 1)


def readiness_tier_for_theta(theta: float) -> dict[str, str]:
    """根据能力区间给出温和、不说教、零工程黑话的阶段评价。"""
    if theta < -0.65:
        return {
            "tier": "起步夯实期",
            "summary": "目前还在打底搭框架阶段，这次刚好帮你找到了最值得先补的底层环节，按顺序补牢后提分会非常明显。",
        }
    if theta < 0.2:
        return {
            "tier": "稳步进阶期",
            "summary": "对主干内容已经有初步感觉，少数关键衔接点还有点模糊，先把这些卡点理顺就能稳步上一个台阶。",
        }
    if theta < 0.95:
        return {
            "tier": "基础较扎实",
            "summary": "核心概念掌握得挺稳，接下来把精力重点放在易混边界、综合题型和做题节奏上，提升空间很清晰。",
        }
    return {
        "tier": "具备拔高潜力",
        "summary": "整体底子很扎实，可以直接对照高频真题变式和易错陷阱做拔高训练，保持手感即可。",
    }


def _select_next_item(
    bank: DiagnosticBank,
    domain: str,
    theta: float,
    responses: list[dict[str, Any]],
    prereq_probe_queue: list[dict[str, str]],
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """结合 Fisher 信息量与前置薄弱根因队列，挑选下一道最具诊断价值的题目。"""
    asked_ids = {str(r["item_id"]) for r in responses}
    candidates = [it for it in bank.items_for_domain(domain) if it["item_id"] not in asked_ids]
    if not candidates:
        return None, {"strategy": "exhausted"}

    # 统计每个知识节点作答情况
    node_attempts: dict[str, int] = {}
    node_passed: set[str] = set()
    for r in responses:
        nid = str(r["node_id"])
        node_attempts[nid] = node_attempts.get(nid, 0) + 1
        if r.get("is_correct"):
            node_passed.add(nid)

    # 1. 若队列里有待核查的前置基础节点，且该前置节点尚未测过且有候选题目 -> 优先顺藤摸瓜追查根因
    for entry in prereq_probe_queue:
        target_node = str(entry.get("node_id") or "")
        if not target_node or target_node in node_passed or node_attempts.get(target_node, 0) >= 2:
            continue
        prereq_items = [it for it in candidates if it["node_id"] == target_node]
        if prereq_items:
            # 追查前置根因时适度放低目标难度，避免因为难题干扰判断基础是否扎实
            probe_target_b = min(theta, 0.15)
            prereq_items.sort(
                key=lambda it: (
                    abs(float(it["irt_b"]) - probe_target_b),
                    -irt_fisher_info(probe_target_b, float(it["irt_a"]), float(it["irt_b"])),
                    it["item_id"],
                )
            )
            chosen = prereq_items[0]
            return chosen, {
                "strategy": "prereq_probe",
                "probed_node_id": target_node,
                "triggered_by_node_id": str(entry.get("triggered_by_node_id") or ""),
                "user_hint": "顺藤摸瓜：先用一题确认你的前置基础是否牢固",
            }

    # 2. 常规自适应选题：最大化 Fisher 信息 + 覆盖未测章节 + 贴合当前难度走向
    last_resp = responses[-1] if responses else None
    direction_hint = 0.0
    if last_resp is not None:
        direction_hint = 0.35 if last_resp.get("is_correct") else -0.35
    target_theta = max(-2.2, min(2.2, theta + direction_hint))

    scored: list[tuple[float, str, dict[str, Any]]] = []
    for it in candidates:
        a = float(it["irt_a"])
        b = float(it["irt_b"])
        nid = str(it["node_id"])
        info = irt_fisher_info(theta, a, b)
        # 优先探索尚未覆盖的知识点，避免在单一节点连续打转
        attempts = node_attempts.get(nid, 0)
        coverage_bonus = 0.34 if attempts == 0 else (-0.28 * attempts)
        # 温和贴合难度步进方向，避免高水平考生末尾突降回入门题
        pacing_fit = -0.22 * abs(b - target_theta)
        total = info + coverage_bonus + pacing_fit
        scored.append((total, it["item_id"], it))

    scored.sort(key=lambda row: (-round(row[0], 6), row[1]))
    chosen = scored[0][2]

    if last_resp is None:
        hint = "先来一道摸底起步题，看看目前的整体手感"
    elif last_resp.get("is_correct"):
        hint = "上一题答得很稳，这一题稍微加一点综合度"
    else:
        hint = "换一个更贴近核心基础的角度，帮你找准卡点"

    return chosen, {
        "strategy": "adaptive_calibration",
        "user_hint": hint,
    }


def _public_question_view(
    item: dict[str, Any],
    bank: DiagnosticBank,
    *,
    question_index: int,
    max_questions: int,
    selection_meta: dict[str, Any],
) -> dict[str, Any]:
    """对外展示的题目载荷：绝不泄露 answer、explanation 或选项误区标签。"""
    node = bank.nodes_by_id.get(item["node_id"]) or {}
    diff = int(item.get("difficulty_level") or 3)
    return {
        "item_id": item["item_id"],
        "question_index": question_index,
        "max_questions": max_questions,
        "node_id": item["node_id"],
        "chapter": node.get("chapter", ""),
        "node_title": node.get("title", ""),
        "difficulty_level": diff,
        "difficulty_label": _DIFFICULTY_LABELS.get(diff, "标准"),
        "estimated_seconds": int(item.get("estimated_seconds") or 60),
        "stem": item["stem"],
        "options": [
            {"key": str(opt["key"]), "text": str(opt["text"])}
            for opt in (item.get("options") or [])
        ],
        "prompt_note": str(selection_meta.get("user_hint") or ""),
        "can_skip": True,
    }


# ===================================================================== 3. 根因溯源与诊断报告生成
def _trace_root_causes_and_build_report(
    session: dict[str, Any],
    bank: DiagnosticBank,
    *,
    data_root: Path | None = None,
) -> dict[str, Any]:
    """沿前置知识图谱回溯薄弱根因，并生成去 AI 味的温和平实诊断报告。"""
    domain = session["domain"]
    domain_info = bank.domains.get(domain) or {}
    responses: list[dict[str, Any]] = list(session.get("responses") or [])
    theta = float(session.get("theta", 0.0))
    se = float(session.get("se", 1.0))

    # 聚合节点表现
    node_stats: dict[str, dict[str, Any]] = {}
    for r in responses:
        nid = str(r["node_id"])
        st = node_stats.setdefault(nid, {
            "node_id": nid,
            "correct": 0,
            "wrong": 0,
            "skipped": 0,
            "misconceptions": [],
            "missed_item_ids": [],
            "target_prereqs": [],
            "last_correct": False,
        })
        if r.get("is_correct"):
            st["correct"] += 1
            st["last_correct"] = True
        else:
            st["wrong"] += 1
            st["last_correct"] = False
            st["missed_item_ids"].append(r["item_id"])
            if r.get("skipped"):
                st["skipped"] += 1
            mc = str(r.get("misconception") or "").strip()
            if mc and mc not in st["misconceptions"]:
                st["misconceptions"].append(mc)
            tp = str(r.get("target_prereq_node") or "").strip()
            if tp and tp not in st["target_prereqs"]:
                st["target_prereqs"].append(tp)

    weak_node_ids = [
        nid for nid, st in node_stats.items()
        if st["wrong"] > 0 and st["wrong"] >= st["correct"]
    ]
    passed_node_ids = [
        nid for nid, st in node_stats.items()
        if st["correct"] > st["wrong"]
    ]
    weak_set = set(weak_node_ids)
    passed_set = set(passed_node_ids)

    # 根因分类：区分“前置根因”、“受牵连薄弱点”、“本节独立薄弱点”、“重点待巩固”
    weakness_map: dict[str, dict[str, Any]] = {}
    blocked_by_map: dict[str, list[str]] = {}
    affects_map: dict[str, list[str]] = {nid: [] for nid in weak_node_ids}

    for nid in weak_node_ids:
        ancestors = bank.ancestors(nid, domain)
        # 结合选项指向的前置线索
        hinted = [p for p in node_stats[nid]["target_prereqs"] if p in weak_set and p != nid]
        weak_ancestors = [a for a in ancestors if a in weak_set]
        for h in hinted:
            if h not in weak_ancestors:
                weak_ancestors.append(h)
        if weak_ancestors:
            blocked_by_map[nid] = weak_ancestors
            for anc in weak_ancestors:
                affects_map.setdefault(anc, [])
                if nid not in affects_map[anc]:
                    affects_map[anc].append(nid)

    ranks = bank.topo_rank(list(bank.nodes_by_id.keys()), domain)
    weaknesses: list[dict[str, Any]] = []

    for nid in weak_node_ids:
        node = bank.nodes_by_id.get(nid) or {}
        st = node_stats[nid]
        direct_pres = bank.direct_prerequisites(nid, domain)
        blocked_by = blocked_by_map.get(nid, [])
        affects = affects_map.get(nid, [])

        if blocked_by:
            role = "downstream_symptom"
            role_label = "受前置牵连"
            pre_titles = "、".join((bank.nodes_by_id.get(p) or {}).get("title", p) for p in blocked_by)
            diagnosis_note = f"这一节卡壳与前置基础「{pre_titles}」还没完全打牢有关，先补前面再回头练这里会顺很多。"
        elif affects or not direct_pres:
            role = "root_cause"
            role_label = "前置薄弱根因"
            if affects:
                aff_titles = "、".join((bank.nodes_by_id.get(c) or {}).get("title", c) for c in affects)
                diagnosis_note = f"这是本次查出的关键根基缺口，已经直接影响到后面的「{aff_titles}」，建议排在最前面优先攻克。"
            else:
                diagnosis_note = "这是本学科最底层的基础环节，先把这一关踩实，后续章节会轻松一大截。"
        elif any(p in passed_set for p in direct_pres):
            role = "localized_gap"
            role_label = "本节独立薄弱点"
            diagnosis_note = "好消息是你的前置基础没问题，薄弱点只集中在这一节本身，针对性做几道核心例题就能很快补上。"
        else:
            role = "primary_weakness"
            role_label = "重点待巩固"
            untested_titles = "、".join((bank.nodes_by_id.get(p) or {}).get("title", p) for p in direct_pres)
            diagnosis_note = f"本节目前把握度还不够高，复习时可以先顺带扫一眼前面的「{untested_titles}」做个热身。"

        weakness_entry = {
            "node_id": nid,
            "chapter": node.get("chapter", ""),
            "node_title": node.get("title", nid),
            "role": role,
            "role_label": role_label,
            "diagnosis_note": diagnosis_note,
            "remedy_tip": node.get("remedy_tip", ""),
            "misconceptions": st["misconceptions"],
            "missed_item_ids": st["missed_item_ids"],
            "blocked_by_nodes": blocked_by,
            "affects_nodes": affects,
            "topic_slug": node.get("topic_slug", nid),
            "mechanism_anchor": node.get("mechanism_anchor", ""),
            "topo_depth": ranks.get(nid, 0),
        }
        weaknesses.append(weakness_entry)
        weakness_map[nid] = weakness_entry

    # 排序：先补最底层 root_cause，再补 localized_gap / primary_weakness，最后回到 downstream_symptom
    role_priority = {
        "root_cause": 0,
        "localized_gap": 1,
        "primary_weakness": 2,
        "downstream_symptom": 3,
    }
    weaknesses.sort(key=lambda w: (role_priority.get(w["role"], 9), w["topo_depth"], w["node_id"]))

    # 构建清晰的依赖链条（仅保留极大链，去掉被更长链条包含的重复前缀，让考生一眼看清主线）
    raw_chains: list[list[str]] = []
    for w in weaknesses:
        if w["role"] == "downstream_symptom" and w["blocked_by_nodes"]:
            chain_ids = sorted(w["blocked_by_nodes"], key=lambda x: ranks.get(x, 0)) + [w["node_id"]]
            raw_chains.append(chain_ids)

    maximal_chains: list[list[str]] = []
    for ch in raw_chains:
        is_prefix = any(
            len(other) > len(ch) and other[: len(ch)] == ch
            for other in raw_chains
        )
        if not is_prefix and ch not in maximal_chains:
            maximal_chains.append(ch)

    root_cause_chains: list[dict[str, Any]] = []
    for chain_ids in maximal_chains:
        chain_titles = [(bank.nodes_by_id.get(cid) or {}).get("title", cid) for cid in chain_ids]
        root_cause_chains.append({
            "chain_node_ids": chain_ids,
            "chain_titles": chain_titles,
            "plain_path": " → ".join(chain_titles),
            "advice": f"建议按「{' → '.join(chain_titles)}」的顺序依次复习，先把源头补齐再回头攻克后一节。",
        })

    # 亮点优势节点
    strengths = [
        {
            "node_id": nid,
            "chapter": (bank.nodes_by_id.get(nid) or {}).get("chapter", ""),
            "node_title": (bank.nodes_by_id.get(nid) or {}).get("title", nid),
        }
        for nid in passed_node_ids
    ]

    # 温和的耗时与节奏建议（严格遵守 BND-004 软阈值，不硬锁不扣分）
    thresholds = load_advisory_thresholds()
    subject_group = domain_info.get("subject_group", "")
    slow_ratio = float(bank.defaults.get("soft_time_warning_ratio", 1.8))
    slow_items = [
        r for r in responses
        if r.get("elapsed_seconds") is not None
        and float(r["elapsed_seconds"]) > float(r.get("estimated_seconds") or 60) * slow_ratio
    ]
    pacing_notes: list[str] = []
    if slow_items:
        if subject_group == "math":
            stop_min = int((thresholds.get("math_stoploss_minutes") or {}).get("choice_fill", 5))
            pacing_notes.append(
                f"本次有 {len(slow_items)} 道题思考耗时稍长。平时做选填题如果超过 {stop_min} 分钟还没头绪，可以先做记号跳过，把精力留给更有把握的题。"
            )
        elif subject_group == "english":
            eng_min = int(thresholds.get("english_reading_pace_minutes", 20))
            pacing_notes.append(
                f"本次有 {len(slow_items)} 道题读得比较慢。平时单篇阅读建议控制在 {eng_min} 分钟内，碰到生词别死磕，先抓句子主干和转折词。"
            )
        else:
            pacing_notes.append(
                f"本次有 {len(slow_items)} 道题思考时间略久，属于正常摸底现象，后续把对应概念理顺后速度会自然提上来。"
            )
    else:
        pacing_notes.append("本次答题节奏很稳，没有明显长时间卡壳的情况。")

    # 参考阶段提示分（软参考，BND-004）
    mastery_score = theta_to_mastery_score(theta)
    stage_hint_score = int(thresholds.get("stage_gate_hint_score", 65))
    if mastery_score >= stage_hint_score:
        stage_hint_note = f"当前摸底参考分 {mastery_score} 分（参考基准 {stage_hint_score} 分），已经具备顺畅推进下一阶段练习的基础。"
    else:
        stage_hint_note = f"当前摸底参考分 {mastery_score} 分（参考基准 {stage_hint_score} 分），不着急赶进度，先用几天把下面排在前面的基础项补稳，再推进强化效率更高。"

    # 清晰 3 步起步清单（去 AI 味、零黑话）
    action_plan: list[str] = []
    if weaknesses:
        first_w = weaknesses[0]
        action_plan.append(f"第一步：先花 30–45 分钟攻克「{first_w['node_title']}」——{first_w['remedy_tip']}")
        if len(weaknesses) >= 2:
            second_w = weaknesses[1]
            action_plan.append(f"第二步：接着顺势复习「{second_w['node_title']}」——{second_w['remedy_tip']}")
        action_plan.append("第三步：把本次查出的薄弱点暂存到「我的知识库」待确认区，后续通过 3 轮独立复测把它们彻底销项。")
    else:
        action_plan.append("本次摸底表现很稳，没有暴露明显基础漏洞，可以直接切入本学科的核心真题与变式练习。")
        action_plan.append("日常刷题时保持计时习惯，遇到偶发失误再记录到个人错题本即可。")

    # 可选只读关联公共库考纲参考（绝不写公共库）
    public_refs: list[dict[str, str]] = []
    if data_root is not None and weaknesses:
        try:
            facade = KaoyanUkbFacade(
                data_root=data_root,
                user_id=session["user_id"],
                current_exam_cycle=int(session.get("exam_cycle", 2027)),
            )
            seen_ref_ids: set[str] = set()
            for w in weaknesses[:3]:
                consult = facade.consult_topic(
                    w["node_title"],
                    domain=domain,
                    mode="plan",
                    blind_preset="normal_study",
                    mechanism_anchor=w["mechanism_anchor"],
                    include_open_gaps=False,
                )
                for card in consult.get("topic_cards") or []:
                    if card.get("scope") == "public" and card["entry_id"] not in seen_ref_ids:
                        seen_ref_ids.add(card["entry_id"])
                        public_refs.append({
                            "entry_id": card["entry_id"],
                            "title": card["title"],
                            "category": card["category"],
                            "matched_node_id": w["node_id"],
                        })
                        if len(public_refs) >= 4:
                            break
        except Exception:
            public_refs = []

    tier_info = readiness_tier_for_theta(theta)
    correct_count = sum(1 for r in responses if r.get("is_correct"))
    skipped_count = sum(1 for r in responses if r.get("skipped"))
    total_answered = len(responses)

    difficulty_trajectory = [
        {
            "question_index": idx + 1,
            "item_id": r["item_id"],
            "node_id": r["node_id"],
            "node_title": (bank.nodes_by_id.get(r["node_id"]) or {}).get("title", r["node_id"]),
            "difficulty_level": int(r["difficulty_level"]),
            "is_correct": bool(r["is_correct"]),
            "skipped": bool(r.get("skipped", False)),
            "ability_after": float(r["theta_after"]),
            "score_after": theta_to_mastery_score(float(r["theta_after"])),
        }
        for idx, r in enumerate(responses)
    ]

    return {
        "session_id": session["session_id"],
        "user_id": session["user_id"],
        "domain": domain,
        "domain_label": domain_info.get("label", domain),
        "exam_cycle": int(session.get("exam_cycle", 2027)),
        "finish_reason": session.get("finish_reason", ""),
        "answered_count": total_answered,
        "correct_count": correct_count,
        "skipped_count": skipped_count,
        "accuracy_rate": round(correct_count / total_answered, 3) if total_answered else 0.0,
        "estimated_score_100": mastery_score,
        "ability_estimate": theta,
        "uncertainty_se": se,
        "readiness_tier": tier_info["tier"],
        "headline_summary": tier_info["summary"],
        "stage_hint_note": stage_hint_note,
        "strengths": strengths,
        "weaknesses": weaknesses,
        "root_causes": [w for w in weaknesses if w["role"] == "root_cause"],
        "root_cause_chains": root_cause_chains,
        "study_order": [
            {
                "step": idx + 1,
                "node_id": w["node_id"],
                "node_title": w["node_title"],
                "role_label": w["role_label"],
                "remedy_tip": w["remedy_tip"],
            }
            for idx, w in enumerate(weaknesses)
        ],
        "pacing_notes": pacing_notes,
        "action_plan": action_plan,
        "difficulty_trajectory": difficulty_trajectory,
        "public_references": public_refs,
        "ukb_staging": session.get("ukb_staging"),
    }


# ===================================================================== 4. 会话持久化与主引擎
class AdaptiveDiagnosticEngine:
    """自适应知识摸底引擎：管理会话状态机、动态出题、根因诊断与个人知识库安全暂存。"""

    def __init__(
        self,
        data_root: str | Path | None = None,
        bank: DiagnosticBank | None = None,
        bank_path: str | Path | None = None,
    ):
        self.data_root = Path(data_root).resolve() if data_root else get_data_root()
        self.bank = bank or DiagnosticBank.load(bank_path)

    # ------------------------------------------------------------ session files
    def _sessions_dir(self, user_id: str) -> Path:
        safe_uid = "".join(ch for ch in str(user_id).strip() if ch.isalnum() or ch in ("_", "-")) or "u_demo"
        d = self.data_root / "users" / safe_uid / "diagnostic_sessions"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _session_path(self, user_id: str, session_id: str) -> Path:
        safe_sid = "".join(ch for ch in str(session_id).strip() if ch.isalnum() or ch in ("_", "-"))
        if not safe_sid:
            raise DiagnosticError("SESSION_NOT_FOUND", "会话编号无效", http_status=404)
        return self._sessions_dir(user_id) / f"{safe_sid}.json"

    def _save_session(self, session: dict[str, Any]) -> None:
        path = self._session_path(session["user_id"], session["session_id"])
        tmp = path.with_name(f"{path.name}.tmp-{secrets.token_hex(4)}")
        tmp.write_text(json.dumps(session, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, path)

    def _load_session(self, user_id: str, session_id: str) -> dict[str, Any]:
        path = self._session_path(user_id, session_id)
        if not path.is_file():
            raise DiagnosticError("SESSION_NOT_FOUND", "没有找到这场摸底记录，请先开始一场新摸底。", http_status=404)
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise DiagnosticError("SESSION_CORRUPT", f"摸底记录读取异常：{exc}", http_status=500) from exc

    # ------------------------------------------------------------ public APIs
    def list_domains(self) -> list[dict[str, Any]]:
        return self.bank.list_domains_summary()

    def start_session(
        self,
        *,
        user_id: str = "u_demo",
        domain: str = "math2",
        self_level: str = "standard",
        min_questions: int | None = None,
        max_questions: int | None = None,
        exam_cycle: int = 2027,
    ) -> dict[str, Any]:
        """开启一场 5–8 题自适应知识摸底会话，返回首题（绝不含答案）。"""
        dom = str(domain or "").strip()
        if dom not in self.bank.domains:
            supported = "、".join(self.bank.domains.keys())
            raise DiagnosticError("UNKNOWN_DOMAIN", f"暂不支持学科「{dom}」，当前支持：{supported}", http_status=400)

        defaults = self.bank.defaults
        min_q = int(min_questions if min_questions is not None else defaults.get("min_questions", 5))
        max_q = int(max_questions if max_questions is not None else defaults.get("max_questions", 8))
        min_q = max(1, min(min_q, 8))
        max_q = max(min_q, min(max_q, 10))

        level_key = str(self_level or "standard").strip().lower()
        prior_map = defaults.get("initial_theta_by_self_level") or {"beginner": -0.6, "standard": 0.0, "solid": 0.6}
        if level_key not in prior_map:
            level_key = "standard"
        prior_mean = float(prior_map[level_key])

        theta0, se0 = estimate_ability_eap([], prior_mean=prior_mean, prior_sd=1.0)
        first_item, sel_meta = _select_next_item(self.bank, dom, theta0, [], [])
        if first_item is None:
            raise DiagnosticError("BANK_EMPTY", f"学科「{dom}」暂无可用摸底题目。", http_status=500)

        now = now_iso()
        session_id = "diag_" + secrets.token_hex(6)
        session = {
            "session_id": session_id,
            "user_id": str(user_id or "u_demo").strip() or "u_demo",
            "domain": dom,
            "domain_label": self.bank.domains[dom].get("label", dom),
            "exam_cycle": int(exam_cycle),
            "self_level": level_key,
            "prior_mean": prior_mean,
            "min_questions": min_q,
            "max_questions": max_q,
            "se_stop_threshold": float(defaults.get("se_stop_threshold", 0.42)),
            "status": "in_progress",
            "finish_reason": "",
            "theta": theta0,
            "se": se0,
            "responses": [],
            "prereq_probe_queue": [],
            "current_item_id": first_item["item_id"],
            "current_selection_meta": sel_meta,
            "report": None,
            "ukb_staging": None,
            "created_at": now,
            "updated_at": now,
        }
        self._save_session(session)

        return {
            "ok": True,
            "session_id": session_id,
            "user_id": session["user_id"],
            "domain": dom,
            "domain_label": session["domain_label"],
            "status": "in_progress",
            "progress": {"answered": 0, "min_questions": min_q, "max_questions": max_q},
            "question": _public_question_view(
                first_item, self.bank,
                question_index=1, max_questions=max_q, selection_meta=sel_meta,
            ),
        }

    def get_session(self, user_id: str, session_id: str) -> dict[str, Any]:
        """读取或恢复一场摸底会话（进行中返回当前题，已结束返回完整报告）。"""
        session = self._load_session(user_id, session_id)
        answered = len(session.get("responses") or [])
        payload: dict[str, Any] = {
            "ok": True,
            "session_id": session["session_id"],
            "user_id": session["user_id"],
            "domain": session["domain"],
            "domain_label": session.get("domain_label", session["domain"]),
            "status": session["status"],
            "progress": {
                "answered": answered,
                "min_questions": session["min_questions"],
                "max_questions": session["max_questions"],
            },
            "estimated_score_100": theta_to_mastery_score(float(session.get("theta", 0.0))),
            "created_at": session.get("created_at"),
            "updated_at": session.get("updated_at"),
        }
        if session["status"] == "in_progress" and session.get("current_item_id"):
            item = self.bank.items_by_id.get(session["current_item_id"])
            if item:
                payload["question"] = _public_question_view(
                    item, self.bank,
                    question_index=answered + 1,
                    max_questions=session["max_questions"],
                    selection_meta=session.get("current_selection_meta") or {},
                )
        else:
            payload["report"] = session.get("report")
        return payload

    def list_sessions(self, user_id: str, limit: int = 20) -> list[dict[str, Any]]:
        """列出某考生近期的摸底会话摘要。"""
        d = self._sessions_dir(user_id)
        rows: list[dict[str, Any]] = []
        for fp in d.glob("diag_*.json"):
            try:
                data = json.loads(fp.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            report = data.get("report") or {}
            rows.append({
                "session_id": data.get("session_id"),
                "domain": data.get("domain"),
                "domain_label": data.get("domain_label"),
                "status": data.get("status"),
                "answered_count": len(data.get("responses") or []),
                "estimated_score_100": theta_to_mastery_score(float(data.get("theta", 0.0))),
                "readiness_tier": report.get("readiness_tier", ""),
                "weakness_count": len(report.get("weaknesses") or []),
                "staged_to_ukb": bool((data.get("ukb_staging") or {}).get("staged")),
                "created_at": data.get("created_at", ""),
                "updated_at": data.get("updated_at", ""),
            })
        rows.sort(key=lambda r: r.get("updated_at") or "", reverse=True)
        return rows[: max(1, min(int(limit or 20), 100))]

    def submit_answer(
        self,
        *,
        user_id: str,
        session_id: str,
        item_id: str | None = None,
        selected_option: str | None = None,
        skipped: bool = False,
        elapsed_seconds: float | None = None,
    ) -> dict[str, Any]:
        """提交当前题答案（或选择先跳过），实时更新能力估计并给出下一道自适应题或最终报告。"""
        session = self._load_session(user_id, session_id)
        if session["status"] != "in_progress":
            raise DiagnosticError("SESSION_ALREADY_FINISHED", "这场摸底已经结束，可以直接查看诊断报告。", http_status=400)

        current_id = str(session.get("current_item_id") or "")
        if not current_id:
            raise DiagnosticError("NO_ACTIVE_ITEM", "当前没有待作答的题目。", http_status=400)
        if item_id and str(item_id).strip() != current_id:
            raise DiagnosticError("ITEM_MISMATCH", f"提交的题目编号与当前题目不一致，当前应答 {current_id}。", http_status=400)

        item = self.bank.items_by_id[current_id]
        options_by_key = {str(o["key"]).upper(): o for o in (item.get("options") or [])}

        chosen_key = ""
        misconception = ""
        target_prereq_node = ""
        if skipped:
            is_correct = False
            misconception = "当前对这一考点还不熟悉，已温和跳过"
        else:
            chosen_key = str(selected_option or "").strip().upper()
            if not chosen_key or chosen_key not in options_by_key:
                valid = "/".join(options_by_key.keys())
                raise DiagnosticError("INVALID_OPTION", f"请从有效选项（{valid}）中选择，或直接点击“先跳过”。", http_status=400)
            is_correct = chosen_key == str(item["answer"]).upper()
            if not is_correct:
                opt_obj = options_by_key[chosen_key]
                misconception = str(opt_obj.get("misconception") or "").strip()
                target_prereq_node = str(opt_obj.get("target_prereq_node") or "").strip()

        clean_elapsed: float | None = None
        if elapsed_seconds is not None:
            try:
                clean_elapsed = max(0.0, round(float(elapsed_seconds), 1))
            except (TypeError, ValueError):
                clean_elapsed = None

        responses = list(session.get("responses") or [])
        resp_record = {
            "item_id": current_id,
            "node_id": item["node_id"],
            "difficulty_level": int(item["difficulty_level"]),
            "irt_a": float(item["irt_a"]),
            "irt_b": float(item["irt_b"]),
            "estimated_seconds": int(item.get("estimated_seconds") or 60),
            "selected_option": chosen_key,
            "correct_option": str(item["answer"]).upper(),
            "is_correct": is_correct,
            "skipped": bool(skipped),
            "elapsed_seconds": clean_elapsed,
            "misconception": misconception,
            "target_prereq_node": target_prereq_node,
            "selection_strategy": (session.get("current_selection_meta") or {}).get("strategy", ""),
            "answered_at": now_iso(),
        }
        responses.append(resp_record)

        # 重新估计能力值与不确定度
        theta_new, se_new = estimate_ability_eap(
            responses,
            prior_mean=float(session.get("prior_mean", 0.0)),
            prior_sd=1.0,
        )
        resp_record["theta_after"] = theta_new
        resp_record["se_after"] = se_new

        # 更新前置根因探查队列
        queue: list[dict[str, str]] = list(session.get("prereq_probe_queue") or [])
        # 如果刚刚作答的正是队列中待探查节点，将其移出队列
        queue = [q for q in queue if q.get("node_id") != item["node_id"]]

        if not is_correct:
            queued_ids = {q.get("node_id") for q in queue}
            tested_nodes = {r["node_id"] for r in responses}
            # 1) 选项精确指向的前置节点优先级最高
            if target_prereq_node and target_prereq_node != item["node_id"] and target_prereq_node not in tested_nodes and target_prereq_node not in queued_ids:
                queue.insert(0, {"node_id": target_prereq_node, "triggered_by_node_id": item["node_id"]})
                queued_ids.add(target_prereq_node)
            # 2) 当前节点的直接前置节点依次入队
            for pre_id in self.bank.direct_prerequisites(item["node_id"], session["domain"]):
                if pre_id not in tested_nodes and pre_id not in queued_ids:
                    queue.append({"node_id": pre_id, "triggered_by_node_id": item["node_id"]})
                    queued_ids.add(pre_id)

        session["responses"] = responses
        session["theta"] = theta_new
        session["se"] = se_new
        session["prereq_probe_queue"] = queue
        session["updated_at"] = now_iso()

        # 温和的即时反馈（含解析、温和鼓励与软耗时提醒）
        soft_pacing_tip = ""
        slow_ratio = float(self.bank.defaults.get("soft_time_warning_ratio", 1.8))
        if clean_elapsed is not None and clean_elapsed > float(item.get("estimated_seconds") or 60) * slow_ratio:
            soft_pacing_tip = "这题想得比较久，摸底阶段完全不用着急，平时刷题卡壳太久可以先跳过去拿更有把握的分。"

        if is_correct:
            verdict_text = "答对了，思路很稳。"
        elif skipped:
            verdict_text = "没关系，不会就坦诚跳过，这样系统能更准地帮你定位要补哪一块。"
        else:
            verdict_text = "这题刚好帮我们抓住了一个易错点，看看下面的解析，记住这一条就值了。"

        feedback = {
            "item_id": current_id,
            "is_correct": is_correct,
            "skipped": bool(skipped),
            "selected_option": chosen_key,
            "correct_option": str(item["answer"]).upper(),
            "verdict_text": verdict_text,
            "misconception": misconception,
            "explanation": str(item.get("explanation") or ""),
            "soft_pacing_tip": soft_pacing_tip,
        }

        # 决定继续出题还是自动收卷生成报告
        answered_count = len(responses)
        min_q = int(session["min_questions"])
        max_q = int(session["max_questions"])
        se_thresh = float(session.get("se_stop_threshold", 0.42))

        next_item, sel_meta = _select_next_item(
            self.bank, session["domain"], theta_new, responses, queue,
        )

        # 检查是否还有未探测且有题可出的前置根因
        has_pending_prereq = (sel_meta.get("strategy") == "prereq_probe")

        should_finish = False
        finish_reason = ""
        if next_item is None:
            should_finish = True
            finish_reason = "bank_exhausted"
        elif answered_count >= max_q:
            should_finish = True
            finish_reason = "max_questions_reached"
        elif answered_count >= min_q and se_new <= se_thresh and not has_pending_prereq:
            should_finish = True
            finish_reason = "converged"

        if should_finish:
            session["status"] = "completed"
            session["finish_reason"] = finish_reason
            session["current_item_id"] = None
            session["current_selection_meta"] = {}
            report = _trace_root_causes_and_build_report(session, self.bank, data_root=self.data_root)
            session["report"] = report
            self._save_session(session)
            return {
                "ok": True,
                "session_id": session["session_id"],
                "status": "completed",
                "progress": {"answered": answered_count, "min_questions": min_q, "max_questions": max_q},
                "feedback": feedback,
                "next_question": None,
                "report": report,
            }

        session["current_item_id"] = next_item["item_id"]
        session["current_selection_meta"] = sel_meta
        self._save_session(session)
        return {
            "ok": True,
            "session_id": session["session_id"],
            "status": "in_progress",
            "progress": {"answered": answered_count, "min_questions": min_q, "max_questions": max_q},
            "estimated_score_100": theta_to_mastery_score(theta_new),
            "feedback": feedback,
            "next_question": _public_question_view(
                next_item, self.bank,
                question_index=answered_count + 1,
                max_questions=max_q,
                selection_meta=sel_meta,
            ),
            "report": None,
        }

    def finish_early(self, *, user_id: str, session_id: str) -> dict[str, Any]:
        """软阈值原则（BND-004）：允许考生随时提前结束并查看当前已积累的摸底报告。"""
        session = self._load_session(user_id, session_id)
        if session["status"] == "completed" and session.get("report"):
            return {"ok": True, "session_id": session_id, "status": "completed", "report": session["report"]}
        session["status"] = "completed"
        session["finish_reason"] = "user_early_finish"
        session["current_item_id"] = None
        session["current_selection_meta"] = {}
        session["updated_at"] = now_iso()
        report = _trace_root_causes_and_build_report(session, self.bank, data_root=self.data_root)
        session["report"] = report
        self._save_session(session)
        return {"ok": True, "session_id": session_id, "status": "completed", "report": report}

    def get_report(self, *, user_id: str, session_id: str) -> dict[str, Any]:
        """获取诊断报告（若会话仍在进行中则返回当前实时预览，不强行阻断）。"""
        session = self._load_session(user_id, session_id)
        if session["status"] == "completed" and session.get("report"):
            report = copy.deepcopy(session["report"])
            report["ukb_staging"] = session.get("ukb_staging")
            return report
        preview = _trace_root_causes_and_build_report(session, self.bank, data_root=self.data_root)
        preview["is_preview"] = True
        return preview

    # ------------------------------------------------------------ UKB 安全暂存 (BND-002)
    def stage_weaknesses_to_ukb(
        self,
        *,
        user_id: str,
        session_id: str,
        staging_status: str = "trial",
        dry_run: bool = False,
        force: bool = False,
        submitter: str = "kaoyan:diagnostic",
    ) -> dict[str, Any]:
        """将摸底查出的薄弱点暂存到考生个人 UKB。

        硬红线（BND-002）：
        - staging_status 仅允许 "trial" 或 "candidate"，严禁直写 "active"。
        - 仅写入个人库（personal_ukb），绝不修改公共库（public_ukb）。
        - 写入顺序：先暂存 failure_pattern 诊断卡（trial/candidate），再登记 open 缺口，
          防止 growth._auto_resolve_gaps 把刚发现的未解决盲区误关闭。
        """
        status_clean = str(staging_status or "trial").strip().lower()
        if status_clean not in ALLOWED_STAGING_STATUSES:
            raise DiagnosticError(
                "BND_002_ACTIVE_FORBIDDEN",
                f"按写安全红线，摸底结果只允许暂存为 trial 或 candidate 待考生确认，绝不允许直写 {status_clean!r}。",
                http_status=400,
            )

        session = self._load_session(user_id, session_id)
        if session["status"] != "completed" or not session.get("report"):
            report = _trace_root_causes_and_build_report(session, self.bank, data_root=self.data_root)
        else:
            report = session["report"]

        # 幂等保护：若已暂存且非 dry_run/force，直接返回既有回执
        existing_staging = session.get("ukb_staging")
        if existing_staging and existing_staging.get("staged") and not dry_run and not force:
            return {
                "ok": True,
                "idempotent_replay": True,
                **existing_staging,
            }

        weaknesses = list(report.get("weaknesses") or [])
        domain = session["domain"]
        exam_cycle = int(session.get("exam_cycle", 2027))

        planned_items: list[dict[str, Any]] = []
        for w in weaknesses:
            node_id = w["node_id"]
            node_title = w["node_title"]
            role = w["role"]
            role_label = w["role_label"]
            anchor = str(w.get("mechanism_anchor") or "").strip()
            topic_slug = str(w.get("topic_slug") or node_id)
            misconceptions = list(w.get("misconceptions") or [])
            missing_desc = "；".join(misconceptions) if misconceptions else w["diagnosis_note"]

            card_title = f"摸底发现·{node_title}（{role_label}）"
            entry_payload = {
                "type_id": "failure_pattern",
                "title": card_title,
                "entry_key": f"diag-{domain}-{node_id}-{session_id}",
                "status_note": f"自适应摸底暂存（{status_clean}，待考生确认）",
                "change_note": f"来自自适应知识摸底会话 {session_id}",
                "fields": {
                    "signature": f"摸底定位「{node_title}」存在薄弱环节（{role_label}）",
                    "causes": misconceptions or [w["diagnosis_note"]],
                    "fixes": [w["remedy_tip"]],
                    "summary": f"{w['diagnosis_note']} 建议做法：{w['remedy_tip']}",
                    "diagnostic_session_id": session_id,
                    "node_id": node_id,
                    "weakness_role": role,
                    "mechanism_anchor": anchor,
                },
                "tags": [
                    {"facet": "category", "tag": "memory"},
                    {"facet": "domain", "tag": domain},
                    {"facet": "topic", "tag": topic_slug},
                    {"facet": "stage", "tag": "foundation"},
                    {"facet": "consumer", "tag": "diagnostic-review"},
                ],
                "conditions": [
                    {"key": "exam_cycle", "op": "eq", "value": exam_cycle},
                ],
                "sources": [
                    {
                        "source_type_id": "error_diagnosis",
                        "title": f"自适应知识摸底记录（{session_id}）",
                        "locator": f"diagnostic:{session_id}:{node_id}",
                        "role": "derived_from",
                        "excerpt": missing_desc[:200],
                    }
                ],
            }
            evo_payload = {
                "domain": domain,
                "topic_slug": topic_slug,
                "pillar": "pitfall",
                "status": status_clean,
                "cognitive_gain": "boundary_or_pitfall",
                "mechanism_anchor": anchor,
                "task_ref": f"diagnostic:{session_id}",
                "entry_payload": entry_payload,
            }
            gap_payload = {
                "domain": domain,
                "topic_slug": topic_slug,
                "gap_kind": "blocker" if role == "root_cause" else "precision_or_insight",
                "title": f"摸底薄弱点：{node_title}",
                "goal": f"补牢「{node_title}」的核心概念与适用边界",
                "tried_and_observed": [
                    f"摸底题 {iid} 未通过" for iid in (w.get("missed_item_ids") or [])
                ] + misconceptions,
                "missing_mechanism": missing_desc,
                "mechanism_anchor": anchor,
                "source_locators": [f"diagnostic:{session_id}:{node_id}"],
            }
            planned_items.append({
                "node_id": node_id,
                "node_title": node_title,
                "role": role,
                "role_label": role_label,
                "target_status": status_clean,
                "evo_payload": evo_payload,
                "gap_payload": gap_payload,
            })

        if dry_run:
            return {
                "ok": True,
                "dry_run": True,
                "staged": False,
                "session_id": session_id,
                "staging_status": status_clean,
                "planned_count": len(planned_items),
                "planned_weaknesses": [
                    {
                        "node_id": p["node_id"],
                        "node_title": p["node_title"],
                        "role_label": p["role_label"],
                        "target_status": p["target_status"],
                        "card_title": p["evo_payload"]["entry_payload"]["title"],
                        "gap_title": p["gap_payload"]["title"],
                    }
                    for p in planned_items
                ],
                "note": "以上为暂存预览，确认后会以待确认状态写入你的个人知识库，不会改动公共权威库。",
            }

        if not planned_items:
            receipt = {
                "staged": True,
                "session_id": session_id,
                "staging_status": status_clean,
                "staged_entries": [],
                "staged_gaps": [],
                "public_untouched": True,
                "audit_chain_valid": True,
                "staged_at": now_iso(),
                "note": "本次摸底未发现需要补漏的薄弱项，无需写入待确认条目。",
            }
            session["ukb_staging"] = receipt
            if isinstance(session.get("report"), dict):
                session["report"]["ukb_staging"] = receipt
            self._save_session(session)
            return {"ok": True, "idempotent_replay": False, **receipt}

        facade = KaoyanUkbFacade(
            data_root=self.data_root,
            user_id=session["user_id"],
            current_exam_cycle=exam_cycle,
        )
        pub_before = facade.get_glassbox_snapshot()["public"]["total"]

        staged_entries: list[dict[str, Any]] = []
        staged_gaps: list[dict[str, Any]] = []

        # 两阶段写入铁律：
        # 阶段 1：先批量暂存所有 failure_pattern 诊断卡（仅 trial / candidate）
        for item in planned_items:
            evo_res = facade.stage_personal_evolution(
                item["evo_payload"], submitter=submitter, channel="api",
            )
            # 二次防线：绝不允许出现 active
            if evo_res.get("status") == "active":
                raise DiagnosticError("BND_002_VIOLATION", "检测到非法 active 状态写入，已中止。", http_status=500)
            staged_entries.append({
                "node_id": item["node_id"],
                "node_title": item["node_title"],
                "entry_id": evo_res["entry_id"],
                "status": evo_res["status"],
                "evolution_action": evo_res["evolution_action"],
            })

        # 阶段 2：再批量登记 open 知识缺口，避免同锚点的后续卡片在生长引擎中误将本场缺口自动关闭
        for item in planned_items:
            gap_res = facade.stage_gap(item["gap_payload"], submitter=submitter)
            staged_gaps.append({
                "node_id": item["node_id"],
                "node_title": item["node_title"],
                "gap_id": gap_res["gap_id"],
                "status": gap_res["status"],
                "hit_count": gap_res["hit_count"],
                "action": gap_res["action"],
            })

        pub_after = facade.get_glassbox_snapshot()["public"]["total"]
        pcon = open_ukb(facade.personal_db, readonly=True)
        try:
            chain_ok = verify_audit_chain(pcon)
            # 实库复核：本次写入的所有条目绝无 active
            for se_item in staged_entries:
                row = pcon.execute("SELECT status FROM entry WHERE entry_id=?", (se_item["entry_id"],)).fetchone()
                if row and row["status"] == "active":
                    raise DiagnosticError("BND_002_VIOLATION", f"条目 {se_item['entry_id']} 意外处于 active 状态", http_status=500)
        finally:
            pcon.close()

        receipt = {
            "staged": True,
            "session_id": session_id,
            "staging_status": status_clean,
            "staged_entries": staged_entries,
            "staged_gaps": staged_gaps,
            "public_untouched": (pub_before == pub_after),
            "audit_chain_valid": bool(chain_ok),
            "staged_at": now_iso(),
            "note": f"已将 {len(staged_entries)} 处薄弱点暂存到你的个人知识库（状态：{status_clean}，待你确认与后续复测），公共权威库未受任何改动。",
        }
        session["ukb_staging"] = receipt
        if isinstance(session.get("report"), dict):
            session["report"]["ukb_staging"] = receipt
        session["updated_at"] = now_iso()
        self._save_session(session)

        return {"ok": True, "idempotent_replay": False, **receipt}
