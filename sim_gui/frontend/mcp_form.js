/* Settings -> MCP: the form of one server. What is typed lives here rather than in the fields, so a page drawn
   anew (a server that has just answered) keeps it. Variables and headers are lines of a name and a value; the
   value of a saved one never comes to the page, only that there is one. */
window.McpForm = (function mcpForm() {
  "use strict";
  const KEPT = "********"; // stands for a saved value, here and in the bridge (MCP_MASK)
  const NAME = /^[A-Za-z0-9_.-]{1,100}$/;
  const LONGEST_START = 3600; // seconds, as services/mcp.py has it
  const HTTP = /^https?:\/\/[^\s/@]+(?:[/?#]\S*)?$/i;

  class Wrong extends Error {
    constructor(field, key) {
      super(key);
      Object.assign(this, { field, key });
    }
  }
  /* {"A": "1"}, or lines as documentation gives them: A=1, export A="1", Authorization: Bearer x. */
  function parse(text) {
    const source = String(text || "").trim();
    if (!source) return [];
    if (source.startsWith("{")) {
      const data = JSON.parse(source);
      return Object.entries(data).map(([name, value]) => {
        if (value === null || typeof value === "object") throw new Error("not a text");
        return { name, value: String(value) };
      });
    }
    return source.split(/\r?\n/).map((line) => line.trim()).filter((line) => line && !line.startsWith("#")).map((line) => {
      const found = /^(?:export\s+)?([^\s=:]+)\s*[=:]\s*(.*)$/.exec(line);
      if (!found) throw new Error("not a line of a name and a value");
      return { name: found[1], value: found[2].replace(/^(["'])(.*)\1$/, "$2") };
    });
  }

  return { KEPT, Wrong, parse, create({ t, escape, icon }) {
    const $ = (selector) => document.querySelector(selector);
    let begun = ""; // the form as it was opened: another one is work not to be lost
    const typedIn = () => JSON.stringify([draft.name, draft.transport, draft.command, draft.args, draft.url, draft.wait.trim(), Object.values(draft.raw).map((raw) => raw?.replace(/^\s*\{\s*\}\s*$/, "").trim() || ""),
      ...["env", "headers"].map((kind) => draft[kind].filter((row) => row.name || row.value).map((row) => [row.name, row.value]))]);
    const blank = () => ({ open: false, editing: "", name: "", transport: "stdio", command: "", args: "", url: "",
      wait: "", call: undefined, env: [], headers: [], raw: { env: null, headers: null } });
    let draft = blank();
    const start = (next) => {
      draft = next;
      begun = typedIn();
    };
    start(draft);
    const unsaved = () => typedIn() !== begun;

    const pairsOf = (kind, rows) => Object.entries(rows || {}).map(([name, value]) => value === KEPT ? { name, value: "", kept: name } : { name, value });
    const asText = (rows) => rows.length ? JSON.stringify(Object.fromEntries(rows.map((row) => [row.name, row.kept === row.name && !row.value ? KEPT : row.value])), null, 2) : "{}";

    // The markup ---------------------------------------------------------------------------------------
    const field = (id, label, inner, help = "") => `<div class="setting-field"><label for="${id}">${escape(t(label))}</label>${inner}${help ? `<small>${escape(t(help))}</small>` : ""}</div>`;
    const input = (id, value, hint) => `<input id="${id}" value="${escape(value)}" placeholder="${escape(hint)}" autocomplete="off" spellcheck="false">`;
    function pairs(kind, label, help, hint) {
      const raw = draft.raw[kind], at = `data-kind="${kind}"`;
      const line = (row, number) => `<div class="mcp-pair"><input id="mcp-${kind}-${number}" data-pair="name" ${at} data-number="${number}" value="${escape(row.name)}" placeholder="${escape(hint)}" aria-label="${escape(`${t("mcpPairName")} ${number + 1}`)}" autocomplete="off" spellcheck="false">` +
        `<input type="${row.shown ? "text" : "password"}" data-pair="value" ${at} data-number="${number}" value="${escape(row.value)}" placeholder="${escape(t(row.kept ? "mcpPairKept" : "mcpPairValue"))}" aria-label="${escape(`${t("mcpPairValue")}: ${row.name || number + 1}`)}" autocomplete="new-password" spellcheck="false">` +
        button("mcp-pair-show", "eye", row.shown ? "mcpPairHide" : "mcpPairShow", number, kind, row.name) + button("mcp-pair-remove", "trash", "mcpPairRemove", number, kind, row.name) + `</div>`;
      return `<div class="setting-field" role="group" aria-labelledby="mcp-${kind}-label"><span class="hook-label" id="mcp-${kind}-label">${escape(t(label))}</span>` +
        (raw === null
          ? `<div class="mcp-pairs" data-last='[data-action="mcp-pair-add"][data-kind="${kind}"]'>${draft[kind].map(line).join("")}</div><div class="mcp-pairs-more"><button class="btn" data-action="mcp-pair-add" ${at}>${icon("plus")}${escape(t("mcpPairAdd"))}</button>`
          : `<textarea id="mcp-${kind}" aria-labelledby="mcp-${kind}-label" spellcheck="false">${escape(raw)}</textarea><div class="mcp-pairs-more">`) +
        `<button class="link-button" data-action="mcp-pairs-raw" ${at}>${escape(t(raw === null ? "mcpPairsRaw" : "mcpPairsRows"))}</button></div><small>${escape(t(help))}</small></div>`;
    }
    const button = (action, ic, label, number, kind, of) => `<button type="button" class="icon-button small" data-action="${action}" data-kind="${kind}" data-number="${number}" title="${escape(t(label))}" aria-label="${escape(`${t(label)}: ${of || number + 1}`)}">${icon(ic)}</button>`;

    function markup() {
      const local = draft.transport === "stdio";
      const option = (value, label) => `<option value="${value}"${draft.transport === value ? " selected" : ""}>${escape(t(label))}</option>`;
      return `<details class="settings-disclosure settings-add primary" id="mcp-config-editor" data-keep="editor" data-then="${escape(`[data-action="mcp-edit"][data-name="${CSS.escape(draft.editing)}"]|#mcp-config-editor > summary`)}"${draft.open ? " open" : ""}><summary>${icon(draft.editing ? "edit" : "plus")}${escape(draft.editing ? t("mcpEditing").replace("{name}", draft.editing) : t("mcpAdd"))}</summary>` +
        field("mcp-name", "mcpName", input("mcp-name", draft.name, "github"), "mcpNameHelp") +
        field("mcp-transport", "mcpTransport", `<select id="mcp-transport">${option("stdio", "mcpTransport_stdio")}${option("streamable_http", "mcpTransport_http")}${option("sse", "mcpTransport_sse")}</select>`) +
        `<div id="mcp-stdio"${local ? "" : " hidden"}>${field("mcp-command", "mcpCommand", input("mcp-command", draft.command, "npx"))}` +
        field("mcp-arguments", "mcpArguments", `<textarea id="mcp-arguments" rows="3" placeholder="${escape("-y\n@modelcontextprotocol/server-github")}" spellcheck="false">${escape(draft.args)}</textarea>`) +
        pairs("env", "mcpEnvironment", "mcpEnvironmentHelp", "GITHUB_TOKEN") + `</div>` +
        `<div id="mcp-http"${local ? " hidden" : ""}>${field("mcp-url", "mcpUrl", input("mcp-url", draft.url, "https://example.com/mcp"))}` +
        pairs("headers", "mcpHeaders", "mcpHeadersHelp", "Authorization") + `</div>` +
        field("mcp-wait", "mcpWait", `<input id="mcp-wait" inputmode="numeric" value="${escape(draft.wait)}" placeholder="15" autocomplete="off">`, "mcpWaitHelp") +
        `<div class="form-actions"><button class="btn primary" data-action="mcp-save">${escape(t("save"))}</button><button class="btn" data-action="mcp-cancel">${escape(t("cancel"))}</button></div></details>`;
    }

    // What is typed ----------------------------------------------------------------------------------------
    function capture() {
      const form = $("#mcp-config-editor");
      if (!form) return;
      draft.open = form.open;
      for (const [key, id] of [["name", "name"], ["transport", "transport"], ["command", "command"], ["args", "arguments"], ["url", "url"], ["wait", "wait"]])
        draft[key] = $("#mcp-" + id).value;
      for (const kind of ["env", "headers"]) {
        if (draft.raw[kind] !== null) draft.raw[kind] = $("#mcp-" + kind).value;
        else for (const typed of form.querySelectorAll(`[data-pair][data-kind="${kind}"]`)) {
          const row = draft[kind][Number(typed.dataset.number)];
          if (row) row[typed.dataset.pair] = typed.value;
        }
      }
      // Closed by its heading with nothing changed in it: the next time it adds a server.
      if (!draft.open && draft.editing && !unsaved()) start(blank());
    }
    function edit(name, config) {
      start({ ...blank(), open: true, editing: name, name, transport: config.transport || "stdio", command: config.command || "",
        args: (config.args || []).join("\n"), url: config.url || "", wait: String(config.start_timeout ?? ""), call: config.call_timeout, env: pairsOf("env", config.env), headers: pairsOf("headers", config.headers) });
    }
    /* A line pasted into a name, or typed there whole, becomes the lines it stands for. */
    function take(kind, number, text) {
      let rows;
      try {
        rows = parse(text);
      } catch (_) {
        return false;
      }
      if (!rows.length) return false;
      draft[kind].splice(number, 1, ...rows);
      return true;
    }
    function pasted(event) {
      const target = event.target;
      if (target?.dataset?.pair !== "name") return false;
      const text = event.clipboardData?.getData("text") || "";
      if (!/[=:{]/.test(text)) return false;
      capture();
      if (!take(target.dataset.kind, Number(target.dataset.number), text)) return false;
      event.preventDefault();
      return true;
    }
    function change(action, { kind, number }) {
      const rows = draft[kind] = draft[kind].flatMap(split), at = Number(number);
      if (action === "mcp-pair-add") return `#mcp-${kind}-${rows.push({ name: "", value: "" }) - 1}`;
      if (action === "mcp-pair-remove") rows.splice(at, 1);
      else if (action === "mcp-pair-show") rows[at].shown = !rows[at].shown;
      else if (draft.raw[kind] === null) draft.raw[kind] = asText(rows.filter((row) => row.name));
      else {
        draft[kind] = read(kind);
        draft.raw[kind] = null;
      }
      return draft.raw[kind] === null ? "" : `#mcp-${kind}`;
    }
    /* The lines of one kind, whichever way they were typed. */
    function read(kind) {
      const saved = new Map(draft[kind].filter((row) => row.kept).map((row) => [row.kept, row]));
      if (draft.raw[kind] !== null) {
        try {
          return parse(draft.raw[kind]).map((row) => row.value === KEPT && saved.has(row.name) ? { ...saved.get(row.name), value: "" } : row);
        } catch (_) {
          throw new Wrong(kind, "wrongMcpPairs");
        }
      }
      return draft[kind].flatMap((row, at) => split(row).map((one) => ({ ...one, name: one.name.trim(), at }))).filter((row) => row.name || row.value);
    }
    /* GITHUB_TOKEN=abc typed whole into the name. */
    function split(row) {
      if (row.value || row.kept || !/^[^\s=:{]+\s*[=:]/.test(row.name.trim())) return [row];
      return parse(row.name);
    }
    function values(kind) {
      const rows = read(kind), result = {}, names = new Set();
      rows.forEach((row) => {
        const place = draft.raw[kind] === null ? `${kind}-${row.at}` : kind;
        if (!row.name) throw new Wrong(place, "wrongMcpPairName");
        if (/[\s={]/.test(row.name)) throw new Wrong(place, "wrongMcpPairs");
        // HTTP reads the names of headers in any case.
        const same = kind === "headers" ? row.name.toLowerCase() : row.name;
        if (names.has(same)) throw new Wrong(place, "wrongMcpPairTwice");
        names.add(same);
        // A saved value belongs to its name: under another one it has to be typed again.
        if (row.kept && !row.value && row.kept !== row.name) throw new Wrong(place, "wrongMcpPairRenamed");
        result[row.name] = row.kept && !row.value ? KEPT : row.value;
      });
      return result;
    }
    /* How long its start is waited for, where the user said, and what the form has no field for. */
    function times() {
      const wait = draft.wait.trim();
      if (wait && (!/^\d+$/.test(wait) || Number(wait) > LONGEST_START)) throw new Wrong("wait", "wrongMcpWait");
      return { ...(wait ? { start_timeout: Number(wait) } : {}), ...(draft.call === undefined ? {} : { call_timeout: draft.call }) };
    }
    /* The server as the bridge takes it; throws Wrong with the field that is not right. */
    function config(taken) {
      const name = draft.name.trim();
      if (!NAME.test(name)) throw new Wrong("name", "wrongMcpName");
      if (name !== draft.editing && taken.includes(name)) throw new Wrong("name", "wrongMcpTaken");
      if (draft.transport === "stdio") {
        if (!draft.command.trim()) throw new Wrong("command", "wrongMcpCommand");
        return { name, config: { transport: "stdio", command: draft.command.trim(), args: draft.args.split(/\r?\n/).filter((line) => line !== ""), env: values("env"), ...times() } };
      }
      if (!HTTP.test(draft.url.trim())) throw new Wrong("url", "wrongAddress");
      return { name, config: { transport: draft.transport, url: draft.url.trim(), headers: values("headers"), ...times() } };
    }
    return { markup, capture, edit, change, pasted, config, reset: () => start(blank()), editing: () => draft.editing, unsaved,
      fold: () => { draft.open = !draft.open; return draft.open; } };
  } };
})();
