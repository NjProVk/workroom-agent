/* What the recorder and the player of a person's actions ask of a page (page_record.py, page_replay.py), on top of
   point_probe.js: called with its functions, in the same world of its own. A place is kept with more marks than a
   reference has, and looked for by all of them at once, with a figure for how sure the find is. What was typed is
   told of ordinary fields only; of a password, a code or a card, that something is there. */
(point) => {
  "use strict";
  const { tidy, cut, inside, above, rect, seen, roots, role, name, words, editable, reference, told, under, reveal, clip, typed, RANDOM, PASSING } = point.parts;
  const FIELDS = "input:not([type=button],[type=submit],[type=reset],[type=image],[type=hidden]),textarea,select,[contenteditable]";
  const PRESSED = "a,button,summary,label,input,select,textarea,[role],[onclick],[tabindex],[contenteditable]";
  const HOLDS = "tr,li,article,[role=row],[role=listitem]";
  // The kinds of a field whose words are not to be kept, by its type, by what it asks the browser to fill in, by its name.
  const SECRET = [
    ["card", /\bcc-(number|csc|exp)/, /cvv|cvc|card.?num|номер карт|номер картк/i],
    ["code", /one-time-code/, /\botp\b|one.?time|2fa|(sms|verif\w*|auth\w*|security).{0,3}code|код (из|подтв|з )|смс/i],
    ["password", /password/, /passw|pwd|парол|senha|contraseñ|mot de passe|kennwort|hasł|密码|비밀번호|mật khẩu|पासवर्ड|পাসওয়ার্ড|كلمة (ال)?(مرور|سر)|پاس ?ورڈ/i],
  ];
  function secret(el) {
    if (el.type === "password") return "password";
    if (!el.matches("input,textarea")) return "";
    const asks = String(el.autocomplete || ""), called = [el.name, el.id, el.getAttribute("aria-label"), el.placeholder, name(el)].join(" ");
    return SECRET.find(([, fills, says]) => fills.test(asks) || says.test(called))?.[0] || "";
  }

  /* Dates as a site writes them --------------------------------------------------------------------------------------- */
  const LANGUAGES = ["en", "ru", "uk", "pl", "de", "fr", "es", "pt", "zh", "ko", "vi", "hi", "bn", "ar", "ur"];
  let months = null; // [a month's name, its number], the longest first
  function monthNames() {
    if (months) return months;
    const found = new Map(), page = document.documentElement.lang;
    for (const language of [page, ...LANGUAGES]) for (const month of ["long", "short"]) for (const more of [{}, { day: "numeric" }]) {
      let say;
      try { say = new Intl.DateTimeFormat(language || "en", { month, ...more, timeZone: "UTC" }); } catch { continue; }
      for (let number = 1; number <= 12; number++) {
        const text = say.formatToParts(Date.UTC(2026, number - 1, 5)).find((part) => part.type === "month")?.value.toLowerCase().replace(/\.$/, "") || "";
        if (/\p{L}{3}/u.test(text) && !found.has(text)) found.set(text, number);
      }
    }
    return (months = [...found].sort((a, b) => b[0].length - a[0].length));
  }
  const digits = (text) => text.replace(/[٠-٩]/g, (one) => one.charCodeAt(0) - 0x660).replace(/[۰-۹]/g, (one) => one.charCodeAt(0) - 0x6f0)
    .replace(/[०-९]/g, (one) => one.charCodeAt(0) - 0x966).replace(/[০-৯]/g, (one) => one.charCodeAt(0) - 0x9e6);
  const date = (y, m, d) => (m >= 1 && m <= 12 && (!d || d <= 31) && (!y || (y > 1900 && y < 2200)) ? { ...(y ? { y } : {}), m, ...(d ? { d } : {}) } : null);
  /* The month (and the year, the day) a text names; null when it is about something else as well. */
  function when(source) {
    const text = digits(tidy(source).toLowerCase());
    if (!text || text.length > 40) return null;
    let found = /^(\d{4})[-./](\d{1,2})(?:[-./](\d{1,2}))?$/.exec(text);
    if (found) return date(+found[1], +found[2], +found[3]);
    found = /^(\d{1,2})([-./])(\d{1,2})\2(\d{4})$/.exec(text);
    if (found) {
      const [one, two] = [+found[1], +found[3]], first = found[2] === "/" && /^en(-us)?$/i.test(document.documentElement.lang || "en") && one <= 12;
      return two > 12 || first ? date(+found[4], one, two) : date(+found[4], two, one);
    }
    found = /^(\d{1,2})[-./](\d{4})$/.exec(text) || /^(?=\d{4}\s*[年년])(\d{4})\s*[年년]\s*(\d{1,2})\s*[月월](?:\s*(\d{1,2})\s*[日일])?$/.exec(text);
    if (found) return found[1].length === 4 ? date(+found[1], +found[2], +found[3]) : date(+found[2], +found[1]);
    const month = monthNames().find(([word]) => new RegExp(`(^|[^\\p{L}])${word.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(?!\\p{L})`, "u").test(text));
    if (!month) return null;
    const rest = text.replace(month[0], " "), [year] = rest.match(/\b(19|20|21)\d\d\b/) || [], [day] = rest.replace(year, " ").match(/\b\d{1,2}\b/) || [];
    return /\p{L}{4}/u.test(rest) ? null : date(+year, month[1], +day); // more words: a sentence that has a month in it
  }
  const falls = (text, wanted) => {
    const found = when(text);
    return !!found && found.m === wanted.m && (!found.y || !wanted.y || found.y === wanted.y) && (!found.d || !wanted.d || found.d === wanted.d);
  };

  /* A place with its marks ------------------------------------------------------------------------------------------- */
  const link = (url) => String(url || "").replace(/^https?:\/\/[^/]+/, "").replace(/[?#].*/, "").replace(/\d+/g, "0"); // numbers are the thing's, not the link's
  function heading(el) {
    for (let node = above(el), up = 0; node && up < 8; node = above(node), up++) {
      const found = node.querySelector?.("h1,h2,h3,h4,h5,h6,legend,caption");
      if (found && !found.contains(el)) return words(found, 80);
    }
    return "";
  }
  const hints = (el) => ({
    id: el.id && !RANDOM.test(el.id) ? el.id : "", type: el.getAttribute("type") || "", called: el.getAttribute("name") || "", placeholder: el.getAttribute("placeholder") || "",
    link: link(el.getAttribute("href")), classes: [...el.classList].filter((one) => !RANDOM.test(one) && !PASSING.test(one)).slice(0, 6), heading: heading(el),
    row: el.closest(HOLDS) ? words(el.closest(HOLDS), 120) : "",
  });
  const kept = (el) => ({ ...told(el), hints: hints(el), ...(when(name(el)) ? { date: when(name(el)) } : {}) });
  const kind = (el) => (el.localName === "select" ? "choice" : /^(checkbox|radio)$/.test(el.type) ? "check" : el.matches(FIELDS) || editable(el) ? "text" : "");
  /* What is pressed at a point: with the box of a label for the label. */
  function pressed(x, y) {
    const el = under(x / innerWidth, y / innerHeight);
    if (!el) return null;
    const own = el.closest("label")?.control, target = own && !kind(el) ? own : el;
    const button = target.closest(PRESSED);
    return { ...kept(target), kind: kind(target), plain: !kind(target) && !button && getComputedStyle(target).cursor !== "pointer", area: clip(target), typed: typed(clip(target)) };
  }
  /* The field the keyboard writes to. */
  function focused() {
    let el = document.activeElement;
    for (let next = el; next;) {
      el = next;
      next = inside(el)?.activeElement || el.shadowRoot?.activeElement;
    }
    return el && kind(el) ? { ...kept(el), kind: kind(el) } : null;
  }
  /* What a field says now. */
  function holds(place) {
    const el = point.find(place);
    if (!el) return null;
    const what = kind(el), hidden = secret(el);
    if (hidden) return { secret: hidden, filled: !!el.value };
    if (what === "choice") return { option: tidy(el.selectedOptions[0]?.textContent), value: el.value, ...(when(el.selectedOptions[0]?.textContent) ? { date: when(el.selectedOptions[0].textContent) } : {}) };
    if (what === "check") return { on: el.checked, value: String(el.checked) };
    const value = String((editable(el) ? el.innerText : el.value) ?? "").slice(0, 20000);
    return { text: value, value, ...(when(value) ? { date: when(value) } : {}) };
  }

  /* A list's choices. The browser draws an opened list in a window of its own, which no picture of the page has. */
  function list(x, y) {
    const el = under(x / innerWidth, y / innerHeight);
    if (el?.localName !== "select" || el.multiple || el.size > 1 || el.disabled) return null;
    return { place: reference(el), options: [...el.options].slice(0, 1000).map((one) => ({ text: tidy(one.label || one.textContent), value: one.value, on: one.selected, off: one.disabled || !!one.closest("optgroup[disabled]") })) };
  }
  const heard = (el) => { for (const kind of ["input", "change"]) el.dispatchEvent(new Event(kind, { bubbles: true, composed: true })); };
  function choose(place, value) {
    const el = point.find(place), option = el?.localName === "select" && [...el.options].find((one) => one.value === value);
    if (!option) return false;
    el.focus();
    if (el.value !== value) {
      el.value = value;
      heard(el);
    }
    return true;
  }

  return { list, choose, pressed, focused, holds, when, falls,
    marks: (place) => { const el = point.find(place); return el && kept(el); },
    // For the print of a password alone; never told further than the browser's own process.
    raw: (place) => { const el = point.find(place); return el ? String(el.value ?? "") : ""; } };
}
