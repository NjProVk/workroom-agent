/* A model's name to choose from the list its server gives, or to type: Settings -> Connection, one of the Other
   models, a webhook. The names come from the address as it stands in its form, saved or not. A place gives its
   key, its field and what to ask with (the arguments of setup_check). */
window.ModelField = (function modelField() {
  "use strict";
  const SHOWN = 100;

  /* Why a server gave no list, in the reader's words (providers.list_models). */
  function says(t, answer) {
    const { error = "", status } = answer || {};
    if (status === 401) return t("serverKeyRefused");
    if (status === 403) return t("serverKeyNoModels");
    if (status === 404) return t("serverNoModelList");
    if (status) return t("serverAnsweredError").replace("{error}", () => error);
    if (/^Enter an http/.test(error)) return t("launchNeedsUrl");
    return t("serverSilent").replace("{error}", () => error);
  }

  return { says, create(host) {
    const { rpc, t, escape, icon } = host;
    const places = new Map(); // key -> { source, help, fill, keyField }
    const given = new Map();  // key -> the address its API key was typed for
    const lists = new Map();  // address and key asked with -> the models
    let open = null;          // { key, at }: whose list is shown, and the row the arrows are on
    const originOf = (url) => { try { return new URL(url).origin; } catch { return url; } };
    /* A key typed for one server is not sent to another by a click into the field: only by a button that says so. */
    const foreign = (key) => { const { url, key: typed } = places.get(key).source(); return !!typed && given.get(key) !== originOf(url); };
    const boxOf = (key) => document.querySelector(`[data-model-field="${CSS.escape(key)}"]`);
    const keyOf = (node) => node?.closest?.("[data-model-field]")?.dataset.modelField;
    const known = (key) => lists.get(JSON.stringify(places.get(key).source()));
    /* The page may have been drawn anew around the field (redraw.js), and the list went with it. */
    const listed = () => (open && boxOf(open.key)?.querySelector(".model-menu") ? open : (open = null));

    /* source(): what to ask with; keyField: where its API key is typed; fill: the only model of a server is put into an empty field. */
    function markup(key, { id, label, value, attributes, help = "", placeholder = "", source, fill = true, keyField = "" }) {
      places.set(key, { source, help, fill, keyField });
      return `<div class="setting-field model-field" data-model-field="${escape(key)}"><label for="${id}">${label}</label><div class="field-with-button">` +
        `<input id="${id}" ${attributes} value="${escape(value || "")}" placeholder="${escape(placeholder)}" role="combobox" aria-expanded="false" aria-autocomplete="list" autocomplete="off" spellcheck="false">` +
        `<button type="button" class="btn" data-model-show>${icon("chevron-down")}${escape(t("modelsShow"))}</button></div>` +
        `<small data-model-note data-help role="status"${help ? "" : " hidden"}>${escape(help)}</small></div>`;
    }
    function note(key, text = "", wrong = false) {
      const node = boxOf(key)?.querySelector("[data-model-note]");
      if (!node) return;
      node.textContent = text || places.get(key).help;
      node.hidden = !node.textContent;
      node.classList.toggle("refused", wrong);
    }
    function close() {
      if (!open) return;
      const box = boxOf(open.key);
      open = null;
      box?.querySelector(".model-menu")?.remove();
      const input = box?.querySelector("input");
      input?.setAttribute("aria-expanded", "false");
      input?.removeAttribute("aria-activedescendant");
    }
    /* all: every model, whatever the field holds (it opens with the model in use, not with a search). */
    function show(key, all = true) {
      close();
      const box = boxOf(key), models = known(key);
      if (!box || !models?.length) return;
      const input = box.querySelector("input"), typed = input.value.trim(), query = all ? "" : typed.toLowerCase();
      const fitting = models.filter((name) => name.toLowerCase().includes(query));
      if (!fitting.length || (!all && fitting.length === 1 && fitting[0] === typed)) return;
      const menu = document.createElement("div");
      menu.className = "inline-select-menu model-menu";
      menu.id = input.id + "-list";
      menu.setAttribute("role", "listbox");
      menu.setAttribute("aria-label", t("model"));
      menu.innerHTML = fitting.slice(0, SHOWN).map((name, index) =>
        `<button type="button" role="option" tabindex="-1" id="${menu.id}-${index}" aria-selected="${name === typed}" data-model-name="${escape(name)}">${escape(name)}</button>`).join("") +
        (fitting.length > SHOWN ? `<small>${escape(t("modelsMore").replace("{shown}", SHOWN).replace("{count}", fitting.length))}</small>` : "");
      box.querySelector(".field-with-button").append(menu);
      input.setAttribute("aria-expanded", "true");
      input.setAttribute("aria-controls", menu.id);
      open = { key, at: -1 };
      menu.scrollIntoView({ block: "nearest" });
      menu.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: "nearest" });
    }
    function pick(key, name) {
      const input = boxOf(key)?.querySelector("input");
      close();
      if (!input) return;
      input.value = name;
      input.dispatchEvent(new Event("input", { bubbles: true }));
      close();
      input.dispatchEvent(new Event("change", { bubbles: true }));
    }
    /* pressed: by the button, which asks anew; a click into the field asks once. */
    async function ask(key, pressed) {
      if (!pressed && foreign(key)) return note(key, t("modelsKeyElsewhere"));
      const place = places.get(key), args = place.source(), asked = JSON.stringify(args);
      if (args.key) given.set(key, originOf(args.url));
      const button = boxOf(key).querySelector("[data-model-show]");
      button.disabled = true;
      note(key, t("modelsAsking"));
      let answer;
      try {
        answer = await rpc("setup_check", args);
      } catch (error) {
        answer = { ok: false, error: error.message };
      }
      const box = boxOf(key);
      box?.querySelector("[data-model-show]")?.removeAttribute("disabled");
      if (!box || JSON.stringify(place.source()) !== asked) return note(key); // the page or its address is another by now
      lists.set(asked, answer.ok ? answer.models : []);
      if (!answer.ok) return note(key, says(t, answer), true);
      if (!answer.models.length) return note(key, t("modelsNone"));
      note(key);
      const input = box.querySelector("input");
      if (pressed && place.fill && answer.models.length === 1 && !input.value.trim()) return pick(key, answer.models[0]);
      const here = document.activeElement;
      if (pressed && (here === document.body || box.contains(here))) input.focus({ preventScroll: true }); // else another field is written in by now
      if (document.activeElement === input) show(key);
    }
    /* What a check of the same server has found: no second question for it. */
    const learn = (key, args, models) => lists.set(JSON.stringify(args), models);

    document.addEventListener("mousedown", (event) => {
      if (event.target.closest?.(".model-menu")) event.preventDefault(); // the field keeps the cursor
      else if (open && keyOf(event.target) !== open.key) close();
    }, true);
    document.addEventListener("click", (event) => {
      const key = keyOf(event.target);
      if (!key || !places.has(key)) return;
      const name = event.target.closest("[data-model-name]")?.dataset.modelName;
      if (name !== undefined) pick(key, name);
      else if (event.target.closest("[data-model-show]")) listed() ? close() : ask(key, true);
      else if (event.target.matches("input")) known(key) ? listed() || show(key) : ask(key, false);
    });
    document.addEventListener("input", (event) => {
      for (const [key, { source, keyField }] of places) if (keyField && event.target.id === keyField) given.set(key, originOf(source().url));
      const key = event.target.matches?.("[data-model-field] input") && keyOf(event.target);
      if (key && places.has(key)) show(key, false);
    });
    document.addEventListener("focusout", (event) => {
      if (open && keyOf(event.target) === open.key && keyOf(event.relatedTarget) !== open.key) close();
    });
    document.addEventListener("keydown", (event) => {
      const key = event.target.matches?.("[data-model-field] input") && keyOf(event.target);
      if (!key || !places.has(key)) return;
      const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
      if (!listed() && step) known(key) ? show(key) : ask(key, false);
      else if (step) {
        const rows = [...boxOf(key).querySelectorAll("[data-model-name]")];
        open.at = open.at < 0 && step < 0 ? rows.length - 1 : (open.at + step + rows.length) % rows.length;
        rows.forEach((row, index) => row.classList.toggle("at", index === open.at));
        rows[open.at].scrollIntoView({ block: "nearest" });
        event.target.setAttribute("aria-activedescendant", rows[open.at].id);
      } else if (event.key === "Enter" && open && open.at >= 0) pick(key, boxOf(key).querySelectorAll("[data-model-name]")[open.at].dataset.modelName);
      else if (event.key === "Escape" && open) close();
      else return;
      event.preventDefault();
      event.stopPropagation(); // Esc closes the list, not the window
    }, true);

    return { markup, learn, foreign };
  } };
})();
