/* Schemes: a canvas of agent blocks and the links between them (Schemes in the sidebar).
   Drag a block by its head, drag from its right-hand dot to another block to link them, click a
   block, a link or the empty canvas to edit it on the right, drag the canvas to move around.
   A run shows on the canvas: the block at work, the ones that were sure and the ones that were not. */
window.SchemesPage = (function schemesPage() {
  "use strict";
  return { create(host) {
    const { state, rpc, t, escape, icon, toast, openChat, openSettings, closeModal } = host;
    const view = { data: null, scheme: null, selected: { kind: "scheme" }, pan: { x: 40, y: 40 }, zoom: 1, dirty: false, timer: null };
    const W = 210, H = 96;
    const ZOOM = { min: 0.2, max: 2 }, PANEL = { width: 340, min: 260, max: 900 };
    const uid = () => Math.random().toString(36).slice(2, 10);
    // Keys while the window is open: Escape closes the menu first; Delete asks to delete what is
    // chosen. On the document, since a click on the canvas leaves the focus on the page itself.
    document.addEventListener("keydown", (event) => {
      if (!document.querySelector(".schemes-modal")) return;
      if (document.querySelector(".schemes-modal .settings-confirm")) return;  // the question about closing
      if (event.key === "Escape" && closeMenu()) { event.stopPropagation(); event.preventDefault(); return; }
      // Ctrl/⌘ with + - 0 zooms the scheme, not the whole page.
      if ((event.ctrlKey || event.metaKey) && !event.altKey && ["=", "+", "-", "_", "0"].includes(event.key)) {
        event.preventDefault();
        event.stopPropagation();
        zoomTo(event.key === "0" ? 1 : view.zoom * (["-", "_"].includes(event.key) ? 1 / 1.2 : 1.2));
        return;
      }
      if (!["Delete", "Backspace"].includes(event.key) || event.target.closest?.("input, textarea, select, [contenteditable]")) return;
      if (["block", "link"].includes(view.selected.kind)) { event.preventDefault(); remove(); }
    }, true);

    function template(kind) {
      const project = view.data?.default_project || "";
      if (kind === "empty")
        return { id: "", name: t("schemeNew"), project, done_when: "", max_steps: 20, permission_mode: "acceptEdits", close_engines: true,
          checks: { commands: [], on_fail: "stop" }, finish: { x: 0, y: 0 },
          after: { notify: true, git: "none", commands: [] }, blocks: [{ id: uid(), name: t("schemeBlock") + " 1", prompt: "", x: 40, y: 60, start: true, main: false, tools: "all", tool_list: [], mcp: false, subagents: false, model: "", permission_mode: "" }], links: [] };
      const plan = uid(), code = uid(), review = uid();
      return { id: "", name: t("schemeTemplateName"), project, done_when: t("schemeTemplateDone"), max_steps: 20, permission_mode: "acceptEdits",
        close_engines: true, after: { notify: true, git: "none", commands: [] }, finish: { x: 0, y: 0 },
        checks: { commands: [], on_fail: code },
        blocks: [
          { id: plan, name: t("schemeTemplatePlanner"), prompt: t("schemeTemplatePlannerPrompt"), x: 40, y: 80, start: true, main: false, tools: "read", tool_list: [], mcp: false, subagents: false, model: "", permission_mode: "" },
          { id: code, name: t("schemeTemplateCoder"), prompt: t("schemeTemplateCoderPrompt"), x: 330, y: 80, start: false, main: false, tools: "all", tool_list: [], mcp: false, subagents: true, model: "", permission_mode: "" },
          { id: review, name: t("schemeTemplateReviewer"), prompt: t("schemeTemplateReviewerPrompt"), x: 620, y: 80, start: false, main: true, tools: "read", tool_list: [], mcp: false, subagents: false, model: "", permission_mode: "" },
        ],
        links: [{ id: uid(), from: plan, to: code, kind: "confident", text: "", context: "keep" },
                { id: uid(), from: code, to: review, kind: "always", text: "", context: "keep" }] };
    }

    function normal(scheme) {
      scheme.checks = { commands: [], on_fail: "stop", ...(scheme.checks || {}) };
      scheme.after = { notify: true, git: "none", commands: [], ...(scheme.after || {}) };
      scheme.finish = { x: 0, y: 0, ...(scheme.finish || {}) };
      return scheme;
    }
    const copy = (row) => normal(JSON.parse(JSON.stringify(row)));
    /* Where the Finish card stands: where it was put, else right of the last block, level with the
       main one. The blocks alone decide it, never the window, the zoom or where the canvas was
       moved, so it stays put while you look around (the scheme fits itself in view on opening). */
    function finishPos() {
      const scheme = view.scheme;
      if (scheme.finish.x || scheme.finish.y) return scheme.finish;
      const blocks = scheme.blocks;
      const main = blocks.find((row) => row.main) || blocks[blocks.length - 1] || { x: 0, y: 60 };
      return { x: Math.max(0, ...blocks.map((row) => row.x)) + W + 90, y: main.y };
    }
    async function open() {
      view.data = await rpc("schemes", {});
      view.scheme = view.data.schemes[0] ? copy(view.data.schemes[0]) : template("template");
      view.selected = { kind: "scheme" };
      view.dirty = !view.data.schemes.length;
      view.edited = false;  // a template not touched yet is nothing to lose
      // The window as large as it was left (its corner resizes it), and the block panel as wide.
      const layout = state.layout?.schemes || {};
      const size = layout.width && layout.height ? ` style="width:${layout.width}px;height:${layout.height}px"` : "";
      const panel = Math.max(PANEL.min, Math.min(PANEL.max, layout.inspector || PANEL.width));
      document.getElementById("modal-root").innerHTML =
        `<div class="modal-overlay" data-backdrop="keep"><section class="modal schemes-modal${layout.maximized ? " maximized" : ""}"${size} role="dialog" aria-modal="true" aria-label="${escape(t("schemes"))}">` +
        `<header class="modal-header schemes-head"></header><div class="schemes-body" style="--scheme-inspector:${panel}px"><div class="scheme-canvas" id="scheme-canvas">` +
        `<div class="scheme-stage" id="scheme-stage"><svg class="scheme-links" id="scheme-links"></svg><div id="scheme-blocks"></div></div>` +
        `<div class="scheme-zoom" role="group" aria-label="${escape(t("schemeZoomHint"))}" title="${escape(t("schemeZoomHint"))}">` +
        `<button class="icon-button" data-action="scheme-zoom-out" aria-label="${escape(t("schemeZoomOut"))}" title="${escape(t("schemeZoomOut"))}">${icon("minus")}</button>` +
        `<button class="scheme-zoom-value" id="scheme-zoom-value" data-action="scheme-zoom-reset" title="${escape(t("schemeZoomReset"))}">100%</button>` +
        `<button class="icon-button" data-action="scheme-zoom-in" aria-label="${escape(t("schemeZoomIn"))}" title="${escape(t("schemeZoomIn"))}">${icon("plus")}</button>` +
        `<button class="icon-button" data-action="scheme-zoom-fit" aria-label="${escape(t("schemeZoomFit"))}" title="${escape(t("schemeZoomFit"))}">${icon("fit")}</button></div></div>` +
        `<div class="scheme-splitter" id="scheme-splitter" role="separator" aria-orientation="vertical" tabindex="0" aria-valuenow="${panel}" ` +
        `aria-valuemin="${PANEL.min}" aria-valuemax="${PANEL.max}" aria-label="${escape(t("schemeResizePanel"))}" title="${escape(t("schemeResizePanel"))}"></div>` +
        `<aside class="scheme-inspector" id="scheme-inspector"></aside></div><footer class="scheme-runs" id="scheme-runs"></footer></section></div>`;
      view.hookToken = null;  // a token is shown once, right after its webhook is made
      WindowFrame.attach(document.querySelector(".schemes-modal"));
      wire();
      windowSize();
      draw();
      fit();
      poll();
      loadHooks();
    }

    /* The window: its corner resizes it, the button or a double-click on its head maximizes it;
       kept with the block panel's width (ui-layout.json), so it opens as it was left. */
    function remember(extra = {}) {
      const dialog = document.querySelector(".schemes-modal");
      if (!dialog) return;
      const kept = state.layout?.schemes || {};
      const maximized = dialog.classList.contains("maximized");
      const value = { ...kept, ...(maximized ? {} : { width: Math.round(dialog.offsetWidth), height: Math.round(dialog.offsetHeight) }),
        maximized, ...extra };
      state.layout = { ...(state.layout || {}), schemes: value };
      rpc("layout", { key: "schemes", value }).catch(() => {});
    }
    function windowSize() {
      const dialog = document.querySelector(".schemes-modal");
      let first = true, timer = 0;
      new ResizeObserver(() => {
        if (first) { first = false; return; }
        if (dialog.classList.contains("maximized") || !dialog.isConnected) return;
        clearTimeout(timer);
        timer = setTimeout(() => dialog.isConnected && remember(), 500);
      }).observe(dialog);
    }
    function maximize() {
      document.querySelector(".schemes-modal")?.classList.toggle("maximized");
      remember();
      drawHead();
    }
    /* The block panel's width: drag the divider (or arrow keys on it); a double-click resets it. */
    function panelWidth(width, save = true) {
      const body = document.querySelector(".schemes-body"), splitter = document.getElementById("scheme-splitter");
      if (!body) return;
      const most = Math.max(PANEL.min, Math.min(PANEL.max, body.clientWidth - 320));
      const value = Math.round(Math.max(PANEL.min, Math.min(most, width)));
      body.style.setProperty("--scheme-inspector", value + "px");
      splitter?.setAttribute("aria-valuenow", String(value));
      if (save) remember({ inspector: value });
    }
    const currentPanel = () => document.getElementById("scheme-inspector")?.offsetWidth || PANEL.width;
    const rtl = () => getComputedStyle(document.querySelector(".schemes-body")).direction === "rtl";
    function panelDrag(event) {
      // By how far the pointer went, so the panel does not jump to the pointer when grabbed.
      const start = { x: event.clientX, width: currentPanel(), sign: rtl() ? 1 : -1 };
      document.body.classList.add("scheme-resizing");
      follow(event, (move) => panelWidth(start.width + start.sign * UiZoom.page(move.clientX - start.x), false), () => {
        document.body.classList.remove("scheme-resizing");
        panelWidth(currentPanel());
      });
    }

    /* Zoom: Ctrl + wheel (or a pinch) around the pointer, Ctrl + / - / 0, the buttons in the
       corner; the wheel alone moves around, Shift + wheel sideways. */
    function placeStage() {
      const stage = document.getElementById("scheme-stage"), canvas = document.getElementById("scheme-canvas");
      if (!stage || !canvas) return;
      stage.style.transform = `translate(${view.pan.x}px, ${view.pan.y}px) scale(${view.zoom})`;
      canvas.style.backgroundSize = `${22 * view.zoom}px ${22 * view.zoom}px`;
      canvas.style.backgroundPosition = `${view.pan.x}px ${view.pan.y}px`;
      const label = document.getElementById("scheme-zoom-value");
      if (label) label.textContent = Math.round(view.zoom * 100) + "%";
    }
    function zoomTo(next, at) {
      const canvas = document.getElementById("scheme-canvas");
      if (!canvas) return;
      const box = canvas.getBoundingClientRect(), page = UiZoom.page;  // screen pixels -> the page's
      const x = page(at ? at.x - box.left : box.width / 2), y = page(at ? at.y - box.top : box.height / 2);
      const zoom = Math.min(ZOOM.max, Math.max(ZOOM.min, next));
      // The point under the pointer stays where it is.
      view.pan = { x: x - (x - view.pan.x) * zoom / view.zoom, y: y - (y - view.pan.y) * zoom / view.zoom };
      view.zoom = zoom;
      placeStage();
    }
    function fit() {
      const canvas = document.getElementById("scheme-canvas");
      if (!canvas) return;
      const rows = [...view.scheme.blocks, finishPos()];
      const left = Math.min(...rows.map((row) => row.x)), top = Math.min(...rows.map((row) => row.y));
      const width = Math.max(...rows.map((row) => row.x)) + W - left, height = Math.max(...rows.map((row) => row.y)) + H - top;
      const zoom = Math.min(1, ZOOM.max, Math.max(ZOOM.min, Math.min((canvas.clientWidth - 80) / width, (canvas.clientHeight - 80) / height)));
      view.zoom = zoom;
      view.pan = { x: (canvas.clientWidth - width * zoom) / 2 - left * zoom, y: (canvas.clientHeight - height * zoom) / 2 - top * zoom };
      placeStage();
    }
    function poll() {
      clearInterval(view.timer);
      view.timer = setInterval(async () => {
        if (!document.querySelector(".schemes-modal")) { clearInterval(view.timer); return; }
        const awaiting = view.awaiting && Date.now() - view.awaiting < 180000;
        if (!awaiting && !(view.data?.runs || []).some((run) => run.status === "running")) return;
        view.data = await rpc("schemes", {});
        if (view.awaiting && (view.data.runs || []).some((run) => run.scheme_id === view.scheme.id && run.started * 1000 >= view.awaiting - 2000))
          view.awaiting = 0;
        drawBlocks();
        drawRuns();
      }, 1500);
    }

    /* A run started elsewhere (a webhook, a schedule): the open window shows it at once, and its
       polling follows it from there. */
    function update(data) {
      if (!document.querySelector(".schemes-modal") || !view.data || !data) return;
      view.data = data;
      drawBlocks();
      drawRuns();
    }

    /* Drawing ----------------------------------------------------------------------------- */
    function draw() {
      drawHead();
      drawBlocks();
      drawInspector();
      drawRuns();
    }
    function drawHead() {
      const options = view.data.schemes.map((row) => `<option value="${escape(row.id)}"${row.id === view.scheme.id ? " selected" : ""}>${escape(row.name)}</option>`).join("");
      document.querySelector(".schemes-head").innerHTML =
        `<h2>${icon("layers")}${escape(t("schemes"))}</h2>` +
        `<select id="scheme-pick" aria-label="${escape(t("schemes"))}">${view.scheme.id ? "" : `<option value="" selected>${escape(view.scheme.name)} *</option>`}${options}</select>` +
        `<button class="btn" data-action="scheme-new" data-kind="template">${icon("plus")}${escape(t("schemeFromTemplate"))}</button>` +
        `<button class="btn" data-action="scheme-new" data-kind="empty">${escape(t("schemeEmpty"))}</button>` +
        `<button class="btn" data-action="scheme-add-block">${icon("plus")}${escape(t("schemeAddBlock"))}</button>` +
        `<span class="scheme-spacer"></span>` +
        `<input class="scheme-task" id="scheme-task" placeholder="${escape(t("schemeTaskPlaceholder"))}">` +
        `<button class="btn" data-action="scheme-run">${icon("zap")}${escape(t("schemeRun"))}</button>` +
        `<button class="btn primary" data-action="scheme-save">${escape(t("schemeSave"))}${view.dirty ? " •" : ""}</button>` +
        (() => {
          const maximized = document.querySelector(".schemes-modal")?.classList.contains("maximized");
          const label = escape(t(maximized ? "schemeRestore" : "schemeMaximize"));
          return `<button class="icon-button" data-action="scheme-maximize" aria-label="${label}" title="${label}">${icon(maximized ? "unmaximize" : "maximize")}</button>`;
        })() +
        `<button class="icon-button" data-action="close-modal" aria-label="${escape(t("close"))}">${icon("close")}</button>`;
    }
    function runOf() {
      const runs = (view.data.runs || []).filter((run) => run.scheme_id === view.scheme.id);
      return runs[runs.length - 1] || null;
    }
    function blockState(block, run) {
      if (!run) return "";
      // A block answering another's question works again for that moment.
      if (run.status === "running" && (run.asking || "").split(", ").some((pair) => pair.endsWith("→ " + block.name))) return "running";
      const steps = run.steps.filter((step) => step.block === block.id);
      if (!steps.length) return "";
      const last = steps[steps.length - 1];
      if (last.status === "running") return run.status === "running" ? "running" : "failed";
      return last.confident ? "sure" : "unsure";
    }
    function drawBlocks() {
      const stage = document.getElementById("scheme-stage");
      if (!stage) return;
      placeStage();
      const run = runOf();
      // The start block says when a webhook starts the scheme from outside.
      const hooked = !!view.scheme.id && (view.hooks?.hooks || []).some((row) => row.scheme === view.scheme.id && row.enabled);
      const webhook = hooked ? `<span class="scheme-hook-chip">${icon("link")}${escape(t("schemeChipWebhook"))}</span>` : "";
      const blocks = view.scheme.blocks.map((block) => {
        const state = blockState(block, run);
        const tools = t("schemeTools_" + block.tools) + (block.tools === "chosen" ? ` (${block.tool_list.length})` : "");
        const selected = view.selected.kind === "block" && view.selected.id === block.id;
        const steps = run ? run.steps.filter((step) => step.block === block.id) : [];
        return `<div class="scheme-block${selected ? " selected" : ""}${state ? " " + state : ""}${block.main ? " main" : ""}" data-block="${escape(block.id)}" style="left:${block.x}px;top:${block.y}px">` +
          `<div class="scheme-block-head" data-drag="${escape(block.id)}">${block.start ? `<span class="scheme-tag start">${escape(t("schemeStart"))}</span>` : ""}` +
          `${block.main ? `<span class="scheme-tag main">${escape(t("schemeMain"))}</span>` : ""}<strong>${escape(block.name)}</strong></div>` +
          `<p>${escape(block.prompt.split("\n")[0] || t("schemeNoPrompt"))}</p>` +
          `<div class="scheme-chips">${block.start ? webhook : ""}<span>${icon("terminal")}${escape(tools)}</span>${block.mcp ? `<span>${icon("plug")}MCP</span>` : ""}` +
          `${block.subagents ? `<span>${icon("agents")}${escape(t("schemeSubagents"))}</span>` : ""}` +
          // Its own model, or settings of its own, in sight on the canvas.
          `${customized(block) ? `<span>${icon("settings")}${escape((view.data.profiles || []).find((row) => row.id === block.advanced.profile)?.name || t("schemeChipAdvanced"))}</span>` : ""}` +
          `${steps.length ? `<button class="scheme-open" data-action="scheme-open-chat" data-chat="${escape(steps[steps.length - 1].chat)}" title="${escape(t("schemeOpenChat"))}">${icon("chat")}${steps.length}</button>` : ""}</div>` +
          `<span class="scheme-port in"></span><span class="scheme-port out" data-port="${escape(block.id)}" title="${escape(t("schemeDragToLink"))}"></span></div>`;
      }).join("");
      const scheme = view.scheme, place = finishPos();
      const checks = scheme.checks.commands.length, then = [scheme.after.notify && t("schemeChipNotify"),
        scheme.after.git !== "none" && "git " + scheme.after.git, scheme.after.commands.length && `${scheme.after.commands.length} ⌘`].filter(Boolean);
      const finished = run && run.scheme_id === scheme.id ? run.status : "";
      const finish = `<div class="scheme-block scheme-finish${view.selected.kind === "finish" ? " selected" : ""}${finished === "done" ? " sure" : finished === "checking" ? " running" : ""}" data-block="__finish" style="left:${place.x}px;top:${place.y}px">` +
        `<div class="scheme-block-head" data-drag="__finish">${icon("check")}<strong>${escape(t("schemeFinish"))}</strong></div>` +
        `<p>${scheme.done_when ? escape(scheme.done_when) : `<em>${escape(t("schemeFinishHint"))}</em>`}</p>` +
        (scheme.blocks.some((row) => row.main) ? "" : `<p class="scheme-finish-note">${escape(t("schemeNoMain"))}</p>`) +
        `<div class="scheme-chips">${checks ? `<span>${icon("flask")}${escape(t("schemeCardChecks"))}: ${checks}</span>` : ""}` +
        `${then.length ? `<span>${icon("zap")}${escape(then.join(" · "))}</span>` : ""}</div><span class="scheme-port in"></span></div>`;
      document.getElementById("scheme-blocks").innerHTML = blocks + finish;
      drawLinks();
    }
    function center(block, side) {
      return { x: block.x + (side === "out" ? W : 0), y: block.y + H / 2 };
    }
    /* A link's line from one block's out port to another's in port: a curve forward, a loop under
       both when it goes back to the left. Its middle (the curve at t = 0.5) carries its words. */
    function shape(a, b, back = false) {
      const bend = Math.max(60, Math.abs(b.x - a.x) / 2);
      const c1 = back ? { x: a.x + 120, y: a.y + 140 } : { x: a.x + bend, y: a.y };
      const c2 = back ? { x: b.x - 120, y: b.y + 140 } : { x: b.x - bend, y: b.y };
      return {
        d: `M ${a.x} ${a.y} C ${c1.x} ${c1.y}, ${c2.x} ${c2.y}, ${b.x} ${b.y}`,
        mid: { x: (a.x + 3 * c1.x + 3 * c2.x + b.x) / 8, y: (a.y + 3 * c1.y + 3 * c2.y + b.y) / 8 },
      };
    }
    function curve(a, b) {
      return shape(a, b).d;
    }
    function drawLinks(extra) {
      const svg = document.getElementById("scheme-links");
      if (!svg) return;
      const byId = Object.fromEntries(view.scheme.blocks.map((block) => [block.id, block]));
      // Every line first, then every link's words over them: no line crosses another link's words.
      const labels = [];
      const words = (mid, text, extra = "") => `<text x="${mid.x}" y="${mid.y}" text-anchor="middle" dominant-baseline="middle"${extra}>${text}</text>`;
      const paths = view.scheme.links.map((link, index) => {
        const from = byId[link.from], to = byId[link.to];
        if (!from || !to) return "";
        const a = center(from, "out"), b = center(to, "in");
        const back = to.x <= from.x;
        const { d, mid } = shape(a, b, back);
        const selected = view.selected.kind === "link" && view.selected.id === link.id;
        // The user's own condition shows as its words; a template as its name.
        const said = link.kind === "decide" ? `“${link.text || "…"}”` : t("schemeCondition_" + link.kind) + (link.kind === "contains" && link.text ? `: ${link.text}` : "");
        const label = said + (link.context === "fresh" ? " ↺" : "");
        labels.push(`<g class="scheme-link-label${selected ? " selected" : ""}" data-link-label="${escape(link.id)}">` +
          words(mid, `${index + 1}. ${escape(label.length > 40 ? label.slice(0, 39) + "…" : label)}`) + `</g>`);
        return `<g class="scheme-link${selected ? " selected" : ""}${back ? " back" : ""}" data-link="${escape(link.id)}"><title>${escape(said)}</title>` +
          `<path class="hit" d="${d}"></path><path class="line" d="${d}" marker-end="url(#scheme-arrow)"></path></g>`;
      }).join("");
      const place = finishPos();
      const ends = view.scheme.blocks.some((row) => row.main) ? view.scheme.blocks.filter((row) => row.main)
        : view.scheme.blocks.filter((row) => !view.scheme.links.some((link) => link.from === row.id));
      const done = ends.map((block) => {
        const { d, mid } = shape(center(block, "out"), { x: place.x, y: place.y + H / 2 });
        labels.push(`<g class="scheme-link-label done">${words(mid, escape(t("schemeDoneLink")))}</g>`);
        return `<g class="scheme-link done"><path class="line" d="${d}" marker-end="url(#scheme-arrow)"></path></g>`;
      }).join("");
      svg.innerHTML = `<defs><marker id="scheme-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z"></path></marker></defs>` +
        paths + done + labels.join("") + (extra ? `<path class="scheme-draft" d="${extra}"></path>` : "");
    }

    function field(label, input, help = "") {
      return `<div class="setting-field"><label>${escape(label)}</label>${input}${help ? `<small>${escape(help)}</small>` : ""}</div>`;
    }
    const select = (name, options, value) => `<select data-scheme-field="${name}">` +
      options.map(([key, label]) => `<option value="${escape(key)}"${key === value ? " selected" : ""}>${escape(label)}</option>`).join("") + `</select>`;
    const check = (name, label, value) => `<label class="channel-check"><input type="checkbox" data-scheme-field="${name}"${value ? " checked" : ""}>${escape(label)}</label>`;
    // Built when drawn: this module is made before the page has its translations.
    const modes = () => ["acceptEdits", "bypassPermissions", "default", "plan"].map((mode) => [mode, t("webhookMode_" + mode)]);

    function drawInspector() {
      const root = document.getElementById("scheme-inspector");
      if (!root) return;
      const selected = view.selected;
      if (selected.kind === "block") {
        const block = view.scheme.blocks.find((row) => row.id === selected.id);
        if (block) { root.innerHTML = blockForm(block); return; }
      }
      if (selected.kind === "link") {
        const link = view.scheme.links.find((row) => row.id === selected.id);
        if (link) { root.innerHTML = linkForm(link); return; }
      }
      if (selected.kind === "finish") { root.innerHTML = finishForm(view.scheme); return; }
      root.innerHTML = schemeForm(view.scheme);
    }
    /* The scheme's own panel says, in order, what it is, how it starts (by hand, or from another
       program through a webhook made right here), what happens when the work is done (set up in
       the Finish card), and its limits: all of a scheme's life is found where the scheme is. */
    function schemeForm(scheme) {
      return `<h3>${escape(t("schemeSettings"))}</h3>` +
        field(t("channelName"), `<input data-scheme-field="name" value="${escape(scheme.name)}" maxlength="60">`) +
        field(t("webhookFolder"), `<div class="webhook-folder"><input data-scheme-field="project" value="${escape(scheme.project)}" spellcheck="false"><button class="btn" data-action="scheme-folder">${icon("folder")}</button></div>`) +
        check("worktree", t("schemeWorktree"), scheme.worktree) +
        `<small class="scheme-hint">${escape(t("schemeWorktreeHelp"))}</small>` +
        `<h4 class="settings-subheading">${icon("zap")}${escape(t("schemeStarts"))}</h4>` +
        `<section class="scheme-start"><strong>${escape(t("schemeStartManual"))}</strong><small class="scheme-hint">${escape(t("schemeStartManualHelp"))}</small></section>` +
        `<section class="scheme-start" id="scheme-hooks">${hooksPart(scheme)}</section>` +
        check("unattended", t("schemeUnattended"), scheme.unattended) +
        `<small class="scheme-hint">${escape(t("schemeUnattendedHelp"))}</small>` +
        `<h4 class="settings-subheading">${icon("check")}${escape(t("schemeWhenDone"))}</h4>` +
        finishSummary(scheme) +
        `<button class="btn" data-action="scheme-show-finish">${icon("check")}${escape(t("schemeOpenFinish"))}</button>` +
        `<h4 class="settings-subheading">${icon("settings")}${escape(t("schemeLimits"))}</h4>` +
        field(t("schemeMaxSteps"), `<input type="number" min="1" max="100" data-scheme-field="max_steps" value="${escape(scheme.max_steps)}">`, t("schemeMaxStepsHelp")) +
        field(t("webhookPermission"), select("permission_mode", modes(), scheme.permission_mode)) +
        (scheme.id ? `<button class="btn danger" data-action="scheme-delete">${icon("trash")}${escape(t("schemeDelete"))}</button>` : "") +
        `<p class="settings-description">${escape(t("schemeHelp"))}</p>`;
    }
    /* What the Finish card will do, in words, so the panel tells it without opening the card. */
    function finishSummary(scheme) {
      const none = escape(t("schemeSummaryNone"));
      const code = (rows) => rows.map((row) => `<code>${escape(row)}</code>`).join(" ");
      const then = [scheme.after.git !== "none" && escape(t("webhookGit_" + scheme.after.git)),
        scheme.after.commands.length && code(scheme.after.commands), scheme.after.notify && escape(t("schemeChipNotify"))].filter(Boolean);
      const row = (label, value) => `<div><span>${escape(label)}</span>${value}</div>`;
      return `<div class="scheme-summary">` +
        row(t("schemeSummaryDone"), scheme.done_when ? escape(scheme.done_when) : none) +
        row(t("schemeCardChecks"), scheme.checks.commands.length ? code(scheme.checks.commands) : none) +
        row(t("schemeThen"), then.length ? then.join(" · ") : none) + `</div>`;
    }
    /* Webhooks that run this scheme: their addresses, a new one in one click (the webhook server is
       switched on with it), and how to call it, shown once with its token. */
    const NOT_IN_NAME = /[^\p{L}\p{M}\p{N}_ .,()'&+/-]+/gu;  // what a webhook's name cannot hold
    const curlExample = (url, token) => `curl -X POST "${url}" -H "Authorization: Bearer ${token}" -H "Content-Type: application/json" ` +
      `-d '{"message": "The parser broke", "files": [{"name": "run.log", "content": "..."}]}'`;
    const pythonExample = (url, token) => [
      "import json, urllib.request", "",
      'log = open("run.log", encoding="utf-8").read()[-50000:]',
      'body = json.dumps({"message": "The parser broke", "files": [{"name": "run.log", "content": log}]}).encode()',
      `request = urllib.request.Request("${url}", data=body, method="POST",`,
      `    headers={"Authorization": "Bearer ${token}", "Content-Type": "application/json"})`,
      "urllib.request.urlopen(request, timeout=10)"].join("\n");
    function hookUrl(id) {
      const data = view.hooks || {};
      return (data.hooks || []).find((row) => row.id === id)?.url || `${data.base_url || "http://127.0.0.1:" + (data.port || 8787)}/hooks/${id}`;
    }
    function hooksPart(scheme) {
      const head = `<strong>${escape(t("schemeStartWebhook"))}</strong><small class="scheme-hint">${escape(t("schemeStartWebhookHelp"))}</small>`;
      if (!scheme.id) return head + `<p class="notice-block">${escape(t("schemeSaveFirst"))}</p>`;
      const data = view.hooks;
      if (!data) return head;
      const mine = data.hooks.filter((row) => row.scheme === scheme.id);
      const rows = mine.map((row) => `<div class="scheme-hook${row.enabled ? "" : " off"}"><span>${escape(row.name)}</span>` +
        (row.url ? `<button class="icon-button small" data-action="scheme-hook-copy" data-url="${escape(row.url)}" ` +
          `title="${escape(t("webhookCopyUrl"))}" aria-label="${escape(t("webhookCopyUrl"))}">${icon("copy")}</button><code>POST ${escape(row.url)}</code>` : "") + `</div>`).join("");
      const off = mine.length && !data.running
        ? `<p class="notice-block">${escape(data.error || t("schemeHooksOff"))}</p><button class="btn" data-action="scheme-hooks-on">${escape(t("schemeHooksOn"))}</button>` : "";
      const waits = mine.length && !scheme.unattended ? `<p class="notice-block">${escape(t("schemeHookUnattended"))}</p>` : "";
      const token = view.hookToken && mine.some((row) => row.id === view.hookToken.id)
        ? `<div class="scheme-token"><strong>${escape(t("webhookTokenTitle"))}</strong><small class="scheme-hint">${escape(t("webhookTokenHelp"))}</small>` +
          `<pre class="webhook-code">${escape(view.hookToken.value)}</pre>` +
          `<pre class="webhook-code">${escape(pythonExample(hookUrl(view.hookToken.id), view.hookToken.value))}</pre>` +
          `<div class="channel-actions"><button class="btn" data-action="scheme-hook-copy-token">${icon("copy")}${escape(t("webhookCopyToken"))}</button>` +
          `<button class="btn" data-action="scheme-hook-copy-python">${icon("copy")}${escape(t("schemeCopyPython"))}</button>` +
          `<button class="btn" data-action="scheme-hook-copy-curl">${icon("copy")}${escape(t("webhookCopyExample"))}</button>` +
          `<button class="btn" data-action="scheme-hook-token-hide">${escape(t("close"))}</button></div></div>` : "";
      return head + rows + off + waits + token +
        `<div class="channel-actions"><button class="btn" data-action="scheme-hook-add">${icon("plus")}${escape(t("schemeHookAdd"))}</button>` +
        `<button class="btn" data-action="scheme-hook-settings">${icon("settings")}${escape(t("schemeHookSettings"))}</button></div>`;
    }
    async function loadHooks() {
      view.hooks = await rpc("webhooks", {}).catch(() => null);
      const part = document.getElementById("scheme-hooks");
      if (part && view.scheme) part.innerHTML = hooksPart(view.scheme);
      drawBlocks();  // the start block shows that a webhook starts the scheme
    }
    function finishForm(scheme) {
      const lines = (rows) => escape(rows.join("\n"));
      // The checks are there when wanted: folded until a command is in them.
      return `<h3 class="scheme-finish-title">${icon("check")}${escape(t("schemeFinish"))}</h3>` +
        field(t("schemeDoneWhen"), `<textarea data-scheme-field="done_when" rows="4" placeholder="${escape(t("schemeDoneWhenPlaceholder"))}">${escape(scheme.done_when)}</textarea>`, t("schemeDoneWhenHelp")) +
        (scheme.blocks.some((row) => row.main) ? "" : `<p class="notice-block">${escape(t("schemeNoMain"))}</p>`) +
        `<details class="scheme-optional"${scheme.checks.commands.length ? " open" : ""}><summary>${icon("flask")}${escape(t("schemeChecks"))}` +
        `<small>${escape(t("schemeOptional"))}</small></summary>` +
        field(t("schemeChecksCommands"), `<textarea data-scheme-field="checks.commands" rows="3" spellcheck="false" placeholder="pytest -q&#10;npm run build">${lines(scheme.checks.commands)}</textarea>`, t("schemeChecksHelp")) +
        field(t("schemeOnFail"), select("checks.on_fail", [["stop", t("schemeOnFailStop")],
          ...scheme.blocks.map((row) => [row.id, t("schemeOnFailBack").replace("{name}", row.name)])], scheme.checks.on_fail)) +
        `</details>` +
        `<h4 class="settings-subheading">${icon("zap")}${escape(t("schemeThen"))}</h4>` +
        check("after.notify", t("schemeNotify"), scheme.after.notify) +
        field(t("webhookGit"), select("after.git", [["none", t("webhookGit_none")], ["commit", t("webhookGit_commit")], ["push", t("webhookGit_push")]], scheme.after.git)) +
        field(t("schemeThenCommands"), `<textarea data-scheme-field="after.commands" rows="3" spellcheck="false" placeholder="python parser.py --once">${lines(scheme.after.commands)}</textarea>`, t("schemeThenCommandsHelp")) +
        check("close_engines", t("schemeCloseEngines"), scheme.close_engines);
    }
    function blockForm(block) {
      const tools = view.data.tools || [];
      const list = block.tools === "chosen"
        ? (tools.length ? `<div class="scheme-tool-list">${tools.map((tool) => `<label class="channel-check" title="${escape(tool.description)}"><input type="checkbox" data-scheme-tool="${escape(tool.name)}"${block.tool_list.includes(tool.name) ? " checked" : ""}>${escape(tool.name)}${tool.destructive ? " ✎" : ""}</label>`).join("")}</div>`
          : `<p class="settings-description">${escape(t("schemeToolsUnknown"))}</p>`) : "";
      return `<h3>${escape(t("schemeBlock"))}</h3>` +
        field(t("channelName"), `<input data-scheme-field="block.name" value="${escape(block.name)}" maxlength="40">`) +
        field(t("schemePrompt"), `<textarea data-scheme-field="block.prompt" rows="9" spellcheck="false" placeholder="${escape(t("schemePromptPlaceholder"))}">${escape(block.prompt)}</textarea>`, t("schemePromptHelp")) +
        check("block.start", t("schemeStartHelp"), block.start) + check("block.main", t("schemeMainHelp"), block.main) +
        (block.main ? `<p class="settings-description">${escape(t("schemeMainDoneHint"))}</p>` : "") +
        field(t("schemeToolsLabel"), select("block.tools", ["all", "read", "chosen", "none"].map((mode) => [mode, t("schemeTools_" + mode)]), block.tools)) + list +
        check("block.mcp", t("schemeMcp"), block.mcp) + check("block.subagents", t("schemeSubagentsHelp"), block.subagents) +
        field(t("webhookPermission"), select("block.permission_mode", [["", t("schemeInherit")], ...modes()], block.permission_mode)) +
        field(t("schemeAsks"), select("block.asks", [["sender", t("schemeAsks_sender")], ["user", t("schemeAsks_user")]], block.asks || "sender"),
          t("schemeAsksHelp")) +
        advancedForm(block) +
        `<button class="btn danger" data-action="scheme-remove">${icon("trash")}${escape(t("schemeRemoveBlock"))}</button>`;
    }

    /* A block's advanced settings: everything its own, from the model and provider to the
       temperature, its MCP servers and tools and its subagents. An empty field, or "inherit",
       keeps the app's setting, shown as the field's hint. */
    const NUMBERS = { model: [["context_tokens", "contextLimit", "model_context_tokens", 1024, 10000000],
      ["silence_timeout", "modelSilence", "model_silence_timeout", 0, 3600]],
      tools: [["tool_concurrency", "concurrency", "max_tool_concurrency", 1, 64]],
      subagents: [["subagents_max", "subagentsConcurrent", "subagents_max_concurrent", 1, 8],
        ["subagents_turns", "subagentsMaxTurns", "subagents_max_turns", 0, 1000000],
        ["subagents_timeout", "subagentsTimeout", "subagents_timeout", 0, 604800]] };
    const SAMPLING = [["temperature", 0, 2, 0.05], ["top_p", 0, 1, 0.01], ["top_k", 0, 1000, 1], ["min_p", 0, 1, 0.01],
      ["repetition_penalty", 0.5, 2, 0.01], ["presence_penalty", -2, 2, 0.05], ["frequency_penalty", -2, 2, 0.05],
      ["max_tokens", 1, 1000000, 1], ["seed", -1, 2147483647, 1]];
    const SWITCHES = { skills: ["enableSkills", "skills_enabled"], memory: ["persistentMemory", "persistent_memory"],
      vision: ["vision", "vision_enabled"], subagents_tools: ["subagentsTools", "subagents_allow_tools"],
      subagents_mcp: ["subagentsMcp", "subagents_allow_mcp"] };
    const EFFORT = { low: "Low", medium: "Medium", high: "High" };
    function advancedOf(block) {
      const now = block.advanced || {};
      block.advanced = { profile: "", reasoning: "", mcp_servers: [], mcp_tools_off: [],
        ...Object.fromEntries(Object.keys(SWITCHES).map((key) => [key, ""])),
        ...Object.fromEntries(Object.values(NUMBERS).flat().map(([key]) => [key, null])),
        ...now, sampling: { ...(now.sampling || {}) } };
      return block.advanced;
    }
    function customized(block) {
      const adv = advancedOf(block);
      return !!(adv.profile || adv.reasoning || Object.keys(adv.sampling).length || adv.mcp_servers.length || adv.mcp_tools_off.length
        || Object.keys(SWITCHES).some((key) => adv[key]) || Object.values(NUMBERS).flat().some(([key]) => adv[key] != null));
    }
    function advancedForm(block) {
      const adv = advancedOf(block), inherited = view.data.inherited || {};
      const profiles = view.data.profiles || [];
      const profile = profiles.find((row) => row.id === adv.profile);
      const heading = (ic, label) => `<h4 class="settings-subheading">${icon(ic)}${escape(label)}</h4>`;
      const number = ([key, label, option, min, max]) => field(t(label), `<input type="number" min="${min}" max="${max}" data-scheme-field="adv.${key}" ` +
        `value="${adv[key] ?? ""}" placeholder="${escape(String(inherited[option] ?? ""))}">`);
      const onOff = (key) => {
        const [label, option] = SWITCHES[key];
        return field(t(label), select("adv." + key, [["", `${t("inherit")} (${t(inherited[option] ? "schemeOn" : "schemeOff")})`],
          ["on", t("schemeOn")], ["off", t("schemeOff")]], adv[key]));
      };
      const choices = [["", t("schemeProfileMain")], ...profiles.map((row) => [row.id, `${row.name} · ${row.model}`])];
      if (adv.profile && !profile) choices.push([adv.profile, "? " + adv.profile]);  // removed from Settings since
      const reasoning = inherited.reasoning === "off" ? t("reasoningOff") : EFFORT[inherited.reasoning] || "";
      const model = heading("cpu", t("schemeSectionModel")) +
        field(t("external"), select("adv.profile", choices, adv.profile), t("schemeProfileHelp")) +
        field(t("webhookModel"), `<input data-scheme-field="block.model" value="${escape(block.model)}" placeholder="${escape(profile ? profile.model : t("webhookModelPlaceholder"))}">`) +
        field(t("reasoning"), select("adv.reasoning", [["", `${t("inherit")}${reasoning ? ` (${reasoning})` : ""}`], ["off", t("reasoningOff")],
          ...Object.entries(EFFORT)], adv.reasoning)) +
        `<div class="scheme-grid">${NUMBERS.model.map(number).join("")}</div>`;
      const generation = heading("spark", t("generation")) + `<div class="scheme-grid">` + SAMPLING.map(([key, min, max, step]) =>
        field(t("sampling_" + key), `<input type="number" min="${min}" max="${max}" step="${step}" data-scheme-field="adv.sampling.${key}" ` +
          `value="${adv.sampling[key] ?? ""}" placeholder="${escape(String(inherited.sampling?.[key] ?? t("externalReasoningDefault")))}">`)).join("") + `</div>`;
      const tools = heading("terminal", t("schemeSectionTools")) + `<div class="scheme-grid">${NUMBERS.tools.map(number).join("")}` +
        ["skills", "memory", "vision"].map(onOff).join("") + `</div>`;
      const servers = view.data.mcp || [];
      const mcp = !block.mcp ? "" : heading("plug", t("mcp")) + (servers.length
        ? `<small class="scheme-hint">${escape(t("schemeMcpServersHelp"))}</small>` + servers.map((server) => {
          const names = view.data.mcp_tools?.[server] || [];
          return `<div class="scheme-mcp"><label class="channel-check"><input type="checkbox" data-scheme-mcp="${escape(server)}"${adv.mcp_servers.includes(server) ? " checked" : ""}>${escape(server)}</label>` +
            (names.length ? `<div class="scheme-tool-list">${names.map((name) => {
              const pair = `${server}/${name}`;
              return `<label class="channel-check"><input type="checkbox" data-scheme-mcp-tool="${escape(pair)}"${adv.mcp_tools_off.includes(pair) ? "" : " checked"}>${escape(name)}</label>`;
            }).join("")}</div>` : `<small class="scheme-hint">${escape(t("schemeMcpToolsUnknown"))}</small>`) + `</div>`;
        }).join("") : `<p class="settings-description">${escape(t("schemeMcpNone"))}</p>`);
      const subagents = !block.subagents ? "" : heading("agents", t("subagents")) +
        `<div class="scheme-grid">${NUMBERS.subagents.map(number).join("")}${["subagents_tools", "subagents_mcp"].map(onOff).join("")}</div>`;
      // Folded unless the block has settings of its own, or the user opened it.
      if (view.advancedFor !== block.id) {
        view.advancedFor = block.id;
        view.advancedOpen = null;
      }
      const open = view.advancedOpen ?? customized(block);
      return `<details class="scheme-optional scheme-advanced" data-advanced${open ? " open" : ""}><summary>${icon("settings")}${escape(t("schemeAdvanced"))}` +
        `<small>${escape(t("schemeOptional"))}</small></summary><div class="scheme-advanced-body">` +
        `<small class="scheme-hint">${escape(t("schemeAdvancedHelp"))}</small>${model}${generation}${tools}${mcp}${subagents}</div></details>`;
    }
    /* A link's condition in words: the template's words, or the user's own (kind "decide"). */
    const words = (link) => link.kind === "decide" ? link.text : t("schemeConditionText_" + link.kind);
    function linkForm(link) {
      const name = (id) => view.scheme.blocks.find((row) => row.id === id)?.name || "?";
      // Every condition but "mentions" is a sentence the user may change: the template's words
      // fill it, and changing them makes it the user's own, which the block judges itself.
      const text = link.kind === "contains"
        ? field(t("schemeContainsText"), `<input data-scheme-field="link.text" value="${escape(link.text)}">`)
        : field(t("schemeDecideText"), `<textarea data-scheme-field="link.words" rows="3" placeholder="${escape(t("schemeDecidePlaceholder"))}">${escape(words(link))}</textarea>`,
          t(link.kind === "decide" ? "schemeWordsOwn" : "schemeWordsTemplate"));
      return `<h3>${escape(t("schemeLink"))}</h3><p class="scheme-link-title">${escape(name(link.from))} → ${escape(name(link.to))}</p>` +
        field(t("schemeConditionLabel"), select("link.kind", ["always", "confident", "unsure", "contains", "decide"].map((kind) => [kind, t("schemeCondition_" + kind)]), link.kind),
          link.kind === "contains" ? t("schemeConditionHelp_contains") : "") + text +
        field(t("schemeContext"), select("link.context", [["keep", t("schemeContext_keep")], ["fresh", t("schemeContext_fresh")]], link.context), t("schemeContextHelp")) +
        `<p class="settings-description">${escape(t("schemeLinkOrder"))}</p>` +
        `<button class="btn danger" data-action="scheme-remove">${icon("trash")}${escape(t("schemeRemoveLink"))}</button>`;
    }
    function drawRuns() {
      const root = document.getElementById("scheme-runs");
      if (!root) return;
      const runs = (view.data.runs || []).filter((run) => run.scheme_id === view.scheme.id).slice(-5).reverse();
      root.innerHTML = runs.length ? runs.map((run) =>
        `<button class="scheme-run ${escape(run.status)}" data-action="scheme-open-chat" data-chat="${escape(run.chat)}">` +
        `<strong>${escape(t("schemeRunStatus_" + run.status))}</strong><span>${escape(run.task.split("\n")[0].slice(0, 60))}</span>` +
        `<small>${escape(run.status !== "running" ? run.reason || "" : run.asking ? `${t("schemeAskedBlock")}: ${run.asking}` : run.current_block)} · ${run.steps.length} ${escape(t("schemeSteps"))}</small></button>` +
        (run.status === "running" ? `<button class="btn" data-action="scheme-stop" data-run="${escape(run.id)}">${icon("stop")}${escape(t("schemeStop"))}</button>` : "")).join("")
        : `<span class="settings-description">${escape(t("schemeNoRuns"))}</span>`;
    }

    /* Editing ---------------------------------------------------------------------------------- */
    function touched() {
      view.dirty = view.edited = true;
      const save = document.querySelector('[data-action="scheme-save"]');
      if (save) save.textContent = t("schemeSave") + " •";
    }
    function changed(target) {
      const name = target.dataset.schemeField;
      if (target.dataset.schemeTool) {
        const block = view.scheme.blocks.find((row) => row.id === view.selected.id);
        block.tool_list = block.tool_list.filter((tool) => tool !== target.dataset.schemeTool);
        if (target.checked) block.tool_list.push(target.dataset.schemeTool);
        touched();
        drawBlocks();
        return;
      }
      if (target.dataset.schemeMcp || target.dataset.schemeMcpTool) {
        // A block's MCP servers (ticked: chosen) and the MCP tools it goes without (unticked).
        const block = view.selected.kind === "block" && view.scheme.blocks.find((row) => row.id === view.selected.id);
        if (!block || !target.isConnected) return;
        const adv = advancedOf(block);
        const server = target.dataset.schemeMcp, pair = target.dataset.schemeMcpTool;
        if (server) adv.mcp_servers = [...adv.mcp_servers.filter((row) => row !== server), ...(target.checked ? [server] : [])];
        else adv.mcp_tools_off = [...adv.mcp_tools_off.filter((row) => row !== pair), ...(target.checked ? [] : [pair])];
        touched();
        drawBlocks();
        return;
      }
      // A field left for another block or link sends its "change" after the form was drawn
      // anew: what it typed is already in (on "input"), and it belongs to nothing on show now.
      if (!name || !target.isConnected) return;
      if (name.startsWith("adv.")) {
        // A block's advanced setting: empty is "inherit"; a number half typed ("-", "0.") waits.
        const block = view.selected.kind === "block" && view.scheme.blocks.find((row) => row.id === view.selected.id);
        if (!block) return;
        const adv = advancedOf(block);
        const [, key, inner] = name.split(".");
        const raw = target.value.trim(), number = Number(raw);
        if (target.type === "number" && raw !== "" && Number.isNaN(number)) return;
        if (key === "sampling") {
          if (raw === "") delete adv.sampling[inner];
          else adv.sampling[inner] = number;
        } else {
          adv[key] = target.type === "number" ? (raw === "" ? null : number) : raw;
        }
        if (key === "profile") drawInspector();  // the model's hint follows the profile
        touched();
        drawBlocks();
        return;
      }
      const value = target.type === "checkbox" ? target.checked : target.type === "number" ? Number(target.value) : target.value;
      const [scope, key] = name.includes(".") ? name.split(".") : ["scheme", name];
      if ((scope === "block" || scope === "link") && view.selected.kind !== scope) return;
      if (scope === "block") {
        const block = view.scheme.blocks.find((row) => row.id === view.selected.id);
        if (!block) return;
        if ((key === "start" || key === "main") && value) view.scheme.blocks.forEach((row) => { row[key] = false; });
        block[key] = value;
        if (["tools", "mcp", "subagents"].includes(key)) drawInspector();
      } else if (scope === "link") {
        const link = view.scheme.links.find((row) => row.id === view.selected.id);
        if (!link) return;
        if (key === "words") {
          // The template's words changed: the condition is the user's own now. The form stays as
          // it is (the cursor is in it); only the template's name and the hints follow.
          link.text = value;
          if (link.kind !== "decide") {
            link.kind = "decide";
            const pick = document.querySelector('#scheme-inspector [data-scheme-field="link.kind"]');
            if (pick) pick.value = "decide";
            const hint = target.closest(".setting-field").querySelector("small");
            if (hint) hint.textContent = t("schemeWordsOwn");
          }
        } else if (key === "kind") {
          link.kind = value;
          link.text = "";  // a template's words, or a fresh condition to write
          drawInspector();
        } else {
          link[key] = value;
        }
      } else if (scope === "after" || scope === "checks") {
        view.scheme[scope][key] = key === "commands" ? String(value).split("\n").map((row) => row.trim()).filter(Boolean) : value;
      } else {
        view.scheme[key] = value;
      }
      touched();
      drawBlocks();
    }
    function point(event) {
      // A point on the scheme itself, whatever its zoom and position.
      const box = document.getElementById("scheme-canvas").getBoundingClientRect();
      return { x: (UiZoom.page(event.clientX - box.left) - view.pan.x) / view.zoom, y: (UiZoom.page(event.clientY - box.top) - view.pan.y) / view.zoom };
    }
    function wire() {
      const canvas = document.getElementById("scheme-canvas");
      const modal = document.querySelector(".schemes-modal");
      modal.addEventListener("input", (event) => {
        if (event.target.matches("[data-scheme-field]") && event.target.type !== "checkbox" && event.target.tagName !== "SELECT") changed(event.target);
      });
      modal.addEventListener("change", (event) => {
        if (event.target.id === "scheme-pick") return pick(event.target.value);
        if (event.target.matches("[data-scheme-field], [data-scheme-tool], [data-scheme-mcp], [data-scheme-mcp-tool]")) changed(event.target);
      });
      // The advanced settings stay open or folded as the user left them ("toggle" does not bubble).
      modal.addEventListener("toggle", (event) => {
        if (event.target.matches?.("[data-advanced]")) view.advancedOpen = event.target.open;
      }, true);
      canvas.addEventListener("contextmenu", (event) => {
        event.preventDefault();
        const block = event.target.closest("[data-block]");
        const link = event.target.closest("[data-link]");
        if (block?.dataset.block === "__finish") view.selected = { kind: "finish" };
        else if (block) view.selected = { kind: "block", id: block.dataset.block };
        else if (link) view.selected = { kind: "link", id: link.dataset.link };
        else view.selected = { kind: "scheme" };
        drawBlocks();
        drawInspector();
        menu(event);
      });
      modal.addEventListener("pointerdown", (event) => { if (!event.target.closest(".scheme-menu")) closeMenu(); }, true);
      // Ctrl + wheel (a touchpad pinch too) zooms the scheme instead of the page; the wheel alone moves it.
      canvas.addEventListener("wheel", (event) => {
        event.preventDefault();
        closeMenu();
        if (event.ctrlKey || event.metaKey) {
          zoomTo(view.zoom * Math.exp(-event.deltaY * 0.0015), { x: event.clientX, y: event.clientY });
          return;
        }
        const sideways = event.shiftKey && !event.deltaX;
        view.pan = { x: view.pan.x - (sideways ? event.deltaY : event.deltaX), y: view.pan.y - (sideways ? 0 : event.deltaY) };
        placeStage();
      }, { passive: false });
      const splitter = document.getElementById("scheme-splitter");
      splitter.addEventListener("pointerdown", (event) => { if (event.button === 0) panelDrag(event); });
      splitter.addEventListener("dblclick", () => panelWidth(PANEL.width));
      splitter.addEventListener("keydown", (event) => {
        if (!["ArrowLeft", "ArrowRight"].includes(event.key)) return;
        event.preventDefault();
        const wider = (event.key === "ArrowLeft") !== rtl();
        panelWidth(currentPanel() + (wider ? 1 : -1) * (event.shiftKey ? 64 : 16));
      });
      modal.querySelector(".schemes-head").addEventListener("dblclick", (event) => {
        if (!event.target.closest("button, input, select")) maximize();
      });
      canvas.addEventListener("pointerdown", (event) => {
        if (event.button === 2) return;
        const port = event.target.closest("[data-port]");
        const head = event.target.closest("[data-drag]");
        const block = event.target.closest("[data-block]");
        const link = event.target.closest("[data-link]");
        if (event.target.closest("button")) return;
        if (port) return linkDrag(event, port.dataset.port);
        if (head || block) {
          const id = (head || block).dataset.drag || block.dataset.block;
          view.selected = id === "__finish" ? { kind: "finish" } : { kind: "block", id };
          drawInspector();
          return blockDrag(event, id);
        }
        if (link) {
          view.selected = { kind: "link", id: link.dataset.link };
          drawBlocks();
          drawInspector();
          return;
        }
        view.selected = { kind: "scheme" };
        drawBlocks();
        drawInspector();
        panDrag(event);
      });
    }
    /* The right-click menu: what can be done with what was clicked. */
    function menu(event) {
      closeMenu();
      const at = point(event);
      const item = (action, label, extra = "") => `<button data-action="${action}"${extra}>${escape(label)}</button>`;
      const { kind, id } = view.selected;
      let rows = [];
      if (kind === "block") {
        const block = view.scheme.blocks.find((row) => row.id === id);
        rows = [item("scheme-menu-edit", t("schemeMenuEdit")),
          block.start ? "" : item("scheme-menu-start", t("schemeMenuStart")),
          item("scheme-menu-main", t(block.main ? "schemeMenuNotMain" : "schemeMenuMain")),
          item("scheme-menu-duplicate", t("schemeMenuDuplicate")), "<hr>",
          item("scheme-remove", t("schemeMenuDelete"), ' class="danger"')];
      } else if (kind === "link") {
        rows = [item("scheme-menu-edit", t("schemeMenuEdit")), "<hr>", item("scheme-remove", t("schemeMenuDelete"), ' class="danger"')];
      } else if (kind === "finish") {
        rows = [item("scheme-menu-edit", t("schemeMenuEdit"))];
      } else {
        rows = [item("scheme-menu-add", t("schemeMenuAdd"), ` data-x="${Math.round(at.x)}" data-y="${Math.round(at.y)}"`)];
      }
      const box = document.querySelector(".schemes-modal").getBoundingClientRect();
      const node = document.createElement("div");
      node.className = "scheme-menu";
      node.setAttribute("role", "menu");
      node.innerHTML = rows.join("");
      node.style.left = `${UiZoom.page(event.clientX - box.left)}px`;
      node.style.top = `${UiZoom.page(event.clientY - box.top)}px`;
      document.querySelector(".schemes-modal").append(node);
      node.querySelector("button")?.focus();
    }
    function closeMenu() {
      const open = document.querySelector(".scheme-menu");
      open?.remove();
      return !!open;
    }
    /* A block (with its links) or a link goes after a yes. */
    function remove() {
      const { kind, id } = view.selected;
      if (kind === "block") {
        const block = view.scheme.blocks.find((row) => row.id === id);
        if (!block || !confirm(t("schemeDeleteBlockConfirm").replace("{name}", block.name))) return;
        view.scheme.blocks = view.scheme.blocks.filter((row) => row.id !== id);
        view.scheme.links = view.scheme.links.filter((row) => row.from !== id && row.to !== id);
        if (block.start && view.scheme.blocks[0]) view.scheme.blocks[0].start = true;
      } else if (kind === "link") {
        if (!confirm(t("schemeDeleteLinkConfirm"))) return;
        view.scheme.links = view.scheme.links.filter((row) => row.id !== id);
      } else {
        return;
      }
      view.selected = { kind: "scheme" };
      touched();
      draw();
    }
    function addBlock(x, y) {
      const block = { id: uid(), name: `${t("schemeBlock")} ${view.scheme.blocks.length + 1}`, prompt: "", tools: "all", tool_list: [],
        x: Math.round(x), y: Math.round(y), start: !view.scheme.blocks.length, main: false, mcp: false, subagents: false,
        model: "", permission_mode: "" };
      view.scheme.blocks.push(block);
      view.selected = { kind: "block", id: block.id };
      touched();
      draw();
    }
    function follow(event, move, end) {
      event.preventDefault();
      const up = (done) => {
        removeEventListener("pointermove", move);
        removeEventListener("pointerup", up);
        end?.(done);
      };
      addEventListener("pointermove", move);
      addEventListener("pointerup", up);
    }
    function blockDrag(event, id) {
      if (id === "__finish") view.scheme.finish = { ...finishPos() };
      const block = id === "__finish" ? view.scheme.finish : view.scheme.blocks.find((row) => row.id === id);
      const start = { x: event.clientX, y: event.clientY, bx: block.x, by: block.y };
      let moved = false;
      follow(event, (move) => {
        block.x = Math.round(start.bx + UiZoom.page(move.clientX - start.x) / view.zoom);
        block.y = Math.round(start.by + UiZoom.page(move.clientY - start.y) / view.zoom);
        moved = true;
        const node = document.querySelector(`[data-block="${CSS.escape(id)}"]`);
        if (node) { node.style.left = block.x + "px"; node.style.top = block.y + "px"; }
        drawLinks();
      }, () => { if (moved) touched(); drawBlocks(); });
    }
    function panDrag(event) {
      const start = { x: event.clientX, y: event.clientY, px: view.pan.x, py: view.pan.y };
      follow(event, (move) => {
        view.pan = { x: start.px + UiZoom.page(move.clientX - start.x), y: start.py + UiZoom.page(move.clientY - start.y) };
        placeStage();
      });
    }
    /* A new link, dragged from a block's dot: the block under the pointer lights up as the one it
       will join. Two blocks have one link each way: dropped on a block already linked, the link
       there is chosen instead of a second one under it. */
    function linkDrag(event, from) {
      const source = view.scheme.blocks.find((row) => row.id === from);
      const targetAt = (at) => {
        const node = document.elementFromPoint(at.clientX, at.clientY)?.closest("[data-block]");
        return node && node.dataset.block !== from && node.dataset.block !== "__finish" ? node : null;
      };
      const mark = (node) => document.querySelectorAll(".scheme-block").forEach((row) => row.classList.toggle("link-target", row === node));
      document.body.classList.add("scheme-linking");
      follow(event, (move) => {
        drawLinks(curve(center(source, "out"), point(move)));
        mark(targetAt(move));
      }, (up) => {
        document.body.classList.remove("scheme-linking");
        mark(null);
        const to = up && targetAt(up)?.dataset.block;
        if (to) {
          const same = view.scheme.links.find((row) => row.from === from && row.to === to);
          if (same) {
            view.selected = { kind: "link", id: same.id };
            toast(t("schemeLinkExists"));
          } else {
            const link = { id: uid(), from, to, kind: "always", text: "", context: "keep" };
            view.scheme.links.push(link);
            view.selected = { kind: "link", id: link.id };
            touched();
          }
          drawInspector();
        }
        drawBlocks();
      });
    }
    async function pick(id) {
      if (view.dirty && !confirm(t("schemeDiscard"))) { drawHead(); return; }
      const row = view.data.schemes.find((item) => item.id === id);
      if (row) view.scheme = copy((row));
      view.selected = { kind: "scheme" };
      view.dirty = view.edited = false;
      draw();
      fit();  // another scheme: all of it in view
    }

    async function handle(action, data) {
      if (!action.startsWith("scheme")) return false;
      closeMenu();
      switch (action) {
        case "schemes-open":
          await open();
          return true;
        case "scheme-new":
          if (view.dirty && !confirm(t("schemeDiscard"))) return true;
          view.scheme = template(data.kind);
          view.selected = { kind: "scheme" };
          view.dirty = true;
          view.edited = false;
          draw();
          fit();
          return true;
        case "scheme-add-block": {
          // In the middle of what shows, at any zoom.
          const box = document.getElementById("scheme-canvas").getBoundingClientRect();
          addBlock((UiZoom.page(box.width) / 2 - view.pan.x) / view.zoom - W / 2, (UiZoom.page(box.height) / 2 - view.pan.y) / view.zoom - H / 2);
          return true;
        }
        case "scheme-zoom-in":
        case "scheme-zoom-out":
          zoomTo(view.zoom * (action === "scheme-zoom-in" ? 1.2 : 1 / 1.2));
          return true;
        case "scheme-zoom-reset":
          zoomTo(1);
          return true;
        case "scheme-zoom-fit":
          fit();
          return true;
        case "scheme-maximize":
          maximize();
          return true;
        case "scheme-menu-add":
          addBlock(Number(data.x) - W / 2, Number(data.y) - 20);
          return true;
        case "scheme-remove":
          remove();
          return true;
        case "scheme-menu-edit":
          document.querySelector("#scheme-inspector input, #scheme-inspector textarea")?.focus();
          return true;
        case "scheme-menu-start":
        case "scheme-menu-main": {
          const key = action === "scheme-menu-start" ? "start" : "main";
          const block = view.scheme.blocks.find((row) => row.id === view.selected.id);
          if (!block) return true;
          const value = key === "start" ? true : !block.main;
          view.scheme.blocks.forEach((row) => { if (value) row[key] = false; });
          block[key] = value;
          touched();
          draw();
          return true;
        }
        case "scheme-menu-duplicate": {
          const block = view.scheme.blocks.find((row) => row.id === view.selected.id);
          if (!block) return true;
          const names = new Set(view.scheme.blocks.map((row) => row.name));
          let name = t("schemeCopyName").replace("{name}", block.name).slice(0, 40), index = 2;
          while (names.has(name)) name = `${t("schemeCopyName").replace("{name}", block.name)} ${index++}`.slice(0, 40);
          const copy = { ...JSON.parse(JSON.stringify(block)), id: uid(), name, x: block.x + 30, y: block.y + H + 40, start: false, main: false };
          view.scheme.blocks.push(copy);
          view.selected = { kind: "block", id: copy.id };
          touched();
          draw();
          return true;
        }
        case "scheme-folder": {
          const folder = await rpc("workspace_folder", { title: t("webhookFolder") });
          if (folder) { view.scheme.project = folder; touched(); drawInspector(); }
          return true;
        }
        case "scheme-save":
          try {
            const result = await rpc("scheme_save", view.scheme);
            view.data = result;
            view.scheme = copy((result.schemes.find((row) => row.id === result.id)));
            view.dirty = view.edited = false;
            toast(t("schemeSaved"));
            draw();
          } catch (error) {
            toast(error.message, true);
          }
          return true;
        case "scheme-delete":
          if (!view.scheme.id || !confirm(t("schemeDeleteConfirm").replace("{name}", view.scheme.name))) return true;
          view.data = await rpc("scheme_delete", { id: view.scheme.id });
          view.scheme = view.data.schemes[0] ? copy(view.data.schemes[0]) : template("template");
          view.dirty = !view.data.schemes.length;
          view.edited = false;
          draw();
          return true;
        case "scheme-run": {
          const task = document.getElementById("scheme-task").value.trim();
          if (!task) { toast(t("schemeTaskNeeded"), true); document.getElementById("scheme-task").focus(); return true; }
          if (view.dirty) {
            const result = await rpc("scheme_save", view.scheme).catch((error) => { toast(error.message, true); return null; });
            if (!result) return true;
            view.scheme = copy((result.schemes.find((row) => row.id === result.id)));
            view.dirty = view.edited = false;
          }
          try {
            view.data = await rpc("scheme_run", { id: view.scheme.id, task });
            document.getElementById("scheme-task").value = "";
            // The first run of a block with chosen tools waits for the engine's tool list.
            toast(t(view.data.waiting ? "schemeWaitingTools" : "schemeStarted"));
            view.awaiting = view.data.waiting ? Date.now() : 0;
            draw();
            poll();
          } catch (error) {
            toast(error.message, true);
          }
          return true;
        }
        case "scheme-stop":
          view.data = await rpc("scheme_stop", { run: data.run });
          draw();
          return true;
        case "scheme-open-chat":
          if (holdsClose(() => openChat(data.chat))) return true;
          closeModal();
          await openChat(data.chat);
          return true;
        case "scheme-show-finish":
          view.selected = { kind: "finish" };
          drawBlocks();
          drawInspector();
          return true;
        case "scheme-hook-add":
        case "scheme-hooks-on": {
          if (!view.scheme.id) return true;
          try {
            // A webhook is useless while its server is off: switched on with it, as it was set.
            let hooks = view.hooks || await rpc("webhooks", {});
            if (!hooks.enabled || !hooks.running)
              hooks = await rpc("webhooks_configure", { enabled: true, host: hooks.host || "127.0.0.1", port: hooks.port || 8787, public_url: hooks.public_url || "" });
            view.hooks = hooks;
            if (action === "scheme-hook-add") {
              const name = view.scheme.name.replace(NOT_IN_NAME, " ").replace(/\s+/g, " ").trim().slice(0, 60) || t("schemeSettings");
              const result = await rpc("webhook_save", { id: "", name, scheme: view.scheme.id, project: "", instructions: "", permission_mode: "acceptEdits",
                model: "", git: "none", after_command: "", notify: true, close_engine: true, enabled: true });
              view.hooks = result;
              view.hookToken = result.token ? { id: result.id, value: result.token } : null;
            }
          } catch (error) {
            toast(error.message, true);
          }
          drawInspector();
          drawBlocks();
          return true;
        }
        case "scheme-hook-copy":
          await rpc("copy", { text: data.url });
          toast(t("copied"));
          return true;
        case "scheme-hook-copy-token":
        case "scheme-hook-copy-python":
        case "scheme-hook-copy-curl": {
          const token = view.hookToken;
          if (!token) return true;
          const url = hookUrl(token.id);
          await rpc("copy", { text: action === "scheme-hook-copy-token" ? token.value
            : action === "scheme-hook-copy-python" ? pythonExample(url, token.value) : curlExample(url, token.value) });
          toast(t("copied"));
          return true;
        }
        case "scheme-hook-token-hide":
          view.hookToken = null;
          drawInspector();
          return true;
        case "scheme-hook-settings":
          // All the webhooks, the server's address and each webhook's own instructions.
          if (holdsClose(() => openSettings("webhooks"))) return true;
          closeModal();
          await openSettings("webhooks");
          return true;
        case "scheme-close-keep":
          view.afterClose = null;
          document.querySelector(".schemes-modal .settings-confirm")?.remove();
          return true;
        case "scheme-close-discard":
        case "scheme-close-save": {
          if (action === "scheme-close-save") {
            const result = await rpc("scheme_save", view.scheme).catch((error) => { toast(error.message, true); return null; });
            document.querySelector(".schemes-modal .settings-confirm")?.remove();
            if (!result) return true;  // not saved (a check failed): the window stays, with the changes
            view.data = result;
            toast(t("schemeSaved"));
          }
          const then = view.afterClose;
          view.afterClose = null;
          view.dirty = view.edited = false;
          closeModal();
          if (then) await then();
          return true;
        }
        default:
          return false;
      }
    }
    /* Closing with changes not saved asks first, as Settings does: keep editing, close without
       saving, or save and close; `then` runs once the window is closed. True when it asked. */
    function holdsClose(then = null) {
      const dialog = document.querySelector(".schemes-modal");
      if (!dialog || !view.edited) return false;
      view.afterClose = then;
      if (!dialog.querySelector(".settings-confirm")) {
        dialog.insertAdjacentHTML("beforeend",
          `<div class="settings-confirm" role="alertdialog" aria-modal="true" aria-labelledby="scheme-confirm-title"><div class="settings-confirm-box">` +
          `<h3 id="scheme-confirm-title">${escape(t("settingsUnsavedTitle"))}</h3><p>${escape(t("schemeDiscard"))}</p>` +
          `<div class="settings-confirm-actions"><button class="btn" data-action="scheme-close-keep">${escape(t("settingsKeepEditing"))}</button>` +
          `<button class="btn danger" data-action="scheme-close-discard">${escape(t("settingsDiscard"))}</button>` +
          `<button class="btn primary" data-action="scheme-close-save">${escape(t("settingsSaveClose"))}</button></div></div></div>`);
      }
      dialog.querySelector('[data-action="scheme-close-keep"]').focus();
      return true;
    }
    return { open, handle, update, holdsClose };
  } };
})();
