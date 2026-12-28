/* The user's own secrets (Settings -> Locks -> Secrets): logins, passwords and tokens a model sees only by
   name. The app keeps the values and decides where they are hidden (sim_gui/secret_desk.py); the page has a
   value only while the user types it or after "Show". Every change applies at once, to chats at work too. */
window.SecretsPage = (function secretsPage() {
  "use strict";
  const KINDS = ["password", "login", "token", "other"];
  const SOURCES = ["kept", "env", "command"];
  const blank = () => ({ secret: "", name: "", kind: "password", source: "kept", value: "", advice: "" });
  document.addEventListener("submit", (event) => {
    if (event.target.matches?.("[data-secrets-form]")) event.preventDefault(); // Enter presses the form's button
  });

  return { create(host) {
    const { state, rpc, t, escape, icon, toast, ask, projectArgs, chooseProject } = host;
    const view = { data: null, error: "", form: blank(), begun: "", wrong: "", shown: {}, found: null, picked: new Set(), path: "", look: null, problem: "", files: [], spot: null, busy: "" };
    const ERRORS = new Set(["secretNameEmpty", "secretNameTaken", "secretShort", "secretLong", "secretFromEmpty", "secretTooMany", "secretGone"]);
    const LOOK = new Set(["secretNoProject", "secretLookOutside", "secretLookGone", "secretLookFile"]);
    // Which field of the form a refusal is about.
    const ABOUT = { secretNameEmpty: "secret-name", secretNameTaken: "secret-name", secretShort: "secret-value", secretLong: "secret-value", secretFromEmpty: "secret-value" };
    const report = (error) => toast(ERRORS.has(error.message) ? t(error.message) : error.message, true);
    // Drawn anew, the field that was refused goes on saying so.
    const redraw = () => { host.redraw(); if (view.wrong) wrong(view.wrong); };
    /* The notice is gone in a few seconds: the field goes on saying what is wrong with it, to whoever hears the page. */
    function wrong(name) {
      const field = document.getElementById(ABOUT[name]);
      view.wrong = name;
      if (!field || document.getElementById("secret-wrong")) return;
      field.setAttribute("aria-invalid", "true");
      field.setAttribute("aria-describedby", "secret-wrong");
      field.insertAdjacentHTML("afterend", `<span class="sr-only" id="secret-wrong">${escape(t(name))}</span>`);
      field.addEventListener("input", () => {
        view.wrong = "";
        field.removeAttribute("aria-invalid");
        field.removeAttribute("aria-describedby");
        document.getElementById("secret-wrong")?.remove();
      }, { once: true });
      field.focus({ preventScroll: true });
    }
    const heading = (name) => `<h4 class="settings-subheading">${escape(t(name))}</h4>`;
    const small = (action, ic, label, more = "") =>
      `<button type="button" class="icon-button small" data-action="${action}" ${more} title="${escape(t(label))}" aria-label="${escape(t(label))}">${icon(ic)}</button>`;

    async function load() {
      try {
        view.data = await rpc("secrets_view", projectArgs());
        view.error = "";
      } catch (error) {
        view.error = error.message;
      }
      redraw();
      // The files worth a look first come a moment later: a large project takes a while to go through.
      view.files = view.data?.project ? await rpc("secrets_files", projectArgs()).catch(() => []) : [];
      const place = document.getElementById("secret-files");
      if (place) place.innerHTML = quick();
    }
    const index = () => heading("secretAdd") + heading("secretMode") + heading("secretCover") + heading("secretFindTitle") + heading("secretLookTitle") + mask();

    function body() {
      const data = view.data;
      const intro = `<p class="settings-description">${escape(t("secretDescription"))}</p>`;
      if (view.error) return intro + `<div class="notice-block">${escape(view.error)}</div>`;
      if (!data) return intro + `<div class="settings-empty">${escape(t("loading"))}</div>`;
      return `<div class="secret-body">` + intro + (data.rows.length ? `<div class="secret-list" data-last="#secret-name">${data.rows.map(row).join("")}</div>` : `<div class="settings-empty">${escape(t("secretEmpty"))}</div>`) + `<p class="locks-note">${escape(t("secretReach"))}</p>` +
        (view.form.secret ? "" : heading("secretAdd") + form()) + words(data) + mode(data) + (data.project ? finder() + eyes() : noProject()) + `</div>`;
    }

    // The list -------------------------------------------------------------------------------------
    function row(entry) {
      const at = `data-secret="${escape(entry.id)}"`;
      if (view.form.secret === entry.id) return `<div class="secret-row editing">${form()}</div>`;
      const shown = view.shown[entry.id];
      const from = entry.source === "env" ? t("secretFromEnv").replace("{name}", entry.from) : entry.source === "command" ? t("secretFromCommand").replace("{name}", entry.from) : "";
      const status = entry.missing ? `<span class="secret-missing">${icon("alert")}${escape(t("secretMissing"))}</span>` : escape(t("secretWay_" + entry.way));
      const marks = [
        ...entry.places.map((place) => [t("secretGoes"), place.replace(/^(host|file|command|mcp):/, "").replace(/ #[0-9a-f]{8}$/, ""), "secret-forget", `data-place="${escape(place)}"`]),
        ...entry.not_here.map((text, number) => [t("secretNotHere"), text, "secret-unexcuse", `data-index="${number}"`]),
      ].map(([label, text, action, more]) =>
        `<li><span>${escape(label)}</span><code title="${escape(text)}">${escape(text)}</code>${small(action, "close", "secretForget", `${at} ${more}`)}</li>`).join("");
      return `<div class="secret-row"><div class="secret-main"><strong>${escape(entry.name)}</strong><span class="secret-kind">${escape(t("secretKind_" + entry.kind))}</span></div>` +
        `<code class="secret-value${shown === undefined ? "" : " open"}">${entry.missing ? "—" : shown === undefined ? escape(entry.start) + "••••••" : escape(shown)}</code>` +
        `<div class="secret-tools">${entry.missing ? "" : small("secret-show", shown === undefined ? "eye" : "close", shown === undefined ? "secretShow" : "secretHide", at)}${small("secret-edit", "edit", "secretEdit", at)}${small("secret-remove", "trash", "secretRemove", at)}</div>` +
        `<small class="secret-status">${from ? escape(from) + " · " : ""}${status}</small>` +
        (!entry.missing && (entry.way !== "random" || entry.everywhere)
          ? `<label class="secret-wide"><input type="checkbox" data-secret-everywhere ${at}${entry.everywhere ? " checked" : ""}><span>${escape(t("secretEverywhere"))}</span></label>` : "") +
        (marks ? `<ul class="secret-marks">${marks}</ul>` : "") + `</div>`;
    }

    function form() {
      const draft = view.form, option = (value, chosen, label) => `<option value="${value}"${value === chosen ? " selected" : ""}>${escape(t(label + value))}</option>`;
      const kept = draft.source === "kept";
      const place = kept ? (draft.secret ? "secretValueKeep" : "secretValue") : draft.source === "env" ? "secretEnvPlaceholder" : "secretCommandPlaceholder";
      const part = (id, label, input) => `<div class="setting-field"><label for="secret-${id}">${escape(t(label))}</label>${input}</div>`;
      return `<form class="secret-form" data-secrets-form>` +
        part("name", "devicesName", `<input id="secret-name" value="${escape(draft.name)}" maxlength="60" autocomplete="off" placeholder="${escape(t("secretName"))}">`) +
        part("kind", "secretKind", `<select id="secret-kind">${KINDS.map((kind) => option(kind, draft.kind, "secretKind_")).join("")}</select>`) +
        part("source", "secretSource", `<select id="secret-source">${SOURCES.map((source) => option(source, draft.source, "secretSource_")).join("")}</select>`) +
        part("value", kept ? "secretValue" : "secretSource_" + draft.source, `<input id="secret-value" class="${kept ? "" : "mono"}" type="${kept ? "password" : "text"}" value="${escape(draft.value)}" autocomplete="new-password" spellcheck="false" placeholder="${escape(kept && !draft.secret ? "" : t(place))}">`) +
        `<div class="secret-send"><button class="btn primary" type="submit" data-action="secret-save">${escape(t(draft.secret ? "secretSave" : "secretAddButton"))}</button>` +
        (draft.secret ? `<button class="btn" type="button" data-action="secret-cancel">${escape(t("cancel"))}</button>` : "") + `</div></form>` +
        `<p class="locks-note secret-advice" id="secret-advice" role="status">${advice()}</p>`;
    }
    const advice = () => view.form.advice ? icon("alert") + escape(t("secretAdvice_" + view.form.advice))
      : escape(t(view.form.source === "command" ? "secretCommandHelp" : view.form.source === "env" ? "secretEnvHelp" : "secretKeptHelp"));

    function words(data) {
      return data.words ? `<div class="locks-box">${icon("key")}<div><strong>${escape(t("secretWords").replace("{count}", data.words))}</strong><small>${escape(t("secretWordsHelp"))}</small>` +
        `<div class="channel-actions"><button class="btn" data-action="secret-move">${escape(t("secretWordsMove"))}</button></div></div></div>` : "";
    }
    function mode(data) {
      return `<div class="setting-toggle secret-mode"><span><strong>${escape(t("secretMode"))}</strong><small>${escape(t("secretModeHelp"))}</small></span>` +
        `<select id="secret-mode" aria-label="${escape(t("secretMode"))}">${["all", "cloud", "off"].map((name) =>
          `<option value="${name}"${data.mode === name ? " selected" : ""}>${escape(t("secretMode_" + name))}</option>`).join("")}</select></div>` +
        cover(data) + `<p class="locks-note">${escape(t("secretModeToMask"))}</p>` + mask();
    }
    const cover = (data) => `<div class="setting-toggle"><span><strong>${escape(t("secretCover"))}</strong><small>${escape(t("secretCoverHelp"))}</small></span>` +
      `<input class="switch" type="checkbox" id="secret-cover" aria-label="${escape(t("secretCover"))}"${data.covered === false ? "" : " checked"}></div>`;
    /* Keys and passwords the user has not listed, looked for by the app itself. */
    function mask() {
      const now = state.settings.secret_mask || "off";
      return `<div class="setting-toggle secret-mode" data-param="secret_mask"><span><strong data-label>${escape(t("secretMaskTitle"))}</strong><small data-help>${escape(t("secretMaskHelp"))}</small></span>` +
        `<select id="secret-mask" aria-label="${escape(t("secretMaskTitle"))}">${["all", "cloud", "off"].map((name) =>
          `<option value="${name}"${now === name ? " selected" : ""}>${escape(t("secretMode_" + name))}</option>`).join("")}</select></div>` +
        (now === "off" ? "" : `<div class="setting-field"><label for="secret-mask-words"><span data-label>${escape(t("secretMaskWords"))}</span></label>` +
          `<textarea id="secret-mask-words" rows="3" spellcheck="false">${escape(view.words ?? state.settings.secret_mask_words ?? "")}</textarea><small data-help>${escape(t("secretMaskWordsHelp"))}</small></div>`);
    }
    async function keepMask(values) {
      try {
        Object.assign(state.settings, await rpc("save_settings", values));
        if ("secret_mask_words" in values) delete view.words;
      } catch (error) {
        report(error);
      }
      redraw();
    }

    // In the project -----------------------------------------------------------------------------------
    const named = (key) => escape(t(key).replace("{project}", host.folderName(view.data.project)));
    function noProject() {
      return heading("secretFindTitle") + `<div class="locks-box">${icon("folder")}<div><strong>${escape(t("secretNoProject"))}</strong><small>${escape(t("secretNoProjectHelp"))}</small>` +
        `<div class="channel-actions"><button class="btn" data-action="secret-folder">${escape(t("chooseFolder"))}</button></div></div></div>`;
    }
    function finder() {
      const rows = view.found;
      const list = !rows ? "" : !rows.length ? `<p class="locks-note secret-none">${icon("check")}${named("secretFindNone")}</p>`
        : `<div class="secret-found" data-last='[data-action="secret-find"]'>${rows.map((entry, number) => `<label><input type="checkbox" data-secret-pick="${number}"${view.picked.has(number) ? " checked" : ""}>` +
          `<code>${escape(entry.name)}</code><small>${escape(entry.file)}</small><span class="secret-kind">${escape(t("secretKind_" + entry.kind))}</span></label>`).join("")}</div>` +
          `<div class="channel-actions"><button class="btn primary" data-action="secret-take" data-then='[data-action="secret-find"]'${view.picked.size ? "" : " disabled"}>${escape(t("secretTake").replace("{count}", view.picked.size))}</button></div>`;
      return heading("secretFindTitle") + `<p class="locks-note">${escape(t("secretFindHelp"))}</p>` +
        `<div class="channel-actions"><button class="btn" data-action="secret-find"${view.busy === "find" ? " disabled" : ""}>${icon("search")}${escape(t("secretFind"))}</button></div>` + list;
    }

    // As the model sees it -------------------------------------------------------------------------------
    const key = (line, number) => `${line}:${number}`;
    const quick = () => !view.files.length ? "" : `<div class="secret-quick"><span>${escape(t("secretLookQuick"))}</span>` +
      view.files.map((file) => `<button type="button" class="btn" data-action="secret-see" data-path="${escape(file)}"${view.look?.path === file ? ' aria-pressed="true"' : ""}><code>${escape(file)}</code></button>`).join("") + `</div>`;
    function eyes() {
      const seen = view.look;
      const piece = (line, part, number) => {
        if (!part.secret) return escape(part.t);
        const how = part.hidden ? (part.doubt ? "masked doubt" : "masked") : "missed";
        return `<button type="button" class="secret-spot ${how}${view.spot === key(line, number) ? " on" : ""}" aria-pressed="${view.spot === key(line, number)}" data-action="secret-spot" data-spot="${key(line, number)}" title="${escape(t("secretWhy_" + part.why))}">${escape(part.t)}</button>`;
      };
      let gap = 0;
      const rows = seen ? seen.lines.map((line) => {
        const cut = line.n > gap + 1 && gap ? `<div class="secret-gap">⋯</div>` : "";
        gap = line.n;
        return cut + `<div class="secret-line"><i>${line.n}</i><span>${line.pieces.map((part, number) => piece(line.n, part, number)).join("") || " "}</span></div>`;
      }).join("") : "";
      return heading("secretLookTitle") + `<p class="locks-note">${escape(t("secretLookHelp"))}</p>` +
        `<form class="locks-add" data-secrets-form><button class="btn" type="button" data-action="secret-file">${icon("files")}${escape(t("secretLookPick"))}</button>` +
        `<input id="secret-path" class="mono" value="${escape(view.path)}" spellcheck="false" autocomplete="off" placeholder="${escape(t("secretLookType"))}" aria-label="${escape(t("secretLookPath"))}"${view.problem ? ' aria-invalid="true" aria-describedby="secret-problem"' : ""}>` +
        `<button class="btn" type="submit" data-action="secret-look">${escape(t("secretLook"))}</button></form>` +
        (view.problem ? `<p class="locks-note secret-problem" id="secret-problem" role="alert">${icon("alert")}${named(view.problem)}</p>` : "") + `<div id="secret-files">${quick()}</div>` +
        (!seen ? "" :
          `<div class="secret-code" dir="ltr" tabindex="0" role="region" aria-label="${escape(seen.path)}">${rows || escape(t("secretLookNothing"))}</div>` +
          `<div class="secret-legend"><span class="secret-spot masked">${escape(t("secretLegendHidden"))}</span><span class="secret-spot masked doubt">${escape(t("secretLegendDoubt"))}</span>` +
          `<span class="secret-spot missed">${escape(t("secretLegendMissed"))}</span></div>` + chosen());
    }
    function part() {
      const [line, number] = String(view.spot || "").split(":").map(Number);
      return view.look?.lines.find((row) => row.n === line)?.pieces[number];
    }
    /* What may be put right about the place the user pressed. */
    function chosen() {
      const spot = part();
      if (!spot) return `<p class="locks-note">${escape(t("secretSpotHelp"))}</p>`;
      const button = (how, label) => `<button class="btn" data-action="secret-fix" data-how="${how}">${escape(t(label))}</button>`;
      return `<div class="locks-box secret-fix" data-then="${escape(`[data-spot="${view.spot}"]|.secret-code`)}"><div><strong>${escape(spot.name)}</strong><small>${escape(t("secretWhy_" + spot.why))}</small><div class="channel-actions">` +
        (spot.hidden ? button("line", "secretFixLine") + button("path", "secretFixFile") : spot.why === "user" ? button("back", "secretFixBack") : button("everywhere", "secretEverywhere")) +
        `</div></div></div>`;
    }
    async function look(quiet = false) {
      if (!view.path.trim()) return;
      try {
        view.look = await rpc("secrets_look", { ...projectArgs(), path: view.path });
        view.problem = "";
      } catch (error) {
        view.look = null;
        view.problem = LOOK.has(error.message) ? error.message : "";
        if (!quiet && !view.problem) report(error);
      }
      view.spot = null;
    }

    // What the user does ------------------------------------------------------------------------------------
    async function change(method, args = {}) {
      let refused = "";
      view.wrong = "";
      try {
        view.data = await rpc(method, { ...projectArgs(), ...args });
        if (view.look) await look(true);
        return true;
      } catch (error) {
        report(error);
        refused = error.message;
        return false;
      } finally {
        redraw();
        if (refused in ABOUT && method === "secrets_save") wrong(refused);
      }
    }
    let typing = 0;
    function typed(target) {
      if (target.id === "secret-mask-words") view.words = target.value;
      else if (target.id === "secret-name") view.form.name = target.value;
      else if (target.id === "secret-path") view.path = target.value;
      else if (target.id === "secret-value") {
        view.form.value = target.value;
        clearTimeout(typing);
        typing = setTimeout(advise, 250);
      } else return false;
      return true;
    }
    /* Said while a value is typed: one too common is hidden only next to its name. */
    async function advise() {
      const { source, value, kind } = view.form;
      const said = source === "kept" && value ? await rpc("secrets_advice", { ...projectArgs(), value, kind }).catch(() => "") : "";
      if (view.form.value !== value || view.form.kind !== kind || view.form.source !== source) return;
      view.form.advice = said || "";
      const node = document.getElementById("secret-advice");
      if (node) node.innerHTML = advice();
    }
    async function changed(target) {
      const data = target?.dataset || {};
      if (target?.id === "secret-kind") {
        view.form.kind = target.value;
        advise();
      } else if (target?.id === "secret-source") {
        Object.assign(view.form, { source: target.value, value: "", advice: "" });
        redraw();
      } else if (target?.id === "secret-mode") await change("secrets_mode", { mode: target.value });
      else if (target?.id === "secret-cover") await change("secrets_cover", { on: target.checked });
      else if (target?.id === "secret-mask") await keepMask({ secret_mask: target.value });
      else if (target?.id === "secret-mask-words") await keepMask({ secret_mask_words: target.value });
      else if ("secretEverywhere" in data) await change("secrets_choose", { secret: data.secret, everywhere: target.checked });
      else if ("secretPick" in data) {
        view.picked[target.checked ? "add" : "delete"](Number(data.secretPick));
        redraw();
      } else return false;
      return true;
    }
    const entry = (id) => view.data?.rows.find((row) => row.id === id);
    const typedNow = () => JSON.stringify([view.form.name, view.form.kind, view.form.source, view.form.value]);
    const unsaved = () => (view.form.secret ? typedNow() !== view.begun : !!(view.form.name.trim() || view.form.value));
    /* Keeps the form; false when it cannot be kept, and its field says why. */
    async function save() {
      const { name, secret } = view.form;
      if (!await change("secrets_save", { ...view.form })) return false;
      delete view.shown[secret];
      view.form = blank();
      redraw();
      Access.say(`${t("exportSaved")}: ${name}`);
      return true;
    }
    // The form of another one takes the place of the one that is closed: the focus goes to the pencil it was opened by.
    const toRow = (id) => id && document.querySelector(`[data-action="secret-edit"][data-secret="${CSS.escape(id)}"]`)?.focus({ preventScroll: true });

    async function handle(action, data) {
      switch (action) {
        case "secret-save": {
          const { secret } = view.form;
          if (await save()) toRow(secret);
          return true;
        }
        case "secret-cancel": {
          const { secret } = view.form;
          view.form = blank();
          view.wrong = "";
          redraw();
          toRow(secret);
          return true;
        }
        case "secret-edit": {
          const row = entry(data.secret);
          if (!row || (unsaved() && !await ask({ title: t("settingsUnsavedTitle"), text: t("textUnsavedText"), yes: t("discardChanges") }))) return true;
          view.form = { ...blank(), secret: row.id, name: row.name, kind: row.kind, source: row.source, value: row.source === "kept" ? "" : row.from };
          view.begun = typedNow();
          view.wrong = "";
          redraw();
          document.getElementById("secret-name")?.focus();
          return true;
        }
        case "secret-remove": {
          const row = entry(data.secret);
          if (row && await ask({ title: t("secretRemoveTitle").replace("{name}", row.name), text: t("secretRemoveText"), yes: t("secretRemove") })) await change("secrets_remove", { secret: row.id });
          return true;
        }
        case "secret-show":
          if (data.secret in view.shown) delete view.shown[data.secret];
          else try {
            view.shown[data.secret] = await rpc("secrets_reveal", { ...projectArgs(), secret: data.secret });
          } catch (error) {
            report(error);
          }
          redraw();
          return true;
        case "secret-forget":
          await change("secrets_forget", { secret: data.secret, place: data.place });
          return true;
        case "secret-unexcuse":
          await change("secrets_unexcuse", { secret: data.secret, index: Number(data.index) });
          return true;
        case "secret-move":
          await change("secrets_move", { name: t.plain("secretUnnamed") });
          return true;
        case "secret-find":
          view.busy = "find";
          redraw();
          Access.say(t("setupChecking"));
          try {
            view.found = await rpc("secrets_find", projectArgs());
            view.picked = new Set(view.found.map((_row, number) => number));
          } catch (error) {
            report(error);
          }
          view.busy = "";
          redraw();
          if (view.found) Access.say(view.found.length ? t("secretTake").replace("{count}", view.found.length) : t("secretFindNone").replace("{project}", host.folderName(view.data.project)));
          return true;
        case "secret-take":
          if (await change("secrets_take", { picks: view.found.filter((_row, number) => view.picked.has(number)) })) {
            view.found = null;
            redraw();
          }
          return true;
        case "secret-look":
          await look();
          redraw();
          return true;
        case "secret-see":
          view.path = data.path;
          await look();
          redraw();
          return true;
        case "secret-file": {
          const picked = await rpc("project_file", { ...projectArgs(), title: t("secretLookTitle") });
          if (!picked) return true;
          view.path = picked.inside || picked.path;
          await look();
          redraw();
          return true;
        }
        case "secret-folder":
          if (await chooseProject()) await load();
          return true;
        case "secret-spot":
          view.spot = view.spot === data.spot ? null : data.spot;
          redraw();
          if (part()) Access.say(`${part().name}. ${t("secretWhy_" + part().why)}`);
          return true;
        case "secret-fix": {
          const spot = part();
          if (!spot) return true;
          if (data.how === "everywhere") await change("secrets_choose", { secret: spot.secret, everywhere: true });
          else await change(data.how === "back" ? "secrets_include" : "secrets_excuse",
            { secret: spot.secret, ...(data.how === "line" || data.how === "back" ? { line: spot.mark } : {}), ...(data.how === "path" || data.how === "back" ? { path: view.look.path } : {}) });
          return true;
        }
      }
      return false;
    }
    /* Leaving the page: what was shown does not stay; a form begun waits, and goes with the window (reset). */
    function leave() {
      view.shown = {};
      view.found = null;
      view.problem = "";
    }
    function reset() {
      leave();
      view.form = blank();
      view.wrong = "";
    }

    // In the chat --------------------------------------------------------------------------------------------
    function card(question) {
      if (question.kind !== "secret_use") return null;
      const button = (value, label, primary = false) =>
        `<button class="btn${primary ? " primary" : ""}" data-action="answer" data-value="${value}">${escape(t(label))}</button>`;
      return { icon: "key", tone: "", actions: button("y", "secretPut", true) + (question.keep ? button("a", "secretAlways") : "") + button("n", "lockRefuse") };
    }
    return { body, index, load, handle, changed, typed, card, leave, reset, unsaved, flush: async () => !unsaved() || save(), draw: redraw };
  } };
})();

/* [[SECRET:shop_password]] as a sign with the secret's name: in an answer, and in what a tool brought back, where the app
   puts it in place of the value (sim_gui/secret_cover.py). The value comes with a click on it. Only where it stands as text:
   one inside an attribute (a link's address) stays as it is. label: what a click does, in the user's language. */
window.SecretsPage.signs = function signs(root, icon, label, id = "") {
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT), found = [];
  while (walker.nextNode()) if (walker.currentNode.data.includes("[[SECRET") && !walker.currentNode.parentElement?.closest(".secret-name")) found.push(walker.currentNode);
  for (const node of found) {
    const pieces = document.createDocumentFragment();
    node.data.split(/(\[\[SECRET(?::[^\[\]:\n]{1,60}(?::[0-9a-f]{6})?|_[0-9a-f]{8})\]\])/).forEach((text, number) => {
      if (number % 2 === 0) return text && pieces.append(text);
      const name = /^\[\[SECRET:([^:\]]+)/.exec(text)?.[1];
      const sign = document.createElement("span"); // a real button would break the line and stay out of a copy of the text
      sign.className = "secret-name";
      sign.title = label;
      sign.tabIndex = 0;
      sign.setAttribute("role", "button");
      sign.setAttribute("aria-pressed", "false");
      Object.assign(sign.dataset, { action: "secret-peek", mark: text, ...(id ? { id } : {}) });
      sign.innerHTML = icon("key");
      const words = document.createElement("span"), named = name && !name.startsWith("hidden_");
      words.textContent = named ? name.replaceAll("_", " ") : "•••";
      if (!named) sign.setAttribute("aria-label", label);
      sign.append(words);
      pieces.append(sign);
    });
    node.replaceWith(pieces);
  }
};
window.SecretsPage.names = function names(html, icon, label) {
  if (!html.includes("[[SECRET")) return html;
  const box = document.createElement("template");
  box.innerHTML = html;
  window.SecretsPage.signs(box.content, icon, label);
  return box.innerHTML;
};
document.addEventListener("keydown", (event) => {
  if (!["Enter", " "].includes(event.key) || !event.target.matches?.(".secret-name")) return;
  event.preventDefault();
  event.target.click();
});
/* A click on a sign: the value in its place, and the name again. */
window.SecretsPage.peek = async function peek(sign, value, t) {
  const words = sign.lastElementChild, open = sign.getAttribute("aria-pressed") === "true";
  if (open) {
    words.textContent = sign._name;
  } else {
    const found = await value(sign.dataset.mark);
    if (!found) return false;
    sign._name = words.textContent;
    words.textContent = found;
  }
  sign.classList.toggle("open", !open);
  sign.setAttribute("aria-pressed", String(!open));
  sign.title = t(open ? "secretShow" : "secretHide");
  if (sign.hasAttribute("aria-label")) sign.setAttribute("aria-label", open ? sign.title : words.textContent);
  return true;
};
