/* Workspaces and their chats, one tree. A chat without a workspace sits under "Chats". */
"use strict";
window.Sidebar = (() => {
  function create({ state, t, escape, icon, plural, basename, setMarkup }) {
    const running = (session) => ["running", "starting", "waiting"].includes(session.status);

    function age(value) {
      const minutes = Math.max(0, Math.floor((Date.now() - new Date(value).getTime()) / 60000));
      if (minutes < 1) return t("timeNow");
      if (minutes < 60) return minutes + " " + t("timeMinutes");
      if (minutes < 1440) return Math.floor(minutes / 60) + " " + t("timeHours");
      return Math.floor(minutes / 1440) + " " + t("timeDays");
    }

    function row(session, nested) {
      const status = session.status === "waiting"
        ? `<span class="row-state waiting" title="${escape(t("waiting"))}">${icon("shield")}</span>`
        : running(session) ? `<span class="row-running" title="${escape(t("running"))}"></span>` : "";
      const place = nested ? "" : `<small>${escape(session.temporary ? t("temporaryFolder") : basename(session.project))}</small>`;
      // Several chats chosen at once (Ctrl or Shift and a click): each row shows a tick box.
      const choosing = state.selected?.size > 0;
      const chosen = choosing && state.selected.has(session.id);
      return `<button class="session-row ${session.id === state.current?.id ? "active" : ""}${chosen ? " selected" : ""}" data-action="session" data-id="${escape(session.id)}" title="${escape(session.description || session.title)}"${choosing ? ` aria-pressed="${chosen}"` : ""}>` +
        (choosing ? `<span class="row-check" aria-hidden="true">${chosen ? icon("check") : ""}</span>` : "") +
        `<span class="session-row-text"><strong>${session.parent_id ? `<span class="row-child" title="${escape(t("subSession"))}">↳</span>` : ""}${escape(session.title || t("untitled"))}</strong>${place}</span>` +
        `${session.pinned ? `<span class="pin">${icon("pin")}</span>` : ""}${status}` +
        // A message begun here and not sent (Settings -> Appearance): a pencil.
        `${state.settings.show_draft_marks !== false && session.id !== state.current?.id && state.drafts?.[session.id]?.text?.trim()
          ? `<span class="row-draft" title="${escape(t("draftMark"))}" aria-label="${escape(t("draftMark"))}">${icon("edit")}</span>` : ""}` +
        // A turn ended here while another chat was open: a dot until this chat is opened.
        `${session.unread && !running(session) ? `<span class="row-unread" title="${escape(t("unreadAnswer"))}" aria-label="${escape(t("unreadAnswer"))}"></span>` : ""}` +
        `<time>${escape(age(session.updated))}</time></button>`;
    }

    const order = (a, b) => Number(b.pinned) - Number(a.pinned) || (a.updated < b.updated ? 1 : a.updated > b.updated ? -1 : 0);

    function workspace(space, sessions) {
      const collapsed = (state.settings.collapsed_workspaces || []).includes(space.id);
      const active = state.settings.active_workspace === space.id;
      const folders = space.folders.length > 1 ? plural("folders", space.folders.length) : basename(space.folders[0]);
      const id = `data-id="${escape(space.id)}"`;
      return `<section class="workspace-group">` +
        `<div class="workspace-row ${active ? "active" : ""}" data-workspace="${escape(space.id)}">` +
        `<button class="workspace-toggle" data-action="workspace-toggle" ${id} aria-expanded="${!collapsed}" title="${escape(space.folders.join("\n"))}">` +
        `${icon(collapsed ? "chevron-right" : "chevron-down")}${icon("folder")}<span class="workspace-name"><strong>${escape(space.name)}</strong><small>${escape(folders)}</small></span></button>` +
        `<button class="icon-button small" data-action="workspace-chat" ${id} title="${escape(t("newChatHere"))}" aria-label="${escape(t("newChatHere"))}">${icon("plus")}</button>` +
        `<button class="icon-button small" data-action="workspace-more" ${id} title="${escape(t("workspaceActions"))}" aria-label="${escape(t("workspaceActions"))}">${icon("more")}</button></div>` +
        (collapsed ? "" : `<div class="workspace-chats">${sessions.map((session) => row(session, true)).join("") ||
          `<button class="workspace-empty" data-action="workspace-chat" ${id}>${escape(t("workspaceNoChats"))}</button>`}</div>`) +
        `</section>`;
    }

    /* The chats in the order the sidebar shows them, for choosing a run of them with Shift. */
    function visibleOrder() {
      const spaces = state.settings.workspaces || [];
      const known = new Set(spaces.map((space) => space.id));
      const sessions = state.sessions.filter((session) => !!session.archived === state.archive).sort(order);
      if (state.archive) return sessions.map((session) => session.id);
      const collapsed = new Set(state.settings.collapsed_workspaces || []);
      return [...spaces.filter((space) => !collapsed.has(space.id)).flatMap((space) => sessions.filter((session) => session.workspace_id === space.id)),
        ...sessions.filter((session) => !known.has(session.workspace_id))].map((session) => session.id);
    }

    function render(target) {
      const spaces = state.settings.workspaces || [];
      const known = new Set(spaces.map((space) => space.id));
      const sessions = state.sessions.filter((session) => !!session.archived === state.archive).sort(order);
      if (state.archive) {
        setMarkup(target, sessions.map((session) => row(session, false)).join("") ||
          `<div class="sidebar-empty">${escape(t("noArchive"))}</div>`);
        return;
      }
      const loose = sessions.filter((session) => !known.has(session.workspace_id));
      const groups = spaces.map((space) => workspace(space, sessions.filter((session) => session.workspace_id === space.id))).join("");
      const hint = spaces.length ? "" :
        `<button class="workspace-hint" data-action="workspace-edit">${icon("folder-plus")}<span><strong>${escape(t("workspaceNew"))}</strong><small>${escape(t("workspaceHint"))}</small></span></button>`;
      const chats = loose.length ? `<div class="tree-heading">${escape(t("recentSessions"))}</div>${loose.map((session) => row(session, false)).join("")}` :
        (spaces.length ? "" : `<div class="sidebar-empty">${escape(t("emptySessions"))}</div>`);
      setMarkup(target, groups + hint + chats);
    }

    return { render, visibleOrder };
  }
  return { create };
})();
