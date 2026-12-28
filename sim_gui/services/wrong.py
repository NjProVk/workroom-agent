"""What is wrong with something the user typed, for the page to say in their language and at its place.

The text of the exception stays the English sentence it always was: logs, tests and other callers read it.
The page gets the key of its own sentence with the values for it and, for Settings, where to look: the tab,
the number of the card there and the field."""

from . import kept_base


class Wrong(ValueError):
    def __init__(self, text, key, *, tab="", row=None, field="", **values):
        super().__init__(text)
        self.told = {"key": key, "values": values, "tab": tab, "row": row, "field": field}


class Said(str):
    """An error's text on its way to the page, with what a Wrong knows beside it."""
    told = None


def said(exc) -> Said:
    text = Said(exc)
    text.told = getattr(exc, "told", None)
    if kept_base.damaged(exc):
        text.told = Wrong("", "baseDamaged").told
    return text
