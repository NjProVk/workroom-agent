/* The letters that this system has not. Windows, macOS and a Linux desktop have those of every language of the interface, the signs on its buttons
   and the emoji of an answer. A bare Linux (WSL, a minimal installation, a server with a browser) draws an empty box for each: in the list of languages
   on the first screen, and everywhere once such a language is chosen. The app has them with it (fonts/letters-*.woff2, made by scripts/letters.py), as
   the first family of every list of fonts, and a file is read only where the system has no such letters and something with them is on the screen. */
window.Letters = (function letters() {
  "use strict";
  /* The digits of 1️⃣ are the digits of every number: their file is the last family of each list, and is asked only for what the others have not. */
  const FAMILY = "Workroom letters", LAST = "Workroom keycaps";
  /* What each file is for: letters to try, any of which the system may lack (Urdu has some that a font for Arabic has not), and what is in it, which
     scripts/letters.py writes here. A sign which is a picture only when the text asks for one (⚠) is among the signs, not among the emoji: it stays a letter. */
  const SCRIPTS = {
    arabic: ["عہ", "U+0600-06FF, U+0750-077F, U+0870-088E, U+0890-0891, U+0898-08FF, U+200C-200E, U+FB50-FBC2, U+FBD3-FD8F, U+FD92-FDC7, U+FDCF, U+FDF0-FDFF, " +
      "U+FE70-FE74, U+FE76-FEFC"],
    armenian: ["Ա", "U+0531-0556, U+0559-058A, U+058D-058F, U+FB13-FB17"],
    bengali: ["ব", "U+0964-0965, U+0980-0983, U+0985-098C, U+098F-0990, U+0993-09A8, U+09AA-09B0, U+09B2, U+09B6-09B9, U+09BC-09C4, U+09C7-09C8, U+09CB-09CE, U+09D7, " +
      "U+09DC-09DD, U+09DF-09E3, U+09E6-09FE, U+200C-200D, U+25CC"],
    devanagari: ["ह", "U+0900-097F, U+1CD0-1CF6, U+1CF8-1CF9, U+200C-200D, U+20B9, U+25CC, U+A8E0-A8FF"],
    emoji: ["✅", "U+200D, U+231A-231B, U+23E9-23EC, U+23F0, U+23F3, U+25FD-25FE, U+2614-2615, U+261D, U+2620, U+2640, U+2642, U+2648-2653, U+267F, U+2693, U+2695-2696, " +
      "U+26A1, U+26A7, U+26AA-26AB, U+26BD-26BE, U+26C4-26C5, U+26CE, U+26D3-26D4, U+26EA, U+26F2-26F3, U+26F5, U+26F9-26FA, U+26FD, U+2705, U+2708, " +
      "U+270A-270D, U+2728, U+2744, U+274C, U+274E, U+2753-2755, U+2757, U+2764, U+2795-2797, U+27A1, U+27B0, U+27BF, U+2B1B-2B1C, U+2B50, U+2B55, U+1F004, " +
      "U+1F0CF, U+1F170-1F171, U+1F17E-1F17F, U+1F18E, U+1F191-1F19A, U+1F1E6-1F1FF, U+1F201-1F202, U+1F21A, U+1F22F, U+1F232-1F23A, U+1F250-1F251, " +
      "U+1F300-1F321, U+1F324-1F393, U+1F396-1F397, U+1F399-1F39B, U+1F39E-1F3F0, U+1F3F3-1F3F5, U+1F3F7-1F4FD, U+1F4FF-1F53D, U+1F549-1F54E, U+1F550-1F567, " +
      "U+1F56F-1F570, U+1F573-1F57A, U+1F587, U+1F58A-1F58D, U+1F590, U+1F595-1F596, U+1F5A4-1F5A5, U+1F5A8, U+1F5B1-1F5B2, U+1F5BC, U+1F5C2-1F5C4, " +
      "U+1F5D1-1F5D3, U+1F5DC-1F5DE, U+1F5E1, U+1F5E3, U+1F5E8, U+1F5EF, U+1F5F3, U+1F5FA-1F64F, U+1F680-1F6C5, U+1F6CB-1F6D2, U+1F6D5-1F6D9, U+1F6DC-1F6E5, " +
      "U+1F6E9, U+1F6EB-1F6EC, U+1F6F0, U+1F6F3-1F6FC, U+1F7E0-1F7EB, U+1F7F0, U+1F90C-1F93A, U+1F93C-1F945, U+1F947-1F9FF, U+1FA70-1FA7C, U+1FA80-1FAC6, " +
      "U+1FAC8, U+1FACC-1FADD, U+1FADF-1FAEB, U+1FAEF-1FAFA, U+E0030-E0039, U+E0061-E007A, U+E007F"],
    georgian: ["ა", "U+10A0-10C5, U+10C7, U+10CD, U+10D0-10FF, U+1C90-1CBA, U+1CBD-1CBF, U+2D00-2D25, U+2D27, U+2D2D"],
    han: ["语か", "U+3000-303F, U+3041-3096, U+3099-30FF, U+3105-312F, U+31F0-31FF, U+4E00-9FEF, U+FF01-FF9F, U+FFA1-FFBE, U+FFC2-FFC7, U+FFCA-FFCF, U+FFD2-FFD7, " +
      "U+FFDA-FFDC, U+FFE0-FFE6, U+FFE8-FFEE"],
    hangul: ["한", "U+1100-11FF, U+3131-318E, U+AC00-D7A3"],
    keycaps: ["✅", "U+0023, U+002A, U+0030-0039, U+20E3"],
    signs: ["✓⚠▾↻⌘", "U+2070-2071, U+207A-207E, U+208A-208E, U+2095-209C, U+2196-21A7, U+21A9-21D3, U+21D5-2201, U+2203-2205, U+2207-220E, U+2210, U+2213-2214, " +
      "U+2216-2218, U+221B-221D, U+2220-2228, U+222A, U+222C-2247, U+2249-225F, U+2263, U+2266-2301, U+2303-230F, U+2311, U+2318-2319, U+231C-231F, " +
      "U+2324-2328, U+232B-232C, U+2373-2375, U+237A, U+237D, U+2387, U+2394, U+239B-23AE, U+23CE-23CF, U+23E3, U+23E5, U+23E8, U+2422-2423, U+2460-2469, " +
      "U+256D-257F, U+2581-2583, U+2585-2587, U+2589-258B, U+258D-258F, U+2594-259F, U+25A2-25A9, U+25AD-25B1, U+25B3-25B9, U+25BB, U+25BD-25C3, " +
      "U+25C5-25C9, U+25CD-25CE, U+25DA-25E5, U+25E7-25FC, U+25FF-2613, U+2616-261C, U+261E-261F, U+2621-2639, U+263D-263E, U+2654-265F, U+2661-2662, " +
      "U+2664, U+2667-2668, U+266D-266E, U+2670-267E, U+2680-2692, U+2694, U+2697-269C, U+269E-26A0, U+26A2-26A6, U+26A8-26A9, U+26AC-26B8, U+26C0-26C3, " +
      "U+26E2, U+2701-2704, U+2706-2707, U+2709, U+270E-2727, U+2729-2743, U+2745-274B, U+274D, U+274F-2752, U+2756, U+2758-275E, U+2761-2763, U+2765-2794, " +
      "U+2798-27A0, U+27A2-27AF, U+27B1-27BE, U+27C5-27C6, U+27E0, U+27E6-27EB, U+27F0-28FF, U+2906-2907, U+290A-290B, U+2940-2941, U+2983-2984, " +
      "U+29CE-29D5, U+29EB, U+29FA-29FB, U+2A00-2A02, U+2A0C-2A1C, U+2A2F, U+2A6A-2A6B, U+2A7D-2AA0, U+2AAE-2ABA, U+2AF9-2AFA, U+2B00-2B1A, U+2B1F-2B24, " +
      "U+2B53-2B54"],
    thai: ["ก", "U+0E01-0E3A, U+0E3F-0E5B, U+200C-200D, U+25CC"],
  };
  const NONE = "\u0378"; // no letter at all: what stands for it stands for all that no font has
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 32;
  const pen = canvas.getContext("2d", { willReadFrequently: true });
  function picture(letter) {
    pen.clearRect(0, 0, 32, 32);
    pen.font = "22px sans-serif";
    pen.fillText(letter, 4, 24);
    return pen.getImageData(0, 0, 32, 32).data.join();
  }
  // Firefox writes the number of the letter into its box: no two look the same, and all are as wide.
  const numbered = /firefox/i.test(navigator.userAgent), width = (letter) => pen.measureText(letter).width;
  const drawn = (letter) => picture(letter) !== picture(NONE) && !(numbered && width(letter) === width(NONE));

  /* Which files are needed here. Elsewhere than on Linux nobody has to look: it would only take time at the start. Where there is not a single font
     Chrome has nothing to draw with until a file is read, and ends. */
  const missing = (platform = navigator.platform, has = drawn) =>
    /linux|bsd/i.test(platform) && !/android/i.test(navigator.userAgent) && width("A") ? Object.keys(SCRIPTS).filter((name) => [...SCRIPTS[name][0]].some((letter) => !has(letter))) : [];
  // A line with such letters is as high as any other: the fonts themselves ask for more.
  const face = (name, source) => `@font-face{font-family:"${name === "keycaps" ? LAST : FAMILY}";src:url("${source}") format("woff2");unicode-range:${SCRIPTS[name][1]};` +
    "font-display:block;ascent-override:100%;descent-override:30%;line-gap-override:0%}";
  const file = (name) => `fonts/letters-${name}.woff2`;
  const brought = missing();
  if (brought.length) document.head.append(Object.assign(document.createElement("style"), { textContent: brought.map((name) => face(name, file(name))).join("\n") }));
  // Of the last family the browser keeps a box that it has drawn before the file was read: it is read now.
  if (brought.includes("keycaps")) document.fonts.load(`16px "${LAST}"`, "1");
  /* A list of fonts with these around it. */
  const around = (fonts) => `"${FAMILY}", ${fonts}, "${LAST}"`;

  /* The same for a frame that may load nothing (extension.html, visual.html): the letters which that text has, with their files in the style itself.
     Asked at every news a frame is told, so each style, of megabytes, is written once and is the same one afterwards. */
  const ranges = Object.fromEntries(brought.filter((name) => name !== "keycaps").map((name) =>
    [name, new RegExp("[" + SCRIPTS[name][1].replace(/U\+/g, "").replace(/[0-9A-F]+/g, "\\u{$&}").replace(/, /g, "") + "]", "u")]));
  const needed = (text) => Object.keys(ranges).filter((name) => ranges[name].test(text));
  const once = (make, kept = new Map()) => (key) => (kept.has(key) || kept.set(key, make(key)), kept.get(key));
  const read = once(async (name) => {
    try {
      const reader = new FileReader(), whole = new Promise((done) => { reader.onload = () => done(reader.result); });
      reader.readAsDataURL(await (await fetch(file(name))).blob());
      return face(name, await whole);
    } catch { return ""; }
  });
  const written = once(async (names) => (await Promise.all(names.split(" ").filter(Boolean).map(read))).join("\n"));
  const inside = (text) => written(needed(text).join(" "));

  /* A tooltip is drawn by the system itself, with its own letters. Here the page draws those that it cannot: the words are taken from the button
     while the pointer is over it, or both would be seen, and given back the moment it leaves. After a press there is none until then. */
  function tips() {
    const tip = Object.assign(document.createElement("div"), { className: "letters-tip", popover: "manual", ariaHidden: "true" });
    let over = null, words = "", named = false, timer = 0, watch = 0, pressed = null;
    function end() {
      clearTimeout(timer);
      clearInterval(watch);
      tip.remove();
      if (over && !over.title) over.title = words;
      if (over && named) over.ariaLabel = null;
      over = null;
    }
    function begin(node) {
      over = node;
      words = node.title;
      // For some buttons it is their name as well.
      named = !node.ariaLabel && !node.textContent.trim();
      if (named) node.ariaLabel = words;
      node.title = "";
      watch = setInterval(() => over.isConnected || end(), 300); // drawn anew without it, under a pointer that rests
    }
    function show(x, y) {
      tip.textContent = words;
      document.body.append(tip);
      tip.showPopover();
      const { page } = window.UiZoom, below = page(y) + 20;
      tip.style.left = Math.max(8, Math.min(page(x), page(innerWidth) - tip.offsetWidth - 8)) + "px";
      tip.style.top = Math.max(8, below + tip.offsetHeight + 8 < page(innerHeight) ? below : page(y) - tip.offsetHeight - 8) + "px";
    }
    addEventListener("pointermove", ({ target, clientX, clientY }) => {
      const node = target.closest?.("[title]");
      if (node !== pressed) pressed = null;
      if (node !== over) {
        end();
        if (pressed || !node || !needed(node.title).length) return;
        begin(node);
      }
      if (!over || tip.isConnected) return;
      clearTimeout(timer);
      timer = setTimeout(show, 500, clientX, clientY);
    });
    addEventListener("pointerout", ({ relatedTarget }) => { if (over && !over.contains(relatedTarget)) end(); }); // into a frame there is no move to be seen
    addEventListener("pointerdown", ({ target }) => { end(); pressed = target.closest?.("[title]"); }, true);
    for (const name of ["keydown", "wheel", "blur"]) addEventListener(name, end, true);
  }
  if (brought.length) tips();
  return { FAMILY, LAST, SCRIPTS, missing, brought, around, inside };
})();
