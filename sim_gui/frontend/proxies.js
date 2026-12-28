/* Settings -> Proxies: the user's proxies. Each gets an address on this computer (127.0.0.1 and a
   port) that the agent, the browser and commands use with no password; the app logs in to the real
   proxy itself, with the login kept in the system's store. The page never has the saved password:
   a field left empty keeps it. Changes apply at once (and to chats from their next message). The
   switch on a row turns a proxy off for a while: its address stays its own for when it is back. */
window.ProxiesPage = (function proxiesPage() {
  "use strict";
  const USES = ["http", "browser", "console"];
  const KIND = "socks5"; // shown until a kind is chosen or pasted
  // Which field a refusal is about (services/proxies.py).
  const ABOUT = { proxyBadName: "name", proxyNameTaken: "name", proxyBadKind: "kind", proxyBadHost: "host", proxyCircle: "host", proxyBadPort: "port" };

  /* A proxy as its provider gives it, in parts: kind://login:password@host:port, host:port:login:password or
     host:port. null: not one. What the line does not say is left out. */
  function parse(text) {
    const value = String(text || "").trim(), plain = value.match(/^([^\s:@/]+):(\d+):([^:\s]+):(\S+)$/);
    if (plain) return { host: plain[1], port: plain[2], username: plain[3], password: plain[4] };
    const parts = value.match(/^(?:([a-z][a-z0-9]*):\/\/)?(?:([^\s:@/]*)(?::([^\s/]*))?@)?(\[[^\]]+\]|[^\s:@/]+):(\d+)\/?$/i);
    if (!parts) return null;
    const scheme = (parts[1] || "http").toLowerCase(), kind = { socks5h: "socks5", socks: "socks5" }[scheme] || scheme;
    if (!["http", "https", "socks5"].includes(kind)) return null;
    const plainly = (part) => { try { return decodeURIComponent(part || ""); } catch { return part || ""; } };
    return { ...(parts[1] ? { kind } : {}), host: parts[4].replace(/^\[|\]$/g, ""), port: parts[5],
      ...(parts[2] || parts[3] ? { username: plainly(parts[2]), password: plainly(parts[3]) } : {}) };
  }

  return { parse, create(host) {
    const { state, rpc, t, escape, icon, toast, ask } = host;
    const view = { editing: null, before: "", checks: {}, error: "" };
    const rows = () => state.settings.proxies || [];

    function page() {
      return `<p class="settings-description">${escape(t("proxiesDescription"))}</p><div id="proxies-root" class="channels">${body()}</div>`;
    }
    function draw() {
      const root = document.getElementById("proxies-root");
      if (!root) return;
      Redraw.into(root, body(), true);
      root.querySelectorAll("select").forEach(InlineSelect.attach);
    }
    const flag = (attributes, text, on, help = "") =>
      `<label class="channel-flag"><span>${escape(text)}${help ? `<small>${escape(help)}</small>` : ""}</span><input class="switch" type="checkbox" ${attributes}${on ? " checked" : ""}></label>`;

    function body() {
      if (view.editing) return editor(view.editing);
      return `<div class="channel-list" data-last='[data-action="proxy-add"]'>${rows().map(row).join("") || `<div class="settings-empty">${escape(t("proxiesEmpty"))}</div>`}</div>` +
        `<div class="channel-actions"><button class="btn primary" data-action="proxy-add">${icon("plus")}${escape(t("proxiesAdd"))}</button></div>` +
        `<p class="settings-description">${escape(t("proxiesHow"))}</p>`;
    }
    const outcome = (check) => (check.busy ? t("proxyChecking") : check.ok ? t("proxyWorks").replace("{ip}", check.ip || "?").replace("{country}", check.country || "?")
      : t(check.error || "proxyFailed") + (check.detail ? " — " + check.detail : ""));
    function row(entry) {
      const on = entry.enabled !== false;
      const uses = (entry.defaults || []).map((use) => `<span class="channel-badge">${escape(t("proxyUse_" + use))}</span>`).join("");
      const check = view.checks[entry.id];
      const result = !check ? "" : `<small${check.busy ? "" : ` class="${check.ok ? "proxy-ok" : "proxy-failed"}"`}>${escape(outcome(check))}</small>`;
      return `<div class="channel-row${on ? "" : " off"}" data-proxy-row="${escape(entry.id)}"><div class="channel-main"><strong>${escape(entry.name)}</strong>` +
        `<span class="channel-kind">${escape(Way.dots(entry.kind.toUpperCase(), `${entry.host}:${entry.port}`, entry.has_login && t("proxyWithLogin")))}</span>` +
        uses + (entry.note ? `<small>${escape(entry.note)}</small>` : "") +
        (!on ? `<small>${escape(t("proxyIsOff"))}</small>`
          : entry.url ? `<small>${escape(t("proxyLocal"))} <code>${escape(entry.url)}</code></small>` : `<small class="proxy-failed">${escape(t("proxyNotRunning"))}</small>`) +
        (on ? result : "") + `</div><div class="channel-buttons">` +
        // What goes with a proxy switched off stands first, so that the switch stays under the mouse.
        (on && entry.url ? `<button class="icon-button small" data-action="proxy-copy" data-url="${escape(entry.url)}" title="${escape(t("proxyCopy"))}" aria-label="${escape(t("proxyCopy"))}">${icon("copy")}</button>` : "") +
        (!on ? "" : `<button class="icon-button small" data-action="proxy-check" data-id="${escape(entry.id)}" title="${escape(t("proxyCheck"))}" aria-label="${escape(t("proxyCheck"))}">${icon("activity")}</button>`) +
        `<input class="switch" type="checkbox" data-proxy-switch="${escape(entry.id)}"${on ? " checked" : ""} title="${escape(t(on ? "proxySwitchOff" : "proxySwitchOn"))}" aria-label="${escape(t("proxySwitch").replace("{name}", entry.name))}">` +
        `<button class="icon-button small" data-action="proxy-edit" data-id="${escape(entry.id)}" title="${escape(t("channelEdit"))}" aria-label="${escape(t("channelEdit"))}">${icon("edit")}</button>` +
        `<button class="icon-button small" data-action="proxy-delete" data-id="${escape(entry.id)}" title="${escape(t("channelDelete"))}" aria-label="${escape(t("channelDelete"))}">${icon("trash")}</button></div></div>`;
    }
    function editor(draft) {
      const kinds = [["http", "HTTP"], ["https", "HTTPS"], ["socks5", "SOCKS5"]];
      const field = (name, label, value, extra = "", help = "") =>
        `<div class="setting-field"><label for="proxy-${name}">${escape(t(label))}</label><input id="proxy-${name}" data-proxy="${name}" value="${escape(value ?? "")}" ${extra}>${help ? `<small>${escape(t(help))}</small>` : ""}</div>`;
      return `<div class="channel-editor proxy-editor" data-then="${escape(`[data-action="proxy-edit"][data-id="${CSS.escape(draft.id)}"]|[data-action="proxy-add"]`)}">` +
        `<h4 class="settings-subheading">${icon(draft.id ? "edit" : "plus")}${escape(draft.id ? t("proxyEditing").replace("{name}", draft.name) : t("proxyNew"))}</h4>` +
        field("paste", "proxyPaste", draft.paste, 'spellcheck="false" autocomplete="off" placeholder="socks5://user:password@host:1080"', "proxyPasteHelp") +
        `<div class="webhook-grid">` + field("name", "proxyName", draft.name, 'maxlength="32" spellcheck="false" placeholder="us-1"', "proxyNameHelp") +
        `<div class="setting-field"><label for="proxy-kind">${escape(t("proxyKind"))}</label><select id="proxy-kind" data-proxy="kind">` +
        kinds.map(([key, label]) => `<option value="${key}"${key === (draft.kind || KIND) ? " selected" : ""}>${label}</option>`).join("") + `</select></div></div>` +
        `<div class="webhook-grid">` + field("host", "proxyHost", draft.host, 'spellcheck="false" placeholder="proxy.example.com"') +
        field("port", "proxyPort", draft.port, 'inputmode="numeric" placeholder="1080"') + `</div>` +
        `<div class="webhook-grid proxy-login">` + field("username", "proxyUser", draft.username, 'spellcheck="false" autocomplete="off"') +
        field("password", "proxyPassword", draft.password, `type="password" autocomplete="new-password" placeholder="${escape(draft.has_login ? t("proxyPasswordKept") : "")}"`) + `</div>` +
        (draft.has_login ? flag('data-proxy="clear_login"', t("proxyClearLogin"), draft.clear_login) : "") +
        field("note", "proxyNote", draft.note, 'maxlength="80"', "proxyNoteHelp") +
        `<h4 class="settings-subheading">${icon("check")}${escape(t("proxyDefaults"))}</h4>` +
        USES.map((use) => flag(`data-proxy-use="${use}"`, t("proxyDefault_" + use), (draft.defaults || []).includes(use), t("proxyDefaultHelp_" + use))).join("") +
        `<div class="channel-actions"><button class="btn primary" data-action="proxy-save">${escape(t("save"))}</button>` +
        `<button class="btn" data-action="proxy-cancel">${escape(t("cancel"))}</button></div>` +
        `<div id="proxy-form-result" class="connection-result${view.error ? " error" : ""}">${escape(view.error)}</div></div>`;
    }
    function fresh() {
      const taken = new Set(rows().map((entry) => entry.name));
      let number = 1;
      while (taken.has("proxy-" + number)) number++;
      return { id: "", name: "proxy-" + number, kind: "", host: "", port: "", username: "", note: "", defaults: [], has_login: false };
    }
    function edit(entry) {
      view.editing = { ...entry, paste: "", password: "", clear_login: false };
      view.before = JSON.stringify(view.editing);
      view.error = "";
      draw();
    }
    /* The form's fields into what is edited: it is drawn anew when another page was looked at meanwhile. */
    function capture() {
      const value = (name) => document.querySelector(`[data-proxy="${name}"]`);
      if (!view.editing || !value("name")) return;
      for (const name of ["paste", "name", "host", "username", "password", "note"]) view.editing[name] = value(name).value.trim();
      const port = value("port").value.trim();
      if (port !== String(view.editing.port ?? "")) view.editing.port = port;
      if (view.editing.kind || value("kind").value !== KIND) view.editing.kind = value("kind").value;
      view.editing.clear_login = !!value("clear_login")?.checked;
      const uses = USES.filter((use) => document.querySelector(`[data-proxy-use="${use}"]`)?.checked);
      if (uses.some((use) => !(view.editing.defaults || []).includes(use)) || uses.length !== (view.editing.defaults || []).length) view.editing.defaults = uses;
    }
    const unsaved = () => !!view.editing && JSON.stringify(view.editing) !== view.before;
    /* Keeps the open form; false when it cannot be kept yet, and what is wrong is said in it. */
    async function save() {
      capture();
      const { id, name, kind, host: address, port, note, defaults, paste, username, password, clear_login } = view.editing;
      try {
        const answer = await rpc("proxy_save", { proxy: { id, name, kind: kind || KIND, host: address, port, note, defaults: defaults || [] },
          paste, username: username || "", password, clear_login });
        state.settings.proxies = answer.proxies;
        view.editing = null;
        view.error = "";
        toast(t("proxySaved"));
      } catch (error) {
        const text = t(error.message), field = document.querySelector(`[data-proxy="${ABOUT[error.message]}"]`);
        view.error = ABOUT[error.message] ? "" : text;
        if (field) {
          FieldWrong.show(field, text);
          return false;
        }
      }
      draw();
      if (view.error) Access.say(view.error);
      return !view.editing;
    }

    /* A line pasted whole goes into the fields it is made of, and its own is empty again: what is saved is
       what the fields show. */
    function spread(input) {
      const parts = parse(input.value);
      if (!parts) return;
      // A line without a kind is an ordinary HTTP proxy, unless a kind was chosen.
      capture();
      if (!parts.kind && !view.editing.kind) parts.kind = "http";
      input.value = "";
      for (const [name, value] of Object.entries(parts)) {
        const field = document.querySelector(`[data-proxy="${name}"]`);
        field.value = value;
        if (name === "kind") InlineSelect.refresh(field);
      }
      input.closest(".setting-field").querySelector("small").textContent = t("proxyPasted");
      Access.say(t("proxyPasted"));
    }
    document.addEventListener("paste", (event) => {
      if (event.target.id === "proxy-paste") setTimeout(() => spread(event.target));
    });

    /* A row's switch: the proxy off or back on at once. */
    async function changed(target) {
      if (target?.id === "proxy-paste") spread(target);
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
          edit(fresh());
          document.getElementById("proxy-paste")?.focus();
          return true;
        case "proxy-edit":
          edit({ ...fresh(), ...(rows().find((entry) => entry.id === data.id) || {}) });
          document.getElementById("proxy-name")?.focus(); // in the form: Esc closes it, as every form here
          return true;
        case "proxy-cancel":
          view.editing = null;
          view.error = "";
          draw();
          return true;
        case "proxy-save":
          await save();
          return true;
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
          Access.say(t("proxyChecking"));
          try {
            view.checks[data.id] = await rpc("proxy_check", { id: data.id });
          } catch (error) {
            view.checks[data.id] = { ok: false, error: "proxyFailed", detail: error.message };
          }
          capture(); // a form may have been opened meanwhile
          draw();
          Access.say(outcome(view.checks[data.id]));
          return true;
        case "proxy-copy":
          await navigator.clipboard.writeText(data.url);
          toast(t("proxyCopied"));
          return true;
        default:
          return false;
      }
    }
    return { page, handle, changed, draw, capture, unsaved, flush: async () => !unsaved() || save(), reset: () => { view.editing = null; view.error = ""; } };
  } };
})();
