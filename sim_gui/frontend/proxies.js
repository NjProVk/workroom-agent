/* Settings -> Proxies: the user's proxies. Each gets an address on this computer (127.0.0.1 and a
   port) that the agent, the browser and commands use with no password; the app logs in to the real
   proxy itself, with the login kept in the system's store. The page never has the saved password:
   a field left empty keeps it. Changes apply at once (and to chats from their next message). The
   switch on a row turns a proxy off for a while: its address stays its own for when it is back. */
window.ProxiesPage = (function proxiesPage() {
  "use strict";
  const USES = ["http", "browser", "console"];

  return { create(host) {
    const { state, rpc, t, escape, icon, toast, ask } = host;
    const view = { editing: null, checks: {}, error: "" };
    const rows = () => state.settings.proxies || [];

    function page(indexing) {
      // Drawn anew (Settings opened again): no half-made form is left open from before.
      if (!indexing && !document.getElementById("proxies-root")) {
        view.editing = null;
        view.error = "";
      }
      return `<p class="settings-description">${escape(t("proxiesDescription"))}</p><div id="proxies-root" class="channels">${body()}</div>`;
    }
    function draw() {
      const root = document.getElementById("proxies-root");
      if (!root) return;
      root.innerHTML = body();
      root.querySelectorAll("select").forEach(InlineSelect.attach);
    }
    const flag = (attributes, text, on, help = "") =>
      `<label class="channel-flag"><span>${escape(text)}${help ? `<small>${escape(help)}</small>` : ""}</span><input class="switch" type="checkbox" ${attributes}${on ? " checked" : ""}></label>`;

    function body() {
      if (view.editing) return editor(view.editing);
      return `<div class="channel-list">${rows().map(row).join("") || `<div class="settings-empty">${escape(t("proxiesEmpty"))}</div>`}</div>` +
        `<div class="channel-actions"><button class="btn primary" data-action="proxy-add">${icon("plus")}${escape(t("proxiesAdd"))}</button></div>` +
        `<p class="settings-description">${escape(t("proxiesHow"))}</p>`;
    }
    function row(entry) {
      const on = entry.enabled !== false;
      const uses = (entry.defaults || []).map((use) => `<span class="channel-badge">${escape(t("proxyUse_" + use))}</span>`).join("");
      const check = view.checks[entry.id];
      const result = !check ? "" : check.busy ? `<small>${escape(t("proxyChecking"))}</small>`
        : check.ok ? `<small class="proxy-ok">${escape(t("proxyWorks").replace("{ip}", check.ip || "?").replace("{country}", check.country || "?"))}</small>`
          : `<small class="proxy-failed">${escape(t(check.error || "proxyFailed"))}${check.detail ? " — " + escape(check.detail) : ""}</small>`;
      return `<div class="channel-row${on ? "" : " off"}" data-proxy-row="${escape(entry.id)}"><div class="channel-main"><strong>${escape(entry.name)}</strong>` +
        `<span class="channel-kind">${escape(entry.kind.toUpperCase())} · ${escape(entry.host)}:${entry.port}${entry.has_login ? " · " + escape(t("proxyWithLogin")) : ""}</span>` +
        uses + (entry.note ? `<small>${escape(entry.note)}</small>` : "") +
        (!on ? `<small>${escape(t("proxyIsOff"))}</small>`
          : entry.url ? `<small>${escape(t("proxyLocal"))} <code>${escape(entry.url)}</code></small>` : `<small class="proxy-failed">${escape(t("proxyNotRunning"))}</small>`) +
        (on ? result : "") + `</div><div class="channel-buttons">` +
        `<input class="switch" type="checkbox" data-proxy-switch="${escape(entry.id)}"${on ? " checked" : ""} title="${escape(t(on ? "proxySwitchOff" : "proxySwitchOn"))}" aria-label="${escape(t("proxySwitch").replace("{name}", entry.name))}">` +
        (on && entry.url ? `<button class="icon-button small" data-action="proxy-copy" data-url="${escape(entry.url)}" title="${escape(t("proxyCopy"))}" aria-label="${escape(t("proxyCopy"))}">${icon("copy")}</button>` : "") +
        (!on ? "" : `<button class="icon-button small" data-action="proxy-check" data-id="${escape(entry.id)}" title="${escape(t("proxyCheck"))}" aria-label="${escape(t("proxyCheck"))}">${icon("activity")}</button>`) +
        `<button class="icon-button small" data-action="proxy-edit" data-id="${escape(entry.id)}" title="${escape(t("channelEdit"))}" aria-label="${escape(t("channelEdit"))}">${icon("edit")}</button>` +
        `<button class="icon-button small" data-action="proxy-delete" data-id="${escape(entry.id)}" title="${escape(t("channelDelete"))}" aria-label="${escape(t("channelDelete"))}">${icon("trash")}</button></div></div>`;
    }
    function editor(draft) {
      const kinds = [["http", "HTTP"], ["https", "HTTPS"], ["socks5", "SOCKS5"]];
      const field = (name, label, value, extra = "", help = "") =>
        `<div class="setting-field"><label for="proxy-${name}">${escape(t(label))}</label><input id="proxy-${name}" data-proxy="${name}" value="${escape(value ?? "")}" ${extra}>${help ? `<small>${escape(t(help))}</small>` : ""}</div>`;
      return `<div class="channel-editor proxy-editor">` +
        `<h4 class="settings-subheading">${icon(draft.id ? "edit" : "plus")}${escape(draft.id ? t("proxyEditing").replace("{name}", draft.name) : t("proxyNew"))}</h4>` +
        field("paste", "proxyPaste", "", 'spellcheck="false" autocomplete="off" placeholder="socks5://user:password@host:1080"', "proxyPasteHelp") +
        `<div class="webhook-grid">` + field("name", "proxyName", draft.name, 'maxlength="32" spellcheck="false" placeholder="us-1"', "proxyNameHelp") +
        `<div class="setting-field"><label for="proxy-kind">${escape(t("proxyKind"))}</label><select id="proxy-kind" data-proxy="kind">` +
        kinds.map(([key, label]) => `<option value="${key}"${key === draft.kind ? " selected" : ""}>${label}</option>`).join("") + `</select></div></div>` +
        `<div class="webhook-grid">` + field("host", "proxyHost", draft.host, 'spellcheck="false" placeholder="proxy.example.com"') +
        field("port", "proxyPort", draft.port, 'inputmode="numeric" placeholder="1080"') + `</div>` +
        `<div class="webhook-grid proxy-login">` + field("username", "proxyUser", draft.username, 'spellcheck="false" autocomplete="off"') +
        field("password", "proxyPassword", "", `type="password" autocomplete="new-password" placeholder="${escape(draft.has_login ? t("proxyPasswordKept") : "")}"`) + `</div>` +
        (draft.has_login ? flag('data-proxy="clear_login"', t("proxyClearLogin"), false) : "") +
        field("note", "proxyNote", draft.note, 'maxlength="80"', "proxyNoteHelp") +
        `<h4 class="settings-subheading">${icon("check")}${escape(t("proxyDefaults"))}</h4>` +
        USES.map((use) => flag(`data-proxy-use="${use}"`, t("proxyDefault_" + use), (draft.defaults || []).includes(use), t("proxyDefaultHelp_" + use))).join("") +
        `<div class="channel-actions"><button class="btn primary" data-action="proxy-save">${escape(t("save"))}</button>` +
        `<button class="btn" data-action="proxy-cancel">${escape(t("cancel"))}</button></div>` +
        `<div id="proxy-form-result" class="connection-result${view.error ? " error" : ""}">${escape(view.error)}</div></div>`;
    }
    function fresh() {
      return { id: "", name: "", kind: "socks5", host: "", port: "", username: "", note: "", defaults: [], has_login: false };
    }
    function read() {
      const value = (name) => document.querySelector(`[data-proxy="${name}"]`);
      const draft = view.editing;
      return {
        proxy: { id: draft.id, name: value("name").value.trim(), kind: value("kind").value, host: value("host").value.trim(),
          port: value("port").value.trim(), note: value("note").value.trim(),
          defaults: USES.filter((use) => document.querySelector(`[data-proxy-use="${use}"]`)?.checked) },
        paste: value("paste").value.trim(),
        username: value("username").value,
        password: value("password").value,
        clear_login: !!value("clear_login")?.checked,
      };
    }

    /* A row's switch: the proxy off or back on at once. */
    async function changed(target) {
      const id = target?.dataset?.proxySwitch;
      if (!id) return false;
      target.disabled = true;
      try {
        const answer = await rpc("proxy_switch", { id, on: target.checked });
        state.settings.proxies = answer.proxies;
        delete view.checks[id];
      } catch (error) {
        toast(error.message, true);
      }
      draw();
      return true;
    }

    async function handle(action, data) {
      switch (action) {
        case "proxy-add":
          view.editing = fresh();
          view.error = "";
          draw();
          document.getElementById("proxy-paste")?.focus();
          return true;
        case "proxy-edit":
          view.editing = { ...fresh(), ...(rows().find((entry) => entry.id === data.id) || {}) };
          view.error = "";
          draw();
          document.getElementById("proxy-name")?.focus(); // in the form: Esc closes it, as every form here
          return true;
        case "proxy-cancel":
          view.editing = null;
          view.error = "";
          draw();
          return true;
        case "proxy-save": {
          const args = read();
          try {
            const answer = await rpc("proxy_save", args);
            state.settings.proxies = answer.proxies;
            view.editing = null;
            view.error = "";
            toast(t("proxySaved"));
          } catch (error) {
            view.editing = { ...view.editing, ...args.proxy, username: args.username };
            view.error = t(error.message) === error.message ? error.message : t(error.message);
          }
          draw();
          return true;
        }
        case "proxy-delete": {
          const entry = rows().find((item) => item.id === data.id);
          if (!entry || !await ask({ title: t("proxyDeleteTitle").replace("{name}", entry.name), yes: t("channelDelete") })) return true;
          const answer = await rpc("proxy_remove", { id: entry.id });
          state.settings.proxies = answer.proxies;
          delete view.checks[entry.id];
          draw();
          return true;
        }
        case "proxy-check":
          view.checks[data.id] = { busy: true };
          draw();
          try {
            view.checks[data.id] = await rpc("proxy_check", { id: data.id });
          } catch (error) {
            view.checks[data.id] = { ok: false, error: "proxyFailed", detail: error.message };
          }
          draw();
          return true;
        case "proxy-copy":
          await navigator.clipboard.writeText(data.url);
          toast(t("proxyCopied"));
          return true;
        default:
          return false;
      }
    }
    return { page, handle, changed, draw };
  } };
})();
