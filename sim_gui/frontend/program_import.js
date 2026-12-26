/* Targets taken into a program's form (programs.js) from a text, a file or a public list. The app reads them
   (sim_gui/services/scope_import.py); what it found is shown here first, only "Add" puts it into the form, and
   only the form's own button keeps it. */
window.ProgramImport = { create(host) {
  "use strict";
  const { rpc, t, escape, icon, toast, plural, listed, dotted, words, select, platform, clock, reason } = host;
  const LISTS = ["hackerone", "bugcrowd", "intigriti", "yeswehack"], WHY = ["app", "code", "hidden", "words", "wide", "pattern", "closed"], SHOWN = 12;
  const view = { turn: 0 };
  // turn: an answer that comes after the form was left, or another was opened, belongs to nobody here.
  const reset = () => Object.assign(view, { open: false, text: "", platform: "", name: "", programs: null, at: "", found: null, keepWords: true, busy: false, problem: "", turn: view.turn + 1 });
  reset();

  const opener = () => `<button class="bounty-chip" id="bounty-take" data-action="bounty-take" aria-expanded="${view.open}"${view.open ? ' aria-controls="bounty-take-panel"' : ""}>${icon("import")}${escape(t("bountyTake"))}</button>`;
  const panel = (draft) => view.open ? `<section class="bounty-take" id="bounty-take-panel" aria-label="${escape(t("bountyTake"))}" aria-busy="${view.busy}">${view.found ? preview(view.found) : sources(draft)}</section>` : "";

  /* Where from ------------------------------------------------------------------------------------------------ */
  function sources(draft) {
    const chosen = view.platform || (LISTS.includes(draft.platform) ? draft.platform : LISTS[0]), off = view.busy ? " disabled" : "";
    return `<div class="setting-field"><label for="bounty-take-text">${escape(t("bountyTakeText"))}</label>` +
      `<textarea id="bounty-take-text" data-take="text" rows="5" dir="ltr" spellcheck="false" aria-describedby="bounty-take-text-help" placeholder="*.example.com&#10;203.0.113.0/24&#10;Out of scope:&#10;admin.example.com">${escape(view.text)}</textarea>` +
      `<div><small id="bounty-take-text-help">${escape(t("bountyTakeTextHelp"))}</small></div></div>` +
      `<div class="channel-actions"><button class="btn" data-action="bounty-take-read" id="bounty-take-read"${off}>${escape(t("bountyTakeRead"))}</button><button class="btn" data-action="bounty-take-file" id="bounty-take-file"${off}>${icon("files")}${escape(t("bountyTakeFile"))}</button></div>` +
      `<div class="setting-field"><label for="bounty-take-name">${escape(t("bountyTakeName"))}</label><div class="bounty-try">` +
      `<input id="bounty-take-name" dir="auto" data-take="name" value="${escape(view.name)}" spellcheck="false" autocomplete="off" aria-describedby="bounty-take-name-help" placeholder="${escape(t("bountyTakeNamePlaceholder"))}">` +
      select("bounty-take-platform", "data-take-platform", LISTS.map((key) => [key, platform(key)]), chosen, t("bountyPlatform")) +
      `<button class="btn" data-action="bounty-take-find" id="bounty-take-find"${off}>${escape(t(view.busy === "find" ? "loading" : "bountyTakeFind"))}</button></div><div><small id="bounty-take-name-help">${escape(t("bountyTakeNameHelp"))}</small></div></div>` +
      `<div role="status">${view.programs ? matches() : ""}</div>` + (view.problem ? `<p class="notice-block" role="alert">${escape(view.problem)}</p>` : "");
  }
  function matches() {
    if (!view.programs.length) return `<div class="settings-empty">${escape(t("bountyTakeNobody"))}</div>`;
    return `<div class="bounty-frame">${view.programs.map((row) => `<button class="bounty-match" data-action="bounty-take-pick" data-key="${escape(row.key)}"><strong>${escape(row.name)}</strong>` +
      `<small>${escape(dotted([plural("bountyTargetsCount", row.targets), row.exclusions && plural("bountyExclusionsCount", row.exclusions), row.link.replace(/^https:\/\//, "")]))}</small>${icon("chevron-right")}</button>`).join("")}</div>` +
      (view.at ? `<p class="bounty-sub">${escape(words("bountyTakeAt", { time: clock(view.at) }))}</p>` : "");
  }

  /* What was found ----------------------------------------------------------------------------------------------- */
  function preview(found) {
    const lines = (key, rows) => rows.length ? `<h5>${escape(plural(key, rows.length))}</h5><ul class="bounty-found" tabindex="0">${rows.map((row) => `<li><bdi dir="ltr">${escape(row.rule)}</bdi>${row.note ? `<small>${escape(row.note)}</small>` : ""}</li>`).join("")}</ul>` : "";
    const fresh = found.targets.length + found.exclusions.length, reasons = WHY.map((why) => [why, found.left.filter((row) => row.why === why).length]).filter(([, count]) => count);
    const left = reasons.length ? `<details class="bounty-left"><summary>${escape(`${t("bountyTakeLeft")}: ${listed(reasons.map(([why, count]) => `${t("bountyTakeWhy_" + why)} ${count}`))}`)}</summary>` +
      `<ul class="bounty-found" tabindex="0">${found.left.map((row) => `<li><bdi>${escape(row.text)}</bdi><small>${escape(t("bountyTakeWhy_" + row.why))}</small></li>`).join("")}</ul></details>` : "";
    const said = found.words.length ? `<label class="bounty-said"><input type="checkbox" id="bounty-take-words"${view.keepWords ? " checked" : ""}><span>${escape(t("bountyTakeWords"))}</span></label><ul class="bounty-found words" tabindex="0">${found.words.map((line) => `<li>${escape(line)}</li>`).join("")}</ul>` : "";
    const closed = found.closed.slice(0, SHOWN).map((row) => `<p>${icon("alert")}<span>${escape(words("bountyTakeClosed", { rule: "\n", target: "\t" })).replace("\n", `<bdi dir="ltr">${escape(row.by)}</bdi>`).replace("\t", `<bdi dir="ltr">${escape(row.target)}</bdi>`)}</span></p>`).join("");
    // Out of scope, and no line says it: before the lists, since nothing of the program will hold it.
    const watch = found.watch.length ? `<div class="bounty-watch"><strong>${icon("alert")}${escape(t("bountyTakeWatch"))}</strong><small>${escape(t("bountyTakeWatchHelp"))}</small>` +
      `<ul class="bounty-found" tabindex="0">${found.watch.map((row) => `<li><bdi>${escape(row.text)}</bdi><small>${escape(t("bountyTakeWhy_" + row.why))}</small></li>`).join("")}</ul></div>` : "";
    return `<h4 id="bounty-take-found" tabindex="-1">${escape(fresh ? (found.name ? `${t("bountyTakeNew")} · ${found.name}` : t("bountyTakeNew")) : t("bountyTakeNothing"))}</h4>` + (found.doubt ? `<p class="notice-block" role="status">${escape(t("bountyTakeDoubt"))}</p>` : "") + watch + lines("bountyTargetsCount", found.targets) + lines("bountyExclusionsCount", found.exclusions) +
      (closed ? `<div class="bounty-closed">${closed}${found.closed.length > SHOWN ? `<p>… ${Way.ltr("+" + (found.closed.length - SHOWN))}</p>` : ""}</div>` : "") + said + left +
      `<div class="channel-actions"><button class="btn primary" data-action="bounty-take-add"${fresh || found.words.length ? "" : " disabled"}>${escape(t("bountyTakeAdd"))}</button><button class="btn" data-action="bounty-take-back">${escape(t("bountyTakeBack"))}</button></div>`;
  }
  function add(draft) {
    const found = view.found;
    const more = (text, rows) => [text.trimEnd(), ...rows.map((row) => row.rule + (row.note ? "   # " + row.note : ""))].filter(Boolean).join("\n");
    draft.targets = more(draft.targets, found.targets);
    draft.exclusions = more(draft.exclusions, found.exclusions);
    if (view.keepWords && found.words.length) draft.forbidden = [draft.forbidden.trimEnd(), t("bountyTakeOut"), ...found.words.map((line) => "- " + line)].filter(Boolean).join("\n");
    // What a public list says of the program, where the form says nothing yet.
    if (!draft.name.trim() && found.name) draft.name = found.name;
    if (!draft.link.trim() && found.link) draft.link = found.link;
    if (draft.platform === "own" && found.platform) draft.platform = found.platform;
    for (const key of ["safe_harbor", "disclosure"]) if (draft[key] === "unknown" && found[key]) draft[key] = found[key];
  }

  /* What is typed and pressed: draw(focus) is the form's ------------------------------------------------------------- */
  async function look(draft, draw, args, focus) {
    if (view.busy) return;
    Object.assign(view, { busy: args.platform ? "find" : "read", problem: "" });
    draw();
    const turn = view.turn;
    let answer;
    try {
      answer = await rpc("program_import", { ...args, targets: draft.targets, exclusions: draft.exclusions });
    } catch (error) {
      answer = { problem: { key: error.message } };
    }
    if (turn !== view.turn) return;
    view.busy = false;
    if (answer.problem) view.problem = reason(answer.problem);
    else if (answer.programs) Object.assign(view, { programs: answer.programs, at: answer.at });
    else if (answer.found) Object.assign(view, { found: answer.found, keepWords: true });
    // The focus goes on from this panel, not from a field of the program that is written in by now.
    const here = document.activeElement, away = here?.matches("input, textarea") && !here.closest("#bounty-take-panel");
    draw(away ? "" : answer.found ? "bounty-take-found" : focus);
  }
  async function handle(action, data, draft, draw) {
    switch (action) {
      case "bounty-take":
        if (view.open) reset();
        else view.open = true;
        draw(view.open ? "bounty-take-text" : "bounty-take");
        break;
      case "bounty-take-read":
        if (view.text.trim()) await look(draft, draw, { text: view.text }, "bounty-take-read");
        else document.getElementById("bounty-take-text")?.focus();
        break;
      case "bounty-take-file":
        await look(draft, draw, { choose: true }, "bounty-take-file");
        break;
      case "bounty-take-find":
        if (view.name.trim()) await look(draft, draw, { platform: document.getElementById("bounty-take-platform").value, name: view.name }, "bounty-take-name");
        else document.getElementById("bounty-take-name")?.focus();
        break;
      case "bounty-take-pick":
        await look(draft, draw, { platform: document.getElementById("bounty-take-platform").value, pick: data.key }, "bounty-take-name");
        break;
      case "bounty-take-back":
        view.found = null;
        draw(view.programs ? "bounty-take-name" : "bounty-take-text");
        break;
      case "bounty-take-add":
        add(draft);
        reset();
        draw("bounty-targets");
        toast(t("bountyTakeAdded"));
        break;
      default:
        return false;
    }
    return true;
  }
  function changed(target) {
    if (target.dataset.take) view[target.dataset.take] = target.value;
    if ("takePlatform" in target.dataset) Object.assign(view, { platform: target.value, programs: null });
    if (target.id === "bounty-take-words") view.keepWords = target.checked;
  }
  return { opener, panel, handle, changed, reset };
} };
