/* The first run: language and look, a model (a server found on this computer, or a cloud with its
   key), the folder the agent works in. A fresh install opens it by itself; Settings -> Connection
   opens it again. And the line that says a newer version is out (GitHub Releases). */
window.SetupWizard = (function setupWizard() {
  "use strict";
  return { create(host) {
    const { state, rpc, t, escape, icon, toast, own } = host;
    const STEPS = ["look", "model", "folder", "ready"];
    const view = { step: 0, presets: [], found: null, pick: null, cloud: null, url: "", key: "", models: [], model: "",
      status: null, busy: false, folder: "", temporary: false, updates: true, language: "", theme: "",
      network: { available: false, enabled: false }, browser: { available: false, enabled: false } };

    /* The page's own language at first: the system's, when the app speaks it. */
    function systemLanguage() {
      const known = host.languages().map(([code]) => code);
      for (const wanted of navigator.languages || [navigator.language || ""]) {
        const code = String(wanted).toLowerCase();
        const hit = known.find((row) => row.toLowerCase() === code) || known.find((row) => row.toLowerCase() === code.split("-")[0]);
        if (hit) return hit;
      }
      return known.includes("en") ? "en" : state.settings.language;
    }
    const shouldOpen = () => !state.settings.setup_done && !state.settings.ollama_host && !(state.sessions || []).length;

    async function open(again = false) {
      Object.assign(view, { step: 0, found: null, pick: null, cloud: null, url: "", key: "", models: [], model: "", status: null, own: null, coming: false,
        busy: false, folder: state.settings.default_project || "", temporary: false, updates: state.settings.update_check !== false,
        theme: state.settings.theme, language: again ? state.settings.language : systemLanguage(),
        network: { available: false, enabled: false }, browser: { available: false, enabled: false } });
      if (view.language !== state.settings.language) await use({ language: view.language });
      document.getElementById("modal-root").innerHTML =
        `<div class="modal-overlay setup-overlay" data-backdrop="keep"><section class="modal setup-modal" role="dialog" aria-modal="true" aria-labelledby="setup-title"></section></div>`;
      // A key or an address typed here is written nowhere before the last step.
      document.querySelector(".setup-modal").unsaved = () => !!view.key.trim() || (!!view.cloud && view.url.trim() !== (preset()?.url || ""));
      draw();
      try {
        const answer = await rpc("setup_presets", {});
        view.presets = answer.presets || [];
        // The servers that come with the app, offered when their packages are there: the network
        // (the internet for the agent) on at first, the browser off until chosen.
        for (const name of ["network", "browser"]) view[name] = { available: Boolean(answer[name]?.available), enabled: Boolean(answer[name]?.enabled) };
      } catch (error) { toast(error.message, true); }
      search();
      own.load();
    }
    /* The user's own model came up while the setup is open: it is the one, unless another was picked
       after its download was started. */
    function ownChanged() {
      if (!document.querySelector(".setup-modal[data-step]")) return;
      if (own.busy() && !view.coming) {
        Object.assign(view, { coming: true, pick: null, cloud: null, url: "", model: "", models: [], status: null });
        draw();
      }
      const result = own.result();
      if (!result || view.url === result.url || view.pick || view.cloud) return;
      Object.assign(view, { url: result.url, model: result.model, models: [], status: null, own: result });
      if (STEPS[view.step] !== "model") draw();
    }
    /* A choice shows at once (the language, the theme); it is saved when the setup ends. */
    let wanted = "";
    async function use(values) {
      if (values.language) {
        wanted = values.language;
        await host.learnLanguage(values.language).catch((error) => toast(error.message, true));
        if (wanted !== values.language) return; // another one was chosen meanwhile
      }
      state.settings = { ...state.settings, ...values };
      host.applyTheme();
      host.translateStatic();
    }
    async function search() {
      view.found = null;
      draw();
      try {
        view.found = await rpc("setup_detect", {});
      } catch {
        view.found = [];
      }
      // One server found, and nothing chosen yet: it is the one.
      if (view.found.length && !view.pick && !view.cloud) choose(view.found[0].id);
      draw();
    }
    function choose(id) {
      const found = (view.found || []).find((row) => row.id === id);
      view.pick = found ? id : null;
      view.cloud = null;
      view.url = found?.url || "";
      view.models = found?.models || [];
      view.model = view.models[0] || "";
      view.status = found ? { kind: "connected", count: view.models.length } : null;
    }
    function cloud(id) {
      const preset = view.presets.find((row) => row.id === id);
      view.cloud = id;
      view.pick = null;
      view.url = preset ? preset.url : "";
      view.models = [];
      view.model = "";
      view.status = null;
    }
    async function check() {
      view.busy = true;
      view.status = { kind: "checking" };
      draw();
      showAnswer();
      try {
        const answer = await rpc("setup_check", { url: view.url, key: view.key });
        view.models = answer.models || [];
        view.model = view.models.includes(view.model) ? view.model : view.models[0] || "";
        view.status = answer.ok ? { kind: "connected", count: view.models.length } : { kind: "failed", error: answer.error || "", status: answer.status };
      } catch (error) {
        view.status = { kind: "failed", error: error.message };
      }
      view.busy = false;
      draw();
      showAnswer();
    }
    /* What came of a press is brought into view with the models it found: in a low window it would stand below the edge. */
    const showAnswer = () => document.querySelector(".setup-answer")?.scrollIntoView({ block: "nearest" });
    /* Made when drawn, so a language chosen meanwhile shows in it too. */
    const statusText = () => ({ checking: t("setupChecking"), connected: t("setupConnected").replace("{count}", view.status.count),
      failed: ModelField.says(t, view.status) })[view.status.kind];
    const preset = () => view.presets.find((row) => row.id === (view.pick || view.cloud)) || null;

    /* Drawing ----------------------------------------------------------------------------- */
    function draw() {
      const root = document.querySelector(".setup-modal");
      if (!root) return;
      const step = STEPS[view.step];
      const dots = STEPS.map((name, index) => `<li class="${index === view.step ? "current" : index < view.step ? "done" : ""}"${index === view.step ? ' aria-current="step"' : ""}>` +
        `<span>${index < view.step ? icon("check") : index + 1}</span>${escape(t("setupStep_" + name))}${index < view.step ? `<b class="sr-only">, ${escape(t("done"))}</b>` : ""}</li>`).join("");
      const body = { look, model, folder, ready }[step]();
      // The same step drawn again (a choice made) stays where it was scrolled to.
      const same = root.dataset.step === step, kept = same ? root.querySelector(".setup-body")?.scrollTop || 0 : 0;
      root.dataset.step = step;
      const back = view.step ? `<button class="btn" data-action="setup-back">${escape(t("setupBack"))}</button>` : "";
      const next = step === "ready"
        ? `<button class="btn primary" data-action="setup-finish">${icon("zap")}${escape(t("setupStart"))}</button>`
        : `<button class="btn primary" data-action="setup-next"${step === "model" && view.busy ? " disabled" : ""}>${escape(t("setupNext"))}</button>`;
      const stayed = Redraw.into(root, `<header class="setup-head"><div class="setup-brand"><span class="brand-symbol">${window.Icons.logo()}</span><span>Workroom Agent</span></div>` +
        `<ol class="setup-steps">${dots}</ol><button class="setup-skip" data-action="setup-skip">${escape(t("setupSkip"))}</button></header>` +
        `<div class="setup-body">${body}</div><footer class="setup-foot">${back}<span class="scheme-spacer"></span>${next}</footer>`, true);
      root.querySelector(".setup-body").scrollTop = kept;
      // Another step begins at its heading, for the eye and for a screen reader.
      const heading = root.querySelector("#setup-title");
      heading.tabIndex = -1;
      if (!stayed) (root.querySelector("[data-setup-focus]") || (same ? null : heading))?.focus({ preventScroll: true });
    }
    function look() {
      const languages = host.languages().map(([code, name]) =>
        `<button class="setup-choice${code === state.settings.language ? " chosen" : ""}" aria-pressed="${code === state.settings.language}" data-action="setup-language" data-code="${escape(code)}" lang="${escape(code)}">${escape(name)}</button>`).join("");
      const themes = [["light", "sun"], ["dark", "moon"], ["system", "monitor"]].map(([name, ic]) =>
        `<button class="setup-theme${state.settings.theme === name ? " chosen" : ""}" aria-pressed="${state.settings.theme === name}" data-action="setup-theme" data-theme="${name}">` +
        `<span class="setup-swatch ${name}"></span>${icon(ic)}${escape(t("setupTheme_" + name))}</button>`).join("");
      return `<h2 id="setup-title">${escape(t("setupWelcome"))}</h2><p class="setup-lead">${escape(t("setupWelcomeLead"))}</p>` +
        `<h3>${escape(t("setupLanguage"))}</h3><div class="setup-languages">${languages}</div>` +
        `<h3>${escape(t("setupLook"))}</h3><div class="setup-themes">${themes}</div>` +
        `<h3>${escape(t("setupSize"))}</h3><p class="setup-lead">${escape(t("setupSizeLead"))}</p>` +
        `<div class="setup-size">${sizeRow("ui_scale", "uiScale")}${sizeRow("font_size", "fontSize")}` +
        `<div class="setup-sample"><strong>${escape(t("setupSampleTitle"))}</strong><p>${escape(t("setupSample"))}</p></div></div>`;
    }
    /* The interface's scale and its text size, tried on here: the window itself changes as they
       move (applied when the slider is let go, or at once with − and +). */
    const SIZES = { ui_scale: { low: 70, high: 200, step: 10, unit: "%", normal: 100 }, font_size: { low: 10, high: 24, step: 1, unit: "", normal: 15 } };
    function sizeRow(key, label) {
      const size = SIZES[key], value = Number(state.settings[key]) || size.normal;
      const fill = `--fill:${Math.round((100 * (value - size.low)) / (size.high - size.low))}%`;
      return `<div class="setup-size-row"><span>${escape(t(label))}</span><div class="size-control">` +
        `<button class="icon-button small" data-action="setup-size" data-key="${key}" data-step="${-size.step}" aria-label="${escape(t("sizeSmaller").replace("{name}", t(label)))}">${icon("minus")}</button>` +
        `<input type="range" class="param-range" data-setup="${key}" min="${size.low}" max="${size.high}" step="${size.step}" value="${value}" style="${fill}" aria-label="${escape(t(label))}">` +
        `<button class="icon-button small" data-action="setup-size" data-key="${key}" data-step="${size.step}" aria-label="${escape(t("sizeLarger").replace("{name}", t(label)))}">${icon("plus")}</button>` +
        `<output data-setup-value="${key}">${value}${size.unit}</output></div></div>`;
    }
    function model() {
      const found = view.found === null
        ? `<div class="setup-searching"><span class="setup-spinner"></span>${escape(t("setupSearching"))}</div>`
        : view.found.length
          ? `<div class="setup-servers">${view.found.map((row) =>
            `<button class="setup-server${view.pick === row.id ? " chosen" : ""}" aria-pressed="${view.pick === row.id}" data-action="setup-server" data-id="${escape(row.id)}">` +
            `${icon("cpu")}<span><strong>${escape(row.name)}</strong><small>${escape(Way.dots(row.url, t("setupModels").replace("{count}", row.models.length)))}</small></span></button>`).join("")}</div>`
          : `<p class="setup-empty">${escape(t("setupNothingFound"))}</p>`;
      const clouds = view.presets.filter((row) => !row.local);
      const chosen = preset();
      const models = view.models.length ? `<label class="setup-model">${escape(t("setupModel"))}<select data-setup="model">` +
        view.models.map((name) => `<option${name === view.model ? " selected" : ""}>${escape(name)}</option>`).join("") + `</select></label>` : "";
      const answer = view.status || models ? `<div class="setup-answer">` + (view.status ? `<p class="setup-status ${view.status.kind}" role="status">` +
        `${view.status.kind === "checking" ? `<span class="setup-spinner"></span>` : icon(view.status.kind === "connected" ? "check" : "info")}` +
        `<span>${escape(statusText())}</span></p>` : "") + models + `</div>` : "";
      const form = view.cloud ? `<div class="setup-cloud-form">` +
        `<label>${escape(t("setupAddress"))}<input data-setup="url" value="${escape(view.url)}" spellcheck="false"></label>` +
        (chosen?.keys || view.cloud === "custom" ? `<label>${escape(t("setupKey"))}<span class="setup-key-row"><input data-setup="key" type="password" autocomplete="off" value="${escape(view.key)}" data-setup-focus placeholder="${escape(t("setupKeyPlaceholder"))}">` +
          (chosen?.keys ? `<button class="btn" data-action="setup-link" data-url="${escape(chosen.keys)}">${icon("arrow-up-right")}${escape(t("setupGetKey"))}</button>` : "") + `</span></label>` : "") +
        `<button class="btn" data-action="setup-check"${view.busy ? " disabled" : ""}>${icon("refresh")}${escape(t("setupCheck"))}</button>${answer}</div>` : "";
      return `<h2 id="setup-title">${escape(t("setupModelTitle"))}</h2><p class="setup-lead">${escape(t("setupModelLead"))}</p>` +
        own.card() + `<div class="setup-columns own-others"><section><h3>${icon("monitor")}${escape(t("setupRunning"))}` +
        `<button class="icon-button small" data-action="setup-search" title="${escape(t("setupSearchAgain"))}" aria-label="${escape(t("setupSearchAgain"))}">${icon("refresh")}</button></h3>` +
        found + `</section>` +
        `<section><h3>${icon("globe")}${escape(t("setupCloud"))}</h3><div class="setup-clouds">` +
        clouds.map((row) => `<button class="setup-chip${view.cloud === row.id ? " chosen" : ""}" aria-pressed="${view.cloud === row.id}" data-action="setup-cloud" data-id="${escape(row.id)}">${escape(row.name)}</button>`).join("") +
        `<button class="setup-chip${view.cloud === "custom" ? " chosen" : ""}" aria-pressed="${view.cloud === "custom"}" data-action="setup-cloud" data-id="custom">${escape(t("setupOther"))}</button></div>${form}</section></div>` + (view.cloud ? "" : answer);
    }
    function folder() {
      const where = view.temporary ? t("setupTemporaryChosen") : view.folder || t("setupNoFolder");
      const chosen = view.temporary || view.folder;
      return `<h2 id="setup-title">${escape(t("setupFolderTitle"))}</h2><p class="setup-lead">${escape(t("setupFolderLead"))}</p>` +
        `<div class="setup-folder${chosen ? " chosen" : ""}"><span class="setup-badge">${icon("folder")}</span><code>${escape(where)}</code>` +
        `<div class="setup-row"><button class="btn primary" data-action="setup-folder">${icon("folder-plus")}${escape(t("setupChooseFolder"))}</button>` +
        `<button class="btn" data-action="setup-temporary">${escape(t("setupTemporary"))}</button></div></div>` +
        `<p class="setup-hint">${escape(t("setupFolderHint"))}</p>`;
    }
    /* One switch with what it is and, under it, what it costs. */
    function option(name, symbol, label, hint, on, extra = "") {
      return `<label class="setup-option${extra}"><span class="setup-badge">${icon(symbol)}</span>` +
        `<span class="setup-option-text"><strong>${escape(label)}</strong>${hint ? `<small>${escape(hint)}</small>` : ""}</span>` +
        `<input class="switch" type="checkbox" data-setup="${name}"${on ? " checked" : ""}></label>`;
    }
    function ready() {
      const chosen = preset();
      // What was chosen, one card per step; a card goes back to its step.
      const facts = [["look", "palette", t("setupLanguage"), host.languages().find(([code]) => code === state.settings.language)?.[1] || state.settings.language],
        ["model", "cpu", t("setupStep_model"), view.url ? Way.dots(chosen?.name || (view.own?.url === view.url && view.own.name) || view.url, view.model || t("setupModelLater")) : t(own.busy() ? "setupOwnComing" : "setupModelLater")],
        ["folder", "folder", t("setupStep_folder"), view.temporary ? t("setupTemporaryChosen") : view.folder || t("setupNoFolder")]];
      return `<h2 id="setup-title">${escape(t("setupReadyTitle"))}</h2><p class="setup-lead">${escape(t("setupReadyLead"))}</p>` +
        `<div class="setup-summary">${facts.map(([step, symbol, label, value]) =>
          `<button class="setup-fact" data-action="setup-go" data-step="${STEPS.indexOf(step)}"><span class="setup-badge">${icon(symbol)}</span>` +
          `<span><small>${escape(label)}</small><strong title="${escape(value)}">${escape(value)}</strong></span></button>`).join("")}</div>` +
        `<div class="setup-options">` + option("updates", "refresh", t("setupUpdates"), "", view.updates) +
        (view.network.available ? option("network", "link", t("setupNetwork"), t("setupNetworkHint"), view.network.enabled, " setup-network") : "") +
        (view.browser.available ? option("browser", "globe", t("setupBrowser"), t("setupBrowserHint"), view.browser.enabled, " setup-check") : "") +
        `</div><p class="setup-hint">${escape(t("setupLaterHint"))}</p>`;
    }

    /* Acting ------------------------------------------------------------------------------ */
    async function finish(skipped) {
      const chosen = preset();
      const args = { language: state.settings.language, theme: state.settings.theme, update_check: view.updates,
        ui_scale: Number(state.settings.ui_scale) || 100, font_size: Number(state.settings.font_size) || 15 };
      if (!skipped && view.url) Object.assign(args, { url: view.url, provider: chosen?.provider || (view.own?.url === view.url && view.own.provider) || "auto", model: view.model, key: view.key });
      // Skipped, the browser stays as it was (off on a fresh install), and so does the network once
      // set up; a fresh install skipped gets it as shown (on unless unticked).
      if (view.network.available && (!skipped || !state.settings.setup_done)) args.network = view.network.enabled;
      if (!skipped && view.browser.available) args.browser = view.browser.enabled;
      try {
        state.settings = await rpc("setup_finish", args);
        view.key = "";
        host.closeModal();
        host.applyTheme();
        host.translateStatic();
        host.rerender();
        if (!skipped) toast(t("setupDone"));
      } catch (error) { toast(error.message, true); }
    }
    async function handle(action, data, event) {
      if (!action.startsWith("setup-") && !action.startsWith("update-")) return false;
      switch (action) {
        case "setup-open": host.closeModal(); await open(true); break;
        case "setup-language": await use({ language: data.code }); draw(); break;
        case "setup-theme": use({ theme: data.theme }); draw(); break;
        case "setup-size": {
          const size = SIZES[data.key];
          const value = Math.min(size.high, Math.max(size.low, (Number(state.settings[data.key]) || size.normal) + Number(data.step)));
          UiZoom.press(event, () => document.querySelector(`[data-action="setup-size"][data-key="${data.key}"][data-step="${data.step}"]`), () => {
            use({ [data.key]: value });
            draw();
            // The window's scale changed under it: the sizes stay in view.
            document.querySelector(".setup-size")?.scrollIntoView({ block: "nearest" });
          });
          break;
        }
        case "setup-search": await search(); break;
        case "setup-server": choose(data.id); draw(); showAnswer(); break;
        case "setup-cloud": cloud(data.id); draw(); break;
        case "setup-check": await check(); break;
        case "setup-link": await rpc("open_url", { url: data.url }).catch((error) => toast(error.message, true)); break;
        case "setup-folder": {
          const path = await rpc("choose_project", { title: t("setupChooseFolder") });
          if (path) Object.assign(view, { folder: path, temporary: false });
          draw();
          break;
        }
        case "setup-temporary":
          state.settings = await rpc("use_temporary");
          Object.assign(view, { temporary: true, folder: "" });
          draw();
          break;
        case "setup-back": view.step = Math.max(0, view.step - 1); draw(); break;
        case "setup-go": view.step = Math.max(0, Math.min(STEPS.length - 1, Number(data.step) || 0)); draw(); break;
        case "setup-next":
          // A cloud chosen and its key typed, but not checked: checked on the way.
          if (STEPS[view.step] === "model" && view.cloud && view.url && !view.models.length) {
            await check();
            if (!view.models.length) return true;
          }
          view.step = Math.min(STEPS.length - 1, view.step + 1);
          draw();
          break;
        case "setup-finish": await finish(false); break;
        case "setup-skip": await host.leave(); break;
        case "update-install": await install(); break;
        case "update-copy":
          await rpc("copy", { text: data.command });
          toast(t("copied"));
          break;
        case "update-notes": await rpc("open_url", { url: data.url }).catch((error) => toast(error.message, true)); break;
        case "update-skip":
          state.settings = await rpc("update_skip", { version: data.version });
          document.getElementById("update-banner")?.remove();
          break;
        case "update-later": document.getElementById("update-banner")?.remove(); break;
        case "update-check-now": await checkNow(); break;
        default: return false;
      }
      return true;
    }
    function input(target, kind = "input") {
      const name = target.dataset.setup;
      if (!name) return;
      if (SIZES[name]) {
        const size = SIZES[name], value = Number(target.value);
        target.style.setProperty("--fill", `${Math.round((100 * (value - size.low)) / (size.high - size.low))}%`);
        const shown = document.querySelector(`[data-setup-value="${name}"]`);
        if (shown) shown.textContent = value + size.unit;
        if (kind === "change") use({ [name]: value });  // let go: the window takes it
        return;
      }
      if (name === "updates") view.updates = target.checked;
      else if (name === "browser" || name === "network") view[name].enabled = target.checked;
      else view[name] = target.value;
      if (name === "url" || name === "key") {
        view.models = [];  // another server or key: checked anew
        view.status = null;
      }
    }

    /* A newer version (GitHub Releases) -------------------------------------------------- */
    function showUpdate(found) {
      document.getElementById("update-banner")?.remove();
      const node = document.createElement("div");
      node.id = "update-banner";
      node.className = `update-banner${found.command ? " typed" : ""}`;
      node.setAttribute("role", "status");
      node.innerHTML = `${icon("spark")}<span><strong>${escape(t("updateAvailable").replace("{version}", found.version))}</strong>` +
        `<small>${escape(t(found.command ? "updateByCommand" : "updateCurrent").replace("{version}", found.current))}</small></span>` +
        // A long one goes on after a slash or a space, not in the middle of a name, nor after the hyphen of an option.
        (found.command ? `<code dir="ltr">${escape(found.command).replace(/[^\s/\\]+[/\\]*/g, "<span>$&</span><wbr>")}</code>` : "") +
        `<div><button class="btn" data-action="update-notes" data-url="${escape(found.page)}">${escape(t("updateNotes"))}</button>` +
        (found.command ? `<button class="btn primary" data-action="update-copy" data-command="${escape(found.command)}">${icon("copy")}${escape(t("updateCopyCommand"))}</button>`
          : `<button class="btn primary" data-action="update-install">${icon("arrow-up-right")}${escape(t(found.install ? "updateInstall" : "updateDownload"))}</button>`) +
        `</div><button class="icon-button small" data-action="update-skip" data-version="${escape(found.version)}" title="${escape(t("updateSkip"))}" aria-label="${escape(t("updateSkip"))}">${icon("close")}</button>`;
      document.body.append(node);
    }
    async function install() {
      const button = document.querySelector('#update-banner [data-action="update-install"]');
      if (button) { button.disabled = true; button.textContent = t("updateDownloading"); }
      try {
        const answer = await rpc("update_install", {});
        if (answer?.started) toast(t("updateStarting"));
        else document.getElementById("update-banner")?.remove();
      } catch (error) {
        toast(error.message, true);
        if (button) { button.disabled = false; button.textContent = t("updateInstall"); }
      }
    }
    async function checkNow() {
      const out = document.getElementById("update-result");
      if (out) out.textContent = t("updateChecking");
      try {
        const found = await rpc("update_check", {});
        if (found.available) showUpdate(found);
        if (out) out.textContent = found.available ? t("updateAvailable").replace("{version}", found.version) : t("updateLatest").replace("{version}", found.current);
      } catch (error) {
        if (out) out.textContent = t("updateFailed").replace("{error}", error.message);
      }
    }
    return { open, shouldOpen, skip: () => finish(true), handle, input, showUpdate, ownChanged };
  } };
})();
