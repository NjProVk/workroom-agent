/* Dialogs and the settings pages that talk to Python. app.js owns the shell and transcript. */
window.DesktopControls = (function desktopControls() {
  "use strict";
  // What has a key, the key it comes with and its name.
  const KEYS = {
    new: ["Ctrl+N", "newSession"], search: ["Ctrl+K", "searchSessions"],
    settings: ["Ctrl+Comma", "settings"], sidebar: ["Ctrl+B", "shortcutSidebar"],
    details: ["Ctrl+Shift+E", "shortcutDetails"], stop: ["Ctrl+P", "shortcutStop"],
    palette: ["Ctrl+Shift+P", "palette"], help: ["F1", "shortcutsSheet"],
    send: ["Enter", "shortcutSend"],
    // Settings -> Appearance, "Keys in the chat": between messages and the tabs above the chat.
    "message-previous": ["Alt+ArrowUp", "shortcutMessagePrevious"], "message-next": ["Alt+ArrowDown", "shortcutMessageNext"],
    "tab-next": ["Ctrl+Tab", "shortcutTabNext"], "tab-previous": ["Ctrl+Shift+Tab", "shortcutTabPrevious"],
    // The chat's console, in a new chat too (Settings -> Console).
    terminal: ["Ctrl+Backquote", "shortcutTerminal"],
  };
  /* Second keys under one hand (Settings -> Accessibility), for what that hand does not reach alone: with the left Alt, or
     with the right Ctrl, as the right Alt writes letters in many layouts. Letters that lie in one place in QWERTY, QWERTZ
     and AZERTY, and none that edits text. */
  const HANDS = {
    left: { new: "Alt+1", search: "Alt+2", palette: "Alt+3", settings: "Alt+4", send: "Alt+S", stop: "Alt+X", "message-previous": "Alt+T", "message-next": "Alt+G" },
    right: { sidebar: "Ctrl+I", details: "Ctrl+O", terminal: "Ctrl+J", help: "Ctrl+L", "tab-previous": "Ctrl+PageUp", "tab-next": "Ctrl+PageDown",
      "message-previous": "Ctrl+ArrowUp", "message-next": "Ctrl+ArrowDown" },
  };
  return { KEYS, HANDS, create(host) {
    const { state, rpc, t, escape, icon, plural, fileSize, closeModal, renderSettings, captureSettings, newSession, showSession, ask, engineRpc,
      toast, saveDraft, selectSession, renderSidebar, renderProject, basename, dateLabel, setPrompt, closePopover,
      formatNumber, refreshDetails, updateSummary } = host;
    const $ = selector => document.querySelector(selector);
    const field = (id, label, value = "", multiline = false, extra = "") => {
      const input = multiline ? `<textarea id="${id}" ${extra}>${escape(value)}</textarea>`
        : `<input id="${id}" value="${escape(value)}" autocomplete="off" spellcheck="false" ${extra}>`;
      return `<div class="setting-field"><label for="${id}">${escape(t(label))}</label>${input}</div>`;
    };
    const button = (action, label, attributes = "", kind = "") =>
      `<button class="btn ${kind}" data-action="${action}" ${attributes}>${escape(t(label))}</button>`;
    const iconButton = (action, name, label, attributes = "") =>
      `<button class="icon-button small" data-action="${action}" title="${escape(t(label))}" aria-label="${escape(t(label))}" ${attributes}>${icon(name)}</button>`;
    const attr = (name, value) => `data-${name}="${escape(value)}"`;
    const value = id => $("#" + id).value;
    const sessionArgs = () => ({ id: state.current?.id });
    let workspaceDraft;
    let mcpEditing = "";  // the server the MCP form edits; "" while it adds one
    let cliSessions = [];
    let noteEditing = "";
    // Which notebook the window shows: the one shared by all projects, or the open chat's project's.
    let noteScope = "global";
    const noteArgs = () => ({ scope: noteScope, ...(noteScope === "project" ? sessionArgs() : {}) });
    let probeRequested = false;

    function dialog(title, body, footer = "", className = "") {
      closeModal();
      $("#modal-root").innerHTML = `<div class="modal-overlay"><section class="modal compact-modal ${className}" role="dialog" aria-modal="true" aria-labelledby="window-title"><header class="modal-header"><h2 id="window-title">${escape(t(title))}</h2><button class="icon-button" data-action="close-modal" aria-label="${escape(t("close"))}">${icon("close")}</button></header><div class="compact-modal-body">${body}</div>${footer ? `<footer class="settings-footer">${footer}</footer>` : ""}</section></div>`;
      ($("#modal-root input:not([type=checkbox]), #modal-root textarea") || $("#modal-root button"))?.focus();
    }
    // A question before something goes for good, over the window it was asked from (the trash), which
    // stays open under it; Cancel or Esc changes nothing.
    async function confirm(title, description, action, data) {
      if (await ask({ title: t(title), text: t(description), yes: t(title) })) await handle(action, data);
    }

    /* Trash and daily database copies ------------------------------------------- */
    // In the middle of a sentence ("deleted today"): today and yesterday in small letters.
    const inlineDate = (value) => {
      const label = dateLabel(value);
      return [t("today"), t("yesterday")].includes(label) ? label.toLocaleLowerCase(state.settings.language || "en") : label;
    };
    let trashView = null;
    const backupFound = new Map();
    async function trashDialog(view = null) {
      trashView = view || await rpc("trash");
      const chats = trashView.chats.map(row =>
        `<div class="trash-row"><span>${icon("chat")}</span><span class="trash-title"><strong>${escape(row.title || t("untitled"))}</strong><small>${escape(basename(row.project))} · ${escape(t("trashDeleted"))} ${escape(inlineDate(row.deleted))} · ${escape(plural("messagesCount", row.messages))}</small></span>` +
        `${button("trash-restore", "trashRestore", attr("id", row.id))}${button("trash-purge", "trashDeleteForever", attr("id", row.id), "danger")}</div>`).join("");
      const backups = trashView.backups.map(row => {
        const found = backupFound.get(row.name);
        const list = !found ? "" : found.length
          ? found.map(chat => `<div class="trash-row"><span>${icon("chat")}</span><span class="trash-title"><strong>${escape(chat.title || t("untitled"))}</strong><small>${escape(basename(chat.project))} · ${escape(dateLabel(chat.updated))} · ${escape(plural("messagesCount", chat.messages))}</small></span>${button("backup-restore", "trashRestore", attr("name", row.name) + " " + attr("id", chat.id))}</div>`).join("")
          : `<p class="settings-description">${escape(t("backupsNothing"))}</p>`;
        return `<div class="backup-row"><div class="backup-head">${icon("archive")}<strong>${escape(row.date)}</strong><small>${escape(fileSize(row.size))}</small>${button("backup-show", "backupsShow", attr("name", row.name))}</div>${list}</div>`;
      }).join("");
      dialog("trash",
        `<p class="settings-description">${escape(t("trashHelp").replace("{days}", trashView.days))}</p>` +
        `<div class="trash-list">${chats || `<div class="sidebar-empty">${escape(t("trashEmpty"))}</div>`}</div>` +
        `<h3 class="trash-heading">${escape(t("backupsTitle"))}</h3><p class="settings-description">${escape(t("backupsHelp"))}</p>` +
        `<div class="trash-list">${backups || `<div class="sidebar-empty">${escape(t("backupsNone"))}</div>`}</div>`,
        `${button("open-backups", "backupsOpen")}<div>${trashView.chats.length ? button("trash-empty", "trashEmptyAll", "", "danger") : ""}${button("close-modal", "close")}</div>`,
        "wide-modal trash-modal");
    }
    function restored(result) {
      state.sessions = result.sessions;
      renderSidebar();
      toast(t("trashRestored"));
    }

    /* Workspaces ---------------------------------------------------------------- */
    function workspaceEditor() {
      const folders = workspaceDraft.folders.map((folder, index) =>
        `<div class="folder-row">${icon("folder")}<span title="${escape(folder)}"><strong>${escape(basename(folder))}</strong><small>${escape(folder)}</small></span>${index === 0 ? `<em>${escape(t("workspaceMain"))}</em>` : iconButton("workspace-main-folder", "arrow-up", "workspaceMakeMain", attr("index", index))}${iconButton("workspace-remove-folder", "close", "close", attr("index", index))}</div>`).join("");
      dialog(workspaceDraft.id ? "workspaceEdit" : "workspaceNew",
        field("workspace-name", "workspaceName", workspaceDraft.name) +
        `<div class="setting-field"><span>${escape(t("workspaceFolders"))}</span><div class="folder-list">${folders || `<p class="settings-description">${escape(t("workspaceNoFolders"))}</p>`}</div></div>` +
        `<button class="btn" data-action="workspace-add-folder">${icon("folder-plus")}${escape(t("workspaceAdd"))}</button>` +
        `<p class="settings-description">${escape(t("workspaceHelp"))}</p>`,
        `<span></span><div>${button("close-modal", "cancel")}${button("workspace-save", "save", "", "primary")}</div>`);
    }

    /* Import -------------------------------------------------------------------- */
    function importRows(query = "") {
      const needle = query.trim().toLowerCase();
      const rows = cliSessions.filter(row => !needle || (row.title + " " + row.project).toLowerCase().includes(needle)).slice(0, 80);
      $("#import-list").innerHTML = rows.map(row =>
        `<button class="import-row" data-action="import-cli" ${attr("id", row.id)} ${attr("imported", row.imported)}>${icon("terminal")}<span><strong>${escape(row.title)}</strong><small>${escape(basename(row.project))} · ${escape(dateLabel(row.modified * 1000))} · ${escape(plural("turns", row.turns))} · ${escape(plural("toolCalls", row.tools))}</small></span>${row.imported ? `<em>${escape(t("imported"))}</em>` : icon("arrow-up-right")}</button>`).join("") ||
        `<div class="sidebar-empty">${escape(t(cliSessions.length ? "noResults" : "importNone"))}</div>`;
    }
    async function importDialog() {
      dialog("importSession", `<p class="settings-description">${escape(t("importHelp"))}</p><input class="search-input" id="import-search" placeholder="${escape(t("importSearch"))}" autocomplete="off"><div class="import-list" id="import-list"><div class="sidebar-empty">${escape(t("loading"))}</div></div>`,
        `<span></span><div><button class="btn" data-action="import-file">${icon("import")}${escape(t("importFile"))}</button></div>`, "wide-modal");
      cliSessions = await rpc("cli_sessions");
      if ($("#import-list")) importRows();
    }
    async function openImported(session) {
      if (!session) return;
      updateSummary(session);
      closeModal();
      await selectSession(session.id);
    }

    /* Notebook ------------------------------------------------------------------ */
    async function notes(query = "") {
      const rows = await rpc("notes", { query, ...noteArgs() });
      const list = rows.map(note =>
        `<article class="note-row"><header><strong>${escape(note.title)}</strong><span class="inline-actions">${iconButton("note-edit", "edit", "messageEdit", attr("title", note.title))}${iconButton("note-delete", "trash", "deleteNote", attr("title", note.title))}</span></header><p>${escape(note.body)}</p></article>`).join("") ||
        `<div class="sidebar-empty">${escape(t(query ? "noResults" : "notebookEmpty"))}</div>`;
      const scopes = [["global", "notebookScopeGlobal"], ["project", "notebookScopeProject"]].map(([scope, label]) =>
        `<button class="preset-chip small ${scope === noteScope ? "active" : ""}" aria-pressed="${scope === noteScope}" data-action="note-scope" data-scope="${scope}">${escape(t(label))}</button>`).join("");
      if ($("#note-list")) {
        $("#note-list").innerHTML = list;
        $("#note-scopes").innerHTML = scopes;
        $("#note-help").textContent = t(noteScope === "project" ? "projectNotebookHelp" : "notebookHelp");
        noteMore();
        return rows;
      }
      noteEditing = "";
      // The list, or one note being written in its place: the editor has the window's whole body.
      dialog("notebook", `<div class="note-browse" id="note-browse"><div class="note-toolbar"><div class="note-scopes" id="note-scopes">${scopes}</div>` +
        `<button class="btn" data-action="note-new">${icon("plus")}${escape(t("noteAdd"))}</button></div>` +
        `<p class="settings-description" id="note-help">${escape(t(noteScope === "project" ? "projectNotebookHelp" : "notebookHelp"))}</p><input class="search-input" id="note-search" placeholder="${escape(t("notebookSearch"))}" autocomplete="off"><div class="note-list" id="note-list">${list}</div></div>` +
        `<div class="note-editor" id="note-editor" hidden><h3 id="note-editor-title"></h3>${field("note-title", "noteTitle")}${field("note-body", "noteBody", "", true)}` +
        `<div class="note-editor-actions">${button("note-cancel", "cancel")}${button("note-save", "save", "", "primary")}</div></div>`, "", "wide-modal notebook-modal");
      noteMore();
      return rows;
    }
    // A note longer than its few lines gets a button that shows it whole.
    function noteMore() {
      for (const text of document.querySelectorAll("#note-list .note-row p")) {
        if (text.scrollHeight > text.clientHeight + 1)
          text.insertAdjacentHTML("afterend", `<button class="note-more" data-action="note-more">${escape(t("showMore"))}</button>`);
      }
    }
    // A note to write: a new one, or the one given, to change.
    function noteEditor(note = null) {
      noteEditing = note ? note.title : "";
      $("#note-editor-title").textContent = t(note ? "noteEdit" : "noteAdd");
      $("#note-title").value = note ? note.title : "";
      $("#note-body").value = note ? note.body : "";
      $("#note-browse").hidden = true;
      $("#note-editor").hidden = false;
      $(note ? "#note-body" : "#note-title").focus();
      // Esc while writing asks before the text is thrown away.
      const before = [$("#note-title").value, $("#note-body").value];
      $("#modal-root .modal").unsaved = () => !$("#note-editor")?.hidden && ($("#note-title").value !== before[0] || $("#note-body").value !== before[1]);
    }
    function noteBrowse() {
      noteEditing = "";
      $("#note-editor").hidden = true;
      $("#note-browse").hidden = false;
    }

    /* Shortcuts ----------------------------------------------------------------- */
    const keys = KEYS;
    // The key an action has for one hand; a key the user gave to something stays that.
    const second = (action, { one_hand_keys, shortcuts } = state.settings) => {
      const key = HANDS[one_hand_keys]?.[action];
      return key && !Object.keys(keys).some((other) => (shortcuts?.[other] ?? keys[other][0]) === key) ? key : "";
    };
    // On a Mac, ⌘ does what Ctrl does elsewhere (⌘N, ⌘K, ⌘,), and the keys are shown as a Mac shows them.
    const mac = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent || "");
    const keyText = (text) => mac ? text.replace(/Ctrl\+/g, "⌘").replace(/Alt\+/g, "⌥").replace(/Shift\+/g, "⇧").replace(/Meta\+/g, "⌃") : text;
    // A key as it reads: "Ctrl+," rather than "Ctrl+Comma", the arrows as arrows, a Mac's own signs.
    const keyName = (text) => keyText(String(text || "").replace(/Comma/g, ",").replace(/Backquote/g, "`").replace(/ArrowUp/g, "↑")
      .replace(/ArrowDown/g, "↓").replace(/ArrowLeft/g, "←").replace(/ArrowRight/g, "→"));
    const shortcutOf = (action) => keyName(state.settings.shortcuts?.[action] ?? keys[action]?.[0] ?? "");
    const shortcutsOf = (action) => [shortcutOf(action), keyName(second(action))].filter(Boolean).join(" / ");
    // For the sheet (F1): every key that can be changed, as it is now.
    const shortcutList = () => Object.entries(keys).map(([action, [, label]]) => [shortcutsOf(action), t(label)]);
    function shortcut(event) {
      if (event.isComposing || event.repeat) return null;
      const code = event.code?.replace(/^Key|^Digit/g, "") || event.key;
      if (/^(Control|Shift|Alt|Meta)(Left|Right)?$/.test(code)) return null;
      // A Mac's ⌘ counts as Ctrl, and its Control key as Meta (Ctrl+Tab stays Control+Tab there).
      const command = mac ? event.metaKey || (event.ctrlKey && code === "Tab") : event.ctrlKey;
      const other = mac ? event.ctrlKey && code !== "Tab" : event.metaKey;
      const press = [command && "Ctrl", event.altKey && "Alt", event.shiftKey && "Shift",
        other && "Meta", code].filter(Boolean).join("+");
      const capture = event.target.closest?.("[data-shortcut]");
      if (capture) {
        event.preventDefault();
        if (["Escape", "Tab"].includes(press)) return null;
        const action = capture.dataset.shortcut;
        const draft = state.settingsDraft.shortcuts;
        shortcutError(action);
        // Sending is Enter, alone or with a modifier: a plain letter there could no longer be typed.
        if (action === "send" ? !/^((Ctrl|Alt|Shift|Meta)\+)*Enter$/.test(press)
          : !/^(Ctrl|Alt|Meta)\+/.test(press) && !/^F([1-9]|1[0-2])$/.test(press)) {
          shortcutError(action, t(action === "send" ? "shortcutSendEnter" : "shortcutNeedsModifier"));
          return null;
        }
        setShortcut(action, press);
        return null;
      }
      return Object.keys(keys).find(action => (state.settings.shortcuts?.[action] ?? keys[action][0]) === press) ||
        Object.keys(keys).find(action => second(action) === press) || null;
    }
    /* What is wrong with the keys pressed, under their field; nothing takes it away. */
    function shortcutError(action, text = "") {
      const said = document.getElementById("shortcut-error-" + action);
      if (!said) return;
      said.textContent = text;
      said.hidden = !text;
    }
    function setShortcut(action, press) {
      const draft = state.settingsDraft.shortcuts;
      const other = Object.keys(keys).find(name => name !== action && (draft[name] ?? keys[name][0]) === press);
      shortcutError(action, other ? t("shortcutTakenBy").replace("{name}", t(keys[other][1])) : "");
      if (other) return;
      if (press === keys[action][0]) delete draft[action];
      else draft[action] = press;
      state.settingsTouched = true;
      const input = document.getElementById("shortcut-" + action);
      input.value = keyName(press);
      input.closest(".shortcut-field").querySelector(".setting-changed").hidden = !draft[action];
    }
    // Each key a field like every other setting's, its name found by the settings search.
    function shortcutSettings(hands) {
      const changed = (action, fallback) => (state.settingsDraft.shortcuts[action] ?? fallback) !== fallback;
      return `<p class="settings-description">${escape(t("shortcutsPageHelp"))}</p>${hands}` + Object.entries(keys).map(([action, [fallback, label]]) => {
        const also = second(action, state.settingsDraft);
        return `<div class="setting-field shortcut-field"><label for="shortcut-${action}"><span data-label>${escape(t(label))}</span></label>` +
          `<span class="setting-changed"${changed(action, fallback) ? "" : " hidden"}><em>${escape(t("settingChanged"))}</em><button type="button" class="link-button" data-action="shortcut-default" data-key="${action}" title="${escape(t("settingDefaultIs").replace("{value}", keyName(fallback)))}">${icon("restore")}${escape(t("settingReset"))}</button></span>` +
          `<input id="shortcut-${action}" readonly data-shortcut="${action}" value="${escape(keyName(state.settingsDraft.shortcuts[action] ?? fallback))}" placeholder="${escape(t("shortcutCapture"))}"${also ? ` aria-describedby="shortcut-also-${action}"` : ""}>` +
          (also ? `<small class="shortcut-second" id="shortcut-also-${action}">${escape(t("shortcutAlso").replace("{key}", keyName(also)))}</small>` : "") + `<small class="field-error" id="shortcut-error-${action}" role="alert" hidden></small></div>`;
      }).join("") +
        button("shortcut-reset", "shortcutReset");
    }
    function updateShortcutLabels() {
      const labels = { new: '[data-action="new"] kbd', search: '[data-action="search"] kbd', settings: '[data-action="settings"] kbd' };
      for (const [key, selector] of Object.entries(labels)) {
        const target = $(selector);
        if (target) target.textContent = keyName(state.settings.shortcuts?.[key] ?? keys[key][0]);
      }
      for (const [key, selector] of [["sidebar", "[data-action=toggle-sidebar]"], ["details", "[data-action=toggle-details]"], ["send", "#send-button"]]) {
        const target = $(selector);
        if (target) target.title = keyName(state.settings.shortcuts?.[key] ?? keys[key][0]);
      }
    }

    /* Tools --------------------------------------------------------------------- */
    const toolList = () => state.current?.tool_catalog?.builtins?.length ? state.current.tool_catalog.builtins : state.catalog.tools?.builtins || [];
    function toolRow(tool) {
      const disabled = state.settingsDraft.disabled_tools || [];
      const tag = tool.read_only ? "toolRead" : tool.destructive ? "toolWrite" : "";
      return `<div class="catalog-item tool-row" data-name="${escape((tool.name + " " + tool.description).toLowerCase())}">${icon("terminal")}<div><strong>${escape(tool.name)}${tag ? `<em class="tool-tag ${tool.destructive ? "write" : ""}">${escape(t(tag))}</em>` : ""}</strong><small>${escape(tool.description)}</small></div><input class="switch" type="checkbox" data-builtin="${escape(tool.name)}" aria-label="${escape(tool.name)}" ${disabled.includes(tool.name) ? "" : "checked"}></div>`;
    }
    function builtins() {
      const tools = toolList();
      const off = (state.settingsDraft.disabled_tools || []).filter(name => tools.some(tool => tool.name === name)).length;
      const head = `<p class="settings-description">${escape(t("toolsHint"))}</p><div class="settings-toolbar"><input class="search-input" id="tool-search" placeholder="${escape(t("toolSearch"))}" autocomplete="off"><button class="btn" data-action="tools-refresh" ${state.catalog.probing ? "disabled" : ""}>${icon("refresh")}${escape(t(state.catalog.probing ? "toolsLoading" : "toolsRefresh"))}</button></div>`;
      if (!tools.length)
        return head + `<div class="panel-empty">${state.catalog.probing ? '<span class="spinner"></span>' : icon("terminal")}<strong>${escape(t(state.catalog.probing ? "toolsLoading" : "toolsEmpty"))}</strong><p>${escape(t("toolsEmptyHelp"))}</p></div>`;
      const groups = [["toolGroupRead", tools.filter(tool => tool.read_only)], ["toolGroupWrite", tools.filter(tool => tool.destructive)],
        ["toolGroupOther", tools.filter(tool => !tool.read_only && !tool.destructive)]];
      return head + `<div class="inline-status">${escape(t("toolsEnabled"))} ${formatNumber(tools.length - off)} / ${formatNumber(tools.length)}</div>` +
        groups.filter(([, rows]) => rows.length).map(([label, rows]) =>
          `<h4>${escape(t(label))}</h4><div class="catalog-list">${rows.map(toolRow).join("")}</div>`).join("");
    }

    /* MCP ----------------------------------------------------------------------- */
    function serverForm() {
      // Editing a server: the form says which one, and Cancel (or its pencil again) closes it. A
      // page drawn anew without the open form (Settings closed, another page) adds a server again;
      // a redraw while it is open (a background result) keeps it as it was.
      if (!document.querySelector("#mcp-config-editor")?.open) mcpEditing = "";
      const title = mcpEditing ? t("mcpEditing").replace("{name}", mcpEditing) : t("mcpAdd");
      return `<details class="settings-disclosure" id="mcp-config-editor" data-keep="editor"><summary>${icon(mcpEditing ? "edit" : "plus")}${escape(title)}</summary>
        ${field("mcp-name", "mcpName")}
        <div class="setting-field"><label for="mcp-transport">${escape(t("mcpTransport"))}</label>
          <select id="mcp-transport"><option value="stdio">stdio</option><option value="streamable_http">Streamable HTTP</option><option value="sse">SSE</option></select>
        </div>
        <div id="mcp-stdio">${field("mcp-command", "mcpCommand", "python")}${field("mcp-arguments", "mcpArguments", "server.py", true)}
          ${field("mcp-env", "mcpEnvironment", "{}", true)}</div>
        <div id="mcp-http" hidden>${field("mcp-url", "mcpUrl")}${field("mcp-headers", "mcpHeaders", "{}", true)}</div>
        <div class="form-actions">${button("mcp-save", "save", "", "primary")}${button("mcp-cancel", "cancel")}</div></details>
        <details class="settings-disclosure" data-keep="json"><summary>${icon("code")}${escape(t("mcpPaste"))}</summary>
        <p class="settings-description">${escape(t("mcpPasteHelp"))}</p>
        ${field("mcp-json", "mcpJson", "", true, 'placeholder=\'{"mcpServers": {"name": {"command": "python", "args": ["server.py"]}}}\'')}
        <div class="form-actions">${button("mcp-import", "mcpImport", "", "primary")}</div></details>`;
    }
    function transportChanged() {
      const transport = $("#mcp-transport");
      if (!transport) return;
      const stdio = transport.value === "stdio";
      $("#mcp-stdio").hidden = !stdio;
      $("#mcp-http").hidden = stdio;
    }
    /* The server form closed and emptied, back to adding a server. */
    function closeServerForm() {
      mcpEditing = "";
      const form = $("#mcp-config-editor");
      if (!form) return;
      form.open = false;
      for (const id of ["mcp-name", "mcp-command", "mcp-arguments", "mcp-url"]) if ($("#" + id)) $("#" + id).value = "";
      for (const id of ["mcp-env", "mcp-headers"]) if ($("#" + id)) $("#" + id).value = "{}";
      const transport = $("#mcp-transport");
      if (transport) {
        transport.value = "stdio";
        InlineSelect.refresh(transport);
        transportChanged();
      }
      form.querySelector(":scope > summary").innerHTML = icon("plus") + escape(t("mcpAdd"));
    }
    function serverState(name) {
      const live = (state.current?.tool_catalog?.mcp || []).find(row => row.name === name);
      return live || state.catalog.tools?.mcp?.[name] || null;
    }
    const normalized = tools => (tools || []).map(tool => typeof tool === "string" ? { name: tool, description: "" } : tool);
    function ruleIndex(server, tool) {
      return (state.settingsDraft.mcp_approvals || []).findIndex(rule => rule.server === server && rule.tool === tool && rule.args == null && !rule.ask);
    }
    /* With allow-all on, a cleared tool keeps asking: the rule records the exception. */
    function exceptIndex(server, tool) {
      return (state.settingsDraft.mcp_approvals || []).findIndex(rule => rule.ask && rule.server === server && rule.tool === tool);
    }
    function serverCard(server) {
      const current = serverState(server.name);
      const tools = normalized(current?.tools);
      const attrs = attr("name", server.name);
      const everything = ruleIndex(server.name, "*") >= 0;
      const status = current?.status || "unknown";
      const label = status === "ready" ? plural("toolCount", tools.length) : t("mcpStatus_" + status) === "mcpStatus_" + status ? status : t("mcpStatus_" + status);
      const rows = tools.map(tool =>
        `<div class="mcp-tool-row"><span><code>${escape(tool.name)}</code>${tool.description ? `<small>${escape(tool.description)}</small>` : ""}</span><input type="checkbox" data-rule-server="${escape(server.name)}" data-rule-tool="${escape(tool.name)}" ${(everything ? exceptIndex(server.name, tool.name) < 0 : ruleIndex(server.name, tool.name) >= 0) ? "checked" : ""} aria-label="${escape(t("mcpNoAsk"))}: ${escape(tool.name)}"></div>`).join("");
      return `<article class="mcp-server"><header>${icon("plug")}<div><strong>${escape(server.name)}</strong><small><i class="mcp-dot ${escape(status)}"></i>${escape(label)} · ${escape(server.owned ? t("mcpOwned") : server.bundled ? t("mcpBundled") : server.transport || "stdio")}</small></div>` +
        `<span class="inline-actions">${iconButton("mcp-restart", "refresh", "mcpRestart", attrs)}${server.owned ? "" : iconButton("mcp-edit", "edit", "mcpEdit", attrs) + iconButton("mcp-remove", "close", "mcpRemove", attrs)}</span>` +
        `${server.owned ? "" : `<input class="switch" type="checkbox" data-mcp="${escape(server.name)}" ${state.settingsDraft.mcp_enabled.includes(server.name) ? "checked" : ""} aria-label="${escape(server.name)}">`}</header>` +
        (current?.error ? `<p class="mcp-error">${escape(current.error)}</p>` : "") +
        (tools.length
          ? `<details class="mcp-tool-list" data-keep="${escape("tools-" + server.name)}"><summary>${escape(t("mcpTools"))} · ${formatNumber(tools.length)}</summary><div class="mcp-tool-row all"><span>${escape(t("mcpAllowAll"))}${everything ? `<small>${escape(t("mcpAllowAllHint"))}</small>` : ""}</span><input type="checkbox" data-rule-server="${escape(server.name)}" data-rule-tool="*" ${everything ? "checked" : ""} aria-label="${escape(t("mcpAllowAll"))}"></div><div class="mcp-tool-head"><span>${escape(t("mcpTool"))}</span><span>${escape(t("mcpNoAsk"))}</span></div><div class="mcp-tool-rows">${rows}</div></details>`
          : `<button class="mcp-tools-load" data-action="mcp-load" ${attrs} ${state.catalog.probing ? "disabled" : ""}>${escape(t(state.catalog.probing ? "toolsLoading" : "mcpLoadTools"))}</button>`) +
        `</article>`;
    }
    function mcpSettings() {
      const draft = state.settingsDraft;
      const owned = (state.current?.tool_catalog?.mcp || []).filter(row => row.owned);
      const exact = (draft.mcp_approvals || []).map((rule, index) => ({ rule, index })).filter(({ rule }) => rule.args != null);
      return `<p class="settings-description">${escape(t("mcpConfigHint"))}</p>
        <div class="settings-toolbar"><span class="inline-status">${escape(t("mcpSelected"))} <span id="mcp-selected">${draft.mcp_enabled.length}</span></span>
        <button class="btn" data-action="tools-refresh" ${state.catalog.probing ? "disabled" : ""}>${icon("refresh")}${escape(t(state.catalog.probing ? "toolsLoading" : "toolsRefresh"))}</button></div>
        ${state.current?.mcp_state ? `<p class="notice-block">${escape(state.current.mcp_state)}</p>` : ""}
        <div class="mcp-list">${state.catalog.mcp.map(serverCard).join("")}</div>
        ${owned.length ? `<h4>${escape(t("mcpOwnedTitle"))}</h4><div class="mcp-list">${owned.map(row => serverCard({ ...row, owned: true })).join("")}</div>` : ""}
        ${(state.catalog.removed_mcp || []).length ? `<h4>${escape(t("mcpRemovedTitle"))}</h4><p class="settings-description">${escape(t("mcpRemovedHelp"))}</p>
          <div class="rule-list">${state.catalog.removed_mcp.map(name =>
            `<div class="rule-row"><code>${escape(name)}</code>${button("mcp-restore", "mcpRestore", attr("name", name), "small")}</div>`).join("")}</div>` : ""}
        ${serverForm()}
        <h4>${escape(t("mcpRules"))}</h4><p class="settings-description">${escape(t("mcpRulesHelp"))}</p>
        <div class="rule-list">${exact.map(({ rule, index }) =>
          `<div class="rule-row"><code>${escape(rule.server + " / " + rule.tool)}</code><small>${escape(JSON.stringify(rule.args))}</small>${iconButton("mcp-rule-remove", "close", "mcpRuleRemove", attr("index", index))}</div>`).join("") || `<small class="settings-description">${escape(t("mcpRulesEmpty"))}</small>`}</div>
        <details class="settings-disclosure" id="mcp-rule-editor" data-keep="rule"><summary>${icon("plus")}${escape(t("mcpRuleAdd"))}</summary>
        ${field("rule-server", "mcpName")}${field("rule-tool", "mcpTool")}${field("rule-args", "mcpExact", "", true)}
        <div class="form-actions">${button("mcp-rule-save", "mcpRuleAdd", "", "primary")}</div></details>`;
    }

    /* Permission rules ---------------------------------------------------------- */
    function permissionRules() {
      const lists = [["permission_allow", "ruleAllow"], ["permission_ask", "ruleAsk"], ["permission_deny", "ruleDeny"]];
      const list = (key, placeholder) => `<div class="rule-list">${(state.settingsDraft[key] || []).map((rule, index) =>
          `<div class="rule-row"><code>${escape(rule)}</code>${iconButton("rule-remove", "close", "mcpRuleRemove", attr("list", key) + " " + attr("index", index))}</div>`).join("")}</div>
        <div class="settings-toolbar"><input class="search-input" data-rule-input="${key}" placeholder="${escape(placeholder)}" autocomplete="off" spellcheck="false">${button("rule-add", "add", attr("list", key))}</div>`;
      return `<h4>${escape(t("permissionRules"))}</h4><p class="settings-description">${escape(t("permissionRulesHelp"))}</p>` + lists.map(([key, label]) =>
        `<div class="setting-field"><label>${escape(t(label))}</label>${list(key, "run_command(git status*)")}</div>`).join("") +
        // Addresses on this computer or the local network the agent's internet tools reach without
        // asking; another one is asked about on a card (not in full access).
        `<h4>${escape(t("localAddresses"))}</h4><p class="settings-description">${escape(t("localAddressesHelp"))}</p>` +
        `<div class="setting-field">${list("web_allow_hosts", "192.168.1.20:8080")}</div>`;
    }
    // A local address as Settings keeps it: host, host:port, [IPv6]:port, an IPv6 address or a network
    // (the same pattern as LOCAL_ADDRESS in the app's settings service).
    const LOCAL_ADDRESS = /^(?:\[[0-9A-Fa-f:.]{2,45}\](?::\d{1,5})?|[A-Za-z0-9_.-]{1,253}(?::\d{1,5})?|[0-9A-Fa-f:.]{2,45}(?:\/\d{1,3})?)$/;
    function addPermissionRule(key) {
      const input = $(`[data-rule-input="${key}"]`);
      const rule = key === "web_allow_hosts" ? input.value.trim().toLowerCase() : input.value.trim();
      if (!rule) return;
      if (key === "web_allow_hosts" ? !LOCAL_ADDRESS.test(rule) : !/^[A-Za-z0-9_.-]+(\(.*\))?$/.test(rule)) {
        toast(t(key === "web_allow_hosts" ? "localAddressInvalid" : "ruleInvalid"), true);
        return;
      }
      captureSettings();
      const rules = (state.settingsDraft[key] ||= []);
      if (!rules.includes(rule)) rules.push(rule);
      renderSettings();
    }

    /* Keeps open disclosures and the scroll position when a background result arrives. */
    function refreshToolPages() {
      if (!state.settingsDraft || !["mcp", "builtins"].includes(state.settingsTab)) return;
      if (document.activeElement?.matches("#settings-main input:not([type=checkbox]), #settings-main textarea")) return;
      const main = $("#settings-main");
      const top = main.scrollTop;
      const open = new Set([...main.querySelectorAll("details[open][data-keep]")].map(node => node.dataset.keep));
      captureSettings();
      renderSettings();
      for (const node of main.querySelectorAll("details[data-keep]")) node.open = open.has(node.dataset.keep);
      main.scrollTop = top;
    }
    function toolEvent(event) {
      if (event.type === "tools") state.catalog.tools = event.payload;
      if (event.type === "probe") state.catalog.probing = event.payload;
      if (event.type === "probe_error") toast(event.payload, true);
      refreshToolPages();
    }
    function settingsOpened(tab) {
      if (tab === "builtins" && !toolList().length && !state.catalog.probing && !probeRequested) {
        probeRequested = true;
        rpc("mcp_live", sessionArgs()).catch(error => toast(error.message, true));
      }
    }

    async function handle(action, data, node) {
      switch (action) {
        case "workspace-edit": {
          closePopover();
          const space = state.settings.workspaces?.find(item => item.id === data.id);
          workspaceDraft = space ? { ...space, folders: [...space.folders] } : { name: "", folders: [] };
          workspaceEditor();
          return true;
        }
        case "workspace-add-folder": {
          workspaceDraft.name = value("workspace-name");
          const folder = await rpc("workspace_folder", { title: t("workspaceAdd") });
          if (folder && !workspaceDraft.folders.includes(folder)) workspaceDraft.folders.push(folder);
          if (!workspaceDraft.name.trim() && folder) workspaceDraft.name = basename(folder);
          workspaceEditor();
          return true;
        }
        case "workspace-remove-folder":
          workspaceDraft.name = value("workspace-name");
          workspaceDraft.folders.splice(Number(data.index), 1);
          workspaceEditor();
          return true;
        case "workspace-main-folder": {
          workspaceDraft.name = value("workspace-name");
          const [folder] = workspaceDraft.folders.splice(Number(data.index), 1);
          workspaceDraft.folders.unshift(folder);
          workspaceEditor();
          return true;
        }
        case "workspace-save":
          saveDraft();
          state.settings = await rpc("workspace", { ...workspaceDraft, name: value("workspace-name"), action: "save" });
          closeModal();
          if (!state.current) newSession(false);
          renderProject();
          return true;
        case "workspace-chat":
          closePopover();
          saveDraft();
          state.settings = await rpc("workspace", { action: "select", id: data.id });
          newSession(false);
          return true;
        case "workspace-toggle": {
          const collapsed = new Set(state.settings.collapsed_workspaces || []);
          if (!collapsed.delete(data.id)) collapsed.add(data.id);
          state.settings = await rpc("save_settings", { collapsed_workspaces: [...collapsed] });
          return true;
        }
        case "workspace-delete":
          closePopover();
          await confirm("workspaceDelete", "workspaceDeleteConfirm", "workspace-delete-confirm", { id: data.id });
          return true;
        case "workspace-delete-confirm":
          state.settings = await rpc("workspace", { action: "delete", id: data.id });
          state.sessions.forEach(session => { if (session.workspace_id === data.id) session.workspace_id = ""; });
          if (state.current?.workspace_id === data.id) state.current.workspace_id = "";
          closeModal();
          return true;
        case "session-move": {
          closePopover();
          state.sessions = await rpc("session_action", { id: data.id, action: "move", workspace: data.workspace });
          if (state.current?.id === data.id) state.current.workspace_id = data.workspace;
          renderProject();
          return true;
        }
        case "import":
          await importDialog();
          return true;
        case "import-file":
          await openImported(await rpc("import"));
          return true;
        case "import-cli": {
          if (data.imported) {
            closeModal();
            await selectSession(data.imported);
            return true;
          }
          node.disabled = true;
          node.querySelector("small").textContent = t("importing");
          try {
            await openImported(await rpc("import_cli", { session: data.id }));
          } finally {
            node.disabled = false;
          }
          return true;
        }
        case "session-edit": {
          closePopover();
          const session = state.sessions.find(row => row.id === data.id) || state.current;
          dialog("rename", field("session-name", "rename", session.title) +
            field("session-description", "sessionDescription", session.description || "", true),
            `<span></span><div>${button("close-modal", "cancel")}${button("session-save", "save", attr("id", session.id), "primary")}</div>`);
          return true;
        }
        case "session-save":
          state.sessions = await rpc("session_action", { id: data.id, action: "rename", title: value("session-name"), description: value("session-description") });
          closeModal();
          return true;
        case "session-delete":
          closePopover();
          await confirm("deleteSession", "deleteSessionConfirm", "session-delete-confirm", { id: data.id || state.current.id });
          return true;
        case "session-delete-confirm":
          state.sessions = await rpc("session_action", { id: data.id, action: "delete" });
          closeModal();
          if (state.current?.id === data.id) newSession(false);
          return true;
        case "subagent-stop-tool":
          dialog("subagentStopTool",
            `<p class="settings-description">${escape(t("subagentStopToolDescription").replace("{tool}", data.tool || ""))}</p>` +
            field("subagent-stop-reason", "subagentStopReason", "", true, `placeholder="${escape(t("subagentStopReasonPlaceholder"))}"`),
            `<span></span><div>${button("close-modal", "cancel")}${button("subagent-stop-tool-confirm", "subagentStopTool", attr("id", data.id), "danger")}</div>`);
          return true;
        case "subagent-stop-tool-confirm":
          await rpc("subagent_stop_tool", { id: state.current.id, subagent_id: data.id, reason: value("subagent-stop-reason").trim() });
          closeModal();
          return true;
        case "trash":
          backupFound.clear();
          await trashDialog();
          return true;
        case "trash-restore": {
          const result = await rpc("trash_restore", { id: data.id });
          restored(result);
          await trashDialog(result);
          return true;
        }
        case "trash-purge":
          await confirm("trashDeleteForever", "trashDeleteForeverConfirm", "trash-purge-confirm", { id: data.id });
          return true;
        case "trash-empty":
          await confirm("trashEmptyAll", "trashEmptyAllConfirm", "trash-purge-confirm", { id: "" });
          return true;
        case "trash-purge-confirm":
          await trashDialog(await rpc("trash_purge", { id: data.id || "" }));
          return true;
        case "backup-show":
          node.disabled = true;
          try {
            backupFound.set(data.name, await rpc("backup_chats", { name: data.name }));
          } finally {
            node.disabled = false;
          }
          await trashDialog(trashView);
          return true;
        case "backup-restore": {
          const result = await rpc("backup_restore", { name: data.name, id: data.id });
          restored(result);
          backupFound.set(data.name, (backupFound.get(data.name) || []).filter(row => row.id !== data.id));
          await trashDialog();
          return true;
        }
        case "open-backups":
          await rpc("open_backups");
          return true;
        case "message-edit": {
          closePopover();
          const message = state.current.messages.find(row => row.id === data.id);
          const assistant = message.role === "assistant";
          const text = assistant ? message.blocks.filter(block => block.type === "content").map(block => block.text).join("\n\n") : message.text;
          dialog("messageEdit", `<p class="settings-description">${escape(t(assistant ? "messageEditAssistant" : "messageEditUser"))}</p>` +
            `<textarea id="message-edit-text" class="tall prose" aria-label="${escape(t("messageEdit"))}">${escape(text)}</textarea>`,
            `<span></span><div>${button("close-modal", "cancel")}${button("message-save", "save", attr("id", data.id), assistant ? "primary" : "")}${assistant ? "" : button("message-resend", "messageResend", attr("id", data.id), "primary")}</div>`, "wide-modal");
          // Esc or a click beside it asks before the changed text is thrown away.
          $("#modal-root .modal").unsaved = () => ($("#message-edit-text")?.value ?? text) !== text;
          return true;
        }
        case "message-delete":
          closePopover();
          await confirm("deleteMessage", "deleteMessageConfirm", "message-delete-confirm", { id: data.id });
          return true;
        case "message-save":
        case "message-resend":
        case "message-delete-confirm": {
          const changed = await engineRpc("message_edit", { ...sessionArgs(), message_id: data.id, model: state.model, permission_mode: state.permission,
            ...(action === "message-delete-confirm" ? { delete: true } : { text: value("message-edit-text"), resend: action === "message-resend" }) });
          if (!changed) return true; // what was written stays open
          showSession(changed);
          closeModal();
          return true;
        }
        case "continue-reply":
          node.disabled = true;
          try { showSession(await engineRpc("continue", { ...sessionArgs(), model: state.model, permission_mode: state.permission })); }
          finally { node.disabled = false; }
          return true;
        case "preview-code":
          host.transcript().toggleRender(node.closest(".code-copy-wrap"));
          return true;
        case "copy-code": {
          const code = node.closest(".code-copy-wrap")?.querySelector("code");
          if (code) {
            await rpc("copy", { text: code.textContent });
            node.innerHTML = icon("check");
            node.classList.add("copied");
            setTimeout(() => {
              node.innerHTML = icon("copy");
              node.classList.remove("copied");
            }, 1200);
          }
          return true;
        }
        case "instructions": {
          const file = await rpc("instructions", sessionArgs());
          dialog("projectInstructions", `<p class="settings-description">${escape(t("instructionsAbout"))}</p>` +
            `<div class="instructions-file">${icon("files")}<strong>${escape(file.path)}</strong><small>${escape(t(file.exists ? "instructionsFound" : "instructionsMissing"))}</small></div>` +
            `<div class="setting-toggle"><span><strong>${escape(t("instructionsUse"))}</strong><small>${escape(t("instructionsHint"))}</small></span><input class="switch" type="checkbox" id="instructions-enabled" ${state.settings.project_instructions ? "checked" : ""} aria-label="${escape(t("instructionsUse"))}"></div>` +
            field("instructions-text", "projectInstructions", file.content, true, `class="tall" spellcheck="false" placeholder="${escape(t("instructionsExample"))}"`),
            `<span></span><div>${button("instructions-draft", "instructionsDraft")}${button("instructions-save", "save", "", "primary")}</div>`, "wide-modal");
          const original = file.content || "";
          $("#modal-root .modal").unsaved = () => ($("#instructions-text")?.value ?? original) !== original;
          return true;
        }
        case "instructions-draft":
          closeModal();
          setPrompt(t("instructionsPrompt"));
          return true;
        case "instructions-save":
          await rpc("instructions", { ...sessionArgs(), text: value("instructions-text") });
          closeModal();
          toast(t(state.settings.project_instructions ? "saved" : "instructionsSavedOff"));
          return true;
        case "notebook":
          await notes();
          return true;
        case "note-scope": {
          const before = noteScope;
          noteScope = data.scope === "project" ? "project" : "global";
          try {
            await notes(value("note-search"));
          } catch (error) {
            // No project folder yet: there is no project notebook to show.
            noteScope = before;
            toast(error.message, true);
          }
          return true;
        }
        case "note-new":
          noteEditor();
          return true;
        case "note-more": {
          const row = node.closest(".note-row");
          row.classList.add("open");
          node.remove();
          return true;
        }
        case "note-edit": {
          const row = (await rpc("notes", { query: data.title, ...noteArgs() })).find(note => note.title === data.title);
          if (row) noteEditor(row);
          return true;
        }
        case "note-cancel":
          noteBrowse();
          return true;
        case "note-save":
          await rpc("notes", { action: "save", title: value("note-title"), body: value("note-body"), previous: noteEditing, ...noteArgs() });
          noteBrowse();
          await notes(value("note-search"));
          return true;
        case "note-delete":
          if (!await ask({ title: t("deleteNote"), text: t("deleteNoteConfirm").replace("{title}", data.title), yes: t("deleteNote") })) return true;
          await rpc("notes", { action: "delete", title: data.title, ...noteArgs() });
          await notes(value("note-search"));
          return true;
        case "shortcut-default":
          setShortcut(data.key, keys[data.key][0]);
          return true;
        case "shortcut-reset":
          captureSettings();
          state.settingsDraft.shortcuts = {};
          renderSettings();
          return true;
        case "tools-refresh":
          await rpc("mcp_live", sessionArgs());
          return true;
        case "mcp-load":
        case "mcp-restart": {
          const result = await rpc("mcp_live", { ...sessionArgs(), server: data.name });
          if (action === "mcp-restart") toast(t(result.probe ? "mcpChecking" : "mcpRestarting"));
          return true;
        }
        case "mcp-edit": {
          if (mcpEditing === data.name && $("#mcp-config-editor")?.open) {
            closeServerForm();
            return true;
          }
          const config = await rpc("mcp_config", { action: "get", name: data.name });
          mcpEditing = data.name;
          const summary = $("#mcp-config-editor > summary");
          if (summary) summary.innerHTML = icon("edit") + escape(t("mcpEditing").replace("{name}", data.name));
          $("#mcp-config-editor").open = true;
          $("#mcp-name").value = data.name;
          const transport = $("#mcp-transport");
          transport.value = config.transport || "stdio";
          $("#mcp-command").value = config.command || "";
          $("#mcp-arguments").value = (config.args || []).join("\n");
          $("#mcp-env").value = JSON.stringify(config.env || {}, null, 2);
          $("#mcp-url").value = config.url || "";
          $("#mcp-headers").value = JSON.stringify(config.headers || {}, null, 2);
          InlineSelect.refresh(transport);
          transportChanged();
          $("#mcp-config-editor").scrollIntoView({ block: "nearest" });
          $("#mcp-name").focus();
          return true;
        }
        case "mcp-cancel":
          closeServerForm();
          return true;
        case "mcp-save":
        case "mcp-remove":
        case "mcp-restore": {
          captureSettings();
          const saving = action === "mcp-save";
          const name = saving ? value("mcp-name").trim() : data.name;
          let config;
          if (saving) {
            const transport = value("mcp-transport");
            config = transport === "stdio"
              ? { transport, command: value("mcp-command").trim(), args: value("mcp-arguments").split(/\r?\n/).filter(line => line !== ""),
                  env: JSON.parse(value("mcp-env") || "{}") }
              : { transport, url: value("mcp-url").trim(), headers: JSON.parse(value("mcp-headers") || "{}") };
          }
          state.catalog = await rpc("mcp_config", { action: action.replace("mcp-", ""), name, config });
          if (action === "mcp-remove") state.settingsDraft.mcp_enabled = state.settingsDraft.mcp_enabled.filter(server => server !== name);
          if (saving && !state.settingsDraft.mcp_enabled.includes(name)) state.settingsDraft.mcp_enabled.push(name);
          if (saving || name === mcpEditing) mcpEditing = "";
          renderSettings();
          if (saving) await rpc("mcp_live", { server: name });
          return true;
        }
        case "mcp-import": {
          captureSettings();
          state.catalog = await rpc("mcp_import", { text: value("mcp-json") });
          state.settingsDraft.mcp_enabled = [...state.settings.mcp_enabled];
          renderSettings();
          await rpc("mcp_live", sessionArgs());
          return true;
        }
        case "mcp-rule-save":
        case "mcp-rule-remove": {
          captureSettings();
          const rules = state.settingsDraft.mcp_approvals ||= [];
          if (action === "mcp-rule-remove") rules.splice(Number(data.index), 1);
          else {
            const args = value("rule-args").trim();
            rules.push({ server: value("rule-server").trim(), tool: value("rule-tool").trim(), args: args ? JSON.parse(args) : null });
          }
          renderSettings();
          return true;
        }
        case "rule-add":
          addPermissionRule(data.list);
          return true;
        case "rule-remove":
          captureSettings();
          state.settingsDraft[data.list].splice(Number(data.index), 1);
          renderSettings();
          return true;
        default:
          return false;
      }
    }

    function input(event) {
      if (event.target.id === "import-search") importRows(event.target.value);
      if (event.target.id === "note-search") notes(event.target.value).catch(error => toast(error.message, true));
      if (event.target.id === "tool-search") {
        const query = event.target.value.trim().toLowerCase();
        for (const row of document.querySelectorAll(".tool-row")) row.hidden = !row.dataset.name.includes(query);
      }
    }
    function changed(event) {
      const target = event.target;
      if (target.id === "instructions-enabled")
        rpc("save_settings", { project_instructions: target.checked }).then(settings => { state.settings = settings; })
          .catch(error => toast(error.message, true));
      if (target.dataset.ruleTool && state.settingsDraft) {
        const rules = state.settingsDraft.mcp_approvals ||= [];
        const server = target.dataset.ruleServer;
        const tool = target.dataset.ruleTool;
        const index = ruleIndex(server, tool);
        if (tool !== "*" && ruleIndex(server, "*") >= 0) {
          const except = exceptIndex(server, tool);
          if (target.checked && except >= 0) rules.splice(except, 1);
          if (!target.checked && except < 0) {
            if (index >= 0) rules.splice(index, 1);
            rules.push({ server, tool, args: null, ask: true });
          }
          return;
        }
        if (target.checked && index < 0) rules.push({ server, tool, args: null });
        if (!target.checked && index >= 0) rules.splice(index, 1);
        if (tool === "*") {
          // Exceptions mean nothing without allow-all.
          if (!target.checked)
            for (let i = rules.length - 1; i >= 0; i--) if (rules[i].ask && rules[i].server === server) rules.splice(i, 1);
          refreshToolPages();
        }
      }
    }
    function enter(event) {
      const key = event.target.dataset?.ruleInput;
      if (key) addPermissionRule(key);
      return !!key;
    }
    return { handle, mcpSettings, builtins, shortcutSettings, shortcut, shortcutOf, shortcutsOf, shortcutList, updateShortcutLabels, transportChanged, button,
      permissionRules, refreshToolPages, toolEvent, settingsOpened, input, changed, enter };
  }};
})();
