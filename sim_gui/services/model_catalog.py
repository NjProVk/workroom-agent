"""Settings -> Model servers: what an engine has on this computer — where its program is and the
models it keeps — so a profile is filled from a list instead of typed paths.

Only reading, and nothing that starts a server or a service: Strata is asked with its own
commands that change nothing (`models list`, `models inspect`, `launch --plan`, `scan`); Ollama's
models are read from its manifests folder; the model files (GGUF) of LM Studio, llama.cpp and
KoboldCpp are looked for in the folders those tools and Hugging Face keep them in, Strata's data
folder, and the folders the profiles already use; vLLM's models are the ones in Hugging Face's
cache. (`lms ls` is not asked: it wakes LM Studio's service.)

A program is looked for where the profile says, on PATH, and where its installer puts it: every
user may keep it elsewhere, so the page shows what was found and the user picks."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

HOME = Path.home()
WINDOWS = os.name == "nt"
LIMIT = 300          # models in one list
VISITS = 40000       # files and folders looked at under one engine's folders
DEPTH = 7            # folders down from where a search starts
CACHE_SECONDS = 30
SMALL = 50 * 2 ** 20  # a GGUF this small is a vocabulary or a test file, not a model
SHARD = re.compile(r"-(\d{5})-of-(\d{5})\.gguf$", re.IGNORECASE)
# Folders that hold no models to start: tools' own, and what Strata prepares or keeps beside models.
SKIP = {".git", "__pycache__", "node_modules", ".locks", "blobs", "prepared", "packs", "tuning", "downloads", "mtp", "dflash2"}
NAMES = {"llamacpp": "llama-server", "strata": "strata", "ollama": "ollama", "lmstudio": "lms", "koboldcpp": "koboldcpp", "vllm": "vllm"}

_cache: dict = {}
_lock = threading.Lock()


def env_path(name: str) -> Path | None:
    value = os.environ.get(name, "").strip()
    return Path(os.path.expandvars(os.path.expanduser(value))) if value else None


def local_app_data() -> Path:
    return env_path("LOCALAPPDATA") or HOME / "AppData" / "Local"


def quiet() -> dict:
    return {"creationflags": subprocess.CREATE_NO_WINDOW} if WINDOWS else {}


def newest_first(paths) -> list[Path]:
    """Installs in folders named by their version (0.1.75.2) or dated by the file: newest first."""
    def key(path: Path):
        try:
            when = path.stat().st_mtime
        except OSError:
            when = 0
        return [int(part) for part in re.findall(r"\d+", path.parent.parent.name or path.name)], when
    return sorted(paths, key=key, reverse=True)


# -- Programs ---------------------------------------------------------------------------------------
def install_places(engine: str) -> list[Path]:
    """Where an engine's installer puts its program."""
    exe = ".exe" if WINDOWS else ""
    if engine == "strata":
        places = newest_first((local_app_data() / "Strata" / "components" / "control").glob("*/bin/strata.cmd")) if WINDOWS else []
        return places + [HOME / ".local" / "bin" / "strata"]
    if engine == "ollama":
        return [local_app_data() / "Programs" / "Ollama" / "ollama.exe"] if WINDOWS else \
            [Path("/Applications/Ollama.app/Contents/Resources/ollama"), Path("/usr/local/bin/ollama"), Path("/usr/bin/ollama")]
    if engine == "lmstudio":
        return [HOME / ".lmstudio" / "bin" / f"lms{exe}", HOME / ".cache" / "lm-studio" / "bin" / f"lms{exe}"]
    if engine == "llamacpp":
        if WINDOWS:
            links = local_app_data() / "Microsoft" / "WinGet"
            return [links / "Links" / "llama-server.exe", *newest_first(links.glob("Packages/ggml.llamacpp*/llama-server.exe"))]
        return [Path("/opt/homebrew/bin/llama-server"), Path("/usr/local/bin/llama-server"), HOME / ".local" / "bin" / "llama-server"]
    if engine == "koboldcpp":
        return newest_first((HOME / "Downloads").glob(f"koboldcpp*{exe}"))
    if engine == "vllm":
        return [HOME / ".local" / "bin" / "vllm"]
    return []


