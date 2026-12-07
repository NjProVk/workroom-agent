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
    const { state, t, escape, icon, field, textArea } = host;
    const $ = (selector) => document.querySelector(selector);
    let guardMode = "fix"; // what the guard does once it is switched on again

    /* An experiment's frame: its name and what it is for, a switch, and its settings while it is on. */
    function experiment(name, glyph, title, help, on, body) {
      return `<section class="experiment${on ? " on" : ""}" data-experiment="${name}">` +
        `<div class="setting-toggle experiment-head"><span><strong data-label>${icon(glyph)}${escape(t(title))}</strong><small data-help>${escape(t(help))}</small></span>` +
        `<input class="switch" type="checkbox" id="toggle-${name}" data-experiment-switch="${name}" ${on ? "checked" : ""} aria-label="${escape(t(title))}"></div>` +
        (on ? `<div class="experiment-body">${body()}</div>` : "") + `</section>`;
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

    function page() {
      return `<p class="settings-description">${escape(t("experimentalHelp"))}</p>` + scriptGuard(state.settingsDraft);
    }

    /* What the usual fields do not keep: each experiment's switch, and the guard's choices. */
    function capture() {
      const draft = state.settingsDraft, guard = $('[data-experiment-switch="script_guard"]');
      if (!draft || !guard) return;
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
