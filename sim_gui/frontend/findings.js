/* The findings of a security program, in the side panel of a chat of its folder: what was found, where, how
   to see it, its score and its evidence. The agent writes them down (finding_save); the user reads, scores,
   confirms, changes and takes them out as a report. The app keeps and counts (sim_gui/finding_page.py). */
window.FindingsPanel = (function findingsPanel() {
  "use strict";
  const FIELDS = ["title", "target", "place", "kind", "steps", "impact", "fix"];
  const METHOD = /^(GET|HEAD|POST|PUT|PATCH|DELETE|OPTIONS|TRACE|CONNECT)\s+/i;
  // The metrics everybody asks about stand first; the rest is folded.
  const FIRST = { "4.0": ["AV", "PR", "UI", "VC", "VI", "VA"], "3.1": ["AV", "PR", "UI", "C", "I", "A"] };
  // What a metric is called, and its values: those of the vulnerable system and of version 3.1 are the same question.
  const NAMES = { VC: "C", VI: "I", VA: "A" }, MUCH = new Set(["VC", "VI", "VA", "C", "I", "A", "SC", "SI", "SA"]);
  const MILDEST = { "4.0": { AV: "N", AC: "L", AT: "N", PR: "N", UI: "N", VC: "N", VI: "N", VA: "N", SC: "N", SI: "N", SA: "N" }, "3.1": { AV: "N", AC: "L", PR: "N", UI: "N", S: "U", C: "N", I: "N", A: "N" } };

  return { create(host) {
    const { state, rpc, t, escape, icon, plural, listed, dotted, filled: words, toast, ask, markup, markdown, popover, closePopover, clock, who, platform, project } = host;
    const view = { data: null, choices: null, asked: "", open: "", edit: null, version: "", evidence: "", shown: null, adding: null, more: false, target: null, turn: 0 };
    const finding = (id) => (view.data?.rows || []).find((row) => row.id === id);
    const cap = (text) => text.charAt(0).toLocaleUpperCase(document.documentElement.lang || "en") + text.slice(1);

    /* The panel -------------------------------------------------------------------------------------------- */
    // Called with every drawing of the page: there is work to do only for another chat, another place, or `again`.
    async function mount(target, again = false) {
      const whose = state.current ? "chat|" + state.current.id : "folder|" + project(), other = view.asked !== whose;
      if (!other && !again && view.target === target && target.querySelector(":scope > .findings")) return;
      if (other) Object.assign(view, { asked: whose, data: null, open: "", edit: null, evidence: "", shown: null, adding: null });
      view.target = target;
      draw();
      if (!view.data || again) await load();
    }
    // The program of the chat switched on, off, or changed for another: what stands here is not its any more.
    function follow(id) {
      if (view.data && view.target?.isConnected && (view.data.program?.id || "") !== id) {
        Object.assign(view, { edit: null, adding: null, open: "" });
        load();
      }
    }
    async function load() {
      const turn = ++view.turn, id = state.current?.id;
      const [data, choices] = await Promise.all([rpc("findings", id ? { id } : { project: project() }).catch(() => null), view.choices || rpc("finding_choices", {}).catch(() => null)]);
      if (turn !== view.turn) return;
      Object.assign(view, { data: data || { program: null, rows: [], problem: "" }, choices });
      // A form being written stays as it is: nothing in it comes from what was read.
      if (!view.edit || !view.target?.querySelector(".fd-form")) draw();
    }
    // A finding saved or changed somewhere: read again.
    function update(payload) {
      if (view.data?.program && payload?.program === view.data.program.id && view.target?.isConnected) load();
    }
    function draw(focus = "") {
      const target = view.target;
      if (!target?.isConnected) return;
      const held = document.activeElement, inside = target.contains(held) && held !== target;
      const caret = inside && !focus && typeof held.selectionStart === "number" ? [held.selectionStart, held.selectionEnd, held.scrollTop] : null;
      const place = focus || !inside ? focus : held.id ? "#" + CSS.escape(held.id) : held.dataset.action ? `[data-action="${held.dataset.action}"]${held.dataset.id ? `[data-id="${CSS.escape(held.dataset.id)}"]` : ""}${held.dataset.print ? `[data-print="${held.dataset.print}"]` : ""}` : "";
      // Typed and not kept: the fields hold it, whatever is drawn round them.
      if (view.edit) keepForm();
      const top = target.scrollTop;
      target._markup = null;
      markup(target, `<div class="findings">${body()}</div>`);
      wire(target.firstElementChild);
      target.scrollTop = top;
      const next = place && target.querySelector(place);
      if (!next) return;
      next.focus({ preventScroll: true });
      if (caret) {
        next.setSelectionRange(caret[0], caret[1]);
        next.scrollTop = caret[2];
      }
    }
    function body() {
      if (!view.data) return `<div class="sidebar-empty">${escape(t("loading"))}</div>`;
      if (!view.data.program) return `<p class="notice-block">${escape(t("findingsNoProgram"))}</p>`;
      if (view.data.problem) return `<p class="notice-block" role="alert">${escape(t("findingError_" + view.data.problem))}</p>`;
      if (view.edit) return form();
      const rows = view.data.rows, confirmed = rows.filter((row) => ["confirmed", "sent"].includes(row.state)).length;
      const count = rows.length ? listed([plural("findingsCount", rows.length), confirmed && plural("findingsConfirmed", confirmed)]) : "";
      // The gravest first, a closed one after all that are still open.
      const place = (row) => (row.state === "closed" ? -100 : 0) + (row.score?.score ?? -1);
      return `<div class="fd-tools"><span>${escape(count)}</span><button class="btn" data-action="finding-new">${icon("plus")}${escape(t("findingOwn"))}</button>` +
        (rows.length ? `<button class="btn" data-action="finding-export" aria-haspopup="menu">${icon("export")}${escape(t("findingExport"))}</button>` : "") + `</div>` +
        (rows.length ? [...rows].sort((one, other) => place(other) - place(one)).map(item).join("")
          : `<div class="panel-empty"><span>${icon("target")}</span><strong>${escape(t("findingsNone"))}</strong><p>${escape(t("findingsNoneHelp"))}</p></div>`);
    }
    function item(row) {
      const open = view.open === row.id, score = row.score;
      const done = row.repeated === true ? t("findingRepeated") : row.repeated === false ? t("findingNotRepeated") : "";
      // By its number the agent speaks of it.
      const facts = [score ? t("findingLevel_" + score.level) : t("findingNoScore"), row.evidence.length && plural("findingEvidenceCount", row.evidence.length), row.id];
      return `<button class="fd-item${open ? " open" : ""}" id="finding-${escape(row.id)}" data-action="finding-open" data-id="${escape(row.id)}" aria-expanded="${open}">` +
        `<span class="fd-score ${score ? score.level : "none"}">${score ? score.score.toFixed(1) : "—"}</span><strong dir="auto">${escape(row.title)}</strong>` +
        `<small><span class="fd-state">${icon({ draft: "edit", confirmed: "check", sent: "arrow-up-right", closed: "lock" }[row.state])}${escape(listed([t("findingState_" + row.state), done]))}</span> · ${escape(dotted(facts))}</small></button>` +
        (open ? `<div class="fd-body" role="region" aria-labelledby="finding-${escape(row.id)}">${details(row)}</div>` : "");
    }

    /* One finding whole -------------------------------------------------------------------------------------- */
    function details(row) {
      const part = (label, html) => html ? `<h5>${escape(t(label))}</h5>${html}` : "";
      const text = (value) => value ? `<div class="markdown">${markdown(value)}</div>` : "";
      return part("findingWhere", `<p><code>${escape(where(row))}</code></p>`) + part("findingSteps", text(row.steps)) + part("findingImpact", text(row.impact)) + part("findingFix", text(row.fix)) +
        part("findingWay", way(row)) + part("findingScore", calculator(row)) + part("findingClasses", tags(row)) + part("findingEvidence", evidence(row)) + actions(row);
    }
    // The method and the whole address, as they would stand in a request.
    function where(row) {
      const method = row.place.match(METHOD)?.[1] || "", path = row.place.replace(METHOD, "").trim();
      const address = /^https?:\/\//i.test(path) ? path : row.target.replace(/\/+$/, "") + (path ? (/^[/?#]/.test(path) ? "" : " ") + path : "");
      return (method ? method.toUpperCase() + " " : "") + address;
    }
    function way(row) {
      return `<ul class="fd-way">${row.way.slice(-12).map((line) => {
        const whose = line.who === "user" ? t("findingYou") : listed([line.scheme && cap(words("schemeLoopRound", { number: line.round })), who(line.who)]);
        const said = t("findingWay_" + line.what.replace(" r", "R")), from = line.machine || (line.who === "user" ? "" : t("bountyHereShort"));
        return `<li class="${["repeated", "confirmed", "sent"].includes(line.what) ? "on" : ""}"><b title="${escape(line.title || "")}">${escape(whose)}</b>` +
          `<small><bdi><time datetime="${escape(line.at)}">${escape(clock(line.at))}</time></bdi> · ${escape(dotted([said, from, line.note]))}</small></li>`;
      }).join("")}</ul>`;
    }
    function tags(row) {
      const known = row.class;
      if (!known) return `<p>${escape(row.kind)}</p>`;
      const tag = (text, title) => text ? `<span class="channel-badge" title="${escape(title)}">${escape(text)}</span>` : "";
      return `<div class="fd-tags">${tag(known.cwe, known.name)}${tag(known.vrt_name ? "VRT: " + known.vrt_name.split(" > ").pop() : "", known.vrt_name)}${tag(known.wstg, "OWASP Web Security Testing Guide 4.2")}</div>` +
        (known.name ? `<p class="fd-name">${escape(known.name)}</p>` : "");
    }

    /* The calculator: a vector put together by its questions, kept as it is changed */
    function calculator(row) {
      const score = row.score, version = view.version || (score ? (score.version === "3.0" ? "3.1" : score.version) : "4.0");
      if (!view.choices) return "";
      const tab = (name) => `<label><input type="radio" name="finding-version" value="${name}" data-version${name === version ? " checked" : ""}><span>CVSS ${name}</span></label>`;
      const versions = `<div class="scheme-segments small" role="radiogroup" aria-label="CVSS">${tab("4.0")}${tab("3.1")}</div>`;
      const mine = score && (score.version === "3.0" ? "3.1" : score.version) === version ? score.metrics : null;
      const metric = ([key, values]) => {
        const name = t("cvss_" + (NAMES[key] || key));
        return `<div class="fd-metric" title="${key}"><span>${escape(name)}</span><div class="scheme-segments small" role="radiogroup" aria-label="${escape(name)}">${values.map((value) =>
          `<label><input type="radio" name="finding-${key}" value="${value}" data-metric="${key}"${mine?.[key] === value ? " checked" : ""}><span>${escape(t(MUCH.has(key) ? "cvssMuch_" + value : `cvss_${key}_${value}`))}</span></label>`).join("")}</div></div>`;
      };
      const all = view.choices.cvss[version], first = FIRST[version].map((key) => all.find(([name]) => name === key)), rest = all.filter(([key]) => !FIRST[version].includes(key));
      return `<div class="fd-cvss" data-cvss-of="${escape(row.id)}" data-cvss-version="${version}"><div class="top">` +
        (mine ? `<b>${score.score.toFixed(1)}</b><em class="${score.level}">${escape(t("findingLevel_" + score.level))}</em>` : `<span>${escape(t("findingNoScore"))}</span>`) + versions + `</div>` +
        first.map(metric).join("") + `<details class="fd-more"${view.more ? " open" : ""}><summary>${escape(t("findingMoreMetrics"))}</summary>${rest.map(metric).join("")}</details>` +
        (mine ? `<div class="fd-vector"><code>${escape(score.vector)}</code><button class="icon-button small" data-action="finding-copy-vector" data-id="${escape(row.id)}" title="${escape(t("findingCopyVector"))}" aria-label="${escape(t("findingCopyVector"))}">${icon("copy")}</button></div>` : "") + `</div>`;
    }
    /* The same words in the other version: what both ask is carried over. */
    function carried(metrics, version) {
      if (version === "3.1") return { AV: metrics.AV, AC: metrics.AC, PR: metrics.PR, UI: metrics.UI === "N" ? "N" : "R", S: ["SC", "SI", "SA"].some((key) => metrics[key] !== "N") ? "C" : "U", C: metrics.VC, I: metrics.VI, A: metrics.VA };
      const beyond = metrics.S === "C";
      return { AV: metrics.AV, AC: metrics.AC, AT: "N", PR: metrics.PR, UI: metrics.UI === "N" ? "N" : "A", VC: metrics.C, VI: metrics.I, VA: metrics.A, SC: beyond ? metrics.C : "N", SI: beyond ? metrics.I : "N", SA: beyond ? metrics.A : "N" };
    }
    const vectorOf = (version, metrics) => `CVSS:${version}/` + Object.entries(metrics).map(([key, value]) => `${key}:${value}`).join("/");
    async function scored(row, version, change = {}) {
      const score = row.score, own = score && (score.version === "3.0" ? "3.1" : score.version);
      const now = !score ? MILDEST[version] : own === version ? score.metrics : carried(score.metrics, version);
      view.version = version;
      await done("finding_edit", { id: row.id, fields: { cvss: vectorOf(version, { ...now, ...change }) } });
    }

    /* Evidence */
    function evidence(row) {
      const rows = row.evidence.map((entry) => {
        const open = view.evidence === entry.print, name = entry.title || t("findingEvidenceKind_" + (entry.kind || "text"));
        const about = dotted([clock(entry.at), entry.machine || (entry.who === "user" ? t("findingYou") : t("bountyHereShort"))]);
        return `<div class="fd-proof"><button class="open" data-action="finding-evidence" data-id="${escape(row.id)}" data-print="${entry.print}" aria-expanded="${open}">${icon({ image: "image", har: "globe" }[entry.kind] || "code")}` +
          `<span>${escape(name)}<small>${escape(about)} · <code title="${entry.print}">sha256 ${entry.print.slice(0, 4)}…${entry.print.slice(-4)}</code></small></span></button>` +
          `<button class="icon-button small" data-action="finding-evidence-drop" data-id="${escape(row.id)}" data-print="${entry.print}" title="${escape(t("findingEvidenceDrop"))}" aria-label="${escape(t("findingEvidenceDrop") + ": " + name)}">${icon("trash")}</button></div>` +
          (open ? `<div class="fd-shown">${view.shown ? content(view.shown) : escape(t("loading"))}</div>` : "");
      }).join("");
      const add = view.adding?.id === row.id
        ? `<div class="fd-add"><input id="finding-evidence-title" dir="auto" data-adding="title" value="${escape(view.adding.title)}" placeholder="${escape(t("findingEvidenceTitle"))}" aria-label="${escape(t("findingEvidenceTitle"))}">` +
          `<textarea id="finding-evidence-text" dir="auto" data-adding="text" rows="4" spellcheck="false" placeholder="${escape(t("findingEvidenceText"))}" aria-label="${escape(t("findingEvidenceText"))}">${escape(view.adding.text)}</textarea>` +
          `<div class="fd-acts"><button class="btn primary" data-action="finding-evidence-save" data-id="${escape(row.id)}">${escape(t("save"))}</button><button class="btn" data-action="finding-evidence-file" data-id="${escape(row.id)}">${icon("files")}${escape(t("findingEvidenceFile"))}</button>` +
          `<button class="btn" data-action="finding-evidence-cancel">${escape(t("cancel"))}</button></div></div>`
        : `<button class="btn" data-action="finding-evidence-add" data-id="${escape(row.id)}">${icon("plus")}${escape(t("findingEvidenceAdd"))}</button>`;
      return rows + add;
    }
    function content(shown) {
      if (shown.kind === "image") return `<img src="${escape(shown.image)}" alt="${escape(t("findingEvidenceKind_image"))}">`;
      if (shown.kind === "gone") return `<p class="notice-block">${escape(t("findingEvidenceGone"))}</p>`;
      return `<pre tabindex="0">${escape(shown.text)}${shown.cut ? "\n…" : ""}</pre>`;
    }

    /* What may be done with it */
    const NEXT = { draft: ["confirmed", "check", "findingConfirm"], confirmed: ["sent", "arrow-up-right", "findingMarkSent"], sent: ["closed", "lock", "findingMarkClosed"] };
    function actions(row) {
      const next = NEXT[row.state], id = `data-id="${escape(row.id)}"`;
      return `<div class="fd-acts">` + (next ? `<button class="btn primary" data-action="finding-state" ${id} data-state="${next[0]}">${icon(next[1])}${escape(t(next[2]))}</button>` : "") +
        `<button class="btn" data-action="finding-copy" ${id}>${icon("copy")}${escape(t("findingCopy"))}</button><button class="icon-button small" data-action="finding-edit" ${id} title="${escape(t("findingEdit"))}" aria-label="${escape(t("findingEdit"))}">${icon("edit")}</button>` +
        `<button class="icon-button small" data-action="finding-menu" ${id} aria-haspopup="menu" title="${escape(t("findingMore"))}" aria-label="${escape(t("findingMore"))}">${icon("more")}</button></div>`;
    }

    /* The form ------------------------------------------------------------------------------------------------- */
    function form() {
      const edit = view.edit, wrong = edit.wrong;
      const field = (key, input) => `<div class="setting-field"><label for="finding-field-${key}">${escape(t("findingField_" + key))}</label>${input}</div>`;
      const line = (key, more = "") => field(key, `<input id="finding-field-${key}" data-finding-field="${key}" value="${escape(edit[key])}" ${more}>`);
      const area = (key, rows) => field(key, `<textarea id="finding-field-${key}" data-finding-field="${key}" dir="auto" rows="${rows}">${escape(edit[key])}</textarea>`);
      return `<form class="fd-form" data-finding-form><h4>${escape(edit.id ? `${t("findingEdit")} · ${edit.id}` : t("findingNew"))}</h4>${wrong ? `<p class="notice-block" role="alert">${escape(t("findingError_" + wrong))}</p>` : ""}` +
        line("title", 'dir="auto" maxlength="200"') + line("target", 'dir="ltr" placeholder="https://shop.example" spellcheck="false"') + line("place", 'dir="ltr" placeholder="GET /orders/{id}" spellcheck="false"') +
        line("kind", 'dir="auto" list="finding-classes" placeholder="CWE-639" autocomplete="off"') + `<datalist id="finding-classes">${(view.choices?.classes || []).map((row) => `<option value="${escape(row.cwe)}">${escape(row.name)}</option>`).join("")}</datalist>` +
        area("steps", 6) + area("impact", 4) + area("fix", 3) +
        `<div class="fd-acts"><button class="btn primary" type="submit" id="finding-save">${escape(t("save"))}</button><button class="btn" type="button" data-action="finding-cancel">${escape(t("cancel"))}</button></div></form>`;
    }
    function keepForm() {
      for (const node of view.target?.querySelectorAll("[data-finding-field]") || []) view.edit[node.dataset.findingField] = node.value;
    }

    /* Changes -------------------------------------------------------------------------------------------------- */
    async function change(method, args) {
      const answer = await rpc(method, { program: view.data.program.id, ...args });
      if (answer.problem) return answer;
      view.turn++; // an older answer on its way is out of date
      view.data = answer;
      return answer;
    }
    // The same with a mistake said at once; the panel then shows what is there now.
    async function done(method, args, focus = "") {
      const answer = await change(method, args);
      if (answer.problem) {
        toast(t("findingError_" + answer.problem), true);
        await load();
      } else draw(focus);
      return !answer.problem;
    }
    function wire(node) {
      node.addEventListener("input", (event) => {
        const data = event.target.dataset;
        if (data.findingField && view.edit) view.edit[data.findingField] = event.target.value;
        if (data.adding && view.adding) view.adding[data.adding] = event.target.value;
      });
      node.addEventListener("change", (event) => {
        const target = event.target, box = target.closest("[data-cvss-of]"), row = box && finding(box.dataset.cvssOf);
        if (!row) return;
        const work = target.dataset.metric ? scored(row, box.dataset.cvssVersion, { [target.dataset.metric]: target.value }) : "version" in target.dataset ? (row.score ? scored(row, target.value) : (view.version = target.value, draw())) : null;
        Promise.resolve(work).then(() => view.target.querySelector(`[name="${target.name}"]:checked`)?.focus({ preventScroll: true })).catch((error) => toast(error.message, true));
      });
      node.addEventListener("toggle", (event) => { if (event.target.matches?.(".fd-more")) view.more = event.target.open; }, true);
      node.addEventListener("submit", (event) => { event.preventDefault(); handle("finding-save", {}, null); });
    }
    // The Markdown of one finding for the platform its program is on.
    const template = () => ({ hackerone: "hackerone", bugcrowd: "bugcrowd", intigriti: "intigriti" })[view.data.program.platform] || "hackerone";
    function menu(anchor, rows) {
      popover(anchor, `<div role="menu">${rows.map(([action, glyph, label, data = "", cls = ""]) => action ? `<button class="menu-item ${cls}" role="menuitem" data-action="${action}" ${data}>${icon(glyph)}<span>${escape(label)}</span></button>` : `<div class="menu-separator"></div>`).join("")}</div>`);
    }

    async function handle(action, data, button) {
      if (!action.startsWith("finding-")) return false;
      const row = finding(data.id), id = `data-id="${escape(data.id || "")}"`;
      try {
        switch (action) {
          case "finding-open":
            Object.assign(view, { open: view.open === data.id ? "" : data.id, evidence: "", shown: null, adding: null, version: "" });
            draw(`#finding-${CSS.escape(data.id)}`);
            break;
          case "finding-new":
            view.edit = { id: "", ...Object.fromEntries(FIELDS.map((key) => [key, ""])), wrong: "" };
            draw("#finding-field-title");
            break;
          case "finding-edit":
            view.edit = { id: row.id, ...Object.fromEntries(FIELDS.map((key) => [key, row[key]])), wrong: "" };
            view.target.scrollTop = 0;
            draw("#finding-field-title");
            break;
          case "finding-cancel": {
            const back = view.edit?.id;
            view.edit = null;
            draw(back ? `#finding-${CSS.escape(back)}` : '[data-action="finding-new"]');
            break;
          }
          case "finding-save": { // by its button or by Enter: the form's own event, one for both
            if (view.saving) break;
            keepForm();
            view.saving = true;
            const { id: which, wrong: _wrong, ...fields } = view.edit, answer = await change("finding_edit", { id: which, fields }).finally(() => { view.saving = false; });
            if (answer.problem) {
              view.edit.wrong = answer.problem;
              draw(`#finding-field-${["title", "target", "kind"].find((key) => !fields[key].trim()) || "title"}`);
              break;
            }
            Object.assign(view, { edit: null, open: answer.saved });
            draw(`#finding-${CSS.escape(answer.saved)}`);
            break;
          }
          case "finding-state":
            closePopover();
            // A second click in a hurry falls on the next step's button, which stands where this one stood.
            if (performance.now() - (view.decided || -1e4) < 500) break;
            view.decided = performance.now();
            // A closed one goes to the end of the list: it stays in sight.
            if (await done("finding_state", { id: data.id, state: data.state })) view.target.querySelector(`#finding-${CSS.escape(data.id)}`)?.scrollIntoView({ block: "nearest" });
            view.decided = performance.now();
            break;
          case "finding-remove":
            closePopover();
            if (!await ask({ title: words("findingRemoveAsk", { name: row.title }), text: t("findingRemoveText"), yes: t("promptDelete") })) break;
            view.open = "";
            await done("finding_remove", { id: data.id }, '[data-action="finding-new"]');
            break;
          case "finding-menu":
            menu(button, [...["draft", "confirmed", "sent", "closed"].filter((name) => name !== row.state).map((name) => ["finding-state", { draft: "edit", confirmed: "check", sent: "arrow-up-right", closed: "lock" }[name], t("findingState_" + name), `${id} data-state="${name}"`]),
              [""], ["finding-remove", "trash", t("findingRemove"), id, "danger"]]);
            break;
          case "finding-copy-vector":
            await rpc("copy", { text: row.score.vector });
            toast(t("copied"));
            break;
          case "finding-copy": {
            const report = await rpc("finding_report", { program: view.data.program.id, ids: [data.id], kind: template() });
            await rpc("copy", { text: report.text });
            toast(words("findingCopied", { platform: platform(template()) }));
            break;
          }
          case "finding-export":
            menu(button, [["finding-export-as", "files", words("findingReportFor", { platform: "HackerOne" }), 'data-kind="hackerone"'], ["finding-export-as", "files", words("findingReportFor", { platform: "Bugcrowd" }), 'data-kind="bugcrowd"'],
              ["finding-export-as", "files", words("findingReportFor", { platform: "Intigriti" }), 'data-kind="intigriti"'], [""], ["finding-export-as", "layers", t("findingExport_archive"), 'data-kind="archive"'],
              ["finding-export-as", "code", "JSON", 'data-kind="json"'], ["finding-export-as", "code", "SARIF 2.1.0", 'data-kind="sarif"']]);
            break;
          case "finding-export-as": {
            closePopover();
            const answer = await rpc("findings_export", { program: view.data.program.id, kind: data.kind });
            if (answer.file) toast(words("bountyExported", { file: answer.file }));
            break;
          }
          case "finding-evidence": {
            const same = view.evidence === data.print;
            Object.assign(view, { evidence: same ? "" : data.print, shown: null });
            draw();
            if (same) break;
            const shown = await rpc("finding_evidence", { program: view.data.program.id, id: data.id, print: data.print });
            if (view.evidence !== data.print) break;
            view.shown = shown;
            draw();
            break;
          }
          case "finding-evidence-drop":
            if (!await ask({ title: t("findingEvidenceDropAsk"), text: t("findingEvidenceDropText"), yes: t("promptDelete") })) break;
            await done("finding_evidence_drop", { id: data.id, print: data.print }, `#finding-${CSS.escape(data.id)}`);
            break;
          case "finding-evidence-add":
            view.adding = { id: data.id, title: "", text: "" };
            draw("#finding-evidence-title");
            break;
          case "finding-evidence-cancel":
            view.adding = null;
            draw('[data-action="finding-evidence-add"]');
            break;
          case "finding-evidence-save":
          case "finding-evidence-file": {
            const file = action === "finding-evidence-file", answer = await change("finding_evidence_add", { id: data.id, title: view.adding.title, ...(file ? { choose: true } : { text: view.adding.text }) });
            if (answer.problem) {
              toast(t("findingError_" + answer.problem), true);
              await load();
              break;
            }
            const before = row.evidence.length, after = finding(data.id)?.evidence.length || 0;
            if (after > before) view.adding = null; // no file was chosen: the form stays as it is
            draw(after > before ? '[data-action="finding-evidence-add"]' : "");
            break;
          }
          default:
            return false;
        }
      } catch (error) {
        toast(error.message, true);
      }
      return true;
    }
    return { mount, update, follow, handle, load };
  } };
})();
