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
    "next-waiting": ["F8", "shortcutNextWaiting"],
    // While a card waits and nothing is written (app.js, cardButton); otherwise these keys do what they always do.
    approve: ["Ctrl+Enter", "shortcutApprove"], refuse: ["Ctrl+Backspace", "shortcutRefuse"],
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
    left: { new: "Alt+1", search: "Alt+2", palette: "Alt+3", settings: "Alt+4", send: "Alt+S", stop: "Alt+X", approve: "Alt+R", refuse: "Alt+C", "next-waiting": "Alt+V", "message-previous": "Alt+T", "message-next": "Alt+G" },
    right: { sidebar: "Ctrl+I", details: "Ctrl+O", terminal: "Ctrl+J", help: "Ctrl+L", "tab-previous": "Ctrl+PageUp", "tab-next": "Ctrl+PageDown",
      "message-previous": "Ctrl+ArrowUp", "message-next": "Ctrl+ArrowDown" },
  };
  // What sends in most programs sends here too, whichever key was chosen for it.
  const ALSO = { send: "Ctrl+Enter" };
  // They may have the keys of something else: a card that waits comes first.
  const ON_A_CARD = ["approve", "refuse"];
  return { KEYS, HANDS, create(host) {
    const { state, rpc, t, escape, icon, plural, fileSize, closeModal, renderSettings, captureSettings, newSession, showSession, ask, engineRpc,
      toast, saveDraft, selectSession, renderSidebar, renderProject, basename, folderName, dateLabel, setPrompt, closePopover,
      formatNumber, refreshDetails, updateSummary, afterPress } = host;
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
    let workspaceDraft, workspaceWas = "";
    let cliSessions = [];
    let probeRequested = false;

    function dialog(title, body, footer = "", className = "") {
      closeModal();
      $("#modal-root").innerHTML = `<div class="modal-overlay"><section class="modal compact-modal ${className}" role="dialog" aria-modal="true" aria-labelledby="window-title"><header class="modal-header"><h2 id="window-title">${escape(t(title))}</h2><button class="icon-button" data-action="close-modal" aria-label="${escape(t("close"))}">${icon("close")}</button></header><div class="compact-modal-body">${body}</div>${footer ? `<footer class="settings-footer">${footer}</footer>` : ""}</section></div>`;
      for (const area of document.querySelectorAll("#modal-root [data-code-field]")) host.codeField(area);
      ($("#modal-root input:not([type=checkbox]), #modal-root textarea") || $("#modal-root button"))?.focus();
      // Esc, the cross or a click beside it asks before what is typed is thrown away; what stood there is nothing typed.
      const fields = [...document.querySelectorAll("#modal-root input:not([type=checkbox], .search-input), #modal-root textarea")].map(node => [node, node.value]);
      $("#modal-root .modal").unsaved = () => fields.some(([node, was]) => node.value !== was);
    }
    // A question before something goes for good, over the window it was asked from (the trash), which
    // stays open under it; Cancel or Esc changes nothing.
    async function confirm(title, description, action, data, more = "") {
      if (await ask({ title: t(title), text: [t(description), more].filter(Boolean).join(" "), yes: t(title) })) await handle(action, data);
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
        `<div class="trash-row"><span>${icon("chat")}</span><span class="trash-title"><strong>${escape(row.title || t("untitled"))}</strong><small>${escape(Way.dots(folderName(row.project), row.branch ? "⎇ " + row.branch : "", `${t("trashDeleted")} ${inlineDate(row.deleted)}`, plural("messagesCount", row.messages)))}</small></span>` +
        `${button("trash-restore", "trashRestore", attr("id", row.id))}${button("trash-purge", "trashDeleteForever", attr("id", row.id), "danger")}</div>`).join("");
      const backups = trashView.backups.map(row => {
        const found = backupFound.get(row.name);
        const list = !found ? "" : found.length
          ? found.map(chat => `<div class="trash-row"><span>${icon("chat")}</span><span class="trash-title"><strong>${escape(chat.title || t("untitled"))}</strong><small>${escape(Way.dots(folderName(chat.project), dateLabel(chat.updated), plural("messagesCount", chat.messages)))}</small></span>${button("backup-restore", "trashRestore", attr("name", row.name) + " " + attr("id", chat.id))}</div>`).join("")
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
      $("#modal-root .modal").unsaved = () => JSON.stringify([value("workspace-name"), workspaceDraft.folders]) !== workspaceWas; // drawn anew with every folder
    }

    /* Import -------------------------------------------------------------------- */
    function importRows(query = "") {
      const needle = query.trim().toLowerCase();
      const rows = cliSessions.filter(row => !needle || (row.title + " " + row.project).toLowerCase().includes(needle)).slice(0, 80);
      $("#import-list").innerHTML = rows.map(row =>
        `<button class="import-row" data-action="import-cli" ${attr("id", row.id)} ${attr("imported", row.imported)}>${icon("terminal")}<span><strong>${escape(row.title)}</strong><small>${escape(Way.dots(basename(row.project), dateLabel(row.modified * 1000), plural("turns", row.turns), plural("toolCalls", row.tools)))}</small></span>${row.imported ? `<em>${escape(t("imported"))}</em>` : icon("arrow-up-right")}</button>`).join("") ||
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

    /* Shortcuts ----------------------------------------------------------------- */
    const keys = KEYS;
    // The other keys of an action: the one for one hand, and what everybody presses. A key the user gave to something stays that.
    const others = (action, { one_hand_keys, shortcuts, own_shortcuts } = state.settings) => [HANDS[one_hand_keys]?.[action], ALSO[action]].filter((key) =>
      key && !Object.keys(keys).some((other) => !ON_A_CARD.includes(other) && (shortcuts?.[other] ?? keys[other][0]) === key) && !own_shortcuts?.some((row) => row.keys === key));
    // On a Mac, ⌘ does what Ctrl does elsewhere (⌘N, ⌘K, ⌘,), and the keys are shown as a Mac shows them.
    const mac = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent || "");
    const keyText = (text) => mac ? text.replace(/Ctrl\+/g, "⌘").replace(/Alt\+/g, "⌥").replace(/Shift\+/g, "⇧").replace(/Meta\+/g, "⌃") : text;
    // A key as it reads: "Ctrl+," rather than "Ctrl+Comma", the arrows as arrows, a Mac's own signs.
    const SIGNS = { Comma: ",", Period: ".", Slash: "/", Backslash: "\\", Semicolon: ";", Quote: "'", Backquote: "`", Minus: "-", Equal: "=", BracketLeft: "[", BracketRight: "]",
      ArrowUp: "↑", ArrowDown: "↓", ArrowLeft: "←", ArrowRight: "→" };
    const keyName = (text) => keyText(String(text || "").replace(/[A-Z]\w+$/, (key) => SIGNS[key] || key.replace(/^Numpad/, "Num ")));
    const shortcutOf = (action) => keyName(state.settings.shortcuts?.[action] ?? keys[action]?.[0] ?? "");
    const shortcutsOf = (action, every = true) => [shortcutOf(action), ...others(action).filter((key) => every || key !== ALSO[action]).map(keyName)].filter(Boolean).join(" / ");
    // The app's key of an action (both: with the second one), or the user's own when the app's was given away.
    const keyOf = (action, both = false) => (both ? shortcutsOf : shortcutOf)(action) || keyName(host.ownKeyFor(action));
    // Which of the app's own actions has a press (action: none when it is a second key of theirs, for one hand, and goes by itself);
    // firm: it cannot be left without its key.
    const keyOwner = (press, values = state.settingsDraft || state.settings) => {
      if (!press) return null;
      const names = Object.keys(keys).filter((name) => !ON_A_CARD.includes(name)), action = names.find((name) => (values.shortcuts?.[name] ?? keys[name][0]) === press) || "";
      const found = action || names.find((name) => others(name, values).includes(press));
      if (found) return { action, label: t(keys[found][1]), firm: action === "send" };
      if (press === "Ctrl+F") return { action: "", label: t("sheetSettingsSearch"), firm: true };
      return values.screen_key === press ? { action: "", label: t("screenAsk"), firm: true } : null; // it works in every program
    };
    const usualKey = (action) => keys[action]?.[0] || "";
    // What a key does in this window, by its name, or nothing.
    const keyTaken = (press) => keyOwner(press, { ...(state.settingsDraft || state.settings), screen_key: "" })?.label || host.ownKey(press);
    // For the sheet (F1): every key that can be changed, as it is now.
    const shortcutList = () => Object.entries(keys).map(([action, [, label]]) => [shortcutsOf(action), t(label)]);
    /* A press by the keys and the places they lie at, whatever the layout writes there: "Ctrl+Alt+K"; null for a modifier alone. */
    function pressed(event) {
      if (event.isComposing) return null;
      const code = event.code?.replace(/^Key|^Digit/g, "") || event.key;
      if (/^(Control|Shift|Alt|Meta)(Left|Right)?$/.test(code)) return null;
      // A Mac's ⌘ counts as Ctrl, and its Control key as Meta (Ctrl+Tab stays Control+Tab there).
      const command = mac ? event.metaKey || (event.ctrlKey && code === "Tab") : event.ctrlKey;
      const other = mac ? event.ctrlKey && code !== "Tab" : event.metaKey;
      return [command && "Ctrl", event.altKey && "Alt", event.shiftKey && "Shift",
        other && "Meta", code].filter(Boolean).join("+");
    }
    function shortcut(event) {
      const press = pressed(event)?.replace("NumpadEnter", "Enter");
      if (!press) return null;
      const capture = event.target.closest?.("[data-shortcut]");
      if (capture) {
        event.preventDefault();
        if (event.repeat || ["Escape", "Tab"].includes(press)) return null;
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
      const action = Object.keys(keys).find(action => !ON_A_CARD.includes(action) && (state.settings.shortcuts?.[action] ?? keys[action][0]) === press) ||
        Object.keys(keys).find(action => !ON_A_CARD.includes(action) && others(action).includes(press)) || null;
      if (!event.repeat) return action;
      // Held down, a key does its work once, and what the browser has on the same keys (its print window) stays away all the same.
      if (action === "send" ? CodeBlocks.whole(event.target).matches?.("#prompt, #split-prompt, [data-subagent-prompt]") : action && !/^(message|tab)-/.test(action)) event.preventDefault();
      return null;
    }
    /* "approve" or "refuse", when these are their keys. */
    function cardKey(event) {
      const press = event.target.closest?.("[data-shortcut]") ? null : pressed(event)?.replace("NumpadEnter", "Enter");
      return press && ON_A_CARD.find((action) => (state.settings.shortcuts?.[action] ?? keys[action][0]) === press || others(action).includes(press));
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
      const near = ON_A_CARD.includes(action); // "allow" may be the key that sends, and not the one that denies
      const taken = Object.keys(keys).find(name => name !== action && ON_A_CARD.includes(name) === near && (draft[name] ?? keys[name][0]) === press);
      const other = taken ? t(keys[taken][1]) : near ? "" : host.ownKey(press);
      shortcutError(action, other ? t("shortcutTakenBy").replace("{name}", other) : "");
      if (other) return;
      if (press === keys[action][0]) delete draft[action];
      else draft[action] = press;
      state.settingsTouched = true;
      const input = document.getElementById("shortcut-" + action);
      input.value = keyName(press);
      input.closest(".shortcut-field").querySelector(".setting-changed").hidden = !draft[action];
      for (const name of Object.keys(keys)) { // what is given to one action another one has no more
        const line = document.getElementById("shortcut-also-" + name);
        line.textContent = alsoText(name);
        line.hidden = !line.textContent;
      }
    }
    /* "or Ctrl+Enter", under the field of an action with other keys. */
    function alsoText(action) {
      const also = others(action, state.settingsDraft).map(keyName).join(" / ");
      return also && t("shortcutAlso").replace("{key}", also);
    }
    // Each key a field like every other setting's, its name found by the settings search.
    function shortcutSettings(hands) {
      const changed = (action, fallback) => (state.settingsDraft.shortcuts[action] ?? fallback) !== fallback;
      return `<p class="settings-description">${escape(t("shortcutsPageHelp"))}</p>${hands}` + Object.entries(keys).map(([action, [fallback, label]]) => {
        const also = alsoText(action);
        return `<div class="setting-field shortcut-field"><label for="shortcut-${action}"><span data-label>${escape(t(label))}</span></label>` +
          `<span class="setting-changed"${changed(action, fallback) ? "" : " hidden"}><em>${escape(t("settingChanged"))}</em><button type="button" class="link-button" data-action="shortcut-default" data-key="${action}" title="${escape(t("settingDefaultIs").replace("{value}", keyName(fallback)))}">${icon("restore")}${escape(t("settingReset"))}</button></span>` +
          `<input id="shortcut-${action}" readonly data-shortcut="${action}" value="${escape(keyName(state.settingsDraft.shortcuts[action] ?? fallback))}" placeholder="${escape(t("shortcutCapture"))}" aria-describedby="shortcut-also-${action}">` +
          `<small class="shortcut-second" id="shortcut-also-${action}"${also ? "" : " hidden"}>${escape(also)}</small><small class="field-error" id="shortcut-error-${action}" role="alert" hidden></small></div>`;
      }).join("") +
        button("shortcut-reset", "shortcutReset");
    }
    function updateShortcutLabels() {
      const labels = { new: '[data-action="new"] kbd', search: '[data-action="search"] kbd', settings: '[data-action="settings"] kbd' };
      for (const [key, selector] of Object.entries(labels)) {
        const target = $(selector);
        if (target) target.hidden = !(target.textContent = keyOf(key));
      }
      for (const [key, selector] of [["sidebar", "[data-action=toggle-sidebar]"], ["details", "[data-action=toggle-details]"], ["send", "#send-button"]]) {
        const target = $(selector);
        if (target) target.title = keyOf(key);
      }
    }

    /* Tools --------------------------------------------------------------------- */
    const toolList = () => state.current?.tool_catalog?.builtins?.length ? state.current.tool_catalog.builtins : state.catalog.tools?.builtins || [];
    function toolRow(tool) {
      const disabled = state.settingsDraft.disabled_tools || [];
      const tag = tool.read_only ? "toolRead" : tool.destructive ? "toolWrite" : "";
      return `<div class="catalog-item tool-row"${unlike(tool) ? " hidden" : ""} data-name="${escape((tool.name + " " + tool.description).toLowerCase())}">${icon("terminal")}<div><strong>${escape(tool.name)}${tag ? `<em class="tool-tag ${tool.destructive ? "write" : ""}">${escape(t(tag))}</em>` : ""}</strong><small>${escape(tool.description)}</small></div><input class="switch" type="checkbox" data-builtin="${escape(tool.name)}" aria-label="${escape(tool.name)}" ${disabled.includes(tool.name) ? "" : "checked"}></div>`;
    }
    function builtins() {
      const tools = toolList();
      const off = (state.settingsDraft.disabled_tools || []).filter(name => tools.some(tool => tool.name === name)).length;
      const head = `<p class="settings-description">${escape(t("toolsHint"))}</p><div class="settings-toolbar"><input class="search-input" id="tool-search" value="${escape(toolQuery)}" placeholder="${escape(t("toolSearch"))}" autocomplete="off"><button class="btn" data-action="tools-refresh" ${state.catalog.probing ? "disabled" : ""}>${icon("refresh")}${escape(t(state.catalog.probing ? "toolsLoading" : "toolsRefresh"))}</button></div>`;
      if (!tools.length)
        return head + `<div class="panel-empty">${state.catalog.probing ? '<span class="spinner"></span>' : icon("terminal")}<strong>${escape(t(state.catalog.probing ? "toolsLoading" : "toolsEmpty"))}</strong><p>${escape(t("toolsEmptyHelp"))}</p></div>`;
      const groups = [["toolGroupRead", tools.filter(tool => tool.read_only)], ["toolGroupWrite", tools.filter(tool => tool.destructive)],
        ["toolGroupOther", tools.filter(tool => !tool.read_only && !tool.destructive)]];
      return head + `<div class="inline-status">${escape(t("toolsEnabled"))} ${Way.ltr(`${formatNumber(tools.length - off)} / ${formatNumber(tools.length)}`)}</div>` +
        groups.filter(([, rows]) => rows.length).map(([label, rows]) =>
          `<h4>${escape(t(label))}</h4><div class="catalog-list">${rows.map(toolRow).join("")}</div>`).join("");
    }

    /* MCP ----------------------------------------------------------------------- */
    const mcpForm = McpForm.create({ t, escape, icon });
    const userRules = Rules.create({ state, rpc, t, escape, icon, ask, captureSettings, redraw: () => redrawKept(), projectArgs: host.projectArgs, toggle: host.toggle, folderName });
    let json = ""; // servers pasted and not added yet
    /* The servers in the pasted JSON given to the app; false when it cannot be read, said at its field. */
    async function importServers(page = () => {}) {
      const before = state.settings.mcp_enabled || [];
      try {
        const { permits, ...catalog } = await rpc("mcp_import", { text: json, draft: userRules.named() });
        state.catalog = catalog;
        Object.assign(state.settingsDraft, permits);
      } catch (error) {
        page();
        formWrong(error);
        return false;
      }
      // Those added are on; the switches moved here and not saved stay as they are.
      const draft = state.settingsDraft, fresh = (state.settings.mcp_enabled || []).filter(name => !before.includes(name));
      draft.mcp_enabled = [...new Set([...draft.mcp_enabled, ...fresh])];
      json = "";
      if ($("#mcp-json")) $("#mcp-json").value = "";
      redrawKept();
      rpc("mcp_live", sessionArgs()).catch(error => toast(error.message, true));
      return true;
    }
    function importForm() {
      return `<details class="settings-disclosure settings-add" data-keep="json"><summary>${icon("code")}${escape(t("mcpPaste"))}</summary>
        <p class="settings-description">${escape(t("mcpPasteHelp"))}</p>
        ${field("mcp-json", "mcpJson", json, true, 'placeholder=\'{"mcpServers": {"name": {"command": "python", "args": ["server.py"]}}}\'')}
        <div class="form-actions">${button("mcp-import", "mcpImport", "", "primary")}</div></details>`;
    }
    function transportChanged() {
      const stdio = $("#mcp-transport")?.value === "stdio";
      if (!$("#mcp-stdio")) return;
      $("#mcp-stdio").hidden = !stdio;
      $("#mcp-http").hidden = stdio;
    }
    /* Under the field of the form that is not right, whoever found it: the form itself or the app. */
    function formWrong(error) {
      const place = error instanceof McpForm.Wrong ? error.field : error.wrong?.field;
      const node = place && ($("#mcp-" + place) || $(`[data-pair="name"][data-kind="${place}"]`));
      if (!node) throw error instanceof McpForm.Wrong ? new Error(t(error.key)) : error;
      FieldWrong.show(node, error instanceof McpForm.Wrong ? t(error.key) : error.message);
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
      const trouble = server.coming && state.catalog.own_servers?.trouble;
      const status = trouble ? "missing" : server.coming ? "installing" : current?.status || "unknown";
      const label = status === "ready" ? plural("toolCount", tools.length) : t("mcpStatus_" + status) === "mcpStatus_" + status ? status : t("mcpStatus_" + status);
      const rows = tools.map(tool =>
        `<div class="mcp-tool-row"><span><code>${escape(tool.name)}</code>${tool.description ? `<small>${escape(tool.description)}</small>` : ""}</span><input type="checkbox" data-rule-server="${escape(server.name)}" data-rule-tool="${escape(tool.name)}" ${(everything ? exceptIndex(server.name, tool.name) < 0 : ruleIndex(server.name, tool.name) >= 0) ? "checked" : ""} aria-label="${escape(t("mcpNoAsk"))}: ${escape(tool.name)}"></div>`).join("");
      return `<article class="mcp-server"><header>${icon("plug")}<div><strong>${escape(server.name)}</strong><small><i class="mcp-dot ${escape(status)}"></i>${escape(label)} · ${escape(server.owned ? t("mcpOwned") : server.bundled ? t("mcpBundled") : server.transport || "stdio")}</small></div>` +
        `<span class="inline-actions">${iconButton("mcp-restart", "refresh", "mcpRestart", attrs)}${server.owned ? "" : iconButton("mcp-edit", "edit", "mcpEdit", attrs) + iconButton("mcp-remove", "trash", "mcpRemove", attrs)}</span>` +
        `${server.owned ? "" : `<input class="switch" type="checkbox" data-mcp="${escape(server.name)}" ${state.settingsDraft.mcp_enabled.includes(server.name) ? "checked" : ""} aria-label="${escape(server.name)}">`}</header>` +
        (current?.error ? `<div class="mcp-error"><strong>${escape(t("mcpNotStarted"))}</strong> ${escape(t(/^It timed out\b/.test(current.error) ? "mcpTakesLong" : server.transport && server.transport !== "stdio" ? "mcpCheckAddress" : "mcpCheckCommand"))}<code>${escape(current.error)}</code>` +
          `<div class="form-actions">${server.owned ? "" : button("mcp-edit", "mcpSetUp", attrs)}${button("mcp-restart", "mcpStartAgain", attrs)}</div></div>` : "") +
        (trouble ? `<div class="mcp-error"><strong>${escape(t("mcpNotInstalled"))}</strong><code>${escape(trouble)}</code><div class="form-actions">${button("own-servers-again", "mcpInstallAgain")}</div></div>` : "") +
        (tools.length
          ? `<details class="mcp-tool-list" data-keep="${escape("tools-" + server.name)}"><summary>${escape(t("mcpTools"))} · ${formatNumber(tools.length)}</summary><div class="mcp-tool-row all"><span>${escape(t("mcpAllowAll"))}${everything ? `<small>${escape(t("mcpAllowAllHint"))}</small>` : ""}</span><input type="checkbox" data-rule-server="${escape(server.name)}" data-rule-tool="*" ${everything ? "checked" : ""} aria-label="${escape(t("mcpAllowAll"))}"></div><div class="mcp-tool-head"><span>${escape(t("mcpTool"))}</span><span>${escape(t("mcpNoAsk"))}</span></div><div class="mcp-tool-rows">${rows}</div></details>`
          : current?.error || server.coming ? "" : `<button class="mcp-tools-load" data-action="mcp-load" data-then="${escape(`[data-keep="${CSS.escape("tools-" + server.name)}"] > summary`)}" ${attrs} ${state.catalog.probing ? "disabled" : ""}>${escape(t(state.catalog.probing ? "toolsLoading" : "mcpLoadTools"))}</button>`) +
        `</article>`;
    }
    function mcpSettings() {
      const draft = state.settingsDraft;
      const owned = (state.current?.tool_catalog?.mcp || []).filter(row => row.owned);
      return `<div class="settings-toolbar"><span class="inline-status">${escape(t("mcpSelected"))} <span id="mcp-selected">${draft.mcp_enabled.length}</span></span>
        <button class="btn" data-action="tools-refresh" ${state.catalog.probing ? "disabled" : ""}>${icon("refresh")}${escape(t(state.catalog.probing ? "toolsLoading" : "toolsRefresh"))}</button></div>
        ${state.current?.mcp_state ? `<p class="notice-block">${escape(state.current.mcp_state)}</p>` : ""}${renamedLook()}
        <div class="mcp-list">${state.catalog.mcp.map(serverCard).join("")}</div>
        ${owned.length ? `<h4>${escape(t("mcpOwnedTitle"))}</h4><div class="mcp-list">${owned.map(row => serverCard({ ...row, owned: true })).join("")}</div>` : ""}
        <div class="settings-adds">${mcpForm.markup()}${importForm()}</div>
        ${(state.catalog.removed_mcp || []).length ? `<h4>${escape(t("mcpRemovedTitle"))}</h4><p class="settings-description">${escape(t("mcpRemovedHelp"))}</p>
          <div class="rule-list">${state.catalog.removed_mcp.map(name =>
            `<div class="rule-row"><code>${escape(name)}</code>${button("mcp-restore", "mcpRestore", attr("name", name), "small")}</div>`).join("")}</div>` : ""}
        ${userRules.mcpRules()}`;
    }

    /* The page drawn anew from the draft, what was typed captured before it, with its open disclosures and
       the scroll position as they were. */
    function redrawKept() {
      const main = $("#settings-main");
      const top = main.scrollTop;
      const open = new Set([...main.querySelectorAll("details[open][data-keep]")].map(node => node.dataset.keep));
      renderSettings();
      // The server's form says itself whether it is open: a saved one closes.
      for (const node of main.querySelectorAll('details[data-keep]:not([data-keep="editor"])')) node.open = open.has(node.dataset.keep);
      main.scrollTop = top;
    }
    /* The same when a background result arrives: at once, or when the user leaves the field they are typing in. */
    let late = false;
    function refreshToolPages() {
      late = false;
      if (!state.settingsDraft || !["mcp", "builtins", "permissions", "hooks"].includes(state.settingsTab)) return;
      const field = document.activeElement, search = field?.id === "tool-search" ? [field.selectionStart, field.selectionEnd] : null;
      if (!search && field?.matches("#settings-main input:not([type=checkbox]), #settings-main textarea")) {
        late = true;
        return;
      }
      captureSettings();
      redrawKept();
      if (!search) return;
      $("#tool-search")?.focus({ preventScroll: true });
      $("#tool-search")?.setSelectionRange(...search);
    }
    document.addEventListener("focusout", event => { if (late && event.target.closest?.("#settings-main")) afterPress(refreshToolPages); });
    let toolQuery = "";
    const unlike = tool => !(tool.name + " " + tool.description).toLowerCase().includes(toolQuery.trim().toLowerCase());
    /* What a server of the app's own runs on has come, or did not. */
    async function ownServers() {
      state.catalog = await rpc("catalog");
      refreshToolPages();
    }
    function toolEvent(event) {
      if (event.type === "own_servers") return ownServers().catch(() => {});
      if (event.type === "tools") state.catalog.tools = event.payload;
      if (event.type === "probe") state.catalog.probing = event.payload;
      if (event.type === "probe_error") toast(event.payload, true);
      refreshToolPages();
      if (event.type === "probe" && state.settingsDraft && ["mcp", "builtins", "hooks", "permissions"].includes(state.settingsTab)) sayTools(event.payload);
    }
    /* That the tools are asked for, and what came of it: the servers that did not start, the tools of the rest. */
    function sayTools(asking) {
      const servers = state.catalog.mcp.map(server => ({ name: server.name, now: serverState(server.name) })), failed = servers.filter(server => server.now?.error);
      Access.say(asking ? t("toolsLoading") : [...failed.map(server => `${server.name}: ${t("mcpNotStarted")}`),
        plural("toolCount", toolList().length + servers.reduce((sum, server) => sum + normalized(server.now?.tools).length, 0))].join(" "));
    }
    function settingsOpened(tab) {
      if (tab === "builtins" && !toolList().length && !state.catalog.probing && !probeRequested) {
        probeRequested = true;
        rpc("mcp_live", sessionArgs()).catch(error => toast(error.message, true));
      }
    }

    /* What is written about a server that got another name and could not be told for certain: named here until the
       user has put it right or closed the window. */
    let look = null; // {was, name, rows, held}
    function renamedLook() {
      const draft = state.settingsDraft;
      const rows = (look?.rows || []).filter(({ list, text }) => (draft[list] || []).some(row => (list === "hooks" ? row.match : row) === text));
      if (!rows.length) return "";
      const label = { permission_allow: "ruleAllow", permission_ask: "ruleAsk", permission_deny: "ruleDeny" };
      return `<div class="notice-block" id="mcp-renamed" role="status">${escape(t("mcpRenamedLook").replace("{was}", () => look.was).replace("{name}", () => look.name))}<div class="rule-list">` +
        rows.map(({ list, text }) => `<div class="rule-row"><code>${escape(text)}</code><small>${escape(list === "hooks" ? draft.hooks.find(row => row.match === text).command : t(label[list]))}</small><span class="inline-actions">` +
          button("settings-tab", list === "hooks" ? "hooks" : "permissions", attr("tab", list === "hooks" ? "hooks" : "permissions"), "small") + `</span></div>`).join("") + `</div></div>`;
    }

    /* The server in the form given to the app; false when something in it is not right, said at its field.
       page: brings its page up first when another one is shown. */
    async function saveServer(page = () => {}) {
      try {
        const was = mcpForm.editing(), { name, config } = mcpForm.config(state.catalog.mcp.map(server => server.name));
        const { renamed, permits, ...catalog } = await rpc("mcp_config", { action: "save", name, config, draft: userRules.named(), ...(was && was !== name ? { was } : {}) });
        Object.assign(state.settingsDraft, permits);
        state.catalog = catalog;
        if (renamed) {
          userRules.renamed(was, name, renamed.draft);
          look = { was, name, rows: renamed.look, held: renamed.look.length > 0 };
        }
        else if (!was && !state.settingsDraft.mcp_enabled.includes(name)) state.settingsDraft.mcp_enabled.push(name);
        mcpForm.reset();
        redrawKept();
        if (renamed) $("#mcp-renamed")?.scrollIntoView({ block: "nearest" });
        rpc("mcp_live", { server: name }).catch(error => toast(error.message, true));
        return true;
      } catch (error) {
        page();
        formWrong(error);
        return false;
      }
    }

    async function handle(action, data, node) {
      switch (action) {
        case "workspace-edit": {
          closePopover();
          const space = state.settings.workspaces?.find(item => item.id === data.id);
          workspaceDraft = space ? { ...space, folders: [...space.folders] } : { name: "", folders: [] };
          workspaceWas = JSON.stringify([workspaceDraft.name, workspaceDraft.folders]);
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
          dialog("rename", field("session-name", "workspaceName", session.title) +
            field("session-description", "sessionDescription", session.description || "", true),
            `<span></span><div>${button("close-modal", "cancel")}${button("session-save", "save", attr("id", session.id), "primary")}</div>`);
          return true;
        }
        case "session-save":
          // A title left as it was is not the user's own: the model may still name the chat.
          state.sessions = await rpc("session_action", { id: data.id, action: "rename", description: value("session-description"),
            ...($("#session-name").value !== $("#session-name").defaultValue && { title: value("session-name") }) });
          closeModal();
          return true;
        case "session-delete": {
          closePopover();
          const id = data.id || state.current.id, branch = (state.sessions.find((row) => row.id === id) || state.current)?.worktree?.branch;
          await confirm("deleteSession", "deleteSessionConfirm", "session-delete-confirm", { id },
            [branch && t("deleteSessionBranch").replace("{branch}", () => Way.apart(branch)), host.stopsWith([id])].filter(Boolean).join(" "));
          return true;
        }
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
        case "trash-empty": {
          const one = action === "trash-purge", id = one ? data.id : "", title = one ? "trashDeleteForever" : "trashEmptyAll";
          node.disabled = true;
          const work = await rpc("trash_work", { id }).finally(() => { node.disabled = false; });
          if (!work.length) {
            await confirm(title, title + "Confirm", "trash-purge-confirm", { id });
            return true;
          }
          // Work that is on the chats' own branches and nowhere else: named, and theirs to keep.
          const some = (names) => names.slice(0, 4).map((name) => Way.apart(name)).join(", ") + (names.length > 4 ? " " + t("watchMore").replace("{n}", names.length - 4) : "");
          const own = work.filter((row) => row.commits || row.loose), unseen = work.flatMap((row) => row.hidden || []);
          const said = await ask({ title: t(title), text: [t(title + "Confirm"),
            own.length && t("trashWork").replace("{branches}", () => some(own.map((row) => `${row.branch} (${row.project})`))),
            unseen.length && t("trashHidden").replace("{files}", () => some(unseen))].filter(Boolean).join(" "),
            yes: t(own.length ? "trashWorkDrop" : title), other: own.length ? t("trashWorkKeep") : "" });
          if (said) await handle("trash-purge-confirm", { id, work: said === "other" ? "keep" : "drop" });
          return true;
        }
        case "trash-purge-confirm":
          await trashDialog(await rpc("trash_purge", { id: data.id || "", work: data.work || "keep" }));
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
          const reword = host.reword(message); // a request whose lines are known can be reworded where it stands (layers.js)
          dialog("messageEdit", `<p class="settings-description">${escape(t(assistant ? "messageEditAssistant" : reword ? "messageEditRequest" : "messageEditUser"))}</p>` +
            `<textarea id="message-edit-text" class="tall prose"${assistant ? "" : " data-code-field"} aria-label="${escape(t("messageEdit"))}">${escape(text)}</textarea>`,
            `<span></span><div>${button("close-modal", "cancel")}${button("message-save", "save", attr("id", data.id), assistant ? "primary" : "")}${assistant ? "" : button("message-resend", "messageResend", attr("id", data.id), reword ? "" : "primary") + reword}</div>`, "wide-modal");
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
            // All of the file or none: saved from here, what the window did not show was gone.
            (file.large ? `<p class="notice-block">${escape(t("instructionsLarge").replace("{size}", fileSize(file.large)).replace("{limit}", formatNumber(file.limit)))}</p>`
              : field("instructions-text", "projectInstructions", file.content, true, `class="tall" spellcheck="false" placeholder="${escape(t("instructionsExample"))}"`) +
                (file.content.length > file.limit ? `<p class="settings-description">${escape(t("instructionsLong").replace("{count}", formatNumber(file.content.length)).replace("{limit}", formatNumber(file.limit)))}</p>` : "")),
            `<span></span><div>${file.large ? button("close-modal", "close") : button("instructions-draft", "instructionsDraft") + button("instructions-save", "save", attr("state", file.state || ""), "primary")}</div>`, "wide-modal");
          return true;
        }
        case "instructions-draft":
          closeModal();
          setPrompt(t.plain("instructionsPrompt"));
          return true;
        case "instructions-save":
          await rpc("instructions", { ...sessionArgs(), text: value("instructions-text"), state: data.state });
          closeModal();
          toast(t(state.settings.project_instructions ? "saved" : "instructionsSavedOff"));
          return true;
        case "shortcut-default":
          setShortcut(data.key, keys[data.key][0]);
          return true;
        case "shortcut-reset":
          captureSettings();
          // A key given to something of the user's own stays that.
          state.settingsDraft.shortcuts = Object.fromEntries(Object.entries(keys).filter(([, [usual]]) => host.ownKey(usual)).map(([name]) => [name, ""]));
          renderSettings();
          return true;
        case "tools-refresh":
          await rpc("mcp_live", sessionArgs());
          return true;
        case "own-servers-again":
          await rpc("own_servers_again");
          return true;
        case "mcp-load":
        case "mcp-restart": {
          const result = await rpc("mcp_live", { ...sessionArgs(), server: data.name });
          if (action === "mcp-restart") toast(t(result.probe ? "mcpChecking" : "mcpRestarting"));
          return true;
        }
        case "mcp-edit": {
          captureSettings();
          let again = mcpForm.editing() === data.name; // its pencil closes what it opened
          if (again && mcpForm.unsaved()) again = !mcpForm.fold(); // folded with what was typed in it, and back
          else if (again) mcpForm.reset();
          else if (mcpForm.unsaved() && !await ask({ title: t("settingsUnsavedTitle"), text: t("textUnsavedText"), yes: t("discardChanges") })) return true;
          else mcpForm.edit(data.name, await rpc("mcp_config", { action: "get", name: data.name }) || {});
          redrawKept();
          if (again) return true; // the focus stays on the pencil
          $("#mcp-config-editor").scrollIntoView({ block: "nearest" });
          $("#mcp-name").focus({ preventScroll: true });
          return true;
        }
        case "mcp-cancel":
          captureSettings();
          mcpForm.reset();
          redrawKept();
          return true;
        case "mcp-pair-add":
        case "mcp-pair-remove":
        case "mcp-pair-show":
        case "mcp-pairs-raw": {
          captureSettings();
          let place;
          try {
            place = mcpForm.change(action, data);
          } catch (error) {
            formWrong(error);
            return true;
          }
          redrawKept();
          if (place) $(place)?.focus({ preventScroll: true });
          return true;
        }
        case "mcp-remove":
        case "mcp-restore": {
          // One that came with the app or the engine is only hidden, and has "Bring back" for it: as it came,
          // without what the user changed in it.
          const server = action === "mcp-remove" && state.catalog.mcp.find(row => row.name === data.name);
          if ((server?.own || server?.overridden) && !await ask({ title: t("mcpRemoveAsk").replace("{name}", data.name),
            text: t(server.own ? "mcpRemoveText" : "mcpRemoveChanged"), yes: t("promptDelete") })) return true;
          captureSettings();
          const { permits, ...catalog } = await rpc("mcp_config", { action: action.replace("mcp-", ""), name: data.name, draft: userRules.named() });
          state.catalog = catalog;
          Object.assign(state.settingsDraft, permits);
          if (action === "mcp-remove") state.settingsDraft.mcp_enabled = state.settingsDraft.mcp_enabled.filter(server => server !== data.name);
          if (data.name === mcpForm.editing()) mcpForm.reset();
          redrawKept();
          return true;
        }
        case "mcp-save":
          captureSettings();
          if (await saveServer() && look) look.held = false; // seen here and now
          return true;
        case "mcp-import": {
          captureSettings();
          await importServers();
          return true;
        }
        default:
          return userRules.handle(action, data);
      }
    }

    function input(event) {
      userRules.typed(event.target);
      if (event.target.id === "import-search") importRows(event.target.value);
      if (event.target.id === "tool-search") {
        toolQuery = event.target.value;
        for (const row of document.querySelectorAll(".tool-row")) row.hidden = !row.dataset.name.includes(toolQuery.trim().toLowerCase());
      }
    }
    function changed(event) {
      const target = event.target;
      if (state.settingsDraft) userRules.changed(target);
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
          userRules.mcpChanged();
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
        userRules.mcpChanged();
      }
    }
    const enter = event => userRules.enter(event.target);
    /* Lines pasted into the name of a variable: A=1, a line each. */
    function paste(event) {
      if (mcpForm.pasted(event)) redrawKept();
    }
    const capture = () => { mcpForm.capture(); json = $("#mcp-json")?.value ?? json; };
    const resetForms = () => { mcpForm.reset(); userRules.reset(); look = null; json = toolQuery = ""; };
    // Settings Save takes along what stands in the forms and was not added yet.
    const flushServer = async page => (!mcpForm.unsaved() || await saveServer(page)) && (!json.trim() || importServers(page));
    const unsaved = () => mcpForm.unsaved() || userRules.unsaved() || !!json.trim();
    const typedIn = form => ({ server: mcpForm.unsaved, rule: userRules.touched, mcpRule: userRules.touchedMcp })[form]();
    // Whether a Save has just told of rules to look at: the window waits for it once.
    const holds = () => { const held = !!look?.held; if (held) look.held = false; return held; };
    return { handle, mcpSettings, builtins, shortcutSettings, shortcut, cardKey, pressed, keyOwner, usualKey, mac, shortcutOf, shortcutsOf, keyOf, shortcutList, keyName, keyTaken, updateShortcutLabels, transportChanged, button,
      permissionRules: userRules.permissions, capture, paste, resetForms, flushRule: userRules.flush, flushMcpRule: userRules.flushMcp, flushServer, holds, unsaved, typedIn, refreshToolPages, toolEvent, settingsOpened, input, changed, enter };
  }};
})();
