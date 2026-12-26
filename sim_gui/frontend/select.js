"use strict";

// The form keeps its native value, while choices render inside the web page.
window.InlineSelect = (() => {
  const views = new WeakMap();
  let active;
  function close(focus = false) {
    if (!active) return;
    const { trigger, menu } = active;
    active = null;
    menu.remove();
    trigger.setAttribute("aria-expanded", "false");
    if (focus) trigger.focus();
  }
  function refresh(select) {
    const trigger = views.get(select);
    if (!trigger) return;
    const option = select.selectedOptions[0], face = option?.dataset.face; // what the button says where the choice alone would not be understood
    const chosen = face || option?.textContent || "—";
    trigger.firstChild.textContent = chosen;
    // Its name with what is chosen, as it stands on the button: a voice command says what it sees.
    trigger.setAttribute("aria-label", [!face && trigger.dataset.name, chosen.trim()].filter(Boolean).join(": "));
    trigger.disabled = select.disabled || !select.options.length;
  }
  function show(select, trigger) {
    close();
    const menu = document.createElement("div");
    menu.className = "inline-select-menu";
    menu.setAttribute("role", "listbox");
    menu.setAttribute("aria-label", trigger.dataset.name || trigger.getAttribute("aria-label"));
    const options = [...select.options].filter(option => !option.disabled);
    if (!options.length) return;
    let group = null;
    const buttons = options.map(option => {
      const own = option.parentElement.matches("optgroup") ? option.parentElement : null;
      if (own && own !== group) {
        const label = document.createElement("div");
        label.className = "inline-select-group";
        label.textContent = own.label;
        menu.append(label);
      }
      group = own;
      const button = document.createElement("button");
      button.type = "button";
      button.setAttribute("role", "option");
      button.setAttribute("aria-selected", String(option.selected));
      button.textContent = option.textContent;
      if (option.dataset.note) { // what choosing it means, in a line of its own, apart from the plain ones
        const note = document.createElement("small");
        note.textContent = option.dataset.note;
        button.append(note);
        button.className = "inline-select-noted";
      }
      button.onclick = () => {
        select.value = option.value;
        close(true);
        select.dispatchEvent(new Event("change", { bubbles: true }));
      };
      menu.append(button);
      return button;
    });
    document.body.append(menu);
    // In the page's pixels, whatever the interface's scale (UiZoom).
    const screen = trigger.getBoundingClientRect(), page = window.UiZoom.page;
    const rect = { top: page(screen.top), bottom: page(screen.bottom), left: page(screen.left), width: page(screen.width) };
    const wide = page(innerWidth), high = page(innerHeight);
    const below = high - rect.bottom - 8;
    const up = below < 180 && rect.top > below;
    // As wide as its longest line, and no narrower than the field it opens from. A place of a page (browser.js) is no field.
    const least = rect.width > 9 ? Math.max(100, Math.min(rect.width, wide - 16)) : 0;
    Object.assign(menu.style, { width: "max-content", minWidth: least + "px", maxWidth: Math.max(least, Math.min(420, wide - 16)) + "px" });
    // Its beginning at the button's own: the left edge, or the right one in a page read from right to left.
    const from = window.Way.rtl() ? rect.left + rect.width - menu.offsetWidth : rect.left;
    menu.style.left = Math.max(8, Math.min(from, wide - menu.offsetWidth - 8)) + "px";
    menu.style.maxHeight = Math.min(300, Math.max(65, up ? rect.top - 8 : below)) + "px";
    menu.style.top = (up ? rect.top - menu.offsetHeight - 4 : rect.bottom + 4) + "px";
    trigger.setAttribute("aria-expanded", "true");
    active = { trigger, menu };
    buttons[Math.max(0, options.findIndex(option => option.selected))].focus();
    menu.addEventListener("keydown", event => {
      if (["Escape", "Tab"].includes(event.key)) {
        close(true);
        event.stopPropagation();
        if (event.key === "Escape") event.preventDefault();
      }
      const index = buttons.indexOf(document.activeElement);
      const next = { ArrowDown: index + 1, ArrowUp: index - 1, Home: 0, End: buttons.length - 1 }[event.key];
      if (next !== undefined) {
        event.preventDefault();
        buttons[Math.min(buttons.length - 1, Math.max(0, next))].focus();
      }
    });
  }
  function attach(select) {
    if (views.has(select)) return;
    const wrapper = document.createElement("span");
    wrapper.className = "inline-select";
    const trigger = document.createElement("button");
    trigger.type = "button";
    trigger.className = "inline-select-trigger";
    if (select.id) trigger.dataset.select = select.id;  // the same one in a page drawn anew
    // Its name for a screen reader: the select's own, its field's label (without the mark that it was changed), else the app's word for it.
    const label = select.labels[0] || select.closest(".setting-field")?.querySelector("label");
    trigger.dataset.name = select.getAttribute("aria-label") || (label?.querySelector("[data-label]") || label)?.textContent.trim() || api.fallbackLabel;
    trigger.setAttribute("aria-haspopup", "listbox");
    trigger.setAttribute("aria-expanded", "false");
    trigger.append(document.createTextNode(""), document.createElement("i"));
    select.before(wrapper);
    wrapper.append(select, trigger);
    select.tabIndex = -1;
    select.setAttribute("aria-hidden", "true");
    select.addEventListener("focus", () => trigger.focus());
    select.addEventListener("change", () => refresh(select));
    trigger.onclick = () => active?.trigger === trigger ? close() : show(select, trigger);
    trigger.onkeydown = event => {
      if (["ArrowDown", "ArrowUp"].includes(event.key)) {
        event.preventDefault();
        show(select, trigger);
      }
    };
    views.set(select, trigger);
    refresh(select);
  }
  document.addEventListener("pointerdown", event => {
    if (active && !active.menu.contains(event.target) && !active.trigger.contains(event.target)) close();
  }, true);
  window.addEventListener("resize", () => close());
  window.addEventListener("blur", () => close());
  const api = { attach, refresh, close, open: show, fallbackLabel: "" };  // open: a list that is in no form, by any element
  return api;
})();

