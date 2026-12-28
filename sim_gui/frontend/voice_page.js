/* Settings -> Voice: speaking instead of typing (voice.js) and answers read aloud (speech.js). Choosing a kind
   of server puts its usual address in, a voice of the system is chosen from those installed, and both can be
   tried with what is on the page before it is saved. */
window.VoicePage = (function voicePage() {
  "use strict";
  const HEARS = { whispercpp: "http://127.0.0.1:8178/inference", openai: "http://127.0.0.1:8000/v1/audio/transcriptions" };
  const SPEAKS = "http://127.0.0.1:8880/v1/audio/speech";
  // The languages a recognition model knows well; one written into the settings by hand stays in the list.
  const LANGUAGES = ["ar", "bg", "cs", "da", "de", "el", "en", "es", "fa", "fi", "fr", "he", "hi", "hu", "id", "it", "ja", "kk", "ko",
    "nl", "no", "pl", "pt", "ro", "ru", "sk", "sr", "sv", "th", "tr", "uk", "ur", "vi", "zh"];

  return { create(host) {
    const { state, t, escape, icon, voice, speech, field, toggle, more, capture, redraw } = host;
    const voiceOf = {}; // the voice chosen for each engine: one's names mean nothing to the other
    const said = { voice: null, speech: null }; // what the last check of each came to: { text, kind }

    function languages(chosen) {
      let names;
      try { names = new Intl.DisplayNames([state.settings.language || "en"], { type: "language" }); } catch { /* the codes then */ }
      const called = (code) => { const name = names?.of(code) || code; return name[0].toUpperCase() + name.slice(1); };
      const rows = LANGUAGES.map((code) => [code, called(code)]).sort((a, b) => a[1].localeCompare(b[1], state.settings.language || "en"));
      return [["auto", t("voiceLanguageAuto")], ...(chosen && chosen !== "auto" && !LANGUAGES.includes(chosen) ? [[chosen, chosen]] : []), ...rows];
    }
    function voices(chosen) {
      const names = speech.voices().map((row) => row.name);
      return [["", t("speechVoiceAuto")], ...(chosen && !names.includes(chosen) ? [[chosen, chosen]] : []), ...names.map((name) => [name, name])];
    }
    const check = (what, glyph, label) => `<div class="connection-check"><button class="btn" data-action="${what}-check" id="${what}-check">${icon(glyph)}<span>${escape(t(label))}</span></button>` +
      `<div class="connection-result ${said[what]?.kind || ""}" id="${what}-check-result" role="status">${escape(said[what]?.text || "")}</div></div>`;

    function page(indexing) {
      const draft = state.settingsDraft, server = indexing || draft.speech_engine === "server", openai = indexing || draft.voice_api === "openai";
      if (!indexing && !document.getElementById("voice-check")) said.voice = said.speech = null; // opened anew
      return `<p class="settings-description">${escape(t("voiceDescription"))}</p>` +
        more("voice-start", "voiceStartTitle", `<p class="settings-description">${escape(t("voiceStartHelp"))}</p><pre class="webhook-code">whisper-server -m ggml-small.bin --port 8178</pre>`) +
        toggle("voice_enabled", "voiceEnabled", "voiceEnabledHelp") +
        field("voice_api", "voiceApi", "voiceApiHelp", [["whispercpp", t("voiceApi_whispercpp")], ["openai", t("voiceApi_openai")]]) +
        field("voice_url", "voiceUrl", "voiceUrlHelp").replace("{address}", HEARS[draft.voice_api] || HEARS.whispercpp) +
        (openai ? field("voice_model", "voiceModel", "voiceModelHelp") : "") +
        field("voice_language", "voiceLanguage", "", languages(draft.voice_language)) +
        toggle("voice_auto_send", "voiceAutoSend", "voiceAutoSendHelp") +
        check("voice", "mic", voice.recording() ? "voiceCheckEnd" : "voiceCheck") +
        // The other way round: answers read aloud, by the system's voices or a speech server.
        `<h4 class="settings-subheading">${icon("volume")}${escape(t("speechTitle"))}</h4>` +
        toggle("speech_enabled", "speechEnabled", "speechEnabledHelp") +
        field("speech_engine", "speechEngine", "speechEngineHelp", [["system", t("speechEngine_system")], ["server", t("speechEngine_server")]]) +
        (server ? field("speech_url", "speechUrl", "speechUrlHelp") +
          `<div class="field-pair">${field("speech_model", "speechModel")}${field("speech_voice", "speechVoice", "speechVoiceHelp")}</div>`
          : field("speech_voice", "speechVoiceSystem", "", voices(draft.speech_voice))) +
        field("speech_rate", "speechRate", "", null, "number") +
        toggle("speech_auto", "speechAuto", "speechAutoHelp") +
        check("speech", "volume", "speechCheck");
    }

    /* A kind of server chosen, or the microphone switched on: its usual address, unless there is one of the
       user's own. The fields of the other kind go. */
    function changed(target) {
      const key = target?.dataset?.setting, draft = state.settingsDraft;
      if (!draft || !["voice_enabled", "voice_api", "speech_engine"].includes(key)) return;
      if (key === "speech_engine") {
        if (draft.speech_engine === "server" && !draft.speech_url) draft.speech_url = SPEAKS;
        voiceOf[draft.speech_engine === "server" ? "system" : "server"] = draft.speech_voice;
        draft.speech_voice = voiceOf[draft.speech_engine] || "";
      } else if (key === "voice_api" || (draft.voice_enabled && !draft.voice_url)) {
        if (!draft.voice_url || Object.values(HEARS).includes(draft.voice_url)) draft.voice_url = HEARS[draft.voice_api] || HEARS.whispercpp;
      } else return;
      // The page is read before it is drawn: the fields get what was put into the draft.
      for (const name of ["voice_url", "speech_url", "speech_voice"]) {
        const input = document.getElementById("setting-" + name);
        const value = draft[name] || "";
        if (!input) continue;
        if (input.matches("select") && ![...input.options].some((option) => option.value === value)) input.add(new Option(value, value));
        input.value = value;
      }
      redraw();
    }

    function show(what, text, kind = "") {
      said[what] = { text, kind };
      const target = document.getElementById(what + "-check-result");
      if (target) {
        target.textContent = text;
        target.className = "connection-result " + kind;
      }
      const label = document.querySelector("#voice-check span");
      if (label) label.textContent = t(voice.recording() ? "voiceCheckEnd" : "voiceCheck");
    }
    /* What a server that is not there says, in the reader's words. */
    const why = (message) => (/did not answer/.test(message) ? t("voiceNoAnswer") : message);

    async function handle(action) {
      capture();
      const draft = state.settingsDraft, own = (...keys) => Object.fromEntries(keys.map((key) => [key, draft[key]]));
      if (action === "voice-check") {
        await voice.check(own("voice_api", "voice_url", "voice_model", "voice_language"),
          (text, kind) => show("voice", kind === "ok" ? t("voiceHeard").replace("{text}", () => text) : kind === "error" ? why(text) : text, kind));
      } else {
        show("speech", "");
        await speech.check(own("speech_engine", "speech_url", "speech_model", "speech_voice", "speech_rate"), t("speechSample"),
          (text) => show("speech", why(text), "error"));
      }
    }
    // The system tells its voices a moment after it is asked for them.
    window.speechSynthesis?.addEventListener?.("voiceschanged", () => { if (state.settingsDraft && state.settingsTab === "voice" && document.getElementById("voice-check")) redraw(); });

    /* The page is left: nothing goes on listening or speaking for it. */
    function leave() {
      voice.cancel(true);
      if (speech.active() === "settings-check") speech.stop();
    }

    return { page, changed, handle, leave };
  } };
})();
