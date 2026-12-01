"""Pack Workroom Agent (desktop app + agent_sim engine) into one archive that installs on Linux.

    build.bat                      (Windows)       ./build.sh                     (Linux)
    build.bat --with-data          also carry chats, notes and settings (no API key, no Windows paths)
    build.bat --with-rag-db        also carry the engine's chroma_db
    build.bat --max-file-mb 100    raise the size limit for single files (default 50)

Python wheels are built for one OS, so the archive holds sources only; install.sh creates the
virtual environment on the target machine. Nothing personal goes in unless asked: the engine's
CLI sessions, logs, test leftovers and API keys stay behind.

The archive ends with AgentSim/MANIFEST.json: version, build time and the sha256 and size of every
other member as packed (keys blanked, placeholders in, LF endings). install.sh keeps it as the
installation snapshot, and update.sh compares against it to update only the files you did not change.
"""
from __future__ import annotations

import argparse
from collections import Counter
import datetime
import fnmatch
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import tarfile
import tempfile
import time

GUI = Path(__file__).resolve().parents[1]
LINUX = GUI / "packaging" / "linux"
TOP = "AgentSim"
MANIFEST = "MANIFEST.json"
SCRIPTS = ("install.sh", "start.sh", "update.sh", "uninstall.sh")

# agent_sim/ inside the app's folder is the engine: it goes in once, below, with the engine's own rules.
GUI_SKIP_TOP = {".venv", "build", "dist", "tests", ".test-artifacts", "agent_sim_desktop.egg-info", "agent_sim"}
ENGINE_SKIP_TOP = {".agent_sim", ".pytest_cache", ".pytest_trash", ".RAG_BACKUP", ".test-deps", "_archive", "DUMP",
                   "tests", ".runtime_project", "config.ini.txt", "crash.log", "work_log.log", "pasted-text.txt",
                   "rag_result.txt", "audit_task.txt", "query", "dev"}
ENGINE_SKIP_GLOBS = (".pytest_tmp_*",)
SKIP_ANYWHERE = {"__pycache__", ".git", ".venv", "venv", "node_modules", ".pytest_cache", ".mypy_cache",
                 ".ruff_cache", ".idea", ".vscode", "browser-data", "site-packages"}
# MCP folders: old copies, Windows builds of Chromium (Playwright installs its own), raw datasets.
MCP_SKIP = {"browser_tools_old", "..JUST_TEST_MCP", "cvelistV5-main", "Chromium", "target"}
SKIP_SUFFIXES = {".pyc", ".pyo", ".log", ".tmp"}
WINDOWS_BINARIES = {".exe", ".dll", ".pdb", ".msi", ".sys", ".pyd"}
ARCHIVES = {".zip", ".7z", ".rar"}
SECRET_KEY = re.compile(r"^(\s*[A-Za-z0-9_]*?(?:^|_)(?:api_key|key|token|secret|password)\s*=).*$", re.MULTILINE)


class Report:
    def __init__(self):
        self.skipped = []
        self.hidden = Counter()

    def skip(self, path, reason, size=0, private=False):
        if private:
            self.hidden[reason] += 1
        else:
            self.skipped.append((str(path).replace("\\", "/"), reason, size))

    def text(self):
        lines = ["Left out of this archive", "=" * 24, ""]
        by_reason = Counter()
        for _, reason, size in self.skipped:
            by_reason[reason] += size
        for reason, size in by_reason.most_common():
            lines.append(f"{reason}: {size / 1e6:.1f} MB")
        for reason, count in self.hidden.items():
            lines.append(f"{reason} (skills, names not listed): {count} files")
        lines += ["", "Largest items:"]
        for path, reason, size in sorted(self.skipped, key=lambda row: -row[2])[:40]:
            lines.append(f"  {size / 1e6:9.1f} MB  {path}  [{reason}]")
        lines += ["", "All items:"] + [f"  {path}  [{reason}]" for path, reason, _ in sorted(self.skipped)]
        return "\n".join(lines) + "\n"


def folder_size(path):
    total = 0
    for base, _, files in os.walk(path, onerror=lambda error: None):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(base, name))
            except OSError:
                pass
    return total


class HashingReader:
    """Hands tarfile the bytes of a file and hashes exactly what it copies."""

    def __init__(self, handle):
        self.handle = handle
        self.digest = hashlib.sha256()

    def read(self, size=-1):
        data = self.handle.read(size)
        self.digest.update(data)
        return data