def real(path: str) -> str:
    """A file's path as the system spells it (C:\\...\\ollama.exe, not ollama.EXE)."""
    try:
        return os.path.realpath(path)
    except (OSError, ValueError):
        return path


def resolve(program: str) -> str:
    """The program as the system would run it: a path that is there, or a name found on PATH; "" otherwise."""
    program = str(program or "").strip().strip('"')
    if not program:
        return ""
    if any(mark in program for mark in ("/", "\\")):
        return program if Path(program).is_file() else ""
    found = shutil.which(program)
    return real(found) if found else ""


def find_programs(engine: str, given: str = "") -> dict:
    """The program the profile names, whether the system finds it, and the ones found where installers put them."""
    name = NAMES.get(engine, "")
    given = str(given or "").strip().strip('"')
    wanted = given or name
    found: list[str] = []
    on_path = shutil.which(name) if name else None
    for candidate in [resolve(wanted), real(on_path) if on_path else "", *map(str, install_places(engine))]:
        if candidate and Path(candidate).is_file() and os.path.normcase(candidate) not in {os.path.normcase(row) for row in found}:
            found.append(candidate)
    return {"program": wanted, "resolved": resolve(wanted), "found": found[:6]}


# -- Strata's own commands ------------------------------------------------------------------------------
def strata_program(given: str = "") -> str:
    """The Strata launcher to ask: the profile's own, else the one found. Only a program named
    strata is run here, whatever the page sends."""
    programs = find_programs("strata", given)
    program = next((path for path in [programs["resolved"], *programs["found"]] if path and Path(path).stem.lower() == "strata"), "")
    if not program:
        raise ValueError("Strata's program was not found: pick it in the Program field")
    return program


def strata_argv(program: str) -> list[str]:
    """Strata's launcher on Windows is a .cmd that hands its arguments to the Python beside it;
    asked directly, a path with % or ^ in it reaches Strata as it is instead of through cmd.exe."""
    path = Path(program)
    if WINDOWS and path.suffix.lower() in {".cmd", ".bat"}:
        root = path.parent.parent
        python, script = root / "python" / "python.exe", root / "strata.py"
        if python.is_file() and script.is_file():
            return [str(python), str(script)]
    return [program]


def run_json(argv: list[str], timeout: float = 90) -> dict:
    """A command's JSON answer, or {"ok": False, "error": ...}."""
    env = {key: value for key, value in os.environ.items() if key not in {"PYTHONHOME", "PYTHONPATH"}}
    env.update(PYTHONUTF8="1", PYTHONNOUSERSITE="1", PYTHONIOENCODING="utf-8", NO_COLOR="1")
    try:
        done = subprocess.run(argv, capture_output=True, timeout=timeout, env=env, stdin=subprocess.DEVNULL, **quiet())
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"[:300]}
    text = (done.stdout or b"").decode("utf-8", "replace").strip()
    start = text.find("{")
    try:
        data = json.loads(text[start:]) if start >= 0 else None
    except ValueError:
        data = None
    if not isinstance(data, dict):
        error = (done.stderr or b"").decode("utf-8", "replace").strip() or text
        return {"ok": False, "error": error[-300:] or f"exit code {done.returncode}"}
    return data


def error_of(data: dict) -> str:
    error = data.get("error")
    return str(error.get("message") if isinstance(error, dict) else error or "")[:400]


def strata_models(program: str) -> list[dict]:
    """The models Strata has set up on this computer with every file there."""
    data = run_json([*strata_argv(program), "models", "list", "--output", "json"], 60)
    if data.get("ok") is False:
        raise RuntimeError(error_of(data))
    return [{"value": str(row["id"]), "label": str(row.get("name") or row["id"])}
            for row in data.get("models") or [] if isinstance(row, dict) and row.get("id") and row.get("component_status") == "present"]


