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
  const JSON_TEXT = String.raw`\{"(?:[^{}\n]|\{[^{}\n]*\})*\}`;
  const WHOLE = new RegExp(String.raw`(?<!\{)([≈~$#]?)(\{\w+\})(?!\})([%$]?)|${JSON_TEXT}|(${CALL})|[^\s<>«»“”"'()[\]{}،؛${SCRIPT.source.slice(1, -1)}\u200e\u200f\u2066-\u2069]+`, "g");
  // Words in Latin letters one after another, "pytest -q", "/compact keep the details": a command, kept as one piece when a sign is in it.
  const LETTERS = String.raw`[^\s<>«»“”"'()[\]{}،؛${SCRIPT.source.slice(1, -1)}\u200e\u200f\u2066-\u2069]+`;
  const WORD = String.raw`(?=\S*[A-Za-z\d])${LETTERS}`;
  const RUN = new RegExp(String.raw`${CALL}|${JSON_TEXT}|((?:${WORD}(?= )(?:(?<![.,:;!?…])|(?<=[A-Z]:\\\S+)) )+${WORD}(?=$|[\s»”"')\]،؛]))|${LETTERS}`, "g");
  const SIGNED = /^(?:[…/.@~*#$+\-−–]+[\w…]|[≈<>]\d|\d.*[A-Za-z])|[\w):.][/=+*#\\%↑↓←→]+$|\+\S$/;
  /* A formula. Its numbers and signs would stand in the order of the words around them, and "5 + 2x = 9" would be
     drawn as "2x = 9 + 5", another equation. A letter or two is a variable; a longer word is one only when it is a
     function. What is parted by commas is a list and goes the way the sentence does. */
  const OF_FORMULA = String.raw`(?:\d+(?:[.,]\d+)*(?: (?:[cmk]?m|k?g|m[gl]|[sh]|min|[NJWVAK]|Hz|Pa|mol)[²³]?(?![A-Za-z]))?|(?<![A-Za-z])(?:sin|cos|tan|cot|log|ln|lim|sqrt|exp|mod)(?![A-Za-z]) ?|(?<![A-Za-z])[A-Za-zα-ωΑ-Ω]{1,2}(?![A-Za-z])|∞)`;
  const TERM = String.raw`[-−+±√(\[|]*${OF_FORMULA}(?:[(\[|√]*${OF_FORMULA}|[²³¹⁰⁴-⁹₀-₉'’%°)\]|])*`;
  const BETWEEN = String.raw`(?: ?[-+−±×·*/÷=≠<>≤≥≈^→]+ ?| : )`;
  const FORMULA = new RegExp(String.raw`${TERM}(?:${BETWEEN}${TERM})+(?: ?=)?`, "g");  // "3 + 4 = ?"
  // "-3", also where Arabic has written its "and" or "by" right before it; in "كوفيد-19" the stroke belongs to the word.
  const FORMULA_OR_SIGNED = new RegExp(String.raw`${FORMULA.source}|(?:(?<![\p{L}\d)])|(?<=(?<!\p{L})[وفبلك]))[-−+±√]+${TERM}`, "gu");
  /* The line in its pieces: what is a formula goes through `whole`, the rest through `other`. */
  function parted(line, formula, whole, other) {
    let out = "", from = 0;
    for (const { 0: piece, index } of line.matchAll(formula)) {
      out += other(line.slice(from, index)) + whole(piece);
      from = index + piece.length;
    }
    return out + other(line.slice(from));
  }
  const kept = new Map();
  const pieces = (line) => line.replace(WHOLE, (piece, before, name, after, call, at) => {
    if (name || piece[0] === "{") return `\u2068${piece}\u2069`;
    if (call) return `\u2066${piece}\u2069`;
    // "Ctrl+" with an Arabic word right after it: the two are one, read as the line is.
    if (piece.endsWith("+") && SCRIPT.test(line[at + piece.length] || "") && /\p{L}/u.test(line[at + piece.length])) return piece;
    const end = piece.match(/[.,:;!?…·]*$/)[0], word = piece.slice(0, piece.length - end.length);
    return SIGNED.test(word) && !/^\W*$/.test(word) ? `\u2066${word}\u2069${end}` : piece;
  });
  const whole = (line) => parted(line, FORMULA, (piece) => `\u2066${piece}\u2069`, commands);
  const commands = (line) => {
    let out = "", from = 0;
    for (const { 1: run, index } of line.matchAll(RUN)) {
      if (!run) continue;
      const end = run.match(/[.,:;!?…]*$/)[0], words = run.slice(0, run.length - end.length);
      if (!words.split(" ").some((word) => SIGNED.test(word))) continue;
      out += `${pieces(line.slice(from, index))}\u2066${words}\u2069${end}`;
      from = index + run.length;
    }
    return out + pieces(line.slice(from));
  };
  function text(line) {
    if (typeof line !== "string" || !rtl() || !SCRIPT.test(line)) return line;
    // Where a line goes by its first letter (names do, see styles.css), one that begins with a Latin word is still Arabic.
    if (!kept.has(line)) kept.set(line, whole(line).split("\n").map((one) => (SCRIPT.test(one) && /^\P{L}*[^\P{L}\u0590-\u08ff\ufb1d-\ufeff]/u.test(one) ? "\u200f" : "") + one).join("\n"));
    return kept.get(line);
  }
  const SAFE = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  const safe = (text) => text.replace(/[&<>"']/g, (sign) => SAFE[sign]);
  return {
    rtl, of, text,
    /* Words that a model, a book or a person wrote, ready for the page: their formulas keep their order in a line of
       Arabic, whichever way the page is read. The element is not in what is copied. */
    said: (words) => { const line = String(words ?? ""); return SCRIPT.test(line) ? parted(line, FORMULA_OR_SIGNED, (piece) => `<bdi dir="ltr">${safe(piece)}</bdi>`, safe) : safe(line); },
    /* The same where no element can be: an item of a list to choose from. */
    sheer: (words) => { const line = String(words ?? ""); return SCRIPT.test(line) || rtl() ? parted(line, FORMULA_OR_SIGNED, (piece) => `\u2066${piece}\u2069`, String) : line; },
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
    /* A time, with its day or without: read as the page is, and Urdu's "08:32 PM" whole inside it,
       or its PM would go to the other side of the hour, or to the time after it. */
    time: (said) => (rtl() ? apart(said.replace(/\d[\d:]*\s[AP]M/g, "\u2066$&\u2069"), "\u2067") : said),
  };
})();
