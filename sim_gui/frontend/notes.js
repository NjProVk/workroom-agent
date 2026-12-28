/* "Bookmarks and notes": the user's own notes (notes_hub.py) and the messages they marked, in one window, for one chat, a
   project or all of them. A note is a piece of a chat kept with two presses, or words of the user's own. No model is given
   one: it goes to a model only when the user puts it into a message. */
window.NotesPage = { create(host) {
  "use strict";
  const { state, rpc, t, escape, icon, toast, filled, isTemporary, folderName, time, selected, quote, showHit, showChat, close, closePopover, placeToasts } = host;
  const $ = (selector) => document.querySelector(selector);
  const WRONG = new Set(["noteLost", "noteEmpty", "noteLong"]);
  const view = { kind: "", scope: "", data: null, marks: [], shown: 0, turn: 0 };
  let edited = new Map(); // a note being changed -> what is typed for it so far
  let whole = new Set();  // long ones the user opened
  let gone = new Map();   // deleted since the window shows this list: each keeps its place, to be had back
  const isOpen = () => !!$(".notes-modal");
  const chat = () => state.current?.id || "";
  const noteOf = (id) => view.data?.notes.find((note) => note.id === id);

  /* The app does it and answers with the list of the place the window shows. */
  async function call(action, args = {}) {
    try {
      return await rpc("notes", { action, chat: chat(), scope: view.scope, shown: view.shown, ...args });
    } catch (error) {
      toast(WRONG.has(error.message) ? t(error.message) : error.message, true);
      return null;
    }
  }

  // The window ----------------------------------------------------------------------------------------------------
  async function open({ kind = "", scope = "" } = {}) {
    closePopover();
    Object.assign(view, { scope: scope || "project", shown: 0 });
    let data = await call("list");
    if (data && !scope && !data.total && !data.bookmarks) { // nothing in this project: what there is elsewhere
      view.scope = "all";
      data = await call("list");
    }
    if (!data) return;
    const has = { notes: data.total, bookmarks: data.bookmarks };
    view.kind = kind || (has[view.kind] ? view.kind : has.notes || !has.bookmarks ? "notes" : "bookmarks");
    [edited, whole, gone] = [new Map(), new Set(), new Map()];
    $("#modal-root").innerHTML = `<div class="modal-overlay"><section class="modal notes-modal" role="dialog" aria-modal="true" aria-labelledby="notes-title">` +
      `<header class="modal-header"><h2 id="notes-title">${escape(t("notesTitle"))}</h2><button class="icon-button" data-action="close-modal" title="${escape(t("close"))}" aria-label="${escape(t("close"))}">${icon("close")}</button></header>` +
      `<div class="notes-bar"><div class="notes-kinds" role="group" aria-label="${escape(t("notesTitle"))}"></div><div class="notes-scope" role="group" aria-label="${escape(t("notesWhere"))}"></div></div>` +
      `<form class="notes-new"><textarea rows="1" maxlength="20000" dir="auto" placeholder="${escape(t("noteWrite"))}" aria-label="${escape(t("noteWrite"))}"></textarea>` +
      `<button class="btn" type="submit">${icon("plus")}${escape(t("add"))}</button></form><div class="notes-list" data-last=".notes-new textarea"></div></section></div>`;
    const window_ = $(".notes-modal");
    window_.unsaved = () => !!$(".notes-new textarea")?.value.trim() || [...edited].some(([id, text]) => text.trim() !== noteOf(id)?.text);
    window_.addEventListener("submit", submit);
    window_.addEventListener("keydown", keys);
    window_.addEventListener("input", ({ target }) => { const form = target.closest(".note-form"); if (form) edited.set(form.dataset.note, target.value); });
    await take(data);
    if (view.kind === "notes") $(".notes-new textarea").focus({ preventScroll: true });
  }

  async function take(data) {
    const turn = ++view.turn;
    view.data = data;
    if (view.kind === "bookmarks") {
      const marks = await rpc("bookmarks", view.scope === "chat" ? { id: chat() } : view.scope === "project" ? { project: true, chat: chat() } : {});
      if (turn !== view.turn) return;
      view.marks = marks;
    }
    if (isOpen()) draw();
  }

  const choice = (action, name, on, words, more = "") => `<button type="button" class="tab-button${on ? " active" : ""}" aria-pressed="${on}" data-action="${action}" data-name="${name}">${words}${more}</button>`;
  function draw() {
    const { data, kind, scope } = view, list = $(".notes-list"), top = list.scrollTop;
    const count = (number) => ` <em>${number.toLocaleString(state.settings.language || "en")}</em>`;
    $(".notes-kinds").innerHTML = choice("notes-kind", "notes", kind === "notes", icon("note") + escape(t("notes")), count(data.total)) +
      choice("notes-kind", "bookmarks", kind === "bookmarks", icon("bookmark") + escape(t("bookmarks")), count(data.bookmarks));
    $(".notes-scope").innerHTML = (chat() ? choice("notes-scope", "chat", scope === "chat", escape(t("notesHere"))) : "") +
      (data.project ? choice("notes-scope", "project", scope === "project", `<span>${escape(isTemporary(data.project) ? folderName(data.project) : filled("memoryProject", { name: data.project }))}</span>`) : "") +
      choice("notes-scope", "all", scope === "all", escape(t("notesAll")));
    $(".notes-new").hidden = kind !== "notes";
    const notes = [...data.notes, ...gone.values()].sort((one, other) => (one.made < other.made ? 1 : -1)); // the newest first, as the app has them
    list.innerHTML = kind === "notes" ? notes.map(card).join("") + (data.total > data.notes.length ? `<button class="btn notes-more" data-action="notes-more">${escape(filled("notesMore", { n: data.total - data.notes.length }))}</button>` : "") ||
      `<p class="notes-empty">${escape(t("notesEmpty"))}</p>`
      : view.marks.map(mark).join("") || `<p class="notes-empty">${escape(t("bookmarksEmpty"))}</p>`;
    // Only what does not fit is folded: how much that is, the drawn text says.
    for (const text of list.querySelectorAll(".note-text")) {
      const id = text.parentNode.dataset.note, open = whole.has(id);
      if (open || text.scrollHeight > text.clientHeight + 2) text.insertAdjacentHTML("afterend", `<button type="button" class="link-button" data-action="note-whole" data-note="${escape(id)}" ` +
        `aria-expanded="${open}" aria-describedby="note-of-${escape(id)}">${escape(t(open ? "noteFold" : "noteWhole"))}</button>`);
    }
    list.scrollTop = top;
    placeToasts(); // the window is as high as what is in it
  }

  function card(note) {
    const at = `data-note="${escape(note.id)}"`, when = time(note.made);
    // Every card has the same buttons: heard one by one, each says whose it is.
    const line = note.text.split("\n", 1)[0], heard = (words) => `aria-label="${escape(`${words}: ${line.length > 60 ? line.slice(0, 59) + "…" : line}`)}"`;
    const small = (action, ic, words) => `<button type="button" class="icon-button small" data-action="${action}" ${at} title="${escape(words)}" ${heard(words)}>${icon(ic)}</button>`;
    if (edited.has(note.id))
      return `<form class="note-card note-form" ${at} data-then="${escape(`[data-action="note-edit"][data-note="${note.id}"]`)}"><textarea rows="3" maxlength="20000" dir="auto" aria-label="${escape(t("promptEdit"))}">${escape(edited.get(note.id))}</textarea>` +
        `<div class="note-foot"><div class="note-tools"><button type="button" class="btn small" data-action="note-edit-cancel" ${at}>${escape(t("cancel"))}</button><button class="btn small primary" type="submit">${escape(t("save"))}</button></div></div></form>`;
    const text = `<p class="note-text${whole.has(note.id) ? " whole" : ""}" id="note-of-${escape(note.id)}" dir="auto">${escape(note.text)}</p>`;
    if (gone.has(note.id))
      return `<article class="note-card gone" ${at} style="min-height: ${note.height}px">${text}<div class="note-foot"><span class="note-from">${icon("trash")}<span>${escape(t("noteRemoved"))}</span></span>` +
        `<div class="note-tools"><button type="button" class="btn small" data-action="note-back" ${at} ${heard(t("noteBack"))}>${escape(t("noteBack"))}</button></div></div></article>`;
    const words = (name, more = "") => `<span class="note-of" dir="auto">${escape(name)}</span>${more ? `<span>${escape(more)}</span>` : ""}${when ? `<span class="note-when">${escape(when)}</span>` : ""}`;
    const from = !note.chat ? `<span class="note-from">${icon("edit")}${words(t("noteOwn"))}</span>`
      : note.chat.id ? `<button type="button" class="note-from" data-action="note-chat" ${at} title="${escape(t("noteChat"))}" aria-describedby="note-of-${escape(note.id)}">${icon("chat")}${words(note.chat.title || t("untitled"))}${icon("arrow-up-right")}</button>`
      : `<span class="note-from">${icon("chat")}${words(note.chat.title || t("untitled"), t("noteGone"))}</span>`;
    const here = (key) => (isTemporary(note.project) ? t(key + "Temporary") : filled(key, { name: note.project }));
    const place = note.everywhere ? t("noteEverywhere") : here("noteOnly");
    const where = !note.project ? "" : `<button type="button" class="note-where${note.everywhere ? " all" : ""}" data-action="note-everywhere" ${at} title="${escape(note.everywhere ? here("noteHide") : t("noteShow"))}" ${heard(place)}>` +
      `${icon(note.everywhere ? "globe" : "folder")}<span>${escape(place)}</span></button>`;
    return `<article class="note-card" ${at} data-then="${escape(`[data-action="note-back"][data-note="${note.id}"]`)}">${text}<div class="note-foot">${from}<div class="note-tools">${where}` +
      `<button type="button" class="btn small" data-action="note-use" ${at} ${heard(t("noteUse"))}>${icon("quote")}${escape(t("noteUse"))}</button>` +
      `${small("note-copy", "copy", t("menuCopy"))}${small("note-edit", "edit", t("promptEdit"))}${small("note-remove", "trash", t("promptDelete"))}</div></div></article>`;
  }
  const mark = (row) => `<button class="search-result" data-action="bookmark-hit" data-id="${escape(row.session_id)}" data-message="${escape(row.message_id)}">${icon("bookmark")}` +
    `<span><strong>${escape(row.title || t("untitled"))}<em>${escape(Way.dots(t(row.role === "assistant" ? "searchKind_assistant" : "searchKind_user"), row.at ? time(row.at) : ""))}</em></strong>` +
    `<small class="search-snippet">${escape(row.snippet || "")}</small></span>${icon("arrow-up-right")}</button>`;

  // What is typed --------------------------------------------------------------------------------------------------
  async function submit(event) {
    event.preventDefault();
    const form = event.target, field = form.querySelector("textarea"), text = field.value;
    if (!text.trim()) return void field.focus();
    if (form.matches(".notes-new")) {
      const told = await call("add", { text });
      if (!told) return; // the words stay in the field
      if (field.value === text) field.value = "";
      await take(told);
      return void field.focus();
    }
    const told = await call("edit", { note: form.dataset.note, text });
    if (!told) return;
    edited.delete(form.dataset.note);
    await take(told);
  }
  function keys(event) {
    const field = event.target.closest("textarea");
    if (!field || event.isComposing) return;
    if (event.key === "Enter" && !event.shiftKey) field.form.requestSubmit();
    else if (event.key === "Escape" && field.closest(".note-form")) { // the note's own field is closed, not the window
      event.stopPropagation();
      cancel(field.form.dataset.note);
    } else return;
    event.preventDefault();
  }
  function cancel(id) {
    edited.delete(id);
    draw();
  }

  // From the chat ---------------------------------------------------------------------------------------------------
  /* The selected piece is kept at once, in the chat's project; where else it is to be seen is asked beside the word of it. */
  async function keep() {
    const found = selected();
    closePopover();
    if (!found) return;
    getSelection().removeAllRanges();
    const told = await call("add", { text: found.text, chat: found.chat, message: found.message, scope: "chat" });
    if (!told) return;
    const { id, project } = told.note;
    toast(filled("noteKept", { name: project }), false, "note", [
      { words: t("noteShowAll"), run: async () => { if (await call("everywhere", { note: id, on: true })) toast(t("noteShared"), false, "note"); } },
      { words: t("noteOpen"), run: () => open({ kind: "notes", scope: "project" }) }]);
  }

  async function back(id) {
    const told = await call("back", { note: id });
    if (!told) return;
    gone.delete(id);
    if (isOpen()) await take(told);
  }
  async function handle(action, data) {
    const note = noteOf(data.note);
    switch (action) {
      case "bookmarks-open": await open({ kind: data.kind, scope: data.scope === "chat" && chat() ? "chat" : data.scope === "all" ? "all" : "" }); break;
      case "note-keep": await keep(); break;
      case "notes-kind": view.kind = data.name; await take(view.data); break;
      case "notes-scope": {
        Object.assign(view, { scope: data.name, shown: 0 });
        gone = new Map();
        const told = await call("list");
        if (told) await take(told);
        break;
      }
      case "notes-more": {
        view.shown = view.data.notes.length + 100;
        const told = await call("list");
        if (told) await take(told);
        break;
      }
      case "note-chat": if (note) close(() => showHit({ id: note.chat.id, message: note.chat.message })); break;
      case "note-whole": if (!whole.delete(data.note)) whole.add(data.note); draw(); break;
      case "note-everywhere": {
        const told = note && await call("everywhere", { note: note.id, on: !note.everywhere });
        if (!told) break;
        // It stays in the list as it is now, also where it is not shown any more: the press can be taken back.
        view.data.notes = view.data.notes.map((row) => (row.id === told.note.id ? told.note : row));
        draw();
        break;
      }
      case "note-use": if (note) close(() => { showChat(); quote(note.text); }); break;
      case "note-copy": if (note) { await rpc("copy", { text: note.text }); toast(t("copied")); } break;
      case "note-edit": {
        if (!note) break;
        edited.set(note.id, note.text);
        draw();
        const field = $(`.note-form[data-note="${CSS.escape(note.id)}"] textarea`);
        field.focus();
        field.setSelectionRange(field.value.length, field.value.length);
        break;
      }
      case "note-edit-cancel": cancel(data.note); break;
      case "note-remove": {
        const height = $(`.note-card[data-note="${CSS.escape(data.note)}"]`)?.offsetHeight, told = note && await call("remove", { note: note.id });
        if (!told) break;
        gone.set(note.id, { ...note, height }); // as high as it was: nothing under it moves
        await take(told);
        toast(t("noteRemoved"), false, "note", [{ words: t("noteBack"), run: () => back(note.id) }]); // with the window closed as well
        break;
      }
      case "note-back": await back(data.note); break;
      default: return false;
    }
    return true;
  }

  return { open, handle };
} };
