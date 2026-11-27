/* What each turn's time went on: a built-in extension with a tab of its own.

   The app records every turn of the chat: each call to the model (waiting for it, reading the
   prompt, reasoning, writing), each tool, each wait for the user (an approval, a question) and
   each subagent's run. This block draws a turn as lanes over time, with totals for each kind of
   work and how much of the prompts the server had in its cache. It sees only the turns' timing
   and the chat's status; it cannot do anything in the app. */
(() => {
  "use strict";
  const TEXTS = {
    ru: {
      title: "Хронология хода", empty: "Хронология появится после первого хода в этом чате.",
      running: "идёт", finished: "завершён в {time}", turns: "Ходы", total: "Всего",
      queue: "Ожидание модели", slot: "Кэш чата с диска сервера", prompt: "Чтение промпта", think: "Размышление", write: "Генерация",
      tool: "Инструменты", approval: "Ожидание подтверждения", question: "Ожидание ответа", run: "Субагенты",
      other: "Прочее (движок, приложение)", lane_model: "Модель", lane_tools: "Инструменты", lane_you: "Ты",
      share: "{share} хода", cacheTitle: "Кэш сервера", cacheShare: "{share} из кэша", cacheLine: "из кэша {cached} · заново {fresh}",
      cacheNone: "Сервер не сообщает, что взял из кэша.", calls: "запросов к модели: {count}",
      start: "начало +{at}", length: "длительность {length}", stopped: "размышление прервано",
      failed: "ошибка", fit: "По ширине", zoomIn: "Крупнее", zoomOut: "Мельче", follow: "Следить за текущим",
      cause_first: "первый запрос движка", cause_model: "сменилась модель", cause_tools: "изменились инструменты",
      cause_system: "изменился системный промпт", cause_history: "изменилась история (сжатие или правка)",
      cause_slot: "сменился слот сервера", cause_evicted: "сервер потерял кэш (другой чат, субагент или перезапуск)",
      lost: "потеряно из кэша {lost}: {cause}", noSpans: "В этом ходе ещё ничего не произошло.",
      seconds: "с", minutes: "мин", hours: "ч",
      slotSaved: "сохранено на диск сервера: {count}", slotRestored: "загружено с диска сервера: {count}",
    },
    en: {
      title: "Turn timeline", empty: "The timeline appears after the first turn of this chat.",
      running: "running", finished: "finished at {time}", turns: "Turns", total: "Total",
      queue: "Waiting for the model", slot: "Chat cache on the server's disk", prompt: "Reading the prompt", think: "Reasoning", write: "Writing",
      tool: "Tools", approval: "Waiting for approval", question: "Waiting for an answer", run: "Subagents",
      other: "Other (engine, app)", lane_model: "Model", lane_tools: "Tools", lane_you: "You",
      share: "{share} of the turn", cacheTitle: "Server cache", cacheShare: "{share} from cache", cacheLine: "from cache {cached} · read anew {fresh}",
      cacheNone: "The server does not say what it took from its cache.", calls: "model calls: {count}",
      start: "starts at +{at}", length: "takes {length}", stopped: "reasoning stopped",
      failed: "failed", fit: "Fit", zoomIn: "Zoom in", zoomOut: "Zoom out", follow: "Follow the current turn",
      cause_first: "the engine's first request", cause_model: "the model changed", cause_tools: "the tools changed",
      cause_system: "the system prompt changed", cause_history: "the history changed (compaction or an edit)",
      cause_slot: "the server slot changed", cause_evicted: "the server lost the cache (another chat, a subagent or a restart)",
      lost: "lost from the cache {lost}: {cause}", noSpans: "Nothing has happened in this turn yet.",
      seconds: "s", minutes: "min", hours: "h",
      slotSaved: "saved to the server's disk: {count}", slotRestored: "loaded back from the server's disk: {count}",
    },
  };
  // In the order of a turn's work; "run" is a subagent's whole run.
  const KINDS = ["queue", "slot", "prompt", "think", "write", "tool", "approval", "question", "run"];
  const LABEL_WIDTH = 132, ROW = 24, ROW_GAP = 4, MIN_TICK = 76;
  const TICKS = [0.1, 0.25, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200];

  const view = { turns: [], selected: null, zoom: 1, status: "", tip: null };
  const text = (key) => (TEXTS[Workroom.language] || TEXTS.en)[key] ?? TEXTS.en[key] ?? key;
  const fill = (key, values) => Object.entries(values).reduce((line, [name, value]) => line.replace("{" + name + "}", value), text(key));
  const number = (value, digits = 0) => {
    try {
      return new Intl.NumberFormat(Workroom.language, { maximumFractionDigits: digits }).format(value);
    } catch {
      return String(value);
    }
  };
  const short = (value) => {
    const amount = Number(value) || 0;
    if (amount >= 1e6) return number(Math.round(amount / 1e5) / 10, 1) + "M";
    if (amount >= 1000) return number(Math.round(amount / 100) / 10, 1) + "K";
    return number(amount);
  };
  function length(seconds) {
    const value = Math.max(0, seconds);
    if (value < 10) return number(value, 1) + " " + text("seconds");
    if (value < 60) return number(Math.round(value)) + " " + text("seconds");
    if (value < 3600) {
      const minutes = Math.floor(value / 60), rest = Math.round(value % 60);
      return minutes + " " + text("minutes") + (rest ? " " + rest + " " + text("seconds") : "");
    }
    const hours = Math.floor(value / 3600), minutes = Math.round((value % 3600) / 60);
    return hours + " " + text("hours") + (minutes ? " " + minutes + " " + text("minutes") : "");
  }
  function offset(seconds) {
    const value = Math.max(0, seconds);
    if (value < 60) return number(value, value < 10 ? 1 : 0) + " " + text("seconds");
    return Math.floor(value / 60) + ":" + String(Math.floor(value % 60)).padStart(2, "0");
  }
  function clock(seconds) {
    try {
      return new Intl.DateTimeFormat(Workroom.language, { hour: "2-digit", minute: "2-digit" }).format(new Date(seconds * 1000));
    } catch {
      return "";
    }
  }
  function node(tag, className, content) {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (content !== undefined && content !== null) element.textContent = String(content);
    return element;
  }

  // A turn's times -------------------------------------------------------------------------------
  const now = () => Date.now() / 1000;
  const endOf = (turn) => turn.ended || now();
  const spanEnd = (span, turn) => span.end || (turn.ended || now());
  /* Time covered by spans, counted once where they overlap (parallel tools are one stretch). */
  function covered(spans, turn) {
    const rows = spans.map((span) => [span.start, spanEnd(span, turn)]).filter(([a, b]) => b > a).sort((a, b) => a[0] - b[0]);
    let total = 0, from = null, to = null;
    for (const [a, b] of rows) {
      if (from === null || a > to) {
        if (from !== null) total += to - from;
        from = a;
        to = b;
      } else to = Math.max(to, b);
    }
    return from === null ? total : total + (to - from);
  }
  function totals(turn) {
    const spans = turn.spans || [];
    const result = {};
    for (const kind of KINDS) result[kind] = covered(spans.filter((span) => span.kind === kind), turn);
    result.other = Math.max(0, endOf(turn) - turn.started - covered(spans, turn));
    return result;
  }
  function cache(turn) {
    const calls = (turn.spans || []).filter((span) => span.kind === "prompt" && span.lane === "model");
    const known = calls.filter((span) => span.cached !== undefined || span.fresh !== undefined);
    return { calls: calls.length, known: known.length, cached: known.reduce((sum, span) => sum + (span.cached || 0), 0),
      fresh: known.reduce((sum, span) => sum + (span.fresh || 0), 0) };
  }

  // Drawing --------------------------------------------------------------------------------------
  let root = null;
  function render() {
    if (!root) {
      root = node("div", "tl");
      document.body.append(root);
      view.tip = node("div", "tl-tip");
      view.tip.hidden = true;
      document.body.append(view.tip);
    }
    const turns = [...view.turns].sort((a, b) => b.started - a.started);
    if (!turns.length) {
      root.replaceChildren(node("h1", "tl-title", text("title")), node("p", "tl-empty", text("empty")));
      return;
    }
    const turn = turns.find((row) => row.id === view.selected) || turns[0];
    root.replaceChildren(head(turn), picker(turns, turn), summary(turn), chart(turn));
  }

  function head(turn) {
    const box = node("header", "tl-head");
    const left = node("div", "tl-head-text");
    left.append(node("h1", "tl-title", text("title")));
    if (turn.title) left.append(node("p", "tl-sub", turn.title));
    const right = node("div", "tl-total");
    right.append(node("strong", "", length(endOf(turn) - turn.started)));
    const state = node("span", turn.ended ? "" : "tl-live", turn.ended ? fill("finished", { time: clock(turn.ended) }) : text("running"));
    right.append(state);
    box.append(left, right);
    return box;
  }

  function picker(turns, current) {
    const box = node("nav", "tl-turns");
    box.setAttribute("aria-label", text("turns"));
    for (const turn of turns) {
      const button = node("button", "tl-turn" + (turn.id === current.id ? " on" : "") + (turn.ended ? "" : " live"));
      button.type = "button";
      button.title = turn.title || "";
      const top = node("span", "tl-turn-top");
      top.append(node("b", "", clock(turn.started)), node("span", "", length(endOf(turn) - turn.started)));
      const bar = node("span", "tl-mini");
      const sums = totals(turn), whole = Math.max(0.001, endOf(turn) - turn.started);
      for (const kind of [...KINDS, "other"]) {
        if (sums[kind] <= 0) continue;
        const piece = node("i", "k-" + kind);
        piece.style.flexGrow = String(sums[kind] / whole);
        bar.append(piece);
      }
      button.append(top, bar);
      button.addEventListener("click", () => {
        view.selected = turn.id === current.id && turn === turns[0] ? null : turn.id;
        render();
      });
      box.append(button);
    }
    return box;
  }

  function summary(turn) {
    const box = node("section", "tl-cards");
    const sums = totals(turn), whole = Math.max(0.001, endOf(turn) - turn.started);
    for (const kind of [...KINDS, "other"]) {
      if (sums[kind] < 0.05) continue;
      const card = node("div", "tl-card");
      const name = node("div", "tl-card-name");
      name.append(node("i", "tl-dot k-" + kind), node("span", "", text(kind)));
      const share = Math.round((100 * sums[kind]) / whole);
      const bar = node("div", "tl-card-bar");
      const fillBar = node("i", "k-" + kind);
      fillBar.style.width = Math.min(100, (100 * sums[kind]) / whole) + "%";
      bar.append(fillBar);
      card.append(name, node("strong", "tl-card-time", length(sums[kind])), node("small", "", fill("share", { share: share + "%" })), bar);
      box.append(card);
    }
    const info = cache(turn);
    const card = node("div", "tl-card tl-cache");
    const name = node("div", "tl-card-name");
    name.append(node("i", "tl-dot k-prompt"), node("span", "", text("cacheTitle")));
    card.append(name);
    if (info.known) {
      // The share of the prompts' tokens the server took from its cache, over the turn's calls.
      const share = Math.round((100 * info.cached) / Math.max(1, info.cached + info.fresh));
      card.append(node("strong", "tl-card-time", fill("cacheShare", { share: share + "%" })),
        node("small", "", fill("cacheLine", { cached: short(info.cached), fresh: short(info.fresh) })));
      const bar = node("div", "tl-card-bar tl-cache-bar");
      const hit = node("i", "k-cached"), miss = node("i", "k-prompt");
      const all = Math.max(1, info.cached + info.fresh);
      hit.style.width = (100 * info.cached) / all + "%";
      miss.style.width = (100 * info.fresh) / all + "%";
      bar.append(hit, miss);
      card.append(bar);
    } else card.append(node("small", "", info.calls ? text("cacheNone") : fill("calls", { count: 0 })));
    if (info.calls) card.append(node("small", "tl-muted", fill("calls", { count: info.calls })));
    box.append(card);
    return box;
  }

  /* Lanes in a fixed order: the model, tools, the user, then each subagent as it first appears. */
  function lanes(turn) {
    const order = ["model", "tools", "you"], names = {};
    for (const span of turn.spans || []) {
      if (!order.includes(span.lane)) order.push(span.lane);
      if (span.kind === "run" && span.label) names[span.lane] = span.label;
    }
    return order.filter((lane) => lane === "model" || (turn.spans || []).some((span) => span.lane === lane))
      .map((lane) => ({ lane, agent: lane.startsWith("agent:"),
        name: names[lane] || (["model", "tools", "you"].includes(lane) ? text("lane_" + lane) : lane.replace(/^agent:/, "")) }));
  }
  /* Overlapping spans of one lane (parallel tools) go on rows of their own. */
  function rows(spans, turn) {
    const ends = [], placed = [];
    for (const span of [...spans].sort((a, b) => a.start - b.start)) {
      let row = ends.findIndex((end) => end <= span.start + 0.001);
      if (row < 0) {
        row = ends.length;
        ends.push(0);
      }
      ends[row] = spanEnd(span, turn);
      placed.push([span, row]);
    }
    return { placed, count: Math.max(1, ends.length) };
  }

  function chart(turn) {
    const box = node("section", "tl-chart");
    const tools = node("div", "tl-chart-tools");
    const legend = node("div", "tl-legend");
    const present = new Set((turn.spans || []).map((span) => span.kind));
    for (const kind of KINDS)
      if (present.has(kind)) {
        const item = node("span", "tl-legend-item");
        item.append(node("i", "tl-dot k-" + kind), node("span", "", text(kind)));
        legend.append(item);
      }
    const zoom = node("div", "tl-zoom");
    for (const [label, title, change] of [["−", "zoomOut", 0.5], [text("fit"), "fit", 0], ["+", "zoomIn", 2]]) {
      const button = node("button", "", label);
      button.type = "button";
      button.title = text(title);
      button.addEventListener("click", () => {
        view.zoom = change ? Math.min(64, Math.max(1, view.zoom * change)) : 1;
        render();
      });
      zoom.append(button);
    }
    tools.append(legend, zoom);
    box.append(tools);
    if (!(turn.spans || []).length) {
      box.append(node("p", "tl-empty", text("noSpans")));
      return box;
    }

    const start = turn.started, finish = endOf(turn), whole = Math.max(0.5, finish - start);
    const available = Math.max(240, (document.documentElement.clientWidth || 800) - 40 - LABEL_WIDTH);
    const width = available * view.zoom;
    const scale = width / whole;
    const step = TICKS.find((value) => value * scale >= MIN_TICK) || TICKS[TICKS.length - 1];

    const body = node("div", "tl-body");
    const names = node("div", "tl-names");
    const scroller = node("div", "tl-scroll");
    const plot = node("div", "tl-plot");
    plot.style.width = width + "px";
    const axis = node("div", "tl-axis");
    for (let at = 0; at <= whole + 0.0001; at += step) {
      const tick = node("span", "tl-tick", offset(at));
      tick.style.left = at * scale + "px";
      axis.append(tick);
    }
    plot.append(axis);
    names.append(node("div", "tl-axis-gap"));

    for (const lane of lanes(turn)) {
      const spans = (turn.spans || []).filter((span) => span.lane === lane.lane);
      const { placed, count } = rows(spans, turn);
      const height = count * ROW + (count - 1) * ROW_GAP + 12;
      const label = node("div", "tl-name" + (lane.agent ? " agent" : ""), lane.name);
      label.style.height = height + "px";
      label.title = lane.name;
      names.append(label);
      const track = node("div", "tl-lane");
      track.style.height = height + "px";
      for (let at = step; at < whole; at += step) {
        const line = node("i", "tl-grid");
        line.style.left = at * scale + "px";
        track.append(line);
      }
      for (const [span, row] of placed) {
        const left = (span.start - start) * scale;
        const size = Math.max(3, (spanEnd(span, turn) - span.start) * scale);
        const bar = node("div", "tl-span k-" + span.kind + (span.end ? "" : " open") + (span.stopped ? " stopped" : "") + (span.failed ? " failed" : ""));
        bar.style.left = left + "px";
        bar.style.width = size + "px";
        bar.style.top = 6 + row * (ROW + ROW_GAP) + "px";
        const caption = span.label || text(span.kind);
        if (size > 46) bar.append(node("span", "", caption));
        bar.addEventListener("mouseenter", (event) => tip(event, span, turn));
        bar.addEventListener("mousemove", (event) => move(event));
        bar.addEventListener("mouseleave", () => { view.tip.hidden = true; });
        track.append(bar);
      }
      plot.append(track);
    }
    if (!turn.ended) {
      const line = node("i", "tl-now");
      line.style.left = (now() - start) * scale + "px";
      plot.append(line);
    }
    scroller.append(plot);
    // Ctrl + wheel zooms around the pointer; the plot keeps that moment under it.
    scroller.addEventListener("wheel", (event) => {
      if (!event.ctrlKey) return;
      event.preventDefault();
      const rect = scroller.getBoundingClientRect();
      const at = (scroller.scrollLeft + event.clientX - rect.left) / (width || 1);
      view.zoom = Math.min(64, Math.max(1, view.zoom * (event.deltaY < 0 ? 1.25 : 0.8)));
      render();
      const next = root.querySelector(".tl-scroll");
      if (next) next.scrollLeft = at * available * view.zoom - (event.clientX - rect.left);
    }, { passive: false });
    if (view.scroll !== undefined && view.scrollTurn === turn.id) requestAnimationFrame(() => { scroller.scrollLeft = view.scroll; });
    scroller.addEventListener("scroll", () => { view.scroll = scroller.scrollLeft; view.scrollTurn = turn.id; });
    body.append(names, scroller);
    box.append(body);
    return box;
  }

  function tip(event, span, turn) {
    const box = view.tip;
    box.replaceChildren();
    const title = node("div", "tl-tip-title");
    title.append(node("i", "tl-dot k-" + span.kind), node("strong", "", span.label || text(span.kind)));
    box.append(title);
    if (span.label) box.append(node("div", "tl-muted", text(span.kind)));
    box.append(node("div", "", fill("start", { at: offset(span.start - turn.started) }) + " · " +
      fill("length", { length: length(spanEnd(span, turn) - span.start) })));
    if (span.kind === "prompt" && (span.cached !== undefined || span.fresh !== undefined))
      box.append(node("div", "", fill("cacheLine", { cached: short(span.cached || 0), fresh: short(span.fresh || 0) })));
    if (span.kind === "prompt" && span.cause)
      box.append(node("div", "tl-muted", text("cause_" + span.cause)));
    if (span.kind === "slot" && span.saved) box.append(node("div", "", fill("slotSaved", { count: short(span.saved) })));
    if (span.kind === "slot" && span.restored) box.append(node("div", "", fill("slotRestored", { count: short(span.restored) })));
    if (span.stopped) box.append(node("div", "tl-warn", text("stopped")));
    if (span.failed) box.append(node("div", "tl-warn", text("failed")));
    box.hidden = false;
    move(event);
  }
  function move(event) {
    const box = view.tip;
    if (box.hidden) return;
    const width = box.offsetWidth, height = box.offsetHeight;
    const x = Math.min(window.innerWidth - width - 8, event.clientX + 14);
    const y = event.clientY + 16 + height > window.innerHeight ? event.clientY - height - 10 : event.clientY + 16;
    box.style.left = Math.max(8, x) + "px";
    box.style.top = Math.max(8, y) + "px";
  }

  Workroom.onData((data) => {
    view.turns = Array.isArray(data.timeline) ? data.timeline : [];
    view.status = data.session?.status || "";
    if (view.selected && !view.turns.some((turn) => turn.id === view.selected)) view.selected = null;
    render();
  });
  // A turn that runs moves on by itself: its clock and its open spans.
  setInterval(() => {
    if (view.turns.some((turn) => !turn.ended) && view.tip?.hidden !== false) render();
  }, 1000);
  addEventListener("resize", () => render());
})();
