"""OpenAI 兼容流式多 Agent 适配器（支持任意兼容 /chat/completions 的大模型端点与工具调用）。"""
from __future__ import annotations

import json
import os
import re
import secrets
import time
from typing import Any, AsyncIterator

import httpx

from backend.agent_bridge.contracts import (
    ROLE_LABELS,
    AgentStreamEvent,
    AgentTurnRequest,
    CompiledContextPacket,
    WritebackProposal,
)
from backend.agent_bridge.gateway import AgentGateway
from backend.agent_bridge.roles import (
    build_action_chips,
    build_system_prompt,
    get_role_spec,
)
from backend.settings import get_data_root
from backend.ukb_core.facade import KaoyanUkbFacade
from backend.ukb_core.writer import WRITABLE_STATUSES

_DISPLAY_MATH_RE = re.compile(r"\$\$(.+?)\$\$|\\\[(.+?)\\\]", re.DOTALL)
_THINK_BLOCK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)

# 运行时内存覆写（绝不落盘到受追踪文件）
_RUNTIME_CONFIG: dict[str, str] = {}


def set_runtime_llm_config(*, base_url: str | None = None, api_key: str | None = None, model: str | None = None) -> None:
    if base_url is not None:
        _RUNTIME_CONFIG["base_url"] = base_url.strip()
    if api_key is not None:
        _RUNTIME_CONFIG["api_key"] = api_key.strip()
    if model is not None:
        _RUNTIME_CONFIG["model"] = model.strip()


def resolve_llm_config() -> dict[str, str]:
    base_url = (_RUNTIME_CONFIG.get("base_url") or os.environ.get("KAOYAN_LLM_BASE_URL") or "https://api.openai.com/v1").strip().rstrip("/")
    api_key = (_RUNTIME_CONFIG.get("api_key") or os.environ.get("KAOYAN_LLM_API_KEY") or "").strip()
    model = (_RUNTIME_CONFIG.get("model") or os.environ.get("KAOYAN_LLM_MODEL") or "deepseek-chat").strip()
    return {"base_url": base_url, "api_key": api_key, "model": model}


def is_llm_configured() -> bool:
    cfg = resolve_llm_config()
    return bool(cfg["api_key"] and cfg["base_url"])


def _env_proxy_mounts() -> dict[str, httpx.AsyncHTTPTransport]:
    """从环境变量提取合法代理配置（绕过异常 NO_PROXY 条目同时保留代理通道）。"""
    mounts: dict[str, httpx.AsyncHTTPTransport] = {}
    candidates = (
        ("http://", os.environ.get("HTTP_PROXY") or os.environ.get("http_proxy")),
        ("https://", os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")),
        ("all://", os.environ.get("ALL_PROXY") or os.environ.get("all_proxy")),
    )
    for scheme, raw_url in candidates:
        url = (raw_url or "").strip()
        if not url:
            continue
        try:
            mounts[scheme] = httpx.AsyncHTTPTransport(proxy=url)
        except (ValueError, ImportError, httpx.InvalidURL):
            continue
    return mounts


def _create_async_client(timeout: float = 90.0) -> httpx.AsyncClient:
    """优先沿用系统代理配置；若 NO_PROXY 等环境变量导致 URL 解析异常则保留合法代理并回退。"""
    try:
        return httpx.AsyncClient(timeout=timeout)
    except httpx.InvalidURL:
        mounts = _env_proxy_mounts()
        if mounts:
            try:
                return httpx.AsyncClient(timeout=timeout, trust_env=False, mounts=mounts)
            except (ValueError, httpx.InvalidURL):
                pass
        return httpx.AsyncClient(timeout=timeout, trust_env=False)


def strip_think_blocks(text: str) -> str:
    return _THINK_BLOCK_RE.sub("", text or "")


def split_text_and_latex(text: str) -> list[tuple[str, str]]:
    """将完整文本按 $$...$$ 或 \\[...\\] 拆分为 (text_delta | latex_block, content) 序列。"""
    cleaned = strip_think_blocks(text)
    segments: list[tuple[str, str]] = []
    pos = 0
    for m in _DISPLAY_MATH_RE.finditer(cleaned):
        if m.start() > pos:
            chunk = cleaned[pos:m.start()]
            if chunk:
                segments.append(("text_delta", chunk))
        latex = (m.group(1) or m.group(2) or "").strip()
        if latex:
            segments.append(("latex_block", latex))
        pos = m.end()
    if pos < len(cleaned):
        tail = cleaned[pos:]
        if tail:
            segments.append(("text_delta", tail))
    return segments


_OPENAI_TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "kaoyan_consult_kb",
            "description": "按双盲门禁检索公共与个人 UKB 知识卡、未销项盲区与原理桥。",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "domain": {"type": "string"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "kaoyan_read_kb",
            "description": "按 entry_id 精读单张知识卡与来源出处。",
            "parameters": {
                "type": "object",
                "properties": {"entry_id": {"type": "string"}},
                "required": ["entry_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "kaoyan_get_student_twin",
            "description": "读取考生三维画像、薄弱节点与近期复盘摘要。",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "kaoyan_stage_evolution",
            "description": "提交个人学习盲区或教学经验候选（严禁直写 active，仅允许 trial/candidate/quarantined）。",
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "domain": {"type": "string"},
                    "pillar": {"type": "string", "enum": ["gap", "method", "insight", "pitfall"]},
                    "summary": {"type": "string"},
                    "status": {"type": "string", "enum": ["trial", "candidate", "quarantined"]},
                },
                "required": ["title", "domain", "summary"],
            },
        },
    },
]


