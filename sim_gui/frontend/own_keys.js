/* Keys of the user's own (Settings -> Hotkeys). A key does what any line of the command palette does, opens a chat, a folder or
   a site, puts a text into the message field, or starts a task, a scheme or an action. Changes made in Settings go to its
   draft and are kept with Save; a key given from the palette is kept at once. */
"use strict";
window.OwnKeys = (() => {
  // What edits or sends a text, makes the page larger, or is the window's and the system's own: never a key of the user's.
  const KEPT = new RegExp(`^(?:${[
    String.raw`Ctrl\+(?:Shift\+)?(?:[ACTVWXYZ]|Arrow\w+|Home|End|Backspace|Delete|Insert|Escape|0|Minus|Equal|Numpad(?:0|Add|Subtract))`,
    String.raw`Ctrl\+Shift\+N|Ctrl\+Alt\+(?:Delete|Tab)`,
    String.raw`Alt\+(?:Shift\+)?(?:F4|Tab|Escape|Space|Backspace|Numpad\d)`,
    String.raw`(?:\w+\+)*(?:Numpad)?Enter`,
  ].join("|")})$`);
  // What is chosen by a value of its own: the icon, what it does, what its field is called.
  const SPECIAL = {
    text: ["edit", "ownKeyText", "commandText"], chat: ["chat", "trayAction_chat", "trayAction_chatValue"], folder: ["folder", "trayAction_folder", "trayAction_folderValue"],
    url: ["globe", "trayAction_url", "trayAction_urlValue"], task: ["clock", "trayAction_task", "trayAction_taskValue"], scheme: ["layers", "ownKeyScheme", "schemes"], shown: ["zap", "ownKeyShown", "shownTitle"],
  };

  return { create(host) {
    const { state, rpc, t, escape, icon, toast, renderSettings, closeModal } = host;
    const $ = (selector) => document.querySelector(selector);
    const filled = (key, values) => Object.entries(values).reduce((text, [name, value]) => text.replace(`{${name}}`, () => value), t(key));
    const list = (values = state.settings) => (Array.isArray(values?.own_shortcuts) ? values.own_shortcuts : []);
    const caps = (keys) => `<span class="own-key-caps">${host.keyName(keys).split(/(?<=.)\+(?=.)/).map((one) => `<kbd>${escape(one)}</kbd>`).join("")}</span>`;
    const wrongly = (error) => toast(error.message, true);
    /* The open form: a row on its way into the list. at: what it was made from (null: a new one); was: how it began; takes: who
       gives the key up for it; sign: what the press writes, where it writes something; values: what it changes, when it stands
       by itself over the palette and not in Settings. */
    let form = null;
    const kept = () => form?.values || state.settingsDraft || state.settings;

    /* -- What there is ------------------------------------------------------------------------------------------------------ */
    /* The places in Settings: "tab/key" is a setting, "tab" its page (which alone has no section it stands in). */
    const placeOf = (one) => (one.key ? `${one.tab}/${one.key}` : one.section === undefined ? one.tab : "");
    function settingOf(value) {
      const [, key] = value.split("/"), rows = host.settingsRows();
      return rows.find((one) => placeOf(one) === value) || (key && rows.find((one) => one.key === key)); // it has moved to another page since
    }
    const whereIs = (one) => (one.section === undefined ? t("settings") : Way.dots(t(one.tab), one.section));
    const things = {
      chat: () => state.sessions.filter((one) => !one.archived).map((one) => [one.id, one.title]),
      task: () => ((state.settingsDraft || state.settings).schedules || []).map((one) => [one.id, one.name]),
      scheme: () => host.schemes().map((one) => [one.id, one.name]), shown: () => host.actions().map((one) => [one.id, one.name]),
    };
    /* What a row does, as a person reads it; gone: what it was for is no more. */
    function look(row) {
      const [glyph, label] = SPECIAL[row.action] || [row.action === "command" ? "command" : row.action === "switch" ? "sliders" : "settings", ""];
      const gone = { icon: glyph, title: row.label || (label && t(label)) || row.value, gone: true };
      switch (row.action) {
        case "command": {
          const found = host.commands(true).find((one) => one.id === row.value);
          return found ? { icon: found.icon, title: found.name || found.label, help: found.help || "" } : gone;
        }
        case "setting": {
          const found = settingOf(row.value);
          return found ? { icon: glyph, title: found.label, help: found.section === undefined ? t("settings") : Way.dots(t("settings"), whereIs(found)) } : gone;
        }
        case "switch": {
          const found = state.settings.switchable?.includes(row.value) && host.settingsRows().find((one) => one.key === row.value);
          return found ? { icon: glyph, title: found.label, help: t("ownKeySwitch") } : gone;
        }
        case "text": return { icon: glyph, title: t(label), help: Way.dots(filled("shownQuoted", { text: row.value.replace(/\s+/g, " ").slice(0, 90) }), row.send && t("ownKeySends")) };
        case "folder": case "url": return { icon: glyph, title: row.value, help: t(label) };
        default: {
          const all = row.action === "chat" ? state.sessions.map((one) => [one.id, one.title]) : things[row.action](), found = all.find(([id]) => id === row.value);
          return found ? { icon: glyph, title: found[1] || t("untitled"), help: t(label) } : gone;
        }
      }
    }
    /* The same in one line, for the sheet of keys. */
    function brief(row) {
      const { title, help, gone } = look(row), pair = (one, other) => `${Way.apart(one)}: ${Way.apart(other)}`;
      if (gone) return pair(title, t("ownKeyNoMore"));
      return row.action === "command" ? title : row.action === "setting" ? Way.dots(help, title) : ["switch", "text"].includes(row.action) ? pair(title, help) : pair(help, title);
    }

    /* What can be chosen: the lines of the palette, before them what is wanted most, after them the things by their names. */
    function choices(query) {
      const words = query.toLowerCase().split(/\s+/).filter(Boolean), commands = host.commands(true);
      const line = (one) => ({ id: "command:" + one.id, icon: one.icon, label: one.name || one.label, help: one.help || "", side: t("ownKeyCommand") });
      const rows = [...commands.filter((one) => one.often).map(line),
        ...Object.entries(SPECIAL).filter(([action]) => !things[action] || things[action]().length).map(([action, [glyph, label]]) => ({ id: action + ":", icon: glyph, label: t(label), help: "", side: "" }))];
      if (words.length) {
        rows.push(...commands.filter((one) => !one.often).map(line));
        for (const one of host.settingsRows()) if (placeOf(one)) rows.push({ id: "setting:" + placeOf(one), icon: "settings", label: one.label, help: whereIs(one), side: t("ownKeySetting") });
        for (const [action, all] of Object.entries(things))
          rows.push(...all().map(([id, name]) => ({ id: `${action}:${id}`, icon: SPECIAL[action][0], label: name || t("untitled"), help: t(SPECIAL[action][1]), side: "" })));
      }
      const every = (text) => words.every((word) => text.toLowerCase().includes(word));
      const found = rows.filter((one) => every(`${one.label} ${one.help} ${one.side}`)), named = found.filter((one) => every(one.label));
      return [...named, ...found.filter((one) => !named.includes(one))].slice(0, 60);
    }
    function options() {
      const rows = choices(form.query), begun = !!form.query.trim(), group = (key) => (begun ? "" : `<div class="own-key-group" role="presentation">${escape(t(key))}</div>`);
      form.active = Math.min(form.active, Math.max(0, rows.length - 1));
      return group("ownKeyOften") + (rows.map((one, at) => `<button type="button" class="own-key-option${at === form.active ? " active" : ""}" data-action="own-key-pick" data-id="${escape(one.id)}">${icon(one.icon)}` +
        `<span>${escape(one.label)}${one.help ? ` <small>${escape(one.help)}</small>` : ""}</span><em>${escape(one.side)}</em></button>`).join("") ||
        `<div class="settings-empty">${escape(t("noResults"))}</div>`) + group("ownKeyMore");
    }
    function pick(id) {
      const at = id.indexOf(":"), action = id.slice(0, at), value = id.slice(at + 1), key = action === "setting" ? value.split("/")[1] : "";
      Object.assign(form, { action, value, send: false, lacks: "" }, key && state.settings.switchable?.includes(key) ? { action: "switch", value: key } : {});
    }

    /* -- The form ----------------------------------------------------------------------------------------------------------- */
    /* What is wrong with a press, or null. owner: who has it now; app: that is an action of the app, by its name; firm: it
       cannot be left without the key. */
    function judge(keys) {
      if (!/^(?:Ctrl|Alt|Meta)\+/.test(keys) && !/^(?:Shift\+)?F(?:[1-9]|1[0-2])$/.test(keys)) return { text: t("ownKeyNeeds") };
      if (KEPT.test(keys) || (host.mac ? /^Ctrl\+(?:Alt\+|Shift\+)?(?:[HMQ]|Space)$/ : /\bMeta\+/).test(keys)) return { text: t("ownKeyKept") };
      const own = list(kept()).find((row) => row.keys === keys && row.id !== form.id);
      if (own) return { owner: own.id, text: filled("ownKeyTaken", { name: look(own).title }), left: look(own).title };
      const app = host.keyOwner(keys, kept());
      return app ? { owner: "app", app: app.action, firm: app.firm, text: filled("ownKeyTaken", { name: app.label }), left: app.label } : null;
    }
    const wrong = () => {
      if (form.sign) return form.sign;
      const found = form.keys ? judge(form.keys) : null;
      return found?.owner && found.owner === form.takes ? null : found;
    };
    /* Free ones on the same key, but for those that write a sign: Alt alone on a Mac, Ctrl+Alt where this key has been seen to. */
    const near = (keys) => (host.mac ? ["Ctrl+Shift+", "Ctrl+Alt+", "Meta+"] : ["Alt+", "Ctrl+Shift+", "Alt+Shift+", ...(form.sign ? [] : ["Ctrl+Alt+"])])
      .map((held) => held + keys.split("+").pop()).filter((one) => one !== keys && !judge(one)).slice(0, 2);
    function said(bad) {
      const note = (text, sign = "check", kind = "") => `<span class="own-key-said${kind}">${icon(sign)}<span>${escape(text)}</span></span>`;
      if (bad) return note(bad.text, "alert", " bad");
      if (!form.keys) return form.lacks === "keys" ? note(t("shortcutCapture"), "alert", " bad") : "";
      const left = form.takes ? judge(form.keys)?.left : "";
      return note(left ? filled("ownKeyTakes", { name: left }) : t("ownKeyFree"));
    }
    function valueField() {
      const at = `id="own-key-value"`;
      if (form.action === "text") return `<textarea ${at} rows="4" maxlength="20000">${escape(form.value)}</textarea><small data-help>${escape(t("ownKeyTextHelp"))}</small>`;
      if (form.action === "folder") return `<div class="field-with-button"><input ${at} value="${escape(form.value)}" placeholder="F:/work/project" spellcheck="false">` +
        `<button type="button" class="btn" data-action="own-key-folder">${icon("folder")}${escape(t("browse"))}</button></div>`;
      if (form.action === "url") return `<input ${at} value="${escape(form.value)}" placeholder="https://" spellcheck="false">`;
      const rows = things[form.action]();
      if (!rows.length) return `<div class="settings-empty">${escape(t(form.action === "task" ? "trayNoTasksYet" : "noResults"))}</div>`;
      if (form.value && !rows.some(([id]) => id === form.value)) rows.unshift([form.value, look(form).title]); // a chat in the archive
      return `<select ${at}>${form.value ? "" : `<option value="">—</option>`}${rows.map(([id, name]) => `<option value="${escape(id)}" ${id === form.value ? "selected" : ""}>${escape(name || t("untitled"))}</option>`).join("")}</select>`;
    }
    /* The setting behind what is chosen, when a key can turn it on and off as well as open it. */
    const switchOf = () => (form.action === "switch" ? form.value : form.action === "setting" && state.settings.switchable?.includes(form.value.split("/")[1]) ? form.value.split("/")[1] : "");
    function chosen() {
      const special = SPECIAL[form.action], seen = special ? { icon: special[0], title: t(special[1]) } : look(form), both = switchOf();
      return `<div class="own-key-chosen">${icon(seen.icon)}<span>${escape(seen.title)}${seen.help && !both ? ` <small>${escape(seen.help)}</small>` : ""}</span>` +
        `<button type="button" class="link-button" data-action="own-key-other">${escape(t("ownKeyOther"))}</button></div>` +
        (both ? `<div class="own-key-ways" role="radiogroup" aria-label="${escape(t("ownKeyDo"))}">${[["switch", "ownKeySwitch"], ["setting", "ownKeyOpenPlace"]].map(([way, label]) =>
          `<label><input type="radio" name="own-key-way" value="${way}" ${form.action === way ? "checked" : ""}><span>${escape(t(label))}</span></label>`).join("")}</div>` : "");
    }
    function card() {
      const bad = wrong(), field = SPECIAL[form.action], free = bad ? near(form.sign?.near || form.keys) : [];
      return `<div class="prompt-editor own-key-form" id="own-key-form"><div class="setting-field"><label for="own-key-press">${escape(t("ownKeyPress"))}</label>` +
        `<div class="own-key-press${bad || (form.lacks === "keys" && !form.keys) ? " bad" : ""}">${form.keys ? caps(form.keys) : ""}` +
        `<input id="own-key-press" readonly data-own-press value="${escape(host.keyName(form.keys))}" placeholder="${escape(bad ? "" : t("shortcutCapture"))}" autocomplete="off" aria-describedby="own-key-said own-key-press-help"${bad ? ' aria-invalid="true"' : ""}>` +
        `<span id="own-key-said" role="status">${said(bad)}</span></div>` +
        (free.length || (bad?.owner && !bad.firm) ? `<div class="own-key-near">${bad.owner && !bad.firm ? `<button type="button" class="btn" data-action="own-key-take">${escape(t("ownKeyTake"))}</button>` : ""}` +
          (free.length ? `<span>${escape(t("ownKeyNear"))}</span>${free.map((one) => `<button type="button" class="btn" data-action="own-key-try" data-keys="${one}">${escape(host.keyName(one))}</button>`).join("")}` : "") + `</div>` : "") +
        `<small data-help id="own-key-press-help">${escape(t("ownKeyPressHelp"))}</small></div>` +
        `<div class="setting-field"><label${form.action ? "" : ' for="own-key-find"'}>${escape(t("ownKeyDo"))}</label>` + (form.action ? chosen()
          : `<div class="own-key-finder"><div class="own-key-find">${icon("search")}<input id="own-key-find" role="combobox" aria-expanded="true" value="${escape(form.query)}" placeholder="${escape(t("ownKeyFind"))}" autocomplete="off" spellcheck="false"></div>` +
            `<div class="own-key-options" id="own-key-options">${options()}</div></div>`) + `</div>` +
        (field ? `<div class="setting-field"><label for="own-key-value">${escape(t(field[2]))}</label>${valueField()}</div>` : "") +
        (form.action === "text" ? `<div class="setting-toggle"><span><strong>${escape(t("ownKeySend"))}</strong><small>${escape(t("ownKeySendHelp"))}</small></span><input class="switch" type="checkbox" id="own-key-send" ${form.send ? "checked" : ""} aria-label="${escape(t("ownKeySend"))}"></div>` : "") +
        `<div class="prompt-editor-actions"><span class="prompt-error" id="own-key-error" role="alert">${escape(form.lacks && form.lacks !== "keys" ? t(form.lacks) : "")}</span>` +
        `<button type="button" class="btn" data-action="own-key-cancel">${escape(t("cancel"))}</button><button type="button" class="btn primary" data-action="own-key-done"${bad ? " disabled" : ""}>${escape(t(form.at ? "promptDone" : "add"))}</button></div></div>`;
    }
    /* The form drawn anew where it stands; the keyboard stays on what it was on, or goes on to what is named. */
    function draw(next = "") {
      const at = document.activeElement?.id;
      if (!form || !$("#own-key-form")) return;
      if (form.values) {
        $("#own-key-form").outerHTML = card();
        host.dress();
      } else renderSettings();
      dressed();
      if (next) $(next)?.focus();
      else if (at) document.getElementById(at)?.focus({ preventScroll: true });
    }
    function dressed() {
      const all = $("#own-key-options");
      if (!all || all.dataset.dressed) return;
      all.dataset.dressed = "true";
      host.listed($("#own-key-find"), all, ".own-key-option");
      all.addEventListener("pointermove", (event) => { const at = [...all.querySelectorAll(".own-key-option")].indexOf(event.target.closest(".own-key-option")); if (at >= 0) mark(at); });
    }
    function mark(at) {
      form.active = at;
      document.querySelectorAll("#own-key-options .own-key-option").forEach((one, position) => one.classList.toggle("active", position === at));
    }
    const NEXT = "#own-key-find, #own-key-value, .own-key-ways input:checked, [data-action='own-key-done']"; // what comes after the press
    const SAID = ["keys", "action", "value", "send"];
    function begin(row = null, values = null) {
      const now = { id: "", keys: "", action: "", value: "", send: false, ...(row || {}) };
      if (row && look(row).gone) Object.assign(now, { action: things[row.action]?.().length ? row.action : "", value: "" }); // another is asked for
      form = { ...now, at: row, was: now, query: "", active: 0, takes: "", sign: null, lacks: "", values };
    }
    function read() {
      if (!form || !$("#own-key-form")) return;
      if ($("#own-key-value")) form.value = $("#own-key-value").value;
      if ($("#own-key-send")) form.send = $("#own-key-send").checked;
      if ($("#own-key-find")) form.query = $("#own-key-find").value;
    }
    const press = (keys, more = {}) => Object.assign(form, { keys, takes: "", sign: null, lacks: "" }, more);

    /* What of the app's gave its key away has it again once the key is free. */
    function giveBack(values) {
      const back = Object.keys(values.shortcuts || {}).filter((name) => values.shortcuts[name] === "" && !ownerOf(host.usualKey(name), values) && !host.keyOwner(host.usualKey(name), values));
      if (back.length) values.shortcuts = Object.fromEntries(Object.entries(values.shortcuts).filter(([name]) => !back.includes(name)));
    }
    /* Puts the form into the list; false when it cannot be kept yet, and the form says why. */
    function apply() {
      if (!form) return true;
      read();
      const value = form.value.trim();
      form.lacks = !form.keys || wrong() ? "keys" : !form.action ? "ownKeyChoose" : !value || (form.action === "url" && !/^https?:\/\/\S+$/i.test(value)) ? "ownKeyFill" : "";
      if (form.lacks) {
        draw(form.lacks === "keys" ? "#own-key-press" : form.lacks === "ownKeyChoose" ? "#own-key-find" : "#own-key-value");
        return false;
      }
      const { id, keys, action, send, at } = form, values = kept(), from = form.takes ? judge(keys) : null;
      const row = { id: id || "k" + Date.now().toString(36) + Math.random().toString(36).slice(2, 5), keys, action, value, label: "", send: action === "text" && send };
      row.label = look(row).title.slice(0, 200);
      const rows = list(values).map((one) => (from && one.id === from.owner ? { ...one, keys: "" } : one));
      values.own_shortcuts = at ? rows.map((one) => (one.id === id ? row : one)) : [...rows, row];
      if (from?.app) values.shortcuts = { ...values.shortcuts, [from.app]: "" };
      giveBack(values);
      form = { ...form, done: row };
      return true;
    }
    async function done() {
      if (!apply()) return;
      const { values, done: row } = form;
      if (values) {
        try {
          host.take(await rpc("save_settings", { own_shortcuts: values.own_shortcuts, shortcuts: values.shortcuts }));
        } catch (error) {
          if (form) form.values = asKept(); // the form stays as it is, to be put right and kept again
          throw error;
        }
        form = null;
        closeModal();
        return toast(`${host.keyName(row.keys)}: ${row.label}`);
      }
      form = null;
      renderSettings();
      document.querySelector(`[data-own-key="${row.id}"]`)?.scrollIntoView({ block: "nearest" });
      $('[data-action="own-key-add"]')?.focus({ preventScroll: true });
    }
    /* Whether closing would lose what is in the form. */
    function unsaved() {
      if (!form || form.values) return false;
      return SAID.some((key) => form[key] !== form.was[key]);
    }
    /* Settings' Save keeps a form that is still open, and so does another form that is opened; false when something is in it and it is not complete. */
    function flush() {
      if (!form || form.values) return true;
      read();
      if (unsaved() && !apply()) return false;
      form = null;
      return true;
    }

    /* -- The page ------------------------------------------------------------------------------------------------------------- */
    function line(row) {
      if (form?.at?.id === row.id) return card();
      const seen = look(row), act = (name, glyph, label) => `<button type="button" class="icon-button small" data-action="${name}" data-id="${escape(row.id)}" title="${escape(t(label))}" aria-label="${escape(t(label))}: ${escape(seen.title)}">${icon(glyph)}</button>`;
      return `<div class="own-key-row" data-own-key="${escape(row.id)}">${icon(seen.icon)}<span class="own-key-what"><strong>${escape(seen.title)}</strong>` +
        (seen.gone ? `<small class="gone">${escape(t("ownKeyNoMore"))}</small>` : seen.help ? `<small>${escape(seen.help)}</small>` : "") +
        `</span><span class="own-key-tail">${row.keys ? caps(row.keys) : `<em class="own-key-none">${escape(t("ownKeyNone"))}</em>`}` +
        act("own-key-edit", "edit", "promptEdit") + act("own-key-remove", "trash", "promptDelete") + `</span></div>`;
    }
    function page() {
      const rows = list(state.settingsDraft), here = form && !form.values, fresh = here && !form.at;
      return `<section class="own-keys setting-field"><div class="own-keys-head"><h4 class="settings-subheading">${icon("keyboard")}<span data-label>${escape(t("ownKeys"))}</span></h4>` +
        `<button type="button" class="btn${fresh ? " away" : ""}" data-action="own-key-add">${icon("plus")}${escape(t("add"))}</button></div>` +
        `<p class="settings-description" data-help>${escape(t("ownKeysHelp"))}</p>` + (fresh ? card() : "") +
        (rows.length ? `<div class="own-key-list">${rows.map(line).join("")}</div>` : fresh ? "" : `<div class="settings-empty">${escape(filled("ownKeysEmpty", { key: host.keyName(host.mac ? "Meta+Q" : "Alt+Q") }))}</div>`) +
        `</section><h4 class="settings-subheading">${escape(t("ownKeysReady"))}</h4>`;
    }
    /* "Give it a key" beside a line of the palette: the form by itself, with what the key is for already chosen. */
    const asKept = () => ({ own_shortcuts: [...list()], shortcuts: { ...state.settings.shortcuts }, one_hand_keys: state.settings.one_hand_keys, screen_key: state.settings.screen_key });
    function assign(id) {
      closeModal();
      begin(null, asKept());
      pick(id);
      $("#modal-root").innerHTML = `<div class="modal-overlay"><section class="modal compact-modal own-key-modal" role="dialog" aria-modal="true" aria-labelledby="own-key-title"><header class="modal-header"><h2 id="own-key-title">${escape(t("ownKeyAssign"))}</h2>` +
        `<button class="icon-button" data-action="close-modal" aria-label="${escape(t("close"))}">${icon("close")}</button></header><div class="compact-modal-body">${card()}</div></section></div>`;
      $(".own-key-modal").unsaved = () => { read(); return !!form?.values && ["text", "url", "folder"].includes(form.action) && !!form.value.trim(); };
      host.dress();
      dressed();
      $("#own-key-press").focus();
    }

    async function handle(action, data) {
      if (!action.startsWith("own-key-")) return false;
      if (action === "own-key-assign") return assign(data.id), true;
      if (!form && !state.settingsDraft) return true;
      read();
      switch (action) {
        case "own-key-add": case "own-key-edit":
          if (!flush()) break; // the one that is open says what it lacks
          begin(action === "own-key-add" ? null : list(state.settingsDraft).find((row) => row.id === data.id));
          renderSettings();
          dressed();
          $("#own-key-press")?.focus();
          break;
        case "own-key-remove":
          state.settingsDraft.own_shortcuts = list(state.settingsDraft).filter((row) => row.id !== data.id);
          giveBack(state.settingsDraft);
          renderSettings();
          dressed();
          $('[data-action="own-key-add"]')?.focus({ preventScroll: true });
          break;
        case "own-key-cancel": {
          const alone = !!form?.values;
          form = null;
          if (alone) closeModal();
          else if (state.settingsDraft) renderSettings();
          break;
        }
        case "own-key-pick":
          pick(data.id);
          draw(SPECIAL[form.action] && !form.value ? "#own-key-value" : form.keys ? NEXT : "#own-key-press");
          break;
        case "own-key-other": Object.assign(form, { action: "", value: "", query: "", active: 0, lacks: "" }); draw("#own-key-find"); break;
        case "own-key-take":
          if (form.sign) form.sign = null;
          else form.takes = wrong()?.owner || "";
          draw(wrong() ? "" : NEXT);
          break;
        case "own-key-try": press(data.keys); draw(NEXT); break;
        case "own-key-folder": {
          const path = await rpc("workspace_folder", { title: t("trayAction_folderValue") });
          if (path && form) {
            form.value = path;
            draw("[data-action='own-key-done']");
          }
          break;
        }
        case "own-key-done": await done(); break;
      }
      return true;
    }
    document.addEventListener("input", (event) => {
      if (!form) return;
      if (event.target.id === "own-key-find") {
        form.query = event.target.value;
        form.active = 0;
        $("#own-key-options").innerHTML = options();
        $("#own-key-options").scrollTop = 0;
      } else if (event.target.name === "own-key-way") {
        const key = switchOf();
        Object.assign(form, event.target.value === "switch" ? { action: "switch", value: key } : { action: "setting", value: placeOf(host.settingsRows().find((one) => one.key === key)) });
      }
    });

    /* -- The keyboard ----------------------------------------------------------------------------------------------------------- */
    /* The press field takes every press before the page looks at it, but for the ways out of the field. */
    function capture(event) {
      if (!form || !event.target.closest?.("[data-own-press]")) return false;
      const keys = host.pressed(event);
      if (["Tab", "Shift+Tab", "Escape"].includes(keys)) return false;
      event.preventDefault();
      if (!keys || event.repeat) return true;
      read();
      if (keys === "Enter") return $(NEXT)?.focus(), true;
      // The right Alt writes a sign in many layouts, as the Alt of a Mac does: a key there would take the sign away. Where the
      // app is told nothing but the sign, there can be no key at all.
      const other = event.getModifierState?.("AltGraph"), writes = other || (host.mac && keys.startsWith("Alt+")), sign = event.key.length === 1 ? event.key : "";
      if (["Backspace", "Delete"].includes(keys)) press("");
      else if (!writes || (!sign && event.key !== "Dead")) press(keys);
      else press(other ? "" : keys, { sign: { text: sign ? filled("ownKeyAltGr", { sign }) : t("ownKeyKept"), near: keys, ...(other ? {} : { owner: "sign" }) } });
      draw();
      return true;
    }
    function finder(event) {
      const at = event.target;
      if (event.key === "Enter" && at.id === "own-key-value" && at.tagName === "INPUT") return event.preventDefault(), done().catch(wrongly), true;
      const rows = at.id === "own-key-find" ? [...document.querySelectorAll("#own-key-options .own-key-option")] : [];
      if (!["ArrowDown", "ArrowUp", "Enter"].includes(event.key) || !rows.length) return false;
      event.preventDefault();
      if (event.key === "Enter") return rows[form.active].click(), true;
      const next = (form.active + (event.key === "ArrowDown" ? 1 : -1) + rows.length) % rows.length;
      rows[next].scrollIntoView({ block: "nearest" });
      mark(next);
      return true;
    }
    /* True when the press is a key of the user's own, or was for the form: nobody else looks at it then. */
    function keydown(event) {
      if (form && finder(event)) return true;
      if (event.defaultPrevented || event.target.closest?.("[data-shortcut], [data-screen-key]") || event.getModifierState?.("AltGraph")) return false;
      const keys = host.pressed(event), row = keys && !KEPT.test(keys) && list().find((one) => one.keys === keys);
      if (!row) return false;
      event.preventDefault();
      if (!event.repeat) run(row).catch(wrongly);
      return true;
    }
    async function run(row) {
      const seen = look(row), freely = (work) => host.freely(() => Promise.resolve(work()).catch(wrongly));
      if (seen.gone) return toast(filled("ownKeyGone", { name: seen.title }), true);
      switch (row.action) {
        case "command": {
          const found = host.commands(true).find((one) => one.id === row.value);
          if (found.off) return toast(filled("ownKeyNotNow", { name: seen.title }));
          if (!found.still) return freely(found.run);
          await found.run();
          return found.says && toast(found.says);
        }
        case "setting": return freely(() => host.openSetting(settingOf(row.value)));
        case "switch": {
          const on = !state.settings[row.value];
          host.take(await rpc("save_settings", { [row.value]: on }));
          return toast(filled(on ? "ownKeyOn" : "ownKeyOff", { name: seen.title }));
        }
        case "text": return freely(() => host.write(row.value, row.send));
        case "chat": return freely(() => host.selectSession(row.value));
        case "scheme": return freely(() => host.openScheme(row.value));
        case "shown": return freely(() => host.openAction(row.value));
        default: {
          const started = await rpc("own_key", { id: row.id });
          if (started) toast(filled("scheduleStarted", { name: started }));
        }
      }
    }

    /* -- Between chats ------------------------------------------------------------------------------------------------------------ */
    const visited = []; // the chats by when they were open, the newest first
    function visit(id) {
      if (!id || visited[0] === id) return;
      if (visited.includes(id)) visited.splice(visited.indexOf(id), 1);
      visited.unshift(id);
      visited.length = Math.min(visited.length, 30);
    }
    /* There and back again between two chats; after a start of the app, the one that was worked in last. */
    function previousChat() {
      const here = state.current?.id, rows = state.sessions.filter((row) => !row.archived && row.id !== here);
      const id = visited.find((one) => rows.some((row) => row.id === one)) || rows.reduce((last, row) => (!last || row.updated > last.updated ? row : last), null)?.id;
      return id ? host.selectSession(id) : toast(t("noOtherChat"));
    }
    /* The next chat that needs the user: where a word is asked for, the longest waiting first, then where a new answer is. */
    function waitingChat() {
      const asks = (row) => row.status === "waiting" || row.asks || state.actionsAsk?.has(row.id), rows = state.sessions.filter((row) => !row.archived);
      const longest = (some) => rows.filter(some).sort((a, b) => (a.updated < b.updated ? -1 : 1)).map((row) => row.id);
      const ring = [...longest(asks), ...longest((row) => !asks(row) && row.unread)], here = state.current?.id;
      const next = ring[(ring.indexOf(here) + 1) % ring.length];
      return next && next !== here ? host.selectSession(next) : toast(t("nobodyWaits"));
    }

    /* The key a line of the palette has, by what the line is, and who has a press (for the keys of the app and the key of the screen). */
    const keysOf = (id) => {
      const at = id.indexOf(":"), action = id.slice(0, at), value = id.slice(at + 1), key = action === "setting" ? value.split("/")[1] : "";
      return list().find((row) => row.keys && ((row.action === action && row.value === value) || (key && row.action === "switch" && row.value === key)))?.keys || "";
    };
    const ownerOf = (keys, values = state.settingsDraft || state.settings) => {
      const row = list(values).find((one) => one.keys === keys);
      return row ? look(row).title : "";
    };
    const sheet = () => list().filter((row) => row.keys).map((row) => [host.keyName(row.keys), brief(row)]);
    return { page, handle, flush, unsaved, read, capture, keydown, visit, previousChat, waitingChat, keysOf, ownerOf, placeOf, sheet, reset: () => { form = null; } };
  } };
})();
