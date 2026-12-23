"""A server of tools (MCP) got another name: the rules, approvals and hooks about it follow.

A rule that quietly stops holding is worse than one the user has to look at, so nothing is guessed. A rule is
written anew only when it then holds for the same tools as before, of this server and of every other one; what
cannot be told so is left as it is and named to the user. The page has no rules of its own about this: it sends
its unsaved settings here (bridge.py, mcp_config)."""
from fnmatch import fnmatchcase
import re

RULE_LISTS = ("permission_allow", "permission_ask", "permission_deny")
# Names alone, one or several, as the page of hooks writes them (frontend/hooks.js, PLAIN).
PLAIN = re.compile(r"(?:[\w-]|\\[^\w\s])+(?:\|(?:[\w-]|\\[^\w\s])+)*", re.ASCII)


def published(server):
    """The server's part of server__tool, the engine's name for a tool when another one is called the same."""
    return re.sub(r"[^a-zA-Z0-9_-]", "_", server)


def rule_fits(head, name):
    """As the engine reads the name in a permission rule (agent_sim/core/permissions.py, _name_matches)."""
    return fnmatchcase(name, head) or (head.startswith("mcp__") and name.startswith(head + "__"))


def without_permits(values, server, but=""):
    """The settings among values with no permission left that was given to a server of this name: a server that is new
    under it is another program, and what the user let the old one do says nothing of this one. What refuses or asks
    stays. but: a server whose own rules are not these, however alike the names."""
    def its(rule, name):
        head, plain = re.split(r"\(", rule, maxsplit=1)[0].strip(), published(name)
        return head == f"mcp__{name}" or head.startswith(f"mcp__{name}__") or plain != "mcp" and head.startswith(plain + "__")
    new = {}
    if "mcp_approvals" in values:
        new["mcp_approvals"] = [row for row in values["mcp_approvals"] if row["server"] != server or row.get("ask")]
    if "permission_allow" in values:
        new["permission_allow"] = [rule for rule in values["permission_allow"] if not its(rule, server) or but and its(rule, but)]
    return new


def glob_ends(head):
    """Every way a rule's name can end once a server's name is read off its start: whatever tool of a server it
    fits, it fits one of these."""
    text = re.sub(r"\[[^\]]+\]", lambda found: "x" if found[0][1] == "!" else found[0][1], head)
    text = text.replace("*", "").replace("?", "x")
    return {text[at:] for at in range(len(text))}


def pattern_words(pattern):
    """The names a hook's pattern speaks of, as far as they can be read out of it."""
    text = re.sub(r"\[\^?([^\]])[^\]]*\]", r"\1", pattern)
    text, found = re.sub(r"\\[A-Za-z]", "x", text), set()
    for any_sign in ("x", ""):
        plain = re.sub(r"[*+?\\]|\{[\d,]*\}", "", re.sub(r"(?<!\\)\.", any_sign, text))
        for word in re.split(r"[^\w.-]+", plain):
            parts = word.split("__")
            found.update("__".join(parts[at:]) for at in range(len(parts)))
    return found - {""}


