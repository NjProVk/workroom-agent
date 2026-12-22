"""The model server's profile for what was downloaded: the same one the user could fill in by hand in
Settings -> Model servers, and may change there later.

command() writes the line the page's builder (servers.js) writes from the same fields: the page
writes it anew when a field is changed, and the two must not differ (a test compares them)."""
from __future__ import annotations

import re
import socket

from .models import CONTEXT

LINES = ("command", "ready_command", "stop_command")
UNIFIED_MARGIN = 4096  # MiB a Mac keeps for the system: the model's context would take all it may


def quote(value: str) -> str:
    return '"' + value.replace('"', '\\"') + '"' if re.search(r'[\s"&|<>^()%]', value) else value


def command(engine: str, fields: dict) -> dict:
    """{"command", "env", "ready_command", "url"} from the fields, for the engines the app fetches."""
    field = lambda name: str(fields.get(name) or "").strip()
    program, port, model, context = quote(field("program")), field("port"), field("model") and quote(field("model")), field("context")
    vision = f" --mmproj {quote(field('vision'))}" if field("vision") else ""
    extra = " " + field("extra") if field("extra") else ""
    slots, env, ready = int(field("slots") or 0), "", ""
    if engine == "llamacpp":
        line = (program + (f" -m {model}" if model else "") + vision + f" --host 127.0.0.1 --port {port}" +
                (f" -c {int(context) * max(1, slots)}" if context else "") + (f" -ngl {field('gpu')}" if field("gpu") else "") +
                (f" -np {slots}" if slots else "") + extra)
    elif engine == "koboldcpp":
        line = (program + (f" --model {model}" if model else "") + vision + f" --host 127.0.0.1 --port {port}" +
                (f" --contextsize {context}" if context else "") + (f" --gpulayers {field('gpu')}" if field("gpu") else "") + extra)
    elif engine == "ollama":
        line = f"{program} serve"
        env = "\n".join([f"OLLAMA_HOST=127.0.0.1:{port}"] + ([f"OLLAMA_CONTEXT_LENGTH={context}"] if context else []) +
                        ([f"OLLAMA_NUM_PARALLEL={slots}"] if slots > 1 else []))
        ready = f'{program} run {model} ""' if model else ""
    else:
        raise ValueError(f"No command is known for {engine}")
    return {"command": line, "env": env, "stop_command": "", "ready_command": ready, "url": f"http://127.0.0.1:{port}/v1"}


def free_port(wanted: int, taken=()) -> int:
    """The engine's usual port, or the next one nobody listens at and no other profile names."""
    for port in range(wanted, wanted + 200):
        if port in taken:
            continue
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            try:
                probe.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise ValueError("No free port was found")


def taken_ports(profiles) -> set:
    return {int(found[1]) for row in profiles or [] if (found := re.search(r":(\d+)(?:/|$)", str(row.get("url") or "")))}


