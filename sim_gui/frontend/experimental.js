/* Settings -> Experimental: things that are being tried out. Each has a section of its own here with
   a switch at its top, off as it comes; its settings show only while it is on. A new one adds its
   section to page() and, when it keeps something the usual fields do not, its lines to capture(). */
window.ExperimentalSettings = (function experimentalSettings() {
  "use strict";
  /* The scripts a reader may call their own. Each is shown in itself, so none needs a translation. */
  const SCRIPTS = [
    ["cyrillic", "Абв", "Українська, Русский, Български"],
    ["han", "汉字", "中文"],
    ["kana", "かな", "日本語"],
    ["hangul", "한글", "한국어"],
    ["arabic", "عربي", "العربية، فارسی، اردو"],
    ["hebrew", "אבג", "עברית"],
    ["devanagari", "अआइ", "हिन्दी, मराठी"],
    ["bengali", "অআই", "বাংলা"],
    ["thai", "กขค", "ไทย"],
    ["armenian", "Աբգ", "Հայերեն"],
    ["georgian", "აბგ", "ქართული"],
  ];

  return { create(host) {
    const { state, t, escape, icon, field, textArea, toggle, checks, phone, help } = host;
    /* Experiments that are a switch and, at most, a few usual fields under it. */
    const SWITCHES = ["compact_through_cache", "suggest_next", "answer_choices", "turn_facts", "strong_help", "scheme_team_mode", "task_queue", "task_board", "answer_check", "project_library", "phone_page", "web_render", "rule_of_two", "outside_frame", "locks_strict", "own_model_tools", "watchers", "point_edit"];
    const $ = (selector) => document.querySelector(selector);
    let guardMode = "fix"; // what the guard does once it is switched on again

    /* An experiment's frame: its name and what it is for, a switch, and its settings while it is on. */
    function experiment(name, glyph, title, help, on, body) {
      const inner = on ? body() : ""; // an experiment that is a switch and nothing else has no body
      return `<section class="experiment${on ? " on" : ""}" data-experiment="${name}">` +
        `<div class="setting-toggle experiment-head"><span><strong data-label>${icon(glyph)}${escape(t(title))}</strong><small data-help>${escape(t(help))}</small></span>` +
        `<input class="switch" type="checkbox" id="toggle-${name}" data-experiment-switch="${name}" ${on ? "checked" : ""} aria-label="${escape(t(title))}"></div>` +
        (inner ? `<div class="experiment-body">${inner}</div>` : "") + `</section>`;
    }

    /* Words in a script the reader does not use, in the model's answer; look-alike letters in its calls. */
    function scriptGuard(draft) {
      const mode = ["mark", "fix"].includes(draft.script_guard) ? draft.script_guard : "off";
      if (mode !== "off") guardMode = mode;
      const chosen = draft.script_guard_scripts || [];
      const option = (value) => `<option value="${value}" ${value === mode ? "selected" : ""}>${escape(t("scriptGuard_" + value))}</option>`;
      return experiment("script_guard", "globe", "scriptGuardTitle", "scriptGuardHelp", mode !== "off", () =>
        `<div class="setting-field"><label for="setting-script_guard"><span data-label>${escape(t("scriptGuardMode"))}</span></label>` +
        `<select id="setting-script_guard" data-script-guard-mode>${option("fix")}${option("mark")}</select>` +
        `<small data-help>${escape(t("scriptGuardModeHelp"))}</small></div>` +
        `<div class="setting-field"><label><span data-label>${escape(t("scriptGuardScripts"))}</span></label><div class="research-checks">` +
        SCRIPTS.map(([name, sample, languages]) =>
          `<label class="research-check"><input type="checkbox" data-script-own="${name}" ${chosen.includes(name) ? "checked" : ""}>` +
          `<span><strong>${escape(sample)}</strong><small>${escape(languages)}</small></span></label>`).join("") +
        `</div><small data-help>${escape(t("scriptGuardScriptsHelp"))}</small></div>` +
        textArea("script_guard_words", "scriptGuardWords", "scriptGuardWordsHelp", 3) +
        field("script_guard_way", "scriptGuardWay", "scriptGuardWayHelp",
          [["auto", t("scriptGuardWay_auto")], ["prefill", t("scriptGuardWay_prefill")], ["message", t("scriptGuardWay_message")]]));
    }

    /* A compaction's summary asked at the end of the chat's own last request, where the model server
       has the conversation in its cache; the usual way stays as the fallback. A switch and nothing else. */
    function cacheSummary(draft) {
      return experiment("compact_through_cache", "layers", "cacheSummaryTitle", "cacheSummaryHelp", !!draft.compact_through_cache, () => "");
    }

    /* At an answer's end: the user's next message suggested (Tab puts it in), and a choice as buttons. */
    function answerExtras(draft) {
      return experiment("suggest_next", "edit", "suggestNextTitle", "suggestNextHelp", !!draft.suggest_next, () => "") +
        experiment("answer_choices", "check", "answerChoicesTitle", "answerChoicesHelp", !!draft.answer_choices, () => "");
    }

    /* Under an answer, what the app itself recorded of its turn; the agent told of unchecked edits. */
    function turnFacts(draft) {
      return experiment("turn_facts", "check-circle", "honestTitle", "honestHelp", !!draft.turn_facts, () =>
        toggle("turn_facts_return", "honestReturn", "honestReturnHelp") + textArea("turn_facts_checks", "honestPatterns", "honestPatternsHelp", 3));
    }

    /* A stronger model asked for advice when the chat's own is stuck, within ceilings. */
    function strongHelp(draft) {
      return experiment("strong_help", "zap", "helpTitle", "helpHelp", !!draft.strong_help, () => help.settings(draft));
    }

    /* Schemes in the team mode: a leader, members that write to each other, and their helpers. */
    function schemeTeam(draft) {
      return experiment("scheme_team_mode", "layers", "schemeTeamTitle", "schemeTeamHelp", !!draft.scheme_team_mode, () => "");
    }

    /* Keys, tokens and passwords replaced by placeholders in what a model is sent and put back in
       what it answers: for models outside the local network, or for local ones too. */
    let maskMode = "cloud"; // which models, once it is switched on again
    function secretMask(draft) {
      const mode = ["cloud", "all"].includes(draft.secret_mask) ? draft.secret_mask : "off";
      if (mode !== "off") maskMode = mode;
      const option = (value) => `<option value="${value}" ${value === mode ? "selected" : ""}>${escape(t("secretMask_" + value))}</option>`;
      return experiment("secret_mask", "lock", "secretMaskTitle", "secretMaskHelp", mode !== "off", () =>
        `<div class="setting-field"><label for="setting-secret_mask"><span data-label>${escape(t("secretMaskMode"))}</span></label>` +
        `<select id="setting-secret_mask" data-secret-mask-mode>${option("cloud")}${option("all")}</select>` +
        `<small data-help>${escape(t("secretMaskModeHelp"))}</small></div>` +
        textArea("secret_mask_words", "secretMaskWords", "secretMaskWordsHelp", 3) +
        `<p class="settings-description">${escape(t("secretMaskToLocks"))} <button type="button" class="link-button" data-action="locks-secrets">${escape(t("lockTabSecrets"))}</button></p>`);
    }

    /* A call that would send something out, from a chat that read outside content and touched private
       data, asks first, full access or not: the chain a prompt injection needs. A switch and nothing else. */
    function ruleOfTwo(draft) {
      return experiment("rule_of_two", "shield", "ruleOfTwoTitle", "ruleOfTwoHelp", !!draft.rule_of_two, () => "") +
        // What a page, a search, an MCP server or a read file gives comes between marks: data, not instructions.
        experiment("outside_frame", "quote", "outsideFrameTitle", "outsideFrameHelp", !!draft.outside_frame, () => "") +
        // Closed files (Settings -> Locks) that commands cannot open either: programs that need them stop working.
        experiment("locks_strict", "lock", "lockStrictTitle", "lockStrictHelp", !!draft.locks_strict, () =>
          state.settings.locks_enabled ? "" : `<p class="settings-description">${escape(t("lockStrictNeeds"))}</p><button class="btn" data-action="settings-tab" data-tab="locks">${icon("lock")}${escape(t("lockStrictOpen"))}</button>`);
    }

    /* The agent says which models suit this computer and downloads one, asked on a card. */
    function ownTools(draft) {
      return experiment("own_model_tools", "cpu", "ownToolsTitle", "ownToolsHelp", !!draft.own_model_tools, () => "");
    }

    /* A page, a feed, a price, a folder looked at by plain code, day and night (watchers.js). */
    function watchers(draft) {
      return experiment("watchers", "eye", "watchersTitle", "watchersHelp", !!draft.watchers, () => "");
    }

    /* "Point" in the browser panel: places of a page marked and sent to the agent together. */
    function pointEdit(draft) {
      return experiment("point_edit", "cursor", "pointTitle", "pointAbout", !!draft.point_edit, () => "");
    }

    /* Tasks in the sidebar: the queue of tasks done one after another, and the board of chats. */
    function tasks(draft) {
      return experiment("task_queue", "list", "queueTitle", "queueHelp", !!draft.task_queue, () => "") +
        experiment("task_board", "board", "boardTitle", "boardHelp", !!draft.task_board, () => "");
    }

    /* A project's own commands run before a turn counts as finished; what fails goes back to the agent. */
    function answerCheck(draft) {
      return experiment("answer_check", "shield", "checkTitle", "checkHelp", !!draft.answer_check, () => checks.list(draft.answer_checks));
    }

    /* Documents of a project the agent answers from, naming the page; searched by words, by meaning, or both. */
    function library(draft) {
      const meaning = draft.library_mode === "meaning" || draft.library_mode === "both";
      return experiment("project_library", "books", "libraryTitle", "libraryHelp", !!draft.project_library, () =>
        field("library_mode", "libraryHow", "libraryHowHelp",
          [["words", t("libraryMode_words")], ["meaning", t("libraryMode_meaning")], ["both", t("libraryMode_both")]]) +
        (meaning ? `<div class="field-pair">${field("library_embed_url", "libraryEmbedUrl", "libraryEmbedUrlHelp")}` +
          `${field("library_embed_model", "libraryEmbedModel", "libraryEmbedModelHelp")}</div>` : ""));
    }

    /* A page for a phone on the local network: the address, the pairing code, the phones let in. */
    function phonePage(draft, indexing) {
      return experiment("phone_page", "phone", "mobileTitle", "mobileHelp", !!draft.phone_page, () => phone.body(indexing));
    }

    /* The agent's web requests may load a page in a hidden Chrome that runs its scripts (every request
       of the page checked like the agent's own). It works as it comes; only someone with their own
       server (Firecrawl's API: leanpage serve elsewhere, Firecrawl) opens "Advanced", which is open
       by itself once such a server is set. */
    function webRender(draft) {
      const own = !!(draft.web_render_url || draft.has_web_render_key);
      return experiment("web_render", "monitor", "renderTitle", "renderHelp", !!draft.web_render, () =>
        `<details class="settings-disclosure" data-render-more${own ? " open" : ""}><summary>${escape(t("renderMore"))}</summary>` +
        field("web_render_url", "renderUrl", "renderUrlHelp") +
        `<div class="setting-field"><label for="setting-web_render_key"><span data-label>${escape(t("renderKey"))}</span></label>` +
        `<input id="setting-web_render_key" type="password" data-setting="web_render_key" value="${escape(draft.web_render_key || "")}" autocomplete="new-password" spellcheck="false" placeholder="${escape(draft.has_web_render_key ? "•••••• " + t("renderKeySaved") : "")}">` +
        `<small data-help>${escape(t("renderKeyHelp"))}</small></div>` +
        (draft.has_web_render_key ? toggle("clear_web_render_key", "renderKeyClear") : "") + `</details>`);
    }

    function page(indexing = false) {
      const draft = state.settingsDraft;
      const part = (glyph, label) => `<h4 class="settings-subheading">${icon(glyph)}${escape(t(label))}</h4>`;
      return `<p class="settings-description">${escape(t("experimentalHelp"))}</p>` +
        part("chat", "expAnswers") + answerExtras(draft) + turnFacts(draft) + answerCheck(draft) + scriptGuard(draft) +
        part("shield", "expSafety") + secretMask(draft) + ruleOfTwo(draft) +
        part("list", "expTasks") + pointEdit(draft) + tasks(draft) + watchers(draft) + schemeTeam(draft) + phonePage(draft, indexing) +
        part("cpu", "expModels") + strongHelp(draft) + ownTools(draft) + cacheSummary(draft) + library(draft) + webRender(draft);
    }

    /* What the usual fields do not keep: each experiment's switch, and the guard's choices. */
    function capture() {
      const draft = state.settingsDraft, guard = $('[data-experiment-switch="script_guard"]');
      if (!draft || !guard) return;
      for (const name of SWITCHES) {
        const input = $(`[data-experiment-switch="${name}"]`);
        if (input) draft[name] = input.checked;
      }
      const mask = $('[data-experiment-switch="secret_mask"]'), which = $("[data-secret-mask-mode]");
      if (which) maskMode = which.value;
      if (mask) draft.secret_mask = mask.checked ? maskMode : "off";
      const mode = $("[data-script-guard-mode]");
      if (mode) guardMode = mode.value;
      draft.script_guard = guard.checked ? guardMode : "off";
      if ($("[data-script-own]")) {
        draft.script_guard_scripts = [...document.querySelectorAll("[data-script-own]:checked")].map((input) => input.dataset.scriptOwn);
      }
    }

    return { page, capture };
  } };
})();
