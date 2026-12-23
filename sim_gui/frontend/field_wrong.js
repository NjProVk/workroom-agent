/* What is wrong with a field, said under the field itself: framed, in view, with the caret in it. Gone with the
   next change of that field. */
window.FieldWrong = (function fieldWrong() {
  "use strict";
  const NOTE = "field-wrong";
  // A select has the app's own list drawn over it, and that is what gets the focus.
  const shownAs = (field) => field.closest(".inline-select")?.querySelector(".inline-select-trigger") || field;
  function clear(root = document) {
    for (const note of root.querySelectorAll("." + NOTE)) note.remove();
    for (const field of root.querySelectorAll("[data-field-wrong]")) {
      delete field.dataset.fieldWrong;
      for (const one of [field, shownAs(field)]) {
        one.removeAttribute("aria-invalid");
        if (one.getAttribute("aria-describedby") === NOTE) one.removeAttribute("aria-describedby");
      }
    }
  }
  /* field: an input, a list or a whole card (what is wrong is then said at its end). */
  function show(field, text) {
    clear(field.closest(".settings-page, .modal") || document);
    for (let box = field.parentElement?.closest("details"); box; box = box.parentElement?.closest("details")) box.open = true;
    const typed = field.matches("input, select, textarea, button"), note = document.createElement("small");
    Object.assign(note, { className: NOTE, id: NOTE, textContent: text });
    note.setAttribute("role", "alert");
    field.dataset.fieldWrong = "";
    if (!typed) field.append(note);
    else {
      for (const one of [field, shownAs(field)]) {
        one.setAttribute("aria-invalid", "true");
        one.setAttribute("aria-describedby", NOTE);
      }
      // Under the whole line of the field: its button or the list drawn over a select belong to it.
      const frame = field.closest(".setting-field, .setting-toggle, .secret-form, form, details, section");
      let line = field.closest("label") || field;
      while (line.parentElement && line.parentElement !== frame && !line.parentElement.matches(".mcp-pairs, .hook-foot")) line = line.parentElement;
      line.after(note);
      const gone = () => clear(frame || document);
      field.addEventListener("input", gone, { once: true });
      field.addEventListener("change", gone, { once: true });
    }
    const seen = shownAs(field);
    seen.scrollIntoView({ block: "center" });
    if (typed) seen.focus({ preventScroll: true });
  }
  return { show, clear };
})();
