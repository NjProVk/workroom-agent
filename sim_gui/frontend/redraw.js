/* Draws a part of the page anew around the field that is typed in. News of the app and late answers come while somebody
   types, and a field made anew loses what cannot be put back: what is marked in a number cannot even be read, the half-made
   word of an input method is gone, and the browser says that the field was changed and left. So the field itself never
   leaves the page, and everything around it is new. */
window.Redraw = (function redraw() {
  "use strict";
  const TYPED = "textarea, input:not([type=checkbox], [type=radio], [type=button], [type=submit], [type=file])";
  // The same field has the same id and data-..., and what the markup says of it is said of no other one.
  const alike = (node, twin) => node.id === twin.id && node.type === twin.type && Object.entries(twin.dataset).every(([key, value]) => node.dataset[key] === value);
  function twinOf(field, root, fresh) {
    const [twin, another] = [...fresh.querySelectorAll(field.localName)].filter((node) => alike(field, node));
    const named = twin && !another && (twin.id || Object.keys(twin.dataset).length);
    return named && [...root.querySelectorAll(field.localName)].filter((node) => alike(node, twin)).length === 1 ? twin : null;
  }
  /* The way from the field up to the root, in the page and in what is to be drawn; null when they are built differently, or
     when the field is not to be seen there: hidden, or in a fold that a press has shut. News shuts none. */
  function wayUp(field, root, twin, fresh, news) {
    const way = [];
    let old = field, next = twin;
    for (; old !== root && next !== fresh; old = old.parentNode, next = next.parentNode) {
      if (old.nodeName !== next.nodeName || next.hidden || (!news && old.open && !next.open)) return null;
      way.push([old, next]);
    }
    return old === root && next === fresh ? way : null;
  }
  function takeOver(node, twin) {
    // A fold that was opened, the height a text was given and the page's own marks on the field are not of the markup.
    const own = (name) => name === "open" || (node.matches(TYPED) && (name === "style" || name.startsWith("data-")));
    for (const name of node.getAttributeNames()) if (!twin.hasAttribute(name) && !own(name)) node.removeAttribute(name);
    for (const { name, value } of twin.attributes) if (node.getAttribute(name) !== value) node.setAttribute(name, value);
  }

  /* root's content becomes html. The field stays while the new one would say the same; with news, drawn by itself and not
     by a press of the user, whatever is typed there. True when it stayed: there is no focus to give back. */
  function into(root, html, news = false) {
    const field = document.activeElement;
    if (field?.matches(TYPED) && field !== root && root.contains(field)) {
      const box = document.createElement("template");
      box.innerHTML = html;
      const fresh = box.content, twin = twinOf(field, root, fresh);
      const way = twin && (news || twin.value === field.value) && wayUp(field, root, twin, fresh, news);
      if (way) {
        for (const [old, next] of way) {
          for (const node of [...old.parentNode.childNodes]) if (node !== old) node.remove();
          const beside = [...next.parentNode.childNodes], at = beside.indexOf(next);
          old.before(...beside.slice(0, at));
          old.after(...beside.slice(at + 1));
          takeOver(old, next);
        }
        return true;
      }
    }
    root.innerHTML = html;
    return false;
  }
  return { into };
})();