class Archive:
    def __init__(self, path):
        self.tar = tarfile.open(path, "w:gz", compresslevel=6)
        self.files = 0
        self.bytes = 0
        self.manifest = {}

    def info(self, name, size, mode):
        info = tarfile.TarInfo(f"{TOP}/{name}")
        info.size, info.mode, info.mtime = size, mode, int(time.time())
        info.uid = info.gid = 0
        info.uname = info.gname = ""
        return info

    def remember(self, name, digest, size, executable):
        entry = {"sha256": digest, "size": size}
        if executable:
            entry["x"] = True
        self.manifest[name] = entry

    def add_bytes(self, name, data, executable=False, listed=True):
        if isinstance(data, str):
            data = data.replace("\r\n", "\n").encode("utf-8")
        self.tar.addfile(self.info(name, len(data), 0o755 if executable else 0o644), io.BytesIO(data))
        self.files += 1
        self.bytes += len(data)
        if listed:
            self.remember(name, hashlib.sha256(data).hexdigest(), len(data), executable)

    def add_file(self, name, path):
        if name.endswith(".sh"):
            self.add_bytes(name, path.read_bytes().replace(b"\r\n", b"\n"), executable=True)
            return
        size = path.stat().st_size
        with open(path, "rb") as handle:
            reader = HashingReader(handle)
            self.tar.addfile(self.info(name, size, 0o644), reader)
        self.remember(name, reader.digest.hexdigest(), size, False)
        self.files += 1
        self.bytes += size

    def add_manifest(self, version, archive_name):
        """Last member: what every other member hashes to, so updates can tell your edits from ours."""
        data = {"format": 1, "app": "Agent Sim", "version": version,
                "built": datetime.datetime.now().isoformat(timespec="seconds"), "archive": archive_name,
                "files": dict(sorted(self.manifest.items()))}
        self.add_bytes(MANIFEST, json.dumps(data, ensure_ascii=False, indent=1) + "\n", listed=False)

    def close(self):
        self.tar.close()


def add_tree(archive, source, prefix, report, limit, skip_top=(), skip_globs=(), replaced=()):
    """Copy a folder, leaving out caches, environments and anything in the skip rules."""
    for base, dirs, files in os.walk(source, onerror=lambda error: None):
        here = Path(base)
        relative = here.relative_to(source)
        top = not relative.parts
        in_mcp = relative.parts[:1] == ("mcp_tools",)
        in_skills = relative.parts[:1] == ("skills",)
        kept = []
        for name in sorted(dirs):
            path = here / name
            reason = ("cache or environment" if name in SKIP_ANYWHERE
                      else "not needed to run" if top and (name in skip_top or any(fnmatch.fnmatch(name, g) for g in skip_globs))
                      else "Windows-only or downloadable MCP data" if in_mcp and name in MCP_SKIP else "")
            if reason:
                report.skip(f"{prefix}/{(relative / name).as_posix()}/", reason, 0 if in_skills else folder_size(path), private=in_skills)
            else:
                kept.append(name)
        dirs[:] = kept
        for name in sorted(files):
            path = here / name
            arcname = f"{prefix}/{(relative / name).as_posix()}"
            suffix = path.suffix.lower()
            if top and (name in skip_top or any(fnmatch.fnmatch(name, g) for g in skip_globs)):
                report.skip(arcname, "not needed to run", path.stat().st_size)
                continue
            if arcname in replaced:
                continue
            try:
                size = path.stat().st_size
            except OSError:
                continue
            reason = ("cache or log" if suffix in SKIP_SUFFIXES or name.endswith(".zip.tmp")
                      else "" if in_skills
                      else "Windows binary" if suffix in WINDOWS_BINARIES
                      else "archive" if suffix in ARCHIVES
                      else f"larger than {limit // 1_000_000} MB" if size > limit else "")
            if reason:
                report.skip(arcname, reason, size, private=in_skills)
                continue
            archive.add_file(arcname, path)


def portable_servers(text, engine):
    """Absolute Windows paths become placeholders that install.sh fills in on the new machine."""
    data = json.loads(text)
    servers = data.get("mcpServers", data)
    prefixes = sorted({str(engine), str(engine).replace("\\", "/")}, key=len, reverse=True)
    windows_only = []

    def portable(value):
        if not isinstance(value, str):
            return value
        for prefix in prefixes:
            match = re.match(re.escape(prefix), value, re.IGNORECASE) or re.search(re.escape(prefix), value, re.IGNORECASE)
            if match:
                value = value[:match.start()] + "{AGENT_SIM}" + value[match.end():].replace("\\", "/")
        return value

    for name, config in servers.items():
        command = str(config.get("command", ""))
        lowered = command.lower().replace("\\", "/")
        if lowered.endswith(".exe") and not lowered.endswith(("/python.exe", "/pythonw.exe")) or any(
                word in name.lower() for word in ("windows", "cheat")):
            windows_only.append(name)
        if lowered in {"python", "python3", "python.exe", "py"} or lowered.endswith(("/python.exe", "/pythonw.exe")):
            config["command"] = "{PYTHON}"
        else:
            config["command"] = portable(command)
        config["args"] = [portable(argument) for argument in config.get("args", [])]
        for key in ("cwd", "url"):
            if key in config:
                config[key] = portable(config[key])
        if isinstance(config.get("env"), dict):
            config["env"] = {key: portable(value) for key, value in config["env"].items()}
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n", windows_only


def snapshot(database):
    """A consistent copy of a SQLite file even while the app is running."""
    with tempfile.TemporaryDirectory() as folder:
        target = Path(folder) / "copy.sqlite3"
        source, copy = sqlite3.connect(database), sqlite3.connect(target)
        try:
            source.backup(copy)
        finally:
            copy.close()
            source.close()
        return target.read_bytes()


