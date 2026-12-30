/* The change of a file line by line, the same wherever it is shown: the card that asks, the changes of a chat, the files of
   a turn, the review by parts and the phone. Where a part stands is said in words ("Lines 3–9") and not as "@@ -3,6 +3,7 @@";
   the name of the file stands above the change already. */
"use strict";
window.ChangeLines = (() => {
  const PART = /^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(?: (.*))?$/;
  // What git writes before the first part and what tells nothing to a reader of one file.
  const GIT = /^(?:diff --git |index [0-9a-f]+\.\.|(?:new|deleted) file mode |(?:old|new) mode |similarity index )/;
  const LEFT = /^… \(\+(\d+)\)$/; // the engine's own card: so many lines more

  function create({ t, escape, formatNumber = String }) {
    /* Lines of the file as it will be; as it was, where nothing is left of it. */
    function place(header) {
      const found = PART.exec(header);
      if (!found) return header;
      const [oldFrom, oldCount, newFrom, newCount] = [found[1], found[2] ?? 1, found[3], found[4] ?? 1].map(Number);
      if (!oldFrom && !oldCount) return t("hunkNewFile");
      const [from, count] = newFrom ? [newFrom, newCount] : [oldFrom, oldCount];
      const where = count > 1 ? t("diffLines").replace("{from}", formatNumber(from)).replace("{to}", formatNumber(from + count - 1))
        : t("diffLine").replace("{line}", formatNumber(from));
      return where + (found[5] ? " · " + found[5] : "");
    }

    /* [kind, words, the line itself where the words are not it] for each line that is shown. A part says how many lines it
       has, so a line of the file that looks like a header ("--- a comment of SQL", taken away) stays a line of the file. */
    function read(rows) {
      const told = [];
      let was = 0, will = 0;
      rows = rows.at(-1) === "" ? rows.slice(0, -1) : rows;
      for (let at = 0; at < rows.length; at++) {
        const line = rows[at], mark = line[0], part = PART.exec(line);
        if ((was > 0 || will > 0) && "+- \\".includes(mark || " ")) {
          if (mark !== "+" && mark !== "\\") was--;
          if (mark !== "-" && mark !== "\\") will--;
        } else if (part) {
          [was, will] = [part[2] ?? 1, part[4] ?? 1].map(Number);
          told.push(["place", place(line), line]);
          continue;
        } else if (line.startsWith("--- ") && rows[at + 1]?.startsWith("+++ ")) {
          at++;
          continue;
        } else if (GIT.test(line)) continue;
        const left = LEFT.exec(line);
        told.push(left ? ["note", t("hunkCut").replace("{count}", formatNumber(Number(left[1])))]
          : [mark === "+" ? "add" : mark === "-" ? "remove" : "—…\\".includes(mark || " ") ? "note" : "", line]);
      }
      return told;
    }

    const drawn = (told) => told.map(([kind, words, line]) =>
      `<span class="diff-line${kind ? " diff-" + kind : ""}"${line ? ` title="${escape(line)}"` : ""}>${escape(words) || " "}</span>`).join("");
    const markup = (rows) => drawn(read(rows));
    return { place, read, drawn, markup };
  }
  return { create };
})();
