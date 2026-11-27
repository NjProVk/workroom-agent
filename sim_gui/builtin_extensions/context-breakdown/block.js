/* What the chat's context is made of, as the chat's engine counted it (after each turn, or
   exactly on request with the model server's tokenizer). A built-in extension: it sees only
   the chat's context, its status and statistics, and may ask the app for three things —
   count again, count exactly, compact now. */
(() => {
  "use strict";
  const TEXTS = {
    ru: {
      used: "занято", refresh: "Пересчитать", noData: "Появится, когда запустится движок этой сессии: отправь сообщение.",
      messages: "Сообщения", system_tools: "Встроенные инструменты", mcp_tools: "MCP-инструменты",
      system_prompt: "Системный промпт", skills: "Навыки", memory_files: "Файлы памяти", buffer: "Запас до автосжатия",
      free: "Свободно", deferred_mcp: "MCP-инструменты (отложенные)", deferred_system: "Встроенные инструменты (отложенные)",
      toolResults: "из них результаты инструментов", memory_instructions: "Инструкции проекта (AGENTS.md)",
      memory_notes: "Заметки проекта", memory_notebook: "Записная книжка",
      estimate: "Оценка движка, поправленная по ответам сервера. «Посчитать точно» — токенизатором сервера модели.",
      exact: "Точно: посчитано токенизатором сервера модели (без разметки шаблона чата).",
      noTokenizer: "У сервера модели нет /tokenize — показана оценка движка.",
      untilCompact: "До автосжатия: {tokens}", slot: "Слот llama.cpp: {slot} из {total}",
      countExact: "Посчитать точно", compact: "Сжать сейчас", failed: "Не вышло",
    },
    en: {
      used: "used", refresh: "Count again", noData: "Shown once this chat's engine runs: send a message.",
      messages: "Messages", system_tools: "Built-in tools", mcp_tools: "MCP tools", system_prompt: "System prompt",
      skills: "Skills", memory_files: "Memory files", buffer: "Reserve before compaction", free: "Free",
      deferred_mcp: "MCP tools (deferred)", deferred_system: "Built-in tools (deferred)",
      toolResults: "of which tool results", memory_instructions: "Project instructions (AGENTS.md)",
      memory_notes: "Project notes", memory_notebook: "Notebook",
      estimate: "The engine's estimate, corrected by the server's answers. \"Count exactly\" uses the model server's tokenizer.",
      exact: "Exact: counted by the model server's tokenizer (without the chat template's markup).",
      noTokenizer: "The model server has no /tokenize, so this is the engine's estimate.",
      untilCompact: "Until compaction: {tokens}", slot: "llama.cpp slot: {slot} of {total}",
      countExact: "Count exactly", compact: "Compact now", failed: "Failed",
    },
  };
  const PARTS = ["messages", "system_tools", "mcp_tools", "system_prompt", "skills", "memory_files"];
  const RUNNING = ["running", "starting", "waiting"];
  const SVG = {
    refresh: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 12a8 8 0 1 0 2.3-5.6M4 4v4h4"/></svg>',
    open: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 9l6 6 6-6"/></svg>',
    closed: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 6l6 6-6 6"/></svg>',
  };
  const open = new Set();
  let latest = null, error = "";

  const text = (key) => (TEXTS[Workroom.language] || TEXTS.en)[key] ?? TEXTS.en[key] ?? key;
  const number = (value, digits = 0) => {
    try {
      return new Intl.NumberFormat(Workroom.language, { maximumFractionDigits: digits }).format(value);
    } catch {
      return String(value);
    }
  };
  const short = (value) => {
    const amount = Number(value) || 0;
    if (amount >= 1e6) return number(Math.round(amount / 1e5) / 10, 1) + "M";
    if (amount >= 1000) return number(Math.round(amount / 100) / 10, 1) + "K";
    return number(amount);
  };
  function node(tag, className, content) {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (content !== undefined) element.textContent = content;
    return element;
  }
  function button(className, label, action, icon) {
    const element = node("button", className);
    element.type = "button";
    if (icon) {
      element.innerHTML = SVG[icon];
      element.title = label;
      element.setAttribute("aria-label", label);
    } else element.textContent = label;
    element.dataset.action = action;
    element.addEventListener("click", () => run(action, element));
    return element;
  }
  function run(action, element) {
    element.disabled = true;
    error = "";
    Workroom.action(action)
      .catch((reason) => {
        error = `${text("failed")}: ${reason?.message || reason}`;
        render();
      })
      .finally(() => setTimeout(() => { element.disabled = false; }, 1500));
  }

  const root = node("div", "ctx");
  document.body.append(root);

  function render() {
    const data = latest?.context;
    const head = node("div", "ctx-total");
    root.replaceChildren(head);
    const refresh = button("ctx-icon", text("refresh"), "context_refresh", "refresh");
    if (!data || data.error || !data.parts) {
      head.append(node("p", "ctx-empty", data?.error || text("noData")), refresh);
      if (error) root.append(node("p", "ctx-error", error));
      return;
    }
    const limit = data.limit || 0;
    const share = (tokens) => (limit ? number(Math.round((1000 * tokens) / limit) / 10, 1) + "%" : "");
    const percent = limit ? Math.round((100 * data.used) / limit) : 0;
    const totals = node("span", "ctx-amount", `${short(data.used)} / ${short(limit)}`);
    head.append(node("span", "ctx-percent", `${percent}% ${text("used")}`), totals, refresh);

    const parts = data.parts.filter((part) => PARTS.includes(part.key));
    const bar = node("div", "ctx-bar");
    for (const [key, tokens] of [...parts.map((part) => [part.key, part.tokens]), ["buffer", data.buffer || 0]]) {
      if (!(tokens > 0 && limit)) continue;
      const segment = node("span", `ctx-seg ctx-${key}`);
      segment.style.width = Math.max(0.4, (100 * tokens) / limit) + "%";
      segment.title = `${text(key)}: ${short(tokens)}`;
      bar.append(segment);
    }
    root.append(bar);

    const row = (key, tokens, extra = "", muted = false) => {
      const line = node("div", "ctx-row" + (muted ? " muted" : ""));
      const label = node("span", "", text(key));
      if (extra) label.append(" ", node("small", "", extra));
      line.append(node("span", `ctx-swatch ctx-${key}`), label, node("b", "", short(tokens)), node("em", "", muted ? "—" : share(tokens)));
      root.append(line);
    };
    for (const part of parts)
      row(part.key, part.tokens, part.key === "messages" && data.tool_results ? `· ${text("toolResults")} ${short(data.tool_results)}` : "");
    if (data.buffer) row("buffer", data.buffer);
    if (data.free !== null && data.free !== undefined) row("free", data.free);
    if (data.deferred?.mcp_tools) row("deferred_mcp", data.deferred.mcp_tools, "", true);
    if (data.deferred?.system_tools) row("deferred_system", data.deferred.system_tools, "", true);

    const list = (key, rows) => {
      if (!rows?.length) return;
      const toggle = node("button", "ctx-toggle");
      toggle.type = "button";
      toggle.dataset.part = key;
      toggle.innerHTML = SVG[open.has(key) ? "open" : "closed"];
      toggle.append(node("span", "", text(key)), node("em", "", String(rows.length)));
      toggle.addEventListener("click", () => {
        if (!open.delete(key)) open.add(key);
        render();
      });
      root.append(toggle);
      if (!open.has(key)) return;
      const items = node("div", "ctx-list");
      for (const item of rows) {
        const line = node("div");
        line.append(node("span", "", item.label || item.name), node("b", "", short(item.tokens)));
        items.append(line);
      }
      root.append(items);
    };
    list("system_tools", data.tools?.system_tools);
    list("mcp_tools", data.tools?.mcp_tools);
    list("memory_files", (data.memory || []).map((item) => ({ label: text("memory_" + item.key), tokens: item.tokens })));

    const foot = node("div", "ctx-foot");
    foot.append(node("small", "", text(data.method === "exact" ? "exact" : data.exact_requested ? "noTokenizer" : "estimate")));
    if (data.until_compact !== null && data.until_compact !== undefined)
      foot.append(node("small", "", text("untilCompact").replace("{tokens}", short(data.until_compact))));
    // Settings -> Provider: the llama.cpp KV-cache slot this chat keeps.
    const stats = latest.stats || {};
    if (stats.llama_slots > 1 && stats.llama_slot !== null && stats.llama_slot !== undefined)
      foot.append(node("small", "", text("slot").replace("{slot}", stats.llama_slot + 1).replace("{total}", stats.llama_slots)));
    const buttons = node("div", "ctx-buttons");
    const compact = button("ctx-button", text("compact"), "compact");
    compact.disabled = RUNNING.includes(latest.session?.status);
    buttons.append(button("ctx-button", text("countExact"), "context_exact"), compact);
    foot.append(buttons);
    if (error) foot.append(node("p", "ctx-error", error));
    root.append(foot);
  }

  Workroom.onData((data) => {
    latest = data;
    render();
  });
})();
