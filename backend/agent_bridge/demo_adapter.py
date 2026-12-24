"""零依赖演示适配器：基于真实 CompiledContextPacket 输出完整 SSE 事件链。"""
from __future__ import annotations

import asyncio
import secrets
import time
from typing import AsyncIterator

from backend.agent_bridge.contracts import (
    ROLE_LABELS,
    AgentStreamEvent,
    AgentTurnRequest,
    CompiledContextPacket,
    WritebackProposal,
)
from backend.agent_bridge.gateway import AgentGateway

_LATEX_BY_DOMAIN = {
    "math1": r"\lim_{x \to 0}\frac{\sin x}{x}=1,\quad \text{先验条件：}x\neq 0",
    "math2": r"\lim_{x \to 0}\frac{\sin x}{x}=1,\quad \text{先验条件：}x\neq 0",
    "math3": r"\lim_{x \to 0}\frac{\sin x}{x}=1,\quad \text{先验条件：}x\neq 0",
    "math396": r"f'(x_0)=\lim_{\Delta x \to 0}\frac{f(x_0+\Delta x)-f(x_0)}{\Delta x}",
    "math199": r"\int_0^1 x\,dx=\frac{1}{2}",
    "eng1": r"\text{长难句切分：} \underbrace{S}_{主句主语}+\underbrace{V}_{谓语}+\underbrace{O}_{宾语}\text{（先抓主干再挂修饰）}",
    "eng2": r"\text{长难句切分：} \underbrace{S}_{主句主语}+\underbrace{V}_{谓语}+\underbrace{O}_{宾语}\text{（先抓主干再挂修饰）}",
    "politics": r"\text{排雷顺序：题干限定词}\rightarrow\text{主体}\rightarrow\text{选项绝对化核查}",
    "major_408": r"\text{电路小信号：}\Delta i = g_m \Delta v_{gs},\quad \text{局部线性化}",
}

_LATEX_DEFAULT = r"\text{今日净增益} = \sum_{i=1}^{5} w_i \cdot s_i,\quad \sum w_i = 1"


