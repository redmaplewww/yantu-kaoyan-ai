"""Assemble the AnchorLine Version 3 six-tab Workbench HTML for the online Web hub."""

from __future__ import annotations

from typing import Any

from .workbench import render_workbench_html
from .web_hub_views import HUB_LIVE_ADAPTER_JS


def _initial_project_name(initial_project_id: str, projects: list[dict[str, Any]]) -> str:
    for project in projects:
        if str(project.get("project_id", "")) == str(initial_project_id):
            return str(project.get("project_name") or project.get("project_id") or "AnchorLine 基线主航道")
    return "AnchorLine 基线主航道"


def render_hub_html(
    projects: list[dict[str, Any]],
    csrf_token: str,
    *,
    initial_project_id: str = "",
) -> str:
    """Render the exact same Version 3 workbench shell used by the offline WORKBENCH.html.

    The only differences are the live-hub CSRF meta tag, the ``anchorline-hub-config`` JSON block
    and the injected adapter JS (a plain string, so ``workbench*.py`` never imports ``web_hub*.py``).
    """
    return render_workbench_html(
        {"initialized": False, "_hub_loading": True},
        live_hub={
            "csrf_token": csrf_token,
            "initial_project_id": initial_project_id,
            "projects": projects,
            "page_title": _initial_project_name(initial_project_id, projects),
        },
        extra_js=HUB_LIVE_ADAPTER_JS,
    )