def strata_plan(program: str, *flags: str) -> dict:
    """What `strata launch` would start with these flags (it changes nothing): the model's family,
    build and title, and what it would download first."""
    data = run_json([*strata_argv(program), "launch", "--plan", *flags, "--output", "json", "--yes", "--no-tui"], 180)
    plan = data.get("plan") if isinstance(data.get("plan"), dict) else None
    model = (plan or {}).get("model") if isinstance((plan or {}).get("model"), dict) else {}
    if data.get("ok") is False or not plan or not model.get("family") or not model.get("model"):
        return {"ok": False, "error": error_of(data) or "Strata has no plan for this model"}
    download = plan.get("download") if isinstance(plan.get("download"), dict) else {}
    return {"ok": True, "family": str(model["family"]), "build": str(model["model"]), "title": str(model.get("title") or ""),
            "download_gb": round(float(download.get("gb") or 0), 1), "download": str(download.get("text") or "")[:300]}


def strata_resolve(program: str, path: str) -> dict:
    """Model files Strata may start, by Strata's own name for them (family and build): from its launch
    plan, or, for files the plan does not take as they are, from its scan, checked with a plan again."""
    path = str(path or "").strip().strip('"')
    if not path or not Path(path).exists():
        return {"ok": False, "error": "The model's files are not there"}
    plan = strata_plan(program, "--model-path", path)
    if plan["ok"]:
        return plan
    scan = run_json([*strata_argv(program), "scan", path, "--output", "json"], 180)
    use = scan.get("use") if isinstance(scan.get("use"), dict) else {}
    if use.get("family") and use.get("model"):
        checked = strata_plan(program, "--model-path", path, "--family", str(use["family"]), "--model", str(use["model"]))
        if checked["ok"]:
            return checked
    return {"ok": False, "error": plan["error"]}


def strata_pick(program: str, identifier: str) -> dict:
    """A model Strata set up, by its family and build, and the folder of its files when Strata needs
    to be told it (a model set up from one's own files); without it when Strata finds them itself."""
    data = run_json([*strata_argv(program), "models", "inspect", str(identifier), "--output", "json"], 60)
    if data.get("ok") is False:
        return {"ok": False, "error": error_of(data)}
    parts = {row.get("name"): row.get("path") for row in (data.get("components") or {}).get("components") or [] if isinstance(row, dict)}
    folders: list[str] = []
    # The model's own files: the ones Strata prepared from them sit in folders of its own.
    for name in ("ple-gguf", "vision/mmproj", "native", "mtp", "draft"):
        path = parts.get(name)
        if path and str(path).lower().endswith(".gguf"):
            folder = str(Path(path).parent)
            if folder not in folders and not {"prepared", "packs"} & {part.lower() for part in Path(folder).parts}:
                folders.append(folder)
    for folder in folders:
        # Its scan names the files quickest; a plan with the folder does when the scan cannot.
        scan = run_json([*strata_argv(program), "scan", folder, "--output", "json"], 180)
        use = scan.get("use") if isinstance(scan.get("use"), dict) else {}
        if use.get("family") and use.get("model"):
            family, build = str(use["family"]), str(use["model"])
        else:
            named = strata_plan(program, "--model-path", folder)
            if not named["ok"]:
                continue
            family, build = named["family"], named["build"]
        # Set up by Strata, the model usually starts by its name alone; when that would download
        # something first, Strata is told the folder of its files as well.
        alone = strata_plan(program, "--family", family, "--model", build)
        if alone["ok"] and not alone["download_gb"]:
            return {**alone, "folder": ""}
        with_folder = strata_plan(program, "--model-path", folder, "--family", family, "--model", build)
        if with_folder["ok"] and (not alone["ok"] or with_folder["download_gb"] <= alone["download_gb"]):
            return {**with_folder, "folder": folder}
        if alone["ok"]:
            return {**alone, "folder": ""}
    return {"ok": False, "error": "Strata did not name the files of this model"}


# -- Model files on disk --------------------------------------------------------------------------------
def hub_folders() -> list[Path]:
    """Hugging Face's cache of downloads (HF_HUB_CACHE, HF_HOME/hub, or the usual one)."""
    home = env_path("HF_HOME")
    return [path for path in (env_path("HF_HUB_CACHE"), home / "hub" if home else None, HOME / ".cache" / "huggingface" / "hub") if path]


