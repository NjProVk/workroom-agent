/* Settings -> Schedule: prompts that start by themselves at set times, in a new chat each time or
   in one chosen chat. They run while the app is open; a time missed while it was closed is not
   caught up. The app keeps each task's last run; this page shows it with the next one. */
window.Schedules = (function schedules() {
  "use strict";
  const REPEATS = ["once", "daily", "weekdays", "monthly", "interval"];
  const OTHER = "\nother"; // the last line of the folders: one is chosen in the system's own window
  return { create(host) {
    const { state, rpc, t, escape, icon, renderSettings, toast } = host;
    const $$ = (selector) => [...document.querySelectorAll(selector)];
    let view = null; // {enabled, tasks: {id: {last, next, error, chat, waiting}}}

    const tasks = () => (state.settingsDraft.schedules ||= []);
    const saved = (id) => (state.settings.schedules || []).some((row) => row.id === id);
    const option = (value, label, chosen) => `<option value="${escape(value)}" ${String(value) === String(chosen) ? "selected" : ""}>${escape(label)}</option>`;
    const when = (value) => {
      if (!value) return "—";
      const date = new Date(value);
      if (Number.isNaN(date.getTime())) return value;
      return Way.time(new Intl.DateTimeFormat(state.settings.language || "en", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }).format(date));
    };
    // The folders a new chat may work in: none (a temporary one), the current one, the workspaces'.
    function folders(current) {
      const rows = [["", t("temporaryFolder")]];
      for (const folder of [state.settings.default_project, ...(state.settings.workspaces || []).flatMap((space) => space.folders)])
        if (folder && !rows.some(([value]) => value === folder)) rows.push([folder, folder]);
      if (current && !rows.some(([value]) => value === current)) rows.push([current, current]);
      return [...rows, [OTHER, t("chooseOtherFolder")]];
    }

    function card(row, index) {
      const status = view?.tasks?.[row.id] || {};
      const chats = state.sessions.filter((session) => !session.archived || session.id === row.session_id);
      const field = (label, body) => `<div class="setting-field"><label>${escape(t(label))}</label>${body}</div>`;
      const at = (key, extra = "") => `data-schedule="${key}" data-index="${index}" ${extra}`;
      const days = [0, 1, 2, 3, 4, 5, 6].map((day) =>
        `<span class="schedule-day"><input type="checkbox" ${at("day", `data-day="${day}"`)} ${row.days?.includes(day) ? "checked" : ""} aria-label="${escape(t("scheduleDay_" + day))}">${escape(t("scheduleDay_" + day))}</span>`).join("");
      return `<section class="schedule-card${row.enabled === false ? " off" : ""}">` +
        `<header>${icon("clock")}<strong>${escape(row.name || t("scheduleUnnamed"))}</strong>` +
        `<input class="switch" type="checkbox" ${at("enabled")} ${row.enabled !== false ? "checked" : ""} aria-label="${escape(t("scheduleEnabled"))}">` +
        `<button class="btn" data-action="schedule-run" data-index="${index}"${saved(row.id) ? "" : ` disabled title="${escape(t("scheduleSaveFirst"))}"`}>${escape(t("scheduleRunNow"))}</button>` +
        `<button class="icon-button small" data-action="schedule-remove" data-index="${index}" title="${escape(t("scheduleRemove"))}" aria-label="${escape(t("scheduleRemove"))}">${icon("trash")}</button></header>` +
        field("scheduleName", `<input ${at("name")} value="${escape(row.name || "")}" maxlength="120" autocomplete="off">`) +
        field("schedulePrompt", `<textarea ${at("prompt")} rows="3" maxlength="20000" spellcheck="false">${escape(row.prompt || "")}</textarea>`) +
        `<div class="field-pair">` +
        field("scheduleRepeat", `<select ${at("repeat")}>${REPEATS.map((name) => option(name, t("scheduleRepeat_" + name), row.repeat)).join("")}</select>`) +
        (row.repeat === "interval"
          ? field("scheduleEvery", `<input type="number" min="5" max="10080" ${at("every")} value="${escape(row.every || 60)}">`)
          : field("scheduleTime", `<input type="time" ${at("time")} value="${escape(row.time || "09:00")}">`)) +
        `</div>` +
        (row.repeat === "once" ? field("scheduleDate", `<input type="date" ${at("date")} value="${escape(row.date || "")}">`) : "") +
        (row.repeat === "monthly" ? field("shownDay", `<input type="number" min="1" max="31" ${at("month_day")} value="${escape(row.day || 1)}">`) : "") +
        (row.repeat === "weekdays" ? `<div class="schedule-days">${days}</div>` : "") +
        `<div class="field-pair">` +
        field("scheduleTarget", `<select ${at("target")}>${option("new", t("scheduleTargetNew"), row.target)}${option("chat", t("scheduleTargetChat"), row.target)}</select>`) +
        (row.target === "chat"
          ? field("scheduleChat", `<select ${at("session_id")}>${option("", "—", row.session_id)}${chats.map((session) => option(session.id, session.title || t("untitled"), row.session_id)).join("")}</select>`)
          : field("scheduleFolder", `<select ${at("folder")}>${folders(row.folder).map(([value, label]) => option(value, label, row.folder || "")).join("")}</select>`)) +
        `</div>` +
        `<p class="schedule-status">` +
        (saved(row.id)
          ? `${escape(t("scheduleLast"))}: ${escape(when(status.last))} · ${escape(t("scheduleNext"))}: ${escape(row.enabled === false ? t("scheduleOff") : when(status.next))}` +
            (status.waiting ? ` · ${escape(t("scheduleWaiting"))}` : "") +
            (status.error ? `<br><span class="error">${escape(status.error)}</span>` : "")
          : escape(t("scheduleUnsaved"))) + `</p></section>`;
    }

    function page(toggle, indexing = false) {
      if (!view && !indexing) load();
      return `<p class="settings-description">${escape(t("schedulesDescription"))}</p>` +
        toggle("schedules_enabled", "schedulesEnabled", "schedulesEnabledHelp") +
        `<div class="prompt-section-head"><div></div><button class="btn" data-action="schedule-add">${icon("plus")}${escape(t("scheduleAdd"))}</button></div>` +
        `<div class="schedule-list">${tasks().map(card).join("") || `<div class="settings-empty">${escape(t("schedulesEmpty").replace("{text}", t("scheduleExamplePrompt")))}<button class="btn" data-action="schedule-example">${escape(t("commandExampleAdd"))}</button></div>`}</div>`;
    }

    async function load() {
      try {
        view = await rpc("schedules_state");
      } catch {
        view = { tasks: {} };
      }
      if (state.settingsTab === "schedules" && state.settingsDraft) {
        capture();
        renderSettings(true);
      }
    }

    /* The page's fields into the draft, before a redraw or Save. */
    function capture() {
      if (!state.settingsDraft || !document.querySelector("[data-schedule]")) return;
      const rows = tasks();
      for (const row of rows) if (row.repeat === "weekdays") row.days = [];
      for (const element of $$("[data-schedule]")) {
        const row = rows[Number(element.dataset.index)];
        if (!row) continue;
        const key = element.dataset.schedule;
        if (key === "day") {
          if (element.checked) row.days.push(Number(element.dataset.day));
        } else if (key === "month_day") row.day = element.value === "" ? "" : Number(element.value);
        else if (key === "enabled") row.enabled = element.checked;
        else if (key === "every") row.every = Number(element.value);
        else if (element.value !== OTHER) row[key] = element.value;
      }
    }

    async function handle(action, data) {
      if (!action.startsWith("schedule-") || !state.settingsDraft) return false;
      capture();
      const rows = tasks();
      const index = Number(data.index);
      switch (action) {
        case "schedule-add":
        case "schedule-example": {
          const time = new Date(Date.now() + 3600000), example = action === "schedule-example";
          rows.push({ id: "task-" + Math.random().toString(36).slice(2, 10), name: t.plain(example ? "scheduleExampleName" : "scheduleNewName"),
            prompt: example ? t.plain("scheduleExamplePrompt") : "", repeat: "daily", time: example ? "09:00" : `${String(time.getHours()).padStart(2, "0")}:00`, date: "", days: [0, 1, 2, 3, 4], every: 60,
            target: "new", session_id: state.current?.id || "", folder: state.settings.default_project || "", enabled: true });
          break;
        }
        case "schedule-remove":
          rows.splice(index, 1);
          break;
        case "schedule-run": {
          const row = rows[index];
          if (!row || !saved(row.id)) {
            toast(t("scheduleSaveFirst"), true);
            return true;
          }
          view = await rpc("schedule_run", { id: row.id });
          toast(t("scheduleStarted").replace("{name}", row.name));
          break;
        }
        default:
          return false;
      }
      renderSettings();
      if (action === "schedule-add" || action === "schedule-example") {
        // At the end of the list, which may be a long way from the button.
        const name = document.querySelector(".schedule-list > :last-child input:not([type=checkbox])");
        name?.focus();
        name?.select();
      }
      return true;
    }

    /* A field that changes the card's shape (how it repeats, where it goes) redraws it. */
    async function changed(event) {
      const key = event.target.dataset?.schedule;
      if (key === "folder" && event.target.value === OTHER && state.settingsDraft) {
        capture();
        const row = tasks()[Number(event.target.dataset.index)];
        const folder = await rpc("workspace_folder", { title: t("scheduleFolder") }).catch(() => null);
        if (!state.settingsDraft || state.settingsTab !== "schedules") return;
        capture();
        if (folder) row.folder = folder;
        renderSettings();
        return;
      }
      if (!key || !["repeat", "target"].includes(key) || !state.settingsDraft) return;
      capture();
      renderSettings();
    }

    function update(next) {
      view = next;
      if (state.settingsTab === "schedules" && state.settingsDraft && document.querySelector("[data-schedule]")) {
        capture();
        renderSettings(true);
      }
    }

    return { page, capture, handle, changed, update, reset: () => { view = null; } };
  } };
})();
