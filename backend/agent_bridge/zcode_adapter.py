"""开源 ZCode 多 Agent 适配器：隔离启动、stream-json 解析与会话落盘。"""
from __future__ import annotations

import asyncio
import json
import os
import re
import secrets
import shutil
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, AsyncIterator

from backend.agent_bridge.contracts import (
    AgentStreamEvent,
    AgentTurnRequest,
    CompiledContextPacket,
)
from backend.agent_bridge.gateway import AgentGateway
from backend.settings import PROJECT_ROOT, get_data_root, zcode_runs_root

_ENV_ALLOW_RE = re.compile(r"^(path|systemroot|windir|comspec|pathext|temp|tmp|tmpdir)$", re.I)

_BASE_INSTRUCTIONS = (
    "你是「研途」考研辅导多智能体协作层。严格遵守上下文包 slot1_hard_constraints 中的"
    "盲测隔离与反幻觉溯源红线；需要知识时调用 kaoyan_* MCP 工具按 entry_id 精读；"
    "禁止直接写入 active 状态。只输出给考生的干净回答与结构化内容。"
)


def _iso_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _controlled_env(isolated_home: Path) -> dict[str, str]:
    """仅继承系统必需的环境变量，不继承个人凭据/配置；强制隔离 HOME 与数据目录。"""
    env: dict[str, str] = {}
    for key, value in os.environ.items():
        if _ENV_ALLOW_RE.match(key):
            env[key] = value
    iso = str(isolated_home)
    env["HOME"] = iso
    env["USERPROFILE"] = iso
    env["ZCODE_DATA_BASE_DIR"] = iso
    env["ZCODE_STORAGE_DIR"] = iso
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return env


def _resolve_cli(cli_cmd: str | None = None, cjs_path: str | None = None) -> tuple[str, list[str], bool]:
    cli = (cli_cmd if cli_cmd is not None else os.environ.get("ZCODE_CLI_CMD", "")).strip()
    cjs = (cjs_path if cjs_path is not None else os.environ.get("ZCODE_CJS_PATH", "")).strip()
    if cjs:
        node = shutil.which("node") or "node"
        return node, [cjs], Path(cjs).is_file()
    if cli:
        return cli, [], Path(cli).is_file()
    return "", [], False


def build_prompt_text(req: AgentTurnRequest, packet: CompiledContextPacket) -> str:
    """把角色指令与四槽位上下文包拼成单条 prompt 文本（作为参数数组元素传递，不拼 shell）。"""
    context_json = json.dumps(packet.to_dict(), ensure_ascii=False, separators=(",", ":"))
    return (
        f"{_BASE_INSTRUCTIONS}\n"
        f"角色：{req.role}\n领域：{req.subject_domain}\n"
        f"盲测预设：{req.blind_preset}\n"
        f"用户问题：{req.query}\n"
        f"上下文包（四槽位 JSON）：{context_json}"
    )


def build_launch_spec(req: AgentTurnRequest, packet: CompiledContextPacket, *,
                      cli_cmd: str | None = None, cjs_path: str | None = None,
                      workdir: str | Path | None = None,
                      data_root: str | Path | None = None,
                      timeout_sec: int | None = None) -> dict[str, Any]:
    """构造 subprocess 启动规格：参数数组、shell=False、隔离目录、受控环境白名单。"""
    executable, base_args, cli_exists = _resolve_cli(cli_cmd, cjs_path)
    run_id = "zr_" + secrets.token_hex(8)
    base_root = Path(data_root) if data_root else get_data_root()
    runs_root = zcode_runs_root(base_root)
    isolated_home = runs_root / req.user_id / run_id
    (isolated_home / "sessions").mkdir(parents=True, exist_ok=True)
    cwd = str(Path(workdir).resolve() if workdir else PROJECT_ROOT)

    prompt = build_prompt_text(req, packet)
    args: list[str] = list(base_args) + [
        "--prompt", prompt,
        "--cwd", cwd,
        "--mode", "yolo",
        "--disallowed-tools", "AskUserQuestion EnterPlanMode ExitPlanMode",
        "--output-format", "stream-json",
        "--no-color",
    ]
    if req.session_id:
        args.extend(["--resume", str(req.session_id)])
    timeout = timeout_sec if timeout_sec is not None else int(os.environ.get("ZCODE_TIMEOUT_SEC") or 180)
    return {
        "executable": executable,
        "args": args,
        "shell": False,
        "cwd": cwd,
        "env": _controlled_env(isolated_home),
        "data_base_dir": str(isolated_home),
        "isolated_home": str(isolated_home),
        "run_id": run_id,
        "run_dir": str(isolated_home),
        "timeout_sec": int(timeout),
        "cli_configured": bool(executable and cli_exists),
        "resume_session_id": req.session_id,
        "output_format": "stream-json",
    }


class _EventSeq:
    def __init__(self, run_id: str):
        self.run_id = run_id
        self.seq = 0

    def make(self, etype: str, data: dict) -> AgentStreamEvent:
        self.seq += 1
        return AgentStreamEvent(type=etype, data=data, run_id=self.run_id, seq=self.seq)


