/* "Point" in the browser panel: the element under the pointer is outlined over the page's picture, a click puts a
   numbered mark on it with a field for what to change. Nothing is pressed on the page itself and nothing is put
   into it: what stands there is asked of the browser (engine/browser_points.py) and drawn here. The panel at the
   side and the browser's own tab are two views of one mode; the marks are the chat's (points.js). */
window.PointMode = { create(host) {
  "use strict";
  const { state, t, escape, icon, points, toast } = host;
  const MARKS = 20, ITEMS = 8, WAYS = { ArrowUp: "up", ArrowDown: "down", ArrowLeft: "left", ArrowRight: "right" };
  const QUICK_WORDS = ["pointWordColor", "pointWordText", "pointWordMove", "pointWordRemove"];
  const REFERENCE = ["role", "name", "tag", "selector", "path"];
  const mode = { on: false, editing: "", wanted: "" }; // editing, wanted: marks by id; wanted: to be opened once its page is there
  const views = new Set();
  const enabled = () => !!state.settings.point_edit;
  const drawAll = () => { for (const view of views) view.draw(); };
  const reference = (item) => Object.fromEntries(REFERENCE.map((key) => [key, item[key]]));
  const build = (tag, cls, html = "") => {
    const node = document.createElement(tag);
    node.className = cls;
    node.innerHTML = html;
    return node;
  };
  const write = (node, html) => { if (node._html !== html) node.innerHTML = node._html = html; };

  function change() {
    host.changed();
    drawAll();
  }
  function turn(on) {
    if (on && host.recording()) return toast(t("pointWhileRecording")); // a click there is a step now
    mode.on = on;
    if (!on) mode.words = "";
    if (!on) close();
    drawAll();
  }
  /* The field goes. A mark nothing was said about goes with it, unless it was left on purpose (kept). */
  function close(kept = false) {
    const mark = points.find(mode.editing);
    mode.editing = "";
    if (mark && !mark.note.trim() && !kept) points.remove(mark.id);
    if (mark) change();
  }
  async function send() {
    close(true);
    turn(false);
    await host.send();
  }

  /* One panel with the browser in it (browser.js). */
  function attach(panel) {
    const boxes = new WeakMap(); // an element -> where the last picture has it: shares of the picture, or null
    let button = null, layer = null, line = null, question = null, editor = null, watch = null;
    let hover = null, trail = [], pointer = null, looking = false, later = [], over = false, asked = [];
    let early = null; // letters typed after a click, before its field is there
    const find = (selector) => panel.root()?.querySelector(selector);
    const boxOf = (item) => (boxes.has(item) ? boxes.get(item) : item.box);
    const page = () => panel.frame()?.url || "";

    function mount() {
      button = build("button", "btn point-toggle", `${icon("cursor")}<span>${escape(t("point"))}</span>`);
      Object.assign(button, { type: "button", title: t("pointHelp"), hidden: true });
      button.setAttribute("aria-label", t("point"));
      button.addEventListener("click", () => {
        turn(!mode.on);
        if (mode.on) layer.focus({ preventScroll: true });
      });
      find(".browser-navigation").append(button);
      layer = build("div", "point-layer", `<div class="point-hover" hidden><bdi></bdi></div><span class="sr-only" role="status"></span>`);
      layer.setAttribute("role", "application");
      layer.setAttribute("aria-label", t("pointLayer"));
      find(".browser-viewport").append(layer);
      question = build("div", "point-question", `${icon("question")}<span></span>`);
      question.hidden = true;
      find(".browser-viewport").before(question);
      line = build("div", "point-line", `<div class="point-told"><span class="point-count"></span><span class="point-others"></span></div>` + (!panel.page ? "" :
        `<div class="point-all"><textarea rows="1" placeholder="${escape(t("pointGeneral"))}" aria-label="${escape(t("pointGeneral"))}"></textarea>` +
        `<button type="button" class="btn primary" data-point="send">${icon("arrow-up")}${escape(t("pointSend"))}</button></div>`));
      find(".browser-viewport").after(line);
      listen();
      watch = new ResizeObserver(place);
      watch.observe(find(".browser-image"));
      watch.observe(find(".browser-viewport"));
      views.add(view);
      draw();
    }
    function stop() {
      views.delete(view);
      watch?.disconnect();
      if (editor) close(true);
      button = layer = line = question = editor = watch = hover = pointer = null;
      trail = [];
    }

    /* Drawn over the picture ------------------------------------------------------------------------------------- */
    function draw() {
      if (!layer?.isConnected) return;
      if (!enabled()) mode.on = false;
      const frame = panel.frame(), live = enabled() && !!frame?.connected, on = live && mode.on;
      button.hidden = layer.hidden = !live;
      button.setAttribute("aria-pressed", on);
      panel.root().classList.toggle("pointing", on);
      // An action of the person's own asks to be shown a place: they have just said that they will.
      const { question: card } = state.current || {};
      if (live && card?.shown && card.on_page && mode.asked !== card.id) {
        mode.asked = card.id;
        mode.begins = true;
        return turn(true);
      }
      const asks = live && state.current?.question?.on_page ? state.current.question.message : "";
      question.hidden = !asks;
      if (question.lastChild.textContent !== asks) question.lastChild.textContent = asks;
      if (on) {
        layer.tabIndex = 0;
        if (mode.begins) layer.focus({ preventScroll: true });
        mode.begins = false;
      } else {
        layer.removeAttribute("tabindex");
        hover = null;
      }
      const marks = live ? points.here(frame.url) : [];
      if (live && mode.wanted) reach(points.find(mode.wanted));
      drawMarks(marks);
      drawEditor(live && marks.find((mark) => mark.id === mode.editing));
      drawLine(live);
      place();
    }
    function drawMarks(marks) {
      const old = new Map([...layer.querySelectorAll(".point-mark")].map((node) => [node.dataset.key, node]));
      for (const mark of marks) for (const [index, item] of mark.items.entries()) {
        const key = `${mark.id}:${index}`, node = old.get(key) || build("div", "point-mark", `<button type="button" class="point-number"></button>`);
        old.delete(key);
        node.dataset.key = key;
        node._item = item;
        node.classList.toggle("open", mark.id === mode.editing);
        const number = node.firstChild, name = `${points.number(mark)}. ${item.label}${mark.note ? ": " + mark.note : ""}`;
        number.dataset.point = mark.id;
        if (number.textContent !== String(points.number(mark))) number.textContent = points.number(mark);
        if (number.title !== name) {
          number.title = name;
          number.setAttribute("aria-label", name);
        }
        if (!node.isConnected) layer.append(node);
      }
      for (const node of old.values()) node.remove();
    }
    function put(node, box) {
      node.hidden = !box || box[0] >= 1 || box[1] >= 1 || box[0] + box[2] <= 0 || box[1] + box[3] <= 0;
      if (node.hidden) return;
      const { offsetWidth: width, offsetHeight: height } = layer;
      const left = Math.max(0, box[0] * width), top = Math.max(0, box[1] * height);
      Object.assign(node.style, { left: left + "px", top: top + "px", width: Math.min(width, (box[0] + box[2]) * width) - left + "px",
        height: Math.min(height, (box[1] + box[3]) * height) - top + "px" });
      // How much room there is on each side, up to the next words or the edge of the picture.
      const words = node._item?.room || [1, 1, 1, 1], edge = [top, height - (box[1] + box[3]) * height, left, width - (box[0] + box[2]) * width];
      const [over, under, before, after] = edge.map((space, side) => Math.min(space, words[side] * (side < 2 ? height : width)));
      const [start, end] = Way.rtl() ? [after, before] : [before, after];
      // The number stands outside where nothing is written; with no such place, in the corner where a line ends.
      node.dataset.at = start >= 27 ? "start" : end >= 27 ? "end" : over >= 25 ? "over" : under >= 25 ? "under" : "corner";
      // The name stands over the element, or under it when there is more room.
      node.classList.toggle("below", over < 26 && under > over);
    }
    /* The layer lies exactly over the picture, whatever size the panel has. */
    function place() {
      const image = find(".browser-image");
      if (!layer?.isConnected || !image || layer.hidden) return;
      Object.assign(layer.style, { left: image.offsetLeft + "px", top: image.offsetTop + "px", width: image.offsetWidth + "px", height: image.offsetHeight + "px" });
      for (const node of layer.querySelectorAll(".point-mark")) put(node, boxOf(node._item));
      const shown = layer.querySelector(".point-hover");
      shown._item = hover;
      if (hover) shown.firstChild.textContent = points.named(hover);
      // The one being written about is outlined already, and its name stands over the field.
      put(shown, hover && !editor?._mark.items.some((item) => item.path === hover.path) && boxOf(hover));
      if (editor) placeEditor();
    }
    /* By the element: under it, else over it, else at the panel's end; in a narrow panel under the whole picture. */
    function placeEditor() {
      const viewport = find(".browser-viewport"), box = boxOf(editor._mark.items.at(-1));
      const width = Math.min(344, viewport.clientWidth - 16), high = editor.offsetHeight, edge = viewport.scrollTop + viewport.clientHeight - 8;
      const { offsetLeft: x, offsetTop: y, offsetWidth: w, offsetHeight: h } = layer;
      const start = !box ? 8 : Way.rtl() ? x + (box[0] + box[2]) * w - width : x + box[0] * w;
      let top = box ? y + Math.min(1, box[1] + box[3]) * h + 12 : y + 12;
      if (w < 520 && y + h + 8 + high <= edge) top = y + h + 8;
      else if (top + high > edge) top = box && y + box[1] * h - high - 32 >= viewport.scrollTop ? y + box[1] * h - high - 32 : edge - high;
      Object.assign(editor.style, { width: width + "px", left: Math.max(8, Math.min(start, viewport.clientWidth - width - 8)) + "px", top: Math.max(viewport.scrollTop + 4, top) + "px" });
    }

    /* What to change here ---------------------------------------------------------------------------------------- */
    function drawEditor(mark) {
      if (editor && editor._mark !== mark) {
        editor.remove();
        editor = null;
      }
      if (!mark) return;
      if (editor) return void write(editor.querySelector(".point-title"), title(mark));
      if ([...views].some((other) => other !== view && other.edits(mark))) return; // it is open in the other view
      editor = build("div", "point-editor", `<div class="point-head"><span class="point-title"></span>` +
        `<button type="button" class="icon-button small" data-point="remove" title="${escape(t("pointRemoveThis"))}" aria-label="${escape(t("pointRemoveThis"))}">${icon("trash")}</button></div>` +
        `<div class="point-field"><textarea rows="1" placeholder="${escape(t("pointWhat"))}" aria-label="${escape(t("pointWhat"))}"></textarea>` +
        `<button type="button" class="point-done" data-point="done" title="${escape(t("pointDone"))}" aria-label="${escape(t("pointDone"))}">${icon("check")}</button></div>` +
        `<div class="point-quick">${QUICK_WORDS.map((key) => `<button type="button" data-point="word" data-word="${key}">${escape(t(key))}</button>`).join("")}</div>` +
        `<small>${escape(t("pointKeys"))}</small>`);
      editor._mark = mark;
      editor.setAttribute("role", "dialog");
      editor.setAttribute("aria-label", t("pointWhat"));
      write(editor.querySelector(".point-title"), title(mark));
      const field = editor.querySelector("textarea");
      field.value = mark.note;
      field.addEventListener("input", () => {
        mark.note = field.value;
        grow(field);
        placeEditor();
      });
      editor.addEventListener("keydown", (event) => {
        event.stopPropagation();
        if (event.key === "Escape") finish(false);
        else if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) send();
        else if (event.key === "Enter" && !event.shiftKey && !event.isComposing && event.target === field) finish(true);
        else return;
        event.preventDefault();
      });
      find(".browser-viewport").append(editor);
      placeEditor();
      field.focus({ preventScroll: true });
      if (early) field.setRangeText(early, field.value.length, field.value.length, "end");
      early = null;
      field.dispatchEvent(new Event("input"));
    }
    const title = (mark) => `<b class="point-number">${points.number(mark)}</b><bdi>${escape(points.names(mark))}</bdi>`;
    function finish(kept) {
      close(kept);
      layer?.focus({ preventScroll: true });
    }
    function grow(field) {
      field.style.height = "auto";
      field.style.height = Math.min(field.scrollHeight, 110) + "px";
    }
    function open(mark) {
      if (mode.editing !== mark.id) close();
      mode.wanted = "";
      mode.editing = mark.id;
      change();
    }
    /* A mark on this element: a new one, the one that is there already, or (add) one more element for the last mark. */
    function choose(found, add) {
      const own = points.here(found.url), same = (item) => item.path === found.path;
      const there = own.find((mark) => mark.items.some(same)), last = add && (points.find(mode.editing) || own.at(-1));
      if (last && there === last && last.items.length > 1) last.items = last.items.filter((item) => !same(item));
      if (there) return open(there);
      if (last ? last.items.length >= ITEMS : state.points.length >= MARKS) return toast(t(last ? "pointTooManyItems" : "pointTooMany"), true);
      const item = { ...found, label: points.named(found) };
      points.describe(item, panel.call("point_pick", { place: reference(found) }));
      if (last) {
        last.items.push(item);
        return open(last);
      }
      close();
      const mark = { id: crypto.randomUUID(), url: found.url, title: found.title, note: "", items: [item] };
      state.points = [...state.points, mark];
      open(mark);
    }
    /* A mark chosen at the message field, whose page may be another one. */
    function reach(mark) {
      if (mark && !points.here(page()).includes(mark)) {
        if (mode.going !== mark.id) {
          mode.going = mark.id;
          go(mark.url);
        }
        return;
      }
      mode.wanted = mode.going = "";
      if (!mark) return;
      mode.editing = mark.id;
    }
    function go(url) {
      if (panel.locked()) {
        mode.wanted = mode.going = "";
        toast(t("pointBusy"));
      } else panel.enqueue("navigate", { url });
    }

    /* Under the picture ------------------------------------------------------------------------------------------- */
    function drawLine(live) {
      const any = state.points.length > 0;
      line.hidden = !live || (!mode.on && !any);
      if (line.hidden) return;
      write(line.querySelector(".point-count"), escape(any ? points.count() : mode.words || t("pointHint")));
      write(line.querySelector(".point-others"), points.elsewhere(page()).map(([url, count]) =>
        `<button type="button" class="link-button" data-point="go" data-url="${escape(url)}">${escape(t("pointElsewhere").replace("{count}", count).replace("{page}", () => Way.apart(points.pageName(url))))}</button>`).join(""));
      const all = line.querySelector(".point-all"), field = all?.firstChild;
      if (!all) return;
      all.hidden = !any;
      if (document.activeElement !== field && field.value !== host.prompt().value) {
        field.value = host.prompt().value;
        grow(field);
      }
    }

    /* The pointer and the keys --------------------------------------------------------------------------------------- */
    const spot = (event) => {
      const box = layer.getBoundingClientRect();
      return { x: (event.clientX - box.left) / box.width, y: (event.clientY - box.top) / box.height };
    };
    /* One question at a time on its way; the next one asks about the newest place, and a key pressed meanwhile waits for
       the answer: it is about what will be outlined, not about what was. */
    const after = (action) => (looking ? void later.push(action) : action());
    function free() {
      looking = false;
      if (!layer || !mode.on) later = [];
      while (later.length && !looking) later.shift()();
      if (!looking && pointer) look(pointer);
    }
    async function look(point) {
      pointer = point;
      if (looking) return;
      looking = true;
      while (pointer) {
        const at = pointer;
        pointer = null;
        const found = await panel.call("point_look", at).catch(() => null);
        if (!layer) break;
        if (pointer || !over) continue;
        hover = found;
        trail = [];
        place();
      }
      free();
    }
    async function step(way) {
      looking = true;
      try {
        if (!hover) hover = await panel.call("point_look", { x: 0.5, y: 0.35 });
        else if (way === "down" && trail.length) hover = trail.pop();
        else {
          const from = hover, found = await panel.call("point_step", { place: reference(from), way, still: panel.locked() });
          if (!found || found.path === from.path) return;
          trail = way === "up" ? [...trail, from] : [];
          hover = found;
        }
        if (!layer) return;
        place();
        layer.querySelector("[role=status]").textContent = hover ? points.named(hover) : "";
      } catch (error) {
        panel.status(error.message);
      } finally {
        free();
      }
    }
    function listen() {
      const image = find(".browser-image");
      layer.addEventListener("pointermove", (event) => {
        over = event.target === layer;
        if (over && mode.on) look(spot(event));
      });
      layer.addEventListener("pointerleave", () => {
        over = false;
        pointer = hover = null;
        place();
      });
      layer.addEventListener("click", async (event) => {
        if (event.target !== layer || !mode.on) return;
        if (event.ctrlKey || event.metaKey) {
          // Meant for the site: the picture takes it as if the layer were not there.
          if (panel.locked()) panel.status(t("browserAgentDrivingStatus"));
          image.dispatchEvent(new MouseEvent("click", { bubbles: true, clientX: event.clientX, clientY: event.clientY, detail: 1 }));
          return void layer.focus({ preventScroll: true });
        }
        const at = spot(event), add = event.shiftKey;
        if (!add) close();
        later = [];
        early = "";
        try {
          const found = await panel.call("point_look", at);
          if (found && layer) choose(found, add);
        } catch (error) {
          panel.status(error.message);
        } finally {
          early = null;
        }
      });
      layer.addEventListener("wheel", (event) => {
        if (!mode.on) return;
        hover = null;
        if (!image.dispatchEvent(new WheelEvent("wheel", event))) event.preventDefault();
      }, { passive: false });
      layer.addEventListener("keydown", (event) => {
        if (event.target !== layer || event.ctrlKey || event.altKey || event.metaKey) return;
        if (early !== null && event.key.length === 1) {
          early += event.key;
          event.preventDefault();
          return void event.stopPropagation();
        }
        const page = { PageDown: 0.8, PageUp: -0.8 }[event.key];
        if (WAYS[event.key]) { if (!looking || !event.repeat) after(() => step(WAYS[event.key])); } // held down, it goes as fast as the answers come
        else if (event.key === "Enter") {
          if (looking) early = "";
          after(() => {
            if (hover) choose(hover, event.shiftKey);
            early = null;
          });
        }
        else if (page) { if (!panel.locked()) panel.enqueue("scroll", { x: 10, y: 10, dx: 0, dy: page * panel.frame().height }); }
        else if (event.key === "Escape") {
          turn(false);
          button.focus();
        } else return;
        event.preventDefault();
        event.stopPropagation();
      });
      panel.root().addEventListener("click", ({ target }) => {
        const pressed = target.closest("[data-point]"), action = pressed?.dataset.point;
        if (!pressed) return;
        if (action === "send") send();
        else if (action === "done") finish(true);
        else if (action === "go") go(pressed.dataset.url);
        else if (action === "remove") {
          points.remove(mode.editing);
          finish(false);
          change();
        } else if (action === "word") {
          const field = editor.querySelector("textarea"), word = t.plain(pressed.dataset.word), own = field.value.trimEnd();
          field.value = own ? `${own}, ${word.toLocaleLowerCase()} ` : word + " ";
          field.dispatchEvent(new Event("input"));
          field.focus();
        } else if (points.find(action)) open(points.find(action));
      });
      const all = line.querySelector("textarea");
      all?.addEventListener("input", () => {
        const prompt = host.prompt();
        prompt.value = all.value;
        prompt.dispatchEvent(new Event("input", { bubbles: true }));
        grow(all);
      });
      all?.addEventListener("keydown", (event) => {
        event.stopPropagation();
        if (event.key !== "Enter" || event.shiftKey || event.isComposing) return;
        event.preventDefault();
        send();
      });
    }

    const view = {
      mount, stop, draw,
      live: () => !!layer?.isConnected,
      edits: (mark) => editor?._mark === mark,
      /* What the next picture should tell the place of. */
      asks() {
        asked = enabled() && layer ? [...points.here(page()).flatMap((mark) => mark.items), ...(mode.on && hover ? [hover] : [])] : [];
        return asked.length ? { places: asked.map(reference) } : {};
      },
      seen(frame) {
        if (frame.places?.length === asked.length) asked.forEach((item, index) => boxes.set(item, frame.places[index]));
        draw();
      },
    };
    return view;
  }

  return { attach, draw: drawAll, off: () => turn(false),
    /* The agent asks to be shown a place: straight to the page, ready to point. */
    /* words: what is to be shown, when it is not something to mend. */
    start(words = "") {
      mode.words = words;
      if (![...views].some((view) => view.live())) host.openPage();
      mode.begins = true;
      turn(true);
    },
    /* From the message field: the mark's page, and its field open on it. */
    show(id) {
      if (!state.current?.browser_connected) return toast(t("pointBrowserClosed"));
      mode.wanted = id;
      if (![...views].some((view) => view.live())) host.openPage();
      drawAll();
    } };
} };
