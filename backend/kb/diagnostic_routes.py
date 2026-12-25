"""自适应知识摸底引擎独立 FastAPI 路由模块（零冲突可插拔挂载）。

说明：
- 本模块独立提供 `router`（前缀 `/api/diagnostic`）与 `create_diagnostic_app()` 工厂，
  主服务后续仅需一行 `app.include_router(diagnostic_router)` 即可无缝接入，
  当前不触碰 `backend/main.py` 等任何在途共享文件。
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body, FastAPI, HTTPException, Query, Request

from backend.kb.adaptive_diagnostic import AdaptiveDiagnosticEngine, DiagnosticError
from backend.settings import get_data_root

router = APIRouter(prefix="/api/diagnostic", tags=["adaptive-diagnostic"])


def _resolve_uid(request: Request | None = None, payload: dict[str, Any] | None = None, explicit: str | None = None) -> str:
    if explicit and str(explicit).strip():
        return str(explicit).strip()
    if isinstance(payload, dict) and payload.get("user_id"):
        return str(payload["user_id"]).strip()
    if request is not None:
        hdr = request.headers.get("X-Kaoyan-User", "").strip()
        if hdr:
            return hdr
    return "u_demo"


def _engine(data_root: Path | None = None) -> AdaptiveDiagnosticEngine:
    return AdaptiveDiagnosticEngine(data_root=data_root or get_data_root())


def _raise_http(exc: DiagnosticError) -> None:
    raise HTTPException(
        status_code=exc.http_status,
        detail={"code": exc.code, "message": exc.detail},
    ) from exc


@router.get("/domains")
def list_diagnostic_domains() -> dict[str, Any]:
    """返回当前支持的摸底学科列表与建议题量。"""
    try:
        eng = _engine()
        return {"ok": True, "domains": eng.list_domains()}
    except DiagnosticError as exc:
        _raise_http(exc)


@router.post("/sessions")
def start_diagnostic_session(
    request: Request,
    payload: dict[str, Any] = Body(default_factory=dict),
) -> dict[str, Any]:
    """开启一场新的 5–8 题自适应知识摸底。"""
    uid = _resolve_uid(request, payload)
    try:
        eng = _engine()
        return eng.start_session(
            user_id=uid,
            domain=str(payload.get("domain") or "math2"),
            self_level=str(payload.get("self_level") or "standard"),
            min_questions=payload.get("min_questions"),
            max_questions=payload.get("max_questions"),
            exam_cycle=int(payload.get("exam_cycle") or 2027),
        )
    except DiagnosticError as exc:
        _raise_http(exc)


@router.get("/sessions")
def list_diagnostic_sessions(
    request: Request,
    user_id: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
) -> dict[str, Any]:
    """列出考生近期的摸底记录。"""
    uid = _resolve_uid(request, explicit=user_id)
    try:
        eng = _engine()
        return {"ok": True, "user_id": uid, "sessions": eng.list_sessions(uid, limit=limit)}
    except DiagnosticError as exc:
        _raise_http(exc)


@router.get("/sessions/{session_id}")
def get_diagnostic_session(
    session_id: str,
    request: Request,
    user_id: str | None = Query(default=None),
) -> dict[str, Any]:
    """查看或恢复指定摸底会话（进行中返回当前题，已完成返回报告）。"""
    uid = _resolve_uid(request, explicit=user_id)
    try:
        eng = _engine()
        return eng.get_session(uid, session_id)
    except DiagnosticError as exc:
        _raise_http(exc)


@router.post("/sessions/{session_id}/answer")
def submit_diagnostic_answer(
    session_id: str,
    request: Request,
    payload: dict[str, Any] = Body(default_factory=dict),
) -> dict[str, Any]:
    """提交当前题作答（或先跳过），返回即时解析与下一道动态调难度题目或最终报告。"""
    uid = _resolve_uid(request, payload)
    try:
        eng = _engine()
        return eng.submit_answer(
            user_id=uid,
            session_id=session_id,
            item_id=payload.get("item_id"),
            selected_option=payload.get("selected_option"),
            skipped=bool(payload.get("skipped", False)),
            elapsed_seconds=payload.get("elapsed_seconds"),
        )
    except DiagnosticError as exc:
        _raise_http(exc)


@router.post("/sessions/{session_id}/finish")
def finish_diagnostic_early(
    session_id: str,
    request: Request,
    payload: dict[str, Any] = Body(default_factory=dict),
) -> dict[str, Any]:
    """随时提前结束摸底并查看已生成的报告（遵循软阈值原则）。"""
    uid = _resolve_uid(request, payload)
    try:
        eng = _engine()
        return eng.finish_early(user_id=uid, session_id=session_id)
    except DiagnosticError as exc:
        _raise_http(exc)


@router.get("/sessions/{session_id}/report")
def get_diagnostic_report(
    session_id: str,
    request: Request,
    user_id: str | None = Query(default=None),
) -> dict[str, Any]:
    """获取诊断结论、前置薄弱根因链与学习顺序建议。"""
    uid = _resolve_uid(request, explicit=user_id)
    try:
        eng = _engine()
        return {"ok": True, "report": eng.get_report(user_id=uid, session_id=session_id)}
    except DiagnosticError as exc:
        _raise_http(exc)


@router.post("/sessions/{session_id}/stage-ukb")
def stage_diagnostic_to_ukb(
    session_id: str,
    request: Request,
    payload: dict[str, Any] = Body(default_factory=dict),
) -> dict[str, Any]:
    """将摸底发现的薄弱点暂存到个人知识库（仅允许 trial / candidate，绝不直写 active）。"""
    uid = _resolve_uid(request, payload)
    try:
        eng = _engine()
        return eng.stage_weaknesses_to_ukb(
            user_id=uid,
            session_id=session_id,
            staging_status=str(payload.get("staging_status") or "trial"),
            dry_run=bool(payload.get("dry_run", False)),
            force=bool(payload.get("force", False)),
        )
    except DiagnosticError as exc:
        _raise_http(exc)


def create_diagnostic_app() -> FastAPI:
    """构造可独立运行与自动化测试的 FastAPI 应用实例。"""
    app = FastAPI(title="研途 · 自适应知识摸底服务")
    app.include_router(router)
    return app
