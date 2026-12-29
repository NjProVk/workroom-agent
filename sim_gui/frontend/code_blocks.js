/* Code in a message, in a block of its own. In the field ``` at the beginning of a line opens it, with a space or a new line after
   it: the field is then made of pieces one under another, words and code, each a textarea of its own, so that the caret, the input
   of every language and the undo are the browser's. The first of them, #prompt, goes on answering for the whole message: its value,
   selectionStart, setRangeText and focus() are those of all the pieces together, as Markdown. A sent message shows the same blocks. */
window.CodeBlocks = (() => {
  "use strict";
  // Lines: in the field, there when it is opened wide, and in a sent message before the rest is folded.
  const SHOWN = 10, OPENED = 24, FOLDED = 14;
  const GONE = "code-block"; // the notice that a block was taken away
  const { FENCE, FENCED, LANGS, split, inFence, closes, around, named, langOf, guess, looksLikeCode } = CodeText;

  const { text, from, to, choose, chooseAll, replace, focus, put } = OwnText;
  const typed = (words) => document.execCommand(words ? "insertText" : "delete", false, words); // an empty insertText loses the caret
  const lineAt = (words, at) => words.slice(0, at).lastIndexOf("\n") + 1;
  const count = (words) => { let lines = 1; for (let at = words.indexOf("\n"); at >= 0; at = words.indexOf("\n", at + 1)) lines++; return lines; };
  // The browser types line after line, each more slowly than the one before: a large text is put in at once, and its undo is given up.
  const large = (words, all) => count(words) * count(all) > 40000;
  const bareOf = (event) => !event.ctrlKey && !event.metaKey && !event.altKey;
  /* The field a piece belongs to; anything else is itself. */
  const whole = (target) => (target?.matches?.(".prompt-piece, .code-area") && target.closest(".prompt-parts")?.querySelector(":scope > .prompt-field > textarea:not(.prompt-piece)")) || target;

  /* About how high a block is in a sent message, for the scrollbar (transcript.js). */
  const high = (many) => (many > FOLDED + 2 ? 86 + 19.2 * FOLDED : 69 + 19.2 * many);

  let quiet = false; // the change is ours: the page hears of it once, when all is done
  window.addEventListener("input", (event) => { if (quiet) event.stopImmediatePropagation(); }, true);

  function create({ t, icon, escape, plural, popover, closePopover, copy, toast, unsay, hint, main: mainField }) {
    const build = (tag, name, html = "") => Object.assign(document.createElement(tag), { className: name, innerHTML: html });
    const lines = (many) => plural("layerLines", many);
    const say = (node, name, value) => { if (node.getAttribute(name) !== value) node.setAttribute(name, value); };
    const write = (node, words) => { if (node.textContent !== words) node.textContent = words; };
    const label = (button, words) => { say(button, "title", words); say(button, "aria-label", words); };
    const fields = new Map(); // the field's textarea: the field
    const meant = new Set();  // whole fences that were written as words, and stay so
    let on = true, colours = false;

    /* The parts of a block that the field and a sent message have in common. */
    function numbered(node, many) {
      const side = node.querySelector(".code-lines");
      if (side._many !== many) side.textContent = Array.from({ length: many }, (_, index) => index + 1).join("\n");
      side._many = many;
      write(node.querySelector(".code-count"), lines(many));
    }
    function more(button, wide, many) {
      const words = wide ? t("codeBlockLess") : t("codeBlockMore").replace("{lines}", lines(many));
      if (button.textContent !== words) button.innerHTML = icon("chevron-down") + `<span dir="auto">${escape(words)}</span>`;
      say(button, "aria-expanded", String(wide));
    }

    /* The words of a sent message with its code in blocks; null when there is no code in it. */
    function sent(words) {
      const parts = FENCED.test(words || "") ? split(words) : [];
      if (parts.length < 2) return null;
      return parts.flatMap((part) => {
        if ("words" in part) {
          const said = part.words.replace(/^\n+|\n+$/g, "");
          return said.trim() ? [Object.assign(build("span", "message-words"), { textContent: said })] : [];
        }
        const code = part.code.trimEnd(), many = count(code);
        const node = build("div", "code-part sent", `<div class="code-tools"><span class="code-lang"></span><span class="code-count" dir="auto"></span>` +
          `<button type="button" class="code-copy" data-action="code-copy">${icon("copy")}</button></div>` +
          `<div class="code-row"><div class="code-lines" aria-hidden="true"></div><pre class="code-area" tabindex="0"><code></code></pre></div>`);
        node.dir = "ltr";
        node.querySelector(".code-lang").textContent = langOf(part.info) || t("codeBlockPlain");
        node.querySelector("code").textContent = code;
        label(node.querySelector(".code-copy"), t("copyCode"));
        numbered(node, many);
        if (many > FOLDED + 2) {
          const button = build("button", "code-more");
          button.type = "button";
          button.dataset.action = "code-more";
          node.classList.add("folded");
          node.style.setProperty("--shown", FOLDED);
          more(button, false, many);
          node.append(button);
        }
        return [node];
      });
    }

    /* One field ----------------------------------------------------------------------------------------------------- */
    function attach(main, { marks = false } = {}) {
      if (fields.has(main)) return fields.get(main);
      for (const known of [...fields.keys()]) if (!known.isConnected) fields.delete(known);
      let box = main.closest(".prompt-parts");
      if (!box) {
        const holder = build("div", "prompt-field");
        box = build("div", "prompt-parts framed");
        main.before(box);
        holder.append(main);
        box.append(holder);
      }
      const offered = build("div", "code-offer");
      offered.hidden = true;
      offered.setAttribute("role", "status");
      box.after(offered);

      const first = { node: main.closest(".prompt-field"), area: main, was: text(main) };
      let row = [first];   // the pieces from above, words and code in turn; a block that went is hidden among them, for the undo
      let active = first;  // where the caret is, or was last
      let steps = [];      // the changes of the pieces, each hung on the one change of words that takes it back
      let fresh = null;    // the block only just opened, with nothing done since
      let declined = null; // the line whose ``` were wanted as words: {one, at}
      let leaving = null;  // the block whose empty last line has just gone: one Backspace more leaves it
      let left = null;     // the block that was left so, until another key: a press too many neither goes back into it nor erases
      let pasted = null;   // what is being pasted: {one, at, words}
      let found = null;    // what was pasted and looks like code: the same
      let cleared = null;  // the message that was taken away as a whole, for the undo
      let telling = false;

      const seen = () => row.filter((one) => !one.gone);
      const beside = (one, by) => { const all = seen(); return all[all.indexOf(one) + by]; };
      const pieceOf = (area) => row.find((one) => one.area === area);
      const lang = (one) => one.lang ?? one.guessed;
      const info = (one) => one.info ?? lang(one); // what is written after its ```
      function place(one, at = text(one.area).length) {
        active = one;
        focus(one.area);
        choose(one.area, at);
        one.node.scrollIntoView({ block: "nearest" });
      }

      /* Pieces ------------------------------------------------------------------------------------- */
      function wordsPiece(own) {
        const node = build("div", "prompt-field", `<div class="prompt-mirror" aria-hidden="true"></div><textarea class="prompt-piece" rows="1" dir="auto"></textarea>`);
        const one = { node, area: node.lastElementChild, was: own };
        one.area.spellcheck = main.spellcheck;
        one.area.disabled = main.disabled;
        put(one.area, own);
        if (marks) (one.marks = PromptMarkdown.attach(one.area)).enable(colours);
        return one;
      }
      /* lang: null while nobody has said it and it is guessed, "" when it is to have none. info: what stood after the ``` it came with. */
      function codePiece({ lang: said = null, info: written = null, fence = "```", code = "" }) {
        const node = build("div", "code-part", `<div class="code-tools"><button type="button" class="code-lang" data-action="code-langs" aria-haspopup="menu"><span></span>${icon("chevron-down")}</button>` +
          `<span class="code-count" dir="auto"></span><button type="button" class="code-copy" data-action="code-copy">${icon("copy")}</button>` +
          `<button type="button" class="code-drop" data-action="code-drop">${icon("close")}</button></div>` +
          `<div class="code-row"><div class="code-lines" aria-hidden="true"></div><textarea class="code-area" rows="1" wrap="off" spellcheck="false" autocapitalize="off" autocomplete="off"></textarea></div>` +
          `<button type="button" class="code-more" data-action="code-more" hidden></button>`);
        node.dir = "ltr";
        node.setAttribute("role", "group");
        const one = { node, area: node.querySelector(".code-area"), code: true, lang: said, info: written, fence, was: code, guessed: "" };
        put(one.area, code);
        one.area.addEventListener("scroll", () => { node.querySelector(".code-lines").scrollTop = one.area.scrollTop; });
        return one;
      }
      /* A block always has the words under it with it: they come and go together. */
      function add(after, one, under) {
        one.under = under;
        row.splice(row.indexOf(after) + 1, 0, one, under);
        after.node.after(one.node, under.node);
      }
      function hide(one, yes) {
        for (const piece of [one, one.under]) {
          piece.gone = yes;
          piece.node.classList.toggle("gone", yes);
        }
      }

      /* How it looks: every piece as high as what is in it, the code ten lines at the most. */
      function fit() {
        const all = seen(), many = all.length > 1, had = box.classList.contains("has-code"), at = box.scrollTop;
        box.classList.toggle("has-code", many);
        if (had && !many) main.style.height = "";
        for (const one of all) one.code ? fitCode(one) : fitWords(one, many, one === all.at(-1));
        if (box.scrollTop !== at) box.scrollTop = at; // measured, a piece is lower for a moment
        return many;
      }
      function fitWords({ node, area }, many, last) {
        const empty = !text(area);
        node.classList.toggle("gap", many && !last && empty && area !== document.activeElement);
        if (area !== main) {
          const hold = last && empty ? t("codeBlockAfter") : "";
          say(area, "aria-label", t("codeBlockAfter"));
          if (area.placeholder !== hold) area.placeholder = hold;
        }
        if (!many) return;
        area.style.height = "0";
        area.style.height = area.scrollHeight + "px";
      }
      function fitCode(one) {
        const { node, area } = one, code = text(area), many = count(code), wide = node.classList.contains("wide") && many > SHOWN;
        if (one.judged !== code) one.guessed = code.trim() ? guess(code) || one.guessed : "";
        one.judged = code;
        const name = lang(one) || t("codeBlockPlain"), button = node.querySelector(".code-lang"), tail = node.querySelector(".code-more");
        numbered(node, many);
        write(button.firstElementChild, name);
        say(button, "title", t("codeBlockLang"));
        say(button, "aria-label", `${t("codeBlockLang")}: ${name}`);
        label(node.querySelector(".code-copy"), t("copyCode"));
        label(node.querySelector(".code-drop"), t("codeBlockDrop"));
        say(node, "aria-label", `${t("codeBlock")}: ${name}, ${lines(many)}`);
        say(area, "aria-label", `${t("codeBlock")}: ${name}`);
        say(area, "placeholder", t("codeBlockEmpty"));
        tail.hidden = many <= SHOWN;
        more(tail, wide, many);
        // Whole lines alone; the line under them tells of the rest. The scrollbar of a long line takes nothing of the code.
        const style = getComputedStyle(area), rows = Math.min(many, wide ? OPENED : SHOWN);
        const high = Math.round(rows * parseFloat(style.lineHeight) + parseFloat(style.paddingTop) * (many > rows ? 1 : 2));
        area.style.height = high + "px";
        const bar = area.offsetHeight - area.clientHeight, side = node.querySelector(".code-lines");
        if (bar > 0) area.style.height = high + bar + "px";
        side.style.height = area.clientHeight + "px";
        side.scrollTop = area.scrollTop;
      }

      /* The whole message ---------------------------------------------------------------------------- */
      /* Its text as Markdown, and where in it each piece stands. The words above, between and under are there as lines even when they are
         empty, so that what is put at the caret never joins a fence. A block with nothing in it is not in the message. */
      function laid() {
        const places = [];
        let all = "", last = null, said = false; // said: there are words since the last code
        for (const one of seen()) {
          const own = one.code ? text(one.area).trimEnd() : text(one.area);
          if (one.code && !own) {
            places.push({ one, from: all.length, size: 0 });
            continue;
          }
          if (last && (one.code || last.code || (own && said))) all += "\n";
          if (one.code || last?.code) said = false;
          said ||= !one.code && !!own;
          const [head, tail] = one.code ? around(own, info(one), one.fence) : ["", ""];
          places.push({ one, from: all.length + head.length, size: own.length });
          all += head + own + tail;
          last = one;
        }
        return { all, places };
      }
      const get = () => (row.length === 1 ? text(main) : laid().all);
      /* What was written with its ``` as words is left so when the text comes back: from a draft, or a message sent before. */
      function remember() {
        if (on) for (const one of seen()) if (!one.code && FENCED.test(text(one.area))) for (const part of split(text(one.area))) if (part.whole) meant.add(part.whole);
        for (const old of [...meant].slice(0, -50)) meant.delete(old);
      }
      function set(value, anew = false) {
        if (!anew) remember();
        const held = box.contains(document.activeElement), now = seen();
        const parts = on ? split(value, meant) : [{ words: String(value ?? "") }], same = now.length === parts.length;
        steps = [];
        fresh = declined = leaving = left = pasted = cleared = null;
        chosen(false);
        offer(null);
        unsay(GONE);
        for (const one of row) if (one.gone || (!same && one !== first)) one.node.remove();
        row = same ? now : [first];
        parts.forEach((part, index) => {
          const own = part.words ?? part.code;
          if (part.fence) {
            const kept = { lang: part.info ? langOf(part.info) : null, info: part.info, fence: part.fence };
            if (same) Object.assign(row[index], kept);
            else add(row.at(-1), codePiece({ ...kept, code: own }), wordsPiece(parts[index + 1].words));
          }
          const one = row[index];
          if (text(one.area) !== own) put(one.area, own);
          one.was = own;
        });
        active = row.at(-1);
        fit();
        if (held && !box.contains(document.activeElement)) focus(active.area); // what held the caret is gone: the typing goes on
        hint(main);
      }
      function caret(end) {
        const own = end ? to : from;
        if (row.length === 1) return own(main);
        const { places } = laid(), at = places.find(({ one }) => one === active) || places.at(-1);
        return at.from + Math.min(at.size, own(at.one.area));
      }
      function range(begin, end = begin, way = undefined) {
        if (row.length === 1) return choose(main, begin, end, way);
        const { places } = laid(), find = (at) => places.find((one) => at <= one.from + one.size) || places.at(-1);
        const last = find(end), inside = (at) => Math.max(0, Math.min(last.size, at - last.from));
        active = last.one;
        if (box.contains(document.activeElement)) focus(active.area);
        return choose(active.area, find(begin) === last ? inside(begin) : inside(end), inside(end)); // one textarea has one selection: across pieces it is its end
      }
      function insertAt(own, begin = caret(false), end = caret(true), mode = "preserve") {
        // Where the caret is, whatever that is in the whole text: under code that ends with an empty line, for one.
        if (begin === caret(false) && end === caret(true)) replace(active.area, own, from(active.area), to(active.area), mode);
        else {
          const { places } = laid(), find = (at) => places.find((one) => at <= one.from + one.size) || places.at(-1), at = find(begin);
          if (at !== find(end)) return set(get().slice(0, begin) + own + get().slice(end));
          active = at.one;
          replace(active.area, own, Math.max(0, begin - at.from), Math.max(0, end - at.from), mode);
        }
        active.area.dispatchEvent(new Event("drawn"));
        active.was = text(active.area);
        return void fit();
      }
      Object.defineProperties(main, {
        value: { configurable: true, get, set: (value) => set(value) },
        selectionStart: { configurable: true, get: () => caret(false), set: (at) => range(at, Math.max(at, caret(true))) },
        selectionEnd: { configurable: true, get: () => caret(true), set: (at) => range(Math.min(at, caret(false)), at) },
        setSelectionRange: { configurable: true, value: range },
        setRangeText: { configurable: true, value: insertAt },
        focus: { configurable: true, value: () => focus((active.gone ? seen().at(-1) : active).area) },
        select: { configurable: true, value: () => (seen().length === 1 ? chooseAll(main) : chosen(true)) },
        disabled: { configurable: true, get: () => main.hasAttribute("disabled"), set: (yes) => { for (const { area } of row) area.toggleAttribute("disabled", !!yes); } },
      });
      /* The page is told as of its own field: whoever listens knows only that one. */
      function tell() {
        telling = true;
        main.dispatchEvent(new Event("input", { bubbles: true }));
        telling = false;
      }
      function done() {
        fit();
        tell();
        hint(main);
      }
      /* Written at the caret the way typing writes, and told of once, however many lines it is. */
      function type({ area }, words) {
        if (large(words, text(area))) {
          replace(area, words, from(area), to(area), "end");
          area.dispatchEvent(new Event("drawn"));
        } else {
          quiet = true;
          typed(words);
          quiet = false;
        }
        area.dispatchEvent(new InputEvent("input", { bubbles: true, inputType: words ? "insertText" : "deleteContentBackward" }));
      }

      /* Pieces that come and go ------------------------------------------------------------------ */
      /* The words of a piece are changed the way typing changes them, so that the browser's own undo takes that back, and the block that
         comes or goes with them follows it (followed). at: where the caret was. */
      function step(one, begin, end, own, made, opens, at) {
        const before = text(one.area), after = before.slice(0, begin) + own + before.slice(end);
        forget();
        const now = before === after || large(own, before) ? null : { one, before, after, block: made, opens, at, done: true };
        if (now) {
          focus(one.area);
          choose(one.area, 0);
          choose(one.area, begin, end); // chosen anew: the typing before it stays a step of its own
          quiet = true;
          typed(own);
          quiet = false;
          steps.push(now);
        }
        if (text(one.area) !== after) put(one.area, after);
        one.area.dispatchEvent(new Event("drawn"));
        one.was = after;
        hide(made, !opens);
        return now;
      }
      /* What was taken back can no longer be done again: something else was written. */
      function forget() {
        for (const { block: made, opens, done: there } of steps) if (!there && opens) {
          row = row.filter((one) => one !== made && one !== made.under);
          for (const { node } of [made, made.under]) node.remove();
        }
        steps = steps.filter(({ done: there }) => there);
      }
      /* The browser has taken a change back, or made it again. */
      function followed(one, was, now, back) {
        const made = back ? steps.findLast(({ done: there }) => there) : steps.find(({ done: there }) => !there);
        if (made?.one === one && made[back ? "after" : "before"] === was && made[back ? "before" : "after"] === now) {
          const comes = back !== made.opens;
          made.done = !back;
          hide(made.block, !comes);
          if (comes) unsay(GONE);
          if (comes) return place(made.block, back ? 0 : text(made.block.area).length);
          if (back) declined = { one, at: lineAt(now, made.at) }; // its ``` were to be words
          return back ? place(one, made.at) : place(row.slice(0, row.indexOf(made.block)).findLast((other) => !other.gone));
        }
        if (!one.gone || !one.code || !now) return undefined;
        hide(one, false); // a block that went empty has its code again
        return place(one, now.length);
      }
      function make(one, begin, kept, under) {
        const own = text(one.area), made = codePiece(kept);
        add(one, made, wordsPiece(under));
        step(one, begin, own.length, "", made, true, to(one.area));
        return made;
      }
      /* ``` on a line and nothing after it there: what stands above stays, what stands below goes under the block, and code that has its
         closing ``` already goes into it. */
      function opened(one, space = false) {
        const own = text(one.area), at = from(one.area), begin = lineAt(own, at), line = own.slice(begin).split("\n", 1)[0];
        const mark = on && !one.code && at === to(one.area) && at === begin + line.length && /^[ \t]{0,3}(`{3,}|~{3,})[ \t]*([\w+#.-]*)[ \t]*$/.exec(line);
        if (!mark || (declined?.one === one && declined.at === begin) || inFence(own.slice(0, begin))) return null;
        const [, fence, word] = mark;
        if (space && word && !named(word)) return null; // ```npm is no language: a line of the user's own
        const rest = own.slice(at + 1).split("\n"), last = rest.findIndex((other) => closes(other, fence));
        fresh = make(one, Math.max(0, begin - 1), { lang: word ? named(word) || word : null, fence, code: rest.slice(0, Math.max(0, last)).join("\n") }, rest.slice(last + 1).join("\n"));
        place(fresh, 0);
        done();
        return fresh;
      }
      /* The ``` that opened a block come back, as words. */
      function back(one) {
        const made = steps.at(-1);
        if (made?.block !== one) return drop(one);
        document.execCommand("undo");
        if (!one.gone) { // the browser no longer knows of it
          put(made.one.area, made.one.was = made.before);
          followed(made.one, made.after, made.before, true);
        }
        return done();
      }
      /* The block goes, and the words under it join those above. Returns the way back, for whoever thinks of it later than an undo would do. */
      function drop(one) {
        const above = beside(one, -1), under = text(one.under.area), own = text(above.area), code = text(one.area);
        const made = under ? step(above, own.length, own.length, (own ? "\n" : "") + under, one, false) : step(one, 0, code.length, "", one, false);
        place(above, own.length);
        done();
        return !code.trim() ? null : () => {
          if (!one.gone || !row.includes(one)) return;
          const now = text(above.area), joined = under && now.endsWith(under);
          if (joined) put(above.area, above.was = now.slice(0, now.length - under.length).replace(/\n$/, ""));
          put(one.under.area, one.under.was = joined ? under : "");
          put(one.area, one.was = code);
          steps = steps.filter((other) => other !== made);
          hide(one, false);
          place(one, 0);
          done();
        };
      }
      /* Into the words above with its ```, which stay words. */
      function plain(one) {
        const above = beside(one, -1), under = text(one.under.area), own = text(above.area), code = text(one.area).trimEnd(), said = around(code, info(one), one.fence).join(code);
        meant.add(said);
        step(above, own.length, own.length, (own ? "\n" : "") + said + (under ? "\n" + under : ""), one, false);
        place(above, own.length + (own ? 1 : 0) + said.length);
        done();
      }
      function leave(one, by = 1) {
        const other = beside(one, by);
        if (by > 0) place(other, 0);
        else place(other);
        fit();
        hint(main);
      }
      /* A block at the caret: what is chosen goes into it. */
      function insert() {
        const one = active.gone ? seen().at(-1) : active.code ? active.under : active;
        if (active.code) choose(one.area, 0);
        const own = text(one.area), begin = from(one.area), end = to(one.area), code = own.slice(begin, end).replace(/^\n+|\s+$/g, "");
        const made = make(one, own[begin - 1] === "\n" ? begin - 1 : begin, { code }, own.slice(end).replace(/^\n/, ""));
        if (!code) fresh = made;
        place(code ? made.under : made, 0);
        done();
      }

      /* Keys -------------------------------------------------------------------------------------- */
      /* How the code itself is moved in: with tabs, or by so many spaces. */
      function unitOf(own, name) {
        if (/^\t/m.test(own)) return "\t";
        const least = (own.match(/^ +(?=\S)/gm) || []).reduce((less, one) => (one.length > 1 && one.length < less ? one.length : less), 9);
        return " ".repeat(least < 9 ? least : ["html", "css", "json", "yaml", "javascript", "typescript"].includes(name) ? 2 : 4);
      }
      function moved(one, out) {
        const { area } = one, own = text(area), begin = from(area), end = to(area), unit = unitOf(own, lang(one));
        if (begin === end && !out) return type(one, unit);
        const top = lineAt(own, begin), rows = own.slice(top, end), whole = own.slice(end).split("\n", 1)[0], all = rows + (begin === end ? whole : "");
        const now = out ? all.replace(new RegExp(`^(?:\\t| {1,${unit === "\t" ? 4 : unit.length}})`, "gm"), "") : all.replace(/^(?=[^\n])/gm, unit);
        if (now === all) return undefined;
        choose(area, top, top + all.length);
        type(one, now);
        return begin === end ? choose(area, Math.max(top, begin + now.length - all.length)) : choose(area, top, top + now.length);
      }
      /* The closing ``` typed on the last line: they go, and the caret goes on under the block. */
      function closed(one) {
        const { area } = one, own = text(area), at = from(area), begin = lineAt(own, at);
        if (at !== own.length || at !== to(area) || !closes(own.slice(begin), one.fence)) return false;
        choose(area, Math.max(0, begin - 1), own.length);
        type(one, "");
        if (text(area).trim()) leave(one);
        else drop(one);
        return true;
      }
      function backspace(event, one) {
        const { area } = one, own = text(area), begin = lineAt(own, own.length), last = own.trimEnd().length;
        if (!own) return fresh === one ? back(one) : drop(one), true;
        if (from(area) !== own.length) return false;
        // Twice on the empty last line, one press after another: out of the block. Held down it only erases.
        if (leaving === one && !event.repeat) {
          leaving = null;
          if (!last) return drop(one), true;
          if (last < own.length) {
            choose(area, last, own.length);
            type(one, "");
          }
          leave(one);
          left = one;
          return true;
        }
        if (!begin || own.slice(begin).trim()) return false;
        choose(area, begin < own.length ? begin : begin - 1, own.length); // the indent it was given first, then the line
        type(one, "");
        leaving = event.repeat ? null : one;
        hint(main);
        return true;
      }
      function inCode(event, one) {
        const { area } = one, own = text(area), at = from(area), same = at === to(area), bare = bareOf(event);
        if (event.key === "Enter" && bare) {
          const line = own.slice(lineAt(own, at), at), deeper = same && !event.shiftKey && /[:{([]\s*$/.test(line);
          if (!closed(one)) type(one, "\n" + /^[ \t]*/.exec(line)[0] + (deeper ? unitOf(own, lang(one)) : ""));
          return true;
        }
        if (event.key === "Tab" && bare) return moved(one, event.shiftKey), true;
        if (event.key === "Escape" && bare) return leave(one), true;
        if (event.key === "Backspace" && bare && same && backspace(event, one)) return true;
        return edge(event, one, own, at, same);
      }
      /* The arrows go from piece to piece. */
      function edge(event, one, own, at, same) {
        const all = seen(), far = event.ctrlKey || event.metaKey;
        if (!same || event.shiftKey || event.altKey || all.length < 2) return false;
        if (far) {
          const end = event.key === "End" && at === own.length ? all.at(-1) : event.key === "Home" && !at ? all[0] : one;
          return end !== one && (event.key === "End" ? place(end) : place(end, 0), true);
        }
        const up = ["ArrowUp", "ArrowLeft"].includes(event.key), side = ["ArrowLeft", "ArrowRight"].includes(event.key), by = up ? -1 : 1;
        if (!/^Arrow/.test(event.key) || !beside(one, by)) return false;
        if (side ? at !== (up ? 0 : own.length) : (up ? own.slice(0, at) : own.slice(at)).includes("\n")) return false;
        if (one.code || side) return leave(one, by), true;
        // A long line of words is several on the screen: the caret goes on when the browser has no line left for it, and only moves it along.
        setTimeout(() => {
          const now = from(one.area);
          if (active === one && now === to(one.area) && [at, up ? 0 : own.length].includes(now) && beside(one, by)) leave(one, by);
        });
        return false;
      }
      function inWords(event, one) {
        const own = text(one.area), at = from(one.area), same = at === to(one.area), above = beside(one, -1), bare = bareOf(event);
        if (event.key === "Enter" && bare && opened(one)) return true;
        if (event.key !== "Backspace" || !bare || !same || at || !above?.code) return edge(event, one, own, at, same);
        if (left === above) return true;
        if (text(above.area)) leave(one, -1);
        else drop(above);
        return true;
      }
      box.addEventListener("keydown", (event) => {
        const one = pieceOf(event.target);
        if (!one || event.isComposing || event.keyCode === 229 || ["Shift", "Control", "Alt", "Meta"].includes(event.key)) return;
        const armed = leaving;
        if (event.key !== "Backspace") left = null;
        let taken = box.classList.contains("all") ? overAll(event) : everything(event, one);
        if (!taken && one === pieceOf(event.target)) taken = one.code ? inCode(event, one) : inWords(event, one);
        if (armed && leaving === armed) { // another key: it was no way out
          leaving = null;
          hint(main);
        }
        for (const { node } of row) node.classList.toggle("leaving", node === leaving?.node);
        if (!taken) return;
        event.preventDefault();
        event.stopPropagation(); // Esc leaves the block, and stops nobody's work
      });
      box.addEventListener("beforeinput", (event) => {
        const one = pieceOf(event.target);
        if (!one || quiet || event.isComposing) return;
        if (event.inputType === "insertText" && box.classList.contains("all")) {
          event.preventDefault();
          empty();
          type(first, event.data);
          return;
        }
        const space = event.inputType === "insertText" && event.data === " ", line = event.inputType === "insertLineBreak";
        if (one.code ? space && closed(one) : (space || line) && opened(one, space)) event.preventDefault();
      });

      /* All of it, pieces and all: Ctrl+A once more, when what it chose is chosen already ------------- */
      function chosen(yes) {
        box.classList.toggle("all", yes);
      }
      function everything(event, one) {
        if (!(event.ctrlKey || event.metaKey) || event.shiftKey || event.altKey) return false;
        if (event.code === "KeyZ" && cleared !== null && !get()) {
          set(cleared);
          done();
          return true;
        }
        if (event.code !== "KeyA" || seen().length < 2 || from(one.area) || to(one.area) !== text(one.area).length) return false;
        chosen(true);
        return true;
      }
      function empty() {
        const was = get();
        focus(main);
        set("");
        cleared = was;
        done();
      }
      function overAll(event) {
        const far = event.ctrlKey || event.metaKey;
        if (far && ["KeyC", "KeyX"].includes(event.code)) {
          copy(get().trim());
          if (event.code === "KeyX") empty();
          return true;
        }
        if (far && ["KeyA", "KeyV"].includes(event.code)) return event.code === "KeyA";
        if (event.key === "Backspace" || event.key === "Delete") return empty(), true;
        if (far || event.altKey || event.key.length > 1) chosen(false); // a letter takes the place of all of it (beforeinput)
        return false;
      }

      /* Pasting ------------------------------------------------------------------------------------- */
      box.addEventListener("paste", (event) => {
        if (event.clipboardData?.files.length) return;
        const own = (event.clipboardData?.getData("text/plain") || "").replace(/\r\n?/g, "\n");
        if (box.classList.contains("all")) empty();
        const one = pieceOf(event.target) || active, into = one.code ? !text(one.area).trim() && one : opened(one);
        if (!into) {
          if (!one.code) pasted = { one, at: from(one.area), words: own };
          return;
        }
        // Code that comes with its own ``` around it brings its language.
        const parts = split(own.trim()), inside = parts.length === 3 && !parts[0].words && !parts[2].words && parts[1];
        if (inside && inside.info) Object.assign(into, { lang: langOf(inside.info), info: null });
        if (!inside && one.code) return;
        event.preventDefault();
        put(into.area, into.was = inside ? inside.code : own.replace(/\n+$/, "")); // the undo of the opening takes it back with the block
        place(into);
        done();
      });
      /* It is offered, and not done by itself. */
      function offer(what) {
        const fenced = what ? split(what.words).filter((part) => part.fence) : [];
        if (what && !fenced.length && !looksLikeCode(what.words)) what = null;
        if (!what && !found) return;
        found = what;
        offered.hidden = !what;
        const many = what && (fenced.length ? fenced.reduce((sum, part) => sum + count(part.code), 0) : count(what.words.trim()));
        offered.innerHTML = what ? `${icon("code")}<span>${escape(t("codeBlockPasted").replace("{lines}", lines(many)))}</span>` +
          `<button type="button" class="btn small primary" data-action="code-make">${escape(t("codeBlockMake"))}</button>` +
          `<button type="button" class="btn small" data-action="code-keep">${escape(t("codeBlockKeep"))}</button>` : "";
      }
      function answered(yes) {
        const { one, at, words: own } = found;
        offer(null);
        if (!yes) return focus(one.area);
        const parts = split(own).filter((part) => part.fence);
        const wanted = parts.length ? parts : [{ from: 0, to: own.length, code: own.replace(/^\n+|\s+$/g, "") }];
        let under = null;
        for (const part of wanted.reverse()) { // from below: what stands above stays where it was
          const all = text(one.area), begin = at + part.from;
          const made = make(one, all[begin - 1] === "\n" ? begin - 1 : begin, { lang: part.info ? langOf(part.info) : null, info: part.fence ? part.info : null, fence: part.fence, code: part.code },
            all.slice(at + part.to).replace(/^\n/, ""));
          under ||= made.under;
        }
        place(under, 0);
        return done();
      }

      /* What happens in it --------------------------------------------------------------------------- */
      box.addEventListener("input", (event) => {
        const one = pieceOf(event.target);
        if (telling || !one) return;
        const was = one.was, now = text(one.area), what = event.inputType === "insertFromPaste" ? pasted : null;
        one.was = now;
        pasted = null;
        if (was !== now) left = null;
        chosen(false);
        if (/^history/.test(event.inputType || "")) followed(one, was, now, event.inputType === "historyUndo");
        else if (was !== now) {
          forget();
          fresh = null;
          if (now) cleared = null;
          if (declined?.one === one) follow(was, now);
        }
        offer(on && what?.one === one ? what : null);
        fit();
        if (one.area === main) return;
        event.stopPropagation();
        tell();
      });
      /* The line that stays words is told by where it begins. */
      function follow(was, now) {
        let same = 0;
        while (same < declined.at && was[same] === now[same]) same++;
        if (same < declined.at) declined.at += now.length - was.length;
        if (!FENCE.test(now.slice(Math.max(0, declined.at)).split("\n", 1)[0])) declined = null;
      }
      box.addEventListener("focusin", ({ target }) => {
        const one = pieceOf(target);
        if (one && !one.gone) active = one;
        fit();
        hint(main);
      });
      box.addEventListener("focusout", () => setTimeout(() => {
        if (box.contains(document.activeElement)) return;
        chosen(false);
        leaving = null;
        for (const { node } of row) node.classList.remove("leaving");
        fit();
        hint(main);
      }));
      const codeAt = (node) => row.find((one) => one.code && one.node.contains(node));
      box.addEventListener("mousedown", (event) => {
        const one = codeAt(event.target);
        chosen(false);
        left = null;
        if (event.target.matches("textarea") || (!one && event.target !== box)) return undefined;
        event.preventDefault(); // a press on a button, or beside the words, takes the caret nowhere else
        if (!one) return place(seen().at(-1));
        if (event.target.closest("button")) return undefined;
        if (!event.target.matches(".code-lines")) return focus(one.area);
        // The numbers are the code's edge: a press there goes to that line.
        const style = getComputedStyle(one.area), all = text(one.area).split("\n");
        const line = Math.floor((event.offsetY + one.area.scrollTop - parseFloat(style.paddingTop)) / parseFloat(style.lineHeight));
        return place(one, all.slice(0, Math.max(0, line)).reduce((sum, other) => sum + other.length + 1, 0));
      });
      box.addEventListener("wheel", (event) => {
        const one = event.target.matches(".code-lines") && !event.ctrlKey && codeAt(event.target), was = one && one.area.scrollTop;
        if (!one) return;
        one.area.scrollTop += event.deltaMode === 1 ? event.deltaY * 19 : event.deltaY;
        if (one.area.scrollTop !== was) event.preventDefault();
      }, { passive: false });
      let width = 0;
      new ResizeObserver(() => {
        if (box.clientWidth === width) return;
        width = box.clientWidth;
        if (row.length > 1) fit();
      }).observe(box);

      const field = {
        box, fit, insert, answered, drop, plain, remember,
        has: () => seen().length > 1,
        holds: (node) => box.contains(node) || offered.contains(node),
        blockOf: (node) => row.find((one) => one.code && one.node.contains(node)),
        name(one, value) {
          Object.assign(one, { lang: value, info: null });
          focus(one.area);
          done();
        },
        wide(one) {
          one.node.classList.toggle("wide");
          fit();
        },
        /* Settings changed: the colours of Markdown, and, again, whether there are blocks at all. */
        used(again) {
          for (const one of row) one.marks?.enable(colours);
          if (again) set(get(), true);
          else if (row.length > 1) requestAnimationFrame(fit); // the size of the letters may be another
        },
        out() {
          if (!active.code) return;
          active = active.gone ? seen().at(-1) : active.under;
          choose(active.area, 0);
        },
        hint: () => (pieceOf(document.activeElement)?.code ? (leaving ? "leave" : "code") : ""),
      };
      fields.set(main, field);
      if (text(main)) set(text(main), true);
      return field;
    }

    /* The page's side -------------------------------------------------------------------------------------------------- */
    let asked = null; // the block whose language is being chosen: {field, one}
    function langs(button, field, one) {
      const now = one.lang ?? one.guessed, item = (value, words) => `<button class="menu-item${now === value ? " selected" : ""}" data-action="code-lang" data-value="${value}"><span>${escape(words)}</span></button>`;
      asked = { field, one };
      popover(button, `<div class="menu-label">${escape(t("codeBlockLang"))}</div><div class="menu-list">${item("", t("codeBlockNone"))}${LANGS.map((name) => item(name, name)).join("")}</div>` +
        `<div class="menu-separator"></div><button class="menu-item" data-action="code-plain">${icon("list")}<span>${escape(t("codeBlockWords"))}<small>${escape(t("codeBlockWordsHelp"))}</small></span></button>`);
    }
    function copied(button, words) {
      copy(words);
      button.innerHTML = icon("check");
      button.classList.add("copied");
      clearTimeout(button._back);
      button._back = setTimeout(() => {
        button.innerHTML = icon("copy");
        button.classList.remove("copied");
      }, 1400);
    }
    function handle(action, data, button) {
      const field = [...fields.values()].find((one) => one.holds(button)), one = field?.blockOf(button), node = button.closest(".code-part");
      switch (action) {
        case "code-langs":
          langs(button, field, one);
          return true;
        case "code-lang":
        case "code-plain":
          closePopover();
          if (action === "code-lang") asked.field.name(asked.one, data.value);
          else asked.field.plain(asked.one);
          return true;
        case "code-copy":
          copied(button, one ? text(one.area) : node.querySelector("code").textContent);
          return true;
        case "code-drop": {
          const again = field.drop(one);
          if (again) toast(t("codeBlockGone"), false, GONE, [{ words: t("codeBlockBack"), run: again }]);
          return true;
        }
        case "code-more":
          if (one) field.wide(one);
          else {
            const folded = node.classList.toggle("folded");
            more(button, !folded, node.querySelector(".code-lines")._many);
            if (folded) node.scrollIntoView({ block: "nearest" });
          }
          return true;
        case "code-make":
        case "code-keep":
          field.answered(action === "code-make");
          return true;
        case "code-block":
          closePopover();
          fields.get(mainField()).insert();
          return true;
        default:
          return false;
      }
    }
    return {
      attach, handle, sent,
      on: () => on,
      has: (main) => !!fields.get(main)?.has(),
      hint: (main) => fields.get(main)?.hint() || "",
      /* The fences in this text that were written as words: its draft keeps them, for the window that opens it after this one (meant). */
      wordsOf(text) {
        for (const field of fields.values()) field.remember();
        return FENCED.test(text) ? split(text).flatMap((part) => (meant.has(part.whole) ? [part.whole] : [])) : [];
      },
      meant(words) { for (const one of words || []) meant.add(one); },
      /* Words are about to be put at the caret (a quotation, what was dictated): not into the code, but under it. */
      out: (main) => fields.get(main)?.out(),
      /* The switch in Settings, and the colours of Markdown while typing. */
      use(yes, marks) {
        const again = yes !== on;
        on = yes;
        colours = marks;
        for (const [main, field] of fields) if (main.isConnected) field.used(again);
      },
    };
  }
  return { create, whole, high };
})();
