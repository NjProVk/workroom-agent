// Layout checks for the page tests, loaded into the page as `window.layoutProbe`:
// - cramped(root): a row drawn with a line on one side, with what stands next to that line (a
//   label, a field, a button, the row's own text) closer to it than a few pixels;
// - overlaps(row, selector): controls in a row that run under each other or out of the row, as
//   they are seen (cut by a parent that clips them).
(() => {
  const clear = (color) => color === "rgba(0, 0, 0, 0)" || color === "transparent";
  const shown = (node) => node.getClientRects().length > 0 && getComputedStyle(node).visibility !== "hidden";
  const placed = (node) => ["absolute", "fixed"].includes(getComputedStyle(node).position);
  const line = (style, side) =>
    parseFloat(style[`border${side}Width`]) > 0 && style[`border${side}Style`] !== "none" && !clear(style[`border${side}Color`]);
  const CONTROLS = new Set(["INPUT", "SELECT", "TEXTAREA", "IMG", "svg", "CANVAS", "IFRAME"]);

  // Does the element draw its own edge on that side: a line, a background, a control's box?
  function edged(node, side) {
    const style = getComputedStyle(node);
    return line(style, side) || !clear(style.backgroundColor) || CONTROLS.has(node.tagName) ||
      (node.tagName === "BUTTON" && line(style, "Top"));
  }

  // Where what is seen of an element starts and ends: its own edge where it draws one, else its content's.
  function ink(node, own = true) {
    const box = node.getBoundingClientRect();
    const top = own && edged(node, "Top") ? box.top : Infinity;
    const bottom = own && edged(node, "Bottom") ? box.bottom : -Infinity;
    if (top < Infinity && bottom > -Infinity) return { top, bottom };
    let innerTop = Infinity;
    let innerBottom = -Infinity;
    for (const child of node.childNodes) {
      if (child.nodeType === Node.TEXT_NODE && child.textContent.trim()) {
        const range = document.createRange();
        range.selectNodeContents(child);
        for (const rect of range.getClientRects()) {
          if (rect.height) {
            innerTop = Math.min(innerTop, rect.top);
            innerBottom = Math.max(innerBottom, rect.bottom);
          }
        }
      } else if (child.nodeType === Node.ELEMENT_NODE && shown(child) && !placed(child)) {
        const inner = ink(child);
        innerTop = Math.min(innerTop, inner.top);
        innerBottom = Math.max(innerBottom, inner.bottom);
      }
    }
    return { top: top < Infinity ? top : innerTop, bottom: bottom > -Infinity ? bottom : innerBottom };
  }

  function name(node) {
    const classes = typeof node.className === "string" && node.className.trim() ? "." + node.className.trim().split(/\s+/).join(".") : "";
    return `${node.tagName.toLowerCase()}${node.id ? "#" + node.id : ""}${classes} «${(node.textContent || "").trim().slice(0, 40)}»`;
  }

  // The next (step 1) or previous (step -1) thing shown in the flow, climbing out of parents that
  // end where the node does.
  function neighbour(node, root, step) {
    let at = node;
    while (at && at !== root) {
      let next = step > 0 ? at.nextElementSibling : at.previousElementSibling;
      while (next && (!shown(next) || placed(next))) next = step > 0 ? next.nextElementSibling : next.previousElementSibling;
      if (next) return next;
      at = at.parentElement;
    }
    return null;
  }

  function cramped(root, least = 6) {
    const rows = [];
    for (const node of root.querySelectorAll("*")) {
      if (!shown(node) || placed(node)) continue;
      const style = getComputedStyle(node);
      const top = line(style, "Top");
      const bottom = line(style, "Bottom");
      // Only a line on one side: a box drawn all round, or a chevron drawn with borders, is not a row.
      if (top === bottom || line(style, "Left") || line(style, "Right")) continue;
      const box = node.getBoundingClientRect();
      const inside = ink(node, false);
      if (bottom) {
        const gap = box.bottom - parseFloat(style.borderBottomWidth) - inside.bottom;
        if (inside.bottom > -Infinity && gap < least - 2) rows.push(`text on the line under ${name(node)}: ${gap.toFixed(1)}px`);
        const next = neighbour(node, root, 1);
        if (next) {
          const below = ink(next).top - box.bottom;
          if (below < least && below > -50) rows.push(`${name(next)} ${below.toFixed(1)}px under the line of ${name(node)}`);
        }
      } else {
        const gap = inside.top - box.top - parseFloat(style.borderTopWidth);
        if (inside.top < Infinity && gap < least - 2) rows.push(`text on the line over ${name(node)}: ${gap.toFixed(1)}px`);
        const previous = neighbour(node, root, -1);
        if (previous) {
          const above = box.top - ink(previous).bottom;
          if (above < least && above > -50) rows.push(`${name(previous)} ${above.toFixed(1)}px over the line of ${name(node)}`);
        }
      }
    }
    return rows;
  }

  // The part of an element that is seen: cut by every parent up to the row that clips.
  function seen(node, row) {
    let { left, top, right, bottom } = node.getBoundingClientRect();
    for (let parent = node.parentElement; parent && parent !== row.parentElement; parent = parent.parentElement) {
      const style = getComputedStyle(parent);
      if (style.overflowX !== "visible" || style.overflowY !== "visible") {
        const clip = parent.getBoundingClientRect();
        left = Math.max(left, clip.left);
        top = Math.max(top, clip.top);
        right = Math.min(right, clip.right);
        bottom = Math.min(bottom, clip.bottom);
      }
    }
    return right - left > 1 && bottom - top > 1 ? { left, top, right, bottom } : null;
  }

  function overlaps(row, selector) {
    const rows = [];
    const box = row.getBoundingClientRect();
    const items = [...row.querySelectorAll(selector)]
      .filter((node) => shown(node) && !placed(node))
      .map((node) => ({ node, rect: seen(node, row) }))
      .filter((item) => item.rect);
    items.forEach((item, index) => {
      const a = item.rect;
      if (a.left < box.left - 1 || a.right > box.right + 1) rows.push(`${name(item.node)} out of the row`);
      for (const other of items.slice(index + 1)) {
        if (item.node.contains(other.node) || other.node.contains(item.node)) continue;
        const b = other.rect;
        if (a.left < b.right - 1 && b.left < a.right - 1 && a.top < b.bottom - 1 && b.top < a.bottom - 1) {
          rows.push(`${name(item.node)} over ${name(other.node)}`);
        }
      }
    });
    return rows;
  }

  window.layoutProbe = { cramped, overlaps };
})();
