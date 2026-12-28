/* Settings -> About: the command workroom, which opens these chats in the user's own terminal (services/terminal_command.py). */
"use strict";
window.TerminalCommand = (() => {
  return { create({ state, rpc, t, escape, icon, toast }) {
    const place = () => document.querySelector("#terminal-command");
    let now = null; // what the app said last: {on, other, line}

    const said = () => !now ? "" :
      (now.on ? `<div class="connection-result ok">${escape(t("terminalCommandOn"))}</div>` : "") +
      (now.other ? `<div class="connection-result">${escape(t("terminalCommandOther").replace("{path}", () => now.other))}</div>` : "") +
      (now.line ? `<div class="connection-result">${escape(t("terminalCommandLine"))}</div><div class="terminal-command-line"><code dir="ltr">${escape(now.line)}</code>` +
        `<button class="icon-button small" data-action="terminal-command-copy" title="${escape(t("menuCopy"))}" aria-label="${escape(t("menuCopy"))}">${icon("copy")}</button></div>` : "");
    const button = () => !now ? "" :
      `<button class="btn" data-action="terminal-command" data-what="${now.on ? "remove" : "add"}">${icon(now.on ? "close" : "terminal")}${escape(t(now.on ? "terminalCommandRemove" : "terminalCommandAdd"))}</button>`;

    function draw() {
      if (!place()) return;
      const held = place().contains(document.activeElement);
      place().querySelector("[role=status]").innerHTML = said();
      place().querySelector(".terminal-command-button").innerHTML = button();
      if (held) place().querySelector('[data-action="terminal-command"]')?.focus();
    }

    /* The words are there at once, also for the search in Settings; what the terminals know of it is asked for (look). */
    const section = () => !state.settings.has_terminal_command ? "" :
      `<div class="about-detail" id="terminal-command"><strong>${escape(t("terminalCommandTitle"))}</strong><br>` +
      `${escape(t("terminalCommandHelp")).replace("workroom", "<code>workroom</code>")}<div role="status">${said()}</div><div class="terminal-command-button">${button()}</div></div>`;

    async function look(what = "state") {
      if (!state.settings.has_terminal_command) return;
      now = await rpc("terminal_command", { what });
      draw();
    }

    async function handle(action, data) {
      if (action === "terminal-command") await look(data.what);
      else if (action === "terminal-command-copy") {
        await rpc("copy", { text: now.line });
        toast(t("copied"));
      } else return false;
      return true;
    }

    return { section, look, handle };
  } };
})();
