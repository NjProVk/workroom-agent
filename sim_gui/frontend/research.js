/* Deep research: its settings page (profiles and search services) and the profile list of the
   composer's Mode menu. A key typed here goes to Python and is stored protected; the page only
   learns whether one is stored. */
window.ResearchSettings = (function researchSettings() {
  "use strict";
  /* Ready forms for services people run or pay for; {query} and the other marks are filled in by the app. */
  const PRESETS = {
    searxng: { name: "SearXNG", url: "http://127.0.0.1:8080/search?q={query}&format=json&time_range={freshness}&language={lang}", kind: "json" },
    brave: { name: "Brave Search", url: "https://api.search.brave.com/res/v1/web/search?q={query}&count={count}&freshness={freshness}",
      headers: "X-Subscription-Token: {key}\nAccept: application/json", kind: "json", results: "web.results", freshness: "pd,pw,pm,py" },
    tavily: { name: "Tavily", url: "https://api.tavily.com/search", method: "POST", headers: "Authorization: Bearer {key}",
      body: '{"query": "{query}", "max_results": {count}}', kind: "json", results: "results" },
    google: { name: "Google", url: "https://www.googleapis.com/customsearch/v1?key={key}&cx=ENGINE_ID&q={query}&num={count}&dateRestrict={freshness}&hl={lang}",
      kind: "json", results: "items", link: "link", snippet: "snippet", freshness: "d1,w1,m1,y1" },
    kagi: { name: "Kagi", url: "https://kagi.com/api/v0/search?q={query}&limit={count}", headers: "Authorization: Bot {key}",
      kind: "json", results: "data", date: "published" },
    exa: { name: "Exa", url: "https://api.exa.ai/search", method: "POST", headers: "x-api-key: {key}",
      body: '{"query": "{query}", "numResults": {count}}', kind: "json", results: "results", snippet: "text|summary", date: "publishedDate" },
    own: { name: "", url: "https://example.com/search?q={query}" },
  };
  const LANGUAGES = ["en", "ru", "uk", "de", "fr", "es", "it", "pt", "pl", "cs", "nl", "sv", "tr", "ar", "fa", "he", "hi", "bn", "ur", "id", "vi", "th", "zh", "ja", "ko"];
  const PROFILE_KEYS = ["goal", "depth", "format", "template", "services", "sites", "blocked", "local_first", "language", "save_report", "brief", "notes"];
  const SERVICE_TEXT = ["method", "kind", "headers", "body", "results", "title", "link", "snippet", "date", "freshness", "lang", "rate"];

  return { create(host) {
    const { state, rpc, t, escape, icon, renderSettings, popover, closePopover, renderComposer, settingsModal, modeMenu, toast, panelEmpty,
      chatMode, chooseMode } = host;
    const $ = (selector) => document.querySelector(selector);
    const $$ = (selector) => [...document.querySelectorAll(selector)];
    const results = {};
    let testQuery = "";

    const catalog = () => state.settings.research_catalog || { services: [], profiles: [] };
    const builtin = (id) => catalog().profiles.find((row) => row.id === id);
    /* A built-in profile as the page shows it: its purpose is the app's own text until the user writes one. */
    const untouched = (row) => ({ ...row, goal: "", brief: row.brief !== false });
    const same = (a, b) => PROFILE_KEYS.every((key) => JSON.stringify(a[key] ?? "") === JSON.stringify(b[key] ?? ""));
    const lines = (text) => [...new Set(String(text || "").split(/[\n,]+/).map((row) => row.trim()).filter(Boolean))];
    const services = () => (state.settingsDraft.research_services ||= []);

    /* Every profile of a settings object: the built-in ones with the user's edits, then their own. */
    function list(settings = state.settingsDraft || state.settings) {
      const own = [...(settings.research_profiles || [])];
      const rows = catalog().profiles.map((base) => {
        const index = own.findIndex((row) => row.id === base.id);
        const edit = index >= 0 ? own.splice(index, 1)[0] : null;
        return { ...untouched(base), ...(edit || {}), builtin: true, edited: !!edit };
      });
      // The brief is on unless it was switched off: a profile saved before it existed has no value.
      return rows.concat(own.map((row) => ({ ...row, builtin: false }))).map((row) => ({ ...row, brief: row.brief !== false }));
    }
    const title = (row) => (row.builtin ? t("researchProfile_" + row.id) : row.name || t("researchProfileUnnamed"));
    function active(settings = state.settingsDraft || state.settings) {
      const rows = list(settings);
      return rows.find((row) => row.id === settings.research_profile) || rows[0] || { id: "general", builtin: true, services: [] };
    }

    /* A changed profile into the draft. A built-in one that is as it came is not kept at all. */
    function store(row) {
      const own = (state.settingsDraft.research_profiles ||= []);
      const index = own.findIndex((item) => item.id === row.id);
      const kept = Object.fromEntries(["id", "name", ...PROFILE_KEYS].map((key) => [key, row[key] ?? ""]));
      const base = builtin(row.id);
      if (base && same(kept, untouched(base))) {
        if (index >= 0) own.splice(index, 1);
      } else if (index >= 0) own[index] = kept;
      else own.push(kept);
    }

    const option = (value, label, chosen) => `<option value="${escape(value)}" ${value === chosen ? "selected" : ""}>${escape(label)}</option>`;
    const choice = (attribute, label, rows, value, help = "") =>
      `<div class="setting-field"><label>${escape(t(label))}</label><select ${attribute}>${rows.map(([key, text]) => option(key, text, value)).join("")}</select>${help ? `<small>${escape(t(help))}</small>` : ""}</div>`;
    const area = (attribute, label, value, help = "", rows = 2, placeholder = "") =>
      `<div class="setting-field"><label>${escape(t(label))}</label><textarea ${attribute} rows="${rows}" spellcheck="false" placeholder="${escape(placeholder)}">${escape(value || "")}</textarea>${help ? `<small>${escape(t(help))}</small>` : ""}</div>`;
    const flip = (attribute, label, help, on) =>
      `<div class="setting-toggle"><span><strong>${escape(t(label))}</strong><small>${escape(t(help))}</small></span><input class="switch" type="checkbox" ${attribute} ${on ? "checked" : ""} aria-label="${escape(t(label))}"></div>`;

    function profileCard(row) {
      const builtins = catalog().services;
      const depth = [["quick", t("researchDepth_quick")], ["normal", t("researchDepth_normal")], ["deep", t("researchDepth_deep")]];
      const format = [["short", t("researchFormat_short")], ["detailed", t("researchFormat_detailed")], ["table", t("researchFormat_table")], ["custom", t("researchFormat_custom")]];
      return `<section class="ext-card research-profile" data-rp-card="${escape(row.id)}">` +
        `<header>${icon("layers")}<strong>${escape(title(row))}</strong><span>${escape(t(row.builtin ? (row.edited ? "researchProfileEdited" : "researchProfileBuiltin") : "researchProfileOwn"))}</span>` +
        (row.builtin
          ? (row.edited ? `<button class="icon-button small" data-action="research-profile-remove" data-id="${escape(row.id)}" title="${escape(t("researchProfileReset"))}" aria-label="${escape(t("researchProfileReset"))}">${icon("refresh")}</button>` : "")
          : `<button class="icon-button small" data-action="research-profile-remove" data-id="${escape(row.id)}" title="${escape(t("researchProfileDelete"))}" aria-label="${escape(t("researchProfileDelete"))}">${icon("trash")}</button>`) +
        `</header>` +
        (row.builtin ? "" : `<div class="setting-field"><label>${escape(t("researchProfileName"))}</label><input data-rp="name" value="${escape(row.name || "")}" maxlength="60" autocomplete="off"></div>`) +
        area('data-rp="goal"', "researchGoal", row.goal, "researchGoalHelp", 3, row.builtin ? t("researchGoal_" + row.id) : t("researchGoalPlaceholder")) +
        `<div class="field-pair">${choice('data-rp="depth"', "researchDepth", depth, row.depth || "normal")}` +
        choice('data-rp="format"', "researchFormat", format, row.format || "short") + `</div>` +
        `<small class="research-depth-help">${escape(t("researchDepthHelp_" + (row.depth || "normal")))}</small>` +
        (row.format === "custom" ? area('data-rp="template"', "researchTemplate", row.template, "researchTemplateHelp", 5) : "") +
        `<div class="setting-field"><label>${escape(t("researchProfileServices"))}</label><div class="research-checks">` +
        builtins.map((service) => `<label class="research-check"><input type="checkbox" data-rp-service="${escape(service.id)}" ${(row.services || []).includes(service.id) ? "checked" : ""}><span><strong>${escape(service.name)}</strong><small>${escape(t("researchService_" + service.id))}</small></span></label>`).join("") +
        `</div><small>${escape(t("researchProfileServicesHelp"))}</small></div>` +
        `<div class="field-pair">${area('data-rp="sites"', "researchSites", (row.sites || []).join("\n"), "researchSitesHelp", 3, "docs.python.org")}` +
        area('data-rp="blocked"', "researchBlocked", (row.blocked || []).join("\n"), "researchBlockedHelp", 3, "pinterest.com") + `</div>` +
        choice('data-rp="language"', "researchLanguage", [["both", t("researchLanguage_both")], ["question", t("researchLanguage_question")]], row.language || "both") +
        flip('data-rp="brief"', "researchBriefUse", "researchBriefUseHelp", row.brief !== false) +
        flip('data-rp="local_first"', "researchLocalFirst", "researchLocalFirstHelp", row.local_first) +
        flip('data-rp="save_report"', "researchSaveReport", "researchSaveReportHelp", row.save_report) +
        area('data-rp="notes"', "researchNotes", row.notes, "researchNotesHelp", 3) +
        `</section>`;
    }

    function resultLine(result) {
      if (!result) return "";
      if (result.pending) return `<span class="ext-result"><span class="spinner"></span>${escape(t("externalTesting"))}</span>`;
      const found = (result.results || []).slice(0, 3).map((row) =>
        `<li><strong>${escape(row.title)}</strong><span>${escape(row.url)}</span></li>`).join("");
      return `<span class="ext-result ${result.ok ? "ok" : "error"}">${icon(result.ok ? "check" : "close")}` +
        `${escape(result.ok ? `${t("researchFound")}: ${result.results.length} · ${result.seconds} ${t("secondsShort")}` : result.error || t("externalFailed"))}</span>` +
        (found ? `<ul class="research-found">${found}</ul>` : "");
    }

    /* Languages by their names in the interface's own; a code that is not among them stays as it was written. */
    function languages(chosen) {
      const names = new Intl.DisplayNames([state.settings.language || "en"], { type: "language", fallback: "code" });
      const named = (code) => { try { return names.of(code); } catch { return code; } };
      return [["", t("researchServiceLangNone")], ...[...new Set([...LANGUAGES, chosen].filter(Boolean))].map((code) => [code, named(code)])];
    }

    function serviceCard(row, index) {
      const input = (key, label, value, attributes = "") =>
        `<div class="setting-field"><label for="rs-${key}-${index}">${escape(t(label))}</label><input id="rs-${key}-${index}" data-rs="${key}" data-index="${index}" value="${escape(value ?? "")}" autocomplete="off" spellcheck="false" ${attributes}></div>`;
      return `<section class="ext-card" data-rs-card="${escape(row.id)}">` +
        `<header>${icon("search")}<strong>${escape(row.name || t("researchServiceUnnamed"))}</strong><span>${escape(t(row.role === "special" ? "researchRole_special" : "researchRole_general"))}</span>` +
        `<button class="icon-button small" data-action="research-service-remove" data-index="${index}" title="${escape(t("researchServiceRemove"))}" aria-label="${escape(t("researchServiceRemove"))}">${icon("trash")}</button></header>` +
        `<div class="field-pair">${input("name", "researchServiceName", row.name, 'maxlength="60"')}` +
        choice(`data-rs="role" data-index="${index}"`, "researchRole", [["general", t("researchRole_general")], ["special", t("researchRole_special")]], row.role || "general") + `</div>` +
        input("url", "researchServiceUrl", row.url, 'placeholder="https://search.example.com/search?q={query}&format=json"') +
        `<small class="research-url-help">${escape(t("researchServiceUrlHelp"))}</small>` +
        `<div class="ext-test"><button class="btn" data-action="research-service-test" data-index="${index}">${icon("refresh")}${escape(t("researchTest"))}</button>${resultLine(results[row.id])}</div>` +
        `<div class="field-pair"><div class="setting-field"><label for="rs-api_key-${index}">${escape(t("apiKey"))}</label><input id="rs-api_key-${index}" type="password" data-rs="api_key" data-index="${index}" value="${escape(row.api_key || "")}" autocomplete="new-password" placeholder="${escape(t(row.has_key ? "keyStored" : "researchKeyOptional"))}"></div>` +
        input("about", "researchServiceAbout", row.about, `maxlength="300" placeholder="${escape(t("researchServiceAboutPlaceholder"))}"`) + `</div>` +
        (row.has_key ? `<span class="ext-clear"><input type="checkbox" data-rs="clear_key" data-index="${index}" ${row.clear_key ? "checked" : ""} aria-label="${escape(t("clearKey"))}"> ${escape(t("clearKey"))}</span>` : "") +
        `<details class="settings-disclosure" ${row.open ? "open" : ""} data-rs-more="${index}"><summary>${icon("sliders")}${escape(t("researchServiceMore"))}</summary>` +
        `<div class="field-pair">${choice(`data-rs="method" data-index="${index}"`, "researchServiceMethod", [["GET", "GET"], ["POST", "POST"]], row.method || "GET")}` +
        choice(`data-rs="kind" data-index="${index}"`, "researchServiceKind", [["auto", t("researchKind_auto")], ["json", "JSON"], ["html", t("researchKind_html")], ["feed", "Atom / RSS"]], row.kind || "auto") + `</div>` +
        area(`data-rs="headers" data-index="${index}"`, "researchServiceHeaders", row.headers, "researchServiceHeadersHelp", 2, "Authorization: Bearer {key}") +
        (row.method === "POST" ? area(`data-rs="body" data-index="${index}"`, "researchServiceBody", row.body, "researchServiceBodyHelp", 2, '{"query": "{query}", "max_results": {count}}') : "") +
        `<div class="field-pair">${input("results", "researchServiceResults", row.results, 'placeholder="results"')}${input("title", "researchServiceTitle", row.title, 'placeholder="title"')}</div>` +
        `<div class="field-pair">${input("link", "researchServiceLink", row.link, 'placeholder="url"')}${input("snippet", "researchServiceSnippet", row.snippet, 'placeholder="content"')}</div>` +
        `<small class="research-url-help">${escape(t("researchServiceFieldsHelp"))}</small>` +
        `<div class="field-pair">${input("date", "researchServiceDate", row.date, 'placeholder="publishedDate"')}${input("freshness", "researchServiceFreshness", row.freshness, 'placeholder="day,week,month,year"')}</div>` +
        `<div class="field-pair">${choice(`data-rs="lang" data-index="${index}"`, "researchServiceLang", languages(row.lang), row.lang || "")}${input("rate", "researchServiceRate", row.rate ?? 30, 'type="number" min="1" max="600"')}</div>` +
        `</details>` +
        `<div class="setting-toggle"><span><strong>${escape(t("researchServiceEnabled"))}</strong></span><input class="switch" type="checkbox" data-rs="enabled" data-index="${index}" ${row.enabled === false ? "" : "checked"} aria-label="${escape(t("researchServiceEnabled"))}"></div>` +
        `</section>`;
    }

    function page(toggle) {
      const rows = list();
      const current = active();
      const chips = rows.map((row) =>
        `<button class="preset-chip small ${row.id === current.id ? "active" : ""}" aria-pressed="${row.id === current.id}" data-action="research-profile" data-id="${escape(row.id)}">${escape(title(row))}</button>`).join("");
      return `<div data-research-page><p class="settings-description">${escape(t("researchDescription"))}</p>` +
        toggle("deep_research", "research", "researchHelp") +
        `<h4 class="settings-subheading">${escape(t("researchProfiles"))}</h4>` +
        `<p class="settings-description">${escape(t("researchProfilesHelp"))}</p>` +
        `<div class="research-chips">${chips}<button class="preset-chip small" data-action="research-profile-add">${icon("plus")}${escape(t("researchProfileAdd"))}</button></div>` +
        profileCard(current) +
        `<h4 class="settings-subheading">${escape(t("researchServices"))}</h4>` +
        `<p class="settings-description">${escape(t("researchServicesHelp"))}</p>` +
        `<div class="setting-field"><label for="research-test-query">${escape(t("researchTestQuery"))}</label><input id="research-test-query" value="${escape(testQuery)}" placeholder="open source" autocomplete="off" spellcheck="false"></div>` +
        `<div class="research-builtin">${catalog().services.map((service) =>
          `<div class="research-builtin-row"><span><strong>${escape(service.name)}</strong><small>${escape(t("researchService_" + service.id))}</small>${resultLine(results[service.id])}</span>` +
          `<button class="btn" data-action="research-service-test" data-builtin="${escape(service.id)}">${icon("refresh")}${escape(t("researchTest"))}</button></div>`).join("")}</div>` +
        `<div class="ext-list">${services().map(serviceCard).join("")}</div>` +
        `<div class="ext-add"><span>${escape(t("researchServiceAdd"))}</span>` +
        Object.entries(PRESETS).map(([name, preset]) => `<button class="btn" data-action="research-service-add" data-preset="${name}">${icon("plus")}${escape(preset.name || t("researchServiceOwn"))}</button>`).join("") +
        `</div></div>`;
    }

    /* The page's fields into the draft, before a redraw or Save. */
    function capture() {
      if (!state.settingsDraft || !$("[data-research-page]")) return;
      const card = $("[data-rp-card]");
      if (card) {
        const row = { ...active() };
        for (const element of card.querySelectorAll("[data-rp]")) {
          const key = element.dataset.rp;
          row[key] = element.type === "checkbox" ? element.checked : key === "sites" || key === "blocked" ? lines(element.value) : element.value;
        }
        // The order they had stays: the first general one answers by default.
        const checked = [...card.querySelectorAll("[data-rp-service]:checked")].map((element) => element.dataset.rpService);
        row.services = (row.services || []).filter((name) => checked.includes(name)).concat(checked.filter((name) => !(row.services || []).includes(name)));
        store(row);
      }
      for (const element of $$("[data-rs]")) {
        const row = services()[Number(element.dataset.index)];
        if (row) row[element.dataset.rs] = element.type === "checkbox" ? element.checked : element.value;
      }
      for (const element of $$("[data-rs-more]")) {
        const row = services()[Number(element.dataset.rsMore)];
        if (row) row.open = element.open;
      }
      if ($("#research-test-query")) testQuery = $("#research-test-query").value;
    }

    /* A choice that shows or hides other fields. A body makes a request a POST (services/research.py),
       so a GET has none; what was written there is back with POST. */
    const bodies = {};
    document.addEventListener("change", ({ target }) => {
      const { rs, rp, index } = target.dataset || {};
      if (!state.settingsDraft || !(rs === "method" || rp === "format" || rp === "depth")) return;
      capture();
      const row = rs && services()[Number(index)];
      if (row && row.method === "GET") [bodies[row.id], row.body] = [row.body, ""];
      else if (row) row.body ||= bodies[row.id] || "";
      renderSettings();
    });

    /* The Mode menu's list of profiles: chosen there, a profile applies from the next message. */
    function menu(anchor = $("#mode-button")) {
      const current = active({ ...state.settings, ...chatMode() });
      popover(anchor, `<div class="prompt-menu research-menu"><button class="menu-item menu-back" data-action="mode-menu">${icon("arrow-left")}<span>${escape(t("back"))}</span></button>` +
        `<div class="menu-label">${escape(t("researchProfiles"))}</div>` +
        list(state.settings).map((row) =>
          `<button class="menu-item ${row.id === current.id ? "selected" : ""}" data-action="research-profile-pick" data-id="${escape(row.id)}">${icon("layers")}<span>${escape(title(row))}<small>${escape(t("researchDepth_" + (row.depth || "normal")))}</small></span>${row.id === current.id ? icon("check") : ""}</button>`).join("") +
        `<div class="menu-separator"></div><button class="menu-item" data-action="research-manage">${icon("settings")}<span>${escape(t("researchManage"))}</span></button></div>`);
    }

    /* The research brief in the chat: how the agent understood the question and what it will find
       out, shown before it searches. The user starts it as it is, picks another depth or writes
       what to change; the search does not work until they answer. */
    function brief(target, question) {
      const data = question.brief || {};
      const profile = data.profile || {};
      const name = profile.builtin ? t("researchProfile_" + profile.id) : profile.name || "";
      const part = (label, html) => `<section class="brief-part"><h4>${escape(t(label))}</h4>${html}</section>`;
      const sites = (data.sites || []).length ? `${t("researchBriefSites")}: ${data.sites.join(", ")}` : "";
      const where = [(data.services || []).join(", "), sites].filter(Boolean).join(" · ");
      const depth = ["quick", "normal", "deep"].includes(data.depth) ? data.depth : "normal";
      target.innerHTML =
        `<div class="question-header">${icon("search")}${escape(t("researchBrief"))}${name ? `<span class="question-agent">${icon("layers")}${escape(name)}</span>` : ""}</div>` +
        `<div class="question-body brief"><p class="brief-question">${escape(data.question || "")}</p>` +
        part("researchBriefPlan", `<ol>${(data.subquestions || []).map((row) => `<li>${escape(row)}</li>`).join("")}</ol>`) +
        ((data.queries || []).length ? part("researchBriefQueries", `<div class="brief-queries">${data.queries.map((row) => `<code>${escape(row)}</code>`).join("")}</div>`) : "") +
        (data.assumptions ? part("researchBriefAssume", `<p>${escape(data.assumptions)}</p>`) : "") +
        (where ? part("researchBriefWhere", `<p>${escape(where)}</p>`) : "") +
        part("researchDepth", `<div class="brief-depths" role="radiogroup" aria-label="${escape(t("researchDepth"))}">` +
          ["quick", "normal", "deep"].map((key) =>
            `<button class="preset-chip small ${key === depth ? "active" : ""}" data-action="research-brief-depth" data-depth="${key}" role="radio" aria-checked="${key === depth}">${escape(t("researchDepth_" + key))}</button>`).join("") +
          `</div><small class="brief-depth-help">${escape(t("researchDepthHelp_" + depth))}</small>`) +
        `</div>` + (question.deadline ? `<p class="question-deadline">${icon("clock")}<span></span></p>` : "") +
        `<div class="question-actions"><input class="question-input" id="research-brief-change" placeholder="${escape(t("researchBriefChange"))}" autocomplete="off">` +
        `<button class="btn primary" data-action="research-brief-answer">${escape(t("researchBriefStart"))}${icon("arrow-right")}</button></div>`;
    }

    /* The Sources tab of the side panel: what the open chat's research read, noted and asked. Each
       page says whether it was read, whether the answers name it and how its quotes held up. */
    const drawn = { id: "", version: -1, data: null };
    const counts = () => state.current?.research || {};
    const hasSources = () => !!(counts().pages || counts().notes || counts().queries);
    /* The panel shows another chat's sources, or fewer than there are now. */
    const sourcesStale = () => drawn.id !== state.current?.id || drawn.version !== counts().version;

    function sourcesMarkup(data) {
      const mark = (kind, text) => `<em class="source-mark ${kind}">${escape(text)}</em>`;
      const name = (row) => row.title || row.site || row.url;
      const pages = data.pages.map((row) =>
        `<li class="source-row${row.read ? "" : " unread"}"><a class="source-title" href="${escape(row.url)}" title="${escape(row.url)}">${escape(name(row))}</a>` +
        `<small class="source-site">${escape(row.site)}${row.date ? " · " + escape(row.date) : ""}</small><span class="source-marks">` +
        mark(row.read ? "read" : "unread", t(row.read ? "researchSourceRead" : "researchSourceUnread")) +
        (row.cited ? mark("cited", t("researchSourceCited")) : "") +
        (row.notes ? mark("notes", `${t("researchSourceNotes")}: ${row.notes}`) : "") +
        (row.checked ? mark("ok", `✓ ${row.checked}`) : "") + (row.failed ? mark("bad", `✗ ${row.failed}`) : "") + `</span></li>`).join("");
      const quote = { true: ["ok", "researchQuoteChecked"], false: ["bad", "researchQuoteMissing"] };
      const notes = data.notes.map((row) => {
        const [kind, words] = quote[String(row.checked)] || ["none", "researchQuoteNone"];
        return `<li class="source-note"><p>${escape(row.fact)}</p>` +
          (row.quote ? `<blockquote>${escape(row.quote)}</blockquote>` : "") +
          `<small>${row.url ? `<a href="${escape(row.url)}" title="${escape(row.url)}">${escape(row.title || row.url)}</a>` : ""}${mark(kind, t(words))}</small></li>`;
      }).join("");
      const queries = data.queries.map((row) =>
        `<li><code>${escape(row.query)}</code><small>${escape(row.service)} · ${row.found}</small></li>`).join("");
      const group = (title, count, body, tag, open) => count
        ? `<details class="source-group"${open ? " open" : ""}><summary>${escape(t(title))}<span class="count-badge">${count}</span></summary><${tag}>${body}</${tag}></details>` : "";
      return `<div class="sources-panel"><div class="sources-actions">` +
        `<button class="btn" data-action="research-sources-copy">${icon("copy")}${escape(t("researchSourcesCopy"))}</button>` +
        `<button class="btn" data-action="research-sources-export">${icon("export")}${escape(t("researchSourcesExport"))}</button></div>` +
        (data.pages.length ? `<ol class="source-list">${pages}</ol>` : "") +
        group("researchSourceNotes", data.notes.length, notes, "ol", data.notes.length <= 6) +
        group("researchSourceQueries", data.queries.length, queries, "ul", false) + `</div>`;
    }

    async function sources(target) {
      const session = state.current;
      if (!session || !hasSources()) {
        target._markup = null;
        target.innerHTML = panelEmpty("search", t("researchSources"), t("researchSourcesEmpty"));
        return;
      }
      const version = counts().version;
      if (sourcesStale() || !drawn.data) {
        if (drawn.id !== session.id) {
          target._markup = null;
          target.innerHTML = `<div class="sidebar-empty">${escape(t("loading"))}</div>`;
        }
        let data;
        try {
          data = await rpc("research_sources", { id: session.id });
        } catch (error) {
          target.innerHTML = panelEmpty("search", t("researchSources"), error.message);
          return;
        }
        if (state.current?.id !== session.id) return;
        Object.assign(drawn, { id: session.id, version, data });
      }
      // What is open stays open when the list grows under it.
      const open = [...target.querySelectorAll(".source-group")].map((node) => node.open);
      target._markup = null;
      target.innerHTML = sourcesMarkup(drawn.data);
      if (open.length) target.querySelectorAll(".source-group").forEach((node, index) => { if (index in open) node.open = open[index]; });
    }

    async function handle(action, data) {
      if (!action.startsWith("research-")) return false;
      switch (action) {
        case "research-sources-copy":
          if (drawn.data) {
            await rpc("copy", { text: drawn.data.markdown });
            toast(t("copied"));
          }
          return true;
        case "research-sources-export": {
          const saved = await rpc("research_export", { id: state.current.id });
          if (saved) toast(t("researchSourcesSaved"));
          return true;
        }
        case "research-brief-depth":
          for (const chip of $$(".brief-depths .preset-chip")) {
            chip.classList.toggle("active", chip.dataset.depth === data.depth);
            chip.setAttribute("aria-checked", String(chip.dataset.depth === data.depth));
          }
          if ($(".brief-depth-help")) $(".brief-depth-help").textContent = t("researchDepthHelp_" + data.depth);
          return true;
        case "research-brief-answer": {
          const question = state.current?.question;
          if (!question?.brief) return true;
          const text = $("#research-brief-change")?.value.trim() || "";
          const depth = $(".brief-depths .preset-chip.active")?.dataset.depth || question.brief.depth;
          await rpc("answer", { id: state.current.id, question_id: question.id, value: JSON.stringify({ brief: text ? "edit" : "start", depth, text }) });
          return true;
        }
        case "research-profile-menu":
          menu();
          return true;
        case "research-profile-pick":
          await chooseMode({ research_profile: data.id });
          renderComposer();
          modeMenu();
          return true;
        case "research-manage":
          closePopover();
          await settingsModal("research");
          return true;
      }
      if (!state.settingsDraft) return false;
      capture();
      const draft = state.settingsDraft;
      const rows = services();
      switch (action) {
        case "research-profile":
          draft.research_profile = data.id;
          break;
        case "research-profile-add": {
          const id = "p-" + Math.random().toString(36).slice(2, 12);
          const base = active();
          let name = t("researchProfileNew"), number = 2;
          while (list().some((row) => title(row).toLowerCase() === name.toLowerCase())) name = `${t("researchProfileNew")} ${number++}`;
          (draft.research_profiles ||= []).push({ ...Object.fromEntries(PROFILE_KEYS.map((key) => [key, base[key] ?? ""])), id, name });
          draft.research_profile = id;
          break;
        }
        case "research-profile-remove":
          draft.research_profiles = (draft.research_profiles || []).filter((row) => row.id !== data.id);
          if (!builtin(data.id)) draft.research_profile = "general";
          break;
        case "research-service-add": {
          const preset = PRESETS[data.preset] || PRESETS.own;
          const base = preset.name || t("researchServiceOwn");
          let name = base, number = 2;
          const taken = () => rows.some((row) => row.name.toLowerCase() === name.toLowerCase()) || catalog().services.some((row) => row.name.toLowerCase() === name.toLowerCase());
          while (taken()) name = `${base} ${number++}`;
          rows.push({ id: "s-" + Math.random().toString(36).slice(2, 12), about: "", role: "general", enabled: true, rate: 30,
            ...Object.fromEntries(SERVICE_TEXT.map((key) => [key, ""])), method: "GET", kind: "auto", ...preset, name });
          break;
        }
        case "research-service-remove":
          rows.splice(Number(data.index), 1);
          break;
        case "research-service-test": {
          const row = data.builtin ? { builtin: data.builtin } : { ...rows[Number(data.index)] };
          const key = data.builtin || row.id;
          results[key] = { pending: true };
          renderSettings();
          try {
            results[key] = await rpc("research_test", { service: row, query: testQuery });
          } catch (error) {
            results[key] = { ok: false, error: error.message };
          }
          if (state.settingsTab === "research" && state.settingsDraft) {
            capture();
            renderSettings();
          }
          return true;
        }
        default:
          return false;
      }
      renderSettings();
      return true;
    }

    return { page, capture, handle, menu, active, title, brief, sources, hasSources, sourcesStale, sourceCount: () => counts().pages || 0 };
  } };
})();
