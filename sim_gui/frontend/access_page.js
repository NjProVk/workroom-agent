/* Settings -> Accessibility, and what it does to the page: how large letters are and how far lines stand apart, a font made
   to be read more easily, high contrast, colours for colour blindness, no animations, two sounds, the sides of the window and
   second keys under one hand. All of it lies over any theme, light or dark. */
window.AccessPage = {
  /* The fonts that come with the app, and how each language is written in them: whole, rough (every letter, but unevenly
     drawn), part, or (not named) not at all. */
  FONTS: [
    { id: "hyperlegible", name: "Atkinson Hyperlegible Next", letters: { de: "whole", en: "whole", es: "whole", fr: "whole", pl: "whole", pt: "whole", vi: "part" } },
    { id: "andika", name: "Andika", letters: { de: "whole", en: "whole", es: "whole", fr: "whole", pl: "whole", pt: "whole", ru: "whole", uk: "whole", vi: "whole" } },
    { id: "dyslexic", name: "OpenDyslexic", letters: { de: "whole", en: "whole", es: "whole", fr: "whole", pl: "whole", pt: "whole", ru: "rough", uk: "rough", vi: "whole" } },
  ],
  create(host) {
    "use strict";
    const { state, t, escape, icon, field, toggle, sizeField, access, signals, redraw, changed: again } = host;
    const $ = (selector) => document.querySelector(selector);
    const { FONTS } = window.AccessPage;

    /* On the page --------------------------------------------------------------------------------------------------- */
    // What the system asks for by itself: it needs no switch of the app's.
    const asks = { motion: matchMedia("(prefers-reduced-motion: reduce)"), contrast: matchMedia("(prefers-contrast: more)") };
    for (const ask of Object.values(asks)) ask.addEventListener("change", () => again());
    function look(settings) {
      const page = document.documentElement;
      const say = (name, value) => { if (value) page.dataset[name] = value; else delete page.dataset[name]; };
      say("motion", settings.less_motion || asks.motion.matches ? "less" : "");
      say("contrast", settings.high_contrast || asks.contrast.matches ? "high" : "");
      say("colors", settings.safe_colors ? "safe" : "");
      say("font", settings.reading_font);
      page.style.setProperty("--line-scale", (Number(settings.line_spacing) || 100) / 100);
      if (page.dataset.motion) for (const logo of document.querySelectorAll('img[src$="mark-animated.svg"]')) logo.src = "brand/mark.svg";
      access.sides(settings);
    }

    /* In the settings ------------------------------------------------------------------------------------------------- */
    // Tried on in the open window, before they are kept.
    const SEEN = ["ui_scale", "font_size", "line_spacing", "reading_font", "high_contrast", "safe_colors", "less_motion", ...access.SIDES];
    /* What the chosen font cannot write in the language of the interface, and the one that can. */
    function letters(draft) {
      const chosen = FONTS.find((font) => font.id === draft.reading_font), has = chosen?.letters[draft.language || "en"];
      if (!chosen || has === "whole") return "";
      const say = (key, font) => t(key).replaceAll("{font}", font.name);
      if (has === "rough") return say("readingFontRough", chosen);
      const other = FONTS.find((font) => font.letters[draft.language || "en"] === "whole");
      return say(has ? "readingFontPart" : "readingFontNone", chosen) + (other ? " " + say("readingFontTry", other) : "");
    }
    const heading = (name, glyph) => `<h4 class="settings-subheading">${icon(glyph)}${escape(t(name))}</h4>`;
    const sides = () => `<div class="setting-toggle"><span><strong data-label>${escape(t("leftHanded"))}</strong><small data-help>${escape(t("leftHandedHelp"))}</small></span>` +
      `<input class="switch" type="checkbox" id="left-handed" aria-label="${escape(t("leftHanded"))}"></div>` +
      `<div class="field-pair">` + field("sidebar_side", "sidebarSide", "sidebarSideHelp", access.choices()) + field("tab_close_side", "tabCloseSide", "", access.choices()) + `</div>` +
      `<div class="field-pair">` + field("split_side", "splitSide", "", access.choices()) + field("menu_side", "menuSide", "", access.choices(t("menuToLeft"), t("menuToRight"))) + `</div>` +
      `<p class="settings-description">${escape(t("leftHandedMouse"))}</p>`;
    const hands = () => field("one_hand_keys", "oneHandKeys", "oneHandHelp", [["", t("oneHandOff")], ["left", t("oneHandLeft")], ["right", t("oneHandRight")]]);
    function page(draft) {
      const note = letters(draft);
      return `<p class="settings-description">${escape(t("accessibilityHelp"))}</p>` +
        heading("accessReading", "book") +
        sizeField("ui_scale", "uiScale", "uiScaleHelp", 70, 200, 10, "%", 100) +
        sizeField("font_size", "fontSize", "fontSizeHelp", 10, 24, 1, "px", 15) +
        sizeField("line_spacing", "lineSpacing", "lineSpacingHelp", 80, 200, 10, "%", 100) +
        field("reading_font", "readingFont", "readingFontHelp", [["", t("readingFontUsual")], ...FONTS.map((font) => [font.id, font.name])]) +
        `<p class="font-note" id="reading-font-note" role="status"${note ? "" : " hidden"}>${icon("info")}<span>${escape(note)}</span></p>` +
        `<div class="setup-sample access-sample"><strong>${escape(t("setupSampleTitle"))}</strong><p>${escape(t("setupSample"))}</p></div>` +
        heading("accessLook", "sun") +
        toggle("high_contrast", "highContrast", "highContrastHelp") +
        toggle("safe_colors", "safeColors", "safeColorsHelp") +
        `<div class="access-signs" aria-hidden="true"><span class="added">+ ${escape(t("accessAdded"))}</span><span class="removed">− ${escape(t("accessRemoved"))}</span>` +
        `<span class="done">${icon("check")}${escape(t("done"))}</span><span class="failed">${icon("alert")}${escape(t("error"))}</span></div>` +
        toggle("less_motion", "lessMotion", "lessMotionHelp") +
        heading("accessSounds", "volume") + signals.section() +
        heading("accessHands", "keyboard") + sides() +
        hands() + `<button class="btn" data-action="settings-tab" data-tab="shortcuts">${icon("keyboard")}${escape(t("shortcuts"))}</button>`;
    }
    /* Settings -> Appearance, where the sizes used to be. */
    const link = () => `<div class="setup-again"><span>${escape(t("appearanceMoved"))}</span><button class="btn" data-action="settings-tab" data-tab="accessibility">${icon("access")}${escape(t("accessibility"))}</button></div>`;
    /* A field of the page was changed: the draft has it already. */
    function changed(target) {
      if (target.dataset.setting === "one_hand_keys" && $(".shortcut-field")) redraw();  // the keys stand beside the usual ones
      const note = $("#reading-font-note");
      if (!note || target.dataset.setting !== "reading_font") return;
      const text = letters(state.settingsDraft);
      note.hidden = !text;
      note.lastElementChild.textContent = text;
    }
    return { look, page, link, hands, changed, SEEN };
  },
};
