"""The pinned tables of "your own model": sim_gui/services/own_model/models.json and engines.json.

    python scripts/own_model_tables.py check      what changed on Hugging Face and GitHub since
    python scripts/own_model_tables.py refresh    revisions, sizes and SHA-256 written anew

Which models are in the table, what they are for and their memory per token are written by hand; the
script only fills what the sites say about the files. It reads lists, never the files themselves."""
from __future__ import annotations

import datetime
import json
import sys
import urllib.request
from pathlib import Path

FOLDER = Path(__file__).resolve().parents[1] / "sim_gui" / "services" / "own_model"
HUB = "https://huggingface.co"


def get(url, text=False):
    request = urllib.request.Request(url, headers={"User-Agent": "WorkroomAgent"})
    with urllib.request.urlopen(request, timeout=60) as answer:
        data = answer.read()
    return data.decode("utf-8").strip() if text else json.loads(data)


def refresh_models(table):
    for model in table["models"]:
        model["revision"] = get(f"{HUB}/api/models/{model['repo']}")["sha"]
        tree = {row["path"]: row for row in get(f"{HUB}/api/models/{model['repo']}/tree/{model['revision']}?recursive=true")}
        files = [file for build in model["builds"] for file in build["files"]] + ([model["vision"]] if model.get("vision") else [])
        for file in files:
            row = tree.get(file["path"])
            if row is None:
                raise SystemExit(f"{model['repo']}: {file['path']} is gone")
            file.update(size=row["size"], sha256=row["lfs"]["oid"])
        print(model["id"], model["revision"][:10], len(files), "files")


def refresh_engines(table):
    for name, engine in table["engines"].items():
        release = get(f"https://api.github.com/repos/{engine['repo']}/releases/latest")
        engine["label"] = release["tag_name"]
        if name == "llamacpp":
            # The stable release holds only the name of the build it was made from.
            tag = get(f"https://github.com/{engine['repo']}/releases/download/{release['tag_name']}/nightly-tag.txt", text=True)
            release = get(f"https://api.github.com/repos/{engine['repo']}/releases/tags/{tag}")
        engine["version"], engine["published"] = release["tag_name"], release["published_at"][:10]
        engine["assets"] = {row["name"]: {"size": row["size"], "sha256": row["digest"].partition(":")[2]}
                            for row in release["assets"] if any(mark in row["name"] for mark in engine["keep"])
                            and not any(mark in row["name"] for mark in engine["skip"])}
        print(name, engine["version"], len(engine["assets"]), "files")


def main(action):
    changed = False
    for name, refresh in (("models.json", refresh_models), ("engines.json", refresh_engines)):
        path = FOLDER / name
        before = path.read_text(encoding="utf-8")
        table = json.loads(before)
        refresh(table)
        same = json.dumps(table) == json.dumps(json.loads(before))
        changed = changed or not same
        if action == "refresh":
            table["checked"] = datetime.date.today().isoformat()
            path.write_text(json.dumps(table, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        print(name, "is the same" if same else "changed")
    return 1 if action == "check" and changed else 0


if __name__ == "__main__":
    if sys.argv[1:] not in (["check"], ["refresh"]):
        raise SystemExit(__doc__)
    raise SystemExit(main(sys.argv[1]))
