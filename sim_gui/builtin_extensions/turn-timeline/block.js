/* What each turn's time went on: a built-in extension with a tab of its own.

   The app records every turn of the chat: each call to the model, each tool, each wait for the
   user and each subagent's run. This block answers three questions, from the top down: what the
   turn waited for (every second counted once, so the shares make 100%), what followed what (a
   strip for each agent), and which steps were the longest. It sees only the turns' timing and the
   chat's status; it cannot do anything in the app. */
(() => {
  "use strict";
  // What a second of the turn went on, in the order the colours and the stacks are drawn.
  const ROLES = ["read", "think", "write", "tool", "agents", "you", "server", "lost", "other"];
  const ROLE_OF = { prompt: "read", think: "think", write: "write", tool: "tool", run: "agents", approval: "you", question: "you",
    queue: "server", slot: "server", retry: "server" };
  // Who is counted when several things go on at once: what the main agent itself was busy with first.
  const COUNTED = ["read", "think", "write", "server", "you", "tool", "agents"];
  const DELEGATE = "delegate_task";
  const LIMIT = 600;               // spans the app kept per turn in older records
  const BAR = 40, SOLO = 88;       // px: a narrower step is not drawn on its own; nor one below SOLO between two heaps
  const BIN = 26, CROWD = 12, GAP = 18; // px a column of a heap takes at least, steps it takes, and px of emptiness that split a heap
  const FEW = 6, EACH = 17;        // so few steps, this wide on average, need no heap: each is a block without a caption
  const TICKS = [0.1, 0.2, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200, 14400, 43200];
  const RTL = ["ar", "ur", "he", "fa"];

  const view = { turns: [], picked: null, turnId: null, from: null, to: null, fold: true, only: null, step: null, lane: "main",
    more: false, open: false };
  let parts = null, model = null, drawn = null, pointer = null, frame = 0;

  // Words and numbers -----------------------------------------------------------------------------
  const text = (key, values) => Workroom.t(key, values);
  const cached = new Map();
  function format(kind, options, value) {
    const key = kind + Workroom.language + JSON.stringify(options);
    try {
      if (!cached.has(key)) cached.set(key, new Intl[kind](Workroom.language, options));
      return cached.get(key).format(value);
    } catch {
      return String(value);
    }
  }
  const number = (value, digits = 0) => format("NumberFormat", { maximumFractionDigits: digits }, value);
  const short = (value) => {
    const amount = Number(value) || 0;
    if (amount >= 1e6) return number(amount / 1e6, 1) + "M";
    if (amount >= 1000) return number(amount / 1000, 1) + "K";
    return number(amount);
  };
  function length(seconds) {
    if (seconds < 9.95) return number(Math.max(0, seconds), seconds < 0.095 ? 2 : 1) + " " + text("seconds");
    // Rounded whole first: 119.6 s are 2 min, not 1 min 60 s.
    const value = Math.round(seconds), total = Math.round(seconds / 60);
    if (value < 60) return number(value) + " " + text("seconds");
    if (value < 3600) {
      const minutes = Math.floor(value / 60), rest = value % 60;
      return number(minutes) + " " + text("minutes") + (rest ? " " + number(rest) + " " + text("seconds") : "");
    }
    const hours = Math.floor(total / 60), minutes = total % 60;
    return number(hours) + " " + text("hours") + (minutes ? " " + number(minutes) + " " + text("minutes") : "");
  }
  /* A moment of the turn, as on a stopwatch: 0:07, 12:30, 1:05:00. */
  function moment(seconds, step = 1) {
    const digits = step < 1 ? 1 : 0, unit = 10 ** digits, value = Math.round(Math.max(0, seconds) * unit) / unit;
    const point = number(0.5, 1).replace(/[\d٠-٩०-९۰-۹০-৯]/g, "") || ".", two = (n) => String(n).padStart(2, "0");
    const hours = Math.floor(value / 3600), minutes = Math.floor(value / 60) % 60, rest = value % 60;
    const tail = two(Math.floor(rest)) + (digits ? point + Math.floor((rest % 1) * 10 + 0.001) : "");
    return (hours ? hours + ":" + two(minutes) : minutes) + ":" + tail;
  }
  /* On the axis of a turn shorter than a minute, plain seconds. */
  const mark = (seconds, step) => (model.whole < 60 ? number(seconds, step < 1 ? 1 : 0) + " " + text("seconds") : moment(seconds, step));
  const clock = (seconds) => format("DateTimeFormat", { hour: "2-digit", minute: "2-digit" }, new Date(seconds * 1000));
  function day(seconds) {
    const date = new Date(seconds * 1000), today = new Date();
    const back = Math.round((new Date(today.getFullYear(), today.getMonth(), today.getDate()) - new Date(date.getFullYear(), date.getMonth(), date.getDate())) / 864e5);
    if (back === 0 || back === 1) {
      try {
        return new Intl.RelativeTimeFormat(Workroom.language, { numeric: "auto" }).format(-back, "day");
      } catch { /* a date will do */ }
    }
    return format("DateTimeFormat", { day: "numeric", month: "short" }, date);
  }
  /* Whole per cents that make exactly 100. */
  function shares(values) {
    const total = values.reduce((sum, value) => sum + value, 0) || 1;
    const exact = values.map((value) => (100 * value) / total), whole = exact.map(Math.floor);
    const order = exact.map((value, i) => [value - whole[i], i]).sort((a, b) => b[0] - a[0]);
    for (let left = 100 - whole.reduce((sum, value) => sum + value, 0), i = 0; left > 0 && i < order.length; left--, i++) whole[order[i][1]]++;
    return whole;
  }
  const percent = (value) => (value < 1 ? "<" : "") + format("NumberFormat", { style: "percent" }, Math.max(1, value) / 100);

  function h(tag, attributes, ...children) {
    const element = document.createElement(tag);
    for (const [name, value] of Object.entries(attributes || {})) {
      if (value === undefined || value === null || value === false) continue;
      if (name === "class") element.className = value;
      else if (name === "style") element.style.cssText = value;
      else if (name.startsWith("on")) element.addEventListener(name.slice(2), value);
      else element.setAttribute(name, value === true ? "" : value);
    }
    element.append(...children.flat().filter((child) => child !== null && child !== undefined && child !== false));
    return element;
  }
  const dot = (role) => h("i", { class: "dot r-" + role, "aria-hidden": "true" });

  // A turn made ready -----------------------------------------------------------------------------
  const now = () => Date.now() / 1000;
  const overlap = (a, b, c, d) => Math.max(0, Math.min(b, d) - Math.max(a, c));
  // How long a step itself took: a tool that waited for the user's permission was not working then.
  const own = (span) => Math.max(0, span.end - span.start - (span.waited || 0));
  // Worth telling about: a good part of the prompt was read again. Every turn's end costs a few thousand tokens, that is usual.
  const cold = (span) => Boolean(span.cause) && span.cause !== "first" && (span.fresh === undefined || span.fresh > 0.1 * ((span.cached || 0) + span.fresh));
  const causeOf = (span) => (text("cause_" + span.cause) === "cause_" + span.cause ? text("cause_other") : text("cause_" + span.cause));
  const keyOf = (span) => span.lane + "|" + span.kind + "|" + span.start + "|" + (span.label || "");
  function union(rows) {
    const result = [];
    for (const [a, b] of rows.filter(([a, b]) => b > a).sort((x, y) => x[0] - y[0])) {
      const last = result[result.length - 1];
      if (last && a <= last[1]) last[1] = Math.max(last[1], b);
      else result.push([a, b]);
    }
    return result;
  }
  function without(rows, holes) {
    let result = rows.map((row) => [...row]);
    for (const [c, d] of holes)
      result = result.flatMap(([a, b]) => (d <= a || c >= b ? [[a, b]] : [[a, c], [d, b]].filter(([x, y]) => y > x)));
    return result;
  }
  const size = (rows) => rows.reduce((sum, [a, b]) => sum + b - a, 0);

  /* Seconds since the turn's start, without the second record older versions kept of every prompt. */
  function clean(turn, finish) {
    const whole = finish - turn.started, twins = new Map(), result = [];
    for (const span of turn.spans || []) {
      const row = { ...span, start: Math.max(0, span.start - turn.started), end: Math.min(whole, (span.end || finish) - turn.started), open: !span.end };
      if (row.end < row.start) row.end = row.start;
      if (span.kind === "prompt") {
        const key = span.lane + "|" + span.start, twin = twins.get(key);
        if (twin) {
          if (row.end - row.start < twin.end - twin.start) Object.assign(twin, { cached: undefined, fresh: undefined, cause: undefined }, row);
          continue;
        }
        twins.set(key, row);
      }
      result.push(row);
    }
    // Handing work to a subagent is waiting for it, whatever tool did it: that tool's time is the run's.
    const runs = result.filter((span) => span.kind === "run");
    for (const span of result) if (span.kind === "tool")
      span.hands = span.label === DELEGATE || (span.end - span.start > 2 && runs.some((run) => run.lane !== span.lane && Math.abs(run.start - span.start) < 1 && Math.abs(run.end - span.end) < 1));
    return result.sort((a, b) => a.start - b.start || b.end - a.end);
  }
  /* What a span is made of, as parts of its time: a whole step is one kind, a rolled up one several. */
  function mix(span) {
    if (span.kind !== "steps") return [[span.hands ? "agents" : ROLE_OF[span.kind] || "other", 1]];
    const long = Math.max(0.001, span.end - span.start);
    return Object.entries(span.sums || {}).map(([kind, seconds]) => [ROLE_OF[kind] || "other", Math.min(1, seconds / long)]);
  }
  /* Every second of [from, to] given to one kind of work, whatever else was going on. */
  function count(spans, from, to) {
    const sums = Object.fromEntries(ROLES.map((role) => [role, 0])), events = [];
    for (const span of spans) {
      const a = Math.max(from, span.start), b = Math.min(to, span.end);
      if (b <= a) continue;
      for (const [role, share] of mix(span)) events.push([a, role, share], [b, role, -share]);
    }
    events.sort((a, b) => a[0] - b[0]);
    const level = Object.fromEntries(ROLES.map((role) => [role, 0]));
    let at = from;
    const pass = (until) => {
      let left = 1;
      for (const role of COUNTED) {
        const part = Math.min(left, Math.max(0, level[role]));
        if (part < 1e-6) continue;
        sums[role] += part * (until - at);
        left -= part;
      }
      if (left > 1e-6) sums.other += left * (until - at);
      at = until;
    };
    for (const [time, role, share] of events) {
      if (time > at) pass(time);
      level[role] += share;
    }
    if (to > at) pass(to);
    return sums;
  }

  const mainLane = (span) => span.lane === "model" || span.lane === "tools" || span.lane === "you";
  const ready = new Map();
  function prepare(turn) {
    const spans = turn.spans || [], last = spans[spans.length - 1];
    const key = [turn.id, spans.length, turn.ended, last?.start, last?.end, spans.filter((span) => !span.end).length].join();
    const old = ready.get(turn.id);
    if (old && old.key === key && turn.ended) return old;
    const finish = Math.max(turn.started + 0.01, turn.ended || now()), whole = finish - turn.started;
    const rows = clean(turn, finish);
    // Older versions kept the last 600 spans, so a long turn's beginning is not there at all.
    const lost = spans.length >= LIMIT && rows.length && rows[0].start > Math.max(5, whole * 0.02) ? rows[0].start : 0;
    const main = rows.filter(mainLane), lanes = [{ id: "main", name: text("mainAgent"), spans: main, runs: [[0, whole]], from: 0, to: whole }];
    const ids = [...new Set(rows.filter((span) => !mainLane(span)).map((span) => span.lane))];
    for (const id of ids) {
      const own = rows.filter((span) => span.lane === id), runs = own.filter((span) => span.kind === "run");
      const names = [...new Set(runs.map((span) => span.label).filter(Boolean))];
      const covered = union(own.map((span) => [span.start, span.end]));
      lanes.push({ id, agent: true, name: names.join(" · ") || text("agentUnnamed", { id: id.replace(/^agent:/, "").slice(0, 6) }),
        spans: own.filter((span) => span.kind !== "run"), runs: covered, open: own.some((span) => span.open), from: covered[0][0], to: covered[covered.length - 1][1] });
    }
    const counted = [...main, ...lanes.slice(1).flatMap((lane) => lane.runs.map(([start, end]) => ({ kind: "run", start, end })))];
    const sums = count(counted, lost, whole);
    sums.lost = lost;
    for (const lane of lanes) {
      lane.sums = lane.agent ? count(lane.spans, lane.from, lane.to) : sums;
      lane.long = size(lane.runs);
      const prompts = lane.spans.filter((span) => span.kind === "prompt" || (span.kind === "steps" && span.calls));
      lane.calls = prompts.reduce((sum, span) => sum + (span.kind === "steps" ? span.calls : 1), 0);
      const known = prompts.filter((span) => span.cached !== undefined || span.fresh !== undefined);
      lane.known = known.length > 0;
      lane.cached = known.reduce((sum, span) => sum + (span.cached || 0), 0);
      lane.fresh = known.reduce((sum, span) => sum + (span.fresh || 0), 0);
      lane.steps = lane.spans.reduce((sum, span) => sum + (span.kind === "steps" ? span.steps || 0 : 1), 0);
    }
    const waits = main.filter((span) => ROLE_OF[span.kind] === "you"), tools = main.filter((span) => span.kind === "tool" && !span.hands);
    for (const wait of waits) {
      const around = tools.filter((span) => span.start <= wait.start + 0.05 && span.end >= wait.end - 0.05), of = around.find((span) => span.label === wait.label) || (around.length === 1 ? around[0] : null);
      if (of) of.waited = (of.waited || 0) + wait.end - wait.start;
    }
    const names = Object.fromEntries(lanes.map((lane) => [lane.id, lane.name]));
    const steps = rows.filter((span) => span.kind !== "run" && span.kind !== "steps" && !span.hands);
    // Nothing of its own while subagents work: the agent waits, whether or not the call that started them was kept.
    lanes[0].waits = [...main.filter((span) => span.hands), ...lanes.slice(1).flatMap((lane) => lane.runs.map(([start, end]) => ({ lane: lane.id, kind: "run", label: lane.name, start, end })))];
    const result = { key, turn, whole, lost, lanes, sums, counted, names, steps, rolled: rows.some((span) => span.kind === "steps"),
      folds: folds(rows, whole, lost), profile: null };
    ready.set(turn.id, result);
    return result;
  }
  /* Stretches that would push everything else into a corner while nothing happened in them: a long
     wait for the user, and a beginning that was not recorded. The strip shows them shortened. */
  function folds(rows, whole, lost) {
    const asked = union(rows.filter((span) => ROLE_OF[span.kind] === "you").map((span) => [span.start, span.end]));
    // A tool is there from its call on, but while it waited for the user's permission it did nothing.
    const busy = union(rows.filter((span) => span.kind !== "run" && !span.hands && ROLE_OF[span.kind] !== "you")
      .flatMap((span) => (span.waited ? without([[span.start, span.end]], asked) : [[span.start, span.end]])));
    const waits = without(asked, busy);
    const rest = whole - size(waits) - lost;
    const result = waits.filter(([a, b]) => b - a > Math.max(20, rest * 0.4)).map(([a, b]) => ({ a, b, role: "you" }));
    if (lost > rest * 0.12) result.unshift({ a: 0, b: lost, role: "lost" });
    return result;
  }

  // Time on the strip -----------------------------------------------------------------------------
  /* The turn as straight pieces: a shortened stretch takes a fixed part of the width. */
  function pieces(turn, width) {
    const list = view.fold ? turn.folds : [];
    const rest = turn.whole - list.reduce((sum, fold) => sum + fold.b - fold.a, 0);
    const part = Math.min(0.22, 0.5 / Math.max(1, list.length), Math.max(0.09, 150 / width));
    const wide = (Math.max(rest, 0.01) * part) / (1 - part * list.length);
    const result = [];
    let t = 0, v = 0;
    const add = (to, long, fold) => {
      if (to <= t) return;
      result.push({ a: t, b: to, from: v, to: v + long, fold });
      t = to;
      v += long;
    };
    for (const fold of list) {
      add(fold.a, fold.a - t);
      add(fold.b, Math.min(wide, fold.b - fold.a), fold);
    }
    add(turn.whole, turn.whole - t);
    return result;
  }
  function bend(list, t) {
    const piece = list.find((row) => t <= row.b) || list[list.length - 1];
    return piece.from + ((t - piece.a) / (piece.b - piece.a)) * (piece.to - piece.from);
  }
  function unbend(list, v) {
    const piece = list.find((row) => v <= row.to) || list[list.length - 1];
    return piece.a + ((v - piece.from) / (piece.to - piece.from)) * (piece.b - piece.a);
  }
  function scaleOf(turn, width) {
    const list = pieces(turn, width), all = list[list.length - 1].to;
    let from = view.from === null ? 0 : bend(list, Math.max(0, view.from)), to = view.to === null ? all : bend(list, Math.min(turn.whole, view.to));
    if (to - from < 1e-6) [from, to] = [0, all];
    const ratio = width / (to - from);
    return { list, all, from, to, ratio, width, x: (t) => (bend(list, t) - from) * ratio, t: (x) => unbend(list, Math.min(all, Math.max(0, from + x / ratio))) };
  }

  // A lane as what is drawn -----------------------------------------------------------------------
  /* Steps wide enough to be read stay bars of their own. The rest are heaped: neighbours together,
     drawn as columns that show what their time went on. Whatever the zoom, nothing is a sliver. */
  function layout(lane, scale) {
    const own = lane.spans.filter((span) => !span.hands), waits = lane.waits || lane.spans.filter((span) => span.hands);
    const items = [], out = [];
    let group = null;
    for (const span of own) {
      const x = scale.x(span.start), end = Math.max(x, scale.x(span.end));
      const slack = Math.max(0.06, 1.5 / scale.ratio);
      if (group && span.start < group.end - slack) {
        group.spans.push(span);
        group.end = Math.max(group.end, span.end);
        group.to = Math.max(group.to, end);
      } else items.push((group = { spans: [span], start: span.start, end: span.end, x, to: end }));
    }
    const rows = [];
    for (const item of items) {
      const rough = item.spans.some((span) => span.kind === "steps");
      if (item.spans.length > 1 && !rough && item.to - item.x >= BAR) {
        // Several things at once: one under another, each row heaped on its own.
        const ends = [], own = [];
        for (const span of item.spans) {
          let row = ends.findIndex((end) => end <= span.start + 0.06);
          if (row < 0) row = ends.length < 4 ? ends.length : ends.indexOf(Math.min(...ends));
          ends[row] = Math.max(ends[row] || 0, span.end);
          (own[row] ||= []).push({ spans: [span], start: span.start, end: span.end, x: scale.x(span.start), to: scale.x(span.end) });
        }
        rows.push({ block: true, x: item.x, to: item.to, own });
      } else rows.push({ ...item, big: !rough && item.to - item.x >= BAR });
    }
    heap(rows, scale).forEach((unit) => {
      if (unit.block) unit.own.forEach((row, i) => heap(row.map((item) => ({ ...item, big: item.to - item.x >= BAR })), scale).forEach((one) => out.push({ ...one, row: i, rows: unit.own.length })));
      else out.push({ ...unit, row: 0, rows: 1 });
    });
    const taken = union(own.map((span) => [span.start, span.end]));
    for (const [start, end] of without(union(waits.map((span) => [span.start, span.end])), taken)) {
      const x = scale.x(start), to = scale.x(end);
      if (to - x >= 6) out.push({ wait: true, spans: waits.filter((span) => overlap(span.start, span.end, start, end) > 0), start, end, x, to, row: 0, rows: 1 });
    }
    return out;
  }
  const few = (item) => !item.big && !item.block && item.spans.length <= FEW && (item.to - item.x) / item.spans.length >= EACH &&
    item.spans.every((span, i) => span.kind !== "steps" && (!i || span.start >= item.spans[i - 1].end - 0.06));
  function heap(items, scale) {
    let list = items;
    for (;;) {
      const result = [];
      for (const item of list) {
        const last = result[result.length - 1];
        if (!item.big && !item.block && last && !last.big && !last.block && item.x - last.to < GAP) {
          last.spans = last.spans.concat(item.spans);
          last.end = Math.max(last.end, item.end);
          last.to = Math.max(last.to, item.to);
        } else result.push({ ...item });
      }
      let moved = false;
      result.forEach((item, i) => {
        const before = result[i - 1], after = result[i + 1];
        const heaped = (other, gap) => other && !other.big && !other.block && gap < 6;
        if (item.big && item.to - item.x < SOLO && heaped(before, item.x - before?.to) && heaped(after, after?.x - item.to)) {
          item.big = false;
          moved = true;
        }
      });
      if (!moved) return result.flatMap((item) => (few(item) ? item.spans.map((span) => ({ spans: [span], start: span.start, end: span.end, big: true, x: scale.x(span.start), to: scale.x(span.end) })) : [item]));
      list = result;
    }
  }

  // Drawing: the page -----------------------------------------------------------------------------
  function build() {
    const button = (key, label, action, extra) => h("button", { type: "button", "data-key": key, onclick: action, ...extra }, label);
    parts = {
      nav: h("nav", { class: "turns", "aria-label": text("turns") }),
      head: h("header", { class: "head" }),
      budget: h("section", { class: "budget", "aria-label": text("budget") }),
      tools: h("div", { class: "tools" }),
      axis: h("div", { class: "axis", "aria-hidden": "true" }),
      lanes: h("div", { class: "lanes", "aria-hidden": "true" }),
      over: h("div", { class: "over", "aria-hidden": "true" }),
      line: h("div", { class: "cross", hidden: true }, h("b")),
      brush: h("div", { class: "brush", hidden: true }),
      slider: h("div", { class: "slider" }),
      step: h("div", { class: "step", "aria-live": "polite" }),
      long: h("section", { class: "panel" }),
      cache: h("section", { class: "panel" }),
      tip: h("div", { class: "tip", role: "tooltip", hidden: true }),
    };
    parts.lay = h("div", { class: "lay" }, h("div", { class: "lay-in", dir: "ltr" }, parts.over, parts.line, parts.brush));
    parts.plot = h("div", { class: "plot", tabindex: "0", role: "application", "aria-roledescription": text("chart"), "aria-describedby": "tl-keys", "data-key": "plot" }, parts.axis, parts.lanes, parts.lay);
    parts.chart = h("section", { class: "chart" }, parts.tools, parts.plot, parts.slider, parts.step, h("p", { id: "tl-keys", class: "unseen" }, text("keys")));
    parts.low = h("div", { class: "low" }, parts.long, parts.cache);
    parts.main = h("main", {}, parts.head, parts.budget, parts.chart, parts.low);
    parts.root = h("div", { class: "tl" }, parts.nav, parts.main);
    parts.empty = h("p", { class: "nothing", hidden: true }, text("empty"));
    document.body.append(parts.root, parts.empty, parts.tip);
    parts.button = button;
    listen();
  }
  /* Fills a part only when what it shows has changed, and gives the focus back to the same button. */
  function put(part, sign, fill) {
    const key = JSON.stringify(sign);
    if (part.sign === key) return;
    part.sign = key;
    const focus = part.contains(document.activeElement) ? document.activeElement.dataset.key : null;
    part.replaceChildren(...[fill()].flat().filter(Boolean));
    if (focus) part.querySelector(`[data-key="${CSS.escape(focus)}"]`)?.focus({ preventScroll: true });
  }

  function render() {
    if (!parts) build();
    if (behind()) return;
    const page = document.documentElement, language = Workroom.language;
    page.lang = language;
    page.dir = Workroom.direction || (RTL.includes(String(language).slice(0, 2)) ? "rtl" : "ltr");
    page.dataset.tone = dark() ? "dark" : "light";
    const turns = [...view.turns].sort((a, b) => b.started - a.started);
    parts.root.hidden = !turns.length;
    parts.empty.hidden = turns.length > 0;
    if (!turns.length) return;
    const turn = turns.find((row) => row.id === view.picked) || turns[0];
    if (turn.id !== view.turnId) Object.assign(view, { turnId: turn.id, from: null, to: null, only: null, step: null, lane: "main", more: false, fold: true });
    model = prepare(turn);
    drawTurns(turns.map(prepare), model);
    drawHead();
    drawBudget();
    drawChart();
  }
  // Another tab is in front: the frame has no size, and nothing is worth drawing. It gets one again with a resize.
  const behind = () => !document.documentElement.clientWidth;
  function dark() {
    const probe = h("i", { style: "color:var(--card, #fff)" });
    document.body.append(probe);
    const [r, g, b] = (getComputedStyle(probe).color.match(/[\d.]+/g) || [255, 255, 255]).map(Number);
    probe.remove();
    return r * 0.3 + g * 0.59 + b * 0.11 < 128;
  }

  const bar = (sums, whole, className) => h("span", { class: className, "aria-hidden": "true" },
    ROLES.filter((role) => sums[role] > whole * 0.002).map((role) => h("i", { class: "r-" + role, style: `flex-grow:${sums[role]}` })));

  /* The turns by length without the waits for the user: one left open overnight would flatten the rest.
     The bars grow with the square root of the time: turns last from seconds to hours, and a true
     scale would leave a dot of most of them. The exact time is beside each. */
  function drawTurns(all, current) {
    const work = (row) => row.whole - row.sums.you, most = Math.max(...all.map(work));
    const sign = [Workroom.language, current.turn.id, view.open, all.map((row) => [row.key, Math.round(row.whole)])];
    const at = all.indexOf(current);
    const pick = (row) => {
      view.picked = row === all[0] ? null : row.turn.id;
      view.open = false;
      render();
    };
    const move = (by, key, sign) => h("button", { type: "button", class: "arrow", "data-key": key, "aria-label": text(key), title: text(key), disabled: !all[at + by], onclick: () => pick(all[at + by]) }, sign);
    put(parts.nav, sign, () => [
      h("div", { class: "turns-bar" }, move(1, "older", "‹"),
        h("button", { type: "button", class: "turns-now", "data-key": "turns", "aria-expanded": String(view.open), onclick: () => { view.open = !view.open; render(); } },
          h("span", {}, day(current.turn.started) + ", " + clock(current.turn.started)), h("small", {}, `${number(at + 1)} / ${number(all.length)}`)),
        move(-1, "newer", "›")),
      h("h2", { class: "turns-title" }, text("turns")),
      h("ul", { class: view.open ? "open" : "" }, all.map((row) => {
        const kept = { ...row.sums, you: 0 };
        return h("li", {}, h("button", { type: "button", class: "turn", "data-key": row.turn.id, "aria-current": row === current ? "true" : null, onclick: () => pick(row), title: row.turn.title },
          h("span", { class: "turn-name", dir: "auto" }, row.turn.title || text("untitled")),
          h("span", { class: "turn-when" }, day(row.turn.started) + ", " + clock(row.turn.started)),
          h("span", { class: "turn-long" }, row.turn.ended ? length(row.whole) : h("em", { class: "live" }, length(row.whole))),
          h("span", { class: "turn-bar" }, (() => {
            const line = bar(kept, row.whole, "mini");
            line.style.width = Math.max(5, 100 * Math.sqrt(work(row) / most)) + "%";
            return line;
          })())));
      })),
      all.length > 1 ? h("p", { class: "note turns-note" }, text("turnsNote")) : null,
    ]);
  }

  function longest(list) {
    return list.reduce((best, span) => (!best || own(span) > own(best) ? span : best), null);
  }
  /* The reason in words: the kind of work that took the most, and the one thing in it to look at. */
  function reason() {
    const { sums, lanes, steps, whole } = model;
    const top = ROLES.filter((role) => role !== "lost" && role !== "other").reduce((best, role) => (sums[role] > sums[best] ? role : best), "read");
    if (sums[top] <= 0) return [text(model.turn.spans?.length ? "reason_none" : "noSpans"), ""];
    const main = steps.filter(mainLane), of = (role) => main.filter((span) => ROLE_OF[span.kind] === role);
    const first = text("reason_" + top, { time: length(sums[top]) });
    let more = "";
    if (top === "agents") {
      const agents = lanes.slice(1), slow = agents.reduce((best, lane) => (lane.long > best.long ? lane : best), agents[0]);
      if (slow && agents.length > 1) more = text("more_agents", { name: slow.name, time: length(slow.long) });
      else if (slow) more = text("more_agent", { name: slow.name });
    } else if (top === "tool") {
      const slow = longest(of("tool"));
      if (slow) more = text("more_tool", { name: slow.label || text("tool"), time: length(own(slow)) });
    } else if (top === "you") more = text("more_you", { time: length(whole - sums.you) });
    else if (top === "read") more = lanes[0].known ? text("more_read", { fresh: short(lanes[0].fresh) }) : "";
    else if (top === "server") {
      const tries = of("server").filter((span) => span.kind === "retry").length;
      if (tries) more = text("more_server", { count: number(tries) });
    } else more = text("more_calls", { count: number(lanes[0].calls) });
    return [first, more];
  }
  function drawHead() {
    const { turn, whole, lost } = model;
    const others = view.turns.filter((row) => row.ended && row.id !== turn.id && (row.spans || []).length).map((row) => row.ended - row.started).sort((a, b) => a - b);
    const usual = others.length >= 3 ? others[Math.floor(others.length / 2)] : 0;
    const open = turn.ended ? null : [...model.steps].reverse().find((span) => span.open) || null;
    const working = model.lanes.slice(1).filter((lane) => lane.open).map((lane) => lane.name);
    const doing = open ? (open.lane.startsWith("agent:") ? model.names[open.lane] + ": " : "") + nameOf(open) : working.join(", ");
    const [first, more] = reason();
    put(parts.head, [Workroom.language, turn.id, turn.ended, length(whole), first, more, doing, usual, lost > 0], () => [
      h("p", { class: "when" }, day(turn.started) + ", " + clock(turn.started) + (turn.ended ? " – " + clock(turn.ended) : ""),
        turn.ended ? null : h("span", { class: "live" }, doing ? text("doing", { what: doing }) : text("running"))),
      h("h1", { dir: "auto", title: turn.title }, turn.title || text("untitled")),
      h("div", { class: "answer" }, h("strong", {}, length(whole)),
        h("p", {}, h("b", {}, first), more ? " " + more : "", usual ? h("span", { class: "usual" }, text("usual", { time: length(usual) })) : null)),
      lost ? h("p", { class: "note" }, text("lostNote", { time: length(lost) })) : null,
    ]);
  }

  function drawBudget() {
    const { sums, whole } = model;
    const present = ROLES.filter((role) => sums[role] > (role === "other" ? Math.max(0.05, whole * 0.005) : 0.0005));
    const parted = shares(present.map((role) => sums[role]));
    parts.budget.hidden = !(model.turn.spans || []).length;
    parts.root.dataset.only = view.only || "";
    put(parts.budget, [Workroom.language, model.turn.id, view.only, present.map((role) => length(sums[role])), parted], () => [
      h("div", { class: "whole", "aria-hidden": "true" }, present.map((role) => h("i", { class: "r-" + role, style: `flex-grow:${sums[role]}`, "data-role": role }))),
      h("ul", { class: "legend" }, present.map((role, i) => {
        const inside = [dot(role), h("span", { class: "legend-name" }, text("role_" + role)), h("b", {}, length(sums[role])), h("small", {}, percent(parted[i]))];
        const steps = model.steps.some((span) => ROLE_OF[span.kind] === role);
        return h("li", {}, steps ? h("button", { type: "button", "data-key": role, "data-hint": "hint_" + role, "aria-pressed": String(view.only === role),
          onclick: () => { view.only = view.only === role ? null : role; render(); } }, inside) : h("span", { class: "flat", "data-hint": "hint_" + role }, inside));
      })),
    ]);
  }

  // Drawing: the chart ----------------------------------------------------------------------------
  const trackWidth = () => Math.max(120, parts.lay.clientWidth);
  function drawChart() {
    const spans = (model.turn.spans || []).length;
    parts.chart.hidden = parts.low.hidden = !spans;
    if (!spans) return;
    const width = trackWidth(), scale = scaleOf(model, width);
    drawn = { scale, units: [] };
    const zoomed = view.from !== null;
    drawTools(zoomed);
    drawAxis(scale);
    const strips = model.lanes.map((lane) => strip(lane, scale));
    parts.lanes.replaceChildren(...strips);
    drawOver(scale);
    drawSlider(scale, zoomed);
    drawStep();
    drawLong(scale);
    drawCache();
    parts.plot.setAttribute("aria-label", spoken());
    hover();
  }
  /* The chart in words: the whole of it for a reader who does not see it. */
  function spoken() {
    const agents = model.lanes.slice(1).map((lane) => text("spokenAgent", { name: lane.name, from: moment(lane.from), time: length(lane.long) }));
    return [text("spoken", { time: length(model.whole) }), ...ROLES.filter((role) => model.sums[role] > 0.5).map((role) => text("role_" + role) + " " + length(model.sums[role])), ...agents].join(". ");
  }
  function drawTools(zoomed) {
    const button = parts.button, scale = drawn.scale;
    const near = scale.to - scale.from <= 0.55;
    put(parts.tools, [Workroom.language, zoomed, near, view.fold, model.folds.length, zoomed && moment(scale.t(0)), zoomed && moment(scale.t(scale.width))], () => [
      h("h2", {}, text("chart")),
      zoomed ? h("span", { class: "shown" }, h("bdi", { dir: "ltr" }, moment(scale.t(0)) + " – " + moment(scale.t(scale.width)))) : null,
      h("span", { class: "space" }),
      model.folds.length ? button("fold", [h("i", { class: "check" }), text("fold")], () => { view.fold = !view.fold; render(); }, { class: "fold", "aria-pressed": String(view.fold), title: text("foldHint") }) : null,
      h("span", { class: "zoom", role: "group", "aria-label": text("zoom") },
        button("out", "−", () => zoom(0.5), { "aria-label": text("zoomOut"), title: text("zoomOut"), disabled: !zoomed }),
        button("all", text("fit"), fit, { disabled: !zoomed }),
        button("in", "+", () => zoom(2), { "aria-label": text("zoomIn"), title: text("zoomIn"), disabled: near })),
    ]);
  }
  function drawAxis(scale) {
    const ticks = [], gap = 64 * textScale();
    const step = TICKS.find((value) => value * scale.ratio >= gap) || TICKS[TICKS.length - 1];
    drawn.ticks = [];
    let last = -gap;
    for (const piece of scale.list) {
      if (piece.fold) {
        const a = (piece.from - scale.from) * scale.ratio, b = (piece.to - scale.from) * scale.ratio;
        if (b > 0 && a < scale.width) last = b - gap * 0.4;
        continue;
      }
      const from = Math.max(piece.a, scale.t(0)), to = Math.min(piece.b, scale.t(scale.width));
      const next = scale.list[scale.list.indexOf(piece) + 1], edge = next ? scale.x(piece.b) - gap * 0.3 : scale.width;
      for (let i = Math.max(0, Math.ceil(from / step - 1e-6)); i * step <= to + 1e-6; i++) {
        const x = scale.x(i * step);
        if (x - last < gap * 0.7 || x > edge) continue;
        last = x;
        drawn.ticks.push(x);
        ticks.push(h("span", { class: x < 14 ? "tick first" : x > scale.width - 22 ? "tick last" : "tick", style: `left:${x.toFixed(1)}px` }, mark(i * step, step)));
      }
    }
    parts.axis.replaceChildren(h("span", { class: "name" }), h("div", { class: "track", dir: "ltr" }, ticks));
  }
  const textScale = () => parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--text-scale")) || 1;

  function strip(lane, scale) {
    const units = layout(lane, scale).filter((unit) => unit.to > -4 && unit.x < scale.width + 4);
    const track = h("div", { class: "track" + (lane.agent ? " small" : model.lanes.length < 2 ? " alone" : ""), dir: "ltr" });
    for (const x of drawn.ticks) track.append(h("i", { class: "grid", style: `left:${x.toFixed(1)}px` }));
    for (const [a, b] of lane.runs) {
      const x = Math.max(-6, scale.x(a)), to = Math.min(scale.width + 6, scale.x(b));
      if (to > x) track.append(h("i", { class: "run", style: `left:${x.toFixed(1)}px;width:${Math.max(4, to - x).toFixed(1)}px` }));
    }
    for (const unit of units) track.append(unit.big || unit.wait ? barOf(unit, scale, lane) : heapOf(unit, scale, lane));
    const marks = marksOf(lane, scale);
    const chosen = view.step && lane.spans.find((span) => keyOf(span) === view.step);
    if (chosen) {
      const x = scale.x(chosen.start), wide = Math.max(8, scale.x(chosen.end) - x);
      if (x + wide > 0 && x < scale.width) track.append(h("i", { class: "chosen", style: `left:${(x - 2).toFixed(1)}px;width:${(wide + 4).toFixed(1)}px` }));
    }
    const facts = [length(lane.long), lane.agent && lane.calls ? text("callsShort", { count: number(lane.calls) }) : null].filter(Boolean).join(" · ");
    const row = h("div", { class: "lane" + (lane.agent ? " agent" : "") + (marks.length ? " marked" : ""), "data-lane": lane.id },
      h("div", { class: "name", "data-name": lane.id, title: lane.agent ? lane.name : null }, h("b", { dir: "auto" }, lane.name), h("small", {}, facts)), track);
    if (marks.length) track.append(...marks);
    return row;
  }
  const remember = (unit) => drawn.units.push(unit) - 1;
  const place = (unit) => {
    const high = 100 / unit.rows;
    return unit.rows > 1 ? `top:calc(var(--top) + var(--tall) * ${(unit.row / unit.rows).toFixed(4)});height:calc(var(--tall) * ${(high / 100).toFixed(4)} - 1px);` : "";
  };
  function barOf(unit, scale, lane) {
    const span = unit.spans[0], role = unit.wait ? "agents" : ROLE_OF[span.kind] || "other";
    const x = Math.max(-8, unit.x), to = Math.min(scale.width + 8, unit.to), wide = to - x;
    let caption = unit.wait ? waited(unit) : nameOf(span);
    const thin = unit.rows > 2;
    return h("div", { class: `bar r-${role}${span.failed && !unit.wait ? " failed" : ""}${span.open ? " open" : ""}${unit.rows > 1 ? " part" : ""}`, "data-unit": remember({ ...unit, lane }), "data-role": role,
      style: `left:${x.toFixed(1)}px;width:${Math.max(3, wide - 1).toFixed(1)}px;${place(unit)}` },
      wide >= 48 * textScale() && !thin ? h("span", { dir: "auto", style: unit.x < 0 ? "padding-left:14px" : null }, caption, wide > 150 * textScale() ? h("small", {}, length(unit.end - unit.start)) : null) : null);
  }
  function waited(unit) {
    const names = model.lanes.slice(1).filter((lane) => lane.runs.some(([a, b]) => overlap(a, b, unit.start, unit.end) > 0.05)).map((lane) => lane.name);
    return names.length ? text("waitsFor", { names: names.join(", ") }) : text("waitsAgents");
  }
  /* A heap's columns: how much of each stretch went on what; empty at the top is time without a step.
     The more steps, the more columns, so one column is never the luck of a single step. */
  function columns(unit, scale) {
    const wide = Math.max(6, unit.to - unit.x), crowd = unit.spans.reduce((sum, span) => sum + (span.kind === "steps" ? 3 : 1), 0);
    const amount = Math.max(1, Math.round(wide / 160), Math.min(Math.round(wide / BIN), Math.ceil(crowd / CROWD))), step = wide / amount;
    const first = Math.max(0, Math.floor(-unit.x / step) - 1), last = Math.min(amount, Math.ceil((scale.width - unit.x) / step) + 1);
    const result = [];
    let from = 0;
    for (let i = first; i < last; i++) {
      const a = Math.max(unit.start, scale.t(unit.x + i * step)), b = amount === 1 ? unit.end : Math.min(unit.end, scale.t(unit.x + (i + 1) * step));
      while (from < unit.spans.length && unit.spans[from].end < a - 60) from++;
      const sums = {}, long = Math.max(1e-6, b - a);
      let all = 0;
      for (const span of unit.spans) {
        const part = overlap(span.start, span.end, a, b) / long;
        if (part > 0) for (const [role, share] of mix(span)) {
          sums[role] = (sums[role] || 0) + part * share;
          all += part * share;
        }
      }
      if (all > 1) for (const role in sums) sums[role] /= all;
      result.push({ x: i * step, to: (i + 1) * step, a, b, sums });
    }
    return { wide, list: result };
  }
  const NS = "http://www.w3.org/2000/svg";
  function heapOf(unit, scale, lane) {
    const { wide, list } = columns(unit, scale);
    const box = h("div", { class: "heap" + (unit.rows > 1 ? " part" : ""), "data-unit": remember({ ...unit, lane, heap: true, columns: list }), style: `left:${unit.x.toFixed(1)}px;width:${wide.toFixed(1)}px;${place(unit)}` });
    box.append(stack(list, wide));
    return box;
  }
  /* One colour over another, running smoothly from column to column: a wave reads as many small
     steps and is not taken for a step of its own, which is a block with straight sides. */
  function stack(list, wide) {
    const svg = document.createElementNS(NS, "svg"), n = (value) => value.toFixed(1);
    svg.setAttribute("viewBox", `0 0 ${n(wide)} 100`);
    svg.setAttribute("preserveAspectRatio", "none");
    const x = list.map((column) => (column.x + column.to) / 2), first = list[0].x, last = list[list.length - 1].to;
    const line = (ys, back) => {
      const order = back ? [...ys.keys()].reverse() : [...ys.keys()];
      let path = `${n(back ? last : first)} ${n(ys[order[0]])}`;
      order.forEach((i, k) => {
        if (!k) return void (path += `L${n(x[i])} ${n(ys[i])}`);
        const from = order[k - 1], middle = n((x[from] + x[i]) / 2);
        path += `C${middle} ${n(ys[from])} ${middle} ${n(ys[i])} ${n(x[i])} ${n(ys[i])}`;
      });
      return path + `L${n(back ? first : last)} ${n(ys[order[order.length - 1]])}`;
    };
    let base = list.map(() => 100);
    for (const role of ROLES) {
      if (!list.some((column) => column.sums[role] > 0.004)) continue;
      const top = list.map((column, i) => base[i] - 100 * (column.sums[role] || 0)), path = document.createElementNS(NS, "path");
      path.setAttribute("d", `M${line(top)}L${line(base, true)}Z`);
      path.setAttribute("class", "r-" + role);
      svg.append(path);
      base = top;
    }
    return svg;
  }
  /* Failures and lost caches keep their place even when their steps are in a heap. */
  function marksOf(lane, scale) {
    const found = lane.spans.filter((span) => span.failed || cold(span) || span.stopped);
    const result = [];
    for (const span of found) {
      const x = scale.x(span.start), last = result[result.length - 1];
      if (last && x - last.x < 20) last.spans.push(span);
      else result.push({ x, spans: [span] });
    }
    return result.filter(({ x }) => x > -4 && x < scale.width + 2).map(({ x, spans }) => {
      const bad = spans.some((span) => span.failed), amount = spans.reduce((sum, span) => sum + (typeof span.failed === "number" ? span.failed : 1), 0);
      return h("i", { class: "mark " + (bad ? "bad" : spans.some(cold) ? "cold" : "cut"), "data-unit": remember({ mark: true, spans, lane, start: spans[0].start, end: spans[spans.length - 1].end }),
        style: `left:${Math.min(scale.width - 14, Math.max(0, x)).toFixed(1)}px` }, amount > 1 ? number(amount) : bad ? "!" : cold(spans[0]) ? "↻" : "■");
    });
  }
  function drawOver(scale) {
    const result = [];
    for (const piece of scale.list) {
      if (!piece.fold) continue;
      const x = Math.max(-2, (piece.from - scale.from) * scale.ratio), to = Math.min(scale.width + 2, (piece.to - scale.from) * scale.ratio);
      if (to <= x) continue;
      const role = piece.fold.role;
      result.push(h("div", { class: "folded " + role, style: `left:${x.toFixed(1)}px;width:${(to - x).toFixed(1)}px` },
        h("span", {}, length(piece.b - piece.a)), role === "lost" ? h("em", {}, text("role_lost")) : null));
    }
    if (!model.turn.ended) {
      const x = scale.x(model.whole);
      if (x <= scale.width + 1) result.push(h("i", { class: "now", style: `left:${(x - 2).toFixed(1)}px` }));
    }
    parts.over.replaceChildren(...result);
  }

  /* The whole turn in one thin strip: shows where the zoomed part is, and moves it. */
  function drawSlider(scale, zoomed) {
    parts.slider.hidden = !zoomed;
    if (!zoomed) return;
    const wide = scale.width, a = (scale.from / scale.all) * wide, b = (scale.to / scale.all) * wide;
    if (!parts.slider.firstChild) {
      const grip = (key) => h("i", { class: "grip " + key, role: "slider", tabindex: "0", "data-key": key, "data-grip": key, "aria-label": text(key), "aria-valuemin": "0" });
      parts.pane = h("div", { class: "pane", "data-grip": "move" });
      parts.grips = [grip("windowFrom"), grip("windowTo")];
      parts.back = h("div", { class: "back" });
      parts.rail = h("div", { class: "track", dir: "ltr" }, parts.back, parts.pane, ...parts.grips);
      parts.slider.append(h("span", { class: "name" }, text("wholeTurn")), parts.rail);
    }
    put(parts.back, [model.key, model.turn.ended || Math.round(model.whole), Math.round(wide), view.fold], () => {
      const amount = Math.max(12, Math.round(wide / 14)), list = [];
      for (let i = 0; i < amount; i++) {
        const from = unbend(scale.list, (scale.all * i) / amount), to = unbend(scale.list, (scale.all * (i + 1)) / amount), sums = count(model.counted, from, to);
        for (const role in sums) sums[role] = role === "other" ? 0 : sums[role] / Math.max(1e-6, to - from);
        list.push({ x: (wide * i) / amount, to: (wide * (i + 1)) / amount, sums });
      }
      return stack(list, wide);
    });
    parts.pane.style.cssText = `left:${a}px;width:${Math.max(6, b - a)}px`;
    parts.grips.forEach((grip, i) => {
      grip.style.left = (i ? b : a) + "px";
      grip.setAttribute("aria-valuemax", String(Math.round(model.whole)));
      grip.setAttribute("aria-valuenow", String(Math.round(scale.t(i ? wide : 0))));
      grip.setAttribute("aria-valuetext", moment(scale.t(i ? wide : 0)));
    });
  }

  // Drawing: a step, the longest, the cache -------------------------------------------------------
  function nameOf(span) {
    if (span.kind === "tool") return span.hands ? text("waitsAgents") : span.label || text("tool");
    if (span.kind === "retry") return span.label ? text("retryCode", { code: span.label }) : text("retry");
    if (span.kind === "steps") return text("rolled", { count: number(span.steps || 0) });
    return text(span.kind);
  }
  function facts(span) {
    const result = [];
    if (span.kind === "approval" || span.kind === "question") if (span.label) result.push([span.label]);
    if (span.waited > 0.05) result.push([text("waited", { time: length(span.waited) })]);
    if (span.cached !== undefined || span.fresh !== undefined) result.push([text("cacheLine", { cached: short(span.cached), fresh: short(span.fresh) })]);
    if (span.cause) result.push([causeOf(span), cold(span) ? "warn" : ""]);
    if (span.saved) result.push([text("slotSaved", { count: short(span.saved) })]);
    if (span.restored) result.push([text("slotRestored", { count: short(span.restored) })]);
    if (span.stopped) result.push([text("stopped"), "warn"]);
    if (span.failed) result.push([text("failed"), "bad"]);
    if (span.open) result.push([text("running")]);
    return result;
  }
  const chosenStep = () => {
    if (!view.step) return null;
    for (const lane of model.lanes) {
      const span = lane.spans.find((row) => keyOf(row) === view.step);
      if (span) return { span, lane };
    }
    return null;
  };
  function drawStep() {
    const found = chosenStep(), waves = !found && drawn.units.some((unit) => unit.heap && unit.spans.length > 3);
    put(parts.step, [Workroom.language, view.step, found && Math.round((found.span.end - found.span.start) * 10), waves], () => {
      if (!found) return h("span", { class: "hint" }, text(waves ? "hintHeaps" : "hint"));
      const { span, lane } = found, button = parts.button;
      return [dot(span.hands ? "agents" : span.kind === "steps" ? "other" : ROLE_OF[span.kind]),
        h("div", { class: "step-text" }, h("b", { dir: "auto" }, nameOf(span)), h("strong", {}, length(span.end - span.start)),
          h("span", {}, [lane.agent ? lane.name : null, text("start", { at: moment(span.start) })].filter(Boolean).join(" · ")),
          facts(span).map(([line, tone]) => h("span", { class: tone || "", dir: "auto" }, line))),
        h("span", { class: "zoom" }, button("prev", "‹", () => walk(-1), { "aria-label": text("prevStep"), title: text("prevStep") }),
          button("near", text("near"), () => near(span)), button("next", "›", () => walk(1), { "aria-label": text("nextStep"), title: text("nextStep") })),
        button("close", "×", () => { view.step = null; render(); }, { class: "close", "aria-label": text("close"), title: text("close") })];
    });
  }
  function drawLong(scale) {
    const from = scale.t(0), to = scale.t(scale.width), zoomed = view.from !== null;
    const list = model.steps.filter((span) => span.end > from && span.start < to && (!view.only || ROLE_OF[span.kind] === view.only)).sort((a, b) => own(b) - own(a));
    const shown = list.slice(0, view.more ? 24 : 6), most = shown.length ? Math.max(0.001, own(shown[0])) : 1;
    put(parts.long, [Workroom.language, model.turn.id, zoomed, view.only, view.more, view.step, shown.map((span) => [keyOf(span), length(own(span))]), list.length > 6], () => [
      h("h2", {}, text(zoomed ? "longestHere" : "longest"), view.only ? h("small", {}, text("role_" + view.only)) : null),
      model.rolled ? h("p", { class: "note" }, text("rolledNote")) : null,
      list.length ? h("ol", {}, shown.map((span) => h("li", {}, h("button", { type: "button", class: "row", "data-key": keyOf(span), "aria-current": keyOf(span) === view.step ? "true" : null, onclick: () => show(span) },
        dot(ROLE_OF[span.kind]),
        h("span", { class: "row-name" }, h("b", { dir: "auto" }, nameOf(span)), mainLane(span) ? (ROLE_OF[span.kind] === "you" && span.label ? h("small", { dir: "auto" }, span.label) : null) : h("small", { dir: "auto", title: model.names[span.lane] }, model.names[span.lane])),
        h("span", { class: "row-at" }, moment(span.start)),
        h("span", { class: "row-bar", "aria-hidden": "true" }, h("i", { class: "r-" + ROLE_OF[span.kind], style: `width:${Math.max(1.5, (100 * own(span)) / most)}%` })),
        h("strong", {}, length(own(span))))))) : h("p", { class: "note" }, text("noSteps")),
      list.length > 6 ? parts.button("more", text(view.more ? "less" : "more"), () => { view.more = !view.more; render(); }, { class: "link" }) : null,
    ]);
  }
  function drawCache() {
    const lanes = model.lanes.filter((lane) => lane.calls), known = lanes.filter((lane) => lane.known);
    const kept = known.reduce((sum, lane) => sum + lane.cached, 0), fresh = known.reduce((sum, lane) => sum + lane.fresh, 0), calls = lanes.reduce((sum, lane) => sum + lane.calls, 0);
    const lost = model.steps.filter((span) => cold(span) || (span.cause === "first" && span.fresh > (span.cached || 0) * 0.4)).sort((a, b) => (b.fresh || 0) - (a.fresh || 0)), bad = lost.filter((span) => span.cause !== "first");
    parts.cache.hidden = !calls;
    if (!calls) return;
    put(parts.cache, [Workroom.language, model.turn.id, kept, fresh, calls, lost.length, view.step], () => {
      const share = (100 * kept) / Math.max(1, kept + fresh), exact = share > 99 && share < 100 ? 99 : Math.round(share);
      const head = [h("h2", {}, text("cacheTitle"))];
      if (!known.length) return [...head, h("p", { class: "note" }, text("cacheNone")), h("p", { class: "note" }, text("calls", { count: number(calls) }))];
      return [...head,
        h("p", { class: "verdict" }, h("i", { class: "sign " + (bad.length ? "cold" : "good"), "aria-hidden": "true" }, bad.length ? "↻" : "✓"), h("b", {}, bad.length ? text("cacheLost", { count: number(bad.length) }) : text("cacheKept"))),
        h("div", { class: "cache-bar", "aria-hidden": "true" }, h("i", { class: "kept", style: `flex-grow:${kept}` }), h("i", { class: "r-read", style: `flex-grow:${fresh}` })),
        h("p", { class: "cache-line" }, h("span", {}, text("cacheKeptPart", { share: percent(exact), count: short(kept) })), h("span", {}, dot("read"), text("cacheFresh", { count: short(fresh) }))),
        lost.length ? h("ol", {}, lost.slice(0, 4).map((span) => h("li", {}, h("button", { type: "button", class: "row lost", "data-key": "lost" + keyOf(span), "aria-current": keyOf(span) === view.step ? "true" : null, onclick: () => show(span) },
          h("span", { class: "row-at" }, moment(span.start)), h("span", { class: "row-name" }, h("b", {}, causeOf(span)), mainLane(span) ? null : h("small", { dir: "auto", title: model.names[span.lane] }, model.names[span.lane])),
          h("strong", {}, text("tokens", { count: short(span.fresh) })))))) : null,
        lanes.length > 1 ? h("table", {}, h("thead", {}, h("tr", {}, ["agent", "callsHead", "keptHead", "freshHead"].map((key) => h("th", { scope: "col" }, text(key))))),
          h("tbody", {}, lanes.map((lane) => h("tr", {}, h("th", { scope: "row", dir: "auto" }, lane.name), h("td", {}, number(lane.calls)),
            h("td", {}, lane.known ? percent(Math.floor((100 * lane.cached) / Math.max(1, lane.cached + lane.fresh))) : "—"), h("td", {}, lane.known ? short(lane.fresh) : "—")))))
          : h("p", { class: "note" }, text("calls", { count: number(calls) }))];
    });
  }

  // Moving about ----------------------------------------------------------------------------------
  function soon() {
    if (!frame) frame = requestAnimationFrame(() => { frame = 0; render(); });
  }
  function setWindow(from, to) {
    const { list, all } = drawn.scale, least = Math.min(all, 0.5);
    let wide = Math.min(all, Math.max(least, to - from)), start = from + (to - from - wide) / 2;
    start = Math.min(all - wide, Math.max(0, start));
    if (wide >= all * 0.999) view.from = view.to = null;
    else {
      view.from = unbend(list, start);
      view.to = unbend(list, start + wide);
    }
    soon();
  }
  function fit() {
    view.from = view.to = null;
    render();
  }
  function zoom(by, x = null) {
    const { from, to, ratio, width } = drawn.scale;
    let at = x === null ? width / 2 : x;
    const found = x === null && chosenStep();
    if (found) {
      const middle = drawn.scale.x((found.span.start + found.span.end) / 2);
      if (middle > 0 && middle < width) at = middle;
    }
    const point = from + at / ratio, wide = (to - from) / by;
    setWindow(point - (at / width) * wide, point - (at / width) * wide + wide);
  }
  const pan = (part) => {
    const { from, to } = drawn.scale, by = (to - from) * part;
    setWindow(from + by, to + by);
  };
  /* Around a step, with some of what was before and after it. */
  function near(span) {
    const { list } = drawn.scale, a = bend(list, span.start), b = bend(list, span.end), long = Math.max(b - a, 0.25);
    setWindow(a - long * 1.1, b + long * 1.1);
  }
  function show(span) {
    const lane = model.lanes.find((row) => row.spans.includes(span));
    view.step = keyOf(span);
    view.lane = lane ? lane.id : "main";
    const { scale } = drawn, x = scale.x(span.start), to = scale.x(span.end);
    if (to - x < BAR || to < 20 || x > scale.width - 20) near(span);
    render();
  }
  function walk(by) {
    const lane = model.lanes.find((row) => row.id === view.lane) || model.lanes[0], list = lane.spans.filter((span) => !view.only || ROLE_OF[span.kind] === view.only);
    if (!list.length) return;
    const { scale } = drawn, at = list.findIndex((span) => keyOf(span) === view.step);
    let next = at + by;
    if (at < 0) next = by > 0 ? Math.max(0, list.findIndex((span) => span.end > scale.t(0))) : list.length - 1;
    const span = list[Math.min(list.length - 1, Math.max(0, next))];
    view.step = keyOf(span);
    const x = scale.x(span.start), to = scale.x(span.end);
    if (view.from !== null && (x < 0 || to > scale.width)) {
      const { from, to: end } = scale, wide = end - from, middle = bend(scale.list, (span.start + span.end) / 2);
      setWindow(middle - wide / 2, middle + wide / 2);
    }
    render();
  }
  function changeLane(by) {
    const at = Math.max(0, model.lanes.findIndex((row) => row.id === view.lane)), lane = model.lanes[Math.min(model.lanes.length - 1, Math.max(0, at + by))];
    const found = chosenStep(), time = found ? found.span.start : drawn.scale.t(0);
    view.lane = lane.id;
    const near = lane.spans.reduce((best, span) => (!best || Math.abs(span.start - time) < Math.abs(best.start - time) ? span : best), null);
    if (near) view.step = keyOf(near);
    render();
  }

  function listen() {
    const { plot, tip } = parts;
    const inside = (event) => event.clientX - parts.lay.getBoundingClientRect().left;
    let from = null, shut = 0;
    plot.addEventListener("pointermove", (event) => {
      pointer = { x: event.clientX, y: event.clientY };
      if (from) {
        const x = Math.min(trackWidth(), Math.max(0, inside(event)));
        from.wide = Math.abs(x - from.x) > 5;
        if (from.wide) {
          tip.hidden = true;
          parts.brush.hidden = false;
          parts.brush.style.cssText = `left:${Math.min(x, from.x)}px;width:${Math.abs(x - from.x)}px`;
          from.to = x;
        }
      }
      hover();
    });
    plot.addEventListener("pointerleave", () => { if (!from) { pointer = null; hover(); } });
    plot.addEventListener("pointerdown", (event) => {
      if (event.button || event.pointerType === "touch" || inside(event) < 0 || inside(event) > trackWidth()) return;
      from = { x: inside(event), wide: false };
      plot.setPointerCapture(event.pointerId);
    });
    plot.addEventListener("pointerup", () => {
      const done = from;
      from = null;
      parts.brush.hidden = true;
      if (!done?.wide) return;
      shut = Date.now();
      const { scale } = drawn, a = Math.min(done.x, done.to), b = Math.max(done.x, done.to);
      setWindow(scale.from + a / scale.ratio, scale.from + b / scale.ratio);
    });
    plot.addEventListener("pointercancel", () => { from = null; parts.brush.hidden = true; });
    plot.addEventListener("click", (event) => {
      if (Date.now() - shut < 250) return;
      const name = event.target.closest?.("[data-name]"), lane = name && model.lanes.find((row) => row.id === name.dataset.name);
      if (lane?.agent) return near({ start: lane.from + (lane.to - lane.from) * 0.32, end: lane.to - (lane.to - lane.from) * 0.32 });
      const unit = under(event.clientX, event.clientY);
      if (!unit) return;
      view.lane = unit.lane.id;
      if (unit.heap && unit.spans.length > 1) return dive(unit, inside(event));
      if (unit.wait) return near(unit);
      view.step = keyOf(unit.spans[0]);
      render();
    });
    plot.addEventListener("dblclick", (event) => {
      const unit = under(event.clientX, event.clientY);
      if (unit && !unit.heap && !unit.mark) near(unit);
    });
    plot.addEventListener("wheel", (event) => {
      const side = event.shiftKey ? event.deltaY || event.deltaX : Math.abs(event.deltaX) > Math.abs(event.deltaY) ? event.deltaX : 0;
      if (event.ctrlKey || event.metaKey) {
        event.preventDefault();
        zoom(Math.exp(-Math.max(-120, Math.min(120, event.deltaY)) / 300), Math.max(0, inside(event)));
      } else if (side && view.from !== null) {
        event.preventDefault();
        pan(side / 900);
      }
    }, { passive: false });
    plot.addEventListener("keydown", (event) => {
      if (event.altKey || event.ctrlKey || event.metaKey) return;
      const does = { ArrowRight: () => (event.shiftKey ? pan(0.2) : walk(1)), ArrowLeft: () => (event.shiftKey ? pan(-0.2) : walk(-1)), ArrowDown: () => changeLane(1), ArrowUp: () => changeLane(-1),
        "+": () => zoom(2), "=": () => zoom(2), "-": () => zoom(0.5), 0: fit, Enter: () => { const found = chosenStep(); if (found) near(found.span); },
        Escape: () => { if (view.step) view.step = null; else view.from = view.to = null; render(); } }[event.key];
      if (!does) return;
      event.preventDefault();
      tip.hidden = true;
      pointer = null;
      does();
    });
    plot.addEventListener("focus", () => { if (plot.matches(":focus-visible") && !view.step) walk(1); });

    // The strip under the lanes: its ends and the part between them can be dragged.
    let grip = null;
    const { slider } = parts;
    slider.addEventListener("pointerdown", (event) => {
      const rail = parts.rail.getBoundingClientRect(), { scale } = drawn, x = event.clientX - rail.left;
      if (event.button || x < -8 || x > rail.width + 8) return;
      const kind = event.target.dataset?.grip || "jump";
      grip = { kind, x, from: scale.from, to: scale.to, start: (x / rail.width) * scale.all };
      slider.setPointerCapture(event.pointerId);
      if (kind.startsWith("window")) event.target.focus();
      event.preventDefault();
    });
    slider.addEventListener("pointermove", (event) => {
      if (!grip) return;
      const rail = parts.rail.getBoundingClientRect(), { scale } = drawn, x = Math.min(rail.width, Math.max(0, event.clientX - rail.left)), at = (x / rail.width) * scale.all, by = ((x - grip.x) / rail.width) * scale.all;
      if (grip.kind === "move") setWindow(grip.from + by, grip.to + by);
      else if (grip.kind === "windowFrom") setWindow(Math.min(at, grip.to - 0.5), grip.to);
      else if (grip.kind === "windowTo") setWindow(grip.from, Math.max(at, grip.from + 0.5));
      else if (Math.abs(x - grip.x) > 4) setWindow(Math.min(grip.start, at), Math.max(grip.start, at));
    });
    const drop = () => { grip = null; };
    slider.addEventListener("pointerup", drop);
    slider.addEventListener("pointercancel", drop);
    slider.addEventListener("keydown", (event) => {
      const which = event.target.dataset?.grip, by = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1, PageDown: -5, PageUp: 5 }[event.key];
      if (!which || !by) return;
      event.preventDefault();
      const { from: a, to: b, all } = drawn.scale, step = (all / 100) * by;
      if (which === "windowFrom") setWindow(Math.min(b - 0.5, Math.max(0, a + step)), b);
      else setWindow(a, Math.max(a + 0.5, Math.min(all, b + step)));
    });

    for (const type of ["pointerover", "focusin"]) parts.budget.addEventListener(type, (event) => {
      const target = event.target.closest?.("[data-hint]");
      if (!target || (type === "focusin" && !target.matches(":focus-visible"))) return;
      const box = target.getBoundingClientRect();
      fillTip([h("p", {}, text(target.dataset.hint))], box.left, box.bottom - 8);
    });
    for (const type of ["pointerout", "focusout"]) parts.budget.addEventListener(type, () => { tip.hidden = true; });
    new ResizeObserver(() => soon()).observe(document.documentElement);
  }
  /* Into a heap: near enough for its steps to become bars. */
  function dive(unit, x) {
    const { scale } = drawn, rough = unit.spans.every((span) => span.kind === "steps");
    const at = scale.from + x / scale.ratio, close = [...unit.spans].sort((a, b) => Math.abs(bend(scale.list, a.start) - at) - Math.abs(bend(scale.list, b.start) - at)).slice(0, 12);
    const mean = close.reduce((sum, span) => sum + span.end - span.start, 0) / close.length;
    const wide = rough ? (scale.to - scale.from) / 4 : Math.min((scale.to - scale.from) / 2, Math.max(1, (mean * scale.width) / 90));
    setWindow(at - (x / scale.width) * wide, at + (1 - x / scale.width) * wide);
  }

  // The tooltip ------------------------------------------------------------------------------------
  function under(x, y) {
    const element = document.elementFromPoint(x, y)?.closest?.("[data-unit]");
    return element && parts.plot.contains(element) ? drawn.units[Number(element.dataset.unit)] : null;
  }
  function hover() {
    const { line, tip } = parts;
    if (!pointer) {
      line.hidden = true;
      if (tip.dataset.from === "plot") tip.hidden = true;
      return;
    }
    const x = pointer.x - parts.lay.getBoundingClientRect().left, { scale } = drawn;
    line.hidden = x < 0 || x > scale.width;
    line.style.left = x + "px";
    line.firstChild.textContent = mark(scale.t(x), scale.ratio > 40 ? 0.1 : 1);
    line.classList.toggle("back", x > scale.width - 60);
    if (!parts.brush.hidden) return;
    const unit = under(pointer.x, pointer.y);
    parts.plot.style.cursor = unit?.heap ? "zoom-in" : unit ? "pointer" : "";
    if (!unit) {
      tip.hidden = true;
      return;
    }
    fillTip(unit.heap && unit.spans.length > 1 ? heapTip(unit, x) : unit.mark ? markTip(unit) : barTip(unit), pointer.x, pointer.y);
    tip.dataset.from = "plot";
  }
  const lines = (rows) => rows.map(([line, tone]) => h("p", { class: tone || "", dir: "auto" }, line));
  const titled = (role, name, time) => h("div", { class: "tip-title" }, dot(role), h("b", { dir: "auto" }, name), h("strong", {}, time));
  function barTip(unit) {
    const span = unit.spans[0], long = unit.end - unit.start;
    if (unit.wait) return [titled("agents", waited(unit), length(long)), h("p", { class: "soft" }, text("start", { at: moment(unit.start) }))];
    return [titled(ROLE_OF[span.kind] || "other", nameOf(span), length(span.end - span.start)),
      h("p", { class: "soft" }, [unit.lane.agent ? unit.lane.name : null, text("start", { at: moment(span.start, long < 1 ? 0.1 : 1) })].filter(Boolean).join(" · ")), ...lines(facts(span))];
  }
  function markTip(unit) {
    return [h("p", { class: "soft" }, [unit.lane.agent ? unit.lane.name : null, moment(unit.start)].filter(Boolean).join(" · ")),
      ...unit.spans.slice(0, 5).flatMap((span) => [titled(ROLE_OF[span.kind] || "other", nameOf(span), length(span.end - span.start)), ...lines(facts(span).filter(([, tone]) => tone))]),
      unit.spans.length > 5 ? h("p", { class: "soft" }, text("andMore", { count: number(unit.spans.length - 5) })) : null].filter(Boolean);
  }
  /* A stretch of a heap: what its time went on, and which tools ran in it. */
  function heapTip(unit, x) {
    const column = unit.columns.find((row) => x - unit.x <= row.to) || unit.columns[unit.columns.length - 1], { a, b } = column;
    const spans = unit.spans.filter((span) => overlap(span.start, span.end, a, b) > 0 || (span.start >= a && span.start < b));
    const tools = {};
    for (const span of spans) if (span.kind === "tool") tools[span.label] = (tools[span.label] || 0) + 1;
    const amount = spans.reduce((sum, span) => sum + (span.kind === "steps" ? span.steps || 0 : 1), 0), rough = spans.some((span) => span.kind === "steps");
    const named = Object.entries(tools).sort((p, q) => q[1] - p[1]);
    return [h("div", { class: "tip-title" }, h("b", { dir: "ltr" }, moment(a, b - a < 2 ? 0.1 : 1) + " – " + moment(b, b - a < 2 ? 0.1 : 1)), h("strong", {}, (rough ? "≈ " : "") + text("steps", { count: number(amount) }))),
      ...ROLES.filter((role) => column.sums[role] > 0.01).map((role) => h("div", { class: "tip-row" }, dot(role), h("span", {}, text("role_" + role)), h("strong", {}, length(column.sums[role] * (b - a))))),
      named.length ? h("p", { class: "soft" }, named.slice(0, 4).map(([name, times]) => name + (times > 1 ? " ×" + number(times) : "")).join(", ") + (named.length > 4 ? " …" : "")) : null,
      h("p", { class: "soft" }, text(rough ? "rolledTip" : "dive"))].filter(Boolean);
  }
  function fillTip(content, x, y) {
    const { tip } = parts;
    tip.replaceChildren(...content);
    tip.dataset.from = "";
    tip.hidden = false;
    const wide = tip.offsetWidth, tall = tip.offsetHeight, room = document.documentElement;
    tip.style.left = Math.max(8, x + 14 + wide > room.clientWidth - 8 ? x - wide - 14 : x + 14) + "px";
    tip.style.top = Math.max(8, y + 18 + tall > innerHeight - 8 ? y - tall - 12 : y + 18) + "px";
  }

  Workroom.onData((data) => {
    view.turns = Array.isArray(data.timeline) ? data.timeline : [];
    if (view.picked && !view.turns.some((turn) => turn.id === view.picked)) view.picked = null;
    for (const id of ready.keys()) if (!view.turns.some((turn) => turn.id === id)) ready.delete(id);
    render();
  });
  // A turn that runs moves on by itself: its clock and its open steps.
  setInterval(() => {
    if (!behind() && view.turns.some((turn) => !turn.ended)) render();
  }, 1000);
})();
