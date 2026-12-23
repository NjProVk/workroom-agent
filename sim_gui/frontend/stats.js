/* Settings -> Statistics: what every chat's turns cost, from the figures each answer keeps — the
   tokens the server read and wrote, the turn's time and how much of the prompts came from the
   server's cache — by day and by model, with the longest turns and the chats that used the most. */
window.StatsPage = (function statsPage() {
  "use strict";
  return { create(host) {
    const { state, rpc, t, escape, icon, formatNumber, openTurn, plural } = host;
    // day: the bar picked with a click; the cards below then count that day only.
    const view = { days: 30, metric: "tokens", data: null, loading: false, error: "", day: "" };
    // "cost" shows once an answer in the period has OpenRouter's price.
    const METRICS = ["tokens", "seconds", "turns", "cache", "cost"];
    const metrics = (data) => METRICS.filter((metric) => metric !== "cost" || data.total.priced);
    // Dollars: cents and more with two decimals, a fraction of a cent with three significant digits.
    const money = (usd) => Way.ltr(new Intl.NumberFormat(state.settings.language || "en", Math.abs(usd) < 1
      ? { style: "currency", currency: "USD", maximumSignificantDigits: 3 }
      : { style: "currency", currency: "USD", minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(Number(usd) || 0));

    const short = (value) => {
      const number = Number(value) || 0;
      if (number >= 1e9) return formatNumber(Math.round(number / 1e8) / 10) + "B";
      if (number >= 1e6) return formatNumber(Math.round(number / 1e5) / 10) + "M";
      if (number >= 1e4) return formatNumber(Math.round(number / 1e3)) + "K";
      if (number >= 1000) return formatNumber(Math.round(number / 100) / 10) + "K";
      return formatNumber(Math.round(number));
    };
    function time(seconds) {
      const value = Math.round(Number(seconds) || 0);
      if (value < 60) return `${value} ${t("seconds")}`;
      const minutes = Math.round(value / 60);
      if (minutes < 60) return `${minutes} ${t("timeMinutes")}`;
      return `${Math.floor(minutes / 60)} ${t("timeHours")} ${minutes % 60} ${t("timeMinutes")}`;
    }
    const share = (cached, fresh) => (cached + fresh ? Math.round((100 * cached) / (cached + fresh)) : null);
    const dayLabel = (iso, long = false) => {
      try {
        return new Intl.DateTimeFormat(state.settings.language || "en", long ? { day: "numeric", month: "long", weekday: "short" }
          : { day: "numeric", month: "short" }).format(new Date(iso + "T12:00:00"));
      } catch {
        return iso;
      }
    };

    function page(indexing) {
      if (!indexing && !view.data && !view.loading) setTimeout(load, 0);
      return `<p class="settings-description">${escape(t("statsDescription"))}</p><div id="stats-root" class="stats">${body()}</div>`;
    }
    async function load() {
      view.loading = true;
      view.error = "";
      draw();
      try {
        const data = await rpc("chat_stats", { days: view.days, day: view.day || undefined });
        // No figures (nothing counted yet): the page says so, never a script's error.
        view.data = data && typeof data === "object" && data.total ? data : { total: { turns: 0 }, days: [] };
        view.day = view.data.day || "";
      } catch (error) {
        view.error = error.message;
      }
      view.loading = false;
      draw();
    }
    function draw() {
      const root = document.getElementById("stats-root");
      if (!root) return;
      root.innerHTML = body();
      const chartBox = root.querySelector(".stats-chart-box");
      if (chartBox) hover(chartBox);
    }

    /* A card over the bar under the pointer, with every figure of that day. */
    function hover(box) {
      const tip = box.querySelector(".stats-tip");
      const hide = () => { tip.hidden = true; };
      box.addEventListener("pointerleave", hide);
      // Enter or Space on a bar picks it, as a click does.
      box.addEventListener("keydown", (event) => {
        if ((event.key === "Enter" || event.key === " ") && event.target.closest?.(".stats-bar")) {
          event.preventDefault();
          event.target.dispatchEvent(new MouseEvent("click", { bubbles: true }));
        }
      });
      box.addEventListener("pointermove", (event) => {
        const bar = event.target.closest?.(".stats-bar");
        const day = bar && view.data?.by_day[Number(bar.dataset.index)];
        if (!day) return hide();
        const cache = share(day.cached, day.fresh);
        const rows = [[t("statsRead"), formatNumber(day.read)], [t("statsWritten"), formatNumber(day.written)],
          [t("statsTurns"), formatNumber(day.turns)], [t("statsTime"), time(day.seconds)],
          [t("statsCache"), cache === null ? "—" : cache + "%"],
          ...(view.data.total.priced ? [[t("statsCost"), money(day.cost || 0)]] : [])];
        tip.innerHTML = `<strong>${escape(dayLabel(day.day, true))}</strong>` +
          rows.map(([label, value]) => `<span><em>${escape(label)}</em><b>${escape(value)}</b></span>`).join("") +
          `<small>${escape(t(view.day === day.day ? "statsDayAgain" : "statsDayClick"))}</small>`;
        tip.hidden = false;
        const area = box.getBoundingClientRect(), place = bar.getBoundingClientRect(), page = UiZoom.page;
        const left = Math.min(Math.max(page(place.left + place.width / 2 - area.left) - tip.offsetWidth / 2, 0), page(area.width) - tip.offsetWidth);
        tip.style.left = left + "px";
        tip.style.top = Math.max(0, page(place.top - area.top) - tip.offsetHeight - 6) + "px";
      });
    }

    function body() {
      const periods = [7, 30, 90].map((days) =>
        `<button class="segment${view.days === days ? " active" : ""}" aria-pressed="${view.days === days}" data-action="stats-days" data-days="${days}">${escape(t("statsDays").replace("{days}", days))}</button>`).join("");
      const head = `<div class="stats-head"><div class="segmented">${periods}</div>` +
        `<button class="icon-button" data-action="stats-refresh" title="${escape(t("refresh"))}" aria-label="${escape(t("refresh"))}">${icon("refresh")}</button></div>`;
      if (view.error) return head + `<div class="stats-empty">${escape(view.error)}</div>`;
      if (!view.data) return head + `<div class="stats-empty">${escape(t("loading"))}</div>`;
      const data = view.data, total = data.total;
      if (!total.turns && !view.day) return head + `<div class="stats-empty">${icon("activity")}<p>${escape(t("statsEmpty"))}</p></div>`;
      const cache = share(total.cached, total.fresh);
      const tiles = [
        ["statsTurns", formatNumber(total.turns), t("statsChats").replace("{count}", plural("statsChatsCount", total.chats))],
        ["statsRead", short(total.read), t("statsCalls").replace("{count}", formatNumber(total.calls))],
        ["statsWritten", short(total.written), total.seconds ? t("statsSpeed").replace("{speed}", formatNumber(Math.round(total.written / total.seconds * 10) / 10)) : ""],
        ["statsTime", time(total.seconds), total.turns ? t("statsPerTurn").replace("{time}", time(total.seconds / total.turns)) : ""],
        ["statsCache", cache === null ? "—" : cache + "%", cache === null ? t("statsCacheNone") : t("statsLost").replace("{lost}", short(total.lost))],
        // What OpenRouter charged, for the answers it priced (none before prices were kept).
        ...(total.priced ? [["statsCost", money(total.cost), t("statsCostNote").replace("{count}", formatNumber(total.priced))]] : []),
        // A stronger model's advice and the models the agent called (sim_gui/services/spending.py).
        ...(total.others ? [["statsOthers", money(total.others.cost), t("statsOthersNote").replace("{count}", formatNumber(total.others.calls))]] : []),
      ];
      // A picked day: the cards count it alone, and say so.
      const picked = view.day ? `<div class="stats-picked">${icon("clock")}<span>${escape(t("statsDayOnly").replace("{day}", dayLabel(view.day, true)))}</span>` +
        `<button class="btn small" data-action="stats-day" data-day="">${escape(t("statsDayAll"))}</button></div>` : "";
      return head + picked +
        `<div class="stats-tiles">${tiles.map(([label, value, note]) =>
          `<div class="stats-tile"><span>${escape(t(label))}</span><strong>${escape(value)}</strong><small>${escape(note)}</small></div>`).join("")}</div>` +
        chart(data) + models(data) + longest(data) + chats(data);
    }

    /* One bar per day for the chosen measure; tokens are read and written, stacked. */
    function chart(data) {
      if (view.metric === "cost" && !data.total.priced) view.metric = "tokens";
      const tabs = metrics(data).map((metric) =>
        `<button class="segment${view.metric === metric ? " active" : ""}" aria-pressed="${view.metric === metric}" data-action="stats-metric" data-metric="${metric}">${escape(t("statsMetric_" + metric))}</button>`).join("");
      const days = data.by_day;
      const value = (day) => view.metric === "tokens" ? day.read + day.written : view.metric === "seconds" ? day.seconds
        : view.metric === "turns" ? day.turns : view.metric === "cost" ? day.cost || 0 : share(day.cached, day.fresh) ?? 0;
      const top = view.metric === "cost" ? Math.max(1e-9, ...days.map(value)) : Math.max(1, ...days.map(value));
      const width = 640, height = 168, base = 140, gap = days.length > 60 ? 1 : 3;
      const bar = (width - 40) / days.length;
      // A picture has no start and end of its own: read from right to left, its first day is on the right.
      const along = (x, wide = 0) => (Way.rtl() ? width - x - wide : x);
      let marks = "";
      days.forEach((day, index) => {
        const w = Math.max(1, bar - gap), x = along(36 + index * bar + gap / 2, w);
        const full = value(day), tall = (full / (view.metric === "cache" ? 100 : top)) * (base - 12);
        const label = `${dayLabel(day.day, true)}: ` + (view.metric === "tokens"
          ? `${t("statsRead")} ${formatNumber(day.read)}, ${t("statsWritten")} ${formatNumber(day.written)}`
          : view.metric === "seconds" ? time(day.seconds) : view.metric === "turns" ? `${t("statsTurns")} ${day.turns}`
          : view.metric === "cost" ? money(day.cost || 0)
          : (share(day.cached, day.fresh) === null ? t("statsCacheNone") : Way.ltr(share(day.cached, day.fresh) + "%")));
        let body = "";
        if (view.metric === "tokens" && full) {
          const written = (day.written / full) * tall;
          body = `<rect class="bar-a" x="${x}" y="${base - tall}" width="${w}" height="${Math.max(0, tall - written)}" rx="2"/>` +
            `<rect class="bar-b" x="${x}" y="${base - written}" width="${w}" height="${written}" rx="1"/>`;
        } else if (full) body = `<rect class="bar-a" x="${x}" y="${base - tall}" width="${w}" height="${tall}" rx="2"/>`;
        const picked = view.day === day.day ? " picked" : view.day ? " dimmed" : "";
        marks += `<g class="stats-bar${picked}" data-index="${index}" data-action="stats-day" data-day="${escape(day.day)}" role="button" tabindex="0" aria-label="${escape(label)}">` +
          `<rect class="bar-hit" x="${x - gap / 2}" y="8" width="${bar}" height="${base - 8}"/>${body}</g>`;
      });
      const step = Math.ceil(days.length / 8);
      const labels = days.map((day, index) => index % step ? "" :
        `<text x="${along(36 + index * bar + bar / 2)}" y="${base + 18}" text-anchor="middle">${escape(dayLabel(day.day))}</text>`).join("");
      const axis = view.metric === "cache" ? ["100%", "50%"] : view.metric === "seconds" ? [time(top), time(top / 2)]
        : view.metric === "cost" ? [money(top), money(top / 2)] : [short(top), short(top / 2)];
      const legend = view.metric === "tokens"
        ? `<div class="stats-legend"><span><i class="bar-a"></i>${escape(t("statsRead"))}</span><span><i class="bar-b"></i>${escape(t("statsWritten"))}</span></div>` : "";
      return `<section class="stats-card"><header><h4>${escape(t("statsByDay"))}</h4><div class="segmented small">${tabs}</div></header>` +
        `<div class="stats-chart-box"><div class="stats-tip" hidden></div><svg class="stats-chart" viewBox="0 0 ${width} ${height}" role="img" aria-label="${escape(t("statsByDay"))}">` +
        [["grid", base - 12], ["grid", (base - 12) / 2], ["axis", 0]].map(([cls, high]) =>
          `<line class="${cls}" x1="${along(36)}" x2="${along(width - 4)}" y1="${base - high}" y2="${base - high}"/>`).join("") +
        // "end" is the end of the line there too: the figures stand outside the axis on either side.
        [base - 12, (base - 12) / 2].map((high, at) => `<text class="tick" x="${along(32)}" y="${base - high + 4}" text-anchor="end">${escape(axis[at])}</text>`).join("") +
        marks + `<g class="labels">${labels}</g></svg></div>${legend}</section>`;
    }

    function models(data) {
      if (!data.by_model.length) return "";
      // Words in a script the reader does not use (Settings -> Experimental): a column once there are any.
      const slips = data.by_model.some((row) => row.slips);
      const priced = !!data.total.priced;
      const rows = data.by_model.map((row) => {
        const cache = share(row.cached, row.fresh);
        return `<tr><td class="stats-name" title="${escape(row.model)}">${escape(row.model)}</td><td>${formatNumber(row.turns)}</td>` +
          `<td>${short(row.read)}</td><td>${short(row.written)}</td><td>${escape(time(row.seconds))}</td>` +
          `<td>${row.speed ? formatNumber(row.speed) : "—"}</td><td>${cache === null ? "—" : cache + "%"}</td>` +
          `${slips ? `<td data-slips>${row.slips ? formatNumber(row.slips) : "—"}</td>` : ""}` +
          `${priced ? `<td data-cost>${row.cost ? escape(money(row.cost)) : "—"}</td>` : ""}</tr>`;
      }).join("");
      return `<section class="stats-card"><header><h4>${escape(t("statsByModel"))}</h4></header><div class="stats-table-wrap"><table class="stats-table">` +
        `<thead><tr><th>${escape(t("statsModel"))}</th><th>${escape(t("statsTurns"))}</th><th>${escape(t("statsRead"))}</th>` +
        `<th>${escape(t("statsWritten"))}</th><th>${escape(t("statsTime"))}</th><th title="${escape(t("statsSpeedHelp"))}">${escape(t("statsSpeedShort"))}</th>` +
        `<th>${escape(t("statsCache"))}</th>${slips ? `<th title="${escape(t("statsSlipsHelp"))}">${escape(t("statsSlips"))}</th>` : ""}` +
        `${priced ? `<th>${escape(t("statsCost"))}</th>` : ""}` +
        `</tr></thead><tbody>${rows}</tbody></table></div></section>`;
    }

    function longest(data) {
      if (!data.longest.length) return "";
      const top = Math.max(1, ...data.longest.map((row) => row.seconds));
      const rows = data.longest.map((row) =>
        `<button class="stats-turn" data-action="stats-open" data-chat="${escape(row.chat)}" data-message="${escape(row.message || "")}">` +
        `<span class="stats-turn-bar" style="--fill:${Math.round((100 * row.seconds) / top)}%"></span>` +
        `<span class="stats-turn-title">${escape(row.title || t("untitled"))}</span>` +
        `<span class="stats-turn-meta">${escape(Way.dots(time(row.seconds), Way.ltr(`${short(row.read)} / ${short(row.written)}`), row.model))}</span></button>`).join("");
      return `<section class="stats-card"><header><h4>${escape(t("statsLongest"))}</h4></header><div class="stats-turns">${rows}</div></section>`;
    }
    function chats(data) {
      if (!data.chats.length) return "";
      const top = Math.max(1, ...data.chats.map((row) => row.read + row.written));
      const rows = data.chats.map((row) =>
        `<button class="stats-turn" data-action="stats-open" data-chat="${escape(row.id)}" data-message="">` +
        `<span class="stats-turn-bar" style="--fill:${Math.round((100 * (row.read + row.written)) / top)}%"></span>` +
        `<span class="stats-turn-title">${escape(row.title || t("untitled"))}</span>` +
        `<span class="stats-turn-meta">${escape(Way.dots(short(row.read + row.written), t("statsTurnsCount").replace("{count}", row.turns), time(row.seconds), row.cost && money(row.cost)))}</span></button>`).join("");
      return `<section class="stats-card"><header><h4>${escape(t("statsChatsTop"))}</h4></header><div class="stats-turns">${rows}</div></section>`;
    }

    async function handle(action, data) {
      if (action === "stats-days") {
        view.days = Number(data.days) || 30;
        await load();
      } else if (action === "stats-refresh") await load();
      else if (action === "stats-day") {
        // The same bar again, or "All days": back to the whole period.
        view.day = data.day && data.day !== view.day ? data.day : "";
        await load();
      }
      else if (action === "stats-metric") {
        view.metric = METRICS.includes(data.metric) ? data.metric : "tokens";
        draw();
      } else if (action === "stats-open") await openTurn(data.chat, data.message);
      else return false;
      return true;
    }
    function reset() {
      view.data = null;
      view.day = "";
    }
    return { page, handle, reset };
  } };
})();
