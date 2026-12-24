/* The honest summary (Settings -> Agent): under an answer, one line with what the app itself
   recorded of its turn (services/turn_facts.py), and, opened, every edit and check with the way to
   its call. What is well stays quiet; what is not stands out, with a button beside it that asks the
   agent. The same words go to channels, webhooks and schemes: said() in turn_facts.py. */
window.TurnFacts = (function turnFacts() {
  "use strict";
  // Of each state: how it is shown (ok, warn, bad, or wait), its mark, its words, and what to ask for.
  const STATES = {
    cut: ["bad", "close-circle", "factsCut"],
    failed: ["bad", "close-circle", "factsFailed", "fix"],
    stale: ["warn", "alert", "factsStale", "check"],
    unchecked: ["warn", "alert", "factsUnchecked", "check"],
    unknown: ["warn", "question", "factsUnknown"],
    running: ["wait", "clock", "factsRunning"],
    checked: ["ok", "check-circle", "factsChecked"],
    undone: ["warn", "alert", "factsUndone"],
  };
  const RESULTS = { passed: ["ok", "check-circle"], failed: ["bad", "close-circle"], unknown: ["warn", "question"], running: ["wait", "clock"] };

  return { create(host) {
    const { t, escape, icon, plural, setMarkup, ask, openAgent, unfollow } = host;
    const code = (text) => `<code dir="ltr">${escape(text)}</code>`;

    /* "1 failed, 123 passed", or the exit code when the program did not say. */
    function numbers(check) {
      const parts = check.kind === "tests" ? [["factsTestsFailed", check.failures], ["factsTestsPassed", check.passed]] : [["factsErrors", check.failures]];
      return parts.filter(([, count]) => count).map(([key, count]) => plural(key, count)).join(", ") ||
        (check.code ? t("factsExit").replace("{code}", check.code) : "");
    }
    function phrase(facts, state) {
      if (state === "undone") return escape(plural("factsUndone", facts.undone.length));
      const key = state !== "checked" ? STATES[state][2] : facts.later ? "factsLater" : facts.changed ? "factsChecked" : "factsPassed";
      const told = facts.check && (state === "failed" || state === "checked") ? numbers(facts.check) : "";
      return escape(t(key)).replace("{check}", () => (facts.check ? code(facts.check.text) + (told ? " — " + escape(told) : "") : ""));
    }
    /* What the button says to the agent, as the user's own message. */
    function request(facts, state) {
      const check = facts.check ? "`" + facts.check.text + "`" : "", told = facts.check ? numbers(facts.check) : "";
      return state === "failed" ? t("factsSayFix").replace("{check}", () => check + (told ? " — " + told : ""))
        : state === "stale" ? t("factsSayStale").replace("{check}", () => check) : t("factsSayCheck");
    }
    /* The state the agent can be asked about; an answer cut off goes on first ("Continue" is under it). */
    const asked = (facts) => (facts.state === "cut" ? "" : [facts.state, ...facts.also].find((state) => STATES[state]?.[3]) || "");

    function row(facts, one, level, mark, text, notes) {
      const from = one.agent ? `<span class="facts-agent">${icon("agents")}${escape(one.agent)}</span>` : "";
      const inner = `<span class="facts-mark">${icon(mark)}</span><span class="facts-what">${text}</span>` +
        `<small dir="auto">${Way.dots(...notes.filter(Boolean), from)}</small>`;
      const leads = one.agent_id || Number.isInteger(one.block);
      return leads ? `<button type="button" class="facts-row ${level}" data-action="facts-row" data-index="${one.agent_id ? "" : one.block}" data-agent="${escape(one.agent_id || "")}">${inner}</button>`
        : `<div class="facts-row ${level}">${inner}</div>`;
    }
    function details(facts) {
      const part = (title, rows) => (rows.length ? `<section><h5>${escape(title)}</h5>${rows.join("")}</section>` : "");
      return part(t("factsEdits").replace("{count}", facts.changed), facts.edits.map((edit) =>
        row(facts, edit, "", "edit", edit.path ? `<bdi dir="ltr">${escape(edit.path)}</bdi>` : code(edit.text), [edit.document && escape(t("factsDocument")),
          edit.guessed ? escape(t("factsGuessed")) : edit.command && `${escape(t("factsByCommand"))}${edit.by ? " " + code(edit.by) : ""}`]))) +
        part(t("factsChecks"), facts.checks.map((check) => row(facts, check, ...RESULTS[check.result], code(check.text),
          [escape((["failed", "passed"].includes(check.result) && numbers(check)) || t("factsResult_" + check.result)), check.why && escape(t("factsWhy_" + check.why)),
            check.project && escape(t("factsProject")), check.elsewhere && escape(t("factsElsewhere")), check.before && escape(t("factsBeforeEdit"))]))) +
        part(t("factsNotDone"), facts.undone.map((one) => row(facts, one, "warn", "ban", code(one.text),
          [one.why === "failed" ? escape(one.name) : escape(t("factsWhy_" + one.why))]))) +
        part(t("factsBackground"), facts.running.map((one) => row(facts, one, "", "clock", code(one.text), []))) +
        part(t("factsNamed"), facts.named.map((text) => row(facts, {}, "quiet", "question", code(text), [])));
    }

    /* node: the line's own element, kept with the answer, so it stays open when the chat is drawn again. */
    function draw(node, message, last) {
      const facts = message.facts;
      // Edits that were taken back are gone: nothing of them waits for a check.
      const states = [facts.state, ...facts.also].filter((one) => !message.reverted || !["unchecked", "stale"].includes(one));
      const [level, mark] = STATES[states[0] || facts.state], state = last && states.length ? asked({ state: states[0], also: states.slice(1) }) : "";
      node._message = message;
      node._last = last;
      node.style.display = states.length ? "" : "none";
      node.className = "turn-facts " + level;
      const said = states.map((one) => `<span class="facts-said ${STATES[one][0]}${one === "undone" && one !== states[0] ? " more" : ""}">${phrase(facts, one)}</span>`);
      const words = `<span class="facts-mark">${icon(mark)}</span><span class="facts-words" dir="auto">${said.join(" · ")}</span>`;
      const more = ["checks", "edits", "undone", "running", "named"].some((part) => facts[part].length);
      setMarkup(node, `<div class="facts-line">` + (more ? `<button type="button" class="facts-head" data-action="facts-open" aria-expanded="${!!node._open}">` +
        `${words}${icon("chevron-down", "facts-chevron")}</button>` : `<div class="facts-head">${words}</div>`) +
        (state ? `<button type="button" class="btn facts-ask" data-action="facts-ask">${escape(t(STATES[state][3] === "fix" ? "factsAskFix" : "factsAskCheck"))}</button>` : "") + `</div>` +
        (more && node._open ? `<div class="facts-body">${details(facts)}</div>` : ""));
    }

    /* The call a row tells of: what holds it is opened (its rows are built on opening), then it is lit. */
    async function reveal(article, key, index) {
      const find = () => [...article.querySelectorAll("[data-block]")].find((node) => node.dataset.block === `${key}-${index}`);
      const until = async () => { for (let turn = 0; turn < 20 && !find(); turn++) await new Promise((done) => setTimeout(done, 15)); };
      const work = article.querySelector("details.work-group");
      if (!find() && work && !work.open) {
        work.open = true;
        for (let turn = 0; turn < 20 && !work.querySelector(".tool-sequence"); turn++) await new Promise((done) => setTimeout(done, 15));
      }
      if (!find()) {
        const first = (node) => Number(node.dataset.sequence.slice(node.dataset.sequence.lastIndexOf("-") + 1));
        const holder = [...article.querySelectorAll("details.tool-sequence")].filter((node) => first(node) <= index).pop();
        if (holder) holder.open = true;
        await until();
      }
      const node = find();
      if (!node) return;
      for (let up = node; up && up !== article; up = up.parentElement) if (up.tagName === "DETAILS") up.open = true;
      // The call's body is built when it opens, once its words are there.
      for (let turn = 0; turn < 20 && (!turn || !node.lastElementChild.firstChild); turn++) await new Promise((done) => setTimeout(done, 15));
      unfollow();
      node.scrollIntoView({ block: node.offsetHeight > innerHeight / 2 ? "start" : "center" });
      node.classList.add("facts-lit");
      setTimeout(() => node.classList.remove("facts-lit"), 2400);
    }

    async function handle(action, data, button) {
      const node = button.closest(".turn-facts"), message = node?._message;
      if (!message) return false;
      if (action === "facts-open") {
        node._open = !node._open;
        draw(node, message, node._last);
      } else if (action === "facts-row") {
        if (data.agent) openAgent(data.agent);
        else await reveal(node.closest("[data-message]"), message.id, Number(data.index));
      } else if (action === "facts-ask") {
        button.disabled = true;
        try { await ask(request(message.facts, asked(message.facts))); }
        finally { button.disabled = false; }
      } else return false;
      return true;
    }
    return { draw, handle };
  } };
})();
