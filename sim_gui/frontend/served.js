/* The page in a browser at the other end of an SSH line (`workroom serve`): the app works on a computer without a screen, and this one is another.
   So whoever comes in says the code that stands in the terminal, once; the clipboard, the links and the files to attach are this computer's; and
   where the app would open a window of its system's to choose a file, the path there is written here instead. The clipboard, the files and the paths
   go this way in the app's own window as well, when the app itself has no screen: it was started from an SSH line, and the window was opened at the
   computer since. */
window.ServedPage = (() => {
  "use strict";
  const KEPT = "workroom-served", CHAT = "workroom-chat", CODE = /^([a-z0-9]{4})-?([a-z0-9]{4})$/i;
  const here = document.documentElement.hasAttribute("data-served"); // by the server that gives it out (page_server.py)
  // The page's policy lets it speak to 127.0.0.1 by that name alone.
  if (here && location.hostname === "localhost") location.replace(location.href.replace("//localhost", "//127.0.0.1"));
  const $ = (selector) => document.querySelector(selector);

  function create(host) {
    const listeners = { r: [], c: [] };
    let socket = null, word = sessionStorage.getItem(KEPT) || "";

    /* One try to come in: "" when it did, or why not: "none" (no code was said), "wrong", "gone" (nobody answers). */
    const join = (asked) => new Promise((done) => {
      const made = new WebSocket(`ws://${location.host}/?${new URLSearchParams(asked)}`);
      made.onmessage = ({ data }) => {
        const said = data.slice(1);
        if (data[0] === "w") {
          ({ word } = JSON.parse(said));
          sessionStorage.setItem(KEPT, word);
          socket = made;
          done("");
        } else if (data[0] === "n") done(JSON.parse(said).why);
        else listeners[data[0]].forEach((listener) => listener(said));
      };
      made.onclose = () => {
        done("gone");
        if (made === socket) cut();
      };
    });
    const pause = (time) => new Promise((done) => setTimeout(done, time));
    /* The line was cut: the SSH one mostly. It is looked for again and again, and the page goes on where it was. */
    async function cut() {
      host.lost();
      for (;;) {
        const why = await join({ word });
        if (!why) return host.back();
        if (why !== "gone") return location.reload(); // `workroom serve` was started anew: it wants its new code
        await pause(2000);
      }
    }
    const form = (why) => new Promise((done) => {
      const box = $("#served-enter"), field = $("#served-code");
      box.hidden = false;
      $(".first-look").classList.add("asks");
      $("#served-wrong").hidden = why !== "wrong";
      field.value = "";
      field.focus();
      box.onsubmit = (event) => {
        event.preventDefault();
        const code = CODE.exec(field.value.trim());
        if (!code) {
          $("#served-wrong").hidden = false;
          field.select();
          return;
        }
        done(`${code[1]}-${code[2]}`);
      };
    });
    async function enter() {
      const code = CODE.exec(location.hash.slice(1));
      history.replaceState(null, "", location.pathname); // good once: it is no part of a bookmark
      let why = word ? await join({ word }) : "none";
      if (why && code) why = await join({ code: `${code[1]}-${code[2]}` });
      while (why) {
        if (why === "gone") {
          await pause(1500);
          why = await join(word ? { word } : {});
        } else why = await join({ code: await form(why) });
      }
      $("#served-enter").hidden = true;
      $(".first-look").classList.remove("asks");
      return { request: (raw) => socket.send(raw), response: { connect: (listener) => listeners.r.push(listener) }, changed: { connect: (listener) => listeners.c.push(listener) } };
    }

    // What is this computer's -------------------------------------------------------------------------------------------
    const png = (data) => new Blob([Uint8Array.from(atob(data), (sign) => sign.charCodeAt(0))], { type: "image/png" });
    /* The files to attach are chosen here and go as a dropped file does: with their words, not by a path of the other computer. */
    const files = () => new Promise((done) => {
      const input = Object.assign(document.createElement("input"), { type: "file", multiple: true });
      input.onchange = async () => { await host.attach(input.files); done([]); };
      input.oncancel = () => done([]);
      input.click();
    });
    const visit = async ({ url }) => { if (/^https?:/i.test(url)) window.open(url, "_blank", "noopener"); return true; };
    const own = {
      copy: async ({ text }) => { await navigator.clipboard.writeText(String(text ?? "")); return true; },
      copy_image: async ({ data }) => { await navigator.clipboard.write([new ClipboardItem({ "image/png": png(data) })]); return true; },
      paste: () => navigator.clipboard.readText(),
      attach: files,
      ...(here && { open_url: visit, window_state: async () => true }), // the app's own window is on the same computer
    };

    // A path of the other computer ----------------------------------------------------------------------------------------
    /* wrong: what was not there under the path that was written before. */
    async function path({ kind = "file", what = "", start = "", wrong = "" }) {
      const { t } = host, body = document.createElement("div"), many = kind === "files";
      body.className = "setting-field served-path";
      const field = document.createElement(many ? "textarea" : "input");
      Object.assign(field, { id: "served-path", value: start, spellcheck: false, autocomplete: "off" });
      if (many) field.rows = 4;
      const label = Object.assign(document.createElement("label"), { htmlFor: field.id, textContent: t({ folder: "servedFolder", save: "servedSave", files: "servedFiles" }[kind] || "servedFile") });
      body.append(label, field);
      if (wrong) body.append(Object.assign(document.createElement("small"), { className: "field-error", role: "alert", textContent: wrong }));
      field.addEventListener("keydown", (event) => {
        if (event.key !== "Enter" || many) return;
        event.preventDefault();
        field.closest(".settings-confirm").answer(true);
      });
      setTimeout(() => { field.focus(); field.setSelectionRange(field.value.length, field.value.length); });
      if (await host.ask({ title: what || t("servedPathTitle"), text: here ? t("servedPathText") : "", yes: t("servedPathYes"), danger: false, body }) !== true) return null;
      const said = field.value.split("\n").map((line) => line.trim()).filter(Boolean);
      return said.length ? said : null;
    }

    /* A request of the page: what is of this computer is done here, all else by the app; one that wants a path is asked again with it. */
    async function take(method, args, ask) {
      if (own[method]) return own[method](args);
      try {
        return await ask(method, args);
      } catch (error) {
        const what = String(error.wrong?.values?.what);
        if (error.wrong?.key === "servedOpensNothing" && /^https?:/i.test(what)) return visit({ url: what });
        if (!String(error.wrong?.key).startsWith("pathWanted")) throw error;
        for (let about = error.wrong.values || {}; ;) {
          const paths = await path(about);
          if (!paths) return null;
          try {
            return await ask(method, args, paths);
          } catch (refused) {
            const key = refused.wrong?.key, there = key === "consoleFileThere";
            if (there && await host.ask({ title: refused.message, text: "", yes: host.t("consoleWriteOver") }) === true)
              return ask(method, { ...args, write_over: true }, paths);
            if (!there && !["pathNoFile", "trayNoFolder"].includes(key)) throw refused;
            about = { ...about, start: paths.join("\n"), wrong: there ? "" : refused.message };
          }
        }
      }
    }

    // The chat that is open in this tab, for when it is loaded again.
    const keep = () => window.agentSimReady && sessionStorage.setItem(CHAT, host.open());
    if (here) for (const going of ["pagehide", "visibilitychange"]) window.addEventListener(going, keep);
    const left = (chats) => (here && chats.some(({ id }) => id === sessionStorage.getItem(CHAT)) ? sessionStorage.getItem(CHAT) : "");
    return { enter, take, left };
  }
  return { here, create };
})();
