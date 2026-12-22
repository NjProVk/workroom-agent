/* A chat under a security program (Settings -> Bug bounty): the badge over it, which says whose rules it
   works by and from which machine, what opens from the badge, and the notice in an answer about what the
   app did not let through. The app decides (sim_gui/program_hub.py); this shows it. */
window.ProgramChat = (function programChat() {
  "use strict";
  const LISTED = 6; // refusals told one by one; the journal has them all
  const ADDED = new Set(["outside", "redirect"]); // what becomes readable once its host is a helper

  return { create(host) {
    const { state, rpc, t, escape, icon, plural, listed, popover, closePopover, toast, markup, openJournal, openProgram, reason } = host;
    const view = { key: "", whose: "", told: null, turn: 0, timer: 0 };
    const words = (key, values = {}) => Object.entries(values).reduce((text, [name, value]) => text.replaceAll(`{${name}}`, value), t(key));
    // `name` in a text is shown as code.
    const rich = (text) => escape(text).replace(/`([^`]+)`/g, "<code>$1</code>");
    const cap = (text) => text.charAt(0).toLocaleUpperCase(document.documentElement.lang || "en") + text.slice(1);

    /* The badge ----------------------------------------------------------------------------------------- */
    /* With every drawing of the chat; the app is asked when the chat is another one, or its work began or
       ended. With no chat open it is asked about the folder the next one will work in (the start page). */
    function follow() {
      const session = state.current, whose = session ? "chat|" + session.id : "folder|" + host.project();
      const key = whose + (session ? "|" + session.status : "");
      if (key === view.key) return;
      if (whose !== view.whose) { view.told = null; draw(); }
      Object.assign(view, { key, whose });
      refresh();
    }
    async function refresh() {
      const id = state.current?.id, project = host.project(), turn = ++view.turn;
      const told = id || project ? await rpc("program_chat", id ? { id } : { project }).catch(() => null) : null;
      if (turn !== view.turn) return;
      view.told = told;
      draw();
      host.changed();
    }
    function draw() {
      const told = view.told, shown = document.getElementById(state.current ? "program-badge" : "welcome-program");
      for (const node of document.querySelectorAll(".program-badge")) node.hidden = node !== shown || !told;
      if (told && shown) badge(shown, told);
    }
    function badge(node, told) {
      const trouble = !!(told.unreadable || told.trouble), name = told.name || t("bounty");
      node.classList.toggle("trouble", trouble);
      node.setAttribute("aria-label", listed([words("bountyBadge", { name }), told.machine]));
      markup(node, `${icon(trouble ? "alert" : "target")}<span class="name">${escape(name)}</span>` +
        (told.machine ? `<span class="from">${icon("monitor")}<bdi>${escape(told.machine)}</bdi></span>` : ""));
    }

    /* What opens from it -------------------------------------------------------------------------------- */
    async function open(anchor) {
      await refresh();
      if (!view.told) return;
      popover(anchor, card(view.told));
      const box = document.getElementById("popover").firstElementChild;
      clearInterval(view.timer);
      if (view.told.resting?.length) view.timer = setInterval(() => count(box), 1000);
      if (!view.told.id || !state.current) return;
      const lines = await rpc("program_chat_lines", { id: state.current.id }).catch(() => null);
      const place = box.querySelector("[data-lines]");
      if (lines && place) place.textContent = plural("bountyLinesCount", lines.lines) + (lines.refused ? ", " + plural("bountyRefusedCount", lines.refused) : "");
    }
    function card(told) {
      const item = (action, glyph, label, data = "", small = "") =>
        `<button class="menu-item" data-action="${action}" data-program="${escape(told.id)}" ${data}>${icon(glyph)}<span>${escape(label)}${small}</span></button>`;
      const setUp = item("program-setup", "settings", t("bountySetUp"));
      if (!told.id) return `<div class="program-card"><p class="wait">${icon("alert")}<span>${escape(t("bountyUnreadable"))}</span></p>${setUp}</div>`;
      const facts = [plural("bountyTargetsCount", told.targets), ...(told.exclusions ? [plural("bountyExclusionsCount", told.exclusions)] : []), plural("bountyHelpersCount", told.helpers)].join(" · ");
      const part = told.part ? told.part.targets === null || told.part.targets === undefined ? "" : told.part.targets.length
        ? words("bountyPart", { targets: listed(told.part.targets) }) : t("bountyPartNone") : "";
      // Where the last call went out from, and where else the chat may work.
      const from = !state.current ? "" : told.machine ? words("bountyWorksFrom", { place: "\n" }).split("\n").map(escape).join(`<b><bdi>${escape(told.machine)}</bdi></b>${told.from ? `, <bdi>${escape(told.from)}</bdi>` : ""}`)
        : told.here ? escape(t("bountyWorksHere")) : "";
      const others = [...(told.here && told.machine ? [t("bountyHereShort")] : []), ...told.machines.filter((name) => name !== told.machine)];
      const also = others.length ? escape(words("bountyAlsoFrom", { places: listed(others) })) : "";
      const until = (row) => `data-host="${escape(row.host)}" data-until="${row.seconds ? Date.now() + row.seconds * 1000 : 0}"`;
      return `<div class="program-card"><div class="head"><strong>${escape(told.name)}</strong><span class="channel-badge">${escape(host.platform(told.platform))}</span></div>` +
        (told.trouble ? `<p class="wait" role="alert">${icon("alert")}<span>${escape(words("bountyTrouble", { reason: reason(told.trouble) }))}</span></p>` : "") +
        `<p class="facts">${escape(facts)}<br>${escape(cap(words("bountyPace", { rate: told.rate })))}</p>` + (part ? `<p class="facts">${escape(part)}</p>` : "") + (told.hidden ? `<p class="facts">${escape(t("bountyHidden"))}</p>` : "") +
        (from || also ? `<p class="facts now">${icon("monitor")}<span>${[from, also].filter(Boolean).join("<br>")}</span></p>` : "") +
        told.resting.map((row) => `<p class="wait" role="status" ${until(row)}>${icon("clock")}<span>${resting(row)}</span></p>`).join("") +
        `<div class="menu-separator"></div>` + (state.current ? item("program-journal", "list", t("bountyChatJournal"), `data-chat="${escape(state.current.id)}"`, '<small data-lines>…</small>') : "") +
        (told.link ? item("program-link", "arrow-up-right", t("bountyLinkOpen"), `data-url="${escape(told.link)}"`) : "") + setUp + `</div>`;
    }
    const resting = (row) => rich(words(row.seconds ? "bountyResting" : "bountyRestingAsks", { host: "`" + row.host + "`", seconds: row.seconds }));
    /* The pause counted down while the card is open; at its end the app is asked how things are. */
    function count(box) {
      if (!box.isConnected) { clearInterval(view.timer); return; }
      for (const row of box.querySelectorAll("[data-until]")) {
        const until = Number(row.dataset.until);
        if (!until) continue;
        const seconds = Math.ceil((until - Date.now()) / 1000);
        if (seconds > 0) row.lastElementChild.innerHTML = resting({ host: row.dataset.host, seconds });
        else row.remove();
      }
    }

    /* The notice in an answer ----------------------------------------------------------------------------- */
    const name = (row) => row.address || row.machine;
    function why(row) {
      const key = "bountyTried_" + row.kind;
      return words(key, { rule: "`" + row.rule + "`", detail: "`" + row.detail + "`" });
    }
    const short = (row) => t("bountyRefused_" + row.kind);
    const times = (row) => row.count > 1 ? ` <em>×${row.count}</em>` : "";
    const adds = (row, label, chat) => row.added ? `<span class="added">${icon("check")}${escape(t("bountyAdded"))}</span>`
      : ADDED.has(row.kind) ? `<button class="btn" data-action="program-helper" data-chat="${escape(chat)}" data-address="${escape(row.address)}" aria-label="${escape(t("bountyAddHelper") + ": " + row.address)}">${icon("plus")}${escape(t(label))}</button>` : "";
    /* The HTML of a notice of refusals in the chat's answer; null for any other block. */
    function notice(block, chat) {
      const rows = block.key === "programRefused" ? block.params?.rows : null;
      if (!rows?.length) return null;
      const waits = rows.some((row) => ADDED.has(row.kind) && !row.added);
      const journal = `<button class="btn" data-action="program-journal" data-program="${escape(block.params.program)}" data-chat="${escape(chat)}" data-only="refused">${escape(t("bountyJournal"))}</button>`;
      const help = waits ? `<small>${escape(t("bountyAddHelperHelp"))}</small>` : "";
      if (rows.length === 1) {
        const row = rows[0];
        return `${icon("close")}<strong>${escape(cap(short(row)))}: <bdi>${escape(name(row))}</bdi>${times(row)}</strong>` +
          `<p>${rich(why(row))} ${escape(t("bountyNotSent"))}</p><div class="acts">${adds(row, "bountyAddHelper", chat)}${journal}${help}</div>`;
      }
      return `${icon("close")}<strong>${escape(t("programRefused"))}: ${escape(plural("bountyAddressesCount", rows.length))}</strong>` +
        `<ul>${rows.slice(0, LISTED).map((row) => `<li><code>${escape(name(row))}</code>${times(row)}<span title="${escape(why(row).replaceAll("`", ""))}">${escape(short(row))}</span>${adds(row, "bountyAddHelperShort", chat)}</li>`).join("")}</ul>` +
        `<div class="acts">${journal}<small>${escape([rows.length > LISTED ? words("bountyMoreRefused", { count: rows.length - LISTED }) : "", waits ? t("bountyAddHelperHelp") : ""].filter(Boolean).join(" · "))}</small></div>`;
    }

    async function handle(action, data, button) {
      if (!action.startsWith("program-")) return false;
      try {
        switch (action) {
          case "program-badge":
            await open(button);
            return true;
          case "program-journal":
            closePopover();
            await openJournal(data.program, data.chat, data.only || "");
            return true;
          case "program-setup":
            closePopover();
            await openProgram(data.program);
            return true;
          case "program-link":
            closePopover();
            await rpc("open_url", { url: data.url });
            return true;
          case "program-helper": {
            button.disabled = true; // the app marks the notice, and the chat is drawn anew with it
            const answer = await rpc("program_helper", { chat: data.chat, address: data.address });
            if (answer.problem) { button.disabled = false; toast(reason(answer.problem), true); }
            return true;
          }
        }
      } catch (error) {
        if (button) button.disabled = false;
        toast(error.message, true);
        return true;
      }
      return false;
    }
    return { follow, refresh, notice, handle, told: () => view.told };
  } };
})();