def add_data(archive, directory):
    """Chats, notes and settings. Paths and the API key belong to this machine and stay here."""
    added = []
    settings = directory / "settings.json"
    if settings.is_file():
        values = json.loads(settings.read_text(encoding="utf-8"))
        for key in ("protected_key", "engine_path", "python_path", "default_project", "workspaces",
                    "active_workspace", "collapsed_workspaces", "mcp_overrides", "mcp_enabled", "pinned_panels"):
            values.pop(key, None)
        archive.add_bytes("data-import/settings.json", json.dumps(values, ensure_ascii=False, indent=2) + "\n")
        added.append("settings.json")
    for name in ("sessions.sqlite3", "notebook.sqlite3"):
        if (directory / name).is_file():
            archive.add_bytes(f"data-import/{name}", snapshot(directory / name))
            added.append(name)
    memories = sorted((directory / "runtime").glob("*/memory.json"))
    for path in memories:
        archive.add_file(f"data-import/runtime/{path.parent.name}/memory.json", path)
    if memories:
        added.append(f"{len(memories)} chat memories")
    return added


def default_data_dir():
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA", "")) / "AgentSim" / "Agent Sim"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "AgentSim" / "Agent Sim"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--engine", type=Path,
                        default=GUI / "agent_sim" if (GUI / "agent_sim" / "core").is_dir() else GUI.parent / "agent_sim")
    parser.add_argument("--output", type=Path, default=GUI / "dist")
    parser.add_argument("--with-data", action="store_true")
    parser.add_argument("--data-dir", type=Path, default=default_data_dir())
    parser.add_argument("--with-rag-db", action="store_true")
    parser.add_argument("--max-file-mb", type=int, default=50)
    args = parser.parse_args()
    engine = args.engine.resolve()
    if not (engine / "core" / "stream.py").is_file():
        sys.exit(f"agent_sim engine not found at {engine}; pass --engine")
    version = re.search(r'^version\s*=\s*"([^"]+)"', (GUI / "pyproject.toml").read_text(encoding="utf-8"), re.MULTILINE)
    version = version.group(1) if version else "dev"
    name = f"AgentSim-{version}-linux-{datetime.date.today():%Y%m%d}.tar.gz"
    args.output.mkdir(parents=True, exist_ok=True)
    target = args.output / name
    partial = target.with_suffix(".part")
    report = Report()
    limit = args.max_file_mb * 1_000_000
    started = time.monotonic()
    print(f"Building {target}")

    archive = Archive(partial)
    try:
        print("  desktop app")
        add_tree(archive, GUI, "agent_sim_gui", report, limit, GUI_SKIP_TOP)
        print("  engine (MCP folders take a while)")
        engine_skip = set(ENGINE_SKIP_TOP) | (set() if args.with_rag_db else {"chroma_db"})
        replaced = {"agent_sim/config.ini", "agent_sim/mcp_servers.json"}
        add_tree(archive, engine, "agent_sim", report, limit, engine_skip, ENGINE_SKIP_GLOBS, replaced)
        windows_only = []
        if (engine / "config.ini").is_file():
            archive.add_bytes("agent_sim/config.ini", SECRET_KEY.sub(r"\1", (engine / "config.ini").read_text(encoding="utf-8")))
        if (engine / "mcp_servers.json").is_file():
            servers, windows_only = portable_servers((engine / "mcp_servers.json").read_text(encoding="utf-8"), engine)
            archive.add_bytes("agent_sim/mcp_servers.json", servers)
        for script in SCRIPTS:
            archive.add_file(script, LINUX / script)
        readme = (LINUX / "README-LINUX.md").read_text(encoding="utf-8")
        if windows_only:
            readme += "\n## MCP-серверы только для Windows\n\nОни остались в `agent_sim/mcp_servers.json`, но на Linux не запустятся: " + \
                      ", ".join(f"`{server}`" for server in windows_only) + ".\n"
        archive.add_bytes("README-LINUX.md", readme)
        if args.with_data:
            if not args.data_dir.is_dir():
                sys.exit(f"No app data at {args.data_dir}; pass --data-dir")
            print(f"  chats and notes from {args.data_dir}")
            carried = add_data(archive, args.data_dir)
            print("    " + ", ".join(carried or ["nothing found"]))
        archive.add_bytes("BUILD-REPORT.txt", report.text())
        archive.add_manifest(version, name)
    except BaseException:
        archive.close()
        partial.unlink(missing_ok=True)
        raise
    archive.close()
    partial.replace(target)
    skipped = sum(size for _, _, size in report.skipped)
    print(f"Done in {time.monotonic() - started:.0f} s: {archive.files} files, "
          f"{archive.bytes / 1e6:.0f} MB packed into {target.stat().st_size / 1e6:.0f} MB.")
    print(f"Left out {skipped / 1e6:.0f} MB; see BUILD-REPORT.txt inside the archive.")
    if windows_only:
        print("Windows-only MCP servers kept but unusable on Linux: " + ", ".join(windows_only))


if __name__ == "__main__":
    main()
