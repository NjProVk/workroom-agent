/* What a file is shown as wherever one is opened: the changes of a chat and of Git, the files of a turn, the files of the
   project. A picture, a sound or a clip is there itself, an array is drawn and told in words, a table is a table; of a change
   the file before it stands beside the file after it. What has another side (a table, a drawing made of words) can be read as
   its text too. */
"use strict";
window.FileLook = (() => {
  const KINDS = { image: /\.(?:png|jpe?g|gif|webp|bmp|avif|svg|ico|tiff?)$/i, volume: /\.(?:mp3|wav|ogg|flac|m4a|opus|aac)$/i, play: /\.(?:mp4|mov|webm|ogv|mkv|avi)$/i,
    table: /\.(?:csv|tsv)$/i, code: /\.(?:py|pyw|js|mjs|cjs|ts|tsx|jsx|css|scss|html?|vue|svelte|json|jsonc|ya?ml|toml|ini|cfg|sh|bash|ps1|bat|cmd|sql|go|rs|rb|php|java|kt|swift|c|h|cc|cpp|hpp|cs|lua|r|pl|dart)$/i,
    layers: /\.(?:npy|npz)$/i };
  const KEPT = 12, LINES = 3000, MORE = 6000;

  /* What is long is drawn piece by piece: the next piece at a press, or when the end of what is drawn comes into sight. */
  function Pieces({ escape, icon, filled }) {
    const held = new Map(); // the button -> what is not drawn yet
    let count = 0;
    const words = (left) => escape(filled("tableMore", { count: left }));
    /* The button after the first piece of `total` rows; "" when there are no others. draw(from, to): the markup of these. */
    function rest(total, first, step, draw) {
      if (total <= first) return "";
      const id = "p" + ++count;
      held.set(id, { total, step, draw });
      if (held.size > KEPT) held.delete(held.keys().next().value);
      return `<button type="button" class="look-more" data-action="look-more" data-piece="${id}">${icon("chevron-down")}<span>${words(total - first)}</span></button>`;
    }
    /* upTo: this row is wanted now. */
    function more(button, upTo = 0) {
      const one = held.get(button?.dataset.piece), before = button?.previousElementSibling;
      if (!one || !before) return;
      const into = before.tBodies?.[0] || before, from = into.childElementCount, to = Math.max(from + one.step, upTo);
      into.insertAdjacentHTML("beforeend", one.draw(from, to));
      if (to < one.total) {
        button.querySelector("span").innerHTML = words(one.total - to);
        seen.observe(button);
        return;
      }
      held.delete(button.dataset.piece);
      if (document.activeElement === button) button.closest("[tabindex]")?.focus({ preventScroll: true });
      button.remove();
    }
    const seen = new IntersectionObserver((found) => {
      for (const { isIntersecting, target } of found) if (isIntersecting) {
        seen.unobserve(target);
        more(target);
      }
    }, { rootMargin: "800px", scrollMargin: "800px" });
    return { rest, more, watch: (root) => { for (const button of root.querySelectorAll(".look-more")) seen.observe(button); } };
  }

  function create({ t, escape, icon, filled, formatNumber, fileSize, media, changeLines, panelEmpty }) {
    const pieces = Pieces({ escape, icon, filled });
    const tables = TableView.create({ t, escape, formatNumber, changeLines, pieces });
    const held = new Map(); // the files on the page that have two sides
    let asText = false, count = 0;
    /* The icon of a file by its name, for the lists. */
    const iconOf = (path) => Object.keys(KINDS).find((name) => KINDS[name].test(path)) || "files";

    // How much has changed in what has no lines ----------------------------------------------------------------------
    const sized = (file) => !!(file.binary || file.large || file.limited);
    function sizes(file) {
      const was = file.old_bytes || 0, now = file.new_bytes || 0, one = (kind, sign, size) => `<span class="${kind}">${escape(fileSize(size, sign))}</span>`;
      if (was && now) return `<span class="size-change">${Way.along(fileSize(was), fileSize(now))}</span>`;
      return was ? one("removed", "−", was) : file.lost ? one("size-change", "", now) : one("added", "+", now);
    }
    /* The same in a row of a list, beside "+12 −3" of the others: how large the file is. */
    const counts = (file) => sized(file) ? `<span class="diff-count size">${escape(fileSize(file.new_bytes || file.old_bytes || 0))}</span>`
      : `<span class="diff-count"><span class="added">+${file.added || 0}</span> <span class="removed">−${file.removed || 0}</span></span>`;

    // Pictures, sounds, clips, arrays --------------------------------------------------------------------------------
    /* title: which of two this is. sized: its size is said here, for no head above says it. */
    function figure(look, title = "", sized = true) {
      const array = look.kind === "array", url = look.pictures ? look.pictures[look.order] : look.url;
      const facts = array
        ? [t("lookArray"), look.shape.length ? Way.ltr(look.shape.join(" × ")) : t("lookSingle"), Way.ltr(look.type), look.high !== undefined && filled("lookRange", { low: look.low, high: look.high })] : [];
      if (sized) facts.push(fileSize(look.size));
      const order = look.pictures ? `<span class="look-order" role="group" aria-label="${escape(t("lookOrder"))}" title="${escape(t("lookOrderHelp"))}">` +
        ["RGB", "BGR"].map((name) => `<button type="button" data-action="look-order" data-url="${escape(look.pictures[name])}" aria-pressed="${name === look.order}">${name}</button>`).join("") + `</span>` : "";
      const about = `<span class="look-facts"${array || /\.svg$/i.test(look.name) ? ' data-sized="1"' : ""}>${escape(Way.dots(...facts.filter(Boolean)))}</span>`, head = title ? `<b>${escape(t(title))}</b>` : "";
      if (array && !url) return `<figure class="look-side">${head ? `<figcaption>${head}</figcaption>` : ""}<div class="look-told">${icon("layers")}${about}</div></figure>`;
      const caption = look.kind === "audio" && !sized && !head ? "" : `<figcaption>${head}${about}${order}</figcaption>`;
      return `<figure class="look-side">${caption}${media.ready(array ? { kind: "image", url, name: look.name } : look)}</figure>`;
    }
    const note = (said, kind = "") => `<p class="look-note${kind}">${escape(said)}</p>`;
    function pictures(file, told = true) {
      const { was, now } = file, both = !!(was && now);
      return `<div class="look${both ? " both" : ""}">` + (was ? figure(was, "lookWas", both) : "") + (now ? figure(now, both ? "lookNow" : "", both || !told) : "") + `</div>` +
        (file.lost && now ? note(t("lookLost")) : was && !file.new_bytes ? note(t("lookGone")) : "");
    }

    // Two sides ------------------------------------------------------------------------------------------------------
    const text = (name, rows, draw) => `<pre class="file-preview${name}">${draw(0, LINES)}</pre>${pieces.rest(rows.length, LINES, MORE, draw)}`;
    function words(file) {
      if (file.whole) {
        const rows = file.content.split("\n");
        return text("", rows, (from, to) => rows.slice(from, to).map((line, index) =>
          `<span class="code-line"><span class="line-number">${from + index + 1}</span><span class="line-text">${escape(line)}</span></span>`).join(""));
      }
      const rows = changeLines.read(file.content.split("\n"));
      return text(" changes-page-pre", rows, (from, to) => changeLines.drawn(rows.slice(from, to)));
    }
    /* A line of a whole file, drawn if it was not yet. */
    function lineOf(root, line) {
      const pre = root.querySelector(".file-preview"), there = () => pre?.querySelectorAll(".code-line")[line - 1];
      if (pre && !there()) pieces.more(pre.nextElementSibling, line);
      return there();
    }
    /* What the file is besides its text: "table", "picture" or "". Read once for as long as the file is on the page. */
    function other(file) {
      if (file.side === undefined) {
        file.side = "";
        if (file.content && (file.was || file.now)) file.side = "picture";
        else if (file.content && TableView.named(file.path)) {
          file.table = file.whole ? tables.whole(file.path, file.content, file.cut) : tables.change(file.path, file.content, file.head);
          if (file.table) file.side = "table";
        }
        if (file.side) {
          file.look = "f" + ++count;
          held.set(file.look, file);
          if (held.size > KEPT) held.delete(held.keys().next().value);
        }
      }
      return file.side;
    }
    const side = (file) => (asText ? words(file) : file.side === "table" ? tables.markup(file.table, file.path) : pictures(file));
    /* Which side is shown, for the head above the file; "" for a file that has one. */
    function switcher(file) {
      const kind = file && !file.error && other(file);
      if (!kind) return "";
      const button = (plain, label) => `<button type="button" data-action="look-side" data-look="${file.look}"${plain ? ' data-text="1"' : ""} aria-pressed="${asText === plain}">${escape(t(label))}</button>`;
      return `<span class="look-switch" role="group" aria-label="${escape(t("lookAs"))}">${button(false, kind === "table" ? "lookTable" : "lookPicture")}${button(true, "lookText")}</span>`;
    }
    /* What stands under the head: the file, or why there is nothing to see. told: the head says how large the file is.
       It is made once, for a long file is long to make, and news of other files have the page drawn many times a minute. */
    function body(file, told = true) {
      const key = [asText, told, document.documentElement.lang].join();
      if (file.drawn?.key !== key) file.drawn = { key, html: made(file, told) };
      return file.drawn.html;
    }
    /* On another page than before: its buttons may be known no more. */
    const forget = (file) => { if (file) file.drawn = file.side = undefined; };
    function made(file, told) {
      if (file.closed) return panelEmpty("lock", t("lookClosed"), "");
      const cut = file.cut ? note(filled(file.whole ? "fileCut" : "changeCut", { shown: fileSize(new Blob([file.content]).size), size: fileSize(file.size) }), " cut") : "";
      if (other(file)) return `${cut}<div class="look-view" data-look="${file.look}">${side(file)}</div>`;
      if (file.was || file.now) return pictures(file, told);
      if (file.binary) return panelEmpty("files", t("binaryFile"), told ? "" : fileSize(file.size));
      if (file.large) return panelEmpty("files", t("largeFile"), "");
      return cut + words(file);
    }
    /* The same file drawn anew under whoever reads it, for the agent has written to it: they stay where they are. */
    function again(box, draw) {
      const rows = () => box.querySelectorAll(".code-line, .diff-line, .data-table tbody tr").length, boxes = () => [box, box.querySelector(".data-table")];
      const places = boxes().map((node) => node && [node.scrollTop, node.scrollLeft]), drawn = rows();
      draw();
      if (rows() < drawn) pieces.more(box.querySelector(".look-more"), drawn);
      boxes().forEach((node, at) => { if (node && places[at]) [node.scrollTop, node.scrollLeft] = places[at]; });
    }
    /* Once it is on the page. */
    function settle(root) {
      media.settle(root);
      pieces.watch(root);
    }

    function handle(action, data, button) {
      if (action === "look-more") pieces.more(button);
      else if (action === "look-order") {
        const box = button.closest(".look-side"), shown = box.querySelector(".chat-media");
        for (const one of box.querySelectorAll('[data-action="look-order"]')) one.setAttribute("aria-pressed", one === button);
        shown.dataset.url = data.url;
        shown.querySelector("img").src = data.url;
      } else if (action === "look-side") {
        asText = !!data.text;
        for (const one of document.querySelectorAll('[data-action="look-side"]')) one.setAttribute("aria-pressed", !!one.dataset.text === asText);
        for (const view of document.querySelectorAll(".look-view")) {
          const file = held.get(view.dataset.look);
          if (!file) continue;
          view.innerHTML = side(file);
          settle(view);
        }
      } else return false;
      return true;
    }
    /* How large a picture is, is known once it is here. */
    for (const name of ["load", "loadedmetadata"]) document.addEventListener(name, ({ target }) => {
      const facts = target.closest?.(".look-side")?.querySelector(".look-facts");
      const [width, height] = [target.naturalWidth || target.videoWidth, target.naturalHeight || target.videoHeight];
      if (!width || !facts || facts.dataset.sized) return;
      facts.dataset.sized = "1";
      facts.textContent = Way.dots(...[Way.ltr(`${width} × ${height}`), facts.textContent].filter(Boolean));
    }, true);
    document.addEventListener("error", ({ target }) => {
      const box = target.closest?.(".look-side .chat-media"), caption = box?.closest(".look-side").querySelector("figcaption");
      if (caption && !caption.textContent) caption.remove(); // it was to say how large the picture is
      if (box) box.outerHTML = `<div class="look-told">${icon("image")}<span>${escape(t("lookBroken"))}</span></div>`;
    }, true);
    return { iconOf, sized, sizes, counts, body, forget, switcher, again, settle, handle, lineOf };
  }
  return { create };
})();
