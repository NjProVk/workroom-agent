"use strict";
/* Which way the page is read: Arabic and Urdu turn it round (applyTheme in app.js sets `dir`). The
   styles say start and end, so they turn by themselves (tests/test_mirror.py); this is for what a
   script writes as one line of text: an arrow between two things points along the line, and numbers
   with a sign or a slash, a path or a key are set apart, or their signs would change places. */
window.Way = (() => {
  const rtl = () => document.documentElement.dir === "rtl";
  // Unicode's isolates (U+2066...U+2069): nobody sees them, and only a turned page has them.
  const apart = (text, mark) => (rtl() ? mark + text + "\u2069" : String(text));
  /* The way of a piece of an answer, by its letters outside code: right to left when a third of
     them are of such a script, so that an Arabic sentence that begins with a product's name still
     reads as Arabic, and an English one that quotes an Arabic word as English. */
  const SCRIPT = /[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufeff]/;
  const EACH = new RegExp(SCRIPT.source, "g");
  function of(source) {
    if (!SCRIPT.test(source)) return "ltr";
    const words = source.replace(/```[\s\S]*?(?:```|$)|`[^`]*`|\]\([^)]*\)|https?:\S+/g, " ");
    const theirs = (words.match(EACH) || []).length;
    return theirs && theirs * 3 >= (words.match(/\p{L}/gu) || []).length ? "rtl" : "ltr";
  }
  /* A text of the interface in a page that is turned: what takes the place of {name} is a piece of
     its own, whatever it is, and a name in Latin letters keeps the signs at its ends (".env",
     "/skip", "login=", "Ctrl+`"), which would go to its other side among Arabic words. */
  const CALL = String.raw`[A-Za-z_][\w.]*\([^()<>${SCRIPT.source.slice(1, -1)}]+\)|[\w./-]*[-/_=]<\w+>[\w./-]*|\d[\d.,]*\s(?:[kKMGT]?i?B|[kMG]?Hz)\b`;  // edit_file(src/**), chat-<id>, 16 kHz
  const WHOLE = new RegExp(String.raw`(?<!\{)([≈~$#]?)(\{\w+\})(?!\})([%$]?)|\{"[^{}]*\}|(${CALL})|[^\s<>«»“”"'()[\]{}،؛${SCRIPT.source.slice(1, -1)}\u200e\u200f\u2066-\u2069]+`, "g");
  const SIGNED = /^(?:[…/.@~*#$+\-−–]+[\w…]|[≈<>]\d|\d.*[A-Za-z])|[\w):][/=+*#\\%↑↓←→]+$|\+\S$/;
  const kept = new Map();
  const whole = (line) => line.replace(WHOLE, (piece, before, name, after, call, at) => {
    if (name || piece[0] === "{") return `\u2068${piece}\u2069`;
    if (call) return `\u2066${piece}\u2069`;
    // "Ctrl+" with an Arabic word right after it: the two are one, read as the line is.
    if (piece.endsWith("+") && SCRIPT.test(line[at + piece.length] || "") && /\p{L}/u.test(line[at + piece.length])) return piece;
    const end = piece.match(/[.,:;!?…·]*$/)[0], word = piece.slice(0, piece.length - end.length);
    return SIGNED.test(word) && !/^\W*$/.test(word) ? `\u2066${word}\u2069${end}` : piece;
  });
  function text(line) {
    if (typeof line !== "string" || !rtl() || !SCRIPT.test(line)) return line;
    // Where a line goes by its first letter (names do, see styles.css), one that begins with a Latin word is still Arabic.
    if (!kept.has(line)) kept.set(line, (/^\P{L}*[^\P{L}\u0590-\u08ff\ufb1d-\ufeff]/u.test(line) ? "\u200f" : "") + whole(line));
    return kept.get(line);
  }
  return {
    rtl, of, text,
    /* A name, an address or a time inside a line: its own order, whatever stands around it. */
    apart: (part) => apart(part, "\u2068"),
    arrow: () => (rtl() ? "←" : "→"),
    /* a → b → c, each keeping its own direction. */
    along: (...parts) => (rtl() ? "\u200f" : "") + parts.map((part) => apart(part, "\u2068")).join(` ${rtl() ? "←" : "→"} `),
    /* "atlas · today · 3 files": the parts there are, each in its own order, one after another the
       way the page is read (the mark at the head says it where a line goes by its first letter). */
    dots: (...parts) => {
      const there = parts.filter(Boolean);
      return there.length && rtl() ? "\u200f" + there.map((part) => apart(part, "\u2068")).join(" · ") : there.join(" · ");
    },
    /* What is read from left to right whatever is around it. */
    ltr: (text) => apart(text, "\u2066"),
  };
})();
