/* The schemes window under a security program (Settings -> Bug bounty): whose rules the scheme works by, the
   part of them each block has, a loop and what ends it, what a run waits for, and the ready schemes. Loops and
   the strip of runs are every scheme's; the rest shows only where the scheme's folder has a program. */
window.SchemeProgram = (function schemeProgram() {
  "use strict";
  const FRESH_LOOP = { rounds: 5, repeated: true, quiet: 2, minutes: 0, cost: 0 }; // a loop just drawn in a program's folder
  const USUAL = { quiet: 2, minutes: 60, cost: 5 }; // what an end begins with when it is ticked
  const live = (run) => ["running", "waiting", "checking"].includes(run?.status);
  const same = (one, other) => String(one).toLowerCase() === String(other).toLowerCase();

  /* The links that close a loop: from the start along the links, those to a block already on the way there. */
  function loops(scheme) {
    const found = new Set(), done = new Set(), ahead = new Set();
    const walk = (id) => {
      ahead.add(id);
      for (const link of scheme.links) {
        if (link.from !== id) continue;
        if (ahead.has(link.to)) found.add(link.id);
        else if (!done.has(link.to)) walk(link.to);
      }
      ahead.delete(id);
      done.add(id);
    };
    const start = scheme.blocks.find((block) => block.start) || scheme.blocks[0];
    for (const block of [start, ...scheme.blocks]) if (block && !done.has(block.id)) walk(block.id);
    return scheme.mode === "team" ? new Set() : found;
  }

  /* A ready scheme for a program's folder, its words in the reader's language: "chain" goes through once,
     "loop" round until the findings are repeated, "wstg" through the OWASP guide, a section a round. */
  const READY = {
    chain: { blocks: [["recon"], ["check"], ["report"]], links: [[0, 1], [1, 2]], loop: {} },
    loop: { blocks: [["recon"], ["check"], ["repeat"], ["report"]], links: [[0, 1], [1, 2], [2, 3, "confident"], [2, 1, "unsure"]], loop: FRESH_LOOP },
    wstg: { blocks: [["section"], ["check", "tests"], ["summary"]], links: [[0, 1], [1, 0, "decide"], [1, 2]], loop: { rounds: 12 } },
  };
  function ready(kind, t, project) {
    const uid = () => Math.random().toString(36).slice(2, 10), plan = READY[kind], ids = plan.blocks.map(uid), last = plan.blocks.length - 1;
    return { id: "", name: t("bountyReadyName_" + kind), mode: "chain", project, done_when: t("bountyReadyDone_" + kind), max_steps: kind === "wstg" ? 40 : 30,
      permission_mode: "acceptEdits", close_engines: true, after: { notify: true, git: "none", commands: [] }, checks: { commands: [], on_fail: "stop" },
      finish: { x: 40 + last * 360, y: 330 }, loop: { rounds: 0, repeated: false, quiet: 0, minutes: 0, cost: 0, ...plan.loop },
      blocks: plan.blocks.map(([name, prompt], index) => ({ id: ids[index], name: t("bountyBlock_" + name), prompt: t("bountyBlockPrompt_" + (prompt || name)), x: 40 + index * 360, y: 80,
        start: index === 0, main: false, tools: "all", tool_list: [], mcp: index !== last, subagents: false, model: "", permission_mode: "", program: index === last ? { targets: [], machines: null, here: true } : null })),
      links: plan.links.map(([from, to, kind_ = "always"]) => ({ id: uid(), from: ids[from], to: ids[to], kind: kind_, text: kind_ === "decide" ? t("bountyWstgMore") : "", context: to < from ? "fresh" : "keep" })) };
  }
  /* What a ready scheme looks like in one line: its blocks, and those it goes round in. */
  function readyFlow(kind, t) {
    const names = READY[kind].blocks.map(([name]) => t("bountyBlock_" + name)), back = READY[kind].links.find(([from, to]) => to < from);
    return { flow: names, loop: back ? names.slice(back[1], back[0] + 1) : [] };
  }

  return { loops, ready, readyFlow, READY: Object.keys(READY), create(host) {
    const { rpc, t, escape, icon, plural, markup, reconcile, touched, redraw, reason, openProgram } = host;
    // rules: what the program of the scheme's folder has (program_folder); places: a part's line -> where it lies in it
    const view = { rules: null, asked: "", places: {}, narrowing: "", typed: "", wrong: "", choosing: "" };
    const words = (key, values = {}) => Object.entries(values).reduce((text, [name, value]) => text.replaceAll(`{${name}}`, value), t(key));
    const on = () => !!view.rules?.id;

    /* The program of the scheme's folder: asked for when the window opens and when the folder, or a program, changes. */
    async function load(scheme, again = false) {
      const asked = `${scheme.id}|${scheme.project}`;
      if (!again && asked === view.asked) return;
      view.asked = asked;
      const rules = await rpc("program_folder", { project: scheme.project || "" }).catch(() => null);
      if (view.asked !== asked) return;
      Object.assign(view, { rules, places: {}, narrowing: "", typed: "", wrong: "", choosing: "" });
      const lines = on() ? [...new Set(scheme.blocks.flatMap((block) => block.program?.targets || []))].filter((line) => !rules.targets.includes(line)) : [];
      if (lines.length) await place(scheme, lines);
      redraw();
    }
    async function place(scheme, lines) {
      const rows = await rpc("program_part", { project: scheme.project || "", lines }).catch(() => []);
      for (const row of rows || []) view.places[row.rule] = row;
      return rows;
    }

    /* The strips under the window's head -------------------------------------------------------------------- */
    /* Written again only when there is something else to say: a button pressed while the runs are asked about
       every second and a half must not be a new button by the time it is let go. */
    function bands(run) {
      markup(document.getElementById("scheme-band"), band());
      markup(document.getElementById("scheme-why"), why(run));
    }
    function band() {
      const rules = view.rules;
      if (!rules) return "";
      if (!rules.id) return `<div class="scheme-band wrong" role="alert">${icon("alert")}<span>${escape(t("bountyUnreadable"))}</span></div>`;
      const facts = [plural("bountyTargetsCount", rules.targets.length), ...(rules.exclusions ? [plural("bountyExclusionsCount", rules.exclusions)] : []),
        `${words("bountyPace", { rate: rules.rate })}, ${t("bountyBandShared")}`].join(" · ");
      return `<div class="scheme-band${rules.trouble ? " wrong" : ""}">${icon(rules.trouble ? "alert" : "target")}<strong>${escape(words("bountyBand", { name: rules.name }))}</strong>` +
        `<span>${escape(rules.trouble ? words("bountyTrouble", { reason: reason(rules.trouble) }) : facts)}</span>` +
        `<button class="btn" data-action="scheme-program-open">${escape(t("bountyOpenProgram"))}</button></div>`;
    }
    /* What the run on the canvas waits for, or why its loop goes round no more. */
    function why(run) {
      const line = (kind, glyph, title, text, button = "") => `<div class="scheme-why ${kind}" role="status">${icon(glyph)}<span><strong>${escape(title)}</strong> ${escape(text)}</span>${button}</div>`;
      if (live(run) && run.waits) return line("ask", "shield", t("schemeWaitsYou"), words("schemeWaitsWhat", { block: run.waits.block || run.name, what: run.waits.what }),
        `<button class="btn primary" data-action="scheme-open-chat" data-chat="${escape(run.waits.chat)}">${escape(t("schemeOpenCard"))}</button>`);
      if (live(run) && run.hold) return line("wait", "clock", words("schemeHoldShort", { seconds: run.hold.seconds }) + ".", words("schemeHoldHelp", { host: run.hold.host }));
      if (!run?.loop?.why) return "";
      return line("done", "check", `${t("schemeLoopOver")} · ${words("schemeLoopRound", { number: run.loop.round })}.`,
        `${cap(words("schemeLoop_" + run.loop.why, { limit: run.loop.limit }))}.${live(run) && run.current_block ? " " + words("schemeLoopNext", { block: run.current_block }) : ""}`);
    }
    const cap = (text) => text.charAt(0).toLocaleUpperCase(document.documentElement.lang || "en") + text.slice(1);

    /* A block's part of the program ------------------------------------------------------------------------- */
    const partOf = (block) => block.program || { targets: null, machines: null, here: true };
    const nameOf = (machine) => (typeof machine === "string" ? machine : machine.name);
    const has = (name) => view.rules.machines.some((mine) => same(mine, name));
    function wrongLines(block) {
      const part = partOf(block);
      return [...(part.targets || []).filter((line) => view.places[line]?.key), ...(part.machines || []).map(nameOf).filter((name) => !has(name))];
    }
    /* On the block's card: what it may test, and where it works from when there is a choice of that. */
    function chips(block) {
      if (!on()) return "";
      const part = partOf(block), rules = view.rules, wrong = wrongLines(block);
      const short = (rows) => rows[0] + (rows.length > 1 ? ` +${rows.length - 1}` : "");
      const targets = part.targets === null ? t("bountyChipAll") : part.targets.length ? short(part.targets) : t("bountyChipNone");
      const places = [...(part.here && rules.here ? [t("bountyHereShort")] : []), ...(part.machines ? part.machines.map(nameOf) : rules.machines)];
      const chip = (glyph, text, all, bad) => `<span class="scheme-part${bad ? " wrong" : ""}" title="${escape(bad ? all + ": " + t("bountyPartGone") : all)}">${icon(bad ? "alert" : glyph)}<bdi>${escape(text)}</bdi></span>`;
      return chip("target", targets, (part.targets || rules.targets).join(", ") || targets, (part.targets || []).some((line) => wrong.includes(line))) +
        (places.length && (rules.machines.length || block.program) ? chip("monitor", short(places), places.join(", "), (part.machines || []).some((one) => wrong.includes(nameOf(one)))) : "");
    }
    function partForm(block) {
      if (!on()) return "";
      const part = partOf(block), rules = view.rules, own = (part.targets || []).filter((line) => !rules.targets.includes(line));
      const mode = part.targets === null ? "all" : part.targets.length || view.choosing === block.id ? "chosen" : "none";
      const segment = (value, label) => `<label><input type="radio" name="scheme-part" value="${value}" data-part-mode${mode === value ? " checked" : ""}><span>${escape(label)}</span></label>`;
      const gone = `<small>${icon("alert")}${escape(t("bountyPartGone"))}</small>`;
      const tick = (attribute, text, checked, more = "", cls = "") => `<label class="channel-check ${cls}"><input type="checkbox" ${attribute}${checked ? " checked" : ""}><span><bdi>${escape(text)}</bdi>${more}</span></label>`;
      // A narrower address stands under the line it lies inside.
      const inside = (rule) => own.filter((line) => view.places[line]?.inside === rule).map((line) =>
        tick(`data-part-target="${escape(line)}"`, line, true, `<small>${escape(words("bountyPartInside", { rule }))}</small>`, "in")).join("");
      const rows = rules.targets.map((rule) => tick(`data-part-target="${escape(rule)}"`, rule, (part.targets || []).includes(rule)) + inside(rule)).join("") +
        own.filter((line) => !view.places[line]?.inside).map((line) => tick(`data-part-target="${escape(line)}"`, line, true, view.places[line]?.key ? gone : "", view.places[line]?.key ? "wrong" : "")).join("");
      const narrow = view.narrowing !== block.id ? `<button class="btn" data-action="scheme-part-narrow">${icon("plus")}${escape(t("bountyPartNarrower"))}</button>`
        : `<div class="scheme-part-add"><input id="scheme-part-address" data-part-address value="${escape(view.typed)}" spellcheck="false" placeholder="api.example.com" aria-label="${escape(t("bountyPartNarrower"))}"${view.wrong ? ' aria-invalid="true" aria-describedby="scheme-part-wrong"' : ""}>` +
          `<button class="btn" data-action="scheme-part-add" aria-label="${escape(t("bountyPartNarrower"))}">${icon("plus")}</button></div>` + (view.wrong ? `<small class="wrong" id="scheme-part-wrong" role="alert">${escape(view.wrong)}</small>` : "");
      const list = mode !== "chosen" ? "" : `<div class="scheme-part-list">${rows}</div>${part.targets.length ? "" : `<p class="notice-block">${escape(t("bountyPartEmpty"))}</p>`}${narrow}`;
      const chosen = (name) => part.machines === null || part.machines.some((one) => same(nameOf(one), name));
      const strange = (part.machines || []).map(nameOf).filter((name) => !has(name));
      const from = !rules.machines.length && !strange.length ? "" : `<div class="setting-field"><label>${escape(t("bountyPartFrom"))}</label><div class="scheme-part-list">` +
        (rules.here ? tick("data-part-here", t("bountyHere"), part.here, "", "plain") : "") + rules.machines.map((name) => tick(`data-part-machine="${escape(name)}"`, name, chosen(name))).join("") +
        strange.map((name) => tick(`data-part-machine="${escape(name)}"`, name, true, gone, "wrong")).join("") + `</div></div>`;
      return `<section class="scheme-program-part"><h4 class="settings-subheading">${icon("target")}${escape(t("bountyPartTitle"))}</h4>` +
        `<div class="setting-field"><label>${escape(t("bountyTargets"))}</label><div class="scheme-segments" role="radiogroup" aria-label="${escape(t("bountyTargets"))}">` +
        segment("all", t("bountyPartAll")) + segment("chosen", t("bountyPartChosen")) + segment("none", t("bountyPartNoTargets")) + `</div>${list}<small>${escape(t("bountyPartHelp"))}</small></div>${from}</section>`;
    }
    /* A box or a button of the part's form; true when it was one of its own. */
    function partChanged(target, block) {
      const data = target.dataset, part = { ...partOf(block) };
      if ("partAddress" in data) { view.typed = target.value; return true; }
      if ("partMode" in data) {
        view.choosing = target.value === "chosen" ? block.id : "";
        part.targets = target.value === "all" ? null : [];
      } else if (data.partTarget) {
        view.choosing = block.id;
        const kept = (part.targets || []).filter((line) => line !== data.partTarget);
        part.targets = target.checked ? [...kept, data.partTarget] : kept;
      } else if ("partHere" in data) part.here = target.checked;
      else if (data.partMachine) {
        const others = (part.machines === null ? view.rules.machines : part.machines.map(nameOf)).filter((name) => !same(name, data.partMachine));
        const names = target.checked ? [...others, data.partMachine] : others;
        // Every machine the program has, and no other: all of them, those added to it later as well.
        part.machines = names.length === view.rules.machines.length && names.every(has) ? null : names.map((name) => ({ id: "", name }));
      } else return false;
      give(block, part);
      return true;
    }
    function give(block, part) {
      block.program = part.targets === null && part.machines === null && part.here ? null : part;
      touched();
      redraw();
    }
    async function narrower(scheme, block) {
      const text = view.typed.trim();
      if (!text) return;
      const [row] = await place(scheme, [text]) || [];
      if (!row) return;
      if (row.key) view.wrong = reason({ key: row.key, text });
      else {
        const part = partOf(block);
        Object.assign(view, { typed: "", wrong: "", narrowing: "" });
        if (!(part.targets || []).includes(text)) { give(block, { ...part, targets: [...(part.targets || []), text] }); return; }
      }
      redraw("scheme-part-address");
    }

    /* A loop: how far it goes and what ends it ---------------------------------------------------------------- */
    const loopOf = (scheme) => (scheme.loop = { rounds: 0, repeated: false, quiet: 0, minutes: 0, cost: 0, ...(scheme.loop || {}) });
    const set = (loop) => !!(loop.rounds || loop.repeated || loop.quiet || loop.minutes || loop.cost);
    // A link just drawn that closes a loop, where findings are looked for: it does not go round for ever.
    function drawn(scheme, link) {
      if (on() && loops(scheme).has(link.id) && !set(loopOf(scheme))) scheme.loop = { ...FRESH_LOOP };
    }
    /* On the line back: how far (or the round it is at), the condition, and the ends. null: just its words. */
    function mark(scheme, run) {
      const loop = loopOf(scheme), going = live(run) && run.loop;
      if (!set(loop) && !(going && run.loop.round > 1)) return null;
      const rounds = going ? run.loop.rounds : loop.rounds;
      const count = going ? (rounds ? words("bountyRoundOf", { number: run.loop.round, rounds }) : words("schemeLoopRound", { number: run.loop.round }))
        : rounds ? words("schemeLoopLimit", { rounds: plural("schemeRoundsCount", rounds) }) : t("schemeLoopTitle");
      const ends = [...(loop.repeated ? [t("schemeLoopEnd_repeated")] : []), ...(loop.quiet ? [words("schemeLoopEnd_quiet", { limit: loop.quiet })] : []),
        ...(loop.minutes ? [words("schemeLoopEnd_minutes", { limit: loop.minutes })] : []), ...(loop.cost ? ["$" + loop.cost] : [])];
      return { count, going: !!going, ends: ends.length ? words("schemeLoopEnds", { ends: ends.join(", ") }) : "" };
    }
    // The round the run is at and what it brought, at the head of the loop's form.
    function now(run) {
      const at = live(run) && run.loop;
      const told = !at ? "" : [at.rounds ? words("schemeLoopNowOf", { number: at.round, rounds: at.rounds }) : words("schemeLoopNow", { number: at.round }),
        at.found === null || at.found === undefined ? "" : words("schemeLoopFound", { found: at.found, repeated: at.repeated, news: at.news })].filter(Boolean).join(" ");
      return told ? `<p class="scheme-now">${icon("refresh")}<span>${escape(told)}</span></p>` : "";
    }
    function loopForm(scheme) {
      const loop = loopOf(scheme);
      const end = (key, label, attributes) => `<div class="scheme-end"><label class="channel-check"><input type="checkbox" data-loop-on="${key}"${loop[key] ? " checked" : ""}>${escape(label)}</label>` +
        (attributes ? `<input type="number" data-loop="${key}" ${attributes} value="${loop[key] || ""}" placeholder="${USUAL[key]}" aria-label="${escape(label)}"${loop[key] ? "" : " disabled"}>` : "") + `</div>`;
      // The two about findings are for a scheme that looks for them.
      const findings = on() || loop.repeated || loop.quiet;
      return `<h4 class="settings-subheading">${icon("refresh")}${escape(t("schemeLoopStop"))}</h4>` +
        `<div class="setting-field"><label for="scheme-loop-rounds">${escape(t("schemeLoopRounds"))}</label><input type="number" id="scheme-loop-rounds" class="scheme-rounds" min="0" max="100" data-loop="rounds" value="${loop.rounds || ""}" placeholder="∞">` +
        `<small>${escape(words("schemeLoopRoundsHelp", { steps: scheme.max_steps }))}</small></div>` +
        `<div class="scheme-ends">${findings ? end("repeated", t("schemeLoopRepeated")) + end("quiet", t("schemeLoopQuiet"), 'min="1" max="20"') : ""}` +
        end("minutes", t("schemeLoopMinutes"), 'min="1" max="10080"') + end("cost", t("schemeLoopCost"), 'min="0" step="0.01"') + `</div><small class="scheme-hint">${escape(t("schemeLoopHelp"))}</small>`;
    }
    function loopChanged(target, scheme) {
      const loop = loopOf(scheme), data = target.dataset;
      if (data.loopOn) {
        const key = data.loopOn, field = document.querySelector(`#scheme-inspector [data-loop="${key}"]`);
        loop[key] = key === "repeated" ? target.checked : target.checked ? Number(field?.value) || USUAL[key] : 0;
        if (field) Object.assign(field, { disabled: !target.checked, value: loop[key] || "" });
      } else if (data.loop) loop[data.loop] = Math.max(0, Number(target.value) || 0);
      else return false;
      touched();
      return true;
    }

    /* The strip of runs ---------------------------------------------------------------------------------------- */
    /* What goes on stands first, however old it is, each run in a frame of its own with its own Stop: two at
       once are never mixed up. What is over comes after it, the last ones first. The frame of a run stays the
       same one as long as the run goes on, so a press on its Stop is never lost to a new drawing. */
    function strip(root, runs, more) {
      const going = runs.filter(live), over = runs.filter((run) => !live(run)).slice(-5).reverse();
      const frames = new Map([...root.querySelectorAll(":scope > .scheme-live")].map((node) => [node.dataset.live, node]));
      const cut = (text) => (text.length > 60 ? text.slice(0, 59) + "…" : text);
      const card = (run, glyph, status) => `<strong>${glyph ? icon(glyph) : ""}${escape(status)}</strong><span title="${escape(run.task)}">${escape(cut(run.task.split("\n")[0]))}</span><small>${escape(line(run, more))}</small>`;
      const nodes = going.map((run) => {
        const [kind, glyph, status] = run.waits ? ["ask", "shield", t("schemeRunStatus_waiting")] : run.hold ? ["wait", "clock", words("schemeHoldShort", { seconds: run.hold.seconds })]
          : ["go", "refresh", t("schemeRunStatus_" + run.status)];
        let node = frames.get(run.id);
        if (!node) {
          node = document.createElement("div");
          node.dataset.live = run.id;
          node.innerHTML = `<button class="open" data-action="scheme-open-chat"></button>` +
            `<button class="stop" data-action="scheme-stop" data-run="${escape(run.id)}" aria-label="${escape(t("schemeStop") + ": " + cut(run.task.split("\n")[0]))}">${icon("stop")}${escape(t("schemeStop"))}</button>`;
        }
        node.className = "scheme-live " + kind;
        node.firstElementChild.dataset.chat = run.waits?.chat || run.chat;
        markup(node.firstElementChild, card(run, glyph, status));
        return node;
      });
      const rest = root.querySelector(":scope > .scheme-earlier") || Object.assign(document.createElement("div"), { className: "scheme-earlier" });
      markup(rest, !runs.length ? `<span class="settings-description">${escape(t("schemeNoRuns"))}</span>` : (going.length && over.length ? `<em>${escape(t("schemeEarlier"))}</em>` : "") + over.map((run) =>
        `<button class="scheme-run ${escape(run.status)}" data-action="scheme-open-chat" data-chat="${escape(run.chat)}">${card(run, "", t("schemeRunStatus_" + run.status))}</button>`).join(""));
      rest.classList.toggle("alone", !going.length);
      reconcile(root, over.length || !runs.length ? [...nodes, rest] : nodes);
      markup(document.getElementById("scheme-now") || document.createElement("p"), now(going.at(-1)));
    }
    function line(run, more) {
      const loop = run.loop || {};
      const round = loop.rounds || loop.round > 1 ? (live(run) && loop.rounds ? words("bountyRoundOf", { number: loop.round, rounds: loop.rounds }) : words("schemeLoopRound", { number: loop.round })) : "";
      const why = loop.why ? words("schemeLoop_" + loop.why, { limit: loop.limit }) : run.reason || "";
      return run.team ? more(run) : [live(run) ? (run.asking ? `${t("schemeAskedBlock")}: ${run.asking}` : run.current_block) : why, round, plural("stepsCount", run.steps.length)].filter(Boolean).join(" · ");
    }

    /* The buttons of its own; true when it was one of them. */
    async function handle(action, scheme, block) {
      if (action === "scheme-program-open") { await openProgram(view.rules.id); return true; }
      if (action === "scheme-part-narrow" && block) {
        Object.assign(view, { narrowing: block.id, typed: "", wrong: "" });
        redraw("scheme-part-address");
        return true;
      }
      if (action === "scheme-part-add" && block) { await narrower(scheme, block); return true; }
      return false;
    }
    return { load, bands, chips, partForm, partChanged, narrower, drawn, mark, now, loopForm, loopChanged, strip, handle, live, on };
  } };
})();
