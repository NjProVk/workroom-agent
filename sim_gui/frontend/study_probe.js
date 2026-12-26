/* The check of what the learner knows already: before a new course, or in the middle of one after a break. A part of the
   Learning tab, which hands its own tools over (study.js). What is asked next and what the answers amount to the app decides
   (sim_gui/study_probe_hub.py); whether an answer was right is said at the end, with the whole outcome. */
window.StudyProbe = (function studyProbe() {
  "use strict";
  const SAYS = ["yes", "hard", "no"]; // services/study_probe.py: what the learner tells of a thing no screen can see
  const MARKS = ["yes", "likely", "no"]; // of a step in the strip; the one asked about now is marked by itself
  const GROUPS = ["yes", "likely", "held", "gone", "part", "new"]; // of the outcome, in the order they are told
  const TURNED = { yes: "in", likely: "in", part: "out", gone: "out" }; // what the learner may do with a step of a group
  const OUT = ["yes", "likely", "held"]; // what is not learned any more
  const ASIDE = { middle: "target", now: "target", app: "shield", end: "eye", trust: "info", later: "refresh" };

  return { create(page) {
    const { state, t, escape, icon, filled, plural, view, button, plain, words, part, call, draw, job, trouble, why, helps, asked, said, weekMark, number, bdi, KINDS, $ } = page;
    const probe = () => view.course?.probe;
    const course = () => view.course.course;
    const saying = {}; // what is ticked on the page of questions and not sent yet
    let shown = ""; // the task on the screen: a new one gets the cursor

    /* What is on the screen ------------------------------------------------------------------------------------------ */
    const FRAME = `<header class="st-probe-top" id="study-probe-top"></header><div id="study-probe-way"></div><div class="st-lesson"><section class="st-card st-task" id="study-task"></section><aside><section class="st-card" id="study-probe-how"></section></aside></div>`;
    const OUTCOME = `<div id="study-top"></div><div id="study-trouble"></div><div class="st-two"><section class="st-card" id="study-found"></section><section class="st-card" id="study-road"></section></div><section class="st-card" id="study-answers"></section><div class="st-actions" id="study-actions"></div>`;
    function screen() {
      const now = probe();
      return !now ? "" : now.state === "done" ? "outcome" : now.state === "wait" && !now.answered && !now.said ? "making" : "probe";
    }
    const task = () => (probe()?.state === "task" && !(view.lesson && view.course.lesson?.state === "going") ? probe().task : null);

    /* The first task is not there yet, or none came. */
    function drawMaking(at, bad) {
      const fresh = probe().fresh;
      part("study-making", `<span class="st-mark">${icon(bad ? "alert" : "target")}</span><h1>${escape(t(bad ? "studyProbeFailed" : "studyProbeMaking"))}</h1><p class="st-goal" dir="auto">${Way.said(course().title)}</p>` +
        (bad ? `<p class="st-bad" role="alert">${escape(why(bad))}</p>` : `<p>${escape(t("studyProbeMakingHelp"))}${at?.own ? ` ${escape(t("studyMakingHelp"))}` : ""}</p>${WORKING}`) +
        `<div class="st-row">${bad ? button("study-probe-go", "refresh", t("shownAgain"), "", " primary") + helps(bad) : ""}${button("study-probe-drop", "", t(fresh ? "studyProbeSkip" : "cancel"))}</div>`);
    }
    const WORKING = `<p class="st-work" role="status"><span class="spinner"></span><span id="study-elapsed"></span></p>`;

    /* The check itself ------------------------------------------------------------------------------------------------- */
    function drawProbe() {
      const now = probe(), some = now.answered + now.said > 0;
      part("study-probe-top", `<div><h1>${escape(t(now.fresh ? "studyProbe" : "studyProbeNow"))}</h1><p dir="auto">${Way.said(course().title)}</p></div>${button("study-probe-end", "", t(some ? "studyProbeEnough" : now.fresh ? "studyProbeSkip" : "cancel"), 'id="study-probe-end"')}`);
      part("study-probe-way", way(now));
      if (now.state === "words") return void sayCard(now);
      how(now.fresh ? "middle" : "now", "app", "end");
      if (now.state === "wait") return void waitCard();
      const one = now.task, heard = view.heard[one.id] || {}, off = view.asking === "try:" + one.id ? " disabled" : "";
      view.since[one.id] ||= Date.now();
      part("study-task", `<header class="st-task-head"><span class="st-eyebrow">${escape(filled("studyKind_" + one.kind, { n: one.pick }))}</span><small dir="auto">${Way.said(filled("studyProbeStep", { n: one.number, all: one.of, title: one.title }))}</small></header>${asked(one, off)}` +
        `<div class="st-row st-send">${button("study-answer", "", t("studySure"), `data-sure="1" id="study-sure"${off}`, " primary")}${button("study-answer", "", t("studyUnsure"), off)}${button("study-probe-dunno", "", t("studyDontKnow"), `id="study-dunno"${off}`)}` +
        `<small>${escape(t("studyProbeDunnoHelp"))}</small></div>${said(one, heard)}<footer class="st-task-foot"><span class="st-grow"></span>${plain("study-probe-bad", t("studyBad"), `data-id="${one.id}"`)}</footer>`);
      if (shown !== one.id) {
        shown = one.id;
        if ($("#study-task") && (document.activeElement === document.body || $("#study-task").closest(".st").contains(document.activeElement))) page.first()?.focus({ preventScroll: true });
      }
    }
    /* The steps of the plan in their order, and what is held of each: a colour and a pattern, and in words for who listens. */
    function way(now) {
      if (!now.way.length) return "";
      const count = (mark) => now.way.filter((step) => step.mark === mark).length, all = now.way.length;
      const name = [...MARKS.map((mark) => `${t("studyProbeKey_" + mark)}: ${number(count(mark))}`), filled("studyOf", { n: number(MARKS.reduce((sum, mark) => sum + count(mark), 0)), all: number(all) })].join(", ");
      return `<div class="st-way" role="img" aria-label="${escape(name)}" style="--steps:${all}">${now.way.map((step) => `<i class="${step.now ? "now" : step.mark}" title="${escape(step.title)}"></i>`).join("")}</div>` +
        `<div class="st-key">${MARKS.map((mark) => `<span><i class="${mark}"></i>${escape(t("studyProbeKey_" + mark))}</span>`).join("")}${now.task ? `<span><i class="now"></i>${escape(t("studyProbeKey_now"))}</span>` +
          `<b>${escape(filled(now.left ? "studyProbeAt" : "studyProbeLast", { n: now.answered + 1, left: now.left }))}</b>` : ""}</div>`;
    }
    const how = (...rows) => part("study-probe-how", `<h2>${escape(t(rows.includes("trust") ? "studyProbeWords" : "studyProbeHow"))}</h2><ul class="st-how">${rows.map((one) => `<li>${icon(ASIDE[one])}<p><strong>${escape(t("studyProbeHow_" + one))}</strong>${escape(t("studyProbeHowHelp_" + one))}</p></li>`).join("")}</ul>`);
    function waitCard() {
      const bad = trouble();
      part("study-task", bad ? `<div class="st-trouble" role="alert">${icon("alert")}<p>${escape(why(bad))}</p>${button("study-probe-go", "refresh", t("shownAgain"))}${helps(bad)}</div>`
        : `<h2>${escape(t("studyProbeNextMaking"))}</h2>${WORKING}<p class="st-muted">${escape(t("studyProbeWaitHelp"))}</p>`);
    }

    /* What only the learner can tell: a page of questions, each with three answers. */
    function sayCard(now) {
      const { rows, from, to, all } = now.words;
      how("trust", "later");
      part("study-task", `<header class="st-task-head"><h2>${escape(t("studyProbeCan"))}</h2><small>${escape(filled("studyProbeCanAt", { from, to, all }))}</small></header><div class="st-says">${rows.map((row) =>
        `<fieldset class="st-say"><legend dir="auto">${Way.said(row.title)}</legend>${row.can ? `<p dir="auto">${Way.said(row.can)}</p>` : ""}<div class="st-three">${SAYS.map((one) =>
          `<label><input type="radio" name="study-say-${row.id}" id="study-say-${row.id}-${one}" value="${one}" data-study-say="${row.id}"><span>${escape(t("studyProbeSay_" + one))}</span></label>`).join("")}</div></fieldset>`).join("")}</div>` +
        `<div class="st-row">${button("study-probe-said", "", t("setupNext"), 'id="study-probe-said"', " primary")}${from > 1 ? button("study-probe-back", "", t("back")) : ""}</div>`);
    }
    const ticked = (field) => saying[field.dataset.studySay] === field.value;
    const say = (field) => {
      saying[field.dataset.studySay] = field.value;
      window.FieldWrong.clear($("#study-task"));
    };

    /* What it amounts to --------------------------------------------------------------------------------------------------- */
    function drawOutcome() {
      const { result, fresh } = probe(), { steps, left } = result;
      const change = (name, before, now) => `<div><dt>${escape(t(name))}</dt><dd>${before === now ? escape(number(now)) : `<span class="st-was"><del>${escape(number(before))}</del>${icon("arrow-right", "flip")}<span>${escape(number(now))}</span></span>`}</dd></div>`;
      const times = [result.tasks ? plural("studyTasks", result.tasks) : "", result.words ? plural("studyQuestions", result.words) : "", result.minutes ? plural("studyMinutes", result.minutes) : ""].filter(Boolean);
      page.head(t(!left ? "studyOutcomeAll" : fresh ? "studyOutcome" : "studyOutcomeNow"), `<span dir="auto">${Way.said(course().title)}</span>${times.map((one) => ` · ${escape(one)}`).join("")}`,
        `<dl class="st-facts">${change(fresh ? "studySteps" : "studyStepsAhead", result.were, left)}${fresh && left ? change("studyWeeks", result.weeks_was, result.weeks_now) : ""}<div><dt>${escape(t("studyLesson"))}</dt><dd>${escape(plural("studyMinutes", course().minutes))}</dd></div></dl>`);
      const bad = trouble();
      part("study-trouble", bad ? `<div class="st-trouble" role="alert">${icon("alert")}<p>${escape(why(bad))}</p>${helps(bad)}</div>` : "");
      part("study-found", `<h2>${escape(t("studyFound"))}<small>${escape(t(left ? "studyFoundHelp" : "studyFoundAll"))}</small></h2>${GROUPS.map((name) => found(name, steps.filter((step) => step.was === name))).join("")}` +
        (result.lacked.length ? `<p class="st-lacked">${icon("info")}<span>${escape(t("studyLacked"))} <span dir="auto">${Way.dots(...result.lacked.map(bdi))}</span></span></p>` : ""));
      plan(result);
      answers(result);
      const harder = result.harder ? button("study-probe-harder", "", t("studyHarder"), "", left ? "" : " primary") : "";
      part("study-actions", button("study-probe", "refresh", t("studyProbeAgain")) + `<span class="st-grow"></span>${button("study-probe-drop", "", t(fresh ? "studyKeepPlan" : "studyKeepCourse"))}${harder}` +
        (left || !fresh || !harder ? button("study-probe-use", "", t(fresh ? "studyBegin" : "studyGoOn"), "", " primary") : ""));
    }
    const reason = (step) => step.swapped ? t(OUT.includes(step.group) ? "studyTurnedOut" : "studyTurnedIn") : step.why === "count" && step.all ? filled("studyTried", { right: step.right, all: step.all }) : { unsure: t("studyWhy_unsure"), light: t("studyWhy_light"), word: t("studyWhy_word"), hard: t("studyWhy_hard") }[step.why] || t("studyWhy_unasked");
    /* One group of steps: those the learner may turn over stand each in a line of its own. */
    function found(name, steps) {
      const rows = name === "held" ? steps.filter((step) => step.all) : steps;
      if (!rows.length) return "";
      return `<section class="st-found"><header><i class="${name}" aria-hidden="true"></i><h3>${escape(t("studyFound_" + name))} · ${escape(number(rows.length))}</h3><small>${escape(t("studyFoundHelp_" + name))}</small></header>` +
        (TURNED[name] ? `<ul>${rows.map((step) => `<li${step.swapped ? ' class="turned"' : ""}><span dir="auto">${Way.said(step.title)}</span><small>${escape(reason(step))}</small>` +
          `${button("study-probe-turn", "", t((TURNED[name] === "in") !== step.swapped ? "studyPutIn" : "studyTakeOut"), `data-step="${step.id}" id="study-turn-${step.id}" aria-label="${escape(`${t((TURNED[name] === "in") !== step.swapped ? "studyPutIn" : "studyTakeOut")}: ${step.title}`)}"`, " small")}</li>`).join("")}</ul>`
          : `<p dir="auto">${Way.dots(...rows.map((step) => bdi(step.title)))}</p>`) + `</section>`;
    }
    /* The plan as it would be: the weeks with what is left, a step gone through faster in a broken line. */
    function plan(result) {
      const weeks = new Map(), short = result.steps.some((step) => step.group === "part");
      for (const step of result.steps) if (!OUT.includes(step.group)) weeks.set(result.weeks[step.id], [...(weeks.get(result.weeks[step.id]) || []), step]);
      const whole = Object.fromEntries(course().steps.map((step) => [step.id, step]));
      const chip = (step) => `<button type="button" id="study-step-${step.id}" class="st-step${step.group === "part" ? " short" : ""}" data-action="study-step" data-step="${step.id}" aria-expanded="${view.step === step.id}">${icon(KINDS[whole[step.id].kind])}<span dir="auto">${Way.said(step.title)}</span>${step.group === "part" ? `<span class="sr-only">, ${escape(t("studyStepPart"))}</span>` : ""}</button>`;
      const more = (step) => `<div class="st-step-more">${whole[step.id].can ? `<p><b>${escape(t("studyStepCan"))}</b> <span dir="auto">${Way.said(whole[step.id].can)}</span></p>` : ""}${whole[step.id].about ? `<p class="st-muted" dir="auto">${Way.said(whole[step.id].about)}</p>` : ""}</div>`;
      part("study-road", !weeks.size ? "" : `<h2>${escape(t("studyPlanWeeks"))}</h2><ol class="st-road">${[...weeks].map(([at, steps]) => {
        const open = steps.find((step) => step.id === view.step);
        return `<li>${weekMark(at)}<div>${steps.map(chip).join("")}${open ? more(open) : ""}</div></li>`;
      }).join("")}</ol>${short ? `<p class="st-muted st-note">${escape(t("studyShorter"))}</p>` : ""}`);
    }
    /* What was asked and answered, what is right and why. */
    function answers({ answers: rows }) {
      const typed = (one) => (Array.isArray(one.done.typed) ? one.done.typed.join(one.kind === "build" ? " " : one.kind === "order" ? " → " : "; ") : String(one.done.typed ?? ""));
      const signs = { right: "check", wrong: "close", opened: "question" };
      const row = (one) => {
        const code = one.code ? ' class="code" dir="ltr"' : ' dir="auto"', right = one.done.verdict === "right", value = (text) => (one.code ? escape(text) : Way.said(text));
        return `<li class="${one.done.verdict}"><span class="st-sign">${icon(signs[one.done.verdict])}</span><div><small dir="auto">${Way.said(one.title)}</small><div class="st-was-asked">${words(one.text)}</div>` +
          `<dl>${one.done.verdict === "opened" ? "" : `<div><dt>${escape(t("studyAnswer"))}</dt><dd${code}>${value(typed(one))}${right && !one.sure ? ` <small>${escape(t("studyUnsure").toLocaleLowerCase(state.settings.language || "en"))}</small>` : ""}</dd></div>`}` +
          (right ? "" : `<div><dt>${escape(t("studyRight"))}</dt><dd${code}>${value(one.answer)}</dd></div>`) + `</dl>` +
          (one.done.pardoned ? `<p class="st-muted">${escape(t("studyPardoned"))}</p>` : one.looked ? `<p class="st-work"><span class="spinner"></span>${escape(t("studyTeacherLooks"))}</p>` : one.done.say ? words(one.done.say, "st-muted") : "") +
          (one.steps?.length ? `<details${view.open["why:" + one.id] ?? !right ? " open" : ""} data-study-open="why:${one.id}"><summary>${escape(t("studySolution"))}</summary><ol>${one.steps.map((text) => `<li dir="auto"><span>${Way.said(text)}</span></li>`).join("")}</ol></details>` : "") +
          `${plain("study-probe-bad", t("studyBad"), `data-id="${one.id}"`)}</div></li>`;
      };
      part("study-answers", !rows.length ? "" : `<header><h2>${escape(t("studyAnswers"))}<small>${escape(t("studyAnswersHelp"))}</small></h2>${button("study-probe-answers", "eye", t(view.open.answers ? "studyAnswersClose" : "studyAnswersOpen"), `aria-expanded="${!!view.open.answers}" id="study-answers-open"`)}</header>` +
        (view.open.answers ? `<ol class="st-answers">${rows.map(row).join("")}</ol>` : ""));
    }
    /* Where a check can be begun: under the plan, and in the middle of a course. */
    const offer = (title, help, action) => `<div class="st-offer"><p><strong>${escape(t(title))}</strong>${escape(t(help))}</p>${button("study-probe", "target", t(action))}</div>`;

    /* What the learner does --------------------------------------------------------------------------------------------------- */
    async function send(one, typed, sure, dunno = false) {
      if (view.asking) return;
      const told = await call("probe_try", { task: one.id, typed: dunno ? "" : typed, sure, dunno, seconds: Math.round((Date.now() - (view.since[one.id] || Date.now())) / 1000) }, "try:" + one.id);
      if (!told) return;
      if (told.heard) view.heard[one.id] = told.heard;
      draw();
      (told.heard ? page.first() : probe()?.state === "task" ? page.first() : probe()?.state === "done" ? $("#study-actions .primary") : $("#study-probe-end"))?.focus({ preventScroll: true });
      if (probe()?.state === "done") $("#study-top")?.closest(".st").scrollTo({ top: 0 });
    }
    async function handle(action, data) {
      switch (action) {
        case "study-probe": view.open = {}; view.step = ""; await call("probe"); break;
        case "study-probe-go": await call("probe_go"); break;
        case "study-probe-dunno": if (task()) await send(task(), "", true, true); break;
        case "study-probe-end": await call("probe_end"); break;
        case "study-probe-drop": await call("probe_drop"); break;
        case "study-probe-use": await call("probe_use"); break;
        case "study-probe-harder": await call("probe_harder"); break;
        case "study-probe-turn": await call("probe_turn", { step: data.step }); break;
        case "study-probe-back": await call("probe_back"); break;
        case "study-probe-said": {
          const now = probe().words.rows.map((row) => row.id);
          if (await call("probe_say", { said: Object.fromEntries(now.filter((one) => saying[one]).map((one) => [one, saying[one]])) })) $("#study-task input, #study-task .btn, #study-actions .primary")?.focus({ preventScroll: true });
          break;
        }
        case "study-probe-answers": view.open.answers = !view.open.answers; draw(); $("#study-answers-open")?.focus({ preventScroll: true }); break;
        case "study-probe-bad":
          if (await page.ask({ title: t("studyBadAsk"), text: t("studyBadText"), yes: t("studyBadYes") })) await call("probe_bad", { task: data.id });
          break;
        default: return false;
      }
      return true;
    }
    return { FRAME, OUTCOME, UNSAID: ".st-say:not(:has(input:checked))", screen, task, draw: drawProbe, drawMaking, drawOutcome, offer, send, say, ticked, handle };
  } };
})();
