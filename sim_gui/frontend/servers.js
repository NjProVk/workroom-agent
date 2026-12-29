/* Settings -> Model servers: profiles that start a model server on this computer. A profile is a
   command, where it runs, and the address the server answers at; the app starts it, shows whether it
   answers, keeps what it prints and stops it.

   For the engines known here a preset and a few fields write the whole profile: the user picks a
   preset, the program, the model and the context, and starts it. What a preset sets is kept in
   PRESETS, what an engine's flags are in build(); the command they make is shown as it will run.
   A switch gives the command to the user instead, for another version or another engine.
   Profiles are kept at once by requests of their own, not with the Settings window's Save. */
window.ModelServers = (function modelServers() {
  "use strict";
  /* engine -> its name, the port it answers at by default, its program's usual name, the fields its
     command is written from (none: the command is written by hand) and what its model field holds:
     a file to browse for, or a name the server knows. */
  const ENGINES = {
    llamacpp: { name: "llama.cpp", port: 8080, program: "llama-server", model: "file",
      fields: ["program", "model", "vision", "context", "port", "gpu", "slots", "extra"] },
    strata: { name: "Strata", port: 8080, program: "strata", model: "file",
      fields: ["program", "model", "family", "images", "context", "port", "slots", "extra"] },
    ollama: { name: "Ollama", port: 11434, program: "ollama", model: "name", fields: ["program", "model", "context", "port", "slots"] },
    lmstudio: { name: "LM Studio", port: 1234, program: "lms", model: "name", fields: ["program", "model", "context", "port", "gpu"] },
    koboldcpp: { name: "KoboldCpp", port: 5001, program: "koboldcpp", model: "file",
      fields: ["program", "model", "vision", "context", "port", "gpu", "extra"] },
    vllm: { name: "vLLM", port: 8000, program: "vllm", model: "name", fields: ["program", "model", "context", "port", "extra"] },
    custom: { name: "", port: 8080, program: "", model: "", fields: [] },
  };
  /* A ready setting for an engine: the fields it fills, and the environment it adds. "agent" is one
     chat with the whole context (llama.cpp places the layers itself, and only when it is told no number); "parallel" is four slots, for
     several chats and subagents at once; "lowvram" lets the server place the layers itself and
     halves the cache's memory; "cpu" keeps the graphics card out of it. */
  const PRESETS = {
    llamacpp: {
      agent: { gpu: "", slots: "1", extra: "--jinja" },
      parallel: { gpu: "", slots: "4", extra: "--jinja" },
      lowvram: { gpu: "", slots: "1", extra: "--jinja -ctk q8_0 -ctv q8_0" },
      cpu: { gpu: "0", slots: "1", extra: "--jinja" },
    },
    strata: {
      agent: { slots: "1", images: "", extra: "" },
      parallel: { slots: "4", images: "", extra: "" },
      lowvram: { slots: "1", images: "cpu", extra: "--kv q4_0" },
    },
    ollama: {
      agent: { slots: "1" },
      parallel: { slots: "4" },
      lowvram: { slots: "1", env: ["OLLAMA_FLASH_ATTENTION=1", "OLLAMA_KV_CACHE_TYPE=q8_0"] },
    },
    lmstudio: { agent: { gpu: "max" }, cpu: { gpu: "off" } },
    koboldcpp: {
      agent: { gpu: "-1", extra: "--jinja --jinjatools --skiplauncher" },
      lowvram: { gpu: "-1", extra: "--jinja --jinjatools --skiplauncher --quantkv 1" },
      cpu: { gpu: "0", extra: "--jinja --jinjatools --skiplauncher" },
    },
    vllm: { agent: { extra: "--enable-auto-tool-choice --tool-call-parser hermes" } },
  };
  /* The environment's names the builder writes itself: one it no longer writes is taken out. */
  const OWNED = ["OLLAMA_HOST", "OLLAMA_CONTEXT_LENGTH", "OLLAMA_NUM_PARALLEL", "OLLAMA_FLASH_ATTENTION", "OLLAMA_KV_CACHE_TYPE"];
  const CONTEXTS = [8192, 16384, 32768, 65536, 131072];
  const LABELS = { port: "launchPort", context: "launchContext", gpu: "launchGpu", slots: "launchSlots", extra: "launchExtra" };
  const HOLDERS = { llamacpp: { gpu: "auto", slots: "auto" }, lmstudio: { gpu: "max" }, koboldcpp: { gpu: "-1" }, strata: { slots: "auto" }, ollama: { slots: "1" } };
  // Quoted also for cmd.exe's own characters, which a launcher (.cmd) would read once more.
  const quote = (value) => (/[\s"&|<>^()%]/.test(value) ? `"${value.replace(/"/g, '\\"')}"` : value);

  /* The command, the environment, the commands that stop it and that run once it answers, and the
     address of an engine, from the fields. */
  function build(engine, fields) {
    const kind = ENGINES[engine] || ENGINES.custom;
    const field = (name) => String((fields || {})[name] || "").trim();
    const program = quote(field("program") || kind.program), port = field("port") || String(kind.port);
    const model = field("model") ? quote(field("model")) : "";
    const extra = field("extra") ? " " + field("extra") : "";
    const slots = Number(field("slots")) || 0, context = Number(field("context")) || 0;
    const preset = (PRESETS[engine] || {})[field("preset")] || {};
    let command = "", env = [], stop = "", ready = "";
    if (engine === "llamacpp") {
      // Each slot gets the context divided by their number, so the server is given the whole of it.
      command = program + (model ? ` -m ${model}` : "") + (field("vision") ? ` --mmproj ${quote(field("vision"))}` : "") +
        ` --host 127.0.0.1 --port ${port}` + (context ? ` -c ${context * Math.max(1, slots)}` : "") +
        (field("gpu") ? ` -ngl ${field("gpu")}` : "") + (slots ? ` -np ${slots}` : "") + extra;
    } else if (engine === "strata") {
      // Its launcher starts the server in the background and returns; the same program stops it. A model
      // is named by Strata's family and build when it does not know the files by themselves.
      command = `${program} launch` + (model ? ` --model-path ${model}` : "") +
        (field("family") && field("build") ? ` --family ${quote(field("family"))} --model ${quote(field("build"))}` : "") +
        (context ? ` --context ${context}` : "") + ` --port ${port}` +
        (slots ? ` --parallel ${slots}` : "") + (field("images") ? ` --vision ${field("images")}` : "") + extra + " --yes --no-tui";
      stop = `${program} launch --stop`;
    } else if (engine === "ollama") {
      command = `${program} serve`;
      env = [`OLLAMA_HOST=127.0.0.1:${port}`, context && `OLLAMA_CONTEXT_LENGTH=${context}`, slots > 1 && `OLLAMA_NUM_PARALLEL=${slots}`,
        ...(preset.env || [])].filter(Boolean);
      if (model) ready = `${program} run ${model} ""`; // loads the model without a question to it
    } else if (engine === "lmstudio") {
      command = `${program} server start --port ${port}`;
      stop = `${program} server stop`;
      if (model) ready = `${program} load ${model}` + (context ? ` --context-length ${context}` : "") + (field("gpu") ? ` --gpu ${field("gpu")}` : "");
    } else if (engine === "koboldcpp") {
      // Told no address, it answers the whole network. A --host of the user's own among the extra flags comes later and wins.
      command = program + (model ? ` --model ${model}` : "") + (field("vision") ? ` --mmproj ${quote(field("vision"))}` : "") + ` --host 127.0.0.1 --port ${port}` +
        (context ? ` --contextsize ${context}` : "") + (field("gpu") ? ` --gpulayers ${field("gpu")}` : "") + extra;
    } else if (engine === "vllm") {
      command = `${program} serve` + (model ? ` ${model}` : "") + ` --host 127.0.0.1 --port ${port}` +
        (context ? ` --max-model-len ${context}` : "") + extra;
    }
    return { command, env: env.join("\n"), stop_command: stop, ready_command: ready, url: `http://127.0.0.1:${port}/v1` };
  }

  /* The user's own environment lines with the builder's over them. */
  function mergeEnv(own, built) {
    const written = new Set(String(built || "").split("\n").filter(Boolean).map((line) => line.split("=")[0]));
    const kept = String(own || "").split("\n").map((line) => line.trim()).filter(Boolean)
      .filter((line) => !written.has(line.split("=")[0]) && !OWNED.includes(line.split("=")[0]));
    return [...kept, ...String(built || "").split("\n").filter(Boolean)].join("\n");
  }

  return { ENGINES, PRESETS, build, mergeEnv, create(host) {
    const { state, rpc, t, escape, icon, toast, renderSettings, openSettings, applySettings, ask, own } = host;
    const $ = (selector) => document.querySelector(selector);
    const view = { servers: [], gpu: [], loaded: false };
    let editing = null; // the profile in the editor: a copy, kept with Done
    let touched = false; // something in it was changed by the user
    let shown = null; // { id, text }: a server's output under its card
    let taken = ""; // the server the chats were given while it was starting: what became of it is told wherever the user is by then
    let looked = ""; // the model beside which no vision file was found
    const output = async (id) => { shown = { id, text: (await rpc("server_log", { id })).text }; };
    const open = () => state.settingsDraft && state.settingsTab === "servers";
    const redraw = () => { if (open()) renderSettings(true); };
    const kindOf = (row) => ENGINES[row.engine] || ENGINES.custom;
    /* What this computer has for the engine in the editor (model_catalog.py): its program, found where
       the profile says, on PATH or where its installer puts it, and its models. Strata names a model
       by its family and build; "strata" holds what it last said about the one chosen. */
    const found = { key: "", loading: false, data: null, picked: "", strata: null };
    const catalogKey = (row) => `${row.engine}|${row.fields.program || ""}`;
    const byHand = (row) => row.manual || !kindOf(row).fields.length;
    const base = (path) => String(path || "").split(/[\\/]/).pop();

    async function load() {
      try {
        Object.assign(view, await rpc("servers_state", {}), { loaded: true });
      } catch (error) {
        toast(error.message, true);
      }
      redraw();
    }
    /* A server answered, ended or was stopped. */
    function update(payload) {
      if (!payload || !Array.isArray(payload.servers)) return;
      view.servers = payload.servers;
      if (payload.gpu) view.gpu = payload.gpu;
      redraw();
      const row = view.servers.find((one) => one.id === taken);
      if (row?.state === "starting") return;
      taken = "";
      if (row?.state === "ready") toast(t("launchUsed"), false, "server-taken");
      else if (row && row.state !== "stopped") toast(t("launchUsedFailed").replace("{name}", () => row.name), true, "server-taken", [{ words: t("launchLog"), run: async () => {
        await openSettings("servers");
        await output(row.id);
        redraw();
      } }]);
    }
    /* From the card in a chat: what a server writes, and a new entry for one that is started by hand so far. */
    async function showLog(id) {
      await openSettings("servers");
      await output(id);
      redraw();
      $("[data-server-log]")?.scrollIntoView({ block: "nearest" });
    }
    async function writeDown(url) {
      await openSettings("servers");
      const port = /:(\d+)/.exec(String(url).replace(/^https?:/, ""))?.[1] || "";
      const engine = Object.keys(ENGINES).find((name) => String(ENGINES[name].port) === port && name !== "strata") || "llamacpp";
      editing = fresh(engine);
      if (port) editing.fields.port = port;
      rebuild();
      if (byHand(editing)) editing.url = url;
      touched = true;
      renderSettings();
      $("#server-name")?.focus();
    }
    const stateOf = (id) => view.servers.find((row) => row.id === id)?.state;
    /* "Use for chats" of a server that does not run: it is started with them, at the user's word. False: left as it is. */
    async function wake(id) {
      const now = stateOf(id), broken = { failed: "launchUseFailed", exited: "launchUseExited" }[now];
      if (now === "ready" || now === "starting" || await rpc("server_there", { id })) return true;
      const answer = await ask({ title: t(broken || "launchUseStopped"), yes: t("launchStart"), danger: false, first: true, other: broken ? t("launchLog") : "" });
      if (answer === "other") await output(id);
      if (answer !== true) return false;
      await act("server_start", { id });
      return true;
    }

    /* What a card says under the name: the address, the model and its context, whether it sees pictures. */
    function about(row) {
      const fields = row.fields || {};
      const size = Number(fields.context) ? Math.round(Number(fields.context) / 1024) + "K" : "";
      const sees = fields.vision || ["on", "gpu", "cpu"].includes(fields.images);
      return Way.dots(row.url, !row.manual && base(fields.model), !row.manual && size, !row.manual && sees && t("launchSees"));
    }

    function card(row) {
      if (editing && editing.id === row.id) return editor();
      const live = row.state === "starting" || row.state === "ready";
      const button = (action, glyph, label, text = false) =>
        `<button class="${text ? "btn" : "icon-button small"}" data-action="${action}" data-id="${escape(row.id)}" data-name="${escape(row.name)}" title="${escape(t(label))}" aria-label="${escape(t(label))}">${icon(glyph)}${text ? escape(t(label)) : ""}</button>`;
      return `<div class="server-card" data-server="${escape(row.id)}" data-state="${escape(row.state)}"><div class="prompt-card">` +
        `<span class="prompt-card-icon">${row.state === "starting" ? '<span class="spinner"></span>' : icon("cpu")}</span>` +
        `<div class="prompt-card-body"><strong>${escape(row.name)}${row.engine_name ? `<em class="prompt-badge">${escape(row.engine_name)}</em>` : ""}` +
        `<em class="prompt-badge server-state ${row.state === "ready" ? "on" : ""}" data-server-state>${escape(t("launchState_" + row.state))}` +
        `${row.state === "failed" || row.state === "exited" ? (row.code == null ? "" : " · " + escape(String(row.code))) : ""}</em>` +
        (row.warning === "ready_command" ? `<em class="prompt-badge server-warning" data-server-warning title="${escape(t("launchReadyFailed"))}">${escape(t("launchReadyFailedShort"))}</em>` : "") +
        `</strong><small>${escape(about(row))}</small>` +
        (row.warning === "taken" ? `<small class="server-taken">${escape(row.taken_by ? t("launchTakenBy").replace("{name}", () => Way.apart(row.taken_by)) : t("launchTaken"))}</small>` : "") +
        `</div><span class="inline-actions">` +
        button(live ? "server-stop" : "server-start", live ? "stop" : "zap", live ? "launchStop" : "launchStart", true) +
        button("server-log", "terminal", "launchLog") + button("server-use", "check", "launchUse") +
        button("server-edit", "edit", "promptEdit") + button("server-delete", "trash", "promptDelete") + `</span></div>` +
        (shown && shown.id === row.id
          ? `<pre class="server-log" data-server-log>${escape(shown.text || t("launchLogEmpty"))}</pre>` : "") +
        `<div class="server-by-itself"><input class="switch" type="checkbox" id="server-on-demand-${escape(row.id)}" data-server-on-demand="${escape(row.id)}"${row.on_demand ? " checked" : ""}>` +
        `<label for="server-on-demand-${escape(row.id)}">${escape(t("launchOnDemand"))}</label><small>${escape(t("launchOnDemandHelp"))}</small></div></div>`;
    }

    const input = (id, label, value, help = "", attributes = "") =>
      `<div class="setting-field"><label for="${id}">${escape(t(label))}</label><input id="${id}" value="${escape(value || "")}" autocomplete="off" spellcheck="false" ${attributes}>` +
      (help ? `<small data-help>${escape(t(help))}</small>` : "") + `</div>`;
    const check = (id, label, on, help = "") =>
      `<div class="setting-toggle"><span><strong>${escape(t(label))}</strong>${help ? `<small data-help>${escape(t(help))}</small>` : ""}</span>` +
      `<input class="switch" type="checkbox" id="${id}" ${on ? "checked" : ""} aria-label="${escape(t(label))}"></div>`;

    /* Under the program: what the system finds, or where it was found when the profile named none. */
    function programNote(row) {
      const data = found.key === catalogKey(row) ? found.data : null;
      const empty = `<small data-server-program-note hidden></small>`;
      if (!data) return empty;
      if (found.picked && row.fields.program === found.picked)
        return `<small data-help data-server-program-note>${escape(t("launchProgramFound").replace("{path}", found.picked))}</small>`;
      if (data.resolved) return empty;
      const others = (data.found || []).filter((path) => path !== row.fields.program).slice(0, 3);
      return `<small data-help class="server-warn" data-server-program-note>${escape(t(row.engine === "llamacpp" ? "launchProgramMissingOwn" : "launchProgramMissing")
        .replace("{name}", () => row.fields.program || kindOf(row).program).replace("{browse}", t("browse")).replace("{own}", t("ownChoose")))}` +
        others.map((path) => `<button class="link-button server-program-use" data-action="server-program" data-path="${escape(path)}">${escape(t("launchProgramUse").replace("{path}", path))}</button>`).join("") +
        `</small>`;
    }

    /* The engine's models on this computer, to pick one instead of typing its path or name. */
    function catalogRow(row) {
      const data = found.key === catalogKey(row) ? found.data : null;
      const models = data?.models || [];
      const size = (bytes) => (bytes ? (bytes / 2 ** 30).toFixed(1) + " GB" : "");
      const label = (item) => Way.dots(item.label, size(item.size), item.where, item.cloud && t("launchCatalogCloud"),
        (item.vision || item.sees) && t("launchSees"));
      const chosen = row.engine === "strata" ? row.fields.catalog : row.fields.model;
      const name = kindOf(row).name;
      const note = found.loading || !data ? t("launchCatalogLooking")
        : data.error ? t("launchCatalogFailed").replace("{engine}", name).replace("{error}", data.error)
          : models.length ? "" : t("launchCatalogEmpty").replace("{engine}", name);
      const select = models.length
        ? `<select id="server-catalog" aria-label="${escape(t("launchCatalog"))}"><option value="">${escape(t("launchCatalogPick").replace("{count}", models.length))}</option>` +
          models.map((item, index) => `<option value="${index}"${item.value === chosen ? " selected" : ""}>${escape(label(item))}</option>`).join("") + `</select>`
        : "";
      return `<div class="server-catalog" data-server-catalog>${select}` +
        `<button class="icon-button small" data-action="server-catalog-refresh" title="${escape(t("refresh"))}" aria-label="${escape(t("refresh"))}">${icon("refresh")}</button>` +
        (note ? `<small data-help>${found.loading ? '<span class="spinner"></span>' : ""}${escape(note)}</small>` : "") + `</div>`;
    }

    /* Strata's family and build for the model, with what Strata last said about it. */
    function strataField(row) {
      const said = found.strata;
      const state = said?.asking ? `<span class="spinner"></span>${escape(t("launchStrataAsking"))}`
        : said?.error ? escape(t("launchStrataUnknown").replace("{reason}", said.error))
          : said?.title ? escape(t("launchStrataKnown").replace("{title}", said.title) +
            (said.download_gb ? " · " + t("launchStrataDownload").replace("{size}", said.download_gb) : ""))
            : escape(t("launchStrataModelHelp"));
      return `<div class="setting-field server-wide" data-server-strata-field><label for="server-field-family">${escape(t("launchStrataModel"))}</label>` +
        `<div class="server-pair"><input id="server-field-family" data-server-field="family" value="${escape(row.fields.family || "")}" placeholder="${escape(t("launchStrataFamily"))}" autocomplete="off" spellcheck="false">` +
        `<input id="server-field-build" data-server-field="build" value="${escape(row.fields.build || "")}" placeholder="${escape(t("launchStrataBuild"))}" autocomplete="off" spellcheck="false">` +
        `<button class="btn" data-action="server-strata-check"${said?.asking ? " disabled" : ""}>${escape(t("launchStrataCheck"))}</button></div>` +
        `<small data-help${said?.error ? ' class="server-warn"' : ""}>${state}</small></div>`;
    }

    /* What the catalog or Strata said, into the editor as it stands: only those parts are drawn
       again, so a field being typed in keeps its place. */
    function paintCatalog() {
      if (!editing || !$("#server-editor")) return;
      const swap = (selector, html) => { const node = document.querySelector(selector); if (node) node.outerHTML = html; };
      swap("[data-server-catalog]", catalogRow(editing));
      // The list drawn as the other lists of Settings are.
      const list = $("#server-catalog");
      if (list && window.InlineSelect) InlineSelect.attach(list);
      swap("[data-server-program-note]", programNote(editing));
      if (kindOf(editing).fields.includes("family")) swap("[data-server-strata-field]", strataField(editing));
      for (const name of ["program", "model", "vision", "family", "build"]) {
        const field = document.querySelector(`[data-server-field="${name}"]`);
        if (field && document.activeElement !== field && field.value !== (editing.fields[name] || "")) field.value = editing.fields[name] || "";
      }
      const box = $("#server-preview");
      if (box) box.outerHTML = preview(editing);
    }

    /* The engine's program and models, asked once for each engine and program in the editor. */
    async function lookAround(fresh = false) {
      if (!editing || editing.engine === "custom") return;
      const key = catalogKey(editing);
      if (!fresh && found.key === key) return;
      Object.assign(found, { key, loading: true, data: null });
      paintCatalog();
      const engine = editing.engine;
      let data;
      try {
        data = await rpc("server_catalog", { engine, program: editing.fields.program || "", model: editing.fields.model || "", fresh });
      } catch (error) {
        data = { models: [], found: [], resolved: "", error: error.message };
      }
      if (!editing || catalogKey(editing) !== key) return; // the form moved on meanwhile
      read();
      Object.assign(found, { loading: false, data });
      // Named by its usual name, which the system does not find, but installed elsewhere: that one.
      if (!data.resolved && data.found?.length && (!editing.fields.program || editing.fields.program === ENGINES[engine].program)) {
        editing.fields.program = data.found[0];
        found.picked = data.found[0];
        found.key = catalogKey(editing);
        rebuild();
      }
      paintCatalog();
    }

    /* Strata's family and build: for a model it set up (by its id), or for model files (a path). */
    async function askStrata(what) {
      if (!editing || editing.engine !== "strata") return;
      found.strata = { asking: true };
      paintCatalog();
      let answer;
      try {
        answer = await rpc("server_strata", { program: editing.fields.program || "", ...what });
      } catch (error) {
        answer = { ok: false, error: error.message };
      }
      if (!editing || editing.engine !== "strata") return;
      read();
      if (answer.ok) {
        Object.assign(editing.fields, { family: answer.family, build: answer.build }, what.id ? { model: answer.folder || "" } : {});
        found.strata = answer;
      } else found.strata = { error: answer.error || "" };
      rebuild();
      paintCatalog();
    }

    /* A model picked from the engine's list: its path or name, and what goes with it. */
    async function choose(item) {
      if (editing.engine === "strata") {
        editing.fields.catalog = item.value;
        await askStrata({ id: item.value });
        return;
      }
      editing.fields.model = item.value;
      if (kindOf(editing).fields.includes("vision")) {
        editing.fields.vision = item.vision || "";
        looked = item.vision ? "" : item.value;
      }
      rebuild();
      renderSettings();
    }

    /* A field with a file behind it: the path, and the system's dialog to pick it in. */
    function fileField(name, label, row, kind, more = "") {
      return `<div class="setting-field server-wide"><label for="server-field-${name}">${escape(t(label))}</label><div class="field-with-button">` +
        `<input id="server-field-${name}" data-server-field="${name}" value="${escape(row.fields[name] || "")}" placeholder="${escape(name === "program" ? kind.program : "")}" autocomplete="off" spellcheck="false">` +
        `<button class="btn" data-action="server-browse" data-kind="${name}">${escape(t("browse"))}</button>${more}</div>`;
    }

    /* Where the server runs: the path, and the system's dialog to pick the folder in. */
    const folderField = (row) => `<div class="setting-field"><label for="server-cwd">${escape(t("launchFolder"))}</label><div class="field-with-button">` +
      `<input id="server-cwd" value="${escape(row.cwd || "")}" autocomplete="off" spellcheck="false"><button class="btn" data-action="server-folder">${escape(t("browse"))}</button></div></div>`;

    function fieldsOf(row, kind) {
      const has = (name) => kind.fields.includes(name);
      let html = "";
      if (has("program")) html += fileField("program", "launchProgram", row, kind) + programNote(row) + `</div>`;
      if (has("model")) {
        html += kind.model === "file"
          ? fileField("model", "launchModelFile", row, kind) + catalogRow(row) + `</div>`
          : `<div class="setting-field server-wide"><label for="server-field-model">${escape(t("launchModelName"))}</label>` +
            `<input id="server-field-model" data-server-field="model" value="${escape(row.fields.model || "")}" autocomplete="off" spellcheck="false">` +
            catalogRow(row) + `<small data-help>${escape(t("launchModelNameHelp"))}</small></div>`;
      }
      if (has("family")) html += strataField(row);
      if (has("vision")) {
        // Most models that see pictures keep that part in a file of its own, and many people never fetch it.
        const none = looked && looked === row.fields.model && !row.fields.vision;
        html += fileField("vision", "launchVision", row, kind,
          `<button class="btn" data-action="server-vision" title="${escape(t("launchVisionFindHelp"))}">${icon("search")}${escape(t("launchVisionFind"))}</button>`) +
          `<small data-help data-server-vision-help class="${none ? "server-warn" : ""}">${escape(t(none ? "launchVisionNone" : "launchVisionHelp"))}</small></div>`;
      }
      if (has("images")) {
        const option = (value) => `<option value="${value}" ${value === (row.fields.images || "") ? "selected" : ""}>${escape(t("launchImages_" + (value || "auto")))}</option>`;
        html += `<div class="setting-field server-wide"><label for="server-field-images">${escape(t("launchImages"))}</label>` +
          `<select id="server-field-images" data-server-field="images">${["", "off", "cpu", "gpu"].map(option).join("")}</select>` +
          `<small data-help>${escape(t("launchImagesHelp"))}</small></div>`;
      }
      const small = ["context", "port", "gpu", "slots"].filter(has).map((name) => {
        const holder = name === "port" ? kind.port : (HOLDERS[row.engine] || {})[name] || "";
        const sizes = name === "context" ? `<div class="server-sizes">${CONTEXTS.map((size) =>
          `<button class="server-size${Number(row.fields.context) === size ? " active" : ""}" aria-pressed="${Number(row.fields.context) === size}" data-action="server-context" data-value="${size}">${size / 1024}K</button>`).join("")}</div>` : "";
        return `<div class="setting-field"><label for="server-field-${name}" title="${escape(t(LABELS[name]))}">${escape(t(LABELS[name]))}</label>` +
          `<input id="server-field-${name}" data-server-field="${name}" value="${escape(row.fields[name] || "")}" placeholder="${escape(String(holder))}" inputmode="${name === "gpu" ? "text" : "numeric"}" autocomplete="off" spellcheck="false">${sizes}</div>`;
      }).join("");
      if (small) html += `<div class="server-numbers">${small}</div>`;
      if (has("extra")) {
        html += `<div class="setting-field server-wide"><label for="server-field-extra">${escape(t("launchExtra"))}</label>` +
          `<input id="server-field-extra" data-server-field="extra" value="${escape(row.fields.extra || "")}" autocomplete="off" spellcheck="false"></div>`;
      }
      return html;
    }

    function presets(row) {
      const known = PRESETS[row.engine];
      if (!known) return "";
      return `<div class="setting-field"><label>${escape(t("launchPreset"))}</label><div class="server-presets" role="group" aria-label="${escape(t("launchPreset"))}">` +
        Object.keys(known).map((name) =>
          `<button class="preset-chip${row.fields.preset === name ? " active" : ""}" data-action="server-preset" data-preset="${name}" aria-pressed="${row.fields.preset === name}">` +
          `<strong>${escape(t("launchPreset_" + name))}</strong><small>${escape(t("launchPresetHelp_" + name))}</small></button>`).join("") +
        `</div></div>`;
    }

    /* What the fields make, as it will run: the command and what goes with it. */
    function preview(row) {
      const line = (label, value) => value ? `<div><dt>${escape(t(label))}</dt><dd>${escape(value)}</dd></div>` : "";
      return `<div class="server-preview" id="server-preview"><code data-server-command>${escape(row.command || "")}</code><dl>` +
        line("launchUrl", row.url) + line("launchEnvShort", String(row.env || "").split("\n").join("  ")) +
        line("launchReadyCommand", row.ready_command) + line("launchStopCommand", row.stop_command) + `</dl></div>`;
    }

    function editor() {
      const row = editing, kind = kindOf(row), hand = byHand(row);
      if (kind.fields.length) setTimeout(() => lookAround(), 0);
      const option = (value) => `<option value="${value}" ${value === row.engine ? "selected" : ""}>${escape(ENGINES[value].name || t("launchEngine_custom"))}</option>`;
      const note = kind.fields.length ? `<small data-help class="server-note">${escape(t("launchNote_" + row.engine))}</small>` : "";
      return `<div class="prompt-editor server-editor" id="server-editor">` +
        `<div class="field-pair">${input("server-name", "launchName", row.name, "", 'maxlength="80"')}` +
        `<div class="setting-field"><label for="server-engine">${escape(t("launchEngine"))}</label><select id="server-engine">${Object.keys(ENGINES).map(option).join("")}</select></div></div>` +
        (kind.fields.length ? presets(row) + `<div class="server-fields">${fieldsOf(row, kind)}</div>${note}` : "") +
        `<div class="setting-field server-command"><div class="server-command-head"><label for="server-command">${escape(t("launchCommand"))}</label>` +
        (kind.fields.length ? `<label class="server-hand"><input class="switch" type="checkbox" id="server-manual" ${row.manual ? "checked" : ""}><span>${escape(t("launchManual"))}</span></label>` : "") + `</div>` +
        (hand
          ? `<textarea id="server-command" rows="3" spellcheck="false">${escape(row.command || "")}</textarea><small data-help>${escape(t("launchCommandHelp"))}</small>`
          : preview(row)) + `</div>` +
        `<details class="server-more" ${row.more ? "open" : ""}><summary>${escape(t("launchMore"))}</summary>` +
        `<div class="setting-field"><label for="server-env">${escape(t("launchEnv"))}</label><textarea id="server-env" rows="2" spellcheck="false">${escape(row.env || "")}</textarea></div>` +
        (hand ? `<div class="field-pair">${input("server-url", "launchUrl", row.url)}${folderField(row)}</div>` +
          input("server-ready", "launchReadyCommand", row.ready_command, "launchReadyCommandHelp") +
          input("server-stop", "launchStopCommand", row.stop_command, "launchStopCommandHelp")
          : folderField(row)) +
        check("server-autostart", "launchAutostart", row.autostart) + check("server-keep", "launchKeep", row.keep) + `</details>` +
        `<div class="prompt-editor-actions"><span class="prompt-error" id="server-error"></span><button class="btn" data-action="server-cancel">${escape(t("cancel"))}</button><button class="btn primary" data-action="server-done">${escape(t("promptDone"))}</button></div></div>`;
    }

    function page() {
      if (!view.loaded) {
        view.loaded = true;
        load();
      }
      const memory = view.gpu.map((card) => `${card.name}: ` + Way.ltr(`${(card.used / 1024).toFixed(1)} / ${(card.total / 1024).toFixed(1)} GB`)).join(" · ");
      return `<p class="settings-description">${escape(t("serversDescription"))}</p>` + own.settingsCard() +
        `<div class="prompt-section-head server-head"><div><small data-server-gpu>${memory ? escape(t("serverVram") + ": " + memory) : ""}</small></div>` +
        `<span class="inline-actions"><button class="icon-button small" data-action="server-refresh" title="${escape(t("refresh"))}" aria-label="${escape(t("refresh"))}">${icon("refresh")}</button>` +
        `<button class="btn" data-action="server-new">${icon("plus")}${escape(t("launchNew"))}</button></span></div>` +
        (editing && !editing.id ? editor() : "") +
        `<div class="prompt-list">${view.servers.map(card).join("") || (editing ? "" : `<div class="settings-empty">${escape(t("serversEmpty"))}</div>`)}</div>` + own.shelf();
    }

    /* The fields' command and what goes with it, into the copy being edited. */
    function rebuild() {
      if (!editing || byHand(editing)) return;
      const built = build(editing.engine, editing.fields);
      Object.assign(editing, built, { env: mergeEnv(editing.env, built.env) });
    }

    /* What the editor's fields hold now, into the copy being edited. */
    function read() {
      if (!editing || !$("#server-editor")) return;
      editing.name = $("#server-name").value.trim();
      editing.engine = $("#server-engine").value;
      for (const field of document.querySelectorAll("[data-server-field]")) editing.fields[field.dataset.serverField] = field.value.trim();
      editing.manual = $("#server-manual") ? $("#server-manual").checked : true;
      editing.more = !!$(".server-more")?.open;
      editing.env = $("#server-env").value.trim();
      editing.cwd = $("#server-cwd").value.trim();
      if ($("#server-command")) editing.command = $("#server-command").value.trim();
      if ($("#server-url")) {
        editing.url = $("#server-url").value.trim();
        editing.ready_command = $("#server-ready").value.trim();
        editing.stop_command = $("#server-stop").value.trim();
      }
      editing.autostart = $("#server-autostart").checked;
      editing.keep = $("#server-keep").checked;
      rebuild();
    }

    function fresh(engine = "llamacpp") {
      const row = { id: "", name: "", engine, command: "", env: "", cwd: "", stop_command: "", ready_command: "", autostart: false, keep: false,
        manual: !ENGINES[engine].fields.length, url: `http://127.0.0.1:${ENGINES[engine].port}/v1`, fields: {} };
      usePreset(row, Object.keys(PRESETS[engine] || {})[0]);
      return row;
    }
    /* A preset's values into the fields; the program, the model, the context and the port stay. */
    function usePreset(row, name) {
      const preset = (PRESETS[row.engine] || {})[name];
      if (!preset) return;
      row.fields.preset = name;
      for (const [key, value] of Object.entries(preset)) if (key !== "env") row.fields[key] = value;
      if (!byHand(row)) {
        const built = build(row.engine, row.fields);
        Object.assign(row, built, { env: mergeEnv(row.env, built.env) });
      }
    }

    document.addEventListener("change", async (event) => {
      const { serverOnDemand: id } = event.target.dataset || {};
      if (!id) return;
      try {
        update(await rpc("server_on_demand", { id, on: event.target.checked }));
      } catch (error) {
        event.target.checked = !event.target.checked;
        toast(error.message, true);
      }
    });
    /* Another engine chosen in the editor: its fields and its first preset, and its usual address. */
    document.addEventListener("change", (event) => {
      if (!editing || !$("#server-editor")) return;
      if (event.target.closest("#server-editor")) touched = true;
      if (event.target.id === "server-engine") {
        const before = editing.engine;
        read();
        if (before !== editing.engine && !ENGINES[editing.engine].fields.length) {
          editing.manual = true; // one's own command: what was written so far is where it starts
        } else if (before !== editing.engine) {
          // What one engine's fields held means nothing to another: the program, flags and layers go.
          const kept = { model: ENGINES[before].model === ENGINES[editing.engine].model ? editing.fields.model : "", context: editing.fields.context };
          Object.assign(editing, { fields: kept, env: mergeEnv(editing.env, ""), manual: false,
            url: `http://127.0.0.1:${ENGINES[editing.engine].port}/v1`, stop_command: "", ready_command: "", command: "" });
          usePreset(editing, Object.keys(PRESETS[editing.engine] || {})[0]);
          rebuild();
          Object.assign(found, { key: "", data: null, picked: "", strata: null });
        }
        renderSettings();
      } else if (event.target.id === "server-manual" || event.target.dataset.serverField === "images") {
        read();
        renderSettings();
      } else if (event.target.id === "server-catalog") {
        read();
        const item = found.data?.models?.[Number(event.target.value)];
        if (item) choose(item);
      } else if (event.target.dataset.serverField === "program") {
        read();
        lookAround();
      }
    });
    /* A field typed in: the command under the fields follows, without the page being drawn anew. */
    document.addEventListener("input", (event) => {
      if (editing && event.target.closest?.("#server-editor")) touched = true;
      if (!editing || !event.target.dataset?.serverField || byHand(editing)) return;
      read();
      const box = $("#server-preview");
      if (box) box.outerHTML = preview(editing);
      for (const button of document.querySelectorAll(".server-size")) {
        const on = button.dataset.value === String(editing.fields.context);
        button.classList.toggle("active", on);
        button.setAttribute("aria-pressed", on);
      }
    });

    /* The file of the vision part beside the model, when there is one. */
    async function findVision(quiet = false) {
      const model = editing.fields.model;
      if (!model || !kindOf(editing).fields.includes("vision")) return;
      const found = await rpc("server_vision", { model });
      if (found && found.path) {
        editing.fields.vision = found.path;
        looked = "";
        toast(t("launchVisionFound"));
      } else {
        looked = model;
        if (!quiet) toast(t("launchVisionNone"), true);
      }
    }

    const act = async (method, args) => update(await rpc(method, args));
    /* Keeps the profile in the editor; false when it cannot be kept yet, and what is wrong is said there. */
    async function keep() {
      read();
      const problem = !editing.command ? "launchNeedsCommand" : !/^https?:\/\/\S+/.test(editing.url) ? "launchNeedsUrl" : "";
      if (problem) {
        const note = $("#server-error");
        if (note) {
          note.textContent = t(problem);
          note.scrollIntoView({ block: "nearest" });
        }
        return false;
      }
      // Said once: a server that needs no model (one that picks it by itself) is kept at the second press.
      const model = editing.fields.model || editing.fields.catalog || (editing.fields.family && editing.fields.build);
      if (!byHand(editing) && kindOf(editing).model === "file" && !model && !editing.warned) {
        const field = $("#server-field-model");
        if (field) {
          editing.warned = true;
          FieldWrong.show(field, t("launchNeedsModel").replace("{done}", t("promptDone")));
        }
        return false;
      }
      const { state: _state, since: _since, code: _code, pid: _pid, engine_name: _name, warning: _warning, more: _more, warned: _warned, ...profile } = editing;
      const kept = await rpc("server_save", { profile });
      editing = null;
      touched = false;
      update(kept);
      return true;
    }
    async function flush() {
      if (!editing || !touched) return true;
      try {
        return await keep();
      } catch (error) {
        toast(error.message, true);
        return false;
      }
    }

    async function handle(action, data) {
      if (!action.startsWith("server-") || !open()) return false;
      if (["server-new", "server-edit", "server-cancel"].includes(action)) touched = false;
      else if (["server-preset", "server-context", "server-browse", "server-folder", "server-program", "server-vision"].includes(action)) touched = true;
      try {
        switch (action) {
          case "server-new":
            editing = fresh();
            looked = "";
            Object.assign(found, { key: "", data: null, picked: "", strata: null });
            break;
          case "server-edit":
            editing = JSON.parse(JSON.stringify(view.servers.find((row) => row.id === data.id) || fresh()));
            editing.fields = editing.fields || {};
            // A profile kept before the presets came has its command as it was written.
            if (editing.manual === undefined) editing.manual = true;
            looked = "";
            Object.assign(found, { key: "", data: null, picked: "", strata: null });
            break;
          case "server-cancel":
            editing = null;
            break;
          case "server-preset":
            read();
            usePreset(editing, data.preset);
            break;
          case "server-context":
            read();
            editing.fields.context = data.value;
            rebuild();
            break;
          case "server-browse": {
            read();
            const path = await rpc("server_file", { kind: data.kind });
            if (path) {
              editing.fields[data.kind] = path;
              if (data.kind === "model" && !editing.fields.vision) await findVision(true);
              rebuild();
              if (data.kind === "program") found.picked = "";
              // Strata says which model the files are, by its own family and build.
              if (data.kind === "model" && editing.engine === "strata") {
                // The name Strata had for the model before is not this one's.
                Object.assign(editing.fields, { catalog: "", family: "", build: "" });
                rebuild();
                renderSettings();
                await askStrata({ path });
                return true;
              }
            }
            break;
          }
          case "server-folder": {
            read();
            const folder = await rpc("workspace_folder", { title: t("launchFolder") });
            if (folder) editing.cwd = folder;
            break;
          }
          case "server-catalog-refresh":
            read();
            await lookAround(true);
            return true;
          case "server-program":
            read();
            editing.fields.program = data.path;
            found.picked = data.path;
            rebuild();
            break;
          case "server-strata-check":
            read();
            if (editing.fields.model) await askStrata({ path: editing.fields.model });
            else if (editing.fields.catalog) await askStrata({ id: editing.fields.catalog });
            else toast(t("launchVisionNeedsModel"), true);
            return true;
          case "server-vision":
            read();
            if (!editing.fields.model) {
              toast(t("launchVisionNeedsModel"), true);
              break;
            }
            await findVision();
            rebuild();
            break;
          case "server-done":
            if (!await keep()) return true;
            break;
          case "server-delete":
            if (!await ask({ title: t("serverDeleteConfirm").replace("{name}", data.name || ""), yes: t("promptDelete") })) break;
            if (shown && shown.id === data.id) shown = null;
            await act("server_delete", { id: data.id });
            break;
          case "server-start":
            await act("server_start", { id: data.id });
            break;
          case "server-stop":
            await act("server_stop", { id: data.id });
            break;
          case "server-log":
            if (shown?.id === data.id) shown = null;
            else await output(data.id);
            break;
          case "server-use": {
            if (!await wake(data.id)) break;
            const starting = stateOf(data.id) === "starting";
            taken = starting ? data.id : "";
            await applySettings(() => rpc("server_use", { id: data.id })); // the open Settings window shows the new address too
            toast(t(starting ? "launchUsedSoon" : "launchUsed"), false, "server-taken");
            break;
          }
          case "server-refresh":
            if (shown) shown.text = (await rpc("server_log", { id: shown.id })).text;
            await load();
            return true;
          default:
            return false;
        }
      } catch (error) {
        toast(error.message, true);
      }
      renderSettings();
      if (action === "server-new" || action === "server-edit") $("#server-name")?.focus();
      return true;
    }

    return { page, handle, update, showLog, writeDown, capture: read, flush, unsaved: () => !!editing && touched, reset: () => {
      editing = null; touched = false; shown = null; looked = ""; view.loaded = false;
      own.reset();
      Object.assign(found, { key: "", data: null, picked: "", strata: null, loading: false });
    } };
  } };
})();
