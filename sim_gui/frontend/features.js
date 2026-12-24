/* Features of the app that are a switch and a few settings under it, each drawn by the page of Settings it stands on:
   its name and what it is for, the switch, and the settings while it is on. captureSettings takes from here what the
   usual fields do not keep. */
window.Features = (function features() {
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
    const { state, t, escape, icon, field, textArea, toggle, phone, help } = host;
    const $ = (selector) => document.querySelector(selector);
    let guardMode = "fix"; // what the guard does once it is switched on again

    /* A feature's frame: its name and what it is for, a switch, and its settings while it is on. */
    function frame(name, glyph, title, help, on, body) {
      const inner = on ? body() : ""; // one that is a switch and nothing else has no body
      return `<section class="feature${on ? " on" : ""}" data-feature="${name}">` +
        `<div class="setting-toggle feature-head"><span><strong data-label>${icon(glyph)}${escape(t(title))}</strong><small data-help>${escape(t(help))}</small></span>` +
        `<input class="switch" type="checkbox" id="toggle-${name}" data-feature-switch="${name}" ${on ? "checked" : ""} aria-label="${escape(t(title))}"></div>` +
        (inner ? `<div class="feature-body">${inner}</div>` : "") + `</section>`;
    }

    /* Words in a script the reader does not use, in the model's answer; look-alike letters in its calls. */
    function scriptGuard(draft) {
      const mode = ["mark", "fix"].includes(draft.script_guard) ? draft.script_guard : "off";
      if (mode !== "off") guardMode = mode;
      const chosen = draft.script_guard_scripts || [];
      const option = (value) => `<option value="${value}" ${value === mode ? "selected" : ""}>${escape(t("scriptGuard_" + value))}</option>`;
      return frame("script_guard", "globe", "scriptGuardTitle", "scriptGuardHelp", mode !== "off", () =>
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

    /* Under an answer, what the app itself recorded of its turn; the agent told of unchecked edits. */
    function turnFacts(draft) {
      return frame("turn_facts", "check-circle", "honestTitle", "honestHelp", !!draft.turn_facts, () =>
        toggle("turn_facts_return", "honestReturn", "honestReturnHelp") + textArea("turn_facts_checks", "honestPatterns", "honestPatternsHelp", 3));
    }

    /* A stronger model asked for advice when the chat's own is stuck, within ceilings. */
    function strongHelp(draft) {
      return frame("strong_help", "zap", "helpTitle", "helpHelp", !!draft.strong_help, () => help.settings(draft));
    }

    /* Documents of a project the agent answers from, naming the page; searched by words, by meaning, or both. */
    function library(draft) {
      const meaning = draft.library_mode === "meaning" || draft.library_mode === "both";
      return frame("project_library", "books", "libraryTitle", "libraryHelp", !!draft.project_library, () =>
        field("library_mode", "libraryHow", "libraryHowHelp",
          [["words", t("libraryMode_words")], ["meaning", t("libraryMode_meaning")], ["both", t("libraryMode_both")]]) +
        (meaning ? `<div class="field-pair">${field("library_embed_url", "libraryEmbedUrl", "libraryEmbedUrlHelp")}` +
          `${field("library_embed_model", "libraryEmbedModel", "libraryEmbedModelHelp")}</div>` : ""));
    }

    /* A page for a phone on the local network: the address, the pairing code, the phones let in. */
    function phonePage(draft, indexing) {
      return frame("phone_page", "phone", "mobileTitle", "mobileHelp", !!draft.phone_page, () => phone.body(indexing));
    }

    /* The agent's web requests may load a page in a hidden Chrome that runs its scripts (every request
       of the page checked like the agent's own). It works as it comes; only someone with their own
       server (Firecrawl's API: leanpage serve elsewhere, Firecrawl) opens "Advanced", which is open
       by itself once such a server is set. */
    function webRender(draft) {
      const own = !!(draft.web_render_url || draft.has_web_render_key);
      return frame("web_render", "monitor", "renderTitle", "renderHelp", !!draft.web_render, () =>
        `<details class="settings-disclosure" data-render-more${own ? " open" : ""}><summary>${escape(t("renderMore"))}</summary>` +
        field("web_render_url", "renderUrl", "renderUrlHelp") +
        `<div class="setting-field"><label for="setting-web_render_key"><span data-label>${escape(t("renderKey"))}</span></label>` +
        `<input id="setting-web_render_key" type="password" data-setting="web_render_key" value="${escape(draft.web_render_key || "")}" autocomplete="new-password" spellcheck="false" placeholder="${escape(draft.has_web_render_key ? "•••••• " + t("renderKeySaved") : "")}">` +
        `<small data-help>${escape(t("renderKeyHelp"))}</small></div>` +
        (draft.has_web_render_key ? toggle("clear_web_render_key", "renderKeyClear") : "") + `</details>`);
    }

    /* What the usual fields do not keep: the switches of the page that is open, and the guard's choices. */
    function capture() {
      const draft = state.settingsDraft;
      if (!draft) return;
      for (const input of document.querySelectorAll("[data-feature-switch]"))
        if (input.dataset.featureSwitch !== "script_guard") draft[input.dataset.featureSwitch] = input.checked;
      const guard = $('[data-feature-switch="script_guard"]'), mode = $("[data-script-guard-mode]");
      if (mode) guardMode = mode.value;
      if (guard) draft.script_guard = guard.checked ? guardMode : "off";
      if ($("[data-script-own]")) {
        draft.script_guard_scripts = [...document.querySelectorAll("[data-script-own]:checked")].map((input) => input.dataset.scriptOwn);
      }
    }

    return { frame, scriptGuard, turnFacts, strongHelp, library, phonePage, webRender, capture };
  } };
})();
