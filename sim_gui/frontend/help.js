/* Help of a stronger model (Settings -> Experimental, sim_gui/strong_help.py). Here: the card over the
   message box that offers it (whom, why, about what it costs, and the very text that would leave), the
   wait while it is asked, its advice as a folded row in the chat, and the section in Settings. */
window.StrongHelp = (function strongHelp() {
  "use strict";
  return { create(host) {
    const { state, rpc, t, escape, icon, plural, money, formatNumber, setMarkup, markdown, field, tick } = host;
    const $ = (selector) => document.querySelector(selector);
    const shown = { offer: "", open: false, text: null }; // the text of the offer that is opened
    const code = (text) => `<code dir="ltr">${escape(text)}</code>`;
    const fill = (key, values) => Object.entries(values).reduce((text, [name, value]) => text.replace(`{${name}}`, () => value), escape(t(key)));

    function why(sign) {
      const times = escape(plural("helpTimes", Number(sign.count) || 0));
      if (sign.sign === "user") return sign.question ? escape(sign.question) : "";
      if (sign.sign === "asked") return escape(t("helpWhy_asked")) + (sign.question ? " " + escape(sign.question) : "");
      return fill("helpWhy_" + sign.sign, { check: code(sign.check || ""), name: code(sign.name || ""), count: escape(formatNumber(sign.count || 0)), times });
    }
    function price(offer) {
      if (offer.to.own) return `<span dir="auto">${escape(t("helpPriceFree"))}</span>`;
      const cost = offer.estimate == null ? escape(t("helpPriceUnknown"))
        : fill("helpPrice", { price: `<b>${escape(money(offer.estimate))}</b>`, most: escape(money(offer.most)) });
      const limit = Number(offer.limits.month) || 0, spent = escape(money(offer.spent.month));
      return `<span dir="auto">${cost}</span><span dir="auto">${limit ? fill("helpSpent", { spent, limit: escape(money(limit)) }) : fill("helpMonthSpent", { spent })}</span>` +
        (offer.over ? `<span class="help-over">${icon("alert")}${fill("helpCeilingReached", { limit: escape(t("helpLimit_" + offer.over)) })}</span>` : "");
    }

    /* The card, by what the chat keeps of it: an offer, a summary being written, or a model being asked. */
    function render() {
      const box = $("#help-card"), help = state.settings.strong_help ? state.current?.help || {} : {}, offer = help.offer;
      box.classList.toggle("hidden", !(offer || help.asking || help.preparing));
      if (help.asking || help.preparing) {
        setMarkup(box, `<div class="help-wait"><span class="spinner"></span><span>${help.asking ? fill("helpAsking", { name: escape(help.asking.name) }) : escape(t("helpPreparing"))}` +
          `${help.asking ? `<span data-since="${Number(help.asking.since)}"></span>` : ""}</span>` +
          `<button class="btn" type="button" data-action="help-stop">${escape(t("helpNoWait"))}</button></div>`);
        tick(box);
        return;
      }
      if (!offer) return void setMarkup(box, "");
      if (shown.offer !== offer.id) Object.assign(shown, { offer: offer.id, open: false, text: null });
      const id = `data-offer="${escape(offer.id)}"`, reason = why(offer.sign);
      const leaves = fill("helpLeaves", { tokens: escape(formatNumber(offer.tokens)) });
      setMarkup(box, `<div class="choices-head">${icon("question")}<span class="help-title"><bdi>${fill("helpAsk", { name: escape(offer.to.name) })}</bdi></span></div>` +
        (reason ? `<p class="help-why"><bdi>${reason}</bdi></p>` : "") + `<div class="help-money">${price(offer)}</div>` +
        `<button type="button" class="help-leaves" data-action="help-text" ${id} aria-expanded="${shown.open}"><bdi>${leaves}</bdi>${icon("chevron-down")}</button>` +
        (shown.open && shown.text != null ? `<div class="help-text" dir="auto" tabindex="0">${escape(shown.text)}</div>` : "") +
        `<div class="help-buttons"><button type="button" class="btn primary" data-action="help-ask" ${id}>${escape(t("helpYes"))}</button>` +
        `<button type="button" class="btn" data-action="help-no" ${id}>${escape(t("helpNo"))}</button>` +
        `<button type="button" class="help-never" data-action="help-mute" ${id}>${escape(t("helpNever"))}</button></div>`);
    }

    /* The advice in the chat: whose it is and what it cost; the text itself when it is opened. */
    function advice(node, message) {
      const row = message.advice, waits = message.role === "steering" && message.pending;
      const notes = [row.cost != null && (row.cost ? money(row.cost) : t("helpPriceFree")), row.cut && t("helpAdviceCut"), waits && t("steeringPending")].filter(Boolean);
      const open = !!node.querySelector("details")?.open;
      node.innerHTML = `<details class="advice-row"${open ? " open" : ""}><summary>${icon("zap")}<span dir="auto"><b>${fill("helpAdvice", { name: escape(row.name) })}</b>` +
        `${notes.length ? `<span class="advice-price"> · ${escape(notes.join(" · "))}</span>` : ""}</span>${icon("chevron-down", "facts-chevron")}</summary>` +
        `<div class="advice-body markdown"></div></details>`;
      node.querySelector(".advice-body").innerHTML = markdown(row.text || "");
    }

    /* Settings -> Experimental: whom to ask, when, and the ceilings. */
    let spent = null;
    function settings(draft) {
      const rows = draft.external_agents || [];
      if (!rows.length) return `<p class="settings-description">${escape(t("helpNoModels"))}</p>` +
        `<button type="button" class="btn" data-action="settings-tab" data-tab="external">${escape(t("external"))}</button>`;
      const host = (row) => { try { return new URL(row.host).host; } catch { return row.host || ""; } };
      rpc("help", { action: "view" }).then((view) => {
        spent = view?.spent?.month ?? null;
        const node = $("#help-spent");
        if (node) node.textContent = month();
      }).catch(() => {});
      return `<div class="field-pair">` +
        field("strong_help_model", "helpModel", "helpModelHelp", [["", t("helpModelNone")], ...rows.map((row) => [row.id, [row.name || row.model, host(row)].filter(Boolean).join(" · ")])]) +
        field("strong_help_mode", "helpMode", "helpModeHelp", ["ask", "auto", "button"].map((mode) => [mode, t("helpMode_" + mode)])) + `</div>` +
        `<div class="help-limits">` + field("strong_help_chat_limit", "helpChatLimit", "", null, "number") + field("strong_help_day_limit", "helpDayLimit", "", null, "number") +
        field("strong_help_month_limit", "helpMonthLimit", "", null, "number") + field("strong_help_calls", "helpCallsLimit", "", null, "number") + `</div>` +
        `<p class="settings-description">${escape(t("helpLimitsHelp"))} <span id="help-spent">${escape(month())}</span></p>`;
    }
    const month = () => (spent == null ? "" : t("helpMonthSpent").replace("{spent}", () => money(spent)));

    /* The items of the chat's menu. */
    function menu(session) {
      if (!state.settings.strong_help || !state.current || session.id !== state.current.id) return [];
      return [["help-open", "zap", t("helpMenu")], ...(session.help?.muted ? [["help-unmute", "bell", t("helpOfferAgain")]] : [])];
    }

    async function handle(action, data, button) {
      const name = { "help-open": "prepare", "help-ask": "ask", "help-no": "no", "help-mute": "mute", "help-unmute": "unmute", "help-stop": "stop", "help-text": "text" }[action];
      if (!name || !state.current) return false;
      const args = { id: state.current.id, action: name, ...(data.offer ? { offer: data.offer } : {}) };
      if (name === "text") {
        if (shown.text == null) shown.text = (await rpc("help", args)).text;
        shown.open = !shown.open;
        render();
        return true;
      }
      if (action === "help-open" || action === "help-unmute") host.closePopover();
      button.disabled = true;
      try { await rpc("help", args); }
      finally { button.disabled = false; }
      return true;
    }
    return { render, advice, settings, menu, handle };
  } };
})();
