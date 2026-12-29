/* A textarea by itself. The message's field is made of several (code_blocks.js), and the first of them answers for all: whoever works on
   one piece alone (the numbering of lists, the colours of Markdown) reads and writes it through here. */
window.OwnText = (() => {
  "use strict";
  const { value, selectionStart, selectionEnd } = Object.getOwnPropertyDescriptors(HTMLTextAreaElement.prototype);
  const { setSelectionRange, setRangeText, select } = HTMLTextAreaElement.prototype;
  return {
    text: (area) => value.get.call(area),
    from: (area) => selectionStart.get.call(area),
    to: (area) => selectionEnd.get.call(area),
    choose: (area, begin, end = begin, way = undefined) => setSelectionRange.call(area, begin, end, way),
    chooseAll: (area) => select.call(area),
    replace: (area, words, begin, end, mode) => setRangeText.call(area, words, begin, end, mode),
    focus: (area) => HTMLElement.prototype.focus.call(area, { preventScroll: true }),
    /* Written by the app: whoever draws the same words behind them (prompt_markdown.js) is told. */
    put(area, words) {
      value.set.call(area, words);
      area.dispatchEvent(new Event("drawn"));
    },
  };
})();
