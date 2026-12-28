/* What is typed in the palette (Ctrl+Shift+P), in the search of Settings and for a key of one's own finds a thing by its
   name, by its place and help, and by the other words people call it. Those are `searchAlso` in the locale files: by a
   setting's key, a page's name or a command's. A word that finds nothing is added there, in every language, and nowhere else. */
window.Finder = (() => {
  "use strict";
  // "темная" finds "тёмная" and "theme" finds "thème": the marks over letters are left out by many who type.
  const small = (text) => String(text || "").toLowerCase().normalize("NFC");
  const BARE = { đ: "d", ł: "l", ß: "ss" }; // whose mark is a part of the letter
  const plain = (text) => small(text).normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[đłß]/g, (letter) => BARE[letter]);
  const words = (text) => ` ${text.replace(/[^\p{L}\p{M}\p{N}]+/gu, " ")} `;

  /* How well a word answers: as a word of the name, as another word for the thing, as the beginning of either, and last as a
     piece of anything said of it ("система" has "тема" in it). */
  function fits({ name, also, all }, word) {
    if (name.includes(` ${word} `)) return 5;
    if (also.includes(` ${word} `)) return 4;
    if (name.includes(" " + word)) return 3;
    if (also.includes(" " + word)) return 2;
    return all.includes(word) ? 1 : 0;
  }
  /* The rows with every word, each with how well it answers; letters: how a text is read, with its marks or without. */
  function rated(query, rows, parts, letters, endings = false) {
    let asked = letters(query).split(/\s+/).filter(Boolean);
    if (endings) asked = asked.map((word) => (word.length > 4 ? word.slice(0, Math.max(4, word.length - 2)) : word));
    const phrase = " " + asked.join(" "), found = new Map();
    for (const row of rows) {
      const [name, also, more] = parts(row).map(letters), one = { name: words(name), also: words(also), all: `${name} ${also} ${more}` };
      const good = asked.length > 1 && (one.name.includes(phrase) || one.also.includes(phrase)) ? 6 : Math.min(...asked.map((word) => fits(one, word)));
      if (good) found.set(row, good);
    }
    return found;
  }
  /* The rows that answer, the best first. parts(row): its name, the other words for it, and the rest that is said of it. */
  function pick(query, rows, parts) {
    if (!query.trim()) return rows;
    let found = rated(query, rows, parts, plain);
    // Typed with its marks, a word is that word before one that differs in them ("chủ đề" is not "chữ").
    if (small(query) !== plain(query)) for (const [row, good] of rated(query, rows, parts, small)) found.set(row, good + 6);
    // Nothing: the same words with other endings ("обновлений" for "обновления").
    if (!found.size) found = rated(query, rows, parts, plain, true);
    return rows.filter((row) => found.has(row)).sort((a, b) => found.get(b) - found.get(a));
  }
  return { pick };
})();
