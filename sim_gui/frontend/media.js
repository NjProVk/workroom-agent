/* Media in answers: an image, a GIF, a video or a sound that the agent names by a path or a web
   address, written as a Markdown image: ![what it shows](path). The page cannot read the disk and
   loads nothing from other sites, so the app gives each file out under a ticket (rpc media_open);
   a file on the web is fetched by the app, and only when the settings or a click allow it.
   Pointing at a picture shows a magnifier; a click opens it in the middle of the window, and a
   click there, on the picture or beside it, closes it again. */
window.ChatMedia = (function chatMedia() {
  "use strict";
  const ERRORS = new Set(["missing", "kind", "large", "remote", "private", "fetch"]);

  return { create(host) {
    const { state, rpc, t, escape, icon } = host;
    const known = new Map(); // chat + source -> what the app answered for it
    // A GIF plays in the chat unless the settings, or whoever wants nothing to move, say otherwise.
    const plays = () => state.settings.media_gif_autoplay !== false && !document.documentElement.dataset.motion;
    const asked = new Map(); // the same, while the answer is on its way
    let viewer = null;

    const remote = (source) => /^https?:\/\//i.test(source);
    const siteOf = (source) => { try { return new URL(source).host; } catch { return source; } };
    const short = (text) => (text.length > 70 ? "…" + text.slice(-68) : text);

    /* What an answer's Markdown leaves where an image stood (app.js, safeMarkdown). */
    function placeholder(source, words) {
      return `<span class="chat-media" data-src="${escape(source)}" data-alt="${escape(words || "")}"></span>`;
    }
    /* With media switched off the image is named, not drawn: a link, or a path to click. */
    function named(source, words) {
      return remote(source)
        ? `<a href="${escape(source)}">${escape(words || source)}</a>`
        : `${words ? escape(words) + ": " : ""}<code>${escape(source)}</code>`;
    }

    function note(node, kind, html) {
      node.dataset.state = kind;
      node.innerHTML = `<span class="chat-media-note ${kind}" title="${escape(node.dataset.src)}">${html}</span>`;
    }

    /* A file the app has given an address to, as it stands on the page: the picture, the clip or the player. */
    function piece(found, words = found.name || "") {
      const open = `<button class="chat-media-zoom" type="button" data-action="media-zoom" title="${escape(t("mediaOpen"))}" aria-label="${escape(t("mediaOpen"))}">${icon("zoom-in")}</button>`;
      if (found.kind === "audio") return `<audio controls preload="metadata" src="${escape(found.url)}" title="${escape(words)}"></audio>`;
      if (found.kind === "video") return `<span class="chat-media-frame"><video controls preload="metadata" src="${escape(found.url)}" title="${escape(words)}"></video>${open}</span>`;
      // The whole picture is the button: its magnifier is a sign for the eye, not another button inside of it.
      const still = found.kind === "gif" && !plays(), sign = `<span class="chat-media-zoom" aria-hidden="true">${icon("zoom-in")}</span>`;
      return `<span class="chat-media-frame picture${still ? " still" : ""}" data-action="media-zoom" role="button" tabindex="0" aria-label="${escape(t("mediaOpen"))}">` +
        `<img src="${escape(found.url)}" alt="${escape(words)}" title="${escape(words)}" decoding="async">` + (still ? `<span class="chat-media-badge">GIF</span>` : "") + sign + `</span>`;
    }
    /* The same with what the viewer needs to open it; settle(root), once it is on the page, stops the GIFs that are not to play. */
    const ready = (found, words = found.name || "") =>
      `<span class="chat-media" data-state="ready" data-kind="${escape(found.kind)}" data-url="${escape(found.url)}" data-name="${escape(found.name || "")}" data-alt="${escape(words)}" data-src="">${piece(found, words)}</span>`;
    const settle = (root) => { for (const image of root.querySelectorAll(".chat-media-frame.still img")) freeze(image); };

    /* A GIF that is not to play in the chat: its first frame as a still picture. */
    function freeze(image) {
      const still = () => {
        if (!image.isConnected || !image.naturalWidth) return;
        const canvas = document.createElement("canvas");
        canvas.width = image.naturalWidth;
        canvas.height = image.naturalHeight;
        canvas.getContext("2d").drawImage(image, 0, 0);
        canvas.setAttribute("role", "img");
        canvas.setAttribute("aria-label", image.alt);
        image.replaceWith(canvas);
      };
      if (image.complete && image.naturalWidth) still();
      else image.addEventListener("load", still, { once: true });
    }

    function draw(node, found) {
      const words = node.dataset.alt || found.name || "";
      if (!found.ok) {
        const code = ERRORS.has(found.error) ? found.error : "fetch";
        note(node, "failed", `${icon("image")}<span>${escape(t("mediaError_" + code))}</span><code>${escape(short(node.dataset.src))}</code>`);
        return;
      }
      Object.assign(node.dataset, { state: "ready", kind: found.kind, url: found.url, name: found.name });
      node.innerHTML = piece(found, words);
      settle(node);
    }

    /* confirmed: the user clicked "Show" on a file from the web. */
    function show(node, chat, confirmed = false) {
      const source = node.dataset.src;
      const key = chat + "\n" + source;
      node.dataset.chat = chat;
      if (known.has(key)) return draw(node, known.get(key));
      const mode = state.settings.media_remote || "ask";
      if (remote(source) && !confirmed) {
        if (mode === "never") {
          node.dataset.state = "named";
          node.innerHTML = named(source, node.dataset.alt);
          return;
        }
        if (mode === "ask") {
          note(node, "ask", `${icon("image")}<span>${escape(t("mediaRemote").replace("{site}", siteOf(source)))}</span>` +
            `<button class="btn" type="button" data-action="media-load">${escape(t("mediaShow"))}</button>`);
          return;
        }
      }
      note(node, "loading", `<span class="spinner"></span><span>${escape(t("mediaLoading"))}</span>`);
      if (!asked.has(key)) {
        asked.set(key, rpc("media_open", { id: chat, src: source, confirmed: confirmed || mode === "always" })
          .catch(() => ({ ok: false, error: "fetch" }))
          .then((found) => {
            asked.delete(key);
            if (found?.ok) known.set(key, found);
            return found || { ok: false, error: "fetch" };
          }));
      }
      asked.get(key).then((found) => { if (node.isConnected && node.dataset.state === "loading") draw(node, found); });
    }

    /* The media of a piece of an answer that was just put on the page, and of one whose markup
       stayed while the settings changed (a GIF now still, the web now allowed). */
    function enhance(root, chat) {
      if (!root.querySelectorAll || !chat) return;
      const drawn = key();
      for (const node of root.querySelectorAll(".chat-media")) {
        if (node.dataset.state && node.dataset.drawn === drawn) continue;
        node.dataset.drawn = drawn;
        show(node, chat);
      }
    }

    // The viewer -------------------------------------------------------------------------------
    function keys(event) {
      if (event.key !== "Escape" || !viewer) return;
      event.preventDefault();
      event.stopPropagation();
      close();
    }

    function close() {
      if (!viewer) return false;
      const back = viewer._from;
      viewer.remove();
      viewer = null;
      document.removeEventListener("keydown", keys, true);
      if (back?.isConnected) back.focus({ preventScroll: true });
      return true;
    }

    /* item: what to show ({kind, url, name, alt, src}); from: what gets the keyboard back afterwards. */
    function open(item, from) {
      close();
      const { kind, url, name } = item;
      const src = item.src || "";
      const words = item.alt || name || "";
      viewer = document.createElement("div");
      viewer.className = "media-viewer";
      viewer.setAttribute("role", "dialog");
      viewer.setAttribute("aria-modal", "true");
      viewer.setAttribute("aria-label", words || t("mediaOpen"));
      viewer._from = from;
      viewer.innerHTML =
        `<div class="media-viewer-bar"><span class="media-viewer-name" title="${escape(src)}">${escape(words)}</span>` +
        // A picture larger than the window: in full size, to read what is small in it.
        (kind === "video" ? "" : `<button class="icon-button" type="button" data-media="size" hidden title="${escape(t("mediaActual"))}" aria-label="${escape(t("mediaActual"))}">${icon("maximize")}</button>`) +
        (remote(src) ? `<button class="icon-button" type="button" data-media="link" title="${escape(t("mediaOpenLink"))}" aria-label="${escape(t("mediaOpenLink"))}">${icon("arrow-up-right")}</button>` : "") +
        `<button class="icon-button" type="button" data-media="close" title="${escape(t("close"))}" aria-label="${escape(t("close"))}">${icon("close")}</button></div>` +
        `<div class="media-viewer-stage">` +
        (kind === "video" ? `<video controls autoplay src="${escape(url)}"></video>` : `<img src="${escape(url)}" alt="${escape(words)}">`) + `</div>`;
      const stage = viewer.querySelector(".media-viewer-stage");
      const sized = viewer.querySelector('[data-media="size"]');
      const picture = stage.querySelector("img");
      // Its own clicks: a click anywhere closes it, the picture included (a second click on what
      // was opened puts it back); the clip and the buttons of the bar keep theirs.
      viewer.addEventListener("click", (event) => {
        const button = event.target.closest("[data-media]");
        if (button?.dataset.media === "link") rpc("open_url", { url: src }).catch(() => {});
        else if (button?.dataset.media === "size") {
          const actual = stage.classList.toggle("actual");
          const label = t(actual ? "mediaFit" : "mediaActual");
          button.title = label;
          button.setAttribute("aria-label", label);
          button.innerHTML = icon(actual ? "unmaximize" : "maximize");
        } else if (event.target.tagName !== "VIDEO") close();
        event.stopPropagation();
      });
      document.body.append(viewer);
      document.addEventListener("keydown", keys, true);
      if (picture && sized) {
        // Measured once it is on the page and loaded: the button is there only for a picture that does not fit.
        const fits = () => { sized.hidden = !(picture.naturalWidth > stage.clientWidth || picture.naturalHeight > stage.clientHeight); };
        if (picture.complete && picture.naturalWidth) fits();
        else picture.addEventListener("load", fits, { once: true });
      }
      viewer.querySelector('[data-media="close"]').focus();
    }

    /* A picture that is on the page already, such as one a tool returned. */
    function view(frame, from) {
      const image = frame?.querySelector("img");
      if (image?.src) open({ kind: "image", url: image.currentSrc || image.src, name: image.alt }, from);
    }

    function handle(action, data, button) {
      if (action === "media-view") {
        view(button?.closest(".tool-image"), button);
        return true;
      }
      if (action !== "media-zoom" && action !== "media-load") return false;
      const node = button?.closest(".chat-media");
      if (!node) return true;
      if (action === "media-load") show(node, node.dataset.chat || state.current?.id, true);
      else if (node.dataset.url) open(node.dataset, button);
      return true;
    }

    // A picture in the chat is a button for the keyboard too.
    document.addEventListener("keydown", (event) => {
      if (event.key !== "Enter" && event.key !== " ") return;
      if (event.target.classList?.contains("tool-image")) {
        event.preventDefault();
        view(event.target, event.target);
        return;
      }
      if (!event.target.classList?.contains("chat-media-frame")) return;
      const node = event.target.closest(".chat-media");
      if (!node?.dataset.url) return;
      event.preventDefault();
      open(node.dataset, event.target);
    });

    /* How the settings change what is drawn: part of the key a finished answer is drawn again by. */
    function key() {
      return [state.settings.media_inline !== false, plays(), state.settings.media_remote || "ask"].join();
    }

    return { placeholder, named, enhance, handle, close, key, ready, settle };
  } };
})();
