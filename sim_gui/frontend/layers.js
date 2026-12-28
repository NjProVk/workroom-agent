"use strict";
/* Requests that can be switched off one by one (Settings -> Agent; sim_gui/layers.py): the card under an answer with the
   eye, the window when others stand on a request, new words for an old one, and the lines of other requests that the
   agent changed on the way. */
window.Layers = { create(host) {
  const { state, rpc, t, escape, icon, plural, toast, setMarkup, closeModal, showSession, toEnd, sessionOf, openFiles, takeSettings } = host;
  const $ = (selector) => document.querySelector(selector);
  // Of each state: its mark and its words. One whose every line was rewritten since is in the project all the same.
  const STATES = { on: ["eye", "layerOn"], covered: ["eye", "layerCovered"], off: ["eye-off", "layerOff"], out: ["eye-off", "layerOut"] };
  const UNDO = 60000; // ms in which Ctrl+Z takes the last press back
  const on = () => state.settings.layers !== false;
  const there = (row) => row.state === "on" || row.state === "covered";
  const short = (text, most = 70) => (text.length > most ? text.slice(0, most - 1).trimEnd() + "…" : text);
  const named = (row) => (row.kind === "hand" ? t("layerHand") : t("layerNamed").replace("{request}", () => short((row.title || t("layerUntitled")).replace(/[.。।۔…\s]+$/, ""))));
  let last = null; // the last press: {chat, at}

  // Which answer ends which request ------------------------------------------------------------------------------
  let known = {};
  function ends(session) {
    const rows = session.messages, count = rows.length, tail = rows[count - 1];
    if (known.layers === session.layers && known.count === count && known.tail === tail?.id && known.done === tail?.complete) return known.map;
    const map = new Map();
    let request = "", answer = "";
    const close = () => { if (request && answer) map.set(answer, request); };
    for (const row of rows) {
      if (row.role === "user" && (!row.automatic || row.chat)) {
        close();
        request = row.layer?.of || row.id;
        answer = "";
      } else if (row.role === "assistant" && row.complete) answer = row.id;
    }
    close();
    known = { layers: session.layers, count, tail: tail?.id, done: tail?.complete, map };
    return map;
  }
  const rowOf = (chat, id) => sessionOf(chat)?.layers?.[id];
  /* A message of the user's that is a request with a card (or new words for one): its request. */
  function requestOf(message, session = state.current) {
    const id = message.layer?.of || message.id;
    return on() && message.role === "user" && session?.layers?.[id] ? id : "";
  }

  // The card -----------------------------------------------------------------------------------------------------
  function card(message, chat) {
    const session = on() ? sessionOf(chat) : null, id = session?.layers && ends(session).get(message.id), row = id && session.layers[id];
    if (!row) return "";
    const [mark, words] = STATES[row.state], about = `data-id="${escape(id)}" data-chat="${escape(chat)}"`, title = row.title || wordsOf(chat, id).slice(0, 300) || t("layerUntitled");
    const button = (action, ic, label) => `<button type="button" class="icon-button small" data-action="${action}" ${about} title="${escape(label)}" aria-label="${escape(label)}">${icon(ic)}</button>`;
    const signs = row.state === "out" ? "" : Way.ltr(`<b class="added">+${row.plus}</b>${row.minus ? ` <b class="removed">−${row.minus}</b>` : ""}`);
    const step = (to, label, ic) => `<button type="button" class="variant-step" data-action="layer-variant" ${about} data-to="${to}" title="${escape(t(label))}" aria-label="${escape(t(label))}"${there(row) && to > 0 && to <= row.variants ? "" : " disabled"}>${icon(ic)}</button>`;
    const touched = Object.entries(row.touched || {}).filter(([, count]) => count);
    return `<div class="layer-card ${row.state}" role="group" aria-label="${escape(title)}">` +
      `<button type="button" class="layer-eye" data-action="layer-switch" ${about} data-on="${there(row) ? "" : "1"}" aria-pressed="${there(row)}" title="${escape(t(there(row) ? "layerSwitchOff" : "layerSwitchOn"))}">${icon(mark)}<span>${escape(t(words))}</span></button>` +
      `<button type="button" class="layer-about" data-action="layer-files" ${about} data-message="${escape(message.id)}" title="${escape(title)}"><strong dir="auto">${escape(title)}</strong>` +
      `<small>${Way.dots(escape(plural("layerFiles", row.files)), signs, row.skips ? `<span title="${escape((row.skipped || []).join(", "))}">${escape(t("layerSkipped").replace("{count}", row.skips))}</span>` : "")}</small></button>` +
      (row.variants > 1 ? `<span class="variant-switch" title="${escape(t("layerWords"))}">${step(row.variant - 1, "layerEarlier", "arrow-left")}<span>${Way.ltr(`${row.variant}/${row.variants}`)}</span>${step(row.variant + 1, "layerLater", "arrow-right")}</span>` : "") +
      button("layer-reword", "edit", t("layerReword")) +
      touched.map(([part, count]) => `<div class="layer-touched">${icon("alert")}<span>${escape(t("layerTouched").replace("{lines}", plural("layerLines", count)))}</span>` +
        `<button type="button" class="link-button" data-action="layer-touched" ${about} data-part="${escape(part)}">${escape(t("layerTouchedLook"))}</button></div>`).join("") + `</div>`;
  }
  /* Over the user's own message: new words for an older request, or that one is to go. */
  function label(message) {
    if (!message.layer) return "";
    const first = state.current?.messages.find((row) => row.id === message.layer.of);
    const text = t(message.layer.kind === "takeout" ? "layerMarkOut" : "layerMarkReword").replace("{request}", short(String(first?.text || "").replace(/\s+/g, " "), 60));
    return `<button type="button" class="automatic-label layer-mark" data-action="layer-first" data-id="${escape(message.layer.of)}"${first ? "" : " disabled"}>${icon(message.layer.kind === "takeout" ? "eye-off" : "edit")}<span>${escape(text)}</span></button>`;
  }

  // Windows ------------------------------------------------------------------------------------------------------
  const hush = () => { for (const row of [...$("#toasts").children]) if (row._key === "layer") row.remove(); };
  function open(title, body, footer, className = "") {
    closeModal();
    hush(); // what the last press did would lie over the window; Ctrl+Z is there all the same
    $("#modal-root").innerHTML = `<div class="modal-overlay"><section class="modal compact-modal layer-modal ${className}" role="dialog" aria-modal="true" aria-labelledby="window-title">` +
      `<header class="modal-header"><h2 id="window-title">${escape(title)}</h2><button class="icon-button" data-action="close-modal" aria-label="${escape(t("close"))}">${icon("close")}</button></header>` +
      `<div class="compact-modal-body">${body}</div><footer class="settings-footer">${footer}</footer></section></div>`;
    ($("#modal-root textarea") || $("#modal-root .layer-choice") || $("#modal-root .btn"))?.focus();
  }
  const always = () => `<label class="layer-always"><input type="checkbox" id="layer-always"><span>${escape(t("layerAlways"))}</span></label>`;
  async function keep(key, way) {
    if ($("#layer-always")?.checked) takeSettings(await rpc("save_settings", { [key]: way }));
  }
  function why(row) {
    let chat = row.chat && row.chat !== state.current?.id ? state.sessions.find((one) => one.id === row.chat)?.title : "";
    if (chat && row.title.startsWith(chat.replace(/[.…\s]+$/, ""))) chat = ""; // a chat is called by its first words: they stand above
    // One that stands on another of these has nothing to do with the lines of the request itself.
    if (row.through) return Way.dots(...[chat && escape(t("layerOfChat").replace("{chat}", chat)), escape(t("layerThrough").replace("{request}", () => named(row.through)))].filter(Boolean));
    return Way.dots(...[chat && escape(t("layerOfChat").replace("{chat}", chat)),
      row.names.length && escape(t("layerUses")).replace("{names}", () => row.names.slice(0, 4).map((name) => `<code dir="ltr">${escape(name)}</code>`).join(", ")),
      row.lines && escape(t("layerOver").replace("{lines}", plural("layerLines", row.lines))), row.files.length && `<bdi dir="ltr">${escape(row.files.join(", "))}</bdi>`].filter(Boolean));
  }
  const choice = (way, ic, title, help, off = "") => `<button type="button" class="layer-choice" data-action="layer-choose" data-way="${way}"${off ? " disabled" : ""}>${icon(ic)}<span><strong>${escape(title)}</strong><small>${escape(off || help)}</small></span></button>`;
  let asked = null; // what the open window is about: {chat, id, want, rows, again}
  function held(rows, below, about) {
    asked = { ...about, rows };
    const busy = sessionOf(about.chat)?.status !== "idle" ? t("layerAgentBusy") : "";
    open(t(below ? "layerBelowTitle" : "layerHeldTitle"), `<p class="settings-description">${escape(t(below ? "layerBelowHelp" : "layerHeldHelp"))}</p>` +
      `<ul class="layer-list">${rows.map((row) => `<li><strong dir="auto">${escape(named(row))}</strong><small>${why(row)}</small></li>`).join("")}</ul>` +
      `<div class="layer-choices">${below ? choice("together", "eye", t("layerTogetherOn"), t("layerTogetherOnHelp"))
        : choice("out", "edit", t("layerTakeOut"), t("layerTakeOutHelp"), busy) + choice("together", "eye-off", t("layerTogether"), t("layerTogetherHelp"))}</div>${below ? "" : always()}`,
      `<span></span><div><button class="btn" data-action="close-modal">${escape(t("layerLeave"))}</button></div>`);
  }

  // Pressing -----------------------------------------------------------------------------------------------------
  /* What came of a request to the app. Returns false when there was something in the way. */
  function answered(result, about) {
    if (result.held) held(result.held, result.below, about);
    else if (result.quarrel) toast(t("layerQuarrel").replace("{requests}", result.quarrel.map(named).join(", ")), true);
    else if (result.busy !== undefined) toast(t("layerBusy").replace("{file}", result.busy), true);
    else if (result.half) toast(t("layerHalf").replace("{files}", result.half).replace("{error}", result.failed), true);
    else if (result.failed) toast(t("layerFailed").replace("{error}", result.failed), true);
    else if (result.gone) toast(t("layerGone"), true);
    else return true;
    return false;
  }
  async function press(chat, id, want, together = false) {
    const row = rowOf(chat, id), title = named(row || {}), result = await rpc("layer_switch", { id: chat, request: id, on: want, together });
    if (result.held && !want && state.settings.layers_held === "out" && sessionOf(chat)?.status === "idle") return takeOut(chat, id);
    if (!answered(result, { chat, id, want })) return;
    const others = result.done.with.length;
    last = { chat, at: Date.now() };
    toast((others ? t(want ? "layerCameMany" : "layerWentMany").replace("{request}", title).replace("{others}", plural("layerOthers", others)) : t(want ? "layerCame" : "layerWent").replace("{request}", title)) +
      (result.done.skipped.length ? " " + t("layerNotReached").replace("{files}", result.done.skipped.join(", ")) : ""), false, "layer", [{ words: t("layerUndo"), run: undo }]);
  }
  async function undo() {
    const chat = last?.chat;
    last = null;
    const result = chat && await rpc("layer_undo", { id: chat });
    if (result && result.done !== null && answered(result, { chat })) toast(t("layerUndone"), false, "layer");
  }
  document.addEventListener("keydown", (event) => {
    if (!last || Date.now() - last.at > UNDO || state.current?.id !== last.chat || event.code !== "KeyZ" || !(event.ctrlKey || event.metaKey) || event.shiftKey || event.altKey) return;
    const field = document.activeElement;
    if (field?.isContentEditable || field?.matches?.("textarea:not(:placeholder-shown), input") || $("#modal-root .modal")) return;
    event.preventDefault();
    undo().catch((error) => toast(error.message, true));
  });

  /* A turn of the agent about an old request: its new words, or that it is to go. The press before it is past. */
  async function agent(chat, id, more) {
    last = null;
    hush();
    if (more.kind === "reword" && more.text.trim() === wordsOf(chat, id).trim()) return toast(t("layerSame"), true);
    const result = await rpc("layer_agent", { id: chat, request: id, model: state.model, permission_mode: state.permission, ...more });
    if (!answered(result, { chat, id, want: true, again: more })) return;
    closeModal();
    showSession(result.session);
    toEnd();
  }
  const takeOut = (chat, id) => agent(chat, id, { kind: "takeout" });
  /* The words a request has now: its own, or those of a later rewording. */
  function wordsOf(chat, id) {
    const row = rowOf(chat, id);
    return sessionOf(chat)?.messages.find((one) => one.id === row?.words)?.text || row?.title || "";
  }

  async function reword(chat, id) {
    const text = wordsOf(chat, id);
    if (sessionOf(chat)?.status !== "idle") return toast(t("layerAgentBusy"), true);
    open(t("layerRewordTitle"), `<p class="settings-description">${escape(t("layerRewordHelp"))}</p>` +
      `<textarea id="layer-words" class="tall prose" dir="auto" aria-label="${escape(t("layerRewordTitle"))}">${escape(text)}</textarea><p class="layer-note" id="layer-standing" hidden></p>`,
      `<span>${escape(t("layerRewordTurn"))}</span><div><button class="btn" data-action="close-modal">${escape(t("cancel"))}</button>` +
      `<button class="btn primary" data-action="layer-reword-send" data-id="${escape(id)}" data-chat="${escape(chat)}" disabled>${escape(t("layerReword"))}</button></div>`);
    const words = $("#layer-words"), send = $('[data-action="layer-reword-send"]');
    words.setSelectionRange(text.length, text.length);
    words.addEventListener("input", () => { send.disabled = !words.value.trim() || words.value.trim() === text.trim(); });
    words.addEventListener("keydown", (event) => {
      if (event.key !== "Enter" || !(event.ctrlKey || event.metaKey) || send.disabled) return;
      event.preventDefault();
      send.click();
    });
    $("#modal-root .modal").unsaved = () => (words.isConnected ? words.value !== text : false);
    standing(chat, id);
  }
  /* Under the words: who stands on the request, for the agent hears of them too. */
  async function standing(chat, id) {
    const note = $("#layer-standing"), result = await rpc("layer_standing", { id: chat, request: id }).catch(() => ({}));
    if (!note?.isConnected || !result.rows?.length) return;
    const names = result.rows.slice(0, 3).map(named).join(", ") + (result.rows.length > 3 ? " +" + (result.rows.length - 3) : "");
    note.innerHTML = `${icon("info")}<span>${escape(t("layerStanding").replace("{requests}", names))}</span>`;
    note.hidden = false;
  }

  // Lines of others ----------------------------------------------------------------------------------------------
  async function touched(chat, part) {
    const result = await rpc("layer_touched", { id: chat, request: part });
    if (!answered(result, { chat }) || !result.rows.length) return;
    asked = { chat, part };
    const line = (word, text, name) => (text ? `<div class="${name}"><span>${escape(t(word))}</span><code dir="ltr">${escape(text)}</code></div>` : `<div class="${name}"><span>${escape(t("layerRemoved"))}</span></div>`);
    open(t("layerTouchedTitle"), `<p class="settings-description">${escape(t("layerTouchedHelp"))}</p><ul class="layer-list">${result.rows.map((row) => `<li><strong dir="auto">${escape(named(row))}</strong>` +
      `<small><bdi dir="ltr">${escape(row.path.split(/[\\/]/).pop())}</bdi>${row.alone ? "" : " · " + escape(t("layerTied"))}</small><div class="layer-lines">${line("layerWas", row.was, "was")}${line("layerNow", row.now, "now")}</div></li>`).join("")}</ul>${always()}`,
      `<span></span><div>${result.rows.some((row) => row.alone) ? `<button class="btn" data-action="layer-settle" data-back="1">${escape(t("layerGiveBack"))}</button>` : ""}` +
      `<button class="btn primary" data-action="layer-settle">${escape(t("layerKeep"))}</button></div>`, "wide-modal");
  }

  async function handle(action, data, button) {
    if (!action.startsWith("layer-")) return false;
    const chat = data.chat || state.current?.id;
    button.disabled = true;
    try {
      if (action === "layer-switch") await press(chat, data.id, !!data.on);
      else if (action === "layer-files") openFiles(chat, data.message);
      else if (action === "layer-first") host.revealMessage(data.id);
      else if (action === "layer-reword") await reword(chat, data.id);
      else if (action === "layer-reword-send") await agent(chat, data.id, { kind: "reword", text: ($("#layer-words") || $("#message-edit-text")).value });
      else if (action === "layer-touched") await touched(chat, data.part);
      else if (action === "layer-variant") {
        if (answered(await rpc("layer_variant", { id: chat, request: data.id, number: Number(data.to) }), { chat, id: data.id, want: true })) last = { chat, at: Date.now() };
      } else if (action === "layer-settle") {
        const back = !!data.back;
        await keep("layers_touched", back ? "give_back" : "keep");
        if (answered(await rpc("layer_settle", { id: asked.chat, request: asked.part, give_back: back }), asked)) closeModal();
      } else if (action === "layer-choose") {
        const { chat: where, id, want, again } = asked;
        if (!want) await keep("layers_held", data.way);
        closeModal();
        if (data.way === "out") await takeOut(where, id);
        else if (again) await agent(where, id, { ...again, together: true });
        else await press(where, id, want, true);
      } else return false;
    } finally {
      button.disabled = false;
    }
    return true;
  }
  /* The button beside "Send again" in the window where a message is edited. */
  const editButton = (message) => ((id) => (id ? `<button class="btn primary" data-action="layer-reword-send" data-id="${escape(id)}" title="${escape(t("layerRewordHelp"))}">${escape(t("layerReword"))}</button>` : ""))(requestOf(message));
  return { on, card, label, handle, editButton, shown: () => (on() ? [state.current?.layers, state.split?.session?.layers] : []) };
} };
