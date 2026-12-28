"""The demo's scenes: the project each one works on, what the scripted model answers at each step,
and what the "user" does on the page. record.py runs them."""
from __future__ import annotations

import json
from pathlib import Path

# ---------------------------------------------------------------- the demo project: csv2md

TABLE = '''"""Render the rows of a CSV file as a Markdown table."""
import csv


def read_rows(path):
    with open(path, newline="", encoding="utf-8") as handle:
        return [row for row in csv.reader(handle) if row]


def render(rows):
    header, *body = rows
    widths = [max(len(row[i]) for row in rows) for i in range(len(header))]

    def line(cells):
        return "| " + " | ".join(cell.ljust(widths[i]) for i, cell in enumerate(cells)) + " |"

    rule = "|" + "|".join("-" * (width + 2) for width in widths) + "|"
    return "\\n".join([line(header), rule, *map(line, body)])
'''

TABLE_OLD = '''def render(rows):
    header, *body = rows
    widths = [max(len(row[i]) for row in rows) for i in range(len(header))]

    def line(cells):
        return "| " + " | ".join(cell.ljust(widths[i]) for i, cell in enumerate(cells)) + " |"

    rule = "|" + "|".join("-" * (width + 2) for width in widths) + "|"
'''

TABLE_NEW = '''def render(rows, align=""):
    """align: one letter per column, l or r ("lr" right-aligns the second column)."""
    header, *body = rows
    widths = [max(len(row[i]) for row in rows) for i in range(len(header))]
    right = [i < len(align) and align[i] == "r" for i in range(len(header))]

    def line(cells):
        padded = (cell.rjust(widths[i]) if right[i] else cell.ljust(widths[i]) for i, cell in enumerate(cells))
        return "| " + " | ".join(padded) + " |"

    rule = "|" + "|".join("-" * (width + 1) + (":" if right[i] else "-") for i, width in enumerate(widths)) + "|"
'''

CLI = '''"""csv2md: print a CSV file as a Markdown table."""
import argparse

from .table import read_rows, render


def main(argv=None):
    parser = argparse.ArgumentParser(prog="csv2md", description="Print a CSV file as a Markdown table.")
    parser.add_argument("file", help="the CSV file")
    args = parser.parse_args(argv)
    print(render(read_rows(args.file)))


if __name__ == "__main__":
    main()
'''

CLI_OLD = '''    args = parser.parse_args(argv)
    print(render(read_rows(args.file)))
'''

CLI_NEW = '''    parser.add_argument("--align", default="", help='one letter per column, l or r: "lr"')
    args = parser.parse_args(argv)
    print(render(read_rows(args.file), args.align))
'''

TESTS = '''import unittest

from csv2md.table import render

ROWS = [["fruit", "qty"], ["apple", "3"], ["kiwi", "12"]]


class RenderTest(unittest.TestCase):
    def test_columns_are_padded_to_the_widest_cell(self):
        self.assertEqual(render(ROWS).splitlines()[0], "| fruit | qty |")

    def test_the_rule_spans_each_column(self):
        self.assertEqual(render(ROWS).splitlines()[1], "|-------|-----|")

    def test_every_row_is_kept(self):
        self.assertEqual(len(render(ROWS).splitlines()), 4)


if __name__ == "__main__":
    unittest.main()
'''

TESTS_OLD = '''        self.assertEqual(len(render(ROWS).splitlines()), 4)
'''

TESTS_NEW = '''        self.assertEqual(len(render(ROWS).splitlines()), 4)

    def test_right_aligned_columns(self):
        lines = render(ROWS, align="lr").splitlines()
        self.assertEqual(lines[1], "|-------|----:|")
        self.assertEqual(lines[3], "| kiwi  |  12 |")
'''

PRICES = "item,price\nespresso,2.80\nflat white,3.60\ncroissant,2.10\n"

README = "# csv2md\n\nPrint a CSV file as a Markdown table.\n\n```\npython -m csv2md.cli examples/prices.csv\n```\n"


