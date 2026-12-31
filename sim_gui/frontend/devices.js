/* Settings -> Devices: the user's servers, other computers and phones that the agent works on, their journal, and
   how they get here. The list is the hub's (sim_gui/device_host.py), which other programs of the user share; this
   page shows what the app has heard of it and is drawn anew with every change, so whatever is typed here is kept
   in `view` and not only in its field. Its buttons act at once. */
window.DevicesPage = (function devicesPage() {
  "use strict";
  const TABS = ["list", "journal", "connection"];
  const WAYS = { server: "server", near: "monitor", phone: "phone", far: "globe" };
  const SYSTEMS = { windows: "Windows", unix: "Linux, macOS", android: "Android", ios: "iPhone, iPad" };
  // The hub's names of what is wrong that this page has words for; else its own text is shown.
  const REASONS = new Set(["not_let_in", "unknown_host", "other_host", "no_python", "no_python_windows", "no_way", "no_start", "away", "silent", "removed", "late", "left",
    "refused_there", "refused_here", "off"]);
  const UNSEEN = new Set(["old_program", "owner", "locked", "secure", "nobody", "other", "disconnected", "none", "tools", "permission", "sign", "start", "failed"]);  // why a screen cannot be seen now
  const BY_HAND = new Set(["not_let_in", "unknown_host", "other_host"]);
  const ACTS = new Set(["run", "copy", "read", "write", "stop", "add", "remove", "rename", "label", "on", "off", "screen", "look", "control"]);
  const UV = "irm https://astral.sh/uv/install.ps1 | iex";

  return { create(host) {
    const { state, rpc, t, escape, icon, toast, ask, dotted, listed, filled: words, qr } = host;
    const fresh = () => ({ target: "", name: "", labels: [], code: "" });
    const view = { data: null, loading: false, error: "", tab: "list", adding: false, way: "", form: fresh(), edit: null, asked: {}, typed: {}, system: "windows", phone: "android",
      log: null, only: "", report: null, examining: false, tried: {}, addresses: null, timer: 0, html: "", config: {}, drawing: false };
    const root = () => document.getElementById("devices-root");
    const shown = () => state.settingsDraft && state.settingsTab === "devices" && !!root();
    const rich = (text) => escape(text).replace(/`([^`]+)`/g, "<code>$1</code>");
    const device = (id) => (view.data?.machines || []).find((row) => row.id === id);
    const language = () => state.settings.language || "en";

    /* The page -------------------------------------------------------------------------------------------- */
    function page(indexing) {
      const about = `<p class="settings-description">${escape(t("devicesDescription"))}</p>`;
      if (indexing) return about + ["devicesOn", "devicesAdd", "devicesWay_server", "devicesWay_near", "devicesWay_phone", "devicesWay_far", "devicesLabels", "devicesCommands",
        "devicesJournal", "devicesPort", "devicesListen", "devicesComputerName", "devicesBluetooth", "devicesExamine"]
        .map((key) => `<div class="setting-field"><label data-label>${escape(t(key))}</label></div>`).join("");
      if (!view.data && !view.loading) setTimeout(load, 0);
      setTimeout(wire, 0);
      return `<div id="devices-root" class="devices">${view.html = body()}</div>`;
    }
    function reset() {
      clearInterval(view.timer);
      Object.assign(view, { data: null, error: "", tab: "list", adding: false, way: "", form: fresh(), edit: null, asked: {}, typed: {}, log: null, only: "", report: null,
        examining: false, tried: {}, addresses: null, html: "", held: false, config: {} });
    }
    async function call(action, args = {}) {
      const answer = await rpc("devices", { action, ...args });
      if (answer.on !== undefined) view.data = answer;
      if (answer.trouble?.reason || answer.trouble?.text) toast(because(answer.trouble), true);
      return answer;
    }
    async function load() {
      view.loading = true;
      try {
        await call("state");
        view.error = "";
      } catch (error) {
        view.error = error.message;
      }
      view.loading = false;
      draw();
    }
    /* Drawn only when something in it is different, around the field that is typed in. view.html "": it goes back to what holds. */
    function draw(focus = "") {
      const node = root();
      if (!node) return;
      const html = body();
      if (html === view.html && !focus) return;
      const active = node.contains(document.activeElement) ? document.activeElement : null, held = focus || active?.id || "";
      const at = active && !focus && active.selectionStart != null ? [active.selectionStart, active.selectionEnd] : null;
      const main = document.getElementById("settings-main"), top = main?.scrollTop || 0;
      const news = !focus && !!view.html;
      view.drawing = true;
      const stayed = Redraw.into(node, view.html = html, news);
      view.drawing = false;
      node.querySelectorAll("select").forEach(InlineSelect.attach);
      if (main) main.scrollTop = top;
      const next = held && (focus || !stayed) && document.getElementById(held);
      if (next) {
        next.focus({ preventScroll: !focus });
        if (at) next.setSelectionRange(...at);
      }
      tick();
    }
    function body() {
      const about = `<p class="settings-description">${escape(t("devicesDescription"))}</p>`, data = view.data;
      if (!data) return about + (view.error ? `<div class="connection-result error">${escape(view.error)}</div>` : `<p class="settings-description">${escape(t("loading"))}</p>`);
      if (data.on && data.state === "on" && view.edit) return editor(view.edit);
      if (data.on && data.state === "on" && (view.adding || view.way)) {
        return back() + `<h3 class="devices-title" id="devices-heading" tabindex="-1">${escape(t("devicesNew"))}</h3>` + failure() + (requests() || adding());
      }
      return about + mode() + (!data.available ? absent() : !data.on ? "" : data.state === "error" ? broken()
        : data.state !== "on" ? `<p class="devices-wait"><span class="spinner"></span>${escape(t("devicesStarting"))}</p>`
          : tabs() + `<div role="tabpanel" id="devices-panel" aria-labelledby="devices-tab-${view.tab}">${{ list, journal, connection }[view.tab]()}</div>`);
    }
    /* What devices run on is on its way, or it did not come: then why, and once more, as at the app's own servers in Settings -> MCP. */
    function absent() {
      const { coming, coming_trouble: trouble } = view.data;
      if (!coming || !trouble) return `<p class="notice-block">${escape(t(coming ? "devicesComing" : "devicesMissing"))}</p>`;
      return `<div class="mcp-error" role="alert"><strong>${escape(t("devicesNotInstalled"))}</strong><code>${escape(trouble)}</code>` +
        `<div class="form-actions"><button class="btn" id="devices-again" data-action="own-servers-again">${escape(t("mcpInstallAgain"))}</button></div></div>`;
    }
    /* Off, it says what it would do; on, how things stand with the port. */
    function port() {
      const hub = view.data.hub;
      if (!view.data.on || view.data.state !== "on" || !hub) return escape(t("devicesOnHelp"));
      if (hub.port_error) return `<em class="bad">${escape(t("devicesPortTrouble"))}</em>`;
      return escape(hub.listening.length ? words("devicesPortOpen", { port: String(hub.port), addresses: listed(hub.listening) }) : words("devicesPortClosed", { port: String(hub.port) }));
    }
    const mode = () => `<label class="devices-mode"><span><strong>${escape(t("devicesOn"))}</strong><small>${port()}</small></span>` +
      `<input class="switch" type="checkbox" id="devices-on" data-devices-on${view.data.on ? " checked" : ""}${view.data.available ? "" : " disabled"}></label>`;
    const broken = () => `<div class="notice-block devices-broken" role="alert"><strong>${escape(t("devicesBroken"))}</strong><small>${escape(view.data.trouble?.text || "")}</small></div>`;
    const tabs = () => `<div class="devices-tabs" role="tablist" aria-label="${escape(t("devices"))}">` + TABS.map((name) =>
      `<button role="tab" id="devices-tab-${name}" aria-controls="devices-panel" aria-selected="${view.tab === name}" tabindex="${view.tab === name ? 0 : -1}" data-action="devices-tab" data-tab="${name}">` +
      `${escape(t({ list: "devices", journal: "devicesJournal", connection: "devicesConnection" }[name]))}</button>`).join("") + `</div>`;
    const back = () => `<button class="devices-back" data-action="devices-back" id="devices-back">${icon("arrow-left")}${escape(t("devicesAll"))}</button>`;
    const button = (action, id, ic, label) => `<button class="icon-button small" data-action="${action}" data-id="${escape(id)}" id="${action}-${escape(id)}" title="${escape(t(label))}" aria-label="${escape(t(label))}">${icon(ic)}</button>`;
    const code = (text, id = "") => `<div class="devices-command"><code${id ? ` id="${id}"` : ""}>${escape(text)}</code>` +
      `<button class="icon-button small" data-action="devices-copy" data-text="${escape(text)}" title="${escape(t("devicesCopy"))}" aria-label="${escape(t("devicesCopy"))}">${icon("copy")}</button></div>`;
    const spinner = (text) => `<p class="devices-wait" role="status"><span class="spinner"></span><span>${text}</span></p>`;

    /* What went wrong, in the words of this page where it has them. */
    function because(trouble) {
      const known = REASONS.has(trouble.reason);
      return known ? t("devicesReason_" + trouble.reason) : trouble.text || t("devicesReason_late");
    }
    /* The same for a server, with what to try by hand and what ssh said last. */
    function explained(trouble, target) {
      const plain = String(target || "").replace(/:(\d+)$/, " -p $1");
      return `<span>${rich(because(trouble))}</span>` + (BY_HAND.has(trouble.reason) && target ? code("ssh " + plain) : "") +
        (trouble.words ? `<small class="devices-words" dir="ltr">${escape(trouble.words)}</small>` : "");
    }
    function failure() {
      const failed = view.data.failed;
      if (!failed) return "";
      return `<div class="devices-failed" role="alert">${icon("alert")}<div><strong>${escape(words("devicesNotAdded", { name: failed.name }))}</strong>${explained(failed, failed.name.includes("MP-") ? "" : failed.name)}</div>` +
        `<button class="icon-button small" data-action="devices-dismiss" title="${escape(t("close"))}" aria-label="${escape(t("close"))}">${icon("close")}</button></div>`;
    }

    /* The devices ------------------------------------------------------------------------------------------- */
    function list() {
      const rows = view.data.machines;
      if (!rows.length) return failure() + (requests() || `<h4 class="devices-start">${escape(t("devicesEmpty"))}</h4>` + adding());
      return requests() + failure() + `<div class="channel-list">${rows.map(row).join("")}</div>` +
        `<div class="channel-actions"><button class="btn primary" data-action="devices-new" id="devices-new">${icon("plus")}${escape(t("devicesAdd"))}</button></div>`;
    }
    const picture = (item) => item.kind === "ssh" ? "server" : /android|ios|iphone|ipad/i.test(item.system) ? "phone" : "monitor";
    function row(item) {
      const tried = view.tried[item.id];
      const facts = [item.system, item.user && item.hostname ? `${item.user}@${item.hostname}` : item.user || item.hostname];
      const badge = (text, more = "") => `<span class="channel-badge${more}">${escape(text)}</span>`;
      const on = item.state !== "off", turn = t(on ? "devicesSwitchOff" : "devicesSwitchOn");
      return `<div class="channel-row device-row ${item.state}"><span class="device-mark">${icon(picture(item))}<i></i></span><div class="channel-main"><strong>${escape(item.name)}</strong>` +
        (item.kind === "ssh" ? badge("SSH") : item.via === "bluetooth" ? badge("Bluetooth") : "") + (item.limited ? badge(t("devicesLimited")) : "") +
        (item.trust === "full" ? badge(t("devicesTrusted"), " open") : "") + (item.screen !== "off" ? badge(t("devicesScreenBadge_" + item.screen), item.screen === "control" ? " open" : "") : "") + item.labels.map((label) => `<span class="device-label">${escape(label)}</span>`).join("") +
        `<small><span class="device-state">${tried?.busy ? escape(t("devicesTrying")) : status(item)}</span> · <bdi>${escape(dotted(facts))}</bdi></small>` +
        live(item) + (item.state === "trouble" && !tried?.busy ? `<div class="device-trouble">${explained(item, item.address)}</div>` : "") + `</div>` +
        // The button that goes with a device switched off stands first, so that the switch stays under the mouse.
        `<div class="channel-buttons">${on ? button("devices-try", item.id, "activity", "devicesTry") : ""}<input class="switch" type="checkbox" id="devices-switch-${escape(item.id)}" data-devices-switch="${escape(item.id)}"${on ? " checked" : ""} title="${escape(turn)}" aria-label="${escape(words("devicesSwitch", { name: item.name }))}">` +
        button("devices-edit", item.id, "edit", "devicesSetUp") +
        button("devices-remove", item.id, "trash", "devicesRemove") + `</div></div>`;
    }
    /* While an agent looks at that screen or works on it: here as there, with a way to end it. */
    const live = (item) => item.live ? `<div class="device-live" role="status"><i></i><span>${escape(t("devicesScreenLive_" + item.live.kind))}</span>` +
      `<button class="btn small" data-action="devices-screen-stop" data-id="${escape(item.id)}" id="devices-screen-stop-${escape(item.id)}">${icon("stop")}${escape(t("devicesScreenStop"))}</button></div>` : "";
    /* Why nothing can be seen there now, in the page's words or in the program's own. */
    const unseen = (item) => item.screen_trouble ? `<p class="device-care">${icon("alert")}<span>${rich(UNSEEN.has(item.screen_trouble.reason) ? t("devicesScreenReason_" + item.screen_trouble.reason) : item.screen_trouble.text)}` +
      (item.screen_trouble.words ? `<small class="devices-words" dir="ltr">${escape(item.screen_trouble.words)}</small>` : "") + `</span></p>` : "";
    function ago(seconds) {
      const passed = Math.max(0, Date.now() / 1000 - seconds), form = new Intl.RelativeTimeFormat(language(), { numeric: "auto" });
      if (passed < 45) return form.format(0, "second");
      const [size, unit] = passed < 5400 ? [60, "minute"] : passed < 129600 ? [3600, "hour"] : [86400, "day"];
      return form.format(-Math.max(1, Math.round(passed / size)), unit);
    }
    function status(item) {
      const tried = view.tried[item.id];
      if (tried?.done !== undefined && item.state !== "trouble") return `<em class="good">${icon("check")}${escape(words("devicesTried", { time: tried.done.toFixed(1) }))}</em>`;
      if (item.state === "away") return escape(item.seen ? words("devicesState_away", { time: ago(item.seen) }) : t("devicesState_never"));
      if (item.state === "trouble") return `<em class="bad">${icon("alert")}${escape(t("devicesState_trouble"))}</em>`;
      return escape(t("devicesState_" + item.state));
    }

    /* Who asks to be let in: a computer with its digits, or what the agent has found. */
    function requests() {
      return (view.data.requests || []).map((one) => {
        const mine = view.asked[one.id] ||= { name: one.how === "ssh" ? "" : one.name, labels: [...one.labels] };
        const title = one.how === "digits" ? "devicesAsks" : one.how === "ssh" ? "devicesAsks_ssh" : "devicesAsks_code";
        const facts = one.how === "ssh" ? [] : [one.system, one.user, one.address, one.via === "bluetooth" && "Bluetooth"];
        return `<section class="device-request" aria-labelledby="devices-request-${escape(one.id)}"><div class="device-request-head"><span class="device-mark">${icon(one.how === "ssh" ? "server" : picture(one))}</span>` +
          `<div><strong id="devices-request-${escape(one.id)}">${escape(words(title, { name: one.how === "ssh" ? one.address : one.name }))}</strong><small>${escape(dotted(facts))}</small></div>` +
          (one.digits ? `<div class="device-digits"><small>${escape(t("devicesDigits"))}</small><b dir="ltr">${escape(one.digits)}</b></div>` : "") + `</div>` +
          (one.answered ? spinner(escape(t("devicesAnswered"))) :
            (one.digits ? `<p class="device-care">${icon("shield")}<span>${escape(t("devicesDigitsHelp"))}</span></p>` : "") +
            `<div class="devices-two">${field(`name-${one.id}`, t("devicesName"), input(`name-${one.id}`, `data-asked="${escape(one.id)}" data-key="name"`, mine.name, one.how === "ssh" ? one.address.replace(/^.*@/, "") : ""))}` +
            field(`label-${one.id}`, t("devicesLabels"), labels(one.id, mine.labels)) + `</div>` +
            `<div class="channel-actions"><button class="btn primary" data-action="devices-let" data-id="${escape(one.id)}" id="devices-let-${escape(one.id)}">${icon("check")}${escape(t("devicesLet"))}</button>` +
            `<button class="btn" data-action="devices-refuse" data-id="${escape(one.id)}">${escape(t("devicesRefuse"))}</button></div>`) + `</section>`;
      }).join("");
    }

    /* Fields ------------------------------------------------------------------------------------------------- */
    const field = (key, label, control, help = "") => `<div class="setting-field"><label for="devices-${escape(key)}"><span data-label>${escape(label)}</span></label>${control}${help ? `<small id="devices-${escape(key)}-help">${rich(help)}</small>` : ""}</div>`;
    const input = (key, more, value, placeholder = "") => `<input id="devices-${escape(key)}" ${more} value="${escape(value || "")}" placeholder="${escape(placeholder)}" spellcheck="false" autocomplete="off">`;
    /* Labels as they are typed: each with its cross, a new one with Enter, a comma or a space. */
    function labels(whose, given) {
      const known = [...new Set((view.data.machines || []).flatMap((one) => one.labels))].filter((label) => !given.includes(label)).sort();
      return `<div class="devices-labels" data-labels="${escape(whose)}">` + given.map((label) =>
        `<span class="device-label">${escape(label)}<button data-action="devices-unlabel" data-whose="${escape(whose)}" data-label="${escape(label)}" aria-label="${escape(words("devicesLabelRemove", { label }))}">${icon("close")}</button></span>`).join("") +
        `<input id="devices-label-${escape(whose)}" data-label-for="${escape(whose)}" list="devices-known-${escape(whose)}" maxlength="32" spellcheck="false" autocomplete="off" value="${escape(view.typed[whose] || "")}" placeholder="${escape(given.length ? "" : t("devicesLabelsHint"))}">` +
        `<datalist id="devices-known-${escape(whose)}">${known.map((label) => `<option value="${escape(label)}">`).join("")}</datalist></div>`;
    }
    const labelsOf = (whose) => whose === "new" ? view.form.labels : whose === "edit" ? view.edit.labels : view.asked[whose].labels;
    function addLabel(node) {
      const text = node.value.trim().toLowerCase().replace(/[^\p{L}\p{N}_-]+/gu, "-").replace(/^-+|-+$/g, "");
      if (!text) return;
      if (!/^[a-z0-9_-]{1,32}$/.test(text)) return void FieldWrong.show(node, t("devicesLabelWrong"));
      const rows = labelsOf(node.dataset.labelFor);
      node.value = view.typed[node.dataset.labelFor] = "";
      if (!rows.includes(text)) rows.push(text);
      draw(node.id);
    }
    const choice = (name, options, value) => `<div class="devices-tabs small" role="radiogroup" aria-label="${escape(t("devicesSystem"))}">` + options.map((key) =>
      `<button role="radio" aria-checked="${key === value}" tabindex="${key === value ? 0 : -1}" id="devices-${name}-${key}" data-action="devices-choose" data-name="${name}" data-value="${key}">${escape(SYSTEMS[key])}</button>`).join("") + `</div>`;

    /* Ways to add one -------------------------------------------------------------------------------------------- */
    /* Four cards to choose from; once one is chosen they are a row of tabs, and its steps have the room. */
    function adding() {
      const way = (name, inner) => `<button${view.way ? "" : ' class="devices-way"'} role="radio" aria-checked="${view.way === name}" id="devices-way-${name}" data-action="devices-way" data-way="${name}">${inner}</button>`;
      const title = (name) => escape(t("devicesWay_" + name));
      if (!view.way) return `<div class="devices-ways" role="radiogroup" aria-label="${escape(t("devicesAdd"))}">` + Object.entries(WAYS).map(([name, ic]) =>
        way(name, `<span class="device-mark">${icon(ic)}</span><span><strong>${title(name)}</strong><small>${escape(t("devicesWayHelp_" + name))}</small></span>`)).join("") + `</div>`;
      return `<div class="devices-tabs" role="radiogroup" aria-label="${escape(t("devicesAdd"))}">${Object.keys(WAYS).map((name) => way(name, title(name))).join("")}</div>` +
        `<div class="devices-steps">${{ server, near, phone, far }[view.way]()}</div>`;
    }
    function server() {
      const form = view.form, trying = view.data.trying?.kind === "server" ? view.data.trying : null;
      return field("target", t("devicesAddress"), input("target", 'data-form="target" dir="ltr" maxlength="200"', form.target, "maria@web1.example.com"), t("devicesAddressHelp")) +
        `<div class="devices-two">${field("name", t("devicesName"), input("name", 'data-form="name" maxlength="40"', form.name), t("devicesNameHelp"))}` +
        field("label-new", t("devicesLabels"), labels("new", form.labels), t("devicesLabelsHelp")) + `</div>` +
        `<p class="devices-note">${rich(t("devicesServerNote"))}</p>` +
        (trying ? spinner(escape(words("devicesTryingServer", { target: trying.target })))
          : `<div class="channel-actions"><button class="btn primary" data-action="devices-server" id="devices-server">${icon("plug")}${escape(t("devicesConnect"))}</button></div>`);
    }
    const step = (number, text, more = "") => `<li><span class="devices-number" aria-hidden="true">${number}</span><div><p>${text}</p>${more}</div></li>`;
    const fileNote = (command) => `<p class="devices-note">${rich(words("devicesFile", { command: "`" + command + "`" }))} <button class="link-button" data-action="devices-reveal">${escape(t("devicesFileShow"))}</button></p>`;
    function near() {
      const commands = view.data.commands, waiting = view.data.window_until > Date.now() / 1000, place = view.data.hub?.listening?.[0];
      return `<ol class="devices-list">` +
        step(1, escape(t("devicesNearRun")), choice("system", ["windows", "unix"], view.system) + code(commands[view.system]) +
          (view.system === "windows" ? `<small class="devices-aside">${rich(t("devicesUvx"))}</small>${code(UV)}` : "")) +
        step(2, escape(t("devicesNearFind")), waiting
          ? spinner(`${escape(t("devicesWaiting"))} <span data-until="${view.data.window_until}"></span> <button class="link-button" data-action="devices-close">${escape(t("devicesStop"))}</button>`) +
            (place ? `<small class="devices-aside">${rich(words("devicesNotFound", { option: "`--hub " + place + "`" }))}</small>` : "")
          : `<div class="channel-actions"><button class="btn primary" data-action="devices-open" id="devices-open">${icon("search")}${escape(t("devicesNearWait"))}</button></div><small class="devices-aside">${escape(t("devicesNearWaitHelp"))}</small>`) +
        step(3, escape(t("devicesNearCompare"))) + `</ol>` + fileNote(commands.file);
    }
    function phone() {
      const line = view.data.line;
      return choice("phone", ["android", "ios"], view.phone) + `<div class="devices-phone">` +
        (line ? `<div class="devices-qr">${qr(line.qr[view.phone], escape(t("devicesWay_phone")))}<small><span data-until="${line.until}" data-words="devicesLineLeft"></span> <button class="link-button" data-action="devices-line">${escape(t("devicesLineNew"))}</button></small></div>` : "") +
        `<ol class="devices-list">` + step(1, rich(t("devicesPhoneApp_" + view.phone))) +
        step(2, escape(t("devicesPhoneScan")), line ? `<details class="devices-more"><summary>${escape(t("devicesPhoneText"))}</summary>${code(line.commands[view.phone])}</details>`
          : `<div class="channel-actions"><button class="btn primary" data-action="devices-line" id="devices-line">${escape(t("devicesPhoneShow"))}</button></div><small class="devices-aside">${escape(t("devicesPhoneShowHelp"))}</small>`) +
        `</ol></div><p class="devices-note">${escape(t("devicesPhoneNote_" + view.phone))}</p>`;
    }
    function far() {
      const line = view.data.line, trying = view.data.trying?.kind === "code";
      return `<h4 class="settings-subheading">${icon("link")}${escape(t("devicesLineTitle"))}</h4><p class="devices-note">${escape(t("devicesLineHelp"))}</p>` +
        (line ? choice("system", ["windows", "unix"], view.system) + code(line.commands[view.system], "devices-far-command") +
          `<p class="devices-left"><span data-until="${line.until}" data-words="devicesLineLeft"></span> <button class="link-button" data-action="devices-line">${escape(t("devicesLineNew"))}</button></p>`
          : `<div class="channel-actions"><button class="btn primary" data-action="devices-line" id="devices-line">${escape(t("devicesLineShow"))}</button></div>`) +
        `<h4 class="settings-subheading">${icon("key")}${escape(t("devicesCodeTitle"))}</h4>` +
        `<div class="devices-code">${input("code", `data-form="code" dir="ltr" maxlength="60" aria-label="${escape(t("devicesCodeTitle"))}" aria-describedby="devices-code-help"`, view.form.code, "MP-XXXXX-XXXXX-XXXXX-XXXXX-XXXXX-XX")}` +
        `<button class="btn" data-action="devices-code" id="devices-code-go"${trying ? " disabled" : ""}>${escape(t("devicesLet"))}</button></div>` +
        (trying ? spinner(escape(t("devicesTryingCode"))) : `<p class="devices-note" id="devices-code-help">${rich(t("devicesCodeHelp"))}</p>`);
    }

    /* One device ---------------------------------------------------------------------------------------------------- */
    function editor(draft) {
      const item = device(draft.id);
      if (!item) return back() + `<p class="notice-block">${escape(t("devicesReason_removed"))}</p>`;
      const when = (seconds) => seconds ? Way.time(new Date(seconds * 1000).toLocaleString(language(), { dateStyle: "medium", timeStyle: "short" })) : "—";
      const fact = (label, value, ltr = false) => value ? `<div><dt>${escape(label)}</dt><dd${ltr ? ' dir="ltr"' : ""}>${escape(value)}</dd></div>` : "";
      const trust = (kind) => `<label class="devices-trust"><input type="radio" name="devices-trust" value="${kind}" id="devices-trust-${kind}" data-devices-trust${draft.trust === kind ? " checked" : ""}>` +
        `<span><strong>${escape(t("devicesTrust_" + kind))}</strong><small>${escape(t("devicesTrustHelp_" + kind))}</small></span></label>`;
      const screen = (kind) => `<label class="devices-trust"><input type="radio" name="devices-screen" value="${kind}" id="devices-screen-${kind}" data-devices-screen${draft.screen === kind ? " checked" : ""}>` +
        `<span><strong>${escape(t("devicesScreen_" + kind))}</strong><small>${escape(t("devicesScreenHelp_" + kind))}</small></span></label>`;
      return back() + `<div class="devices-title-row ${item.state}"><span class="device-mark">${icon(picture(item))}<i></i></span><h3 class="devices-title" id="devices-heading" tabindex="-1">${escape(item.name)}</h3>` +
        `<small class="device-state">${view.tried[item.id]?.busy ? escape(t("devicesTrying")) : status(item)}</small></div>` +
        (item.state === "trouble" ? `<div class="devices-failed">${icon("alert")}<div>${explained(item, item.address)}</div></div>` : "") +
        (item.limited ? `<p class="notice-block">${rich(t("devicesLimitedHelp"))}</p>` : "") +
        `<div class="devices-two">${field("edit-name", t("devicesName"), input("edit-name", 'data-edit="name" maxlength="40"', draft.name))}` +
        field("label-edit", t("devicesLabels"), labels("edit", draft.labels), t("devicesLabelsHelp")) + `</div>` +
        `<h4 class="settings-subheading">${icon("shield")}${escape(t("devicesCommands"))}</h4><div class="devices-trusts" role="radiogroup" aria-label="${escape(t("devicesCommands"))}">${trust("ask")}${trust("full")}</div>` +
        (item.limited ? "" : `<h4 class="settings-subheading">${icon("monitor")}${escape(t("devicesScreen"))}</h4>${unseen(item)}<div class="devices-trusts" role="radiogroup" aria-label="${escape(t("devicesScreen"))}">${screen("off")}${screen("look")}${screen("control")}</div>` +
          `<p class="devices-note">${escape(t("devicesScreenNote"))}</p>${live(item)}`) +
        `<dl class="devices-facts">` + fact(t("devicesSystem"), item.system) + fact(t("devicesUser"), item.user) + fact(t("devicesAddress"), item.address, true) +
        fact(t("devicesAddedAt"), when(item.added)) + fact(t("devicesSeenAt"), when(item.seen)) + `</dl>` +
        `<div class="channel-actions devices-save"><button class="btn primary" data-action="devices-save" id="devices-save">${escape(t("devicesSave"))}</button>` +
        `<button class="btn" data-action="devices-back">${escape(t("cancel"))}</button><button class="btn" data-action="devices-try" data-id="${escape(item.id)}">${icon("activity")}${escape(t("devicesTry"))}</button>` +
        `<button class="btn danger" data-action="devices-remove" data-id="${escape(item.id)}">${icon("trash")}${escape(t("devicesRemove"))}</button></div>`;
    }

    /* The journal ------------------------------------------------------------------------------------------------------ */
    function journal() {
      if (!view.log) {
        setTimeout(readLog, 0);
        return `<p class="settings-description">${escape(t("loading"))}</p>`;
      }
      const names = [...new Set(view.log.flatMap((entry) => entry.machines))].sort();
      const rows = view.log.filter((entry) => !view.only || entry.machines.includes(view.only));
      if (!view.log.length) return `<div class="settings-empty">${escape(t("devicesJournalEmpty"))}</div>`;
      const head = ["devicesWhen", "devicesWhere", "devicesWhat", "devicesOutcome"].map((key) => `<th scope="col" role="columnheader">${escape(t(key))}</th>`).join("");
      return `<div class="devices-filters"><select id="devices-only" data-devices-only aria-label="${escape(t("devicesAll"))}">` +
        [["", t("devicesAll")], ...names.map((name) => [name, name])].map(([key, text]) => `<option value="${escape(key)}"${key === view.only ? " selected" : ""}>${escape(text)}</option>`).join("") + `</select>` +
        `<button class="icon-button small" data-action="devices-log" title="${escape(t("refresh"))}" aria-label="${escape(t("refresh"))}">${icon("refresh")}</button></div>` +
        `<div class="devices-frame"><table class="devices-log" role="table"><thead role="rowgroup"><tr role="row">${head}</tr></thead><tbody role="rowgroup">${rows.map(entry).join("")}</tbody></table></div>`;
    }
    async function readLog() {
      if (view.reading) return;
      view.reading = true;
      try {
        view.log = joined((await call("journal")).entries || []);
      } catch (error) {
        view.log = [];
        toast(error.message, true);
      }
      view.reading = false;
      draw();
    }
    /* A command and its end are two entries of the hub's journal and one line here, the newest first; so are the steps with a
       mouse and what broke them off. */
    function joined(entries) {
      const ends = new Map(), halts = new Map(), rows = [];
      for (const one of entries) {
        const at = `${one.client} ${one.machine}`;
        if (one.action === "halt") halts.set(at, one);
        else if (one.action === "control") { rows.push({ ...one, end: halts.get(at) }); halts.delete(at); }
        else if (one.action === "end") ends.set(`${one.job} ${one.machine}`, one);
        else if (one.action === "copy") rows.push({ ...one, end: (one.machines || []).map((name) => ends.get(`${one.job} ${name}`)).find((end) => end && end.exit_code !== 0) || ends.get(`${one.job} ${one.machines?.[0]}`) });
        else rows.push({ ...one, end: one.action === "run" ? ends.get(`${one.job} ${one.machine}`) : null });
      }
      return rows.map((one) => ({ ...one, machines: one.machines || (one.machine ? [one.machine] : []) }));
    }
    function clock(at) {
      const time = new Date(at * 1000), today = new Date().toDateString() === time.toDateString();
      return Way.time(time.toLocaleString(language(), { ...(today ? {} : { day: "2-digit", month: "2-digit" }), hour: "2-digit", minute: "2-digit" }));
    }
    function outcome(one) {
      const end = one.end;
      if (one.action === "control") return end ? `<span class="bad">${icon("close")}${escape(words("devicesOutcome_halt", { done: String(end.done ?? "?"), all: String((one.steps || []).length) }))}</span>` : `<span class="good">${icon("check")}${escape(t("devicesOutcome_done"))}</span>`;
      if (!["run", "copy"].includes(one.action)) return one.result ? escape({ created: t("devicesOutcome_created"), replaced: t("devicesOutcome_replaced"), same: t("devicesOutcome_same") }[one.result] || one.result) : "";
      if (!end) return `<em>${escape(t("devicesOutcome_running"))}</em>`;
      if (end.reason === "exit" && one.action === "run") return `<span class="${end.exit_code ? "bad" : "good"}">${icon(end.exit_code ? "close" : "check")}${escape(words("devicesExit", { code: String(end.exit_code) }))}</span>`;
      if (end.reason === "exit") return `<span class="${end.exit_code ? "bad" : "good"}">${icon(end.exit_code ? "close" : "check")}${escape(t(end.exit_code ? "devicesOutcome_partly" : "devicesOutcome_copied"))}</span>`;
      const kind = end.state === "skipped" ? "skipped" : ["stopped", "time", "failed", "lost"].includes(end.reason) ? end.reason : "lost";
      return `<span class="bad">${icon("close")}${escape(t("devicesOutcome_" + kind))}</span>`;
    }
    function entry(one) {
      const what = { run: one.command, copy: Way.along(`${one.source}:${one.path}`, one.to_path), read: one.path, write: one.path, stop: one.job, rename: one.to, label: (one.labels || []).join(", "),
        control: (one.steps || []).join("; "), look: one.what === "the screen" ? " " : one.what }[one.action] || one.address || "";
      const said = one.action === "screen" ? `<strong>${escape(t("devicesScreen_" + one.right))}</strong>` : what.trim() ? `<code dir="ltr" title="${escape(what)}">${escape(what)}</code>` : "";
      return `<tr role="row"><td role="cell" class="when"><time datetime="${new Date(one.at * 1000).toISOString()}">${escape(clock(one.at))}</time></td>` +
        `<td role="cell" class="where"><strong>${escape(listed(one.machines))}</strong><small>${escape(one.client || one.by || "")}</small></td>` +
        `<td role="cell" class="what"><small>${escape(ACTS.has(one.action) ? t("devicesAct_" + one.action) : one.action)}</small>${said}</td>` +
        `<td role="cell" class="result">${outcome(one)}</td></tr>`;
    }

    /* The connection ------------------------------------------------------------------------------------------------------ */
    function connection() {
      const hub = view.data.hub, radio = hub.bluetooth || {};
      if (!view.addresses) setTimeout(readAddresses, 0);
      const places = [...new Set(["", ...(view.addresses || []), hub.listen])];
      return (hub.port_error ? `<p class="devices-port bad" role="alert">${icon("alert")}<span>${escape(hub.port_error)}</span></p>` : "") + `<div class="devices-two">` +
        field("port", t("devicesPort"), `<input id="devices-port" type="number" min="1024" max="65535" data-config="port" value="${escape(String(view.config.port ?? hub.port))}">`, t("devicesPortHelp")) +
        field("listen", t("devicesListen"), `<select id="devices-listen" data-config="listen">${places.map((place) => `<option value="${escape(place)}"${place === hub.listen ? " selected" : ""}>${escape(place || t("devicesListenAll"))}</option>`).join("")}</select>`, t("devicesListenHelp")) + `</div>` +
        field("computer", t("devicesComputerName"), input("computer", 'data-config="name" maxlength="40"', view.config.name ?? hub.name), t("devicesComputerNameHelp")) +
        `<label class="devices-mode"><span><strong>${escape(t("devicesBluetooth"))}</strong><small>${escape(t(radio.available ? "devicesBluetoothHelp" : "devicesBluetoothMissing"))}</small></span>` +
        `<input class="switch" type="checkbox" id="devices-bluetooth" data-config="bluetooth"${radio.on ? " checked" : ""}${radio.available ? "" : " disabled"}></label>` +
        (radio.on && radio.error ? `<p class="devices-port bad" role="alert">${icon("alert")}<span>${escape(radio.error)}</span></p>` : "") +
        `<div class="devices-examine"><button class="btn" data-action="devices-examine" id="devices-examine"${view.examining ? " disabled" : ""}>${icon("activity")}${escape(t("devicesExamine"))}</button><small>${escape(t("devicesExamineHelp"))}</small></div>` +
        (view.examining ? spinner(escape(t("devicesExamining"))) : view.report ? report() : "") +
        (hub.others.length ? `<p class="devices-note">${escape(words("devicesOthers", { names: listed(hub.others) }))}</p>` : "") +
        `<p class="devices-note">${rich(words("devicesShared", { folder: "`" + hub.folder + "`" }))}</p>`;
    }
    const MARKS = { ok: "check", note: "info", problem: "alert" };
    const report = () => `<div class="devices-frame devices-report" dir="ltr">${view.report.map((one) => `<div class="${one.state}">${icon(MARKS[one.state])}<div><span>${escape(one.text)}</span>${one.advice ? `<pre>${escape(one.advice)}</pre>` : ""}</div></div>`).join("")}</div>`;
    async function readAddresses() {
      if (view.addresses) return;
      view.addresses = [];
      view.addresses = (await call("connection").catch(() => ({}))).addresses || [];
      draw();
    }

    /* Presses and fields ----------------------------------------------------------------------------------------------------- */
    /* Keeps the device being changed; false when it could not be, or the user thought better of it. */
    async function save() {
      const typed = document.getElementById("devices-label-edit"), item = device(view.edit.id);
      if (typed?.value.trim()) addLabel(typed);
      const { id, name, labels: rows, trust, screen } = view.edit;
      if (trust === "full" && item.trust !== "full" && !await ask({ title: words("devicesTrustAsk", { name: item.name }), text: t("devicesTrustAskText"), yes: t("devicesTrustYes") })) return false;
      if (screen === "control" && item.screen !== "control" && !await ask({ title: words("devicesScreenAsk", { name: item.name }), text: t("devicesScreenAskText"), yes: t("devicesScreenYes") })) return false;
      const answer = await call("change", { id, name, labels: rows, trust, screen });
      if (!answer.trouble) view.edit = null;
      draw(answer.trouble ? "devices-edit-name" : `devices-edit-${id}`);
      return !answer.trouble;
    }
    function changedEdit() {
      const item = view.edit && device(view.edit.id);
      return !!item && (view.edit.name !== item.name || view.edit.trust !== item.trust || view.edit.screen !== item.screen || view.edit.labels.join() !== item.labels.join() || !!(view.typed.edit || "").trim());
    }
    // One being added: an address or a code typed, and not tried yet.
    const begun = () => (view.adding || !!view.way) && !view.data?.trying && !!(view.form.target.trim() || view.form.code.trim());
    /* Settings Save keeps what is typed here. A device being added is tried, as its button does, and the window waits (holds). */
    async function flush() {
      try {
        if (changedEdit() && !await save()) return false;
        if (begun()) {
          await handle(view.form.target.trim() ? "devices-server" : "devices-code", {});
          view.held = true;
        }
      } catch (error) {
        toast(error.message, true);
        return false;
      }
      return true;
    }
    const holds = () => { const { held } = view; view.held = false; return !!held; };

    async function handle(action, data) {
      if (!action.startsWith("devices-")) return false;
      try {
        switch (action) {
          case "devices-tab":
            view.tab = data.tab;
            view.log = null;
            draw(`devices-tab-${view.tab}`);
            break;
          case "devices-new":
            Object.assign(view, { adding: true, way: "", form: fresh(), typed: {} });
            draw("devices-heading");
            document.getElementById("settings-main").scrollTop = 0;
            break;
          case "devices-back": {
            const to = view.edit ? `devices-edit-${view.edit.id}` : view.data.machines.length ? "devices-new" : `devices-way-${view.way || "server"}`;
            Object.assign(view, { adding: false, way: "", edit: null });
            draw(to);
            break;
          }
          case "devices-way":
            view.way = data.way;
            draw(`devices-way-${view.way}`);
            break;
          case "devices-choose":
            view[data.name] = data.value;
            draw(`devices-${data.name}-${data.value}`);
            break;
          case "devices-server": {
            const typed = document.getElementById("devices-label-new");
            if (typed?.value.trim()) addLabel(typed);
            if (!view.form.target.trim()) { document.getElementById("devices-target")?.focus(); break; }
            await call("server", { target: view.form.target, name: view.form.name, labels: view.form.labels });
            draw();
            break;
          }
          case "devices-code":
            if (!view.form.code.trim()) { document.getElementById("devices-code")?.focus(); break; }
            await call("code", { code: view.form.code });
            draw();
            break;
          case "devices-open":
          case "devices-close":
          case "devices-line":
          case "devices-dismiss":
            await call(action.slice(8));
            draw();
            break;
          case "devices-let": {
            const typed = document.getElementById(`devices-label-${data.id}`), mine = view.asked[data.id];
            if (typed?.value.trim()) addLabel(typed);
            await call("answer", { request: data.id, yes: true, name: mine.name, labels: mine.labels });
            draw();
            break;
          }
          case "devices-refuse":
            await call("answer", { request: data.id, yes: false });
            draw();
            break;
          case "devices-unlabel": {
            const rows = labelsOf(data.whose);
            rows.splice(rows.indexOf(data.label), 1);
            draw(`devices-label-${data.whose}`);
            break;
          }
          case "devices-try": {
            view.tried[data.id] = { busy: true };
            draw();
            const { tried } = await call("try", { id: data.id });
            view.tried[data.id] = tried && !tried.trouble ? { done: tried.seconds } : {};
            draw();
            break;
          }
          case "devices-edit": {
            const item = device(data.id);
            view.edit = { id: item.id, name: item.name, labels: [...item.labels], trust: item.trust, screen: item.screen };
            view.typed.edit = "";
            // Whether its screen can be seen now is asked of the device itself: it may be locked by now.
            if (item.state !== "off" && item.state !== "away" && (item.screen !== "off" || item.kind !== "ssh")) call("screen_look", { id: item.id }).then(() => view.edit?.id === item.id && draw(), () => {});
            draw("devices-heading");
            document.getElementById("settings-main").scrollTop = 0;
            break;
          }
          case "devices-screen-stop":
            await call("screen_stop", { id: data.id });
            draw(view.edit ? "devices-heading" : `devices-edit-${data.id}`);
            break;
          case "devices-save":
            await save();
            break;
          case "devices-remove": {
            const item = device(data.id);
            const said = await ask({ title: words("devicesRemoveAsk", { name: item.name }), text: t(item.kind === "ssh" ? "devicesRemoveServerText" : "devicesRemoveText"), yes: t("devicesRemove"),
              other: item.state === "away" ? "" : t("devicesRemoveClean") });
            if (!said) break;
            const answer = await call("remove", { id: data.id, clean: said === "other" });
            if (!answer.trouble) view.edit = null;
            draw(document.getElementById("devices-new") ? "devices-new" : "");
            break;
          }
          case "devices-log":
            await readLog();
            break;
          case "devices-examine":
            view.examining = true;
            draw();
            view.report = (await call("examine").finally(() => { view.examining = false; })).report || null;
            draw("devices-examine");
            break;
          case "devices-reveal":
            await call("reveal");
            break;
          case "devices-copy":
            await navigator.clipboard.writeText(data.text);
            toast(t("copied"));
            break;
          default:
            return false;
        }
      } catch (error) {
        toast(error.message, true);
        draw();
      }
      return true;
    }
    function wire() {
      const node = root();
      if (!node || node.wired) return;
      node.wired = true;
      node.querySelectorAll("select").forEach(InlineSelect.attach);
      tick();
      node.addEventListener("input", ({ target }) => {
        const data = target.dataset;
        if (data.form) view.form[data.form] = target.value;
        if (data.asked) view.asked[data.asked][data.key] = target.value;
        if (data.edit) view.edit[data.edit] = target.value;
        if (data.labelFor) view.typed[data.labelFor] = target.value;
        if (["port", "name"].includes(data.config)) view.config[data.config] = target.value;
        if (data.labelFor && /[,\s]$/.test(target.value)) addLabel(target);
      });
      node.addEventListener("change", changed);
      node.addEventListener("keydown", (event) => {
        const { target, key } = event, data = target.dataset;
        if (key === "Enter" && data.labelFor && target.value.trim()) { event.preventDefault(); addLabel(target); }
        else if (key === "Backspace" && data.labelFor && !target.value && labelsOf(data.labelFor).length) { labelsOf(data.labelFor).pop(); draw(target.id); }
        else if (key === "Enter" && ["devices-target", "devices-name"].includes(target.id)) { event.preventDefault(); handle("devices-server", {}); }
        else if (key === "Enter" && target.id === "devices-code") { event.preventDefault(); handle("devices-code", {}); }
      });
    }
    async function changed({ target }) {
      if (view.drawing) return; // a browser may say so of a field that is only being drawn anew
      const data = target.dataset;
      try {
        if ("devicesOn" in data) {
          target.disabled = true;
          await call("enable", { on: target.checked });
          Object.assign(view, { tab: "list", adding: false, edit: null, log: null, report: null });
          draw("devices-on");
        } else if (data.devicesSwitch) {
          target.disabled = true;
          delete view.tried[data.devicesSwitch];
          await call("switch", { id: data.devicesSwitch, on: target.checked });
          draw(target.id);
        } else if ("devicesTrust" in data) view.edit.trust = target.value;
        else if ("devicesScreen" in data) view.edit.screen = target.value;
        else if ("devicesOnly" in data) {
          view.only = target.value;
          draw(target.id);
        } else if (data.config) {
          const value = target.type === "checkbox" ? (target.checked ? "on" : "off") : target.value.trim();
          delete view.config[data.config];
          const answer = await call("config", { values: { [data.config]: value } });
          view.html = answer.trouble ? "" : view.html;  // the field goes back to what holds
          draw();
        }
      } catch (error) {
        toast(error.message, true);
        view.html = "";
        draw();
      }
    }

    /* What runs out is counted down without drawing the page anew. */
    function tick() {
      clearInterval(view.timer);
      const count = () => {
        const nodes = [...(root()?.querySelectorAll("[data-until]") || [])];
        if (!nodes.length) return clearInterval(view.timer);
        for (const node of nodes) {
          const left = Math.max(0, Math.round(Number(node.dataset.until) - Date.now() / 1000)), time = `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}`;
          const text = node.dataset.words ? words(node.dataset.words, { time }) : time;
          if (node.textContent !== text) node.textContent = text;
          if (!left) {
            clearInterval(view.timer);
            setTimeout(load, 700);
          }
        }
      };
      count();
      view.timer = setInterval(count, 1000);
    }

    /* The app heard something of the hub: a device came or went, asks to be let in, was added. */
    function update(payload) {
      const before = new Set((view.data?.requests || []).map((one) => one.id)), { news, ...data } = payload;
      const begun = news?.line && view.way === "server" && view.form.target;  // another device came in while the user fills this in
      view.data = { ...data, trouble: data.trouble };
      const known = new Set(data.requests.map((one) => one.id));
      for (const id of Object.keys(view.asked)) if (!known.has(id)) delete view.asked[id];
      for (const one of data.machines) if (one.state === "trouble") delete view.tried[one.id];
      if (news?.added) {
        if (!begun) Object.assign(view, { adding: false, way: "", form: fresh() });
        toast(words("devicesAdded", { name: news.added }));
      }
      const came = data.requests.find((one) => !before.has(one.id));
      if (came && !shown()) toast(words("devicesRequestToast", { name: came.name }));
      if (shown()) draw();
    }
    return { page, handle, reset, update, unsaved: () => changedEdit() || begun(), flush, holds };
  } };
})();
