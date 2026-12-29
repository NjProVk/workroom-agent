/* Which of the companies that serve a model on OpenRouter get its requests: a table to compare them in
   (price, the price of what is read from the cache, speed, context, and a shield: what a company does
   with a request) and, above it, the chosen ones in the order they are asked, and whether only those
   are asked that keep nothing. One picker for the chat's own model (openrouter.js) and for each of the
   other models (external.js); each says through its binding where the choice is kept.

   A binding: { id, model(), row(), capture(), request(), mark(key), others() }
     row       the object that holds openrouter_order, openrouter_fallbacks and openrouter_zdr
     capture   takes the page's fields into the draft, before a part of the page is drawn anew
     request   what else the app needs to ask OpenRouter (an other model's own key)
     mark      what says that one of the two choices is not as it comes
     others    the other models that are asked without the rule "only those who keep nothing" */
window.ProviderPicker = (function providerPicker() {
  "use strict";
  const TAG = /^[a-z0-9][a-z0-9._/-]{0,80}$/;
  const MODEL = /^~?[\w.-]+\/[\w.:-]+$/;
  const TYPING = 700; // the list is asked for once the model's ID has been left alone this long

  return { create(host) {
    const { state, t, escape, icon, rpc } = host;
    const bindings = new Map(); // picker id -> its binding, as of the last drawing
    const lists = new Map();    // picker id + model -> { endpoints, named, rules, error, detail, loading, asking }
    const views = new Map();    // picker id -> { query, precision, quiet, sort, down }
    let typing = 0, dragged = null;

    /* What a company does with a request (services/openrouter_privacy.py), by shape as well as by colour. */
    const SIGNS = { none: '<path d="m9 12 2.2 2.2L15 10"/>', safety: '<path d="M9.4 12h5.2"/>', keeps: '<path d="M12 8.2v4.3M12 15.7v.01"/>',
      trains: '<path d="m9.8 9.8 4.4 4.4m0-4.4-4.4 4.4"/>', unsure: '<path d="M10.2 9.7a1.9 1.9 0 1 1 2.7 1.8c-.6.3-.9.6-.9 1.3M12 15.7v.01"/>' };
    const sign = (name) => `<svg class="pp-sign ${name}" viewBox="4 2 16 20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">` +
      `<path d="M12 3 5 6v5c0 4.6 2.9 8.3 7 10 4.1-1.7 7-5.4 7-10V6z"/>${SIGNS[name]}</svg>`;
    // Who gets a request with the rule "only those who keep nothing" (the request's zdr): OpenRouter lets in those too that keep it only against abuse.
    const fits = (rule) => ["none", "safety"].includes(rule?.state);

    const COLUMNS = [
      // What a chat the user picked would have come to with each company (what_if.js).
      { key: "what_if", label: "wiColumn", best: "low", money: true, show: (value, digits) => (value ? "≈ " + host.money(value, digits) : t("orFree")) },
      { key: "prompt", label: "orColInput", best: "low", money: true, show: money },
      { key: "cache_read", label: "orColCache", best: "low", money: true, show: money },
      { key: "completion", label: "orColOutput", best: "low", money: true, show: money },
      { key: "throughput", label: "orColSpeed", best: "high", show: (value) => String(Math.round(value)), fold: 1 },
      { key: "latency", label: "orColLatency", best: "low", show: (value) => `${seconds(value)} ${t("secondsShort")}`, fold: 2 },
      { key: "context", label: "orColContext", best: "", show: size, fold: 1 },
      { key: "uptime", label: "orColUptime", best: "", show: (value) => `${Math.floor(value)}%`, fold: 2 },
    ];
    /* Seconds to the first token: hundredths under one, tenths under ten. */
    function seconds(value) {
      const digits = value < 1 ? 2 : value < 10 ? 1 : 0;
      return value.toLocaleString(state.settings.language || "en", { minimumFractionDigits: digits, maximumFractionDigits: digits });
    }
    /* Dollars per million tokens. A column has as many digits as its most exact price needs, so the
       prices under each other compare at a glance. */
    function money(value, digits) {
      return value === 0 ? t("orFree") : value.toLocaleString(state.settings.language || "en", { minimumFractionDigits: digits, maximumFractionDigits: digits });
    }
    /* Sums of a chat: cents, and more digits only where the cheapest is less than ten of them. */
    const sumDigits = (low) => (low >= 0.1 || !low ? 2 : low >= 0.01 ? 3 : 4);
    function digitsFor(values) {
      const exact = (value) => (String(Number(value.toFixed(value < 0.01 ? 4 : value < 1 ? 3 : 2))).split(".")[1] || "").length;
      return Math.max(2, ...values.filter(Boolean).map(exact));
    }
    function size(value) {
      return value >= 1e6 ? `${Number((value / 1e6).toFixed(1))}M` : `${Math.round(value / 1000)}K`;
    }
    const known = (value) => value != null && Number.isFinite(Number(value));
    const view = (id) => {
      if (!views.has(id)) views.set(id, { query: "", precision: "", quiet: false, sort: "", down: false });
      return views.get(id);
    };
    const listKey = (id, model) => id + "\n" + model;
    const order = (binding) => (binding.row().openrouter_order ||= []);
    /* "inference-net/fp8/us": the company is named beside it, and the precision has a place of its own. */
    const variant = (row) => row.tag.split("/").slice(1).filter((part) => part !== row.quantization).join(" · ");
    const precise = (row) => (row.quantization && row.quantization !== "unknown" ? row.quantization : "");

    function chosenStrip(binding, endpoints) {
      const tags = order(binding);
      if (!tags.length) return `<p class="pp-none">${escape(t("orNoneChosen"))}</p>`;
      const byTag = new Map(endpoints.map((row) => [row.tag, row]));
      return `<div class="pp-order"><span class="pp-order-label">${escape(t("orOrder"))}</span><div class="pp-chips" role="list">` +
        tags.map((tag, index) => {
          const row = byTag.get(tag), detail = row ? Way.dots(variant(row), precise(row)) : "";
          return `<span class="pp-chip${binding.row().openrouter_zdr && row?.rule && !fits(row.rule) ? " barred" : ""}" role="listitem" tabindex="0" draggable="true" data-pp-chip="${escape(tag)}" title="${escape(tag)} — ${escape(t("orOrderHelp"))}">` +
            `<b>${index + 1}</b><span>${escape(row?.name || tag)}</span>${detail ? `<small>${escape(detail)}</small>` : ""}` +
            `<button type="button" data-pp-remove="${escape(tag)}" tabindex="-1" title="${escape(t("orRemove"))}" aria-label="${escape(t("orRemove"))}: ${escape(tag)}">${icon("close")}</button></span>`;
        }).join("") +
        `</div>${tags.length > 1 ? `<button type="button" class="pp-clear" data-pp-clear>${escape(t("orClear"))}</button>` : ""}${fallbacks(binding)}</div>`;
    }
    /* What OpenRouter does when none of the chosen ones can answer (the request's allow_fallbacks): both
       ways said, under the chosen ones it is about. */
    function fallbacks(binding) {
      const others = binding.row().openrouter_fallbacks !== false, group = `pp-fallbacks-${binding.id}`;
      const way = (value, label) => `<label class="pp-way"><input type="radio" name="${escape(group)}" data-pp-fallbacks="${value}"` +
        `${(value === "on") === others ? " checked" : ""}><span>${escape(t(label))}</span></label>`;
      return `<div class="pp-fallbacks" role="radiogroup" aria-label="${escape(t("orFallbacksWhen"))}">` +
        `<span class="pp-order-label">${escape(t("orFallbacksWhen"))}</span>${way("on", "orFallbacksOthers")}${way("off", "orFallbacksError")}` +
        `<small>${escape(t("orFallbacksParam")).replace("{name}", "<code>allow_fallbacks</code>")}</small>${binding.mark?.("openrouter_fallbacks") || ""}</div>`;
    }
    /* Whether only those are asked that keep nothing of a request: said of any company, chosen or not, and of any model. */
    function asking(binding, endpoints) {
      const row = binding.row(), only = !!row.openrouter_zdr, group = `pp-asking-${binding.id}`, ruled = endpoints.some((one) => one.rule);
      const way = (value, label) => `<label class="pp-way"${value === "on" ? ' data-switch="openrouter_zdr"' : ""}><input type="radio" name="${escape(group)}" data-pp-zdr="${value}"` +
        `${(value === "on") === only ? " checked" : ""}><span${value === "on" ? " data-label" : ""}>${escape(t(label))}</span></label>`;
      const chosen = order(binding).map((tag) => endpoints.find((one) => one.tag === tag)).filter((one) => one?.rule), barred = chosen.filter((one) => !fits(one.rule));
      const nobody = only && ruled && !endpoints.some((one) => fits(one.rule));
      const listed = (rows) => new Intl.ListFormat(state.settings.language || "en", { type: "conjunction" }).format([...new Set(rows.map((one) => one.name || one.model || one.tag))]);
      const wrong = nobody ? t("orAskNobody") : !only || !barred.length ? ""
        : barred.length === order(binding).length && row.openrouter_fallbacks === false ? t("orAskAllBarred") : t("orAskBarred").replace("{names}", listed(barred));
      const others = only ? binding.others?.() || [] : [];
      return `<div class="pp-fallbacks pp-asking" role="radiogroup" aria-label="${escape(t("orAskWhom"))}">` +
        `<span class="pp-order-label">${escape(t("orAskWhom"))}</span>${way("off", "orAskAny")}${way("on", "orAskNone")}` +
        `<small><span data-help>${escape(t("orAskParam")).replace("{name}", "<code>zdr</code>")}</span>${endpoints.some((one) => one.rule?.state === "safety") ? " " + escape(t("orAskSafety")) : ""}</small>` +
        `${binding.mark?.("openrouter_zdr") || ""}${wrong ? `<p class="pp-wrong" role="status">${escape(wrong)}</p>` : ""}` +
        `${others.length ? `<p class="pp-others">${escape(t("orAskOthers").replace("{names}", listed(others)))} <button type="button" class="link-button" data-pp-zdr-all>${escape(t("orAskOthersToo"))}</button></p>` : ""}</div>`;
    }

    function rowsShown(id, endpoints) {
      const { query, precision, quiet, sort, down } = view(id);
      const words = query.toLowerCase().split(/\s+/).filter(Boolean);
      const rows = endpoints.filter((row) => (!precision || precise(row) === precision) && (!quiet || !row.rule || row.rule.state === "none") &&
        words.every((word) => `${row.name} ${row.tag} ${precise(row)}`.toLowerCase().includes(word)));
      if (!sort) return rows;
      // What OpenRouter does not say comes last, whichever way the column is sorted.
      const value = (row) => (sort === "name" ? String(row.name || row.tag).toLowerCase() : known(row[sort]) ? Number(row[sort]) : null);
      return rows.map((row) => [value(row), row]).sort(([a], [b]) =>
        a === b ? 0 : a === null ? 1 : b === null ? -1 : (a < b ? -1 : 1) * (down ? -1 : 1)).map(([, row]) => row);
    }

    function table(binding, endpoints) {
      const id = binding.id, { sort, down } = view(id);
      // In a narrow window a chat's sum stands for the prices it is made of.
      const summed = endpoints.some((row) => known(row.what_if));
      const columns = COLUMNS.filter((column) => endpoints.some((row) => known(row[column.key])))
        .map((column) => (summed && ["prompt", "completion"].includes(column.key) ? { ...column, fold: 1 } : column));
      const best = {}, digits = {}, most = Math.max(0, ...endpoints.map((row) => Number(row.context) || 0));
      for (const column of columns) {
        const values = endpoints.filter((row) => known(row[column.key])).map((row) => Number(row[column.key]));
        const low = Math.min(...values), high = Math.max(...values);
        if (column.money) digits[column.key] = column.key === "what_if" ? sumDigits(low) : digitsFor(values);
        if (column.best && low !== high) best[column.key] = column.best === "low" ? low : high;
      }
      const head = (key, label, fold) => `<th class="${key === "name" ? "pp-company" : "pp-number"}${fold ? ` pp-fold-${fold}` : ""}" scope="col"` +
        ` aria-sort="${sort === key ? (down ? "descending" : "ascending") : "none"}"><button type="button" data-pp-sort="${key}">${escape(t(label))}` +
        `${sort === key ? `<i>${down ? "↓" : "↑"}</i>` : ""}</button></th>`;
      const rows = rowsShown(id, endpoints), tags = order(binding), only = !!binding.row().openrouter_zdr;
      const body = rows.map((row) => {
        const place = tags.indexOf(row.tag), detail = variant(row), does = row.rule ? t("orKeeps_" + row.rule.state) : "";
        return `<tr data-pp-row="${escape(row.tag)}" class="${place >= 0 ? "chosen" : ""}${only && row.rule && !fits(row.rule) ? " barred" : ""}" title="${escape(row.tag)}">` +
          `<td class="pp-pick"><label><input type="checkbox" data-or-tag="${escape(row.tag)}" ${place >= 0 ? "checked" : ""} aria-label="${escape(row.name || row.tag)} (${escape(row.tag)})${does ? escape(", " + does) : ""}">` +
          `<span>${place >= 0 ? place + 1 : ""}</span></label></td>` +
          `<td class="pp-company"><strong>${escape(row.name || row.tag)}</strong>` +
          // With the keyboard the row's own checkbox says it, and Enter there opens the same card.
          `${does ? `<button type="button" class="pp-shield" data-pp-shield tabindex="-1" title="" aria-label="${escape(row.name || row.tag)} (${escape(row.tag)}): ${escape(does)}">${sign(row.rule.state)}</button>` : ""}` +
          `${row.discount ? `<em class="pp-off" title="${escape(t("orDiscount"))}"><bdi dir="ltr">−${row.discount}%</bdi></em>` : ""}${detail ? `<small>${escape(detail)}</small>` : ""}` +
          `${precise(row) ? `<em>${escape(precise(row))}</em>` : ""}${row.tools === false ? `<em class="bad">${escape(t("orNoTools"))}</em>` : ""}</td>` +
          columns.map((column) => {
            const raw = row[column.key], value = Number(raw);
            const mark = !known(raw) ? "none" : value === best[column.key] ? "best"
              : column.key === "uptime" ? (value < 95 ? "bad" : value < 99 ? "warn" : "")
                : column.key === "context" && value < most / 2 ? "warn" : "";
            const note = column.key === "what_if" && row.what_if_note ? ` title="${escape(row.what_if_note)}"` : "";
            return `<td class="pp-number${column.fold ? ` pp-fold-${column.fold}` : ""} ${mark}"${note}>${known(raw) ? escape(column.show(value, digits[column.key])) : "—"}</td>`;
          }).join("") + `</tr>`;
      }).join("");
      return `<div class="pp-scroll"><table><thead><tr><th class="pp-pick"></th>${head("name", "orColCompany")}` +
        `${columns.map((column) => head(column.key, column.label, column.fold)).join("")}</tr></thead><tbody>${body}</tbody></table>` +
        `${rows.length ? "" : `<p class="pp-empty">${escape(t("orNoMatch"))}</p>`}${addOffer(binding, endpoints)}</div>` +
        legend(endpoints) + `<p class="pp-note">${escape(t("orPricesNote"))}</p>`;
    }
    function legend(endpoints) {
      const there = Object.keys(SIGNS).filter((name) => endpoints.some((row) => row.rule?.state === name));
      return there.length ? `<ul class="pp-legend">${there.map((name) => `<li>${sign(name)}${escape(t("orKeeps_" + name))}</li>`).join("")}</ul>` : "";
    }
    /* A tag typed into the search that no company here has: it can be chosen all the same. */
    function addOffer(binding, endpoints) {
      const tag = view(binding.id).query.trim().toLowerCase();
      if (!tag || /\s/.test(tag) || !TAG.test(tag) || order(binding).includes(tag) || endpoints.some((row) => row.tag === tag)) return "";
      if (rowsShown(binding.id, endpoints).length && !tag.includes("/")) return "";
      return `<button type="button" class="pp-add" data-pp-add="${escape(tag)}">${icon("plus")}${escape(t("orAddTag").replace("{tag}", tag))}</button>`;
    }

    const dressed = (model, endpoints) => (host.whatIf && endpoints.length ? host.whatIf().dress(model, endpoints) : endpoints);

    function inner(binding) {
      const id = binding.id, model = binding.model(), list = lists.get(listKey(id, model));
      const endpoints = dressed(model, list?.endpoints || []).map((row) => (list.rules?.[row.tag] ? { ...row, rule: list.rules[row.tag] } : row));
      const { query, precision, quiet } = view(id), quietOnes = endpoints.filter((row) => row.rule?.state === "none").length;
      const precisions = [...new Set(endpoints.map(precise).filter(Boolean))].sort();
      const shown = rowsShown(id, endpoints).length;
      const failure = list?.error ? (t("orError_" + list.error) === "orError_" + list.error ? list.error : t("orError_" + list.error)) + (list.detail ? `: ${list.detail}` : "") : "";
      const state_ = !model ? `<p class="pp-empty pp-waits">${escape(t("orNoModel"))}</p>`
        : !MODEL.test(model) ? `<p class="pp-empty pp-needs">${escape(t("orError_model"))}</p>`
          : list?.loading && !endpoints.length ? `<p class="pp-empty"><span class="spinner"></span>${escape(t("orLoading"))}</p>`
            : failure ? `<p class="pp-empty pp-needs">${escape(failure)}</p>`
              : list && !endpoints.length ? `<p class="pp-empty">${escape(t("orNone"))}</p>` : "";
      return chosenStrip(binding, endpoints) + asking(binding, endpoints) +
        `<div class="pp-box${list?.loading ? " loading" : ""}"><div class="pp-bar"><label class="pp-search">${icon("search")}` +
        `<input type="text" data-pp-search value="${escape(query)}" placeholder="${escape(t("orSearch"))}" aria-label="${escape(t("orSearch"))}" autocomplete="off" spellcheck="false"></label>` +
        (precisions.length > 1 ? `<select data-pp-precision aria-label="${escape(t("orAnyPrecision"))}"><option value="">${escape(t("orAnyPrecision"))}</option>` +
          `${precisions.map((name) => `<option value="${escape(name)}" ${name === precision ? "selected" : ""}>${escape(name)}</option>`).join("")}</select>` : "") +
        (quiet || (quietOnes && quietOnes < endpoints.length) ? `<select data-pp-quiet aria-label="${escape(t("orKeepsFilter"))}"><option value="">${escape(t("orKeepsAny"))}</option>` +
          `<option value="none" ${quiet ? "selected" : ""}>${escape(t("orKeepsNothing"))}</option></select>` : "") +
        (endpoints.length ? `<span class="pp-count">${escape(t("orCount").replace("{shown}", shown).replace("{count}", endpoints.length))}</span>` : "") +
        `<button type="button" class="icon-button small" data-pp-reload ${!MODEL.test(model) || list?.loading ? "disabled" : ""} title="${escape(t("orReload"))}" aria-label="${escape(t("orReload"))}">${icon("refresh")}</button></div>` +
        (endpoints.length ? table(binding, endpoints) : state_ + addOffer(binding, endpoints)) + `</div>`;
    }

    /* The picker's markup for a page being drawn; the list of companies is asked for by itself. */
    function markup(binding, indexing = false) {
      if (indexing) return `<div class="setting-toggle"><span data-label>${escape(t("orAskNone"))}</span><small data-help>${escape(t("orAskParam").replace("{name}", "zdr"))}</small><input type="checkbox" data-setting="openrouter_zdr"></div>`;
      bindings.set(binding.id, binding);
      setTimeout(() => load(binding.id));
      return `<div class="provider-picker" data-picker="${escape(binding.id)}">${inner(binding)}</div>`;
    }
    const rootOf = (id) => document.querySelector(`[data-picker="${CSS.escape(id)}"]`);

    /* Draw one picker anew in its place: the focus stays where it is, and so does the list, unless it
       is another list now (sorted, searched): that one is read from its top. */
    function draw(id, fromTop = false) {
      const root = rootOf(id), binding = bindings.get(id);
      if (!root || !binding || !state.settingsDraft || !binding.row()) return;
      binding.capture?.();
      hideCard();
      const at = root.contains(document.activeElement) ? document.activeElement : null;
      const name = at && ["data-pp-search", "data-or-tag", "data-pp-sort", "data-pp-chip", "data-pp-precision", "data-pp-quiet", "data-pp-zdr", "data-pp-fallbacks", "data-pp-reload"].find((attribute) => at.hasAttribute(attribute));
      const value = name && at.getAttribute(name), cursor = name === "data-pp-search" ? [at.selectionStart, at.selectionEnd] : null;
      const top = root.querySelector(".pp-scroll")?.scrollTop || 0;
      root.innerHTML = inner(binding);
      root.querySelectorAll("select").forEach((select) => window.InlineSelect?.attach(select));
      const scroll = root.querySelector(".pp-scroll");
      if (scroll) scroll.scrollTop = fromTop ? 0 : top;
      if (!name) return;
      const again = root.querySelector(value ? `[${name}="${CSS.escape(value)}"]` : `[${name}]`);
      again?.focus({ preventScroll: true });
      if (cursor && again) again.setSelectionRange(...cursor);
    }

    async function load(id, fresh = false) {
      const binding = bindings.get(id), model = binding?.row() ? binding.model() : "";
      if (!rootOf(id) || !MODEL.test(model)) return;
      const key = listKey(id, model), before = lists.get(key);
      if (before && !fresh && !before.rules) ask(id, key); // it did not say the last time
      if (before?.loading || (before && !fresh)) return;
      lists.set(key, { endpoints: before?.endpoints || [], rules: before?.rules, loading: true });
      draw(id);
      try {
        const answer = await rpc("openrouter_endpoints", { model, ...(binding.request?.() || {}), ...(fresh ? { fresh: true } : {}) });
        lists.set(key, { endpoints: answer?.endpoints || [], named: answer?.id || model, rules: before?.rules, error: answer?.ok ? "" : answer?.error || "network", detail: answer?.detail || "" });
        ask(id, key, fresh);
      } catch (error) {
        lists.set(key, { endpoints: before?.endpoints || [], error: "network", detail: error.message });
      }
      draw(id);
      host.whatIf?.().draw();
    }

    /* What those companies do with a request comes a moment after the table, which does not wait for it: without an answer there are no shields. */
    async function ask(id, key, fresh = false) {
      const list = lists.get(key);
      if (list.loading || list.asking || !list.endpoints.length) return;
      list.asking = true;
      const answer = await rpc("openrouter_privacy", { model: list.named, tags: list.endpoints.map((row) => row.tag), ...(fresh ? { fresh: true } : {}) }).catch(() => null);
      list.asking = false;
      if (!answer?.ok || lists.get(key) !== list) return;
      list.rules = answer.offers;
      draw(id);
    }

    /* The card of a shield: what the company keeps, for how long, whether it learns from it and looks it through. It comes with the
       pointer over the shield and with the keyboard on the row; a press, or Enter on the row, leaves it open. */
    let card = null, coming = 0, going = 0;
    const cardShown = () => (card?.isConnected ? card : null); // it goes with a page that is drawn anew
    function hideCard() {
      clearTimeout(coming);
      clearTimeout(going);
      card?.remove();
      card = null;
      coming = 0;
    }
    function told(row, rule) {
      const language = state.settings.language || "en", yes = (value) => t(value ? "orCardYes" : "orCardNo");
      const days = rule.days ? new Intl.NumberFormat(language, { style: "unit", unit: "day", unitDisplay: "long" }).format(rule.days) : t("orCardNoTerm");
      const keeps = { none: yes(false), safety: t("orCardSafety"), keeps: `${yes(true)}, ${days}`, trains: `${yes(true)}, ${days}` }[rule.state];
      const rows = [[t("orCardKeeps"), keeps], [t("orCardTrains"), "trains" in rule ? yes(rule.trains) : ""], [t("orCardModerates"), "moderates" in rule ? t(rule.moderates ? "orCardModeratesYes" : "orCardModeratesNo") : ""]];
      const country = rule.country ? new Intl.DisplayNames(language, { type: "region", fallback: "code" }).of(rule.country) : "";
      return `<header>${sign(rule.state)}<strong>${escape(rule.title || row.name || row.tag)}</strong>${country ? `<small>${escape(country)}</small>` : ""}</header><div id="pp-card-text">` +
        (rule.state === "unsure" ? `<p>${escape(t("orCardUnsure"))}</p>` : `<dl>${rows.filter(([, said]) => said).map(([name, said]) => `<dt>${escape(name)}</dt><dd>${escape(said)}</dd>`).join("")}</dl>`) +
        `</div><footer>${escape(t("orCardSource"))}${rule.link ? ` <a href="${escape(rule.link)}" aria-describedby="pp-card-text">${escape(t("orCardRules"))}</a>` : ""}</footer>`;
    }
    function showCard(id, tag, into = false) { // into: the focus goes with it
      const root = rootOf(id), at = root?.querySelector(`[data-pp-row="${CSS.escape(tag)}"] .pp-shield`);
      const list = lists.get(listKey(id, bindings.get(id)?.model() || "")), rule = list?.rules?.[tag];
      hideCard();
      if (!at || !rule) return;
      card = Object.assign(document.createElement("div"), { className: "pp-card", innerHTML: told(list.endpoints.find((row) => row.tag === tag), rule) });
      card.dataset.tag = tag;
      card.open = into;
      card.tabIndex = -1;
      card.setAttribute("role", "group");
      card.setAttribute("aria-label", rule.title || tag);
      card.setAttribute("aria-describedby", "pp-card-text");
      root.append(card);
      placeCard();
      if (into) (card.querySelector("a") || card).focus({ preventScroll: true });
    }
    /* Beside its shield, in the page's pixels whatever the interface's scale (UiZoom): under it, or over it when the page has no room there.
       False when the shield has been scrolled out of sight. */
    function placeCard() {
      const root = card.parentElement, at = root.querySelector(`[data-pp-row="${CSS.escape(card.dataset.tag)}"] .pp-shield`), page = UiZoom.page;
      const frame = root.getBoundingClientRect(), spot = at.getBoundingClientRect(), list = at.closest(".pp-scroll").getBoundingClientRect();
      if (spot.bottom < list.top || spot.top > list.bottom) return false;
      let seen = root.parentElement;
      while (seen && !/auto|scroll/.test(getComputedStyle(seen).overflowY)) seen = seen.parentElement;
      const view = (seen || document.documentElement).getBoundingClientRect(), high = card.offsetHeight + 14;
      const start = getComputedStyle(root).direction === "rtl" ? page(spot.right - frame.left) + 18 - card.offsetWidth : page(spot.left - frame.left) - 18;
      const over = page(view.bottom - spot.bottom) < high && page(spot.top - view.top) > high;
      card.style.left = Math.max(0, Math.min(root.offsetWidth - card.offsetWidth, start)) + "px";
      card.style.top = (over ? page(spot.top - frame.top) - high + 7 : page(spot.bottom - frame.top) + 7) + "px";
      return true;
    }

    /* The model's ID is being typed: what was shown belongs to another model already. */
    function modelTyped(id) {
      draw(id);
      clearTimeout(typing);
      typing = setTimeout(() => load(id), TYPING);
    }

    function choose(id, tags) {
      const binding = bindings.get(id);
      binding.capture?.();
      binding.row().openrouter_order = [...new Set(tags)];
      state.settingsTouched = true;
      draw(id);
      host.whatIf?.().draw();
    }
    const toggle = (id, tag, on) => {
      const rest = order(bindings.get(id)).filter((item) => item !== tag);
      choose(id, on ? [...rest, tag] : rest);
    };
    function move(id, tag, before) {
      const tags = order(bindings.get(id)).filter((item) => item !== tag);
      tags.splice(before, 0, tag);
      choose(id, tags);
    }
    function add(id, typed, field) {
      const tag = typed.trim().toLowerCase();
      if (!tag) return;
      if (!TAG.test(tag)) {
        FieldWrong.show(field, t("orInvalid"));
        return;
      }
      view(id).query = "";
      toggle(id, tag, true);
    }

    const pickerAt = (event) => (event.target.closest ? event.target.closest("[data-picker]")?.dataset.picker : undefined);
    const on = (name, handler) => document.addEventListener(name, (event) => {
      const id = pickerAt(event);
      if (id !== undefined && bindings.has(id) && state.settingsDraft) handler(event, id);
    }, true);

    on("click", (event, id) => {
      const target = event.target, hit = (attribute) => target.closest(`[${attribute}]`);
      if (target.closest(".pp-card")) return; // its link opens in the browser
      if (hit("data-pp-shield")) {
        const tag = hit("data-pp-row").dataset.ppRow;
        if (cardShown()?.open && card.dataset.tag === tag) hideCard();
        else {
          showCard(id, tag, !event.detail); // pressed by a key or a screen reader, not by a pointer
          if (card) card.open = true;
        }
      } else if (hit("data-pp-zdr-all")) {
        for (const row of bindings.get(id).others()) row.openrouter_zdr = true;
        state.settingsTouched = true;
        draw(id);
        rootOf(id).querySelector('[data-pp-zdr="on"]').focus({ preventScroll: true });
      } else if (hit("data-pp-remove")) toggle(id, hit("data-pp-remove").dataset.ppRemove, false);
      else if (hit("data-pp-clear")) choose(id, []);
      else if (hit("data-pp-add")) add(id, hit("data-pp-add").dataset.ppAdd);
      else if (hit("data-pp-reload")) load(id, true);
      else if (hit("data-pp-sort")) {
        const shown = view(id), key = hit("data-pp-sort").dataset.ppSort, column = COLUMNS.find((item) => item.key === key);
        const first = column?.best === "high" || key === "context" || key === "uptime"; // the best on top at the first press
        if (shown.sort !== key) Object.assign(shown, { sort: key, down: first });
        else if (shown.down === first) shown.down = !first;
        else shown.sort = ""; // the third press: OpenRouter's own order again
        draw(id, true);
      } else if (hit("data-pp-row") && !target.closest("label")) {
        const tag = hit("data-pp-row").dataset.ppRow;
        toggle(id, tag, !order(bindings.get(id)).includes(tag));
      }
    });
    on("change", (event, id) => {
      const target = event.target;
      if (target.dataset.orTag) toggle(id, target.dataset.orTag, target.checked);
      else if (target.dataset.ppFallbacks) {
        const binding = bindings.get(id);
        binding.capture?.();
        binding.row().openrouter_fallbacks = target.dataset.ppFallbacks === "on";
        state.settingsTouched = true;
        draw(id);
      } else if (target.dataset.ppZdr) {
        const binding = bindings.get(id);
        binding.capture?.();
        binding.row().openrouter_zdr = target.dataset.ppZdr === "on";
        state.settingsTouched = true;
        draw(id);
      } else if (target.hasAttribute("data-pp-quiet")) {
        view(id).quiet = !!target.value;
        draw(id, true);
      } else if (target.hasAttribute("data-pp-precision")) {
        view(id).precision = target.value;
        draw(id, true);
      } else if (!target.hasAttribute("data-pp-search")) return; // a setting of the page itself
      event.stopPropagation(); // looking through the list changes no setting
    });
    on("input", (event, id) => {
      if (!event.target.hasAttribute("data-pp-search")) return;
      view(id).query = event.target.value;
      event.stopPropagation();
      draw(id, true);
    });
    // Over the shield it comes in a moment, and stays while the pointer is on it or on the card.
    document.addEventListener("pointerover", (event) => {
      const at = event.pointerType === "touch" ? null : event.target.closest?.(".pp-shield, .pp-card"), tag = at?.closest("[data-pp-row]")?.dataset.ppRow;
      if (!at && !card && !coming) return;
      clearTimeout(coming);
      clearTimeout(going);
      coming = 0;
      if (!at) {
        if (card && !card.open) going = setTimeout(hideCard, 180);
      } else if (at !== card && cardShown()?.dataset.tag !== tag) coming = setTimeout(() => showCard(pickerAt(event), tag), cardShown() ? 60 : 220);
    }, true);
    document.addEventListener("focusin", (event) => {
      const at = event.target, tag = at.dataset?.orTag;
      if (at.closest?.(".pp-card, .pp-shield")) return;
      hideCard();
      if (tag && at.matches(":focus-visible")) coming = setTimeout(() => showCard(pickerAt(event), tag), 350); // not while Tab goes by
    }, true);
    // The page takes it along with the table; the list of the companies moves under it.
    document.addEventListener("scroll", (event) => {
      if (cardShown() && event.target.classList?.contains("pp-scroll") && card.parentElement.contains(event.target) && !placeCard()) hideCard();
    }, true);
    window.addEventListener("resize", () => { if (cardShown() && !placeCard()) hideCard(); });
    document.addEventListener("pointerdown", (event) => { if (card && !event.target.closest?.(".pp-card, .pp-shield")) hideCard(); }, true);
    document.addEventListener("keydown", (event) => {
      if (event.key !== "Escape" || !cardShown()) return;
      event.preventDefault();
      event.stopPropagation(); // the card goes, the window stays
      const row = card.contains(document.activeElement) && card.parentElement.querySelector(`[data-or-tag="${CSS.escape(card.dataset.tag)}"]`);
      hideCard();
      if (row) row.focus({ preventScroll: true });
    }, true);
    on("keydown", (event, id) => {
      const target = event.target;
      if (event.key === "Enter" && target.dataset.orTag) {
        event.preventDefault();
        event.stopPropagation();
        showCard(id, target.dataset.orTag, true);
        return;
      }
      if (target.hasAttribute("data-pp-search")) {
        if (event.key === "Enter") {
          event.preventDefault();
          const binding = bindings.get(id), rows = rowsShown(id, lists.get(listKey(id, binding.model()))?.endpoints || []);
          if (rows.length === 1) toggle(id, rows[0].tag, !order(binding).includes(rows[0].tag));
          else if (!rows.length) add(id, target.value, target);
        } else if (event.key === "Escape" && target.value) {
          event.stopPropagation(); // the search is cleared, the window stays
          event.preventDefault();
          view(id).query = "";
          draw(id);
        }
        return;
      }
      const tag = target.dataset?.ppChip;
      if (!tag) return;
      const tags = order(bindings.get(id)), index = tags.indexOf(tag);
      const step = { ArrowLeft: -1, ArrowUp: -1, ArrowRight: 1, ArrowDown: 1 }[event.key];
      if (step) {
        event.preventDefault();
        const along = getComputedStyle(target).direction === "rtl" && event.key.match(/Left|Right/) ? -step : step;
        if (tags[index + along] !== undefined) move(id, tag, index + along);
      } else if (event.key === "Delete" || event.key === "Backspace") {
        event.preventDefault();
        toggle(id, tag, false);
      }
    });
    on("dragstart", (event, id) => {
      const chip = event.target.closest("[data-pp-chip]");
      if (!chip) return;
      dragged = { id, tag: chip.dataset.ppChip };
      event.dataTransfer.effectAllowed = "move";
      event.dataTransfer.setData("text/plain", dragged.tag);
      chip.classList.add("dragging");
    });
    /* Where the dragged company would stand among the others: before the chip whose middle it has not passed. */
    function placeFor(event, id) {
      const chips = [...rootOf(id).querySelectorAll("[data-pp-chip]")].filter((chip) => chip.dataset.ppChip !== dragged.tag);
      const rtl = getComputedStyle(rootOf(id)).direction === "rtl";
      const index = chips.findIndex((chip) => {
        const box = chip.getBoundingClientRect(), middle = box.left + box.width / 2;
        return event.clientY < box.top || (event.clientY <= box.bottom && (rtl ? event.clientX > middle : event.clientX < middle));
      });
      return { chips, index: index < 0 ? chips.length : index };
    }
    on("dragover", (event, id) => {
      if (dragged?.id !== id || !event.target.closest(".pp-order")) return;
      event.preventDefault();
      const { chips, index } = placeFor(event, id);
      chips.forEach((chip, at) => {
        chip.classList.toggle("drop-before", at === index);
        chip.classList.toggle("drop-after", index === chips.length && at === chips.length - 1);
      });
    });
    on("drop", (event, id) => {
      if (dragged?.id !== id || !event.target.closest(".pp-order")) return;
      event.preventDefault();
      event.stopPropagation(); // not a file dropped on the chat
      const { index } = placeFor(event, id), { tag } = dragged;
      dragged = null;
      move(id, tag, index);
    });
    on("dragend", (event, id) => {
      dragged = null;
      draw(id);
    });

    const rowsOf = (id) => lists.get(listKey(id, bindings.get(id)?.model() || ""))?.endpoints || [];
    return { markup, modelTyped, redraw: (id) => draw(id), rows: rowsOf, order: (id) => (bindings.get(id)?.row() ? order(bindings.get(id)) : []),
      bind: (binding) => bindings.set(binding.id, binding) };
  } };
})();
