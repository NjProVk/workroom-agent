/* Two settings pages of the user's own things: the tray icon's menu (Settings -> Tray) and the
   app's icons and logo (Settings -> Icons). SVG is cleaned by the app before it is shown. */
window.Personal = (function personal() {
  "use strict";
  const ACTIONS = ["prompt", "task", "url", "folder", "settings", "chat"];
  const SETTINGS_TABS = ["general", "appearance", "notifications", "tray", "icons", "profiles", "shortcuts", "provider", "generation",
    "agent", "prompts", "subagents", "external", "permissions", "schedules", "mcp", "builtins", "hooks", "browser", "skills",
    "extensions", "about"];
  return { create(host) {
    const { state, rpc, t, escape, icon, renderSettings, toast } = host;
    const $$ = (selector) => [...document.querySelectorAll(selector)];
    const option = (value, label, chosen) => `<option value="${escape(value)}" ${String(value) === String(chosen) ? "selected" : ""}>${escape(label)}</option>`;

    /* -- The tray menu's own items -------------------------------------------------------- */
    const items = () => (state.settingsDraft.tray_items ||= []);
    function valueField(row, index) {
      const at = `data-tray="value" data-index="${index}"`;
      switch (row.action) {
        case "prompt":
          return `<textarea ${at} rows="2" placeholder="${escape(t("trayPromptPlaceholder"))}">${escape(row.value || "")}</textarea>`;
        case "task":
          return `<select ${at}>${option("", "—", row.value)}${(state.settingsDraft.schedules || []).map((task) => option(task.id, task.name, row.value)).join("")}</select>`;
        case "settings":
          return `<select ${at}>${SETTINGS_TABS.map((tab) => option(tab, t(tab), row.value || "general")).join("")}</select>`;
        case "chat":
          return `<select ${at}>${option("", "—", row.value)}${state.sessions.filter((session) => !session.archived).map((session) => option(session.id, session.title || t("untitled"), row.value)).join("")}</select>`;
        case "folder":
          return `<div class="field-with-button"><input ${at} value="${escape(row.value || "")}" placeholder="F:/work/project" spellcheck="false"><button class="btn" data-action="tray-folder" data-index="${index}">${icon("folder")}${escape(t("browse"))}</button></div>`;
        default:
          return `<input ${at} value="${escape(row.value || "")}" placeholder="https://" spellcheck="false">`;
      }
    }
    function trayPage(toggle) {
      const rows = items().map((row, index) =>
        `<section class="tray-item"><div class="field-pair">` +
        `<div class="setting-field"><label>${escape(t("trayItemLabel"))}</label><input data-tray="label" data-index="${index}" value="${escape(row.label || "")}" maxlength="60"></div>` +
        `<div class="setting-field"><label>${escape(t("trayItemAction"))}</label><select data-tray="action" data-index="${index}">${ACTIONS.map((name) => option(name, t("trayAction_" + name), row.action)).join("")}</select></div></div>` +
        `<div class="setting-field"><label>${escape(t("trayAction_" + row.action + "Value"))}</label>${valueField(row, index)}</div>` +
        `<button class="icon-button small tray-remove" data-action="tray-remove" data-index="${index}" title="${escape(t("trayRemove"))}" aria-label="${escape(t("trayRemove"))}">${icon("trash")}</button></section>`).join("");
      return `<p class="settings-description">${escape(t("trayDescription"))}</p>` +
        toggle("tray_enabled", "trayEnabled", "trayEnabledHelp") +
        toggle("tray_close_to_tray", "trayKeepRunning", "trayKeepRunningHelp") +
        toggle("tray_notifications", "trayNotifications", "trayNotificationsHelp") +
        `<h4 class="settings-subheading">${icon("list")}${escape(t("trayItems"))}</h4><p class="settings-description">${escape(t("trayItemsHelp"))}</p>` +
        `<div class="tray-items">${rows || `<div class="notice-block">${escape(t("trayItemsEmpty"))}</div>`}</div>` +
        `<button class="btn" data-action="tray-add">${icon("plus")}${escape(t("trayAdd"))}</button>`;
    }

    /* -- Icons and the logo -------------------------------------------------------------- */
    function iconsPage() {
      const draft = state.settingsDraft;
      const own = draft.custom_icons || {};
      const preview = (svg, name) => (svg ? Icons.own(svg) : Icons.builtin(name));
      const cells = Icons.names().map((name) =>
        `<div class="icon-cell${own[name] ? " own" : ""}"><span class="icon-preview">${preview(own[name], name)}</span><code>${escape(name)}</code>` +
        `<span class="icon-buttons"><button class="icon-button small" data-action="icon-upload" data-name="${escape(name)}" title="${escape(t("iconUpload"))}" aria-label="${escape(t("iconUpload"))}: ${escape(name)}">${icon("import")}</button>` +
        (own[name] ? `<button class="icon-button small" data-action="icon-reset" data-name="${escape(name)}" title="${escape(t("iconReset"))}" aria-label="${escape(t("iconReset"))}: ${escape(name)}">${icon("restore")}</button>` : "") +
        `</span></div>`).join("");
      return `<p class="settings-description">${escape(t("iconsDescription"))}</p>` +
        `<section class="logo-row"><span class="logo-preview">${draft.app_logo ? Icons.own(draft.app_logo) : '<img class="brand-logo" src="brand/mark.svg" alt="" draggable="false">'}</span>` +
        `<div><strong>${escape(t("appLogo"))}</strong><small>${escape(t("appLogoHelp"))}</small></div>` +
        `<button class="btn" data-action="logo-upload">${icon("import")}${escape(t("iconUpload"))}</button>` +
        (draft.app_logo ? `<button class="btn" data-action="logo-reset">${icon("restore")}${escape(t("iconReset"))}</button>` : "") + `</section>` +
        `<div class="icon-tools"><span>${escape(t("iconsOwnCount").replace("{count}", Object.keys(own).length))}</span>` +
        (Object.keys(own).length ? `<button class="link-button" data-action="icons-reset-all">${escape(t("iconsResetAll"))}</button>` : "") + `</div>` +
        `<div class="icon-grid">${cells}</div>`;
    }

    function capture() {
      if (!state.settingsDraft || !document.querySelector("[data-tray]")) return;
      const rows = items();
      for (const element of $$("[data-tray]")) {
        const row = rows[Number(element.dataset.index)];
        if (row) row[element.dataset.tray] = element.value;
      }
    }

    async function handle(action, data) {
      if (!/^(tray-|icon-|logo-|icons-)/.test(action) || !state.settingsDraft) return false;
      capture();
      const draft = state.settingsDraft;
      const index = Number(data.index);
      switch (action) {
        case "tray-add":
          items().push({ id: "item-" + Math.random().toString(36).slice(2, 10), label: t.plain("trayNewItem"), action: "prompt", value: "" });
          break;
        case "tray-remove":
          items().splice(index, 1);
          break;
        case "tray-folder": {
          const folder = await rpc("workspace_folder", { title: t("trayAction_folderValue") });
          if (!folder) return true;
          items()[index].value = folder;
          break;
        }
        case "icon-upload":
        case "logo-upload": {
          const svg = await rpc("open_svg");
          if (!svg) return true;
          if (action === "logo-upload") draft.app_logo = svg;
          else draft.custom_icons = { ...(draft.custom_icons || {}), [data.name]: svg };
          toast(t("iconLoaded"));
          break;
        }
        case "icon-reset": {
          const next = { ...(draft.custom_icons || {}) };
          delete next[data.name];
          draft.custom_icons = next;
          break;
        }
        case "logo-reset":
          draft.app_logo = "";
          break;
        case "icons-reset-all":
          draft.custom_icons = {};
          break;
        default:
          return false;
      }
      renderSettings();
      return true;
    }

    /* The action of an item changes which field it needs. */
    function changed(event) {
      if (event.target.dataset?.tray !== "action" || !state.settingsDraft) return;
      capture();
      items()[Number(event.target.dataset.index)].value = "";
      renderSettings();
    }

    return { trayPage, iconsPage, capture, handle, changed };
  } };
})();