def csv2md(folder: Path, done=False):
    files = {
        "README.md": README,
        "csv2md/__init__.py": "",
        "csv2md/table.py": TABLE.replace(TABLE_OLD, TABLE_NEW) if done else TABLE,
        "csv2md/cli.py": CLI.replace(CLI_OLD, CLI_NEW) if done else CLI,
        "tests/__init__.py": "",
        "tests/test_table.py": TESTS.replace(TESTS_OLD, TESTS_NEW) if done else TESTS,
        "examples/prices.csv": PRICES,
    }
    for name, text in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    assert TABLE_OLD in TABLE and CLI_OLD in CLI and TESTS_OLD in TESTS
    return folder


def other_projects(base: Path):
    site = base / "landing-page"
    (site / "src").mkdir(parents=True, exist_ok=True)
    (site / "index.html").write_text("<!doctype html>\n<title>Landing</title>\n", encoding="utf-8")
    notes = base / "home-lab"
    notes.mkdir(parents=True, exist_ok=True)
    (notes / "docker-compose.yml").write_text("services: {}\n", encoding="utf-8")
    return [("landing-page", site), ("home-lab", notes)]


# ---------------------------------------------------------------- the model's side

def last_user(messages):
    for row in reversed(messages):
        if row.get("role") == "user":
            content = row.get("content")
            return content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)
    return ""


def calls_made(messages):
    """The ids of the tool calls the conversation already has after the scene's own prompt."""
    seen = set()
    for row in messages:
        for call in row.get("tool_calls") or []:
            seen.add(call.get("id"))
    return seen


def step(identifier, name, arguments, thinking="", text=""):
    return {"tool": {"id": identifier, "name": name, "arguments": arguments}, "thinking": thinking, "text": text}


def todos(*states):
    names = [("Read how render() pads columns", "Reading render()"),
             ("Add align to render() and --align to the CLI", "Adding --align"),
             ("Cover it with a test and run the tests", "Running the tests")]
    return {"todos": [{"content": content, "activeForm": active, "status": status}
                      for (content, active), status in zip(names, states)]}


class Scene:
    theme = "dark"
    settings: dict = {}
    clip = {"width": 1200, "fps": 10}  # styled clips: a 1600x900 canvas, scaled
    plan: list = []
    steps: list = []
    final = {"text": "Done."}
    plan_text = {"text": "<plan>\n1. Do what the message asks.\n</plan>"}
    side = "csv2md: right-aligned columns"
    title = "Right-aligned columns"  # what the model calls the chat ("": it leaves the title out)
    paced = False

    def make_projects(self, base: Path):
        return [("csv2md", csv2md(base / "csv2md"))] + other_projects(base)

    def extra_settings(self):
        return dict(self.settings)

    def answer(self, messages, request):
        if not request.get("tools"):
            # A request of the app's own beside the chat (a title, a summary): a short answer.
            return {"text": self.side, "wait": 0.05}
        seen = calls_made(messages)
        if "PLANNING PHASE" in last_user(messages):
            for move in self.plan:
                if move["tool"]["id"] not in seen:
                    return move
            return self.plan_text
        for move in self.steps:
            if move["tool"]["id"] not in seen:
                return move
        return self.final


