// Tool usage: calls per tool in this chat, the most used first; failed calls in red.
// Data: "tools" (see EXTENSIONS.md).
const list = document.createElement("div");
list.className = "tools";
document.body.append(list);

Workroom.onData((data) => {
  const counts = new Map();
  for (const call of data.tools || []) {
    const row = counts.get(call.name) || { total: 0, failed: 0 };
    row.total += 1;
    if (call.state === "error") row.failed += 1;
    counts.set(call.name, row);
  }
  list.replaceChildren();
  if (!counts.size) {
    list.textContent = Workroom.text({ ru: "Инструменты ещё не вызывались.", en: "No tool has been called yet." });
    return;
  }
  const most = Math.max(...[...counts.values()].map((row) => row.total));
  for (const [name, row] of [...counts].sort((a, b) => b[1].total - a[1].total)) {
    const line = document.createElement("div");
    line.className = "line";
    const label = document.createElement("code");
    label.textContent = name;
    const bar = document.createElement("span");
    bar.className = "bar";
    bar.style.width = (100 * row.total) / most + "%";
    const value = document.createElement("b");
    value.textContent = row.failed ? `${row.total} (${row.failed}✕)` : String(row.total);
    if (row.failed) value.className = "failed";
    line.append(label, bar, value);
    list.append(line);
  }
});
