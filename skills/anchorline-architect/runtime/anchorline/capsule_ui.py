"""Antigravity narrow sidebar capsule (SEP-1865 MCP App) for AnchorLine."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .audit import audit_project_changes, inspect_references_and_forensics
from .docs_gen import check_artifacts_freshness
from .schema import (
    PATH_COMPLIANCE_VERDICTS,
    USAGE_LOGIC_VERDICTS,
    compute_progress_and_direction,
    utc_now_iso,
)
from .store import baseline_exists, load_baseline, reconcile_physical_anchors

CAPSULE_RESOURCE_URI = "ui://anchorline/capsule.html"
CAPSULE_MIME_TYPE = "text/html;profile=mcp-app"


def build_capsule_bundle(project_root: str | Path | None) -> dict[str, Any]:
    """Build the compact, self-contained capsule payload for the Antigravity side pane."""
    if not project_root:
        return {"initialized": False, "project_root": "", "generated_at": utc_now_iso()}
    root = Path(project_root).resolve()
    if not baseline_exists(root):
        return {"initialized": False, "project_root": root.as_posix(), "generated_at": utc_now_iso()}

    state = load_baseline(root)
    metrics = compute_progress_and_direction(state)
    audit = audit_project_changes(root, diff_scope="working", record_to_ledger=False)
    reconcile = audit.get("anchor_reconcile") or reconcile_physical_anchors(root, state)
    freshness = check_artifacts_freshness(root, state)
    forensics = inspect_references_and_forensics(root, state)

    meta = state.get("meta", {})
    lock = meta.get("baseline_lock", {})
    focus = state.get("current_focus", {})
    pending = [p for p in state.get("pending_amendments", []) if p.get("status") == "pending"]
    active_must = [
        a
        for a in state.get("annotations", [])
        if a.get("active", True) and a.get("severity") == "must_obey"
    ]
    drifted = reconcile.get("drifted_anchors", []) if isinstance(reconcile, dict) else []

    return {
        "initialized": True,
        "project_root": root.as_posix(),
        "project_id": meta.get("project_id", ""),
        "project_name": meta.get("project_name", root.name),
        "baseline_version": meta.get("baseline_version", "v1.0"),
        "revision": int(meta.get("revision", 1) or 1),
        "locked": bool(lock.get("locked", False)),
        "constitution_sha256": str(lock.get("constitution_sha256", "")),
        "locked_at": str(lock.get("locked_at", "")),
        "metrics": metrics,
        "focus": focus,
        "pending_amendments": pending,
        "pending_amendment_count": len(pending),
        "anchor_reconcile": {
            "ok": bool(reconcile.get("ok", True)) if isinstance(reconcile, dict) else True,
            "drifted_anchors": drifted,
        },
        "anchor_drift_count": len(drifted),
        "must_obey_annotations": active_must,
        "must_obey_count": len(active_must),
        "usage_logic_verdict": audit.get("usage_logic_verdict", "PRESERVED"),
        "usage_logic_verdict_label": audit.get("usage_logic_verdict_label", ""),
        "usage_logic_details": audit.get("usage_logic_details", []),
        "path_compliance_verdict": audit.get("path_compliance_verdict", "WARN_NEEDS_SYNC"),
        "path_compliance_verdict_label": audit.get("path_compliance_verdict_label", ""),
        "gates": audit.get("gate_results", []),
        "gate_counts": audit.get("gate_counts", {}),
        "changed_files": audit.get("changed_files", []),
        "sandbox_files": audit.get("sandbox_files", []),
        "freshness": freshness,
        "forensics_summary": {
            "drift_count": forensics.get("drift_count", 0),
            "workflow_count": len(forensics.get("workflows", [])),
            "prompt_count": len(forensics.get("prompts", [])),
        },
        "labels": {
            "usage_verdicts": USAGE_LOGIC_VERDICTS,
            "path_verdicts": PATH_COMPLIANCE_VERDICTS,
        },
        "generated_at": utc_now_iso(),
    }


def render_capsule_html(bundle: dict[str, Any]) -> str:
    """Render the zero-CDN, narrow-width capsule HTML with the SEP-1865 bridge."""
    safe_json = json.dumps(bundle, ensure_ascii=False).replace("</", "<\\/")
    return r"""<!DOCTYPE html>
