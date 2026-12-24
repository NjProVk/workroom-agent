/* What a turn's time went on: a built-in extension with a tab of its own and two views, picked in
   Settings -> Extensions. "steps" (steps.js) tells a turn as a list of steps, each with its place in
   time; "lanes" (lanes.js) gives every agent a strip of its own and shows more figures. This file is
   what the two share: a turn's record made ready, numbers and times in the reader's language, and
   what the page is drawn on. It sees only the turns' timing and the chat's status. */
const Timeline = (() => {
  "use strict";
  const KEPT = 600; // spans earlier versions of the app kept of a turn: the newest ones
  const RTL = ["ar", "ur", "he", "fa"];
  const text = (key, values) => Workroom.t(key, values);
  const capital = (line) => line.charAt(0).toLocaleUpperCase(Workroom.language) + line.slice(1);

  // Numbers and times -----------------------------------------------------------------------------
  const made = new Map();
  function format(kind, options, value) {
    const key = kind + Workroom.language + JSON.stringify(options);
    try {
      if (!made.has(key)) made.set(key, new Intl[kind](Workroom.language, options));
      return made.get(key).format(value);
    } catch {
      return String(value);
    }
  }
  const number = (value, digits = 0) => format("NumberFormat", { maximumFractionDigits: digits }, value);
  function short(value) {
    const amount = Number(value) || 0;
    if (amount >= 1e6) return number(amount / 1e6, 1) + "M";
    if (amount >= 1000) return number(amount / 1000, 1) + "K";
    return number(amount);
  }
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
    const point = number(0.5, 1).replace(/[\d٠-٩०-९۰-۹০-৯]/g, "") || ".", two = (part) => String(part).padStart(2, "0");
    const hours = Math.floor(value / 3600), minutes = Math.floor(value / 60) % 60, rest = value % 60;
    const tail = two(Math.floor(rest)) + (digits ? point + Math.floor((rest % 1) * 10 + 0.001) : "");
    return (hours ? hours + ":" + two(minutes) : minutes) + ":" + tail;
  }
  /* On an axis that ends within a minute, plain seconds. */
  const mark = (seconds, step, last) => (last < 60 ? number(seconds, step < 1 ? 1 : 0) + " " + text("seconds") : moment(seconds, step));
  /* A piece of its own in a page read from right to left: Urdu's "08:32 PM" would give its PM to the time after it. */
  const clock = (seconds) => {
    const said = format("DateTimeFormat", { hour: "2-digit", minute: "2-digit" }, new Date(seconds * 1000));
    return Workroom.direction === "rtl" ? "\u2068" + said + "\u2069" : said;
  };
  function day(seconds, month = "short") {
    const midnight = (date) => new Date(date.getFullYear(), date.getMonth(), date.getDate());
    const date = new Date(seconds * 1000), back = Math.round((midnight(new Date()) - midnight(date)) / 864e5);
    if (back === 0 || back === 1) {
      try {
        return new Intl.RelativeTimeFormat(Workroom.language, { numeric: "auto" }).format(-back, "day");
      } catch { /* a date will do */ }
    }
    return format("DateTimeFormat", { day: "numeric", month }, date);
  }
  /* Whole per cents that make exactly 100. */
  function shares(values) {
    const total = values.reduce((sum, value) => sum + value, 0) || 1;
    const exact = values.map((value) => (100 * value) / total), whole = exact.map(Math.floor);
    const order = exact.map((value, at) => [value - whole[at], at]).sort((a, b) => b[0] - a[0]);
    for (let left = 100 - whole.reduce((sum, value) => sum + value, 0), at = 0; left > 0 && at < order.length; left--, at++) whole[order[at][1]]++;
    return whole;
  }

  // A turn's record -------------------------------------------------------------------------------
  /* Changes with anything a view draws, except the clock of a turn that runs. */
  const spansOf = (turn) => (Array.isArray(turn.spans) ? turn.spans : []).filter((span) => span && Number.isFinite(span.start));
  function signature(turn) {
    const spans = spansOf(turn), last = spans[spans.length - 1];
    return [turn.id, spans.length, turn.ended, last?.start, last?.end, spans.filter((span) => !span.end).length, JSON.stringify(turn.after || 0)].join();
  }
  /* The spans in order, inside the turn's own time, what is open going on until now. `again` is how
     many tokens of a prompt the server read once more though it had them, 0 when it read only new
     text: the engine says it (turn_timeline.py, read_again), and for turns kept before it did it is worked
     out here. `lost` is how much of the turn's beginning is not in the record; `after` the agents that worked
     on after the turn's end: that time is not the turn's. */
  function record(turn) {
    const from = turn.started, to = Math.max(from + 0.01, turn.ended || Date.now() / 1000), readings = new Map(), spans = [], all = spansOf(turn), after = {};
    for (const span of all) {
      if (turn.ended && span.start > turn.ended) {
        // Kept by earlier versions: a subagent's steps from after the answer.
        if (span.lane?.startsWith("agent:")) after[span.lane] = { label: all.find((one) => one.lane === span.lane && one.kind === "run")?.label, until: Math.max(after[span.lane]?.until || 0, span.end || span.start) };
        continue;
      }
      const start = Math.max(from, span.start), row = { ...span, start, end: Math.max(start, Math.min(to, span.end || to)), open: !span.end };
      if (span.kind === "prompt") {
        // Earlier versions wrote each reading down twice, once as long as the whole call: the shorter is right.
        const key = span.lane + "|" + span.start, twin = readings.get(key);
        if (twin) {
          if (row.end < twin.end) Object.assign(twin, { cached: undefined, fresh: undefined, cause: undefined }, row, { twin: true });
          continue;
        }
        readings.set(key, row);
      }
      spans.push(row);
    }
    spans.sort((a, b) => a.start - b.start || b.end - a.end);
    // What the server should have kept is the same agent's prompt before this one.
    const held = new Map(), refused = new Set();
    for (const span of spans) {
      if (span.kind === "retry") refused.add(span.lane);
      if (span.kind === "steps") held.delete(span.lane); // its calls are told as sums only
      if (span.kind !== "prompt" || span.summary || (span.cached === undefined && span.fresh === undefined)) continue;
      if (span.cause === undefined && !span.twin) continue; // a summary of the time before they were marked
      const cached = span.cached || 0, fresh = span.fresh || 0, before = held.get(span.lane);
      // With nothing to compare it with and nothing changed, much read anew may be just a long message.
      const again = span.cause === "first" ? 0 : before !== undefined ? Math.min(fresh, before - cached) : span.cause ? fresh : 0;
      // A turn's end alone costs a few thousand tokens: that is usual, and nothing to tell about.
      if (span.cause === "" && (refused.has(span.lane) || turn.cloud)) span.why = refused.has(span.lane) ? "refused" : "cloud";
      refused.delete(span.lane);
      if (span.again === undefined) span.again = again > 2000 && again > 0.1 * (cached + fresh) ? again : 0;
      held.set(span.lane, cached + fresh);
    }
    const first = spans.length ? spans[0].start - from : 0;
    return { from, to, spans, after: { ...after, ...turn.after }, lost: all.length >= KEPT && first > Math.max(5, (to - from) * 0.02) ? first : 0 };
  }
  /* What went on outside the turn's own time, a line for each: how long the user had waited before it, for an engine that had
     to start, and who was still at work after the answer (for how long, when that is known). */
  function around(turn, told) {
    const wait = turn.started - turn.asked, rows = turn.ended ? Object.entries(told.after).filter(([, row]) => !row.until || row.until - turn.ended >= 1) : [];
    return [wait >= 1 ? text("before", { time: length(wait) }) : "",
      rows.length ? text("after", { names: rows.map(([lane, row]) => (row.label || unnamed(lane)) + (row.until ? " (" + length(row.until - turn.ended) + ")" : "")).join(", ") }) : ""].filter(Boolean);
  }
  /* One turn that cannot be made ready or drawn is told without its steps: the others stay, and so does the page. */
  const broken = new Set();
  const sound = (prepare) => (turn) => {
    const sign = signature(turn);
    if (!broken.has(sign)) try {
      return prepare(turn);
    } catch (error) {
      console.error(error);
      broken.add(sign);
    }
    return prepare({ ...turn, started: Number.isFinite(turn.started) ? turn.started : 0, spans: [], after: undefined });
  };
  /* The same for its drawing; current: the turn that was being drawn. */
  const drawing = (draw, current) => () => {
    try {
      draw();
    } catch (error) {
      const turn = current(), sign = turn && signature(turn);
      if (!turn || broken.has(sign)) throw error;
      console.error(error);
      broken.add(sign);
      draw();
    }
  };
  /* Why a prompt was read again. The app notes what had changed in it; when nothing had, the server lost its cache itself. */
  function causeOf(span) {
    if (span.causes) return Object.keys(span.causes).map((cause) => causeOf({ cause })).join(", ");
    const key = "cause_" + (span.cause || span.why || (span.cause === "" ? "evicted" : "other")), found = text(key);
    return found === key ? text("cause_other") : found;
  }
  /* How many times the server refused: a refusal and the pause after it are two spans of one try. */
  const refusals = (spans) => spans.filter((span) => !span.pause).length || spans.length;
  /* How many losses of the cache a span tells of: a step has its own, steps folded together the sum of theirs. */
  const losses = (span) => (span.kind === "steps" ? span.losses || 0 : span.again ? 1 : 0);
  /* Whether steps were folded before their losses were counted: then nobody knows of all of them. */
  const vague = (spans) => spans.some((span) => span.kind === "steps" && span.calls && span.losses === undefined);
  /* How much of what was asked came from the cache. Nearly all is not all: 99.6 % stays under a hundred while anything was read anew. */
  function kept(cached, fresh) {
    const part = (100 * cached) / Math.max(1, cached + fresh);
    return (fresh && part > 99 ? number(Math.floor(part * 10) / 10, 1) : number(Math.round(part))) + "%";
  }
  const unnamed = (lane) => text("agentUnnamed", { id: lane.replace(/^agent:/, "").slice(0, 6) });

  // For whoever hears the page --------------------------------------------------------------------
  /* The parts of a line as they are said: with a pause between them. */
  const said = (...parts) => parts.flat().filter(Boolean).join(", ");
  /* What still goes on counts its seconds, and a screen reader says the name of what has the focus each time it changes.
     Such a name (data-live) stays as it was when the focus came, until the focus goes on or the thing is over. */
  const settled = (element, attribute) => attribute === "aria-label" && element.hasAttribute("data-live") && element === document.activeElement;
  const usable = (element) => Boolean(element) && element.isConnected && !element.disabled && element.getClientRects().length > 0;
  /* What had the focus went away, is out of use or hidden: the first of these that can take it does. Not while the user is
     in another part of the app: the focus would be taken from there. */
  function refocus(element, ...others) {
    if (!element || !document.hasFocus() || (usable(element) && document.activeElement === element)) return;
    [element, ...others.flat()].find(usable)?.focus({ preventScroll: true });
  }

  // The page --------------------------------------------------------------------------------------
  /* The language and its direction, and whether the ground is dark: themes are many, so the colour itself is asked. */
  function ground() {
    const page = document.documentElement, language = String(Workroom.language || "en"), probe = document.createElement("i");
    page.lang = language;
    document.title = text("name");
    page.dir = Workroom.direction || (RTL.includes(language.slice(0, 2)) ? "rtl" : "ltr");
    probe.style.color = "var(--card, white)";
    document.body.append(probe);
    const color = getComputedStyle(probe).color, parts = (color.match(/[\d.]+/g) || [1, 1, 1]).slice(0, 3).map(Number);
    probe.remove();
    const [r, g, b] = color.startsWith("rgb") ? parts.map((part) => part / 255) : parts;
    page.dataset.ground = 0.3 * r + 0.59 * g + 0.11 * b < 0.5 ? "dark" : "light";
  }
  // Time goes the way the page is read: in Arabic and Urdu from right to left. The styles say start and end.
  const turned = () => document.documentElement.dir === "rtl";
  /* How far a point of the screen is from where the time begins in this box. */
  const along = (x, box) => (turned() ? box.right - x : x - box.left);
  /* The arrow key that goes on in time is the right one, or there the left one: told as if it were always the right one. */
  const arrow = (key) => (turned() ? { ArrowLeft: "ArrowRight", ArrowRight: "ArrowLeft" }[key] || key : key);
  /* Hands a view its turns whenever they change, and has it draw then and each second while one of
     them runs. Drawing waits for the screen's next frame: behind another tab there are none, so
     nothing is drawn until the tab is shown. Returns the way to ask for a drawing. */
  function follow(take, draw) {
    let turns = [], frame = 0;
    const soon = () => {
      if (!frame) frame = requestAnimationFrame(() => {
        frame = 0;
        ground();
        draw();
      });
    };
    Workroom.onData((data) => {
      turns = Array.isArray(data.timeline) ? data.timeline : [];
      take(turns);
      soon();
    });
    setInterval(() => { if (turns.some((turn) => !turn.ended)) soon(); }, 1000);
    new ResizeObserver(soon).observe(document.documentElement); // a scrollbar that came or went counts too
    return soon;
  }

  return { text, capital, format, number, short, length, moment, mark, clock, day, shares, signature, record, around, sound, drawing, causeOf, refusals, losses, vague, kept, unnamed, said, settled, refocus, along, arrow, follow };
})();