class Hero(Scene):
    """A feature from one message: planning that reads the code, a task list, an edit approved for
    the session, a test run approved once, and the answer with how much came from the cache."""
    prompt = "Add an --align option to csv2md so number columns can be right-aligned (like --align lr), and cover it with a test."
    plan = [step("plan-read", "read_file", {"path": "csv2md/table.py"},
                 thinking="The user wants right-aligned columns. render() pads every cell with ljust; "
                          "let me read it first.")]
    plan_text = {"thinking": "render() takes rows only; the rule is plain dashes. I need an align string, "
                             "rjust for right columns and a colon in the rule.",
                 "text": "<plan>\n1. render(rows, align=\"\") in csv2md/table.py: rjust where align has \"r\", "
                         "a colon at the end of that column's rule.\n2. --align in csv2md/cli.py, passed to render().\n"
                         "3. A test in tests/test_table.py; run python -m unittest.\n</plan>"}
    steps = [
        step("todo-1", "todo_write", todos("in_progress", "pending", "pending"),
             thinking="Three steps; I'll track them."),
        step("edit-table", "edit_file", {"path": "csv2md/table.py", "old_string": TABLE_OLD, "new_string": TABLE_NEW},
             thinking="Right-aligned cells use rjust, and Markdown marks such a column with a colon in the rule."),
        step("edit-cli", "edit_file", {"path": "csv2md/cli.py", "old_string": CLI_OLD, "new_string": CLI_NEW},
             thinking="Now the option."),
        step("edit-tests", "edit_file", {"path": "tests/test_table.py", "old_string": TESTS_OLD, "new_string": TESTS_NEW},
             thinking="A test for the rule and for a padded number."),
        step("todo-2", "todo_write", todos("completed", "completed", "in_progress")),
        step("run-tests", "run_command", {"cmd_command": "python -m unittest -v", "description": "Run all the tests"},
             thinking="Run the whole suite."),
        step("run-cli", "run_command", {"cmd_command": "python -m csv2md.cli examples/prices.csv --align lr",
                                        "description": "Try it on the example file"},
             thinking="All four pass. One real run to see the output."),
        step("todo-3", "todo_write", todos("completed", "completed", "completed")),
    ]
    final = {"thinking": "Everything is done; a short summary with the output.",
             "text": "Added **`--align`**: `r` right-aligns a column and marks its rule with `:`. "
                     "**4 tests pass**, the new one included.\n\n"
                     "| item       | price |\n|------------|------:|\n| espresso   |  2.80 |\n"
                     "| flat white |  3.60 |\n| croissant  |  2.10 |\n"}

    def run(self, stage):
        page = stage.page
        stage.record()
        stage.caption("One message: the agent plans, edits and tests")
        stage.pause(700)
        stage.click("#prompt")
        stage.type(self.prompt, delay=24)
        stage.pause(350)
        page.keyboard.press("Enter")
        # The edit to table.py waits for approval: read the diff, then allow edits for this chat.
        allow = stage.wait('#question [data-action="answer"][data-value="a"]', within=4.5)
        stage.caption("Each edit waits for your yes, with its diff")
        stage.focus("#question", zoom=1.45)
        stage.pause(2600)
        stage.click(allow)
        stage.focus(None)
        # The change card: closed, to keep the chat clear; a button in the header brings it back.
        # (Clicked through its locator: the chat may scroll while the pointer travels to it.)
        close = '#change-card [data-action="toggle-change-card"]'
        stage.wait(close)
        stage.caption("Close what you do not need: it waits in the header")
        stage.pause(600)
        stage.point(close)
        stage.pause(150)
        page.locator(close).click()
        stage.wait("#show-change-card", timeout=10_000)
        # Open the list of calls to watch the next edits go through without asking.
        stage.pause(400)
        stage.click(page.locator(".tool-sequence > summary").last, before=120)
        # The commands ask each time: the card says what the command is for, and shows it whole.
        stage.caption("Commands too: what it is for, and the command itself")
        for wait, what in ((1800, "Run all the tests"), (1200, "Try it on the example file")):
            stage.wait(f'#question:has-text("{what}")')  # the card of this command, not the one just answered
            approve = stage.wait('#question [data-action="answer"][data-value="y"]')
            stage.focus("#question", zoom=1.5)
            stage.pause(wait)
            stage.click(approve)
            stage.focus(None)
        stage.wait('#messages >> text=4 tests pass', within=2.5)
        stage.caption("Tests pass, the answer says what was done")
        stage.pause(1400)
        stage.caption("Every change, file by file")
        stage.point("#show-change-card")
        stage.pause(150)
        page.locator("#show-change-card").click()
        stage.pause(700)
        stage.click('[data-action="view-session-changes"]')
        stage.pause(1000)
        stage.click(page.locator('[data-action="open-session-diff"]', has_text="table.py").first)
        stage.pause(1300)
        # The side panel is narrow: the diff opens in a tab of its own, full width.
        stage.caption("…or in a tab of its own, full width")
        stage.click(page.locator('[data-action="changes-tab-open"]').last)
        stage.pause(3200)
        page.mouse.move(*VIEW_PARK, steps=10)
        stage.stop()
        stage.shot("changes")
        page.keyboard.press("Escape")
        stage.pause(400)
        stage.click('[data-action="extension-tab"]')
        stage.pause(1500)
        page.mouse.move(*VIEW_PARK, steps=4)
        stage.shot("timeline")


