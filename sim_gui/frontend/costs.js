/* What a chat on OpenRouter costs: each answer's price as OpenRouter counted it (an older answer,
   from before prices were kept, worked out from its tokens and the model's prices), the chat's
   total, and what the next request will cost with the server's cache still warm and read anew.
   Prices come from OpenRouter's list of the companies that serve the model (bridge:
   openrouter_endpoints), per million tokens; they are asked once and kept for a while. */
window.ChatCosts = (function chatCosts() {
  "use strict";
  const MODEL = /^~?[A-Za-z0-9][A-Za-z0-9._-]*\/[A-Za-z0-9._:~-]+$/;
  // A provider keeps a conversation in its cache for about five minutes after it was last read.
  const WARM_SECONDS = 5 * 60;
  // A request's answer when the chat has none to go by yet, in tokens.
  const ANSWER_GUESS = 400;

  return { create({ state, rpc, onPrices }) {
    const lists = new Map(); // model -> endpoints, or null while asked / when there are none
    let version = 0;

    /* The chat's model by its full id: the engine shows a short name ("muse-ember-1.1:free"),
       which OpenRouter's lists do not know. */
    const short = (model) => String(model || "").replace(/\\/g, "/").split("/").pop();
    function chatModel(session = state.current) {
      const named = [session === state.current ? state.model : "", session?.options?.model, state.settings.model, session?.stats?.model];
      return named.find((model) => MODEL.test(String(model || "").trim())) || "";
    }
    /* An answer's model: the id it keeps, or the chat's when the short name it keeps is that one's
       (an answer of another model the chat used before has no prices to go by). */
    function answerModel(message, session) {
      if (message?.model_id) return message.model_id;
      if (MODEL.test(String(message?.model || ""))) return message.model;
      const current = chatModel(session);
      return !message?.model || short(message.model) === short(current) ? current : "";
    }

    function openRouterChat(session = state.current) {
      const host = String(state.settings.ollama_host || "").toLowerCase();
      return (session?.stats?.provider || state.settings.api_provider) === "openrouter" || host.includes("openrouter.ai");
    }

    /* Whether the chat's answers came from OpenRouter: by what its engine said and the server it went on
       with, not by the one in Settings now, which its next request goes to (openRouterChat). */
    function answeredByOpenRouter(message, session) {
      if (message.usage?.provider) return true;
      if (session?.stats?.provider) return session.stats.provider === "openrouter";
      const host = String(session?.options?.ollama_host || "").toLowerCase();
      if (host) return host.includes("openrouter.ai");
      return openRouterChat(session);
    }

    /* The model's companies with their prices, or null until they are in (asked here, once). */
    function endpoints(model) {
      model = String(model || "").trim();
      if (!MODEL.test(model)) return null;
      if (lists.has(model)) return lists.get(model);
      lists.set(model, null);
      rpc("openrouter_endpoints", { model }).then((answer) => {
        lists.set(model, answer?.ok ? answer.endpoints || [] : []);
        version += 1;
        onPrices?.();
      }).catch(() => lists.set(model, []));
      return null;
    }

    /* The prices that apply: the company that served the chat last (OpenRouter keeps a chat with
       it), else the first one ticked in Settings, else the cheapest and dearest of all (a range). */
    function prices(model, provider = "") {
      const rows = (endpoints(model) || []).filter((row) => row.prompt != null && row.completion != null);
      if (!rows.length) return null;
      const named = provider && rows.find((row) => String(row.name || "").toLowerCase() === String(provider).toLowerCase());
      if (named) return { low: named, high: named };
      const ticked = (state.settings.openrouter_order || []).map((tag) => rows.find((row) => row.tag === tag)).filter(Boolean);
      if (ticked.length) return { low: ticked[0], high: ticked[0] };
      const by = (row) => row.prompt + row.completion;
      const sorted = [...rows].sort((a, b) => by(a) - by(b));
      return { low: sorted[0], high: sorted.at(-1) };
    }

    /* Dollars for tokens at one company's prices (per million); cache prices it does not charge
       apart are the input's (with a cache read), or nothing to save. */
    function priced(row, { cached = 0, fresh = 0, written = 0, cacheWrite = 0 }) {
      const read = row.cache_read ?? row.prompt;
      const write = row.cache_write ?? row.prompt;
      return (cached * read + fresh * row.prompt + cacheWrite * write + written * row.completion) / 1e6;
    }

    /* An answer's price: OpenRouter's own figure, or one worked out from its tokens (exact: false),
       or null when there is nothing to go by. */
    function answerCost(message, session = state.current) {
      const usage = message?.usage;
      if (!usage) return null;
      if (typeof usage.cost === "number") return { usd: usage.cost, exact: true };
      if (!answeredByOpenRouter(message, session)) return null;
      const range = prices(answerModel(message, session), usage.provider);
      if (!range) return null;
      const rows = usage.cache?.rows || [];
      const tokens = rows.length
        ? { cached: rows.reduce((sum, row) => sum + (Number(row.cached) || 0), 0),
          fresh: rows.reduce((sum, row) => sum + (Number(row.fresh) || 0), 0) }
        // Only the last request's size was kept: each of the turn's requests read about as much.
        : { fresh: (Number(usage.read) || 0) * Math.max(1, Number(usage.calls) || 1) };
      tokens.written = Number(usage.written) || 0;
      if (!tokens.cached && !tokens.fresh && !tokens.written) return null;
      return { usd: (priced(range.low, tokens) + priced(range.high, tokens)) / 2, exact: false };
    }

    /* The chat's answers together, the main agent's and its subagents' (OpenRouter counts both in
       each answer's price), with the earlier variants of an answer and those cut off the chat, which
       were paid for too; estimated: some answers' prices were worked out. */
    function chatCost(session = state.current) {
      let usd = 0, counted = 0, estimated = false;
      const answers = (session?.messages || []).filter((message) => message.role === "assistant")
        .flatMap((message) => [message, ...(message.variants || []).map((row) => ({ model: message.model, model_id: message.model_id, ...row }))]);
      for (const message of [...answers, ...(session?.cut_answers || [])]) {
        const cost = answerCost(message, session);
        if (!cost) continue;
        usd += cost.usd;
        counted += 1;
        estimated ||= !cost.exact;
      }
      const others = Number(session?.others_cost) || 0; // other models asked for this chat (sim_gui/strong_help.py)
      return counted || others ? { usd: usd + others, estimated, others, answers: counted } : null;
    }

    /* The next request: what it reads (the context now) and writes (as this chat's requests did),
       with the cache still warm (read from it) and read anew; null without prices. */
    function nextRequest(contextTokens, session = state.current) {
      if (!openRouterChat(session)) return null;
      const answers = (session?.messages || []).filter((message) => message.role === "assistant" && message.usage);
      const last = answers.at(-1);
      const model = chatModel(session);
      const range = prices(model, last?.usage?.provider);
      if (!range) return null;
      const recent = answers.slice(-5);
      const perRequest = recent.length
        ? recent.reduce((sum, message) => sum + (Number(message.usage.written) || 0) / Math.max(1, Number(message.usage.calls) || 1), 0) / recent.length
        : ANSWER_GUESS;
      const context = Math.max(0, Number(contextTokens) || 0);
      // Claude and Qwen write a cold request into their cache (Settings -> Connection).
      const marks = !!state.settings.prompt_cache_marks && /^~?(anthropic|qwen)\//i.test(String(model || ""));
      const cold = (row) => priced(row, marks && row.cache_write != null ? { cacheWrite: context, written: perRequest } : { fresh: context, written: perRequest });
      const warmRow = (row) => (row.cache_read != null ? priced(row, { cached: context, written: perRequest }) : null);
      const ended = last?.at ? new Date(last.at).getTime() / 1000 + (Number(last.elapsed) || 0) : 0;
      const warm = !!ended && Date.now() / 1000 - ended < WARM_SECONDS;
      return {
        cold: { low: cold(range.low), high: cold(range.high) },
        cached: warmRow(range.low) == null ? null : { low: warmRow(range.low), high: warmRow(range.high) },
        warm,
        begun: answers.length > 0, // before its first answer nothing is known of what goes with a message, nor is any of it cached
        free: range.high.prompt === 0 && range.high.completion === 0,
        provider: range.low === range.high ? range.low.name : "",
      };
    }

    /* Dollars as people read them: cents and more with two decimals, a fraction of a cent with
       three significant digits. */
    const formats = new Map();
    function money(usd, digits) {
      const language = state.settings.language || "en";
      // Sums under each other in a table: as many decimals in each.
      if (digits != null) return Way.ltr(usd.toLocaleString(language, { style: "currency", currency: "USD", minimumFractionDigits: digits, maximumFractionDigits: digits }));
      const small = Math.abs(usd) < 1;
      const key = language + (small ? ":s" : ":l");
      if (!formats.has(key))
        formats.set(key, new Intl.NumberFormat(language, small
          ? { style: "currency", currency: "USD", maximumSignificantDigits: 3 }
          : { style: "currency", currency: "USD", minimumFractionDigits: 2, maximumFractionDigits: 2 }));
      return Way.ltr(formats.get(key).format(usd));
    }
    function span({ low, high }) {
      return Math.abs(high - low) < Math.max(1e-7, low * 0.02) ? money(low) : Way.ltr(`${money(low)}–${money(high)}`);
    }

    return { answerCost, chatCost, nextRequest, money, span, openRouterChat, version: () => version };
  } };
})();
