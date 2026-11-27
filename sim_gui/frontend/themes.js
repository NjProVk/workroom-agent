/* The user's own themes: colours and fonts from a JSON file, laid over the built-in light or
   dark theme. The built-in themes live in styles.css and never change; a custom theme only
   overrides the CSS variables it names. Optional blocks tune one part of the screen; each of
   their keys falls back to a general colour. The documentation below is written for a person
   or another AI to produce such a file; the app checks every value again (services/themes.py). */
"use strict";
window.Themes = (() => {
  const FORMAT = "agent-sim-theme";
  // The Workroom Agent version that first understood each part of the format.
  const SINCE = "0.3.0";
  // key, what it paints (ru, en), light default, dark default. Keep in step with styles.css.
  // "system" means the operating system's own colour.
  const COLORS = [
    ["bg", "фон окна и ленты чата", "window and chat background", "#faf9f5", "#262624"],
    ["sidebar", "левая панель со списком чатов", "left sidebar with the chat list", "#f0efea", "#20201e"],
    ["panel", "правая панель (изменения, файлы, браузер)", "right panel (changes, files, browser)", "#fdfcf9", "#2b2b28"],
    ["card", "карточки, поле ввода, меню и окна", "cards, the prompt box, menus and dialogs", "#fffefa", "#30302c"],
    ["ink", "основной текст", "main text", "#302e2b", "#e8e5dc"],
    ["muted", "вторичный текст и подписи", "secondary text and captions", "#85827b", "#a6a39a"],
    ["subtle", "самые бледные подписи, подсказки в полях", "faintest captions, field placeholders", "#aaa69d", "#75736c"],
    ["line", "рамки и разделители", "borders and dividers", "#e5e2d9", "#414139"],
    ["hover", "фон под курсором", "background under the pointer", "#e8e6de", "#363630"],
    ["accent", "главный цвет: заливка основных кнопок, ссылки, активная вкладка, переключатели", "main colour: fill of primary buttons, links, the active tab, switches", "#be6848", "#d78e6a"],
    ["accent-hover", "accent под курсором", "accent under the pointer", "#ab573a", "#e6a180"],
    ["accent-soft", "бледный фон отмеченного (выбранные пункты, значки)", "pale background of marked items (selection, badges)", "#f5e9e0", "#47372b"],
    ["on-accent", "текст и значки поверх заливки accent (надпись на основной кнопке, стрелка отправки)", "text and icons on an accent fill (primary button label, the send arrow)", "#fff9ef", "#fff9ef"],
    ["green", "успех, «готово», добавленные строки", "success, done, added lines", "#648166", "#9bb59a"],
    ["code", "фон кода и блоков кода", "background of code", "#f0eee7", "#20201e"],
    ["danger", "ошибки, удалённые файлы, опасные кнопки", "errors, removed files, dangerous buttons", "#b74d45", "#b74d45"],
    ["warn", "предупреждения, почти полный контекст", "warnings, a nearly full context", "#c8553d", "#c8553d"],
    ["focus-ring", "контур кнопок и ссылок при работе с клавиатуры (по умолчанию = accent)", "outline of buttons and links when using the keyboard (default = accent)", "#be6848", "#d78e6a"],
    ["selection-bg", "фон текста, выделенного мышью", "background of text selected with the mouse", "system", "system"],
    ["selection-text", "текст в выделении", "selected text", "system", "system"],
  ];
  const FONTS = [
    ["ui", "весь интерфейс", "the whole interface", 'SimUI, "Segoe UI", sans-serif'],
    ["serif", "крупные заголовки", "large headings", "SimSerif, Georgia, serif"],
    ["code", "код и имена инструментов", "code and tool names", '"Cascadia Code", Consolas, monospace'],
  ];
  // block → [key, what it paints (ru, en), what it falls back to, light, dark]. Keep in step with styles.css.
  const BLOCKS = {
    chat: [
      ["bg", "фон ленты чата", "chat feed background", "bg", "#faf9f5", "#262624"],
      ["user-message-bg", "фон сообщения пользователя", "background of the user's message", "sidebar", "#f0efea", "#20201e"],
      ["user-message-text", "текст сообщения пользователя", "text of the user's message", "ink", "#302e2b", "#e8e5dc"],
      ["user-message-border", "рамка сообщения пользователя", "border of the user's message", "line", "#e5e2d9", "#414139"],
      ["assistant-message-bg", "фон ответа агента", "background of the agent's answer", "transparent", "transparent", "transparent"],
      ["assistant-message-text", "текст ответа агента", "text of the agent's answer", "ink", "#302e2b", "#e8e5dc"],
      ["link", "ссылки в ответах", "links in answers", "accent", "#be6848", "#d78e6a"],
      ["quote-border", "полоса слева у цитаты", "the bar left of a quote", "line", "#e5e2d9", "#414139"],
    ],
    composer: [
      ["bg", "фон поля ввода", "prompt box background", "card", "#fffefa", "#30302c"],
      ["text", "текст и курсор в поле ввода", "text and caret in the prompt box", "ink", "#302e2b", "#e8e5dc"],
      ["border", "рамка поля ввода", "prompt box border", "line", "#d7d3c8", "#414139"],
      ["border-focus", "рамка поля ввода, пока в нём печатают", "prompt box border while typing", "border", "#aaa18e", "#414139"],
      ["placeholder", "подсказка в пустом поле", "placeholder in the empty box", "subtle", "#aaa69d", "#75736c"],
    ],
    "tool-call": [
      ["bg", "фон карточки вызова инструмента и группы вызовов", "background of a tool call and of a group of calls", "panel", "#fdfcf9", "#2b2b28"],
      ["border", "рамка карточки и линия над выводом", "card border and the line above the output", "line", "#e5e2d9", "#414139"],
      ["name", "имя инструмента", "tool name", "ink", "#302e2b", "#e8e5dc"],
      ["output", "текст вывода инструмента", "text of the tool's output", "ink", "#302e2b", "#e8e5dc"],
      ["running", "состояние «выполняется»", "the running state", "accent", "#be6848", "#d78e6a"],
      ["done", "состояние «готово»", "the done state", "green", "#648166", "#9bb59a"],
      ["error", "состояние «ошибка»", "the error state", "—", "#bf6453", "#bf6453"],
    ],
    sidebar: [
      ["item-hover-bg", "чат под курсором", "a chat under the pointer", "hover", "#e8e6de", "#363630"],
      ["item-active-bg", "текущий чат", "the current chat", "hover", "#e8e6de", "#363630"],
      ["item-active-text", "название текущего чата", "the current chat's title", "ink", "#302e2b", "#e8e5dc"],
      ["group-label", "заголовки групп («Недавние сессии»)", "group headings (“Recent sessions”)", "muted", "#85827b", "#a6a39a"],
    ],
    "code-block": [
      ["bg", "фон блока кода", "code block background", "code", "#f0eee7", "#20201e"],
      ["text", "текст в блоке кода", "text in a code block", "ink", "#302e2b", "#e8e5dc"],
      ["border", "рамка блока кода", "code block border", "line", "#e5e2d9", "#414139"],
      ["inline-bg", "фон кода внутри фразы", "background of code inside a sentence", "code", "#f0eee7", "#20201e"],
      ["inline-text", "текст кода внутри фразы", "text of code inside a sentence", "ink", "#302e2b", "#e8e5dc"],
    ],
    diff: [
      ["added-bg", "подложка добавленной строки", "background of an added line", "—", "#55875516", "#55875516"],
      ["removed-bg", "подложка удалённой строки", "background of a removed line", "—", "#bd625b13", "#bd625b13"],
      ["added-marker", "текст добавленной строки и счётчики +", "text of an added line and the + counts", "green", "#648166", "#9bb59a"],
      ["removed-marker", "текст удалённой строки и счётчики −", "text of a removed line and the − counts", "—", "#b86b5c", "#b86b5c"],
    ],
    panel: [
      ["header-bg", "фон полосы вкладок правой панели", "background of the right panel's tab bar", "panel", "#fdfcf9", "#2b2b28"],
      ["tab-active-text", "надпись активной вкладки", "the active tab's label", "ink", "#302e2b", "#e8e5dc"],
      ["tab-indicator", "линия под активной вкладкой", "the line under the active tab", "accent", "#be6848", "#d78e6a"],
      ["divider", "граница панели и линия под вкладками", "the panel's edge and the line under its tabs", "line", "#e5e2d9", "#414139"],
    ],
  };
  const EXAMPLE = {
    format: FORMAT, version: 1, name: "Night blue", base: "dark",
    colors: { bg: "#0f1722", sidebar: "#0b111a", panel: "#121b27", card: "#162231", ink: "#e3ebf5", muted: "#93a4b8",
      subtle: "#5f7085", line: "#24344a", hover: "#1b2a3c", accent: "#5aa9ff", "accent-hover": "#7cbcff",
      "accent-soft": "#16324f", "on-accent": "#06121f", green: "#7fc8a0", code: "#0b131d" },
    fonts: { ui: '"Segoe UI", system-ui, sans-serif', code: '"JetBrains Mono", "Cascadia Code", Consolas, monospace' },
    composer: { "border-focus": "#5aa9ff" },
    "tool-call": { error: "#ff6b6b" },
    sidebar: { "item-active-bg": "#16324f" },
  };

  /* -- colours: what the app computes for keys a theme leaves out ------------------------- */
  const LIGHT_ON = "#fff9ef", DARK_ON = "#16130f";
  function rgbOf(color) {
    const value = String(color || "").trim();
    const hex = value.match(/^#([0-9a-f]{3,8})$/i);
    if (hex) {
      const digits = hex[1].length <= 4 ? [...hex[1]].map((c) => c + c).join("") : hex[1];
      return [0, 2, 4].map((at) => parseInt(digits.slice(at, at + 2), 16));
    }
    if (typeof document === "undefined" || !document.body) return null;
    const probe = document.createElement("i");
    probe.style.color = value;
    if (!probe.style.color) return null;
    document.body.append(probe);
    const parts = getComputedStyle(probe).color.match(/[\d.]+/g);
    probe.remove();
    return parts && parts.length >= 3 ? parts.slice(0, 3).map(Number) : null;
  }
  const hexOf = (rgb) => "#" + rgb.map((v) => Math.round(Math.max(0, Math.min(255, v))).toString(16).padStart(2, "0")).join("");
  const mix = (a, b, share) => a.map((v, i) => v * (1 - share) + b[i] * share);
  const luminance = (rgb) => {
    const [r, g, b] = rgb.map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; });
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const contrast = (a, b) => {
    const [high, low] = [luminance(a), luminance(b)].sort((x, y) => y - x);
    return (high + 0.05) / (low + 0.05);
  };
  const baseOf = (key, dark) => COLORS.find((row) => row[0] === key)?.[dark ? 4 : 3];

  /* The colours a theme does not name but the app works out from the ones it does. */
  function derived(theme) {
    const colors = theme.colors || {}, dark = theme.base === "dark", out = {};
    const accent = rgbOf(colors.accent);
    if (accent) {
      if (!colors["accent-hover"]) out["accent-hover"] = hexOf(mix(accent, dark ? [255, 255, 255] : [0, 0, 0], 0.18));
      const bg = rgbOf(colors.bg || baseOf("bg", dark));
      if (!colors["accent-soft"] && bg) out["accent-soft"] = hexOf(mix(bg, accent, 0.2));
      if (!colors["on-accent"]) {
        // The base's light label stays while it reads (3:1); on a light or bright accent it turns dark.
        const light = rgbOf(LIGHT_ON), darkLabel = rgbOf(DARK_ON);
        out["on-accent"] = contrast(accent, light) >= 3 || contrast(accent, light) >= contrast(accent, darkLabel) ? LIGHT_ON : DARK_ON;
      }
    }
    return out;
  }

  function custom(settings) {
    const theme = String(settings?.theme || "");
    if (!theme.startsWith("custom:")) return null;
    return (settings.custom_themes || []).find((row) => row.id === theme.slice(7)) || null;
  }

  const variables = () => [
    ...COLORS.map((row) => "--" + row[0]),
    ...FONTS.map((row) => "--font-" + row[0]),
    ...Object.entries(BLOCKS).flatMap(([block, rows]) => rows.map((row) => `--${block}-${row[0]}`)),
    "--chat-assistant-message-padding",
  ];

  /* The theme's variables on <html>; a built-in theme clears them. Returns the custom theme. */
  function apply(settings) {
    const root = document.documentElement;
    for (const name of variables()) root.style.removeProperty(name);
    root.classList.remove("theme-selection");
    const theme = custom(settings);
    if (!theme) return null;
    const set = (name, value) => root.style.setProperty(name, value);
    const colors = theme.colors || {};
    for (const [key, value] of Object.entries(derived(theme))) set("--" + key, value);
    for (const [key, value] of Object.entries(colors)) set("--" + key, value);
    if (colors.accent && !colors["accent-hover"] && !rgbOf(colors.accent))
      set("--accent-hover", `color-mix(in srgb, ${colors.accent} 82%, ${theme.base === "dark" ? "white" : "black"})`);
    if (colors.line) {
      // New lines: the prompt box's border follows them, not the built-in light theme's beige.
      set("--composer-border", "var(--line)");
      set("--composer-border-focus", "color-mix(in srgb, var(--composer-border) 55%, var(--muted))");
    }
    // A theme with its own danger colour marks failed tool calls with it too.
    if (colors.danger) set("--tool-call-error", "var(--danger)");
    if (colors["selection-bg"] || colors["selection-text"]) root.classList.add("theme-selection");
    for (const [key, value] of Object.entries(theme.fonts || {})) set("--font-" + key, value);
    for (const block of Object.keys(BLOCKS))
      for (const [key, value] of Object.entries(theme[block] || {})) set(`--${block}-${key}`, value);
    const answer = theme.chat?.["assistant-message-bg"];
    if (answer && answer.toLowerCase() !== "transparent") set("--chat-assistant-message-padding", "14px 18px");
    return theme;
  }

  /* A theme from text: the JSON itself, or an answer with the JSON in a ```json block. */
  function parse(text) {
    const source = String(text || "").trim();
    const fenced = source.match(/```(?:json)?\s*([\s\S]*?)```/);
    const body = fenced ? fenced[1] : source.slice(source.indexOf("{"), source.lastIndexOf("}") + 1);
    const theme = JSON.parse(body);
    if (!theme || typeof theme !== "object" || Array.isArray(theme)) throw new Error("A theme must be a JSON object");
    const slug = String(theme.name || "theme").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 24) || "theme";
    return { ...theme, format: theme.format || FORMAT, version: 1, id: `${slug}-${Math.random().toString(36).slice(2, 8)}` };
  }

  /* What a theme file holds for sharing: no id, which belongs to this app's list. */
  function exported(theme) {
    const { id, ...rest } = theme;
    return JSON.stringify(rest, null, 2);
  }

  /* A complete starting point: every key with the built-in values of light or dark. */
  function template(base) {
    const dark = base === "dark";
    const pick = (row) => (dark ? row[row.length - 1] : row[row.length - 2]);
    return JSON.stringify({
      format: FORMAT, version: 1, name: dark ? "My dark theme" : "My light theme", base: dark ? "dark" : "light",
      colors: Object.fromEntries(COLORS.filter((row) => row[3] !== "system").map((row) => [row[0], dark ? row[4] : row[3]])),
      fonts: Object.fromEntries(FONTS.map((row) => [row[0], row[3]])), font_size: 15,
      ...Object.fromEntries(Object.entries(BLOCKS).map(([block, rows]) => [block, Object.fromEntries(rows.map((row) => [row[0], pick(row)]))])),
    }, null, 2);
  }

  /* -- a preview: one made-up conversation in the theme being edited, with its keys ------- */
  function preview(ru) {
    const L = (r, e) => (ru ? r : e);
    const key = (name, place = "") => `<b class="tp-key${place ? " " + place : ""}">${name}</b>`;
    // Each part names all its keys: a click shows them in full.
    const part = (keys) => `data-action="theme-part" data-keys="${keys.join(" ")}"`;
    return `<div class="theme-preview" aria-hidden="true">
<aside class="tp-sidebar" ${part(["colors.sidebar"])}>${key("colors.sidebar")}<div class="tp-group" ${part(["sidebar.group-label"])}>${L("НЕДАВНИЕ СЕССИИ", "RECENT SESSIONS")}${key("sidebar.group-label")}</div><div class="tp-item tp-active" ${part(["sidebar.item-active-bg", "sidebar.item-active-text"])}>${L("Скидки в корзине", "Basket discounts")}${key("sidebar.item-active-bg")}${key("sidebar.item-active-text")}</div><div class="tp-item tp-hover" ${part(["sidebar.item-hover-bg"])}>${L("Чат под курсором", "Chat under the pointer")}${key("sidebar.item-hover-bg")}</div><div class="tp-item" ${part(["colors.ink", "colors.sidebar"])}>${L("Другой чат", "Another chat")}</div></aside>
<main class="tp-chat" ${part(["colors.bg", "chat.bg", "colors.ink"])}>${key("colors.bg · chat.bg")}<div class="tp-user" ${part(["chat.user-message-bg", "chat.user-message-text", "chat.user-message-border"])}>${L("Где считается скидка?", "Where is the discount worked out?")}${key("chat.user-message-bg")}${key("chat.user-message-text · -border")}</div><div class="tp-answer" ${part(["chat.assistant-message-bg", "chat.assistant-message-text"])}>${key("chat.assistant-message-bg · -text", "lead")}${L("Скидка считается в", "It is worked out in")} <code class="tp-inline" ${part(["code-block.inline-bg", "code-block.inline-text"])}>pricing.py${key("code-block.inline-bg · inline-text")}</code>, ${L("см.", "see")} <a class="tp-link" ${part(["chat.link"])}>${L("документацию", "the docs")}${key("chat.link", "below")}</a><div class="tp-quote" ${part(["chat.quote-border", "colors.muted"])}>${L("Скидка не больше 30%", "At most 30% off")}${key("chat.quote-border")}</div><pre class="tp-pre" ${part(["code-block.bg", "code-block.text", "code-block.border"])}>def price(total):\n    return total * 0.9${key("code-block.bg · text · border")}</pre><div class="tp-tool" ${part(["tool-call.bg", "tool-call.border", "tool-call.name", "tool-call.done"])}><div class="tp-head"><span class="tp-name">read_file</span><span class="tp-desc">pricing.py</span><span class="tp-done">${L("Готово", "Done")}</span></div><pre class="tp-output" ${part(["tool-call.output", "tool-call.border"])}>12  def price(total):\n13      return total * 0.9${key("tool-call.output", "below")}</pre>${key("tool-call.bg · border · name · done")}</div><div class="tp-tool" ${part(["tool-call.error", "tool-call.bg", "tool-call.name"])}><div class="tp-head"><span class="tp-name">run_command</span><span class="tp-desc">pytest</span><span class="tp-error">${L("Ошибка", "Error")}</span></div>${key("tool-call.error")}</div></div><div class="tp-composer" ${part(["composer.bg", "composer.border", "composer.border-focus", "composer.placeholder", "composer.text"])}>${L("Опиши задачу…", "Describe the task…")}<span class="tp-send" ${part(["colors.accent", "colors.accent-hover", "colors.on-accent"])}>↑</span>${key("composer.bg · border-focus · placeholder")}${key("colors.accent · on-accent")}</div></main>
<aside class="tp-panel" ${part(["colors.panel"])}>${key("colors.panel")}<div class="tp-tabs" ${part(["panel.header-bg", "panel.tab-active-text", "panel.tab-indicator", "panel.divider"])}><span class="tp-tab-active">${L("Изменения", "Changes")}</span><span>${L("Файлы", "Files")}</span>${key("panel.header-bg")}${key("panel.tab-active-text · tab-indicator")}</div><div class="tp-diff" ${part(["diff.added-bg", "diff.added-marker", "diff.removed-bg", "diff.removed-marker"])}><span class="tp-add">+    return total * 0.9</span><span class="tp-remove">-    return total</span>${key("diff.added-* · removed-*")}</div><div class="tp-card" ${part(["colors.card", "colors.line", "colors.ink"])}>${L("Карточка", "Card")}${key("colors.card")}</div></aside>
</div>`;
  }

  /* A PNG of a part of the page, as it looks now. The part is laid out again inside an SVG
     with the page's own rules for it (and the current theme's variables), not with frozen
     sizes, so text wraps as it does on screen. A canvas turns it into pixels; nothing leaves
     the page. */
  async function snapshot(node, scale = 2) {
    const rules = [];
    for (const sheet of document.styleSheets) {
      let list = [];
      try {
        list = sheet.cssRules;
      } catch (_error) {
        continue;
      }
      for (const rule of list) {
        const selector = rule.selectorText || "";
        if (rule.type === CSSRule.FONT_FACE_RULE || /^\*$|:root|theme-preview|\.tp-/.test(selector)) rules.push(rule.cssText);
      }
    }
    const root = document.documentElement;
    const attribute = (text) => String(text).replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;");
    const box = node.getBoundingClientRect();
    const width = Math.ceil(box.width), height = Math.ceil(box.height);
    const clone = node.cloneNode(true);
    clone.style.margin = "0";
    const markup = new XMLSerializer().serializeToString(clone);
    const style = new XMLSerializer().serializeToString(Object.assign(document.createElement("style"), { textContent: rules.join("\n") }));
    const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" data-theme="${attribute(root.dataset.theme || "light")}" lang="${attribute(root.lang)}" xml:lang="${attribute(root.lang)}" class="${attribute(root.className)}" style="${attribute(root.getAttribute("style") || "")}"><foreignObject x="0" y="0" width="100%" height="100%"><div xmlns="http://www.w3.org/1999/xhtml" style="width:${width}px">${style}${markup}</div></foreignObject></svg>`;
    const image = new Image();
    image.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(svg);
    await image.decode();
    const canvas = document.createElement("canvas");
    canvas.width = width * scale;
    canvas.height = height * scale;
    const context = canvas.getContext("2d");
    context.scale(scale, scale);
    context.drawImage(image, 0, 0);
    return canvas.toDataURL("image/png");
  }

  /* -- the documentation: written so another AI can return a theme without asking anything -- */
  function docs(language) {
    const ru = language === "ru";
    const L = (r, e) => (ru ? r : e);
    const code = (text) => "`" + text + "`";
    const value = (text) => (text === "system" ? L("системный", "system") : code(text));
    const colorRows = COLORS.map(([key, textRu, textEn, light, dark]) => `| ${code(key)} | ${L(textRu, textEn)} | ${value(light)} | ${value(dark)} |`).join("\n");
    const fontRows = FONTS.map(([key, textRu, textEn, font]) => `| ${code(key)} | ${L(textRu, textEn)} | ${code(font)} |`).join("\n");
    const blockRows = Object.entries(BLOCKS).map(([block, rows]) =>
      `### ${code(block)}\n| ${L("ключ", "key")} | ${L("что красит", "what it paints")} | ${L("если не задан", "when left out")} | ${L("светлая", "light")} | ${L("тёмная", "dark")} |\n|---|---|---|---|---|\n` +
      rows.map(([key, textRu, textEn, from, light, dark]) => `| ${code(block + "." + key)} | ${L(textRu, textEn)} | ${from === "—" ? L("свой цвет", "its own colour") : code(from)} | ${code(light)} | ${code(dark)} |`).join("\n")).join("\n\n");
    const pairs = ru ? [
      ["окно, лента чата", "`chat.bg` → `bg`", "`ink`", "—"],
      ["список чатов", "`sidebar`; текущий `sidebar.item-active-bg` → `hover`", "`ink`; текущий `sidebar.item-active-text`; заголовки групп `sidebar.group-label` → `muted`", "—"],
      ["сообщение пользователя", "`chat.user-message-bg` → `sidebar`", "`chat.user-message-text` → `ink`", "`chat.user-message-border` → `line`"],
      ["ответ агента", "`chat.assistant-message-bg` → нет", "`chat.assistant-message-text` → `ink`; ссылки `chat.link` → `accent`", "цитата: `chat.quote-border` → `line`"],
      ["код внутри фразы", "`code-block.inline-bg` → `code`", "`code-block.inline-text` → `ink`", "—"],
      ["блок кода", "`code-block.bg` → `code`", "`code-block.text` → `ink`", "`code-block.border` → `line`"],
      ["основная кнопка, кнопка отправки", "`accent` (под курсором `accent-hover`)", "`on-accent`", "`accent`"],
      ["активная вкладка, включённый переключатель", "—", "`accent`", "—"],
      ["выбранный пункт, значок", "`accent-soft`", "`ink` или `accent`", "—"],
      ["поле ввода", "`composer.bg` → `card`", "`composer.text` → `ink`; подсказка `composer.placeholder` → `subtle`", "`composer.border` → `line`; в фокусе `composer.border-focus`"],
      ["карточки, меню, окна", "`card`", "`ink`, вторичный `muted`", "`line`"],
      ["правая панель", "`panel`; вкладки `panel.header-bg` → `panel`", "`ink`, `muted`; активная вкладка `panel.tab-active-text` → `ink`", "`panel.divider` → `line`; под активной вкладкой `panel.tab-indicator` → `accent`"],
      ["вызов инструмента", "`tool-call.bg` → `panel`", "имя `tool-call.name` → `ink`; вывод `tool-call.output` → `ink`", "`tool-call.border` → `line`"],
      ["состояние вызова", "—", "`tool-call.running` → `accent`, `tool-call.done` → `green`, `tool-call.error`", "—"],
      ["изменения в файлах", "`diff.added-bg`, `diff.removed-bg`", "`diff.added-marker` → `green`, `diff.removed-marker`", "—"],
      ["выделенный текст", "`selection-bg` → системный", "`selection-text` → системный", "—"],
      ["фокус с клавиатуры", "—", "—", "контур `focus-ring` → `accent`"],
    ] : [
      ["window, chat feed", "`chat.bg` → `bg`", "`ink`", "—"],
      ["chat list", "`sidebar`; current `sidebar.item-active-bg` → `hover`", "`ink`; current `sidebar.item-active-text`; group headings `sidebar.group-label` → `muted`", "—"],
      ["the user's message", "`chat.user-message-bg` → `sidebar`", "`chat.user-message-text` → `ink`", "`chat.user-message-border` → `line`"],
      ["the agent's answer", "`chat.assistant-message-bg` → none", "`chat.assistant-message-text` → `ink`; links `chat.link` → `accent`", "quote: `chat.quote-border` → `line`"],
      ["code inside a sentence", "`code-block.inline-bg` → `code`", "`code-block.inline-text` → `ink`", "—"],
      ["code block", "`code-block.bg` → `code`", "`code-block.text` → `ink`", "`code-block.border` → `line`"],
      ["primary button, send button", "`accent` (under the pointer `accent-hover`)", "`on-accent`", "`accent`"],
      ["the active tab, a switch that is on", "—", "`accent`", "—"],
      ["a selected item, a badge", "`accent-soft`", "`ink` or `accent`", "—"],
      ["prompt box", "`composer.bg` → `card`", "`composer.text` → `ink`; placeholder `composer.placeholder` → `subtle`", "`composer.border` → `line`; while typing `composer.border-focus`"],
      ["cards, menus, dialogs", "`card`", "`ink`, secondary `muted`", "`line`"],
      ["right panel", "`panel`; tabs `panel.header-bg` → `panel`", "`ink`, `muted`; the active tab `panel.tab-active-text` → `ink`", "`panel.divider` → `line`; under the active tab `panel.tab-indicator` → `accent`"],
      ["tool call", "`tool-call.bg` → `panel`", "name `tool-call.name` → `ink`; output `tool-call.output` → `ink`", "`tool-call.border` → `line`"],
      ["state of a call", "—", "`tool-call.running` → `accent`, `tool-call.done` → `green`, `tool-call.error`", "—"],
      ["changes in files", "`diff.added-bg`, `diff.removed-bg`", "`diff.added-marker` → `green`, `diff.removed-marker`", "—"],
      ["selected text", "`selection-bg` → system", "`selection-text` → system", "—"],
      ["keyboard focus", "—", "—", "outline `focus-ring` → `accent`"],
    ];
    const pairRows = pairs.map((row) => `| ${row.join(" | ")} |`).join("\n");
    const json = (data) => "```json\n" + JSON.stringify(data, null, 2) + "\n```";
    const accentOnly = { format: FORMAT, version: 1, name: "Cyan", base: "dark", colors: { accent: "#00b8d9" } };
    const result = derived(accentOnly);
    const map = ru ? `\`\`\`text
┌ sidebar ──────────────┬ bg / chat.bg ────────────────────────────────┬ panel ─────────────────────┐
│ group-label           │              ┌ chat.user-message-bg ───────┐ │ header-bg  [tab-active-text]│
│ ▌item-active-bg/-text │              └ user-message-text / -border ┘ │            ▔▔ tab-indicator │
│  item-hover-bg        │ ответ агента: assistant-message-bg / -text   │ diff.added-bg / -marker     │
│                       │   \`code-block.inline-*\`   chat.link          │ diff.removed-bg / -marker   │
│                       │   ▌chat.quote-border                          │ card (карточки, меню)       │
│                       │   ┌ code-block.bg / text / border ┐           │                             │
│                       │   ┌ tool-call.bg │ name │ … running/done/error┐                            │
│                       │ ┌ composer.bg ── border / border-focus ──────┐│                             │
│                       │ │ placeholder                  [accent ↑]    ││  ↑ = on-accent на accent    │
└───────────────────────┴───────────────────────────────────────────────┴─────────────────────────────┘
\`\`\`` : `\`\`\`text
┌ sidebar ──────────────┬ bg / chat.bg ────────────────────────────────┬ panel ─────────────────────┐
│ group-label           │              ┌ chat.user-message-bg ───────┐ │ header-bg  [tab-active-text]│
│ ▌item-active-bg/-text │              └ user-message-text / -border ┘ │            ▔▔ tab-indicator │
│  item-hover-bg        │ the agent's answer: assistant-message-*      │ diff.added-bg / -marker     │
│                       │   \`code-block.inline-*\`   chat.link          │ diff.removed-bg / -marker   │
│                       │   ▌chat.quote-border                          │ card (cards, menus)         │
│                       │   ┌ code-block.bg / text / border ┐           │                             │
│                       │   ┌ tool-call.bg │ name │ … running/done/error┐                            │
│                       │ ┌ composer.bg ── border / border-focus ──────┐│                             │
│                       │ │ placeholder                  [accent ↑]    ││  ↑ = on-accent on accent    │
└───────────────────────┴───────────────────────────────────────────────┴─────────────────────────────┘
\`\`\``;
    const versionRows = ["colors", "fonts", "font_size", ...Object.keys(BLOCKS)].map((part) => `| ${code(part)} | ${SINCE} |`).join("\n");
    if (ru) return `# Workroom Agent: формат темы интерфейса (${FORMAT}, версия 1)

Тема — это JSON, который меняет цвета и шрифты интерфейса Workroom Agent. Она накладывается поверх встроенной светлой или тёмной темы: всё, чего нет в файле, остаётся как в базовой теме (кроме нескольких цветов, которые приложение вычисляет само — см. «Как вычисляются пропущенные цвета»).

## Что вернуть
Только JSON темы, без пояснений вокруг. Пример:

${json(EXAMPLE)}

## Поля
- \`format\` — всегда \`"${FORMAT}"\`.
- \`version\` — \`1\`.
- \`name\` — название темы, до 60 символов. \`description\` — необязательное описание.
- \`base\` — \`"light"\` или \`"dark"\`: встроенная тема в основе. От неё же зависят системные элементы (полосы прокрутки, поля ввода), поэтому для тёмных цветов берите \`"dark"\`, для светлых — \`"light"\`.
- \`colors\` — общие цвета (таблица ниже). Значения — CSS-цвета: \`#rgb\`, \`#rrggbb\`, \`#rrggbbaa\`, \`rgb()\`, \`rgba()\`, \`hsl()\`, \`hsla()\` или имя цвета. Любой ключ можно пропустить.
- \`fonts\` — объект с ключами \`ui\`, \`serif\`, \`code\`: семейства шрифтов через запятую, как в CSS \`font-family\`. Только шрифты, установленные в системе; последним ставьте общий вид (\`sans-serif\`, \`serif\`, \`monospace\`).
- \`font_size\` — необязательно: базовый размер текста от 12 до 20 (обычно 15).
- \`chat\`, \`composer\`, \`tool-call\`, \`sidebar\`, \`code-block\`, \`diff\`, \`panel\` — необязательные блоки для отдельных частей экрана. Ключ, которого нет, берёт значение из цвета в колонке «если не задан».

## Карта экрана
Где на экране какой ключ (слева список чатов, посередине разговор, справа панель):

${map}

В приложении то же самое видно вживую: Настройки → Внешний вид → «Свои темы» → предпросмотр с подписями ключей.

## Что на чём лежит
Пары «фон → текст» показывают, какие цвета должны читаться друг на друге. Стрелка → значит «если не задан, берётся из».

| элемент | фон | текст и значки | рамка |
|---|---|---|---|
${pairRows}

## Как вычисляются пропущенные цвета
- Обычно пропущенный ключ берёт значение из базовой темы или из цвета, указанного стрелкой.
- Если задан \`colors.accent\`, но не заданы \`accent-hover\`, \`accent-soft\` или \`on-accent\`, приложение вычисляет их из \`accent\`: \`accent-hover\` — \`accent\` с 18% белого (база \`dark\`) или чёрного (база \`light\`); \`accent-soft\` — 20% \`accent\` на фоне \`bg\`; \`on-accent\` остаётся светлым \`${LIGHT_ON}\`, пока его контраст с \`accent\` не ниже 3:1, иначе становится тёмным \`${DARK_ON}\`.
- Если задан \`colors.line\`, рамка поля ввода (\`composer.border\`) идёт за ним, а рамка в фокусе — на полтона темнее.
- \`tool-call.error\` во встроенных темах — свой цвет \`#bf6453\`, он не связан с \`danger\`. В своей теме с \`colors.danger\` (и без \`tool-call.error\`) ошибка вызова берёт \`danger\`.

Пример: только \`accent\` на тёмной основе

${json(accentOnly)}

Результат: \`accent-hover\` = \`${result["accent-hover"]}\`, \`accent-soft\` = \`${result["accent-soft"]}\`, \`on-accent\` = \`${result["on-accent"]}\` (на ярком циане светлая надпись не читалась бы, поэтому стрелка отправки и надпись на кнопке станут тёмными).

Пример: своя \`danger\`

${json({ format: FORMAT, version: 1, name: "Red alert", base: "light", colors: { danger: "#d21f3c" } })}

Ошибка вызова инструмента станет \`#d21f3c\`, как и остальные ошибки. Чтобы оставить ей другой цвет, задайте \`tool-call.error\`.

## Общие цвета (\`colors\`)
| ключ | что красит | светлая | тёмная |
|---|---|---|---|
${colorRows}

\`selection-bg\` и \`selection-text\` по умолчанию системные: выделение выглядит как в остальных программах. Задайте оба, чтобы текст в выделении читался и на фоне чата, и в блоке кода.

## Блоки
${blockRows}

### Фон ответа агента: не задан или \`transparent\`
У \`chat.assistant-message-bg\` пропущенное значение и явное \`"transparent"\` дают одно и то же: ответ без фона и без полей. Любой другой цвет (даже почти прозрачный, например \`rgba(0,0,0,0.01)\`) включает подложку: отступы 14×18 пикселей и скругление 14 — разговор становится чуть шире по вертикали.

### Наследование: меняется одна деталь
Чтобы подсветить только рамку поля ввода, пока в нём печатают, достаточно одного ключа. Всё остальное, включая обычную рамку поля, остаётся из базовой темы:

${json({ format: FORMAT, version: 1, name: "Focus", base: "dark", composer: { "border-focus": "#00e5ff" } })}

## Шрифты (\`fonts\`)
| ключ | где | по умолчанию |
|---|---|---|
${fontRows}

## Как сделать хорошо
- Текст должен читаться: \`ink\` на \`bg\`, \`card\`, \`panel\`, \`sidebar\` и \`code\` — контраст не ниже 4.5:1; \`muted\` — не ниже 3:1; \`on-accent\` на \`accent\` — не ниже 4.5:1.
- \`bg\`, \`sidebar\`, \`panel\` и \`card\` — близкие оттенки одного тона; \`line\` и \`hover\` чуть отличаются от фона.
- Яркие цвета лучше тратить на мелкие детали (рамка в фокусе, состояние вызова, линия активной вкладки), а большие поверхности оставлять спокойными.
- \`green\`, \`danger\`, \`warn\`, \`tool-call.error\` и \`diff\` оставьте узнаваемыми: зелёный — добавлено и готово, красный — удалено и ошибка.

## Версии и лишние ключи
| часть формата | с версии Workroom Agent |
|---|---|
${versionRows}

Ключ, которого версия приложения не знает (новый или с опечаткой), не ломает тему: он пропускается, а приложение пишет полный путь и ближайший известный ключ, например: «composer.focus-border: неизвестный ключ, пропущен (возможно, composer.border-focus?)». Неверное значение известного ключа (не цвет, ссылка на шрифт) — ошибка: такую тему приложение не примет и назовёт ключ.

## Нельзя
CSS-код, \`url()\` и шрифты из интернета.
`;
    return `# Workroom Agent: interface theme format (${FORMAT}, version 1)

A theme is JSON that changes the colours and fonts of the Workroom Agent interface. It is laid over the built-in light or dark theme: anything the file leaves out stays as in that base theme (except a few colours the app works out itself, see "How left-out colours are worked out").

## What to return
Only the theme JSON, with nothing around it. Example:

${json(EXAMPLE)}

## Fields
- \`format\`: always \`"${FORMAT}"\`.
- \`version\`: \`1\`.
- \`name\`: the theme's name, up to 60 characters. \`description\` is optional.
- \`base\`: \`"light"\` or \`"dark"\`, the built-in theme underneath. System parts (scrollbars, form fields) follow it too, so use \`"dark"\` for dark colours and \`"light"\` for light ones.
- \`colors\`: the general colours (table below). Values are CSS colours: \`#rgb\`, \`#rrggbb\`, \`#rrggbbaa\`, \`rgb()\`, \`rgba()\`, \`hsl()\`, \`hsla()\` or a colour name. Any key may be left out.
- \`fonts\`: an object with the keys \`ui\`, \`serif\`, \`code\`: comma-separated font families as in CSS \`font-family\`. Only fonts installed on the computer; end with a generic family (\`sans-serif\`, \`serif\`, \`monospace\`).
- \`font_size\`: optional, the base text size from 12 to 20 (normally 15).
- \`chat\`, \`composer\`, \`tool-call\`, \`sidebar\`, \`code-block\`, \`diff\`, \`panel\`: optional blocks for single parts of the screen. A key left out takes the colour under "when left out".

## Screen map
Where each key is on the screen (the chat list on the left, the conversation in the middle, the panel on the right):

${map}

The app shows the same live: Settings → Appearance → "Your themes" → the preview with key labels.

## What sits on what
The background → text pairs show which colours must stay readable on each other. An arrow → means "when left out, taken from".

| element | background | text and icons | border |
|---|---|---|---|
${pairRows}

## How left-out colours are worked out
- Normally a key left out takes the base theme's value, or the colour its arrow points to.
- With \`colors.accent\` set but \`accent-hover\`, \`accent-soft\` or \`on-accent\` left out, the app works them out from \`accent\`: \`accent-hover\` is \`accent\` with 18% white (base \`dark\`) or black (base \`light\`); \`accent-soft\` is 20% \`accent\` over \`bg\`; \`on-accent\` stays the light \`${LIGHT_ON}\` while it contrasts with \`accent\` at 3:1 or more, and turns the dark \`${DARK_ON}\` otherwise.
- With \`colors.line\` set, the prompt box's border (\`composer.border\`) follows it, and its focused border is a shade darker.
- \`tool-call.error\` in the built-in themes is its own \`#bf6453\`, not linked to \`danger\`. In a theme of your own with \`colors.danger\` (and no \`tool-call.error\`), a failed call takes \`danger\`.

Example: only \`accent\`, on a dark base

${json(accentOnly)}

Result: \`accent-hover\` = \`${result["accent-hover"]}\`, \`accent-soft\` = \`${result["accent-soft"]}\`, \`on-accent\` = \`${result["on-accent"]}\` (a light label would not read on bright cyan, so the send arrow and the button label turn dark).

Example: your own \`danger\`

${json({ format: FORMAT, version: 1, name: "Red alert", base: "light", colors: { danger: "#d21f3c" } })}

A failed tool call turns \`#d21f3c\`, like the other errors. To keep it another colour, set \`tool-call.error\`.

## General colours (\`colors\`)
| key | what it paints | light | dark |
|---|---|---|---|
${colorRows}

\`selection-bg\` and \`selection-text\` are the system's by default: selection looks as in other programs. Set both so selected text reads on the chat background and inside code blocks.

## Blocks
${blockRows}

### The agent's answer: left out or \`transparent\`
For \`chat.assistant-message-bg\` leaving it out and writing \`"transparent"\` do the same: an answer without a background or padding. Any other colour (even almost clear, such as \`rgba(0,0,0,0.01)\`) turns the backing on: 14×18 px padding and a 14 px radius, so the conversation grows a little taller.

### Inheritance: changing one detail
To light up only the prompt box's border while typing, one key is enough. Everything else, the box's normal border included, stays as in the base theme:

${json({ format: FORMAT, version: 1, name: "Focus", base: "dark", composer: { "border-focus": "#00e5ff" } })}

## Fonts (\`fonts\`)
| key | where | default |
|---|---|---|
${fontRows}

## Doing it well
- Text must stay readable: \`ink\` on \`bg\`, \`card\`, \`panel\`, \`sidebar\` and \`code\` at a contrast of at least 4.5:1; \`muted\` at least 3:1; \`on-accent\` on \`accent\` at least 4.5:1.
- \`bg\`, \`sidebar\`, \`panel\` and \`card\` are close shades of one tone; \`line\` and \`hover\` differ a little from the background.
- Spend bright colours on small details (the focused border, the state of a call, the active tab's line) and keep large surfaces calm.
- Keep \`green\`, \`danger\`, \`warn\`, \`tool-call.error\` and \`diff\` recognisable: green for added and done, red for removed and errors.

## Versions and unknown keys
| part of the format | since Workroom Agent |
|---|---|
${versionRows}

A key this version of the app does not know (a newer one, or a typo) does not break the theme: it is left out, and the app names its full path and the closest known key, for example "composer.focus-border: unknown key, left out (did you mean composer.border-focus?)". A bad value for a known key (not a colour, a font from a URL) is an error: the app refuses that theme and names the key.

## Not allowed
CSS code, \`url()\` and fonts from the internet.
`;
  }

  return { FORMAT, SINCE, COLORS, FONTS, BLOCKS, custom, apply, derived, parse, exported, template, preview, snapshot, docs };
})();
