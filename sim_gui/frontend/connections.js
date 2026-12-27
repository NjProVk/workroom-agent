/* Saved connections (sim_gui/services/connections.py): the list at the top of Settings -> Connection, and the model menu
   under the message field, where a model of another connection takes the open chat there, and only that chat. The fields
   of Settings are those of the connection in use. */
window.Connections = (function connections() {
  "use strict";
  const SHOWN = 70, USUAL = "http://localhost:11434";
  const origin = (url) => { try { return new URL(url || USUAL).origin; } catch { return String(url || ""); } };
  const place = (url) => { try { return new URL(url || USUAL).host; } catch { return String(url || ""); } };
  const near = (url) => /^(localhost|127\.|\[::1\]|10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)/.test(place(url));

  return { create(host) {
    const { state, rpc, t, escape, icon, toast, ask, popover, closePopover, applySettings, captureSettings, redraw, shown, usage, number, refused } = host;
    const $ = (selector) => document.querySelector(selector);
    const all = () => state.settings.connections || [];
    const find = (id) => all().find((row) => row.id === id);
    const inUse = () => find(state.settings.connection);
    const lists = new Map(); // what each server said it has: id -> { host, models, busy, failed }
    let naming = null; // the name of a new connection while it is typed

    /* The connection a chat works with: a scheme's block has its own, a chat the one picked in it, any other the one in use. */
    const of = (chat) => find(chat?.overrides?.connection) || find(chat ? chat.picked?.connection : state.pickedConnection) || inUse();
    const current = () => of(state.current);

    // Settings -> Connection ------------------------------------------------------------------------------------------
    const words = (row) => [row.model || t("connectionNoModel"), place(row.host), t(row.has_key ? "connectionKey" : "connectionNoKey")].map((part) => `<bdi>${escape(part)}</bdi>`).join(" · ");
    function card(row) {
      const now = row.id === state.settings.connection, at = `data-connection="${escape(row.id)}"`;
      const small = (action, ic, label) => `<button class="icon-button small" data-action="${action}" ${at} title="${escape(t(label))}" aria-label="${escape(`${t(label)}: ${row.name}`)}">${icon(ic)}</button>`;
      return `<li class="connection-row${now ? " now" : ""}"${now ? ' aria-current="true"' : ""}>${icon(near(row.host) ? "cpu" : "globe")}<div class="connection-name"><strong>${escape(row.name)}</strong>` +
        `${now ? `<em>${escape(t("connectionNow"))}</em>` : row.imported ? `<em>${escape(t("connectionImported"))}</em>` : ""}<small>${words(row)}</small></div><div class="connection-tools">` +
        (now ? "" : `<button class="btn" data-action="connection-use" ${at} aria-label="${escape(`${t("connectionUse")}: ${row.name}`)}">${escape(t("connectionUse"))}</button>`) +
        small("connection-rename", "edit", "profileRename") + (all().length > 1 ? small("connection-delete", "trash", "profileDelete") : "") + `</div></li>`;
    }
    function section(indexing) {
      if (indexing) return `<h4 class="settings-subheading">${escape(t("connections"))}</h4><div class="setting-field"><label data-label>${escape(t("connections"))}</label><small data-help>${escape(t("connectionsHelp"))}</small></div>`;
      if (!all().length) return "";
      return `<p class="settings-description">${escape(t("connectionsHelp"))}</p><ul class="connection-list" aria-label="${escape(t("connections"))}">${all().map(card).join("")}</ul>`;
    }
    /* Over the fields: whose they are, and the way to keep them as another connection. */
    function heading() {
      const now = inUse();
      if (!now) return "";
      return `<div class="connection-head"><h4>${escape(t("connectionOwn").replace("{name}", () => now.name))}</h4>` +
        (naming === null ? `<button class="btn" data-action="connection-new">${escape(t("connectionSaveNew"))}</button>` : "") + `</div>` +
        (naming === null ? "" : `<div class="connection-new"><div class="setting-field"><label for="connection-name">${escape(t("connectionName"))}</label><div class="field-with-button">` +
          `<input id="connection-name" maxlength="60" value="${escape(naming)}" placeholder="${escape(t("connectionNameExample"))}" autocomplete="off"><button class="btn primary" data-action="connection-save">${escape(t("save"))}</button>` +
          `<button class="btn" data-action="connection-cancel">${escape(t("cancel"))}</button></div></div></div>`);
    }
    /* Under the empty key: one typed for another port of this computer, which goes nowhere by itself. */
    function offered() {
      const one = state.settings.key_offer;
      if (!one || origin(state.settingsDraft.ollama_host) !== origin(state.settings.ollama_host)) return "";
      return `<div class="connection-key"><button class="btn" data-action="connection-key-take" data-connection="${escape(one.connection)}">${icon("key")}<span>` +
        `${escape(t(one.own ? "connectionKeyOwn" : "connectionKeyTake").replace("{name}", () => one.name).replace("{host}", () => place(one.host)))}</span></button></div>`;
    }
    /* Beside a model chosen with a connection that is gone: its work does not begin. "" while all is well. */
    const lost = (row) => (row?.model && row.connection && row.connection !== "now" && all().length && !find(row.connection)
      ? `<small class="connection-lost" role="note">${icon("alert")}<span>${escape(t("connectionWorkGone").replace("{model}", () => row.model))}</span></small>` : "");
    // On the other pages that hold some of a connection's settings.
    const note = () => (all().length > 1 && inUse() ? `<p class="settings-description">${escape(t("connectionRemembers").replace("{name}", () => inUse().name))}</p>` : "");
    const capture = () => { if ($("#connection-name")) naming = $("#connection-name").value; };
    const again = (focus) => { captureSettings(); redraw(); $(focus)?.focus({ preventScroll: true }); };

    /* What is typed in the connection's fields and not saved is this connection's: it goes to no other. True: go on. */
    async function leaveFields() {
      captureSettings();
      const draft = state.settingsDraft, base = state.settingsBase, keys = state.settings.connection_keys || [];
      const changed = keys.filter((key) => !host.same(draft[key], base[key])), secret = !!(draft.api_key?.trim() || draft.clear_api_key);
      if (!changed.length && !secret) return true;
      if (!await ask({ title: t("settingsUnsavedTitle"), text: t("connectionUnsaved").replace("{name}", () => inUse().name), yes: t("discardChanges") })) return false;
      for (const key of changed) draft[key] = structuredClone(base[key]);
      delete draft.api_key;
      delete draft.clear_api_key;
      for (const key of [...changed, "api_key", "clear_api_key"]) $(`#settings-main [data-setting="${key}"]`)?.removeAttribute("data-setting"); // the old fields say no more
      return true;
    }
    /* A new address in the field: whose is it to be? "" when there is nothing to ask, null when the user thought better of it. */
    async function newAddress() {
      const { settings, settingsDraft: draft } = state, now = inUse();
      if (!now || origin(draft.ollama_host) === origin(settings.ollama_host)) return "";
      const said = await ask({ title: t("connectionAddressTitle"), text: t("connectionAddressText").replace("{name}", () => now.name), yes: t("connectionAsNew"),
        other: t("connectionMove").replace("{name}", () => now.name), danger: false, first: true });
      return said === "other" ? "change" : said ? "new" : null;
    }

    // The model menu ----------------------------------------------------------------------------------------------------
    const listOf = (row) => { const kept = lists.get(row.id); return kept?.host === row.host ? kept : { host: row.host, models: [] }; };
    function menu(anchor) {
      const now = current(), others = all().filter((row) => row !== now), many = others.length > 0, busy = state.current && state.current.status !== "idle";
      // What answers now goes on with its model, and reads what is written meanwhile.
      popover(anchor, `<div class="menu-label">${escape(t("model"))}</div>` + (busy ? `<p class="menu-note">${escape(t("connectionNext").replace("{model}", () => state.current.options?.model || ""))}</p>` : "") + `<input id="model-search" placeholder="${escape(t("modelSearch"))}" aria-label="${escape(t("modelSearch"))}" value="${escape(state.model)}">` +
        `<div class="menu-list${many ? " connection-models" : ""}" id="model-list"></div><div class="menu-separator"></div>` +
        `<button class="menu-item" data-action="refresh-models">${icon("refresh")}<span>${escape(t("refreshModels"))}</span></button><button class="menu-item" data-action="provider-settings">${icon("settings")}<span>${escape(t("configureProvider"))}</span></button>`);
      filter();
      $("#model-search").focus();
      $("#model-search").select();
      if (!(now ? listOf(now).models : state.models).length) load().catch(() => {});
    }
    const item = (model, row, chosen) => `<button class="menu-item ${chosen ? "selected" : ""}"${chosen ? ' aria-current="true"' : ""} data-action="set-model" data-value="${escape(model)}"${row ? ` data-connection="${escape(row.id)}"` : ""}>` +
      `${icon("cpu")}<span title="${escape(model)}" dir="auto">${escape(model)}</span>${chosen ? icon("check") : ""}</button>`;
    /* Drawn anew by what is typed, and when a server answers: who is among the models by then stays on the same one. */
    function filter() {
      const target = $("#model-list"), held = target?.contains(document.activeElement) && document.activeElement;
      if (!target) return;
      draw(target);
      if (held && !held.isConnected) (Access.again(held, target) || $("#model-search")).focus({ preventScroll: true });
    }
    function draw(target) {
      // The field opens with the model in use, chosen for typing over: every model is listed until then.
      const typed = $("#model-search").value.trim(), query = typed === state.model ? "" : typed, now = current();
      const fits = (models) => [...new Set(models.filter(Boolean))].filter((model) => model.toLowerCase().includes(query.toLowerCase())).slice(0, SHOWN);
      const mine = fits([state.model, ...(now ? listOf(now).models : state.models)]), kept = now && listOf(now);
      const other = all().filter((row) => row !== now).map((row) => ({ row, list: listOf(row), models: fits([row.model, ...listOf(row).models]) }));
      const own = query && !mine.includes(query) && !other.some(({ models }) => models.includes(query))
        ? `<button class="menu-item" data-action="set-model" data-value="${escape(query)}"${now ? ` data-connection="${escape(now.id)}"` : ""}>${icon("plus")}<span>${escape(t("useModel"))} ${escape(query)}</span></button>` : "";
      const failed = (list) => (list?.failed ? `<div class="sidebar-empty">${escape(t("modelsFailed"))}</div>` : "");
      // A name says what its author wished; the address says where the words go.
      const group = (row, marks, inner) => `<div role="group" aria-label="${escape([row.name, ...marks, place(row.host)].join(" · "))}"><div class="menu-label connection-label" aria-hidden="true">` +
        `<span>${[row.name, ...marks].map((part) => `<bdi>${escape(part)}</bdi>`).join(" · ")}</span><small dir="ltr">${escape(place(row.host))}</small></div>${inner}</div>`;
      const marks = (row) => (row.imported ? [t("connectionImported")] : []);
      const read = usage(), chat = state.current?.messages?.length > 0 && read.used > 0;
      const list = (kept?.failed && !other.length ? failed(kept) : "") + own + mine.map((model) => item(model, now, model === state.model)).join("") +
        (!mine.length && !query && !kept?.failed ? `<div class="sidebar-empty">${escape(t("noModels"))}</div>` : "");
      if (!other.length) {
        target.innerHTML = list;
        return;
      }
      target.innerHTML = (mine.length || own || !query ? group(now, [t("connectionNow"), ...marks(now)], failed(kept) + list) : "") +
        (chat && other.some(({ models }) => models.length) ? `<p class="menu-note">${escape(t("connectionReads").replace("{count}", number(read.used)))}</p>` : "") +
        other.filter(({ models }) => models.length || !query).map(({ row, list: known, models }) => group(row, marks(row),
          (chat && row.window && read.used > row.window ? `<p class="menu-note">${escape(t("connectionLonger").replace("{window}", number(row.window)))}</p>` : "") +
          models.map((model) => item(model, row, false)).join("") + failed(known) +
          (known.models.length || query ? "" : `<button class="menu-item connection-more" data-action="connection-models" data-connection="${escape(row.id)}"${known.busy ? " disabled" : ""}>` +
            `${known.busy ? '<span class="spinner"></span>' : icon("chevron-down")}<span>${escape(t(known.busy ? "modelsAsking" : "connectionShowAll"))}</span></button>`))).join("");
    }
    /* The models of a connection's server, asked with its own key; without one, of the open chat's. */
    async function load(id = current()?.id) {
      const row = find(id);
      if (row) lists.set(row.id, { ...listOf(row), busy: true });
      if (row !== current()) filter();
      const result = await rpc("models", row ? { connection: row.id } : {}).catch((error) => ({ connected: false, models: [], error: error.message }));
      if (row) lists.set(row.id, { host: row.host, models: result.models || [], failed: !result.connected });
      if (!row || row === inUse()) state.models = result.models || [];
      filter();
      return result;
    }
    /* A model for the open chat, or for the one the next message makes. */
    async function pick(model, id) {
      const row = find(id), chat = state.current;
      if (row && chat) {
        try {
          const picked = await rpc("pick_model", { id: chat.id, connection: row.id, model });
          if (state.current?.id !== chat.id) return;
          state.current.picked = picked;
        } catch (error) {
          toast(refused(error), true);
          return;
        }
      } else if (row) state.pickedConnection = row.id;
      state.model = model;
      shown();
    }

    // What the user does -------------------------------------------------------------------------------------------------
    async function apply(method, args) {
      await applySettings(() => rpc(method, args));
      redraw();
    }
    async function handle(action, data, button) {
      if (!action.startsWith("connection-")) return false;
      const row = find(data.connection);
      switch (action) {
        case "connection-models": {
          await load(row.id);
          ($(`#model-list [data-connection="${CSS.escape(row.id)}"]`) || $("#model-search"))?.focus({ preventScroll: true });
          return true;
        }
        case "connection-use":
          if (!await leaveFields()) return true;
          naming = null;
          await apply("connection_use", { connection: row.id });
          $(`[data-action="connection-rename"][data-connection="${CSS.escape(row.id)}"]`)?.focus({ preventScroll: true });
          Access.say(t("connectionOn").replace("{name}", () => row.name));
          return true;
        case "connection-key-take":
          if (!await leaveFields()) return true;
          await apply("connection_key_take", { connection: row.id });
          $("#setting-api_key")?.focus({ preventScroll: true });
          toast(t("connectionKeyTaken"));
          return true;
        case "connection-new":
          naming = "";
          again("#connection-name");
          return true;
        case "connection-cancel":
          naming = null;
          again('[data-action="connection-new"]');
          return true;
        case "connection-save": {
          captureSettings();
          const field = $("#connection-name"), name = naming.trim();
          if (!name) return FieldWrong.show(field, t("wrongNoName")), true;
          const values = { ...state.settingsDraft };
          try {
            await applySettings(() => rpc("connection_save", { name, values }));
          } catch (error) {
            if (!error.wrong?.key?.startsWith("wrongName")) throw error;
            return FieldWrong.show($("#connection-name"), error.message), true;
          }
          naming = null;
          delete state.settingsDraft.api_key;
          $('#settings-main [data-setting="api_key"]')?.removeAttribute("data-setting");
          redraw();
          $('[data-action="connection-new"]')?.focus({ preventScroll: true });
          toast(t("connectionOn").replace("{name}", () => name));
          return true;
        }
        case "connection-rename": {
          const box = button.closest(".connection-row").querySelector(".connection-name");
          box.innerHTML = `<input class="connection-rename" maxlength="60" value="${escape(row.name)}" aria-label="${escape(t("connectionName"))}">`;
          const input = box.querySelector("input");
          let over = false;
          const done = async (keep) => {
            if (over) return;
            const name = input.value.trim();
            if (keep && name && name !== row.name) {
              try {
                over = true;
                await applySettings(() => rpc("connection_rename", { connection: row.id, name }));
              } catch (error) {
                over = false;
                return FieldWrong.show(input, error.message);
              }
            }
            over = true;
            again(`[data-action="connection-rename"][data-connection="${CSS.escape(row.id)}"]`);
          };
          input.addEventListener("keydown", (event) => {
            if (!["Enter", "Escape"].includes(event.key)) return;
            event.preventDefault();
            event.stopPropagation();
            done(event.key === "Enter");
          });
          input.addEventListener("blur", () => { if (input.isConnected) done(true); });
          input.focus();
          input.select();
          return true;
        }
        case "connection-delete": {
          const users = await rpc("connection_users", { connection: row.id });
          const text = t("connectionDeleteText") + (users.length ? " " + t("connectionDeleteUsers").replace("{list}", () => users.map((one) => `${t(one.kind)}: ${one.names.join(", ")}`).join("; ")) : "");
          if (!await ask({ title: t("connectionDeleteAsk").replace("{name}", () => row.name), text, yes: t("profileDelete") })) return true;
          if (row.id === state.settings.connection && !await leaveFields()) return true;
          await apply("connection_delete", { connection: row.id });
          $('.connection-row [data-action="connection-rename"]')?.focus({ preventScroll: true });
          return true;
        }
      }
      return false;
    }
    document.addEventListener("keydown", (event) => {
      if (event.target.id !== "connection-name" || !["Enter", "Escape"].includes(event.key)) return;
      event.preventDefault();
      event.stopPropagation();
      $(`[data-action="connection-${event.key === "Enter" ? "save" : "cancel"}"]`)?.click();
    }, true);
    // The palette: the other connections, for the open chat.
    const commands = (every) => (every || all().length > 1 ? all().filter((row) => every || row !== current()).map((row) =>
      ({ id: "connection:" + row.id, icon: "globe", label: `${t("provider")}: ${row.name}`, hint: "", note: place(row.host), help: place(row.host), still: true, says: `${t("provider")}: ${row.name}`, run: () => pick(row.model, row.id) })) : []);
    return { of, current, section, heading, note, lost, offered, capture, newAddress, menu, filter, load, pick, handle, commands, reset: () => { naming = null; } };
  } };
})();
