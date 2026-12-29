/* The computer's sleep (sim_gui/power.py): what happens when everything is done, chosen in the queue's window, and the bar that counts the last
   minute down wherever the user is by then. Only at the computer itself: a page served to another one has neither. */
window.PowerBar = { create(host) {
  "use strict";
  const { rpc, t, escape, icon, filled, toast, duration, chosen, away } = host;
  let state = { after: "none", ends: null, done: 0 }, ticking = 0;
  const CHOICES = [["none", "afterNothing"], ["sleep", "afterSleep"], ["shutdown", "afterShutdown"]];

  function update(payload) {
    if (!payload || away()) return;
    if (payload.failed) toast(filled("powerFailed", { error: payload.failed }), true);
    state = payload;
    render();
    chosen();
  }
  function render() {
    let bar = document.querySelector("#power-bar");
    clearInterval(ticking);
    if (!state.ends) return void bar?.remove();
    if (!bar) {
      bar = document.createElement("div");
      bar.id = "power-bar";
      bar.setAttribute("role", "alertdialog");
      bar.setAttribute("aria-labelledby", "power-words");
      document.body.append(bar);
    }
    bar.innerHTML = `${icon("moon")}<span><strong id="power-words"></strong><small>${escape(t("powerCancelHint"))}</small></span>` +
      `<button class="btn" data-action="power-now">${escape(t("powerNow"))}</button><button class="btn primary" data-action="power-cancel">${escape(t("cancel"))}</button>`;
    const tick = () => { bar.querySelector("strong").textContent = filled(state.after === "sleep" ? "powerSleeps" : "powerTurnsOff", { seconds: duration(Math.max(0, Math.round(state.ends - Date.now() / 1000))) }); };
    tick();
    ticking = setInterval(tick, 1000);
  }
  /* "When everything is done": nothing, sleep, off. */
  const choice = () => away() ? "" : `<div class="power-choice" role="group" aria-labelledby="power-after"><span id="power-after">${escape(t("afterWork"))}</span><span class="power-options">` +
    CHOICES.map(([name, words]) => `<button data-action="power-after" data-after="${name}" aria-pressed="${state.after === name}">${escape(t(words))}</button>`).join("") + `</span></div>`;
  async function handle(action, data) {
    if (action === "power-after") update(await rpc("power", { after: data.after }));
    else if (action === "power-cancel") update(await rpc("power", { cancel: true }));
    else if (action === "power-now") update(await rpc("power", { now: true }));
  }
  if (!away()) rpc("power", {}).then(update).catch(() => {});
  return { update, choice, handle };
} };
