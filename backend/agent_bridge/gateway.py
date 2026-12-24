"""AgentGateway 抽象基类与按环境变量切换的工厂。"""
from __future__ import annotations

import os
from abc import ABC, abstractmethod
from typing import Any, AsyncIterator

from backend.agent_bridge.contracts import AgentStreamEvent, AgentTurnRequest, CompiledContextPacket


class AgentGateway(ABC):
    """统一 Agent 网关接口：无论内部编排多少子代理，对外只回吐标准流事件。"""

    backend_name: str = "base"
    adapter_label: str = "base"

    @abstractmethod
    def stream_turn(self, req: AgentTurnRequest, packet: CompiledContextPacket) -> AsyncIterator[AgentStreamEvent]:
        """流式产生 AgentStreamEvent。"""
        raise NotImplementedError

    def describe(self) -> dict[str, Any]:
        return {
            "backend": self.backend_name,
            "adapter": self.adapter_label,
            "configured": True,
        }


def normalize_backend_name(backend: str | None = None) -> str:
    raw = (backend or os.environ.get("KAOYAN_AGENT_BACKEND") or "demo").strip().lower()
    if raw in ("zcode", "zcode_open_source", "zcode-open-source", "open_source"):
        return "zcode"
    return "demo"


def create_gateway(backend: str | None = None, data_root: str | None = None) -> AgentGateway:
    """工厂：KAOYAN_AGENT_BACKEND=demo|zcode（默认 demo）。"""
    name = normalize_backend_name(backend)
    if name == "zcode":
        from backend.agent_bridge.zcode_adapter import ZCodeOpenSourceAdapter
        return ZCodeOpenSourceAdapter(data_root=data_root)
    from backend.agent_bridge.demo_adapter import DemoRuleAdapter
    return DemoRuleAdapter(data_root=data_root)
