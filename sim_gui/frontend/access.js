/* The page for whoever works from the keyboard, with a screen reader or with the left hand: where the focus goes when
   a window closes, the page behind a window out of reach, the side panel's edge under the arrow keys, what the agent is
   doing said aloud, and the sides of the window (Settings -> Accessibility). */
window.Access = { /* Said once, whatever part of the page is drawn anew meanwhile: a line put in together with its own region is mostly not heard. */
say(text) {
  const region = document.getElementById("page-status");
  region.textContent = "";
  clearTimeout(this.saying);
  this.saying = setTimeout(() => { region.textContent = text; }, 60);
}, again(node, within) {
  /* The same button drawn anew inside that part of the page: by its id, by what its data say, or by that without what the next
     press makes of it and where it leads, which has just changed. An arrow that leads nowhere any more has the other one beside it. */
  const find = (own) => own ? [...within.querySelectorAll(node.localName + own)].filter((other) => other.getClientRects().length > 0 && other.checkVisibility()) : [];
  const by = (data) => Object.entries(data).map(([key, value]) => `[data-${key.replace(/[A-Z]/g, (letter) => "-" + letter.toLowerCase())}="${CSS.escape(value)}"]`).join("");
  const { on, to, ...about } = node.dataset;
  const same = find(node.id && "#" + CSS.escape(node.id))[0] || find(by(node.dataset))[0];
  if (same) return same;
  const near = find(by(about)), works = near.filter((other) => !other.disabled);
  return works.find((other) => other.title === node.title) || works[0] || near[0] || null;
}, create(host) {
  "use strict";
  const { t, icon, roles } = host;
  const $ = (selector) => document.querySelector(selector);
  const shell = $(".app-shell"), root = $("#modal-root"), prompt = $("#prompt");
  const there = (node) => !!node?.isConnected && node.getClientRects().length > 0 && node.checkVisibility();  // what a closed disclosure holds has its boxes too

  /* Windows ------------------------------------------------------------------------------------------------------- */
  const WINDOWS = "#modal-root > *, body > .modal-overlay", OVER = "#modal-root, body > .modal-overlay, body > dialog, #popover, .inline-select-menu";
  // Where the user is in the page, where in a window, and whether the last thing done was done with the mouse.
  let last = null, within = null, mouse = false;
  let opened = null;  // what the open window was opened from: {node, mouse}
  let asked = null;   // where in the window the user was when it asked something: {node}
  let place = null;   // which of the buttons that do the same it was: {alike, at}
  let waits = null;   // the button that is out of use while what it began goes on
  const alike = (node) => (node.dataset.action ? `${node.localName}[data-action="${CSS.escape(node.dataset.action)}"]` : "");
  document.addEventListener("focusin", ({ target }) => {
    if (!target.closest(OVER)) last = target;
    else if (!target.closest("#popover, .inline-select-menu, .settings-confirm")) {
      within = target;
      waits = null;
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
    const open = !!$(WINDOWS), question = !!$(":is(#modal-root, body > .modal-overlay) .settings-confirm");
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
  /* Where the nearest part of the page around it sends the focus once it is gone (the first of these places that is there):
     data-then on a form, back to what opened it; data-last on a list, when nothing is left in it. */
  const sent = (node, name, window_) => (node.closest("[data-then], [data-last]")?.dataset[name] || "").split("|").map((where) => where && window_.querySelector(where)).find(there);
  /* A window drew a part of itself anew, and what had the focus went with it: the focus is on the same button again, where
     the part that is gone sends it, on the button that took its place in a list, or at least in the window. */
  function hold() {
    if (!opened || !within || within.isConnected || document.activeElement !== document.body || asked) return;
    const window_ = [...document.querySelectorAll(WINDOWS)].pop();
    if (!window_) return;
    const near = place && [...window_.querySelectorAll(place.of)].filter(there), page = window_.querySelector('[role="tabpanel"], .modal') || window_;
    // A field put in focus for whoever uses the mouse would only be framed for nothing.
    const led = (name) => { const one = sent(within, name, window_); return mouse && one?.matches("input, textarea") ? null : one; };
    const next = window.Access.again(within, window_) || led("then") || near?.[Math.min(place.at, near.length - 1)] || led("last") || page;
    if (next === page) page.tabIndex = -1;
    if (next.disabled) waits = next;
    next.focus({ preventScroll: true });
  }
  /* The page under the windows is drawn anew all the time. What the keyboard was at has the focus again; when it is gone for
     good the message field has it, and not some other button, which nobody chose. Only a chat of the list leaves it to its
     neighbour, and a panel that is put away to the button that brings it back. With the mouse nothing is looked at. */
  const NEXT = '.session-row, [data-action="toggle-sidebar"], [data-action="toggle-details"]';
  let kept = null; // { node, of, at, asked }
  function regain() {
    if (!kept || shell.inert || ![document.body, kept.node].includes(document.activeElement)) return;
    const near = kept.of ? [...shell.querySelectorAll(kept.of)].filter(there) : [];
    // A question that was answered does not leave the focus on the same button of the next one, which nobody has read.
    const next = there(kept.node) ? kept.node : !kept.asked && (window.Access.again(kept.node, shell) || near[Math.min(kept.at, near.length - 1)]) || prompt;
    if (!next.disabled && next !== document.activeElement) next.focus({ preventScroll: true }); // out of use while it asks the app, it has the focus after that
  }
  const under = new MutationObserver(() => { if (kept && document.activeElement === document.body) regain(); });
  document.addEventListener("focusin", ({ target }) => {
    if (mouse || target === prompt || !shell.contains(target) || !(target.id || alike(target))) {
      if (!target.closest(OVER)) kept = null;
      return;
    }
    const of = target.matches(NEXT) ? alike(target) : "";
    kept = { node: target, of, at: of ? [...shell.querySelectorAll(of)].indexOf(target) : 0, asked: !!target.closest("#question") };
    under.observe(shell, { childList: true, subtree: true, attributes: true, attributeFilter: ["disabled"] });
  });
  document.addEventListener("focusout", ({ target }) => queueMicrotask(() => {
    if (target !== kept?.node || document.activeElement !== document.body) return;
    if (there(target) && !target.disabled) kept = null; // let go of, and not taken away: nobody waits for it back
    else regain(); // put away with its card or its panel
  }));
  document.addEventListener("pointerdown", () => { kept = null; under.disconnect(); }, true);
  // Enter pressed twice on a button, or held down: that is not for the message field, which has just been given the focus. Who
  // chose a model by its name and presses Enter again means to send.
  let entered = 0, twice = 0; // when Enter was last pressed anywhere else, and how long another one is the same press
  document.addEventListener("pointerdown", () => { entered = 0; }, true);
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Enter") entered = 0;
    else if (event.target !== prompt) [entered, twice] = [event.timeStamp, event.target.matches("input, textarea") ? 250 : Aim.WAIT];
    else if (entered && (event.repeat || event.timeStamp - entered < twice)) {
      event.preventDefault();
      event.stopImmediatePropagation();
    } else entered = 0;
  }, true);

  /* A button is out of use while it asks a server, and the browser takes the focus from it: it has it back once it works again,
     unless the user has gone on. */
  function back({ target }) {
    if (target.disabled) waits = target === within && [target, document.body].includes(document.activeElement) ? target : waits;
    else if (target === waits) {
      waits = null;
      if (document.activeElement === document.body) target.focus({ preventScroll: true });
    }
  }
  /* Where the user is in the window though nothing has the focus: Tab goes on from there, not from the window's beginning. */
  const held = () => { const window_ = [...document.querySelectorAll(WINDOWS)].pop(); return !within || !window_ ? null : there(within) ? within : window.Access.again(within, window_); };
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
  const watch = new MutationObserver((records) => {
    for (const record of records) {
      if (record.type === "attributes") back(record);
      // A window over another one (a project's check) stands in the page itself: what it asks is seen as well.
      else if (record.target === document.body) for (const node of record.addedNodes) if (node.matches?.(".modal-overlay")) watch.observe(node, { childList: true, subtree: true });
    }
    if (records.every((record) => record.type === "attributes")) return;
    follow();
    name();
    hold();
    soon ||= requestAnimationFrame(() => { soon = 0; roles.belong(root); });
  });
  watch.observe(root, { childList: true, subtree: true, attributes: true, attributeFilter: ["disabled"] });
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
  return { follow, held, listen, sides, side, turned, choices, mark, SIDES: Object.keys(USUAL) };
} };
