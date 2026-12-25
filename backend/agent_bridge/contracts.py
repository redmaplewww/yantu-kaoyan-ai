"""Agent 接入统一契约：角色、四槽位上下文包、回合请求、SSE 事件与写回提案。"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from backend.ukb_core.domain_pack import now_iso


class AgentRole(str, Enum):
    """10 类专业角色（多 Agent 编排的稳定标识）。"""

    planner = "planner"
    school_advisor = "school_advisor"
    math_tutor = "math_tutor"
    feynman_challenger = "feynman_challenger"
    examiner = "examiner"
    english_coach = "english_coach"
    politics_guard = "politics_guard"
    major_ta = "major_ta"
    grader = "grader"
    reexam_interviewer = "reexam_interviewer"

    @classmethod
    def coerce(cls, value: Any) -> "AgentRole":
        if isinstance(value, cls):
            return value
        raw = str(value or "").strip().lower()
        alias_map = {
            "feynman_coach": cls.feynman_challenger,
            "feynman": cls.feynman_challenger,
            "politics_tutor": cls.politics_guard,
            "politics": cls.politics_guard,
            "major_tutor": cls.major_ta,
            "major": cls.major_ta,
            "drill_generator": cls.examiner,
            "variant_examiner": cls.examiner,
            "exam_grader": cls.grader,
            "essay_grader": cls.grader,
            "reexam": cls.reexam_interviewer,
            "interviewer": cls.reexam_interviewer,
            "school": cls.school_advisor,
            "english": cls.english_coach,
            "math": cls.math_tutor,
            "plan": cls.planner,
        }
        if raw in alias_map:
            return alias_map[raw]
        try:
            return cls(raw)
        except ValueError:
            return cls.math_tutor


ROLE_LABELS: dict[str, str] = {
    "planner": "规划师",
    "school_advisor": "择校参谋",
    "math_tutor": "数学导师",
    "feynman_challenger": "费曼较真学生",
    "examiner": "出题官",
    "english_coach": "英语教练",
    "politics_guard": "政治排雷官",
    "major_ta": "专业课助教",
    "grader": "阅卷官",
    "reexam_interviewer": "复试面试官",
}


@dataclass
class CompiledContextPacket:
    """无 RAG 四槽位上下文包（context_hash 为 SHA-256 稳定摘要）。"""

    user_id: str
    agent_role: str
    subject_domain: str
    query: str
    blind_preset: str
    target_node_id: str | None
    max_chars: int
    context_hash: str
    slot1_hard_constraints: dict
    slot2_target_knowledge: dict
    slot3_student_twin: dict
    slot4_drilldown_index: dict
    excluded_categories: list[str]
    generated_at: str
    total_chars: int = 0

    def to_dict(self) -> dict:
        return {
            "user_id": self.user_id,
            "agent_role": self.agent_role,
            "subject_domain": self.subject_domain,
            "query": self.query,
            "blind_preset": self.blind_preset,
            "target_node_id": self.target_node_id,
            "max_chars": self.max_chars,
            "context_hash": self.context_hash,
            "slot1_hard_constraints": self.slot1_hard_constraints,
            "slot2_target_knowledge": self.slot2_target_knowledge,
            "slot3_student_twin": self.slot3_student_twin,
            "slot4_drilldown_index": self.slot4_drilldown_index,
            "excluded_categories": self.excluded_categories,
            "generated_at": self.generated_at,
            "total_chars": self.total_chars,
        }

    # 兼容 Pydantic 风格的调用习惯
    def model_dump(self) -> dict:
        return self.to_dict()

    def slots_summary(self) -> dict:
        return {
            "slot1_keys": sorted(self.slot1_hard_constraints.keys()),
            "slot2_card_count": len(self.slot2_target_knowledge.get("topic_cards", [])),
            "slot3_open_gap_count": len(self.slot3_student_twin.get("open_gap_titles", [])),
            "slot4_entry_count": len(self.slot4_drilldown_index.get("entries", [])),
            "excluded_categories": self.excluded_categories,
        }


@dataclass
class AgentTurnRequest:
    user_id: str = "u_demo"
    role: str = "math_tutor"
    subject_domain: str = "math2"
    query: str = ""
    target_node_id: str | None = None
    blind_preset: str = "normal_study"
    session_id: str | None = None
    max_chars: int = 12000
    action: str | None = None
    history: list[dict[str, str]] = field(default_factory=list)

    def __post_init__(self):
        if isinstance(self.role, AgentRole):
            self.role = self.role.value
        else:
            self.role = AgentRole.coerce(self.role).value

    @classmethod
    def from_dict(cls, data: dict) -> "AgentTurnRequest":
        role = AgentRole.coerce(data.get("role") or data.get("agent_role") or "math_tutor")
        history: list[dict[str, str]] = []
        raw_history = data.get("history")
        if isinstance(raw_history, list):
            for item in raw_history:
                if not isinstance(item, dict):
                    continue
                msg_role = item.get("role")
                content = item.get("content")
                if msg_role in ("user", "assistant") and isinstance(content, str) and content.strip():
                    history.append({"role": msg_role, "content": content})
        return cls(
            user_id=str(data.get("user_id") or "u_demo"),
            role=role.value,
            subject_domain=str(data.get("subject_domain") or data.get("domain") or "math2"),
            query=str(data.get("query") or ""),
            target_node_id=data.get("target_node_id"),
            blind_preset=str(data.get("blind_preset") or "normal_study"),
            session_id=data.get("session_id"),
            max_chars=int(data.get("max_chars") or 12000),
            action=data.get("action"),
            history=history,
        )

    def to_dict(self) -> dict:
        return {
            "user_id": self.user_id, "role": self.role, "subject_domain": self.subject_domain,
            "query": self.query, "target_node_id": self.target_node_id,
            "blind_preset": self.blind_preset, "session_id": self.session_id,
            "max_chars": self.max_chars, "action": self.action,
            "history": self.history,
        }


@dataclass
class AgentStreamEvent:
    """统一 SSE 流事件：meta / text_delta / latex_block / artifact / action_chips /
    writeback_proposal / done / error。"""

    type: str
    data: dict = field(default_factory=dict)
    run_id: str = ""
    seq: int = 0
    ts: str = field(default_factory=now_iso)

    @property
    def event_type(self) -> str:
        return self.type

    def to_dict(self) -> dict:
        return {"type": self.type, "data": self.data, "run_id": self.run_id,
                "seq": self.seq, "ts": self.ts}


@dataclass
class WritebackProposal:
    """提交给 Personal UKB 的候选沉淀提案（仅允许 trial / candidate）。"""

    status: str = "staged"
    items: list[dict] = field(default_factory=list)
    run_id: str = ""
    created_at: str = field(default_factory=now_iso)

    def to_dict(self) -> dict:
        return {"status": self.status, "items": self.items,
                "run_id": self.run_id, "created_at": self.created_at}