class DemoRuleAdapter(AgentGateway):
    """本地规则演示：不调用外部大模型，但完全由真实上下文包驱动。"""

    backend_name = "demo"
    adapter_label = "本地演示"

    def __init__(self, data_root: str | None = None):
        self.data_root = data_root

    def describe(self) -> dict:
        return {
            "backend": self.backend_name,
            "adapter": self.adapter_label,
            "configured": True,
            "engine_label": "当前引擎：本地演示",
        }

    async def stream_turn(self, req: AgentTurnRequest, packet: CompiledContextPacket) -> AsyncIterator[AgentStreamEvent]:
        run_id = "run_" + secrets.token_hex(8)
        started = time.perf_counter()
        seq = 0
        emitted = 0

        def ev(etype: str, data: dict) -> AgentStreamEvent:
            nonlocal seq, emitted
            seq += 1
            emitted += 1
            return AgentStreamEvent(type=etype, data=data, run_id=run_id, seq=seq)

        role_label = ROLE_LABELS.get(req.role, req.role)
        yield ev("meta", {
            "run_id": run_id, "adapter": self.backend_name, "adapter_label": self.adapter_label,
            "role": req.role, "role_label": role_label,
            "blind_preset": packet.blind_preset, "context_hash": packet.context_hash,
            "slots_summary": packet.slots_summary(),
        })

        slot1 = packet.slot1_hard_constraints
        slot2 = packet.slot2_target_knowledge
        slot3 = packet.slot3_student_twin
        mock = packet.blind_preset == "mock_exam_strict"
        identity = slot1.get("identity", {})
        targets = slot1.get("target_schools", [])
        cards = slot2.get("topic_cards", [])
        gaps = slot3.get("open_gap_titles", [])
        weak_nodes = slot3.get("weak_nodes", [])
        rules = slot1.get("personal_teaching_rules", [])

        # 根据四槽位真实内容拼装增量文本（不带思维链）
        delta_one = (
            f"我是你的{role_label}。先按你的{slot1.get('subject_domain', req.subject_domain)}口径核对硬约束："
            f"当前考季 {slot1.get('exam_cycle')}，距初试 {identity.get('days_to_exam')} 天，"
            f"每日可用 {identity.get('daily_minutes')} 分钟。"
        )
        if targets:
            t = targets[0]
            delta_one += f"目标院校以 {t.get('school_name') or t.get('school_code')} 为主攻档，"
            delta_one += "分数线与名额均以 slot1 中带 source_ref 的官方事实为准。"
        yield ev("text_delta", {"text": delta_one})
        await asyncio.sleep(0)

        delta_two = f"你的问题是：「{req.query or '围绕当前薄弱点做一次梳理'}」。"
        if mock:
            delta_two += "当前处于全真模考强隔离模式，我不会给出考纲知识、真题解析、模板与病灶内容，只保留规则约束与审题提示。"
        else:
            if cards:
                titles = "、".join(c.get("title", "") for c in cards[:3])
                delta_two += f"我从知识库定位到 {len(cards)} 张相关卡片：{titles}。"
            if gaps:
                delta_two += f"个人认知档案里仍有 {len(gaps)} 个未销项盲区，其中「{gaps[0].get('title', '')}」命中 {gaps[0].get('hit_count', 1)} 次。"
            elif weak_nodes:
                delta_two += f"当前最薄弱的考纲节点是「{weak_nodes[0].get('node_title', '')}」，正确率 {weak_nodes[0].get('accuracy_rate')}。"
        yield ev("text_delta", {"text": delta_two})
        await asyncio.sleep(0)

        hint_rule = "先写断点诊断，再决定是否套用公式；不要跳过前提检查。"
        if rules:
            hint_rule = str(rules[0].get("statement") or hint_rule)
        delta_three = (
            f"按你的个体教学规则执行：{hint_rule} 建议下一步先用自己的话复述关键前提，"
            "再动笔完成一道同型变式题；若卡在某一步，把断点写出来，我再逐层给提示。"
        )
        yield ev("text_delta", {"text": delta_three})
        await asyncio.sleep(0)

        # 整块公式一次性下发（不在 text_delta 中拆散）
        latex = _LATEX_BY_DOMAIN.get(req.subject_domain, _LATEX_DEFAULT)
        yield ev("latex_block", {"latex": latex})
        await asyncio.sleep(0)

        # 结构化产物
        drill_title = "对本回合核心前提做一次最小验证"
        if weak_nodes and not mock:
            drill_title = f"围绕「{weak_nodes[0].get('node_title', '')}」的同型变式"
        elif cards and not mock:
            drill_title = f"围绕「{cards[0].get('title', '')}」的前提核查"
        yield ev("artifact", {
            "kind": "drill",
            "title": drill_title,
            "payload": {
                "tier": "L1_isomorphic",
                "question": "写出本题成立前必须先确认的两个条件，并给出一个反例说明缺失条件时结论失效。",
                "answer": "需确认定义域/分母不为零与定理适用区间；反例可用分母为零导致无意义。",
                "source_context_hash": packet.context_hash,
            },
        })
        await asyncio.sleep(0)

        yield ev("action_chips", {"chips": [
            {"id": "mastered", "label": "掌握了", "action": "mark_mastered"},
            {"id": "to_review", "label": "加入复习库", "action": "add_to_review"},
            {"id": "l1_variant", "label": "出 L1 变式题", "action": "generate_l1_variant"},
            {"id": "open_gap", "label": "记入盲区", "action": "stage_gap"},
        ]})
        await asyncio.sleep(0)

        proposal_items: list[dict] = []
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
        proposal = WritebackProposal(status="staged", items=proposal_items, run_id=run_id)
        yield ev("writeback_proposal", proposal.to_dict())
        await asyncio.sleep(0)

        elapsed_ms = int((time.perf_counter() - started) * 1000)
        yield ev("done", {
            "run_id": run_id, "status": "ok", "adapter": self.backend_name,
            "context_hash": packet.context_hash, "event_count": emitted + 1,
            "duration_ms": elapsed_ms,
        })
