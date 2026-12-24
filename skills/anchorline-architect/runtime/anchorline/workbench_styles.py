"""CSS design tokens and responsive layout rules for AnchorLine Workbench."""

from __future__ import annotations

WORKBENCH_CSS = r"""
    :root {
      --bg: #FAFAFA;
      --surface: #FFFFFF;
      --surface-2: #F4F4F5;
      --surface-3: #EAEAEB;
      --ink: #18181B;
      --muted: #52525B;
      --faint: #63636B;
      --rule: #D4D4D8;
      --rule-strong: #A1A1AA;
      --accent: #0F766E;
      --accent-tint: #CCFBF1;
      --indigo: #4338CA;
      --indigo-tint: #E0E7FF;
      --ok: #15803D;
      --ok-tint: #DCFCE7;
      --warn: #B45309;
      --warn-tint: #FEF3C7;
      --err: #B91C1C;
      --err-tint: #FEE2E2;
      --font-sans: var(--font-sans-host, 'Segoe UI', 'PingFang SC', 'Microsoft YaHei', system-ui, -apple-system, sans-serif);
      --font-mono: 'Cascadia Mono', Consolas, 'SFMono-Regular', ui-monospace, monospace;
    }
    [data-theme="dark"] {
      --bg: #111317;
      --surface: #181B20;
      --surface-2: #20242C;
      --surface-3: #2A2F3A;
      --ink: #F4F4F5;
      --muted: #A1A1AA;
      --faint: #8E8E98;
      --rule: #2E3440;
      --rule-strong: #454D5E;
      --accent: #2DD4BF;
      --accent-tint: rgba(45, 212, 191, 0.14);
      --indigo: #818CF8;
      --indigo-tint: rgba(129, 140, 248, 0.16);
      --ok: #4ADE80;
      --ok-tint: rgba(74, 222, 128, 0.14);
      --warn: #FBBF24;
      --warn-tint: rgba(251, 191, 36, 0.14);
      --err: #F87171;
      --err-tint: rgba(248, 113, 113, 0.16);
    }
    * { box-sizing: border-box; }
    html, body {
      margin: 0;
      padding: 0;
      background: var(--bg);
      color: var(--ink);
      font-family: var(--font-sans);
      font-size: 14px;
      line-height: 1.55;
      overflow-x: hidden;
    }
    .mono { font-family: var(--font-mono); font-variant-numeric: tabular-nums; }
    .shell {
      max-width: 1460px;
      margin: 0 auto;
      padding: 14px 18px 36px;
    }
    .topbar {
      background: var(--surface);
      border: 1px solid var(--rule);
      border-radius: 6px;
      padding: 13px 15px;
      margin-bottom: 12px;
    }
    .topbar-head {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      padding-bottom: 10px;
      border-bottom: 1px solid var(--rule);
    }
    .brand-row {
      display: flex;
      flex-wrap: wrap;
      align-items: baseline;
      gap: 8px;
    }
    .brand-row h1 {
      margin: 0;
      font-size: 19px;
      font-weight: 700;
      letter-spacing: -0.01em;
    }
    .chip {
      display: inline-flex;
      align-items: center;
      gap: 4px;
      padding: 2px 8px;
      border-radius: 4px;
      font-size: 11px;
      font-weight: 700;
      font-family: var(--font-mono);
      border: 1px solid transparent;
      white-space: nowrap;
    }
    .chip-accent { background: var(--accent-tint); color: var(--accent); border-color: var(--accent); }
    .chip-ok { background: var(--ok-tint); color: var(--ok); border-color: var(--ok); }
    .chip-warn { background: var(--warn-tint); color: var(--warn); border-color: var(--warn); }
    .chip-err { background: var(--err-tint); color: var(--err); border-color: var(--err); }
    .chip-indigo { background: var(--indigo-tint); color: var(--indigo); border-color: var(--indigo); }
    .chip-neutral { background: var(--surface-2); color: var(--muted); border-color: var(--rule); }
    .chip-polish, .st-polish { background: #EDE9FE; color: #6D28D9; border-color: #7C3AED; }
    [data-theme="dark"] .chip-polish, [data-theme="dark"] .st-polish { background: rgba(167,139,250,0.16); color: #C4B5FD; border-color: #A78BFA; }
    .chip-click { cursor: pointer; }
    .chip-click:hover { filter: brightness(0.94); }

    .top-actions {
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
      align-items: center;
    }
    button.btn, select.sel {
      min-height: 31px;
      padding: 4px 10px;
      border-radius: 5px;
      border: 1px solid var(--rule);
      background: var(--surface-2);
      color: var(--ink);
      font-family: var(--font-sans);
      font-size: 12px;
      font-weight: 600;
      cursor: pointer;
    }
    select.sel {
      max-width: 100%;
      min-width: 0;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }
    .session-bar select.sel {
      width: 100%;
      flex: 1 1 220px;
    }
    button.btn:hover, select.sel:hover { border-color: var(--rule-strong); background: var(--surface-3); }
    button.btn.btn-primary {
      background: var(--accent);
      color: #FFFFFF;
      border-color: var(--accent);
    }
    button.btn.btn-primary:hover { filter: brightness(0.92); }
    [data-theme="dark"] button.btn.btn-primary { color: #0B1312; }

    .progress-strip {
      display: grid;
      grid-template-columns: 1.3fr 1fr 1fr 1fr;
      gap: 12px;
      padding-top: 10px;
    }
    .prog-cell { min-width: 0; }
    .prog-head {
      display: flex;
      justify-content: space-between;
      align-items: baseline;
      font-size: 12px;
      margin-bottom: 4px;
      gap: 6px;
    }
    .prog-head strong { font-size: 13px; }
    .bar-track {
      height: 8px;
      background: var(--surface-2);
      border: 1px solid var(--rule);
      border-radius: 4px;
      overflow: hidden;
      display: flex;
    }
    .bar-seg-verified { background: var(--ok); height: 100%; }
    .bar-seg-impl { background: var(--warn); height: 100%; }
    .bar-seg-active { background: var(--accent); height: 100%; opacity: 0.55; }

    .nav-tabs {
      display: flex;
      flex-wrap: wrap;
      gap: 4px;
      border-bottom: 1px solid var(--rule);
      margin-bottom: 14px;
    }
    .tab-btn {
      min-height: 35px;
      padding: 7px 12px;
      border: 1px solid transparent;
      border-bottom: 2px solid transparent;
      background: transparent;
      color: var(--muted);
      font-family: var(--font-sans);
      font-size: 12.5px;
      font-weight: 600;
      cursor: pointer;
    }
    .tab-btn:hover { color: var(--ink); }
    .tab-btn.active {
      color: var(--accent);
      border-bottom-color: var(--accent);
      background: var(--surface);
      border-top-color: var(--rule);
      border-left-color: var(--rule);
      border-right-color: var(--rule);
      border-top-left-radius: 5px;
      border-top-right-radius: 5px;
    }

    .split-2 {
      display: grid;
      grid-template-columns: minmax(0, 1.15fr) minmax(0, 0.85fr);
      gap: 12px;
      margin-bottom: 14px;
    }
    .principles-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 10px;
      margin-top: 10px;
    }
    .principle-card {
      background: var(--surface-2);
      border: 1px solid var(--rule);
      border-left: 3px solid var(--accent);
      border-radius: 5px;
      padding: 10px 12px;
      font-size: 12.5px;
    }
    .gate-steps {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 10px;
      margin-top: 10px;
    }
    .gate-step-card {
      background: var(--surface-2);
      border: 1px solid var(--rule);
      border-left: 3px solid var(--indigo);
      border-radius: 5px;
      padding: 9px 11px;
      font-size: 12.5px;
    }

    .box {
      background: var(--surface);
      border: 1px solid var(--rule);
      border-radius: 6px;
      padding: 13px 15px;
      margin-bottom: 13px;
      min-width: 0;
    }
    .box-top-ok { border-top: 3px solid var(--ok); }
    .box-top-warn { border-top: 3px solid var(--warn); }
    .box-top-err { border-top: 3px solid var(--err); }
    .box-top-accent { border-top: 3px solid var(--accent); }
    .box-top-indigo { border-top: 3px solid var(--indigo); }

    .sec-title {
      margin: 0 0 9px;
      font-size: 14.5px;
      font-weight: 700;
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
    }
    .kv-list {
      margin: 0;
      padding: 0;
      list-style: none;
    }
    .kv-list li {
      padding: 6px 0;
      border-bottom: 1px dashed var(--rule);
      font-size: 12.8px;
      overflow-wrap: anywhere;
      word-break: break-word;
    }
    .kv-list li:last-child { border-bottom: none; }
    .kv-key {
      color: var(--muted);
      font-weight: 700;
      margin-right: 8px;
    }

    /* Interactive Pan & Zoom SVG Viewport */
    .svg-toolbar {
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 8px;
      margin-bottom: 8px;
    }
    .session-bar {
      background: var(--surface-2);
      border: 1px solid var(--rule);
      border-radius: 5px;
      padding: 9px 11px;
      margin-bottom: 10px;
      font-size: 12.5px;
    }
    .canvas-hint {
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 6px;
      font-size: 11.5px;
      color: var(--muted);
      margin-bottom: 6px;
    }
    .svg-viewport {
      position: relative;
      width: 100%;
      height: 520px;
      overflow: hidden;
      background: var(--bg);
      border: 1px solid var(--rule-strong);
      border-radius: 6px;
      cursor: grab;
      user-select: none;
      touch-action: none;
    }
    .svg-viewport.dragging {
      cursor: grabbing;
    }
    .svg-stage-inner {
      position: absolute;
      left: 0;
      top: 0;
      transform-origin: 0 0;
      will-change: transform;
    }
    .svg-stage-inner svg {
      display: block;
      max-width: none;
      height: auto;
    }

    /* Node Detail Drawer / Card */
    .detail-drawer {
      background: var(--surface);
      border: 2px solid var(--accent);
      border-radius: 6px;
      padding: 13px 15px;
      margin-top: 10px;
      margin-bottom: 13px;
    }
    .plain-callout {
      background: var(--accent-tint);
      border-left: 3px solid var(--accent);
      padding: 8px 11px;
      border-radius: 4px;
      margin: 8px 0;
      font-size: 13px;
    }
    [data-theme="dark"] .plain-callout { color: var(--ink); }
    .rationale-callout {
      background: var(--indigo-tint);
      border-left: 3px solid var(--indigo);
      padding: 8px 11px;
      border-radius: 4px;
      margin: 8px 0;
      font-size: 12.8px;
    }

    /* Tables */
    .table-wrap { width: 100%; overflow-x: auto; }
    table.bp-table {
      width: 100%;
      border-collapse: collapse;
      font-size: 12.8px;
    }
    table.bp-table th, table.bp-table td {
      text-align: left;
      vertical-align: top;
      padding: 7px 9px;
      border-bottom: 1px solid var(--rule);
      overflow-wrap: anywhere;
    }
    table.bp-table th {
      background: var(--surface-2);
      color: var(--muted);
      font-size: 11.8px;
      font-weight: 700;
    }
    @media (min-width: 681px) {
      .nowrap { white-space: nowrap; overflow-wrap: normal !important; }
    }

    /* 3D Coupling Columns */
    .coupling-grid {
      display: grid;
      grid-template-columns: minmax(0, 1fr) minmax(0, 1.08fr) minmax(0, 1fr);
      gap: 12px;
      margin-bottom: 14px;
    }
    .col-header {
      font-size: 12.5px;
      font-weight: 700;
      color: var(--muted);
      padding: 6px 10px;
      background: var(--surface-2);
      border: 1px solid var(--rule);
      border-radius: 5px;
      margin-bottom: 8px;
    }
    .node-card {
      background: var(--surface);
      border: 1px solid var(--rule);
      border-left: 4px solid var(--muted);
      border-radius: 5px;
      padding: 9px 11px;
      margin-bottom: 8px;
      cursor: pointer;
      transition: opacity 0.15s ease, border-color 0.15s ease;
    }
    .node-card[data-status="verified"] { border-left-color: var(--ok); }
    .node-card[data-status="active"], .node-card[data-status="implemented"] { border-left-color: var(--warn); }
    .node-card[data-status="drifted"], .node-card[data-status="blocked"] { border-left-color: var(--err); }
    .node-card.selected {
      outline: 2px solid var(--accent);
      background: var(--surface-2);
    }
    .node-card.coupled-peer {
      border-color: var(--accent);
      background: var(--accent-tint);
    }
    .node-card.dimmed { opacity: 0.30; }
    .node-card-head {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 6px;
      margin-bottom: 4px;
    }
    .node-card-title { font-weight: 700; font-size: 12.8px; margin-bottom: 3px; }
    .node-card-sub { font-size: 11.8px; color: var(--muted); overflow-wrap: anywhere; }

    .search-input {
      width: 100%;
      max-width: 420px;
      min-height: 34px;
      padding: 5px 11px;
      border-radius: 5px;
      border: 1px solid var(--rule);
      background: var(--surface);
      color: var(--ink);
      font-size: 12.8px;
    }
    pre.code-block {
      margin: 8px 0 0;
      padding: 10px 12px;
      background: var(--surface-2);
      border: 1px solid var(--rule);
      border-radius: 5px;
      font-family: var(--font-mono);
      font-size: 11.8px;
      white-space: pre-wrap;
      overflow-wrap: anywhere;
      max-height: 320px;
      overflow-y: auto;
    }
    .file-link {
      color: var(--accent);
      text-decoration: underline;
      cursor: pointer;
      background: none;
      border: none;
      padding: 0;
      text-align: left;
      font-family: var(--font-mono);
      font-size: 11.8px;
      word-break: break-all;
    }
    .filter-row {
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
      align-items: center;
      margin-bottom: 10px;
    }
    .toast {
      position: fixed;
      right: 14px;
      bottom: 14px;
      background: var(--ink);
      color: var(--bg);
      padding: 8px 13px;
      border-radius: 5px;
      font-size: 12px;
      display: none;
      z-index: 60;
      max-width: 90vw;
    }

    /* ---- Version 3 online hub chrome (multi-project switch / SSE / amend jump) ---- */
    .hub-bar {
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 8px;
      background: var(--surface);
      border: 1px solid var(--rule);
      border-radius: 6px;
      padding: 9px 12px;
      margin-bottom: 10px;
    }
    .hub-bar-left, .hub-bar-right {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 7px;
      min-width: 0;
    }
    #project-select { min-width: 180px; max-width: 320px; }
    #sse-status { white-space: nowrap; }
    #sse-status[data-state="connected"] { background: var(--ok-tint); color: var(--ok); border-color: var(--ok); }
    #sse-status[data-state="retry"], #sse-status[data-state="connecting"] { background: var(--warn-tint); color: var(--warn); border-color: var(--warn); }
    #amend-jump { position: relative; white-space: nowrap; }
    #amend-jump.btn-primary::after {
      content: "";
      position: absolute;
      top: -3px;
      right: -3px;
      width: 9px;
      height: 9px;
      border-radius: 50%;
      background: var(--err);
      border: 1px solid var(--surface);
    }
    #hub-lock-badge, .badge {
      display: inline-flex;
      align-items: center;
      gap: 4px;
      padding: 2px 8px;
      border-radius: 4px;
      font-size: 11px;
      font-weight: 700;
      font-family: var(--font-mono);
      border: 1px solid var(--rule);
      background: var(--surface-2);
      color: var(--muted);
      white-space: nowrap;
    }
    #hub-lock-badge.locked, .badge.locked { background: var(--accent-tint); color: var(--accent); border-color: var(--accent); }
    #hub-lock-badge.draft, .badge.draft { background: var(--warn-tint); color: var(--warn); border-color: var(--warn); }
    .readonly-hint {
      background: var(--warn-tint);
      border: 1px dashed var(--warn);
      color: var(--warn);
      border-radius: 5px;
      padding: 7px 11px;
      font-size: 12.3px;
      font-weight: 600;
      margin-bottom: 10px;
    }
    .readonly-chip { white-space: nowrap; }
    .hub-empty {
      border-style: dashed;
      border-top-width: 3px;
      border-top-color: var(--warn);
    }
    .hub-empty.not-found, .hub-empty.broken, .hub-empty.error { border-top-color: var(--err); }

    /* ---- Tab 4 gate pipeline & live workspace change scope ---- */
    .gate-pipeline { border-left: 4px solid var(--indigo); }
    .scope-in { color: var(--ok); font-weight: 700; white-space: nowrap; }
    .scope-out { color: var(--err); font-weight: 700; white-space: nowrap; }

    /* ---- Tab 5 side-by-side diff: baseline(left) vs live(right) ---- */
    .diff-table {
      width: 100%;
      border-collapse: collapse;
      table-layout: fixed;
      font-family: var(--font-mono);
      font-size: 11.8px;
    }
    .diff-table th {
      background: var(--surface-2);
      color: var(--muted);
      font-size: 11px;
      font-weight: 700;
      padding: 4px 8px;
      border: 1px solid var(--rule);
      text-align: left;
    }
    .diff-table td {
      padding: 2px 8px;
      vertical-align: top;
      white-space: pre-wrap;
      overflow-wrap: anywhere;
      border: 1px solid var(--rule);
    }
    .diff-table td.ln {
      width: 44px;
      color: var(--faint);
      text-align: right;
      user-select: none;
    }
    .diff-del td.lt { background: var(--err-tint); color: var(--err); }
    .diff-ins td.rt { background: var(--ok-tint); color: var(--ok); }
    .diff-rep td.lt, .diff-rep td.rt { background: var(--warn-tint); color: var(--warn); }
    .diff-equal td { color: var(--muted); }
    .diff-consistent {
      background: var(--ok-tint);
      border-left: 3px solid var(--ok);
      border-radius: 5px;
      padding: 8px 11px;
      font-size: 12.5px;
      margin: 8px 0;
    }

    /* ---- Tab 5 anti-regression cases & history selector ---- */
    .anti-table { width: 100%; border-collapse: collapse; font-size: 12.3px; }
    .anti-table th {
      background: var(--surface-2);
      color: var(--muted);
      font-size: 11.5px;
      font-weight: 700;
      padding: 6px 8px;
      border: 1px solid var(--rule);
      text-align: left;
    }
    .anti-table td {
      padding: 6px 8px;
      border: 1px solid var(--rule);
      vertical-align: top;
      overflow-wrap: anywhere;
    }
    .history-select {
      min-height: 30px;
      padding: 3px 8px;
      border-radius: 5px;
      border: 1px solid var(--rule);
      background: var(--surface);
      color: var(--ink);
      font-family: var(--font-sans);
      font-size: 12px;
      font-weight: 600;
      max-width: 100%;
    }

    /* ---- Tab 6 PAMD approval desk & ANN annotation governance ---- */
    .pamd-card {
      background: var(--surface);
      border: 1px solid var(--warn);
      border-left: 4px solid var(--warn);
      border-radius: 6px;
      padding: 10px 12px;
      margin-bottom: 10px;
    }
    .pamd-head {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 6px;
      margin-bottom: 6px;
      font-size: 12.8px;
    }
    .pamd-comment {
      width: 100%;
      margin-top: 8px;
      padding: 6px 9px;
      border-radius: 5px;
      border: 1px solid var(--rule);
      background: var(--surface);
      color: var(--ink);
      font-family: var(--font-sans);
      font-size: 12.5px;
      resize: vertical;
    }
    .pamd-comment:read-only { background: var(--surface-2); color: var(--muted); }
    .pamd-actions { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; align-items: center; }
    .annotation-form {
      display: flex;
      flex-direction: column;
      gap: 7px;
      background: var(--surface-2);
      border: 1px solid var(--rule);
      border-radius: 6px;
      padding: 10px 12px;
      margin-top: 10px;
    }
    .annotation-form textarea, .annotation-form select {
      width: 100%;
      padding: 5px 9px;
      border-radius: 5px;
      border: 1px solid var(--rule);
      background: var(--surface);
      color: var(--ink);
      font-family: var(--font-sans);
      font-size: 12.5px;
      resize: vertical;
    }
    .ann-list { margin: 6px 0 0 18px; padding: 0; font-size: 12.5px; }
    .ann-list li { margin-bottom: 4px; overflow-wrap: anywhere; }

    /* ---- Tab 2 collapsible tree outline (fully decoupled from svg viewport) ---- */
    .tree-view {
      max-height: 560px;
      overflow: auto;
      background: var(--bg);
      border: 1px solid var(--rule-strong);
      border-radius: 6px;
      padding: 8px 10px;
      user-select: none;
    }
    .tree-node {
      display: flex;
      align-items: center;
      gap: 6px;
      padding: 3px 4px;
      border-radius: 4px;
      font-size: 12.8px;
      min-height: 26px;
    }
    .tree-node:hover { background: var(--surface-2); }
    .tree-node.tree-container { font-weight: 700; color: var(--ink); }
    .tree-node.tree-wing { color: var(--indigo); }
    .tree-node.tree-leaf { cursor: pointer; }
    .tree-node.tree-leaf.selected { outline: 2px solid var(--accent); background: var(--surface-2); }
    .tree-node.tree-leaf.delta-hit { color: var(--warn); }
    .tree-toggle {
      min-width: 34px;
      min-height: 24px;
      padding: 1px 5px;
      border-radius: 4px;
      border: 1px solid var(--rule);
      background: var(--surface);
      color: var(--muted);
      font-family: var(--font-mono);
      font-size: 11.5px;
      font-weight: 700;
      cursor: pointer;
    }
    .tree-toggle:hover { border-color: var(--rule-strong); background: var(--surface-3); }
    .tree-children { margin-left: 18px; border-left: 1px dashed var(--rule); padding-left: 6px; }

    /* ---- Tab 1 focus write-back controls ---- */
    .focus-actions { display: inline-flex; flex-wrap: wrap; gap: 4px; align-items: center; }

    @media (max-width: 900px) {
      .hub-bar { flex-direction: column; align-items: stretch; }
      .hub-bar-left, .hub-bar-right { justify-content: space-between; }
      #project-select { min-width: 0; width: 100%; max-width: 100%; }
      .diff-table { table-layout: auto; }
      .tree-view { max-height: 440px; }
      .pamd-card, .annotation-form { padding: 8px 9px; }
    }

    @media (max-width: 960px) {
      .progress-strip { grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); }
      .split-2, .principles-grid, .gate-steps { grid-template-columns: minmax(0, 1fr); }
      .coupling-grid { grid-template-columns: minmax(0, 1fr); }
    }
    @media (max-width: 680px) {
      .shell { padding: 10px 11px 28px; }
      .progress-strip { grid-template-columns: minmax(0, 1fr); gap: 8px; }
      .brand-row h1 { font-size: 17px; }
      .nav-tabs { gap: 4px; padding-bottom: 6px; border-bottom: none; }
      .tab-btn { padding: 5px 9px; font-size: 11.8px; min-height: 32px; border: 1px solid var(--rule); border-radius: 5px; }
      .tab-btn.active { background: var(--accent-tint); border-color: var(--accent); }
      .svg-viewport { height: 420px; }
      table.bp-table thead { display: none; }
      table.bp-table, table.bp-table tbody, table.bp-table tr, table.bp-table td {
        display: block;
        width: 100%;
      }
      table.bp-table tr {
        border: 1px solid var(--rule);
        border-radius: 5px;
        margin-bottom: 8px;
        padding: 6px 8px;
        background: var(--surface);
      }
      table.bp-table td {
        border-bottom: none;
        padding: 3px 0;
        white-space: normal !important;
      }
      table.bp-table td::before {
        content: attr(data-label) "：";
        font-weight: 700;
        color: var(--muted);
      }
    }

    /* ---------------- Triage-first workbench ---------------- */
    .nav-primary { border-bottom: 1px solid var(--rule); margin-bottom: 2px; }
    .nav-primary .tab-btn { font-weight: 700; }
    .nav-ledger { padding-top: 4px; }
    .nav-ledger .tab-btn { font-size: 11.8px; opacity: 0.88; }
    .nav-ledger .tab-btn.active { opacity: 1; }

    .triage-banner {
      display: flex; justify-content: space-between; align-items: center; gap: 14px;
      border-radius: 7px; padding: 12px 16px; margin-bottom: 12px; border: 1px solid var(--rule);
      font-size: 13px; line-height: 1.55;
    }
    .triage-banner-warn { background: var(--warn-tint); border-left: 4px solid var(--warn); }
    .triage-banner-ok { background: var(--ok-tint); border-left: 4px solid var(--ok); }

    .triage-layout { display: grid; grid-template-columns: minmax(0, 1fr) 310px; gap: 14px; align-items: start; }
    .triage-main { min-width: 0; }
    .review-card {
      border: 1px solid var(--rule); border-left: 4px solid var(--accent);
      border-radius: 7px; background: var(--surface); padding: 11px 13px; margin-bottom: 11px;
      cursor: pointer; transition: box-shadow 0.14s ease, border-color 0.14s ease;
    }
    .review-card:hover { box-shadow: 0 2px 9px rgba(15, 118, 110, 0.10); }
    .review-card.review-p0 { border-left-color: var(--err); }
    .review-card.review-p1 { border-left-color: var(--warn); }
    .review-card.review-selected { border-color: var(--accent); box-shadow: 0 0 0 2px var(--accent-tint); }
    .review-card-head { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 8px; align-items: flex-start; }
    .review-why { font-size: 12.2px; color: var(--muted); max-width: 48%; }
    .review-look {
      margin: 7px 0; padding: 6px 9px; border-radius: 5px; font-size: 12.3px;
      background: var(--surface-2); border-left: 3px solid var(--accent);
    }
    .review-split { display: grid; grid-template-columns: minmax(0, 0.9fr) minmax(0, 1.1fr); gap: 9px; margin: 7px 0; }
    .review-col-title { font-size: 12.1px; font-weight: 700; color: var(--muted); margin-bottom: 4px; }
    .review-right .code-block { max-height: 300px; overflow: auto; }
    .review-actions { display: flex; flex-wrap: wrap; gap: 7px; align-items: center; margin-top: 7px; }
    .review-check { display: inline-flex; align-items: center; gap: 4px; font-size: 12.3px; font-weight: 700; color: var(--muted); }
    .triage-contract { margin: 6px 0; padding-left: 17px; font-size: 12.4px; line-height: 1.6; }
    .triage-contract.muted { color: var(--muted); padding-left: 0; }
    .pamd-diff-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 9px; margin: 7px 0; }
    .pamd-diff-grid h4 { margin: 0 0 4px; font-size: 12.2px; color: var(--muted); }
    .pamd-before { border-left: 3px solid var(--err); }
    .pamd-after { border-left: 3px solid var(--ok); }
    .inline-diff { margin-top: 4px; }
    .inline-diff summary { cursor: pointer; font-size: 12px; color: var(--accent); font-weight: 700; }
    .triage-autopass { margin-top: 10px; border: 1px dashed var(--rule); border-radius: 6px; padding: 9px 12px; font-size: 12.5px; }
    .triage-autopass summary { cursor: pointer; font-weight: 700; color: var(--muted); }
    .triage-spotlight {
      position: sticky; top: 12px; border: 1px solid var(--rule); border-radius: 7px;
      background: var(--surface-2); padding: 12px 13px;
    }
    .triage-spotlight h3 { margin: 0 0 7px; font-size: 13.5px; }
    .triage-spotlight-sub { font-size: 12px; color: var(--muted); margin-bottom: 6px; }
    .triage-spotlight-chips { display: flex; flex-wrap: wrap; gap: 4px; margin-bottom: 9px; }
    .triage-spotlight-selected { font-size: 12.2px; line-height: 1.55; margin-bottom: 9px; }
    .triage-spotlight .muted { color: var(--muted); }

    /* ---- Dual-mode Home: Mission Control Cockpit (0 pending expanded / >0 collapsed) ---- */
    .triage-mission-grid {
      display: grid; grid-template-columns: minmax(0, 1.65fr) minmax(0, 1fr);
      gap: 14px; align-items: start; margin-bottom: 12px;
    }
    .mission-col { min-width: 0; display: flex; flex-direction: column; gap: 12px; }
    .mission-focus-card, .mission-radar-card, .mission-actions-card, .mission-guardrails-card {
      margin-bottom: 0;
    }
    .mission-summary-box {
      background: var(--surface-2); border: 1px solid var(--rule); border-radius: 5px;
      padding: 9px 11px; margin: 8px 0; font-size: 12.6px; line-height: 1.6;
    }
    .mission-sub-label {
      font-size: 12px; font-weight: 700; color: var(--muted); margin: 9px 0 5px;
    }
    .mission-chip-row { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
    .mission-next-list { margin: 4px 0 0 18px; padding: 0; font-size: 12.6px; line-height: 1.65; }
    .mission-next-list li { margin-bottom: 3px; }
    .mission-radar-grid {
      display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 9px; margin-top: 8px;
    }
    .mission-radar-group {
      background: var(--surface-2); border: 1px solid var(--rule); border-radius: 6px;
      padding: 9px 10px; min-width: 0;
    }
    .mission-radar-head {
      display: flex; justify-content: space-between; align-items: center; gap: 6px;
      font-size: 12.2px; font-weight: 700; margin-bottom: 7px;
    }
    .mission-action-list { display: flex; flex-direction: column; gap: 8px; margin-top: 8px; }
    .mission-action-tile {
      width: 100%; text-align: left; padding: 9px 11px; border-radius: 6px;
      border: 1px solid var(--rule); background: var(--surface-2); color: var(--ink);
      cursor: pointer; transition: border-color 0.14s ease, background 0.14s ease;
    }
    .mission-action-tile:hover { border-color: var(--accent); background: var(--accent-tint); }
    .mission-action-title { font-size: 12.8px; font-weight: 700; color: var(--ink); }
    .mission-action-desc { font-size: 11.8px; color: var(--muted); margin-top: 2px; line-height: 1.45; }
    .mission-guard-list { display: flex; flex-direction: column; gap: 6px; margin-top: 8px; }
    .mission-guard-item {
      background: var(--surface-2); border: 1px solid var(--rule); border-left: 3px solid var(--err);
      border-radius: 5px; padding: 6px 9px; font-size: 12.2px; line-height: 1.5;
      overflow-wrap: anywhere;
    }
    .mission-guard-item.guard-ann { border-left-color: var(--warn); }
    .triage-mission-collapse {
      margin-top: 12px; border: 1px solid var(--rule); border-radius: 7px;
      background: var(--surface); padding: 10px 13px;
    }
    .triage-mission-collapse > summary {
      cursor: pointer; font-size: 12.8px; font-weight: 700; color: var(--muted);
    }
    .triage-mission-collapse[open] > summary { margin-bottom: 10px; color: var(--ink); }
    .triage-quick-ann { border-left: 4px solid var(--warn); }
    .triage-context-strip {
      display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between;
      gap: 10px; padding: 9px 13px; margin-bottom: 12px;
      background: var(--surface); border: 1px solid var(--rule); border-left: 4px solid var(--accent);
      border-radius: 7px; font-size: 12.4px; line-height: 1.5;
    }
    .triage-context-main { min-width: 0; flex: 1 1 420px; display: flex; flex-direction: column; gap: 4px; }
    .triage-context-actions { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }

    .node-spotlit rect.card-main { stroke: var(--accent) !important; stroke-width: 3px !important; }
    .tree-leaf.node-dimmed { opacity: 0.28; }

    .source-preview-drawer {
      position: fixed; top: 0; right: 0; bottom: 0; width: min(620px, 92vw); z-index: 60;
      background: var(--surface); border-left: 1px solid var(--rule);
      box-shadow: -8px 0 24px rgba(0, 0, 0, 0.16); overflow: auto; padding: 12px 14px;
    }
    .source-drawer-head { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 8px; align-items: center; margin-bottom: 8px; }
    .source-drawer-actions { display: flex; flex-wrap: wrap; gap: 5px; }
    .source-drawer-note { margin: 6px 0; padding: 6px 9px; border-radius: 5px; background: var(--warn-tint); font-size: 12.2px; }
    .source-drawer-foot { margin-top: 8px; font-size: 10.8px; color: var(--muted); word-break: break-all; }
    .source-loading { padding: 16px; color: var(--muted); font-size: 12.5px; }
    .source-code { border: 1px solid var(--rule); border-radius: 5px; overflow: auto; overflow-x: auto; max-height: calc(100vh - 150px); background: var(--surface-2); }
    .source-line { display: flex; gap: 8px; font: 11.8px/1.55 Consolas, "Courier New", monospace; white-space: pre; }
    .source-line:hover { background: var(--accent-tint); }
    .source-line.source-line-hit { background: var(--warn-tint); }
    .source-ln { flex: 0 0 48px; text-align: right; color: var(--muted); user-select: none; border-right: 1px solid var(--rule); padding-right: 6px; }
    .source-line code { white-space: pre; }
    .source-code-fallback { max-height: calc(100vh - 170px); overflow: auto; }

    @media (max-width: 900px) {
      .triage-layout, .triage-mission-grid { grid-template-columns: minmax(0, 1fr); }
      .mission-radar-grid { grid-template-columns: minmax(0, 1fr); }
      .triage-spotlight { position: static; }
      .pamd-diff-grid, .review-split { grid-template-columns: minmax(0, 1fr); }
      .review-why { max-width: 100%; }
    }
"""
