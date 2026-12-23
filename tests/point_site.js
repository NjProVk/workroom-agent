/* The agent's browser as far as pointing needs it (tests/point_site.py). window.pointSite.asked holds what was asked. */
window.pointSite = (() => {
  let site, view, url, probe, scrolled = 0;
  const pictures = new Map(), asked = [];
  const load = (address) => {
    url = address;
    const text = site.html[address.replace(/#.*/, "")] || "<title>?</title>";
    view.contentDocument.open();
    view.contentDocument.write(text);
    view.contentDocument.close();
    probe = view.contentWindow.eval(site.probe);
  };
  const told = (found) => found && { ...found, url };
  /* A piece of the picture taken beforehand. */
  const crop = ({ x, y, width, height }) => {
    const canvas = document.createElement("canvas"), picture = pictures.get(url), scale = picture.naturalWidth / site.size.width;
    Object.assign(canvas, { width: width * scale, height: height * scale });
    canvas.getContext("2d").drawImage(picture, x * scale, y * scale, width * scale, height * scale, 0, 0, width * scale, height * scale);
    return canvas.toDataURL("image/jpeg", 0.9);
  };
  function answer(action, args) {
    switch (action) {
      case "frame": return { available: true, connected: true, ...site.size, url, active: "tab", image: site.shots[url] || pictures.values().next().value.src,
        tabs: [{ id: "tab", title: view.contentDocument.title, url }], ...(args.places ? { places: probe.where(args.places) } : {}) };
      case "navigate": load(args.url); return {};
      case "click": {
        const link = view.contentDocument.elementFromPoint(args.x, args.y)?.closest("a[href]");
        if (link) load(new URL(link.getAttribute("href"), url).href);
        return {};
      }
      case "scroll": scrolled += args.dy; return {};
      case "point_look": return told(probe.look(args.x, args.y));
      case "point_step": return told(probe.step(args.place, args.way, args.still));
      case "point_pick": {
        const { clip, ...found } = probe.describe(args.place) || {};
        const image = clip && crop(clip);
        return clip ? told({ ...found, rules: [], source: null, image, thumb: image }) : null;
      }
      default: return { available: true, connected: true };
    }
  }
  return {
    asked,
    scrolled: () => scrolled,
    url: () => url,
    async open(given) {
      site = given;
      view = document.createElement("iframe");
      Object.assign(view.style, { position: "fixed", left: "-9000px", top: "0", width: site.size.width + "px", height: site.size.height + "px", border: "0" });
      view.setAttribute("aria-hidden", "true");
      document.body.append(view);
      for (const [address, source] of Object.entries(site.shots)) {
        const picture = new Image();
        picture.src = source;
        await picture.decode();
        pictures.set(address, picture);
      }
      load(site.home);
      const before = window.__fixtureReply;
      window.__fixtureReply = (method, args) => {
        if (method !== "browser") return before?.(method, args);
        if (args.action !== "frame") asked.push([args.action, args.args]);
        return { result: answer(args.action, args.args || {}) };
      };
      window.__fixture.browserStarted = true;
    },
  };
})();
