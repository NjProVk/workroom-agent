/* Two short sounds (Settings -> Accessibility, and Notifications): the agent needs an answer, the agent has finished. One
   thing with the notifications: the same events, the same switches for them, and never a second sound beside the one the
   system plays with a notification of its own. Drawn from notes: there is no file to load. */
window.Signals = { create(host) {
  "use strict";
  const { state, t, escape, icon, toggle } = host;
  // When a note begins (seconds), how high it is (Hz), how long. A question goes up, twice; an end comes down and rests.
  const TUNES = { waiting: [[0, 587, 0.13], [0.15, 880, 0.2], [0.45, 587, 0.13], [0.6, 880, 0.24]], done: [[0, 784, 0.15], [0.17, 523, 0.4]] };
  const LOUD = 0.2, APART = 700;
  let audio = null, last = 0;
  function notes(tune) {
    const from = audio.currentTime + 0.02;
    for (const [at, pitch, long] of tune) {
      const voice = audio.createOscillator(), level = audio.createGain();
      voice.type = "triangle";
      voice.frequency.value = pitch;
      // In and out softly: a note cut off clicks.
      level.gain.setValueAtTime(0.0001, from + at);
      level.gain.linearRampToValueAtTime(LOUD, from + at + 0.015);
      level.gain.exponentialRampToValueAtTime(0.0001, from + at + long);
      voice.connect(level);
      level.connect(audio.destination);
      voice.start(from + at);
      voice.stop(from + at + long + 0.03);
    }
  }
  function play(kind) {
    const asked = Date.now();
    try {
      audio ||= new AudioContext();
      if (audio.state === "suspended") {
        // The browser lets a page be heard after the first press in it; a sound that comes late says nothing.
        audio.resume().then(() => { if (Date.now() - asked < 1000) notes(TUNES[kind]); }).catch(() => {});
      } else notes(TUNES[kind]);
    } catch (error) {
      window.uiErrors?.push("Sound: " + error.message);
    }
  }
  /* Something the notifications tell of has happened and nobody else made a sound for it. */
  function heard(event) {
    if (!state.settings.desktop_notification_sound || Date.now() - last < APART) return;
    last = Date.now();
    play(event.kind === "finished" ? "done" : "waiting");
  }
  const button = (kind, label) => `<button class="btn" type="button" data-action="signal-hear" data-kind="${kind}">${icon("volume")}${escape(t(label))}</button>`;
  const section = () => toggle("desktop_notification_sound", "desktopNotificationSound", "desktopNotificationSoundHelp") +
    `<div class="signal-buttons">${button("waiting", "signalWaiting")}${button("done", "signalDone")}</div>`;
  function handle(action, data) {
    if (action !== "signal-hear") return false;
    play(data.kind);
    return true;
  }
  return { heard, section, handle };
} };
