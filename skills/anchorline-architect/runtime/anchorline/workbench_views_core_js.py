"""SEP-1865 bridge, core helpers, node detail drawer, roadmap and architecture tab renderers."""

from __future__ import annotations

WORKBENCH_VIEWS_CORE_JS = r"""

    const IN_IFRAME = Boolean(window.parent && window.parent !== window);
    let BUNDLE = JSON.parse(document.getElementById("anchorline-data").textContent);

    function defaultSessionPair() {
      const s = (BUNDLE && BUNDLE.sessions) || [];
      if (s.length >= 3) {
        return { from: s[Math.max(0, s.length - 3)].id, to: s[s.length - 1].id };
      }
      if (s.length === 2) {
        return { from: s[0].id, to: s[1].id };
      }
      if (s.length === 1) {
        return { from: s[0].id, to: s[0].id };
      }
      return { from: "", to: "" };
    }
    const initPair = defaultSessionPair();

    let UI_STATE = {
      activeTab: "triage",
      diagramKind: "flowchart",
      spotlightMode: false,
      triageSelectedKey: "",
      reviewedKeys: {},
      triageAutopassOpen: false,
      triageQuickAnnOpen: false,
      sourcePreview: null,
      zoom: 1.0,
      panX: 0,
      panY: 0,
      needsAutoFit: true,
      lastFitKey: "",
      dimFilter: "ALL",
      statusFilter: "ALL",
      selectedNodeId: "",
      vaultQuery: "",
      vaultDriftOnly: false,
      vaultFocusId: "",
      historySel: {},
      treeCollapsed: {},
      drafts: { pamd: {}, ann: {} },
      previewDocName: "",
      sesFrom: initPair.from,
      sesTo: initPair.to,
      inMcpHost: false,
      hostCaps: {},
      manualTheme: false,
      liveSessionSpotlight: false,
      liveSessionId: "",
      liveSessionScope: "last",
    };

    function syncAutoTheme() {
      if (UI_STATE.manualTheme) return;
      const docEl = document.documentElement;
      if (docEl.classList.contains("dark")) docEl.setAttribute("data-theme", "dark");
      else if (docEl.classList.contains("light")) docEl.setAttribute("data-theme", "light");
      else if (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches) {
        docEl.setAttribute("data-theme", "dark");
      }
    }
    syncAutoTheme();
    window.addEventListener("themechange", syncAutoTheme);

    /* ---------------- MCP Apps (SEP-1865) Lightweight Bridge ---------------- */
    let rpcSeq = 1;
    const pendingRpc = new Map();

    function sendRpcRequest(method, params, opts) {
      const options = opts || {};
      if (!IN_IFRAME || (!UI_STATE.inMcpHost && !options.allowHandshake)) {
        return Promise.reject(new Error("offline"));
      }
      const id = rpcSeq++;
      const timeoutMs = options.timeoutMs || 8000;
      return new Promise((resolve, reject) => {
        const timer = setTimeout(() => {
          pendingRpc.delete(id);
          reject(new Error("timeout"));
        }, timeoutMs);
        pendingRpc.set(id, { resolve, reject, timer });
        window.parent.postMessage({ jsonrpc: "2.0", id, method, params: params || {} }, "*");
      });
    }

    function sendRpcNotification(method, params) {
      if (!IN_IFRAME || !UI_STATE.inMcpHost) return;
      window.parent.postMessage({ jsonrpc: "2.0", method, params: params || {} }, "*");
    }

    function reportFrameSize() {
      if (!UI_STATE.inMcpHost) return;
      const h = Math.max(480, document.documentElement.scrollHeight || 640);
      sendRpcNotification("ui/notifications/size-changed", { height: h });
    }

    function applyHostContext(ctx) {
      if (!ctx) return;
      if (ctx.theme === "dark" || ctx.theme === "light") {
        document.documentElement.setAttribute("data-theme", ctx.theme);
      }
      if (ctx.styles && ctx.styles.variables) {
        for (const [k, v] of Object.entries(ctx.styles.variables)) {
          if (v) document.documentElement.style.setProperty(k, v);
        }
      }
    }

    window.addEventListener("message", (ev) => {
      const msg = ev.data;
      if (!msg || msg.jsonrpc !== "2.0") return;
      if (msg.method === "ping" && msg.id !== undefined && msg.id !== null) {
        if (window.parent && window.parent !== window) {
          window.parent.postMessage({ jsonrpc: "2.0", id: msg.id, result: {} }, "*");
        }
        return;
      }
      if (msg.id !== undefined && msg.id !== null && pendingRpc.has(msg.id)) {
        const entry = pendingRpc.get(msg.id);
        clearTimeout(entry.timer);
        pendingRpc.delete(msg.id);
        if (msg.error) entry.reject(msg.error);
        else entry.resolve(msg.result);
        return;
      }
      if (msg.method === "ui/notifications/tool-result" && msg.params) {
        const sc = msg.params.structuredContent || (msg.params.result && msg.params.result.structuredContent);
        if (sc && sc.initialized !== undefined) {
          applyBundle(sc);
          const pair = defaultSessionPair();
          if (!(BUNDLE.sessions || []).some(s => s.id === UI_STATE.sesTo)) {
            UI_STATE.sesFrom = pair.from;
            UI_STATE.sesTo = pair.to;
          }
          renderApp();
        }
      } else if (msg.method === "ui/notifications/host-context-changed") {
        applyHostContext(msg.params);
      }
    });

    async function initMcpBridge() {
      if (!IN_IFRAME) return;
      for (const ver of ["2026-01-26", "2025-03-26"]) {
        try {
          const initRes = await sendRpcRequest(
            "ui/initialize",
            { protocolVersion: ver, appInfo: { name: "AnchorLine", version: "1.1.0" }, appCapabilities: {} },
            { allowHandshake: true, timeoutMs: 1400 }
          );
          if (initRes) {
            UI_STATE.inMcpHost = true;
            UI_STATE.hostCaps = initRes.hostCapabilities || {};
            applyHostContext(initRes.hostContext);
            sendRpcNotification("ui/notifications/initialized", {});
            reportFrameSize();
            return;
          }
        } catch (err) {
          if (err && err.message === "timeout") {
            UI_STATE.inMcpHost = false;
            return;
          }
        }
      }
      UI_STATE.inMcpHost = false;
    }

    /* ---------------- Helpers ---------------- */
    function esc(s) {
      return String(s == null ? "" : s)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;");
    }

    function fmtInline(s) {
      let text = String(s == null ? "" : s);
      const codeChunks = [];
      // Protect inline code first so `**` inside backticks is never parsed as bold.
      text = text.replace(/`([^`]+)`/g, function (_m, code) {
        codeChunks.push(code);
        return "\u0000CODE" + (codeChunks.length - 1) + "\u0000";
      });
      const htmlLines = text.split(/\r?\n/).map(function (line) {
        const bullet = line.match(/^\s*[-*•]\s+(.*)$/);
        const body = bullet ? bullet[1] : line;
        const bolded = esc(body).replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
        return (bullet ? "• " : "") + bolded;
      });
      return htmlLines.join("<br>").replace(/\u0000CODE(\d+)\u0000/g, function (_m, idx) {
        const code = esc(codeChunks[Number(idx)]);
        return '<code class="mono" style="background:var(--surface-2);padding:1px 4px;border-radius:3px;">' + code + "</code>";
      });
    }

    function showToast(txt) {
      const el = document.getElementById("toast");
      el.textContent = txt;
      el.style.display = "block";
      clearTimeout(el._t);
      el._t = setTimeout(() => { el.style.display = "none"; }, 2400);
    }

    function fmtPct(v) {
      if (v === null || v === undefined || v === "" || isNaN(Number(v))) return "—";
      return (Math.round(Number(v) * 10) / 10) + "%";
    }

    function statusChipClass(st) {
      if (st === "verified" || st === "PASS" || st === "COMPLIANT" || st === "PRESERVED" || st === "MATCHED_BASELINE") return "chip-ok";
      if (st === "polish") return "chip-polish";
      if (st === "active" || st === "implemented" || st === "WARN" || st === "WARN_NEEDS_SYNC" || st === "PLANNED_PROGRESSION" || st === "AMENDED_WITH_APPROVAL") return "chip-warn";
      if (st === "drifted" || st === "blocked" || st === "FAIL" || st === "NON_COMPLIANT_DRIFT_BLOCKED" || st === "UNAPPROVED_USAGE_DRIFT" || st === "LIVE_DRIFT_DETECTED" || st === "SOURCE_MISSING") return "chip-err";
      return "chip-neutral";
    }

    function normalizeStaleEntry(item) {
      if (item && typeof item === "object") {
        return {
          id: String(item.id || item.node_id || item.target_id || "").trim(),
          evd_id: String(item.evd_id || "").trim(),
          test_anchors: Array.isArray(item.test_anchors) ? item.test_anchors.map(String) : [],
          raw: item,
        };
      }
      return { id: String(item == null ? "" : item).trim(), evd_id: "", test_anchors: [], raw: item };
    }

    function staleEntries() {
      const raw = ((BUNDLE.live_audit || {}).stale_verified_nodes) || [];
      const seen = new Set();
      const out = [];
      raw.forEach(function (item) {
        const entry = normalizeStaleEntry(item);
        if (!entry.id || seen.has(entry.id)) return;
        seen.add(entry.id);
        out.push(entry);
      });
      return out;
    }

    function staleReviewKey(item) {
      return "stale:" + normalizeStaleEntry(item).id;
    }

    /* ---------------- Version 3 shared write-back / diff helpers ---------------- */
    function bridgeWritable() {
      const bridge = window.__AL_WB_BRIDGE__;
      return Boolean(bridge && typeof bridge.isWritable === "function" && bridge.isWritable());
    }

    function readonlyHintText() {
      const bridge = window.__AL_WB_BRIDGE__;
      return (bridge && bridge.readonlyHint) || "当前为离线静态快照，请通过 http://127.0.0.1:18920 打开在线工作台执行写回";
    }

    function antiRegressionTable(cases) {
      const rows = (cases || []).map(function (c, idx) {
        const caseId = c.case_id || c.id || ("REG-" + (idx + 1));
        const scenario = c.scenario || c.title || "-";
        const forbidden = c.forbidden_behavior || "-";
        const guard = c.expected_guard || "";
        const version = c.added_in_version || c.version || 1;
        return '<tr><td class="mono">' + esc(caseId) + "</td><td>" + esc(scenario) + "</td><td>" + esc(forbidden) +
          '</td><td>' + esc(guard || "-") + '</td><td class="mono">v' + esc(String(version).replace(/^v/i, "")) + "</td></tr>";
      }).join("");
      return '<table class="anti-table"><thead><tr><th>反例 ID</th><th>触发场景</th><th>严禁重蹈的禁止行为</th><th>期望守卫</th><th>引入版本</th></tr></thead><tbody>' +
        (rows || '<tr><td colspan="5" style="color:var(--muted);">暂无登记反例</td></tr>') + "</tbody></table>";
    }

    function sideBySideDiffHtml(rows) {
      if (!Array.isArray(rows) || !rows.length) return "";
      const body = rows.map(function (r) {
        const op = r.op === "delete" ? "del" : (r.op === "insert" ? "ins" : (r.op === "replace" ? "rep" : "equal"));
        return '<tr class="diff-' + op + '">' +
          '<td class="ln lt">' + esc(r.left_line == null ? "" : r.left_line) + "</td>" +
          '<td class="lt">' + esc(r.left_text == null ? "" : r.left_text) + "</td>" +
          '<td class="ln rt">' + esc(r.right_line == null ? "" : r.right_line) + "</td>" +
          '<td class="rt">' + esc(r.right_text == null ? "" : r.right_text) + "</td>" +
          "</tr>";
      }).join("");
      return '<div class="table-wrap"><table class="diff-table"><thead><tr><th class="ln">行</th><th>基线原文 (Baseline)</th><th class="ln">行</th><th>实盘现状 (Live)</th></tr></thead><tbody>' + body + "</tbody></table></div>";
    }

    function companionDocText(docName) {
      const direct = (BUNDLE.companion_docs_text || {})[docName];
      if (typeof direct === "string" && direct) return direct;
      const legacy = (BUNDLE.companion_docs || {})[docName];
      return (typeof legacy === "string") ? legacy : "";
    }

    function focusActionHtml(nodeId) {
      const focus = ((BUNDLE.state || {}).current_focus) || {};
      const inFocus = (focus.active_node_ids || []).indexOf(nodeId) >= 0;
      if (!bridgeWritable()) {
        return '<span class="chip chip-neutral readonly-chip" title="' + esc(readonlyHintText()) + '">🔒 焦点写回需在线工作台</span>';
      }
      let html = '<span class="focus-actions">';
      if (inFocus) {
        html += '<button class="btn" type="button" data-hub-focus="remove" data-node-id="' + esc(nodeId) + '">移出焦点</button>';
      } else {
        html += '<button class="btn" type="button" data-hub-focus="add" data-node-id="' + esc(nodeId) + '">加入焦点</button>';
        html += '<button class="btn" type="button" data-hub-focus="only" data-node-id="' + esc(nodeId) + '">设为单焦点</button>';
      }
      return html + "</span>";
    }

    function nodeAnnotationBlock(nodeId) {
      const st = BUNDLE.state || {};
      const all = (st.annotations || []).filter(function (a) { return a && String(a.target_id || "") === String(nodeId); });
      const active = all.filter(function (a) { return a.active !== false; });
      const writable = bridgeWritable();
      let html = '<div style="margin-top:8px;padding:8px 10px;background:var(--surface-2);border-left:3px solid var(--warn);border-radius:5px;font-size:12.5px;">' +
        "<strong>📌 人工批注 (ANN-*)" + (writable ? "" : " · 只读") + "：</strong>";
      if (active.length) {
        html += '<ul class="ann-list">' + active.map(function (a) {
          const toggle = writable
            ? ' <button class="btn" type="button" data-ann-toggle="' + esc(a.id) + '" data-ann-active="false">归档</button>'
            : "";
          return '<li><span class="mono">' + esc(a.id) + "</span> [" + esc(a.severity || "note") + "] " + esc(a.content || "") +
            ' <span style="color:var(--muted);">（' + esc(a.author || "owner") + " · " + esc(a.updated_at || a.created_at || "") + "）</span>" + toggle + "</li>";
        }).join("") + "</ul>";
      } else {
        html += '<div style="color:var(--muted);margin-top:3px;">暂无生效批注。</div>';
      }
      if (writable) {
        html += '<form class="annotation-form" data-ann-target="' + esc(nodeId) + '">' +
          '<div style="font-weight:700;font-size:12.5px;">新增人工批注（' + esc(nodeId) + "）</div>" +
          '<select data-ann-severity aria-label="批注严重度">' +
            '<option value="must_obey">must_obey · 必须遵守</option>' +
            '<option value="note">note · 备注提示</option>' +
          "</select>" +
          '<textarea data-ann-content rows="2" placeholder="填写必须落实的人工约束…"></textarea>' +
          '<div><button class="btn btn-primary" type="submit">提交批注</button></div>' +
          "</form>";
      }
      return html + "</div>";
    }

    function downloadMermaid(kind) {
      const want = (kind === "mindmap" || kind === "tree") ? "mindmap" : "flowchart";
      const text = ((BUNDLE.mermaids || {})[want] || "");
      if (!text) { showToast("当前数据包暂无 Mermaid 源码"); return; }
      const filename = want === "mindmap" ? "master-mindmap.mmd" : "project-flowchart.mmd";
      try {
        const blob = new Blob([text], { type: "text/plain;charset=utf-8" });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = filename;
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(function () { URL.revokeObjectURL(url); }, 1500);
        showToast("已导出 Mermaid: " + filename);
      } catch (_) {
        copyText(text);
      }
    }


    function buildSafeFileUri(rootPath, relPath) {
      const full = (rootPath.replace(/\\/g, "/").replace(/\/$/, "") + "/" + relPath.replace(/^\/+/, "")).split("/");
      const encoded = full.map((seg, i) => (i === 0 && /^[A-Za-z]:$/.test(seg)) ? seg : encodeURIComponent(seg)).join("/");
      return "file:///" + encoded.replace(/^\/+/, "");
    }

    function canToggleAuxPane() {
      if (!UI_STATE.inMcpHost) return false;
      const caps = UI_STATE.hostCaps || {};
      return Boolean(caps.message || caps.updateModelContext || Object.keys(caps).length === 0);
    }

    function sourceFallbackText(relPath) {
      const changed = ((BUNDLE.live_audit || {}).changed_files || []).find(function (f) { return f && f.path === relPath; });
      if (changed && changed.diff_hunk) {
        return { text: String(changed.diff_hunk), note: "当前为内联缓存 Diff（离线快照）；完整实时源码请打开 127.0.0.1:18920 在线工作台。" };
      }
      const fo = BUNDLE.forensics || {};
      const pool = (fo.workflows || []).concat(fo.prompts || []);
      for (let i = 0; i < pool.length; i++) {
        const item = pool[i] || {};
        const anc = item.source_anchor || item.source_binding || {};
        if ((anc.path || item.source_path) === relPath) {
          const body = item.canonical_source_excerpt || item.canonical_text || item.extracted_text || item.diff_text || "";
          if (body) return { text: String(body), note: "当前为基线内联缓存文本（离线快照），可能不含实盘最新修改。" };
        }
      }
      const docs = BUNDLE.companion_docs_text || BUNDLE.companion_docs || {};
      const base = relPath.split("/").pop();
      const docKeys = Object.keys(docs);
      for (let j = 0; j < docKeys.length; j++) {
        if (relPath === docKeys[j] || base === docKeys[j] || relPath.endsWith("/" + docKeys[j])) {
          const text = docs[docKeys[j]];
          if (typeof text === "string" && text) {
            return { text: text, note: "当前为内联配套文档缓存（离线快照）。" };
          }
        }
      }
      return null;
    }

    function sourceVscodeUri(absPath, line) {
      // vscode://file/<absolute path>[:line] — Windows drive colons stay unescaped on purpose.
      const normalized = String(absPath || "").replace(/\\/g, "/");
      const encoded = normalized.split("/").map(function (seg, idx) {
        return (idx === 0 && /^[A-Za-z]:$/.test(seg)) ? seg : encodeURIComponent(seg);
      }).join("/");
      return "vscode://file/" + encoded.replace(/^\/+/, "") + (line ? ":" + line : "");
    }

    function updateSourceDrawer() {
      const el = document.getElementById("source-preview-drawer");
      if (!el) return;
      const sp = UI_STATE.sourcePreview;
      if (!sp) {
        el.hidden = true;
        el.innerHTML = "";
        return;
      }
      el.hidden = false;
      const root = (BUNDLE.project_root || "").replace(/\\/g, "/").replace(/\/$/, "");
      const absPath = sp.abs_path || (root ? (root + "/" + sp.path) : sp.path);
      const uri = sourceVscodeUri(absPath, sp.line || 1);
      const body = sp.loading
        ? '<div class="source-loading">正在读取同源安全源码…</div>'
        : (sp.lines && sp.lines.length
          ? '<div class="source-code">' + sp.lines.map(function (row) {
              const ln = Array.isArray(row) ? row[0] : row.line;
              const txt = Array.isArray(row) ? row[1] : row.text;
              const hit = Number(ln) === Number(sp.line) ? " source-line-hit" : "";
              return '<div class="source-line' + hit + '" id="source-line-' + esc(ln) + '"><span class="source-ln">' + esc(ln) + '</span><code>' + esc(txt) + "</code></div>";
            }).join("") + "</div>"
          : '<pre class="source-code-fallback">' + esc(sp.text || sp.error || "暂无可用源码文本") + "</pre>");
      el.innerHTML = `
        <header class="source-drawer-head">
          <div>
            <span class="chip chip-accent">源码抽屉</span>
            <strong class="mono">${esc(sp.path)}</strong>
            <span class="mono" style="color:var(--muted);">L${esc(sp.line || 1)}${sp.total_lines ? " / 共 " + esc(sp.total_lines) + " 行" : ""}</span>
          </div>
          <div class="source-drawer-actions">
            <button class="btn" type="button" data-source-action="vscode" title="${esc(uri)}">在 VSCode 打开 ↗</button>
            <button class="btn" type="button" data-source-action="copy">复制路径</button>
            <button class="btn" type="button" data-source-action="close">关闭 ✕</button>
          </div>
        </header>
        ${sp.note ? `<div class="source-drawer-note">⚠️ ${esc(sp.note)}</div>` : ""}
        ${sp.error ? `<div class="box-top-err" style="padding:8px 10px;border-radius:5px;">${esc(sp.error)}</div>` : ""}
        ${body}
        <footer class="source-drawer-foot mono">${esc(uri)}</footer>
      `;
      const act = function (name, fn) {
        const btn = el.querySelector('[data-source-action="' + name + '"]');
        if (btn) btn.onclick = fn;
      };
      act("vscode", function () {
        try {
          const a = document.createElement("a");
          a.href = uri;
          a.style.display = "none";
          document.body.appendChild(a);
          a.click();
          a.remove();
          showToast("已请求 VSCode 跳转到 " + sp.path + ":" + (sp.line || 1));
        } catch (_) {
          copyText(uri);
        }
      });
      act("copy", function () { copyText(sp.path); });
      act("close", function () { UI_STATE.sourcePreview = null; updateSourceDrawer(); });
      if (sp.loadingHighlight) {
        const hit = el.querySelector(".source-line-hit");
        if (hit && typeof hit.scrollIntoView === "function") {
          try { hit.scrollIntoView({ block: "center" }); } catch (_) { /* ignore */ }
        }
      }
    }

    async function openRepoFile(relPath, line) {
      if (!relPath) return;
      if (relPath.startsWith(".anchorline/docs/")) {
        const docName = relPath.slice(".anchorline/docs/".length);
        if (companionDocText(docName)) {
          UI_STATE.previewDocName = (UI_STATE.previewDocName === docName) ? "" : docName;
          renderApp();
          return;
        }
        // Never fail silently: tell the user inline text is unavailable and copy the repo path.
        showToast("未在数据包中找到内联正文：" + docName + "（已复制仓库路径）");
        copyText(relPath);
        return;
      }
      if (/[*?]/.test(relPath)) {
        showToast("通配路径无法直接打开，已复制：" + relPath);
        copyText(relPath);
        return;
      }
      const lineNo = Math.max(1, parseInt(line || 1, 10) || 1);
      if (canToggleAuxPane()) {
        // MCP host keeps its native aux-pane behavior; the drawer stays a same-origin browser affordance.
        const root = (BUNDLE.project_root || "").replace(/\\/g, "/").replace(/\/$/, "");
        if (root) {
          const uri = buildSafeFileUri(root, relPath);
          sendRpcRequest("com.google.antigravity/toggle-aux-pane", { tabType: "fileView", uri }, { timeoutMs: 2500 })
            .then((r) => { if (r && r.isError) showToast("路径: " + relPath); })
            .catch(() => { showToast("路径: " + relPath); });
          return;
        }
      }
      UI_STATE.sourcePreview = { path: relPath, line: lineNo, loading: true, lines: [], error: "" };
      updateSourceDrawer();
      const bridge = window.__AL_WB_BRIDGE__;
      if (bridge && typeof bridge.fetchSource === "function" && bridgeWritable()) {
        try {
          const res = await bridge.fetchSource(relPath, lineNo);
          if (res && res.ok) {
            UI_STATE.sourcePreview = {
              path: res.path || relPath,
              line: res.focus_line || lineNo,
              total_lines: res.total_lines || 0,
              abs_path: res.abs_path || "",
              lines: res.lines || [],
              text: res.binary ? "（二进制文件，不提供文本预览）" : "",
              loading: false,
              loadingHighlight: true,
              error: "",
              note: "",
            };
          } else {
            UI_STATE.sourcePreview = { path: relPath, line: lineNo, loading: false, lines: [], text: "", error: "源码读取失败：" + ((res && res.error) || "同源安全接口拒绝了该路径") };
          }
        } catch (err) {
          const fb = sourceFallbackText(relPath);
          UI_STATE.sourcePreview = {
            path: relPath, line: lineNo, loading: false, lines: [],
            text: fb ? fb.text : "", note: fb ? fb.note : "",
            error: fb ? "" : "在线源码接口不可用（" + ((err && err.message) || "网络错误") + "），且数据包内无内联缓存。",
          };
        }
      } else {
        const fb = sourceFallbackText(relPath);
        UI_STATE.sourcePreview = {
          path: relPath, line: lineNo, loading: false, lines: [],
          text: fb ? fb.text : "", note: fb ? fb.note : "",
          error: fb ? "" : "离线快照未缓存该文件正文，请打开 127.0.0.1:18920 在线工作台查看实盘源码。",
        };
      }
      updateSourceDrawer();
    }

    function fallbackExecCopy(txt) {
      try {
        const ta = document.createElement("textarea");
        ta.value = txt;
        ta.style.position = "fixed";
        ta.style.opacity = "0";
        document.body.appendChild(ta);
        ta.focus();
        ta.select();
        const ok = document.execCommand("copy");
        ta.remove();
        return Boolean(ok);
      } catch (_) {
        return false;
      }
    }

    function copyText(txt) {
      const done = (ok) => showToast(ok ? ("已复制: " + txt.slice(0, 42)) : ("路径/内容: " + txt.slice(0, 42)));
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(txt).then(() => done(true)).catch(() => done(fallbackExecCopy(txt)));
      } else {
        done(fallbackExecCopy(txt));
      }
    }

    async function triggerLiveAudit() {
      // Online hub: refresh straight through the bridge adapter (never bypass CSRF/anti-bleed guards).
      if (window.__AL_WB_BRIDGE__ && bridgeWritable()) {
        showToast("正在通过在线总台刷新实时基线...");
        try {
          await window.__AL_WB_BRIDGE__.reloadBundle();
          showToast("实时基线与 Session 快照已刷新");
        } catch (_) {
          showToast("在线刷新失败，请检查 127.0.0.1:18920 总台连接");
        }
        return;
      }
      if (!UI_STATE.inMcpHost) {
        showToast("当前为独立快照视图：最新 Session 与节点数据已内嵌就绪");
        return;
      }
      try {
        showToast("正在扫描最新工作区与 Session 差异...");
        const res = await sendRpcRequest("tools/call", {
          name: "app_refresh_bundle",
          arguments: { project_root: BUNDLE.project_root || "" },
        });
        if (res && res.structuredContent) {
          applyBundle(res.structuredContent);
          renderApp();
          showToast("实时基线与 Session 快照已刷新");
        }
      } catch (e) {
        showToast("刷新失败，请重新打开侧边栏基线台");
      }
    }

    async function triggerOpenWebHub() {
      if (window.__AL_WB_BRIDGE__ && window.__AL_WB_BRIDGE__.mode === "hub") {
        showToast("当前已在在线大屏模式（127.0.0.1:18920）；无需重复打开，可点「刷新实时状态」拉取最新基线");
        return;
      }
      if (!UI_STATE.inMcpHost) {
        showToast("当前为独立离线工作台视图；如需多项目实时大屏请运行 anchorline hub 或访问 http://127.0.0.1:18920");
        return;
      }
      try {
        showToast("正在唤醒本地 127.0.0.1 Web 总台...");
        const res = await sendRpcRequest("tools/call", {
          name: "app_ensure_web_hub",
          arguments: { project_root: BUNDLE.project_root || "", launch_browser: true },
        });
        const url = res && res.structuredContent && res.structuredContent.url;
        if (url) {
          sendRpcRequest("ui/open-link", { url }, { timeoutMs: 2500 }).catch(() => {});
          showToast("已唤醒本地大屏: " + url);
        }
      } catch (e) {
        showToast("唤醒本地大屏失败");
      }
    }

    function downloadSvg(kind) {
      const svg = (BUNDLE.svgs || {})[kind] || "";
      if (!svg) return;
      const mapFile = { flowchart: "project-flowchart.svg", mindmap: "master-mindmap.svg", delta: "change-delta.svg" };
      if (canToggleAuxPane() && BUNDLE.project_root && mapFile[kind]) {
        const uri = buildSafeFileUri(BUNDLE.project_root, ".anchorline/diagrams/" + mapFile[kind]);
        sendRpcRequest("com.google.antigravity/toggle-aux-pane", { tabType: "fileView", uri }, { timeoutMs: 2500 }).catch(() => {});
      }
      try {
        const blob = new Blob([svg], { type: "image/svg+xml;charset=utf-8" });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = mapFile[kind] || (kind + ".svg");
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(url), 1500);
        showToast("已导出 SVG: " + (mapFile[kind] || (kind + ".svg")));
      } catch (_) {
        showToast("可在 .anchorline/diagrams/ 查看 SVG 文件");
      }
    }

    /* ---------------- Session-Range Diff & Coupling Propagation ---------------- */

    function renderNodeDetailCard(nodeId) {
      if (!nodeId) return "";
      const st = BUNDLE.state || {};
      const stLabels = (BUNDLE.labels || {}).status || {};
      const m = BUNDLE.metrics || {};
      const allScores = Object.assign(
        {},
        ((m.dimensions || {}).product || {}).node_scores || {},
        ((m.dimensions || {}).function || {}).node_scores || {},
        ((m.dimensions || {}).code || {}).node_scores || {}
      );
      const sesDiff = computeSessionRangeDiff(UI_STATE.sesFrom, UI_STATE.sesTo);
      const staleIds = new Set(staleEntries().map(function (entry) { return entry.id; }));
      const staleChip = staleIds.has(nodeId) ? '<span class="chip chip-err" title="源码已变更，历史证据待重验">待重验 ↻</span>' : "";
      const coupled = Array.from(computeCoupledSet(nodeId)).filter(x => x !== nodeId);
      const jumpChips = coupled.map(cid => `<span class="chip chip-accent chip-click" data-jump-node="${esc(cid)}">${esc(cid)}</span>`).join(" ");

      const prd = (st.product_nodes || []).find(x => x.id === nodeId);
      const fn = (st.function_nodes || []).find(x => x.id === nodeId);
      const cd = (st.code_nodes || []).find(x => x.id === nodeId);
      const wf = (st.workflows || []).find(x => x.id === nodeId);
      const prm = (st.prompts || []).find(x => x.id === nodeId);
      const bnd = (st.boundaries || []).find(x => x.id === nodeId);
      const ms = (st.milestones || []).find(x => x.id === nodeId);

      let inner = "";
      if (prd) {
        const stepsHtml = (prd.usage_logic || []).map(s =>
          `<li style="margin-bottom:5px;"><strong>第 ${esc(s.step)} 步</strong>：当用户「${esc(s.user_action)}」时 → 系统必须「${esc(s.system_response)}」 → 最终达到「${esc(s.exit_state)}」</li>`
        ).join("");
        inner = `
          <div class="sec-title">
            <span><span class="chip chip-accent">${esc(prd.id)}</span> ${esc(prd.title)}</span>
            <div>
              <span class="chip ${statusChipClass(prd.status)}">${esc(stLabels[prd.status] || prd.status)} · ${allScores[prd.id] || 0}%</span>
              ${staleChip}
              <button class="btn" data-clear-sel="1" style="margin-left:6px;">收起详情 ✕</button>
            </div>
          </div>
          <div class="plain-callout"><strong>🗣️ 白话通俗解释：</strong>${esc(prd.plain_summary || prd.user_goal)}</div>
          ${prd.design_rationale ? `<div class="rationale-callout"><strong>💡 为什么这样设计（允许严审后迭代）：</strong>${esc(prd.design_rationale)}</div>` : ""}
          <div style="font-weight:700;font-size:12.8px;margin:8px 0 4px;">受保护的用户使用逻辑步骤（共 ${(prd.usage_logic || []).length} 步）：</div>
          <ul style="margin:0 0 8px 18px;padding:0;font-size:12.8px;">${stepsHtml}</ul>
          <ul class="kv-list">
            <li><span class="kv-key">交互入口</span>${esc(prd.entry_surface || "-")}</li>
            <li><span class="kv-key">明确不做的事</span>${esc((prd.non_goals || []).join("；") || "-")}</li>
            <li><span class="kv-key">不可违反不变量 (invariants)</span>${esc((prd.invariants || []).join("；") || "-")}</li>
            <li><span class="kv-key">回归测试锚点 (test_anchors)</span><span class="mono">${esc((prd.test_anchors || []).join(" · ") || "-")}</span></li>
            <li><span class="kv-key">防复发反例</span>${antiRegressionTable(prd.anti_regression_cases)}</li>
            <li><span class="kv-key">上下游关联节点（点击可跳转）</span>${jumpChips || "无"}</li>
          </ul>`;
      } else if (fn) {
        inner = `
          <div class="sec-title">
            <span><span class="chip chip-indigo">${esc(fn.id)}</span> ${esc(fn.title)}</span>
            <div>
              <span class="chip ${statusChipClass(fn.status)}">${esc(stLabels[fn.status] || fn.status)} · ${allScores[fn.id] || 0}%</span>
              ${staleChip}
              <button class="btn" data-clear-sel="1" style="margin-left:6px;">收起详情 ✕</button>
            </div>
          </div>
          <div class="plain-callout"><strong>🗣️ 白话通俗解释：</strong>${esc(fn.plain_summary || fn.summary)}</div>
          ${fn.design_rationale ? `<div class="rationale-callout"><strong>💡 技术与架构设计思路：</strong>${esc(fn.design_rationale)}</div>` : ""}
          <ul class="kv-list">
            <li><span class="kv-key">输入什么 → 产出什么</span>${esc((fn.inputs || []).join("、"))} → <strong>${esc((fn.outputs || []).join("、"))}</strong></li>
            <li><span class="kv-key">内部状态流转</span><span class="mono">${esc((fn.state_transitions || []).join(" ｜ ") || "-")}</span></li>
            <li><span class="kv-key">异常兜底机制</span>${esc((fn.failure_recovery || []).join("；") || "-")}</li>
            <li><span class="kv-key">不可违反不变量 (invariants)</span>${esc((fn.invariants || []).join("；") || "-")}</li>
            <li><span class="kv-key">回归测试锚点 (test_anchors)</span><span class="mono">${esc((fn.test_anchors || []).join(" · ") || "-")}</span></li>
            <li><span class="kv-key">防复发反例</span>${antiRegressionTable(fn.anti_regression_cases)}</li>
            <li><span class="kv-key">上下游关联节点（点击可跳转）</span>${jumpChips || "无"}</li>
          </ul>`;
      } else if (cd) {
        const hitFiles = sesDiff.nodeFileMap[cd.id] || [];
        const sesFilesHtml = hitFiles.length
          ? `<div style="margin-top:8px;padding:8px 10px;background:var(--warn-tint);border-radius:5px;font-size:12.5px;">
               <strong>🔍 在所选会话区间（${esc(sesDiff.sFrom.id)} → ${esc(sesDiff.sTo.id)}）内共变更 ${hitFiles.length} 个文件：</strong>
               <ul style="margin:4px 0 0 18px;padding:0;">
                 ${hitFiles.map(f => `<li><span class="mono">[${esc(f.session_id)}] ${esc(f.status)}</span> <button class="file-link" data-open-file="${esc(f.path)}">${esc(f.path)}</button> <span class="mono">(${esc(f.deltaLines)})</span></li>`).join("")}
               </ul>
             </div>`
          : `<div style="margin-top:6px;font-size:12px;color:var(--muted);">在当前所选 Session 区间（${esc(sesDiff.sFrom.id)} → ${esc(sesDiff.sTo.id)}）内该代码模块无文件变动。</div>`;
        inner = `
          <div class="sec-title">
            <span><span class="chip chip-neutral">${esc(cd.id)} · ${esc(cd.layer || 'code')}</span> ${esc(cd.title)}</span>
            <div>
              <span class="chip ${statusChipClass(cd.status)}">${esc(stLabels[cd.status] || cd.status)} · ${allScores[cd.id] || 0}%</span>
              ${staleChip}
              <button class="btn" data-clear-sel="1" style="margin-left:6px;">收起详情 ✕</button>
            </div>
          </div>
          <div class="plain-callout"><strong>🗣️ 模块职责白话说明：</strong>${esc(cd.plain_summary || cd.title)}</div>
          <ul class="kv-list">
            <li><span class="kv-key">负责的源码路径</span>${(cd.owned_paths || []).map(p => `<button class="file-link" data-open-file="${esc(p)}">${esc(p)}</button>`).join(" , ") || "-"}</li>
            <li><span class="kv-key">核心对外函数/入口</span><span class="mono">${esc((cd.entrypoints || []).join(", ") || "-")}</span></li>
            <li><span class="kv-key">允许引用的底层模块</span><span class="mono">${esc((cd.allowed_dependencies || []).join(", ") || "仅标准库（最底层）")}</span></li>
            <li><span class="kv-key">严禁逆向引用的上层模块</span><span class="mono" style="color:var(--err);">${esc((cd.forbidden_dependencies || []).join(", ") || "无")}</span></li>
            ${(cd.invariants || []).length ? `<li><span class="kv-key">刀刃不变量 (invariants)</span>${esc((cd.invariants || []).join("；"))}</li>` : ""}
            ${(cd.test_anchors || []).length ? `<li><span class="kv-key">回归测试锚点 (test_anchors)</span><span class="mono">${esc((cd.test_anchors || []).join(" · "))}</span></li>` : ""}
            <li><span class="kv-key">上下游关联节点（点击可跳转）</span>${jumpChips || "无"}</li>
          </ul>
          ${sesFilesHtml}`;
      } else if (wf) {
        const anc = wf.source_anchor || {};
        const ancPath = anc.path || "";
        const ancMeta = [anc.marker || anc.symbol || "", (anc.line_start || anc.line) ? ("L" + (anc.line_start || anc.line)) : ""].filter(Boolean).join(" · ");
        const wfExcerpt = wf.canonical_source_excerpt || (wf.instructions || "");
        inner = `
          <div class="sec-title">
            <span><span class="chip chip-indigo">${esc(wf.id)}</span> ${esc(wf.title)}</span>
            <button class="btn" data-clear-sel="1">收起详情 ✕</button>
          </div>
          <div class="plain-callout"><strong>🗣️ 工作流设计初衷：</strong>${esc(wf.design_rationale || "-")}</div>
          <ul class="kv-list">
            <li><span class="kv-key">触发时机</span>${esc(wf.trigger || "-")}</li>
            <li><span class="kv-key">源码锚点 (source_anchor)</span>${ancPath ? `<button class="file-link" data-open-file="${esc(ancPath)}">${esc(ancPath)}</button> <span class="mono" style="color:var(--muted);">${esc(ancMeta || "")}</span>` : "-"}</li>
            <li><span class="kv-key">不可破坏不变量</span>${esc((wf.invariants || []).join("；") || "-")}</li>
            <li><span class="kv-key">关联节点</span>${jumpChips || "无"}</li>
          </ul>
          <div style="margin-top:10px;font-weight:700;font-size:12.8px;">防复发典型反例：</div>
          ${antiRegressionTable(wf.anti_regression_cases)}
          ${wfExcerpt ? `<div style="margin-top:10px;font-weight:700;font-size:12.8px;">权威基线源码快照预览：</div><pre class="code-block">${esc(wfExcerpt)}</pre>` : ""}
          <div style="margin-top:10px;"><button class="btn" data-vault-focus="${esc(wf.id)}">去参照排障库看双栏 Diff ↗</button></div>`;
      } else if (prm) {
        const bind = prm.source_binding || {};
        const bindPath = bind.path || "";
        const bindMeta = [bind.marker || bind.symbol || "", (bind.line_start || bind.line) ? ("L" + (bind.line_start || bind.line)) : ""].filter(Boolean).join(" · ");
        inner = `
          <div class="sec-title">
            <span><span class="chip chip-indigo">${esc(prm.id)}</span> ${esc(prm.title)}</span>
            <button class="btn" data-clear-sel="1">收起详情 ✕</button>
          </div>
          <div class="plain-callout"><strong>🗣️ 提示词防坑初衷：</strong>${esc(prm.design_rationale || "-")}</div>
          <ul class="kv-list">
            <li><span class="kv-key">绑定源码文件 (source_binding)</span>${bindPath ? `<button class="file-link" data-open-file="${esc(bindPath)}">${esc(bindPath)}</button> <span class="mono" style="color:var(--muted);">${esc(bindMeta || "")}</span>` : "基线库托管"}</li>
            <li><span class="kv-key">必留语义锚点</span><span class="mono">${esc((prm.must_keep_invariants || []).join(" · ") || "-")}</span></li>
            <li><span class="kv-key">禁止出现的危险模式</span><span class="mono" style="color:var(--err);">${esc((prm.must_never_patterns || []).join(" · ") || "无")}</span></li>
            <li><span class="kv-key">关联节点</span>${jumpChips || "无"}</li>
          </ul>
          <div style="margin-top:10px;font-weight:700;font-size:12.8px;">防复发典型反例：</div>
          ${antiRegressionTable(prm.anti_regression_cases)}
          <div style="margin-top:10px;font-weight:700;font-size:12.8px;">权威基线提示词原文快照：</div>
          <pre class="code-block">${esc(prm.canonical_text || "")}</pre>
          <div style="margin-top:10px;"><button class="btn" data-vault-focus="${esc(prm.id)}">去参照排障库看双栏 Diff ↗</button></div>`;
      } else if (bnd) {
        inner = `
          <div class="sec-title">
            <span><span class="chip chip-err">${esc(bnd.id)} 禁区红线</span> ${esc(bnd.title)}</span>
            <button class="btn" data-clear-sel="1">收起详情 ✕</button>
          </div>
          <div class="plain-callout"><strong>🚫 硬性边界规则：</strong>${esc(bnd.rule || "-")}</div>
          <div class="rationale-callout"><strong>💡 为什么要设这条红线：</strong>${esc(bnd.rationale || "-")}</div>`;
      } else if (ms) {
        inner = `
          <div class="sec-title">
            <span><span class="chip chip-accent">${esc(ms.id)} 阶段里程碑</span> ${esc(ms.title)}</span>
            <button class="btn" data-clear-sel="1">收起详情 ✕</button>
          </div>
          <div class="plain-callout"><strong>🎯 本阶段核心目标：</strong>${esc(ms.goal || "-")}</div>
          <ul class="kv-list">
            <li><span class="kv-key">准出验收标准</span>${esc(ms.exit_criteria || "-")}</li>
            <li><span class="kv-key">当前状态</span><span class="chip ${ms.status === 'completed' ? 'chip-ok' : 'chip-warn'}">${esc(ms.status)}</span></li>
          </ul>`;
      } else {
        return "";
      }

      const annHtml = nodeAnnotationBlock(nodeId);
      const focusHtml = (prd || fn || cd)
        ? `<div style="margin-top:8px;display:flex;flex-wrap:wrap;align-items:center;gap:7px;"><span class="kv-key">当前焦点写回</span>${focusActionHtml(nodeId)}</div>`
        : "";
      const anchorMap = ((BUNDLE.live_audit || {}).anchor_reconcile || {}).by_id || {};
      const anchorHit = anchorMap[nodeId];
      const anchorHtml = anchorHit
        ? `<div style="margin-top:8px;padding:8px 10px;background:var(--err-tint);border-left:3px solid var(--err);border-radius:5px;font-size:12.5px;color:var(--err);">
             <strong>⚠️ 物理锚点失步告警：</strong>${esc(anchorHit.anchor_status || "ANCHOR_MISSING")} — ${esc(anchorHit.hint || "")}
           </div>`
        : "";

      return `<div class="detail-drawer" id="node-detail-drawer">${inner}${focusHtml}${annHtml}${anchorHtml}</div>`;
    }

    /* ---------------- Tab Renderers ---------------- */
    function renderUninit() {
      return `
        <div class="box box-top-warn">
          <h2 class="sec-title">当前目录尚未建立 AnchorLine 最高基线</h2>
          <p>请先通过 Agent 调用 <code>baseline_init</code> 工具或执行 CLI 命令初始化产品(PRD)·功能(FN)·代码(CD)三维基线。</p>
        </div>`;
    }

    function renderRoadmapTab() {
      const st = BUNDLE.state;
      const m = BUNDLE.metrics;
      const focus = st.current_focus || {};
      const nextDir = focus.next_direction || {};
      const stLabels = (BUNDLE.labels || {}).status || {};

      const activeChips = (focus.active_node_ids || []).map(id => `<span class="chip chip-accent chip-click" data-jump-node="${esc(id)}">${esc(id)}</span>`).join(" ") || `<span class="chip chip-neutral">未指定焦点</span>`;
      const scopeFiles = (focus.editing_scope_paths || []).map(p => `<button class="file-link" data-open-file="${esc(p)}">${esc(p)}</button>`).join(" · ") || "无限定文件";

      const immNextHtml = (nextDir.immediate_next || []).length
        ? `<ol style="margin:6px 0 10px 18px;padding:0;font-size:12.8px;">${(nextDir.immediate_next || []).map(x => `<li style="margin-bottom:4px;">${esc(x)}</li>`).join("")}</ol>`
        : `<p style="color:var(--muted);margin:4px 0;">当前未登记下一步指令</p>`;

      const recNextHtml = (m.recommended_next || []).length
        ? (m.recommended_next || []).map(r => `<span class="chip ${r.status === 'active' ? 'chip-warn' : 'chip-neutral'} chip-click" data-jump-node="${esc(r.id)}" style="margin:0 5px 5px 0;">${esc(r.id)} · ${esc(r.title.slice(0, 18))}</span>`).join("")
        : `<span style="color:var(--muted);font-size:12.5px;">全部节点均已实现或无待解锁项</span>`;

      const allRows = [];
      const allScores = Object.assign({}, m.dimensions.product.node_scores, m.dimensions.function.node_scores, m.dimensions.code.node_scores);
      for (const p of (st.product_nodes || [])) {
        allRows.push({ dim: "PRD", id: p.id, title: p.short_title || p.title, status: p.status, locked: p.locked, pct: allScores[p.id] || 0, detail: p.plain_summary || p.user_goal });
      }
      for (const f of (st.function_nodes || [])) {
        allRows.push({ dim: "FN", id: f.id, title: f.short_title || f.title, status: f.status, locked: f.locked, pct: allScores[f.id] || 0, detail: f.plain_summary || f.summary });
      }
      for (const c of (st.code_nodes || [])) {
        allRows.push({ dim: "CD", id: c.id, title: c.short_title || c.title, status: c.status, locked: false, pct: allScores[c.id] || 0, detail: c.plain_summary || (c.owned_paths || []).join(", ") });
      }
      const filtered = allRows.filter(r =>
        (UI_STATE.dimFilter === "ALL" || r.dim === UI_STATE.dimFilter) &&
        (UI_STATE.statusFilter === "ALL" || r.status === UI_STATE.statusFilter)
      );

      return `
        ${renderNodeDetailCard(UI_STATE.selectedNodeId)}
        <div class="split-2">
          <div class="box box-top-accent">
            <h2 class="sec-title">
              <span>当前修改焦点（点击任意节点编号可看白话说明）</span>
              <span class="mono" style="font-size:11px;color:var(--muted);">Owner: ${esc(focus.owner || 'agent')}</span>
            </h2>
            <ul class="kv-list">
              <li><span class="kv-key">正在推进节点</span>${activeChips}</li>
              <li><span class="kv-key">当前改动内容</span>${esc(focus.active_summary || '尚未认领')}</li>
              <li><span class="kv-key">允许修改路径</span>${scopeFiles}</li>
            </ul>
          </div>

          <div class="box ${(m.drifted_nodes || []).length ? 'box-top-err' : 'box-top-ok'}">
            <h2 class="sec-title">
              <span>下一步推进方向（Next Direction）</span>
              ${nextDir.upcoming_milestone_id ? `<span class="chip chip-indigo chip-click" data-jump-node="${esc(nextDir.upcoming_milestone_id)}">${esc(nextDir.upcoming_milestone_id)}</span>` : ""}
            </h2>
            <div style="font-size:12.5px;font-weight:700;color:var(--muted);">既定下一步动作：</div>
            ${immNextHtml}
            <div style="font-size:12.5px;font-weight:700;color:var(--muted);margin-bottom:5px;">拓扑依赖已就绪节点（点击查看详情）：</div>
            <div>${recNextHtml}</div>
          </div>
        </div>

        ${(m.milestones || []).length ? `
        <div class="box">
          <h2 class="sec-title">五阶段研发里程碑路线图（Milestones · MS-*）</h2>
          <div class="table-wrap">
            <table class="bp-table">
              <thead><tr><th class="nowrap">ID</th><th>阶段名称</th><th>白话目标说明</th><th class="nowrap">进度</th><th class="nowrap">状态</th></tr></thead>
              <tbody>
                ${m.milestones.map(ms => `
                  <tr style="cursor:pointer;" data-jump-node="${esc(ms.id)}">
                    <td data-label="ID" class="mono nowrap"><strong>${esc(ms.id)}</strong></td>
                    <td data-label="阶段名称"><strong>${esc(ms.title)}</strong></td>
                    <td data-label="白话目标说明">${esc(ms.goal || "-")}</td>
                    <td data-label="进度" class="mono nowrap">${ms.progress_pct}% (${ms.verified_count}/${ms.node_count} 已验)</td>
                    <td data-label="状态" class="nowrap"><span class="chip ${ms.status === 'completed' ? 'chip-ok' : (ms.status === 'in_progress' ? 'chip-warn' : 'chip-neutral')}">${esc(ms.status)}</span></td>
                  </tr>
                `).join("")}
              </tbody>
            </table>
          </div>
        </div>` : ""}

        <div class="box">
          <h2 class="sec-title">三维全节点白话进度台账（共 ${allRows.length} 个节点 · 点击任意行查看完整契约）</h2>
          <div class="filter-row">
            <span style="font-size:12px;color:var(--muted);font-weight:700;">维度：</span>
            ${["ALL", "PRD", "FN", "CD"].map(d => `<button class="btn ${UI_STATE.dimFilter === d ? 'btn-primary' : ''}" data-dim-filter="${d}">${d === 'ALL' ? '全部' : d}</button>`).join("")}
            <span style="font-size:12px;color:var(--muted);font-weight:700;margin-left:6px;">状态：</span>
            ${[["ALL", "全部"], ["active", "进行中"], ["implemented", "待验真"], ["verified", "已验真"], ["polish", "待优化"], ["planned", "待开发"]].map(([k, lbl]) => `<button class="btn ${UI_STATE.statusFilter === k ? 'btn-primary' : ''}" data-st-filter="${k}">${lbl}</button>`).join("")}
          </div>
          <div class="table-wrap">
            <table class="bp-table">
              <thead><tr><th class="nowrap">维度</th><th class="nowrap">编号</th><th>节点名称</th><th>一句话人话职责</th><th class="nowrap">进度</th><th class="nowrap">状态</th><th class="nowrap">焦点操作</th></tr></thead>
              <tbody>
                ${filtered.length ? filtered.map(r => `
                  <tr style="cursor:pointer;" data-jump-node="${esc(r.id)}">
                    <td data-label="维度" class="nowrap"><span class="chip ${r.dim === 'PRD' ? 'chip-accent' : (r.dim === 'FN' ? 'chip-indigo' : 'chip-neutral')}">${r.dim}</span></td>
                    <td data-label="编号" class="mono nowrap"><strong>${esc(r.id)}</strong> ${r.locked ? '🔒' : ''}</td>
                    <td data-label="节点名称"><strong>${esc(r.title)}</strong></td>
                    <td data-label="一句话人话职责" style="color:var(--muted);">${esc(r.detail)}</td>
                    <td data-label="进度" class="mono nowrap">${r.pct}%</td>
                    <td data-label="状态" class="nowrap"><span class="chip ${statusChipClass(r.status)}">${esc(stLabels[r.status] || r.status)}</span></td>
                    <td data-label="焦点操作" class="nowrap">${focusActionHtml(r.id)}</td>
                  </tr>
                `).join("") : `<tr><td colspan="7" style="color:var(--muted);">当前筛选条件下无匹配节点</td></tr>`}
              </tbody>
            </table>
          </div>
        </div>
      `;
    }

    function renderTreeNode(node, depth) {
      const kids = node.children || [];
      const isContainer = node.kind === "root" || node.kind === "wing";
      const collapsed = Boolean(UI_STATE.treeCollapsed[node.id]);
      const toggle = kids.length
        ? `<button class="tree-toggle" type="button" data-toggle-branch="${esc(node.id)}" aria-expanded="${collapsed ? "false" : "true"}">${collapsed ? "[+]" : "[-]"}</button>`
        : `<span class="tree-toggle" style="visibility:hidden;" aria-hidden="true">[+]</span>`;
      const selected = (!isContainer && UI_STATE.selectedNodeId === node.id) ? " selected" : "";
      const hit = node.delta_impacted ? " delta-hit" : "";
      const leafAttrs = isContainer ? "" : ` data-jump-node="${esc(node.id)}"`;
      const kindCls = isContainer ? ("tree-container " + (node.kind === "wing" ? "tree-wing" : "")) : "tree-leaf";
      const badges = isContainer ? "" :
        ` <span class="chip ${statusChipClass(node.status)}">${esc(node.status || "planned")}</span>` +
        (node.locked ? ' <span class="chip chip-neutral">🔒</span>' : "") +
        (node.annotations_count ? ` <span class="chip chip-warn">ANN ${node.annotations_count}</span>` : "") +
        (node.anchor_status && node.anchor_status !== "OK" ? ' <span class="chip chip-err">⚠️ 失步</span>' : "");
      let html = `<div class="tree-node ${kindCls}${selected}${hit}" style="padding-left:${Math.min(depth, 8) * 10 + 4}px;"${leafAttrs}>${toggle}<span class="mono" style="font-size:11.5px;color:var(--muted);">${esc(node.id || "")}</span> <span>${esc(node.label || "")}</span>${badges}</div>`;
      if (kids.length && !collapsed) {
        html += `<div class="tree-children">${kids.map(function (k) { return renderTreeNode(k, depth + 1); }).join("")}</div>`;
      }
      return html;
    }

    function renderTreeOutline() {
      const tree = (BUNDLE.interactive_graph || {}).mindmap_tree;
      if (!tree) {
        return `<div class="box"><p style="color:var(--muted);margin:0;">当前数据包缺少 <code>interactive_graph.mindmap_tree</code>，无法渲染树形大纲。</p></div>`;
      }
      return `<div class="tree-view" id="tree-view">${renderTreeNode(tree, 0)}</div>`;
    }

    function renderArchitectureTab() {
      const kind = UI_STATE.diagramKind;
      const svgRaw = (BUNDLE.svgs || {})[kind === "delta" ? "flowchart" : kind] || "";
      const sessions = BUNDLE.sessions || [];
      const sesDiff = computeSessionRangeDiff(UI_STATE.sesFrom, UI_STATE.sesTo);
      const st = BUNDLE.state || {};
      const livePayload = BUNDLE.live_sessions || {};
      const liveRows = livePayload.sessions || [];
      let liveCurrent = liveRows.find(function (s) { return String(s.session_id) === String(UI_STATE.liveSessionId || ""); });
      if (!liveCurrent) liveCurrent = liveRows[0] || null;
      if (liveCurrent && String(liveCurrent.session_id) !== String(UI_STATE.liveSessionId || "")) UI_STATE.liveSessionId = String(liveCurrent.session_id || "");
      const liveMatrix = (liveCurrent && liveCurrent.module_matrix) || {};
      const liveScope = UI_STATE.liveSessionScope === "session" ? "session" : "last";
      const liveHitState = function (state) { return liveScope === "session" ? state !== "untouched" : (state === "last_turn" || state === "running"); };
      const liveNodeRows = []
        .concat((liveMatrix.modules || []).filter(function (m) { return liveHitState(m.state); })
          .map(function (m) { return { id: m.id, label: m.short_name || m.id, state: m.state, count: m.last_file_count || 0 }; }))
        .concat((liveMatrix.fn_nodes || []).filter(function (n) { return liveHitState(n.state); })
          .map(function (n) { return { id: n.id, label: n.short_name || n.id, state: n.state, count: 0 }; }))
        .concat((liveMatrix.prd_nodes || []).filter(function (n) { return liveHitState(n.state); })
          .map(function (n) { return { id: n.id, label: n.short_name || n.id, state: n.state, count: 0 }; }));
      const liveOptions = liveRows.map(function (s) {
        const mm = s.module_matrix || {};
        return `<option value="${esc(s.session_id)}" ${String(s.session_id) === String(UI_STATE.liveSessionId) ? "selected" : ""}>${esc(s.short_id || s.session_id)} · ${esc(s.title || "")}（上一轮 ${Number(mm.last_turn_module_count || 0)} 模块）</option>`;
      }).join("");
      const liveSpotlightHtml = kind === "tree" ? "" : `
        <div class="live-spotlight-bar" style="display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin:8px 0;padding:7px 8px;border:1px dashed var(--line);border-radius:8px;">
          <strong style="font-size:12.4px;">🔥 本 Session 上一轮聚光灯：</strong>
          <select class="sel" id="live-session-select" ${liveRows.length ? "" : "disabled"}>${liveOptions || '<option value="">（暂无会话台账）</option>'}</select>
          <button class="btn ${UI_STATE.liveSessionSpotlight ? "btn-primary" : ""}" id="btn-live-session-spotlight">🔥 本 Session 上一轮</button>
          <span style="display:inline-flex;gap:4px;">
            <button class="btn ${liveScope === "last" ? "btn-primary" : ""}" data-live-scope="last">上一轮</button>
            <button class="btn ${liveScope === "session" ? "btn-primary" : ""}" data-live-scope="session">本会话</button>
          </span>
          <span class="live-pills" style="display:flex;flex-wrap:wrap;gap:4px;">
            ${liveNodeRows.length ? liveNodeRows.map(function (n) { return `<span class="chip ${n.state === "running" ? "chip-warn" : "chip-accent"} chip-click" data-live-node="${esc(n.id)}">${esc(n.id)} ${esc(n.label)}${n.count ? " +" + n.count + "f" : ""}</span>`; }).join(" ") : '<span class="chip chip-neutral">当前会话暂无上一轮改动</span>'}
          </span>
        </div>`;

      const hasRange = sessions.length >= 2;
      const fromOptions = hasRange ? sessions.slice(0, sessions.length - 1) : sessions.slice(0, 1);
      const toOptions = hasRange ? sessions.slice(1) : sessions.slice(-1);
      const sessionControlsHtml = (kind === "delta") ? `
        <div class="session-bar">
          <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;justify-content:space-between;margin-bottom:6px;">
            <div style="display:flex;flex-wrap:wrap;gap:6px;align-items:center;">
              <strong>🕒 选择对比的 Session 轮次区间：</strong>
              <select class="sel" id="arch-ses-from" ${hasRange ? "" : "disabled"}>
                ${fromOptions.map(s => `<option value="${esc(s.id)}" ${s.id === sesDiff.sFrom.id ? 'selected' : ''}>起点: ${esc(s.label || s.id)}</option>`).join("") || '<option value="">（暂无快照）</option>'}
              </select>
              <span class="mono">→</span>
              <select class="sel" id="arch-ses-to" ${hasRange ? "" : "disabled"}>
                ${toOptions.map(s => `<option value="${esc(s.id)}" ${s.id === sesDiff.sTo.id ? 'selected' : ''}>终点: ${esc(s.label || s.id)}</option>`).join("") || '<option value="">（暂无快照）</option>'}
              </select>
            </div>
            <div style="display:flex;flex-wrap:wrap;gap:5px;">
              ${hasRange ? `<button class="btn" data-ses-preset="${esc(sessions[sessions.length - 2].id)},${esc(sessions[sessions.length - 1].id)}">仅看最近一轮</button>` : ""}
              ${sessions.length >= 3 ? `<button class="btn" data-ses-preset="${esc(sessions[sessions.length - 3].id)},${esc(sessions[sessions.length - 1].id)}">看最近两轮</button>` : ""}
              ${hasRange ? `<button class="btn" data-ses-preset="${esc(sessions[0].id)},${esc(sessions[sessions.length - 1].id)}">从立项空仓至今全量</button>` : ""}
            </div>
          </div>
          ${hasRange ? `
          <div style="font-size:12.2px;color:var(--ink);">
            <strong>区间追溯结论：</strong>从 <span class="mono">${esc(sesDiff.sFrom.short_label || sesDiff.sFrom.id)}</span> 到 <span class="mono">${esc(sesDiff.sTo.short_label || sesDiff.sTo.id)}</span>（共跨越 <strong>${sesDiff.spannedSessions.length}</strong> 轮对话），
            综合进度由 <strong>${fmtPct(sesDiff.sFrom.overall_pct)} → ${fmtPct(sesDiff.sTo.overall_pct)}</strong>${sesDiff.pctDelta === null ? "" : `（<span style="color:var(--ok);font-weight:700;">${sesDiff.pctDelta >= 0 ? '+' : ''}${sesDiff.pctDelta}%</span>）`}；
            涉及 <strong>新增 ${sesDiff.addedCount} 个 / 修改 ${sesDiff.modCount} 个 / 清理 ${sesDiff.delCount} 个</strong>文件，
            底层触及代码模块 <span class="mono">${esc(Array.from(sesDiff.impactedCds).join(", ") || "无")}</span> →
            向上传导功能 <span class="mono">${esc(Array.from(sesDiff.impactedFns).join(", ") || "无")}</span> →
            影响产品动线 <span class="mono">${esc(Array.from(sesDiff.impactedPrds).join(", ") || "无")}</span>。
            ${sesDiff.hasHits
              ? `<span style="color:var(--accent);font-weight:600;">（下方架构图已按此 Session 区间实时染色，点击任一高亮卡片可看具体改动文件！）</span>`
              : `<span style="color:var(--muted);font-weight:600;">（该区间内暂无文件变动，架构图保持正常配色，不做整图置灰。）</span>`}
          </div>` : `
          <div style="font-size:12.2px;color:var(--muted);">
            当前仅有 <strong>${sessions.length}</strong> 个 Session 快照（立项起点 / 当前工作区），暂无可对比的历史区间；随改动审计 (CHG-*) 或 Git 提交积累后将自动出现多轮追溯。
          </div>`}
        </div>
      ` : "";

      return `
        <div class="box box-top-accent">
          <h2 class="sec-title">
            <span>📖 一分钟看懂全图：这套架构在管什么？</span>
            <span class="chip chip-accent">共 ${(st.product_nodes || []).length} 产品场景 · ${(st.function_nodes || []).length} 功能引擎 · ${(st.code_nodes || []).length} 代码模块</span>
          </h2>
          <div style="font-size:12.8px;color:var(--ink);">
            整张图把项目从上到下分成<strong>严丝合缝咬合的三层</strong>：
            <strong>① 顶层 L1（产品动线 PRD）</strong>写清楚用户在哪点什么、系统必须怎么回；
            <strong>② 中层 L2（功能·工作流·提示词 FN/WF/PRM）</strong>写清楚为了支撑上面的用户体验，后台需要哪几个业务引擎、哪几套状态流转和系统提示词；
            <strong>③ 底层 L3（代码模块 CD）</strong>写清楚每个功能落到哪几个真实源码文件里实现，以及谁不准反向引用谁。
            <strong style="color:var(--accent);">看不懂任何一个框，直接鼠标左键点它，下方就会弹出大白话完整解读！</strong>
          </div>
        </div>

        <div class="box">
          <div class="svg-toolbar">
            <div style="display:flex;flex-wrap:wrap;gap:6px;">
              <button class="btn ${kind === 'flowchart' ? 'btn-primary' : ''}" data-diag="flowchart">1. 三维分层架构流程图</button>
              <button class="btn ${kind === 'mindmap' ? 'btn-primary' : ''}" data-diag="mindmap">2. 全景四翼思维导图</button>
              <button class="btn ${kind === 'delta' ? 'btn-primary' : ''}" data-diag="delta">3. Session 改动冲击追溯图</button>
              <button class="btn ${kind === 'tree' ? 'btn-primary' : ''}" data-diag="tree">4. 树形大纲（可折叠）</button>
            </div>
            <div style="display:flex;flex-wrap:wrap;gap:5px;align-items:center;">
              <button class="btn" id="btn-zoom-fit">适应窗口</button>
              <button class="btn" id="btn-zoom-100">1:1 (100%)</button>
              <button class="btn" id="btn-zoom-out">缩小 −</button>
              <span class="chip chip-neutral mono" id="zoom-readout">${Math.round(UI_STATE.zoom * 100)}%</span>
              <button class="btn" id="btn-zoom-in">放大 +</button>
              <button class="btn ${UI_STATE.spotlightMode ? 'btn-primary' : ''}" id="btn-spotlight-toggle" title="对当前审核改动波及的节点打聚光灯，其余节点置灰">🔦 审核聚光灯${UI_STATE.spotlightMode ? '（已开启）' : ''}</button>
              <button class="btn" data-dl-svg="${kind}">导出 SVG</button>
              <button class="btn" data-dl-mermaid="${kind}">导出 Mermaid (.mmd)</button>
            </div>
          </div>

          ${sessionControlsHtml}
          ${liveSpotlightHtml}

          ${kind === "tree" ? `
          <div class="canvas-hint">
            <span>🌲 <strong>树形大纲模式：</strong>点击 <code>[-]</code> / <code>[+]</code> 折叠或展开分支；点击业务节点查看完整白话说明。本视图与 SVG 画布完全解耦，滚轮与拖拽不会触发缩放平移。</span>
            ${UI_STATE.selectedNodeId ? `<span class="chip chip-accent">当前已选中: ${esc(UI_STATE.selectedNodeId)}</span>` : `<span>当前未选中节点</span>`}
          </div>
          ${renderTreeOutline()}
          ` : `
          <div class="canvas-hint">
            <span>🖱️ <strong>画布操作：</strong>鼠标滚轮在光标处无级缩放 ｜ 按住左键拖动自由平移 ｜ <strong>单击图上任意卡片查看完整白话说明</strong></span>
            ${UI_STATE.selectedNodeId ? `<span class="chip chip-accent">当前已选中: ${esc(UI_STATE.selectedNodeId)}</span>` : `<span>当前未选中节点（点击图上卡片试试）</span>`}
          </div>

          <div class="svg-viewport" id="svg-viewport">
            <div class="svg-stage-inner" id="svg-stage-inner">${svgRaw}</div>
          </div>
          `}
        </div>

        ${renderNodeDetailCard(UI_STATE.selectedNodeId) || `
          <div class="box" style="border-style:dashed;">
            <div style="font-size:12.8px;color:var(--muted);">
              👆 <strong>节点详情预览区：</strong>点击上方流程图或思维导图中的任意一个节点框（如 <code>PRD-001</code>、<code>FN-002</code>、<code>CD-006</code>），这里会立刻展开它的完整标题、白话职责、设计初衷、业务步序及关联代码文件。
            </div>
          </div>
        `}

      `;
    }

"""
