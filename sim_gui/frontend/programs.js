/* Settings -> Bug bounty: the security programs (what may be tested, from where, how fast), their
   journal, and what holds where. The rules are the app's (sim_gui/services/program_desk.py): this page
   sends the text as it was typed and shows a mistake at its line. A list is a line for each address with
   an optional remark after "#". Its buttons act at once, like those of Webhooks and Proxies. */
window.ProgramsPage = (function programsPage() {
  "use strict";
  const PLATFORMS = { hackerone: "HackerOne", bugcrowd: "Bugcrowd", intigriti: "Intigriti", yeswehack: "YesWeHack" };
  const GROUPS = ["docs", "platforms", "packages", "code", "cdn", "signin", "dns"];
  const LISTS = ["targets", "exclusions", "helpers", "addresses"];
  const TABS = ["programs", "journal", "where"];
  const textOf = (rows) => (rows || []).map((row) => row.rule + (row.note ? "   # " + row.note : "")).join("\n");
  const rulesOf = (text) => String(text || "").split("\n").map((line) => line.split("#")[0].trim()).filter(Boolean);

  return { create(host) {
    const { state, rpc, t, escape, icon, toast, ask, plural, listed, openScheme, openTab, hasTab, stopRun } = host;
    const view = { data: null, loading: false, error: "", tab: "programs", draft: null, wrong: null, tried: null, tryText: "", tryId: "",
      allHelpers: false, machine: "", log: null, timer: 0 };
    const root = () => document.getElementById("bounty-root");
    const words = (key, values = {}) => Object.entries(values).reduce((text, [name, value]) => text.replaceAll(`{${name}}`, value), t(key));
    // `name` in a text is shown as code.
    const rich = (text) => escape(text).replace(/`([^`]+)`/g, "<code>$1</code>");
    const platform = (key) => PLATFORMS[key] || t("bountyPlatform_" + key);
    const program = (id) => (view.data?.programs || []).find((row) => row.id === id);
    const taking = ProgramImport.create({ rpc, t, escape, icon, toast, plural, listed, words, platform, select: (...given) => select(...given), clock: (at) => clock(at), reason: (wrong) => wrongWords(wrong) });

    /* The page ------------------------------------------------------------------------------------ */
    function page(indexing) {
      if (indexing) return `<p class="settings-description">${escape(t("bountyDescription"))}</p>` + ["bountyMode", "bountyTry", "bountyTake", "bountyTargets", "bountyExclusions",
        "bountyHelpers", "bountyFrom", "bountyAddresses", "bountyRate", "bountyAutomation", "bountyHeaders", "bountyForbidden", "bountyHide", "bountyJournal", "bountyWhere", "bountySchemes"]
        .map((key) => `<div class="setting-field"><label data-label>${escape(t(key))}</label></div>`).join("");
      if (!view.data && !view.loading) setTimeout(load, 0);
      setTimeout(wire, 0);
      return `<div id="bounty-root" class="bounty">${body()}</div>`;
    }
    // Settings opened again: the programs and the journal are asked again, a form left open goes.
    function reset() {
      Object.assign(view, { data: null, error: "", tab: "programs", draft: null, wrong: null, tried: null, tryText: "", tryId: "", allHelpers: false, log: null });
      taking.reset();
      clearInterval(view.timer);
    }
    async function load() {
      view.loading = true;
      try {
        view.data = await rpc("programs", {});
        view.error = "";
        view.next?.();
      } catch (error) {
        view.error = error.message;
      }
      view.next = null;
      view.loading = false;
      draw();
      follow();
    }
    /* A scheme that goes on shows its round while the page is open. */
    function follow() {
      clearInterval(view.timer);
      const live = () => (view.data?.programs || []).some((row) => row.schemes.some((scheme) => alive(scheme.run)));
      if (!live()) return;
      view.timer = setInterval(async () => {
        if (!root()) { clearInterval(view.timer); return; }
        const fresh = await rpc("programs", {}).catch(() => null);
        if (!fresh || !root()) return;
        view.data = fresh;
        const part = root().querySelector("#bounty-schemes");
        if (part && view.draft) part.innerHTML = schemeRows(view.draft.id);
        if (!live()) clearInterval(view.timer);
      }, 2000);
    }
    const alive = (run) => ["running", "waiting", "checking"].includes(run?.status);
    function draw(focus = "") {
      const node = root();
      if (!node) return;
      const held = focus || (node.contains(document.activeElement) ? document.activeElement.id : "");
      const main = document.getElementById("settings-main"), top = main?.scrollTop || 0;
      node.innerHTML = body();
      node.querySelectorAll("select").forEach(InlineSelect.attach);
      node.querySelectorAll("textarea[data-lines]").forEach(grow);
      node.querySelectorAll("textarea[data-grows]").forEach(growPlain);
      if (main) main.scrollTop = top;
      if (held) document.getElementById(held)?.focus({ preventScroll: !focus });
    }
    function body() {
      if (view.data && view.draft) return editor(view.draft);
      const about = `<p class="settings-description">${escape(t("bountyDescription"))}</p>`;
      if (!view.data) return about + (view.error ? `<div class="connection-result error">${escape(view.error)}</div>` : `<p class="settings-description">${escape(t("loading"))}</p>`);
      return about + broken() + mode() + tabs() + `<div role="tabpanel" id="bounty-panel" aria-labelledby="bounty-tab-${view.tab}">` +
        ({ programs: list, journal: journal, where: where })[view.tab]() + `</div>`;
    }
    const broken = () => !view.data.unreadable ? "" :
      `<div class="notice-block bounty-broken" role="alert"><strong>${escape(t("bountyUnreadable"))}</strong><small>${escape(view.data.unreadable)}</small>` +
      `<button class="btn" data-action="bounty-restore">${icon("restore")}${escape(t("bountyRestore"))}</button></div>`;
    const mode = () => `<label class="bounty-mode"><span><strong>${escape(t("bountyMode"))}</strong><small>${escape(t("bountyModeHelp"))}</small></span>` +
      `<input class="switch" type="checkbox" id="bounty-mode" data-bounty-mode${view.data.on ? " checked" : ""}></label>`;
    const tabs = () => `<div class="bounty-tabs" role="tablist" aria-label="${escape(t("bounty"))}">` + TABS.map((name) =>
      `<button role="tab" id="bounty-tab-${name}" aria-controls="bounty-panel" aria-selected="${view.tab === name}" tabindex="${view.tab === name ? 0 : -1}" data-action="bounty-tab" data-tab="${name}">` +
      `${escape(t({ programs: "bountyPrograms", journal: "bountyJournal", where: "bountyWhere" }[name]))}</button>`).join("") + `</div>`;

    /* The programs ----------------------------------------------------------------------------------- */
    function list() {
      const rows = view.data.programs;
      return (rows.length && !view.data.on ? `<p class="notice-block">${escape(t("bountyModeOff"))}</p>` : "") +
        `<div class="channel-list">${rows.map(row).join("") || `<div class="settings-empty">${escape(t("bountyEmpty"))}</div>`}</div>` +
        `<div class="channel-actions"><button class="btn primary" data-action="bounty-new" id="bounty-new">${icon("plus")}${escape(t("bountyAdd"))}</button></div>` +
        (rows.length ? tryPart() : "");
    }
    function row(item) {
      const count = (key, rows) => escape(plural(key, rows.length)).replace(/^\S+/, "<b>$&</b>");
      const facts = [count("bountyTargetsCount", item.targets), ...(item.exclusions.length ? [count("bountyExclusionsCount", item.exclusions)] : []),
        count("bountyHelpersCount", item.helpers), escape(words("bountyPace", { rate: item.rate }))].join(" · ");
      const from = listed([item.here && t("bountyHereShort"), ...item.machines.map((machine) => machine.name)]);
      return `<div class="channel-row bounty-row${item.enabled ? "" : " off"}"><span class="bounty-mark">${icon("target")}</span><div class="channel-main"><strong>${escape(item.name)}</strong>` +
        `<span class="channel-badge">${escape(platform(item.platform))}</span>` +
        (item.trouble ? `<small class="bounty-trouble">${icon("alert")}${escape(words("bountyTrouble", { reason: wrongWords(item.trouble) }))}</small>`
          : `<small>${item.enabled ? facts : escape(t("bountyOff"))}</small>`) +
        `<small class="bounty-places"><span>${icon("folder")}${escape(listed(item.folders))}</span><span>${icon("monitor")}${escape(from)}</span></small></div>` +
        `<div class="channel-buttons"><input class="switch" type="checkbox" data-bounty-switch="${escape(item.id)}" id="bounty-switch-${escape(item.id)}"${item.enabled ? " checked" : ""} aria-label="${escape(item.name)}">` +
        button("bounty-edit", item.id, "edit", "bountySetUp") + button("bounty-remove", item.id, "trash", "bountyRemove") + `</div></div>`;
    }
    const button = (action, id, ic, label) => `<button class="icon-button small" data-action="${action}" data-id="${escape(id)}" title="${escape(t(label))}" aria-label="${escape(t(label))}">${icon(ic)}</button>`;

    /* An address tried against the rules */
    function tryPart() {
      const chosen = program(view.tryId) || view.data.programs[0];
      return `<h4 class="settings-subheading">${icon("search")}${escape(t("bountyTry"))}<small>${escape(t("bountyTryHelp"))}</small></h4>` +
        `<div class="bounty-try"><input id="bounty-try" data-bounty-try value="${escape(view.tryText)}" placeholder="https://admin.example.com/login" spellcheck="false" aria-label="${escape(t("bountyTry"))}">` +
        select("bounty-try-program", "data-bounty-try-program", view.data.programs.map((item) => [item.id, item.name]), chosen.id, t("bountyPrograms")) +
        `<button class="btn" data-action="bounty-try">${escape(t("bountyTryButton"))}</button></div><div id="bounty-verdict" role="status">${verdict()}</div>`;
    }
    const VERDICTS = { target: "yes", helper: "read", own: "yes" };
    function verdict() {
      const told = view.tried;
      if (!told) return "";
      const kind = VERDICTS[told.kind] || "no";
      const reason = words("bountyTried_" + told.kind, { rule: "`" + told.rule + "`", detail: "`" + told.detail + "`" }) + (told.over ? " " + words("bountyTriedOver", { rule: "`" + told.over + "`" }) : "");
      return `<div class="bounty-verdict ${kind}">${icon(kind === "no" ? "close" : "check")}<span><strong>${escape(t("bountyVerdict_" + kind))}</strong> ${rich(reason)}</span></div>`;
    }
    function select(id, attribute, options, value, label) {
      return `<select id="${id}" ${attribute}${label ? ` aria-label="${escape(label)}"` : ""}>` +
        options.map(([key, text]) => `<option value="${escape(key)}"${key === value ? " selected" : ""}>${escape(text)}</option>`).join("") + `</select>`;
    }

    /* One program -------------------------------------------------------------------------------------- */
    const KEPT = ["id", "name", "platform", "link", "user_agent", "rate", "burst", "parallel", "automation", "forbidden", "safe_harbor", "disclosure", "contacts", "proxy", "here", "hide_targets"];
    function draftOf(item) {
      const draft = Object.fromEntries(KEPT.map((key) => [key, item[key]]));
      LISTS.forEach((key) => { draft[key] = textOf(item[key]); });
      draft.headers = (item.headers || []).map((one) => `${one.name}: ${one.value}`).join("\n");
      return { ...draft, folders: [...item.folders], machines: item.machines.map((one) => ({ ...one })), enable: false };
    }
    function editor(draft) {
      const item = program(draft.id);
      return `<button class="bounty-back" data-action="bounty-back">${icon("arrow-left")}${escape(t("bountyAll"))}</button>` +
        `<div class="bounty-title"><span class="bounty-mark">${icon("target")}</span><h3 id="bounty-heading" tabindex="-1">${escape(item ? item.name : t("bountyNew"))}</h3>` +
        `<input class="switch" type="checkbox" id="bounty-on" ${item ? `data-bounty-switch="${escape(item.id)}"` : 'data-bounty-field="enable"'}` +
        `${(item ? item.enabled : draft.enable) ? " checked" : ""} aria-label="${escape(t("channelEnabled"))}"></div>` +
        (item?.trouble ? `<p class="notice-block" role="alert">${escape(words("bountyTrouble", { reason: wrongWords(item.trouble) }))}</p>` : "") +
        `<div class="bounty-two">${line("name", t("channelName"), draft.name, 'maxlength="120"')}` +
        field("platform", t("bountyPlatform"), select("bounty-platform", 'data-bounty-field="platform"', [...Object.keys(PLATFORMS), "own", "contract"].map((key) => [key, platform(key)]), draft.platform)) + `</div>` +
        line("link", t("bountyLink"), draft.link, 'type="url" placeholder="https://hackerone.com/example" spellcheck="false"') + folders(draft) +
        `<div class="bounty-head">${heading("target", "bountyMay")}${taking.opener()}</div>` + taking.panel(draft) +
        lines("targets", draft, 4, { aside: "count", help: "bountyTargetsHelp", placeholder: "example.com\n*.example.com   # …\n203.0.113.0/24" }) +
        lines("exclusions", draft, 2, { aside: "bountyExclusionsAside", help: "bountyExclusionsHelp", placeholder: "admin.example.com" }) + helpers(draft) +
        heading("monitor", "bountyFrom", "bountyFromAside") + machines(draft) +
        lines("addresses", draft, 2, { aside: "bountyAddressesAside", help: "bountyAddressesHelp", placeholder: "198.51.100.23   # …" }) +
        heading("activity", "bountyHow") +
        `<div class="bounty-three">${number("rate", draft, 'min="0.01" max="1000" step="any"')}${number("burst", draft, 'min="1" max="1000"')}${number("parallel", draft, 'min="1" max="100"')}</div>` +
        `<div class="bounty-two">` +
        field("automation", t("bountyAutomation"), select("bounty-automation", 'data-bounty-field="automation"', ["unknown", "allowed", "forbidden"].map((key) => [key, t("bountyAutomation_" + key)]), draft.automation),
          t("bountyAutomationHelp_" + draft.automation)) +
        field("proxy", t("bountyProxy"), select("bounty-proxy", 'data-bounty-field="proxy"', [["", t("bountyProxyUsual")], ["direct", t("bountyProxyDirect")],
          ...view.data.proxies.map((one) => [one.id, one.name])], draft.proxy), t("bountyProxyHelp")) + `</div>` +
        `<div class="bounty-two">` + area("headers", t("bountyHeaders"), draft.headers, 'rows="3" data-grows spellcheck="false" placeholder="X-Bug-Bounty: my-handle"', { help: t("bountyHeadersHelp") }) +
        area("user_agent", "User-Agent", draft.user_agent, 'rows="3" spellcheck="false" placeholder="Mozilla/5.0 (Windows NT 10.0; Win64; x64) … my-handle (bug bounty)"', { help: t("bountyAgentHelp") }) + `</div>` +
        area("forbidden", t("bountyForbidden"), draft.forbidden, `rows="4" placeholder="${escape(t("bountyForbiddenPlaceholder"))}"`, { aside: t("bountyForbiddenAside") }) +
        `<label class="bounty-mode"><span><strong>${escape(t("bountyHide"))}</strong><small>${escape(t("bountyHideHelp"))}</small></span><input class="switch" type="checkbox" id="bounty-hide" data-bounty-field="hide_targets"${draft.hide_targets ? " checked" : ""}></label>` +
        `<details class="scheme-optional bounty-more"${draft.contacts || draft.safe_harbor !== "unknown" || draft.disclosure !== "unknown" ? " open" : ""}><summary>${icon("info")}${escape(t("bountyMore"))}<small>${escape(t("bountyMoreHelp"))}</small></summary>` +
        `<div class="bounty-two">` + ["safe_harbor", "disclosure"].map((key) => field(key, t("bounty_" + key), select("bounty-" + key, `data-bounty-field="${key}"`,
          ({ safe_harbor: ["unknown", "full", "partial", "none"], disclosure: ["unknown", "coordinated", "discretionary", "forbidden"] })[key].map((name) => [name, t(`bounty_${key}_${name}`)]), draft[key]))).join("") +
        `</div>${area("contacts", t("bountyContacts"), draft.contacts, 'rows="2" spellcheck="false" placeholder="security@example.com"')}</details>` +
        (item ? `<section class="bounty-schemes">${heading("layers", "bountySchemes", "bountySchemesAside")}<div id="bounty-schemes">${schemeRows(item.id)}</div>${readyRows()}</section>` : "") +
        `<div class="channel-actions bounty-save"><button class="btn primary" data-action="bounty-save" id="bounty-save">${escape(t("bountySave"))}</button>` +
        `<button class="btn" data-action="bounty-cancel">${escape(t("cancel"))}</button><span class="connection-result error" id="bounty-problem" role="alert">${view.wrong && !view.wrong.where ? escape(wrongWords(view.wrong)) : ""}</span></div>`;
    }
    const heading = (ic, label, aside) => `<h4 class="settings-subheading">${icon(ic)}${escape(t(label))}${aside ? `<small>${escape(t(aside))}</small>` : ""}</h4>`;
    /* A field with its label, a word beside that, its help and its mistake: read together. */
    function field(key, label, input, help = "", aside = "") {
      const wrong = view.wrong?.where === key ? view.wrong : null;
      // Three parts whatever there is to say: fields side by side keep them in line, and are of one height.
      return `<div class="setting-field${wrong ? " wrong" : ""}">${label ? `<label for="bounty-${key}"><span data-label>${escape(label)}</span>${aside ? `<em>${escape(aside)}</em>` : ""}</label>` : ""}${input}<div>` +
        (wrong ? `<small class="bounty-wrong" id="bounty-${key}-wrong" role="alert">${icon("alert")}${escape((wrong.line && wrong.text ? words("bountyLine", { line: wrong.line }) + " " : "") + wrongWords(wrong))}</small>` : "") +
        (help ? `<small id="bounty-${key}-help">${rich(help)}</small>` : "") + `</div></div>`;
    }
    const told = (key, help) => `aria-describedby="${[view.wrong?.where === key ? `bounty-${key}-wrong` : "", help ? `bounty-${key}-help` : ""].filter(Boolean).join(" ")}"${view.wrong?.where === key ? ' aria-invalid="true"' : ""}`;
    const line = (key, label, value, more = "") => field(key, label, `<input id="bounty-${key}" data-bounty-field="${key}" value="${escape(value || "")}" ${more} ${told(key)}>`);
    const number = (key, draft, more) => field(key, t({ rate: "bountyRate", burst: "bountyBurst", parallel: "bountyParallel" }[key]), `<input id="bounty-${key}" type="number" data-bounty-field="${key}" value="${escape(draft[key])}" ${more} ${told(key)}>`);
    const area = (key, label, value, more, { help = "", aside = "" } = {}) =>
      field(key, label, `<textarea id="bounty-${key}" data-bounty-field="${key}" ${more} ${told(key, help)}>${escape(value || "")}</textarea>`, help, aside);
    /* A list with its lines numbered, since a mistake is told by the line. */
    function lines(key, draft, least, { help = "", aside = "", placeholder = "", before = "" } = {}) {
      const label = t({ targets: "bountyTargets", exclusions: "bountyExclusions", helpers: "bountyHelpers", addresses: "bountyAddresses" }[key]);
      return field(key, label, `${before}<div class="bounty-lines"><div class="bounty-numbers" aria-hidden="true"></div><textarea id="bounty-${key}" data-bounty-field="${key}" data-lines="${least}" wrap="off" spellcheck="false" ` +
        `placeholder="${escape(placeholder)}" ${told(key, help)}>${escape(draft[key])}</textarea></div>`, help ? t(help) : "", aside === "count" ? plural("bountyLinesCount", rulesOf(draft[key]).length) : aside ? t(aside) : "");
    }
    const MOST_LINES = 14;
    // The headers grow with their lines, and the field beside them keeps up (programs.css).
    function growPlain(node) {
      node.rows = Math.min(10, Math.max(3, node.value.split("\n").length));
    }
    function grow(node) {
      const count = Math.max(Number(node.dataset.lines), node.value.split("\n").length);
      node.rows = Math.min(MOST_LINES, count);
      node.previousElementSibling.textContent = Array.from({ length: count }, (_, index) => index + 1).join("\n");
      node.previousElementSibling.scrollTop = node.scrollTop;
      if (node.id === "bounty-targets") node.closest(".setting-field").querySelector("label em").textContent = plural("bountyLinesCount", rulesOf(node.value).length);
    }
    function folders(draft) {
      return field("folders", t("bountyFolders"), `<div class="bounty-chips" id="bounty-folders" role="group" aria-label="${escape(t("bountyFolders"))}">` +
        draft.folders.map((path, index) => `<span class="bounty-chip">${icon("folder")}<bdi>${escape(path)}</bdi><button data-action="bounty-folder-remove" data-index="${index}" aria-label="${escape(t("bountyFolderRemove") + ": " + path)}">${icon("close")}</button></span>`).join("") +
        `<button class="bounty-chip add" data-action="bounty-folder" id="bounty-folder">${icon("plus")}${escape(t("bountyFolderAdd"))}</button></div>`, t("bountyFoldersHelp"));
    }
    /* The ready helpers by groups, each on or off as a whole; the list itself opens to be read and changed. */
    function helpers(draft) {
      const there = new Set(rulesOf(draft.helpers)), ready = view.data.helpers;
      const own = [...there].filter((rule) => !ready.some((one) => one.rule === rule)).length;
      const chips = GROUPS.map((name) => {
        const rules = ready.filter((one) => one.group === name), on = rules.filter((one) => there.has(one.rule)).length;
        const pressed = on === rules.length ? "true" : on ? "mixed" : "false";
        return `<button class="bounty-chip${on ? " on" : ""}" id="bounty-group-${name}" data-action="bounty-group" data-group="${name}" aria-pressed="${pressed}">${icon(on ? "check" : "plus")}${escape(t("bountyGroup_" + name))} <em>${on && on < rules.length ? `${on}/${rules.length}` : rules.length}</em></button>`;
      }).join("");
      const whole = view.allHelpers || view.wrong?.where === "helpers";
      const open = `<button class="bounty-chip" data-action="bounty-helpers-all" id="bounty-helpers-all" aria-expanded="${whole}">${icon(whole ? "chevron-down" : "edit")}${escape(t("bountyHelpersAll"))}${own ? ` <em>+${own}</em>` : ""}</button>`;
      const group = `<div class="bounty-chips" role="group" aria-label="${escape(t("bountyHelpers"))}">${chips}${open}</div>`;
      if (!whole) return field("helpers-groups", t("bountyHelpers"), group, t("bountyHelpersHelp"), t("bountyHelpersAside"));
      return lines("helpers", draft, 6, { help: "bountyHelpersHelp", aside: "bountyHelpersAside", before: group });
    }
    /* Where the work goes from: this computer, and the user's other machines by the names the agent calls them. */
    function machines(draft) {
      const known = view.data.machines, here = view.data.here;
      const same = (one, other) => (one.id && other.id ? one.id === other.id : one.name.toLowerCase() === other.name.toLowerCase());
      const chosen = (one) => draft.machines.some((mine) => same(mine, one));
      const rows = [...known, ...draft.machines.filter((mine) => !known.some((one) => same(one, mine)))];
      const box = (attribute, on, name, system, online) => `<label class="bounty-machine"><input type="checkbox" ${attribute}${on ? " checked" : ""}><strong>${escape(name)}</strong><span>${escape(system || "")}</span>` +
        (online === undefined ? "" : `<em class="${online ? "on" : ""}"><i></i>${escape(t(online ? "bountyOnline" : "bountyOffline"))}</em>`) + `</label>`;
      return field("here", "", `<div class="bounty-machines" role="group" aria-label="${escape(t("bountyFrom"))}">` +
        box('data-bounty-field="here" id="bounty-here"', draft.here, t("bountyHere"), here.system, true) +
        rows.map((one) => box(`data-bounty-machine="${escape(one.name)}" data-id="${escape(one.id || "")}"`, chosen(one), one.name, one.system, one.online)).join("") + `</div>` +
        (hasTab("devices") ? `<div class="channel-actions"><button class="btn" data-action="bounty-devices">${icon("plus")}${escape(t("bountyMachineAdd"))}</button></div>`
          : `<div class="bounty-machine-add"><input id="bounty-machine" data-bounty-machine-name value="${escape(view.machine)}" maxlength="40" spellcheck="false" placeholder="${escape(t("bountyMachineName"))}" aria-label="${escape(t("bountyMachineName"))}">` +
            `<button class="btn" data-action="bounty-machine-add">${icon("plus")}${escape(t("bountyMachineAdd"))}</button></div>`), hasTab("devices") ? "" : t("bountyMachineHelp"));
    }

    /* The schemes that work in the program's folders */
    function schemeRows(id) {
      const rows = program(id)?.schemes || [];
      if (!rows.length) return `<div class="settings-empty">${escape(t("bountySchemesEmpty"))}</div>`;
      return `<div class="bounty-frame">${rows.map((scheme) => {
        const run = scheme.run, going = alive(run), kind = scheme.team ? "team" : scheme.loop.length ? "loop" : "chain";
        const round = going && kind === "loop" && run.loop ? " · " + (run.loop.rounds ? words("bountyRoundOf", { number: run.loop.round, rounds: run.loop.rounds }) : words("schemeLoopRound", { number: run.loop.round })) : "";
        const status = !run ? "" : `<em class="${going ? "on" : ""}">${icon(going ? "refresh" : run.status === "done" ? "check" : "stop")}${escape(t("schemeRunStatus_" + (run.waits ? "waiting" : run.status)) + round)}</em>`;
        return `<div class="bounty-scheme"><div><strong>${escape(scheme.name)}</strong><span class="channel-badge">${escape(t("bountyKind_" + kind))}</span>${status}${flow(scheme)}</div>` +
          `<span class="bounty-acts">${going ? `<button class="btn bounty-stop" data-action="bounty-scheme-stop" data-run="${escape(run.id)}">${icon("stop")}${escape(t("schemeStop"))}</button>` : ""}` +
          `<button class="btn" data-action="bounty-scheme-open" data-id="${escape(scheme.id)}">${escape(t("bountyOpen"))}</button></span></div>`;
      }).join("")}</div>`;
    }
    /* The ready schemes, made in the program's folder with a press. */
    const readyRows = () => `<p class="bounty-sub">${escape(t("bountyReady"))}</p><div class="bounty-frame bounty-ready">` + SchemeProgram.READY.map((kind) =>
      `<div class="bounty-scheme"><div><strong>${escape(t("bountyReady_" + kind))}</strong><small>${escape(t("bountyReadyHelp_" + kind))}</small>${flow(SchemeProgram.readyFlow(kind, t))}</div>` +
      `<span class="bounty-acts"><button class="btn" data-action="bounty-ready" data-kind="${kind}" aria-label="${escape(t("bountyReadyMake") + ": " + t("bountyReady_" + kind))}">${icon("plus")}${escape(t("bountyReadyMake"))}</button></span></div>`).join("") + `</div>`;
    /* A scheme in one line: its blocks, and those it goes round in, framed. */
    function flow(scheme) {
      const step = (name) => `<span>${escape(name)}</span>`, first = scheme.loop[0], parts = [];
      for (const name of scheme.flow.slice(0, 8)) {
        if (!scheme.loop.includes(name)) parts.push(step(name));
        else if (name === first) parts.push(`<b>${scheme.loop.slice(0, 5).map(step).join(icon("refresh"))}</b>`);
      }
      return `<span class="bounty-flow">${parts.join(scheme.team ? "" : icon("arrow-right"))}${scheme.flow.length > 8 ? "…" : ""}</span>`;
    }

    /* The journal --------------------------------------------------------------------------------------------- */
    function journal() {
      const rows = view.data.programs;
      if (!rows.length) return `<div class="settings-empty">${escape(t("bountyEmpty"))}</div>`;
      const log = view.log ||= { id: rows[0].id, chat: "", run: "", round: "", only: "", text: "", rows: null, more: false, about: null };
      if (!log.rows && !log.loading) setTimeout(() => read(), 0);
      const about = log.about || { chats: [], runs: [] }, run = about.runs.find((one) => one.id === log.run);
      const whose = [["", t("bountyAllChats")], ...about.runs.map((one) => ["run:" + one.id, `${one.scheme} · ${one.id.slice(0, 4)}`]), ...about.chats.map((one) => ["chat:" + one.id, one.title || t("untitled")])];
      return `<div class="bounty-filters">` + (rows.length > 1 ? select("bounty-log-program", 'data-bounty-log="id"', rows.map((one) => [one.id, one.name]), log.id, t("bountyPrograms")) : "") +
        select("bounty-log-whose", 'data-bounty-log="whose"', whose, log.run ? "run:" + log.run : log.chat ? "chat:" + log.chat : "", t("bountyAllChats")) +
        (run && run.rounds > 1 ? select("bounty-log-round", 'data-bounty-log="round"', [["", t("bountyAllRounds")], ...Array.from({ length: run.rounds }, (_, index) => [String(index + 1), words("schemeLoopRound", { number: index + 1 })])], String(log.round), t("bountyAllRounds")) : "") +
        select("bounty-log-only", 'data-bounty-log="only"', [["", t("bountyAllLines")], ["refused", t("bountyOnlyRefused")], ["asked", t("bountyOnlyAsked")]], log.only, t("bountyAllLines")) +
        `<input type="search" id="bounty-log-text" data-bounty-log="text" value="${escape(log.text)}" placeholder="${escape(t("bountyJournalFind"))}" aria-label="${escape(t("bountyJournalFind"))}"></div>` +
        `<div id="bounty-log">${table(log)}</div>` + foot(log);
    }
    function table(log) {
      if (!log.rows) return `<p class="settings-description">${escape(log.error || t("loading"))}</p>`;
      if (!log.rows.length) return `<div class="settings-empty">${escape(t(log.chat || log.run || log.only || log.text ? "bountyNothingFound" : "bountyJournalEmpty"))}</div>`;
      const head = ["bountyTime", "bountyWho", "bountyPlace", "bountyTarget", "bountyResult"].map((key) => `<th scope="col" role="columnheader">${escape(t(key))}</th>`).join("");
      // A narrow window lays each line out as a card, which takes a table's meaning away: the roles keep it.
      return `<div class="bounty-frame bounty-scroll"><table class="bounty-table log" role="table"><thead role="rowgroup"><tr role="row">${head}</tr></thead><tbody role="rowgroup">${log.rows.map(logRow).join("")}</tbody></table></div>` +
        (log.more ? `<div class="channel-actions"><button class="btn" data-action="bounty-log-more">${escape(t("bountyMoreLines"))}</button></div>` : "");
    }
    const clock = (at) => {
      const time = new Date(at), today = new Date().toDateString() === time.toDateString(), language = state.settings.language || "en";
      return time.toLocaleString(language, { ...(today ? {} : { day: "2-digit", month: "2-digit" }), hour: "2-digit", minute: "2-digit", second: "2-digit" });
    };
    // "scheme: Check, subagent: Scout" as the reader says it.
    function who(text) {
      const parts = String(text || "").split(", ").map((part) => part.startsWith("scheme: ") ? part.slice(8) : part.startsWith("subagent: ") ? words("bountySubagent", { name: part.slice(10) })
        : part === "agent" ? t("bountyAgent") : part);
      return listed(parts) || "—";
    }
    const REFUSALS = new Set(["excluded", "part", "here", "machine", "automation", "proxy", "errors", "wait", "redirect", "browser", "blocked", "inner", "unclear", "unreadable", "helper", "closed"]);
    const RESULTS = { "the user allowed it": "allowed", "the user refused": "declined", "allowed earlier": "earlier", connected: "connected", "in a tunnel": "tunnel", "no connection seen": "unseen", "no answer": "silent" };
    function result(item) {
      if (item.result === "refused") return t("bountyRefused_" + (REFUSALS.has(item.note) ? item.note : "outside"));
      return RESULTS[item.result] ? t("bountyResult_" + RESULTS[item.result]) : item.result || "—";
    }
    function logRow(item) {
      const refused = item.result === "refused" || item.result === "the user refused";
      const note = item.note && item.result !== "refused" && item.note !== "errors" ? item.note + ": " : "";
      return `<tr role="row" class="${refused ? "refused" : ""}"><td role="cell" class="when"><time datetime="${escape(item.at)}">${escape(clock(item.at))}</time></td>` +
        `<td role="cell" class="who" title="${escape(item.title || "")}">${escape(who(item.who))}<small>${escape([item.scheme ? words("schemeLoopRound", { number: item.round || 1 }) : "", item.tool].filter(Boolean).join(" · "))}</small></td>` +
        `<td role="cell" class="from">${item.machine ? `<span>${icon("monitor")}${escape(item.machine)}</span>` : escape(t("bountyHereShort"))}</td>` +
        `<td role="cell" class="where"><bdi dir="ltr">${item.method && item.method !== "CONNECT" ? `<i>${escape(item.method)}</i> ` : ""}${escape(note + (item.target || "—")).replace(/([^/:&;])\/(?=\w)/g, "$1/<wbr>")}</bdi></td>` +
        `<td role="cell" class="result"><span title="${escape(item.rule || "")}">${refused ? icon("close") : ""}${escape(result(item))}</span></td></tr>`;
    }
    function foot(log) {
      const check = log.about?.check;
      return `<div class="bounty-foot">${!check ? "<span></span>" : check.ok ? `${icon("check")}<span>${escape(plural("bountyLinesCount", check.lines) + ". " + t("bountyChainOk"))}</span>`
        : `<strong role="alert">${icon("alert")}${escape(words("bountyChainBroken", { line: check.line }))}</strong>`}` +
        ["csv", "jsonl"].map((kind) => `<button class="btn" data-action="bounty-log-export" data-kind="${kind}" aria-label="${escape(t("bountyExport") + ": " + kind.toUpperCase())}">${icon("export")}${kind.toUpperCase()}</button>`).join("") + `</div>`;
    }
    async function read(more = false) {
      const log = view.log, turn = log.turn = (log.turn || 0) + 1;
      log.loading = true;
      try {
        const asked = { id: log.id, chat: log.chat, run: log.run, round: log.round, only: log.only, text: log.text };
        const answer = await rpc("program_journal", { ...asked, ...(more ? { before: log.rows.at(-1).n } : {}) });
        if (log.turn !== turn) return;
        log.rows = more ? [...log.rows, ...answer.rows] : answer.rows;
        log.more = answer.more;
        log.error = "";
      } catch (error) {
        Object.assign(log, { rows: null, error: error.message });
      }
      log.loading = false;
      const node = document.getElementById("bounty-log");
      if (node && view.log === log) node.innerHTML = table(log);
      if (log.about) return;
      log.about = await rpc("program_journal_about", { id: log.id }).catch(() => null);
      if (log.about && view.log === log && view.tab === "journal" && !view.draft) draw();
    }

    /* What holds where: the honest table */
    function where() {
      const yes = (key) => `<span class="yes">${icon("check")}${escape(t(key))}</span>`, asks = (key) => `<span class="asks">${icon("shield")}${escape(t(key))}</span>`, no = (key) => `<span class="none">${escape(t(key))}</span>`;
      const none = no("bountyHolds_no"), http = no("bountyHolds_http");
      const rows = [["network", yes("bountyHolds_yes"), yes("bountyHolds_yes"), yes("bountyHolds_each"), yes("bountyHolds_yes")],
        ["browser", yes("bountyHolds_yes"), http, yes("bountyHolds_connections"), http], ["commands", yes("bountyHolds_yes"), http, yes("bountyHolds_connections"), http],
        ["past", asks("bountyHolds_asks"), none, none, none], ["machines", asks("bountyHolds_text"), none, none, none], ["outer", asks("bountyHolds_call"), none, none, none]];
      return `<div class="bounty-frame bounty-scroll"><table class="bounty-table holds"><thead><tr><td></td>${["address", "page", "pace", "headers"].map((key) => `<th scope="col">${escape(t("bountyHolds_" + key))}</th>`).join("")}</tr></thead><tbody>` +
        rows.map(([key, ...cells]) => `<tr><th scope="row">${escape(t("bountyThrough_" + key))}</th>${cells.map((cell) => `<td>${cell}</td>`).join("")}</tr>`).join("") + `</tbody></table></div>` +
        ["bountyHoldsMachines", "bountyHoldsNone", "bountyHoldsOwner"].map((key) => `<p class="settings-description">${escape(t(key))}</p>`).join("");
    }

    /* Mistakes and questions ------------------------------------------------------------------------------------- */
    function wrongWords(wrong) {
      const key = "bountyError_" + wrong.key, text = t(key);
      return (text === key ? wrong.key : text) + (wrong.text ? ` ${wrong.text}` : "");
    }
    /* A question with more than one way on: what was chosen, or "" */
    function choose({ title, text, options }) {
      return new Promise((resolve) => {
        const box = document.createElement("div");
        box.className = "settings-confirm";
        box.setAttribute("role", "alertdialog");
        box.setAttribute("aria-modal", "true");
        box.setAttribute("aria-labelledby", "bounty-choose");
        box.innerHTML = `<div class="settings-confirm-box"><h3 id="bounty-choose">${escape(title)}</h3><p>${escape(text)}</p><div class="settings-confirm-actions"><button class="btn" data-choice="">${escape(t("cancel"))}</button>` +
          options.map(([key, label, kind]) => `<button class="btn ${kind || ""}" data-choice="${key}">${escape(label)}</button>`).join("") + `</div></div>`;
        // The window's own Escape answers an open question through this.
        box.answer = (value) => { box.remove(); resolve(typeof value === "string" ? value : ""); };
        box.addEventListener("click", (event) => {
          const choice = event.target.closest("[data-choice]");
          if (choice) box.answer(choice.dataset.choice);
        });
        document.querySelector(".settings-modal").append(box);
        box.querySelector("[data-choice]").focus();
      });
    }
    /* A change of the programs: asked what must be asked, and tried again with the answer. */
    async function change(method, args) {
      const answer = await rpc(method, args);
      const problem = answer.problem;
      if (!problem) {
        view.data = answer;
        return answer;
      }
      if (problem.key === "programConfirm") {
        const name = program(args.id)?.name || "";
        if (!await ask({ title: words("bountyConfirm", { name }), text: t("bountyConfirmText"), yes: t("bountyConfirmYes"), danger: false })) return null;
        return change(method, { ...args, confirmed: true });
      }
      if (problem.key === "programOffBusy") {
        const way = await choose({ title: t("bountyOffBusy"), text: words("bountyOffBusyText", { chats: listed(problem.titles.map((title) => title || t("untitled"))) }),
          options: [["keep", t("bountyOffKeep")], ["stop", t("bountyOffStop"), "danger"]] });
        return way ? change(method, { ...args, running: way }) : null;
      }
      if (problem.key === "programChatsBusy") {
        toast(words("bountyError_programChatsBusy", { chats: listed(problem.titles.map((title) => title || t("untitled"))) }), true);
        return null;
      }
      if (method !== "program_save") toast(wrongWords(problem), true);
      return answer;
    }
    const entryOf = (draft) => Object.fromEntries([...KEPT, ...LISTS, "headers", "folders", "machines"].map((key) => [key, draft[key]]));
    // A program in its form with something typed that is not kept yet: Settings asks before it closes.
    const unsaved = () => !!view.draft && JSON.stringify(entryOf(view.draft)) !== view.began;
    function edit(draft) {
      Object.assign(view, { draft, began: JSON.stringify(entryOf(draft)), wrong: null, allHelpers: false, machine: "" });
      taking.reset();
    }
    /* Kept; false when there is a mistake, shown at its place. */
    async function save() {
      const draft = view.draft, fresh = !draft.id;
      const answer = await change("program_save", { entry: entryOf(draft) });
      if (!answer) return false;
      if (answer.problem) {
        const spot = { programNoName: "name", programBadLink: "link", programNoFolder: "folders", programFolderTaken: "folders", programNoTargets: "targets", programNowhere: "here", programBadNumber: "rate" }[answer.problem.key];
        view.wrong = { ...answer.problem, where: answer.problem.where || spot || "" };
        draw();
        point(view.wrong);
        return false;
      }
      view.wrong = null;
      toast(t("bountySaved"));
      const enable = fresh && draft.enable;
      view.draft = null;
      if (enable) {
        if (!view.data.on) await change("program_mode", { on: true });
        await change("program_switch", { id: answer.saved, on: true });
      }
      draw(`bounty-switch-${answer.saved}`);
      return true;
    }
    // The field with the mistake in view, its line chosen.
    function point(wrong) {
      const node = document.getElementById(`bounty-${wrong.where}`) || document.getElementById("bounty-problem");
      node?.scrollIntoView({ block: "center" });
      if (!node?.focus) return;
      node.focus({ preventScroll: true });
      if (!wrong.line || !("selectionStart" in node)) return;
      const before = node.value.split("\n").slice(0, wrong.line - 1).join("\n").length + (wrong.line > 1 ? 1 : 0);
      node.setSelectionRange(before, before + (node.value.split("\n")[wrong.line - 1] || "").length);
    }

    /* What is typed and pressed -------------------------------------------------------------------------------------- */
    function wire() {
      const node = root();
      if (!node || node.wired) return;
      node.wired = true;
      node.querySelectorAll("select").forEach(InlineSelect.attach);
      node.querySelectorAll("textarea[data-lines]").forEach(grow);
      node.querySelectorAll("textarea[data-grows]").forEach(growPlain);
      node.addEventListener("scroll", (event) => { if (event.target.matches?.("textarea[data-lines]")) event.target.previousElementSibling.scrollTop = event.target.scrollTop; }, true);
      node.addEventListener("input", (event) => {
        const target = event.target, data = target.dataset;
        if (data.bountyField && view.draft && target.type !== "checkbox") view.draft[data.bountyField] = target.value;
        if (data.take) taking.changed(target);
        if (data.lines) grow(target);
        if ("grows" in data) growPlain(target);
        if ("bountyTry" in data) view.tryText = target.value;
        if ("bountyMachineName" in data) view.machine = target.value;
        if (data.bountyLog === "text") {
          view.log.text = target.value;
          clearTimeout(view.log.wait);
          view.log.wait = setTimeout(() => read(), 300);
        }
      });
      node.addEventListener("change", changed);
      node.addEventListener("keydown", (event) => {
        if (event.key === "Enter" && event.target.id === "bounty-try") { event.preventDefault(); handle("bounty-try", {}); }
        if (event.key === "Enter" && event.target.id === "bounty-machine") { event.preventDefault(); handle("bounty-machine-add", {}); }
        if (event.key === "Enter" && event.target.id === "bounty-take-name") { event.preventDefault(); handle("bounty-take-find", {}); }
        // The tabs by the arrows, as a list of tabs is.
        if (event.target.getAttribute("role") === "tab" && ["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) {
          event.preventDefault();
          const mirrored = getComputedStyle(node).direction === "rtl", at = TABS.indexOf(view.tab), step = (event.key === "ArrowRight") !== mirrored ? 1 : -1;
          view.tab = event.key === "Home" ? TABS[0] : event.key === "End" ? TABS.at(-1) : TABS[(at + step + TABS.length) % TABS.length];
          draw(`bounty-tab-${view.tab}`);
        }
      });
    }
    async function changed(event) {
      const target = event.target, data = target.dataset;
      taking.changed(target);
      try {
        if ("bountyMode" in data) {
          await change("program_mode", { on: target.checked });
          draw("bounty-mode");
        } else if (data.bountySwitch) {
          await change("program_switch", { id: data.bountySwitch, on: target.checked });
          draw(target.id);
        } else if (data.bountyMachine) {
          const one = { id: data.id, name: data.bountyMachine }, others = view.draft.machines.filter((mine) => mine.name !== one.name);
          view.draft.machines = target.checked ? [...others, one] : others;
        } else if (data.bountyLog) {
          const log = view.log;
          if (data.bountyLog === "text") return;
          if (data.bountyLog === "id") view.log = { ...log, id: target.value, chat: "", run: "", round: "", about: null, rows: null };
          else if (data.bountyLog === "whose") {
            const [kind, id] = target.value.split(":");
            Object.assign(log, { chat: kind === "chat" ? id : "", run: kind === "run" ? id : "", round: "" });
          } else log[data.bountyLog] = target.value;
          draw(target.id);
          read();
        } else if ("bountyTryProgram" in data) {
          view.tryId = target.value;
          view.tried = null;
          draw(target.id);
        } else if (data.bountyField && view.draft && (target.type === "checkbox" || target.tagName === "SELECT")) {
          view.draft[data.bountyField] = target.type === "checkbox" ? target.checked : target.value;
          if (data.bountyField === "automation") draw(target.id);
        }
      } catch (error) {
        toast(error.message, true);
        draw();
      }
    }
    async function handle(action, data) {
      if (!action.startsWith("bounty-")) return false;
      const draft = view.draft;
      try {
        if (action.startsWith("bounty-take") && await taking.handle(action, data, draft, draw)) return true;
        switch (action) {
          case "bounty-tab":
            view.tab = data.tab;
            if (view.tab === "journal") view.log = null;
            draw(`bounty-tab-${view.tab}`);
            break;
          case "bounty-new":
          case "bounty-edit":
            edit(draftOf(program(data.id) || { ...view.data.fresh, folders: state.settings.default_project ? [state.settings.default_project] : [] }));
            draw("bounty-heading");
            document.getElementById("settings-main").scrollTop = 0;
            follow();
            break;
          case "bounty-back":
            if (unsaved() && !await ask({ title: t("settingsUnsavedTitle"), text: t("textUnsavedText"), yes: t("settingsDiscard") })) break;
            // falls through
          case "bounty-cancel": {
            const back = draft?.id ? `bounty-switch-${draft.id}` : "bounty-new";
            Object.assign(view, { draft: null, wrong: null });
            draw(back);
            break;
          }
          case "bounty-save":
            await save();
            break;
          case "bounty-remove": {
            const item = program(data.id);
            if (!item || !await ask({ title: words("bountyRemoveAsk", { name: item.name }), text: t("bountyRemoveText"), yes: t("promptDelete") })) break;
            await change("program_remove", { id: data.id });
            draw("bounty-new");
            break;
          }
          case "bounty-restore":
            await change("program_restore", {});
            draw();
            break;
          case "bounty-try": {
            const text = view.tryText.trim();
            if (!text) { document.getElementById("bounty-try")?.focus(); break; }
            view.tried = await rpc("program_check", { id: view.tryId || view.data.programs[0].id, address: text });
            const node = document.getElementById("bounty-verdict");
            if (node) node.innerHTML = verdict();
            break;
          }
          case "bounty-folder": {
            const folder = await rpc("workspace_folder", { title: t("bountyFolders") });
            if (folder && !draft.folders.includes(folder)) draft.folders.push(folder);
            draw("bounty-folder");
            break;
          }
          case "bounty-folder-remove":
            draft.folders.splice(Number(data.index), 1);
            draw("bounty-folder");
            break;
          case "bounty-group": {
            const rules = view.data.helpers.filter((one) => one.group === data.group).map((one) => one.rule), there = new Set(rulesOf(draft.helpers));
            const kept = draft.helpers.split("\n").filter((text) => text.trim());
            draft.helpers = (rules.every((rule) => there.has(rule)) ? kept.filter((text) => !rules.includes(text.split("#")[0].trim())) : [...kept, ...rules.filter((rule) => !there.has(rule))]).join("\n");
            draw(`bounty-group-${data.group}`);
            break;
          }
          case "bounty-helpers-all":
            view.allHelpers = !view.allHelpers;
            draw(view.allHelpers ? "bounty-helpers" : "bounty-helpers-all");
            break;
          case "bounty-machine-add": {
            const name = view.machine.trim();
            if (!/^[\p{L}\p{N}_.-]{1,40}$/u.test(name)) { toast(t("bountyError_programBadMachine"), true); document.getElementById("bounty-machine")?.focus(); break; }
            if (!draft.machines.some((one) => one.name.toLowerCase() === name.toLowerCase())) draft.machines.push({ id: "", name });
            view.machine = "";
            draw("bounty-machine");
            break;
          }
          case "bounty-devices":
            openTab("devices");
            break;
          case "bounty-scheme-open":
            await openScheme(data.id);
            break;
          case "bounty-ready":
            await openScheme(SchemeProgram.ready(data.kind, t, program(draft.id).folders[0]));
            break;
          case "bounty-scheme-stop":
            await stopRun(data.run);
            await load();
            break;
          case "bounty-log-more":
            await read(true);
            break;
          case "bounty-log-export": {
            const answer = await rpc("program_journal_export", { id: view.log.id, kind: data.kind });
            if (answer.file) toast(words("bountyExported", { file: answer.file }));
            break;
          }
          default:
            return false;
        }
      } catch (error) {
        toast(error.message, true);
      }
      return true;
    }
    // The programs changed elsewhere (a chat's notice, another window): the list is read again, a form is left as it is.
    function update() {
      if (root() && !view.draft && !view.loading) load();
    }
    return { page, handle, reset, unsaved, save, update, platform, reason: wrongWords, clock, who,
      // Opened from a chat (its badge, a refusal): said before Settings opens, done once the programs are in.
      openJournal(id, chat = "", only = "") {
        view.next = () => Object.assign(view, { tab: "journal", log: { id, chat, run: "", round: "", only, text: "", rows: null, more: false, about: null } });
      },
      openProgram(id) {
        view.next = () => { if (program(id)) edit(draftOf(program(id))); };
      } };
  } };
})();