def lmstudio_folders() -> list[Path]:
    places = [HOME / ".lmstudio" / "models", HOME / ".cache" / "lm-studio" / "models"]
    try:  # the models folder LM Studio was told to use instead
        settings = json.loads((HOME / ".lmstudio" / "settings.json").read_text(encoding="utf-8"))
        for key in ("downloadsFolder", "modelsFolder"):
            if isinstance(settings.get(key), str) and settings[key].strip():
                places.insert(0, Path(settings[key]))
    except (OSError, ValueError, AttributeError):
        pass
    return places


def llama_cache() -> Path:
    custom = env_path("LLAMA_CACHE")
    if custom:
        return custom
    if WINDOWS:
        return local_app_data() / "llama.cpp"
    return HOME / "Library" / "Caches" / "llama.cpp" if sys.platform == "darwin" else HOME / ".cache" / "llama.cpp"


def strata_data_folder() -> Path | None:
    """Where the Strata desktop app keeps the models it fetched (its settings name the folder)."""
    for settings in (local_app_data() / "Strata" / "app-settings.json", HOME / ".local" / "share" / "strata" / "app-settings.json"):
        try:
            folder = json.loads(settings.read_text(encoding="utf-8")).get("data_dir")
        except (OSError, ValueError, AttributeError):
            continue
        if isinstance(folder, str) and folder.strip():
            return Path(folder)
    return None


def where(folder: Path) -> str:
    """A model's place in words: Hugging Face's organisation/repository, else its folder's name."""
    repo = next((part for part in folder.parts if part.startswith("models--")), "")
    return "/".join(repo.split("--")[1:]) if repo else folder.name


def gguf_files(roots: list[Path], limit: int = LIMIT) -> list[dict]:
    """Model files (GGUF) under these folders: one row a model (the first part of a split one),
    with the vision part (mmproj) beside it when there is just one; the vision parts themselves
    are not rows."""
    rows, seen, visits = [], set(), 0
    for root in roots:
        try:
            root = root.resolve()
        except OSError:
            continue
        if not root.is_dir() or os.path.normcase(str(root)) in seen:
            continue
        seen.add(os.path.normcase(str(root)))
        depth = len(root.parts)
        for folder, dirs, files in os.walk(root, followlinks=False):
            visits += len(dirs) + len(files)
            if visits > VISITS or len(rows) >= limit:
                break
            here = Path(folder)
            if any(os.path.normcase(str(here)) == other for other in seen if other != os.path.normcase(str(root))):
                dirs[:] = []
                continue  # another start covers this folder
            dirs[:] = sorted(name for name in dirs if name.lower() not in SKIP and not name.startswith(".") and len(here.parts) - depth < DEPTH)
            ggufs = sorted(name for name in files if name.lower().endswith(".gguf"))
            vision = [name for name in ggufs if "mmproj" in name.lower()]
            for name in ggufs:
                shard = SHARD.search(name)
                if "mmproj" in name.lower() or (shard and shard.group(1) != "00001"):
                    continue
                path = here / name
                try:
                    if shard:
                        prefix = name[:shard.start()]
                        size = sum((here / other).stat().st_size for other in ggufs if other.startswith(prefix) and SHARD.search(other))
                    else:
                        size = path.stat().st_size
                except OSError:
                    continue
                if size < SMALL:
                    continue
                key = os.path.normcase(str(path))
                if any(row["key"] == key for row in rows):
                    continue
                rows.append({"key": key, "value": str(path), "label": name[:shard.start()] if shard else path.stem, "size": size,
                             "where": where(here), "vision": str(here / vision[0]) if len(vision) == 1 else ""})
    return [{key: value for key, value in row.items() if key != "key"} for row in rows[:limit]]


