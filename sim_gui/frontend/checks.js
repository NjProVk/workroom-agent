/* The check before the answer (Settings -> Agent, Answers). A project has commands that say whether
   its work is sound; the app runs them when the agent ends a turn there, and sends the agent back
   to fix what failed. Here: the dialog that sets a project's check (opened from the chat's menu and
   from Settings), the list of projects that have one, the line shown while a check runs, and how
   a check's result looks in the answer. The dialog is a sheet over whatever is open, so setting a
   check from Settings leaves the Settings window as it was. */
window.AnswerChecks = (function answerChecks() {
  "use strict";
  const WHEN = ["changed", "always", "manual"];

  /* A check's result at the end of an answer: what ran, how it ended, and what was done about it. */
  function block(row, tools) {
    const { t, escape, icon, duration } = tools;
    const steps = row.steps || [];
    const failed = steps.find((step) => !step.ok);
    const names = steps.map((step) => `<code>${escape(step.command)}</code>`).join(", ");
    const time = row.seconds && duration ? " · " + escape(duration(Math.max(1, Math.round(row.seconds)))) : "";
    if (row.ok) {
      const fixes = row.fix ? " · " + escape(t("checkAfterFixes").replace("{n}", row.fix)) : "";
      return `<div class="check-line ok">${icon("check")}<span>${escape(t("checkPassed"))}: ${names}${time}</span></div>` +
        `<span class="check-badge">${icon("check")}${escape(t("checkBadge").replace("{n}", row.count))}${fixes}</span>`;
    }
    if (row.skipped) return `<div class="check-line">${icon("stop")}<span>${escape(t("checkSkipped"))}: ${names}</span></div>`;
    const after = row.sent ? t("checkSent").replace("{n}", row.fix + 1).replace("{of}", row.fixes)
      : row.fixes ? t("checkGaveUp").replace("{n}", row.fixes) : t("checkNoFixes");
    return `<div class="check-line bad">${icon("close")}<span>${escape(t("checkFailed"))}: <code>${escape(failed ? failed.command : "")}</code>${time}</span></div>` +
      (failed && failed.output ? `<pre class="check-output">${escape(failed.output)}</pre>` : "") +
      `<small class="check-after">${escape(after)}</small>`;
  }

  return { block, create(host) {
    const { state, rpc, t, escape, icon, toast, ask, renderSettings, closePopover } = host;
    const $ = (selector) => document.querySelector(selector);
    let sheet = null; // { folder, check, chat, was }: the project whose check is in the dialog, and what its fields held at first
    const basename = (path) => String(path || "").replace(/[\\/]+$/, "").split(/[\\/]/).pop() || "";

    function close() {
      $("#check-sheet")?.remove();
      sheet = null;
    }
    const fields = () => JSON.stringify([...document.querySelectorAll("#check-sheet :is(textarea, select, input)")].map((node) => (node.type === "checkbox" ? node.checked : node.value)));
    /* What is typed is thrown away only at the user's word. */
    async function leave() {
      if (fields() === sheet.was || await ask({ title: t("settingsUnsavedTitle"), text: t("textUnsavedText"), yes: t("settingsDiscard") })) close();
    }
    /* Escape, or a click that began and ended beside the dialog, closes the dialog and nothing under it. */
    let pressed = null;
    document.addEventListener("pointerdown", (event) => { pressed = event.target; }, true);
    document.addEventListener("click", (event) => {
      if (event.target.id === "check-sheet" && pressed === event.target) leave();
    });
    document.addEventListener("keydown", (event) => {
      if (event.key !== "Escape" || !$("#check-sheet") || $("#check-sheet .settings-confirm")) return; // the question is answered first
      event.preventDefault();
      event.stopPropagation();
      leave();
    }, true);

    /* The rows in the settings and in a draft of them that is open: both follow what was just kept. */
    function kept(rows) {
      state.settings.answer_checks = rows;
      if (state.settingsDraft) state.settingsDraft.answer_checks = rows;
    }

    async function open(folder = "") {
      closePopover(); // the chat's menu it was chosen from
      const chat = !folder && state.current ? state.current.id : "";
      let view;
      try {
        view = await rpc("check", { action: "state", id: chat, folder });
      } catch (error) {
        toast(error.message, true);
        return;
      }
      if (!view.folder) {
        toast(t("checkNeedsProject"), true);
        return;
      }
      sheet = { folder: view.folder, chat, check: view.check || { commands: [], when: "changed", attempts: 3, timeout: 600, enabled: true } };
      draw();
    }

    function draw() {
      const row = sheet.check;
      const option = (value) => `<option value="${value}" ${value === row.when ? "selected" : ""}>${escape(t("checkWhen_" + value))}</option>`;
      const exists = !!(row.id && row.commands.length);
      $("#check-sheet")?.remove();
      document.body.insertAdjacentHTML("beforeend",
        `<div class="modal-overlay sheet-overlay" id="check-sheet" data-backdrop="keep"><section class="modal compact-modal check-modal" role="dialog" aria-modal="true" aria-labelledby="check-title">` +
        `<div class="modal-header"><h2 id="check-title">${escape(t("checkTitle"))}</h2><button class="icon-button" data-action="check-close" aria-label="${escape(t("close"))}">${icon("close")}</button></div>` +
        `<div class="check-form"><p class="settings-description">${icon("folder")} ${escape(sheet.folder)}</p>` +
        `<div class="setting-field"><label for="check-commands">${escape(t("checkCommands"))}</label>` +
        `<textarea id="check-commands" rows="4" spellcheck="false" placeholder="ruff check .&#10;pytest -q">${escape((row.commands || []).join("\n"))}</textarea>` +
        `<small data-help>${escape(t("checkCommandsHelp"))}</small></div>` +
        `<div class="field-pair"><div class="setting-field"><label for="check-when">${escape(t("checkWhen"))}</label><select id="check-when">${WHEN.map(option).join("")}</select></div>` +
        `<div class="setting-field"><label for="check-attempts">${escape(t("checkAttempts"))}</label><input id="check-attempts" type="number" min="0" max="10" value="${Number(row.attempts)}"></div></div>` +
        `<div class="setting-field"><label for="check-timeout">${escape(t("checkTimeout"))}</label><input id="check-timeout" type="number" min="10" max="7200" value="${Number(row.timeout)}"></div>` +
        `<div class="setting-toggle"><span><strong>${escape(t("checkEnabled"))}</strong></span><input class="switch" type="checkbox" id="check-enabled" ${row.enabled !== false ? "checked" : ""} aria-label="${escape(t("checkEnabled"))}"></div>` +
        `<p class="check-warning">${icon("shield")}<span>${escape(t("checkWarning"))}</span></p></div>` +
        `<div class="check-actions"><span class="prompt-error" id="check-error"></span>` +
        (exists ? `<button class="btn danger" data-action="check-remove">${escape(t("checkRemove"))}</button>` : "") +
        (exists && sheet.chat ? `<button class="btn" data-action="check-run">${icon("zap")}${escape(t("checkRunNow"))}</button>` : "") +
        `<button class="btn" data-action="check-close">${escape(t("cancel"))}</button><button class="btn primary" data-action="check-save">${escape(t("save"))}</button></div></section></div>`);
      if (window.InlineSelect) InlineSelect.attach($("#check-when"));
      sheet.was = fields();
      $("#check-commands").focus();
    }

    async function save(commands) {
      const values = { action: "save", folder: sheet.folder, id: sheet.check.id || "", commands,
        when: $("#check-when").value, attempts: Number($("#check-attempts").value), timeout: Number($("#check-timeout").value),
        enabled: $("#check-enabled").checked };
      const result = await rpc("check", values);
      kept(result.checks);
      return result;
    }

    /* Settings -> Agent: the projects that have a check, each opened in the dialog. */
    function list(rows) {
      const cards = (rows || []).map((row) =>
        `<div class="prompt-card"><span class="prompt-card-icon">${icon("shield")}</span><div class="prompt-card-body"><strong>${escape(basename(row.folder))}` +
        `<em class="prompt-badge${row.enabled !== false ? " on" : ""}">${escape(t(row.enabled !== false ? "checkWhen_" + row.when : "checkDisabled"))}</em></strong>` +
        `<small title="${escape(row.folder)}">${escape(row.commands.join("  ·  "))}</small></div><span class="inline-actions">` +
        `<button class="icon-button small" data-action="check-edit" data-folder="${escape(row.folder)}" title="${escape(t("promptEdit"))}" aria-label="${escape(t("promptEdit"))}">${icon("edit")}</button></span></div>`).join("");
      return `<div class="prompt-list" data-check-list>${cards || `<div class="settings-empty">${escape(t("checkNone"))}</div>`}</div>` +
        `<div class="check-add"><button class="btn" data-action="check-add">${icon("plus")}${escape(t("checkAdd"))}</button></div>`;
    }

    /* The line under the chat while its check runs. */
    function running() {
      const check = state.current?.check;
      if (!check || check.status !== "running" || state.current.status !== "idle") return "";
      return `<span class="spinner"></span><span>${escape(t("checkRunning"))} · ${escape(Way.apart((check.commands || []).join(", ")))}` +
        (check.fix ? ` · ${escape(t("checkAfterFixes").replace("{n}", check.fix))}` : "") +
        `</span><button data-action="check-skip">${escape(t("checkSkip"))}</button>`;
    }

    async function handle(action, data) {
      if (!action.startsWith("check-")) return false;
      try {
        switch (action) {
          case "check-open":
            await open();
            break;
          case "check-edit":
            await open(data.folder);
            break;
          case "check-add": {
            const folder = await rpc("workspace_folder", { title: t("checkTitle") });
            if (folder) await open(folder);
            break;
          }
          case "check-close":
            await leave();
            break;
          case "check-save":
          case "check-run": {
            const commands = $("#check-commands").value.split("\n").map((line) => line.trim()).filter(Boolean);
            if (!commands.length) {
              $("#check-error").textContent = t("checkNeedsCommands");
              return true;
            }
            const chat = sheet.chat;
            await save(commands);
            close();
            if (action === "check-run") await rpc("check", { action: "run", id: chat });
            else toast(t("checkSaved"));
            break;
          }
          case "check-remove":
            await save([]);
            close();
            toast(t("checkRemoved"));
            break;
          case "check-skip":
            if (state.current) await rpc("check", { action: "skip", id: state.current.id });
            return true;
          default:
            return false;
        }
      } catch (error) {
        const target = $("#check-error");
        if (target) target.textContent = error.message;
        else toast(error.message, true);
        return true;
      }
      if (state.settingsDraft && state.settingsTab === "agent") renderSettings();
      return true;
    }

    return { handle, list, running, open, isOpen: () => !!$("#check-sheet") };
  } };
})();