class Console(Scene):
    """The chat's console: the user runs something, the agent sees it with the next message and
    goes on in the same shell, and the user watches its command there."""
    prompt = "Run that again with the price column right-aligned."
    command = "python -m csv2md.cli examples/prices.csv"
    side = "csv2md: aligned prices"
    title = "Prices, right-aligned"
    plan_text = {"thinking": "The user ran csv2md in the console. Same command with --align lr, in their console.",
                 "text": "<plan>\n1. terminal_run the user's command with --align lr.\n</plan>"}
    steps = [step("again", "terminal_run", {"command": "python -m csv2md.cli examples/prices.csv --align lr"},
                  thinking="The console shows they ran csv2md on examples/prices.csv. "
                           "I'll run it there again with --align lr, so they see it beside theirs.")]
    final = {"thinking": "Done; the output is in their console.",
             "text": "Ran it in your console with `--align lr`: the price column is right-aligned now, "
                     "and the rule under it ends with `:` so Markdown keeps it that way."}

    def make_projects(self, base: Path):
        return [("csv2md", csv2md(base / "csv2md", done=True))] + other_projects(base)

    def run(self, stage):
        page = stage.page
        stage.record()
        stage.caption("Your console, beside the chat")
        stage.pause(600)
        stage.click("#terminal-open")
        stage.wait("#term-line")
        stage.pause(500)
        stage.click("#term-line")
        stage.type(self.command, delay=34)
        page.keyboard.press("Enter")
        stage.wait(page.locator(".term-entry", has_text="croissant"))
        stage.pause(1500)
        stage.click("#code-tab")
        stage.caption("The agent sees what you ran, and goes on from it")
        stage.pause(400)
        stage.click("#prompt")
        stage.type(self.prompt, delay=30)
        stage.pause(300)
        page.keyboard.press("Enter")
        approve = stage.wait('#question [data-action="answer"][data-value="y"]', within=4)
        stage.pause(1500)
        stage.click(approve)
        stage.wait('#messages >> text=right-aligned now')
        stage.pause(900)
        stage.click('.surface-tab.terminal-tab [data-action="terminal-tab"]')
        stage.caption("…in the same console, where you watch it")
        stage.wait(page.locator(".term-entry.agent", has_text="croissant"))
        page.mouse.move(*VIEW_PARK, steps=10)
        stage.pause(3000)
        stage.stop()


class Languages(Scene):
    """Every language of the interface in a row, quickly: the same start page, fifteen times."""
    # English (the source) first, then by code, as everywhere: no language comes second.
    order = ["en", "ar", "bn", "de", "es", "fr", "hi", "ko", "pl", "pt", "ru", "uk", "ur", "vi", "zh", "en"]

    def run(self, stage):
        page = stage.page
        stage.caption("Fifteen languages, switched in a second")
        for index, language in enumerate(self.order):
            page.locator('[data-action="settings"]').first.click()
            page.locator('[data-action="settings-tab"][data-tab="appearance"]').click()
            page.locator('[data-setting="language"]').select_option(language)
            page.locator('[data-action="save-settings"]').click()
            page.locator(".modal").wait_for(state="detached")
            page.evaluate("document.querySelectorAll('#toasts > *').forEach((row) => row.remove())")
            stage.pause(400)
            # A beat on the first and the last; the rest go by fast.
            stage.slide(1.4 if index in (0, len(self.order) - 1) else 0.55)


