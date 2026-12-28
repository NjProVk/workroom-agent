/* The learning mode (Settings -> Schedule): the tab beside Code with the courses. The app runs a course and decides what
   is right and when it comes back (sim_gui/study_hub.py); here is what the learner sees: the goal, the plan with the team
   that made it, the lesson, what holds. Nothing of an answer is on the page before the app has opened it. */
window.StudyPage = (function studyPage() {
  "use strict";
  const ROLES = { map: "list", compose: "edit", check: "shield", teach: "chat" };
  const COURSE = { speaker: "volume" }; // a model names a course's icon by the thing, the app has it by another name
  const DUNNO = "?dunno"; // services/study.py: "I don't know" in the place of one answer
  const KINDS = { remember: "layers", understand: "spark", computer: "code", hands: "target", speak: "mic" };
  const STATES = { new: "", begun: "clock", shaky: "alert", likely: "check", holds: "check", firm: "star" };
  const IDEAS = { exam: "target", guitar: "volume", code: "code", anatomy: "layers", speak: "mic", draw: "palette" };
  const DEPTHS = ["brief", "usual", "thorough"]; // services/study.py
  const LEVELS = ["new", "some", "good", "probe"], MINUTES = [10, 15, 25, 35, 45, 60], DAYS = [1, 2, 3, 4, 5, 6, 7], SHORT = 10;
  const ANSWERS = "#study-answer, #study-task .st-option, #study-task .st-gap, #study-task .st-tile, #study-task .st-pairs button";
  const TOLD = ["explain", "write"]; // what a model holds against its points
  const FREE = ["type", "gaps", "build"]; // services/study.py: answers in one's own words

  return { create(host) {
    const { state, rpc, t, escape, icon, toast, ask, filled, plural, duration, money, lost, openBooks, inFront, tellAgent } = host;
    const view = { data: null, course: null, id: "", lesson: false, at: null, goal: { text: "", level: "new", minutes: 25, days: 4, depth: "usual", until: "" }, book: null, typed: {}, holes: {}, heard: {}, since: {},
      asking: "", words: { talk: "", wish: "", wishes: "", lesson: "", note: "", noted: "" }, sent: "", open: {}, step: "", topic: "", noted: "", result: null, drawn: {}, screen: "" };
    let root = null, ticking = 0;
    const $ = (selector) => root?.querySelector(selector);
    const language = () => state.settings.language || "en";
    const number = (value) => Number(value).toLocaleString(language());
    const percent = (part) => new Intl.NumberFormat(language(), { style: "percent" }).format(part);
    /* "tomorrow", "in 3 days", in the reader's language. */
    const inDays = (days) => new Intl.RelativeTimeFormat(language(), { numeric: "auto" }).format(days, "day");
    const daysTo = (at) => Math.max(0, Math.round((at * 1000 - Date.now()) / 864e5));
    const courseIcon = (row) => icon(COURSE[row.icon] || row.icon || "spark");
    const button = (action, ic, label, more = "", look = "") => `<button type="button" class="btn${look}" data-action="${action}" ${more}>${ic ? icon(ic) : ""}${escape(label)}</button>`;
    const plain = (action, label, more = "") => `<button type="button" class="st-plain" data-action="${action}" ${more}>${escape(label)}</button>`;
    /* What a model wrote: its own direction, a paragraph where it left a line free. */
    const words = (text, cls = "") => String(text || "").split(/\n{2,}/).filter((one) => one.trim()).flatMap(parted).map((one) => coded(one) ? `<p class="code" dir="ltr">${escape(one.replace(/^\n+|\s+$/g, ""))}</p>`
      : `<p dir="auto"${cls ? ` class="${cls}"` : ""}>${Way.said(one.trim()).replace(/\n/g, "<br>")}</p>`).join("");
    /* Where a program is learned: lines of one keep their spaces and stand in letters of one width. */
    const LINE = /^\s*(#.*|(import|from|def|class|for|while|if|elif|else|try|except|return|with|const|let|var|function)\b.*[:;{)\w]|[\w.[\]"', ]+\s*[-+*/]?=[^=].*|[\w.]+\(.*\)?;?|[)\]}].*|.*[{;]|([a-z_][\w./-]*|[\w/-]+\.\w+):)\s*$/;
    // Lines that are nothing but code whatever stands in them: a tag, a part of a query, a command of a terminal.
    const SURE = /^\s*(<[/!a-zA-Z][^>]*>?.*|(SELECT|FROM|WHERE|(LEFT|RIGHT|INNER|OUTER|CROSS|FULL)? ?JOIN|GROUP BY|ORDER BY|HAVING|LIMIT|INSERT INTO|UPDATE|DELETE FROM|VALUES|SET|CREATE TABLE|UNION)\b.*|[$>] \S.*|(git|npm|npx|pip|python3?|node|docker|sudo|curl|cd|mkdir|ssh|chmod) [\w./~-].*)$/;
    const programming = () => view.course?.course.steps.some((step) => step.kind === "computer");
    const coded = (text) => programming() && (/\w\(|\w ?=|[{};]|^\s*(for|while|if|elif|else|try|except|finally|def|class|with|match|case)\b.*:\s*$/m.test(text) || SURE.test(text.split("\n").find((line) => line.trim()) || "")) && text.split("\n").every((line) => !line.trim() || LINE.test(line) || SURE.test(line)) && !/^\S+ [^\n(="]{12,}[.?!:]$/.test(text.trim());
    /* A paragraph where a program stands right under the words about it, each part by itself. */
    const parted = (text) => !programming() || coded(text) ? [text] : text.split("\n").reduce((parts, line) => {
      const code = coded(line) || (parts.at(-1)?.code && (!line.trim() || LINE.test(line) && /^\s|^(else|try|finally)\b/.test(line)));
      if (parts.length && parts.at(-1).code === !!code) parts.at(-1).rows.push(line); else parts.push({ code: !!code, rows: [line] });
      return parts;
    }, []).map((part) => part.rows.join("\n"));
    const piece = (text) => (programming() && /\w\(|["'[\]{}=<>]/.test(text) ? `<code dir="ltr">${escape(text)}</code>` : `<span dir="auto">${Way.said(text)}</span>`);
    const bdi = (text) => `<bdi>${escape(text)}</bdi>`;
    const select = (path, rows, chosen, label) => `<select data-study="${path}" id="study-${path.replace(/\W/g, "-")}" aria-label="${escape(label)}">${rows.map(([value, name, note, face]) => `<option value="${escape(value)}"${String(value) === String(chosen) ? " selected" : ""}${note ? ` data-note="${escape(note)}"` : ""}${face ? ` data-face="${escape(face)}"` : ""}>${escape(name)}</option>`).join("")}</select>`;
    const minutes = (chosen) => [...new Set([...MINUTES, Number(chosen)])].sort((a, b) => a - b).map((one) => [one, plural("studyMinutes", one)]);
    const days = () => DAYS.map((one) => [one, plural("studyDays", one)]);
    const depths = () => DEPTHS.map((one) => [one, t("studyDepth_" + one), t("studyDepthHelp_" + one), t("studyDepthIs_" + one)]);

    /* The app ------------------------------------------------------------------------------------------------------ */
    function take(answer) {
      if (!answer?.courses) return;
      view.data = { courses: answer.courses, job: answer.job, waiting: answer.waiting || [], troubles: answer.troubles || {} };
      if (answer.open && answer.open.course.id === view.id) view.course = answer.open;
      if (answer.heard?.ask) view.asking = "say:" + answer.heard.task; // the Teacher looks at it next (send)
    }
    /* waits: what is being thought about by a model meanwhile, shown at its place. */
    async function call(action, args = {}, waits = "") {
      const asked = view.id;
      if (waits) {
        view.asking = waits;
        draw();
      }
      try {
        const answer = await rpc("study", { action, id: asked, ...args });
        take(answer);
        return answer;
      } catch (error) {
        wrong(error);
        return null;
      } finally {
        if (waits && view.asking === waits) view.asking = "";
        draw();
      }
    }
    function wrong(error) {
      const field = { goal: "#study-goal", talk: "#study-talk", wishes: "#study-wishes-text", note: "#study-note", noted: "#study-noted", say: probe.UNSAID }[error.wrong?.field];
      if (field && $(field)) FieldWrong.show($(field), error.message);
      else toast(error.message, true);
    }
    /* Something was prepared, or did not come out. Whoever asked for it and looks elsewhere is told. */
    function update(payload) {
      const before = view.data?.job, waited = view.course?.probe?.state === "wait";
      take(payload);
      const course = before && !before.ahead && !payload.job && payload.courses.find((row) => row.id === before.course);
      if (before && !before.ahead && !payload.job && !inFront()) {
        const trouble = payload.troubles[before.course];
        if (trouble) toast(`${t("study")}: ${why(trouble)}`, true);
        else if (course && before.kind !== "probe") toast(filled(before.kind === "map" ? "studyPlanReady" : "studyLessonReady", { name: course.title }));
      }
      if (waited && view.course?.probe && view.course.probe.state !== "wait" && !inFront()) toast(filled("studyProbeReady", { name: view.course.course.title }));
      draw();
    }
    function link() {
      const node = document.querySelector("#study-link");
      if (node) node.hidden = !state.settings.study;
    }
    const job = () => (view.data?.job?.course === view.id ? view.data.job : null);
    const waits = () => !!view.data?.waiting.includes(view.id);
    const trouble = () => view.data?.troubles[view.id];
    const why = (row) => filled("studyTrouble_" + row.key, { detail: row.detail || "" });
    const lesson = () => view.course?.lesson;

    /* What is on the screen --------------------------------------------------------------------------------------- */
    const FRAMES = {
      start: () => `<section class="st-hero"><p class="st-eyebrow">${escape(t("study"))}</p><h1>${escape(t("studyAsk"))}</h1><p>${escape(t("studyAskHelp"))}</p>` +
        `<form class="st-ask" id="study-ask"><textarea id="study-goal" rows="1" maxlength="400" aria-label="${escape(t("studyAsk"))}" placeholder="${escape(t("studyGoalHint"))}"></textarea>` +
        `<button type="submit" class="btn primary" id="study-begin">${escape(t("studyMakePlan"))}${icon("arrow-right", "flip")}</button></form>` +
        `<div class="st-choices" id="study-choices"></div><div class="st-chips" role="group" aria-label="${escape(t("studyIdeas"))}">` +
        Object.entries(IDEAS).map(([key, ic]) => `<button type="button" data-action="study-idea" data-idea="${key}">${icon(ic)}${escape(t("studyIdea_" + key))}</button>`).join("") + `</div></section><section id="study-courses"></section>`,
      making: () => `<section class="st-making" id="study-making"></section>`,
      plan: () => `<div id="study-top"></div><div id="study-trouble"></div><div class="st-two"><div class="st-col"><section class="st-card" id="study-road"></section><section class="st-card" id="study-who"></section></div>` +
        `<div class="st-col"><section class="st-card" id="study-team"></section><section class="st-card" id="study-books"></section></div></div><div class="st-actions" id="study-actions"></div>`,
      course: () => `<div id="study-top"></div><div id="study-today"></div><div class="st-two"><div class="st-col"><section class="st-card" id="study-numbers"></section><section class="st-card" id="study-road"></section>` +
        `<section class="st-card" id="study-mistakes"></section><section class="st-card" id="study-notes"></section></div><div class="st-col"><section class="st-card" id="study-offers"></section><section class="st-card" id="study-wishes"></section><section class="st-card" id="study-books"></section><section class="st-card" id="study-team"></section>` +
        `<section class="st-card" id="study-thrown"></section><section class="st-card" id="study-own"></section></div></div>`,
      lesson: () => `<header class="st-lesson-name" id="study-name"></header><div class="st-stages" id="study-stages"></div><div class="st-lesson"><section class="st-card st-task" id="study-task"></section><aside><section class="st-card" id="study-again"></section>` +
        `<section class="st-card" id="study-idea"></section><section class="st-card st-talk" id="study-teacher"></section><section class="st-card" id="study-notes"></section></aside></div>`,
      result: () => `<section class="st-card st-result" id="study-result"></section>`,
      probe: () => probe.FRAME,
      outcome: () => probe.OUTCOME,
    };
    function screen() {
      if (!view.data) return "";
      if (view.result) return "result";
      if (!view.id) return "start";
      if (!view.course) return "making";
      if (view.course.course.state === "plan" && job()?.kind === "map") return "making";
      if (view.lesson && lesson()?.state === "going") return "lesson";
      return probe.screen() || (view.course.course.state === "plan" ? "plan" : "course");
    }
    /* A part is drawn again only when it says something else: what is being typed beside it stays as it is. */
    function part(id, html) {
      const node = root && document.getElementById(id);
      if (!node || view.drawn[id] === html) return false;
      const active = document.activeElement, held = node.contains(active) ? active.id : "", marked = held && active.selectionStart;
      const said = held && ("studyText" in active.dataset ? textOf(active.dataset.studyText) : "studyGap" in active.dataset ? gapsOf(taskHere())[active.dataset.studyGap] ?? "" : null);
      const stayed = Redraw.into(node, view.drawn[id] = html, said === active?.value);
      node.hidden = !html;
      node.querySelectorAll("select").forEach(InlineSelect.attach);
      node.querySelectorAll("[data-study-text]").forEach((field) => { field.value = textOf(field.dataset.studyText); });
      node.querySelectorAll("[data-study-gap]").forEach((field) => { field.value = gapsOf(taskHere())[field.dataset.studyGap] ?? ""; });
      node.querySelectorAll("[data-study-say]").forEach((field) => { field.checked = probe.ticked(field); });
      const again = held && !stayed && document.getElementById(held);
      if (again) {
        again.focus({ preventScroll: true });
        try { if (marked != null) again.setSelectionRange(marked, marked); } catch { /* a field without a cursor */ }
      }
      return true;
    }
    const textOf = (path) => view.words[path] ?? String(view.typed[path] ?? "");
    /* A model's answer comes late: the focus goes on from the part it was asked in, not from another field that is written in by now. */
    function lead(part, node) {
      const here = document.activeElement, away = here?.matches("input, textarea") && !here.closest("#" + part);
      if (!away) node?.focus({ preventScroll: true });
      return !away;
    }
    function draw() {
      if (!root?.isConnected) return;
      const now = screen(), name = `${now}:${view.id}`;
      if (view.screen !== name) {
        view.screen = name;
        view.drawn = {};
        root.className = "st";
        root.dataset.screen = now;
        root.innerHTML = now ? FRAMES[now]() : `<div class="st-making"><span class="spinner"></span></div>`;
        root.scrollTop = 0;
        if (now === "start") {
          const goal = $("#study-goal");
          goal.value = view.goal.text;
          grow(goal);
        }
      }
      ({ start: drawStart, making: drawMaking, plan: drawPlan, course: drawCourse, lesson: drawLesson, result: drawResult, probe: probe.draw, outcome: probe.drawOutcome }[now] || (() => {}))();
      tick();
    }
    /* The time a model has been at it, counted while it is on the screen. */
    function tick() {
      clearTimeout(ticking);
      const node = $("#study-elapsed"), one = view.data?.job;
      if (!node || !one) return;
      node.textContent = duration(Math.max(0, Date.now() / 1000 - one.began));
      ticking = setTimeout(tick, 1000);
    }
    const grow = (field) => {
      field.style.height = "auto";
      field.style.height = `${Math.min(field.scrollHeight, 260)}px`;
    };
    function mount(node) {
      if (!root) {
        root = document.createElement("div");
        root.id = "study-root";
        listen(root);
      }
      if (root.parentElement !== node) {
        node.replaceChildren(root);
        call(view.id ? "open" : "state");
      }
      draw();
    }
    function unmount() {
      root?.remove();
      view.screen = "";
    }

    /* The start: a goal, and the courses there are ------------------------------------------------------------------ */
    function drawStart() {
      const goal = view.goal, docs = view.book?.docs || [];
      part("study-choices", select("goal.level", LEVELS.map((one) => [one, t("studyLevel_" + one), one === "probe" ? t("studyLevelProbeHelp") : ""]), goal.level, t("studyLevel")) + select("goal.minutes", minutes(goal.minutes), goal.minutes, t("studyLesson")) +
        select("goal.days", days(), goal.days, t("studyDaysWeek")) + select("goal.depth", depths(), goal.depth, t("studyDepth")) + `<label class="st-date"><span>${escape(t("studyUntil"))}</span><input type="date" id="study-until" data-study="goal.until" value="${escape(goal.until)}"></label>` +
        (state.settings.project_library ? button("study-book", "book", docs.length ? docs.length === 1 ? docs[0].name : plural("studyFiles", docs.length) : t("studyOwnBook"), `title="${escape(t("studyBooksHelp"))}"`) : ""));
      const rows = view.data.courses;
      part("study-courses", `<header class="st-courses-head"><h2>${escape(t(rows.length ? "studyCourses" : "studyNoCourses"))}</h2>${plain("study-file-open", t("studyFromFile"))}</header>` +
        (rows.length ? `<div class="st-courses">${rows.map(courseCard).join("")}</div>` : ""));
    }
    function courseCard(row) {
      const at = view.data.job?.course === row.id ? view.data.job : null, bad = view.data.troubles[row.id];
      const said = at ? t(at.kind === "map" ? "studyMakingPlan" : at.kind === "probe" ? "studyProbeMaking" : "studyPreparing") : bad ? why(bad) : row.probe ? t(row.probe === "done" ? "studyProbeDone" : "studyProbeOpen") : row.state === "plan" ? t("studyPlanWaits") : row.lesson === "going" ? t("studyLessonOpen")
        : row.next ? filled("studyNext", { title: row.next }) : t("studyAllBegun");
      return `<article class="st-card st-course${row.lesson === "going" ? " now" : ""}"><header><span class="st-mark">${courseIcon(row)}</span><div><strong dir="auto">${Way.said(row.title)}</strong>` +
        `<small>${escape(filled("studyHolds", { n: row.holds, all: row.steps }))}</small></div></header><p>${at ? '<span class="spinner"></span> ' : ""}${escape(said)}</p>${row.state === "plan" ? "" : week(row.week)}` +
        `<footer><span>${icon("clock")}${escape(plural("studyMinutes", row.minutes))}</span>` +
        button("study-open", "", t(row.probe === "going" ? "watchResume" : row.probe ? "watchOpen" : row.state === "plan" ? "studyLookPlan" : row.lesson === "going" ? "watchResume" : "watchOpen"), `data-id="${row.id}"`, row.lesson === "going" ? " primary" : "") + `</footer></article>`;
    }
    const week = (rows) => `<ul class="st-week" aria-label="${escape(t("studyThisWeek"))}">${rows.map((day) => {
      const date = new Date(day.date + "T12:00"), name = date.toLocaleDateString(language(), { weekday: "short" });
      return `<li class="${day.on ? "on" : day.today ? "today" : day.ahead ? "next" : ""}" title="${escape(date.toLocaleDateString(language(), { weekday: "long", day: "numeric", month: "long" }))}">${escape(name)}${day.on ? `<span class="sr-only"> ${escape(t("studyDayOn"))}</span>` : ""}</li>`;
    }).join("")}</ul>`;

    /* The plan is being drawn up -------------------------------------------------------------------------------------- */
    function drawMaking() {
      const at = job(), bad = trouble();
      if (view.course?.probe && at?.kind !== "map") return void probe.drawMaking(at, bad);
      part("study-making", `<span class="st-mark">${icon(bad ? "alert" : at?.role === "books" ? "book" : ROLES.map)}</span>` +
        `<h1>${escape(bad ? t("studyPlanFailed") : at?.role === "books" ? t("studyReadingBook") : t("studyMakingPlan"))}</h1><p class="st-goal" dir="auto">${Way.said(view.goal.text || view.course?.course.asked || "")}</p>` +
        (bad ? `<p class="st-bad" role="alert">${escape(why(bad))}</p>` : `<p>${escape(t("studyMakingHelp"))}</p><p class="st-work"><span class="spinner"></span><span id="study-elapsed"></span>` +
          (at?.role === "books" ? ` · ${bdi(at.step)}, ${escape(percent(at.done / 100))}` : "") + `</p>`) +
        `<div class="st-row">${bad ? button("study-begin-again", "refresh", t("shownAgain"), "", " primary") + helps(bad) + button("study-home", "", t("back")) : button("study-stop-map", "", t("cancel"))}</div>`);
    }
    /* What helps with a trouble besides trying again. */
    const helps = (bad) => (["noModel", "key", "money", "model", "offline", "connection"].includes(bad.key) ? button("study-connection", "settings", t("studyModelSettings")) : "");

    /* The plan with its team ------------------------------------------------------------------------------------------- */
    const head = (name, line, facts) => part("study-top", `<button type="button" class="st-back" data-action="study-home">${icon("arrow-left", "flip")}${escape(t("study"))}</button><div class="st-top"><div><h1 dir="auto">${name}</h1><p dir="auto">${line}</p></div>${facts}</div>`);
    const top = (facts) => head(Way.said(view.course.course.title), Way.said(view.course.course.goal), facts);
    function drawPlan() {
      const { course, who, offers, pace } = view.course, all = who.program + who.model + who.self;
      const deep = (course.depth || "usual") === "usual" ? [] : [[t("studyDepth"), t("studyDepth_" + course.depth)]];
      top(`<dl class="st-facts">${[[t("studySteps"), number(course.steps.length)], [t("studyLesson"), plural("studyMinutes", course.minutes)], [t("studyDaysWeek"), plural("studyDays", course.days)], ...deep]
        .map(([name, value]) => `<div><dt>${escape(name)}</dt><dd>${escape(value)}</dd></div>`).join("")}</dl>`);
      part("study-trouble", troubled());
      road(true);
      const parts = ["program", "model", "self"].filter((one) => who[one]);
      part("study-who", `<h2>${escape(t("studyWho"))}</h2>${bar(parts.map((one) => [one, who[one], t("studyWho_" + one)]), all)}` +
        listed("studyPromise", course.promise, "check") + listed("studyCannot", course.cannot, "info") + (pace ? paceLine(pace) : ""));
      team();
      books();
      part("study-actions", (view.open.wish ? `<form class="st-wish" id="study-wish-form"><input id="study-wish" data-study-text="wish" maxlength="300" placeholder="${escape(t("studyRedrawHint"))}" aria-label="${escape(t("studyRedraw"))}">` +
        `<button type="submit" class="btn">${escape(t("studyRedraw"))}</button></form>` : button("study-wish", "refresh", t("studyRedraw"))) + `<span class="st-grow">${spent()}</span>` +
        button("study-remove", "trash", t("promptDelete")) + button("study-accept", "", t("studyBegin"), "", " primary"));
      void offers;
    }
    const listed = (label, rows, ic) => (rows?.length ? `<div class="st-said"><h3>${escape(t(label))}</h3><ul>${rows.map((one) => `<li>${icon(ic)}<span dir="auto">${Way.said(one)}</span></li>`).join("")}</ul></div>` : "");
    const paceLine = (pace) => `<p class="st-pace${pace.fits ? "" : " tight"}">${icon(pace.fits ? "check" : "alert")}<span>${escape(filled(pace.fits ? "studyPaceFits" : "studyPaceTight", { lessons: pace.lessons, left: pace.left }))}</span></p>`;
    /* Shares told apart by their pattern and not by the shade alone: whole, hatched, empty. */
    const bar = (rows, all) => `<div class="st-bar" style="--parts:${rows.map(([, count]) => `minmax(76px, ${count}fr)`).join(" ")}">${rows.map(([kind]) => `<i class="${kind}" aria-hidden="true"></i>`).join("")}` +
      `${rows.map(([, count, name]) => `<span><b>${escape(number(count))}</b>${escape(name)}</span>`).join("")}</div>` + (all ? "" : "");
    function troubled() {
      const bad = trouble();
      return bad ? `<div class="st-trouble" role="alert">${icon("alert")}<p>${escape(why(bad))}</p>${button("study-start", "refresh", t("shownAgain"))}${helps(bad)}</div>` : "";
    }
    const spent = () => {
      const row = view.course.spent, all = (row.read || 0) + (row.written || 0);
      return all ? escape(filled("studySpent", { n: all })) + (row.cost ? ` · ${escape(money(row.cost))}` : "") : "";
    };

    /* The steps by weeks: in the plan with what each one is, in the course with how it holds. */
    function road(plan) {
      const { course, states } = view.course, weeks = new Map(), known = Object.values(view.course.weeks).includes(0) ? [[0, []]] : [];
      for (const [at, steps] of known) weeks.set(at, steps); // what a check has found to be known stands first
      for (const step of course.steps) weeks.set(view.course.weeks[step.id], [...(weeks.get(view.course.weeks[step.id]) || []), step]);
      const chip = (step) => {
        const now = states[step.id].state, name = plan ? "" : t(states[step.id].part ? "studyStepPart" : "studyState_" + now);
        return `<button type="button" id="study-step-${step.id}" class="st-step ${plan ? now === "likely" ? now : "" : now}${states[step.id].part ? " short" : ""}" data-action="study-step" data-step="${step.id}" aria-expanded="${view.step === step.id}"${name ? ` title="${escape(name)}"` : ""}>` +
          `${plan ? icon(KINDS[step.kind]) : STATES[now] ? icon(STATES[now]) : '<i aria-hidden="true"></i>'}<span dir="auto">${Way.said(step.title)}</span>${name ? `<span class="sr-only">, ${escape(name)}</span>` : ""}</button>`;
      };
      const more = (step) => {
        const now = states[step.id];
        return `<div class="st-step-more">${step.can ? `<p><b>${escape(t("studyStepCan"))}</b> <span dir="auto">${Way.said(step.can)}</span></p>` : ""}${step.about ? `<p class="st-muted" dir="auto">${Way.said(step.about)}</p>` : ""}` +
          (step.risk ? `<p class="st-risk">${icon("alert")}<span>${escape(t("studyRisk"))}</span></p>` : "") +
          (plan ? "" : `<p class="st-muted">${escape(Way.dots(t(now.part ? "studyStepPart" : "studyState_" + now.state), now.tries || now.checked ? filled("studyTried", now.tries ? { right: now.right, all: now.tries } : { right: now.checked[0], all: now.checked[1] }) : "", now.next && now.state !== "new" ? filled("studyComesBack", { when: inDays(daysTo(now.next)) }) : ""))}</p>`) +
          `<div class="st-row">${now.tries ? "" : button("study-known", now.state === "new" ? "check" : "refresh", t(now.state === "new" ? "studyKnown" : "studyUnknown"), `data-step="${step.id}" data-on="${now.state === "new" ? "1" : ""}"`)}` +
          (now.tries ? "" : button("study-step-out", "close", t("studyStepOut"), `data-step="${step.id}"`)) + `</div></div>`;
      };
      part("study-road", `<h2>${escape(t(plan ? "studyPlanWeeks" : "studyMap"))}</h2><ol class="st-road">${[...weeks].map(([at, steps]) => {
        const open = steps.find((step) => step.id === view.step);
        return `<li>${weekMark(at)}<div>${steps.map(chip).join("")}${open ? more(open) : ""}</div></li>`;
      }).join("")}</ol>${plan ? probe.offer("studyProbeOffer", "studyProbeOfferHelp", "studyProbeMe") : `<p class="st-muted st-note">${escape(t("studyStateHelp"))}${Object.values(states).some((row) => row.state === "likely" || row.checked) ? ` ${escape(t("studyLikelyHelp"))}` : ""}</p>`}`);
    }
    /* The number of a week; what was known before the course stands under a tick. */
    const weekMark = (at) => { const name = at ? filled("studyWeek", { n: at }) : t("studyKnownBefore"); return `<b title="${escape(name)}"><span class="sr-only">${escape(name)}</span><span aria-hidden="true">${at ? escape(number(at)) : icon("check")}</span></b>`; };

    /* Who prepares the lessons, each with a model of its own. */
    function team() {
      const names = [...new Set(state.models || [])].map((name) => [name, name]), others = (state.settings.external_agents || []).map((row) => [row.id, row.name || row.model]);
      const rows = view.course.team, row = (one) => {
        const chosen = one.chosen ? others.find(([id, name]) => name === one.model || id === one.asked)?.[0] || one.model : "";
        const offered = [["", t("watchMainModel")], ...(chosen && ![...names, ...others].some(([id]) => id === chosen) ? [[chosen, one.model]] : []), ...names, ...others];
        const told = one.trouble ? `<small class="st-bad">${escape(filled("studyTrouble_" + one.trouble, { detail: one.model }))}</small>`
          : `<small>${Way.dots(bdi(one.model), escape(t(one.own ? "localModel" : "cloudModel")), one.connection ? bdi(one.connection) : "")}</small>`;
        return `<div class="st-role"><span class="st-mark">${icon(ROLES[one.role])}</span><p><strong>${escape(t("studyRole_" + one.role))}</strong>${escape(t("studyRoleDoes_" + one.role))}</p>` +
          `<div class="st-model">${select("team." + one.role, offered, chosen, `${t("model")}: ${t("studyRole_" + one.role)}`)}${told}</div></div>`;
      };
      part("study-team", `<h2>${escape(t("studyTeam"))}<small>${escape(t("studyTeamHelp"))}</small></h2>${rows.map(row).join("")}`);
      void lost;
    }
    function books() {
      const docs = view.course.books;
      part("study-books", docs === null ? "" : `<h2>${escape(t("studyBooks"))}<small>${escape(t("studyBooksHelp"))}</small></h2>` +
        (docs.length ? `<ul class="st-docs">${docs.map((doc) => `<li>${icon(doc.kind === "url" ? "globe" : "book")}<span dir="auto">${Way.said(doc.name)}</span><small>${escape(doc.status === "ready" ? doc.pages ? filled("libraryPages", { n: doc.pages }) : t("libraryReady")
          : doc.status === "failed" ? t("libraryFailed") : percent(doc.progress || 0))}</small></li>`).join("")}</ul>` : "") + `<div class="st-row">${button("study-books", docs.length ? "books" : "plus", t(docs.length ? "watchOpen" : "add"))}</div>`);
    }

    /* The course: today, what holds, what does not ------------------------------------------------------------------------- */
    function drawCourse() {
      const { course, week: on, offers, thrown, progress, mistakes, states } = view.course, came = on.filter((day) => day.on).length;
      top(`<div class="st-weekbox"><b>${escape(filled("studyDaysOf", { n: came, all: course.days }))}</b>${week(on)}</div>`);
      part("study-today", today());
      const held = { holds: 0, likely: 0, going: 0, ahead: 0 };
      for (const row of Object.values(states)) held[["holds", "firm"].includes(row.state) ? "holds" : row.state === "new" ? "ahead" : row.state === "likely" ? "likely" : "going"] += 1;
      const parts = Object.entries(held).filter(([, count]) => count);
      part("study-numbers", `<h2>${escape(t("studyNumbers"))}</h2>${chart(progress)}${bar(parts.map(([key, count]) => [{ holds: "program", likely: "likely", going: "model", ahead: "self" }[key], count, t("studyHeld_" + key)]), true)}` +
        (view.course.pace ? paceLine(view.course.pace) : "") + probe.offer("studyProbeOfferNow", "studyProbeOfferNowHelp", "studyProbeWhere"));
      road(false);
      part("study-mistakes", mistakes.length ? `<h2>${escape(t("studyMistakes"))}</h2><div class="st-table"><table class="st-errors"><thead><tr><th scope="col">${escape(t("studyMistakeWhat"))}</th><th scope="col">${escape(t("studyMistakeWas"))}</th>` +
        `<th scope="col">${escape(t("studyMistakeNow"))}</th><th scope="col">${escape(t("studyMistakeNext"))}</th></tr></thead><tbody>${mistakes.slice(0, 8).map((row) => `<tr><td><strong dir="auto">${Way.said(row.title)}</strong>` +
          `<small>${Way.along(`<del>${bdi(typedOf(row.typed))}</del>`, bdi(row.answer))}</small></td><td>${escape(number(row.was))}</td><td>${escape(number(row.now))}</td>` +
          `<td${row.closed ? ' class="closed"' : ""}>${row.closed ? icon("check") : ""}${escape(row.closed ? t("studyMistakeClosed") : row.next ? inDays(daysTo(row.next)) : "")}</td></tr>`).join("")}</tbody></table></div>` : "");
      part("study-offers", offers.length ? `<h2>${escape(t("studyOffers"))}</h2><ul class="st-changes">${offers.map((row) => `<li><p><strong>${escape(filled("studyOffer_" + row.kind, { title: row.title }))}</strong>` +
        `<small>${escape(filled("studyOfferWhy_" + row.kind, { n: row.count, ...row.values }))}</small></p>` + (view.asking === "offer:" + row.id ? '<span class="spinner"></span>'
          : button("study-offer", "", t(row.kind === "model" ? "watchOpen" : "bountyHolds_yes"), `data-id="${escape(row.id)}" data-kind="${row.kind}" data-yes="1"`, " primary") + button("study-offer", "", t("bountyHolds_no"), `data-id="${escape(row.id)}"`)) + `</li>`).join("")}</ul>` : "");
      wishes();
      notes(view.course.notes);
      team();
      books();
      part("study-thrown", thrown.length ? `<details${view.open.thrown ? " open" : ""} data-study-open="thrown"><summary><h2>${escape(t("studyThrown"))}</h2><small>${escape(number(thrown.length))}</small></summary><p class="st-muted">${escape(t("studyThrownHelp"))}</p>` +
        `<ul class="st-out">${thrown.map((row) => `<li>${icon("close")}<p><span dir="auto">${Way.said(row.text)}</span><small>${escape(filled("studyOut_" + row.why, { detail: row.detail || "" }))}</small></p></li>`).join("")}</ul></details>` : "");
      part("study-own", `<h2>${escape(t("studyCourse"))}</h2><div class="st-choices">${select("course.minutes", minutes(course.minutes), course.minutes, t("studyLesson"))}${select("course.days", days(), course.days, t("studyDaysWeek"))}${select("course.depth", depths(), course.depth || "usual", t("studyDepth"))}` +
        `<label class="st-date"><span>${escape(t("studyUntil"))}</span><input type="date" data-study="course.until" id="study-course-until" value="${escape(course.until || "")}"></label></div>` +
        `<label class="st-check"><input type="checkbox" data-study="course.ahead" id="study-ahead"${course.ahead ? " checked" : ""}><span>${escape(t("studyAheadTitle"))}<small>${escape(t("studyAheadHelp"))}</small></span></label>` +
        `<p class="st-muted">${spent()}</p><div class="st-row">${button("study-file-save", "export", t("studyToFile"), `title="${escape(t("studyToFileHelp"))}"`)}${button("study-remove", "trash", t("promptDelete"))}</div>`);
    }
    const typedOf = (typed) => {
      try {
        const value = JSON.parse(typed);
        return Array.isArray(value) ? value.join(", ") : value && typeof value === "object" ? Object.entries(value).map((pair) => pair.join(" = ")).join("; ") : String(typed);
      } catch {
        return String(typed || "…");
      }
    };
    /* What the learner would like otherwise in a course under way: the one who drew the map says what would change, and it
       changes at their word. What is about every lesson is kept in mind from then on. */
    function wishes() {
      const { course, change } = view.course, kept = course.wishes || [];
      const rows = change ? [...change.add.map((row) => ["plus", filled("studyWishAdds", { title: row.title })]), ...change.out.map((title) => ["minus", filled("studyWishOuts", { title })]), ...(change.every ? [["check", filled("studyWishEvery", { text: change.every })]] : [])] : [];
      part("study-wishes", `<h2>${escape(t("studyWishes"))}<small>${escape(t("studyWishesHelp"))}</small></h2>` + (change
        ? `<div class="st-change"><blockquote dir="auto">${Way.said(change.wish)}</blockquote>${words(change.say)}<ul>${rows.map(([ic, text]) => `<li>${icon(ic)}<span dir="auto">${Way.said(text)}</span></li>`).join("")}</ul>` +
          `<div class="st-row">${rows.length ? button("study-wish-answer", "", t("profileApply"), 'data-yes="1" id="study-wish-yes"', " primary") : ""}${button("study-wish-answer", "", t(rows.length ? "studyWishNo" : "close"))}</div></div>`
        : view.asking === "wish" ? `<div class="st-change"><blockquote dir="auto">${Way.said(view.sent)}</blockquote><p class="st-work" role="status"><span class="spinner"></span>${escape(t("studyWishLooks"))}</p></div>`
          : asking("study-wishes-form", "study-wishes-text", "wishes", 600, t("studyWishesHint"), "arrow-up", t("splitSend"))) +
        (kept.length ? `<h3>${escape(t("studyWishKept"))}</h3><ul class="st-docs">${kept.map((one) => `<li><span dir="auto">${Way.said(one)}</span>${small("study-wish-out", "close", t("studyWishNo"), `data-wish="${escape(one)}"`)}</li>`).join("")}</ul>` : ""));
    }
    const small = (action, ic, label, more) => `<button type="button" class="icon-button" data-action="${action}" ${more} aria-label="${escape(label)}" title="${escape(label)}">${icon(ic)}</button>`;
    const asking = (form, id, path, most, hint, ic, label) => `<form id="${form}" class="st-talk-form"><textarea id="${id}" data-study-text="${path}" rows="2" maxlength="${most}" dir="auto" placeholder="${escape(hint)}" aria-label="${escape(hint)}"></textarea>` +
      `<button type="submit" class="icon-button" aria-label="${escape(label)}" title="${escape(label)}">${icon(ic)}</button></form>`;
    /* What the learner picked out of a lesson or wrote down: into the next lesson, or to be talked over with an agent. */
    function notes(rows) {
      const works = { "": ["plus", "studyNoteWork"], coming: ["check", "studyNoteComing"], was: ["refresh", "studyNoteWas"] };
      const row = (note) => view.noted === note.id ? `<li><form id="study-noted-form" data-note="${note.id}"><textarea id="study-noted" data-study-text="noted" rows="3" maxlength="1000" dir="auto" aria-label="${escape(t("studyNotes"))}"></textarea>` +
        `<div class="st-row"><button type="submit" class="btn primary">${escape(t("save"))}</button>${button("study-note-edit", "", t("cancel"))}</div></form></li>`
        : `<li>${words(note.text)}${note.title ? `<small dir="auto">${Way.said(note.title)}</small>` : ""}<div class="st-row">${button("study-note-work", works[note.work][0], t(works[note.work][1]), `data-note="${note.id}" data-on="${note.work === "coming" ? "" : 1}" aria-pressed="${note.work === "coming"}"`, " small")}` +
          `${button("study-note-talk", "chat", t("studyNoteTalk"), `data-note="${note.id}"`, " small")}<span class="st-grow"></span>${small("study-note-edit", "edit", t("promptEdit"), `data-note="${note.id}"`)}${small("study-note-remove", "trash", t("promptDelete"), `data-note="${note.id}"`)}</div></li>`;
      const most = view.lesson ? 3 : 5, shown = view.open.notes ? rows : rows.slice(0, most);
      part("study-notes", `<h2>${escape(t("studyNotes"))}<small>${escape(t("studyNotesHelp"))}</small></h2>${asking("study-note-form", "study-note", "note", 1000, t("studyNoteHint"), "plus", t("add"))}` +
        (rows.length ? `<ul class="st-notes">${shown.map(row).join("")}</ul>` : "") + (rows.length > shown.length ? plain("study-notes-all", filled("studyNotesMore", { n: rows.length - shown.length })) : ""));
    }
    /* What a lesson is about: its new step, or the one that is practised further. */
    const topics = (one) => {
      const about = new Set(one.stages.filter((row) => row.kind === "new" || row.kind === "practice").map((row) => row.step));
      return view.course.course.steps.filter((step) => about.has(step.id));
    };
    /* Another lesson than the one that is ready: about what the learner picks, with what they ask of it. */
    const another = (chosen) => !view.open.another ? "" : `<form class="st-another" id="study-another-form"><label><span>${escape(t("studyTopic"))}</span>` +
      `${select("lesson.topic", [["", t("studyTopicNext")], ...view.course.course.steps.map((step) => [step.id, Way.sheer(`${step.title} · ${t("studyState_" + view.course.states[step.id].state)}`)])], view.topic || chosen || "", t("studyTopic"))}</label>` +
      `<input id="study-lesson-wish" data-study-text="lesson" maxlength="300" dir="auto" placeholder="${escape(t("studyLessonWish"))}" aria-label="${escape(t("studyLessonWish"))}"><button type="submit" class="btn primary">${escape(t("studyMakeLesson"))}</button>${button("study-another", "", t("cancel"))}</form>`;
    /* The day's lesson, or the team that is making it. */
    function today() {
      const one = lesson(), at = job(), course = view.course.course, bad = trouble();
      if (at && !(at.kind === "depth" && one)) return making(at); // more tasks come into a lesson that can go on meanwhile
      if (waits()) return `<section class="st-card st-today"><div><h2>${escape(t("studyWaitsTurn"))}</h2></div>${button("study-stop", "", t("cancel"))}</section>`;
      if (bad && !one) return troubled();
      if (!one) return `<section class="st-card st-today"><div><h2>${escape(t("studyNoLesson"))}</h2><p>${escape(t("studyMakingHelp"))}</p></div><div class="st-row">${button("study-another", "list", t("studyTopicPick"), `aria-expanded="${!!view.open.another}"`)}${button("study-start", "", t("studyPrepare"), "", " primary")}</div>${another()}</section>`;
      const fresh = one.stages.filter((stage) => stage.kind === "new").length, steps = topics(one), tasks = (kind) => one.stages.filter((stage) => stage.kind === kind).flatMap((stage) => stage.tasks), takes = one.takes || one.minutes;
      const recalled = [...new Set(tasks("recall").map((task) => task.title))].join(", ");
      const rows = [tasks("recall").length && filled("studyRecallCount", { n: tasks("recall").length }) + (recalled ? ` (${recalled})` : ""), fresh > 1 ? filled("studyNewTopics", { n: fresh }) : fresh && t("studyNewTopic"), tasks("practice").length && filled("studyPracticeCount", { n: tasks("practice").length })].filter(Boolean);
      return (bad ? troubled() : "") + `<section class="st-card st-today now"><span class="st-mark">${courseIcon(course)}</span><div><p class="st-eyebrow">${Way.dots(escape(t(one.state === "going" ? "studyLessonOpen" : "studyToday")), escape(plural("studyMinutes", takes)))}</p>` +
        `<h2 dir="auto">${steps.length ? Way.dots(...steps.map((step) => Way.said(step.title))) : escape(t("studyLessonRepeat"))}</h2>${steps.map((step) => step.can ? `<p>${escape(t("studyStepCan"))} <span dir="auto">${Way.said(step.can)}</span></p>` : "").join("")}<p class="st-parts">${rows.map((row) => `<span dir="auto">${Way.said(row)}</span>`).join("<i>·</i>")}</p></div>` +
        `<div class="st-row">${one.state === "ready" && takes > SHORT + 2 ? button("study-short", "clock", t("studyShort")) : ""}${one.state === "ready" ? button("study-another", "refresh", t("studyAnew"), `aria-expanded="${!!view.open.another}"`) : ""}` +
        button("study-start", "", t(one.state === "going" ? "watchResume" : "studyStart"), "", " primary") + `</div>${one.state === "ready" ? another(steps[0]?.id) : ""}</section>`;
    }
    function making(at) {
      const now = { teach: 0, compose: 1, check: 2 }[at.role] ?? -1, course = view.course.course;
      const box = (index, role, text, foot) => `<article class="${index === now ? "now" : index < now ? "done" : "wait"}"><header><span class="st-mark">${icon(role === "lesson" ? "cap" : ROLES[role])}</span><strong>${escape(role === "lesson" ? filled("studyLessonFor", { time: plural("studyMinutes", course.minutes) }) : t("studyRole_" + role))}</strong></header>` +
        `<p dir="auto">${Way.said(text)}</p><small>${foot}</small></article>`;
      const passed = `<span class="st-line"><u style="inline-size:${at.need ? Math.round(100 * at.done / at.need) : 0}%"></u></span>${escape(filled("studyPassed", { n: at.done, all: at.need }))}`;
      const word = (index) => (index < now ? `${icon("check")}${escape(t("done"))}` : index === now ? `<span class="spinner"></span>` : `${icon("clock")}${escape(t("studyWaits"))}`);
      return `<section class="st-team-work"><header class="st-work-head"><div><h2>${escape(t("studyPreparing"))}</h2><p>${escape(now < 0 ? t("studyWaitsTurn") : [t("studyPreparingHelp"), at.own ? t("studyMakingHelp") : ""].join(" ").trim())}</p></div><p class="st-work"><span id="study-elapsed"></span></p>${button("study-stop", "", t("cancel"))}</header>` +
        `<div class="st-scheme">${box(0, "teach", filled("studyDoing_teach", { title: at.step }), word(0))}${box(1, "compose", t("studyDoing_compose"), at.made ? escape(filled("studyMade", { n: at.made })) : word(1))}` +
        `${box(2, "check", t("studyDoing_check"), at.need ? passed : word(2))}${box(3, "lesson", t("studyDoing_lesson"), at.thrown ? escape(filled("studyThrownCount", { n: at.thrown })) : word(3))}</div></section>`;
    }
    /* Week by week, what was right at the first try and without help. One line says one thing: no legend. */
    function chart(rows) {
      const part_ = (row) => (row.tries ? row.right / row.tries : 0), last = rows[rows.length - 1];
      if (!last) return `<p class="st-muted">${escape(t("studyNoNumbers"))}</p>`;
      const first = rows[0], wide = 340, high = 96, x = (at) => 14 + (wide - 58) * (Way.rtl() ? 1 - at / (rows.length - 1) : at / (rows.length - 1)) + (Way.rtl() ? 30 : 0), y = (row) => 12 + (high - 24) * (1 - part_(row));
      const dot = (row, at) => `<circle cx="${x(at).toFixed(1)}" cy="${y(row).toFixed(1)}" r="4.5"><title>${escape(`${new Date(row.from + "T12:00").toLocaleDateString(language(), { day: "numeric", month: "long" })}: ${percent(part_(row))}, ${filled("studyTried", { right: row.right, all: row.tries })}`)}</title></circle>`;
      return `<div class="st-stat"><div><strong>${escape(percent(part_(last)))}</strong><p>${escape(t("studyFirstTry"))}${rows.length > 1 ? ` ${escape(filled("studyFirstWeek", { part: percent(part_(first)) }))}` : ""}</p></div>` +
        (rows.length > 1 ? `<svg viewBox="0 0 ${wide} ${high}" role="img" aria-label="${escape(`${t("studyFirstTry")}: ${rows.map((row) => percent(part_(row))).join(", ")}`)}"><line x1="8" y1="${high - 4}" x2="${wide - 8}" y2="${high - 4}"/>` +
          `<polyline points="${rows.map((row, at) => `${x(at).toFixed(1)},${y(row).toFixed(1)}`).join(" ")}"/>${rows.map(dot).join("")}</svg>` : "") + `</div>`;
    }

    /* A lesson ------------------------------------------------------------------------------------------------------------------ */
    const stages = () => lesson()?.stages.filter((stage) => stage.kind !== "result") || [];
    function place() {
      const rows = stages(), at = view.at || lesson().at || { stage: 0, task: 0 }, stage = Math.min(at.stage, rows.length - 1);
      return { stage, task: Math.min(at.task, Math.max(0, (rows[stage]?.tasks?.length || 1) - 1)) };
    }
    const taskHere = () => {
      if (probe.task()) return probe.task();
      const at = place();
      return stages()[at.stage]?.tasks?.[at.task];
    };
    const isLast = () => {
      const at = place(), rows = stages();
      return at.stage === rows.length - 1 && at.task >= (rows[at.stage].tasks?.length || 1) - 1;
    };
    function drawLesson() {
      const at = place(), rows = stages(), stage = rows[at.stage], task = taskHere();
      part("study-name", `<strong dir="auto">${Way.said((stage.kind !== "recall" && stage.title) || topics(lesson()).map((step) => step.title).join(", ") || t("studyLessonRepeat"))}</strong><span dir="auto">${Way.said(view.course.course.title)}</span>`);
      part("study-stages", rows.map((one, index) => {
        const all = one.tasks?.length || 0, done = one.tasks?.filter((row) => row.done.open).length || 0, whole = all ? done === all : index < at.stage;
        return `<button type="button" id="study-stage-${index}" data-action="study-stage" data-stage="${index}" class="${index === at.stage ? "now" : whole ? "done" : ""}"${index === at.stage ? ' aria-current="step"' : ""} style="flex-grow:${Math.max(2, all)};--part:${all ? Math.max(3, Math.round((100 * done) / all)) : 100}%">` +
          `<span>${whole && index !== at.stage ? icon("check") : ""}${escape(t("studyStage_" + one.kind))}${all ? ` <small>${escape(filled("studyOf", { n: index === at.stage ? at.task + 1 : done, all }))}</small>` : ""}</span></button>`;
      }).join("") + button("study-pause", "pause", t("watchPause")));
      if (stage.kind === "new") {
        newThing(stage);
        for (const id of ["study-again", "study-idea"]) part(id, "");
      } else if (task) {
        view.since[task.id] ||= Date.now();
        taskCard(task, stage);
        again(task);
        const idea = rows.find((one) => one.kind === "new" && one.step === task.step)?.idea;
        part("study-idea", idea ? `<details${view.open.idea ? " open" : ""} data-study-open="idea"><summary><h2>${escape(t("studyRemind"))}</h2></summary>${words(idea.idea)}</details>` : "");
      } else part("study-task", `<p>${escape(t("studyNoTasksLeft"))}</p><div class="st-row">${nextButton()}</div>`);
      teacher(task);
      notes(view.course.notes);
    }
    const nextButton = () => button("study-next", "", t(isLast() ? "studyFinish" : "setupNext"), 'id="study-next"', " primary");
    /* One worked case: the example, or the one beside it that comes out differently. */
    const worked = (label, one) => (one?.text ? `<div class="st-example"><h2>${escape(t(label))}</h2>${words(one.text)}<ol>${one.steps.map((step) => `<li dir="auto"><span>${Way.said(step)}</span></li>`).join("")}</ol></div>` : "");
    /* How deep this step is gone into, for this step alone; and how many tasks that makes. */
    function deep(stage) {
      const [asked, step, wanted] = view.asking.split(":"), busy = asked === "depth" && step === stage.step, now = busy ? wanted : stage.depth || "usual";
      const mine = stages().flatMap((row) => (row.kind === "practice" ? row.tasks : [])).filter((task) => task.step === stage.step), own = mine.filter((task) => TOLD.includes(task.kind)).length;
      const said = [filled("studyDepthTasks", { tasks: plural("studyTasks", mine.length) }), own && filled("studyDepthOwn", { n: number(own) }), job()?.kind === "depth" && [stage.title, ""].includes(job().step) && t("studyDepthMore")].filter(Boolean);
      return { busy, choice: `<div class="st-depth"><span id="study-depth-name">${escape(t("studyDepthTopic"))}</span><div class="st-three" role="group" aria-labelledby="study-depth-name">${DEPTHS.map((one) =>
        `<button type="button" id="study-depth-${one}" data-action="study-depth" data-depth="${one}" data-step="${escape(stage.step)}" aria-pressed="${one === now}" title="${escape(t("studyDepthHelp_" + one))}"${view.asking ? " disabled" : ""}>${escape(t("studyDepth_" + one))}</button>`).join("")}</div></div>`,
        line: `<p class="st-takes" role="status">${busy ? `<span class="spinner"></span> ${escape(t("studyDepthWrites"))}` : Way.dots(...said.map(escape))}</p>` };
    }
    /* The new thing: first a guess, then the thing itself. */
    function newThing(stage) {
      const idea = stage.idea || {}, seen = !idea.before || view.open["seen:" + stage.step], { busy, choice, line } = deep(stage);
      part("study-task", `<header class="st-new-head"><p class="st-eyebrow">${escape(t("studyStage_new"))}</p>${choice}</header><h1 dir="auto">${Way.said(stage.title)}</h1>${line}` +
        (idea.before ? `<div class="st-before"><h2>${escape(t("studyGuess"))}</h2><p dir="auto">${Way.said(idea.before)}</p>${seen ? "" : button("study-seen", "", t("studyShowIdea"), `data-step="${escape(stage.step)}" id="study-seen"`, " primary")}</div>` : "") +
        (seen ? `<div class="st-idea"${busy ? " aria-busy=\"true\"" : ""}>${words(idea.idea)}</div>` + worked("studyExample", idea.example) + worked("studyCompare", idea.second) +
          (idea.trap ? `<div class="st-trap">${icon("alert")}<div><h2>${escape(t("studyTrap"))}</h2><p dir="auto">${Way.said(idea.trap)}</p></div></div>` : "") +
          (idea.source ? `<blockquote class="st-source"><p dir="auto">${Way.said(idea.source.quote)}</p><cite>${escape(filled("studyFromBook", { place: from(idea.source) }))}</cite></blockquote>` : "") + `<div class="st-row">${nextButton()}</div>` : ""));
    }
    const from = (source) => Way.dots(source.name, source.page ? filled("libraryPage", { n: source.page }) : "");

    /* A piece that was taken leaves its place empty, and the answer has the room for all of them from the start: nothing moves
       from under the hand that picks them. In a list each that is not in it yet stands there unseen. */
    const kept = (action, chosen, one) => (action === "study-order" && chosen.includes(one) ? " taken" : "");
    /* A phrase takes a row more or less by the order of its pieces: it has the room for the most it can take. */
    function room() {
      const pool = $("#study-task .st-tiles"), tray = pool?.previousElementSibling;
      if (!pool) return;
      const all = [...pool.children], wide = all.map((one) => one.offsetWidth + 8), sum = wide.reduce((one, other) => one + other), full = tray.clientWidth + 8;
      const rows = tray.matches(".code") ? all.length : sum <= full ? 1 : Math.ceil(sum / Math.max(full - Math.max(...wide), 1));
      tray.style.minHeight = Math.min(rows, all.length) * (Math.max(...all.map((one) => one.offsetHeight)) + 8) + 12 + "px";
    }
    /* What is asked, and the way it is answered. off: once it is, or while it is being looked at. */
    function asked(task, off) {
      const done = task.done, heard = view.heard[task.id] || {}, open = !!done.open, typed = view.typed[task.id];
      const way = {
        choose: () => `<div class="st-options" role="group" aria-label="${escape(t("studyKind_choose"))}">${task.options.map((one, at) => `<button type="button" id="study-option-${at}" class="st-option${open && one === task.answer ? " right" : !open && heard.verdict === "wrong" && one === done.typed ? " wrong" : ""}" ` +
          `data-action="study-option" data-value="${escape(one)}" aria-pressed="${one === (typed ?? (open ? done.typed : ""))}"${off}><b aria-hidden="true">${escape(number(at + 1))}</b>${piece(one)}</button>`).join("")}</div>`,
        pick: () => {
          const chosen = Array.isArray(typed) ? typed : Array.isArray(done.typed) ? done.typed : [];
          return `<div class="st-options" role="group" aria-label="${escape(filled("studyKind_pick", { n: task.pick }))}">${task.options.map((one, at) => { const mine = chosen.includes(one), right = task.right?.includes(one);
            return `<button type="button" id="study-option-${at}" class="st-option many${right ? " right" : open && mine ? " wrong" : ""}" data-action="study-pick" data-value="${escape(one)}" aria-pressed="${mine}"${off}><b aria-hidden="true">${mine || right ? icon("check") : ""}</b>${piece(one)}</button>`; }).join("")}</div>`;
        },
        gaps: () => "",
        build: () => {
          const chosen = Array.isArray(typed) ? typed : open && Array.isArray(done.typed) ? done.typed : [];
          const tiles = (rows, action) => rows.map((one) => `<button type="button" class="st-tile${kept(action, chosen, one)}" data-action="${action}" data-value="${escape(one)}"${off}>${piece(one)}</button>`);
          return `<div class="st-tray${task.lines ? " code" : ""}" role="group" aria-label="${escape(t("studyYourOrder"))}">${withHole(task, tiles(chosen, "study-unorder"), '<span class="st-tile st-hole" aria-hidden="true"></span>')}</div>` + (open ? "" : `<div class="st-tiles${task.lines ? " code" : ""}">${tiles(task.options, "study-order").join("")}</div>`);
        },
        write: () => `<textarea id="study-answer" class="st-write${task.code ? " code" : ""}" data-study-text="${task.id}" rows="8" maxlength="4000" ${task.code ? 'dir="ltr" spellcheck="false"' : 'dir="auto"'} aria-label="${escape(t("studyAnswer"))}" placeholder="${escape(t("studyAnswer"))}"${off}></textarea>`,
        order: () => {
          const chosen = Array.isArray(typed) ? typed : open && Array.isArray(done.typed) ? done.typed : [], left = task.options.filter((one) => !chosen.includes(one));
          const row = (one) => (task.lines ? `<code dir="ltr">${escape(one)}</code>` : `<span dir="auto">${Way.said(one)}</span>`);
          const places = open ? [] : left.map((one) => `<li class="st-hole" aria-hidden="true"><i>${row(one)}${icon("close")}</i></li>`);
          return `<ol class="st-order" aria-label="${escape(t("studyYourOrder"))}">${withHole(task, chosen.map((one) => `<li><button type="button" class="st-option" data-action="study-unorder" data-value="${escape(one)}" title="${escape(t("studyPutBack"))}"${off}>${row(one)}${open ? "" : icon("close")}</button></li>`), places[0])}` +
            `${places.slice(view.holes[task.id] ? 1 : 0).join("")}</ol>` + (open ? "" : `<div class="st-pool${task.lines ? " code" : ""}">${task.options.map((one) => `<button type="button" class="st-option${kept("study-order", chosen, one)}" data-action="study-order" data-value="${escape(one)}"${off}>${row(one)}</button>`).join("")}</div>`);
        },
        match: () => task.pairs ? pairsTold(task) : `<div class="st-pairs${uneven(task)}">${task.left.map((one, at) => `<div><span dir="auto">${Way.said(one)}</span>${icon("arrow-right", "flip")}<select data-study-pair="${escape(one)}" id="study-pair-${at}" aria-label="${escape(one)}"${off}><option value="">…</option><option value="${DUNNO}"${typed?.[one] === DUNNO ? " selected" : ""}>${escape(t("studyDontKnow"))}</option>` +
          `${task.options.map((right) => `<option value="${escape(right)}"${(typed || (open && done.typed) || {})[one] === right ? " selected" : ""}>${escape(Way.sheer(right))}</option>`).join("")}</select></div>`).join("")}</div>`,
        explain: () => `<textarea id="study-answer" data-study-text="${task.id}" rows="4" maxlength="4000" dir="auto" aria-label="${escape(t("studyAnswer"))}" placeholder="${escape(t("studyAnswer"))}"${off}></textarea>`,
        do: () => "",
      }[task.kind] || (() => `<input id="study-answer"${task.code ? ' class="code"' : ""} data-study-text="${task.id}" maxlength="400" dir="${task.code ? "ltr" : "auto"}" autocomplete="off" autocapitalize="off" spellcheck="false" aria-label="${escape(t("studyAnswer"))}" placeholder="${escape(t(task.kind === "number" ? "studyAnswer_" + task.asks : "studyAnswer"))}"${off}>`);
      return `<div class="st-text${task.text.length > 240 || task.text.split("\n").length > 6 ? " long" : ""}">${task.gaps ? gapText(task, off) : words(task.text)}</div>` +
        (task.source ? `<p class="st-muted">${escape(filled("studyFromBook", { place: from(task.source) }))}</p>` : "") + way();
    }
    /* One task: its way of answering, what the answer was worth, the help there is. */
    function taskCard(task, stage) {
      const done = task.done, heard = view.heard[task.id] || {}, open = !!done.open, checking = view.asking === "try:" + task.id;
      const off = open || checking ? " disabled" : "";
      const send = open ? "" : checking ? `<p class="st-work" role="status"><span class="spinner"></span>${escape(t("studyTeacherLooks"))}</p>`
        : task.kind === "do" ? `<div class="st-row">${button("study-did", "check", t("studyDid"), 'data-value="yes"', " primary")}${button("study-did", "", t("studyDidNot"), 'data-value="no"')}</div>`
          : `<div class="st-row st-send">${button("study-answer", "", t("studySure"), 'data-sure="1" id="study-sure"', " primary")}${button("study-answer", "", t("studyUnsure"), "")}${button("study-solution", "", t("studyDontKnow"), 'id="study-dunno"')}<small>${escape(t("studySureHelp"))}</small></div>`;
      part("study-task", `<header class="st-task-head"><span class="st-eyebrow">${escape(filled("studyKind_" + task.kind, { n: task.pick }))}</span>${stage.kind === "recall" || task.step !== stage.step ? `<small dir="auto">${Way.said(task.title)}</small>` : ""}</header>${asked(task, off)}` + send + said(task, heard) + (open ? opened(task) : ladder(task)) +
        `<footer class="st-task-foot">${open ? nextButton() : ""}<span class="st-grow"></span>${plain("study-bad", t("studyBad"), `data-id="${task.id}"`)}</footer>`);
      room();
    }
    /* What was taken out from the middle leaves its place free, and another piece put in next goes there: to change one word
       of a phrase nobody takes all of it apart. The very same piece was taken out to stand elsewhere: it goes to the end. */
    function takeOut(task, value) {
      const rows = view.typed[task.id], at = rows.indexOf(value), hole = view.holes[task.id];
      const near = hole && (at === hole.at || at === hole.at - 1);
      view.typed[task.id] = rows.filter((one) => one !== value);
      const free = near ? { at: Math.min(at, hole.at), size: hole.size + 1 } : { at, size: 1, was: value };
      view.holes[task.id] = free.at < rows.length - 1 ? free : null;
    }
    function putIn(task, value) {
      const rows = [...(view.typed[task.id] || [])], free = view.holes[task.id], hole = free?.was === value ? null : free;
      rows.splice(hole ? hole.at : rows.length, 0, value);
      view.typed[task.id] = rows;
      view.holes[task.id] = hole?.size > 1 ? { at: hole.at + 1, size: hole.size - 1 } : null;
    }
    /* The keyboard goes on from the piece it has just taken or put back: to the next one left, and once all are taken to the answer. */
    function onward(value) {
      const all = [...root.querySelectorAll(":is(.st-pool, .st-tiles) > button")], at = all.findIndex((one) => one.dataset.value === value), free = (one) => !one.matches(".taken");
      (all.slice(at).find(free) || all.slice(0, at).findLast(free) || $("#study-sure"))?.focus({ preventScroll: true });
    }
    /* The pieces that were chosen, with the free place among them. */
    const withHole = (task, pieces, free) => { const hole = view.holes[task.id]; if (!hole || task.done.open) return pieces.join(""); return [...pieces.slice(0, hole.at), free, ...pieces.slice(hole.at)].join(""); };
    /* A text with gaps: each is filled where it stands, and says after a try whether it is right. */
    const gapsOf = (task) => view.typed[task?.id] || (Array.isArray(task?.done.typed) ? task.done.typed : []);
    function gapText(task, off) {
      const { done } = task, mine = gapsOf(task);
      let at = -1;
      const gap = () => {
        at += 1;
        const right = done.marks?.[at];
        return done.open ? `<span class="st-gap-told ${right ? "right" : "missed"}"><b dir="auto">${Way.said(task.right[at])}</b>${!right && mine[at] ? `<del dir="auto">${Way.said(mine[at])}</del>` : ""}</span>`
          : `<input class="st-gap${done.marks ? right ? " right" : " wrong" : ""}" id="study-gap-${at}" data-study-gap="${at}" maxlength="80" dir="auto" autocomplete="off" autocapitalize="off" spellcheck="false" aria-label="${escape(filled("studyGapN", { n: at + 1 }))}"${off}>`;
      };
      return task.text.split(/\n{2,}/).map((part) => `<p ${coded(part.replaceAll("___", "x")) ? 'class="code" dir="ltr"' : 'dir="auto"'}>${part.split("___").map((piece) => Way.said(piece).replace(/\n/g, "<br>")).reduce((all, piece) => all + gap() + piece)}</p>`).join("");
    }
    /* The pairs once they are open: what was known, what was mixed up with what, and the rest. */
    /* Whole sentences on the left and a word or two on the right: the room goes where the words are. */
    const longest = (rows) => Math.max(...rows.map((row) => row.length));
    const uneven = (task) => longest(task.left) > 34 && longest(task.options) < 26 ? " uneven" : "";
    const known = (task) => task.left.filter((one) => task.done.typed?.[one] === task.pairs[one]).length;
    const pairsTold = (task) => `<div class="st-pairs${uneven(task)}">${task.left.map((one) => {
      const mine = task.done.typed?.[one], right = task.pairs[one], good = mine === right;
      return `<div class="${good ? "right" : "missed"}"><span dir="auto">${Way.said(one)}</span>${good ? icon("check") : icon("arrow-right", "flip")}<span class="st-pair-told">${good ? `<span class="sr-only">${escape(t("studyRight"))}: </span>` : ""}` +
        `<b dir="auto">${Way.said(right)}</b>${!good && mine && mine !== DUNNO ? `<del dir="auto">${Way.said(mine)}</del>` : ""}</span></div>`;
    }).join("")}</div>`;
    /* What the last answer was worth, in a word and in the teacher's words. */
    function said(task, heard) {
      const done = task.done, looks = view.asking === "say:" + task.id;
      // In one's own words an answer may be right in another way than the key: it is not called wrong before somebody has looked.
      if (looks && FREE.includes(task.kind)) return `<div class="st-verdict" role="status"><span class="spinner"></span><div><strong>${escape(t("studyTeacherLooks"))}</strong></div></div>`;
      const verdict = done.open ? { right: "studyRight", said: "studySaid", opened: "studyOpened", wrong: task.kind === "do" ? "studySaid" : "studyOpened" }[done.verdict]
        : heard.verdict === "almost" ? TOLD.includes(task.kind) ? "studyAlmostSaid" : task.asks ? "studyAlmostNumber" : "studyAlmost" : heard.verdict === "unread" ? task.asks ? "studyUnread_" + task.asks : task.pick ? "studyUnread_pick" : "studyUnread" : done.verdict === "wrong" ? "studyWrong" : "";
      if (!verdict) return '<div role="status"></div>';
      const good = done.open && ["right", "said"].includes(done.verdict), text = done.open && !TOLD.includes(task.kind) ? "" : heard.verdict === "almost" ? heard.say : done.say;
      return `<div class="st-verdict ${good ? "right" : done.open ? "" : heard.verdict === "almost" || heard.verdict === "unread" ? "almost" : "wrong"}" role="status">${icon(good ? "check-circle" : done.open ? "info" : "alert")}<div><strong>${escape(filled(verdict, { n: task.pick }))}</strong>` +
        (done.open && task.pairs && done.verdict === "opened" && done.typed ? `<p>${escape(filled("studyKnownOf", { n: known(task), all: task.left.length }))}</p>` : "") +
        (text ? words(text) : looks ? `<p class="st-work"><span class="spinner"></span>${escape(t("studyTeacherLooks"))}</p>` : "") + further(task, looks) + (done.pardoned ? `<p>${escape(t("studyPardoned"))}</p>` : "") + (!done.open && heard.verdict === "wrong" && heard.sure ? `<p class="st-muted">${escape(t("studySureWrong"))}</p>` : "") + `</div></div>`;
    }
    /* Shortly said is not always understood: the same mistake in more words, still without the answer. */
    function further(task, looks) {
      const done = task.done;
      if (done.open || done.verdict !== "wrong" || looks) return "";
      if (done.more) return `<div class="st-more">${words(done.more)}${done.more.includes("___") ? `<small>${escape(t("studyTeacherVeiled"))}</small>` : ""}</div>`;
      return view.asking === "more:" + task.id ? `<p class="st-work"><span class="spinner"></span>${escape(t("studyTeacherLooks"))}</p>` : `<div>${plain("study-more", t("consoleMoreTitle"), 'id="study-more"')}</div>`;
    }
    function opened(task) {
      const done = task.done, told = task.answer && !task.pairs && !task.gaps && !(done.verdict === "right" && ["choose", "pick", "order", "build", "match"].includes(task.kind));
      if (task.kind === "write") return `<div class="st-answer"><small>${escape(t("studySample"))}</small>${task.code ? `<pre class="st-sample" dir="ltr">${escape(task.answer)}</pre>` : `<div class="st-sample">${words(task.answer)}</div>`}</div>`;
      return (told && task.code && task.answer.includes("\n") ? `<div class="st-answer"><small>${escape(t("studyAnswerIs"))}</small><pre class="st-sample" dir="ltr">${escape(task.answer)}</pre></div>`
        : told ? `<p class="st-answer"><small>${escape(t(task.kind === "explain" ? "studyPoints" : "studyAnswerIs"))}</small> <strong${task.code ? ' class="code" dir="ltr"' : ' dir="auto"'}>${task.code ? escape(task.answer) : Way.said(task.answer)}</strong></p>` : "") +
        (task.steps?.length ? `<details class="st-solution"${done.verdict === "right" && !view.open["steps:" + task.id] ? "" : " open"} data-study-open="steps:${task.id}"><summary>${escape(t("studySolution"))}</summary><ol>${task.steps.map((one) => `<li dir="auto"><span>${Way.said(one)}</span></li>`).join("")}</ol></details>` : "") +
        (task.source_quote ? `<blockquote class="st-source"><p dir="auto">${Way.said(task.source_quote)}</p></blockquote>` : "");
    }
    /* Help goes by steps: a hint, the next one, and in the end the whole solution. */
    function ladder(task) {
      const given = task.done.shown_hints || [], more = task.hints > given.length, row = (at, name, inner, action) => `<li class="${action ? "" : "open"}"><b aria-hidden="true">${escape(number(at))}</b><div><strong>${escape(name)}</strong>${inner}</div>${action || ""}</li>`;
      return `<ol class="st-help">${given.map((one, at) => row(at + 1, t("studyHint"), `<p dir="auto">${Way.said(one)}</p>`)).join("")}${more ? row(given.length + 1, t("studyHint"), "", button("study-hint", "", t("watchOpen"), 'id="study-hint"')) : ""}` +
        row(given.length + (more ? 2 : 1), t("studySolution"), `<small>${escape(t("studySolutionHelp"))}</small>`, button("study-solution", "", t("watchOpen"), 'id="study-solution"')) + `</ol>`;
    }
    function again(task) {
      const next = task.done.open && task.done.next;
      part("study-again", next?.length ? `<h2>${escape(t("studyBack"))}</h2><ol class="st-back-again">${next.map((one, at) => `<li${at ? "" : ' class="on"'}>${escape(inDays(one))}</li>`).join("")}</ol><p class="st-muted">${escape(t("studyBackHelp"))}</p>` : "");
    }
    function teacher(task) {
      const talk = lesson().talk || [], waiting = view.asking === "talk", cut = talk.findLastIndex((row) => row.veiled);
      if (part("study-teacher", `<h2>${icon("chat")}${escape(t("studyAskTeacher"))}</h2><div class="st-said-lines" id="study-lines" tabindex="0" role="log" aria-label="${escape(t("studyAskTeacher"))}">${talk.map((row, at) => `<div class="${row.role === "user" ? "mine" : ""}">${words(row.content)}${at === cut ? `<small>${escape(t("studyTeacherVeiled"))}</small>` : ""}</div>`).join("")}` +
        (waiting ? `<div class="mine">${words(view.sent)}</div><p class="st-work"><span class="spinner"></span></p>` : "") + `</div><form id="study-talk-form" class="st-talk-form"><textarea id="study-talk" data-study-text="talk" rows="2" maxlength="2000" dir="auto" placeholder="${escape(t("studyTalkHint"))}" aria-label="${escape(t("studyAskTeacher"))}"></textarea>` +
        `<button type="submit" class="icon-button" aria-label="${escape(t("splitSend"))}" title="${escape(t("splitSend"))}"${waiting ? " disabled" : ""}>${icon("arrow-up")}</button></form>`)) {
        const lines = $("#study-lines");
        lines.hidden = !lines.childElementCount;
        lines.scrollTop = lines.scrollHeight;
      }
      void task;
    }
    function drawResult() {
      const row = view.result, rows = [["studyResultRight", row.right], ["studyResultHelped", row.helped], ["studyResultWrong", row.wrong], ["studyResultTomorrow", row.tomorrow], ["studyResultLater", row.later]];
      part("study-result", `<span class="st-mark">${icon("cap")}</span><h1>${escape(t("studyResult"))}</h1><p>${Way.dots(row.step ? bdi(row.step) : "", escape(plural("studyMinutes", row.minutes)))}</p>` +
        `<dl>${rows.map(([key, value]) => `<div><dd>${escape(number(value))}</dd><dt>${escape(t(key))}</dt></div>`).join("")}</dl><div class="st-row">${button("study-result-close", "", t("studyToCourse"), 'id="study-result-close"', " primary")}</div>`);
    }

    /* What the learner does ------------------------------------------------------------------------------------------------------- */
    async function open(id = "") {
      Object.assign(view, { id, course: view.course?.course.id === id ? view.course : null, lesson: false, at: null, result: null, step: "", topic: "", noted: "", open: {}, asking: "" });
      Object.assign(view.words, { wish: "", wishes: "", lesson: "", note: "" });
      await call(id ? "open" : "state");
      if (id && !view.course && !job() && !waits() && !trouble()) await open(); // it is not there any more
    }
    async function begin() {
      const { text, ...given } = view.goal, told = await call("begin", { ...given, goal: text, id: view.book?.id || (view.course ? "" : view.id) || "" });
      if (!told?.draft) return;
      Object.assign(view, { id: told.draft, course: null, book: null });
      draw();
    }
    async function answer(sure) {
      const task = taskHere();
      if (!task || task.done.open || view.asking) return;
      const typed = view.typed[task.id], empty = task.kind === "order" ? (typed || []).length < task.options.length : task.gaps ? Array.from({ length: task.gaps }, (_one, at) => String(gapsOf(task)[at] || "").trim()).some((one) => !one) : task.kind === "build" ? !typed?.length : task.pick ? (typed || (Array.isArray(task.done.typed) ? task.done.typed : [])).length !== task.pick : task.kind === "match" ? task.left.some((one) => !typed?.[one]) : !String(typed ?? "").trim();
      if (empty) {
        view.heard[task.id] = { verdict: "unread" };
        draw();
        $(ANSWERS)?.focus();
        return;
      }
      await (probe.task() ? probe.send : send)(task, task.gaps ? [...gapsOf(task)] : typed, sure);
    }
    async function send(task, typed, sure) {
      const told = await call("try", { task: task.id, typed, sure, seconds: Math.round((Date.now() - (view.since[task.id] || Date.now())) / 1000) }, TOLD.includes(task.kind) ? "try:" + task.id : "");
      if (!told) return;
      view.heard[task.id] = { ...told.heard, sure };
      draw();
      const now = taskHere();
      if (now?.id === task.id && now.done.open) lead("study-task", $("#study-next"));
      else if (now?.id === task.id && lead("study-task", $(ANSWERS))) $(ANSWERS)?.select?.();
      if (told.heard?.ask) await call("say", { task: task.id }, "say:" + task.id);
    }
    async function go(stage, task = 0) {
      view.at = { stage, task };
      view.open = { idea: view.open.idea, ...Object.fromEntries(Object.entries(view.open).filter(([key]) => key.startsWith("seen:"))) };
      draw();
      root.scrollTop = 0;
      ($(ANSWERS) || $("#study-seen") || $("#study-next"))?.focus({ preventScroll: true });
      await call("at", { at: view.at });
    }
    async function next() {
      const at = place(), rows = stages();
      if (at.task + 1 < (rows[at.stage].tasks?.length || 0)) return go(at.stage, at.task + 1);
      if (at.stage + 1 < rows.length) return go(at.stage + 1);
      const told = await call("finish");
      if (!told) return undefined;
      Object.assign(view, { lesson: false, at: null, result: told.result || null, typed: {}, holes: {}, heard: {}, since: {} });
      view.words.talk = "";
      draw();
      $("#study-result-close")?.focus({ preventScroll: true });
      return undefined;
    }
    async function handle(action, data) {
      if (!action.startsWith("study-")) return false;
      if (action.startsWith("study-probe")) return probe.handle(action, data);
      const task = taskHereOr(), course = view.course?.course;
      switch (action) {
        case "study-home": await open(); break;
        case "study-open": await open(data.id); break;
        case "study-idea": {
          const field = $("#study-goal");
          field.value = view.goal.text = t("studyIdea_" + data.idea);
          grow(field);
          field.focus();
          break;
        }
        case "study-book": {
          if (!view.book) {
            const told = await call("begin", { goal: view.goal.text.trim().length > 2 ? view.goal.text : t("study"), wait: true, id: "" });
            if (!told?.folder) break;
            view.book = { id: told.draft, folder: told.folder, docs: [] };
          }
          await openBooks(view.book.folder, view.goal.text || t("study"));
          break;
        }
        case "study-books": await openBooks(view.course.folder, course.title); break;
        case "study-begin-again": view.goal.text ||= course?.asked || ""; await (course ? call("redraw") : begin()); break;
        case "study-stop-map": await call("stop"); await open(course ? view.id : ""); break;
        case "study-connection": await host.openSettings("provider"); break;
        case "study-step": view.step = view.step === data.step ? "" : data.step; draw(); break;
        case "study-step-out": await call("edit", { steps: course.steps.map((step) => step.id).filter((id) => id !== data.step) }); break;
        case "study-known": await call("knows", { step: data.step, on: !!data.on }); break;
        case "study-wish": view.open.wish = true; draw(); $("#study-wish")?.focus(); break;
        case "study-accept": await call("accept"); break;
        case "study-remove":
          if (await ask({ title: filled("studyRemoveAsk", { name: course.title }), text: t("studyRemoveText"), yes: t("promptDelete") }) && await call("remove")) await open();
          break;
        case "study-start": {
          const told = await call("start");
          if (told && lesson()?.state === "going") {
            Object.assign(view, { lesson: true, at: null });
            draw();
          }
          break;
        }
        case "study-short":
          if (await call("start", { minutes: SHORT }) && lesson()?.state === "going") {
            Object.assign(view, { lesson: true, at: null });
            draw();
          }
          break;
        case "study-another": view.open.another = !view.open.another; view.topic = ""; draw(); if (view.open.another) $("#study-lesson-wish")?.focus({ preventScroll: true }); break;
        case "study-wish-answer":
          await call("wish_answer", { yes: !!data.yes });
          if (!data.yes) $("#study-wishes-text")?.focus({ preventScroll: true });
          break;
        case "study-wish-out": await call("wish_out", { wish: data.wish }); break;
        case "study-note-pick": await keep(); break;
        case "study-notes-all": view.open.notes = true; draw(); break;
        case "study-note-work": await call("note_work", { note: data.note, on: !!data.on }); break;
        case "study-note-talk": {
          const note = view.course.notes.find((row) => row.id === data.note);
          if (note) await tellAgent(t.plain("studyNoteTalkMessage").replace("{course}", () => course.title).replace("{note}", () => note.near ? `${note.text} (${note.near})` : note.text));
          break;
        }
        case "study-note-edit":
          view.noted = data.note || "";
          view.words.noted = view.course.notes.find((row) => row.id === data.note)?.text || "";
          draw();
          $("#study-noted")?.focus({ preventScroll: true });
          break;
        case "study-note-remove": {
          const note = view.course.notes.find((row) => row.id === data.note);
          if (note && await ask({ title: t("studyNoteRemove"), text: note.text.slice(0, 200), yes: t("promptDelete") })) await call("note_remove", { note: data.note });
          break;
        }
        case "study-stop": await call("stop"); break;
        case "study-pause": view.lesson = false; draw(); break;
        case "study-stage": await go(Number(data.stage)); break;
        case "study-seen": view.open["seen:" + data.step] = true; draw(); break;
        case "study-depth":
          if ($("#study-depth-" + data.depth)?.getAttribute("aria-pressed") === "true") break;
          await call("depth", { step: data.step, depth: data.depth }, `depth:${data.step}:${data.depth}`);
          lead("study-task", $("#study-depth-" + data.depth));
          break;
        case "study-next": await next(); break;
        case "study-option": view.typed[task.id] = data.value; draw(); break;
        case "study-order": putIn(task, data.value); draw(); onward(data.value); break;
        case "study-unorder": takeOut(task, data.value); draw(); onward(data.value); break;
        case "study-pick": {
          const chosen = view.typed[task.id] || (Array.isArray(task.done.typed) ? task.done.typed : []);
          view.typed[task.id] = chosen.includes(data.value) ? chosen.filter((one) => one !== data.value) : [...chosen, data.value];
          draw();
          break;
        }
        case "study-answer": await answer(!!data.sure); break;
        case "study-did": await send(task, data.value, true); break;
        case "study-more": await call("more", { task: task.id }, "more:" + task.id); break;
        case "study-hint": await call("hint", { task: task.id }); if (!document.activeElement?.matches(ANSWERS)) lead("study-task", $(ANSWERS)); break;
        case "study-solution": await call("solution", { task: task.id }); lead("study-task", $("#study-next")); break;
        case "study-bad":
          if (await ask({ title: t("studyBadAsk"), text: t("studyBadText"), yes: t("studyBadYes") })) await call("bad", { task: data.id });
          break;
        case "study-offer":
          if (data.yes && data.kind === "model") {
            await call("answer_offer", { offer: data.id, yes: false });
            $("#study-team select")?.closest(".inline-select")?.querySelector(".inline-select-trigger")?.focus();
          } else await call("answer_offer", { offer: data.id, yes: !!data.yes }, data.yes ? "offer:" + data.id : "");
          break;
        case "study-file-save": {
          const told = await call("save_file");
          if (told?.saved) toast(filled("studySaved", { path: told.saved }));
          break;
        }
        case "study-file-open": {
          const told = await call("open_file", { id: "" });
          if (told?.draft) await open(told.draft);
          break;
        }
        case "study-result-close": view.result = null; draw(); break;
        default: return false;
      }
      return true;
    }
    const taskHereOr = () => (probe.task() || view.lesson && lesson() ? taskHere() : null);

    function listen(node) {
      node.addEventListener("submit", async (event) => {
        event.preventDefault();
        if (event.target.id === "study-ask") await begin();
        if (event.target.id === "study-wish-form") await call("redraw", { wish: view.words.wish });
        if (event.target.id === "study-talk-form") await talk();
        if (event.target.id === "study-wishes-form") await wish();
        if (event.target.id === "study-note-form" && await call("note", { text: view.words.note, step: stepHere() })) {
          view.words.note = "";
          view.drawn["study-notes"] = "";
          draw();
          $("#study-note")?.focus({ preventScroll: true });
        }
        if (event.target.id === "study-noted-form" && await call("note_edit", { note: event.target.dataset.note, text: view.words.noted })) {
          view.noted = "";
          draw();
        }
        if (event.target.id === "study-another-form") {
          const chosen = $("#study-lesson-topic").value, told = await call("anew", { step: chosen, wish: view.words.lesson });
          if (told) {
            view.open.another = false;
            view.words.lesson = view.topic = "";
            draw();
          }
        }
      });
      node.addEventListener("input", ({ target }) => {
        if (target.id === "study-goal") {
          view.goal.text = target.value;
          grow(target);
        } else if (target.dataset.studyText in view.words) view.words[target.dataset.studyText] = target.value;
        else if (target.dataset.studyGap) {
          const task = taskHere();
          view.typed[task.id] = Object.assign([...gapsOf(task)], { [target.dataset.studyGap]: target.value });
        }
        else if (target.dataset.studyText) view.typed[target.dataset.studyText] = target.value;
      });
      node.addEventListener("change", async ({ target }) => {
        const [group, name] = (target.dataset.study || "").split("."), value = target.type === "checkbox" ? target.checked : target.value;
        if (group === "goal") view.goal[name] = ["minutes", "days"].includes(name) ? Number(value) : value;
        else if (group === "course") await call("edit", { [name]: ["minutes", "days"].includes(name) ? Number(value) : value });
        else if (group === "lesson") view.topic = value;
        else if (group === "team") await call("team", { role: name, chosen: value ? { model: value, connection: "now" } : {} });
        else if (target.dataset.studySay) probe.say(target);
        else if (target.dataset.studyPair) view.typed[taskHere().id] = { ...view.typed[taskHere().id], [target.dataset.studyPair]: value };
      });
      node.addEventListener("toggle", ({ target }) => {
        if (target.dataset.studyOpen) view.open[target.dataset.studyOpen] = target.open;
      }, true);
      node.addEventListener("keydown", (event) => {
        if (event.isComposing) return;
        const { target, key } = event;
        if (key === "Enter" && !event.shiftKey && target.matches("#study-goal, #study-talk, #study-wishes-text, #study-note, #study-noted")) {
          event.preventDefault();
          target.form.requestSubmit();
        } else if (key === "Enter" && target.dataset.studyGap) { // on to the next gap, and from the last one it is the answer
          event.preventDefault();
          const next = document.getElementById(`study-gap-${Number(target.dataset.studyGap) + 1}`);
          if (next) next.focus();
          else answer(true);
        } else if (key === "Enter" && target.id === "study-answer" && (target.tagName === "INPUT" || event.ctrlKey || event.metaKey)) {
          event.preventDefault();
          answer(true);
        } else if (/^[1-9]$/.test(key) && !target.matches("input, textarea, select") && !event.ctrlKey && !event.altKey && ["choose", "pick"].includes(taskHereOr()?.kind)) {
          document.getElementById(`study-option-${Number(key) - 1}`)?.click();
        }
      });
    }
    async function talk() {
      const text = view.words.talk.trim();
      if (!text || view.asking) return;
      const task = taskHere();
      view.words.talk = "";
      view.sent = text;
      const told = await call("talk", { text, task: task?.id || "", step: stages()[place().stage]?.step || "", written: view.typed[task?.id] ?? "" }, "talk");
      if (!told) view.words.talk = [text, view.words.talk].filter(Boolean).join("\n"); // unanswered, it is the learner's again
      view.drawn["study-teacher"] = "";
      draw();
      lead("study-teacher", $("#study-talk"));
    }
    async function wish() {
      const text = view.words.wishes.trim();
      if (view.asking) return;
      if (text.length < 3) {
        await call("wish", { text }); // the app says at the field what is missing
        return;
      }
      view.sent = text;
      view.words.wishes = "";
      const told = await call("wish", { text }, "wish");
      if (!told) {
        view.words.wishes = [text, view.words.wishes].filter(Boolean).join("\n");
        view.drawn["study-wishes"] = "";
        draw();
      }
      lead("study-wishes", $("#study-wish-yes") || $("#study-wishes-text"));
    }

    /* Notes out of a lesson: a button over what is selected in it ------------------------------------------------------- */
    let noteButton = null, looking = 0;
    const stepHere = () => (view.lesson && lesson() ? taskHere()?.step || stages()[place().stage]?.step || "" : "");
    function picked() {
      const selection = getSelection();
      if (!root?.isConnected || !selection || selection.isCollapsed || !selection.rangeCount) return null;
      const range = selection.getRangeAt(0), node = range.commonAncestorContainer, here = node.nodeType === 1 ? node : node.parentElement;
      if (!root.contains(here) || !here.closest("#study-task, #study-idea, #study-lines")) return null;
      const text = String(selection).trim(), line = (here.closest("p, li, blockquote, .st-text") || here).innerText.replace(/\s+/g, " ").trim();
      return text ? { text, near: line.length <= 400 ? line : "", rect: range.getBoundingClientRect() } : null;
    }
    function offer() {
      const found = document.querySelector("#modal-root")?.children.length ? null : picked();
      if (!found?.rect.width) {
        if (noteButton) noteButton.hidden = true;
        return;
      }
      if (!noteButton) {
        noteButton = document.createElement("button");
        Object.assign(noteButton, { type: "button", className: "quote-ask", id: "study-note-pick" });
        noteButton.dataset.action = "study-note-pick";
        noteButton.addEventListener("mousedown", (event) => event.preventDefault()); // a press must not clear the selection
        document.body.append(noteButton);
      }
      noteButton.innerHTML = `${icon("edit")}<span>${escape(t("studyNoteAdd"))}</span>`;
      ChatAids.over(noteButton, found.rect);
    }
    async function keep() {
      const found = picked();
      if (!found || !await call("note", { text: found.text, near: found.near, step: stepHere() })) return;
      getSelection().removeAllRanges();
      noteButton.hidden = true;
      toast(t("studyNoteKept"));
    }
    document.addEventListener("selectionchange", () => {
      if (!root?.isConnected && !noteButton) return;
      clearTimeout(looking);
      looking = setTimeout(offer, 120);
    });
    document.addEventListener("scroll", () => { if (noteButton) noteButton.hidden = true; }, true);
    document.addEventListener("pointerdown", (event) => {
      if (noteButton && !noteButton.contains(event.target)) noteButton.hidden = true;
    }, true);

    /* A document of a course's library was read further. */
    function read(payload) {
      if (view.book && payload?.folder && same(payload.folder, view.book.folder)) view.book.docs = payload.docs;
      else if (view.course && payload?.folder && same(payload.folder, view.course.folder)) view.course.books = payload.docs;
      else return;
      draw();
    }
    const same = (one, other) => one.replace(/\\/g, "/").toLowerCase() === other.replace(/\\/g, "/").toLowerCase();

    const probe = StudyProbe.create({ ...host, view, button, plain, words, part, call, draw, job, trouble, why, helps, asked, said, head, weekMark, number, bdi, KINDS, first: () => $(ANSWERS), $ });
    return { mount, unmount, handle, update, link, read, busy: () => !!view.data?.job && !view.data.job.ahead };
  } };
})();
