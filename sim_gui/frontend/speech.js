/* Answers read aloud (Settings -> Voice, "Reading aloud"): a button under an answer reads it,
   a second press stops. The system's own voices are used as they are, and only the ones that speak
   on this computer: a browser's online voices would send the text away. With a speech server named
   in Settings, the text goes there through the app, piece by piece, and the sound is played here. */
window.SpeechOutput = (function speechOutput() {
  "use strict";
  const PIECE = 400;

  /* What is said of an answer written in Markdown: its words, without code, marks and addresses. */
  function speakable(markdown) {
    return String(markdown || "")
      .replace(/```[\s\S]*?(```|$)/g, "\n")
      .replace(/<think>[\s\S]*?(<\/think>|$)/gi, "\n")
      .replace(/!\[[^\]]*\]\([^)]*\)/g, " ")
      .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
      .replace(/https?:\/\/\S+/g, " ")
      .replace(/<[^>]+>/g, " ")
      .replace(/^\s*\|?[\s:|-]{3,}\|?\s*$/gm, " ")
      .replace(/^\s{0,3}(#{1,6}|>|[-*+]|\d+[.)])\s+/gm, "")
      .replace(/[*_~`|#]+/g, " ")
      .replace(/[ \t]+/g, " ")
      .replace(/\s*\n\s*/g, "\n")
      .trim();
  }

  /* Sentences gathered into pieces of a few hundred characters, so the first sound comes soon. */
  function pieces(text, size = PIECE) {
    const sentences = String(text || "").split(/(?<=[.!?…。！？])\s+|\n+/).map((part) => part.trim()).filter(Boolean);
    const result = [];
    let current = "";
    for (let sentence of sentences) {
      while (sentence.length > size) {
        // One very long sentence is cut at a space.
        const cut = sentence.lastIndexOf(" ", size) > size / 2 ? sentence.lastIndexOf(" ", size) : size;
        if (current) {
          result.push(current);
          current = "";
        }
        result.push(sentence.slice(0, cut).trim());
        sentence = sentence.slice(cut).trim();
      }
      if (current && current.length + sentence.length + 1 > size) {
        result.push(current);
        current = "";
      }
      current = current ? current + " " + sentence : sentence;
    }
    if (current) result.push(current);
    return result;
  }

  return { speakable, pieces, create(host) {
    const { state, rpc, t, toast, changed } = host;
    let current = null; // what is being read: { id, stopped, source, values }
    let audio = null;
    if ("speechSynthesis" in window) window.speechSynthesis.getVoices(); // the list fills in a moment after the first ask

    const active = () => (current ? current.id : "");
    const rate = (values) => Math.min(200, Math.max(50, Number(values.speech_rate) || 100)) / 100;
    // Only the voices that speak on this computer.
    const voices = () => ("speechSynthesis" in window ? window.speechSynthesis.getVoices().filter((voice) => voice.localService) : []);

    function stop() {
      const run = current;
      if (!run) return;
      current = null;
      run.stopped = true;
      try { run.source?.stop(); } catch { /* it had ended already */ }
      if ("speechSynthesis" in window) window.speechSynthesis.cancel();
      changed();
    }

    function systemVoice(values) {
      const own = voices();
      const wanted = String(values.speech_voice || "").trim().toLowerCase();
      const language = (document.documentElement.lang || "en").slice(0, 2).toLowerCase();
      return (wanted && own.find((voice) => voice.name.toLowerCase().includes(wanted))) ||
        own.find((voice) => voice.lang.slice(0, 2).toLowerCase() === language) || own[0] || null;
    }

    function viaSystem(run, parts) {
      const voice = systemVoice(run.values);
      if (!voice) throw new Error(t("speechNoVoice"));
      return new Promise((resolve, reject) => {
        parts.forEach((text, index) => {
          const utterance = new SpeechSynthesisUtterance(text);
          utterance.voice = voice;
          utterance.lang = voice.lang;
          utterance.rate = rate(run.values);
          if (index === parts.length - 1) utterance.onend = resolve;
          utterance.onerror = (event) =>
            run.stopped || ["canceled", "interrupted"].includes(event.error) ? resolve() : reject(new Error(t("speechFailed")));
          window.speechSynthesis.speak(utterance);
        });
      });
    }

    /* The sound is decoded and played here, without an address of its own. */
    async function play(run, sound) {
      audio = audio || new (window.AudioContext || window.webkitAudioContext)();
      if (audio.state === "suspended") await audio.resume();
      const bytes = Uint8Array.from(atob(sound.audio), (char) => char.charCodeAt(0));
      const buffer = await audio.decodeAudioData(bytes.buffer);
      if (run.stopped) return;
      await new Promise((resolve) => {
        const source = (run.source = audio.createBufferSource());
        source.buffer = buffer;
        source.connect(audio.destination);
        source.onended = resolve;
        source.start();
      });
    }

    async function viaServer(run, parts) {
      const ask = (text) => {
        const asked = rpc("speech_synthesize", { text, ...(run.values === state.settings ? {} : { try: run.values }) });
        asked.catch(() => {}); // a piece asked for ahead and never played fails quietly
        return asked;
      };
      let next = ask(parts[0]);
      for (let index = 0; index < parts.length && !run.stopped; index++) {
        const sound = await next;
        // The next piece is asked for while this one plays.
        next = index + 1 < parts.length && !run.stopped ? ask(parts[index + 1]) : null;
        if (run.stopped) return;
        await play(run, sound);
      }
    }

    /* Reads an answer; asked again for the one being read, stops. */
    async function speak(id, markdown, values = state.settings, failed = (text) => toast(text, true)) {
      if (active() === id) return stop();
      stop();
      const parts = pieces(speakable(markdown));
      if (!parts.length) return;
      const run = (current = { id, stopped: false, source: null, values });
      changed();
      try {
        if (values.speech_engine === "server") await viaServer(run, parts);
        else await viaSystem(run, parts);
      } catch (error) {
        if (!run.stopped) failed(error.message || t("speechFailed"));
      }
      if (current === run) {
        current = null;
        changed();
      }
    }

    /* The settings page trying a voice with what is chosen there, saved or not. */
    const check = (values, text, failed) => speak("settings-check", text, values, failed);
    return { speak, stop, active, voices, check };
  } };
})();