def _extract_session_ids(obj: dict) -> tuple[str, str]:
    session_id = str(obj.get("sessionId") or obj.get("session_id") or "")
    trace_id = str(obj.get("traceId") or obj.get("trace_id") or "")
    msg = obj.get("message")
    if isinstance(msg, dict):
        session_id = session_id or str(msg.get("sessionId") or msg.get("session_id") or "")
        trace_id = trace_id or str(msg.get("traceId") or msg.get("trace_id") or "")
    return session_id, trace_id


def parse_stream_json_line(line: str, *, run_id: str = "", seq_start: int = 0) -> list[AgentStreamEvent]:
    """解析开源 ZCode `--output-format stream-json` 单行输出为统一事件列表。

    支持 result / assistant(message.content) / system(init) / text / error / done 等形态，
    正确提取文本增量与 sessionId / traceId。
    """
    raw = (line or "").strip()
    if not raw:
        return []
    try:
        obj = json.loads(raw)
    except ValueError:
        return []
    if not isinstance(obj, dict):
        return []
    session_id, trace_id = _extract_session_ids(obj)
    seq = seq_start
    events: list[AgentStreamEvent] = []

    def make(etype: str, data: dict) -> AgentStreamEvent:
        nonlocal seq
        seq += 1
        d = dict(data)
        if session_id:
            d.setdefault("session_id", session_id)
        if trace_id:
            d.setdefault("trace_id", trace_id)
        return AgentStreamEvent(type=etype, data=d, run_id=run_id, seq=seq)

    otype = str(obj.get("type") or obj.get("event") or "").strip().lower()
    subtype = str(obj.get("subtype") or "").strip().lower()

    texts: list[str] = []
    if isinstance(obj.get("text"), str):
        texts.append(obj["text"])
    elif isinstance(obj.get("delta"), str):
        texts.append(obj["delta"])
    elif isinstance(obj.get("content"), str):
        texts.append(obj["content"])
    if otype in ("result", "done") and isinstance(obj.get("result"), str):
        texts.append(obj["result"])
    msg = obj.get("message")
    if isinstance(msg, dict):
        content = msg.get("content")
        if isinstance(content, str):
            texts.append(content)
        elif isinstance(content, list):
            for block in content:
                if isinstance(block, dict) and block.get("type") in ("text", "output_text"):
                    t = block.get("text")
                    if isinstance(t, str) and t:
                        texts.append(t)

    seen_text = set()
    for t in texts:
        if t and t not in seen_text:
            seen_text.add(t)
            events.append(make("text_delta", {"text": t}))

    if otype in ("system", "meta", "init") and (session_id or trace_id or subtype == "init"):
        events.append(make("meta", {
            "session_id": session_id, "trace_id": trace_id, "subtype": subtype or "init",
            "model": obj.get("model", ""),
        }))

    if otype in ("error",):
        events.append(make("error", {
            "code": str(obj.get("code") or "ZCODE_STREAM_ERROR"),
            "message": str(obj.get("message") or obj.get("error") or "ZCode 流式运行返回错误"),
        }))
    elif otype in ("result", "done") or (session_id and not events):
        is_error = bool(obj.get("is_error") or obj.get("isError") or False)
        events.append(make("done", {
            "status": "error" if is_error else "ok",
            "session_id": session_id, "trace_id": trace_id,
            "result": obj.get("result") if isinstance(obj.get("result"), str) else "",
            "raw_type": otype or "result",
        }))
    return events


def _write_session_record(run_dir: str, record: dict) -> str:
    d = Path(run_dir) / "sessions"
    d.mkdir(parents=True, exist_ok=True)
    path = d / f"{record.get('run_id', 'run')}.json"
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    return str(path)


