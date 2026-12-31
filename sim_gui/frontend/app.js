/* Local, dependency-light UI. All operating-system actions go through the allowlisted bridge. */
"use strict";
(() => {
  const $ = (selector) => document.querySelector(selector);
  const $$ = (selector) => [...document.querySelectorAll(selector)];
  const icon = Icons.icon;
  const escape = (value) =>
    String(value ?? "").replace(
      /[&<>"']/g,
      (c) =>
        ({
          "&": "&amp;",
          "<": "&lt;",
          ">": "&gt;",
          '"': "&quot;",
          "'": "&#39;",
        })[c],
    );
  const state = {
    settings: { language: "en", theme: "light", font_size: 15 },
    sessions: [],
    current: null,
    draftMode: {}, // what the Mode menu chose for the chat the next message makes
    model: "",
    permission: "default",
    attachments: [],
    images: [],
    points: [], // places of a page marked for the agent (points.js)
    // Files dragged in from anywhere (not only the project): their contents travel with the message.
    files: [],
    // Chats chosen together in the sidebar, and the one chosen last (the start of a Shift run).
    selected: new Set(),
    selectAnchor: "",
    // What each simple setting is by default, for the "changed" marks in Settings.
    defaults: {},
    // Up and Down in an empty message field: which earlier message is shown (-1: none).
    historyIndex: -1,
    // Chat search filters (kept while the app is open).
    searchFilters: { bookmarks: false, errors: false, period: "", folder: "" },
    archive: false,
    details: false,
    tab: "changes",
    folder: "",
    git: null,
    catalog: { modes: [], mcp: [], skills: [] },
    models: [],
    drafts: {},
    settingsTab: "general",
    settingsDraft: null,
    panelGeneration: 0,
    changeScope: "session",
    // The changes tab above the chat: open or not, shown or not, and what it shows.
    changesTab: false,
    // The chat's console in a tab beside Code (Settings -> Console).
    terminalTab: false,
    surfaceTerminal: false,
    studyTab: false,
    surfaceStudy: false,
    surfaceChanges: false,
    // The files of the project in a tab of their own (files_page.js).
    filesTab: false,
    surfaceFiles: false,
    changesPage: { scope: "session", path: null },
    selectedSubagent: null,
    surfaceAgent: null,
    closedAgents: new Set(),
    openFile: null,
    pendingSend: null,
    undo: null, // the message just sent, while it can be cancelled: { delay, timer, sent }
    lastSent: null,
  };
  const pending = new Map();
  let desktop,
    counter = 0,
    renderQueued = false,
    sending = new Set(), // the messages on their way, by the draft keys of their chats
    copying = new Set(), // of those, new chats whose copy of the project is being made
    again = null, // what Enter was pressed on while its chat's message was on its way: { key, text }
    whyNot = false, // "Deny with a reason" was pressed here: the reason is typed next
    saving = false,
    draftTimer,
    lastFrame = 0,
    renderDeferred = false,
    resyncing = false,
    pauseTimer = 0,
    gone = "", // why nothing reaches the app, by the name of the words that say it (connectionGone)
    served = null, // what is this browser's own when the app's computer, or its process, has no screen (served.js)
    touched = 0, // when the user last pressed something
    translations = {};
  for (const press of ["pointerdown", "keydown"]) window.addEventListener(press, () => { touched = performance.now(); }, true);
  window.uiErrors = [];
  window.addEventListener("error", (event) =>
    window.uiErrors.push(String(event.message)),
  );
  window.addEventListener("unhandledrejection", (event) => {
    window.uiErrors.push(String(event.reason));
    toast(String(event.reason?.message || event.reason), true);
  });
  const t = (key) => Way.text(t.plain(key));
  /* The same text for what is kept or sent (a ready scheme, a prompt put into the message box), not
     only shown: without the marks that keep names in order among Arabic words (way.js). */
  t.plain = (key) =>
    translations[state.settings.language]?.[key] ?? translations.en?.[key] ?? translations.ru?.[key] ?? key;
  const pluralRules = new Map();
  /* The word alone, in the form it has after this number. */
  function counted(key, count) {
    const language = state.settings.language || "en";
    if (!pluralRules.has(language)) pluralRules.set(language, new Intl.PluralRules(language));
    const forms = t(key);
    return forms[pluralRules.get(language).select(count)] ?? forms.other;
  }
  const plural = (key, count) => `${formatNumber(count)} ${counted(key, count)}`;
  const { apart } = Way;
  // The parts of a list with the comma of the interface's language between them, one after another the way the page is read, and those of a line of facts.
  function listed(parts) {
    const there = parts.filter(Boolean).map(apart);
    return (there.length && Way.rtl() ? "\u200f" : "") + there.join({ ar: "، ", ur: "، ", zh: "，" }[state.settings.language] || ", ");
  }
  const dotted = (parts) => Way.dots(...parts);
  // The focus, the page behind a window, the side panel's edge, and what the agent is doing said aloud.
  const roles = Roles.create({ t, close: () => closePopover(), pending: () => !!(state.pendingSend || state.undo) });
  const access = Access.create({ t, icon: Icons.icon, roles });
  const signals = Signals.create({ state, t, escape, icon: Icons.icon, toggle: (...of) => toggle(...of) });
  // Settings -> Accessibility, and how the page reads, looks and moves by it.
  const accessPage = AccessPage.create({ state, t, escape, icon: Icons.icon, access, signals, field: (...of) => field(...of), toggle: (...of) => toggle(...of),
    sizeField: (...of) => sizeField(...of), redraw: () => renderSettings(), changed: () => { applyTheme($(".settings-modal") && state.settingsDraft ? state.settingsDraft : state.settings); if (state.current) renderConversation(); } });
  // A string with its {places} filled in; a number is written as the language writes it.
  const filled = (key, values = {}) => Object.entries(values).reduce((text, [name, value]) =>
    text.replaceAll(`{${name}}`, () => typeof value === "number" ? value.toLocaleString(state.settings.language || "en", { maximumFractionDigits: 2 }) : apart(value ?? "")), t(key));
  const basename = (path) =>
    String(path || "")
      .replace(/[\\/]+$/, "")
      .split(/[\\/]/)
      .pop() || "";
  // The folder the app makes in Temp for a chat without a project (bridge.py, temporary_folder): its name says nothing to anybody.
  const isTemporary = (path) => /^chat-\d{8}-\d{6}-[0-9a-f]{6}$/.test(basename(path));
  const folderName = (path) => (isTemporary(path) ? t("temporaryFolder") : basename(path));
  const isRunning = () =>
    ["starting", "running", "waiting"].includes(state.current?.status);
  const currentProject = () =>
    state.current?.project || state.settings.default_project || "";

  function rpc(method, args = {}) {
    return ServedPage.here || state.screenless ? served.take(method, args, request) : request(method, args);
  }
  /* paths: those of the app's computer, where it would open a window of the system's to choose them (served.js). */
  function request(method, args = {}, paths = undefined) {
    return new Promise((resolve, reject) => {
      if (!desktop) {
        reject(new Error("Desktop bridge is unavailable"));
        return;
      }
      if (gone) return reject(new Error(t(gone)));
      const id = String(++counter);
      const timeout = setTimeout(
        () => {
          pending.delete(id);
          reject(new Error("Desktop request timed out: " + method));
        },
        [
          "choose_project",
          "choose_engine",
          "choose_python",
          "workspace_folder",
          "attach",
          "export",
          "import",
          "import_cli",
          "program_journal_export",
          "findings_export",
          "finding_evidence_add",
        ].includes(method)
          ? 900000
          : method === "external_test" ? 120000 : 30000, // more when the app says that it is under way
      );
      pending.set(id, { resolve, reject, timeout });
      desktop.request(JSON.stringify({ id, method, args, paths }));
    });
  }

  /* Notices sit at the top, under the header: away from the message box and the menus that open
     over it. A repeat, or a notice of the same kind (key: "on" then "off"), takes the place of the
     one before, so a failing action builds no wall of errors; a click or its × closes it, and the
     pointer over it keeps it until it leaves. */
  /* `actions`: what can be done about it right there, [{ words, run }]; each can be done elsewhere too, for whoever is late. */
  /* stay: until it is closed. */
  function toast(message, error = false, key = "", actions = [], stay = false) {
    // The bar over the page says this for as long as it lasts; here it only answers a press that came to nothing.
    if (gone && String(message) === t(gone) && performance.now() - touched > 1000) return;
    const stack = $("#toasts");
    // Python reports errors in English; known ones have a translation.
    const text = Way.text(t("errors")?.[message] ?? String(message));
    const life = stay ? Infinity : actions.length ? 9000 : error ? 7500 : 3000;
    const leave = () => { if (element._life < Infinity) element._timer = setTimeout(() => element.remove(), element._life); };
    let element = [...stack.children].find((row) => (key && row._key === key) || row._text === text);
    if (!element) {
      while (stack.children.length >= 3) stack.firstElementChild.remove();
      element = document.createElement("div");
      element.addEventListener("click", (event) => {
        // Closing a notice leaves an open menu as it is.
        event.stopPropagation();
        clearTimeout(element._timer);
        element.remove();
        const chosen = element._actions[event.target.closest(".toast-do")?.dataset.index];
        if (chosen) Promise.resolve(chosen.run()).catch((failed) => toast(failed.message, true));
      });
      for (const stay of ["mouseenter", "focusin"]) element.addEventListener(stay, () => clearTimeout(element._timer));
      for (const go of ["mouseleave", "focusout"]) element.addEventListener(go, () => {
        clearTimeout(element._timer);
        leave();
      });
      stack.append(element);
    }
    element.className = "toast" + (error ? " error" : "");
    element.setAttribute("role", error ? "alert" : "status");
    Object.assign(element, { _key: key, _text: text, _life: life, _actions: actions });
    element.innerHTML = `<span></span>${actions.map(({ words }, index) => `<button type="button" class="toast-do" data-index="${index}">${escape(words)}</button>`).join("")}<button type="button" class="toast-close" aria-label="${escape(t("close"))}">${icon("close")}</button>`;
    element.firstElementChild.textContent = text;
    clearTimeout(element._timer);
    leave();
    placeToasts();
  }

  /* What a notice said is so no longer. */
  function unsay(key) {
    for (const row of [...$("#toasts").children]) if (row._key === key) row.remove();
  }

  const onScreen = (node) => node && node.getClientRects().length > 0;
  /* The free middle of a window's head, between its name and its buttons: null when a notice does not fit there. */
  function inHead(modal, stack, gap) {
    const head = modal.querySelector(".modal-header, header");
    if (!onScreen(head)) return null;
    const box = head.getBoundingClientRect(), taken = [...head.querySelectorAll("button, input, select, a, svg")].filter(onScreen).map((node) => node.getBoundingClientRect());
    const words = document.createTreeWalker(head, NodeFilter.SHOW_TEXT), range = document.createRange();
    while (words.nextNode()) if (words.currentNode.data.trim()) { range.selectNode(words.currentNode); taken.push(range.getBoundingClientRect()); }
    let from = box.left, widest = { width: 0 };
    for (const { left, right } of [...taken.sort((one, other) => one.left - other.left), { left: box.right, right: box.right }]) {
      if (left - from > widest.width) widest = { width: left - from, center: (left + from) / 2 };
      from = Math.max(from, right);
    }
    const width = widest.width - 2 * gap;
    if (width < 240 * UiZoom.get()) return null;
    stack.style.maxWidth = UiZoom.page(width) + "px";
    const { height } = stack.getBoundingClientRect();
    if (height <= box.height - gap / 2) return { center: widest.center, top: box.top + (box.height - height) / 2 };
    stack.style.maxWidth = "";
    return null;
  }
  /* Notices go beside what the user works in, never over it: in the chat, just above the message
     box with the cards over it, or above a menu open there; with a window open (Settings, Schemes),
     on the dimmed space under it, else in the free middle of its head, else just above its footer.
     With no room, under the header. */
  function placeToasts() {
    const stack = $("#toasts");
    if (!stack?.children.length) return;
    stack.style.maxWidth = "";
    const screen = { width: innerWidth, height: innerHeight };
    const height = stack.getBoundingClientRect().height;
    const gap = 10 * UiZoom.get();
    const header = ($(".topbar")?.getBoundingClientRect().bottom || 0) + gap;
    let place = null;  // {center, bottom} or {center, top}, in the screen's pixels
    const modal = [...document.querySelectorAll(".modal-overlay > section.modal")].filter(onScreen).pop();
    if (modal) {
      const box = modal.getBoundingClientRect();
      const footer = [...modal.querySelectorAll("footer")].filter(onScreen).pop();
      if (screen.height - box.bottom >= height + 2 * gap) place = { center: box.left + box.width / 2, top: box.bottom + gap };
      else place = inHead(modal, stack, gap) || footer && { center: box.left + box.width / 2, bottom: footer.getBoundingClientRect().top - gap };
    } else {
      const area = $("#composer-area");
      if (onScreen(area)) {
        const box = area.getBoundingClientRect();
        let edge = box.top;
        // What sits over the message box in its column: an open menu, the turn's change card.
        for (const over of [$("#popover:not(.hidden)"), $("#change-card:not(.hidden)")]) {
          if (!onScreen(over)) continue;
          const rect = over.getBoundingClientRect();
          if (rect.right > box.left && rect.left < box.right && rect.top < edge && rect.bottom > edge - 2 * height - 4 * gap) edge = rect.top;
        }
        if (edge - gap - height >= header) place = { center: box.left + box.width / 2, bottom: edge - gap };
      }
    }
    stack.classList.toggle("placed", !!place);
    if (!place) {
      stack.style.left = stack.style.top = stack.style.bottom = "";
      return;
    }
    const half = stack.getBoundingClientRect().width / 2 + gap;
    const center = Math.min(screen.width - half, Math.max(half, place.center));
    stack.style.left = UiZoom.page(center) + "px";
    stack.style.top = place.top !== undefined ? UiZoom.page(place.top) + "px" : "auto";
    stack.style.bottom = place.bottom !== undefined ? UiZoom.page(screen.height - place.bottom) + "px" : "auto";
  }
  addEventListener("resize", () => placeToasts());
  new MutationObserver(() => placeToasts()).observe($("#modal-root"), { childList: true }); // a window opened under one, or gone from under it

  let promptMarkdown = null;
  /* The user's own animations (Settings -> Appearance) in place of the spinner: while the model
     reasons ("thinking") and while a tool works ("tool"). Shown as a CSS background picture. */
  function applyAnimations(settings = state.settings) {
    const root = document.documentElement;
    for (const slot of ["thinking", "tool"]) {
      const url = document.documentElement.dataset.motion ? "" : settings["anim_" + slot] || "";
      root.toggleAttribute("data-anim-" + slot, !!url);
      if (url) root.style.setProperty("--anim-" + slot, `url("${url}")`);
      else root.style.removeProperty("--anim-" + slot);
    }
    root.style.setProperty("--anim-size", (Number(settings.anim_size) || 18) + "px");
  }
  function applyTheme(settings = state.settings) {
    document.documentElement.lang = settings.language || "en";
    // Arabic and Urdu are read from right to left (i18n.py has the same two): the whole page turns round.
    const way = ["ar", "ur"].includes(settings.language) ? "rtl" : "ltr";
    if (document.documentElement.dir !== way) document.documentElement.dir = way;
    accessPage.look(settings);
    applyAnimations(settings);
    // Markdown colours in the prompt box while typing (Settings → Appearance).
    promptMarkdown ||= PromptMarkdown.attach(document.getElementById("prompt"));
    promptMarkdown.enable(!!settings.composer_markdown);
    codeBlocks.use(settings.composer_code_blocks !== false, !!settings.composer_markdown);
    // A theme of the user's own lies over the built-in light or dark one it names.
    const name = themeInUse(settings);
    const own = Themes.apply({ ...settings, theme: name }, document.documentElement.dataset.contrast === "high");
    document.documentElement.dataset.theme = own ? own.base : name === "dark" ? "dark" : "light";
    // Settings → Accessibility decides the text size; a theme's own size only fills that field when
    // the theme is chosen (themeChosen), so the user's choice is never overruled by a theme.
    const size = Number(settings.font_size) || 15;
    document.documentElement.style.setProperty("--font-size", size + "px");
    document.documentElement.style.setProperty("--text-scale", size / 15);
    // The interface's scale: everything larger or smaller, as the browser's own zoom does. Code
    // that places things by the pointer reads it through UiZoom (frame.js); vh and vw in the
    // styles are divided by --ui-zoom.
    const scale = Math.max(0.7, Math.min(2, (Number(settings.ui_scale) || 100) / 100));
    document.documentElement.style.zoom = scale === 1 ? "" : String(scale);
    document.documentElement.style.setProperty("--ui-zoom", String(scale));
  }
  // Settings seen at once while they are being chosen, before they are saved.
  const SEEN_AT_ONCE = new Set(["theme", "theme_light", "theme_dark", ...accessPage.SEEN]);

  /* The theme shown now: the one chosen or, following the system, the one picked for the
     system's light or dark look (Settings → Appearance). */
  function themeInUse(settings = state.settings) {
    if (settings.theme !== "system") return settings.theme || "light";
    return matchMedia("(prefers-color-scheme:dark)").matches ? settings.theme_dark || "dark" : settings.theme_light || "light";
  }
  /* Settings → Appearance: one theme, or (following the system) a theme for its light look and
     one for its dark look, each built-in or the user's own. */
  function themeFields() {
    const draft = state.settingsDraft;
    const follow = draft.theme === "system";
    const choices = [["light", t("light")], ["dark", t("dark")], ...(draft.custom_themes || []).map((row) => ["custom:" + row.id, row.name])];
    return `<div class="setting-toggle"><span><strong data-label>${escape(t("themeFollowSystem"))}</strong><small data-help>${escape(t("themeFollowSystemHelp"))}</small></span>` +
      `<input class="switch" type="checkbox" id="theme-follow-system"${follow ? " checked" : ""} aria-label="${escape(t("themeFollowSystem"))}"></div>` +
      (follow ? field("theme_light", "themeForLight", "", choices) + field("theme_dark", "themeForDark", "", choices) : field("theme", "theme", "", choices));
  }
  /* The system followed or not: the theme shown so far stays (following, in the place of the
     look it is made for). */
  function themeFollow(on) {
    captureSettings();
    const draft = state.settingsDraft;
    if (on && draft.theme !== "system") {
      const own = String(draft.theme).startsWith("custom:") && (draft.custom_themes || []).find((row) => "custom:" + row.id === draft.theme);
      const dark = own ? own.base === "dark" : draft.theme === "dark";
      if (own) draft[dark ? "theme_dark" : "theme_light"] = draft.theme;
      draft.theme = "system";
    } else if (!on && draft.theme === "system") draft.theme = themeInUse(draft);
    const main = $("#settings-main"), top = main?.scrollTop || 0;
    renderSettings();
    if (main) $("#settings-main").scrollTop = top;
    $("#theme-follow-system")?.focus();
    applyTheme(draft);
  }

  /* A theme chosen: a theme of the user's own may suggest a text size of its own (15, the
     template's, is no suggestion), which goes into the Text size field, where it can be changed
     like any other. */
  function themeChosen(draft, value) {
    // Following the system, a theme of one's own takes the place of the look it is made for.
    const mine = String(value).startsWith("custom:") && (draft.custom_themes || []).find((row) => "custom:" + row.id === value);
    if (draft.theme === "system" && mine) draft[mine.base === "dark" ? "theme_dark" : "theme_light"] = value;
    else draft.theme = value;
    const own = mine;
    if (own?.font_size && Number(own.font_size) !== 15) {
      draft.font_size = own.font_size;
      const field = $("#setting-font_size");
      if (field) field.value = own.font_size;
    }
  }

  /* Esc in a form of Settings (adding a server, a prompt, a webhook…) closes that form, as its Cancel
     does, not the whole window; Esc again closes the window. */
  const FORM_TYPED = { "mcp-cancel": () => controls.typedIn("server"), "rule-cancel": () => controls.typedIn("rule"), "mcp-rule-cancel": () => controls.typedIn("mcpRule"),
    "channel-cancel": () => channelsPage.unsaved(), "command-cancel": () => ownCommands.unsaved(), "prompt-cancel": () => prompts.unsaved(), "server-cancel": () => modelServers.unsaved(),
    "webhook-cancel": () => webhooksPage.typedHook(), "proxy-cancel": () => proxiesPage.unsaved(), "secret-cancel": () => locksPage.typedSecret(), "own-key-cancel": () => ownKeys.unsaved() };
  const FORM_CANCEL = Object.keys(FORM_TYPED).map((action) => `[data-action="${action}"]`).join();
  const FORM_BOX = "#mcp-config-editor, #mcp-rule-editor, .rule-form, .channel-editor, .prompt-editor, .secret-row.editing";
  /* Enter in a field of one line there presses the form's main button; so it does in a small window (a chat's name, a workspace). */
  const saveOf = (target) => target.matches("input:not([type=checkbox], [type=radio], [readonly], .search-input)") &&
    target.closest(`${FORM_BOX}, #modal-root .compact-modal`)?.querySelector(".btn.primary");
  /* Ctrl+Enter does it from a text of several lines as well, where Enter begins a line. */
  const doneOf = (target) => target.matches("textarea, input") &&
    target.closest(`${FORM_BOX}, .memory-editor, .queue-form, .watch-say, .watch-form, .fd-form, .modal-overlay .compact-modal`)?.querySelector(".btn.primary:not(:disabled)");
  function closeSettingsForm(target) {
    const main = $("#settings-main");
    if (!main || !target?.closest?.("#settings-main") || !target.closest("input, textarea, select, button, summary")) return false;
    const picker = target.closest(".hook-picker")?.parentElement.querySelector('[data-action][aria-expanded="true"]');
    if (picker) { // a list of tools goes back into its button
      picker.click();
      return true;
    }
    // Only the form the key was pressed in: the ones beside it are not what the user is leaving.
    const cancel = [...main.querySelectorAll(FORM_CANCEL)].find((one) => one.closest(FORM_BOX)?.contains(target) && !one.closest("[hidden]") && one.checkVisibility());
    if (cancel) {
      leaveForm(cancel, target);
      return true;
    }
    for (let node = target.parentElement; node && node !== main; node = node.parentElement) {
      if (node.matches("details[open]")) {
        node.open = false;
        node.querySelector(":scope > summary")?.focus();
        return true;
      }
    }
    return false;
  }
  async function leaveForm(cancel, from) {
    captureSettings();
    if (!FORM_TYPED[cancel.dataset.action]() || await ask({ title: t("settingsUnsavedTitle"), text: t("textUnsavedText"), yes: t("discardChanges") })) cancel.click();
    else from.focus({ preventScroll: true });
  }
  /* The interface's language changed: what was drawn with the old one's words is drawn again (an
     open question card, the side panel's tabs, the chat beside, its field), not only the static
     labels. */
  let shownLanguage = null; // the language of the last drawing of the static labels (translateStatic)
  function relabel() {
    const language = state.settings.language;
    if (shownLanguage === null || language === shownLanguage) return;
    const question = $("#question");
    if (question) question.dataset.id = "";
    const foot = $("#split-pane .split-foot");
    if (foot) foot.innerHTML = "";
    renderSidebar();
    renderAgentTray();
    renderConversation();
    renderQuestion();
    split.render();
    if (state.details) refreshDetails();
  }
  /* The links under the chats fold like a shade. Dragged down by the bar on the line above them,
     or when the sidebar is too short for them all, they go one by one from the top into a Menu
     button that lists them; Settings goes last. The Menu row takes a row itself, so the first fold
     hides two. How many rows the user gave up is kept (sidebar_menu_fold); a short window may
     fold more for as long as it stays short. */
  const sidebarMenu = (() => {
    const box = $(".sidebar-bottom"), more = $("#sidebar-more"), grip = $("#sidebar-grip");
    const links = () => [...box.querySelectorAll(".sidebar-link")].filter((link) => link !== more && !link.hidden);
    let folded = [], asked = null;
    const wanted = () => Math.max(1, links().length - (Number(state.settings.sidebar_menu_fold) || 0));
    const shown = () => links().length - folded.length + (folded.length ? 1 : 0);
    function draw(rows) {
      const all = links();
      const hide = rows >= all.length ? 0 : all.length - Math.max(0, rows - 1);
      folded = all.slice(0, hide);
      all.forEach((link, index) => link.classList.toggle("folded", index < hide));
      more.hidden = !hide;
      more.querySelector(".sidebar-more-count").textContent = hide ? String(hide) : "";
      grip.setAttribute("aria-valuemin", "1");
      grip.setAttribute("aria-valuemax", String(all.length));
      grip.setAttribute("aria-valuenow", String(shown()));
    }
    function fit() {
      const side = box.closest(".sidebar");
      let rows = asked ?? wanted();
      draw(rows);
      while (rows > 1 && side.scrollHeight > side.clientHeight + 1) draw(--rows);
    }
    async function keep() {
      const fold = links().length - shown();
      if (fold === (Number(state.settings.sidebar_menu_fold) || 0)) return;
      state.settings = await rpc("save_settings", { sidebar_menu_fold: fold });
    }
    function open(button) {
      popover(button, folded.map((link) => {
        const scope = link.dataset.scope ? ` data-scope="${escape(link.dataset.scope)}"` : "";
        const key = link.querySelector("kbd");
        return `<button class="menu-item folded-link" data-action="${escape(link.dataset.action)}"${scope}>` +
          `${icon(link.querySelector("[data-icon]")?.dataset.icon || "more")}<span>${escape(link.querySelector("[data-i18n]")?.textContent || link.title)}</span>` +
          `${key ? `<kbd>${escape(key.textContent)}</kbd>` : ""}</button>`;
      }).join(""));
    }
    function step(rows) {
      asked = Math.max(1, Math.min(links().length, rows));
      fit();
      asked = null;
      keep().catch((error) => toast(error.message, true));
    }
    grip.addEventListener("pointerdown", (event) => {
      if (event.button !== 0) return;
      event.preventDefault();
      closePopover();
      const start = event.clientY, from = shown();
      const row = (more.hidden ? links()[0] : more)?.offsetHeight || 38;
      grip.setPointerCapture(event.pointerId);
      grip.classList.add("dragging");
      const move = (e) => {
        const rows = Math.max(1, Math.min(links().length, from - Math.round(UiZoom.page(e.clientY - start) / row)));
        if (rows !== asked) { asked = rows; fit(); }
      };
      const stop = () => {
        grip.removeEventListener("pointermove", move);
        grip.removeEventListener("pointerup", stop);
        grip.removeEventListener("pointercancel", stop);
        grip.classList.remove("dragging");
        if (asked !== null) step(asked);
      };
      grip.addEventListener("pointermove", move);
      grip.addEventListener("pointerup", stop);
      grip.addEventListener("pointercancel", stop);
    });
    grip.addEventListener("dblclick", () => step(shown() < links().length ? links().length : 1));
    grip.addEventListener("keydown", (event) => {
      const rows = { ArrowDown: shown() - 1, ArrowUp: shown() + 1, Home: links().length, End: 1 }[event.key];
      if (rows === undefined) return;
      event.preventDefault();
      step(rows);
    });
    new ResizeObserver(() => fit()).observe(box.closest(".sidebar"));
    // Links that Settings switches on or off (tasks, the library) change what there is to fold.
    new MutationObserver((records) => { if (records.some((record) => record.target !== more)) fit(); })
      .observe(box, { attributes: true, attributeFilter: ["hidden"], subtree: true });
    return { fit, open };
  })();

  function translateStatic() {
    shownLanguage = state.settings.language;
    $$("[data-i18n]").forEach(element => {
      const text = t(element.dataset.i18n);
      if (element.dataset.i18n === "welcomeDescription")
        element.innerHTML = DOMPurify.sanitize(text, { ALLOWED_TAGS: ["br", "strong", "em"], ALLOWED_ATTR: [] });
      else element.textContent = text;
    });
    $$("[data-i18n-title]").forEach((element) => { element.title = t(element.dataset.i18nTitle); });
    $$("[data-i18n-label]").forEach((element) => element.setAttribute("aria-label", t(element.dataset.i18nLabel)));
    InlineSelect.fallbackLabel = t("selectOptions");
    controls.updateShortcutLabels();
    // The sidebar's links to what may be switched off in Settings.
    tasksPage.link();
    shownPage.link();
    projectLibrary.link();
    watchersPage.link();
    studyPage.link();
    sidebarMenu.fit();
    $("#prompt").placeholder = t(
      isRunning() ? "steerPlaceholder" : "placeholder",
    );
    renderHome();
    renderSidebar();
    renderComposer();
    renderProject();
  }

  const dateFormats = new Map();
  function dateLabel(value) {
    const date = new Date(value),
      today = new Date();
    const yesterday = new Date(today);
    yesterday.setDate(today.getDate() - 1);
    if (date.toDateString() === today.toDateString()) return t("today");
    if (date.toDateString() === yesterday.toDateString()) return t("yesterday");
    const language = state.settings.language || "en", key = language + yearKey(date);
    if (!dateFormats.has(key))
      dateFormats.set(key, new Intl.DateTimeFormat(language, { day: "numeric", month: "short", ...yearOf(date) }));
    return dateFormats.get(key).format(date);
  }
  /* A date of another year says its year. */
  const yearKey = (date) => (date.getFullYear() === new Date().getFullYear() ? "" : ":y");
  const yearOf = (date) => (yearKey(date) ? { year: "numeric" } : {});

  /* "14:32" beside a message (with the day when it is not today); an answer adds how long it
     took. Settings -> Appearance can hide it; older chats have no times. */
  const timeFormats = new Map();
  function messageTime(message, answer = false) {
    const parts = [];
    const date = message?.at ? new Date(message.at) : null;
    if (state.settings.show_message_time !== false && date && !Number.isNaN(date.getTime())) {
      const language = state.settings.language || "en";
      const today = date.toDateString() === new Date().toDateString();
      const key = language + (today ? ":t" : ":d" + yearKey(date));
      if (!timeFormats.has(key))
        timeFormats.set(key, new Intl.DateTimeFormat(language, today ? { hour: "2-digit", minute: "2-digit" }
          : { day: "numeric", month: "short", ...yearOf(date), hour: "2-digit", minute: "2-digit" }));
      const shown = Way.time(timeFormats.get(key).format(date)), ended = answer ? endTime(message) : "";
      // From when to when an answer was written, within a minute only once.
      parts.push(ended && ended !== clock(date, false) ? Way.along(shown, ended) : shown);
      if (answer && message.elapsed) parts.push(duration(message.elapsed));
    }
    // What the turn read (its last request to the model) and wrote, in tokens (Settings -> Appearance).
    const usage = answer && message?.usage;
    if (usage && state.settings.show_message_tokens !== false && (usage.read || usage.written))
      parts.push(t("tokensUsage").replace("{read}", (usage.exact ? "" : "≈") + shortNumber(usage.read))
        .replace("{written}", shortNumber(usage.written)));
    // What the answer cost on OpenRouter (worked out from its tokens for one from before prices were kept).
    const cost = usage && state.settings.show_message_tokens !== false ? costs.answerCost(message) : null;
    if (cost) parts.push(cost.exact && cost.usd === 0 ? t("costFree") : Way.ltr((cost.exact ? "" : "≈") + costs.money(cost.usd)));
    return Way.dots(...parts);
  }
  const clocks = new Map();
  /* "14:02", or with its seconds; another day's time says the day too when asked for (a title). */
  function clock(date, seconds, dated = false) {
    const language = state.settings.language || "en";
    const day = dated && date.toDateString() !== new Date().toDateString();
    const key = [language, seconds, day && "d" + yearKey(date)].join(":");
    if (!clocks.has(key))
      clocks.set(key, new Intl.DateTimeFormat(language, { hour: "2-digit", minute: "2-digit", ...(seconds ? { second: "2-digit" } : {}),
        ...(day ? { day: "numeric", month: "short", ...yearOf(date) } : {}) }));
    return Way.time(clocks.get(key).format(date));
  }
  /* When an answer's last words were written (Settings -> Appearance -> Message times). */
  function endTime(message) {
    const date = message?.ended ? new Date(message.ended) : null;
    return !date || Number.isNaN(date.getTime()) || state.settings.show_message_time === false ? "" : clock(date, false);
  }
  /* A tool call's times for its row; started and ended are seconds since 1970 (ended 0: it runs). */
  function callTime(started, ended) {
    if (!started || state.settings.show_message_time === false) return null;
    const from = new Date(started * 1000), to = ended ? new Date(ended * 1000) : null;
    const took = to ? shortDuration(ended - started) : "";
    return { from: clock(from, true), to: to ? clock(to, true) : "", took,
      title: t(to ? "callTimes" : "callTimeRunning").replace("{from}", clock(from, true, true))
        .replace("{to}", to ? clock(to, true, true) : "").replace("{took}", took) };
  }
  const shortDuration = (seconds) => seconds < 9.95
    ? `${new Intl.NumberFormat(state.settings.language || "en", { maximumFractionDigits: 1 }).format(Math.max(0.1, seconds))} ${t("seconds")}`
    : duration(seconds);
  /* How long the calls that run now have taken so far, each second. */
  function tickCalls(root) {
    for (const node of root.querySelectorAll("[data-since]"))
      node.textContent = " · " + duration(Math.max(0, Date.now() / 1000 - Number(node.dataset.since)));
  }
  // Live lists, kept by the browser: nothing is looked for in a long chat while nothing runs.
  const counting = document.getElementsByClassName("since"), atWork = document.getElementsByClassName("subagent-live");
  setInterval(() => { if (counting.length) tickCalls(document); }, 1000);

  /* How much of the turn's prompts the server took from its cache and how much it read anew
     (Settings -> Appearance). A call that lost what the server held before is marked, with what
     probably made it: another model, other tools, a changed system prompt or history. */
  function cacheChip(message) {
    const cache = message?.usage?.cache;
    if (!cache || state.settings.show_cache_stats === false) return "";
    const warn = (cache.lost || 0) >= (Number(state.settings.cache_warn_tokens) || 8000);
    const cause = t("cacheCause_" + (cache.cause || "evicted"));
    // Of an answer from 0.14.0 or earlier the whole is in its requests.
    const all = cache.cached_all ?? (cache.rows?.length ? cache.rows.reduce((sum, row) => sum + (Number(row.cached) || 0), 0) : cache.cached);
    const lines = [t("cacheTitle").replace("{all}", formatNumber(all)).replace("{total}", formatNumber(cache.fresh)).replace("{calls}", cache.calls)
      .replace("{cached}", formatNumber(cache.cached)).replace("{fresh}", formatNumber(cache.fresh_first))];
    const claudeStats = (format) => t("claudeCacheUsage").replace("{read}", format(cache.cache_read)).replace("{write}", format(cache.cache_write));
    if (cache.cache_write != null) lines.push(claudeStats(formatNumber));
    if (cache.lost) lines.push(t("cacheLostTitle").replace("{lost}", formatNumber(cache.lost)).replace("{cause}", cause));
    // Settings -> Provider: the chat's cache, saved while another agent had the slot, loaded back.
    const restored = (cache.rows || []).reduce((sum, row) => sum + (Number(row.restored) || 0), 0);
    if (restored) lines.push(t("cacheRestoredTitle").replace("{count}", formatNumber(restored)));
    return `<small class="cache-chip${warn ? " warn" : ""}" title="${escape(lines.join("\n"))}">` +
      escape(cache.cache_write != null ? claudeStats(shortNumber)
        : t("cacheShort").replace("{cached}", shortNumber(all)).replace("{fresh}", shortNumber(cache.fresh))) +
      (warn ? `<b>${escape(t("cacheLost").replace("{lost}", shortNumber(cache.lost)).replace("{cause}", cause))}</b>` : "") + `</small>`;
  }
  /* An answer written again keeps the earlier ones (Settings -> Appearance): ‹ 2/3 › pages through
     them on the last answer, and the chat goes on from the one shown. */
  function variantSwitch(message, context) {
    const variants = message.variants || [];
    if (!variants.length || state.settings.answer_variants === false) return "";
    const total = variants.length + 1, current = Math.min(total - 1, message.variant_index ?? variants.length);
    const live = context.continuation === message.id && context.editable;
    const button = (to, label, ic) =>
      `<button class="variant-step" data-action="variant" data-id="${escape(message.id)}" data-to="${to}" ${live && to >= 0 && to < total ? "" : "disabled"} title="${escape(t(label))}" aria-label="${escape(t(label))}">${icon(ic)}</button>`;
    return `<span class="variant-switch" title="${escape(t(live ? "variantsHelp" : "variantsOld"))}">${button(current - 1, "variantPrevious", "arrow-left")}` +
      `<span>${current + 1}/${total}</span>${button(current + 1, "variantNext", "arrow-right")}</span>`;
  }
  /* An agent's answer that came without one tool call says so: the turn changed no file and ran
     no command, whatever the answer tells (a model can report work it never did). */
  function toolsChip(message) {
    if (message?.usage?.tools !== 0) return "";
    return `<small class="tools-chip" title="${escape(t("noToolsHelp"))}">${escape(t("noTools"))}</small>`;
  }
  /* The company that served the answer on OpenRouter and the precision it runs the model at ("FP8"). */
  function providerChip(message) {
    const usage = message?.usage;
    if (!usage?.provider || state.settings.show_message_tokens === false) return "";
    const precision = String(usage.quantization || "").toUpperCase();
    const cost = costs.answerCost(message);
    const lines = [t("providerChipTitle").replace("{provider}", usage.provider)];
    // OpenRouter gave a request to another company than the one before it: the chat's cache stayed there.
    const switches = usage.switches || [];
    const names = switches.length ? [switches[0].from, ...switches.map((row) => row.to)] : [];
    for (const row of switches) lines.push(`${Way.along(row.from, row.to)}${row.status ? ` (${row.status})` : ""}: ` + t("providerSwitchLost").replace("{tokens}", formatNumber(row.lost)));
    if (switches.length) lines.push(t("providerSwitchHint"));
    if (precision) lines.push(t("precisionTitle").replace("{precision}", precision));
    if (cost && !cost.exact) lines.push(t("costEstimatedTitle"));
    const served = names.length > 3 ? Way.along(names[0], "…", names.at(-1)) : names.length ? Way.along(...names) : usage.provider;
    return `<small class="provider-chip${switches.length ? " switched" : ""}" title="${escape(lines.join("\n"))}">${escape(Way.dots(served, precision))}</small>`;
  }
  function answerExtras(message, context) {
    return toolsChip(message) + providerChip(message) + cacheChip(message) + (context?.variants ? variantSwitch(message, context) : "");
  }
  function shortNumber(value) {
    const number = Number(value) || 0;
    if (number >= 1e6) return formatNumber(Math.round(number / 1e5) / 10) + "M";
    if (number >= 1000) return formatNumber(Math.round(number / 100) / 10) + "K";
    return formatNumber(number);
  }

  /* The user's icons changed: every icon on the page is drawn again, and the tab's icon too. */
  function iconsChanged() {
    Icons.setCustom(state.settings.custom_icons, state.settings.app_logo);
    Icons.hydrate();
    const favicon = document.querySelector('link[rel="icon"]');
    if (favicon) favicon.href = "favicon.png?v=" + Icons.version();
    if (state.sessions) renderSidebar();
    if (state.current) renderConversation();
  }

  function renderSidebar() {
    $("#session-heading").textContent = t(state.archive ? "archivedSessions" : "workspaces");
    $("#archive-toggle").classList.toggle("selected", state.archive);
    // Chats that left the list (deleted elsewhere) cannot stay chosen.
    const known = new Set(state.sessions.map((session) => session.id));
    for (const id of [...state.selected]) if (!known.has(id)) state.selected.delete(id);
    sidebar.render($("#sessions"));
    renderBulkBar();
    const count = sidebar.waiting().length;
    document.title = (count ? `(${count}) ` : "") + "Workroom Agent"; // the taskbar shows it
    waitingElsewhere();
  }
  /* On the card of the open chat: how many more wait, and the way to the next. */
  function waitingElsewhere() {
    const others = sidebar.waiting().filter((session) => session.id !== state.current?.id).length, key = controls.keyOf("next-waiting");
    for (const header of $$("#question:not(.hidden) .question-header, #server-card:not(.hidden) .question-header")) {
      let button = header.querySelector(".waiting-also");
      if (!others) {
        button?.remove();
        continue;
      }
      if (!button) header.insertAdjacentHTML("beforeend", `<button class="waiting-also" data-action="next-waiting"></button>`);
      button ||= header.querySelector(".waiting-also");
      setMarkup(button, `${escape(filled(key ? "waitAlso" : "waitMore", { count: formatNumber(others), key }))}${icon("arrow-right")}`);
    }
  }
  /* The next chat that waits for the user, after the one that is open; in the order they wait in. */
  let onTheWay = ""; // the chat the last press has not opened yet: the next press goes on from it
  async function nextWaiting() {
    const ids = sidebar.waiting().map((session) => session.id), at = ids.indexOf(onTheWay || state.current?.id);
    const next = ids[(at + 1) % (ids.length || 1)];
    if (!next) return toast(t("waitNobody"));
    if (next !== state.current?.id) {
      onTheWay = next;
      await selectSession(next).finally(() => { if (onTheWay === next) onTheWay = ""; });
    }
    if (state.current?.id === next) $("#conversation-scroll").scrollTop = $("#conversation-scroll").scrollHeight;
  }

  /* Several chats chosen at once: what can be done to all of them. */
  function renderBulkBar() {
    const bar = $("#bulk-bar");
    const count = state.selected.size;
    bar.classList.toggle("hidden", !count);
    if (!count) return void setMarkup(bar, "");
    const chosen = state.sessions.filter((session) => state.selected.has(session.id));
    const archived = chosen.length && chosen.every((session) => session.archived);
    const pinned = chosen.length && chosen.every((session) => session.pinned);
    const action = (name, ic, label, extra = "") =>
      `<button class="icon-button small" data-action="${name}" ${extra} title="${escape(t(label))}" aria-label="${escape(t(label))}">${icon(ic)}</button>`;
    // The number and its words apart: a narrow sidebar shows the number alone (the words in its tooltip).
    const chosenText = plural("chatsChosen", count), number = formatNumber(count);
    setMarkup(bar, `<span class="bulk-count" title="${escape(chosenText)}"><b>${escape(number)}</b><span class="bulk-words">${escape(chosenText.slice(number.length))}</span></span>` +
      action("bulk-action", "archive", archived ? "unarchive" : "archive", `data-bulk="${archived ? "unarchive" : "archive"}"`) +
      action("bulk-action", "pin", pinned ? "unpin" : "pin", `data-bulk="${pinned ? "unpin" : "pin"}"`) +
      ((state.settings.workspaces || []).length ? action("bulk-move", "folder", "moveToWorkspace") : "") +
      action("bulk-trash", "trash", "bulkTrash") +
      `<span class="bulk-gap"></span>` + action("bulk-all", "check", "bulkSelectAll") + action("bulk-clear", "close", "bulkClear"));
  }

  /* Ctrl+click adds or removes one chat, Shift+click a run of them up to the one chosen last. */
  function chooseSession(id, range) {
    if (range && state.selectAnchor) {
      const order = sidebar.visibleOrder();
      const from = order.indexOf(state.selectAnchor), to = order.indexOf(id);
      if (from >= 0 && to >= 0) {
        for (const row of order.slice(Math.min(from, to), Math.max(from, to) + 1)) state.selected.add(row);
        renderSidebar();
        return;
      }
    }
    if (!state.selected.delete(id)) state.selected.add(id);
    state.selectAnchor = id;
    renderSidebar();
  }

  /* The list of chats as the app has it now, and what of it the open chat shows of itself. */
  function sessionsCame(sessions) {
    state.sessions = sessions;
    if (state.current) Object.assign(state.current, sessions.find((row) => row.id === state.current.id));
    renderSidebar();
    renderConversation();
  }
  /* Archived chats leave the list: where they are, and the way back while they are still in mind. */
  function tellArchived(ids) {
    if (ids.length) toast(ids.length > 1 ? plural("chatsArchived", ids.length) : t("chatArchived"), false, "archive",
      [{ words: t("noteBack"), run: async () => sessionsCame((await rpc("session_bulk", { ids, action: "unarchive" })).sessions) }]);
  }
  async function bulkAction(action, workspace = "") {
    const ids = [...state.selected], leaving = ids.filter((id) => !state.sessions.find((row) => row.id === id)?.archived);
    const result = await rpc("session_bulk", { ids, action, workspace });
    state.sessions = result.sessions;
    if (state.current && result.done.includes(state.current.id)) {
      if (action === "trash") newSession(false);
      else Object.assign(state.current, state.sessions.find((row) => row.id === state.current.id) || {});
    }
    state.selected = new Set(result.skipped || []);
    renderSidebar();
    renderProject();
    if (action === "archive") {
      renderConversation();
      return tellArchived(leaving);
    }
    toast(result.skipped?.length ? t("bulkSkipped").replace("{count}", result.skipped.length)
      : plural("chatsDone", result.done.length));
  }

  const summaryKeys = ["title", "description", "project", "workspace_id", "pinned", "archived", "status", "updated", "created", "source",
    "background_running", "agents_running", "asks", "wants", "unread", "holds", "temporary", "parent_id", "worktree"];
  const same = (one, other) => one === other || !!one && !!other && typeof one === "object" && JSON.stringify(one) === JSON.stringify(other);
  function updateSummary(session) {
    const summary = { id: session.id };
    for (const key of summaryKeys) if (key in session) summary[key] = session[key];
    const index = state.sessions.findIndex((row) => row.id === session.id);
    const previous = state.sessions[index];
    if (index < 0) state.sessions.unshift(summary);
    else state.sessions[index] = { ...previous, ...summary };
    if (!previous || summaryKeys.some((key) => key in summary && !same(previous[key], summary[key]))) renderSidebar();
  }

  function currentWorkspace() {
    const spaces = state.settings.workspaces || [];
    const id = state.current ? state.current.workspace_id : state.settings.active_workspace;
    return spaces.find((space) => space.id === id) || null;
  }

  function renderProject() {
    const project = currentProject(), temporary = !project || state.current?.temporary || isTemporary(project);
    // Without a folder the chat works in one the app makes in Temp.
    const name = temporary ? t("temporaryFolder") : basename(project);
    const space = currentWorkspace();
    $("#header-project").textContent = Way.dots(space?.name, name || t("projectFolder"));
    $("#header-project").parentElement.title = project && temporary ? t("temporaryFolderHelp") : project;
    setMarkup(
      $("#composer-project"),
      `${icon("folder")}<span>${escape(name || t("chooseFolder"))}</span>${icon("chevron-down")}`,
    );
    $("#composer-project").title = temporary ? t("temporaryFolderHelp") : project;
    programChat.follow();
  }

  const permissions = [
    ["default", "askPermission", "shield", "askDesc"],
    ["acceptEdits", "acceptEdits", "edit", "editsDesc"],
    ["plan", "lookOnly", "plan", "lookOnlyDesc"],
    ["bypassPermissions", "bypass", "zap", "bypassDesc"],
  ];

  /* The start screen offers the task prompts marked for it in Settings → Prompts. */
  function renderHome() {
    $("#suggestions").innerHTML = prompts.home()
      .map(
        (row) =>
          `<button class="suggestion" data-action="prompt-insert" data-id="${escape(row.id)}" title="${escape(row.text.slice(0, 400))}"><span class="suggestion-icon">${icon(row.icon || "spark")}</span><strong>${escape(row.name)}</strong><small>${escape(row.description || "")}</small><span class="suggestion-arrow">${icon("arrow-up-right")}</span></button>`,
      )
      .join("");
  }

  /* The last answer's suggestion and choice (sim_gui/services/answer_extras.py): for the newest
     answer only, while nothing runs; the user's next message ends them. */
  function newestAnswer() {
    const last = state.current?.messages?.at(-1);
    return !isRunning() && last?.role === "assistant" && last.complete !== false ? last : null;
  }
  function answerSuggestion() {
    return newestAnswer()?.suggestion || "";
  }
  let dismissedChoice = "";
  function renderChoices() {
    const box = $("#answer-choices");
    if (!box) return;
    const answer = newestAnswer();
    const choices = answer?.choices && !state.current?.question && dismissedChoice !== answer.id ? answer.choices : null;
    box.classList.toggle("hidden", !choices);
    if (!choices) return void setMarkup(box, "");
    setMarkup(box, `<div class="choices-head">${icon("spark")}<span>${escape(choices.question || t("choicesTitle"))}</span>` +
      `<button class="icon-button small" data-action="choices-dismiss" title="${escape(t("choicesDismiss"))}" aria-label="${escape(t("choicesDismiss"))}">${icon("close")}</button></div>` +
      `<div class="choices-buttons">${choices.options.map((option, index) =>
        `<button class="btn" data-action="choice-pick" data-index="${index}">${escape(option)}</button>`).join("")}</div>`);
  }

  /* Whose the model is that the next message goes to, by the locks' own rule (bridge.py model_place):
     true, the user's own; false, a cloud one; undefined, not answered yet, and nothing is claimed. */
  const modelPlaces = new Map(); // what was asked about -> { own, asked }: asked anew once a turn or the settings may have changed it
  function modelIsOwn() {
    const { settings, current } = state;
    const key = JSON.stringify([current?.id, state.model, current?.options?.fallback_profile, settings.ollama_host, connections.current()?.id, settings.locks_servers]);
    if (!modelPlaces.has(key)) modelPlaces.set(key, {});
    const place = modelPlaces.get(key);
    if (!place.asked) {
      place.asked = true;
      rpc("model_place", { id: current?.id, model: state.model, ...(current ? {} : { connection: state.pickedConnection }) }).then((answer) => {
        place.own = answer?.own;
        renderModelPlace();
      }).catch(() => modelPlaces.delete(key));
    }
    return place.own;
  }
  /* A chat goes to its fallback model and back by itself, and the settings name the servers: the last answer stands
     until the new one comes. */
  function askModelPlace() {
    for (const place of modelPlaces.values()) place.asked = false;
    renderModelPlace();
  }
  function renderModelPlace() {
    const model = String(state.model || "").split(/[\\/]/).pop();
    const own = model && !gone ? modelIsOwn() : undefined, told = typeof own === "boolean";
    $("#welcome-model").textContent = model;
    for (const node of $$("[data-model-place]")) {
      node.classList.toggle("hidden", !told);
      node.classList.toggle("cloud", own === false);
      if (!told) continue;
      const away = own && serverCard.away();
      node.classList.toggle("away", !!away);
      node.title = away ? filled("modelSilentHelp", { address: away }) : t(own ? "localModelHelp" : "cloudModelHelp");
      (node.querySelector("[data-model-words]") || node).textContent = t(away ? "modelSilent" : own ? "localModel" : "cloudModel");
    }
  }

  function renderComposer() {
    voice.render();
    help.render();
    const permission =
      permissions.find((row) => row[0] === state.permission) || permissions[0];
    setMarkup(
      $("#permission-button"),
      `${icon(permission[2])}<span>${escape(t(permission[1]))}</span>${icon("chevron-down")}`,
    );
    $("#permission-button").title = t(permission[3]);
    // Planning, deep research and the system prompt: one button, each of them in its menu. Its
    // badge counts what is switched on there: research, a system prompt chosen. A plan switched
    // off is nothing "on": the button's tip says it, the number does not.
    const mode = modeState();
    const changed = Number(mode.agent && mode.researching) + Number(!!mode.role);
    const modeButton = $("#mode-button");
    modeButton.classList.toggle("changed", changed > 0);
    modeButton.title = Way.dots(mode.agent && t(mode.plans ? "planningOn" : "planningOff"),
      mode.agent && mode.researching && t("researchShort"),
      mode.role ? `${t("systemPrompt")}: ${mode.role.name}` : t("noSystemPrompt"));
    setMarkup(modeButton, `${icon("sliders")}<span>${escape(t("modeMenu"))}</span>` +
      (changed ? `<em class="mode-count">${changed}</em>` : "") + icon("chevron-down"));
    setMarkup(
      $("#model-button"),
      `<span>${escape(basename(state.model) || t("model"))}</span>${icon("chevron-down")}`,
    );
    $("#model-button").title = (state.settings.connections || []).length > 1 ? Way.dots(connections.current()?.name, state.model) : state.model;
    renderModelPlace();
    const running = isRunning();
    const hasPrompt = !!$("#prompt").value.trim() || holdsThings();
    const waiting = state.pendingSend || state.undo;
    // Stopping has a button of its own, there for as long as the agent works, whatever is typed: the one beside it only sends.
    const stop = $("#stop-button");
    if (!running && stop === document.activeElement) $("#prompt").focus();
    stop.classList.toggle("hidden", !running);
    stop.title = Way.dots(t("backgroundStop"), controls.keyOf("stop", true));
    stop.setAttribute("aria-label", stop.title);
    const button = $("#send-button");
    button.classList.toggle("pending", !!waiting);
    // The ring empties while the message can be cancelled; the button takes it back.
    setMarkup(button, waiting
      ? `${icon("close")}<svg class="send-countdown" viewBox="0 0 30 30" aria-hidden="true"><rect x="1.5" y="1.5" width="27" height="27" rx="8" pathLength="100" style="animation-duration:${waiting.delay}ms"></rect></svg>`
      : icon("arrow-up"));
    button.disabled = !waiting && (sending.has(draftKey()) || !hasPrompt);
    button.setAttribute("aria-label", t(waiting ? "cancelSend" : "answer"));
    button.title = waiting ? t("cancelSend") : controls.shortcutsOf("send");
    $("#composer").classList.toggle("sending-soon", !!state.pendingSend);
    // The agent's suggestion for the next message (Settings -> Agent): greyed out in the empty
    // box; Tab puts it in.
    const suggestion = !$("#prompt").value ? answerSuggestion() : "";
    const placeholder = suggestion || t(running ? "steerPlaceholder" : "placeholder");
    if ($("#prompt").placeholder !== placeholder) $("#prompt").placeholder = placeholder; // set anew, it is laid out anew
    $("#prompt").classList.toggle("suggested", !!suggestion);
    renderComposerHint(waiting, running, suggestion);
    renderChoices();
    setMarkup(
      $("#attachments"),
      points.chips() + state.attachments
        .map(
          (file, index) =>
            `<span class="attachment-chip" title="${escape(file.path)}">${icon(locksPage.closed(file.path) ? "lock" : "files")} ${escape(basename(file.path))}<button data-action="remove-attachment" data-index="${index}" aria-label="${escape(t("close"))}">×</button></span>`,
        )
        .join("") +
        state.images
          .map(
            (image, index) =>
              `<span class="attachment-chip image-chip" title="${escape(image.name)}"><img src="${escape(image.thumb)}" alt=""><span>${escape(image.name)}</span><button data-action="remove-image" data-index="${index}" aria-label="${escape(t("close"))}">×</button></span>`,
          )
          .join("") +
        state.files
          .map(
            (file, index) =>
              `<span class="attachment-chip dropped-chip" title="${escape(t("droppedFileHelp"))}">${icon("files")} ${escape(file.name)} <small>${escape(fileSize(file.size))}</small><button data-action="remove-file" data-index="${index}" aria-label="${escape(t("close"))}">×</button></span>`,
          )
          .join(""),
    );
    workbench.renderTodo();
    workbench.renderProfileChip();
    renderGoalBar();
    talk.render();
    renderRunStatus();
    renderComposerStats();
    renderQuestion();
  }

  /* What the keys do where the caret is. */
  function renderComposerHint(waiting = state.pendingSend || state.undo, running = isRunning(), suggestion = !$("#prompt").value && answerSuggestion()) {
    const block = codeBlocks.hint($("#prompt")), usual = () => cardHint() || t(running ? "steerHint" : "composerHint").replace(/^Enter/, controls.shortcutsOf("send", false)) +
      (codeBlocks.on() ? " · " + t("codeBlockTyped") : "");
    $("#composer-hint").textContent = waiting
      ? t(state.pendingSend ? "sendPending" : "sentPending").replace("{seconds}", (waiting.delay / 1000).toLocaleString(state.settings.language || "en"))
      : copying.has(draftKey()) ? t("preparingCopy") : block ? t(block === "leave" ? "codeBlockLeave" : "codeBlockHint").replace("{send}", controls.keyName("Ctrl+Enter"))
      : suggestion ? t("suggestionHint") : usual();
  }

  /* How much the open answer has written: when it stops growing while the model should be writing
     (no tool at work), the status line says for how long, so a model writing a huge text is told
     from one that hangs. */
  let streamSeen = { id: "", size: -1, at: 0 };
  function streamSize() {
    const last = state.current?.messages?.at(-1);
    if (!last || last.role !== "assistant") return 0;
    return (last.blocks || []).reduce((sum, block) => sum + String(block.text || "").length + String(block.result || "").length, 0)
      + Number(state.current.stats?.out_tok || 0);
  }
  /* Where the message is until the model's first word, and since when: the engine starts and nothing has been sent, MCP
     servers it does not know yet come up, or the request is made, on its way, at the server (engine/model_gate.py, Waiting). */
  const WAITS = { preparing: "waitPreparing", sending: "waitSending", sent: "waitSent", heard: "waitHeard" };
  function waitNow() {
    const { status, stats = {} } = state.current || {}, wait = stats.model_wait;
    if (status === "starting") {
      const servers = stats.mcp_wait?.until > Date.now() / 1000 ? stats.mcp_wait.names : [];
      const named = servers.length > 3 ? [...servers.slice(0, 2), "+" + formatNumber(servers.length - 2)] : servers;
      return { key: servers.length ? "waitServers" : "waitEngine", names: named.join(", "), at: stats.turn_started };
    }
    return status === "running" && WAITS[wait?.state] && !stats.model_queued ? { key: WAITS[wait.state], at: wait.at } : null;
  }
  function silentText() {
    const id = state.current?.id || "", size = streamSize(), wait = waitNow();
    if (wait) {
      streamSeen = { id, size, at: Date.now() };
      const seconds = Math.floor(Date.now() / 1000 - (wait.at || Infinity));
      return seconds > 0 ? duration(seconds) : "";
    }
    if (streamSeen.id !== id || streamSeen.size !== size) streamSeen = { id, size, at: Date.now() };
    const quiet = Date.now() - streamSeen.at;
    return state.current?.status === "running" && !state.current.stats?.model_queued && !toolRunning() && quiet > 15000
      ? t("subagentSilent").replace("{seconds}", formatNumber(Math.round(quiet / 1000))) : "";
  }
  function renderSilent() {
    const node = $("#run-status").querySelector("[data-run-silent]");
    if (!node) return;
    const text = silentText(), shown = text ? " · " + text : "";
    if (node.hidden !== !text) node.hidden = !text;
    node.classList.toggle("calm", !!waitNow());
    if (node.textContent !== shown) node.textContent = shown;
  }
  setInterval(renderSilent, 1000);
  /* A press whose work takes a moment to show: the button says at once that it was heard, and may be pressed again if nothing has come of it. */
  function heard(button) {
    button.disabled = true;
    setTimeout(() => { button.disabled = false; }, 3000);
  }
  function renderRunStatus() {
    access.listen(state.current);
    const running = isRunning();
    // The turn is over, but its project's check still runs (Settings -> Agent).
    const checking = running ? "" : answerChecks.running();
    $("#run-status").classList.toggle("hidden", !running && !checking);
    if (checking) setMarkup($("#run-status"), checking);
    if (!running) return;
    const status = state.current.status;
    const label = t(waitNow()?.key || (status === "waiting" ? "waiting" : state.current.stats?.model_queued ? "modelQueued" : "running")).replace("{names}", () => waitNow().names);
    const phase = status === "running" && server.metrics && Date.now() - server.at < 5000 ? serverPhase(server.metrics.live) : "";
    const stopThinking = status === "running" && thinkingNow() && Date.now() > thinkingStopAt + 3000
      ? `<button data-action="stop-thinking" title="${escape(t("stopThinkingHelp"))}">${escape(t("stopThinking"))}</button>` : "";
    const anim = status !== "running" ? "" : thinkingNow() ? "thinking" : toolRunning() ? "tool" : "";
    // The tool whose call the model writes, or the one at work; before the model has the request there is neither.
    const tool = status !== "running" || waitNow() ? "" : state.current.activity || (anim === "tool" ? toolRunning().name : "");
    setMarkup($("#run-status"),
      `<span class="spinner"${anim ? ` data-anim="${anim}"` : ""}></span><span>${escape(label)}${tool ? " · " + escape(tool) : ""}${phase ? `<em class="server-phase"> · ${escape(phase)}</em>` : ""}</span>${stopThinking}${status === "running" && commandHeld() ? `<button data-action="tool-background" title="${escape(t("toolBackgroundHelp"))}">${escape(t("toolBackground"))}</button>` : ""}${status === "running" && toolRunning() ? `<button data-action="stop-tool">${escape(t("stopTool"))}</button>` : ""}<em class="run-silent" data-run-silent hidden></em>${status === "starting" ? `<button data-action="withdraw" title="${escape(t("withdrawHelp"))}">${escape(t("withdraw"))}</button>` : ""}`);
    renderSilent();
  }

  /* Whether the turn stands still for a command of the console: the user may send it to the background. */
  function commandHeld() {
    const { name, args = {} } = toolRunning() || {};
    return name === "run_command" && !args.background && !args.run_in_background && !args.wait_for;
  }
  /* The tool of the open answer that works right now. */
  function toolRunning() {
    const last = state.current?.messages?.at(-1);
    return last?.role === "assistant" && !last.complete ? (last.blocks || []).findLast((block) => block.type === "tool" && block.state === "running") : undefined;
  }
  /* The model is reasoning right now: the newest block of the open answer is a thought, or
     the planning step is still running. */
  let thinkingStopAt = 0;
  function thinkingNow() {
    const last = state.current?.messages?.at(-1);
    if (last?.role !== "assistant" || last.complete) return false;
    const block = last.blocks?.at(-1);
    return block?.type === "thinking" || (block?.type === "tool" && block.name === "planning" && block.state === "running");
  }

  /* Strata reports what the model is doing right now; other servers answer nothing and are
     asked again only rarely. */
  const server = { metrics: null, at: 0, busy: false, timer: 0, misses: 0 };
  const serverPhases = { "reading the prompt": "serverReading", reading: "serverReading", thinking: "serverThinking",
    generating: "serverGenerating", answering: "serverGenerating", writing: "serverGenerating" };
  function serverPhase(live) {
    if (!live?.state || live.state === "idle") return "";
    const key = serverPhases[live.phase] || serverPhases[live.state];
    let text = key ? t(key) : live.phase || live.state;
    if (live.prompt_total && live.prompt_read != null) text += ` ${Way.ltr(Math.floor((100 * live.prompt_read) / live.prompt_total) + "%")}`;
    else if (live.tok_s) text += ` · ${formatNumber(live.tok_s)} ${t("tokenSecond")}`;
    return text;
  }
  const activityVisible = () => (state.details && state.tab === "activity" && !state.openFile) || isPinned("activity");
  async function pollServer() {
    clearTimeout(server.timer);
    const wanted = isRunning() || activityVisible();
    if (wanted && !server.busy && !document.hidden) {
      server.busy = true;
      try {
        server.metrics = await rpc("server_metrics", { id: state.current?.id });
        server.at = Date.now();
        server.misses = server.metrics ? 0 : server.misses + 1;
      } catch {
        server.metrics = null;
        server.misses++;
      } finally {
        server.busy = false;
      }
      renderRunStatus();
      for (const node of [...activityTargets]) if (node.isConnected && node.querySelector(".stat-grid")) renderActivity(node);
    }
    server.timer = setTimeout(pollServer, server.misses > 2 ? 15000 : wanted ? 1500 : 4000);
  }

  // One "~" is a sign of its own ("~5 min … ~10 min"); only "~~words~~" is struck through.
  marked.use({ tokenizer: { del: (source) => (source.startsWith("~~") ? false : undefined) } });
  const markdownCache = new Map();
  /* A file path with a space in an image or a link (![shot](C:\Users\me\Agent Sim\shot.png)) is
     not one to Markdown, which then shows the line as it was written: the path goes in <...>, as
     Markdown takes such a path. Code is left as written; so are addresses and a link with a title. */
  const SPACED_TARGET = /(!?\[[^\]\n]*\]\()((?:[^()\n<>]|\([^()\n]*\))*\s(?:[^()\n<>]|\([^()\n]*\))*)\)/g;
  const LOCAL_PATH = /^\s*(?:[A-Za-z]:[\\/]|\\\\|\/|~[\\/]|\.{1,2}[\\/]|file:)/;
  function spacedPaths(source) {
    if (!/\]\([^)\n]*\s/.test(source)) return source;
    return source.split(/(```[\s\S]*?(?:```|$)|~~~[\s\S]*?(?:~~~|$)|`[^`\n]*`)/).map((part, index) =>
      index % 2 ? part : part.replace(SPACED_TARGET, (whole, open, target) =>
        LOCAL_PATH.test(target) && !/\s+(?:"[^"]*"|'[^']*')\s*$/.test(target) ? `${open}<${target.trim()}>)` : whole)).join("");
  }
  function answerMarks(source) {
    if (!/<(?:s|c)/i.test(source)) return source;
    return source.split(/(```[\s\S]*?(?:```|$)|~~~[\s\S]*?(?:~~~|$))/).map((part, index) => index % 2 ? part
      : part.replace(/<suggest>[\s\S]*?(?:<\/suggest>|$)/gi, "").replace(/<choices>[\s\S]*?(?:<\/choices>|$)/gi, "")
        .replace(/<(?:s(?:u(?:g(?:g(?:e(?:st?)?)?)?)?)?|c(?:h(?:o(?:i(?:c(?:es?)?)?)?)?)?)$/i, "")).join("");
  }
  function safeMarkdown(text, transient = false) {
    if (!window.marked || !window.DOMPurify)
      return `<p>${escape(text).replace(/\n/g, "<br>")}</p>`;
    // A scheme block ends its answer with a handoff for the app (<handoff>{json}</handoff>): the
    // chat shows what it passed on, as a quote, not the JSON.
    let source = String(text || "").replace(/<handoff>\s*([\s\S]*?)\s*<\/handoff>/gi, (whole, raw) => {
      try {
        const data = JSON.parse(raw.replace(/^```(?:json)?\s*|\s*```$/g, ""));
        const said = String(data.feedback || data.output || "").trim();
        const mark = data.back_to ? `↩ ${data.back_to}: ` : "↪ ";
        return said ? `\n\n> ${mark}${said.replace(/\n/g, "\n> ")}\n` : "";
      } catch {
        return whole;
      }
    });
    // What the agent adds for the user at the answer's end (a suggestion, a choice): shown in the
    // message box and over it, never in the answer; one still being written is hidden as it comes.
    source = answerMarks(source);
    const links = state.settings.clickable_paths !== false;
    const media = state.settings.media_inline !== false;
    // Which named files are there changes as the app answers: drawn again then.
    const key = (links ? "1" + chatAids.pathsVersion() + ":" : "0") + (media ? "m" : "-") + source;
    const cached = markdownCache.get(key);
    if (cached !== undefined) return cached;
    // An image (![words](path or address)) is media the agent shows: the sanitizer lets no <img>
    // through, so each one leaves a mark that becomes the media module's own element afterwards.
    const images = [];
    const renderer = new marked.Renderer();
    renderer.image = (token) => `\uE000${images.push(token) - 1}\uE001`;
    // A task list's boxes (- [ ] / - [x]): the sanitizer lets no <input> through, so they are signs.
    // Which way each piece is read, by its own words (way.js). A list, a quote or a table is one whole.
    for (const kind of ["list", "blockquote", "table"])
      renderer[kind] = function (token) {
        return marked.Renderer.prototype[kind].call(this, token).replace(/^<\w+/, (tag) => `${tag} dir="${Way.of(token.raw)}"`);
      };
    for (const kind of ["paragraph", "heading", "tablecell"])
      renderer[kind] = function (token) {
        const html = marked.Renderer.prototype[kind].call(this, token);
        return Way.of(token.raw ?? token.text) === "rtl" ? html.replace(/^<\w+/, (tag) => `${tag} dir="rtl"`) : html;
      };
    // The words of a list's line, not the line itself: its bullet stays on the list's side.
    renderer.text = function (token) {
      const html = marked.Renderer.prototype.text.call(this, token);
      return token.tokens && Way.of(token.raw) === "rtl" ? `<span dir="rtl">${html}</span>` : html;
    };
    renderer.checkbox = ({ checked }) => `<span class="task-box${checked ? " done" : ""}">${checked ? "\u2611" : "\u2610"}</span>`;
    // The marks are the app's own: a model that writes these characters itself gets them taken out.
    let html = DOMPurify.sanitize(
      marked.parse(spacedPaths(String(source).replace(/[\uE000\uE001]/g, "")), { gfm: true, breaks: false, renderer }),
      {
        FORBID_TAGS: [
          "img",
          "style",
          "form",
          "input",
          "button",
          "iframe",
          "video",
          "audio",
          "svg",
          "math",
        ],
        FORBID_ATTR: ["style", "id", "name"],
        ALLOW_DATA_ATTR: false,
      },
    );
    // Settings -> Appearance: a file path in inline code (or a relative link) opens the file.
    if (links) html = ChatAids.linkPaths(html, chatAids.known);
    if (images.length) html = placeImages(html, images, media);
    if (html.includes("<table")) html = tablePaths(html);
    html = SecretsPage.names(html, icon, t("secretShow")); // a hidden secret by its name (secrets.js)
    // Finished answers come back on every chat switch; streaming tails never repeat.
    if (!transient) {
      if (markdownCache.size >= 400) markdownCache.delete(markdownCache.keys().next().value);
      markdownCache.set(key, html);
    }
    return html;
  }
  /* In a table the words stay whole, so a long path or address would make its column as wide as
     itself: it may break after its slashes instead (a <wbr>, which a copy of the text leaves out). */
  function tablePaths(html) {
    const box = document.createElement("template");
    box.innerHTML = html;
    for (const cell of box.content.querySelectorAll("td, th")) {
      const walker = document.createTreeWalker(cell, NodeFilter.SHOW_TEXT);
      const texts = [];
      while (walker.nextNode()) texts.push(walker.currentNode);
      for (const node of texts) {
        if (!/\S{20,}/.test(node.data) || !/[/\\]/.test(node.data)) continue;
        const parts = node.data.split(/(?<=[/\\])/);
        const pieces = document.createDocumentFragment();
        parts.forEach((part, index) => {
          pieces.append(part);
          if (index < parts.length - 1) pieces.append(document.createElement("wbr"));
        });
        node.replaceWith(pieces);
      }
    }
    return box.innerHTML;
  }

  /* The marks images left become the media module's elements, and only where a mark stands in the
     text: one that ended up inside an attribute (a link's title or address) is dropped. Replacing
     them in the HTML string could close an attribute and add others of a model's choosing. */
  function placeImages(html, images, media) {
    const box = document.createElement("template");
    box.innerHTML = html;
    const walker = document.createTreeWalker(box.content, NodeFilter.SHOW_TEXT);
    const found = [];
    while (walker.nextNode()) if (/\uE000\d+\uE001/.test(walker.currentNode.nodeValue)) found.push(walker.currentNode);
    for (const node of found) {
      const fragment = document.createDocumentFragment();
      node.nodeValue.split(/\uE000(\d+)\uE001/).forEach((part, index) => {
        if (index % 2 === 0) {
          if (part) fragment.append(part);
          return;
        }
        const image = images[Number(part)];
        if (!image) return;
        const made = document.createElement("template");
        made.innerHTML = media ? chatMedia.placeholder(String(image.href || ""), image.text) : chatMedia.named(String(image.href || ""), image.text);
        fragment.append(made.content);
      });
      node.replaceWith(fragment);
    }
    return box.innerHTML.replace(/[\uE000\uE001]/g, "");
  }

  const chatMedia = ChatMedia.create({ state, rpc, t, escape, icon });
  // What a chat on OpenRouter costs: each answer, the chat, the next request (costs.js). Prices that
  // arrive redraw the answers' lines and the side panel.
  const costs = ChatCosts.create({ state, rpc, onPrices: () => {
    renderConversation();
    if (state.details && state.tab === "activity" && !state.openFile) renderActivity();
  } });

  const numberFormats = new Map();
  function formatNumber(value) {
    const lang = state.settings.language || "en";
    if (!numberFormats.has(lang)) numberFormats.set(lang, new Intl.NumberFormat(lang, { maximumFractionDigits: 1 }));
    return numberFormats.get(lang).format(value);
  }

  function showSession(session) {
    if (!session) return; // the user thought better of it (engineRpc)
    updateSummary(session);
    if (state.current?.id !== session.id) return; // another chat was opened while this one was asked for
    state.current = session;
    renderConversation();
  }
  const controls = DesktopControls.create({
    codeField: (area) => codeBlocks.attach(area),
    ask, engineRpc, afterPress: (work) => afterPress(work), stopsWith: (ids) => shownPage.stopsWith(ids),
    state, rpc, t, escape, icon, plural, fileSize, closeModal, renderSettings, captureSettings, newSession, showSession, toast,
    saveDraft, selectSession, renderSidebar, renderProject, basename, folderName, dateLabel, setPrompt, popover, closePopover, formatNumber,
    refreshDetails, updateSummary, toggle: (...of) => toggle(...of), transcript: () => transcript, projectArgs: () => projectArgs(), reword: (message) => layers.editButton(message), ownKey: (press) => ownKeys.ownerOf(press), ownKeyFor: (command) => ownKeys.keysOf("command:" + command),
  });

  function contextUsage() {
    const stats = state.current?.stats;
    const limit = Number(stats?.ctx_limit || state.settings.model_context_tokens || 0);
    const used = Number(stats?.context_used ?? stats?.in_tok ?? 0);
    // exact: counted by the model server; otherwise the engine's estimate.
    return { limit, used, exact: !!stats?.context_exact, percent: limit ? Math.min(100, Math.round(100 * used / limit)) : 0 };
  }

  function renderComposerStats() {
    const stats = state.current?.stats;
    const { limit, used, percent, exact } = contextUsage();
    const target = $("#context-meter");
    if (!state.current) {
      target._indicator = null;
      setMarkup(target, `${icon("shield")}<span>${escape(t("yourWorkspace"))}</span>`);
    } else {
      // Keep one element so a click during streaming is not lost to a rebuilt button.
      if (!target._indicator) {
        setMarkup(target, `<button data-action="show-activity" class="context-indicator"><span class="context-ring"></span><span class="context-text"></span> <span class="context-speed"></span></button>`);
        target._indicator = target.firstElementChild;
      }
      const label = `${t("contextUsed")} · ${percent}% · ${t(exact ? "contextFromServer" : "contextEstimated")}`;
      const indicator = target._indicator;
      if (indicator.title !== label) {
        indicator.title = label;
        indicator.firstElementChild.style.setProperty("--fill", percent + "%");
        indicator.classList.toggle("warn", percent >= 80);
      }
      const text = Way.ltr((exact || !used ? "" : "≈") + formatNumber(used) + " / " + formatNumber(limit));
      // No figure when there is none (nothing written yet, or an answer too short to time): not "0".
      const speed = stats?.tps ? `${Way.ltr((stats.tps_estimated ? "≈" : "") + formatNumber(stats.tps))} ${t("tokenSecond")}` : "";
      if (indicator.children[1].textContent !== text) indicator.children[1].textContent = text;
      if (indicator.children[2].textContent !== speed) indicator.children[2].textContent = speed;
      indicator.setAttribute("aria-label", `${text} ${speed}`.trim() + ". " + label);  // what is read on it, and what it means
    }
    renderPause();
    renderBackgroundChip();
    const line = $("#ext-composer");
    if (line) extensionBlocks.mount(line, "composer", { server: () => server.metrics });
  }

  /* Background commands: a chip under the composer and a dialog with output and Stop. */
  const backgroundOpen = new Set();
  let backgroundTimer = 0;
  function backgroundTasks() {
    return state.current?.background_tasks || [];
  }
  function renderBackgroundChip() {
    const chip = $("#background-chip");
    if (!chip) return;
    const tasks = backgroundTasks();
    const running = tasks.filter((task) => task.status === "running").length;
    chip.classList.toggle("hidden", !tasks.length);
    chip.classList.toggle("running", running > 0);
    const text = running ? t("backgroundRunning").replace("{count}", running) : t("backgroundFinishedChip").replace("{count}", tasks.length);
    const markup = `${icon("terminal")}<span>${escape(text)}</span>`;
    if (chip._markup !== markup) {
      chip._markup = markup;
      chip.innerHTML = markup;
      chip.title = t("backgroundTasks");
    }
    // The open dialog follows status changes; its own timer refreshes the output.
    const signature = (state.current?.id || "") + tasks.map((task) => task.id + task.status).join();
    if (signature !== chip._signature) {
      chip._signature = signature;
      if ($("#background-body")) renderBackgroundDialog();
    }
  }
  function backgroundDialog() {
    closePopover();
    $("#modal-root").innerHTML = `<div class="modal-overlay"><section class="modal compact-modal wide-modal background-modal" role="dialog" aria-modal="true"><header class="modal-header"><h2>${escape(t("backgroundTasks"))}</h2><button class="icon-button" data-action="close-modal" aria-label="${escape(t("close"))}">${icon("close")}</button></header><div class="compact-modal-body" id="background-body"></div></section></div>`;
    renderBackgroundDialog();
  }
  function renderBackgroundDialog() {
    const body = $("#background-body");
    if (!body) return;
    clearTimeout(backgroundTimer);
    const tasks = [...backgroundTasks()].reverse();
    const now = Date.now() / 1000;
    const rows = tasks.map((task) => {
      const running = task.status === "running";
      const spent = Math.max(0, (task.ended || (running ? now : task.started)) - (task.started || now));
      const facts = [t("backgroundStatus_" + task.status) || task.status, duration(spent)];
      if (!running && task.exit_code !== null && task.exit_code !== undefined) facts.push(`${t("backgroundExitCode")} ${task.exit_code}`);
      const open = backgroundOpen.has(task.id);
      // What the agent said the command is for, above the command itself.
      const what = task.description
        ? `<span class="background-what"><strong>${escape(task.description)}</strong><code title="${escape(task.label)}">${escape(task.label || task.id)}</code></span>`
        : `<code title="${escape(task.label)}">${escape(task.label || task.id)}</code>`;
      return `<div class="background-row ${escape(task.status)}" data-task="${escape(task.id)}"><div class="background-head"><span class="background-dot"></span>${what}<small>${escape(facts.join(" · "))}</small>` +
        `<button class="btn small" data-action="background-output" data-task="${escape(task.id)}">${escape(t(open ? "backgroundHideOutput" : "backgroundOutput"))}</button>` +
        (running ? `<button class="btn small danger" data-action="background-stop" data-task="${escape(task.id)}">${icon("stop")}${escape(t("backgroundStop"))}</button>` : "") +
        `</div>${open ? `<pre class="background-output" data-output="${escape(task.id)}">${escape(body.querySelector(`[data-output="${CSS.escape(task.id)}"]`)?.textContent || "…")}</pre>` : ""}</div>`;
    }).join("");
    const keep = [...body.querySelectorAll(".background-output")].map((node) => [node.dataset.output, node.scrollTop, node.scrollHeight - node.scrollTop - node.clientHeight < 8]);
    body.innerHTML = `<p class="settings-description">${escape(t("backgroundHelp"))}</p>` + (rows || `<div class="sidebar-empty">${escape(t("backgroundEmpty"))}</div>`);
    for (const [id, top, bottom] of keep) {
      const node = body.querySelector(`[data-output="${CSS.escape(id)}"]`);
      if (node) node.scrollTop = bottom ? node.scrollHeight : top;
    }
    refreshBackgroundOutput();
    if (tasks.some((task) => task.status === "running")) backgroundTimer = setTimeout(renderBackgroundDialog, 2000);
  }
  async function refreshBackgroundOutput() {
    for (const id of backgroundOpen) {
      const node = document.querySelector(`[data-output="${CSS.escape(id)}"]`);
      if (!node || !state.current) continue;
      try {
        const output = await rpc("background_output", { id: state.current.id, task_id: id });
        const text = output.missing ? t("backgroundOutputMissing") : output.text || t("backgroundNoOutput");
        const live = document.querySelector(`[data-output="${CSS.escape(id)}"]`);
        if (!live || live.textContent === text) continue;
        const bottom = live.scrollHeight - live.scrollTop - live.clientHeight < 8 || live.textContent === "…";
        live.textContent = text;
        if (bottom) live.scrollTop = live.scrollHeight;
      } catch (_error) {
        backgroundOpen.delete(id);
      }
    }
  }

  /* An unanswered question is dropped after the time set in Settings -> Agent; this shows how long is left. */
  let deadlineTimer = 0;
  function renderDeadline() {
    clearTimeout(deadlineTimer);
    const node = $("#question .question-deadline span");
    const deadline = state.current?.question?.deadline;
    if (!node || !deadline) return;
    const left = Math.max(0, Math.round(deadline - Date.now() / 1000));
    const time = `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}`;
    node.textContent = t("questionDeadline").replace("{time}", time);
    if (left > 0) deadlineTimer = setTimeout(renderDeadline, 1000);
  }

  /* A running countdown needs its own tick: the model sends nothing during a wait. */
  function renderPause() {
    const wait = state.current?.pause;
    clearTimeout(pauseTimer);
    if (!isRunning() || !wait) return;
    const left = Math.max(0, Math.ceil(wait.until - Date.now() / 1000));
    setMarkup($("#run-status"),
      `<span class="pause-clock">${icon("clock")}${escape(t("paused"))} · ${left} ${escape(t("seconds"))}${wait.reason ? " · " + escape(wait.reason) : ""}</span><button data-action="end-wait">${escape(t("stopWait"))}</button>`);
    pauseTimer = setTimeout(renderPause, 500);
  }

  const transcript = Transcript.create({
    code: (text) => codeBlocks.sent(text),
    icon,
    escape,
    t,
    markdown: safeMarkdown,
    rpc,
    plural,
    duration,
    time: messageTime,
    number: formatNumber,
    moment: (seconds) => clock(new Date(seconds * 1000), false, true),
    endTime,
    callTime,
    tick: tickCalls,
    labelExtra: answerExtras,
    timeKey: () => [state.settings.show_message_time !== false, state.settings.show_message_tokens !== false, state.settings.language,
      Icons.version(), state.settings.show_cache_stats !== false, state.settings.cache_warn_tokens,
      state.settings.answer_variants !== false, state.settings.clickable_paths !== false, !!state.settings.anim_tool, !!state.settings.turn_facts, memoryPage.line.on(),
      chatMedia.key(), state.current?.status, costs.version(), chatAids.pathsVersion(), layersVersion()].join(),
    markdownKey: () => (state.settings.clickable_paths !== false ? "paths" + chatAids.pathsVersion() : "") + chatMedia.key(),
    // The pictures and clips of a piece of an answer that was just drawn.
    media: (root, chat) => chatMedia.enhance(root, chat),
    // A project's check at the end of an answer (Settings -> Agent).
    check: (block) => AnswerChecks.block(block, { t, escape, icon, duration }),
    // What a turn really did, under its answer (Settings -> Agent).
    facts: { on: () => !!state.settings.turn_facts, draw: (...args) => turnFacts.draw(...args) },
    // The request an answer ends, with its eye (layers.js).
    layers: { card: (...args) => layers.card(...args), label: (message) => layers.label(message) },
    // The marks on a page in a message, and the places before and after the turn (points.js).
    points: { inMessage: (message) => points.inMessage(message), after: (message) => points.after(message) },
    // The notes an answer drew on.
    memory: { on: () => memoryPage.line.on(), draw: (...args) => memoryPage.line.draw(...args) },
    // What a stronger model advised (Settings -> Other models).
    advice: (...args) => help.advice(...args),
    // What the agents of two chats wrote to each other (talk.js).
    talk: { card: (...args) => talk.card(...args), message: (...args) => talk.message(...args) },
    // What a security program did not let through (Settings -> Bug bounty).
    refusals: (block, chat) => programChat.notice(block, chat),
    // The library's passages an answer cites: marks in its text, and the passages under it.
    cite: (root, message) => ProjectLibrary.cite(root, message, t),
    sources: (message) => ProjectLibrary.footer(message, { t, escape }),
    watchers: (message) => watchersPage.cards(message),
    defer: () => { renderDeferred = true; },
    error: (exc) => toast(exc.message || String(exc), true),
    // A button in the agent's visual (sendPrompt): the text goes into the message box, after what
    // is typed there already; the user sends it.
    fillPrompt: (text) => {
      const typed = $("#prompt").value.replace(/\s+$/, "");
      setPrompt(typed ? `${typed}\n\n${text}` : text);
      saveDraft();
      renderComposer();
    },
  });
  const setMarkup = Transcript.markup;
  const help = StrongHelp.create({ state, rpc, t, escape, icon, plural, formatNumber, setMarkup, field, tick: tickCalls, money: (usd) => costs.money(usd),
    markdown: (text) => safeMarkdown(text), closePopover: () => closePopover() });
  const talk = ChatTalk.create({ state, rpc, t, escape, icon, setMarkup, field, clock, ask, toast, closePopover: () => closePopover() });
  // The turning marks step at the same moments: one frame for all of them, not one for each.
  document.addEventListener("animationstart", (event) => {
    if (event.animationName === "spin") for (const turn of event.target.getAnimations()) turn.startTime = 0;
  });
  const turnFacts = TurnFacts.create({ t, escape, icon, plural, setMarkup, unfollow: () => { follow.on = false; },
    ask: async (text) => {
      const session = await engineRpc("send", { id: state.current.id, text, model: state.model, permission_mode: state.permission });
      if (!session) return; // background commands still run, and the user chose to leave them
      showSession(session);
      scrollToEnd();
    },
    openAgent: async (id) => {
      await agentReady(id);
      state.closedAgents.delete(id);
      state.surfaceAgent = id;
      renderConversation();
    } });
  const layers = Layers.create({ state, rpc, t, escape, icon, plural, toast, setMarkup, revealMessage: (id) => revealMessage(id), closeModal: () => closeModal(), showSession, toEnd: () => scrollToEnd(),
    sessionOf: (id) => (state.current?.id === id ? state.current : state.split?.session?.id === id ? state.split.session : null), takeSettings: (values) => takeSettings(values),
    // The files of the request's last answer that changed any.
    openFiles: (chat, message) => {
      const rows = state.current?.id === chat ? state.current.messages : [], end = rows.findIndex((row) => row.id === message);
      const from = rows.findLastIndex((row, at) => at < end && row.role === "user" && (!row.automatic || row.chat));
      const answer = rows.slice(from + 1, end + 1).findLast((row) => row.role === "assistant" && row.turn_files?.length);
      if (answer) turnFilesDialog(answer.id).catch((error) => toast(error.message, true));
    } });
  // The cards are drawn anew when what they show changed: a number for each state of them.
  const layerStates = new WeakMap();
  let layerCount = 0;
  const layersVersion = () => layers.shown().filter(Boolean).map((shown) => {
    if (!layerStates.has(shown)) layerStates.set(shown, ++layerCount);
    return layerStates.get(shown);
  }).join("/");
  const sidebar = Sidebar.create({ state, t, escape, icon, plural, folderName, formatNumber, filled, keyOf: () => controls.keyOf("next-waiting"), waits: (session) => talk.waits(session) });
  const prompts = PromptLibrary.create({ state, rpc, t, escape, icon, toast, popover, closePopover, setPrompt, saveDraft,
    renderComposer, renderSettings, settingsModal, setMarkup, chatMode, chooseMode, field });
  // Who serves a model on OpenRouter: for the chat's own model and for the other models alike.
  const providerPicker = ProviderPicker.create({ state, rpc, t, escape, icon, toast, money: costs.money, whatIf: () => whatIf });
  // What a chat would have cost with the provider and the model set in Settings.
  const whatIf = WhatIf.create({ state, rpc, t, escape, icon, money: costs.money, picker: providerPicker,
    cloudHost: (address) => externals.cloudHost(address) });
  const modelField = ModelField.create({ rpc, t, escape, icon });
  const externals = ExternalModels.create({ state, rpc, t, escape, icon, renderSettings, offNote: (key) => offNote(key), picker: providerPicker, whatIf, modelField });
  const research = ResearchSettings.create({ state, rpc, t, escape, icon, renderSettings, popover, closePopover, renderComposer,
    settingsModal, modeMenu, toast, panelEmpty, chatMode, chooseMode });
  const memoryPage = MemoryPage.create({ state, rpc, t, escape, icon, plural, filled, toast, ask, isTemporary, popover: (...of) => popover(...of), closePopover: () => closePopover(),
    closeModal: (...of) => closeModal(...of), selectSession: (id) => selectSession(id), money: (usd) => costs.money(usd), setMarkup });
  // Tasks in the sidebar, and what goes with them: a project's check before
  // the answer, its library, the page for a phone.
  const settingsRedraw = () => { captureSettings(); renderSettings(true); };
  const powerBar = PowerBar.create({ rpc, t, escape, icon, filled, toast, duration, chosen: () => tasksPage.redraw(), away: () => ServedPage.here || state.screenless });
  const tasksPage = TasksPage.create({ state, rpc, t, escape, icon, toast, plural, duration, ask, folderName, power: powerBar, lost: (row) => connections.lost(row), closeModal: () => closeModal(),
    openChat: (id) => selectSession(id) });
  const answerChecks = AnswerChecks.create({ state, rpc, t, escape, icon, toast, ask, renderSettings: settingsRedraw,
    closePopover: () => closePopover() });
  const projectLibrary = ProjectLibrary.create({ state, rpc, t, escape, icon, toast, ask, folderName, openSettings: (tab) => instead(() => settingsModal(tab)) });
  // What the app keeps an eye on by itself, around the clock (Settings -> Schedule).
  const watchersPage = WatchersPage.create({ state, rpc, t, escape, icon, toast, ask, filled, plural, lost: (row) => connections.lost(row), closeModal: () => closeModal(),
    openChat: (id) => selectSession(id), openSettings: (tab) => settingsModal(tab), tellAgent: (text) => tellAgent(text) });
  // The learning mode: courses, in a tab of their own (Settings -> Schedule).
  const studyPage = StudyPage.create({ state, rpc, t, escape, icon, toast, ask, filled, plural, duration, money: (usd) => costs.money(usd), inFront: () => studyShown(),
    openBooks: (folder, name) => projectLibrary.open(folder, name), openSettings: (tab) => settingsModal(tab), tellAgent: (text) => tellAgent(text) });
  const notesPage = NotesPage.create({ state, rpc, t, escape, icon, toast, filled, isTemporary, folderName, time: (at) => messageTime({ at }), selected: () => chatAids.selected(), quote: (text) => chatAids.quote(text),
    showHit: (hit) => showSearchHit(hit), showChat: () => clickAction("code-tab"), close: (then) => requestCloseModal(then), closePopover: () => closePopover(), placeToasts: () => placeToasts() });
  const phonePage = PhonePage.create({ state, rpc, t, escape, icon, toast, field, toggle, renderSettings: settingsRedraw });
  // What is a switch with a few settings under it, on whichever page it stands; and what is only being tried out.
  const features = Features.create({ state, t, escape, icon, field, textArea, toggle, phone: phonePage, help });
  const experimental = ExperimentalSettings.create({ state, t, escape, features });
  // A piece of the screen selected in any program: its key, who looks at it, a screenshot for a message.
  const screenAsk = ScreenAsk.create({ state, rpc, t, escape, icon, toast, field, changedMark, popover, closePopover: () => closePopover(),
    addImages, keyName: controls.keyName, keyTaken: controls.keyTaken, renderSettings: settingsRedraw,
    elsewhere: () => ServedPage.here || state.screenless, attach: () => clickAction("attach"), codeBlocks: () => codeBlocks.on() });
  const openRouter = OpenRouterSettings.create({ state, t, escape, icon, field, toggle, changedMark, captureSettings, picker: providerPicker, whatIf });
  const ownCommands = OwnCommands.create({ state, t, escape, icon, renderSettings });
  // Keys of the user's own: in Settings, in the palette, and the press itself (own_keys.js).
  const terminalCommand = TerminalCommand.create({ state, rpc, t, escape, icon, toast });
  const ownKeys = OwnKeys.create({ state, rpc, t, escape, icon, toast, renderSettings, closeModal: () => closeModal(),
    keyName: controls.keyName, pressed: controls.pressed, keyOwner: controls.keyOwner, usualKey: controls.usualKey, mac: controls.mac, commands: (every) => appCommands(every), settingsRows: () => settingsRows(), openSetting: (row) => openSetting(row),
    schemes: () => state.settings.schemes || [], actions: () => shownPage.names(), openScheme: (id) => schemesPage.open(id), openAction: (id) => shownPage.open(id),
    freely: (work) => { if (!$(".setup-modal")) freely(work); }, selectSession: (id) => selectSession(id), write: (words, send) => writeIn(words, send), take: (settings) => settingsCame(settings),
    listed: (...of) => roles.listed(...of), dress: () => $$("#modal-root select").forEach(InlineSelect.attach) });
  // One's own model: the engine and the model downloaded, started and checked (own_model.js).
  const ownModel = OwnModel.create({ state, rpc, t, escape, icon, toast, ask: (question) => ask(question), renderSettings: () => renderSettings(),
    changed: () => setup.ownChanged() });
  const modelServers = ModelServers.create({ state, rpc, t, escape, icon, toast, ask, applySettings, renderSettings, own: ownModel,
    openSettings: (tab) => (state.settingsDraft ? showSettingsTab(tab) : instead(() => settingsModal(tab))) });
  const serverCard = ServerCard.create({ state, rpc, t, escape, icon, filled, toast, duration: (seconds) => duration(seconds), servers: modelServers, chooseModel: () => modelMenu($("#model-button")),
    openSettings: async (tab, server) => {
      await instead(() => settingsModal(tab));
      if (server) $(`.server-card[data-server="${CSS.escape(server)}"]`)?.scrollIntoView({ block: "center" });
    }, back: (id, result) => takenBack(id, result, result.written), placeChanged: () => renderModelPlace() });
  const schedulePage = Schedules.create({ state, rpc, t, escape, icon, renderSettings, toast });
  const personalPages = Personal.create({ state, rpc, t, escape, icon, renderSettings, toast, pages: () => SETTINGS_GROUPS.flatMap(([, tabs]) => shownTabs(tabs).map(([tab]) => tab)) });
  /* Settings from the app (a profile applied, a file taken in): the page follows, and an open Settings window
     shows them. What the user changed there and did not save stays; where both changed the same thing they say
     whose it is to be. request: asks the app and gives its settings. */
  async function applySettings(request) {
    if (state.settingsDraft) captureSettings();
    const before = state.settingsDraft ? state.settingsBase : null;
    const mine = before ? Object.keys(before).filter((key) => !sameSetting(state.settingsDraft[key], before[key])) : [];
    const settings = await request();
    if (!settings) return;
    takeSettings(settings);
    followSettings();
    const both = state.settingsDraft ? mine.filter((key) => !sameSetting(settings[key], before[key]) && !sameSetting(settings[key], state.settingsDraft[key])) : [];
    if (both.length && await ask({ title: t("settingsUnsavedTitle"), text: t("textUnsavedText"), yes: t("discardChanges") }) && state.settingsDraft)
      for (const key of both) state.settingsDraft[key] = draftOf(settings)[key];
    applyTheme();
    translateStatic();
    renderComposer();
    renderAgentTray();
  }
  const connections = Connections.create({ state, rpc, t, escape, icon, toast, ask, applySettings, captureSettings: () => captureSettings(), redraw: () => renderSettings(),
    popover: (...args) => popover(...args), closePopover: () => closePopover(), usage: () => contextUsage(), number: (value) => formatNumber(value),
    same: (a, b) => sameSetting(a, b), shown: () => { closePopover(); renderComposer(); }, refused: (error) => (locksPage.words(error) ? t(locksPage.words(error)) : error.message) });
  /* Bring a message of the open chat into view, briefly lit. */
  function revealMessage(id) {
    const article = [...document.querySelectorAll("#messages [data-message]")].find((node) => node.dataset.message === id);
    if (!article) return;
    follow.on = false;
    transcript.whole(article);
    article.scrollIntoView({ block: "center" });
    article.classList.remove("search-flash");
    void article.offsetWidth;
    article.classList.add("search-flash");
    setTimeout(() => article.classList.remove("search-flash"), 2400);
  }
  const workbench = Workbench.create({ messageNode: (id) => transcript.node($("#messages"), id), state, rpc, t, escape, icon, toast, popover, closePopover, renderSettings,
    applySettings, unsavedSettings: () => settingsChanged(), saveSettings: () => saveSettings(false, true), used: (id) => loose.delete(id), revealMessage, ask, openSettings: (tab) => settingsModal(tab) });
  const split = SplitView.create({ state, rpc, t, escape, icon, toast, transcript, folderName, codeField: (area) => codeBlocks.attach(area), draftInto, selectSession: (id) => selectSession(id),
    isBusy: () => false, sends: (event) => controls.shortcut(event) === "send", closePopover: () => closePopover(), subagentWrite: () => subagentWrite, chatModel, engineRpc, keepDraft: (id, text) => keepDraft(id, text),
    agentReady, agentTranscript, subagentInfo: (agent) => [subagentStats(agent), subagentActions(agent)], paneSide: () => access.side("split_side"), serverSays: (card) => serverCard.says(card) });
  // The chat's console, quoting and links in the chat, statistics, voice input.
  // A new chat has its console before its first message, by its folder (the draft's key).
  const terminalPage = TerminalPage.create({ state, rpc, t, escape, icon, toast, isTemporary,
    key: () => state.current?.id || draftKey(),
    showTab: () => { state.terminalTab = true; renderAgentTray(); } });
  // rpc: which file names in an answer are files of the project (a link only for those); redraw:
  // the answers once that is known.
  const chatAids = ChatAids.create({ state, t, escape, icon, rpc, redraw: () => renderConversation(), outOfCode: () => codeBlocks.out($("#prompt")) });
  const statsPage = StatsPage.create({ state, rpc, t, escape, icon, formatNumber, plural,
    openTurn: async (chat, message) => {
      closeModal(true);
      if (state.current?.id !== chat) await selectSession(chat);
      if (message) setTimeout(() => revealMessage(message), 80);
    } });
  const voice = VoiceInput.create({ state, rpc, t, toast, send: () => send(), outOfCode: () => codeBlocks.out($("#prompt")) });
  // Code in blocks of its own, in the message field and in the messages sent.
  const codeBlocks = CodeBlocks.create({ t, icon, escape, plural, popover, closePopover, toast, unsay, main: () => $("#prompt"),
    copy: (text) => rpc("copy", { text }).catch((error) => toast(error.message, true)),
    hint: (field) => { if (field.id === "prompt") renderComposerHint(); } });
  codeBlocks.attach($("#prompt"), { marks: true });
  // Answers read aloud: the button under an answer follows what is being read.
  const speech = SpeechOutput.create({ state, rpc, t, toast, changed: () => { if (state.current) renderConversation(); } });
  const voicePage = VoicePage.create({ state, t, escape, icon, voice, speech, capture: () => captureSettings(), redraw: () => renderSettingsSoon(),
    field: (...args) => field(...args), toggle: (...args) => toggle(...args), more: (...args) => settingsMore(...args) });
  const answerText = (message) => (message.blocks || []).filter((block) => block.type === "content").map((block) => block.text).join("\n\n");
  const channelsPage = ChannelsPage.create({ state, rpc, t, escape, icon, toast, ask });
  const webhooksPage = WebhooksPage.create({ state, rpc, t, escape, icon, toast, ask, modelField, lost: (row) => connections.lost(row) });
  const hooksPage = HooksPage.create({ state, rpc, t, escape, icon, toast, toggle: (...args) => toggle(...args), offNote: (...args) => offNote(...args), projectArgs: () => projectArgs(), redraw: (news) => renderSettings(news) });
  // Settings -> Bug bounty: what may be tested, from where and how fast, and what was done.
  const programsPage = ProgramsPage.create({ state, rpc, t, escape, icon, toast, ask, plural, listed, dotted, filled, openTab: showSettingsTab,
    hasTab: (tab) => SETTINGS_GROUPS.some(([, tabs]) => tabs.some(([name]) => name === tab)),
    // A scheme by its id, or a ready one: kept first, once the user has let this window go.
    openScheme: async (scheme) => {
      if ((settingsChanged() || programsPage.unsaved()) && !await ask({ title: t("settingsUnsavedTitle"), text: t("textUnsavedText"), yes: t("settingsDiscard") })) return;
      const id = typeof scheme === "string" ? scheme : (await rpc("scheme_save", scheme)).id;
      closeModal();
      await schemesPage.open(id);
    }, stopRun: (run) => rpc("scheme_stop", { run }) });
  // The badge of a chat under a program, and the notices of what was not let through.
  const programChat = ProgramChat.create({ state, rpc, t, escape, icon, plural, listed, dotted, filled, toast, markup: Transcript.markup, popover: (anchor, html) => popover(anchor, html), closePopover,
    reason: programsPage.reason, platform: programsPage.platform, project: currentProject, changed: () => renderFindingsTab(),
    openJournal: async (program, chat, only) => { programsPage.openJournal(program, chat, only); await settingsModal("bounty"); },
    openProgram: async (program) => { if (program) programsPage.openProgram(program); await settingsModal("bounty"); } });
  // What a program's chats found: a tab of the side panel, only where the chat's folder has a program.
  const findings = FindingsPanel.create({ state, rpc, t, escape, icon, plural, listed, dotted, filled, toast, ask, markup: Transcript.markup, markdown: safeMarkdown, popover: (anchor, html) => popover(anchor, html), closePopover,
    clock: programsPage.clock, who: programsPage.who, platform: programsPage.platform, project: currentProject });
  // Settings -> Proxies: the user's proxies, used through their addresses on this computer.
  const proxiesPage = ProxiesPage.create({ state, rpc, t, escape, icon, toast, ask });
  // Settings -> Devices: the user's other machines that the agent works on.
  const devicesPage = DevicesPage.create({ state, rpc, t, escape, icon, toast, ask, dotted, listed, filled, qr: PhonePage.qr });
  // Settings -> Locks: files closed to the models, and their marks in the panels and the chat.
  const locksPage = LocksPage.create({ state, rpc, t, escape, icon, toast, ask, isTemporary, folderName, chooseProject: () => chooseProject(), fileSize: (size) => fileSize(size), toggleNow: (...args) => toggleNow(...args), projectArgs: () => projectArgs(), open: () => settingsModal("locks"), openTab: showSettingsTab,
    redraw: () => {
      renderConversation();
      renderComposer();
      if (state.details && !state.openFile && ["files", "changes"].includes(state.tab)) refreshDetails();
    } });
  const schemesPage = SchemesPage.create({ state, rpc, t, escape, icon, toast, ask, plural, lost: (row) => connections.lost(row), listed, dotted, filled, closeModal: () => closeModal(),
    openChat: (chat) => selectSession(chat), openSettings: (tab) => settingsModal(tab), reason: programsPage.reason,
    openProgram: async (program) => { programsPage.openProgram(program); await settingsModal("bounty"); },
    // A team helper that opened a browser: its chat, on the browser's tab.
    openBrowser: async (chat) => { await selectSession(chat); openBrowserTab(); } });
  /* The words of a language that is only looked at so far (the first setup): the page starts with its own and English. */
  async function learnLanguage(language) {
    if (translations[language] && Object.keys(translations[language]).length < 2) translations[language] = await rpc("words", { language });
  }
  const languageList = () => Object.keys(translations).sort().map((lang) => [lang, translations[lang].languageName || lang]);
  const setup = SetupWizard.create({ state, rpc, t, escape, icon, toast, own: ownModel, languages: languageList, closeModal: () => closeModal(), leave: () => requestCloseModal(),
    applyTheme: () => applyTheme(), translateStatic: () => translateStatic(), learnLanguage, rerender: () => { renderConversation(); renderPinned(true); } });
  /* None of the tabs above the chat is in front. */
  function leaveTabs() {
    state.surfaceBrowser = state.surfaceChanges = state.surfaceFiles = state.surfaceTerminal = state.surfaceStudy = false;
  }
  function openTerminalTab() {
    if (state.settings.terminal_enabled === false) return;
    state.surfaceAgent = null;
    state.surfaceExtension = null;
    leaveTabs();
    keepTab("terminal", true);
    state.surfaceTerminal = true;
    renderConversation();
  }
  /* The courses, in a tab of their own: they belong to no chat. */
  function openStudyTab() {
    if (!state.settings.study) return;
    state.surfaceAgent = null;
    state.surfaceExtension = null;
    leaveTabs();
    keepTab("study", true);
    state.surfaceStudy = true;
    renderConversation();
  }
  const studyShown = () => !!state.surfaceStudy && !!state.studyTab && !!state.settings.study;
  /* The console's key (Ctrl+`): open it, or back to the chat when it is in front. */
  function toggleTerminal() {
    if (state.surfaceTerminal && state.terminalTab) {
      state.surfaceTerminal = false;
      renderConversation();
      $("#prompt")?.focus();
    } else {
      openTerminalTab();
      setTimeout(() => $("#term-line")?.focus(), 0);
    }
  }
  /* A file path in an answer: its changes when this chat changed it, else the file itself, at the line. */
  async function openPath(path, line) {
    const changed = chatAids.changed(path);
    if (changed) {
      openChangesTab(changed, "session");
      return;
    }
    if (state.settings.files_open_in_tab) return openFilesTab(chatAids.relative(path), line);
    state.tab = "files";
    if (!state.details) toggleDetails();
    await openFile(chatAids.relative(path));
    const row = Number(line) ? fileLook.lineOf($("#details-content"), Number(line)) : null;
    if (row) {
      row.scrollIntoView({ block: "center" });
      row.classList.add("line-flash");
      setTimeout(() => row.classList.remove("line-flash"), 2400);
    }
  }
  /* What an extension may ask for, when its manifest names it (Settings -> Extensions shows it):
     count the open chat's context again, count it exactly, compact it. */
  const extensionActions = {
    context_refresh: () => rpc("context_breakdown", { id: requireChat().id, exact: false }),
    context_exact: () => rpc("context_breakdown", { id: requireChat().id, exact: true }),
    compact: async () => {
      const session = requireChat();
      if (isRunning()) throw new Error(t("ctxCompactBusy"));
      showSession(await engineRpc("send", { id: session.id, text: "/compact", model: state.model, permission_mode: state.permission }));
    },
  };
  function requireChat() {
    if (!state.current) throw new Error(t("extensionNoChat"));
    return state.current;
  }
  const extensionBlocks = Extensions.create({ state, rpc, t, escape, icon, folderName, openTab: (id) => openExtensionTab(id), actions: extensionActions });
  /* An extension's own tab beside Code (its manifest has "tab"). */
  function openExtensionTab(id) {
    if (!state.current || !extensionBlocks.inPlace("tab").some((row) => row.id === id)) return;
    state.surfaceExtension = id;
    state.surfaceAgent = null;
    leaveTabs();
    renderConversation();
  }
  // Who drives the browser, shared by the side panel and the browser tab.
  const browserDriver = { takenOver: null, changed: () => { browserPanel.refresh(); browserPage.refresh(); } };
  const points = PagePoints.create({ state, t, escape, icon, plural, open: (id) => pointMode.show(id), start: () => pointMode.start(),
    changed: () => { renderComposer(); pointMode.draw(); } });
  const pointMode = PointMode.create({ state, t, escape, icon, points, toast, recording: () => shownRecord.on(), prompt: () => $("#prompt"), openPage: () => openBrowserTab(),
    changed: () => renderComposer(),
    send: async () => {
      await sendKey();
      if (state.surfaceBrowser && !state.points.length) toast(t("pointSent"));
    } });
  // What the person shows once in the browser and the app does again: the recording there, and the window of actions.
  const shownPage = ShownPage.create({ state, rpc, t, escape, icon, toast, ask, plural, filled, closeModal: () => closeModal(), renderSidebar: () => renderSidebar(),
    record: () => { openBrowserTab(); shownRecord.begin(); },
    showIn: async (chat) => {
      if (chat !== state.current?.id) await selectSession(chat);
      pointMode.start(t("pointForAction"));
    } });
  const shownRecord = ShownRecord.create({ state, rpc, t, escape, icon, toast, filled, pointingOff: () => pointMode.off(), done: (action) => shownPage.draft(action) });
  const browserOptions = {
    extras: [pointMode, shownRecord],
    rpc,
    escape,
    icon,
    t,
    session: () => state.current,
    chosen: () => chosenHere(),
    settings: () => state.settings,
    showSession: (session) => {
      if (!state.current) enter(session, draftKey()); // started with no chat open: the app has made one for it
      showSession(session);
    },
    updateSummary: (session) => updateSummary(session),
    error: (exc) => toast(exc.message || String(exc), true),
    sure,
    shared: browserDriver,
  };
  /* A tab of the browser, the changes or the console stays where it was opened until the user closes it: in every chat,
     whatever the agent does with its browser meanwhile, and after the app is started again. */
  function keepTab(name, open) {
    state[name + "Tab"] = open;
    if (!!state.layout?.tabs?.[name] === open) return;
    state.layout = { ...state.layout, tabs: { ...state.layout?.tabs, [name]: open } };
    rpc("layout", { key: "tabs", value: state.layout.tabs }).catch(() => {});
  }
  const browserPanel = BrowserPanel.create({ ...browserOptions, openPage: () => openBrowserTab() });
  // The same browser at the size of the conversation, in a tab beside Code and the subagents.
  const browserPage = BrowserPanel.create({ ...browserOptions, page: true });
  function openBrowserTab() {
    keepTab("browser", true);
    state.surfaceAgent = null;
    leaveTabs();
    state.surfaceBrowser = true;
    renderConversation();
  }

  /* The file changes at the size of the conversation, in a tab of their own: the files on the
     left, the chosen file's difference beside them. "session" is what this chat changed, "git"
     what Git sees in the project. */
  function openChangesTab(path = null, scope = null) {
    if (!state.current) return;
    if (scope && scope !== state.changesPage.scope) state.changesPage = { scope: scope === "git" ? "git" : "session", path: null };
    keepTab("changes", true);
    leaveTabs();
    state.surfaceChanges = true;
    state.surfaceAgent = null;
    state.surfaceExtension = null;
    renderConversation();
    if (path) loadChangesDiff(path);
  }
  /* The files of the project at the same size, a chat open or not: the folders on the left, a file beside them. */
  function openFilesTab(path = "", line = 0) {
    if (!currentProject()) return;
    keepTab("files", true);
    leaveTabs();
    state.surfaceFiles = true;
    state.surfaceAgent = null;
    state.surfaceExtension = null;
    renderConversation();
    return path ? filesPage.show(path, line) : null;
  }
  /* Which state of a changed file its row speaks of: another one once the file has been changed again. */
  const stateOf = (row) => row ? [row.status, row.added, row.removed, row.new_bytes, row.mark].join() : "";
  function changesPageFiles() {
    const page = state.changesPage;
    if (page.scope === "git") return page.git?.files || null;
    return (state.current?.changes || page.session)?.files || null;
  }
  async function renderChangesPage(reload = false) {
    const target = $("#changes-tab-content"), page = state.changesPage, chat = state.current?.id;
    if (!target || !chat) return;
    if (!target.querySelector(".changes-page")) {
      target.innerHTML = `<div class="changes-page"><aside class="changes-page-list"></aside><section class="changes-page-diff"></section></div>`;
      target.querySelectorAll("aside, section").forEach((node) => { node._markup = null; });
    }
    if (page.chat !== chat) {
      state.changesPage = { scope: page.scope, path: null, chat };
      return renderChangesPage(true);
    }
    // The chat's own changes arrive as they happen; Git and a chat not yet counted are asked for.
    if (reload || (page.scope === "git" ? !page.git : !state.current.changes && !page.session)) {
      const generation = page.generation = (page.generation || 0) + 1;
      page.loading = true;
      drawChangesPage();
      try {
        if (page.scope === "git") page.git = await rpc("git_status", projectArgs());
        else page.session = state.current.changes || await rpc("session_changes", { id: chat });
        page.error = "";
      } catch (error) {
        page.error = error.message;
      }
      if (generation !== page.generation || state.changesPage !== page) return;
      page.loading = false;
      if (reload && page.path && changesPageFiles()?.some((file) => file.path === page.path)) loadChangesDiff(page.path);
    }
    // The open file changed again while it is shown: its difference is asked for anew.
    const row = page.file && changesPageFiles()?.find((file) => file.path === page.path);
    if (row && stateOf(row) !== page.signature) loadChangesDiff(page.path);
    drawChangesPage();
  }
  function drawChangesPage() {
    const target = $("#changes-tab-content"), page = state.changesPage;
    const list = target?.querySelector(".changes-page-list"), diff = target?.querySelector(".changes-page-diff");
    if (!list) return;
    const files = changesPageFiles();
    const totals = page.scope === "session" && ownChanges(state.current?.changes || page.session);
    // Drawn again only when something it shows changed: streaming redraws the page many times a second.
    const drawn = [files, totals, page.path, page.file, page.error, page.git, t("changes")];
    if (page.drawn && page.drawn.length === drawn.length && page.drawn.every((value, index) => value === drawn[index])) return;
    page.drawn = drawn;
    const scope = (name, label) => `<button class="${page.scope === name ? "active" : ""}" aria-pressed="${page.scope === name}" data-action="changes-tab-scope" data-scope="${name}">${escape(t(label))}</button>`;
    setMarkup(list,
      `<div class="changes-page-head"><div class="change-scope">${scope("session", "sessionChanges")}${scope("git", "gitChanges")}</div>` +
      `<button class="icon-button small" data-action="changes-tab-refresh" title="${escape(t("refresh"))}" aria-label="${escape(t("refresh"))}">${icon("refresh")}</button></div>` +
      (page.scope === "git" && page.git?.branch ? `<div class="changes-page-branch">${icon("git-branch")}<span>${escape(page.git.branch)}</span></div>` : "") +
      (totals?.count ? `<div class="changes-page-totals"><b class="added">+${totals.added || 0}</b> <b class="removed">−${totals.removed || 0}</b> ${escape(t("lines"))}</div>` : "") +
      (page.error ? panelEmpty("info", t("error"), page.error)
        : !files ? `<div class="sidebar-empty">${escape(t("loading"))}</div>`
          : page.scope === "git" && page.git && !page.git.available ? panelEmpty("git-branch", t("noGit"), t("noGitDesc"))
            : !files.length ? panelEmpty("check", t(page.scope === "git" ? "noChanges" : "noSessionChanges"), "")
              : byWhom(files, (file) =>
                `<button class="changes-page-file${file.path === page.path ? " active" : ""}"${file.path === page.path ? ' aria-current="true"' : ""} data-action="changes-tab-file" data-path="${escape(file.path)}" title="${escape(file.path)}">` +
                // The file's own name first, whole; its folder under it, cut at its start when long,
                // so files deep in one folder are told apart (the whole path cut at its end was not).
                `${icon(changeIcon(file))}<span class="filename"><b>${escape(String(file.path).split(/[\\/]/).pop())}</b>` +
                `${/[\\/]/.test(file.path) ? `<small class="file-dir"><bdi>${escape(String(file.path).replace(/[\\/][^\\/]*$/, ""))}</bdi></small>` : ""}${whoseWords(file)}</span>` +
                `${fileLook.counts(file)}<b class="file-status">${escape(file.status || "")}</b></button>`) +
                (page.scope === "git" && page.git.more ? `<p class="files-note">${escape(filled("changesMore", { count: page.git.more }))}</p>` : "")));
    const shown = page.file, draw = () => setMarkup(diff, !page.path
      ? panelEmpty("diff", t("changesPickFile"), t("changesPickFileHelp"))
      : !shown ? `<div class="sidebar-empty">${escape(t("loading"))}</div>`
        : `<header class="changes-page-path"><strong title="${escape(shown.path)}">${escape(shown.path)}</strong>` +
          (!shown.error && (page.scope === "session" || fileLook.sized(shown)) ? changedWords(shown) : "") + `<span class="files-acts">${fileLook.switcher(shown)}` +
          (files?.find((file) => file.path === shown.path)?.status === "D" ? "" : `<button type="button" class="btn small" data-action="files-tab-open" data-path="${escape(shown.path)}">${icon("files")}<span>${escape(t("pathOpen"))}</span></button>`) +
          `</span></header>` + (shown.error ? panelEmpty("info", t("error"), shown.error) : fileLook.body(shown)));
    if (shown && diff.shows === shown.path) fileLook.again(diff, draw);
    else draw();
    diff.shows = shown?.path || "";
    if (shown && !shown.error) fileLook.settle(diff);
  }
  async function loadChangesDiff(path) {
    const page = state.changesPage;
    if (page.path !== path || page.file?.error) page.file = null; // the open one stays until what has become of it is here
    page.path = path;
    page.signature = stateOf(changesPageFiles()?.find((file) => file.path === path));
    if (page.loadingPath === path) return;  // already on its way
    page.loadingPath = path;
    drawChangesPage();
    let file;
    try {
      file = await rpc(page.scope === "git" ? "diff" : "session_diff", { ...projectArgs(), path });
    } catch (error) {
      file = { path, error: error.message };
    }
    if (page.loadingPath === path) page.loadingPath = null;
    if (state.changesPage !== page || page.path !== path) return;
    page.file = file;
    drawChangesPage();
  }
  const changeIcon = (file) => ({ A: "plus", "??": "plus", D: "minus" }[file.status] || "edit");
  const changesTabButton = (scope, path = "") =>
    `<button class="icon-button small changes-tab-open" data-action="changes-tab-open" data-scope="${scope}"${path ? ` data-path="${escape(path)}"` : ""} title="${escape(t("openInTab"))}" aria-label="${escape(t("openInTab"))}">${icon("maximize")}</button>`;
  const changeLines = ChangeLines.create({ t, escape, formatNumber });
  const fileLook = FileLook.create({ t, escape, icon, filled, formatNumber, fileSize: (...of) => fileSize(...of), media: chatMedia, changeLines, panelEmpty: (...of) => panelEmpty(...of) });
  const filesPage = FilesPage.create({ state, rpc, t, escape, icon, filled, fileSize: (size) => fileSize(size), look: fileLook, locks: locksPage, panelEmpty: (...of) => panelEmpty(...of), setMarkup,
    project: () => currentProject(), projectArgs: () => projectArgs(), changesOf: () => state.current?.changes?.files });

  const pinnedPanels = () => state.settings.pinned_panels || [];
  const isPinned = (tab) => pinnedPanels().some((row) => row.tab === tab);

  function openPanel(tab) {
    if (isPinned(tab)) {
      renderPinned(true);
      return;
    }
    state.tab = tab;
    if (!state.details) toggleDetails();
    else refreshDetails();
  }
  /* What this chat has changed itself; everything in its folder where that cannot be told (services/whose.py). */
  const ownChanges = (changes) => changes?.own || changes;
  function renderChangeCard() {
    const target = $("#change-card"),
      whole = state.current?.changes, changes = ownChanges(whole);
    const shown = state.settings.change_card !== false;
    target.classList.toggle("hidden", !changes?.count || !shown);
    $("#messages").classList.toggle("carded", !!changes?.count && shown);
    // A closed card leaves a button in the chat header to bring it back.
    const reopen = $("#show-change-card");
    reopen.hidden = !changes?.count || shown;
    if (!reopen.hidden) {
      const count = String(changes.count);
      if (reopen.lastElementChild.textContent !== count) reopen.lastElementChild.textContent = count;
    }
    if (state.current && state.changeScope === "session")
      $("#changes-count").textContent = changes?.count || 0;
    const list = $("#session-change-list");
    if (list && whole && !state.openFile)
      setMarkup(list, changeRows(whole));
    // The file open in the panel was changed: it is read again.
    const open = state.openFile;
    if (open?.path && state.details && changedState(open.path) !== open.state)
      openFile(open.path, open.diff, open.sessionDiff, true).catch(() => {});
    if (!changes?.count || !shown) return;
    setMarkup(
      target,
      `<div class="change-card-icon">${icon("diff")}</div><div class="change-card-text"><strong>${escape(t("editedFiles"))}: ${changes.count}</strong>` +
      ((last) => last ? `<button class="link-button change-card-turn" data-action="turn-files" data-id="${escape(last.id)}">${escape(t("thisTurnFiles").replace("{count}", new Set(last.turn_files.map((row) => row.path)).size))}</button>` : "")(
        [...(state.current.messages || [])].reverse().find((row) => row.role === "assistant" && row.turn_files?.length && !row.reverted)) +
      `<span><b class="added">+${changes.added || 0}</b> <b class="removed">−${changes.removed || 0}</b> ${escape(t("lines"))}<i>·</i><b class="added">+${changes.chars_added || 0}</b> <b class="removed">−${changes.chars_removed || 0}</b> ${escape(t("chars"))}</span>${whole.own && whole.files.length > changes.count ? `<button class="link-button change-card-others" data-action="view-session-changes">${escape(filled("whoseMore", { count: whole.files.length - changes.count }))}</button>` : ""}</div><button class="btn" data-action="view-session-changes">${escape(t("viewChanges"))}</button><button class="icon-button small change-card-close" data-action="toggle-change-card" title="${escape(t("hideChangeCard"))}" aria-label="${escape(t("hideChangeCard"))}">${icon("close")}</button>`,
    );
  }
  /* The extension whose tab is shown, if it is still switched on and a chat is open. */
  function extensionSurface() {
    const id = state.surfaceExtension;
    return id && state.current && !state.surfaceAgent && !state.surfaceBrowser && !state.surfaceChanges && !state.surfaceFiles && !state.surfaceTerminal && !studyShown()
      && extensionBlocks.inPlace("tab").some((row) => row.id === id) ? id : null;
  }
  /* Tabs above the chat. The browser and the file changes keep to their side of the row
     (Settings -> Appearance) and never scroll away; a subagent or an extension tab does the same
     once pinned with a right click. The rest scroll between them. */
  const tabPins = () => state.settings.pinned_tabs || [];
  const pinOf = (key) => tabPins().find((row) => row.key === key)?.side || null;
  const sideOf = (key) => (state.settings[key + "_tab_side"] === "right" ? "right" : "left");
  const TOOL_TABS = new Set(["browser", "changes", "files", "terminal"]);
  function renderSurfaceTabs(agents) {
    const open = agents.filter((agent) => !state.closedAgents.has(agent.id));
    const closeButton = (action, id = "") =>
      `<button class="tab-close" data-action="${action}"${id ? ` data-id="${escape(id)}"` : ""} title="${escape(t("close"))}" aria-label="${escape(t("close"))}">${icon("close")}</button>`;
    const tabs = [];
    const add = (key, active, inner, close, extra = "") => {
      const side = TOOL_TABS.has(key) ? sideOf(key) : pinOf(key);
      const pinned = !!side && !TOOL_TABS.has(key);
      tabs.push({ key, side, html: `<span class="surface-tab agent-tab ${extra}${active ? " active" : ""}${pinned ? " pinned" : ""}" data-tab-key="${escape(key)}">` +
        inner + (pinned ? `<span class="tab-pin" title="${escape(t("tabPinned"))}">${icon("pin")}</span>` : close) + `</span>` });
    };
    if (state.browserTab && state.current)
      add("browser", state.surfaceBrowser, `<button data-action="browser-tab">${icon("globe")}<span>${escape(t("browserTab"))}</span></button>`,
        closeButton("browser-tab-close"), "browser-tab");
    if (state.changesTab && state.current)
      add("changes", state.surfaceChanges, `<button data-action="changes-tab">${icon("diff")}<span>${escape(t("changes"))}</span>` +
        (ownChanges(state.current.changes)?.count ? `<b class="tab-count">${ownChanges(state.current.changes).count}</b>` : "") + `</button>`,
        closeButton("changes-tab-close"), "changes-tab");
    if (state.filesTab && currentProject())
      add("files", state.surfaceFiles, `<button data-action="files-tab">${icon("folder")}<span>${escape(t("files"))}</span></button>`, closeButton("files-tab-close"), "files-tab");
    if (state.terminalTab && state.settings.terminal_enabled !== false)
      add("terminal", state.surfaceTerminal, `<button data-action="terminal-tab">${icon("terminal")}<span>${escape(t("terminalTab"))}</span></button>`,
        closeButton("terminal-tab-close"), "terminal-tab");
    if (state.studyTab && state.settings.study)
      add("study", studyShown(), `<button data-action="study-tab">${icon("cap")}<span>${escape(t("study"))}</span></button>`, closeButton("study-tab-close"), "study-tab");
    // Extensions with a tab of their own; switching one off in Settings removes its tab.
    if (state.current)
      for (const row of extensionBlocks.inPlace("tab"))
        add("ext:" + row.id, state.surfaceExtension === row.id,
          `<button data-action="extension-tab" data-id="${escape(row.id)}" title="${escape(row.descriptions?.[state.settings.language] || row.description || row.name)}">` +
          `${icon(row.builtin ? "activity" : "layers")}<span>${escape(row.names?.[state.settings.language] || row.name)}</span></button>`, "", "ext-tab");
    // A tab is kept (pinned, dragged) by the subagent's name, so the same reviewer keeps its place
    // run after run; a second one of the same name in the chat is a tab of its own ("name#2").
    const named = new Map();
    for (const agent of open) {
      const seen = (named.get(agent.name) || 0) + 1;
      named.set(agent.name, seen);
      // Its state at a glance: working, failed or out of time, stopped, or done.
      const failed = ["error", "timeout"].includes(agent.status), stopped = ["cancelled", "interrupted"].includes(agent.status);
      const mark = agent.status === "running" ? '<span class="spinner"></span>' : icon(failed ? "alert" : stopped ? "stop" : "agents");
      add("agent:" + agent.name + (seen > 1 ? "#" + seen : ""), state.surfaceAgent === agent.id,
        `<button data-action="agent-tab" data-id="${escape(agent.id)}" title="${escape((agent.task || agent.name) + (failed || stopped ? " · " + t(agent.status) : ""))}">${mark}<span>${escape(agent.name)}</span></button>`,
        closeButton("agent-tab-close", agent.id), failed ? "agent-failed" : stopped ? "agent-stopped" : "");
    }
    // At a side: the tool tabs at the outer edge (next to Code, or the far right), pins inside.
    const order = (key) => tabPins().findIndex((row) => row.key === key);
    // Within each group, the order the user dragged the tabs to (Settings -> Appearance).
    const zone = (side) => {
      const tools = chatAids.ordered(tabs.filter((tab) => tab.side === side && TOOL_TABS.has(tab.key)));
      const pins = chatAids.ordered(tabs.filter((tab) => tab.side === side && !TOOL_TABS.has(tab.key)).sort((a, b) => order(a.key) - order(b.key)));
      return (side === "left" ? [...tools, ...pins] : [...pins, ...tools]).map((tab) => tab.html).join("");
    };
    const held = document.activeElement?.closest(".agent-tab");
    setMarkup($("#tabs-left"), zone("left"));
    setMarkup($("#agent-tabs"), chatAids.ordered(tabs.filter((tab) => !tab.side)).map((tab) => tab.html).join(""));
    setMarkup($("#tabs-right"), zone("right"));
    // The tab that had the focus was closed: the focus goes to the chat's own tab, not to nowhere.
    if (held && !held.isConnected && document.activeElement === document.body) $("#code-tab").focus();
    chatAids.bindDrag((order) => rpc("save_settings", { tab_order: order }).then((settings) => {
      state.settings = settings;
      renderAgentTray();
    }).catch((error) => toast(error.message, true)));
    $("#code-tab").classList.toggle("active", !state.surfaceAgent && !state.surfaceBrowser && !state.surfaceChanges && !state.surfaceFiles && !state.surfaceTerminal && !studyShown() && !extensionSurface());
  }
  /* The right-click menu of a tab above the chat: which side it keeps to, or pin it there. */
  function tabMenu(tab, event) {
    const key = tab.dataset.tabKey, tool = TOOL_TABS.has(key), side = tool ? sideOf(key) : pinOf(key);
    const item = (action, ic, label, more = "") =>
      `<button class="menu-item" data-action="${action}" data-key="${escape(key)}"${more}>${icon(ic)}<span>${escape(t(label))}</span></button>`;
    let html = tool
      ? item("tab-side", side === "left" ? "check" : "arrow-left", "tabSideLeftKeep", ' data-side="left"') +
        item("tab-side", side === "right" ? "check" : "arrow-right", "tabSideRightKeep", ' data-side="right"')
      : side
        ? item("tab-pin", side === "left" ? "arrow-right" : "arrow-left", side === "left" ? "tabMoveRight" : "tabMoveLeft",
            ` data-side="${side === "left" ? "right" : "left"}"`) + item("tab-unpin", "pin", "tabUnpin")
        : item("tab-pin", "pin", "tabPinLeft", ' data-side="left"') + item("tab-pin", "pin", "tabPinRight", ' data-side="right"');
    const close = key === "browser" ? "browser-tab-close" : key === "changes" ? "changes-tab-close" : key === "files" ? "files-tab-close" : key === "terminal" ? "terminal-tab-close" : key === "study" ? "study-tab-close"
      : key.startsWith("agent:") ? "agent-tab-close" : "";
    const agent = key.startsWith("agent:") ? tab.querySelector('[data-action="agent-tab"]')?.dataset.id || "" : "";
    if (agent && state.settings.split_view !== false)
      html += `<button class="menu-item" data-action="split-agent" data-id="${escape(agent)}">${icon("panel-" + access.side("split_side"))}<span>${escape(t("splitOpen"))}</span></button>`;
    if (close)
      html += `<div class="menu-separator"></div><button class="menu-item" data-action="${close}"${agent ? ` data-id="${escape(agent)}"` : ""}>${icon("close")}<span>${escape(t("close"))}</span></button>`;
    popover(tab, html, event);
  }
  async function saveTabPins(pins) {
    state.settings = await rpc("save_settings", { pinned_tabs: pins });
    renderConversation();
  }

  function renderAgentTray() {
    const agents = Object.values(state.current?.subagents || {}),
      target = $("#agent-tray");
    // Open agents are tabs; the tray only brings back the ones the reader closed.
    const closed = agents.filter((agent) => state.closedAgents.has(agent.id));
    target.classList.toggle("hidden", !closed.length);
    $("#agents-count").textContent = agents.length;
    renderSurfaceTabs(agents);
    if (!closed.length) return;
    setMarkup(
      target,
      closed
        .map(
          (agent) =>
            `<button class="agent-chip ${escape(agent.status)}" data-action="agent-tab" data-id="${escape(agent.id)}">${icon("agents")}<span>${escape(agent.name)}</span>${agent.status === "running" ? '<span class="spinner"></span>' : icon(agent.status === "completed" ? "check" : "stop")}</button>`,
        )
        .join(""),
    );
  }
  /* A subagent's own conversation: how full its context is, how many model calls of its limit
     it made, the tool calls and the tokens it spent. */
  /* The tool a subagent runs right now, if any: its call can be stopped with a reason. */
  function subagentTool(agent) {
    const last = [...(agent.messages || [])].reverse().find((message) => message.role === "assistant");
    const running = [...(last?.blocks || [])].reverse().find((block) => block.type === "tool" && block.state === "running");
    return running?.name || "";
  }
  /* The subagent is reasoning right now: the newest block of its open answer is a thought. */
  const subagentThinkingStopped = {};
  /* "Answer now" was pressed for this run of the subagent: its key is the id and the run. */
  const subagentAnswerAsked = new Set();
  const answerKey = (agent) => agent.id + ":" + (agent.run || 1);
  function subagentThinking(agent) {
    const last = agent.messages?.at(-1);
    return agent.status === "running" && last?.role === "assistant" && !last.complete && last.blocks?.at(-1)?.type === "thinking"
      && Date.now() > (subagentThinkingStopped[agent.id] || 0) + 3000;
  }

  /* What a working subagent's model is doing now, so a long answer is told from one that hangs:
     waiting for its first word (the server reads the prompt), writing (about how many tokens so far
     and how fast), or no new token for a while. The page notes when the count last grew; a timer
     brings the seconds up to date between the engine's reports. */
  const subagentLive = new Map(); // id -> { tokens, state, since }
  const SILENT_AFTER = 15000;
  function subagentLiveText(agent) {
    const stats = agent.stats || {};
    const state_ = agent.status === "running" ? stats.live || "" : "";
    const seen = subagentLive.get(agent.id);
    const tokens = Number(stats.live_tokens || 0);
    if (!seen || seen.state !== state_ || seen.tokens !== tokens) subagentLive.set(agent.id, { tokens, state: state_, since: Date.now() });
    const since = subagentLive.get(agent.id).since;
    const seconds = Math.max(0, Math.round((Date.now() - since) / 1000));
    if (!state_) return { text: "", warn: false };
    if (state_ === "waiting") return { text: t("subagentWaiting").replace("{seconds}", formatNumber(seconds)), warn: false };
    if (Date.now() - since > SILENT_AFTER) return { text: t("subagentSilent").replace("{seconds}", formatNumber(seconds)), warn: true };
    const speed = Number(stats.live_speed || 0);
    return { text: t("subagentWriting").replace("{count}", formatNumber(tokens)) + (speed ? ` · ${formatNumber(Math.round(speed))} ${t("tokenSecond")}` : ""), warn: false };
  }
  function subagentLiveMarkup(agent) {
    const live = subagentLiveText(agent);
    return `<span class="subagent-stat subagent-live${live.warn ? " warn" : ""}" data-subagent-live="${escape(agent.id)}" ${live.text ? "" : "hidden"}>` +
      `<i class="subagent-live-dot"></i><span>${escape(live.text)}</span></span>`;
  }
  setInterval(() => {
    for (const node of [...atWork]) {
      const agent = state.current?.subagents?.[node.dataset.subagentLive];
      if (!agent) continue;
      const live = subagentLiveText(agent);
      node.hidden = !live.text;
      node.classList.toggle("warn", live.warn);
      node.querySelector("span").textContent = live.text;
    }
    // Its tab over the chat too: a subagent with no new token for a while is marked there.
    const tabs = ["#agent-tabs", "#tabs-left", "#tabs-right"].flatMap((place) => [...($(place)?.querySelectorAll('[data-action="agent-tab"]') || [])]);
    for (const button of tabs) {
      const agent = state.current?.subagents?.[button.dataset.id];
      button.closest(".surface-tab")?.classList.toggle("agent-silent", !!agent && agent.status === "running" && subagentLiveText(agent).warn);
    }
  }, 1000);

  /* A working subagent's buttons: stop its thought or its tool, have it answer now, stop it. In its
     tab and beside the chat. */
  function subagentActions(agent) {
    return agent.status === "running" ? `<div class="subagent-actions">${subagentThinking(agent) ? `<button class="btn" data-action="subagent-stop-thinking" data-id="${escape(agent.id)}" title="${escape(t("subagentStopThinkingHelp"))}">${icon("zap")}${escape(t("stopThinking"))}</button>` : ""}${subagentTool(agent) ? `<button class="btn" data-action="subagent-stop-tool" data-id="${escape(agent.id)}" data-tool="${escape(subagentTool(agent))}" title="${escape(t("subagentStopToolHelp"))}">${icon("close")}${escape(t("subagentStopTool"))}: ${escape(subagentTool(agent))}</button>` : ""}<button class="btn" data-action="subagent-answer-now" data-id="${escape(agent.id)}" data-key="${escape(answerKey(agent))}" title="${escape(t("subagentAnswerNowHelp"))}"${subagentAnswerAsked.has(answerKey(agent)) ? " disabled" : ""}>${icon("arrow-right")}${escape(t("subagentAnswerNowButton"))}</button><button class="btn" data-action="cancel-subagent" data-id="${escape(agent.id)}">${icon("stop")}${escape(t("cancelSubagent"))}</button></div>` : "";
  }
  function subagentStats(agent) {
    const stats = agent.stats || {};
    if (stats.context_used == null && stats.model_calls == null) return "";
    const limit = Number(stats.ctx_limit || agent.ctx_limit || 0);
    const used = Number(stats.context_used || 0);
    const percent = limit ? Math.min(100, Math.round(100 * used / limit)) : 0;
    const turns = stats.turn_limit == null ? "" : " / " + (Number(stats.turn_limit) ? formatNumber(stats.turn_limit) : "∞");
    const context = Way.ltr((stats.context_exact || !used ? "" : "≈") + formatNumber(used) + (limit ? ` / ${formatNumber(limit)}` : "")) + (limit ? ` · ${Way.ltr(percent + "%")}` : "");
    return `<div class="subagent-stats"><span class="subagent-stat context-indicator${percent >= 80 ? " warn" : ""}" title="${escape(t(stats.context_exact ? "contextFromServer" : "contextEstimated"))}"><span class="context-ring" style="--fill:${percent}%"></span>${escape(t("subagentContext"))}: ${escape(context)}</span><span class="subagent-stat">${escape(t("subagentCalls"))}: ${formatNumber(stats.model_calls || 0)}${escape(turns)}</span><span class="subagent-stat">${escape(t("subagentToolCalls"))}: ${formatNumber(stats.tool_calls || 0)}</span>${stats.total_tok ? `<span class="subagent-stat">${escape(t("subagentTokens"))}: ${formatNumber(stats.total_tok)}</span>` : ""}` +
      // What OpenRouter charged for this subagent's calls (other servers name no price).
      (Number(stats.cost_usd) > 0 ? `<span class="subagent-stat" title="${escape(t("subagentCostHelp"))}">${escape(t("statsMetric_cost"))}: ${escape(costs.money(Number(stats.cost_usd)))}</span>` : "") +
      (Number(stats.speed) ? `<span class="subagent-stat" title="${escape(t("subagentSpeedHelp"))}">${escape(t("subagentSpeed"))}: ${formatNumber(Math.round(Number(stats.speed)))} ${escape(t("tokenSecond"))}</span>` : "") +
      subagentLiveMarkup(agent) + `</div>`;
  }
  /* Writing to a subagent while it works (Settings -> Subagents, on): a field under its transcript.
     The message joins the subagent's own conversation when its current step ends; until then it
     waits under the transcript and can be taken back. A finished subagent takes none, and its
     field says so. What is typed is kept by subagent, so another tab or panel loses nothing. */
  const subagentDrafts = new Map();
  const subagentWrite = {
    markup: () =>
      `<div class="subagent-compose" hidden><div class="subagent-compose-row"><textarea rows="2" data-subagent-prompt></textarea>` +
      `<button class="btn primary small" type="button" data-action="subagent-send">${icon("arrow-up")}<span></span></button></div>` +
      `<small class="subagent-compose-note"></small></div>`,
    on: (agent) => !!state.settings.subagents_messages && agent?.status === "running",
    /* The transcript as it is read: a message still waiting stands under the answer being written. */
    messages(agent) {
      const all = agent.messages || [], waiting = all.filter((message) => message.role === "steering" && message.pending);
      return waiting.length ? [...all.filter((message) => !waiting.includes(message)), ...waiting] : all;
    },
    update(root, agent) {
      const shown = !!state.settings.subagents_messages && !!agent;
      root.hidden = !shown;
      if (!shown) return;
      const field = root.querySelector("textarea"), running = agent.status === "running";
      codeBlocks.attach(field);
      if (root.dataset.agent !== agent.id) {
        root.dataset.agent = agent.id;
        field.value = subagentDrafts.get(agent.id) || "";
      }
      root.classList.toggle("finished", !running);
      field.disabled = !running || root.classList.contains("sending");
      field.placeholder = running ? t("subagentWritePlaceholder") : "";
      field.setAttribute("aria-label", t("subagentWritePlaceholder"));
      const button = root.querySelector("button");
      button.disabled = !running;
      button.title = t("subagentWriteSend");
      button.lastElementChild.textContent = t("splitSend");
      root.querySelector(".subagent-compose-note").textContent = t(running ? "subagentWriteHelp" : "subagentWriteFinished");
    },
    /* What the field of a subagent holds, in every panel that shows it. */
    fill(agent, text) {
      if (text) subagentDrafts.set(agent, text);
      else subagentDrafts.delete(agent);
      for (const root of document.querySelectorAll(".subagent-compose"))
        if (root.dataset.agent === agent) root.querySelector("textarea").value = text;
    },
    async send(root) {
      const field = root?.querySelector("textarea"), agent = root?.dataset.agent, text = field?.value.trim();
      if (!text || !agent || !state.current || field.disabled) return;
      root.classList.add("sending");
      field.disabled = true;
      try {
        const result = await rpc("subagent_send", { id: state.current.id, subagent_id: agent, text });
        if (result?.ok) subagentWrite.fill(agent, "");
        else toast(t("subagentWriteTooLate"), true);
      } catch (error) {
        toast(error.message, true);
      } finally {
        root.classList.remove("sending");
        field.disabled = state.current?.subagents?.[agent]?.status !== "running";
        if (!field.disabled) field.focus();
      }
    },
    async take(button) {
      const agent = button.dataset.agent;
      const result = await rpc("subagent_take", { id: state.current.id, subagent_id: agent, message_id: button.dataset.id });
      if (!result?.ok) {
        toast(t("subagentTakeTooLate"), true);
        return;
      }
      const typed = (subagentDrafts.get(agent) || "").replace(/\s+$/, "");
      subagentWrite.fill(agent, typed ? typed + "\n\n" + result.text : result.text);
      toast(t("steeringTaken"));
    },
  };
  /* A subagent's transcript comes when it is first shown (sim_gui/page_view.py), and is kept up to
     date with the chat from then on. */
  const transcriptsAsked = new Map();
  function agentTranscript(agent) {
    const chat = state.current?.id, key = chat + " " + agent.id;
    if (!transcriptsAsked.has(key))
      transcriptsAsked.set(key, rpc("subagent_messages", { id: chat, subagent_id: agent.id }).then((messages) => {
        const { current } = state, own = current?.id === chat && current.subagents?.[agent.id];
        transcriptsAsked.delete(key);
        if (!own || own.messages) return;
        state.current = { ...current, subagents: { ...current.subagents, [agent.id]: { ...own, messages } } };
        queueRender();
      }).catch((error) => {
        toast(error.message, true);
        setTimeout(() => transcriptsAsked.delete(key), 5000); // not again with every piece of an answer
      }));
    return transcriptsAsked.get(key);
  }
  /* Before a subagent is shown: its transcript, so it opens with it; not longer than a moment. */
  async function agentReady(id) {
    const agent = state.current?.subagents?.[id];
    if (agent && !agent.messages) await Promise.race([agentTranscript(agent), new Promise((done) => setTimeout(done, 200))]);
  }
  function renderSubagents(container = $("#details-content"), surface = false) {
    const agents = Object.values(state.current?.subagents || {});
    const selected = surface ? state.surfaceAgent : state.selectedSubagent;
    if (!agents.length) {
      const on = !!state.settings.subagents_enabled;
      setMarkup(
        container,
        panelEmpty("agents", t("noSubagents"), t(on ? "noSubagentsHelp" : "subagentsOffHelp"),
          on ? "" : `<button class="btn" data-action="settings" data-tab="subagents">${icon("settings")}${escape(t("subagentsSettings"))}</button>`),
      );
      return;
    }
    const agent = agents.find(item => item.id === selected) || agents[0];
    if (!surface) state.selectedSubagent = agent.id;
    if (!container.querySelector(".subagent-panel")) {
      container.innerHTML =
        '<section class="subagent-panel"><div class="subagent-selector"></div><div class="subagent-header"></div><div class="subagent-messages"></div>' +
        subagentWrite.markup() + '</section>';
      container._markup = null;
    }
    setMarkup(
      container.querySelector(".subagent-selector"),
      (surface ? [] : agents)
        .map(
          (item) =>
            `<button class="agent-chip ${item.id === agent.id ? "active" : ""}" aria-pressed="${item.id === agent.id}" data-action="select-subagent" data-id="${escape(item.id)}">${icon("agents")}${escape(item.name)}</button>`,
        )
        .join(""),
    );
    // Each part by itself: its figures change all the time, and the task (which may be scrolled) and
    // the buttons (which may be pressed at that moment) stay the same elements.
    const header = container.querySelector(".subagent-header");
    if (!header.firstElementChild)
      header.innerHTML = '<div class="subagent-title"></div><div class="subagent-figures"></div><p class="subagent-task"></p><div class="subagent-buttons"></div>';
    setMarkup(header.children[0],
      `<div><strong>${escape(agent.name)}</strong><span class="tool-state ${escape(agent.status)}">${escape(t(agent.status === "running" ? "working" : agent.status))}</span></div><small>${escape(agent.agent || "")}</small>`);
    setMarkup(header.children[1], subagentStats(agent));
    setMarkup(header.children[2], escape(agent.task || ""));
    setMarkup(header.children[3], subagentActions(agent));
    const scroll = container.querySelector(".subagent-messages"), tail = Tail.of(scroll);
    if (scroll.dataset.agent !== agent.id) {
      scroll.dataset.agent = agent.id;
      header.children[2].scrollTop = 0;
      tail.on = true; // another subagent's transcript is read from its end
    }
    if (!agent.messages) agentTranscript(agent);
    container.querySelector(".subagent-messages").dataset.waiting = agent.messages ? "" : t("loading");
    transcript.update(
      container.querySelector(".subagent-messages"),
      subagentWrite.messages(agent),
      { id: state.current.id, name: agent.name, agent: agent.id, writable: subagentWrite.on(agent) },
    );
    subagentWrite.update(container.querySelector(".subagent-compose"), agent);
    tail.follow();
  }

  /* The files of a list, those of this chat first and the others under a line of their own; whose a file is stands with it. */
  function byWhom(files, draw) {
    const mine = files.filter((file) => file.whose === "own"), others = files.filter((file) => file.whose && file.whose !== "own");
    const head = (words, count) => `<div class="change-group">${escape(t(words))} <b>${formatNumber(count)}</b></div>`;
    if (!others.length) return files.map(draw).join("");
    return (mine.length ? head("whoseThis", mine.length) + mine.map(draw).join("") : "") + head("whoseOther", others.length) + others.map(draw).join("");
  }
  const whoseWords = (file) => {
    const title = (chat) => chat.title || t("untitled");
    return file.whose === "chat" ? `<span class="change-whose">${escape(filled("whoseChat", { title: title(file.by) }))}</span>` : file.whose === "other" ? `<span class="change-whose you">${escape(t("whoseYou"))}</span>`
      : file.also ? `<span class="change-whose">${escape(filled("whoseAlso", { title: title(file.also) }))}</span>` : "";
  };
  function changeRows(changes) {
    const whole = changes;
    changes = { ...changes, ...ownChanges(changes), files: changes.files };
    return `<div class="change-metrics"><div><strong class="added">+${changes.added || 0}</strong><span>${escape(t("lines"))}</span><strong class="removed">−${changes.removed || 0}</strong></div><div><strong class="added">+${changes.chars_added || 0}</strong><span>${escape(t("chars"))}</span><strong class="removed">−${changes.chars_removed || 0}</strong></div></div><p class="change-hint">${escape(t("sessionChangesHint"))}</p>${changes.limited ? `<p class="change-hint">${escape(t("changesLimited"))}</p>` : ""}${changes.files?.length ? byWhom(whole.files, (file) => `<button class="change-file" data-action="open-session-diff" data-path="${escape(file.path)}"><span class="change-file-name">${icon(changeIcon(file))}<span>${escape(file.path)}</span>${locksPage.badge(locksPage.closed(file.path))}<b class="file-status">${escape(file.status)}</b></span>${whoseWords(file)}${fileLook.sized(file) ? `<span class="change-file-stats">${fileLook.sizes(file)}</span>` : `<span class="change-file-stats"><span class="added">+${file.added || 0}</span><span class="removed">−${file.removed || 0}</span><span>${escape(t("lines"))}</span><span class="added">+${file.chars_added || 0}</span><span class="removed">−${file.chars_removed || 0}</span><span>${escape(t("chars"))}</span></span><small>${escape(t("oldSize"))}: ${fileSize(file.old_bytes)} ${Way.arrow()} ${escape(t("newSize"))}: ${fileSize(file.new_bytes)}</small>`}</button>`) : panelEmpty("check", t("noSessionChanges"), "")}`;
  }

  /* The chat in the middle again, in place of the browser, the console, a subagent or a page of its own. */
  function showChat() {
    state.surfaceAgent = null;
    leaveTabs();
    state.surfaceExtension = null;
    renderConversation();
  }
  function renderConversation() {
    const session = state.current;
    ownKeys.visit(session?.id);
    const hasMessages = !!session?.messages?.length;
    renderSourcesTab();
    $("#welcome").classList.toggle("hidden", hasMessages);
    $("#suggestions").classList.toggle("hidden", hasMessages);
    $("#welcome-bottom").classList.toggle("hidden", hasMessages);
    $("#messages").classList.toggle("hidden", !hasMessages);
    $("#session-topline").classList.toggle("hidden", !session);
    $("#terminal-open").hidden = state.settings.terminal_enabled === false;
    locksPage.refresh();
    setMarkup($("#lock-chips"), session ? locksPage.chips(session) : "");
    const archived = $("#archive-chip");
    if (!session?.archived && archived === document.activeElement) $("#prompt").focus();
    archived.hidden = !session?.archived;
    if (session?.archived) setMarkup(archived, `${icon("archive")}<span>${escape(t("chatArchived"))}</span><b>${escape(t("noteBack"))}</b>`);
    renderFolderChip();
    if (session) {
      $("#session-title").textContent = session.title || t("untitled");
      $("#session-title").title = session.title || "";
      $("#session-subtitle").textContent =
        Way.dots(folderName(session.project), session.worktree ? "⎇ " + session.worktree.branch : "", dateLabel(session.created),
          session.description);
      transcript.update($("#messages"), session.messages, {
        id: session.id,
        name: "Workroom Agent",
        editable: !isRunning(),
        forkable: true,
        bookmarks: true,
        speech: !!state.settings.speech_enabled,
        speaking: speech.active(),
        regenerate: true,
        variants: true,
        continuation: session.messages.at(-1)?.id,
        retry: session.retry?.message,
      });
    } else $("#messages").replaceChildren();
    renderChangeCard();
    renderAgentTray();
    const surface = !!state.current?.subagents?.[state.surfaceAgent];
    const browser = !surface && !!state.surfaceBrowser && !!state.current;
    const changes = !surface && !browser && !!state.surfaceChanges && !!state.changesTab && !!state.current;
    const files = !surface && !browser && !changes && !!state.surfaceFiles && !!state.filesTab && !!currentProject();
    // The console needs no chat yet: a new chat's console waits for its first message.
    const terminal = !surface && !browser && !changes && !files && !!state.surfaceTerminal && !!state.terminalTab
      && state.settings.terminal_enabled !== false;
    const study = !surface && !browser && !changes && !files && !terminal && studyShown();
    const extension = !surface && !browser && !changes && !files && !terminal && !study ? extensionSurface() : null;
    $("#conversation").classList.toggle("files-surface", files);
    $("#files-tab-content").classList.toggle("hidden", !files);
    files ? filesPage.mount($("#files-tab-content")) : filesPage.left();
    $("#conversation").classList.toggle("study-surface", study);
    $("#study-tab-content").classList.toggle("hidden", !study);
    if (study) studyPage.mount($("#study-tab-content"));
    $("#conversation").classList.toggle("terminal-surface", terminal);
    $("#terminal-tab-content").classList.toggle("hidden", !terminal);
    if (terminal) terminalPage.mount($("#terminal-tab-content"));
    $("#conversation").classList.toggle("agent-surface", surface);
    $("#conversation").classList.toggle("browser-surface", browser);
    $("#conversation").classList.toggle("changes-surface", changes);
    $("#conversation").classList.toggle("extension-surface", !!extension);
    $("#agent-tab-content").classList.toggle("hidden", !surface);
    $("#browser-tab-content").classList.toggle("hidden", !browser);
    $("#changes-tab-content").classList.toggle("hidden", !changes);
    $("#extension-tab-content").classList.toggle("hidden", !extension);
    if (changes) renderChangesPage();
    if (surface) renderSubagents($("#agent-tab-content"), true);
    if (browser) browserPage.mount($("#browser-tab-content"));
    else browserPage.stop();
    if (extension) extensionBlocks.mount($("#extension-tab-content"), "tab", { server: () => server.metrics }, extension);
    if (state.details && state.tab === "extensions" && !state.openFile) renderExtensionPanel($("#details-content"));
    if (state.details && state.tab === "activity" && !state.openFile) renderActivity();
    renderPinned();
    workbench.renderOutline();
    if (state.split?.kind === "agent") split.render();
    if (state.details && state.tab === "subagents") renderSubagents();
    renderProject();
    renderComposer();
    follow.follow();
  }

  /* The question a press on its card answers: the one the card shows. */
  function pressedQuestion(button) {
    const card = button.closest("#question"), question = state.current?.question;
    return card && question && card.dataset.id === question.id ? question : null;
  }
  /* A button that asks to be pressed again, in words that stand on it: true for the press that agrees. For a second it takes
     none: that would be the end of a double click, by someone who has read nothing. */
  function sure(button, words, help = "") {
    if (button.ariaDisabled) return false;
    if (button._asked) {
      button._asked();
      return true;
    }
    const { innerHTML, title, ariaLabel } = button;
    Object.assign(button, { innerHTML: `<span>${escape(words)}</span>`, title: help, ariaLabel: null, ariaDisabled: "true" });
    button.classList.add("armed");
    setTimeout(() => { button.ariaDisabled = null; }, Aim.WAIT);
    const over = setTimeout(() => button._asked(), 5000);
    button._asked = () => {
      clearTimeout(over);
      Object.assign(button, { innerHTML, title, ariaLabel, _asked: null });
      button.classList.remove("armed");
    };
    return false;
  }
  /* What is asked is there to be read: for its first second a card that has come takes no answer, from the mouse or a key.
     Who writes into it has read it. The keyboard goes through its buttons all the while: Tab would pass the card by. */
  function unread(card) {
    const buttons = [...card.querySelectorAll("button:enabled")];
    for (const button of buttons) button.ariaDisabled = "true";
    card.oninput = () => { for (const button of buttons) button.ariaDisabled = null; };
    setTimeout(card.oninput, Aim.WAIT);
  }
  $("#question").addEventListener("click", (event) => {
    if (!event.target.closest('button[aria-disabled="true"]')) return;
    event.preventDefault();
    event.stopImmediatePropagation();
  }, true);

  function renderQuestion() {
    const question = state.current?.question;
    const target = $("#question");
    const shown = !target.classList.contains("hidden");
    target.classList.toggle("hidden", !question);
    $("#conversation").classList.toggle("asking", !!question);
    const other = target.dataset.id !== (question?.id || "");
    target.dataset.id = question?.id || "";
    if (question && other) {
      drawQuestion(target, question);
      unread(target);
    }
    if (shown !== !!question) resizePrompt(); // the message box keeps to a line while a card waits (short windows)
    else if (other) renderComposer(); // the keys of this card
    serverCard.render();
    waitingElsewhere();
  }
  function drawQuestion(target, question) {
    if (question.kind === "hunks") {
      renderHunks(target, question);
      return;
    }
    if (question.brief) {
      // Deep research's brief: a card of its own, answered with Start, a depth or changes.
      research.brief(target, question);
      renderDeadline();
      return;
    }
    const isText = question.kind === "text";
    // A local address (the agent's internet tools): always allowed from here, in Settings -> Permissions.
    const always = question.local_address
      ? `<button class="btn" data-action="allow-local-always">${escape(t("allowAddressAlways"))}</button>`
      // A tool its server changed asks about the change, not about rules for the tool.
      : question.mcp && question.purpose !== "mcp_change" ? `<button class="btn" data-action="allow-always" data-scope="tool">${escape(t("allowTool"))}</button><button class="btn" data-action="allow-always" data-scope="call">${escape(t("allowCall"))}</button>`
      // The user's other machines ask in full access too, until this is pressed: once for a machine.
      : question.devices?.length ? `<button class="btn" data-action="answer" data-value="t">${escape(t("devicesTrustHere"))}</button>` : "";
    // The engine writes approvals for a console, in the interface's language; the worker sends the
    // facts apart from the key legend, whose lines become the buttons' tips.
    const view = isText ? null : question.view;
    const tip = (key) => view?.options?.[key] ? ` title="${escape(view.options[key])}"` : "";
    // The reason of a refusal ("Deny with a reason") is the app's own question, not the agent's.
    const reason = isText && question.purpose === "deny_reason";
    // The last rows of an MCP call's card are its arguments: each whole, with its lines kept.
    const argsFrom = view ? view.rows.length - (view.args || 0) : 0;
    // An edit's change, or what an MCP server changed in a tool: each line as it is, those added and taken away in their colours.
    const changed = (lines) => `<pre class="question-diff">${changeLines.markup(lines)}</pre>`;
    const body = view
      ? (view.rows.length ? `<dl class="question-facts">${view.rows.map(([key, value], index) =>
          `<div${index >= argsFrom ? ` class="question-arg${question.purpose === "lock_add" ? " whole" : ""}"` : ""}><dt>${escape(Way.text(key))}</dt><dd${key === "$" ? ' class="question-command"' : ""}>${/^watch/.test(question.purpose || "") && key !== "$" ? WatchersPage.whole(value, { t, escape }) : escape(value)}</dd></div>`).join("")}</dl>` : "") +
        // A plan to approve is shown as it is written: its lists, its code, every line in its place.
        (question.plan ? `<div class="question-plan markdown">${safeMarkdown(question.plan)}</div>` : "") +
        (view.diff?.length ? changed(view.diff) : "") +
        view.notes.map((note) => `<p>${escape(Way.text(note))}</p>`).join("") +
        // What an MCP server changed in a tool since it was allowed: was (−) and is now (+).
        (question.change_lines?.length ? changed(question.change_lines) : "")
      : escape(reason ? t("denyReasonAsk") : question.message);
    // What the agent says the command is for: a line above the command, which stays the main thing.
    const purpose = !isText ? Transcript.commandPurpose(question.call) : "";
    const said = purpose ? `<p class="question-purpose">${icon("chat")}<span>${escape(t("commandPurpose").replace("{text}", purpose))}</span></p>` : "";
    // Why the main agent passed a subagent's question or approval on to the user.
    const note = question.note ? `<p class="question-note">${icon("agents")} ${escape(t("parentLeftToYou"))}: ${escape(question.note)}</p>` : "";
    const deadline = question.deadline ? `<p class="question-deadline">${icon("clock")}<span></span></p>` : "";
    // Answers the agent offered: one click sends one; the field below still takes any other.
    const choices = isText && question.options?.length
      ? `<div class="question-options" role="group" aria-label="${escape(t("questionOptions"))}">${question.options.map((option, index) =>
        `<button class="btn question-option" data-action="answer" data-value="option" data-index="${index}"><kbd>${index + 1}</kbd><span>${escape(option)}</span></button>`).join("")}</div>`
      : "";
    // A typed question's second button sends no answer: the agent goes on by itself (a guard's card
    // then does what it does when nobody answers in time), a refusal goes without its reason.
    const skip = reason ? `<button class="btn" data-action="answer" data-value="">${escape(t("denyNoReason"))}</button>`
      : `<button class="btn" data-action="answer" data-value="" title="${escape(t(question.source ? "questionSkipGuardHelp" : "questionSkipHelp"))}">${escape(t("questionSkip"))}</button>`;
    // A closed file, or a way out of a closed project (locks.js): its own buttons, and a warning's look
    // when the agent tries again.
    const locked = isText ? null : locksPage.card(question);
    target.classList.toggle("question-warn", locked?.tone === "warn");
    target.classList.toggle("question-words", question.purpose === "chat_talk"); // a message to a chat is read, not run
    target.innerHTML = `<div class="question-header">${icon(locked?.icon || (isText && !reason ? "chat" : "shield"))}${escape(reason ? t("denyReason") : question.shown ? filled("shownAsks", { name: question.shown_name || "" }) : question.purpose === "mcp_change" && question.mcp ? t("mcpChanged").replace("{name}", `${question.mcp.server} / ${question.mcp.tool}`) : view?.title ? Way.apart(Way.text(view.title)) : t(isText ? "agentQuestion" : "question"))}${question.subagent_name ? `<span class="question-agent">${icon("agents")}${escape(question.subagent_name)}</span>` : ""}</div>${note}${said}<div class="question-body${view ? " facts" : ""}">${body}</div>${question.picture ? `<img class="question-picture" src="${escape(question.picture)}" alt="${escape(t("shownPicture"))}">` : ""}${deadline}${choices}<div class="question-actions">${locked ? locked.actions : isText ? (question.shown && question.options ? "" : `<input class="question-input" id="question-answer"${["password", "card"].includes(question.secret) ? ' type="password" autocomplete="off"' : ""} placeholder="${escape(t(reason ? "denyReasonPlaceholder" : choices ? "answerOwnPlaceholder" : "answerPlaceholder"))}"><button class="btn primary" data-action="answer" data-value="text">${escape(t(reason ? "denyAction" : "answer"))}</button>`) + `${question.shown && !question.options?.includes(t("shownStop")) ? `<button class="btn" data-action="shown-stop" data-id="${escape(question.shown)}">${icon("stop")}${escape(t("shownStop"))}</button>` : ""}${question.on_page && state.settings.point_edit ? `<button class="btn" data-action="point-show">${icon("cursor")}${escape(t("pointShow"))}</button>` : ""}${screenAsk.answerButton(question)}${question.shown ? "" : skip}` : `<button class="btn primary" data-action="answer" data-value="y"${tip("y")}>${escape(t(question.purpose === "chat_talk" ? "talkSend" : "approve"))}</button>${suchUntilEnd(question)}${question.kind === "tool_confirm" || view?.options?.a || /\ba \/ allowed\b|\na —|\na \/|\na \/ allowed/.test(question.message) ? `<button class="btn" data-action="answer" data-value="a"${aCommand(question) ? ` title="${escape(t("askAllowAny"))}"` : tip("a")}>${escape(["mcp_change", "chat_talk"].includes(question.purpose) && view?.options?.a ? view.options.a 
        // A security program's card in a scheme: a yes holds for the whole run, whichever of its chats asks.
        : t(question.kind === "program" && (state.current.scheme_block || state.current.scheme_helper) ? "allowScheme" : aCommand(question) ? "cardAnyUntilEnd" : "allowSession"))}</button>` : ""}${always}${lastingRows(question).length ? `<button class="btn" data-action="always-menu">${escape(t("cardAlways"))}</button>` : ""}<button class="btn" data-action="answer" data-value="n"${tip("n")}>${escape(t("denyAction"))}</button><button class="btn" data-action="answer" data-value="r"${tip("r")}>${escape(t("denyReason"))}</button>${denyRules(question).length ? `<button class="btn deny-always" data-action="deny-always-menu">${icon("lock")}${escape(t("denyAlways"))}</button>` : ""}`}</div>`;
    if (!isText) showPlace(target, question);
    if (reason && whyNot) $("#question-answer").focus();
    whyNot = false;
    renderDeadline();
  }
  /* Where a click on another device's screen goes. The picture is in the transcript of whoever asks: the chat or a subagent. */
  async function showPlace(target, question) {
    if (question.subagent_id) await agentReady(question.subagent_id);
    if (target.dataset.id !== question.id || !state.current) return;
    const asks = question.subagent_id ? state.current.subagents?.[question.subagent_id] : state.current;
    const near = transcript.closeUp(state.current.id, asks?.messages, question.call);
    if (near) target.querySelector(".question-diff, .question-actions").before(near);
  }

  /* A file change hunk by hunk (Settings -> Agent): each one accepted or rejected, then written as
     chosen. Every hunk starts accepted; the note goes to the agent with the answer. */
  function renderHunks(target, question) {
    const data = question.hunks || {};
    const items = data.items || [];
    const lines = (hunk) => changeLines.markup([...hunk.lines, ...(hunk.cut ? [`… (+${hunk.cut})`] : [])]);
    target.innerHTML =
      `<div class="question-header">${icon("diff")}${escape(t("hunkTitle"))}${question.subagent_name ? `<span class="question-agent">${icon("agents")}${escape(question.subagent_name)}</span>` : ""}</div>` +
      `<div class="hunk-file"><code title="${escape(data.path || "")}">${escape(data.path || "")}</code>${data.new_file ? `<em>${escape(t("hunkNewFile"))}</em>` : ""}<small>${escape(t("hunkCount").replace("{count}", items.length))}</small></div>` +
      `<div class="hunk-list">${items.map((hunk, index) =>
        `<section class="hunk on" data-hunk="${index}"><label class="hunk-head"><input type="checkbox" data-hunk-check="${index}" checked>` +
        `<strong>${escape(t("hunkNumber").replace("{number}", index + 1))}</strong><small title="${escape(hunk.header)}">${escape(changeLines.place(hunk.header))}</small>` +
        `<span><b class="added">+${hunk.added}</b> <b class="removed">−${hunk.removed}</b></span></label>` +
        `<pre class="file-preview hunk-diff">${lines(hunk)}</pre></section>`).join("")}</div>` +
      `<input class="question-input" id="hunk-note" placeholder="${escape(t("hunkNotePlaceholder"))}">` +
      `<div class="question-actions"><button class="btn primary" data-action="hunks-apply">${escape(t("hunkApply").replace("{count}", items.length).replace("{total}", items.length))}</button>` +
      `<button class="btn" data-action="hunks-all" data-value="1">${escape(t("hunkAcceptAll"))}</button>` +
      `<button class="btn" data-action="hunks-all" data-value="0">${escape(t("hunkRejectAll"))}</button></div>`;
    target.querySelectorAll("[data-hunk-check]").forEach((box) => box.addEventListener("change", () => hunkCount(target)));
    renderDeadline();
  }
  function hunkCount(target) {
    const boxes = [...target.querySelectorAll("[data-hunk-check]")];
    for (const box of boxes) box.closest(".hunk").classList.toggle("on", box.checked);
    const chosen = boxes.filter((box) => box.checked).length;
    const apply = target.querySelector('[data-action="hunks-apply"]');
    if (apply) apply.textContent = t("hunkApply").replace("{count}", chosen).replace("{total}", boxes.length);
  }
  async function answerHunks(accept) {
    const question = state.current?.question;
    if (!question || question.kind !== "hunks") return;
    const note = $("#hunk-note")?.value.trim() || "";
    await rpc("answer", { id: state.current.id, question_id: question.id, value: JSON.stringify({ accept, note }) });
  }

  /* The keys of a card that waits, while nothing is written: what they do is said under the message. */
  let wroteAt = -Infinity; // when a key was last pressed in the message with something written in it
  const cardButton = (value) => $("#prompt").value ? null : $(`#question:not(.hidden) .btn.primary[data-action="answer"][data-value="y"]`) && $(`#question .btn[data-action="answer"][data-value="${value}"]`);
  function cardHint() {
    const keys = { approve: controls.shortcutOf("approve"), refuse: controls.shortcutOf("refuse"), send: controls.shortcutsOf("send", false) };
    return cardButton("y") ? t("cardHint").split(" · ").map((part) => part.replace(/\{(\w+)\}/, (_, name) => keys[name] || "\0")).filter((part) => !part.includes("\0")).join(" · ") : "";
  }
  const aCommand = (question) => question.kind === "tool_confirm" && ["run_command", "terminal_run"].includes(question.call?.name);
  /* "npm run * until the chat ends": this program with anything after it, in this chat alone, or this very command where no pattern can hold.
     Which one it is the engine says (command_split.py), never the page. */
  function suchUntilEnd(question) {
    const call = question.call || {}, rule = (call.allow || []).join(", ");
    if (!aCommand(question) || question.same_call || !(rule || call.same)) return "";
    const whole = rule ? `${t("askAllowSuch")}: ${rule}` : t("askAllowThis");
    const words = rule ? escape(t("cardUntilEnd")).replace("{rule}", () => `<code dir="ltr">${escape(rule)}</code>`) : escape(t("cardThisUntilEnd"));
    return `<button class="btn until-end" data-action="allow-here" title="${escape(whole)}" aria-label="${escape(whole)}">${words}</button>`;
  }

  /* "Always…": what may be allowed for good, [where, icon, its words, what that is]. The engine said it with the card: nothing that takes
     away or speaks to another computer is among it. It is kept in Settings -> Permissions, and taken away there. */
  function lastingRows(question) {
    const call = question.call || {}, folder = state.current.worktree?.project || state.current.project, rule = (call.always || []).join(", ");
    if (question.kind !== "tool_confirm" || question.same_call) return [];
    const words = (key, what) => escape(filled(key, { project: folderName(folder) })).replace("{rule}", () => `<code dir="ltr">${escape(what)}</code>`);
    const [file, around] = isTemporary(folder) ? [] : call.files || [], help = t(call.always?.some((one) => one.endsWith(" *")) ? "alwaysAnyKeys" : "alwaysExact");
    return [rule && !isTemporary(folder) && ["project", "check", words("alwaysInProject", rule), help], rule && ["everywhere", "check", words("alwaysAnywhere", rule), help],
      call.looks && ["looks", "eye", escape(t("alwaysLooks")), t("alwaysLooksHelp")],
      file && ["file", "files", words("alwaysInProject", file), t("alwaysFile")], around && ["folder", "folder", words("alwaysInProject", around), t("alwaysFolder")]].filter(Boolean);
  }

  /* "Deny always" on an approval card: the tool, commands starting the same way, or this file. */
  function denyRules(question) {
    const rows = [];
    const call = question.call || null;
    if (question.mcp?.server && question.mcp?.tool)
      rows.push([`mcp__${question.mcp.server}__${question.mcp.tool}`, t("denyAlwaysTool").replace("{name}", question.mcp.tool)]);
    if (call?.name) {
      const args = call.args || {};
      const command = String(args.cmd_command || args.command || "").trim();
      // What the line runs, said plainly by the engine: a rule made of it holds for this very command.
      if (["run_command", "terminal_run"].includes(call.name) && command)
        for (const prefix of call.deny || [command.split(/\s+/).slice(0, 2).join(" ")])
          rows.push([`run_command(${prefix}*)`, t("denyAlwaysCommand").replace("{prefix}", prefix)]);
      const path = args.path || args.file_path;
      if (path) rows.push([`${call.name}(${path})`, t("denyAlwaysPath").replace("{path}", path)]);
      if (!question.mcp) rows.push([call.name, t("denyAlwaysTool").replace("{name}", call.name)]);
    }
    return rows;
  }

  function queueRender() {
    if (renderQueued) return;
    renderQueued = true;
    const interval = 1000 / (state.settings.render_fps || 30);
    setTimeout(() => requestAnimationFrame(timestamp => {
      renderQueued = false;
      lastFrame = timestamp;
      renderConversation();
    }), Math.max(0, interval - (performance.now() - lastFrame)));
  }

  /* The model a chat goes on with: its own while the app works with the server it was chosen on
     (bridge.py kept_model), else the one in Settings. A scheme's block keeps the one it was given. */
  function chatModel(session) {
    const options = session.options || {}, main = state.settings.model || "";
    if (options.model_profile) return options.model || main;
    const row = connections.of(session), { picked } = session;
    if (row && picked?.connection === row.id && picked.model) return picked.model;
    if (row && options.connection && options.connection !== row.id) return row.model;
    const before = options.ollama_host, host = row?.host ?? state.settings.ollama_host;
    const local = (url) => /^https?:\/\/(localhost|127\.|\[::1\])/i.test(String(url || ""));
    const same = !before || before === host || originOf(before) === originOf(host) || (local(before) && local(host));
    return (same && !options.fallback_profile && options.model) || (row?.model ?? main);
  }

  /* New settings, however they came (saved here, a profile, an import, a switch flipped elsewhere). The
     app-wide mode and model are for new chats: the open chat keeps its own, or a save of the theme alone
     would quietly give full access to a chat that asks. A chat not begun yet keeps what was chosen in
     it, and takes an app-wide one only when that very setting changed. */
  function takeSettings(settings) {
    const before = state.settings, own = state.current?.options || {};
    const place = () => connections.current() || { host: state.settings.ollama_host, model: state.settings.model || "" };
    const model = state.current ? chatModel(state.current) : "", was = place();
    state.settings = settings;
    const now = place(), moved = was.id !== now.id || was.host !== now.host; // a server knows its own models only
    if (state.current ? moved || state.model === model : moved || was.model !== now.model)
      state.model = state.current ? chatModel(state.current) : now.model || "";
    if (!own.permission_mode && before.permission_mode !== settings.permission_mode) state.permission = settings.permission_mode;
  }

  /* What was typed while another chat was being opened (before: the message's text at its start). */
  function typedSince(before) {
    const typed = $("#prompt").value;
    return typed === before ? "" : typed.startsWith(before) ? typed.slice(before.length) : typed;
  }
  function typeOn(extra) {
    if (!extra) return;
    $("#prompt").value += extra;
    $("#prompt").dispatchEvent(new Event("input", { bubbles: true })); // the command list, the size, the draft
  }

  /* The chat being loaded: its id and the field's text when it was chosen. What is typed since is
     for that chat; the field still belongs to the one being left. */
  let opening = null;
  /* Another chat is chosen before that one came: what was typed for it joins its draft. */
  function leaveOpening() {
    if (!opening) return;
    const { id, before } = opening, extra = typedSince(before);
    opening = null;
    if (!extra) return;
    $("#prompt").value = before;
    keepDraft(id, (state.drafts[id]?.text || "") + extra);
  }

  /* The project's folder may have been renamed since, or its disk unplugged: the chat's head says so, with a way to show where it is. */
  function renderFolderChip() {
    const chip = $("#folder-chip"), lost = state.folderGone?.id === state.current?.id && state.folderGone;
    if (!lost && chip === document.activeElement) $("#prompt").focus();
    chip.hidden = !lost;
    if (!lost) return;
    chip.title = t(lost.taken ? "folderTaken" : lost.now ? "folderFound" : "folderGone").replace("{path}", () => Way.apart(lost.path)).replace("{now}", () => Way.apart(lost.now));
    setMarkup(chip, `${icon("folder")}<span>${escape(t(lost.taken ? "folderTakenChip" : "folderGoneChip"))}</span>` +
      `<b>${escape(lost.now ? t(lost.taken ? "folderTakenHere" : "folderGoneHere").replace("{name}", () => Way.apart(basename(lost.now))) : t("folderGoneShow"))}</b>`);
  }
  async function lookForFolder() {
    const session = state.current;
    if (!session || session.temporary) return;
    const lost = await rpc("folder_there", { id: session.id }).catch(() => null);
    if (state.current?.id !== session.id) return;
    state.folderGone = lost?.path ? { id: session.id, ...lost } : null;
    renderFolderChip();
  }
  /* found: the place the app sees it in; without one the user is asked where it is. */
  async function folderMoved(found = "") {
    const session = state.current, lost = state.folderGone?.id === session?.id ? state.folderGone : { id: session?.id, path: session?.worktree?.project || currentProject() };
    if (!lost.id || !lost.path) return;
    const done = await rpc("folder_moved", { id: lost.id, ...(found ? { folder: found } : { title: t("folderMovedPick").replace("{name}", () => basename(lost.path)) }) });
    if (!done) return;
    state.folderGone = null;
    const said = Way.text(t("folderGone").split("{path}")[0]); // what was said of the old place is so no longer
    for (const row of [...$("#toasts").children]) if (row._text?.startsWith(said)) row.remove();
    state.sessions = done.sessions;
    state.folder = "";
    state.git = null;
    if (state.current?.id === lost.id) await selectSession(lost.id);
    renderSidebar();
    if (state.details) refreshDetails();
    toast(t("folderMovedDone").replace("{path}", () => done.folder).replace("{count}", done.chats));
  }

  async function selectSession(identifier) {
    closePopover();
    cancelPendingSend(false);
    settleSent();
    leaveOpening();
    saveDraft();
    // Text typed while the chat loads is for that chat: it stays, after the chat's own draft.
    const before = $("#prompt").value;
    const mine = opening = { id: identifier, before };
    // The chat beside becomes the main one, or the subagent beside belonged to the chat left.
    if (state.split && (state.split.kind === "agent" || state.split.id === identifier)) split.close();
    let session;
    try {
      session = await rpc("get_session", { id: identifier });
    } catch (error) {
      if (opening === mine) opening = null;
      throw error;
    }
    if (opening !== mine) return; // another chat was chosen meanwhile
    opening = null;
    const extra = typedSince(before);
    const listed = state.sessions.find((row) => row.id === identifier);
    if (listed) listed.unread = false; // seen now
    state.surfaceAgent = null;
    // The tabs of the browser, the changes and the console stay for the next chat, which opens on its conversation.
    leaveTabs();
    terminalPage.unmount();
    state.closedAgents = new Set();
    state.current = session;
    state.model = chatModel(session);
    state.permission =
      session.options.permission_mode || state.settings.permission_mode;
    restoreDraft();
    typeOn(extra);
    $("#messages").replaceChildren();
    renderSidebar();
    $(".session-row.active")?.scrollIntoView({ block: "nearest" }); // opened by a key or from the search, it may stand far down the list
    renderConversation();
    scrollToEnd();
    state.folder = "";
    state.git = null;
    if (state.details) refreshDetails();
    lookForFolder();
  }

  function scrollToEnd() {
    follow.start();
  }

  /* The chat follows its own end (tail.js). An empty chat shows the welcome from its top (the logo
     first), however short the window. */
  const scroller = $("#conversation-scroll");
  const follow = Tail.of(scroller, { main: true, skip: () => !$("#welcome").classList.contains("hidden") });
  let outlining = 0;
  const growth = new ResizeObserver(() => {
    follow.grown();
    // Messages that come near the view get their real heights: the marks beside the scrollbar follow.
    clearTimeout(outlining);
    outlining = setTimeout(workbench.renderOutline, 250);
  });
  growth.observe(scroller);
  growth.observe($("#messages"));
  growth.observe($("#change-card"));

  function draftKey() {
    return state.current?.id || "new:" + currentProject();
  }
  const pasted = new Map(); // draft key -> the pictures, files and marks given to that chat's message
  const things = (of) => ({ images: of?.images || [], files: of?.files || [], points: of?.points || [] });
  const holdsThings = (of = state) => Object.values(things(of)).some((items) => items.length);
  /* What two messages hold, made one: their pasted items, and their texts. */
  function joined(one, other) {
    const most = { images: MAX_IMAGES, files: MAX_FILES }, [first, then] = [things(one), things(other)];
    return Object.fromEntries(Object.keys(first).map((kind) => [kind, [...first[kind], ...then[kind]].slice(0, most[kind])]));
  }
  const under = (first, then) => (!first.trim() ? then : !then.trim() ? first : `${first.trimEnd()}\n\n${then.trimStart()}`);
  let shownDraft = null; // the draft key whose pasted items are in the composer now
  function saveDraft() {
    clearTimeout(draftTimer);
    const id = draftKey();
    // Pasted pictures and dropped files stay with the chat they were given to (in this window only:
    // they are not written anywhere), never going to the next chat opened.
    pasted.set(id, things(state));
    keepDraft(id, opening ? opening.before : $("#prompt").value, state.attachments);
  }
  /* The text a chat's message field holds, wherever that field is: the open chat's or the one beside. */
  function keepDraft(id, text, attachments = state.drafts[id]?.attachments || []) {
    const had = !!state.drafts[id]?.text?.trim(), words = codeBlocks.wordsOf(text);
    state.drafts[id] = { text, attachments, ...(words.length ? { words } : {}) };
    if (had !== !!text.trim()) renderSidebar();
    rpc("save_draft", { id, ...state.drafts[id] }).catch((error) => { if (!gone) toast(error.message, true); });
  }
  /* A message begun in a new chat follows the reader to the new chat of the folder or
     workspace they pick next, unless that one holds text of its own. Drafts of existing
     chats stay where they are. */
  const hasText = (draft) => !!draft?.text?.trim();
  function carryNewDraft(key) {
    const from = state.newDraftKey;
    if (state.current || !from || from === key) return;
    const goes = !hasText(state.drafts[key]) && hasText(state.drafts[from]);
    if (goes || shownDraft === from) tellLeft(state.drafts[from]?.attachments || []);
    // Pasted pictures and dropped files are not the folder's: they go along, unless that new chat
    // holds some of its own.
    if (holdsThings(pasted.get(from) || {}) && !holdsThings(pasted.get(key) || {})) {
      pasted.set(key, pasted.get(from));
      pasted.delete(from);
    }
    if (!goes) return;
    state.drafts[key] = { ...state.drafts[from], attachments: state.drafts[key]?.attachments || [] };
    // Attached files belong to the folder they were picked in, so only the text moves.
    state.drafts[from] = { text: "", attachments: state.drafts[from].attachments || [] };
    for (const id of [from, key]) rpc("save_draft", { id, ...state.drafts[id] }).catch(() => {});
  }
  /* They stay with what they were attached to, and the reader is told. */
  function tellLeft(files) {
    if (files.length) toast(filled("folderFilesStay", { names: listed(files.map((file) => basename(file.path))) }));
  }
  /* Another folder chosen in an open chat: a new chat there, with what stands in the message field after what that one held. */
  function moveOn() {
    leaveOpening();
    saveDraft();
    const from = draftKey(), key = "new:" + state.settings.default_project, { text, attachments } = state.drafts[from];
    if (text.trim() || holdsThings()) {
      pasted.set(key, joined(pasted.get(key), state));
      pasted.delete(from);
      keepDraft(key, under(state.drafts[key]?.text || "", text));
      keepDraft(from, "", attachments);
      state.newDraftKey = key; // it is this message that goes on, not one begun earlier in a new chat elsewhere
    }
    newSession(false);
    tellLeft(attachments);
  }
  /* A draft comes into its field; the ``` that were words in it are words again. */
  function draftInto(field, draft) {
    codeBlocks.meant(draft?.words);
    field.value = draft?.text || "";
  }
  function restoreDraft() {
    const key = draftKey();
    carryNewDraft(key);
    if (!state.current) state.newDraftKey = key;
    const draft = state.drafts[key];
    draftInto($("#prompt"), draft);
    state.attachments = draft?.attachments || [];
    if (key !== shownDraft) {
      Object.assign(state, things(pasted.get(key)));
      shownDraft = key;
    }
    resizePrompt();
  }

  /* A chat the app has made becomes the open one. The new chat a message was begun in (before: its draft key)
     keeps nothing of it: what is in the field now is for the chat that was made. */
  function enter(session, before) {
    if (!state.current) terminalPage.adopt(before, session.id);
    state.current = session;
    if (draftKey() !== before) {
      pasted.delete(before);
      keepDraft(before, "", []);
    }
    shownDraft = draftKey();
    saveDraft();
  }

  function newSession(save = true) {
    cancelPendingSend(false);
    settleSent();
    const loading = !!opening;
    leaveOpening();
    if (save) saveDraft();
    if (state.current || loading) rpc("show_session", { id: null }).catch(() => {});
    state.current = null;
    state.surfaceAgent = null;
    leaveTabs();
    state.closedAgents = new Set();
    state.archive = false;
    state.pickedConnection = ""; // what the model menu chose for the chat the next message makes
    state.model = state.settings.model || "";
    state.permission = state.settings.permission_mode;
    state.draftMode = {};
    restoreDraft();
    closePopover();
    renderSidebar();
    renderConversation();
    state.folder = "";
    state.git = null;
    if (state.details) refreshDetails();
    $("#prompt").focus();
  }

  /* A new chat starts where the reader is: same workspace, same folder. A message left
     unfinished in a new chat brings the reader back to it, in the folder it was written for. */
  async function startChat() {
    leaveOpening();
    saveDraft();
    const before = $("#prompt").value;
    const chat = state.current, own = chat?.temporary || isTemporary(chat?.project); // a temporary folder is that chat's alone: the new one gets another
    const folder = hasText(state.drafts[state.newDraftKey]) ? state.newDraftKey.slice(4) : own ? "" : chat?.project; // "": without a project
    if (folder != null) {
      try {
        state.settings = await (folder ? rpc("use_folder", { folder }) : rpc("use_temporary"));
      } catch (_) {
        // The folder was moved or deleted; a new chat simply starts from the default.
      }
    }
    const extra = typedSince(before);
    newSession(false);
    typeOn(extra);
  }

  async function chooseProject() {
    saveDraft();
    const path = await rpc("choose_project", { title: t("selectProject") });
    if (!path) return false;
    await useFolder(path);
    return true;
  }

  /* No path: a temporary folder. */
  async function useFolder(path) {
    const settings = await (path ? rpc("use_folder", { folder: path }) : rpc("use_temporary"));
    saveDraft(); // what was typed meanwhile: it goes along with the rest
    state.settings = settings;
    if (!state.current) restoreDraft();
    else if (!path || state.current.project !== state.settings.default_project) moveOn();
    state.folder = "";
    state.git = null;
    renderProject();
    if (state.details) refreshDetails();
  }

  /* Pictures for the model, pasted or dropped. Large ones are scaled to 2048 px so a 4K
     screenshot does not fill the context; a small thumbnail is kept for the chat. */
  const IMAGE_TYPES = new Set(["image/png", "image/jpeg", "image/webp", "image/gif"]);
  const MAX_IMAGES = 6;
  function readDataUrl(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result);
      reader.onerror = () => reject(reader.error);
      reader.readAsDataURL(file);
    });
  }
  function decodeImage(source) {
    return new Promise((resolve, reject) => {
      const image = new Image();
      image.onload = () => resolve(image);
      image.onerror = () => reject(new Error(t("imageUnreadable")));
      image.src = source;
    });
  }
  function scaled(image, side, type, quality) {
    const scale = Math.min(1, side / Math.max(image.naturalWidth, image.naturalHeight));
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(image.naturalWidth * scale));
    canvas.height = Math.max(1, Math.round(image.naturalHeight * scale));
    canvas.getContext("2d").drawImage(image, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL(type, quality);
  }
  async function addImages(files) {
    const pictures = [...files].filter((file) => IMAGE_TYPES.has(file.type));
    for (const file of pictures) {
      if (state.images.length >= MAX_IMAGES) {
        toast(t("tooManyImages"), true);
        break;
      }
      if (file.size > 25 * 2 ** 20) {
        toast(t("imageTooLarge"), true);
        continue;
      }
      try {
        const original = await readDataUrl(file);
        const image = await decodeImage(original);
        const large = Math.max(image.naturalWidth, image.naturalHeight) > 2048 || file.size > 4 * 2 ** 20;
        // A GIF keeps its frames only when sent as it is.
        const data = large && file.type !== "image/gif" ? scaled(image, 2048, file.type === "image/png" ? "image/png" : "image/jpeg", 0.9) : original;
        state.images.push({ name: file.name || "image.png", data, thumb: scaled(image, 320, "image/jpeg", 0.8) });
      } catch (error) {
        toast(error.message || t("imageUnreadable"), true);
      }
    }
    if (pictures.length && state.settings.vision_enabled === false) {
      state.settings = await rpc("save_settings", { vision_enabled: true });
      toast(t("visionEnabled"));
    }
    renderComposer();
    return pictures.length > 0;
  }
  /* A picture of the project, which the app has given an address to. */
  async function addPicture({ url, name }) {
    if (state.images.length >= MAX_IMAGES) throw new Error(t("tooManyImages"));
    const image = await decodeImage(url);
    state.images.push({ name, data: scaled(image, 2048, /\.jpe?g$/i.test(name) ? "image/jpeg" : "image/png", 0.92), thumb: scaled(image, 320, "image/jpeg", 0.8) });
    if (state.settings.vision_enabled === false) {
      state.settings = await rpc("save_settings", { vision_enabled: true });
      toast(t("visionEnabled"));
    }
  }
  /* Any other file dragged in or pasted, from any folder (a chat in a temporary folder takes a
     file from a large project too): the page reads it, and the app keeps a copy in the chat's
     own folder. A text file goes into the message; a large or binary one is a path the agent
     opens with its tools. */
  const MAX_FILES = 8, MAX_FILE_SIZE = 20 * 2 ** 20;
  /* "+42 lines · +820 characters", "−6 lines · −112 characters": what changed in one file. */
  function changedWords(file) {
    if (fileLook.sized(file)) return fileLook.sizes(file);
    const part = (cls, sign, lines = 0, chars = 0) =>
      `<span class="${cls}">${Way.ltr(sign + formatNumber(lines))} ${escape(counted("layerLines", lines))} · ${Way.ltr(sign + formatNumber(chars))} ${escape(counted("charsCount", chars))}</span>`;
    return part("added", "+", file.added, file.chars_added) + part("removed", "−", file.removed, file.chars_removed);
  }
  /* As much of a text as fits, up to a whole word. */
  const shortly = (text, most) => (text.length <= most ? text : (text.slice(0, text.lastIndexOf(" ", most)) || text.slice(0, most)).trimEnd() + "…");
  /* "1.5 MB"; sign: "+" or "−" before it, as with the counts of lines. An Arabic unit follows its number the way Arabic is read. */
  function fileSize(bytes, sign = "") {
    const units = [t("unitB"), t("unitKB"), t("unitMB")];
    let value = Number(bytes) || 0, unit = 0;
    while (value >= 1024 && unit < units.length - 1) { value /= 1024; unit++; }
    const number = value.toLocaleString(state.settings.language || "en", { maximumFractionDigits: unit ? 1 : 0 });
    return Way.apart(`${sign ? Way.ltr(sign + number) : number} ${units[unit]}`);
  }
  async function addFiles(files) {
    let added = 0;
    for (const file of files) {
      if (state.files.length >= MAX_FILES) {
        toast(t("tooManyFiles"), true);
        break;
      }
      if (!file.size && !file.type) {
        toast(t("droppedFolder").replace("{name}", file.name), true); // a folder arrives as an empty file
        continue;
      }
      if (file.size > MAX_FILE_SIZE) {
        toast(t("fileTooLarge").replace("{name}", file.name), true);
        continue;
      }
      try {
        state.files.push({ name: file.name || "file", size: file.size, data: await readDataUrl(file) });
        added++;
      } catch (error) {
        toast(t("fileUnreadable").replace("{name}", file.name) + (error?.message ? ": " + error.message : ""), true);
      }
    }
    renderComposer();
    return added;
  }
  async function addDropped(list) {
    const files = [...(list || [])];
    const pictures = files.filter((file) => IMAGE_TYPES.has(file.type));
    if (pictures.length) await addImages(pictures);
    const others = files.filter((file) => !IMAGE_TYPES.has(file.type));
    if (others.length) await addFiles(others);
    $("#prompt").focus();
  }
  document.addEventListener("paste", (event) => {
    controls.paste(event);
    const files = [...(event.clipboardData?.files || [])];
    const elsewhere = event.target.closest?.("input, textarea, [contenteditable]") && CodeBlocks.whole(event.target).id !== "prompt";
    if (elsewhere || !files.length) return;
    event.preventDefault();
    addDropped(files);
  });
  // A file dropped anywhere goes to the composer instead of replacing the page.
  const dragsFiles = (event) => [...(event.dataTransfer?.types || [])].includes("Files");
  window.addEventListener("dragover", (event) => {
    if (!dragsFiles(event)) return;
    event.preventDefault();
    document.body.classList.add("dropping");
  });
  window.addEventListener("dragleave", (event) => {
    if (!event.relatedTarget) document.body.classList.remove("dropping");
  });
  window.addEventListener("drop", (event) => {
    document.body.classList.remove("dropping");
    if (!dragsFiles(event)) return;
    event.preventDefault();
    // Over a dialog the drop is ignored, so a file never lands in a chat by mistake.
    if ($("#modal-root").children.length) return;
    addDropped(event.dataTransfer.files);
  });

  /* How long an accidental Enter can be taken back (Settings -> General). A message leaves at once, and
     the app lets no tool run meanwhile; one for an agent at work waits here: words the agent has read
     in the middle of its turn cannot be taken out of it. */
  function sendDelay() {
    const value = Number(state.settings.send_delay_ms ?? 1000);
    return Number.isFinite(value) ? Math.max(0, Math.min(5000, value)) : 1000;
  }
  function cancelPendingSend(notify = true) {
    if (!state.pendingSend) return false;
    clearTimeout(state.pendingSend.timer);
    state.pendingSend = null;
    renderComposer();
    if (notify) toast(t("sendCancelled"));
    return true;
  }

  /* The message just sent stays sent. */
  function settleSent() {
    if (!state.undo) return;
    clearTimeout(state.undo.timer);
    state.undo = null;
    renderComposer();
  }

  /* Stop. While the engine is still starting or connecting the message has not reached the
     model, so it is taken back into the composer at once instead of waiting for a connection; a
     message just sent is taken back even from the model. */
  async function stopRun() {
    const undo = state.undo;
    settleSent();
    await undo?.sent; // first it gets where it is on its way to
    const id = state.current?.id;
    if (!id) return;
    const result = await rpc("cancel", { id, ...(undo ? { undo: true } : {}) });
    if (result?.withdrawn) takenBack(id, result, result.written || (state.lastSent?.session === id ? state.lastSent : null), undo);
  }
  /* The app took a message back before any model has read it: its words return to the field, a chat it made is gone. */
  function takenBack(id, result, sent, undo = null) {
    if (!result?.withdrawn) return;
    if (result.deleted) {
      state.sessions = result.sessions || state.sessions.filter((session) => session.id !== id);
      if (state.current?.id === id) {
        newSession(false);
        state.draftMode = sent?.mode || {};
      }
    }
    const here = result.deleted ? !state.current : state.current?.id === id;
    // An answer to be written again, or gone on with: the chat is as it was, and only the new
    // words of an edited message are given back.
    const back = !result.restored ? sent : result.restored === "edit" ? { text: result.text } : null;
    if (back && here) giveBack(back);
    toast(t(!back ? "answerKept" : undo ? "sendCancelled" : "sendWithdrawn"));
  }
  /* ■, its key and its line in the palette. A message still waiting to leave for the agent stays in the field. */
  async function stopNow() {
    cancelPendingSend();
    if (state.undo || isRunning()) await stopRun();
  }

  /* A message that did not go returns to the field, before what was typed there since. */
  function giveBack(written, key = draftKey()) {
    if (key !== draftKey() || opening) {
      // The reader has opened another chat since: the message waits in its own.
      pasted.set(key, joined(written, pasted.get(key)));
      keepDraft(key, under(written.text, state.drafts[key]?.text || ""), [...(written.attachments || []), ...(state.drafts[key]?.attachments || [])]);
      return;
    }
    $("#prompt").value = under(written.text, $("#prompt").value);
    state.attachments = [...(written.attachments || []), ...state.attachments];
    Object.assign(state, joined(written, state));
    resizePrompt();
    saveDraft();
    renderComposer();
  }

  /* The agent asked to be shown a place on the page: the marks are the answer, wherever they are sent from. */
  async function answerWithPlaces(question) {
    const written = { text: $("#prompt").value, points: state.points }, key = draftKey();
    $("#prompt").value = "";
    state.points = [];
    sending.add(key);
    resizePrompt();
    renderComposer();
    pointMode.draw();
    try {
      await points.described(written.points);
      await rpc("answer", { id: state.current.id, question_id: question.id, value: written.text.trim() || t.plain("pointHere"), points: written.points });
    } catch (error) {
      giveBack(written);
      toast(error.message, true);
    } finally {
      sending.delete(key);
      saveDraft();
      renderComposer();
    }
  }
  async function send() {
    if (state.undo) return stopRun();
    if (sending.has(draftKey())) {
      if ($("#prompt").value.trim() || holdsThings()) again = { key: draftKey(), text: $("#prompt").value }; // it goes when the one before it has gone
      return;
    }
    if (state.current?.question?.on_page && state.points.length) return answerWithPlaces(state.current.question);
    if (cancelPendingSend()) return;
    const typed = $("#prompt").value.trim();
    const text = typed || (state.points.length ? t.plain("pointPrompt") : state.images.length ? t("imagePrompt") : state.files.length ? t("filePrompt") : "");
    if (!text) return;
    // /skills opens the list of installed skills; /name (a skill) goes to the app like a message.
    if (/^\/skills\s*$/.test(text)) {
      $("#prompt").value = "";
      $("#command-picker").classList.add("hidden");
      settingsModal("skills");
      return;
    }
    // An action shown once has a command of its own: the app does it, and nothing goes to the agent.
    try {
      if (await shownPage.command(text)) {
        $("#prompt").value = "";
        $("#command-picker").classList.add("hidden");
        resizePrompt();
        saveDraft();
        renderComposer();
        return;
      }
    } catch (error) {
      toast(t(error.message), true);
      return;
    }
    // The user's own command (Settings -> Commands). One that only fills the field is filled in here
    // and waits to be finished by hand; one that starts a chat leaves the open chat as it is; any
    // other goes like a message, and the app puts the command's text in its place.
    const own = ownCommands.find(text);
    if (own && own.action === "insert") {
      try {
        const filled = await rpc("command_expand", { id: state.current?.id || "", text, open_file: state.openFile?.path || "" });
        $("#command-picker").classList.add("hidden");
        setPrompt(filled.text);
        saveDraft();
      } catch (error) {
        toast(error.message, true);
      }
      return;
    }
    const fresh = !!own && own.action === "chat";
    // A chat of an earlier version cannot write to others yet, and here it is asked to.
    if (!fresh && !await talk.before(text)) return;
    // Without a folder the app makes a temporary one for the chat.
    const delay = sendDelay();
    if (!delay || fresh || !isRunning()) return dispatch(text, fresh, delay);
    closePopover();
    state.pendingSend = { delay, text, fresh, timer: setTimeout(sendNow, delay) };
    renderComposer();
  }
  /* A task for the agent from a window of the app: a chat of its own, begun with the settings as they are. What stands
     unfinished in the message field stays in its chat. False when the user thought better of it. */
  async function tellAgent(text) {
    const session = await engineRpc("send", { text, model: state.settings.model || "", permission_mode: state.settings.permission_mode, attachments: [], images: [], files: [], points: [], system_prompt: prompts.active()?.text || "" });
    if (!session) return false;
    updateSummary(session);
    closeModal();
    await selectSession(session.id);
    return true;
  }
  /* The key that sends, wherever it is pressed. */
  function sendKey() {
    if (state.pendingSend) return sendNow();
    if (!state.undo) return send();
    if (!$("#prompt").value.trim() && !holdsThings()) return;
    settleSent();
    return send();
  }
  function sendNow() {
    const waiting = state.pendingSend;
    if (!waiting) return;
    clearTimeout(waiting.timer);
    state.pendingSend = null;
    dispatch(waiting.text, waiting.fresh);
  }

  /* The chat's engine starts while its message is typed (sim_gui/ready_engines.py): by the time it
     is sent there is nothing left to wait for. Asked once for a chat, model and mode, and again after
     a while, should that engine have been let go. */
  let warmed = { key: "", at: 0 };
  function warmEngine() {
    if (state.settings.engine_ready === false || isRunning() || state.pendingSend) return;
    const key = [draftKey(), state.model, connections.current()?.id, state.permission].join("|"), now = performance.now();
    if (warmed.key === key && now - warmed.at < 30000) return;
    warmed = { key, at: now };
    rpc("warm", chosenHere()).catch(() => {});
  }
  /* What the next message here goes with: the engine started before it is started with the same. */
  function chosenHere() {
    return { id: state.current?.id, model: state.model, permission_mode: state.permission,
      ...(state.current ? {} : { mode: state.draftMode, connection: state.pickedConnection }) };
  }

  /* fresh: the message starts a chat of its own, whichever chat is open. undo: for how long it can be
     cancelled, in milliseconds. */
  function dispatch(text, fresh = false, undo = 0) {
    if (sending.has(draftKey())) return;
    if (undo) state.undo = { delay: undo, timer: setTimeout(settleSent, undo) };
    const sent = sendMessage(text, fresh, undo);
    if (state.undo) state.undo.sent = sent;
    return sent;
  }
  async function sendMessage(text, fresh, undo) {
    let gone = false;
    closePopover();
    // The field is free for the next message at once; what is in it when this one has gone stays.
    const oldDraftKey = draftKey(), ownBranch = !state.current && (state.settings.worktree_mode || "off") !== "off";
    sending.add(oldDraftKey);
    if (again?.key === oldDraftKey) again = null;
    const slow = ownBranch && setTimeout(() => { copying.add(oldDraftKey); renderComposer(); }, 700); // a small project is there sooner
    const written = { text: $("#prompt").value, attachments: state.attachments, ...things(state) };
    $("#prompt").value = "";
    state.attachments = [];
    Object.assign(state, things());
    clearTimeout(draftTimer); // until the message is in its chat, the draft on disk is still it
    resizePrompt();
    renderComposer();
    if (written.points.length) pointMode.off();
    try {
      await points.described(written.points);
      const request = {
        id: fresh ? undefined : state.current?.id,
        text,
        // For a command of the user's own that names the open file.
        open_file: state.openFile?.path || "",
        model: state.model,
        permission_mode: state.permission,
        attachments: written.attachments.map((file) => file.path),
        images: written.images,
        files: written.files.map(({ name, data }) => ({ name, data })),
        points: written.points,
        system_prompt: prompts.active()?.text || "",
        // What the Mode menu chose before the chat was made.
        ...(fresh || !state.current ? { mode: state.draftMode, ...(state.current ? {} : { connection: state.pickedConnection }) } : {}),
        // A console opened in this new chat goes to the chat this message makes.
        terminal_draft: state.current ? "" : oldDraftKey,
        undo,
        // The chat is here already: what is new in it comes as news, and the answer without its messages.
        lean: !fresh && !!state.current,
      };
      let answer;
      try {
        answer = await engineRpc("send", request);
        if (state.folderGone?.taken) lookForFolder(); // the user goes on with the folder that is there now
      } catch (error) {
        // Closed files attached for a cloud model: the user is asked once (locks.js).
        if (!/^lockedFiles: /.test(error.message)) throw error;
        answer = await locksPage.agreed(error) ? await engineRpc("send", { ...request, locks_agreed: true }) : null;
      }
      if (!answer) {
        settleSent();
        giveBack(written, oldDraftKey);
        return;
      }
      const { lean, ...session } = answer;
      if (lean) Object.assign(session, state.current?.id === session.id ? { ...state.current, ...session } : { messages: [] });
      state.lastSent = { ...written, session: session.id, mode: fresh || !state.current ? state.draftMode : null };
      state.sentHistory = [...(state.sentHistory || []), text].slice(-100);
      state.historyIndex = -1;
      updateSummary(session);
      if (draftKey() !== oldDraftKey || opening) {
        // Another chat was opened meanwhile; this one goes on in the list, and what was typed in
        // it after the message is its draft already.
        renderSidebar();
        return;
      }
      if (fresh || !state.current) state.draftMode = {};
      enter(session, oldDraftKey);
      gone = true;
      state.model = chatModel(session); // the user may have stayed with the engine at work
      renderConversation();
      scrollToEnd();
      if (/^\/goal(\s+status)?\s*$/i.test(text)) goalDialog();  // /goal alone: how the goal goes
    } catch (error) {
      settleSent();
      giveBack(written, oldDraftKey);
      toast(locksPage.words(error) ? t(locksPage.words(error)) : error.message, true);
    } finally {
      clearTimeout(slow);
      copying.delete(oldDraftKey);
      sending.delete(oldDraftKey);
      renderComposer();
      const next = again?.key === oldDraftKey ? again.text : null;
      if (next !== null) again = null;
      if (gone || draftKey() === oldDraftKey) $("#prompt").focus();
      if (gone && next !== null && $("#prompt").value === next) sendKey();
    }
  }

  function setPrompt(text) {
    const prompt = $("#prompt");
    prompt.value = text;
    resizePrompt();
    prompt.focus();
  }

  /* A text of the user's own at the caret of the message field, as if it were typed there. send: only when it is all there is,
     so that nothing half written goes with it. */
  function writeIn(words, send) {
    const prompt = $("#prompt");
    if (!prompt.checkVisibility()) showChat();
    const alone = !prompt.value.trim() && !holdsThings(), before = prompt.value.slice(0, prompt.selectionStart);
    prompt.focus();
    prompt.setRangeText((before && !/\s$/.test(before) ? " " : "") + words, prompt.selectionStart, prompt.selectionEnd, "end");
    prompt.dispatchEvent(new Event("input", { bubbles: true }));
    if (!send || !alone) return undefined;
    if (state.pendingSend) sendNow(); // the one before it still waits: it goes first
    return sendKey();
  }

  /* Up in an empty message field brings back the messages sent before, newest first, as in a
     terminal; Down goes forward again. A brought-back message that is changed is the user's own
     text from then on. Settings -> General can turn it off. */
  function sentTexts() {
    const own = (state.current?.messages || [])
      .filter((row) => ["user", "steering"].includes(row.role) && !row.automatic)
      .map((row) => row.text);
    const texts = own.length ? own : state.sentHistory || [];
    return [...new Set([...texts].reverse().filter((text) => String(text || "").trim()))];
  }
  function promptHistory(event) {
    if (state.settings.composer_history === false || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey ||
        event.isComposing || !["ArrowUp", "ArrowDown"].includes(event.key) || !$("#command-picker").classList.contains("hidden"))
      return false;
    const prompt = $("#prompt");
    const texts = sentTexts();
    const shown = state.historyIndex >= 0 && prompt.value.trim() === texts[state.historyIndex].trim();
    if (!shown) state.historyIndex = -1;
    if (event.key === "ArrowUp") {
      if (!shown && prompt.value !== "") return false;
      // Inside a long brought-back message the arrow moves the caret until the first line.
      if (shown && prompt.value.lastIndexOf("\n", prompt.selectionStart - 1) !== -1) return false;
      if (state.historyIndex + 1 >= texts.length) {
        if (!texts.length) return false;
        event.preventDefault();
        return true; // the oldest one stays
      }
      state.historyIndex += 1;
    } else {
      if (!shown || prompt.value.indexOf("\n", prompt.selectionEnd) !== -1) return false;
      state.historyIndex -= 1;
    }
    event.preventDefault();
    setPrompt(state.historyIndex >= 0 ? texts[state.historyIndex] : "");
    prompt.setSelectionRange(prompt.value.length, prompt.value.length);
    renderComposer();
    return true;
  }

  function resizePrompt() {
    const prompt = $("#prompt");
    if (codeBlocks.has(prompt)) return renderComposer(); // its pieces are as high as what is in them
    prompt.style.height = "auto";
    // Its bounds come from the styles: in a short window with a card waiting it keeps to a line or two.
    const style = getComputedStyle(prompt);
    const low = parseFloat(style.minHeight) || 86, high = parseFloat(style.maxHeight) || 210;
    prompt.style.height = Math.min(high, Math.max(low, prompt.scrollHeight)) + "px";
    renderComposer();
  }

  function closePopover() {
    const target = $("#popover");
    // A menu that had the keyboard gives it back to its button, or to what it was opened over.
    const back = roles.closed();
    target.classList.add("hidden");
    target.innerHTML = "";
    target._anchor = null;
    placeToasts();
    back?.focus();
  }
  function popover(anchor, html, point = null) {
    const target = $("#popover");
    target.innerHTML = html;
    target.classList.remove("hidden");
    // The button it opened from: a second click there closes it.
    target._anchor = point ? null : anchor;
    const screen = point ? { left: point.clientX, right: point.clientX, top: point.clientY, bottom: point.clientY } : anchor.getBoundingClientRect();
    // In the page's pixels, whatever the interface's scale (UiZoom).
    const box = { left: UiZoom.page(screen.left), right: UiZoom.page(screen.right), top: UiZoom.page(screen.top), bottom: UiZoom.page(screen.bottom) };
    // From its button or the pointer toward the side chosen in Settings -> Accessibility.
    const from = access.side("menu_side") === "left" ? box.right - target.offsetWidth : box.left;
    target.style.left = Math.min(UiZoom.page(window.innerWidth) - target.offsetWidth - 16, Math.max(10, from)) + "px";
    // Held by the edge next to its button: what the menu gets later (a list of models that came in
    // after it opened, a filter typed into it) grows it away from the button, never past the window.
    const high = UiZoom.page(window.innerHeight), above = box.top > high / 2;
    target.style.top = above ? "auto" : box.bottom + 9 + "px";
    target.style.bottom = above ? high - box.top + 9 + "px" : "auto";
    target.style.maxHeight = (above ? box.top - 9 : high - box.bottom - 9) - 12 + "px";
    placeToasts();
    roles.opened(anchor, !!point);
  }

  /* What the Mode menu chose for the open chat, or for the one the next message makes: its own over
     Settings, which a chat that chose nothing follows. Another chat never sees it. */
  function chatMode() {
    const values = state.settings;
    return { planning_enabled: values.planning_enabled !== false, deep_research: !!values.deep_research,
      research_profile: values.research_profile || "general", active_system_prompt: values.active_system_prompt || "",
      ...(state.current ? state.current.mode : state.draftMode) };
  }
  async function chooseMode(change) {
    const chat = state.current;
    if (!chat) {
      state.draftMode = { ...state.draftMode, ...change };
      return;
    }
    chat.mode = await rpc("chat_mode", { id: chat.id, mode: change });
    if (state.current?.id === chat.id) state.current.mode = chat.mode;
  }

  /* What the Mode button and its menu show. Planning and deep research belong to the agent mode. */
  function modeState() {
    const chosen = chatMode();
    return {
      agent: (state.current?.options?.mode || state.settings.mode) === "agent",
      plans: chosen.planning_enabled !== false,
      researching: !!chosen.deep_research,
      role: prompts.active(),
    };
  }

  /* The composer's Mode menu: the switches flip in place and the menu stays open (each applies from
     the next message); the system prompt opens its own list, with the way back here. */
  function modeMenu(anchor = $("#mode-button")) {
    const mode = modeState();
    // Both of its texts have their room, whichever is shown: the rows around it stay where they are.
    const toggle = (action, name, label, help, on) =>
      `<button class="menu-item mode-toggle" data-action="${action}" role="menuitemcheckbox" aria-checked="${on}">` +
      `${icon(name)}<span>${escape(label)}<small>${[on, !on].map((of, other) => `<span${other ? ' aria-hidden="true"' : ""}>${escape(t(help + (of ? "OnHelp" : "OffHelp")))}</span>`).join("")}</small></span>` +
      `<i class="mode-switch${on ? " on" : ""}" aria-hidden="true"></i></button>`;
    popover(anchor, `<div class="mode-menu"><div class="menu-label">${escape(t("modeMenu"))}</div>` +
      (mode.agent
        ? toggle("toggle-planning", "plan", t("planningOn"), "planning", mode.plans) +
          toggle("toggle-research", "globe", t("researchShort"), "research", mode.researching) +
          // What the research is for: the profile, chosen here or in Settings -> Deep research. Its line is there either way, and
          // the switch above it stays under the hand.
          `<button class="menu-item mode-prompts mode-profile" data-action="research-profile-menu"${mode.researching ? "" : " disabled"}>${icon("layers")}` +
          `<span>${escape(t("researchProfile"))}<small>${escape(research.title(research.active({ ...state.settings, ...chatMode() })))}</small></span>${icon("chevron-right")}</button>` +
          `<div class="menu-separator"></div>`
        : "") +
      `<button class="menu-item mode-prompts" data-action="prompt-menu">${icon("quote")}` +
      `<span>${escape(t("prompts"))}<small>${escape(mode.role ? mode.role.name : t("noSystemPrompt"))}</small></span>${icon("chevron-right")}</button></div>`);
  }
  const modeMenuOpen = () => !!$("#popover:not(.hidden) .mode-menu");

  /* here: what the open chat runs without asking ("until the chat ends" on a card). Above the modes: the menu grows upwards from its button. */
  function permissionMenu(anchor, here = null) {
    const allowed = [...(here?.any ? [{ rule: "*", said: "" }] : []), ...(here?.rules || [])];
    popover(
      anchor,
      (allowed.length ? `<div class="menu-label">${escape(t("chatPermits"))}</div>${allowed.map(({ rule, said }) => {
        const name = said || t("chatPermitAny"), tip = escape(filled("chatPermitDrop", { rule: name }));
        return `<button class="menu-item permit" data-action="permit-drop" data-rule="${escape(rule)}" title="${tip}" aria-label="${tip}">${icon("check")}<span${said ? ' class="permit-rule" dir="ltr"' : ""}>${escape(name)}</span>${icon("close")}</button>`;
      }).join("")}<div class="menu-separator"></div>` : "") +
      `<div class="menu-label">${escape(t("permissions"))}</div>${permissions.map(([value, label, name, description]) => `<button class="menu-item ${state.permission === value ? "selected" : ""}" data-action="set-permission" data-value="${value}">${icon(name)}<span>${escape(t(label))}<small class="menu-help">${escape(t(description))}</small></span>${state.permission === value ? icon("check") : ""}</button>`).join("")}`,
    );
  }

  /* What the chat runs without asking. Its rules are known here; whether any command is allowed its engine alone remembers: that is asked for,
     and the menu does not wait for the answer. */
  const anyCommands = new Set(); // the chats where any is, as far as it is known here
  const knowAny = (id, any) => anyCommands[any ? "add" : "delete"](id);
  const permitsOf = (chat) => ({ any: anyCommands.has(chat.id), rules: (chat.permits || []).map((rule) => ({ rule, said: chat.permits_said?.[rule] || rule })) });
  function openPermissions(anchor) {
    const chat = state.current, menu = $("#popover");
    permissionMenu(anchor, chat && permitsOf(chat));
    if (!chat) return;
    rpc("chat_permits", { id: chat.id }).then(({ any }) => {
      if (!!any === anyCommands.has(chat.id)) return;
      knowAny(chat.id, any);
      if (menu._anchor !== anchor || menu.classList.contains("hidden") || state.current?.id !== chat.id) return;
      const at = menu.contains(document.activeElement) ? document.activeElement.dataset : null;
      permissionMenu(anchor, permitsOf(state.current));
      if (at) [...menu.querySelectorAll(".menu-item")].find(({ dataset }) => dataset.action === at.action && dataset.value === at.value && dataset.rule === at.rule)?.focus();
    }).catch(() => {}); // the menu is there without it
  }

  /* A chat keeps the folder it was made in: in an open one another folder means another chat, and the menu says so. */
  function folderMenu(anchor) {
    const space = currentWorkspace(), chat = state.current;
    const current = currentProject(), temporary = !chat && !current;
    const label = (text) => `<div class="menu-label">${escape(text)}</div>`, line = '<div class="menu-separator"></div>';
    const rows = (space?.folders || []).filter((folder) => !chat || folder !== current).map((folder) =>
      `<button class="menu-item ${folder === current ? "selected" : ""}" data-action="use-folder" data-path="${escape(folder)}" title="${escape(folder)}">${icon("folder")}<span>${escape(basename(folder))}<small>${escape(folder)}</small></span>${folder === current ? icon("check") : ""}</button>`).join("");
    popover(anchor, (chat ? label(t("folderNewChat")) + rows : rows ? label(space.name) + rows + line : "") +
      `<button class="menu-item" data-action="project">${icon("folder-plus")}<span>${escape(t("chooseOtherFolder"))}</span></button>` +
      `<button class="menu-item ${temporary ? "selected" : ""}" data-action="use-temporary" title="${escape(t("temporaryFolderHelp"))}">${icon("clock")}<span>${escape(t("temporaryFolder"))}<small class="menu-help">${escape(t("temporaryFolderHelp"))}</small></span>${temporary ? icon("check") : ""}</button>` +
      (chat ? line + label(t("notesHere")) : "") +
      (current ? `<button class="menu-item" data-action="reveal">${icon("arrow-up-right")}<span>${escape(t("openFolder"))}${chat ? `<small>${escape(isTemporary(current) ? t("temporaryFolder") : current)}</small>` : ""}</span></button>` : "") +
      (chat && !chat.temporary ? `<button class="menu-item" data-action="folder-moved">${icon("folder")}<span>${escape(t("folderMovedMenu"))}<small class="menu-help">${escape(t("folderMovedMenuHelp"))}</small></span></button>` : ""));
  }

  const modelMenu = (anchor) => connections.menu(anchor);

  function sessionMenu(anchor, session = state.current, point = null) {
    if (!session) return;
    const menu = [
      ["session-edit", "edit", t("rename") + " / " + t("sessionDescription")],
      ["pin", "pin", t(session.pinned ? "unpin" : "pin")],
      ["archive", "archive", t(session.archived ? "unarchive" : "archive")],
      ["export", "export", t("exportSession")],
    ];
    const spaces = (state.settings.workspaces || []).filter((space) => space.id !== session.workspace_id);
    const moves = spaces.map((space) =>
      `<button class="menu-item" data-action="session-move" data-id="${escape(session.id)}" data-workspace="${escape(space.id)}">${icon("folder")}<span>${escape(space.name)}</span></button>`);
    if (session.workspace_id) moves.push(`<button class="menu-item" data-action="session-move" data-id="${escape(session.id)}" data-workspace="">${icon("close")}<span>${escape(t("removeFromWorkspace"))}</span></button>`);
    menu.push(["session-choose", "check", t(state.selected.has(session.id) ? "bulkUnchoose" : "bulkChoose")]);
    if (session.worktree) menu.push(["worktree-merge", "diff", t("worktreeMerge")], ["worktree-remove", "trash", t("worktreeRemove")]);
    // The project's check before the answer, set for the open chat's project.
    if (state.current && session.id === state.current.id && !session.temporary)
      menu.push(["check-open", "shield", t("checkMenu")]);
    menu.unshift(...help.menu(session));
    menu.push(...talk.menu(session));
    if (state.settings.split_view !== false && state.current && session.id !== state.current.id)
      menu.splice(1, 0, ["split-open", "panel-" + access.side("split_side"), t("splitOpen")]);
    popover(anchor, menu.map(([action, ic, label]) =>
      `<button class="menu-item" data-action="${action}" data-id="${escape(session.id)}">${icon(ic)}<span>${escape(label)}</span></button>`).join("") +
      (moves.length ? `<div class="menu-separator"></div><div class="menu-label">${escape(t("moveToWorkspace"))}</div>${moves.join("")}` : "") +
      `<div class="menu-separator"></div><button class="menu-item danger" data-action="session-delete" data-id="${escape(session.id)}">${icon("trash")}<span>${escape(t("deleteSession"))}</span></button>`, point);
  }

  function workspaceMenu(anchor, identifier, point = null) {
    const id = `data-id="${escape(identifier)}"`;
    popover(anchor,
      `<button class="menu-item" data-action="workspace-chat" ${id}>${icon("plus")}<span>${escape(t("newChatHere"))}</span></button>` +
      `<button class="menu-item" data-action="workspace-edit" ${id}>${icon("edit")}<span>${escape(t("workspaceEdit"))}</span></button>` +
      `<div class="menu-separator"></div><button class="menu-item danger" data-action="workspace-delete" ${id}>${icon("trash")}<span>${escape(t("workspaceDelete"))}</span></button>`, point);
  }

  function panelEmpty(name, title, description, button = "") {
    return `<div class="panel-empty">${icon(name)}<strong>${escape(title)}</strong><p>${escape(description)}</p>${button}</div>`;
  }
  function projectArgs() {
    return state.current
      ? { id: state.current.id }
      : { project: currentProject() };
  }

  function toggleDetails() {
    state.details = !state.details;
    $("#details").classList.toggle("hidden", !state.details);
    $("#resize-handle").classList.toggle("hidden", !state.details);
    document.body.classList.toggle("details-open", state.details);
    if (state.details) refreshDetails();
    else if (!isPinned("browser")) browserPanel.stop();
  }

  function panelLabel(tab) {
    return t(tab);
  }

  const pinnedNodes = new Map();
  function pinnedNode(tab) {
    let node = pinnedNodes.get(tab);
    if (!node) {
      node = document.createElement("section");
      node.className = "pinned-panel";
      node.dataset.tab = tab;
      node.innerHTML = `<div class="details-toolbar"><span class="pinned-caption"></span><span class="pinned-actions"><button class="icon-button small" data-action="pinned-side" data-tab="${tab}"></button><button class="icon-button small" data-action="unpin-panel" data-tab="${tab}"></button></span></div><div class="details-content"></div>`;
      pinnedNodes.set(tab, node);
    }
    return node;
  }

  function renderPinned(force = false) {
    const panels = pinnedPanels();
    for (const side of ["left", "right"]) {
      const root = $("#pinned-" + side);
      const nodes = panels.filter((row) => row.side === side).map((row) => pinnedNode(row.tab));
      root.classList.toggle("hidden", !nodes.length);
      Transcript.reconcile(root, nodes);
    }
    document.body.classList.toggle("has-pinned", panels.length > 0);
    for (const { tab, side } of panels) {
      const node = pinnedNode(tab);
      setMarkup(node.querySelector(".pinned-caption"), escape(panelLabel(tab)));
      const flip = node.querySelector('[data-action="pinned-side"]');
      const close = node.querySelector('[data-action="unpin-panel"]');
      setMarkup(flip, icon(side === "left" ? "arrow-right" : "arrow-left"));
      flip.title = t(side === "left" ? "moveRight" : "moveLeft");
      flip.setAttribute("aria-label", flip.title);
      setMarkup(close, icon("close"));
      close.title = t("unpinPanel");
      close.setAttribute("aria-label", close.title);
      renderPinnedBody(tab, node.lastElementChild, force);
    }
  }

  /* The blocks were read anew: what shows them is drawn again. A file open in the side panel stays open. */
  function showBlocks() {
    renderConversation();
    renderPinned();
    if (state.details && !state.openFile && ["activity", "extensions"].includes(state.tab)) refreshDetails();
  }

  /* The side panel's Extensions tab: the blocks whose manifest has "panel", kept loaded. */
  function renderExtensionPanel(target) {
    if (!extensionBlocks.inPlace("panel").length) {
      setMarkup(target, panelEmpty("layers", t("extensionsPanelEmpty"), t("extensionsPanelEmptyDesc")));
      return;
    }
    let host = target.querySelector(":scope > .ext-panel-host");
    if (!host) {
      target.replaceChildren();
      target._markup = null;
      host = document.createElement("div");
      host.className = "ext-host ext-panel-host";
      target.append(host);
    }
    extensionBlocks.mount(host, "panel", { server: () => server.metrics });
  }

  function renderPinnedBody(tab, target, force) {
    if (tab === "extensions") renderExtensionPanel(target);
    if (tab === "activity") renderActivity(target);
    if (tab === "subagents") renderSubagents(target);
    if (tab === "changes") {
      const summary = state.current?.changes;
      setMarkup(target, summary?.files?.length ? changeRows(summary)
        : panelEmpty("check", t("noChanges"), t("noChangesDesc")));
    }
    if (tab === "browser") browserPanel.mount(target);
    if (tab === "findings") findings.mount(target, force);
    if (tab === "files") {
      const project = currentProject();
      if (!project) {
        setMarkup(target, panelEmpty("folder", t("chooseFirst"), t("chooseFirstDesc")));
        return;
      }
      if (!force && target.dataset.project === project) return;
      target.dataset.project = project;
      setMarkup(target, `<div class="sidebar-empty">${escape(t("loading"))}</div>`);
      rpc("files", { ...projectArgs(), path: "" }).then((files) => {
        if (!isPinned("files") || currentProject() !== project) return;
        setMarkup(target, files.filter((file) => !file.more).map((file) => `<button class="file-row" data-action="${file.directory ? "open-folder" : "open-file"}" data-path="${escape(file.path)}">${icon(file.directory ? "folder" : fileLook.iconOf(file.path))}<span class="filename">${escape(file.name)}</span></button>`).join("") ||
          `<div class="sidebar-empty">${escape(t("noFile"))}</div>`);
      }).catch((error) => {
        if (isPinned("files") && currentProject() === project)
          setMarkup(target, panelEmpty("info", t("error"), error.message));
      });
    }
  }

  async function savePinned(panels) {
    state.settings = await rpc("save_settings", { pinned_panels: panels });
    renderPinned(true);
    if (state.details) refreshDetails();
  }

  /* The Sources tab is there for a chat that researched; its count and its list follow the research. */
  function renderSourcesTab() {
    const button = $('.details-tabs [data-tab="sources"]');
    if (!button) return;
    const there = research.hasSources();
    button.hidden = !there;
    $("#sources-count").textContent = research.sourceCount();
    if (!state.details || state.tab !== "sources") return;
    if (!there) {
      state.tab = "changes";
      refreshDetails();
    } else if (research.sourcesStale()) research.sources($("#details-content"));
  }

  /* The Findings tab is there while the chat works under a program, with how many there are. */
  function renderFindingsTab() {
    const button = $('.details-tabs [data-tab="findings"]'), told = programChat.told();
    button.hidden = !told?.id || isPinned("findings");
    $("#findings-count").textContent = told?.findings || 0;
    findings.follow(told?.id || "");
    if (!state.details || state.tab !== "findings") return;
    if (told?.id) findings.mount($("#details-content"));
    else {
      state.tab = "changes";
      refreshDetails();
    }
  }

  // The project's branch at the panel's foot as soon as it opens, not only once its git view was shown.
  let branchOf = null;
  function panelBranch() {
    const project = state.current?.project || state.settings.default_project || "";
    if (!project || branchOf === project) return;
    branchOf = project;
    rpc("git_status", projectArgs()).then((git) => {
      if (git?.branch && branchOf === project) $("#git-branch").textContent = git.branch;
    }).catch(() => {});
  }
  async function refreshDetails() {
    state.openFile = null;
    if (state.tab === "sources" && !research.hasSources()) state.tab = "changes";
    if (state.tab === "findings" && !programChat.told()?.id) state.tab = "changes";
    // A pinned panel is shown beside the chat, not in the side panel too: drawn in both places,
    // its blocks would move from one to the other and be lost with whichever went first.
    if (isPinned(state.tab)) state.tab = ["changes", "files", "activity", "subagents", "browser"].find((name) => !isPinned(name)) || state.tab;
    const generation = ++state.panelGeneration;
    $("#files-in-tab").hidden = state.tab !== "files" || !currentProject();
    $("#pin-panel").hidden = state.tab === "sources";  // a list of one chat's sources is not a panel to keep beside every chat
    $$(".details-tabs button").forEach((button) =>
      {
        // The Extensions tab is there only when some switched-on block lives in the panel.
        button.hidden = isPinned(button.dataset.tab) ||
          (button.dataset.tab === "sources" && !research.hasSources()) ||
          (button.dataset.tab === "findings" && !programChat.told()?.id) ||
          (button.dataset.tab === "extensions" && !extensionBlocks.inPlace("panel").length);
        button.classList.toggle("active", button.dataset.tab === state.tab);
      },
    );
    $(".read-only-label").textContent =
      state.tab === "browser"
        ? "MCP"
        : state.tab === "subagents" || state.tab === "extensions"
          ? t("panelLive")
          : state.tab === "findings" ? t("findingsNowhere") : t("readOnly");
    $(".details-footer").classList.toggle("findings-foot", state.tab === "findings");
    panelBranch();
    if (state.tab !== "browser" && !isPinned("browser")) browserPanel.stop();
    if (state.tab === "extensions") {
      $("#details-caption").textContent = t("extensions");
      renderExtensionPanel($("#details-content"));
      return;
    }
    if (state.tab === "sources") {
      $("#details-caption").textContent = t("researchSources");
      await research.sources($("#details-content"));
      return;
    }
    if (state.tab === "findings") {
      $("#details-caption").textContent = Way.dots(t("findings"), programChat.told().name);
      if (!$("#details-content").querySelector(":scope > .findings")) freshDetails();
      await findings.mount($("#details-content"), true);
      return;
    }
    if (state.tab === "browser") {
      $("#details-caption").textContent = t("mcpBrowser");
      browserPanel.mount($("#details-content"));
      return;
    }
    if (state.tab === "subagents") {
      $("#details-caption").textContent = t("subagents");
      renderSubagents();
      return;
    }
    if (!currentProject()) {
      freshDetails().innerHTML = panelEmpty(
        "folder",
        t("chooseFirst"),
        t("chooseFirstDesc"),
      );
      return;
    }
    $("#details-caption").textContent =
      state.tab === "files"
        ? state.folder || folderName(currentProject())
        : state.tab === "changes"
          ? t("changes")
          : t("activity");
    if (state.tab === "activity") {
      // Drawn over what is there: the blocks' frames stay (replaced, they would load again and blink).
      renderActivity();
      return;
    }
    freshDetails().innerHTML =
      `<div class="sidebar-empty">${escape(t("loading"))}</div>`;
    try {
      if (state.tab === "changes") {
        if (state.current && state.changeScope === "session") {
          const changes =
            state.current.changes ||
            (await rpc("session_changes", { id: state.current.id }));
          if (generation !== state.panelGeneration) return;
          $("#changes-count").textContent = ownChanges(changes).count || 0;
          freshDetails().innerHTML =
            `<div class="change-scope"><button class="active" aria-pressed="true" data-action="changes-session">${escape(t("sessionChanges"))}</button><button aria-pressed="false" data-action="changes-git">${escape(t("gitChanges"))}</button>${changesTabButton("session")}</div>` +
            `<div id="session-change-list">${changeRows(changes)}</div>`;
          return;
        }
        const git = await rpc("git_status", projectArgs());
        if (generation !== state.panelGeneration) return;
        state.git = git;
        $("#changes-count").textContent = git.files.length;
        $("#git-branch").textContent = git.branch || "—";
        freshDetails().innerHTML =
          (state.current
            ? `<div class="change-scope"><button aria-pressed="false" data-action="changes-session">${escape(t("sessionChanges"))}</button><button class="active" aria-pressed="true" data-action="changes-git">${escape(t("gitChanges"))}</button>${changesTabButton("git")}</div>`
            : "") +
          (!git.available
            ? panelEmpty("git-branch", t("noGit"), t("noGitDesc"))
            : !git.files.length
              ? panelEmpty("check", t("noChanges"), t("noChangesDesc"))
              : git.files
                  .map(
                    (file) =>
                      `<button class="file-row" data-action="open-diff" data-path="${escape(file.path)}">${icon("files")}<span class="filename" title="${escape(file.path)}">${escape(file.path)}</span>${locksPage.badge(locksPage.closed(file.path))}${fileLook.sized(file) || file.added || file.removed ? fileLook.counts(file) : ""}<span class="file-status">${escape(file.status)}</span></button>`,
                  )
                  .join(""));
      } else if (state.tab === "files") {
        const files = await rpc("files", {
          ...projectArgs(),
          path: state.folder,
          rows: state.folderRows || 500,
        });
        if (generation !== state.panelGeneration) return;
        freshDetails().innerHTML =
          (state.folder
            ? `<button class="file-back" data-action="folder-up">${icon("arrow-left")}${escape(t("back"))}</button>`
            : "") +
          (files.length
            ? files
                .map(
                  (file) =>
                    file.more ? `<button class="file-row" data-action="folder-more">${icon("more")}<span class="filename">${escape(filled("filesMore", { count: Math.min(file.more, 2000) }))}</span></button>` :
                    `<button class="file-row" data-action="${file.directory ? "open-folder" : "open-file"}" data-path="${escape(file.path)}"${file.directory ? ' data-folder="1"' : ""}${file.locked ? ` data-lock="${escape(JSON.stringify(file.locked))}"` : ""}>${icon(file.directory ? "folder" : fileLook.iconOf(file.path))}<span class="filename">${escape(file.name)}</span>${locksPage.badge(file.locked, file.directory)}${file.directory ? icon("chevron-right") : ""}</button>`,
                )
                .join("")
            : `<div class="sidebar-empty">${escape(t("noFile"))}</div>`);
      } else renderActivity();
    } catch (error) {
      if (generation === state.panelGeneration)
        freshDetails().innerHTML = panelEmpty(
          "info",
          t("error"),
          error.message,
        );
    }
  }

  const changedState = (path) => stateOf(state.current?.changes?.files?.find((file) => file.path === path));
  /* again: the file open now, read anew where the user is in it. */
  async function openFile(path, diff = false, sessionDiff = false, again = false) {
    state.openFile = { path, diff, sessionDiff, state: changedState(path) };
    const generation = ++state.panelGeneration;
    $("#details-caption").textContent = path;
    const file = await rpc(
      sessionDiff ? "session_diff" : diff ? "diff" : "read_file",
      {
        ...projectArgs(),
        path,
      },
    );
    if (generation !== state.panelGeneration) return;
    const tab = diff && state.current ? changesTabButton(sessionDiff ? "session" : "git", path) : "", shown = diff ? file : { ...file, whole: true };
    const facts = (sessionDiff || diff && fileLook.sized(file) ? changedWords(file) : "") + fileLook.switcher(shown);
    const node = freshDetails(), aside = node.querySelector(".file-preview")?.scrollLeft;
    const draw = () => { node.innerHTML =
      `<div class="file-back-row"><button class="file-back" data-action="refresh-details">${icon("arrow-left")}${escape(t("back"))}</button>${tab}</div>${facts ? `<div class="diff-statline">${facts}</div>` : ""}${fileLook.body(shown, diff)}`; };
    if (again) fileLook.again(node, draw);
    else draw();
    fileLook.settle(node);
    if (again && aside) node.querySelector(".file-preview")?.scrollTo({ left: aside });
  }

  function duration(value) {
    const seconds = Math.round(Number(value) || 0);
    if (seconds < 60) return `${seconds} ${t("seconds")}`;
    const minutes = Math.floor(seconds / 60);
    if (minutes < 60) return `${minutes} ${t("timeMinutes")} ${seconds % 60} ${t("seconds")}`;
    return `${Math.floor(minutes / 60)} ${t("timeHours")} ${minutes % 60} ${t("timeMinutes")}`;
  }

  /* Writes that bypass setMarkup must drop its cache, or the next identical render is skipped
     and the panel keeps showing "Loading…". */
  function freshDetails() {
    const node = $("#details-content");
    node._markup = null;
    return node;
  }

  /* Only the turn's start is stored, so the clock keeps going while tools or approvals hold the model. */
  function workSeconds(stats) {
    const live = isRunning() && stats.turn_started ? Math.max(0, Date.now() / 1000 - stats.turn_started) : 0;
    return (Number(stats.total_elapsed) || 0) + live;
  }

  function toolCallCount() {
    let count = 0;
    for (const message of state.current?.messages || [])
      for (const block of message.blocks || []) if (Transcript.isCall(block)) count++;
    return count;
  }

  function sparkline(values) {
    if (!values?.length) return "";
    const top = Math.max(1, ...values);
    const points = values.map((value, index) => `${((100 * index) / Math.max(1, values.length - 1)).toFixed(1)},${(29 - (value / top) * 27).toFixed(1)}`).join(" ");
    return `<svg class="server-spark along" viewBox="0 0 100 30" preserveAspectRatio="none" aria-hidden="true"><polyline points="${points}"/></svg>`;
  }

  function serverSection() {
    const metrics = server.metrics;
    if (!metrics?.live || Date.now() - server.at > 10000) return "";
    const { live, gpu, cpu, ram, engine, totals, last } = metrics;
    const gib = (bytes) => (bytes ? (bytes / 2 ** 30).toFixed(1) : "—");
    const speed = (value) => (value ? `${formatNumber(value)} ${t("tokenSecond")}` : "—");
    const reading = live.prompt_total && live.prompt_read != null;
    const tile = (label, value, note = "") =>
      `<div class="stat-tile"><span>${escape(t(label))}</span><strong>${escape(value)}</strong>${note ? `<small>${escape(note)}</small>` : ""}</div>`;
    return `<section class="server-panel"><header>${icon("cpu")}<div><strong>${escape(t("serverTitle"))}</strong><small>${escape(Way.dots("Strata " + (engine.version || ""), engine.kv && "KV " + engine.kv, engine.drafting))}</small></div></header>` +
      `<div class="server-phase-line"><span>${escape(serverPhase(live) || t("serverIdle"))}</span>${reading ? `<small>${Way.ltr(`${formatNumber(live.prompt_read)} / ${formatNumber(live.prompt_total)}`)}</small>` : live.generated ? `<small>${formatNumber(live.generated)} ${escape(t("serverTokens"))}</small>` : ""}</div>` +
      (reading ? `<div class="server-progress"><i style="width:${Math.floor((100 * live.prompt_read) / live.prompt_total)}%"></i></div>` : "") +
      `<div class="stat-grid">` +
      tile("serverDecode", speed(live.tok_s_mean || last?.decode_tok_s), totals.draft_acceptance != null ? `${t("serverDrafts")} ${Way.ltr(Math.round(totals.draft_acceptance * 100) + "%")}` : "") +
      tile("serverPrefill", speed(live.prefill_tok_s), last?.hit_rate != null ? `${t("serverCacheHit")} ${Way.ltr(Math.round(last.hit_rate * 100) + "%")}` : "") +
      tile("serverGpu", gpu.util != null ? `${gpu.util}%` : "—", Way.dots(gpu.temp != null && Way.ltr(`${gpu.temp} °C`), gpu.power != null && Way.ltr(`${Math.round(gpu.power)} W`))) +
      tile("serverVram", Way.ltr(`${gib(gpu.mem_used)} / ${gib(gpu.mem_total)} GiB`), gpu.name || "") +
      tile("serverCpu", cpu.util != null ? `${formatNumber(cpu.util)}%` : "—", cpu.name || "") +
      tile("serverRam", Way.ltr(`${gib(ram.used)} / ${gib(ram.total)} GiB`)) +
      `</div>${sparkline(metrics.history.tok_s)}</section>`;
  }

  const activityTargets = new Set();
  let activityTimer = 0;
  function tickActivity(running) {
    clearTimeout(activityTimer);
    if (!running) return;
    activityTimer = setTimeout(() => {
      for (const node of [...activityTargets]) {
        if (node.isConnected && node.querySelector(".stat-grid")) renderActivity(node);
        else activityTargets.delete(node);
      }
    }, 1000);
  }

  /* The chat's cost so far (this turn's while it runs) and what the next request will cost: with
     the server's cache still warm and read anew. Only for a chat on OpenRouter. */
  function costTiles(context, running, stats) {
    const chat = costs.chatCost();
    if (!costs.openRouterChat() && !chat) return "";
    const tile = (label, value, note, title = "") =>
      `<div class="stat-tile cost-tile"${title ? ` title="${escape(title)}"` : ""}><span>${escape(t(label))}</span><strong>${escape(value)}</strong>${note ? `<small>${escape(note)}</small>` : ""}</div>`;
    // While a turn runs its calls are priced as they end; the answer keeps the sum when it is done.
    const live = running && typeof stats.cost_turn === "number" ? stats.cost_turn : null;
    const turn = live != null ? t("costTurnNote").replace("{cost}", costs.money(live)) : "";
    const total = chat || live != null ? Way.ltr((chat?.estimated ? "≈" : "") + costs.money((chat?.usd || 0) + (live || 0))) : "—";
    const next = costs.nextRequest(context);
    let nextValue = "—", nextNote = t("costNoPrices");
    if (next?.free) {
      nextValue = t("costFree");
      nextNote = "";
    } else if (next && !next.begun) {
      nextNote = t("costNextFirst");
    } else if (next) {
      const cold = costs.span(next.cold);
      if (next.cached && next.warm) {
        nextValue = Way.ltr("≈" + costs.span(next.cached));
        nextNote = t("costNextWarm").replace("{cold}", cold);
      } else {
        nextValue = Way.ltr("≈" + cold);
        nextNote = next.cached ? t("costNextCold").replace("{cached}", costs.span(next.cached)) : t("costNextNoCache");
      }
    }
    // A stronger model's advice and the models the agent called have prices of their own.
    const others = chat?.others ? `${t("statsOthers")}: ${costs.money(chat.others)}` : "";
    return tile("costChat", total, Way.dots(turn || (chat?.estimated ? t("costEstimatedNote") : ""), others), chat?.estimated ? t("costEstimatedTitle") : "") +
      (costs.openRouterChat() || chat?.answers
        ? tile("costNext", nextValue, nextNote, t("costNextHelp") + (next?.provider ? "\n" + t("providerChipTitle").replace("{provider}", next.provider) : "")) : "");
  }

  function renderActivity(target = $("#details-content")) {
    if (target.id === "details-content" && !(state.details && state.tab === "activity" && !state.openFile)) return;
    const stats = state.current?.stats || {};
    const changes = state.current?.changes;
    const { limit, used, percent, exact } = contextUsage();
    const metric = (key, value, note = "") =>
      `<div class="stat-tile"><span>${escape(t(key))}</span><strong>${escape(value)}</strong>${note ? `<small>${note}</small>` : ""}</div>`;
    const running = isRunning();
    const live = running && stats.turn_started ? (stats.in_tok || 0) + (stats.out_tok || 0) : 0;
    const source = stats.ctx_source ? t(stats.ctx_source === "api" ? "contextFromApi" : "contextManual") : "";
    const providers = { strata: "Strata", llamacpp: "llama.cpp", ollama: "Ollama", openrouter: "OpenRouter", anthropic: "Anthropic (Claude)" };
    const engine = Way.dots(providers[stats.provider] || stats.provider,
      stats.reasoning ? `${t("reasoningLabel")}: ${stats.reasoning === "off" ? t("reasoningOff") : stats.reasoning}` : "");
    // The panel's own markup is redrawn often; the blocks beside it (the app's built-in ones under
    // the figures, the user's at the end) are kept, so their frames are not reloaded every time.
    let main = target.querySelector(":scope > .activity-main");
    let builtins = target.querySelector(":scope > .ext-host.builtin");
    let rest = target.querySelector(":scope > .activity-rest");
    let blocks = target.querySelector(":scope > .ext-host.user");
    if (!main || !builtins || !rest || !blocks) {
      target.replaceChildren();
      target._markup = null;
      [main, builtins, rest, blocks] = ["activity-main", "ext-host builtin", "activity-rest", "ext-host user"].map((name) => {
        const node = document.createElement("div");
        node.className = name;
        return node;
      });
      target.append(main, builtins, rest, blocks);
    }
    extensionBlocks.mount(builtins, "activity", { server: () => server.metrics }, null, "builtin");
    extensionBlocks.mount(blocks, "activity", { server: () => server.metrics }, null, "user");
    setMarkup(main,
      `<div class="stat-context"><span class="context-ring large ${percent >= 80 ? "warn" : ""}" style="--fill:${percent}%"><b>${percent}%</b></span><div><strong>${escape(t("contextUsed"))}</strong><span>${escape(Way.ltr(`${exact || !used ? "" : "≈"}${formatNumber(used)} / ${formatNumber(limit)}`))}</span><small>${escape(Way.dots(stats.model || state.model || "—", source, used ? t(exact ? "contextFromServer" : "contextEstimated") : ""))}</small>${engine ? `<small>${escape(engine)}</small>` : ""}</div></div>` +
      `<div class="stat-grid">` +
      metric("elapsedTotal", duration(workSeconds(stats)), running ? escape(t("running")) : "") +
      metric("speed", stats.tps ? `${Way.ltr((stats.tps_estimated ? "≈" : "") + formatNumber(stats.tps))} ${t("tokenSecond")}` : "—", escape(t("speedHint"))) +
      metric("tokensIn", formatNumber(stats.in_tok || 0)) +
      metric("tokensOut", Way.ltr((running ? "≈" : "") + formatNumber(stats.out_tok || 0))) +
      metric("tokensTotal", Way.ltr((stats.total_estimated || live ? "≈" : "") + formatNumber((stats.total_tok || 0) + live))) +
      metric("toolCallsTotal", formatNumber(toolCallCount())) +
      costTiles(used, running, stats) +
      `</div>`);
    setMarkup(rest,
      serverSection() +
      (ownChanges(changes)?.count
        ? `<button class="stat-changes" data-action="view-session-changes">${icon("diff")}<span>${escape(plural("filesChanged", ownChanges(changes).count))}</span><b class="added">+${formatNumber(changes.added || 0)}</b><b class="removed">−${formatNumber(changes.removed || 0)}</b></button>`
        : `<div class="stat-changes muted">${icon("diff")}<span>${escape(t("noSessionChanges"))}</span></div>`) +
      (state.current
        ? `<button class="file-row" data-action="diagnostics">${icon("terminal")}<span>${escape(t("diagnostics"))}</span>${icon("chevron-right")}</button>`
        : `<div class="sidebar-empty">${escape(t("noActivity"))}</div>`));
    activityTargets.add(target);
    tickActivity(running);
  }

  /* Settings changed and not saved: closing asks first (Save and close / Close without saving /
     Keep editing). Other dialogs close at once. */
  const SECRET_FIELDS = ["api_key", "telegram_token", "clear_api_key", "clear_telegram_token",
    "web_render_key", "clear_web_render_key"];
  // Clicks that do not change the draft; anything else in Settings counts as a change.
  const SETTINGS_SAFE_ACTIONS = new Set(["proxy-add", "proxy-edit", "proxy-cancel", "proxy-save", "proxy-delete", "proxy-check",
    "proxy-copy", "settings-tab", "about-copy", "notebook-from-settings", "close-modal", "settings-maximize", "settings-keep", "settings-hit",
    "desktop-notify-test", "make-shortcut", "terminal-command", "terminal-command-copy",
    "settings-discard", "settings-save-close", "save-settings", "test-connection", "voice-check", "speech-check", "notify-test", "telegram-find", "telegram-chat", "extensions-folder",
    "extensions-reload", "extension-docs-copy", "theme-docs-copy", "theme-docs-save", "theme-template",
    "stats-days", "stats-refresh", "stats-metric", "stats-open", "stats-day",
    "check-add", "check-edit", "rule-tool", "mcp-rule-tool", "rule-pick", "rule-by-hand", "mcp-rule-by-hand", "rule-edit", "rule-cancel", "hook-pick", "hook-try", "hook-copy", "phone-code", "phone-revoke", "phone-refresh", "mcp-edit", "mcp-cancel",
    // Opening an empty form changes nothing yet: closing Settings then asks nothing.
    "server-new", "prompt-new", "command-new", "webhook-add", "channel-add", "server-cancel", "prompt-cancel",
    "command-cancel", "webhook-cancel", "channel-cancel", "mcp-rule-cancel", "connection-use", "connection-new", "connection-cancel", "connection-save", "connection-rename", "connection-delete", "secret-save", "secret-cancel", "secret-edit"]);
  let pressedOn = null;
  document.addEventListener("pointerdown", (event) => { pressedOn = event.target; }, true);
  // "Reset" keeps the focus where it is: leaving a field applies it (a new text size moves the
  // page), and the button would move away from under the pointer before the click.
  document.addEventListener("mousedown", (event) => {
    if (event.target.closest?.('[data-action="setting-reset"]')) event.preventDefault();
  });

  // The app's own browser among the servers: the user may have given it another name.
  function browserServers() {
    const names = (state.catalog.mcp || []).filter((row) => row.browser).map((row) => row.name);
    return names.length ? names : ["browser"];
  }

  function settingsChanged() {
    if (!state.settingsDraft || !$(".settings-modal")) return false;
    captureSettings();
    if ([controls, prompts, ownCommands, ownKeys, ...KEPT_FORMS.map(([, forms]) => forms)].some((forms) => forms.unsaved())) return true;
    if (!state.settingsTouched) return false;
    const draft = state.settingsDraft;
    if (SECRET_FIELDS.some((key) => (typeof draft[key] === "string" ? draft[key].trim() : draft[key]))) return true;
    return Object.keys(draft).some((key) => !SECRET_FIELDS.includes(key) && !sameSetting(draft[key], state.settingsBase[key]));
  }
  /* Fields of Settings that are no setting and have a button of their own (a theme pasted, a new profile's name, a skill's
     address), by their data-loose: what is typed there stays while the page is drawn anew, until it is used. */
  const loose = new Map();
  const sameSetting = (a, b) => (a && typeof a === "object") || (b && typeof b === "object")
    ? JSON.stringify(a ?? null) === JSON.stringify(b ?? null)
    : String(a ?? "") === String(b ?? "");
  /* What the app keeps while the window is open (a proxy added, a rule from a chat's card, another window's Save)
     reaches its draft too. settingsBase: the settings the draft began from; where the draft differs from them, the
     user changed it, and that stays. */
  function followSettings() {
    if (!state.settingsDraft || !$(".settings-modal")) return;
    captureSettings();
    const draft = state.settingsDraft, base = state.settingsBase, now = draftOf(state.settings);
    for (const key of Object.keys(now)) {
      if (sameSetting(now[key], base[key]) || !sameSetting(draft[key], base[key])) continue;
      draft[key] = now[key];
      const field = $(`#settings-main [data-setting="${key}"]`);
      if (!field) continue;
      if (field.type === "checkbox") field.checked = !!now[key];
      else field.value = now[key] ?? "";
      if (field.matches("select")) InlineSelect.refresh(field);
    }
    state.settingsBase = now;
  }

  /* A question over what is open (a window stays as it is under it, the page has one of its own):
     Cancel or Esc answers no. In place of the browser's own confirm box, and of a dialog that would
     close the window it was asked from. */
  /* What may end the chat's engine: while something of the agent's runs in the background, the user is
     asked first whether to stop it or to stay with the engine as it is. null: neither. */
  async function engineRpc(method, args) {
    const result = await rpc(method, args);
    if (result?.ask !== "background") return result;
    const list = result.running.map((name) => `«${name}»`).join(", ");
    const other = result.model && args.model && result.model !== args.model;
    const choice = await ask({ title: t("backgroundAsk"), text: t("backgroundAskText").replace("{list}", list), yes: t("backgroundAskStop"),
      other: !result.stay ? "" : other ? t("backgroundAskStay").replace("{model}", basename(result.model)) : t("backgroundAskSame") });
    if (!choice) return null;
    return rpc(method, { ...args, background: choice === "other" ? "stay" : "stop" });
  }

  /* other: a third choice, the answer "other". first: the yes is what Enter gives. */
  function ask({ title, text = "", yes, danger = true, other = "", body = null, first = false }) {
    presses.clear(); // the question has the word now, and may go with its window unanswered
    return new Promise((resolve) => {
      const layer = [...document.querySelectorAll("#modal-root .modal, body > .modal-overlay .modal")].pop();
      const host = layer || Object.assign(document.createElement("div"), { className: "modal-overlay" });
      if (!layer) $("#modal-root").append(host);
      const box = document.createElement("div");
      box.className = "settings-confirm";
      box.setAttribute("role", "alertdialog");
      box.setAttribute("aria-modal", "true");
      box.setAttribute("aria-label", title);
      box.innerHTML = `<div class="settings-confirm-box"><h3>${escape(title)}</h3>${text ? `<p>${escape(text)}</p>` : ""}` +
        `<div class="settings-confirm-actions"><button class="btn" data-confirm="no">${escape(t("cancel"))}</button>` +
        (other ? `<button class="btn" data-confirm="other">${escape(other)}</button>` : "") +
        `<button class="btn ${danger ? "danger" : "primary"}" data-confirm="yes">${escape(yes)}</button></div></div>`;
      if (body) box.querySelector(".settings-confirm-actions").before(body);
      box.answer = (value) => {
        box.remove();
        if (!layer) host.remove();
        resolve(value);
      };
      box.addEventListener("click", (event) => {
        const choice = event.target.closest("[data-confirm]")?.dataset.confirm;
        if (choice) box.answer(choice === "other" ? "other" : choice === "yes");
      });
      host.append(box);
      box.querySelector(`[data-confirm="${first ? "yes" : "no"}"]`).focus();
    });
  }

  /* "Answer again" asks first (Settings -> Appearance): a chance press is another request to the model. */
  async function mayAnswerAgain() {
    if (state.settings.confirm_regenerate === false) return true;
    const last = state.current.messages.at(-1), kept = state.settings.answer_variants !== false;
    const never = Object.assign(document.createElement("label"), { className: "confirm-never" });
    never.innerHTML = `<input type="checkbox"><span>${escape(t("againAskOff"))}</span>`;
    const text = [filled("againAskText", { model: basename(state.model) || t("model") }), t(kept ? "againAskKept" : "againAskLost"),
      last?.turn_files?.length && !last.reverted ? t("againAskFiles") : ""].filter(Boolean).join(" ");
    if (!await ask({ title: t("againAsk"), text, yes: t("regenerate"), danger: !kept, body: never })) return false;
    if (never.firstChild.checked) {
      takeSettings(await rpc("save_settings", { confirm_regenerate: false }));
      toast(t("againAskOffDone"));
    }
    return true;
  }

  let nextWindow = null; // opened once the window that is asked about has closed
  /* A window in place of the open one: what was typed there is asked about first, as its cross does. */
  const instead = (open) => ($("#modal-root").children.length && !$(".setup-modal") ? requestCloseModal(open) : open());
  /* The same by a key. The schemes window is a place of work and stays open. */
  const freely = (open) => { if (!$(".schemes-modal, .settings-confirm")) instead(open); };
  /* then: another window, wanted over this one by its key. */
  async function requestCloseModal(then = null) {
    if (saving) return; // what is being kept cannot be called back: the window closes by itself in a moment
    if (schemesPage.holdsClose(then)) return;  // a scheme with changes not saved: asked first
    nextWindow = then;
    // A window with text typed and not saved (a message being edited, a new task, the project's instructions).
    const open = [...document.querySelectorAll("#modal-root .modal")].pop();
    if (open?.kept) await open.kept(); // a field just left is on its way to the app, which may refuse what is in it
    if (open?.isConnected && open.unsaved?.()) {
      if (open.querySelector(".settings-confirm")) return;
      if (!await ask({ title: t("settingsUnsavedTitle"), text: t("textUnsavedText"), yes: t("settingsDiscard") })) {
        nextWindow = null;
        return;
      }
    }
    // Out of the first start's steps before their end: the language, look and size chosen so far are kept.
    if ($(".setup-modal")) {
      await setup.skip();
      return;
    }
    if (!settingsChanged() && !($(".settings-modal") && programsPage.unsaved())) {
      closeModal();
      return;
    }
    const dialog = $(".settings-modal");
    if (dialog.querySelector(".settings-confirm")) return;
    dialog.insertAdjacentHTML("beforeend",
      `<div class="settings-confirm" role="alertdialog" aria-modal="true" aria-labelledby="settings-confirm-title"><div class="settings-confirm-box">` +
      `<h3 id="settings-confirm-title">${escape(t("settingsUnsavedTitle"))}</h3><p>${escape(t("settingsUnsavedText"))}</p>` +
      `<div class="settings-confirm-actions"><button class="btn" data-action="settings-keep">${escape(t("settingsKeepEditing"))}</button>` +
      `<button class="btn danger" data-action="settings-discard">${escape(t("settingsDiscard"))}</button>` +
      `<button class="btn primary" data-action="settings-save-close">${escape(t("settingsSaveClose"))}</button></div></div></div>`);
    dialog.querySelector('[data-action="settings-keep"]').focus();
  }

  /* toPrompt: what was chosen in the window leads to the chat. Else the focus goes back to what opened it (access.js). */
  function closeModal(toPrompt = false) {
    InlineSelect.close();
    closePopover();
    if (state.settingsDraft) {
      voicePage.leave();
      locksPage.reset(); // a secret typed and let go does not stay in the page
      state.settingsDraft = null;
      applyTheme();
    }
    $("#modal-root").replaceChildren();
    access.follow(toPrompt);
    const then = nextWindow;
    nextWindow = null;
    then?.();
  }

  /* What one turn changed with the file tools; it can be put back (with every later turn). */
  async function turnFilesDialog(messageId) {
    const messages = state.current?.messages || [];
    const message = messages.find((row) => row.id === messageId);
    if (!message) return;
    // Of an earlier turn the page knows only how many there were (sim_gui/page_view.py).
    const written = Array.isArray(message.turn_files) ? message.turn_files : message.turn_files ? await rpc("turn_files", { id: state.current.id, message_id: messageId }) : [];
    const files = [...new Map(written.map((row) => [row.path, row])).values()];
    const later = messages.slice(messages.indexOf(message) + 1)
      .filter((row) => row.role === "assistant" && row.turn_files?.length && !row.reverted).length;
    const id = escape(message.id);
    // What a revert of this turn leaves as it is, said before the press (sim_gui/engine/command_snapshots.py).
    const beyond = message.turn_beyond || [], unseen = beyond.some((row) => row.path === state.current.project && ["large", "git", "failed"].includes(row.why));
    $("#modal-root").innerHTML =
      `<div class="modal-overlay"><section class="modal compact-modal wide-modal turn-files-modal" role="dialog" aria-modal="true">` +
      `<header class="modal-header"><h2>${escape(t("turnFilesTitle"))}</h2><button class="icon-button" data-action="close-modal" aria-label="${escape(t("close"))}">${icon("close")}</button></header>` +
      `<div class="compact-modal-body">${message.reverted ? `<p class="notice-block">${escape(t("turnAlreadyReverted"))}</p>` : ""}` +
      beyond.map((row) => `<p class="notice-block" title="${escape(row.path)}">${escape(t("turnBeyond_" + row.why).replace("{path}", () => chatAids.relative(row.path) || row.path))}</p>`).join("") +
      `<p class="settings-description">${escape(t(state.settings.command_snapshots === false || unseen ? "turnFilesHelp" : "turnFilesHelpCommands"))}</p><div class="turn-file-list">` +
      files.map((row) => `<button class="change-file" data-action="turn-diff" data-message="${id}" data-path="${escape(row.path)}"><span class="change-file-name" title="${escape(row.path)}">${icon(!row.after_hash ? "trash" : row.backup ? "edit" : "plus")}<span>${escape(chatAids.relative(row.path))}</span></span></button>`).join("") +
      `</div><div class="turn-diff" id="turn-diff" hidden></div></div>` +
      `<footer class="settings-footer"><span>${later && !message.reverted ? escape(t("turnRevertLater").replace("{count}", later)) : ""}</span><div>` +
      `<button class="btn" data-action="close-modal">${escape(t("close"))}</button>` +
      (message.reverted || !files.length ? "" : `<button class="btn danger" data-action="turn-revert" data-message="${id}">${escape(t("turnRevert"))}</button>`) +
      `</div></footer></section></div>`;
  }

  async function runPageCommand(command) {
    switch (command?.action) {
      case "new_chat":
        await startChat();
        break;
      case "settings":
        await instead(() => settingsModal(command.tab || "general"));
        break;
      case "prompt":
        await startChat();
        setPrompt(String(command.text || ""));
        break;
      case "chat":
        if (String(command.id).startsWith("watch:")) await instead(() => watchersPage.open(command.id.slice(6)));
        else if (state.sessions.some((row) => row.id === command.id)) await selectSession(command.id);
        break;
    }
  }

  /* Bookmarks: the messages marked to be found again, in this chat or in every chat. */
  /* /goal: what this chat works toward, how long it has, the checks so far and what the last one
     said; Continue when it waits for the user, × to drop it. */
  const goalMinutes = (goal) => Math.max(0, Math.round((Date.now() / 1000 - goal.started) / 60));
  function goalState(goal) {
    return goal.paused ? t("goalPausedShort_" + goal.paused) : goal.checking ? t("goalChecking")
      : goal.waiting ? t("goalWaiting") : t("goalWorking");
  }
  function renderGoalBar() {
    const goal = state.current?.goal, bar = $("#goal-bar");
    bar.classList.toggle("hidden", !goal);
    bar.classList.toggle("paused", !!goal?.paused);
    if (!goal) return;
    const meta = t("goalMeta").replace("{minutes}", goalMinutes(goal)).replace("{turns}", goal.turns || 0).replace("{checks}", goal.checks || 0);
    setMarkup(bar,
      `<button class="goal-main" data-action="goal-status" title="${escape(t("goalStatus"))}"><span class="goal-mark" aria-hidden="true">◎</span>` +
      `<span class="goal-text"><strong title="${escape(goal.condition)}">${escape(goal.condition)}</strong>` +
      `<small>${escape(goalState(goal))} · ${escape(meta)}${goal.reason ? ` · <span title="${escape(goal.reason)}">${escape(goal.reason)}</span>` : ""}</small></span></button>` +
      (goal.paused ? `<button class="btn small" data-action="goal-resume">${escape(t("goalResume"))}</button>` : "") +
      `<button class="icon-button small" data-action="goal-clear" title="${escape(t("goalClear"))}" aria-label="${escape(t("goalClear"))}">${icon("close")}</button>`);
  }
  function goalDialog() {
    closePopover();
    const goal = state.current?.goal, last = state.current?.goal_last;
    const row = (label, value) => value === "" || value == null ? "" : `<div class="goal-row"><span>${escape(t(label))}</span><strong>${escape(String(value))}</strong></div>`;
    let body;
    if (goal)
      body = row("goalCondition", goal.condition) + row("goalStateLabel", goalState(goal)) +
        row("goalElapsed", t("goalMinutes").replace("{minutes}", goalMinutes(goal))) + row("goalTurns", goal.turns || 0) +
        row("goalChecks", goal.checks || 0) + row("goalLastReason", goal.reason || "");
    else if (last)
      body = `<p class="settings-description">${escape(t("goalNone"))}</p>` + row("goalLast_" + last.status, last.condition) +
        row("goalElapsed", t("goalMinutes").replace("{minutes}", Math.round((last.elapsed || 0) / 60))) +
        row("goalTurns", last.turns || 0) + row("goalChecks", last.checks || 0) + row("goalLastReason", last.reason || "");
    else body = `<p class="settings-description">${escape(t("goalNone"))}</p>`;
    $("#modal-root").innerHTML =
      `<div class="modal-overlay"><section class="modal goal-modal" role="dialog" aria-modal="true" aria-label="${escape(t("goalTitle"))}">` +
      `<div class="modal-header"><h2>${escape(t("goalTitle"))}</h2><button class="icon-button" data-action="close-modal" aria-label="${escape(t("close"))}">${icon("close")}</button></div>` +
      `<div class="goal-body">${body}<p class="goal-hint">${escape(t("goalHint"))}</p></div>` +
      `<footer class="settings-footer"><span></span><div>${goal ? `<button class="btn" data-action="goal-clear">${escape(t("goalClear"))}</button>` : ""}` +
      `<button class="btn primary" data-action="close-modal">${escape(t("close"))}</button></div></footer></section></div>`;
  }

  /* Command palette (Ctrl+Shift+P): every action and every setting, found by typing. */
  let paletteRows = [], paletteShown = [], paletteIndex = 0;
  function clickAction(action, data = {}) {
    // The same path as the button that does it elsewhere in the app.
    const node = document.createElement("button");
    node.hidden = true;
    Object.assign(node.dataset, { action, ...data });
    document.body.append(node);
    node.click();
    node.remove();
  }
  /* What the app does at a word, each line by a name that is the same in every language (a key of the user's own knows it by that).
     every: those too that have nothing to do just now, marked off. still: it changes the window as it is and opens no other.
     says: what has changed, when a key did it and nothing else tells. aside: it has a key of its own and no place in the palette. */
  function appCommands(every = false) {
    const chat = state.current, busy = isRunning(), planned = chatMode().planning_enabled !== false, key = (name) => controls.shortcutOf(name);
    const line = (id, icon, label, run, more = {}) => ({ id, icon, label, hint: "", run, group: "", also: calledAlso(id), ...more });
    return [
      line("new", "plus", t("newSession"), () => startChat(), { hint: key("new") }),
      line("search", "search", t("searchSessions"), () => searchModal(), { hint: key("search") }),
      line("previous-chat", "arrow-left", t("previousChat"), () => ownKeys.previousChat(), { often: true, help: t("previousChatHelp") }),
      line("waiting-chat", "shield", t("waitingChat"), () => ownKeys.waitingChat(), { often: true, help: t("waitingChatHelp") }),
      line("settings", "settings", t("settings"), () => settingsModal(), { hint: key("settings") }),
      line("help", "keyboard", t("shortcutsSheet"), () => shortcutSheet(), { hint: key("help") }),
      line("notes", "note", t("notes"), () => notesPage.open({ kind: "notes" })),
      line("bookmarks", "bookmark", t("bookmarksAll"), () => notesPage.open({ kind: "bookmarks", scope: "all" })),
      line("bookmarks-chat", "bookmark", t("bookmarksChat"), () => notesPage.open({ kind: "bookmarks", scope: "chat" }), { off: !chat }),
      line("sidebar", "panel-" + access.side("sidebar_side"), t("shortcutSidebar"), () => document.body.classList.toggle("sidebar-hidden"), { hint: key("sidebar"), still: true }),
      line("details", "panel-" + access.side("details"), t("shortcutDetails"), () => toggleDetails(), { hint: key("details"), still: true }),
      line("terminal", "terminal", t("shortcutTerminal"), () => toggleTerminal(), { hint: key("terminal") }),
      line("palette", "command", t("palette"), () => commandPalette(), { aside: true }),
      ...[["message-previous", "arrow-up"], ["message-next", "arrow-down"], ["tab-previous", "arrow-left"], ["tab-next", "arrow-right"]].map(([name, icon]) =>
        line(name, icon, t(DesktopControls.KEYS[name][1]), () => chatAids.move(name), { off: !chat, still: true, aside: true })),
      line("statistics", "activity", t("paletteStatistics"), () => openPanel("activity"), { off: !chat }),
      line("changes", "diff", t("paletteChanges"), () => openPanel("changes"), { off: !chat }),
      line("files", "folder", t("paletteFiles"), () => openFilesTab(), { off: !currentProject() }),
      line("planning", "plan", t(planned ? "palettePlanOff" : "palettePlanOn"), () => clickAction("toggle-planning"), { name: t("plan"), help: t("ownKeySwitch"), still: true, says: filled(planned ? "ownKeyOff" : "ownKeyOn", { name: t("plan") }) }),
      ...permissions.map(([mode, label, ic]) => [mode, ic, `${t("palettePermission")}: ${t(label)}`]).map(([mode, ic, label]) => line("permission:" + mode, ic, label, () => clickAction("set-permission", { value: mode }), { still: true, says: label })),
      line("model", "cpu", t("paletteModel"), () => modelMenu($("#model-button"))),
      ...connections.commands(every).map((row) => ({ group: "", ...row })),
      line("rename", "edit", t("rename"), () => clickAction("session-edit", { id: chat.id }), { off: !chat }),
      line("export", "export", t("exportSession"), () => clickAction("export", { id: chat.id }), { off: !chat }),
      line("archive", "archive", t(chat?.archived ? "unarchive" : "archive"), () => clickAction("archive", { id: chat.id }), { off: !chat, name: t("archive") }),
      line("compact", "refresh", t("paletteCompact"), () => extensionActions.compact(), { off: !chat || busy }),
      line("stop", "stop", t("shortcutStop"), () => stopNow(), { hint: key("stop"), off: !busy, still: true }),
      line("trash", "trash", t("trash"), () => clickAction("trash")),
      line("memory", "book", t("memoryPage"), () => clickAction("notebook")),
      line("schemes", "layers", t("schemes"), () => clickAction("schemes-open")),
      line("tasks", "board", t("tasks"), () => tasksPage.open(), { off: !(state.settings.task_queue || state.settings.task_board) }),
      line("actions", "zap", t("shownTitle"), () => shownPage.open(), { off: state.settings.show_once === false }),
      line("library", "books", t("library"), () => projectLibrary.open(), { off: !state.settings.project_library }),
      line("watchers", "eye", t("watchers"), () => watchersPage.open(), { off: !state.settings.watchers }),
      line("study", "cap", t("study"), () => openStudyTab(), { off: !state.settings.study }),
      line("instructions", "files", t("projectInstructions"), () => clickAction("instructions")),
      line("import", "import", t("importSession"), () => clickAction("import")),
    ].filter((row) => every || !(row.off || row.aside));
  }
  /* Every setting, as Settings' own search finds it. */
  function settingsRows() {
    const temporary = !state.settingsDraft;
    if (temporary) state.settingsDraft = draftOf(state.settings);
    try {
      return settingsIndex ||= buildSettingsIndex();
    } finally {
      if (temporary) state.settingsDraft = null;
    }
  }
  async function openSetting(row) {
    await settingsModal(row.tab);
    if (row.key || row.label !== t(row.tab)) showSetting(row.tab, row.key, row.label);
  }
  function paletteCommands() {
    const rows = appCommands().map((row) => ({ ...row, own: "command:" + row.id }));
    for (const row of settingsRows())
      rows.push({ icon: "settings", label: row.label, hint: Way.dots(t(row.tab), row.section), group: t("settings"), also: row.also, more: `${row.help} ${row.more}`, run: () => openSetting(row),
        own: ownKeys.placeOf(row) && "setting:" + ownKeys.placeOf(row) });
    return rows;
  }
  function commandPalette() {
    if ($("#modal-root").children.length) return;
    closePopover();
    paletteRows = paletteCommands();
    $("#modal-root").innerHTML =
      `<div class="modal-overlay"><section class="modal search-modal palette-modal" role="dialog" aria-modal="true" aria-label="${escape(t("palette"))}">` +
      `<div class="search-header">${icon("command")}<input id="palette-search" role="combobox" aria-expanded="true" aria-label="${escape(t("palette"))}" placeholder="${escape(t("palettePlaceholder"))}" autocomplete="off" spellcheck="false"><kbd>Esc</kbd></div>` +
      `<div class="search-results" id="palette-results"></div><button class="palette-assign" id="palette-assign" data-action="own-key-assign" hidden>${icon("keyboard")}${escape(t("ownKeyAssign"))}</button></section></div>`;
    $("#palette-results").addEventListener("pointermove", (event) => { const at = $$("#palette-results .palette-row").indexOf(event.target.closest(".palette-row")); if (at >= 0 && at !== paletteIndex) paletteAt(at); });
    $("#palette-results").addEventListener("scroll", offerKey);
    renderPalette("");
    roles.listed($("#palette-search"), $("#palette-results"), ".palette-row");
    $("#palette-search").focus();
  }
  function renderPalette(query) {
    const words = query.toLowerCase().split(/\s+/).filter(Boolean);
    paletteShown = Finder.pick(query, paletteRows.map((row, index) => ({ ...row, index })), (row) => [row.label, row.also, [row.hint, row.group, row.note, row.help, row.more].join(" ")])
      // Actions before settings while nothing is typed.
      .slice(0, words.length ? 60 : 40);
    paletteIndex = 0;
    $("#palette-results").innerHTML = paletteShown.length
      ? paletteShown.map((row, position) =>
        `<button class="search-result palette-row${position === 0 ? " active" : ""}" data-action="palette-run" data-index="${row.index}">${icon(row.icon)}` +
        `<span><strong>${words.length ? highlighted(row.label, words) : escape(row.label)}</strong>${row.group || row.note ? `<small>${escape(row.note || Way.dots(row.group, row.hint))}</small>` : ""}</span>` +
        `${paletteKey(row) ? `<kbd>${escape(paletteKey(row))}</kbd>` : ""}</button>`).join("")
      : `<div class="sidebar-empty">${escape(t("noResults"))}</div>`;
    offerKey();
  }
  /* The key a line has: the user's own first, then the app's. */
  const paletteKey = (row) => (row.own && controls.keyName(ownKeys.keysOf(row.own))) || (row.group ? "" : row.hint);
  function paletteAt(at) {
    paletteIndex = at;
    $$("#palette-results .palette-row").forEach((row, position) => row.classList.toggle("active", position === at));
    offerKey();
  }
  /* "Give it a key", over the end of the line that is chosen: a button of its own, as a line of the list is one already. */
  function offerKey() {
    const button = $("#palette-assign"), node = $$("#palette-results .palette-row")[paletteIndex], row = paletteShown[paletteIndex];
    if (!button) return;
    const list = $("#palette-results").getBoundingClientRect(), at = node?.getBoundingClientRect();
    button.hidden = !row?.own || !!paletteKey(row) || at.top < list.top - 1 || at.bottom > list.bottom + 1;
    $$("#palette-results .palette-row").forEach((one) => { one.style.paddingInlineEnd = one === node && !button.hidden ? button.offsetWidth + 20 + "px" : ""; }); // a long name ends before it
    if (button.hidden) return;
    button.dataset.id = row.own;
    button.setAttribute("aria-label", `${t("ownKeyAssign")}: ${row.label}`);
    button.style.top = `${at.top + at.height / 2 - button.parentElement.getBoundingClientRect().top - button.parentElement.clientTop}px`;
  }
  function paletteKeys(event) {
    if (!["ArrowDown", "ArrowUp", "Enter"].includes(event.key) || !paletteShown.length) return false;
    event.preventDefault();
    if (event.key === "Enter") {
      runPalette(paletteShown[paletteIndex].index).catch((error) => toast(error.message, true));
      return true;
    }
    const rows = $$("#palette-results .palette-row"), at = (paletteIndex + (event.key === "ArrowDown" ? 1 : -1) + rows.length) % rows.length;
    rows[at].scrollIntoView({ block: "nearest" });
    paletteAt(at);
    return true;
  }
  async function runPalette(index) {
    const row = paletteRows[index];
    closeModal();
    if (row) await row.run();
  }

  /* The keys of the app on one page (F1). */
  function shortcutSheet() {
    closePopover();
    const keys = controls.shortcutList().filter(([key]) => key).concat([
      ["Shift+Enter", t("sheetNewLine")], ...(codeBlocks.on() ? [["```", t("codeBlock")]] : []), ["Esc", t("sheetEscape")], ["↑ / ↓", t("sheetHistory")],
      ["1–9", t("sheetOptions")], ["Ctrl+F", t("sheetSettingsSearch")], [t("sheetClickKeys"), t("sheetChoose")],
      ["Ctrl+V", t("sheetPaste")], ["← / →, Delete", t("sheetTabs")],
    ]);
    const own = ownKeys.sheet(), part = (rows) => `<dl class="sheet">${rows.map(([key, label]) => `<div><dt><kbd>${escape(key)}</kbd></dt><dd>${escape(label)}</dd></div>`).join("")}</dl>`;
    $("#modal-root").innerHTML =
      `<div class="modal-overlay"><section class="modal compact-modal shortcut-sheet" role="dialog" aria-modal="true" aria-label="${escape(t("shortcutsSheet"))}">` +
      `<header class="modal-header"><h2>${escape(t("shortcutsSheet"))}</h2><button class="icon-button" data-action="close-modal" aria-label="${escape(t("close"))}">${icon("close")}</button></header>` +
      `<div class="compact-modal-body" tabindex="0" role="region" aria-label="${escape(t("shortcutsSheet"))}">${own.length ? `<h3 class="sheet-part">${icon("keyboard")}${escape(t("ownKeysYours"))}</h3>${part(own)}<h3 class="sheet-part">${escape(t("ownKeysReady"))}</h3>` : ""}${part(keys)}` +
      `<p class="settings-description">${escape(t("sheetChange"))}</p></div></section></div>`;
    $("#modal-root .icon-button").focus();
  }

  function searchModal() {
    closePopover();
    $("#modal-root").innerHTML =
      `<div class="modal-overlay"><section class="modal search-modal" role="dialog" aria-modal="true" aria-label="${escape(t("searchSessions"))}"><div class="search-header">${icon("search")}<input id="session-search" placeholder="${escape(t("searchSessions"))}"><kbd>Esc</kbd></div><div class="search-filters" id="search-filters"></div><div class="search-results" id="search-results"></div></section></div>`;
    renderSearchFilters();
    renderSearch("");
    $("#session-search").focus();
  }

  /* Titles match at once; the words inside every chat are searched in Python a moment later. */
  let searchTimer = 0, searchAsked = "";
  /* Filters: only bookmarks, only failed tool calls, a period, one folder. */
  function searchFiltered() {
    const filters = state.searchFilters;
    return !!(filters.bookmarks || filters.errors || filters.period || filters.folder);
  }
  function renderSearchFilters() {
    const filters = state.searchFilters;
    const folders = [...new Set(state.sessions.filter((row) => row.project && !row.temporary && !isTemporary(row.project)).map((row) => row.project))].sort();
    const chip = (name, ic, label) =>
      `<button class="filter-chip${filters[name] ? " on" : ""}" data-action="search-filter" data-filter="${name}" aria-pressed="${!!filters[name]}">${icon(ic)}${escape(t(label))}</button>`;
    $("#search-filters").innerHTML = chip("bookmarks", "bookmark", "searchOnlyBookmarks") + chip("errors", "bug", "searchOnlyErrors") +
      `<select id="search-period" aria-label="${escape(t("searchPeriod"))}">${["", "today", "week", "month"].map((value) =>
        `<option value="${value}" ${filters.period === value ? "selected" : ""}>${escape(t("searchPeriod_" + (value || "all")))}</option>`).join("")}</select>` +
      `<select id="search-folder" aria-label="${escape(t("searchFolder"))}"><option value="">${escape(t("searchFolderAll"))}</option>${folders.map((folder) =>
        `<option value="${escape(folder)}" ${filters.folder === folder ? "selected" : ""}>${escape(basename(folder))}</option>`).join("")}</select>`;
    $$("#search-filters select").forEach(InlineSelect.attach);
  }
  function searchSince(period) {
    if (!period) return "";
    const start = new Date();
    if (period === "today") start.setHours(0, 0, 0, 0);
    else start.setDate(start.getDate() - (period === "week" ? 7 : 30));
    return start.toISOString();
  }
  function renderSearch(query) {
    const words = query.toLowerCase().split(/\s+/).filter(Boolean);
    const filtered = searchFiltered();
    const matches = state.sessions
      .filter((session) => {
        const text = `${session.title} ${isTemporary(session.project) ? t("temporaryFolder") : session.project}`.toLowerCase();
        return words.every((word) => text.includes(word));
      })
      .slice(0, words.length ? 20 : 70);
    const titles = matches.length
      ? matches
          .map(
            (session) =>
              `<button class="search-result" data-action="search-select" data-id="${escape(session.id)}">${icon("chat")}<span><strong>${escape(session.title || t("untitled"))}</strong><small>${escape(Way.dots(folderName(session.project), dateLabel(session.updated), session.archived && t("archiveLabel")))}</small></span>${icon("arrow-up-right")}</button>`,
          )
          .join("")
      : "";
    const deep = words.join("").length >= 2 || filtered;
    // With a filter on, only the words inside the chats are looked at.
    const inChats = `<div class="search-section" id="search-hits-head">${escape(t("searchInChats"))}</div><div id="search-hits"><div class="sidebar-empty">${escape(t("searchSearching"))}</div></div>`;
    $("#search-results").innerHTML = filtered ? inChats :
      (deep && titles ? `<div class="search-section">${escape(t("searchTitles"))}</div>` : "") +
      (titles || (deep ? "" : `<div class="sidebar-empty">${escape(t("noResults"))}</div>`)) +
      (deep ? inChats : "");
    clearTimeout(searchTimer);
    searchAsked = query;
    if (deep) searchTimer = setTimeout(() => searchContents(query), 250);
  }

  function highlighted(text, words) {
    let html = escape(text);
    for (const word of [...new Set(words)].sort((a, b) => b.length - a.length)) {
      const pattern = new RegExp(escape(word).replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "gi");
      html = html.replace(pattern, (found) => `<mark>${found}</mark>`);
    }
    return html;
  }

  async function searchContents(query) {
    let found;
    try {
      const filters = state.searchFilters;
      found = await rpc("search", { query, filters: { bookmarks: filters.bookmarks, errors: filters.errors,
        since: searchSince(filters.period), folder: filters.folder } });
    } catch (error) {
      found = { results: [], error: error.message };
    }
    const target = $("#search-hits");
    if (!target || searchAsked !== query) return; // typed on, or the dialog closed
    const words = query.toLowerCase().split(/\s+/).filter(Boolean);
    const rows = found.results || [];
    target.innerHTML = rows.length
      ? rows.map((hit) => {
          const kind = Way.dots(t("searchKind_" + hit.kind) + (hit.tool ? ": " + hit.tool : ""), hit.agent_name);
          return `<button class="search-result search-hit" data-action="search-hit" data-id="${escape(hit.session_id)}" data-message="${escape(hit.message_id)}" data-agent="${escape(hit.agent_id || "")}" data-kind="${escape(hit.kind)}">${icon(hit.kind === "tool" ? "terminal" : hit.kind === "assistant" ? "spark" : "chat")}<span><strong>${escape(hit.title || t("untitled"))}<em>${escape(kind)}${hit.at && messageTime(hit) ? " · " + escape(messageTime(hit)) : ""}</em></strong><small class="search-snippet">${highlighted(hit.snippet, words)}</small></span>${icon("arrow-up-right")}</button>`;
        }).join("") + (found.more ? `<div class="sidebar-empty">${escape(t("searchMore"))}</div>` : "")
      : `<div class="sidebar-empty">${escape(found.error || t(searchFiltered() ? "searchNothing" : "noResults"))}</div>`;
    // Nothing anywhere: one "nothing found", without a heading over it.
    if (!rows.length && !found.error && !$("#search-results .search-result")) $("#search-hits-head")?.remove();
  }

  /* Open the chat of a search hit and bring its message into view. */
  async function showSearchHit(data) {
    closeModal(true);
    if (state.current?.id !== data.id) await selectSession(data.id);
    if (data.agent) {
      state.closedAgents.delete(data.agent);
      state.surfaceAgent = data.agent;
      renderConversation();
    }
    requestAnimationFrame(() => {
      const article = [...document.querySelectorAll("[data-message]")].find((node) => node.dataset.message === data.message);
      if (!article) return;
      transcript.whole(article);
      if (data.kind === "tool") article.querySelector("details.work-group")?.setAttribute("open", "");
      follow.on = false;
      article.scrollIntoView({ block: "center" });
      article.classList.remove("search-flash");
      void article.offsetWidth;
      article.classList.add("search-flash");
      setTimeout(() => article.classList.remove("search-flash"), 2400);
    });
  }

  /* A setting that differs from its default says so, with a button that puts the default back. */
  function sameAsDefault(key, value) {
    const fallback = state.defaults[key];
    if (typeof fallback === "boolean") return Boolean(value) === fallback;
    if (typeof fallback === "number") return Number(value) === fallback;
    return String(value ?? "") === String(fallback ?? "");
  }
  function defaultLabel(key) {
    const value = state.defaults[key];
    if (typeof value === "boolean") return t(value ? "settingOn" : "settingOff");
    return value === "" ? t("settingEmpty") : String(value);
  }
  function changedMark(key, value) {
    if (!(key in state.defaults)) return "";
    return `<span class="setting-changed"${sameAsDefault(key, value) ? " hidden" : ""}><em>${escape(t("settingChanged"))}</em>` +
      `<button type="button" class="link-button" data-action="setting-reset" data-key="${escape(key)}" title="${escape(t("settingDefaultIs").replace("{value}", defaultLabel(key)))}">${icon("restore")}${escape(t("settingReset"))}</button></span>`;
  }
  function refreshChanged(input) {
    const key = input?.dataset?.setting;
    const mark = key && input.closest(".setting-field, .setting-toggle")?.querySelector(".setting-changed");
    if (!mark) return;
    mark.hidden = sameAsDefault(key, input.type === "checkbox" ? input.checked : ["number", "range"].includes(input.type) ? Number(input.value) : input.value);
  }
  /* A field with the button that fills it, in one row; after: what stands under them. */
  function fieldWithButton(key, label, help, action, glyph, name, after = "") {
    return `<div class="setting-field"><label for="setting-${key}"><span data-label>${escape(t(label))}</span>${changedMark(key, state.settingsDraft[key] ?? "")}</label>` +
      `<div class="field-with-button"><input id="setting-${key}" data-setting="${key}" value="${escape(state.settingsDraft[key] ?? "")}" autocomplete="off" spellcheck="false">` +
      `<button class="btn" data-action="${action}">${icon(glyph)}${escape(t(name))}</button></div>${after}<small data-help>${escape(t(help))}</small></div>`;
  }
  /* Settings that mean something only while a switch is on: out of sight without it (see the change listener). */
  const needs = (key, html) => `<div data-needs="${key}"${state.settingsDraft[key] ? "" : " hidden"}>${html}</div>`;
  function field(key, label, help = "", options = null, type = "text") {
    const value = state.settingsDraft[key] ?? "";
    const input = options
      ? `<select data-setting="${key}" id="setting-${key}">${options.map(([val, text]) => `<option value="${escape(val)}" ${String(value) === String(val) ? "selected" : ""}>${escape(text)}</option>`).join("")}</select>`
      : `<input id="setting-${key}" data-setting="${key}" type="${type}" value="${escape(value)}" autocomplete="off" spellcheck="false">`;
    return `<div class="setting-field"><label for="setting-${key}"><span data-label>${escape(t(label))}</span>${changedMark(key, value)}</label>${input}${help ? `<small data-help>${escape(t(help))}</small>` : ""}</div>`;
  }
  /* How large the interface or its text is: a slider with − and + beside it and the value. It
     applies when the slider is let go or a button pressed (the window itself changes size, which
     under a dragged slider would shake it). */
  function sizeField(key, label, help, low, high, step, unit, normal) {
    const value = Number(state.settingsDraft[key]) || Number(state.defaults?.[key]) || normal;
    return `<div class="setting-field size-field"><label for="setting-${key}"><span data-label>${escape(t(label))}</span>${changedMark(key, value)}</label>` +
      `<div class="size-control"><button class="icon-button small" data-action="size-step" data-key="${key}" data-step="${-step}" aria-label="${escape(t("sizeSmaller").replace("{name}", t(label)))}">${icon("minus")}</button>` +
      `<input type="range" class="param-range" id="setting-${key}" data-setting="${key}" data-unit="${unit}" min="${low}" max="${high}" step="${step}" value="${value}" style="${rangeFill(value, low, high)}">` +
      `<button class="icon-button small" data-action="size-step" data-key="${key}" data-step="${step}" aria-label="${escape(t("sizeLarger").replace("{name}", t(label)))}">${icon("plus")}</button>` +
      `<output for="setting-${key}" data-size-value="${key}">${value}${unit === "%" ? "%" : ""}</output></div>` +
      `${help ? `<small data-help>${escape(t(help))}</small>` : ""}</div>`;
  }
  /* A size slider's value and fill as it moves; sizeStep(): − or + beside it, applied at once. */
  function sizeShown(range) {
    range.style.cssText = rangeFill(Number(range.value), Number(range.min), Number(range.max));
    const shown = $(`[data-size-value="${range.dataset.setting}"]`);
    if (shown) shown.textContent = range.value + (range.dataset.unit === "%" ? "%" : "");
  }
  function sizeStep(key, step) {
    const range = $(`#setting-${key}`);
    if (!range || !state.settingsDraft) return;
    range.value = String(Math.min(Number(range.max), Math.max(Number(range.min), Number(range.value) + step)));
    sizeShown(range);
    state.settingsDraft[key] = Number(range.value);
    state.settingsTouched = true;
    refreshChanged(range);
    applyTheme(state.settingsDraft);
  }
  function textArea(key, label, help = "", rows = 4) {
    const value = state.settingsDraft[key] ?? "";
    return `<div class="setting-field"><label for="setting-${key}"><span data-label>${escape(t(label))}</span>${changedMark(key, value)}</label>` +
      `<textarea id="setting-${key}" data-setting="${key}" rows="${rows}" spellcheck="false">${escape(value)}</textarea>${help ? `<small data-help>${escape(t(help))}</small>` : ""}</div>`;
  }
  function telegramChat(id, name) {
    const input = $("#setting-telegram_chat_id"), said = $("#telegram-found");
    if (!input || !said) return;
    input.value = id;
    input.dispatchEvent(new Event("change", { bubbles: true }));
    said.className = "connection-result ok";
    said.textContent = t("telegramFindDone").replace("{name}", name);
  }
  function toggle(key, label, help = "") {
    // Only the switch changes the setting: its title and description are text to read, select or
    // copy (a double click selects a word), never a second switch.
    return `<div class="setting-toggle"><span><strong data-label>${escape(t(label))}</strong>${changedMark(key, !!state.settingsDraft[key])}${help ? `<small data-help>${escape(t(help))}</small>` : ""}</span><input class="switch" type="checkbox" id="toggle-${key}" data-setting="${key}" ${state.settingsDraft[key] ? "checked" : ""} aria-label="${escape(t(label))}"></div>`;
  }
  async function keepNow(input) {
    const key = input.dataset.settingNow;
    try {
      takeSettings(await rpc("save_settings", { [key]: input.checked }));
      followSettings();
    } catch (error) {
      input.checked = !input.checked;
      toast(error.message, true);
    }
  }
  /* A switch of a page where all is kept at once: no Save after it. */
  function toggleNow(key, label, help) {
    return `<div class="setting-toggle"><span><strong data-label>${escape(t(label))}</strong><small data-help>${escape(t(help))}</small></span>` +
      `<input class="switch" type="checkbox" id="toggle-${key}" data-setting-now="${key}" ${state.settings[key] ? "checked" : ""} aria-label="${escape(t(label))}"></div>`;
  }
  /* What few people need, folded: open when something in it is not as it comes (changed), and as the
     user left it while Settings is open. */
  const foldedOpen = new Map();
  document.addEventListener("toggle", (event) => {
    if (event.target.dataset?.more) foldedOpen.set(event.target.dataset.more, event.target.open);
  }, true);
  function settingsMore(id, title, body, changed = false) {
    return `<details class="settings-more" data-more="${id}"${foldedOpen.get(id) ?? changed ? " open" : ""}>` +
      `<summary>${escape(t(title))}${icon("chevron-down")}</summary>${body}</details>`;
  }
  /* Over a list that does nothing while its page's own switch is off. Styles hide it once the switch is on. */
  const offNote = (key, button = true) => `<div class="settings-off" data-off="${key}">${icon("info")}<span>${escape(t("settingsOff"))}</span>${button ? `<button class="btn" data-action="settings-on" data-key="${key}">${escape(t("settingsTurnOn"))}</button>` : ""}</div>`;
  /* Generation parameters. A parameter with its switch off is not sent, so the server's own
     value stays; the row then shows that value rather than an empty field. */
  const SAMPLING_GROUPS = [
    ["randomness", "spark", [
      ["temperature", 0, 2, 0.05, 0.8],
      ["top_p", 0, 1, 0.01, 0.95],
      ["top_k", 0, 200, 1, 40],
      ["min_p", 0, 1, 0.01, 0.05],
    ]],
    ["repeats", "refresh", [
      ["repetition_penalty", 0.5, 2, 0.01, 1],
      ["presence_penalty", -2, 2, 0.05, 0],
      ["frequency_penalty", -2, 2, 0.05, 0],
    ]],
    ["length", "clock", [
      ["max_tokens", 1, 1000000, 1, 4096, false],
      ["seed", -1, 2147483647, 1, 42, false],
    ]],
  ];
  const SAMPLING_SPECS = Object.fromEntries(SAMPLING_GROUPS.flatMap(([, , rows]) => rows.map((row) => [row[0], row])));
  // Presets set the randomness group only; penalties, length and seed stay as they are.
  const PRESET_KEYS = ["temperature", "top_p", "top_k", "min_p"];
  const SAMPLING_PRESETS = {
    server: {},
    precise: { temperature: 0.2, top_p: 0.9, min_p: 0.05 },
    balanced: { temperature: 0.7, top_p: 0.95, min_p: 0.05 },
    creative: { temperature: 1.1, top_p: 0.98, min_p: 0.02 },
  };
  const rangeFill = (value, min, max) => `--fill:${Math.round((100 * (Math.min(max, Math.max(min, value)) - min)) / (max - min))}%`;

  function paramRow([key, min, max, step, fallback, slider = true]) {
    const own = state.settingsDraft.sampling?.[key];
    const on = own != null;
    const server = state.samplingDefaults?.[key];
    const shown = on ? own : server ?? fallback;
    const name = escape(t("sampling_" + key));
    const range = slider
      ? `<input type="range" class="param-range" min="${min}" max="${max}" step="${step}" value="${Math.min(max, Math.max(min, shown))}" style="${rangeFill(shown, min, max)}" data-param-range="${key}" ${on ? "" : "disabled"} aria-label="${name}">`
      : "";
    return `<div class="param-row${on ? "" : " off"}" data-param="${key}">` +
      `<div class="param-info"><strong>${name}</strong><small>${escape(t("samplingHelp_" + key))}</small></div>` +
      `<div class="param-control">${range}<input type="number" class="param-value${slider ? "" : " wide"}" min="${min}" max="${max}" step="${step}" value="${on ? own : ""}" placeholder="${escape(server != null ? String(server) : "—")}" data-sampling="${key}" ${on ? "" : "disabled"} aria-label="${name}"></div>` +
      `<label class="param-own" title="${escape(t("samplingOwn"))}"><input class="switch" type="checkbox" data-param-toggle="${key}" ${on ? "checked" : ""} aria-label="${escape(t("samplingOwn"))}: ${name}"></label></div>`;
  }

  function generationSettings() {
    const extra = state.settingsDraft.sampling_extra || "";
    return `<p class="settings-description">${escape(t("samplingHelp"))}</p>` +
      `<div class="param-presets" role="group" aria-label="${escape(t("samplingPresets"))}">` +
      Object.keys(SAMPLING_PRESETS).map((name) =>
        `<button class="preset-chip" data-action="sampling-preset" data-preset="${name}"><strong>${escape(t("samplingPreset_" + name))}</strong><small>${escape(t("samplingPresetHelp_" + name))}</small></button>`).join("") +
      `</div><div class="param-summary" id="param-summary"></div>` +
      settingsMore("sampling", "samplingByHand", SAMPLING_GROUPS.map(([group, ic, rows]) =>
        `<section class="param-card"><header>${icon(ic)}<span>${escape(t("samplingGroup_" + group))}</span><em>${escape(t("samplingOwnColumn"))}</em></header>${rows.map(paramRow).join("")}</section>`).join(""),
      Object.keys(state.settingsDraft.sampling || {}).length > 0) +
      `<details class="param-card param-advanced" ${extra ? "open" : ""}><summary>${icon("code")}<span>${escape(t("samplingExtra"))}</span>${icon("chevron-down")}</summary>` +
      `<textarea id="setting-sampling_extra" data-setting="sampling_extra" rows="4" spellcheck="false" placeholder='{"typical_p": 0.9}'>${escape(extra)}</textarea>` +
      `<small id="sampling-extra-note">${escape(t("samplingExtraHelp"))}</small></details>`;
  }

  const samplingValues = () => Object.fromEntries($$("[data-sampling]")
    .filter((input) => !input.disabled && input.value.trim() !== "")
    .map((input) => [input.dataset.sampling, Number(input.value)]));

  function extraKeys() {
    const text = $("#setting-sampling_extra")?.value.trim() || "";
    if (!text) return [];
    try {
      const value = JSON.parse(text);
      return value && typeof value === "object" && !Array.isArray(value) ? Object.keys(value) : null;
    } catch {
      return null;
    }
  }

  function renderSamplingState() {
    const summary = $("#param-summary");
    if (!summary) return;
    const values = samplingValues();
    const keys = Object.keys(values);
    const extra = extraKeys();
    const textarea = $("#setting-sampling_extra");
    textarea.classList.toggle("invalid", extra === null);
    const note = $("#sampling-extra-note");
    note.classList.toggle("error", extra === null);
    note.textContent = t(extra === null ? "samplingExtraInvalid" : "samplingExtraHelp");
    const chips = [...keys.map((key) => `<code>${escape(t("sampling_" + key))} ${escape(values[key].toLocaleString(state.settings.language || "en", { maximumFractionDigits: 3 }))}</code>`),
      ...(extra || []).map((key) => `<code>${escape(key)}</code>`)];
    summary.innerHTML = chips.length
      ? `<span>${escape(t("samplingSends"))}</span>${chips.join("")}<button class="link-button" data-action="sampling-reset">${escape(t("samplingResetAll"))}</button>`
      : `<span>${icon("check")}${escape(t("samplingUsesServer"))}</span>`;
    for (const chip of $$(".preset-chip")) {
      const preset = SAMPLING_PRESETS[chip.dataset.preset];
      const own = PRESET_KEYS.filter((key) => key in values);
      const on = own.length === Object.keys(preset).length && own.every((key) => preset[key] === values[key]);
      chip.classList.toggle("active", on);
      chip.setAttribute("aria-pressed", on);
    }
  }

  /* value null puts the parameter back to the server's. */
  function setParam(key, value) {
    const row = $(`[data-param="${key}"]`);
    if (!row) return;
    const [, min, max, , fallback] = SAMPLING_SPECS[key];
    const on = value != null;
    const number = row.querySelector("[data-sampling]");
    const range = row.querySelector("[data-param-range]");
    const shown = on ? value : state.samplingDefaults?.[key] ?? fallback;
    row.classList.toggle("off", !on);
    row.querySelector("[data-param-toggle]").checked = on;
    number.disabled = !on;
    number.value = on ? value : "";
    if (range) {
      range.disabled = !on;
      range.value = Math.min(max, Math.max(min, shown));
      range.style.cssText = rangeFill(shown, min, max);
    }
  }

  async function fillSamplingDefaults() {
    if (!$("[data-sampling]")) return;
    state.samplingDefaults = (await rpc("sampling_defaults").catch(() => ({}))) || {};
    for (const input of $$("[data-sampling]")) {
      const value = state.samplingDefaults[input.dataset.sampling];
      input.placeholder = value != null ? String(value) : "—";
      if (input.disabled) setParam(input.dataset.sampling, null);
    }
  }

  function captureSettings() {
    controls.capture();
    connections.capture();
    hooksPage.capture();
    prompts.capture();
    externals.capture();
    research.capture();
    features.capture();
    ownCommands.capture();
    ownKeys.read();
    modelServers.capture();
    schedulePage.capture();
    proxiesPage.capture();
    webhooksPage.capture();
    channelsPage.capture();
    personalPages.capture();
    if ($("[data-extension-toggle]")) {
      state.settingsDraft.extensions_enabled = $$("[data-extension-toggle]:not([data-builtin]):checked").map((input) => input.dataset.extensionToggle);
      // The app's own extensions are on unless switched off.
      state.settingsDraft.builtin_extensions_off = $$("[data-extension-toggle][data-builtin]:not(:checked)").map((input) => input.dataset.extensionToggle);
      // Kept only where it is not the first view, the one shown when nothing was picked.
      const views = { ...(state.settingsDraft.extension_views || {}) };
      $$("[data-extension-view]:checked").forEach(({ value, dataset }) => {
        if (extensionBlocks.list().find((row) => row.id === dataset.extensionView)?.views?.[0] === value) delete views[dataset.extensionView];
        else views[dataset.extensionView] = value;
      });
      state.settingsDraft.extension_views = views;
    }
    if ($("[data-sampling]")) state.settingsDraft.sampling = samplingValues();
    $$("[data-setting]").forEach((input) => {
      state.settingsDraft[input.dataset.setting] =
        input.type === "checkbox"
          ? input.checked
          : input.type === "number" || input.type === "range"
            ? Number(input.value)
            : input.value;
    });
  }

  /* Another window in place of this one: what was changed and not saved is asked about first. */
  async function leaveSettings() {
    if ((settingsChanged() || $(".settings-modal")?.unsaved()) && !await ask({ title: t("settingsUnsavedTitle"), text: t("settingsUnsavedText"), yes: t("settingsDiscard") })) return false;
    closeModal();
    return true;
  }
  /* Settings are edited on a deep copy; nothing changes until Save. */
  function draftOf(settings) {
    return JSON.parse(JSON.stringify(settings));
  }

  /* The settings dialog can be resized by its corner and maximized; its size is kept for next time. */
  function settingsWindow() {
    const dialog = $(".settings-modal");
    const button = $("#settings-maximize");
    const label = () => {
      const maximized = dialog.classList.contains("maximized");
      button.innerHTML = icon(maximized ? "unmaximize" : "maximize");
      button.title = t(maximized ? "settingsRestore" : "settingsMaximize");
      button.setAttribute("aria-label", button.title);
    };
    label();
    const remember = (more = {}) => {
      const maximized = dialog.classList.contains("maximized");
      const kept = { ...(state.layout?.settings || {}), ...more };
      const value = maximized ? { ...kept, maximized: true }
        : { ...kept, width: Math.round(dialog.offsetWidth), height: Math.round(dialog.offsetHeight), maximized: false };
      state.layout = { ...(state.layout || {}), settings: value };
      rpc("layout", { key: "settings", value }).catch(() => {});
    };
    // The list of pages: drag its edge, or use the arrow keys on it, to make it wider or narrower;
    // a double-click gives it back the width that follows the text size.
    const pages = dialog.querySelector(".settings-layout"), nav = $("#settings-nav"), divider = $("#settings-splitter");
    const NAV = { min: 150, max: 520 };
    const navWidth = (width, save = true) => {
      const most = Math.max(NAV.min, Math.min(NAV.max, pages.clientWidth - 320));
      const value = width ? Math.round(Math.max(NAV.min, Math.min(most, width))) : 0;
      if (value) pages.style.setProperty("--settings-nav", value + "px");
      else pages.style.removeProperty("--settings-nav");
      divider.setAttribute("aria-valuenow", String(nav.offsetWidth));
      if (save) remember({ nav: value });
    };
    const mirrored = () => getComputedStyle(pages).direction === "rtl";
    divider.setAttribute("aria-valuemin", String(NAV.min));
    divider.setAttribute("aria-valuemax", String(NAV.max));
    divider.setAttribute("aria-valuenow", String(nav.offsetWidth));
    divider.addEventListener("pointerdown", (event) => {
      if (event.button !== 0) return;
      event.preventDefault();
      // By how far the pointer went, so the edge does not jump to the pointer when grabbed.
      const start = { x: event.clientX, width: nav.offsetWidth, sign: mirrored() ? -1 : 1 };
      const move = (at) => navWidth(start.width + start.sign * UiZoom.page(at.clientX - start.x), false);
      const up = () => {
        removeEventListener("pointermove", move);
        removeEventListener("pointerup", up);
        document.body.classList.remove("settings-resizing");
        navWidth(nav.offsetWidth);
      };
      document.body.classList.add("settings-resizing");
      addEventListener("pointermove", move);
      addEventListener("pointerup", up);
    });
    divider.addEventListener("dblclick", () => navWidth(0));
    divider.addEventListener("keydown", (event) => {
      if (!["ArrowLeft", "ArrowRight"].includes(event.key)) return;
      event.preventDefault();
      const wider = (event.key === "ArrowRight") !== mirrored();
      navWidth(nav.offsetWidth + (wider ? 1 : -1) * (event.shiftKey ? 64 : 16));
    });
    dialog._toggle = () => {
      dialog.classList.toggle("maximized");
      label();
      remember();
    };
    dialog.querySelector(".modal-header").addEventListener("dblclick", (event) => {
      if (!event.target.closest("button")) dialog._toggle();
    });
    // A drag of the corner: saved once the size settles, not on every pixel.
    let first = true, timer = 0;
    new ResizeObserver(() => {
      if (first) {
        first = false;
        return;
      }
      if (dialog.classList.contains("maximized") || !dialog.isConnected) return;
      clearTimeout(timer);
      timer = setTimeout(() => dialog.isConnected && remember(), 500);
    }).observe(dialog);
  }

  async function settingsModal(name = "general") {
    const tab = openTabOf(name);
    closePopover();
    state.settingsTab = tab;
    prompts.reset();
    ownCommands.reset();
    ownKeys.reset();
    modelServers.reset();
    schedulePage.reset(); // the last and next runs are asked again
    phonePage.reset();
    connections.reset();
    programsPage.reset();
    devicesPage.reset();
    controls.resetForms();
    hooksPage.reset();
    locksPage.reset();
    state.settingsDraft = draftOf(state.settings);
    state.settingsBase = draftOf(state.settings);
    state.settingsTouched = false;
    settingsIndex = null;
    foldedOpen.clear();
    loose.clear();
    proxiesPage.reset();
    webhooksPage.reset();
    channelsPage.reset();
    const layout = state.layout?.settings || {};
    const size = layout.width && layout.height ? `style="width:${layout.width}px;height:${layout.height}px"` : "";
    $("#modal-root").innerHTML =
      `<div class="modal-overlay"><section class="modal settings-modal${layout.maximized ? " maximized" : ""}" ${size} role="dialog" aria-modal="true" aria-labelledby="settings-heading"><div class="modal-header"><h2 id="settings-heading">${escape(t("settings"))}</h2><div class="modal-header-actions"><button class="icon-button" data-action="settings-maximize" id="settings-maximize">${icon(layout.maximized ? "unmaximize" : "maximize")}</button><button class="icon-button" data-action="close-modal" aria-label="${escape(t("close"))}">${icon("close")}</button></div></div><div class="settings-layout"${layout.nav ? ` style="--settings-nav:${Number(layout.nav)}px"` : ""}><nav class="settings-nav" id="settings-nav"><label class="settings-search">${icon("search")}<input id="settings-search" type="search" placeholder="${escape(t("settingsSearch"))}" aria-label="${escape(t("settingsSearch"))}" autocomplete="off" spellcheck="false"></label><div id="settings-nav-tabs" role="tablist" aria-orientation="vertical" aria-label="${escape(t("settings"))}" data-keys="manual"></div></nav><div class="settings-splitter" id="settings-splitter" role="separator" aria-orientation="vertical" tabindex="0" aria-label="${escape(t("settingsResizeNav"))}" title="${escape(t("settingsResizeNav"))}"></div><div class="settings-main" id="settings-main" role="tabpanel"></div></div><footer class="settings-footer"><span>${escape(t("nextTurn"))}</span><div><button class="btn" data-action="settings-discard">${escape(t("cancel"))}</button><button class="btn primary" data-action="save-settings" id="save-settings">${escape(t("save"))}</button></div></footer></section></div>`;
    WindowFrame.attach($(".settings-modal"));
    $(".settings-modal").unsaved = () => [...loose.values()].some((text) => text.trim());
    settingsWindow();
    renderSettings();
    showOpenTab();
    try {
      const catalog = await rpc("catalog");
      const changed = JSON.stringify(catalog) !== JSON.stringify(state.catalog);
      state.catalog = catalog;
      if ($("#settings-main") && state.settingsDraft) {
        // Rebuilding an unchanged page would only flash and drop focus.
        if (changed) {
          captureSettings();
          renderSettings();
        }
        controls.settingsOpened(state.settingsTab);
      }
    } catch (error) {
      toast(error.message, true);
    }
  }

  /* Settings → Appearance: the user's own themes, the documentation to hand another AI, and a
     place to paste or open the JSON it returns. Built-in light and dark stay as they are. */
  const SAFE_COLOR = /^(#[0-9a-f]{3,8}|(rgb|hsl)a?\([\d.,%\s/]+\)|[a-z]{3,24})$/i;
  /* Settings -> Accessibility: the sides of the window turned all at once. */
  function leftHanded(on) {
    captureSettings();
    Object.assign(state.settingsDraft, access.turned(on));
    renderSettings();
    $("#left-handed")?.focus();
    applyTheme(state.settingsDraft);
  }

  /* Settings -> Appearance: where the browser and changes tabs stand, and the pinned tabs. */
  function tabsSection() {
    const sides = [["left", t("tabSideLeft")], ["right", t("tabSideRight")]];
    const pins = state.settingsDraft.pinned_tabs || [];
    const kind = (key) => t(key.startsWith("ext:") ? "tabKindExtension" : "tabKindAgent");
    return `<h4 class="settings-subheading">${icon("layers")}${escape(t("tabsTitle"))}</h4>` +
      `<p class="settings-description">${escape(t("tabsHelp"))}</p>` +
      `<div class="field-pair">` + field("browser_tab_side", "browserTabSide", "", sides) + field("changes_tab_side", "changesTabSide", "", sides) + `</div>` +
      `<div class="field-pair">` + field("files_tab_side", "filesTabSide", "", sides) + field("terminal_tab_side", "terminalTabSide", "", sides) + `</div>` +
      toggle("changes_open_in_tab", "changesOpenInTab", "changesOpenInTabHelp") + toggle("files_open_in_tab", "filesOpenInTab", "filesOpenInTabHelp") +
      `<div class="setting-field"><label>${escape(t("pinnedTabs"))}</label>` +
      (pins.length ? `<div class="pinned-tab-list">${pins.map((row) =>
        `<div class="pinned-tab-row">${icon(row.key.startsWith("ext:") ? "layers" : "agents")}<span><strong>${escape(row.label || row.key.slice(row.key.indexOf(":") + 1))}</strong><small>${escape(kind(row.key))} · ${escape(t(row.side === "right" ? "tabSideRight" : "tabSideLeft"))}</small></span>` +
        `<button class="icon-button small" data-action="pinned-tab-remove" data-key="${escape(row.key)}" title="${escape(t("tabUnpin"))}" aria-label="${escape(t("tabUnpin"))}">${icon("close")}</button></div>`).join("")}</div>`
        : `<small>${escape(t("pinnedTabsEmpty"))}</small>`) + `</div>`;
  }

  function themeSection() {
    const draft = state.settingsDraft;
    const rows = (draft.custom_themes || []).map((theme) => {
      const active = (draft.theme === "system" ? [draft.theme_light, draft.theme_dark] : [draft.theme]).includes("custom:" + theme.id);
      const base = Object.fromEntries(Themes.COLORS.map((row) => [row[0], theme.base === "dark" ? row[3] : row[2]]));
      const dots = ["bg", "card", "ink", "accent", "green"].map((key) => {
        const color = theme.colors?.[key] || base[key];
        return `<i style="background:${SAFE_COLOR.test(color) ? escape(color) : "transparent"}"></i>`;
      }).join("");
      return `<div class="theme-row${active ? " active" : ""}"><span class="theme-swatches">${dots}</span><span class="theme-name"><strong>${escape(theme.name)}</strong><small>${escape(t(theme.base === "dark" ? "dark" : "light"))}</small></span>` +
        `${active ? `<span class="theme-current">${icon("check")}${escape(t("themeInUse"))}</span>` : `<button class="btn" data-action="theme-use" data-id="${escape(theme.id)}">${escape(t("themeUse"))}</button>`}` +
        `<button class="icon-button small" data-action="theme-copy" data-id="${escape(theme.id)}" title="${escape(t("themeCopy"))}" aria-label="${escape(t("themeCopy"))}">${icon("copy")}</button>` +
        `<button class="icon-button small" data-action="theme-save" data-id="${escape(theme.id)}" title="${escape(t("themeSave"))}" aria-label="${escape(t("themeSave"))}">${icon("export")}</button>` +
        `<button class="icon-button small" data-action="theme-delete" data-id="${escape(theme.id)}" title="${escape(t("themeDelete"))}" aria-label="${escape(t("themeDelete"))}">${icon("trash")}</button></div>`;
    }).join("");
    // The theme being edited on one made-up conversation, with the key behind each part.
    const sample = Themes.preview(t).replace('class="theme-preview"', `class="theme-preview${state.themeKeys ? " keys" : ""}"`);
    return `<section class="theme-section"><h3>${escape(t("customThemes"))}</h3><p class="settings-description">${escape(t("customThemesHelp"))}</p>` +
      `<div class="theme-preview-head"><strong>${escape(t("themePreview"))}</strong><span class="theme-preview-actions"><span class="theme-keys-toggle"><input type="checkbox" data-action="theme-keys"${state.themeKeys ? " checked" : ""} aria-label="${escape(t("themeShowKeys"))}">${escape(t("themeShowKeys"))}</span><button class="btn" data-action="theme-preview-copy" title="${escape(t("themePreviewCopyHelp"))}">${icon("image")}${escape(t("themePreviewCopy"))}</button></span></div>${sample}<p class="theme-preview-info" id="theme-preview-info">${state.themePart ? themePartText(state.themePart) : escape(t("themeClickPart"))}</p>` +
      `<div class="theme-actions"><button class="btn" data-action="theme-docs-copy">${icon("book")}${escape(t("themeDocsCopy"))}</button><button class="btn" data-action="theme-docs-save">${icon("export")}${escape(t("themeDocsSave"))}</button><button class="btn" data-action="theme-template">${icon("code")}${escape(t("themeTemplate"))}</button></div>` +
      `<textarea class="theme-paste" id="theme-paste" data-loose spellcheck="false" placeholder="${escape(t("themePastePlaceholder"))}"></textarea>` +
      `<div class="theme-actions"><button class="btn primary" data-action="theme-import">${icon("plus")}${escape(t("themeImport"))}</button><button class="btn" data-action="theme-open">${icon("import")}${escape(t("themeOpen"))}</button></div>` +
      (rows ? `<div class="theme-list">${rows}</div>` : "") + `</section>`;
  }
  /* The full keys of a part of the preview the user clicked. */
  function themePartText(keys) {
    return `${escape(t("themePartKeys"))}: ${keys.split(" ").map((key) => `<code>${escape(key)}</code>`).join(", ")}`;
  }
  function showThemePart(element) {
    document.querySelectorAll(".theme-preview [data-selected]").forEach((node) => node.removeAttribute("data-selected"));
    element.setAttribute("data-selected", "");
    state.themePart = element.dataset.keys;
    const info = document.getElementById("theme-preview-info");
    if (info) info.innerHTML = themePartText(state.themePart);
  }
  const themeById = (id) => (state.settingsDraft?.custom_themes || []).find((row) => row.id === id);
  function previewTheme() {
    applyTheme(state.settingsDraft);
    renderSettings();
  }
  async function themeAction(action, id) {
    captureSettings();
    const draft = state.settingsDraft;
    const theme = id ? themeById(id) : null;
    const slug = (name) => String(name || "theme").replace(/[^\p{L}\p{N}]+/gu, "-").replace(/^-|-$/g, "") || "theme";
    switch (action) {
      case "theme-docs-copy":
        await rpc("copy", { text: Themes.docs() });
        toast(t("themeDocsCopied"));
        break;
      case "theme-docs-save":
        if (await rpc("save_text_file", { name: "agent-sim-theme-format.md", text: Themes.docs(), kind: "md" }))
          toast(t("themeFileSaved"));
        break;
      case "theme-template":
        // Every key with today's values: a ready file to change, by hand or by another AI.
        await rpc("copy", { text: Themes.template(document.documentElement.dataset.theme) });
        toast(t("themeTemplateCopied"));
        break;
      case "theme-open": {
        const text = await rpc("open_text_file", { kind: "json" });
        if (!text) break;
        $("#theme-paste").value = text;
        await themeAction("theme-import");
        break;
      }
      case "theme-import": {
        let parsed;
        try {
          parsed = Themes.parse($("#theme-paste").value);
        } catch (exc) {
          FieldWrong.show($("#theme-paste"), t("themeBadJson") + ": " + exc.message);
          break;
        }
        // The app checks it as it will when saving, and says exactly what is wrong. Keys it
        // does not know are left out with a hint; a bad value refuses the theme.
        const told = await rpc("theme_check", { theme: parsed }).catch((error) => FieldWrong.show($("#theme-paste"), error.message));
        if (!told) break;
        const { theme: checked, warnings } = told;
        draft.custom_themes = [...(draft.custom_themes || []), checked];
        loose.delete("theme-paste");
        themeChosen(draft, "custom:" + checked.id);
        previewTheme();
        const notes = (warnings || []).map((line) => {
          const match = String(line).match(/^(.+?): unknown key, left out(?: \(did you mean (.+)\?\))?$/);
          return match ? t("themeUnknownKey").replace("{key}", match[1]) + (match[2] ? " " + t("themeDidYouMean").replace("{key}", match[2]) : "") : line;
        });
        toast(notes.length ? t("themeAddedSkipped") + "\n" + notes.join("\n") : t("themeAdded"), notes.length > 0);
        break;
      }
      case "theme-keys":
        state.themeKeys = !state.themeKeys;
        $(".theme-preview")?.classList.toggle("keys", state.themeKeys);
        break;
      case "theme-preview-copy": {
        // A picture of the preview as it is shown: with key labels when they are switched on.
        const node = $(".theme-preview");
        if (!node) break;
        const png = await Themes.snapshot(node);
        await rpc("copy_image", { data: png.slice(png.indexOf(",") + 1) });
        toast(t(node.classList.contains("keys") ? "themePreviewCopied" : "themePreviewCopiedPlain"));
        break;
      }
      case "theme-use":
        themeChosen(draft, "custom:" + id);
        previewTheme();
        break;
      case "theme-copy":
        if (theme) {
          await rpc("copy", { text: Themes.exported(theme) });
          toast(t("copied"));
        }
        break;
      case "theme-save":
        if (theme && await rpc("save_text_file", { name: slug(theme.name) + ".json", text: Themes.exported(theme), kind: "json" }))
          toast(t("themeFileSaved"));
        break;
      case "theme-delete": {
        // Asked first, over the settings window: a theme made by hand is easy to lose.
        const dialog = $(".settings-modal");
        if (!theme || !dialog || dialog.querySelector(".settings-confirm")) break;
        dialog.insertAdjacentHTML("beforeend",
          `<div class="settings-confirm" role="alertdialog" aria-modal="true" aria-labelledby="settings-confirm-title"><div class="settings-confirm-box">` +
          `<h3 id="settings-confirm-title">${escape(t("themeDeleteTitle").replace("{name}", theme.name || ""))}</h3><p>${escape(t("themeDeleteText"))}</p>` +
          `<div class="settings-confirm-actions"><button class="btn" data-action="settings-keep">${escape(t("cancel"))}</button>` +
          `<button class="btn danger" data-action="theme-delete-confirm" data-id="${escape(id)}">${escape(t("themeDelete"))}</button></div></div></div>`);
        dialog.querySelector('[data-action="settings-keep"]').focus();
        break;
      }
      case "theme-delete-confirm":
        $(".settings-confirm")?.remove();
        draft.custom_themes = (draft.custom_themes || []).filter((row) => row.id !== id);
        if (draft.theme === "custom:" + id) draft.theme = theme?.base || "light";
        if (draft.theme_light === "custom:" + id) draft.theme_light = "light";
        if (draft.theme_dark === "custom:" + id) draft.theme_dark = "dark";
        previewTheme();
        break;
    }
  }

  /* One of the user's animations in Settings: what it looks like now, a file to choose, the way back. */
  function animationRow(slot) {
    const value = state.settingsDraft?.["anim_" + slot] || "";
    const label = t(slot === "thinking" ? "animThinking" : "animTool");
    return `<div class="anim-row" data-anim-row="${slot}"><span class="anim-preview">` +
      (value ? `<img src="${escape(value)}" alt="">` : '<span class="spinner"></span>') + `</span>` +
      `<strong>${escape(label)}</strong><span class="anim-actions">` +
      `<label class="btn anim-pick">${icon("image")}${escape(t("animPick"))}<input type="file" hidden ` +
      `accept=".svg,.gif,.webp,.png,image/svg+xml,image/gif,image/webp,image/png" data-anim-slot="${slot}" aria-label="${escape(label)}"></label>` +
      (value ? `<button class="btn" data-action="anim-reset" data-slot="${slot}">${icon("restore")}${escape(t("animReset"))}</button>` : "") +
      `</span></div>`;
  }
  /* A picture chosen for an animation: read here as a data URL, saved with the other settings. */
  function animationChosen(input) {
    const file = input.files?.[0], slot = input.dataset.animSlot;
    input.value = "";
    if (!file || !state.settingsDraft) return;
    if (!/^image\/(svg\+xml|gif|webp|png|apng)$/.test(file.type) && !/\.(svg|gif|webp|png)$/i.test(file.name)) {
      toast(t("animWrongType"), true);
      return;
    }
    if (file.size > 900 * 1024) {
      toast(t("animTooBig"), true);
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      let url = String(reader.result || "");
      // A file the system names nothing better than octet-stream still says what it is by its name.
      if (url.startsWith("data:application/octet-stream") || url.startsWith("data:;")) {
        const kind = { svg: "svg+xml", gif: "gif", webp: "webp", png: "png" }[file.name.split(".").pop().toLowerCase()];
        url = url.replace(/^data:[^;]*;/, `data:image/${kind};`);
      }
      captureSettings();
      state.settingsDraft["anim_" + slot] = url;
      state.settingsTouched = true;
      renderSettings();
    };
    reader.readAsDataURL(file);
  }

  // In groups, so seventeen pages stay easy to find; "About" sits at the bottom on its own.
  const SETTINGS_GROUPS = [
    ["app", [["general", "settings"], ["appearance", "palette"], ["accessibility", "access"], ["statistics", "chart"], ["notifications", "bell"], ["tray", "maximize"],
      ["icons", "image"], ["profiles", "layers"], ["shortcuts", "keyboard"], ["voice", "mic"]]],
    ["model", [["provider", "link"], ["servers", "server"], ["generation", "sliders"]]],
    ["agent", [["agent", "spark"], ["research", "search"], ["prompts", "quote"], ["commands", "command"], ["subagents", "agents"], ["external", "cpu"], ["permissions", "shield"], ["locks", "lock"], ["bounty", "target"],
      ["schedules", "clock"], ["webhooks", "import"]]],
    ["tools", [["mcp", "plug"], ["builtins", "code"], ["console", "terminal"], ["devices", "monitor"], ["phone", "phone"], ["hooks", "zap"], ["browser", "globe"], ["proxies", "git-branch"], ["skills", "book"],
      ["extensions", "board"]]],
    ["", [["experimental", "flask"], ["about", "info"]]],
  ];

  // Pages that can be out of the list: statistics switched off (Settings -> Appearance), nothing being tried out.
  const shownTabs = (tabs) => tabs.filter(([name]) => name === "statistics" ? state.settings.stats_page !== false : name !== "experimental" || experimental.any());
  // What led to Experimental (a tray item, a link from before) leads where most of it went.
  const openTabOf = (tab) => (tab === "experimental" && !experimental.any() ? "agent" : SETTINGS_GROUPS.some(([, pages]) => pages.some(([name]) => name === tab)) ? tab : "general");
  // Another page of the open window; what was typed on the one before stays.
  function showSettingsTab(name) {
    const tab = openTabOf(name);
    captureSettings();
    if (tab !== "voice") voicePage.leave();
    if ($("#settings-search")) Object.assign($("#settings-search"), { value: "" }).dataset.searching = "";
    state.settingsTab = tab;
    renderSettings();
    $("#settings-main").scrollTop = 0; // a page begins at its beginning, wherever the one before was left
    showOpenTab();
    controls.settingsOpened(tab);
  }
  /* The list of pages is longer than the window, and a page may be opened by a link in another one. */
  function showOpenTab() {
    $("#settings-nav-tabs .active")?.scrollIntoView({ block: "nearest" });
  }
  /* What the line at the bottom says of a page: what is added there is kept at once, or all of it is, or it is for the
     next message. A page it has nothing to say of has none. */
  const SETTINGS_NOTES = Object.fromEntries([
    ["settingsAtOnce", ["notifications", "profiles", "mcp", "skills", "extensions"]],
    ["settingsAllAtOnce", ["locks", "bounty", "devices", "webhooks", "servers", "proxies"]],
    ["nextTurn", ["provider", "generation", "agent", "research", "prompts", "commands", "subagents", "external", "permissions", "builtins", "hooks", "browser"]],
  ].flatMap(([key, tabs]) => tabs.map((tab) => [tab, key])));
  /* news: drawn by itself (redraw.js), not by a press of the user. */
  function renderSettings(news = false) {
    // While something is searched for, its results stand here; the page is drawn once the search is cleared.
    if (!state.settingsDraft || settingsQuery()) return;
    // One stop for Tab in the list of pages (the open one); the arrow keys go through the list (roles.js).
    const tabButton = ([name, ic]) => { const open = state.settingsTab === name, found = !!settingsQuery();
      return `<button class="${open && !found ? "active" : ""}" role="tab" id="settings-tab-${name}" aria-controls="settings-main" aria-selected="${open && !found}" data-action="settings-tab" data-tab="${name}" tabindex="${open ? 0 : -1}">${icon(ic)}${escape(t(name))}</button>`; };
    $("#settings-nav-tabs").innerHTML = SETTINGS_GROUPS
      .map(([group, tabs]) => (group ? `<div class="settings-nav-group">${escape(t("settingsGroup_" + group))}</div>` : "") + shownTabs(tabs).map(tabButton).join(""))
      .join("");
    InlineSelect.close();
    const note = $(".settings-modal .settings-footer > span");
    if (note) note.textContent = SETTINGS_NOTES[state.settingsTab] && !settingsQuery() ? t(SETTINGS_NOTES[state.settingsTab]) : "";
    Redraw.into($("#settings-main"), `<div class="settings-page">${settingsPage(state.settingsTab)}</div>`, news);
    $("#settings-main").setAttribute("aria-labelledby", "settings-tab-" + state.settingsTab);
    $$("#settings-main select").forEach(InlineSelect.attach);
    for (const field of $$("#settings-main [data-loose]")) if (loose.get(field.id)) field.value = loose.get(field.id);
    access.mark(state.settingsDraft);
    if (state.settingsTab === "skills") renderSkills("");
    if (state.settingsTab === "about") terminalCommand.look().catch((error) => toast(error.message, true));
    if (state.settingsTab === "generation") {
      renderSamplingState();
      fillSamplingDefaults();
    }
  }

  /* What of the provider's page depends on the address: OpenRouter's and Claude's own settings, and
     what the key's field says. */
  const addressShape = () => ["provider" === state.settingsTab, openRouter.active(state.settingsDraft), claudeHost(state.settingsDraft.ollama_host),
    originOf(state.settingsDraft.ollama_host) === originOf(state.settings.ollama_host)].join();
  /* The page drawn anew after a field was left: once the press that left it is over and the focus is
     where it was going, or the click and the focus would be lost with the page they went to. */
  let pressed = false;
  window.addEventListener("pointerdown", () => { pressed = true; }, true);
  for (const name of ["pointerup", "pointercancel"]) window.addEventListener(name, () => { pressed = false; }, true);
  function afterPress(work) {
    if (pressed) window.addEventListener("pointerup", () => setTimeout(work), { once: true });
    else setTimeout(work);
  }
  /* The wheel over a number that is written in scrolls the page: the browser would turn the number instead, unseen. One
     that cannot be written in is left alone by it. */
  window.addEventListener("wheel", ({ target }) => {
    if (target !== document.activeElement || !target.matches("input[type=number]") || target.readOnly) return;
    target.readOnly = true;
    setTimeout(() => { target.readOnly = false; });
  }, { capture: true, passive: true });
  function renderSettingsSoon() {
    afterPress(() => {
      if (!state.settingsDraft || !$("#settings-main")) return;
      const held = document.activeElement?.closest?.("#settings-main") ? document.activeElement : null;
      const marked = held && "selectionStart" in held ? [held.selectionStart, held.selectionEnd] : null;
      captureSettings();
      const main = $("#settings-main"), top = main.scrollTop;
      renderSettings(true);
      main.scrollTop = top;
      const field = held?.id && document.getElementById(held.id);
      if (!field || field === document.activeElement) return;
      field.focus({ preventScroll: true });
      try { if (marked && marked[0] != null) field.setSelectionRange(...marked); } catch { /* a field without a cursor */ }
    });
  }

  /* Settings search: every page is read once (labels and their help) and the matches are
     listed; choosing one opens its page with the setting in view. */
  // These stood on the Experimental page: whoever looks for them by its name finds them.
  const MOVED = new Set(["turn_facts", "suggest_next", "answer_choices", "answer_checks", "compact_through_cache", "script_guard", "outside_frame", "rule_of_two",
    "secret_mask", "locks_strict", "web_render", "project_library", "own_model_tools", "strong_help", "phone_page", "task_queue", "task_board", "scheme_team_mode"]);
  /* Other words people look for a setting, a page or a command by (finder.js); the results never show them. */
  const calledAlso = (name) => t("searchAlso")?.[name] || "";
  let settingsIndex = null;
  const settingsQuery = () => ($("#settings-search")?.value || "").trim();
  function buildSettingsIndex() {
    // The page of the keys asks for the index as it is drawn: it is given what there is so far, not an index begun anew.
    const rows = settingsIndex = [], texts = (nodes) => [...nodes].map((node) => node.textContent.trim()).join(" ");
    const setting = ".setting-field, .setting-toggle, .param-row";
    for (const [group, tabs] of SETTINGS_GROUPS)
      for (const [tab] of shownTabs(tabs)) {
        const box = document.createElement("template");
        try {
          box.innerHTML = settingsPage(tab, true);
        } catch {
          continue;
        }
        const whole = { tab, group, key: "", label: t(tab), help: box.content.querySelector(".settings-description")?.textContent.trim() || "", also: calledAlso(tab) };
        rows.push(whole);
        // A setting under a heading of its page ("Loop guard") is found by that heading too.
        let section = "";
        const headings = new Set();
        for (const node of box.content.querySelectorAll(`.settings-subheading, .settings-fold > summary, ${setting}`)) {
          if (node.closest(".own-key-form")) continue; // a form that happens to be open is no setting
          if (node.matches(".settings-subheading, summary")) {
            section = node.textContent.trim();
            continue;
          }
          const label = (node.querySelector("[data-label], .param-info strong")?.textContent || "").trim();
          if (!label) continue;
          const key = node.querySelector("[data-setting]")?.dataset.setting || node.querySelector("[data-feature-switch]")?.dataset.featureSwitch ||
            node.querySelector("[data-setting-now]")?.dataset.settingNow || node.dataset.param || "";
          headings.add(section);
          rows.push({ tab, group, label, section, key, help: (node.querySelector("[data-help], .param-info small")?.textContent || "").trim(),
            also: calledAlso(key) + (MOVED.has(key) ? " " + t("experimental") : ""), more: texts(node.querySelectorAll("option")) });
        }
        // The page itself is found by what stands on it and belongs to no setting: other headings, buttons, the app's version.
        whole.more = texts([...box.content.querySelectorAll("h3, h4, strong, summary, button, .about-version")]
          .filter((node) => !node.closest(setting) && !headings.has(node.textContent.trim())));
      }
    // No setting any more: how a scheme works is chosen in the scheme itself.
    rows.push({ tab: "schemes", group: "", key: "scheme_team_mode", label: t("schemeTeamTitle"), help: t("schemeTeamHelp"), also: t("experimental"), more: "" });
    return rows;
  }
  function renderSettingsSearch() {
    const query = settingsQuery();
    if (!query) {
      renderSettings();
      return;
    }
    settingsIndex ||= buildSettingsIndex();
    const words = query.toLowerCase().split(/\s+/).filter(Boolean);
    const hits = Finder.pick(query, settingsIndex, (row) => [row.label, row.also,
      [row.help, row.section, t(row.tab), row.group ? t("settingsGroup_" + row.group) : "", row.key, row.more].join(" ")]).slice(0, 80);
    $$("#settings-nav-tabs button").forEach((button) => { button.classList.remove("active"); button.setAttribute("aria-selected", false); });
    InlineSelect.close();
    $("#settings-main").innerHTML = `<h3>${escape(t("settingsSearchResults"))}</h3>` + (hits.length
      ? `<div class="settings-hits">${hits.map((row) => `<button class="settings-hit" data-action="settings-hit" data-tab="${escape(row.tab)}" data-key="${escape(row.key)}" data-label="${escape(row.label)}"><small>${escape(Way.dots(t(row.tab), row.section))}</small><strong>${highlighted(row.label, words)}</strong>${row.help ? `<span>${highlighted(shortly(row.help, 220), words)}</span>` : ""}</button>`).join("")}</div>`
      : `<div class="sidebar-empty">${escape(t("settingsSearchNothing"))}</div>`);
  }
  async function showSetting(tab, key, label) {
    if (key === "scheme_team_mode") {
      if (await leaveSettings()) clickAction("schemes-open");
      return;
    }
    locksPage.lead(key);
    $("#settings-search").value = "";
    $("#settings-search").dataset.searching = "";
    state.settingsTab = tab;
    renderSettings();
    showOpenTab();
    controls.settingsOpened(state.settingsTab);
    const main = $("#settings-main");
    const exact = key && (main.querySelector(`[data-setting="${CSS.escape(key)}"]`)?.closest(".setting-field, .setting-toggle") ||
      main.querySelector(`[data-param="${CSS.escape(key)}"]`) || main.querySelector(`#toggle-${CSS.escape(key)}`)?.closest(".setting-toggle"));
    const node = exact || [...main.querySelectorAll("[data-label], .param-info strong")]
      .find((item) => item.textContent.trim() === label)?.closest(".setting-field, .setting-toggle, .param-row, [data-switch]");
    if (!node) return;
    for (let box = node.closest("details"); box; box = box.parentElement.closest("details")) box.open = true;
    if (node.closest("[data-needs]")) node.closest("[data-needs]").hidden = false;
    node.scrollIntoView({ block: "center" });
    node.classList.remove("setting-flash");
    void node.offsetWidth;
    node.classList.add("setting-flash");
    setTimeout(() => node.classList.remove("setting-flash"), 2400);
    // Its field, not the button that puts it back: one more Enter would press that.
    [...node.querySelectorAll("input:not([type=hidden]), select, textarea, button")]
      .find((one) => one.getClientRects().length && !one.matches("[aria-hidden=true]") && !one.closest(".setting-changed"))?.focus({ preventScroll: true });
  }

  const CLAUDE_URL = "https://api.anthropic.com/v1", OPENROUTER_URL = "https://openrouter.ai/api/v1";
  const originOf = (url) => { try { return new URL(String(url || "").trim()).origin; } catch { return ""; } };
  const claudeHost = (url) => /^https:\/\/api\.anthropic\.com(?::443)?(?:\/v1)?\/?$/i.test(String(url || "").trim());

  /* What to ask the server on the Connection page with: its address and key as they stand in the
     fields, saved or not. */
  function connectionTyped() {
    const typed = (key) => { const input = $(`#settings-main [data-setting="${key}"]`);
      return (input?.type === "checkbox" ? input.checked : input?.value) ?? state.settingsDraft?.[key]; };
    const url = String(typed("ollama_host") || "").trim();
    return { url: claudeHost(url) ? CLAUDE_URL : url, key: typed("api_key") || "", saved_key: !typed("clear_api_key") };
  }

  /* The address or the key is another now: what the last check said was not about it. */
  function forgetCheck() {
    const target = $("#connection-result");
    if (target) Object.assign(target, { className: "connection-result", textContent: t("testTyped") });
  }

  /* One page of Settings as markup; indexing (for the search) skips anything that loads. */
  function settingsPage(tab, indexing = false) {
    const draft = state.settingsDraft;
    let html = `<h3>${escape(t(tab))}</h3>`;
    switch (tab) {
      case "general":
        html +=
          `<p class="settings-description">${escape(t("generalHelp"))}</p>` +
          field(
            "mode",
            "agentMode",
            "agentModeHelp",
            (state.catalog.modes.length
              ? state.catalog.modes
              : ["agent", "chat", "orchestrator", "debug"]
            // The engine's own modes by their names in the reader's language; another one by its id.
            ).map((mode) => [mode, t("modeName_" + mode) === "modeName_" + mode ? mode : t("modeName_" + mode)]),
          ) +
          toggle("keep_awake", "keepAwake", "keepAwakeHelp") +
          field("send_delay_ms", "sendDelay", "sendDelayHelp", [
            [0, t("sendDelayOff")], [500, "0,5 " + t("secondsShort")], [1000, "1 " + t("secondsShort")],
            [2000, "2 " + t("secondsShort")], [3000, "3 " + t("secondsShort")],
          ]) +
          `<div class="field-pair">` +
          field("trash_days", "trashDays", "trashDaysHelp", null, "number") +
          field("backup_keep", "backupKeep", "backupKeepHelp", null, "number") +
          `</div>` +
          toggle("composer_history", "composerHistory", "composerHistoryHelp") +
          settingsMore("developer", "developerTitle", `<p class="settings-description">${escape(t("developerHelp"))}</p>` +
            fieldWithButton("engine_path", "enginePath", "enginePathHelp", "choose-engine", "folder", "browse") +
            fieldWithButton("python_path", "pythonPath", "pythonPathHelp", "choose-python", "terminal", "browse"));
        break;
      case "extensions":
        if (state.extensionsView) html += extensionBlocks.settingsPage(state.extensionsView);
        else {
          html += `<div class="sidebar-empty">${escape(t("loading"))}</div>`;
          if (!indexing) extensionBlocks.load().then((view) => {
            state.extensionsView = view;
            if (state.settingsTab === "extensions") renderSettings();
          });
        }
        break;
      case "notifications":
        html +=
          `<p class="settings-description">${escape(t("notificationsHelp"))}</p>` +
          `<h4 class="settings-subheading">${icon("monitor")}${escape(t("desktopNotifications"))}</h4>` +
          `<p class="settings-description">${escape(t("desktopNotificationsDescription"))}</p>` +
          toggle("desktop_notifications", "desktopNotificationsEnabled", "desktopNotificationsEnabledHelp") +
          needs("desktop_notifications",
            toggle("desktop_notify_finished", "desktopNotifyFinished", "desktopNotifyFinishedHelp") +
            toggle("desktop_notify_waiting", "desktopNotifyWaiting", "desktopNotifyWaitingHelp")) +
          signals.section() +
          `<button class="btn" data-action="desktop-notify-test">${icon("monitor")}${escape(t("desktopNotifyTest"))}</button><div id="desktop-notify-result" class="connection-result"></div>` +
          `<h4 class="settings-subheading">${icon("bell")}Telegram</h4>` +
          `<p class="settings-description">${escape(t("notificationsDescription"))}</p>` +
          toggle("notifications_enabled", "notificationsEnabled", "notificationsEnabledHelp") +
          needs("notifications_enabled",
            `<div class="setting-field"><label for="setting-telegram_token"><span data-label>${escape(t("telegramToken"))}</span></label><input id="setting-telegram_token" type="password" data-setting="telegram_token" value="${escape(draft.telegram_token || "")}" autocomplete="new-password" spellcheck="false" placeholder="${escape(draft.has_telegram_token ? "•••••• " + t("telegramTokenSaved") : "123456789:ABC…")}"><small data-help>${escape(t("telegramTokenHelp"))}</small></div>` +
            (draft.has_telegram_token ? toggle("clear_telegram_token", "clearTelegramToken") : "") +
            fieldWithButton("telegram_chat_id", "telegramChatId", "telegramChatIdHelp", "telegram-find", "search", "telegramFind", `<div id="telegram-found" class="connection-result" role="status"></div>`) +
            toggle("notify_when_waiting", "notifyWhenWaiting", "notifyWhenWaitingHelp") +
            toggle("telegram_answers", "telegramAnswers", "telegramAnswersHelp") +
            toggle("telegram_approvals", "telegramApprovals", "telegramApprovalsHelp") +
            `<button class="btn" data-action="notify-test">${icon("bell")}${escape(t("notifyTest"))}</button><div id="notify-result" class="connection-result" role="status"></div>`) +
          channelsPage.section(indexing);
        break;
      case "accessibility":
        html += accessPage.page(draft);
        break;
      case "appearance":
        html +=
          `<p class="settings-description">${escape(t("appearanceHelp"))}</p>` +
          themeFields() +
          field("language", "language", "", [
            ...Object.keys(translations).map(lang => [lang, translations[lang].languageName || lang]),
          ]) +
          accessPage.link() +
          field("render_fps", "renderFps", "renderFpsHelp", null, "number") +
          toggle("composer_markdown", "composerMarkdown", "composerMarkdownHelp") +
          toggle("composer_code_blocks", "composerCodeBlocks", "composerCodeBlocksHelp") +
          toggle("show_message_time", "showMessageTime", "showMessageTimeHelp") +
          toggle("show_message_tokens", "showMessageTokens", "showMessageTokensHelp") +
          toggle("mark_unread", "markUnread", "markUnreadHelp") +
          toggle("show_draft_marks", "showDraftMarks", "showDraftMarksHelp") +
          // What the chat shows around its messages; each can be switched off.
          `<h4 class="settings-subheading">${icon("zap")}${escape(t("cacheSettingsTitle"))}</h4>` +
          toggle("show_cache_stats", "showCacheStats", "showCacheStatsHelp") +
          field("cache_warn_tokens", "cacheWarnTokens", "cacheWarnTokensHelp", null, "number") +
          `<h4 class="settings-subheading">${icon("layers")}${escape(t("chatAidsTitle"))}</h4>` +
          toggle("show_todo_panel", "showTodoPanel", "showTodoPanelHelp") +
          toggle("show_outline", "showOutline", "showOutlineHelp") +
          toggle("answer_variants", "answerVariants", "answerVariantsHelp") +
          toggle("confirm_regenerate", "confirmRegenerate", "confirmRegenerateHelp") +
          toggle("split_view", "splitView", "splitViewHelp") +
          field("split_width", "splitWidth", "splitWidthHelp", null, "number") +
          toggle("quote_selection", "quoteSelection", "quoteSelectionHelp") +
          toggle("clickable_paths", "clickablePaths", "clickablePathsHelp") +
          // Media the agent shows in an answer: drawn in the chat, a GIF still or playing, the web asked or not.
          toggle("media_inline", "mediaInline", "mediaInlineHelp") +
          toggle("media_gif_autoplay", "mediaGifAutoplay", "mediaGifAutoplayHelp") +
          field("media_remote", "mediaRemoteMode", "mediaRemoteModeHelp",
            [["ask", t("mediaRemote_ask")], ["always", t("mediaRemote_always")], ["never", t("mediaRemote_never")]]) +
          toggle("chat_shortcuts", "chatShortcuts", "chatShortcutsHelp") +
          toggle("tab_drag", "tabDrag", "tabDragHelp") +
          toggle("stats_page", "statsPage", "statsPageHelp") +
          `<h4 class="settings-subheading">${icon("spark")}${escape(t("animationsTitle"))}</h4>` +
          `<p class="settings-description">${escape(t("animationsHelp"))}</p>` +
          animationRow("thinking") + animationRow("tool") +
          field("anim_size", "animSize", "animSizeHelp", null, "number") +
          `<p class="settings-description">${escape(t("timelineSettingsHint"))}</p>` +
          toggle("interface_gpu", "interfaceGpu", "interfaceGpuHelp") +
          tabsSection() +
          themeSection();
        break;
      case "provider":
        html +=
          connections.section(indexing) +
          `<div class="setup-again"><span>${escape(t("setupAgainHelp"))}</span><button class="btn" data-action="setup-open">${icon("spark")}${escape(t("setupAgain"))}</button></div>` +
          connections.heading() + `<p class="settings-description">${escape(t("baseUrlHelp"))}</p>` +
          field("ollama_host", "baseUrl", "") +
          // The key under the address it goes to (at the page's end, past every other field, it was not found).
          `<div class="setting-field"><label for="setting-api_key">${escape(t("apiKey"))}</label><input id="setting-api_key" type="password" data-setting="api_key" value="${escape(draft.api_key || "")}" autocomplete="new-password" placeholder="${escape(t(!draft.has_api_key ? "keyPlaceholder"
            // The saved key goes to the server it was entered for, and to no other.
            : originOf(draft.ollama_host) === originOf(state.settings.ollama_host) ? "keyStored" : "keyElsewhere"))}">${
            // Where the key is kept on this computer; without a keyring the page says so plainly.
            draft.key_storage === "file" ? `<div class="notice-block key-storage-file">${escape(t("keyHelpFile"))}</div>`
              : `<small>${escape(t(draft.key_storage === "keyring" ? "keyHelpKeyring" : "keyHelp"))}</small>`}${connections.offered()}</div>` +
          (draft.has_api_key ? toggle("clear_api_key", "clearKey") : "") +
          `<div class="field-pair">` +
          field("api_provider", "providerType", "", [
            ["auto", t("providerAuto")],
            ["openrouter", "OpenRouter"],
            ["anthropic", "Anthropic (Claude)"],
            ["openai", "OpenAI-compatible"],
            ["llamacpp", "llama.cpp"],
            ["ollama", "Ollama"],
            ["strata", "Strata"],
          ]) +
          field("reasoning_effort", "reasoning", "", [
            ["low", t("reasoning_low")],
            ["medium", t("reasoning_medium")],
            ["high", t("reasoning_high")],
          ]) +
          `</div>` +
          // The models of the server typed above, to pick from instead of typing a name.
          modelField.markup("main", { id: "setting-model", attributes: 'data-setting="model"', value: draft.model, help: t("modelFieldHelp"),
            label: `<span data-label>${escape(t("model"))}</span>${changedMark("model", draft.model ?? "")}`, source: connectionTyped, keyField: "setting-api_key" }) +
          `<div class="connection-check"><button class="btn" data-action="test-connection">${icon("refresh")}${escape(t("testConnection"))}</button>` +
          `<div id="connection-result" class="connection-result" role="status">${escape(t("testTyped"))}</div></div>` +
          (claudeHost(draft.ollama_host) ? toggle("claude_prompt_cache", "claudeCache", "claudeCacheHelp") : "") +
          // With OpenRouter: which company serves the model, and how OpenRouter picks one.
          openRouter.section(indexing) +
          field("model_silence_timeout", "modelSilence", "modelSilenceHelp", null, "number") +
          // A turn cut off by the network starts again; then, if set, another model takes over.
          `<h4 class="settings-subheading">${icon("refresh")}${escape(t("retryTitle"))}</h4>` +
          ((state.settings.connections || []).length > 1 ? `<p class="settings-description">${escape(t("connectionForAll"))}</p>` : "") +
          toggle("auto_retry_enabled", "autoRetry", "autoRetryHelp") +
          `<div class="field-pair">` +
          field("auto_retry_attempts", "autoRetryAttempts", "", null, "number") +
          field("auto_retry_delay", "autoRetryDelay", "", null, "number") +
          `</div>` +
          field("fallback_model", "fallbackModel", "fallbackModelHelp", [["", t("fallbackOff")],
            ...(draft.external_agents || []).map((row) => [row.id, row.name || row.model || row.id])]) +
          settingsMore("own-server", "ownServerTuning",
            toggle("single_model_stream", "singleStream", "singleStreamHelp") +
            toggle("llama_slots", "llamaSlots", "llamaSlotsHelp") +
            toggle("slot_save", "slotSave", "slotSaveHelp") +
            field("slot_save_min_tokens", "slotSaveMinTokens", "slotSaveMinTokensHelp", null, "number"),
            ["single_model_stream", "llama_slots", "slot_save", "slot_save_min_tokens"].some((key) => key in state.defaults && !sameAsDefault(key, draft[key])));
        break;
      case "agent": {
        const part = (glyph, label) => `<h4 class="settings-subheading">${icon(glyph)}${escape(t(label))}</h4>`;
        html +=
          `<p class="settings-description">${escape(t("agentTabHelp"))}</p>` +
          part("chat", "agentNewChat") +
          // Where a git project's new chats work: its folder, a branch of their own, or one their workspace shares.
          field("worktree_mode", "worktreeMode", "worktreeModeHelp", [
            ["off", t("worktreeOff")], ["chat", t("worktreeChat")], ["shared", t("worktreeShared")]]) +
          // What a new chat starts with; the composer's Mode menu changes it for one chat.
          toggle("planning_enabled", "planningDefault", "planningDefaultHelp") +
          toggle("plan_read", "planRead", "planReadHelp") +
          toggle("use_think", "think", "thinkHelp") +
          toggle("tool_preamble", "toolPreamble", "toolPreambleHelp") +
          toggle("chat_titles", "chatTitles", "chatTitlesHelp") +
          toggle("engine_ready", "engineReady", "engineReadyHelp") +
          part("agents", "talkTitle") + talk.settings() +
          part("quote", "expAnswers") +
          features.turnFacts(draft) +
          toggle("suggest_next", "suggestNextTitle", "suggestNextHelp") +
          toggle("answer_choices", "answerChoicesTitle", "answerChoicesHelp") +
          // A project with commands here has them run before a turn counts as finished; no command, no check.
          `<div class="setting-field" data-param="answer_checks"><span class="hook-label"><span data-label>${escape(t("checkTitle"))}</span></span><small data-help>${escape(t("checkHelp"))}</small>${answerChecks.list(draft.answer_checks)}</div>` +
          part("book", "agentRemembers") +
          toggle("global_notebook", "notebookUse", "notebookUseHelp") +
          toggle("project_notebook", "projectNotebookUse", "projectNotebookHelp") +
          toggle("notebook_auto", "notebookAuto", "notebookAutoHelp") +
          toggle("memory_line", "memoryLineSwitch", "memoryLineHelp") +
          toggle("notebook_confirm", "notebookConfirm", "notebookConfirmHelp") +
          `<button class="btn" data-action="notebook-from-settings">${icon("book")}${escape(t("notebookOpen"))}</button>` +
          toggle("project_notes", "projectNotes", "projectNotesHelp") +
          toggle("project_instructions", "instructionsUse", "instructionsHint") +
          toggle("persistent_memory", "persistentMemory", "persistentMemoryHelp") +
          toggle("tools_memory", "toolsMemory", "toolsMemoryHelp") +
          part("layers", "agentContext") +
          field("model_context_tokens", "contextLimit", "contextLimitHelp", null, "number") +
          toggle("context_auto", "contextAuto", "contextAutoHelp") +
          toggle("keep_turn_tools", "keepTurnTools", "keepTurnToolsHelp") +
          toggle("carry_tool_results", "carryTools", "carryToolsHelp") +
          toggle("context_compression_enabled", "compression", "compressionHelp") +
          field("compact_trigger_percent", "compactTrigger", "compactTriggerHelp", null, "number") +
          textArea("compact_instructions", "compactInstructions", "compactInstructionsHelp", 3) +
          toggle("compact_archive", "compactArchive", "compactArchiveHelp") +
          toggle("compact_through_cache", "cacheSummaryTitle", "cacheSummaryHelp") +
          part("question", "agentWaits") +
          field("ask_user_timeout", "askUserTimeout", "askUserTimeoutHelp", [
            [0, t("askUserWait")],
            ...[1, 2, 5, 10, 15, 30, 60, 120].map((minutes) => [minutes * 60, t("askUserAfter").replace("{minutes}", minutes)]),
            // A value set elsewhere (settings.json) is shown as it is.
            ...((current) => current > 0 && ![60, 120, 300, 600, 900, 1800, 3600, 7200].includes(current)
              ? [[current, t("askUserAfter").replace("{minutes}", Math.round(current / 60))]] : [])(Number(draft.ask_user_timeout) || 0),
          ]) +
          // An approval in a run nobody watches (a webhook's, a scheme's without you) is not waited for forever.
          field("unattended_approval_timeout", "unattendedApproval", "unattendedApprovalHelp", [
            [0, t("askUserWait")],
            ...[5, 10, 15, 30, 60, 120, 240].map((minutes) => [minutes * 60, t("approvalDenyAfter").replace("{minutes}", minutes)]),
            ...((current) => current > 0 && ![300, 600, 900, 1800, 3600, 7200, 14400].includes(current)
              ? [[current, t("approvalDenyAfter").replace("{minutes}", Math.round(current / 60))]] : [])(Number(draft.unattended_approval_timeout) || 0),
          ]) +
          toggle("steering_wait", "steeringWait", "steeringWaitHelp") +
          toggle("background_auto_continue", "backgroundAutoContinue", "backgroundAutoContinueHelp") +
          // How long one turn may go before the user is asked, and the guard against loops.
          `<h4 class="settings-subheading">${icon("clock")}${escape(t("turnLimitTitle"))}</h4>` +
          toggle("turn_limit_enabled", "turnLimitEnabled", "turnLimitEnabledHelp") +
          `<div class="field-pair">` +
          field("turn_limit_minutes", "turnLimitMinutes", "", null, "number") +
          field("turn_limit_calls", "turnLimitCalls", "", null, "number") +
          `</div><div class="field-pair">` +
          field("turn_limit_timeout", "turnLimitTimeout", "turnLimitTimeoutHelp", null, "number") +
          field("turn_limit_default", "turnLimitDefault", "turnLimitDefaultHelp", [
            ["continue", t("turnLimit_continue")], ["stop", t("turnLimit_stop")], ["answer", t("turnLimit_answer")]]) +
          `</div>` +
          `<h4 class="settings-subheading">${icon("refresh")}${escape(t("loopGuardTitle"))}</h4>` +
          toggle("loop_guard_enabled", "loopGuardEnabled", "loopGuardEnabledHelp") +
          `<div class="field-pair">` +
          field("loop_guard_warn", "loopGuardWarn", "loopGuardWarnHelp", null, "number") +
          field("loop_guard_ask", "loopGuardAsk", "loopGuardAskHelp", null, "number") +
          `</div>` +
          field("loop_guard_timeout", "loopGuardTimeout", "loopGuardTimeoutHelp", null, "number") +
          // File changes: reviewed hunk by hunk before writing, and copies before console commands.
          `<h4 class="settings-subheading">${icon("diff")}${escape(t("editsSettingsTitle"))}</h4>` +
          toggle("hunk_review", "hunkReview", "hunkReviewHelp") +
          toggle("hunk_review_full_access", "hunkReviewFullAccess", "hunkReviewFullAccessHelp") +
          toggle("command_snapshots", "commandSnapshots", "commandSnapshotsHelp") +
          field("command_snapshot_max_files", "commandSnapshotMaxFiles", "commandSnapshotMaxFilesHelp", null, "number") +
          toggle("layers", "layersUse", "layersUseHelp") +
          `<div class="field-pair">` +
          field("layers_held", "layersHeld", "layersHeldHelp", [["ask", t("layersHeld_ask")], ["out", t("layersHeld_out")], ["together", t("layersHeld_together")]]) +
          field("layers_touched", "layersTouched", "layersTouchedHelp", [["ask", t("layersTouched_ask")], ["keep", t("layersTouched_keep")], ["give_back", t("layersTouched_give_back")]]) +
          `</div>` +
          // /goal: who checks after each turn, and when the goal waits for the user.
          `<h4 class="settings-subheading">${icon("target")}${escape(t("goalSettingsTitle"))}</h4>` +
          `<p class="settings-description">${escape(t("goalSettingsHelp"))}</p>` +
          field("goal_judge", "goalJudge", "goalJudgeHelp", [["", t("goalJudgeChat")],
            ...(draft.external_agents || []).map((row) => [row.id, row.name || row.model || row.id])]) +
          `<div class="field-pair">` +
          field("goal_max_turns", "goalMaxTurns", "goalMaxTurnsHelp", null, "number") +
          field("goal_stall_turns", "goalStallTurns", "goalStallTurnsHelp", null, "number") +
          `</div>` +
          part("image", "agentGivenTitle") +
          toggle("visuals", "visualsUse", "visualsHelp") +
          toggle("vision_enabled", "vision", "visionHelp") +
          toggle("use_rag", "rag", "ragHelp") +
          // What hardly anyone changes, folded; a page drawn anew leaves it as open as it was.
          `<details class="settings-disclosure settings-fold" id="agent-expert"${$("#agent-expert")?.open ? " open" : ""}><summary>${icon("sliders")}${escape(t("agentExpert"))}</summary>` +
          `<p class="settings-description">${escape(t("agentExpertHelp"))}</p>` +
          toggle("full_tools_and_skills", "fullTools", "fullToolsHelp") +
          field("max_tool_concurrency", "concurrency", "", null, "number") +
          // What keeps the server's prompt cache: each switch has the way before as its other side.
          `<h4 class="settings-subheading">${icon("zap")}${escape(t("promptCacheTitle"))}</h4>` +
          `<p class="settings-description">${escape(t("promptCacheHelp"))}</p>` +
          toggle("planning_shared_prefix", "planningSharedPrefix", "planningSharedPrefixHelp") +
          toggle("stable_tool_list", "stableToolList", "stableToolListHelp") +
          toggle("mode_in_system_prompt", "modeInSystemPrompt", "modeInSystemPromptHelp") +
          toggle("notebook_titles_in_prompt", "notebookTitlesInPrompt", "notebookTitlesInPromptHelp") +
          // "Stop thinking", for the main agent and in a subagent's tab.
          `<h4 class="settings-subheading">${icon("zap")}${escape(t("thinkingStopTitle"))}</h4>` +
          field("thinking_stop_mode", "thinkingStopMode", "thinkingStopModeHelp", [
            ["auto", t("thinkingStop_auto")], ["prefill", t("thinkingStop_prefill")],
            ["message", t("thinkingStop_message")], ["disable", t("thinkingStop_disable")]]) +
          textArea("thinking_stop_note", "thinkingStopNote", "thinkingStopNoteHelp", 5) +
          textArea("thinking_stop_close", "thinkingStopClose", "thinkingStopCloseHelp", 2) + `</details>`;
        break;
      }
      case "subagents":
        html +=
          `<p class="settings-description">${escape(t("subagentsDescription"))}</p>` +
          toggle(
            "subagents_enabled",
            "enableSubagents",
            "enableSubagentsHelp",
          ) +
          toggle(
            "subagents_allow_tools",
            "subagentsTools",
            "subagentsToolsHelp",
          ) +
          toggle("subagents_background", "subagentsBackground", "subagentsBackgroundHelp") +
          toggle("subagents_allow_mcp", "subagentsMcp", "subagentsMcpHelp") +
          toggle("subagents_can_ask", "subagentsAsk", "subagentsAskHelp") +
          toggle("subagents_parent_answers", "subagentsParentAnswers", "subagentsParentAnswersHelp") +
          // The field under a subagent's transcript, to write to it while it works.
          toggle("subagents_messages", "subagentsWrite", "subagentsWriteHelp") +
          toggle("subagents_compaction", "subagentsCompaction", "subagentsCompactionHelp") +
          '<div style="height:18px"></div>' +
          field("subagents_max_turns", "subagentsMaxTurns", "subagentsMaxTurnsHelp", null, "number") +
          field("subagents_timeout", "subagentsTimeout", "subagentsTimeoutHelp", null, "number") +
          field(
            "subagents_permission_mode",
            "subagentsPermission",
            "subagentsPermissionHelp",
            [
              ["inherit", t("inherit")],
              ...permissions.map(([value, label]) => [value, t(label)]),
            ],
          ) +
          field(
            "subagents_max_concurrent",
            "subagentsConcurrent",
            "",
            null,
            "number",
          );
        break;
      case "browser":
        html +=
          `<p class="settings-description">${escape(t("browserPageHelp"))}</p>` +
          // The browser is one of the MCP servers: this switch turns on MCP and the server together.
          `<div class="setting-toggle"><span><strong data-label>${escape(t("browserForAgent"))}</strong><small data-help>${escape(t("browserForAgentHelp"))}</small></span>` +
          `<input class="switch" type="checkbox" id="browser-for-agent" ${draft.use_mcp && browserServers().some((name) => (draft.mcp_enabled || []).includes(name)) ? "checked" : ""} aria-label="${escape(t("browserForAgent"))}"></div>` +
          toggle("embedded_browser", "embeddedBrowser", "embeddedBrowserHelp") +
          toggle("browser_privacy", "browserPrivacy", "browserPrivacyHelp") +
          toggle("point_edit", "pointTitle", "pointAbout") +
          toggle("show_once", "shownSetting", "shownAbout");
        break;
      case "permissions":
        html +=
          `<p class="settings-description">${escape(t("permissionHelp"))}</p>` +
          // The modes, each with what it does: a click chooses it.
          `<div class="setting-field"><span class="hook-label"><span data-label id="permission-modes">${escape(t("permissionDefault"))}</span>${changedMark("permission_mode", draft.permission_mode)}</span><input type="hidden" data-setting="permission_mode" value="${escape(draft.permission_mode)}">` +
          `<div class="catalog-list mode-cards" role="radiogroup" aria-labelledby="permission-modes">${permissions.map(([value, label, ic, desc]) =>
            `<button type="button" class="catalog-item mode-card${draft.permission_mode === value ? " chosen" : ""}" role="radio" aria-checked="${draft.permission_mode === value}" data-action="permission-card" data-value="${escape(value)}">` +
            `${icon(ic)}<div><strong>${escape(t(label))}</strong><small>${escape(t(desc))}</small></div></button>`).join("")}</div></div>` +
          field("external_access_mode", "externalAccess", "externalAccessHelp", [
            ["ask", t("ask")],
            ["allow", t("allow")],
            ["deny", t("deny")],
          ]) +
          // Keys on their way into git; and MCP tools their server changed since they were allowed.
          toggle("secret_guard", "secretGuard", "secretGuardHelp") +
          toggle("mcp_tool_changes", "mcpToolChanges", "mcpToolChangesHelp") +
          toggle("rule_of_two", "ruleOfTwoTitle", "ruleOfTwoHelp") +
          toggle("outside_frame", "outsideFrameTitle", "outsideFrameHelp") +
          controls.permissionRules();
        break;
      case "profiles":
        html += workbench.profilesPage(toggle);
        break;
      case "statistics":
        html += statsPage.page(indexing);
        break;
      case "webhooks":
        html += webhooksPage.page(indexing);
        break;
      case "proxies":
        html += proxiesPage.page(indexing);
        break;
      case "locks":
        html += locksPage.page(indexing);
        break;
      case "bounty":
        html += programsPage.page(indexing);
        break;
      case "devices":
        html += devicesPage.page(indexing);
        break;
      case "phone":
        html += features.phonePage(draft, indexing);
        break;
      case "console":
        html +=
          `<p class="settings-description">${escape(t("consoleDescription"))}</p>` +
          settingsMore("console", "consoleMoreTitle", `<p class="settings-description">${escape(t("consoleMore"))}</p>`) +
          toggle("terminal_enabled", "terminalEnabled", "terminalEnabledHelp") +
          field("terminal_shell", "terminalShell", "terminalShellHelp", [
            ["auto", t("terminalShell_auto")], ["powershell", "Windows PowerShell"], ["pwsh", "PowerShell 7 (pwsh)"], ["bash", "bash"]]) +
          toggle("terminal_agent", "terminalAgentTools", "terminalAgentToolsHelp") +
          toggle("terminal_share", "terminalShare", "terminalShareHelp") +
          `<div class="field-pair">` +
          field("terminal_share_chars", "terminalShareChars", "terminalShareCharsHelp", null, "number") +
          field("terminal_timeout", "terminalTimeout", "terminalTimeoutHelp", null, "number") +
          `</div>`;
        break;
      case "voice":
        html += voicePage.page(indexing);
        break;
      case "hooks":
        html += hooksPage.page();
        break;
      case "mcp":
        html += `<p class="settings-description">${escape(t("mcpAbout"))}</p>` + toggle("use_mcp", "enableMcp", "enableMcpHelp") +
          toggle("mcp_background", "mcpBackground", "mcpBackgroundHelp") + offNote("use_mcp") + controls.mcpSettings();
        break;
      case "builtins":
        html += controls.builtins();
        break;
      case "shortcuts":
        html += ownKeys.page() + controls.shortcutSettings(screenAsk.section(state.settingsDraft) + accessPage.hands());
        break;
      case "generation":
        html += connections.note() + generationSettings() + features.scriptGuard(draft);
        break;
      case "prompts":
        html += prompts.page();
        break;
      case "commands":
        // The user's own slash commands (commands.js).
        html += ownCommands.page();
        break;
      case "servers":
        // Model servers the app starts itself (servers.js).
        html += modelServers.page() + toggleNow("own_model_tools", "ownToolsTitle", "ownToolsHelp");
        break;
      case "external":
        html += externals.page(toggle, field, indexing) + features.strongHelp(draft);
        break;
      case "research":
        // Where the agent answers from besides: a project's own documents, and pages that need a browser to be read.
        html += research.page(toggle) + features.library(draft) + features.webRender(draft);
        break;
      case "schedules":
        html += schedulePage.page(toggle, indexing) +
          // What else goes on by itself, each in a window of its own in the sidebar.
          [["watchers", "eye", "watchersTitle", "watchersHelp"], ["study", "cap", "study", "studyHelp", () => toggle("study_ahead", "studyAheadTitle", "studyAheadHelp")],
            ["task_queue", "list", "queueTitle", "queueHelp"], ["task_board", "board", "boardTitle", "boardHelp"]]
            .map(([key, glyph, title, help, more]) => features.frame(key, glyph, title, help, !!draft[key], more || (() => ""))).join("");
        break;
      case "tray":
        html += personalPages.trayPage(toggle);
        break;
      case "icons":
        html += personalPages.iconsPage();
        break;
      case "skills":
        html +=
          `<p class="settings-description">${escape(t("skillsDescription"))}</p>` +
          toggle("skills_enabled", "enableSkills", "enableSkillsHelp") +
          `<h4 class="skill-heading">${escape(t("skillsInstallFrom"))}</h4>` +
          `<div class="skill-install"><button class="btn" data-action="skill-install" data-kind="folder">${icon("folder")}${escape(t("skillFromFolder"))}</button>` +
          `<button class="btn" data-action="skill-install" data-kind="zip">${icon("import")}${escape(t("skillFromZip"))}</button></div>` +
          `<div class="skill-github"><input id="skill-url" data-loose placeholder="https://github.com/owner/repo/tree/main/skills/name" autocomplete="off" spellcheck="false">` +
          `<button class="btn" data-action="skill-install" data-kind="github">${icon("globe")}${escape(t("skillFromGithub"))}</button></div>` +
          `<div id="skill-report" class="skill-report" hidden></div>` +
          `<details class="settings-disclosure settings-fold" id="skill-place"${$("#skill-place")?.open || draft.skills_install_target === "custom" ? " open" : ""}><summary>${icon("folder")}${escape(t("skillsMore"))}</summary>` +
          field("skills_install_target", "skillsTarget", "skillsTargetHelp", [
            ["user", t("skillsTargetUser")],
            ["test", t("skillsTargetTest")],
            ["engine", t("skillsTargetEngine")],
            ["custom", t("skillsTargetCustom")],
          ]) +
          `<div class="skill-custom" id="skill-custom" ${draft.skills_install_target === "custom" ? "" : "hidden"}><code id="skill-custom-path">${escape(draft.skills_custom_path || t("skillsNoFolder"))}</code>` +
          `<button class="btn" data-action="skill-choose-folder">${icon("folder")}${escape(t("skillsChooseFolder"))}</button></div></details>` +
          // What is installed, under its own heading: the search is not mistaken for the address above.
          `<h4 class="skill-heading">${escape(t("skillsInstalled"))}</h4>` +
          `<input class="search-input skill-search" id="skill-search" placeholder="${escape(t("searchSkills"))}"><div id="skills-list" class="catalog-list"></div>`;
        break;
      case "experimental":
        // Things being tried out, each in a section of its own (experimental.js).
        html += experimental.page();
        break;
      case "about":
        html += `<div class="about-brand"><span class="brand-symbol">${Icons.logo()}</span>Workroom Agent</div><p class="settings-description">${escape(t("aboutDescription"))}</p><div class="about-detail about-version"><span>${escape(t("aboutVersion").replace("{version}", state.version || ""))}</span><button class="btn" data-action="about-copy">${icon("copy")}${escape(t("aboutCopy"))}</button></div><div class="about-detail"><strong>${escape(t("dataDirectory"))}</strong><br><code>${escape(state.settings.data_directory)}</code><br><button class="btn" data-action="open-data" style="margin-top:12px">${icon("folder")}${escape(t("openData"))}</button></div>` +
          `<div class="about-detail"><strong>${escape(t("updatesTitle"))}</strong>${toggle("update_check", "updateCheck", "updateCheckHelp")}` +
          `<button class="btn" data-action="update-check-now">${icon("refresh")}${escape(t("updateCheckNow"))}</button><div id="update-result" class="connection-result" role="status"></div></div>` +
          // On Windows it opens the window with no console beside it; on a Mac it is an app, on Linux an entry of the menu.
          (state.settings.can_make_shortcut ? `<div class="about-detail"><strong>${escape(t("shortcutTitle"))}</strong><br>${escape(t("shortcutHelp_" + state.settings.can_make_shortcut))}<br><button class="btn" data-action="make-shortcut" style="margin-top:12px">${icon("link")}${escape(t("shortcutMake"))}</button><div id="shortcut-result" class="connection-result"></div></div>` : "") +
          terminalCommand.section();
        break;
    }
    return html;
  }

  function renderSkills(query = $("#skill-search")?.value || "") {
    if (!$("#skills-list")) return;
    const matches = state.catalog.skills.filter((skill) =>
      (skill.name + " " + skill.description)
        .toLowerCase()
        .includes(query.toLowerCase()),
    );
    const action = (name, ic, label, skill) =>
      `<button class="icon-button small" data-action="${name}" data-path="${escape(skill.path || "")}" data-name="${escape(skill.name)}" title="${escape(t(label))}" aria-label="${escape(t(label))}">${icon(ic)}</button>`;
    $("#skills-list").innerHTML =
      matches
        .slice(0, 150)
        .map(
          (skill) =>
            `<div class="catalog-item skill-item ${skill.overridden ? "overridden" : ""}">${icon("book")}<div><strong>${escape(skill.name)}` +
            `${skill.source ? `<em class="skill-source ${escape(skill.source)}">${escape(t("skillSource_" + skill.source))}</em>` : ""}` +
            `${skill.overridden ? `<em class="skill-flag">${escape(t("skillOverridden"))}</em>` : ""}` +
            `${skill.invocable === false ? `<em class="skill-flag">${escape(t("skillManual"))}</em>` : ""}</strong>` +
            `<small>${escape(skill.description)}</small><pre class="skill-text" hidden></pre></div>` +
            `<span class="inline-actions">${skill.path ? action("skill-view", "eye", "skillView", skill) + action("skill-open", "folder", "skillOpenFolder", skill) : ""}` +
            `<button class="btn" data-action="use-skill" data-name="${escape(skill.name)}">${escape(t("useModel"))}</button>${skill.path && skill.source !== "engine" ? action("skill-remove", "close", "skillRemove", skill) : ""}</span></div>`,
        )
        .join("") +
      `<div class="inline-status">${Way.ltr(`${Math.min(150, matches.length)} / ${matches.length}`)}</div>`;
  }

  /* Installing works with the folder chosen on the page, saved or not. */
  const skillTarget = () => $('[data-setting="skills_install_target"]')?.value || state.settingsDraft?.skills_install_target || "user";
  const skillPlace = () => ({ target: skillTarget(), custom: state.settingsDraft?.skills_custom_path || "" });
  function skillReport(html, error = false) {
    const box = $("#skill-report");
    if (!box) return;
    box.hidden = !html;
    box.classList.toggle("error", error);
    box.innerHTML = html;
  }
  async function refreshSkills() {
    state.catalog.skills = await rpc("skills", skillPlace());
    renderSkills();
  }
  async function installSkill(kind, replace = false, path = "") {
    const url = $("#skill-url")?.value.trim() || "";
    if (kind === "github" && !url) {
      skillReport(escape(t("skillUrlNeeded")), true);
      return;
    }
    skillReport(`<span class="spinner"></span>${escape(t("skillInstalling"))}`);
    try {
      const report = await rpc("skill_install", { kind, url, path, replace, ...skillPlace() });
      if (!report) {
        skillReport("");
        return;
      }
      if (report.conflicts?.length) {
        skillReport(`${escape(t("skillExists"))}: <b>${escape(report.conflicts.join(", "))}</b> ` +
          `<button class="btn" data-action="skill-replace" data-kind="${escape(kind)}" data-path="${escape(report.path || "")}">${escape(t("skillReplace"))}</button>`);
        return;
      }
      if (kind === "github") loose.delete("skill-url");
      state.catalog.skills = report.skills;
      renderSkills();
      skillReport(`${escape(t("skillInstalled"))}: <b>${escape(report.installed.join(", "))}</b> ${Way.arrow()} <code>${escape(report.folder || "")}</code>` +
        `<button class="btn" data-action="skill-open" data-folder="1" data-path="${escape(report.folder || "")}">${icon("folder")}${escape(t("skillOpenFolder"))}</button>` +
        `<br>${escape(t("skillNextMessage"))}` +
        (report.skipped?.length ? `<br>${escape(t("skillSkipped"))}: ${escape(report.skipped.join("; "))}` : ""));
    } catch (error) {
      skillReport(escape(error.message), true);
    }
  }

  // Pages whose forms are kept by requests of their own, not with the settings.
  const KEPT_FORMS = [["locks", locksPage], ["devices", devicesPage], ["proxies", proxiesPage], ["webhooks", webhooksPage], ["servers", modelServers], ["notifications", channelsPage]];
  /* Save keeps what is typed in them too; false when something cannot be kept yet: its page is opened, and says why. */
  async function keepForms() {
    saving = true; // a second press while a form is being kept would keep it twice
    try {
      for (const [tab, forms] of KEPT_FORMS) {
        if (await forms.flush()) continue;
        if (tab !== state.settingsTab || settingsQuery()) {
          showSettingsTab(tab);
          await forms.flush();
        }
        return false;
      }
      return !!state.settingsDraft; // closed meanwhile
    } finally {
      saving = false;
    }
  }

  /* quiet: the caller says what was kept. */
  async function saveSettings(close = true, quiet = false) {
    if (saving) return false;
    await Promise.allSettled(keeping());
    if (saving || !state.settingsDraft) return false;
    captureSettings();
    if (programsPage.unsaved()) {  // a program still in its form is kept with the rest; its mistake is shown there
      showSettingsTab("bounty");
      if (!await programsPage.save()) return false;
    }
    // A prompt or a command begun and not complete is not thrown away: its form says what it lacks.
    // So with a rule typed and not added.
    for (const [tab, flush] of [["prompts", prompts.flush], ["commands", ownCommands.flush], ["shortcuts", ownKeys.flush], ["permissions", controls.flushRule], ["mcp", controls.flushMcpRule]]) {
      if (flush()) continue;
      if (state.settingsTab !== tab || settingsQuery()) showSettingsTab(tab);
      flush();
      return false;
    }
    if (!await keepForms()) return false;
    const address = await connections.newAddress();
    if (address === null || !state.settingsDraft) return false;
    saving = true;
    const dialog = $(".settings-modal"), buttons = $$(".settings-footer .btn");
    for (const button of buttons) button.disabled = true;
    try {
      if (!await controls.flushServer(() => state.settingsTab === "mcp" && !settingsQuery() || showSettingsTab("mcp"))) return false;
      const previousHost = state.settings.ollama_host;
      takeSettings(await rpc("save_settings", { ...state.settingsDraft, ...(address ? { new_address: address } : {}) }));
      if (previousHost !== state.settings.ollama_host) state.models = [];
      const open = !!dialog?.isConnected; // something else may have taken its place meanwhile
      if (open) {
        state.settingsDraft = draftOf(state.settings);
        state.settingsBase = draftOf(state.settings);
      }
      state.settingsTouched = false; // saved: nothing left to lose
      phonePage.reset(); // its server was started, stopped or moved by what was saved
      iconsChanged();
      applyTheme();
      relabel();
      translateStatic();
      state.extensionsView = null;
      // Blocks switched on or off, and another view picked for one, are seen at once.
      await extensionBlocks.load();
      showBlocks();
      if (!quiet) toast(t("saved"));
      if (!open || !dialog.isConnected) return true;
      if (webhooksPage.holds()) showSettingsTab("webhooks"); // its token is shown this once
      else if (devicesPage.holds()) showSettingsTab("devices"); // the one being added is tried
      else if (controls.holds()) showSettingsTab("mcp"); // rules to look at after a server's new name
      else if (close && !dialog.unsaved()) closeModal(); // what is typed beside the settings is still there
      return true;
    } catch (error) {
      toast(showWrong(error) ? t("settingsNotSaved") : error.message, true);
      return false;
    } finally {
      saving = false;
      for (const button of buttons) button.disabled = false;
    }
  }
  /* What the app refused to save, at its place: the page it is on, the card by its number and the field
     (services/wrong.py). False when there is no such place. */
  const WRONG_PLACES = {
    schedules: (row, field) => [`[data-schedule="${field}"][data-index="${row}"]`],
    external: (row, field) => [`[data-ext="${field}"][data-index="${row}"]`],
    hooks: (row, field) => [`[data-tool-hook="${field}"][data-index="${row}"]`, `[data-hook-row="${row}"]`],
    research: (row, field) => [`[data-rs="${field}"][data-index="${row}"]`],
    commands: (row) => [`.prompt-card:has([data-action="command-edit"][data-index="${row}"])`],
    mcp: (row) => [`[data-mcp-rule="${row}"]`],
    tray: (row, field) => [`[data-tray="${field}"][data-index="${row}"]`],
    shortcuts: (row) => [`.own-key-list > :nth-child(${row + 1})`],
  };
  function showWrong({ message, wrong }) {
    if (!wrong || (!wrong.tab && !wrong.field)) return false;
    const { row, field: name } = wrong;
    let { tab } = wrong, places;
    if (tab === "research" && name === "profile") places = [`[data-rp-card="${CSS.escape(wrong.values.profile)}"] [data-rp="name"]`];
    else if (tab) places = row === null ? [] : WRONG_PLACES[tab]?.(row, name) || [];
    else {
      settingsIndex ||= buildSettingsIndex();
      tab = settingsIndex.find((one) => one.key === name)?.tab;
      places = [`[data-setting="${name}"]`, `[data-sampling="${name}"]`];
    }
    if (!tab) return false;
    if (tab !== state.settingsTab || settingsQuery()) showSettingsTab(tab);
    const node = places.map((place) => $("#settings-main").querySelector(place)).find(Boolean);
    if (!node) return false;
    FieldWrong.show(node, message);
    return true;
  }

  const commands = [
    ["/goal ", "commandGoal"],
    ["/goal clear", "commandGoalClear"],
    ["/compact ", "commandCompact"],
    ["/stats", "commandStats"],
    ["/cost", "commandCost"],
    ["/plan status", "commandPlanStatus"],
    ["/plan on", "commandPlanOn"],
    ["/rewind 1", "commandRewind"],
    ["/vision status", "commandVision"],
    ["/mcp status", "commandMcp"],
    ["/permissions status", "commandPermissions"],
    ["/recall-session last", "commandRecall"],
    ["/subagents status", "commandSubagents"],
  ];
  /* "/" lists the app's and the engine's commands, then the installed skills: /name runs a skill
     with the rest of the message as its task (the app sends the skill's instructions along). */
  let skillsAsked = false;
  function commandPicker() {
    const value = $("#prompt").value;
    if (value.startsWith("/") && !skillsAsked) {
      // The skills are listed once the first "/" is typed (Settings lists them again when opened).
      skillsAsked = true;
      rpc("skills", {}).then((rows) => {
        if (Array.isArray(rows)) state.catalog.skills = rows;
        commandPicker();
      }).catch(() => {});
    }
    const skills = (Array.isArray(state.catalog?.skills) ? state.catalog.skills : []).filter((skill) => !skill.overridden)
      .map((skill) => ["/" + skill.name + " ", skill.description || t("commandSkill"), true]);
    // The user's own commands (Settings -> Commands) come before the skills, and win over a skill of their name.
    const own = ownCommands.picker();
    const taken = new Set(own.map(([command]) => command));
    const all = [...commands, ["/skills", "commandSkills"], ...own, ...shownPage.picker(), ...skills.filter(([command]) => !taken.has(command))];
    const matches =
      value.startsWith("/") && !value.includes("\n")
        ? all.filter(([command]) => command.startsWith(value)).slice(0, 14)
        : [];
    $("#command-picker").classList.toggle("hidden", !matches.length);
    $("#command-picker").innerHTML = matches
      .map(
        ([command, description, skill]) =>
          `<button data-action="command-select" data-value="${escape(command)}"><span>${escape(command)}</span>` +
          (skill ? `<em class="command-skill">${escape(t({ own: "commandOwnBadge", shown: "shownBadge" }[skill] || "commandSkillBadge"))}</em>` : "") +
          `<small>${escape(skill ? description : t(description))}</small></button>`,
      )
      .join("");
    commandIndex = 0;
    markCommand();
  }
  /* The list from the keyboard: its first row is chosen as it opens, Up and Down move along it, and
     Enter or Tab puts the chosen command in the field; Enter sends a command already typed whole. */
  let commandIndex = 0;
  roles.listed($("#prompt"), $("#command-picker"), '[data-action="command-select"]');
  function markCommand() {
    const rows = [...$("#command-picker").querySelectorAll('[data-action="command-select"]')];
    rows.forEach((row, index) => row.classList.toggle("active", index === commandIndex));
    rows[commandIndex]?.scrollIntoView({ block: "nearest" });
  }
  function pickCommand(value) {
    $("#prompt").value = value;
    $("#command-picker").classList.add("hidden");
    resizePrompt();
    $("#prompt").focus();
  }
  function pickerKeys(event) {
    const picker = $("#command-picker");
    if (picker.classList.contains("hidden") || event.isComposing || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return false;
    const rows = [...picker.querySelectorAll('[data-action="command-select"]')];
    if (!rows.length) return false;
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      commandIndex = (commandIndex + (event.key === "ArrowDown" ? 1 : rows.length - 1)) % rows.length;
      markCommand();
      return true;
    }
    if (event.key !== "Enter" && event.key !== "Tab") return false;
    const chosen = rows[commandIndex]?.dataset.value || "";
    if (event.key === "Enter" && $("#prompt").value === chosen.trimEnd()) {
      picker.classList.add("hidden");
      return false;
    }
    event.preventDefault();
    pickCommand(chosen);
    return true;
  }

  /* The web engine's own menu is disabled, so text editing needs its replacement here. */
  function textMenu(target, event) {
    const editable = target.closest("input:not([type=checkbox]):not([readonly]), textarea");
    const selected = window.getSelection()?.toString() || "";
    const rows = [];
    if (editable) {
      const range = editable.selectionEnd > editable.selectionStart;
      if (range) rows.push(["text-cut", "copy", "menuCut"], ["text-copy", "copy", "menuCopy"]);
      rows.push(["text-paste", "import", "menuPaste"], ["text-select", "check", "menuSelectAll"]);
      state.textTarget = editable;
    } else if (selected) {
      rows.push(["text-copy", "copy", "menuCopy"]);
      if (chatAids.selected()) rows.push(["note-keep", "note", "noteAdd"], ["quote-ask", "quote", "quoteAsk"]);
      state.textTarget = null;
    }
    return rows.map(([action, ic, label]) =>
      `<button class="menu-item" data-action="${action}">${icon(ic)}<span>${escape(t(label))}</span></button>`).join("");
  }

  // The tabs above the chat scroll sideways under the wheel: nothing there scrolls up or down. A
  // sideways wheel or a touchpad keeps its own way; Ctrl with the wheel is the page's zoom.
  $("#agent-tabs").addEventListener("wheel", (event) => {
    const strip = event.currentTarget;
    if (event.ctrlKey || strip.scrollWidth <= strip.clientWidth || Math.abs(event.deltaY) <= Math.abs(event.deltaX)) return;
    event.preventDefault();
    // Read from right to left, the far tabs are on the left, where scrollLeft is below zero.
    strip.scrollLeft += (event.deltaMode === 1 ? event.deltaY * 32 : event.deltaY) * (Way.rtl() ? -1 : 1);
  }, { passive: false });

  document.addEventListener("contextmenu", function contextMenu(event) {
    event.preventDefault();
    const tab = event.target.closest(".surface-tabs [data-tab-key]");
    if (tab) {
      tabMenu(tab, event);
      return;
    }
    const row = event.target.closest(".session-row");
    if (row) {
      sessionMenu(row, state.sessions.find((session) => session.id === row.dataset.id), event);
      return;
    }
    const space = event.target.closest("[data-workspace]");
    if (space) {
      workspaceMenu(space, space.dataset.workspace, event);
      return;
    }
    // A file an answer names (chataids.js): open it, show it in the system's file manager, copy its path.
    const file = event.target.closest(".path-link[data-path]");
    if (file && state.current) {
      const at = `data-path="${escape(file.dataset.path)}" data-line="${escape(file.dataset.line || "")}"`;
      popover(event.target, [["open-path", "files", "pathOpen"], ["reveal-path", "folder", "openFolder"], ["copy-path", "copy", "pathCopy"]]
        .map(([action, ic, label]) => `<button class="menu-item" data-action="${action}" ${at}>${icon(ic)}<span>${escape(t(label))}</span></button>`).join(""), event);
      return;
    }
    // A file or a folder of the project panel, or a changed file.
    const listed = event.target.closest(".file-row[data-path], .change-file[data-path], .files-row[data-path]:not(.files-more)");
    if (listed) {
      const { path, folder, lock } = listed.dataset;
      const at = `data-path="${escape(path)}"`;
      const item = (action, ic, label) => `<button class="menu-item" data-action="${action}" ${at}>${icon(ic)}<span>${escape(t(label))}</span></button>`;
      const known = lock ? JSON.parse(lock) : locksPage.closed(path) ? { rule: "/" + path, source: "user" } : null;
      const inTab = listed.matches(".files-row");
      popover(listed, item(inTab ? listed.dataset.action : folder ? "open-folder" : "open-file", folder ? "folder" : "files", "pathOpen") + (inTab || folder ? "" : item("files-tab-open", "maximize", "openInTab")) +
        item("copy-path", "copy", "pathCopy") + (folder || !state.current ? "" : item("reveal-path", "folder", "openFolder")) + (folder ? "" : item("attach-path", "plus", "attachToMessage")) + '<div class="menu-separator"></div>' + locksPage.menuItem(path, !!folder, known), event);
      return;
    }
    const text = textMenu(event.target, event);
    const message = event.target.closest("#messages .message");
    const record = message && state.current?.messages.find((row) => row.id === message.dataset.message);
    const rows = [];
    if (record && record.role !== "steering" && (record.role !== "assistant" || record.complete))
      rows.push(["message-fork", "git-branch", "forkChat"]);
    if (record && (record.role !== "assistant" || record.complete))
      rows.push(["message-bookmark", "bookmark", record.bookmark ? "bookmarkRemove" : "bookmarkAdd"]);
    if (record && record.role !== "steering" && (record.role !== "assistant" || record.complete))
      rows.push(["message-pin", "pin", record.pinned ? "pinRemove" : "pinAdd"]);
    if (message && !isRunning() && !message.classList.contains("steering"))
      rows.push(["message-edit", "edit", "messageEdit"], ["message-delete", "trash", "deleteMessage"]);
    const actions = rows.map(([action, ic, label]) =>
      `<button class="menu-item" data-action="${action}" data-id="${escape(message.dataset.message)}">${icon(ic)}<span>${escape(t(label))}</span></button>`).join("");
    if (text || actions)
      popover(event.target, text + (text && actions ? '<div class="menu-separator"></div>' : "") + actions, event);
  });

  /* The same button of a window pressed again while its first press is still at work is the same press: a second
     one would add the same thing twice. */
  const presses = new Map();
  document.addEventListener("click", (event) => {
    const button = event.target.closest("#modal-root [data-action]"), key = button && JSON.stringify(button.dataset);
    if (!key) return void press(event);
    if (presses.has(key)) return event.preventDefault();
    presses.set(key, null);
    const work = press(event).finally(() => { if (presses.get(key) === work) presses.delete(key); });
    if (presses.has(key)) presses.set(key, work); // a question asked right away has let it go (ask)
  });
  // What is being added or kept right now: Save waits for it, or it would keep the same form once more.
  const keeping = () => [...presses].filter(([key]) => /"action":"(?!save-|settings-|profile-)[\w-]+-(save|add|import|done)"/.test(key)).map(([, work]) => work);
  async function press(event) {
    const link = event.target.closest(".secret-name") ? null : event.target.closest("a[href]"); // a secret's sign in a link opens the secret
    if (link && /^https?:/i.test(link.getAttribute("href") || "")) {
      // Web links belong in the normal browser, never in the application window.
      event.preventDefault();
      rpc("open_url", { url: link.href }).catch((error) => toast(error.message, true));
      return;
    }
    // Any other link (a relative path in an answer) never takes the window away from the app.
    if (link && !link.closest("[data-action]")) {
      if (!/^#/.test(link.getAttribute("href") || "")) event.preventDefault();
    } else if (link) event.preventDefault();
    const button = event.target.closest("[data-action]");
    if (!button) {
      if (!event.target.closest("#popover")) closePopover();
      // Only a click that began on the backdrop closes: a press inside the dialog (selecting text,
      // dragging its corner) that ends outside it does not. A window of work (the schemes) never
      // closes from its backdrop: a click beside it is too easy to make.
      if (event.target.classList.contains("modal-overlay") && pressedOn === event.target &&
          event.target.dataset.backdrop !== "keep") requestCloseModal();
      return;
    }
    const action = button.dataset.action;
    // A second click on the button a menu opened from closes that menu (Mode, permissions, the model...).
    const open = $("#popover");
    if (open._anchor === button && !open.classList.contains("hidden")) {
      closePopover();
      return;
    }
    // The programs are kept by their own requests; what is typed there asks for itself (programsPage.unsaved).
    if (button.closest(".settings-modal") && !SETTINGS_SAFE_ACTIONS.has(action) && !button.closest("#bounty-root, #devices-root")) state.settingsTouched = true;
    // A link the sidebar's shade folded away, picked from its menu: the menu goes, the link works.
    if (button.closest("#popover .folded-link")) closePopover();
    try {
      if (button.closest(".pinned-column") && ["open-folder", "open-file", "open-session-diff", "diagnostics"].includes(action)) {
        state.tab = action === "diagnostics" ? "activity" : action === "open-session-diff" ? "changes" : "files";
        if (!state.details) toggleDetails();
      }
      if (await connections.handle(action, button.dataset, button)) return;
      if (await controls.handle(action, button.dataset, button)) {
        renderSidebar();
        return;
      }
      if (codeBlocks.handle(action, button.dataset, button) || fileLook.handle(action, button.dataset, button) || await filesPage.handle(action, button.dataset, button) || signals.handle(action, button.dataset) || await prompts.handle(action, button.dataset) || ownCommands.handle(action, button.dataset) || await ownKeys.handle(action, button.dataset) ||
          await modelServers.handle(action, button.dataset) || await ownModel.handle(action, button.dataset) ||
          await tasksPage.handle(action, button.dataset) || await answerChecks.handle(action, button.dataset) || await turnFacts.handle(action, button.dataset, button) ||
          await help.handle(action, button.dataset, button) || await talk.handle(action, button.dataset, button) || await layers.handle(action, button.dataset, button) || points.handle(action, button.dataset) || await shownPage.handle(action, button.dataset) || await notesPage.handle(action, button.dataset) ||
          await projectLibrary.handle(action, button.dataset) || await watchersPage.handle(action, button.dataset) || !["study-tab", "study-tab-close"].includes(action) && await studyPage.handle(action, button.dataset) || await memoryPage.handle(action, button.dataset, button) || await phonePage.handle(action, button.dataset) ||
          await screenAsk.handle(action, button.dataset, button) || await terminalCommand.handle(action, button.dataset) ||
          await externals.handle(action, button.dataset) ||
          await research.handle(action, button.dataset) || chatMedia.handle(action, button.dataset, button) ||
          await schedulePage.handle(action, button.dataset) || await personalPages.handle(action, button.dataset) ||
          await workbench.handle(action, button.dataset, button) || await split.handle(action, button.dataset) ||
          await terminalPage.handle(action) || await statsPage.handle(action, button.dataset) ||
          await channelsPage.handle(action, button.dataset) || await webhooksPage.handle(action, button.dataset) || await hooksPage.handle(action, button.dataset) || await proxiesPage.handle(action, button.dataset) || await devicesPage.handle(action, button.dataset) || await locksPage.handle(action, button.dataset) ||
          await programsPage.handle(action, button.dataset) || await programChat.handle(action, button.dataset, button) || await findings.handle(action, button.dataset, button) || await schemesPage.handle(action, button.dataset) || await setup.handle(action, button.dataset, event)) return;
      switch (action) {
        case "show-activity":
          openPanel("activity");
          break;
        case "pin-panel": {
          const tab = state.tab;
          await savePinned([...pinnedPanels().filter((row) => row.tab !== tab), { tab, side: "right" }]);
          const free = ["changes", "files", "activity", "subagents", "browser"].find((name) => !isPinned(name));
          if (free) {
            state.tab = free;
            refreshDetails();
          } else if (state.details) toggleDetails();
          break;
        }
        case "unpin-panel": {
          const tab = button.dataset.tab;
          if (tab === "browser") browserPanel.stop();
          await savePinned(pinnedPanels().filter((row) => row.tab !== tab));
          break;
        }
        case "pinned-side":
          await savePinned(pinnedPanels().map((row) => row.tab === button.dataset.tab
            ? { ...row, side: row.side === "left" ? "right" : "left" } : row));
          break;
        case "agent-tab":
          await agentReady(button.dataset.id);
          state.closedAgents.delete(button.dataset.id);
          state.surfaceAgent = button.dataset.id;
          leaveTabs();
          state.surfaceExtension = null;
          renderConversation();
          break;
        case "code-tab":
          showChat();
          break;
        case "extension-tab":
          openExtensionTab(button.dataset.id);
          break;
        case "browser-tab":
          state.surfaceExtension = null;
          openBrowserTab();
          break;
        case "browser-tab-close":
          keepTab("browser", false);
          state.surfaceBrowser = false;
          closePopover();
          renderConversation();
          break;
        case "changes-tab":
          openChangesTab();
          break;
        case "terminal-tab":
          closePopover();
          openTerminalTab();
          break;
        case "study-tab":
          closePopover();
          openStudyTab();
          break;
        case "study-tab-close":
          studyPage.unmount();
          keepTab("study", false);
          state.surfaceStudy = false;
          closePopover();
          renderConversation();
          break;
        case "terminal-tab-close":
          terminalPage.unmount();
          keepTab("terminal", false);
          state.surfaceTerminal = false;
          closePopover();
          renderConversation();
          break;
        case "open-path":
          closePopover();
          await openPath(button.dataset.path, button.dataset.line);
          break;
        case "reveal-path":
          closePopover();
          await rpc("reveal_path", { id: state.current.id, path: chatAids.relative(button.dataset.path) });
          break;
        case "attach-path": {
          closePopover();
          const { path } = button.dataset;
          // A picture goes as one, for the model to see. Of any other file the app gives the text, or where it lies.
          const seen = /\.(?:png|jpe?g|gif|webp)$/i.test(path) ? (await rpc("read_file", { ...projectArgs(), path })).now : null;
          if (seen && ["image", "gif"].includes(seen.kind)) await addPicture(seen);
          else if (!state.attachments.some((file) => file.path === path)) state.attachments = [...state.attachments, { path }].slice(0, 8);
          saveDraft();
          renderComposer();
          // From a tab above the chat the message is not in sight.
          if ($("#conversation").matches(".files-surface, .changes-surface")) toast(filled("attachedToMessage", { name: basename(path) }));
          break;
        }
        case "copy-path":
          closePopover();
          await rpc("copy", { text: button.dataset.path });
          toast(t("copied"));
          break;
        case "quote-ask":
          closePopover();
          chatAids.quote();
          break;
        case "voice":
          await voice.toggle();
          break;
        case "changes-tab-open":
          closePopover();
          // From the side panel: the tab takes over, so the narrow copy beside it closes.
          if (state.details && state.tab === "changes" && button.closest("#details-content")) toggleDetails();
          openChangesTab(button.dataset.path || null, button.dataset.scope || null);
          break;
        case "changes-tab-close":
          keepTab("changes", false);
          state.surfaceChanges = false;
          closePopover();
          renderConversation();
          break;
        case "files-tab":
          closePopover();
          openFilesTab();
          break;
        case "files-tab-open": {
          closePopover();
          // From the side panel: the tab takes over with the same file, as the changes do.
          const { path = state.tab === "files" && state.openFile?.path || "" } = button.dataset;
          if (state.details && button.closest("#details")) toggleDetails();
          await openFilesTab(path);
          break;
        }
        case "files-tab-close":
          keepTab("files", false);
          state.surfaceFiles = false;
          closePopover();
          renderConversation();
          break;
        case "changes-tab-scope":
          state.changesPage = { scope: button.dataset.scope === "git" ? "git" : "session", path: null };
          renderChangesPage(true);
          break;
        case "changes-tab-refresh":
          renderChangesPage(true);
          break;
        case "changes-tab-file":
          await loadChangesDiff(button.dataset.path);
          break;
        case "tab-side":
          closePopover();
          state.settings = await rpc("save_settings", { [button.dataset.key + "_tab_side"]: button.dataset.side });
          renderConversation();
          break;
        case "tab-pin": {
          closePopover();
          const key = button.dataset.key;
          const label = key.slice(key.indexOf(":") + 1);
          const rest = tabPins().filter((row) => row.key !== key);
          await saveTabPins([...rest, { key, side: button.dataset.side, label }]);
          break;
        }
        case "tab-unpin":
          closePopover();
          await saveTabPins(tabPins().filter((row) => row.key !== button.dataset.key));
          break;
        case "goal-status":
          goalDialog();
          break;
        case "goal-clear":
          closeModal();
          showSession(await rpc("goal", { id: state.current.id, action: "clear" }));
          break;
        case "goal-resume":
          showSession(await rpc("goal", { id: state.current.id, action: "resume" }));
          break;
        case "subagent-answer-now":
          // No more tool calls: the subagent writes its report from what it has. Not a cancellation.
          button.disabled = true;
          subagentAnswerAsked.add(button.dataset.key);
          await rpc("subagent_answer_now", { id: state.current.id, subagent_id: button.dataset.id });
          break;
        case "subagent-stop-thinking":
          button.disabled = true;
          subagentThinkingStopped[button.dataset.id] = Date.now();
          await rpc("stop_thinking", { id: state.current.id, subagent_id: button.dataset.id });
          break;
        case "make-shortcut": {
          const made = await rpc("make_shortcut", {});
          $("#shortcut-result").textContent = t("shortcutMade").replace("{paths}", made.paths.join(" · "));
          break;
        }
        case "pinned-tab-remove":
          state.settingsDraft.pinned_tabs = (state.settingsDraft.pinned_tabs || []).filter((row) => row.key !== button.dataset.key);
          renderSettings();
          break;
        case "agent-tab-close":
          closePopover();
          state.closedAgents.add(button.dataset.id);
          if (state.surfaceAgent === button.dataset.id) state.surfaceAgent = null;
          renderConversation();
          break;
        case "allow-local-always": {
          const question = pressedQuestion(button);
          if (!question?.local_address) break;
          await rpc("allow_local_address", { address: question.local_address });
          // For this chat at once ("a"); the list in Settings is for every chat from now on.
          await rpc("answer", { id: state.current.id, question_id: question.id, value: "a" });
          toast(t("localAddressSaved"));
          break;
        }
        case "next-waiting":
          await nextWaiting();
          break;
        case "power-after":
        case "power-cancel":
        case "power-now":
          await powerBar.handle(action, button.dataset);
          break;
        case "waiting-more":
          state.waitingAll = !state.waitingAll;
          renderSidebar();
          break;
        case "waiting-list":
          popover(button, `<div class="waiting-list">${sidebar.waitingRows()}</div>`);
          break;
        case "server-wait":
          await serverCard.handle(button.dataset.act, button);
          break;
        case "allow-here": {
          const question = pressedQuestion(button);
          if (!question) break;
          await rpc("allow_here", { id: state.current.id, question_id: question.id });
          const { args = {}, allow = [] } = question.call;
          toast(filled("chatPermitSaved", { rule: allow.join(", ") || String(args.cmd_command || args.command || "").replace(/\s+/g, " ").slice(0, 80) }));
          break;
        }
        case "allow-always": {
          const question = pressedQuestion(button);
          if (!question) break;
          await rpc("mcp_allow", { server: question.mcp.server, tool: question.mcp.tool,
            args: button.dataset.scope === "call" ? question.mcp.args : null });
          await rpc("answer", { id: state.current.id, question_id: question.id, value: "y" });
          toast(t("ruleSaved"));
          break;
        }
        case "text-cut":
        case "text-copy": {
          const field = state.textTarget;
          const text = field ? field.value.slice(field.selectionStart, field.selectionEnd) : window.getSelection().toString();
          await rpc("copy", { text });
          if (action === "text-cut" && field) {
            field.setRangeText("", field.selectionStart, field.selectionEnd, "end");
            field.dispatchEvent(new Event("input", { bubbles: true }));
          }
          closePopover();
          break;
        }
        case "text-paste": {
          const field = state.textTarget;
          const text = await rpc("paste");
          field.focus();
          field.setRangeText(text, field.selectionStart, field.selectionEnd, "end");
          field.dispatchEvent(new Event("input", { bubbles: true }));
          closePopover();
          break;
        }
        case "text-select":
          state.textTarget.focus();
          state.textTarget.select();
          closePopover();
          break;
        case "folder-menu":
          folderMenu(button);
          break;
        case "use-folder":
          closePopover();
          saveDraft();
          await useFolder(button.dataset.path);
          break;
        case "workspace-more":
          workspaceMenu(button, button.dataset.id);
          break;
        case "end-wait":
          heard(button);
          await rpc("end_pause", { id: state.current.id });
          break;
        case "new":
          await startChat();
          break;
        case "session":
          // Ctrl or Shift with the click, or a click while chats are chosen: choose, do not open.
          if (event.ctrlKey || event.metaKey || event.shiftKey || state.selected.size) {
            chooseSession(button.dataset.id, event.shiftKey);
            break;
          }
          await selectSession(button.dataset.id);
          break;
        case "session-choose":
          closePopover();
          chooseSession(button.dataset.id, false);
          break;
        case "worktree-merge":
        case "worktree-remove": {
          // The chat's own branch: merged into the project, or deleted with its folder.
          closePopover();
          const chat = state.sessions.find((row) => row.id === button.dataset.id) || state.current;
          const branch = chat?.worktree?.branch || state.current?.worktree?.branch || "";
          if (action === "worktree-remove" && !await ask({ title: t("worktreeRemoveConfirm").replace("{branch}", branch), yes: t("promptDelete") })) break;
          const result = await rpc(action === "worktree-merge" ? "worktree_merge" : "worktree_remove", { id: button.dataset.id });
          if (Array.isArray(result)) state.sessions = result;
          toast(action === "worktree-merge" ? t("worktreeMergedToast").replace("{branch}", branch).replace("{target}", result?.target || "") : t("worktreeRemovedToast"));
          renderSidebar();
          break;
        }
        case "bulk-action":
          await bulkAction(button.dataset.bulk);
          break;
        case "bulk-move": {
          const spaces = state.settings.workspaces || [];
          popover(button, `<div class="menu-label">${escape(t("moveToWorkspace"))}</div>` +
            spaces.map((space) => `<button class="menu-item" data-action="bulk-move-to" data-workspace="${escape(space.id)}">${icon("folder")}<span>${escape(space.name)}</span></button>`).join("") +
            `<div class="menu-separator"></div><button class="menu-item" data-action="bulk-move-to" data-workspace="">${icon("close")}<span>${escape(t("removeFromWorkspace"))}</span></button>`);
          break;
        }
        case "bulk-move-to":
          closePopover();
          await bulkAction("move", button.dataset.workspace);
          break;
        case "folder-moved":
          closePopover();
          await folderMoved(button.id === "folder-chip" ? state.folderGone?.now : "");
          break;
        case "bulk-trash":
          $("#modal-root").innerHTML = `<div class="modal-overlay"><section class="modal compact-modal" role="dialog" aria-modal="true"><header class="modal-header"><h2>${escape(t("bulkTrash"))}</h2><button class="icon-button" data-action="close-modal" aria-label="${escape(t("close"))}">${icon("close")}</button></header><div class="compact-modal-body"><p>${escape([t("bulkTrashConfirm").replace("{count}", state.selected.size), shownPage.stopsWith([...state.selected])].filter(Boolean).join(" "))}</p></div><footer class="settings-footer"><span></span><div><button class="btn" data-action="close-modal">${escape(t("cancel"))}</button><button class="btn danger" data-action="bulk-trash-confirm">${escape(t("bulkTrash"))}</button></div></footer></section></div>`;
          $('#modal-root [data-action="bulk-trash-confirm"]').focus();
          break;
        case "bulk-trash-confirm":
          closeModal();
          await bulkAction("trash");
          break;
        case "bulk-all":
          for (const id of sidebar.visibleOrder()) state.selected.add(id);
          renderSidebar();
          break;
        case "bulk-clear":
          state.selected.clear();
          renderSidebar();
          break;
        case "search-filter":
          state.searchFilters[button.dataset.filter] = !state.searchFilters[button.dataset.filter];
          renderSearchFilters();
          renderSearch($("#session-search")?.value || "");
          break;
        case "subagent-send":
          await subagentWrite.send(button.closest(".subagent-compose"));
          break;
        case "subagent-steering-take":
          // Taken back before the subagent read it: out of its transcript, back into its field.
          await subagentWrite.take(button);
          break;
        case "steering-now":
          // Not waiting for the agent's step to end: it reads the message now, its reasoning cut short.
          await rpc("steering_now", { id: state.current.id, message_id: button.dataset.id });
          toast(t("steeringNowSent"));
          break;
        case "steering-take": {
          // Taken back before the agent read it: out of the chat, back into the field.
          const result = await rpc("steering_take", { id: state.current.id, message_id: button.dataset.id });
          if (!result?.ok) {
            toast(t("steeringTooLate"), true);
            break;
          }
          const prompt = $("#prompt");
          prompt.value = prompt.value.trim() ? prompt.value.replace(/\s*$/, "") + "\n\n" + result.text : result.text;
          state.attachments = [...state.attachments, ...(result.attachments || [])].slice(0, 8);
          // The pictures and the dropped files it was sent with come back too.
          state.images = [...state.images, ...(result.images || [])].slice(0, MAX_IMAGES);
          state.files = [...state.files, ...(result.files || [])].slice(0, MAX_FILES);
          state.points = [...state.points, ...points.back(result.points)];
          resizePrompt();
          prompt.focus();
          renderComposer();
          saveDraft();
          toast(t("steeringTaken"));
          break;
        }
        case "turn-files":
          await turnFilesDialog(button.dataset.id);
          break;
        case "turn-diff": {
          const target = $("#turn-diff");
          const diff = await rpc("turn_diff", { id: state.current.id, message_id: button.dataset.message, path: button.dataset.path });
          target.hidden = false;
          const nothing = !diff.content && !fileLook.sized(diff) && !diff.closed;
          target.innerHTML = nothing ? `<pre class="file-preview">${changeLines.markup([diff.moved ? t(diff.kept ? "turnMovedWhole" : "turnMovedGone").replace("{place}", () => diff.moved) : t("turnDiffSame")])}</pre>`
            : ((facts) => (facts ? `<div class="diff-statline">${facts}</div>` : ""))((fileLook.sized(diff) ? fileLook.sizes(diff) : "") + fileLook.switcher(diff)) + fileLook.body(diff);
          fileLook.settle(target);
          break;
        }
        case "turn-revert":
          // The files of this turn and every later one are put back.
          if (sure(button, t("turnRevertConfirm"))) {
            const result = await engineRpc("turn_revert", { id: state.current.id, message_id: button.dataset.message });
            if (!result) break;
            closeModal();
            toast(t("turnRevertDone").replace("{count}", result.restored.length));
          }
          break;
        case "always-menu": {
          const question = pressedQuestion(button);
          if (question) popover(button, `<div class="menu-label">${escape(t("alwaysMenu"))}</div>` + lastingRows(question).map(([where, ic, words, help]) =>
            `<button class="menu-item lasting" data-action="allow-lasting" data-where="${where}" data-question="${escape(question.id)}">${icon(ic)}<span>${words}<small>${escape(help)}</small></span></button>`).join("") +
            `<p class="menu-note">${escape(t("alwaysUndo"))}</p>`);
          break;
        }
        case "allow-lasting": {
          const { where, question } = button.dataset, words = button.querySelector("span").cloneNode(true);
          words.querySelector("small").remove();
          closePopover();
          await rpc("allow_lasting", { id: state.current.id, question_id: question, where });
          toast(filled("alwaysSaved", { rule: words.textContent }));
          break;
        }
        case "deny-always-menu": {
          const rows = denyRules(state.current.question || {});
          popover(button, `<div class="menu-label">${escape(t("denyAlwaysWhat"))}</div>` + rows.map(([rule, label]) =>
            `<button class="menu-item" data-action="deny-always" data-rule="${escape(rule)}">${icon("lock")}<span>${escape(label)}<small><code>${escape(rule)}</code></small></span></button>`).join(""));
          break;
        }
        case "deny-always": {
          closePopover();
          const result = await rpc("deny_always", { id: state.current.id, question_id: state.current.question.id, rule: button.dataset.rule });
          toast(t("denyAlwaysAdded").replace("{rule}", result.rule));
          break;
        }
        case "message-bookmark": {
          closePopover();
          const message = state.current.messages.find((row) => row.id === button.dataset.id);
          if (!message) break;
          const on = !message.bookmark;
          await rpc("bookmark", { id: state.current.id, message_id: message.id, value: on });
          toast(t(on ? "bookmarkAdded" : "bookmarkRemoved"));
          break;
        }
        case "message-pin": {
          closePopover();
          const message = state.current.messages.find((row) => row.id === button.dataset.id);
          if (!message) break;
          const on = !message.pinned;
          await rpc("pin_message", { id: state.current.id, message_id: message.id, value: on });
          toast(t(on ? "pinAdded" : "pinRemoved"));
          break;
        }
        case "message-speak": {
          const message = state.current?.messages.find((row) => row.id === button.dataset.id);
          if (message) speech.speak(message.id, answerText(message));
          break;
        }
        case "bookmark-hit":
          await showSearchHit({ id: button.dataset.id, message: button.dataset.message });
          break;
        case "palette-run":
          await runPalette(Number(button.dataset.index));
          break;
        case "message-fork": {
          closePopover();
          const forked = await rpc("fork_session", { id: state.current.id, message_id: button.dataset.id });
          state.sessions = forked.sessions;
          await selectSession(forked.session.id);
          // A branch from one of the user's own messages starts with that message to change and send.
          if (forked.draft) {
            state.drafts[forked.session.id] = forked.draft;
            state.attachments = forked.draft.attachments || [];
            state.points = points.back(forked.draft.points);
            setPrompt(forked.draft.text || "");
            renderComposer();
          }
          toast(t(forked.draft ? "forkedDraft" : "forked"));
          $("#prompt").focus(); // the next thing is written there: the button that was pressed stands in this chat too
          break;
        }
        case "project":
          closePopover();
          await chooseProject();
          break;
        case "use-temporary":
          closePopover();
          saveDraft();
          await useFolder("");
          break;
        case "reveal":
          closePopover();
          if (currentProject())
            await rpc(
              "reveal_project",
              state.current ? { id: state.current.id } : {},
            );
          else await chooseProject();
          break;
        case "search":
          searchModal();
          break;
        case "search-select":
          closeModal(true);
          await selectSession(button.dataset.id);
          break;
        case "search-hit":
          await showSearchHit({ ...button.dataset });
          break;
        case "background-tasks":
          backgroundDialog();
          break;
        case "permission-card":
          captureSettings();
          state.settingsDraft.permission_mode = button.dataset.value;
          renderSettings();
          $(`[data-action="permission-card"][data-value="${CSS.escape(button.dataset.value)}"]`)?.focus();
          break;
        case "settings-on": {
          const input = $(`#toggle-${button.dataset.key}`);
          input.checked = true;
          input.dispatchEvent(new Event("change", { bubbles: true }));
          input.focus();
          break;
        }
        case "settings-maximize":
          $(".settings-modal")?._toggle?.();
          break;
        case "extensions-folder":
          await rpc("extensions_folder");
          break;
        case "extensions-reload":
          captureSettings();
          state.extensionsView = await extensionBlocks.load();
          renderSettings();
          showBlocks();
          break;
        case "extension-example":
          captureSettings();
          await rpc("extension_example", { name: button.dataset.name });
          // Copied and switched on at once, so it shows in Statistics.
          state.settingsDraft.extensions_enabled = [...new Set([...(state.settingsDraft.extensions_enabled || []), button.dataset.name])];
          if (await saveSettings(false)) {
            state.extensionsView = await extensionBlocks.load();
            renderSettings();
          }
          break;
        case "extension-docs-copy":
          await rpc("copy", { text: await rpc("extension_docs") });
          toast(t("extensionDocsCopied"));
          break;
        case "background-output": {
          const task = button.dataset.task;
          if (backgroundOpen.has(task)) backgroundOpen.delete(task);
          else backgroundOpen.add(task);
          renderBackgroundDialog();
          break;
        }
        case "background-stop":
          button.disabled = true;
          try {
            await rpc("background_stop", { id: state.current.id, task_id: button.dataset.task });
          } catch (error) {
            button.disabled = false;
            throw error;
          }
          break;
        case "settings":
          await settingsModal(button.dataset.tab);
          break;
        case "provider-settings":
          await settingsModal("provider");
          break;
        case "toggle-sidebar":
          document.body.classList.toggle("sidebar-hidden");
          break;
        case "sidebar-more":
          sidebarMenu.open(button);
          break;
        case "choice-pick": {
          // The answer chosen goes to the agent as the user's message.
          const option = newestAnswer()?.choices?.options?.[Number(button.dataset.index)];
          if (!option) break;
          $("#prompt").value = option;
          $("#prompt").dispatchEvent(new Event("input", { bubbles: true }));
          send();
          break;
        }
        case "choices-dismiss":
          dismissedChoice = newestAnswer()?.id || "";
          renderChoices();
          break;
        case "toggle-details":
          toggleDetails();
          break;
        case "toggle-archive":
          state.archive = !state.archive;
          renderSidebar();
          break;
        case "send":
          if (event.detail > 1) break; // a double click has sent it: its end takes nothing back
          await send();
          break;
        case "stop-run":
          await stopNow();
          break;
        case "withdraw":
          await stopRun();
          break;
        case "compact-chat":
          await extensionActions.compact();
          break;
        case "retry-cancel":
          await rpc("retry_cancel", { id: state.current.id });
          break;
        case "stop-tool":
          heard(button);
          await rpc("stop_tool", { id: state.current.id });
          break;
        case "tool-background":
          button.disabled = true;
          await rpc("tool_background", { id: state.current.id });
          break;
        case "stop-thinking":
          thinkingStopAt = Date.now();
          renderRunStatus();
          await rpc("stop_thinking", { id: state.current.id });
          break;
        case "attach":
          if (!currentProject() && !(await chooseProject())) break;
          state.attachments = [
            ...state.attachments,
            ...(await rpc("attach", { project: currentProject(), title: t("attachFile") })),
          ]
            .filter(
              (file, index, all) =>
                all.findIndex((other) => other.path === file.path) === index,
            )
            .slice(0, 8);
          renderComposer();
          break;
        case "remove-attachment":
          state.attachments.splice(Number(button.dataset.index), 1);
          saveDraft();
          renderComposer();
          break;
        case "remove-image":
          state.images.splice(Number(button.dataset.index), 1);
          renderComposer();
          break;
        case "remove-file":
          state.files.splice(Number(button.dataset.index), 1);
          renderComposer();
          break;
        case "permission-menu":
          openPermissions(button);
          break;
        case "permit-drop": {
          const menu = $("#popover"), anchor = menu._anchor, rows = () => [...menu.querySelectorAll('[data-action="permit-drop"]')], at = rows().indexOf(button);
          const { id } = state.current, here = await rpc("chat_permits", { id, drop: button.dataset.rule });
          knowAny(id, here.any);
          if (!anchor?.isConnected || menu.classList.contains("hidden")) break;
          permissionMenu(anchor, here);
          (rows()[Math.min(at, rows().length - 1)] || menu.querySelector(".menu-item"))?.focus(); // the keyboard goes on from where it was
          break;
        }
        case "set-permission":
          state.permission = button.dataset.value;
          if (state.current)
            await rpc("permission", {
              id: state.current.id,
              mode: state.permission,
            });
          closePopover();
          renderComposer();
          break;
        case "model-menu":
          modelMenu(button);
          break;
        case "set-model":
          await connections.pick(button.dataset.value, button.dataset.connection);
          break;
        case "refresh-models":
          await connections.load();
          break;
        case "session-menu":
          sessionMenu(button);
          break;
        case "pin":
        case "archive": {
          closePopover();
          const key = action === "pin" ? "pinned" : "archived";
          const selected = state.sessions.find(row => row.id === button.dataset.id) || state.current;
          const value = !selected[key];
          sessionsCame(await rpc("session_action", { id: selected.id, action: key, value }));
          if (value && key === "archived") tellArchived([selected.id]);
          else unsay("archive");
          break;
        }
        case "secret-peek": {
          event.preventDefault(); // it may stand in a link
          const id = button.dataset.id || (button.closest("#split-pane") && state.split?.kind === "chat" ? state.split.id : state.current.id);
          if (!(await SecretsPage.peek(button, (mark) => rpc("secrets_peek", { id, mark }), t))) toast(t("secretUnknown"), true);
          break;
        }
        case "export": {
          closePopover();
          const saved = await rpc("export", { id: button.dataset.id || state.current.id });
          if (saved) toast(`${t("exportSaved")}: ${saved.path}` + (saved.hidden ? ` · ${t("exportHidden").replace("{count}", saved.hidden)}` : ""));
          break;
        }
        case "copy-message": {
          const message = [
            ...state.current.messages,
            ...Object.values(state.current.subagents || {}).flatMap(
              (agent) => agent.messages || [],
            ),
          ].find((row) => row.id === button.dataset.id);
          await rpc("copy", {
            text: message.blocks
              ? message.blocks
                  .filter((block) => block.type === "content")
                  .map((block) => block.text)
                  .join("\n\n")
              : message.text,
          });
          toast(t("copied"));
          break;
        }
        case "answer": {
          const question = pressedQuestion(button);
          if (!question) break;
          const value =
            button.dataset.value === "text"
              ? $("#question-answer").value
              : button.dataset.value === "option"
                ? question.options[Number(button.dataset.index)]
                : button.dataset.value;
          whyNot = value === "r";
          if (value === "a" && aCommand(question)) knowAny(state.current.id, true);
          await rpc("answer", {
            id: state.current.id,
            question_id: question.id,
            value,
          });
          break;
        }
        case "message-regenerate": {
          const { id } = state.current;
          if (!await mayAnswerAgain() || state.current?.id !== id) break;
          showSession(await engineRpc("regenerate", { id, model: state.model, permission_mode: state.permission }));
          break;
        }
        case "variant":
          showSession(await engineRpc("variant", { id: state.current.id, message_id: button.dataset.id, index: Number(button.dataset.to) }));
          break;
        case "hunks-apply":
          await answerHunks([...document.querySelectorAll("#question [data-hunk-check]")]
            .filter((box) => box.checked).map((box) => Number(box.dataset.hunkCheck)));
          break;
        case "hunks-all":
          await answerHunks(button.dataset.value === "1"
            ? (state.current.question.hunks?.items || []).map((_row, index) => index) : []);
          break;
        case "details-tab":
          state.tab = button.dataset.tab;
          await refreshDetails();
          break;
        case "view-session-changes":
          state.changeScope = "session";
          // Settings -> Appearance: in a tab above the chat, or in the side panel.
          if (state.settings.changes_open_in_tab && state.current) openChangesTab(null, "session");
          else openPanel("changes");
          break;
        case "mode-menu":
          modeMenu();
          break;
        // From the Mode menu (which stays open, its switch flipped) or the command palette.
        case "toggle-planning": {
          const open = modeMenuOpen();
          await chooseMode({ planning_enabled: !chatMode().planning_enabled });
          renderComposer();
          if (open) modeMenu();
          break;
        }
        case "toggle-research": {
          const open = modeMenuOpen();
          await chooseMode({ deep_research: !chatMode().deep_research });
          renderComposer();
          // In the Mode menu its switch shows the change; from elsewhere (the palette) a notice says it.
          if (open) modeMenu();
          else toast(t(chatMode().deep_research ? "researchTurnedOn" : "researchTurnedOff"), false, "research");
          break;
        }
        case "toggle-change-card":
          state.settings = await rpc("save_settings", { change_card: state.settings.change_card === false });
          renderChangeCard();
          break;
        case "changes-session":
          state.changeScope = "session";
          await refreshDetails();
          break;
        case "changes-git":
          state.changeScope = "git";
          await refreshDetails();
          break;
        case "open-session-diff":
          await openFile(button.dataset.path, true, true);
          break;
        case "select-subagent": {
          const panel = button.closest(".pinned-panel")?.lastElementChild;
          await agentReady(button.dataset.id);
          state.selectedSubagent = button.dataset.id;
          renderSubagents(panel);
          break;
        }
        case "cancel-subagent":
          heard(button);
          await rpc("subagent_cancel", {
            id: state.current.id,
            subagent_id: button.dataset.id,
          });
          break;
        case "browser-settings":
          await settingsModal("mcp");
          break;
        case "refresh-details":
          await refreshDetails();
          break;
        case "folder-more":
          state.folderRows = (state.folderRows || 500) + 2000;
          await refreshDetails();
          break;
        case "open-folder":
          state.folder = button.dataset.path;
          state.folderRows = 0;
          await refreshDetails();
          break;
        case "folder-up":
          state.folder = state.folder.split("/").slice(0, -1).join("/");
          state.folderRows = 0;
          await refreshDetails();
          break;
        case "open-file":
          await openFile(button.dataset.path);
          break;
        case "open-diff":
          await openFile(button.dataset.path, true);
          break;
        case "diagnostics": {
          state.openFile = { diagnostics: true };
          const text = await rpc("diagnostics", { id: state.current.id });
          freshDetails().innerHTML =
            `<button class="file-back" data-action="refresh-details">${icon("arrow-left")}${escape(t("back"))}</button><pre class="diagnostics">${escape(text || t("noDiagnostics"))}</pre>`;
          break;
        }
        case "close-modal":
          requestCloseModal();
          break;
        case "settings-discard":
          closeModal();
          break;
        case "size-step":
          UiZoom.press(event, () => button, () => sizeStep(button.dataset.key, Number(button.dataset.step)));
          break;
        case "settings-keep":
          $(".settings-confirm")?.remove();
          nextWindow = null;
          $("#settings-main")?.focus();
          break;
        case "settings-save-close":
          $(".settings-confirm")?.remove();
          await saveSettings(true);
          break;
        case "settings-tab":
          showSettingsTab(button.dataset.tab);
          break;
        case "settings-hit":
          showSetting(button.dataset.tab, button.dataset.key, button.dataset.label);
          break;
        case "setting-reset": {
          // Only a press on the visible button: an unchanged setting has nothing to put back.
          if (button.closest(".setting-changed")?.hidden) break;
          captureSettings();
          const key = button.dataset.key;
          state.settingsDraft[key] = state.defaults[key];
          const main = $("#settings-main"), top = main.scrollTop;
          renderSettings();
          main.scrollTop = top;
          if (SEEN_AT_ONCE.has(key)) applyTheme(state.settingsDraft);
          toast(t("settingResetDone"));
          break;
        }
        case "desktop-notify-test": {
          const target = $("#desktop-notify-result");
          captureSettings();
          const previous = state.settings;
          state.settings = { ...state.settings, desktop_notification_sound: !!state.settingsDraft.desktop_notification_sound };
          const shown = await desktopNotify({ kind: "test", id: "", title: "", detail: t("desktopTestBody") }, true);
          state.settings = previous;
          target.textContent = t(shown ? "desktopTestShown" : "desktopBlocked");
          target.className = "connection-result " + (shown ? "ok" : "fail");
          break;
        }
        case "save-settings":
          await saveSettings();
          break;
        case "anim-reset":
          captureSettings();
          state.settingsDraft["anim_" + button.dataset.slot] = "";
          state.settingsTouched = true;
          renderSettings();
          break;
        case "theme-part":
          showThemePart(button);
          break;
        case "theme-docs-copy":
        case "theme-docs-save":
        case "theme-template":
        case "theme-open":
        case "theme-import":
        case "theme-use":
        case "theme-copy":
        case "theme-save":
        case "theme-delete":
        case "theme-delete-confirm":
        case "theme-keys":
        case "theme-preview-copy":
          await themeAction(action, button.dataset.id);
          break;
        case "choose-engine": {
          const path = await rpc("choose_engine");
          if (path) $("#setting-engine_path").value = path;
          break;
        }
        case "choose-python": {
          const path = await rpc("choose_python");
          if (path) $("#setting-python_path").value = path;
          break;
        }
        case "test-connection": {
          const args = connectionTyped();
          $("#connection-result").className = "connection-result";
          $("#connection-result").textContent = t("setupChecking");
          button.disabled = true;
          try {
            const answer = await rpc("setup_check", args).catch((error) => ({ ok: false, error: error.message }));
            const target = $("#connection-result");
            if (!target) break;
            if (JSON.stringify(connectionTyped()) !== JSON.stringify(args)) {
              forgetCheck();
              break;
            }
            if (answer.ok) modelField.learn("main", args, answer.models);
            target.className = "connection-result " + (answer.ok ? "ok" : "error");
            target.textContent = answer.ok ? `${t("connected")} ${answer.models.length}` : ModelField.says(t, answer);
          } finally {
            button.disabled = false;
          }
          break;
        }
        case "voice-check":
        case "speech-check":
          await voicePage.handle(action);
          break;
        case "notify-test": {
          captureSettings();
          const draft = state.settingsDraft;
          const target = $("#notify-result");
          button.disabled = true;
          target.textContent = "…";
          try {
            const sent = await rpc("notify_test", { token: draft.telegram_token || "", chat_id: draft.telegram_chat_id || "" });
            target.textContent = sent.ok ? t(sent.plain ? "notifyTestPlain" : "notifyTestSent") : sent.code ? t(sent.code) : sent.error;
            target.classList.toggle("fail", !sent.ok);
            target.classList.toggle("ok", !!sent.ok);
          } finally {
            button.disabled = false;
          }
          break;
        }
        case "telegram-find": {
          captureSettings();
          const draft = state.settingsDraft;
          const target = $("#telegram-found");
          button.disabled = true;
          target.className = "connection-result";
          target.textContent = "…";
          try {
            const found = await rpc("telegram_find", { token: draft.telegram_token || "" });
            const chats = found.chats || [];
            // Whoever is chosen here may answer the agent and approve its actions: never a guess among several.
            if (chats.length === 1) telegramChat(chats[0].id, chats[0].name);
            else if (chats.length) target.innerHTML = `<span>${escape(t("telegramFindWho"))}</span> ` +
              chats.map((chat) => `<button class="btn" data-action="telegram-chat" data-id="${escape(chat.id)}" data-name="${escape(chat.name)}">${escape(chat.name)}</button>`).join(" ");
            else {
              target.classList.add("fail");
              target.textContent = found.code ? t(found.code) : found.error;
            }
          } finally {
            button.disabled = false;
            if (target.textContent === "…") target.textContent = "";
          }
          break;
        }
        case "telegram-chat":
          telegramChat(button.dataset.id, button.dataset.name);
          break;
        case "sampling-preset": {
          const preset = SAMPLING_PRESETS[button.dataset.preset];
          for (const key of PRESET_KEYS) setParam(key, preset[key] ?? null);
          renderSamplingState();
          break;
        }
        case "sampling-reset":
          for (const key of Object.keys(SAMPLING_SPECS)) setParam(key, null);
          $("#setting-sampling_extra").value = "";
          renderSamplingState();
          break;
        case "skill-install":
          await installSkill(button.dataset.kind);
          break;
        case "skill-choose-folder": {
          const folder = await rpc("skill_choose", skillPlace());
          if (folder) {
            state.settingsDraft.skills_custom_path = folder;
            $("#skill-custom-path").textContent = folder;
            await refreshSkills();
          }
          break;
        }
        case "skill-replace":
          await installSkill(button.dataset.kind, true, button.dataset.path);
          break;
        case "skill-view": {
          const text = button.closest(".skill-item").querySelector(".skill-text");
          if (text.hidden) text.textContent = await rpc("skill_text", { path: button.dataset.path, ...skillPlace() });
          text.hidden = !text.hidden;
          break;
        }
        case "skill-open":
          await rpc("skill_open", { path: button.dataset.path, folder: !!button.dataset.folder, ...skillPlace() });
          break;
        case "skill-remove":
          if (!sure(button, t("skillRemoveConfirm"))) break;
          state.catalog.skills = (await rpc("skill_remove", { path: button.dataset.path, ...skillPlace() })).skills;
          renderSkills();
          skillReport(`${escape(t("skillRemoved"))}: <b>${escape(button.dataset.name)}</b>. ${escape(t("skillNextMessage"))}`);
          break;
        case "use-skill": {
          const name = button.dataset.name;
          closeModal();
          $("#prompt").value +=
            ($("#prompt").value ? "\n" : "") + `Use skill ${name}. `;
          resizePrompt();
          $("#prompt").focus();
          break;
        }
        case "open-data":
          await rpc("open_data");
          break;
        case "about-copy":
          await rpc("copy", { text: [`Workroom Agent ${state.version || ""}`, state.settings.about_system, navigator.userAgent].filter(Boolean).join("\n") });
          toast(t("copied"));
          break;
        case "notebook-from-settings":
          if (await leaveSettings()) clickAction("notebook");
          break;
        case "command-select":
          pickCommand(button.dataset.value);
          break;
      }
    } catch (error) {
      toast(error.message, true);
    }
  }

  document.addEventListener("input", (event) => {
    const target = event.target;
    if (target.dataset?.setting === "model") openRouter.typed();
    if (["ollama_host", "api_key", "clear_api_key"].includes(target.dataset?.setting)) forgetCheck();
    externals.typed(target);
    locksPage.typed(target);
    hooksPage.typed(target);
    if ("loose" in (target.dataset || {})) loose.set(target.id, target.value);
    if (target.dataset?.setup) {
      setup.input(target);
      return;
    }
    if (ownModel.input(target)) return;
    if (target.matches?.("[data-subagent-prompt]")) {
      // Kept by subagent: the same text is there in its tab, in the panel and beside the chat.
      const agent = target.closest(".subagent-compose")?.dataset.agent;
      if (agent) subagentDrafts.set(agent, target.value);
      return;
    }
    if (target.id === "settings-search") {
      // The page being edited keeps its values while the results are shown.
      if (!target.dataset.searching) captureSettings();
      target.dataset.searching = target.value.trim() ? "1" : "";
      renderSettingsSearch();
      return;
    }
    if (target.closest?.(".settings-modal") && !target.closest("#bounty-root, #devices-root")) {
      state.settingsTouched = true;
      refreshChanged(target);
    }
    if (target.closest?.(".size-control")) sizeShown(target);  // applied when let go (change)
    if (target.dataset?.paramRange) {
      const [, min, max] = SAMPLING_SPECS[target.dataset.paramRange];
      target.style.cssText = rangeFill(Number(target.value), min, max);
      target.closest(".param-row").querySelector("[data-sampling]").value = target.value;
      renderSamplingState();
    } else if (target.dataset?.sampling) {
      const range = target.closest(".param-row").querySelector("[data-param-range]");
      if (range && target.value.trim() !== "") {
        const [, min, max] = SAMPLING_SPECS[target.dataset.sampling];
        range.value = Math.min(max, Math.max(min, Number(target.value)));
        range.style.cssText = rangeFill(Number(target.value), min, max);
      }
      renderSamplingState();
    } else if (target.id === "setting-sampling_extra") renderSamplingState();
    if (event.target.id === "prompt") {
      // Still typing: the message waiting to leave was sent by accident.
      cancelPendingSend();
      if (event.target.value.trim()) warmEngine();
      resizePrompt();
      commandPicker();
      clearTimeout(draftTimer);
      draftTimer = setTimeout(saveDraft, 600);
    }
    if (event.target.id === "model-search") connections.filter();
    if (event.target.id === "session-search") renderSearch(event.target.value);
    if (event.target.id === "palette-search") renderPalette(event.target.value);
    if (event.target.id === "skill-search") renderSkills(event.target.value);
    controls.input(event);
  });
  document.addEventListener("change", (event) => {
    if (event.target.dataset?.setup) {
      setup.input(event.target, "change");
      return;
    }
    if (ownModel.input(event.target, "change")) return;
    if (event.target.dataset?.animSlot) {
      animationChosen(event.target);
      return;
    }
    if (event.target.closest?.(".settings-modal") && !event.target.closest("#bounty-root, #devices-root")) {
      state.settingsTouched = true;
      refreshChanged(event.target);
    }
    for (const box of $$(`#settings-main [data-needs="${event.target.dataset?.setting || ""}"]`)) box.hidden = !event.target.checked;
    if (event.target.id === "theme-follow-system") themeFollow(event.target.checked);
    if (event.target.id === "left-handed") leftHanded(event.target.checked);
    // A feature's switch shows or hides its settings.
    if (event.target.dataset?.featureSwitch) {
      captureSettings();
      renderSettings();
      $(`[data-feature-switch="${event.target.dataset.featureSwitch}"]`)?.focus();
    }
    if (event.target.dataset?.settingNow) keepNow(event.target);
    // The library's way of searching shows the fields of its embeddings address; the model's
    // provider and address show OpenRouter's choices when they name it.
    if (event.target.dataset?.setting === "ollama_host") {
      const shape = addressShape();
      captureSettings();
      // Drawn anew only when the address shows or hides something.
      if (shape !== addressShape()) renderSettingsSoon();
    }
    if (["library_mode", "api_provider"].includes(event.target.dataset?.setting)) {
      captureSettings();
      const draft = state.settingsDraft;
      if (event.target.dataset.setting === "api_provider") {
        // OpenRouter and Anthropic have one address each; leaving one of them, the usual address of
        // the server chosen. Any other address is the user's own and stays.
        const own = { openrouter: OPENROUTER_URL, anthropic: CLAUDE_URL };
        const usual = { openai: "https://api.openai.com/v1", ollama: "http://127.0.0.1:11434",
          llamacpp: "http://127.0.0.1:8080/v1", strata: "http://127.0.0.1:8080/v1" };
        const provider = draft.api_provider, from = Object.values(own).some((url) => originOf(url) === originOf(draft.ollama_host));
        const next = own[provider] || (from ? usual[provider] : "");
        if (next && originOf(next) !== originOf(draft.ollama_host)) {
          draft.ollama_host = next;
          // Back at the server in use: its model again, not the one put in for the server just looked at.
          if (originOf(next) === originOf(state.settings.ollama_host)) draft.model = state.settings.model;
        }
        if (provider === "anthropic" && !/^claude-/i.test(draft.model || "")) draft.model = "claude-opus-5-5";
      }
      renderSettings();
    }
    research.changed(event.target);
    if (event.target.id === "mcp-transport") controls.transportChanged();
    if (event.target.dataset?.paramToggle) {
      const key = event.target.dataset.paramToggle;
      const row = event.target.closest(".param-row");
      const [, , , , fallback] = SAMPLING_SPECS[key];
      const range = row.querySelector("[data-param-range]");
      setParam(key, event.target.checked ? Number(range?.value ?? state.samplingDefaults?.[key] ?? fallback) : null);
      if (event.target.checked && !range) row.querySelector("[data-sampling]").focus();
      renderSamplingState();
    }
    if (event.target.dataset?.setting === "skills_install_target" && state.settingsDraft) {
      state.settingsDraft.skills_install_target = event.target.value;
      $("#skill-custom").hidden = event.target.value !== "custom";
      refreshSkills().catch((error) => skillReport(escape(error.message), true));
    }
    if (event.target.dataset.builtin && state.settingsDraft) {
      const name = event.target.dataset.builtin;
      const disabled = state.settingsDraft.disabled_tools.filter(tool => tool !== name);
      if (!event.target.checked) disabled.push(name);
      state.settingsDraft.disabled_tools = disabled;
    }
    if (event.target.dataset.mcp && state.settingsDraft) {
      const name = event.target.dataset.mcp;
      state.settingsDraft.mcp_enabled = state.settingsDraft.mcp_enabled.filter(
        (row) => row !== name,
      );
      if (event.target.checked) state.settingsDraft.mcp_enabled.push(name);
      $("#mcp-selected").textContent = state.settingsDraft.mcp_enabled.length;
    }
    if (event.target.dataset.setting && state.settingsDraft) {
      captureSettings();
      if (event.target.dataset.setting === "theme") themeChosen(state.settingsDraft, event.target.value);
      if (SEEN_AT_ONCE.has(event.target.dataset.setting)) applyTheme(state.settingsDraft);
      access.mark(state.settingsDraft);
      accessPage.changed(event.target);
    }
    voicePage.changed(event.target);
    if (event.target.id === "browser-for-agent" && state.settingsDraft) {
      const draft = state.settingsDraft, names = browserServers(), others = (draft.mcp_enabled || []).filter((name) => !names.includes(name));
      Object.assign(draft, event.target.checked ? { use_mcp: true, mcp_enabled: [...others, names[0]] } : { mcp_enabled: others });
    }
    webhooksPage.changed(event.target);
    controls.changed(event);
    channelsPage.changed(event.target);
    proxiesPage.changed(event.target);
    locksPage.changed(event.target);
    hooksPage.changed(event.target);
    schedulePage.changed(event);
    personalPages.changed(event);
    if (["search-period", "search-folder"].includes(event.target.id)) {
      state.searchFilters[event.target.id === "search-period" ? "period" : "folder"] = event.target.value;
      renderSearch($("#session-search")?.value || "");
    }
  });

  /* An open window keeps the keyboard: Tab goes round its own fields and buttons and never reaches
     the page behind the backdrop, and a window that opens without taking the keyboard (Schemes,
     Tasks, the library) gets it, on its first field or else its close button. */
  const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), ' +
    'textarea:not([disabled]), summary, [tabindex]:not([tabindex="-1"])';
  const reachable = (node) => !node.closest("[hidden], .hidden") && node.getClientRects().length > 0 && node.checkVisibility();
  /* A group of radio buttons is one stop of Tab: the chosen one, or its first. */
  const stopOf = (node) => {
    if (node?.type !== "radio" || !node.name) return node;
    const group = [...document.getElementsByName(node.name)].filter((one) => one.type === "radio" && one.form === node.form);
    return group.find((one) => one.checked) || group[0];
  };
  // What Tab comes to: not a list the app draws its own over (its tabindex is -1), nor what is switched off.
  const isStop = (node) => node.tabIndex >= 0 && !node.matches(":disabled") && reachable(node) && stopOf(node) === node;
  const windowLayer = () => $$("#modal-root :is(.settings-confirm, .modal-overlay), body > .modal-overlay, body > .modal-overlay .settings-confirm").pop() || null;
  function keepTabInWindow(event) {
    const layer = windowLayer();
    if (!layer || document.activeElement?.closest("#popover, .inline-select-menu")) return false;
    const items = [...layer.querySelectorAll(FOCUSABLE)].filter(isStop);
    if (!items.length) return false;
    const at = items.indexOf(stopOf(document.activeElement));
    // Nothing of the window's own row has the focus, but the user was somewhere in it: on from there. What has the focus and
    // is not of the row (a part that scrolls, a page put in focus) the browser itself goes on from.
    const inside = at === -1 && layer.contains(document.activeElement), from = at !== -1 ? null : inside ? document.activeElement : access.held();
    const beside = from && (event.shiftKey ? items.findLastIndex((item) => from.compareDocumentPosition(item) & Node.DOCUMENT_POSITION_PRECEDING)
      : items.findIndex((item) => from.compareDocumentPosition(item) & Node.DOCUMENT_POSITION_FOLLOWING));
    if (inside && beside >= 0) return false;
    const next = at === -1 ? (beside >= 0 && from ? beside : event.shiftKey ? items.length - 1 : 0)
      : event.shiftKey ? (at === 0 ? items.length - 1 : -1) : (at === items.length - 1 ? 0 : -1);
    if (next === -1) return false;
    event.preventDefault();
    items[next].focus();
    return true;
  }
  new MutationObserver(() => {
    const layer = windowLayer();
    if (!layer || layer.contains(document.activeElement)) return;
    const field = [...layer.querySelectorAll("input:not([type=hidden]):not([disabled]), select:not([disabled]), textarea:not([disabled])")].find(reachable);
    (field || layer.querySelector('[data-action="close-modal"]'))?.focus({ preventScroll: true });
  }).observe($("#modal-root"), { childList: true });

  document.addEventListener("keydown", (event) => {
    if (ownKeys.capture(event)) return; // the field a key is pressed in takes them all
    if (event.key === "Escape" && voice.recording() && voice.cancel()) {
      event.preventDefault();
      return;
    }
    if (event.key === "Escape" && (state.pendingSend || state.undo) && !$("#modal-root").children.length) {
      event.preventDefault();
      if (!cancelPendingSend()) stopRun().catch((error) => toast(error.message, true));
      return;
    }
    if (event.key === "Escape") {
      closePopover();
      $("#command-picker").classList.add("hidden");
      const question = [...document.querySelectorAll(".settings-confirm")].pop();
      if (question) {
        nextWindow = null;
        question.answer ? question.answer(false) : question.remove(); // Esc on the question: back to editing
      }
      else if (closeSettingsForm(event.target)) return;
      else if ($("#modal-root").children.length) requestCloseModal();
      else if (state.selected.size) {
        state.selected.clear();
        renderSidebar();
      }
      return;
    }
    // The field the caret is in: the message's own, whichever of its pieces that is.
    const inField = CodeBlocks.whole(event.target);
    if (event.key === "Tab" && !event.shiftKey && event.target.id === "prompt" && !event.target.value && answerSuggestion()) {
      // The agent's suggestion goes into the box, to send as it is or to change first.
      event.preventDefault();
      event.target.value = answerSuggestion();
      event.target.setSelectionRange(event.target.value.length, event.target.value.length);
      event.target.dispatchEvent(new Event("input", { bubbles: true }));
      return;
    }
    if (event.key === "Tab" && keepTabInWindow(event)) return;
    // Settings: Enter in the search opens the first setting found; Enter in a new profile's name saves it.
    if (event.key === "Enter" && event.target.id === "settings-search") {
      const hit = document.querySelector("#settings-main .settings-hit");
      if (hit) {
        event.preventDefault();
        hit.click();
      }
      return;
    }
    if (event.key === "Enter" && event.target.id === "profile-new-name") {
      event.preventDefault();
      document.querySelector('[data-action="profile-save"]')?.click();
      return;
    }
    // Ctrl+F in Settings looks for a setting.
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "f" && $("#settings-search")) {
      event.preventDefault();
      $("#settings-search").focus();
      $("#settings-search").select();
      return;
    }
    if (inField.id === "prompt" && pickerKeys(event)) return;
    if (inField.id === "prompt" && promptHistory(event)) return;
    if (event.target.id === "palette-search" && paletteKeys(event)) return;
    // 1-9 picks one of the answers the agent offered, unless the user is typing somewhere.
    const offered = state.current?.question?.options;
    if (offered?.length && /^[1-9]$/.test(event.key) && !event.ctrlKey && !event.altKey && !event.metaKey &&
        !$("#modal-root").children.length && !event.target.closest("input, textarea, select, [contenteditable]")) {
      const choice = $(`#question .question-option[data-index="${Number(event.key) - 1}"]`);
      if (choice) {
        event.preventDefault();
        choice.click();
        return;
      }
    }
    const answers = controls.cardKey(event), typed = inField.closest?.("input, textarea, select, [contenteditable]");
    if (typed?.id === "prompt" && typed.value) wroteAt = event.timeStamp;
    const told = answers && (!typed || typed.id === "prompt") && !$("#modal-root").children.length && cardButton(answers === "approve" ? "y" : "n");
    if (told) {
      event.preventDefault();
      // A card that has only just come takes no answer yet (unread). And a press right after the last word was erased or sent was not meant for it.
      if (!event.repeat && event.timeStamp - wroteAt > 1500) told.click();
      return;
    }
    if (ownKeys.keydown(event)) return;
    const command = controls.shortcut(event);
    if (event.target.closest("[data-shortcut]")) return;
    const free = (open) => () => freely(open);
    const handlers = {
      search: free(searchModal),
      new: () => { if (!$("#modal-root").children.length) startChat().catch((error) => toast(error.message, true)); },
      sidebar: () => document.body.classList.toggle("sidebar-hidden"),
      settings: () => { if (!$(".settings-modal")) free(() => settingsModal())(); },
      details: toggleDetails,
      palette: free(() => commandPalette()),
      help: free(() => shortcutSheet()),
      terminal: () => { if (!$("#modal-root").children.length) toggleTerminal(); },
      stop: () => stopNow().catch((error) => toast(error.message, true)),
      "next-waiting": () => { if (!$("#modal-root").children.length) nextWaiting().catch((error) => toast(error.message, true)); },
    };
    if (command === "send" && inField.matches?.("[data-subagent-prompt]")) {
      // The field under a subagent's transcript sends with the same key as the main one.
      event.preventDefault();
      subagentWrite.send(event.target.closest(".subagent-compose"));
      return;
    }
    if (command === "send" && inField.id === "prompt") {
      event.preventDefault();
      $("#command-picker").classList.add("hidden");
      // Enter again while the message waits sends it now; the button and Esc take it back. An empty
      // Enter right after one that has left is the same press twice.
      sendKey();
      return;
    }
    if (command === "send" && (event.ctrlKey || event.metaKey) && !event.defaultPrevented) {
      const done = doneOf(event.target);
      if (done) {
        event.preventDefault();
        return void done.click();
      }
    }
    // Between messages and tabs (Settings -> Appearance): the key is left alone when switched off.
    if (/^(message|tab)-(next|previous)$/.test(command || "")) {
      if (chatAids.key(command)) event.preventDefault();
      return;
    }
    if (handlers[command]) {
      event.preventDefault();
      handlers[command]();
      return;
    }
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      if (event.target.id === "model-search") {
        event.preventDefault();
        const typed = event.target.value.trim(), known = typed !== state.model && $(`#model-list [data-action="set-model"][data-value="${CSS.escape(typed)}"]`);
        connections.pick(typed || state.model, (known || null)?.dataset.connection || connections.current()?.id);
      }
      if (event.target.id === "question-answer") {
        event.preventDefault();
        $('[data-action="answer"][data-value="text"]').click();
      }
      if (event.target.id === "research-brief-change") {
        event.preventDefault();
        $('[data-action="research-brief-answer"]').click();
      }
      const save = !event.defaultPrevented && saveOf(event.target);
      if (controls.enter(event)) event.preventDefault();
      else if (save) {
        event.preventDefault();
        save.click();
      }
    }
  });

  // The system turns light or dark: the theme for that look, the one being chosen while Settings is open.
  matchMedia("(prefers-color-scheme:dark)").addEventListener("change", () =>
    applyTheme($(".settings-modal") && state.settingsDraft ? state.settingsDraft : state.settings),
  );

  /* Apply a tail delta to any transcript owner. False means the page lost sync. */
  function applyTail(owner, { message_count, tail, block_count, blocks }) {
    const messages = owner.messages;
    if (!tail) return message_count === messages.length;
    const previous = messages.at(-1);
    const same = previous?.id === tail.id;
    if (block_count !== undefined) {
      if (!same || !previous.blocks || message_count !== messages.length) return false;
      const next = previous.blocks.slice(0, block_count);
      for (const [index, block] of blocks) {
        if (block.append === undefined) next[index] = block;
        else if (next[index]) next[index] = { ...next[index], text: next[index].text + block.append };
        else return false;
      }
      messages[messages.length - 1] = { ...tail, blocks: next };
      return true;
    }
    if (same && message_count === messages.length) messages[messages.length - 1] = tail;
    else if (message_count === messages.length + 1) messages.push(tail);
    else return false;
    return true;
  }

  function resync(identifier) {
    if (resyncing) return;
    resyncing = true;
    rpc("get_session", { id: identifier }).then((session) => {
      if (state.current?.id === session.id) showSession(session);
    }).catch((error) => toast(error.message, true)).finally(() => { resyncing = false; });
  }

  function mergeDelta(delta, base = state.current) {
    const { message_count, tail, block_count, blocks, agents, timeline_turns, timeline_ids, ...fields } = delta;
    base = { ...base, messages: [...(base.messages || [])] };
    if (timeline_ids) { // only the turns that changed come
      const turns = new Map([...(base.timeline || []), ...timeline_turns].map((turn) => [turn.id, turn]));
      fields.timeline = timeline_ids.map((id) => turns.get(id)).filter(Boolean);
    }
    const inSync = applyTail(base, { message_count, tail, block_count, blocks });
    const subagents = { ...(base.subagents || {}) };
    let agentsInSync = true;
    for (const [id, change] of Object.entries(agents || {})) {
      const { message_count: count, tail: last, block_count: size, blocks: rows, ...rest } = change;
      const agent = subagents[id] = { ...subagents[id], ...rest };
      if (count === undefined) continue; // its transcript was not asked for (agentTranscript)
      agent.messages = [...(agent.messages || [])];
      agentsInSync = applyTail(agent, { message_count: count, tail: last, block_count: size, blocks: rows }) && agentsInSync;
    }
    if (!inSync || !agentsInSync) {
      if (base.id === state.current?.id) resync(fields.id);
      else if (state.split?.id === fields.id)
        rpc("get_session", { id: fields.id, beside: true }).then((session) => split.receive(session)).catch(() => {});
      return null;
    }
    return { ...base, ...fields, subagents };
  }

  /* Settings changed elsewhere, or by one press: everything on the page that follows them. */
  function settingsCame(settings) {
    settingsIndex = null; // its words may be another language's now
    const icons = JSON.stringify([state.settings.custom_icons, state.settings.app_logo]);
    takeSettings(settings);
    followSettings();
    renderComposer();
    askModelPlace();
    applyTheme();
    relabel();
    translateStatic();
    if (icons !== JSON.stringify([state.settings.custom_icons, state.settings.app_logo])) iconsChanged();
    renderAgentTray();  // the tabs above the chat: their sides and pins
    queueRender();  // what the chat shows around its messages (cache, variants, task list, outline)
  }

  function receiveChanged(raw) {
    const event = JSON.parse(raw);
    if (event.type === "under_way") {
      clearTimeout(pending.get(String(event.payload.id))?.timeout);
      return;
    }
    if (event.type === "session_summary") {
      updateSummary(event.payload);
      return;
    }
    if (event.type === "session_gone") {
      state.sessions = state.sessions.filter((row) => row.id !== event.payload);
      renderSidebar();
      if (state.split?.id === event.payload) split.close();
      if (state.current?.id === event.payload) {
        newSession(false);
        toast(t("chatDeletedElsewhere"));
      }
      return;
    }
    if (["tools", "probe", "probe_error", "own_servers"].includes(event.type)) {
      controls.toolEvent(event);
      return;
    }
    if (event.type === "session_delta") {
      if (state.split?.kind === "chat" && state.split.id === event.payload.id && state.split.session) {
        updateSummary(event.payload);
        const merged = mergeDelta(event.payload, state.split.session);
        if (merged) split.receive(merged);
        return;
      }
      if (state.current?.id !== event.payload.id) {
        updateSummary(event.payload);
        return;
      }
      if (resyncing) return;
      event.payload = mergeDelta(event.payload);
      if (!event.payload) return;
      event.type = "session";
    }
    if (event.type === "session") {
      updateSummary(event.payload);
      split.receive(event.payload);
      if (state.current?.id === event.payload.id) {
        const finished = isRunning() && event.payload.status === "idle";
        const catalogChanged = (state.current.tool_catalog !== event.payload.tool_catalog &&
          JSON.stringify(state.current.tool_catalog) !== JSON.stringify(event.payload.tool_catalog)) ||
          state.current.mcp_state !== event.payload.mcp_state;
        // The engine changed the chat's mode itself (a plan approved, the agent entered plan mode):
        // the picker follows, and the next message goes with the mode the agent really has.
        const mode = event.payload.options?.permission_mode;
        const modeChanged = mode && mode !== state.current.options?.permission_mode && mode !== state.permission;
        if (modeChanged) state.permission = mode;
        state.current = event.payload;
        if (modeChanged) renderComposer();
        if (event.payload.status === "idle") askModelPlace();
        queueRender();
        if (catalogChanged) controls.refreshToolPages();
        if (
          finished &&
          state.details &&
          !state.openFile &&
          !["browser", "subagents"].includes(state.tab)
        )
          refreshDetails();
      }
    } else if (event.type === "words") {
      // Another language was chosen: its words come ahead of the settings that name it.
      translations[event.payload.language] = event.payload.words;
    } else if (event.type === "settings") settingsCame(event.payload);
    else if (event.type === "terminal") terminalPage.receive(event.payload);
    else if (event.type === "attention") {
      desktopNotify(event.payload).catch(() => {});
      // Settings -> Voice input: the answer that has just ended in the open chat is read aloud.
      const done = event.payload || {};
      if (done.kind === "finished" && !done.failed && state.settings.speech_enabled && state.settings.speech_auto &&
          state.current?.id === done.id) {
        const answer = [...state.current.messages].reverse().find((row) => row.role === "assistant" && row.complete);
        if (answer && speech.active() !== answer.id) speech.speak(answer.id, answerText(answer));
      }
    }
    else if (event.type === "schedules") schedulePage.update(event.payload);
    else if (event.type === "page_command") runPageCommand(event.payload).catch((error) => toast(error.message, true));
    else if (event.type === "update") setup.showUpdate(event.payload);
    else if (event.type === "toast" && event.payload.good) toast(event.payload.good, false, "", [], true); // what the app did by itself
    else if (event.type === "toast" && event.payload.text) // a file of the app's own was damaged: where the old one is
      toast(event.payload.text, true, "", [{ words: t("openData"), run: () => rpc("open_data") }], true);
    else if (event.type === "scheme_error" || event.type === "toast") toast(event.payload, true);
    else if (event.type === "schemes") schemesPage.update(event.payload);
    else if (event.type === "mcp_renamed") schemesPage.renamed(event.payload);
    else if (event.type === "programs") {
      programsPage.update();
      programChat.refresh();
      schemesPage.programsChanged();
    } else if (event.type === "findings") {
      programChat.refresh();
      findings.update(event.payload);
    }
    else if (event.type === "servers") modelServers.update(event.payload);
    else if (event.type === "own_model") ownModel.update(event.payload);
    else if (event.type === "queue") tasksPage.update(event.payload);
    else if (event.type === "power") powerBar.update(event.payload);
    else if (event.type === "shown") shownPage.update(event.payload);
    else if (event.type === "shown_done") shownPage.finished(event.payload);
    else if (event.type === "queue_done") tasksPage.finished(event.payload);
    else if (event.type === "library") {
      projectLibrary.update(event.payload);
      studyPage.read(event.payload);
    }
    else if (event.type === "study") studyPage.update(event.payload);
    else if (event.type === "watchers") watchersPage.update(event.payload);
    else if (event.type === "watch_told") watchersPage.told(event.payload);
    else if (event.type === "phone") phonePage.update(event.payload);
    else if (event.type === "devices") devicesPage.update(event.payload);
    else if (event.type === "screen") screenAsk.update(event.payload);
  }

  /* Desktop notifications (Settings -> Notifications) while the window is not in front: a turn
     that ended, a question or an approval. The app shows them itself (its tray), with its own
     name and logo, and a click opens the app on that chat; the browser's own notification is
     only the fallback where the app has no tray. */
  const windowInFront = () => document.visibilityState === "visible" && document.hasFocus();
  async function desktopNotify(event, test = false) {
    const settings = state.settings;
    if (!test && !settings[event.kind === "finished" ? "desktop_notify_finished" : "desktop_notify_waiting"]) return false;
    if (!test && (!settings.desktop_notifications || windowInFront())) {
      signals.heard(event);
      return false;
    }
    const chat = event.title || t("untitled");
    const title = test ? t("desktopTestTitle")
      : event.kind === "finished" ? t(event.failed ? "desktopStopped" : "desktopFinished").replace("{title}", chat)
      : t(event.kind === "approval" ? "desktopApproval" : "desktopQuestion").replace("{title}", chat);
    const lines = [];
    if (event.subagent) lines.push(t("notifySubagent") + ": " + event.subagent);
    if (event.detail) lines.push(event.detail);
    if (event.elapsed) lines.push(t("desktopTook").replace("{time}", duration(event.elapsed)));
    const body = lines.join("\n").slice(0, 400) || (test ? t("desktopTestBody") : "");
    const result = await rpc("desktop_notify", { title, body, id: event.id || "" }).catch(() => null);
    if (result?.shown) return true;  // with the sound the system has for it
    signals.heard(event);
    if (!("Notification" in window)) return false;
    if (Notification.permission !== "granted" && (!test || await Notification.requestPermission() !== "granted")) return false;
    try {
      const shown = new Notification(title, {
        body, icon: "favicon.png", tag: "agent-sim-" + (event.id || "test"), renotify: true,
        silent: true, requireInteraction: !test && event.kind !== "finished",
      });
      shown.onclick = () => {
        window.focus();
        shown.close();
        if (event.id && state.current?.id !== event.id && state.sessions.some((row) => row.id === event.id))
          selectSession(event.id).catch((error) => toast(error.message, true));
      };
      return true;
    } catch (error) {
      window.uiErrors.push("Notification: " + error.message);
      return false;
    }
  }
  /* The app says whether its window is in front: an approval goes to the phone at once only
     when it is not (Settings -> Notifications). */
  let focusReported = null;
  function reportFocus() {
    const focused = windowInFront();
    if (!window.agentSimReady || focused === focusReported) return;
    focusReported = focused;
    rpc("window_focus", { focused }).catch(() => {});
  }
  window.addEventListener("focus", reportFocus);
  window.addEventListener("focus", () => { if (state.folderGone) lookForFolder(); }); // brought back meanwhile, or its disk plugged in
  window.addEventListener("blur", reportFocus);
  document.addEventListener("visibilitychange", reportFocus);

  /* Streaming pauses over a text selection; catch up once it clears. Caret moves in the
     prompt also fire this event, so it must never schedule work by itself. */
  document.addEventListener("selectionchange", () => {
    if (renderDeferred && window.getSelection()?.isCollapsed && state.current) {
      renderDeferred = false;
      queueRender();
    }
  });

  async function boot(bridge) {
    desktop = bridge;
    desktop.response.connect((raw) => {
      const result = JSON.parse(raw),
        request = pending.get(result.id);
      if (!request) return;
      clearTimeout(request.timeout);
      pending.delete(result.id);
      if (result.wrong?.key === "folderGone") lookForFolder(); // it went while the chat is open
      result.error
        ? request.reject(result.wrong ? Object.assign(new Error(result.wrong.key ? filled(result.wrong.key, result.wrong.values) : t("errors")?.[result.error] ?? result.error), { wrong: result.wrong }) : new Error(result.error))
        : request.resolve(result.result);
    });
    desktop.changed.connect(receiveChanged);
    const initial = await rpc("bootstrap", { incremental: true, own_language: true });
    state.screenless = !!initial.screenless; // a window over an app that has none (served.js)
    state.began = initial.began;
    translations = initial.translations || window.__fixtureTranslations || {};
    state.settings = initial.settings;
    Icons.setCustom(state.settings.custom_icons, state.settings.app_logo);
    state.sessions = initial.sessions;
    state.drafts = initial.drafts || {};
    state.version = initial.version;
    if (initial.version) $("#app-version").textContent = "v" + initial.version;
    state.model = state.settings.model || "";
    state.permission = state.settings.permission_mode || "default";
    Icons.hydrate();
    applyTheme();
    translateStatic();
    const left = served.left(state.sessions), show = () => { document.documentElement.dataset.ready = ""; };
    if (!left) show();  // the page takes the place of the starting screen (.first-look)
    state.layout = initial.layout || {};
    for (const name of ["browser", "changes", "files", "terminal", "study"]) state[name + "Tab"] = !!state.layout.tabs?.[name];
    state.defaults = initial.defaults || {};
    restoreDraft();
    renderConversation();
    renderPinned();
    shownPage.load();
    if (left) {
      await selectSession(left).catch(() => {});
      show();
      $("#prompt").focus();
    }
    window.agentSimReady = true;
    reportFocus();
    // A fresh install: language, a model and a folder before anything else.
    if (setup.shouldOpen()) setup.open();
    // What the tray asked for while no window was open.
    for (const command of initial.commands || []) runPageCommand(command).catch((error) => toast(error.message, true));
    pollServer();
    // The user's blocks: their tabs, the side panel tab and the line under the composer.
    extensionBlocks.load().then(() => {
      renderConversation();
      renderPinned(true);
      if (state.details) refreshDetails();
    });
  }

  /* Nothing reaches the app any more. A bar over everything says so and what to do, and the page shows nothing as going on. */
  function connectionGone(why) {
    gone = why;
    for (const request of pending.values()) {
      clearTimeout(request.timeout);
      request.reject(new Error(t(gone)));
    }
    pending.clear();
    if (!window.agentSimReady) return;
    state.sessions = state.sessions.map(cutOff);
    if (state.current) state.current = cutOff(state.current);
    if (state.split?.session) split.receive(cutOff(state.split.session));
    server.metrics = null;
    showGone();
    renderSidebar();
    renderConversation();
  }
  /* A chat as the app itself shows it once it is started again: nobody works in it, and the answer being written is cut off. */
  function cutOff({ question, pause, activity, retry, ...chat }) {
    const last = chat.messages?.at(-1), stopped = (block) => (block.state === "running" ? { ...block, state: "interrupted" } : block);
    if (last?.role === "assistant" && !last.complete)
      chat.messages = [...chat.messages.slice(0, -1), { ...last, complete: true, interrupted: true, blocks: (last.blocks || []).map(stopped) }];
    if (chat.subagents) chat.subagents = Object.fromEntries(Object.entries(chat.subagents).map(([id, agent]) => [id, agent.status === "running" ? { ...agent, status: "interrupted" } : agent]));
    if (chat.background_tasks) chat.background_tasks = chat.background_tasks.map((task) => (task.status === "running" ? { ...task, status: "closed" } : task));
    if (chat.check?.status === "running") delete chat.check;
    return { ...chat, status: "idle", asks: false, wants: null, agents_running: 0, background_running: 0 };
  }
  function showGone() {
    const bar = $("#lost-bar"), moved = gone === "connectionMoved";
    bar.hidden = !gone;
    bar.classList.toggle("moved", moved);
    bar.innerHTML = gone && `${icon(moved ? "info" : "alert")}<span>${escape(t(gone))}</span>`;
    document.documentElement.toggleAttribute("data-lost", !!gone);
    renderModelPlace();
  }
  new ResizeObserver(() => document.documentElement.style.setProperty("--lost-bar", $("#lost-bar").offsetHeight + "px")).observe($("#lost-bar"));
  /* It was only the connection: the same app is there. What went on meanwhile is asked for; what is typed stays as it is. */
  async function connectionBack() {
    if (!window.agentSimReady) return location.reload(); // it was cut before there was anything on the page
    gone = "";
    showGone();
    const chat = state.current?.id, beside = state.split?.kind === "chat" && state.split.id;
    const { sessions, settings, commands } = await rpc("bootstrap", { incremental: true, own_language: true });
    state.sessions = sessions;
    settingsCame(settings);
    saveDraft();
    if (chat) showSession(await rpc("get_session", { id: chat }));
    if (beside) split.receive(await rpc("get_session", { id: beside, beside: true }));
    for (const command of commands || []) await runPageCommand(command);
  }

  /* In a browser window the bridge is one loopback WebSocket; Qt uses its web channel. Once cut, it is looked for at once (an app
     without a window ends in a few seconds, web_host.py) and then again and again. An app started anew has another address and
     opens a window of its own. */
  function socketBridge(port, token) {
    const listeners = { r: [], c: [] };
    let socket = null;
    const join = () => new Promise((resolve, reject) => {
      const made = new WebSocket(`ws://127.0.0.1:${port}/?token=${token}`);
      made.onmessage = (event) => listeners[event.data[0]].forEach((listener) => listener(event.data.slice(1)));
      made.onopen = () => resolve(socket = made);
      made.onerror = reject;
      made.onclose = ({ code }) => { if (made === socket) cut(code === 1000); };
    });
    async function cut(taken) { // taken: the app has let this page go for another window of its own
      connectionGone(taken ? "connectionMoved" : "connectionLost");
      while (!taken) {
        if (await join().then(() => true, () => false)) return connectionBack().catch((error) => toast(error.message, true));
        await new Promise((done) => setTimeout(done, 2000));
      }
    }
    return join().then(() => ({
      request: (raw) => socket.send(raw),
      response: { connect: (listener) => listeners.r.push(listener) },
      changed: { connect: (listener) => listeners.c.push(listener) },
    }));
  }

  /* Where the window is and how large, so it opens the same way next time. Moving a window
     fires no event, so it is checked every couple of seconds as well. */
  let windowReported = "";
  function windowState() {
    const maximized = window.outerWidth >= screen.availWidth - 4 && window.outerHeight >= screen.availHeight - 4;
    return { x: window.screenX, y: window.screenY, width: window.outerWidth, height: window.outerHeight, maximized };
  }
  function reportWindow() {
    if (!window.agentSimReady || document.visibilityState === "hidden") return; // minimized: nothing to keep
    const geometry = windowState();
    const key = JSON.stringify(geometry);
    if (key === windowReported) return;
    windowReported = key;
    rpc("window_state", geometry).catch(() => {});
  }
  let windowTimer = 0;
  window.addEventListener("resize", () => {
    clearTimeout(windowTimer);
    windowTimer = setTimeout(reportWindow, 400);
  });
  setInterval(reportWindow, 2000);
  window.addEventListener("beforeunload", reportWindow);

  // In a browser far away (`workroom serve`): served.js knows how it comes in, and what is that browser's own.
  served = ServedPage.create({ t, ask, open: () => state.current?.id || "", attach: (files) => addDropped(files), lost: () => connectionGone("servedLost"),
    back: () => connectionBack().catch((error) => toast(error.message, true)) });
  const host = new URLSearchParams(location.hash.slice(1));
  if (ServedPage.here) served.enter().then(boot).catch((error) => toast(error.message || "Connection failed", true));
  else if (host.has("ws")) {
    socketBridge(host.get("ws"), host.get("token")).then(boot).catch((error) => toast(error.message || "Connection failed", true));
    // A browser window closes without asking, so running agents need this question.
    window.addEventListener("beforeunload", (event) => {
      // Background commands end with the app too.
      // With the app staying in the tray, closing the window stops nothing: no question.
      const stays = state.settings.tray_enabled !== false && state.settings.tray_close_to_tray !== false;
      if (!stays && state.sessions.some((session) => Sidebar.atWork(session) || session.background_running > 0)) {
        event.preventDefault();
        event.returnValue = "";
      }
    });
  } else if (window.qt?.webChannelTransport) {
    const open = () => new QWebChannel(qt.webChannelTransport, (channel) =>
      boot(channel.objects.desktop).catch((error) => toast(error.message, true)));
    if (window.QWebChannel) open();
    else {
      // The Qt window's own channel script, asked for only there: a browser has no qrc: to load it from.
      const script = document.createElement("script");
      script.src = "qrc:///qtwebchannel/qwebchannel.js";
      script.onload = open;
      script.onerror = () => toast("Connection failed", true);
      document.head.append(script);
    }
  } else {
    Icons.hydrate();
    translateStatic();
    $("#prompt").disabled = true;
    toast("Start the desktop application with python main.py", true);
  }
})();
