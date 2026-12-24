/* What an element of a page is: under a point, beside another, described, and found again later.

   Runs inside the page through the browser's protocol, in a world of its own (browser_points.py): the page's
   scripts neither see it nor change what it calls. The file is one expression; its value is the functions at
   the end. It keeps nothing between two calls and changes nothing but the scroll: an element is handed around
   as its `reference`, plain data that `find` turns back into the element, in a page loaded anew too.
   What was typed into a field is never read. */
(() => {
  "use strict";
  const ROOM = { html: 600, text: 200, name: 60, attribute: 120 };
  const HOP = " >>> "; // into a shadow tree or a frame of the same site
  const TEST_IDS = ["data-testid", "data-test-id", "data-test", "data-qa", "data-cy", "data-e2e"];
  // Names made by a build or a library for one page load: they are not there the next time.
  const RANDOM = /\d{4,}|:r[\da-z]+:|^(mat-|rc-|ant-|chakra-|css-|sc-|jsx-|radix-|headlessui-|svelte-|astro-)|_ngcontent|^[\da-f]{8}-[\da-f]{4}|_[a-z\d]{5,}_[a-z\d]+|__[\w-]*[A-Z\d][\w-]{4,}$/;
  const PASSING = /^(active|disabled|selected|checked|hover|focus|show|hide|hidden|open|closed|visible|is-|has-)/i;
  const BY_ROLE = {
    button: "button", tab: "button", menuitem: "button", link: "link", heading: "heading", img: "image", textbox: "field", searchbox: "field",
    spinbutton: "field", combobox: "select", listbox: "select", checkbox: "checkbox", radio: "checkbox", switch: "checkbox", list: "list",
    listitem: "item", option: "item", navigation: "menu", menu: "menu", menubar: "menu", tablist: "menu", table: "table", grid: "table",
    row: "row", cell: "cell", gridcell: "cell", banner: "header", contentinfo: "footer", region: "section", main: "section", form: "form",
    search: "form", dialog: "dialog", alertdialog: "dialog",
  };
  const BY_TAG = {
    button: "button", summary: "button", a: "link", textarea: "field", select: "select", img: "image", picture: "image", canvas: "image",
    svg: "icon", video: "video", audio: "video", ul: "list", ol: "list", li: "item", nav: "menu", table: "table", tr: "row", td: "cell",
    th: "cell", header: "header", footer: "footer", section: "section", article: "section", main: "section", aside: "section", form: "form",
    dialog: "dialog", iframe: "frame", frame: "frame", body: "page", html: "page", p: "text", label: "text", blockquote: "text", pre: "text",
  };
  const INPUTS = { button: "button", submit: "button", reset: "button", image: "button", checkbox: "checkbox", radio: "checkbox" };
  const INLINE = new Set(["span", "b", "i", "em", "strong", "small", "svg", "u", "mark", "bdi"]);
  const SILENT = new Set(["script", "style", "noscript", "template", "textarea", "select", "head"]);
  const CONTROL = "button,a[href],label,summary,[role=button],[role=link],[role=tab],[role=menuitem]";

  const tidy = (text) => String(text || "").replace(/\s+/g, " ").trim();
  const cut = (text, room) => (text.length > room ? text.slice(0, room - 1).trimEnd() + "…" : text);
  const editable = (el) => el.isContentEditable || (el.hasAttribute("contenteditable") && el.getAttribute("contenteditable") !== "false");

  /* The tree as it is seen: through shadow trees and frames of the same site. ------------------------------------- */
  function inside(frame) {
    try { return frame.contentDocument || null; } catch { return null; } // another site's
  }
  /* The frame a document lies in, up to the page this file runs in. */
  const holder = (doc) => { try { return doc === document ? null : doc.defaultView?.frameElement || null; } catch { return null; } };
  const above = (el) => el.parentElement || el.getRootNode().host || holder(el.ownerDocument);
  function below(el) {
    const doc = inside(el);
    const nodes = doc ? [doc.body].filter(Boolean) : [...(el.shadowRoot?.children || []), ...el.children];
    return nodes.filter((node) => !SILENT.has(node.localName) || node.matches("textarea,select")).filter(seen);
  }
  function* roots(root = document) {
    yield root;
    for (const el of root.querySelectorAll("*")) {
      const inner = el.shadowRoot || (/^i?frame$/.test(el.localName) ? inside(el) : null);
      if (inner) yield* roots(inner);
    }
  }
  /* Where an element is in the window, in its pixels, whatever frame it is in. */
  function rect(el) {
    const own = el.getBoundingClientRect(), box = { x: own.x, y: own.y, w: own.width, h: own.height };
    for (let frame = holder(el.ownerDocument); frame; frame = holder(frame.ownerDocument)) {
      const [x, y] = corner(frame);
      box.x += x;
      box.y += y;
    }
    return box;
  }
  function corner(frame) {
    const own = frame.getBoundingClientRect(), style = getComputedStyle(frame);
    return [own.x + frame.clientLeft + parseFloat(style.paddingLeft), own.y + frame.clientTop + parseFloat(style.paddingTop)];
  }
  const seen = (el) => { const { w, h } = rect(el); return w > 0 && h > 0; };
  const alike = (one, other) => ["x", "y", "w", "h"].every((side) => Math.abs(one[side] - other[side]) < 1);

  /* In words -------------------------------------------------------------------------------------------------------- */
  function role(el) {
    const said = BY_ROLE[tidy(el.getAttribute("role")).split(" ")[0]], tag = el.localName;
    if (said) return said;
    if (tag === "input") return INPUTS[el.type] || "field";
    if (/^h[1-6]$/.test(tag)) return "heading";
    if (editable(el) && tag !== "body") return "field";
    if (BY_TAG[tag]) return BY_TAG[tag];
    return words(el, 2) && [...el.children].every((child) => INLINE.has(child.localName) || child.localName === "br") ? "text" : "block";
  }
  /* The text that is seen in it; of fields, nothing. */
  function words(el, room) {
    let text = "";
    const walk = (node) => {
      for (const child of node.childNodes) {
        if (text.length > room * 2) return;
        if (child.nodeType === 3) text += child.data;
        else if (child.nodeType === 1 && !SILENT.has(child.localName) && !editable(child) && child.checkVisibility()) {
          text += " ";
          walk(child.shadowRoot || child);
          text += " ";
        }
      }
    };
    if (!SILENT.has(el.localName) && !editable(el)) walk(el.shadowRoot || el);
    return cut(tidy(text), room);
  }
  function name(el, kind = role(el)) {
    const root = el.getRootNode();
    const labels = tidy(el.getAttribute("aria-labelledby")).split(" ").filter(Boolean).map((id) => root.getElementById?.(id)).filter(Boolean);
    const said = tidy(labels.map((label) => words(label, ROOM.name)).join(" ") || el.getAttribute("aria-label"));
    const more = () => {
      if (kind === "page") return el.ownerDocument.title;
      if (["menu", "header", "footer"].includes(kind)) return "";
      if (kind === "frame") return el.title || el.name;
      if (kind === "image" || kind === "icon" || kind === "video")
        return el.getAttribute("alt") || el.getAttribute("title") || (el.currentSrc || el.src || "").replace(/^data:.*/, "").split(/[?#]/)[0].split("/").pop();
      if (["field", "select", "checkbox"].includes(kind)) {
        const label = el.labels?.[0] || el.closest("label");
        return (label && words(label, ROOM.name)) || el.getAttribute("placeholder") || el.title || el.getAttribute("name");
      }
      if (el.localName === "input") return el.value || el.getAttribute("alt"); // a button's caption
      const heading = ["button", "link", "text", "heading"].includes(kind) ? null : el.querySelector("h1,h2,h3,h4,h5,h6");
      return (heading && words(heading, ROOM.name)) || words(el, ROOM.name) || el.title;
    };
    return cut(said || tidy(more()), ROOM.name);
  }

  /* A way back to it ------------------------------------------------------------------------------------------------ */
  const quoted = (value) => '"' + value.replace(/["\\]/g, "\\$&") + '"';
  function lone(root, css, el) {
    try {
      const found = root.querySelectorAll(css);
      return found.length === 1 && found[0] === el;
    } catch { return false; }
  }
  function anchor(root, el) {
    if (el.id && !RANDOM.test(el.id) && lone(root, "#" + CSS.escape(el.id), el)) return "#" + CSS.escape(el.id);
    for (const key of TEST_IDS) {
      const value = el.getAttribute(key), css = value && value.length < 80 && !/\n/.test(value) ? `[${key}=${quoted(value)}]` : "";
      if (css && lone(root, css, el)) return css;
    }
    return "";
  }
  function part(el, classes) {
    const own = classes ? [...el.classList].find((one) => !RANDOM.test(one) && !PASSING.test(one) && !/[:[\]/!]/.test(one)) : "";
    const alikes = [...(el.parentNode?.children || [el])].filter((one) => one.localName === el.localName);
    return CSS.escape(el.localName) + (own ? "." + CSS.escape(own) : "") + (alikes.length > 1 ? `:nth-of-type(${alikes.indexOf(el) + 1})` : "");
  }
  /* The selector a person would write, as short as it stays the only one. */
  function selector(root, el) {
    const parts = [];
    for (let node = el; node?.nodeType === 1; node = node.parentElement) {
      const held = anchor(root, node);
      parts.unshift(held || part(node, true));
      const css = parts.join(" > ");
      if (held || lone(root, css, el)) return css;
    }
    return parts.join(" > ");
  }
  /* The bare place in the tree: finds it when its classes were changed. */
  function path(root, el) {
    const parts = [];
    for (let node = el; node?.nodeType === 1; node = node.parentElement) parts.unshift(part(node, false));
    return parts.join(" > ");
  }
  function through(el, way) {
    const hops = [];
    for (let node = el; node;) {
      const root = node.getRootNode();
      hops.unshift(way(root, node));
      node = root.host || holder(root);
    }
    return hops.join(HOP);
  }
  function all(css) {
    let root = document, found = [];
    try {
      for (const hop of String(css || "").split(HOP)) {
        if (!root) return [];
        found = [...root.querySelectorAll(hop)];
        root = found[0]?.shadowRoot || (found[0] && inside(found[0]));
      }
      return found;
    } catch { return []; }
  }
  const reference = (el) => {
    const kind = role(el), { x, y, w, h } = rect(el);
    return { role: kind, name: name(el, kind), tag: el.localName, selector: through(el, selector), path: through(el, path),
             box: [x / innerWidth, y / innerHeight, w / innerWidth, h / innerHeight] };
  };
  /* The element of a reference: by an id made to last; else where it was, if it still says the same; else the only
     one that says the same (blocks change places); else where it was, with other words in it. */
  function find(kept) {
    const same = (el) => el.localName === kept.tag, says = (el) => same(el) && role(el) === kept.role && name(el) === kept.name;
    const [byPath] = all(kept.path).filter(same), matches = all(kept.selector).filter(same);
    const there = matches.length > 1 && matches.includes(byPath) ? byPath : matches[0];
    const last = String(kept.selector || "").split(HOP).pop();
    if (there && (/^(#|\[data-)/.test(last) && !last.includes(" > ") || says(there))) return there;
    if (kept.name) {
      const others = [...roots()].flatMap((root) => [...root.querySelectorAll(CSS.escape(kept.tag))]).slice(0, 3000).filter(says);
      if (others.length === 1) return others[0];
    }
    return there || byPath || null;
  }

  /* Pointing -------------------------------------------------------------------------------------------------------- */
  /* A letter's own span or a picture's stroke stands for the button around it: "down" goes into it. */
  function whole(el) {
    while (el.ownerSVGElement) el = el.ownerSVGElement;
    const control = INLINE.has(el.localName) ? el.closest(CONTROL) : null;
    return control && control.querySelectorAll("*").length <= 6 ? control : el;
  }
  function under(x, y) {
    let left = x * innerWidth, top = y * innerHeight, el = document.elementFromPoint(left, top);
    for (let next = el; next;) {
      el = next;
      const doc = inside(el);
      if (doc) {
        const [dx, dy] = corner(el);
        left -= dx;
        top -= dy;
      }
      next = (doc || el.shadowRoot)?.elementFromPoint(left, top);
      if (next === el) next = null;
    }
    return el && whole(el);
  }
  const here = () => ({ url: location.href, title: tidy(document.title).slice(0, 200) });
  /* How far from it the next words are, over, under, to the left and to the right, as shares of the window: what is
     drawn beside the element (its number, its name) covers none of them. */
  function room(el, far = 90) {
    const { x, y, width, height } = el.getBoundingClientRect(), doc = el.ownerDocument;
    const read = (left, top) => [...(doc.elementFromPoint(left, top)?.childNodes || [])].some((node) => node.nodeType === 3 && node.data.trim());
    const until = (spots) => {
      for (let gap = 4; gap < far; gap += 7) if (spots(gap).some(([left, top]) => read(left, top))) return gap;
      return far;
    };
    const along = [2, 60, 120].map((dx) => x + Math.min(dx, width + 40)), middle = y + height / 2;
    return [until((gap) => along.map((left) => [left, y - gap])) / innerHeight, until((gap) => along.map((left) => [left, y + height + gap])) / innerHeight,
            until((gap) => [[x - gap, middle]]) / innerWidth, until((gap) => [[x + width + gap, middle]]) / innerWidth];
  }
  const told = (el) => (el ? { ...reference(el), ...here(), room: room(el) } : null);
  function beside(el, way) {
    if (way === "up") {
      for (let node = above(el); node && node !== document.documentElement; node = above(node))
        if (node.localName !== "html" && seen(node) && !alike(rect(node), rect(el))) return node;
      return el;
    }
    if (way === "down") {
      let [node] = below(el);
      while (node && alike(rect(node), rect(el)) && below(node).length) [node] = below(node);
      return node || el;
    }
    for (let node = el; above(node); node = above(node)) {
      const row = below(above(node));
      if (row.length > 1) return row[row.indexOf(node) + (way === "left" ? -1 : 1)] || el;
    }
    return el;
  }
  /* Brought into the window when it is out of it. */
  function reveal(el) {
    const { x, y, w, h } = rect(el);
    if (y < 0 || x < 0 || y + Math.min(h, innerHeight) > innerHeight + 1 || x + Math.min(w, innerWidth) > innerWidth + 1)
      el.scrollIntoView({ block: h > innerHeight ? "start" : "center", inline: "nearest", behavior: "instant" });
  }

  /* Described ------------------------------------------------------------------------------------------------------- */
  const LEFT_OUT = /^(value|checked|selected|srcset|d|nonce|integrity|on\w+|aria-value\w*|points|transform)$/i;
  function markup(el, depth) {
    const tag = el.localName;
    const attributes = [...el.attributes].filter((one) => !LEFT_OUT.test(one.name) || (one.name === "value" && role(el) === "button"))
      .map((one) => ` ${one.name}${one.value ? "=" + quoted(cut(one.value.replace(/^(data:[^,]{0,40}).*/s, "$1…"), ROOM.attribute)) : ""}`).join("");
    const open = `<${tag}${attributes}>`;
    if (/^(input|img|br|hr|source|meta|link)$/.test(tag)) return open;
    const inner = SILENT.has(tag) || editable(el) || tag === "svg" ? "" : depth ? [...el.childNodes].map((node) =>
      node.nodeType === 3 ? cut(node.data.replace(/\s+/g, " "), 80) : node.nodeType === 1 ? markup(node, depth - 1) : "").join("").trim()
      : el.childNodes.length ? "…" : "";
    return `${open}${inner}</${tag}>`;
  }
  function html(el) {
    for (const depth of [3, 2, 1]) {
      const text = markup(el, depth);
      if (text.length <= ROOM.html) return text;
    }
    return cut(markup(el, 1), ROOM.html);
  }
  const STYLES = ["color", "background-color", "background-image", "font-family", "font-size", "font-weight", "line-height", "text-align", "display",
    "position", "gap", "padding", "margin", "border", "border-radius", "box-shadow", "opacity"];
  const USUAL = /^(none|normal|auto|static|start|block|inline|1|0px|rgba\(0, 0, 0, 0\)|0px none .*)$/;
  function styles(el) {
    const now = getComputedStyle(el);
    return Object.fromEntries(STYLES.map((key) => [key, cut(now.getPropertyValue(key).replace(/^(url\("data:).*/s, "$1…"), 160)]).filter(([, value]) => value && !USUAL.test(value)));
  }
  /* The part of the page to take a picture of, as the protocol counts it: from the document's corner. */
  function clip(el, edge = 14) {
    const { x, y, w, h } = rect(el);
    const left = Math.max(0, x - edge), top = Math.max(0, y - edge);
    const right = Math.min(document.documentElement.clientWidth || innerWidth, x + w + edge), bottom = Math.min(innerHeight, y + h + edge);
    return right - left < 2 || bottom - top < 2 ? null : { x: left + scrollX, y: top + scrollY, width: right - left, height: bottom - top };
  }
  /* What a picture must not show: what a person typed, in its field and where the page says it again, and the frames and
     closed elements into which nobody can look (the fields of a payment service). Places of the document. */
  const letters = (text) => String(text).toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");
  function covers(area) {
    const places = [], said = [], left = area.x - scrollX, top = area.y - scrollY;
    const cover = ({ x, y, w, h }) => { if (w > 1 && h > 1 && x < left + area.width && x + w > left && y < top + area.height && y + h > top) places.push([x + scrollX, y + scrollY, w, h]); };
    const own = (el) => (editable(el) ? el.innerText : !INPUTS[el.type] && !/^(range|color|hidden)$/.test(el.type) ? el.value : "") || "";
    for (const root of roots()) {
      for (const el of root.querySelectorAll("input,textarea,[contenteditable]")) if (own(el).trim()) {
        cover(rect(el));
        said.push(letters(own(el)));
      }
      for (const el of root.querySelectorAll("*")) if (/^(iframe|frame|object|embed)$/.test(el.localName) ? !inside(el) : el.localName.includes("-") && !el.shadowRoot && !el.childNodes.length) cover(rect(el));
    }
    const values = said.filter((one) => one.length > 3);
    if (values.length) for (const root of roots()) {
      const texts = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
      for (let node = texts.nextNode(), count = 0; node && count < 20000; node = texts.nextNode(), count++) {
        const text = node.data.trim() && letters(node.data);
        // A long number is often said again by its groups.
        if (text && node.parentElement && values.some((one) => text.includes(one) || (one.length > 11 && text.length > 3 && /^\d+$/.test(text) && one.includes(text)))) cover(rect(node.parentElement));
      }
    }
    return places;
  }
  /* A picture with those places covered, and a line around what it is about, put together here: the page itself is not touched. */
  async function covered(picture, area, places, about) {
    const bytes = Uint8Array.from(atob(picture), (one) => one.charCodeAt(0)), image = await createImageBitmap(new Blob([bytes], { type: "image/jpeg" }));
    const canvas = new OffscreenCanvas(image.width, image.height), pen = canvas.getContext("2d"), scale = image.width / area.width;
    pen.drawImage(image, 0, 0);
    pen.fillStyle = "#8a8f99";
    for (const [x, y, w, h] of places) pen.fillRect(Math.floor((x - area.x) * scale) - 1, Math.floor((y - area.y) * scale) - 1, Math.ceil(w * scale) + 2, Math.ceil(h * scale) + 2);
    if (about) for (const [color, width] of [["#fff", 7], ["#e65100", 3]]) {
      pen.strokeStyle = color;
      pen.lineWidth = width;
      pen.strokeRect((about.x - area.x) * scale - 4, (about.y - area.y) * scale - 4, about.width * scale + 8, about.height * scale + 8);
    }
    const made = new Uint8Array(await (await canvas.convertToBlob({ type: "image/jpeg", quality: 0.82 })).arrayBuffer());
    let text = "";
    for (let at = 0; at < made.length; at += 30000) text += String.fromCharCode(...made.subarray(at, at + 30000));
    return btoa(text);
  }
  function describe(kept) {
    const el = find(kept);
    if (!el) return null;
    const { w, h } = rect(el), area = clip(el), parents = [];
    for (let node = above(el); node && parents.length < 3; node = above(node)) if (!/^(html|body)$/.test(node.localName)) parents.push(part(node, true) + (node.id ? "#" + node.id : ""));
    const attributes = Object.fromEntries(["href", "src", "alt", "placeholder"].map((key) => [key, el.getAttribute(key)])
      .filter(([, value]) => value).map(([key, value]) => [key, cut(value.replace(/^(data:[^,]{0,40}).*/s, "$1…"), 300)]));
    return { ...told(el), html: html(el), text: words(el, ROOM.text), parents, size: [Math.round(w), Math.round(h)], styles: styles(el),
             attributes, clip: area };
  }

  /* The file it was written in, where a framework in its development mode says so. Called in the page's own world: the
     frameworks keep this on the elements, where another world does not see it. */
  function source(el) {
    const at = (file, line, component) => (file ? { file: String(file).slice(0, 400), line: Number(line) || 0, component: String(component || "").slice(0, 80) } : null);
    const vite = (text) => { const found = /^(.*?):(\d+)(?::\d+)?$/.exec(text || ""); return found && at(found[1], found[2]); };
    function react(el) {
      const key = Object.keys(el).find((one) => one.startsWith("__reactFiber$"));
      for (let fiber = key && el[key], steps = 0; fiber && steps < 40; fiber = fiber._debugOwner || fiber.return, steps++) {
        const type = fiber.type, component = typeof type === "function" ? type.displayName || type.name : "";
        if (fiber._debugSource) return at(fiber._debugSource.fileName, fiber._debugSource.lineNumber, component);
        // React 19 keeps where the element was made as a stack; its lines are of the built file, so only the file is told.
        const made = String(fiber._debugStack?.stack || "").split("\n").map((line) => /(https?:\/\/[^\s)]+?):\d+:\d+/.exec(line)?.[1]).find((url) => url && !/node_modules|\/@/.test(url));
        if (made) return at(new URL(made).pathname, 0, component);
      }
      return null;
    }
    for (let node = el; node; node = node.parentElement) {
      const found = at(node.dataset?.astroSourceFile, parseInt(node.dataset?.astroSourceLoc)) || vite(node.dataset?.vInspector) ||
        at(node.dataset?.inspectorRelativePath, node.dataset?.inspectorLine) || at(node.__svelte_meta?.loc?.file, (node.__svelte_meta?.loc?.line ?? -1) + 1) ||
        at(node.__vueParentComponent?.type?.__file, 0, node.__vueParentComponent?.type?.__name) || at(node.__vue__?.$options?.__file, 0, node.__vue__?.$options?.name) || react(node);
      if (found) return found;
    }
    return null;
  }

  return {
    find, describe, source, covers, covered,
    look: (x, y) => told(under(x, y)),
    /* The element beside another; still: the page is not scrolled to it. */
    step(kept, way, still) {
      const from = find(kept);
      if (!from) return null;
      const el = beside(from, way);
      if (!still) reveal(el);
      return told(el);
    },
    where: (rows) => rows.map((kept) => { const el = find(kept); return el && seen(el) ? reference(el).box : null; }),
    state: () => ({ ...here(), born: performance.timeOrigin, ready: document.readyState === "complete" }),
    missing: (rows) => rows.filter((kept) => !find(kept)).length,
    /* For a picture taken later: the element in the window, what to take, and where the page was scrolled to. */
    show(kept) {
      const el = find(kept), from = [scrollX, scrollY];
      if (el) reveal(el);
      return el && { clip: clip(el), from };
    },
    scroll: (x, y) => scrollTo({ left: x, top: y, behavior: "instant" }),
    // For what stands on this file (show_probe.js).
    parts: { tidy, cut, inside, above, rect, seen, roots, role, name, words, editable, reference, told, under, reveal, clip, RANDOM, PASSING },
  };
})()
