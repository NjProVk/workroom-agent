/* Two chats side by side (Settings -> Appearance, "Split view"): another chat, or one of this
   chat's subagents, in a pane beside the open one. The chat in the pane is live, as the open one
   is, and a short field under it sends it messages; "Open here" makes it the main chat. */
window.SplitView = (function splitView() {
  "use strict";
  return { create(host) {
    const { state, rpc, t, escape, icon, toast, transcript, codeField, draftInto, selectSession, isBusy, closePopover, chatModel, keepDraft, engineRpc } = host;  // and subagentWrite()
    const $ = (selector) => document.querySelector(selector);
    const RUNNING = ["running", "starting", "waiting"];

    async function open(kind, id) {
      if (state.settings.split_view === false) return;
      if (kind === "chat" && id === state.current?.id) {
        toast(t("splitSameChat"), true);
        return;
      }
      if (kind === "chat") {
        const session = await rpc("get_session", { id, beside: true });
        state.split = { kind, id, session };
        await rpc("split_watch", { id });
      } else {
        await host.agentReady(id);
        state.split = { kind, id, chat: state.current?.id };
        await rpc("split_watch", { id: null });
      }
      render();
    }
    async function close() {
      if (!state.split) return;
      const wasChat = state.split.kind === "chat";
      state.split = null;
      render();
      if (wasChat) await rpc("split_watch", { id: null }).catch(() => {});
    }

    /* A live update of the chat in the pane. */
    function receive(session) {
      if (state.split?.kind !== "chat" || state.split.id !== session.id) return false;
      state.split.session = session;
      render();
      return true;
    }

    function render() {
      const pane = $("#split-pane");
      const split = state.settings.split_view === false ? null : state.split;
      // A subagent belongs to the chat it ran in; another chat's subagent is not shown here.
      const agent = split?.kind === "agent" ? (split.chat === state.current?.id ? state.current?.subagents?.[split.id] : null) : null;
      const session = split?.kind === "chat" ? split.session : null;
      const shown = !!(session || agent);
      pane.classList.toggle("hidden", !shown);
      pane.parentElement.classList.toggle("has-split", shown);
      if (!shown) return;
      // The width chosen, but never more than about a third of the window: in a narrow window the
      // open chat keeps room to be read and written in.
      pane.style.width = `min(${Math.max(320, Number(state.settings.split_width) || 520)}px, max(300px, 36vw))`;
      if (!pane.querySelector(".split-body")) {
        pane.innerHTML = `<header class="split-head"></header><div class="split-info"></div><div class="split-body"><div class="split-messages"></div></div><footer class="split-foot"></footer>`;
        pane.querySelector(".split-messages")._markup = null;
      }
      const running = session ? RUNNING.includes(session.status) : agent?.status === "running";
      const title = session ? session.title || t("untitled") : agent.name;
      const where = session ? host.folderName(session.project) : t("splitSubagent");
      Transcript.markup(pane.querySelector(".split-head"),
        `<span class="split-title">${running ? '<span class="spinner"></span>' : icon(session ? "chat" : "agents")}` +
        `<span><strong title="${escape(title)}">${escape(title)}</strong><small>${escape(where)}</small></span></span>` +
        (session ? `<button class="icon-button small" data-action="split-main" title="${escape(t("splitOpenHere"))}" aria-label="${escape(t("splitOpenHere"))}">${icon(host.paneSide() === "left" ? "arrow-right" : "arrow-left")}</button>` : "") +
        `<button class="icon-button small" data-action="split-close" title="${escape(t("close"))}" aria-label="${escape(t("close"))}">${icon("close")}</button>`);
      // Under the title: a subagent's figures, what its model does now and its buttons (as in its
      // tab); a chat's question waiting for the user, which is answered where the chat is open.
      const question = session?.question, server = !question && session?.server ? host.serverSays(session.server) : null;
      const waits = question ? ["shield", t("splitWaiting"), question.view?.title || question.message || "", t("splitAnswer")]
        : server && [server[0], server[1], "", t("splitOpenHere")]; // its model's server does not answer: the card with the buttons is where the chat is open
      const info = agent ? ["", ...host.subagentInfo(agent)]
        : [waits ? `<div class="split-waiting">${icon(waits[0])}<span><strong>${escape(waits[1])}</strong>${waits[2] ? `<small>${escape(waits[2])}</small>` : ""}</span>` +
          `<button class="btn primary small" data-action="split-main">${escape(waits[3])}</button></div>` : "", "", ""];
      const infoNode = pane.querySelector(".split-info");
      // The figures change all the time; the buttons under them stay the ones being pressed.
      if (!infoNode.firstElementChild) infoNode.innerHTML = "<div></div><div></div><div></div>";
      info.forEach((part, index) => Transcript.markup(infoNode.children[index], part));
      infoNode.hidden = !info.some(Boolean);
      const list = pane.querySelector(".split-messages");
      const scroller = pane.querySelector(".split-body");
      const tail = Tail.of(scroller), reading = session ? session.id : agent.id;
      if (scroller.dataset.reading !== reading) {
        scroller.dataset.reading = reading;
        tail.on = true;
      }
      // A subagent beside the chat is written to as in its own tab (Settings -> Subagents).
      const write = host.subagentWrite();
      if (agent && !agent.messages) host.agentTranscript(agent);
      list.dataset.waiting = agent && !agent.messages ? t("loading") : "";
      transcript.update(list, (session ? session.messages : write.messages(agent)) || [],
        { id: session ? session.id : state.current.id, name: session ? "Workroom Agent" : agent.name, editable: false,
          ...(agent ? { agent: agent.id, writable: write.on(agent) } : {}) });
      tail.follow();
      const foot = pane.querySelector(".split-foot");
      if (session) {
        if (!foot.querySelector("#split-prompt"))
          foot.innerHTML = `<textarea id="split-prompt" rows="2" placeholder="${escape(t("splitPlaceholder"))}"></textarea>` +
            `<div class="split-actions"><button class="btn small hidden" data-action="split-stop">${icon("stop")}${escape(t("splitStop"))}</button>` +
            `<button class="btn primary small" data-action="split-send">${icon("arrow-up")}${escape(t("splitSend"))}</button></div>`;
        // The field holds the draft of the chat it is under, the same one its own field would.
        const field = foot.querySelector("#split-prompt");
        codeField(field);
        if (field.dataset.chat !== session.id) {
          field.dataset.chat = session.id;
          draftInto(field, state.drafts[session.id]);
        }
        foot.querySelector('[data-action="split-stop"]').classList.toggle("hidden", !running);
        foot.hidden = false;
      } else {
        if (!foot.querySelector(".subagent-compose")) foot.innerHTML = write.markup();
        write.update(foot.querySelector(".subagent-compose"), agent);
        foot.hidden = foot.querySelector(".subagent-compose").hidden;
      }
    }

    async function send() {
      const field = $("#split-prompt");
      const text = field?.value.trim();
      if (!text || sending || state.split?.kind !== "chat") return;
      const { id, session: chat } = state.split;
      sending = true;
      write(id, "");
      field.focus();
      const back = () => {
        const typed = state.drafts[id]?.text || "";
        write(id, typed.trim() ? `${text}\n\n${typed}` : text);
      };
      try {
        // Sent from the pane: the open chat stays the one in front.
        const sent = await engineRpc("send", { id, text, split: true, model: chatModel(chat),
          permission_mode: chat.options?.permission_mode || state.settings.permission_mode }); // never the open chat's
        if (sent) receive(sent);
        else back();
      } catch (error) {
        back();
        toast(error.message, true);
      } finally {
        sending = false;
      }
    }
    let sending = false;
    function write(id, text) {
      keepDraft(id, text);
      const field = $("#split-prompt");
      if (field?.dataset.chat === id) field.value = text;
    }

    async function handle(action, data) {
      switch (action) {
        case "split-open":
          closePopover();  // the chat's menu it was chosen from
          await open("chat", data.id);
          return true;
        case "split-agent":
          closePopover();
          await open("agent", data.id);
          return true;
        case "split-close":
          await close();
          return true;
        case "split-main": {
          const id = state.split?.id;
          await close();
          if (id) await selectSession(id);
          return true;
        }
        case "split-send":
          await send();
          return true;
        case "split-stop":
          if (state.split?.kind === "chat") await rpc("cancel", { id: state.split.id });
          return true;
        default:
          return false;
      }
    }
    let saving = 0;
    document.addEventListener("input", (event) => {
      if (event.target?.id !== "split-prompt") return;
      const { value, dataset: { chat } } = event.target;
      state.drafts[chat] = { attachments: [], ...state.drafts[chat], text: value };
      clearTimeout(saving);
      saving = setTimeout(() => keepDraft(chat, state.drafts[chat].text), 600);
    });
    document.addEventListener("keydown", (event) => {
      if (CodeBlocks.whole(event.target)?.id === "split-prompt" && host.sends(event) && !isBusy()) {
        event.preventDefault();
        send();
      }
    });

    return { open, close, receive, render, handle };
  } };
})();