class Undo(Scene):
    """A turn taken back: the files it wrote, shown and then put back as they were."""
    settings = {"permission_mode": "bypassPermissions", "plan_read": False}
    paced = True
    warm = "Add an --align option to csv2md so number columns can be right-aligned."
    steps = [
        step("edit-table", "edit_file", {"path": "csv2md/table.py", "old_string": TABLE_OLD, "new_string": TABLE_NEW}),
        step("edit-cli", "edit_file", {"path": "csv2md/cli.py", "old_string": CLI_OLD, "new_string": CLI_NEW}),
        step("edit-tests", "edit_file", {"path": "tests/test_table.py", "old_string": TESTS_OLD, "new_string": TESTS_NEW}),
    ]
    final = {"text": "Added `--align` to `render()` and the CLI, with a test for it."}

    def run(self, stage):
        page = stage.page
        page.locator("#prompt").click()
        page.keyboard.type(self.warm)
        page.keyboard.press("Enter")
        stage.wait("#messages >> text=with a test for it")
        page.mouse.move(*VIEW_PARK)
        stage.pause(800)
        stage.record()
        stage.caption("Every turn can be taken back")
        stage.pause(600)
        stage.click(page.locator('[data-action="turn-files"]').last)
        stage.pause(900)
        stage.click(page.locator('[data-action="turn-diff"]', has_text="table.py").first)
        stage.pause(2200)
        revert = page.locator('.turn-files-modal [data-action="turn-revert"]')
        stage.caption("Its files, put back as they were")
        stage.click(revert)
        stage.pause(900)
        stage.click(revert, steps=4)
        page.locator(".turn-files-modal").wait_for(state="detached")
        page.mouse.move(*VIEW_PARK, steps=10)
        stage.pause(2600)
        stage.stop()


def subagent_task(messages):
    """The task a subagent was given: the first user message of its own conversation."""
    for row in messages:
        if row.get("role") == "user":
            return str(row.get("content"))
    return ""


