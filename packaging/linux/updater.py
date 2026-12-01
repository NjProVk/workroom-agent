#!/usr/bin/env python3
"""Update an installed Workroom Agent from a new archive and keep every file you changed.

    ./update.sh                                         window with buttons
    ./update.sh --cli --old OLD.tar.gz --new NEW.tar.gz show the plan, ask, update
    ./update.sh --cli --new NEW.tar.gz --yes            the installation snapshot stands in for the old archive
    ./update.sh --cli --rollback                        undo the last update

A file is replaced only while it still matches the version you installed: the old archive, or the
snapshot install.sh saved in .agentsim/installed.json. Files you edited, deleted or added stay as they
are. Whatever gets replaced or removed is first copied to .update-backups/<time>/, next to a
journal.json that the rollback follows. Chats, notes and settings live in ~/.local/share/AgentSim and
are never touched. Only the window needs Qt; the CLI and --write-snapshot run on any Python 3.9+.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import threading
import zlib

TOP = "AgentSim"
MANIFEST = "MANIFEST.json"
SNAPSHOT = ".agentsim/installed.json"
BACKUPS = ".update-backups"
KEEP_BACKUPS = 3
CHUNK = 1 << 20
# install.sh writes this folder's paths into these files; they are compared and written the same way.
TEMPLATES = frozenset({"agent_sim/mcp_servers.json"})
# Never part of an update: environments, the updater's own state, imported chats, caches.
IGNORED_TOP = frozenset({".agentsim", BACKUPS, "data-import"})
IGNORED_PARTS = frozenset({".venv", "__pycache__"})
DEPS_FILES = frozenset({
    "agent_sim_gui/requirements.txt",
    "agent_sim_gui/requirements-engine.txt",
    "agent_sim/requirements.txt",
    "agent_sim/requirements-rag.txt",
    "agent_sim/mcp_tools/browser_tools/NewEngineBrowser/pyproject.toml",
    "agent_sim/mcp_tools/browser_tools/NewMCPBrowser/pyproject.toml",
    "agent_sim/mcp_tools/browser_tools/NewMCPBrowser/requirements.txt",
})
# easybrowser-render is installed from this source, so new source means a reinstall.
DEPS_PREFIXES = ("agent_sim/mcp_tools/browser_tools/NewEngineBrowser/src/",)
STAMP = re.compile(r"^\d{8}-\d{6}(-\d+)?$")
ROLLBACK_READY = frozenset({"done", "in_progress", "rollback_failed"})
KEPT_COPIES = ".after-update"

GROUPS = (
    ("update", "Будут обновлены"),
    ("add", "Новые файлы"),
    ("remove", "Удалены в новой версии"),
    ("modified", "Изменены тобой — не трогаю"),
    ("deleted", "Удалены тобой"),
    ("same", "Без изменений"),
)
GROUP_OF = {"update": "update", "add": "add", "remove": "remove", "conflict": "modified",
            "custom": "modified", "deleted": "deleted", "same": "same"}


class UpdateError(Exception):
    """A problem the person can act on; the message is shown as is."""


# ---------------------------------------------------------------- files and paths

def now():
    return datetime.datetime.now().isoformat(timespec="seconds")


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while chunk := handle.read(CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def managed(rel):
    """True for paths an update may change; everything else in the folder is yours."""
    parts = rel.split("/")
    return rel != MANIFEST and parts[0] not in IGNORED_TOP and not IGNORED_PARTS.intersection(parts)


def member_path(name):
    """'AgentSim/a/b' -> 'a/b'. None for members outside AgentSim/ or with unsafe parts."""
    parts = [part for part in name.replace("\\", "/").split("/") if part not in ("", ".")]
    if name.startswith("/") or len(parts) < 2 or parts[0] != TOP or ".." in parts:
        return None
    return "/".join(parts[1:])


def placeholders(root):
    """The values install.sh puts in place of {PYTHON} and {AGENT_SIM} for this folder.

    The python path starts with the engine path (agent_sim_gui begins with agent_sim), so it goes first
    when turning values back into placeholders."""
    quote = lambda value: json.dumps(value)[1:-1]  # noqa: E731 - same expression as install.sh
    root = Path(root)
    return (("{PYTHON}", quote(str(root / "agent_sim_gui" / ".venv" / "bin" / "python"))),
            ("{AGENT_SIM}", quote(str(root / "agent_sim"))))


def fill(data, root):
    """What install.sh makes of a template: placeholders replaced, read as text with universal newlines."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return data
    if not any(marker in text for marker, _ in placeholders(root)):
        return data
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    for marker, value in placeholders(root):
        text = text.replace(marker, value)
    return text.encode("utf-8")


