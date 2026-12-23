/* What is wrong with a page read from right to left, found by measuring it (tests/test_mirror_page.py).
   Returns a list of "what: where: text"; an empty one is a page in order. */
() => {
  const RTL = /[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufeff]/, LETTER = /[A-Za-z\u00c0-\u052f]|[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufeff]/;
  const found = new Set();
  const name = (node) => { const parts = []; for (let at = node; at && at !== document.body && parts.length < 3; at = at.parentElement) { parts.unshift(at.id ? "#" + at.id : [at.localName, ...at.classList].slice(0, 3).join(".")); if (at.id) break; } return parts.join(" > "); };
  const tell = (what, node, text) => found.add(`${what}: ${name(node)}: ${String(text).trim().slice(0, 90)}`);
  const shown = (node) => { const box = node.getBoundingClientRect(); return box.width > 1 && box.height > 1 && node.checkVisibility({ checkVisibilityCSS: true }); };
  const letters = (text, from, to) => { const out = []; for (let at = from; at < to; at++) { const range = document.createRange(); range.setStart(text, at); range.setEnd(text, at + 1); const box = range.getBoundingClientRect(); if (box.width) out.push({ at, x: box.left, y: box.top }); } return out; };
  const mixed = (spots) => spots.some((one, at) => at && Math.abs(one.y - spots[at - 1].y) < 3 && one.x < spots[at - 1].x - 0.5);

  // The words, by the block they lie in.
  const blocks = new Map(), walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walk.nextNode()) {
    const text = walk.currentNode, holder = text.parentElement;
    if (!text.data.trim() || holder.closest("script, style, textarea, option, template, svg") || !shown(holder)) continue;
    let block = holder;
    while (getComputedStyle(block).display === "inline" && block.parentElement) block = block.parentElement;
    if (!blocks.has(block)) blocks.set(block, []);
    blocks.get(block).push(text);
  }
  for (const [block, texts] of blocks) {
    const whole = texts.map((one) => one.data).join(""), style = getComputedStyle(block);
    // A name that goes by its own letters stands where the page begins all the same, not at the side they begin from.
    if (style.unicodeBidi === "plaintext" && style.textAlign === "start" && !block.closest(".markdown, .message-text, .question-body, pre, [dir=ltr]") && !RTL.test(whole) && LETTER.test(whole)) tell("side", block, whole);
    // Words in Latin letters alone, a tool's description or a server's answer: the full stop stands after them.
    if (LETTER.test(whole) && !RTL.test(whole) && /[\p{L}\d)][.!?)]\s*$/u.test(whole)) {
      const last = texts.findLast((one) => one.data.trim()), end = last.data.trimEnd().length, [before, stop] = letters(last, Math.max(0, end - 2), end);
      if (before && stop && Math.abs(before.y - stop.y) < 3 && stop.x < before.x) tell("signs", block, whole);
    }
    for (const text of texts) {
      // A piece in Latin letters or digits keeps its own order, with the signs that belong to it: "+42", ".env", "Ctrl+,".
      for (const piece of text.data.matchAll(/[^\s\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufeff\u200e\u200f\u2066-\u2069]+/g)) {
        let from = piece.index, to = from + piece[0].length;
        while (from < to && /[("'«»“”„‘’\[{،؛,:;!?·•…]/.test(text.data[from])) from++;
        while (to > from && /[)"'«»“”„‘’\]},:;!?·•….،؛]/.test(text.data[to - 1])) to--;
        const said = text.data.slice(from, to);
        // A range is read as the line is; a key joined to an Arabic word ("Ctrl+" and a click) too.
        if (said.length < 2 || !/[A-Za-z\d]/.test(said) || /^\d[\d.,]*[–—]\d[\d.,]*$/.test(said) || /^[\u0590-\u08ff]/.test(text.data[piece.index + piece[0].length] || "")) continue;
        if (mixed(letters(text, from, to))) tell("signs", block, `${said} | ${whole}`);
      }
      // So does a command of several words, "pytest -q": the words stand one after another from left to right.
      const own = String.raw`(?=\S*[A-Za-z\d])[^\s()[\]{}<>"«»“”،؛\u0590-\u08ff\u200e\u200f\u2066-\u2069]+`;
      for (const run of text.data.matchAll(new RegExp(`(?<![^\\s\u2066-\u2069])(?!\\d)${own}(?:(?:\u2069 | [\u2066\u2068]?)${own})+`, "g")))
        if (!/[.,:;!?…]\s/.test(run[0]) && !/^[\u0590-\u08ff]/.test(text.data[run.index + run[0].length] || "") && mixed(letters(text, run.index, run.index + run[0].replace(/[.,:;!?…]+$/, "").length))) tell("signs", block, `${run[0]} | ${whole}`);
      // An arrow points to what comes after it.
      if (!block.closest("kbd") && !block.querySelector("kbd")) for (const arrow of text.data.matchAll(/[→←]/g)) {
        const own = letters(text, arrow.index, arrow.index + 1)[0], next = letters(text, arrow.index + 1, text.data.length).find((one) => /[\p{L}\d]/u.test(text.data[one.at]));
        if (own && next && Math.abs(own.y - next.y) < 3 && (next.x > own.x) !== (arrow[0] === "→")) tell("arrow", block, whole);
      }
    }
    // A line too long for its place loses its end: its first letter is seen.
    if (/hidden|clip/.test(style.overflowX) && style.whiteSpace === "nowrap" && block.scrollWidth > block.clientWidth + 1 && LETTER.test(whole)) {
      const text = texts.find((one) => LETTER.test(one.data)), at = text.data.search(LETTER), first = letters(text, at, at + 1)[0], box = block.getBoundingClientRect();
      if (first && (first.x < box.left - 1 || first.x > box.right - 1)) tell("cut", block, whole);
    }
  }

  // The same page read from left to right: every box stands as far from the other edge as it did from this one.
  const apart = "svg, iframe, pre, .code-copy-wrap, .term-out, .term-input, .markdown, .message-text, .question-body, .frame-handle, .scheme-canvas, .toast-stack, #popover, .inline-select-menu, [dir=ltr]";
  const nodes = [...document.querySelectorAll("body *")].filter((node) => !["inline", "contents"].includes(getComputedStyle(node).display) && !node.closest(apart) && !node.matches("input:not([type=text], [type=search], .switch)") && shown(node));
  const measure = () => nodes.map((node) => node.getBoundingClientRect()), root = document.documentElement, held = [...document.querySelectorAll("body *")].filter((node) => node.scrollLeft || node.scrollTop).map((node) => [node, node.scrollLeft, node.scrollTop]);
  const turned = measure();
  root.dir = "ltr";
  const straight = measure();
  root.dir = "rtl";
  for (const [node, x, y] of held) Object.assign(node, { scrollLeft: x, scrollTop: y });
  const index = new Map(nodes.map((node, at) => [node, at]));
  nodes.forEach((node, at) => {
    const now = turned[at], was = straight[at];
    if (Math.abs(now.width - was.width) > 1.5 || Math.abs(now.top - was.top) > 1.5) return;  // its words were broken otherwise
    if (Math.abs(now.left - (innerWidth - was.right)) <= 1.5) return;
    // It stands as it should in what it lies in: that one was told already.
    const up = index.get(node.parentElement);
    if (up !== undefined && Math.abs(now.left - turned[up].left - (straight[up].right - was.right)) <= 1.5) return;
    tell("side", node, node.textContent);
  });
  return [...found];
}
