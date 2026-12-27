/* The window of actions: what the person showed once in the browser, done again by the app without a model
   (sim_gui/shown_hub.py). At the left the actions, at the right the chosen one, or the one just recorded: its steps in
   words, what goes and what changes from time to time. The app says every step in words; a step changed here is said
   anew by it, so the window, the chat and the phone read alike. */
window.ShownPage = { create(host) {
  "use strict";
  const { state, rpc, t, escape, icon, toast, ask, plural, filled } = host;
  const $ = (selector) => document.querySelector(selector);
  const view = { data: null, id: "", draft: null, began: "", busy: false, given: {}, keeping: null }; // draft: an action not kept yet, or being changed; given: what is said at the start, by the action
  const isOpen = () => !!$(".shown-modal");
  const enabled = () => state.settings.show_once !== false;
  const call = (action, args = {}) => rpc("shown", { action, ...args }).catch((error) => {
    throw new Error(/^shown[A-Z]\w+$/.test(error.message) ? t(error.message) : error.message);
  });
  const chosen = () => view.data?.actions.find((row) => row.id === view.id);
  const given = () => (view.given[view.id] ||= {});
  const when = (value) => (value ? new Intl.DateTimeFormat(state.settings.language || "en", { day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" }).format(new Date(value)) : "");
  const OFF = { wandered: "shownOff_wandered", again: "shownOff_again", hand: "shownOff_hand" };
  const REPEATS = ["once", "daily", "weekdays", "monthly", "interval"];

  /* The sidebar: how many actions wait for an answer, and a sign at the chats their questions stand in (sidebar.js). */
  function link() {
    const button = $("#shown-link");
    if (!button) return;
    button.hidden = !enabled();
    const chats = (view.data?.actions || []).filter((row) => row.run?.asks).map((row) => row.run.chat), mark = button.querySelector(".watch-mark");
    mark.hidden = !chats.length;
    mark.innerHTML = chats.length ? `<span aria-hidden="true">${chats.length}</span><span class="sr-only">${escape(plural("shownToAnswer", chats.length))}</span>` : "";
    const now = new Set(chats);
    if ([...now].join() === [...(state.actionsAsk || [])].join()) return;
    state.actionsAsk = now;
    host.renderSidebar();
  }
  /* What is said before chats are deleted: the actions at work in them stop too. */
  function stopsWith(ids) {
    const names = (view.data?.actions || []).filter((row) => row.run && ids.includes(row.run.chat)).map((row) => filled("shownQuoted", { text: row.name }));
    return names.length ? filled("shownStopsToo", { names: names.join(", ") }) : "";
  }
  async function load() {
    if (enabled()) update(await call("list").catch(() => ({ actions: [] })));
  }
  function update(data) {
    view.data = data;
    link();
    if (!isOpen()) return;
    if (!view.draft && !chosen()) view.id = data.actions[0]?.id || "";
    draw();
  }

  async function open(id = "") {
    $("#modal-root").innerHTML = `<div class="modal-overlay"><section class="modal shown-modal" role="dialog" aria-modal="true" aria-label="${escape(t("shownTitle"))}">` +
      `<header class="modal-header"><h2>${escape(t("shownTitle"))}</h2><div class="modal-header-actions">` +
      `<button class="btn primary" id="shown-another" data-action="shown-begin" hidden>${icon("plus")}${escape(t("shownBegin"))}</button>` +
      `<button class="icon-button" data-action="shown-bring" title="${escape(t("shownImport"))}" aria-label="${escape(t("shownImport"))}">${icon("import")}</button>` +
      `<button class="icon-button" data-action="close-modal" aria-label="${escape(t("close"))}">${icon("close")}</button></div></header>` +
      `<div class="shown-body"><nav class="shown-list" aria-label="${escape(t("shownTitle"))}"></nav><div class="shown-main"></div></div></section></div>`;
    if (window.WindowFrame) WindowFrame.attach($(".shown-modal"));
    $(".shown-modal").unsaved = () => draftChanged() || [...document.querySelectorAll(".shown-main [data-typed]:not([data-shown-given])")].some((node) => node.value !== node.defaultValue);
    $(".shown-modal").kept = () => view.keeping;
    if (id) view.id = id;
    if (view.data) update(view.data);
    update(await call("list"));
  }
  /* What was just recorded, to be put in order. */
  async function draft(action) {
    view.draft = { ...action, fresh: true };
    await open();
  }

  /* Drawn --------------------------------------------------------------------------------------------------------------- */
  /* What was put aside when it was recorded is no step any more: the rest are counted as they stand. */
  const place = (row, n) => Math.max(1, row.steps.filter((step) => !step.off).findIndex((step) => step.n === n) + 1);
  function draw(again) {
    if (!isOpen()) return; // closed while the app was answering
    $("#shown-another").hidden = !view.data.actions.length || !!view.draft;
    gather();
    const rows = view.data?.actions || [], main = $(".shown-main"), list = $(".shown-list");
    list.hidden = !rows.length && !view.draft;
    $('.shown-modal .modal-header [data-action="shown-bring"]').hidden = !rows.length && !view.draft; // the empty window says it in words
    list.innerHTML = (view.draft?.fresh ? `<button class="shown-item active" aria-current="true">${icon("edit")}<span>${escape(view.draft.name || t("shownFresh"))}</span></button>` : "") +
      rows.map((row) => `<button class="shown-item${!view.draft?.fresh && row.id === view.id ? " active" : ""}" ${!view.draft?.fresh && row.id === view.id ? 'aria-current="true"' : ""} data-action="shown-pick" data-id="${escape(row.id)}">` +
        `${icon(row.run?.asks ? "question" : row.run ? "refresh" : row.strange ? "shield" : "zap")}<span><strong>${escape(row.name)}</strong><small>${escape(brief(row))}</small></span></button>`).join("");
    const what = view.draft ? "draft" : view.id, html = view.draft ? drafted(view.draft) : chosen() ? action(chosen()) : empty();
    if (!again && main.firstChild && view.what === what && view.html === html) return;
    // Drawn anew while something is typed: the words, the field and its caret stay. A password half typed goes from the
    // old field to the new one and is kept nowhere.
    const same = view.what === what, top = same ? main.scrollTop : 0, active = document.activeElement;
    const at = active?.id && main.contains(active) ? { id: active.id, from: active.selectionStart, to: active.selectionEnd } : null;
    const typed = same ? [...main.querySelectorAll("[data-typed][id]")].map((node) => [node.id, node.dataset.of, node.value]) : [];
    Object.assign(view, { what, html, drawing: true }); // a field taken away says "changed", as if it had been left
    const stayed = same ? Redraw.into(main, html, !!active?.dataset.typed) : void (main.innerHTML = html);
    view.drawing = false;
    main.querySelectorAll("select").forEach(InlineSelect.attach);
    for (const [id, of, value] of typed) {
      const node = document.getElementById(id);
      if (node && node.dataset.of === of && !(stayed && node === active)) keepTyped(node, value);
    }
    main.scrollTop = top;
    const field = at && !stayed && document.getElementById(at.id);
    if (field) {
      field.focus({ preventScroll: true });
      try { field.setSelectionRange(at.from, at.to); } catch { /* a number has no caret */ }
    }
  }
  /* Words the app put back into a field: the browser does not call them a change when the field is left (left). */
  function keepTyped(node, value) {
    node.value = value;
    Object.assign(node.dataset, { typed: "1", again: "1" });
  }
  const isTyped = (node) => node.matches("textarea, input:not([type=checkbox])");
  function typing({ target }) {
    if (!isOpen() || !target.closest(".shown-main") || !isTyped(target)) return;
    target.dataset.typed = "1";
    if (target.dataset.shownGiven) given()[target.dataset.shownGiven] = target.value;
  }
  function left({ target }) {
    if (target.dataset?.typed && target.dataset.again) changed({ target });
  }
  const brief = (row) => (row.run?.asks ? t("shownAsking") : row.run ? filled("shownRunning", { n: place(row, row.run.step) }) : row.next ? Way.dots(t("shownNext"), when(row.next)) : row.runs[0] ? ended(row, row.runs[0]) : plural("shownStepCount", row.steps.filter((step) => !step.off).length));
  const ended = (row, run) => (run.state === "done" ? filled("shownDone", { seconds: Math.round(run.seconds) }) : filled(`shownEnd_${run.state}${!run.step && ["stopped", "failed", "cut"].includes(run.state) ? "_0" : ""}`, { n: run.step ? place(row, run.step) : 0 }));
  function empty() {
    return `<div class="shown-empty">${icon("zap")}<h3>${escape(t("shownEmptyTitle"))}</h3><p>${escape(t("shownEmpty"))}</p>` +
      `<div><button class="btn primary" data-action="shown-begin">${escape(t("shownBegin"))}</button><button class="btn" data-action="shown-bring">${icon("import")}${escape(t("shownImport"))}</button></div></div>`;
  }

  /* A step's own menu of what is written there: as it was shown, or another thing each time. */
  function values(step) {
    if (!step.value || step.do === "click" && !step.offer) return "";
    const { value } = step, secret = value.kind === "ask" && value.secret;
    const kinds = [["text", t("shownValue_text")], ["given", t("shownValue_given")], ...(value.date || value.kind === "date" ? ["month:0", "month:1", "day:0", "day:1", "month_start:1", "month_end:1"].map((one) => ["date:" + one, t("shown_" + one.replace(":", "_"))]) : []),
      ["ask", t("shownValue_ask")], ...(step.do === "type" ? [["line", t("shownValue_line")]] : []), ...(view.data?.secrets || []).map((one) => ["secret:" + one.id, filled("shownSecret", { name: one.name })])];
    const now = value.kind === "secret" ? "secret:" + value.id : value.kind === "date" ? `date:${value.what}:${value.back}` : value.kind;
    const offered = secret ? kinds.filter(([key]) => key === "ask" || key.startsWith("secret:")) : kinds;
    if (!offered.some(([key]) => key === now)) offered.push([now, step.words]);
    const more = value.kind === "given" ? `<input data-shown-value="name" data-n="${step.n}" id="shown-given-${step.n}" value="${escape(value.name)}" maxlength="40" aria-label="${escape(t("shownGivenName"))}" placeholder="${escape(t("shownGivenName"))}">`
      : value.kind === "line" ? `<input data-shown-value="path" data-n="${step.n}" id="shown-line-${step.n}" value="${escape(value.path)}" dir="ltr" aria-label="${escape(t("shownLineFile"))}" placeholder="${escape(t("shownLineFile"))}">` : "";
    return `<div class="shown-value"><select data-shown-kind="${step.n}" aria-label="${escape(t("shownWhat"))}">${offered.map(([key, words]) => `<option value="${escape(key)}" ${key === now ? "selected" : ""}>${escape(words)}</option>`).join("")}</select>${more}</div>`;
  }
  function stepRow(step, editing, foreign, at = step.n) {
    const why = step.off ? step.why || t(OFF[step.off] || "shownOff_model") : "";
    let chips = [step.risky ? `<em class="shown-chip warn">${icon("shield")}${escape(t("shownAlways"))}</em>` : "",
      editing && step.offer && !step.off ? `<button type="button" class="shown-chip" data-action="shown-offer" data-n="${step.n}">${escape(filled("shownOffer", { what: step.offered }))}</button>` : ""].join("");
    if (!editing && step.repair) chips += `<span class="shown-repair">${escape(filled("shownRepair", { name: step.repair }))} <button type="button" class="btn small" data-action="shown-repair" data-n="${step.n}" data-yes="1">${escape(t("shownYes"))}</button>` +
      `<button type="button" class="btn small" data-action="shown-repair" data-n="${step.n}" aria-label="${escape(`${t("shownRepairNo")} ${step.n}`)}">${escape(t("shownRepairNo"))}</button></span>`;
    const buttons = !editing ? "" : `<button type="button" class="icon-button small" data-action="shown-careful" data-n="${step.n}" aria-pressed="${!!step.careful}" title="${escape(t("shownCareful"))}" aria-label="${escape(`${t("shownCareful")} ${step.n}`)}">${icon("shield")}</button>` +
      `<button type="button" class="btn small" data-action="shown-off" data-n="${step.n}" aria-label="${escape(`${t(step.off ? "shownBringBack" : "shownPutAside")} ${step.n}`)}">${escape(t(step.off ? "shownBringBack" : "shownPutAside"))}</button>`;
    return `<li class="shown-step${step.off ? " off" : ""}"><b>${at}</b><div><p dir="auto">${escape(step.words)}</p>${step.address && foreign ? `<small class="shown-address" dir="ltr">${escape(step.address)}</small>` : ""}${why ? `<small>${escape(why)}</small>` : ""}${chips}${editing && !step.off ? values(step) : ""}</div><span class="shown-tools">${buttons}</span></li>`;
  }
  const notes = (row) => (row.fresh ? [row.missed ? filled("shownMissed", { count: row.missed }) : "", row.steps.some((step) => step.careful) ? t("shownGuarded") : ""] : []).filter(Boolean).join(" ");
  /* The one just recorded, or one whose steps are being changed. */
  function drafted(row) {
    return `<h3 class="shown-title">${escape(t(row.fresh ? "shownWhatYouDid" : "shownChange"))}</h3>` +
      `<div class="setting-field"><label for="shown-said">${escape(t("shownSaid"))}</label><textarea id="shown-said" rows="2" maxlength="2000" placeholder="${escape(t("shownSaidExample"))}">${escape(row.said || "")}</textarea>` +
      `<div class="shown-weigh"><button class="btn" data-action="shown-weigh" ${view.busy ? "disabled" : ""}>${view.busy ? '<span class="spinner"></span>' : icon("spark")}${escape(t(view.busy ? "shownWeighing" : "shownWeigh"))}</button><small>${escape(t("shownWeighHelp"))}</small></div></div>` +
      (notes(row) ? `<p class="shown-note">${escape(notes(row))}</p>` : "") +
      `<ol class="shown-rows">${row.steps.map((step) => stepRow(step, true, row.foreign)).join("")}</ol>` +
      `<div class="setting-field"><label for="shown-name">${escape(t("shownName"))}</label><input id="shown-name" maxlength="120" value="${escape(row.name)}" autocomplete="off"></div>` +
      `<footer class="shown-foot"><button class="btn primary" data-action="shown-save">${escape(t("save"))}</button><button class="btn" data-action="shown-drop">${escape(t(row.fresh ? "shownThrow" : "cancel"))}</button></footer>`;
  }

  function action(row) {
    const asks = row.run?.asks, plan = row.schedule || { repeat: "", enabled: false, time: "10:00", day: 1, days: [0, 1, 2, 3, 4], every: 60 };
    const facts = [row.usual ? filled("shownUsually", { seconds: Math.round(row.usual) }) : "", t("shownNoTokens"), row.command ? "/" + row.command : "", row.next ? Way.dots(t("shownNext"), when(row.next)) : "", row.addresses.join(", ")].filter(Boolean);
    const field = (label, body, id) => `<div class="setting-field"><label for="${id}">${escape(t(label))}</label>${body}</div>`;
    return `<header class="shown-head"><div><h3 class="shown-title">${escape(row.name)}</h3><p class="shown-facts">${facts.map((one) => `<span dir="auto">${escape(one)}</span>`).join("")}</p></div>` +
      (row.run ? `<button class="btn" data-action="shown-stop">${icon("stop")}${escape(t("shownStop"))}</button>`
        : row.strange ? "" : `<button class="btn primary" data-action="shown-run">${icon("zap")}${escape(t("shownRun"))}</button>`) + `</header>` +
      (row.strange ? `<section class="shown-strange">${icon("shield")}<div><strong>${escape(t("shownStrange"))}</strong><p>${escape(filled("shownStrangeHelp", { sites: row.addresses.join(", ") }))}</p><button class="btn primary" data-action="shown-trust">${escape(t("shownTrust"))}</button></div></section>` : "") +
      (asks ? `<section class="shown-asks" role="group" aria-label="${escape(t("shownAsking"))}"><p dir="auto">${escape(asks.message)}</p>${asks.picture ? `<img src="${escape(asks.picture)}" alt="${escape(t("shownPicture"))}">` : ""}` +
        (asks.options && !asks.on_page ? "" : `<div class="shown-reply">${asks.on_page ? `<button class="btn primary" data-action="shown-point">${icon("cursor")}${escape(t("pointShow"))}</button>`
          : `<input id="shown-answer" class="question-input" data-of="${escape(asks.id || "")}" type="${asks.secret === "password" || asks.secret === "card" ? "password" : "text"}" autocomplete="off" aria-label="${escape(asks.message)}"><button class="btn primary" data-action="shown-reply">${escape(t("answer"))}</button>`}</div>`) +
        `<div class="shown-options">${(asks.options || []).filter((words) => words !== t("shownStop")).map((words, index) => `<button class="btn${index || asks.on_page ? "" : " primary"}" data-action="shown-answer" data-value="${escape(words)}">${escape(words)}</button>`).join("")}</div></section>`
        : row.run ? `<p class="shown-going"><span class="spinner"></span>${escape(filled("shownRunning", { n: place(row, row.run.step) }))}</p>` : "") +
      (row.given.length && !row.run && !row.strange ? `<section class="shown-given"><h4>${escape(t("shownGivenTitle"))}</h4>${row.given.map((one, index) =>
        `<div class="setting-field"><label for="shown-give-${index}" dir="auto">${escape(one.name)}</label><input id="shown-give-${index}" data-shown-given="${escape(one.name)}" value="${escape(given()[one.name] ?? one.text)}"></div>`).join("")}</section>` : "") +
      `<div class="setting-toggle"><span><strong>${escape(t("shownAlone"))}</strong><small>${escape(t("shownAloneHelp"))}</small></span><input class="switch" type="checkbox" id="shown-alone" ${row.alone ? "checked" : ""} aria-label="${escape(t("shownAlone"))}"></div>` +
      `<h4>${escape(t("shownSteps"))}</h4><ol class="shown-rows">${row.steps.filter((step) => !step.off).map((step, at) => stepRow(step, false, row.foreign, at + 1)).join("")}</ol>` +
      `<div class="field-pair">${field("shownFolder", `<div class="shown-folder"><input id="shown-folder" value="${escape(row.folder)}" dir="ltr" placeholder="${escape(t("shownFolderNone"))}"><button class="btn" data-action="shown-folder">${icon("folder")}${escape(t("shownChooseFolder"))}</button></div>`, "shown-folder")}` +
      `${field("shownCommand", `<input id="shown-command" value="${escape(row.command)}" maxlength="40" placeholder="${escape(t("shownCommandExample"))}">`, "shown-command")}</div>` +
      `<div class="field-pair">${field("scheduleRepeat", `<select id="shown-repeat"><option value="">${escape(t("shownByHand"))}</option>${REPEATS.map((one) => `<option value="${one}" ${plan.enabled && plan.repeat === one ? "selected" : ""}>${escape(t("scheduleRepeat_" + one))}</option>`).join("")}</select>`, "shown-repeat")}` +
      (!plan.enabled ? "<span></span>" : plan.repeat === "interval" ? field("scheduleEvery", `<input id="shown-every" type="number" min="5" max="10080" value="${plan.every}">`, "shown-every")
        : field("scheduleTime", `<input id="shown-time" type="time" value="${escape(plan.time)}">`, "shown-time")) + `</div>` +
      (plan.enabled && plan.repeat === "monthly" ? field("shownDay", `<input id="shown-day" type="number" min="1" max="31" value="${plan.day || 1}">`, "shown-day") : "") +
      (plan.enabled && plan.repeat === "once" ? field("scheduleDate", `<input id="shown-date" type="date" value="${escape(plan.date || "")}">`, "shown-date") : "") +
      (plan.enabled && plan.repeat === "weekdays" ? `<div class="schedule-days">${[0, 1, 2, 3, 4, 5, 6].map((day) => `<span class="schedule-day"><input type="checkbox" data-shown-weekday="${day}" ${plan.days?.includes(day) ? "checked" : ""} aria-label="${escape(t("scheduleDay_" + day))}">${escape(t("scheduleDay_" + day))}</span>`).join("")}</div>` : "") +
      (plan.enabled ? `<p class="shown-care">${escape(t("shownWhileOpen"))}</p>` : "") +
      (row.runs.length ? `<h4>${escape(t("shownRuns"))}</h4><ul class="shown-runs">${row.runs.slice(0, 10).map((run, at) => `<li class="${escape(run.state)}"><time>${escape(when(run.at))}</time><span dir="auto">${escape([ended(row, run), run.note?.startsWith("shown") ? t(run.note) : run.note].filter(Boolean).join(" "))}${run.files.map((name, file) => ` <button type="button" class="shown-file" data-action="shown-file" data-run="${at}" data-file="${file}" title="${escape(t("shownFileShow"))}" aria-label="${escape(`${name}. ${t("shownFileShow")}`)}">${icon("folder")}${escape(name)}</button>`).join("")}</span></li>`).join("")}</ul>` : "") +
      `<p class="shown-care">${escape(t("shownCare"))}</p>` +
      `<footer class="shown-foot"><button class="btn" data-action="shown-edit">${icon("edit")}${escape(t("shownChange"))}</button><button class="btn" data-action="shown-export">${icon("export")}${escape(t("shownExport"))}</button>` +
      `<button class="btn danger" data-action="shown-remove">${icon("trash")}${escape(t("shownRemove"))}</button></footer>`;
  }

  /* Changed ------------------------------------------------------------------------------------------------------------- */
  const stepOf = (n) => view.draft.steps.find((step) => step.n === Number(n));
  /* The words and the name typed so far go into the draft before it is drawn anew. */
  function gather() {
    if (!view.draft) return;
    if ($("#shown-said")) view.draft.said = $("#shown-said").value;
    if ($("#shown-name")) view.draft.name = $("#shown-name").value;
  }
  const sum = (row) => JSON.stringify([row.said || "", row.name, row.steps.map((step) => [step.off || "", !!step.careful, step.value])]);
  /* An action just recorded is kept nowhere yet; one being changed has something to lose only once it was changed. */
  function draftChanged() {
    gather();
    return !!view.draft && (view.draft.fresh || sum(view.draft) !== view.began);
  }
  async function reword() {
    gather();
    const { fresh, missed, id } = view.draft, { action: told } = await call("words", { row: view.draft });
    if (view.draft?.id !== id) return; // thrown away meanwhile
    view.draft = { ...told, fresh, missed };
    draw();
  }
  /* The model's word on the steps as they were sent. What the person has done since stands: a step they changed, their
     words, and the name, which the model gives only where there is none. */
  function weighed(sent, told) {
    gather();
    const { draft } = view, of = (row, n) => row.steps.find((step) => step.n === n);
    const same = (one, other) => ["off", "careful", "value"].every((key) => JSON.stringify(one?.[key]) === JSON.stringify(other?.[key]));
    view.draft = { ...told, fresh: draft.fresh, missed: draft.missed, said: draft.said, name: draft.name.trim() ? draft.name : told.name,
      steps: told.steps.map((step) => { const now = of(draft, step.n); return same(of(sent, step.n), now) ? { ...step, shown: now.shown } : now; }) };
    if ($("#shown-name")) $("#shown-name").value = view.draft.name;
  }
  async function change(more) {
    const row = chosen();
    const { action: saved } = await call("save", { row: { ...row, ...more } });
    view.data.actions = view.data.actions.map((one) => (one.id === saved.id ? saved : one));
    draw();
  }
  function plan(more) {
    const now = chosen().schedule || { time: "10:00", day: 1, days: [0, 1, 2, 3, 4], every: 60, date: "" };
    return change({ schedule: { ...now, enabled: true, ...more, created: "" } });
  }
  function changed({ target }) {
    if (!isOpen() || view.drawing || !target.closest(".shown-modal")) return;
    if (target.id !== "shown-answer") delete target.dataset.typed;
    const work = () => {
      if (target.dataset.shownKind) {
        const step = stepOf(target.dataset.shownKind), [kind, ...rest] = target.value.split(":"), shown = step.value.kind === "text" ? step.value : step.shown || { kind: "text", text: step.value.text || "" };
        step.shown = shown; // what it was when it was shown, to come back to
        step.value = kind === "text" ? shown : kind === "given" ? { kind, name: t.plain("shownGivenUsual"), text: shown.text } : kind === "date" ? dated(rest, shown) : kind === "secret" ? { kind, id: rest.join(":") } : kind === "line" ? { kind, path: "" }
          : { kind, ...(step.value.secret ? { secret: step.value.secret } : {}) };
        return keepShown(reword);
      }
      if (target.dataset.shownValue) {
        stepOf(target.dataset.n).value[target.dataset.shownValue] = target.value;
        return keepShown(reword);
      }
      if (target.dataset.shownGiven) given()[target.dataset.shownGiven] = target.value;
      else if (target.id === "shown-alone") return change({ alone: target.checked });
      else if (target.id === "shown-folder") return change({ folder: target.value.trim() });
      else if (target.id === "shown-command") return change({ command: target.value }).then(() => { if (target.value.trim() && !chosen().command) throw new Error(t("shownCommandBad")); });
      else if (target.id === "shown-repeat") return target.value ? plan({ repeat: target.value, date: new Date(Date.now() + 864e5).toLocaleDateString("sv") }) : change({ schedule: null });
      else if (target.id === "shown-time") return plan({ time: target.value });
      else if (target.id === "shown-every") return plan({ every: Number(target.value) });
      else if (target.id === "shown-day") {
        const day = Number(target.value);
        if (!Number.isInteger(day) || day < 1 || day > 31) {
          toast(t("shownDayWrong"), true);
          return draw(true); // the day that holds stands in the field again
        }
        return plan({ day });
      }
      else if (target.id === "shown-date") return plan({ date: target.value });
      else if (target.dataset.shownWeekday) return plan({ days: [...document.querySelectorAll("[data-shown-weekday]:checked")].map((box) => Number(box.dataset.shownWeekday)) });
    };
    view.keeping = Promise.resolve().then(work).catch((error) => {
      toast(error.message, true);
      const node = target.id && isTyped(target) && document.getElementById(target.id), value = target.value;
      if (node && !node.dataset.typed) keepTyped(node, value);
      draw(true);
    });
  }
  const dated = ([what, back], was) => ({ kind: "date", what, back: Number(back), like: was.text, was: was.date });
  /* The app says the steps anew and knows nothing of what the page holds beside them. */
  async function keepShown(work) {
    const held = new Map(view.draft.steps.map((step) => [step.n, step.shown]));
    await work();
    for (const step of view.draft?.steps || []) step.shown = held.get(step.n);
  }

  async function handle(name, data) {
    if (!name.startsWith("shown-")) return false;
    const row = chosen(), id = row?.id, chat = state.current?.browser_connected ? state.current.id : "";
    switch (name) {
      case "shown-open": await open(); break;
      case "shown-pick":
        if (draftChanged() && !(await ask({ title: t("shownThrowAsk"), yes: t("shownThrow") }))) break;
        Object.assign(view, { draft: null, id: data.id });
        draw();
        break;
      case "shown-begin": host.closeModal(); host.record(); break;
      case "shown-bring": { const told = await call("bring"); if (told.brought) view.id = told.brought; update(told); break; }
      case "shown-weigh": {
        gather();
        const sent = structuredClone(view.draft);
        view.busy = true;
        draw();
        try {
          const { action: told } = await call("weigh", { row: sent, said: sent.said });
          if (view.draft?.id === sent.id) weighed(sent, told);
        } finally {
          view.busy = false;
          if (isOpen()) draw();
        }
        break;
      }
      case "shown-off": { const step = stepOf(data.n); Object.assign(step, step.off ? { off: "", why: "" } : { off: "hand", why: "" }); await keepShown(reword); break; }
      case "shown-careful": { const step = stepOf(data.n); step.careful = !step.careful; await keepShown(reword); break; }
      case "shown-offer": { const step = stepOf(data.n), was = step.value || { kind: "text", text: "" }; step.value = step.offer.kind === "date" ? { ...step.offer, like: was.text, was: was.date || step.place?.date } : step.offer; step.shown = was; delete step.offer; await keepShown(reword); break; }
      case "shown-save": {
        gather();
        if (!view.draft.name.trim()) {
          toast(t("shownNameFirst"), true);
          $("#shown-name").focus();
          break;
        }
        const { action: saved } = await call("save", { row: view.draft });
        Object.assign(view, { draft: null, id: saved.id });
        update(await call("list"));
        toast(t("shownSaved"));
        break;
      }
      case "shown-drop": view.draft = null; update(view.data); break;
      case "shown-edit": view.draft = structuredClone(row); view.began = sum(row); draw(); break;
      case "shown-run": update(await call("run", { id, chat, data: Object.fromEntries(row.given.map((one) => [one.name, given()[one.name] ?? one.text])) })); break;
      case "shown-stop": update(await call("stop", { id: data.id || id })); break; // from the question's card in a chat: by its own name
      case "shown-repair": update(await call("repair", { id, n: Number(data.n), yes: !!data.yes })); break;
      case "shown-trust": update(await call("trust", { id })); break;
      case "shown-file": await call("reveal", { id, run: Number(data.run), file: Number(data.file) }); break;
      case "shown-export": await call("file", { id }); break;
      case "shown-answer": update(await call("answer", { id, value: data.value })); break;
      case "shown-reply": update(await call("answer", { id, value: $("#shown-answer").value })); break;
      case "shown-point": host.closeModal(); await host.showIn(row.run.chat); break;
      case "shown-folder": { const folder = await rpc("workspace_folder", { title: t("shownFolder") }); if (folder) await change({ folder }); break; }
      case "shown-remove":
        if (await ask({ title: filled("shownRemoveAsk", { name: row.name }), yes: t("shownRemove") })) update(await call("remove", { id }));
        break;
      default: return false;
    }
    return true;
  }
  /* /name in the message field: true when an action was started by it. */
  async function command(text) {
    const name = /^\/(\S+)/.exec(text)?.[1].toLowerCase().normalize("NFC");
    if (!enabled() || !name || !view.data?.actions.some((row) => row.command === name)) return false;
    const started = await call("command", { text, chat: state.current?.browser_connected ? state.current.id : "" });
    if (started) toast(filled("shownStarted", { name: started.name }));
    return !!started;
  }
  const picker = () => (enabled() ? view.data?.actions || [] : []).filter((row) => row.command).map((row) => ["/" + row.command + " ", row.name, "shown"]);
  document.addEventListener("change", changed);
  document.addEventListener("input", typing);
  document.addEventListener("focusout", left);
  const names = () => (enabled() ? view.data?.actions || [] : []).map(({ id, name }) => ({ id, name }));
  return { link, names, stopsWith, load, open, draft, update, handle, command, picker, finished: ({ words, name, state: end }) => toast(`${name}. ${words}`, end !== "done") };
} };
