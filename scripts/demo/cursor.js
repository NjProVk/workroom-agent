/* A visible mouse pointer for the demo recordings (a headless browser draws none), with a ring
   where it clicks. Only the recorder loads this; the application never does. */
(() => {
  const ARROW = '<svg xmlns="http://www.w3.org/2000/svg" width="22" height="26" viewBox="0 0 22 26">' +
    '<path d="M2 2 L2 21 L7 16.5 L10.5 24 L14 22.4 L10.6 15 L17 15 Z" fill="#fff" stroke="#111" stroke-width="1.6" stroke-linejoin="round"/></svg>';
  // The page's own frames (extension blocks) get this script too: one pointer, in the top page.
  if (window.top !== window) return;
  function setUp() {
    if (document.getElementById("demo-cursor")) return;
    const pointer = document.createElement("div");
    pointer.id = "demo-cursor";
    pointer.innerHTML = ARROW;
    Object.assign(pointer.style, {
      position: "fixed", left: "0", top: "0", zIndex: "2147483647", pointerEvents: "none",
      transform: "translate(-60px, -60px)", transformOrigin: "0 0", filter: "drop-shadow(0 1px 2px rgba(0,0,0,.45))",
    });
    // The app's interface scale zooms the page, and this pointer with it: placed and sized back
    // in screen pixels, it stays on the real one at any scale.
    const zoom = () => parseFloat(document.documentElement.style.zoom) || 1;
    document.documentElement.append(pointer);
    addEventListener("mousemove", (event) => {
      const z = zoom();
      pointer.style.transform = `translate(${(event.clientX - 2) / z}px, ${(event.clientY - 2) / z}px) scale(${1 / z})`;
    }, true);
    addEventListener("mousedown", (event) => {
      const ring = document.createElement("div");
      Object.assign(ring.style, {
        position: "fixed", left: `${(event.clientX - 16 * zoom()) / zoom()}px`, top: `${(event.clientY - 16 * zoom()) / zoom()}px`, width: "32px",
        height: "32px", borderRadius: "50%", border: "2px solid #7aa2ff", background: "rgba(122,162,255,.22)",
        zIndex: "2147483646", pointerEvents: "none", transition: "transform .45s ease-out, opacity .45s ease-out",
      });
      document.documentElement.append(ring);
      requestAnimationFrame(() => { ring.style.transform = "scale(1.8)"; ring.style.opacity = "0"; });
      setTimeout(() => ring.remove(), 600);
    }, true);
  }
  if (document.readyState === "loading") addEventListener("DOMContentLoaded", setUp);
  else setUp();
})();
