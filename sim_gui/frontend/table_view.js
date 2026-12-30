/* A table that is kept as text (.csv, .tsv), read as a table: the whole file, or what has changed in it. Its first record names
   the columns when it looks like names; a long one is drawn piece by piece, as it is scrolled. */
"use strict";
window.TableView = (() => {
  const SIGNS = [",", ";", "\t", "|"], COLUMNS = 200, CELL = 300, ROW = 20000, FIRST = 1000, MORE = 3000;
  // 12, -0.5, 1e-3, 45 %, 1 450,00, 1,450.00
  const NUMBER = /^[-+−]?(?:\d{1,3}(?:[ \u00a0\u202f']\d{3})+(?:[.,]\d+)?|\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:[.,]\d+)?|[.,]\d+)(?:e[-+]?\d+)?\s?%?$/i;
  const DATE = /^\d{4}-\d\d?-\d\d?(?:[ T]\d|$)|^\d\d?[./]\d\d?[./]\d{2,4}(?: |$)|^\d\d?:\d\d/;
  const PART = /^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@/;
  const named = (path) => /\.(?:csv|tsv)$/i.test(path || "");

  /* {rows: [{cells, line}], closed}: the records of a text and the line each begins at. A cell in quotes may go on over lines;
     closed: no quote is left open at the end. */
  function read(text, sign, most = Infinity) {
    const rows = [];
    let cells = [], cell = "", quoted = false, began = 1, line = 1;
    const end = () => {
      if (cells.length || cell) rows.push({ cells: [...cells, cell], line: began }); // an empty line is no record
      cells = [];
      cell = "";
    };
    for (let at = 0; at < text.length && rows.length < most; at++) {
      const one = text[at];
      if (one === "\n") line++;
      if (quoted) {
        if (one !== '"') cell += one;
        else if (text[at + 1] === '"') cell += text[at++];
        else quoted = false;
      } else if (one === '"' && !cell) quoted = true;
      else if (one === sign) {
        cells.push(cell);
        cell = "";
      } else if (one === "\n") {
        end();
        began = line;
      } else if (one !== "\r") cell += one;
    }
    if (rows.length < most) end();
    return { rows, closed: !quoted };
  }
  /* What parts the cells: the sign that gives most of the first records one number of them. */
  function signOf(path, text) {
    if (/\.tsv$/i.test(path)) return "\t";
    let best = { share: 0, columns: 0, sign: "," };
    for (const sign of SIGNS) {
      const many = new Map(), { rows } = read(text.slice(0, 20000), sign, 40);
      for (const { cells } of rows) many.set(cells.length, (many.get(cells.length) || 0) + 1);
      const [columns, count] = [...many].reduce((most, one) => (one[1] > most[1] ? one : most), [0, 0]), share = count / rows.length;
      if (columns > 1 && (share > best.share || (share === best.share && columns > best.columns))) best = { share, columns, sign };
    }
    return best.sign;
  }
  const value = (cell) => NUMBER.test(cell.trim()) || DATE.test(cell.trim());
  const mostly = (rows, column, test) => {
    const there = rows.slice(0, 200).map(({ cells }) => cells[column] || "").filter((cell) => cell.trim());
    return there.length > 0 && there.filter(test).length >= there.length * 0.9;
  };
  /* Whether these are names of columns: no number among them, or one that has numbers under it and is none itself. */
  function names(first, rest) {
    if (!first?.some((cell) => cell.trim())) return false;
    return !first.some(value) || first.some((cell, column) => cell.trim() && !value(cell) && mostly(rest, column, value));
  }

  function create({ t, escape, formatNumber, changeLines, pieces }) {
    function table(first, rows, more = {}) {
      const head = names(first, rows.filter((row) => row.cells)) ? first : null;
      const width = Math.min(COLUMNS, rows.reduce((most, { cells }) => Math.max(most, cells?.length || 0), first?.length || 0));
      const there = rows.filter((row) => row.cells);
      const numbers = Array.from({ length: width }, (_one, column) => mostly(there, column, (cell) => NUMBER.test(cell.trim())));
      return { head, rows, width, numbers, ...more };
    }
    /* A whole file; cut: its beginning, which may end inside of a cell. null: it cannot be read as a table, or a quote near its
       beginning was left open, and all that follows would be one cell. */
    function whole(path, text, cut = false) {
      const { rows, closed } = read(text, signOf(path, text));
      if (!closed && (!cut || rows.pop()?.cells.join("").length > ROW)) return null;
      if (!rows.length) return null;
      const made = table(rows[0].cells, rows.slice(1));
      return made.head ? made : table(null, rows);
    }
    /* What has changed. head: the first record of the file, which names its columns. null: a change ends inside a cell. */
    function change(path, content, head) {
      const told = changeLines.read(content.split("\n")), lines = told.filter(([kind]) => ["add", "remove", ""].includes(kind)).map(([, words]) => words.slice(1));
      const sign = signOf(path, [head, ...lines].join("\n")), rows = [];
      let was = 0, will = 0, block = null;
      const end = () => {
        if (!block) return true;
        const { rows: found, closed } = read(block.lines.join("\n"), sign);
        for (const { cells, line } of found) rows.push({ cells, line: block.from + line - 1, mark: block.mark });
        block = null;
        return closed;
      };
      for (const [kind, words, line] of told) {
        const mark = { add: "+", remove: "−", "": " " }[kind];
        if (mark === undefined || mark !== block?.mark) if (!end()) return null;
        if (kind === "place") {
          const place = PART.exec(line);
          if (place) [was, will] = [Number(place[1]), Number(place[2])];
          rows.push({ place: words });
        }
        if (mark === undefined) continue;
        block ||= { mark, lines: [], from: mark === "−" ? was : will };
        block.lines.push(words.slice(1));
        if (mark !== "+") was++;
        if (mark !== "−") will++;
      }
      if (!end()) return null;
      const first = read(head || "", sign, 1).rows[0]?.cells || null, there = rows.filter((row) => row.cells);
      const fresh = there.every((row) => row.mark === "+"); // a new file: nothing in it is newer than the rest
      // The names stand above the table: among its rows they are said once more only when they are what has changed.
      const named = (row) => row.line === 1 && row.cells?.join("\0") === first?.join("\0"), others = rows.filter((row) => !named(row));
      const renamed = !fresh && there.some((row) => row.line === 1 && row.mark === "−" && !named(row));
      const made = table(first, !renamed && names(first, others.filter((row) => row.cells)) ? others : rows, { changed: true, fresh });
      if (!fresh) pair(made.rows);
      return made;
    }
    /* Rows taken away with rows added in their place: which cells of them are others. */
    function pair(rows) {
      for (let at = 0; at < rows.length;) {
        const from = at;
        while (rows[at]?.mark === "−") at++;
        const middle = at;
        while (rows[at]?.mark === "+") at++;
        const old = rows.slice(from, middle), fresh = rows.slice(middle, at);
        if (at === from) at++;
        for (const [index, row] of fresh.entries()) {
          const twin = old.length === fresh.length ? old[index] : old.find((one) => one.cells[0] === row.cells[0]);
          if (!twin) continue;
          const other = new Set(row.cells.map((cell, column) => (cell !== twin.cells[column] ? column : -1)));
          if (row.cells.some((_cell, column) => !other.has(column))) row.other = twin.other = other;
        }
      }
    }

    function cells(row, { width, numbers }) {
      let out = "";
      for (let column = 0; column < width; column++) {
        const text = row.cells[column] ?? "", kind = [numbers[column] && "number", row.other?.has(column) && "other"].filter(Boolean).join(" ");
        out += `<td${kind ? ` class="${kind}"` : ""}${text.length > 40 || text.includes("\n") ? ` title="${escape(text.slice(0, 2000))}"` : ""}>${escape(text.length > CELL ? text.slice(0, CELL) + "…" : text)}</td>`;
      }
      return out;
    }
    function lines(made, from, to) {
      return made.rows.slice(from, to).map((row) => row.place
        ? `<tr class="table-place"><td></td><td colspan="${made.width}"><span>${escape(row.place)}</span></td></tr>`
        : `<tr${(!made.fresh && { "+": ' class="row-added"', "−": ' class="row-removed"' }[row.mark]) || ""}><th scope="row">${!made.fresh && row.mark?.trim() ? `<i>${row.mark}</i>` : ""}${row.line}</th>${cells(row, made)}</tr>`).join("");
    }
    function markup(made, label) {
      const above = Array.from({ length: made.width }, (_one, column) => {
        const name = made.head ? made.head[column] ?? "" : formatNumber(column + 1);
        return `<th scope="col" class="${[made.numbers[column] && "number", !made.head && "unnamed"].filter(Boolean).join(" ")}"${name.length > 40 ? ` title="${escape(name)}"` : ""}>${escape(name.slice(0, CELL))}</th>`;
      }).join("");
      return `<div class="data-table${made.changed ? " changed" : ""}${made.fresh ? " fresh" : ""}" dir="ltr" tabindex="0" role="region" aria-label="${escape(label)}"><table>` +
        `<thead><tr><th scope="col" aria-label="${escape(t("tableLine"))}"></th>${above}</tr></thead><tbody>${lines(made, 0, FIRST)}</tbody></table>${pieces.rest(made.rows.length, FIRST, MORE, (from, to) => lines(made, from, to))}</div>`;
    }
    return { whole, change, markup };
  }
  return { create, named, read, signOf };
})();
