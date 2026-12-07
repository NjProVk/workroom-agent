/* Test-only WebChannel fixture. Never loaded by the application. */
(() => {
  const callbacks = { response: [], changed: [] };
  const settings = {
    engine_path: "F:/work/agent_sim",
    python_path: "",
    theme: "light",
    language: "ru",
    font_size: 15,
    default_project: "F:/work/atlas",
    mode: "agent",
    permission_mode: "default",
    use_mcp: false,
    mcp_enabled: [],
    use_think: false,
    plan_read: true,
    persistent_memory: true,
    tools_memory: false,
    skills_enabled: true,
    context_compression_enabled: false,
    full_tools_and_skills: true,
    external_access_mode: "ask",
    vision_enabled: true,
    use_rag: false,
    deep_research: false,
    research_profile: "general",
    research_profiles: [],
    research_services: [],
    // The built-in services and profiles, as sim_gui/services/research.py lists them (see open_page).
    research_catalog: window.__fixtureResearch || { services: [], profiles: [] },
    project_notebook: true,
    media_inline: true,
    media_gif_autoplay: true,
    media_remote: "ask",
    script_guard: "off",
    script_guard_scripts: [],
    script_guard_words: "",
    script_guard_way: "auto",
    ollama_host: "http://localhost:8080/v1",
    model: "local-coder",
    api_provider: "auto",
    reasoning_effort: "medium",
    model_context_tokens: 131072,
    show_message_time: true,
    composer_history: true,
    desktop_notifications: true,
    desktop_notify_finished: true,
    desktop_notify_waiting: true,
    desktop_notification_sound: false,
    telegram_approvals: true,
    llama_slots: false,
    mark_unread: true,
    show_message_tokens: true,
    turn_limit_enabled: false,
    turn_limit_minutes: 30,
    turn_limit_calls: 100,
    turn_limit_timeout: 300,
    turn_limit_default: "continue",
    loop_guard_enabled: true,
    loop_guard_warn: 3,
    loop_guard_ask: 5,
    loop_guard_timeout: 300,
    schedules_enabled: true,
    schedules: [],
    show_draft_marks: true,
    auto_retry_enabled: true,
    auto_retry_attempts: 3,
    auto_retry_delay: 10,
    fallback_model: "",
    tray_enabled: true,
    tray_close_to_tray: false,
    tray_notifications: true,
    tray_items: [],
    custom_icons: {},
    app_logo: "",
    browser_tab_side: "left",
    changes_tab_side: "left",
    pinned_tabs: [],
    changes_open_in_tab: false,
    mcp_background: false,
    can_make_shortcut: true,
    subagents_background: true,
    thinking_stop_mode: "auto",
    thinking_stop_note: "[The user stopped your reasoning. What you had worked out so far: {reasoning}. Act now.]",
    thinking_stop_close: "The user stopped my reasoning here, so I act now on what I have worked out.",
    goal_judge: "",
    goal_max_turns: 30,
    goal_stall_turns: 3,
    show_cache_stats: true,
    cache_warn_tokens: 8000,
    answer_variants: true,
    split_view: true,
    split_width: 520,
    show_todo_panel: true,
    show_outline: true,
    settings_profiles: [],
    profiles_switcher: true,
    active_profile: "",
    hooks_enabled: false,
    hooks: [],
    hunk_review: false,
    hunk_review_full_access: true,
    command_snapshots: true,
    command_snapshot_max_files: 20000,
    notebook_titles_in_prompt: false,
    planning_shared_prefix: true,
    mode_in_system_prompt: false,
    stable_tool_list: true,
    slot_save: false,
    slot_save_min_tokens: 8000,
    quote_selection: true,
    clickable_paths: true,
    chat_shortcuts: true,
    tab_drag: true,
    tab_order: [],
    stats_page: true,
    voice_enabled: false,
    voice_url: "",
    voice_api: "whispercpp",
    voice_language: "ru",
    voice_model: "",
    voice_auto_send: false,
    terminal_enabled: true,
    terminal_shell: "auto",
    terminal_agent: true,
    terminal_share: true,
    terminal_share_chars: 6000,
    terminal_timeout: 600,
    terminal_tab_side: "left",
    anim_thinking: "",
    anim_tool: "",
    anim_size: 18,
    permission_deny: [],
    max_tool_concurrency: 10,
    has_api_key: false,
    data_directory: "F:/app-data/AgentSim",
    workspaces: [],
    active_workspace: "",
    collapsed_workspaces: [],
    pinned_panels: [],
    disabled_tools: [],
    mcp_approvals: [],
    permission_allow: [],
    permission_ask: [],
    permission_deny: [],
    shortcuts: {},
    render_fps: 30,
    // Tests send at once; the delay has its own test.
    send_delay_ms: 0,
    custom_prompts: [],
    hidden_prompts: [],
    active_system_prompt: "",
    external_agents_enabled: false,
    external_agents: [],
    external_agents_can_ask: false,
    external_agents_timeout: 600,
  };
  const tools = {
    builtins: [
      { name: "read_file", description: "Read a file", read_only: true, destructive: false },
      { name: "write_file", description: "Write a file", read_only: false, destructive: true },
      { name: "todo_write", description: "Track tasks", read_only: false, destructive: false },
    ],
    mcp: {
      browser: { status: "ready", error: "", tools: [
        { name: "browser_click", description: "Click an element" },
        { name: "browser_navigate", description: "Open a page" },
      ] },
      filesystem: { status: "failed", error: "ImportError: no module", tools: [] },
    },
  };
  const notes = [{ title: "Предпочтения", body: "Отвечать кратко" }];
  const projectNotes = [{ title: "Сборка", body: "Тесты запускаются из .venv" }];
  const cliSessions = [
    { id: "a".repeat(32), title: "Задача из консоли", project: "f:\\work\\atlas", modified: 1790000000, turns: 2, tools: 40, imported: "" },
    { id: "b".repeat(32), title: "Уже импортирована", project: "f:\\work\\other", modified: 1790000000, turns: 1, tools: 3, imported: "fixture-session" },
  ];
  const session = {
    id: "fixture-session",
    title: "Добавить поиск по проекту",
    project: "F:/work/atlas",
    created: new Date().toISOString(),
    updated: new Date().toISOString(),
    pinned: false,
    archived: false,
    status: "idle",
    options: { ...settings },
    stats: {
      model: "local-coder",
      in_tok: 6420,
      out_tok: 832,
      ctx_limit: 131072,
      elapsed: 12.4,
      tps: 67.1,
    },
    messages: [
      {
        id: "fixture-user",
        role: "user",
        text: "Добавь поиск по проекту и проверь результат.",
        attachments: [],
      },
      {
        id: "fixture-assistant",
        role: "assistant",
        complete: true,
        blocks: [
          {
            type: "thinking",
            text: "Изучу структуру проекта и существующие компоненты поиска.",
          },
          {
            type: "tool",
            name: "read_file",
            args: { path: "src/search.py" },
            state: "done",
            result: "def search(query):\n    return []",
          },
          {
            type: "tool",
            name: "edit_file",
            args: { path: "src/search.py" },
            state: "done",
            result: "Updated src/search.py",
          },
          {
            type: "content",
            text: 'Готово. Добавил поиск по имени файла и содержимому.\n\n### Что изменилось\n- Поиск работает без учёта регистра.\n- Результаты сгруппированы по файлам.\n- Пустой запрос возвращает все файлы.\n\n```python\nresults = search_project("config")\n```\n\nПроверка: **12 тестов прошли**.',
          },
        ],
      },
    ],
  };
  session.changes = {
    scope: "session",
    count: 1,
    added: 42,
    removed: 6,
    chars_added: 820,
    chars_removed: 112,
    files: [
      {
        path: "src/search.py",
        status: "M",
        added: 42,
        removed: 6,
        chars_added: 820,
        chars_removed: 112,
        old_bytes: 500,
        new_bytes: 1208,
      },
    ],
  };
  const sessions = [session];
  const emit = () =>
    callbacks.changed.forEach((callback) =>
      callback(JSON.stringify({ type: "session", payload: session })),
    );
  window.__fixture = { session, settings, sessions, emit, calls: [] };
  const bridge = {
    response: { connect: (cb) => callbacks.response.push(cb) },
    changed: { connect: (cb) => callbacks.changed.push(cb) },
    request(raw) {
      const { id, method, args } = JSON.parse(raw);
      window.__fixture.calls.push({ method, args });
      let result = null;
      switch (method) {
        case "bootstrap":
          // A fresh install: no model server, no chats, the first-run setup not done.
          if (sessionStorage.getItem("fixtureFresh")) {
            Object.assign(settings, { ollama_host: "", setup_done: false, update_check: true });
            sessions.length = 0;
          }
          // A test may set what an earlier run left behind, before the page loads.
          Object.assign(settings, JSON.parse(sessionStorage.getItem("fixtureSettings") || "{}"));
          result = { settings, sessions, version: "0.3.0", layout: JSON.parse(sessionStorage.getItem("fixtureLayout") || "{}"),
            commands: JSON.parse(sessionStorage.getItem("fixtureCommands") || "[]"),
            defaults: { theme: "light", font_size: 15, ui_scale: 100, use_think: false, render_fps: 30, send_delay_ms: 1000,
              show_message_time: true, composer_history: true, desktop_notifications: true, telegram_answers: true,
              model_context_tokens: 200000, ollama_host: "" } };
          break;
        case "use_folder":
          settings.default_project = args.folder;
          result = settings;
          break;
        case "workspace":
          if (args.action === "save") {
            const space = { id: args.id || "space-" + (settings.workspaces.length + 1), name: args.name, folders: args.folders };
            settings.workspaces = [...settings.workspaces.filter((row) => row.id !== space.id), space];
            settings.active_workspace = space.id;
            settings.default_project = space.folders[0];
          }
          if (args.action === "select") {
            settings.active_workspace = args.id;
            const space = settings.workspaces.find((row) => row.id === args.id);
            settings.default_project = args.folder || space.folders[0];
          }
          if (args.action === "delete") {
            settings.workspaces = settings.workspaces.filter((row) => row.id !== args.id);
            settings.active_workspace = "";
          }
          result = { ...settings };
          break;
        case "workspace_folder":
          result = "F:/work/folder-" + (window.__fixture.folders = (window.__fixture.folders || 0) + 1);
          break;
        case "cli_sessions":
          result = cliSessions;
          break;
        case "import_cli":
          session.title = "Импортировано";
          result = session;
          break;
        case "notes": {
          // Two notebooks: the one shared by all projects and the open chat's project's.
          const book = args.scope === "project" ? projectNotes : notes;
          if (args.action === "save") {
            const index = book.findIndex((row) => row.title === (args.previous || args.title));
            if (index >= 0) book.splice(index, 1);
            book.unshift({ title: args.title, body: args.body });
          }
          if (args.action === "delete") book.splice(book.findIndex((row) => row.title === args.title), 1);
          result = book.filter((row) => (row.title + row.body).toLowerCase().includes(String(args.query || "").toLowerCase()));
          break;
        }
        case "research_test":
          window.__fixture.researchTests = [...(window.__fixture.researchTests || []), args];
          result = String(args.service.url || "").includes("down")
            ? { ok: false, error: "HTTP 500", results: [], seconds: 0.2 }
            : { ok: true, error: "", seconds: 0.3, results: [
                { title: "First result", url: "https://example.org/first", snippet: "About " + args.query, date: "2026-01-02" },
                { title: "Second result", url: "https://example.org/second", snippet: "", date: "" }] };
          break;
        case "instructions":
          if ("text" in args) window.__fixture.instructions = args.text;
          result = { path: "AGENTS.md", content: window.__fixture.instructions || "", exists: !!window.__fixture.instructions };
          break;
        case "mcp_live":
          result = { probe: true };
          break;
        case "mcp_import":
          window.__fixture.imported = args.text;
          result = window.__fixture.catalog();
          break;
        case "mcp_config":
          result = window.__fixture.catalog();
          break;
        case "paste":
          result = "из буфера";
          break;
        case "catalog":
          result = window.__fixture.catalog();
          break;
        case "get_session":
          result = sessions.find((row) => row.id === args.id && row.messages) || session;
          break;
        case "steering_take": {
          const message = session.messages.find((row) => row.id === args.message_id);
          if (message && message.pending) {
            session.messages = session.messages.filter((row) => row !== message);
            setTimeout(emit, 5);
            // What it was sent with comes back with it (the test puts it on the message).
            result = { ok: true, text: message.text, attachments: [], images: message.sent_images || [], files: message.sent_files || [] };
          } else result = { ok: false };
          break;
        }
        case "turn_diff":
          result = { path: args.path, content: "--- a/x\n+++ b/x\n@@ -1 +1 @@\n-old line\n+new line" };
          break;
        case "turn_revert": {
          const message = session.messages.find((row) => row.id === args.message_id);
          message.reverted = true;
          session.messages = [...session.messages];
          setTimeout(emit, 5);
          result = { restored: (message.turn_files || []).map((row) => row.path) };
          break;
        }
        case "deny_always":
          settings.permission_deny = [...(settings.permission_deny || []), args.rule];
          delete session.question;
          setTimeout(emit, 5);
          result = { rule: args.rule };
          break;
        case "regenerate":
          result = session;
          break;
        case "variant": {
          const answer = session.messages.find((row) => row.id === args.message_id);
          if (answer?.variants) {
            const all = [...answer.variants];
            all.splice(answer.variant_index ?? all.length, 0, { blocks: answer.blocks });
            const chosen = all.splice(args.index, 1)[0];
            answer.blocks = chosen.blocks;
            answer.variants = all;
            answer.variant_index = args.index;
            session.messages = [...session.messages];
          }
          result = session;
          break;
        }
        case "split_watch":
          result = true;
          break;
        case "profile_save": {
          const rows = (settings.settings_profiles || []).filter((row) => row.id !== args.id && row.name !== args.name);
          const id = args.id || "profile-" + (rows.length + 1);
          settings.settings_profiles = [...rows, { id, name: args.name, saved: 1795000000, has_key: false, changed: false }];
          settings.active_profile = id;
          result = settings;
          break;
        }
        case "profile_apply":
          settings.active_profile = args.id;
          result = settings;
          break;
        case "profile_rename":
          settings.settings_profiles = (settings.settings_profiles || []).map((row) => row.id === args.id ? { ...row, name: args.name } : row);
          result = settings;
          break;
        case "profile_delete":
          settings.settings_profiles = (settings.settings_profiles || []).filter((row) => row.id !== args.id);
          result = settings;
          break;
        case "goal":
          if (args.action === "clear") {
            session.goal_last = { condition: session.goal.condition, status: "cleared", reason: "", elapsed: 60, turns: 2, checks: 2 };
            delete session.goal;
          } else if (args.action === "resume") session.goal.paused = "";
          result = session;
          break;
        case "make_shortcut":
          result = { paths: ["C:/Users/me/Desktop/Workroom Agent.lnk", "C:/Users/me/Start Menu/Programs/Workroom Agent.lnk"] };
          break;
        case "open_svg":
          result = window.__fixture.svg ?? '<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg"><circle cx="12" cy="12" r="9" fill="#e33"/></svg>';
          break;
        case "bookmark": {
          const message = session.messages.find((row) => row.id === args.message_id);
          if (message) {
            if (args.value) message.bookmark = new Date().toISOString();
            else delete message.bookmark;
          }
          session.messages = [...session.messages];
          setTimeout(emit, 5);
          result = !!args.value;
          break;
        }
        case "bookmarks":
          result = session.messages.filter((row) => row.bookmark).map((row) => ({ session_id: session.id, title: session.title,
            message_id: row.id, role: row.role, at: row.at || "", marked: row.bookmark,
            snippet: row.text || (row.blocks || []).filter((block) => block.type === "content").map((block) => block.text).join(" ") }));
          break;
        case "schedules_state":
          result = window.__fixture.schedulesState || { enabled: true, tasks: {} };
          break;
        case "schedule_run":
          result = { enabled: true, tasks: { [args.id]: { last: new Date().toISOString(), next: "", error: "", chat: "", waiting: false } } };
          break;
        case "session_bulk": {
          const done = [];
          for (const row of sessions) {
            if (!args.ids.includes(row.id)) continue;
            if (args.action === "archive" || args.action === "unarchive") row.archived = args.action === "archive";
            else if (args.action === "pin" || args.action === "unpin") row.pinned = args.action === "pin";
            else if (args.action === "move") row.workspace_id = args.workspace;
            done.push(row.id);
          }
          if (args.action === "trash") for (const id of args.ids) {
            const index = sessions.findIndex((row) => row.id === id);
            if (index >= 0 && sessions[index] !== session) { sessions.splice(index, 1); done.push(id); }
          }
          result = { sessions, done, skipped: args.action === "trash" && args.ids.includes(session.id) ? [session.id] : [] };
          break;
        }
        case "fork_session": {
          const index = session.messages.findIndex((row) => row.id === args.message_id);
          const user = session.messages[index]?.role === "user";
          const fork = { ...session, id: "fork-1", title: session.title + " · ветка",
            messages: session.messages.slice(0, user ? index : index + 1) };
          sessions.unshift(fork);
          result = { session: fork, sessions, draft: user ? { text: session.messages[index].text, attachments: [] } : null };
          break;
        }
        case "setup_presets":
          result = { has_api_key: false, host: settings.ollama_host,
            network: { available: true, enabled: !settings.setup_done || Boolean(settings.use_mcp && (settings.mcp_enabled || []).includes("network")) },
            browser: { available: true, enabled: Boolean(settings.use_mcp && (settings.mcp_enabled || []).includes("browser")) }, presets: [
            { id: "llamacpp", name: "llama.cpp", url: "http://127.0.0.1:8080/v1", provider: "llamacpp", local: true, site: "https://github.com/ggml-org/llama.cpp" },
            { id: "ollama", name: "Ollama", url: "http://127.0.0.1:11434/v1", provider: "ollama", local: true, site: "https://ollama.com" },
            { id: "openrouter", name: "OpenRouter", url: "https://openrouter.ai/api/v1", provider: "openrouter", keys: "https://openrouter.ai/keys" },
            { id: "deepseek", name: "DeepSeek", url: "https://api.deepseek.com/v1", provider: "auto", keys: "https://platform.deepseek.com/api_keys" }] };
          break;
        case "setup_detect":
          result = [{ id: "ollama", name: "Ollama", url: "http://127.0.0.1:11434/v1", provider: "ollama", local: true, models: ["qwen3:8b", "llama3.2"] }];
          break;
        case "setup_check":
          result = args.key === "good-key" ? { ok: true, models: ["openai/gpt-oss-120b", "qwen/qwen3-coder"] }
            : { ok: false, models: [], error: "the key was refused", status: 401 };
          break;
        case "setup_finish":
          Object.assign(settings, { setup_done: true, language: args.language, theme: args.theme, update_check: args.update_check });
          if (args.url) Object.assign(settings, { ollama_host: args.url, api_provider: args.provider, model: args.model });
          if (args.key) settings.has_api_key = true;
          for (const server of ["network", "browser"]) {
            if (!(server in args)) continue;
            const others = (settings.mcp_enabled || []).filter((name) => name !== server);
            Object.assign(settings, args[server] ? { use_mcp: true, mcp_enabled: [...others, server] } : { mcp_enabled: others });
          }
          result = settings;
          break;
        case "use_temporary":
          settings.default_project = "";
          result = settings;
          break;
        case "choose_project":
          settings.default_project = "F:/work/new-project";
          result = settings.default_project;
          break;
        case "update_check":
          result = { available: true, version: "0.5.0", current: "0.3.0", page: "https://github.com/NjProVk/workroom-agent/releases/tag/v0.5.0",
            notes: "", install: false, manual: true };
          break;
        case "update_skip":
          settings.update_skipped = args.version;
          result = settings;
          break;
        case "settings_export":
          result = { path: "C:/Users/you/workroom-agent-settings.json", count: 120 };
          break;
        case "settings_import":
          result = { settings, count: 118, schemes: 2 };
          break;
        case "save_settings":
          Object.assign(settings, args);
          delete settings.api_key;
          result = settings;
          break;
        case "theme_check":
          result = { theme: { ...args.theme, colors: args.theme.colors || {}, fonts: args.theme.fonts || {} }, warnings: [] };
          break;
        case "session_changes":
          result = session.changes;
          break;
        case "session_diff":
          result = {
            path: args.path,
            content:
              "--- a/src/search.py\n+++ b/src/search.py\n@@ -1,2 +1,4 @@\n-def search(query):\n+def search_project(query):\n+    query = query.casefold()\n     return []",
            added: 42,
            removed: 6,
            chars_added: 820,
            chars_removed: 112,
          };
          break;
        case "browser_start":
          result = session;
          break;
        case "browser":
          if (args.action === "init") window.__fixture.browserStarted = true;
          if (args.action === "close") window.__fixture.browserStarted = false;
          result = {
            available: true,
            connected: !!window.__fixture.browserStarted,
            width: 800,
            height: 600,
            url: "http://localhost/fixture",
            active: "tab",
            tabs: [
              {
                id: "tab",
                title: "Test page",
                url: "http://localhost/fixture",
              },
            ],
            image:
              "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Y9Zf1sAAAAASUVORK5CYII=",
          };
          break;
        case "models":
          result = {
            connected: true,
            models: ["local-coder", "qwen-coder", "deepseek-coder"],
          };
          break;
        case "git_status":
          result = {
            available: true,
            branch: "feature/project-search",
            files: [
              { path: "src/search.py", status: "M", added: 42, removed: 6 },
              {
                path: "tests/test_search.py",
                status: "??",
                added: 38,
                removed: 0,
              },
            ],
          };
          break;
        case "files":
          result = args.path
            ? [{ name: "search.py", path: "src/search.py", directory: false }]
            : [
                { name: "src", path: "src", directory: true },
                { name: "README.md", path: "README.md", directory: false },
              ];
          break;
        case "read_file":
          result = {
            path: args.path,
            content:
              "<script>window.injection=true</script>\ndef search_project(query):\n    return []",
          };
          break;
        case "diff":
          result = {
            path: args.path,
            content:
              "--- a/src/search.py\n+++ b/src/search.py\n@@ -1,2 +1,4 @@\n-def search(query):\n+def search_project(query):\n+    query = query.casefold()\n     return []",
          };
          break;
        case "research_sources":
          // The Sources tab: what a chat's research read, noted and asked, as the app would answer.
          result = window.__fixture.sources || { pages: [], notes: [], queries: [], markdown: "" };
          break;
        case "research_export":
          result = "C:/exports/sources.md";
          break;
        case "tool_media":
          result = "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7";
          break;
        case "media_open": {
          // A media file an answer names: a tiny picture for any that is found, as the app's server
          // would give it out; "missing" in its name is a file that is not there.
          const source = String(args.src || "");
          const web = /^https?:/i.test(source);
          if (/missing/.test(source)) result = { ok: false, error: "missing" };
          else if (web && settings.media_remote !== "always" && !args.confirmed) result = { ok: false, error: "remote" };
          else {
            const kind = /\.gif$/i.test(source) ? "gif" : /\.(mp4|webm)$/i.test(source) ? "video" : /\.(mp3|wav)$/i.test(source) ? "audio" : "image";
            result = { ok: true, kind, name: source.split(/[\\/]/).pop(), size: 43,
              url: "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7" };
          }
          break;
        }
        case "answer":
          delete session.question;
          session.status = "running";
          setTimeout(emit, 5);
          result = true;
          break;
        case "permission":
          session.options.permission_mode = args.mode;
          result = true;
          break;
        case "session_action":
          if (args.action === "rename") session.title = args.title;
          else if (args.action === "move") session.workspace_id = args.workspace;
          else session[args.action] = args.value;
          result = sessions;
          setTimeout(emit, 5);
          break;
        case "diagnostics":
          result = "[worker] Ready. No errors.";
          break;
        case "send":
          session.messages.push(
            { id: "send-user", role: "user", text: args.text, attachments: [] },
            {
              id: "send-assistant",
              role: "assistant",
              complete: true,
              blocks: [
                {
                  type: "content",
                  text: "Ответ агента.\n\n<script>window.injection=true</script>\n\n[unsafe](javascript:alert(1))",
                },
              ],
            },
          );
          result = session;
          break;
        case "cancel":
          // A session still starting gives its message back.
          if (session.status === "starting") {
            session.status = "idle";
            session.messages = session.messages.filter((row) => row.id !== "send-user" && row.id !== "send-assistant");
            setTimeout(emit, 5);
            result = { withdrawn: true, deleted: false };
          } else result = { withdrawn: false };
          break;
        case "external_test":
          result = args.profile.host.includes("down")
            ? { ok: false, error: "ConnectError: refused", models: [] }
            : { ok: true, reply: "OK", seconds: 0.4, model: args.profile.model || "gpt-test", models: ["gpt-test", "gpt-mini"] };
          break;
        case "server_metrics":
          result = window.__fixture.serverMetrics ?? null;
          break;
        case "skills":
          result = window.__fixture.skillList || [];
          break;
        case "skill_install": {
          const installed = { name: "demo-skill", description: "Demo skill from GitHub.", source: args.target, path: "C:/data/skills-test/demo-skill", overridden: false, invocable: true };
          if (!args.replace && window.__fixture.skillList?.length) {
            result = { installed: [], conflicts: ["demo-skill"], skipped: [], path: "" };
            break;
          }
          window.__fixture.skillList = [installed];
          result = { installed: ["demo-skill"], conflicts: [], skipped: ["bad: no SKILL.md"], skills: window.__fixture.skillList,
            folder: args.target === "custom" ? args.custom : "C:/data/skills-test" };
          break;
        }
        case "sampling_defaults":
          result = { temperature: 1.0, top_p: 0.95, top_k: 20 };
          break;
        case "skill_choose":
          result = "D:/my-skills";
          break;
        case "skill_text":
          result = "---\nname: demo-skill\ndescription: Demo skill from GitHub.\n---\n# Demo body";
          break;
        case "skill_remove":
          window.__fixture.skillList = [];
          result = { skills: [] };
          break;
        case "search":
          result = {
            query: args.query, chats: 1, more: false,
            results: args.query.toLowerCase().includes("search_project")
              ? [{ session_id: "fixture-session", title: session.title, project: session.project, updated: session.updated,
                   message_id: "fixture-assistant", agent_id: "", agent_name: "", kind: "assistant", tool: "",
                   snippet: '…results = search_project("config")…' }]
              : [],
          };
          break;
        case "trash":
          result = window.__fixture.trash || { chats: [], backups: [], days: 30 };
          break;
        case "trash_restore":
          window.__fixture.trash = { chats: [], backups: [], days: 30 };
          result = { sessions, ...window.__fixture.trash };
          break;
        case "background_output":
          result = { text: "compiling…\nbuild finished\n", size: 30 };
          break;
        case "extensions":
          result = window.__fixture.extensionsView || JSON.parse(sessionStorage.getItem("fixtureExtensions") || "null")
            || { extensions: [], examples: ["context-bars"], folder: "F:/app-data/AgentSim/extensions" };
          break;
        case "extension_docs":
          result = "# Workroom Agent extensions";
          break;
        case "notify_test":
          result = args.chat_id ? { ok: true } : { ok: false, error: "Notifications are not set up" };
          break;
        case "terminal_open":
          result = window.__fixture.terminal || { cwd: "F:/work/atlas", family: "powershell", running: null, alive: true, entries: [] };
          break;
        case "chat_stats":
          result = window.__fixture.stats || null;
          break;
        case "channels":
        case "channel_delete":
        case "channel_save": {
          const view = window.__fixture.channels || (window.__fixture.channels = {
            channels: [], plugin_errors: [], folder: "F:/app-data/AgentSim/channels", answer_url: "",
            events: ["finished", "failed", "approval", "question", "agent", "webhook", "workflow"],
            kinds: [
              { kind: "webhook", title: "Generic webhook", description: "A JSON POST.", interactive: true, plugin: "",
                fields: [{ name: "url", label: "URL", kind: "secret", required: true, default: "", help: "", placeholder: "https://", choices: [] }] },
              { kind: "ntfy", title: "ntfy", description: "Push notifications.", interactive: true, plugin: "",
                fields: [{ name: "server", label: "Server", kind: "url", required: true, default: "https://ntfy.sh", help: "", placeholder: "", choices: [] },
                         { name: "topic", label: "Topic", kind: "text", required: true, default: "", help: "", placeholder: "", choices: [] },
                         { name: "token", label: "Access token", kind: "secret", required: false, default: "", help: "", placeholder: "", choices: [] },
                         { name: "answers", label: "Answer the agent from here", kind: "toggle", required: false, default: true, help: "", placeholder: "", choices: [] }] },
              { kind: "home-assistant", title: "Home Assistant", description: "", interactive: false, plugin: "home.py", fields: [] },
            ],
          });
          if (method === "channel_save") {
            const row = { id: args.id || "c" + (view.channels.length + 1), kind: args.kind, name: args.name, enabled: args.enabled,
              events: args.events, background_only: args.background_only, config: args.config,
              saved_secrets: Object.keys(args.secrets || {}), missing: false,
              title: view.kinds.find((kind) => kind.kind === args.kind).title, can_answer: args.kind === "ntfy", error: "" };
            view.channels = view.channels.filter((item) => item.id !== row.id).concat([row]);
          }
          if (method === "channel_delete") view.channels = view.channels.filter((item) => item.id !== args.id);
          result = JSON.parse(JSON.stringify(view));
          break;
        }
        case "channel_test":
          result = { ok: true };
          break;
        case "schemes":
        case "scheme_save":
        case "scheme_delete":
        case "scheme_run":
        case "scheme_stop": {
          const view = window.__fixture.schemes || (window.__fixture.schemes = {
            schemes: [], runs: [], mcp: ["github", "browser"], default_project: "F:/work/atlas",
            mcp_tools: { github: ["create_issue", "list_issues"], browser: [] },
            profiles: [{ id: "cloud-fast", name: "Cloud fast", model: "qwen3-coder", provider: "openrouter" }],
            inherited: { model_context_tokens: 200000, model_silence_timeout: 600, max_tool_concurrency: 10, subagents_max_concurrent: 2,
              subagents_max_turns: 1000, subagents_timeout: 0, skills_enabled: true, persistent_memory: true, vision_enabled: true,
              subagents_allow_tools: true, subagents_allow_mcp: false, sampling: { temperature: 0.7 }, mcp_enabled: ["github"], reasoning: "medium" },
            tools: [{ name: "read_file", read_only: true, destructive: false, description: "Read a file" },
                    { name: "write_file", read_only: false, destructive: true, description: "Write a file" }] });
          if (method === "scheme_save") {
            const id = args.id || "s" + (view.schemes.length + 1);
            view.schemes = view.schemes.filter((row) => row.id !== id).concat([{ ...JSON.parse(JSON.stringify(args)), id }]);
            result = { id, ...JSON.parse(JSON.stringify(view)) };
            break;
          }
          if (method === "scheme_run") {
            const scheme = view.schemes.find((row) => row.id === args.id);
            view.runs.push({ id: "r" + (view.runs.length + 1), scheme_id: args.id, name: scheme.name, task: args.task,
              status: "running", chat: "fixture-session", current_block: scheme.blocks[0].name, started: 1, finished: null,
              result: "", reason: "", steps: [{ block: scheme.blocks[0].id, name: scheme.blocks[0].name, chat: "fixture-session",
                status: "running", confident: null, route: "", summary: "" }] });
          }
          if (method === "scheme_stop") view.runs.forEach((run) => { if (run.id === args.run) run.status = "stopped"; });
          if (method === "scheme_delete") view.schemes = view.schemes.filter((row) => row.id !== args.id);
          result = JSON.parse(JSON.stringify(view));
          break;
        }
        case "webhooks":
        case "webhooks_configure":
        case "webhook_save":
        case "webhook_delete": {
          const view = window.__fixture.webhooks || (window.__fixture.webhooks = {
            enabled: false, host: "127.0.0.1", port: 8787, public_url: "", running: false, error: "", base_url: "", hooks: [],
            schemes: [{ id: "s1", name: "Parser repair" }] });
          if (method === "webhooks_configure") {
            Object.assign(view, { enabled: args.enabled, host: args.host, port: args.port, public_url: args.public_url,
              running: args.enabled, base_url: args.enabled ? `http://${args.host}:${args.port}` : "" });
          }
          let token = "";
          if (method === "webhook_save") {
            const id = args.id || "h" + (view.hooks.length + 1);
            view.hooks = view.hooks.filter((row) => row.id !== id).concat([{ ...args, id,
              url: view.base_url ? `${view.base_url}/hooks/${id}` : "", last: null, running: [] }]);
            if (!args.id || args.new_token) token = "tok-" + id;
            result = { id, ...JSON.parse(JSON.stringify(view)), token };
            break;
          }
          if (method === "webhook_delete") view.hooks = view.hooks.filter((row) => row.id !== args.id);
          result = JSON.parse(JSON.stringify(view));
          break;
        }
        case "channel_docs":
          result = "# Workroom Agent: notification channels of your own";
          break;
        case "voice_transcribe":
          result = { text: window.__fixture.voiceText || "распознанный текст" };
          break;
        default:
          result = true;
      }
      setTimeout(
        () =>
          callbacks.response.forEach((callback) =>
            callback(JSON.stringify({ id, result, error: null })),
          ),
        0,
      );
    },
  };
  window.__fixture.catalog = () => ({
    modes: ["agent", "chat", "debug", "orchestrator"],
    mcp: [
      { name: "browser", transport: "stdio" },
      { name: "filesystem", transport: "stdio" },
    ],
    skills: [
      { name: "python-review", description: "Review Python changes" },
      { name: "project-map", description: "Explore a project" },
    ],
    tools,
    probing: false,
  });
  window.__fixture.send = (type, payload) =>
    callbacks.changed.forEach((callback) => callback(JSON.stringify({ type, payload })));
  window.qt = { webChannelTransport: {} };
  window.QWebChannel = function (_transport, callback) {
    callback({ objects: { desktop: bridge } });
  };
})();
