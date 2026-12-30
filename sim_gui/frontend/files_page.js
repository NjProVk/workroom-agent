/* The files of the project at the size of the conversation, in a tab of their own: its folders on the left, where a file is found
   by a part of its name too, and beside them the file that is open, whatever it is (file_look.js). */
"use strict";
window.FilesPage = (() => {
  const AGAIN = 4000; // milliseconds: folders read longer ago are read again when the tab is looked at
  const ROWS = 500, MORE = 2000; // of a long folder: how many at first, and at each press after

  function create({ state, rpc, t, escape, icon, filled, fileSize, look, locks, panelEmpty, setMarkup, project, projectArgs, changesOf }) {
    const places = new Map(); // project -> what is open in it, for as long as the app is
    let root = null, place = null, typing = 0, looked = false;
    const fresh = (name) => ({ project: name, rows: new Map(), open: new Set([""]), path: "", file: null, line: 0, found: null, words: "", error: "", made: "", at: 0, turn: 0, most: new Map() });
    const ask = (method, more) => rpc(method, { ...projectArgs(), ...more });
    const parents = (path) => path.split("/").slice(0, -1).map((_name, index, all) => all.slice(0, index + 1).join("/"));

    // The folders ----------------------------------------------------------------------------------------------------
    /* The error, when the folder cannot be read. */
    async function read(folder) {
      const from = place;
      let failed = null;
      try {
        from.rows.set(folder, await ask("files", { path: folder, rows: from.most.get(folder) || ROWS }));
        if (!folder) from.error = "";
      } catch (error) {
        failed = error;
        from.rows.delete(folder);
        from.open.delete(folder);
        if (!folder) from.error = error.message;
      }
      if (place === from) drawList();
      return failed;
    }
    /* Every open folder anew: at the button's press, when the tab is looked at again and when the agent made a file or took one away. */
    const readAll = () => {
      place.at = performance.now();
      place.open.add("");
      return Promise.all([...place.open].map((folder) => read(folder)));
    };
    const changed = (path) => changesOf()?.find((file) => file.path === path);
    function row(one, level, found = false) {
      const { path, directory } = one, open = directory && place.open.has(path), active = path === place.path, now = !directory && changed(path)?.status;
      const folder = found && path.includes("/") ? `<small class="file-dir"><bdi>${escape(path.slice(0, path.lastIndexOf("/")))}</bdi></small>` : "";
      return `<button type="button" class="files-row${active ? " active" : ""}${found ? " found" : ""}" data-action="${directory ? "files-folder" : "files-file"}" data-path="${escape(path)}"${directory ? ' data-folder="1"' : ""}` +
        `${one.locked ? ` data-lock="${escape(JSON.stringify(one.locked))}"` : ""} title="${escape(path)}" style="--level:${level - 1}" role="${found ? "option" : "treeitem"}"${found ? "" : ` aria-level="${level}"`}` +
        `${directory ? ` aria-expanded="${open}"` : ""} aria-selected="${active}" tabindex="-1">${found ? "" : `<i class="files-turn">${directory ? icon("chevron-right") : ""}</i>`}` +
        `${icon(directory ? "folder" : look.iconOf(path))}<span class="filename"><b>${escape(one.name)}</b>${folder}</span>${locks.badge(one.locked, directory)}` +
        `${now ? `<b class="file-status" title="${escape(t("changes"))}">${escape(now)}</b>` : ""}${one.size === undefined ? "" : `<small class="files-size">${escape(fileSize(one.size))}</small>`}</button>`;
    }
    function rows(folder = "", level = 1) {
      return (place.rows.get(folder) || []).map((one) => one.more
        ? `<button type="button" class="files-row files-more" data-action="files-more" data-path="${escape(folder)}" style="--level:${level - 1}" role="treeitem" aria-level="${level}" tabindex="-1"><i class="files-turn"></i>${icon("more")}<span class="filename">${escape(filled("filesMore", { count: Math.min(one.more, MORE) }))}</span></button>`
        : row(one, level) + (one.directory && place.open.has(one.path) ? rows(one.path, level + 1) : "")).join("");
    }
    function drawList() {
      const list = root?.querySelector(".files-list");
      if (!list) return;
      const { found } = place, there = place.rows.get("");
      list.setAttribute("role", found?.files.length ? "listbox" : !found && there?.length && !place.error ? "tree" : "status");
      setMarkup(list, place.error ? panelEmpty("info", t("error"), place.error)
        : found ? found.files.map((one) => row(one, 1, true)).join("") + (found.more ? `<p class="files-note">${escape(filled("filesFindMore", { count: found.files.length }))}</p>` : "") ||
            `<div class="sidebar-empty">${escape(t("filesFindNone"))}</div>`
          : !there ? `<div class="sidebar-empty">${escape(t("loading"))}</div>` : rows() || `<div class="sidebar-empty">${escape(t("noFile"))}</div>`);
      const all = [...list.querySelectorAll(".files-row")];
      if (!all.includes(document.activeElement)) reach(all.find((one) => one.matches(".active")) || all[0], all);
    }
    /* One row of the list is on the way of the Tab key; the arrows go from it. */
    function reach(one, all = [...root.querySelectorAll(".files-row")]) {
      for (const node of all) if (node.tabIndex !== (node === one ? 0 : -1)) node.tabIndex = node === one ? 0 : -1;
    }

    // The file -------------------------------------------------------------------------------------------------------
    function drawFile() {
      const box = root?.querySelector(".files-file");
      if (!box) return;
      const { path, file } = place, change = path && changed(path), name = path.slice(path.lastIndexOf("/") + 1);
      const button = (action, ic, label) => `<button type="button" class="icon-button small" data-action="${action}" data-path="${escape(path)}" title="${escape(t(label))}" aria-label="${escape(t(label))}">${icon(ic)}</button>`;
      const draw = () => setMarkup(box, !path ? panelEmpty("files", t("changesPickFile"), t("filesPickHelp"))
        : `<header class="changes-page-path files-path"><strong title="${escape(path)}"><bdi>${escape(path.slice(0, path.length - name.length))}<b>${escape(name)}</b></bdi></strong>` +
          (file?.size === undefined ? "" : `<span class="files-facts">${escape(fileSize(file.size))}</span>`) + `<span class="files-acts">${file ? look.switcher(file) : ""}` +
          (change ? `<button type="button" class="btn small" data-action="changes-tab-open" data-scope="session" data-path="${escape(path)}">${icon("diff")}<span>${escape(t("changes"))}</span></button>` : "") +
          button("attach-path", "plus", "attachToMessage") + button("copy-path", "copy", "pathCopy") + (state.current ? button("reveal-path", "folder", "openFolder") : "") + `</span></header>` +
          (!file ? `<div class="sidebar-empty">${escape(t("loading"))}</div>` : file.error ? panelEmpty("info", t("error"), file.error) : look.body(file)));
      if (file && box.shows === path) look.again(box, draw);
      else draw();
      box.shows = file ? path : "";
      look.settle(box);
      if (file && place.line) toLine(box);
    }
    function toLine(box) {
      const line = look.lineOf(box, place.line);
      place.line = 0;
      if (!line) return;
      line.scrollIntoView({ block: "center" });
      line.classList.add("line-flash");
      setTimeout(() => line.classList.remove("line-flash"), 2400);
    }
    /* again: the open file has changed; it stays as it is until the new one is here. */
    async function openFile(path, line = 0, again = false) {
      const from = place, turn = ++from.turn;
      if (!again) Object.assign(from, { path, file: null, line: Number(line) || 0 });
      from.sign = signOf(path);
      if (!again) {
        drawList();
        drawFile();
        root.querySelector(".files-file")?.scrollTo(0, 0);
      }
      let file;
      try {
        file = { ...await ask("read_file", { path }), whole: true };
      } catch (error) {
        file = { path, error: error.message };
      }
      if (from.turn !== turn) return;
      from.file = file;
      if (place === from) drawFile();
    }
    const signOf = (path) => {
      const file = path && changed(path);
      return file ? [file.status, file.mark, file.new_bytes].join() : "";
    };
    /* One of the list. Found by its name: its folders are open around it when the search is over. */
    function choose(path) {
      if (place.found) for (const folder of parents(path).filter((one) => !place.open.has(one))) {
        place.open.add(folder);
        read(folder);
      }
      return openFile(path);
    }
    /* A file by its path, from a link or from another place of the app: its folders open around it. */
    async function show(path, line = 0) {
      mount(root);
      if (!place) return;
      Object.assign(place, { found: null, words: "" });
      const field = root.querySelector(".files-find");
      if (field) field.value = "";
      const above = parents(path).filter((folder) => !place.open.has(folder) || !place.rows.has(folder));
      for (const folder of above) place.open.add(folder);
      const opened = openFile(path, line);
      await Promise.all(above.map((folder) => read(folder)));
      root.querySelector(".files-row.active")?.scrollIntoView({ block: "nearest" });
      await opened;
    }

    // The search -----------------------------------------------------------------------------------------------------
    function search(words) {
      clearTimeout(typing);
      place.words = words;
      if (!words.trim()) {
        place.found = null;
        return drawList();
      }
      const from = place;
      typing = setTimeout(async () => {
        const found = await ask("find_files", { words }).catch((error) => ({ files: [], error: error.message }));
        if (from.words !== words || place !== from) return;
        from.found = found;
        drawList();
      }, 150);
    }

    // The page -------------------------------------------------------------------------------------------------------
    /* Called whenever the conversation is drawn: only what has changed is drawn anew. */
    function mount(node) {
      if (!node) return;
      const now = project(), back = !looked;
      root = node;
      looked = true;
      if (!now) {
        place = null;
        setMarkup(node, panelEmpty("folder", t("chooseFirst"), t("chooseFirstDesc")));
        return;
      }
      if (!node.querySelector(".files-page")) {
        setMarkup(node, `<div class="files-page"><aside class="files-side"><div class="files-head"><label class="files-search">${icon("search")}<input type="search" class="files-find" placeholder="${escape(t("filesFind"))}" aria-label="${escape(t("filesFind"))}" spellcheck="false" autocomplete="off"></label>` +
          `<button type="button" class="icon-button small" data-action="files-refresh" title="${escape(t("refresh"))}" aria-label="${escape(t("refresh"))}">${icon("refresh")}</button></div>` +
          `<div class="files-list" aria-label="${escape(t("files"))}"></div></aside><section class="files-file" tabindex="-1"></section></div>`);
        place = null;
      }
      if (place?.project !== now) {
        place = places.get(now) || fresh(now);
        places.set(now, place);
        look.forget(place.file);
        node.querySelector(".files-find").value = place.words;
        for (const part of node.querySelectorAll(".files-list, .files-file")) part._markup = null;
        drawList();
        drawFile();
      }
      const made = (changesOf() || []).filter((file) => file.status !== "M").map((file) => file.path + file.status).join("\n");
      if (!place.at || made !== place.made || back && performance.now() - place.at > AGAIN) {
        place.made = made;
        readAll();
      }
      if (place.file && place.sign !== signOf(place.path)) openFile(place.path, 0, true);
      else if (place.drawn !== (place.drawn = [state.settings.language, signOf(place.path), !!state.current].join())) {
        drawList();
        drawFile();
      }
    }
    const left = () => { looked = false; };

    async function handle(action, data, button) {
      if (action === "files-folder") {
        const { path } = data;
        reach(button);
        if (place.open.has(path)) place.open.delete(path);
        else {
          place.open.add(path);
          if (!place.rows.has(path)) button.setAttribute("aria-busy", "true");
          const failed = await read(path);
          if (failed) throw failed;
          return true;
        }
        drawList();
      } else if (action === "files-more") {
        place.most.set(data.path, (place.most.get(data.path) || ROWS) + MORE);
        await read(data.path);
      } else if (action === "files-file") await choose(data.path);
      else if (action === "files-refresh") {
        await readAll();
        if (place.path) await openFile(place.path, 0, true);
      } else return false;
      return true;
    }
    document.addEventListener("input", (event) => {
      if (event.target.matches?.(".files-find") && place) search(event.target.value);
    });
    /* The arrows walk the folders as they do in any file manager; a letter goes to the next name that begins with it. */
    document.addEventListener("keydown", (event) => {
      const from = event.target.closest?.(".files-row"), field = event.target.matches?.(".files-find");
      if ((!from && !field) || event.ctrlKey || event.altKey || event.metaKey || event.isComposing) return;
      const all = [...root.querySelectorAll(".files-row")], at = all.indexOf(from);
      if (field) {
        if (event.key === "Escape" && event.target.value) {
          event.target.value = "";
          search("");
        } else if (event.key === "ArrowDown" && all.length) all[0].focus();
        else if (event.key === "Enter" && place.found?.files.length) choose(place.found.files[0].path);
        else return;
        event.preventDefault();
        event.stopPropagation();
        return;
      }
      const [inward, outward] = Way.rtl() ? ["ArrowLeft", "ArrowRight"] : ["ArrowRight", "ArrowLeft"];
      const { path, folder } = from.dataset, open = from.getAttribute("aria-expanded") === "true";
      let next = { ArrowDown: all[at + 1], ArrowUp: all[at - 1] || (at === 0 && root.querySelector(".files-find")), Home: all[0], End: all.at(-1) }[event.key];
      if (event.key === inward && folder) open ? next = all[at + 1] : from.click();
      else if (event.key === outward) folder && open ? from.click() : next = all.find((one) => one.dataset.folder && one.dataset.path === path.slice(0, path.lastIndexOf("/")));
      else if (event.key.length === 1 && event.key !== " ") {
        const letter = event.key.toLowerCase();
        next = [...all.slice(at + 1), ...all.slice(0, at)].find((one) => one.querySelector("b")?.textContent.toLowerCase().startsWith(letter));
      } else if (!next && ![inward, outward, "ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) return;
      event.preventDefault();
      event.stopPropagation();
      if (!next) return;
      if (next.matches(".files-row")) reach(next, all);
      next.focus();
    });
    return { mount, left, show, handle, path: () => place?.path || "" };
  }
  return { create };
})();
