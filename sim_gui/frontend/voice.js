/* Voice input (Settings -> Voice): the microphone button beside the message field records,
   a second press ends the recording, and the speech recognition server named in Settings writes it
   down into the field (or sends it, if asked to). The recording is 16 kHz mono WAV made here and
   goes only to that server, through the app. Esc while recording throws it away. */
window.VoiceInput = (function voiceInput() {
  "use strict";
  const RATE = 16000;
  const LIMIT = 300; // seconds of one recording
  const CHECK = 10; // and of one made to try the microphone

  function wav(samples, rate) {
    const buffer = new ArrayBuffer(44 + samples.length * 2), view = new DataView(buffer);
    const text = (offset, value) => [...value].forEach((char, index) => view.setUint8(offset + index, char.charCodeAt(0)));
    text(0, "RIFF");
    view.setUint32(4, 36 + samples.length * 2, true);
    text(8, "WAVE");
    text(12, "fmt ");
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true);
    view.setUint16(22, 1, true);
    view.setUint32(24, rate, true);
    view.setUint32(28, rate * 2, true);
    view.setUint16(32, 2, true);
    view.setUint16(34, 16, true);
    text(36, "data");
    view.setUint32(40, samples.length * 2, true);
    for (let index = 0; index < samples.length; index++) {
      const value = Math.max(-1, Math.min(1, samples[index]));
      view.setInt16(44 + index * 2, value < 0 ? value * 0x8000 : value * 0x7fff, true);
    }
    return new Uint8Array(buffer);
  }
  /* The recording at 16 kHz: each output sample is the mean of the input samples it covers. */
  function resample(chunks, from) {
    const length = chunks.reduce((sum, chunk) => sum + chunk.length, 0);
    const input = new Float32Array(length);
    let at = 0;
    for (const chunk of chunks) {
      input.set(chunk, at);
      at += chunk.length;
    }
    if (from === RATE) return input;
    const ratio = from / RATE, output = new Float32Array(Math.floor(length / ratio));
    for (let index = 0; index < output.length; index++) {
      const start = Math.floor(index * ratio), end = Math.min(length, Math.floor((index + 1) * ratio));
      let sum = 0;
      for (let position = start; position < end; position++) sum += input[position];
      output[index] = end > start ? sum / (end - start) : input[start] || 0;
    }
    return output;
  }
  function base64(bytes) {
    let text = "";
    for (let index = 0; index < bytes.length; index += 0x8000)
      text += String.fromCharCode.apply(null, bytes.subarray(index, index + 0x8000));
    return btoa(text);
  }

  return { wav, resample, create(host) {
    const { state, rpc, t, toast, send, outOfCode } = host;
    const $ = (selector) => document.querySelector(selector);
    let starting = null; // { check }: the browser is asked for the microphone and has not given it yet
    let take = null; // {stream, context, source, node, chunks, started, timer, check}

    const ready = () => !!state.settings.voice_enabled;
    function render() {
      const button = $("#voice-button");
      if (!button) return;
      button.classList.toggle("hidden", !ready());
      button.classList.toggle("recording", !!take && !take.busy);
      button.classList.toggle("busy", !!take?.busy);
      const label = t(take?.busy ? "voiceBusy" : take ? "voiceStop" : "voiceStart");
      button.title = label;
      button.setAttribute("aria-label", label);
      const seconds = take && !take.busy ? Math.round((Date.now() - take.started) / 1000) : 0;
      button.dataset.time = take && !take.busy ? `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}` : "";
    }

    /* check: the settings page trying the microphone with what is typed there, { values, show }. */
    async function start(check = null) {
      if (starting || (!check && !ready())) return;
      const wrong = (text) => (check ? check.show(text, "error") : toast(text, true));
      if (!(check ? check.values : state.settings).voice_url) {
        wrong(t("voiceNoServer"));
        return;
      }
      if (!navigator.mediaDevices?.getUserMedia) {
        wrong(t("voiceNoMicrophone"));
        return;
      }
      const mine = starting = { check };
      let stream;
      try {
        stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } });
      } catch (error) {
        if (starting === mine) wrong(t("voiceNoMicrophone") + (error?.name ? ` (${error.name})` : ""));
        if (starting === mine) starting = null;
        return;
      }
      if (starting !== mine) return stream.getTracks().forEach((track) => track.stop()); // called off meanwhile
      starting = null;
      const context = new (window.AudioContext || window.webkitAudioContext)();
      const source = context.createMediaStreamSource(stream);
      // ScriptProcessor needs no module file: the page's own policy allows nothing else to load.
      const node = context.createScriptProcessor(4096, 1, 1);
      const chunks = [];
      node.onaudioprocess = (event) => chunks.push(new Float32Array(event.inputBuffer.getChannelData(0)));
      source.connect(node);
      node.connect(context.destination);
      take = { stream, context, source, node, chunks, started: Date.now(), busy: false, check };
      take.timer = setInterval(() => {
        render();
        if (Date.now() - take.started > (check ? CHECK : LIMIT) * 1000) stop();
      }, 500);
      render();
      check?.show(t("voiceSpeak"));
    }
    function release() {
      if (!take) return;
      clearInterval(take.timer);
      try {
        take.source.disconnect();
        take.node.disconnect();
      } catch {}
      take.stream.getTracks().forEach((track) => track.stop());
      take.context.close().catch(() => {});
    }
    /* checkOnly: a recording for the message field goes on. */
    function cancel(checkOnly = false) {
      if (starting && (starting.check || !checkOnly)) starting = null;
      if (!take || take.busy || (checkOnly && !take.check)) return false;
      const { check } = take;
      release();
      take = null;
      render();
      check?.show("");
      return true;
    }
    async function stop() {
      if (!take || take.busy) return;
      const { chunks, context, check } = take;
      release();
      take.busy = true;
      render();
      check?.show(t("voiceBusy"));
      let heard = null; // what a check came to: said once the recording is over, for the page's button
      try {
        const samples = resample(chunks, context.sampleRate);
        if (samples.length < RATE / 3) throw new Error(t("voiceTooShort"));
        const reply = await rpc("voice_transcribe", { audio: base64(wav(samples, RATE)), ...(check ? { try: check.values } : {}) });
        const text = String(reply?.text || "").trim();
        if (!text) throw new Error(t("voiceNothing"));
        if (check) heard = [text, "ok"];
        else {
          insert(text);
          if (state.settings.voice_auto_send) send();
        }
      } catch (error) {
        if (check) heard = [error.message, "error"];
        else toast(error.message, true);
      } finally {
        take = null;
        render();
        if (heard) check.show(...heard);
      }
    }
    function insert(text) {
      const prompt = $("#prompt");
      if (!prompt) return;
      outOfCode();
      const before = prompt.value.slice(0, prompt.selectionStart), after = prompt.value.slice(prompt.selectionEnd);
      const space = before && !/\s$/.test(before) ? " " : "";
      prompt.value = before + space + text + after;
      const caret = (before + space + text).length;
      prompt.focus();
      prompt.setSelectionRange(caret, caret);
      prompt.dispatchEvent(new Event("input", { bubbles: true }));
    }
    async function toggle() {
      if (take) await stop();
      else await start();
    }
    const check = async (values, show) => { if (take) await stop(); else await start({ values, show }); };
    return { render, toggle, cancel, check, recording: () => !!take };
  } };
})();
