/* The page for whoever works from the keyboard, with a screen reader or with the left hand: where the focus goes when
   a window closes, the page behind a window out of reach, the side panel's edge under the arrow keys, what the agent is
   doing said aloud, and the sides of the window (Settings -> Accessibility). */
window.Access = { again(node, within) {
  /* The same button drawn anew inside that part of the page, by its id or by what its data say. */
  const data = Object.entries(node.dataset).map(([key, value]) => `[data-${key.replace(/[A-Z]/g, (letter) => "-" + letter.toLowerCase())}="${CSS.escape(value)}"]`).join("");
  const find = (own) => own ? [...within.querySelectorAll(node.localName + own)].find((other) => other.getClientRects().length > 0) || null : null;
  return find(node.id && "#" + CSS.escape(node.id)) || find(data);
}, create(host) {
  "use strict";
  const { t, icon, roles } = host;
  const $ = (selector) => document.querySelector(selector);
  const shell = $(".app-shell"), root = $("#modal-root"), prompt = $("#prompt");
  const there = (node) => !!node?.isConnected && node.getClientRects().length > 0;

  /* Windows ------------------------------------------------------------------------------------------------------- */
  const WINDOWS = "#modal-root > *, body > .modal-overlay", OVER = "#modal-root, body > .modal-overlay, body > dialog, #popover, .inline-select-menu";
  // Where the user is in the page, where in a window, and whether the last thing done was done with the mouse.
  let last = null, within = null, mouse = false;
  let opened = null;  // what the open window was opened from: {node, mouse}
  let asked = null;   // where in the window the user was when it asked something: {node}
  let place = null;   // which of the buttons that do the same it was: {alike, at}
  const alike = (node) => (node.dataset.action ? `${node.localName}[data-action="${CSS.escape(node.dataset.action)}"]` : "");
  document.addEventListener("focusin", ({ target }) => {
    if (!target.closest(OVER)) last = target;
    else if (!target.closest("#popover, .inline-select-menu, .settings-confirm")) {
      within = target;
      const of = alike(target), window_ = of && target.closest(WINDOWS);
      place = window_ ? { of, at: [...window_.querySelectorAll(of)].indexOf(target) } : null;
    }
  });
  // Nowhere: a click on an empty place.
  document.addEventListener("focusout", (event) => { if (!event.relatedTarget && event.target === last) last = null; });
  document.addEventListener("pointerdown", () => { mouse = true; }, true);
  document.addEventListener("keydown", () => { mouse = false; }, true);

  /* A window came or went. toPrompt: what the user chose in it leads to the chat. */
  function follow(toPrompt = false) {
    const open = !!$(WINDOWS), question = !!root.querySelector(".settings-confirm");
    if (question && !asked) asked = { node: within };
    else if (!question && asked) {
      const { node } = asked;
      asked = null;
      if (open && there(node) && !$(WINDOWS).contains(document.activeElement)) node.focus({ preventScroll: true });
    }
    if (open === !!opened) return;
    shell.inert = open;
    if (open) {
      opened = { node: last, mouse };
      return;
    }
    const from = opened;
    opened = within = null;
    // With the mouse from beginning to end, the message box is ready to be typed into, as it is after any click on a chat.
    const back = toPrompt || (from.mouse && mouse) || !from.node ? null : there(from.node) ? from.node : window.Access.again(from.node, shell);  // the list it stood in may have been drawn anew
    (there(back) ? back : prompt).focus({ preventScroll: true });
  }
  /* A window drew a part of itself anew, and what had the focus went with it: the focus is on the same button again, on
     the one that took its place in a list, or at least in the window. */
  function hold() {
    if (!opened || !within || within.isConnected || document.activeElement !== document.body || asked) return;
    const window_ = [...document.querySelectorAll(WINDOWS)].pop();
    if (!window_) return;
    const near = place && [...window_.querySelectorAll(place.of)].filter(there), page = window_.querySelector('[role="tabpanel"], .modal') || window_;
    const next = window.Access.again(within, window_) || near?.[Math.min(place.at, near.length - 1)] || page;
    if (next === page) page.tabIndex = -1;
    next.focus({ preventScroll: true });
  }
  let soon = 0;
  /* The words beside a field are its name, also where the markup does not tie them to it. */
  let names = 0;
  function name() {
    for (const label of document.querySelectorAll("#modal-root .setting-field > label:not([for]), body > .modal-overlay .setting-field > label:not([for])")) {
      const field = label.parentElement.querySelector('input:not([type="hidden"]), select, textarea');
      if (!field || field.labels?.length || field.hasAttribute("aria-label") || field.hasAttribute("aria-labelledby")) continue;
      label.id ||= "field-name-" + ++names;
      field.setAttribute("aria-labelledby", label.id);
    }
  }
  const watch = new MutationObserver(() => {
    follow();
    name();
    hold();
    soon ||= requestAnimationFrame(() => { soon = 0; roles.belong(root); });
  });
  watch.observe(root, { childList: true, subtree: true });
  watch.observe(document.body, { childList: true });

  /* The side panel's edge ------------------------------------------------------------------------------------------ */
  const edge = $("#resize-handle"), panel = $("#details"), LEAST = 290;
  const most = () => Math.max(LEAST, Math.floor(UiZoom.page(window.innerWidth) * 0.55));
  // The panel may stand on either side: it grows when its edge goes away from it.
  const grows = () => (edge.getBoundingClientRect().left > panel.getBoundingClientRect().left ? 1 : -1);
  function widen(width) {
    if (width) document.documentElement.style.setProperty("--details-width", Math.round(Math.max(LEAST, Math.min(most(), width))) + "px");
    else document.documentElement.style.removeProperty("--details-width");
    measure();
  }
  function measure() {
    edge.setAttribute("aria-valuemin", LEAST);
    edge.setAttribute("aria-valuemax", most());
    edge.setAttribute("aria-valuenow", panel.offsetWidth);
  }
  edge.addEventListener("pointerdown", (event) => {
    const start = event.clientX, width = panel.offsetWidth, way = grows();
    const move = (at) => widen(width + way * UiZoom.page(at.clientX - start));
    const stop = () => {
      document.removeEventListener("pointermove", move);
      document.removeEventListener("pointerup", stop);
    };
    document.addEventListener("pointermove", move);
    document.addEventListener("pointerup", stop);
  });
  edge.addEventListener("dblclick", () => widen(0));
  edge.addEventListener("keydown", (event) => {
    const step = (event.shiftKey ? 64 : 16) * grows();
    const width = { ArrowRight: panel.offsetWidth + step, ArrowLeft: panel.offsetWidth - step, Home: LEAST, End: most() }[event.key];
    if (width === undefined) return;
    event.preventDefault();
    widen(width);
  });
  new ResizeObserver(measure).observe(panel);

  /* What the agent is doing ----------------------------------------------------------------------------------------- */
  const region = $("#agent-status"), QUIET = 3000;
  const WORDS = { working: "sayWorking", waiting: "sayWaiting", done: "sayDone", failed: "sayFailed", stopped: "sayStopped" };
  const heard = { chat: "", phase: "", said: "", at: 0, timer: 0 };
  function phaseOf(chat) {
    if (!chat) return "";
    if (chat.question || chat.help?.offer || chat.status === "waiting") return "waiting";
    if (["starting", "running"].includes(chat.status)) return "working";
    const answer = chat.messages?.at(-1);
    if (answer?.role !== "assistant") return "";
    return answer.cancelled ? "stopped" : answer.interrupted || answer.blocks?.at(-1)?.type === "error" ? "failed" : "done";
  }
  /* The open chat as it is now, asked as often as it is drawn. Said is only another state than before, and no more
     than one in a few seconds: of quick changes, the last. */
  function listen(chat) {
    const phase = phaseOf(chat), another = (chat?.id || "") !== heard.chat;
    if (!another && phase === heard.phase) return;
    clearTimeout(heard.timer);
    // How the last turn of a chat went is no news when the chat is opened.
    if (another) Object.assign(heard, { chat: chat?.id || "", said: ["working", "waiting"].includes(phase) ? "" : phase });
    else if (phase === "working" && !["working", "waiting"].includes(heard.phase)) heard.said = "";
    heard.phase = phase;
    const wait = heard.at + QUIET - Date.now();
    if (wait > 0) heard.timer = setTimeout(say, wait);
    else say();
  }
  function say() {
    if (heard.said === heard.phase) return;
    Object.assign(heard, { said: heard.phase, at: Date.now() });
    // Emptied first: the same words twice in a row are heard twice only so.
    region.textContent = "";
    const text = heard.phase && t(WORDS[heard.phase]);
    setTimeout(() => { region.textContent = text; }, 60);
  }

  /* The buttons that show a panel say whether it is there. */
  function panels() {
    const { classList } = document.body;
    for (const [action, open] of [["toggle-sidebar", !classList.contains("sidebar-hidden")], ["toggle-details", classList.contains("details-open")]])
      for (const button of document.querySelectorAll(`.app-shell [data-action="${action}"]`)) button.setAttribute("aria-expanded", open);
  }
  new MutationObserver(panels).observe(document.body, { attributes: true, attributeFilter: ["class"] });
  panels();

  /* The sides of the window ------------------------------------------------------------------------------------------ */
  // The usual ones, by the way the page is read: start is where a line begins. The left-handed mode turns all four.
  const USUAL = { sidebar_side: "start", tab_close_side: "end", split_side: "end", menu_side: "end" };
  const across = (side) => (side === "start" ? "end" : "start");
  const turned = (on) => Object.fromEntries(Object.entries(USUAL).map(([key, side]) => [key, on ? across(side) : side]));
  let now = { ...USUAL };
  const leftward = (side) => (side === "start") === (getComputedStyle(document.documentElement).direction !== "rtl");
  /* "left" or "right", as it is on the screen. "details": the project panel, across from the sidebar. */
  const side = (key) => (leftward(key === "details" ? across(now.sidebar_side) : now[key]) ? "left" : "right");
  function sides(settings) {
    now = Object.fromEntries(Object.entries(USUAL).map(([key, usual]) => [key, settings[key] || usual]));
    const page = document.documentElement.dataset;
    if (page.sidebar !== now.sidebar_side) {
      page.sidebar = now.sidebar_side;
      // The buttons that bring a panel back stand where it comes from.
      const bar = $(".topbar"), reopen = $(".sidebar-reopen"), toggle = $('.topbar [data-action="toggle-details"]');
      if (now.sidebar_side === "end") {
        bar.append(reopen);
        bar.prepend(toggle);
      } else {
        bar.prepend(reopen);
        $(".topbar-actions").append(toggle);
      }
    }
    page.tabClose = now.tab_close_side;
    page.split = now.split_side;
    for (const [action, key] of [["toggle-sidebar", "sidebar_side"], ["toggle-details", "details"]]) {
      for (const button of document.querySelectorAll(`.app-shell [data-action="${action}"][data-icon]`)) {
        const name = "panel-" + side(key);
        if (button.dataset.icon !== name) button.innerHTML = icon(button.dataset.icon = name);
      }
    }
  }
  /* Both sides of a choice, the left one first. */
  const choices = (left = t("sideLeft"), right = t("sideRight")) => [[leftward("start") ? "start" : "end", left], [leftward("start") ? "end" : "start", right]];
  /* The one switch over the four choices: on, off, or neither when they are mixed. */
  function mark(settings) {
    const box = $("#left-handed");
    if (!box) return;
    const over = Object.keys(USUAL).filter((key) => (settings[key] || USUAL[key]) !== USUAL[key]).length;
    box.checked = over === Object.keys(USUAL).length;
    box.indeterminate = over > 0 && !box.checked;
  }
  return { follow, listen, sides, side, turned, choices, mark, SIDES: Object.keys(USUAL) };
} };
