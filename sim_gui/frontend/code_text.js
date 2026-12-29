/* What is known of code in a message's words: where Markdown's ``` begin and end, what language it is, and whether a pasted text is
   code at all. The field (code_blocks.js) and the sent message read the same. */
window.CodeText = (() => {
  "use strict";
  const FENCE = /^( {0,3})(`{3,}|~{3,})[ \t]*([^`\n]*?)[ \t]*$/;
  const FENCED = /^ {0,3}(?:`{3}|~{3})/m;
  const closes = (line, fence) => new RegExp(`^ {0,3}${fence[0]}{${fence.length},}[ \\t]*$`).test(line);

  /* A text in pieces: words, code, words and so on, the words first and last, with where in the text the code stands. What is never
     closed is words. own: the field's way, where only a fence at the very beginning of its line, and none of these, is a block. */
  function split(text, own = null) {
    const lines = String(text ?? "").replace(/\r\n?/g, "\n").split("\n"), parts = [];
    let words = [], at = 0;
    for (let index = 0; index < lines.length; index++) {
      const found = FENCE.exec(lines[index]);
      if (!found) {
        words.push(lines[index]);
        at += lines[index].length + 1;
        continue;
      }
      const [, indent, fence, info] = found;
      let last = index + 1;
      while (last < lines.length && !closes(lines[last], fence)) last++;
      if (last >= lines.length) {
        words = words.concat(lines.slice(index));
        break;
      }
      const rows = lines.slice(index, last + 1), whole = rows.join("\n");
      if (own && (indent || own.has(whole))) words = words.concat(rows);
      else {
        const inside = rows.slice(1, -1), less = new RegExp(`^ {0,${indent.length}}`);
        parts.push({ words: words.join("\n") }, { fence, info, code: (indent ? inside.map((line) => line.replace(less, "")) : inside).join("\n"), whole, from: at, to: at + whole.length });
        words = [];
      }
      at += whole.length + 1;
      index = last;
    }
    parts.push({ words: words.join("\n") });
    return parts;
  }
  /* Whether a fence is still open at the end of this text: the next one closes it. */
  function inFence(text) {
    let fence = "";
    if (FENCED.test(text)) for (const line of text.split("\n")) {
      if (!fence) fence = FENCE.exec(line)?.[2] || "";
      else if (closes(line, fence)) fence = "";
    }
    return !!fence;
  }
  /* What stands before the code and after it. The fence is longer than any in the code itself, so that nothing in it ends the block. */
  function around(code, info = "", fence = "```") {
    const inside = code.match(new RegExp(`^[ \\t]*${fence[0]}{3,}`, "gm")) || [];
    const own = fence[0].repeat(inside.reduce((most, one) => Math.max(most, one.trim().length + 1), fence.length));
    return [own + info + "\n", "\n" + own];
  }

  const LANGS = ["python", "javascript", "typescript", "html", "css", "json", "bash", "powershell", "sql", "java", "csharp", "cpp", "c", "go", "rust", "php",
    "ruby", "kotlin", "swift", "yaml", "markdown"];
  const ALSO = { py: "python", js: "javascript", node: "javascript", ts: "typescript", sh: "bash", shell: "bash", zsh: "bash", console: "bash", ps1: "powershell",
    pwsh: "powershell", cs: "csharp", "c#": "csharp", "c++": "cpp", cc: "cpp", golang: "go", rs: "rust", rb: "ruby", kt: "kotlin", yml: "yaml", md: "markdown", htm: "html" };
  const KNOWN = new Set([...LANGS, ...("jsx tsx vue svelte scss sass less xml svg toml ini env diff patch dockerfile makefile cmake lua perl r dart scala elixir erlang " +
    "haskell clojure graphql proto text txt plaintext log csv tsv bat cmd vb asm latex tex regex http nginx mermaid visual objc zig nim julia matlab groovy gradle " +
    "terraform hcl solidity json5 jsonc jsonl ipynb qml awk sed vim fish").split(" ")]);
  /* The usual name of a language by the word after ```, or nothing when it is none. */
  function named(word) {
    const name = String(word || "").toLowerCase();
    return Object.hasOwn(ALSO, name) ? ALSO[name] : KNOWN.has(name) ? name : "";
  }
  /* The language of a block by all that stands after its ```: "python title=a.py" is python. */
  const langOf = (info) => named(info.split(/\s/)[0]) || info.split(/\s/)[0];

  // The signs a language is told by, the surest first.
  const SIGNS = [
    ["diff", /^(?:diff --git |@@ -\d+|--- \S.*\n\+\+\+ )/m],
    ["php", /<\?php\b/],
    ["html", /^\s*<(?:!doctype html|(?:html|head|body|div|span|p|section|main|nav|ul|ol|table|form|template|button|img|a|h[1-6])\b[^\n]*>)/i],
    ["json", (code) => {
      if (!/^\s*[[{]/.test(code)) return false;
      try { return typeof JSON.parse(code) === "object"; } catch { return /^\s*(?:\[\s*)?\{\s*"[^"\n]+"\s*:/.test(code); }
    }],
    ["dockerfile", /^FROM \S+[\s\S]*^(?:RUN|CMD|COPY|ENTRYPOINT|WORKDIR|ENV) /m],
    ["cpp", /^\s*#include\s*<(?:iostream|vector|string|map|memory|algorithm)>|^(?!\s*use ).*\bstd::|^\s*template\s*</m],
    ["c", /^\s*#include\s*[<"]|\bprintf\([^\n]*;/m],
    ["csharp", /^\s*using [A-Z][\w.]*;|^\s*namespace [A-Z]|\bConsole\.\w+\(/m],
    ["java", /^\s*import (?:static )?(?:java|javax|org|com)\.|\bSystem\.out\.|\bpublic (?:static |final |abstract )*(?:class|interface|enum|void)\b/m],
    ["rust", /\bfn \w+\s*[(<]|\blet mut\b|^\s*use \w+(?:::[\w{*]+)+|\bimpl(?:<[^>]*>)? \w/m],
    ["swift", /^\s*import (?:Foundation|UIKit|SwiftUI|Combine)\b|\bguard let\b|\bfunc \w+\([^)\n]*\w+: \w[^)\n]*\)/m],
    ["kotlin", /\bfun (?:\w+\.)?\w+\s*\(|\bval \w+\s*[:=]/],
    ["go", /^package \w+\s*$|^func (?:\(\w+ \*?\w+\) )?\w+\(/m],
    ["python", /^\s*(?:(?:async )?def \w+\s*\([^\n]*(?::|,|\()\s*(?:#.*)?$|class \w+[^{;\n]*:\s*$|from [\w.]+ import |import \w[\w.]*(?: as \w+)?(?:, \w[\w.]*)*\s*$|(?:if|elif|for|while|with|try|except|else)\b[^{;\n]*:\s*(?:#.*)?$|print\()/m],
    ["sql", /^\s*(?:select\b[\s\S]*\bfrom\b|insert into\b|update \S+\s+set\b|delete from\b|(?:create|alter|drop) (?:table|index|view|database)\b)/im],
    ["typescript", /^\s*(?:export )?(?:interface \w+[^\n]*\{|type \w+(?:<[^>\n]*>)? =)|[\w)\]?]: (?:string|number|boolean|void|unknown|any|Promise<|Record<)/m],
    ["ruby", (code) => /^\s*(?:def \w+|class [A-Z]\w*|module [A-Z]\w*|\S.* do(?: \|[^|\n]*\|)?)[^\n:{]*$/m.test(code) && /^\s*end\s*$/m.test(code)],
    ["javascript", /\b(?:const|let|var) [\w$[{][^\n]*=|\bfunction\b\s*\*?\s*[\w$]*\s*\(|=>|\brequire\(|^\s*(?:import|export)\b[^\n]*['"]|\bconsole\.\w+\(|\bdocument\.\w+/m],
    ["css", /^\s*[.#@:*\w][^\n{};]*\{\s*(?:\n\s*)?(?:\/\*[^\n]*\*\/\s*)?[\w-]+\s*:\s*[^;{}\n]+;/m],
    ["powershell", /^\s*(?:\$\w+\s*=|(?:Get|Set|New|Remove|Start|Stop|Write|Invoke|Test|Select|Where|ForEach|Import|Export)-[A-Z]\w+)|\$env:\w/m],
    ["bash", /^#!.*\b(?:ba|z|da)?sh\b|^\s*(?:\$ |sudo |apt(?:-get)? |brew |npm |npx |yarn |pnpm |pip3? |uv |git |cd |docker |curl |wget |chmod |mkdir |export \w+=|echo |source |cargo |python3? \S)/m],
    ["yaml", /^[\w-]+:(?:[ \t]*\n(?: {2,}[\w-]+:|\s*- )|[ \t]+[^\n]+\n[\w-]+:[ \t]*\n)/m],
    ["markdown", /^#{1,6} \S[\s\S]*^(?:[-*] |\d+\. |#{1,6} )/m],
  ];
  /* What language a piece of code is by its own signs; nothing when they do not tell. */
  function guess(code) {
    const head = code.slice(0, 6000);
    return SIGNS.find(([, sign]) => (typeof sign === "function" ? sign(head) : sign.test(head)))?.[0] || "";
  }

  const LETTERS = /[^\u0000-\u02ff\u2000-\u2bff]/; // of an alphabet that programs are not written in
  const WORD = /^\s*(?:import|from|def|class|function|func|fn|fun|const|let|var|val|return|if|elif|else|for|foreach|while|try|except|finally|catch|switch|case|public|private|protected|static|package|using|namespace|struct|enum|interface|type|async|await|export|with|raise|throw|yield|select|insert|update|where|join|begin|end)\b/i;
  const ENDS = /^\s*(?:end|done|fi|esac|else|pass|break;?|continue;?)\s*$/;
  const QUERY = /^\s*(?:SELECT|FROM|WHERE|JOIN|LEFT JOIN|INNER JOIN|ORDER BY|GROUP BY|HAVING|LIMIT|INSERT INTO|VALUES|UPDATE|SET|DELETE FROM|CREATE|ALTER|DROP)\s*[\w(*"`]/;
  const CHANGE = /^(?:diff --git |index [0-9a-f]{7}|@@ -\d|(?:---|\+\+\+) [ab]\/)/;
  const TOOL = /^\s*(?:\$ |(?:sudo|npm|npx|yarn|pnpm|pip3?|uv|git|docker|curl|wget|cargo|brew|apt|apt-get|cd|mkdir|chmod) [\w./-])/;
  function codey(line) {
    const bare = line.replace(/(["'`]).*?\1|(?:^|\s)\/\/.*$|(?:^|\s)#.*$/g, "''"); // without its texts and remarks
    if (/^\s*(?:[-*•–—] |\d+[.)] )/.test(line) || LETTERS.test(bare)) return false;
    if (/^\s*(?:\/\/|\/\*|\*\/|#include|#!|@\w+|<\?php|<\/?[a-z!][^>]*>|[{}()[\]]+[;,]?\s*$|"[^"\n]+"\s*:\s*\S)/.test(line) || [TOOL, ENDS, QUERY, CHANGE].some((one) => one.test(line))) return true;
    if (/[;{}]\s*$/.test(bare) && /[=().[\]<>:]|^\s*(?:return|break|continue|\})/.test(bare)) return true;
    if (WORD.test(line) && !/[.!?]\s*$/.test(bare) && /[=(){}[\]]|:\s*$|^\s*(?:return|from|import) [\w.]+(?:\s*$| import )/.test(bare)) return true;
    return /^\s*[\w$.[\]]+\s*(?:[-+*/|&:]?=|=>)\s*\S/.test(bare) || /^\s*[\w$.]+\([^)]*\)\s*[;:,{]?\s*$/.test(bare) || /^\s{2,}[\w$.]+\s*[({[]/.test(bare);
  }
  /* Whether pasted words are code: more than two lines, and half of them look so; a fifth is enough where the whole has the signs of a language. */
  function looksLikeCode(text) {
    const lines = text.split("\n").filter((line) => line.trim()).slice(0, 400), found = lines.filter(codey).length;
    return lines.length > 2 && ((found > 1 && found * 2 >= lines.length) || (found * 5 >= lines.length && !!guess(text)));
  }
  return { FENCE, FENCED, LANGS, split, inFence, closes, around, named, langOf, guess, looksLikeCode };
})();
