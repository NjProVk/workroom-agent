/* Schemes in the team mode (the scheme's own choice), for schemes.js: the helpers under each block
   (subagents, subsessions, sessions), a helper's form, and what a run of a team shows on a block: who
   works, who waits for whom, the helpers at work, and the buttons that stop only what works. */
window.SchemeTeam = (function schemeTeam() {
  "use strict";
  const KINDS = ["subagent", "subsession", "session"];
  // Permission modes from the narrowest: a subagent helper never gets more than its block.
  const ORDER = { plan: 0, default: 1, acceptEdits: 2, bypassPermissions: 3 };

  return { create(host) {
    const { t, escape, icon, field, select, check, modes, uid } = host;

    function fresh(count) {
      return { id: uid(), name: `${t.plain("schemeHelper")} ${count + 1}`, kind: "subagent", when: "", prompt: "", tools: "all",
        tool_list: [], mcp: false, mcp_servers: [], permission_mode: "", max_parallel: 1, profile: "", model: "",
        reasoning: "", subagents: false };
    }
    /* A scheme as the editor keeps it: a mode, the team's limits, helpers on every block, the links' words. */
    function normal(scheme) {
      scheme.mode = scheme.mode === "team" ? "team" : "chain";
      scheme.max_turns = Number(scheme.max_turns) || 60;
      scheme.cost_limit = Number(scheme.cost_limit) || 0;
      (scheme.blocks || []).forEach((block) => { block.helpers = Array.isArray(block.helpers) ? block.helpers : []; });
      (scheme.links || []).forEach((link) => { link.about = link.about || ""; });
      return scheme;
    }
    const find = (scheme, id) => {
      const [blockId, helperId] = String(id || "").split("/");
      const block = scheme.blocks.find((row) => row.id === blockId);
      return { block, helper: block?.helpers.find((row) => row.id === helperId) };
    };

    /* What a run says of a block: its state, a line about it, and its chat. */
    function blockState(block, run) {
      const row = run?.team?.blocks?.[block.id];
      if (!row) return { cls: "", line: "", row: null };
      const live = run.status === "running" || run.status === "waiting" || run.status === "checking";
      if (!live) return { cls: row.state === "failed" ? "failed" : "", line: "", row };
      const line = row.state === "waiting" ? t("schemeTeamWaitsFor").replace("{names}", row.waiting_for.join(", "))
        : row.state === "working" ? t("schemeTeamWorking") : row.state === "failed" ? t("schemeTeamFailedTurn") : "";
      const queued = row.queued ? " · " + t("schemeTeamQueued").replace("{count}", row.queued) : "";
      return { cls: { working: "running", waiting: "waiting", failed: "failed" }[row.state] || "", line: line + queued, row };
    }
    /* Stop and stop thinking, only on what works now (a subagent by its own id in its block's chat). */
    function controls(chat, working, thinking, subagent = "") {
      if (!working || !chat) return "";
      const id = `data-chat="${escape(chat)}"${subagent ? ` data-subagent="${escape(subagent)}"` : ""}`;
      return (thinking ? `<button class="scheme-mini" data-action="scheme-stop-thinking" ${id} title="${escape(t("stopThinkingHelp"))}" aria-label="${escape(t("stopThinking"))}">${icon("zap")}</button>` : "") +
        `<button class="scheme-mini" data-action="${subagent ? "scheme-stop-subagent" : "scheme-stop-turn"}" ${id} title="${escape(t("schemeTeamStop"))}" aria-label="${escape(t("schemeTeamStop"))}">${icon("stop")}</button>`;
    }
    function runPart(block, run) {
      const state = blockState(block, run);
      if (!state.row) return "";
      const row = state.row, working = row.state === "working" || row.state === "waiting";
      return `<div class="scheme-team-state">${state.line ? `<span title="${escape(state.line)}">${escape(state.line)}</span>` : ""}` +
        `<span class="scheme-team-buttons">${controls(row.chat, working, row.thinking)}` +
        (row.chat ? `<button class="scheme-mini" data-action="scheme-open-chat" data-chat="${escape(row.chat)}" title="${escape(t("schemeOpenChat"))}" aria-label="${escape(t("schemeOpenChat"))}">${icon("chat")}</button>` : "") +
        `</span></div>`;
    }
    // The working one blinks; what is over has a sign of its own, not only a colour.
    const SIGNS = { done: "check", failed: "alert", stopped: "stop" };
    /* A helper's instances in a run: a mark each (working, done, failed, stopped) with its buttons. */
    function instances(block, helper, run) {
      const rows = run?.team?.helpers?.[block.id]?.[helper.id] || [];
      return rows.map((row) => {
        const working = row.status === "working";
        const chat = row.chat || run.team.blocks?.[block.id]?.chat || "";
        const open = row.subagent ? `data-action="scheme-open-chat" data-chat="${escape(chat)}"` : `data-action="scheme-open-chat" data-chat="${escape(row.chat)}"`;
        return `<span class="scheme-instance ${escape(row.status)}"><button class="scheme-instance-open" ${open} title="${escape(t("schemeTeamInstance_" + row.status))}">` +
          `${SIGNS[row.status] ? icon(SIGNS[row.status], "scheme-mark") : `<i class="scheme-dot"></i>`}#${row.number}</button>` +
          (row.browser && row.chat ? `<button class="scheme-mini" data-action="scheme-open-browser" data-chat="${escape(row.chat)}" title="${escape(t("schemeTeamOpenBrowser"))}" aria-label="${escape(t("schemeTeamOpenBrowser"))}">${icon("globe")}</button>` : "") +
          controls(row.subagent ? chat : row.chat, working, row.thinking, row.subagent || "") + `</span>`;
      }).join("");
    }
    /* The helpers under a block: inside its card, so the card holds them and lines go round them. */
    function tray(block, run, selected) {
      const rows = block.helpers.map((helper) => {
        const chosen = selected === `${block.id}/${helper.id}`;
        return `<div class="scheme-helper${chosen ? " selected" : ""}" data-helper="${escape(block.id + "/" + helper.id)}">` +
          `<span class="scheme-kind ${escape(helper.kind)}">${escape(t("schemeHelperKind_" + helper.kind))}</span>` +
          `<span class="scheme-helper-name">${escape(helper.name)}${helper.max_parallel > 1 ? ` ${Way.ltr("×" + helper.max_parallel)}` : ""}</span>` +
          `<span class="scheme-instances">${instances(block, helper, run)}</span></div>`;
      }).join("");
      return runPart(block, run) + `<div class="scheme-helpers">${rows}` +
        `<button class="scheme-helper-add" data-action="scheme-helper-add" data-helper-block="${escape(block.id)}">${icon("plus")}${escape(t("schemeHelperAdd"))}</button></div>`;
    }

    /* A helper's form. A subagent works in its block's engine: its MCP and permissions go no further
       than its block's, and its model is a name on its block's server. */
    function helperForm(block, helper, scheme, data) {
      const subagent = helper.kind === "subagent";
      const tools = data.tools || [];
      const list = helper.tools === "chosen"
        ? `<div class="scheme-tool-list">${tools.map((tool) => `<label class="channel-check"><input type="checkbox" data-scheme-helper-tool="${escape(tool.name)}"${helper.tool_list.includes(tool.name) ? " checked" : ""}>${escape(tool.name)}</label>`).join("")}</div>` : "";
      const blockMode = block.permission_mode || scheme.permission_mode || "acceptEdits";
      const allowed = modes().filter(([mode]) => !subagent || ORDER[mode] <= ORDER[blockMode]);
      const blockServers = (block.advanced?.mcp_servers || []).length ? block.advanced.mcp_servers : (data.inherited?.mcp_enabled || data.mcp || []);
      const servers = subagent ? blockServers : (data.mcp || []);
      const mcp = (!subagent || block.mcp)
        ? check("helper.mcp", t("schemeMcp"), helper.mcp) + (helper.mcp && servers.length
          ? `<div class="scheme-tool-list">${servers.map((name) => `<label class="channel-check"><input type="checkbox" data-scheme-helper-mcp="${escape(name)}"${helper.mcp_servers.includes(name) ? " checked" : ""}>${escape(name)}</label>`).join("")}</div>` : "")
        : `<small class="scheme-hint">${escape(t("schemeHelperNoMcp"))}</small>`;
      const effort = [["", t("inherit")], ["off", t("reasoningOff")], ["low", t("reasoning_low")], ["medium", t("reasoning_medium")], ["high", t("reasoning_high")]];
      const model = subagent
        ? field(t("schemeHelperModelName"), `<input data-scheme-field="helper.model" value="${escape(helper.model)}" spellcheck="false" placeholder="${escape(t("schemeHelperModelSame"))}">`)
        : field(t("schemeHelperProfile"), select("helper.profile", [["", t("schemeHelperAsBlock")], ...(data.profiles || []).map((row) => [row.id, row.name])], helper.profile)) +
          field(t("schemeHelperModelName"), `<input data-scheme-field="helper.model" value="${escape(helper.model)}" spellcheck="false">`) + (helper.profile ? "" : host.lost(helper));
      return `<h3>${escape(t("schemeHelper"))}</h3><p class="scheme-link-title">${escape(Way.along(block.name, helper.name))}</p>` +
        field(t("channelName"), `<input data-scheme-field="helper.name" value="${escape(helper.name)}" maxlength="40">`) +
        field(t("schemeHelperKind"), select("helper.kind", KINDS.map((kind) => [kind, t("schemeHelperKind_" + kind)]), helper.kind), t("schemeHelperKindHelp_" + helper.kind)) +
        field(t("schemeHelperWhen"), `<input data-scheme-field="helper.when" value="${escape(helper.when)}" maxlength="300" placeholder="${escape(t("schemeHelperWhenPlaceholder"))}">`, t("schemeHelperWhenHelp")) +
        field(t("schemePrompt"), `<textarea data-scheme-field="helper.prompt" rows="6" spellcheck="false">${escape(helper.prompt)}</textarea>`) +
        field(t("schemeToolsLabel"), select("helper.tools", ["all", "read", "chosen", "none"].map((mode) => [mode, t("schemeTools_" + mode)]), helper.tools)) + list +
        mcp +
        field(t("webhookPermission"), select("helper.permission_mode", [["", t("schemeHelperAsBlock")], ...allowed], helper.permission_mode),
          subagent ? t("schemeHelperNoMore") : "") +
        field(t("schemeHelperParallel"), `<input type="number" min="1" max="8" data-scheme-field="helper.max_parallel" value="${escape(helper.max_parallel)}">`) +
        model + field(t("reasoning"), select("helper.reasoning", effort, helper.reasoning)) +
        (subagent ? "" : check("helper.subagents", t("schemeSubagentsHelp"), helper.subagents)) +
        `<button class="btn danger" data-action="scheme-helper-remove">${icon("trash")}${escape(t("schemeHelperRemove"))}</button>`;
    }

    /* A field of the helper's form changed: true when the form shows other fields now. */
    function changed(target, scheme, selected) {
      const { block, helper } = find(scheme, selected);
      if (!helper) return null;
      if (target.dataset.schemeHelperTool) {
        helper.tool_list = [...helper.tool_list.filter((tool) => tool !== target.dataset.schemeHelperTool), ...(target.checked ? [target.dataset.schemeHelperTool] : [])];
        return { redraw: false };
      }
      if (target.dataset.schemeHelperMcp) {
        helper.mcp_servers = [...helper.mcp_servers.filter((name) => name !== target.dataset.schemeHelperMcp), ...(target.checked ? [target.dataset.schemeHelperMcp] : [])];
        return { redraw: false };
      }
      const key = target.dataset.schemeField.split(".")[1];
      let value = target.type === "checkbox" ? target.checked : target.value;
      if (key === "max_parallel") value = Math.max(1, Math.min(8, Number(value) || 1));
      helper[key] = value;
      if (key === "model") { // chosen anew: of the connection in use
        helper.connection = "now";
        document.querySelector("#scheme-inspector .connection-lost")?.remove();
      }
      if (key === "kind" && value === "subagent") {
        // In its block's engine: no server of its own, no subagents, and nothing wider than its block.
        helper.profile = "";
        helper.subagents = false;
        const blockMode = block.permission_mode || scheme.permission_mode || "acceptEdits";
        if (helper.permission_mode && ORDER[helper.permission_mode] > ORDER[blockMode]) helper.permission_mode = "";
        if (!block.mcp) helper.mcp = false;
      }
      return { redraw: ["kind", "tools", "mcp"].includes(key) };
    }

    return { KINDS, fresh, normal, find, tray, helperForm, changed, blockState };
  } };
})();