def _execute_kb_tool(
    tool_name: str,
    args: dict[str, Any],
    req: AgentTurnRequest,
    facade: KaoyanUkbFacade,
    staged_proposals: list[dict[str, Any]],
) -> dict[str, Any]:
    if tool_name == "kaoyan_consult_kb":
        return facade.consult_topic(
            str(args.get("query") or req.query),
            domain=str(args.get("domain") or req.subject_domain),
            blind_preset=req.blind_preset,
        )
    if tool_name == "kaoyan_read_kb":
        return facade.read_entry(str(args.get("entry_id") or ""), blind_preset=req.blind_preset)
    if tool_name == "kaoyan_get_student_twin":
        snap = facade.get_glassbox_snapshot()
        return {
            "user_id": req.user_id,
            "open_gaps": snap.get("open_gaps", [])[:8],
            "personal_rules": snap.get("personal_rules", [])[:6],
        }
    if tool_name == "kaoyan_stage_evolution":
        st = str(args.get("status") or "trial")
        if st not in WRITABLE_STATUSES:
            return {"ok": False, "error": "INVALID_STATUS", "message": "严禁直写 active"}
        item = {
            "kind": "gap" if args.get("pillar", "gap") == "gap" else "lesson",
            "target_status": st,
            "pillar": str(args.get("pillar") or "gap"),
            "title": str(args.get("title") or "待验证经验"),
            "payload": {
                "domain": str(args.get("domain") or req.subject_domain),
                "gap_kind": "blocker",
                "title": str(args.get("title") or "待验证经验"),
                "goal": str(args.get("summary") or ""),
                "missing_mechanism": str(args.get("summary") or ""),
                "topic_slug": str(args.get("title") or "待验证经验"),
            },
        }
        staged_proposals.append(item)
        return {"ok": True, "staged": True, "title": item["title"], "status": st}
    return {"ok": False, "error": "UNKNOWN_TOOL"}


