"use strict";
window.Icons = (() => {
  const paths = {
    agents:
      '<circle cx="9" cy="7" r="3"/><path d="M3 21v-3a6 6 0 0 1 12 0v3m3-17a3 3 0 0 1 0 6m1 4a5 5 0 0 1 3 4v3"/>',
    image:
      '<rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="8" cy="8" r="1.5"/><path d="m21 16-5-5-9 10m-4-4 4-4 4 4"/>',
    spark:
      '<path d="M12 2v5m0 10v5M2 12h5m10 0h5M4.93 4.93l3.54 3.54m7.06 7.06 3.54 3.54M4.93 19.07l3.54-3.54m7.06-7.06 3.54-3.54M7 3.34l2.5 4.33m5 8.66 2.5 4.33M3.34 17l4.33-2.5m8.66-5L20.66 7M3.34 7l4.33 2.5m8.66 5 4.33 2.5M7 20.66l2.5-4.33m5-8.66L17 3.34"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    minus: '<path d="M5 12h14"/>',
    fit: '<path d="M3 8V3h5M21 8V3h-5M3 16v5h5M21 16v5h-5"/><rect x="8" y="8" width="8" height="8" rx="1"/>',
    mic: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21m-3.5 0h7"/>',
    chart: '<path d="M4 20h16M6.5 16.5v-5m5 5V7m5 9.5v-8"/>',
    "arrow-right": '<path d="M5 12h14m-6-6 6 6-6 6"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    search: '<circle cx="10.8" cy="10.8" r="6.8"/><path d="m16 16 5 5"/>',
    "zoom-in": '<circle cx="10.8" cy="10.8" r="6.8"/><path d="m16 16 5 5"/><path d="M10.8 8v5.6M8 10.8h5.6"/>',
    "panel-left":
      '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16"/>',
    "panel-right":
      '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M15 4v16"/>',
    folder:
      '<path d="M3 7a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v10a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1Z"/>',
    "folder-plus":
      '<path d="M3 7a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v10a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1Z M12 11v6m-3-3h6"/>',
    chevrons: '<path d="m8 9 4-4 4 4m-8 6 4 4 4-4"/>',
    "chevron-down": '<path d="m6 9 6 6 6-6"/>',
    "chevron-right": '<path d="m9 6 6 6-6 6"/>',
    "arrow-up-right": '<path d="M7 17 17 7M7 7h10v10"/>',
    "arrow-up": '<path d="m6 11 6-6 6 6M12 5v15"/>',
    "arrow-down": '<path d="m6 13 6 6 6-6M12 19V4"/>',
    pause: '<path d="M9 5v14M15 5v14"/>',
    play: '<path d="M7 4.5v15l12-7.5Z"/>',
    "arrow-left": '<path d="m10 6-6 6 6 6M4 12h16"/>',
    archive:
      '<rect x="3" y="3" width="18" height="5" rx="1"/><path d="M5 8v12h14V8m-10 4h6"/>',
    settings:
      '<path d="m9 3-1 3-3 1-2 3 2 2-1 3 3 3h3l2 3 3-1 1-3 3-1 2-3-2-2 1-3-3-3h-3l-2-3Z"/><circle cx="12" cy="12" r="3"/>',
    sliders: '<path d="M4 7h9m4 0h3M4 17h3m4 0h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
    import: '<path d="M14 3h6v18H4v-7M3 7h10m-4-4 4 4-4 4"/>',
    export: '<path d="M14 3h6v18H4v-7M13 7H3m4-4L3 7l4 4"/>',
    eye: '<path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/>',
    "eye-off": '<path d="M10.5 5.1A10 10 0 0 1 12 5c6.4 0 10 7 10 7a17 17 0 0 1-3 3.8M6.5 6.7A16 16 0 0 0 2 12s3.6 7 10 7a10 10 0 0 0 5-1.3M9.9 9.9a3 3 0 0 0 4.2 4.2M3 3l18 18"/>',
    code: '<path d="m8 7-5 5 5 5m8-10 5 5-5 5M14 4l-4 16"/>',
    terminal:
      '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="m7 8 4 4-4 4m6 0h4"/>',
    shield:
      '<path d="m12 3 8 3v6c0 5-8 9-8 9s-8-4-8-9V6Z"/><path d="m8.5 12 2.5 2.5 4.5-5"/>',
    lock: '<rect x="5" y="10" width="14" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3m-4 4v3"/>',
    plan: '<rect x="5" y="4" width="14" height="17" rx="2"/><path d="M9 3h6v3H9Zm0 8h6m-6 4h6"/>',
    diff: '<rect x="4" y="3" width="16" height="18" rx="2"/><path d="M8 8h8m-4-3v6m-4 5h8"/>',
    files:
      '<path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9Zm0 0v6h6M8 13h8m-8 4h5"/>',
    activity: '<path d="M3 12h4l3-8 4 16 3-8h4"/>',
    refresh:
      '<path d="M20 7v5h-5M4 17v-5h5m11 0a8 8 0 0 0-14-5M4 12a8 8 0 0 0 14 5"/>',
    "git-branch":
      '<circle cx="6" cy="5" r="2"/><circle cx="6" cy="19" r="2"/><circle cx="18" cy="5" r="2"/><path d="M6 7v10m12-10c0 7-12 2-12 9"/>',
    chat: '<path d="M21 11a8.4 8.4 0 0 1-1 4 8.5 8.5 0 0 1-7.5 4.5 8.4 8.4 0 0 1-4-1L3 20l1.5-5.5a8.4 8.4 0 0 1-1-4A8.5 8.5 0 0 1 8 3a8.4 8.4 0 0 1 4-1h.5a8.5 8.5 0 0 1 8 8Z"/>',
    pin: '<path d="m16 3 5 5-3 1-4 4 1 4-2 2-4-4-6 6 6-6-4-4 2-2 4 1 4-4Z"/>',
    more: '<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>',
    edit: '<path d="m16 3 5 5-12 12-6 1 1-6Zm-2 2 5 5"/>',
    copy: '<rect x="8" y="8" width="12" height="13" rx="2"/><path d="M16 8V3H3v13h5"/>',
    check: '<path d="m5 12 4 4L19 6"/>',
    close: '<path d="m6 6 12 12M6 18 18 6"/>',
    "check-circle": '<circle cx="12" cy="12" r="9"/><path d="m8.5 12.2 2.4 2.4 4.8-5"/>',
    "close-circle": '<circle cx="12" cy="12" r="9"/><path d="m9 9 6 6m0-6-6 6"/>',
    question: '<circle cx="12" cy="12" r="9"/><path d="M9.7 9.5a2.4 2.4 0 1 1 3.4 2.6c-.8.4-1.1.9-1.1 1.7m0 3v.2"/>',
    ban: '<circle cx="12" cy="12" r="9"/><path d="m6 6 12 12"/>',
    stop: '<rect x="6" y="6" width="12" height="12" rx="1" fill="currentColor" stroke="none"/>',
    bug: '<path d="M8 7h8v10a4 4 0 0 1-8 0Zm2 0V4h4v3M4 9l4 2m8 0 4-2M4 15h4m8 0h4M5 21l4-3m6 0 4 3M12 8v12"/>',
    cap: '<path d="M12 4.5 1.8 9.5 12 14.5l10.2-5L12 4.5Z"/><path d="M6 12v4.6c0 1.3 2.7 2.7 6 2.7s6-1.4 6-2.7V12M22.2 9.5v5.6"/>',
    star: '<path d="m12 3.2 2.7 5.6 6.1.8-4.5 4.2 1.1 6.1L12 17l-5.4 2.9 1.1-6.1-4.5-4.2 6.1-.8L12 3.2Z"/>',
    book: '<path d="M12 5C8 3 5 3 3 4v15c3-1 6-1 9 1 3-2 6-2 9-1V4c-2-1-5-1-9 1Zm0 0v15"/>',
    cpu: '<rect x="6" y="6" width="12" height="12" rx="2"/><rect x="9" y="9" width="6" height="6"/><path d="M9 2v4m6-4v4M9 18v4m6-4v4M2 9h4m-4 6h4m12-6h4m-4 6h4"/>',
    globe:
      '<circle cx="12" cy="12" r="9"/><ellipse cx="12" cy="12" rx="4" ry="9"/><path d="M3 12h18"/>',
    palette:
      '<circle cx="8" cy="9" r=".5"/><circle cx="12" cy="6" r=".5"/><circle cx="16" cy="9" r=".5"/><path d="M12 3a9 9 0 1 0 0 18h2a2 2 0 0 0 0-4h-1a2 2 0 0 1 0-4h4a4 4 0 0 0 4-4c0-4-5-6-9-6Z"/>',
    plug: '<path d="M9 3v5m6-5v5M6 8h12v3a6 6 0 0 1-12 0Zm6 9v5"/>',
    info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v6m0-11v1"/>',
    sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1 1m12 12 1 1M5 19l1-1M18 6l1-1"/>',
    moon: '<path d="M20 14a8 8 0 0 1-10-10 8.5 8.5 0 1 0 10 10Z"/>',
    monitor:
      '<rect x="3" y="3" width="18" height="14" rx="2"/><path d="M8 21h8m-4-4v4"/>',
    quote: '<path d="M4 5h16v11H9l-5 4Z"/><path d="M8 9h8m-8 3h5"/>',
    key: '<circle cx="8" cy="15" r="4"/><path d="m11 12 9-9m-4 4 3 3m-6 0 2 2"/>',
    zap: '<path d="M13 2 4 14h7l-1 8 9-12h-7Z"/>',
    flask: '<path d="M9 3h6m-5 0v6L4 19a2 2 0 0 0 2 3h12a2 2 0 0 0 2-3l-6-10V3M7 15h10"/>',
    layers: '<path d="m12 3 9 5-9 5-9-5Z"/><path d="m3 13 9 5 9-5"/>',
    link: '<path d="M10 14a4 4 0 0 0 6 0l3-3a4 4 0 0 0-6-6l-1 1m2 4a4 4 0 0 0-6 0l-3 3a4 4 0 0 0 6 6l1-1"/>',
    trash: '<path d="M4 7h16M9 7V4h6v3m-9 0 1 13h10l1-13"/>',
    bell: '<path d="M6 9a6 6 0 0 1 12 0c0 6 2.5 8 2.5 8h-17S6 15 6 9Z"/><path d="M10.3 20a1.9 1.9 0 0 0 3.4 0"/>',
    restore: '<path d="M4 12a8 8 0 1 0 2.3-5.6M4 4v4h4"/>',
    bookmark: '<path d="M7 4h10v16l-5-3.5L7 20z"/>',
    note: '<path d="M20 9v9a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h9z"/><path d="M15 4v3a2 2 0 0 0 2 2h3"/>',
    volume: '<path d="M11 5 6 9H3v6h3l5 4z"/><path d="M15.5 8.5a5 5 0 0 1 0 7M18.5 5.5a9 9 0 0 1 0 13"/>',
    command: '<path d="M8 6h8M8 12h8M8 18h5"/><path d="M4 6h.01M4 12h.01M4 18h.01"/>',
    keyboard: '<rect x="3" y="6" width="18" height="12" rx="2"/><path d="M7 10h.01M11 10h.01M15 10h.01M7 14h10"/>',
    maximize: '<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>',
    unmaximize: '<path d="M9 4v5H4M15 4v5h5M9 20v-5H4M15 20v-5h5"/>',
    board: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16M15 4v11"/>',
    list: '<path d="M9 6h11M9 12h11M9 18h11"/><path d="M4 6h1M4 12h1M4 18h1"/>',
    table: '<rect x="3" y="4.5" width="18" height="15" rx="2"/><path d="M3 9.5h18M3 14.5h18M9 9.5v10"/>',
    grip: '<path d="M9 6h.01M15 6h.01M9 12h.01M15 12h.01M9 18h.01M15 18h.01"/>',
    alert: '<path d="M12 4 2.5 20h19Z"/><path d="M12 10v4.5M12 17.5h.01"/>',
    server: '<rect x="3" y="4" width="18" height="7" rx="2"/><rect x="3" y="13" width="18" height="7" rx="2"/><path d="M7 7.5h.01M7 16.5h.01M11 7.5h6M11 16.5h6"/>',
    phone: '<rect x="7" y="2.5" width="10" height="19" rx="2.5"/><path d="M11 18.5h2"/>',
    books: '<path d="M4 4h4v16H4zM10 4h4v16h-4z"/><path d="m15.5 6.5 3.8-1 3.2 13.5-3.8 1z"/>',
    access: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="7.4" r=".9"/><path d="M7.4 10.2c3 .9 6.2.9 9.2 0M12 10.9v2.9m0 0-2.3 3.9M12 13.8l2.3 3.9"/>',
    cursor: '<path d="m5 4 14 6-6 2.4L10.4 19Z"/>',
    target: '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="4"/><circle cx="12" cy="12" r=".6"/>',
    upload: '<path d="M12 16V4m-5 5 5-5 5 5M4 20h16"/>',
  };
  /* The user's own icons (Settings -> Icons): SVG the app has cleaned (shapes only), by name.
     The logo stands in for "spark" unless that one has an icon of its own. */
  let custom = {};
  let userLogo = "";
  let version = 0;
  function setCustom(icons = {}, logo = "") {
    userLogo = typeof logo === "string" && logo.startsWith("<svg") ? logo : "";
    custom = { ...(userLogo ? { spark: userLogo } : {}), ...(icons || {}) };
    version++;
  }
  /* The app's logo: the user's own (Settings -> Icons), or the built-in mark from brand/, moving
     where asked unless animations are off (access_page.js). */
  function logo(cls = "", animated = false) {
    if (userLogo) return own(userLogo, cls);
    const still = !animated || !!document.documentElement.dataset.motion || matchMedia("(prefers-reduced-motion: reduce)").matches;
    return `<img class="${cls} brand-logo" src="brand/${still ? "mark" : "mark-animated"}.svg" alt="" draggable="false">`;
  }
  /* The icons that point along the line: turned round in a page read from right to left (.along in
     styles.css). A clock, a tick, a logo are the same in any language. */
  const ALONG = new Set(["arrow-left", "arrow-right", "arrow-up-right", "chevron-right", "import", "export", "list", "command"]);
  const pointing = (name, cls) => (ALONG.has(name) ? `${cls} along`.trim() : cls);
  function builtin(name, cls = "") {
    return `<svg class="${pointing(name, cls)}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${(Object.hasOwn(paths, name) && paths[name]) || paths.files}</svg>`;
  }
  function own(svg, cls = "") {
    return svg.replace(/^<svg\b/, `<svg class="${cls} custom-icon" aria-hidden="true" focusable="false"`);
  }
  function icon(name, cls = "") {
    // Own names only: "constructor" or "__proto__" from an answer's markup must not reach Object's own.
    const svg = Object.hasOwn(custom, name) ? custom[name] : "";
    return svg && svg.startsWith("<svg") ? own(svg, pointing(name, cls)) : builtin(name, cls);
  }
  function hydrate(root = document) {
    root.querySelectorAll("[data-icon]").forEach((el) => {
      el.innerHTML = icon(el.dataset.icon);
    });
    root.querySelectorAll("[data-logo]").forEach((el) => {
      el.innerHTML = logo("", el.dataset.logo === "animated");
      // Five rounds (brand/mark-animated.svg, 9 seconds that end in the still mark), then it rests: a
      // picture that never stops has the window drawn anew for as long as it is open.
      const moving = el.querySelector('img[src$="mark-animated.svg"]');
      if (moving) setTimeout(() => { moving.src = "brand/mark.svg"; }, 9600);
    });
  }
  return { icon, logo, hydrate, setCustom, builtin, own, names: () => Object.keys(paths), version: () => version };
})();
