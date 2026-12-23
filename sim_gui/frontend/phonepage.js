/* Settings -> Experimental, "A page for a phone": the address the phone opens (as text and as a
   QR code), the pairing code the phone is let in by, the phones already let in, and whether a
   phone may only look. The page itself is served by the app (sim_gui/phone.py); this is what the
   computer shows about it. The server follows the saved settings, so a switch flipped here takes
   effect with Save. */
window.PhonePage = (function phonePage() {
  "use strict";

  /* A QR code as one SVG path: its rows are strings of 0 and 1, a quiet zone is added around them. */
  function qr(rows, label = "") {
    const size = rows.length, pad = 3;
    let path = "";
    rows.forEach((row, y) => {
      let x = 0;
      while (x < size) {
        if (row[x] !== "1") { x++; continue; }
        let end = x;
        while (end < size && row[end] === "1") end++;
        path += `M${x + pad} ${y + pad}h${end - x}v1h-${end - x}z`;
        x = end;
      }
    });
    const whole = size + pad * 2;
    return `<svg class="phone-qr" viewBox="0 0 ${whole} ${whole}" role="img" aria-label="${label}" shape-rendering="crispEdges">` +
      `<rect width="${whole}" height="${whole}" fill="#fff"/><path d="${path}" fill="#000"/></svg>`;
  }

  return { qr, create(host) {
    const { state, rpc, t, escape, icon, toast, field, toggle, renderSettings } = host;
    const view = { data: null, loading: false, timer: 0 };
    const shown = () => state.settingsDraft && state.settingsTab === "experimental" && !!document.querySelector('[data-experiment="phone_page"]');

    async function load() {
      if (view.loading) return;
      view.loading = true;
      try {
        view.data = await rpc("phone", { action: "state" });
      } catch (error) {
        toast(error.message, true);
      }
      view.loading = false;
      if (shown()) renderSettings();
    }

    const when = (seconds) => (seconds ? Way.time(new Date(seconds * 1000).toLocaleString(document.documentElement.lang || "en", { dateStyle: "short", timeStyle: "short" })) : "");
    function left(until) {
      const seconds = Math.max(0, Math.round(until - Date.now() / 1000));
      return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
    }
    /* The code's time runs out on the page, second by second; at its end the page asks anew. */
    function tick() {
      clearInterval(view.timer);
      view.timer = setInterval(() => {
        const node = document.querySelector("[data-phone-left]");
        if (!node || !view.data || !view.data.code) {
          clearInterval(view.timer);
          return;
        }
        if (view.data.code_until <= Date.now() / 1000) {
          clearInterval(view.timer);
          load();
        } else node.textContent = t("mobileCodeLeft").replace("{time}", left(view.data.code_until));
      }, 1000);
    }

    function body(indexing = false) {
      const settings = field("phone_port", "mobilePort", "mobilePortHelp", null, "number") + toggle("phone_view_only", "mobileViewOnly", "mobileViewOnlyHelp") +
        `<p class="check-warning">${icon("shield")}<span>${escape(t("mobileWarning"))}</span></p>`;
      // The server follows what is saved, not what is being edited.
      if (!state.settings.phone_page) return `<p class="phone-save">${escape(t("mobileSaveFirst"))}</p>` + settings;
      if (!view.data) {
        if (!indexing) load();
        return `<div class="tasks-empty"><span class="spinner"></span></div>` + settings;
      }
      const data = view.data;
      if (!data.running) return `<p class="check-off">${escape(data.error || t("mobileSaveFirst"))}</p>` + settings;
      const code = data.code ? `${data.code.slice(0, 3)} ${data.code.slice(3)}` : "";
      const devices = data.devices.length ? data.devices.map((row) =>
        `<div class="phone-device"><span>${icon("phone")}</span><div><strong>${escape(row.name || "")}</strong>` +
        `<small>${escape(t("mobileAdded").replace("{time}", when(row.added)))}${row.seen ? " · " + escape(t("mobileSeen").replace("{time}", when(row.seen))) : ""}</small></div>` +
        `<button class="btn small danger" data-action="phone-revoke" data-id="${escape(row.id)}">${escape(t("mobileRevoke"))}</button></div>`).join("")
        : `<div class="tasks-empty">${escape(t("mobileNoDevices"))}</div>`;
      setTimeout(tick, 0);
      return `<div class="phone-pair">${data.qr.length ? qr(data.qr, escape(data.url)) : ""}<div class="phone-info">` +
        `<small>${escape(t("mobileAddress"))}</small><code class="phone-url" data-phone-url>${escape(data.url || t("mobileNoNetwork"))}</code>` +
        (data.addresses.length > 1 ? `<small class="phone-others">${escape(data.addresses.slice(1).join("  ·  "))}</small>` : "") +
        `<small>${escape(t("mobileCode"))}</small>` +
        (code
          ? `<div class="phone-code"><strong data-phone-code>${escape(code)}</strong><small data-phone-left>${escape(t("mobileCodeLeft").replace("{time}", left(data.code_until)))}</small></div>`
          : `<small class="phone-nocode">${escape(t("mobileCodeHelp"))}</small>`) +
        `<span class="inline-actions"><button class="btn" data-action="phone-code">${icon("key")}${escape(t(code ? "mobileNewCode" : "mobileShowCode"))}</button>` +
        `<button class="icon-button small" data-action="phone-refresh" title="${escape(t("refresh"))}" aria-label="${escape(t("refresh"))}">${icon("refresh")}</button></span></div></div>` +
        `<h5 class="phone-heading">${escape(t("mobileDevices"))}</h5><div class="phone-devices" data-phone-devices>${devices}</div>` + settings;
    }

    async function handle(action, data) {
      if (!action.startsWith("phone-")) return false;
      try {
        if (action === "phone-code") view.data = await rpc("phone", { action: "code" });
        else if (action === "phone-revoke") view.data = await rpc("phone", { action: "revoke", id: data.id });
        else if (action === "phone-refresh") view.data = await rpc("phone", { action: "state" });
        else return false;
      } catch (error) {
        toast(error.message, true);
      }
      if (shown()) renderSettings();
      return true;
    }

    /* A phone was just let in, or the settings were saved: what the section shows is asked anew. */
    function update(payload) {
      view.data = payload || null;
      if (shown()) renderSettings();
    }

    return { body, handle, update, reset: () => { view.data = null; clearInterval(view.timer); } };
  } };
})();
