/* Something selected on the screen, in any program, and a question about it. The layer to select on and the card with
   the answer are the app's own windows over other programs (sim_gui/screen_ask.py); the page has the key that starts
   it and who looks (Settings -> Keyboard shortcuts), and the menu that puts a screenshot into a message. */
window.ScreenAsk = (function screenAsk() {
  "use strict";

  return { create(host) {
    const { state, rpc, t, escape, icon, toast, field, popover, closePopover, addImages, keyName, keyTaken, changedMark, renderSettings, elsewhere, attach } = host;
    const $ = (selector) => document.querySelector(selector);
    const put = (key, values) => Object.entries(values).reduce((text, [name, value]) => text.replaceAll(`{${name}}`, value), t(key));
    let taken = null; // what the app says of its key: {key, error, letter, offer, command}

    /* In the settings ------------------------------------------------------------------------------------------- */
    // What is wrong with a key, and a free one to take instead.
    function trouble(found, key) {
      if (!found?.error) return "";
      const name = keyName(key);
      return found.error === "invalid" ? t("shortcutNeedsModifier")
        : found.error === "letter" ? put("screenKeyTypes", { combo: name, letter: found.letter }) : put("screenKeyBusy", { combo: name });
    }
    function wrong(found, key) {
      const text = trouble(found, key);
      return !text ? "" : `<small class="field-error" role="alert">${escape(text)}` +
        (found.offer ? ` <button type="button" class="link-button" data-action="screen-key-use" data-key="${escape(found.offer)}">${escape(put("screenKeyUse", { combo: keyName(found.offer) }))}</button>` : "") + `</small>`;
    }
    function keyField(draft) {
      const key = draft.screen_key ?? "", saved = key === state.settings.screen_key;
      if (taken?.command) {
        return `<div class="setting-field"><label for="screen-command"><span data-label>${escape(t("screenAsk"))}</span></label>` +
          `<input id="screen-command" class="screen-command" readonly dir="ltr" value="${escape(taken.command)}"><small data-help>${escape(t("screenKeySystem"))}</small></div>`;
      }
      return `<div class="setting-field shortcut-field screen-key" data-param="screen_key"><label for="setting-screen_key"><span data-label>${escape(t("screenAsk"))}</span>${changedMark("screen_key", key)}</label>` +
        `<button type="button" class="link-button" data-action="screen-key-use" data-key=""${key ? "" : " hidden"}>${escape(t("screenKeyOff"))}</button>` +
        `<input id="setting-screen_key" readonly data-screen-key value="${escape(keyName(key))}" placeholder="${escape(t("screenKeyNone"))}" aria-describedby="screen-key-help">` +
        `<span id="screen-key-wrong">${saved ? wrong(taken, key) : ""}</span></div>` +
        `<p class="settings-description screen-key-help" id="screen-key-help" data-help>${escape(t("screenKeyHelp"))}</p>`;
    }
    function section(draft) {
      if (!taken) load();
      const others = (draft.external_agents || []).map((row) => [row.id, row.name]);
      const hosts = (state.settings.screen_hosts || []).map((name) => name.replace(/:443$/, ""));
      return keyField(draft) + field("screen_where", "screenWhere", "screenWhereHelp", [["new", t("screenWhereNew")], ["open", t("screenWhereOpen")]]) + field("screen_model", "screenModel", "screenModelHelp", [["", t("screenModelChat")], ...others]) +
        (others.length ? "" : `<p class="settings-description"><button type="button" class="link-button" data-action="settings-tab" data-tab="external">${escape(t("screenModelAdd"))}</button></p>`) +
        (hosts.length ? `<p class="settings-description">${escape(put("screenHosts", { names: hosts.join(", ") }))} <button type="button" class="link-button" data-action="screen-forget">${escape(t("screenHostsForget"))}</button></p>` : "");
    }
    async function load() {
      taken = {};
      update(await rpc("screen", { action: "state" }));
    }
    /* The key was taken, or was not: said where it is chosen, if that is what the window shows. */
    function update(found) {
      const before = JSON.stringify(taken);
      taken = found || {};
      if (before !== JSON.stringify(taken) && $("[data-screen-key], .screen-command")) renderSettings();
    }

    /* A key pressed in its field. By the letter on the key, not by its place: the system is told letters. */
    function pressed(event) {
      if (!event.target.closest?.("[data-screen-key]") || ["Tab", "Escape"].includes(event.key)) return;
      event.preventDefault();
      event.stopPropagation();
      const code = event.keyCode, key = (code > 47 && code < 58) || (code > 64 && code < 91) ? String.fromCharCode(code) : /^F\d+$/.test(event.key) ? event.key : "";
      if (event.repeat || !key) return;
      use([event.ctrlKey && "Ctrl", event.altKey && "Alt", event.shiftKey && "Shift", event.metaKey && "Meta", key].filter(Boolean).join("+"));
    }
    document.addEventListener("keydown", pressed, true);
    /* Tried at once, kept with Save, as every other key of the page. */
    async function use(key) {
      const other = key && keyTaken(key);
      const found = other ? null : key ? await rpc("screen", { action: "try", key }) : { error: "" };
      const place = $("#screen-key-wrong");
      if (other) place.innerHTML = `<small class="field-error" role="alert">${escape(put("shortcutTakenBy", { name: other }))}</small>`;
      if (other || !state.settingsDraft) return;
      if (found.error) {
        place.innerHTML = wrong(found, key);
        return;
      }
      state.settingsDraft.screen_key = key;
      state.settingsTouched = true;
      renderSettings();
      $("[data-screen-key]")?.focus();
    }

    /* In a message ---------------------------------------------------------------------------------------------- */
    function menu(anchor) {
      popover(anchor, `<button class="menu-item" data-action="attach">${icon("files")}<span>${escape(t("attachFile"))}</span></button>` +
        `<button class="menu-item" data-action="screen-shot">${icon("monitor")}<span>${escape(t("screenShot"))}<small>${escape(t("screenShotHelp"))}</small></span></button>` +
        (host.codeBlocks() ? `<button class="menu-item" data-action="code-block">${icon("code")}<span>${escape(t("codeBlock"))}<small>${escape(t("codeBlockHelp"))}</small></span></button>` : ""));
    }
    async function pick() {
      closePopover();
      const found = await rpc("screen", { action: "pick" });
      if (!found) return;
      const bytes = Uint8Array.from(atob(found.data.split(",")[1]), (letter) => letter.charCodeAt(0));
      await addImages([new File([bytes], found.name, { type: "image/png" })]);
      $("#prompt").focus();
    }

    /* The agent asks about something on the screen (ask_user, on_screen): it is selected there. */
    // elsewhere(): the app's screen is not the one the user sits at, or it has none (served.js): there is nothing to select there.
    const answerButton = (question) => !question.on_screen || elsewhere() ? "" :
      `<button class="btn" data-action="screen-answer">${icon("monitor")}${escape(t("screenShow"))}</button>`;

    async function handle(action, data, button) {
      if (action === "add-menu") elsewhere() ? attach() : menu(button);
      else if (action === "screen-shot") await pick();
      else if (action === "screen-answer") {
        await rpc("screen", { action: "answer", id: state.current.id, question_id: state.current.question.id, value: $("#question-answer").value });
      } else if (action === "screen-key-use") await use(data.key);
      else if (action === "screen-forget") {
        await rpc("screen", { action: "forget" });
        state.settings.screen_hosts = [];
        renderSettings();
      } else return false;
      return true;
    }
    return { section, update, handle, answerButton };
  } };
})();