class OpenAICompatibleMultiAgentAdapter(AgentGateway):
    """接入 OpenAI 兼容流式大模型，并挂载受双盲守卫保护的 4 工具 UKB 循环。"""

    backend_name = "llm"
    adapter_label = "大模型直连"

    def __init__(self, data_root: str | None = None):
        self.data_root = data_root

    def describe(self) -> dict[str, Any]:
        cfg = resolve_llm_config()
        ready = bool(cfg["api_key"] and cfg["base_url"])
        return {
            "backend": self.backend_name,
            "adapter": self.adapter_label,
            "configured": ready,
            "model": cfg["model"],
            "base_url": cfg["base_url"],
            "engine_label": f"当前引擎：{cfg['model']}" if ready else "当前引擎：大模型直连（未配置密钥）",
        }

    async def stream_turn(self, req: AgentTurnRequest, packet: CompiledContextPacket) -> AsyncIterator[AgentStreamEvent]:
        run_id = "run_" + secrets.token_hex(8)
        started = time.perf_counter()
        seq = 0

        def ev(etype: str, data: dict) -> AgentStreamEvent:
            nonlocal seq
            seq += 1
            return AgentStreamEvent(type=etype, data=data, run_id=run_id, seq=seq)

        cfg = resolve_llm_config()
        role_label = ROLE_LABELS.get(req.role, req.role)
        yield ev("meta", {
            "run_id": run_id,
            "adapter": self.backend_name,
            "adapter_label": self.adapter_label,
            "role": req.role,
            "role_label": role_label,
            "model": cfg["model"],
            "blind_preset": packet.blind_preset,
            "context_hash": packet.context_hash,
            "slots_summary": packet.slots_summary(),
        })

        if not cfg["api_key"]:
            yield ev("error", {
                "code": "LLM_API_NOT_CONFIGURED",
                "message": "尚未配置 KAOYAN_LLM_API_KEY。请在环境变量或「AI 认知与接入」中配置 OpenAI 兼容端点后再切换大模型模式。",
            })
            yield ev("done", {
                "run_id": run_id,
                "status": "error",
                "adapter": self.backend_name,
                "context_hash": packet.context_hash,
                "event_count": seq + 1,
                "duration_ms": int((time.perf_counter() - started) * 1000),
            })
            return

        root = self.data_root or str(get_data_root())
        cycle = int(packet.slot1_hard_constraints.get("exam_cycle") or 2027)
        facade = KaoyanUkbFacade(root, req.user_id, current_exam_cycle=cycle)
        spec = get_role_spec(req.role)
        context_json = json.dumps({
            "slot1_hard_constraints": packet.slot1_hard_constraints,
            "slot2_target_knowledge": packet.slot2_target_knowledge,
            "slot3_student_twin": packet.slot3_student_twin,
            "slot4_drilldown_index": packet.slot4_drilldown_index,
        }, ensure_ascii=False)
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": build_system_prompt(req, packet)},
            {"role": "user", "content": f"【本轮四槽上下文】\n{context_json}\n\n【考生提问】\n{req.query}"},
        ]
        endpoint = f"{cfg['base_url']}/chat/completions"
        headers = {
            "Authorization": f"Bearer {cfg['api_key']}",
            "Content-Type": "application/json",
        }
        staged_proposals: list[dict[str, Any]] = []
        full_answer = ""

        try:
            async with _create_async_client(timeout=90.0) as client:
                # 先执行最多 2 轮工具调用（非流式，确保稳定解析 tool_calls）
                for _ in range(2):
                    resp = await client.post(endpoint, headers=headers, json={
                        "model": cfg["model"],
                        "messages": messages,
                        "tools": _OPENAI_TOOLS,
                        "tool_choice": "auto",
                        "temperature": 0.4,
                    })
                    if resp.status_code >= 400:
                        yield ev("error", {
                            "code": f"LLM_HTTP_{resp.status_code}",
                            "message": f"模型接口返回异常（{resp.status_code}）",
                        })
                        yield ev("done", {
                            "run_id": run_id, "status": "error", "adapter": self.backend_name,
                            "context_hash": packet.context_hash, "event_count": seq + 1,
                            "duration_ms": int((time.perf_counter() - started) * 1000),
                        })
                        return
                    try:
                        body = resp.json()
                    except ValueError:
                        yield ev("error", {
                            "code": "LLM_BAD_RESPONSE",
                            "message": "模型接口返回了非 JSON 响应，请检查接口地址是否正确。",
                        })
                        yield ev("done", {
                            "run_id": run_id, "status": "error", "adapter": self.backend_name,
                            "context_hash": packet.context_hash, "event_count": seq + 1,
                            "duration_ms": int((time.perf_counter() - started) * 1000),
                        })
                        return
                    if not isinstance(body, dict):
                        body = {}
                    msg = ((body.get("choices") or [{}])[0]).get("message") or {}
                    tool_calls = msg.get("tool_calls") or []
                    if not tool_calls:
                        full_answer = str(msg.get("content") or "")
                        break
                    messages.append(msg)
                    for tc in tool_calls:
                        fn = tc.get("function") or {}
                        name = str(fn.get("name") or "")
                        try:
                            args = json.loads(fn.get("arguments") or "{}")
                        except ValueError:
                            args = {}
                        tool_res = _execute_kb_tool(name, args, req, facade, staged_proposals)
                        messages.append({
                            "role": "tool",
                            "tool_call_id": tc.get("id", ""),
                            "content": json.dumps(tool_res, ensure_ascii=False),
                        })

                if not full_answer:
                    # 工具调用完成后流式拉取最终回答
                    async with client.stream("POST", endpoint, headers=headers, json={
                        "model": cfg["model"],
                        "messages": messages,
                        "stream": True,
                        "temperature": 0.4,
                    }) as sresp:
                        if sresp.status_code >= 400:
                            yield ev("error", {
                                "code": f"LLM_HTTP_{sresp.status_code}",
                                "message": f"流式模型接口返回异常（{sresp.status_code}）",
                            })
                            yield ev("done", {
                                "run_id": run_id, "status": "error", "adapter": self.backend_name,
                                "context_hash": packet.context_hash, "event_count": seq + 1,
                                "duration_ms": int((time.perf_counter() - started) * 1000),
                            })
                            return
                        chunks: list[str] = []
                        async for line in sresp.aiter_lines():
                            if not line.startswith("data: "):
                                continue
                            raw = line[6:].strip()
                            if raw == "[DONE]":
                                break
                            try:
                                frame = json.loads(raw)
                                delta = ((frame.get("choices") or [{}])[0].get("delta") or {}).get("content") or ""
                                if delta:
                                    chunks.append(str(delta))
                            except ValueError:
                                continue
                        full_answer = "".join(chunks)
        except (httpx.HTTPError, httpx.InvalidURL) as exc:
            yield ev("error", {"code": "LLM_NETWORK_ERROR", "message": f"连接模型服务失败：{exc}"})
            yield ev("done", {
                "run_id": run_id, "status": "error", "adapter": self.backend_name,
                "context_hash": packet.context_hash, "event_count": seq + 1,
                "duration_ms": int((time.perf_counter() - started) * 1000),
            })
            return

        # 剥离 <think> 思考块并将 $$...$$ 整块拆出为 latex_block
        segments = split_text_and_latex(full_answer)
        if not segments:
            yield ev("text_delta", {"text": "已完成本轮推理，请给出更具体的题干或步骤以便继续诊断。"})
        for seg_type, seg_val in segments:
            if seg_type == "latex_block":
                yield ev("latex_block", {"latex": seg_val})
            else:
                yield ev("text_delta", {"text": seg_val})

        mock = packet.blind_preset == "mock_exam_strict"
        yield ev("artifact", {
            "kind": "role_note",
            "title": f"{spec.label}本轮要点",
            "payload": {
                "question": f"围绕「{req.query[:60]}」已完成推理，建议立即用一道最小题验证。",
                "answer": "已遵循双盲隔离与考情溯源红线。" if mock else "可将关键结论点「记入盲区」或「出 L1 变式题」固化。",
                "source_context_hash": packet.context_hash,
            },
        })
        yield ev("action_chips", {"chips": build_action_chips(req.role, req.subject_domain, mock)})
        proposal = WritebackProposal(status="staged", items=staged_proposals, run_id=run_id)
        yield ev("writeback_proposal", proposal.to_dict())
        yield ev("done", {
            "run_id": run_id,
            "status": "ok",
            "adapter": self.backend_name,
            "context_hash": packet.context_hash,
            "event_count": seq + 1,
            "duration_ms": int((time.perf_counter() - started) * 1000),
        })
