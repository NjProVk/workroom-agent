/* Tasks (the sidebar; each half is switched on in Settings -> Schedule): the board shows the
   chats by what they are doing now (in the queue, working, waiting for the user, done), and the
   queue is a list of tasks the agent does one after another with a digest of what became of each.
   The window asks the app for both every couple of seconds while it is open, and draws a part anew
   only when that part changed, so a text being typed and a card under the pointer stay as they are. */
window.TasksPage = (function tasksPage() {
  "use strict";
  const MODES = ["", "default", "acceptEdits", "plan", "bypassPermissions"];
  const MODE_LABELS = { default: "askPermission", acceptEdits: "acceptEdits", plan: "lookOnly", bypassPermissions: "bypass" };
  const POLL = 2000;
  const STAYS = 3000; // a card that was answered, with no pointer over it

  return { create(host) {
    const { state, rpc, t, escape, icon, toast, openChat, closeModal, plural, duration, ask, power } = host;
    const $ = (selector) => document.querySelector(selector);
    const view = { tab: "board", queue: null, board: null, form: null, began: "", drawn: {}, timer: 0, drag: "", busy: false, asked: [], answers: new Map(), said: -Infinity };
    const isOpen = () => !!$(".tasks-modal");
    const on = () => ({ queue: !!state.settings.task_queue, board: !!state.settings.task_board });
    const basename = (path) => String(path || "").split(/[\\/]/).filter(Boolean).pop() || "";
    const clock = (seconds) => (seconds ? Way.time(new Date(seconds * 1000).toLocaleTimeString(document.documentElement.lang || "en", { hour: "2-digit", minute: "2-digit" })) : "");
    const toolTitle = (name) => (t("tool_" + name) === "tool_" + name ? name : t("tool_" + name));

    /* The sidebar's link is there while either half is switched on. */
    function link() {
      const button = $("#tasks-link");
      if (button) button.hidden = !on().queue && !on().board;
    }

    async function open(tab = "") {
      const halves = on();
      if (!halves.queue && !halves.board) return;
      view.tab = tab && halves[tab] ? tab : halves[view.tab] ? view.tab : halves.board ? "board" : "queue";
      Object.assign(view, { drawn: {}, form: null, asked: [], answers: new Map() });
      $("#modal-root").innerHTML =
        `<div class="modal-overlay"><section class="modal tasks-modal" role="dialog" aria-modal="true" aria-label="${escape(t("tasks"))}">` +
        `<header class="modal-header tasks-head"><h2>${escape(t("tasks"))}</h2><div class="tasks-tabs" role="tablist" aria-label="${escape(t("tasks"))}" id="tasks-tabs"></div>` +
        `<div class="modal-header-actions"><button class="icon-button" data-action="close-modal" aria-label="${escape(t("close"))}">${icon("close")}</button></div></header>` +
        `<div class="tasks-body" role="tabpanel" id="tasks-body"></div></section></div>`;
      if (window.WindowFrame) WindowFrame.attach($(".tasks-modal"));
      $(".tasks-modal").unsaved = typed;
      frame();
      await refresh();
      clearInterval(view.timer);
      view.timer = setInterval(() => {
        if (!isOpen()) {
          clearInterval(view.timer);
          return;
        }
        refresh();
      }, POLL);
    }

    /* The tabs and the body of the chosen one: its parts are filled by draw(). */
    function frame() {
      const halves = on();
      const tab = (name, glyph, label) => (halves[name]
        ? `<button role="tab" id="tasks-tab-${name}" aria-controls="tasks-body" tabindex="${view.tab === name ? 0 : -1}" class="${view.tab === name ? "active" : ""}" aria-selected="${view.tab === name}" data-action="tasks-tab" data-tab="${name}">${icon(glyph)}${escape(t(label))}</button>` : "");
      $("#tasks-tabs").innerHTML = tab("board", "board", "tasksBoard") + tab("queue", "list", "tasksQueue");
      view.drawn = {};
      $("#tasks-body").setAttribute("aria-labelledby", "tasks-tab-" + view.tab);
      $("#tasks-body").innerHTML = view.tab === "board"
        ? `<div class="board" id="board"></div>`
        : `<div class="queue-grid"><section class="tasks-card" id="queue-card"><header class="tasks-card-head" id="queue-head"></header>` +
          `<div class="queue-rows" id="queue-rows"></div><div id="queue-form"></div><footer class="queue-foot" id="queue-foot"></footer></section>` +
          `<section class="tasks-card" id="digest-card"><header class="tasks-card-head" id="digest-head"></header>` +
          `<div class="digest-counts" id="digest-counts"></div><div class="digest-rows" id="digest-rows"></div><footer class="queue-foot" id="digest-foot"></footer></section></div>`;
    }

    async function refresh() {
      if (view.busy || !isOpen()) return;
      view.busy = true;
      try {
        if (view.tab === "board") view.board = await rpc("board", {});
        else view.queue = await rpc("queue", { action: "state" });
      } catch (error) {
        toast(error.message, true);
      }
      view.busy = false;
      draw();
    }

    /* One part of the window, drawn only when what it shows changed. */
    function part(id, html) {
      const node = document.getElementById(id);
      if (!node || view.drawn[id] === html) return;
      view.drawn[id] = html;
      node.innerHTML = html;
    }

    function draw() {
      if (!isOpen()) return;
      if (view.tab === "board" && view.board) drawBoard();
      if (view.tab === "queue" && view.queue) drawQueue();
    }

    // The queue ---------------------------------------------------------------------------------
    // Without a project a chat works in a folder the app makes for it.
    const where = (project) => (project ? host.folderName(project) : t("temporaryFolder"));
    const meta = (task) => Way.dots(where(task.project), task.model || t("queueSameModel"),
      task.permission_mode ? t(MODE_LABELS[task.permission_mode]) : "");

    function badge(task) {
      if (task.status === "running") return `<span class="queue-badge running">${escape(t("queueRunning"))}${task.steps ? " · " + escape(t("queueStep").replace("{n}", task.steps)) : ""}</span>`;
      if (task.status === "asking") return `<span class="queue-badge asking">${escape(t("queueAsking"))}</span>`;
      return `<span class="queue-badge">${escape(t("queueWaiting"))}</span>`;
    }

    function note(task) {
      const detail = (task.note && task.note.detail) || "";
      if (task.status === "asking") return (task.question && task.question.title) || detail || t("queueAsking");
      if (task.status === "done") return Way.dots(task.files ? plural("filesChanged", task.files) : "", lasted(task)) || t("done");
      const said = task.note ? t(task.note.key) + (detail ? ": " + detail : "") : t(task.status === "stopped" ? "queueStopped" : "queueFailed");
      return Way.dots(said, lasted(task));
    }
    const lasted = (task) => (task.started && task.finished && duration ? duration(Math.max(1, Math.round(task.finished - task.started))) : "");

    function drawQueue() {
      const { tasks, run, options, counts } = view.queue;
      const active = tasks.filter((task) => task.status === "waiting" || task.status === "running");
      const over = tasks.filter((task) => !active.includes(task)).sort((a, b) => (b.finished || b.started || 0) - (a.finished || a.started || 0));
      part("queue-head", `${icon("list")}<strong>${escape(t("tasksQueue"))}</strong><small>${active.length}</small>`);
      part("queue-rows", active.length ? active.map((task) =>
        `<div class="queue-row${task.status === "running" ? " live" : ""}" data-task="${escape(task.id)}" ${task.status === "waiting" ? 'draggable="true"' : ""}>` +
        `<span class="queue-grip" aria-hidden="true">${task.status === "waiting" ? icon("grip") : task.status === "running" ? '<span class="spinner"></span>' : ""}</span>` +
        `<button class="queue-main" ${task.chat_there ? `data-action="tasks-open" data-id="${escape(task.chat)}"` : `data-action="queue-edit" data-id="${escape(task.id)}"`}>` +
        `<strong>${escape(task.title)}</strong><small>${escape(meta(task))}</small></button>${badge(task)}` +
        `<span class="queue-actions">` + (task.status === "waiting"
          ? `<button class="icon-button small" data-action="queue-edit" data-id="${escape(task.id)}" title="${escape(t("promptEdit"))}" aria-label="${escape(t("promptEdit"))}">${icon("edit")}</button>` : "") +
        `<button class="icon-button small" data-action="queue-remove" data-id="${escape(task.id)}" data-name="${escape(task.title)}" title="${escape(t("queueRemove"))}" aria-label="${escape(t("queueRemove"))}">${icon("trash")}</button></span></div>`).join("")
        : `<div class="tasks-empty">${escape(t("queueEmpty"))}</div>`);
      if (!view.form) part("queue-form", `<button class="queue-add" data-action="queue-new">${icon("plus")}<span>${escape(t("queueAdd"))}</span></button>`);
      const waiting = counts.waiting > 0;
      const scheduled = run.state === "scheduled" ? new Date(run.at) : null;
      part("queue-foot",
        (run.state === "running"
          ? `<button class="btn" data-action="queue-stop">${icon("stop")}${escape(t("queueStop"))}</button><span class="queue-state">${escape(t("queueGoing").replace("{time}", clock(run.started)))}</span>`
          : scheduled
            ? `<span class="queue-state">${icon("clock")}${escape(t("queueScheduled").replace("{time}", Way.time(scheduled.toLocaleTimeString(document.documentElement.lang || "en", { hour: "2-digit", minute: "2-digit" }))))}</span>` +
              `<button class="btn" data-action="queue-stop">${escape(t("cancel"))}</button><button class="btn primary" data-action="queue-start" ${waiting ? "" : "disabled"}>${icon("zap")}${escape(t("queueStartNow"))}</button>`
            : `<button class="btn primary" data-action="queue-start" ${waiting ? "" : "disabled"}>${icon("zap")}${escape(t("queueStart"))}</button>` +
              `<label class="queue-at">${icon("clock")}<input type="time" id="queue-time" value="${escape(view.time || "01:00")}" aria-label="${escape(t("queueAt"))}"></label>` +
              `<button class="btn" data-action="queue-schedule" ${waiting ? "" : "disabled"}>${escape(t("queueAt"))}</button>`) +
        `<span class="queue-options"><label><input type="checkbox" id="queue-continue" data-queue-option ${options.continue_on_error ? "checked" : ""}>${escape(t("queueContinue"))}</label>` +
        `<label><input type="checkbox" id="queue-defer" data-queue-option ${options.defer_questions ? "checked" : ""}>${escape(t("queueDefer"))}</label></span>` + power.choice());

      const range = run.started ? clock(run.started) + (run.state === "running" ? " – …" : run.finished ? " – " + clock(run.finished) : "") : "";
      part("digest-head", `${icon("sun")}<strong>${escape(t("queueDigest"))}</strong><small>${escape(range)}</small>`);
      const tile = (label, count, kind) => `<div class="digest-tile ${count ? kind : "none"}"><small>${escape(t(label))}</small><strong>${count}</strong></div>`;
      part("digest-counts", tile("done", counts.done, "ok") + tile("queueAsking", counts.asking, "ask") + tile("queueFailed", counts.failed + counts.stopped, "bad"));
      const glyph = { done: "check", asking: "shield", failed: "alert", stopped: "stop" };
      part("digest-rows", over.length ? over.map((task) =>
        `<div class="digest-row ${task.status}" data-task="${escape(task.id)}"><span class="digest-icon">${icon(glyph[task.status] || "check")}</span>` +
        `<button class="queue-main" ${task.chat_there ? `data-action="tasks-open" data-id="${escape(task.chat)}"` : "disabled"}><strong>${escape(task.title)}</strong><small>${escape(note(task))}</small></button>` +
        (task.status === "asking" && task.chat_there ? `<button class="btn small" data-action="tasks-open" data-id="${escape(task.chat)}">${escape(t("answer"))}</button>`
          : task.status === "failed" || task.status === "stopped" ? `<button class="btn small" data-action="queue-retry" data-id="${escape(task.id)}">${escape(t("queueRetry"))}</button>`
            : task.chat_there ? `<span class="digest-go" aria-hidden="true">${icon("chevron-right")}</span>` : "") + `</div>`).join("")
        : `<div class="tasks-empty">${escape(t("queueDigestEmpty"))}</div>`);
      part("digest-foot", over.some((task) => task.status !== "asking") ? `<button class="btn" data-action="queue-clear">${icon("trash")}${escape(t("queueClear"))}</button>` : "");
    }

    /* The folders a task may work in: every workspace's, the default one, and the tasks' own. */
    function folders() {
      const known = [];
      for (const space of state.settings.workspaces || []) known.push(...(space.folders || []));
      if (state.settings.default_project) known.push(state.settings.default_project);
      for (const task of view.queue?.tasks || []) if (task.folder) known.push(task.folder);
      if (view.form?.folder) known.push(view.form.folder);
      return [...new Set(known)];
    }

    function drawForm() {
      const form = view.form;
      const option = (value, label, chosen) => `<option value="${escape(value)}" ${value === chosen ? "selected" : ""}>${escape(label)}</option>`;
      const models = [...new Set([form.model, state.model, ...(state.models || [])].filter(Boolean))];
      view.drawn["queue-form"] = null;
      $("#queue-form").innerHTML = `<div class="queue-form"><label class="sr-only" for="queue-text">${escape(t("queueText"))}</label>` +
        `<textarea id="queue-text" rows="3" placeholder="${escape(t("queueTextHolder"))}" spellcheck="false">${escape(form.text || "")}</textarea>` +
        `<div class="queue-form-row"><label><span>${escape(t("queueFolder"))}</span><select id="queue-folder">${option("", t("temporaryFolder"), form.folder)}` +
        folders().map((folder) => option(folder, basename(folder) + " — " + folder, form.folder)).join("") + option("…", t("chooseOtherFolder"), form.folder) + `</select></label>` +
        `<label><span>${escape(t("model"))}</span><select id="queue-model">${option("", t("queueSameModel"), form.model)}${models.map((model) => option(model, model, form.model)).join("")}</select></label>` + host.lost(form) +
        `<label><span>${escape(t("permissions"))}</span><select id="queue-mode">${MODES.map((mode) => option(mode, mode ? t(MODE_LABELS[mode]) : t("queueSameMode"), form.permission_mode)).join("")}</select></label></div>` +
        `<div class="queue-form-actions"><span class="prompt-error" id="queue-error"></span><button class="btn" data-action="queue-cancel">${escape(t("cancel"))}</button>` +
        `<button class="btn primary" data-action="queue-save">${escape(t(form.id ? "save" : "add"))}</button></div></div>`;
      for (const select of document.querySelectorAll("#queue-form select")) if (window.InlineSelect) InlineSelect.attach(select);
      $("#queue-text").focus();
    }
    function readForm() {
      if (!view.form || !$("#queue-text")) return;
      Object.assign(view.form, { text: $("#queue-text").value, model: $("#queue-model").value, permission_mode: $("#queue-mode").value });
      if ($("#queue-folder").value !== "…") view.form.folder = $("#queue-folder").value;
    }
    function begin(form) {
      view.form = form;
      drawForm();
      readForm(); // as its fields say it, or a model that is not named would count as another one
      view.began = JSON.stringify(view.form);
    }
    /* What is typed is lost only at the user's word. */
    function typed() {
      readForm();
      return !!view.form?.text.trim() && JSON.stringify(view.form) !== view.began;
    }
    const leave = async () => !typed() || ask({ title: t("settingsUnsavedTitle"), text: t("textUnsavedText"), yes: t("discardChanges") });

    document.addEventListener("change", async (event) => {
      if (!isOpen()) return;
      if (event.target.id === "queue-model" && view.form) { // chosen anew: of the connection in use
        view.form.connection = "now";
        document.querySelector("#queue-form .connection-lost")?.remove();
      }
      if (event.target.id === "queue-folder" && event.target.value === "…") {
        readForm();
        const picked = await rpc("workspace_folder", { title: t("queueFolder") }).catch(() => null);
        if (picked) view.form.folder = picked;
        drawForm();
      } else if (event.target.matches?.("[data-queue-option]")) {
        act({ action: "options", continue_on_error: $("#queue-continue").checked, defer_questions: $("#queue-defer").checked });
      } else if (event.target.id === "queue-time") view.time = event.target.value;
    });
    /* A waiting task dragged over another takes its place. */
    document.addEventListener("dragstart", (event) => {
      const row = event.target.closest?.(".queue-row[draggable]");
      if (!row) return;
      view.drag = row.dataset.task;
      event.dataTransfer.effectAllowed = "move";
      event.dataTransfer.setData("text/plain", view.drag);
      row.classList.add("dragging");
    });
    document.addEventListener("dragover", (event) => {
      const row = view.drag && event.target.closest?.(".queue-row[draggable]");
      if (!row || row.dataset.task === view.drag) return;
      event.preventDefault();
      for (const other of document.querySelectorAll(".queue-row.over")) other.classList.remove("over");
      row.classList.add("over");
    });
    document.addEventListener("drop", (event) => {
      const row = view.drag && event.target.closest?.(".queue-row[draggable]");
      if (!row) return;
      event.preventDefault();
      act({ action: "move", id: view.drag, before: row.dataset.task });
    });
    document.addEventListener("dragend", () => {
      view.drag = "";
      for (const row of document.querySelectorAll(".queue-row.dragging, .queue-row.over")) row.classList.remove("dragging", "over");
    });

    async function act(args) {
      try {
        view.queue = await rpc("queue", args);
        draw();
        return true;
      } catch (error) {
        const target = $("#queue-error");
        if (target && ["add", "edit"].includes(args.action)) target.textContent = error.message;
        else toast(error.message, true);
        return false;
      }
    }

    // The board ---------------------------------------------------------------------------------
    function doing(card) {
      if (card.phase === "tool") return Way.dots(toolTitle(card.tool), card.target);
      return t("boardPhase_" + (card.phase || "starting"));
    }
    /* The cards that wait. None slides under a hand that is over them, or under the focus: the one that was answered stays in
       its place, with what was said, until the hand goes away, and what is new comes last. */
    function waiting(rows) {
      const now = new Map(rows.map((row) => [row.question.id, row]));
      const still = Aim.holds('[data-column="waiting"]', draw) || !!$('[data-column="waiting"] :focus-visible') || performance.now() - view.said < STAYS;
      const known = view.asked.map((row) => now.get(row.question.id) || row);
      const all = [...known, ...rows.filter((row) => !known.some((one) => one.question.id === row.question.id))];
      const open = ({ question }) => now.has(question.id);
      return view.asked = all.filter((row) => still || open(row)).map((row) => ({ ...row, gone: !open(row) || (still && view.answers.has(row.question.id)) }));
    }
    function card(row, column) {
      let body = "";
      if (column === "queue") {
        return `<article class="board-card" data-action="tasks-tab" data-tab="queue"><strong>${escape(row.title)}</strong><small>${escape(meta(row))}</small></article>`;
      }
      if (column === "working") {
        const share = row.todo_total ? Math.round(100 * row.todo_done / row.todo_total) : 0;
        const extra = Way.dots(row.subagents ? `${t("subagents")}: ${row.subagents}` : "", row.todo_total ? Way.ltr(`${row.todo_done} / ${row.todo_total}`) : "");
        body = `<small class="board-doing">${escape(doing(row))}</small>${extra ? `<small>${escape(extra)}</small>` : ""}` +
          `<div class="board-bar${row.todo_total ? "" : " busy"}"><i style="width:${row.todo_total ? share : 35}%"></i></div>`;
      } else if (column === "waiting") {
        const question = row.question;
        body = `<p class="board-ask">${escape(question.title)}</p>${question.detail ? `<code class="board-command">${escape(question.detail)}</code>` : ""}` +
          // A card that does not show the whole of what would run (a long command, an MCP call's
          // arguments) is not approved from here: its chat shows it all. Refusing is always safe.
          `<div class="board-buttons">` + (row.gone
            ? `<span class="btn small board-said">${escape({ y: t("telegramApproved"), n: t("telegramDenied") }[view.answers.get(question.id)] || t("phoneQuestionGone"))}</span>` : question.kind === "approval"
            ? (question.partial
              ? `<button class="btn small primary" data-action="tasks-open" data-id="${escape(row.id)}">${escape(t("boardSeeWhole"))}</button>`
              : `<button class="btn small primary" data-action="board-answer" data-id="${escape(row.id)}" data-question="${escape(question.id)}" data-value="y">${escape(t("approve"))}</button>`) +
              `<button class="btn small" data-action="board-answer" data-id="${escape(row.id)}" data-question="${escape(question.id)}" data-value="n">${escape(t("denyAction"))}</button>`
            : `<button class="btn small primary" data-action="tasks-open" data-id="${escape(row.id)}">${escape(t("answer"))}</button>`) + `</div>`;
      } else {
        const result = row.failed ? ["bad", t("queueFailed")] : row.stopped ? ["bad", t("queueStopped")]
          : row.check === "failed" ? ["bad", t("boardCheckFailed")] : row.check === "passed" ? ["ok", t("boardCheckPassed")] : null;
        body = (row.files ? `<small>${escape(plural("filesChanged", row.files))}</small>` : "") + (result ? `<small class="board-result ${result[0]}">${escape(result[1])}</small>` : "");
      }
      return `<article class="board-card${column === "waiting" ? " ask" : ""}${row.unread ? " unread" : ""}${row.gone ? " gone" : ""}" ${row.gone ? "" : 'data-action="tasks-open" '}data-id="${escape(row.id)}" tabindex="0"${
        // From the keyboard too the next card's button does not come under the hand.
        column === "waiting" ? ` data-then="${escape(`.board-card[data-id="${CSS.escape(row.id)}"]`)}"` : ""}>` +
        `<strong>${escape(row.title || t("untitled"))}</strong><small>${escape(Way.dots(where(row.project), row.branch))}</small>${body}</article>`;
    }
    function drawBoard() {
      const data = { ...view.board, waiting: waiting(view.board.waiting) };
      const columns = [...(data.queue_on ? [["queue", "clock", "boardQueue"]] : []), ["working", "zap", "boardWorking"],
        ["waiting", "shield", "boardWaiting"], ["done", "check", "boardDone"]];
      const html = columns.map(([name, glyph, label]) =>
        `<section class="board-column" data-column="${name}"><header>${icon(glyph)}<strong>${escape(t(label))}</strong><small>${data[name].filter((row) => !row.gone).length}</small></header>` +
        `<div class="board-cards">${data[name].map((row) => card(row, name)).join("") || `<div class="tasks-empty">${escape(t("boardEmpty"))}</div>`}</div>` +
        (name === "queue" ? `<button class="queue-add" data-action="queue-new">${icon("plus")}<span>${escape(t("boardNewTask"))}</span></button>` : "") + `</section>`).join("");
      const board = $("#board");
      if (board) board.style.setProperty("--board-columns", String(columns.length));
      part("board", html);
    }

    async function handle(action, data) {
      if (action === "tasks-open-window") {
        await open(data.tab || "");
        return true;
      }
      if (!isOpen() || !/^(tasks|queue|board)-/.test(action)) return false;
      switch (action) {
        case "tasks-tab":
          readForm();
          view.tab = data.tab;
          frame();
          if (view.tab === "queue" && view.form) drawForm();
          await refresh();
          break;
        case "tasks-open":
          if (!await leave()) break;
          closeModal();
          openChat(data.id);
          break;
        case "queue-new":
          if (view.tab !== "queue") {
            view.tab = "queue";
            frame();
            await refresh();
          }
          if (typed()) drawForm(); // the one begun before is still there
          else begin({ id: "", text: "", folder: state.settings.default_project || "", model: "", permission_mode: "" });
          break;
        case "queue-edit": {
          const task = view.queue.tasks.find((row) => row.id === data.id);
          if (!task || task.status !== "waiting" || !await leave()) break;
          begin({ id: task.id, text: task.text, folder: task.folder, model: task.model, connection: task.connection, permission_mode: task.permission_mode });
          break;
        }
        case "queue-cancel":
          view.form = null;
          draw();
          break;
        case "queue-save": {
          readForm();
          const { id, ...values } = view.form;
          if (!values.text.trim()) {
            $("#queue-error").textContent = t("queueNeedsText");
            break;
          }
          if (await act({ action: id ? "edit" : "add", id, ...values })) {
            view.form = null;
            draw();
          }
          break;
        }
        case "queue-remove":
          if (!await ask({ title: t("queueRemoveConfirm").replace("{name}", data.name || ""), yes: t("queueRemove") })) break;
          await act({ action: "remove", id: data.id });
          break;
        case "queue-retry":
          await act({ action: "retry", id: data.id });
          break;
        case "queue-clear":
          await act({ action: "clear" });
          break;
        case "queue-start":
          await act({ action: "start" });
          break;
        case "queue-schedule":
          await act({ action: "schedule", time: $("#queue-time").value });
          break;
        case "queue-stop":
          await act({ action: "stop" });
          break;
        case "board-answer":
          try {
            await rpc("answer", { id: data.id, question_id: data.question, value: data.value });
            view.answers.set(data.question, data.value);
            view.said = performance.now();
            draw();
          } catch (error) {
            toast(error.message, true);
          }
          await refresh();
          break;
        default:
          return false;
      }
      return true;
    }

    /* The queue changed while the window is open (a task ended, another started). */
    function update(payload) {
      if (!isOpen() || view.tab !== "queue" || !payload) return;
      view.queue = payload;
      draw();
    }
    /* A run of the queue is over: said wherever the user is. */
    function finished(counts) {
      toast(t("queueDoneNote").replace("{done}", counts.done).replace("{asking}", counts.asking).replace("{failed}", counts.failed + counts.stopped));
    }

    return { open, handle, update, finished, link, isOpen, redraw: () => { if (isOpen() && view.tab === "queue" && view.queue) draw(); } };
  } };
})();
