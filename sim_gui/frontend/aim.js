/* A press lands on what the person aimed at, or on nothing. The page changes by itself and from every press, and what stands
   under a hand that rests may be another thing than a moment ago: the "Remove" of the next row, the "Allow" of another chat.
   A press on what came there less than a second ago was meant for what stood there before, and goes nowhere. Keys and screen
   readers do not aim, their presses pass. */
window.Aim = (function aim() {
  "use strict";
  const WAIT = 1000;  // until another thing is seen to have come
  const STILL = 8;    // px: a resting hand trembles
  const FINGER = 24;  // px: two touches of one place lie apart
  const WHEEL = 700;  // what the person's own wheel brought, or their own search, was aimed at
  const SEARCH = "input[type=search], .search-input, [data-pp-search], #palette-search, #session-search, #model-search, #settings-search";
  const CONTROL = "[data-action], button, summary, select, input, label, a[href], [role=option], [role=menuitem]";
  const WRITTEN = "textarea, input:not([type=checkbox], [type=radio], [type=range], [type=button], [type=submit], [type=file], [type=color])";

  /* What a press there is for: null where there is nothing to press and in a field, where a press only puts the cursor. */
  function control(node) {
    let found = node?.closest?.(CONTROL);
    if (found?.localName === "label") found = found.control;
    if (!found && node?.matches?.(".modal-overlay")) return node; // beside a window: it would close
    return found && !found.matches(WRITTEN) ? found : null;
  }
  /* What it does and to what, not which node it is: the page draws its parts anew all the time. */
  function what(node) {
    if (!node) return "";
    const { on, to, ...about } = node.dataset; // what the next press makes of the same switch, and where it leads
    const number = about.index ?? about.number;
    return JSON.stringify([node.parentElement?.closest("[data-id]")?.dataset.id, node.id, node.name, node.type === "radio" && node.value,
      node.getAttribute("href"), about,
      // A row known by its number alone: with one gone, the next has its number.
      number && about.action && document.querySelectorAll(`[data-action="${about.action}"]`).length,
      node.id || node.name || Object.keys(about).length ? "" : place(node)]);
  }
  /* A control without a name of any kind: which one it is of its part of the page. */
  function place(node) {
    let home = node.parentElement;
    while (home && !home.id && !Object.keys(home.dataset).length) home = home.parentElement;
    return home && [home.id, home.dataset, node.localName, [...home.querySelectorAll(node.localName)].indexOf(node)];
  }
  const same = (one, other) => one.control === other.control || one.what === other.what;

  let at = null;                 // where the pointer was last moved or pressed, and what stood there: { x, y, time, control, what }
  let now = null;                // what stands there now: { control, what, since }
  let touched = null;            // the same as `at` for a finger, which does not rest
  let turned = -Infinity;        // the wheel's last turn, or the last letter typed into a search
  let nowhere = false;           // this press goes nowhere, down to its click

  const near = (event, from, by) => Math.hypot(event.clientX - from.x, event.clientY - from.y) <= by;
  function under(node) {
    const found = control(node);
    return { control: found, what: what(found) };
  }
  function take(event) {
    const here = { x: event.clientX, y: event.clientY, time: event.timeStamp, ...under(event.target) };
    if (event.pointerType === "touch") touched = here;
    else [at, now] = [here, { ...here, since: -Infinity }];
  }
  function misses(event) {
    const finger = event.pointerType === "touch", aimed = finger ? touched : at;
    if (!aimed || !near(event, aimed, finger ? FINGER : STILL) || (!finger && event.timeStamp - turned < WHEEL)) return false;
    const found = under(event.target);
    if (!found.control || same(found, aimed)) return false;
    return event.timeStamp - (finger ? aimed.time : now.since) < WAIT &&
      !same(under(document.elementFromPoint(aimed.x, aimed.y)), aimed); // else the hand itself went to the neighbour
  }
  function drop(event) {
    event.preventDefault();
    event.stopImmediatePropagation();
  }

  /* A list keeps its places while a hand with the mouse is over it: true then, and settle() is called once it has left.
     rest: for how long a hand that does nothing still holds it (ms). A pointer that was left lying there while its owner
     types aims at nothing. The keyboard needs no such thing: its focus goes along with its row. */
  const kept = new Map(); // selector -> { settle, rest }
  let moved = -Infinity;  // the pointer's last move, its press or its wheel
  let asking = 0;
  function held(selector, rest, over) {
    const list = document.querySelector(selector);
    return !!list && !!at && performance.now() - moved < rest && over(list);
  }
  function holds(selector, settle, rest = Infinity) {
    const here = held(selector, rest, (list) => list.matches(":hover")); // asked at every drawing: nothing is measured for it
    if (here) kept.set(selector, { settle, rest });
    else kept.delete(selector);
    if (here && !asking) asking = setInterval(left, 1000);
    return here;
  }
  function left() {
    for (const [selector, { settle, rest }] of [...kept]) {
      // Drawn anew this moment, it is not known yet as the one the pointer is over.
      if (held(selector, rest, (list) => list.contains(document.elementFromPoint(at.x, at.y)))) continue;
      kept.delete(selector);
      settle();
    }
    if (kept.size) return;
    clearInterval(asking);
    asking = 0;
  }

  const listen = (name, work, passive = true) => window.addEventListener(name, work, { capture: true, passive });
  listen("pointermove", (event) => {
    if (event.pointerType === "touch") return;
    moved = event.timeStamp;
    if (at && near(event, at, STILL)) return;
    take(event);
    left();
  });
  listen("keydown", ({ key }) => {
    if (["Control", "Shift", "Alt", "Meta"].includes(key)) return; // held for a press: Ctrl and a click
    moved = -Infinity;
    left();
  });
  // With the pointer at rest this is the page moving under it: the browser tells of it without being asked.
  listen("pointerover", (event) => {
    if (event.pointerType === "touch" || !at || !near(event, at, STILL)) return;
    const found = under(event.target), own = event.timeStamp - turned < WHEEL;
    now = { ...found, since: own ? -Infinity : same(found, now) ? now.since : event.timeStamp };
    if (own) Object.assign(at, found);
  });
  listen("wheel", (event) => { turned = moved = event.timeStamp; });
  listen("input", (event) => { if (event.target.matches?.(SEARCH)) turned = event.timeStamp; });
  // Back from elsewhere: whatever stands there is seen anew.
  document.documentElement.addEventListener("pointerleave", () => { at = null; left(); });
  window.addEventListener("focus", () => { at = null; });

  listen("pointerdown", (event) => {
    moved = event.timeStamp;
    nowhere = event.isPrimary && event.button === 0 && misses(event);
    if (nowhere) drop(event);
    else take(event);
  }, false);
  for (const name of ["mousedown", "pointerup", "mouseup", "click", "dblclick"])
    listen(name, (event) => { if (nowhere && (name !== "click" || event.detail)) drop(event); }, false);

  return { WAIT, holds };
})();
