/* Things around the chat that help follow long work (each can be switched off in Settings):
   the agent's task list above the message field (what todo_write last said), the chat's outline
   at its right edge (requests, errors, bookmarks, goals; a click goes there), and settings
   profiles (Settings -> Profiles, and a switcher under the message field). */
window.Workbench = (function workbench() {
  "use strict";
  return { create(host) {
    const { state, rpc, t, escape, icon, toast, popover, closePopover, renderSettings, applySettings, unsavedSettings, saveSettings, revealMessage, openSettings, ask } = host;
    const $ = (selector) => document.querySelector(selector);
    const read = (key, fallback) => {
      try {
        return JSON.parse(localStorage.getItem(key) ?? "null") ?? fallback;
      } catch {
        return fallback;
      }
    };
    const write = (key, value) => {
      try {
        localStorage.setItem(key, JSON.stringify(value));
      } catch {
        /* private window: kept for this visit only */
      }
    };

    /* -- The agent's task list ---------------------------------------------------------------- */
    let folded = read("todoFolded", false);
    // While the agent waits for an answer the list folds to its one line, for the question to have
    // the room; opened by hand then, it stays open until that question is answered.
    let openFor = "";
    const asking = () => state.current?.question?.id || "";
    function latestTodos() {
      const messages = state.current?.messages || [];
      // The newest list the agent wrote, in its last few answers.
      let answers = 0, later = false;
      for (let index = messages.length - 1; index >= 0 && answers < 6; index--) {
        const message = messages[index];
        if (message.role !== "assistant") {
          // A message of the user after the list: the list is of an earlier turn.
          later = later || (message.role === "user" && !message.automatic);
          continue;
        }
        answers++;
        const blocks = message.blocks || [];
        for (let at = blocks.length - 1; at >= 0; at--) {
          const block = blocks[at];
          if (block.type === "tool" && block.name === "todo_write" && Array.isArray(block.args?.todos) && block.state !== "error")
            return Object.assign(block.args.todos.filter((row) => row && typeof row === "object"), { earlier: later });
        }
      }
      return null;
    }
    function renderTodo() {
      const panel = $("#todo-panel");
      const todos = state.settings.show_todo_panel === false ? null : latestTodos();
      const running = ["running", "starting", "waiting"].includes(state.current?.status);
      const done = todos ? todos.filter((row) => row.status === "completed").length : 0;
      // Shown while there is work left, or while the turn that wrote it runs. With everything done
      // it is one line (nothing is left to read in the list), and it does not come back for a
      // later message of the user.
      const finished = !!todos?.length && done === todos.length;
      const shown = !!todos?.length && (!finished || (running && !todos.earlier));
      panel.classList.toggle("hidden", !shown);
      panel.classList.toggle("finished", shown && finished);
      if (!shown) return;
      if (finished) {
        Transcript.markup(panel, `<div class="todo-head"><span class="todo-ring" style="--done:100%"></span>` +
          `<strong>${escape(t("todoTitle"))} ${done}/${todos.length}</strong>${icon("check")}</div>`);
        return;
      }
      const current = todos.find((row) => row.status === "in_progress");
      // A model often leaves its last task open: once its turn is over nobody is at it, and the mark is at rest.
      const mark = (status) => status === "completed" ? icon("check") : status !== "in_progress" ? '<span class="todo-open"></span>'
        : running ? '<span class="todo-spin"></span>' : `<span class="todo-begun" role="img" title="${escape(t("todoBegun"))}" aria-label="${escape(t("todoBegun"))}"></span>`;
      const words = (row) => (row.status === "in_progress" && running && row.activeForm) || row.content || "";
      const shut = asking() ? openFor !== asking() : folded;
      Transcript.markup(panel,
        `<button class="todo-head" data-action="todo-fold" aria-expanded="${!shut}"><span class="todo-ring" style="--done:${Math.round((100 * done) / todos.length)}%"></span>` +
        `<strong>${escape(t("todoTitle"))} ${done}/${todos.length}</strong>` +
        `<span class="todo-now">${current ? escape(words(current)) : ""}</span>${icon(shut ? "chevron-right" : "chevron-down")}</button>` +
        (shut ? "" : `<ol class="todo-list">${todos.map((row) =>
          `<li class="todo-item ${escape(row.status || "pending")}">${mark(row.status)}<span>${escape(words(row))}</span></li>`).join("")}</ol>`));
    }

    /* -- The chat's outline -------------------------------------------------------------------- */
    let outlineFrame = 0;
    function marksOf(message) {
      const marks = [];
      if (message.role === "user" && !message.automatic) marks.push(message.goal ? "goal" : "user");
      if (message.role === "assistant") {
        const blocks = message.blocks || [];
        if (message.interrupted || blocks.some((block) => block.type === "error" || (block.type === "tool" && block.state === "error")))
          marks.push("error");
        if (blocks.some((block) => block.type === "notice" && String(block.key || "").startsWith("goal"))) marks.push("goal");
      }
      if (message.bookmark) marks.push("bookmark");
      return marks;
    }
    function snippetOf(message) {
      const text = message.role === "assistant"
        ? (message.blocks || []).filter((block) => block.type === "content").map((block) => block.text).join(" ")
        : message.text || "";
      return text.replace(/\s+/g, " ").trim().slice(0, 140);
    }
    function renderOutline() {
      cancelAnimationFrame(outlineFrame);
      outlineFrame = requestAnimationFrame(drawOutline);
    }
    /* The marks of a message, worked out once for as long as it stays the same message: a finished
       one does, and a long chat has thousands of them. */
    const known = new WeakMap();
    function outlineOf(message) {
      let found = known.get(message);
      if (!found || !message.complete && message.role === "assistant" || found.bookmark !== !!message.bookmark) {
        found = { bookmark: !!message.bookmark, marks: marksOf(message) };
        known.set(message, found);
      }
      return found;
    }
    let drawnFor = {}; // what the outline was last drawn for
    function drawOutline() {
      const strip = $("#chat-outline"), scroller = $("#conversation-scroll");
      const messages = state.current?.messages || [];
      const shown = state.settings.show_outline !== false && messages.length >= 6 && !!scroller;
      strip.classList.toggle("hidden", !shown);
      if (!shown) return;
      const total = Math.max(1, scroller.scrollHeight);
      const top = scroller.offsetTop, height = scroller.clientHeight;
      const marked = messages.filter((message) => outlineOf(message).marks.length);
      // While an answer grows, the marks move by less than a pixel with each piece of it: drawn anew
      // when there is something to see, or when the answer has ended.
      const key = [state.current.id, state.current.status, top, height, scroller.clientWidth, document.documentElement.lang,
        ...marked.map((message) => message.id + outlineOf(message).marks)].join();
      if (key === drawnFor.key && Math.abs(total - drawnFor.total) * height < 2 * total) return;
      drawnFor = { key, total };
      strip.style.top = top + "px";
      strip.style.height = height + "px";
      const rows = [];
      for (const message of marked) {
        const { marks } = outlineOf(message);
        const article = host.messageNode(message.id);
        if (!article) continue;
        const at = Math.min(97, Math.max(1, (100 * article.offsetTop) / total));
        const kind = ["error", "goal", "bookmark", "user"].find((name) => marks.includes(name));
        rows.push(`<button class="outline-mark ${kind}" style="top:${at}%" data-action="outline-jump" data-message="${escape(message.id)}" title="${escape(t("outline_" + kind) + (snippetOf(message) ? ": " + snippetOf(message) : ""))}" aria-label="${escape(t("outline_" + kind))}"></button>`);
      }
      // Marks only: the chat's own scrollbar beside them shows where the view is (a band of the
      // outline's own there looked like a second scrollbar).
      Transcript.markup(strip, rows.join(""));
    }
    addEventListener("resize", renderOutline);

    /* -- Settings profiles --------------------------------------------------------------------- */
    /* A profile holds what the fields show: what was changed and not saved is saved first, and said. */
    async function keepProfile(name, id) {
      const changed = unsavedSettings();
      if (changed && !await saveSettings()) return;
      // Taken by the press and not by the answer to it: Esc right after it has nothing to ask about.
      const field = id ? null : $("#profile-new-name");
      if (field) {
        host.used(field.id);
        field.value = "";
      }
      try {
        await applySettings(() => rpc("profile_save", { name, ...(id ? { id } : {}) }));
      } catch (error) {
        const again = $("#profile-new-name");
        if (field && again && !again.value) {
          again.value = name;
          again.dispatchEvent(new Event("input", { bubbles: true }));
        }
        throw error;
      }
      renderSettings();
      toast(t(changed ? "profileSavedChanged" : "profileSaved").replace("{name}", () => name));
    }
    const profiles = () => state.settings.settings_profiles || [];
    function profilesPage(toggle) {
      const rows = profiles().map((row) => {
        const active = state.settings.active_profile === row.id;
        return `<div class="profile-row${active ? " active" : ""}" data-profile="${escape(row.id)}">` +
          `<span class="profile-name"><strong>${escape(row.name)}</strong>` +
          `<small>${active ? escape(t(row.changed ? "profileActiveChanged" : "profileActive")) + " · " : ""}${row.has_key ? escape(t("profileWithKey")) + " · " : ""}${escape(Way.time(new Date((row.saved || 0) * 1000).toLocaleString(state.settings.language || "en")))}</small></span>` +
          `<button class="btn" data-action="profile-apply" data-id="${escape(row.id)}">${escape(t("profileApply"))}</button>` +
          `<button class="icon-button small" data-action="profile-overwrite" data-id="${escape(row.id)}" data-name="${escape(row.name)}" title="${escape(t("profileOverwrite"))}" aria-label="${escape(t("profileOverwrite"))}">${icon("refresh")}</button>` +
          `<button class="icon-button small" data-action="profile-rename" data-id="${escape(row.id)}" data-name="${escape(row.name)}" title="${escape(t("profileRename"))}" aria-label="${escape(t("profileRename"))}">${icon("edit")}</button>` +
          `<button class="icon-button small" data-action="profile-delete" data-id="${escape(row.id)}" data-name="${escape(row.name)}" title="${escape(t("profileDelete"))}" aria-label="${escape(t("profileDelete"))}">${icon("trash")}</button></div>`;
      }).join("");
      return `<p class="settings-description">${escape(t("profilesDescription"))}</p>` +
        toggle("profiles_switcher", "profilesSwitcher", "profilesSwitcherHelp") +
        `<div class="setting-field"><label for="profile-new-name">${escape(t("profileNew"))}</label><div class="field-with-button">` +
        `<input id="profile-new-name" data-loose maxlength="60" placeholder="${escape(t("profileNamePlaceholder"))}"><button class="btn" data-action="profile-save">${icon("plus")}${escape(t("profileSave"))}</button></div>` +
        `<small class="field-error" id="profile-name-error" role="alert" hidden></small><small>${escape(t("profileSaveHelp"))}</small></div>` +
        `<div class="profile-list">${rows || `<div class="settings-empty">${escape(t("profilesEmpty"))}</div>`}</div>` +
        `<h4 class="settings-subheading">${icon("export")}${escape(t("settingsMoveTitle"))}</h4><p class="settings-description">${escape(t("settingsMoveHelp"))}</p>` +
        `<div class="setup-row"><button class="btn" data-action="settings-export">${icon("export")}${escape(t("settingsExport"))}</button>` +
        `<button class="btn" data-action="settings-import">${icon("import")}${escape(t("settingsImport"))}</button></div>`;
    }
    function renderProfileChip() {
      const chip = $("#profile-chip");
      const rows = profiles();
      const shown = state.settings.profiles_switcher !== false && rows.length > 0;
      chip.classList.toggle("hidden", !shown);
      if (!shown) return;
      const active = rows.find((row) => row.id === state.settings.active_profile);
      Transcript.markup(chip, `${icon("layers")}<span>${escape(active ? active.name : t("profileNone"))}</span>${active?.changed ? "<b>*</b>" : ""}`);
      chip.title = active?.changed ? t("profileChangedHint") : t("profileSwitch");
    }
    const gone = (question, name, yes) => ask({ title: t(question).replace("{name}", () => name), text: t("profileGoneText"), yes });
    async function applyProfile(id) {
      await applySettings(() => rpc("profile_apply", { id }));
      const row = profiles().find((item) => item.id === id);
      toast(t("profileApplied").replace("{name}", row?.name || ""));
    }
    function profileMenu(anchor) {
      const rows = profiles().map((row) =>
        `<button class="menu-item" data-action="profile-pick" data-id="${escape(row.id)}">${icon(row.id === state.settings.active_profile ? "check" : "layers")}<span>${escape(row.name)}</span></button>`).join("");
      popover(anchor, rows + `<div class="menu-separator"></div><button class="menu-item" data-action="profile-settings">${icon("settings")}<span>${escape(t("profilesManage"))}</span></button>`);
    }

    async function handle(action, data, button) {
      switch (action) {
        case "todo-fold":
          if (asking()) {
            openFor = openFor === asking() ? "" : asking();
          } else {
            folded = !folded;
            write("todoFolded", folded);
          }
          renderTodo();
          return true;
        case "outline-jump":
          revealMessage(data.message);
          return true;
        case "profile-menu":
          profileMenu(button);
          return true;
        case "profile-settings":
          closePopover();
          await openSettings("profiles");
          return true;
        case "profile-pick":
          closePopover();
          await applyProfile(data.id);
          return true;
        case "profile-apply":
          await applyProfile(data.id);
          renderSettings();
          return true;
        // Settings in one file for another computer: no keys, no paths of this one.
        case "settings-export": {
          const saved = await rpc("settings_export", {});
          if (saved) toast(t("settingsExported").replace("{path}", saved.path));
          return true;
        }
        case "settings-import": {
          let taken = null;
          await applySettings(async () => {
            taken = await rpc("settings_import", {});
            if (taken?.asked) {
              const agreed = await SettingsImport.choose(taken.asked, { t, escape, ask });
              taken = agreed && await rpc("settings_import_take", { agreed });
            }
            return taken?.settings;
          });
          if (!taken) return true;
          renderSettings();
          const left = taken.skipped || [];
          toast(t("settingsImported").replace("{count}", taken.count).replace("{schemes}", taken.schemes) + (left.length ? " " + t("connectionsSkipped").replace("{names}", () => left.join(", ")) : ""), left.length > 0);
          return true;
        }
        case "profile-save": {
          const name = $("#profile-new-name")?.value.trim();
          const missing = $("#profile-name-error");
          if (missing) {
            missing.hidden = !!name;
            missing.textContent = name ? "" : t("profileNameNeeded");
          }
          if (!name) {
            $("#profile-new-name")?.focus();
            return true;
          }
          await keepProfile(name);
          return true;
        }
        case "profile-overwrite":
          if (await gone("profileOverwriteAsk", data.name, t("profileOverwrite"))) await keepProfile(data.name, data.id);
          return true;
        case "profile-rename": {
          const row = button.closest(".profile-row");
          const name = row.querySelector(".profile-name");
          name.innerHTML = `<input class="profile-rename-input" maxlength="60" value="${escape(data.name)}" data-id="${escape(data.id)}">`;
          const input = name.querySelector("input");
          input.focus();
          input.select();
          const done = async (save) => {
            if (input.dataset.done) return;
            input.dataset.done = "1";
            if (save && input.value.trim() && input.value.trim() !== data.name)
              await applySettings(() => rpc("profile_rename", { id: data.id, name: input.value.trim() }));
            renderSettings();
          };
          input.addEventListener("keydown", (event) => {
            if (event.key === "Enter") done(true);
            if (event.key === "Escape") {
              event.stopPropagation();
              done(false);
            }
          });
          input.addEventListener("blur", () => done(true));
          return true;
        }
        case "profile-delete":
          if (!await gone("profileDeleteAsk", data.name, t("profileDelete"))) return true;
          await applySettings(() => rpc("profile_delete", { id: data.id }));
          renderSettings();
          return true;
        default:
          return false;
      }
    }

    return { renderTodo, renderOutline, profilesPage, renderProfileChip, applyProfile, handle, profiles };
  } };
})();
