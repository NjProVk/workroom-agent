/* Settings -> Webhooks: the agent, or a scheme, started from outside. The server (on, the address
   it listens on, the address others reach it at) and the webhooks: each runs the agent (its folder,
   instructions, permission mode and what happens when it is done) or one of the schemes (which
   brings its own folder, blocks, checks and steps after the work). A webhook's token is shown
   once, when it is made; the app keeps only its encrypted copy. */
window.WebhooksPage = (function webhooksPage() {
  "use strict";
  const HERE = "127.0.0.1", EVERYWHERE = "0.0.0.0";
  const FIELDS = ["id", "name", "scheme", "project", "instructions", "permission_mode", "model", "connection", "git", "after_command", "notify", "close_engine",
    "enabled", "new_token", "worktree"];
  return { create(host) {
    const { state, rpc, t, escape, icon, toast, ask, modelField } = host;
    // server: the address, the port and the public address typed and not applied yet; held: a token made by the
    // window's own Save, which then stays open for it to be copied.
    const view = { data: null, loading: false, error: "", editing: null, before: "", token: null, server: null, held: false };

    function page(indexing) {
      if (!indexing && !view.data && !view.loading) setTimeout(load, 0);
      return `<p class="settings-description">${escape(t("webhooksDescription"))}</p><div id="webhooks-root" class="channels">${body()}</div>`;
    }
    async function load() {
      view.loading = true;
      try {
        view.data = await rpc("webhooks", {});
        view.error = "";
      } catch (error) {
        view.error = error.message;
      }
      view.loading = false;
      draw();
    }
    function draw() {
      const root = document.getElementById("webhooks-root");
      if (!root) return;
      Redraw.into(root, body(), true);
      root.querySelectorAll("select").forEach(InlineSelect.attach); // the app's own lists, as on every page
    }
    /* A switch with its text, as the rest of Settings has them (not a bare checkbox). */
    const flag = (attributes, text, on) =>
      `<label class="channel-flag"><span>${escape(text)}</span><input class="switch" type="checkbox" ${attributes}${on ? " checked" : ""}></label>`;

    function body() {
      if (view.error && !view.data) return `<div class="connection-result error">${escape(view.error)}</div>`;
      if (!view.data) return `<p class="settings-description">${escape(t("loading"))}</p>`;
      if (view.editing) return editor(view.editing);
      return server() + (view.token ? tokenBox(view.token) : "") +
        `<h4 class="settings-subheading">${icon("link")}${escape(t("webhooksList"))}</h4>` +
        `<div class="channel-list" data-last='[data-action="webhook-add"]'>${view.data.hooks.map(hookRow).join("") || `<div class="settings-empty">${escape(t("webhooksEmpty"))}</div>`}</div>` +
        `<div class="channel-actions"><button class="btn primary" data-action="webhook-add" data-then="#hook-name">${icon("plus")}${escape(t("webhooksAdd"))}</button></div>` +
        `<p class="settings-description">${escape(t("webhooksServerMode"))}</p>`;
    }
    function server() {
      const data = { ...view.data, ...view.server };
      const status = data.running
        ? `<div class="connection-result ok">${escape(t("webhooksListening").replace("{url}", data.base_url))}</div>`
        : data.error ? `<div class="connection-result error">${escape(data.error)}</div>` : "";
      const address = data.host || HERE, place = [HERE, EVERYWHERE].includes(address) ? address : "";
      const places = [[HERE, t("webhooksHostHere")], [EVERYWHERE, t("devicesListenAll")], ["", t("webhooksHostOther")]];
      return `<div class="channel-editor">` +
        flag('data-hook-server="enabled"', t("webhooksEnabled"), data.enabled) +
        `<div class="webhook-grid"><div class="setting-field"><label for="webhooks-place">${escape(t("webhooksHost"))}</label><select id="webhooks-place" data-hook-place>` +
        places.map(([value, label]) => `<option value="${value}"${value === place ? " selected" : ""}>${escape(label)}</option>`).join("") + `</select>` +
        `<input id="webhooks-host" data-hook-server="host" value="${escape(address)}" aria-label="${escape(t("webhooksHostOther"))}" spellcheck="false"${place ? " hidden" : ""}><small>${escape(t("webhooksHostHelp"))}</small></div>` +
        `<div class="setting-field"><label for="webhooks-port">${escape(t("webhooksPort"))}</label><input id="webhooks-port" type="number" data-hook-server="port" value="${escape(data.port || 8787)}"></div></div>` +
        `<div class="setting-field"><label for="webhooks-public">${escape(t("webhooksPublicUrl"))}</label><input id="webhooks-public" data-hook-server="public_url" value="${escape(data.public_url || "")}" placeholder="https://agent.example.com"><small>${escape(t("webhooksPublicUrlHelp"))}</small></div>` +
        `<div class="channel-actions"><button class="btn" data-action="webhooks-apply">${escape(t("webhooksApply"))}</button></div>${status}</div>`;
    }
    function hookRow(row) {
      const last = row.last ? t(row.last.status === "done" ? "webhookLastDone" : "webhookLastFailed")
        .replace("{time}", Way.time(new Date(row.last.finished * 1000).toLocaleString(document.documentElement.lang || "en"))) : "";
      const scheme = row.scheme ? (view.data.schemes || []).find((item) => item.id === row.scheme) : null;
      const target = row.scheme ? (scheme ? t("webhookSchemeRow").replace("{name}", scheme.name) : t("webhookSchemeGone")) : row.project;
      return `<div class="channel-row${row.enabled ? "" : " off"}"><div class="channel-main"><strong>${escape(row.name)}</strong>` +
        `<span class="channel-kind">${escape(target)}</span>` +
        (row.running.length ? `<span class="channel-badge two-way">${escape(t("webhookRunning"))}</span>` : "") +
        (row.enabled ? "" : `<span class="channel-badge">${escape(t("settingOff"))}</span>`) + (row.url ? `<small><code>POST ${escape(row.url)}</code></small>` : `<small>${escape(t("webhooksOff"))}</small>`) +
        (last ? `<small>${escape(last)}</small>` : "") + `</div>` +
        `<div class="channel-buttons">` +
        (row.url ? `<button class="icon-button small" data-action="webhook-copy" data-url="${escape(row.url)}" title="${escape(t("webhookCopyUrl"))}" aria-label="${escape(t("webhookCopyUrl"))}">${icon("copy")}</button>` : "") +
        `<button class="icon-button small" data-action="webhook-edit" data-then="#hook-name" data-id="${escape(row.id)}" title="${escape(t("channelEdit"))}" aria-label="${escape(t("channelEdit"))}">${icon("edit")}</button>` +
        `<button class="icon-button small" data-action="webhook-delete" data-id="${escape(row.id)}" title="${escape(t("channelDelete"))}" aria-label="${escape(t("channelDelete"))}">${icon("trash")}</button></div></div>`;
    }
    function example(url, token) {
      return `curl -X POST "${url}" -H "Authorization: Bearer ${token}" -H "Content-Type: application/json" ` +
        `-d '{"message": "The parser broke", "files": [{"name": "run.log", "content": "..."}]}'`;
    }
    function tokenBox(token) {
      const hook = view.data.hooks.find((row) => row.id === token.id);
      const url = hook?.url || `${view.data.base_url || "http://127.0.0.1:" + (view.data.port || 8787)}/hooks/${token.id}`;
      return `<div class="channel-editor webhook-token" role="group" aria-labelledby="webhook-token" data-then="${escape(`[data-action="webhook-edit"][data-id="${CSS.escape(token.id)}"]`)}"><strong id="webhook-token">${escape(t("webhookTokenTitle"))}</strong>` +
        `<p class="settings-description">${escape(t("webhookTokenHelp"))}</p>` +
        `<pre class="webhook-code" tabindex="0">${escape(token.value)}</pre>` +
        `<pre class="webhook-code" tabindex="0">${escape(example(url, token.value))}</pre>` +
        `<div class="channel-actions"><button class="btn" data-action="webhook-copy-token">${icon("copy")}${escape(t("webhookCopyToken"))}</button>` +
        `<button class="btn" data-action="webhook-copy-example">${icon("copy")}${escape(t("webhookCopyExample"))}</button>` +
        `<button class="btn" data-action="webhook-token-hide">${escape(t("close"))}</button></div></div>`;
    }

    /* Whether calls are taken, at once; the address and the port as they stand in the fields. */
    async function configure(enabled) {
      capture();
      const { host: address, port, public_url } = { ...view.data, ...view.server }, sent = JSON.stringify(view.server);
      try {
        view.data = await rpc("webhooks_configure", { enabled, host: address, port: Number(port), public_url });
      } catch (error) {
        return wrong(error, "data-hook-server");
      }
      capture(); // what was typed while the app answered is not kept yet
      if (JSON.stringify(view.server) === sent) view.server = null;
      draw();
      const { running, base_url, error } = view.data;
      Access.say(running ? t("webhooksListening").replace("{url}", base_url) : error || t("webhooksOff"));
      return true;
    }
    /* What was refused, under its field. */
    function wrong(error, kind) {
      if (!document.getElementById("webhooks-root")) return false; // said once the page is opened (flush)
      const field = error.wrong?.field && document.querySelector(`#webhooks-root [${kind}="${error.wrong.field}"]`);
      if (field && !field.hidden) FieldWrong.show(field, error.message);
      else toast(error.message, true);
      return false;
    }
    /* The page's fields into what is edited: it is drawn anew when another page was looked at meanwhile. */
    function capture() {
      const root = document.getElementById("webhooks-root");
      if (!root || !view.data) return;
      const field = (name) => root.querySelector(`[data-hook-server="${name}"]`);
      if (field("host")) {
        const typed = { host: field("host").value.trim(), port: field("port").value, public_url: field("public_url").value.trim() };
        const same = typed.host === (view.data.host || HERE) && typed.port === String(view.data.port || 8787) && typed.public_url === (view.data.public_url || "");
        view.server = same ? null : typed;
      }
      if (view.editing && root.querySelector("[data-hook]")) Object.assign(view.editing, collect());
    }
    const changedHook = () => !!view.editing && JSON.stringify(view.editing) !== view.before;
    const unsaved = () => !!view.server || changedHook();
    function edit(hook) {
      view.editing = { new_token: false, ...hook };
      view.token = null;
      draw();
      // As the form gives it back: only what the user changes there counts.
      Object.assign(view.editing, collect());
      view.before = JSON.stringify(view.editing);
    }
    async function save() {
      let saved;
      capture();
      try {
        const result = await rpc("webhook_save", Object.fromEntries(FIELDS.map((name) => [name, view.editing[name]])));
        view.data = result;
        saved = result.id;
        view.token = result.token ? { id: result.id, value: result.token } : null;
        view.editing = null;
      } catch (error) {
        return wrong(error, "data-hook");
      }
      draw();
      Access.say(view.token ? `${t("webhookTokenTitle")}. ${t("webhookTokenHelp")}` : `${t("exportSaved")}: ${view.data.hooks.find((row) => row.id === saved)?.name || ""}`);
      return true;
    }
    /* Keeps what is typed on the page; false when it cannot be kept yet. */
    async function flush() {
      if (view.server && !await configure(!!view.data.enabled)) return false;
      if (changedHook()) {
        if (!await save()) return false;
        view.held = !!view.token;
      }
      return true;
    }
    async function changed(target) {
      if (target?.dataset?.hook === "model" && view.editing) { // chosen anew: of the connection in use
        view.editing.connection = "now";
        target.closest(".webhook-editor").querySelector(".connection-lost")?.remove();
      } else if (target?.matches?.("[data-hook-place]")) {
        const input = document.getElementById("webhooks-host");
        input.hidden = !!target.value;
        input.value = target.value;
        if (!target.value) input.focus();
      } else if (target?.dataset?.hookServer === "enabled") {
        target.disabled = true;
        if (!await configure(target.checked)) Object.assign(target, { disabled: false, checked: !target.checked });
      }
    }

    const MODES = ["acceptEdits", "bypassPermissions", "default", "plan"];
    function editor(draft) {
      const select = (name, options, value) => `<select data-hook="${name}" id="hook-${name}">` +
        options.map(([key, label]) => `<option value="${escape(key)}"${key === value ? " selected" : ""}>${escape(label)}</option>`).join("") + `</select>`;
      // What a call runs: the agent with the fields marked agent-only, or a scheme, which brings its
      // own folder, blocks, checks and steps after the work (CSS hides what does not apply).
      const runs = [["", t("webhookRunsAgent")], ...(view.data.schemes || []).map((row) => [row.id, t("webhookRunsScheme").replace("{name}", row.name)])];
      return `<div class="channel-editor webhook-editor" data-then="${escape(`[data-action="webhook-copy-token"]|[data-action="webhook-edit"][data-id="${CSS.escape(draft.id)}"]|[data-action="webhook-add"]`)}">` +
        `<h4 class="settings-subheading">${icon(draft.id ? "edit" : "plus")}${escape(draft.id ? t("webhookEditing").replace("{name}", draft.name) : t("webhookNew"))}</h4>` +
        `<div class="setting-field"><label for="hook-name">${escape(t("channelName"))}</label><input id="hook-name" data-hook="name" value="${escape(draft.name)}" maxlength="60" placeholder="${escape(t("webhookNamePlaceholder"))}"></div>` +
        `<div class="setting-field"><label for="hook-scheme">${escape(t("webhookRuns"))}</label>${select("scheme", runs, draft.scheme || "")}</div>` +
        `<p class="settings-description webhook-scheme-only">${escape(t("webhookSchemeHelp"))}</p>` +
        `<div class="setting-field webhook-agent-only"><label for="hook-project">${escape(t("webhookFolder"))}</label><div class="webhook-folder"><input id="hook-project" data-hook="project" value="${escape(draft.project)}" spellcheck="false">` +
        `<button class="btn" data-action="webhook-folder">${icon("folder")}${escape(t("webhookChoose"))}</button></div><small>${escape(t("webhookFolderHelp"))}</small></div>` +
        `<div class="setting-field"><label for="hook-instructions">${escape(t("webhookInstructions"))}</label><textarea id="hook-instructions" data-hook="instructions" rows="7" spellcheck="false" placeholder="${escape(t("webhookInstructionsPlaceholder"))}">${escape(draft.instructions)}</textarea><small>${escape(t("webhookInstructionsHelp"))}</small></div>` +
        `<div class="webhook-agent-only"><div class="webhook-grid halves"><div class="setting-field"><label for="hook-permission_mode">${escape(t("webhookPermission"))}</label>${select("permission_mode", MODES.map((mode) => [mode, t("webhookMode_" + mode)]), draft.permission_mode)}</div>` +
        // A call works on the app's own server, so its models are the ones to choose from.
        modelField.markup("webhook", { id: "hook-model", attributes: 'data-hook="model"', value: draft.model, label: escape(t("webhookModel")), fill: false,
          placeholder: t("webhookModelPlaceholder"), source: () => ({ url: state.settings.ollama_host || "", key: "", saved_key: true }) }) + host.lost(draft) + `</div>` +
        `<h4 class="settings-subheading">${icon("check")}${escape(t("webhookAfter"))}</h4>` +
        `<div class="setting-field"><label for="hook-git">${escape(t("webhookGit"))}</label>${select("git", [["none", t("webhookGit_none")], ["commit", t("webhookGit_commit")], ["push", t("webhookGit_push")]], draft.git)}</div>` +
        `<div class="setting-field"><label for="hook-after_command">${escape(t("webhookCommand"))}</label><input id="hook-after_command" data-hook="after_command" value="${escape(draft.after_command)}" spellcheck="false" placeholder="python parser.py --once"><small>${escape(t("webhookCommandHelp"))}</small></div>` +
        flag('data-hook="notify"', t("webhookNotify"), draft.notify) +
        flag('data-hook="close_engine"', t("webhookCloseEngine"), draft.close_engine) +
        flag('data-hook="worktree"', t("webhookWorktree"), draft.worktree) + `</div>` +
        flag('data-hook="enabled"', t("channelEnabled"), draft.enabled) +
        (draft.id ? flag('data-hook="new_token"', t("webhookNewToken"), draft.new_token) : "") +
        `<div class="channel-actions"><button class="btn primary" data-action="webhook-save">${escape(t("webhookSave"))}</button>` +
        `<button class="btn" data-action="webhook-cancel">${escape(t("cancel"))}</button></div></div>`;
    }
    function fresh() {
      return { id: "", name: "", scheme: "", project: "", instructions: "", permission_mode: "acceptEdits", model: "", git: "none",
        after_command: "", notify: true, close_engine: true, enabled: true, worktree: false };
    }
    function collect() {
      const root = document.getElementById("webhooks-root");
      const value = (name) => root.querySelector(`[data-hook="${name}"]`);
      const args = { id: view.editing.id, connection: view.editing.connection || "" };
      ["name", "scheme", "project", "instructions", "permission_mode", "model", "git", "after_command"].forEach((name) => { args[name] = value(name).value; });
      ["notify", "close_engine", "enabled", "new_token", "worktree"].forEach((name) => { args[name] = !!value(name)?.checked; });
      return args;
    }

    async function handle(action, data) {
      if (!action.startsWith("webhook")) return false;
      const root = document.getElementById("webhooks-root");
      switch (action) {
        case "webhooks-apply": {
          await configure(root.querySelector('[data-hook-server="enabled"]').checked);
          return true;
        }
        case "webhook-add":
          capture();
          edit(fresh());
          return true;
        case "webhook-edit":
          capture();
          edit({ ...fresh(), ...view.data.hooks.find((row) => row.id === data.id) });
          return true;
        case "webhook-cancel":
          view.editing = null;
          break;
        case "webhook-folder": {
          const folder = await rpc("workspace_folder", { title: t("webhookFolder") });
          if (folder) root.querySelector('[data-hook="project"]').value = folder;
          return true;
        }
        case "webhook-save":
          await save();
          return true;
        case "webhook-delete": {
          const row = view.data.hooks.find((item) => item.id === data.id);
          if (!row || !await ask({ title: t("webhookDeleteConfirm").replace("{name}", row.name), yes: t("promptDelete") })) return true;
          view.data = await rpc("webhook_delete", { id: data.id });
          break;
        }
        case "webhook-copy":
          await rpc("copy", { text: data.url });
          toast(t("copied"));
          return true;
        case "webhook-copy-token":
          await rpc("copy", { text: view.token.value });
          toast(t("copied"));
          return true;
        case "webhook-copy-example": {
          const hook = view.data.hooks.find((row) => row.id === view.token.id);
          await rpc("copy", { text: example(hook?.url || "", view.token.value) });
          toast(t("copied"));
          return true;
        }
        case "webhook-token-hide":
          view.token = null;
          break;
        default:
          return false;
      }
      draw();
      return true;
    }

    return { page, handle, changed, reload: load, capture, unsaved, typedHook: changedHook, flush,
      /* Whether the window has to stay for the token just made; asked once. */
      holds: () => { const { held } = view; view.held = false; return held; },
      reset: () => Object.assign(view, { editing: null, token: null, server: null, held: false }) };
  } };
})();