class ZCodeOpenSourceAdapter(AgentGateway):
    """通过参数数组启动开源 ZCode CLI（shell=False），把 stream-json 映射为统一事件。"""

    backend_name = "zcode"
    adapter_label = "开源 ZCode"

    def __init__(self, data_root: str | None = None, cli_cmd: str | None = None,
                 cjs_path: str | None = None):
        self.data_root = data_root
        self.cli_cmd = cli_cmd
        self.cjs_path = cjs_path

    def build_launch_spec(self, req: AgentTurnRequest, packet: CompiledContextPacket) -> dict:
        return build_launch_spec(
            req, packet, cli_cmd=self.cli_cmd, cjs_path=self.cjs_path,
            data_root=self.data_root,
        )

    def describe(self) -> dict:
        executable, base_args, exists = _resolve_cli(self.cli_cmd, self.cjs_path)
        configured = bool(executable and exists)
        return {
            "backend": self.backend_name,
            "adapter": self.adapter_label,
            "configured": configured,
            "engine_label": "当前引擎：开源 ZCode" if configured else "当前引擎：开源 ZCode（未配置 CLI 路径）",
            "executable": executable,
            "base_args": base_args,
        }

    async def stream_turn(self, req: AgentTurnRequest, packet: CompiledContextPacket) -> AsyncIterator[AgentStreamEvent]:
        events = _EventSeq("")
        spec = self.build_launch_spec(req, packet)
        run_id = spec["run_id"]
        events.run_id = run_id

        yield events.make("meta", {
            "run_id": run_id, "adapter": self.backend_name, "adapter_label": self.adapter_label,
            "role": req.role, "blind_preset": req.blind_preset,
            "context_hash": packet.context_hash, "slots_summary": packet.slots_summary(),
            "configured": spec["cli_configured"],
        })

        if not spec["cli_configured"]:
            yield events.make("error", {
                "code": "ZCODE_CLI_NOT_CONFIGURED",
                "message": "未配置开源 ZCode CLI 路径（请设置 ZCODE_CLI_CMD 或 ZCODE_CJS_PATH 指向真实可执行文件）",
                "run_id": run_id,
            })
            yield events.make("done", {
                "run_id": run_id, "status": "error", "adapter": self.backend_name,
                "context_hash": packet.context_hash, "event_count": events.seq + 1,
            })
            return

        started_at = _iso_now()
        started = time.perf_counter()
        session_id = ""
        trace_id = ""
        record_lines: list[str] = []
        event_types: list[str] = []
        timed_out = False
        exit_code: int | None = None
        done_emitted = False
        stderr_text = ""

        try:
            proc = await asyncio.create_subprocess_exec(
                spec["executable"], *spec["args"],
                cwd=spec["cwd"], env=spec["env"],
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                shell=False,
            )
        except FileNotFoundError:
            yield events.make("error", {
                "code": "ZCODE_CLI_NOT_FOUND",
                "message": f"未找到可执行文件：{spec['executable']}",
                "run_id": run_id,
            })
            yield events.make("done", {"run_id": run_id, "status": "error",
                                       "adapter": self.backend_name, "context_hash": packet.context_hash})
            return

        async def _drain_stderr() -> str:
            chunks = []
            assert proc.stderr is not None
            while True:
                chunk = await proc.stderr.readline()
                if not chunk:
                    break
                chunks.append(chunk.decode("utf-8", errors="replace"))
            return "".join(chunks)

        stderr_task = asyncio.create_task(_drain_stderr())
        deadline = time.monotonic() + float(spec["timeout_sec"])
        try:
            assert proc.stdout is not None
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    timed_out = True
                    break
                try:
                    raw = await asyncio.wait_for(proc.stdout.readline(), timeout=remaining)
                except asyncio.TimeoutError:
                    timed_out = True
                    break
                if not raw:
                    break
                line = raw.decode("utf-8", errors="replace").strip()
                if not line:
                    continue
                record_lines.append(line[:4000])
                for ev in parse_stream_json_line(line, run_id=run_id, seq_start=events.seq):
                    events.seq = ev.seq
                    if ev.data.get("session_id"):
                        session_id = session_id or ev.data["session_id"]
                    if ev.data.get("trace_id"):
                        trace_id = trace_id or ev.data["trace_id"]
                    event_types.append(ev.type)
                    if ev.type == "done":
                        done_emitted = True
                    yield ev
            if timed_out:
                try:
                    proc.kill()
                except ProcessLookupError:
                    pass
            exit_code = await proc.wait()
            stderr_text = await stderr_task
        finally:
            if proc.returncode is None:
                try:
                    proc.kill()
                    await proc.wait()
                except ProcessLookupError:
                    pass
            if not stderr_task.done():
                stderr_task.cancel()

        if timed_out:
            yield events.make("error", {
                "code": "ZCODE_TIMEOUT",
                "message": f"开源 ZCode 执行超过 {spec['timeout_sec']} 秒已终止",
                "run_id": run_id, "timeout_sec": spec["timeout_sec"],
            })
            event_types.append("error")
        if not done_emitted:
            done_ev = events.make("done", {
                "run_id": run_id, "status": "error" if (timed_out or exit_code != 0) else "ok",
                "adapter": self.backend_name, "context_hash": packet.context_hash,
                "exit_code": exit_code, "session_id": session_id, "trace_id": trace_id,
                "event_count": events.seq + 1,
            })
            event_types.append("done")
            yield done_ev

        record = {
            "run_id": run_id, "user_id": req.user_id, "role": req.role,
            "subject_domain": req.subject_domain, "query": req.query,
            "session_id": session_id, "trace_id": trace_id,
            "context_hash": packet.context_hash, "blind_preset": req.blind_preset,
            "started_at": started_at, "ended_at": _iso_now(),
            "duration_ms": int((time.perf_counter() - started) * 1000),
            "exit_code": exit_code, "timed_out": timed_out,
            "event_types": event_types, "lines": record_lines,
            "stderr": stderr_text[:4000],
            "data_base_dir": spec["data_base_dir"],
        }
        try:
            record_path = _write_session_record(spec["run_dir"], record)
            if record_path:
                pass
        except OSError:
            pass
