/* Settings -> Notifications -> Other channels: ntfy, Matrix, Slack, e-mail and the rest, and
   channels of your own (a .py file in the data folder's channels folder). The form of a channel is
   drawn from its service's own list of fields. A channel's secrets go to the app once, when they
   are typed, and never come back to the page: it only knows which ones are saved. */
window.ChannelsPage = (function channelsPage() {
  "use strict";
  return { create(host) {
    const { rpc, t, escape, icon, toast, ask } = host;
    const view = { data: null, loading: false, error: "", editing: null, before: "", result: {} };

    function section(indexing) {
      if (!indexing && !view.data && !view.loading) setTimeout(load, 0);
      return `<h4 class="settings-subheading">${icon("bell")}${escape(t("channelsTitle"))}</h4>` +
        `<p class="settings-description">${escape(t("channelsDescription"))}</p><div id="channels-root" class="channels">${body()}</div>`;
    }
    async function load() {
      view.loading = true;
      try {
        view.data = await rpc("channels", {});
        view.error = "";
      } catch (error) {
        view.error = error.message;
      }
      view.loading = false;
      draw();
    }
    function draw() {
      const root = document.getElementById("channels-root");
      if (!root) return;
      Redraw.into(root, body(), true);
      root.querySelectorAll("select").forEach(InlineSelect.attach); // the app's own lists, as on every page
    }
    /* A switch with its text, as the rest of Settings has them (not a bare checkbox). */
    const flag = (attributes, text, on) =>
      `<label class="channel-flag"><span>${escape(text)}</span><input class="switch" type="checkbox" ${attributes}${on ? " checked" : ""}></label>`;
    const kindOf = (kind) => (view.data?.kinds || []).find((row) => row.kind === kind);

    function body() {
      if (view.error) return `<div class="connection-result error">${escape(view.error)}</div>`;
      if (!view.data) return `<p class="settings-description">${escape(t("loading"))}</p>`;
      if (view.editing) return editor(view.editing);
      const rows = view.data.channels.map(channelRow).join("") || `<div class="settings-empty">${escape(t("channelsEmpty"))}</div>`;
      const errors = view.data.plugin_errors.length
        ? `<div class="connection-result error"><strong>${escape(t("channelsPluginErrors"))}</strong><br>${view.data.plugin_errors.map(escape).join("<br>")}</div>` : "";
      return `<div class="channel-list">${rows}</div>${errors}` +
        `<div class="channel-actions"><button class="btn primary" data-action="channel-add">${icon("plus")}${escape(t("channelsAdd"))}</button>` +
        `<button class="btn" data-action="channel-folder">${icon("folder")}${escape(t("channelsFolder"))}</button>` +
        `<button class="btn" data-action="channel-docs">${icon("book")}${escape(t("channelsDocs"))}</button></div>`;
    }
    function badge(row) {
      const kind = kindOf(row.kind);
      if (row.missing) return `<span class="channel-badge warn">${escape(t("channelMissing"))}</span>`;
      const two = row.can_answer;
      return `<span class="channel-badge${two ? " two-way" : ""}" title="${escape(t(two ? "channelTwoWayHelp" : "channelOneWayHelp"))}">${escape(t(two ? "channelTwoWay" : "channelOneWay"))}</span>` +
        (kind?.plugin ? `<span class="channel-badge">${escape(t("channelPlugin"))}</span>` : "");
    }
    function channelRow(row) {
      const events = row.events.map((event) => t("channelEvent_" + event)).join(", ");
      const result = view.result[row.id];
      return `<div class="channel-row${row.enabled ? "" : " off"}" data-channel="${escape(row.id)}">` +
        `<div class="channel-main"><strong>${escape(row.name)}</strong><span class="channel-kind">${escape(row.title)}</span>${badge(row)}` +
        `<small>${escape(events)}</small>` +
        (row.error ? `<small class="channel-error">${escape(row.error)}</small>` : "") +
        (result ? `<small class="${result.ok ? "channel-ok" : "channel-error"}">${escape(result.text)}</small>` : "") + `</div>` +
        `<div class="channel-buttons"><button class="btn" data-action="channel-test" data-id="${escape(row.id)}">${icon("bell")}${escape(t("channelTest"))}</button>` +
        `<button class="icon-button small" data-action="channel-edit" data-id="${escape(row.id)}" title="${escape(t("channelEdit"))}" aria-label="${escape(t("channelEdit"))}">${icon("edit")}</button>` +
        `<button class="icon-button small" data-action="channel-delete" data-id="${escape(row.id)}" title="${escape(t("channelDelete"))}" aria-label="${escape(t("channelDelete"))}">${icon("trash")}</button></div></div>`;
    }

    /* A channel's form: the service (for a new one), its name and events, then the service's fields. */
    function editor(draft) {
      const kinds = view.data.kinds;
      const kind = kindOf(draft.kind) || kinds[0];
      const service = draft.id ? `<div class="setting-field"><label>${escape(t("channelService"))}</label><div class="channel-fixed">${escape(kind.title)}</div></div>`
        : `<div class="setting-field"><label for="channel-kind">${escape(t("channelService"))}</label><select id="channel-kind" data-channel-kind>` +
          kinds.map((row) => `<option value="${escape(row.kind)}"${row.kind === kind.kind ? " selected" : ""}>${escape(row.title)}${row.plugin ? " · " + escape(t("channelPlugin")) : ""}${row.interactive ? " · " + escape(t("channelTwoWay")) : ""}</option>`).join("") + `</select></div>`;
      const events = view.data.events.map((event) =>
        `<label class="channel-check"><input type="checkbox" data-channel-event="${event}"${draft.events.includes(event) ? " checked" : ""}>${escape(t("channelEvent_" + event))}</label>`).join("");
      const fields = kind.fields.map((field) => fieldInput(field, draft)).join("");
      const answers = kind.interactive && kind.kind === "webhook" && !view.data.answer_url
        ? `<p class="settings-description">${escape(t("channelAnswersNeedServer"))}</p>` : "";
      return `<div class="channel-editor">` +
        `<h4 class="settings-subheading">${icon(draft.id ? "edit" : "plus")}${escape(draft.id ? t("channelEditing").replace("{name}", draft.name || kind.title) : t("channelNew"))}</h4>` +
        (kind.description ? `<p class="settings-description">${escape(kind.description)}</p>` : "") + service +
        `<div class="setting-field"><label for="channel-name">${escape(t("channelName"))}</label><input id="channel-name" data-channel-name value="${escape(draft.name || kind.title)}" maxlength="60"></div>` +
        `<div class="setting-field"><label>${escape(t("channelEvents"))}</label><div class="channel-checks">${events}</div></div>` +
        flag('data-channel-flag="enabled"', t("channelEnabled"), draft.enabled) +
        flag('data-channel-flag="background_only"', t("channelBackgroundOnly"), draft.background_only) +
        fields + answers +
        `<div class="channel-actions"><button class="btn primary" data-action="channel-save">${escape(t("channelSave"))}</button>` +
        `<button class="btn" data-action="channel-cancel">${escape(t("cancel"))}</button></div>` +
        `<div id="channel-form-result" class="connection-result"></div></div>`;
    }
    function fieldInput(field, draft) {
      const id = "channel-field-" + field.name;
      const value = draft.config[field.name] ?? field.default ?? "";
      const label = `<label for="${id}">${escape(field.label)}${field.required ? " *" : ""}</label>`;
      const help = field.help ? `<small>${escape(field.help)}</small>` : "";
      const saved = draft.saved_secrets.includes(field.name);
      if (field.kind === "toggle")
        return flag(`id="${id}" data-channel-field="${escape(field.name)}" data-kind="toggle"`, field.label, value) + `${help}`;
      if (field.kind === "select")
        return `<div class="setting-field">${label}<select id="${id}" data-channel-field="${escape(field.name)}">` +
          field.choices.map(([choice, text]) => `<option value="${escape(choice)}"${String(value) === choice ? " selected" : ""}>${escape(text)}</option>`).join("") + `</select>${help}</div>`;
      if (field.kind === "secret" || field.kind === "secret_textarea") {
        const placeholder = saved ? "•••••• " + t("channelSecretSaved") : field.placeholder;
        const input = field.kind === "secret"
          ? `<input id="${id}" type="password" data-channel-secret="${escape(field.name)}" autocomplete="new-password" spellcheck="false" value="${escape(draft.typed?.[field.name] || "")}" placeholder="${escape(placeholder)}">`
          : `<textarea id="${id}" rows="3" data-channel-secret="${escape(field.name)}" spellcheck="false" placeholder="${escape(placeholder)}">${escape(draft.typed?.[field.name] || "")}</textarea>`;
        const clear = saved ? `<label class="channel-check small"><input type="checkbox" data-channel-clear="${escape(field.name)}"${draft.cleared?.includes(field.name) ? " checked" : ""}>${escape(t("channelSecretClear"))}</label>` : "";
        return `<div class="setting-field">${label}${input}${help}${clear}</div>`;
      }
      if (field.kind === "textarea")
        return `<div class="setting-field">${label}<textarea id="${id}" rows="4" data-channel-field="${escape(field.name)}" spellcheck="false" placeholder="${escape(field.placeholder)}">${escape(value)}</textarea>${help}</div>`;
      return `<div class="setting-field">${label}<input id="${id}" type="${field.kind === "number" ? "number" : field.kind === "url" ? "url" : "text"}" data-channel-field="${escape(field.name)}" value="${escape(value)}" spellcheck="false" placeholder="${escape(field.placeholder)}">${help}</div>`;
    }
    function fresh(kind) {
      return { id: "", kind, name: "", enabled: true, background_only: false,
        events: ["finished", "approval", "question", "agent"], config: {}, saved_secrets: [] };
    }
    function collect() {
      const root = document.getElementById("channels-root");
      const draft = view.editing;
      const config = {}, secrets = {};
      root.querySelectorAll("[data-channel-field]").forEach((input) => {
        config[input.dataset.channelField] = input.dataset.kind === "toggle" ? input.checked : input.value;
      });
      root.querySelectorAll("[data-channel-secret]").forEach((input) => {
        if (input.value.trim()) secrets[input.dataset.channelSecret] = input.value;
      });
      return {
        id: draft.id, kind: root.querySelector("[data-channel-kind]")?.value || draft.kind,
        name: root.querySelector("[data-channel-name]").value,
        enabled: root.querySelector('[data-channel-flag="enabled"]').checked,
        background_only: root.querySelector('[data-channel-flag="background_only"]').checked,
        events: [...root.querySelectorAll("[data-channel-event]:checked")].map((input) => input.dataset.channelEvent),
        config, secrets, clear_secrets: [...root.querySelectorAll("[data-channel-clear]:checked")].map((input) => input.dataset.channelClear),
      };
    }

    /* The form's fields into what is edited: it is drawn anew when another page was looked at meanwhile. */
    function capture() {
      if (!view.editing || !document.querySelector("#channels-root [data-channel-name]")) return;
      const { secrets, clear_secrets, ...row } = collect();
      Object.assign(view.editing, row, { typed: secrets, cleared: clear_secrets });
    }
    const unsaved = () => !!view.editing && JSON.stringify(view.editing) !== view.before;
    function edit(channel) {
      view.editing = channel;
      draw();
      capture();
      view.before = JSON.stringify(view.editing);
    }
    /* Keeps the open form; false when it cannot be kept yet, and why is said in it. */
    async function save() {
      capture();
      const { id, kind, name, enabled, background_only, events, config, typed, cleared } = view.editing;
      try {
        view.data = await rpc("channel_save", { id, kind, name, enabled, background_only, events, config, secrets: typed || {}, clear_secrets: cleared || [] });
        view.editing = null;
      } catch (error) {
        const result = document.getElementById("channel-form-result");
        if (result) {
          result.className = "connection-result error";
          result.textContent = error.message;
          result.scrollIntoView({ block: "nearest" });
        }
        return false;
      }
      draw();
      return true;
    }

    /* The service chosen for a new channel: its own fields, the name and events kept. */
    function changed(target) {
      if (!target.matches("[data-channel-kind]") || !view.editing) return false;
      const name = document.querySelector("[data-channel-name]")?.value || "";
      const previous = kindOf(view.editing.kind);
      view.editing = { ...fresh(target.value), events: view.editing.events,
        name: !name || name === previous?.title ? "" : name };
      draw();
      return true;
    }

    async function handle(action, data) {
      if (!action.startsWith("channel")) return false;
      switch (action) {
        case "channel-add":
          edit(fresh(view.data.kinds[0].kind));
          return true;
        case "channel-edit": {
          const row = view.data.channels.find((item) => item.id === data.id);
          if (row) edit(JSON.parse(JSON.stringify(row)));
          return true;
        }
        case "channel-cancel":
          view.editing = null;
          break;
        case "channel-save":
          await save();
          return true;
        case "channel-delete": {
          const row = view.data.channels.find((item) => item.id === data.id);
          if (!row || !await ask({ title: t("channelDeleteConfirm").replace("{name}", row.name), yes: t("channelDelete") })) return true;
          view.data = await rpc("channel_delete", { id: data.id });
          break;
        }
        case "channel-test":
          view.result[data.id] = { ok: true, text: t("loading") };
          draw();
          try {
            await rpc("channel_test", { id: data.id });
            view.result[data.id] = { ok: true, text: t("channelTestSent") };
          } catch (error) {
            view.result[data.id] = { ok: false, text: error.message };
          }
          view.data = await rpc("channels", {});
          capture(); // a form may have been opened meanwhile
          break;
        case "channel-folder":
          await rpc("channel_folder", {});
          setTimeout(load, 1500);
          return true;
        case "channel-docs":
          await rpc("copy", { text: await rpc("channel_docs", {}) });
          toast(t("channelsDocsCopied"));
          return true;
        default:
          return false;
      }
      draw();
      return true;
    }

    return { section, handle, changed, reload: load, capture, unsaved, flush: async () => !unsaved() || save(), reset: () => { view.editing = null; } };
  } };
})();
