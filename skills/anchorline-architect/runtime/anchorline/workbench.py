"""Blueprint-grade Interactive Workbench public entrypoint (assembling modular styles, canvas, views, and slimmed bundle)."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from html import escape as html_escape
from pathlib import Path
from typing import Any

from .diagrams import write_project_diagrams
from .docs_gen import check_artifacts_freshness, generate_companion_docs
from .session_trace import enrich_state_plain_metadata
from .store import anchor_dir, load_baseline, reconcile_physical_anchors
from .workbench_bundle import build_workbench_bundle as _build_workbench_bundle
from .workbench_canvas_js import WORKBENCH_CANVAS_JS
from .workbench_styles import WORKBENCH_CSS
from .workbench_views_core_js import WORKBENCH_VIEWS_CORE_JS
from .workbench_views_gov_js import WORKBENCH_VIEWS_GOV_JS

WORKBENCH_HTML_TEMPLATE = (
    '<!DOCTYPE html>\n'
    '<html lang="zh-CN" data-theme="light">\n'
    '<head>\n'
    '  <meta charset="UTF-8">\n'
    '  <meta name="viewport" content="width=device-width, initial-scale=1.0">\n'
    '  <meta name="anchorline-source" content="__SOURCE_SHA__">\n'
    '  <meta name="anchorline-workbench" content="__WB_SHA__">\n'
    '  <title>__PAGE_TITLE__</title>\n'
    '__EXTRA_HEAD__'
    '  <style>\n'
    + WORKBENCH_CSS
    + '\n  </style>\n'
    '</head>\n'
    '<body>\n'
    '  <div class="shell" id="app-root">\n'
    '    <nav class="nav-tabs nav-primary" role="tablist" aria-label="AnchorLine 版本 3 审核焦点驱动三视角工作台">\n'
    '      <button class="tab-btn active" type="button" role="tab" data-tab="triage">🎯 1. 作战总览 · 本轮重点审核台</button>\n'
    '      <button class="tab-btn" type="button" role="tab" data-tab="architecture">🗺️ 2. 架构全景画布</button>\n'
    '      <button class="tab-btn" type="button" data-main-ledger="1">📚 3. 全量基线底账</button>\n'
    '    </nav>\n'
    '    <nav class="nav-tabs nav-ledger" id="ledger-nav" role="tablist" aria-label="数据主线台账" hidden style="display:none;">\n'
    '      <button class="tab-btn" type="button" role="tab" data-tab="roadmap">主线进度与航向</button>\n'
    '      <button class="tab-btn" type="button" role="tab" data-tab="coupling">产品设计思路与三维耦合</button>\n'
    '      <button class="tab-btn" type="button" role="tab" data-tab="audit">改动冲击与 Session 追溯</button>\n'
    '      <button class="tab-btn" type="button" role="tab" data-tab="vault">参照排障库</button>\n'
    '      <button class="tab-btn" type="button" role="tab" data-tab="docs">红线·变更单·证据</button>\n'
    '    </nav>\n'
    '  </div>\n'
    '  <aside class="source-preview-drawer" id="source-preview-drawer" hidden aria-label="源码预览抽屉"></aside>\n'
    '  <div class="toast" id="toast"></div>\n'
    '__HUB_CONFIG_SCRIPT__'
    '  <script id="anchorline-data" type="application/json">__BUNDLE_JSON__</script>\n'
    '  <script>\n'
    '  (function () {\n'
    '    "use strict";\n'
    + WORKBENCH_VIEWS_CORE_JS
    + '\n'
    + WORKBENCH_CANVAS_JS
    + '\n'
    '    /* ---- Injected host adapter slot (string channel only; CD-005 never imports CD-010) ---- */\n'
    '__EXTRA_JS__\n'
    + WORKBENCH_VIEWS_GOV_JS
    + '\n  })();\n'
    '  </script>\n'
    '</body>\n'
    '</html>\n'
)

# One single pass over the template only: replacement payloads are never re-scanned, so a bundle
# (or a ``?project=`` id) containing a literal ``__WB_SHA__`` / ``__SOURCE_SHA__`` can never corrupt
# the document or the embedded JSON.
_WORKBENCH_PLACEHOLDER_RE = re.compile(
    r"__(SOURCE_SHA|PAGE_TITLE|EXTRA_HEAD|HUB_CONFIG_SCRIPT|BUNDLE_JSON|EXTRA_JS)__"
)
_WORKBENCH_META_RE = re.compile(r'(<meta name="anchorline-workbench" content=")[^"]*(")')


def _json_for_script(payload: Any) -> str:
    """Serialise JSON so a literal ``</script>`` can never break out of the host tag."""
    return json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")


def _resolve_page_project_name(
    bundle: dict[str, Any], live_hub: dict[str, Any] | None
) -> str:
    state = bundle.get("state") if isinstance(bundle.get("state"), dict) else {}
    meta = state.get("meta") if isinstance(state.get("meta"), dict) else {}
    project_name = str(meta.get("project_name") or "") if bundle.get("initialized") else ""
    if not project_name and isinstance(live_hub, dict):
        project_name = str(live_hub.get("page_title") or "")
        if not project_name:
            initial = str(live_hub.get("initial_project_id") or "")
            for project in live_hub.get("projects") or []:
                if not isinstance(project, dict):
                    continue
                if str(project.get("project_id", "")) == initial:
                    project_name = str(project.get("project_name") or "")
                    break
    return project_name or "AnchorLine Workbench"


def build_workbench_bundle(
    project_root: str | Path | None,
    *,
    live_audit: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Assemble complete self-contained JSON payload for the Workbench UI."""
    return _build_workbench_bundle(project_root, live_audit=live_audit)


