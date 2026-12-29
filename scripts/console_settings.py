"""The settings as the console lists them, read off the window's own pages: Settings is opened in a browser with the names of its words in place
of the words, and what stands there is written down in sim_gui/console/settings_table.py. So a setting that is added to a page, or gets
another name or another choice there, needs nothing else than this to be run.

    python scripts/console_settings.py          writes the table anew
    python scripts/console_settings.py check    says what differs from it (tests/test_console_settings_page.py does the same)
"""
from __future__ import annotations

import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
TABLE = ROOT / "sim_gui" / "console" / "settings_table.py"
# Whose choices are not the same everywhere (the voices of a system, the themes and the prompts of a user): these are chosen in the window.
OF_THE_WINDOW = {"theme", "speech_voice", "voice_language", "screen_model", "fallback_model", "goal_judge", "active_system_prompt", "screen_key", "answer_checks", "strong_help"}
# A switch there, with a choice of its own that only stands on the page while it is on.
CHOICES = {"script_guard": (("off", "@scriptGuard_off"), ("mark", "@scriptGuard_mark"), ("fix", "@scriptGuard_fix"))}
# What a page shows only while something else is on, and what that is.
NEEDS = {"locks_strict": "locks_enabled", "phone_port": "phone_page", "phone_view_only": "phone_page", "script_guard_way": "script_guard", "script_guard_words": "script_guard",
         "web_render_key": "web_render", "web_render_url": "web_render"}
SECRETS = {"api_key": "@apiKey", "telegram_token": "", "web_render_key": ""}
SCAN = """async (tab) => {
  document.querySelector(`#settings-nav-tabs [data-tab="${tab}"]`).click();
  await new Promise((done) => requestAnimationFrame(() => setTimeout(done, 30)));
  const main = document.querySelector("#settings-main"), rows = [], text = (node) => (node?.textContent || "").trim();
  let section = "";
  for (const node of main.querySelectorAll(".settings-subheading, .settings-fold > summary, .setting-field, .setting-toggle, .param-row, [data-switch]")) {
    if (node.matches(".settings-subheading, summary")) { section = text(node); continue; }
    if (node.dataset.switch) { // one of two ways that is a switch where there is no room for both
      rows.push({ key: node.dataset.switch, section, param: false, label: text(node.querySelector("[data-label]")), help: text(node.parentElement.querySelector("[data-help]")),
        tag: "INPUT", type: "checkbox", min: "", max: "", step: "", options: [], needs: "" });
      continue;
    }
    const input = node.querySelector("[data-setting], [data-setting-now], [data-feature-switch]") || node;
    rows.push({ key: input.dataset.setting || input.dataset.settingNow || input.dataset.featureSwitch || node.dataset.param || "", section, param: !!node.dataset.param,
      label: text(node.querySelector("[data-label], .param-info strong")), help: text(node.querySelector("[data-help], .param-info small")), tag: input.tagName, type: input.type || "",
      min: input.min || "", max: input.max || "", step: input.step || "", options: input.tagName === "SELECT" ? [...input.options].map((one) => [one.value, text(one)]) : [],
      needs: node.closest("[data-needs]")?.dataset.needs || "" });
  }
  return { title: text(main.querySelector("h3")), help: text(main.querySelector(".settings-description")), rows };
}"""


def marked(key: str, value):
    """In place of the words their name, with room for what is put into them."""
    return "@" + key + "".join("|{%s}" % name for name in dict.fromkeys(re.findall(r"{(\w+)}", value))) + "@" if isinstance(value, str) else value


def scan(**changed) -> dict:
    """What each page of Settings shows, with these settings changed."""
    sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
    from sim_gui.services.research import catalog
    from sim_gui.services.settings import DEFAULTS
    from test_frontend import launch, playwright
    words = json.loads((ROOT / "sim_gui/frontend/locales/en.json").read_text(encoding="utf-8"))
    words = {key: marked(key, value) for key, value in words.items()}
    values = {key: value for key, value in {**DEFAULTS, **changed}.items() if key != "language"}
    with playwright.sync_playwright() as pw:
        browser = launch(pw, args=["--allow-file-access-from-files"])
        context = browser.new_context(viewport={"width": 1440, "height": 940}, bypass_csp=True)
        for script in (f"window.__fixtureTranslations = {json.dumps({'en': words, 'ru': words})}", f"window.__fixtureResearch = {json.dumps(catalog())}"):
            context.add_init_script(script)
        context.add_init_script(path=ROOT / "tests/ui_fixture.js")
        context.add_init_script(f"Object.assign(window.__fixture.settings, {json.dumps(values)});")
        page = context.new_page()
        page.goto((ROOT / "sim_gui/frontend/index.html").as_uri())
        page.wait_for_function("window.agentSimReady === true")
        page.locator('[data-action="settings"]').first.click()
        page.wait_for_selector("#settings-nav-tabs button")
        tabs = page.evaluate("[...document.querySelectorAll('#settings-nav-tabs [data-tab]')].map((one) => one.dataset.tab)")
        out = {tab: page.evaluate(SCAN, tab) for tab in tabs}
        browser.close()
    return out


