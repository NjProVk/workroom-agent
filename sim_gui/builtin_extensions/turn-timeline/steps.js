/* The usual view of the timeline: a turn told as a list of steps, each with its place on one time
   axis. Short steps in a row are one line that can be opened; so can a subagent, which is told the
   same way. Every moment of the turn is counted once, for the thing the turn was waiting for right
   then, so the shares add up to the whole: of things that ran side by side it is the one that ended
   last. block.js comes before this file. */
(() => {
  "use strict";
  // In the order they are drawn next to each other: the colours were checked in all pairs.
  const KINDS = ["you", "retry", "queue", "slot", "prompt", "think", "write", "tool", "run", "other", "lost"];
  const MODEL = new Set(["queue", "slot", "prompt", "think", "write"]);
  const TICKS = [0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200, 14400, 28800, 86400];
  const MAX_ROWS = 14, FEW = 12;
  // The words of both views are the same; these kinds go by their longer names there.
  const LABEL = { tool: "role_tool", run: "role_agents", you: "role_you", retry: "role_server", other: "between", lost: "role_lost" };
  const REASON = { model: "model", prompt: "read", think: "think", write: "write", queue: "server", slot: "server", retry: "server", tool: "tool", run: "agents", you: "you" };

  const view = { turns: [], picked: null, scopes: [], order: "time", list: false, hot: null, tip: null, drag: null };
  const { text: t, capital, number, short, length, moment, mark, clock, day, shares, causeOf, refusals, losses, unnamed, said, settled, along, arrow } = Timeline;
  const label = (kind) => t(LABEL[kind] || kind);
  const cached = new Map();
  let root = null, tipBox = null, screen = null;

  /* A share that is there is never told as nothing. */
  const percent = (value, share) => (share > 0 && value < 1 ? "<1%" : number(value) + "%");

  // The record ----------------------------------------------------------------------------------------
  /* A turn's spans as steps: one call to the model (its reading, reasoning and writing) is one step,
     a tool is one, a subagent's run is one, pauses before new tries in a row are one. */
  function prepare(turn) {
    const key = Timeline.signature(turn);
    if (turn.ended && cached.get(turn.id)?.key === key) return cached.get(turn.id);
    const told = Timeline.record(turn), { from, to } = told, lost = told.lost && from + told.lost;
    const spans = told.spans.map((span) => ({ ...span, a: span.start, b: span.end }));

    const lanes = new Map();
    for (const span of spans) lanes.set(span.lane, [...(lanes.get(span.lane) || []), span]);
    const steps = new Map(), runs = [], ids = new Map();
    // Tools that ran together began at the same moment.
    const single = (id) => { ids.set(id, (ids.get(id) || 0) + 1); return id + ":" + ids.get(id); };
    for (const [lane, own] of lanes) {
      const list = [], agent = lane.startsWith("agent:");
      let call = null, pause = null;
      for (const span of own) {
        const put = (step) => { list.push({ lane, a: span.a, b: span.b, open: span.open, parts: [span], ...step, id: single(lane + ":" + step.kind + ":" + span.a) }); return list[list.length - 1]; };
        if (span.kind === "run") { runs.push({ lane, kind: "run", a: span.a, b: span.b, open: span.open, name: span.label, parts: [span], id: single(lane + ":run:" + span.a) }); continue; }
        if (MODEL.has(span.kind)) {
          pause = null;
          const opens = !call || span.a - call.b > 5 || (["queue", "slot", "prompt"].includes(span.kind) && call.parts.some((part) => ["prompt", "think", "write"].includes(part.kind)));
          if (opens) call = put({ kind: "call" });
          else {
            call.parts.push(span);
            call.b = Math.max(call.b, span.b);
            call.open = call.open || span.open;
          }
        } else if (span.kind === "retry") {
          call = null;
          if (pause && span.a - pause.b < 1) {
            pause.parts.push(span);
            pause.b = span.b;
            pause.open = span.open;
          } else pause = put({ kind: "retry" });
        } else if (span.kind === "steps") put({ kind: "pack" });
        else put({ kind: span.kind === "tool" ? "tool" : "you", name: span.label, failed: span.failed });
      }
      if (agent && !own.some((span) => span.kind === "run") && list.length)
        runs.push({ lane, kind: "run", a: own[0].a, b: Math.max(...own.map((span) => span.b)), open: false, name: "", parts: [], id: lane + ":run" });
      steps.set(lane, list);
    }
    // The tool that started a subagent is the subagent's own line: the same time under two names.
    const tools = steps.get("tools") || [];
    for (const run of runs) {
      if (run.parts[0]?.carried) continue; // begun in a turn before: no tool of this one started it
      // A subagent may wait its turn: its tool can begin earlier, but they end together.
      const apart = (tool) => (tool.open || run.open ? Number(tool.open !== run.open) * 5 : Math.abs(tool.b - run.b)) + Math.abs(tool.a - run.a) / 10;
      const twin = tools.filter((tool) => !tool.twin && tool.kind === "tool" && tool.a <= run.a + 2 && (tool.name === "delegate_task" ? apart(tool) < 60 : Math.abs(tool.a - run.a) < 2 && apart(tool) < 2))
        .sort((x, y) => apart(x) - apart(y))[0];
      if (twin) {
        twin.twin = true;
        run.a = Math.min(run.a, twin.a);
        run.b = Math.max(run.b, twin.b);
        run.failed = twin.failed;
      }
    }
    const main = [...(steps.get("model") || []), ...tools.filter((tool) => !tool.twin), ...(steps.get("you") || []), ...runs].sort((x, y) => x.a - y.a || y.b - x.b);
    const done = { key, turn, from, to, lost, spans, main, runs, steps, late: Timeline.late(turn, told) };
    done.whole = tell(done, { lane: null, a: from, b: to });
    cached.set(turn.id, done);
    return done;
  }

  const ready = Timeline.sound(prepare);

  /* What a stretch of the turn waited for, moment by moment: one owner at a time. */
  function path(steps, a, b, lost) {
    const parts = [];
    for (const step of steps) {
      if (step.kind === "run" && step.parts[0]?.carried) continue; // at work since a turn before: this one does not wait for it
      const rank = step.kind === "you" ? 4 : step.kind === "retry" || step.kind === "call" ? 3 : step.kind === "pack" ? 2 : 1;
      if (step.kind === "call" || step.kind === "retry") for (const span of step.parts) parts.push({ step, rank, kind: span.kind, a: Math.max(a, span.a), b: Math.min(b, span.b), end: step.b });
      else parts.push({ step, rank, kind: step.kind, a: Math.max(a, step.a), b: Math.min(b, step.b), end: step.b });
    }
    const live = parts.filter((part) => part.b > part.a).sort((x, y) => x.a - y.a);
    const cuts = [...new Set([a, b, ...(lost > a ? [Math.min(lost, b)] : []), ...live.flatMap((part) => [part.a, part.b])])].sort((x, y) => x - y);
    const result = [];
    let active = [], next = 0;
    for (let at = 0; at + 1 < cuts.length; at += 1) {
      const start = cuts[at], end = cuts[at + 1];
      active = active.filter((part) => part.b > start);
      while (next < live.length && live[next].a <= start) active.push(live[next++]);
      const best = active.reduce((top, part) => (!top || part.rank > top.rank || (part.rank === top.rank && part.end > top.end) ? part : top), null);
      if (best && best.kind === "pack") {
        // A pack knows only sums: its seconds are spread evenly over its length.
        const packs = active.filter((part) => part.kind === "pack"), mix = {};
        let all = 0;
        for (const { step } of packs)
          for (const [kind, sum] of Object.entries(step.parts[0].sums || {})) {
            const share = (sum / Math.max(0.001, step.b - step.a)) * (end - start);
            mix[kind] = (mix[kind] || 0) + share;
            all += share;
          }
        const fit = all > end - start ? (end - start) / all : 1;
        for (const kind of Object.keys(mix)) mix[kind] *= fit;
        if (all < end - start) mix.other = end - start - all;
        result.push({ a: start, b: end, mix, owners: packs.map((part) => part.step) });
      } else {
        const kind = best ? best.kind : end <= lost ? "lost" : "other", last = result[result.length - 1];
        if (last && !last.mix && last.kind === kind && last.owners[0] === best?.step) last.b = end;
        else result.push({ a: start, b: end, kind, owners: best ? [best.step] : [] });
      }
    }
    return result;
  }
  function sums(pieces) {
    const all = {};
    for (const piece of pieces)
      for (const [kind, value] of piece.mix ? Object.entries(piece.mix) : [[piece.kind, piece.b - piece.a]]) all[kind] = (all[kind] || 0) + value;
    return all;
  }

  /* A scope (the turn, a subagent, a stretch of either) as at most a screen of lines. */
  function tell(record, scope) {
    const { a, b, lane } = scope, size = b - a;
    const all = lane ? record.steps.get(lane) || [] : record.main;
    const steps = all.filter((step) => step.b >= a && step.a <= b && (Math.min(step.b, b) - Math.max(step.a, a) > 0.001 || step.b - step.a < 0.002));
    const pieces = path(steps, a, b, lane ? 0 : record.lost);
    const owned = new Map();
    for (const piece of pieces) for (const owner of piece.owners) owned.set(owner, [...(owned.get(owner) || []), piece]);

    const long = (step) => step.b - step.a;
    let lines;
    if (steps.length <= FEW) lines = steps.map((step) => [step]);
    else {
      const picked = new Set(steps.filter((step) => step.kind !== "pack" && (long(step) >= size * 0.025 || (step.kind === "you" && long(step) > 2)))
        .sort((x, y) => long(y) - long(x)).slice(0, 6));
      for (const step of steps.filter((one) => one.failed || one.kind === "retry" || reread(one)).sort((x, y) => long(y) - long(x)).slice(0, 3)) picked.add(step);
      lines = [];
      for (const step of steps) {
        const last = lines[lines.length - 1];
        if (picked.has(step)) lines.push([step]);
        else if (last && !picked.has(last[0])) last.push(step);
        else lines.push([step]);
      }
      // A long run of short steps is told in several lines, so that it shows how it went.
      const span = (line) => Math.max(...line.map((step) => step.b)) - line[0].a;
      while (lines.length < 9) {
        const at = lines.reduce((best, line, index) => (line.length > 5 && (best < 0 || span(line) > span(lines[best])) ? index : best), -1);
        if (at < 0 || (lines.length > 1 && span(lines[at]) < size * 0.2)) break;
        const line = lines[at], middle = line[0].a + span(line) / 2;
        const cut = Math.min(line.length - 2, Math.max(2, line.findIndex((step) => step.a >= middle)));
        lines.splice(at, 1, line.slice(0, cut), line.slice(cut));
      }
    }
    // A turn of one or two calls is told by what the model did in them.
    if (steps.length <= 2 && steps.every((step) => step.kind === "call"))
      lines = steps.flatMap((step) => step.parts.map((part) => [{ ...step, kind: "part", id: step.id + ":" + part.kind + part.start, a: part.a, b: part.b, open: part.open, parts: [part], of: step }]));

    const rows = lines.map((line) => {
      const start = Math.max(a, line[0].a), end = Math.min(b, Math.max(...line.map((step) => step.b)));
      const one = line.length === 1 ? line[0] : null;
      const own = one?.kind === "part" ? (owned.get(one.of) || []).filter((piece) => piece.kind === one.parts[0].kind && piece.b > one.a && piece.a < one.b)
        : [...new Set(line.flatMap((step) => owned.get(step) || []))];
      return { id: (one ? "" : "group:") + line[0].id, one, line, a: start, b: end, from: one ? one.a : start, to: one ? one.b : end, own, held: own.reduce((sum, piece) => sum + piece.b - piece.a, 0),
        open: line.some((step) => step.open), opens: one ? one.kind === "run" && (record.steps.get(one.lane) || []).length > 0 : line.length > 1 && line.length < steps.length };
    });
    for (const piece of pieces)
      if (!piece.mix && (piece.kind === "lost" || (piece.kind === "other" && piece.b - piece.a > Math.max(1, size * 0.04))))
        rows.push({ id: piece.kind + ":" + piece.a, gap: piece.kind, line: [], a: piece.a, b: piece.b, from: piece.a, to: piece.b, own: [piece], held: piece.b - piece.a });
    rows.sort((x, y) => x.a - y.a || y.b - x.b);
    return { ...scope, size, steps, pieces, rows, sums: sums(pieces) };
  }

  /* The longest single things, a subagent's own among them. */
  function longest(record, scope, told) {
    const lanes = scope.lane ? [scope.lane] : [...record.steps.keys()];
    const singles = [...(scope.lane ? [] : record.runs), ...lanes.flatMap((lane) => record.steps.get(lane) || [])].filter((step) => !step.twin && step.kind !== "pack")
      .flatMap((step) => (step.kind === "call" ? step.parts.map((part) => ({ ...step, kind: "part", id: step.id + ":" + part.kind + part.start, a: part.a, b: part.b, open: part.open, parts: [part], of: step })) : [step]))
      .filter((step) => step.b > scope.a && step.a < scope.b).sort((x, y) => y.b - y.a - (x.b - x.a)).slice(0, MAX_ROWS);
    return singles.map((step) => {
      const own = told.pieces.filter((piece) => piece.owners.includes(step.of || step) && piece.b > step.a && piece.a < step.b);
      const outer = step.lane.startsWith("agent:") && !scope.lane && step.kind !== "run";
      return { id: "long:" + step.id, one: step, line: [step], a: Math.max(scope.a, step.a), b: Math.min(scope.b, step.b), from: step.a, to: step.b, own, outer,
        held: own.reduce((sum, piece) => sum + piece.b - piece.a, 0), open: step.open, by: outer ? agentName(record, step) : "", opens: step.kind === "run" && (record.steps.get(step.lane) || []).length > 0 };
    });
  }
  function agentName(record, step) {
    const run = record.runs.find((one) => one.lane === step.lane && one.a <= step.a + 1 && one.b >= step.a) || record.runs.find((one) => one.lane === step.lane);
    return run?.name || unnamed(step.lane);
  }

  // The server's cache ----------------------------------------------------------------------------------
  const known = (span) => span.cached !== undefined || span.fresh !== undefined;
  const reread = (step) => step.kind === "call" && step.parts.some((span) => span.again);
  function cacheOf(record, scope) {
    const lane = scope.lane || "model";
    // A reading may take no time at all; it still belongs to the moment it is at.
    const own = record.spans.filter((span) => span.lane === lane && (span.b > scope.a || span.a >= scope.a) && (span.a < scope.b || span.b <= scope.b));
    const calls = own.filter((span) => span.kind === "prompt" && known(span)), packs = own.filter((span) => span.kind === "steps" && (span.calls || 0) > 0);
    const sum = (key) => [...calls, ...packs].reduce((all, span) => all + (span[key] || 0), 0);
    return { calls, packs, asked: own.filter((span) => span.kind === "prompt").length + packs.reduce((all, span) => all + span.calls, 0),
      told: calls.length + packs.length, cached: sum("cached"), fresh: sum("fresh"), vague: Timeline.vague(packs),
      // Over the whole turn a subagent's loss is one too, as in the other view.
      lost: (scope.lane ? own : record.spans.filter((span) => span.b >= scope.a && span.a <= scope.b)).filter(losses) };
  }

  // Words -------------------------------------------------------------------------------------------------
  function phase(step) {
    const spent = {};
    for (const part of step.parts) spent[part.kind] = (spent[part.kind] || 0) + part.b - part.a;
    const [kind, value] = Object.entries(spent).sort((x, y) => y[1] - x[1])[0];
    return value > (step.b - step.a) * 0.55 ? kind : null;
  }
  function count(line) {
    return line.reduce((all, step) => all + (step.kind !== "pack" ? 1 : step.lane === "model" ? step.parts[0].calls || 1 : step.parts[0].steps || 1), 0);
  }
  function named(row) {
    const { one, line } = row;
    if (row.gap) return { name: label(row.gap), kind: row.gap };
    if (!one || one.kind === "pack") {
      const uses = new Map();
      for (const step of line) if (step.kind === "tool" && step.name) uses.set(step.name, (uses.get(step.name) || 0) + 1);
      const top = [...uses].sort((x, y) => y[1] - x[1]).slice(0, 3).map(([tool, times]) => tool + (times > 1 ? " ×" + number(times) : ""));
      const again = line.reduce((sum, step) => sum + step.parts.reduce((all, part) => all + (part.again || 0), 0), 0);
      return { name: t("shortSteps", { count: number(count(line)) }), note: again ? t("againNote", { fresh: short(again) }) : top.join(", "), warn: again > 0, kind: "group" };
    }
    const span = one.parts[0];
    if (one.kind === "call") {
      const kind = phase(one), lost = one.parts.find((part) => part.again), cut = one.parts.some((part) => part.stopped);
      return { name: t("model"), note: lost ? t("againNote", { fresh: short(lost.again) }) : cut ? t("stopped") : kind ? label(kind) : "", warn: Boolean(lost), kind: "model" };
    }
    if (one.kind === "part") {
      const read = span.kind === "prompt" && known(span);
      return { name: label(span.kind), note: row.by || (span.again ? t("againNote", { fresh: short(span.again) }) : span.stopped ? t("stopped") : read ? t("cacheFresh", { count: short(span.fresh) }) : ""), warn: Boolean(span.again), kind: span.kind };
    }
    if (one.kind === "retry") {
      const tries = refusals(one.parts), codes = [...new Set(one.parts.map((part) => part.label).filter(Boolean))].join(", ");
      return { name: codes ? t("retryCode", { code: codes }) : t("retry"), note: tries > 1 ? t("tries", { count: number(tries) }) : row.by, kind: "retry" };
    }
    if (one.kind === "you") return { name: t(span.kind), note: one.name || "", kind: "you" };
    if (one.kind === "run") return { name: one.name || unnamed(one.lane), note: one.failed ? t("failed") : one.name ? t("runNote") : "", warn: one.failed, kind: "run" };
    return { name: one.name || t("tool"), note: one.failed ? t("failed") : row.by || "", warn: one.failed, kind: "tool", code: true };
  }
  /* Why the turn took this long, in a few sentences. */
  function verdict(record, told, now) {
    const all = told.sums, size = told.size, model = [...MODEL].reduce((sum, kind) => sum + (all[kind] || 0), 0), lines = [];
    const most = (kinds) => kinds.map((kind) => [kind, all[kind] || 0]).sort((x, y) => y[1] - x[1])[0];
    const rest = most(["you", "retry", "tool", "run"]), inner = most([...MODEL]);
    const [kind, value] = rest[1] > model ? rest : inner[1] > model * 0.6 && inner[1] > rest[1] ? inner : ["model", model];
    if (all.lost) lines.push(t("lostNote", { time: length(all.lost) }));
    if (value > size * 0.05) lines.push(t("reason_" + REASON[kind], { time: length(value) + " (" + number(Math.round((100 * value) / size)) + "%)" }));
    const top = told.rows.filter((row) => (row.one?.kind === "tool" || row.one?.kind === "run") && row.held > size * 0.15).sort((x, y) => y.held - x.held)[0];
    if (kind === "you") lines.push(t("more_you", { time: length(size - value) }));
    else if (top && top.one !== now && told.rows.length > 1) {
      const { name } = named(top), alone = record.runs.length < 2;
      lines.push(kind !== "run" ? t("more_tool", { name, time: length(top.b - top.a) }) : t(alone ? "more_agent" : "more_agents", { name, time: length(top.b - top.a) }));
    }
    for (const [other, key] of [["you", "also_you"], ["retry", "also_server"]]) if (kind !== other && (all[other] || 0) > size * 0.15) lines.push(t(key, { time: length(all[other]) }));
    return lines;
  }

  // The page -------------------------------------------------------------------------------------------------
  /* A light element: [tag, attributes, children]. The page is told anew every second while a turn
     runs, and only what differs is changed, so focus, scrolling and the hint stay where they were. */
  const h = (tag, attributes, ...children) => ({ tag, attributes: attributes || {}, children: children.flat(2).filter((child) => child !== null && child !== undefined && child !== false && child !== "") });
  function make(item) {
    if (typeof item !== "object") return document.createTextNode(String(item));
    const element = document.createElement(item.tag);
    update(element, item);
    return element;
  }
  function update(element, item) {
    const wanted = item.attributes;
    for (const { name } of [...element.attributes]) if (wanted[name] === undefined || wanted[name] === null || wanted[name] === false) element.removeAttribute(name);
    for (const [name, value] of Object.entries(wanted))
      if (value !== undefined && value !== null && value !== false) {
        const line = value === true ? "" : String(value);
        if (element.getAttribute(name) !== line && !settled(element, name)) element.setAttribute(name, line);
      }
    const keyed = new Map([...element.childNodes].filter((child) => child.dataset?.key).map((child) => [child.dataset.key, child]));
    item.children.forEach((child, index) => {
      const key = child.attributes?.["data-key"], here = element.childNodes[index];
      let match = key ? keyed.get(key) : here && !here.dataset?.key ? here : null;
      if (match && (typeof child === "object" ? match.nodeName !== child.tag.toUpperCase() : match.nodeType !== 3)) match = null;
      if (!match) element.insertBefore(make(child), here || null);
      else {
        if (match !== here) element.insertBefore(match, here || null);
        if (typeof child === "object") update(match, child);
        else if (match.data !== String(child)) match.data = String(child);
      }
    });
    while (element.childNodes.length > item.children.length) element.lastChild.remove();
  }

  const dot = (kind) => h("i", { class: "tl-dot k-" + kind });
  const parts = (all, kinds = KINDS) => kinds.filter((kind) => (all[kind] || 0) > 0).map((kind) => h("i", { class: "k-" + kind, style: "flex-grow:" + (all[kind]).toFixed(3) }));

  /* An agent opened while it worked goes on until its own end, not the turn's. */
  function ends(record, scope) {
    const run = scope?.run && record.runs.find((one) => one.id === scope.run);
    return run ? { ...scope, a: run.a, b: run.b } : scope;
  }
  const render = Timeline.drawing(paint, () => view.turn);
  function paint() {
    if (!root) {
      root = document.createElement("main");
      tipBox = make(tipped([]));
      tipBox.hidden = true;
      document.body.append(root, tipBox);
      listen();
    }
    const turns = [...view.turns].sort((x, y) => y.started - x.started);
    if (!turns.length) {
      update(root, h("main", { class: "tl" }, h("p", { class: "tl-empty" }, t("empty"))));
      return;
    }
    const turn = turns.find((row) => row.id === view.picked) || turns[0], record = ready(turn);
    view.turn = turn;
    const scope = ends(record, view.scopes[view.scopes.length - 1]);
    const told = scope ? tell(record, scope) : record.whole;
    const rows = view.order === "long" ? longest(record, told, told) : told.rows;
    if (view.kept !== undefined) view.row = Math.max(0, rows.findIndex((row) => sameId(row) === view.kept)); // the same line as before, else the first
    delete view.kept;
    screen = { turns, turn, record, told, rows };
    const held = root.contains(document.activeElement) ? document.activeElement : null;
    update(root, h("main", { class: "tl" + (turns.length > 1 ? "" : " single"), "data-hot": view.hot },
      h("div", { class: "tl-story", "data-key": "story" }, header(), told.steps.length || record.lost || scope ? [summary(), chart(), cachePanel()] : h("p", { class: "tl-empty" }, t(turn.ended ? "reason_none" : "noSpans"))),
      turns.length > 1 && turnList()));
    // A button that is gone or out of use now leaves the focus to the turns' button it was under, or to the steps.
    Timeline.refocus(held, held?.matches(".tl-turn") ? root.querySelector(".tl-turns-toggle") : [], root.querySelector('.tl-list [tabindex="0"]'));
    if (view.tip) hint();
  }

  function header() {
    const { turn, record, told, turns } = screen;
    const total = record.to - record.from;
    const others = turns.filter((row) => row !== turn && row.ended).map((row) => row.ended - row.started).sort((x, y) => x - y);
    const middle = others.length > 2 ? others[Math.floor(others.length / 2)] : 0;
    const open = turn.ended ? [] : record.main.filter((step) => step.open), now = open.find((step) => step.kind === "you") || open.pop();
    // A call to the model by what it does, and a wait for the user as a wait.
    const doing = now?.kind === "call" ? now.parts.filter((part) => part.open).pop() : now;
    return h("header", { class: "tl-head" },
      h("h1", { class: "tl-title", dir: "auto", title: turn.title }, turn.title || t("untitled")),
      h("p", { class: "tl-when" }, !turn.ended && h("b", { class: "tl-live" }, capital(t("running"))),
        h("span", {}, capital(day(turn.started, "long")) + ", " + clock(turn.started) + (turn.ended ? "–" + clock(turn.ended) : "")),
        middle > 0 && h("span", {}, t("usual", { time: length(middle) }))),
      h("div", { class: "tl-verdict" }, h("strong", { class: "tl-total" }, length(total)),
        h("p", {}, now && h("span", {}, t("doing", { what: (now.kind === "you" ? t("role_you") : now.kind === "call" ? label(doing.kind) : named({ one: now, line: [now] }).name) + ", " + length(record.to - doing.a) })),
          [...verdict(record, record.whole, now), record.late].filter(Boolean).map((line) => h("span", {}, line)))));
  }

  function crumbs() {
    if (!view.scopes.length) return null;
    const all = [t("wholeTurn"), ...view.scopes.map((scope) => scope.name)];
    return h("nav", { class: "tl-crumbs", "aria-label": t("place") }, all.map((name, index) => [index > 0 && h("i", { "aria-hidden": "true" }, "›"),
      index < all.length - 1 ? h("button", { type: "button", "data-do": "up", "data-to": index }, name) : h("b", { "aria-current": "true" }, name)]));
  }

  function summary() {
    const { told } = screen, kinds = KINDS.filter((kind) => (told.sums[kind] || 0) > 0).sort((x, y) => told.sums[y] - told.sums[x]);
    const whole = shares(kinds.map((kind) => told.sums[kind]));
    const listed = kinds.map((kind, index) => ({ kind, value: told.sums[kind], share: whole[index] })).filter((row) => row.share > 0 || row.value > 1);
    return h("section", { class: "tl-sum", "aria-label": t("budget") }, crumbs(),
      h("div", { class: "tl-strip", "aria-hidden": "true" }, parts(told.sums, kinds)),
      h("div", { class: "tl-legend" }, listed.map(({ kind, value, share: part }) =>
        h("button", { type: "button", class: "tl-kind", "data-do": "hot", "data-kind": kind, "data-key": kind, title: t("highlight"), "aria-pressed": String(view.hot === kind),
          "data-live": !screen.turn.ended, "aria-label": said(label(kind), length(value), percent(part, value)) },
          dot(kind), h("span", {}, label(kind)), " ", h("b", {}, length(value)), " ", h("em", {}, percent(part, value))))));
  }

  function chart() {
    const { told, record, rows } = screen, { a, size } = told;
    const wide = Math.max(200, plotWidth()), step = TICKS.find((value) => (value / size) * wide >= 64) || TICKS[TICKS.length - 1];
    const zero = record.from, ticks = [];
    for (let at = Math.ceil((a - zero) / step - 0.001) * step; at <= a - zero + size * 1.0001; at += step) ticks.push(at || 0);
    const place = (at) => ((100 * (at - a)) / size).toFixed(3) + "%";
    const beside = rows.some((row) => !row.outer && row.b - row.a - row.held > size * 0.03 && row.one);
    return h("section", { class: "tl-steps", "aria-label": t("chart") },
      h("div", { class: "tl-tools" },
        h("div", { class: "tl-switch", role: "group", "aria-label": t("order") }, ["time", "long"].map((order) =>
          h("button", { type: "button", "data-do": "order", "data-order": order, "aria-pressed": String(view.order === order) }, t("order_" + order)))),
        beside && h("span", { class: "tl-pale" }, h("i", {}), t("beside")),
        h("div", { class: "tl-switch tl-zoom", role: "group", "aria-label": t("zoom") },
          h("button", { type: "button", "data-do": "zoom", "data-by": "2", title: t("zoomOut"), "aria-label": t("zoomOut"), disabled: !view.scopes.length }, "−"),
          h("button", { type: "button", "data-do": "zoom", "data-by": "0.5", title: t("zoomIn"), "aria-label": t("zoomIn"), disabled: size < 1 }, "+"))),
      h("div", { class: "tl-table" },
        h("div", { class: "tl-row tl-axis", "aria-hidden": "true" }, h("span", { class: "tl-name" }), h("span", { class: "tl-time" }),
          h("span", { class: "tl-plot" }, ticks.map((at) => h("i", { class: "tl-tick" + (at + zero - a > size * 0.96 ? " last" : at + zero - a < size * 0.02 ? " first" : ""), style: "inset-inline-start:" + place(at + zero) }, mark(at, step, a - zero + size))))),
        h("div", { class: "tl-lines" },
          h("div", { class: "tl-row tl-grid", "aria-hidden": "true" }, h("span", { class: "tl-name" }), h("span", { class: "tl-time" }), h("span", { class: "tl-plot" }, ticks.map((at) => h("i", { style: "inset-inline-start:" + place(at + zero) })))),
          h("ol", { class: "tl-list" }, rows.map((row, index) => line(row, index, place))),
          h("div", { class: "tl-row tl-grid tl-over", "aria-hidden": "true" }, h("span", { class: "tl-name" }), h("span", { class: "tl-time" }), h("span", { class: "tl-plot" }, h("i", { class: "tl-mark", hidden: true }))))));
  }
  function plotWidth() {
    const plot = root.querySelector(".tl-axis .tl-plot");
    if (plot?.clientWidth) return plot.clientWidth;
    const all = document.documentElement.clientWidth;
    return all > 900 ? all - 700 : all > 620 ? all - 340 : all - 60;
  }

  function line(row, index, place) {
    const { told } = screen, { name, note, warn, kind, code } = named(row);
    const size = told.size, width = (from, to) => ((100 * (to - from)) / size).toFixed(3) + "%";
    const whole = "inset-inline-start:" + place(row.a) + ";width:" + width(row.a, row.b);
    let bars;
    if (!row.one || row.one.kind === "pack") {
      // Many steps on one line: their shares, not their order, so the bar is thinner and in one piece.
      const own = sums(row.own), rest = Math.max(0, row.b - row.a - row.held);
      bars = row.gap ? h("i", { class: "tl-bar tl-solid k-" + row.gap, style: whole })
        : h("i", { class: "tl-bar tl-mix", style: whole }, parts(own), rest > size * 0.002 && h("i", { class: "k-none", style: "flex-grow:" + rest.toFixed(3) }));
    } else {
      const flat = row.one.kind === "call" ? row.one.parts : [{ kind: row.one.kind === "part" ? row.one.parts[0].kind : row.one.kind, a: row.a, b: row.b }];
      const clip = (part) => [Math.max(told.a, part.a), Math.min(told.b, part.b)];
      bars = [
        ...flat.map((part) => { const [from, to] = clip(part); return to > from && h("i", { class: "tl-bar tl-under k-" + part.kind + (row.outer ? " full" : ""), style: "inset-inline-start:" + place(from) + ";width:" + width(from, to) }); }),
        ...row.own.map((piece) => { const [from, to] = clip({ a: Math.max(piece.a, row.a), b: Math.min(piece.b, row.b) }); return to > from && h("i", { class: "tl-bar tl-solid k-" + piece.kind, style: "inset-inline-start:" + place(from) + ";width:" + width(from, to) }); }),
      ];
    }
    const words = said(name, note, length(row.to - row.from), t("start", { at: moment(row.from - screen.record.from) }));
    const described = !row.open && view.tip && view.tip.x === undefined && view.tip.element.dataset.row === String(index);
    return h("li", { "data-key": row.id }, h(row.opens ? "button" : "div", { class: "tl-row" + (row.opens ? " opens" : "") + (row.b - row.a >= size * 0.1 ? " big" : "") + (row.open ? " open" : ""), type: row.opens ? "button" : null,
      role: row.opens ? null : "group", "data-row": index, tabindex: index === Math.min(view.row || 0, screen.rows.length - 1) ? "0" : "-1", "aria-label": words + (row.opens ? ". " + t("open") : ""), "data-live": row.open, "aria-describedby": described ? "tl-tip" : null },
      h("span", { class: "tl-name" }, h("i", { class: "tl-dot k-" + kind }), h("b", { class: code ? "code" : null, dir: "auto" }, name), " ", note && h("small", { class: warn ? "warn" : null }, note), row.opens && h("i", { class: "tl-into" })), " ",
      h("span", { class: "tl-time" }, length(row.to - row.from)),
      h("span", { class: "tl-plot" }, bars)));
  }

  function cachePanel() {
    const { record, told, turn } = screen, info = cacheOf(record, told);
    if (!info.asked) return null;
    if (!info.told) return h("section", { class: "tl-cache" }, h("h2", {}, t("cacheTitle")), h("p", {}, t("cacheNone")));
    const amount = info.lost.reduce((sum, span) => sum + losses(span), 0), worst = info.lost.sort((x, y) => y.again - x.again).slice(0, 5).sort((x, y) => x.a - y.a);
    const most = Math.max(...info.calls.map((span) => span.fresh || 0), 1), kept = info.vague || (record.lost && !told.lane) ? "cacheKeptRecorded" : "cacheKept";
    return h("section", { class: "tl-cache" },
      h("h2", {}, t("cacheTitle")),
      h("p", { class: "tl-facts" }, h("b", {}, t("cacheKeptPart", { share: Timeline.kept(info.cached, info.fresh), count: short(info.cached) })), h("span", {}, capital(t("cacheFresh", { count: short(info.fresh) }))), h("span", {}, t("calls", { count: number(info.asked) }))),
      h("p", { class: info.lost.length ? "warn" : "" }, info.lost.length ? t("cacheLost", { count: number(amount) }) : t(kept)),
      info.lost.length > 0 && h("ul", {}, worst.map((span) => h("li", { class: "tl-facts" }, h("b", {}, moment(span.a - turn.started)), h("span", {}, causeOf(span) + (span.lane !== (told.lane || "model") ? " (" + agentName(record, span) + ")" : "")), h("span", {}, t("tokens", { count: short(span.again) }) + (span.kind === "steps" ? "" : ", " + length(span.b - span.a)))))),
      info.calls.length > 3 && most > 2000 && h("div", { class: "tl-reads" }, h("span", {}, t("reads", { most: short(most) })),
        h("div", { class: "tl-columns", role: "img", "aria-label": t("reads", { most: short(most) }) }, info.calls.slice(-160).map((span, index, list) =>
          h("i", { class: span.again ? "lost" : "", "data-read": info.calls.length - list.length + index }, h("i", { style: "height:" + Math.max(3, (100 * (span.fresh || 0)) / most).toFixed(1) + "%" }))))));
  }

  function turnList() {
    const { turns, turn } = screen;
    let last = "";
    return h("aside", { class: "tl-turns" + (view.list ? " shown" : ""), "data-key": "turns" },
      h("button", { type: "button", class: "tl-turns-toggle", "data-do": "list", "aria-expanded": String(view.list) }, t("turns"), h("b", {}, number(turns.length))),
      h("h2", {}, t("turns")),
      h("ol", {}, turns.map((row) => {
        const record = ready(row), size = record.to - record.from, today = capital(day(row.started, "long")), named = today !== last;
        last = today;
        return h("li", { "data-key": row.id }, named && h("h3", {}, today),
          h("button", { type: "button", class: "tl-turn", "data-do": "turn", "data-turn": row.id, "aria-current": row === turn ? "true" : null, title: row.title,
            "data-live": !row.ended, "aria-label": said(row.title || t("untitled"), clock(row.started), length(size), !row.ended && t("running")) },
            h("span", { class: "tl-turn-title", dir: "auto" }, row.title || t("untitled")), " ",
            h("span", { class: "tl-turn-time" }, clock(row.started), " ", !row.ended && h("i", { class: "tl-now" }), h("b", {}, length(size))),
            h("span", { class: "tl-turn-bar", "aria-hidden": "true" }, parts(record.whole.sums))));
      })));
  }

  /* What the server took from its cache, and why it could not take more. */
  const read = (span) => [h("p", {}, capital(t("cacheLine", { cached: short(span.cached), fresh: short(span.fresh) }))), (span.cause || span.again > 0) && h("p", { class: "soft" }, causeOf(span))];

  // The hint under the pointer or the focus -------------------------------------------------------------------
  function facts(row) {
    const { record, told } = screen, { name, note, kind } = named(row), one = row.one, span = one?.parts[0], size = row.b - row.a;
    const lines = [h("strong", {}, name), note && h("p", {}, note), row.gap && h("p", {}, t(row.gap === "lost" ? "hint_lost" : "hint_other")),
      h("p", {}, h("b", {}, length(row.to - row.from)), " · ", moment(row.from - record.from) + "–" + moment(row.to - record.from))];
    const table = (all) => h("ul", {}, KINDS.filter((key) => (all[key] || 0) > 0.05).map((key) => h("li", {}, dot(key), h("span", {}, label(key)), h("b", {}, length(all[key])))));
    if (!row.gap && (!one || kind === "group")) lines.push(table(sums(row.own)), h("p", { class: "soft" }, t("mixText")));
    else if (one?.kind === "call") lines.push(table(sums(one.parts.map((part) => ({ kind: part.kind, a: part.a, b: part.b })))));
    else if (one?.kind === "run" && row.opens) lines.push(table(tell(record, { lane: one.lane, a: one.a, b: one.b }).sums));
    const reading = one && one.parts.find((part) => part.kind === "prompt" && known(part));
    if (reading) lines.push(read(reading));
    for (const part of one ? one.parts : []) {
      if (part.kind === "slot" && part.saved) lines.push(h("p", {}, t("slotSaved", { count: short(part.saved) })));
      if (part.kind === "slot" && part.restored) lines.push(h("p", {}, t("slotRestored", { count: short(part.restored) })));
    }
    if (one && !row.outer && size - row.held > Math.max(0.5, size * 0.05) && told.rows.length > 1) lines.push(h("p", { class: "soft" }, row.held > size * 0.05 ? t("partHeld", { time: length(row.held) }) : t("notHeld")));
    if (row.opens) lines.push(h("p", { class: "soft" }, t("open")));
    return tipped(lines);
  }
  const tipped = (lines) => h("div", { class: "tl-tip", id: "tl-tip", role: "tooltip" }, lines);
  function hint() {
    const target = root.contains(view.tip.element) ? view.tip.element : null;
    let content = null;
    if (target?.dataset.row !== undefined) content = screen.rows[target.dataset.row] && facts(screen.rows[target.dataset.row]);
    else if (target?.dataset.read !== undefined) {
      const span = cacheOf(screen.record, screen.told).calls[target.dataset.read];
      if (span) content = tipped([h("strong", {}, t("prompt")), h("p", {}, h("b", {}, length(span.b - span.a)), " · ", moment(span.a - screen.record.from)),
        read(span)]);
    }
    if (!content) return hideHint();
    update(tipBox, content);
    tipBox.hidden = false;
    const box = tipBox.getBoundingClientRect(), wide = document.documentElement.clientWidth, tall = innerHeight, at = target.getBoundingClientRect();
    const x = view.tip.x ?? at.left + Math.min(at.width / 2, 260), y = view.tip.y ?? at.bottom - 12;
    tipBox.style.left = Math.max(8, Math.min(wide - box.width - 8, x + 14)) + "px";
    tipBox.style.top = Math.max(8, y + 18 + box.height > tall ? (view.tip.y ?? at.top) - box.height - 10 : y + 18) + "px";
  }
  function hideHint() {
    view.tip?.element.removeAttribute("aria-describedby");
    view.tip = null;
    if (tipBox) tipBox.hidden = true;
  }

  // What the reader does ----------------------------------------------------------------------------------------
  const sameId = (row) => row.id.replace(/^long:/, "");
  const rowNow = () => screen.rows[view.row || 0] && sameId(screen.rows[view.row || 0]);
  function enter(scope, kept) {
    view.scopes.push({ back: rowNow(), ...scope }); // the line it was opened from
    Object.assign(view, { row: 0, kept });
    view.order = "time";
    hideHint();
    render();
  }
  function up(to, back = view.scopes[Math.max(0, to)]?.back) {
    view.scopes.length = Math.max(0, to);
    Object.assign(view, { row: 0, kept: back });
    hideHint();
    render();
  }
  const stretch = (a, b) => moment(a - screen.record.from) + "–" + moment(b - screen.record.from);
  function open(row) {
    if (!row?.opens) return;
    const run = row.one?.kind === "run";
    enter({ lane: run ? row.one.lane : screen.told.lane, a: run ? row.one.a : row.a, b: run ? row.one.b : row.b, run: run ? row.one.id : null, name: run ? named(row).name : stretch(row.a, row.b) });
  }
  /* Closer to, or further from, the line in focus. */
  function zoom(by) {
    const { told, record, rows } = screen, row = rows[view.row || 0], top = view.scopes[view.scopes.length - 1];
    if (by > 1 && !top) return;
    const outer = ends(record, top?.zoomed ? view.scopes[view.scopes.length - 2] : top);
    const low = outer ? outer.a : record.from, high = outer ? outer.b : record.to;
    const size = Math.min(high - low, told.size * by), middle = row && by < 1 ? (row.a + row.b) / 2 : told.a + told.size / 2;
    const back = top?.zoomed ? top.back : rowNow();
    if (top?.zoomed) view.scopes.pop();
    if (by > 1 && size >= (high - low) * 0.99) return up(view.scopes.length - (top.zoomed ? 0 : 1), top.zoomed ? back : undefined);
    const a = Math.max(low, Math.min(high - size, middle - size / 2));
    enter({ lane: told.lane, a, b: a + size, zoomed: true, back, name: stretch(a, a + size) }, rowNow());
  }
  function pan(by) {
    const top = view.scopes[view.scopes.length - 1];
    const { record, told } = screen;
    if (!top || record.runs.some((run) => run.id === top.run && run.open)) return;
    const a = Math.max(record.from, Math.min(record.to - told.size, told.a + told.size * by));
    view.kept = rowNow();
    Object.assign(top, { a, b: a + told.size, name: stretch(a, a + told.size), zoomed: true, run: null });
    render();
  }
  function focusRow(index) {
    const next = Math.max(0, Math.min(screen.rows.length - 1, index));
    view.row = next;
    render();
    root.querySelector(`[data-row="${next}"]`)?.focus();
  }

  function listen() {
    root.addEventListener("click", (event) => {
      if (view.dragged) { view.dragged = false; return; }
      const button = event.target.closest("[data-do]"), row = event.target.closest("[data-row]");
      if (row) {
        view.row = Number(row.dataset.row);
        const opens = screen.rows[view.row]?.opens, keyboard = event.detail === 0;
        open(screen.rows[view.row]);
        if (opens && keyboard) focusRow(0);
        return;
      }
      if (!button) return;
      const { do: what } = button.dataset;
      if (what === "turn") Object.assign(view, { picked: button.dataset.turn === screen.turns[0].id ? null : button.dataset.turn, scopes: [], row: 0, list: false, hot: null });
      else if (what === "order") Object.assign(view, { order: button.dataset.order, row: 0 });
      else if (what === "list") view.list = !view.list;
      else if (what === "hot") view.hot = view.hot === button.dataset.kind ? null : button.dataset.kind;
      else if (what === "up") return up(Number(button.dataset.to));
      else if (what === "zoom") return zoom(Number(button.dataset.by));
      hideHint();
      render();
    });
    // On the page itself: a line in focus may be gone with what was opened, and the key still has to lead back.
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && (view.tip || view.scopes.length)) {
        if (view.tip && !view.scopes.length) hideHint();
        else {
          up(view.scopes.length - 1);
          focusRow(view.row);
        }
        event.preventDefault();
        return;
      }
      if (event.target.dataset.row === undefined) return;
      const at = Number(event.target.dataset.row), page = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: screen.rows.length - 1 }[event.key], side = arrow(event.key);
      if (page !== undefined) focusRow(page);
      else if (event.key === "+" || event.key === "=") { zoom(0.5); focusRow(view.row); }
      else if (event.key === "-") { zoom(2); focusRow(view.row); }
      else if (side === "ArrowLeft") { pan(-0.25); focusRow(view.row); }
      else if (side === "ArrowRight") { pan(0.25); focusRow(view.row); }
      else return;
      event.preventDefault();
    });
    root.addEventListener("focusin", (event) => {
      const row = event.target.closest("[data-row]");
      if (!row || !row.matches(":focus-visible")) return;
      view.tip = { element: row };
      hint();
      if (!row.hasAttribute("data-live")) row.setAttribute("aria-describedby", "tl-tip");
    });
    root.addEventListener("focusout", hideHint);
    root.addEventListener("pointermove", (event) => {
      if (view.drag) return event.buttons ? drag(event) : void drop();
      const element = event.target.closest("[data-row],[data-read]");
      if (!element) return view.tip && view.tip.x !== undefined ? hideHint() : null;
      view.tip = { element, x: event.clientX, y: event.clientY };
      hint();
    });
    root.addEventListener("pointerleave", () => view.tip?.x !== undefined && hideHint());
    // Dragging over the time picks a stretch to look at closer.
    root.addEventListener("pointerdown", (event) => {
      view.dragged = false;
      const plot = event.button === 0 && event.pointerType !== "touch" && event.target.closest(".tl-list .tl-plot, .tl-axis .tl-plot");
      if (plot) view.drag = { from: event.clientX, box: plot.getBoundingClientRect() };
    });
    // The browser may take the drag away without its end: a pen lifted off, a gesture of the system's.
    for (const type of ["pointercancel", "lostpointercapture"]) addEventListener(type, drop);
    addEventListener("pointerup", (event) => {
      const held = drop();
      if (!held) return;
      if (Math.abs(event.clientX - held.from) < 6) return;
      view.dragged = true;
      setTimeout(() => { view.dragged = false; });
      const { told } = screen, at = (x) => told.a + told.size * Math.max(0, Math.min(1, along(x, held.box) / held.box.width));
      const [a, b] = [at(held.from), at(event.clientX)].sort((x, y) => x - y);
      if (b - a > 0.05) enter({ lane: told.lane, a, b, zoomed: true, name: stretch(a, b) });
    });
  }
  function drop() {
    const held = view.drag, mark = root.querySelector(".tl-mark");
    view.drag = null;
    if (mark) mark.hidden = true;
    if (held) soon(); // what came meanwhile was not drawn
    return held;
  }
  function drag(event) {
    const { from, box } = view.drag, mark = root.querySelector(".tl-mark");
    if (!mark || Math.abs(event.clientX - from) < 6) return;
    hideHint();
    const left = Math.max(box.left, Math.min(from, event.clientX)), right = Math.min(box.right, Math.max(from, event.clientX));
    mark.hidden = false;
    mark.style.insetInlineStart = Math.min(along(left, box), along(right, box)) + "px";
    mark.style.width = right - left + "px";
  }

  const soon = Timeline.follow((turns) => {
    view.turns = turns;
    if (view.picked && !turns.some((turn) => turn.id === view.picked)) Object.assign(view, { picked: null, scopes: [] });
    // A new turn began: the scopes were of the one before it.
    const newest = turns.reduce((top, turn) => (!top || turn.started > top.started ? turn : top), null)?.id;
    if (!view.picked && view.newest !== newest) view.scopes = [];
    view.newest = newest;
    for (const id of cached.keys()) if (!turns.some((turn) => turn.id === id)) cached.delete(id);
  }, () => { if (!view.drag) render(); });
})();