<html lang="zh-CN" data-theme="light">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>AnchorLine 基线舱</title>
<style>
  :root {
    --bg:#FAFAFA; --surface:#FFFFFF; --surface-2:#F4F4F5; --ink:#18181B; --muted:#52525B;
    --rule:#D4D4D8; --accent:#0F766E; --accent-ink:#FFFFFF; --accent-tint:#CCFBF1;
    --ok:#15803D; --ok-tint:#DCFCE7; --warn:#B45309; --warn-tint:#FEF3C7;
    --err:#B91C1C; --err-tint:#FEE2E2; --indigo:#4338CA;
    --font: "Segoe UI","PingFang SC","Microsoft YaHei",system-ui,sans-serif;
    --mono: "Cascadia Mono",Consolas,"SFMono-Regular",monospace;
  }
  [data-theme="dark"] {
    --bg:#111317; --surface:#181B20; --surface-2:#20242C; --ink:#F4F4F5; --muted:#A1A1AA;
    --rule:#2E3440; --accent:#2DD4BF; --accent-ink:#06201C; --accent-tint:rgba(45,212,191,.14);
    --ok:#4ADE80; --ok-tint:rgba(74,222,128,.14); --warn:#FBBF24; --warn-tint:rgba(251,191,36,.14);
    --err:#F87171; --err-tint:rgba(248,113,113,.14); --indigo:#818CF8;
  }
  * { box-sizing: border-box; }
  html, body { margin:0; padding:0; overflow-x:hidden; }
  body { background:var(--bg); color:var(--ink); font-family:var(--font); font-size:13px; line-height:1.45; }
  .capsule { width:100%; max-width:440px; margin:0 auto; padding:10px; display:flex; flex-direction:column; gap:10px; }
  .card { background:var(--surface); border:1px solid var(--rule); border-radius:8px; padding:10px; min-width:0; }
  .topbar { display:flex; align-items:center; gap:8px; flex-wrap:wrap; }
  .topbar h1 { font-size:14px; margin:0; flex:1 1 120px; min-width:0; overflow-wrap:anywhere; }
  .badge { display:inline-block; padding:2px 7px; border-radius:999px; font-family:var(--mono); font-size:11px;
           white-space:nowrap; border:1px solid var(--rule); background:var(--surface-2); color:var(--muted); }
  .badge.locked { background:var(--accent-tint); color:var(--accent); border-color:var(--accent); font-weight:700; }
  .badge.draft { background:var(--warn-tint); color:var(--warn); border-color:var(--warn); font-weight:700; }
  .badge.ok { background:var(--ok-tint); color:var(--ok); border-color:var(--ok); }
  .badge.err { background:var(--err-tint); color:var(--err); border-color:var(--err); }
  .btn { appearance:none; border:1px solid var(--rule); background:var(--surface-2); color:var(--ink);
         border-radius:6px; padding:6px 10px; font-size:12px; min-height:32px; cursor:pointer; white-space:nowrap; }
  .btn:hover { background:var(--surface); border-color:var(--accent); color:var(--accent); }
  .btn-primary { background:var(--accent); color:var(--accent-ink); border-color:var(--accent); font-weight:700; }
  .btn-primary:hover { background:#115E59; color:#FFFFFF; border-color:#115E59; }
  [data-theme="dark"] .btn-primary:hover { background:#5EEAD4; color:#06201C; }
  .btn-row { display:flex; gap:6px; flex-wrap:wrap; }
  .section-title { font-size:11px; letter-spacing:.06em; text-transform:uppercase; color:var(--muted);
                   font-weight:700; margin:0 0 7px; white-space:nowrap; }
  .track { margin-bottom:8px; min-width:0; }
  .track:last-child { margin-bottom:0; }
  .track-head { display:flex; justify-content:space-between; gap:8px; font-size:12px; margin-bottom:3px; }
  .track-name { font-weight:600; white-space:nowrap; }
  .track-val { font-family:var(--mono); font-variant-numeric:tabular-nums; color:var(--muted); white-space:nowrap; }
  .bar { display:flex; height:9px; border-radius:5px; overflow:hidden; background:var(--surface-2); width:100%; }
  .seg { height:100%; flex:0 0 auto; }
  .seg.verified { background:var(--ok); }
  .seg.pending { background:var(--warn); }
  .seg.active { background:var(--accent); opacity:.45; }
  .alert { border-left:4px solid var(--warn); background:var(--warn-tint); color:var(--warn);
           border-radius:6px; padding:8px 10px; font-size:12px; }
  .alert.error { border-color:var(--err); background:var(--err-tint); color:var(--err); }
  .chips { display:flex; flex-wrap:wrap; gap:5px; margin:4px 0 6px; }
  .chip { font-family:var(--mono); font-size:11px; padding:2px 7px; border-radius:999px;
          background:var(--surface-2); border:1px solid var(--rule); white-space:nowrap; }
  .muted { color:var(--muted); }
  .mono { font-family:var(--mono); font-variant-numeric:tabular-nums; }
  .focus-summary { margin:4px 0 6px; overflow-wrap:anywhere; }
  .file-list { margin:4px 0; padding:0; list-style:none; display:flex; flex-direction:column; gap:3px; }
  .file-list button { width:100%; text-align:left; background:transparent; border:0; padding:3px 0;
                      color:var(--accent); font-family:var(--mono); font-size:11px; cursor:pointer;
                      overflow-wrap:anywhere; white-space:normal; }
  .file-list button:hover { text-decoration:underline; }
  .next-list { margin:4px 0 0; padding-left:18px; }
  .next-list li { margin-bottom:3px; overflow-wrap:anywhere; }
  .verdict-row { display:flex; align-items:flex-start; gap:8px; flex-wrap:wrap; margin-bottom:8px; }
  #usage-verdict { white-space:normal; word-break:break-word; overflow-wrap:anywhere; max-width:100%;
                   text-align:left; line-height:1.35; }
  .gate-grid { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:5px; }
  .gate { border:1px solid var(--rule); border-radius:6px; padding:5px 7px; font-size:11px;
          background:var(--surface-2); cursor:pointer; min-width:0; text-align:left;
          line-height:1.3; overflow-wrap:anywhere; word-break:break-word; }
  .gate .gid { font-family:var(--mono); font-weight:700; white-space:nowrap; }
  .gate .gname { display:block; margin-top:2px; }
  .gate.PASS { border-color:var(--ok); color:var(--ok); background:var(--ok-tint); }
  .gate.WARN { border-color:var(--warn); color:var(--warn); background:var(--warn-tint); }
  .gate.FAIL { border-color:var(--err); color:var(--err); background:var(--err-tint); }
  .gate-detail { display:none; margin-top:6px; padding:7px; border-radius:6px; background:var(--surface-2);
                 color:var(--ink); font-size:11px; overflow-wrap:anywhere; }
  .gate-detail.open { display:block; }
  .hidden { display:none !important; }
  .sr-only { position:absolute; width:1px; height:1px; overflow:hidden; clip:rect(0,0,0,0); }
  @media (max-width: 380px) {
    .capsule { padding:7px; gap:8px; }
    .card { padding:8px; }
    .btn { padding:6px 8px; }
    .gate-grid { grid-template-columns:repeat(2,minmax(0,1fr)); }
  }
</style>
</head>
<body>
<main class="capsule" id="capsule-root" aria-live="polite">
  <section class="card" id="topbar">
    <div class="topbar">
      <h1 id="project-name">AnchorLine 基线舱</h1>
      <span class="badge" id="lock-badge">加载中</span>
    </div>
    <div class="topbar" style="margin-top:8px">
      <span class="badge" id="compliance-lamp">合规灯</span>
      <span class="badge mono" id="revision-badge">r-</span>
      <button class="btn btn-primary" id="open-canvas" type="button">打开全景画布 ↗</button>
    </div>
  </section>

  <section class="card" id="progress-card">
    <h2 class="section-title">四轨双刻度诚实进度</h2>
    <div id="progress-tracks"></div>
  </section>

  <section id="alert-banners" class="hidden"></section>

  <section class="card" id="focus-card">
    <h2 class="section-title">当前修改焦点与下一步</h2>
    <div class="chips" id="focus-chips"></div>
    <div class="focus-summary" id="focus-summary">尚无认领焦点</div>
    <div id="focus-files-wrap" class="hidden">
      <div class="section-title" style="margin-top:8px">允许修改文件</div>
      <ul class="file-list" id="focus-files"></ul>
    </div>
    <div class="section-title" style="margin-top:8px">下一步推进</div>
    <ol class="next-list" id="next-list"></ol>
  </section>

  <section class="card" id="gate-card">
    <h2 class="section-title">最近改动裁决与 8 关胶囊灯</h2>
    <div class="verdict-row">
      <span class="badge" id="usage-verdict">PRESERVED</span>
      <button class="btn" id="refresh-scan" type="button">刷新实时扫描</button>
    </div>
    <div class="gate-grid" id="gate-grid"></div>
    <div class="gate-detail" id="gate-detail"></div>
  </section>
</main>

<script>
(function () {
  "use strict";
  var BUNDLE = __AL_BUNDLE__;
  var root = document.getElementById("capsule-root");
  var rpcSeq = 0;
  var pendingRpc = {};

  function $(id) { return document.getElementById(id); }
  function esc(v) {
    return String(v == null ? "" : v).replace(/[&<>"']/g, function (c) {
      return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c];
    });
  }
  function pct(v) { var n = Number(v); return isFinite(n) ? Math.round(n) : 0; }

  function sendRaw(msg) {
    try { window.parent.postMessage(msg, "*"); } catch (e) {}
  }
  function callTool(name, args) {
    var id = ++rpcSeq;
    sendRaw({jsonrpc:"2.0", id:id, method:"tools/call", params:{name:name, arguments:args || {}}});
    return new Promise(function (resolve) {
      pendingRpc[id] = resolve;
      setTimeout(function () { if (pendingRpc[id]) { delete pendingRpc[id]; resolve(null); } }, 8000);
    });
  }
  function notifyInitialized() {
    sendRaw({jsonrpc:"2.0", method:"ui/notifications/initialized", params:{}});
  }

  window.addEventListener("message", function (event) {
    var data = event.data;
    if (!data || typeof data !== "object") return;
    if (data.id != null && pendingRpc[data.id]) {
      var resolve = pendingRpc[data.id];
      delete pendingRpc[data.id];
      resolve(data.result || data);
      return;
    }
    var method = data.method || "";
    if (method === "ui/initialize") {
      sendRaw({jsonrpc:"2.0", id:data.id, result:{
        protocolVersion:"2025-06-18",
        capabilities:{tools:{}, resources:{}},
        clientInfo:{name:"anchorline-capsule", version:"1.0.0"}
      }});
      notifyInitialized();
      render(BUNDLE);
    } else if (method === "ui/notifications/tool-result") {
      var payload = (data.params && (data.params.structuredContent || data.params.result)) || data.params;
      if (payload && payload.initialized !== undefined) render(payload);
    } else if (method === "ui/notifications/host-context-changed") {
      applyHostContext(data.params || {});
    }
  });

  function applyHostContext(ctx) {
    var theme = ctx.theme || (ctx.hostContext && ctx.hostContext.theme);
    if (theme === "dark" || theme === "light") document.documentElement.setAttribute("data-theme", theme);
    var vars = ctx.cssVariables || ctx.cssVariablesMap || ctx.variables || {};
    if (vars && typeof vars === "object") {
      Object.keys(vars).forEach(function (key) {
        if (key.indexOf("--color-") === 0 || key.indexOf("--font-") === 0) {
          document.documentElement.style.setProperty(key, String(vars[key]));
        }
      });
    }
  }

  function bar(label, m) {
    var score = pct(m && m.score_pct);
    var verified = pct(m && m.verified_pct);
    var implemented = pct(m && m.implemented_or_verified_pct);
    var pending = Math.max(0, implemented - verified);
    var active = Math.max(0, score - implemented);
    return '<div class="track"><div class="track-head"><span class="track-name">' + esc(label) + '</span>' +
      '<span class="track-val">' + score + '% (验真 ' + verified + '%)</span></div>' +
      '<div class="bar" role="img" aria-label="' + esc(label) + ' ' + score + '%，已验真 ' + verified + '%">' +
      '<span class="seg verified" style="width:' + verified + '%"></span>' +
      '<span class="seg pending" style="width:' + pending + '%"></span>' +
      '<span class="seg active" style="width:' + active + '%"></span></div></div>';
  }

  function render(bundle) {
    if (!bundle || bundle.initialized === false) {
      $("project-name").textContent = "未初始化 AnchorLine 基线";
      $("progress-tracks").innerHTML = '<div class="muted">当前工作区未发现 .anchorline/baseline.json。</div>';
      return;
    }
    BUNDLE = bundle;
    $("project-name").textContent = bundle.project_name || "AnchorLine";
    var lock = $("lock-badge");
    lock.textContent = bundle.locked ? ("🔒 LOCKED " + (bundle.baseline_version || "v1.0")) : "📝 DRAFT";
    lock.className = "badge " + (bundle.locked ? "locked" : "draft");
    var gc = bundle.gate_counts || {};
    var lamp = $("compliance-lamp");
    var allPass = gc.total && gc.fail === 0 && gc.warn === 0;
    lamp.textContent = (bundle.path_compliance_verdict === "NON_COMPLIANT_DRIFT_BLOCKED")
      ? "🔴 漂移阻断" : (allPass ? "🟢 " + gc.pass + "/" + gc.total + " PASS" : "🟡 " + (gc.pass || 0) + "/" + (gc.total || 8) + " PASS");
    lamp.className = "badge " + (bundle.path_compliance_verdict === "NON_COMPLIANT_DRIFT_BLOCKED" ? "err" : (allPass ? "ok" : ""));
    $("revision-badge").textContent = "r" + (bundle.revision || 1);

    var metrics = bundle.metrics || {};
    var dims = metrics.dimensions || {};
    $("progress-tracks").innerHTML =
      bar("项目综合", {score_pct:metrics.overall_pct, verified_pct:metrics.overall_verified_pct, implemented_or_verified_pct:metrics.overall_implemented_pct}) +
      bar("产品逻辑 (PRD)", dims.product || {}) +
      bar("功能编排 (FN)", dims.function || {}) +
      bar("代码模块 (CD)", dims.code || {});

    renderAlerts(bundle);
    renderFocus(bundle);
    renderGates(bundle);
  }

  function renderAlerts(bundle) {
    var wrap = $("alert-banners");
    var html = "";
    if ((bundle.pending_amendment_count || 0) > 0) {
      html += '<div class="alert card">🔔 有 ' + bundle.pending_amendment_count + ' 项基线变更申请待你拍板 ' +
        '<button class="btn" data-action="open-hub" type="button">去大屏审阅 ↗</button></div>';
    }
    if ((bundle.anchor_drift_count || 0) > 0) {
      html += '<div class="alert card">⚠️ ' + bundle.anchor_drift_count + ' 个节点物理源码变动，建议核对进度 ' +
        '<button class="btn" data-action="open-hub" type="button">去大屏核对 ↗</button></div>';
    }
    wrap.innerHTML = html;
    wrap.className = html ? "" : "hidden";
    wrap.querySelectorAll('[data-action="open-hub"]').forEach(function (b) {
      b.addEventListener("click", openCanvas);
    });
  }

  function renderFocus(bundle) {
    var focus = bundle.focus || {};
    var ids = focus.active_node_ids || [];
    $("focus-chips").innerHTML = ids.length
      ? ids.map(function (id) { return '<span class="chip">' + esc(id) + '</span>'; }).join("")
      : '<span class="chip muted">未认领</span>';
    $("focus-summary").textContent = focus.active_summary || "尚未声明当前修改内容";
    var files = focus.editing_scope_paths || [];
    var wrap = $("focus-files-wrap");
    wrap.className = files.length ? "" : "hidden";
    var list = $("focus-files");
    list.innerHTML = "";
    files.forEach(function (file) {
      var li = document.createElement("li");
      var btn = document.createElement("button");
      btn.type = "button";
      btn.textContent = file;
      btn.title = "在编辑器侧栏打开 " + file;
      btn.addEventListener("click", function () {
        sendRaw({jsonrpc:"2.0", method:"com.google.antigravity/toggle-aux-pane", params:{path:file}});
      });
      li.appendChild(btn);
      list.appendChild(li);
    });
    var next = (focus.next_direction && focus.next_direction.immediate_next) || [];
    $("next-list").innerHTML = next.length
      ? next.map(function (item) { return "<li>" + esc(item) + "</li>"; }).join("")
      : '<li class="muted">尚未登记下一步</li>';
  }

  function renderGates(bundle) {
    var verdict = $("usage-verdict");
    var v = bundle.usage_logic_verdict || "PRESERVED";
    verdict.textContent = v + (bundle.usage_logic_verdict_label ? " · " + bundle.usage_logic_verdict_label : "");
    verdict.className = "badge " + (v === "UNAPPROVED_USAGE_DRIFT" ? "err" : (v === "PRESERVED" || v === "AMENDED_WITH_APPROVAL" ? "ok" : ""));
    var gates = bundle.gates || [];
    var grid = $("gate-grid");
    grid.innerHTML = "";
    gates.slice(0, 8).forEach(function (g) {
      var el = document.createElement("button");
      el.type = "button";
      el.className = "gate " + (g.status || "WARN");
      el.innerHTML = '<span class="gid">' + esc(g.id || "") + '</span><span class="gname">' + esc(g.name || "") + '</span>';
      el.addEventListener("click", function () {
        var det = $("gate-detail");
        det.textContent = (g.id || "") + " " + (g.name || "") + " [" + (g.status || "") + "] " + (g.detail || "");
        det.className = "gate-detail open";
      });
      grid.appendChild(el);
    });
  }

  function openCanvas() {
    callTool("app_ensure_web_hub", {project_root:BUNDLE.project_root, launch_browser:true}).then(function (res) {
      var payload = (res && (res.structuredContent || res.result)) || res || {};
      var url = payload.url || "";
      if (!url) return;
      sendRaw({jsonrpc:"2.0", id:++rpcSeq, method:"ui/open-link", params:{url:url}});
      try { window.open(url, "_blank", "noopener"); } catch (e) {}
    });
  }

  $("open-canvas").addEventListener("click", openCanvas);
  $("refresh-scan").addEventListener("click", function () {
    callTool("app_refresh_capsule", {project_root:BUNDLE.project_root}).then(function (res) {
      var payload = (res && (res.structuredContent || res.result)) || res;
      if (payload && payload.initialized !== undefined) render(payload);
    });
  });

  render(BUNDLE);
  sendRaw({jsonrpc:"2.0", id:++rpcSeq, method:"ui/initialize", params:{
    protocolVersion:"2025-06-18", clientInfo:{name:"anchorline-capsule", version:"1.0.0"}
  }});
  notifyInitialized();
})();
</script>
</body>
</html>
""".replace("__AL_BUNDLE__", safe_json)
