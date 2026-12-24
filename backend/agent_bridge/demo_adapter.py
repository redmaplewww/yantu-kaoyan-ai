"""10 角色本地专家适配器：基于真实 CompiledContextPacket 输出完整 SSE 事件链。"""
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
from backend.agent_bridge.roles import run_local_specialist_turn


class DemoRuleAdapter(AgentGateway):
    """本地专家规则引擎：零外部依赖、默认开启，完全由四槽上下文与 10 角色编排驱动。"""

    backend_name = "demo"
    adapter_label = "本地专家"

    def __init__(self, data_root: str | None = None):
        self.data_root = data_root

    def describe(self) -> dict:
        return {
            "backend": self.backend_name,
            "adapter": self.adapter_label,
            "configured": True,
            "engine_label": "当前引擎：本地演示（10 角色专家引擎）",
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

        result = run_local_specialist_turn(req, packet)
        role_label = ROLE_LABELS.get(req.role, req.role)
        yield ev("meta", {
            "run_id": run_id,
            "adapter": self.backend_name,
            "adapter_label": self.adapter_label,
            "role": req.role,
            "role_label": role_label,
            "blind_preset": packet.blind_preset,
            "context_hash": packet.context_hash,
            "slots_summary": packet.slots_summary(),
            "collaborator_hint": result.get("collaborator_hint"),
        })

        for delta in result["deltas"]:
            yield ev("text_delta", {"text": delta})
            await asyncio.sleep(0)

        yield ev("latex_block", {"latex": result["latex"]})
        await asyncio.sleep(0)

        yield ev("artifact", result["artifact"])
        await asyncio.sleep(0)

        yield ev("action_chips", {"chips": result["chips"]})
        await asyncio.sleep(0)

        proposal = WritebackProposal(status="staged", items=result["proposal_items"], run_id=run_id)
        yield ev("writeback_proposal", proposal.to_dict())
        await asyncio.sleep(0)

        elapsed_ms = int((time.perf_counter() - started) * 1000)
        yield ev("done", {
            "run_id": run_id,
            "status": "ok",
            "adapter": self.backend_name,
            "context_hash": packet.context_hash,
            "event_count": emitted + 1,
            "duration_ms": elapsed_ms,
        })
