/* A library of prompts. System prompts ride on every message of the chat until switched off;
   task prompts fill the composer. The built-in ones come with the interface language; the
   user's own prompts and edits of the built-in ones are kept in settings. */
window.PromptLibrary = (function promptLibrary() {
  "use strict";
  const ICONS = ["quote", "shield", "key", "bug", "zap", "book", "code", "diff", "flask", "activity", "layers",
    "refresh", "eye", "cpu", "chat", "spark", "terminal", "globe", "plan", "agents", "lock", "files"];
  return { create(host) {
    const { state, rpc, t, escape, icon, toast, popover, closePopover, setPrompt, saveDraft, renderComposer,
      renderSettings, settingsModal, chatMode, chooseMode, field } = host;
    const $ = (selector) => document.querySelector(selector);
    // The prompt open in the settings editor: a copy, applied to the draft with Done.
    let editing = null;

    const builtins = () => {
      const list = t("builtinPrompts");
      return Array.isArray(list) ? list : [];
    };
    function library(values = state.settings) {
      const own = values.custom_prompts || [];
      const hidden = new Set(values.hidden_prompts || []);
      const edits = new Map(own.map((row) => [row.id, row]));
      const shipped = new Set(builtins().map((row) => row.id));
      return [
        ...builtins().filter((row) => !hidden.has(row.id)).map((row) => edits.has(row.id)
          ? { ...row, ...edits.get(row.id), builtin: true, edited: true }
          : { ...row, builtin: true }),
        ...own.filter((row) => !shipped.has(row.id)),
      ];
    }
    const find = (id, values) => library(values).find((row) => row.id === id) || null;
    const active = () => {
      const row = find(chatMode().active_system_prompt || "");  // the open chat's own, or Settings'
      return row?.kind === "system" ? row : null;
    };
    const home = () => library().filter((row) => row.kind === "task" && row.home).slice(0, 6);

    /* A task prompt goes into the composer; the caret lands on its first blank ("…: "). */
    function insert(row) {
      const prompt = $("#prompt");
      const before = prompt.value.replace(/\s+$/, "");
      const start = before ? before.length + 2 : 0;
      setPrompt(before ? before + "\n\n" + row.text : row.text);
      const blank = prompt.value.slice(start).search(/: (?=\n|\)|$)/);
      const caret = blank >= 0 ? start + blank + 2 : prompt.value.length;
      prompt.setSelectionRange(caret, caret);
      saveDraft();
    }

    /* The list of prompts, opened from the composer's Mode menu: back to it at the top. */
    function menu(anchor, back = false) {
      const rows = library();
      const current = active()?.id || "";
      const item = (row, action, selected = false) =>
        `<button class="menu-item ${selected ? "selected" : ""}" data-action="${action}" data-id="${escape(row.id)}">${icon(row.icon || "quote")}<span>${escape(row.name)}${row.description ? `<small>${escape(row.description)}</small>` : ""}</span>${selected ? icon("check") : ""}</button>`;
      popover(anchor, `<div class="prompt-menu">` +
        (back ? `<button class="menu-item menu-back" data-action="mode-menu">${icon("arrow-left")}<span>${escape(t("back"))}</span></button>` : "") +
        `<div class="menu-label">${escape(t("systemPrompt"))}</div>` +
        `<button class="menu-item ${current ? "" : "selected"}" data-action="prompt-role" data-id="">${icon("close")}<span>${escape(t("noSystemPrompt"))}<small>${escape(t("noSystemPromptHelp"))}</small></span>${current ? "" : icon("check")}</button>` +
        rows.filter((row) => row.kind === "system").map((row) => item(row, "prompt-role", row.id === current)).join("") +
        `<div class="menu-label">${escape(t("taskPrompts"))}</div>` +
        rows.filter((row) => row.kind === "task").map((row) => item(row, "prompt-insert")).join("") +
        `<div class="menu-separator"></div><button class="menu-item" data-action="prompt-manage">${icon("settings")}<span>${escape(t("managePrompts"))}</span></button></div>`);
    }

    async function choose(id) {
      closePopover();
      await chooseMode({ active_system_prompt: id });
      renderComposer();
      toast(id ? `${t("systemPrompt")}: ${active()?.name || id}` : t("systemPromptOff"));
    }

    /* Settings page. Changes go to the settings draft and are kept with Save. */
    function card(row, draft) {
      if (editing?.id === row.id) return editor();
      const badges = (row.builtin ? `<em class="prompt-badge">${escape(t(row.edited ? "promptEdited" : "promptBuiltin"))}</em>` : "") +
        (row.kind === "system" && draft.active_system_prompt === row.id ? `<em class="prompt-badge on">${escape(t("promptActive"))}</em>` : "");
      const action = (name, ic, label, extra = "") =>
        `<button class="icon-button small ${extra}" data-action="${name}" data-id="${escape(row.id)}" title="${escape(t(label))}" aria-label="${escape(t(label))}">${icon(ic)}</button>`;
      return `<div class="prompt-card"><span class="prompt-card-icon">${icon(row.icon || "quote")}</span>` +
        `<div class="prompt-card-body"><strong>${escape(row.name)}${badges}</strong><small>${escape(row.description || row.text.slice(0, 140))}</small></div>` +
        `<span class="inline-actions">` +
        (row.edited ? action("prompt-reset", "refresh", "promptReset") : "") + // comes with the first change: the others stay where they are
        (row.kind === "task" ? action("prompt-home", "pin", row.home ? "promptHomeOff" : "promptHomeOn", row.home ? "on" : "") : "") +
        action("prompt-edit", "edit", "promptEdit") +
        action("prompt-delete", row.builtin ? "eye-off" : "trash", row.builtin ? "promptHide" : "promptDelete") +
        `</span></div>`;
    }

    function editor() {
      const row = editing;
      return `<div class="prompt-editor" id="prompt-editor">` +
        `<div class="field-pair"><div class="setting-field"><label for="prompt-name">${escape(t("promptName"))}</label><input id="prompt-name" value="${escape(row.name)}" maxlength="120" autocomplete="off"></div>` +
        `<div class="setting-field"><label for="prompt-description">${escape(t("promptDescription"))}</label><input id="prompt-description" value="${escape(row.description || "")}" maxlength="300" autocomplete="off"></div></div>` +
        `<div class="setting-field"><label for="prompt-text">${escape(t(row.kind === "system" ? "promptTextSystem" : "promptTextTask"))}</label><textarea id="prompt-text" rows="12" spellcheck="false">${escape(row.text)}</textarea></div>` +
        `<div class="setting-field prompt-look"><span class="field-label">${escape(t("promptIcon"))}</span><div class="prompt-icons" role="radiogroup" aria-label="${escape(t("promptIcon"))}">${ICONS.map((name) =>
          `<button class="icon-button small ${row.icon === name ? "on" : ""}" data-action="prompt-icon" data-icon="${name}" role="radio" aria-checked="${row.icon === name}" aria-label="${escape(t("promptIcon"))} ${ICONS.indexOf(name) + 1}">${icon(name)}</button>`).join("")}</div></div>` +
        (row.kind === "task" ? `<div class="setting-toggle"><span><strong>${escape(t("promptHome"))}</strong><small>${escape(t("promptHomeHelp"))}</small></span><input class="switch" type="checkbox" id="prompt-home" ${row.home ? "checked" : ""} aria-label="${escape(t("promptHome"))}"></div>` : "") +
        `<div class="prompt-editor-actions"><span class="prompt-error" id="prompt-error"></span><button class="btn" data-action="prompt-cancel">${escape(t("cancel"))}</button><button class="btn primary" data-action="prompt-done">${escape(t("promptDone"))}</button></div></div>`;
    }

    function page() {
      const draft = state.settingsDraft;
      const rows = library(draft);
      const section = (kind) => {
        const fresh = editing?.isNew && editing.kind === kind ? editor() : "";
        return `<div class="prompt-section-head"><div><h4>${escape(t(kind === "system" ? "systemPrompts" : "taskPrompts"))}</h4>` +
          `<small>${escape(t(kind === "system" ? "systemPromptsHelp" : "taskPromptsHelp"))}</small></div>` +
          `<button class="btn" data-action="prompt-new" data-kind="${kind}">${icon("plus")}${escape(t("promptNew"))}</button></div>` +
          // The one a new chat starts with; the composer's Mode menu changes it for one chat.
          (kind === "system" ? field("active_system_prompt", "promptDefault", "promptDefaultHelp",
            [["", t("noSystemPrompt")], ...rows.filter((row) => row.kind === "system").map((row) => [row.id, row.name])]) : "") +
          fresh + `<div class="prompt-list">${rows.filter((row) => row.kind === kind).map((row) => card(row, draft)).join("")}</div>`;
      };
      const changed = (draft.hidden_prompts || []).length || (draft.custom_prompts || []).some((row) => builtins().some((item) => item.id === row.id));
      return `<p class="settings-description">${escape(t("promptsDescription"))}</p>` + section("system") + section("task") +
        (changed ? `<button class="btn" data-action="prompt-restore">${icon("refresh")}${escape(t("promptRestore"))}</button>` : "");
    }

    function readEditor() {
      if (!editing || !$("#prompt-editor")) return;
      editing.name = $("#prompt-name").value.trim();
      editing.description = $("#prompt-description").value.trim();
      editing.text = $("#prompt-text").value.trim();
      if ($("#prompt-home")) editing.home = $("#prompt-home").checked;
    }

    /* Puts the open editor into the draft; false when it cannot be kept yet. */
    function apply() {
      if (!editing) return true;
      readEditor();
      if (!editing.name || !editing.text) {
        const note = $("#prompt-error");
        if (note) note.textContent = t("promptNeedsText");
        return false;
      }
      const draft = state.settingsDraft;
      const { builtin, edited, isNew, ...row } = editing;
      const original = builtins().find((item) => item.id === row.id);
      const own = (draft.custom_prompts || []).filter((item) => item.id !== row.id);
      // A built-in prompt saved unchanged needs no copy.
      const same = original && ["name", "description", "text", "icon"].every((key) => (original[key] || "") === (row[key] || "")) && !!original.home === !!row.home;
      draft.custom_prompts = same ? own : [...own, row];
      editing = null;
      return true;
    }

    /* Settings Save keeps an editor that is still open; false when something is typed in it and it is not complete. */
    function flush() {
      if (apply()) return true;
      if (!editing.isNew || typed()) return false;
      editing = null;
      return true;
    }
    const typed = () => !!(editing.name || editing.text || editing.description);
    /* Whether closing Settings would lose what is in the open editor. */
    function unsaved() {
      if (!editing) return false;
      const row = editing.isNew ? null : find(editing.id, state.settingsDraft);
      return row ? ["name", "description", "text", "icon"].some((key) => (editing[key] || "") !== (row[key] || "").trim()) || !!editing.home !== !!row.home : typed();
    }

    function upsert(row, changes) {
      const draft = state.settingsDraft;
      const { builtin, edited, isNew, ...plain } = row;
      draft.custom_prompts = [...(draft.custom_prompts || []).filter((item) => item.id !== row.id), { ...plain, ...changes }];
    }

    async function handle(action, data) {
      switch (action) {
        case "prompt-menu":
          menu(document.querySelector("#mode-button"), true);
          return true;
        case "prompt-role":
          await choose(data.id || "");
          return true;
        case "prompt-insert": {
          const row = find(data.id);
          closePopover();
          if (row) insert(row);
          return true;
        }
        case "prompt-home-card": {
          const row = find(data.id);
          if (row) insert(row);
          return true;
        }
        case "prompt-manage":
          closePopover();
          await settingsModal("prompts");
          return true;
      }
      if (!state.settingsDraft || !action.startsWith("prompt-")) return false;
      const draft = state.settingsDraft;
      readEditor();
      switch (action) {
        case "prompt-new":
          if (!apply()) return true;
          editing = { id: "own-" + Math.random().toString(36).slice(2, 10), kind: data.kind, name: "", description: "",
            text: "", icon: data.kind === "system" ? "quote" : "spark", home: false, isNew: true };
          break;
        case "prompt-edit":
          if (!apply()) return true;
          editing = { ...find(data.id, draft) };
          break;
        case "prompt-cancel":
          editing = null;
          break;
        case "prompt-done":
          if (!apply()) return true;
          break;
        case "prompt-icon":
          editing.icon = data.icon;
          break;
        case "prompt-home": {
          const row = find(data.id, draft);
          if (row) upsert(row, { home: !row.home });
          break;
        }
        case "prompt-reset":
          draft.custom_prompts = (draft.custom_prompts || []).filter((item) => item.id !== data.id);
          break;
        case "prompt-delete": {
          const builtin = builtins().some((item) => item.id === data.id);
          draft.custom_prompts = (draft.custom_prompts || []).filter((item) => item.id !== data.id);
          if (builtin) draft.hidden_prompts = [...new Set([...(draft.hidden_prompts || []), data.id])];
          if (draft.active_system_prompt === data.id) draft.active_system_prompt = "";
          if (editing?.id === data.id) editing = null;
          break;
        }
        case "prompt-restore": {
          const shipped = new Set(builtins().map((item) => item.id));
          draft.hidden_prompts = [];
          draft.custom_prompts = (draft.custom_prompts || []).filter((item) => !shipped.has(item.id));
          break;
        }
        default:
          return false;
      }
      renderSettings();
      if (editing) $("#prompt-name")?.focus();
      return true;
    }

    return { library, active, home, menu, page, handle, flush, unsaved, capture: readEditor, reset: () => { editing = null; } };
  } };
})();
