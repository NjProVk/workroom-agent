/* Loaded before everything else. A page that lost one of its files (the app was too busy to give it
   out) has dead buttons or no looks at all: it loads itself once more, and only once. */
(function load() {
  "use strict";
  const KEY = "pageLoadedAgain";
  let again = false;
  addEventListener("error", ({ target }) => {
    if (!(target instanceof HTMLScriptElement || target instanceof HTMLLinkElement) || target.rel === "icon") return;
    if (again || document.readyState === "complete" || sessionStorage.getItem(KEY)) return;
    again = true;
    sessionStorage.setItem(KEY, "1");
    setTimeout(() => location.reload(), 300);
  }, true);
  addEventListener("load", () => { if (!again) sessionStorage.removeItem(KEY); });
})();
