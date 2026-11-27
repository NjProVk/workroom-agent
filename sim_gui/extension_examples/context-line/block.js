// Context line: the same block in two places. Under the composer it is one line; a click there
// opens its own tab (Workroom.openTab), where it shows the whole breakdown as a table.
// Data: "context" and "stats" (see EXTENSIONS.md).
const LABELS = {
  messages: { ru: "Сообщения", en: "Messages" },
  system_tools: { ru: "Встроенные инструменты", en: "Built-in tools" },
  mcp_tools: { ru: "MCP-инструменты", en: "MCP tools" },
  system_prompt: { ru: "Системный промпт", en: "System prompt" },
  skills: { ru: "Навыки", en: "Skills" },
  memory_files: { ru: "Файлы памяти", en: "Memory files" },
};
const root = document.createElement("div");
document.body.append(root);

if (Workroom.place === "composer") {
  root.className = "line";
  root.title = Workroom.text({ ru: "Открыть разбивку контекста", en: "Open the context breakdown" });
  root.addEventListener("click", () => Workroom.openTab());
}

function cell(tag, text, className = "") {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
}

Workroom.onData((data) => {
  const context = data.context, stats = data.stats || {};
  const speed = stats.tps ? `${Math.round(stats.tps)} ${Workroom.text({ ru: "т/с", en: "t/s" })}` : "";
  root.replaceChildren();
  if (!context || !context.parts) {
    root.textContent = Workroom.text({ ru: "контекст: нет данных", en: "context: no data" });
    return;
  }
  const limit = context.limit || context.used || 1;
  const percent = `${Math.round((100 * context.used) / limit)}%`;
  if (Workroom.place === "composer") {
    root.textContent = [percent, `${Workroom.shortNumber(context.used)} / ${Workroom.shortNumber(limit)}`, speed]
      .filter(Boolean).join(" · ");
    return;
  }
  root.className = "page";
  root.append(cell("h2", Workroom.text({ ru: "Контекст", en: "Context" }) + ` · ${percent}`),
    cell("p", `${Workroom.shortNumber(context.used)} / ${Workroom.shortNumber(limit)}` + (speed ? ` · ${speed}` : ""), "muted"));
  const table = document.createElement("table");
  for (const part of context.parts) {
    const row = document.createElement("tr");
    row.append(cell("td", Workroom.text(LABELS[part.key] || { en: part.key })),
      cell("td", Workroom.shortNumber(part.tokens), "number"),
      cell("td", `${((100 * part.tokens) / limit).toFixed(1)}%`, "number muted"));
    table.append(row);
  }
  root.append(table);
  const largest = [...(context.tools?.system_tools || []), ...(context.tools?.mcp_tools || [])]
    .sort((a, b) => b.tokens - a.tokens).slice(0, 10);
  if (largest.length) {
    root.append(cell("h3", Workroom.text({ ru: "Самые большие схемы инструментов", en: "Largest tool schemas" })));
    const list = document.createElement("table");
    for (const tool of largest) {
      const row = document.createElement("tr");
      row.append(cell("td", tool.name, "code"), cell("td", Workroom.shortNumber(tool.tokens), "number"));
      list.append(row);
    }
    root.append(list);
  }
});
