"""Interactive SVG pan/zoom, coupling graph traversal, and multi-session diff JS for AnchorLine Workbench."""

from __future__ import annotations

WORKBENCH_CANVAS_JS = r"""
    function computeSessionRangeDiff(fromId, toId) {
      const sessions = BUNDLE.sessions || [];
      let idxFrom = sessions.findIndex(s => s.id === fromId);
      let idxTo = sessions.findIndex(s => s.id === toId);
      if (idxFrom < 0) idxFrom = 0;
      if (idxTo < 0) idxTo = Math.max(0, sessions.length - 1);
      if (idxFrom > idxTo) { const t = idxFrom; idxFrom = idxTo; idxTo = t; }

      const sFrom = sessions[idxFrom] || { id: "SES-000", files: {}, overall_pct: 0, verified_pct: 0 };
      const sTo = sessions[idxTo] || sFrom;
      const fOld = sFrom.files || {};
      const fNew = sTo.files || {};
      const allPaths = Array.from(new Set([...Object.keys(fOld), ...Object.keys(fNew)])).sort();

      // Determine exact introducing session for each changed file between (idxFrom + 1 .. idxTo).
      // Historical frames may legitimately carry an empty ``sha`` (pre-git snapshots), so a blank
      // target sha must never be mistaken for a deletion; ``lines`` is the fallback identity key.
      function findIntroducingSession(path, targetSha, targetLines) {
        const hasSha = Boolean(targetSha);
        for (let k = idxFrom + 1; k <= idxTo; k++) {
          const prevF = (sessions[k - 1].files || {})[path];
          const curF = (sessions[k].files || {})[path];
          if (!hasSha) {
            if (!targetLines && !curF && prevF) return sessions[k];
            if (curF && (!prevF || (prevF.sha || "") !== (curF.sha || "") || prevF.lines !== curF.lines)) {
              if (targetLines === curF.lines || (!curF.sha && !prevF)) return sessions[k];
            }
            continue;
          }
          if (curF && (!prevF || (prevF.sha || "") !== (curF.sha || "") || prevF.lines !== curF.lines)) {
            if ((curF.sha || "") === targetSha) return sessions[k];
          }
        }
        return sTo;
      }

      const changedFiles = [];
      let addedCount = 0, modCount = 0, delCount = 0;
      const impactedCds = new Set();
      const nodeFileMap = {};

      for (const p of allPaths) {
        const a = fOld[p];
        const b = fNew[p];
        if (!a && b) {
          addedCount++;
          const intro = findIntroducingSession(p, b.sha || "", b.lines);
          const item = {
            path: p, status: "新增 (A)", code: "A",
            deltaLines: "+" + b.lines,
            symbols: b.symbols || [],
            code_ids: b.code_ids || [],
            session_id: intro.id,
            session_short: intro.short_label || intro.id,
          };
          changedFiles.push(item);
          (b.code_ids || []).forEach(cid => {
            impactedCds.add(cid);
            (nodeFileMap[cid] = nodeFileMap[cid] || []).push(item);
          });
        } else if (a && !b) {
          delCount++;
          const intro = findIntroducingSession(p, "", null);
          const item = {
            path: p, status: "清理 (D)", code: "D",
            deltaLines: "-" + a.lines,
            symbols: a.symbols || [],
            code_ids: a.code_ids || [],
            session_id: intro.id,
            session_short: intro.short_label || intro.id,
          };
          changedFiles.push(item);
          (a.code_ids || []).forEach(cid => {
            impactedCds.add(cid);
            (nodeFileMap[cid] = nodeFileMap[cid] || []).push(item);
          });
        } else if (a && b && (a.sha !== b.sha || a.lines !== b.lines)) {
          modCount++;
          const diffL = b.lines - a.lines;
          const intro = findIntroducingSession(p, b.sha || "", b.lines);
          const item = {
            path: p, status: "修改 (M)", code: "M",
            deltaLines: (diffL >= 0 ? "+" : "") + diffL + ` (${a.lines}→${b.lines}行)`,
            symbols: b.symbols || [],
            code_ids: b.code_ids || [],
            session_id: intro.id,
            session_short: intro.short_label || intro.id,
          };
          changedFiles.push(item);
          (b.code_ids || []).forEach(cid => {
            impactedCds.add(cid);
            (nodeFileMap[cid] = nodeFileMap[cid] || []).push(item);
          });
        }
      }

      // Propagate CD -> FN/WF/PRM -> PRD
      const st = BUNDLE.state || {};
      const impactedFns = new Set();
      const impactedPrds = new Set();
      const impactedWfs = new Set();
      const impactedPrms = new Set();

      for (const fn of (st.function_nodes || [])) {
        if ((fn.code_ids || []).some(cid => impactedCds.has(cid))) {
          impactedFns.add(fn.id);
          (fn.product_ids || []).forEach(pid => impactedPrds.add(pid));
          (fn.workflow_ids || []).forEach(wid => impactedWfs.add(wid));
          (fn.prompt_ids || []).forEach(prid => impactedPrms.add(prid));
        }
      }
      for (const cd of (st.code_nodes || [])) {
        if (impactedCds.has(cd.id)) {
          (cd.function_ids || []).forEach(fid => {
            impactedFns.add(fid);
            const fnObj = (st.function_nodes || []).find(x => x.id === fid);
            if (fnObj) (fnObj.product_ids || []).forEach(pid => impactedPrds.add(pid));
          });
        }
      }

      const fromPct = (sFrom && typeof sFrom.overall_pct === "number") ? sFrom.overall_pct : null;
      const toPct = (sTo && typeof sTo.overall_pct === "number") ? sTo.overall_pct : null;
      return {
        sFrom, sTo,
        spannedSessions: sessions.slice(idxFrom + 1, idxTo + 1),
        addedCount, modCount, delCount,
        changedFiles,
        impactedCds, impactedFns, impactedPrds, impactedWfs, impactedPrms,
        nodeFileMap,
        hasHits: changedFiles.length > 0,
        pctDelta: (fromPct !== null && toPct !== null)
          ? Math.round((toPct - fromPct) * 10) / 10
          : null,
      };
    }

    function computeCoupledSet(selId) {
      const st = BUNDLE.state || {};
      const res = new Set();
      if (!selId) return res;
      res.add(selId);
      const fns = st.function_nodes || [];
      const cds = st.code_nodes || [];

      if (selId.startsWith("PRD-")) {
        for (const fn of fns) {
          if ((fn.product_ids || []).includes(selId)) {
            res.add(fn.id);
            (fn.code_ids || []).forEach(c => res.add(c));
            (fn.workflow_ids || []).forEach(w => res.add(w));
            (fn.prompt_ids || []).forEach(p => res.add(p));
          }
        }
      } else if (selId.startsWith("FN-")) {
        const fn = fns.find(x => x.id === selId);
        if (fn) {
          (fn.product_ids || []).forEach(p => res.add(p));
          (fn.code_ids || []).forEach(c => res.add(c));
          (fn.workflow_ids || []).forEach(w => res.add(w));
          (fn.prompt_ids || []).forEach(p => res.add(p));
        }
        for (const cd of cds) {
          if ((cd.function_ids || []).includes(selId)) res.add(cd.id);
        }
      } else if (selId.startsWith("CD-")) {
        const cd = cds.find(x => x.id === selId);
        const linkedFns = new Set(cd ? (cd.function_ids || []) : []);
        for (const fn of fns) {
          if ((fn.code_ids || []).includes(selId)) linkedFns.add(fn.id);
        }
        for (const fid of linkedFns) {
          res.add(fid);
          const fn = fns.find(x => x.id === fid);
          if (fn) {
            (fn.product_ids || []).forEach(p => res.add(p));
            (fn.workflow_ids || []).forEach(w => res.add(w));
            (fn.prompt_ids || []).forEach(p => res.add(p));
          }
        }
      } else if (selId.startsWith("WF-") || selId.startsWith("PRM-")) {
        for (const fn of fns) {
          if ((fn.workflow_ids || []).includes(selId) || (fn.prompt_ids || []).includes(selId)) {
            res.add(fn.id);
            (fn.product_ids || []).forEach(p => res.add(p));
            (fn.code_ids || []).forEach(c => res.add(c));
          }
        }
      } else if (selId.startsWith("MS-")) {
        // Milestone coupling: every PRD/FN/CD owned by this milestone joins the coupled set.
        const milestoneNodes = [
          ...(st.product_nodes || []),
          ...(st.function_nodes || []),
          ...(st.code_nodes || []),
        ];
        for (const node of milestoneNodes) {
          if (node && node.milestone_id === selId) res.add(node.id);
        }
      }
      return res;
    }

    /* ---------------- Plain-Language Node Detail Inspector ---------------- */

    /* ---------------- Interactive Pan & Zoom + Dynamic SVG Highlighting ---------------- */
    function applyCanvasTransform() {
      const inner = document.getElementById("svg-stage-inner");
      const readout = document.getElementById("zoom-readout");
      if (inner) {
        inner.style.transform = `translate(${UI_STATE.panX.toFixed(1)}px, ${UI_STATE.panY.toFixed(1)}px) scale(${UI_STATE.zoom.toFixed(3)})`;
      }
      if (readout) {
        readout.textContent = Math.round(UI_STATE.zoom * 100) + "%";
      }
    }

    function diagramFitKey() {
      const root = (BUNDLE && BUNDLE.project_root) || "";
      const pid = (((BUNDLE || {}).state || {}).meta || {}).project_id || "";
      return root + "::" + pid + "::" + UI_STATE.diagramKind;
    }

    function fitCanvasToViewport() {
      const vp = document.getElementById("svg-viewport");
      const svg = vp ? vp.querySelector("svg") : null;
      if (!vp || !svg) return;
      const vb = (svg.getAttribute("viewBox") || "").trim().split(/\s+/).map(Number);
      const svgW = (vb.length === 4 && vb[2] > 0) ? vb[2] : (svg.clientWidth || 1400);
      const svgH = (vb.length === 4 && vb[3] > 0) ? vb[3] : (svg.clientHeight || 800);
      const vpW = vp.clientWidth || 360;
      const vpH = vp.clientHeight || 420;
      const fitScale = Math.min((vpW - 16) / svgW, (vpH - 16) / svgH);
      // On narrow side panes keep readable minimum scale >= 0.48 so cards can be panned & read easily
      const scale = Math.max(0.45, Math.min(1.15, fitScale));
      UI_STATE.zoom = scale;
      UI_STATE.panX = Math.max(8, (vpW - svgW * scale) / 2);
      UI_STATE.panY = 8;
      UI_STATE.needsAutoFit = false;
      UI_STATE.lastFitKey = diagramFitKey();
      applyCanvasTransform();
    }

    function liveSessionMatrix() {
      const payload = BUNDLE.live_sessions || {};
      const rows = payload.sessions || [];
      const wanted = String(UI_STATE.liveSessionId || payload.followed_session_id || "");
      const hit = rows.find(function (s) { return String(s.session_id) === wanted; }) || rows[0];
      return hit ? (hit.module_matrix || {}) : null;
    }

    function liveNodeInfo(matrix, nid) {
      const groups = [matrix.modules || [], matrix.fn_nodes || [], matrix.prd_nodes || []];
      for (let i = 0; i < groups.length; i++) {
        const row = groups[i].find(function (n) { return String(n.id) === nid; });
        if (row) return {
          state: String(row.state || ""),
          lastFiles: Number(row.last_file_count || 0),
          sessionFiles: Number(row.session_file_count || 0)
        };
      }
      return null;
    }

    function liveHitState(state, scope) {
      if (!state) return false;
      if (scope === "session") return state !== "untouched";
      return state === "last_turn" || state === "running";
    }

    function applySvgInteractiveHighlights() {
      const vp = document.getElementById("svg-viewport");
      const svg = vp ? vp.querySelector("svg") : null;
      if (!svg) return;

      const sel = UI_STATE.selectedNodeId;
      const coupled = computeCoupledSet(sel);
      const isDeltaMode = UI_STATE.diagramKind === "delta";
      const sesDiff = isDeltaMode ? computeSessionRangeDiff(UI_STATE.sesFrom, UI_STATE.sesTo) : null;
      const hasHits = Boolean(sesDiff && sesDiff.hasHits);
      const liveMatrix = (UI_STATE.liveSessionSpotlight && (UI_STATE.diagramKind === "flowchart" || UI_STATE.diagramKind === "mindmap"))
        ? liveSessionMatrix() : null;
      const liveScope = UI_STATE.liveSessionScope === "session" ? "session" : "last";

      svg.querySelectorAll(".svg-node").forEach(g => {
        const nid = g.getAttribute("data-node-id") || "";
        g.classList.remove("node-selected", "node-dimmed");
        g.removeAttribute("opacity");
        if (sel && nid === sel) g.classList.add("node-selected");

        if (isDeltaMode && sesDiff && hasHits) {
          const isHit = sesDiff.impactedCds.has(nid) || sesDiff.impactedFns.has(nid) || sesDiff.impactedPrds.has(nid);
          const rectMain = g.querySelector("rect.card-main");
          const badgeTxt = g.querySelector("text.card-badge-txt");
          if (isHit) {
            if (rectMain) {
              rectMain.setAttribute("stroke", sesDiff.impactedCds.has(nid) ? "#D97706" : "#0F766E");
              rectMain.setAttribute("stroke-width", "2.8");
            }
            if (badgeTxt) {
              const fc = (sesDiff.nodeFileMap[nid] || []).length;
              badgeTxt.textContent = fc > 0 ? `变更 ${fc} 文件 · 详情 ›` : "传导波及 · 详情 ›";
              badgeTxt.setAttribute("fill", "#B45309");
            }
          } else if (nid && !nid.startsWith("BND-")) {
            g.classList.add("node-dimmed");
          }
        } else if (liveMatrix) {
          const info = liveNodeInfo(liveMatrix, nid);
          const state = info ? info.state : "";
          const rectMain = g.querySelector("rect.card-main");
          const badgeTxt = g.querySelector("text.card-badge-txt");
          if (liveHitState(state, liveScope)) {
            if (rectMain) {
              rectMain.setAttribute("stroke", state === "running" ? "#D97706" : "#0F766E");
              rectMain.setAttribute("stroke-width", "3.0");
              rectMain.removeAttribute("stroke-dasharray");
            }
            if (badgeTxt) {
              const files = liveScope === "session" ? info.sessionFiles : info.lastFiles;
              badgeTxt.textContent = liveScope === "session"
                ? (files > 0 ? `本会话 +${files} 文件` : "本会话波及")
                : (files > 0 ? `上一轮 +${files} 文件` : "上一轮波及");
              badgeTxt.setAttribute("fill", state === "running" ? "#B45309" : "#0F766E");
            }
          } else if (state === "earlier") {
            if (rectMain) {
              rectMain.setAttribute("stroke", "#0F766E");
              rectMain.setAttribute("stroke-width", "1.6");
              rectMain.setAttribute("stroke-dasharray", "5 4");
            }
            g.setAttribute("opacity", "0.72");
          } else if (nid && !nid.startsWith("BND-")) {
            g.classList.add("node-dimmed");
          }
        } else if (sel && coupled.size > 1) {
          if (nid && !coupled.has(nid)) {
            g.classList.add("node-dimmed");
          }
        }
      });

      svg.querySelectorAll(".svg-edge").forEach(p => {
        const fromId = p.getAttribute("data-edge-from") || "";
        const toId = p.getAttribute("data-edge-to") || "";
        p.classList.remove("edge-hit", "edge-dimmed");
        if (isDeltaMode && sesDiff && hasHits) {
          const fromHit = sesDiff.impactedPrds.has(fromId) || sesDiff.impactedFns.has(fromId);
          const toHit = sesDiff.impactedFns.has(toId) || sesDiff.impactedCds.has(toId);
          if (fromHit && toHit) p.classList.add("edge-hit");
          else p.classList.add("edge-dimmed");
        } else if (liveMatrix) {
          const fromInfo = liveNodeInfo(liveMatrix, fromId);
          const toInfo = liveNodeInfo(liveMatrix, toId);
          const edgeHit = liveHitState(fromInfo && fromInfo.state, liveScope)
            && liveHitState(toInfo && toInfo.state, liveScope);
          if (edgeHit) p.classList.add("edge-hit");
          else p.classList.add("edge-dimmed");
        } else if (sel && coupled.size > 1) {
          if (coupled.has(fromId) && coupled.has(toId)) p.classList.add("edge-hit");
          else p.classList.add("edge-dimmed");
        }
      });
    }

    function bindCanvasViewportEvents() {
      const vp = document.getElementById("svg-viewport");
      if (!vp) return;

      if (UI_STATE.needsAutoFit) {
        requestAnimationFrame(fitCanvasToViewport);
      } else {
        applyCanvasTransform();
      }
      applySvgInteractiveHighlights();

      // Cursor-centered mouse wheel zoom
      vp.addEventListener("wheel", (ev) => {
        ev.preventDefault();
        const rect = vp.getBoundingClientRect();
        const mx = ev.clientX - rect.left;
        const my = ev.clientY - rect.top;
        const oldZ = UI_STATE.zoom;
        const factor = ev.deltaY < 0 ? 1.14 : (1 / 1.14);
        const newZ = Math.max(0.30, Math.min(3.20, oldZ * factor));
        UI_STATE.panX = mx - (mx - UI_STATE.panX) * (newZ / oldZ);
        UI_STATE.panY = my - (my - UI_STATE.panY) * (newZ / oldZ);
        UI_STATE.zoom = newZ;
        applyCanvasTransform();
      }, { passive: false });

      // Drag-to-pan vs click-node disambiguation (leak-free across re-renders)
      if (window._alCanvasCleanup) {
        window._alCanvasCleanup();
        window._alCanvasCleanup = null;
      }
      let dragging = false;
      let startX = 0, startY = 0, originPanX = 0, originPanY = 0, movedDist = 0;
      let downNodeGroup = null;
      let handledByPointerUp = false;

      const selectSvgNode = (nid) => {
        if (!nid || nid === "EMPTY") return;
        UI_STATE.selectedNodeId = (UI_STATE.selectedNodeId === nid) ? "" : nid;
        renderApp();
        const drawer = document.getElementById("node-detail-drawer");
        if (drawer) drawer.scrollIntoView({ behavior: "smooth", block: "nearest" });
      };

      vp.addEventListener("pointerdown", (ev) => {
        if (ev.button !== 0) return;
        dragging = true;
        movedDist = 0;
        handledByPointerUp = false;
        startX = ev.clientX;
        startY = ev.clientY;
        originPanX = UI_STATE.panX;
        originPanY = UI_STATE.panY;
        downNodeGroup = (ev.target && ev.target.closest) ? ev.target.closest("[data-node-id]") : null;
        vp.classList.add("dragging");
      });

      const onWinMove = (ev) => {
        if (!dragging) return;
        const dx = ev.clientX - startX;
        const dy = ev.clientY - startY;
        movedDist = Math.hypot(dx, dy);
        if (movedDist > 3) {
          UI_STATE.panX = originPanX + dx;
          UI_STATE.panY = originPanY + dy;
          applyCanvasTransform();
        }
      };

      const finishPointer = (ev) => {
        if (!dragging) return;
        dragging = false;
        vp.classList.remove("dragging");
        const finalDist = movedDist;
        setTimeout(() => { movedDist = 0; }, 60);
        if (finalDist <= 5) {
          const nodeGroup = downNodeGroup || ((ev && ev.target && ev.target.closest && vp.contains(ev.target)) ? ev.target.closest("[data-node-id]") : null);
          if (nodeGroup) {
            handledByPointerUp = true;
            setTimeout(() => { handledByPointerUp = false; }, 80);
            selectSvgNode(nodeGroup.getAttribute("data-node-id"));
          }
        }
        downNodeGroup = null;
      };

      const onWinCancel = () => {
        dragging = false;
        downNodeGroup = null;
        vp.classList.remove("dragging");
      };

      window.addEventListener("pointermove", onWinMove);
      window.addEventListener("pointerup", finishPointer);
      window.addEventListener("pointercancel", onWinCancel);
      window._alCanvasCleanup = () => {
        window.removeEventListener("pointermove", onWinMove);
        window.removeEventListener("pointerup", finishPointer);
        window.removeEventListener("pointercancel", onWinCancel);
      };

      vp.addEventListener("click", (ev) => {
        if (handledByPointerUp || movedDist > 5) return;
        const nodeGroup = (ev.target && ev.target.closest) ? ev.target.closest("[data-node-id]") : null;
        if (nodeGroup) selectSvgNode(nodeGroup.getAttribute("data-node-id"));
      });

      const btnFit = document.getElementById("btn-zoom-fit");
      if (btnFit) btnFit.onclick = () => fitCanvasToViewport();
      const btn100 = document.getElementById("btn-zoom-100");
      if (btn100) btn100.onclick = () => { UI_STATE.zoom = 1.0; UI_STATE.panX = 12; UI_STATE.panY = 12; applyCanvasTransform(); };
      const btnIn = document.getElementById("btn-zoom-in");
      if (btnIn) btnIn.onclick = () => { UI_STATE.zoom = Math.min(3.2, UI_STATE.zoom * 1.2); applyCanvasTransform(); };
      const btnOut = document.getElementById("btn-zoom-out");
      if (btnOut) btnOut.onclick = () => { UI_STATE.zoom = Math.max(0.3, UI_STATE.zoom / 1.2); applyCanvasTransform(); };
    }

    function applyBundle(nextBundle) {
      if (!nextBundle) return;
      const prevRoot = (BUNDLE && BUNDLE.project_root) || "";
      const prevPid = (((BUNDLE || {}).state || {}).meta || {}).project_id || "";
      const nextPid = (((nextBundle || {}).state || {}).meta || {}).project_id || "";
      const nextRoot = nextBundle.project_root || "";
      const projectChanged = prevRoot !== nextRoot || prevPid !== nextPid;
      BUNDLE = nextBundle;
      if (projectChanged) {
        UI_STATE.selectedNodeId = "";
        UI_STATE.previewDocName = "";
        UI_STATE.zoom = 1.0;
        UI_STATE.panX = 0;
        UI_STATE.panY = 0;
        UI_STATE.needsAutoFit = true;
        UI_STATE.dimFilter = "ALL";
        UI_STATE.statusFilter = "ALL";
        UI_STATE.vaultQuery = "";
        UI_STATE.vaultDriftOnly = false;
        UI_STATE.vaultFocusId = "";
        UI_STATE.historySel = {};
        UI_STATE.treeCollapsed = {};
        UI_STATE.drafts = { pamd: {}, ann: {} };
        UI_STATE.spotlightMode = false;
        UI_STATE.triageSelectedKey = "";
        UI_STATE.reviewedKeys = {};
        UI_STATE.sourcePreview = null;
        UI_STATE.lastFitKey = "";
        const pair = defaultSessionPair();
        UI_STATE.sesFrom = pair.from;
        UI_STATE.sesTo = pair.to;
        if (window._alCanvasCleanup) {
          try { window._alCanvasCleanup(); } catch (_) {}
          window._alCanvasCleanup = null;
        }
      }
      renderApp();
    }

"""
