"use strict";
window.BrowserPanel = {
  /* page: the large view in a tab of its own; openPage opens that tab. shared holds who drives
     the browser, so the side panel and the tab agree. extras: what else is done in the panel (point_mode.js,
     shown_record.js), each with its own part of it. */
  create({ rpc, escape, icon, t, session, chosen, showSession, settings, error, page = false, openPage = null, extras = [],
           shared = { takenOver: null } }) {
    let root = null,
      timer = null,
      generation = 0,
      frame = null,
      busy = false,
      inputChain = Promise.resolve(),
      pending = 0,
      text = "",
      textTimer,
      mountedSession = null,
      closeArmed = 0;
    /* While the agent's turn runs, the view only watches: a stray wheel, click or key would
       otherwise scroll, click or type in the page the agent is working on. Taking over is an
       explicit choice; it lasts until the turn ends or the user hands control back. */
    const agentWorking = () => ["starting", "running", "waiting"].includes(session()?.status);
    const locked = () => agentWorking() && shared.takenOver !== session()?.id && !parts.some((part) => part.mine?.()); // a tab that is recorded is the person's: the agent works in another
    const call = (action, args = {}) =>
      rpc("browser", { id: session()?.id, action, args });
    // Input waits for the input before it, but a backlog of clicks on a page that does not
    // answer is dropped instead of firing all at once later.
    const MAX_PENDING = 4;
    // kept: a press or a release of a drag is never dropped, or the page would keep the button down.
    function enqueue(action, args, kept = false) {
      if (busy && action !== "close" && !kept) return Promise.resolve();
      if (action !== "close" && !kept && pending >= MAX_PENDING) {
        status(t("browserBusy"));
        return Promise.resolve();
      }
      const targetId = session()?.id;
      pending++;
      inputChain = inputChain
        .catch(() => {})
        .then(() => rpc("browser", { id: targetId, action, args }))
        .finally(() => {
          pending--;
          refreshSoon();
        });
      inputChain.catch((exc) => status(exc.message || String(exc)));
      return inputChain;
    }
    const parts = extras.map((extra) => extra.attach({ page, root: () => root, frame: () => frame, locked, status, call,
      enqueue: (action, args) => enqueue(action, args).catch(() => {}) }));
    const each = (what, ...args) => parts.map((part) => part[what]?.(...args));
    function status(message) {
      const line = root?.querySelector(".browser-status");
      if (line) line.textContent = message;
    }
    /* The page answers a click with a new picture soon after, not on the next second. */
    function refreshSoon() {
      if (!root?.isConnected) return;
      clearTimeout(timer);
      timer = setTimeout(poll, 120);
    }
    /* The large view fills its tab and keeps the page's proportions: the picture's box is the
       page itself, so a click lands where it was aimed. */
    function fit() {
      if (!page || !root || !frame?.width || !frame?.height) return;
      const viewport = root.querySelector(".browser-viewport");
      const image = root.querySelector(".browser-image");
      const width = Math.max(1, Math.min(viewport.clientWidth, (viewport.clientHeight * frame.width) / frame.height));
      image.style.width = Math.floor(width) + "px";
    }
    /* Where the click went, so a click that did reach the page is visible at once. */
    function mark(event, failed = false) {
      const viewport = root?.querySelector(".browser-viewport");
      if (!viewport) return;
      const box = viewport.getBoundingClientRect();
      const dot = document.createElement("span");
      dot.className = "browser-click" + (failed ? " failed" : "");
      dot.style.left = UiZoom.page(event.clientX - box.left) + viewport.scrollLeft + "px";
      dot.style.top = UiZoom.page(event.clientY - box.top) + viewport.scrollTop + "px";
      viewport.append(dot);
      setTimeout(() => dot.remove(), 650);
    }
    /* Dragging: sliders, range inputs, maps, drag and drop. A press that moves a few pixels
       becomes a drag: the page gets the press, every position the pointer passes while the
       button is held, and the release, as they happen. The picture refreshes quickly meanwhile,
       so what is being dragged can be seen moving. A press that does not move stays a click. */
    const DRAG_START = 4, DRAG_BATCH = 150;
    let drag = null,
      dragged = false;
    function pagePoint(image, event) {
      const box = image.getBoundingClientRect();
      return {
        x: Math.max(0, Math.min(frame.width, ((event.clientX - box.left) * frame.width) / box.width)),
        y: Math.max(0, Math.min(frame.height, ((event.clientY - box.top) * frame.height) / box.height)),
      };
    }
    function pointer(event) {
      const viewport = root?.querySelector(".browser-viewport");
      if (!viewport) return;
      let dot = viewport.querySelector(".browser-pointer");
      if (!event) {
        dot?.remove();
        return;
      }
      if (!dot) {
        dot = document.createElement("span");
        dot.className = "browser-pointer";
        viewport.append(dot);
      }
      const box = viewport.getBoundingClientRect();
      dot.style.left = UiZoom.page(event.clientX - box.left) + viewport.scrollLeft + "px";
      dot.style.top = UiZoom.page(event.clientY - box.top) + viewport.scrollTop + "px";
    }
    function sendMoves(gesture) {
      // One batch on its way at a time; positions gathered meanwhile go together next.
      if (gesture.sending || !gesture.points.length || gesture.ended) return;
      gesture.sending = true;
      const points = gesture.points.splice(0).slice(-DRAG_BATCH);
      enqueue("drag", { points }, true)
        .catch(() => {})
        .finally(() => {
          gesture.sending = false;
          sendMoves(gesture);
        });
    }
    function watchDrags(image) {
      image.addEventListener("pointerdown", (event) => {
        if (event.button !== 0 || !frame?.connected || busy || locked()) return;
        drag = { id: event.pointerId, from: [event.clientX, event.clientY], start: pagePoint(image, event),
                 last: null, points: [], moving: false, sending: false, ended: false };
        image.setPointerCapture?.(event.pointerId);
      });
      image.addEventListener("pointermove", (event) => {
        const gesture = drag;
        if (!gesture || event.pointerId !== gesture.id) return;
        if (!gesture.moving) {
          if (Math.hypot(event.clientX - gesture.from[0], event.clientY - gesture.from[1]) < DRAG_START) return;
          gesture.moving = true;
          root.classList.add("dragging");
          flushText();
          enqueue("press", gesture.start, true).catch((exc) => status(exc.message || String(exc)));
        }
        event.preventDefault();
        gesture.last = pagePoint(image, event);
        gesture.points.push(gesture.last);
        pointer(event);
        sendMoves(gesture);
      });
      const finish = (event) => {
        const gesture = drag;
        if (!gesture || event.pointerId !== gesture.id) return;
        drag = null;
        image.releasePointerCapture?.(event.pointerId);
        if (!gesture.moving) return; // a click: the click handler sends it
        gesture.ended = true;
        dragged = true;
        setTimeout(() => (dragged = false), 300); // no click follows a release outside the picture
        root.classList.remove("dragging");
        pointer(null);
        const end = event.type === "pointerup" && frame?.connected ? pagePoint(image, event) : gesture.last || gesture.start;
        const rest = gesture.points.splice(0).slice(-DRAG_BATCH);
        if (rest.length) enqueue("drag", { points: rest }, true).catch(() => {});
        enqueue("release", end, true).catch((exc) => status(exc.message || String(exc)));
      };
      image.addEventListener("pointerup", finish);
      image.addEventListener("pointercancel", finish);
      image.addEventListener("lostpointercapture", finish);
    }
    /* A list of the page: the browser opens it in a window of its own, which the picture does not have. */
    function pickFrom({ place, options }, event) {
      const viewport = root.querySelector(".browser-viewport"), box = viewport.getBoundingClientRect();
      const list = document.createElement("select"), spot = document.createElement("span");
      for (const { text, value, on, off } of options) Object.assign(list.appendChild(new Option(text, value, on, on)), { disabled: !!off });
      spot.className = "browser-spot";
      spot.dataset.name = t("browserList");
      spot.tabIndex = -1;
      spot.style.left = UiZoom.page(event.clientX - box.left) + viewport.scrollLeft + "px";
      spot.style.top = UiZoom.page(event.clientY - box.top) + viewport.scrollTop + "px";
      spot.addEventListener("focus", () => {
        root.querySelector(".browser-image").focus({ preventScroll: true });
        spot.remove();
      });
      list.addEventListener("change", () => enqueue("choose", { place, value: list.value }).catch(() => {}));
      viewport.querySelector(".browser-spot")?.remove();
      viewport.append(spot);
      InlineSelect.open(list, spot);
    }
    async function flushText() {
      clearTimeout(textTimer);
      if (text) {
        const value = text;
        text = "";
        await enqueue("text", { text: value });
      }
    }
    function stop() {
      generation++;
      clearTimeout(timer);
      clearTimeout(textTimer);
      each("stop");
      root = null;
      frame = null;
      text = "";
      mountedSession = null;
    }
    function controls() {
      if (!root) return;
      if (!agentWorking()) shared.takenOver = null;
      const watching = locked();
      root.querySelectorAll("button[data-browser], .browser-url, .browser-tabs, .browser-input input").forEach((element) => {
        const action = element.dataset.browser;
        element.disabled = ["takeover", "giveback", "open-page"].includes(action) ? false
          : busy || (action !== "start" && (!frame?.connected || watching));
      });
      root.classList.toggle("watching", watching && !!frame?.connected);
      root.querySelector(".browser-lock").hidden = !(watching && frame?.connected);
      // The user drives while the agent works: one click hands the browser back.
      root.querySelector(".browser-driving").hidden = !(agentWorking() && !watching && frame?.connected);
      if (frame?.connected && pending < MAX_PENDING) status(t(watching ? "browserAgentDrivingStatus" : "sameMcpBrowser"));
      const image = root.querySelector(".browser-image");
      if (watching) image.removeAttribute("tabindex");
      else image.tabIndex = 0;
      InlineSelect.refresh(root.querySelector(".browser-tabs"));
      each("draw");
    }
    function display(value) {
      frame = value;
      controls();
      if (!value.connected) {
        const image = root.querySelector(".browser-image");
        image.hidden = true;
        image.removeAttribute("src");
        root.querySelector(".browser-empty").hidden = false;
        root.querySelector(".browser-url").value = "";
        const tabs = root.querySelector(".browser-tabs");
        tabs.replaceChildren();
        tabs._html = "";
        InlineSelect.refresh(tabs);
      }
    }
    async function close(button) {
      if (busy || !frame?.connected || locked()) return;
      // Closing ends the agent's browser with all its tabs, so it takes a second click.
      if (Date.now() - closeArmed > 4000) {
        closeArmed = Date.now();
        button.classList.add("armed");
        button.title = t("closeBrowserConfirm");
        setTimeout(() => {
          button.classList.remove("armed");
          button.title = t("closeBrowser");
        }, 4000);
        return;
      }
      closeArmed = 0;
      button.classList.remove("armed");
      busy = true;
      const token = ++generation;
      clearTimeout(timer);
      clearTimeout(textTimer);
      text = "";
      controls();
      try {
        const value = await enqueue("close", {});
        if (token === generation && root?.isConnected) display(value);
      } catch (exc) {
        error(exc);
      } finally {
        busy = false;
        controls();
        if (token === generation && root?.isConnected) poll();
      }
    }
    let polling = false,
      again = false;
    async function poll() {
      // One picture request at a time; a refresh asked for meanwhile follows right after it.
      if (polling) {
        again = true;
        return;
      }
      const token = generation;
      if (!root?.isConnected || !session()?.id) return;
      polling = true;
      try {
        const value = await call("frame", Object.assign({}, ...each("asks")));
        if (token !== generation || !root?.isConnected) return;
        display(value);
        root.querySelector(".browser-status").textContent = value.connected
          ? t(locked() ? "browserAgentDrivingStatus" : "sameMcpBrowser")
          : value.available
            ? t("browserReady")
            : t("enableBrowserMcp");
        const image = root.querySelector(".browser-image");
        const empty = root.querySelector(".browser-empty");
        image.hidden = !value.connected;
        empty.hidden = !!value.connected;
        if (value.connected) {
          image.src = value.image;
          image.style.aspectRatio = `${value.width} / ${value.height}`;
          fit();
          each("seen", value);
          const address = root.querySelector(".browser-url");
          if (document.activeElement !== address)
            address.value = value.url || "";
          const tabs = root.querySelector(".browser-tabs");
          // A subagent's tab bears its name: each agent of the chat works in its own.
          const agents = session()?.subagents || {};
          const html = (value.tabs || [])
            .map(
              (tab) =>
                `<option value="${escape(tab.id)}" ${tab.id === value.active ? "selected" : ""}>${escape((tab.agent ? (agents[tab.agent]?.name || (tab.agent.startsWith("show:") ? t("shownTab") : tab.agent)) + " · " : "") + (tab.title || tab.url || "about:blank"))}</option>`,
            )
            .join("");
          if (tabs._html !== html) {
            tabs.innerHTML = html;
            tabs._html = html;
            InlineSelect.refresh(tabs);
          }
        }
      } catch (exc) {
        if (token === generation && root?.isConnected)
          root.querySelector(".browser-status").textContent = exc.message;
      } finally {
        polling = false;
        // A view mounted again while this request ran asked for its own picture: give it one.
        if (root?.isConnected && (token === generation || again)) {
          clearTimeout(timer);
          timer = setTimeout(poll, again ? 120 : 1000);
        }
        again = false;
      }
    }
    async function start() {
      if (busy) return;
      busy = true;
      controls();
      try {
        const value = await rpc("browser_start", chosen());
        showSession(value);
        mountedSession = value.id;
        const token = generation;
        if (root)
          root.querySelector(".browser-status").textContent = t("starting");
        for (
          let attempt = 0;
          attempt < 90 && root && token === generation;
          attempt++
        ) {
          try {
            const state = await call("state");
            if (state.available && !state.starting) {
              await call("init");
              break;
            }
          } catch (_error) {}
          await new Promise((resolve) => setTimeout(resolve, 500));
        }
        clearTimeout(timer);
        poll();
      } catch (exc) {
        error(exc);
      } finally {
        busy = false;
        controls();
      }
    }
    function mount(container) {
      if (
        root?.isConnected &&
        root.parentElement === container &&
        mountedSession === session()?.id
      )
        return;
      stop();
      mountedSession = session()?.id;
      root = document.createElement("section");
      root.className = "browser-panel" + (page ? " browser-page" : "");
      const openButton = page || !openPage ? "" : `<button class="icon-button small" data-browser="open-page" title="${escape(t("browserOpenPage"))}" aria-label="${escape(t("browserOpenPage"))}">${icon("monitor")}</button>`;
      root.innerHTML = `<div class="browser-navigation"><button class="icon-button small" data-browser="back" title="${escape(t("back"))}">${icon("arrow-left")}</button><button class="icon-button small" data-browser="forward" title="${escape(t("forward"))}">${icon("arrow-right")}</button><button class="icon-button small" data-browser="refresh" title="${escape(t("refresh"))}">${icon("refresh")}</button><input class="browser-url" placeholder="https://…" aria-label="URL">${openButton}</div><div class="browser-tabbar"><select class="browser-tabs" aria-label="${escape(t("browserTabs"))}"></select><button class="icon-button small" data-browser="new_tab" title="${escape(t("newTab"))}">${icon("plus")}</button></div><div class="browser-driving" hidden>${icon("monitor")}<span>${escape(t("browserYouDrive"))}</span><button class="btn" data-browser="giveback" title="${escape(t("browserGiveBackHelp"))}">${escape(t("browserGiveBack"))}</button></div><div class="browser-viewport"><div class="browser-lock" hidden>${icon("lock")}<span>${escape(t("browserAgentDriving"))}</span><button class="btn" data-browser="takeover" title="${escape(t("browserTakeOverHelp"))}">${escape(t("browserTakeOver"))}</button></div><img class="browser-image" tabindex="0" hidden draggable="false" alt="${escape(t("browserView"))}"><div class="browser-empty">${icon("globe")}<strong>${escape(t("mcpBrowser"))}</strong><p>${escape(t("sameMcpBrowser"))}</p><button class="btn primary" data-browser="start">${escape(t("startBrowser"))}</button><button class="btn" data-action="browser-settings">${escape(t("settings"))}</button></div></div><div class="browser-status">${escape(t("loading"))}</div><div class="browser-input"><input placeholder="${escape(t("browserType"))}" aria-label="${escape(t("browserType"))}"><button class="btn" data-browser="type">${escape(t("insertText"))}</button></div>`;
      const closeButton = document.createElement("button");
      closeButton.className = "icon-button small";
      closeButton.dataset.browser = "close";
      closeButton.title = t("closeBrowser");
      closeButton.setAttribute("aria-label", t("closeBrowser"));
      closeButton.innerHTML = icon("close");
      container.replaceChildren(root);
      if (page) new ResizeObserver(fit).observe(root.querySelector(".browser-viewport"));
      InlineSelect.attach(root.querySelector(".browser-tabs"));
      each("mount");
      root.querySelector(".browser-navigation").append(closeButton); // last of all: beside the address it looked like clearing it
      if (!session()?.id) status(""); // a chat that has not begun: nobody is asked for a picture yet
      controls();
      root.addEventListener("click", async (event) => {
        const button = event.target.closest("[data-browser]");
        if (button) {
          try {
            const action = button.dataset.browser;
            if (action === "close") {
              await close(button);
              return;
            }
            if (action === "takeover" || action === "giveback") {
              // Handing back restores the guard against stray clicks while the agent works.
              shared.takenOver = action === "takeover" ? session()?.id : null;
              shared.changed?.();
              controls();
              refreshSoon();
              return;
            }
            if (action === "open-page") {
              openPage?.();
              return;
            }
            if (busy) return;
            if (action === "start") {
              await start();
              return;
            }
            await flushText();
            if (["back", "forward", "refresh"].includes(action))
              await enqueue("history", { direction: action });
            if (action === "new_tab") await enqueue("new_tab", {});
            if (action === "type") {
              const input = root.querySelector(".browser-input input");
              await enqueue("text", { text: input.value });
              input.value = "";
            }
          } catch (exc) {
            error(exc);
          }
          return;
        }
        if (event.target.matches(".browser-image") && dragged) {
          dragged = false; // the end of a drag, already sent as a release
          return;
        }
        if (event.target.matches(".browser-image") && frame?.connected && !busy && !locked()) {
          const box = event.target.getBoundingClientRect();
          const point = {
            x: ((event.clientX - box.left) * frame.width) / box.width,
            y: ((event.clientY - box.top) * frame.height) / box.height,
            // 2 on the second click of a double click: the page selects a word, opens an item.
            count: Math.min(3, event.detail || 1),
          };
          event.target.focus();
          mark(event);
          await flushText();
          try {
            const answer = await enqueue("click", point);
            if (answer?.choices) pickFrom(answer.choices, event);
          } catch (_exc) {
            mark(event, true);
          }
        }
      });
      // A press that moved a pixel started dragging the picture, and the click never came.
      root.querySelector(".browser-image").addEventListener("dragstart", (event) => event.preventDefault());
      watchDrags(root.querySelector(".browser-image"));
      root
        .querySelector(".browser-url")
        .addEventListener("keydown", async (event) => {
          event.stopPropagation();
          if (event.key !== "Enter") return;
          event.preventDefault();
          let url = event.target.value.trim();
          if (!/^[a-z]+:/i.test(url)) url = "https://" + url;
          await enqueue("navigate", { url });
        });
      root
        .querySelector(".browser-tabs")
        .addEventListener("change", (event) =>
          enqueue("tab", { id: event.target.value }),
        );
      root.querySelector(".browser-image").addEventListener(
        "wheel",
        (event) => {
          // Watching: the wheel scrolls this panel, not the agent's page.
          if (!frame?.connected || busy || locked()) return;
          event.preventDefault();
          const box = event.target.getBoundingClientRect();
          enqueue("scroll", {
            x: ((event.clientX - box.left) * frame.width) / box.width,
            y: ((event.clientY - box.top) * frame.height) / box.height,
            dx: event.deltaX,
            dy: event.deltaY,
          });
        },
        { passive: false },
      );
      root
        .querySelector(".browser-image")
        .addEventListener("keydown", async (event) => {
          if (locked()) return;
          event.stopPropagation();
          event.preventDefault();
          if (!frame?.connected || busy) return;
          if (event.key.length === 1 && !event.ctrlKey && !event.metaKey) {
            text += event.key;
            clearTimeout(textTimer);
            textTimer = setTimeout(flushText, 70);
          } else if (
            [
              "Enter",
              "Tab",
              "Backspace",
              "Escape",
              "ArrowLeft",
              "ArrowRight",
              "ArrowUp",
              "ArrowDown",
              "Delete",
              "Home",
              "End",
              "PageUp",
              "PageDown",
            ].includes(event.key)
          ) {
            await flushText();
            await enqueue("key", {
              key: event.key,
              modifiers:
                (event.altKey ? 1 : 0) |
                (event.ctrlKey ? 2 : 0) |
                (event.metaKey ? 4 : 0) |
                (event.shiftKey ? 8 : 0),
            });
          }
        });
      root
        .querySelector(".browser-input input")
        .addEventListener("keydown", (event) => {
          event.stopPropagation();
          if (event.key === "Enter") {
            event.preventDefault();
            root.querySelector('[data-browser="type"]').click();
          }
        });
      poll();
    }
    return { mount, stop, refresh: controls };
  },
};
