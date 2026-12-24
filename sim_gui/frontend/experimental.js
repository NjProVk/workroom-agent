/* Settings -> Experimental: things that are being tried out and may not stay. What has its place in the app stands there
   and not here; with nothing being tried out the page is not in the list, and what leads to it leads to Agent.
   A new one is a function of (draft) in TRIED that gives its section, by Features.frame. */
window.ExperimentalSettings = (function experimentalSettings() {
  "use strict";
  const TRIED = [];

  return { create(host) {
    const { state, t, escape, features } = host;
    const page = () => `<p class="settings-description">${escape(t("experimentalHelp"))}</p>` +
      TRIED.map((section) => section(state.settingsDraft, features)).join("");
    return { page, any: () => TRIED.length > 0 };
  } };
})();