def ollama_models() -> list[dict]:
    """Ollama's models, from its manifests folder (no server needed): name:tag, size, pictures, cloud."""
    root = (env_path("OLLAMA_MODELS") or HOME / ".ollama" / "models") / "manifests"
    rows = []
    if not root.is_dir():
        return rows
    for manifest in root.glob("*/*/*/*"):
        if not manifest.is_file():
            continue
        host, space, model, tag = manifest.parts[-4:]
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        layers = [row for row in data.get("layers") or [] if isinstance(row, dict)]
        kinds = {str(row.get("mediaType", "")).rsplit(".", 1)[-1] for row in layers}
        name = f"{model}:{tag}" if (host, space) == ("registry.ollama.ai", "library") else f"{host}/{space}/{model}:{tag}"
        rows.append({"value": name, "label": name, "size": sum(int(row.get("size") or 0) for row in layers
                                                             if str(row.get("mediaType", "")).endswith(".model")),
                     # A model Ollama runs on its own servers has no weights here.
                     "cloud": "model" not in kinds, "sees": "projector" in kinds})
    rows.sort(key=lambda row: (row["cloud"], row["label"]))
    return rows[:LIMIT]


def lmstudio_models() -> list[dict]:
    """LM Studio's downloaded models, by their path in its models folder (publisher/model/file.gguf)."""
    for root in lmstudio_folders():
        try:
            base = root.resolve()
        except OSError:
            continue
        rows = []
        for row in gguf_files([root]):
            try:
                key = Path(row["value"]).relative_to(base).as_posix()
            except ValueError:
                continue
            rows.append({**row, "value": key, "label": key})
        if rows:
            return rows
    return []


def hub_models() -> list[dict]:
    """Models in Hugging Face's cache that vLLM serves by name (organisation/model, with a config.json)."""
    rows, seen = [], set()
    for root in hub_folders():
        if not root.is_dir():
            continue
        for repo in root.glob("models--*"):
            name = "/".join(repo.name.split("--")[1:])
            if name and name not in seen and any(snapshot.joinpath("config.json").exists() for snapshot in (repo / "snapshots").glob("*")):
                seen.add(name)
                rows.append({"value": name, "label": name})
    return sorted(rows, key=lambda row: row["label"].lower())[:LIMIT]


def model_roots(folders: list[str]) -> list[Path]:
    """Where model files are looked for: the folders the profiles use (with their neighbours), Strata's
    data folder, LM Studio's, llama.cpp's cache and Hugging Face's."""
    roots: list[Path] = []
    for folder in folders:
        text = str(folder or "").strip().strip('"')
        if not text:
            continue
        path = Path(text)
        if path.suffix.lower() == ".gguf":
            path = path.parent
        roots += [path.parent, path]  # the other models of the folder it came from
    strata = strata_data_folder()
    roots += ([strata] if strata else []) + lmstudio_folders() + [llama_cache()] + hub_folders()
    unique: list[Path] = []
    for path in roots:
        if os.path.normcase(str(path)) not in {os.path.normcase(str(row)) for row in unique}:
            unique.append(path)
    return unique


# -- One answer for the page -------------------------------------------------------------------------------
def catalog(engine: str, program: str = "", folders: list[str] | None = None, fresh: bool = False) -> dict:
    """The program the profile would run (and the others found), and the models the engine has here."""
    key = (engine, str(program or ""), tuple(folders or []))
    with _lock:
        kept = _cache.get(key)
        if kept and not fresh and time.time() - kept[0] < CACHE_SECONDS:
            return kept[1]
    programs = find_programs(engine, program)
    models, error = [], ""
    try:
        if engine == "strata":
            try:
                use = strata_program(program)
            except ValueError:
                use = ""
            models = strata_models(use) if use else []
        elif engine == "ollama":
            models = ollama_models()
        elif engine == "lmstudio":
            models = lmstudio_models()
        elif engine in {"llamacpp", "koboldcpp"}:
            models = gguf_files(model_roots(folders or []))
        elif engine == "vllm":
            models = hub_models()
    except Exception as exc:  # the list is a help: the form works without it
        error = str(exc)[:300] or type(exc).__name__
    result = {"engine": engine, **programs, "models": models, "error": error}
    with _lock:
        _cache[key] = (time.time(), result)
    return result
