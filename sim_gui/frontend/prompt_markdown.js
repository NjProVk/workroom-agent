/* Markdown in the prompt box while typing. The textarea stays the editor (caret, selection,
   undo, IME, paste all native); a mirror behind it draws the same text with markdown colours.
   Only colours, backgrounds and a hairline stroke for bold are used, so every character keeps
   its width and the text under the caret is exactly where the caret is. */
"use strict";
window.PromptMarkdown = (() => {
  // Past this size the prompt is plain again: colouring it on every key would cost more than it gives.
  const LIMIT = 30000;
  const STYLE = ["fontFamily", "fontSize", "fontWeight", "fontStyle", "lineHeight", "letterSpacing", "wordSpacing",
    "tabSize", "textIndent", "textTransform", "paddingTop", "paddingRight", "paddingBottom", "paddingLeft"];
  const escape = (text) => text.replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" })[c]);
  const mark = (text) => `<span class="md-mark">${text}</span>`;

  /* Emphasis inside one line of already escaped text; the markers stay visible, dimmed. */
  function emphasis(html) {
    return html
      .replace(/\[([^\]\n]+)\]\(([^)\s]+)\)/g, (_, label, url) =>
        `<span class="md-link">${mark("[")}${label}${mark("](")}<span class="md-url">${url}</span>${mark(")")}</span>`)
      .replace(/(\*\*|__)(?=\S)(.+?)(?<=\S)\1/g, (_, m, body) => `${mark(m)}<span class="md-strong">${body}</span>${mark(m)}`)
      .replace(/(^|[^*\w])([*_])(?=[^\s*_])([^*_\n]+?)(?<=\S)\2(?![*\w])/g,
        (_, before, m, body) => `${before}${mark(m)}<span class="md-em">${body}</span>${mark(m)}`)
      .replace(/~~(?=\S)(.+?)(?<=\S)~~/g, (_, body) => `${mark("~~")}<span class="md-strike">${body}</span>${mark("~~")}`);
  }

  /* One line outside a code block: `code` spans first, so nothing inside them is touched. */
  function inline(text) {
    const parts = text.split(/(`+)(.+?)\1/);
    let html = "";
    for (let index = 0; index < parts.length; index += 3) {
      html += emphasis(escape(parts[index]));
      if (parts[index + 1] !== undefined)
        html += `<span class="md-inline-code">${escape(parts[index + 1] + parts[index + 2] + parts[index + 1])}</span>`;
    }
    return html;
  }

  function render(value) {
    const out = [];
    let fence = null;
    for (const line of value.split("\n")) {
      const marker = line.match(/^(\s{0,3})(`{3,}|~{3,})(.*)$/);
      if (fence) {
        if (marker && marker[2][0] === fence[0] && marker[2].length >= fence.length && !marker[3].trim()) {
          out.push(`<span class="md-fence">${escape(line)}</span>`);
          fence = null;
        } else out.push(`<span class="md-code">${escape(line)}</span>`);
        continue;
      }
      let match;
      if (marker) {
        fence = marker[2];
        out.push(`<span class="md-fence">${escape(marker[1] + marker[2])}</span><span class="md-lang">${escape(marker[3])}</span>`);
      } else if ((match = line.match(/^(\s{0,3}#{1,6})(\s.*|)$/))) {
        out.push(mark(escape(match[1])) + `<span class="md-heading">${inline(match[2])}</span>`);
      } else if ((match = line.match(/^(\s*(?:>\s?)+)(.*)$/))) {
        out.push(mark(escape(match[1])) + `<span class="md-quote">${inline(match[2])}</span>`);
      } else if (/^\s{0,3}([-*_])(\s*\1){2,}\s*$/.test(line)) {
        out.push(mark(escape(line)));
      } else if ((match = line.match(/^(\s*)([-*+]|\d{1,9}[.)])(\s+)(.*)$/))) {
        out.push(`${escape(match[1])}<span class="md-list">${escape(match[2])}</span>${escape(match[3])}${inline(match[4])}`);
      } else out.push(inline(line));
    }
    return out.join("\n");
  }

  /* textarea: the prompt; its parent holds the mirror. */
  function attach(textarea) {
    const field = textarea.parentElement;
    const mirror = field.querySelector(".prompt-mirror");
    const text = document.createElement("div");
    text.className = "prompt-mirror-text";
    mirror.append(text);
    let enabled = false,
      queued = false,
      shown = null;

    function sync() {
      const style = getComputedStyle(textarea);
      for (const key of STYLE) mirror.style[key] = style[key];
      // clientWidth leaves out a scrollbar, as the textarea's own text does.
      mirror.style.width = textarea.clientWidth + "px";
      // Read from right to left, the textarea has its scrollbar on the left, before the text.
      mirror.style.left = textarea.clientLeft - parseFloat(style.borderLeftWidth) + "px";
      mirror.style.height = textarea.clientHeight + "px";
      mirror.scrollTop = textarea.scrollTop;
      mirror.scrollLeft = textarea.scrollLeft;
    }
    function draw() {
      queued = false;
      const value = OwnText.text(textarea); // what is drawn is this one's own, not the whole message
      const live = enabled && value.length <= LIMIT && /[`*_#>~\[\-+|]|\d[.)]/.test(value);
      field.classList.toggle("md-live", live);
      if (!live) {
        if (shown !== null) text.innerHTML = "";
        shown = null;
        return;
      }
      if (value !== shown) {
        // A last empty line still takes a line in the textarea.
        text.innerHTML = render(value) + (value.endsWith("\n") ? "​" : "");
        shown = value;
      }
      sync();
    }
    function schedule() {
      if (!queued) {
        queued = true;
        requestAnimationFrame(draw);
      }
    }
    // Code sets the prompt in many places (drafts, prompts, edits); every write redraws.
    const before = Object.getOwnPropertyDescriptor(textarea, "value") || Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value");
    Object.defineProperty(textarea, "value", {
      configurable: true,
      get() {
        return before.get.call(this);
      },
      set(value) {
        before.set.call(this, value);
        schedule();
      },
    });
    for (const change of ["input", "drawn"]) textarea.addEventListener(change, schedule);
    textarea.addEventListener("scroll", () => {
      mirror.scrollTop = textarea.scrollTop;
      mirror.scrollLeft = textarea.scrollLeft;
    });
    new ResizeObserver(() => enabled && sync()).observe(textarea);
    return {
      enable(value) {
        enabled = !!value;
        schedule();
      },
      refresh: schedule,
    };
  }

  return { attach, render };
})();
