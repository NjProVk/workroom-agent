/* Locks: files and folders closed to the models (Settings -> Locks), and the marks they have on the
   page: the panels' files, the attachments, the chat's top line, the agent's cards. The app decides
   and checks (sim_gui/lock_desk.py, engine/lock_guard.py); here is only what the user sees and says.
   Every change applies at once, to chats at work too. */
window.LocksPage = (function locksPage() {
  "use strict";
  const WHO = ["ask", "own", "nobody"];
  document.addEventListener("submit", (event) => {
    if (event.target.matches?.("[data-locks-form]")) event.preventDefault(); // Enter presses the form's button
  });
  const CARDS = new Set(["lock", "lock_again", "lock_rules", "lock_net", "lock_script", "lock_add"]);

  return { create(host) {
    const { state, rpc, t, escape, icon, toast, ask, projectArgs, redraw } = host;
    const secrets = SecretsPage.create({ ...host, redraw: () => draw() });
    const view = { tab: "locks", data: null, error: "", adding: "", check: null, path: "", journal: null, text: "", host: "" };
    // What the marks need of the open chat's project: loaded apart from the settings page.
    const marks = { key: "", enabled: false, count: 0, files: new Set(), home: false };

    // The marks ------------------------------------------------------------------------------------
    async function refresh(force = false) {
      const args = projectArgs();
      const key = JSON.stringify([args, !!state.settings?.locks_enabled]);
      if (!force && marks.key === key) return;
      const before = marks.key;
      marks.key = key;
      if (!state.settings?.locks_enabled) {
        const had = marks.enabled;
        Object.assign(marks, { enabled: false, count: 0, files: new Set(), home: false });
        if (had) redraw();
        return;
      }
      try {
        const answer = await rpc("locks_view", { ...args, brief: true });
        if (marks.key !== key) return; // another chat was opened meanwhile
        const old = JSON.stringify([marks.enabled, marks.count, marks.home, [...marks.files]]);
        Object.assign(marks, { enabled: !!answer.enabled, count: answer.count || 0, files: new Set(answer.files || []), home: !!answer.home });
        if (before !== key || old !== JSON.stringify([marks.enabled, marks.count, marks.home, [...marks.files]])) redraw();
      } catch {
        marks.key = ""; // tried again with the next look
      }
    }
    const closed = (path) => marks.enabled && marks.files.has(String(path || "").replaceAll("\\", "/"));
    const badge = (on, folder = false) => on ? `<span class="lock-mark" title="${escape(t("lockedHelp"))}">${icon("lock")}<span>${escape(t(folder ? "lockedFolder" : "lockedFile"))}</span></span>` : "";
    /* The chat's top line: how many files are closed, that nothing leaves, that only own models may go on. */
    function chips(session) {
      const chip = (kind, ic, text, help) =>
        `<button class="lock-chip ${kind}" data-action="locks-open" title="${escape(help)}">${icon(ic)}<span>${escape(text)}</span></button>`;
      return (marks.enabled && marks.home ? chip("home", "shield", t("lockChipHome"), t("lockChipHomeHelp")) : "") +
        (session?.locks_read?.length && state.settings.locks_enabled
          ? chip("own", "cpu", t("lockChipOwn"), t("lockChipOwnHelp").replace("{names}", session.locks_read.slice(0, 5).join(", "))) : "") +
        (marks.enabled && marks.count ? chip("", "lock", t("lockChipCount").replace("{count}", marks.count), t("lockChipCountHelp")) : "");
    }

    /* A file's menu: closed with one click; the first one switches the locks on. */
    function menuItem(path, folder, lock) {
      const at = `data-path="${escape(path)}"`;
      const row = (action, label, help, more = "") =>
        `<button class="menu-item" data-action="${action}" ${at}${more}>${icon("lock")}<span>${escape(label)}<small>${escape(help)}</small></span></button>`;
      if (!lock) return row("lock-file", t("lockClose"), t("lockCloseHelp"));
      const single = lock.source === "user" && lock.rule.replace(/^\/|\/$/g, "").replaceAll("\\", "") === path.replace(/\/$/, "");
      return single ? row("unlock-file", t("lockOpen"), t("lockOpenHelp"))
        : row("locks-open", t("lockClosedBy").replace("{rule}", lock.rule), lock.source === "user" ? t("lockChangeInSettings") : t("lockFromFile").replace("{file}", lock.source));
    }

    // The agent's cards ------------------------------------------------------------------------------
    function card(question) {
      const secret = secrets.card(question);
      if (secret) return secret;
      if (!CARDS.has(question.kind)) return null;
      const button = (value, label, primary = false) =>
        `<button class="btn${primary ? " primary" : ""}" data-action="answer" data-value="${value}">${escape(t(label))}</button>`;
      if (question.kind === "lock_again")
        return { icon: "alert", tone: "warn", actions: button("n", "lockStop", true) + button("y", "lockGoOn") };
      if (question.kind === "lock")
        return { icon: "lock", tone: "", actions: button("y", "lockOnce", true) + button("a", "lockThisChat") + button("n", "lockRefuse") };
      if (question.kind === "lock_add") {
        const buttons = question.taken?.length ? button("y", "lockReplace", true) : button("y", "lockAdd", true) + (question.care?.length ? "" : button("a", "lockAddThisChat"));
        return { icon: "lock", tone: question.taken?.length || question.care?.length ? "warn" : "", actions: buttons + button("n", "lockRefuse") };
      }
      if (question.kind === "lock_script")
        return { icon: "alert", tone: "warn", actions: button("n", "lockRefuse", true) + button("y", "lockOnce") };
      return { icon: question.kind === "lock_net" ? "globe" : "lock", tone: "", actions: button("y", "lockOnce", true) + button("n", "lockRefuse") };
    }

    /* A message with closed files to a cloud model: sent after one question. True: send it. */
    async function agreed(error) {
      const names = /^lockedFiles: (.+)$/s.exec(error?.message || "")?.[1];
      if (!names) return false;
      return ask({ title: t("lockSendTitle"), text: t("lockSendText").replace("{names}", names), yes: t("lockSendYes"), danger: false });
    }
    const words = (error) => ({ lockedChat: "lockedChatError", lockedProject: "lockedProjectError" })[error?.message];

    // The settings page --------------------------------------------------------------------------------
    function page(indexing) {
      if (indexing) return `<div class="locks">${index()}${secrets.index()}</div>`;
      secrets.leave(); // drawn anew: what was shown is hidden again
      open();
      return `<div id="locks-root" class="locks">${tabs()}</div>`;
    }
    const heading = (name) => `<h4 class="settings-subheading">${escape(t(name))}</h4>`;
    function index() {
      return heading("lockEnable") + heading("lockCheckPath") + heading("lockHomeTitle") + heading("lockServersTitle") + heading("lockJournalTitle") + heading("lockOthers") + host.toggleNow("locks_strict", "lockStrictTitle", "lockStrictHelp");
    }
    /* Two pages in one: what is closed as a whole, and values hidden by name. */
    function tabs() {
      const tab = (name, label) => `<button type="button" role="tab" id="locks-tab-${name}" aria-controls="locks-panel" aria-selected="${view.tab === name}" tabindex="${view.tab === name ? 0 : -1}" data-action="locks-tab" data-tab="${name}">${escape(t(label))}</button>`;
      return `<p class="settings-description">${escape(t("locksDescription"))}</p>` +
        `<div class="bounty-tabs locks-tabs" role="tablist" aria-label="${escape(t("locks"))}">${tab("locks", "lockTabFiles")}${tab("secrets", "lockTabSecrets")}</div>` +
        `<div role="tabpanel" id="locks-panel" aria-labelledby="locks-tab-${view.tab}">${view.tab === "secrets" ? secrets.body() : body()}</div>`;
    }
    const open = () => view.tab === "secrets" ? secrets.load() : load();
    async function load() {
      try {
        view.data = await rpc("locks_view", projectArgs());
        view.error = "";
      } catch (error) {
        view.error = error.message;
      }
      draw();
      if (view.data?.enabled) journal();
    }
    function draw() {
      const root = document.getElementById("locks-root");
      if (!root) return;
      const at = document.activeElement?.id, place = document.activeElement?.selectionStart, stayed = Redraw.into(root, tabs());
      root.querySelectorAll("select").forEach(InlineSelect.attach);
      if (stayed) return;
      const field = at && document.getElementById(at);
      if (field && root.contains(field)) {
        field.focus({ preventScroll: true });
        if (typeof place === "number") try { field.setSelectionRange(place, place); } catch { /* a switch has no caret */ }
      }
    }
    const toggle = (name, title, help, on) =>
      `<div class="setting-toggle"><span><strong>${escape(title)}</strong><small>${escape(help)}</small></span>` +
      `<input class="switch" type="checkbox" id="locks-${name}" data-locks-switch="${name}"${on ? " checked" : ""} aria-label="${escape(title)}"></div>`;

    function body() {
      const data = view.data;
      const intro = `<p class="settings-description">${escape(t("lockDescription"))}</p>` +
        toggle("enabled", t("lockEnable"), t("lockEnableHelp"), data ? data.enabled : state.settings.locks_enabled);
      if (view.error) return intro + `<div class="notice-block">${escape(view.error)}</div>`;
      if (!data) return intro + `<div class="settings-empty">${escape(t("loading"))}</div>`;
      if (!data.enabled) return intro + `<div class="settings-empty">${escape(t("lockOffHelp"))}</div>`;
      // The system itself refuses the files to a command: whatever the project.
      const strict = host.toggleNow("locks_strict", "lockStrictTitle", "lockStrictHelp");
      if (!data.project) return intro + `<div class="settings-empty">${escape(t("lockNoProject"))}</div>` + strict;
      return intro + rules(data) + waiting(data) + suggested(data) + checker() + home(data) + servers(data) + log() +
        heading("lockOthersTitle") + toggle("others", t("lockOthers"), t("lockOthersHelp"), data.others) + strict;
    }

    const named = (key, project) => (host.isTemporary(project) ? t(key + "Temporary") : t(key).replace("{project}", () => project));
    function rules(data) {
      const row = (entry) => {
        const own = entry.source === "user";
        const at = `data-id="${escape(entry.id)}" data-rule="${escape(entry.rule)}"`;
        return `<tr><td><code>${escape(entry.rule)}</code>${entry.met ? "" : `<small>${escape(t("lockMeetsNothing"))}</small>`}</td>` +
          `<td>${escape(own ? t("lockByYou") : entry.source)}</td>` +
          `<td><select data-locks-who ${at} aria-label="${escape(t("lockWho"))}">${WHO.map((who) =>
            `<option value="${who}"${entry.who === who ? " selected" : ""}>${escape(t("lockWho_" + who))}</option>`).join("")}</select></td>` +
          `<td><input type="checkbox" data-locks-programs ${at}${entry.programs ? " checked" : ""} aria-label="${escape(t("lockPrograms"))}"></td>` +
          `<td><input type="checkbox" data-locks-hide ${at}${entry.hide ? " checked" : ""} aria-label="${escape(t("lockHide"))}"></td>` +
          `<td>${own ? `<button class="icon-button small" data-action="lock-remove" data-id="${escape(entry.id)}" title="${escape(t("lockRemove"))}" aria-label="${escape(t("lockRemove"))}">${icon("trash")}</button>` : ""}</td></tr>`;
      };
      return `<h4 class="settings-subheading">${escape(named("lockClosedIn", data.name))}</h4>` +
        (data.broken ? `<div class="notice-block">${escape(t("lockBroken"))}</div>` : "") +
        (data.rules.length ? `<div class="locks-scroll"><table class="locks-table"><thead><tr><th>${escape(t("lockRule"))}</th><th>${escape(t("lockBy"))}</th><th>${escape(t("lockWho"))}</th>` +
          `<th title="${escape(t("lockProgramsHelp"))}">${escape(t("lockPrograms"))}</th><th title="${escape(t("lockHideHelp"))}">${escape(t("lockHide"))}</th><th></th></tr></thead><tbody>${data.rules.map(row).join("")}</tbody></table></div>` +
          `<p class="locks-note">${escape(t("lockProgramsHelp"))}</p>`
          : `<div class="settings-empty">${escape(t("lockEmpty"))}</div>`) +
        `<form class="locks-add" data-locks-form="add">${pickers("add")}<input id="lock-new" value="${escape(view.adding)}" spellcheck="false" autocomplete="off" placeholder="${escape(t("lockAddPlaceholder"))}" aria-label="${escape(t("lockClose"))}">` +
        `<button class="btn" type="submit" data-action="lock-add">${icon("lock")}${escape(t("lockClose"))}</button></form>`;
    }
    /* A file or a folder shown to the app instead of its path typed. */
    const pickers = (use) => `<button class="btn" type="button" data-action="lock-pick" data-use="${use}" aria-label="${escape(`${t("hookFile")}: ${t(use === "add" ? "lockClose" : "lockCheckPath")}`)}">${icon("files")}${escape(t("hookFile"))}</button>` +
      `<button class="btn" type="button" data-action="lock-pick" data-use="${use}" data-folder="1" aria-label="${escape(`${t("lockPickFolder")}: ${t(use === "add" ? "lockClose" : "lockCheckPath")}`)}">${icon("folder")}${escape(t("lockPickFolder"))}</button>`;
    function waiting(data) {
      return data.waiting.map((entry) => {
        const lines = [...entry.gone, ...entry.excepted].map((line) => `<code>${escape(line)}</code>`).join(", ");
        const text = t(entry.gone.length ? "lockWaitingGone" : "lockWaitingExcept").replace("{file}", entry.file);
        return `<div class="locks-box warn">${icon("alert")}<div><strong>${escape(text)}</strong><span>${lines}</span><small>${escape(t("lockWaitingHelp"))}</small>` +
          `<div class="channel-actions"><button class="btn" data-action="lock-accept" data-file="${escape(entry.file)}">${escape(t("lockAcceptOpen"))}</button>` +
          `<button class="btn" data-action="lock-accept" data-file="${escape(entry.file)}" data-keep="1">${escape(t("lockAcceptKeep"))}</button></div></div></div>`;
      }).join("");
    }
    function suggested(data) {
      const names = data.suggestions || [];
      if (!names.length) return "";
      const shown = names.slice(0, 8).map((name) => `<code>${escape(name)}</code>`).join(", ") + (names.length > 8 ? ` … ${Way.ltr("+" + (names.length - 8))}` : "");
      return `<div class="locks-box">${icon("key")}<div><strong>${escape(t("lockSuggest").replace("{count}", names.length))}</strong><span>${shown}</span>` +
        `<div class="channel-actions"><button class="btn" data-action="lock-suggested">${escape(t("lockSuggestAll"))}</button><button class="btn" data-action="lock-leave">${escape(t("lockSuggestLeave"))}</button></div></div></div>`;
    }
    function checker() {
      const answer = view.check;
      let said = "";
      if (answer?.path !== undefined) {
        const lock = answer.lock;
        said = (!lock ? t("lockCheckOpen") : t(lock.source === "user" ? "lockCheckUser" : lock.source === "app" ? "lockCheckApp" : "lockCheckFile")
          .replace("{rule}", lock.rule).replace("{file}", lock.source)) + " " + t(answer.there ? "lockCheckReal" : "lockCheckNone").replace("{path}", answer.path);
      }
      return heading("lockCheckPath") + `<form class="locks-add" data-locks-form="check">${pickers("check")}<input id="lock-path" class="mono" value="${escape(view.path)}" spellcheck="false" autocomplete="off" placeholder=".env" aria-label="${escape(t("lockCheckPath"))}">` +
        `<button class="btn" type="submit" data-action="lock-check">${escape(t("lockCheck"))}</button></form>` +
        `<p class="locks-note" role="status">${answer?.path !== undefined ? icon(answer.lock ? "lock" : "check") : ""}${escape(said || t("lockCheckHelp"))}</p>`;
    }
    function home(data) {
      const on = !!data.home_lock?.on, hosts = data.home_lock?.hosts || [];
      return heading("lockHomeTitle") + toggle("home", named("lockHome", data.name), t("lockHomeHelp"), on) +
        (on ? `<strong class="locks-label">${escape(t("lockHosts"))}</strong>` + hosts.map((name) =>
          `<div class="locks-host"><code>${escape(name)}</code><button class="icon-button small" data-action="lock-host-remove" data-host="${escape(name)}" title="${escape(t("lockRemove"))}" aria-label="${escape(t("lockRemove"))}">${icon("trash")}</button></div>`).join("") +
          `<form class="locks-add" data-locks-form="host"><input id="lock-host" class="mono" value="${escape(view.host)}" spellcheck="false" autocomplete="off" placeholder="git.home.lan" aria-label="${escape(t("lockHosts"))}">` +
          `<button class="btn" type="submit" data-action="lock-host-add">${icon("plus")}${escape(t("lockHostAdd"))}</button></form><p class="locks-note">${escape(t("lockHomeHonest"))}</p>` : "");
    }
    function servers(data) {
      if (!data.servers?.length) return "";
      return heading("lockServersTitle") + `<p class="locks-note">${escape(t("lockServersHelp"))}</p>` + data.servers.map((entry) =>
        `<div class="locks-server"><span><code>${escape(entry.host)}</code><small>${escape(Way.dots(entry.model, t(entry.own ? "lockServerIsOwn" : "lockServerIsCloud")))}</small></span>` +
        `<select data-locks-server="${escape(entry.host)}" aria-label="${escape(entry.host)}">${["", "own", "cloud"].map((word) =>
          `<option value="${word}"${entry.word === word ? " selected" : ""}>${escape(t("lockServer_" + (word || "auto")))}</option>`).join("")}</select></div>`).join("");
    }
    const bytes = (size) => host.fileSize(Number(size) || 0);
    function log() {
      const data = view.journal;
      if (!data) return "";
      const time = (at) => Way.time(new Date(at).toLocaleString(state.settings.language || undefined, { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" }));
      const who = (name) => t(({ "own model": "lockWho_own_model", "cloud model": "lockWho_cloud_model", app: "lockWho_app" })[name] || "lockWho_agent");
      const known = new Set(["refused", "again", "read", "added", "cut", "sent", "allowed", "declined"]);
      const rows = data.rows.map((row) => `<tr><td>${escape(time(row.at))}</td><td>${escape(who(row.who))}</td><td><code title="${escape(row.target || "")}">${escape(row.target || row.kind || "")}</code></td>` +
        `<td>${escape(known.has(row.result) ? t("lockResult_" + row.result) : row.result || "")}${row.size ? " · " + escape(bytes(Number(row.size))) : ""}</td></tr>`).join("");
      return heading("lockJournalTitle") + (data.failed ? `<div class="notice-block">${escape(t("lockJournalFailed"))} ${escape(data.failed)}</div>` : "") +
        (view.data?.home_lock?.on ? `<div class="locks-sum"><strong>${escape(t("lockSent").replace("{size}", bytes(data.sent.bytes)))}</strong> ${escape(t("lockSentRefused").replace("{count}", data.sent.refused))}</div>` : "") +
        (rows || view.text ? `<input id="lock-search" type="search" value="${escape(view.text)}" placeholder="${escape(t("lockJournalSearch"))}" aria-label="${escape(t("lockJournalSearch"))}">` : "") +
        (rows ? `<div class="locks-scroll"><table class="locks-table journal"><thead><tr><th>${escape(t("lockWhen"))}</th><th>${escape(t("lockActor"))}</th><th>${escape(t("lockWhat"))}</th><th>${escape(t("lockOutcome"))}</th></tr></thead><tbody>${rows}</tbody></table></div>`
          : `<div class="settings-empty">${escape(t("lockJournalEmpty"))}</div>`) +
        `<div class="channel-actions">${data.more ? `<button class="btn" data-action="lock-journal-more">${escape(t("showMore"))}</button>` : ""}` +
        `${rows ? `<button class="btn" data-action="lock-export">${escape(t("lockExport"))}</button>` : ""}</div>`;
    }
    async function journal(more = false) {
      const rows = more ? view.journal?.rows || [] : [];
      try {
        const answer = await rpc("locks_journal", { ...projectArgs(), limit: 30, text: view.text, ...(rows.length ? { before: rows.at(-1).n } : {}) });
        view.journal = { ...answer, rows: [...rows, ...answer.rows] };
      } catch (error) {
        toast(error.message, true);
      }
      draw();
    }

    // What the user does -----------------------------------------------------------------------------------
    const ERRORS = { lockRuleInvalid: "lockRuleInvalid", lockTooMany: "lockTooMany", lockHostInvalid: "lockHostInvalid", lockHasProgram: "lockHasProgram" };
    const told = (error) => (ERRORS[error.message] ? t(ERRORS[error.message]) : error.message);
    const report = (error) => toast(told(error), true);
    /* A line's own number goes as "lock": "id" is the chat's. */
    async function change(method, args = {}, field = "") {
      let refused = null;
      try {
        view.data = await rpc(method, { ...projectArgs(), ...args });
        if (typeof view.data?.enabled === "boolean") state.settings.locks_enabled = view.data.enabled;
        refresh(true);
      } catch (error) {
        refused = error;
      }
      draw();
      const typed = refused && document.getElementById(field);
      if (typed) FieldWrong.show(typed, told(refused));
      else if (refused) report(refused);
      return !refused;
    }
    async function changed(target) {
      if (await secrets.changed(target)) return true;
      const data = target?.dataset || {};
      if (data.locksSwitch) {
        const on = target.checked, name = data.locksSwitch;
        if (name === "enabled" && await change("locks_switch", { on }) && on) journal();
        if (name === "others") await change("locks_others", { on });
        if (name === "home") await change("locks_home", { on });
        return true;
      }
      if (data.locksServer !== undefined) {
        await change("locks_server", { host: data.locksServer, word: target.value });
        return true;
      }
      if ("locksWho" in data || "locksPrograms" in data || "locksHide" in data) {
        const entry = view.data?.rules.find((row) => row.id === data.id && row.rule === data.rule);
        if (!entry) return true;
        await change("locks_rule", { lock: entry.id, rule: entry.rule, who: "locksWho" in data ? target.value : entry.who,
          programs: "locksPrograms" in data ? target.checked : entry.programs, hide: "locksHide" in data ? target.checked : entry.hide });
        return true;
      }
      return false;
    }
    /* What is typed and not added yet: Settings Save takes it along, closing asks. */
    const unsaved = () => !!(view.adding.trim() || view.host.trim()) || secrets.unsaved();
    async function flush() {
      for (const [field, method, args] of [["adding", "locks_add", { rule: view.adding }], ["host", "locks_home", { on: true, add: view.host }]]) {
        if (!view[field].trim()) continue;
        view.tab = "locks";
        if (!await change(method, args)) return false;
        view[field] = "";
        draw();
      }
      if (!secrets.unsaved()) return true;
      view.tab = "secrets";
      return secrets.flush();
    }
    function reset() {
      Object.assign(view, { adding: "", host: "" });
      secrets.reset();
    }
    let typing = 0;
    function typed(target) {
      if (secrets.typed(target)) return true;
      if (target.id === "lock-new") view.adding = target.value;
      else if (target.id === "lock-path") view.path = target.value;
      else if (target.id === "lock-host") view.host = target.value;
      else if (target.id === "lock-search") {
        view.text = target.value;
        clearTimeout(typing);
        typing = setTimeout(() => journal(), 250);
      } else return false;
      return true;
    }

    async function check() {
      try {
        view.check = view.path.trim() ? await rpc("locks_check", { ...projectArgs(), path: view.path }) : null;
      } catch (error) {
        report(error);
      }
      draw();
    }

    async function handle(action, data) {
      if (action.startsWith("secret-") && await secrets.handle(action, data)) return true;
      switch (action) {
        case "locks-tab":
          view.tab = data.tab;
          secrets.leave();
          draw();
          open();
          return true;
        case "locks-open":
          view.tab = "locks";
          host.open();
          return true;
        case "lock-file": {
          if (!state.settings.locks_enabled) {
            if (!await ask({ title: t("lockFirstTitle"), text: t("lockFirstText"), yes: t("lockFirstYes"), danger: false })) return true;
            await rpc("locks_switch", { ...projectArgs(), on: true });
            state.settings.locks_enabled = true;
          }
          if (await change("locks_add", { paths: [data.path] })) toast(t("lockDone").replace("{name}", data.path));
          return true;
        }
        case "unlock-file":
          if (await change("locks_remove", { path: data.path })) toast(t("lockUndone").replace("{name}", data.path));
          return true;
        case "lock-add":
          if (view.adding.trim() && await change("locks_add", { rule: view.adding }, "lock-new")) {
            view.adding = "";
            draw();
            document.getElementById("lock-new")?.focus();
          }
          return true;
        case "lock-remove": {
          const { rule } = view.data.rules.find((entry) => entry.id === data.id) || {};
          if (rule && await ask({ title: t("lockOpenAsk").replace("{name}", () => rule), text: t("lockOpenAskText"), yes: t("lockAcceptOpen") }) &&
              await change("locks_remove", { lock: data.id })) toast(t("lockUndone").replace("{name}", () => rule));
          return true;
        }
        case "lock-accept":
          await change("locks_accept", { file: data.file, keep: !!data.keep });
          return true;
        case "lock-suggested":
          await change("locks_add", { paths: view.data.suggestions });
          return true;
        case "lock-leave":
          await change("locks_leave", { paths: view.data.suggestions });
          return true;
        case "lock-check":
          await check();
          return true;
        case "lock-pick": {
          const ask = { ...projectArgs(), title: t(data.use === "check" ? "lockCheckPath" : "lockPickTitle") };
          const picked = data.folder ? await rpc("workspace_folder", { ...ask, near: true }) : await rpc("project_file", ask);
          const path = picked?.inside || picked?.path || picked;
          if (!path) return true;
          if (data.use === "check") {
            view.path = path;
            await check();
          } else if (await change("locks_add", { paths: [path] })) toast(t("lockDone").replace("{name}", path));
          return true;
        }
        case "lock-host-add":
          if (view.host.trim() && await change("locks_home", { on: true, add: view.host }, "lock-host")) {
            view.host = "";
            draw();
            document.getElementById("lock-host")?.focus();
          }
          return true;
        case "lock-host-remove":
          await change("locks_home", { on: true, remove: data.host });
          return true;
        case "lock-journal-more":
          await journal(true);
          return true;
        case "lock-export": {
          const path = await rpc("locks_export", projectArgs());
          if (path) toast(t("lockExported").replace("{path}", path));
          return true;
        }
      }
      return false;
    }
    /* The part of the page a setting found by the search stands on. */
    const lead = (key) => { if (key === "secret_mask") view.tab = "secrets"; else if (key === "locks_strict") view.tab = "locks"; };
    return { page, lead, handle, changed, typed, unsaved, typedSecret: secrets.unsaved, flush, reset, refresh, closed, badge, chips, menuItem, card, agreed, words, enabled: () => marks.enabled };
  } };
})();
