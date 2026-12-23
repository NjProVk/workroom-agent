/* What a settings file would change besides the look and habits (services/settings_transfer.py, ASKED): each such
   thing named, with what is now and what would be, taken only when it is ticked. */
window.SettingsImport = (function settingsImport() {
  "use strict";

  const value = (what, t) => (typeof what === "boolean" ? t(what ? "settingOn" : "settingOff") : what === "" ? t("settingEmpty") : String(what));

  function change(row, { t, escape }) {
    const name = escape(t(row.label));
    // A prompt or a list: opened to be read, the new one whole.
    if (typeof row.to === "string" && (row.to.includes("\n") || row.to.length > 90))
      return `<details><summary>${name}</summary><pre dir="auto">${escape(row.to)}</pre></details>`;
    return `<p>${name}: ${escape(Way.along(value(row.from, t), value(row.to, t)))}</p>`;
  }

  /* The names ticked, or null when the user thought better of it. */
  async function choose(rows, { t, escape, ask }) {
    const list = document.createElement("div");
    list.className = "settings-changes";
    list.innerHTML = rows.map((row, index) => `<section class="settings-change"><input type="checkbox" id="import-${index}" value="${escape(row.name)}">` +
      `<div><label for="import-${index}">${escape(row.title === undefined ? t(row.label) : t("importScheme").replace("{name}", () => row.title))}</label>` +
      `${row.changes.map((one) => change(one, { t, escape })).join("")}</div></section>`).join("");
    const go = await ask({ title: t("importAskTitle"), text: t("importAskText"), yes: t("importAskTake"), danger: false, body: list });
    return go ? [...list.querySelectorAll("input:checked")].map((input) => input.value) : null;
  }

  return { choose };
})();
