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
  // key, what it paints, light default, dark default. Keep in step with styles.css.
  // "system" means the operating system's own colour.
  const COLORS = [
    ["bg", "window and chat background", "#f7f9fb", "#0f1521"],
    ["sidebar", "left sidebar with the chat list", "#eef2f6", "#0b1019"],
    ["panel", "right panel (changes, files, browser)", "#fbfcfd", "#131b29"],
    ["card", "cards, the prompt box, menus and dialogs", "#ffffff", "#172131"],
    ["ink", "main text", "#1e293b", "#e2e8f0"],
    ["muted", "secondary text and captions", "#536174", "#94a3b8"],
    ["subtle", "faintest captions, field placeholders", "#596b86", "#8391a6"],
    ["line", "borders and dividers", "#e2e8f0", "#263247"],
    ["field-line", "the edge of an input field, seen at 3:1", "#7a8ca5", "#64748b"],
    ["hover", "background under the pointer", "#e7ecf2", "#1d2838"],
    ["accent", "main colour: fill of primary buttons, links, the active tab, switches", "#0a776c", "#34d399"],
    ["accent-hover", "accent under the pointer", "#096a61", "#6ee7b7"],
    ["accent-soft", "pale background of marked items (selection, badges)", "#dcf3ee", "#133b35"],
    ["on-accent", "text and icons on an accent fill (primary button label, the send arrow)", "#ffffff", "#052e25"],
    ["green", "success, done, added lines", "#33764d", "#7cc99a"],
    ["code", "background of code", "#f1f5f9", "#0b1019"],
    ["danger", "errors, removed files, dangerous buttons", "#af4942", "#cb7a74"],
    ["warn", "warnings, a nearly full context", "#b24832", "#d37663"],
    ["focus-ring", "outline of buttons and links when using the keyboard (default = accent)", "#0a776c", "#34d399"],
    ["selection-bg", "background of text selected with the mouse", "system", "system"],
    ["selection-text", "selected text", "system", "system"],
  ];
  const FONTS = [
    ["ui", "the whole interface", 'SimUI, "Segoe UI", sans-serif'],
    ["serif", "large headings", "SimSerif, Georgia, serif"],
    ["code", "code and tool names", '"Cascadia Code", Consolas, monospace'],
  ];
  // block → [key, what it paints, what it falls back to, light, dark]. Keep in step with styles.css.
  const BLOCKS = {
    chat: [
      ["bg", "chat feed background", "bg", "#f7f9fb", "#0f1521"],
      ["user-message-bg", "background of the user's message", "sidebar", "#eef2f6", "#0b1019"],
      ["user-message-text", "text of the user's message", "ink", "#1e293b", "#e2e8f0"],
      ["user-message-border", "border of the user's message", "line", "#e2e8f0", "#263247"],
      ["assistant-message-bg", "background of the agent's answer", "transparent", "transparent", "transparent"],
      ["assistant-message-text", "text of the agent's answer", "ink", "#1e293b", "#e2e8f0"],
      ["link", "links in answers", "accent", "#0a776c", "#34d399"],
      ["quote-border", "the bar left of a quote", "line", "#e2e8f0", "#263247"],
    ],
    composer: [
      ["bg", "prompt box background", "card", "#ffffff", "#172131"],
      ["text", "text and caret in the prompt box", "ink", "#1e293b", "#e2e8f0"],
      ["border", "prompt box border", "field-line", "#7a8ca5", "#64748b"],
      ["border-focus", "prompt box border while typing", "border", "#536174", "#94a3b8"],
      ["placeholder", "placeholder in the empty box", "subtle", "#596b86", "#8391a6"],
    ],
    "tool-call": [
      ["bg", "background of a tool call and of a group of calls", "panel", "#fbfcfd", "#131b29"],
      ["border", "card border and the line above the output", "line", "#e2e8f0", "#263247"],
      ["name", "tool name", "ink", "#1e293b", "#e2e8f0"],
      ["output", "text of the tool's output", "ink", "#1e293b", "#e2e8f0"],
      ["running", "the running state", "accent", "#0a776c", "#34d399"],
      ["done", "the done state", "green", "#33764d", "#7cc99a"],
      ["error", "the error state", "—", "#a74f3e", "#c87b6c"],
    ],
    sidebar: [
      ["item-hover-bg", "a chat under the pointer", "hover", "#e7ecf2", "#1d2838"],
      ["item-active-bg", "the current chat", "hover", "#e7ecf2", "#1d2838"],
      ["item-active-text", "the current chat's title", "ink", "#1e293b", "#e2e8f0"],
      ["group-label", "group headings (“Recent sessions”)", "muted", "#536174", "#94a3b8"],
    ],
    "code-block": [
      ["bg", "code block background", "code", "#f1f5f9", "#0b1019"],
      ["text", "text in a code block", "ink", "#1e293b", "#e2e8f0"],
      ["border", "code block border", "line", "#e2e8f0", "#263247"],
      ["inline-bg", "background of code inside a sentence", "code", "#f1f5f9", "#0b1019"],
      ["inline-text", "text of code inside a sentence", "ink", "#1e293b", "#e2e8f0"],
    ],
    diff: [
      ["added-bg", "background of an added line", "—", "#55875516", "#55875516"],
      ["removed-bg", "background of a removed line", "—", "#bd625b13", "#bd625b13"],
      ["added-marker", "text of an added line and the + counts", "green", "#33764d", "#7cc99a"],
      ["removed-marker", "text of a removed line and the − counts", "—", "#a45143", "#c57d71"],
    ],
    panel: [
      ["header-bg", "background of the right panel's tab bar", "panel", "#fbfcfd", "#131b29"],
      ["tab-active-text", "the active tab's label", "ink", "#1e293b", "#e2e8f0"],
      ["tab-indicator", "the line under the active tab", "accent", "#0a776c", "#34d399"],
      ["divider", "the panel's edge and the line under its tabs", "line", "#e2e8f0", "#263247"],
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
  const LIGHT_ON = "#ffffff", DARK_ON = "#16130f";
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
  const baseOf = (key, dark) => COLORS.find((row) => row[0] === key)?.[dark ? 3 : 2];

  /* The colours a theme does not name but the app works out from the ones it does. */
  function derived(theme) {
    const colors = theme.colors || {}, dark = theme.base === "dark", out = {};
    const [line, card, ground, ink] = ["line", "card", "bg", "ink"].map((key) => rgbOf(colors[key] || baseOf(key, dark)));
    const own = ["line", "card", "bg", "ink"].some((key) => colors[key]);
    if (own && !colors["field-line"] && line && card && ground && ink) {
      // A field is known by its edge: the theme's line, taken toward its ink until it is seen.
      let edge = line;
      for (let share = 0.05; share < 1 && Math.min(contrast(edge, card), contrast(edge, ground)) < 3.05; share += 0.05) edge = mix(line, ink, share);
      out["field-line"] = hexOf(edge);
    }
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

  /* The theme's variables on <html>; a built-in theme clears them. Returns the custom theme. fontsOnly: high contrast is on,
     whose colours are its own (access.css). */
  function apply(settings, fontsOnly = false) {
    const root = document.documentElement;
    for (const name of variables()) root.style.removeProperty(name);
    root.classList.remove("theme-selection");
    const theme = custom(settings);
    if (!theme) return null;
    const set = (name, value) => root.style.setProperty(name, value);
    for (const [key, value] of Object.entries(theme.fonts || {})) set("--font-" + key, `"${window.Letters.FAMILY}", ${value}`);
    if (fontsOnly) return theme;
    const colors = theme.colors || {};
    for (const [key, value] of Object.entries(derived(theme))) set("--" + key, value);
    for (const [key, value] of Object.entries(colors)) set("--" + key, value);
    if (colors.accent && !colors["accent-hover"] && !rgbOf(colors.accent))
      set("--accent-hover", `color-mix(in srgb, ${colors.accent} 82%, ${theme.base === "dark" ? "white" : "black"})`);
    // A theme with its own danger colour marks failed tool calls with it too.
    if (colors.danger) set("--tool-call-error", "var(--danger)");
    if (colors["selection-bg"] || colors["selection-text"]) root.classList.add("theme-selection");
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
      colors: Object.fromEntries(COLORS.filter((row) => row[2] !== "system").map((row) => [row[0], dark ? row[3] : row[2]])),
      fonts: Object.fromEntries(FONTS.map((row) => [row[0], row[2]])), font_size: 15,
      ...Object.fromEntries(Object.entries(BLOCKS).map(([block, rows]) => [block, Object.fromEntries(rows.map((row) => [row[0], pick(row)]))])),
    }, null, 2);
  }

  /* -- a preview: one made-up conversation in the theme being edited, with its keys ------- */
  /* text: the interface's translation function, so the sample reads in the reader's language. */
  function preview(text) {
    const key = (name, place = "") => `<b class="tp-key${place ? " " + place : ""}">${name}</b>`;
    // Each part names all its keys: a click shows them in full.
    const part = (keys) => `data-action="theme-part" data-keys="${keys.join(" ")}"`;
    return `<div class="theme-preview" aria-hidden="true">
<aside class="tp-sidebar" ${part(["colors.sidebar"])}>${key("colors.sidebar")}<div class="tp-group" ${part(["sidebar.group-label"])}>${text("themePreviewRecent")}${key("sidebar.group-label")}</div><div class="tp-item tp-active" ${part(["sidebar.item-active-bg", "sidebar.item-active-text"])}>${text("themePreviewChatActive")}${key("sidebar.item-active-bg")}${key("sidebar.item-active-text")}</div><div class="tp-item tp-hover" ${part(["sidebar.item-hover-bg"])}>${text("themePreviewChatHover")}${key("sidebar.item-hover-bg")}</div><div class="tp-item" ${part(["colors.ink", "colors.sidebar"])}>${text("themePreviewChatOther")}</div></aside>
<main class="tp-chat" ${part(["colors.bg", "chat.bg", "colors.ink"])}>${key("colors.bg · chat.bg")}<div class="tp-user" ${part(["chat.user-message-bg", "chat.user-message-text", "chat.user-message-border"])}>${text("themePreviewQuestion")}${key("chat.user-message-bg")}${key("chat.user-message-text · -border")}</div><div class="tp-answer" ${part(["chat.assistant-message-bg", "chat.assistant-message-text"])}>${key("chat.assistant-message-bg · -text", "lead")}${text("themePreviewAnswer")} <code class="tp-inline" ${part(["code-block.inline-bg", "code-block.inline-text"])}>pricing.py${key("code-block.inline-bg · inline-text")}</code>, ${text("themePreviewSee")} <a class="tp-link" ${part(["chat.link"])}>${text("themePreviewDocs")}${key("chat.link", "below")}</a><div class="tp-quote" ${part(["chat.quote-border", "colors.muted"])}>${text("themePreviewQuote")}${key("chat.quote-border")}</div><pre class="tp-pre" ${part(["code-block.bg", "code-block.text", "code-block.border"])}>def price(total):\n    return total * 0.9${key("code-block.bg · text · border")}</pre><div class="tp-tool" ${part(["tool-call.bg", "tool-call.border", "tool-call.name", "tool-call.done"])}><div class="tp-head"><span class="tp-name">read_file</span><span class="tp-desc">pricing.py</span><span class="tp-done">${text("themePreviewDone")}</span></div><pre class="tp-output" ${part(["tool-call.output", "tool-call.border"])}>12  def price(total):\n13      return total * 0.9${key("tool-call.output", "below")}</pre>${key("tool-call.bg · border · name · done")}</div><div class="tp-tool" ${part(["tool-call.error", "tool-call.bg", "tool-call.name"])}><div class="tp-head"><span class="tp-name">run_command</span><span class="tp-desc">pytest</span><span class="tp-error">${text("themePreviewError")}</span></div>${key("tool-call.error")}</div></div><div class="tp-composer" ${part(["composer.bg", "composer.border", "composer.border-focus", "composer.placeholder", "composer.text"])}>${text("themePreviewComposer")}<span class="tp-send" ${part(["colors.accent", "colors.accent-hover", "colors.on-accent"])}>↑</span>${key("composer.bg · border-focus · placeholder")}${key("colors.accent · on-accent")}</div></main>
<aside class="tp-panel" ${part(["colors.panel"])}>${key("colors.panel")}<div class="tp-tabs" ${part(["panel.header-bg", "panel.tab-active-text", "panel.tab-indicator", "panel.divider"])}><span class="tp-tab-active">${text("changes")}</span><span>${text("files")}</span>${key("panel.header-bg")}${key("panel.tab-active-text · tab-indicator")}</div><div class="tp-diff" ${part(["diff.added-bg", "diff.added-marker", "diff.removed-bg", "diff.removed-marker"])}><span class="tp-add">+    return total * 0.9</span><span class="tp-remove">-    return total</span>${key("diff.added-* · removed-*")}</div><div class="tp-card" ${part(["colors.card", "colors.line", "colors.ink"])}>${text("themePreviewCard")}${key("colors.card")}</div></aside>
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
    // The preview's own size (not the screen's, which the interface's scale enlarges).
    const width = Math.ceil(node.offsetWidth), height = Math.ceil(node.offsetHeight);
    const clone = node.cloneNode(true);
    clone.style.margin = "0";
    clone.dir = root.dir;  // on its own here, without the page around it
    const markup = new XMLSerializer().serializeToString(clone);
    const style = new XMLSerializer().serializeToString(Object.assign(document.createElement("style"), { textContent: rules.join("\n") }));
    const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" data-theme="${attribute(root.dataset.theme || "light")}" lang="${attribute(root.lang)}" xml:lang="${attribute(root.lang)}" class="${attribute(root.className)}" style="${attribute((root.getAttribute("style") || "").replace(/(^|;)\s*zoom\s*:[^;]*/g, "$1"))}"><foreignObject x="0" y="0" width="100%" height="100%"><div xmlns="http://www.w3.org/1999/xhtml" style="width:${width}px">${style}${markup}</div></foreignObject></svg>`;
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

  /* -- the documentation, in English: written so another AI can return a theme without asking anything -- */
  function docs() {
    const code = (text) => "`" + text + "`";
    const value = (text) => (text === "system" ? "system" : code(text));
    const colorRows = COLORS.map(([key, text, light, dark]) => `| ${code(key)} | ${text} | ${value(light)} | ${value(dark)} |`).join("\n");
    const fontRows = FONTS.map(([key, text, font]) => `| ${code(key)} | ${text} | ${code(font)} |`).join("\n");
    const blockRows = Object.entries(BLOCKS).map(([block, rows]) =>
      `### ${code(block)}\n| key | what it paints | when left out | light | dark |\n|---|---|---|---|---|\n` +
      rows.map(([key, text, from, light, dark]) => `| ${code(block + "." + key)} | ${text} | ${from === "—" ? "its own colour" : code(from)} | ${code(light)} | ${code(dark)} |`).join("\n")).join("\n\n");
    const pairs = [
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
    const map = `\`\`\`text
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
- \`font_size\`: optional, the text size the theme suggests, from 10 to 24 (normally 15): choosing the theme puts it in Settings → Accessibility → Text size, where the user can change it.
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
- With \`field-line\` left out, the edge of the input fields and of the prompt box is \`line\` taken toward \`ink\` until it is seen on \`card\` and \`bg\` (3:1).
- \`tool-call.error\` in the built-in themes is its own \`#a74f3e\` (dark: \`#c87b6c\`), not linked to \`danger\`. In a theme of your own with \`colors.danger\` (and no \`tool-call.error\`), a failed call takes \`danger\`.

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
- With high contrast on (Settings → Accessibility, or asked for by the system) a theme gives only its fonts; the colours are the app's own, black on white or white on black.
- Text must stay readable: \`ink\` on \`bg\`, \`card\`, \`panel\`, \`sidebar\` and \`code\` at a contrast of at least 4.5:1, and so \`muted\`, \`subtle\`, \`accent\`, \`green\`, \`danger\` and \`warn\`; \`on-accent\` on \`accent\` at least 4.5:1; \`field-line\` on \`card\` and \`bg\` at least 3:1.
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
