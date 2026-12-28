/* The project library (Settings -> Research): documents the user gives the agent to answer from.
   Here: the window with a project's documents (added by a dialog, by dropping files, or as a web
   address; each shows how far its reading is), a field to try the search the agent will use, and
   what an answer that used the library looks like: the numbers it cites become marks, and the
   passages behind them are listed under it. */
window.ProjectLibrary = (function projectLibrary() {
  "use strict";
  const REFRESH = ["", "daily", "weekly"];
  const CITED = /\[(\d{1,3}(?:\s*[,;]\s*\d{1,3})*)\]/g;
  const MAX_DROP = 40 * 1024 * 1024;

  const place = (source, t) => Way.dots(source.name, source.page && source.kind !== "url" && source.pages ? t("libraryPage").replace("{n}", source.page) : "",
    source.heading);

  /* The numbers of an answer's own text that are passages it was given. */
  function cited(message) {
    const known = new Set((message.sources || []).map((source) => source.n));
    const found = new Set();
    for (const block of message.blocks || []) {
      if (block.type !== "content") continue;
      for (const match of String(block.text || "").matchAll(CITED))
        for (const part of match[1].split(/[,;]/)) if (known.has(Number(part))) found.add(Number(part));
    }
    return (message.sources || []).filter((source) => found.has(source.n));
  }

  /* [3] in the drawn answer becomes a mark that names its passage; code and links are left alone. */
  function cite(root, message, t) {
    const sources = new Map((message.sources || []).map((source) => [source.n, source]));
    if (!sources.size) return;
    for (const box of root.querySelectorAll(".markdown")) {
      const walker = document.createTreeWalker(box, NodeFilter.SHOW_TEXT, {
        acceptNode: (node) => (node.parentElement.closest("code, pre, a, button, .source-ref") || !node.nodeValue.includes("[")
          ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT) });
      const nodes = [];
      while (walker.nextNode()) nodes.push(walker.currentNode);
      for (const node of nodes) {
        const text = node.nodeValue;
        let last = 0, changed = false;
        const parts = document.createDocumentFragment();
        for (const match of text.matchAll(CITED)) {
          const numbers = match[1].split(/[,;]/).map((part) => Number(part.trim()));
          if (!numbers.every((number) => sources.has(number))) continue;
          parts.append(text.slice(last, match.index));
          for (const number of numbers) {
            const mark = document.createElement("button");
            mark.className = "source-ref";
            mark.type = "button";
            mark.dataset.action = "library-ref";
            mark.dataset.message = message.id;
            mark.dataset.n = String(number);
            mark.title = place(sources.get(number), t);
            mark.textContent = String(number);
            parts.append(mark);
          }
          last = match.index + match[0].length;
          changed = true;
        }
        if (!changed) continue;
        parts.append(text.slice(last));
        node.replaceWith(parts);
      }
    }
  }

  /* The passages an answer cites, under it. */
  function footer(message, tools) {
    const { t, escape } = tools;
    const rows = cited(message);
    if (!rows.length) return "";
    return `<div class="answer-sources-title">${escape(t("researchSources"))}</div>` + rows.map((source) =>
      `<div class="answer-source" data-source="${source.n}"><span class="source-ref still">${source.n}</span><div><strong>${escape(place(source, t))}</strong>` +
      `<small>«${escape(source.quote)}${source.quote.length >= 220 ? "…" : ""}»</small></div></div>`).join("");
  }

  return { cite, footer, cited, create(host) {
    const { state, rpc, t, escape, icon, toast, openSettings, ask } = host;
    const $ = (selector) => document.querySelector(selector);
    const view = { data: null, drawn: {}, results: null, searching: false, query: "" };
    const isOpen = () => !!$(".library-modal");
    const basename = (path) => String(path || "").replace(/[\\/]+$/, "").split(/[\\/]/).pop() || "";

    function link() {
      const button = $("#library-link");
      if (button) button.hidden = !state.settings.project_library;
    }

    function part(id, html) {
      const node = document.getElementById(id);
      if (!node || view.drawn[id] === html) return;
      view.drawn[id] = html;
      Redraw.into(node, html, true);
    }

    /* folder, name: a library that belongs to no project of the chat's, a course's own books. */
    async function open(folder = "", name = "") {
      view.drawn = {};
      view.name = folder ? name : "";
      view.results = null;
      view.urlError = "";
      $("#modal-root").innerHTML =
        `<div class="modal-overlay"><section class="modal library-modal" role="dialog" aria-modal="true" aria-label="${escape(t("library"))}">` +
        `<header class="modal-header"><h2>${escape(t("library"))}<small class="library-project" id="library-project"></small></h2>` +
        `<div class="modal-header-actions"><button class="icon-button" data-action="close-modal" aria-label="${escape(t("close"))}">${icon("close")}</button></div></header>` +
        `<div class="library-body"><section class="tasks-card library-docs"><header class="tasks-card-head" id="library-head"></header>` +
        `<div class="library-rows" id="library-rows"></div><div id="library-add"></div><footer class="library-foot" id="library-foot"></footer></section>` +
        `<section class="tasks-card library-try"><header class="tasks-card-head">${icon("search")}<strong>${escape(t("libraryTry"))}</strong></header>` +
        `<div class="library-query"><input id="library-query" placeholder="${escape(t("libraryTryHolder"))}" autocomplete="off" spellcheck="false">` +
        `<button class="btn" data-action="library-search" id="library-find">${escape(t("libraryFind"))}</button></div><div class="library-results" id="library-results"></div></section></div></section></div>`;
      if (window.WindowFrame) WindowFrame.attach($(".library-modal"));
      $(".library-modal").unsaved = () => !!$("#library-url")?.value.trim();
      try {
        view.data = await rpc("library", { action: "state", id: folder ? "" : state.current?.id || "", folder });
      } catch (error) {
        toast(error.message, true);
        return;
      }
      draw();
      // Nothing to search yet: the first thing to do here is to add a document.
      if (view.data.folder && !view.data.docs.length) $('[data-action="library-files"]')?.focus();
    }

    function status(doc) {
      const pages = doc.pages ? t("libraryPages").replace("{n}", doc.pages) : "";
      if (doc.closed) return Way.dots(pages, t("libraryClosed"));
      if (doc.status === "ready") return Way.dots(pages, t("libraryReady"));
      if (doc.status === "parsing") return `${t("libraryReading")} ${Way.ltr(Math.round((doc.progress || 0) * 100) + "%")}`;
      if (doc.status === "failed") return `${t("libraryFailed")}: ${why(doc.error)}`;
      return t("libraryQueued");
    }
    /* Why a document was not read: the app names the usual reasons by a word, the rest in its own. */
    function why(error) {
      const [code, detail] = String(error || "").split(":");
      const known = { scan: "libraryError_scan", empty: "libraryError_empty", fetch: "libraryError_fetch" }[code];
      return known ? t(known).replace("{status}", detail || "") : String(error || "");
    }

    function draw() {
      if (!isOpen() || !view.data) return;
      const data = view.data;
      $("#library-project").textContent = view.name || (data.folder ? host.folderName(data.folder) : "");
      const all = data.docs?.length || 0;
      $(".library-docs").classList.toggle("empty", !!data.folder && !all);
      $(".library-try").classList.toggle("idle", !all);
      for (const id of ["library-query", "library-find"]) document.getElementById(id).disabled = !all;
      part("library-head", `${icon("books")}<strong>${escape(t("libraryDocs"))}</strong>` +
        `<small>${escape(t(all > data.stats.docs ? "libraryStatsPartial" : "libraryStats").replace("{docs}", data.stats.docs)
          .replace("{total}", all).replace("{pages}", data.stats.pages))}</small>`);
      if (!data.folder) {
        part("library-rows", `<div class="tasks-empty">${escape(t("libraryNoProject"))}</div>`);
        part("library-add", "");
        part("library-foot", "");
        part("library-results", "");
        return;
      }
      const option = (value, chosen) => `<option value="${value}" ${value === (chosen || "") ? "selected" : ""}>${escape(t("libraryRefresh_" + (value || "never")))}</option>`;
      part("library-rows", data.docs.length ? data.docs.map((doc) =>
        `<div class="library-row ${escape(doc.status)}" data-doc="${escape(doc.id)}"><span class="library-kind">${icon(doc.kind === "url" ? "globe" : "files")}</span>` +
        `<div class="library-main"><strong title="${escape(doc.kind === "url" ? doc.source : doc.name)}">${escape(doc.name)}</strong><small title="${escape(status(doc))}">${escape(status(doc))}</small>` +
        (doc.status === "parsing" ? `<div class="board-bar"><i style="width:${Math.round((doc.progress || 0) * 100)}%"></i></div>` : "") + `</div>` +
        (doc.kind === "url" ? `<select data-library-refresh="${escape(doc.id)}" aria-label="${escape(t("libraryRefresh"))}">${REFRESH.map((value) => option(value, doc.refresh)).join("")}</select>` : "") +
        (doc.status === "failed" || doc.status === "ready" && !String(doc.source).startsWith("upload:") // dropped on the page: it has no place on the disk
          ? `<button class="icon-button small" data-action="library-retry" data-doc="${escape(doc.id)}" title="${escape(t("libraryAgain"))}" aria-label="${escape(t("libraryAgain"))}">${icon("refresh")}</button>` : "") +
        (doc.closed ? `<span class="library-shut" aria-hidden="true">${icon("lock")}</span>`
          : doc.status === "ready" ? `<span class="library-ok" aria-hidden="true">${icon("check")}</span>` : doc.status === "failed" ? "" : `<span class="spinner"></span>`) +
        `<button class="icon-button small" data-action="library-remove" data-doc="${escape(doc.id)}" data-name="${escape(doc.name)}" title="${escape(t("promptDelete"))}" aria-label="${escape(t("promptDelete"))}">${icon("trash")}</button></div>`).join("")
        : "");
      document.querySelectorAll("#library-rows select").forEach(InlineSelect.attach);
      part("library-add", data.enabled
        ? `<div class="library-drop" id="library-drop">${icon("upload")}<span>${escape(t(all ? "libraryDrop" : "libraryEmpty"))}</span><span class="library-buttons">` +
          `<button class="btn small" data-action="library-files">${escape(t("libraryFiles"))}</button><button class="btn small" data-action="library-folder">${escape(t("libraryFolder"))}</button></span></div>` +
          `<div class="library-url"><input id="library-url" placeholder="https://…" autocomplete="off" spellcheck="false" aria-label="${escape(t("libraryAddPage"))}">` +
          `<button class="btn" data-action="library-url">${icon("globe")}${escape(t("libraryAddPage"))}</button>` +
          `<p class="library-url-error" id="library-url-error" role="alert" hidden></p></div>`
        : `<div class="tasks-empty">${escape(t("libraryOff"))}</div>`);
      const vectors = data.vectors;
      part("library-foot", `<span>${escape(t("libraryHow"))}: <strong>${escape(t("libraryMode_" + data.mode))}</strong></span>` +
        (vectors ? `<span>${escape(vectors.left ? t("libraryVectorsLeft").replace("{n}", vectors.left) : t("libraryVectorsReady"))}</span>` : "") +
        (data.error ? `<span class="library-error" title="${escape(data.error)}">${escape(data.error)}</span>` +
          `<button class="btn small" data-action="library-vectors">${escape(t("libraryAgain"))}</button>` : "") +
        `<button class="btn small" data-action="library-settings">${icon("settings")}${escape(t("librarySetUp"))}</button>`);
      drawResults();
    }

    function drawResults() {
      const rows = view.results;
      part("library-results", view.searching ? `<div class="tasks-empty"><span class="spinner"></span></div>`
        : rows === null ? `<div class="tasks-empty">${escape(t(view.data.docs?.length ? "libraryTryHelp" : "libraryTryEmpty"))}</div>`
          : rows.length ? rows.map((row, index) =>
            `<div class="answer-source"><span class="source-ref still">${index + 1}</span><div><strong>${escape(place(row, t))}</strong><small>${escape(row.text)}</small></div></div>`).join("")
            : `<div class="tasks-empty">${escape(t("libraryNothing"))}</div>`);
    }

    async function act(args) {
      try {
        const result = await rpc("library", { folder: view.data.folder, ...args });
        if (result.docs) view.data = result;
        if (result.skipped && result.skipped.length) toast(result.skipped.slice(0, 3).join("\n"), true);
        draw();
        return true;
      } catch (error) {
        toast(error.message, true);
        return false;
      }
    }

    const read = (file) => new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result || ""));
      reader.onerror = () => reject(reader.error);
      reader.readAsDataURL(file);
    });
    /* Files dropped on the window: their bytes go to the app (a page is never told where a file lives). */
    async function dropped(list) {
      const files = [];
      for (const file of [...list].slice(0, 20)) {
        if (!file.size && !file.type) {
          toast(t("libraryDropFolder"), true); // a folder arrives as an empty file: the button takes folders
          continue;
        }
        if (file.size > MAX_DROP) {
          toast(t("libraryTooLarge").replace("{name}", file.name), true);
          continue;
        }
        files.push({ name: file.name, data: await read(file) });
      }
      if (files.length) await act({ action: "upload", files });
    }
    document.addEventListener("dragover", (event) => {
      const zone = isOpen() && $("#library-drop");
      if (zone && [...(event.dataTransfer?.types || [])].includes("Files")) zone.classList.add("over");
    });
    document.addEventListener("dragleave", (event) => {
      if (!event.relatedTarget) $("#library-drop")?.classList.remove("over");
    });
    document.addEventListener("drop", (event) => {
      const zone = isOpen() && $("#library-drop");
      if (!zone) return;
      zone.classList.remove("over");
      if (event.dataTransfer?.files?.length) {
        event.preventDefault();
        dropped(event.dataTransfer.files);
      }
    });
    document.addEventListener("change", (event) => {
      const doc = isOpen() && event.target.dataset?.libraryRefresh;
      if (doc) act({ action: "refresh", doc, refresh: event.target.value });
    });
    document.addEventListener("keydown", (event) => {
      if (event.key !== "Enter" || !isOpen()) return;
      if (event.target.id === "library-query") handle("library-search", {});
      if (event.target.id === "library-url") handle("library-url", {});
    });

    async function handle(action, data) {
      if (action === "library-ref") {
        // A mark in an answer: its passage under the answer comes into view, lit for a moment.
        const row = document.querySelector(`[data-message="${CSS.escape(data.message)}"] .answer-source[data-source="${CSS.escape(data.n)}"]`);
        if (row) {
          row.scrollIntoView({ block: "nearest" });
          row.classList.remove("lit");
          void row.offsetWidth;
          row.classList.add("lit");
        }
        return true;
      }
      if (action === "library-open") {
        await open();
        return true;
      }
      if (!action.startsWith("library-") || !isOpen()) return false;
      switch (action) {
        case "library-files":
          await act({ action: "choose_files" });
          break;
        case "library-folder":
          await act({ action: "choose_folder" });
          break;
        case "library-url": {
          const url = $("#library-url").value.trim();
          const error = $("#library-url-error");
          error.hidden = !!url;
          error.textContent = url ? "" : t("libraryUrlNeeded");
          if (!url) {
            $("#library-url").focus();
            break;
          }
          if (await act({ action: "add_url", url, refresh: "" }) && $("#library-url")) $("#library-url").value = "";
          break;
        }
        case "library-remove":
          // Read again from the start to be searched again: a long document takes a while.
          if (!await ask({ title: t("libraryRemoveConfirm").replace("{name}", data.name || ""), text: t("libraryRemoveText"), yes: t("promptDelete") })) break;
          await act({ action: "remove", doc: data.doc });
          break;
        case "library-retry":
          await act({ action: "retry", doc: data.doc });
          break;
        case "library-vectors":
          await act({ action: "vectors" });
          break;
        case "library-settings":
          openSettings("research");
          break;
        case "library-search": {
          const query = $("#library-query").value.trim();
          if (!query) break;
          view.searching = true;
          drawResults();
          try {
            view.results = (await rpc("library", { action: "search", folder: view.data.folder, query })).results;
          } catch (error) {
            toast(error.message, true);
            view.results = [];
          }
          view.searching = false;
          drawResults();
          break;
        }
        default:
          return false;
      }
      return true;
    }

    /* A document's reading moved on. */
    function update(payload) {
      if (!isOpen() || !payload || !view.data || payload.folder !== view.data.folder) return;
      view.data = payload;
      draw();
    }

    return { open, handle, update, link, isOpen };
  } };
})();
