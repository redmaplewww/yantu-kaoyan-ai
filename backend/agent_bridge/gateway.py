"""AgentGateway 抽象基类与按环境变量/运行时覆盖切换的工厂。"""
from __future__ import annotations

import os
from abc import ABC, abstractmethod
from typing import Any, AsyncIterator

from backend.agent_bridge.contracts import AgentStreamEvent, AgentTurnRequest, CompiledContextPacket

_BACKEND_OVERRIDE: str | None = None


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


def set_backend_override(backend: str | None) -> None:
    """设置运行时默认后端（传 None 清除并恢复读取环境变量）。"""
    global _BACKEND_OVERRIDE
    if backend is None or not str(backend).strip():
        _BACKEND_OVERRIDE = None
        return
    _BACKEND_OVERRIDE = str(backend).strip().lower()


def normalize_backend_name(backend: str | None = None) -> str:
    raw = (backend or _BACKEND_OVERRIDE or os.environ.get("KAOYAN_AGENT_BACKEND") or "demo").strip().lower()
    if raw in ("zcode", "zcode_open_source", "zcode-open-source", "open_source"):
        return "zcode"
    if raw in ("llm", "openai", "openai_compat", "deepseek", "api"):
        return "llm"
    if raw == "auto":
        from backend.agent_bridge.llm_adapter import is_llm_configured
        if is_llm_configured():
            return "llm"
        from backend.agent_bridge.zcode_adapter import _resolve_cli
        _exe, _args, zcode_ready = _resolve_cli(
            os.environ.get("ZCODE_CLI_CMD") or None,
            os.environ.get("ZCODE_CJS_PATH") or None,
        )
        if zcode_ready:
            return "zcode"
        return "demo"
    return "demo"


def create_gateway(backend: str | None = None, data_root: str | None = None) -> AgentGateway:
    """工厂：KAOYAN_AGENT_BACKEND=demo|llm|zcode|auto（默认 demo）。"""
    name = normalize_backend_name(backend)
    if name == "zcode":
        from backend.agent_bridge.zcode_adapter import ZCodeOpenSourceAdapter
        return ZCodeOpenSourceAdapter(data_root=data_root)
    if name == "llm":
        from backend.agent_bridge.llm_adapter import OpenAICompatibleMultiAgentAdapter
        return OpenAICompatibleMultiAgentAdapter(data_root=data_root)
    from backend.agent_bridge.demo_adapter import DemoRuleAdapter
    return DemoRuleAdapter(data_root=data_root)
