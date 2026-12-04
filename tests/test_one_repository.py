"""The engine lives in this repository (agent_sim/): the app finds it there, an old saved path to
the sibling folder means it, --cli starts its console without Qt, and private files never get in."""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_private  # noqa: E402
from sim_gui.services import settings as settings_module  # noqa: E402
from sim_gui.services.settings import DEFAULT_ENGINE, OLD_ENGINE, Settings, saved_engine  # noqa: E402


def engine_at(path: Path) -> Path:
    (path / "core").mkdir(parents=True)
    (path / "core" / "stream.py").write_text("", encoding="utf-8")
    return path


def test_the_engine_is_inside_the_repository():
    assert DEFAULT_ENGINE == ROOT / "agent_sim"
    assert (DEFAULT_ENGINE / "core" / "stream.py").is_file()


def test_saved_paths_lead_to_the_built_in_engine_unless_they_name_another(tmp_path, monkeypatch):
    built_in = engine_at(tmp_path / "app" / "agent_sim")
    monkeypatch.setattr(settings_module, "DEFAULT_ENGINE", built_in)
    monkeypatch.setattr(settings_module, "OLD_ENGINE", tmp_path / "agent_sim")
    engine_at(tmp_path / "agent_sim")  # the folder 0.3 kept beside the app, maybe still there
    own = engine_at(tmp_path / "elsewhere" / "agent_sim")
    assert settings_module.saved_engine("") == built_in
    assert settings_module.saved_engine(str(tmp_path / "agent_sim")) == built_in
    assert settings_module.saved_engine(str(tmp_path / "gone" / "agent_sim")) == built_in
    assert settings_module.saved_engine(str(own)) == own


def test_an_install_laid_out_as_before_keeps_its_sibling_engine(tmp_path, monkeypatch):
    # Installs made before the engine moved into this repository keep agent_sim/ beside agent_sim_gui/.
    monkeypatch.setattr(settings_module, "DEFAULT_ENGINE", tmp_path / "agent_sim_gui" / "agent_sim")
    sibling = engine_at(tmp_path / "agent_sim")
    monkeypatch.setattr(settings_module, "OLD_ENGINE", sibling)
    assert settings_module.saved_engine("") == sibling
    assert settings_module.saved_engine(str(sibling)) == sibling


def test_settings_from_before_the_move_open_the_built_in_engine(tmp_path):
    (tmp_path / "settings.json").write_text('{"engine_path": %s}' % __import__("json").dumps(str(OLD_ENGINE)), encoding="utf-8")
    assert Path(Settings(tmp_path).values["engine_path"]) == DEFAULT_ENGINE.resolve()
    assert saved_engine(str(OLD_ENGINE)) == DEFAULT_ENGINE


def test_cli_starts_the_engine_console_without_qt():
    probe = ("import sys, runpy; sys.argv = ['main.py', '--cli', '--help']\n"
             "try:\n    runpy.run_path(%r, run_name='__main__')\n"
             "except SystemExit as exit:\n    code = exit.code or 0\n"
             "print('QT_LOADED' if any(name.startswith('PySide6') for name in sys.modules) else 'NO_QT')\n"
             "sys.exit(code)\n") % str(ROOT / "main.py")
    result = subprocess.run([sys.executable, "-c", probe], capture_output=True, cwd=ROOT, timeout=120,
                            env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    out = result.stdout.decode("utf-8", "replace")
    assert result.returncode == 0, result.stderr.decode("utf-8", "replace")[-2000:]
    assert "--context-compression" in out  # the engine's own options
    assert "NO_QT" in out


@pytest.mark.parametrize("name", ["agent_sim/skills/a/SKILL.md", "agent_sim/mcp_tools/x/server.py", "agent_sim/config.ini",
                                  "agent_sim/mcp_servers.json", "agent_sim/.agent_sim/sessions/a.json", "agent_sim/DUMP/x.json",
                                  "agent_sim/tools/md_anomaly_kit/chat.md", "agent_sim/chroma_db/x.bin", ".env", "deploy/prod.env"])
def test_private_files_are_stopped(name):
    assert check_private.problems([(name, b"anything")])


def test_code_passes_and_home_paths_or_keys_do_not():
    assert check_private.problems([("agent_sim/core/stream.py", b"def x():\n    return 1\n")]) == []
    home = str(Path.home()).encode()
    assert check_private.problems([("README.md", b"see " + home + b"/notes")])
    assert check_private.problems([("tests/x.py", b"KEY = 'sk-or-v1-" + b"a" * 40 + b"'")])
    assert check_private.problems([("tests/x.py", b"KEY = 'sk-secret'")]) == []  # a short placeholder is fine
    assert check_private.problems([("docs/media/x.png", b"\x89PNG\0" + home)]) == []  # binary files are not read


def test_gitignore_keeps_everything_but_the_engine_code_out():
    def ignored(path):
        return subprocess.run(["git", "check-ignore", "-q", "--no-index", path], cwd=ROOT).returncode == 0
    for path in ("agent_sim/skills/x/SKILL.md", "agent_sim/mcp_tools/x.py", "agent_sim/config.ini", "agent_sim/mcp_servers.json",
                 "agent_sim/DUMP/a.json", "agent_sim/README_PROJECT.md", "agent_sim/new_folder/x.py",
                 "agent_sim/tools/old/x.py", "agent_sim/ui/console - Copy.py"):
        assert ignored(path), path
    for path in ("agent_sim/core/stream.py", "agent_sim/main.py", "agent_sim/tools/file_tools.py",
                 "agent_sim/models/agent/system.md", "agent_sim/config.ini.example"):
        assert not ignored(path), path


def test_no_code_in_the_repository_imports_the_private_folders():
    # agent_sim/mcp_tools and agent_sim/skills are the owner's own and never in a clone: code that
    # imports them works on one computer only.
    private = re.compile(r"agent_sim\.(mcp_tools|skills)\b")
    relative = re.compile(r"^\s*from\s+(\.+)([\w.]*)\s+import")

    def imported(name, line):
        # A relative import names a module from the file's own package: resolve it to the full name.
        match = relative.match(line)
        if not match:
            return line
        package = name.split("/")[:-1]
        package = package[:len(package) - len(match.group(1)) + 1]
        return ".".join(package + [match.group(2)])

    files = subprocess.run(["git", "ls-files", "*.py"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
    found = [f"{name}:{number}" for name in files if (ROOT / name).is_file()
             for number, line in enumerate((ROOT / name).read_text(encoding="utf-8", errors="replace").splitlines(), 1)
             if private.search(imported(name, line))]
    assert not found, found
