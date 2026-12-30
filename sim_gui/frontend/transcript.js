/* Persistent transcript nodes. Streaming must never recreate an article or <details>. */
"use strict";
window.Transcript = (() => {
  const cache = new WeakMap();
  const codepoints = (text) => Array.from(text || "");
  /* A tool the agent called. Steps the app shows in the same way (SHOWN_STEPS, services/transfers.py) are none: planning calls
     nothing, and an answer that has only a plan came without tools. */
  const STEPS = new Set(["planning", "compact_context", "subagent_setup", "subagent_question", "user_steering"]);
  const isCall = (block) => block.type === "tool" && !STEPS.has(block.name);
  /* How the calls went, and a step of the app's that failed. */
  const states = (items) => items.filter(({ block }) => isCall(block) || ["error", "interrupted"].includes(block.state)).map(({ block }) => block.state);
  function toolIcon(name) {
    if (name === "planning") return "plan";
    if (name === "compact_context") return "layers";
    if (name === "subagent_question" || name === "ask_parent_agent") return "chat";
    if (/pause|wait|sleep/i.test(name)) return "clock";
    if (/notebook|memory|recall/i.test(name)) return "book";
    if (/mcp/i.test(name)) return "plug";
    if (/command|console|terminal|ssh|shell|bash|machine_(?:run|job)/i.test(name))
      return "terminal";
    if (/write|edit|create|patch|delete|rename|mkdir/i.test(name))
      return "edit";
    if (/browser|web|http|navigate|fetch|url/i.test(name)) return "globe";
    if (name === "message_chat") return "chat";
    if (/delegate|subagent|^call_model$|^continue_model$|^start_session$|^session_status$/i.test(name)) return "agents";
    if (/(?:^|__)machine_/.test(name)) return "monitor";
    if (/image|screenshot|photo/i.test(name)) return "image";
    if (/search|grep|find/i.test(name)) return "search";
    return "files";
  }
  /* What a console command is for, in the agent's words (run_command's description): shown beside
     the command, never instead of it. Other tools' own "description" arguments mean other things. */
  function commandPurpose(call) {
    if (!/(?:^|__)(?:run_command|machine_run|machine_control)(?:_\d+)?$/.test(call?.name || "")) return ""; // here, or on the user's other machines
    return String(call.args?.description || "").replace(/\s+/g, " ").trim().slice(0, 120);
  }
  function build(tag, className, html = "") {
    const node = document.createElement(tag);
    node.className = className;
    if (html) node.innerHTML = html;
    return node;
  }
  function markup(node, html) {
    if (node._markup !== html) {
      // The focus stays on its button when the part it stands in is drawn anew (access.js).
      const held = node !== document.activeElement && node.contains(document.activeElement) ? document.activeElement : null;
      node.innerHTML = html;
      node._markup = html;
      if (held) window.Access?.again(held, node)?.focus({ preventScroll: true });
    }
  }
  function reconcile(parent, nodes) {
    // What goes, goes first: one left in its place would have every node after it moved.
    const wanted = new Set(nodes);
    for (let node = parent.firstElementChild; node;) {
      const next = node.nextElementSibling;
      if (!wanted.has(node)) node.remove();
      node = next;
    }
    let position = parent.firstElementChild;
    for (const node of nodes) {
      if (node === position) position = position.nextElementSibling;
      else parent.insertBefore(node, position);
    }
  }

  /* Everything before the returned offset is finished Markdown: a later token cannot
     change how it parses. Scanning resumes from the previous boundary, never from zero. */
  function stableBoundary(text, start) {
    let fence = null;
    let boundary = start;
    let position = start;
    while (position < text.length) {
      const end = text.indexOf("\n", position);
      if (end < 0) break;
      const line = text.slice(position, end);
      const marker = /^ {0,3}(`{3,}|~{3,})/.exec(line);
      if (fence) {
        if (marker && marker[1][0] === fence[0] && marker[1].length >= fence.length && !line.slice(marker[0].length).trim())
          fence = null;
      } else if (marker) fence = marker[1];
      else if (!line.trim() && end + 1 < text.length && !/^(\s|[-*+] |\d+[.)] |>|\|)/.test(text.slice(end + 1, end + 12)))
        boundary = end + 1;
      position = end + 1;
    }
    return boundary;
  }

  function fragment(html) {
    const template = document.createElement("template");
    template.innerHTML = html;
    return template.content;
  }

  /* SVG and HTML from the model can be shown rendered. The frame is sandboxed without
     allow-same-origin: an opaque origin cannot reach this window, its URL token or the
     local socket. preview.html's own policy decides what the rendered page may load. */
  const REPORT_HEIGHT = "<script>(()=>{const send=()=>parent.postMessage({previewHeight:Math.ceil(document.documentElement.getBoundingClientRect().height)},'*');" +
    "new ResizeObserver(send).observe(document.documentElement);addEventListener('load',send);send();})()<\/script>";
  const SVG_PAGE = "<!doctype html><html><head><meta charset='utf-8'><style>html,body{margin:0}body{padding:10px;display:flex;" +
    "justify-content:center;align-items:center}svg{max-width:100%;height:auto;max-height:640px}</style></head><body>";
  const shownRenders = new Set();
  // A visual (```visual) is drawn unless its code was asked for.
  const codeShown = new Set();
  const frameSources = new WeakMap();
  const answered = new WeakSet();
  let fillPrompt = null;

  /* A visual from the agent (a mockup, a diagram, a small chart): an HTML fragment drawn in the
     chat in the app's own colours, so it follows the theme, with the app's icons (data-icon) and
     sendPrompt(text), which puts the text into the message box for the user to send. */
  const VISUAL_VARS = ["--bg", "--sidebar", "--panel", "--card", "--ink", "--muted", "--subtle", "--line", "--field-line", "--hover",
    "--accent", "--accent-hover", "--accent-soft", "--on-accent", "--green", "--danger", "--warn", "--code",
    "--font-ui", "--font-serif", "--font-code", "--text-scale"];
  const VISUAL_STYLE = "html,body{margin:0;background:transparent}*{box-sizing:border-box}" +
    "body{padding:2px;font-family:var(--font-ui);font-size:calc(13px * var(--text-scale,1));line-height:1.55;color:var(--ink)}" +
    "h1,h2,h3,h4{font-weight:600;line-height:1.3;margin:0 0 .5em}p{margin:0 0 .6em}" +
    "button{font:inherit;color:inherit;background:transparent;border:1px solid var(--line);border-radius:8px;padding:6px 12px;cursor:pointer}" +
    "button:hover{background:var(--hover)}" +
    "input,select,textarea{font:inherit;color:var(--ink);background:var(--card);border:1px solid var(--field-line);border-radius:8px;padding:6px 10px}" +
    "input[type=range]{accent-color:var(--accent);padding:0;border:0;background:transparent}" +
    "a{color:var(--accent)}code{font-family:var(--font-code);font-size:.92em}" +
    "[data-icon]{display:inline-flex;align-items:center;vertical-align:-.15em}[data-icon] svg{width:1.1em;height:1.1em;stroke-width:1.8}";
  const VISUAL_HEAD = "<script>window.sendPrompt=(text)=>parent.postMessage({visualPrompt:String(text).slice(0,4000)},'*');<\/script>";

  function visualPage(code, icon, after = "") {
    const root = getComputedStyle(document.documentElement);
    const theme = VISUAL_VARS.map((name) => `${name}:${root.getPropertyValue(name).trim() || "initial"}`).join(";");
    const icons = {};
    for (const [, name] of code.matchAll(/data-icon=["']?([\w-]+)/g)) icons[name] = icon(name);
    const hydrate = "<script>(()=>{const icons=" + JSON.stringify(icons).replace(/</g, "\\u003c") + ";" +
      "const fill=(root)=>root.querySelectorAll('[data-icon]').forEach((node)=>{const svg=icons[node.dataset.icon];if(svg&&!node.firstElementChild)node.innerHTML=svg;});" +
      "fill(document);new MutationObserver(()=>fill(document)).observe(document.body,{childList:true,subtree:true});})()<\/script>";
    return `<!doctype html><html><head><meta charset='utf-8'><style>:root{${theme};color-scheme:${root.colorScheme || "normal"}}` +
      `${VISUAL_STYLE}${document.documentElement.dataset.motion ? "*,*::before,*::after{animation:none!important;transition:none!important}" : ""}</style>${VISUAL_HEAD}</head><body dir="auto">${code}${hydrate}${after}</body></html>`;
  }

  function previewKind(code) {
    const language = (/language-([\w-]+)/.exec(code.className) || [])[1]?.toLowerCase() || "";
    const start = code.textContent.trimStart().slice(0, 120).toLowerCase();
    if (language === "visual") return "visual";
    if (language === "svg" || (["xml", "html", ""].includes(language) && start.startsWith("<svg"))) return "svg";
    if (["html", "htm", "xhtml"].includes(language) || (!language && /^<(!doctype html|html)/.test(start))) return "html";
    return "";
  }

  window.addEventListener("message", (event) => {
    const frame = [...document.querySelectorAll("iframe.code-render")].find((node) => node.contentWindow === event.source);
    if (!frame) return;
    if (event.data?.previewReady) {
      // Each frame is answered once: its first page is the one it was made with, a second may be any it went to. One the
      // browser loaded again by itself (its message was moved) gets a new frame, and that one its drawing.
      if (!answered.has(frame)) {
        answered.add(frame);
        const page = frameSources.get(frame) || "";
        // A visual may load nothing, the letters that this system has not included (letters.js): they come in its style.
        const send = (letters) => frame.contentWindow?.postMessage({ preview: letters ? page.replace("<style>", () => "<style>" + letters) : page }, "*");
        if (frame.closest('[data-preview="visual"]')) window.Letters.inside(page).then(send);
        else send();
      } else {
        const fresh = frame.cloneNode();
        frameSources.set(fresh, frameSources.get(frame));
        frame.replaceWith(fresh);
      }
    }
    else if (typeof event.data?.previewHeight === "number")
      frame.style.height = Math.min(900, Math.max(40, Math.round(event.data.previewHeight))) + "px";
    // Only a visual, and only right after a click in it (the frame then holds the focus): a
    // drawing cannot fill the message box on its own while it loads.
    else if (typeof event.data?.visualPrompt === "string" && frame.closest('[data-preview="visual"]') &&
             document.activeElement === frame && fillPrompt)
      fillPrompt(event.data.visualPrompt.slice(0, 4000));
  });

  function create(options) {
    const { icon, escape, t, markdown, rpc, error } = options;
    // Numbers and sizes as the interface's language writes them (31 000, 60,5 KB in Russian).
    const number = (value, digits = 0) => Number(value).toLocaleString(document.documentElement.lang || undefined, { maximumFractionDigits: digits });
    const size = (bytes) => Way.ltr(bytes < 1024 ? `${number(bytes)} ${t("unitB")}` : `${number(bytes / 1024, 1)} ${t("unitKB")}`);
    if (options.fillPrompt) fillPrompt = options.fillPrompt;

    function frameSource(kind, text) {
      if (kind === "visual") return visualPage(text, icon, REPORT_HEIGHT);
      return (kind === "svg" ? SVG_PAGE + text + "</body></html>" : text) + REPORT_HEIGHT;
    }

    function setRender(wrap, shown) {
      const pre = wrap.querySelector("pre");
      const text = pre.textContent;
      const button = wrap.querySelector(".code-preview");
      let frame = wrap.querySelector("iframe.code-render");
      wrap.querySelector(".visual-drawing")?.remove();
      if (shown && !frame) {
        frame = document.createElement("iframe");
        frame.className = "code-render";
        frame.setAttribute("sandbox", "allow-scripts");
        frame.setAttribute("referrerpolicy", "no-referrer");
        frame.title = t("renderedCode");
        frameSources.set(frame, frameSource(wrap.dataset.preview, text));
        // A visual may load and send nothing (visual.html); code the user opens may (preview.html).
        frame.src = wrap.dataset.preview === "visual" ? "visual.html" : "preview.html";
        pre.after(frame);
      } else if (!shown && frame) frame.remove();
      pre.hidden = shown;
      wrap.classList.toggle("drawn", shown);
      if (wrap.dataset.preview === "visual") codeShown[shown ? "delete" : "add"](text);
      else shownRenders[shown ? "add" : "delete"](text);
      button.hidden = false;
      button.innerHTML = icon(shown ? "code" : "eye");
      button.title = t(shown ? "showCode" : "showRender");
      button.setAttribute("aria-label", button.title);
      button.classList.toggle("active", shown);
    }

    /* A visual still being written: no frame yet (it would be drawn again at every word), only
       a note that it is coming. */
    function setDrawing(wrap) {
      wrap.querySelector("pre").hidden = true;
      wrap.querySelector(".code-preview").hidden = true;
      if (!wrap.querySelector(".visual-drawing"))
        wrap.append(build("div", "visual-drawing", `${icon("chart")}<span>${escape(t("visualDrawing"))}</span>`));
    }

    function enhanceCode(root, open = false) {
      for (const pre of root.querySelectorAll("pre")) {
        if (pre.parentNode.classList?.contains("code-copy-wrap") || !pre.querySelector("code")) continue;
        const wrap = build("div", "code-copy-wrap");
        const copy = build("button", "icon-button small code-copy", icon("copy"));
        copy.type = "button";
        copy.dataset.action = "copy-code";
        copy.title = t("copyCode");
        copy.setAttribute("aria-label", copy.title);
        pre.before(wrap);
        wrap.append(pre, copy);
        const kind = previewKind(pre.querySelector("code"));
        if (!kind) continue;
        wrap.dataset.preview = kind;
        const toggle = build("button", "icon-button small code-preview");
        toggle.type = "button";
        toggle.dataset.action = "preview-code";
        wrap.append(toggle);
        if (kind === "visual" && open) setDrawing(wrap);
        else setRender(wrap, kind === "visual" ? !codeShown.has(pre.textContent) : shownRenders.has(pre.textContent));
      }
    }

    function appendHtml(node, html, open = false) {
      const content = fragment(html);
      enhanceCode(content, open);
      const nodes = [...content.childNodes];
      node.append(content);
      return nodes;
    }

    /* Sanitizing is the costliest step, so a streaming answer only re-renders its open tail. */
    function renderStream(node, view, text) {
      let stream = view.stream;
      if (!stream || !text.startsWith(stream.text)) {
        node.replaceChildren();
        node._markup = null;
        stream = view.stream = { stable: 0, text: "", tail: [] };
      }
      const boundary = stableBoundary(text, stream.stable);
      stream.tail.forEach((child) => child.remove());
      stream.tail = [];
      if (boundary > stream.stable) {
        appendHtml(node, markdown(text.slice(stream.stable, boundary), true));
        stream.stable = boundary;
      }
      const rest = text.slice(stream.stable);
      // The tail may end inside a visual still being written: it is drawn once it is complete.
      if (rest.trim()) stream.tail = appendHtml(node, markdown(rest, true), true);
      stream.text = text;
    }

    /* "14:02:11 → 14:02:14 · 3 s" at a call's row: when it was made, when it ended, how long it
       took (counting on while it runs, see options.tick). Calls from before times were kept have none. */
    function timeMarkup(started, ended) {
      const time = options.callTime ? options.callTime(started, ended) : null;
      if (!time) return "";
      return `<span class="tool-time" title="${escape(time.title)}"><span>${escape(time.from)}</span>` +
        (ended ? `<span class="tool-to"> ${Way.arrow()} ${escape(time.to)}</span><span> · ${escape(time.took)}</span>`
          : `<span class="since" data-since="${Number(started)}"></span>`) + `</span>`;
    }

    /* A long list folds from wherever the reader is in it: its row stays at the top of the view while
       the list goes by (styles.css), and once folded it is in view, not somewhere above. */
    function foldable(node) {
      node.firstElementChild.addEventListener("click", (event) => {
        if (event.target.closest("button, a")) return;
        const step = node._view;
        if (!node.open) {
          if (step && !words(step)) {
            event.preventDefault();
            openStep(step);
          }
          return;
        }
        event.preventDefault();
        node.open = false;
        node.scrollIntoView({ block: "nearest" });
      });
      return node;
    }

    /* A step comes without its words, what it was given and brought back, a thought's text: "held"
       stands for them (sim_gui/page_view.py). They are asked for when it is opened, and kept with
       its row; words that changed since have another "held". */
    const words = (view) => (view.block.held === undefined ? view.block : view.got?.held === view.block.held ? view.got.block : null);
    function askWords(view) {
      const { held } = view.block;
      if (view.asking?.held !== held) {
        const asking = view.asking = { held, done: rpc("chat_step", view.place)
          .then((block) => { view.got = { held, block }; })
          .finally(() => { if (view.asking === asking) view.asking = null; }) };
      }
      return view.asking.done;
    }
    function fillStep(view) {
      const block = words(view);
      if (block) (block.type === "tool" ? toolBody : thoughtBody)(view, block);
      else askWords(view).then(() => { if (view.node.open && words(view)) fillStep(view); }, error);
    }
    /* It opens with its words in it, so nothing under it moves twice. Should they be long in coming (a
       computer at work), it opens without them and says that they are on their way. */
    function openStep(view) {
      if (view.opening) return;
      const open = () => {
        clearTimeout(view.opening);
        view.opening = 0;
        view.node.open = true;
      };
      view.opening = setTimeout(() => {
        if (!view.body.firstChild) view.body.append(build("small", "step-waiting", escape(t("loading"))));
        open();
      }, 200);
      askWords(view).then(() => {
        if (words(view)) fillStep(view);
        if (view.opening) open();
      }, (exc) => {
        if (view.opening) clearTimeout(view.opening);
        else view.node.open = false;
        view.opening = 0;
        view.body.querySelector(".step-waiting")?.remove();
        error(exc);
      });
    }
    function thoughtBody(view, block) {
      if (view.body.textContent !== block.text) view.body.textContent = block.text;
    }

    function blockNode(block, message, index, context) {
      const key = message.id + "-" + index;
      const place = { id: context.id, message_id: message.id, index, ...(context.agent ? { subagent_id: context.agent } : {}) };
      if (block.type === "tool") {
        const node = build("details", "tool-block");
        node.dataset.block = key;
        const summary = build("summary", "tool-summary");
        const body = build("div", "tool-body");
        node.append(summary, body);
        const view = {
          node,
          summary,
          body,
          block,
          context: context.id,
          key,
          place,
          loaded: 0,
          text: "",
          resultKey: null,
          media: new Map(),
        };
        node._view = view;
        node.addEventListener("toggle", () => {
          if (node.open) fillStep(view);
        });
        return foldable(node);
      }
      if (block.type === "thinking" || block.type === "cut") {
        const node = build(
          "details",
          "thought-block",
          `<summary>${icon("activity")}<span></span>${icon("chevron-down")}</summary><div class="thought-body"></div>`,
        );
        node.dataset.block = key;
        const view = node._view = { node, body: node.lastElementChild, block, key, place };
        node.addEventListener("toggle", () => {
          if (node.open) fillStep(view);
        });
        return foldable(node);
      }
      const node = build(
        "div",
        block.type === "content"
          ? "markdown"
          : block.type === "error"
            ? "error-block"
            : block.type === "check"
              ? "check-block"
              : stands(block)
                ? "bounty-notice"
                : "notice-block",
      );
      node.dataset.block = key;
      node._view = { block, key };
      return node;
    }

    /* A picture a tool returned (a screenshot): it opens in the middle of the window, as one in an answer does. */
    function picture(context, descriptor, known, words) {
      const figure = build("figure", "tool-image");
      const caption = build("figcaption", "", words);
      const image = build("img", "");
      image.alt = t("toolImage");
      image.loading = "lazy";
      // The whole picture is the button: its magnifier is a sign for the eye.
      const sign = build("span", "chat-media-zoom", icon("zoom-in"));
      sign.setAttribute("aria-hidden", "true");
      figure.dataset.action = "media-view";
      figure.tabIndex = 0;
      figure.setAttribute("role", "button");
      figure.setAttribute("aria-label", t("mediaOpen"));
      figure.append(image, sign, caption);
      if (known.has(descriptor.id))
        image.src = known.get(descriptor.id);
      else
        rpc("tool_media", { id: context, media_id: descriptor.id })
          .then((source) => {
            known.set(descriptor.id, source);
            if (image.isConnected) image.src = source;
          })
          .catch(error);
      return figure;
    }

    /* The screen of the user's other device as the agent saw it last in this answer. What is done there is seen here, and
       not only by whoever opens the list of calls. */
    const showsScreen = (block) => block.type === "tool" && block.media?.length && /(?:^|__)machine_(?:screen|control)(?:_\d+)?$/.test(block.name || "");
    const usesScreen = (call) => /(?:^|__)machine_control(?:_\d+)?$/.test(call?.name || "");
    function lastScreen(message) {
      const blocks = message.blocks || [], at = blocks.findLastIndex(showsScreen);
      if (at < 0) return null;
      const seen = blocks[at], next = blocks.slice(at + 1).findLast((block) => block.type === "tool" && block.state === "running" && usesScreen(block));
      return { picture: seen.media.at(-1), device: [seen.args?.on].flat().filter(Boolean).join(", "), aims: next ? aims(next.args, String(seen.result || "")) : [] };
    }
    /* Where the mouse will go on that picture, from the card that asks until it is done: numbers alone say nothing to a person.
       Only what is meant on this very picture; the number is the step's own, as on the card. */
    function aims(args, words) {
      const steps = Array.isArray(args?.steps) ? args.steps : [];
      return steps.flatMap((step, index) => {
        const given = step?.args || {}, named = given.observation_id || args.observation_id || "";
        if (named && !words.includes(named)) return [];
        const places = step.tool === "drag" ? [[given.start_x, given.start_y], [given.end_x, given.end_y]] : ["click", "mouse_move", "scroll"].includes(step.tool) ? [[given.x, given.y]] : [];
        return places.map(([x, y]) => ({ x: Number(x), y: Number(y), number: steps.length > 1 ? index + 1 : "" })).filter(({ x, y }) => x >= 0 && y >= 0);
      });
    }
    function aim(place, left, top) {
      const mark = build("span", "screen-aim", place.number ? `<b>${place.number}</b>` : "");
      mark.setAttribute("aria-hidden", "true");
      mark.style.left = left;
      mark.style.top = top;
      return mark;
    }
    function aimed(figure, places) {
      const image = figure.querySelector("img"), view = image.parentElement, key = JSON.stringify(places);
      if (!image.naturalWidth) image.addEventListener("load", () => figure._aims && aimed(figure, figure._aims), { once: true });
      figure._aims = places;
      if (!image.naturalWidth || view.dataset.aims === key) return;
      view.dataset.aims = key;
      view.querySelectorAll(".screen-aim").forEach((mark) => mark.remove());
      for (const place of places.filter(({ x, y }) => x < image.naturalWidth && y < image.naturalHeight))
        view.append(aim(place, `${(100 * (place.x + 0.5)) / image.naturalWidth}%`, `${(100 * (place.y + 0.5)) / image.naturalHeight}%`));
    }
    /* The same places on the card that asks about them, close up: the card itself pushes the picture out of sight. Places
       that lie together share one piece of it, a few apart have a piece each, many are marked on the whole of it, smaller. */
    function closeUp(id, messages, call) {
      const seen = usesScreen(call) && (messages || []).flatMap((message) => message.blocks || []).findLast(showsScreen);
      const places = seen ? aims(call.args, String(seen.result || "")) : [];
      if (!places.length) return null;
      const box = build("div", "screen-near"), image = build("img", ""), edge = 26; // room for a mark and its number
      box.setAttribute("aria-hidden", "true");
      box.hidden = true;
      const reach = (list, side) => [Math.min(...list.map((place) => place[side])), Math.max(...list.map((place) => place[side]))];
      function piece(there, room, tall) {
        const { naturalWidth: wide, naturalHeight: high } = image, [x0, x1] = reach(there, "x"), [y0, y1] = reach(there, "y");
        const scale = Math.min(1, (room - 2 * edge) / (x1 - x0 || 1), (tall - 2 * edge) / (y1 - y0 || 1));
        // The places in the middle, and nothing beyond the picture's own edge but the room that a mark needs there.
        const put = (size, whole, from, to) => {
          const least = Math.min(size - whole * scale, size - edge - to * scale), most = Math.max(0, edge - from * scale);
          return size >= whole * scale ? (size - whole * scale) / 2 : Math.min(most, Math.max(least, size / 2 - ((from + to) / 2) * scale));
        };
        const part = build("span", "screen-piece"), shown = image.cloneNode(), left = put(room, wide, x0, x1), top = put(tall, high, y0, y1);
        shown.alt = "";
        Object.assign(part.style, { width: `${room}px`, height: `${tall}px` });
        Object.assign(shown.style, { width: `${wide * scale}px`, left: `${left}px`, top: `${top}px` });
        part.append(shown, ...there.map((place) => aim(place, `${left + (place.x + 0.5) * scale}px`, `${top + (place.y + 0.5) * scale}px`)));
        return part;
      }
      function draw() {
        const there = places.filter(({ x, y }) => x < image.naturalWidth && y < image.naturalHeight);
        if (!there.length) return;
        box.hidden = false;
        // In a low window, and above many lines, it leaves the room to them and to the buttons.
        const room = box.clientWidth, tall = Math.max(90, Math.min(150, innerHeight * 0.15 - 12 * (call.args.steps.length - 1)));
        const together = ["x", "y"].every((side, at) => reach(there, side)[1] - reach(there, side)[0] <= [room, tall][at] - 2 * edge);
        const groups = together || there.length > 4 ? [there] : there.map((place) => [place]), width = (room - 6 * (groups.length - 1)) / groups.length;
        box.replaceChildren(...groups.map((group) => piece(group, width, tall)));
      }
      image.addEventListener("load", () => {
        draw();
        let width = box.clientWidth;
        new ResizeObserver(() => box.clientWidth !== width && ((width = box.clientWidth), draw())).observe(box);
      }, { once: true });
      rpc("tool_media", { id, media_id: seen.media.at(-1).id }).then((source) => (image.src = source)).catch(() => {});
      return box;
    }

    function toolBody(view, block) {
      view.whole = block;
      const fingerprint = JSON.stringify([
        block.args,
        block.result,
        block.output,
        block.media,
      ]);
      if (view.resultKey !== fingerprint) {
        view.resultKey = fingerprint;
        view.loaded =
          block.output?.preview_chars ||
          Math.min(4000, codepoints(block.result).length);
        view.text = block.output ? block.result : codepoints(block.result).slice(0, 4000).join("");
        const signs = (node) => SecretsPage.signs(node, icon, t("secretShow"), view.context);
        view.body.replaceChildren();
        const argumentLabel = build("small", "", escape(t("args")));
        const argumentsText = JSON.stringify(block.args || {}, null, 2);
        const argumentPre = build("pre", "tool-arguments");
        argumentPre.textContent = argumentsText.slice(0, 4000);
        signs(argumentPre);
        view.body.append(argumentLabel, argumentPre);
        if (argumentsText.length > 4000) {
          const expandArgs = build("button", "tool-more");
          expandArgs.type = "button";
          expandArgs.textContent = `${t("showMore")} · ${size(new TextEncoder().encode(argumentsText.slice(4000)).length)}`;
          expandArgs.addEventListener("click", () => {
            argumentPre.textContent = argumentsText;
            signs(argumentPre);
            expandArgs.remove();
          });
          view.body.append(expandArgs);
        }
        if (block.result || block.output) {
          const label = build("small", "", escape(t("result")));
          view.pre = build("pre", "tool-result");
          view.pre.textContent = view.text;
          signs(view.pre);
          view.more = build("button", "tool-more");
          view.more.type = "button";
          view.more.addEventListener("click", () => moreOutput(view));
          view.body.append(label, view.pre, view.more);
          updateMore(view);
        }
        // A session the agent started opens from its call.
        const started = block.name === "start_session" && /\(id: ([0-9a-f]{32})\)/.exec(block.result || "");
        if (started) {
          const open = build("button", "btn tool-open-session", `${icon("chat")}${escape(t("openSession"))}`);
          open.type = "button";
          open.dataset.action = "session";
          open.dataset.id = started[1];
          view.body.append(open);
        }
        for (const descriptor of block.media || [])
          view.body.append(picture(view.context, descriptor, view.media, `${icon("image")} ${size(descriptor.bytes)}`));
      }
    }
    function updateMore(view, remaining) {
      const total =
        view.whole.output?.chars ?? codepoints(view.whole.result).length;
      const count =
        remaining?.remaining_chars ?? Math.max(0, total - view.loaded);
      view.more.hidden = count <= 0;
      const bytes =
        remaining?.remaining_bytes ??
        Math.max(
          0,
          (view.whole.output?.bytes ||
            view.whole.result_bytes ||
            new TextEncoder().encode(view.whole.result || "").length) -
            new TextEncoder().encode(view.text).length,
        );
      view.more.textContent = `${t("showMore")} · ${number(count)} ${t("characters")} · ${size(bytes)}`;
    }
    async function moreOutput(view) {
      if (view.more.disabled) return;
      view.more.disabled = true;
      try {
        let page;
        if (view.whole.output)
          page = await rpc("tool_output", {
            id: view.context,
            output_id: view.whole.output.id,
            offset: view.loaded,
            path: view.whole.args?.path || view.whole.args?.file_path || "",
          });
        else {
          const all = codepoints(view.whole.result);
          page = {
            text: all.slice(view.loaded, view.loaded + 24000).join(""),
            next_offset: Math.min(all.length, view.loaded + 24000),
          };
        }
        view.text += page.text;
        view.loaded = page.next_offset;
        const more = document.createDocumentFragment();
        more.append(page.text);
        SecretsPage.signs(more, icon, t("secretShow"), view.context);
        view.pre.append(more);
        updateMore(view, page);
      } catch (exc) {
        error(exc);
      } finally {
        view.more.disabled = false;
      }
    }

    /* act: a button the notice has, [action, label]. */
    function updateBlock(node, block, context, streaming = false, act = null) {
      const view = node._view;
      view.block = block;
      if (block.type === "tool") {
        if (view.renderedBlock === block && view.context === context && view.language === document.documentElement.lang) return;
        view.renderedBlock = block;
        view.language = document.documentElement.lang;
        view.context = context;
        const description = block.name === "compact_context" ? compactDescription(block.args || {}) :
          block.name === "subagent_setup" ? setupDescription(block.args || {}) :
          block.name === "subagent_question" ? questionDescription(block.args || {}) :
          block.args?.path ||
          block.args?.file_path ||
          block.args?.cmd_command ||
          block.args?.command ||
          block.args?.url ||
          block.args?.query ||
          block.args?.title ||
          "";
        const status =
          block.state === "running"
            ? "working"
            : block.state === "error"
              ? "error"
              : block.state === "interrupted"
                ? "interrupted"
                : "done";
        // A command the agent said a few words about ("Dev server for the site"): those words
        // name the row, the command stays beside them.
        const purpose = commandPurpose(block);
        const name = purpose
          ? `<span class="tool-name tool-purpose" title="${escape(toolTitle(block.name))}">${escape(purpose)}</span>`
          : `<span class="tool-name">${escape(toolTitle(block.name))}</span>`;
        markup(
          view.summary,
          `${icon(toolIcon(block.name))}${name}<span class="tool-description">${escape(typeof description === "string" ? description : JSON.stringify(description))}</span>${timeMarkup(block.started, block.state === "running" ? 0 : block.ended)}<span class="tool-state ${escape(block.state)}">${block.state === "running" && document.documentElement.hasAttribute("data-anim-tool") ? '<span class="spinner" data-anim="tool"></span>' : ""}${escape(t(status))}</span>`,
        );
        options.tick?.(view.summary);
        if (node.open) fillStep(view);
      } else if (block.type === "thinking" || block.type === "cut") {
        const title = node.querySelector("summary span"), name = t(block.type === "cut" ? "cutAnswer" : "thinking");
        if (title.textContent !== name)
          title.textContent = name;
        if (node.open) fillStep(view);
      } else if (block.type === "content") {
        if (
          view.text !== block.text ||
          view.streaming !== streaming ||
          view.language !== document.documentElement.lang ||
          view.markdownKey !== (options.markdownKey ? options.markdownKey() : "")
        ) {
          if (selected && node.contains(selected)) {
            putOff = true;
            options.defer?.();
            return;
          }
          if (streaming) renderStream(node, view, block.text);
          else {
            view.stream = null;
            markup(node, markdown(block.text));
            enhanceCode(node);
            for (const copy of node.querySelectorAll(".code-copy")) {
              copy.title = t("copyCode");
              copy.setAttribute("aria-label", copy.title);
            }
            for (const wrap of node.querySelectorAll("[data-preview]"))
              setRender(wrap, wrap.querySelector("pre").hidden);
          }
          // Images and clips the answer names: the app shows each where it stands.
          options.media?.(node, context);
          view.text = block.text;
          view.streaming = streaming;
          view.language = document.documentElement.lang;
          // How the Markdown is drawn (file paths as links, Settings -> Appearance).
          view.markdownKey = options.markdownKey ? options.markdownKey() : "";
        }
      } else if (block.type === "check") {
        // A project's check that ran when the turn ended: what ran, how it went, what was done.
        markup(node, options.check ? options.check(block) : escape(block.text || ""));
      } else if (stands(block) && options.refusals) {
        // What a security program did not let through, with what the user may do about it.
        markup(node, options.refusals(block, context) ?? escape(block.text || ""));
      } else {
        let label = block.key ? t(block.key) : Way.text(block.text || "");
        // Numbers the words take: how long a waiting request waits, which try it is.
        if (block.params?.until_at && options.moment) label = label.replaceAll("{until}", options.moment(block.params.until_at));
        if (block.key) for (const [name, value] of Object.entries(block.params || {})) label = label.replaceAll(`{${name}}`, typeof value === "number" && value >= 10000 && options.number ? options.number(value) : String(value));
        const text = label + (block.key && block.detail ? " — " + Way.apart(block.detail) : "");
        node.classList.toggle("with-act", !!act);
        if (/^lock[A-Z]|^secrets[A-Z]/.test(block.key || "")) {
          // About a closed file or a hidden secret (Settings -> Locks): the same sign as in the panels.
          node.classList.add("lock-notice");
          markup(node, `${icon(block.key === "secretsMissing" ? "alert" : /^s/.test(block.key) ? "key" : "lock")}<span>${escape(text)}</span>`);
        } else if (act) markup(node, `<span>${escape(text)}</span> <button class="btn small" data-action="${act[0]}"${act[2] ? ` data-tab="${act[2]}"` : ""}>${escape(t(act[1]))}</button>`);
        else if (node.textContent !== text || node.firstElementChild) {
          node.textContent = text;
          node._markup = null;
        }
      }
    }

    /* How a group's calls went: a check when they all went through; when some failed or were
       stopped, how many went through and how many did not, side by side ("✓ 28 ⚠ 1": one failed
       call of 29 is not a failed group); the warning, or the stop, alone when none went through.
       check: false leaves a lone check out (a folded log says nothing when all went well). */
    function outcome(states, check = true) {
      const total = states.length, failed = states.filter((state) => state === "error").length;
      const stopped = states.filter((state) => state === "interrupted").length;
      if (total && failed === total) return `<span class="sequence-failed" title="${escape(t("toolGroupAllFailed"))}">${icon("alert")}</span>`;
      if (total && stopped === total) return `<span class="sequence-stopped" title="${escape(t("toolGroupStopped"))}">${icon("stop")}</span>`;
      const count = (kind, number, key, glyph) => number
        ? `<span class="sequence-partial ${kind}" title="${escape(t(key).replace("{count}", number).replace("{total}", total))}">${icon(glyph)}${number}</span>` : "";
      if (!failed && !stopped) return check ? icon("check") : "";
      return count("ok", total - failed - stopped, "toolGroupSomeOk", "check") +
        count("failed", failed, "toolGroupSomeFailed", "alert") + count("stopped", stopped, "toolGroupSomeStopped", "stop");
    }

    /* Steps the app adds itself are named in the reader's language; tools keep their names. */
    function toolTitle(name) {
      const title = t("tool_" + name);
      return title === "tool_" + name ? name : title;
    }
    function compactDescription(args) {
      const number = (value) => Number(value || 0).toLocaleString(document.documentElement.lang || "en");
      const how = t(args.trigger === "manual" ? "compactManual" : "compactAuto");
      return args.before ? `${how} · ${Way.ltr(number(args.before) + (args.limit ? " / " + number(args.limit) : ""))}` : how;
    }
    /* What a subagent was given: its model, tools, whether it knows the skills, and its limits. */
    function setupDescription(args) {
      const number = (value) => Number(value || 0).toLocaleString(document.documentElement.lang || "en");
      return Way.dots(args.model,
        options.plural("toolsAvailable", Number(args.tools || 0)),
        t(args.skills ? "setupSkillsYes" : "setupSkillsNo"),
        `${t("setupTurns")}: ${Number(args.turns) ? number(args.turns) : "∞"}`,
        args.context ? `${t("setupContext")}: ${number(args.context)}` : "");
    }
    /* A subagent's question or approval and who settled it. */
    function questionDescription(args) {
      const kind = t(args.kind === "approval" ? "parentApproval" : "parentQuestion");
      return Way.dots(args.agent, kind, t("parentOutcome_" + (args.outcome || "answered")));
    }

    function toolCount(count) {
      return options.plural("toolCalls", count);
    }

    function groups(blocks) {
      const result = [];
      let sequence = null;
      blocks.forEach((block, index) => {
        if (block.type === "content" && !String(block.text || "").trim())
          return;
        if (block.talk && options.talk) {
          // Written to another chat: calls that follow each other are one talk.
          sequence = null;
          const last = result.at(-1);
          if (last?.type === "talk" && last.blocks[0].block.talk.chat === block.talk.chat) last.blocks.push({ block, index });
          else result.push({ key: `talk-${index}`, type: "talk", blocks: [{ block, index }] });
        } else if (["tool", "thinking", "cut"].includes(block.type)) {
          if (!sequence) {
            sequence = {
              key: `sequence-${index}`,
              type: "sequence",
              blocks: [],
            };
            result.push(sequence);
          }
          sequence.blocks.push({ block, index });
        } else {
          sequence = null;
          result.push({
            key: `block-${index}`,
            type: block.type,
            block,
            index,
          });
        }
      });
      return result;
    }

    function renderActions(view, message, context) {
      const user = message.role !== "assistant";
      view.actions.hidden = !user && !message.complete;
      const actions = [["copy-message", "copy", user ? "copyMessage" : "copyResponse"]];
      // A new chat from here: an answer once it is complete, or one of the user's own messages.
      if (context.forkable && message.role !== "steering" && (user || message.complete))
        actions.push(["message-fork", "git-branch", "forkChat"]);
      // What this turn changed with the file tools, and putting it back.
      if (!user && message.complete && !message.reverted && (message.turn_files?.length || message.turn_beyond?.some((row) => ["lost", "history"].includes(row.why))))
        actions.push(["turn-files", "diff", "turnFiles"]);
      // A bookmark to find the message again (the list is in "Bookmarks").
      if (context.bookmarks && (user || message.complete))
        actions.push(["message-bookmark", "bookmark", message.bookmark ? "bookmarkRemove" : "bookmarkAdd"]);
      // Kept word for word whenever the context is compacted: the summary carries it as it is.
      if (context.bookmarks && message.role !== "steering" && (user || message.complete))
        actions.push(["message-pin", "pin", message.pinned ? "pinRemove" : "pinAdd"]);
      // Read aloud (Settings -> Voice input); pressed again while it reads, it stops.
      if (context.speech && !user && message.complete)
        actions.push(["message-speak", context.speaking === message.id ? "stop" : "volume",
          context.speaking === message.id ? "speechStop" : "speechRead"]);
      // The last answer, written again (Settings -> Appearance keeps the earlier ones as variants).
      if (!user && message.complete && context.editable && context.regenerate && context.continuation === message.id)
        actions.push(["message-regenerate", "refresh", "regenerate"]);
      if (context.editable && message.role !== "steering")
        actions.push(["message-edit", "edit", "messageEdit"], ["message-delete", "trash", "deleteMessage"]);
      const resume = context.editable && context.continuation === message.id &&
        (message.interrupted || message.cancelled || message.ended_as === "length") && message.ended_as !== "too_long";
      markup(view.actions, actions.map(([action, ic, label]) =>
        `<button class="icon-button small${(action === "message-bookmark" && message.bookmark) || (action === "message-pin" && message.pinned) ? " on" : ""}" data-action="${action}" data-id="${escape(message.id)}" title="${escape(t(label))}" aria-label="${escape(t(label))}">${icon(ic)}</button>`).join("") +
        // When the answer was finished, where its reader is: at its end.
        ((when) => (when ? `<time class="answer-ended">${escape(when)}</time>` : ""))(!user && message.complete && options.endTime ? options.endTime(message) : "") +
        (resume ? `<button class="btn continue-button" data-action="continue-reply">${icon("arrow-right")}${escape(t("continueReply"))}</button>` : ""));
    }

    /* A closed group holds nothing the reader can see, so its rows are built on first open. */
    function fillSequence(node) {
      const pending = node._pending;
      if (!pending || !node.open) return;
      const { group, message, context } = pending;
      const children = [];
      for (const { block, index } of group.blocks) {
        let child = node._items.get(index);
        if (!child || child._view.block.type !== block.type) {
          child = blockNode(block, message, index, context);
          node._items.set(index, child);
        }
        updateBlock(child, block, context.id);
        children.push(child);
      }
      reconcile(node.lastElementChild, children);
      node._pending = null;
    }

    /* A retry still to come can be called off where it is told of; a chat too long for its model is
       compacted there; a server that did not start is one step from its settings. */
    function noticeAct(message, block, context) {
      if (block.key === "mcpServerFailed") return ["settings", "mcpSetUp", "mcp"];
      if (block.type === "error" && /^model[A-Z]/.test(block.key || "")) return ["settings", "openConnection", "provider"];
      const newest = () => message.blocks.findLast((row) => row.key === block.key) === block;
      if (block.key === "retryScheduled" && context.retry === message.id && newest()) return ["retry-cancel", "retryCancel"];
      if (block.key === "contextTooLong" && context.editable && context.continuation === message.id && newest()) return ["compact-chat", "paletteCompact"];
      return null;
    }

    function groupNode(view, group, message, context, grouped) {
      let node = view.groups.get(group.key);
      // The same steps, shown the same way as they were drawn: nothing to work out.
      const drawn = [view.display, message.complete, group === grouped.at(-1), ...(group.blocks || [group]).map((item) => item.block)];
      // (A notice may offer what depends on the notices after it.)
      if (node?._drawn?.length === drawn.length && group.type !== "notice" && node._drawn.every((value, index) => value === drawn[index])) return node;
      if (group.type === "talk") {
        if (!node) view.groups.set(group.key, (node = build("section", "talk-card")));
        options.talk.card(node, group.blocks.map((item) => item.block));
      } else if (group.type === "sequence") {
        if (!node) {
          node = build("details", "tool-sequence");
          node.dataset.sequence = message.id + "-" + group.key;
          const summary = build("summary", "sequence-summary");
          const body = build("div", "sequence-body");
          node.append(summary, body);
          node._items = new Map();
          node.addEventListener("toggle", () => fillSequence(node));
          foldable(node);
          view.groups.set(group.key, node);
        }
        const tools = group.blocks.filter(
          (item) => item.block.type === "tool",
        );
        const running =
          tools.some((item) => item.block.state === "running") ||
          (!message.complete && group === grouped.at(-1));
        const latest = tools.at(-1)?.block, calls = tools.filter((item) => isCall(item.block)).length;
        // From its first call to the end of its last.
        const timed = tools.map((item) => item.block).filter((block) => block.started);
        const ended = timed.length && timed.every((block) => block.ended) ? Math.max(...timed.map((block) => block.ended)) : 0;
        const times = timed.length ? timeMarkup(Math.min(...timed.map((block) => block.started)), ended) : "";
        markup(
          node.firstElementChild,
          `<span class="sequence-icons">${(tools.length ? tools.slice(0, 3).map((item) => icon(toolIcon(item.block.name))) : [icon("activity")]).join("")}</span><span class="sequence-label">${escape(calls ? toolCount(calls) : latest ? toolTitle(latest.name) : t(group.blocks.every((item) => item.block.type === "cut") ? "cutAnswer" : "thinking"))}</span>${calls ? `<span class="sequence-latest">${escape(toolTitle(latest.name))}</span>` : ""}${times}<span class="sequence-status">${running ? `<span class="spinner" data-anim="${tools.some((item) => item.block.state === "running") ? "tool" : "thinking"}"></span>`
            // Finished: how its calls went (all through, some failed or stopped, or none through).
            : outcome(states(tools))}</span>${icon("chevron-down")}`,
        );
        options.tick?.(node.firstElementChild);
        node._pending = { group, message, context };
        fillSequence(node);
      } else {
        if (!node || node._view.block.type !== group.block.type) {
          node = blockNode(group.block, message, group.index, context);
          view.groups.set(group.key, node);
        }
        updateBlock(node, group.block, context.id, !message.complete, noticeAct(message, group.block, context));
      }
      node._drawn = drawn;
      return node;
    }

    /* A researched answer ends with its pages, one line per [n] with an address ("[1] Title — URL",
       "2. [Title](URL)"); the numbers in its text become links to them. The last line of a number
       wins, as the list comes at the end. */
    const SOURCE_LINE = /^\s*(?:[-*+]\s+)?(?:\[(\d{1,3})\]:?|(\d{1,3})[.)])\s+(.*)$/;
    const CITED = /\[(\d{1,3}(?:\s*[,;]\s*\d{1,3})*)\]/g;
    function sourcePages(message) {
      const pages = new Map();
      for (const block of message.blocks || []) {
        if (block.type !== "content") continue;
        for (const line of String(block.text || "").split("\n")) {
          const row = SOURCE_LINE.exec(line);
          const found = row && /https?:\/\/[^\s<>()[\]]+/.exec(row[3]);
          if (!found) continue;
          const url = found[0].replace(/[.,;:!?'"]+$/, "");
          let host = "";
          try { host = new URL(url).hostname; } catch { continue; }
          const title = row[3].replace(/\[([^\]]*)\]\([^)]*\)/g, "$1").replace(found[0], "").replace(/[<>*_`]/g, "")
            .replace(/^[\s—–:|-]+|[\s—–:|,.-]+$/g, "").trim();
          pages.set(Number(row[1] || row[2]), { url, label: title && title !== url ? `${title} — ${host}` : host });
        }
      }
      return pages;
    }

    function linkSources(root, message) {
      const pages = sourcePages(message);
      if (!pages.size) return;
      for (const box of root.querySelectorAll(".markdown")) {
        const walker = document.createTreeWalker(box, NodeFilter.SHOW_TEXT, {
          acceptNode: (node) => (node.parentElement.closest("code, pre, a, button, .source-ref") || !node.nodeValue.includes("[")
            ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT) });
        const nodes = [];
        while (walker.nextNode()) nodes.push(walker.currentNode);
        for (const node of nodes) {
          const text = node.nodeValue;
          const parts = document.createDocumentFragment();
          let last = 0;
          for (const match of text.matchAll(CITED)) {
            const numbers = match[1].split(/[,;]/).map((part) => Number(part.trim()));
            if (!numbers.every((number) => pages.has(number))) continue;
            parts.append(text.slice(last, match.index));
            for (const number of numbers) {
              const mark = document.createElement("a");
              mark.className = "source-ref";
              mark.href = pages.get(number).url;
              mark.title = pages.get(number).label;
              mark.textContent = String(number);
              parts.append(mark);
            }
            last = match.index + match[0].length;
          }
          if (!last) continue;
          parts.append(text.slice(last));
          node.replaceWith(parts);
        }
      }
    }

    /* A notice the user may have to act on: it is not folded away with the work, wherever it came. */
    const stands = (block) => block?.key === "programRefused" && !!block.params?.rows?.length;
    const stays = (group) => group.type === "talk" || stands(group.block);

    /* A finished answer leads with its result. Text, thinking and tool calls that came before
       the final text fold into one row and are built only when opened. */
    function workSplit(message, grouped) {
      if (!message.complete || message.interrupted || message.cancelled) return 0;
      let split = grouped.length;
      // The result is the answer's last text, with the check that ran on it and the notes the app
      // put after it (words of a foreign script taken out, a message that came too late for the turn).
      while (split > 0 && ["content", "check", "notice"].includes(grouped[split - 1].type)) split--;
      if (!grouped.slice(split).some((group) => group.type === "content" || group.type === "check")) return 0;
      return grouped.slice(0, split).some((group) => group.type === "sequence") ? split : 0;
    }

    function fillWork(work) {
      if (!work.open || !work._pending) return;
      reconcile(work.lastElementChild, work._pending());
      work._pending = null;
    }

    function updateArticle(article, message, context) {
      const view = article._view;
      if (message.role !== "assistant") {
        // Sent by the app itself (a background command ended), not typed by the user.
        article.classList.toggle("automatic", !!message.automatic);
        article.classList.toggle("advised", !!(message.advice || message.chat));
        if (message.chat && options.talk) {
          // Of another chat's agent (Settings -> Agent): its card, nothing of the user's to change.
          const drawn = JSON.stringify([message.chat, message.pending, options.timeKey?.()]);
          if (view.advice !== drawn) options.talk.message(view.textNode, message);
          view.advice = drawn;
          view.time.hidden = view.actions.hidden = view.waitActions.hidden = true;
          return;
        }
        if (message.advice && options.advice) {
          // Of a stronger model (Settings -> Other models): a folded row, nothing of the user's to change.
          const drawn = JSON.stringify([message.advice, message.pending, options.timeKey?.()]);
          if (view.advice !== drawn) options.advice(view.textNode, message);
          view.advice = drawn;
          view.time.hidden = view.actions.hidden = view.waitActions.hidden = true;
          return;
        }
        article.classList.toggle("undelivered", !!message.left);
        const when = options.time ? options.time(message) : "";
        if (view.time.textContent !== when) view.time.textContent = when;
        view.time.hidden = !when;
        if (view.text !== message.text || view.automatic !== !!message.automatic || view.scheduled !== (message.scheduled || "") ||
            view.pending !== !!message.pending || view.left !== !!message.left) {
          view.text = message.text;
          view.automatic = !!message.automatic;
          view.scheduled = message.scheduled || "";
          view.pending = !!message.pending;
          view.left = !!message.left;
          const pieces = message.automatic ? null : options.code?.(message.text); // the code in the user's own words stands in blocks
          if (pieces) view.textNode.replaceChildren(...pieces);
          else view.textNode.textContent = message.text || "";
          view.textNode.classList.toggle("has-code", !!pieces);
          // /goal: the goal set, and each turn the app starts toward it.
          if (message.goal) view.textNode.prepend(build("small", "automatic-label goal-label", escape(t(message.automatic ? "goalContinueLabel" : "goalSetLabel"))));
          // A project's check failed: what it printed went to the agent to fix.
          else if (message.check) view.textNode.prepend(build("small", "automatic-label check-label", escape(t("checkFixLabel"))));
          // The app's record says that the agent's edits were not checked: the agent was told.
          else if (message.facts) view.textNode.prepend(build("small", "automatic-label check-label", escape(t("factsAskLabel"))));
          else if (message.automatic) view.textNode.prepend(build("small", "automatic-label", escape(t("automaticMessage"))));
          // New words for an older request, or that it is to go (layers.js).
          else if (message.layer && options.layers) view.textNode.prepend(build("div", "layer-label", options.layers.label(message)));
          // Started by a scheduled task (Settings -> Schedule), not typed just now.
          else if (message.scheduled)
            view.textNode.prepend(build("small", "automatic-label scheduled-label", escape(t("scheduledMessage").replace("{name}", message.scheduled))));
          // Not with the agent yet: it waits for the agent's current step to end (context.agent:
          // written to a subagent, in its own transcript).
          if (message.role === "steering" && message.pending)
            view.textNode.prepend(build("small", "automatic-label pending-label", escape(t(context.agent ? "subagentMessagePending" : "steeringPending"))));
          // Written to a subagent whose run ended before it could read it.
          else if (message.role === "steering" && message.left)
            view.textNode.prepend(build("small", "automatic-label pending-label left-label", escape(t("subagentMessageLeft"))));
        }
        markup(
          view.attachments,
          (message.attachments || [])
            .map(
              (file) =>
                `<span class="attachment-chip">${icon("files")}${escape(file.path)}</span>`,
            )
            .join("") +
            (message.images || [])
              .filter((image) => image.thumb)
              .map((image) => `<img class="message-image" src="${escape(image.thumb)}" alt="${escape(image.name)}" title="${escape(image.name)}">`)
              .join("") + (options.points ? options.points.inMessage(message) : ""),
        );
        // Still waiting for the agent's step to end: taken back into the field (with what was
        // attached to it), or sent in at once. In the open, not among the icons shown on pointing.
        // A message to a subagent waits for its step in any case, so it is only taken back; one its
        // run left behind goes back into the field while the subagent works again.
        const waits = message.role === "steering" && (message.pending || (message.left && context.agent && context.writable));
        const offered = context.agent ? [["subagent-steering-take", "arrow-left", "steeringTakeShort", "steeringTake"]]
          : [["steering-take", "arrow-left", "steeringTakeShort", "steeringTake"], ["steering-now", "zap", "steeringNowShort", "steeringNow"]];
        markup(view.waitActions, !waits ? "" : offered
          .map(([action, ic, label, help]) =>
            `<button class="btn" type="button" data-action="${action}" data-id="${escape(message.id)}"${context.agent ? ` data-agent="${escape(context.agent)}"` : ""} title="${escape(t(help))}">${icon(ic)}${escape(t(label))}</button>`).join(""));
        view.waitActions.hidden = !waits;
        renderActions(view, message, context);
        return;
      }
      markup(
        view.label,
        `${icon("spark")}<span>${escape(context.name || "Workroom Agent")}</span>${message.cancelled ? `<small>${escape(t("interrupted"))}</small>`
          // Cut off without a stop by the user (the engine went away): said too, with no error block.
          : message.interrupted && message.complete !== false ? `<small class="cut-off">${escape(t("answerCutOff"))}</small>` : ""}` +
          ((when) => (when ? `<small class="message-time">${escape(when)}</small>` : ""))(options.time ? options.time(message, true) : "") +
          // The app's own additions to the answer's line (already escaped): its cache, its variants.
          (options.labelExtra ? options.labelExtra(message, context) : ""),
      );
      const told = !!(message.complete && message.facts && options.facts && options.facts.on());
      // The line of facts says that the answer was cut off: not twice.
      const grouped = groups(message.blocks || []).filter((group) => !(told && message.facts.state === "cut" && group.block?.key === "answerCut"));
      const split = workSplit(message, grouped);
      const nodes = [];
      if (split) {
        let work = view.work;
        if (!work) {
          work = build("details", "work-group");
          work.append(build("summary", "work-summary"), build("div", "work-body"));
          work.addEventListener("toggle", () => fillWork(work));
          foldable(work);
          view.work = work;
        }
        const early = grouped.slice(0, split).filter((group) => !stays(group));
        const steps = early.flatMap((group) => (group.type === "sequence" ? group.blocks.filter((item) => item.block.type === "tool") : []));
        const calls = steps.filter((item) => isCall(item.block)).length, language = document.documentElement.lang;
        const parts = [t("workLog")];
        if (message.elapsed && options.duration) parts.push(options.duration(message.elapsed));
        if (steps.some((item) => item.block.name === "planning")) parts.push(language === "de" ? toolTitle("planning") : toolTitle("planning").toLocaleLowerCase(language));
        if (calls) parts.push(toolCount(calls));
        // Folded, it still says when a call failed or was stopped (as the open groups do).
        const trouble = states(steps).some((state) => state === "error" || state === "interrupted") ? outcome(states(steps), false) : "";
        markup(work.firstElementChild, `${icon("activity")}<span class="work-label">${escape(parts.join(" · "))}</span>${trouble}${icon("chevron-down")}`);
        work._pending = () => early.map((group) => groupNode(view, group, message, context, grouped));
        fillWork(work);
        nodes.push(work);
        for (const group of grouped.slice(0, split)) if (stays(group)) nodes.push(groupNode(view, group, message, context, grouped));
      }
      for (const group of grouped.slice(split))
        nodes.push(groupNode(view, group, message, context, grouped));
      const screen = lastScreen(message);
      if (screen) {
        if (view.screen?.shown !== screen.picture.id) {
          const figure = picture(context.id, screen.picture, view.screens ||= new Map(), `${icon("monitor")}<bdi>${escape(screen.device)}</bdi>`);
          figure.classList.add("device-screen");
          const frame = build("span", "screen-view"), image = figure.querySelector("img");
          image.replaceWith(frame);
          frame.append(image);
          view.screen = { shown: screen.picture.id, figure };
        }
        aimed(view.screen.figure, screen.aims);
        nodes.push(view.screen.figure);
      }
      // The library's passages the answer cites: listed under it, and marked in its text.
      const cited = message.complete && message.sources?.length && options.sources ? options.sources(message) : "";
      if (cited) {
        view.sources ||= build("div", "answer-sources");
        markup(view.sources, cited);
        nodes.push(view.sources);
      }
      // The watchers the agent set up in this answer, each drawn as it is now.
      const watched = message.watchers?.length && options.watchers ? options.watchers(message) : "";
      if (watched) {
        view.watchers ||= build("div", "answer-watchers");
        markup(view.watchers, watched);
        nodes.push(view.watchers);
      }
      // What the turn really did, by the app's own record (Settings -> Agent).
      if (told) {
        view.facts ||= build("div", "turn-facts");
        options.facts.draw(view.facts, message, !!context.editable && context.continuation === message.id);
        nodes.push(view.facts);
      }
      // The request this answer ends, with the eye that takes its lines out of the project (layers.js).
      const layer = message.complete && options.layers ? options.layers.card(message, context.id) : "";
      if (layer) {
        view.layer ||= build("div", "answer-layer");
        markup(view.layer, layer);
        nodes.push(view.layer);
      }
      // The places of a page the user marked, before the turn and after it (points.js).
      if (message.points_after?.length && options.points) {
        view.points ||= build("section", "points-after");
        markup(view.points, options.points.after(message));
        nodes.push(view.points);
      }
      // The notes the answer drew on (memory.js).
      if (message.complete && message.memory?.length && options.memory?.on()) {
        view.memory ||= build("div", "answer-memory");
        options.memory.draw(view.memory, message, context.id);
        nodes.push(view.memory);
      }
      reconcile(view.content, nodes);
      if (cited && options.cite) options.cite(view.content, message);
      else if (message.complete) linkSources(view.content, message);
      renderActions(view, message, context);
    }

    let putOff = false; // a block with selected text in it was left as it is, for now
    let selected = null; // where the selected text begins, when there is any
    function lookAtSelection() {
      const selection = window.getSelection();
      selected = selection && !selection.isCollapsed ? selection.anchorNode : null;
    }

    /* A long chat is drawn from its end: its last messages at once, the others when they come near the
       view (the browser says so) or when there is time. Until then a message stands in the page empty,
       about as high as it will be; out of the view the browser lays none out (styles.css). */
    const AT_ONCE = 16;
    const lists = new WeakMap(); // container -> { shown: what it was last drawn for, late: articles without their words yet, timer }
    const waiting = new Set(); // the lists that have such articles
    function listOf(container) {
      let list = lists.get(container);
      if (!list) {
        lists.set(container, list = { shown: null, late: [], timer: 0 });
        container.addEventListener("contentvisibilityautostatechange", (event) => {
          const article = event.target;
          if (!article._view) return;
          article._far = event.skipped;
          if (!article._due || article._far) return;
          lookAtSelection();
          draw(article);
        }, true);
      }
      return list;
    }
    function draw(article) {
      const { _due: due, _view: view } = article;
      if (!due) return;
      article._due = null;
      article._late = false;
      article.classList.toggle("bookmarked", !!due.message.bookmark);
      article.classList.toggle("pinned", !!due.message.pinned);
      putOff = false;
      view.display = due.display;
      updateArticle(article, due.message, due.context);
      article._message = putOff ? null : due.message; // null: drawn again next time
      article._display = due.display;
      if (!putOff) return;
      for (const node of view.groups.values()) node._drawn = null;
      due.list.shown = null;
    }
    function drawLate(list, until = Infinity) {
      lookAtSelection();
      while (list.late.length && performance.now() < until) draw(list.late.pop());
      if (!list.late.length) waiting.delete(list);
    }
    function drawSoon(list) {
      if (!list.late.length) return;
      waiting.add(list);
      if (list.timer) return;
      list.timer = requestIdleCallback((time) => {
        list.timer = 0;
        drawLate(list, performance.now() + (time.didTimeout ? 6 : Math.min(12, time.timeRemaining())));
        drawSoon(list);
      }, { timeout: 400 });
    }
    // Find in page, "select all" and copying need every word there is.
    window.addEventListener("keydown", (event) => {
      if (waiting.size && (event.ctrlKey || event.metaKey || event.key === "F3")) for (const list of waiting) drawLate(list);
    }, true);

    /* About how high a message will be inside its padding, for the scrollbar: by its lines, as styles.css draws
       them in the usual width. A few per cent off, as measured; the real height takes its place once it was seen. */
    function guess(message) {
      const rows = (line, width) => Math.max(1, Math.ceil(line.length / width));
      if (message.role !== "assistant")
        return Math.round(20 + CodeText.split(message.text).reduce((sum, part) => sum + (part.fence ? CodeBlocks.high(part.code.split("\n").length)
          : part.words.trim() ? part.words.replace(/^\n+|\n+$/g, "").split("\n").reduce((high, line) => high + 22.1 * rows(line, 101), 0) : 0), 0) +
          (message.attachments?.length ? 34 : 0) + (message.images?.length ? 180 : 0) + 26 * (message.points?.length || 0));
      const blocks = message.blocks || [];
      const work = blocks.findLastIndex((block) => !["content", "notice", "check"].includes(block.type));
      let height = 64 + (work >= 0 ? 41 : 0);
      for (const block of blocks.slice(message.complete ? work + 1 : 0)) {
        if (block.type !== "content") continue;
        let code = 0; // the lines of a piece of code so far, its fence counted
        for (const line of String(block.text || "").split("\n")) {
          const fence = /^\s*(```|~~~)/.test(line);
          if (code) {
            code++;
            if (fence) {
              height += 40 + 19.25 * (code - 2);
              code = 0;
            }
          } else if (fence) code = 1;
          else if (!line.trim()) height += 7; // between two paragraphs, or a paragraph and a list
          else if (/^#+ /.test(line)) height += 32;
          else if (/^\s*\|/.test(line)) height += /^[\s|:-]+$/.test(line) ? 8 : 39;
          else if (/^\s*([-*+]|\d+[.)]) /.test(line)) height += 6 + 23.4 * rows(line, 108);
          else if (/^(---+|\*\*\*+)\s*$/.test(line)) height += 40;
          else height += 7 + 23.4 * rows(line, 114);
        }
      }
      return Math.round(height);
    }

    /* A message about to be brought into view: it and those around it are drawn and have their real
       heights first, or it would move as they get them. */
    function whole(article) {
      const list = article.parentElement, rows = [...list.children], index = rows.indexOf(article);
      const around = rows.slice(Math.max(0, index - 8), index + 9).filter((one) => one._view && !one.classList.contains("whole"));
      lookAtSelection();
      for (const one of around) {
        draw(one);
        one._far = false;
        one.classList.add("whole");
      }
      setTimeout(() => {
        const last = new Set([...list.children].slice(-AT_ONCE));
        for (const one of around) if (!last.has(one)) one.classList.remove("whole");
      }, 1500);
    }

    function update(container, messages, context) {
      // Asked before anything is changed: afterwards the answer would need the whole chat laid out.
      lookAtSelection();
      let records = cache.get(container);
      if (!records) {
        records = new Map();
        cache.set(container, records);
      }
      const nodes = [], list = listOf(container);
      // The same for every message: worked out once, as a long chat has thousands of them.
      const common = [context.id, context.name, context.editable, context.forkable, context.bookmarks, !!context.speech,
        context.agent || "", !!context.writable, document.documentElement.lang, options.timeKey ? options.timeKey() : ""].join("|");
      // A piece of an answer changes the last message alone: those before it are as they were drawn.
      const marks = [common, context.continuation, context.speaking, context.retry].join("|"), shown = list.shown, end = messages.length - 1;
      if (shown?.marks === marks && shown.messages.length === messages.length && container.childElementCount === messages.length) {
        const article = records.get(messages[end]?.id);
        if (article && article._role === messages[end].role && !article._due && messages.every((message, index) => index === end || message === shown.messages[index])) {
          shown.messages = messages;
          article._due = { message: messages[end], context, display: article._display, list };
          draw(article);
          return;
        }
      }
      list.shown = { marks, messages };
      for (const [index, message] of messages.entries()) {
        let article = records.get(message.id);
        if (!article || article._role !== message.role) {
          article = build("article", "message " + message.role);
          article.dataset.message = message.id;
          article._role = message.role;
          article._view = { groups: new Map() };
          if (message.role === "assistant") {
            const label = build("div", "assistant-label");
            const content = build("div", "message-content");
            const actions = build("div", "message-actions");
            article.append(label, content, actions);
            Object.assign(article._view, { label, content, actions });
          } else {
            const textNode = build("span", "message-text");
            const attachments = build("div", "attachment-chips");
            const time = build("time", "message-time");
            const actions = build("div", "message-actions user-actions");
            const waitActions = build("div", "pending-actions");
            waitActions.hidden = true;
            article.append(textNode, attachments, waitActions, time, actions);
            Object.assign(article._view, { textNode, attachments, waitActions, time, actions });
          }
          records.set(message.id, article);
        }
        const display = common + (context.continuation === message.id ? "|last" : "") + (context.speaking === message.id ? "|read" : "") +
          (context.retry === message.id ? "|retry" : "");
        const last = index > end - AT_ONCE;
        article.classList.toggle("whole", last);
        if (article._message !== message || article._display !== display || (message.role === "assistant" && !message.complete)) {
          const later = !last && (article._far || !article._view.display);
          if (later && !article._view.display) article.style.setProperty("--guess", guess(message));
          article._due = { message, context, display, list };
          // Its words are for find in page too; the buttons around them wait until it comes near.
          if (later) article._late = article._message !== message;
          else draw(article);
        } else article._due = null;
        nodes.push(article);
      }
      list.late = nodes.filter((article) => article._late);
      drawSoon(list);
      reconcile(container, nodes);
      const live = new Set(messages.map((message) => message.id));
      for (const key of records.keys()) if (!live.has(key)) records.delete(key);
    }
    return { update, whole, closeUp, node: (container, id) => cache.get(container)?.get(id),
      toggleRender: (wrap) => setRender(wrap, !wrap.querySelector("pre").hidden) };
  }
  return { create, toolIcon, commandPurpose, isCall, markup, reconcile, stableBoundary };
})();
