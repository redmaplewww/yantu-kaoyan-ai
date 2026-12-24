"""Pure Version 3 online-hub adapter JS (string only; imports nothing, so CD-005 never imports CD-010).

The adapter is mounted inside the Workbench IIFE (``render_workbench_html(..., extra_js=...)``)
so it can reuse ``BUNDLE`` / ``UI_STATE`` / ``renderApp`` / ``applyBundle`` directly while the
workbench modules stay completely ignorant of ``web_hub*.py``.

Three host modes are detected strictly:
  * ``hub``     -> online 127.0.0.1:18920 (multi-project switch, SSE, four CSRF write-backs)
  * ``mcp``     -> embedded in an MCP host iframe (read-only HTTP writes; SEP-1865 refresh stays)
  * ``offline`` -> static ``.anchorline/WORKBENCH.html`` snapshot (all writes disabled with a hint)
"""

from __future__ import annotations

HUB_LIVE_ADAPTER_JS = r"""
    /* ======================================================================
       AnchorLine Version 3 Live Hub Adapter (pure IIFE bridge, zero imports)
       ====================================================================== */
    (function () {
      "use strict";

      function readHubConfig() {
        const el = document.getElementById("anchorline-hub-config");
        if (!el) return null;
        try {
          const parsed = JSON.parse(el.textContent || "{}");
          return (parsed && parsed.mode === "hub") ? parsed : null;
        } catch (_) {
          return null;
        }
      }

      const HUB_CONFIG = readHubConfig();
      const CSRF_META = document.querySelector('meta[name="al-csrf"]');
      const HOST_MODE = HUB_CONFIG ? "hub" : (IN_IFRAME ? "mcp" : "offline");
      const READONLY_HINT = "当前为离线静态快照，请通过 http://127.0.0.1:18920 打开在线工作台执行写回";
      const MCP_READONLY_HINT = "当前为 MCP 宿主内嵌只读视图；如需定锁/焦点/审批/批注写回，请打开 http://127.0.0.1:18920";

      const HUB = {
        projects: (HUB_CONFIG && Array.isArray(HUB_CONFIG.projects)) ? HUB_CONFIG.projects : [],
        initialProjectId: (HUB_CONFIG && HUB_CONFIG.initial_project_id) ? String(HUB_CONFIG.initial_project_id) : "",
        currentProject: "",
        reqSeq: 0,
        loading: false,
        instanceId: "",
        sse: null,
        sseState: "connecting",
        pendingReload: false,
        lastError: null
      };

      function csrfToken() {
        return CSRF_META ? String(CSRF_META.getAttribute("content") || "") : "";
      }

      function isHub() {
        return HOST_MODE === "hub";
      }

      function projectName(pid) {
        const hit = HUB.projects.find(function (p) { return String(p.project_id) === String(pid); });
        return hit ? String(hit.project_name || hit.project_id || pid) : String(pid || "");
      }

      function hubBarInnerHtml() {
        const current = String(HUB.currentProject || HUB.initialProjectId || "");
        const options = HUB.projects.map(function (p) {
          const pid = String(p.project_id || "");
          return '<option value="' + esc(pid) + '"' + (pid === current ? " selected" : "") + ">" +
            esc(p.project_name || pid) + "</option>";
        }).join("");
        return '' +
          '<div class="hub-bar-left">' +
            '<span class="chip chip-accent">AnchorLine 三视角基线工作台</span>' +
            '<select id="project-select" class="sel" aria-label="切换项目">' +
              (options || '<option value="">（无已注册项目）</option>') +
            "</select>" +
            '<span class="badge" id="hub-lock-badge">加载中</span>' +
            '<button class="btn" type="button" id="lock-btn" hidden>🔒 定锁基线</button>' +
          "</div>" +
          '<div class="hub-bar-right">' +
            '<button class="btn" type="button" id="amend-jump" title="直达待审受控变更单审批台">🔔 待审 <span class="mono" id="pending-count">0</span></button>' +
            '<span class="chip chip-neutral mono" id="sse-status" data-state="connecting">○ 重连中</span>' +
          "</div>";
      }

      function setSseState(state) {
        HUB.sseState = state;
        const el = document.getElementById("sse-status");
        if (!el) return;
        el.setAttribute("data-state", state);
        el.textContent = state === "connected" ? "● 已连接" : "○ 重连中";
      }

      function updateHubChrome() {
        const meta = (BUNDLE && BUNDLE.state && BUNDLE.state.meta) || {};
        const lock = meta.baseline_lock || {};
        const lockBadge = document.getElementById("hub-lock-badge");
        if (lockBadge) {
          if (!BUNDLE || !BUNDLE.initialized) {
            lockBadge.textContent = "未加载";
            lockBadge.className = "badge";
          } else {
            lockBadge.textContent = lock.locked ? ("🔒 LOCKED " + (meta.baseline_version || "v1.0")) : "📝 DRAFT";
            lockBadge.className = "badge " + (lock.locked ? "locked" : "draft");
          }
        }
        const lockBtn = document.getElementById("lock-btn");
        if (lockBtn) lockBtn.hidden = Boolean(lock.locked) || !BUNDLE || !BUNDLE.initialized;
        const pending = ((BUNDLE && BUNDLE.state && BUNDLE.state.pending_amendments) || [])
          .filter(function (p) { return p && p.status === "pending"; });
        const pendingEl = document.getElementById("pending-count");
        if (pendingEl) pendingEl.textContent = String(pending.length);
        const amendBtn = document.getElementById("amend-jump");
        if (amendBtn) amendBtn.className = "btn" + (pending.length ? " btn-primary" : "");
        const select = document.getElementById("project-select");
        if (select) select.value = String(HUB.currentProject || "");
        setSseState(HUB.sseState);
      }

      function bindHubChrome() {
        const select = document.getElementById("project-select");
        if (select) {
          select.onchange = function (ev) { selectProject(ev.target.value); };
        }
        const lockBtn = document.getElementById("lock-btn");
        if (lockBtn) lockBtn.onclick = function () { lockBaseline(); };
        const amendBtn = document.getElementById("amend-jump");
        if (amendBtn) amendBtn.onclick = function () {
          UI_STATE.activeTab = "docs";
          renderApp();
          setTimeout(function () {
            const card = document.querySelector(".pamd-card");
            if (card) card.scrollIntoView({ behavior: "smooth", block: "center" });
          }, 60);
        };
        const reloadBtn = document.getElementById("hub-reload");
        if (reloadBtn) reloadBtn.onclick = function () { boot(); };
      }

      function decorateHubChrome() {
        const rootEl = document.getElementById("app-root");
        if (!rootEl) return;
        if (!rootEl.querySelector(".hub-bar")) {
          const bar = document.createElement("div");
          bar.className = "hub-bar";
          bar.innerHTML = hubBarInnerHtml();
          rootEl.insertBefore(bar, rootEl.firstChild);
        }
        bindHubChrome();
        updateHubChrome();
      }

      function markReadonlyHost() {
        const rootEl = document.getElementById("app-root");
        if (!rootEl) return;
        if (rootEl.querySelector(".readonly-hint")) return;
        const hint = document.createElement("div");
        hint.className = "readonly-hint";
        hint.textContent = HOST_MODE === "offline" ? READONLY_HINT : MCP_READONLY_HINT;
        rootEl.insertBefore(hint, rootEl.firstChild);
      }

      function renderHubGate(kind, headline, detail) {
        const rootEl = document.getElementById("app-root");
        if (!rootEl) return;
        rootEl.innerHTML =
          '<div class="hub-bar">' + hubBarInnerHtml() + "</div>" +
          '<main><div class="box hub-empty ' + esc(kind) + '" role="alert">' +
            "<h2>" + esc(headline) + "</h2>" +
            "<p>" + esc(detail || "") + "</p>" +
            '<button class="btn btn-primary" type="button" id="hub-reload">重新加载</button>' +
          "</div></main>";
        bindHubChrome();
        updateHubChrome();
      }

      /* ------------------------- host-mode render shell ------------------------- */
      const baseRenderApp = renderApp;
      renderApp = function () {
        if (!isHub()) {
          baseRenderApp();
          markReadonlyHost();
          return;
        }
        if (!BUNDLE || BUNDLE.initialized !== true) {
          if (HUB.lastError) {
            renderHubGate(HUB.lastError.kind || "error", HUB.lastError.headline, HUB.lastError.detail);
          } else {
            renderHubGate("loading", "正在加载项目实时基线…", "正在从 127.0.0.1 在线总台读取多项目数据，请稍候。");
          }
          return;
        }
        baseRenderApp();
        decorateHubChrome();
      };

      /* ------------------------------ fetch / SSE ------------------------------ */
      function loadProjectBundle(pid) {
        return fetch("/api/projects/" + encodeURIComponent(pid) + "/bundle", {
          headers: { "Accept": "application/json" },
          cache: "no-store"
        }).then(function (resp) {
          return resp.text().then(function (text) {
            let data = {};
            try { data = text ? JSON.parse(text) : {}; } catch (_) { data = { ok: false, error: text || ("HTTP " + resp.status) }; }
            if (!resp.ok || data.ok === false) {
              const err = new Error(data.error || ("HTTP " + resp.status));
              err.status = resp.status;
              err.payload = data;
              throw err;
            }
            return data;
          });
        });
      }

      function describeLoadError(pid, err) {
        const status = err && err.status ? err.status : 0;
        if (status === 404) {
          return {
            kind: "not-found",
            headline: "未找到项目 " + pid,
            detail: "该项目可能已被移出本机注册表，或基线目录已被删除。请从顶栏选择其他项目，或刷新项目列表后重试。"
          };
        }
        if (status === 422) {
          return {
            kind: "broken",
            headline: "项目基线损坏（HTTP 422）：" + pid,
            detail: ((err && err.message) || "基线校验失败") + "。防止串台已强制清空内存数据，请先修复 .anchorline/baseline.json。"
          };
        }
        return {
          kind: "error",
          headline: "项目加载失败：" + pid,
          detail: "无法读取该项目实时基线：" + ((err && err.message) || "未知错误") + "。已清空内存数据，绝不回退展示其他项目内容。"
        };
      }

      function applyHubUrl(pid, name) {
        let qs = "?project=" + encodeURIComponent(pid);
        if (UI_STATE.liveSessionSpotlight) {
          if (UI_STATE.liveSessionId) qs += "&session=" + encodeURIComponent(UI_STATE.liveSessionId);
          qs += "&view=last_turn";
        }
        try {
          history.replaceState({}, "", qs);
        } catch (_) { /* history API unavailable in some embedded hosts */ }
        try {
          document.title = (name || projectName(pid) || pid) + " · AnchorLine 三视角在线工作台";
        } catch (_) { /* ignore */ }
      }

      function selectProject(projectId) {
        if (!isHub()) {
          showToast(READONLY_HINT);
          return Promise.resolve(null);
        }
        const pid = String(projectId || "").trim();
        if (!pid) return Promise.resolve(null);
        const seq = ++HUB.reqSeq;
        HUB.loading = true;
        HUB.lastError = null;
        HUB.currentProject = pid;
        // Anti-bleed: never keep the previous project's data visible while the next one loads.
        BUNDLE = { initialized: false, _hub_loading: true, project_root: "", generated_at: "" };
        closeSSE();
        renderApp();
        return loadProjectBundle(pid).then(function (payload) {
          if (seq !== HUB.reqSeq) return null;
          const bundle = payload && payload.bundle ? payload.bundle : payload;
          if (!bundle || bundle.initialized === false) {
            HUB.loading = false;
            HUB.lastError = {
              kind: "uninit",
              headline: "项目尚未初始化基线：" + pid,
              detail: "该项目缺少可用的 .anchorline/baseline.json，请先初始化并定锁最高基线。"
            };
            BUNDLE = null;
            renderApp();
            return null;
          }
          HUB.loading = false;
          HUB.lastError = null;
          HUB.currentProject = pid;
          applyBundle(bundle);
          const meta = (bundle.state && bundle.state.meta) || {};
          applyHubUrl(pid, meta.project_name || payload.project_name || "");
          connectSSE(pid);
          return bundle;
        }).catch(function (err) {
          if (seq !== HUB.reqSeq) return null;
          HUB.loading = false;
          // Force-clear in-memory data: never silently show the first project instead.
          BUNDLE = null;
          closeSSE();
          HUB.lastError = describeLoadError(pid, err);
          renderApp();
          return null;
        });
      }

      function syncSessionRange(bundle) {
        // SSE hot reload may add/remove sessions; keep the range selects pointing at real rows.
        const sessions = (bundle && bundle.sessions) || [];
        if (!sessions.length) return;
        const ids = sessions.map(function (s) { return String(s.id); });
        if (ids.indexOf(String(UI_STATE.sesTo || "")) < 0) {
          const pair = defaultSessionPair();
          UI_STATE.sesFrom = pair.from;
          UI_STATE.sesTo = pair.to;
        } else if (ids.indexOf(String(UI_STATE.sesFrom || "")) < 0) {
          UI_STATE.sesFrom = ids[0];
        }
      }

      function reloadBundle() {
        if (!isHub() || !HUB.currentProject) return Promise.resolve(null);
        const pid = HUB.currentProject;
        const seq = HUB.reqSeq;
        return loadProjectBundle(pid).then(function (payload) {
          if (pid !== HUB.currentProject || seq !== HUB.reqSeq) return null;
          const bundle = payload && payload.bundle ? payload.bundle : payload;
          if (!bundle || bundle.initialized === false) return null;
          syncSessionRange(bundle);
          applyBundle(bundle);
          return bundle;
        }).catch(function (err) {
          if (pid !== HUB.currentProject || seq !== HUB.reqSeq) return null;
          if (err && (err.status === 404 || err.status === 422)) {
            BUNDLE = null;
            closeSSE();
            HUB.lastError = describeLoadError(pid, err);
            renderApp();
          } else {
            showToast("实时刷新失败：" + ((err && err.message) || "未知错误"));
          }
          return null;
        });
      }

      function updateProjectSelect() {
        const select = document.getElementById("project-select");
        if (!select) return;
        select.innerHTML = HUB.projects.map(function (p) {
          const pid = String(p.project_id || "");
          return '<option value="' + esc(pid) + '">' + esc(p.project_name || pid) + "</option>";
        }).join("") || '<option value="">（无已注册项目）</option>';
        select.value = String(HUB.currentProject || "");
      }

      function closeSSE() {
        if (HUB.sse) {
          try { HUB.sse.close(); } catch (_) { /* ignore */ }
          HUB.sse = null;
        }
      }

      function isCanvasDragging() {
        return UI_STATE.dragging === true || Boolean(document.querySelector("#svg-viewport.dragging"));
      }

      let hubReloadTimer = null;

      function scheduleBundleReload() {
        clearTimeout(hubReloadTimer);
        hubReloadTimer = setTimeout(function () {
          if (isCanvasDragging()) {
            HUB.pendingReload = true;
            window.addEventListener("pointerup", flushPendingReload, { once: true });
            return;
          }
          reloadBundle();
        }, 120);
      }

      function flushPendingReload() {
        if (!HUB.pendingReload) return;
        HUB.pendingReload = false;
        if (isCanvasDragging()) {
          window.addEventListener("pointerup", flushPendingReload, { once: true });
          return;
        }
        reloadBundle();
      }

      function connectSSE(pid) {
        closeSSE();
        if (!window.EventSource || !pid) {
          setSseState("retry");
          return;
        }
        const es = new EventSource("/api/events?project=" + encodeURIComponent(pid));
        HUB.sse = es;
        setSseState("connecting");
        es.addEventListener("connected", function (ev) {
          let data = {};
          try { data = JSON.parse(ev.data || "{}"); } catch (_) { data = {}; }
          if (HUB.instanceId && data.instance_id && data.instance_id !== HUB.instanceId) {
            // Backend was restarted/upgraded: reload so the new bundle/csrf contract is used.
            window.location.reload();
            return;
          }
          if (data.instance_id) HUB.instanceId = String(data.instance_id);
          setSseState("connected");
        });
        es.addEventListener("projects_updated", function (ev) {
          let data = {};
          try { data = JSON.parse(ev.data || "{}"); } catch (_) { data = {}; }
          if (Array.isArray(data.projects)) {
            HUB.projects = data.projects;
            updateProjectSelect();
          }
        });
        es.addEventListener("bundle_updated", function (ev) {
          let data = {};
          try { data = JSON.parse(ev.data || "{}"); } catch (_) { data = {}; }
          if (data.project_id && String(data.project_id) !== String(HUB.currentProject)) return;
          scheduleBundleReload();
        });
        es.onerror = function () {
          // EventSource auto-reconnects; only the capsule state changes.
          setSseState("retry");
        };
      }

      /* --------------------------- CSRF write-backs --------------------------- */
      function hubPost(path, payload) {
        if (!isHub()) {
          showToast(HOST_MODE === "offline" ? READONLY_HINT : MCP_READONLY_HINT);
          return Promise.reject(new Error("readonly-host"));
        }
        return fetch(path, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-AnchorLine-Token": csrfToken()
          },
          body: JSON.stringify(payload || {}),
          cache: "no-store"
        }).then(function (resp) {
          return resp.text().then(function (text) {
            let data = {};
            try { data = text ? JSON.parse(text) : {}; } catch (_) { data = { ok: false, error: text || ("HTTP " + resp.status) }; }
            if (!resp.ok || data.ok === false) {
              const err = new Error(data.error || ("HTTP " + resp.status));
              err.status = resp.status;
              err.payload = data;
              throw err;
            }
            return data;
          });
        }).then(function (data) {
          if (data && data.rendered === false) {
            showToast("写回成功但视图重绘失败：" + (data.render_error || "未知渲染错误") + "，请刷新页面确认最新状态");
          }
          return data;
        }).catch(function (err) {
          if (err && err.status === 403) {
            showToast("CSRF 校验失败（Web Hub 可能已重启或升级），请刷新页面获取新 CSRF Token 后重试");
          } else {
            showToast("写回失败：" + ((err && err.message) || "未知错误"));
          }
          throw err;
        });
      }

      function lockBaseline(version) {
        if (!isHub() || !HUB.currentProject) {
          showToast(isHub() ? "请先选择一个已初始化项目" : (HOST_MODE === "offline" ? READONLY_HINT : MCP_READONLY_HINT));
          return Promise.resolve(null);
        }
        const meta = (BUNDLE && BUNDLE.state && BUNDLE.state.meta) || {};
        const targetVersion = String(version || meta.baseline_version || "v1.0");
        const ok = window.confirm("确认定锁最高基线 " + targetVersion + "？定锁后必须走受控变更单审批。");
        if (!ok) return Promise.resolve(null);
        return hubPost("/api/projects/" + encodeURIComponent(HUB.currentProject) + "/lock", {
          locked_by: "user-web-hub",
          baseline_version: targetVersion
        }).then(function () {
          showToast("最高基线已定锁：" + targetVersion);
          return reloadBundle();
        });
      }

      function setFocus(nodeIds, opts) {
        if (!isHub() || !HUB.currentProject) {
          showToast(isHub() ? "请先选择一个已初始化项目" : (HOST_MODE === "offline" ? READONLY_HINT : MCP_READONLY_HINT));
          return Promise.resolve(null);
        }
        const ids = (Array.isArray(nodeIds) ? nodeIds : [nodeIds]).map(function (x) { return String(x || "").trim(); }).filter(Boolean);
        if (!ids.length) return Promise.resolve(null);
        const options = opts || {};
        const payload = { active_node_ids: ids, mode: options.mode || "replace" };
        if (options.summary) payload.active_summary = String(options.summary);
        if (Array.isArray(options.editingScopePaths)) payload.editing_scope_paths = options.editingScopePaths;
        return hubPost("/api/projects/" + encodeURIComponent(HUB.currentProject) + "/focus", payload).then(function (res) {
          showToast("当前焦点已更新");
          return reloadBundle().then(function () { return res; });
        });
      }

      function decideAmendment(pamdId, action, commentText) {
        if (!isHub() || !HUB.currentProject) {
          showToast(isHub() ? "请先选择一个已初始化项目" : (HOST_MODE === "offline" ? READONLY_HINT : MCP_READONLY_HINT));
          return Promise.resolve(null);
        }
        const id = String(pamdId || "").trim();
        const act = String(action || "").trim();
        const comment = String(commentText || "").trim();
        if (!id || (act !== "approve" && act !== "reject")) return Promise.resolve(null);
        if (act === "reject" && !comment) {
          showToast("驳回重做前必须填写审批意见");
          return Promise.resolve(null);
        }
        return hubPost(
          "/api/projects/" + encodeURIComponent(HUB.currentProject) + "/amendments/" + encodeURIComponent(id) + "/decide",
          { action: act, comment: comment, decided_by: "user-web-hub" }
        ).then(function (res) {
          showToast(act === "approve" ? "已批准升版定锁" : "已驳回重做");
          return reloadBundle().then(function () { return res; });
        });
      }

      function submitAnnotation(payload) {
        if (!isHub() || !HUB.currentProject) {
          showToast(isHub() ? "请先选择一个已初始化项目" : (HOST_MODE === "offline" ? READONLY_HINT : MCP_READONLY_HINT));
          return Promise.resolve(null);
        }
        const body = payload || {};
        const content = String(body.content || "").trim();
        if (!content) {
          showToast("批注内容不能为空");
          return Promise.resolve(null);
        }
        return hubPost("/api/projects/" + encodeURIComponent(HUB.currentProject) + "/annotations", {
          target_id: String(body.target_id || "GLOBAL"),
          content: content,
          severity: String(body.severity || "must_obey"),
          author: String(body.author || "owner")
        }).then(function (res) {
          showToast("人工批注已提交");
          return reloadBundle().then(function () { return res; });
        });
      }

      function toggleAnnotation(annotationId, active) {
        if (!isHub() || !HUB.currentProject) return Promise.resolve(null);
        const id = String(annotationId || "").trim();
        if (!id) return Promise.resolve(null);
        return hubPost("/api/projects/" + encodeURIComponent(HUB.currentProject) + "/annotations", {
          annotation_id: id,
          active: Boolean(active)
        }).then(function (res) {
          showToast(active ? "批注已恢复启用" : "批注已归档");
          return reloadBundle().then(function () { return res; });
        });
      }

      /* ------------------------- same-origin source/diff ------------------------- */
      function hubGetJson(path) {
        return fetch(path, {
          method: "GET",
          headers: { "X-AnchorLine-Token": csrfToken() },
          cache: "no-store"
        }).then(function (res) {
          return res.json().catch(function () { return {}; }).then(function (data) {
            if (!res.ok || (data && data.ok === false)) {
              const err = new Error((data && data.error) || ("HTTP " + res.status));
              err.status = res.status;
              throw err;
            }
            return data;
          });
        });
      }

      function fetchSource(relPath, line) {
        if (!isHub() || !HUB.currentProject) {
          return Promise.reject(new Error("source preview requires the online hub"));
        }
        const path = String(relPath || "");
        const lineNo = Math.max(1, parseInt(line || 1, 10) || 1);
        return hubGetJson(
          "/api/projects/" + encodeURIComponent(HUB.currentProject) + "/source?path=" +
          encodeURIComponent(path) + "&line=" + lineNo
        );
      }

      function fetchDiff(relPath) {
        if (!isHub() || !HUB.currentProject) {
          return Promise.reject(new Error("diff preview requires the online hub"));
        }
        const path = String(relPath || "");
        return hubGetJson(
          "/api/projects/" + encodeURIComponent(HUB.currentProject) + "/diff?path=" + encodeURIComponent(path)
        );
      }

      /* -------------------------- delegated hub hooks -------------------------- */
      document.addEventListener("click", function (ev) {
        const target = ev.target;
        if (!target || !target.closest || !isHub()) return;

        const focusBtn = target.closest("[data-hub-focus]");
        if (focusBtn) {
          ev.preventDefault();
          ev.stopPropagation();
          const nodeId = focusBtn.getAttribute("data-node-id") || "";
          const action = focusBtn.getAttribute("data-hub-focus");
          if (action === "only") setFocus([nodeId], { mode: "replace" });
          else if (action === "add") setFocus([nodeId], { mode: "add" });
          else if (action === "remove") setFocus([nodeId], { mode: "remove" });
          return;
        }

        const pamdBtn = target.closest("[data-pamd-action]");
        if (pamdBtn) {
          ev.preventDefault();
          ev.stopPropagation();
          const card = pamdBtn.closest("[data-pamd-id]");
          const pamdId = pamdBtn.getAttribute("data-pamd-id") || (card && card.getAttribute("data-pamd-id")) || "";
          const commentEl = card ? card.querySelector("[data-pamd-comment]") : null;
          const action = pamdBtn.getAttribute("data-pamd-action");
          decideAmendment(pamdId, action, commentEl ? commentEl.value : "");
          return;
        }

        const annBtn = target.closest("[data-ann-toggle]");
        if (annBtn) {
          ev.preventDefault();
          ev.stopPropagation();
          toggleAnnotation(annBtn.getAttribute("data-ann-toggle"), annBtn.getAttribute("data-ann-active") !== "false");
        }
      });

      /* ------------------------------- public API ------------------------------ */
      window.__AL_WB_BRIDGE__ = {
        mode: HOST_MODE,
        readonlyHint: READONLY_HINT,
        csrfToken: csrfToken,
        projects: function () { return HUB.projects.slice(); },
        currentProjectId: function () { return HUB.currentProject; },
        isWritable: function () { return isHub(); },
        selectProject: selectProject,
        reloadBundle: reloadBundle,
        fetchSource: fetchSource,
        fetchDiff: fetchDiff,
        boot: function () { return boot(); },
        lockBaseline: lockBaseline,
        setFocus: setFocus,
        decideAmendment: decideAmendment,
        submitAnnotation: submitAnnotation,
        toggleAnnotation: toggleAnnotation
      };

      function boot() {
        if (!isHub()) return Promise.resolve(null);
        HUB.loading = true;
        HUB.lastError = null;
        let urlProject = "";
        let urlSession = "";
        let urlView = "";
        try {
          const params = new URLSearchParams(window.location.search);
          urlProject = params.get("project") || "";
          urlSession = params.get("session") || "";
          urlView = params.get("view") || "";
        } catch (_) { urlProject = ""; }
        if (urlView === "last_turn") {
          UI_STATE.activeTab = "architecture";
          UI_STATE.diagramKind = "flowchart";
          UI_STATE.liveSessionSpotlight = true;
          UI_STATE.liveSessionScope = "last";
          UI_STATE.liveSessionId = urlSession;
        }
        if (!HUB.projects.length) {
          HUB.loading = false;
          HUB.currentProject = "";
          BUNDLE = null;
          closeSSE();
          HUB.lastError = {
            kind: "empty",
            headline: "尚未注册任何 AnchorLine 项目",
            detail: "请先通过 MCP / CLI 初始化项目基线并注册到在线总台，然后点击重新加载。"
          };
          renderApp();
          return Promise.resolve(null);
        }
        const wanted = urlProject || HUB.currentProject || HUB.initialProjectId || String(HUB.projects[0].project_id || "");
        if (!wanted) {
          HUB.loading = false;
          BUNDLE = null;
          HUB.lastError = {
            kind: "empty",
            headline: "没有可加载的项目",
            detail: "项目注册表为空或缺少 project_id，请重新注册项目。"
          };
          renderApp();
          return Promise.resolve(null);
        }
        return selectProject(wanted).then(function (bundle) {
          if (urlView === "last_turn" && bundle && !UI_STATE.liveSessionId) {
            UI_STATE.liveSessionId = String((bundle.live_sessions || {}).followed_session_id || "");
            renderApp();
          }
          return bundle;
        });
      }

      boot();
    })();
"""
