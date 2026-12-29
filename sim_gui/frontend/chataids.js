/* Small helps in the chat (Settings -> Appearance, "In the chat"), each with its own switch:
   - "Ask about this": selected text of a message goes into the message field as a quote;
   - file paths in answers are links: a click opens the file, or its changes when the chat changed it;
   - keys: Alt+Up / Alt+Down move between messages, Ctrl+Tab / Ctrl+Shift+Tab between the tabs
     above the chat (Settings -> Shortcuts can change them);
   - the tabs above the chat can be dragged to another place; their order is kept. */
window.ChatAids = (function chatAids() {
  "use strict";
  // What a path in an answer ends with: the files a project has, not words like console.log.
  // Not "log" or "env": console.log and process.env are code, not files.
  const EXTENSIONS = new Set(("py pyi pyw ipynb js mjs cjs jsx ts tsx vue svelte json jsonc md mdx txt rst html htm css scss sass less " +
    "yml yaml toml ini cfg conf lock bat cmd ps1 psm1 sh bash zsh fish c h cc cpp cxx hpp hh cs fs java kt kts scala go rs rb php " +
    "pl lua swift mm dart sql graphql proto xml xsd svg csv tsv gradle mk cmake dockerfile tf hcl " +
    "png jpg jpeg gif webp ico pdf zip").split(" "));
  const DOTFILES = new Set("env gitignore gitattributes editorconfig npmrc nvmrc prettierrc eslintrc dockerignore".split(" "));
  const PATH = /^(?:[A-Za-z]:[\\/]|~[\\/]|\.{1,2}[\\/]|[\\/])?(?:[^\s\\/:*?"<>|`]+[\\/])*[^\s\\/:*?"<>|`]+$/;

  /* "src/app.py:42" -> {path: "src/app.py", line: 42}; null when it does not look like a file. */
  function pathOf(text) {
    let value = String(text || "").trim().replace(/^["'(]+|["'),.;]+$/g, "");
    if (!value || value.length > 300 || /^[a-z]+:\/\//i.test(value) || /\s/.test(value)) return null;
    let line = 0;
    const suffix = /(?::(\d+)(?::\d+)?|#L(\d+)(?:-L?\d+)?)$/.exec(value);
    if (suffix) {
      line = Number(suffix[1] || suffix[2]) || 0;
      value = value.slice(0, suffix.index);
    }
    if (!PATH.test(value)) return null;
    const name = value.split(/[\\/]/).pop();
    const dot = name.lastIndexOf(".");
    if (dot === 0) return DOTFILES.has(name.slice(1).toLowerCase()) ? { path: value, line } : null;
    const extension = dot > 0 ? name.slice(dot + 1).toLowerCase() : "";
    const slashed = /[\\/]/.test(value);
    if (!EXTENSIONS.has(extension) && !(slashed && extension && /^[a-z0-9]{1,6}$/.test(extension))) return null;
    return { path: value, line };
  }
  const attr = (value) => String(value).replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;");

  /* Inline code that names a file, and links to a relative path, become links into the project.
     known(path): true when the file is there (or the chat changed it), false when it is not, null
     while that is asked (shown as plain code until then): a name an answer only mentions, such as
     a file on another server, is no link. */
  function linkPaths(html, known = () => true) {
    let result = html.replace(/(<pre[^>]*>)?<code>([^<]{1,300})<\/code>/g, (whole, pre, inner) => {
      if (pre) return whole;
      const text = inner.replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;/g, "'");
      const found = pathOf(text);
      return found && known(found.path) ? `<code class="path-link" data-action="open-path" data-path="${attr(found.path)}" data-line="${found.line}" title="${attr(found.path)}">${inner}</code>` : whole;
    });
    result = result.replace(/<a href="([^"]+)"([^>]*)>/g, (whole, href, rest) => {
      const raw = href.replace(/&amp;/g, "&");
      if (/^(https?:|mailto:|#)/i.test(raw)) return whole;
      // A stray "%" (reports/50%.md) is no escape: the link stays as written instead of the whole
      // answer failing to draw.
      let decoded = raw.replace(/^file:\/\/\/?/i, "");
      try {
        decoded = decodeURIComponent(decoded);
      } catch {}
      const found = pathOf(decoded);
      return found && known(found.path) ? `<a href="#" class="path-link" data-action="open-path" data-path="${attr(found.path)}" data-line="${found.line}"${rest}>` : whole;
    });
    return result;
  }

  /* A button over the text that is selected, or under it where there is no room above. */
  function over(button, selected) {
    button.hidden = false;
    const width = button.offsetWidth || 150, height = button.offsetHeight || 30;
    // In the page's pixels, whatever the interface's scale (UiZoom).
    const page = window.UiZoom.page, rect = { top: page(selected.top), bottom: page(selected.bottom), left: page(selected.left), width: page(selected.width) };
    const top = rect.top - height - 8 > 8 ? rect.top - height - 8 : rect.bottom + 8;
    button.style.top = Math.round(top) + "px";
    button.style.left = Math.round(Math.max(8, Math.min(page(innerWidth) - width - 8, rect.left + rect.width / 2 - width / 2))) + "px";
  }

  return { pathOf, linkPaths, over, create(host) {
    const { state, t, escape, icon, outOfCode } = host;
    const $ = (selector) => document.querySelector(selector);
    const on = (key) => state.settings[key] !== false;

    /* -- Ask about this, or keep it in the notes (notes.js) ------------------------------------------ */
    let quoteButtons = null;
    function selectedQuote() {
      const selection = getSelection();
      if (!selection || selection.isCollapsed || !selection.rangeCount) return null;
      const range = selection.getRangeAt(0);
      const start = range.startContainer.nodeType === 1 ? range.startContainer : range.startContainer.parentElement;
      const message = start?.closest?.("#messages .message, #split-pane .message");
      const end = range.endContainer.nodeType === 1 ? range.endContainer : range.endContainer.parentElement;
      if (!message || !message.contains(end)) return null;
      const text = String(selection).trim(), beside = message.closest("#split-pane") && state.split?.kind === "chat";
      return text ? { text, rect: range.getBoundingClientRect(), message: message.dataset.message || "", chat: (beside ? state.split.id : state.current?.id) || "" } : null;
    }
    function hideQuote() {
      if (quoteButtons) quoteButtons.hidden = true;
    }
    function showQuote() {
      // Not over a dialog: the selection behind it is not what the reader is looking at.
      if (!on("quote_selection") || $("#modal-root")?.children.length) return hideQuote();
      const found = selectedQuote();
      if (!found || !found.rect.width) return hideQuote();
      if (!quoteButtons) {
        quoteButtons = document.createElement("div");
        quoteButtons.className = "quote-pair";
        document.body.append(quoteButtons);
        // A press on them must not clear the selection before the click reads it.
        quoteButtons.addEventListener("mousedown", (event) => event.preventDefault());
      }
      quoteButtons.innerHTML = [["quote-ask", "quote", "quoteAsk"], ["note-keep", "note", "noteAdd"]].map(([action, ic, words]) =>
        `<button type="button" class="${action}" data-action="${action}">${icon(ic)}<span>${escape(t(words))}</span></button>`).join("");
      over(quoteButtons, found.rect);
    }
    /* What is selected, or a note's own words, as a quotation in the message field. */
    function quote(own = "") {
      const text = own || selectedQuote()?.text;
      hideQuote();
      if (!text) return;
      const prompt = $("#prompt");
      if (!prompt) return;
      outOfCode();
      const block = text.split(/\r?\n/).map((line) => "> " + line).join("\n") + "\n\n";
      const before = prompt.value.slice(0, prompt.selectionStart), after = prompt.value.slice(prompt.selectionEnd);
      const lead = before && !before.endsWith("\n\n") ? (before.endsWith("\n") ? "\n" : "\n\n") : "";
      prompt.value = before + lead + block + after;
      const caret = (before + lead + block).length;
      getSelection().removeAllRanges();
      prompt.focus();
      prompt.setSelectionRange(caret, caret);
      prompt.dispatchEvent(new Event("input", { bubbles: true }));
    }
    let pending = 0;
    document.addEventListener("selectionchange", () => {
      clearTimeout(pending);
      pending = setTimeout(showQuote, 120);
    });
    document.addEventListener("scroll", hideQuote, true);
    document.addEventListener("pointerdown", (event) => {
      if (quoteButtons && !quoteButtons.hidden && !quoteButtons.contains(event.target)) hideQuote();
    }, true);

    /* -- Paths ----------------------------------------------------------------------------------- */
    function relative(path) {
      const project = String(state.current?.project || "").replace(/[\\/]+$/, "");
      const value = String(path || "").replace(/^\.[\\/]/, "");
      if (project && value.toLowerCase().replace(/\\/g, "/").startsWith(project.toLowerCase().replace(/\\/g, "/") + "/"))
        return value.slice(project.length + 1);
      return value;
    }
    /* Whether a path an answer names is a file of the project: asked of the app in batches, kept
       per chat folder; an answer is drawn again once the answers are in. */
    const present = new Map();
    let asking = new Set(), askTimer = 0, version = 0;
    function known(path) {
      if (changed(path)) return true;
      const project = String(state.current?.project || "");
      const key = project + "\n" + relative(path);
      if (present.has(key)) return present.get(key);
      if (state.current?.id) {
        asking.add(relative(path));
        if (!askTimer) askTimer = setTimeout(ask, 60);
      }
      return null;
    }
    function ask() {
      askTimer = 0;
      const paths = [...asking], session = state.current;
      asking = new Set();
      if (!paths.length || !session?.id) return;
      host.rpc("paths_exist", { id: session.id, paths }).then((found) => {
        for (const path of paths) present.set(String(session.project || "") + "\n" + path, !!found?.[path]);
        version += 1;
        host.redraw?.();
      }).catch(() => {});
    }

    /* The chat's change of that file, if it made one: its path as the changes list has it. */
    const lower = (path) => String(path).replace(/\\/g, "/").toLowerCase();
    function changed(path) {
      const files = state.current?.changes?.files, want = lower(relative(path));
      const rows = files?.length ? changesOf(files).get(want.slice(want.lastIndexOf("/") + 1)) || [] : [];
      return (rows.find((row) => row.name === want) || rows.find((row) => row.name.endsWith("/" + want)))?.path || null;
    }
    /* The changed files by their names without a folder: put together once for a list, as an answer
       names many files and a chat can change thousands. */
    const byName = new WeakMap();
    function changesOf(files) {
      let names = byName.get(files);
      if (names) return names;
      byName.set(files, names = new Map());
      for (const { path } of files) {
        const name = lower(path), last = name.slice(name.lastIndexOf("/") + 1), row = { name, path };
        if (names.has(last)) names.get(last).push(row);
        else names.set(last, [row]);
      }
      return names;
    }

    /* -- Keys ------------------------------------------------------------------------------------- */
    function messageAt(step) {
      const scroller = $("#conversation-scroll");
      const rows = [...document.querySelectorAll("#messages > .message")];
      if (!scroller || !rows.length) return false;
      const top = scroller.getBoundingClientRect().top + 12;
      // The message at the top of the view: the next or the previous one from there.
      let index = rows.findIndex((row) => row.getBoundingClientRect().bottom > top + 4);
      if (index < 0) index = rows.length - 1;
      const current = rows[index];
      const aligned = Math.abs(current.getBoundingClientRect().top - top) < 16;
      let target = step > 0 ? index + 1 : aligned || current.getBoundingClientRect().top > top ? index - 1 : index;
      target = Math.max(0, Math.min(rows.length - 1, target));
      const node = rows[target];
      if (step < 0) Tail.of(scroller).reaching(); // an answer being written does not pull it back
      node.scrollIntoView({ block: "start", behavior: document.documentElement.dataset.motion ? "auto" : "smooth" });
      node.classList.remove("nav-flash");
      void node.offsetWidth;
      node.classList.add("nav-flash");
      setTimeout(() => node.classList.remove("nav-flash"), 900);
      return true;
    }
    function tabAt(step) {
      const tabs = [$("#code-tab"), ...document.querySelectorAll(
        "#tabs-left .surface-tab > button:first-child, #agent-tabs .surface-tab > button:first-child, #tabs-right .surface-tab > button:first-child")]
        .filter((node) => node && node.offsetParent !== null);
      if (tabs.length < 2) return false;
      const active = tabs.findIndex((node) => node.classList.contains("active") || node.parentElement.classList.contains("active"));
      const next = tabs[((active < 0 ? 0 : active) + step + tabs.length) % tabs.length];
      next.click();
      next.focus({ preventScroll: true });
      return true;
    }
    /* A key the shortcuts list names (move between messages and tabs): true when it was used. */
    const key = (command) => on("chat_shortcuts") && move(command);
    function move(command) {
      if (!state.current) return false;
      if (command === "message-next") return messageAt(1);
      if (command === "message-previous") return messageAt(-1);
      if (command === "tab-next") return tabAt(1);
      if (command === "tab-previous") return tabAt(-1);
      return false;
    }

    /* -- Tab order --------------------------------------------------------------------------------- */
    /* Tabs of one group in the order the user dragged them to; new tabs keep their place after. */
    function ordered(tabs) {
      const order = state.settings.tab_order || [];
      if (!order.length) return tabs;
      const rank = (tab) => {
        const index = order.indexOf(tab.key);
        return index < 0 ? order.length + tabs.indexOf(tab) : index;
      };
      return [...tabs].sort((a, b) => rank(a) - rank(b));
    }
    let dragged = null;
    function zoneOf(node) {
      return node?.closest?.("#tabs-left, #agent-tabs, #tabs-right");
    }
    function bindDrag(save) {
      const zones = ["#tabs-left", "#agent-tabs", "#tabs-right"].map((selector) => $(selector)).filter(Boolean);
      for (const zone of zones) {
        for (const tab of zone.querySelectorAll(".surface-tab")) tab.draggable = on("tab_drag");
        if (zone._dragBound) continue;
        zone._dragBound = true;
        zone.addEventListener("dragstart", (event) => {
          const tab = event.target.closest?.(".surface-tab");
          if (!tab || !on("tab_drag")) return;
          dragged = tab;
          tab.classList.add("dragging");
          event.dataTransfer.effectAllowed = "move";
          event.dataTransfer.setData("text/plain", tab.dataset.tabKey || "");
        });
        zone.addEventListener("dragover", (event) => {
          if (!dragged || zoneOf(dragged) !== zone) return;
          event.preventDefault();
          const over = event.target.closest?.(".surface-tab");
          if (!over || over === dragged) return;
          const rect = over.getBoundingClientRect();
          const after = (event.clientX > rect.left + rect.width / 2) !== Way.rtl();
          zone.insertBefore(dragged, after ? over.nextSibling : over);
        });
        zone.addEventListener("drop", (event) => {
          if (!dragged || zoneOf(dragged) !== zone) return;
          event.preventDefault();
        });
        zone.addEventListener("dragend", () => {
          if (!dragged) return;
          dragged.classList.remove("dragging");
          const zone = zoneOf(dragged);
          dragged = null;
          if (!zone) return;
          const keys = [...zone.querySelectorAll(".surface-tab")].map((tab) => tab.dataset.tabKey).filter(Boolean);
          const rest = (state.settings.tab_order || []).filter((item) => !keys.includes(item));
          save([...keys, ...rest].slice(0, 200));
        });
      }
    }

    return { quote, selected: selectedQuote, hideQuote, relative, changed, key, move, ordered, bindDrag, pathOf, linkPaths, known, pathsVersion: () => version };
  } };
})();
