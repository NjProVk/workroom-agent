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
    assert check_private.problems([("docs/media/x.png", b"\x89PNG\0" + home)]) == []  # pictures are not read


@pytest.mark.parametrize("name", [".env.local", "sim_gui/.env.production", ".envrc", "deploy/key.pem", "id_rsa", "ssh/id_ed25519",
                                  "sicret/keys.txt", "sim_gui/sicret/a.txt", "agent_sim/core/sicret/x.py",
                                  ".local-data/sessions.sqlite3", "chats.db", "data/sessions.sqlite3-wal",
                                  "themes/New Text Document.txt", "themes/New Text Document (2).txt",
                                  "agent_sim/core/x - Copy.py", "sim_gui/app - Copy (2).js", "sim_gui - Copy/main.py",
                                  "agent_sim/notes.md", "agent_sim/new_folder/x.py"])
def test_key_files_private_folders_notes_and_old_copies_are_stopped_anywhere(name):
    assert check_private.problems([(name, b"anything")])


def test_templates_and_code_with_private_sounding_names_pass():
    for name in (".env.example", "sim_gui/services/secrets.py", "docs/CHANNELS.en.md", "agent_sim/README.md",
                 "agent_sim/tools/file_tools.py", "agent_sim/tests/test_x.py", "scripts/check_private.py"):
        assert check_private.problems([(name, b"text\n")]) == [], name


def test_keys_of_the_channels_and_providers_the_app_talks_to_are_stopped():
    # Each made of parts, so this file itself passes the check.
    keys = [b"tk_" + b"k3x9" * 7 + b"q",                                    # ntfy
            b"syt_" + b"YWxpY2U" + b"_Ab3dE6gH9jK2mN5pQ8sT_1a2B3c",          # Matrix
            b"hf_" + b"Ab3dE6gH9j" * 4, b"xai-" + b"Ab3dE6gH9j" * 5, b"AKIA" + b"QWERTY2345678ABC",
            b"-----BEGIN " + b"OPENSSH PRIVATE KEY-----",
            b"https://hooks.slack.com/services/" + b"T0123ABCD/B0123ABCD/Ab3dE6gH9jK2mN5pQ8sT1a2B",
            b"ZULIP_API_KEY" + b"=Ab3dE6gH9jK2mN5pQ8sT1a2B3c4D5e6F",           # keys with no prefix, by their name
            b'"pushover_token": ' + b'"azGDORePK8gMaC0QOYAMyEEuzJnyUi"']
    for key in keys:
        assert check_private.problems([("notes/x.txt", b"value\n" + key + b"\n")]), key


def test_code_prose_paths_and_placeholders_named_like_keys_pass():
    for text in (b'api_key = "sk-secret"\n', b"TOKEN_LIMIT=100000\n", b'token = os.environ.get("TOKEN")\n',
                 b'"apiKey": "API-Schl\xc3\xbcssel"\n', b"PASSWORD=" + b"your-password-here-123456\n",
                 b'token_file = "config/tokens/' + b'token_v2.json"\n', b"SECRET_NAME = re.compile(r'x')\n",
                 b'secret = base64.urlsafe_b64encode(os.urandom(32))\n', b'"webhookNewToken": "Generate a new token"\n'):
        assert check_private.problems([("sim_gui/x.py", text)]) == [], text


def test_utf16_text_is_read_and_binary_files_other_than_pictures_are_stopped():
    home = str(Path.home())
    # PowerShell 5.1 writes UTF-16 with ">": its text is read like any other.
    assert check_private.problems([("notes.txt", ("see " + home).encode("utf-16"))])
    assert check_private.problems([("out.txt", ("KEY=sk-or-v1-" + "b" * 40).encode("utf-16"))])
    assert check_private.problems([("data/chats.bin", b"SQLite format 3\0" + b"x" * 100)])
    assert check_private.problems([("docs/media/demo.gif", b"GIF89a\0\0")]) == []


def test_the_scripts_people_run_by_name_are_executable_in_the_repository():
    # ./setup.sh and ./start.sh in a clone or GitHub's own zip on macOS and Linux need the bit, and
    # git runs no pre-commit hook without it.
    listed = subprocess.run(["git", "ls-files", "-s", "--", "*.sh", ".githooks/*"], cwd=ROOT, capture_output=True, text=True,
                            check=True).stdout.splitlines()
    modes = {line.split("\t", 1)[1]: line.split()[0] for line in listed}
    assert {"setup.sh", "start.sh", "start-cli.sh", ".githooks/pre-commit"} <= set(modes)
    assert {name for name, mode in modes.items() if mode != "100755"} == set()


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


def test_a_first_setup_shows_no_error_where_nothing_is_wrong():
    """The bundled servers' packages go to folders of their own; pip compared them with the app's and said "ERROR"."""
    for name in ("setup.sh", "setup.bat"):
        for line in (ROOT / name).read_text(encoding="utf-8").replace("\\\n", " ").splitlines():
            assert "--target" not in line or "--no-warn-conflicts" in line, (name, line)
