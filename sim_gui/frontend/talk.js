/* Chats that write to each other (Settings -> Agent, sim_gui/chat_talk.py). Here: the strip above the message box of a chat
   that waits for another's word or is waited for, what two agents wrote as one card in both chats, the mark of a waiting
   chat in the list, the section in Settings, and the offer to give a chat of an earlier version the tools of now. */
window.ChatTalk = (function chatTalk() {
  "use strict";
  // How a chat is called in the fifteen languages: what tells a message about another chat from one with the same word in it.
  const CALLED = /\b(chats?|sessions?|czat\w*|sesj\w*|sitzung\w*|sesi[oó]n\w*|sess(ão|ões)|discussion\w*|phiên|cuộc trò chuyện)\b|чат|сесс|сесі|دردشة|محادثة|جلسة|چیٹ|سیشن|चैट|सत्र|सेशन|চ্যাট|সেশন|채팅|대화|세션|聊天|会话|对话/i;
  return { create(host) {
    const { state, rpc, t, escape, icon, setMarkup, field, clock, ask, toast } = host;
    const $ = (selector) => document.querySelector(selector);
    const fill = (key, values) => Object.entries(values).reduce((text, [name, value]) => text.replace(`{${name}}`, () => value), escape(t(key)));
    const title = (id, kept = "") => state.sessions.find((one) => one.id === id)?.title || kept || t("untitled");
    const named = (key, id, kept) => fill(key, { name: `<bdi>${escape(title(id, kept))}</bdi>` });
    const time = (at) => escape(clock(new Date(at * 1000), false, true));
    const there = (id) => state.sessions.some((one) => one.id === id);

    /* A strip for each chat that waits for this one or is waited for. */
    function render() {
      const box = $("#talk-bars"), holds = state.current?.holds || [];
      box.classList.toggle("hidden", !holds.length);
      setMarkup(box, holds.map((hold) => {
        const mine = hold.by === state.current.id, other = mine ? hold.to : hold.by;
        return `<div class="talk-bar"><button type="button" class="goal-main" data-action="session" data-id="${escape(other)}" title="${escape(t("talkOpen"))}">` +
          `<span class="goal-mark">${icon("pause")}</span><span class="goal-text"><strong>${named(mine ? "talkWaitsYou" : "talkWaitsThem", other)}</strong>` +
          `<small title="${escape(hold.what)}"><bdi>${escape(hold.what)}</bdi> · ${fill("talkSince", { time: time(hold.since) })}</small></span></button>` +
          `<button type="button" class="btn${mine ? " primary" : ""}" data-action="talk-${mine ? "done" : "lift"}" data-hold="${escape(hold.id)}">${mine ? icon("check") : ""}${escape(t(mine ? "talkDone" : "talkLift"))}</button></div>`;
      }).join(""));
    }
    /* Under a chat's name in the list: whose word it waits for. */
    function waits(session) {
      const hold = (session.holds || []).find((one) => one.to === session.id);
      return hold ? `<small class="row-waits">${icon("pause")}<span>${named("talkRowWaits", hold.by)}</span></small>` : "";
    }

    // What a chat hands over may be long: its beginning, and the rest at a press.
    const long = (text) => text.length > 700 || (text.match(/\n/g) || []).length > 9;
    function rows(lines, id, kept, waiting) {
      return `<ol class="talk-rows">${lines.map(([at, who, text]) => `<li><time>${time(at)}</time><span class="talk-who${who === "me" ? "" : " them"}"><bdi>${escape(who === "me" ? t("talkHere") : title(id, kept))}</bdi></span>` +
        `<div class="talk-said"><span class="talk-text${long(text) ? " cut" : ""}" dir="auto">${escape(text)}</span>${long(text) ? `<button type="button" class="tool-more" data-action="talk-more">${escape(t("showMore"))}</button>` : ""}</div></li>`).join("")}${waiting ? `<li class="talk-waits"><span class="spinner"></span><span></span><span class="talk-text">${escape(t("talkWaiting"))}</span></li>` : ""}</ol>`;
    }
    const head = (words, id) => `<header>${icon("chat")}<span>${words}</span>${there(id) ? `<button type="button" class="btn" data-action="session" data-id="${escape(id)}">${escape(t("talkOpen"))}${icon("arrow-up-right")}</button>` : ""}</header>`;
    /* What this chat's agent wrote to another and what came back: calls that follow each other are one talk. */
    function card(node, blocks) {
      const { chat, title: kept } = blocks[0].talk;
      setMarkup(node, head(named("talkWith", chat, kept), chat) + rows(blocks.flatMap((block) => block.talk.rows), chat, kept, blocks.some((block) => block.talk.waits && block.state === "running")) +
        (blocks.at(-1).talk.quiet ? `<p class="talk-pending">${escape(t("talkQuiet"))}</p>` : ""));
    }
    /* A message from another chat, in the place of one of the user's. */
    function message(node, row) {
      const { id, title: kept, at, text, hold, lifted } = row.chat;
      node.innerHTML = `<section class="talk-card">${head(named(lifted ? "talkLifted" : hold ? "talkAskedBy" : "talkFrom", id, kept), id)}${lifted ? "" : rows([[at, "them", text]], id, kept)}` +
        `${row.pending ? `<p class="talk-pending">${escape(t("talkPending"))}</p>` : ""}</section>`;
    }

    /* Settings -> Agent: whether the user is asked, how much two agents may write alone, and what was allowed for good. */
    function settings() {
      rpc("chat_talk", { action: "pairs" }).then((told) => lasting(told?.pairs || [])).catch(() => {});
      return field("chat_talk", "talkMode", "talkModeHelp", ["ask", "always", "off"].map((mode) => [mode, t("talkMode_" + mode)])) + field("chat_talk_limit", "talkLimit", "talkLimitHelp", null, "number") +
        `<div class="talk-pairs" id="talk-pairs"></div>`;
    }
    function lasting(pairs) {
      const box = $("#talk-pairs");
      if (box) setMarkup(box, pairs.length ? `<strong>${escape(t("talkPairs"))}</strong><ul>${pairs.map(({ chats, titles }) =>
        `<li><span><bdi>${escape(titles[0])}</bdi> ↔ <bdi>${escape(titles[1])}</bdi></span><button type="button" class="btn small" data-action="talk-forget" data-chats="${escape(chats.join(" "))}">${escape(t("talkForget"))}</button></li>`).join("")}</ul>` : "");
    }

    /* A chat keeps the tools it began with, or its server would read it anew: the newer ones come at the user's word. */
    const older = () => !!state.current?.messages?.length && Number(state.current.began ?? state.began) < Number(state.began);
    const menu = (session) => (session.id === state.current?.id && older() ? [["tools-renew", "refresh", t("toolsRenew")]] : []);
    async function renew() {
      await rpc("chat_talk", { id: state.current.id, action: "renew" });
      state.current.began = state.began;
    }
    const asIs = new Set(); // older chats whose user wants them as they are: asked once
    const inWords = (text) => (text || "").toLocaleLowerCase().match(/[\p{L}\p{N}\p{M}]+/gu) || [];
    /* Whether the message asks for what the agent of an older chat cannot do yet: it speaks of a chat and names one there is.
       A name changes its ending in a sentence ("the chat with the game"), and some languages put no spaces between words. */
    function names(text) {
      if (!older() || asIs.has(state.current.id) || state.settings.chat_talk === "off" || !CALLED.test(text)) return false;
      const whole = text.toLocaleLowerCase(), said = inWords(text).filter((word) => !CALLED.test(word));
      return state.sessions.some((one) => one.id !== state.current.id && !one.archived && inWords(one.title).some((word) => word.length > 2 && !CALLED.test(word) &&
        (/[\p{Script=Han}\p{Script=Hangul}]/u.test(word) ? whole.includes(word) : said.some((other) => other.startsWith(word.slice(0, Math.max(3, word.length - 2)))))));
    }
    /* False when the user thought better of sending. */
    async function before(text) {
      if (!names(text)) return true;
      const chat = state.current.id;
      const answer = await ask({ title: t("toolsRenewAsk"), text: t("toolsRenewText"), yes: t("toolsRenewSend"), other: t("toolsRenewNo"), danger: false, first: true });
      if (answer === true) await renew();
      if (answer === "other") asIs.add(chat);
      return !!answer;
    }

    async function handle(action, data, button) {
      if (action === "tools-renew") {
        host.closePopover();
        if (!await ask({ title: t("toolsRenew"), text: t("toolsRenewText"), yes: t("toolsRenewYes"), danger: false })) return true;
        await renew();
        toast(t("toolsRenewed"));
        return true;
      }
      if (action === "talk-more") {
        button.previousElementSibling.classList.remove("cut");
        button.remove();
        return true;
      }
      if (action === "talk-forget") {
        lasting((await rpc("chat_talk", { action: "forget", chats: data.chats.split(" ") })).pairs);
        return true;
      }
      const name = { "talk-done": "done", "talk-lift": "lift" }[action];
      if (!name || !state.current) return false;
      button.disabled = true;
      try { await rpc("chat_talk", { id: state.current.id, action: name, hold: data.hold }); }
      finally { button.disabled = false; }
      return true;
    }
    return { render, waits, card, message, settings, menu, before, handle };
  } };
})();
