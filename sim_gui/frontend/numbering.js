/* A list in a field goes on by itself: a new line after "1. milk" begins with "2. ", after "- milk" with "- ". A new line in an item with
   nothing in it ends the list, a Backspace right after a mark takes it whole. The console does the same (console/numbering.py), and one
   table checks both (tests/test_numbering.py). */
(function numbering() {
  "use strict";
  // The indent, the number and what stands after it, or a dash and a box to tick. "1.milk" is an item too, "1.5 kg" and "2026. A year" are not.
  const ITEM = /^([ \t]*)(?:(\p{Nd}{1,3})([.)](?:[ \t]+|(?=[\p{L}"'«“„(\[*_`]|$))|、[ \t]*)|([-*•][ \t]+)(\[[ xX]\][ \t]+)?)/u;
  const FENCE = /^[ \t]*(?:```|~~~)/gm;
  let begun = null;  // the field as it was before a new line
  let fresh = null;  // the field as the last mark left it
  let was = "";      // the words before an undo or a redo
  let quiet = false; // the changes are ours: the page hears of them once, when all is done
  let steps = [];    // what the browser may keep as several changes and an undo takes as one: the new line, the mark, the numbers below

  const beginOf = (text, at) => text.slice(0, at).lastIndexOf("\n") + 1;
  const lineOf = (text, at) => text.slice(at).split("\n", 1)[0];
  function digits(number) {
    let zero = number.codePointAt(0);
    while (/\p{Nd}/u.test(String.fromCodePoint(zero - 1))) zero -= 1;
    return { zero, is: [...number].reduce((sum, sign) => sum * 10 + sign.codePointAt(0) - zero, 0) };
  }
  /* The number that comes after this one, in the digits it is written in. */
  function moved(number, by) {
    const { zero, is } = digits(number);
    return [...String(is + by)].map((sign) => String.fromCodePoint(zero + Number(sign))).join("");
  }
  /* What stands under this place, up to the last number that went on from this item: each is one more, or one less. */
  function below(text, place, [, indent, number, sign], by) {
    let words = "", end = place, at = place, due = number && digits(number).is + 1;
    while (number && (at = text.indexOf("\n", at) + 1)) {
      const line = lineOf(text, at), found = ITEM.exec(line);
      if (line.trim() && line.search(/[^ \t]/) < indent.length) break;
      if (!found?.[2] || found[1] !== indent || found[3][0] !== sign[0]) continue;
      if (digits(found[2]).is !== due) break;
      words += text.slice(end, at + indent.length) + moved(found[2], by);
      end = at + indent.length + found[2].length;
      due += 1;
    }
    return { words, end };
  }
  /* Done as typing is, so that an undo knows of it. */
  function quietly(...command) {
    quiet = true;
    document.execCommand(...command);
    quiet = false;
  }
  function put(field, from, to, words) {
    if (from === to && !words) return;
    const top = field.scrollTop;
    if (field.selectionStart !== from || field.selectionEnd !== to) field.setSelectionRange(from, to);
    quietly(words ? "insertText" : "delete", false, words);
    field.scrollTop = top; // for a moment the field was shorter
  }
  function renumbered(field, item, by, before, from, between = []) {
    const at = field.selectionStart, marked = field.value, { words, end } = below(marked, at, item, by);
    put(field, at, end, words);
    if (words) field.setSelectionRange(at, at);
    if (steps[0]?.field !== field) steps = [];
    steps = [...steps.slice(-39), { field, before, from, between: words ? [...between, marked] : between, after: field.value, at }];
  }
  /* The line of this place with no mark, and the numbers below it as if it had never been there. */
  function without(field, at) {
    const before = field.value, begin = beginOf(before, at), item = ITEM.exec(lineOf(before, begin));
    put(field, begin, begin + item[0].length, "");
    renumbered(field, item, -1, before, at);
    field.dispatchEvent(new InputEvent("input", { bubbles: true, inputType: "deleteContentBackward" }));
  }
  /* The browser has taken one change back (or made it again): the rest of the same step goes with it. */
  function stepped(field, back) {
    const [begin, end] = back ? ["after", "before"] : ["before", "after"];
    for (let left = was, now = field.value; left !== now; left = now, now = field.value) {
      const step = steps.find((one) => one.field === field && [one[begin], ...one.between].includes(left) && [one[end], ...one.between].includes(now));
      if (!step) return;
      if (now === step[end]) return field.setSelectionRange(...(back ? [step.from, step.from] : [step.at, step.at]));
      quietly(back ? "undo" : "redo");
    }
  }

  const fenced = (text, at) => (text.slice(0, at).match(FENCE) || []).length % 2 === 1;
  const ours = (event) => !event.isComposing && event.target.matches?.("textarea:not(#term-line)");
  document.addEventListener("beforeinput", (event) => {
    begun = null;
    was = event.target.value;
    if (!ours(event) || event.defaultPrevented) return;
    const field = event.target, text = field.value, at = field.selectionStart, chosen = at !== field.selectionEnd;
    if (event.inputType === "deleteContentBackward" && !chosen && fresh?.field === field && fresh.at === at && fresh.text === text) {
      event.preventDefault();
      without(field, at);
    } else if (event.inputType === "insertLineBreak") {
      const begin = beginOf(text, at), item = !chosen && begin && ITEM.exec(lineOf(text, begin));
      const over = item && at >= begin + item[0].length && !lineOf(text, begin).slice(item[0].length).trim();
      if (over && ITEM.test(lineOf(text, beginOf(text, begin - 1))) && !fenced(text, begin)) {
        event.preventDefault();
        without(field, at);
      } else begun = { field, text, at };
    }
  });
  // Before anyone else: the page hears of the new line when its mark is there already.
  window.addEventListener("input", (event) => {
    if (quiet) return event.stopImmediatePropagation();
    const field = event.target;
    if (event.inputType === "historyUndo" || event.inputType === "historyRedo") return stepped(field, event.inputType === "historyUndo");
    if (event.inputType !== "insertLineBreak" || begun?.field !== field) return;
    // The browser has made the new line itself, and shows it: a field that is longer than its place scrolls to it.
    const { text: before, at: from } = begun, broken = field.value, at = field.selectionStart, begin = beginOf(broken, at - 1);
    begun = null;
    const item = fenced(broken, begin) ? null : ITEM.exec(broken.slice(begin, at - 1));
    if (!item) return;
    const [, indent, number, sign, dash, box] = item, mark = indent + (number ? moved(number, 1) + sign : dash + (box ? "[ ]" + box.slice(3) : ""));
    if (field.maxLength >= 0 && broken.length + mark.length + 9 > field.maxLength) return;
    put(field, at, at, mark);
    renumbered(field, item, 1, before, from, [broken]);
    fresh = { field, at: field.selectionStart, text: field.value };
  }, true);
})();