class Agents(Scene):
    """Two subagents, each in a tab of its own with its own conversation: one asks the main agent a
    question and the main agent answers it (the user only when it cannot), the other runs on
    another model of Settings -> Other models; the main agent gathers what they found."""
    settings = {"subagents_enabled": True, "subagents_background": False, "permission_mode": "acceptEdits",
                "subagents_parent_answers": True, "external_agents_enabled": True}
    prompt = "Get two reviewers on csv2md: one for the tests, one for the command line on DeepSeek. Then sum up."
    plan_text = {"text": "<plan>\n1. delegate_task: a test reviewer for tests/test_table.py.\n"
                         "2. call_model: DeepSeek reviews csv2md/cli.py.\n3. Sum up what both found.\n</plan>"}
    steps = [
        step("tests", "delegate_task", {"task": "Review tests/test_table.py: which cases of render() are not covered?",
                                        "name": "Test reviewer", "agent": "general-purpose"},
             thinking="Two independent reviews; a subagent for each keeps my context small."),
        step("cli", "call_model", {"model": "DeepSeek reviewer",
                                   "task": "Review csv2md/cli.py: is anything missing from the command line? Read the file and README.md."},
             thinking="The command line goes to the other model, as asked."),
    ]
    answered = "Only tests/test_table.py: the command line has a reviewer of its own."
    title = "Two reviews of csv2md"

    def prepare(self, settings, url, base):
        # Settings -> Other models: a model on another server (the demo's server stands in for it).
        settings.save({"external_agents": [{"id": "deepseek", "name": "DeepSeek reviewer", "host": url, "model": "deepseek-chat",
                                            "api_provider": "auto", "access": "read"}]})
    final = {"thinking": "Both reports are in. Merge them into a short list.",
             "text": "Both reviews are in:\n\n"
                     "**Tests**: no case for an empty CSV, rows shorter than the header, or an `--align` longer "
                     "than the columns.\n\n"
                     "**Command line**: no `--output` to write the table to a file, and a missing file ends in a "
                     "traceback instead of a message.\n\n"
                     "Shall I fix these one by one?"}
    reviews = {
        "test_table.py": ([("ask-main", "ask_parent_agent", {"question": "Should I review only tests/test_table.py, "
                                                                          "or the command line's tests too?"}),
                           ("read-tests", "read_file", {"path": "tests/test_table.py"}),
                           ("read-table", "read_file", {"path": "csv2md/table.py"})],
                          "Not covered: an empty CSV (render() fails on `[]`), rows shorter than the header, "
                          "and an align string longer than the columns."),
        "cli.py": ([("read-cli", "read_file", {"path": "csv2md/cli.py"}),
                    ("read-readme", "read_file", {"path": "README.md"})],
                   "The CLI has no --output option, and a missing file raises FileNotFoundError with a traceback."),
    }

    def make_projects(self, base: Path):
        return [("csv2md", csv2md(base / "csv2md", done=True))] + other_projects(base)

    def answer(self, messages, request):
        # The main agent, asked by a subagent: it knows the answer from the chat.
        if any("You are the main agent of this chat" in str(row.get("content", "")) for row in messages):
            return {"text": "ANSWER: " + self.answered, "wait": 0.3}
        task = subagent_task(messages)
        review = next(((moves, report) for key, (moves, report) in self.reviews.items() if key in task), None)
        # The main chat holds the user's message; a reviewer's own conversation does not.
        if request.get("tools") and review is not None and self.prompt not in json.dumps(messages):
            seen = calls_made(messages)
            for identifier, name, arguments in review[0]:
                if identifier not in seen:
                    move = step(identifier, name, arguments, thinking=f"Reading {arguments.get('path', 'the task again')}.")
                    if identifier == "read-tests":
                        move["wait"] = 5.0  # the main agent's answer stays in sight a moment
                    return move
            return {"thinking": "Enough to report.", "text": review[1]}
        return super().answer(messages, request)

    def run(self, stage):
        page = stage.page
        stage.record()
        stage.caption("Subagents: each in a tab of its own")
        stage.pause(600)
        stage.click("#prompt")
        stage.type(self.prompt, delay=24)
        page.keyboard.press("Enter")
        # The list of the turn's steps, open: the subagent's question and who answered it show there.
        summary = page.locator(".tool-sequence > summary").last
        stage.wait(summary, within=3)
        stage.pause(300)
        stage.click(summary, before=120)
        answered = page.locator("#messages", has_text="the main agent answered").locator("text=the main agent answered").last
        stage.wait(answered)
        stage.caption("A subagent asks: the main agent answers, you only if it cannot")
        stage.pause(500)
        # The step opened: the question, and the main agent's answer to it.
        stage.click(answered, steps=14)
        reply = page.locator("#messages").locator("text=" + self.answered[:28]).last
        stage.wait(reply)
        stage.focus(reply, zoom=1.6)
        stage.pause(2600)
        stage.focus(None)
        tab = page.locator(".surface-tab.agent-tab", has_text="Test reviewer")
        stage.wait(tab)
        stage.click(tab)
        stage.wait("text=an empty CSV", within=2.5)
        stage.pause(1400)
        # The second reviewer runs on another model, of another provider; calling one asks first.
        stage.click("#code-tab")
        allow = stage.wait('#question [data-action="answer"][data-value="y"]')
        stage.caption("…and one on another model, another provider")
        stage.focus("#question", zoom=1.5)
        stage.pause(2000)
        stage.click(allow)
        stage.focus(None)
        second = page.locator(".surface-tab.agent-tab", has_text="DeepSeek")
        stage.wait(second)
        stage.pause(300)
        stage.click(second)
        stage.wait("text=no --output option")
        stage.pause(1600)
        stage.click("#code-tab")
        stage.caption("The main agent gathers what they found")
        stage.wait("#messages >> text=Shall I fix these", within=3)
        page.mouse.move(*VIEW_PARK, steps=10)
        stage.pause(2800)
        stage.stop()


HERE = Path(__file__).resolve().parent
# The themes in the repository's themes folder, under English names for the English demo.
THEMES = {"Strata-Volt-Lime": "Strata · Volt Lime", "Polar-Pulse": "Polar Pulse",
          "Signal-Orange": "Signal Orange", "Graphite-and-Ultraviolet": "Graphite & Ultraviolet",
          "Night-Edition": "Night Edition", "Quiet-Graphite": "Quiet Graphite"}