def told(text: str) -> str:
    """"@key@" as the table has it: "@key", and a number as every language writes it from."""
    text = re.sub(r"@([^@]+)@", lambda found: "@" + found[1], " ".join(text.split()))
    return re.sub(r"^(\d+),(\d+)", r"\1.\2", text)


def row_of(tab: str, one: dict) -> tuple | None:
    key = one["key"]
    if not key or key.startswith("clear_") or one["tag"] in {"DIV", "SECTION"} and not one["param"]:
        return None
    kind = "number" if one["param"] or one["type"] in {"number", "range"} else "switch" if one["type"] == "checkbox" else "secret" if one["type"] == "password" else \
        "choice" if one["tag"] == "SELECT" else "long" if one["tag"] == "TEXTAREA" else "text"
    kind = "window" if key in OF_THE_WINDOW else "language" if key == "language" else "sampling" if one["param"] else "rights" if key == "permission_mode" else kind
    kind = "choice" if key in CHOICES else kind
    options = CHOICES.get(key) or (tuple((value, told(text)) for value, text in one["options"]) if kind == "choice" else ())
    limits = tuple(int(one[name]) for name in ("min", "max", "step")) if one["type"] == "range" else ()
    return key, tab, told(one["section"]), told(one["label"]) or SECRETS.get(key, ""), told(one["help"]), kind, options, one["needs"] or NEEDS.get(key, ""), limits


def table() -> tuple[tuple, tuple]:
    """(the pages: (name, its help), the settings), in the order of the window."""
    from sim_gui.services.settings import DEFAULTS
    usual = scan()
    on = {key: True for key, value in DEFAULTS.items() if value is False}
    others = [scan(**on, script_guard="fix", secret_mask="cloud"), scan(ollama_host="https://openrouter.ai/api/v1"), scan(ollama_host="https://api.anthropic.com/v1")]
    rows, always = [], {one["key"] for page in usual.values() for one in page["rows"]}
    for tab in usual:
        mine = []
        for look in (usual, *others):
            last = -1
            for one in look[tab]["rows"]:
                row = row_of(tab, one)
                if row is None:
                    continue
                at = next((number for number, had in enumerate(mine) if had[0] == row[0]), None)
                if at is None:
                    if row[0] not in always and look is others[0] and not row[7]:
                        raise SystemExit(f"{row[0]} is shown only while something is on: say what in NEEDS")
                    mine.insert(last + 1, row)
                    at = last + 1
                last = at
        rows += mine
    seen, once = set(), []
    for row in rows:  # one that stands on two pages is listed at the first
        if row[0] not in seen:
            seen.add(row[0])
            once.append(row)
    return tuple((tab, told(page["help"])) for tab, page in usual.items()), tuple(once)


def written(pages: tuple, rows: tuple) -> str:
    return '\n'.join(['"""The pages of Settings and what stands on them, as the window has them. Written by scripts/console_settings.py: a change is made in the window."""',
                      "# (page, what it is about). @word: a string of the locales, with what is put into it after |", "PAGES = (", *(f"    {page!r}," for page in pages), ")",
                      "# (setting, page, heading, name, help, kind, ((value, its words), ...), the switch it works with, (lowest, highest, step))", "ROWS = (",
                      *(f"    {row!r}," for row in rows), ")", ""])


def main() -> int:
    text = written(*table())
    if sys.argv[1:] == ["check"]:
        had, new = TABLE.read_text(encoding="utf-8").splitlines(), text.splitlines()
        for line in [*("- " + one for one in had if one not in new), *("+ " + one for one in new if one not in had)]:
            print(line[:300])
        return int(had != new)
    TABLE.write_text(text, encoding="utf-8", newline="\n")
    print(f"{TABLE.name}: {text.count(chr(10))} lines")
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    raise SystemExit(main())