def make(engine: str, program: str, model: str, *, name: str, memory: str, vision: str = "", sees: str = "", table: str = "", folder: str = "",
         port: int = 0, profiles=()) -> dict:
    """memory: "card", "unified" or "processor" (models.budget); sees: where the vision part runs, "gpu"
    or "cpu"; table: the model's table of word pairs, when it is a file of its own; folder: where Ollama keeps its models; port: the one to keep, instead of the
    first free."""
    from ..model_servers import ENGINES
    fields = {"program": program, "model": model, "vision": vision, "port": str(port or free_port(ENGINES[engine][1], taken_ports(profiles))),
              "context": "", "gpu": "", "slots": "", "extra": ""}
    cpu = memory == "processor"
    if engine == "llamacpp":
        # The engine places the layers and sizes the context itself, and it does so only for what is not
        # given here: no -ngl, and the least context an agent needs instead of a fixed one. Without a
        # card there is nothing to place, and it would fill the computer's memory with the context.
        fields.update(slots="1", context=str(CONTEXT) if cpu else "", extra="--jinja" + ("" if cpu else f" --fit-ctx {CONTEXT}") +
                      (f" --fit-target {UNIFIED_MARGIN}" if memory == "unified" else "") +
                      (" --no-mmproj-offload" if vision and sees == "cpu" else "") +
                      # Without a name the server calls the model by its file's whole path, and so would every chat.
                      f" --alias {quote(name.replace(',', ' '))}")
    elif engine == "koboldcpp":
        fields.update(context=str(CONTEXT), gpu="0" if cpu else "-1", extra="--jinja --jinjatools --skiplauncher" +
                      (" --mmprojcpu" if vision and sees == "cpu" else ""))
    else:
        fields.update(slots="1", context=str(CONTEXT), vision="")
    if table:
        # Always in quotes: a folder moved later may bring a space. A comma would part it in two files.
        if "," in table:
            raise ValueError(f"A folder with a comma in its name cannot hold this model: {table}")
        fields["extra"] += f' --ple "{table}"'
    built = command(engine, fields)
    if engine == "ollama" and folder:
        built["env"] = f"OLLAMA_MODELS={folder}\n{built['env']}"
    return {"id": "", "name": name, "engine": engine, "cwd": "", "autostart": False, "keep": False, "manual": False, "fields": fields, **built}


def on_processor(row: dict) -> dict:
    """The same profile without the graphics card: nothing for the engine to fit there, so the context is
    the least an agent needs."""
    fields = {**row["fields"], "context": str(CONTEXT), "gpu": "" if row["engine"] == "ollama" else "0"}
    fields["extra"] = re.sub(r" --fit-(?:ctx|target) \d+", "", fields["extra"])
    if fields["vision"] and "--no-mmproj-offload" not in fields["extra"] and "--mmprojcpu" not in fields["extra"]:
        fields["extra"] += {"llamacpp": " --no-mmproj-offload", "koboldcpp": " --mmprojcpu"}.get(row["engine"], "")
    built = command(row["engine"], fields)
    if row["engine"] == "ollama":  # it takes the cards from its environment alone
        built["env"] = "\n".join([line for line in row["env"].splitlines() if line.startswith("OLLAMA_MODELS=")] +
                                 ["CUDA_VISIBLE_DEVICES=-1", "GGML_VK_VISIBLE_DEVICES=-1", built["env"]])
    return {**row, "fields": fields, **built}


def repoint(profiles: list[dict], old: str, new: str) -> list[dict]:
    """The profiles with one folder changed for another (another version of the engine, a folder moved);
    the rest of each stays as the user has it. A command written by hand is left alone when the new
    path would need quotes the old one did without."""
    place = re.compile(re.escape(old) + r"(?=[\\/\"\s]|$)", re.IGNORECASE if re.match(r"[A-Za-z]:", old) else 0)
    change = lambda text: place.sub(lambda _found: new, str(text or ""))
    rows = []
    for row in profiles:
        fields = {key: change(value) for key, value in (row.get("fields") or {}).items()}
        if row.get("manual", True):
            lines = {key: change(row.get(key)) for key in LINES} if quote(new) == new or quote(old) != old else {}
        else:
            # Only the paths, each with the quotes it needs: written anew, a line of an earlier version of
            # the app would change in other ways too.
            lines = {key: str(row.get(key) or "") for key in LINES}
            for before, after in {value: fields[key] for key, value in (row.get("fields") or {}).items() if fields[key] != value and key != "extra"}.items():
                lines = {key: line.replace(quote(before), quote(after)) for key, line in lines.items()}
            if (row.get("fields") or {}).get("extra"):
                lines["command"] = lines["command"].replace(row["fields"]["extra"], fields["extra"])
        if lines:
            row = {**row, **lines, "cwd": change(row.get("cwd")), "fields": fields}
        # A line of the environment is NAME=value to its end: no quotes there.
        rows.append({**row, "env": change(row.get("env"))} if row.get("env") else row)
    return rows
