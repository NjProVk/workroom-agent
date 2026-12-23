/* Settings -> Commands: the user's own slash commands. A command is a name, a text with places for
   what is typed after the name ({{args}}, {{1}}, {{2|default}}, {{project}}, {{file}}, {{date}}), and
   what the app does with the text: send it, put it into the message field, start a new chat with it,
   or have the agent hand it to a subagent. Changes go to the settings draft and are kept with Save. */
window.OwnCommands = (function ownCommands() {
  "use strict";
  const ACTIONS = ["send", "insert", "chat", "subagent"];
  const NAME = /^[a-z0-9][a-z0-9-]{0,39}$/;
  return { create(host) {
    const { state, t, escape, icon, renderSettings } = host;
    const $ = (selector) => document.querySelector(selector);
    // The command open in the editor: a copy, put into the draft with Done; index -1 is a new one.
    let editing = null;

    const list = (values = state.settings) => (Array.isArray(values?.custom_commands) ? values.custom_commands : []);
    /* The user's command that a typed line calls, or null. */
    function find(text) {
      const match = /^\/([a-z0-9][a-z0-9-]{0,39})(?:\s|$)/i.exec(String(text || "").trim());
      return match ? list().find((row) => row.name === match[1].toLowerCase()) || null : null;
    }
    /* Rows for the "/" list in the message field. */
    const picker = () => list().map((row) => ["/" + row.name + " ", row.description || row.text.replace(/\s+/g, " ").slice(0, 90), "own"]);

    function card(row, index) {
      if (editing && editing.index === index) return editor();
      const action = (name, glyph, label) =>
        `<button class="icon-button small" data-action="${name}" data-index="${index}" title="${escape(t(label))}" aria-label="${escape(t(label))}">${icon(glyph)}</button>`;
      return `<div class="prompt-card" data-command="${escape(row.name)}"><span class="prompt-card-icon">${icon("command")}</span>` +
        `<div class="prompt-card-body"><strong>/${escape(row.name)}<em class="prompt-badge">${escape(t("commandAction_" + row.action))}</em></strong>` +
        `<small>${escape(row.description || row.text.slice(0, 140))}</small></div>` +
        `<span class="inline-actions">${action("command-edit", "edit", "promptEdit")}${action("command-delete", "trash", "promptDelete")}</span></div>`;
    }

    function editor() {
      const row = editing;
      const option = (value) => `<option value="${value}" ${value === row.action ? "selected" : ""}>${escape(t("commandAction_" + value))}</option>`;
      return `<div class="prompt-editor" id="command-editor">` +
        `<div class="field-pair"><div class="setting-field"><label for="command-name">${escape(t("commandName"))}</label>` +
        `<input id="command-name" value="${escape(row.name)}" maxlength="40" autocomplete="off" spellcheck="false" placeholder="review"></div>` +
        `<div class="setting-field"><label for="command-action">${escape(t("commandDoes"))}</label><select id="command-action">${ACTIONS.map(option).join("")}</select></div></div>` +
        `<div class="setting-field"><label for="command-description">${escape(t("promptDescription"))}</label><input id="command-description" value="${escape(row.description || "")}" maxlength="300" autocomplete="off"></div>` +
        `<div class="setting-field"><label for="command-text">${escape(t("commandText"))}</label><textarea id="command-text" rows="10" spellcheck="false">${escape(row.text)}</textarea>` +
        `<small data-help>${escape(t("commandTextHelp"))}</small></div>` +
        `<div class="prompt-editor-actions"><span class="prompt-error" id="command-error"></span><button class="btn" data-action="command-cancel">${escape(t("cancel"))}</button><button class="btn primary" data-action="command-done">${escape(t("promptDone"))}</button></div></div>`;
    }

    function page() {
      const rows = list(state.settingsDraft);
      return `<p class="settings-description">${escape(t("commandsDescription"))}</p>` +
        `<div class="prompt-section-head"><div></div>` +
        `<button class="btn" data-action="command-new">${icon("plus")}${escape(t("commandNew"))}</button></div>` +
        (editing && editing.index < 0 ? editor() : "") +
        `<div class="prompt-list">${rows.map(card).join("") || (editing ? "" : `<div class="settings-empty">${escape(t("commandsEmpty"))}</div>`)}</div>`;
    }

    function read() {
      if (!editing || !$("#command-editor")) return;
      editing.name = $("#command-name").value.trim().replace(/^\//, "").toLowerCase();
      editing.action = $("#command-action").value;
      editing.description = $("#command-description").value.trim();
      editing.text = $("#command-text").value.trim();
    }

    /* Puts the open editor into the draft; false when it cannot be kept yet. */
    function apply() {
      if (!editing) return true;
      read();
      const rows = list(state.settingsDraft);
      const taken = rows.some((row, index) => row.name === editing.name && index !== editing.index);
      const problem = !NAME.test(editing.name) ? "commandNameBad" : taken ? "commandNameTaken" : !editing.text ? "commandNeedsText" : "";
      if (problem) {
        const note = $("#command-error");
        if (note) note.textContent = t(problem);
        return false;
      }
      const { index, ...row } = editing;
      state.settingsDraft.custom_commands = index < 0 ? [...rows, row] : rows.map((old, at) => (at === index ? row : old));
      editing = null;
      return true;
    }

    /* Settings Save keeps an editor that is still open; false when something is typed in it and it is not complete. */
    function flush() {
      if (apply()) return true;
      if (editing.name || editing.text) return false;
      editing = null;
      return true;
    }

    function handle(action, data) {
      if (!state.settingsDraft || !action.startsWith("command-") || action === "command-select") return false;
      const rows = list(state.settingsDraft);
      switch (action) {
        case "command-new":
          if (!apply()) return true;
          editing = { index: -1, name: "", description: "", text: "", action: "send" };
          break;
        case "command-edit":
          if (!apply()) return true;
          editing = { index: Number(data.index), ...rows[Number(data.index)] };
          break;
        case "command-cancel":
          editing = null;
          break;
        case "command-done":
          if (!apply()) return true;
          break;
        case "command-delete":
          read();
          state.settingsDraft.custom_commands = rows.filter((_row, index) => index !== Number(data.index));
          if (editing) editing = editing.index === Number(data.index) ? null : { ...editing, index: editing.index > Number(data.index) ? editing.index - 1 : editing.index };
          break;
        default:
          return false;
      }
      renderSettings();
      if (editing) $("#command-name")?.focus();
      return true;
    }

    return { find, picker, page, handle, flush, capture: read, reset: () => { editing = null; } };
  } };
})();
