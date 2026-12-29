/* The user's rules about calls. Settings -> Permissions: what to do, with which tool, for what; kept as the
   engine reads it (agent_sim/core/permissions.py), a line such as run_command(git status*), so a line of one's
   own stays possible. Settings -> MCP: calls of a server's tools that are not asked about. Every rule there is
   stands in its list, whatever it is about, and can be taken out. */
window.Rules = (function rules() {
  "use strict";
  const LISTS = [["permission_allow", "ruleAllow"], ["permission_ask", "ruleAsk"], ["permission_deny", "ruleDeny"]];
  // The tools a rule can narrow by what they get: a command line, or a path in the project.
  const COMMANDS = new Set(["run_command", "terminal_run"]);
  const FILES = new Set(["edit_file", "write_file", "multi_edit", "apply_patch", "create_directory", "delete_file",
    "read_file", "grep_search", "find_files", "list_directory", "file_diff", "get_file_stats", "view_image"]);
  const LINE = /^[A-Za-z0-9_.*?-]+(\(.*\))?$/s;
  const PARTS = /^([A-Za-z0-9_-]+)(?:\((.*)\))?$/s;
  // A local address as Settings keeps it: host, host:port, [IPv6]:port, an IPv6 address or a network
  // (the same pattern as LOCAL_ADDRESS in the app's settings service).
  const LOCAL_ADDRESS = /^(?:\[[0-9A-Fa-f:.]{2,45}\](?::\d{1,5})?|[A-Za-z0-9_.-]{1,253}(?::\d{1,5})?|[0-9A-Fa-f:.]{2,45}(?:\/\d{1,3})?)$/;

  return { create({ state, rpc, t, escape, icon, ask, captureSettings, redraw, projectArgs, toggle, folderName }) {
    const $ = (selector) => document.querySelector(selector);
    const fresh = (list = "permission_allow") => ({ list, from: list, tool: "run_command", about: "", text: "", byHand: false, open: false, editing: null });
    const freshMcp = () => ({ server: "", tool: "", args: "", byHand: false, open: false });
    let rule = fresh(), mcp = freshMcp();
    const kindOf = (tool) => (COMMANDS.has(tool) ? "command" : FILES.has(tool) ? "files" : "");

    // Choosing a tool ------------------------------------------------------------------------------------
    function chooser(form, groups, name, chosen, open) {
      return `<button type="button" class="rule-tool" data-action="${form}-tool" id="${form}-tool" aria-expanded="${open}" aria-label="${escape(t("mcpTool"))}: ${escape(chosen ? name : t("ruleChooseTool"))}">${chosen ? `<code>${escape(name)}</code>` : `<span>${escape(t("ruleChooseTool"))}</span>`}${icon("chevron-down")}</button>` +
        (open ? picker(form, groups, chosen) : "");
    }
    function picker(form, groups, chosen) {
      if (!groups.length)
        return `<div class="hook-picker"><p class="settings-description">${escape(t("toolsEmptyHelp"))}</p><button class="btn" data-action="tools-refresh"${state.catalog.probing ? " disabled" : ""}>${state.catalog.probing ? '<span class="spinner"></span>' : icon("refresh")}${escape(t("toolsRefresh"))}</button></div>`;
      const line = (tool) => `<button type="button" class="rule-option" data-action="rule-pick" data-form="${form}" data-value="${escape(tool.value)}" aria-pressed="${tool.value === chosen}" data-name="${escape(`${tool.name} ${tool.description || ""}`.toLowerCase())}" title="${escape(tool.description || "")}">` +
        `<code>${escape(tool.label || tool.name)}</code><small>${escape((tool.description || "").split(/\n|(?<=\.)\s/)[0])}</small></button>`;
      return `<div class="hook-picker"><input class="search-input" data-rule-find placeholder="${escape(t("toolSearch"))}" aria-label="${escape(t("toolSearch"))}" autocomplete="off"><div class="hook-tools">` +
        groups.map((group) => `<fieldset><legend>${group.server ? icon("plug") : ""}${escape(group.title)}</legend><div>${group.tools.map(line).join("")}</div></fieldset>`).join("") + `</div></div>`;
    }
    const allTools = () => ToolList.groups(state, t).map((group) => ({ ...group, tools: group.tools.map((tool) => ({ ...tool, value: tool.name })) }));
    // A server's tools by the names the server gives them, with the server as a whole first.
    const serverTools = () => ToolList.groups(state, t).filter((group) => group.server).map((group) => ({ ...group, tools:
      [{ name: "*", label: t("mcpRuleAllTools"), value: group.title + "/*" }, ...group.tools.map((tool) => ({ ...tool, name: tool.plain, value: group.title + "/" + tool.plain }))] }));

    // Settings -> Permissions ------------------------------------------------------------------------------
    const line = () => {
      if (rule.byHand) return rule.text.trim();
      const about = rule.about.trim();
      if (about) return `${rule.tool}(${about})`;
      // "Any command" and "any file", refused or asked about, hold for every tool that does the same (the chat's
      // console, the other tools that write): with a pattern the engine reads it so.
      return kindOf(rule.tool) && rule.list !== "permission_allow" ? rule.tool + "(*)" : rule.tool;
    };
    function permissions() {
      const kind = kindOf(rule.tool), files = kind === "files";
      const field = (id, label, inner, help = "", cls = "") => `<div class="setting-field ${cls}"><label for="${id}">${escape(t(label))}</label>${inner}${help ? `<small>${escape(t(help))}</small>` : ""}</div>`;
      const what = `<select id="rule-list" data-rule-list>${LISTS.map(([key, label]) => `<option value="${key}"${key === rule.list ? " selected" : ""}>${escape(t(label))}</option>`).join("")}</select>`;
      const body = rule.byHand
        ? field("rule-text", "ruleText", `<input id="rule-text" class="mono" data-rule-text value="${escape(rule.text)}" placeholder="run_command(git status*)" autocomplete="off" spellcheck="false">`, "ruleTextHelp", "wide")
        : field("rule-tool", "mcpTool", chooser("rule", allTools(), rule.tool, rule.tool, rule.open), "", "rule-which") +
          (kind ? field("rule-about", files ? "ruleFiles" : "ruleCommands", `<div class="hook-command"><input id="rule-about" class="mono" data-rule-about value="${escape(rule.about)}" placeholder="${files ? "src/*" : "git status*"}" autocomplete="off" spellcheck="false">` +
            (files ? `<button class="btn" data-action="rule-file">${icon("files")}${escape(t("hookFile"))}</button><button class="btn" data-action="rule-folder">${icon("folder")}${escape(t("ruleFolder"))}</button>` : "") + `</div>`, files ? "ruleFilesHelp" : "ruleCommandsHelp", "wide")
            : rule.tool ? `<p class="rule-any">${escape(t("ruleAnyCall"))}</p>` : "");
      const lists = LISTS.filter(([key]) => state.settingsDraft[key]?.length);
      return `<h4>${escape(t("permissionRules"))}</h4><p class="settings-description">${escape(t("permissionRulesHelp"))}</p>` +
        (lists.length ? lists.map(([key, label]) => `<div class="rule-group" role="group" aria-labelledby="rules-${key}"><span class="hook-label" id="rules-${key}">${escape(t(label))}</span>${rows(key, true)}</div>`).join("") : `<div class="settings-empty">${escape(t("rulesEmpty"))}</div>`) +
        `<section class="rule-form" id="rule-form">${field("rule-list", "ruleWhat", what)}${body}<div class="rule-send"><button class="btn primary" data-action="rule-save">${icon(rule.editing ? "check" : "plus")}${escape(t(rule.editing ? "ruleSave" : "mcpRuleAdd"))}</button>` +
        (rule.editing || rule.asked ? `<button class="btn" data-action="rule-cancel">${escape(t("cancel"))}</button>` : "") +
        `<button class="link-button" data-action="rule-by-hand">${escape(t(rule.byHand ? "hookFromList" : "ruleByHand"))}</button></div></section>` +
        `<h4>${escape(t("lastingRules"))}</h4>` + toggle("permission_looks", "permissionLooks", "permissionLooksHelp") + lasting() +
        // Addresses on this computer or the local network the agent's internet tools reach without
        // asking; another one is asked about on a card (not in full access).
        `<h4>${escape(t("localAddresses"))}</h4><p class="settings-description">${escape(t("localAddressesHelp"))}</p>` +
        `<div class="setting-field">${rows("web_allow_hosts")}<div class="settings-toolbar"><input class="search-input" data-rule-input="web_allow_hosts" aria-label="${escape(t("localAddresses"))}" placeholder="192.168.1.20:8080" autocomplete="off" spellcheck="false"><button class="btn" data-action="rule-add" data-list="web_allow_hosts">${escape(t("add"))}</button></div></div>`;
    }
    /* What was allowed for good on cards ("Always…"): for any project first, then project by project. */
    function lasting() {
      const kept = Object.entries(state.settingsDraft.permission_projects || {}).filter(([, rows]) => rows.length).sort(([one], [other]) => (other === "*") - (one === "*"));
      if (!kept.length) return `<p class="settings-description">${escape(t("lastingEmpty"))}</p>`;
      const remove = escape(t("mcpRuleRemove"));
      return `<p class="settings-description">${escape(t("lastingRulesHelp"))}</p>` + kept.map(([folder, rows], at) =>
        `<div class="rule-group" role="group" aria-labelledby="lasting-${at}"><span class="hook-label" id="lasting-${at}"${folder === "*" ? "" : ` title="${escape(folder)}"`}>${escape(folder === "*" ? t("lastingAnywhere") : t("lastingProject").replace("{project}", folderName(folder)))}</span>` +
        `<div class="rule-list" data-last='#toggle-permission_looks'>${rows.map((row, index) => { const [tool, about] = [row.slice(0, row.indexOf("(")), row.slice(row.indexOf("(") + 1, -1)];
          return `<div class="rule-row"><code>${escape(about)}</code>${tool === "edit_file" ? `<small>${escape(t("lastingChanges"))}</small>` : ""}<span class="inline-actions"><button class="icon-button small" data-action="lasting-remove" data-folder="${escape(folder)}" data-index="${index}" title="${remove}" aria-label="${remove}: ${escape(about)}">${icon("trash")}</button></span></div>`; }).join("")}</div></div>`).join("");
    }
    function takeLasting(folder, index) {
      captureSettings();
      const kept = structuredClone(state.settingsDraft.permission_projects || {});
      kept[folder]?.splice(index, 1);
      if (!kept[folder]?.length) delete kept[folder];
      state.settingsDraft.permission_projects = kept;
      state.settingsTouched = true;
      redraw();
    }
    function rows(key, editable = false) {
      const button = (action, ic, label, index) => `<button class="icon-button small" data-action="${action}" data-list="${key}" data-index="${index}" title="${escape(t(label))}" aria-label="${escape(t(label))}">${icon(ic)}</button>`;
      return `<div class="rule-list" data-last='${key === "web_allow_hosts" ? '[data-action="rule-add"]' : '[data-select="rule-list"]'}'>${(state.settingsDraft[key] || []).map((text, index) => `<div class="rule-row"><code>${escape(text)}</code><span class="inline-actions">` +
        `${editable ? button("rule-edit", "edit", "ruleEdit", index) : ""}${button("rule-remove", "trash", "mcpRuleRemove", index)}</span></div>`).join("")}</div>`;
    }
    /* A kept line back in the form: by its parts when they say all of it, as text otherwise. */
    function edit(key, index) {
      const text = state.settingsDraft[key][index], parts = PARTS.exec(text), kind = parts && kindOf(parts[1]);
      // Refused by its name alone, one tool leaves those like it (the console, the other tools that write) as they
      // are, which the form cannot say: that stays text.
      const refused = key !== "permission_allow", bare = kind && parts[2] === undefined && refused;
      const whole = parts && !bare && (kind || parts[2] === undefined) && (kind || allTools().some((group) => group.tools.some((tool) => tool.name === parts[1])));
      rule = { ...fresh(key), editing: { key, text }, ...(whole ? { tool: parts[1], about: refused && parts[2] === "*" ? "" : parts[2] || "" } : { byHand: true, text }) };
      rule.editing.line = line();
    }
    /* Said under the field when its page is the one shown. */
    const wrong = (selector, text) => {
      if ($(selector)) FieldWrong.show($(selector), text);
      return false;
    };
    /* The rule in the form put into its list; false when it is not a rule yet. */
    function save() {
      const text = line();
      if (!rule.byHand && !rule.tool) return wrong("#rule-tool", t("ruleNoTool"));
      if (!LINE.test(text) || text.length > 400) return wrong(rule.byHand ? "#rule-text" : "#rule-about", t("ruleInvalid"));
      captureSettings();
      const draft = state.settingsDraft, was = rule.editing;
      if (was) {
        const at = (draft[was.key] || []).indexOf(was.text);
        if (at >= 0 && was.key === rule.list) draft[was.key][at] = text;
        else if (at >= 0) draft[was.key].splice(at, 1);
      }
      draft[rule.list] = [...new Set([...(draft[rule.list] || []), text])];
      rule = fresh(rule.list);
      redraw();
      return true;
    }
    /* Whether something was chosen or typed in a form and is not in its list: Save takes it along, closing asks. */
    const touched = () => (rule.editing ? rule.list !== rule.editing.key || line() !== rule.editing.line
      : rule.byHand ? !!rule.text.trim() : !!rule.about.trim() || rule.tool !== "run_command" || rule.list !== rule.from);
    const touchedMcp = () => !!(mcp.server.trim() || mcp.tool.trim() || mcp.args.trim());
    const typedAddress = () => !!$('[data-rule-input="web_allow_hosts"]')?.value.trim();
    const unsaved = () => touched() || touchedMcp() || typedAddress();
    /* Settings Save takes along a rule that was typed and not added; false when it is only begun. One that would
       hold for any command or file is not added so: that takes the user's own press on its button. */
    function flush() {
      if (!touched()) return flushAddress();
      if (!rule.byHand && kindOf(rule.tool) && !rule.about.trim()) {
        if ($("#rule-about")) {
          rule.asked = true;
          redraw();
        }
        return wrong("#rule-about", t("ruleNotAdded"));
      }
      return save() && flushAddress();
    }
    const flushAddress = () => !typedAddress() || addAddress();
    async function choosePath(folder) {
      const chosen = await rpc("project_file", { ...projectArgs(), title: t(folder ? "ruleFolderTitle" : "ruleFileTitle"), ...(folder ? { folder: true } : {}) });
      if (!chosen) return;
      let path = chosen.inside || chosen.full;
      if (folder) path = path === "." ? "*" : path.replace(/\/$/, "") + "/*";
      captureSettings();
      rule.about = path;
      redraw();
      $("#rule-about")?.focus();
    }
    function addAddress() {
      const input = $('[data-rule-input="web_allow_hosts"]'), address = input.value.trim().toLowerCase();
      if (!address) return true;
      if (!LOCAL_ADDRESS.test(address)) return wrong('[data-rule-input="web_allow_hosts"]', t("localAddressInvalid"));
      captureSettings();
      state.settingsDraft.web_allow_hosts = [...new Set([...(state.settingsDraft.web_allow_hosts || []), address])];
      redraw();
      $('[data-rule-input="web_allow_hosts"]')?.focus();
      return true;
    }

    // Settings -> MCP ---------------------------------------------------------------------------------------
    function mcpList() {
      const kept = state.settingsDraft.mcp_approvals || [];
      return kept.map((one, index) => `<div class="rule-row" data-mcp-rule="${index}"><code>${escape(`${one.server} / ${one.tool === "*" ? t("mcpRuleAllTools") : one.tool}`)}</code>` +
        `<small>${escape(one.ask ? t("ruleAsk") : one.args == null ? t("mcpRuleAnyArgs") : JSON.stringify(one.args))}</small><span class="inline-actions"><button class="icon-button small" data-action="mcp-rule-remove" data-index="${index}" title="${escape(t("mcpRuleRemove"))}" aria-label="${escape(t("mcpRuleRemove"))}">${icon("trash")}</button></span></div>`).join("") ||
        `<div class="settings-empty">${escape(t("mcpRulesEmpty"))}</div>`;
    }
    function mcpRules() {
      const field = (id, label, inner) => `<div class="setting-field"><label for="${id}">${escape(t(label))}</label>${inner}</div>`;
      const input = (id, key) => `<input id="${id}" data-mcp-rule-field="${key}" value="${escape(mcp[key])}" autocomplete="off" spellcheck="false">`;
      const chosen = mcp.tool ? `${mcp.server}/${mcp.tool}` : "";
      return `<h4>${escape(t("mcpRules"))}</h4><p class="settings-description">${escape(t("mcpRulesHelp"))}</p><div class="rule-list" id="mcp-rules" data-last="#mcp-rule-editor > summary">${mcpList()}</div>` +
        `<details class="settings-disclosure settings-add" id="mcp-rule-editor" data-keep="rule"${($("#mcp-rule-editor")?.open ?? touchedMcp()) ? " open" : ""}><summary>${icon("plus")}${escape(t("mcpRuleAdd"))}</summary>` +
        (mcp.byHand ? `<div class="field-pair">${field("rule-server", "mcpName", input("rule-server", "server"))}${field("rule-tool", "mcpTool", input("rule-tool", "tool"))}</div>`
          : field("mcp-rule-tool", "mcpTool", chooser("mcp-rule", serverTools(), `${mcp.server} / ${mcp.tool === "*" ? t("mcpRuleAllTools") : mcp.tool}`, chosen, mcp.open))) +
        `<details class="rule-more" data-keep="rule-more"${mcp.args || $(".rule-more")?.open ? " open" : ""}><summary>${escape(t("mcpExact"))}</summary><div class="setting-field"><textarea id="rule-args" class="mono" data-mcp-rule-field="args" aria-label="${escape(t("mcpExact"))}" placeholder='{"path": "docs"}' spellcheck="false">${escape(mcp.args)}</textarea></div></details>` +
        `<div class="form-actions"><button class="btn primary" data-action="mcp-rule-save">${escape(t("mcpRuleAdd"))}</button><button class="btn" data-action="mcp-rule-cancel">${escape(t("cancel"))}</button><button class="link-button" data-action="mcp-rule-by-hand">${escape(t(mcp.byHand ? "hookFromList" : "ruleByHand"))}</button></div></details>`;
    }
    /* A tick at a server's tool changes the rules: the list below says the same. */
    const mcpChanged = () => { if ($("#mcp-rules")) $("#mcp-rules").innerHTML = mcpList(); };
    function saveMcp() {
      const server = mcp.server.trim(), tool = mcp.tool.trim(), typed = mcp.args.trim(), name = /^[A-Za-z0-9_.-]{1,100}$/;
      if (!name.test(server)) return wrong(mcp.byHand ? "#rule-server" : "#mcp-rule-tool", t(mcp.byHand ? "wrongMcpName" : "ruleNoTool"));
      if (tool !== "*" && !name.test(tool)) return wrong(mcp.byHand ? "#rule-tool" : "#mcp-rule-tool", t("ruleNoTool"));
      let args = null;
      if (typed) try {
        args = JSON.parse(typed);
        if (!args || typeof args !== "object" || Array.isArray(args)) throw new Error("not an object");
      } catch (_) {
        return wrong("#rule-args", t("wrongMcpArgs"));
      }
      captureSettings();
      const kept = state.settingsDraft.mcp_approvals ||= [], same = (one) => one.server === server && one.tool === tool && !one.ask && JSON.stringify(one.args ?? null) === JSON.stringify(args);
      if (!kept.some(same)) kept.push({ server, tool, args });
      mcp = freshMcp();
      redraw();
      return true;
    }
    /* A whole server let through is never added on the way, as with flush: that takes its own button. */
    const flushMcp = () => !touchedMcp() || (mcp.tool.trim() === "*" && !mcp.args.trim() ? wrong(mcp.byHand ? "#rule-tool" : "#mcp-rule-tool", t("ruleNotAdded")) : saveMcp());
    const letGo = () => ask({ title: t("settingsUnsavedTitle"), text: t("textUnsavedText"), yes: t("discardChanges") });
    // Folded, the form lets go of what was chosen in it, for nothing would show it any more; of what was typed, once the user agrees.
    document.addEventListener("toggle", async ({ target }) => {
      if (target.id !== "mcp-rule-editor" || target.open || !target.isConnected || !touchedMcp() || !state.settingsDraft) return;
      if ((mcp.byHand || mcp.args.trim()) && !await letGo()) {
        const box = $("#mcp-rule-editor");
        if (box) box.open = true;
        return;
      }
      mcp = freshMcp();
      captureSettings();
      redraw();
    }, true);

    // What the user does --------------------------------------------------------------------------------------
    async function handle(action, data) {
      if (!state.settingsDraft) return false;
      const again = (work) => { captureSettings(); work(); redraw(); return true; };
      switch (action) {
        case "rule-tool":
        case "mcp-rule-tool": {
          const form = action === "rule-tool" ? rule : mcp;
          again(() => { form.open = !form.open; });
          $(form.open ? "[data-rule-find]" : "#" + action)?.focus({ preventScroll: !form.open });
          return true;
        }
        case "rule-pick":
          again(() => {
            const at = data.value.lastIndexOf("/");
            if (data.form === "mcp-rule") return Object.assign(mcp, { server: data.value.slice(0, at), tool: data.value.slice(at + 1), open: false });
            // What was typed for a command says nothing about a file.
            if (kindOf(rule.tool) !== kindOf(data.value)) rule.about = "";
            return Object.assign(rule, { tool: data.value, open: false });
          });
          ($(data.form === "rule" ? "#rule-about" : "#mcp-rule-tool") || $("#rule-tool"))?.focus({ preventScroll: true });
          return true;
        case "rule-by-hand":
          again(() => Object.assign(rule, rule.byHand ? { byHand: false } : { text: rule.about.trim() || rule.tool !== "run_command" ? line() : "", byHand: true, open: false }));
          $("#rule-text")?.focus();
          return true;
        case "mcp-rule-by-hand":
          return again(() => { mcp.byHand = !mcp.byHand; mcp.open = false; });
        case "rule-save":
          if (save()) $("#rule-list")?.focus();
          return true;
        case "rule-cancel": {
          const { editing } = rule, at = editing ? state.settingsDraft[editing.key].indexOf(editing.text) : -1;
          again(() => { rule = fresh(); });
          ($(`[data-action="rule-edit"][data-list="${editing?.key}"][data-index="${at}"]`) || $("#rule-list"))?.focus({ preventScroll: true });
          return true;
        }
        case "rule-edit":
          if (touched() && !await letGo()) return true;
          again(() => edit(data.list, Number(data.index)));
          $("#rule-form")?.scrollIntoView({ block: "nearest" });
          ($("#rule-text") || $("#rule-about") || $("#rule-tool"))?.focus({ preventScroll: true });
          return true;
        case "rule-remove":
          return again(() => {
            const [gone] = state.settingsDraft[data.list].splice(Number(data.index), 1);
            if (rule.editing?.key === data.list && rule.editing.text === gone) rule = fresh(); // or its form would put it back
          });
        case "lasting-remove": takeLasting(data.folder, Number(data.index)); return true;
        case "rule-file": await choosePath(false); return true;
        case "rule-folder": await choosePath(true); return true;
        case "rule-add": addAddress(); return true;
        case "mcp-rule-save": saveMcp(); return true;
        case "mcp-rule-cancel":
          mcp = freshMcp();
          $("#mcp-rule-editor").open = false;
          again(() => {});
          $("#mcp-rule-editor > summary")?.focus({ preventScroll: true });
          return true;
        case "mcp-rule-remove":
          return again(() => { state.settingsDraft.mcp_approvals.splice(Number(data.index), 1); });
      }
      return false;
    }
    function typed(target) {
      const data = target.dataset || {};
      if ("ruleFind" in data) {
        const words = target.value.trim().toLowerCase();
        for (const group of target.closest(".hook-picker").querySelectorAll("fieldset")) {
          for (const row of group.querySelectorAll("[data-name]")) row.hidden = !row.dataset.name.includes(words);
          group.hidden = !group.querySelector("[data-name]:not([hidden])");
        }
      } else if ("ruleText" in data) rule.text = target.value;
      else if ("ruleAbout" in data) rule.about = target.value;
      else if (data.mcpRuleField) mcp[data.mcpRuleField] = target.value;
    }
    function changed(target) {
      const data = target.dataset || {};
      if ("ruleList" in data) rule.list = target.value;
    }
    function enter(target) {
      if (target.dataset?.ruleInput) addAddress();
      else if (["rule-text", "rule-about"].includes(target.id)) save();
      else return false;
      return true;
    }
    /* A server got another name: what the page holds about it is written anew by the app (services/mcp_rename.py),
       as it does with what is saved. The rule in the form goes along at the end of a list. */
    const NAMED = [...LISTS.map(([key]) => key), "mcp_approvals", "mcp_enabled", "hooks"];
    const named = () => Object.fromEntries(NAMED.map((key) => [key, [...(state.settingsDraft[key] || []), ...(key === "permission_ask" ? [line()] : [])]]));
    function renamed(was, name, told) {
      const draft = state.settingsDraft, open = rule.editing, at = open ? draft[open.key].indexOf(open.text) : -1;
      const form = told.permission_ask.pop(), mine = touched();
      Object.assign(draft, told);
      if (mcp.server === was) mcp.server = name;
      if (mine && form !== line()) Object.assign(rule, { byHand: true, text: form, open: false });
      if (at < 0 || draft[open.key][at] === open.text) return;
      // The rule in the form is that one of the list still.
      if (mine) open.text = draft[open.key][at];
      else edit(open.key, at);
    }
    return { flush, flushMcp, unsaved, touched, touchedMcp, named, renamed, permissions, mcpRules, mcpChanged, handle, typed, changed, enter, reset: () => { rule = fresh(); mcp = freshMcp(); } };
  } };
})();
