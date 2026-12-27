"use strict";
/* A scrolled list that follows its own end: the chat, the chat beside it, a subagent's transcript.
   It follows new output until the reader moves up, and follows again once they come back to the
   end. The app itself never moves such a list up, so every move up is the reader's, whatever made
   it (the wheel, the scrollbar, a key, a word found, text being selected); only a list that got
   shorter, or a view that got higher, moves up by itself, and is at its end then. Growth from any
   source (a token, a late image) keeps the end in view, and so does the wheel over something that
   scrolls by itself. Only what the reader opens grows down from the line they pressed, which stays
   under the hand; the next words that come go on from the end.
   Away from the end, the place read stays where it is when the list gets narrower or wider (a side
   panel, the window): its lines wrap anew and everything above it changes its height. */
window.Tail = (function tail() {
  const NEAR = 40;       // this close to the end, coming down, is the end
  const PAUSE = 250;     // until a wheel's or a key's first move is seen, nothing pulls the list back
  const STILL = 60;      // a wheel turned for so long while the list stands: the browser does not move it
  const TURN = 400;      // a longer pause than this, and the browser gives the wheel out anew
  const READ = "p, li, pre, tr, h1, h2, h3, h4, blockquote, summary, .message-text"; // what a place is told by
  const tails = new WeakMap();
  let held = null;       // the list in the reader's hand: { tail, by: "bar" | "middle" | "touch", x, y }

  // The row of an open list that stays at the top while the list goes by (styles.css): marked while
  // it does, so it stands apart from the rows under it.
  const LISTS = ".work-group, .tool-sequence, .tool-block";
  const opened = new WeakMap(); // scroller -> the open lists in it
  function markStuck(scroller) {
    const lists = opened.get(scroller), rows = [];
    for (const list of lists) {
      if (!scroller.contains(list)) lists.delete(list);
      else if (list.open && list.firstElementChild) rows.push(list.firstElementChild);
    }
    if (!rows.length) return; // nothing open: no need to have the page laid out for it
    // A sticky row stops under the list's own padding, not at its very edge.
    const edge = scroller.getBoundingClientRect().top + (parseFloat(getComputedStyle(scroller).paddingTop) || 0);
    for (const row of rows) {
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
  /* The scrollbar sits outside the client area (on the left in a right-to-left page). The pointer is
     in screen pixels, the element's own sizes in the page's, which the interface's scale makes others. */
  function onScrollbar({ target, clientX }) {
    const box = target.getBoundingClientRect(), scale = box.width / (target.offsetWidth || 1);
    const left = box.left + target.clientLeft * scale;
    return clientX < left || clientX >= left + target.clientWidth * scale;
  }
  function letGo() {
    if (held?.by === "touch") held.tail.hand = performance.now(); // it glides on
    held = null;
    document.body.classList.remove("scrollbar-drag");
  }

  function create(scroller, skip) {
    // hand: when the reader last moved the list; the page's clock starts at zero, so "never" is not 0.
    let on;
    const tail = { hand: -Infinity, top: scroller.scrollTop, height: scroller.scrollHeight, follow, grown, toEnd, start,
      reaching: () => { tail.hand = performance.now(); },
      get on() { return on; },
      // The end is held by this code. Away from it the browser holds the place read: a message above
      // that comes near the view gets its real height.
      set on(value) {
        if (on !== value) scroller.style.overflowAnchor = value ? "none" : "auto";
        on = value;
      } };
    tail.on = true;
    const lists = new Set([...scroller.querySelectorAll(LISTS)].filter((list) => list.open));
    opened.set(scroller, lists);
    scroller.addEventListener("toggle", ({ target }) => {
      if (!target.open || !target.matches(LISTS)) return;
      lists.add(target);
      mark();
    }, true);
    const rest = () => scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight;
    let marking = 0;
    const mark = () => {
      if (!marking && (!tail.on || lists.size)) marking = requestAnimationFrame(() => { marking = 0; markStuck(scroller); remember(); });
    };
    /* What stands at the top of the view, and how far from it; its message too, should the text
       itself be drawn anew. Not while the width is changing: the lines have moved already then. */
    let place = [], width = scroller.clientWidth;
    function remember() {
      if (tail.on || scroller.clientWidth !== width) return;
      const box = scroller.getBoundingClientRect();
      let at = null;
      for (let y = box.top + 4; y < box.bottom && !at; y += 24) {
        const hit = document.elementFromPoint(box.left + box.width / 2, y);
        if (hit && !scroller.contains(hit)) return; // something is over the list
        at = hit?.closest("[data-message]");
        if (at) place = [hit.closest(READ), at].filter((node) => node && at.contains(node)).map((node) => [node, node.getBoundingClientRect().top - box.top]);
      }
    }
    new ResizeObserver(() => {
      if (scroller.clientWidth === width || !scroller.clientWidth) return;
      width = scroller.clientWidth;
      const kept = tail.on ? null : place.find(([node]) => node.isConnected);
      if (tail.on) toEnd();
      if (!kept) return;
      const zoom = window.UiZoom?.get() || 1;
      const moved = kept[0].getBoundingClientRect().top - scroller.getBoundingClientRect().top - kept[1];
      if (Math.abs(moved) > 1) scroller.scrollTop += moved / zoom;
      tail.top = scroller.scrollTop;
      tail.height = scroller.scrollHeight;
    }).observe(scroller);
    function toEnd() {
      if (skip?.()) return;
      if (rest() > 1) scroller.scrollTop = scroller.scrollHeight;
      tail.top = scroller.scrollTop;
      tail.height = scroller.scrollHeight;
    }
    let mine = false; // the reader opened something, and nothing has come since
    const known = () => { tail.height = scroller.scrollHeight; };
    scroller.addEventListener("click", () => {
      mine = true;
      setTimeout(known);
    }, true);
    /* The list has another height, whatever made it so. */
    function grown() {
      if (mine) known();
      follow();
    }
    /* After new output: to the end, unless the reader went up or is just doing so. */
    function follow() {
      if (mine && scroller.scrollHeight !== tail.height) mine = false;
      if (tail.on && !mine && performance.now() - tail.hand > PAUSE && !(held?.tail === tail && held.by === "touch")) toEnd();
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
        if (rest() > (shrunk ? NEAR : 1.5)) tail.on = false;
        else if (shrunk && rest() < 1.5) tail.on = true; // so much shorter that this is its end
      } else if (tail.top > was + 0.5) {
        if (rest() < NEAR) tail.on = true;
        else if (mine) tail.on = false; // reading on in what was opened
      }
    }, { passive: true });
    scroller.addEventListener("wheel", (event) => {
      if (event.deltaY >= 0) return;
      tail.reaching();
      // The wheel moved something inside the list, not the list: it goes on following.
      setTimeout(follow, PAUSE + 20);
    }, { passive: true });
    /* The browser gives a whole turn of the wheel to what it began over. A block with a scroll of its own (a tool's result,
       an opened thought) keeps it at its very end too, and the list would stand in its middle, as if it ended there, until
       the hand made a pause. Then it is moved from here, by as much as the wheel was turned. */
    const room = (node, down) => (down ? node.scrollHeight - node.clientHeight - node.scrollTop : node.scrollTop) > 1;
    function within(node, down) {
      for (let at = node; at && at !== scroller; at = at.parentElement)
        if (at.scrollHeight > at.clientHeight + 1 && /auto|scroll/.test(getComputedStyle(at).overflowY) && room(at, down)) return true;
      return false;
    }
    let turn = null; // this turn of the wheel: where the list stood when it was last seen to move, how far it was turned since
    scroller.addEventListener("wheel", (event) => {
      const by = event.deltaY, now = performance.now(), top = scroller.scrollTop;
      if (!by || event.ctrlKey || event.shiftKey || event.defaultPrevented || Math.abs(event.deltaX) > Math.abs(by)) return;
      if (!turn || turn.top !== top || turn.down !== by > 0 || now - turn.last > TURN) {
        const begun = turn = { top, down: by > 0, owed: 0, since: now, drawn: false };
        // A page that was busy hears of several turns at once, before it hears that the list has moved.
        requestAnimationFrame(() => requestAnimationFrame(() => { begun.drawn = true; }));
      }
      turn.last = now;
      turn.owed += by;
      if (!turn.drawn || now - turn.since < STILL) return;
      if (!room(scroller, turn.down) || within(event.target, turn.down)) {
        turn = null;
        return;
      }
      scroller.scrollTop = top + turn.owed;
      turn.top = scroller.scrollTop;
      turn.owed = 0;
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
    else if (tails.has(event.target) && onScrollbar(event)) {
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
    if (!(["PageUp", "ArrowUp", "Home"].includes(event.key) || (event.key === " " && event.shiftKey))
        || event.target.closest?.("input, textarea, select, [contenteditable]")) return;
    // With nothing focused, the keys move the list last clicked: the chat.
    const tail = find(event.target) || (event.target === document.body ? main : null);
    if (tail) tail.reaching();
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
