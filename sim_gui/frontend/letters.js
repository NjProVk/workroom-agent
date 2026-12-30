/* The letters that this system has not. Windows, macOS and a Linux desktop have those of every language of the interface, the signs on its buttons
   and the emoji of an answer. A bare Linux (WSL, a minimal installation, a server with a browser) draws an empty box for each: in the list of languages
   on the first screen, and everywhere once such a language is chosen. The app has them with it (fonts/letters-*.woff2, made by scripts/letters.py), as
   the first family of every list of fonts, and a file is read only where the system has no such letters and something with them is on the screen. */
window.Letters = (function letters() {
  "use strict";
  const FAMILY = "Workroom letters";
  /* What each file is for: letters to try, any of which the system may lack (Urdu has some that a font for Arabic has not), and its range.
     A sign which is a picture only when the text asks for one (⚠) is among the signs, not among the emoji: it stays a letter. */
  const SCRIPTS = {
    arabic: ["عہ", "U+0600-06FF, U+0750-077F, U+0870-08FF, U+200C-200E, U+FB50-FDFF, U+FE70-FEFC"],
    armenian: ["Ա", "U+0530-058F, U+FB13-FB17"],
    bengali: ["ব", "U+0964-0965, U+0980-09FF, U+200C-200D, U+25CC"],
    devanagari: ["ह", "U+0900-097F, U+1CD0-1CF9, U+200C-200D, U+20B9, U+25CC, U+A8E0-A8FF"],
    emoji: ["✅😀", "U+200D, U+20E3, U+231A-231B, U+23E9-23EC, U+23F0, U+23F3, U+25FD-25FE, U+2614-2615, U+2648-2653, U+267F, U+2693, U+26A1, U+26AA-26AB, U+26BD-26BE, " +
      "U+26C4-26C5, U+26CE, U+26D4, U+26EA, U+26F2-26F3, U+26F5, U+26FA, U+26FD, U+2705, U+270A-270B, U+2728, U+274C, U+274E, U+2753-2755, U+2757, U+2795-2797, " +
      "U+27B0, U+27BF, U+2B1B-2B1C, U+2B50, U+2B55, U+FE0F, U+1F000-1FAFF, U+E0020-E007F"],
    georgian: ["ა", "U+10A0-10FF, U+1C90-1CBF, U+2D00-2D2F"],
    hangul: ["한", "U+1100-11FF, U+3130-318F, U+AC00-D7A3"],
    han: ["语か", "U+3000-312F, U+31F0-31FF, U+4E00-9FFF, U+FF00-FFEF"],
    signs: ["✓⚠▾↻⌘", "U+2070-209F, U+2190-2319, U+231C-23E8, U+23ED-23EF, U+23F1-23F2, U+23F4-25FC, U+25FF-2613, U+2616-2647, U+2654-267E, U+2680-2692, U+2694-26A0, U+26A2-26A9, " +
      "U+26AC-26BC, U+26BF-26C3, U+26C6-26CD, U+26CF-26D3, U+26D5-26E9, U+26EB-26F1, U+26F4, U+26F6-26F9, U+26FB-26FC, U+26FE-2704, U+2706-2709, U+270C-2727, U+2729-274B, " +
      "U+274D, U+274F-2752, U+2756, U+2758-2794, U+2798-27AF, U+27B1-27BE, U+27C0-2B1A, U+2B1D-2B4F, U+2B51-2B54, U+2B56-2BFF"],
    thai: ["ก", "U+0E01-0E5B, U+200C-200D, U+25CC"],
  };
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 32;
  const pen = canvas.getContext("2d", { willReadFrequently: true });
  function picture(letter) {
    pen.clearRect(0, 0, 32, 32);
    pen.font = "22px sans-serif";
    pen.fillText(letter, 4, 24);
    return pen.getImageData(0, 0, 32, 32).data.join();
  }
  /* Drawn, and not as the box that stands for all that no font has: such as this one, which is no letter at all. */
  const drawn = (letter) => picture(letter) !== picture("\u0378");

  /* Which files are needed here. Elsewhere than on Linux nobody has to look: it would only take time at the start. */
  const missing = (platform = navigator.platform, has = drawn) =>
    /linux|bsd/i.test(platform) && !/android/i.test(navigator.userAgent) ? Object.keys(SCRIPTS).filter((name) => [...SCRIPTS[name][0]].some((letter) => !has(letter))) : [];
  // A line with such letters is as high as any other: the fonts themselves ask for more.
  const face = (name, source) => `@font-face{font-family:"${FAMILY}";src:url("${source}") format("woff2");unicode-range:${SCRIPTS[name][1]};` +
    "font-display:block;ascent-override:100%;descent-override:30%;line-gap-override:0%}";
  const file = (name) => `fonts/letters-${name}.woff2`;
  const brought = missing();
  if (brought.length) document.head.append(Object.assign(document.createElement("style"), { textContent: brought.map((name) => face(name, file(name))).join("\n") }));

  /* The same for a frame that may load nothing (extension.html, visual.html): the letters which that text has, with their files in the style itself.
     Asked at every news a frame is told, so each style, of megabytes, is written once and is the same one afterwards. */
  const ranges = Object.fromEntries(brought.map((name) => [name, new RegExp("[" + SCRIPTS[name][1].replace(/U\+/g, "").replace(/[0-9A-F]+/g, "\\u{$&}").replace(/, /g, "") + "]", "u")]));
  const once = (make, kept = new Map()) => (key) => (kept.has(key) || kept.set(key, make(key)), kept.get(key));
  const read = once(async (name) => {
    try {
      const reader = new FileReader(), whole = new Promise((done) => { reader.onload = () => done(reader.result); });
      reader.readAsDataURL(await (await fetch(file(name))).blob());
      return face(name, await whole);
    } catch { return ""; }
  });
  const written = once(async (names) => (await Promise.all(names.split(" ").filter(Boolean).map(read))).join("\n"));
  const inside = (text) => written(brought.filter((name) => ranges[name].test(text)).join(" "));

  /* A tooltip is drawn by the system itself, with its own letters. Here the page draws those that it cannot: the words are taken from the button
     while the pointer is over it, or both would be seen, and given back the moment it leaves. After a press there is none until then. */
  function tips() {
    const tip = Object.assign(document.createElement("div"), { className: "letters-tip", popover: "manual", ariaHidden: "true" });
    let over = null, words = "", timer = 0, pressed = null;
    function end() {
      clearTimeout(timer);
      tip.remove();
      if (over && !over.title) over.title = words;
      over = null;
    }
    function show(x, y) {
      tip.textContent = words;
      document.body.append(tip);
      tip.showPopover();
      const { page } = window.UiZoom, below = page(y) + 20;
      tip.style.left = Math.max(8, Math.min(page(x), page(innerWidth) - tip.offsetWidth - 8)) + "px";
      tip.style.top = (below + tip.offsetHeight + 8 < page(innerHeight) ? below : page(y) - tip.offsetHeight - 8) + "px";
    }
    addEventListener("pointermove", ({ target, clientX, clientY }) => {
      const node = target.closest?.("[title]");
      if (node !== pressed) pressed = null;
      if (node !== over) {
        end();
        if (pressed || !node || !brought.some((name) => ranges[name].test(node.title))) return;
        [over, words] = [node, node.title];
        node.title = "";
      }
      if (!over || tip.isConnected) return;
      clearTimeout(timer);
      timer = setTimeout(show, 500, clientX, clientY);
    });
    addEventListener("pointerdown", ({ target }) => { end(); pressed = target.closest?.("[title]"); }, true);
    for (const name of ["keydown", "wheel", "blur"]) addEventListener(name, end, true);
    document.documentElement.addEventListener("pointerleave", end);
  }
  if (brought.length) tips();
  return { FAMILY, SCRIPTS, missing, brought, inside };
})();
