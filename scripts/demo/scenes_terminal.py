"""The demo's scene of the command workroom: the agent in a terminal, and the same chat in the window. record.py runs it
with the others."""
from __future__ import annotations

from pathlib import Path

from scenes import VIEW_PARK, Scene, calls_made, last_user, other_projects, step
from terminal import Terminal

CART_OLD = "    total = sum(prices) * (1 - discount) ** len(prices)\n"
CART_NEW = "    total = sum(prices) * (1 - discount)\n"
CART = '''"""The shop's cart: prices in hryvnias."""


def to_pay(prices, discount=0.0):
    """What the customer pays, the discount taken off."""
''' + CART_OLD + '''    return round(total, 2)
'''
TESTS = '''import unittest

from cart import to_pay


class Cart(unittest.TestCase):
    def test_one_item(self):
        self.assertEqual(to_pay([620], 0.1), 558)

    def test_no_discount(self):
        self.assertEqual(to_pay([620, 620]), 1240)
'''
ONE_MORE = '''
    def test_two_items_and_a_discount(self):
        self.assertEqual(to_pay([620, 620], 0.1), 1116)
'''


class InTheTerminal(Scene):
    """workroom typed in a project's folder with what is wanted; the agent reads, edits, asks before the tests and answers.
    Then the window behind it: the same chat, and a message written there is seen in the terminal as well."""
    settings = {"planning_enabled": False, "plan_read": False, "permission_mode": "acceptEdits"}
    title = "A discount taken twice"
    prompt = "The discount is taken twice in a cart of two. Fix it and check"
    second = "Write a line about it in CHANGELOG.md"
    steps = [step("read-cart", "read_file", {"path": "cart.py"}, thinking="Let me see how the discount is taken."),
             step("read-tests", "read_file", {"path": "test_cart.py"}),
             step("edit-cart", "edit_file", {"path": "cart.py", "old_string": CART_OLD, "new_string": CART_NEW},
                  thinking="** len(prices) takes it once for every item. It has to be once for the whole cart."),
             step("edit-tests", "edit_file", {"path": "test_cart.py", "old_string": "to_pay([620, 620]), 1240)\n", "new_string": "to_pay([620, 620]), 1240)\n" + ONE_MORE},
                  thinking="A test for a cart of two with a discount."),
             step("run-tests", "run_command", {"cmd_command": "python -m unittest -v", "description": "Run the cart's tests"})]
    final = {"text": "The discount was taken once for every item. Now it is taken once for the whole cart: 1240 ₴ with 10 % off is **1116 ₴**, not 1004.40 ₴. "
                     "All 3 tests pass, the new one for a cart of two among them."}
    later = [step("changelog", "write_file", {"path": "CHANGELOG.md", "content": "- The discount is taken once for the whole cart.\n"})]
    later_final = {"text": "Written: “The discount is taken once for the whole cart.”"}

    def make_projects(self, base: Path):
        self.project, self.data = base / "shop", base / ".data"
        self.project.mkdir(parents=True, exist_ok=True)
        (self.project / "cart.py").write_text(CART, encoding="utf-8", newline="\n")
        (self.project / "test_cart.py").write_text(TESTS, encoding="utf-8", newline="\n")
        return [("shop", self.project)] + other_projects(base)

    def ready(self, bridge):
        from sim_gui.console_door import Door
        self.door = Door(bridge, bridge.settings.directory)  # where the terminal comes in to this very app

    def close(self):
        self.terminal.close()

    def answer(self, messages, request):
        if not request.get("tools"):
            return {"text": self.side, "wait": 0.05}
        later = "CHANGELOG" in last_user(messages)
        seen = calls_made(messages)
        return next((move for move in (self.later if later else self.steps) if move["tool"]["id"] not in seen), self.later_final if later else self.final)

    def run(self, stage):
        page = stage.page
        self.terminal = terminal = Terminal(stage, self.project, "shop", {"WORKROOM_DATA_DIR": str(self.data), "WORKROOM_TRIAL": "1"})
        page.mouse.move(*VIEW_PARK)
        terminal.pause(100)
        terminal.move(160, 14, 1.38)  # near at first: there is much to read in it
        terminal.pause(1300)
        stage.record()
        stage.caption("In your project's folder, type workroom and what you want")
        terminal.pause(900)
        terminal.type(f'workroom "{self.prompt}"', delay=30)
        terminal.pause(500)
        terminal.start([self.prompt])
        terminal.wait("python -m unittest", within=6)
        stage.caption("It asks before it runs a command")
        terminal.pause(2600)
        terminal.press("2")
        terminal.wait("All 3 tests pass", within=6)
        stage.caption("The agent, the tools and the rules are the same as in the window")
        terminal.pause(2800)
        stage.shot("terminal-done")
        terminal.move(806, 372, 0.7)
        stage.caption("And so are the chats: this one stands in the window too")
        terminal.pause(1100)
        stage.click(f".sidebar >> text={self.title}")
        terminal.pause(2600)
        stage.caption("Write in either of them")
        stage.click("#prompt")
        stage.type(self.second, delay=28)
        terminal.pause(300)
        page.keyboard.press("Enter")
        terminal.wait("Written:", within=5)
        page.mouse.move(*VIEW_PARK, steps=10)
        terminal.pause(3000)
