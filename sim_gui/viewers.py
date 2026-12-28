"""Who looks at the chats: the window's page and, at the same time, consoles in terminals (console_door.py).

Each has a chat of their own open. They get its news as what has changed since the last they got, and of the other chats only
the rows of the list; so whatever says what somebody has already is kept for each of them apart. The page is always one of them,
whether its window is open or not: the app's own work asks what is open there.
"""
from __future__ import annotations

from .page_view import PageView

# News that are worked out for one viewer, by what they have; all others are for everybody.
OF_ONE = {"session", "session_delta", "session_summary", "under_way"}


class Viewer:
    def __init__(self, send, cover=None, full=lambda: False):
        """send(channel, raw): "r" for an answer, "c" for news. full(): more is on its way to them than they take (a terminal that
        stands still); the chats' news wait then, and come as one."""
        self.send, self.full = send, full
        self.visible = None         # the chat open before them
        self.split = None           # the one shown beside it (split view)
        self.draws_page = False     # the page of the app is before them: the window's, or one in a browser far away (served_page.py)
        self.focused = False        # whether they are in front, as they last said: approvals to the phone wait then
        self.folder = None          # where their next new chat begins: a console's own folder; None: the one chosen in the window
        self.space = None           # ... and its workspace; None: the one this folder is in
        self.chose = lambda: None   # another of the two was chosen
        self.terminal = ""          # a console's: the name of its environment (console/surroundings.py, Terminals)
        self.run = None             # the chat of its one task (console/run.py): they are told when that is done
        self.alone = False          # ... and nobody sits there to answer the agent
        self.incremental = False
        self.page_languages = None  # the languages whose words the page has; None: all of them
        self.page_view = PageView(cover)
        self.ui_dirty = set()       # chats with news for them
        self.dirty_agents = {}      # chat id -> its subagents with news
        self.published = {}         # chat id -> the end of the chat as they have it (Bridge.tail_delta)
        self.published_agents = {}
        self.published_summaries = {}
        self.published_catalogs = {}
        self.published_parts = {}   # chat id -> what they have of RARELY_CHANGED
        self.published_timelines = {}  # chat id -> the turns of its timeline they have

    def anew(self, sid):
        """The chat's next news are the whole of it."""
        self.published.pop(sid, None)
        self.published_agents.pop(sid, None)

    def forget(self, sid):
        """The chat is gone."""
        self.ui_dirty.discard(sid)
        for kept in (self.published, self.published_agents, self.dirty_agents, self.published_summaries, self.published_catalogs, self.published_parts):
            kept.pop(sid, None)
        if self.visible == sid:
            self.visible = None


class Asked:
    """A request of a console: whom to answer, and its number there. The page's requests go by their numbers alone."""
    __slots__ = ("viewer", "number")

    def __init__(self, viewer, number):
        self.viewer, self.number = viewer, number


def of_the_viewer(name):
    """What each viewer has of their own, as the bridge's code calls it: that of whoever is being served now, or else the page's."""
    return property(lambda bridge: getattr(bridge.viewer, name), lambda bridge, value: setattr(bridge.viewer, name, value))
