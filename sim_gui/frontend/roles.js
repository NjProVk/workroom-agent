/* The parts every screen is made of, with the roles and the keys the ARIA patterns give them (WAI-ARIA APG): menus, rows of
   tabs, one choice out of several, a field with a list under it, and what the buttons of a row belong to. A screen says what
   it has by the roles in its markup; the keys come from here, so a page written later has them without a line of its own. */
window.Roles = { create(host) {
  "use strict";
  const { t } = host;
  const $ = (selector) => document.querySelector(selector);
  const shown = (node) => node.getClientRects().length > 0;
  const say = (node, name, value) => { if (node.getAttribute(name) !== String(value)) node.setAttribute(name, value); };
  const plain = (event) => !event.ctrlKey && !event.altKey && !event.metaKey;
  // The last thing done was done with the mouse: the focus is then left where it is.
  let mouse = false;
  document.addEventListener("pointerdown", () => { mouse = true; }, true);
  document.addEventListener("keydown", () => { mouse = false; }, true);
  let made = 0;
  const named = (node) => (node.id ||= "named-" + ++made);
  /* The one of these the key leads to; null when it is no key of theirs. */
  function led(event, nodes, at, across = false, down = true) {
    const turned = across && getComputedStyle(nodes[0]).direction === "rtl";
    const step = { ArrowDown: down && 1, ArrowUp: down && -1, ArrowRight: across && (turned ? -1 : 1), ArrowLeft: across && (turned ? 1 : -1) }[event.key];
    if (event.key === "Home") return nodes[0];
    if (event.key === "End") return nodes.at(-1);
    return step ? nodes[at < 0 ? (step > 0 ? 0 : nodes.length - 1) : (at + step + nodes.length) % nodes.length] : null;
  }

  /* Menus ----------------------------------------------------------------------------------------------------------- */
  const box = $("#popover"), ITEM = ".menu-item";
  const menu = { opener: null, anchor: null, held: null, typed: "", at: 0 };
  const items = () => [...box.querySelectorAll(ITEM)].filter((item) => !item.disabled && shown(item));
  box.addEventListener("focusin", ({ target }) => { menu.held = target; });
  /* What was just drawn in the popover: anchor is its button, or what was under the pointer (point). */
  function opened(anchor, point) {
    // Another list in the same menu's place (its switch flipped, "back") has the same opener.
    const again = !!menu.opener && !point && (anchor === menu.anchor || !anchor.isConnected || box.contains(anchor));
    if (!again) {
      closed();
      Object.assign(menu, { anchor, opener: point ? (document.activeElement === document.body ? anchor : document.activeElement) : anchor });
    }
    if (!point && anchor.matches("button")) say(anchor, "aria-expanded", true);
    const commands = [...box.querySelectorAll(ITEM)], labels = [...box.querySelectorAll(".menu-label")];
    box.removeAttribute("aria-label");
    box.removeAttribute("aria-labelledby");
    if (!commands.length) return void box.removeAttribute("role");
    // With something else than commands in it (a field to search in) it is a small window, not a menu.
    const whole = ![...box.querySelectorAll("button, input, select, textarea, a[href], [tabindex]")].some((node) => !commands.includes(node));
    say(box, "role", whole ? "menu" : "dialog");
    if (!point && anchor.matches("button") && !anchor.hasAttribute("aria-haspopup")) say(anchor, "aria-haspopup", whole ? "menu" : "dialog");
    if (labels[0]) say(box, "aria-labelledby", named(labels[0]));
    else say(box, "aria-label", anchor.getAttribute("aria-label") || anchor.title || anchor.textContent.trim().slice(0, 80) || t("sessionActions"));
    for (const line of box.querySelectorAll(".menu-separator")) say(line, "role", "separator");
    const chosen = new Set(commands.filter((item) => item.matches(".selected")).map((item) => item.dataset.action));
    let under = null;  // the heading an item stands under, when the menu has more than one
    for (const node of box.querySelectorAll(`.menu-label, .menu-separator, ${ITEM}`)) {
      if (!node.matches(ITEM)) {
        under = node.matches(".menu-label") && node !== labels[0] ? node : null;
        continue;
      }
      if (under) say(node, "aria-describedby", named(under));
      if (!whole) {
        if (node.matches(".selected")) say(node, "aria-current", true);
        continue;
      }
      node.tabIndex = -1;
      if (chosen.has(node.dataset.action)) {
        say(node, "role", "menuitemradio");
        say(node, "aria-checked", node.matches(".selected"));
      } else if (!node.hasAttribute("role")) say(node, "role", "menuitem");
    }
    if (mouse || box.contains(document.activeElement)) return;
    // Drawn anew after a switch in it was flipped: the focus is on that switch still.
    const held = again && menu.held && window.Access.again(menu.held, box);
    (held || (whole ? items().find((item) => item.matches(".selected")) || items()[0] : null))?.focus({ preventScroll: true });
  }
  /* The menu goes: who had opened it, when the focus was in it. */
  function closed() {
    const { opener } = menu, back = opener && box.contains(document.activeElement) ? opener : null;
    if (opener?.hasAttribute("aria-expanded")) say(opener, "aria-expanded", false);
    Object.assign(menu, { opener: null, anchor: null, held: null, typed: "" });
    return !back || back.isConnected ? back : window.Access.again(back, $(".app-shell"));
  }
  document.addEventListener("keydown", (event) => {
    if (box.classList.contains("hidden")) return;
    if (event.key === "Escape") {
      if (host.pending()) return;  // a message on its way is taken back first
      // The menu alone: what is behind it (a window, chosen chats) stays.
      event.preventDefault();
      event.stopPropagation();
      host.close();
      return;
    }
    const whole = box.getAttribute("role") === "menu", at = document.activeElement, own = box.contains(at);
    if (event.key === "Tab" && whole && own) return void host.close();  // and Tab itself goes on from the button
    const list = items();
    if (!list.length || !plain(event)) return;
    const field = own && at.matches("input, textarea") ? at : null;
    if (field) {
      if (event.key !== "ArrowDown") return;
      event.preventDefault();
      list[0].focus();
      return;
    }
    const found = led(event, list, list.indexOf(at));
    if (found) {
      event.preventDefault();
      event.stopPropagation();
      const above = !whole && event.key === "ArrowUp" && list.indexOf(at) === 0 && box.querySelector("input, textarea");
      (above || (!own ? list.find((item) => item.matches(".selected")) : null) || found).focus();
    } else if (whole && own && event.key.length === 1 && event.key !== " ") {
      // The letters typed one after another: the item that begins with them, the next one for a single letter.
      menu.typed = Date.now() - menu.at < 700 ? menu.typed + event.key.toLowerCase() : event.key.toLowerCase();
      menu.at = Date.now();
      const from = list.indexOf(at) + (menu.typed.length === 1 ? 1 : 0);
      [...list.slice(from), ...list.slice(0, from)].find((item) => item.textContent.trim().toLowerCase().startsWith(menu.typed))?.focus();
      event.preventDefault();
      event.stopPropagation();
    }
  }, true);

  /* Rows of tabs ------------------------------------------------------------------------------------------------------ */
  /* A row drawn without roles: which are its tabs, which one is shown, and the panel it opens. */
  function row(list, of, on, idOf, panelOf) {
    const sync = () => {
      const tabs = [...list.querySelectorAll(of)], first = tabs.find((tab) => on(tab) && shown(tab)) || tabs.find(shown);
      for (const tab of tabs) {
        tab.id ||= idOf(tab);
        const panel = document.getElementById(panelOf(tab));
        say(panel, "role", "tabpanel");
        say(tab, "role", "tab");
        say(tab, "aria-selected", on(tab));
        say(tab, "aria-controls", panel.id);
        if (tab.tabIndex !== (tab === first ? 0 : -1)) tab.tabIndex = tab === first ? 0 : -1;
        if (on(tab)) say(panel, "aria-labelledby", tab.id);
      }
      // A cross closes its tab under the mouse; from the keyboard the tab itself does, by Delete.
      for (const cross of list.querySelectorAll(".tab-close")) {
        say(cross, "aria-hidden", true);
        if (cross.tabIndex !== -1) cross.tabIndex = -1;
        say(cross.parentElement.querySelector('[role="tab"]'), "aria-keyshortcuts", "Delete");
      }
    };
    new MutationObserver(sync).observe(list, { subtree: true, childList: true, attributes: true, attributeFilter: ["class", "hidden"] });
    sync();
  }
  const above = (tab) => tab.closest(".surface-tab");
  row($(".surface-tabs"), "#code-tab, .surface-tab > button:first-child", (tab) => above(tab).matches(".active"),
    (tab) => "tab-" + encodeURIComponent(above(tab).dataset.tabKey || tab.dataset.action), (tab) => (tab.id === "code-tab" ? "conversation-scroll" : tab.dataset.action + "-content"));
  row($(".details-tabs"), "button", (tab) => tab.matches(".active"), (tab) => "details-" + tab.dataset.tab, () => "details-content");

  document.addEventListener("keydown", (event) => {
    if (event.defaultPrevented || !plain(event) || event.shiftKey) return;
    const one = event.target.closest?.('[role="tab"], [role="radio"]'), radio = one?.matches('[role="radio"]');
    const list = one?.closest(radio ? '[role="radiogroup"]' : '[role="tablist"]');
    if (!list) return;
    if (event.key === "Delete" && !radio) {
      const cross = above(one)?.querySelector(".tab-close");
      if (!cross) return;
      event.preventDefault();
      const all = [...list.querySelectorAll('[role="tab"]')].filter(shown), near = all[all.indexOf(one) + 1] || all[all.indexOf(one) - 1];
      const key = near && above(near)?.dataset.tabKey;
      cross.click();
      // To the tab beside the one that went.
      ([...list.querySelectorAll('[role="tab"], .surface-tab > button:first-child')].find((tab) => key && above(tab)?.dataset.tabKey === key) || $("#code-tab")).focus({ preventScroll: true });
      return;
    }
    const all = [...list.querySelectorAll(radio ? '[role="radio"]' : '[role="tab"]')].filter((node) => !node.disabled && shown(node));
    const down = list.getAttribute("aria-orientation") === "vertical";
    const next = led(event, all, all.indexOf(one), radio || !down, radio || down);
    if (!next) return;
    event.preventDefault();
    for (const node of all) node.tabIndex = node === next ? 0 : -1;
    next.focus();
    // What opening does is seen at once; where it costs something (a page that asks a server, a file to choose), Enter does it.
    if (list.dataset.keys !== "manual" && next !== one) next.click();
  });

  /* A field with a list under it --------------------------------------------------------------------------------------- */
  /* The field keeps the focus while the arrows go through the list (its own code moves .active): the row it is at is told. */
  function listed(field, list, of) {
    const sync = () => {
      const open = !list.classList.contains("hidden") && shown(list), rows = open ? [...list.querySelectorAll(of)] : [];
      const active = rows.find((one) => one.matches(".active"));
      say(list, "role", rows.length ? "listbox" : "group");
      rows.forEach((one, at) => {
        one.id = `${list.id}-${at}`;
        one.tabIndex = -1;
        say(one, "role", "option");
        say(one, "aria-selected", one === active);
      });
      if (active) say(field, "aria-activedescendant", active.id);
      else field.removeAttribute("aria-activedescendant");
      if (rows.length) say(field, "aria-controls", list.id);
      else field.removeAttribute("aria-controls");
      if (field.matches('[role="combobox"]')) say(field, "aria-expanded", rows.length > 0);
    };
    say(list, "aria-label", field.getAttribute("aria-label") || t("commands"));
    say(field, "aria-autocomplete", "list");
    new MutationObserver(sync).observe(list, { subtree: true, childList: true, attributes: true, attributeFilter: ["class"] });
    sync();
  }

  /* A list of buttons under the arrows: the chats of the sidebar, what a search has found, and the tools of a hook or a
     rule, these two begun from their field. */
  document.addEventListener("keydown", (event) => {
    if (event.defaultPrevented || !plain(event) || event.shiftKey || event.isComposing) return;
    const tools = event.target.closest?.(".hook-picker"), TOOL = ".rule-option, input[type=checkbox]";
    const row = event.target.closest?.(tools ? TOOL : ".session-row, .search-result:not(.palette-row)"), field = event.target.id === "session-search" || (tools && event.target.matches(".search-input")) ? event.target : null;
    const list = row?.closest("#sessions, .search-results, .hook-tools") || (field && event.key === "ArrowDown" && (tools ? tools.querySelector(".hook-tools") : $("#search-results")));
    if (!list || !["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) return;
    const rows = [...list.querySelectorAll(tools ? TOOL : ".session-row, .search-result")].filter(shown), at = rows.indexOf(row);
    const next = { ArrowDown: rows[at + 1], ArrowUp: rows[at - 1] || (at === 0 && (tools ? tools.querySelector(".search-input") : $("#session-search"))), Home: rows[0], End: rows.at(-1) }[event.key];
    if (field && !next) return;
    event.preventDefault();
    next?.focus();
  });

  /* Buttons called the same say what they belong to -------------------------------------------------------------------- */
  const called = (node) => (node.getAttribute("aria-label") || node.textContent.trim() || node.labels?.[0]?.textContent || node.title).trim();
  function belong(root) {
    const same = new Map();
    for (const node of root.querySelectorAll('button, input:is([type="checkbox"], [type="radio"])')) {
      const name = shown(node) && !node.closest('[role="tablist"], [role="listbox"]') && called(node);
      if (name) same.has(name) ? same.get(name).push(node) : same.set(name, [node]);
    }
    for (const nodes of same.values()) {
      if (nodes.length < 2) continue;
      const over = new Map();  // how many of them stand in each part of the page
      for (const node of nodes) for (let at = node.parentElement; at && at !== root; at = at.parentElement) over.set(at, (over.get(at) || 0) + 1);
      for (const node of nodes) {
        if (node.hasAttribute("aria-describedby")) continue;
        let own = node;
        while (over.get(own.parentElement) === 1) own = own.parentElement;
        // The name of its row; without a row of its own, that of the field before it.
        let title = own === node ? null : [...own.querySelectorAll("th, strong, b, h4, h5, code, [data-label], label")].find((one) => !one.closest("button") && !one.closest("label")?.querySelector("input, select, textarea") && one.textContent.trim());
        for (let at = node.previousElementSibling; own === node && at && !title; at = at.previousElementSibling) title = at.querySelector("[data-label], label");
        if (title) node.setAttribute("aria-describedby", named(title));
      }
    }
  }

  return { opened, closed, listed, belong };
} };
