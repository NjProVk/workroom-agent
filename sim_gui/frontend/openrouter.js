/* Settings -> Model, with OpenRouter: which of the companies that serve the model takes the request,
   and how OpenRouter picks among them when none is chosen (as its own model pages offer it). The
   engine sends this as the request's `provider` object; nothing here goes to OpenRouter but the
   question "who serves this model", asked by the app with the saved key (bridge: openrouter_endpoints). */
window.OpenRouterSettings = (function openRouterSettings() {
  "use strict";
  const TAG = /^[a-z0-9][a-z0-9._/-]{0,80}$/i;

  return { create(host) {
    const { state, t, escape, icon, field, toggle, rpc, renderSettings, captureSettings, formatNumber, toast } = host;
    const $ = (selector) => document.querySelector(selector);
    let found = null;    // the last answer: { model, endpoints, error }
    let loading = false;

    /* Whether the model's address is OpenRouter's (chosen, or recognised by its address). */
    function active(draft = state.settingsDraft) {
      return draft.api_provider === "openrouter" || /(^|\/\/)([^/]*\.)?openrouter\.ai(\/|$|:)/i.test(String(draft.ollama_host || ""));
    }
    const chosen = () => (state.settingsDraft.openrouter_order ||= []);
    /* A price per million tokens, as OpenRouter's pages show it. */
    function price(value) {
      if (value == null || !Number.isFinite(Number(value))) return "—";
      const number = Number(value);
      return number === 0 ? t("orFree") : "$" + (number < 0.1 ? number.toFixed(3) : number.toFixed(2));
    }
    function endpointRow(row) {
      const position = chosen().indexOf(row.tag);
      const facts = [
        row.quantization && row.quantization !== "unknown" ? row.quantization : "",
        row.context ? t("orContext").replace("{count}", formatNumber(row.context)) : "",
        `${price(row.prompt)} / ${price(row.completion)}`,
        row.throughput ? t("orSpeed").replace("{count}", formatNumber(Math.round(row.throughput))) : "",
        row.uptime != null ? t("orUptime").replace("{count}", String(Math.round(row.uptime))) : "",
        row.tools === false ? t("orNoTools") : "",
      ].filter(Boolean);
      return `<label class="or-row${position >= 0 ? " chosen" : ""}"><input type="checkbox" data-or-tag="${escape(row.tag)}" ${position >= 0 ? "checked" : ""}>` +
        `<span class="or-place">${position >= 0 ? position + 1 : ""}</span>` +
        `<span class="or-name"><strong>${escape(row.name || row.tag)}</strong><code>${escape(row.tag)}</code></span>` +
        `<small>${facts.map(escape).join(" · ")}</small></label>`;
    }
    /* Chosen providers the list does not show (typed in, or of another model): kept, with a remove button. */
    function extraRows() {
      const shown = new Set((found?.endpoints || []).map((row) => row.tag));
      return chosen().map((tag, index) => [tag, index]).filter(([tag]) => !shown.has(tag)).map(([tag, index]) =>
        `<div class="rule-row"><span class="or-place">${index + 1}</span><code>${escape(tag)}</code>` +
        `<button class="icon-button small" data-action="or-remove" data-tag="${escape(tag)}" title="${escape(t("orRemove"))}" aria-label="${escape(t("orRemove"))}">${icon("close")}</button></div>`).join("");
    }
    function listBody() {
      if (loading) return `<div class="inline-status"><span class="spinner"></span>${escape(t("orLoading"))}</div>`;
      if (!found) return `<p class="settings-description">${escape(t("orListHint"))}</p>`;
      if (found.error) return `<p class="notice-block">${escape(t("orError_" + found.error) === "orError_" + found.error ? found.error : t("orError_" + found.error))}${found.detail ? `: ${escape(found.detail)}` : ""}</p>`;
      if (!found.endpoints.length) return `<p class="notice-block">${escape(t("orNone"))}</p>`;
      return `<div class="or-list">${found.endpoints.map(endpointRow).join("")}</div>`;
    }

    /* The model as typed in its field (the draft until the field is left, or when it is not on screen). */
    const typedModel = () => String(document.querySelector('[data-setting="model"]')?.value ?? state.settingsDraft.model ?? "").trim();

    /* The section on the Model page; nothing while the model is not on OpenRouter. */
    function section() {
      const draft = state.settingsDraft;
      if (!active(draft)) return "";
      const model = String(draft.model || "").trim();
      const stale = found && found.model !== model;
      return `<h4 class="settings-subheading" id="openrouter-routing">${icon("globe")}${escape(t("orTitle"))}</h4>` +
        `<p class="settings-description">${escape(t("orHelp"))}</p>` +
        field("openrouter_sort", "orSort", "orSortHelp", [["", t("orSort_balanced")], ["throughput", t("orSort_throughput")],
          ["price", t("orSort_price")], ["latency", t("orSort_latency")]]) +
        `<div class="setting-field"><label>${escape(t("orProviders"))}</label>` +
        // What the button needs or is about, right beside it (at the row's far end it went unseen).
        `<div class="settings-toolbar or-toolbar">${loadButton(model)}</div>` +
        (stale ? "" : listBody()) +
        `<div class="rule-list">${extraRows()}</div>` +
        `<div class="settings-toolbar"><input class="search-input" id="or-add" placeholder="${escape(t("orAddPlaceholder"))}" autocomplete="off" spellcheck="false">` +
        `<button class="btn" data-action="or-add">${escape(t("add"))}</button></div>` +
        `<small>${escape(t(chosen().length ? "orChosenHelp" : "orNoneChosen"))}</small></div>` +
        toggle("openrouter_fallbacks", "orFallbacks", "orFallbacksHelp");
    }

    /* The button and what it says beside it, for a model: its list, or that the model is missing or
       changed since the list was asked for. */
    function loadButton(model) {
      const stale = found && found.model !== model;
      return `<button class="btn" data-action="or-load" ${loading || !model ? "disabled" : ""}>${icon("refresh")}` +
        `${escape(t(found && !stale ? "orReload" : "orLoad"))}</button>` +
        `<span class="inline-status${model && !stale ? "" : " or-needs"}">${escape(model ? (stale ? t("orModelChanged") : model) : t("orNoModel"))}</span>`;
    }
    /* The model's field typed in: the button follows at once (the page is not drawn again before the
       field is left, and the button stayed off with "Enter the model ID first" over a typed ID). */
    function typed() {
      const bar = document.querySelector(".or-toolbar");
      if (bar) bar.innerHTML = loadButton(typedModel());
    }

    async function load() {
      captureSettings();
      const model = String(state.settingsDraft.model || "").trim();
      if (!model) return;
      loading = true;
      renderSettings();
      try {
        const answer = await rpc("openrouter_endpoints", { model, fresh: true });  // asked for: a new list
        found = { model, endpoints: answer.endpoints || [], error: answer.ok ? "" : answer.error || "network", detail: answer.detail || "" };
      } catch (error) {
        found = { model, endpoints: [], error: "network", detail: error.message };
      } finally {
        loading = false;
      }
      renderSettings();
      $("#openrouter-routing")?.scrollIntoView({ block: "nearest" });
    }

    async function handle(action, data) {
      if (action === "or-load") {
        await load();
        return true;
      }
      if (action === "or-add") {
        const input = $("#or-add");
        const tag = (input?.value || "").trim().toLowerCase();
        if (!tag) return true;
        if (!TAG.test(tag)) {
          toast(t("orInvalid"), true);
          return true;
        }
        captureSettings();
        if (!chosen().includes(tag)) chosen().push(tag);
        renderSettings();
        $("#or-add")?.focus();
        return true;
      }
      if (action === "or-remove") {
        captureSettings();
        state.settingsDraft.openrouter_order = chosen().filter((tag) => tag !== data.tag);
        renderSettings();
        return true;
      }
      return false;
    }

    /* A provider ticked or unticked: the order is the order of ticking. */
    function change(target) {
      if (!target.dataset?.orTag) return false;
      captureSettings();
      const tag = target.dataset.orTag;
      const list = chosen().filter((item) => item !== tag);
      if (target.checked) list.push(tag);
      state.settingsDraft.openrouter_order = list;
      renderSettings();
      $(`[data-or-tag="${CSS.escape(tag)}"]`)?.focus();
      return true;
    }

    return { section, handle, change, active, typed };
  } };
})();
