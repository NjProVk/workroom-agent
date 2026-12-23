/* Places of a page the user marked for the agent, each with their words (Settings -> Experimental): beside the
   message field until they are sent, in the message, and under the answer as they were and as they are now. They
   are put on the page in point_mode.js. Like pasted pictures they belong to a chat's unsent message and live as
   long as the window does: state.points, [{ id, url, title, note, items }]. */
window.PagePoints = { create(host) {
  "use strict";
  const { state, t, escape, icon, plural } = host;
  const onTheirWay = new WeakMap(); // an element -> its description, still asked for
  // The part after # is a place on the page, unless the site keeps its own addresses there.
  const address = (url) => String(url || "").replace(/#(?![/!]).*$/, "");
  const here = (url) => state.points.filter((mark) => address(mark.url) === address(url));
  const find = (id) => state.points.find((mark) => mark.id === id);
  const number = (mark) => state.points.indexOf(mark) + 1;

  /* «button "Order"» in the reader's language; kept with the mark, so in plain words. */
  function named({ role, name }) {
    const kind = t.plain("pointRole_" + role);
    return name ? t.plain("pointNamed").replace("{role}", () => kind).replace("{name}", () => name) : kind;
  }
  const names = (mark) => (mark.items.length > 1 ? t("pointAndMore").replace("{name}", () => mark.items[0].label).replace("{count}", mark.items.length - 1)
    : mark.items[0].label);
  /* A page's address as short as it still tells it from the others. */
  function pageName(url) {
    try {
      const { protocol, pathname, search, hash } = new URL(address(url));
      return protocol === "file:" ? decodeURIComponent(pathname.split("/").pop()) : decodeURIComponent(pathname) + search + hash;
    } catch { return url; }
  }

  function describe(item, asked) {
    onTheirWay.set(item, asked.then((told) => { if (told) Object.assign(item, told, { label: named(told) }); }, () => {})
      .finally(() => { onTheirWay.delete(item); }));
  }
  /* Until what is still asked about the marks has come, and no longer than a person waits. */
  const described = (marks) => Promise.race([Promise.all(marks.flatMap((mark) => mark.items).map((item) => onTheirWay.get(item))),
    new Promise((done) => setTimeout(done, 4000))]);
  /* Marks the app gave back (a message taken back, a branch): the page's own again. */
  const back = (marks) => (marks || []).map((mark) => ({ ...mark, id: crypto.randomUUID() }));
  const remove = (id) => { state.points = state.points.filter((mark) => mark.id !== id); };

  const badge = (at) => `<b class="point-number">${at}</b>`;
  function chips() {
    return state.points.map((mark, index) => {
      const name = names(mark), tip = [name, mark.note, mark.url].filter(Boolean).join("\n");
      return `<span class="attachment-chip point-chip"><button type="button" class="point-open" data-action="point-open" data-id="${escape(mark.id)}" title="${escape(tip)}">` +
        `${badge(index + 1)}<bdi class="point-name">${escape(name)}</bdi>${mark.note ? `<bdi class="point-note">${escape(mark.note)}</bdi>` : ""}</button>` +
        `<button type="button" data-action="point-remove" data-id="${escape(mark.id)}" aria-label="${escape(t("pointRemove").replace("{number}", index + 1))}">×</button></span>`;
    }).join("");
  }
  const said = (mark, at) => `${badge(at)}<span class="point-words" dir="auto"><bdi class="point-name" title="${escape(mark.url || "")}">${escape(names(mark))}</bdi>` +
    (mark.note ? `<span class="point-note">${escape(mark.note)}</span>` : "") + `</span>`;
  /* In the message they were sent with. */
  const inMessage = (message) => (message.points?.length ? `<ol class="points-sent">${message.points.map((mark, index) => `<li>${said(mark, index + 1)}</li>`).join("")}</ol>` : "");

  /* Under the answer: each place before the turn and after it (services/points.py, after). */
  const PLAIN = { same: "pointSame", missing: "pointMissing", closed: "pointClosed" };
  function after(message) {
    const picture = (label, name, src, instead) => `<figure><figcaption>${escape(t(label))}</figcaption>` +
      (src ? `<img src="${escape(src)}" alt="${escape(`${t(label)}: ${name}`)}">` : `<p>${escape(t(instead))}</p>`) + `</figure>`;
    const rows = message.points_after.map((mark) => `<li><div class="point-said">${said({ ...mark, url: "" }, mark.number)}</div>` + mark.items.map((item) =>
      `<div class="point-pair">${picture("pointBefore", item.label, item.before, "pointNoPicture")}${picture("pointAfter", item.label, item.after, PLAIN[item.state] || "pointNoPicture")}</div>` +
      (item.state === "same" ? `<p class="point-same">${icon("info")}${escape(t(PLAIN.same))}</p>` : "")).join("") + `</li>`);
    const undo = message.reverted ? `<p class="point-same">${icon("restore")}${escape(t("pointReverted"))}</p>` : message.turn_files?.length
      ? `<button type="button" class="btn" data-action="turn-revert" data-message="${escape(message.id)}">${icon("restore")}${escape(t("pointRevert"))}</button>` : "";
    return `<ol>${rows.join("")}</ol>${undo}`;
  }

  function handle(action, data) {
    if (action === "point-open") host.open(data.id);
    else if (action === "point-show") host.start();
    else if (action === "point-remove") {
      remove(data.id);
      host.changed();
    } else return false;
    return true;
  }
  /* "3 edits on 2 pages" */
  function count() {
    const pages = new Set(state.points.map((mark) => address(mark.url))).size, edits = plural("pointEdits", state.points.length);
    return pages < 2 ? edits : t("pointCount").replace("{edits}", edits).replace("{pages}", plural("pointPages", pages));
  }
  /* The other pages with marks: [address, how many]. */
  function elsewhere(url) {
    const found = new Map();
    for (const mark of state.points) if (address(mark.url) !== address(url)) found.set(address(mark.url), (found.get(address(mark.url)) || 0) + 1);
    return [...found];
  }
  return { here, find, number, named, names, pageName, describe, described, back, remove, chips, inMessage, after, handle, count, elsewhere };
} };
