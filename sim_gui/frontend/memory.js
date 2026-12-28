/* What the agent remembers: the page of its notes, and the line under an answer with the notes it drew on. The notes and all that is done with them are the app's (sim_gui/memory_hub.py): a
   change sends one request and draws what comes back. Nothing here asks the user by itself, in the chat least of all. */
window.MemoryPage = (function memoryPage() {
  "use strict";
  const TABS = ["all", "shared", "project", "other", "unused", "past"];
  const REASONS = { date: "memoryOverDate", task: "memoryOverTask", user: "memoryOverUser", agent: "memoryOverAgent" };
  const TEMPORARY = "*";  // in place of a project's name (engine/memory_use.py)
  const LONG = 170;  // letters of a text the cards show at first

  return { create(host) {
    const { state, rpc, t, escape, icon, plural, filled, toast, ask, popover, closePopover, closeModal, selectSession, money, setMarkup } = host;
    const $ = (selector) => document.querySelector(selector);
    const view = { data: null, tab: "all", from: "", query: "", cards: [], total: 0, tidying: false, open: new Set(), editing: null, file: null, menu: null };
    const isOpen = () => !!$(".memory-modal");

    /* Words ------------------------------------------------------------------------------------------- */
    const formats = new Map();
    /* "10 January", with the year when it is another one. A day alone is the user's own; a time is UTC. */
    function day(value) {
      const [date, time] = String(value || "").split(" "), [year, month, number] = date.split("-").map(Number);
      const at = time ? new Date(`${date}T${time}Z`) : new Date(year, month - 1, number);
      if (Number.isNaN(at.getTime())) return "";
      const other = at.getFullYear() !== new Date().getFullYear(), key = (state.settings.language || "en") + other;
      if (!formats.has(key)) formats.set(key, new Intl.DateTimeFormat(state.settings.language || "en", { day: "numeric", month: "long", ...(other ? { year: "numeric" } : {}) }));
      return formats.get(key).format(at);
    }
    const iso = (days) => {
      const at = new Date();
      at.setDate(at.getDate() + days);
      return [at.getFullYear(), at.getMonth() + 1, at.getDate()].map((part) => String(part).padStart(2, "0")).join("-");
    };
    const term = (note) => (!note.until ? t("memoryAlways") : note.until === "task" ? t("memoryTask") : filled("memoryUntil", { date: day(note.until) }));
    const counted = (key, unit, count) => filled(key, { count: plural(unit, count) });  // "used 14 times"
    const cap = (text) => text.replace(/^\p{Ll}/u, (letter) => letter.toLocaleUpperCase(state.settings.language || "en"));  // a mark's word as a line of a menu
    const place = (name) => (name === TEMPORARY || host.isTemporary(name) ? t("memoryTemporary") : name);
    /* Where a note comes from, as markup: its chat (a way to it, while it is there), its project, its day. */
    function origin(note, link = true) {
      const chat = note.chat && (note.chat.title || t("untitled"));
      // A link and no button: a button goes to the next line whole, and leaves "from the chat «" behind.
      const said = !chat ? { user: escape(t("memoryOwn")), file: escape(t("memoryLoaded")) }[note.author]
        : escape(t("memoryFromChat")).replace("{title}", () => (link && note.chat.id ? `<a href="#" class="link-button" data-action="memory-chat" data-id="${escape(note.chat.id)}">${escape(chat)}</a>` : escape(chat)));
      return Way.dots(said, note.project && escape(place(note.project)), escape(day(note.updated)));
    }
    const data = (note) => `data-scope="${escape(note.scope)}" data-title="${escape(note.title)}"`;
    const button = (action, label, attributes = "", kind = "") => `<button type="button" class="btn small ${kind}" data-action="${action}" ${attributes}>${escape(t(label))}</button>`;
    const small = (action, glyph, label, attributes = "") =>
      `<button type="button" class="icon-button small" data-action="${action}" title="${escape(t(label))}" aria-label="${escape(t(label))}" ${attributes}>${icon(glyph)}</button>`;
    const find = (ref) => view.data?.notes.find((note) => note.scope === ref.scope && note.title === ref.title);

    /* The page ---------------------------------------------------------------------------------------- */
    async function open() {
      closeModal();
      Object.assign(view, { data: null, tab: "all", from: "", query: "", cards: [], total: 0, tidying: false, editing: null, file: null, open: new Set() });
      $("#modal-root").innerHTML = `<div class="modal-overlay"><section class="modal memory-modal" role="dialog" aria-modal="true" aria-labelledby="window-title">` +
        `<header class="modal-header"><h2 id="window-title">${escape(t("memoryTitle"))}</h2><button class="icon-button" data-action="close-modal" aria-label="${escape(t("close"))}">${icon("close")}</button></header>` +
        `<div class="memory-body" id="memory-body"><p class="settings-description">${escape(t("loading"))}</p></div></section></div>`;
      if (window.WindowFrame) WindowFrame.attach($(".memory-modal"));
      $(".memory-modal").unsaved = () => !!view.editing && $("#memory-title")?.value + "\n" + $("#memory-text")?.value !== view.editing.before;
      try {
        await act("view");
      } catch (error) { // said where the notes would be
        $("#memory-body").innerHTML = `<div class="connection-result error">${escape(error.message)}</div>`;
        return;
      }
      $("#memory-search")?.focus();
    }
    /* One change, and the page as it is after it. */
    async function act(action, args = {}) {
      const got = await rpc("memory", { action, id: state.current?.id || "", ...args });
      view.data = got;
      draw();
      return got;
    }
    function draw() {
      const body = $("#memory-body");
      if (!body || !view.data) return;
      if (view.tab === "other" && !view.data.others.length) view.tab = view.data.project ? "project" : "all";
      const held = body.contains(document.activeElement) ? document.activeElement.id : null, top = body.scrollTop;
      const stayed = Redraw.into(body, view.editing ? editor() : view.file ? incoming() : head() + attention() + browse());
      body.querySelectorAll("select").forEach(InlineSelect.attach);
      body.scrollTop = top;
      if (held !== null && !view.editing && !stayed) (held && document.getElementById(held) || $("#memory-panel"))?.focus({ preventScroll: true });
    }
    function head() {
      return `<div class="memory-head"><p>${escape(t("memoryIntro"))}</p><div class="memory-actions">` +
        `<button type="button" class="btn" id="memory-tidy" data-action="memory-tidy"${view.tidying ? " disabled" : ""}>${view.tidying ? `<span class="spinner"></span>` : icon("spark")}${escape(t(view.tidying ? "memoryTidying" : "memoryTidy"))}</button>` +
        `<button type="button" class="btn" id="memory-file" data-action="memory-file">${icon("files")}${escape(t("memoryFile"))}</button>` +
        `<button type="button" class="btn primary" id="memory-new" data-action="memory-new">${icon("plus")}${escape(t("memoryNew"))}</button></div></div>`;
    }

    /* One thing at a time that waits for the user: what tidying up found, two notes alike, a note grown old. */
    function attention() {
      const alive = (card) => card.notes.every((ref) => find(ref));
      view.cards = view.cards.filter(alive);
      const card = view.cards[0] || view.data.rivals.find(alive);
      if (card) return card.kind === "old" ? doubt(find(card.notes[0]), card) : choice(card);
      const old = view.data.notes.filter((note) => note.doubted);
      return old.length ? doubt(old.at(-1), null, old.length - 1) : "";
    }
    const more = (count) => (count > 0 ? `<small class="memory-more">${escape(filled("memoryMore", { count }))}</small>` : "");
    const why = (card) => (card?.why ? `<p class="memory-why">${icon("spark")}<span dir="auto">${escape(card.why)}</span></p>` : "");
    const start = (note) => note.body.length > LONG ? note.body.slice(0, LONG).trimEnd() + "…" : note.body;
    function choice(card) {
      const notes = card.notes.map(find).sort((one, other) => (one.updated < other.updated ? -1 : 1));
      return `<section class="memory-ask" id="memory-ask" aria-labelledby="memory-ask-title"><header><h3 id="memory-ask-title">${escape(t({ same: "memorySame", conflict: "memoryConflict" }[card.kind] || "memorySimilar"))}</h3>${more(view.cards.length - 1)}</header>${why(card)}` +
        `<div class="memory-sides">` + notes.map((note) => `<div class="memory-side"><strong>${escape(note.title)}</strong><p>${escape(start(note))}</p><small>${origin(note, false)}</small>` +
          button("memory-keep", "memoryKeep", data(note)) + `</div>`).join("") + `</div>` + button("memory-keep-all", notes.length > 2 ? "memoryKeepAll" : "memoryKeepBoth") + `</section>`;
    }
    function doubt(note, card, left = view.cards.length - 1) {
      return `<section class="memory-ask" id="memory-ask" aria-labelledby="memory-ask-title"><header><h3 id="memory-ask-title">${escape(t("memoryStill"))}</h3>${more(left)}</header>` +
        `<strong class="memory-name">${escape(note.title)}</strong><p>${escape(start(note))}</p><small>${origin(note, false)}</small>${why(card)}` +
        `<div class="memory-buttons">${button("memory-yes", "memoryYes", data(note))}${button("memory-old", "memoryNo", data(note))}${button("memory-edit", "memoryChange", data(note))}</div></section>`;
    }

    /* The tabs and the notes --------------------------------------------------------------------------- */
    const lost = (note) => note.scope.startsWith("other:");  // of a project whose folder is gone
    const KINDS = { all: () => true, shared: (note) => note.scope === "global", project: (note) => note.scope === "project", other: lost, unused: (note) => note.unused };
    const rows = (tab) => (tab === "past" ? view.data.past : view.data.notes.filter(KINDS[tab]));
    function browse() {
      const names = { all: t("memoryAll"), shared: t("memoryShared"), other: t("memoryOthers"), unused: t("memoryUnused"), past: t("memoryPast"),
        project: view.data.project === TEMPORARY ? t("memoryTemporaryTab") : filled("memoryProject", { name: view.data.project }) };
      const tabs = TABS.filter((tab) => (tab !== "project" || view.data.project) && (tab !== "other" || view.data.others.length));
      return `<div class="memory-bar"><div class="memory-tabs" role="tablist" aria-label="${escape(t("memoryPage"))}">` + tabs.map((tab) =>
        `<button type="button" role="tab" id="memory-tab-${tab}" aria-controls="memory-panel" aria-selected="${view.tab === tab}" tabindex="${view.tab === tab ? 0 : -1}" data-action="memory-tab" data-tab="${tab}">` +
        `<span>${escape(names[tab])}</span> <b>${rows(tab).length}</b></button>`).join("") + `</div>` +
        `<input type="search" class="search-input" id="memory-search" value="${escape(view.query)}" placeholder="${escape(t("notebookSearch"))}" aria-label="${escape(t("notebookSearch"))}" autocomplete="off"></div>` +
        sources() + `<div role="tabpanel" id="memory-panel" aria-labelledby="memory-tab-${view.tab}" tabindex="-1">${panel()}</div>`;
    }
    /* The shared notes are written in every project: whose they are. */
    function sources() {
      if (view.tab !== "shared") return "";
      const from = [...new Set(rows("shared").map((note) => note.project).filter(Boolean))].sort();
      if (from.length < 2) return "";
      const option = (value, label) => `<option value="${escape(value)}"${value === view.from ? " selected" : ""}>${escape(label)}</option>`;
      return `<div class="memory-from"><label for="memory-from">${escape(t("memoryFrom"))}</label><select id="memory-from" data-memory-from>${option("", t("memoryAnywhere"))}${from.map((name) => option(name, place(name))).join("")}</select></div>`;
    }
    function panel() {
      const words = view.query.trim().toLowerCase().split(/\s+/).filter(Boolean);
      const found = rows(view.tab).filter((note) => (view.tab !== "shared" || !view.from || note.project === view.from) &&
        words.every((word) => `${note.title}\n${note.body}\n${note.project}\n${note.chat?.title || ""}`.toLowerCase().includes(word)));
      const hint = view.tab === "past" ? filled("memoryPastHelp", { days: view.data.days }) : view.tab === "unused" ? t("memoryUnusedHelp") : view.tab === "other" ? t("memoryOthersHelp") : "";
      const adopt = view.tab !== "other" || !view.data.project ? "" : `<div class="memory-buttons memory-adopt">` + view.data.others.map((other) =>
        `<button type="button" class="btn small" data-action="memory-adopt" data-scope="${escape(other.scope)}">${icon("folder")}${escape(filled("memoryAdopt", { name: place(other.name), project: place(view.data.project) }))}</button>`).join("") + `</div>`;
      const empty = words.length || view.from ? "noResults" : { past: "memoryPastEmpty", unused: "memoryUnusedEmpty" }[view.tab] || "notebookEmpty";
      return (hint ? `<p class="memory-hint">${escape(hint)}</p>` : "") + adopt +
        (found.length ? `<div class="memory-cards">${found.map(view.tab === "past" ? pastCard : card).join("")}</div>` : `<div class="tasks-empty">${escape(t(empty))}</div>`);
    }
    const key = (note) => `${note.id || note.scope}:${note.title}`;
    function text(note) {
      const whole = note.body.length <= LONG && note.body.split("\n").length <= 3 || view.open.has(key(note));
      return `<p class="memory-text${whole ? " whole" : ""}">${escape(note.body)}</p>` +
        (whole ? "" : `<button type="button" class="note-more" data-action="memory-whole" data-key="${escape(key(note))}">${escape(t("showMore"))}</button>`);
    }
    function card(note) {
      const hidden = note.not_here.map((name) => place(name)).join(", ");
      return `<article class="memory-card"><h4>${escape(note.title)}</h4>${text(note)}<small class="memory-origin">${origin(note)}</small>` +
        `<div class="memory-marks"><button type="button" class="memory-mark" data-action="memory-term" aria-haspopup="menu" ${data(note)} title="${escape(t("memoryTerm"))}">${icon("clock")}<span>${escape(term(note))}</span>${icon("chevron-down")}</button>` +
        (view.tab === "all" ? `<span class="memory-mark">${escape(note.scope === "global" ? t("memoryEverywhere") : place(lost(note) ? view.data.others.find((other) => other.scope === note.scope).name : view.data.project))}</span>` : "") +
        (note.used ? `<span class="memory-mark">${escape(counted("memoryUsed", "memoryTimes", note.used))}</span>` : "") +
        (hidden ? `<span class="memory-mark">${escape(filled("memoryNotIn", { names: hidden }))}</span>` : "") + `</div>` +
        `<div class="memory-foot">${button("memory-old", "memoryOld", data(note))}<span></span>${small("memory-edit", "edit", "noteEdit", data(note))}${small("memory-menu", "more", "memoryActions", data(note) + ' aria-haspopup="menu"')}</div></article>`;
    }
    function pastCard(note) {
      const left = Math.max(1, Math.ceil(view.data.days - (Date.now() - new Date(note.gone.replace(" ", "T") + "Z")) / 86400000));
      const at = `data-scope="${escape(note.scope)}" data-past="${note.id}"`;
      return `<article class="memory-card past"><h4>${escape(note.title)}</h4>${text(note)}<small class="memory-origin">${origin(note)}</small>` +
        `<div class="memory-marks"><span class="memory-mark">${escape(t(REASONS[note.reason]))}</span><span class="memory-mark">${escape(counted("memoryLeft", "memoryDays", left))}</span></div>` +
        `<div class="memory-foot">${button("memory-back", "memoryBack", at)}<span></span>${button("memory-forget", "memoryForget", at, "danger")}</div></article>`;
    }

    /* One note being written --------------------------------------------------------------------------- */
    function editor() {
      const { note } = view.editing, scope = note?.scope || view.editing.scope;
      const terms = [["", "memoryAlways"], ["date", "memoryDate"], ...(view.data.chat || note?.until === "task" ? [["task", "memoryTaskOnly"]] : [])];
      const until = !note?.until ? "" : note.until === "task" ? "task" : "date";
      const option = ([value, label], chosen) => `<option value="${value}"${value === chosen ? " selected" : ""}>${escape(cap(label))}</option>`;
      const field = (id, label, input) => `<div class="setting-field"><label for="${id}">${escape(t(label))}</label>${input}</div>`;
      return `<form class="memory-editor" id="memory-form"><h3>${escape(t(note ? "noteEdit" : "memoryNew"))}</h3>` +
        field("memory-title", "noteTitle", `<input id="memory-title" maxlength="160" autocomplete="off" value="${escape(note?.title || "")}">`) +
        field("memory-text", "noteBody", `<textarea id="memory-text" maxlength="20000">${escape(note?.body || "")}</textarea>`) +
        `<div class="memory-pair">` + (note || !view.data.project ? "" : field("memory-scope", "memoryWhere", `<select id="memory-scope">${option(["global", t("memoryEverywhere")], scope)}` +
          `${option(["project", view.data.project === TEMPORARY ? t("memoryTemporaryTab") : filled("memoryProject", { name: view.data.project })], scope)}</select>`)) +
        field("memory-until", "memoryTerm", `<select id="memory-until" data-memory-until>${terms.map(([value, label]) => option([value, t(label)], until)).join("")}</select>`) +
        `<div class="setting-field" id="memory-day-field"${until === "date" ? "" : " hidden"}><label for="memory-day">${escape(t("memoryDay"))}</label><input type="date" id="memory-day" min="${iso(0)}" value="${until === "date" ? note.until : iso(7)}"></div></div>` +
        `<div class="memory-buttons end"><button type="button" class="btn" data-action="memory-cancel">${escape(t("cancel"))}</button><button type="submit" class="btn primary">${escape(t("save"))}</button></div></form>`;
    }
    function edit(note = null) {
      view.editing = { note, scope: view.tab === "project" ? "project" : "global" };
      draw();
      view.editing.before = $("#memory-title").value + "\n" + $("#memory-text").value;
      $(note ? "#memory-text" : "#memory-title").focus();
    }
    async function save() {
      if (!view.editing) return;  // being saved already: pressed twice
      const { note, scope } = view.editing, until = $("#memory-until").value;
      const args = { scope: note?.scope || $("#memory-scope")?.value || scope, title: $("#memory-title").value, body: $("#memory-text").value, previous: note?.title || "",
        until: until === "date" ? $("#memory-day").value : until };
      const was = view.editing;
      try {
        for (const id of ["memory-title", "memory-text", "memory-day"]) {
          const empty = !$("#" + id).value.trim() && !$("#" + id).closest("[hidden]");
          if (empty) return void FieldWrong.show($("#" + id), t(id === "memory-title" ? "wrongNoName" : id === "memory-text" ? "memoryNoText" : "memoryNoDay"));
        }
        view.editing = null;
        await act("save", args);
        $("#memory-panel")?.focus({ preventScroll: true });
      } catch (error) {
        view.editing = was;
        const field = error.wrong && $({ title: "#memory-title", until: "#memory-day" }[error.wrong.field]);
        if (field) FieldWrong.show(field, error.message);
        else toast(error.message, true);
      }
    }

    /* Menus of a note ---------------------------------------------------------------------------------- */
    const item = (action, glyph, label, note, more = {}) => `<button type="button" class="menu-item${more.kind ? " " + more.kind : ""}" data-action="${action}" ${data(note)} ${more.data || ""}>` +
      `${icon(glyph)}<span>${escape(label)}${more.help ? `<small>${escape(more.help)}</small>` : ""}</span></button>`;
    function termMenu(anchor, note) {
      const set = (until, label, help) => item("memory-set", (note.until || "") === until ? "check" : "clock", label, note, { data: `data-until="${until}"`, help, kind: (note.until || "") === until ? "selected" : "" });
      const chat = lost(note) ? null : note.until === "task" || note.chat?.id ? note.chat : view.data.chat;
      popover(anchor, `<div class="memory-menu"><div class="menu-label">${escape(t("memoryTerm"))}</div>` + set("", cap(t("memoryAlways")), t("memoryAlwaysHelp")) +
        set(iso(7), t("memoryWeek"), filled("memoryUntil", { date: day(iso(7)) })) + set(iso(30), t("memoryMonth"), filled("memoryUntil", { date: day(iso(30)) })) +
        item("memory-other-day", "edit", t("memoryDate"), note, !note.until || note.until === "task" ? {} : { kind: "selected", help: term(note) }) +
        (chat ? set("task", t("memoryTaskOnly"), filled("memoryTaskHelp", { title: chat.title || t("untitled") })) : "") + `</div>`);
    }
    function dayMenu(anchor, note) {
      popover(anchor, `<form class="memory-menu memory-day" ${data(note)}><label class="menu-label" for="memory-other">${escape(t("memoryDay"))}</label>` +
        `<input type="date" id="memory-other" required min="${iso(0)}" value="${/^\d/.test(note.until) ? note.until : iso(7)}"><button type="submit" class="btn primary">${escape(t("save"))}</button></form>`);
      $("#memory-other").focus();
    }
    function noteMenu(anchor, note) {
      const project = view.data.project, here = project && note.not_here.includes(project);
      const name = place(project);
      popover(anchor, `<div class="memory-menu"><div class="menu-label">${escape(note.title)}</div>` +
        (project && note.scope !== "project" ? item("memory-move", "folder", filled("memoryToProject", { name }), note, { data: `data-to="project"` }) : "") +
        (note.scope !== "global" ? item("memory-move", "book", t("memoryToShared"), note, { data: `data-to="global"` }) : "") +
        (project && note.scope === "global" && !here ? item("memory-here", "eye-off", filled("memoryHide", { name }), note, { data: `data-on=""` }) : "") +
        (note.not_here.length ? item("memory-here", "eye", t("memoryShow"), note, { data: `data-on="1" data-everywhere="1"` }) : "") +
        `<div class="menu-separator"></div>` + item("memory-delete", "trash", t("memoryDelete"), note, { kind: "danger" }) + `</div>`);
    }

    /* Tidying up --------------------------------------------------------------------------------------- */
    async function tidy() {
      const args = { id: state.current?.id || "", model: state.model || "", ...(state.current ? {} : { connection: state.pickedConnection }) };
      view.tidying = true;
      draw();
      try {
        const plan = await rpc("memory", { action: "tidy_plan", ...args });
        const cost = plan.cost ? ` (${Way.ltr("≈" + money(plan.cost))})` : "";
        if (!plan.own && !await ask({ title: filled("memoryTidyAsk", { model: plan.model }), text: filled("memoryTidyCost", { notes: plan.given, tokens: plan.tokens }).replace("{cost}", cost), yes: t("memorySend"), danger: false })) return;
        const { cards } = await rpc("memory", { action: "tidy", plan: plan.id, ...args });
        if (!isOpen()) return;
        view.cards = cards;
        toast(cards.length ? filled("memoryTidyFound", { count: cards.length }) : t("memoryTidyClean"));
      } catch (error) {
        toast(error.message, true);
      } finally {
        view.tidying = false;
        if (!view.editing) draw();
      }
    }

    /* A file ------------------------------------------------------------------------------------------- */
    function incoming() {
      const { name, rows: found, nowhere } = view.file, count = (one) => found.filter((row) => row.state === one).length;
      const row = (one) => `<div class="memory-row"><label><input type="checkbox" data-memory-row="${one.index}"${view.file.chosen.has(one.index) ? " checked" : ""}><strong>${escape(one.title)}</strong></label>` +
        `${text({ ...one, id: "file" + one.index })}<small class="memory-origin">${Way.dots(escape(one.project ? place(one.project) : t("memoryShared")), one.state === "other" && escape(t("memoryReplaces")))}</small></div>`;
      const offered = found.filter((one) => ["new", "other"].includes(one.state));
      return `<div class="memory-incoming"><h3>${escape(filled("memoryIncoming", { name }))}</h3>` +
        `<p class="memory-hint">${escape([["memoryIncomingNew", "new"], ["memoryIncomingSame", "same"], ["memoryIncomingOver", "over"]].map(([label, one]) => (one === "new" || count(one)) && filled(label, { count: count(one) })).filter(Boolean).join(", "))}.</p>` +
        nowhere.map((one) => `<p class="notice-block">${escape(filled("memoryNowhere", { name: one.name, count: one.count }))}</p>`).join("") +
        (offered.length ? `<p class="memory-hint">${escape(t("memoryIncomingRead"))}</p><div class="memory-rows">${offered.map(row).join("")}</div>` : "") +
        `<div class="memory-buttons end"><button type="button" class="btn" data-action="memory-cancel">${escape(t("cancel"))}</button>` +
        (offered.length > 1 ? `<button type="button" class="btn" data-action="memory-all">${escape(t("memoryAllRows"))}</button>` : "") +
        (offered.length ? `<button type="button" class="btn primary" id="memory-take" data-action="memory-take"${view.file.chosen.size ? "" : " disabled"}>${escape(t("memoryTake"))}</button>` : "") + `</div></div>`;
    }

    /* The line under an answer --------------------------------------------------------------------------- */
    const line = {
      on: () => state.settings.memory_line !== false,
      draw(node, message, chat) {
        Object.assign(node, { _message: message, _chat: chat, className: "answer-memory" });
        const notes = message.memory;
        setMarkup(node, `<button type="button" class="memory-line" data-action="memory-line" aria-expanded="${!!node._open}">${icon("book")}<span>${escape(counted("memoryLine", "memoryNotes", notes.length))}</span>${icon("chevron-down", "facts-chevron")}</button>` +
          (node._open ? `<div class="memory-drawn">${notes.map((note, index) => drawn(node, note, index)).join("")}` +
            `<button type="button" class="link-button" data-action="notebook">${escape(t("memoryWhole"))}</button></div>` : ""));
      },
    };
    /* A note as it is now: what became of it since stands in place of its buttons. */
    function drawn(node, row, index) {
      const now = node._data, note = now?.notes.find((one) => one.scope === row.scope && one.title === row.title);
      const past = now?.past.find((one) => one.scope === row.scope && one.title === row.title);
      const hidden = note?.not_here.includes(now.project), chat = row.chat && state.sessions.find((one) => one.id === row.chat);
      const shown = note || { ...row, chat: chat ? { id: chat.id, title: chat.title } : null, not_here: [] };
      const act = (what, label) => button("memory-line-act", label, `data-what="${what}" data-index="${index}"`);
      const does = !now ? "" : hidden ? `<small>${escape(t("memoryHidden"))}</small>${act("show", "memoryBack")}`
        : note ? act("old", "memoryOld") + (note.scope === "global" && now.project ? act("hide", "memoryNotHere") : "")
          : `<small>${escape(t(past ? "memoryInPast" : "memoryGone"))}</small>${past ? act("back", "memoryBack") : ""}`;
      // A title alone does not say what the note is about: its text unfolds right here.
      const body = (note || past)?.body, open = !!body && !!node._read?.has(index), look = `data-action="memory-line-read" data-index="${index}"`;
      return `<div class="memory-drawn-row"><div><strong${body ? ` ${look}` : ""}>${escape(row.title)}</strong><small>${origin(shown, false)}</small></div><div class="memory-buttons">` +
        (body ? `<button type="button" class="btn small" ${look} id="memory-read-${index}" aria-expanded="${open}">${escape(t(open ? "promptHide" : "mediaShow"))}</button>` : "") + `${does}</div>` +
        (open ? `<p class="memory-text whole">${escape(body)}</p>` : "") + `</div>`;
    }
    async function lineAct(node, args) {
      node._data = await rpc("memory", { id: node._chat, ...args });
      line.draw(node, node._message, node._chat);
      node.querySelector(args.index !== undefined ? `[data-index="${args.index}"][data-what]` : ".memory-line")?.focus({ preventScroll: true });
    }

    /* What is pressed ------------------------------------------------------------------------------------ */
    async function handle(action, given, node) {
      if (action === "notebook") {
        await open();
        return true;
      }
      if (!action.startsWith("memory-")) return false;
      const ref = { scope: given.scope, title: given.title }, note = ref.title && find(ref);
      const box = node.closest(".answer-memory"), anchor = () => view.menu?.isConnected ? view.menu : $("#memory-panel");
      if (node.closest("#popover")) closePopover();
      switch (action) {
        case "memory-line":
          box._open = !box._open;
          line.draw(box, box._message, box._chat);
          if (box._open) await lineAct(box, { action: "view" });
          return true;
        case "memory-line-read": {
          const index = Number(given.index), read = box._read ||= new Set();
          if (!read.delete(index)) read.add(index);
          line.draw(box, box._message, box._chat);
          box.querySelector(`#memory-read-${index}`)?.focus({ preventScroll: true });
          return true;
        }
        case "memory-line-act": {
          const row = box._message.memory[Number(given.index)], { scope, title } = row;
          const past = box._data.past.find((one) => one.scope === scope && one.title === title);
          await lineAct(box, { index: given.index, scope, title, ...{ old: { action: "retire" }, hide: { action: "here", on: false }, show: { action: "here", on: true }, back: { action: "restore", past: past?.id } }[given.what] });
          return true;
        }
        case "memory-tab":
          Object.assign(view, { tab: given.tab, from: "" });
          draw();
          return true;
        case "memory-whole":
          view.open.add(given.key);
          draw();
          return true;
        case "memory-new": edit(); return true;
        case "memory-edit": if (note) edit(note); return true;
        case "memory-cancel":
          Object.assign(view, { editing: null, file: null });
          draw();
          $("#memory-new").focus();
          return true;
        case "memory-term": view.menu = node; termMenu(node, note); return true;
        case "memory-menu": view.menu = node; noteMenu(node, note); return true;
        case "memory-other-day": dayMenu(anchor(), note); return true;
        case "memory-set": await act("term", { ...ref, until: given.until }); return true;
        case "memory-old": {
          const { past } = await act("retire", ref), row = past.filter((one) => one.scope === ref.scope && one.title === ref.title).sort((one, other) => other.id - one.id)[0];
          toast(t("memoryRetired"), false, "memory", row ? [{ words: t("memoryBack"), run: () => act("restore", { scope: row.scope, past: row.id }) }] : []);
          return true;
        }
        case "memory-yes":
          view.cards = view.cards.slice(1);
          await act("confirm", ref);
          return true;
        case "memory-keep": case "memory-keep-all": {
          const shown = view.cards[0] || view.data.rivals.find((one) => one.notes.every(find));
          view.cards = view.cards.slice(1);
          await act("choose", { notes: shown.notes, ...(action === "memory-keep" ? { keep: ref } : {}) });
          return true;
        }
        case "memory-back": await act("restore", { scope: given.scope, past: given.past }); return true;
        case "memory-forget": case "memory-delete": {
          const title = note?.title || view.data.past.find((one) => String(one.id) === given.past && one.scope === given.scope)?.title;
          if (!await ask({ title: filled("memoryDeleteAsk", { title }), text: t("memoryDeleteText"), yes: t("memoryDelete") })) return true;
          await (note ? act("delete", ref) : act("forget", { scope: given.scope, past: given.past }));
          return true;
        }
        case "memory-move": await act("move", { ...ref, to: given.to }); return true;
        case "memory-adopt": {
          const { left } = await act("adopt", { scope: given.scope });
          if (left) toast(filled("memoryAdoptLeft", { count: left }), true);
          return true;
        }
        case "memory-here": await act("here", { ...ref, on: !!given.on, everywhere: !!given.everywhere }); return true;
        case "memory-chat":
          closeModal(true);
          await selectSession(given.id);
          return true;
        case "memory-tidy": await tidy(); return true;
        case "memory-file":
          popover(node, `<div class="memory-menu"><button type="button" class="menu-item" data-action="memory-save-file">${icon("export")}<span>${escape(t("memoryToFile"))}<small>${escape(t("memoryToFileHelp"))}</small></span></button>` +
            `<button type="button" class="menu-item" data-action="memory-open-file">${icon("import")}<span>${escape(t("memoryFromFile"))}<small>${escape(t("memoryFromFileHelp"))}</small></span></button></div>`);
          return true;
        case "memory-save-file": {
          const saved = await rpc("memory", { action: "save_file" });
          if (saved) toast(filled("memorySaved", { count: saved.count }));
          return true;
        }
        case "memory-open-file":
          view.file = await rpc("memory", { action: "open_file", id: state.current?.id || "" });
          if (view.file) view.file.chosen = new Set();  // the user's own choice: anybody may have written the file
          draw();
          return true;
        case "memory-all":
          for (const row of view.file.rows) if (row.state === "new") view.file.chosen.add(row.index);
          draw();
          return true;
        case "memory-take": {
          const chosen = [...view.file.chosen];
          view.file = null;
          const { taken } = await act("take", { rows: chosen });
          toast(filled("memoryTaken", { count: taken }));
          return true;
        }
        default: return false;
      }
    }
    document.addEventListener("input", (event) => {
      if (event.target.id !== "memory-search") return;
      view.query = event.target.value;
      $("#memory-panel").innerHTML = panel();
    });
    document.addEventListener("change", (event) => {
      if (event.target.matches?.("[data-memory-from]")) {
        view.from = event.target.value;
        $("#memory-panel").innerHTML = panel();
      } else if (event.target.matches?.("[data-memory-row]")) {
        view.file.chosen[event.target.checked ? "add" : "delete"](Number(event.target.dataset.memoryRow));
        $("#memory-take").disabled = !view.file.chosen.size;
      } else if (event.target.matches?.("[data-memory-until]")) $("#memory-day-field").hidden = event.target.value !== "date";
    });
    document.addEventListener("submit", async (event) => {
      const form = event.target.closest("#memory-form, form.memory-day");
      if (!form) return;
      event.preventDefault();
      if (form.id === "memory-form") return void save();
      const args = { scope: form.dataset.scope, title: form.dataset.title, until: $("#memory-other").value };
      closePopover();
      await act("term", args).catch((error) => toast(error.message, true));
    });

    return { handle, line };
  } };
})();
