/* The app's large windows (Settings, Schemes) resize from any edge or corner, not only the
   bottom-right one: a left-handed user, or a window whose right side is hard to reach, takes the
   edge nearest to hand. The window stays centred, so it grows by twice the pointer's move and the
   edge stays under the pointer. Each window remembers its size itself (its ResizeObserver). */
/* The interface's scale (Settings → Appearance) zooms the whole page. The pointer's place, an
   element's getBoundingClientRect() and the window's innerWidth are then in screen pixels, while
   style values and offsetWidth are in the page's own: page() turns the one into the other. */
window.UiZoom = {
  get: () => parseFloat(document.documentElement.style.zoom) || 1,
  page: (screen) => screen / window.UiZoom.get(),
  /* A press that makes everything larger or smaller, the window it is made in too: that window moves so that the button stays
     under the pointer, for as long as the pointer stays on its row. button(): which one it is, should the press draw it anew. */
  press(event, button, change) {
    if (!event.detail) return change(); // a key: there is no pointer to keep it under
    const { clientX, clientY } = event, was = button().getBoundingClientRect();
    change();
    button().scrollIntoView({ block: "nearest" });
    const dialog = button().closest(".modal"), now = button().getBoundingClientRect(), [x, y] = dialog._moved || [0, 0];
    // The point of the button that was pressed: it may have another size.
    const away = (at, from, size, to, other) => this.page(at - to - (at - from) / size * other);
    dialog._moved = [x + away(clientX, was.left, was.width, now.left, now.width), y + away(clientY, was.top, was.height, now.top, now.height)];
    Object.assign(dialog.style, { transition: "none", translate: `${dialog._moved[0]}px ${dialog._moved[1]}px` });
    button().parentElement.onpointerleave = () => {
      dialog._moved = null;
      Object.assign(dialog.style, { transition: "", translate: "" });
    };
  },
};

window.WindowFrame = (function windowFrame() {
  "use strict";
  const EDGES = ["n", "s", "e", "w", "ne", "nw", "se", "sw"];
  const zoom = () => window.UiZoom.get();

  function attach(dialog) {
    if (!dialog || dialog.querySelector(":scope > .frame-handle")) return;
    for (const edge of EDGES) {
      const handle = document.createElement("div");
      handle.className = "frame-handle " + edge;
      handle.dataset.edge = edge;
      handle.setAttribute("aria-hidden", "true");
      dialog.append(handle);
    }
    dialog.classList.add("framed");
    dialog.addEventListener("pointerdown", (event) => {
      const handle = event.target.closest?.(".frame-handle");
      if (!handle || handle.parentElement !== dialog || event.button !== 0 || dialog.classList.contains("maximized")) return;
      event.preventDefault();
      event.stopPropagation();
      const edge = handle.dataset.edge;
      const sx = edge.includes("e") ? 1 : edge.includes("w") ? -1 : 0;
      const sy = edge.includes("s") ? 1 : edge.includes("n") ? -1 : 0;
      const style = getComputedStyle(dialog);
      const area = dialog.parentElement;  // the backdrop: the window is never larger than it
      const room = getComputedStyle(area);
      const start = { x: event.clientX, y: event.clientY, width: dialog.offsetWidth, height: dialog.offsetHeight };
      const least = { width: parseFloat(style.minWidth) || 240, height: parseFloat(style.minHeight) || 160 };
      const most = {
        width: area.clientWidth - parseFloat(room.paddingLeft) - parseFloat(room.paddingRight),
        height: area.clientHeight - parseFloat(room.paddingTop) - parseFloat(room.paddingBottom),
      };
      const size = (from, moved, low, high) => Math.round(Math.max(Math.min(low, high), Math.min(high, from + 2 * moved / zoom())));
      handle.setPointerCapture(event.pointerId);
      document.body.classList.add("frame-resizing");
      document.body.dataset.frameEdge = edge;
      const move = (next) => {
        if (sx) dialog.style.width = size(start.width, sx * (next.clientX - start.x), least.width, most.width) + "px";
        if (sy) dialog.style.height = size(start.height, sy * (next.clientY - start.y), least.height, most.height) + "px";
      };
      const end = () => {
        handle.removeEventListener("pointermove", move);
        handle.removeEventListener("pointerup", end);
        handle.removeEventListener("pointercancel", end);
        document.body.classList.remove("frame-resizing");
        delete document.body.dataset.frameEdge;
      };
      handle.addEventListener("pointermove", move);
      handle.addEventListener("pointerup", end);
      handle.addEventListener("pointercancel", end);
    });
  }
  return { attach };
})();
