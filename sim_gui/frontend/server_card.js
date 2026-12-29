/* The chat's model server does not answer (sim_gui/server_wait.py): a card above the message that starts it, tells what it is doing, or says where to
   look, while the message waits. And the dot under the chats: whether a model of the user's own is there at all. */
window.ServerCard = { create(host) {
  "use strict";
  const { state, rpc, t, escape, icon, filled, toast, duration, openSettings, servers, chooseModel, giveBack, back, placeChanged } = host;
  const $ = (selector) => document.querySelector(selector), target = $("#server-card");
  const EVERY = 30_000;
  const silent = new Map(); // a server's address -> nobody was there at the last look
  let drawn = "", asked = 0;

  const button = (act, words, { ic = "", primary = false } = {}) => `<button class="btn${primary ? " primary" : ""}" data-action="server-wait" data-act="${act}">${ic && icon(ic)}${escape(t(words))}</button>`;
  /* "Settings → Model servers → Qwen", as a way there: where the server stops starting by itself is said where that is switched on. */
  const where = (key, card) => escape(t(key)).replace("{place}", () => `<button type="button" class="link-button" data-action="server-wait" data-act="settings">${escape([t("settings"), t("servers"), card.name].join(document.documentElement.dir === "rtl" ? " ← " : " → "))}</button>`);
  const waits = (card, message, answer) => `<p>${escape(t(card.held ? message : answer))}</p>`;
  const drop = (card) => button("drop", card.held ? "serverDrop" : "serverDropAnswer"), connection = (primary) => button("connection", "provider", { primary });
  const CARDS = {
    off: (card) => ["plug", filled("serverOffTitle", card), waits(card, "serverOffText", "serverOffAnswer") + `<p class="server-address"><code dir="ltr">${escape(card.address)}</code></p>` +
      `<div class="server-by-itself"><input class="switch" type="checkbox" id="server-by-itself" data-server-by-itself><label for="server-by-itself">${escape(t("serverOnDemand"))}</label><small>${where("serverOnDemandWhere", card)}</small></div>`,
      button("start", card.held ? "serverStartSend" : "serverStartGo", { ic: "zap", primary: true }) + connection() + drop(card)],
    starting: (card) => ["server", filled("serverStartingTitle", card), `<p class="server-line"><span class="spinner"></span><span><span data-server-time></span><span dir="ltr" data-server-line></span></span></p>` +
      waits(card, "serverStartingText", "serverStartingAnswer") + (card.itself ? `<p class="server-note">${where("serverItself", card)}</p>` : ""), button("stop", "launchStop") + button("output", "serverOutput") + drop(card)],
    failed: (card) => ["alert", filled("serverFailedTitle", card), `<p>${escape(t("serverFailedText"))}</p><pre class="server-last" dir="ltr">${escape(card.line || "…")}</pre>`,
      button("start", "serverStartAgain", { ic: "zap", primary: true }) + button("output", "serverOutput") + connection() + drop(card)],
    silent: (card) => ["plug", filled("serverSilentTitle", card), waits(card, "serverSilentText", "serverStartingAnswer"), connection(true) + button("write-down", "serverWriteDown", { ic: "server" }) + drop(card)],
    key: (card) => ["key", t("serverKeyTitle"), `<p>${escape(filled("serverKeyText", card))}</p>`, button("connection", "serverKeyEnter", { primary: true }) + button("model", "serverOtherModel")],
    model: (card) => ["cpu", t("serverModelTitle"), `<p>${escape(filled("serverModelText", card))}</p>`, button("model", "serverOtherModel", { primary: true }) + connection()],
  };

  function render() {
    // A question of the agent comes first; the server is waited for all the same.
    const card = state.current?.question ? null : state.current?.server;
    target.classList.toggle("hidden", !card);
    const now = card ? JSON.stringify([state.current.id, card.state, card.held, card.itself, card.name, card.address, card.state === "failed" && card.line]) : "";
    if (now !== drawn) {
      drawn = now;
      const [ic, title, body, actions] = card ? CARDS[card.state](card) : [];
      target.classList.toggle("question-warn", !!card && card.state !== "starting");
      target.innerHTML = card ? `<div class="question-header">${icon(ic)}${escape(title)}</div><div class="question-body">${body}</div><div class="question-actions">${actions}</div>` : "";
    }
    tick();
  }
  function tick() {
    const card = state.current?.server, time = target.querySelector("[data-server-time]");
    if (!time || card?.state !== "starting") return;
    time.textContent = duration(Math.max(0, Date.now() / 1000 - card.since)) + (card.line ? " · " : "");
    target.querySelector("[data-server-line]").textContent = card.line || "";
  }
  setInterval(tick, 1000);

  async function handle(act, pressed) {
    const { id, server: card } = state.current || {};
    if (!card) return;
    if (act === "connection") return openSettings("provider");
    if (act === "settings") return openSettings("servers", card.id);
    if (act === "output") return servers.showLog(card.id);
    if (act === "write-down") return servers.writeDown(card.url);
    if (act === "model") return chooseModel(pressed);
    const result = await rpc("server_wait", { id, action: act });
    if (act === "drop") back(id, result);
  }
  target.addEventListener("change", async (event) => {
    if (!event.target.matches("[data-server-by-itself]")) return;
    await rpc("server_wait", { id: state.current.id, action: "on_demand", on: event.target.checked }).catch((error) => {
      event.target.checked = !event.target.checked;
      toast(error.message, true);
    });
  });

  /* Whether the model under the chats is there: only one of the user's own, and only while somebody looks. */
  async function look() {
    if (document.visibilityState !== "visible" || Date.now() - asked < EVERY - 500) return;
    asked = Date.now();
    const found = await rpc("model_there", { id: state.current?.id || "" }).catch(() => null);
    if (!found) return;
    const before = silent.get(found.address);
    silent.set(found.address, !found.there);
    here = found.address;
    if (before !== !found.there) placeChanged();
  }
  let here = "";
  setInterval(look, 5000);
  document.addEventListener("visibilitychange", look);
  /* The address nobody answers at, or "". */
  const away = () => ["off", "silent", "failed", "starting"].includes(state.current?.server?.state) ? state.current.server.address : silent.get(here) ? here : "";
  /* What a chat waits for, in a line: its sign and its words (split.js). */
  const says = (card) => CARDS[card.state](card).slice(0, 2);
  return { render, handle, away, says, look: () => { asked = 0; return look(); } };
} };
