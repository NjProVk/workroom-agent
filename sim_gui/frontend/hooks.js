/* Settings -> Hooks: the user's own commands around the agent's tool calls. The tools are chosen from the
   ones the app knows: its own and those of the connected MCP servers. What is kept is one pattern of names,
   as the engine reads it (sim_gui/engine/user_hooks.py), so a pattern of one's own stays possible. */
window.HooksPage = (function hooksPage() {
  "use strict";
  const PLAIN = /^[\w-]+(\|[\w-]+)*$/;
  // Ready ones, all of them after a file was changed.
  const READY = [["hookReadyFormat", "ruff format ."], ["hookReadyLint", "ruff check . 1>&2 || exit 2"], ["hookReadyTests", "python -m pytest -q 1>&2 || exit 2"]];
  const STARTS = { py: "python", js: "node", mjs: "node", ps1: "powershell -NoProfile -ExecutionPolicy Bypass -File", sh: "bash" };

  return { create(host) {
    const { state, rpc, t, escape, icon, toast, toggle, offNote, redraw, projectArgs } = host;
    const looks = new Map(); // what is open on the page, by the hook's id
    const rows = () => (state.settingsDraft.hooks ||= []);
    const chosen = (row) => (row.match && PLAIN.test(row.match) ? row.match.split("|") : []);
    function look(row) {
      if (!looks.has(row.id)) looks.set(row.id, { open: false, rule: !!row.match && !PLAIN.test(row.match), tried: null, busy: false });
      return looks.get(row.id);
    }

    // The tools there are ----------------------------------------------------------------------------
    const groups = () => ToolList.groups(state, t);
    const known = () => groups().flatMap((group) => group.tools.map((tool) => tool.name));
    /* The known tools a pattern fits, or null when it cannot be read. */
    function fits(pattern) {
      try {
        const rule = new RegExp(`^(?:${pattern})$`);
        return known().filter((name) => rule.test(name));
      } catch (_) {
        return null;
      }
    }

    // The page ---------------------------------------------------------------------------------------
    function page() {
      const list = rows();
      return `<p class="settings-description">${escape(t("hooksDescription"))}</p>` +
        `<p class="hook-note">${icon("info")}<span>${escape(t("hooksNotWebhooks"))} <button class="link-button" data-action="settings-tab" data-tab="webhooks">${escape(t("hooksOpenWebhooks"))}</button></span></p>` +
        toggle("hooks_enabled", "hooksEnabled", "hooksEnabledHelp") + (list.length ? offNote("hooks_enabled") : "") +
        (list.length ? `<div class="hook-list">${list.map(card).join("")}</div>` : "") +
        `<div class="hook-add"><button class="btn${list.length ? "" : " primary"}" data-action="hook-add">${icon("plus")}${escape(t("hookAdd"))}</button><span>${escape(t("hookReady"))}</span>` +
        READY.map(([key, command], number) => `<button class="btn hook-ready" data-action="hook-ready" data-number="${number}"><span>${escape(t(key))}</span><code>${escape(command.split(/ 1>&2/)[0])}</code></button>`).join("") + `</div>` +
        `<details class="hook-help"><summary>${escape(t("hookProtocolTitle"))}</summary><button class="btn" data-action="hook-copy">${icon("copy")}${escape(t("themeDocsCopy"))}</button><pre>${escape(t("hookProtocol"))}</pre></details>`;
    }
    function card(row, index) {
      const at = `data-index="${index}"`, id = `hook-${index}`;
      const option = (value, label) => `<option value="${value}"${value === row.event ? " selected" : ""}>${escape(t(label))}</option>`;
      return `<section class="hook-row${row.enabled === false ? " off" : ""}" data-hook-row="${index}">` +
        `<div class="setting-field"><label for="${id}-event">${escape(t("hookEvent"))}</label><select id="${id}-event" data-tool-hook="event" ${at}>${option("pre_tool_use", "hookBefore")}${option("post_tool_use", "hookAfter")}</select></div>` +
        `<div class="setting-field hook-which">${which(row, index)}</div>` +
        `<div class="setting-field hook-what"><label for="${id}-command">${escape(t("hookCommand"))}</label><div class="hook-command"><input id="${id}-command" class="mono" data-tool-hook="command" ${at} value="${escape(row.command || "")}" placeholder="python .agent/hooks/check.py" spellcheck="false">` +
        `<button class="btn" data-action="hook-file" ${at}>${icon("files")}${escape(t("hookFile"))}</button></div><small>${escape(t("hookCommandHelp"))}</small></div>` +
        `<div class="hook-foot"><label class="hook-timeout">${escape(t("hookTimeout"))} <input type="number" data-tool-hook="timeout" ${at} value="${escape(String(row.timeout ?? 30))}" min="1" max="600"></label>` +
        `<label class="hook-enabled"><input class="switch" type="checkbox" data-tool-hook="enabled" ${at}${row.enabled !== false ? " checked" : ""}> ${escape(t("hookEnabled"))}</label>` +
        `<button class="btn" data-action="hook-try" ${at}${look(row).busy ? " disabled" : ""}>${look(row).busy ? '<span class="spinner"></span>' : icon("zap")}${escape(t("hookTry"))}</button>` +
        `<button class="icon-button small" data-action="hook-remove" ${at} title="${escape(t("hookRemove"))}" aria-label="${escape(t("hookRemove"))}">${icon("trash")}</button></div>` + tried(row) + `</section>`;
    }
    /* Which tools: the chosen ones, the list to choose from, or a pattern of one's own. */
    function which(row, index) {
      const mine = look(row), at = `data-index="${index}"`;
      if (mine.rule)
        return `<label for="hook-${index}-match">${escape(t("hookMatch"))}</label><input id="hook-${index}-match" class="mono" data-tool-hook="match" ${at} value="${escape(row.match || "")}" placeholder="write_file|edit_file" spellcheck="false">` +
          `<small class="hook-fits">${fitting(row)}</small><button class="link-button" data-action="hook-rule" ${at}>${escape(t("hookFromList"))}</button>`;
      return `<span class="hook-label" id="hook-${index}-tools">${escape(t("hookTools"))}</span><div class="hook-chips" role="group" aria-labelledby="hook-${index}-tools">${chips(row, index)}</div>` + (mine.open ? picker(row, index) : "");
    }
    function chips(row, index) {
      const mine = chosen(row), names = new Set(known()), at = `data-index="${index}"`;
      return (mine.length ? mine.map((name) => `<span class="hook-chip${names.size && !names.has(name) ? " gone" : ""}"${names.size && !names.has(name) ? ` title="${escape(t("hookToolGone"))}"` : ""}><code>${escape(name)}</code>` +
        `<button type="button" data-action="hook-drop" ${at} data-name="${escape(name)}" title="${escape(t("hookToolDrop"))}" aria-label="${escape(`${t("hookToolDrop")}: ${name}`)}">${icon("close")}</button></span>`).join("")
        : `<span class="hook-any">${escape(t("hookAnyTool"))}</span>`) +
        `<button class="btn" data-action="hook-pick" ${at} aria-expanded="${look(row).open}">${icon(look(row).open ? "check" : "plus")}${escape(t(look(row).open ? "hookPickDone" : "hookPick"))}</button>`;
    }
    function picker(row, index) {
      const all = groups(), mine = new Set(chosen(row)), at = `data-index="${index}"`;
      if (!all.length)
        return `<div class="hook-picker"><p class="settings-description">${escape(t("toolsEmptyHelp"))}</p><button class="btn" data-action="tools-refresh"${state.catalog.probing ? " disabled" : ""}>${state.catalog.probing ? '<span class="spinner"></span>' : icon("refresh")}${escape(t("toolsRefresh"))}</button></div>`;
      const line = (tool) => `<label data-name="${escape(`${tool.name} ${tool.description || ""}`.toLowerCase())}" title="${escape(tool.description || "")}"><input type="checkbox" data-tool-hook="tool" ${at} data-name-of="${escape(tool.name)}"${mine.has(tool.name) ? " checked" : ""}>` +
        `<span><code>${escape(tool.name)}</code><small>${escape((tool.description || "").split(/\n|(?<=\.)\s/)[0])}</small></span></label>`;
      return `<div class="hook-picker"><div class="hook-find"><input class="search-input" data-tool-hook="find" ${at} placeholder="${escape(t("toolSearch"))}" aria-label="${escape(t("toolSearch"))}" autocomplete="off">` +
        `<button class="link-button" data-action="hook-rule" ${at}>${escape(t("hookByRule"))}</button></div><div class="hook-tools">` +
        all.map((group) => `<fieldset><legend>${group.server ? icon("plug") : ""}${escape(group.title)}</legend><div>${group.tools.map(line).join("")}</div></fieldset>`).join("") + `</div></div>`;
    }
    function fitting(row) {
      const found = fits(row.match || ".*");
      if (!found) return `<span class="hook-bad">${icon("alert")}${escape(t("hookRuleBad"))}</span>`;
      if (!known().length) return "";
      return found.length ? escape(t("hookRuleFits")) + " " + found.slice(0, 6).map((name) => `<code>${escape(name)}</code>`).join(", ") + (found.length > 6 ? ` +${found.length - 6}` : "") : escape(t("hookRuleNone"));
    }
    /* What came of trying it, in plain words. */
    function tried(row) {
      const said = look(row).tried;
      if (!said) return "";
      const words = { goes: "hookTryGoes", denied: "hookTryDenied", ask: "hookTryAsk", changed: "hookTryChanged", quiet: "hookTryQuiet", told: "hookTryTold", failed: "hookTryFailed" };
      return `<div class="hook-tried ${said.kind === "failed" ? "bad" : ""}" role="status">${icon(said.kind === "failed" ? "alert" : "check")}<div><strong>${escape(t(words[said.kind]))}</strong>` +
        (said.text ? `<pre>${escape(said.text)}</pre>` : "") + `<small>${escape(t("hookTried").replace("{tool}", said.tool).replace("{seconds}", said.seconds.toLocaleString(state.settings.language || "en")))}</small></div></div>`;
    }

    // What the user does -------------------------------------------------------------------------------
    const root = () => document.querySelector("#settings-main");
    function capture() {
      for (const input of root()?.querySelectorAll("[data-tool-hook]") || []) {
        const row = rows()[Number(input.dataset.index)], key = input.dataset.toolHook;
        if (!row || !["event", "match", "command", "timeout", "enabled"].includes(key)) continue;
        row[key] = input.type === "checkbox" ? input.checked : key === "timeout" ? Number(input.value) || 30 : input.value;
      }
    }
    function again(work) {
      capture();
      work?.();
      redraw();
    }
    function choose(row, index, name, on) {
      const mine = chosen(row).filter((one) => one !== name);
      row.match = (on ? [...mine, name] : mine).join("|");
      const box = root().querySelector(`[data-hook-row="${index}"]`);
      box.querySelector(".hook-chips").innerHTML = chips(row, index);
      const tick = [...box.querySelectorAll("[data-name-of]")].find((one) => one.dataset.nameOf === name);
      if (tick) tick.checked = on;
    }
    function typed(target) {
      if (!target.dataset?.toolHook) return false; // every field of the app passes here
      const row = rows()[Number(target.dataset.index)];
      if (target.dataset.toolHook === "find") {
        const words = target.value.trim().toLowerCase();
        for (const group of target.closest(".hook-picker").querySelectorAll("fieldset")) {
          for (const line of group.querySelectorAll("label")) line.hidden = !line.dataset.name.includes(words);
          group.hidden = !group.querySelector("label:not([hidden])");
        }
        return true;
      }
      if (target.dataset.toolHook === "match" && row) {
        row.match = target.value;
        target.parentElement.querySelector(".hook-fits").innerHTML = fitting(row);
        return true;
      }
      return false;
    }
    function changed(target) {
      if (target.dataset?.toolHook !== "tool") return false;
      const index = Number(target.dataset.index);
      choose(rows()[index], index, target.dataset.nameOf, target.checked);
      return true;
    }
    function added(more) {
      again(() => rows().push({ id: "hook-" + Math.random().toString(36).slice(2, 10), event: "pre_tool_use", match: "", command: "", timeout: 30, enabled: true, ...more }));
      root().querySelector(".hook-row:last-child [data-tool-hook='command']")?.focus({ preventScroll: false });
    }
    async function handle(action, data) {
      if (!action.startsWith("hook-") || !state.settingsDraft) return false; // every button of the app passes here
      const index = Number(data.index), row = rows()[index];
      switch (action) {
        case "hook-add":
          added();
          return true;
        case "hook-ready":
          added({ event: "post_tool_use", match: "write_file|edit_file", command: READY[Number(data.number)][1], timeout: 120 });
          return true;
        case "hook-remove":
          again(() => looks.delete(rows().splice(index, 1)[0]?.id));
          return true;
        case "hook-pick":
          again(() => { look(row).open = !look(row).open; });
          root().querySelector(`[data-hook-row="${index}"] [data-tool-hook="find"]`)?.focus();
          return true;
        case "hook-drop":
          choose(row, index, data.name, false);
          return true;
        case "hook-rule":
          again(() => {
            const mine = look(row);
            mine.rule = !mine.rule;
            // Back to the list: the tools the pattern fitted stay chosen.
            if (!mine.rule && row.match && !PLAIN.test(row.match)) row.match = (fits(row.match) || []).join("|");
            mine.open = !mine.rule;
          });
          return true;
        case "hook-file": {
          const picked = await rpc("project_file", { ...projectArgs(), title: t("hookFileTitle") });
          if (!picked) return true;
          const path = picked.inside || picked.path, start = STARTS[path.split(".").pop().toLowerCase()];
          again(() => { row.command = `${start ? start + " " : ""}${/\s/.test(path) ? `"${path}"` : path}`; });
          return true;
        }
        case "hook-try": {
          capture();
          const mine = look(row);
          if (!row.command.trim()) {
            root().querySelector(`#hook-${index}-command`)?.focus();
            return true;
          }
          again(() => Object.assign(mine, { busy: true, tried: null }));
          try {
            mine.tried = await rpc("hook_try", { ...projectArgs(), row: { event: row.event, command: row.command, timeout: row.timeout }, tool: chosen(row)[0] || fits(row.match || ".*")?.[0] || "" });
          } catch (error) {
            toast(error.message, true);
          }
          mine.busy = false;
          if (root()?.querySelector("[data-hook-row]")) again();
          return true;
        }
        case "hook-copy":
          await rpc("copy", { text: t("hookProtocol") });
          toast(t("themeDocsCopied"));
          return true;
      }
      return false;
    }
    return { page, capture, typed, changed, handle };
  } };
})();