class Customize(Scene):
    """Your own look: themes tried on with one click while the chat stays behind them, your own
    "thinking" animation, and the chat going on in the new look."""
    order = ["polar-pulse", "signal-orange", "graphite-ultraviolet", "night-edition", "strata-volt-lime"]
    warm = "What is in this project?"
    title = "What csv2md does"
    prompt = "Explain render() in two sentences."
    plan_text = {"text": "<plan>\n1. Answer from what I know of the project.\n</plan>"}

    def extra_settings(self):
        from sim_gui.services import themes
        rows = []
        for stem, name in THEMES.items():
            raw = json.loads((HERE.parents[1] / "themes" / f"{stem}.json").read_text(encoding="utf-8"))
            raw["name"] = name
            slug = name.lower().replace(" · ", "-").replace(" & ", "-").replace(" ", "-")
            rows.append(themes.clean_theme(raw, slug))
        return {"custom_themes": rows, "anim_size": 18}

    def answer(self, messages, request):
        if not request.get("tools"):
            return {"text": "csv2md", "wait": 0.05}
        if "PLANNING PHASE" in last_user(messages):
            return self.plan_text
        if self.prompt in last_user(messages) or "render()" in last_user(messages):
            return {"thinking": "render() takes the rows, measures the widest cell of each column, pads every cell "
                                "to it and puts a rule of dashes under the header. With align, an r column is "
                                "padded on the left instead and its rule ends with a colon, which Markdown reads "
                                "as right alignment. Two sentences: what it does, and what align changes. "
                                "Keep it short and mention the colon.",
                    "text": "`render()` pads every cell to the widest one in its column and draws a dashed rule "
                            "under the header. With `align`, an `r` column is padded on the left instead, and its "
                            "rule ends with `:` so Markdown keeps it right-aligned."}
        if "listing" not in calls_made(messages):
            return step("listing", "list_directory", {"path": "."}, thinking="A quick look at the files.")
        return {"text": "A small CLI that prints a CSV file as a Markdown table.\n\n"
                        "| file | what it does |\n|---|---|\n| `csv2md/table.py` | `read_rows()`, `render()` |\n"
                        "| `csv2md/cli.py` | the command line: `file`, `--align` |\n"
                        "| `tests/test_table.py` | four tests |\n\n"
                        "```\npython -m csv2md.cli examples/prices.csv --align lr\n```"}

    def make_projects(self, base: Path):
        return [("csv2md", csv2md(base / "csv2md", done=True))] + other_projects(base)

    def run(self, stage):
        page = stage.page
        # Before the recording: a chat with something in it, to see the themes on.
        page.locator("#prompt").click()
        page.keyboard.type(self.warm)
        page.keyboard.press("Enter")
        stage.wait("#messages >> text=prints a CSV file")
        page.mouse.move(*VIEW_PARK)
        stage.pause(800)
        stage.record()
        stage.caption("Themes: one click each")
        stage.pause(500)
        stage.click('[data-action="settings"]')
        stage.click('[data-action="settings-tab"][data-tab="appearance"]')
        stage.pause(500)
        # The built-in light theme first, then the themes of the repository's themes folder.
        stage.point('[data-setting="theme"]', steps=16)
        stage.pause(250)
        page.locator('[data-setting="theme"]').select_option("light")
        stage.pause(1300)
        for theme in self.order:
            stage.click(f'[data-action="theme-use"][data-id="{theme}"]', steps=14)
            stage.pause(1100)
        # Your own animation for the time the model reasons, a little larger than the spinner.
        row = page.locator('[data-anim-row="thinking"]')
        stage.caption("Your own animations while it thinks and works")
        stage.point(row.locator(".anim-pick"))
        stage.pause(300)
        page.locator('[data-anim-slot="thinking"]').set_input_files(str(HERE / "thinking-dots.svg"))
        page.locator('[data-anim-slot="tool"]').set_input_files(str(HERE / "tool-square.svg"))
        stage.pause(1200)
        size = page.locator('[data-setting="anim_size"]')
        stage.click(size)
        size.fill("")
        stage.type("30", delay=120)
        stage.pause(500)
        stage.click('[data-action="save-settings"]')
        page.locator(".modal").wait_for(state="detached")
        stage.pause(500)
        stage.caption("The chat goes on in your look")
        stage.click("#prompt")
        stage.type(self.prompt, delay=30)
        page.keyboard.press("Enter")
        stage.wait("#messages >> text=keeps it right-aligned")
        page.mouse.move(*VIEW_PARK, steps=10)
        stage.pause(2500)
        stage.stop()


