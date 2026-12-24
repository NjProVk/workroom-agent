/* "Record" in the browser panel: what the person does on the pages is written down as steps (engine/page_record.py),
   shown beside the page while it goes on, and handed to the window of actions when it ends (shown.js). The panel at the
   side and the browser's own tab show one recording; that it goes on is said on both, whatever else is there. */
window.ShownRecord = { create(host) {
  "use strict";
  const { state, rpc, t, escape, icon, toast, filled } = host;
  const views = new Set();
  const live = { chat: "", steps: [], missed: 0, asking: false }; // chat: whose browser is recorded, while it is
  const enabled = () => state.settings.show_once !== false;
  const drawAll = () => { for (const view of views) view.draw(); };

  async function begin() {
    const chat = state.current?.id;
    if (!chat || live.chat) return;
    host.pointingOff();
    try {
      await rpc("shown", { action: "record_start", chat });
      Object.assign(live, { chat, steps: [], missed: 0 });
      drawAll();
      await ask();
    } catch (error) {
      toast(error.message, true);
    }
  }
  async function end() {
    const { chat } = live;
    live.chat = "";
    drawAll();
    try {
      const { action, missed } = await rpc("shown", { action: "record_stop", chat });
      if (action && action.steps.length > 1) host.done({ ...action, missed });
      else toast(missed ? filled("shownMissed", { count: missed }) : t("shownNothing"));
    } catch (error) {
      toast(error.message, true);
    }
  }
  /* The steps so far in words; asked anew when the picture says there are more of them. */
  async function ask() {
    if (live.asking || !live.chat) return;
    live.asking = true;
    try {
      const told = await rpc("shown", { action: "record_state", chat: live.chat });
      live.steps = told.steps;
      live.missed = told.missed || 0;
      if (!told.on) live.chat = ""; // the browser was closed meanwhile
    } catch { /* the next picture asks again */ }
    live.asking = false;
    drawAll();
  }
  setInterval(() => { if (live.chat && views.size) ask(); }, 1000);

  function attach(panel) {
    let button = null, strip = null, list = null;
    const find = (selector) => panel.root()?.querySelector(selector);
    const here = () => live.chat && live.chat === state.current?.id;
    function mount() {
      button = document.createElement("button");
      Object.assign(button, { type: "button", className: "btn shown-record", title: t("shownRecordHelp"), hidden: true, innerHTML: `<i></i><span>${escape(t("shownRecord"))}</span>` });
      button.setAttribute("aria-label", t("shownRecord"));
      button.addEventListener("click", () => (panel.locked() ? toast(t("pointBusy")) : begin()));
      find(".browser-navigation").append(button);
      strip = document.createElement("div");
      strip.className = "shown-strip";
      find(".browser-viewport").before(strip);
      list = document.createElement("aside");
      list.className = "shown-side";
      list.tabIndex = 0;
      list.setAttribute("aria-label", t("shownSteps"));
      list.hidden = true;
      find(".browser-viewport").after(list);
      panel.root().addEventListener("click", ({ target }) => { if (target.closest('[data-shown="stop"]')) end(); });
      views.add(view);
      draw();
    }
    function stop() {
      views.delete(view);
      button = strip = list = null;
    }
    const write = (node, html) => { if (node._html !== html) node.innerHTML = node._html = html; };
    function draw() {
      if (!button?.isConnected) return;
      const on = here();
      button.hidden = !enabled() || !panel.frame()?.connected || !!on;
      panel.root().classList.toggle("recording", !!on);
      write(strip, !on ? "" : `<div class="shown-live" role="status"><i></i><strong>${escape(t("shownLive"))}</strong>` +
        `<button type="button" class="btn" data-shown="stop">${icon("stop")}${escape(t("shownFinish"))}</button></div>`);
      list.hidden = !on;
      if (!on) return;
      write(list, `<h3>${escape(t("shownSteps"))}</h3><ol class="shown-steps">${live.steps.map((step) =>
        `<li class="${step.off ? "off" : ""}"><b>${step.n}</b><span dir="auto">${escape(step.words)}</span></li>`).join("")}</ol>${live.missed ? `<p class="shown-missed">${escape(filled("shownMissed", { count: live.missed }))}</p>` : ""}<p>${escape(t("shownGoAhead"))}</p>`);
      if (list._count !== live.steps.length) {
        list._count = live.steps.length;
        list.scrollTop = list.scrollHeight;
      }
    }
    const view = { mount, stop, draw, mine: () => !!here() };
    return view;
  }
  return { attach, draw: drawAll, begin, on: () => !!live.chat };
} };
