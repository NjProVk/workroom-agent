/* "Don't know what it will come to?" in Settings: pick a chat, a project or everything, and see what it
   would have cost with the provider and the model set here: on OpenRouter a column of the companies'
   table (provider_picker.js), elsewhere one sum at the model's public prices. The app counts the chat's
   requests again (bridge: what_if, sim_gui/services/what_if.py); the choice is one for the whole of
   Settings, so the other models' cards answer for the same chat.

   A place: { id, main, model(), host(), provider(), openRouter() } */
window.WhatIf = (function whatIf() {
  "use strict";
  const LOCAL = new Set(["llamacpp", "strata", "ollama"]);
  const MARKED = /^~?(anthropic|qwen)\//i; // these cache only where the request asks them to
  const TYPING = 700;

  return { create(host) {
    const { state, t, escape, icon, rpc, money, picker, cloudHost } = host;
    const places = new Map();
    const counted = new Map(); // the choice and the offers -> the app's answer, or null while asked
    const prices = new Map();  // model -> its public prices, or null while asked
    const typedPrices = new Map(); // model -> prices the user typed: there are no public ones
    let opened = null, choices = null, names = null, picked = "", others = [], typing = 0;

    /* Settings opened again: the chats may have grown since. */
    function fresh() {
      if (opened === state.settingsDraft) return;
      opened = state.settingsDraft;
      choices = null;
      counted.clear();
    }
    function chats() {
      if (choices) return choices;
      choices = { chats: [], projects: [], loading: true };
      rpc("what_if", {}).then((answer) => { choices = { chats: answer?.chats || [], projects: answer?.projects || [] }; })
        .catch(() => { choices = { chats: [], projects: [] }; }).finally(draw);
      return choices;
    }
    const basename = (path) => String(path).replace(/[\\/]+$/, "").split(/[\\/]/).pop() || path;
    const scope = () => (picked === "all" ? { scope: "all" } : picked.startsWith("project:")
      ? { scope: "project", project: picked.slice(8) } : { scope: "chat", id: picked.slice(5) });

    /* What the chosen chats come to at these offers' prices; null until the app has answered. */
    function count(offers) {
      if (!picked || !offers.length) return null;
      const args = { ...scope(), offers }, key = JSON.stringify(args);
      if (!counted.has(key)) {
        counted.set(key, null);
        rpc("what_if", args).then((answer) => counted.set(key, answer || { failed: true }))
          .catch(() => counted.set(key, { failed: true })).finally(redraw);
      }
      return counted.get(key);
    }
    function publicPrice(model) {
      if (!prices.has(model)) {
        prices.set(model, null);
        rpc("model_price", { model }).then((answer) => prices.set(model, answer || { ok: false, error: "network" }))
          .catch(() => prices.set(model, { ok: false, error: "network" })).finally(redraw);
      }
      return prices.get(model);
    }
    const PRICES = ["prompt", "completion", "cache_read", "cache_write", "context", "steps"];
    const offer = (key, row, cache = true) => ({ key, ...Object.fromEntries(PRICES.filter((name) => row[name] != null).map((name) => [name, row[name]])),
      ...(cache ? {} : { cache: false }) });
    const switched = (name) => document.querySelector(`[data-setting="${name}"]`)?.checked ?? state.settingsDraft[name] !== false;

    /* The companies' rows with what the chosen chats would have come to with each (provider_picker.js). */
    const companyOffers = (model, rows) => rows.filter((row) => row.prompt != null && row.completion != null)
      .map((row) => offer(row.tag, row, !MARKED.test(model) || switched("prompt_cache_marks")));
    function dress(model, rows) {
      const result = picked ? count(companyOffers(model, rows)) : null;
      return !result?.offers ? rows : rows.map((row) => {
        const one = result.offers[row.tag] || {};
        return { ...row, what_if: one.usd ?? null, what_if_note: one.small ? t("wiSmall")
          : one.compactions ? t("wiSqueezed").replace("{count}", one.compactions) : "" };
      });
    }

    const short = (value) => new Intl.NumberFormat(state.settings.language || "en", { notation: "compact", maximumFractionDigits: 1 }).format(value);
    const sum = (usd) => (usd ? "≈ " + money(usd) : t("orFree"));
    const line = (usd, name, note = "") => `<p class="wi-sum"><b>${escape(sum(usd))}</b><span>${escape(name)}</span>${note ? `<small>${escape(note)}</small>` : ""}</p>`;
    const says = (text, wait = false) => `<p class="wi-note">${wait ? `<span class="spinner"></span>` : ""}${escape(text)}</p>`;

    function facts(result) {
      const tokens = result.tokens || {};
      const parts = [["wiCalls", tokens.calls], ["wiCached", tokens.cached], ["wiFresh", tokens.fresh], ["wiWritten", tokens.written],
        ["wiAgents", result.agents], ["wiCompactions", result.compactions]].filter(([, value]) => value);
      return `<p class="wi-facts">${parts.map(([label, value]) => `<span>${escape(t(label))} <b>${escape(short(value))}</b></span>`).join("")}</p>` +
        (result.paid ? `<p class="wi-note">${escape(t("wiPaid").replace("{sum}", money(result.paid)))}</p>` : "") +
        (result.exact ? "" : says(t("wiRough")));
    }

    function withCompanies(place, model) {
      const rows = picker.rows(place.id), offers = companyOffers(model, rows);
      if (!offers.length) return rows.length ? says(t("wiUnknown")) : "";
      const result = count(offers);
      if (!result) return says(t("wiCounting"), true);
      if (result.failed) return says(t("wiFailed"));
      const able = rows.filter((row) => result.offers[row.tag]?.usd != null).sort((a, b) => result.offers[a.tag].usd - result.offers[b.tag].usd);
      const name = (row) => [row.name || row.tag, ...row.tag.split("/").slice(1)].join(" · ");
      const asked = picker.order(place.id).map((tag) => able.find((row) => row.tag === tag)).find(Boolean);
      if (!able.length) return says(t("wiSmall")) + facts(result);
      return (asked ? line(result.offers[asked.tag].usd, name(asked)) : "") +
        (asked === able[0] ? "" : line(result.offers[able[0].tag].usd, name(able[0]), t("wiCheapest"))) + facts(result);
    }

    function typedFields(model) {
      const row = typedPrices.get(model) || {};
      return says(t("wiUnknown")) + `<div class="wi-prices">${[["prompt", "orColInput"], ["cache_read", "orColCache"], ["completion", "orColOutput"]].map(([name, label]) =>
        `<label><span>${escape(t(label))}</span><input type="number" min="0" step="any" data-wi-price="${name}" data-wi-of="${escape(model)}" value="${escape(row[name] ?? "")}"></label>`).join("")}</div>`;
    }
    function withModel(place, model) {
      const listed = publicPrice(model);
      if (!listed) return says(t("wiCounting"), true);
      if (listed.error === "network") return says(t("orError_network"));
      const own = typedPrices.get(model), known = listed.ok || (own?.prompt != null && own?.completion != null);
      if (!known) return typedFields(model);
      const claude = /^https:\/\/api\.anthropic\.com/i.test(place.host());
      const result = count([offer("x", listed.ok ? listed : own, !claude || switched("claude_prompt_cache"))]);
      if (!result) return says(t("wiCounting"), true);
      if (result.failed) return says(t("wiFailed"));
      const one = result.offers.x || {}, atHome = LOCAL.has(place.provider()) || !cloudHost(place.host());
      const note = one.compactions ? t("wiSqueezed").replace("{count}", one.compactions) : "";
      return (atHome ? says(t("wiLocal")) : "") + (one.small ? says(t("wiSmall")) : line(one.usd, listed.ok ? listed.name || listed.id : model, note)) +
        facts(result) + (listed.ok ? says(t("wiSource").replace("{model}", listed.id)) : typedFields(model));
    }

    /* Other models beside the one set here: each at its public prices. */
    function compared() {
      if (!names) {
        names = [];
        rpc("model_names", {}).then((answer) => { names = answer?.models || []; draw(); }).catch(() => {});
      }
      const rows = others.map((model) => {
        const listed = publicPrice(model), result = listed?.ok ? count([offer("x", listed)]) : null, one = result?.offers?.x;
        const value = !listed || (listed.ok && !result) ? "…" : !listed.ok ? t(listed.error === "network" ? "orError_network" : "wiNoPrice")
          : !one ? t("wiFailed") : one.small ? t("wiSmall") : sum(one.usd);
        return { model, name: listed?.name || model, usd: one?.usd ?? Infinity, value, note: one?.compactions ? t("wiSqueezed").replace("{count}", one.compactions) : "" };
      }).sort((a, b) => a.usd - b.usd);
      return `<div class="wi-others">${rows.map((row) => `<div class="wi-other" title="${escape(row.model)}"><span>${escape(row.name)}</span>${row.note ? `<small>${escape(row.note)}</small>` : ""}<b>${escape(row.value)}</b>` +
        `<button type="button" class="icon-button small" data-wi-remove="${escape(row.model)}" title="${escape(t("orRemove"))}" aria-label="${escape(t("orRemove"))}: ${escape(row.name)}">${icon("close")}</button></div>`).join("")}` +
        `<input type="text" data-wi-model list="wi-models" placeholder="${escape(t("wiCompare"))}" aria-label="${escape(t("wiCompare"))}" autocomplete="off" spellcheck="false">` +
        `<datalist id="wi-models">${names.map((row) => `<option value="${escape(row.id)}">${escape(row.name)}</option>`).join("")}</datalist></div>`;
    }

    function inner(place) {
      const { chats: list, projects, loading } = chats(), current = list.find((row) => row.id === state.current?.id);
      const option = (value, label) => `<option value="${escape(value)}" ${value === picked ? "selected" : ""}>${escape(label)}</option>`;
      const title = (row) => option("chat:" + row.id, row.title || t("untitled"));
      const group = (label, rows) => (rows.length ? `<optgroup label="${escape(t(label))}">${rows.join("")}</optgroup>` : "");
      const model = place.model();
      const choice = !list.length ? (loading ? "" : says(t("wiEmpty")))
        : `<select data-wi-pick aria-label="${escape(t("wiPick"))}">${option("", t("wiPick"))}${option("all", t("wiAll"))}` +
          group("wiCurrent", current ? [title(current)] : []) +
          group("wiProjects", projects.map((row) => option("project:" + row.project, `${basename(row.project)} (${row.chats})`))) +
          group("wiChats", list.filter((row) => row !== current).map(title)) + `</select>`;
      const body = !picked || !list.length ? "" : !model ? says(t("wiNoModel")) : place.openRouter() ? withCompanies(place, model) : withModel(place, model);
      return `<div class="wi-head"><div><strong>${escape(t("wiTitle"))}</strong><small>${escape(t("wiHelp"))}</small></div>${choice}</div>` +
        (body || (picked && place.main) ? `<div class="wi-body">${body}${picked && place.main ? compared() : ""}</div>` : "");
    }

    /* drawn: the place as the draft has it, while the page it is on is not on the screen yet. */
    function markup(place, indexing = false, drawn = place) {
      if (indexing) return `<div class="what-if"><strong>${escape(t("wiTitle"))}</strong><small>${escape(t("wiHelp"))}</small></div>`;
      fresh();
      places.set(place.id, place);
      return `<div class="what-if" data-what-if="${escape(place.id)}">${inner({ ...place, ...drawn })}</div>`;
    }
    function draw() {
      if (!state.settingsDraft) return;
      for (const root of document.querySelectorAll("[data-what-if]")) {
        const place = places.get(root.dataset.whatIf);
        if (!place) continue;
        const at = root.contains(document.activeElement) ? document.activeElement : null;
        const name = at && ["data-wi-model", "data-wi-price"].find((attribute) => at.hasAttribute(attribute));
        const value = name && at.getAttribute(name), typed = name ? at.value : "";
        const chose = at?.classList.contains("inline-select-trigger");
        window.InlineSelect?.close();
        root.innerHTML = inner(place);
        root.querySelectorAll("select").forEach((select) => window.InlineSelect?.attach(select));
        const again = name ? root.querySelector(value ? `[${name}="${value}"]` : `[${name}]`) : chose ? root.querySelector(".inline-select-trigger") : null;
        if (again && name) again.value = typed;
        again?.focus({ preventScroll: true });
      }
    }
    /* A figure has come: the blocks and the companies' tables show it. */
    function redraw() {
      draw();
      for (const id of places.keys()) picker.redraw(id);
    }

    const on = (name, handler) => document.addEventListener(name, (event) => {
      if (event.target.closest?.("[data-what-if]") && state.settingsDraft) handler(event, event.target);
    }, true);
    on("change", (event, target) => {
      event.stopPropagation(); // asking what a chat costs changes no setting
      if (target.hasAttribute("data-wi-pick")) {
        picked = target.value;
        redraw();
      } else if (target.hasAttribute("data-wi-model")) compare(target);
      else if (target.dataset.wiPrice) {
        const value = target.value === "" ? null : Math.max(0, Number(target.value) || 0);
        typedPrices.set(target.dataset.wiOf, { ...typedPrices.get(target.dataset.wiOf), [target.dataset.wiPrice]: value });
        setTimeout(redraw); // the next field takes the focus first
      }
    });
    on("input", (event) => event.stopPropagation());
    on("keydown", (event, target) => {
      if (event.key !== "Enter" || !target.hasAttribute("data-wi-model")) return;
      event.preventDefault();
      compare(target);
    });
    on("click", (event, target) => {
      const remove = target.closest("[data-wi-remove]");
      if (!remove) return;
      others = others.filter((model) => model !== remove.dataset.wiRemove);
      draw();
    });
    function compare(field) {
      const model = field.value.trim();
      field.value = "";
      if (!model || others.includes(model)) return;
      others = [...others, model];
      draw();
    }
    // The model, its address or its cache changed on the page: the sum is another one.
    const matters = '[data-setting="model"],[data-ext="model"],[data-setting="ollama_host"],[data-ext="host"],[data-setting="claude_prompt_cache"],[data-setting="prompt_cache_marks"]';
    for (const name of ["input", "change"]) document.addEventListener(name, (event) => {
      if (!picked || !event.target.matches?.(matters)) return;
      clearTimeout(typing);
      typing = setTimeout(redraw, name === "change" ? 0 : TYPING);
    }, true);

    return { markup, dress, draw };
  } };
})();
