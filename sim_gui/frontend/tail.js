"use strict";
/* A scrolled list that follows its own end: the chat, the chat beside it, a subagent's transcript.
   It follows new output until the reader moves up, and follows again once they come back to the
   end. Only an upward move made by the reader's hand stops it (the wheel, the scrollbar, a finger,
   the keyboard, the middle button's scrolling): growth from any source (a token, an opened tool, a
   late image) keeps the end in view, and so does the wheel over something that scrolls by itself. */
window.Tail = (function tail() {
  const NEAR = 40;       // this close to the end, coming down, is the end
  const HAND = 1200;     // a wheel notch or a key goes on moving the list for a while
  const PAUSE = 250;     // until its first move is seen, nothing pulls the list back
  const tails = new WeakMap();
  let held = null;       // the list in the reader's hand: { tail, by: "bar" | "middle" | "touch", x, y }

  // The row of an open list that stays at the top while the list goes by (styles.css): marked while
  // it does, so it stands apart from the rows under it.
  const ROWS = ".work-group[open] > .work-summary, .tool-sequence[open] > .sequence-summary, .tool-block[open] > .tool-summary";
  function markStuck(scroller) {
    // A sticky row stops under the list's own padding, not at its very edge.
    const edge = scroller.getBoundingClientRect().top + (parseFloat(getComputedStyle(scroller).paddingTop) || 0);
    for (const row of scroller.querySelectorAll(ROWS)) {
      const at = row.getBoundingClientRect().top - edge;
      // At its place under the edge, and moved down from where its list begins.
      const stuck = at < scroller.clientHeight / 2 && at - (row.parentElement.getBoundingClientRect().top - edge) > 2 &&
        Math.abs(at - parseFloat(getComputedStyle(row).top)) < 1.5;
      if (row.classList.contains("stuck") !== stuck) row.classList.toggle("stuck", stuck);
    }
  }

  const find = (node) => {
    for (let at = node instanceof Element ? node : null; at; at = at.parentElement)
      if (tails.has(at)) return tails.get(at);
    return null;
  };
  function letGo() {
    if (held?.by === "touch") held.tail.hand = performance.now(); // it glides on
    held = null;
    document.body.classList.remove("scrollbar-drag");
  }

  function create(scroller, skip) {
    // hand: when the reader last moved the list; the page's clock starts at zero, so "never" is not 0.
    const tail = { on: true, hand: -Infinity, top: scroller.scrollTop, height: scroller.scrollHeight, follow, toEnd, start };
    const rest = () => scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight;
    let marking = 0;
    const mark = () => {
      if (!marking) marking = requestAnimationFrame(() => { marking = 0; markStuck(scroller); });
    };
    function toEnd() {
      if (skip?.()) return;
      if (rest() > 1) scroller.scrollTop = scroller.scrollHeight;
      tail.top = scroller.scrollTop;
      tail.height = scroller.scrollHeight;
    }
    /* After new output: to the end, unless the reader went up or is just doing so. */
    function follow() {
      if (tail.on && performance.now() - tail.hand > PAUSE && !(held?.tail === tail && held.by === "touch")) toEnd();
      mark(); // drawn anew: a row on top lost its mark
    }
    function start() {
      tail.on = true;
      tail.hand = -Infinity;
      toEnd();
    }
    scroller.addEventListener("scroll", () => {
      mark();
      const was = tail.top, shrunk = scroller.scrollHeight < tail.height;
      tail.top = scroller.scrollTop;
      tail.height = scroller.scrollHeight;
      if (tail.top < was - 0.5) {
        // A list that became shorter moves up by itself.
        if (!shrunk && (held?.tail === tail || performance.now() - tail.hand < HAND)) tail.on = false;
      } else if (tail.top > was + 0.5 && rest() < NEAR) tail.on = true;
    }, { passive: true });
    scroller.addEventListener("wheel", (event) => {
      if (event.deltaY >= 0) return;
      tail.hand = performance.now();
      // The wheel moved something inside the list, not the list: it goes on following.
      setTimeout(follow, PAUSE + 20);
    }, { passive: true });
    tails.set(scroller, tail);
    return tail;
  }

  window.addEventListener("pointerdown", (event) => {
    // Any press ends the middle button's scrolling.
    const scrolling = held?.by === "middle";
    letGo();
    const tail = find(event.target);
    if (!tail || scrolling) return;
    const take = (by) => { held = { tail, by, x: event.clientX, y: event.clientY }; };
    if (event.pointerType === "touch") take("touch");
    else if (event.button === 1) take("middle");
    // The scrollbar sits outside the client area (on the left in a right-to-left page).
    else if (tails.has(event.target) && (event.offsetX >= event.target.clientWidth || event.offsetX < 0)) {
      take("bar");
      // Released over a frame (an extension's block, the browser tab), the button never comes
      // up in this page and the browser goes on dragging the scrollbar with every move of the
      // mouse: the chat follows the pointer. Frames ignore the mouse until the button is up.
      document.body.classList.add("scrollbar-drag");
    }
  }, true);
  window.addEventListener("pointerup", (event) => {
    // The middle button: pressed and let go in place, the list scrolls until the next press; held
    // and moved, only while it is down.
    if (held?.by === "middle" && Math.hypot(event.clientX - held.x, event.clientY - held.y) < 10) return;
    if (held?.by !== "touch") letGo();
  }, true);
  // A finger that scrolls takes the pointer away (pointercancel): the list is still in the hand.
  window.addEventListener("pointercancel", () => { if (held?.by !== "touch") letGo(); }, true);
  for (const name of ["touchend", "touchcancel"]) window.addEventListener(name, () => { if (held?.by === "touch") letGo(); }, true);
  window.addEventListener("blur", letGo);
  window.addEventListener("wheel", () => { if (held?.by === "middle") letGo(); }, { capture: true, passive: true });
  window.addEventListener("keydown", (event) => {
    if (held?.by === "middle") letGo();
    if (!["PageUp", "ArrowUp", "Home"].includes(event.key) || event.target.closest?.("input, textarea, select, [contenteditable]")) return;
    // With nothing focused, the keys move the list last clicked: the chat.
    const tail = find(event.target) || (event.target === document.body ? main : null);
    if (tail) tail.hand = performance.now();
  }, true);
  let main = null;

  return {
    /* skip: whether the list has no end to follow now. main: the keys move it when nothing is focused. */
    of(scroller, options = {}) {
      const tail = tails.get(scroller) || create(scroller, options.skip);
      if (options.main) main = tail;
      return tail;
    },
  };
})();
