/* One's own model in one press: the card with an engine, a model and a place chosen beforehand, the
   download, the check, and what to do when something fails. The same card stands in the first-run
   setup and in Settings -> Model servers, where what was downloaded is looked after too.

   What a press downloads is a plan the app made and the card shows: its size, its folder, the sites it
   comes from. Nothing is asked of a site before a press (own_model_hub.py). */
window.OwnModel = (function ownModel() {
  "use strict";
  const ENGINES = { llamacpp: "llama.cpp", ollama: "Ollama", koboldcpp: "KoboldCpp", lmstudio: "LM Studio", strata: "Strata" };
  // Names of makers and techniques, the same in every language; the others are words (ownBuild_...).
  const BUILDS = { cuda13: "NVIDIA, CUDA 13", cuda12: "NVIDIA, CUDA 12", cuda: "NVIDIA, CUDA", vulkan: "Vulkan", rocm: "AMD ROCm", sycl: "Intel SYCL", metal: "Apple Metal" };
  const TABS = ["engine", "model", "where", "sources"];

  return { ENGINES, BUILDS, create(host) {
    const { state, rpc, t, escape, icon, toast, ask, renderSettings } = host;
    const view = { data: null, loading: false, error: "", choice: null, plan: null, trouble: null, planning: 0, job: null, words: false };
    const shelf = { data: null, loading: false, news: {} };
    // The window behind "Change": a copy of the choice, and what was asked of the sites for it.
    let draft = null;
    const call = async (action, args = {}) => {
      const answer = await rpc("own_model", { ...args, action });
      if (answer && answer.trouble) throw Object.assign(new Error(words(answer.trouble)), { trouble: answer.trouble });
      return answer;
    };
    const put = (key, values) => Object.entries(values).reduce((text, [name, value]) => text.split(`{${name}}`).join(value), t(key));

    /* Sizes as the system's own file windows count them, in the reader's words. */
    function size(bytes, whole = false) {
      const giga = bytes >= 2 ** 30 * 0.95;
      const value = bytes / (giga ? 2 ** 30 : 2 ** 20);
      return new Intl.NumberFormat(state.settings.language || "en", { style: "unit", unit: giga ? "gigabyte" : "megabyte",
        maximumFractionDigits: giga && value < 100 && !whole ? 1 : 0 }).format(value);
    }
    const number = (value) => new Intl.NumberFormat(state.settings.language || "en", { maximumFractionDigits: 1 }).format(value);
    const percent = (part) => new Intl.NumberFormat(state.settings.language || "en", { style: "percent" }).format(part);
    function duration(seconds) {
      const unit = seconds < 90 ? ["second", seconds] : seconds < 5400 ? ["minute", seconds / 60] : ["hour", seconds / 3600];
      return new Intl.NumberFormat(state.settings.language || "en", { style: "unit", unit: unit[0], unitDisplay: "long", maximumFractionDigits: 0 }).format(Math.max(1, Math.round(unit[1])));
    }
    const numbered = (item) => (item.build === "custom" ? "" : String(item.label || item.version || "").replace(/^v(?=\d)/, ""));
    const engineName = (engine) => ENGINES[engine] || engine;
    const buildName = (build) => BUILDS[build] || t("ownBuild_" + build);
    const disk = (folder) => (/^[A-Za-z]:/.test(folder) ? folder.slice(0, 2) : folder);
    const base = (path) => String(path || "").split(/[\\/]/).pop();

    /* What went wrong, said by its key; "detail" is a site, a file or a folder. */
    function words(trouble) {
      const [first, second] = String(trouble.detail || "").split("|");
      const key = "ownErr_" + trouble.key;
      const text = t(key) === key ? t("ownErr_unknown") : t(key);
      return text.split("{detail}").join(trouble.key === "space" ? disk(first) : first).split("{size}").join(second ? size(Number(second)) : "");
    }

    /* Asking the app ------------------------------------------------------------------------ */
    async function load(again = false) {
      if (view.loading || (view.data && !again)) return;
      view.loading = true;
      view.error = "";
      paint();
      try {
        view.data = await call("overview");
        view.job = view.data.job;
        if (!view.choice || again) view.choice = first();
      } catch (error) {
        view.error = error.message;
      }
      view.loading = false;
      if (view.choice) await plan();
      paint();
    }
    /* The choice made beforehand: what is here already, else what the app would fetch. */
    function first() {
      const { here, engine, files, models } = view.data;
      if (!here && !engine) return null;
      const choice = here ? { engine: here.engine, program: here.program } : { engine: engine.engine, build: engine.builds[0].build };
      const file = files.find((row) => row.first);
      if (file && choice.engine !== "ollama") return { ...choice, file: file.value, vision_file: file.vision || "" };
      return models.length ? { ...choice, model: models[0].model.id, model_build: models[0].build.name } : null;
    }
    async function plan() {
      const turn = ++view.planning;
      try {
        const made = await call("plan", { choice: view.choice });
        if (turn !== view.planning) return;
        Object.assign(view, { plan: made, trouble: null });
      } catch (error) {
        if (turn !== view.planning) return;
        Object.assign(view, { plan: null, trouble: error.message });
      }
    }
    async function start(choice) {
      if (choice) view.choice = choice;
      if (choice || !view.plan) await plan();
      if (!view.plan) throw new Error(view.trouble || t("ownErr_unknown"));
      view.job = await call("start", { plan: view.plan.id });
      view.aside = false;
    }

    /* The card ------------------------------------------------------------------------------ */
    const button = (action, label, glyph = "", kind = "", data = "") =>
      `<button class="btn ${kind}" data-action="${action}" ${data}>${glyph ? icon(glyph) : ""}${escape(label)}</button>`;
    const tag = (text, glyph = "", plain = false) => `<em class="own-tag${plain ? " plain" : ""}">${glyph ? icon(glyph) : ""}${escape(text)}</em>`;
    const spinner = `<span class="setup-spinner"></span>`;
    const head = (title, sub, glyph = "cpu") => `<div class="own-head"><span class="setup-badge">${icon(glyph)}</span><span><strong>${title}</strong><small>${escape(sub)}</small></span></div>`;
    const link = (url, text) => (url ? `<button class="setup-link" data-action="own-link" data-url="${escape(url)}">${escape(text)}</button>` : escape(text));
    const row = (label, main, sub, tab) => `<div class="own-row"><span>${escape(t(label))}</span><span><strong>${main}</strong><small>${sub}</small></span>` +
      `<button class="btn" data-action="own-change" data-tab="${tab}" aria-label="${escape(t("ownChange") + ": " + t(label))}">${escape(t("ownChange"))}</button></div>`;

    function computer() {
      const { card, computer: pc, memory } = view.data;
      const whole = size(pc.memory.total, true);
      if (memory.kind === "unified") return put("ownPcShared", { memory: whole });
      return card ? put("ownPcCard", { card: card.name.replace(/^NVIDIA /, ""), video: size(card.memory, true), memory: whole }) : put("ownPcPlain", { memory: whole });
    }
    /* How a model would sit here, in words. */
    const fitText = (model) => t(view.data.memory.kind === "processor" ? "ownFit_processor" : model.fits === "fast" ? "ownFit_fast" : model.fits === "partly" ? "ownFit_partly" : "ownFit_no");
    const offered = (choice) => (view.data.models || []).find((item) => item.model.id === choice.model && item.build.name === choice.model_build);

    function engineRow() {
      const { choice, plan: made } = view;
      if (choice.program) return row("ownEngine", escape(engineName(choice.engine)) + tag(t("ownHere"), "check"), escape(choice.program), "engine");
      const offer = view.data.offers.find((item) => item.engine === choice.engine);
      const files = (made?.items || []).filter((item) => item.kind === "engine");
      const version = choice.version && choice.version !== offer?.version ? choice.version : String(offer?.label || "").replace(/^v/, "");
      const ready = made && !files.length;
      return row("ownEngine", escape(`${engineName(choice.engine)} ${choice.archive ? "" : version}`.trim()) + (ready ? tag(t("ownHere"), "check") : tag(buildName(choice.archive ? "custom" : choice.build), "", true)),
        ready ? escape(made.engine.program) : escape(choice.archive ? choice.archive.url : put("ownEngineFetch", { size: size(files.reduce((sum, item) => sum + item.size, 0)) })), "engine");
    }
    function modelRow() {
      const { choice, plan: made } = view;
      if (choice.file) return row("ownModelLabel", escape(made?.model.name || base(choice.file)) + tag(t("ownOnDisk"), "check"), escape(choice.file), "model");
      const known = offered(choice);
      const files = (made?.items || []).filter((item) => item.kind !== "engine");
      const facts = [known && fitText(known), made?.model.vision && t("ownSees"), size(files.reduce((sum, item) => sum + item.size, 0))].filter(Boolean).map(escape);
      if (made?.model.license) facts.push(link(made.model.license_url, made.model.license));
      const name = known ? known.model.name : made?.model.name || choice.repo || "";
      return row("ownModelLabel", escape(name) + (known ? tag(t("ownRole_" + known.role), known.role === "best" ? "check" : "", known.role !== "best") : ""), facts.join(" · "), "model");
    }
    function whereRow() {
      const folder = view.plan?.folders.models || view.data.folders.models;
      const other = view.plan && view.plan.folders.engines !== view.plan.folders.models && !sameParent(view.plan.folders.engines, folder);
      const free = view.plan?.disks.find((item) => disk(item.folder) === disk(folder))?.free ?? view.data.places[0]?.free ?? 0;
      return row("ownWhere", escape(other ? folder : parent(folder)), escape(put("ownFree", { size: size(free) })), "where");
    }
    const parent = (path) => (/[\\/](models|engines)$/.test(path) ? path.replace(/[\\/][^\\/]+$/, "") : path);
    const sameParent = (one, two) => parent(one) === parent(two);

    function choosing() {
      if (view.loading && !view.data) return `<div class="own-card" data-own><div class="own-head">${spinner}<span>${escape(t("ownLooking"))}</span></div></div>`;
      if (view.error) return `<div class="own-card" data-own><div class="own-head"><span class="own-warn">${escape(view.error)}</span>${button("own-reload", t("refresh"), "refresh")}</div></div>`;
      if (!view.data) return `<div class="own-card" data-own></div>`;
      const title = `${escape(t("ownTitle"))}${tag(t("ownFreePrivate"))}`;
      if (!view.choice) {
        return `<div class="own-card" data-own>${head(title, computer())}<div class="own-foot"><span><strong>${escape(t(view.data.engine || view.data.here ? "ownTooWeak" : "ownNoEngine"))}</strong>` +
          `<small>${escape(t("ownTooWeakHelp"))}</small></span></div></div>`;
      }
      const made = view.plan, nothing = made && !made.download;
      const short = made?.disks.find((item) => item.short);
      const target = made && (made.disks.find((item) => disk(item.folder) === disk(made.folders.models)) || made.disks[0]);
      const line = view.trouble ? `<strong class="own-warn">${escape(view.trouble)}</strong>`
        : short ? `<strong class="own-warn">${escape(put("ownErr_space", { detail: disk(short.folder), size: size(short.need + 2 ** 30 - short.free) }))}</strong>`
          : !made ? `<strong>${spinner} ${escape(t("ownCounting"))}</strong>`
            : nothing ? `<strong>${escape(t("ownNothing"))}</strong><small>${escape(t("ownNothingHelp"))}</small>`
              : `<strong>${escape(put("ownTotal", { size: size(made.download), disk: disk(target.folder), left: size(target.left) }))}</strong>` +
                `<small>${escape(put("ownFrom", { sites: new Intl.ListFormat(state.settings.language || "en", { type: "conjunction" }).format(made.hosts) }))}</small>`;
      return `<div class="own-card" data-own>${head(title, computer())}${engineRow()}${modelRow()}${made?.items.length ? whereRow() : ""}` +
        `<div class="own-foot"><span>${line}</span><button class="btn primary" data-action="own-start"${made && !short ? "" : " disabled"}>${icon("zap")}${escape(t(nothing ? "ownStart" : "ownDownload"))}</button></div></div>`;
    }

    /* A job: the download, the start and the check, or what went wrong and what to do ------------ */
    const STEP = { done: () => icon("check"), now: () => spinner, later: () => `<span class="own-dot"></span>` };
    const step = (kind, text, right = "") => `<li class="${kind}">${STEP[kind]()}<span>${escape(text)}</span><span>${escape(right)}</span></li>`;

    function jobCard() {
      const job = view.job, trial = job.trial, engine = `${engineName(job.engine.engine)} ${numbered(job.engine)}`.trim();
      const name = job.only === "engine" ? engine : job.model.name;
      if (trial?.state === "done") return works(job, trial, name, engine);
      if (trial?.state === "failed") return failed(job, name, engine, trial.result, trial);
      if (job.state === "failed") return failed(job, name, engine, job.error, null);
      const where = Way.dots(engine, parent(job.folders.models));
      if (job.state === "ready" && !trial && job.only !== "engine") {
        // Finished before the app was closed: its server started with the app, or its files wait.
        if (["starting", "ready"].includes(job.server)) {
          const on = job.server === "ready";
          return `<div class="own-card" data-own>${head(escape(on ? put("ownWorks", { name }) : name), Way.dots(engine, job.url), "zap")}<div class="own-foot"><span>${on ? "" : spinner} ${escape(t("launchState_" + job.server))}</span>` +
            `${button("own-forget", t("ownChooseOther"))}</div></div>`;
        }
        return `<div class="own-card" data-own>${head(escape(name), where)}<div class="own-foot"><span><strong>${escape(t("ownFilesHere"))}</strong></span>` +
          `${button("own-forget", t("ownChooseOther"))}${button("own-launch", t("ownStart"), "zap", "primary")}</div></div>`;
      }
      const engineSize = job.items.filter((item) => item.kind === "engine").reduce((sum, item) => sum + item.size, 0);
      const modelSize = job.items.filter((item) => item.kind !== "engine").reduce((sum, item) => sum + item.size, 0);
      const engineDone = !!job.engine.program, modelDone = job.items.filter((item) => item.kind !== "engine").every((item) => item.done);
      const loads = job.state !== "ready", now = job.state === "paused" ? "later" : "now";
      const steps = (engineSize ? step(engineDone ? "done" : now, t(engineDone ? "ownStepEngineDone" : "ownStepEngine"), size(engineSize)) : "") +
        (modelSize ? step(modelDone ? "done" : engineDone ? now : "later", t(modelDone ? "ownStepModelDone" : "ownStepModel"), size(modelSize)) : "") +
        (job.only === "engine" ? "" : step(!trial ? "later" : trial.step === "start" ? "now" : "done", t("ownStepStart")) +
          step(trial && trial.step !== "start" ? "now" : "later", t("ownStepCheck")));
      return `<div class="own-card" data-own>${head(escape(name), where, loads ? "import" : "cpu")}${loads ? progress(job) : ""}<ul class="own-steps">${steps}</ul></div>`;
    }
    function progress(job) {
      const paused = job.state === "paused", part = job.size ? Math.min(1, job.done / job.size) : 0;
      const doing = paused ? t(job.interrupted ? "ownInterrupted" : "ownPaused")
        : { unpack: t("ownUnpacking"), try: t("ownTryingEngine"), check: t("ownReadingOver"), wait: t("ownWaitingSite") }[job.doing] ||
          (job.size ? put("ownLoading", { done: size(job.done), size: size(job.size) }) : t("ownStepEngine"));
      const pace = paused ? put("ownLoaded", { done: size(job.done), size: size(job.size) })
        : job.speed ? put("ownPace", { speed: size(job.speed), left: duration(job.left || 1) }) : "";
      return `<div class="own-go"><div class="own-line"><strong>${escape(doing)}</strong><span>${escape(percent(part))}</span></div>` +
        `<div class="own-bar" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${Math.round(part * 100)}" aria-label="${escape(doing)}"><i style="width:${(part * 100).toFixed(1)}%"></i></div>` +
        `<div class="own-line"><small>${escape(pace)}</small><span class="own-acts">` +
        (paused ? button("own-resume", t("ownResume"), "zap", "primary") : button("own-pause", t("ownPause"))) + button("own-cancel", t("cancel"), "close") + `</span></div></div>`;
    }
    function works(job, trial, name, engine) {
      const result = trial.result;
      return `<div class="own-card" data-own>${head(escape(put("ownWorks", { name })) + tag(t("ownReady"), "check"), Way.dots(engine, job.url), "zap")}<ul class="own-steps">` +
        step("done", t("ownAnswers")) +
        (result.tool ? step("done", t("ownCallsTools")) : `<li class="bad">${icon("alert")}<span>${escape(t("ownErr_no_tool"))}</span><span></span></li>`) +
        (result.speed ? step("done", t("ownSpeed"), put("ownTokensSecond", { count: number(result.speed < 10 ? result.speed : Math.round(result.speed)) })) : "") +
        (trial.context ? step("done", t("ownRemembers"), put("ownTokens", { count: number(trial.context) })) : "") + `</ul>` +
        `<label class="own-foot"><span><small>${escape(t(trial.chosen ? "ownChosen" : "ownNotChosen"))}</small>${escape(t("launchAutostart"))}</span>` +
        `<input class="switch" type="checkbox" data-own-input="autostart" ${job.autostart ? "checked" : ""} aria-label="${escape(t("launchAutostart"))}"></label>` +
        `<div class="own-buttons">${button("own-forget", t("ownChooseOther"))}</div></div>`;
    }
    function failed(job, name, engine, error, trial) {
      const broken = ["no_card", "build"].includes(error.key) && job.engine.build !== "cpu";
      const holder = error.holders?.[0];
      let text = words({ key: error.key, detail: error.detail || "" });
      if (error.key === "crowded") text = put("ownErr_crowded", { free: size(error.free), need: size(error.need) });
      if (holder) text += " " + put("ownHolder", { name: holder.name, size: size(holder.memory) });
      const offer = view.data?.offers?.find((item) => item.engine === job.engine.engine);
      const acts = [];
      if (broken || error.next === "build") {
        for (const build of (error.builds || trial?.builds || []).slice(0, 2)) {
          const files = offer?.builds.find((item) => item.build === build);
          acts.push(button("own-build", (build === "cpu" ? t("ownOnProcessor") : put("ownTryBuild", { name: buildName(build) })) + (files ? ` · ${size(files.size)}` : ""), "", acts.length ? "" : "primary", `data-build="${escape(build)}"`));
        }
      } else if (error.key === "old_engine") {
        acts.push(button("own-fresh-engine", t("ownFreshEngine"), "import", "primary"));
      } else if (trial) {
        acts.push(button("own-launch", t("ownStartAgain"), "refresh", "primary"));
      } else if (error.key !== "no_program") {
        acts.push(button("own-resume", t("ownResume"), "refresh", "primary"));
      }
      if (trial?.smaller) acts.push(button("own-smaller", put("ownSmaller", { name: trial.smaller.name, size: size(trial.smaller.size) }), "", "", `data-model="${escape(trial.smaller.model)}" data-build="${escape(trial.smaller.build)}"`));
      if (trial && ["memory", "crowded", "unknown"].includes(error.key) && !trial.cpu && job.model.memory === "card") acts.push(button("own-launch-cpu", t("ownOnProcessor")));
      if (error.key === "crowded") acts.push(button("own-launch-force", t("ownAnyway")));
      acts.push(button(trial ? "own-forget" : "own-aside", t("ownChooseOther")));
      const said = error.line || (trial ? "" : error.detail);
      return `<div class="own-card" data-own>${head(escape(put(job.engine.program ? "ownFailedModel" : "ownFailedEngine", { name })), Way.dots(engine, parent(job.folders.models)))}` +
        `<div class="own-note" role="alert">${icon("alert")}<div><strong>${escape(t("ownFailTitle_" + (broken ? "build" : trial ? (["memory", "crowded"].includes(error.key) ? "memory" : "start") : "load")))}</strong><p>${escape(text)}</p></div></div>` +
        `<div class="own-buttons">${acts.join("")}</div>` +
        (said ? `<details class="own-said"${view.words ? " open" : ""}><summary>${escape(t("ownEngineSaid"))}</summary><pre>${escape(said)}</pre></details>` : "") + `</div>`;
    }
    const card = () => (view.job && !view.aside && (view.job.only !== "engine" || view.job.state !== "ready") ? jobCard() : choosing());

    /* The card drawn anew where it stands; the button in focus keeps it. */
    function paint() {
      const node = document.querySelector("[data-own]");
      if (node) {
        const held = node.contains(document.activeElement) ? document.activeElement.dataset.action : "";
        const box = node.querySelector(".own-said");
        if (box) view.words = box.open;
        node.outerHTML = node.closest("#settings-main") ? settingsCard() : card();
        if (held) document.querySelector(`[data-own] [data-action="${held}"]`)?.focus({ preventScroll: true });
      }
      if (draft) paintDialog();
    }

    /* The window behind "Change" ------------------------------------------------------------- */
    function openDialog(tab) {
      const { choice, data } = view;
      draft = { tab, choice: { ...choice }, versions: {}, busy: "", error: "", models: data.models, query: "", found: null, look: null,
        folders: { ...(view.plan?.folders || data.folders) }, options: { ...data.options, token: null }, own: choice.archive || { url: "", sha256: "" } };
      const node = document.createElement("dialog");
      node.className = "own-dialog";
      node.setAttribute("aria-labelledby", "own-dialog-title");
      node.innerHTML = `<section class="modal setup-modal"></section>`;
      // Esc closes this window alone, not the one it stands over.
      node.addEventListener("keydown", (event) => { if (event.key === "Escape") event.stopPropagation(); });
      node.addEventListener("close", () => { node.remove(); draft = null; });
      document.body.append(node);
      node.showModal();
      paintDialog();
      node.querySelector(".own-tabs .on")?.focus();
    }
    const closeDialog = () => document.querySelector(".own-dialog")?.close();
    function paintDialog() {
      const root = document.querySelector(".own-dialog .modal");
      if (!root) return;
      const active = root.contains(document.activeElement) ? document.activeElement : null;
      const held = active && (active.dataset.ownInput ? `[data-own-input="${active.dataset.ownInput}"]` : active.dataset.action ? `[data-action="${active.dataset.action}"]${active.dataset.key ? `[data-key="${CSS.escape(active.dataset.key)}"]` : ""}` : "");
      const caret = active?.selectionStart ?? null, scrolled = root.querySelector(".setup-body")?.scrollTop || 0, same = root.dataset.tab === draft.tab;
      root.dataset.tab = draft.tab;
      const stayed = Redraw.into(root, `<header class="setup-head"><strong id="own-dialog-title">${escape(t("ownDialogTitle"))}</strong>` +
        `<button class="icon-button small" data-action="own-close" aria-label="${escape(t("close"))}">${icon("close")}</button></header>` +
        `<div class="own-tabs" role="tablist" aria-label="${escape(t("ownDialogTitle"))}">${TABS.map((name) => `<button role="tab" id="own-tab-${name}" aria-controls="own-panel" tabindex="${draft.tab === name ? 0 : -1}" aria-selected="${draft.tab === name}" class="${draft.tab === name ? "on" : ""}" data-action="own-tab" data-key="${name}">${escape(t("ownTab_" + name))}</button>`).join("")}</div>` +
        `<div class="setup-body" role="tabpanel" id="own-panel" aria-labelledby="own-tab-${draft.tab}">${{ engine: engineTab, model: modelTab, where: whereTab, sources: sourcesTab }[draft.tab]()}</div>` +
        `<footer class="setup-foot"><small class="own-warn" role="status">${escape(draft.error)}</small><span class="scheme-spacer"></span>` +
        `<button class="btn" data-action="own-close">${escape(t("cancel"))}</button><button class="btn primary" data-action="own-apply"${draft.busy ? " disabled" : ""}>${escape(t("done"))}</button></footer>`);
      if (same) root.querySelector(".setup-body").scrollTop = scrolled;
      if (draft.show) root.querySelector(draft.show)?.scrollIntoView({ block: "start" });
      draft.show = "";
      if (held && !stayed) {
        const node = root.querySelector(held);
        node?.focus({ preventScroll: true });
        if (caret !== null && node?.setSelectionRange && node.type !== "checkbox") try { node.setSelectionRange(caret, caret); } catch { /* a field without a caret */ }
      }
    }
    const pick = (on, action, key, name, sub, right = "") =>
      // The button lies over the whole row; a link in the row (a licence) stands above it.
      `<div class="own-pick${on ? " on" : ""}"><span class="own-radio"></span><span><strong>${name}</strong><small>${sub}</small></span><b>${escape(right)}</b>` +
      `<button class="own-cover" role="radio" aria-checked="${on}" data-action="${action}" data-key="${escape(key)}" aria-label="${escape(name.replace(/<[^>]*>/g, " ").trim())}"></button></div>`;
    const select = (name, label, options, chosen) => `<label>${escape(t(label))}<select data-own-input="${name}">` +
      options.map(([value, text]) => `<option value="${escape(value)}"${value === chosen ? " selected" : ""}>${escape(text)}</option>`).join("") + `</select></label>`;
    const input = (name, label, value, help = "", more = "") => `<label>${escape(t(label))}<input data-own-input="${name}" value="${escape(value || "")}" autocomplete="off" spellcheck="false" ${more}>` +
      (help ? `<small>${escape(t(help))}</small>` : "") + `</label>`;

    function engineTab() {
      const { data } = view, { choice } = draft;
      const found = data.found.filter((item) => ["llamacpp", "koboldcpp", "ollama"].includes(item.engine));
      let html = "";
      for (const offer of data.offers) {
        const fetched = choice.engine === offer.engine && !choice.program && !choice.archive;
        // One that is here needs no download, but for the engine advised: the one here may be old.
        if (offer.builds.length && (offer.engine === data.engine?.engine || !found.some((one) => one.engine === offer.engine))) {
          html += pick(fetched, "own-engine", offer.engine, escape(engineName(offer.engine)) + (offer.engine === data.engine?.engine ? tag(t("ownAdvised"), "check") : ""),
            escape(`${t("ownAbout_" + offer.engine)} ${offer.license}`), size(offer.builds[0].size));
        }
        for (const item of found.filter((one) => one.engine === offer.engine)) {
          html += pick(choice.program === item.program, "own-program", item.program, escape(engineName(item.engine)) + tag(t("ownHere"), "check"), escape(item.program));
        }
      }
      const own = choice.program && !found.some((item) => item.program === choice.program);
      html += pick(!!own, "own-program-file", "file", escape(t("ownProgramFile")), escape(own ? choice.program : t("ownProgramFileHelp"))) +
        pick(!!choice.archive, "own-archive", "archive", escape(t("ownArchive")), escape(t("ownArchiveHelp")));
      const offer = data.offers.find((item) => item.engine === choice.engine);
      let more = "";
      if (choice.archive) {
        more = `<div class="own-fields">${input("archive_url", "ownArchiveUrl", draft.own.url, "", 'placeholder="https://"')}${input("archive_sha", "ownArchiveSum", draft.own.sha256, "ownArchiveSumHelp")}</div>`;
      } else if (!choice.program && offer) {
        const listed = draft.versions[choice.engine];
        const versions = [[offer.version, put("ownVersionTried", { version: numbered(offer) })], ...(listed || []).filter((item) => item.version !== offer.version)
          .map((item) => [item.version, numbered(item) + (item.stable && item.label !== item.version ? ` · ${t("ownStable")}` : "") + (item.published ? ` · ${item.published}` : "")])];
        const builds = (listed || []).find((item) => item.version === choice.version)?.builds || offer.builds;
        more = `<div class="own-fields">${select("version", "ownVersion", versions, choice.version || offer.version)}` +
          select("build", "ownBuildLabel", builds.map((item) => [item.build, `${buildName(item.build)} · ${size(item.size)}`]), choice.build) + `</div>` +
          (listed ? "" : `<p class="setup-hint"><button class="setup-link" data-action="own-versions"${draft.busy ? " disabled" : ""}>${escape(t("ownMoreVersions"))}</button></p>`);
      }
      const sites = `<p class="setup-hint">${escape(t("ownOtherEngines"))} ${Object.entries(data.sites).map(([engine, url]) => link(url, engineName(engine))).join(" · ")}</p>`;
      return `<div class="own-list" role="radiogroup" aria-label="${escape(t("ownEngine"))}">${html}</div>${more}${sites}`;
    }

    function modelTab() {
      const { choice, look } = draft;
      const facts = (item) => [fitText(item), item.vision && t("ownSees"), put("ownBuildOf", { name: item.build.name })].filter(Boolean).map(escape).join(" · ") + ` · ${link(item.model.license_url, item.model.license)}`;
      // The three offered, and one of the user's own choosing: found on the site or here.
      let html = draft.models.map((item) => pick(!choice.repo && !choice.file && choice.model === item.model.id, "own-model", item.model.id,
        escape(item.model.name) + tag(t("ownRole_" + item.role), item.role === "best" ? "check" : "", item.role !== "best"), facts(item), size(item.size))).join("");
      const files = choice.engine === "ollama" ? [] : view.data.files.filter((item) => item.first || item.value === choice.file);
      html += files.map((item) => pick(choice.file === item.value, "own-file", item.value, escape(item.name) + tag(t("ownOnDisk"), "check"), escape(item.value), size(item.size))).join("");
      if (choice.file && !files.some((item) => item.value === choice.file)) html += pick(true, "own-file", choice.file, escape(base(choice.file)) + tag(t("ownOnDisk"), "check"), escape(choice.file));
      if (look && choice.repo) {
        html = pick(true, "own-look", look.repo, escape(look.repo), [look.tools !== false ? "" : t("ownNoTools"), look.gated ? t("ownGated") : ""].filter(Boolean).map((text) => `<span class="own-warn">${escape(text)}</span>`).concat(look.license ? link(look.license_url, look.license) : []).join(" · ")) + repoFields(look) + html;
      }
      const offer = !choice.repo && !choice.file && draft.models.find((item) => item.model.id === choice.model);
      const builds = offer && offer.model.builds.length > 1 ? `<div class="own-fields">${select("model_build", "ownBuildModel", offer.model.builds.map((item) =>
        [item.name, `${item.name} · ${size(item.files.reduce((sum, file) => sum + file.size, 0))}`]), choice.model_build)}</div>` : "";
      const results = draft.found ? `<div class="own-list own-found">${draft.found.map((item) => `<div class="own-pick"><span>${icon("search")}</span>` +
        `<span><strong>${escape(item.repo)}</strong><small>${[item.license, item.architecture, put("ownDownloads", { count: number(item.downloads) })].filter(Boolean).map(escape).join(" · ")}` +
        `${item.tools !== false ? "" : ` · <span class="own-warn">${escape(t("ownNoTools"))}</span>`}</small></span><b></b><button class="own-cover" data-action="own-look" data-key="${escape(item.repo)}" aria-label="${escape(item.repo)}"></button></div>`).join("") || `<p class="setup-empty">${escape(t("ownNothingFound"))}</p>`}</div>` : "";
      return `<div class="own-list" role="radiogroup" aria-label="${escape(t("ownModelLabel"))}">${html || `<p class="setup-empty">${escape(t("ownTooWeak"))}</p>`}</div>${builds}` +
        `<div class="own-search"><input data-own-input="query" value="${escape(draft.query)}" placeholder="${escape(t("ownSearchHolder"))}" aria-label="${escape(t("ownSearchHolder"))}" spellcheck="false">` +
        `<button class="btn" data-action="own-search"${draft.busy ? " disabled" : ""}>${draft.busy === "search" ? spinner : icon("search")}${escape(t("ownSearch"))}</button>` +
        (choice.engine === "ollama" ? "" : button("own-model-file", t("ownModelFile"), "folder")) + `</div>` +
        (draft.busy === "look" ? `<p class="setup-searching">${spinner}${escape(t("ownLookingInside"))}</p>` : "") + results;
    }
    /* A repository's builds, and the table of word pairs a build may need beside it. */
    function repoFields(look) {
      const build = look.builds.find((item) => item.name === look.build);
      const verdict = (item) => t(item.fits === "fast" ? "ownFitShort_fast" : item.fits === "partly" ? "ownFitShort_partly" : "ownFitShort_no");
      return `<div class="own-fields">${select("repo_build", "ownBuildModel", look.builds.map((item) => [item.name, `${item.name} · ${size(item.size)} · ${verdict(item)}`]), look.build)}` +
        (build?.table ? select("repo_table", "ownTable", look.tables.map((item) => [item.path, `${item.name} · ${size(item.size)}`]), build.table) : "") + `</div>` +
        (build?.table ? `<p class="setup-hint">${escape(t("ownTableHelp"))}</p>` : "");
    }

    function whereTab() {
      const { folders } = draft;
      const places = view.data.places.map((place) => pick(folders.models.startsWith(place.folder) && folders.engines.startsWith(place.folder), "own-place", place.folder,
        escape(place.folder), escape(put("ownFree", { size: size(place.free) })))).join("");
      const field = (kind) => `<label>${escape(t("ownFolder_" + kind))}<span class="own-pair"><input data-own-input="folder_${kind}" value="${escape(folders[kind])}" spellcheck="false" autocomplete="off">` +
        `<button class="btn" data-action="own-folder" data-key="${kind}" aria-label="${escape(`${t("browse")}: ${t("ownFolder_" + kind)}`)}">${escape(t("browse"))}</button></span></label>`;
      return `<div class="own-list" role="radiogroup" aria-label="${escape(t("ownWhere"))}">${places}</div><div class="own-fields wide">${field("models")}${field("engines")}</div>` +
        `<p class="setup-hint">${escape(t("ownWhereHelp"))}</p>`;
    }
    function sourcesTab() {
      const { options } = draft;
      return `<p class="setup-lead">${escape(t("ownSourcesLead"))}</p><div class="own-fields wide">` +
        input("mirror", "ownMirror", options.mirror, "ownMirrorHelp", 'placeholder="https://huggingface.co"') + input("table", "ownTableOf", options.table, "ownTableOfHelp", 'placeholder="https://"') +
        `<label>${escape(t("ownToken"))}<span class="own-pair"><input data-own-input="token" type="password" autocomplete="off" value="${escape(options.token || "")}" placeholder="${escape(view.data.options.token ? t("ownTokenSaved") : "hf_…")}">` +
        (view.data.options.token ? button("own-token-clear", t("promptDelete"), "trash") : "") + `</span><small>${escape(t("ownTokenHelp"))}</small></label></div>`;
    }

    /* What the window holds into the card's choice: folders and sources are kept, then the plan is made. */
    async function apply() {
      const { choice, folders, options, look } = draft;
      if (choice.archive) choice.archive = { ...draft.own };
      const sent = {};
      if (folders.engines !== view.data.folders.engines) sent.engines_dir = folders.engines;
      if (folders.models !== view.data.folders.models) sent.models_dir = folders.models;
      for (const name of ["mirror", "table"]) if (options[name] !== view.data.options[name]) sent[name] = options[name];
      if (options.token !== null) sent.token = options.token;
      draft.busy = "apply";
      draft.error = "";
      paintDialog();
      try {
        if (Object.keys(sent).length) {
          view.data.options = await call("options", sent);
          view.data.folders = { ...folders };
          if ("table" in sent) {
            view.data.models = (await call("table", { engine: choice.engine })).models;
            if (!choice.repo && !choice.file && view.data.models.length && !offered(choice)) Object.assign(choice, { model: view.data.models[0].model.id, model_build: view.data.models[0].build.name });
          }
        }
        if (choice.repo) choice.model_build = look.build;
        const made = await call("plan", { choice });
        Object.assign(view, { choice, plan: made, trouble: null });
        view.data.models = draft?.models && !("table" in sent) ? draft.models : view.data.models;
        closeDialog();
      } catch (error) {
        if (!draft) return;
        draft.busy = "";
        draft.error = error.message;
      }
      paint();
    }
    /* Another engine: what it runs differs (Ollama has a library of its own). */
    async function engineChanged(change) {
      const before = draft.choice.engine;
      for (const name of ["program", "build", "version", "archive"]) delete draft.choice[name];
      Object.assign(draft.choice, change);
      if ((before === "ollama") !== (draft.choice.engine === "ollama")) {
        for (const name of ["file", "vision_file", "repo"]) delete draft.choice[name];
        draft.models = (await call("picks", { engine: draft.choice.engine })).models;
        if (draft.models.length) chooseModel(draft.models[0]);
      }
    }
    function chooseModel(item) {
      for (const name of ["file", "vision_file", "repo"]) delete draft.choice[name];
      Object.assign(draft.choice, { model: item.model.id, model_build: item.build.name });
    }
    /* One slow question at a time, its trouble said in the window. */
    async function asking(name, work) {
      const mine = draft;
      Object.assign(mine, { busy: name, error: "" });
      paintDialog();
      try {
        await work(mine);
      } catch (error) {
        mine.error = error.message;
      }
      mine.busy = "";
      if (draft === mine) paintDialog();
    }
    const look = (repo, build = "", table = "") => asking("look", async (mine) => {
      const answer = await call("look", { repo, build, table });
      for (const name of ["file", "vision_file", "model"]) delete mine.choice[name];
      Object.assign(mine.choice, { repo: answer.repo, model_build: answer.build });
      mine.look = answer;
      mine.found = null;
      mine.show = ".own-list";
    });
    /* The address of a page on Hugging Face, or organisation/name, goes straight there. */
    const repoIn = (text) => (/^(?:https?:\/\/(?:www\.)?(?:huggingface\.co|hf\.co)\/)?([\w.-]+\/[\w.-]+?)(?:\/(?:tree|blob|resolve)\/.*|[/?#].*)?$/.exec(text.trim()) || [])[1];
    const search = () => (repoIn(draft.query) ? look(repoIn(draft.query)) : draft.query.trim().length > 1
      ? asking("search", async (mine) => { mine.found = (await call("search", { query: mine.query })).models; mine.show = ".own-search"; }) : null);

    /* What was downloaded: Settings -> Model servers ---------------------------------------------- */
    async function loadShelf() {
      shelf.loading = true;
      try { shelf.data = await call("shelf"); } catch (error) { toast(error.message, true); }
      shelf.loading = false;
      if (state.settingsDraft && state.settingsTab === "servers") renderSettings();
    }
    function shelfPage() {
      if (!shelf.data) {
        if (!shelf.loading) loadShelf();
        return "";
      }
      const { engines, models, folders } = shelf.data;
      if (!engines.length && !models.length) return "";
      const line = (main, sub, acts) => `<div class="own-row"><span><strong>${main}</strong><small>${escape(sub)}</small></span><span class="own-acts">${acts}</span></div>`;
      const bin = (action, key, name, servers, ollama = "") => `<button class="icon-button small" data-action="${action}" data-key="${escape(key)}" data-name="${escape(name)}" data-servers="${escape((servers || []).join(", "))}" data-ollama="${escape(ollama)}" title="${escape(t("promptDelete"))}" aria-label="${escape(t("promptDelete") + ": " + name)}">${icon("trash")}</button>`;
      const running = tag(t("ownRunning"), "check");
      const sum = (rows) => rows.reduce((total, item) => total + item.size, 0);
      const engineRows = engines.map((item) => {
        const name = `${engineName(item.engine)} ${numbered(item)}`.trim(), news = shelf.news[item.engine];
        const newest = engines.find((one) => one.engine === item.engine) === item;
        const acts = newest
          ? (news === undefined ? button("own-news", t("ownCheckNew"), "refresh", "", `data-key="${escape(item.engine)}"`)
            : news === "busy" ? spinner
              : news && news.version !== item.version ? `<small>${escape(put("ownNewer", { version: numbered(news) }))}</small>${button("own-update", t("ownUpdate"), "import", "", `data-key="${escape(item.engine)}"`)}` : `<small>${escape(t("ownNewest"))}</small>`)
          : button("own-use", t("ownGoBack"), "", "", `data-key="${escape(item.folder)}"`);
        return line(escape(name) + (item.used ? running : ""), `${buildName(item.build)} · ${size(item.size)}`, acts + (item.used ? "" : bin("own-remove-engine", item.folder, name, item.servers)));
      }).join("");
      const modelRows = models.map((item) => line(escape(item.label) + (item.used ? running : ""), Way.dots(item.vision && t("ownSees"), size(item.size), item.where),
        shelf.going === item.value + (item.ollama || "") ? spinner :
        // Ollama's models lie in files without names, and start by their own server in the list above.
        (item.used || item.ollama ? "" : button("own-run", t("launchStart"), "zap", "", `data-key="${escape(item.value)}" data-vision="${escape(item.vision || "")}" data-table="${escape(item.table || "")}"`)) +
        (item.ollama ? "" : `<button class="icon-button small" data-action="own-show" data-key="${escape(item.value)}" title="${escape(t("ownShowInFolder"))}" aria-label="${escape(t("ownShowInFolder") + ": " + item.label)}">${icon("folder")}</button>`) +
        (item.used ? "" : bin("own-remove-model", item.value, item.label, item.servers, item.ollama)))).join("");
      const folderRow = (kind, rows) => line(escape(folders[kind]), `${t("ownFolder_" + kind)} · ${size(sum(rows))}`,
        shelf.moving === kind ? spinner : shelf.moving || !rows.length ? "" : button("own-move", t("ownMove"), "", "", `data-key="${kind}"`));
      return `<section class="own-shelf"><div class="prompt-section-head"><h4>${escape(t("ownShelf"))}</h4><small>${escape(size(sum(engines) + sum(models)))}</small></div>` +
        (engineRows ? `<div class="own-card">${engineRows}</div>` : "") + (modelRows ? `<div class="own-card">${modelRows}</div>` : "") +
        `<div class="own-card">${folderRow("models", models)}${folderRow("engines", engines)}</div></section>`;
    }
    /* In Settings the card opens by a press: the page is mostly for the servers that are there. */
    function settingsCard() {
      if (view.job || view.shown) {
        load();
        return card();
      }
      return `<div class="own-card" data-own>${`<div class="own-head"><span class="setup-badge">${icon("cpu")}</span><span><strong>${escape(t("ownTitle"))}</strong><small>${escape(t("ownLead"))}</small></span>${button("own-show-card", t("ownChoose"), "zap", "primary")}</div>`}</div>`;
    }

    /* Acting --------------------------------------------------------------------------------------- */
    const ACTS = {
      "own-link": (data) => rpc("open_url", { url: data.url }),
      "own-reload": () => load(true),
      "own-show-card": () => { view.shown = true; load(); paint(); },
      "own-change": (data) => openDialog(data.tab),
      "own-start": () => start(),
      "own-pause": async () => { view.job = await call("pause"); },
      "own-resume": async () => { view.job = await call("resume"); },
      // What is downloaded of it is deleted: said first when it is much.
      "own-cancel": async () => {
        if (view.job.done > 2 ** 28 && !await ask({ title: put("ownCancelAsk", { size: size(view.job.done) }), yes: t("promptDelete") })) return;
        view.job = await call("cancel");
        await load(true);
      },
      // The stopped download waits; it goes only when another one is started.
      "own-aside": async () => { view.aside = true; await load(true); },
      "own-forget": async () => { view.job = await call("forget"); await load(true); },
      "own-launch": async () => { view.job = await call("launch"); },
      "own-launch-cpu": async () => { view.job = await call("launch", { cpu: true }); },
      "own-launch-force": async () => { view.job = await call("launch", { force: true }); },
      // The job's own choice with one thing changed.
      "own-build": (data) => { const { program: _program, version: _version, ...rest } = view.job.choice; return start({ ...rest, build: data.build }); },
      "own-fresh-engine": () => { const { program: _program, version: _version, ...rest } = view.job.choice; const { engine } = view.data; return start({ ...rest, engine: engine.engine, build: engine.builds[0].build }); },
      "own-smaller": (data) => { const { file: _file, vision_file: _vision, repo: _repo, ...rest } = view.job.choice; return start({ ...rest, model: data.model, model_build: data.build }); },
      // The window.
      "own-close": () => closeDialog(),
      "own-apply": () => apply(),
      "own-tab": (data) => { Object.assign(draft, { tab: data.key, error: "" }); },
      "own-engine": (data) => engineChanged({ engine: data.key, build: view.data.offers.find((item) => item.engine === data.key).builds[0].build }),
      "own-program": (data) => engineChanged({ engine: view.data.found.find((item) => item.program === data.key).engine, program: data.key }),
      "own-program-file": async () => {
        const path = await rpc("own_model_file", { kind: "program", title: t("ownProgramFile") });
        if (path && draft) await engineChanged({ engine: /kobold/i.test(base(path)) ? "koboldcpp" : /ollama/i.test(base(path)) ? "ollama" : "llamacpp", program: path });
      },
      "own-archive": () => engineChanged({ engine: "llamacpp", archive: { ...draft.own } }),
      "own-versions": () => asking("versions", async (mine) => { mine.versions[mine.choice.engine] = (await call("versions", { engine: mine.choice.engine })).versions; }),
      "own-model": (data) => chooseModel(draft.models.find((item) => item.model.id === data.key)),
      "own-file": (data) => pickFile(data.key),
      "own-model-file": async () => { const path = await rpc("own_model_file", { kind: "model", title: t("ownModelFile") }); if (path && draft) await pickFile(path); },
      "own-look": (data) => look(data.key),
      "own-search": () => search(),
      "own-place": (data) => { const slash = data.key.includes("\\") ? "\\" : "/"; draft.folders = { engines: `${data.key}${slash}engines`, models: `${data.key}${slash}models` }; },
      "own-folder": async (data) => { const path = await rpc("own_model_file", { kind: "folder", title: t("ownFolder_" + data.key), folder: draft.folders[data.key] }); if (path && draft) draft.folders[data.key] = path; },
      "own-token-clear": async () => { view.data.options = await call("options", { token: "" }); draft.options.token = null; },
      // What was downloaded.
      "own-news": async (data) => {
        shelf.news[data.key] = "busy";
        renderSettings();
        try { shelf.news[data.key] = (await call("versions", { engine: data.key })).versions[0] || null; } catch (error) { delete shelf.news[data.key]; throw error; }
      },
      "own-update": async (data) => {
        const news = shelf.news[data.key], now = shelf.data.engines.find((item) => item.engine === data.key);
        const build = news.builds.find((item) => item.build === now.build) || news.builds[0];
        if (!await ask({ title: put("ownUpdateAsk", { name: `${engineName(data.key)} ${numbered(news)}`, size: size(build.size) }), yes: t("ownUpdate") })) return;
        const made = await call("plan", { choice: { only: "engine", engine: data.key, version: news.version, build: build.build } });
        view.job = await call("start", { plan: made.id });
      },
      "own-use": async (data) => { shelf.data = await call("use_engine", { folder: data.key }); toast(t("ownSwitched")); },
      "own-remove-engine": async (data) => { if (await askDelete(data)) shelf.data = await call("remove_engine", { folder: data.key }); },
      "own-remove-model": async (data) => {
        if (!await askDelete(data)) return;
        shelf.going = data.key + data.ollama; // Ollama takes seconds to delete one of its models
        renderSettings();
        try { shelf.data = await call("remove_model", { path: data.key, ollama: data.ollama }); } finally { shelf.going = ""; }
      },
      "own-show": (data) => call("show", { path: data.key }),
      "own-move": async (data) => {
        const path = await rpc("own_model_file", { kind: "folder", title: t("ownMove"), folder: shelf.data.folders[data.key] });
        const whole = shelf.data[data.key].reduce((sum, item) => sum + item.size, 0);
        if (!path || !await ask({ title: put("ownMoveAsk", { folder: path, size: size(whole) }), text: t("ownMoveHelp"), yes: t("ownMove"), danger: false })) return;
        shelf.moving = data.key; // to another disk it takes minutes
        renderSettings();
        try { shelf.data = await call("move", { kind: data.key, folder: path }); } finally { shelf.moving = ""; }
        if (view.data) view.data.folders = { ...shelf.data.folders };
      },
      "own-run": async (data) => {
        if (!view.data) await load();
        const choice = first() || {};
        for (const name of ["model", "model_build"]) delete choice[name];
        await start({ ...choice, file: data.key, vision_file: data.vision, table_file: data.table });
        view.shown = true;
      },
    };
    const askDelete = (data) => ask({ title: put("ownDeleteAsk", { name: data.name }), text: data.servers ? put("ownDeleteServers", { names: data.servers }) : "", yes: t("promptDelete") });
    async function pickFile(path) {
      for (const name of ["repo", "model", "model_build"]) delete draft.choice[name];
      const known = view.data.files.find((item) => item.value === path);
      const beside = known ? known.vision : (await rpc("server_vision", { model: path }))?.path;
      Object.assign(draft.choice, { file: path, vision_file: beside || "" });
    }
    const SHELF = new Set(["own-news", "own-update", "own-use", "own-remove-engine", "own-remove-model", "own-move", "own-run", "own-show-card"]);
    async function handle(action, data) {
      const act = ACTS[action];
      if (!act) return false;
      const values = { ...data };
      try {
        await act(values);
      } catch (error) {
        if (draft) draft.error = error.message;
        else toast(error.message, true);
      }
      if (SHELF.has(action) && state.settingsDraft && state.settingsTab === "servers") renderSettings();
      paint();
      host.changed?.();
      return true;
    }
    function onInput(target, kind = "input") {
      const name = target.dataset.ownInput;
      if (!name) return false;
      if (name === "autostart") {
        if (kind === "change") call("autostart", { value: target.checked }).then((job) => { view.job = job; }).catch((error) => toast(error.message, true));
        return true;
      }
      if (!draft) return true;
      const value = target.value;
      if (name === "query") draft.query = value;
      else if (name === "archive_url") draft.own.url = value;
      else if (name === "archive_sha") draft.own.sha256 = value;
      else if (name.startsWith("folder_")) draft.folders[name.slice(7)] = value;
      else if (name in draft.options) draft.options[name] = value;
      else if (kind === "change") {
        if (name === "model_build") draft.choice.model_build = value;
        else if (name === "build") draft.choice.build = value;
        else if (name === "version") {
          const builds = (draft.versions[draft.choice.engine] || []).find((item) => item.version === value)?.builds;
          Object.assign(draft.choice, { version: value }, builds && !builds.some((item) => item.build === draft.choice.build) ? { build: builds[0].build } : {});
        } else if (name === "repo_build") look(draft.look.repo, value);
        else if (name === "repo_table") look(draft.look.repo, draft.look.build, value);
        paintDialog();
      }
      return true;
    }
    document.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && event.target.dataset?.ownInput === "query") {
        event.preventDefault();
        if (!draft.busy) search();
      }
    });
    /* The job moved on. Told also when its card is not on the screen: it ended while the user worked. */
    function update(job) {
      const before = view.job;
      view.job = job;
      const ended = (row) => row && (row.trial?.state === "done" || row.trial?.state === "failed" || row.state === "failed");
      if (ended(job) && !ended(before) && !document.querySelector("[data-own]")) {
        const fine = job.trial?.state === "done";
        toast(put(fine ? "ownWorks" : "ownFailedModel", { name: job.model.name || engineName(job.engine.engine) }), !fine);
      }
      if (job && job.state === "ready" && before?.state !== "ready") loadShelf();
      paint();
      host.changed?.();
    }
    return { card, settingsCard, shelf: shelfPage, load, handle, input: onInput, update,
      /* The server a finished job left running, for the setup's last step. */
      result: () => (view.job?.trial?.state === "done" ? { url: view.job.url, model: view.job.trial.result.model, name: view.job.model.name,
        provider: { llamacpp: "llamacpp", ollama: "ollama" }[view.job.engine.engine] || "auto" } : null),
      busy: () => !!view.job && !view.job.trial?.result && view.job.state !== "failed",
      reset: () => { shelf.data = null; shelf.news = {}; view.shown = false; } };
  } };
})();
