/* Test-only WebChannel fixture. Never loaded by the application. */
(() => {
  const callbacks = { response: [], changed: [] };
  const settings = {
    engine_path: "F:/work/agent_sim",
    python_path: "",
    trash_days: 30, backup_keep: 7,
    theme: "light", theme_light: "light", theme_dark: "dark",
    language: "ru",
    font_size: 15,
    ui_scale: 100,
    line_spacing: 100,
    reading_font: "",
    high_contrast: false,
    safe_colors: false,
    less_motion: false,
    one_hand_keys: "",
    sidebar_side: "start",
    tab_close_side: "end",
    split_side: "end",
    menu_side: "end",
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
    planning_enabled: true,
    openrouter_attribution: true,
    subagents_compaction: true,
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
    compact_through_cache: false,
    point_edit: true,
    show_once: true,
    custom_commands: [],
    secret_mask: "off",
    secret_mask_words: "",
    task_queue: false,
    task_board: false,
    answer_checks: [],
    project_library: false,
    watchers: false,
    library_mode: "words",
    library_embed_url: "",
    library_embed_model: "",
    phone_page: false,
    phone_port: 8765,
    phone_view_only: false,
    web_render: false,
    web_render_url: "",
    web_render_key_at: 0,
    has_web_render_key: false,
    compact_instructions: "",
    compact_archive: true,
    ollama_host: "http://localhost:8080/v1",
    model: "local-coder",
    api_provider: "auto",
    reasoning_effort: "medium",
    model_context_tokens: 131072,
    show_message_time: true,
    composer_history: true,
    desktop_notifications: true,
    desktop_notify_finished: true,
    keep_awake: true,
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
    can_make_shortcut: "windows", has_terminal_command: true,
    subagents_background: true,
    subagents_messages: true,
    openrouter_sort: "",
    openrouter_order: [],
    openrouter_fallbacks: true,
    openrouter_zdr: false,
    thinking_stop_mode: "auto",
    thinking_stop_note: "[The user stopped your reasoning. What you had worked out so far: {reasoning}. Act now.]",
    thinking_stop_close: "The user stopped my reasoning here, so I act now on what I have worked out.",
    goal_judge: "",
    goal_max_turns: 30,
    goal_stall_turns: 3,
    show_cache_stats: true,
    cache_warn_tokens: 8000,
    answer_variants: true,
    confirm_regenerate: true,
    split_view: true,
    split_width: 520,
    sidebar_menu_fold: 0,
    secret_guard: true,
    mcp_tool_changes: true,
    rule_of_two: false,
    outside_frame: false,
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
    layers: true, layers_held: "ask", layers_touched: "ask",
    notebook_titles_in_prompt: false,
    memory_line: true,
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
    speech_enabled: false,
    speech_engine: "system",
    speech_url: "",
    speech_model: "",
    speech_voice: "",
    speech_rate: 100,
    speech_auto: false,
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
    prompt_cache_marks: true,
    claude_prompt_cache: true,
    engine_ready: true,
    chat_titles: true,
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
    web_allow_hosts: [],
    shortcuts: {},
    own_shortcuts: [],
    switchable: ["mark_unread", "show_draft_marks", "single_model_stream"],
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
      { name: "read_file", description: "Read a file.", read_only: true, destructive: false },
      { name: "write_file", description: "Write a file.", read_only: false, destructive: true },
      { name: "todo_write", description: "Track tasks", read_only: false, destructive: false },
    ],
    mcp: {
      browser: { status: "ready", error: "", tools: [
        { name: "browser_click", description: "Click an element (once)." },
        { name: "browser_navigate", description: "Open a page" },
      ] },
      filesystem: { status: "failed", error: "ImportError: no module", tools: [] },
    },
  };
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
      window.__fixture.lastId = id;
      // Requests a test has the app's own code answer (tests/test_programs_page.py).
      if ((window.fixtureAnswers || []).includes(method)) {
        window.fixtureAnswer(method, JSON.stringify(args || {})).then((told) =>
          callbacks.response.forEach((callback) => callback(JSON.stringify({ id, ...JSON.parse(told) }))));
        return;
      }
      let result = null;
      switch (method) {
        case "model_place":
          result = { own: window.__fixtureOwn ?? /^https?:\/\/(localhost|127\.)/.test(settings.ollama_host) };
          break;
        case "bootstrap":
          // A fresh install: no model server, no chats, the first-run setup not done.
          if (sessionStorage.getItem("fixtureFresh")) {
            Object.assign(settings, { ollama_host: "", setup_done: false, update_check: true });
            sessions.length = 0;
          }
          // A test may set what an earlier run left behind, before the page loads.
          Object.assign(settings, JSON.parse(sessionStorage.getItem("fixtureSettings") || "{}"));
          result = { settings, sessions, version: "0.3.0", began: 2, layout: JSON.parse(sessionStorage.getItem("fixtureLayout") || "{}"),
            commands: JSON.parse(sessionStorage.getItem("fixtureCommands") || "[]"),
            defaults: { theme: "light", theme_light: "light", theme_dark: "dark", font_size: 15, ui_scale: 100, line_spacing: 100, reading_font: "", high_contrast: false, safe_colors: false, less_motion: false, one_hand_keys: "", use_think: false, render_fps: 30, send_delay_ms: 1000, screen_key: "Ctrl+Alt+S",
              show_message_time: true, composer_history: true, desktop_notifications: true, telegram_answers: true,
              model_context_tokens: 200000, ollama_host: "", openrouter_fallbacks: true, openrouter_zdr: false } };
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
          result = window.fixtureFolder || "F:/work/folder-" + (window.__fixture.folders = (window.__fixture.folders || 0) + 1);
          break;
        case "cli_sessions":
          result = cliSessions;
          break;
        case "import_cli":
          session.title = "Импортировано";
          result = session;
          break;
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
          result = { path: "AGENTS.md", content: window.__fixture.instructions || "", exists: !!window.__fixture.instructions, state: "s1", limit: 32000 };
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
        case "subagent_send": {
          // As the app does: the message waits in the subagent's transcript, above the answer being
          // written; a subagent that has finished takes none.
          const agent = (session.subagents || {})[args.subagent_id];
          if (agent && agent.status === "running") {
            const row = { id: "to-agent-" + (agent.messages.length + 1), role: "steering", text: args.text, attachments: [], images: [], pending: true };
            const last = agent.messages.at(-1);
            agent.messages.splice(last && last.role === "assistant" && !last.complete ? -1 : agent.messages.length, 0, row);
            setTimeout(emit, 5);
            result = { ok: true };
          } else result = { ok: false };
          break;
        }
        case "subagent_take": {
          const agent = (session.subagents || {})[args.subagent_id];
          const message = agent && agent.messages.find((row) => row.id === args.message_id);
          if (message && (message.pending || message.left)) {
            agent.messages = agent.messages.filter((row) => row !== message);
            setTimeout(emit, 5);
            result = { ok: true, text: message.text };
          } else result = { ok: false };
          break;
        }
        case "turn_diff":
          result = window.__fixture.changed?.[args.path] ? structuredClone(window.__fixture.changed[args.path]) : { path: args.path, content: "--- a/x\n+++ b/x\n@@ -1 +1 @@\n-old line\n+new line" };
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
        case "queue": {
          // The task queue, kept by the fixture as the app keeps it.
          const box = (window.__fixture.queue = window.__fixture.queue ||
            { tasks: [], run: { state: "idle", id: "", at: "", started: null, finished: null }, options: { continue_on_error: true, defer_questions: true } });
          const find = (id) => box.tasks.find((row) => row.id === id);
          const named = (values) => ({ text: values.text, title: values.text.split("\n")[0], folder: values.folder || "",
            project: (values.folder || "").split(/[\\/]/).filter(Boolean).pop() || "", model: values.model || "", permission_mode: values.permission_mode || "" });
          if (args.action === "add") {
            box.tasks.push({ id: "task-" + (box.count = (box.count || 0) + 1), ...named(args), status: "waiting", chat: "", chat_there: false, note: null, files: 0 });
          } else if (args.action === "edit") Object.assign(find(args.id), named(args));
          else if (args.action === "remove") box.tasks = box.tasks.filter((row) => row.id !== args.id);
          else if (args.action === "move") {
            const row = find(args.id);
            box.tasks = box.tasks.filter((one) => one !== row);
            const at = box.tasks.findIndex((one) => one.id === args.before);
            box.tasks.splice(at < 0 ? box.tasks.length : at, 0, row);
          } else if (args.action === "retry") Object.assign(find(args.id), { status: "waiting", note: null, chat: "", chat_there: false });
          else if (args.action === "clear") box.tasks = box.tasks.filter((row) => !["done", "failed", "stopped"].includes(row.status));
          else if (args.action === "options") box.options = { continue_on_error: args.continue_on_error, defer_questions: args.defer_questions };
          else if (args.action === "start") {
            box.run = { ...box.run, state: "running", at: "", started: 1765155600, finished: null };
            const first = box.tasks.find((row) => row.status === "waiting");
            if (first) Object.assign(first, { status: "running", chat: "one", chat_there: true, steps: 4, started: 1765155600 });
          } else if (args.action === "schedule") box.run = { ...box.run, state: "scheduled", at: "2026-12-08T" + args.time + ":00" };
          else if (args.action === "stop") box.run = { ...box.run, state: "idle", at: "", finished: box.run.started ? 1765159200 : null };
          const counts = Object.fromEntries(["waiting", "running", "asking", "done", "failed", "stopped"]
            .map((name) => [name, box.tasks.filter((row) => row.status === name).length]));
          result = { enabled: !!settings.task_queue, tasks: box.tasks, run: box.run, options: box.options, counts };
          break;
        }
        case "board":
          result = window.__fixture.board || { queue: [], queue_on: !!settings.task_queue, working: [], waiting: [], done: [] };
          break;
        case "check": {
          const folder = args.folder || session.project;
          if (args.action === "save") {
            const rows = (settings.answer_checks || []).filter((row) => row.folder !== folder);
            const row = { id: args.id || "check-" + (rows.length + 1), folder, commands: args.commands, when: args.when || "changed",
              attempts: args.attempts ?? 3, timeout: args.timeout ?? 600, enabled: args.enabled !== false };
            if (row.commands.length) rows.push(row);
            settings.answer_checks = rows;
            result = { folder, check: row.commands.length ? row : null, checks: rows };
          } else if (args.action === "state") {
            result = { folder, check: (settings.answer_checks || []).find((row) => row.folder === folder) || null, running: false };
          } else result = true;
          break;
        }
        case "library": {
          const box = (window.__fixture.library = window.__fixture.library || { docs: [], count: 0 });
          const folder = args.folder || (window.__fixture.libraryFolder ?? session.project); // as library_hub.action takes it
          const doc = (values) => ({ id: "doc-" + (box.count += 1), kind: "pdf", source: "", size: 1000, pages: 0, chunks: 0, status: "queued",
            progress: 0, error: "", refresh: "", ...values });
          let skipped;
          if (args.action === "choose_files") box.docs.push(doc({ name: "Supply contract.pdf", status: "parsing", progress: 0.61 }));
          else if (args.action === "choose_folder") box.docs.push(doc({ name: "Returns policy.docx", kind: "docx", status: "ready", pages: 12, chunks: 30, progress: 1 }));
          else if (args.action === "upload") {
            for (const file of args.files) box.docs.push(doc({ name: file.name, kind: "text", status: "ready", pages: 1, chunks: 2, progress: 1 }));
            skipped = [];
          } else if (args.action === "add_url") {
            box.docs.push(doc({ name: args.url.replace(/^https?:\/\//, ""), kind: "url", source: args.url, status: "ready", pages: 1, chunks: 4, progress: 1, refresh: args.refresh }));
          } else if (args.action === "remove") box.docs = box.docs.filter((row) => row.id !== args.doc);
          else if (args.action === "retry") Object.assign(box.docs.find((row) => row.id === args.doc), { status: "ready", error: "", pages: 3, progress: 1 });
          else if (args.action === "refresh") box.docs.find((row) => row.id === args.doc).refresh = args.refresh;
          if (args.action === "search") {
            result = { results: args.query === "zebra" ? [] : [
              { name: "Returns policy.docx", page: 3, pages: 12, heading: "Returns", kind: "docx", text: "A return is accepted within 14 calendar days." },
              { name: "Supply contract.pdf", page: 31, pages: 48, heading: "7.4", kind: "pdf", text: "The costs of the return transport are borne by the supplier." }] };
            break;
          }
          const ready = box.docs.filter((row) => row.status === "ready");
          result = { enabled: !!settings.project_library, folder, docs: folder ? box.docs : [], mode: settings.library_mode || "words",
            stats: { docs: ready.length, pages: ready.reduce((sum, row) => sum + row.pages, 0), chunks: ready.reduce((sum, row) => sum + row.chunks, 0) },
            vectors: settings.library_mode !== "words" && settings.library_embed_url ? { model: settings.library_embed_model, left: window.__fixture.vectorsLeft || 0 } : null,
            error: window.__fixture.libraryError || "", ...(skipped ? { skipped } : {}) };
          break;
        }
        case "phone": {
          const box = (window.__fixture.phone = window.__fixture.phone || { code: "", until: 0, devices: [] });
          if (args.action === "code") Object.assign(box, { code: "417902", until: Date.now() / 1000 + 300 });
          else if (args.action === "revoke") box.devices = box.devices.filter((row) => row.id !== args.id);
          // A small pattern stands in for the code of the address.
          const rows = Array.from({ length: 21 }, (_row, y) => Array.from({ length: 21 }, (_cell, x) => ((x * y + x + y) % 3 ? "0" : "1")).join(""));
          result = { enabled: !!settings.phone_page, running: !!settings.phone_page && !window.__fixture.phoneError, error: window.__fixture.phoneError || "",
            port: settings.phone_port, addresses: [`http://192.168.1.20:${settings.phone_port}/`, `http://10.8.0.2:${settings.phone_port}/`],
            url: `http://192.168.1.20:${settings.phone_port}/`, qr: rows, code: box.code, code_until: box.until, view_only: !!settings.phone_view_only,
            devices: box.devices };
          break;
        }
        case "screen": {
          // The key in any program: another one holds what a test says; a pick gives a picture of one point.
          const held = window.__fixture.heldKeys || [];
          const about = (key) => (held.includes(key) ? { error: "busy", offer: "Ctrl+Alt+Q" } : key === "Ctrl+Alt+Z" ? { error: "letter", letter: "ż", offer: "Ctrl+Alt+Q" } : { error: "" });
          result = args.action === "state" ? { key: settings.screen_key, command: window.__fixture.screenCommand || "", ...about(settings.screen_key) }
            : args.action === "try" ? about(args.key)
            : args.action === "pick" ? window.__fixture.screenPicked ?? null : true;
          break;
        }
        case "servers_state":
          result = { servers: window.__fixture.servers || [], gpu: window.__fixture.gpu || [] };
          break;
        case "power": {
          const power = (window.__fixture.power ||= { after: "none", ends: null, done: 0 });
          if (args.after) Object.assign(power, { after: args.after, ends: null });
          if (args.cancel) Object.assign(power, { after: "none", ends: null });
          result = { ...power };
          break;
        }
        case "server_wait":
          result = { ok: true };
          break;
        case "model_there":
          result = null;
          break;
        case "server_on_demand": {
          const server = (window.__fixture.servers || []).find((row) => row.id === args.id);
          server.on_demand = args.on;
          result = { servers: window.__fixture.servers || [] };
          break;
        }
        case "server_save": {
          const rows = (window.__fixture.servers = window.__fixture.servers || []);
          const profile = { ...args.profile, id: args.profile.id || "server-" + (rows.length + 1), state: "stopped",
            engine_name: { llamacpp: "llama.cpp", ollama: "Ollama", lmstudio: "LM Studio" }[args.profile.engine] || "" };
          const at = rows.findIndex((row) => row.id === profile.id);
          if (at >= 0) rows[at] = profile; else rows.push(profile);
          result = { id: profile.id, servers: rows };
          break;
        }
        case "server_delete":
          window.__fixture.servers = (window.__fixture.servers || []).filter((row) => row.id !== args.id);
          result = { servers: window.__fixture.servers };
          break;
        case "server_start":
        case "server_stop":
          for (const row of window.__fixture.servers || []) if (row.id === args.id) row.state = method === "server_start" ? "starting" : "stopped";
          result = { servers: window.__fixture.servers || [] };
          break;
        case "server_log":
          result = { text: "llama server listening at http://127.0.0.1:8080" };
          break;
        case "server_there":
          result = !!window.__fixture.serverThere; // one that somebody else started at its address
          break;
        case "server_use": {
          const row = (window.__fixture.servers || []).find((one) => one.id === args.id);
          Object.assign(settings, { ollama_host: row.url, api_provider: row.engine === "llamacpp" ? "llamacpp" : "auto" });
          result = { ...settings };
          break;
        }
        case "memory": {
          // The app's own code behind it (tests/test_memory_page.py), or two notes that stay as they are.
          if (!window.memoryBackend) {
            const note = { updated: "2026-12-01 10:00:00", until: "", author: "agent", project: "atlas", used: 2, chat: null, not_here: [], unused: false, doubted: false };
            result = { notes: [{ ...note, scope: "global", title: "Предпочтения", body: "Отвечать кратко" }, { ...note, scope: "project", title: "Сборка", body: "Тесты запускаются из .venv" }],
              past: [], rivals: [], others: [], project: "atlas", days: 30, chat: null };
            break;
          }
          window.memoryBackend(args).then((answer) => callbacks.response.forEach((callback) => callback(JSON.stringify({ id, ...answer }))));
          return;
        }
        case "own_model": {
          // With the app's own code behind it (tests/test_own_model_page.py), or one fixed offer.
          if (window.ownBackend) {
            window.ownBackend(method, args).then((answer) => callbacks.response.forEach((callback) => callback(JSON.stringify({ id, ...answer }))));
            return;
          }
          const build = { build: "cuda13", files: ["engine.zip"], size: 656026160 };
          const model = { model: { id: "small", name: "Small Model", license: "Apache-2.0", license_url: "https://huggingface.co/x/y",
            builds: [{ name: "Q4_K_M", files: [{ path: "small.gguf", size: 5 * 2 ** 30 }] }] }, build: { name: "Q4_K_M", files: [] },
            size: 5 * 2 ** 30, fits: "fast", spill: 0, vision: "", role: "best" };
          const folders = { engines: "F:\\Workroom Agent\\engines", models: "F:\\Workroom Agent\\models" };
          const offer = { engine: "llamacpp", version: "b1", label: "v1.0.0", license: "MIT", published: "2026-12-01", site: "https://github.com", builds: [build] };
          result = args.action === "overview" ? { computer: { memory: { total: 2 ** 36 } }, card: { name: "RTX 4080", memory: 2 ** 34 }, memory: { kind: "card" }, folders,
              places: [{ folder: "F:\\Workroom Agent", free: 2 ** 36 }], found: [], here: null, installed: [], engine: offer, offers: [offer], sites: {}, files: [],
              models: [model], options: { engines_dir: "", models_dir: "", mirror: "", table: "", token: false }, job: null }
            : args.action === "plan" ? { id: "p1", choice: args.choice, engine: { program: "" }, model: { name: "Small Model", vision: "", license: "Apache-2.0" }, folders,
              items: [{ kind: "engine", name: "engine.zip", size: build.size }, { kind: "model", name: "small.gguf", size: model.size }],
              download: build.size + model.size, disks: [{ folder: folders.models, free: 2 ** 36, need: 1, left: 2 ** 35, short: false }], hosts: ["github.com", "huggingface.co"] }
              : args.action === "shelf" ? { engines: [], models: [], folders, places: [] } : null;
          break;
        }
        case "own_model_file":
          result = window.__fixture.picked || null;
          break;
        case "server_file":
          // The system's dialog: a program, a model, or the model's vision part.
          result = { model: "D:\\models\\Qwen3-VL-8B-Q4_K_M.gguf", vision: "D:\\models\\picked-mmproj.gguf" }[args.kind] ||
            "C:\\Program Files\\llama\\llama-server.exe";
          break;
        case "server_catalog":
          // What an engine has on this computer, as a test set it.
        {
          const rows = (window.__fixture.modelCatalog || {})[args.engine] || {};
          result = { engine: args.engine, program: args.program, found: [], models: [], error: "", ...rows,
            resolved: (rows.found || []).includes(args.program) ? args.program : rows.resolved || "" };
          break;
        }
        case "server_strata":
          result = (window.__fixture.strataAnswers || {})[args.id || args.path] ||
            { ok: false, error: "These files cannot be used as they are" };
          break;
        case "server_vision":
          result = window.__fixture.visionBeside === false ? { path: "", count: 0 }
            : { path: "D:\\models\\mmproj-Qwen3-VL-8B-F16.gguf", count: 1 };
          break;
        case "speech_synthesize":
          // A moment of silence as a WAV file: enough for the page to decode and play.
          result = { mime: "audio/wav", audio: window.__fixture.sound };
          break;
        case "command_expand": {
          const row = (settings.custom_commands || []).find((one) => args.text.trim().split(/\s+/)[0] === "/" + one.name);
          const typed = args.text.trim().split(/\s+/).slice(1).join(" ");
          result = { name: row.name, text: row.text.replace("{{args}}", typed).replace("{{file}}", args.open_file || "") };
          break;
        }
        case "pin_message": {
          const message = session.messages.find((row) => row.id === args.message_id);
          if (message) {
            if (args.value) message.pinned = new Date().toISOString();
            else delete message.pinned;
          }
          session.messages = [...session.messages];
          setTimeout(emit, 5);
          result = !!args.value;
          break;
        }
        case "notes": {
          // The app's own code behind it (tests/test_notes_page.py), or two notes that stay as they are.
          if (window.notesBackend) {
            window.notesBackend(method, args).then((answer) => callbacks.response.forEach((callback) => callback(JSON.stringify({ id, ...answer }))));
            return;
          }
          const made = "2026-12-01T10:00:00+00:00", notes = args.scope === "chat" ? [] : [
            { id: "n1", text: "Разделить проверки на пять частей", made, everywhere: false, project: "atlas", chat: { id: session.id, message: "a", title: session.title } },
            { id: "n2", text: "Спросить про старый адрес", made, everywhere: true, project: "atlas", chat: null }];
          result = { note: null, notes, total: notes.length, bookmarks: session.messages.filter((row) => row.bookmark).length, project: "atlas" };
          break;
        }
        case "bookmarks":
          if (window.notesBackend) {
            window.notesBackend(method, args).then((answer) => callbacks.response.forEach((callback) => callback(JSON.stringify({ id, ...answer }))));
            return;
          }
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
          result = window.__fixtureServerModels ? { ok: true, models: window.__fixtureServerModels }
            : args.key === "good-key" ? { ok: true, models: ["openai/gpt-oss-120b", "qwen/qwen3-coder"] }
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
        case "terminal_command": {  // Settings -> About: a list in memory, as services/terminal_command.py answers
          const command = window.__fixtureCommand ||= { can: true, on: false, other: "", line: "" };
          if (args.what !== "state") command.on = args.what === "add";
          result = { ...command, line: command.on ? command.line : "" };
          break;
        }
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
          // Like the app: a saved key comes back only as "there is one".
          if (args.web_render_key) settings.has_web_render_key = true;
          if (args.clear_web_render_key) settings.has_web_render_key = false;
          delete settings.web_render_key;
          delete settings.clear_web_render_key;
          result = settings;
          break;
        case "theme_check":
          result = { theme: { ...args.theme, colors: args.theme.colors || {}, fonts: args.theme.fonts || {} }, warnings: [] };
          break;
        case "session_changes":
          result = session.changes;
          break;
        case "session_diff":
          result = window.__fixture.changed?.[args.path] ? structuredClone(window.__fixture.changed[args.path]) : {
            path: args.path,
            content:
              "--- a/src/search.py\n+++ b/src/search.py\n@@ -1,2 +1,4 @@\n-def search(query):\n+def search_project(query):\n+    query = query.casefold()\n     return []",
            added: 42,
            removed: 6,
            chars_added: 820,
            chars_removed: 112,
          };
          break;
        case "shown":
          result = { actions: [], secrets: [] };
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
            tabs: window.__fixture.browserTabs || [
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
        case "pick_model":
          result = { connection: args.connection, model: args.model };
          (sessions.find((row) => row.id === args.id) || session).picked = result;
          break;
        case "connection_use":
        case "connection_save":
        case "connection_rename":
        case "connection_delete": {
          // Saved connections in memory, as sim_gui/services/connections.py keeps them.
          const rows = settings.connections, row = rows.find((one) => one.id === args.connection);
          const use = (one) => Object.assign(settings, { connection: one.id, ollama_host: one.host, model: one.model, has_api_key: one.has_key });
          if (method === "connection_use") use(row);
          if (method === "connection_rename") row.name = args.name;
          if (method === "connection_save") {
            rows.push({ id: "c" + (rows.length + 1), name: args.name, host: args.values.ollama_host, model: args.values.model, provider: "auto", has_key: !!args.values.api_key, window: 0 });
            use(rows.at(-1));
          }
          if (method === "connection_delete") {
            settings.connections = rows.filter((one) => one !== row);
            if (settings.connection === row.id) use(settings.connections[0]);
          }
          result = structuredClone(settings);
          break;
        }
        case "models":
          if (args.connection && window.__fixtureLists) {
            result = window.__fixtureLists[args.connection] || { connected: false, models: [] };
            break;
          }
          result = {
            connected: true,
            models: window.__fixtureModels || ["local-coder", "qwen-coder", "deepseek-coder"],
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
          if (typeof window.__fixture.folders?.[args.path] === "string") throw new Error(window.__fixture.folders[args.path]); // one that cannot be read
          result = window.__fixture.folders ? structuredClone(window.__fixture.folders[args.path || ""] || []) : args.path
            ? [{ name: "search.py", path: "src/search.py", directory: false }]
            : [
                { name: "src", path: "src", directory: true },
                { name: "README.md", path: "README.md", directory: false },
              ];
          for (const file of result)  // closed in Settings -> Locks, as lock_desk.mark_files says
            if (window.__fixture.settings.locks_enabled && window.__fixture.locks?.files.includes(file.path)) file.locked = { rule: "/" + file.path, source: "user" };
          break;
        case "find_files": {
          // The files of the folders given to the page whose path has all the words.
          const words = args.words.toLowerCase().split(/\s+/).filter(Boolean);
          const files = Object.values(window.__fixture.folders || {}).flat().filter((one) => one.path && !one.directory && words.every((word) => one.path.toLowerCase().includes(word)));
          result = { files, more: false };
          break;
        }
        case "read_file":
          result = window.__fixture.opened?.[args.path] ? structuredClone(window.__fixture.opened[args.path]) : {
            path: args.path,
            content:
              "<script>window.injection=true</script>\ndef search_project(query):\n    return []",
          };
          break;
        case "diff":
          result = window.__fixture.changed?.[args.path] ? structuredClone(window.__fixture.changed[args.path]) : {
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
          result = window.__fixtureMedia || "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7";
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
        case "allow_here":
          delete session.question;
          session.status = "running";
          setTimeout(emit, 5);
          result = { permits: [] };
          break;
        case "allow_lasting":
          delete session.question;
          session.status = "running";
          setTimeout(emit, 5);
          result = { rules: [], project: "" };
          break;
        case "chat_permits":
          result = { rules: [], any: false };
          break;
        case "chat_mode": {
          const chat = sessions.find((row) => row.id === args.id) || session;
          chat.mode = { ...(chat.mode || {}), ...args.mode };
          result = chat.mode;
          break;
        }
        case "permission":
          session.options.permission_mode = args.mode;
          result = true;
          break;
        case "session_action": {
          const chat = sessions.find((row) => row.id === args.id) || session;
          if (args.action === "rename") chat.title = args.title ?? chat.title;
          else if (args.action === "move") chat.workspace_id = args.workspace;
          else chat[args.action] = args.value;
          result = sessions;
          setTimeout(emit, 5);
          break;
        }
        case "diagnostics":
          result = "[worker] Ready. No errors.";
          break;
        case "send":
          { const refused = window.__fixture.refuseSend?.(args); if (refused) throw new Error(refused); }
          session.messages.push(
            { id: "send-user", role: "user", text: args.text, attachments: [], ...(args.points?.length ? { points: args.points } : {}) },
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
          if (session.status === "starting" || args.undo) {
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
        case "trash_work":
          result = window.__fixture.trashWork || [];
          break;
        case "trash":
        case "trash_purge":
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
          result = args.chat_id ? { ok: true } : { ok: false, code: "notifyNotSet", error: "Notifications are not set up" };
          break;
        case "telegram_find":
          result = window.__fixture.telegramFound || { ok: false, code: "telegramFindNone", error: "Nobody has written to this bot yet." };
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
            events: ["finished", "failed", "approval", "question", "agent", "webhook", "workflow", "watch"],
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
            tools: [{ name: "read_file", read_only: true, destructive: false, description: "Read a file." },
                    { name: "write_file", read_only: false, destructive: true, description: "Write a file." }] });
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
        case "programs":
          // The security programs (Settings -> Bug bounty): none yet. Their own tests have the app's code answer.
          result = window.__fixture.programs || { on: false, unreadable: "", programs: [], here: { name: "PC", system: "Windows 11" }, machines: [], proxies: [],
            helpers: [{ rule: "docs.python.org", note: "", group: "docs" }, { rule: "pypi.org", note: "", group: "packages" }],
            fresh: { id: "", name: "", platform: "own", link: "", folders: [], targets: [], exclusions: [], helpers: [{ rule: "pypi.org", note: "" }], headers: [], user_agent: "",
              rate: 5, burst: 10, parallel: 4, automation: "unknown", forbidden: "", safe_harbor: "unknown", disclosure: "unknown", contacts: "", addresses: [], machines: [],
              here: true, hide_targets: false, proxy: "" } };
          break;
        case "program_chat":
          result = null;
          break;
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
        case "what_if": {
          // What chats would have cost (Settings -> Connection); window.__fixtureWhatIf: its answer's parts.
          const own = window.__fixtureWhatIf || {};
          if (!args.scope) {
            result = own.choices || { chats: [{ id: "fixture-session", title: "Fixture", project: "C:/work", updated: "2026-12-17" }],
              projects: [{ project: "C:/work", chats: 1, updated: "2026-12-17" }] };
            break;
          }
          const tokens = own.tokens || { calls: 214, cached: 12300000, fresh: 340000, written: 55000, compactions: 0 };
          const usd = (row) => (tokens.cached * (row.cache === false ? row.prompt : row.cache_read ?? row.prompt) + tokens.fresh * row.prompt + tokens.written * row.completion) / 1e6;
          result = { chats: 1, answers: 12, agents: 2, compactions: 1, exact: true, paid: null, tokens, ...own.more,
            offers: Object.fromEntries((args.offers || []).map((row) => [row.key, row.context && row.context < 100000 ? { small: true }
              : { usd: usd(row), ...tokens, compactions: row.context && row.context < 300000 ? 3 : 0 }])) };
          break;
        }
        case "model_names":
          result = { ok: true, models: Object.values(window.__fixturePrices || {}).map((row) => ({ id: row.id, name: row.name })) };
          break;
        case "model_price":
          result = (window.__fixturePrices || {})[args.model] || { ok: false, error: "unknown" };
          break;
        case "openrouter_privacy": // what those companies keep; without the test's own word nobody knows
          result = { ok: !!window.__fixtureRules, offers: window.__fixtureRules || {} };
          break;
        case "openrouter_endpoints":
          // Who serves a model on OpenRouter (Settings -> Model); a test may set its own answer.
          result = window.__fixtureOpenRouter ? { ok: true, endpoints: window.__fixtureOpenRouter } : {
            ok: true, endpoints: [
              { tag: "google-vertex", name: "Google Vertex", quantization: "", context: 131072, prompt: 0, completion: 0, uptime: 99.6, throughput: 102, latency: 7.5, tools: true },
              { tag: "meta", name: "Meta", quantization: "fp8", context: 128000, prompt: 0, completion: 0, uptime: 97.2, throughput: 186, latency: 2.3, tools: true },
            ] };
          break;
        case "locks_view": case "locks_switch": case "locks_add": case "locks_remove": case "locks_rule": case "locks_accept":
        case "locks_leave": case "locks_others": case "locks_home": case "locks_server": {
          // Settings -> Locks: a list in memory, answered in the shape lock_desk.py answers.
          const box = window.__fixture.locks = window.__fixture.locks || { rules: [], waiting: [], suggestions: ["deploy/id_rsa", "server.key"],
            others: true, home_lock: { on: false, hosts: [] }, files: [], servers: [{ host: "localhost:11434", model: "qwen3:30b", word: "", own: true }] };
          const settings = window.__fixture.settings;
          if (method === "locks_switch") settings.locks_enabled = !!args.on;
          const line = (path) => "/" + path + (/\.\w+$|^\./.test(path) ? "" : "/");
          if (method === "locks_add") {
            if (/^[!#]/.test(args.rule || "")) throw new Error("lockRuleInvalid");
            for (const rule of [...(args.paths || []).map(line), ...(args.rule ? [args.rule] : [])])
              box.rules.push({ id: "r" + (box.next = (box.next || 0) + 1), rule, source: "user", who: "ask", programs: true, hide: false, met: 1 });
            box.files.push(...(args.paths || []));
            box.suggestions = box.suggestions.filter((name) => !(args.paths || []).includes(name));
          }
          if (method === "locks_remove") {
            box.rules = box.rules.filter((row) => args.path ? row.rule !== line(args.path) : row.id !== args.lock);
            box.files = box.files.filter((name) => name !== args.path);
          }
          if (method === "locks_rule") Object.assign(box.rules.find((row) => row.id === args.lock && row.rule === args.rule), { who: args.who, programs: args.programs, hide: args.hide });
          if (method === "locks_accept") box.waiting = box.waiting.filter((row) => row.file !== args.file);
          if (method === "locks_leave") box.suggestions = [];
          if (method === "locks_others") box.others = args.on;
          if (method === "locks_server") Object.assign(box.servers.find((row) => row.host === args.host), { word: args.word, own: args.word !== "cloud" });
          if (method === "locks_home") box.home_lock = { on: args.on, hosts: [...box.home_lock.hosts, ...(args.add ? [args.add] : [])].filter((name) => name !== args.remove) };
          result = structuredClone({ enabled: !!settings.locks_enabled, project: session.project, name: session.project.split("/").pop(), count: box.files.length, home: box.home_lock.on, ...box });
          break;
        }
        case "secrets_view": case "secrets_save": case "secrets_remove": case "secrets_choose": case "secrets_mode": case "secrets_forget":
        case "secrets_excuse": case "secrets_unexcuse": case "secrets_include": case "secrets_take": case "secrets_move": case "secrets_cover": {
          // Settings -> Locks -> Secrets: a list in memory, answered in the shape secret_desk.py answers.
          const box = window.__fixture.secrets = window.__fixture.secrets || { rows: [], mode: "all", words: 0 };
          const row = box.rows.find((entry) => entry.id === args.secret);
          const add = (name, kind, extra = {}) => box.rows.push({ id: "s" + (box.rows.length + 1), name, kind, source: "kept", from: "", everywhere: false, missing: false,
            start: "", way: kind === "login" ? "value" : "whole", not_here: [], places: [], ...extra });
          if (method === "secrets_save") {
            if (!args.name.trim()) throw new Error("secretNameEmpty");
            if (row) Object.assign(row, { name: args.name, kind: args.kind, source: args.source, from: args.source === "kept" ? "" : args.value });
            else add(args.name, args.kind, { source: args.source, from: args.source === "kept" ? "" : args.value, start: args.value.length > 7 ? args.value.slice(0, 2) : "" });
          }
          if (method === "secrets_remove") box.rows = box.rows.filter((entry) => entry !== row);
          if (method === "secrets_choose") Object.assign(row, { everywhere: args.everywhere, way: args.everywhere ? "random" : "whole" });
          if (method === "secrets_mode") box.mode = args.mode;
          if (method === "secrets_cover") box.covered = args.on;
          if (method === "secrets_forget") row.places = row.places.filter((place) => place !== args.place);
          if (method === "secrets_excuse") row.not_here.push(args.path || args.line.replace("\0", "…"));
          if (method === "secrets_unexcuse") row.not_here.splice(args.index, 1);
          if (method === "secrets_take") for (const pick of args.picks) add(pick.name, pick.kind);
          if (method === "secrets_move") { add(args.name + " 1", "other"); box.words = 0; }
          result = { project: window.__fixture.noProject ? "" : session.project.split("/").pop(), ...structuredClone(box) };
          break;
        }
        case "secrets_peek": // a click on a secret's sign in the chat (secret_cover.py)
          result = { "[[SECRET:пароль_магазина]]": "cupcake_now", "[[SECRET_3f9a12cd]]": "ghp_a1B2c3D4e5F6" }[args.mark] || "";
          break;
        case "secrets_files":
          result = [".env", "deploy/config.yml"];
          break;
        case "layout":
          result = { ...JSON.parse(sessionStorage.getItem("fixtureLayout") || "{}"), [args.key]: args.value };
          sessionStorage.setItem("fixtureLayout", JSON.stringify(result));
          break;
        case "project_file":
          if (args.folder) result = window.__fixture.projectFolder || { path: "F:\\work\\atlas\\src", full: "F:/work/atlas/src", inside: "src" };
          else result = window.__fixture.projectFile === undefined ? { path: "F:/work/atlas/tools/check.py", inside: "tools/check.py" } : window.__fixture.projectFile;
          break;
        case "hook_try":
          result = { kind: "goes", text: "", tool: args.tool || "write_file", seconds: 0.4, ...window.__fixture.hookTry };
          break;
        case "secrets_advice":
          result = args.value.length < 3 ? "short" : /^\d+$/.test(args.value) ? "value" : "";
          break;
        case "secrets_reveal":
          result = "cupcake_now";
          break;
        case "secrets_find":
          result = [{ file: ".env", name: "SMTP_PASSWORD", kind: "password" }, { file: "deploy/config.yml", name: "api_key", kind: "token" }];
          break;
        case "secrets_look": {
          const spot = (t, hidden, why, more = {}) => ({ t, secret: "s1", name: "пароль магазина", hidden, doubt: false, why, mark: "a \0 b", ...more });
          const login = { t: "логин магазина", secret: "s2", name: "логин магазина", hidden: true, doubt: false, why: "named", mark: "m" };
          result = { path: args.path, hidden: 5, left: 2, lines: [
            { n: 1, pieces: [{ t: 'login(lg="' }, login, { t: '", pwd="' }, spot("пароль магазина", true, "named"), { t: '")' }] },
            { n: 2, pieces: [{ t: "# old password was " }, spot("пароль магазина", true, "whole", { doubt: true })] },
            { n: 3, pieces: [{ t: 'note = "i_want_' }, spot("cupcake_now", false, "part"), { t: '_pleas"' }] },
            { n: 4, pieces: [] },
            { n: 40, pieces: [{ t: "def " }, spot("cupcake_now", false, "name"), { t: "():" + " # ".padEnd(160, "x") }] }] };
          break;
        }
        case "locks_check":
          result = { path: "config/keys.yml", there: true, lock: /env|keys/i.test(args.path) ? { rule: "config/", source: ".aiignore", who: "ask", programs: true } : null };
          break;
        case "locks_journal": {
          const rows = (window.__fixture.lockJournal || []).filter((row) => !args.before || row.n < args.before).filter((row) => JSON.stringify(row).includes(args.text || ""));
          result = { rows: rows.slice(0, args.limit), more: rows.length > args.limit, failed: "", sent: { bytes: 0, refused: rows.length } };
          break;
        }
        case "locks_export":
          result = "C:/Users/me/atlas.csv";
          break;
        case "proxy_save": {
          // Settings -> Proxies: kept like the app keeps it, with an address on 127.0.0.1 and no login shown.
          const rows = window.__fixture.settings.proxies = window.__fixture.settings.proxies || [];
          const entry = { ...args.proxy };
          const pasted = (args.paste || "").match(/^(\w+):\/\/(?:([^:@]+):([^@]+)@)?([^:]+):(\d+)$/);
          if (pasted) Object.assign(entry, { kind: pasted[1].replace("socks5h", "socks5"), host: pasted[4], port: Number(pasted[5]) });
          if (!/^[a-z0-9][a-z0-9_-]{0,31}$/.test(entry.name || "")) throw new Error("proxyBadName");
          if (!Number(entry.port)) throw new Error("proxyBadPort");
          const old = rows.find((row) => row.id === entry.id);
          const kept = { ...old, ...entry, id: entry.id || "p" + (rows.length + 1), port: Number(entry.port),
            url: old?.url || `http://127.0.0.1:${47920 + rows.length}`,
            has_login: !!(old?.has_login || args.username || args.password || pasted?.[2]) && !args.clear_login,
            username: pasted?.[2] || args.username || old?.username || "" };
          if (old) rows[rows.indexOf(old)] = kept; else rows.push(kept);
          for (const row of rows) if (row !== kept) row.defaults = (row.defaults || []).filter((use) => !kept.defaults.includes(use));
          result = { id: kept.id, proxies: rows };
          break;
        }
        case "paths_exist":
          // Which named files the project has: all of them, but those a test lists as missing.
          result = Object.fromEntries((args.paths || []).map((path) => [path, !(window.__fixtureMissingFiles || []).includes(path)]));
          break;
        case "proxy_remove":
          window.__fixture.settings.proxies = (window.__fixture.settings.proxies || []).filter((row) => row.id !== args.id);
          result = { proxies: window.__fixture.settings.proxies };
          break;
        case "proxy_switch": {
          const entry = (window.__fixture.settings.proxies || []).find((row) => row.id === args.id);
          if (entry) entry.enabled = !!args.on; // its address stays (the port says it is off)
          result = { proxies: window.__fixture.settings.proxies || [] };
          break;
        }
        case "proxy_check":
          result = { ok: true, ip: "203.0.113.7", country: "US" };
          break;
        case "voice_transcribe":
          result = { text: window.__fixture.voiceText || "распознанный текст" };
          break;
        default:
          result = true;
      }
      // A test's own answer: { result } instead of the one above, { error }, { delay } in milliseconds.
      // Or a promise of one: from the app's own code, which a test has exposed to the page.
      const tell = (own) => setTimeout(() => {
        const answer = JSON.stringify({ id, result: own.error ? null : "result" in own ? own.result : result, error: own.error || null, ...(own.wrong && { wrong: own.wrong }) });
        for (const callback of callbacks.response) callback(answer);
      }, own.delay || 0);
      const own = window.__fixtureReply?.(method, args) || {};
      if (own.then) own.then((later) => tell(later || {}));
      else tell(own);
    },
  };
  window.__fixture.catalog = () => ({
    modes: ["agent", "chat", "debug", "orchestrator"],
    mcp: [
      { name: "browser", transport: "stdio" },
      { name: "filesystem", transport: "stdio" },
    ],
    skills: [
      { name: "python-review", description: "Review Python changes." },
      { name: "project-map", description: "Explore a project." },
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
