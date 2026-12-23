/* What the chat's context is made of, as the chat's engine counted it (after each turn, or
   exactly on request with the model server's tokenizer). A built-in extension: it sees only
   the chat's context, its status and statistics, and may ask the app for three things —
   count again, count exactly, compact now. */
(() => {
  "use strict";
  const PARTS = ["messages", "system_tools", "mcp_tools", "system_prompt", "skills", "memory_files"];
  const RUNNING = ["running", "starting", "waiting"];
  const SVG = {
    refresh: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 12a8 8 0 1 0 2.3-5.6M4 4v4h4"/></svg>',
    open: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 9l6 6 6-6"/></svg>',
    closed: '<svg class="along" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 6l6 6-6 6"/></svg>',
  };
  const open = new Set();
  let latest = null, error = "";

  // The texts are in locales/<language>.json; the app hands the block the reader's language.
  const text = (key) => Workroom.t(key);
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

  // What the block shows, as a key: the same data draws nothing anew (the panel sends the block
  // every few hundred milliseconds while a turn runs, for figures it does not show).
  let shownKey = "";
  const stateKey = () => JSON.stringify([latest?.context, latest?.session?.id, latest?.session?.status,
    latest?.stats?.llama_slots, latest?.stats?.llama_slot, error, [...open]]);

  function render() {
    shownKey = stateKey();
    const data = latest?.context;
    const head = node("div", "ctx-total");
    root.replaceChildren(head);
    const refresh = button("ctx-icon", text("refresh"), "context_refresh", "refresh");
    if (!data || !data.parts) {  // nothing counted yet (a failure with a count kept is said at the foot)
      head.append(node("p", "ctx-empty", data?.error || text("noData")), refresh);
      if (error) root.append(node("p", "ctx-error", error));
      return;
    }
    const limit = data.limit || 0;
    const share = (tokens) => (limit ? number(Math.round((1000 * tokens) / limit) / 10, 1) + "%" : "");
    const percent = limit ? Math.round((100 * data.used) / limit) : 0;
    const totals = node("span", "ctx-amount", Workroom.ltr(`${short(data.used)} / ${short(limit)}`));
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
    // The last turn's tool calls and results: still in the chat to read, no longer in the context.
    if (data.dropped) {
      row("dropped", data.dropped, "", true);
      root.lastChild.title = text("droppedHelp");
      root.append(node("p", "ctx-note", text("droppedHelp")));
    }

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
    foot.append(node("small", "", text(data.method === "exact" ? "exact" : data.exact_requested ? "noTokenizer"
      : data.method === "server" ? "server" : "estimate")));
    if (data.server_used && data.server_used !== data.used)
      foot.append(node("small", "", text("lastRequest").replace("{tokens}", short(data.server_used))));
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
    // A count that failed while the last one is kept on show: said here, under it.
    if (data.error) foot.append(node("p", "ctx-error", data.error));
    root.append(foot);
  }

  Workroom.onData((data) => {
    // A count that failed (or is not there) in the same chat keeps the last one in place: the block
    // does not fold to one line and open again, which blinked while the agent worked.
    const before = latest?.context;
    const now = data?.context;
    if (before?.parts && !now?.parts && latest?.session?.id && latest.session.id === data?.session?.id)
      data = { ...data, context: { ...before, error: now?.error || "" } };
    latest = data;
    if (stateKey() !== shownKey) render();
  });
})();
