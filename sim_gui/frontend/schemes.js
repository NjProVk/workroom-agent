/* Schemes: a canvas of agent blocks and the links between them (Schemes in the sidebar).
   Drag a block by its head, drag from its right-hand dot to another block to link them, click a
   block, a link or the empty canvas to edit it on the right, drag the canvas to move around.
   A run shows on the canvas: the block at work, the ones that were sure and the ones that were not. */
window.SchemesPage = (function schemesPage() {
  "use strict";
  return { create(host) {
    const { state, rpc, t, escape, icon, toast, openChat, openSettings, closeModal, ask, plural } = host;
    const view = { data: null, scheme: null, task: "", selected: { kind: "scheme" }, pan: { x: 40, y: 40 }, zoom: 1, dirty: false, timer: null }; // task: typed for the next run
    const W = 210, H = 96;
    const ZOOM = { min: 0.2, max: 2 }, PANEL = { width: 340, min: 260, max: 900 };
    const uid = () => Math.random().toString(36).slice(2, 10);
    const cut = (text, size) => (text.length > size ? text.slice(0, size - 1) + "…" : text);
    // The team mode (chosen in the scheme): helpers, their form, and a team's run on the canvas.
    const team = SchemeTeam.create({ t, escape, icon, uid, lost: host.lost, field: (...args) => field(...args), select: (...args) => select(...args),
      check: (...args) => check(...args), modes: () => modes() });
    const isTeam = () => view.scheme?.mode === "team";
    // The security program of the scheme's folder (Settings -> Bug bounty), a loop's ends and the strip of runs.
    const program = SchemeProgram.create({ rpc, t, escape, icon, plural, listed: host.listed, dotted: host.dotted, filled: host.filled, markup: Transcript.markup, reconcile: Transcript.reconcile, touched: () => touched(), redraw: (focus) => redraw(focus),
      reason: host.reason, openProgram: async (id) => {
        if (holdsClose(() => host.openProgram(id))) return;
        closeModal();
        await host.openProgram(id);
      } });
    const live = program.live;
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
      if (!["Delete", "Backspace"].includes(event.key) || event.target.closest?.("input, textarea, select, .inline-select, .inline-select-menu, [contenteditable]")) return;
      if (["block", "link"].includes(view.selected.kind)) { event.preventDefault(); remove(); }
    }, true);

    function template(kind) {
      const project = view.data?.default_project || "";
      if (kind === "empty")
        return { id: "", name: t.plain("schemeNew"), project, done_when: "", max_steps: 20, permission_mode: "acceptEdits", close_engines: true,
          checks: { commands: [], on_fail: "stop" }, finish: { x: 0, y: 0 },
          after: { notify: true, git: "none", commands: [] }, blocks: [{ id: uid(), name: t.plain("schemeBlock") + " 1", prompt: "", x: 40, y: 60, start: true, main: false, tools: "all", tool_list: [], mcp: false, subagents: false, model: "", permission_mode: "" }], links: [] };
      const plan = uid(), code = uid(), review = uid();
      return { id: "", name: t.plain("schemeTemplateName"), project, done_when: t.plain("schemeTemplateDone"), max_steps: 20, permission_mode: "acceptEdits",
        close_engines: true, after: { notify: true, git: "none", commands: [] }, finish: { x: 0, y: 0 },
        checks: { commands: [], on_fail: code },
        blocks: [
          { id: plan, name: t.plain("schemeTemplatePlanner"), prompt: t.plain("schemeTemplatePlannerPrompt"), x: 40, y: 80, start: true, main: false, tools: "read", tool_list: [], mcp: false, subagents: false, model: "", permission_mode: "" },
          { id: code, name: t.plain("schemeTemplateCoder"), prompt: t.plain("schemeTemplateCoderPrompt"), x: 420, y: 80, start: false, main: false, tools: "all", tool_list: [], mcp: false, subagents: true, model: "", permission_mode: "" },
          { id: review, name: t.plain("schemeTemplateReviewer"), prompt: t.plain("schemeTemplateReviewerPrompt"), x: 800, y: 80, start: false, main: true, tools: "read", tool_list: [], mcp: false, subagents: false, model: "", permission_mode: "" },
        ],
        links: [{ id: uid(), from: plan, to: code, kind: "confident", text: "", context: "keep" },
                { id: uid(), from: code, to: review, kind: "always", text: "", context: "keep" }] };
    }

    function normal(scheme) {
      scheme.checks = { commands: [], on_fail: "stop", ...(scheme.checks || {}) };
      scheme.after = { notify: true, git: "none", commands: [], ...(scheme.after || {}) };
      scheme.finish = { x: 0, y: 0, ...(scheme.finish || {}) };
      return team.normal(scheme);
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
      // Room between the blocks for a line's words ("1. if sure"), as in the template.
      return { x: Math.max(0, ...blocks.map((row) => row.x)) + W + 130, y: main.y };
    }
    async function open(id = "") {
      view.data = await rpc("schemes", {});
      const chosen = view.data.schemes.find((row) => row.id === id) || view.data.schemes[0];
      view.scheme = chosen ? copy(chosen) : normal(template("template"));
      view.selected = { kind: "scheme" };
      view.dirty = !view.data.schemes.length;
      view.edited = false;  // a template not touched yet is nothing to lose
      view.task = "";
      // The window as large as it was left (its corner resizes it), and the block panel as wide.
      const layout = state.layout?.schemes || {};
      const size = layout.width && layout.height ? ` style="width:${layout.width}px;height:${layout.height}px"` : "";
      const panel = Math.max(PANEL.min, Math.min(PANEL.max, layout.inspector || PANEL.width));
      document.getElementById("modal-root").innerHTML =
        `<div class="modal-overlay" data-backdrop="keep"><section class="modal schemes-modal${layout.maximized ? " maximized" : ""}"${size} role="dialog" aria-modal="true" aria-label="${escape(t("schemes"))}">` +
        `<header class="modal-header schemes-head"></header>` +
        // What a scheme is, until it is closed or a scheme has run.
        (layout.intro_read || view.data.runs?.length ? "" : `<div class="scheme-intro" id="scheme-intro">${icon("info")}<p id="scheme-intro-text">${escape(t("schemeIntro"))}</p>` +
          `<button class="icon-button small" data-action="scheme-intro-close" aria-describedby="scheme-intro-text" title="${escape(t("close"))}" aria-label="${escape(t("close"))}">${icon("close")}</button></div>`) +
        `<div id="scheme-band" class="scheme-strips"></div><div id="scheme-why" class="scheme-strips"></div><div class="schemes-body" style="--scheme-inspector:${panel}px"><div class="scheme-canvas" dir="ltr" id="scheme-canvas">` +
        `<div class="scheme-stage" id="scheme-stage"><svg class="scheme-links" id="scheme-links"></svg><div id="scheme-blocks"></div><svg class="scheme-words" id="scheme-words"></svg></div>` +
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
    // whole: the Fit button, all of the scheme in view whatever its size. Otherwise (a scheme opened
    // or made) a readable size from its start, all of it when it fits so.
    function fit(whole = false) {
      const canvas = document.getElementById("scheme-canvas");
      if (!canvas) return;
      const rows = [...view.scheme.blocks, finishPos()];
      const left = Math.min(...rows.map((row) => row.x)), top = Math.min(...rows.map((row) => row.y));
      const width = Math.max(...rows.map((row) => row.x)) + W - left, height = Math.max(...rows.map((row) => row.y)) + H - top;
      // The whole scheme when it fits at a readable size; in a narrow window it opens at that size
      // from its start (the rest a drag away) rather than shrunk until no block can be read.
      const READABLE = whole ? 0 : 0.72;
      const all = Math.min((canvas.clientWidth - 80) / width, (canvas.clientHeight - 80) / height);
      const zoom = Math.min(1, ZOOM.max, Math.max(ZOOM.min, READABLE, all));
      view.zoom = zoom;
      const fits = width * zoom <= canvas.clientWidth - 40;
      view.pan = { x: fits ? (canvas.clientWidth - width * zoom) / 2 - left * zoom : 40 - left * zoom,
        y: Math.max(20, (canvas.clientHeight - height * zoom) / 2) - top * zoom };
      placeStage();
    }
    function poll() {
      clearInterval(view.timer);
      view.timer = setInterval(async () => {
        if (!document.querySelector(".schemes-modal")) { clearInterval(view.timer); return; }
        const awaiting = view.awaiting && Date.now() - view.awaiting < 180000;
        if (!awaiting && !(view.data?.runs || []).some(live)) return;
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

    /* An MCP server got another name: the scheme being edited follows, as the app does with the saved ones
       (services/mcp_rename.py, scheme). */
    function renamed({ was, name }) {
      if (!view.scheme) return;
      const named = (rows) => [...new Set(rows.map((row) => (row === was ? name : row)))];
      for (const block of view.scheme.blocks) {
        const adv = block.advanced;
        if (adv?.mcp_servers) adv.mcp_servers = named(adv.mcp_servers);
        if (adv?.mcp_tools_off) adv.mcp_tools_off = [...new Set(adv.mcp_tools_off.map((pair) => (pair.startsWith(was + "/") ? name + pair.slice(was.length) : pair)))];
        for (const helper of block.helpers || []) if (helper.mcp_servers) helper.mcp_servers = named(helper.mcp_servers);
      }
      if (document.querySelector(".schemes-modal")) redraw();
    }

    /* Drawing ----------------------------------------------------------------------------- */
    function draw() {
      drawHead();
      drawBlocks();
      drawInspector();
      drawRuns();
      program.load(view.scheme);
    }
    /* The canvas and the form drawn anew; what had the keyboard has it again (or `focus`, by its id). */
    function redraw(focus = "") {
      const root = document.getElementById("scheme-inspector"), held = document.activeElement;
      if (!root) return;
      const own = (node) => node.tagName.toLowerCase() + Object.entries(node.dataset).map(([key, value]) =>
        `[data-${key.replace(/[A-Z]/g, (letter) => "-" + letter.toLowerCase())}="${CSS.escape(value)}"]`).join("") + (node.type === "radio" ? `[value="${CSS.escape(node.value)}"]` : "");
      const place = focus ? "#" + focus : !root.contains(held) || held === root ? "" : held.id ? "#" + CSS.escape(held.id) : own(held);
      drawBlocks();
      drawInspector();
      program.bands(runOf());
      if (place) root.querySelector(place)?.focus({ preventScroll: true });
    }
    function drawHead() {
      const options = view.data.schemes.map((row) => `<option value="${escape(row.id)}"${row.id === view.scheme.id ? " selected" : ""}>${escape(row.name)}</option>`).join("");
      document.querySelector(".schemes-head").innerHTML =
        `<h2>${icon("layers")}${escape(t("schemes"))}</h2>` +
        `<select id="scheme-pick" aria-label="${escape(t("schemes"))}">${view.scheme.id ? "" : `<option value="" selected>${escape(view.scheme.name)} *</option>`}${options}</select>` +
        `<button class="btn" data-action="scheme-new" data-kind="template">${icon("plus")}${escape(t("schemeFromTemplate"))}</button>` +
        `<button class="btn" data-action="scheme-new" data-kind="empty">${escape(t("schemeEmpty"))}</button>` +
        `<button class="btn scheme-add" data-action="scheme-add-block">${icon("plus")}${escape(t("schemeAddBlock"))}</button>` +
        // The run and the window's own buttons go together: in a narrow window they move to a row of their own.
        `<span class="scheme-spacer"></span><div class="scheme-head-actions">` +
        `<input class="scheme-task" id="scheme-task" value="${escape(view.task)}" placeholder="${escape(t("schemeTaskPlaceholder"))}">` +
        `<button class="btn" data-action="scheme-run">${icon("zap")}${escape(t("schemeRun"))}</button>` +
        `<button class="btn primary" data-action="scheme-save">${escape(t("schemeSave"))}${view.dirty ? " •" : ""}</button>` +
        (() => {
          const maximized = document.querySelector(".schemes-modal")?.classList.contains("maximized");
          const label = escape(t(maximized ? "schemeRestore" : "schemeMaximize"));
          return `<button class="icon-button" data-action="scheme-maximize" aria-label="${label}" title="${label}">${icon(maximized ? "unmaximize" : "maximize")}</button>`;
        })() +
        `<button class="icon-button" data-action="close-modal" aria-label="${escape(t("close"))}">${icon("close")}</button></div>`;
      InlineSelect.attach(document.getElementById("scheme-pick"));
    }
    // The run on the canvas: the last one that goes on, else the last one.
    function runOf() {
      const runs = (view.data.runs || []).filter((run) => run.scheme_id === view.scheme.id);
      return runs.filter(live).at(-1) || runs.at(-1) || null;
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
    // How a block's last turn went: a sign beside its name, not only the colour of its edge.
    const SIGNS = { running: ["activity", "schemeTeamWorking"], waiting: ["clock", "schemeTeamWorking"], sure: ["check", "schemeBlockConfident"],
      unsure: ["question", "schemeBlockUnsure"], failed: ["alert", "schemeTeamFailedTurn"] };
    const signOf = ({ cls, line }) => {
      if (!SIGNS[cls]) return "";
      const words = escape(line || t(SIGNS[cls][1]));
      return `<span class="scheme-sign ${cls}" role="img" title="${words}" aria-label="${words}">${icon(SIGNS[cls][0])}</span>`;
    };
    function drawBlocks() {
      const stage = document.getElementById("scheme-stage");
      if (!stage) return;
      placeStage();
      const run = runOf();
      // The start block says when a webhook starts the scheme from outside.
      const hooked = !!view.scheme.id && (view.hooks?.hooks || []).some((row) => row.scheme === view.scheme.id && row.enabled);
      const webhook = hooked ? `<span class="scheme-hook-chip">${icon("link")}${escape(t("schemeChipWebhook"))}</span>` : "";
      const blocks = view.scheme.blocks.map((block) => {
        const told = isTeam() ? team.blockState(block, run) : { cls: blockState(block, run) }, state = told.cls;
        const tools = t("schemeTools_" + block.tools) + (block.tools === "chosen" ? ` (${block.tool_list.length})` : "");
        const selected = view.selected.kind === "block" && view.selected.id === block.id;
        const steps = run && !isTeam() ? run.steps.filter((step) => step.block === block.id) : [];
        const main = block.main && !isTeam();  // a team has its leader instead
        const start = !block.start ? "" : isTeam() ? `<span class="scheme-tag leader">${escape(t("schemeTeamLeader"))}</span>`
          : `<span class="scheme-tag start">${escape(t("schemeStart"))}</span>`;
        return `<div dir="${Way.rtl() ? "rtl" : "ltr"}" class="scheme-block${selected ? " selected" : ""}${state ? " " + state : ""}${main ? " main" : ""}${isTeam() ? " team" : ""}" data-block="${escape(block.id)}" style="left:${block.x}px;top:${block.y}px">` +
          `<div class="scheme-block-head" data-drag="${escape(block.id)}">${start}` +
          `${main ? `<span class="scheme-tag main">${escape(t("schemeMain"))}</span>` : ""}<strong>${escape(block.name)}</strong>${signOf(told)}</div>` +
          `<p>${escape(block.prompt.split("\n")[0] || t("schemeNoPrompt"))}</p>` +
          // What its last turn really did, by the app's own record (Settings -> Agent).
          ((facts) => (facts ? `<p class="scheme-facts ${escape(facts.level)}" title="${escape(facts.text)}">${escape(facts.text)}</p>` : ""))(run?.facts?.[block.id]) +
          `<div class="scheme-chips">${block.start ? webhook : ""}<span>${icon("terminal")}${escape(tools)}</span>${block.mcp ? `<span>${icon("plug")}MCP</span>` : ""}` +
          `${block.subagents ? `<span>${icon("agents")}${escape(t("schemeSubagents"))}</span>` : ""}` +
          // Its own model, or settings of its own, in sight on the canvas.
          `${customized(block) ? `<span>${icon("settings")}${escape((view.data.profiles || []).find((row) => row.id === block.advanced.profile)?.name || t("schemeChipAdvanced"))}</span>` : ""}` +
          `${steps.length ? `<button class="scheme-open" data-action="scheme-open-chat" data-chat="${escape(steps[steps.length - 1].chat)}" title="${escape(t("schemeOpenChat"))}">${icon("chat")}${steps.length}</button>` : ""}${program.chips(block)}</div>` +
          (isTeam() ? team.tray(block, run, view.selected.kind === "helper" ? view.selected.id : "") : "") +
          `<span class="scheme-port in"></span><span class="scheme-port out" data-port="${escape(block.id)}" title="${escape(t("schemeDragToLink"))}"></span></div>`;
      }).join("");
      const scheme = view.scheme, place = finishPos();
      const checks = scheme.checks.commands.length, then = [scheme.after.notify && t("schemeChipNotify"),
        scheme.after.git !== "none" && "git " + scheme.after.git, scheme.after.commands.length && `${scheme.after.commands.length} ⌘`].filter(Boolean);
      const finished = run && run.scheme_id === scheme.id ? run.status : "";
      const finish = `<div dir="${Way.rtl() ? "rtl" : "ltr"}" class="scheme-block scheme-finish${view.selected.kind === "finish" ? " selected" : ""}${finished === "done" ? " sure" : finished === "checking" ? " running" : ""}" data-block="__finish" style="left:${place.x}px;top:${place.y}px">` +
        `<div class="scheme-block-head" data-drag="__finish">${icon("check")}<strong>${escape(t("schemeFinish"))}</strong></div>` +
        `<p>${scheme.done_when ? escape(scheme.done_when) : `<em>${escape(t("schemeFinishHint"))}</em>`}</p>` +
        (isTeam() || scheme.blocks.some((row) => row.main) ? "" : `<p class="scheme-finish-note">${escape(t("schemeNoMain"))}</p>`) +
        `<div class="scheme-chips">${checks ? `<span>${icon("flask")}${escape(t("schemeCardChecks"))}: ${checks}</span>` : ""}` +
        `${then.length ? `<span>${icon("zap")}${escape(then.join(" · "))}</span>` : ""}</div><span class="scheme-port in"></span></div>`;
      document.getElementById("scheme-blocks").innerHTML = blocks + finish;
      drawLinks();
    }
    function center(block, side) {
      return { x: block.x + (side === "out" ? W : 0), y: block.y + H / 2 };
    }
    /* Lines keep off the blocks. A link forward, with room between its two blocks and no other block
       in the way, is a curve; any other goes round: out of its block's right-hand dot, along a free row
       above, below or between the blocks, and into the other's left-hand dot, with rounded corners.
       Its words then take a free spot on that line, over the blocks, never hidden under one. */
    const GAP = 24, LANE = 16, ROUND = 12;
    function bend(a, b) {
      const reach = Math.max(60, Math.abs(b.x - a.x) / 2);
      return [{ x: a.x + reach, y: a.y }, { x: b.x - reach, y: b.y }];
    }
    function curve(a, b) {
      const [c1, c2] = bend(a, b);
      return `M ${a.x} ${a.y} C ${c1.x} ${c1.y}, ${c2.x} ${c2.y}, ${b.x} ${b.y}`;
    }
    // Points along that curve: what it passes over, and where its words can sit.
    function curvePoints(a, b) {
      const [c1, c2] = bend(a, b);
      return Array.from({ length: 33 }, (_, index) => {
        const s = index / 32, r = 1 - s;
        return { x: r * r * r * a.x + 3 * r * r * s * c1.x + 3 * r * s * s * c2.x + s * s * s * b.x,
          y: r * r * r * a.y + 3 * r * r * s * c1.y + 3 * r * s * s * c2.y + s * s * s * b.y };
      });
    }
    // Every block as it is drawn, the Finish card too: its chips can make a block taller than H.
    function boxes() {
      const nodes = new Map([...document.querySelectorAll("#scheme-blocks [data-block]")].map((node) => [node.dataset.block, node]));
      const box = (id, x, y) => ({ id, x, y, w: nodes.get(id)?.offsetWidth || W, h: nodes.get(id)?.offsetHeight || H });
      const place = finishPos();
      return [...view.scheme.blocks.map((block) => box(block.id, block.x, block.y)), box("__finish", place.x, place.y)];
    }
    const inside = (p, box, pad) => p.x > box.x - pad && p.x < box.x + box.w + pad && p.y > box.y - pad && p.y < box.y + box.h + pad;
    const meets = (one, other, pad) => one.x < other.x + other.w + pad && other.x < one.x + one.w + pad &&
      one.y < other.y + other.h + pad && other.y < one.y + one.h + pad;
    // A straight piece of a way round (level or upright) passing over a box kept `pad` away.
    const over = (p, q, box, pad) => Math.max(p.x, q.x) > box.x - pad && Math.min(p.x, q.x) < box.x + box.w + pad &&
      Math.max(p.y, q.y) > box.y - pad && Math.min(p.y, q.y) < box.y + box.h + pad;
    // Two pieces running side by side, closer than a lane apart.
    function alongside(p, q, [r, s]) {
      const shared = (a1, a2, b1, b2) => Math.min(Math.max(a1, a2), Math.max(b1, b2)) - Math.max(Math.min(a1, a2), Math.min(b1, b2)) > 4;
      if (p.y === q.y && r.y === s.y) return Math.abs(p.y - r.y) < LANE - 2 && shared(p.x, q.x, r.x, s.x);
      if (p.x === q.x && r.x === s.x) return Math.abs(p.x - r.x) < LANE - 2 && shared(p.y, q.y, r.y, s.y);
      return false;
    }
    // Without repeated corners, or corners in the middle of a straight run.
    function simplify(points) {
      const kept = points.filter((p, index) => !index || p.x !== points[index - 1].x || p.y !== points[index - 1].y);
      return kept.filter((p, index) => {
        if (!index || index === kept.length - 1) return true;
        const before = kept[index - 1], after = kept[index + 1];
        return !((before.x === p.x && p.x === after.x && (before.y - p.y) * (p.y - after.y) > 0) ||
          (before.y === p.y && p.y === after.y && (before.x - p.x) * (p.x - after.x) > 0));
      });
    }
    /* The way round from the dot a (on the box from) to the dot b (on the box to): of the rows above,
       below and between the blocks, the one over no block, clear of the lines already drawn, and the
       shortest; under the blocks rather than over them when it costs little more. */
    function detour(a, b, from, to, all, taken) {
      const rows = new Set([a.y, b.y]);
      if (from.y + from.h + 2 * GAP <= to.y) rows.add((from.y + from.h + to.y) / 2);
      if (to.y + to.h + 2 * GAP <= from.y) rows.add((to.y + to.h + from.y) / 2);
      all.forEach((box) => { rows.add(box.y - GAP); rows.add(box.y + box.h + GAP); });
      const cost = (points, row) => {
        let sum = 30 * (points.length - 2) + (row < Math.min(from.y, to.y) ? 80 : 0);
        for (let index = 1; index < points.length; index++) {
          const p = points[index - 1], q = points[index];
          sum += Math.abs(p.x - q.x) + Math.abs(p.y - q.y);
          // The first piece leaves its own block and the last comes into the other: they touch them.
          all.forEach((box) => {
            if (!(index === 1 && box === from) && !(index === points.length - 1 && box === to) && over(p, q, box, GAP / 2)) sum += 1e6;
          });
          taken.forEach((piece) => { if (alongside(p, q, piece)) sum += 4000; });
        }
        return sum;
      };
      let best = null;
      for (const base of rows) {
        for (const row of [base, base - LANE, base + LANE, base - 2 * LANE, base + 2 * LANE]) {
          for (const x1 of [a.x + GAP, a.x + GAP + LANE]) {
            for (const x2 of [b.x - GAP, b.x - GAP - LANE]) {
              const points = simplify([a, { x: x1, y: a.y }, { x: x1, y: row }, { x: x2, y: row }, { x: x2, y: b.y }, b]);
              const price = cost(points, row);
              if (!best || price < best.price) best = { points, price };
            }
          }
        }
      }
      return best.points;
    }
    function rounded(points) {
      const length = (p, q) => Math.abs(p.x - q.x) + Math.abs(p.y - q.y);
      const toward = (p, q, step) => ({ x: p.x + (q.x - p.x) * step / (length(p, q) || 1), y: p.y + (q.y - p.y) * step / (length(p, q) || 1) });
      let d = `M ${points[0].x} ${points[0].y}`;
      for (let index = 1; index < points.length - 1; index++) {
        const before = points[index - 1], corner = points[index], after = points[index + 1];
        const radius = Math.min(ROUND, length(before, corner) / 2, length(corner, after) / 2);
        const start = toward(corner, before, radius), end = toward(corner, after, radius);
        d += ` L ${start.x} ${start.y} Q ${corner.x} ${corner.y} ${end.x} ${end.y}`;
      }
      const last = points[points.length - 1];
      return `${d} L ${last.x} ${last.y}`;
    }
    /* Where a line's words go: on the line, as near its middle as there is room, clear of the blocks
       and of the words already placed; on a level stretch of a way round rather than an upright one,
       and off its rounded corners. */
    function spotOf(way, width, all, placed, height = 16) {
      const { points } = way, lengths = [0];
      for (let index = 1; index < points.length; index++)
        lengths.push(lengths[index - 1] + Math.hypot(points[index].x - points[index - 1].x, points[index].y - points[index - 1].y));
      const total = lengths[lengths.length - 1];
      const at = (share) => {
        const want = total * share, index = Math.max(1, lengths.findIndex((row) => row >= want));
        const p = points[index - 1], q = points[index], piece = lengths[index] - lengths[index - 1];
        const keep = way.round ? Math.min(ROUND, piece / 2) : 0;
        const along = Math.min(Math.max(want - lengths[index - 1], index > 1 ? keep : 0), piece - (index < points.length - 1 ? keep : 0));
        const k = piece ? along / piece : 0;
        return { x: p.x + (q.x - p.x) * k, y: p.y + (q.y - p.y) * k, upright: way.round && p.x === q.x };
      };
      // What the words would cover: nothing, if there is room anywhere; else as little as can be.
      const covered = (box, row) => Math.max(0, Math.min(box.x + box.w, row.x + row.w) - Math.max(box.x, row.x)) *
        Math.max(0, Math.min(box.y + box.h, row.y + row.h) - Math.max(box.y, row.y));
      let best = null;
      for (let step = 0; step <= 16; step++) {
        const share = 0.5 + (step % 2 ? -1 : 1) * Math.ceil(step / 2) * 0.05;
        const point = at(share), box = { x: point.x - width / 2, y: point.y - height / 2, w: width, h: height };
        const hidden = [...all, ...placed].reduce((sum, row) => sum + covered(box, row), 0);
        const close = all.filter((row) => meets(box, row, 4)).length + placed.filter((row) => meets(box, row, 3)).length;
        const price = hidden * 1000 + close * 50 + Math.abs(share - 0.5) * 100 + (point.upright ? 30 : 0);
        if (!best || price < best.price) best = { point, box, price, hidden };
      }
      return best;
    }
    function wordsAt(way, width, all, placed, height) {
      const spot = spotOf(way, width, all, placed, height);
      placed.push(spot.box);
      return spot.point;
    }
    /* The words on so many lines, as even as they come. A language without spaces is cut between its signs. */
    function inLines(text, count, font) {
      const apart = text.match(/\S+\s*/g) || [text], parts = apart.length > 2 ? apart : [...text];
      const total = textWidth(text, font);
      for (let width = total / count; ; width *= 1.05) {
        const lines = [""];
        for (const part of parts) {
          if (lines.at(-1) && textWidth((lines.at(-1) + part).trimEnd(), font) > width) lines.push("");
          lines[lines.length - 1] += part;
        }
        if (lines.length <= count || width > total) return lines;
      }
    }
    let ruler = null;
    function textWidth(text, font) {
      ruler ||= document.createElement("canvas").getContext("2d");
      ruler.font = font;
      return ruler.measureText(text).width;
    }
    // A font that comes with the page (access.css, letters.js) is read once it is needed: until then the words were measured with another.
    document.fonts.addEventListener("loadingdone", () => drawLinks());
    function drawLinks(extra) {
      const svg = document.getElementById("scheme-links"), layer = document.getElementById("scheme-words");
      if (!svg || !layer) return;
      const byId = Object.fromEntries(view.scheme.blocks.map((block) => [block.id, block]));
      const all = boxes(), boxOf = Object.fromEntries(all.map((box) => [box.id, box]));
      const taken = [], placed = [], family = getComputedStyle(layer).fontFamily;
      // A curve when it goes forward with nothing in the way, else the way round.
      const route = (from, to) => {
        const a = center(from, "out"), b = { x: to.x, y: to.y + H / 2 }, start = boxOf[from.id], end = boxOf[to.id];
        if (b.x - a.x >= 2 * GAP) {
          const points = curvePoints(a, b);
          if (!points.some((p) => all.some((box) => box !== start && box !== end && inside(p, box, 6)))) return { d: curve(a, b), points, round: false };
        }
        const points = detour(a, b, start, end, all, taken);
        for (let index = 1; index < points.length; index++) taken.push([points[index - 1], points[index]]);
        return { d: rounded(points), points, round: true };
      };
      // Every line first; then each one's words, placed in turn so that none covers another's.
      const ways = [], labels = [];
      const words = (way, text, attributes, bold = false) => {
        // The words' own size (Settings -> Appearance makes them larger with the rest of the text).
        const size = 12 * (parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--text-scale")) || 1);
        const font = `${bold ? 600 : 500} ${size}px ${family}`, step = Math.ceil(size * 1.3);
        // On one line; where that would cover a block, on two or three, to fit between the blocks.
        let best = null;
        for (const count of [1, 2, 3]) {
          const lines = count === 1 ? [text] : inLines(text, count, font);
          const spot = spotOf(way, Math.max(...lines.map((line) => textWidth(line.trimEnd(), font))), all, placed, Math.ceil(size * 1.4) + step * (lines.length - 1));
          if (!best || spot.hidden < best.hidden) best = { ...spot, lines };
          if (!best.hidden) break;
        }
        placed.push(best.box);
        const { point: at, lines } = best, first = at.y - step * (lines.length - 1) / 2;
        labels.push(`<g ${attributes}><text x="${at.x}" y="${at.y}" text-anchor="middle" dominant-baseline="middle">` +
          (lines.length === 1 ? escape(text) : lines.map((line, index) => `<tspan x="${at.x}" y="${first + step * index}">${escape(line)}</tspan>`).join("")) + `</text></g>`);
      };
      // The line back of a loop: how far it goes, or the round it is at, on the line; its condition and its ends under that.
      const round = (way, mark, said, attributes) => {
        const scale = parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--text-scale")) || 1, size = 12 * scale, small = 10.5 * scale;
        const under = [said, mark.ends].filter(Boolean), count = "↻ " + mark.count, step = Math.ceil(small * 1.45), tall = Math.ceil(size + 11);
        const wide = Math.ceil(textWidth(count, `600 ${size}px ${family}`)) + 24;
        const at = wordsAt(way, Math.max(wide, ...under.map((line) => textWidth(line, `500 ${small}px ${family}`))), all, placed, tall + 2 * step * under.length);
        // Under the line, or over it where that would cover a block.
        const room = Math.max(wide, ...under.map((line) => textWidth(line, `500 ${small}px ${family}`)));
        const below = !all.some((box) => meets({ x: at.x - room / 2, y: at.y + tall / 2, w: room, h: step * under.length }, box, 2));
        const row = (index) => below ? at.y + tall / 2 + step * (index + 0.65) : at.y - tall / 2 - step * (under.length - index - 0.35);
        const line = (text, y, cls) => `<text class="${cls}" x="${at.x}" y="${y}" text-anchor="middle" dominant-baseline="middle">${escape(text)}</text>`;
        labels.push(`<g ${attributes}><rect class="round${mark.going ? " on" : ""}" x="${at.x - wide / 2}" y="${at.y - tall / 2}" width="${wide}" height="${tall}" rx="${tall / 2}"></rect>` +
          line(count, at.y, "count") + under.map((text, index) => line(text, row(index), "under")).join("") + `</g>`);
      };
      const loops = SchemeProgram.loops(view.scheme), mark = loops.size ? program.mark(view.scheme, runOf()) : null;
      const paths = view.scheme.links.map((link, index) => {
        const from = byId[link.from], to = byId[link.to];
        if (!from || !to) return "";
        const back = to.x <= from.x, way = route(from, to);
        const selected = view.selected.kind === "link" && view.selected.id === link.id;
        if (isTeam()) {
          // A team's link: what the two talk about, both ways; lit, with an arrow to the one waited
          // for, while a message along it is being answered.
          const calls = runOf()?.team?.calls || [];
          const call = calls.find((row) => (row.from === link.from && row.to === link.to) || (row.from === link.to && row.to === link.from));
          const arrow = !call ? "" : call.to === link.to ? ' marker-end="url(#scheme-arrow)"' : ' marker-start="url(#scheme-arrow)"';
          if (link.about) ways.push(() => words(way, link.about.length > 40 ? link.about.slice(0, 39) + "…" : link.about,
            `class="scheme-link-label${selected ? " selected" : ""}" data-link-label="${escape(link.id)}"`, selected));
          return `<g class="scheme-link team${selected ? " selected" : ""}${call ? " waiting" : ""}" data-link="${escape(link.id)}"><title>${escape(link.about)}</title>` +
            `<path class="hit" d="${way.d}"></path><path class="line" d="${way.d}"${arrow}></path></g>`;
        }
        // The user's own condition shows as its words; a template as its name.
        const said = link.kind === "decide" ? `“${link.text || "…"}”` : t("schemeCondition_" + link.kind) + (link.kind === "contains" && link.text ? `: ${link.text}` : "");
        const label = said + (link.context === "fresh" ? " ↺" : "");
        const text = `${index + 1}. ${label.length > 40 ? label.slice(0, 39) + "…" : label}`, loop = mark && loops.has(link.id);
        const attributes = `class="scheme-link-label${selected ? " selected" : ""}" data-link-label="${escape(link.id)}"`;
        ways.push(() => (loop ? round(way, mark, text, attributes) : words(way, text, attributes, selected)));
        return `<g class="scheme-link${selected ? " selected" : ""}${back ? " back" : ""}${loop ? " loop" : ""}" data-link="${escape(link.id)}"><title>${escape(said)}</title>` +
          `<path class="hit" d="${way.d}"></path><path class="line" d="${way.d}" marker-end="url(#scheme-arrow)"></path></g>`;
      }).join("");
      const place = finishPos();
      const ends = isTeam() ? view.scheme.blocks.filter((row) => row.start) : view.scheme.blocks.some((row) => row.main) ? view.scheme.blocks.filter((row) => row.main)
        : view.scheme.blocks.filter((row) => !view.scheme.links.some((link) => link.from === row.id));
      const done = ends.map((block) => {
        const way = route(block, { id: "__finish", x: place.x, y: place.y });
        ways.push(() => words(way, t("schemeDoneLink"), `class="scheme-link-label done" data-done="${escape(block.id)}"`));
        return `<g class="scheme-link done" data-done="${escape(block.id)}"><path class="line" d="${way.d}" marker-end="url(#scheme-arrow)"></path></g>`;
      }).join("");
      ways.forEach((put) => put());
      svg.innerHTML = `<defs><marker id="scheme-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z"></path></marker></defs>` +
        paths + done + (extra ? `<path class="scheme-draft" d="${extra}"></path>` : "");
      layer.innerHTML = labels.join("");
    }

    function field(label, input, help = "") {
      return `<div class="setting-field"><label>${escape(label)}</label>${input}${help ? `<small>${escape(help)}</small>` : ""}</div>`;
    }
    const select = (name, options, value) => `<select data-scheme-field="${name}">` +
      options.map(([key, label]) => `<option value="${escape(key)}"${key === value ? " selected" : ""}>${escape(label)}</option>`).join("") + `</select>`;
    const check = (name, label, value) => `<label class="channel-check"><input type="checkbox" data-scheme-field="${name}"${value ? " checked" : ""}>${escape(label)}</label>`;
    // Built when drawn: this module is made before the page has its translations.
    const modes = () => ["acceptEdits", "bypassPermissions", "default", "plan"].map((mode) => [mode, t("webhookMode_" + mode)]);

    // Something else chosen (a block, a link, another scheme): its form from the top, not where the
    // last one was scrolled to.
    function drawInspector() {
      const root = document.getElementById("scheme-inspector");
      if (!root) return;
      const showing = `${view.scheme.id || view.scheme.name}:${view.selected.kind}:${view.selected.id || ""}`;
      InlineSelect.close();
      inspectorForm(root);
      root.querySelectorAll("select").forEach(InlineSelect.attach);
      if (root.dataset.showing !== showing) root.scrollTop = 0;
      root.dataset.showing = showing;
    }
    function inspectorForm(root) {
      const selected = view.selected;
      if (selected.kind === "block") {
        const block = view.scheme.blocks.find((row) => row.id === selected.id);
        if (block) return Redraw.into(root, blockForm(block));
      }
      if (selected.kind === "link") {
        const link = view.scheme.links.find((row) => row.id === selected.id);
        if (link) return Redraw.into(root, linkForm(link));
      }
      if (selected.kind === "helper") {
        const { block, helper } = team.find(view.scheme, selected.id);
        if (helper) return Redraw.into(root, team.helperForm(block, helper, view.scheme, view.data));
      }
      return Redraw.into(root, selected.kind === "finish" ? finishForm(view.scheme) : schemeForm(view.scheme));
    }
    /* The scheme's own panel says, in order, what it is, how it starts (by hand, or from another
       program through a webhook made right here), what happens when the work is done (set up in
       the Finish card), and its limits: all of a scheme's life is found where the scheme is. */
    function schemeForm(scheme) {
      return `<h3>${escape(t("schemeSettings"))}</h3>` +
        field(t("channelName"), `<input data-scheme-field="name" value="${escape(scheme.name)}" maxlength="60">`) +
        field(t("schemeMode"), select("mode", [["chain", t("schemeMode_chain")], ["team", t("schemeMode_team")]], scheme.mode),
          t(scheme.mode === "team" ? "schemeModeHelp_team" : "schemeModeHelp_chain")) +
        field(t("webhookFolder"), `<div class="webhook-folder"><input data-scheme-field="project" value="${escape(scheme.project)}" spellcheck="false"><button class="btn" data-action="scheme-folder" title="${escape(t("chooseFolder"))}" aria-label="${escape(t("chooseFolder"))}">${icon("folder")}</button></div>`) +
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
        (scheme.mode === "team"
          ? field(t("schemeMaxTurns"), `<input type="number" min="1" max="500" data-scheme-field="max_turns" value="${escape(scheme.max_turns)}">`, t("schemeMaxTurnsHelp")) +
            field(t("schemeCostLimit"), `<input type="number" min="0" max="1000" step="0.01" data-scheme-field="cost_limit" value="${escape(scheme.cost_limit || "")}" placeholder="0">`, t("schemeCostLimitHelp"))
          : field(t("schemeMaxSteps"), `<input type="number" min="1" max="100" data-scheme-field="max_steps" value="${escape(scheme.max_steps)}">`, t("schemeMaxStepsHelp"))) +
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
        field(t("schemePrompt"), `<textarea data-scheme-field="block.prompt" rows="9" spellcheck="false" placeholder="${escape(t("schemePromptPlaceholder"))}">${escape(block.prompt)}</textarea>`, t("schemePromptHelp")) + program.partForm(block) +
        (isTeam() ? check("block.start", t("schemeTeamLeaderHelp"), block.start)
          : check("block.start", t("schemeStartHelp"), block.start) + check("block.main", t("schemeMainHelp"), block.main) +
            (block.main ? `<p class="settings-description">${escape(t("schemeMainDoneHint"))}</p>` : "")) +
        field(t("schemeToolsLabel"), select("block.tools", ["all", "read", "chosen", "none"].map((mode) => [mode, t("schemeTools_" + mode)]), block.tools)) + list +
        check("block.mcp", t("schemeMcp"), block.mcp) + check("block.subagents", t("schemeSubagentsHelp"), block.subagents) +
        field(t("webhookPermission"), select("block.permission_mode", [["", t("schemeInherit")], ...modes()], block.permission_mode)) +
        (isTeam() ? `<h4 class="settings-subheading">${icon("agents")}${escape(t("schemeHelpers"))}</h4>` +
          `<p class="settings-description">${escape(t("schemeHelpersHelp"))}</p><div class="scheme-helper-list">` +
          block.helpers.map((row) => `<button class="btn" data-action="scheme-helper-select" data-helper="${escape(block.id + "/" + row.id)}">${escape(Way.dots(row.name, t("schemeHelperKind_" + row.kind)))}</button>`).join("") +
          `<button class="btn" data-action="scheme-helper-add" data-helper-block="${escape(block.id)}">${icon("plus")}${escape(t("schemeHelperAdd"))}</button></div>`
          : field(t("schemeAsks"), select("block.asks", [["sender", t("schemeAsks_sender")], ["user", t("schemeAsks_user")]], block.asks || "sender"),
            t("schemeAsksHelp"))) +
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
    // The depths by their names in the reader's language (as Settings -> Model shows them).
    const effort = () => ({ low: t("reasoning_low"), medium: t("reasoning_medium"), high: t("reasoning_high") });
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
      const choices = [["", t("schemeProfileMain")], ...profiles.map((row) => [row.id, Way.dots(row.name, row.model)])];
      if (adv.profile && !profile) choices.push([adv.profile, "? " + adv.profile]);  // removed from Settings since
      const reasoning = inherited.reasoning === "off" ? t("reasoningOff") : effort()[inherited.reasoning] || "";
      const model = heading("cpu", t("schemeSectionModel")) +
        field(t("external"), select("adv.profile", choices, adv.profile), t("schemeProfileHelp")) +
        field(t("webhookModel"), `<input data-scheme-field="block.model" value="${escape(block.model)}" placeholder="${escape(profile ? profile.model : t("webhookModelPlaceholder"))}">`) + (profile ? "" : host.lost(block)) +
        field(t("reasoning"), select("adv.reasoning", [["", `${t("inherit")}${reasoning ? ` (${reasoning})` : ""}`], ["off", t("reasoningOff")],
          ...Object.entries(effort())], adv.reasoning)) +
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
      if (isTeam()) {
        // In a team a link lets the two blocks write to each other: only what they talk about.
        return `<h3>${escape(t("schemeLink"))}</h3><p class="scheme-link-title">${escape(name(link.from))} — ${escape(name(link.to))}</p>` +
          field(t("schemeLinkAbout"), `<input data-scheme-field="link.about" value="${escape(link.about || "")}" maxlength="200" placeholder="${escape(t("schemeLinkAboutPlaceholder"))}">`,
            t("schemeLinkAboutHelp")) +
          `<button class="btn danger" data-action="scheme-remove">${icon("trash")}${escape(t("schemeRemoveLink"))}</button>`;
      }
      // Every condition but "mentions" is a sentence the user may change: the template's words
      // fill it, and changing them makes it the user's own, which the block judges itself.
      const text = link.kind === "contains"
        ? field(t("schemeContainsText"), `<input data-scheme-field="link.text" value="${escape(link.text)}">`)
        : field(t("schemeDecideText"), `<textarea data-scheme-field="link.words" rows="3" placeholder="${escape(t("schemeDecidePlaceholder"))}">${escape(words(link))}</textarea>`,
          t(link.kind === "decide" ? "schemeWordsOwn" : "schemeWordsTemplate"));
      const loop = SchemeProgram.loops(view.scheme).has(link.id);
      return `<h3>${escape(t(loop ? "schemeLoopTitle" : "schemeLink"))}</h3><p class="scheme-link-title">${escape(Way.along(name(link.from), name(link.to)))}</p>` + (loop ? `<div id="scheme-now" role="status">${program.now(runOf())}</div>` : "") +
        field(t(loop ? "schemeLoopWhen" : "schemeConditionLabel"), select("link.kind", ["always", "confident", "unsure", "contains", "decide"].map((kind) => [kind, t("schemeCondition_" + kind)]), link.kind),
          link.kind === "contains" ? t("schemeConditionHelp_contains") : "") + text +
        field(t("schemeContext"), select("link.context", [["keep", t("schemeContext_keep")], ["fresh", t("schemeContext_fresh")]], link.context), t("schemeContextHelp")) +
        (loop ? program.loopForm(view.scheme) : "") +
        `<p class="settings-description">${escape(t("schemeLinkOrder"))}</p>` +
        `<button class="btn danger" data-action="scheme-remove">${icon("trash")}${escape(t("schemeRemoveLink"))}</button>`;
    }
    function drawRuns() {
      const root = document.getElementById("scheme-runs");
      if (!root) return;
      const runs = view.data.runs || [];
      program.strip(root, runs.filter((run) => run.scheme_id === view.scheme.id), teamLine);
      program.bands(runOf());
      // Which of the others work now: of the one on the canvas the strip says it.
      for (const option of document.querySelectorAll("#scheme-pick option[value]")) {
        const name = view.data.schemes.find((row) => row.id === option.value)?.name;
        const text = !name ? option.textContent : option.value !== view.scheme.id && runs.some((run) => run.scheme_id === option.value && live(run)) ? t("schemeGoing").replace("{name}", name) : name;
        if (option.textContent !== text) option.textContent = text;
      }
      if (document.getElementById("scheme-pick")) InlineSelect.refresh(document.getElementById("scheme-pick"));
    }

    /* A team run in the strip: its reason when over, its turns of the limit, and what it cost. */
    function teamLine(run) {
      const parts = [];
      if (!live(run) && run.reason) parts.push(run.reason);
      parts.push(t("schemeTeamTurns").replace("{count}", run.team.turns).replace("{max}", run.team.max_turns));
      if (typeof run.team.cost === "number") parts.push(Way.ltr("$" + run.team.cost.toFixed(run.team.cost < 0.1 ? 4 : 2)));
      return Way.dots(...parts);
    }

    /* Editing ---------------------------------------------------------------------------------- */
    function touched() {
      view.dirty = view.edited = true;
      const save = document.querySelector('[data-action="scheme-save"]');
      if (save) save.textContent = t("schemeSave") + " •";
    }
    function changed(target) {
      const name = target.dataset.schemeField;
      if (target.isConnected && view.selected.kind === "block" && program.partChanged(target, view.scheme.blocks.find((row) => row.id === view.selected.id))) return;
      if (target.isConnected && view.selected.kind === "link" && program.loopChanged(target, view.scheme)) { drawBlocks(); return; }
      if (view.selected.kind === "helper" && (target.dataset.schemeHelperTool || target.dataset.schemeHelperMcp || (name || "").startsWith("helper."))) {
        if (!target.isConnected) return;
        const result = team.changed(target, view.scheme, view.selected.id);
        if (!result) return;
        touched();
        if (result.redraw) drawInspector();
        drawBlocks();
        return;
      }
      if (name === "mode") {
        view.scheme.mode = target.value === "team" ? "team" : "chain";
        touched();
        draw();
        return;
      }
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
        if (key === "model") { // chosen anew: of the connection in use
          block.connection = "now";
          document.querySelector("#scheme-inspector .connection-lost")?.remove();
        }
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
            if (pick) { pick.value = "decide"; InlineSelect.refresh(pick); }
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
        if (key === "project") {  // another folder may have another program, or none
          clearTimeout(view.folderTimer);
          view.folderTimer = setTimeout(() => program.load(view.scheme), 400);
        }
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
        if (event.target.id === "scheme-task") view.task = event.target.value;
        if (event.target.matches("[data-scheme-field], [data-loop], [data-part-address]") && event.target.type !== "checkbox" && event.target.tagName !== "SELECT") changed(event.target);
      });
      modal.addEventListener("change", (event) => {
        if (event.target.id === "scheme-pick") return pick(event.target.value);
        if (event.target.matches("[data-scheme-field], [data-scheme-tool], [data-scheme-mcp], [data-scheme-mcp-tool], [data-scheme-helper-tool], [data-scheme-helper-mcp], [data-loop-on], [data-part-mode], [data-part-target], [data-part-machine], [data-part-here]")) changed(event.target);
      });
      // Enter in the task field starts the run, as Enter sends a message.
      modal.addEventListener("keydown", (event) => {
        if (event.target.id === "scheme-part-address" && event.key === "Enter" && !event.isComposing) {
          event.preventDefault();
          handle("scheme-part-add", {}).catch((error) => toast(error.message, true));
          return;
        }
        if (event.target.id !== "scheme-task" || event.key !== "Enter" || event.isComposing || event.shiftKey) return;
        event.preventDefault();
        handle("scheme-run", {}).catch((error) => toast(error.message, true));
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
        const helperRow = event.target.closest("[data-helper]");
        if (helperRow) {
          view.selected = { kind: "helper", id: helperRow.dataset.helper };
          drawBlocks();
          drawInspector();
          return;
        }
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
    async function remove() {
      const { kind, id } = view.selected;
      if (kind === "block") {
        const block = view.scheme.blocks.find((row) => row.id === id);
        if (!block || !await ask({ title: t("schemeDeleteBlockConfirm").replace("{name}", block.name), yes: t("promptDelete") })) return;
        view.scheme.blocks = view.scheme.blocks.filter((row) => row.id !== id);
        view.scheme.links = view.scheme.links.filter((row) => row.from !== id && row.to !== id);
        if (block.start && view.scheme.blocks[0]) view.scheme.blocks[0].start = true;
      } else if (kind === "link") {
        if (!await ask({ title: t("schemeDeleteLinkConfirm"), yes: t("promptDelete") })) return;
        view.scheme.links = view.scheme.links.filter((row) => row.id !== id);
      } else {
        return;
      }
      view.selected = { kind: "scheme" };
      touched();
      draw();
    }
    function addBlock(x, y) {
      const block = { id: uid(), name: `${t.plain("schemeBlock")} ${view.scheme.blocks.length + 1}`, prompt: "", tools: "all", tool_list: [],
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
            program.drawn(view.scheme, link);
            view.selected = { kind: "link", id: link.id };
            touched();
          }
          drawInspector();
        }
        drawBlocks();
      });
    }
    async function pick(id) {
      if (view.edited && !await ask({ title: t("schemeDiscard"), yes: t("discardChanges") })) { drawHead(); return; }
      const row = view.data.schemes.find((item) => item.id === id);
      if (row) view.scheme = copy((row));
      view.selected = { kind: "scheme" };
      view.dirty = view.edited = false;
      draw();
      fit();  // another scheme: from its start, all of it when it fits at a readable size
    }

    async function handle(action, data) {
      if (!action.startsWith("scheme")) return false;
      closeMenu();
      switch (action) {
        case "schemes-open":
          await open();
          return true;
        case "scheme-new":
          if (view.edited && !await ask({ title: t("schemeDiscard"), yes: t("discardChanges") })) return true;
          view.scheme = normal(template(data.kind));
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
          fit(true);
          return true;
        case "scheme-intro-close":
          document.getElementById("scheme-intro")?.remove();
          remember({ intro_read: true });
          document.getElementById("scheme-inspector").querySelector("input")?.focus();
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
          // The number goes before the cut: cut away with the end of a long name, it left the same name for ever.
          const whole = t.plain("schemeCopyName").replace("{name}", block.name), named = (tail) => whole.slice(0, 40 - tail.length).trimEnd() + tail;
          let name = named(""), index = 2;
          while (names.has(name)) name = named(` ${index++}`);
          const copy = { ...JSON.parse(JSON.stringify(block)), id: uid(), name, x: block.x + 30, y: block.y + H + 40, start: false, main: false };
          view.scheme.blocks.push(copy);
          view.selected = { kind: "block", id: copy.id };
          touched();
          draw();
          return true;
        }
        case "scheme-folder": {
          const folder = await rpc("workspace_folder", { title: t("webhookFolder") });
          if (folder) { view.scheme.project = folder; touched(); drawInspector(); program.load(view.scheme); }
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
          if (!view.scheme.id) return true;
          {
            const works = view.data.runs.some((run) => run.scheme_id === view.scheme.id && !run.finished);
            if (!await ask({ title: t("schemeDeleteConfirm").replace("{name}", view.scheme.name), text: works ? t("schemeDeleteWorks") : "", yes: t(works ? "schemeStopDelete" : "promptDelete") })) return true;
          }
          view.data = await rpc("scheme_delete", { id: view.scheme.id });
          view.scheme = view.data.schemes[0] ? copy(view.data.schemes[0]) : normal(template("template"));
          view.dirty = !view.data.schemes.length;
          view.edited = false;
          draw();
          return true;
        case "scheme-run": {
          const task = document.getElementById("scheme-task").value.trim();
          if (!task) { FieldWrong.show(document.getElementById("scheme-task"), t("schemeTaskNeeded")); return true; }
          if (view.dirty) {
            const result = await rpc("scheme_save", view.scheme).catch((error) => { toast(error.message, true); return null; });
            if (!result) return true;
            view.scheme = copy((result.schemes.find((row) => row.id === result.id)));
            view.dirty = view.edited = false;
          }
          try {
            view.data = await rpc("scheme_run", { id: view.scheme.id, task });
            view.task = "";
            // The first run of a block with chosen tools waits for the engine's tool list.
            toast(t(view.data.waiting === "copy" ? "schemeWaitingCopy" : view.data.waiting ? "schemeWaitingTools" : "schemeStarted"));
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
        case "scheme-helper-add": {
          // data-helper-block, not data-block: the canvas takes [data-block] for a block card.
          const block = view.scheme.blocks.find((row) => row.id === data.helperBlock);
          if (!block) return true;
          const helper = team.fresh(block.helpers.length);
          block.helpers.push(helper);
          view.selected = { kind: "helper", id: `${block.id}/${helper.id}` };
          touched();
          draw();
          return true;
        }
        case "scheme-helper-select":
          view.selected = { kind: "helper", id: data.helper };
          drawBlocks();
          drawInspector();
          return true;
        case "scheme-helper-remove": {
          const { block, helper } = team.find(view.scheme, view.selected.id);
          if (!helper || !await ask({ title: t("schemeHelperDeleteConfirm").replace("{name}", helper.name), yes: t("promptDelete") })) return true;
          block.helpers = block.helpers.filter((row) => row.id !== helper.id);
          view.selected = { kind: "block", id: block.id };
          touched();
          draw();
          return true;
        }
        case "scheme-open-browser":
          if (holdsClose(() => host.openBrowser?.(data.chat))) return true;
          closeModal();
          await host.openBrowser?.(data.chat);
          return true;
        case "scheme-stop-turn":
          await rpc("cancel", { id: data.chat });
          return true;
        case "scheme-stop-thinking":
          await rpc("stop_thinking", { id: data.chat, ...(data.subagent ? { subagent_id: data.subagent } : {}) });
          return true;
        case "scheme-stop-subagent":
          await rpc("subagent_cancel", { id: data.chat, subagent_id: data.subagent });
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
            view.scheme = copy(result.schemes.find((row) => row.id === result.id));
            toast(t("schemeSaved"));
          }
          const then = view.afterClose;
          view.afterClose = null;
          view.dirty = view.edited = false;
          if (action === "scheme-close-save" && view.task.trim()) { // the scheme is kept, the task typed for a run is not
            draw();
            return holdsClose(then);
          }
          closeModal();
          if (then) await then();
          return true;
        }
        default:
          return program.handle(action, view.scheme, view.selected.kind === "block" ? view.scheme.blocks.find((row) => row.id === view.selected.id) : null);
      }
    }
    // The programs were changed elsewhere: what the open scheme may do is asked for again.
    function programsChanged() {
      if (document.querySelector(".schemes-modal") && view.scheme) program.load(view.scheme, true);
    }
    /* Closing with changes not saved asks first, as Settings does: keep editing, close without
       saving, or save and close; so does a task typed for a run, which has nowhere to be saved. `then`
       runs once the window is closed. True when it asked. */
    function holdsClose(then = null) {
      const dialog = document.querySelector(".schemes-modal");
      if (!dialog || (!view.edited && !view.task.trim())) return false;
      view.afterClose = then;
      if (!dialog.querySelector(".settings-confirm")) {
        dialog.insertAdjacentHTML("beforeend",
          `<div class="settings-confirm" role="alertdialog" aria-modal="true" aria-labelledby="scheme-confirm-title"><div class="settings-confirm-box">` +
          `<h3 id="scheme-confirm-title">${escape(t("settingsUnsavedTitle"))}</h3><p>${escape(t(view.edited ? "schemeDiscard" : "textUnsavedText"))}</p>` +
          `<div class="settings-confirm-actions"><button class="btn" data-action="scheme-close-keep">${escape(t("settingsKeepEditing"))}</button>` +
          `<button class="btn danger" data-action="scheme-close-discard">${escape(t("settingsDiscard"))}</button>` +
          (view.edited ? `<button class="btn primary" data-action="scheme-close-save">${escape(t("settingsSaveClose"))}</button>` : "") + `</div></div></div>`);
      }
      dialog.querySelector('[data-action="scheme-close-keep"]').focus();
      return true;
    }
    return { open, handle, update, renamed, holdsClose, programsChanged };
  } };
})();
