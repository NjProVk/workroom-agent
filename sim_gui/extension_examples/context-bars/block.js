// Context bars: one line per part of the context, its bar as wide as its share of the window.
// Data: "context" (see EXTENSIONS.md). Text goes in with textContent, never as HTML.
const LABELS = {
  messages: { ru: "Сообщения", en: "Messages" },
  system_tools: { ru: "Встроенные инструменты", en: "Built-in tools" },
  mcp_tools: { ru: "MCP-инструменты", en: "MCP tools" },
  system_prompt: { ru: "Системный промпт", en: "System prompt" },
  skills: { ru: "Навыки", en: "Skills" },
  memory_files: { ru: "Файлы памяти", en: "Memory files" },
  buffer: { ru: "Запас до автосжатия", en: "Autocompact buffer" },
  free: { ru: "Свободно", en: "Free space" },
};
const COLORS = {
  messages: "--ctx-messages", system_tools: "--ctx-system-tools", mcp_tools: "--ctx-mcp-tools",
  system_prompt: "--ctx-system-prompt", skills: "--ctx-skills", memory_files: "--ctx-memory-files",
  buffer: "--ctx-buffer", free: "--line",
};

const root = document.createElement("div");
root.className = "bars";
document.body.append(root);

function line(key, tokens, limit) {
  const row = document.createElement("div");
  row.className = "row";
  const name = document.createElement("span");
  name.textContent = Workroom.text(LABELS[key] || { en: key });
  const track = document.createElement("span");
  track.className = "track";
  const fill = document.createElement("span");
  fill.className = "fill";
  fill.style.width = limit ? Math.max(tokens ? 1 : 0, (100 * tokens) / limit) + "%" : "0";
  fill.style.background = `var(${COLORS[key] || "--accent"})`;
  track.append(fill);
  const value = document.createElement("b");
  value.textContent = Workroom.shortNumber(tokens);
  row.append(name, track, value);
  return row;
}

Workroom.onData((data) => {
  const context = data.context;
  root.replaceChildren();
  if (!context || !context.parts) {
    root.textContent = Workroom.text({ ru: "Пока нет данных: отправь сообщение.", en: "No data yet: send a message." });
    return;
  }
  const limit = context.limit || context.used || 1;
  const head = document.createElement("div");
  head.className = "head";
  head.textContent = `${Math.round((100 * context.used) / limit)}% · ${Workroom.shortNumber(context.used)} / ${Workroom.shortNumber(limit)}`;
  root.append(head);
  for (const part of context.parts) root.append(line(part.key, part.tokens, limit));
  if (context.buffer) root.append(line("buffer", context.buffer, limit));
  if (context.free !== null && context.free !== undefined) root.append(line("free", context.free, limit));
});