class Rename:
    """servers: all there are. tools: {server: names of its tools}, as far as they were seen; taken: the names of
    the app's own tools."""

    def __init__(self, was, name, servers=(), tools=None, taken=()):
        self.was, self.name = was, name
        self.others = [one for one in servers if one not in (was, name)]
        self.tools = {server: set(names) for server, names in (tools or {}).items()}
        self.own = self.tools.get(was, set())
        # Those the engine may call server__tool.
        self.shared = self.own & set(taken).union(*(self.tools.get(one, ()) for one in self.others))
        old = "".join(one if re.match(r"[\w-]", one, re.ASCII) else r"\\?" + re.escape(one) for one in was)
        plain = published(was)
        # In a pattern: the whole name, then a tool of it or something that stands for any.
        after = r"(?=_(?![A-Za-z0-9])|\.[*+{]|[(\[|)$]|$)"
        self.spoken = re.compile(rf"(?<![\w-])mcp__(?P<full>{old}){after}" + ("" if plain == "mcp" else rf"|(?<![\w\\-]){plain}(?=__)"))

    def same(self, fits, text, new, words):
        """Whether `new` holds after the rename for what `text` held for before it."""
        plain, plain_new = published(self.was), published(self.name)
        pairs = [(f"mcp__{self.was}__{word}", f"mcp__{self.name}__{word}") for word in {*words, *self.own, "x"}]
        short = set(self.shared)
        if plain == "mcp":  # mcp__github is another server, not a tool of the one called mcp
            short = {word for word in short if word.split("__")[0] not in self.others}
        elif plain + "__" in text:
            short |= {*words, "x"}
        pairs += [(f"{plain}__{word}", f"{plain_new}__{word}") for word in short]
        theirs = {f"{start}__{word}" for one in self.others for word in {*words, *self.tools.get(one, ()), "x"}
                  for start in (f"mcp__{one}", published(one))}
        about = any(fits(text, old) for old, _new in pairs)
        return about, all(fits(text, old) == fits(new, now) for old, now in pairs) and all(fits(text, one) == fits(new, one) for one in theirs)

    def rule(self, rule):
        """(the rule as it is to be, whether that is certain)"""
        found = re.fullmatch(r"(\s*)([^()]+?)(\s*(?:\(.*\))?\s*)", rule, re.S)
        if not found:
            return rule, True
        head, words, plain = found[2], glob_ends(found[2]), published(self.was)
        new = head
        if head.startswith(f"mcp__{self.was}"):
            new = f"mcp__{self.name}" + head[len(f"mcp__{self.was}"):]
        elif plain != "mcp" and head.startswith(plain + "__"):
            new = published(self.name) + head[len(plain):]
        about, stays = self.same(rule_fits, head, head, words)
        told = found[1] + new + found[3]
        if about and new != head and len(told) <= 400 and self.same(rule_fits, head, new, words)[1]:
            return told, True
        return rule, stays

    def pattern(self, pattern):
        """The same for a hook's pattern of tool names (engine/user_hooks.py)."""
        def fits(text, name):
            return re.fullmatch(text, name) is not None
        written = re.sub(r"[^\w-]", r"\\\g<0>", self.name, flags=re.ASCII)
        new = self.spoken.sub(lambda found: f"mcp__{written}" if found["full"] else published(self.name), pattern)
        try:
            if not pattern:
                return pattern, True
            re.compile(pattern)
            words = pattern_words(pattern)
            if new != pattern and len(new) <= 200 and self.same(fits, pattern, new, words)[1]:
                return new, not self.mentions(self.spoken.sub(" ", pattern), self.was)
            certain = new == pattern and self.same(fits, pattern, pattern, words)[1]
            return pattern, certain and (not self.mentions(pattern, self.was) or self.mentions(pattern, self.name))
        except re.error:
            return pattern, True  # not a pattern yet: saving it says so

    def mentions(self, pattern, server):
        """Whether a pattern with choices in it names the server: which of its tools it is about cannot be read."""
        if PLAIN.fullmatch(pattern):
            return False
        text = re.sub(r"(?<![\w-])mcp__", "", pattern.replace("\\", ""))
        for one in self.others:
            if server in one:
                text = text.replace(one, " ")
        return re.search(rf"(?<![A-Za-z0-9-])(?<![A-Za-z0-9-]_){re.escape(server)}(?![A-Za-z0-9-]|_(?!_))", text) is not None

    def settings(self, values):
        """(the settings among values that speak of the server, written anew; the rules and hooks to look at)"""
        new, look, values = {}, [], {**values, **without_permits(values, self.name, self.was)}
        for key in RULE_LISTS:
            if key in values:
                new[key] = []
                for rule in values[key]:
                    told, certain = self.rule(rule)
                    new[key].append(told)
                    if not certain:
                        look.append({"list": key, "text": told})
        if "mcp_approvals" in values:
            new["mcp_approvals"] = [{**row, "server": self.name} if row["server"] == self.was else row for row in values["mcp_approvals"]]
        if "mcp_enabled" in values:
            new["mcp_enabled"] = self.enabled(values["mcp_enabled"])
        if "hooks" in values:
            new["hooks"] = []
            for hook in values["hooks"]:
                told, certain = self.pattern(hook.get("match") or "")
                new["hooks"].append({**hook, "match": told})
                if not certain:
                    look.append({"list": "hooks", "text": told})
        return new, look

    def enabled(self, servers):
        """The servers switched on: one that is off stays off, though a server of its new name was on once."""
        return [self.name if one == self.was else one for one in servers if one != self.name]

    def names(self, servers):
        return list(dict.fromkeys(self.name if one == self.was else one for one in servers))

    def scheme(self, scheme):
        """A scheme's blocks and their helpers, changed in place (frontend/schemes.js, renamed)."""
        for block in scheme.get("blocks") or []:
            advanced = block.get("advanced") or {}
            if advanced.get("mcp_servers"):
                advanced["mcp_servers"] = self.names(advanced["mcp_servers"])
            if advanced.get("mcp_tools_off"):
                advanced["mcp_tools_off"] = list(dict.fromkeys(
                    self.name + pair[len(self.was):] if pair.startswith(self.was + "/") else pair for pair in advanced["mcp_tools_off"]))
            for helper in block.get("helpers") or []:
                if helper.get("mcp_servers"):
                    helper["mcp_servers"] = self.names(helper["mcp_servers"])

    def overrides(self, chat):
        """What a scheme's chat was started with (schemes.py, overrides), changed in place; False when it is not
        about the server."""
        before = repr(chat)
        if chat.get("mcp_enabled"):
            chat["mcp_enabled"] = self.names(chat["mcp_enabled"])
        plain = published(self.was) + "__"
        if chat.get("disabled_tools"):
            chat["disabled_tools"] = [published(self.name) + "__" + tool[len(plain):] if tool.startswith(plain) else tool
                                      for tool in chat["disabled_tools"]]
        for helper in (chat.get("scheme_team") or {}).get("helpers") or []:
            if helper.get("mcp_servers"):
                helper["mcp_servers"] = self.names(helper["mcp_servers"])
        return repr(chat) != before
