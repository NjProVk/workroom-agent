/* Settings page for other models the agent may call as subagents: a model on another server or
   API. Keys typed here go to Python and are stored protected; the page only learns whether one
   is stored. */
window.ExternalModels = (function externalModels() {
  "use strict";
  const PROVIDERS = [["auto", "Auto"], ["openai", "OpenAI-compatible"], ["openrouter", "OpenRouter"],
    ["anthropic", "Anthropic (Claude)"], ["strata", "Strata"], ["llamacpp", "llama.cpp"], ["ollama", "Ollama"]];
  const PRESETS = {
    openrouter: { name: "OpenRouter", host: "https://openrouter.ai/api/v1", api_provider: "openrouter", access: "read" },
    anthropic: { name: "Anthropic (Claude)", host: "https://api.anthropic.com/v1", api_provider: "anthropic", access: "read" },
    openai: { name: "OpenAI", host: "https://api.openai.com/v1", api_provider: "openai", access: "read" },
    local: { name: "Local", host: "http://127.0.0.1:8080/v1", api_provider: "auto", access: "tools" },
    ollama: { name: "Ollama", host: "http://127.0.0.1:11434", api_provider: "ollama", access: "tools" },
  };
  return { create(host) {
    const { state, rpc, t, escape, icon, renderSettings, offNote, picker, whatIf, modelField } = host;
    const $$ = (selector) => [...document.querySelectorAll(selector)];
    const results = {};

    // An answer of a server may come after the settings were closed: there is no list then.
    const profiles = () => { const draft = state.settingsDraft || {}; return (draft.external_agents ||= []); };
    /* A server on the internet (OpenRouter, OpenAI and the like) asks for a key; one on this computer
       or the local network does not. */
    const cloudHost = (host) => {
      try {
        const name = new URL(String(host || "")).hostname;
        return !!name && !/^(localhost|127\.|10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.|\[?::1\]?$)/.test(name) && !name.endsWith(".local");
      } catch {
        return false;
      }
    };
    const option = (value, label, chosen) => `<option value="${escape(value)}" ${value === chosen ? "selected" : ""}>${escape(label)}</option>`;
    const input = (index, key, label, value, attributes = "") =>
      `<div class="setting-field"><label for="ext-${key}-${index}">${escape(t(label))}</label><input id="ext-${key}-${index}" data-ext="${key}" data-index="${index}" value="${escape(value || "")}" autocomplete="off" spellcheck="false" ${attributes}></div>`;
    const select = (index, key, label, rows, value) =>
      `<div class="setting-field"><label for="ext-${key}-${index}">${escape(t(label))}</label><select id="ext-${key}-${index}" data-ext="${key}" data-index="${index}">${rows.map(([v, text]) => option(v, text, value)).join("")}</select></div>`;

    const openRouter = (row) => (row.api_provider || "auto") === "openrouter" ||
      /(^|\/\/)([^/]*\.)?openrouter\.ai(\/|$|:)/i.test(String(row.host || ""));
    /* Which of the companies that serve the model on OpenRouter get the request, as for the chat's
       own model (provider_picker.js). */
    function routingBlock(row, index, indexing) {
      const own = () => profiles().find((item) => item.id === row.id);
      const at = () => profiles().findIndex((item) => item.id === row.id);
      const binding = { id: "ext:" + row.id, row: own, capture,
        model: () => String(document.querySelector(`[data-ext="model"][data-index="${at()}"]`)?.value ?? own()?.model ?? "").trim(),
        request: () => ({ profile: { ...own(), ...(modelField.foreign("ext:" + row.id) ? { api_key: "" } : {}) } }) };
      const list = picker.markup({ ...binding, model: () => String(row.model || "").trim() }, indexing);
      if (!indexing) picker.bind(binding);
      return `<div class="ext-routing"><strong>${escape(t("orTitle"))}</strong>${list}</div>` + cost(row, index, indexing) +
        select(index, "openrouter_sort", "orSort", [["", t("orSort_balanced")], ["throughput", t("orSort_throughput")],
          ["price", t("orSort_price")], ["latency", t("orSort_latency")]], row.openrouter_sort || "");
    }

    /* What a chat would have cost with this model (what_if.js), as on the Connection page. */
    function cost(row, index, indexing) {
      const own = () => profiles().find((item) => item.id === row.id) || {};
      const at = () => profiles().findIndex((item) => item.id === row.id);
      const typedIn = (name) => String(document.querySelector(`[data-ext="${name}"][data-index="${at()}"]`)?.value ?? own()[name] ?? "").trim();
      const drawn = (name) => () => String(row[name] || "").trim();
      return whatIf.markup({ id: "ext:" + row.id, model: () => typedIn("model"), host: () => typedIn("host"), provider: () => typedIn("api_provider"),
        openRouter: () => openRouter(own()) }, indexing, { model: drawn("model"), host: drawn("host"), provider: drawn("api_provider") });
    }

    /* The model, from the list of the server typed above it. */
    function modelOf(row, index) {
      const own = () => profiles().find((item) => item.id === row.id) || {};
      const typed = (name) => String(document.querySelector(`[data-ext="${name}"][data-index="${profiles().indexOf(own())}"]`)?.value ?? own()[name] ?? "").trim();
      return modelField.markup("ext:" + row.id, { id: "ext-model-" + index, attributes: `data-ext="model" data-index="${index}"`, value: row.model, label: escape(t("model")), keyField: "ext-api_key-" + index,
        source: () => ({ url: typed("host"), key: typed("api_key"), saved_key: !own().clear_key, profile: row.id }) });
    }

    function card(row, index, indexing) {
      const result = results[row.id];
      const status = !result ? "" : result.pending
        ? `<span class="spinner"></span>${escape(t("externalTesting"))}`
        : result.ok
          ? `${icon("check")}${escape(Way.dots(t("externalWorks"), result.model, `${result.seconds} ${t("secondsShort")}`, result.reply && `«${result.reply.slice(0, 40)}»`))}`
          : `${icon("close")}${escape(result.error || t("externalFailed"))}`;
      return `<section class="ext-card" data-ext-card="${escape(row.id)}">` +
        `<header>${icon("link")}<strong>${escape(row.name || t("externalUnnamed"))}</strong><span>${escape(row.model || "")}</span>` +
        `<button class="icon-button small" data-action="ext-remove" data-index="${index}" title="${escape(t("externalRemove"))}" aria-label="${escape(t("externalRemove"))}">${icon("trash")}</button></header>` +
        `<div class="field-pair">${input(index, "name", "externalName", row.name, 'maxlength="80"')}${select(index, "api_provider", "providerType", PROVIDERS.map(([key, name]) => [key, key === "auto" ? t("providerAuto") : name]), row.api_provider || "auto")}</div>` +
        input(index, "host", "baseUrl", row.host, 'placeholder="https://openrouter.ai/api/v1"') +
        modelOf(row, index) +
        `<div class="setting-field"><label for="ext-api_key-${index}">${escape(t("apiKey"))}</label><input id="ext-api_key-${index}" type="password" data-ext="api_key" data-index="${index}" value="${escape(row.api_key || "")}" autocomplete="new-password" placeholder="${escape(t(row.has_key ? "keyStored" : cloudHost(row.host) ? "externalKeyNeeded" : "externalKeyOptional"))}"></div>` +
        (openRouter(row) ? routingBlock(row, index, indexing) : cost(row, index, indexing)) +
        `<div class="field-pair">${select(index, "reasoning", "reasoning", [["default", t("externalReasoningDefault")], ["off", t("reasoningOff")], ["low", "Low"], ["medium", "Medium"], ["high", "High"]], row.reasoning || "default")}` +
        select(index, "access", "externalModelAccess", [["none", t("externalAccessNone")], ["read", t("externalAccessRead")], ["tools", t("externalAccessTools")], ["all", t("externalAccessAll")]], row.access || "none") + `</div>` +
        `<div class="setting-field"><label for="ext-description-${index}">${escape(t("externalWhen"))}</label><textarea id="ext-description-${index}" data-ext="description" data-index="${index}" rows="2" maxlength="1200" placeholder="${escape(t("externalWhenPlaceholder"))}">${escape(row.description || "")}</textarea><small>${escape(t("externalWhenHelp"))}</small></div>` +
        (row.has_key ? `<span class="ext-clear"><input type="checkbox" data-ext="clear_key" data-index="${index}" ${row.clear_key ? "checked" : ""} aria-label="${escape(t("clearKey"))}"> ${escape(t("clearKey"))}</span>` : "") +
        `<div class="ext-test"><button class="btn" data-action="ext-test" data-index="${index}">${icon("refresh")}${escape(t("testConnection"))}</button><span class="ext-result ${result && !result.pending ? (result.ok ? "ok" : "error") : ""}">${status}</span></div>` +
        `</section>`;
    }

    function page(toggle, field, indexing = false) {
      const rows = profiles();
      return `<p class="settings-description">${escape(t("externalDescription"))}</p>` +
        toggle("external_agents_enabled", "externalEnable", "externalEnableHelp") +
        toggle("external_agents_can_ask", "externalCanAsk", "externalCanAskHelp") +
        field("external_agents_timeout", "externalTimeout", "externalTimeoutHelp", null, "number") + (rows.length ? offNote("external_agents_enabled") : "") +
        `<div class="ext-list">${rows.map((row, index) => card(row, index, indexing)).join("") || `<div class="settings-empty">${escape(t("externalEmpty"))}</div>`}</div>` +
        `<div class="ext-add"><span>${escape(t("externalAdd"))}</span>` +
        Object.entries(PRESETS).map(([name, preset]) => `<button class="btn" data-action="ext-add" data-preset="${name}">${icon("plus")}${escape(preset.name === "Local" ? t("externalLocal") : preset.name)}</button>`).join("") +
        `<button class="btn" data-action="ext-add" data-preset="main">${icon("copy")}${escape(t("externalCopyMain"))}</button></div>`;
    }

    /* The page's fields into the draft, before a redraw or Save. */
    function capture() {
      if (!state.settingsDraft) return;
      for (const element of $$("[data-ext]")) {
        const row = profiles()[Number(element.dataset.index)];
        if (row) row[element.dataset.ext] = element.type === "checkbox" ? element.checked : element.value;
      }
    }

    async function handle(action, data) {
      if (!action.startsWith("ext-") || !state.settingsDraft) return false;
      capture();
      const rows = profiles();
      const index = Number(data.index);
      switch (action) {
        case "ext-add": {
          const id = Math.random().toString(36).slice(2, 12);
          const base = data.preset === "main"
            ? { name: t.plain("externalMainCopy"), host: state.settings.ollama_host || "", model: state.settings.model || "", api_provider: state.settings.api_provider || "auto", access: "tools" }
            : { ...PRESETS[data.preset] };
          if (base.name === "Local") base.name = t("externalLocal");
          let name = base.name, number = 2;
          while (rows.some((row) => row.name.toLowerCase() === name.toLowerCase())) name = `${base.name} ${number++}`;
          // The rule for what the companies may keep is the user's, not one model's: a new one begins with it.
          rows.push({ id, model: "", reasoning: "default", description: "", openrouter_zdr: !!state.settingsDraft.openrouter_zdr, ...base, name });
          break;
        }
        case "ext-remove":
          rows.splice(index, 1);
          break;
        case "ext-test": {
          const row = rows[index];
          const asked = results[row.id] = { pending: true };
          renderSettings();
          const answer = await rpc("external_test", { profile: { ...row } }).catch((error) => ({ ok: false, error: error.message }));
          if (results[row.id] !== asked) return true; // its address, key or model was changed meanwhile
          results[row.id] = answer;
          if (state.settingsTab === "external" && state.settingsDraft) {
            capture();
            renderSettings(true);
          }
          return true;
        }
        default:
          return false;
      }
      renderSettings();
      return true;
    }

    /* An other model's ID typed in: its companies follow. */
    function typed(target) {
      const field = target.dataset?.ext, card = ["model", "host", "api_key"].includes(field) && target.closest("[data-ext-card]");
      if (!card) return;
      delete results[card.dataset.extCard]; // what the last check said was of the server before
      card.querySelector(".ext-result").textContent = "";
      if (field === "model") picker.modelTyped("ext:" + card.dataset.extCard);
    }

    return { page, capture, handle, typed, cloudHost };
  } };
})();
