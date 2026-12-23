/* Which of the companies that serve a model on OpenRouter get its requests: a table to compare them in
   (price, the price of what is read from the cache, speed, context) and, above it, the chosen ones in
   the order they are asked. One picker for the chat's own model (openrouter.js) and for each of the
   other models (external.js); each says through its binding where the choice is kept.

   A binding: { id, model(), row(), capture(), request(), mark() }
     row       the object that holds openrouter_order and openrouter_fallbacks
     capture   takes the page's fields into the draft, before a part of the page is drawn anew
     request   what else the app needs to ask OpenRouter (an other model's own key)
     mark      what says that what to do when none of the chosen ones can answer is not as it comes */
window.ProviderPicker = (function providerPicker() {
  "use strict";
  const TAG = /^[a-z0-9][a-z0-9._/-]{0,80}$/;
  const MODEL = /^~?[\w.-]+\/[\w.:-]+$/;
  const TYPING = 700; // the list is asked for once the model's ID has been left alone this long

  return { create(host) {
    const { state, t, escape, icon, rpc, toast } = host;
    const bindings = new Map(); // picker id -> its binding, as of the last drawing
    const lists = new Map();    // picker id + model -> { endpoints, error, detail, loading }
    const views = new Map();    // picker id -> { query, precision, sort, down }
    let typing = 0, dragged = null;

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
      if (!views.has(id)) views.set(id, { query: "", precision: "", sort: "", down: false });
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
          const row = byTag.get(tag), detail = row ? [variant(row), precise(row)].filter(Boolean).join(" · ") : "";
          return `<span class="pp-chip" role="listitem" tabindex="0" draggable="true" data-pp-chip="${escape(tag)}" title="${escape(tag)} — ${escape(t("orOrderHelp"))}">` +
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
        `<small>${escape(t("orFallbacksParam")).replace("{name}", "<code>allow_fallbacks</code>")}</small>${binding.mark?.() || ""}</div>`;
    }

    function rowsShown(id, endpoints) {
      const { query, precision, sort, down } = view(id);
      const words = query.toLowerCase().split(/\s+/).filter(Boolean);
      const rows = endpoints.filter((row) => (!precision || precise(row) === precision) &&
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
      const rows = rowsShown(id, endpoints), tags = order(binding);
      const body = rows.map((row) => {
        const place = tags.indexOf(row.tag), detail = variant(row);
        return `<tr data-pp-row="${escape(row.tag)}" class="${place >= 0 ? "chosen" : ""}" title="${escape(row.tag)}">` +
          `<td class="pp-pick"><label><input type="checkbox" data-or-tag="${escape(row.tag)}" ${place >= 0 ? "checked" : ""} aria-label="${escape(row.name || row.tag)} (${escape(row.tag)})">` +
          `<span>${place >= 0 ? place + 1 : ""}</span></label></td>` +
          `<td class="pp-company"><strong>${escape(row.name || row.tag)}</strong>${detail ? `<small>${escape(detail)}</small>` : ""}` +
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
        `<p class="pp-note">${escape(t("orPricesNote"))}</p>`;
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
      const endpoints = dressed(model, list?.endpoints || []), { query, precision } = view(id);
      const precisions = [...new Set(endpoints.map(precise).filter(Boolean))].sort();
      const shown = rowsShown(id, endpoints).length;
      const failure = list?.error ? (t("orError_" + list.error) === "orError_" + list.error ? list.error : t("orError_" + list.error)) + (list.detail ? `: ${list.detail}` : "") : "";
      const state_ = !model ? `<p class="pp-empty pp-waits">${escape(t("orNoModel"))}</p>`
        : !MODEL.test(model) ? `<p class="pp-empty pp-needs">${escape(t("orError_model"))}</p>`
          : list?.loading && !endpoints.length ? `<p class="pp-empty"><span class="spinner"></span>${escape(t("orLoading"))}</p>`
            : failure ? `<p class="pp-empty pp-needs">${escape(failure)}</p>`
              : list && !endpoints.length ? `<p class="pp-empty">${escape(t("orNone"))}</p>` : "";
      return chosenStrip(binding, endpoints) +
        `<div class="pp-box${list?.loading ? " loading" : ""}"><div class="pp-bar"><label class="pp-search">${icon("search")}` +
        `<input type="text" data-pp-search value="${escape(query)}" placeholder="${escape(t("orSearch"))}" aria-label="${escape(t("orSearch"))}" autocomplete="off" spellcheck="false"></label>` +
        (precisions.length > 1 ? `<select data-pp-precision aria-label="${escape(t("orAnyPrecision"))}"><option value="">${escape(t("orAnyPrecision"))}</option>` +
          `${precisions.map((name) => `<option value="${escape(name)}" ${name === precision ? "selected" : ""}>${escape(name)}</option>`).join("")}</select>` : "") +
        (endpoints.length ? `<span class="pp-count">${escape(t("orCount").replace("{shown}", shown).replace("{count}", endpoints.length))}</span>` : "") +
        `<button type="button" class="icon-button small" data-pp-reload ${!MODEL.test(model) || list?.loading ? "disabled" : ""} title="${escape(t("orReload"))}" aria-label="${escape(t("orReload"))}">${icon("refresh")}</button></div>` +
        (endpoints.length ? table(binding, endpoints) : state_ + addOffer(binding, endpoints)) + `</div>`;
    }

    /* The picker's markup for a page being drawn; the list of companies is asked for by itself. */
    function markup(binding, indexing = false) {
      if (indexing) return "";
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
      const at = root.contains(document.activeElement) ? document.activeElement : null;
      const name = at && ["data-pp-search", "data-or-tag", "data-pp-sort", "data-pp-chip", "data-pp-precision", "data-pp-reload"].find((attribute) => at.hasAttribute(attribute));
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
      if (before?.loading || (before && !fresh)) return;
      lists.set(key, { endpoints: before?.endpoints || [], loading: true });
      draw(id);
      try {
        const answer = await rpc("openrouter_endpoints", { model, ...(binding.request?.() || {}), ...(fresh ? { fresh: true } : {}) });
        lists.set(key, { endpoints: answer?.endpoints || [], error: answer?.ok ? "" : answer?.error || "network", detail: answer?.detail || "" });
      } catch (error) {
        lists.set(key, { endpoints: before?.endpoints || [], error: "network", detail: error.message });
      }
      draw(id);
      host.whatIf?.().draw();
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
    function add(id, typed) {
      const tag = typed.trim().toLowerCase();
      if (!tag) return;
      if (!TAG.test(tag)) {
        toast(t("orInvalid"), true);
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
      if (hit("data-pp-remove")) toggle(id, hit("data-pp-remove").dataset.ppRemove, false);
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
    on("keydown", (event, id) => {
      const target = event.target;
      if (target.hasAttribute("data-pp-search")) {
        if (event.key === "Enter") {
          event.preventDefault();
          const binding = bindings.get(id), rows = rowsShown(id, lists.get(listKey(id, binding.model()))?.endpoints || []);
          if (rows.length === 1) toggle(id, rows[0].tag, !order(binding).includes(rows[0].tag));
          else if (!rows.length) add(id, target.value);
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