def unfill(data, root):
    """The installed template with this folder's paths turned back into placeholders."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return data
    for marker, value in placeholders(root):
        text = text.replace(value, marker)
    return text.encode("utf-8")


def disk_state(root, rel):
    """Hashes the installed file counts as, or None when it is missing.

    A template counts as itself and as its placeholder form, so a file install.sh filled in still
    matches the archive. Anything that is not a regular file matches nothing."""
    path = Path(root) / rel
    if not path.exists() and not path.is_symlink():
        return None
    if not path.is_file():
        return set()
    if rel in TEMPLATES:
        data = path.read_bytes()
        return {sha256_bytes(data), sha256_bytes(unfill(data, root))}
    return {sha256_file(path)}


def check_installation(root):
    if not (Path(root) / "agent_sim_gui" / "main.py").is_file():
        raise UpdateError(f"В папке {root} нет установленного Workroom Agent (не найден agent_sim_gui/main.py).")


def version_key(version, built=""):
    return tuple(int(part) for part in re.findall(r"\d+", version or "")[:4]), built or ""


def deps_changed(paths):
    return sorted(path for path in paths if path in DEPS_FILES or path.startswith(DEPS_PREFIXES))


# ---------------------------------------------------------------- archives and snapshots

@dataclass(frozen=True)
class Entry:
    sha256: str
    size: int
    executable: bool = False

    def json(self):
        data = {"sha256": self.sha256, "size": self.size}
        if self.executable:
            data["x"] = True
        return data


@dataclass
class Source:
    """One version of the program: an archive, or the snapshot of what was installed."""
    kind: str
    path: Path
    files: dict
    version: str = ""
    built: str = ""
    archive: str = ""
    manifest: dict | None = None

    def label(self):
        what = f"версия {self.version or '?'}" + (f" от {self.built[:10]}" if self.built else "")
        if self.kind == "archive":
            return f"архив {self.path.name} ({what})"
        when = (self.manifest or {}).get("installed_at", "")[:10]
        return f"снимок установки ({what}" + (f", записан {when})" if when else ")")

    def key(self):
        return version_key(self.version, self.built)


def read_archive(path, progress=None):
    """Hash every member of an Workroom Agent archive in one streaming pass.

    MANIFEST.json, when the archive has one, must agree with the members; older archives without
    it work the same way, just without that check."""
    path = Path(path).expanduser()
    if not path.is_file():
        raise UpdateError(f"Архив не найден: {path}")
    if progress:
        progress(f"Читаю {path.name}…")
    files, manifest, pyproject = {}, None, b""
    try:
        with tarfile.open(path, "r:*") as tar:
            for member in tar:
                rel = member_path(member.name)
                if rel is None or not member.isfile():
                    continue
                keep = rel in (MANIFEST, "agent_sim_gui/pyproject.toml")
                digest, chunks = hashlib.sha256(), []
                handle = tar.extractfile(member)
                while chunk := handle.read(CHUNK):
                    digest.update(chunk)
                    if keep:
                        chunks.append(chunk)
                if rel == MANIFEST:
                    manifest = json.loads(b"".join(chunks).decode("utf-8"))
                    continue
                if rel == "agent_sim_gui/pyproject.toml":
                    pyproject = b"".join(chunks)
                files[rel] = Entry(digest.hexdigest(), member.size, bool(member.mode & 0o111) or rel.endswith(".sh"))
    except (tarfile.TarError, OSError, EOFError, zlib.error, ValueError) as exc:
        raise UpdateError(f"Не читается архив {path.name}: {exc}") from exc
    if "agent_sim_gui/main.py" not in files:
        raise UpdateError(f"{path.name} — не архив Workroom Agent: в нём нет {TOP}/agent_sim_gui/main.py.")
    if manifest is not None:
        listed = manifest.get("files", {})
        broken = sorted(rel for rel in set(listed) | set(files)
                        if rel not in listed or rel not in files or listed[rel].get("sha256") != files[rel].sha256)
        if broken:
            raise UpdateError(f"Архив {path.name} повреждён: {len(broken)} файлов не совпадают с MANIFEST.json, "
                              f"например {broken[0]}.")
    match = re.search(rb'^version\s*=\s*"([^"]+)"', pyproject, re.MULTILINE)
    date = re.search(r"-linux-(\d{4})(\d{2})(\d{2})", path.name)
    version = (manifest or {}).get("version") or (match.group(1).decode() if match else "")
    built = (manifest or {}).get("built") or ("-".join(date.groups()) if date else "")
    return Source("archive", path, files, version, built, (manifest or {}).get("archive") or path.name, manifest)


def read_snapshot(root):
    path = Path(root) / SNAPSHOT
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        files = {rel: Entry(value["sha256"], int(value.get("size", 0)), bool(value.get("x")))
                 for rel, value in data["files"].items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise UpdateError(f"Снимок установки {path} не читается: {exc}") from exc
    return Source("snapshot", path, files, data.get("version", ""), data.get("built", ""), data.get("archive", ""), data)


def snapshot_or_none(root):
    try:
        return read_snapshot(root) if (Path(root) / SNAPSHOT).is_file() else None
    except UpdateError:
        return None


def resolve_base(root, old=None, progress=None):
    """The version the installed files are compared with: the old archive, else the snapshot."""
    if old:
        return read_archive(old, progress)
    if (Path(root) / SNAPSHOT).is_file():
        return read_snapshot(root)
    raise UpdateError("Укажи установленный (старый) архив: снимка установки в этой папке нет. "
                      "Его сохраняет install.sh, начиная с версии, где появилось обновление.")


def manifest_data(source):
    """What MANIFEST.json and the snapshot record about a version."""
    data = {key: value for key, value in (source.manifest or {}).items()
            if key not in ("files", "installed_at", "source")}
    data.setdefault("format", 1)
    data.setdefault("app", "Agent Sim")
    data.update(version=source.version, built=source.built, archive=source.archive or source.path.name)
    data["files"] = {rel: entry.json() for rel, entry in sorted(source.files.items())}
    return data


def write_snapshot(root, log=print):
    """Called by install.sh: remember what the archive put here, so later updates need no old archive.

    MANIFEST.json is copied when present. Without it the unpacked files are hashed, with this folder's
    paths turned back into placeholders, which is how the archive holds them."""
    root = Path(root).resolve()
    check_installation(root)
    target = root / SNAPSHOT
    current = snapshot_or_none(root)
    same = lambda a, b: all(a.get(key) == b.get(key) for key in ("version", "built", "archive"))  # noqa: E731
    if (root / MANIFEST).is_file():
        data = json.loads((root / MANIFEST).read_text(encoding="utf-8"))
        if current is not None and same(current.manifest, data):
            log(f"Снимок установки уже есть: {target}")
            return target
        data.update(installed_at=now(), source="manifest")
    elif current is not None:
        log(f"Снимок установки уже есть: {target}")
        return target
    else:
        files = {}
        for base, dirs, names in os.walk(root):
            here = Path(base)
            dirs[:] = sorted(name for name in dirs if managed((here / name).relative_to(root).as_posix()))
            for name in sorted(names):
                path = here / name
                rel = path.relative_to(root).as_posix()
                if not managed(rel) or not path.is_file():
                    continue
                if rel in TEMPLATES:
                    content = unfill(path.read_bytes(), root)
                    entry = Entry(sha256_bytes(content), len(content))
                else:
                    entry = Entry(sha256_file(path), path.stat().st_size,
                                  rel.endswith(".sh") or bool(path.stat().st_mode & 0o111))
                files[rel] = entry.json()
        pyproject = (root / "agent_sim_gui" / "pyproject.toml").read_text(encoding="utf-8", errors="replace")
        match = re.search(r'^version\s*=\s*"([^"]+)"', pyproject, re.MULTILINE)
        data = {"format": 1, "app": "Agent Sim", "version": match.group(1) if match else "", "built": "",
                "archive": "", "files": files, "installed_at": now(), "source": "disk"}
    write_atomic(target, [json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8") + b"\n"], 0o644)
    log(f"Снимок установки сохранён: {target} ({len(data.get('files', {}))} файлов)")
    return target


# ---------------------------------------------------------------- the plan

@dataclass
class Item:
    path: str
    kind: str
    base: Entry | None
    new: Entry | None
    note: str = ""

    @property
    def group(self):
        return GROUP_OF[self.kind]

    @property
    def can_overwrite(self):
        return self.kind in ("conflict", "custom")


@dataclass
class Plan:
    root: Path
    base: Source
    new: Source
    items: list
    warnings: list = field(default_factory=list)

    def group(self, name):
        return [item for item in self.items if item.group == name]

    def counts(self):
        return {name: len(self.group(name)) for name, _ in GROUPS}

    @property
    def newer(self):
        return self.new.key() > self.base.key()


def decide(rel, base, new, disk):
    """One row of the decision table. disk is None (missing) or the hashes the file counts as."""
    if disk is None:
        if base is None:
            return Item(rel, "add", base, new, "будет добавлен")
        if new is None:
            return Item(rel, "same", base, new, "нет ни у тебя, ни в новой версии")
        changed = "; в новой версии он изменился" if new.sha256 != base.sha256 else ""
        return Item(rel, "deleted", base, new, f"не восстанавливаю{changed}")
    if new is not None and new.sha256 in disk:
        return Item(rel, "same", base, new)
    if base is not None and base.sha256 in disk:
        if new is None:
            return Item(rel, "remove", base, new, "будет удалён (копия — в резервной копии)")
        return Item(rel, "update", base, new, "будет заменён новой версией")
    if base is None:
        return Item(rel, "conflict", base, new, "в новой версии появился файл с тем же именем")
    if new is None:
        return Item(rel, "conflict", base, new, "в новой версии этого файла нет")
    if new.sha256 == base.sha256:
        return Item(rel, "custom", base, new, "в новой версии не менялся")
    return Item(rel, "conflict", base, new, "изменён и тобой, и в новой версии")


def make_plan(root, base, new, progress=None):
    root = Path(root).expanduser().resolve()
    check_installation(root)
    paths = sorted(rel for rel in set(base.files) | set(new.files) if managed(rel))
    items = []
    for index, rel in enumerate(paths):
        if progress and index % 250 == 0:
            progress(f"Сверяю файлы на диске: {index} из {len(paths)}")
        items.append(decide(rel, base.files.get(rel), new.files.get(rel), disk_state(root, rel)))
    plan = Plan(root, base, new, items)
    if not plan.newer:
        plan.warnings.append(f"Новый архив не новее установленного: {base.label()} → {new.label()}. "
                             "Обновить всё равно можно.")
    snapshot = snapshot_or_none(root) if base.kind == "archive" else None
    if snapshot is not None:
        differ = [rel for rel in set(snapshot.files) | set(base.files) if managed(rel)
                  and (snapshot.files.get(rel) or Entry("", 0)).sha256 != (base.files.get(rel) or Entry("", 0)).sha256]
        if differ:
            plan.warnings.append(f"Старый архив не совпадает со снимком установки ({snapshot.label()}) "
                                 f"в {len(differ)} файлах — возможно, указан не тот архив. Сравниваю с указанным архивом.")
    modified = len(plan.group("modified"))
    if base.kind == "archive" and modified > max(25, len(items) // 4):
        plan.warnings.append(f"Изменёнными считаются {modified} файлов — похоже, указан не тот старый архив.")
    return plan


@dataclass
class Options:
    overwrite: set = field(default_factory=set)
    save_new: bool = False
    restore_deleted: bool = False


def actions(plan, options):
    """(writes, removes, sidecars): writes maps an installed path to the archive member written there."""
    writes, removes, sidecars = {}, [], {}
    known = set(plan.base.files) | set(plan.new.files)
    for item in plan.items:
        forced = item.can_overwrite and item.path in options.overwrite
        if item.kind in ("update", "add") or (forced and item.new is not None) or (
                item.kind == "deleted" and options.restore_deleted):
            writes[item.path] = item.path
        elif item.kind == "remove" or (forced and item.new is None):
            removes.append(item.path)
        elif item.kind == "conflict" and options.save_new and item.new is not None and item.path + ".new" not in known:
            sidecars[item.path + ".new"] = item.path
    return writes, removes, sidecars


# ---------------------------------------------------------------- writing, the journal, rollback

def write_atomic(target, chunks, mode, expected=None):
    """Write next to the target and swap it in, so a crash leaves the old file or the new one."""
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".update-tmp", dir=target.parent)
    digest = hashlib.sha256()
    try:
        with os.fdopen(handle, "wb") as out:
            for chunk in chunks:
                digest.update(chunk)
                out.write(chunk)
        if expected is not None and digest.hexdigest() != expected:
            raise UpdateError(f"{target.name}: содержимое не совпало с ожидаемым — архив изменился или повреждён.")
        os.chmod(temporary, mode)
        os.replace(temporary, target)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
    return digest.hexdigest()


def read_chunks(handle):
    while chunk := handle.read(CHUNK):
        yield chunk


def file_mode(path, executable):
    if executable:
        return 0o755
    try:
        return stat.S_IMODE(path.stat().st_mode)
    except OSError:
        return 0o644


def restore_file(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(source, "rb") as handle:
        write_atomic(target, read_chunks(handle), stat.S_IMODE(source.stat().st_mode))


class Journal:
    """The backup folder of one update: copies of what was replaced or removed, and the record of it.

    journal.log gets a line before every change, so even a killed update can be undone; journal.json
    holds the summary and is complete once the update has finished."""

    def __init__(self, root, plan):
        self.root = root
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        folder, number = root / BACKUPS / stamp, 2
        while folder.exists():
            folder, number = root / BACKUPS / f"{stamp}-{number}", number + 1
        folder.mkdir(parents=True)
        self.folder = folder
        self.data = {"format": 1, "status": "in_progress", "started": now(), "root": str(root),
                     "from": {"version": plan.base.version, "built": plan.base.built, "source": plan.base.label()},
                     "to": {"version": plan.new.version, "built": plan.new.built, "archive": plan.new.path.name},
                     "replaced": [], "added": [], "removed": [], "dirs": [], "written": {}}
        self.handle = open(folder / "journal.log", "a", encoding="utf-8")
        self.save()

    def note(self, op, rel, sha256=None):
        self.handle.write(json.dumps({"op": op, "path": rel, "sha256": sha256}, ensure_ascii=False) + "\n")
        self.handle.flush()
        if op == "written":
            self.data["written"][rel] = sha256
        else:
            self.data[op].append(rel)

    def save(self):
        write_atomic(self.folder / "journal.json",
                     [json.dumps(self.data, ensure_ascii=False, indent=1).encode("utf-8") + b"\n"], 0o644)

    def finish(self, status, error=None):
        self.data["status"] = status
        self.data["finished"] = now()
        if error:
            self.data["error"] = error
        if not self.handle.closed:
            self.handle.close()
        self.save()

    def backup(self, rel):
        copy = self.folder / rel
        copy.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(self.root / rel, copy)

    def prepare(self, rel):
        """Back up the file about to change, or note the folders a new file needs."""
        path = self.root / rel
        if path.is_file():
            self.backup(rel)
            self.note("replaced", rel)
            return
        if path.exists():
            raise UpdateError(f"На месте файла {rel} лежит папка.")
        missing = []
        parent = path.parent
        while parent != self.root and not parent.exists():
            missing.append(parent)
            parent = parent.parent
        for folder in reversed(missing):
            self.note("dirs", folder.relative_to(self.root).as_posix())
            folder.mkdir()
        self.note("added", rel)

    def write(self, rel, handle, entry, template):
        path = self.root / rel
        self.prepare(rel)
        mode = file_mode(path, entry.executable)
        if template:
            data = handle.read()
            if sha256_bytes(data) != entry.sha256:
                raise UpdateError(f"{rel}: содержимое не совпало с ожидаемым — архив изменился или повреждён.")
            written = write_atomic(path, [fill(data, self.root)], mode)
        else:
            written = write_atomic(path, read_chunks(handle), mode, expected=entry.sha256)
        self.note("written", rel, written)

    def write_bytes(self, rel, data):
        self.prepare(rel)
        self.note("written", rel, write_atomic(self.root / rel, [data], 0o644))

    def remove(self, rel):
        path = self.root / rel
        self.backup(rel)
        self.note("removed", rel)
        path.unlink()
        parent = path.parent
        while parent != self.root:
            try:
                parent.rmdir()
            except OSError:
                break
            parent = parent.parent


@dataclass
class Result:
    backup: Path
    replaced: list
    added: list
    removed: list
    kept: list
    skipped: list
    deps: list


def apply(plan, options=None, log=print):
    """Carry out the plan. On any error everything done so far is put back before the error is raised."""
    options = options or Options()
    root = plan.root
    writes, removes, sidecars = actions(plan, options)
    kinds = {item.path: item.kind for item in plan.items}
    journal = Journal(root, plan)
    log(f"Резервная копия: {journal.folder}")
    skipped = []

    def still_valid(rel):
        """A file is changed only while it is as the check saw it; edits made since then win."""
        kind = kinds.get(rel)
        if kind in ("update", "remove"):
            return plan.base.files[rel].sha256 in (disk_state(root, rel) or set())
        if kind == "add":
            return disk_state(root, rel) is None
        return True

    try:
        for rel in removes:
            if not still_valid(rel):
                skipped.append(rel)
                log(f"пропущен, изменился после проверки: {rel}")
                continue
            journal.remove(rel)
            log(f"удалён: {rel}")
        targets = {}
        for target, source in list(writes.items()) + list(sidecars.items()):
            targets.setdefault(source, []).append(target)
        pending = sum(len(value) for value in targets.values())
        if pending:
            with tarfile.open(plan.new.path, "r:*") as tar:
                for member in tar:
                    rel = member_path(member.name)
                    if rel not in targets or not member.isfile():
                        continue
                    for target in targets.pop(rel):
                        if not still_valid(target):
                            skipped.append(target)
                            log(f"пропущен, изменился после проверки: {target}")
                            continue
                        existed = (root / target).is_file()
                        journal.write(target, tar.extractfile(member), plan.new.files[rel], rel in TEMPLATES)
                        log(f"{'обновлён' if existed else 'добавлен'}: {target}")
                    if not targets:
                        break
        if targets:
            raise UpdateError(f"В новом архиве не хватает файлов: {', '.join(sorted(targets)[:5])}")
        manifest = manifest_data(plan.new)
        journal.write_bytes(MANIFEST, json.dumps(manifest, ensure_ascii=False, indent=1).encode("utf-8") + b"\n")
        manifest.update(installed_at=now(), source="update")
        journal.write_bytes(SNAPSHOT, json.dumps(manifest, ensure_ascii=False, indent=1).encode("utf-8") + b"\n")
        journal.finish("done")
    except BaseException as exc:
        log(f"Ошибка: {exc}. Возвращаю всё как было…")
        if not journal.handle.closed:
            journal.handle.close()
        try:
            undo(root, journal.folder, journal.data, log)
        except Exception as undo_error:
            journal.finish("rollback_failed", f"{exc}; откат: {undo_error}")
            raise UpdateError(f"Обновление прервано ({exc}), и вернуть всё автоматически не удалось ({undo_error}). "
                              "Нажми «Откатить последнее обновление».") from exc
        journal.finish("rolled_back", str(exc))
        raise
    prune_backups(root)
    data = journal.data
    user = {rel for rel in data["replaced"] + data["added"] + data["removed"]} - {MANIFEST, SNAPSHOT}
    kept = [item.path for item in plan.items if item.group == "modified" and item.path not in options.overwrite]
    return Result(journal.folder, [rel for rel in data["replaced"] if rel in user], [rel for rel in data["added"] if rel in user],
                  list(data["removed"]), kept, skipped, deps_changed(user))


def backups(root):
    """Backup folders, newest first."""
    folder = Path(root) / BACKUPS
    if not folder.is_dir():
        return []
    return sorted((path for path in folder.iterdir() if path.is_dir() and STAMP.match(path.name)),
                  key=lambda path: path.name, reverse=True)


def prune_backups(root, keep=KEEP_BACKUPS):
    for folder in backups(root)[keep:]:
        shutil.rmtree(folder, ignore_errors=True)


def load_journal(folder):
    data = json.loads((Path(folder) / "journal.json").read_text(encoding="utf-8"))
    log = Path(folder) / "journal.log"
    if data.get("status") == "in_progress" and log.is_file():
        # Interrupted: only the log knows what was done.
        for key in ("replaced", "added", "removed", "dirs"):
            data[key] = []
        data["written"] = {}
        for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if record.get("op") == "written":
                data["written"][record["path"]] = record.get("sha256")
            elif record.get("op") in ("replaced", "added", "removed", "dirs") and record["path"] not in data[record["op"]]:
                data[record["op"]].append(record["path"])
    return data


def last_update(root):
    """(folder, journal) of the newest update that can still be undone, or None."""
    for folder in backups(root):
        try:
            data = load_journal(folder)
        except (OSError, ValueError):
            continue
        if data.get("status") in ROLLBACK_READY:
            return folder, data
    return None


def describe_update(data):
    started = data.get("started", "")[:16].replace("T", " ")
    source, target = data.get("from", {}), data.get("to", {})
    return (f"от {started}: {source.get('version') or '?'} → {target.get('version') or '?'}"
            + (f" ({target['archive']})" if target.get("archive") else ""))


@dataclass
class RollbackResult:
    backup: Path
    restored: list
    deleted: list
    saved: list
    deps: list


def undo(root, folder, data, log=print):
    """Put back what the journal says was changed. Files edited after the update are kept aside first."""
    root, folder = Path(root), Path(folder)
    written = data.get("written", {})
    restored, deleted, saved, errors = [], [], [], []

    def keep_aside(rel, *unchanged):
        path = root / rel
        if not path.is_file() or sha256_file(path) in {sha for sha in unchanged if sha}:
            return
        copy = folder / KEPT_COPIES / rel
        copy.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, copy)
        saved.append(rel)
        log(f"твоя правка после обновления сохранена: {copy}")

    for rel in reversed(data.get("added", [])):
        path = root / rel
        try:
            if path.is_file() or path.is_symlink():
                if written.get(rel):
                    keep_aside(rel, written[rel])
                path.unlink()
                deleted.append(rel)
                log(f"убран добавленный: {rel}")
        except OSError as exc:
            errors.append(f"{rel}: {exc}")
    for rel in reversed(data.get("dirs", [])):
        try:
            (root / rel).rmdir()
        except OSError:
            pass
    for rel in data.get("replaced", []) + data.get("removed", []):
        copy = folder / rel
        try:
            if not copy.is_file():
                raise OSError("нет копии в резервной папке")
            keep_aside(rel, written.get(rel), sha256_file(copy))
            restore_file(copy, root / rel)
            restored.append(rel)
            log(f"возвращён: {rel}")
        except OSError as exc:
            errors.append(f"{rel}: {exc}")
    if errors:
        raise UpdateError("Не удалось вернуть: " + "; ".join(errors[:5]))
    return restored, deleted, saved


def rollback(root, log=print, folder=None):
    root = Path(root).expanduser().resolve()
    found = (Path(folder), load_journal(folder)) if folder else last_update(root)
    if not found:
        raise UpdateError("Откатывать нечего: резервных копий обновлений нет.")
    folder, data = found
    log(f"Откатываю обновление {describe_update(data)}")
    try:
        restored, deleted, saved = undo(root, folder, data, log)
    except UpdateError as exc:
        data["status"], data["error"] = "rollback_failed", str(exc)
        write_atomic(folder / "journal.json", [json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8")], 0o644)
        raise
    data["status"], data["rolled_back"] = "rolled_back", now()
    write_atomic(folder / "journal.json", [json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8") + b"\n"], 0o644)
    user = set(restored + deleted) - {MANIFEST, SNAPSHOT}
    return RollbackResult(folder, restored, deleted, saved, deps_changed(user))


# ---------------------------------------------------------------- the running app, dependencies, menu

def data_dir():
    """Where Workroom Agent keeps chats and settings (Qt's AppLocalDataLocation on Linux)."""
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "AgentSim" / "Agent Sim"


def _ancestors():
    found, pid = set(), os.getppid()
    while pid > 1 and pid not in found:
        found.add(pid)
        try:
            pid = int(Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            break
    return found


def running_copies(root):
    """Processes of this installation: the app (main.py) and anything started with its programs."""
    proc = Path("/proc")
    if not proc.is_dir():
        return []
    root = str(Path(root).resolve())
    gui = os.path.join(root, "agent_sim_gui")
    skip = {os.getpid()} | _ancestors()
    found = []
    for entry in proc.iterdir():
        if not entry.name.isdigit() or int(entry.name) in skip:
            continue
        try:
            args = [os.fsdecode(part) for part in (entry / "cmdline").read_bytes().split(b"\0") if part]
            cwd = os.readlink(entry / "cwd") if args else ""
        except OSError:
            continue
        if not args:
            continue
        program = os.path.normpath(args[0])
        if (os.path.isabs(program) and program.startswith(root + os.sep)) or (
                any(Path(arg).name == "main.py" for arg in args[1:3]) and cwd == gui):
            found.append(f"{entry.name}: {' '.join(args)[:160]}")
    return found


class AppLock:
    """Holds the app's own lock file during an update, so Workroom Agent cannot start halfway through."""

    def __init__(self, path=None):
        self.path = Path(path) if path else data_dir() / "desktop.lock"
        self.lock = None

    def acquire(self):
        """False when Workroom Agent holds the lock, that is, it is open."""
        try:
            from PySide6.QtCore import QLockFile
        except ImportError:
            return True
        if not self.path.parent.is_dir():
            return True
        lock = QLockFile(str(self.path))
        if lock.tryLock(0):
            self.lock = lock
            return True
        return lock.error() != QLockFile.LockError.LockFailedError

    def release(self):
        if self.lock is not None:
            self.lock.unlock()
            self.lock = None


def deps_command(root):
    """install.sh --deps-only when the installed install.sh knows it, otherwise plain pip."""
    root = Path(root)
    script = root / "install.sh"
    if script.is_file() and b"--deps-only" in script.read_bytes():
        return ["bash", str(script), "--deps-only"]
    gui = root / "agent_sim_gui"
    return [str(gui / ".venv" / "bin" / "python"), "-m", "pip", "install",
            "-r", str(gui / "requirements.txt"), "-r", str(gui / "requirements-engine.txt")]


def refresh_menu(root, log=print):
    """Let install.sh rewrite the menu entries, so an update brings the update entry too."""
    script = Path(root) / "install.sh"
    if not sys.platform.startswith("linux") or not script.is_file() or b"--menu-only" not in script.read_bytes():
        return
    try:
        subprocess.run(["bash", str(script), "--menu-only"], check=True, capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as exc:
        log(f"Пункты меню не обновились: {exc}")


def archive_candidates(root):
    """AgentSim-*-linux-*.tar.gz in the usual places, newest version first."""
    home = Path.home()
    places = [Path(root).parent, home / "Downloads", home / "Загрузки", home / "Desktop", home / "Рабочий стол", home]
    found = {}
    for place in places:
        try:
            for path in place.glob("AgentSim-*-linux-*.tar.gz"):
                found.setdefault(path.name, path)
        except OSError:
            continue

    def key(path):
        match = re.match(r"AgentSim-(.+)-linux-(\d{8})", path.name)
        return version_key(match.group(1), match.group(2)) if match else ((), "")

    return sorted(found.values(), key=key, reverse=True)


def guess_archives(root):
    """Pre-fill for the window: the archive the snapshot names, and the newest other one."""
    snapshot = snapshot_or_none(root)
    candidates = archive_candidates(root)
    old = next((path for path in candidates if snapshot and path.name == snapshot.archive), None)
    installed = snapshot.archive if snapshot else ""
    new = next((path for path in candidates if path.name != installed), None)
    return old, new


# ---------------------------------------------------------------- terminal

def plan_text(plan, list_same=False):
    lines = [f"Папка: {plan.root}", f"Установлено: {plan.base.label()}", f"Новая версия: {plan.new.label()}"]
    lines += [f"! {warning}" for warning in plan.warnings]
    for name, title in GROUPS:
        items = plan.group(name)
        lines.append(f"{title}: {len(items)}")
        if name != "same" or list_same:
            for item in items:
                lines.append(f"  {item.path}" + (f" — {item.note}" if name in ("modified", "deleted") else ""))
    return "\n".join(lines)


def confirm(args, question):
    if args.yes:
        return True
    try:
        return input(f"{question} [y/N] ").strip().lower() in ("y", "yes", "д", "да")
    except EOFError:
        return False


def claim(root):
    """The lock, or None with the reason printed, when Workroom Agent is running."""
    running = running_copies(root)
    lock = AppLock()
    if running or not lock.acquire():
        lock.release()
        print("Workroom Agent запущен: закрой его и повтори.", file=sys.stderr)
        for line in running[:10]:
            print(f"  {line}", file=sys.stderr)
        return None
    return lock


def run_deps(root, args, paths):
    if not paths:
        return 0
    print("Изменились зависимости: " + ", ".join(paths))
    if args.no_deps:
        print("Обновление зависимостей пропущено (--no-deps). Позже: ./install.sh --deps-only")
        return 0
    command = deps_command(root)
    print("$ " + " ".join(command), flush=True)  # before pip's own output, also when piped to a file
    code = subprocess.call(command)
    print("Зависимости обновлены." if code == 0 else f"Обновление зависимостей завершилось с кодом {code}.")
    return code


def cli(args):
    root = args.root.expanduser().resolve()
    try:
        if args.rollback:
            found = last_update(root)
            if not found:
                print("Откатывать нечего: резервных копий обновлений нет.")
                return 1
            print(f"Последнее обновление {describe_update(found[1])}, копия в {found[0]}")
            if not confirm(args, "Откатить его?"):
                return 2
            lock = claim(root)
            if lock is None:
                return 3
            try:
                result = rollback(root, folder=found[0])
            finally:
                lock.release()
            print(f"Откат готов: возвращено {len(result.restored)}, убрано {len(result.deleted)}.")
            run_deps(root, args, result.deps)
            return 0
        if not args.new:
            print("Укажи новый архив: --new AgentSim-….tar.gz", file=sys.stderr)
            return 1
        base = resolve_base(root, args.old)
        plan = make_plan(root, base, read_archive(args.new))
        print(plan_text(plan, args.list_same))
        allowed = {item.path for item in plan.items if item.can_overwrite}
        for path in sorted(set(args.overwrite) - allowed):
            print(f"! --overwrite {path}: это не изменённый тобой файл, пропускаю")
        options = Options(set(args.overwrite) & allowed, args.save_new, args.restore_deleted)
        writes, removes, sidecars = actions(plan, options)
        print(f"Итого: запишу {len(writes) + len(sidecars)}, удалю {len(removes)}, "
              f"твоих изменений оставлю {len(plan.group('modified')) - len(options.overwrite)}.")
        if not confirm(args, "Обновить?"):
            return 2
        lock = claim(root)
        if lock is None:
            return 3
        try:
            result = apply(plan, options)
        finally:
            lock.release()
        refresh_menu(root)
        print(f"Готово: обновлено {len(result.replaced)}, добавлено {len(result.added)}, удалено {len(result.removed)}, "
              f"оставлено твоих {len(result.kept)}. Резервная копия: {result.backup}")
        run_deps(root, args, result.deps)
        return 0
    except UpdateError as exc:
        print(f"Ошибка: {exc}", file=sys.stderr)
        return 1


# ---------------------------------------------------------------- window

_WINDOW = None


def window_class():
    global _WINDOW
    if _WINDOW is None:
        _WINDOW = _define_window()
    return _WINDOW


def create_window(root, old=None, new=None):
    return window_class()(root, old, new)


def _define_window():
    from PySide6.QtCore import QObject, QProcess, Qt, Signal
    from PySide6.QtGui import QFont, QFontDatabase
    from PySide6.QtWidgets import (QCheckBox, QFileDialog, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                                   QMessageBox, QPlainTextEdit, QPushButton, QSplitter, QTreeWidget, QTreeWidgetItem,
                                   QVBoxLayout, QWidget)

    class Relay(QObject):
        message = Signal(str)
        status = Signal(str)
        finished = Signal(str, object, object)

    class UpdaterWindow(QWidget):
        def __init__(self, root, old=None, new=None):
            super().__init__()
            self.setWindowTitle("Workroom Agent — обновление")
            self.resize(1000, 760)
            self.plan = None
            self.lock = None
            self.process = None
            self.thread = None
            self.conflicts = {}
            self.relay = Relay(self)
            self.relay.message.connect(self.say)
            self.relay.status.connect(self.set_status)
            self.relay.finished.connect(self.finished)

            self.root_edit = QLineEdit(str(root))
            self.old_edit = QLineEdit(str(old) if old else "")
            self.new_edit = QLineEdit(str(new) if new else "")
            self.old_edit.setPlaceholderText("AgentSim-…-linux-….tar.gz, из которого ставил")
            self.new_edit.setPlaceholderText("AgentSim-…-linux-….tar.gz, на который обновляюсь")
            self.old_hint = QLabel()
            self.old_hint.setWordWrap(True)
            grid = QGridLayout()
            rows = (("Установленная папка", self.root_edit, self.pick_root),
                    ("Установленный (старый) архив", self.old_edit, self.pick_old),
                    ("Новый архив", self.new_edit, self.pick_new))
            for row, (label, edit, pick) in enumerate(rows):
                button = QPushButton("Выбрать…")
                button.clicked.connect(pick)
                line = (0, 1, 3)[row]  # the hint about the snapshot sits under the old archive
                grid.addWidget(QLabel(label), line, 0)
                grid.addWidget(edit, line, 1)
                grid.addWidget(button, line, 2)
            grid.addWidget(self.old_hint, 2, 1, 1, 2)
            grid.setColumnStretch(1, 1)

            self.save_new = QCheckBox("Сохранить новые версии изменённых тобой файлов рядом, как .new")
            self.restore = QCheckBox("Восстановить файлы, которые ты удалил")
            self.deps = QCheckBox("Обновить зависимости (pip), если изменились requirements")
            self.deps.setChecked(True)
            self.check_button = QPushButton("Проверить")
            self.update_button = QPushButton("Обновить")
            self.rollback_button = QPushButton("Откатить последнее обновление")
            self.update_button.setEnabled(False)
            self.check_button.clicked.connect(self.check)
            self.update_button.clicked.connect(self.start_update)
            self.rollback_button.clicked.connect(self.start_rollback)
            buttons = QHBoxLayout()
            for button in (self.check_button, self.update_button):
                buttons.addWidget(button)
            buttons.addStretch(1)
            buttons.addWidget(self.rollback_button)

            self.summary = QLabel("Укажи новый архив и нажми «Проверить».")
            self.summary.setWordWrap(True)
            self.tree = QTreeWidget()
            self.tree.setHeaderLabels(["Файл", "Что будет", "Всё равно перезаписать"])
            self.tree.setColumnWidth(0, 440)
            header = self.tree.header()
            header.setStretchLastSection(False)
            header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
            header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
            self.log = QPlainTextEdit()
            self.log.setReadOnly(True)
            self.log.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
            splitter = QSplitter(Qt.Orientation.Vertical)
            splitter.addWidget(self.tree)
            splitter.addWidget(self.log)
            splitter.setSizes([480, 200])

            layout = QVBoxLayout(self)
            layout.addLayout(grid)
            for box in (self.save_new, self.restore, self.deps):
                layout.addWidget(box)
            layout.addLayout(buttons)
            layout.addWidget(self.summary)
            layout.addWidget(splitter, 1)

            for edit in (self.root_edit, self.old_edit, self.new_edit):
                edit.textChanged.connect(self.invalidate)
            self.root_edit.textChanged.connect(self.refresh_root)
            if not old and not new:
                guessed_old, guessed_new = guess_archives(self.root_path())
                if guessed_old:
                    self.old_edit.setText(str(guessed_old))
                if guessed_new:
                    self.new_edit.setText(str(guessed_new))
            self.refresh_root()

        # -- small helpers, replaceable in tests
        def ask(self, text):
            return QMessageBox.question(self, "Workroom Agent — обновление", text) == QMessageBox.StandardButton.Yes

        def warn(self, text):
            QMessageBox.warning(self, "Workroom Agent — обновление", text)

        def say(self, text):
            self.log.appendPlainText(text)

        def set_status(self, text):
            self.summary.setText(text)

        def root_path(self):
            return Path(self.root_edit.text().strip() or ".").expanduser()

        def busy(self):
            return (self.thread is not None and self.thread.is_alive()) or (
                self.process is not None and self.process.state() != QProcess.ProcessState.NotRunning)

        def set_busy(self, busy):
            for widget in (self.check_button, self.root_edit, self.old_edit, self.new_edit):
                widget.setEnabled(not busy)
            self.update_button.setEnabled(not busy and self.plan is not None)
            self.rollback_button.setEnabled(not busy and last_update(self.root_path()) is not None)

        # -- fields
        def pick_root(self):
            folder = QFileDialog.getExistingDirectory(self, "Установленная папка Workroom Agent", str(self.root_path()))
            if folder:
                self.root_edit.setText(folder)

        def pick_archive(self, edit, title):
            start = edit.text().strip() or str(self.root_path().parent)
            path, _ = QFileDialog.getOpenFileName(self, title, start, "Архив Workroom Agent (AgentSim-*.tar.gz);;Все файлы (*)")
            if path:
                edit.setText(path)

        def pick_old(self):
            self.pick_archive(self.old_edit, "Установленный (старый) архив")

        def pick_new(self):
            self.pick_archive(self.new_edit, "Новый архив")

        def refresh_root(self):
            snapshot = snapshot_or_none(self.root_path())
            if snapshot is not None:
                self.old_hint.setText(f"Можно не указывать — будет использован {snapshot.label()}.")
            else:
                self.old_hint.setText("Снимка установки нет — укажи архив, из которого ставил программу.")
            found = last_update(self.root_path())
            self.rollback_button.setEnabled(found is not None and not self.busy())
            self.rollback_button.setToolTip(f"Обновление {describe_update(found[1])}" if found else "Резервных копий обновлений нет")

        def invalidate(self):
            if self.plan is not None:
                self.plan = None
                self.update_button.setEnabled(False)
                self.set_status("Поля изменились — нажми «Проверить» ещё раз.")

        # -- background work
        def run(self, name, work):
            def target():
                try:
                    result, error = work(), None
                except Exception as exc:  # noqa: BLE001 - shown to the person
                    result, error = None, exc
                self.relay.finished.emit(name, result, error)
            self.thread = threading.Thread(target=target, name=f"updater-{name}", daemon=True)
            self.thread.start()
            self.set_busy(True)

        def finished(self, name, result, error):
            self.thread = None
            if name in ("update", "rollback") and self.lock is not None:
                self.lock.release()
                self.lock = None
            if error is not None:
                message = str(error) if isinstance(error, UpdateError) else f"{type(error).__name__}: {error}"
                self.say(f"Ошибка: {message}")
                self.set_status(f"Ошибка: {message}")
                self.set_busy(False)
                self.refresh_root()
                self.warn(message)
                return
            getattr(self, f"after_{name}")(result)
            self.set_busy(self.busy())  # still busy while pip runs
            self.refresh_root()

        # -- check
        def check(self):
            if self.busy():
                return
            root, old, new = self.root_path(), self.old_edit.text().strip(), self.new_edit.text().strip()
            if not new:
                self.warn("Укажи новый архив.")
                return
            self.plan = None
            self.tree.clear()
            self.set_status("Проверяю…")
            progress = self.relay.status.emit
            self.run("check", lambda: make_plan(root, resolve_base(root, old or None, progress),
                                                read_archive(new, progress), progress))

        def after_check(self, plan):
            self.plan = plan
            self.tree.clear()
            self.conflicts = {}
            bold = QFont()
            bold.setBold(True)
            for name, title in GROUPS:
                items = plan.group(name)
                top = QTreeWidgetItem([f"{title} ({len(items)})", ""])
                top.setFont(0, bold)
                for item in items:
                    child = QTreeWidgetItem([item.path, item.note])
                    child.setToolTip(0, item.path)
                    child.setToolTip(1, item.note)
                    if item.can_overwrite:
                        child.setCheckState(2, Qt.CheckState.Unchecked)
                        child.setToolTip(2, "Записать версию из нового архива; твоя уйдёт в резервную копию")
                        self.conflicts[item.path] = child
                    top.addChild(child)
                self.tree.addTopLevelItem(top)
                top.setExpanded(name != "same" and bool(items))
            counts = plan.counts()
            deps = deps_changed(actions(plan, Options())[0])
            self.deps.setText("Обновить зависимости (pip): изменились " + ", ".join(Path(p).name for p in deps)
                              if deps else "Обновить зависимости (pip), если изменятся requirements (сейчас не нужно)")
            text = (f"Установлено: {plan.base.label()}\nНовая версия: {plan.new.label()}\n"
                    f"Обновлю {counts['update']}, добавлю {counts['add']}, удалю {counts['remove']}; "
                    f"твоих изменений не трону: {counts['modified']}.")
            if plan.warnings:
                text += "\n⚠ " + "\n⚠ ".join(plan.warnings)
            self.set_status(text)
            self.say(f"Проверено: {plan.base.label()} → {plan.new.label()}")

        # -- update
        def claim_app(self):
            running = running_copies(self.root_path())
            lock = AppLock()
            if running or not lock.acquire():
                lock.release()
                self.warn("Workroom Agent запущен — закрой его и нажми кнопку ещё раз.\n\n" + "\n".join(running[:6]))
                return False
            self.lock = lock
            return True

        def start_update(self):
            if self.busy() or self.plan is None:
                return
            plan = self.plan
            if not plan.newer and not self.ask(plan.warnings[0] + "\n\nВсё равно обновить?"):
                return
            overwrite = {path for path, child in self.conflicts.items() if child.checkState(2) == Qt.CheckState.Checked}
            if overwrite and not self.ask(f"Перезаписать изменённые тобой файлы ({len(overwrite)})? "
                                          "Твои версии останутся в резервной копии."):
                return
            options = Options(overwrite, self.save_new.isChecked(), self.restore.isChecked())
            if not self.claim_app():
                return
            self.say("Обновляю…")
            self.set_status("Обновляю…")
            self.run("update", lambda: apply(plan, options, log=self.relay.message.emit))

        def after_update(self, result):
            refresh_menu(self.plan.root if self.plan else self.root_path(), self.say)
            self.plan = None
            text = (f"Готово: обновлено {len(result.replaced)}, добавлено {len(result.added)}, удалено {len(result.removed)}, "
                    f"твоих изменений не тронуто {len(result.kept)}. Резервная копия: {result.backup}")
            if result.skipped:
                text += f"\nПропущены, потому что изменились после проверки: {len(result.skipped)}."
            self.say(text)
            self.set_status(text)
            self.after_files_changed(result.deps)

        def after_files_changed(self, deps):
            if not deps:
                return
            if self.deps.isChecked():
                self.run_deps(deps)
            else:
                self.say("Изменились зависимости: " + ", ".join(deps) + ". Позже: ./install.sh --deps-only")

        def run_deps(self, deps):
            command = deps_command(self.root_path())
            self.say("Изменились зависимости: " + ", ".join(deps))
            self.say("$ " + " ".join(command))
            self.process = QProcess(self)
            self.process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
            self.process.readyReadStandardOutput.connect(self.read_process)
            self.process.finished.connect(self.process_finished)
            self.process.errorOccurred.connect(lambda error: self.process_finished(-1, None) if
                                               error == QProcess.ProcessError.FailedToStart else None)
            self.process.start(command[0], command[1:])
            self.set_busy(True)

        def read_process(self):
            text = bytes(self.process.readAllStandardOutput()).decode("utf-8", errors="replace")
            text = re.sub(r"\x1b\[[0-9;]*m", "", text)
            for line in text.replace("\r", "\n").splitlines():
                if line.strip():
                    self.say(line)

        def process_finished(self, code, _status=None):
            if self.process is None:
                return
            self.say("Зависимости обновлены." if code == 0 else f"Обновление зависимостей завершилось с кодом {code}.")
            self.process.deleteLater()
            self.process = None
            self.set_busy(False)

        # -- rollback
        def start_rollback(self):
            if self.busy():
                return
            found = last_update(self.root_path())
            if not found:
                self.warn("Откатывать нечего: резервных копий обновлений нет.")
                self.refresh_root()
                return
            folder, data = found
            if not self.ask(f"Откатить обновление {describe_update(data)}?\n\n"
                            "Заменённые и удалённые файлы вернутся из резервной копии, добавленные будут убраны."):
                return
            if not self.claim_app():
                return
            root = self.root_path()
            self.plan = None
            self.run("rollback", lambda: rollback(root, log=self.relay.message.emit, folder=folder))

        def after_rollback(self, result):
            text = f"Откат готов: возвращено {len(result.restored)}, убрано {len(result.deleted)}."
            if result.saved:
                text += f" Твои правки после обновления сохранены в {result.backup / KEPT_COPIES}."
            self.say(text)
            self.set_status(text)
            self.after_files_changed(result.deps)

        def closeEvent(self, event):  # noqa: N802 - Qt name
            if self.busy():
                self.warn("Подожди: работа ещё идёт.")
                event.ignore()
                return
            if self.lock is not None:
                self.lock.release()
            event.accept()

    return UpdaterWindow


def gui(args):
    if sys.platform.startswith("linux") and not any(os.environ.get(name) for name in ("DISPLAY", "WAYLAND_DISPLAY", "QT_QPA_PLATFORM")):
        print("Нет графического экрана. В терминале: ./update.sh --cli --new НОВЫЙ.tar.gz", file=sys.stderr)
        return 2
    try:
        from PySide6.QtWidgets import QApplication
    except ImportError:
        print("Нет PySide6: сначала запусти ./install.sh (или обновляйся в терминале: ./update.sh --cli …)", file=sys.stderr)
        return 2
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName("Workroom Agent Updater")
    window = create_window(args.root.expanduser().resolve(), args.old, args.new)
    window.show()
    return app.exec()


def default_root():
    """The installed AgentSim folder holds agent_sim_gui/packaging/linux/updater.py."""
    return Path(__file__).resolve().parents[3]


def parse_args(argv=None):
    parser = argparse.ArgumentParser(prog="update.sh", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, default=default_root(), help="установленная папка AgentSim")
    parser.add_argument("--old", type=Path, help="установленный (старый) архив; без него — снимок установки")
    parser.add_argument("--new", type=Path, help="новый архив")
    parser.add_argument("--cli", action="store_true", help="без окна, в терминале")
    parser.add_argument("--yes", "-y", action="store_true", help="не спрашивать подтверждения")
    parser.add_argument("--save-new", action="store_true", help="класть новые версии изменённых тобой файлов рядом как .new")
    parser.add_argument("--restore-deleted", action="store_true", help="вернуть удалённые тобой файлы")
    parser.add_argument("--overwrite", action="append", default=[], metavar="ПУТЬ",
                        help="всё равно перезаписать этот изменённый тобой файл (можно несколько раз)")
    parser.add_argument("--no-deps", action="store_true", help="не переустанавливать зависимости")
    parser.add_argument("--list-same", action="store_true", help="показать и файлы без изменений")
    parser.add_argument("--rollback", action="store_true", help="откатить последнее обновление")
    parser.add_argument("--write-snapshot", action="store_true", help=argparse.SUPPRESS)
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    if args.write_snapshot:
        try:
            write_snapshot(args.root)
        except (UpdateError, OSError, ValueError) as exc:
            print(f"Снимок установки не сохранён: {exc}", file=sys.stderr)
            return 1
        return 0
    if args.cli or args.rollback:
        return cli(args)
    return gui(args)


if __name__ == "__main__":
    sys.exit(main())
