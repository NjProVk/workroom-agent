/* Settings -> Connection, with OpenRouter: which of the companies that serve the model takes the request
   (provider_picker.js), and how OpenRouter picks among the others. The engine sends this as the
   request's `provider` object; nothing here goes to OpenRouter but the question "who serves this
   model", asked by the app with the saved key (bridge: openrouter_endpoints). */
window.OpenRouterSettings = (function openRouterSettings() {
  "use strict";
  return { create(host) {
    const { state, t, escape, icon, field, toggle, changedMark, captureSettings, picker, whatIf } = host;

    /* Whether the model's address is OpenRouter's (chosen, or recognised by its address). */
    function active(draft = state.settingsDraft) {
      return draft.api_provider === "openrouter" || /(^|\/\/)([^/]*\.)?openrouter\.ai(\/|$|:)/i.test(String(draft.ollama_host || ""));
    }
    /* The model as typed in its field (the draft until the field is left, or when it is not on screen). */
    const model = () => String(document.querySelector('[data-setting="model"]')?.value ?? state.settingsDraft.model ?? "").trim();
    // The other models that go to OpenRouter by a choice of their own (Settings -> Other models), and any company may get.
    const others = () => (state.settingsDraft.external_agents || []).filter((row) => !row.openrouter_zdr && active({ api_provider: row.api_provider, ollama_host: row.host }));
    const binding = { id: "main", model, others, row: () => state.settingsDraft, capture: captureSettings,
      mark: (key) => changedMark(key, key === "openrouter_zdr" ? !!state.settingsDraft[key] : state.settingsDraft[key] !== false) };

    /* What a chat would have cost with this model, wherever it runs (what_if.js). */
    const typedIn = (name) => String(document.querySelector(`[data-setting="${name}"]`)?.value ?? state.settingsDraft[name] ?? "").trim();
    const cost = (indexing) => whatIf.markup({ id: "main", main: true, model, host: () => typedIn("ollama_host"),
      provider: () => typedIn("api_provider"), openRouter: () => active() }, indexing,
    { model: () => String(state.settingsDraft.model || "").trim(), host: () => String(state.settingsDraft.ollama_host || ""),
      provider: () => state.settingsDraft.api_provider });

    /* The section on the page; of OpenRouter's own only while the model is there. */
    function section(indexing = false) {
      if (!active()) return cost(indexing);
      // While the page is being made its fields are not on it yet: the model is the draft's.
      const drawn = { ...binding, model: () => String(state.settingsDraft.model || "").trim() };
      const list = picker.markup(drawn, indexing);
      if (!indexing) picker.bind(binding);
      const sum = cost(indexing);
      return `<h4 class="settings-subheading" id="openrouter-routing">${icon("globe")}${escape(t("orTitle"))}</h4>` +
        `<p class="settings-description">${escape(t("orHelp"))}</p>` + list + sum +
        field("openrouter_sort", "orSort", "orSortHelp", [["", t("orSort_balanced")], ["throughput", t("orSort_throughput")],
          ["price", t("orSort_price")], ["latency", t("orSort_latency")]]) +
        // Claude and Qwen cache only where the request asks them to.
        toggle("prompt_cache_marks", "cacheMarksTitle", "cacheMarksHelp") +
        toggle("openrouter_attribution", "orAttribution", "orAttributionHelp");
    }
    /* The model's field typed in: the list follows (the page is not drawn again before it is left). */
    const typed = () => picker.modelTyped("main");

    return { section, active, typed };
  } };
})();