def render_workbench_html(
    bundle: dict[str, Any],
    *,
    live_hub: dict[str, Any] | None = None,
    extra_js: str = "",
) -> str:
    """Render self-contained interactive Workbench HTML from a bundle dict.

    ``live_hub=None`` keeps the offline ``.anchorline/WORKBENCH.html`` contract 100% intact.
    When ``live_hub`` is provided (online 127.0.0.1:18920), a CSRF ``<meta>`` tag and the
    ``<script id="anchorline-hub-config">`` JSON block are injected, and ``extra_js`` is mounted
    inside the main IIFE so the hub adapter can reuse every workbench function without any
    ``workbench*.py`` importing ``web_hub*.py``.
    """
    project_name = _resolve_page_project_name(bundle, live_hub)
    safe_title = html_escape(f"{project_name} · AnchorLine 最高基线工作台", quote=True)
    safe_json = _json_for_script(bundle)

    extra_head = ""
    hub_config_script = ""
    if isinstance(live_hub, dict):
        csrf = html_escape(str(live_hub.get("csrf_token", "")), quote=True)
        extra_head = f'  <meta name="al-csrf" content="{csrf}">\n'
        hub_config = {
            "mode": "hub",
            "initial_project_id": str(live_hub.get("initial_project_id") or ""),
            "projects": live_hub.get("projects") or [],
        }
        hub_config_script = (
            '  <script id="anchorline-hub-config" type="application/json">'
            + _json_for_script(hub_config)
            + "</script>\n"
        )

    replacements = {
        "SOURCE_SHA": html_escape(str(bundle.get("source_sha256", "uninitialized")), quote=True),
        "PAGE_TITLE": safe_title,
        "EXTRA_HEAD": extra_head,
        "HUB_CONFIG_SCRIPT": hub_config_script,
        "BUNDLE_JSON": safe_json,
        "EXTRA_JS": extra_js or "",
    }
    draft = _WORKBENCH_PLACEHOLDER_RE.sub(lambda match: replacements[match.group(1)], WORKBENCH_HTML_TEMPLATE)

    stripped = _WORKBENCH_META_RE.sub(r"\1\2", draft)
    wb_hash = hashlib.sha256(stripped.encode("utf-8")).hexdigest()
    # Only the dedicated meta tag is stamped: a literal ``__WB_SHA__`` inside the embedded JSON
    # (or inside any other text) must survive verbatim.
    return _WORKBENCH_META_RE.sub(
        lambda match: f"{match.group(1)}{wb_hash}{match.group(2)}", draft, count=1
    )


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp_name, str(path))
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def render_all_project_artifacts(
    project_root: str | Path,
    *,
    live_audit: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Render SVG/Mermaid diagrams, companion docs, and fresh WORKBENCH.html."""
    root = Path(project_root).resolve()
    state = load_baseline(root)
    enriched = enrich_state_plain_metadata(state)
    anchor_reconcile = (
        (live_audit or {}).get("anchor_reconcile")
        if isinstance(live_audit, dict)
        else None
    ) or reconcile_physical_anchors(root, state)
    diagrams_out = write_project_diagrams(
        root,
        state,
        delta_audit=live_audit,
        enriched_state=enriched,
        anchor_reconcile=anchor_reconcile,
    )
    docs_out = generate_companion_docs(root, state)
    freshness = check_artifacts_freshness(root, state)

    wb_file = anchor_dir(root) / "WORKBENCH.html"
    bundle = build_workbench_bundle(root, live_audit=None if freshness.get("all_fresh") else live_audit)
    _atomic_write_text(wb_file, render_workbench_html(bundle))

    return {
        "diagrams": diagrams_out,
        "docs": docs_out,
        "workbench": str(wb_file),
        "freshness": freshness,
    }