TABLE_CELL = 'style="padding:4px 0"'
VISUAL_TABLES = f"""```visual
<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:12px">
  <div style="border:1px solid var(--line);border-radius:12px;padding:14px;background:var(--card)">
    <div style="color:var(--muted);font-size:12px;margin-bottom:10px"><i data-icon="files"></i> Variant 1: as it is now</div>
    <table style="width:100%;border-collapse:collapse;font-family:var(--font-code);font-size:12px">
      <tr style="border-bottom:1px solid var(--line)"><td {TABLE_CELL}>item</td><td>price</td></tr>
      <tr><td {TABLE_CELL}>espresso</td><td>2.80</td></tr>
      <tr><td {TABLE_CELL}>flat white</td><td>3.60</td></tr>
      <tr><td {TABLE_CELL}>croissant</td><td>2.10</td></tr>
    </table>
  </div>
  <div style="border:2px solid var(--accent);border-radius:12px;padding:14px;background:var(--card)">
    <div style="color:var(--muted);font-size:12px;margin-bottom:10px"><i data-icon="chart"></i> Variant 2: prices aligned, a total</div>
    <table style="width:100%;border-collapse:collapse;font-family:var(--font-code);font-size:12px">
      <tr style="border-bottom:1px solid var(--line)"><td {TABLE_CELL}>item</td><td style="text-align:right">price</td></tr>
      <tr><td {TABLE_CELL}>espresso</td><td style="text-align:right">2.80</td></tr>
      <tr><td {TABLE_CELL}>flat white</td><td style="text-align:right">3.60</td></tr>
      <tr><td {TABLE_CELL}>croissant</td><td style="text-align:right">2.10</td></tr>
      <tr style="border-top:1px solid var(--line);color:var(--accent);font-weight:600"><td {TABLE_CELL}>total</td><td style="text-align:right">8.50</td></tr>
    </table>
  </div>
</div>
<div style="display:flex;gap:8px;margin-top:12px">
  <button id="pick-1" onclick="sendPrompt('Keep variant 1 for the README.')">Variant 1 ↗</button>
  <button id="pick-2" onclick="sendPrompt('Use variant 2: right-aligned prices and a total row.')">Variant 2 ↗</button>
</div>
```"""


class Visuals(Scene):
    """Options asked for are drawn right in the answer, in the theme's colours; a click on one puts
    the choice into the message box, for the user to send."""
    prompt = "Show me two ways the price table in the README could look."
    settings = {"planning_enabled": False, "plan_read": False}
    side = "csv2md: two table layouts"
    title = "Two looks for the table"
    steps = [step("guide", "visual_guide", {},
                  thinking="Two layouts are easier to compare when seen side by side. I'll draw them.")]
    final = {"thinking": "Two small tables side by side, a button for each.",
             "text": "Two ways to show it:\n\n" + VISUAL_TABLES + "\n\nThe second right-aligns the prices "
                     "(`--align lr`) and adds a total row. Pick one and I'll make it so."}

    def make_projects(self, base: Path):
        return [("csv2md", csv2md(base / "csv2md", done=True))] + other_projects(base)

    def run(self, stage):
        page = stage.page
        stage.record()
        stage.caption("Ask for options: the agent draws them")
        stage.pause(600)
        stage.click("#prompt")
        stage.type(self.prompt, delay=26)
        stage.pause(300)
        page.keyboard.press("Enter")
        visual = page.locator('.code-copy-wrap[data-preview="visual"]').last
        pick = page.frame_locator('.code-copy-wrap[data-preview="visual"] iframe').last.locator("#pick-2")
        stage.wait(pick, within=5)
        stage.pause(400)
        stage.caption("Right in the answer, in your theme's colours")
        stage.focus(visual, zoom=1.35)
        stage.pause(2800)
        stage.focus(None)
        stage.caption("A click puts your choice in the message box")
        stage.click(pick)
        stage.pause(500)
        stage.focus("#composer", zoom=1.4)
        stage.pause(2400)
        stage.focus(None)
        page.mouse.move(*VIEW_PARK, steps=10)
        stage.pause(900)
        stage.stop()


VIEW_PARK = (1400, 770)  # where the pointer rests: the lower right corner of the 1440x810 page

SCENES = {"hero": Hero, "console": Console, "agents": Agents, "undo": Undo, "customize": Customize,
          "languages": Languages, "visuals": Visuals}
