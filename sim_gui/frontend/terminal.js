/* The chat's console (Settings -> Console): a tab beside Code with the chat's own shell
   (PowerShell on Windows). The user types commands at the bottom; the agent runs commands there
   too (terminal_run), each marked as its own. While a command runs, a line typed goes to that
   command as its input. The agent hears what the user ran with the next message.
   A new chat has its console before its first message too ("new:<folder>"): the first message
   makes the chat, the console becomes its own, and what was run there goes with that message. */
window.TerminalPage = (function terminalPage() {
  "use strict";
  return { create(host) {
    const { state, rpc, t, escape, icon, toast } = host;
    const consoles = new Map(); // chat id -> {cwd, family, running, alive, entries, history, cursor, draft}
    const renamed = new Map(); // a new chat's console key -> the chat it became, for what was on its way under the old name
    const OUTPUT_SHOWN = 200000;
    let mounted = null;
    const key = () => host.key();

    function of(chat) {
      if (!consoles.has(chat))
        consoles.set(chat, { cwd: "", family: "", running: null, alive: false, entries: [], loaded: false,
                             history: [], cursor: -1, draft: "" });
      return consoles.get(chat);
    }
    const prompt = (view, folder) => (view.family === "bash" ? `${folder || ""} $` : `PS ${folder || ""}>`);

    async function load(chat) {
      renamed.delete(chat); // the next new chat in the same folder: this console is another one of that name
      const view = of(chat);
      const data = await rpc("terminal_open", { id: chat });
      Object.assign(view, { cwd: data.cwd, family: data.family, running: data.running, alive: data.alive,
                            entries: data.entries || [], loaded: true });
      return view;
    }

    /* The tab's page: mounted once per chat, then changed piece by piece as output arrives. */
    async function mount(container) {
      const chat = key();
      if (!chat) return;
      if (state.settings.terminal_enabled === false) {
        container.innerHTML = `<div class="term-off">${icon("terminal")}<p>${escape(t("terminalOff"))}</p></div>`;
        mounted = null;
        return;
      }
      if (mounted?.chat === chat && mounted.node === container && container.querySelector(".term")) {
        renderHead();
        return;
      }
      mounted = { chat, node: container };
      container.innerHTML =
        `<section class="term" data-chat="${escape(chat)}">` +
        `<header class="term-head"><span class="term-title">${icon("terminal")}<b>${escape(t("terminalTitle"))}</b><span class="term-shell"></span></span>` +
        `<span class="term-cwd" title="${escape(t("terminalFolder"))}"></span><span class="term-actions">` +
        `<button class="btn term-stop" data-action="terminal-stop" hidden>${icon("stop")}${escape(t("terminalStop"))}</button>` +
        `<button class="icon-button" data-action="terminal-clear" title="${escape(t("terminalClear"))}" aria-label="${escape(t("terminalClear"))}">${icon("trash")}</button>` +
        `</span></header>` +
        `<div class="term-out" tabindex="0" role="log" aria-live="off"></div>` +
        `<form class="term-input"><label class="term-prompt" for="term-line"></label>` +
        `<textarea id="term-line" rows="1" spellcheck="false" autocomplete="off"></textarea>` +
        `<button class="icon-button term-send" type="submit" title="Enter" aria-label="${escape(t("terminalRun"))}">${icon("arrow-up")}</button></form>` +
        `<p class="term-hint">${escape(t(state.settings.terminal_share === false ? "terminalHintPrivate" : "terminalHint"))}</p></section>`;
      const form = container.querySelector(".term-input"), line = container.querySelector("#term-line");
      form.addEventListener("submit", (event) => {
        event.preventDefault();
        submit();
      });
      line.addEventListener("keydown", keys);
      line.addEventListener("input", () => grow(line));
      let view = of(chat);
      try {
        if (!view.loaded) view = await load(chat);
      } catch (error) {
        toast(error.message, true);
      }
      if (mounted?.chat !== chat) return;
      renderAll();
      line.value = view.draft || "";
      grow(line);
      line.focus();
    }
    function grow(line) {
      line.style.height = "auto";
      line.style.height = Math.min(180, line.scrollHeight) + "px";
    }
    const box = () => mounted?.node?.querySelector(".term");

    function entryNode(view, entry) {
      const node = document.createElement("div");
      node.className = "term-entry" + (entry.source === "agent" ? " agent" : "");
      node.dataset.id = entry.id;
      node.innerHTML =
        `<div class="term-cmd"><span class="term-prompt">${escape(prompt(view, entry.cwd))}</span><span class="term-command">${escape(entry.command)}</span>` +
        (entry.source === "agent" ? `<span class="term-who">${icon("spark")}${escape(t("terminalAgent"))}</span>` : "") + `</div>` +
        `<pre class="term-text"></pre><div class="term-exit"></div>`;
      node.querySelector(".term-text").textContent = (entry.output || "").slice(-OUTPUT_SHOWN);
      finishNode(node, entry);
      return node;
    }
    function finishNode(node, entry) {
      const exit = node.querySelector(".term-exit");
      node.classList.toggle("running", !entry.ended);
      node.classList.toggle("failed", !!entry.ended && entry.exit !== 0);
      exit.innerHTML = !entry.ended ? `<span class="spinner"></span>${escape(t("terminalRunning"))}`
        : entry.exit === null || entry.exit === undefined ? escape(t("terminalStopped"))
        : entry.exit === 0 ? "" : escape(t("terminalExit").replace("{code}", entry.exit));
    }
    function renderAll() {
      const section = box();
      if (!section) return;
      const view = of(mounted.chat), out = section.querySelector(".term-out");
      out.replaceChildren(...view.entries.map((entry) => entryNode(view, entry)));
      if (!view.entries.length) out.innerHTML = `<div class="term-empty">${escape(t("terminalEmpty"))}</div>`;
      renderHead();
      out.scrollTop = out.scrollHeight;
    }
    function renderHead() {
      const section = box();
      if (!section) return;
      const view = of(mounted.chat);
      section.querySelector(".term-shell").textContent = view.family === "bash" ? "bash" : "PowerShell";
      section.querySelector(".term-cwd").textContent = host.isTemporary(view.cwd) ? t("temporaryFolder") : view.cwd || "";
      section.querySelector(".term-stop").hidden = !view.running;
      section.querySelector(".term-prompt[for]").textContent = view.running ? "›" : prompt(view, view.cwd);
      section.querySelector("#term-line").placeholder = t(view.running ? "terminalInputPlaceholder" : "terminalPlaceholder");
    }
    const sticks = (out) => out.scrollHeight - out.scrollTop - out.clientHeight < 60;

    /* Events from the app: queued, start, output, end, reset, cleared, exited; "agent" opens the tab;
       "adopted": a new chat's console is now the chat's (output still on its way keeps the old name). */
    function receive(event) {
      if (event.kind === "adopted") {
        adopt(event.from, event.chat);
        return;
      }
      const chat = renamed.get(event.chat) || event.chat;
      if (!chat) return;
      if (event.kind === "agent") {
        if (chat === key() && state.settings.terminal_enabled !== false) host.showTab();
        return;
      }
      const view = of(chat);
      if (!view.loaded && event.kind !== "queued") return;
      const find = (id) => view.entries.find((entry) => entry.id === id);
      const shown = mounted?.chat === chat && box();
      const out = shown ? box().querySelector(".term-out") : null;
      const stick = out ? sticks(out) : false;
      if (event.kind === "queued") {
        view.entries.push(event.entry);
        if (view.entries.length > 300) view.entries.splice(0, view.entries.length - 300);
        if (out) {
          out.querySelector(".term-empty")?.remove();
          out.append(entryNode(view, event.entry));
        }
      } else if (event.kind === "start") {
        view.running = event.id;
        const entry = find(event.id);
        if (entry) {
          entry.started = Date.now() / 1000;
          entry.cwd = event.cwd || entry.cwd;
        }
      } else if (event.kind === "output") {
        const entry = find(event.id);
        if (entry) entry.output = ((entry.output || "") + event.text).slice(-OUTPUT_SHOWN);
        const pre = out?.querySelector(`.term-entry[data-id="${CSS.escape(event.id)}"] .term-text`);
        if (pre) {
          if (event.input) {
            const typed = document.createElement("span");
            typed.className = "term-typed";
            typed.textContent = event.text;
            pre.append(typed);
          } else pre.append(document.createTextNode(event.text));
          if (pre.textContent.length > OUTPUT_SHOWN * 1.2) pre.textContent = pre.textContent.slice(-OUTPUT_SHOWN);
        }
      } else if (event.kind === "end") {
        const entry = find(event.id);
        if (entry) Object.assign(entry, { exit: event.exit, ended: Date.now() / 1000, cwd_after: event.cwd });
        if (view.running === event.id) view.running = null;
        view.cwd = event.cwd || view.cwd;
        const node = out?.querySelector(`.term-entry[data-id="${CSS.escape(event.id)}"]`);
        if (node && entry) finishNode(node, entry);
      } else if (event.kind === "cleared") {
        view.entries = view.entries.filter((entry) => !entry.ended);
        if (shown) renderAll();
      } else if (event.kind === "reset" || event.kind === "exited") {
        view.running = null;
      }
      if (shown) renderHead();
      if (out && stick) out.scrollTop = out.scrollHeight;
    }

    async function submit() {
      const chat = mounted?.chat, line = box()?.querySelector("#term-line");
      if (!chat || !line) return;
      const view = of(chat), text = line.value;
      if (!text.trim() && !view.running) return;
      line.value = view.draft = "";
      grow(line);
      if (!view.running && text.trim()) {
        view.history = [...view.history.filter((row) => row !== text), text].slice(-200);
        view.cursor = -1;
      }
      try {
        await rpc("terminal_run", { id: chat, command: text, input: !!view.running });
      } catch (error) {
        toast(error.message, true);
      }
    }
    function keys(event) {
      const line = event.target, view = of(mounted?.chat);
      if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
        event.preventDefault();
        submit();
        return;
      }
      // Ctrl+C with nothing selected stops the command, as in a console window.
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "c" && view.running &&
          line.selectionStart === line.selectionEnd && !String(getSelection())) {
        event.preventDefault();
        stop();
        return;
      }
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "l") {
        event.preventDefault();
        clear();
        return;
      }
      // Up and down on the first or last line go through the commands run before.
      const first = !line.value.slice(0, line.selectionStart).includes("\n");
      const last = !line.value.slice(line.selectionEnd).includes("\n");
      if (event.key === "ArrowUp" && first && view.history.length && !view.running) {
        event.preventDefault();
        if (view.cursor < 0) view.draft = line.value;
        view.cursor = view.cursor < 0 ? view.history.length - 1 : Math.max(0, view.cursor - 1);
        line.value = view.history[view.cursor];
        grow(line);
      } else if (event.key === "ArrowDown" && last && view.cursor >= 0) {
        event.preventDefault();
        view.cursor += 1;
        if (view.cursor >= view.history.length) {
          view.cursor = -1;
          line.value = view.draft || "";
        } else line.value = view.history[view.cursor];
        grow(line);
      }
    }
    async function stop() {
      if (!mounted?.chat) return;
      await rpc("terminal_stop", { id: mounted.chat }).catch((error) => toast(error.message, true));
    }
    async function clear() {
      if (!mounted?.chat) return;
      await rpc("terminal_clear", { id: mounted.chat }).catch((error) => toast(error.message, true));
    }

    async function handle(action) {
      if (action === "terminal-stop") await stop();
      else if (action === "terminal-clear") await clear();
      else return false;
      return true;
    }
    /* The console of a new chat, carried over to the chat its first message made: the same
       entries, history and typed line; the open page stays as it is. And back again, when that
       message is taken back and its chat goes with it. */
    function adopt(from, chat) {
      if (!from || !chat || from === chat) return;
      renamed.delete(chat);
      renamed.set(from, chat);
      if (consoles.has(from)) {
        consoles.set(chat, consoles.get(from));
        consoles.delete(from);
      }
      if (mounted?.chat === from) {
        mounted.chat = chat;
        box()?.setAttribute("data-chat", chat);
      }
    }
    function unmount() {
      const line = box()?.querySelector("#term-line");
      if (line && mounted) of(mounted.chat).draft = line.value;
    }
    return { mount, unmount, receive, handle, adopt };
  } };
})();
