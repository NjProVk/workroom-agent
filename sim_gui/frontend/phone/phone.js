/* The page a phone on the local network opens: the chats, what one of them is doing, an approval
   to answer, a message to write, the changes. It asks the app every couple of seconds and draws
   what came; it keeps nothing itself (the phone's key is a cookie the page cannot read).
   No markup from the app is ever put into the page as HTML: every text goes in as text. */
(function phonePage() {
  "use strict";
  const view = document.getElementById("view");
  const dock = document.getElementById("dock");
  const title = document.getElementById("title");
  const back = document.getElementById("back");
  const note = document.getElementById("note");
  // drafts: what was typed for each chat, and as an answer to each question, until the computer has it.
  // asked: when each question was first seen here.
  const state = { texts: {}, viewOnly: false, language: "en", timer: 0, route: "", drawn: "", drafts: {}, answered: new Set(), asked: new Map() };
  const t = (key, values = {}) => Object.entries(values).reduce((text, [name, value]) => text.replace("{" + name + "}", value), Way.text(state.texts[key] || key));

  /* A file's change, line by line, as in the window. */
  const changeLines = ChangeLines.create({ t });
  const changed = (rows) => add(el("div", "diff"), ...changeLines.read(rows).map(([kind, words]) => el("code", kind, words || " ")));
  /* An element with a class, text and children; attributes whose value is null are left out. */
  function el(tag, className = "", text = "", attributes = {}) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== "" && text != null) node.textContent = String(text);
    for (const [name, value] of Object.entries(attributes)) if (value != null) node.setAttribute(name, value);
    return node;
  }
  const add = (parent, ...children) => { parent.append(...children.filter(Boolean)); return parent; };

  async function api(name, body) {
    const options = body === undefined ? { headers: {} } : { method: "POST", headers: { "Content-Type": "application/json", "X-Workroom": "1" }, body: JSON.stringify(body) };
    let response;
    try {
      response = await fetch("/api/" + name, { ...options, credentials: "same-origin", cache: "no-store" });
    } catch {
      throw new Error(t("phoneOffline"));
    }
    const data = await response.json().catch(() => ({}));
    if (response.status === 401) {
      show("pair");
      throw new Error("");
    }
    if (!response.ok) throw new Error(data.error || String(response.status));
    return data;
  }

  let toastTimer = 0;
  function toast(text, bad = false) {
    if (!text) return;
    const box = document.getElementById("toast");
    box.textContent = text;
    box.className = "toast" + (bad ? " bad" : "");
    box.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { box.hidden = true; }, 3500);
  }

  function ago(seconds) {
    if (!seconds) return "";
    const past = Math.max(0, Date.now() / 1000 - seconds);
    const format = new Intl.RelativeTimeFormat(state.language, { numeric: "auto" });
    if (past < 60) return format.format(0, "minute");
    if (past < 3600) return format.format(-Math.round(past / 60), "minute");
    if (past < 86400) return format.format(-Math.round(past / 3600), "hour");
    return format.format(-Math.round(past / 86400), "day");
  }

  /* One of the page's views, by the address after the #. */
  function show(route) {
    clearInterval(state.timer);
    state.route = route;
    state.drawn = "";
    const [name, id] = route.split("/");
    back.hidden = name === "pair" || name === "chats";
    dock.hidden = true;
    dock.replaceChildren();
    note.textContent = "";
    if (name === "pair") return pair();
    if (location.hash !== "#" + route) history.replaceState(null, "", "#" + route);
    if (name === "chat") return every(() => chat(id), 2000);
    if (name === "changes") return changes(id);
    every(chats, 3000);
  }
  function every(work, pause) {
    const run = () => work().catch((error) => toast(error.message, true));
    run();
    state.timer = setInterval(run, pause);
  }
  back.addEventListener("click", () => {
    const [name, id] = state.route.split("/");
    show(name === "changes" ? "chat/" + id : "chats");
  });
  window.addEventListener("hashchange", () => {
    const route = location.hash.slice(1) || "chats";
    if (route !== state.route && state.route !== "pair") show(route);
  });

  // Pairing -------------------------------------------------------------------------------------
  function pair() {
    title.textContent = "Workroom Agent";
    const field = el("input", "code", "", { inputmode: "numeric", autocomplete: "one-time-code", maxlength: "7", placeholder: "000 000", "aria-label": t("phonePairHelp") });
    const button = el("button", "primary", t("phonePairButton"));
    const error = el("p", "error");
    const form = add(el("form", "pair"), el("p", "", t("phonePairHelp")), field, error, button);
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      button.disabled = true;
      try {
        await api("pair", { code: field.value });
        show("chats");
      } catch (problem) {
        error.textContent = problem.message;
      }
      button.disabled = false;
    });
    view.replaceChildren(form);
    field.focus();
  }

  // The chats -----------------------------------------------------------------------------------
  function line(row) {
    if (row.state === "working") return t("phoneState_working") + (row.steps ? " · " + t("phoneStep", { n: row.steps }) : "");
    if (row.state === "waiting") return t("phoneState_waiting") + (row.question ? ": " + row.question : "");
    return [t("phoneState_" + row.state), ago(row.updated)].filter(Boolean).join(" · ");
  }
  async function chats() {
    const data = await api("chats");
    if (state.route !== "chats") return;
    state.viewOnly = data.view_only;
    title.textContent = t("phoneChats");
    note.textContent = data.view_only ? t("phoneViewOnly") : "";
    const key = JSON.stringify(data.chats.map((row) => [row.id, row.title, line(row)]));
    if (key === state.drawn) return;
    state.drawn = key;
    const list = el("div", "list");
    for (const row of data.chats) {
      const item = add(el("button", "row " + row.state, "", { "data-id": row.id }), el("strong", "", row.title || t("untitled")),
        el("small", "", [row.project, line(row)].filter(Boolean).join(" · ")));
      item.addEventListener("click", () => show("chat/" + row.id));
      list.append(item);
    }
    const leave = el("button", "link", t("phoneForget"));
    leave.addEventListener("click", async () => {
      if (!confirm(t("phoneForgetAsk"))) return;
      await api("forget", {}).catch(() => {});
      show("pair");
    });
    view.replaceChildren(data.chats.length ? list : el("p", "empty", t("phoneNoChats")), leave);
  }

  // One chat ------------------------------------------------------------------------------------
  async function send(id, name, body, done, draft) {
    let sent = false;
    try {
      await api(name, { id, ...body });
      if (done) toast(done);
      sent = true;
      if (draft) {
        delete state.drafts[draft];
        dock.dataset.key = "";  // drawn anew, with an empty field
      }
    } catch (error) {
      toast(error.message, true);
    }
    state.drawn = "";
    await chat(id).catch(() => {});
    return sent;
  }

  function question(id, card) {
    const box = add(el("section", "ask", "", { "data-id": card.id }), el("strong", "", Way.text(card.title)));
    if (card.subagent) box.append(el("small", "", card.subagent));
    for (const [name, value] of card.rows) box.append(add(el("div", "fact"), el("small", "", Way.text(name)), el("code", "", value)));
    // A plan to approve, as the agent wrote it.
    if (card.plan) box.append(el("pre", "plan", card.plan));
    if (card.diff?.length) box.append(changed(card.diff)); // an edit is approved as it will be written, never unseen
    for (const text of card.notes) box.append(el("p", "", Way.text(text)));
    if (state.viewOnly) return box;
    if (card.local_only) return add(box, el("small", "", t("phoneAnswerAtComputer")));
    // Answered here: the card stays until the agent has taken the answer, with nothing more to press.
    if (state.answered.has(card.id)) return add(box, el("small", "", t("phoneSent")));
    const reply = async (value) => {
      for (const node of box.querySelectorAll("button, input")) node.disabled = true;
      state.answered.add(card.id);
      if (!(await send(id, "answer", { question: card.id, value }, "", card.id))) {
        state.answered.delete(card.id);
        state.drawn = "";
        await chat(id).catch(() => {});
      }
    };
    const buttons = el("div", "buttons");
    if (card.kind === "approval") {
      const yes = el("button", "primary", t("approve")), no = el("button", "", t("denyAction"));
      yes.addEventListener("click", () => reply("y"));
      no.addEventListener("click", () => reply("n"));
      buttons.append(yes, no);
    } else {
      for (const option of card.options) {
        const choice = el("button", "", option);
        choice.addEventListener("click", () => reply(option));
        box.append(choice);
      }
      if (card.kind !== "choice") { // else the chat's model server does not answer, and only one of these can be done about it
        const field = el("input", "", "", { placeholder: t("answerPlaceholder"), "aria-label": t("answerPlaceholder") });
        field.value = state.drafts[card.id] || "";
        field.addEventListener("input", () => { state.drafts[card.id] = field.value; });
        const write = el("button", "primary", t("answer"));
        write.addEventListener("click", () => {
          if (field.value.trim()) reply(field.value);
        });
        buttons.append(field, write);
      }
    }
    // What is asked is there to be read: for its first second it takes no answer, from a finger that was on its way elsewhere.
    // Who writes into it has read it.
    if (!state.asked.has(card.id)) state.asked.set(card.id, performance.now());
    const early = state.asked.get(card.id) + Aim.WAIT - performance.now(), all = [...add(box, buttons).querySelectorAll("button")];
    if (early > 0) {
      const read = () => { for (const button of all) button.disabled = false; };
      for (const button of all) button.disabled = true;
      box.addEventListener("input", read);
      setTimeout(read, early);
    }
    return box;
  }

  /* An answer's text with its code blocks set apart (``` fences); all of it goes in as text. */
  function answerText(text) {
    const box = el("div", "text");
    let code = null, lines = [];
    const flush = () => {
      const body = lines.join("\n");
      if (code !== null) box.append(el("pre", "", body));
      else if (body.trim()) box.append(el("p", "", body.trim()));
      lines = [];
    };
    for (const line of String(text).split("\n")) {
      if (/^\s*```/.test(line)) {
        flush();
        code = code === null ? "" : null;
      } else lines.push(line);
    }
    flush();
    return box;
  }

  async function chat(id) {
    const data = await api("chat?id=" + encodeURIComponent(id));
    if (state.route !== "chat/" + id) return;
    state.viewOnly = data.view_only;
    title.textContent = data.title || t("untitled");
    note.textContent = t("phoneState_" + data.state);
    const key = JSON.stringify([data.state, data.steps, data.answer, data.question, data.files, data.error, data.can_revert, data.reverted,
      Boolean(data.question && state.answered.has(data.question.id))]);
    if (key !== state.drawn) {
      state.drawn = key;
      const parts = [];
      if (data.asked) parts.push(add(el("section", "asked"), el("small", "", t("phoneAsked")), el("p", "", data.asked)));
      if (data.steps.length || data.state === "working") {
        const steps = el("section", "steps");
        if (data.more_steps) steps.append(el("small", "", t("phoneMore", { n: data.more_steps })));
        for (const step of data.steps)
          steps.append(add(el("div", "step " + step.state), el("i", "mark"), el("span", "", step.name), el("small", "", step.target)));
        if (data.state === "working") steps.append(add(el("div", "step running"), el("i", "mark"), el("span", "", t("phoneState_working"))));
        parts.push(steps);
      }
      if (data.question) parts.push(question(id, data.question));
      if (data.answer) parts.push(add(el("section", "answer"), data.cut ? el("small", "", t("phoneAnswerCut")) : null, answerText(data.answer)));
      if (data.reverted != null) parts.push(el("p", "notice", t("phoneReverted") + (data.reverted ? ": " + data.reverted : "")));
      if (data.error) parts.push(el("p", "error", data.error));
      if (!parts.length) parts.push(el("p", "empty", t("phoneState_" + data.state)));
      const top = view.scrollTop, bottom = view.scrollHeight - view.clientHeight - view.scrollTop < 60;
      view.replaceChildren(...parts);
      view.scrollTop = bottom ? view.scrollHeight : top;
    }
    drawDock(id, data);
  }

  /* Under a chat: the changes, stopping the turn, and a message to the agent. */
  function drawDock(id, data) {
    const key = [id, data.state, data.files, state.viewOnly].join("|");
    if (dock.dataset.key === key && !dock.hidden) return;
    dock.dataset.key = key;
    dock.hidden = false;
    const row = el("div", "dock-row");
    const files = el("button", "", t("changes") + (data.files ? " · " + data.files : ""), { "data-action": "changes" });
    files.addEventListener("click", () => show("changes/" + id));
    row.append(files);
    if (!state.viewOnly) {
      // Its place stays when there is nothing to stop: "Changes" does not grow under the finger that has just stopped the turn.
      const stop = el("button", "danger", t("phoneStop"), { "data-action": "stop" });
      stop.disabled = !["working", "waiting"].includes(data.state);
      stop.addEventListener("click", () => send(id, "stop", {}));
      row.append(stop);
    }
    dock.replaceChildren(row);
    if (state.viewOnly) return;
    const field = el("textarea", "", "", { rows: "1", placeholder: t("phoneWrite"), "aria-label": t("phoneWrite") });
    field.value = state.drafts[id] || "";
    field.addEventListener("input", () => { state.drafts[id] = field.value; });
    const button = el("button", "primary", t("phoneSend"), { "data-action": "send" });
    button.addEventListener("click", async () => {
      const text = field.value.trim();
      if (!text) return;
      // Nothing more is typed or pressed until it is known whether the message has arrived.
      field.disabled = button.disabled = true;
      await send(id, "send", { text }, t("phoneSent"), id);
      field.disabled = button.disabled = false;
    });
    dock.append(add(el("div", "dock-row write"), field, button));
  }

  // The changes ---------------------------------------------------------------------------------
  async function changes(id) {
    title.textContent = t("changes");
    view.replaceChildren(el("p", "empty", "…"));
    let data, about;
    try {
      [data, about] = await Promise.all([api("changes?id=" + encodeURIComponent(id)), api("chat?id=" + encodeURIComponent(id))]);
    } catch (error) {
      toast(error.message, true);
      return;
    }
    if (state.route !== "changes/" + id) return;
    // Those of the last turn first, under a heading of their own: they are what goes back.
    const own = data.files.filter((file) => file.turn), other = data.files.filter((file) => !file.turn), parts = [];
    title.textContent = t("changes") + (data.count && !own.length ? " · " + data.count : "");
    const shown = (file) => {
      const box = add(el("section", "file"), add(el("div", "file-name"), el("strong", "", file.path), el("small", "", `+${file.added} −${file.removed}`)));
      if (file.binary) box.append(el("small", "", t("phoneBinary")));
      if (file.lines.length) box.append(changed(file.lines));
      if (file.more) box.append(el("small", "", t("phoneMore", { n: file.more })));
      return box;
    };
    if (own.length) parts.push(el("h2", "", t("turnFiles")), ...own.map(shown));
    if (own.length && other.length) parts.push(el("h2", "", t("phoneEarlier")));
    parts.push(...other.map(shown));
    if (data.more) parts.push(el("p", "empty", t("phoneMore", { n: data.more })));
    if (data.error) parts.push(el("p", "error", data.error));
    if (!data.files.length && !data.error) parts.push(el("p", "empty", t("phoneNoChanges")));
    view.replaceChildren(...parts);
    if (state.viewOnly || !about.can_revert) {
      // Nothing (more) to put back: a button left from before would put back an earlier turn.
      dock.hidden = true;
      dock.dataset.key = "";
      dock.replaceChildren();
      return;
    }
    const names = own.slice(0, 2).map((file) => Way.ltr(file.path.split("/").pop())), rest = about.files - names.length;
    const revert = el("button", "danger", t("turnRevert") + (names.length ? ": " + names.join(", ") + (rest > 0 ? " " + Way.ltr("+" + rest) : "") : ""), { "data-action": "revert" });
    revert.addEventListener("click", async () => {
      if (!confirm(t("phoneRevertAsk"))) return;
      try {
        await api("revert", { id, turn: about.answer_id });
        toast(t("phoneReverted"));
        changes(id);
      } catch (error) {
        toast(error.message, true);
      }
    });
    dock.hidden = false;
    dock.dataset.key = "";
    dock.replaceChildren(add(el("div", "dock-row"), revert));
  }

  async function start() {
    let data;
    try {
      data = await (await fetch("/api/state", { credentials: "same-origin", cache: "no-store" })).json();
    } catch {
      // The computer does not answer, and the page has no words yet to say so: a button to try again.
      const again = el("button", "retry", "↻", { "aria-label": "↻" });
      again.addEventListener("click", start);
      view.replaceChildren(again);
      return;
    }
    Object.assign(state, { texts: data.texts || {}, viewOnly: !!data.view_only, language: data.language || "en" });
    document.documentElement.lang = state.language;
    document.documentElement.dir = data.rtl ? "rtl" : "ltr";
    back.setAttribute("aria-label", t("back"));
    show(data.paired ? location.hash.slice(1) || "chats" : "pair");
  }
  start();
})();
