/* The user's blocks from <data folder>/extensions (Settings -> Extensions).

   Each block runs in extension.html inside an iframe sandboxed without allow-same-origin: an
   opaque origin cannot reach this window, its URL token or the local socket, and that page's
   own policy forbids every request, so what a block sees cannot leave it. The block gets its
   code once, then the data its manifest asked for whenever that data changes.

   Places: "activity" (Statistics panel), "panel" (the side panel's Extensions tab), "tab" (its
   own tab beside Code) and "composer" (a slim line under the composer). One extension may take
   several; each place has its own frame. Frames are kept between renders, so a block is not
   reloaded each time the panel around it is drawn. A block never draws outside its frame: it may
   only ask the app to open its own tab (Workroom.openTab), or do one of the actions its manifest
   names (Workroom.action: count the context again, count it exactly, compact it).

   Built-in extensions (sim_gui/builtin_extensions) work the same way; they are on until the user
   switches them off, and a place may show them apart from the user's own. */
"use strict";
window.Extensions = (function extensions() {
  const THEME_KEYS = ["--bg", "--panel", "--card", "--ink", "--muted", "--subtle", "--line", "--field-line", "--accent", "--green",
    "--hover", "--warn", "--danger", "--font-ui", "--font-code", "--text-scale", "--ctx-messages", "--ctx-system-tools", "--ctx-mcp-tools",
    "--ctx-system-prompt", "--ctx-skills", "--ctx-memory-files", "--ctx-buffer"];
  const MESSAGE_LIMIT = 200, TEXT_LIMIT = 20000;
  // Heights a frame may take in each place; "tab" fills its tab.
  const LIMITS = { activity: [24, 1200], panel: [24, 1600], composer: [16, 44] };

  return { create(host) {
    const { state, rpc, t, escape, icon, openTab, actions = {} } = host;
    let list = [];
    let loaded = false;
    const frames = new Map(); // "id@place" -> {wrap, frame, row, place, sent, ready, extras}
    let timer = 0;

    const usable = (row) => row.enabled && !row.error;
    async function load() {
      try {
        const view = await rpc("extensions");
        list = view.extensions || [];
        loaded = true;
        for (const [key, entry] of frames) {
          const row = list.find((one) => usable(one) && one.id === entry.row.id && (one.places || []).includes(entry.place));
          // Gone, or its code is another now (its files were edited, another view was picked): that one needs a frame of its own.
          if (row && row.code === entry.row.code && row.css === entry.row.css) continue;
          entry.wrap.remove();
          frames.delete(key);
        }
        return view;
      } catch (_error) {
        list = [];
        return { extensions: [], examples: [] };
      }
    }
    // which: "builtin" for the app's own blocks, "user" for the user's, anything else for both.
    const inPlace = (place, which = "") => list.filter((row) => usable(row) && (row.places || []).includes(place) &&
      (which === "builtin" ? row.builtin : which === "user" ? !row.builtin : true));
    // A name in the interface language when the manifest has one.
    const nameOf = (row) => row.names?.[state.settings.language] || row.name || row.id;
    const descriptionOf = (row) => row.descriptions?.[state.settings.language] || row.description || "";
    const wordOf = (row, key) => row.texts?.[state.settings.language]?.[key] || row.texts?.en?.[key] || "";

    function theme() {
      const style = getComputedStyle(document.documentElement);
      return { ...Object.fromEntries(THEME_KEYS.map((key) => [key, style.getPropertyValue(key).trim()]).filter(([, value]) => value)),
        "--motion": document.documentElement.dataset.motion || "usual", "--contrast": document.documentElement.dataset.contrast || "usual" };
    }

    /* Only what the manifest asked for. */
    function dataFor(scopes, extras) {
      const session = state.current;
      const data = {};
      if (!session) return data;
      if (scopes.includes("session"))
        data.session = { id: session.id, title: session.title || "", status: session.status, created: session.created,
          updated: session.updated, project: host.folderName(session.project) };
      if (scopes.includes("stats")) data.stats = { ...(session.stats || {}) };
      if (scopes.includes("context")) data.context = session.context_breakdown || null;
      if (scopes.includes("changes")) data.changes = session.changes || null;
      if (scopes.includes("server")) data.server = extras.server?.() || null;
      // What each turn's time went on: the model, tools, the user, subagents (the newest 20 turns).
      if (scopes.includes("timeline")) data.timeline = session.timeline || [];
      if (scopes.includes("tools") || scopes.includes("messages")) {
        const tools = [], messages = [];
        for (const message of session.messages || []) {
          if (message.role === "assistant") {
            const text = (message.blocks || []).filter((block) => block.type === "content").map((block) => block.text).join("\n\n");
            for (const block of message.blocks || [])
              if (Transcript.isCall(block)) tools.push({ name: block.name, state: block.state || "done" });
            messages.push({ role: "assistant", text: text.slice(0, TEXT_LIMIT) });
          } else messages.push({ role: message.automatic ? "automatic" : message.role, text: String(message.text || "").slice(0, TEXT_LIMIT) });
        }
        if (scopes.includes("tools")) data.tools = tools;
        if (scopes.includes("messages")) data.messages = messages.slice(-MESSAGE_LIMIT);
      }
      return data;
    }

    function send(entry) {
      if (!entry.ready) return;
      const language = state.settings.language || "en";
      // The block's own translations: its English texts with the reader's language over them.
      const texts = { ...(entry.row.texts?.en || {}), ...(entry.row.texts?.[language] || {}) };
      const payload = { data: dataFor(entry.row.data || [], entry.extras || {}), language, texts,
        theme: theme(), place: entry.place, direction: document.documentElement.dir };
      const key = JSON.stringify(payload);
      if (key === entry.sent) return;
      entry.sent = key;
      entry.frame.contentWindow?.postMessage({ extensionData: payload }, "*");
      window.Letters.inside(key + entry.row.code + entry.row.css).then((style) => { // a block has signs of its own, too
        if (style !== (entry.letters || "")) entry.frame.contentWindow?.postMessage({ extensionLetters: entry.letters = style }, "*");
      });
    }

    function frameFor(row, place) {
      const key = `${row.id}@${place}`;
      let entry = frames.get(key);
      if (entry) {
        entry.row = row;
        return entry;
      }
      const wrap = document.createElement(place === "composer" ? "span" : "section");
      wrap.className = `ext-block ext-${place}`;
      wrap.dataset.extension = row.id;
      // Every block is framed and named, so it can never pass for a part of the app.
      if (row.builtin) wrap.classList.add("ext-builtin");
      if (place === "composer") wrap.title = nameOf(row);
      else wrap.innerHTML = `<header>${icon(row.builtin ? "activity" : "layers")}<span>${escape(nameOf(row))}</span></header><p class="ext-error" hidden></p>`;
      const frame = document.createElement("iframe");
      frame.className = "ext-frame";
      frame.setAttribute("sandbox", "allow-scripts");
      frame.setAttribute("referrerpolicy", "no-referrer");
      frame.title = nameOf(row);
      if (place !== "tab") frame.style.height = (place === "composer" ? 20 : row.height) + "px";
      frame.src = "extension.html";
      wrap.append(frame);
      entry = { wrap, frame, row, place, ready: false, sent: "" };
      frames.set(key, entry);
      return entry;
    }

    /* The blocks of a place, in a container the caller keeps between its renders. For "tab",
       only shows decides which one is visible; the others stay loaded, hidden. */
    function mount(container, place, extras = {}, shows = null, which = "") {
      if (!loaded) {
        loaded = true;
        load().then(() => mount(container, place, extras, shows, which));
        return;
      }
      for (const row of inPlace(place, which)) {
        const entry = frameFor(row, place);
        entry.extras = extras;
        if (entry.wrap.parentNode !== container) container.append(entry.wrap);
        if (shows !== null) entry.wrap.hidden = row.id !== shows;
      }
      // At most a few times a second: while an answer streams this is called on every frame.
      if (!timer)
        timer = setTimeout(() => {
          timer = 0;
          // A tab that is not in front is told when it is shown again: mount runs for it then.
          for (const entry of frames.values())
            if (entry.wrap.isConnected && (entry.place !== "tab" || entry.wrap.offsetParent)) send(entry);
        }, 150);
    }

    window.addEventListener("message", (event) => {
      const entry = [...frames.values()].find((row) => row.frame.contentWindow === event.source);
      if (!entry || !event.data) return;
      const message = event.data;
      if (message.extensionReady) {
        entry.ready = true;
        entry.sent = entry.letters = "";
        entry.frame.contentWindow.postMessage({ extensionCode: entry.row.code || "", extensionStyle: entry.row.css || "",
          theme: theme(), place: entry.place, direction: document.documentElement.dir }, "*");
        send(entry);
      } else if (typeof message.extensionHeight === "number" && entry.place !== "tab") {
        const [low, high] = LIMITS[entry.place] || LIMITS.activity;
        entry.frame.style.height = Math.min(high, Math.max(low, Math.round(message.extensionHeight))) + "px";
      } else if (typeof message.extensionAction === "string") {
        // Only an action the manifest names, and only one the app offers.
        const reply = (ok, error = "") =>
          entry.frame.contentWindow?.postMessage({ extensionActionResult: { id: message.id, ok, error } }, "*");
        const run = actions[message.extensionAction];
        if (!(entry.row.actions || []).includes(message.extensionAction) || typeof run !== "function")
          reply(false, t("extensionActionRefused"));
        else Promise.resolve().then(run).then(() => reply(true), (error) => reply(false, error?.message || String(error)));
      } else if (message.extensionOpenTab) {
        // Only its own tab, and only when it has one.
        if ((entry.row.places || []).includes("tab")) openTab?.(entry.row.id);
      } else if (typeof message.extensionError === "string") {
        const line = entry.wrap.querySelector(".ext-error");
        if (line) {
          line.hidden = false;
          line.textContent = `${t("extensionFailed")}: ${message.extensionError}`;
        } else entry.wrap.title = `${t("extensionFailed")}: ${message.extensionError}`;
        entry.wrap.classList.add("failed");
      }
    });

    /* Settings -> Extensions. */
    function settingsPage(view) {
      const enabled = new Set(state.settingsDraft?.extensions_enabled || []);
      const off = new Set(state.settingsDraft?.builtin_extensions_off || []);
      const scopes = (row) => (row.data || []).map((scope) => t("extensionData_" + scope)).join(", ") || t("extensionDataNone");
      const places = (row) => (row.places || []).map((place) => t("extensionPlace_" + place)).join(", ");
      const can = (row) => (row.actions || []).map((action) => t("extensionAction_" + action)).join(", ");
      const views = (row) => {
        if ((row.views || []).length < 2) return "";
        const picked = state.settingsDraft?.extension_views?.[row.id], shown = row.views.includes(picked) ? picked : row.views[0];
        return `<div class="ext-views" role="radiogroup" aria-label="${escape(t("extensionView"))}: ${escape(nameOf(row))}"><span>${escape(t("extensionView"))}</span><div>` +
          row.views.map((view) => `<label><input type="radio" name="ext-view-${escape(row.id)}" value="${escape(view)}" data-extension-view="${escape(row.id)}"${view === shown ? " checked" : ""}>` +
            `<span><b>${escape(wordOf(row, "view_" + view) || view)}</b> ${escape(wordOf(row, `view_${view}_note`))}</span></label>`).join("") + `</div></div>`;
      };
      const card = (row) => {
        const on = row.builtin ? !off.has(row.id) : enabled.has(row.id);
        return `<div class="ext-row${row.error ? " broken" : ""}${row.builtin ? " builtin" : ""}"><div class="ext-toggle"><input type="checkbox" class="switch" data-extension-toggle="${escape(row.id)}"${row.builtin ? ' data-builtin="1"' : ""} ${on ? "checked" : ""} ${row.error ? "disabled" : ""} aria-label="${escape(nameOf(row))}"><span><strong>${escape(nameOf(row))}</strong>${row.version ? ` <small>${escape(row.version)}</small>` : ""}${row.builtin ? ` <em class="ext-badge">${escape(t("extensionBuiltin"))}</em>` : ""}</span></div>` +
          (row.error ? `<p class="ext-error">${escape(row.error)}</p>`
            : `<p>${escape(descriptionOf(row))}</p>${views(row)}<small>${icon("layers")} ${escape(t("extensionWhere"))}: ${escape(places(row))}</small>` +
              `<small>${icon("eye")} ${escape(t("extensionSees"))}: ${escape(scopes(row))}${(row.data || []).includes("messages") ? ` · <b>${escape(t("extensionSeesMessages"))}</b>` : ""}</small>` +
              ((row.actions || []).length ? `<small>${icon("zap")} ${escape(t("extensionCan"))}: ${escape(can(row))}</small>` : "")) +
          `<code>${escape(row.id)}</code></div>`;
      };
      const builtins = (view.extensions || []).filter((row) => row.builtin).map(card).join("");
      const rows = (view.extensions || []).filter((row) => !row.builtin).map(card).join("");
      const examples = (view.examples || []).filter((name) => !(view.extensions || []).some((row) => row.id === name));
      return `<p class="settings-description">${escape(t("extensionsDescription"))}</p>` +
        (builtins ? `<h4 class="settings-subheading">${icon("activity")}${escape(t("extensionsBuiltin"))}</h4><div class="ext-list">${builtins}</div>` +
          `<h4 class="settings-subheading">${icon("layers")}${escape(t("extensionsOwn"))}</h4>` : "") +
        `<div class="ext-list">${rows || `<div class="settings-empty">${escape(t("extensionsEmpty"))}</div>`}</div>` +
        `<div class="theme-actions"><button class="btn" data-action="extensions-folder">${icon("folder")}${escape(t("extensionsFolder"))}</button>` +
        `<button class="btn" data-action="extensions-reload">${icon("refresh")}${escape(t("extensionsReload"))}</button>` +
        `<button class="btn" data-action="extension-docs-copy">${icon("book")}${escape(t("extensionDocsCopy"))}</button>` +
        examples.map((name) => `<button class="btn" data-action="extension-example" data-name="${escape(name)}">${icon("plus")}${escape(t("extensionExample"))}: ${escape(name)}</button>`).join("") +
        `</div><p class="settings-description"><code>${escape(view.folder || "")}</code></p>`;
    }

    return { load, mount, settingsPage, inPlace, list: () => list };
  } };
})();
