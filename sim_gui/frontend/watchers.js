/* Watchers (Settings -> Schedule): the window with everything that is being watched, what each one saw and did,
   the form in three steps (watch, tell when, do), and a watcher's card under the answer that set it up. The app looks
   and decides (sim_gui/watch_hub.py); whatever is typed into the form is kept in `view.form`, not only in its field,
   so the form is still there after the window was closed. */
window.WatchersPage = (function watchersPage() {
  "use strict";
  const KINDS = { page: "globe", feed: "bell", json: "chart", folder: "folder", alive: "server", command: "terminal", mcp: "plug" };
  const STEPS = { app: "bell", channel: "phone", agent: "spark", scheme: "layers", shown: "zap", post: "upload" };
  // What can be asked of each kind, the likeliest first.
  const WHEN = { page: ["change", "below", "above", "fell", "rose", "moved", "appears", "gone"], json: ["below", "above", "fell", "rose", "moved", "change", "appears", "gone"],
    feed: ["new", "appears", "gone"], folder: ["new", "change", "appears", "gone"], alive: ["down", "up"], command: ["change", "below", "above", "moved", "appears", "gone"], mcp: ["change", "below", "above", "moved", "appears", "gone"] };
  const NUMBERS = new Set(["below", "above", "moved", "fell", "rose"]), WORDS = new Set(["appears", "gone"]);
  const EVERY = [1, 5, 10, 15, 30, 60, 120, 360, 720, 1440, 10080], USUAL = { page: 60, feed: 60, json: 15, folder: 5, alive: 5, command: 30, mcp: 60 };
  const SHOWN = 40; // lines of the journal before "show all"

  /* A text somebody is to say yes to, all of it: a long one is opened, and says that there is more. */
  function whole(text, { t, escape }) {
    const line = String(text);
    if (line.length <= 400) return escape(Way.text(line));
    return `<details class="watch-whole"><summary><span>${escape(Way.text(line.slice(0, 160).trimEnd().replace(/\n+/g, "; ")))}…</span> <b>${escape(t("watchShowWhole").replace("{n}", line.length))}</b></summary>${escape(Way.text(line))}</details>`;
  }

  return { whole, create(host) {
    const { state, rpc, t, escape, icon, toast, ask, filled, plural, lost, openChat, openSettings, tellAgent } = host;
    const view = { data: null, options: null, open: "", journal: [], stamp: "", all: false, form: null, tried: null, busy: "", drawn: {}, say: "" };
    const $ = (selector) => document.querySelector(selector);
    const isOpen = () => !!$(".watchers-modal");
    const language = () => state.settings.language || "en";
    const find = (id) => (view.data?.watchers || []).find((row) => row.id === id);
    const mine = (id) => id.replace(/[^\w-]/g, "");
    const kindIcon = (kind) => icon(KINDS[kind] || "eye");
    // A piece of its own wherever it stands: among Arabic words the price "89 500 ₴" would be drawn "₴ 500 89".
    const value = (text) => (text ? Way.apart(/^-?\d+(\.\d+)?$/.test(text) ? Number(text).toLocaleString(language(), { maximumFractionDigits: 10 }) : text) : "");
    /* The same for a watcher: of an address, whether it answered, not only how fast. */
    const saw = (row, last, down) => (row.source.kind === "alive" ? Way.dots(t(down ? "watchDown" : "watchUpNow"), last) : value(last));
    const button = (action, ic, label, more = "", quiet = "") => `<button class="btn${quiet}" data-action="${action}" ${more}>${icon(ic)}${escape(t(label))}</button>`;
    const small = (action, ic, label, more = "") => `<button class="icon-button small" data-action="${action}" ${more} title="${escape(label)}" aria-label="${escape(label)}">${icon(ic)}</button>`;

    /* Time ------------------------------------------------------------------------------------------------- */
    const clock = (at) => Way.time(new Date(at * 1000).toLocaleTimeString(language(), { hour: "2-digit", minute: "2-digit" }));
    function day(at) {
      const date = new Date(at * 1000), start = (one) => new Date(one.getFullYear(), one.getMonth(), one.getDate()).getTime();
      const back = Math.round((start(new Date()) - start(date)) / 864e5);
      return back === 0 ? t("today") : back === 1 ? t("yesterday") : date.toLocaleDateString(language(), { day: "numeric", month: "long" });
    }
    const moment = (at) => `${day(at)}, ${clock(at)}`;
    const span = (from, to) => ({ from: day(from) === day(to) || day(from) === t("yesterday") && to - from < 72000 ? clock(from) : moment(from), to: clock(to) });

    /* The app ---------------------------------------------------------------------------------------------- */
    async function call(action, args = {}) {
      const answer = await rpc("watchers", { action, ...args });
      if (answer.watchers) take(answer);
      if (answer.options) view.options = answer.options;
      if (answer.journal) view.journal = answer.journal;
      return answer;
    }
    function take(data) {
      view.data = { enabled: data.enabled, watchers: data.watchers, unseen: data.unseen, gap: data.gap, damaged: data.damaged };
      link();
      for (const node of document.querySelectorAll("[data-watch-card]")) drawCard(node);
    }
    /* The sidebar's link: there while watchers are switched on, with how many have something to look at. */
    function link() {
      const node = $("#watchers-link");
      if (!node) return;
      node.hidden = !state.settings.watchers;
      const count = state.settings.watchers ? view.data?.unseen || 0 : 0, mark = node.querySelector(".watch-mark");
      mark.hidden = !count;
      mark.innerHTML = count ? `<span aria-hidden="true">${count}</span><span class="sr-only">${escape(plural("watchToSee", count))}</span>` : "";
      if (state.settings.watchers && !view.data && !view.busy) {
        view.busy = "first";
        call("state").catch(() => null).finally(() => { view.busy = ""; });
      }
    }
    async function update(data) {
      take(data);
      if (!isOpen()) return;
      const row = find(view.open);
      if (view.open && !row) view.open = "";
      if (row && !view.form && row.state.stamp !== view.stamp) {
        view.stamp = row.state.stamp;
        await call("open", { id: row.id }).catch((error) => toast(error.message, true));
      }
      draw();
    }
    function told(payload) {
      if (document.hasFocus()) toast(`${payload.name}\n${payload.text}`);
    }

    /* The window ------------------------------------------------------------------------------------------- */
    async function open(id = "") {
      if (!state.settings.watchers) return;
      view.drawn = {};
      $("#modal-root").innerHTML = `<div class="modal-overlay"><section class="modal watchers-modal" role="dialog" aria-modal="true" aria-label="${escape(t("watchers"))}">` +
        `<header class="modal-header"><h2>${escape(t("watchers"))}</h2><div class="modal-header-actions">` +
        `<button class="btn primary" data-action="watch-new" id="watch-new">${icon("plus")}${escape(t("watchNew"))}</button>` +
        `<button class="icon-button" data-action="close-modal" aria-label="${escape(t("close"))}">${icon("close")}</button></div></header>` +
        `<div class="watchers-body"><div class="watch-side"><div id="watch-damaged"></div><div class="watch-list" id="watch-list" role="group" aria-label="${escape(t("watchers"))}"></div><p class="watch-gap" id="watch-gap"></p></div>` +
        `<div class="watch-detail" id="watch-detail"></div></div></section></div>`;
      if (window.WindowFrame) WindowFrame.attach($(".watchers-modal"));
      $("#watch-new").focus({ preventScroll: true });
      try {
        await call("state", { options: true });
        if (id && view.form) {
          draw();
          if (!await leave()) return false;
          drop();
        }
        view.open = find(id) ? id : find(view.open) ? view.open : view.data.watchers[0]?.id || "";
        if (view.open && !view.form) await show(view.open);
        else draw();
      } catch (error) {
        toast(error.message, true);
      }
      return true;
    }
    async function show(id) {
      view.open = id;
      view.all = false;
      await call("open", { id });
      view.stamp = find(id)?.state.stamp || "";
      draw();
    }
    function part(id, html) {
      const node = document.getElementById(id);
      if (!node || view.drawn[id] === html) return;
      const held = node.contains(document.activeElement) ? document.activeElement.id : "", stayed = Redraw.into(node, view.drawn[id] = html);
      node.querySelectorAll("select").forEach(InlineSelect.attach);
      if (held && !stayed) document.getElementById(held)?.focus({ preventScroll: true });
    }
    function draw() {
      if (!isOpen() || !view.data) return;
      const rows = view.data.watchers;
      $(".watchers-modal").classList.toggle("bare", !rows.length && !view.data.damaged);
      part("watch-list", rows.map(line).join(""));
      const damaged = view.data.damaged, gap = view.data.gap;
      part("watch-damaged", damaged ? `<div class="watch-trouble" role="alert">${icon("alert")}<div><strong>${escape(filled("watchDamaged", { n: damaged.left }))}</strong><small>${escape(filled("watchDamagedFile", { file: damaged.file }))}</small>` +
        `<button class="btn small" data-action="watch-understood">${escape(t("watchUnderstood"))}</button></div></div>` : "");
      part("watch-gap", gap ? escape(filled("watchGap_" + gap.why, span(gap.at, gap.until))) : "");
      if (!view.form) part("watch-detail", view.open && find(view.open) ? detail(find(view.open)) : empty());
      else if (!$("#watch-form")) form();
      fillWords();
    }
    const empty = () => `<div class="watch-empty">${icon("eye")}<h3>${escape(t("watchEmpty"))}</h3><p>${escape(t("watchEmptyHelp"))}</p>${inWords()}${button("watch-new", "plus", "watchNew")}</div>`;
    /* What to watch, in the user's own words: the agent finds where to look, in a chat of its own. */
    const inWords = () => `<section class="watch-say"><label for="watch-say">${escape(t("watchSay"))}</label>` +
      `<textarea id="watch-say" rows="2" maxlength="4000" aria-describedby="watch-say-help" placeholder="${escape(t("watchSayHint"))}"></textarea>` +
      `<div class="watch-say-foot"><button type="button" class="btn primary" data-action="watch-say" id="watch-say-send">${icon("arrow-up")}${escape(t("watchSaySend"))}</button>` +
      `<small id="watch-say-help">${escape(t("watchSayHelp"))}</small></div></section><p class="watch-or"><span>${escape(t("watchSayOr"))}</span></p>`;
    function fillWords() {
      const field = $("#watch-say");
      if (field && field.value !== view.say) field.value = view.say;
    }
    async function say() {
      const words = view.say.trim(), send = $("#watch-say-send");
      if (!words) return FieldWrong.show($("#watch-say"), t("watchSayEmpty"));
      if (send.disabled || !await leave()) return;
      $("#watch-say-send").disabled = true;
      try {
        if (!await tellAgent(t.plain("watchSayMessage").replace("{words}", () => words))) return;
        view.say = "";
        drop();
      } catch (error) {
        toast(error.message, true);
      } finally {
        if ($("#watch-say-send")) $("#watch-say-send").disabled = false;
      }
    }

    /* What a watcher is doing, in a word. */
    function mark(row) {
      const sort = row.state.looking ? "looking" : row.paused ? "paused" : row.state.trouble ? "trouble" : "on";
      return `<span class="watch-badge ${sort}">${sort === "looking" ? '<span class="spinner"></span>' : ""}${escape(t("watchState_" + sort))}</span>`;
    }
    /* What it saw last and what it waits for. */
    function now(row) {
      if (row.state.trouble) return Way.text(row.state.why);
      const said = Way.text(row.said.waits);
      const last = row.state.started && (row.state.last || row.source.kind === "alive") ? saw(row, row.state.last, row.state.down) : "";
      return last ? Way.dots(filled("watchNowIs", { value: last }), said) : said.replace(/\p{L}/u, (letter) => letter.toUpperCase());
    }
    function line(row) {
      const unseen = row.state.unseen ? `<i class="watch-dot" aria-hidden="true"></i><span class="sr-only">${escape(t("watchUnseen"))}</span>` : "";
      return `<button class="watch-row${row.paused ? " paused" : ""}${row.state.trouble ? " trouble" : ""}" id="watch-row-${mine(row.id)}" data-action="watch-show" data-id="${escape(row.id)}" aria-pressed="${row.id === view.open && !view.form}">` +
        `<span class="watch-tile">${kindIcon(row.source.kind)}</span><span class="watch-main"><strong>${unseen}<bdi>${escape(row.name)}</bdi></strong><small>${escape(Way.dots(row.said.kind, row.said.every))}</small>` +
        `<span class="watch-now">${escape(now(row))}</span></span>${mark(row)}</button>`;
    }

    /* One watcher ------------------------------------------------------------------------------------------- */
    function detail(row) {
      const id = `data-id="${escape(row.id)}"`, hours = row.quiet.on ? filled("watchQuietIs", { from: row.quiet.from, to: row.quiet.to }) : "";
      const usesModel = row.judge.on || row.do.some((step) => ["agent", "scheme", "shown"].includes(step.do));
      const limits = [usesModel ? filled("watchMostModel", { n: row.most.model }) : "", filled("watchMostTold", { n: row.most.told })];
      const facts = [["watchFactWhen", row.said.when], ["watchFactDo", row.said.steps.join("\n")], ["watchFactOften", Way.dots(row.said.every, hours)], ["watchFactMost", Way.dots(...limits)]];
      return `<header class="watch-head"><h3 id="watch-title" tabindex="-1"><bdi>${escape(row.name)}</bdi></h3><div class="watch-actions">` +
        button("watch-look", "refresh", "watchCheckNow", `${id} id="watch-look"${row.state.looking ? " disabled" : ""}`) +
        button(row.paused ? "watch-resume" : "watch-pause", row.paused ? "play" : "pause", row.paused ? "watchResume" : "watchPause", `${id} id="watch-pause"`) +
        button("watch-edit", "edit", "watchEdit", `${id} id="watch-edit"`) + small("watch-remove", "trash", t("watchRemove"), id) + `</div></header>` +
        (row.state.trouble ? `<div class="watch-trouble" role="status">${icon("alert")}<div><strong>${escape(Way.text(row.state.why))}</strong><small>${escape(filled("watchTroubleSince", { time: moment(row.state.trouble.since) }))}</small></div>${row.state.trouble.code === "local" ? button("watch-edit", "edit", "watchEdit", id) : ""}</div>` : "") +
        sees(row) + `<dl class="watch-facts">${facts.filter(([, said]) => said).map(([key, said]) => `<div><dt>${escape(t(key))}</dt><dd>${whole(said, { t, escape })}</dd></div>`).join("")}</dl>` +
        `<h4 class="watch-heading">${escape(t("watchJournal"))}</h4>${journal(row)}`;
    }
    /* What it looks at, and what stands there now. */
    function sees(row) {
      const last = row.state.started ? saw(row, row.state.last, row.state.down) : "", number = last && last.length < 24 && row.source.kind !== "feed" && row.source.kind !== "folder";
      return `<div class="watch-sees"><div class="watch-seen${number ? " large" : ""}"><small>${escape(t(!row.state.started ? (row.state.at ? "watchNothingRead" : "watchNotYet") : row.state.trouble ? "watchSeenLast" : "watchSeenNow"))}</small>` +
        `<strong>${escape(last || "—")}</strong>` +
        (row.state.at ? `<small>${escape(moment(row.state.at))}</small>` : "") + `</div><div class="watch-where"><span>${escape(row.said.kind)}</span><code dir="ltr">${escape(row.said.source)}</code>` +
        `<p>${escape(t(row.judge.on ? "watchWithModel" : "watchPlainCode"))}</p>` +
        (row.state.holds.length && !row.paused ? `<p class="watch-holds">${escape(t("watchHoldsNow"))}</p>` : "") + `</div></div>`;
    }

    /* The journal, the newest on top. ------------------------------------------------------------------------- */
    function journal(row) {
      const rows = [...view.journal].reverse(), shown = view.all ? rows : rows.slice(0, SHOWN);
      if (!rows.length) return `<p class="watch-none">${escape(t(row.paused ? "watchNoneYetPaused" : "watchNoneYet"))}</p>`;
      return `<ol class="watch-journal">${shown.map((one) => entry(row, one)).join("")}</ol>` +
        (rows.length > shown.length ? `<button class="btn small" data-action="watch-all" id="watch-all">${escape(filled("watchShowAll", { n: rows.length }))}</button>` : "");
    }
    function entry(row, one) {
      const [text, more] = said(row, one);
      const sort = one.kind === "event" ? "event" : ["trouble", "stepFailed", "connection"].includes(one.kind) ? "bad" : one.kind === "gap" ? "gap" : "";
      const time = one.count > 1 && one.until ? Way.along(moment(one.at), day(one.at) === day(one.until) ? clock(one.until) : moment(one.until)) : moment(one.at);
      return `<li class="${sort}"><time>${escape(time)}</time><i aria-hidden="true"></i><div><p>${text}</p>${more || ""}</div></li>`;
    }
    function said(row, one) {
      const text = (key, values) => escape(filled(key, values || {}));
      switch (one.kind) {
        case "start": return [text("watchLine_start", { value: saw(row, one.to, one.down) || "—" }), one.holds?.length ? `<small>${text("watchHoldsNow")}</small>` : ""];
        case "same": return [(one.to || one.down ? text("watchLine_same", { value: saw(row, one.to, one.down) }) : text("watchLine_nothing")) + (one.count > 1 ? ` <small>${escape(plural("watchTimes", one.count))}</small>` : "")];
        case "event": return [happened(one), did(one)];
        case "trouble": return [text("watchTrouble_" + one.why, { detail: one.text || "" }) + (one.count > 1 ? ` <small>${escape(plural("watchTimes", one.count))}</small>` : "")];
        case "gap": return [text("watchGap_" + one.why, span(one.at, one.until))];
        case "slow": return [text("watchLine_slow", { time: moment(one.next) })];
        case "connection": return [text("watchNoConnection", { model: one.text })];
        case "notSeen": return [text("watchLine_notSeen", { name: one.to })];
        case "stepFailed": return [text("watchLine_stepFailed", { text: one.text })];
        default: return [text("watchLine_" + one.kind)];
      }
    }
    function happened(one) {
      if (one.items || one.left) {
        const link = (item) => (item.link ? `<a href="${escape(item.link)}" target="_blank" rel="noreferrer">${escape(item.title)}</a>` : `<bdi>${escape(item.title)}</bdi>`);
        return `<span class="watch-items">${[...(one.items || []).slice(0, 6).map(link), ...(one.left || []).slice(0, 4).map((path) => `${escape(t("watchLeft"))}: <bdi>${escape(path.split(/[\\/]/).pop())}</bdi>`)].join("")}</span>`;
      }
      if (one.why?.includes("down") || one.why?.includes("up")) return escape(Way.dots(t(one.why.includes("up") ? "watchUp" : "watchDown"), one.to));
      if (!one.from || !one.to) return escape(value(one.to) || `${t("watchLeft")}: ${one.from}`);
      return `<span class="watch-change">${escape(Way.along(value(one.from), value(one.to)))}</span>`;
    }
    /* What became of each step, and what it cost. */
    function did(one) {
      const chips = (one.did || []).map((step) => {
        const word = step.do === "judge" ? filled("watchJudge_" + step.note, { text: step.text || "" }) : Way.dots(step.to ? filled("watchDid_" + step.do, { name: step.to }) : t("watchDid_" + step.do + (["channel", "post", "shown"].includes(step.do) ? "_plain" : "")),
          step.note ? t("watchNote_" + step.note) : "", step.error ? filled("watchNote_error", { text: step.error }) : "");
        const chat = step.do === "agent" && (step.chat || one.chat);
        return chat && state.sessions.some((row) => row.id === chat) ? `<button class="watch-chip link" data-action="watch-chat" data-id="${escape(chat)}">${escape(word)}${icon("arrow-up-right")}</button>`
          : `<span class="watch-chip${step.error ? " bad" : ""}">${escape(word)}</span>`;
      });
      if (one.did) chips.push(`<span class="watch-chip ${one.tokens ? "model" : "free"}">${escape(one.tokens ? plural("watchTokens", one.tokens) : t("watchNoModel"))}</span>`);
      return `<div class="watch-chips">${chips.join("")}</div>`;
    }

    /* The form ------------------------------------------------------------------------------------------------- */
    const fresh = () => ({ id: "", name: "", source: { kind: "page", address: "", place: { near: "", selector: "" }, path: "", folder: "", mask: "", deep: false, command: "", cwd: "", server: "", tool: "", argsText: "", config: {} },
      when: [{ is: "change", value: "" }], match: "any", judge: { on: false, ask: "", model: "" }, do: [{ do: "app" }], every: USUAL.page, quiet: { on: false, from: "23:00", to: "08:00" }, most: { model: 3, told: 10 }, more: false });
    function begin(row) {
      const usual = fresh(), copy = row ? JSON.parse(JSON.stringify(row)) : usual;
      view.form = { ...usual, ...copy, source: { ...usual.source, ...copy.source, place: { ...usual.source.place, ...copy.source.place }, argsText: copy.source.args && Object.keys(copy.source.args).length ? JSON.stringify(copy.source.args) : "" } };
      view.tried = null;
      view.clean = JSON.stringify(view.form);
      form();
      $("#watch-say, #watch-name")?.focus();
      draw();
    }
    const own = (kind) => (view.options?.own || []).find((one) => one.kind === kind);
    const allowed = (kind) => WHEN[kind] || ["change", ...WHEN.alive, "new", ...NUMBERS, ...WORDS];

    const field = (id, label, control, help = "") => `<div class="setting-field"><label for="watch-${id}">${escape(label)}</label>${control}${help ? `<small id="watch-${id}-help">${escape(help)}</small>` : ""}</div>`;
    const input = (id, path, value, more = "") => `<input id="watch-${id}" data-watch="${path}" value="${escape(value ?? "")}" autocomplete="off" spellcheck="false" ${more}>`;
    const select = (id, path, rows, chosen, label = "") => `<select id="watch-${id}" data-watch="${path}"${label ? ` aria-label="${escape(label)}"` : ""}>${rows.map(([value, name]) => `<option value="${escape(value)}"${String(value) === String(chosen) ? " selected" : ""}>${escape(name)}</option>`).join("")}</select>`;
    const modelField = (id, path, one, rows) => field(id, t("model"), select(id, path,
      [["", t("watchMainModel")], ...(one.model && !rows.some(([value]) => value === one.model) ? [[one.model, one.model]] : []), ...rows], one.model || "")) + lost(one);
    const check = (id, path, on, label, help = "") => `<label class="watch-check"><input type="checkbox" id="watch-${id}" data-watch="${path}"${on ? " checked" : ""}><span>${escape(label)}${help ? `<small>${escape(help)}</small>` : ""}</span></label>`;

    function form(focus = "") {
      const node = $("#watch-detail"), one = view.form;
      if (!node || !one) return;
      const active = focus || (node.contains(document.activeElement) ? document.activeElement.id : ""), top = node.scrollTop;
      const step = (number, title, body) => `<section class="watch-step" aria-labelledby="watch-step-${number}"><h4 id="watch-step-${number}"><b aria-hidden="true">${number}</b>${escape(t(title))}</h4>${body}</section>`;
      view.drawn["watch-detail"] = "";
      const stayed = Redraw.into(node, `<div class="watch-making"><form id="watch-form" class="watch-form" onsubmit="return false"><h3>${escape(t(one.id ? "watchEdit" : "watchNewTitle"))}</h3>` + (one.id ? "" : inWords()) +
        field("name", t("watchName"), input("name", "name", one.name, `maxlength="80" placeholder="${escape(t("watchNameHint"))}"`)) +
        step(1, "watchStep1", source(one)) + step(2, "watchStep2", when(one)) + step(3, "watchStep3", steps(one)) + further(one) +
        `<footer class="watch-foot"><button type="button" class="btn primary" data-action="watch-save" id="watch-save"${view.busy ? " disabled" : ""}>${icon("check")}${escape(t(one.id ? "save" : "watchStart"))}</button>` +
        `<button type="button" class="btn" data-action="watch-cancel">${escape(t("cancel"))}</button>` +
        (view.tried?.trouble && view.saving ? `<button type="button" class="btn" data-action="watch-anyway">${escape(t("watchAnyway"))}</button>` : "") + `</footer></form>` +
        `<aside id="watch-ahead" aria-label="${escape(t("watchAhead"))}"></aside></div>`) && !focus;
      view.drawn["watch-ahead"] = "";
      fillWords();
      ahead();
      node.querySelectorAll("button:not([type])").forEach((button) => { button.type = "button"; });
      node.querySelectorAll("select").forEach(InlineSelect.attach);
      node.scrollTop = top;
      const held = active && !stayed && document.getElementById(active);
      if (held) (held.closest(".inline-select")?.querySelector(".inline-select-trigger") || held).focus({ preventScroll: !focus });
    }

    /* Beside the form, where there is room for it: the watcher as it will be, and what it sees this moment. The app puts it
       into words, the same that will stand on the watcher's own page. */
    function ahead() {
      const one = view.form;
      if (!one) return;
      const words = view.words, facts = [["watchFactWhen", words?.when], ["watchFactDo", words?.steps.join("\n")], ["watchFactMost", filled("watchMostTold", { n: one.most.told })]];
      part("watch-ahead", `<h4>${escape(t("watchAhead"))}</h4><div class="watch-card"><div class="watch-card-head"><span class="watch-tile">${kindIcon(one.source.kind)}</span>` +
        `<span class="watch-main"><strong><bdi>${escape(one.name.trim() || t("watchNewTitle"))}</bdi></strong><small>${escape(Way.dots(words?.kind || "", words?.every || ""))}</small></span></div>` +
        `<dl class="watch-facts">${facts.filter(([, said]) => said).map(([key, said]) => `<div><dt>${escape(t(key))}</dt><dd>${whole(said, { t, escape })}</dd></div>`).join("")}</dl></div>` +
        `<h4>${escape(t("watchSeenNow"))}</h4><div role="status">${tried(one) || `<p class="watch-help">${escape(t("watchAheadHelp"))}</p>`}</div>`);
      const asked = JSON.stringify({ ...one, id: "" });
      if (asked === view.asked && words) return;
      clearTimeout(view.asking);
      view.asking = setTimeout(async () => {
        const { said } = await rpc("watchers", { action: "words", watcher: JSON.parse(asked) }).catch(() => ({}));
        if (view.form !== one || !said) return; // left meanwhile
        view.asked = asked;
        view.words = said;
        ahead();
      }, words ? 200 : 0);
    }

    /* 1. What is watched. */
    function source(one) {
      const kind = one.source.kind, kinds = [...Object.keys(KINDS).map((name) => [name, t("watchKind_" + name)]), ...(view.options?.own || []).map((row) => [row.kind, row.title])];
      return `<div class="watch-kinds" role="radiogroup" aria-label="${escape(t("watchStep1"))}">${kinds.map(([name, label]) =>
        `<button type="button" role="radio" id="watch-kind-${mine(name)}" aria-checked="${name === kind}" tabindex="${name === kind ? 0 : -1}" data-action="watch-kind" data-kind="${escape(name)}">${kindIcon(name)}<span>${escape(label)}</span></button>`).join("")}</div>` +
        `<p class="watch-help">${escape(own(kind) ? own(kind).description : t("watchKindHelp_" + kind))}</p>` + (own(kind) ? ownFields(one) : fields[kind]?.(one.source) || "") +
        (view.options?.errors.length ? `<p class="watch-help bad">${escape(view.options.errors.join("\n"))}</p>` : "") +
        `<div class="watch-try">${button("watch-try", view.busy === "try" ? "clock" : "eye", view.busy === "try" ? "watchTrying" : "watchTry", `id="watch-try"${view.busy ? " disabled" : ""}`)}</div>` +
        `<div id="watch-tried" role="status">${tried(one)}</div>`;
    }
    const address = (one, hint) => field("address", t("watchAddress"), input("address", "source.address", one.address, `dir="ltr" placeholder="${escape(hint)}"`));
    const fields = {
      page: (one) => address(one, "https://example.com/flat/12") + `<div class="watch-two">${field("near", t("watchNear"), input("near", "source.place.near", one.place.near, `placeholder="${escape(t("watchNearHint"))}"`), t("watchNearHelp"))}` +
        field("selector", t("watchPath"), input("selector", "source.place.selector", one.place.selector, 'dir="ltr" placeholder="#price > b"'), t("watchPathHelp")) + `</div>`,
      feed: (one) => address(one, "https://example.com/blog"),
      json: (one) => address(one, "https://api.example.com/price?ids=bitcoin") + field("path", t("watchValue"), input("path", "source.path", one.path, 'dir="ltr" placeholder="bitcoin.usd"'), t("watchValueHelp")),
      folder: (one) => field("folder", t("watchFolder"), `<span class="watch-pick">${input("folder", "source.folder", one.folder, 'dir="ltr"')}<button type="button" class="btn" data-action="watch-folder" data-to="source.folder">${icon("folder")}${escape(t("watchChoose"))}</button></span>`) +
        field("mask", t("watchMask"), input("mask", "source.mask", one.mask, 'dir="ltr" placeholder="*.pdf; *.docx"'), t("watchMaskHelp")) + check("deep", "source.deep", one.deep, t("watchDeep")),
      alive: (one) => address(one, "https://example.com"),
      command: (one) => field("command", t("watchCommand"), input("command", "source.command", one.command, 'dir="ltr" placeholder="docker ps --format {{.Names}}"'), t("watchCommandHelp")) +
        field("cwd", t("watchCwd"), `<span class="watch-pick">${input("cwd", "source.cwd", one.cwd, 'dir="ltr"')}<button type="button" class="btn" data-action="watch-folder" data-to="source.cwd">${icon("folder")}${escape(t("watchChoose"))}</button></span>`),
      mcp: (one) => `<div class="watch-two">${field("server", t("watchServer"), select("server", "source.server", [["", "—"], ...(view.options?.servers || []).map((name) => [name, name])], one.server))}` +
        field("tool", t("watchTool"), input("tool", "source.tool", one.tool, 'dir="ltr" placeholder="get_status"')) + `</div>` + field("args", t("watchArgs"), input("args", "source.argsText", one.argsText, 'dir="ltr" placeholder=\'{"id": 7}\''), t("watchToolHelp")),
    };
    const ownFields = (one) => own(one.source.kind).fields.map((row) => {
      const now = one.source.config[row.name] ?? row.default, id = "own-" + mine(row.name), path = "source.config." + row.name;
      return row.kind === "toggle" ? check(id, path, now, row.label, row.help)
        : field(id, row.label, row.kind === "select" ? select(id, path, row.choices, now) : input(id, path, now, `placeholder="${escape(row.placeholder || "")}"${row.kind === "number" ? ' inputmode="decimal"' : ""}`), row.help);
    }).join("");
    /* What the source gives this very moment. */
    function tried(one) {
      const seen = view.tried;
      if (!seen) return "";
      if (seen.trouble) return `<div class="watch-trouble">${icon("alert")}<div><strong>${escape(Way.text(seen.trouble.text))}</strong>` +
        (seen.trouble.code === "scripts" ? `<small><button type="button" class="link-button" data-action="watch-settings">${escape(t("watchOpenRender"))}</button></small>` : "") + `</div></div>`;
      const number = seen.number !== null && seen.number !== undefined && one.source.kind !== "feed", items = seen.items;
      const body = items ? (items.length ? `<ul>${items.slice(0, 5).map((item) => `<li><bdi>${escape(item.title)}</bdi></li>`).join("")}</ul>` + (seen.count > 5 ? `<small>${escape(filled("watchMore", { n: seen.count - 5 }))}</small>` : "") : `<p>${escape(t("watchNoneNow"))}</p>`)
        : seen.up !== null && seen.up !== undefined ? `<strong>${escape(Way.dots(t(seen.up ? "watchUpNow" : "watchDown"), seen.text))}</strong>`
          : `<${number || seen.text.length < 60 ? "strong" : "p"}>${escape(value(seen.text.slice(0, 700)))}</${number || seen.text.length < 60 ? "strong" : "p"}>`;
      const choices = seen.choices.length && !seen.source.path ? `<p>${escape(t("watchPick"))}</p><div class="watch-choices">${seen.choices.map((row) =>
        `<button type="button" data-action="watch-value" data-path="${escape(row.path)}"><code dir="ltr">${escape(row.path)}</code><span>${escape(value(row.value))}</span></button>`).join("")}</div>` : "";
      return `<div class="watch-found"><small>${escape(filled("watchFound", { title: seen.title || t("watchKind_" + one.source.kind) }))}</small>${choices || body}</div>`;
    }

    /* 2. When it is an event. */
    function when(one) {
      const kinds = allowed(one.source.kind), last = one.when.length === 1;
      const rows = one.when.map((row, index) => `<div class="watch-condition">${select(`when-${index}`, `when.${index}.is`, kinds.map((name) => [name, t("watchIs_" + name)]), row.is, t("watchStep2"))}` +
        (NUMBERS.has(row.is) ? `<span class="watch-value">${input(`when-${index}-value`, `when.${index}.value`, row.value, `inputmode="decimal" aria-label="${escape(t("watchNumber"))}" placeholder="${["below", "above"].includes(row.is) ? "90000" : "5"}"`)}${["below", "above"].includes(row.is) ? "" : "<b>%</b>"}</span>`
          : WORDS.has(row.is) ? input(`when-${index}-value`, `when.${index}.value`, row.value, `aria-label="${escape(t("watchWord"))}" placeholder="${escape(t("watchWordHint"))}"`)
            : row.is === "down" ? `<span class="watch-value">${input(`when-${index}-value`, `when.${index}.times`, row.times ?? 2, `inputmode="numeric" aria-label="${escape(t("watchInRow"))}"`)}<b>${escape(t("watchInRow"))}</b></span>` : `<span></span>`) +
        (last ? "" : small("watch-when-remove", "close", filled("watchWhenRemove", { n: index + 1 }), `data-index="${index}"`)) + `</div>`).join("");
      const both = one.when.length > 1 ? `<div class="watch-match" role="radiogroup" aria-label="${escape(t("watchMatch"))}">${["any", "all"].map((name) =>
        `<button type="button" role="radio" aria-checked="${one.match === name}" tabindex="${one.match === name ? 0 : -1}" id="watch-match-${name}" data-action="watch-match" data-match="${name}">${escape(t("watchMatch_" + name))}</button>`).join("")}</div>` : "";
      const near = one.when.some((row) => ["below", "above"].includes(row.is)) ? `<p class="watch-help">${escape(t("watchBorderHelp"))}</p>` : "";
      return `<div data-watch-field="when">${both}${rows}</div>${near}<button type="button" class="watch-add" data-action="watch-when-add" id="watch-when-add">${icon("plus")}${escape(t("watchWhenAdd"))}</button>` +
        check("judge", "judge.on", one.judge.on, t("watchJudge"), t("watchJudgeHelp")) +
        (one.judge.on ? `<div class="watch-inset"><label class="sr-only" for="watch-judge-ask">${escape(t("watchJudgeAsk"))}</label><textarea id="watch-judge-ask" data-watch="judge.ask" rows="2" placeholder="${escape(t("watchJudgeHint"))}">${escape(one.judge.ask)}</textarea>` +
          modelField("judge-model", "judge.model", one.judge, (view.options?.models || []).map((row) => [row.id, row.name])) + `</div>` : "");
    }

    /* 3. What is done, one after another. */
    function steps(one) {
      const count = one.do.length;
      const rows = one.do.map((row, index) => `<li class="watch-do"><span class="watch-tile">${icon(STEPS[row.do])}</span><div class="watch-do-main"><strong>${escape(t("watchStep_" + row.do))}</strong>${doing[row.do]?.(row, index) || ""}</div>` +
        `<span class="watch-do-moves">` + (count > 1 ? small("watch-do-up", "arrow-up", filled("watchUpStep", { n: index + 1 }), `data-index="${index}" id="watch-do-up-${index}"${index ? "" : " disabled"}`) +
          small("watch-do-down", "arrow-down", filled("watchDownStep", { n: index + 1 }), `data-index="${index}" id="watch-do-down-${index}"${index < count - 1 ? "" : " disabled"}`) +
          small("watch-do-remove", "close", filled("watchRemoveStep", { n: index + 1 }), `data-index="${index}"`) : "") + `</span></li>`).join("");
      return `<ol class="watch-steps" data-watch-field="do">${rows}</ol><div class="watch-adds" role="group" aria-label="${escape(t("watchStepAdd"))}">${Object.keys(STEPS).filter((name) => (name !== "app" || !one.do.some((row) => row.do === "app")) && (name !== "shown" || view.options?.actions?.length)).map((name) =>
        `<button type="button" class="watch-add" data-action="watch-do-add" data-do="${name}">${icon("plus")}${escape(t("watchStep_" + name))}</button>`).join("")}</div>`;
    }
    const folders = (chosen) => [...new Set([state.settings.default_project, ...(state.settings.workspaces || []).flatMap((space) => space.folders), chosen].filter(Boolean))].map((path) => [path, path]);
    const doing = {
      app: () => `<small>${escape(t("watchStepHelp_app"))}</small>`,
      channel: (row, index) => `<div class="watch-two">` + select(`do-${index}`, `do.${index}.to`, [["", t("watchAllChannels")], ...(view.options?.channels || []).map((one) => [one.id, one.name]), ...(row.to && !(view.options?.channels || []).some((one) => one.id === row.to) ? [[row.to, t("watchChannelGone")]] : [])], row.to || "", t("watchStep_channel")) +
        select(`do-${index}-after`, `do.${index}.after`, [0, 5, 15, 30, 60, 180].concat([0, 5, 15, 30, 60, 180].includes(Number(row.after || 0)) ? [] : [Number(row.after)]).map((minutes) => [minutes, minutes ? filled("watchIfNotSeen", { n: minutes }) : t("watchRightAway")]), row.after || 0, t("watchWhenTell")) + `</div>` +
        (row.to ? "" : `<small>${escape(t("watchAllChannelsHelp"))}</small>`) + (view.options?.channels.length ? "" : `<small>${escape(t("watchNoChannel"))} <button type="button" class="link-button" data-action="watch-channels">${escape(t("watchOpenChannels"))}</button></small>`),
      agent: (row, index) => `<textarea id="watch-do-${index}" data-watch="do.${index}.task" rows="3" aria-label="${escape(t("watchStep_agent"))}" placeholder="${escape(t("watchTaskHint"))}">${escape(row.task || "")}</textarea>` +
        `<div class="watch-two">` + field(`do-${index}-folder`, t("watchTaskFolder"), select(`do-${index}-folder`, `do.${index}.folder`, [["", t("temporaryFolder")], ...folders(row.folder)], row.folder || "")) +
        field(`do-${index}-mode`, t("permissions"), select(`do-${index}-mode`, `do.${index}.permission_mode`, [["default", t("askPermission")], ["plan", t("lookOnly")], ["acceptEdits", t("acceptEdits")], ["bypassPermissions", t("bypass")]], row.permission_mode || "default")) + `</div>` +
        modelField(`do-${index}-model`, `do.${index}.model`, row, [...new Set(state.models || [])].map((name) => [name, name])) + `<small>${escape(t("watchTaskHelp"))}</small>`,
      scheme: (row, index) => select(`do-${index}`, `do.${index}.scheme`, [["", "—"], ...(view.options?.schemes || []).map((one) => [one.id, one.name])], row.scheme || "", t("watchStep_scheme")) +
        `<textarea data-watch="do.${index}.task" id="watch-do-${index}-task" rows="2" aria-label="${escape(t("watchSchemeTask"))}" placeholder="${escape(t("watchSchemeTask"))}">${escape(row.task || "")}</textarea>`,
      shown: (row, index) => select(`do-${index}`, `do.${index}.action`, [["", "—"], ...(view.options?.actions || []).map((one) => [one.id, one.name])], row.action || "", t("watchStep_shown")) +
        `<small>${escape(t("watchStepHelp_shown"))}</small>`,
      post: (row, index) => input(`do-${index}`, `do.${index}.address`, row.address, `dir="ltr" placeholder="https://hooks.example.com/…" aria-label="${escape(t("watchAddress"))}"`) + `<small>${escape(t("watchStepHelp_post"))}</small>`,
    };

    /* How often, the quiet hours, the day's limits. */
    function further(one) {
      const low = view.options?.fastest?.[one.source.kind] ?? 5, rows = [...new Set([...EVERY, Number(one.every)])].filter((minutes) => minutes >= low).sort((a, b) => a - b);
      const often = (minutes) => (minutes === 1 ? t("watchEveryMinute") : minutes === 60 ? t("watchEveryHour") : minutes === 1440 ? t("watchEveryDay") : minutes % 1440 === 0 ? filled("watchEveryDays", { n: minutes / 1440 }) : minutes % 60 === 0 ? filled("watchEveryHours", { n: minutes / 60 }) : filled("watchEveryMinutes", { n: minutes }));
      const atOnce = one.source.kind === "folder" ? `<p class="watch-help">${escape(t("watchFolderOnce"))}</p>` : field("every", t("watchFactOften"), select("every", "every", rows.map((minutes) => [minutes, often(minutes)]), Math.max(low, one.every)));
      return `<section class="watch-step watch-further"><h4>${escape(t("watchFurther"))}</h4>${atOnce}` + check("quiet", "quiet.on", one.quiet.on, t("watchQuiet"), t("watchQuietHelp")) +
        (one.quiet.on ? `<div class="watch-hours"><input type="time" id="watch-quiet-from" data-watch="quiet.from" value="${escape(one.quiet.from)}" aria-label="${escape(t("watchQuietFrom"))}"><span aria-hidden="true">–</span>` +
          `<input type="time" id="watch-quiet-to" data-watch="quiet.to" value="${escape(one.quiet.to)}" aria-label="${escape(t("watchQuietTo"))}"></div>` : "") +
        `<div class="watch-two">${field("most-told", t("watchMostToldLabel"), input("most-told", "most.told", one.most.told, 'inputmode="numeric"'))}${field("most-model", t("watchMostModelLabel"), input("most-model", "most.model", one.most.model, 'inputmode="numeric"'))}</div></section>`;
    }

    /* What is typed goes to the form's own copy at once; true when it was another thing before. ----------------------- */
    function put(path, given) {
      const names = path.split("."), last = names.pop(), at = names.reduce((part, name) => (part[name] ??= {}), view.form), other = at[last] !== given;
      at[last] = given;
      return other;
    }
    function typed(event) {
      if (event.target.id === "watch-say") view.say = event.target.value;
      const path = isOpen() && view.form && event.target.dataset?.watch;
      if (!path) return;
      const other = put(path, event.target.type === "checkbox" ? event.target.checked : event.target.value);
      if (other && path.startsWith("source.")) view.tried = view.saving = null; // what was seen was of another source
      ahead();
      if (event.type === "change" && path.endsWith(".model")) { // chosen anew: of the connection in use
        put(path.replace(/model$/, "connection"), "now");
        event.target.closest(".setting-field").parentElement.querySelector(".connection-lost")?.remove();
      }
      if (event.type === "change" && (event.target.type === "checkbox" || event.target.matches("select")) && /(\.on|\.is)$/.test(path)) form();
    }
    document.addEventListener("input", typed);
    document.addEventListener("change", typed);
    document.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && !event.shiftKey && !event.isComposing && event.target.id === "watch-say") {
        event.preventDefault();
        return say();
      }
      if (event.key === "Enter" && isOpen() && view.form && event.target.closest?.(".watch-step") && event.target.matches("input:not([type=checkbox])")) {
        event.preventDefault(); // Enter in a source's field looks at it, never sends the form
        if (event.target.dataset.watch.startsWith("source.")) handle("watch-try", {});
      }
    });
    function given() {
      const one = JSON.parse(JSON.stringify(view.form));
      if (one.source.kind === "mcp") {
        try {
          one.source.args = one.source.argsText.trim() ? JSON.parse(one.source.argsText) : {};
        } catch {
          throw Object.assign(new Error(t("watchWrongArgs")), { wrong: { field: "args" } });
        }
      }
      if (!one.name.trim()) one.name = one.source.address?.replace(/^https?:\/\/([^/]+).*$/, "$1") || one.source.folder?.split(/[\\/]/).filter(Boolean).pop() || one.source.command || one.source.tool || "";
      return one;
    }
    /* What is typed is lost only at the user's word. */
    async function leave() {
      if (!view.form || JSON.stringify(view.form) === view.clean) return true;
      return ask({ title: t("settingsUnsavedTitle"), text: t("textUnsavedText"), yes: t("settingsDiscard") });
    }
    function drop() {
      view.form = view.tried = view.saving = view.words = null;
      $(".watch-making")?.remove();
    }
    /* What is wrong is said at its field. */
    function wrong(error) {
      const name = error.wrong?.field, node = name && (document.getElementById("watch-" + name) || document.getElementById(`watch-${name}-value`) || document.getElementById({ judge: "watch-judge-ask", kind: "watch-kind-page" }[name] || "") || $(`[data-watch-field="${name}"]`));
      if (node) FieldWrong.show(document.getElementById(`watch-${name}-value`) || node, error.message);
      else toast(error.message, true);
    }
    /* Looks at the source; true when something came. */
    async function look() {
      const being = view.form, asked = JSON.stringify(being.source);
      view.busy = "try";
      form();
      try {
        const one = given(), seen = await call("try", { id: one.id, source: one.source });
        if (view.form !== being || JSON.stringify(being.source) !== asked) {
          view.busy = ""; // the form was left, or asks about something else by now: what came is about neither
          if (view.form === being) form();
          return false;
        }
        view.tried = seen;
        // The form is given what the look found out: the feed of the site, the only value of an answer.
        const source = seen.source;
        if (source) {
          if (source.address && !source.address.includes("***")) being.source.address = source.address; // with a key in it, it stays as it was typed
          being.source.path = source.path ?? being.source.path;
        }
      } catch (error) {
        view.busy = "";
        if (view.form !== being) return false;
        view.tried = null;
        form();
        wrong(error);
        return false;
      }
      view.busy = "";
      form();
      return !view.tried.trouble;
    }
    async function save(anyway = false) {
      const old = find(view.form.id), same = old && JSON.stringify(old.source) === JSON.stringify({ ...old.source, ...Object.fromEntries(Object.keys(old.source).map((key) => [key, given().source[key]])) });
      if (!anyway && !same && !view.tried?.trial) {
        view.saving = true; // there is no sense in watching what cannot be read: looked at first
        if (!await look()) {
          form();
          $("#watch-tried")?.scrollIntoView({ block: "center" });
          return;
        }
      }
      try {
        const answer = await call("save", { watcher: given(), trial: view.tried?.trial || "" });
        drop();
        await show(answer.saved);
        $("#watch-title")?.focus({ preventScroll: true });
      } catch (error) {
        wrong(error);
      }
    }

    /* A watcher under the answer that set it up. ----------------------------------------------------------------------- */
    const cards = (message) => (message.watchers || []).map((id) => `<div class="watch-card" data-watch-card="${escape(id)}">${card(id)}</div>`).join("");
    const drawCard = (node) => { const html = card(node.dataset.watchCard); if (node._drawn !== html) node.innerHTML = node._drawn = html; };
    function card(id) {
      const row = find(id);
      if (!row) return view.data ? `<p class="watch-card-gone">${icon("eye-off")}${escape(t("watchGone"))}</p>` : "";
      const about = `data-id="${escape(row.id)}" aria-describedby="watch-card-${mine(row.id)}"`;
      return `<div class="watch-card-head"><span class="watch-tile">${kindIcon(row.source.kind)}</span><span class="watch-main"><strong id="watch-card-${mine(row.id)}"><bdi>${escape(row.name)}</bdi></strong><small>${escape(Way.dots(row.said.kind, row.said.every))}</small></span>${mark(row)}</div>` +
        `<dl class="watch-facts"><div><dt>${escape(t("watchCardNow"))}</dt><dd>${escape(row.state.trouble ? Way.text(row.state.why) : saw(row, row.state.last, row.state.down) || "—")}</dd></div>` +
        `<div><dt>${escape(t("watchCardWhen"))}</dt><dd>${escape(Way.text(row.said.when))}</dd></div><div><dt>${escape(t("watchCardDo"))}</dt><dd>${escape(Way.text(row.said.do))}</dd></div></dl>` +
        `<div class="watch-actions">${button("watch-open", "eye", "watchOpen", about, " small")}${button("watch-change", "edit", "watchEdit", about, " small")}` +
        button(row.paused ? "watch-resume" : "watch-pause", row.paused ? "play" : "pause", row.paused ? "watchResume" : "watchPause", about, " small") + `</div>`;
    }

    /* Buttons ----------------------------------------------------------------------------------------------------------- */
    async function handle(action, data) {
      if (!action.startsWith("watch-")) return false;
      const one = view.form, index = Number(data.index);
      switch (action) {
        case "watch-window": await open(); break;
        case "watch-open": await open(data.id); break;
        case "watch-change": if (await open(data.id) && find(data.id)) begin(find(data.id)); break;
        case "watch-show": if (!await leave()) break; drop(); await show(data.id); document.getElementById("watch-row-" + mine(data.id))?.focus({ preventScroll: true }); break;
        case "watch-new": if (await leave()) begin(null); break;
        case "watch-say": await say(); break;
        case "watch-understood": await call("understood"); draw(); break;
        case "watch-edit": begin(find(data.id)); break;
        case "watch-look": case "watch-pause": case "watch-resume": {
          await call(action.slice(6), { id: data.id });
          view.stamp = find(data.id)?.state.stamp || "";
          draw();
          break;
        }
        case "watch-remove":
          if (await ask({ title: filled("watchRemoveAsk", { name: find(data.id)?.name || "" }), text: t("watchRemoveText"), yes: t("watchRemove") })) {
            await call("remove", { id: data.id });
            view.open = view.data.watchers[0]?.id || "";
            if (view.open) await show(view.open);
            else draw();
          }
          break;
        case "watch-all": view.all = true; draw(); break;
        case "watch-chat": host.closeModal(); await openChat(data.id); break;
        case "watch-cancel": drop(); draw(); break;
        case "watch-try": view.saving = null; await look(); break;
        case "watch-save": await save(); break;
        case "watch-anyway": await save(true); break;
        case "watch-kind": {
          const usual = allowed(data.kind);
          one.source.kind = data.kind;
          one.when = one.when.filter((row) => usual.includes(row.is));
          if (!one.when.length) one.when = [{ is: usual[0], value: "" }];
          if (!one.id) one.every = USUAL[data.kind] || 30;
          view.tried = view.saving = null;
          form("watch-kind-" + mine(data.kind));
          break;
        }
        case "watch-value": one.source.path = data.path; await look(); break;
        case "watch-folder": {
          const picked = await rpc("workspace_folder", { title: t("watchFolder") }).catch(() => null);
          if (picked) put(data.to, picked);
          view.tried = null;
          form();
          break;
        }
        case "watch-match": one.match = data.match; form("watch-match-" + data.match); break;
        case "watch-when-add": one.when.push({ is: allowed(one.source.kind).find((name) => !one.when.some((row) => row.is === name)) || allowed(one.source.kind)[0], value: "" }); form(`watch-when-${one.when.length - 1}`); break;
        case "watch-when-remove": one.when.splice(index, 1); form("watch-when-add"); break;
        case "watch-do-add": one.do.push({ do: data.do, ...(data.do === "agent" ? { permission_mode: "default", folder: state.settings.default_project || "" } : {}) }); form(`watch-do-${one.do.length - 1}`); break;
        case "watch-do-remove": one.do.splice(index, 1); form("watch-do-up-0"); break;
        case "watch-do-up": case "watch-do-down": {
          const to = index + (action === "watch-do-up" ? -1 : 1);
          [one.do[index], one.do[to]] = [one.do[to], one.do[index]];
          form();
          (document.querySelector(`#${action}-${to}:not([disabled])`) || document.getElementById(`watch-do-${action === "watch-do-up" ? "down" : "up"}-${to}`))?.focus();
          break;
        }
        case "watch-settings": await openSettings("research"); break;
        case "watch-channels": await openSettings("notifications"); break;
        default: return false;
      }
      return true;
    }
    return { open, handle, update, told, link, cards, isOpen };
  } };
})();
