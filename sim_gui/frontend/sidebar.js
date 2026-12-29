/* Workspaces and their chats, one tree. A chat without a workspace sits under "Chats". */
"use strict";
window.Sidebar = (() => {
  const running = (session) => ["running", "starting", "waiting"].includes(session.status);
  /* Somebody works in a chat, or asks for the user's word there: its agent, or a subagent that goes on after the answer. */
  const atWork = (session) => running(session) || session.agents_running > 0;
  const asks = (session) => session.status === "waiting" || session.asks;

  const WANTS = { allow: ["shield", "wantsAllow"], change: ["edit", "wantsChange"], answer: ["question", "wantsAnswer"], plan: ["plan", "wantsPlan"], review: ["diff", "wantsReview"], server: ["plug", "wantsServer"] };
  const SHOWN = 3;

  function create({ state, t, escape, icon, plural, folderName, formatNumber, filled, keyOf, waits = () => "" }) {

    function age(value) {
      const minutes = Math.max(0, Math.floor((Date.now() - new Date(value).getTime()) / 60000));
      if (minutes < 1) return t("timeNow");
      if (minutes < 60) return minutes + " " + t("timeMinutes");
      if (minutes < 1440) return Math.floor(minutes / 60) + " " + t("timeHours");
      return Math.floor(minutes / 1440) + " " + t("timeDays");
    }

    /* What stands under a name, with what goes on there after it; the name gives way when both do not fit. */
    const place = (name, more = "", title = "") => more
      ? `<small class="row-place"><span>${escape(name)}</span><b class="row-agents"${title ? ` title="${escape(title)}"` : ""}>${escape(more)}</b></small>` : `<small>${escape(name)}</small>`;

    function row(session, nested) {
      const agents = session.agents_running || 0, working = agents ? t("rowAgentsHelp").replace("{count}", formatNumber(agents)) : "";
      const status = asks(session)
        ? `<span class="row-state waiting" title="${escape(t("waiting"))}">${icon("shield")}</span>`
        : state.actionsAsk?.has(session.id) ? `<span class="row-state waiting" title="${escape(t("shownAsking"))}">${icon("question")}</span>`
        : atWork(session) ? `<span class="row-running" title="${escape(running(session) ? t("running") : working)}"></span>` : "";
      const waiting = waits(session), words = !waiting && !nested;
      const under = waiting || (nested ? "" : place(session.temporary ? t("temporaryFolder") : folderName(session.project), agents ? plural("rowAgents", agents) : "", working));
      // A row with no room for the words: the sign of the "Subagents" tab and the number.
      const mark = agents && !words ? `<span class="row-agents short" role="img" title="${escape(working)}" aria-label="${escape(working)}">${icon("agents")}<b>${formatNumber(agents)}</b></span>` : "";
      // Several chats chosen at once (Ctrl or Shift and a click): each row shows a tick box.
      const choosing = state.selected?.size > 0;
      const chosen = choosing && state.selected.has(session.id);
      return `<button class="session-row ${session.id === state.current?.id ? "active" : ""}${chosen ? " selected" : ""}" data-action="session" data-id="${escape(session.id)}" title="${escape(session.description || session.title)}"${session.id === state.current?.id ? ' aria-current="true"' : ""}${choosing ? ` aria-pressed="${chosen}"` : ""}>` +
        (choosing ? `<span class="row-check" aria-hidden="true">${chosen ? icon("check") : ""}</span>` : "") +
        `<span class="session-row-text"><strong>${session.parent_id ? `<span class="row-child" title="${escape(t("subSession"))}">↳</span>` : ""}${escape(session.title || t("untitled"))}</strong>${under}</span>` +
        `${session.pinned ? `<span class="pin">${icon("pin")}</span>` : ""}${mark}${status}` +
        // A message begun here and not sent (Settings -> Appearance): a pencil.
        `${state.settings.show_draft_marks !== false && session.id !== state.current?.id && state.drafts?.[session.id]?.text?.trim()
          ? `<span class="row-draft" title="${escape(t("draftMark"))}" aria-label="${escape(t("draftMark"))}">${icon("edit")}</span>` : ""}` +
        // A turn ended here while another chat was open: a dot until this chat is opened.
        `${session.unread && !running(session) ? `<span class="row-unread" title="${escape(t("unreadAnswer"))}" aria-label="${escape(t("unreadAnswer"))}"></span>` : ""}` +
        `<time>${escape(age(session.updated))}</time></button>`;
    }

    const order = (a, b) => Number(b.pinned) - Number(a.pinned) || (a.updated < b.updated ? 1 : a.updated > b.updated ? -1 : 0);
    /* The chats in their order. While a hand moves over the list none goes up from under it and one that has just come waits:
       they take their places once the hand has gone, or has lain still for a while: a chat that a schedule began is to be seen. */
    const REST = 5000;
    let shown = { archive: null, places: new Map(), above: new Set() };
    function listed() {
      const { archive, places } = shown, again = () => render(document.querySelector("#sessions"));
      const held = ["#sessions", "#waiting-chats"].map((list) => Aim.holds(list, again, REST)).some(Boolean) && archive === state.archive;
      // Those that wait for the user stand above the list, and not in it. The chat before one's eyes says itself what it wants: when it alone waits, the list stays where it is.
      if (!held) {
        const waits = waiting();
        shown.above = new Set(waits.length === 1 && waits[0].id === state.current?.id ? [] : waits.map(({ id }) => id));
      }
      const sessions = state.sessions.filter((session) => !!session.archived === state.archive && (state.archive || !shown.above.has(session.id))).sort(order);
      if (held)
        return sessions.filter(({ id }) => places.has(id) || id === state.current?.id).sort((a, b) => (places.get(a.id) ?? -1) - (places.get(b.id) ?? -1));
      shown = { archive: state.archive, above: shown.above, places: new Map(sessions.map(({ id }, at) => [id, at])) };
      return sessions;
    }
    const waiting = () => state.sessions.filter((session) => session.wants).sort((a, b) => a.wants.since - b.wants.since);
    /* A chat that waits: what for, and for how long. */
    function wanting(session) {
      const [sign, key] = WANTS[session.wants?.kind] || WANTS.allow, words = session.wants ? filled(key, { what: session.wants.what }) : "";
      return `<button class="session-row ${session.id === state.current?.id ? "active" : ""}" data-action="session" data-id="${escape(session.id)}" title="${escape(`${session.title || t("untitled")}\n${words}`)}">` +
        `<span class="session-row-text"><strong>${escape(session.title || t("untitled"))}</strong><small class="row-wants">${words ? icon(sign) : ""}<span>${escape(words)}</span></small></span>` +
        `<time>${session.wants ? escape(age(session.wants.since * 1000)) : ""}</time></button>`;
    }
    /* The block above the list. In a low window it is one line, and its press opens the rows beside it. */
    const low = matchMedia("(max-height: 819px)");
    low.addEventListener("change", () => render(document.querySelector("#sessions")));
    function above(target) {
      const rows = [...shown.above].map((id) => state.sessions.find((session) => session.id === id)).filter(Boolean);
      target.classList.toggle("hidden", !rows.length || state.archive);
      if (!rows.length || state.archive) return draw(target, []);
      // The open chat is always among those that are seen.
      const key = keyOf(), few = rows.filter((session, at) => at < SHOWN || session.id === state.current?.id), more = rows.length - few.length, all = state.waitingAll || !more;
      const head = `<button class="waiting-head" data-action="${low.matches ? "waiting-list" : "next-waiting"}">${escape(t("waitForYou"))} <b>${formatNumber(rows.length)}</b>${key ? `<span>${escape(filled("waitNext", { key }))}</span>` : ""}</button>`;
      draw(target, [{ key: "head", html: head }, ...(low.matches ? [] : [...(all ? rows : few).map((session) => ({ key: session.id, html: wanting(session) })),
        ...(more ? [{ key: "more", html: `<button class="waiting-more" data-action="waiting-more">${escape(all ? t("waitFewer") : filled("waitMore", { count: more }))}</button>` }] : [])])]);
    }

    function workspace(space, sessions) {
      const collapsed = (state.settings.collapsed_workspaces || []).includes(space.id);
      const active = state.settings.active_workspace === space.id;
      const folders = space.folders.length > 1 ? plural("folders", space.folders.length) : folderName(space.folders[0]);
      // Folded, its chats are out of sight: what matters most of what goes on in them is said here.
      const inside = !collapsed ? "" : sessions.some((session) => asks(session) || state.actionsAsk?.has(session.id)) ? t("shownAsking")
        : sessions.some(atWork) ? t("running") : sessions.some((session) => session.unread) ? t("unreadAnswer") : "";
      const id = `data-id="${escape(space.id)}"`;
      const group = `<section class="workspace-group">` +
        `<div class="workspace-row ${active ? "active" : ""}" data-workspace="${escape(space.id)}">` +
        `<button class="workspace-toggle" data-action="workspace-toggle" ${id} aria-expanded="${!collapsed}" title="${escape(space.folders.join("\n"))}">` +
        `${icon(collapsed ? "chevron-right" : "chevron-down")}${icon("folder")}<span class="workspace-name"><strong>${escape(space.name)}</strong>${place(folders, inside)}</span></button>` +
        `<button class="icon-button small" data-action="workspace-chat" ${id} title="${escape(t("newChatHere"))}" aria-label="${escape(t("newChatHere"))}">${icon("plus")}</button>` +
        `<button class="icon-button small" data-action="workspace-more" ${id} title="${escape(t("workspaceActions"))}" aria-label="${escape(t("workspaceActions"))}">${icon("more")}</button></div>` +
        (collapsed ? "" : `<div class="workspace-chats"></div>`) + `</section>`;
      return { key: "space " + space.id, html: group, inside: ".workspace-chats", rows: collapsed ? null : sessions.length ? rows(sessions, true)
        : [{ key: "none", html: `<button class="workspace-empty" data-action="workspace-chat" ${id}>${escape(t("workspaceNoChats"))}</button>` }] };
    }
    const rows = (sessions, nested) => sessions.map((session) => ({ key: session.id, html: row(session, nested) }));

    /* Each row is an element of its own, kept while it stays the same: with a thousand chats one that
       starts or ends draws one row. inside: where a group's own rows go. */
    function draw(target, items) {
      const known = target._rows || new Map(), now = target._rows = new Map();
      for (const { key, html, inside, rows: own } of items) {
        let entry = known.get(key);
        if (entry?.html !== html) {
          const box = document.createElement("template");
          box.innerHTML = html;
          entry = { html, node: box.content.firstElementChild };
        }
        now.set(key, entry);
        if (own) draw(entry.node.querySelector(inside), own);
      }
      Transcript.reconcile(target, [...now.values()].map((entry) => entry.node));
    }

    /* The chats in the order the sidebar shows them, for choosing a run of them with Shift. */
    function visibleOrder() {
      const spaces = state.settings.workspaces || [];
      const known = new Set(spaces.map((space) => space.id));
      const sessions = listed();
      if (state.archive) return sessions.map((session) => session.id);
      const collapsed = new Set(state.settings.collapsed_workspaces || []);
      return [...spaces.filter((space) => !collapsed.has(space.id)).flatMap((space) => sessions.filter((session) => session.workspace_id === space.id)),
        ...sessions.filter((session) => !known.has(session.workspace_id))].map((session) => session.id);
    }

    function render(target) {
      const spaces = state.settings.workspaces || [];
      const known = new Set(spaces.map((space) => space.id));
      const sessions = listed();
      above(document.querySelector("#waiting-chats"));
      if (state.archive) {
        draw(target, sessions.length ? rows(sessions, false) : [{ key: "none", html: `<div class="sidebar-empty">${escape(t("noArchive"))}</div>` }]);
        return;
      }
      const loose = sessions.filter((session) => !known.has(session.workspace_id));
      const groups = spaces.map((space) => workspace(space, sessions.filter((session) => session.workspace_id === space.id)));
      const hint = spaces.length ? [] : [{ key: "hint", html:
        `<button class="workspace-hint" data-action="workspace-edit">${icon("folder-plus")}<span><strong>${escape(t("workspaceNew"))}</strong><small>${escape(t("workspaceHint"))}</small></span></button>` }];
      const chats = loose.length ? [{ key: "heading", html: `<div class="tree-heading">${escape(t("recentSessions"))}</div>` }, ...rows(loose, false)] :
        (spaces.length ? [] : [{ key: "none", html: `<div class="sidebar-empty">${escape(t("emptySessions"))}</div>` }]);
      draw(target, [...groups, ...hint, ...chats]);
    }

    return { render, visibleOrder, waiting, waitingRows: () => waiting().map(wanting).join("") };
  }
  return { create, atWork };
})();
