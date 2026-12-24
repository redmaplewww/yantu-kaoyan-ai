"""Product design philosophy, 3D coupling, multi-session audit, reference vault, and app shell JS."""

from __future__ import annotations

WORKBENCH_VIEWS_GOV_JS = r"""
    function renderCouplingTab() {
      const st = BUNDLE.state || {};
      const philRaw = st.product_design_philosophy;
      const phil = (philRaw && typeof philRaw === "object" && !Array.isArray(philRaw)) ? philRaw : {};
      const evoRaw = phil.controlled_evolution_policy;
      const evo = (evoRaw && typeof evoRaw === "object" && !Array.isArray(evoRaw)) ? evoRaw : {};
      const corePrinciples = Array.isArray(phil.core_principles) ? phil.core_principles : [];
      const gates = Array.isArray(evo.gates) ? evo.gates : [];
      const featureSynthesis = Array.isArray(phil.feature_synthesis) ? phil.feature_synthesis : [];
      const hasPhil = Boolean(phil.headline || phil.lead || corePrinciples.length);
      const hasEvo = Boolean(evo.title || evo.summary || evo.badge || gates.length);
      const hasSynth = featureSynthesis.length > 0;
      const sel = UI_STATE.selectedNodeId;
      const coupled = computeCoupledSet(sel);
      const stLabels = (BUNDLE.labels || {}).status || {};

      function cardCls(id) {
        if (!sel) return "node-card";
        if (id === sel) return "node-card selected";
        if (coupled.size > 1 && !coupled.has(id)) return "node-card dimmed";
        if (coupled.size > 1 && coupled.has(id)) return "node-card coupled-peer";
        return "node-card";
      }

      return `
        <!-- 1. Product Design Rationale & Core Trade-offs -->
        ${hasPhil ? `
        <div class="box box-top-accent">
          <h2 class="sec-title">
            <span>🧭 ${esc(phil.headline || "产品核心设计思路与架构取舍")}</span>
            <span class="chip chip-accent">Product Design Philosophy</span>
          </h2>
          <p style="margin:0 0 8px;font-size:13px;">${fmtInline(phil.lead || "")}</p>
          <div class="principles-grid">
            ${corePrinciples.map(cp => `
              <div class="principle-card">
                <div style="font-weight:700;margin-bottom:4px;color:var(--ink);">${esc(cp.title)}</div>
                <div style="color:var(--muted);margin-bottom:4px;"><strong>痛点：</strong>${fmtInline(cp.pain)}</div>
                <div><strong>设计解法：</strong>${fmtInline(cp.idea)}</div>
              </div>
            `).join("")}
          </div>
        </div>
        ` : ""}

        <!-- 2. Controlled Design Evolution Gate (Allowed to change, strict review to merge!) -->
        ${hasEvo ? `
        <div class="box box-top-indigo">
          <h2 class="sec-title">
            <span>⚖️ ${esc(evo.title || "产品设计思路受控演进准则")}</span>
            <span class="chip chip-indigo">${esc(evo.badge || "允许修改 · 严审并入基线")}</span>
          </h2>
          <p style="margin:0 0 8px;font-size:13px;">${fmtInline(evo.summary || "")}</p>
          <div class="gate-steps">
            ${gates.map(g => `
              <div class="gate-step-card">
                <div style="font-weight:700;color:var(--indigo);margin-bottom:3px;">${esc(g.step)}</div>
                <div>${fmtInline(g.detail)}</div>
              </div>
            `).join("")}
          </div>
        </div>
        ` : ""}

        <!-- 3. Plain-Language Full Feature Synthesis Prose -->
        ${hasSynth ? `
        <div class="box">
          <h2 class="sec-title">
            <span>📝 全系统功能全景总结文字（三层职责一文读懂）</span>
            <span class="chip chip-neutral">Feature Synthesis</span>
          </h2>
          <ul class="kv-list">
            ${featureSynthesis.map(fs => `
              <li>
                <div style="font-weight:700;color:var(--accent);margin-bottom:3px;">${esc(fs.layer)}</div>
                <div style="font-size:12.8px;color:var(--ink);">${fmtInline(fs.prose)}</div>
              </li>
            `).join("")}
          </ul>
        </div>
        ` : ""}

        <!-- 4. Selected Node Inspector + 3D Coupling Columns -->
        ${renderNodeDetailCard(sel) || `
          <div class="box box-top-accent">
            <strong>🔗 三维耦合交互透视镜：</strong>
            <span style="font-size:12.8px;color:var(--muted);">点击下方任意一列的卡片，即可同时高亮它关联的「产品场景 ↔ 功能/工作流/提示词 ↔ 代码模块」整条耦合链，并展开该节点的设计思路与详细契约。</span>
          </div>
        `}

        <div class="coupling-grid">
          <div>
            <div class="col-header">1. 产品使用逻辑层 (PRD-* · 允许严审演进)</div>
            ${(st.product_nodes || []).map(p => `
              <div class="${cardCls(p.id)}" data-status="${esc(p.status)}" data-select-node="${esc(p.id)}">
                <div class="node-card-head">
                  <span class="mono" style="font-size:11px;font-weight:700;">${esc(p.id)} ${p.locked ? '🔒' : ''}</span>
                  <span class="chip ${statusChipClass(p.status)}">${esc(stLabels[p.status] || p.status)}</span>
                </div>
                <div class="node-card-title">${esc(p.short_title || p.title)}</div>
                <div class="node-card-sub">${esc(p.plain_summary || p.user_goal || '')}</div>
              </div>
            `).join("")}
          </div>

          <div>
            <div class="col-header">2. 功能引擎 · 工作流 · 提示词 (FN / WF / PRM)</div>
            ${(st.function_nodes || []).map(f => `
              <div class="${cardCls(f.id)}" data-status="${esc(f.status)}" data-select-node="${esc(f.id)}">
                <div class="node-card-head">
                  <span class="mono" style="font-size:11px;font-weight:700;">${esc(f.id)} ${f.locked ? '🔒' : ''}</span>
                  <span class="chip ${statusChipClass(f.status)}">${esc(stLabels[f.status] || f.status)}</span>
                </div>
                <div class="node-card-title">${esc(f.short_title || f.title)}</div>
                <div class="node-card-sub">${esc(f.plain_summary || f.summary || '')}</div>
                ${((f.workflow_ids || []).length || (f.prompt_ids || []).length) ? `<div style="margin-top:5px;">${[...(f.workflow_ids || []), ...(f.prompt_ids || [])].map(x => `<span class="chip chip-indigo" style="margin-right:4px;">${esc(x)}</span>`).join("")}</div>` : ""}
              </div>
            `).join("")}
          </div>

          <div>
            <div class="col-header">3. 代码模块归属与禁止逆向依赖 (CD-*)</div>
            ${(st.code_nodes || []).map(c => `
              <div class="${cardCls(c.id)}" data-status="${esc(c.status)}" data-select-node="${esc(c.id)}">
                <div class="node-card-head">
                  <span class="mono" style="font-size:11px;font-weight:700;">${esc(c.id)} · ${esc(c.layer || 'code')}</span>
                  <span class="chip ${statusChipClass(c.status)}">${esc(stLabels[c.status] || c.status)}</span>
                </div>
                <div class="node-card-title">${esc(c.short_title || c.title)}</div>
                <div class="node-card-sub">${esc(c.plain_summary || (c.owned_paths || []).join(", "))}</div>
                ${(c.forbidden_dependencies || []).length ? `<div style="margin-top:4px;font-size:11px;color:var(--err);">禁逆向引用: ${esc(c.forbidden_dependencies.join(", "))}</div>` : ""}
              </div>
            `).join("")}
          </div>
        </div>
      `;
    }

    /* ---------------- Triage-first workbench (审核焦点驱动三视角) ---------------- */

    function triageCollect() {
      const st = BUNDLE.state || {};
      const aud = BUNDLE.live_audit || {};
      const pending = (st.pending_amendments || []).filter(function (p) { return p && p.status === "pending"; });
      const changed = (aud.changed_files || []).filter(function (f) { return f && f.path; });
      const outOfFocus = changed.filter(function (f) { return f.in_focus_scope === false || f.is_orphan; });
      const inFocus = changed.filter(function (f) { return !(f.in_focus_scope === false || f.is_orphan); });
      const gateFails = (aud.gate_results || []).filter(function (g) {
        return g && ["PATH-01", "PATH-04", "PATH-05", "PATH-06"].indexOf(String(g.id || "")) >= 0 && String(g.status) === "FAIL";
      });
      const stale = staleEntries();
      return {
        st: st, aud: aud, pending: pending, changed: changed, outOfFocus: outOfFocus,
        inFocus: inFocus, gateFails: gateFails, stale: stale,
        passGates: (aud.gate_results || []).filter(function (g) { return g && String(g.status) === "PASS"; }),
        orphans: (aud.orphan_files || []).slice(),
      };
    }

    function triageImpactIds() {
      const t = triageCollect();
      const ids = new Set();
      t.changed.forEach(function (f) {
        (f.mapped_code_ids || []).forEach(function (cid) { ids.add(String(cid)); });
        (f.mapped_code_ids || []).forEach(function (cid) {
          computeCoupledSet(String(cid)).forEach(function (x) { ids.add(String(x)); });
        });
      });
      t.stale.forEach(function (entry) {
        if (!entry.id) return;
        ids.add(entry.id);
        computeCoupledSet(entry.id).forEach(function (x) { ids.add(String(x)); });
      });
      t.pending.forEach(function (p) { if (p.target_id) { ids.add(String(p.target_id)); computeCoupledSet(String(p.target_id)).forEach(function (x) { ids.add(String(x)); }); } });
      return ids;
    }

    function triagePoolNode(id) {
      const st = BUNDLE.state || {};
      const pools = [st.product_nodes, st.function_nodes, st.code_nodes];
      for (let i = 0; i < pools.length; i++) {
        const hit = (pools[i] || []).find(function (x) { return x && x.id === id; });
        if (hit) return hit;
      }
      return null;
    }

    function triageFileContractHtml(file) {
      const ids = new Set();
      (file.mapped_code_ids || []).forEach(function (cid) {
        ids.add(String(cid));
        computeCoupledSet(String(cid)).forEach(function (x) { ids.add(String(x)); });
      });
      const directIds = new Set();
      (file.mapped_code_ids || []).forEach(function (cid) {
        const key = String(cid);
        directIds.add(key);
        const cd = triagePoolNode(key);
        (cd && cd.function_ids ? cd.function_ids : []).forEach(function (fid) { directIds.add(String(fid)); });
      });
      const contractRows = [];
      const anchorsAll = [];
      Array.from(ids).forEach(function (id) {
        const node = triagePoolNode(id);
        if (!node) return;
        const isPrd = id.indexOf("PRD-") === 0;
        const detailed = !isPrd && directIds.has(id);
        if (!detailed && !isPrd) return;
        const inv = node.invariants || node.must_keep_invariants || [];
        if (!inv.length && !detailed) return;
        const anchors = detailed ? (node.test_anchors || []) : [];
        const forb = detailed ? (node.forbidden_dependencies || []) : [];
        anchors.forEach(function (a) { anchorsAll.push(String(a)); });
        contractRows.push('<li><span class="mono">' + esc(id) + "</span> " +
          (inv.length ? ("不变量：" + esc(inv.join("；"))) : "") +
          (forb.length ? (" ｜ <span style=\"color:var(--err);\">禁止依赖：" + esc(forb.join(", ")) + "</span>") : "") +
          (anchors.length ? (" ｜ 测试锚点：" + esc(anchors.join(" · "))) : "") + "</li>");
      });
      const pytestCmd = anchorsAll.map(function (a) { return String(a).replace(/^pytest\s+/i, ""); }).join(" ");
      const pytestLine = anchorsAll.length
        ? '<div class="triage-contract">待重跑：<code class="mono">pytest ' + esc(pytestCmd) + "</code></div>"
        : "";
      return contractRows.length
        ? '<ul class="triage-contract">' + contractRows.join("") + "</ul>" + pytestLine
        : '<div class="triage-contract muted">该文件所属模块尚未登记不变量 / 测试锚点。</div>';
    }

    function pamdTargetNode(p) {
      const st = BUNDLE.state || {};
      const coll = String((p && p.collection) || "");
      const pool = st[coll] || st.product_nodes || st.function_nodes || st.code_nodes || st.workflows || st.prompts || [];
      return (pool || []).find(function (x) { return x && x.id === p.target_id; }) || null;
    }

    function pamdBeforeValue(p) {
      const node = pamdTargetNode(p);
      if (!node) return "（基线中无该节点，可能为新增记录）";
      const patch = (p && p.proposed_patch) || {};
      const before = {};
      Object.keys(patch).forEach(function (k) { before[k] = node[k] === undefined ? "（原字段缺失）" : node[k]; });
      return JSON.stringify(before, null, 2);
    }

    function pamdAfterValue(p) {
      return JSON.stringify((p && p.proposed_patch) || {}, null, 2);
    }

    function triagePamdCard(p, writable) {
      const preview = JSON.stringify(p.proposed_patch || {}, null, 2);
      const draftVal = (UI_STATE.drafts.pamd || {})[p.id] || "";
      const key = "pamd:" + p.id;
      return `
        <article class="review-card review-p0 ${UI_STATE.triageSelectedKey === key ? 'review-selected' : ''}" data-review-key="${esc(key)}" data-review-card="1">
          <header class="review-card-head">
            <div>
              <span class="chip chip-err">P0 · 待拍板</span>
              <span class="mono"><strong>${esc(p.id)}</strong></span>
              <span class="chip chip-indigo">${esc(p.collection)}</span>
              <span class="mono">${esc(p.target_id)}</span>
            </div>
            <span class="review-why">❓ 为什么推给你审：受控变更单必须由人拍板后才能升版定锁。</span>
          </header>
          <div class="review-look">👀 审核看点提示：先对照「修改前原字段值」与「批准后新值」，再核对变更原因、使用逻辑影响与防回归检查。</div>
          <div class="pamd-diff-grid">
            <div><h4>修改前原字段值（当前基线）</h4><pre class="code-block pamd-before">${esc(pamdBeforeValue(p))}</pre></div>
            <div><h4>批准后新字段值（proposed_patch）</h4><pre class="code-block pamd-after">${esc(pamdAfterValue(p))}</pre></div>
          </div>
          <ul class="kv-list">
            <li><span class="kv-key">变更原因</span>${esc(p.reason || "-")}</li>
            <li><span class="kv-key">使用逻辑影响</span>${esc(p.usage_logic_impact || "-")}</li>
            <li><span class="kv-key">防回归检查</span>${esc(p.regression_check_notes || "-")}</li>
          </ul>
          <details class="triage-field-preview"><summary>展开完整 proposed_patch</summary><pre class="code-block">${esc(preview)}</pre></details>
          <div class="pamd-card" data-pamd-id="${esc(p.id)}">
            <textarea class="pamd-comment" data-pamd-comment rows="2" placeholder="审批意见（驳回重做前必填）" ${writable ? "" : "readonly"}>${esc(draftVal)}</textarea>
            <div class="pamd-actions">
              ${writable
                ? `<button class="btn btn-primary" type="button" data-pamd-action="approve" data-pamd-id="${esc(p.id)}">批准升版定锁</button>
                   <button class="btn" type="button" data-pamd-action="reject" data-pamd-id="${esc(p.id)}">驳回重做</button>`
                : `<span class="chip chip-neutral">🔒 离线/MCP 只读：请到在线 127.0.0.1:18920 工作台审批</span>`}
            </div>
          </div>
        </article>`;
    }

    function triageFileCard(file, priority, reason) {
      const key = "file:" + file.path;
      const writable = bridgeWritable();
      const ids = file.mapped_code_ids || [];
      const first = ids.length ? String(ids[0]) : "";
      return `
        <article class="review-card ${priority === "P0" ? "review-p0" : "review-p1"} ${UI_STATE.triageSelectedKey === key ? 'review-selected' : ''}" data-review-key="${esc(key)}" data-review-card="1">
          <header class="review-card-head">
            <div>
              <span class="chip ${priority === "P0" ? "chip-err" : "chip-warn"}">${esc(priority)} · ${esc(reason)}</span>
              <span class="mono"><strong>${esc(file.path)}</strong></span>
              <span class="chip ${file.status === "A" ? "chip-ok" : (file.status === "D" ? "chip-err" : "chip-warn")}">${esc(file.status || "M")}</span>
              <span class="mono muted">+${esc(file.additions == null ? 0 : file.additions)} / -${esc(file.deletions == null ? 0 : file.deletions)}</span>
            </div>
            <span class="review-why">❓ 为什么推给你审：${priority === "P0" ? "该文件越出当前审核焦点或属于孤儿/门禁阻断，必须先裁决。" : "该文件在焦点范围内，请确认改动与契约一致。"}</span>
          </header>
          <div class="review-look">👀 审核看点提示：检查右侧 Unified Diff 是否破坏左侧不变量 / 测试锚点，必要时打开源码抽屉逐行核对。</div>
          <div class="review-split">
            <div class="review-left"><div class="review-col-title">硬契约与禁止依赖</div>${triageFileContractHtml(file)}</div>
            <div class="review-right"><div class="review-col-title">真实 Unified Diff</div><pre class="code-block diff-hunk">${esc(file.diff_hunk || "（暂无 Diff：Git 不可用且未找到基线文本快照）")}</pre></div>
          </div>
          <div class="review-actions">
            <button class="btn" type="button" data-open-file="${esc(file.path)}" data-source-line="1">打开源码抽屉</button>
            <button class="btn" type="button" data-open-file="${esc(file.path)}" data-source-line="1">在 VSCode 跳行</button>
            ${first && writable ? `<button class="btn" type="button" data-hub-focus="add" data-node-id="${esc(first)}">把 ${esc(first)} 加入焦点</button>` : ""}
            ${priority === "P1" ? `<label class="review-check"><input type="checkbox" data-review-toggle="${esc(key)}" ${UI_STATE.reviewedKeys[key] ? "checked" : ""}> 已人工复核</label>` : ""}
          </div>
        </article>`;
    }

    function triageGateCard(gate) {
      const key = "gate:" + gate.id;
      return `
        <article class="review-card review-p0 ${UI_STATE.triageSelectedKey === key ? 'review-selected' : ''}" data-review-key="${esc(key)}" data-review-card="1">
          <header class="review-card-head">
            <div><span class="chip chip-err">P0 · 门禁阻断</span><span class="mono"><strong>${esc(gate.id)}</strong></span><strong>${esc(gate.name || "")}</strong></div>
            <span class="review-why">❓ 为什么推给你审：${esc(gate.id)} 当前 FAIL，越界改动不得静默通过。</span>
          </header>
          <div class="review-look">👀 审核看点提示：${esc(gate.detail || "按门禁提示修正焦点范围或物理锚点后重新审计。")}</div>
        </article>`;
    }

    function triageStaleCard(item) {
      const entry = normalizeStaleEntry(item);
      const id = entry.id || "UNKNOWN";
      const key = "stale:" + id;
      const node = triagePoolNode(id) || {};
      const anchors = entry.test_anchors.length ? entry.test_anchors : (node.test_anchors || []);
      return `
        <article class="review-card review-p1 ${UI_STATE.triageSelectedKey === key ? 'review-selected' : ''}" data-review-key="${esc(key)}" data-review-card="1">
          <header class="review-card-head">
            <div><span class="chip chip-warn">P1 · 证据待重验</span><span class="mono"><strong>${esc(id)}</strong></span></div>
            <span class="review-why">❓ 为什么推给你审：该节点标记 verified，但所属源码在证据之后发生变更，历史验真已不保鲜。</span>
          </header>
          <div class="review-look">👀 审核看点提示：重新执行测试锚点，或在证据台账登记最新 code_tree_sha256。</div>
          <div class="triage-contract">测试锚点：<span class="mono">${esc(anchors.join(" · ") || "未登记 test_anchors")}</span></div>
          <div class="review-actions">
            <button class="btn" type="button" data-jump-node="${esc(id)}">查看节点契约</button>
            ${bridgeWritable() ? `<button class="btn" type="button" data-hub-focus="add" data-node-id="${esc(id)}">加入焦点重验</button>` : ""}
            <label class="review-check"><input type="checkbox" data-review-toggle="${esc(key)}" ${UI_STATE.reviewedKeys[key] ? "checked" : ""}> 已安排重验</label>
          </div>
        </article>`;
    }

    function renderTriageQuickAnnBox() {
      if (!UI_STATE.triageQuickAnnOpen) return "";
      const st = BUNDLE.state || {};
      const writable = bridgeWritable();
      const draft = (UI_STATE.drafts.ann || {}).GLOBAL || {};
      const targets = ["GLOBAL", "product_design_philosophy"]
        .concat((st.product_nodes || []).map(function (x) { return x.id; }))
        .concat((st.function_nodes || []).map(function (x) { return x.id; }))
        .concat((st.code_nodes || []).map(function (x) { return x.id; }))
        .concat((st.workflows || []).map(function (x) { return x.id; }))
        .concat((st.prompts || []).map(function (x) { return x.id; }));
      const preferredTarget = UI_STATE.selectedNodeId && targets.indexOf(UI_STATE.selectedNodeId) >= 0
        ? UI_STATE.selectedNodeId
        : "GLOBAL";
      return `
        <div class="box triage-quick-ann">
          <div class="sec-title">
            <span>📌 给 AI 下发一条人工铁律批注（写入后下一轮对话自动注入）</span>
            <button class="btn" type="button" data-close-quick-ann="1">收起 ✕</button>
          </div>
          ${writable ? `
          <form class="annotation-form" data-ann-target="GLOBAL" style="margin-top:4px;">
            <div style="display:flex;flex-wrap:wrap;gap:8px;">
              <select data-ann-severity aria-label="批注严重度" style="max-width:230px;">
                <option value="must_obey" ${(draft.severity || "must_obey") === "must_obey" ? "selected" : ""}>must_obey · 必须遵守</option>
                <option value="note" ${draft.severity === "note" ? "selected" : ""}>note · 备注提示</option>
              </select>
              <select data-ann-target-select aria-label="批注目标" style="max-width:260px;">
                ${targets.map(function (t) { return '<option value="' + esc(t) + '"' + (t === preferredTarget ? " selected" : "") + ">" + esc(t) + "</option>"; }).join("")}
              </select>
            </div>
            <textarea data-ann-content rows="2" placeholder="填写必须落实的人工约束或提醒，例如验收标准、禁止事项…">${esc(draft.content || "")}</textarea>
            <div><button class="btn btn-primary" type="submit">提交人工铁律</button></div>
          </form>` : `<div class="readonly-hint">${esc(readonlyHintText())}</div>`}
        </div>`;
    }

    function pickActiveMilestone(st, focus) {
      const list = Array.isArray(st.milestones) ? st.milestones : [];
      const active = list.find(function (ms) { return ms && ms.status === "active"; });
      if (active) return active;
      const upId = ((focus && focus.next_direction) || {}).upcoming_milestone_id || "";
      if (upId) {
        const hit = list.find(function (ms) { return ms && ms.id === upId; });
        if (hit) return hit;
      }
      return list.find(function (ms) { return ms && ms.status !== "completed"; }) || list[list.length - 1] || null;
    }

    function renderTriageMissionPanel(compact) {
      const st = BUNDLE.state || {};
      const m = BUNDLE.metrics || {};
      const focus = st.current_focus || {};
      const nextDir = focus.next_direction || {};
      const activeMs = pickActiveMilestone(st, focus);
      const focusIds = Array.isArray(focus.active_node_ids) ? focus.active_node_ids : [];
      const immediateNext = Array.isArray(nextDir.immediate_next) ? nextDir.immediate_next : [];
      const recNext = Array.isArray(m.recommended_next) ? m.recommended_next : [];

      const allNodes = []
        .concat((st.product_nodes || []).map(function (x) { return { id: x.id, label: x.short_label || x.short_title || x.title, status: x.status || "planned" }; }))
        .concat((st.function_nodes || []).map(function (x) { return { id: x.id, label: x.short_label || x.short_title || x.title, status: x.status || "planned" }; }))
        .concat((st.code_nodes || []).map(function (x) { return { id: x.id, label: x.short_label || x.short_title || x.title, status: x.status || "planned" }; }));

      const groupActive = allNodes.filter(function (n) { return n.status === "active" || n.status === "drifted" || n.status === "blocked"; });
      const groupImpl = allNodes.filter(function (n) { return n.status === "implemented" || n.status === "polish"; });
      const groupVerified = allNodes.filter(function (n) { return n.status === "verified"; });
      const groupPlanned = allNodes.filter(function (n) { return n.status === "planned"; });

      function radarChips(items, chipCls, emptyText) {
        if (!items.length) return '<span style="font-size:12px;color:var(--muted);">' + esc(emptyText) + "</span>";
        return items.map(function (n) {
          const shortLbl = String(n.label || "").slice(0, 8);
          return '<span class="chip ' + chipCls + ' chip-click" data-jump-node="' + esc(n.id) + '" title="' + esc(n.id + " · " + n.label) + '">' +
            esc(n.id) + (shortLbl ? (" " + esc(shortLbl)) : "") + "</span>";
        }).join(" ");
      }

      const focusChipsHtml = focusIds.length
        ? focusIds.map(function (id) {
            const node = triagePoolNode(id);
            const title = node ? (node.short_label || node.short_title || node.title || "") : "";
            const selCls = UI_STATE.selectedNodeId === id ? "btn-primary" : "";
            return '<button class="btn ' + selCls + '" type="button" data-jump-node="' + esc(id) + '">' +
              '<span class="mono">' + esc(id) + "</span>" + (title ? (" · " + esc(String(title).slice(0, 12))) : "") + "</button>";
          }).join("")
        : '<span style="font-size:12.2px;color:var(--muted);">当前未认领焦点节点；动代码前可点击右侧「调整本轮开发焦点」指定范围。</span>';

      const nextListHtml = immediateNext.length
        ? '<ol class="mission-next-list">' + immediateNext.map(function (step) { return "<li>" + esc(step) + "</li>"; }).join("") + "</ol>"
        : (recNext.length
          ? '<div class="mission-chip-row" style="margin-top:4px;">' + recNext.map(function (r) {
              return '<span class="chip chip-warn chip-click" data-jump-node="' + esc(r.id) + '">' + esc(r.id) + " · " + esc(String(r.title || "").slice(0, 16)) + "</span>";
            }).join("") + "</div>"
          : '<div style="font-size:12.2px;color:var(--muted);">当前未登记待推进步骤，全部核心节点已就绪。</div>');

      const bnds = Array.isArray(st.boundaries) ? st.boundaries : [];
      const activeAnns = (Array.isArray(st.annotations) ? st.annotations : []).filter(function (a) { return a && a.active !== false; });

      const inner = `
        <div class="triage-mission-grid">
          <div class="mission-col">
            <div class="box box-top-accent mission-focus-card">
              <div class="sec-title">
                <span>
                  ${activeMs
                    ? `<span class="chip ${activeMs.status === "completed" ? "chip-ok" : "chip-warn"}">${activeMs.status === "active" ? "进行中里程碑" : "当前阶段"} · ${esc(activeMs.id)}</span> ${esc(activeMs.title || "")}`
                    : "<span>🎯 当前作战焦点与本轮目标</span>"}
                </span>
                <span class="mono" style="font-size:11.5px;color:var(--muted);">Owner: ${esc(focus.owner || "agent")}</span>
              </div>
              <div class="mission-summary-box">
                <div><strong>🎯 本轮正在攻关：</strong>${esc(focus.active_summary || (activeMs && activeMs.goal) || ((st.meta || {}).one_liner) || "尚未登记本轮修改摘要")}</div>
                ${focus.intent_statement ? `<div style="margin-top:4px;color:var(--muted);"><strong>修改意图：</strong>${esc(focus.intent_statement)}</div>` : ""}
              </div>
              <div class="mission-sub-label">当前锁定开发焦点（点击任意节点原地看白话说明、不变量与写批注）：</div>
              <div class="mission-chip-row">${focusChipsHtml}</div>
              <div class="mission-sub-label">🧭 下一步待推进清单（${immediateNext.length} 步）：</div>
              ${nextListHtml}
            </div>

            <div class="box mission-radar-card">
              <div class="sec-title">
                <span>📊 全项目闭环雷达（一眼看出还差哪几块）</span>
                <span style="font-size:12px;color:var(--muted);">共 ${allNodes.length} 个三维节点 · 点击芯片查看契约</span>
              </div>
              <div class="mission-radar-grid">
                <div class="mission-radar-group">
                  <div class="mission-radar-head" style="color:var(--warn);"><span>🔨 攻关中 / 告警</span><span class="mono">${groupActive.length}</span></div>
                  <div class="mission-chip-row">${radarChips(groupActive, "chip-warn", "暂无攻关中节点")}</div>
                </div>
                <div class="mission-radar-group">
                  <div class="mission-radar-head" style="color:var(--accent);"><span>🧪 已实现待验真</span><span class="mono">${groupImpl.length}</span></div>
                  <div class="mission-chip-row">${radarChips(groupImpl, "chip-accent", "暂无待验真节点")}</div>
                </div>
                <div class="mission-radar-group">
                  <div class="mission-radar-head" style="color:var(--ok);"><span>✅ 已三线验真</span><span class="mono">${groupVerified.length}</span></div>
                  <div class="mission-chip-row">${radarChips(groupVerified, "chip-ok", "暂无已验真节点")}</div>
                </div>
              </div>
              ${groupPlanned.length ? `<div class="mission-sub-label" style="margin-top:10px;">⏳ 待启动规划节点（${groupPlanned.length}）：</div><div class="mission-chip-row">${radarChips(groupPlanned, "chip-neutral", "")}</div>` : ""}
            </div>
          </div>

          <div class="mission-col">
            <div class="box mission-actions-card">
              <div class="sec-title">
                <span>⚡ 我现在可以做什么</span>
                <span class="chip chip-neutral">快捷直达</span>
              </div>
              <div style="font-size:12.2px;color:var(--muted);">无需审批改动时，你可以从这里直接指挥 AI 或巡检项目：</div>
              <div class="mission-action-list">
                <button class="mission-action-tile" type="button" data-triage-action="quick-ann">
                  <div class="mission-action-title">📌 给 AI 下发一条铁律批注</div>
                  <div class="mission-action-desc">写下 must_obey 硬约束，下一轮对话自动注入给 AI 遵守</div>
                </button>
                <button class="mission-action-tile" type="button" data-triage-action="open-arch">
                  <div class="mission-action-title">🗺️ 看三维架构全景图</div>
                  <div class="mission-action-desc">拖拽缩放产品 ↔ 功能 ↔ 代码关系图，点击连线与节点查耦合</div>
                </button>
                <button class="mission-action-tile" type="button" data-triage-action="open-roadmap">
                  <div class="mission-action-title">🎯 调整本轮开发焦点</div>
                  <div class="mission-action-desc">增减允许 AI 编辑的模块范围并核对下一步航向</div>
                </button>
                <button class="mission-action-tile" type="button" data-triage-action="open-coupling">
                  <div class="mission-action-title">🧭 回看核心设计思路与底账</div>
                  <div class="mission-action-desc">核对产品架构取舍、受控演进准则与三层职责说明</div>
                </button>
              </div>
            </div>

            <div class="box mission-guardrails-card">
              <div class="sec-title">
                <span>🛡️ 生效护栏速览</span>
                <span class="chip chip-err">${bnds.length} 红线 · ${activeAnns.length} 铁律</span>
              </div>
              <div class="mission-guard-list">
                ${bnds.length
                  ? bnds.map(function (b) {
                      return '<div class="mission-guard-item"><span class="mono" style="font-weight:700;color:var(--err);">' + esc(b.id) + "</span> " + esc(b.title || b.rule || "-") + "</div>";
                    }).join("")
                  : '<div style="font-size:12.2px;color:var(--muted);">尚未登记禁区红线（BND-*）。</div>'}
                ${activeAnns.length
                  ? activeAnns.map(function (a) {
                      return '<div class="mission-guard-item guard-ann"><span class="mono" style="font-weight:700;color:var(--warn);">' + esc(a.id) + "</span> [" + esc(a.target_id || "GLOBAL") + "] " + esc(a.content || "") + "</div>";
                    }).join("")
                  : '<div style="font-size:12px;color:var(--muted);margin-top:2px;">暂无自定义人工铁律（点击上方「给 AI 下发一条铁律批注」可随时添加）。</div>'}
              </div>
            </div>
          </div>
        </div>`;

      if (!compact) return inner;
      const msLabel = activeMs ? ("里程碑 " + activeMs.id + " · ") : "";
      return `
        <details class="triage-mission-collapse" id="triage-mission-collapse">
          <summary>🧭 展开查看完整作战总览（${esc(msLabel)}焦点 ${focusIds.length} 项 · 下一步 ${immediateNext.length} 条 · ${bnds.length} 红线 / ${activeAnns.length} 铁律）</summary>
          ${inner}
        </details>`;
    }

    function renderTriageContextStrip() {
      const st = BUNDLE.state || {};
      const focus = st.current_focus || {};
      const nextDir = focus.next_direction || {};
      const activeMs = pickActiveMilestone(st, focus);
      const focusIds = Array.isArray(focus.active_node_ids) ? focus.active_node_ids : [];
      const firstNext = (Array.isArray(nextDir.immediate_next) && nextDir.immediate_next.length)
        ? String(nextDir.immediate_next[0]) : "";
      const bndCount = (st.boundaries || []).length;
      const annCount = (st.annotations || []).filter(function (a) { return a && a.active !== false; }).length;
      return `
        <div class="triage-context-strip">
          <div class="triage-context-main">
            <div>
              ${activeMs ? `<span class="chip chip-warn">${esc(activeMs.id)}</span> <strong>${esc(activeMs.title || "")}</strong>` : "<strong>🎯 当前作战焦点</strong>"}
              <span style="color:var(--muted);margin-left:6px;">${esc(String(focus.active_summary || "").slice(0, 96))}</span>
            </div>
            <div class="mission-chip-row">
              <span style="font-size:11.8px;color:var(--muted);font-weight:700;">焦点：</span>
              ${focusIds.length
                ? focusIds.map(function (id) { return '<span class="chip chip-accent chip-click" data-jump-node="' + esc(id) + '">' + esc(id) + "</span>"; }).join(" ")
                : '<span class="chip chip-neutral">未认领</span>'}
              ${firstNext ? `<span style="font-size:11.8px;color:var(--muted);margin-left:4px;">｜ 下一步：${esc(firstNext.slice(0, 56))}</span>` : ""}
              <span class="chip chip-err" style="margin-left:4px;">🛡️ ${bndCount}红线 · ${annCount}铁律</span>
            </div>
          </div>
          <div class="triage-context-actions">
            <button class="btn btn-primary" type="button" data-triage-action="quick-ann">📌 写铁律</button>
            <button class="btn" type="button" data-triage-action="open-arch">🗺️ 架构图</button>
            <button class="btn" type="button" data-triage-action="open-roadmap">🎯 调焦点</button>
            <button class="btn" type="button" data-triage-action="open-mission">🧭 完整总览 ↓</button>
          </div>
        </div>`;
    }

    function renderTriageTab() {
      const t = triageCollect();
      const writable = bridgeWritable();
      const reviewedP1 = t.inFocus.filter(function (f) { return UI_STATE.reviewedKeys["file:" + f.path]; }).length;
      const p1Left = t.inFocus.length - reviewedP1 + t.stale.filter(function (entry) { return !UI_STATE.reviewedKeys[staleReviewKey(entry)]; }).length;
      const p0Count = t.pending.length + t.outOfFocus.length + t.gateFails.length;
      const impactIds = Array.from(triageImpactIds());
      const selected = UI_STATE.triageSelectedKey;
      let selectedIds = [];
      if (selected.indexOf("file:") === 0) {
        const sp = selected.slice(5);
        const sf = t.changed.find(function (f) { return f.path === sp; });
        (sf && sf.mapped_code_ids || []).forEach(function (cid) {
          selectedIds.push(String(cid));
          computeCoupledSet(String(cid)).forEach(function (x) { selectedIds.push(String(x)); });
        });
        selectedIds = Array.from(new Set(selectedIds));
      } else if (selected.indexOf("pamd:") === 0) {
        const pid = selected.slice(5);
        const pamd = t.pending.find(function (p) { return p.id === pid; });
        if (pamd && pamd.target_id) {
          selectedIds.push(String(pamd.target_id));
          computeCoupledSet(String(pamd.target_id)).forEach(function (x) { selectedIds.push(String(x)); });
          selectedIds = Array.from(new Set(selectedIds));
        }
      } else if (selected.indexOf("stale:") === 0) {
        const sid = selected.slice(6);
        selectedIds.push(sid);
        computeCoupledSet(sid).forEach(function (x) { selectedIds.push(String(x)); });
        selectedIds = Array.from(new Set(selectedIds));
      } else if (selected) {
        selectedIds = Array.from(triageImpactIds());
      }
      const attention = p0Count + p1Left;
      const allNodes = (t.st.product_nodes || []).length + (t.st.function_nodes || []).length + (t.st.code_nodes || []).length;
      const untouched = Math.max(0, allNodes - impactIds.length);
      const fo = BUNDLE.forensics || {};
      const monitored = (fo.workflows || []).concat(fo.prompts || []);
      const zeroDrift = monitored.filter(function (x) { return x && x.live_status === "MATCHED_BASELINE"; }).length;

      const autopassHtml = `
        <details class="triage-autopass" ${UI_STATE.triageAutopassOpen ? "open" : ""}>
          <summary>⚙️ 自动通过项与只读摘要（${t.passGates.length} 道门禁 PASS · 已复核 P1 ${reviewedP1} 项）</summary>
          <ul>
            <li>本轮未触碰节点 <strong>${untouched}</strong> 个 ｜ 零漂移 WF/PRM <strong>${zeroDrift}</strong> 条</li>
            ${t.passGates.map(function (g) { return `<li><span class="chip chip-ok">PASS</span> <span class="mono">${esc(g.id)}</span> ${esc(g.name || "")}</li>`; }).join("") || "<li>暂无 PASS 门禁记录。</li>"}
            <li>已复核但仍待归档的 P1 文件：<span class="mono">${esc(t.inFocus.filter(function (f) { return UI_STATE.reviewedKeys["file:" + f.path]; }).map(function (f) { return f.path; }).join(", ") || "无")}</span></li>
            <li>孤儿源码文件：<span class="mono">${esc(t.orphans.join(", ") || "无")}</span></li>
          </ul>
        </details>`;

      const bannerHtml = `
        <div id="triage-banner" class="triage-banner ${attention ? "triage-banner-warn" : "triage-banner-ok"}">
          <div>
            <strong>${attention ? "🔔 有 " + attention + " 项需要你亲自拍板 / 复核" : "✅ 0 项待审批 · 工作区干净、门禁全过"}</strong>
            <div>${attention
              ? "P0 待拍板 " + p0Count + " 项（PAMD " + t.pending.length + " · 焦点外/孤儿 " + t.outOfFocus.length + " · 门禁阻断 " + t.gateFails.length + "）｜ P1 待复核 " + p1Left + " 项。审完即自动恢复作战总览常态。"
              : "已自动为你展开「当前作战总览」；等 AI 改完代码或提交受控变更单（PAMD-*）后，这里会自动置顶待拍板审核卡。"}</div>
          </div>
          <span class="chip ${attention ? "chip-err" : "chip-ok"}">${attention ? "需人工裁决" : "AUTO-PASS · " + t.passGates.length + " PASS"}</span>
        </div>`;

      if (!attention) {
        return `
          ${bannerHtml}
          ${renderTriageQuickAnnBox()}
          ${renderNodeDetailCard(UI_STATE.selectedNodeId)}
          ${renderTriageMissionPanel(false)}
          ${autopassHtml}`;
      }

      return `
        ${bannerHtml}
        ${renderTriageContextStrip()}
        ${renderTriageQuickAnnBox()}
        ${renderNodeDetailCard(UI_STATE.selectedNodeId)}

        <div class="triage-layout">
          <div class="triage-main">
            ${t.pending.length ? `<h2 class="sec-title">P0 · 待审受控变更单（PAMD-*）<span class="chip chip-err">${t.pending.length}</span></h2>${t.pending.map(function (p) { return triagePamdCard(p, writable); }).join("")}` : ""}

            ${t.outOfFocus.length ? `<h2 class="sec-title">P0 · 焦点外 / 孤儿 / 路径失控改动<span class="chip chip-err">${t.outOfFocus.length}</span></h2>${t.outOfFocus.map(function (f) { return triageFileCard(f, "P0", f.is_orphan ? "孤儿源码" : "焦点外越界"); }).join("")}` : ""}

            ${t.gateFails.length ? `<h2 class="sec-title">P0 · 门禁阻断（PATH-* FAIL）<span class="chip chip-err">${t.gateFails.length}</span></h2>${t.gateFails.map(triageGateCard).join("")}` : ""}

            ${t.inFocus.filter(function (f) { return !UI_STATE.reviewedKeys["file:" + f.path]; }).length ? `
              <h2 class="sec-title">P1 · 焦点内实改待复核<span class="chip chip-warn">${t.inFocus.filter(function (f) { return !UI_STATE.reviewedKeys["file:" + f.path]; }).length}</span></h2>
              ${t.inFocus.filter(function (f) { return !UI_STATE.reviewedKeys["file:" + f.path]; }).map(function (f) { return triageFileCard(f, "P1", "焦点内改动"); }).join("")}` : ""}

            ${t.stale.filter(function (entry) { return !UI_STATE.reviewedKeys[staleReviewKey(entry)]; }).length ? `
              <h2 class="sec-title">P1 · 历史证据待重验（stale_verified_nodes）<span class="chip chip-warn">${t.stale.filter(function (entry) { return !UI_STATE.reviewedKeys[staleReviewKey(entry)]; }).length}</span></h2>
              ${t.stale.filter(function (entry) { return !UI_STATE.reviewedKeys[staleReviewKey(entry)]; }).map(triageStaleCard).join("")}` : ""}

            ${autopassHtml}
          </div>

          <aside id="triage-spotlight" class="triage-spotlight">
            <h3>🔦 架构位置聚光灯</h3>
            <div class="triage-spotlight-sub">本次审核波及的节点（点击任一芯片原地查看契约）：</div>
            <div class="triage-spotlight-chips">
              ${impactIds.length ? impactIds.map(function (id) { return `<span class="chip chip-accent chip-click" data-jump-node="${esc(id)}">${esc(id)}</span>`; }).join(" ") : '<span class="chip chip-neutral">当前无改动波及节点</span>'}
            </div>
            <div class="triage-spotlight-selected">
              <strong>当前选中审核卡：</strong>${selected ? `<span class="mono">${esc(selected)}</span><div class="muted">关联节点：${esc(selectedIds.join(" · ") || "—")}</div>` : '<span class="muted">尚未选中；点击左侧任一审核卡即可联动。</span>'}
            </div>
            <button class="btn btn-primary" type="button" data-triage-jump-arch="1">⤢ 在架构聚光灯中查看</button>
          </aside>
        </div>

        ${renderTriageMissionPanel(true)}`;
    }

    function applySpotlightDimming() {
      const on = Boolean(UI_STATE.spotlightMode);
      if (!on) return;
      const impact = triageImpactIds();
      document.querySelectorAll("#svg-stage-inner .svg-node").forEach(function (node) {
        const id = String(node.getAttribute("data-node-id") || "");
        const hit = impact.has(id);
        node.classList.toggle("node-dimmed", on && !hit);
        node.classList.toggle("node-spotlit", on && hit);
      });
      document.querySelectorAll("#svg-stage-inner .svg-edge").forEach(function (edge) {
        const from = String(edge.getAttribute("data-edge-from") || "");
        const to = String(edge.getAttribute("data-edge-to") || "");
        const hit = impact.has(from) && impact.has(to);
        edge.classList.toggle("edge-dimmed", on && !hit);
        edge.classList.toggle("edge-hit", on && hit);
      });
      document.querySelectorAll("#tree-view .tree-leaf").forEach(function (leaf) {
        const id = String(leaf.getAttribute("data-jump-node") || "");
        leaf.classList.toggle("node-dimmed", on && !impact.has(id));
      });
    }

    function staleAnchorsText() {
      return staleEntries().map(function (entry) {
        const node = triagePoolNode(entry.id) || {};
        const anchors = entry.test_anchors.length ? entry.test_anchors : (node.test_anchors || []);
        return entry.id + " → " + (anchors.join(" · ") || "未登记 test_anchors");
      }).join(" ｜ ");
    }

    function renderAuditTab() {
      const aud = BUNDLE.live_audit || {};
      const st = BUNDLE.state || {};
      const uVerdict = aud.usage_logic_verdict || "PRESERVED";
      const pVerdict = aud.path_compliance_verdict || "COMPLIANT";
      const gates = aud.gate_results || [];
      const sessions = BUNDLE.sessions || [];
      const sesDiff = computeSessionRangeDiff(UI_STATE.sesFrom, UI_STATE.sesTo);

      return `
        <!-- Multi-Session Traceability Console -->
        <div class="box box-top-accent">
          <h2 class="sec-title">
            <span>🕒 跨轮次 Session 差异追溯台（可对比任意几轮对话改了什么）</span>
            <button class="btn btn-primary" id="btn-jump-delta-graph">在架构冲击图上查看染色传导 ↗</button>
          </h2>
          <div class="session-bar" style="margin-bottom:10px;">
            <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-bottom:8px;">
              <label><strong>起点会话：</strong></label>
              <select class="sel" id="audit-ses-from" ${sessions.length >= 2 ? "" : "disabled"}>
                ${(sessions.length >= 2 ? sessions.slice(0, sessions.length - 1) : sessions.slice(0, 1)).map(s => `<option value="${esc(s.id)}" ${s.id === sesDiff.sFrom.id ? 'selected' : ''}>${esc(s.label || s.id)} (${esc(s.timestamp || "")})</option>`).join("") || '<option value="">（暂无快照）</option>'}
              </select>
              <span class="mono">→</span>
              <label><strong>终点会话：</strong></label>
              <select class="sel" id="audit-ses-to" ${sessions.length >= 2 ? "" : "disabled"}>
                ${(sessions.length >= 2 ? sessions.slice(1) : sessions.slice(-1)).map(s => `<option value="${esc(s.id)}" ${s.id === sesDiff.sTo.id ? 'selected' : ''}>${esc(s.label || s.id)} (${esc(s.timestamp || "")})</option>`).join("") || '<option value="">（暂无快照）</option>'}
              </select>
            </div>
            <div style="display:flex;flex-wrap:wrap;gap:5px;">
              ${sessions.length >= 2 ? `<button class="btn" data-ses-preset="${esc(sessions[sessions.length - 2].id)},${esc(sessions[sessions.length - 1].id)}">看最近一轮 (${esc(sessions[sessions.length - 2].id)}→${esc(sessions[sessions.length - 1].id)})</button>` : ""}
              ${sessions.length >= 3 ? `<button class="btn" data-ses-preset="${esc(sessions[sessions.length - 3].id)},${esc(sessions[sessions.length - 1].id)}">看最近两轮 (${esc(sessions[sessions.length - 3].id)}→${esc(sessions[sessions.length - 1].id)})</button>` : ""}
              ${sessions.length >= 2 ? `<button class="btn" data-ses-preset="${esc(sessions[0].id)},${esc(sessions[sessions.length - 1].id)}">看立项至今全量</button>` : ""}
            </div>
          </div>

          <!-- Spanned Session History Cards -->
          <div style="font-weight:700;font-size:12.5px;margin-bottom:6px;color:var(--muted);">
            所选区间跨越的会话轨迹（共 ${sesDiff.spannedSessions.length} 轮 Session · 进度 ${fmtPct(sesDiff.sFrom.overall_pct)} → ${fmtPct(sesDiff.sTo.overall_pct)}）：
          </div>
          ${sesDiff.spannedSessions.map(s => `
            <div style="border:1px solid var(--rule);border-left:3px solid var(--accent);border-radius:5px;padding:8px 11px;margin-bottom:7px;background:var(--surface-2);font-size:12.5px;">
              <div style="display:flex;flex-wrap:wrap;justify-content:space-between;gap:6px;">
                <strong><span class="mono">${esc(s.id)}</span> · ${esc(String(s.label || s.id).replace(/^SES-\d+\s*·\s*/, ""))}</strong>
                <span class="mono" style="font-size:11.5px;color:var(--muted);">${esc(s.timestamp || "")} ｜ 执行方: ${esc(s.agent || "")} ｜ 会话ID: ${esc((s.conversation_id || "").slice(0, 8))}</span>
              </div>
              <div style="margin-top:3px;color:var(--ink);">${esc(s.summary || "")}</div>
            </div>
          `).join("")}

          <div style="margin-top:8px;font-size:12.5px;">
            <strong>跨层传导汇总：</strong>
            代码模块 <span class="mono">${esc(Array.from(sesDiff.impactedCds).join(", ") || "-")}</span> →
            功能引擎 <span class="mono">${esc(Array.from(sesDiff.impactedFns).join(", ") || "-")}</span> →
            产品动线 <span class="mono">${esc(Array.from(sesDiff.impactedPrds).join(", ") || "-")}</span>
          </div>
        </div>

        <!-- Session File-Level Traceable Diff Table -->
        <div class="box">
          <h2 class="sec-title">
            <span>区间文件与符号变更可追溯清单（${esc(sesDiff.sFrom.id)} → ${esc(sesDiff.sTo.id)} · 共 ${sesDiff.changedFiles.length} 个文件）</span>
            <span class="chip chip-neutral">+新增 ${sesDiff.addedCount} · ~修改 ${sesDiff.modCount} · -清理 ${sesDiff.delCount}</span>
          </h2>
          ${sesDiff.changedFiles.length ? `
          <div class="table-wrap">
            <table class="bp-table">
              <thead><tr><th class="nowrap">引入会话</th><th class="nowrap">变更类型</th><th>文件路径</th><th class="nowrap">行数变化</th><th>核心函数/类符号 (AST)</th><th class="nowrap">归属模块</th></tr></thead>
              <tbody>
                ${sesDiff.changedFiles.map(f => `
                  <tr>
                    <td data-label="引入会话" class="mono nowrap"><span class="chip chip-indigo">${esc(f.session_id)}</span></td>
                    <td data-label="变更类型" class="nowrap"><span class="chip ${f.code === 'A' ? 'chip-ok' : (f.code === 'D' ? 'chip-err' : 'chip-warn')}">${esc(f.status)}</span></td>
                    <td data-label="文件路径"><button class="file-link" data-open-file="${esc(f.path)}">${esc(f.path)}</button></td>
                    <td data-label="行数变化" class="mono nowrap">${esc(f.deltaLines)}</td>
                    <td data-label="核心符号" class="mono">${esc((f.symbols || []).join(", ") || "-")}</td>
                    <td data-label="归属模块" class="nowrap">${(f.code_ids || []).map(cid => `<span class="chip chip-neutral chip-click" data-jump-node="${esc(cid)}">${esc(cid)}</span>`).join(" ") || '<span class="chip chip-err">未映射</span>'}</td>
                  </tr>
                `).join("")}
              </tbody>
            </table>
          </div>` : `<p style="color:var(--muted);margin:0;">所选两个会话快照之间无业务文件差异。</p>`}
        </div>

        <!-- Live workspace changes with focus-scope compliance (PATH-03) -->
        <div class="box ${(aud.changed_files || []).some(f => f.in_focus_scope === false) ? 'box-top-err' : ''}">
          <h2 class="sec-title">
            <span>当前工作区实盘变更（live_audit.changed_files · 共 ${(aud.changed_files || []).length} 个文件）</span>
            <span class="chip chip-neutral">focus: ${esc((st.current_focus || {}).active_summary || '未认领')}</span>
          </h2>
          ${(aud.changed_files || []).length ? `
          <div class="table-wrap">
            <table class="bp-table">
              <thead><tr><th>路径</th><th class="nowrap">状态</th><th class="nowrap">+/- 行数</th><th class="nowrap">归属模块</th><th class="nowrap">焦点范围</th></tr></thead>
              <tbody>
                ${(aud.changed_files || []).map(f => `
                  <tr>
                    <td data-label="路径">
                      <button class="file-link" data-open-file="${esc(f.path)}" data-source-line="1">${esc(f.path)}</button>
                      ${f.diff_hunk ? `<details class="inline-diff"><summary>展开 Unified Diff</summary><pre class="code-block">${esc(f.diff_hunk)}</pre></details>` : ""}
                    </td>
                    <td data-label="状态" class="nowrap"><span class="chip ${f.status === 'A' ? 'chip-ok' : (f.status === 'D' ? 'chip-err' : 'chip-warn')}">${esc(f.status)}</span></td>
                    <td data-label="+/- 行数" class="mono nowrap">+${esc(f.additions == null ? 0 : f.additions)} / -${esc(f.deletions == null ? 0 : f.deletions)}</td>
                    <td data-label="归属模块" class="nowrap">${(f.mapped_code_ids || []).map(cid => `<span class="chip chip-neutral chip-click" data-jump-node="${esc(cid)}">${esc(cid)}</span>`).join(" ") || '<span class="chip chip-err">未映射</span>'}</td>
                    <td data-label="焦点范围" class="nowrap">${f.in_focus_scope === false ? '<span class="scope-out">✗ 焦点外越界</span>' : '<span class="scope-in">✓ 焦点内</span>'}</td>
                  </tr>
                `).join("")}
              </tbody>
            </table>
          </div>` : `<p style="color:var(--muted);margin:0;">当前工作区与基线快照无文件变更（干净状态）。</p>`}
        </div>

        <div class="box ${(aud.orphan_files || []).length ? 'box-top-err' : 'box-top-ok'}">
          <h2 class="sec-title">
            <span>孤儿源码文件清单（未被任何 CD 模块 owned_paths 认领）</span>
            <span class="chip ${(aud.orphan_files || []).length ? 'chip-err' : 'chip-ok'}">${(aud.orphan_files || []).length} 个</span>
          </h2>
          ${(aud.orphan_files || []).length
            ? `<ul class="kv-list">${(aud.orphan_files || []).map(function (p) { return `<li><span class="mono">${esc(p)}</span> <button class="file-link" data-open-file="${esc(p)}" data-source-line="1">打开源码</button></li>`; }).join("")}</ul>`
            : `<p style="color:var(--muted);margin:0;">全部源码文件均已映射到代码模块，无孤儿文件。</p>`}
        </div>

        <!-- Current Live Usage Logic Verdict & 8-Gate Compliance -->
        <div class="split-2">
          <div class="box ${uVerdict === 'UNAPPROVED_USAGE_DRIFT' ? 'box-top-err' : 'box-top-ok'}">
            <h2 class="sec-title">
              <span>当前产品使用逻辑裁决</span>
              <span class="chip ${statusChipClass(uVerdict)}">${esc(uVerdict)}</span>
            </h2>
            <p style="font-weight:700;margin:0 0 6px;">${esc(aud.usage_logic_verdict_label || uVerdict)}</p>
            <ul style="margin:0;padding-left:18px;font-size:12.8px;">
              ${(aud.usage_logic_details || []).map(d => `<li>${esc(d)}</li>`).join("")}
            </ul>
          </div>

          <div class="box ${pVerdict === 'NON_COMPLIANT_DRIFT_BLOCKED' ? 'box-top-err' : (pVerdict === 'WARN_NEEDS_SYNC' ? 'box-top-warn' : 'box-top-ok')}">
            <h2 class="sec-title">
              <span>当前工作路径 8 关门禁总评</span>
              <span class="chip ${statusChipClass(pVerdict)}">${esc((aud.gate_counts || {}).pass || 0)}/${esc((aud.gate_counts || {}).total || 8)} PASS</span>
            </h2>
            <p style="font-weight:700;margin:0 0 6px;">${esc(aud.path_compliance_verdict_label || pVerdict)}</p>
            <p style="font-size:12.5px;color:var(--muted);margin:0;">孤儿源码文件：<strong>${(aud.orphan_files || []).length}</strong> 个</p>
          </div>
        </div>

        <div class="box gate-pipeline">
          <h2 class="sec-title">8 项工程工作路径门禁明细（PATH-01 ~ PATH-08）</h2>
          <div class="table-wrap">
            <table class="bp-table">
              <thead><tr><th class="nowrap">门禁</th><th class="nowrap">检查项</th><th class="nowrap">结果</th><th>核验依据与处理建议</th></tr></thead>
              <tbody>
                ${gates.map(g => `
                  <tr>
                    <td data-label="门禁" class="mono nowrap"><strong>${esc(g.id)}</strong></td>
                    <td data-label="检查项" class="nowrap"><strong>${esc(g.name)}</strong></td>
                    <td data-label="结果" class="nowrap"><span class="chip ${statusChipClass(g.status)}">${esc(g.status)}</span></td>
                    <td data-label="核验依据">
                      ${esc(g.detail)}
                      ${g.id === "PATH-07" ? `<div style="margin-top:5px;font-size:12px;color:var(--err);">待重验节点：<span class="mono">${esc(staleEntries().map(function (entry) { return entry.id; }).join(", ") || "无")}</span> ｜ 对应测试锚点：<span class="mono">${esc(staleAnchorsText() || "无")}</span> ｜ 实测已验真率：<strong>${esc(aud.honest_verified_pct == null ? "—" : aud.honest_verified_pct + "%")}</strong> ｜ 代码树指纹：<span class="mono">${esc(aud.code_tree_sha256 || "—")}</span></div>` : ""}
                    </td>
                  </tr>
                `).join("")}
              </tbody>
            </table>
          </div>
        </div>
      `;
    }

    function vaultStateFallback(id, isPrompt) {
      const st = BUNDLE.state || {};
      const pool = isPrompt ? (st.prompts || []) : (st.workflows || []);
      return pool.find(function (x) { return x.id === id; }) || {};
    }

    function vaultHaystack(item) {
      const parts = [
        item.id, item.title, item.design_rationale,
        item.source_path, (item.source_anchor || {}).path, item.symbol,
      ];
      (item.invariants || []).forEach(function (x) { parts.push(x); });
      (item.must_keep_invariants || []).forEach(function (x) { parts.push(x); });
      return parts.filter(Boolean).join(" ").toLowerCase();
    }

    function vaultHistoryHtml(report, isPrompt) {
      const fallback = vaultStateFallback(report.id, isPrompt);
      const histRaw = (report.history && report.history.length) ? report.history : (fallback.history || []);
      const hist = Array.isArray(histRaw) ? histRaw : [];
      if (!hist.length) return '<span style="font-size:12px;color:var(--muted);">暂无历史版本快照</span>';
      const selected = UI_STATE.historySel[report.id] == null ? (hist.length - 1) : UI_STATE.historySel[report.id];
      const idx = Math.max(0, Math.min(hist.length - 1, Number(selected) || 0));
      const snapshot = hist[idx] || {};
      const options = hist.map(function (h, i) {
        const ver = (h && h.version != null) ? h.version : (i + 1);
        return '<option value="' + i + '"' + (i === idx ? " selected" : "") + ">v" + esc(String(ver)) +
          ((h && h.created_at) ? (" · " + esc(h.created_at)) : "") + "</option>";
      }).join("");
      const prevLines = JSON.stringify(snapshot, null, 2).split("\n");
      const currLines = JSON.stringify(fallback, null, 2).split("\n");
      const prevSet = new Set(prevLines);
      const currSet = new Set(currLines);
      const diffLines = [];
      prevLines.forEach(function (line) { if (!currSet.has(line)) diffLines.push("- " + line); });
      currLines.forEach(function (line) { if (!prevSet.has(line)) diffLines.push("+ " + line); });
      const diffText = diffLines.length ? diffLines.join("\n") : "（所选历史快照与当前版本无字段差异）";
      return '<div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-bottom:6px;">' +
        '<span style="font-size:12px;font-weight:700;color:var(--muted);">历史版本对比：</span>' +
        '<select class="history-select" data-vault-history="' + esc(report.id) + '">' + options + "</select>" +
        '<span class="chip chip-neutral">历史快照 v' + esc(String((snapshot && snapshot.version != null) ? snapshot.version : (idx + 1))) + " ↔ 当前版本</span>" +
        "</div>" +
        '<div style="font-size:12px;color:var(--muted);margin-bottom:4px;">逐行字段/步骤差异（- 历史快照 ／ + 当前版本）：</div>' +
        '<pre class="code-block history-diff" style="max-height:220px;">' + esc(diffText) + "</pre>";
    }

    function vaultDiffHtml(report, canonicalText) {
      const rows = report.side_by_side_diff || [];
      if (report.live_status === "MATCHED_BASELINE" && !rows.length) {
        return '<div class="diff-consistent">✅ 基线与实盘 100% 一致（逐行 SHA-256 对拍通过）。' +
          (canonicalText ? '<details style="margin-top:6px;"><summary style="cursor:pointer;font-weight:700;">展开查看基准全文</summary><pre class="code-block">' + esc(canonicalText) + "</pre></details>" : "") +
          "</div>";
      }
      if (rows.length) return sideBySideDiffHtml(rows);
      if (report.diff_text || report.unified_diff) {
        return '<pre class="code-block">' + esc(report.diff_text || report.unified_diff) + "</pre>";
      }
      return '<div style="font-size:12.3px;color:var(--muted);">暂无逐行差异数据（实盘与基线为文本外匹配模式）。</div>';
    }

    function wfStepsTable(w) {
      const steps = Array.isArray(w.steps) ? w.steps : [];
      if (!steps.length) {
        return '<div style="font-size:12.3px;color:var(--muted);margin:8px 0;">该工作流尚未登记分阶段步骤（WF.steps）。</div>';
      }
      const rows = steps.map(function (s, idx) {
        const anc = (s.code_anchor && typeof s.code_anchor === "object") ? s.code_anchor : (s.source_anchor || {});
        const anchorText = typeof s.code_anchor === "string"
          ? s.code_anchor
          : [anc.path, anc.symbol || anc.marker, anc.line_start || anc.line].filter(Boolean).join(" · ");
        return `<tr>
          <td class="mono nowrap">${esc(s.seq == null ? (idx + 1) : s.seq)}</td>
          <td class="nowrap">${esc(s.stage || s.phase || s.name || "-")}</td>
          <td class="nowrap">${esc(s.actor || "-")}</td>
          <td>${esc(s.action || s.title || "-")}</td>
          <td><strong>${esc(s.guard || s.stage_guard || "-")}</strong></td>
          <td>${esc(s.on_fail || s.on_failure || "-")}</td>
          <td class="mono">${esc(anchorText || "-")}</td>
        </tr>`;
      }).join("");
      return `<div class="table-wrap" style="margin:8px 0;">
        <table class="bp-table wf-steps-table">
          <thead><tr><th class="nowrap">序号</th><th class="nowrap">阶段</th><th class="nowrap">执行方</th><th>动作</th><th>Guard 守卫</th><th>On-Fail 失败分支</th><th>代码锚点</th></tr></thead>
          <tbody>${rows}</tbody>
        </table>
      </div>`;
    }

    function renderVaultTab() {
      const f = BUNDLE.forensics || { workflows: [], prompts: [] };
      const q = (UI_STATE.vaultQuery || "").trim().toLowerCase();
      const driftOnly = Boolean(UI_STATE.vaultDriftOnly);
      const wfs = (f.workflows || []).filter(function (w) {
        if (driftOnly && w.live_status === "MATCHED_BASELINE") return false;
        return !q || vaultHaystack(w).indexOf(q) >= 0;
      });
      const prms = (f.prompts || []).filter(function (p) {
        if (driftOnly && p.live_status === "MATCHED_BASELINE") return false;
        return !q || vaultHaystack(p).indexOf(q) >= 0;
      });

      function wfCard(w) {
        const canonicalText = w.canonical_source_excerpt || vaultStateFallback(w.id, false).canonical_source_excerpt || "";
        const anc = w.source_anchor || {};
        return `
          <div class="box ${w.live_status === 'MATCHED_BASELINE' ? '' : 'box-top-err'}" id="vault-card-${esc(w.id)}">
            <h3 class="sec-title">
              <span><span class="mono">${esc(w.id)}</span> · ${esc(w.title)}（v${w.version}）</span>
              <span class="chip ${statusChipClass(w.live_status)}">${esc(w.live_status)}</span>
            </h3>
            <ul class="kv-list" style="margin-bottom:10px;">
              <li><span class="kv-key">触发条件</span>${esc(w.trigger || '-')}</li>
              <li><span class="kv-key">当初设计初衷</span>${esc(w.design_rationale || '-')}</li>
              <li><span class="kv-key">源码锚点</span>${anc.path ? `<button class="file-link" data-open-file="${esc(anc.path)}">${esc(anc.path)}</button>` : "-"} ${w.symbol ? `<span class="mono">${esc(w.symbol)}</span>` : ""} ${w.line_start ? `<span class="mono">L${esc(w.line_start)}</span>` : ""}</li>
              <li><span class="kv-key">不可违反不变量</span>${esc((w.invariants || []).join(" ； ") || "-")}</li>
              <li><span class="kv-key">实时对拍诊断</span><strong>${esc(w.diagnosis)}</strong></li>
            </ul>
            <div style="font-weight:700;font-size:12.8px;margin:8px 0 2px;">分阶段执行守卫表（WF.steps · 阶段 / 守卫 / 失败回退）：</div>
            ${wfStepsTable(w)}
            ${(w.extracted_text || "").trim() ? `<details class="extracted-source"><summary>展开提取源码 / 配套文档原文（extracted_text）</summary><pre class="code-block">${esc(w.extracted_text)}</pre></details>` : ""}
            <div style="font-weight:700;font-size:12.8px;margin-bottom:5px;">逐行双栏 Diff（基线 vs 实盘）：</div>
            ${vaultDiffHtml(w, canonicalText)}
            <div style="font-weight:700;font-size:12.8px;margin:12px 0 5px;">防复发典型反例：</div>
            ${antiRegressionTable(w.anti_regression_cases)}
            <div style="margin-top:10px;">${vaultHistoryHtml(w, false)}</div>
          </div>`;
      }

      function prmCard(p) {
        const fallback = vaultStateFallback(p.id, true);
        const canonicalText = p.canonical_text || fallback.canonical_text || "";
        return `
          <div class="box ${['LIVE_DRIFT_DETECTED', 'SOURCE_MISSING', 'SYMBOL_MISSING', 'SYNTAX_ERROR'].indexOf(p.live_status) >= 0 ? 'box-top-err' : ''}" id="vault-card-${esc(p.id)}">
            <h3 class="sec-title">
              <span><span class="mono">${esc(p.id)}</span> · ${esc(p.title)}（v${p.version}）</span>
              <span class="chip ${statusChipClass(p.live_status)}">${esc(p.live_status)}</span>
            </h3>
            <ul class="kv-list">
              <li><span class="kv-key">当初设计初衷</span>${esc(p.design_rationale || '-')}</li>
              <li>
                <span class="kv-key">源码绑定与哈希</span>
                ${p.source_path ? `<button class="file-link" data-open-file="${esc(p.source_path)}">${esc(p.source_path)}</button>` : "基线库托管"} ｜
                基线 SHA: <span class="mono">${esc((p.baseline_sha256 || "").slice(0, 12))}</span>
                ${p.live_sha256 ? ` ｜ 实盘 SHA: <span class="mono">${esc(p.live_sha256.slice(0, 12))}</span>` : ""}
              </li>
              <li><span class="kv-key">必须保留的不变量</span><span class="mono">${esc((p.must_keep_invariants || []).join(" · ") || "-")}</span></li>
              <li><span class="kv-key">禁止出现的危险模式</span><span class="mono" style="color:var(--err);">${esc((p.must_never_patterns || []).join(" · ") || "-")}</span></li>
              <li><span class="kv-key">缺失不变量</span>${esc((p.missing_invariants || []).join(" · ") || "无")} ｜ <span class="kv-key">命中禁用特征</span>${esc((p.triggered_forbidden || []).join(" · ") || "无")}</li>
              <li><span class="kv-key">输出契约 (output_contract)</span><span class="mono">${esc(p.output_contract || p.source_binding && p.source_binding.output_contract || "-")}</span></li>
              <li><span class="kv-key">实时对拍诊断</span><strong>${esc(p.diagnosis)}</strong></li>
            </ul>
            <div style="font-weight:700;font-size:12.8px;margin:8px 0 5px;">逐行双栏 Diff（基线 vs 实盘）：</div>
            ${vaultDiffHtml(p, canonicalText)}
            <div style="font-weight:700;font-size:12.8px;margin:12px 0 5px;">防复发典型反例：</div>
            ${antiRegressionTable(p.anti_regression_cases)}
            <div style="margin-top:10px;">${vaultHistoryHtml(p, true)}</div>
            <div style="margin-top:10px;display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap;">
              <span style="font-size:12px;font-weight:700;color:var(--muted);">权威基线提示词原文快照：</span>
              <span style="display:flex;gap:6px;flex-wrap:wrap;">
                <button class="btn" data-copy-prm="${esc(p.id)}">复制基线提示词</button>
                ${p.source_path ? `<button class="btn" data-open-file="${esc(p.source_path)}">查看基准原文</button>` : ""}
              </span>
            </div>
            <pre class="code-block">${esc(canonicalText)}</pre>
          </div>`;
      }

      return `
        <div class="box box-top-accent">
          <div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:10px;">
            <div>
              <strong>软件工作流程 (WF-*) 与系统提示词 (PRM-*) 参照排障库</strong>
              <div style="font-size:12.5px;color:var(--muted);">怀疑工作流或系统提示词出错时，在此核对「当初设计初衷 + 防复发反例 + 当前实盘源码哈希对拍」</div>
            </div>
            <div class="filter-row" style="margin-bottom:0;">
              <input type="search" class="search-input" id="vault-search" placeholder="搜索编号 / 标题 / 设计初衷 / 文件路径 / 符号 / 不变量…" value="${esc(UI_STATE.vaultQuery)}">
              <label style="display:inline-flex;align-items:center;gap:5px;font-size:12.5px;font-weight:700;color:var(--muted);white-space:nowrap;">
                <input type="checkbox" id="ref-filter-drift" ${driftOnly ? "checked" : ""}> 仅看漂移/告警
              </label>
            </div>
          </div>
        </div>

        <h2 class="sec-title">软件工作流程参照库（${wfs.length} 条）</h2>
        ${wfs.length ? wfs.map(wfCard).join("") : `<div class="box"><p style="color:var(--muted);margin:0;">未匹配到对应软件工作流记录。</p></div>`}

        <h2 class="sec-title" style="margin-top:16px;">系统提示词与 Agent 指令参照库（${prms.length} 条）</h2>
        ${prms.length ? prms.map(prmCard).join("") : `<div class="box"><p style="color:var(--muted);margin:0;">未匹配到对应系统提示词记录。</p></div>`}
      `;
    }

    function renderPamdDesk() {
      const pend = ((BUNDLE.state || {}).pending_amendments || []).filter(function (p) { return p && p.status === "pending"; });
      const writable = bridgeWritable();
      const cards = pend.map(function (p) {
        const preview = JSON.stringify(p.proposed_patch || {}, null, 2);
        const draftVal = (UI_STATE.drafts.pamd || {})[p.id] || "";
        return `
          <div class="pamd-card" data-pamd-id="${esc(p.id)}">
            <div class="pamd-head">
              <span class="mono"><strong>${esc(p.id)}</strong></span>
              <span class="chip chip-indigo">${esc(p.collection)}</span>
              <span class="mono">${esc(p.target_id)}</span>
              <span class="chip chip-warn">待审批</span>
            </div>
            <ul class="kv-list">
              <li><span class="kv-key">变更原因</span>${esc(p.reason || "-")}</li>
              <li><span class="kv-key">使用逻辑影响</span>${esc(p.usage_logic_impact || "-")}</li>
              <li><span class="kv-key">防回归检查</span>${esc(p.regression_check_notes || "-")}</li>
            </ul>
            <div class="pamd-diff-grid">
              <div><h4>修改前原字段值（当前基线）</h4><pre class="code-block pamd-before" style="max-height:180px;">${esc(pamdBeforeValue(p))}</pre></div>
              <div><h4>批准后新字段值（proposed_patch）</h4><pre class="code-block pamd-after" style="max-height:180px;">${esc(preview)}</pre></div>
            </div>
            <textarea class="pamd-comment" data-pamd-comment rows="2" placeholder="审批意见（驳回重做前必填）" ${writable ? "" : "readonly"}>${esc(draftVal)}</textarea>
            <div class="pamd-actions">
              ${writable
                ? `<button class="btn btn-primary" type="button" data-pamd-action="approve" data-pamd-id="${esc(p.id)}">批准升版定锁</button>
                   <button class="btn" type="button" data-pamd-action="reject" data-pamd-id="${esc(p.id)}">驳回重做</button>`
                : `<span class="chip chip-neutral">🔒 离线/MCP 只读：请到在线 127.0.0.1:18920 工作台审批</span>`}
            </div>
          </div>`;
      }).join("");
      return `
        <div class="box box-top-warn">
          <h2 class="sec-title">
            <span>待审受控变更单（PAMD-*）审批台</span>
            <span class="chip ${pend.length ? 'chip-warn' : 'chip-neutral'}">${pend.length} 待审</span>
          </h2>
          ${pend.length ? cards : `<p style="color:var(--muted);margin:0;">当前没有待审受控变更单。</p>`}
          ${writable ? "" : `<div class="readonly-hint">${esc(readonlyHintText())}</div>`}
        </div>`;
    }

    function renderAnnGovernance() {
      const st = BUNDLE.state || {};
      const anns = st.annotations || [];
      const writable = bridgeWritable();
      const rows = anns.map(function (a) {
        const active = a.active !== false;
        const toggle = writable
          ? `<button class="btn" type="button" data-ann-toggle="${esc(a.id)}" data-ann-active="${active ? "false" : "true"}">${active ? "归档" : "恢复"}</button>`
          : "";
        return `<tr>
          <td data-label="批注 ID" class="mono nowrap"><strong>${esc(a.id)}</strong></td>
          <td data-label="目标" class="mono nowrap">${esc(a.target_id || "GLOBAL")}</td>
          <td data-label="严重度" class="nowrap"><span class="chip ${a.severity === 'must_obey' ? 'chip-err' : 'chip-neutral'}">${esc(a.severity || "note")}</span></td>
          <td data-label="内容">${esc(a.content || "")}</td>
          <td data-label="状态" class="nowrap"><span class="chip ${active ? 'chip-ok' : 'chip-neutral'}">${active ? "生效" : "已归档"}</span></td>
          <td data-label="操作" class="nowrap">${toggle}</td>
        </tr>`;
      }).join("");
      const draft = (UI_STATE.drafts.ann || {}).GLOBAL || {};
      const targets = ["GLOBAL", "product_design_philosophy"]
        .concat((st.product_nodes || []).map(x => x.id))
        .concat((st.function_nodes || []).map(x => x.id))
        .concat((st.code_nodes || []).map(x => x.id))
        .concat((st.workflows || []).map(x => x.id))
        .concat((st.prompts || []).map(x => x.id));
      return `
        <div class="box">
          <h2 class="sec-title">
            <span>人工批注（ANN-*）治理区</span>
            <span class="chip chip-neutral">${anns.length} 条</span>
          </h2>
          ${anns.length ? `
          <div class="table-wrap">
            <table class="bp-table">
              <thead><tr><th class="nowrap">批注 ID</th><th class="nowrap">目标</th><th class="nowrap">严重度</th><th>内容</th><th class="nowrap">状态</th><th class="nowrap">归档切换</th></tr></thead>
              <tbody>${rows}</tbody>
            </table>
          </div>` : `<p style="color:var(--muted);margin:0;">尚未登记人工批注。</p>`}
          ${writable ? `
          <form class="annotation-form" data-ann-target="GLOBAL">
            <div style="font-weight:700;font-size:12.5px;">新增人工批注</div>
            <div style="display:flex;flex-wrap:wrap;gap:8px;">
              <select id="ann-severity" data-ann-severity aria-label="批注严重度" style="max-width:230px;">
                <option value="must_obey" ${(draft.severity || "must_obey") === "must_obey" ? "selected" : ""}>must_obey · 必须遵守</option>
                <option value="note" ${draft.severity === "note" ? "selected" : ""}>note · 备注提示</option>
              </select>
              <select data-ann-target-select aria-label="批注目标" style="max-width:260px;">
                ${targets.map(function (t) { return '<option value="' + esc(t) + '">' + esc(t) + "</option>"; }).join("")}
              </select>
            </div>
            <textarea data-ann-content rows="2" placeholder="填写必须落实的人工约束…">${esc(draft.content || "")}</textarea>
            <div><button class="btn btn-primary" type="submit">提交批注</button></div>
          </form>` : `<div class="readonly-hint">${esc(readonlyHintText())}</div>`}
        </div>`;
    }

    function renderDocsTab() {
      const st = BUNDLE.state;
      const bnds = st.boundaries || [];
      const amds = st.amendments || [];
      const evds = st.evidence || [];

      return `
        ${renderPamdDesk()}
        ${renderAnnGovernance()}

        <div class="box box-top-err">
          <h2 class="sec-title">最高基线禁区红线与非目标边界（Boundaries · BND-*）</h2>
          ${bnds.length ? `
          <div class="table-wrap">
            <table class="bp-table">
              <thead><tr><th class="nowrap">ID</th><th class="nowrap">类别</th><th>严禁越界规则</th><th>设立理由</th></tr></thead>
              <tbody>
                ${bnds.map(b => `
                  <tr>
                    <td data-label="ID" class="mono nowrap"><strong>${esc(b.id)}</strong></td>
                    <td data-label="类别" class="mono nowrap">${esc(b.category || 'scope')}</td>
                    <td data-label="严禁越界规则"><strong>${esc(b.rule || b.title)}</strong></td>
                    <td data-label="设立理由">${esc(b.rationale || "-")}</td>
                  </tr>
                `).join("")}
              </tbody>
            </table>
          </div>` : `<p style="color:var(--muted);margin:0;">尚未登记禁区红线。</p>`}
        </div>

        <div class="box">
          <h2 class="sec-title">受控设计变更单历史（Amendments · AMD-* · 共 ${amds.length} 条）</h2>
          ${amds.length ? `
          <div class="table-wrap">
            <table class="bp-table">
              <thead><tr><th>单号</th><th>版本升级</th><th>变更对象</th><th>设计演进原因</th><th>使用逻辑影响</th></tr></thead>
              <tbody>
                ${amds.map(a => `
                  <tr>
                    <td data-label="单号" class="mono"><strong>${esc(a.id)}</strong></td>
                    <td data-label="版本升级" class="mono">${esc(a.baseline_version_from)} → ${esc(a.baseline_version_to)}</td>
                    <td data-label="变更对象" class="mono">${esc((a.target_ids || []).join(", "))}</td>
                    <td data-label="设计演进原因">${esc(a.reason)}</td>
                    <td data-label="使用逻辑影响">${esc(a.usage_logic_impact)}</td>
                  </tr>
                `).join("")}
              </tbody>
            </table>
          </div>` : `<p style="color:var(--muted);margin:0;">当前版本暂无已归档设计变更单（后续调整设计思路经严审拍板后自动归档于此）。</p>`}
        </div>

        <div class="box">
          <h2 class="sec-title">代码·功能·产品三线实测证据台账（Evidence · EVD-* · 共 ${evds.length} 条）</h2>
          ${evds.length ? `
          <div class="table-wrap">
            <table class="bp-table">
              <thead><tr><th class="nowrap">证据 ID</th><th class="nowrap">轨道</th><th>覆盖节点</th><th>实测命令与结论摘要</th><th class="nowrap">保鲜状态</th><th class="nowrap">状态</th></tr></thead>
              <tbody>
                ${evds.slice().reverse().map(e => {
                  const staleIds = staleEntries().map(function (entry) { return entry.id; });
                  const stale = (e.target_ids || []).some(function (id) { return staleIds.indexOf(String(id)) >= 0; });
                  return `
                  <tr>
                    <td data-label="证据 ID" class="mono nowrap"><strong>${esc(e.id)}</strong></td>
                    <td data-label="轨道" class="nowrap"><span class="chip chip-indigo">${esc(e.track)}</span></td>
                    <td data-label="覆盖节点" class="mono">${esc((e.target_ids || []).join(", "))}</td>
                    <td data-label="实测结论"><div><code class="mono">${esc(e.command_or_method)}</code></div><div style="color:var(--muted);margin-top:2px;">${esc(e.result_summary)}</div></td>
                    <td data-label="保鲜状态" class="nowrap"><span class="chip ${stale ? 'chip-err' : 'chip-ok'}">${stale ? '待重验↻' : 'FRESH'}</span></td>
                    <td data-label="状态" class="nowrap"><span class="chip ${e.passed ? 'chip-ok' : 'chip-err'}">${e.passed ? 'PASS' : 'FAIL'}</span></td>
                  </tr>`;
                }).join("")}
              </tbody>
            </table>
          </div>` : `<p style="color:var(--muted);margin:0;">尚未登记验证证据。</p>`}
        </div>
      `;
    }

    function renderProgressCell(title, dimObj) {
      const vPct = Math.min(100, dimObj.verified_pct || 0);
      const iPct = Math.max(0, Math.min(100 - vPct, (dimObj.implemented_or_verified_pct || 0) - vPct));
      const aPct = Math.max(0, Math.min(100 - vPct - iPct, (dimObj.score_pct || 0) - vPct - iPct));
      return `
        <div class="prog-cell">
          <div class="prog-head">
            <span>${esc(title)}</span>
            <strong class="mono">${dimObj.score_pct || 0}% <span style="font-weight:400;color:var(--muted);font-size:11px;">(验真 ${vPct}%)</span></strong>
          </div>
          <div class="bar-track">
            <div class="bar-seg-verified" style="width:${vPct}%"></div>
            <div class="bar-seg-impl" style="width:${iPct}%"></div>
            <div class="bar-seg-active" style="width:${aPct}%"></div>
          </div>
        </div>`;
    }


    /* -------- Draft / focus / scroll snapshot so SSE re-renders never eat input -------- */
    function captureRenderSnapshot() {
      const snap = { scrollY: window.scrollY || 0, focus: null };
      document.querySelectorAll("[data-pamd-comment]").forEach(function (el) {
        const card = el.closest("[data-pamd-id]");
        const pid = card ? card.getAttribute("data-pamd-id") : "";
        if (pid) UI_STATE.drafts.pamd[pid] = el.value;
      });
      document.querySelectorAll(".annotation-form").forEach(function (form) {
        const target = form.getAttribute("data-ann-target") || "GLOBAL";
        const sev = form.querySelector("[data-ann-severity], #ann-severity");
        const content = form.querySelector("[data-ann-content]");
        UI_STATE.drafts.ann[target] = {
          severity: sev ? sev.value : "must_obey",
          content: content ? content.value : ""
        };
      });
      const ae = document.activeElement;
      if (ae && ae !== document.body && ae.tagName) {
        const card = ae.closest ? ae.closest("[data-pamd-id]") : null;
        const form = ae.closest ? ae.closest(".annotation-form") : null;
        snap.focus = {
          id: ae.id || "",
          pamd: card ? card.getAttribute("data-pamd-id") : "",
          ann: form ? (form.getAttribute("data-ann-target") || "GLOBAL") : "",
          start: (typeof ae.selectionStart === "number") ? ae.selectionStart : null,
          end: (typeof ae.selectionEnd === "number") ? ae.selectionEnd : null
        };
      }
      return snap;
    }

    function findPamdComment(pid) {
      const cards = document.querySelectorAll("[data-pamd-id]");
      for (let i = 0; i < cards.length; i++) {
        if (cards[i].getAttribute("data-pamd-id") === pid) return cards[i].querySelector("[data-pamd-comment]");
      }
      return null;
    }

    function findAnnForm(target) {
      const forms = document.querySelectorAll(".annotation-form");
      for (let i = 0; i < forms.length; i++) {
        if ((forms[i].getAttribute("data-ann-target") || "GLOBAL") === target) return forms[i];
      }
      return null;
    }

    function restoreRenderSnapshot(snap) {
      if (!snap) return;
      document.querySelectorAll("[data-pamd-comment]").forEach(function (el) {
        const card = el.closest("[data-pamd-id]");
        const pid = card ? card.getAttribute("data-pamd-id") : "";
        if (pid && Object.prototype.hasOwnProperty.call(UI_STATE.drafts.pamd, pid)) el.value = UI_STATE.drafts.pamd[pid];
      });
      document.querySelectorAll(".annotation-form").forEach(function (form) {
        const target = form.getAttribute("data-ann-target") || "GLOBAL";
        const draft = UI_STATE.drafts.ann[target];
        if (!draft) return;
        const sev = form.querySelector("[data-ann-severity], #ann-severity");
        const content = form.querySelector("[data-ann-content]");
        if (sev) sev.value = draft.severity || "must_obey";
        if (content) content.value = draft.content || "";
      });
      let targetEl = null;
      if (snap.focus) {
        if (snap.focus.id) targetEl = document.getElementById(snap.focus.id);
        if (!targetEl && snap.focus.pamd) targetEl = findPamdComment(snap.focus.pamd);
        if (!targetEl && snap.focus.ann) {
          const form = findAnnForm(snap.focus.ann);
          if (form) targetEl = form.querySelector("[data-ann-content]");
        }
        if (targetEl && typeof targetEl.focus === "function") {
          try {
            targetEl.focus({ preventScroll: true });
            if (snap.focus.start != null && typeof targetEl.setSelectionRange === "function") {
              targetEl.setSelectionRange(snap.focus.start, snap.focus.end == null ? snap.focus.start : snap.focus.end);
            }
          } catch (_) { /* focus may be impossible for hidden panes */ }
        }
      }
      try { window.scrollTo(0, snap.scrollY || 0); } catch (_) { /* ignore */ }
    }

    function renderApp() {
      if (BUNDLE && BUNDLE.initialized) {
        const pname = (((BUNDLE.state || {}).meta || {}).project_name) || "AnchorLine";
        document.title = pname + " · AnchorLine 基线工作台";
      }
      const rootEl = document.getElementById("app-root");
      if (!BUNDLE || !BUNDLE.initialized) {
        rootEl.innerHTML = renderUninit();
        return;
      }
      const st = BUNDLE.state;
      const meta = st.meta || {};
      const lock = meta.baseline_lock || {};
      const m = BUNDLE.metrics;
      const aud = BUNDLE.live_audit || {};

      const overallDim = {
        score_pct: m.overall_pct,
        verified_pct: aud.honest_verified_pct != null ? aud.honest_verified_pct : m.overall_verified_pct,
        implemented_or_verified_pct: m.overall_implemented_pct,
      };

      const primaryTabs = [
        ["triage", "🎯 1. 作战总览 · 本轮重点审核台"],
        ["architecture", "🗺️ 2. 架构全景画布"],
      ];
      const ledgerTabs = [
        ["roadmap", "主线进度与航向"],
        ["coupling", "产品设计思路与三维耦合"],
        ["audit", "改动冲击与 Session 追溯"],
        ["vault", "参照排障库"],
        ["docs", "红线·变更单·证据"],
      ];
      const ledgerActive = ledgerTabs.some(function (x) { return x[0] === UI_STATE.activeTab; });
      const triageT = triageCollect();
      const triageAttention = triageT.pending.length + triageT.outOfFocus.length + triageT.gateFails.length +
        triageT.inFocus.filter(function (f) { return !UI_STATE.reviewedKeys["file:" + f.path]; }).length +
        triageT.stale.filter(function (entry) { return !UI_STATE.reviewedKeys[staleReviewKey(entry)]; }).length;
      primaryTabs[0][1] = primaryTabs[0][1] + (triageAttention ? "（" + triageAttention + "）" : "（0）");
      if (UI_STATE.spotlightMode) primaryTabs[1][1] = primaryTabs[1][1] + " 🔦";

      let bodyHtml = "";
      if (UI_STATE.activeTab === "triage") bodyHtml = renderTriageTab();
      else if (UI_STATE.activeTab === "architecture") bodyHtml = renderArchitectureTab();
      else if (UI_STATE.activeTab === "roadmap") bodyHtml = renderRoadmapTab();
      else if (UI_STATE.activeTab === "coupling") bodyHtml = renderCouplingTab();
      else if (UI_STATE.activeTab === "audit") bodyHtml = renderAuditTab();
      else if (UI_STATE.activeTab === "vault") bodyHtml = renderVaultTab();
      else bodyHtml = renderDocsTab();

      const snap = captureRenderSnapshot();
      rootEl.innerHTML = `
        <header class="topbar">
          <div class="topbar-head">
            <div class="brand-row">
              <h1>${esc(meta.project_name || "AnchorLine Project")}</h1>
              <span class="chip ${lock.locked ? 'chip-accent' : 'chip-warn'}">${lock.locked ? 'LOCKED ' + esc(meta.baseline_version) : 'DRAFT ' + esc(meta.baseline_version)}</span>
              <span class="chip chip-neutral">r${esc(meta.revision || 1)} · SHA ${(BUNDLE.source_sha256 || "").slice(0, 8)}</span>
              <span class="chip ${statusChipClass(aud.path_compliance_verdict || 'COMPLIANT')}">${esc(aud.path_compliance_verdict || 'COMPLIANT')}</span>
            </div>
            <div class="top-actions">
              <button class="btn btn-primary" id="btn-live-audit">刷新实时状态</button>
              <button class="btn" id="btn-open-hub" ${window.__AL_WB_BRIDGE__ && window.__AL_WB_BRIDGE__.mode === "hub" ? "hidden" : ""}>本地大屏</button>
              <button class="btn" id="btn-toggle-theme">切换明暗</button>
            </div>
          </div>
          <div style="font-size:12.3px;color:var(--muted);padding-top:7px;">${esc(meta.one_liner || "")}</div>
          <div style="font-size:11.5px;font-weight:700;color:var(--muted);padding-top:8px;">四轨双刻度诚实进度（实现推进 vs 三线实测已验真）</div>
          <div class="progress-strip">
            ${renderProgressCell("项目综合进度", overallDim)}
            ${renderProgressCell("产品使用逻辑 (PRD)", m.dimensions.product)}
            ${renderProgressCell("功能与编排契约 (FN)", m.dimensions.function)}
            ${renderProgressCell("代码模块与门禁 (CD)", m.dimensions.code)}
          </div>
        </header>

        <nav class="nav-tabs nav-primary" role="tablist" aria-label="审核焦点驱动三视角">
          ${primaryTabs.map(([tid, tlabel]) => `<button class="tab-btn ${UI_STATE.activeTab === tid ? 'active' : ''}" data-tab="${tid}" role="tab">${esc(tlabel)}</button>`).join("")}
          <button class="tab-btn ${ledgerActive ? 'active' : ''}" type="button" data-main-ledger="1" role="tab" aria-selected="${ledgerActive ? "true" : "false"}">📚 3. 全量基线底账</button>
        </nav>
        <nav class="nav-tabs nav-ledger" id="ledger-nav" role="tablist" aria-label="数据主线台账" ${ledgerActive ? "" : 'hidden style="display:none;"'}>
          ${ledgerTabs.map(([tid, tlabel]) => `<button class="tab-btn ${UI_STATE.activeTab === tid ? 'active' : ''}" data-tab="${tid}" role="tab">${esc(tlabel)}</button>`).join("")}
        </nav>

        <main>${bodyHtml}</main>
      `;

      bindEvents();
      if (UI_STATE.activeTab === "architecture") {
        bindCanvasViewportEvents();
        applySpotlightDimming();
      }
      updateSourceDrawer();
      restoreRenderSnapshot(snap);
    }

    function bindEvents() {
      document.querySelectorAll("[data-tab]").forEach(btn => {
        btn.onclick = () => {
          const nextTab = btn.getAttribute("data-tab");
          if (UI_STATE.activeTab === "architecture" && nextTab !== "architecture") {
            if (window._alCanvasCleanup) {
              try { window._alCanvasCleanup(); } catch (_) {}
              window._alCanvasCleanup = null;
            }
          }
          if (nextTab === "architecture" && UI_STATE.activeTab !== "architecture") {
            // Same project + same diagram kind already fitted -> keep the user's zoom/pan.
            UI_STATE.needsAutoFit = UI_STATE.lastFitKey !== diagramFitKey();
          }
          UI_STATE.activeTab = nextTab;
          renderApp();
        };
      });
      document.querySelectorAll("[data-main-ledger]").forEach(btn => {
        btn.onclick = () => {
          if (UI_STATE.activeTab === "architecture" && window._alCanvasCleanup) {
            try { window._alCanvasCleanup(); } catch (_) {}
            window._alCanvasCleanup = null;
          }
          UI_STATE.activeTab = "roadmap";
          renderApp();
        };
      });
      document.querySelectorAll("[data-review-card]").forEach(card => {
        card.onclick = (ev) => {
          if (ev.target && ev.target.closest && ev.target.closest("button,textarea,select,input,a,label,summary")) return;
          UI_STATE.triageSelectedKey = card.getAttribute("data-review-key") || "";
          renderApp();
        };
      });
      document.querySelectorAll("[data-review-toggle]").forEach(box => {
        box.onclick = (ev) => {
          ev.stopPropagation();
          const key = box.getAttribute("data-review-toggle") || "";
          if (key) UI_STATE.reviewedKeys[key] = Boolean(box.checked);
          renderApp();
        };
      });
      document.querySelectorAll("[data-triage-jump-arch]").forEach(btn => {
        btn.onclick = (ev) => {
          ev.preventDefault();
          ev.stopPropagation();
          UI_STATE.activeTab = "architecture";
          UI_STATE.spotlightMode = true;
          UI_STATE.needsAutoFit = UI_STATE.lastFitKey !== diagramFitKey();
          renderApp();
        };
      });
      document.querySelectorAll("[data-triage-action]").forEach(btn => {
        btn.onclick = (ev) => {
          ev.preventDefault();
          ev.stopPropagation();
          const act = btn.getAttribute("data-triage-action") || "";
          if (act === "quick-ann") {
            UI_STATE.triageQuickAnnOpen = !UI_STATE.triageQuickAnnOpen;
            renderApp();
            return;
          }
          if (act === "open-arch") {
            UI_STATE.activeTab = "architecture";
            UI_STATE.spotlightMode = false;
            UI_STATE.needsAutoFit = UI_STATE.lastFitKey !== diagramFitKey();
            renderApp();
            return;
          }
          if (act === "open-roadmap") {
            UI_STATE.activeTab = "roadmap";
            renderApp();
            return;
          }
          if (act === "open-coupling") {
            UI_STATE.activeTab = "coupling";
            renderApp();
            return;
          }
          if (act === "open-mission") {
            const panel = document.getElementById("triage-mission-collapse");
            if (panel) {
              panel.open = true;
              panel.scrollIntoView({ behavior: "smooth", block: "start" });
            }
          }
        };
      });
      document.querySelectorAll("[data-close-quick-ann]").forEach(btn => {
        btn.onclick = (ev) => {
          ev.preventDefault();
          UI_STATE.triageQuickAnnOpen = false;
          renderApp();
        };
      });
      const btnSpotlight = document.getElementById("btn-spotlight-toggle");
      if (btnSpotlight) {
        btnSpotlight.onclick = (ev) => {
          ev.preventDefault();
          UI_STATE.spotlightMode = !UI_STATE.spotlightMode;
          renderApp();
        };
      }
      const liveSelect = document.getElementById("live-session-select");
      if (liveSelect) {
        liveSelect.onchange = () => {
          UI_STATE.liveSessionId = String(liveSelect.value || "");
          UI_STATE.liveSessionSpotlight = true;
          renderApp();
        };
      }
      const btnLiveSpotlight = document.getElementById("btn-live-session-spotlight");
      if (btnLiveSpotlight) {
        btnLiveSpotlight.onclick = (ev) => {
          ev.preventDefault();
          UI_STATE.liveSessionSpotlight = !UI_STATE.liveSessionSpotlight;
          UI_STATE.needsAutoFit = UI_STATE.lastFitKey !== diagramFitKey();
          renderApp();
        };
      }
      document.querySelectorAll("[data-live-scope]").forEach(btn => {
        btn.onclick = (ev) => {
          ev.preventDefault();
          UI_STATE.liveSessionScope = btn.getAttribute("data-live-scope") === "session" ? "session" : "last";
          UI_STATE.liveSessionSpotlight = true;
          renderApp();
        };
      });
      document.querySelectorAll("[data-live-node]").forEach(chip => {
        chip.onclick = (ev) => {
          ev.preventDefault();
          ev.stopPropagation();
          UI_STATE.selectedNodeId = chip.getAttribute("data-live-node") || "";
          renderApp();
        };
      });
      document.querySelectorAll("[data-diag]").forEach(btn => {
        btn.onclick = () => {
          UI_STATE.diagramKind = btn.getAttribute("data-diag");
          UI_STATE.needsAutoFit = true;
          renderApp();
        };
      });
      document.querySelectorAll("[data-dl-svg]").forEach(btn => {
        btn.onclick = () => downloadSvg(btn.getAttribute("data-dl-svg"));
      });
      document.querySelectorAll("[data-dl-mermaid]").forEach(btn => {
        btn.onclick = () => downloadMermaid(btn.getAttribute("data-dl-mermaid"));
      });

      // Collapsible tree outline: toggles never select a node and never touch the SVG viewport.
      document.querySelectorAll("[data-toggle-branch]").forEach(btn => {
        btn.onclick = (ev) => {
          ev.preventDefault();
          ev.stopPropagation();
          const bid = btn.getAttribute("data-toggle-branch") || "";
          if (!bid) return;
          UI_STATE.treeCollapsed[bid] = !UI_STATE.treeCollapsed[bid];
          renderApp();
        };
      });

      // ---- Hub write-backs (element-level handlers stop the delegated adapter from double-firing) ----
      document.querySelectorAll("[data-hub-focus]").forEach(btn => {
        btn.onclick = (ev) => {
          ev.preventDefault();
          ev.stopPropagation();
          if (!bridgeWritable()) { showToast(readonlyHintText()); return; }
          const nid = btn.getAttribute("data-node-id") || "";
          const action = btn.getAttribute("data-hub-focus") || "add";
          const mode = action === "only" ? "replace" : action;
          const p = window.__AL_WB_BRIDGE__.setFocus([nid], { mode: mode });
          if (p && p.catch) p.catch(function () { /* toast already surfaced by bridge */ });
        };
      });

      document.querySelectorAll("[data-pamd-action]").forEach(btn => {
        btn.onclick = (ev) => {
          ev.preventDefault();
          ev.stopPropagation();
          if (!bridgeWritable()) { showToast(readonlyHintText()); return; }
          const card = btn.closest("[data-pamd-id]");
          const pamdId = btn.getAttribute("data-pamd-id") || (card ? card.getAttribute("data-pamd-id") : "");
          const commentEl = card ? card.querySelector("[data-pamd-comment]") : null;
          const comment = commentEl ? commentEl.value : "";
          const action = btn.getAttribute("data-pamd-action");
          if (!pamdId) return;
          if (action === "reject" && !String(comment || "").trim()) {
            showToast("驳回重做前必须填写审批意见");
            return;
          }
          const p = window.__AL_WB_BRIDGE__.decideAmendment(pamdId, action, comment);
          if (p && p.then) {
            p.then(function (res) {
              if (res) {
                // Draft is only cleared after the POST actually succeeded.
                delete UI_STATE.drafts.pamd[pamdId];
                renderApp();
              }
            }).catch(function () { /* keep the draft on failure */ });
          }
        };
      });

      document.querySelectorAll("[data-ann-toggle]").forEach(btn => {
        btn.onclick = (ev) => {
          ev.preventDefault();
          ev.stopPropagation();
          if (!bridgeWritable()) { showToast(readonlyHintText()); return; }
          const aid = btn.getAttribute("data-ann-toggle");
          const active = btn.getAttribute("data-ann-active") === "true";
          const p = window.__AL_WB_BRIDGE__.toggleAnnotation(aid, active);
          if (p && p.catch) p.catch(function () { /* toast already surfaced by bridge */ });
        };
      });

      document.querySelectorAll(".annotation-form").forEach(form => {
        form.onsubmit = (ev) => {
          ev.preventDefault();
          ev.stopPropagation();
          if (!bridgeWritable()) { showToast(readonlyHintText()); return; }
          const targetSel = form.querySelector("[data-ann-target-select]");
          const target = (targetSel && targetSel.value) || form.getAttribute("data-ann-target") || "GLOBAL";
          const sev = form.querySelector("[data-ann-severity], #ann-severity");
          const contentEl = form.querySelector("[data-ann-content]");
          const content = contentEl ? contentEl.value : "";
          if (!String(content || "").trim()) { showToast("批注内容不能为空"); return; }
          const p = window.__AL_WB_BRIDGE__.submitAnnotation({
            target_id: target,
            content: content,
            severity: sev ? sev.value : "must_obey"
          });
          if (p && p.then) {
            p.then(function (res) {
              if (res) {
                delete UI_STATE.drafts.ann[form.getAttribute("data-ann-target") || "GLOBAL"];
                delete UI_STATE.drafts.ann["GLOBAL"];
                UI_STATE.triageQuickAnnOpen = false;
                renderApp();
              }
            }).catch(function () { /* keep the draft on failure */ });
          }
        };
      });

      // ---- Tab 5 jump / drift filter / history snapshot selector ----
      document.querySelectorAll("[data-vault-focus]").forEach(btn => {
        btn.onclick = (ev) => {
          ev.stopPropagation();
          const vid = btn.getAttribute("data-vault-focus") || "";
          UI_STATE.activeTab = "vault";
          UI_STATE.vaultQuery = vid;
          UI_STATE.vaultDriftOnly = false;
          UI_STATE.vaultFocusId = vid;
          renderApp();
          setTimeout(function () {
            let card = null;
            const all = document.querySelectorAll("[id^='vault-card-']");
            for (let i = 0; i < all.length; i++) {
              if (all[i].id === "vault-card-" + vid) { card = all[i]; break; }
            }
            if (card) card.scrollIntoView({ behavior: "smooth", block: "center" });
          }, 80);
        };
      });

      document.querySelectorAll("[data-vault-history]").forEach(sel => {
        sel.onchange = () => {
          UI_STATE.historySel[sel.getAttribute("data-vault-history")] = Number(sel.value) || 0;
          renderApp();
        };
      });

      const driftToggle = document.getElementById("ref-filter-drift");
      if (driftToggle) {
        driftToggle.onchange = () => {
          UI_STATE.vaultDriftOnly = Boolean(driftToggle.checked);
          renderApp();
        };
      }
      document.querySelectorAll("[data-dim-filter]").forEach(btn => {
        btn.onclick = () => { UI_STATE.dimFilter = btn.getAttribute("data-dim-filter"); renderApp(); };
      });
      document.querySelectorAll("[data-st-filter]").forEach(btn => {
        btn.onclick = () => { UI_STATE.statusFilter = btn.getAttribute("data-st-filter"); renderApp(); };
      });
      document.querySelectorAll("[data-select-node]").forEach(card => {
        card.onclick = () => {
          const nid = card.getAttribute("data-select-node");
          UI_STATE.selectedNodeId = (UI_STATE.selectedNodeId === nid) ? "" : nid;
          renderApp();
        };
      });
      document.querySelectorAll("[data-jump-node]").forEach(el => {
        el.onclick = (e) => {
          e.stopPropagation();
          const nid = el.getAttribute("data-jump-node");
          if (nid) {
            UI_STATE.selectedNodeId = nid;
            renderApp();
            const drawer = document.getElementById("node-detail-drawer");
            if (drawer) drawer.scrollIntoView({ behavior: "smooth", block: "nearest" });
          }
        };
      });
      document.querySelectorAll("[data-clear-sel]").forEach(btn => {
        btn.onclick = () => { UI_STATE.selectedNodeId = ""; renderApp(); };
      });

      // Session range selectors (both Arch tab and Audit tab)
      for (const [fId, tId] of [["arch-ses-from", "arch-ses-to"], ["audit-ses-from", "audit-ses-to"]]) {
        const elF = document.getElementById(fId);
        const elT = document.getElementById(tId);
        if (elF) elF.onchange = () => { UI_STATE.sesFrom = elF.value; renderApp(); };
        if (elT) elT.onchange = () => { UI_STATE.sesTo = elT.value; renderApp(); };
      }
      document.querySelectorAll("[data-ses-preset]").forEach(btn => {
        btn.onclick = () => {
          const parts = (btn.getAttribute("data-ses-preset") || "").split(",");
          if (parts.length === 2) {
            UI_STATE.sesFrom = parts[0];
            UI_STATE.sesTo = parts[1];
            renderApp();
          }
        };
      });
      const btnJumpDelta = document.getElementById("btn-jump-delta-graph");
      if (btnJumpDelta) {
        btnJumpDelta.onclick = () => {
          UI_STATE.activeTab = "architecture";
          UI_STATE.diagramKind = "delta";
          UI_STATE.needsAutoFit = true;
          renderApp();
        };
      }

      document.querySelectorAll("[data-open-file]").forEach(el => {
        el.onclick = (e) => { e.stopPropagation(); openRepoFile(el.getAttribute("data-open-file"), el.getAttribute("data-source-line") || "1"); };
      });
      document.querySelectorAll("[data-copy-prm]").forEach(btn => {
        btn.onclick = () => {
          const pid = btn.getAttribute("data-copy-prm");
          const p = ((BUNDLE.state || {}).prompts || []).find(x => x.id === pid);
          if (p) copyText(p.canonical_text || "");
        };
      });

      const searchEl = document.getElementById("vault-search");
      if (searchEl) {
        searchEl.oninput = (ev) => {
          const pos = searchEl.selectionStart;
          UI_STATE.vaultQuery = ev.target.value;
          renderApp();
          const nextInput = document.getElementById("vault-search");
          if (nextInput) { nextInput.focus(); nextInput.setSelectionRange(pos, pos); }
        };
      }

      const btnTheme = document.getElementById("btn-toggle-theme");
      if (btnTheme) {
        btnTheme.onclick = () => {
          UI_STATE.manualTheme = true;
          const cur = document.documentElement.getAttribute("data-theme") || "light";
          document.documentElement.setAttribute("data-theme", cur === "dark" ? "light" : "dark");
        };
      }

      const closeDocBtn = document.querySelector("[data-close-doc]");
      if (closeDocBtn) {
        closeDocBtn.onclick = () => { UI_STATE.previewDocName = ""; renderApp(); };
      }

      const btnAudit = document.getElementById("btn-live-audit");
      if (btnAudit) btnAudit.onclick = triggerLiveAudit;
      const btnHub = document.getElementById("btn-open-hub");
      if (btnHub) btnHub.onclick = triggerOpenWebHub;
      reportFrameSize();
    }

    renderApp();
    initMcpBridge();
"""
