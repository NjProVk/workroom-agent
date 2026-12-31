"""The command workroom: where it is put on each system, and what the programs in bin/ start."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from sim_gui.services import terminal_command as command

ROOT = Path(__file__).resolve().parents[1]
windows = pytest.mark.skipif(os.name != "nt", reason="the user's PATH in the registry")
elsewhere = pytest.mark.skipif(os.name == "nt", reason="a link in ~/.local/bin")
WORDS = ["fix the tests", "", "it's 100 ₴", "a&b", "(c)", "Привет", 'say "hi"', "--allow", "npm *", "$HOME", "^x", "trailing\\"]


@pytest.fixture(autouse=True)
def nothing_of_the_users(tmp_path, monkeypatch):
    """No check here can reach the PATH or the programs of whoever runs it, whatever the code under test does."""
    if os.name == "nt":
        import winreg

        def closed(*_args, **_named):
            raise AssertionError("A check went for the real registry")
        for name in ("CreateKeyEx", "CreateKey", "SetValueEx", "SetValue", "DeleteValue", "DeleteKey"):
            monkeypatch.setattr(winreg, name, closed)
    monkeypatch.setenv("HOME", str(tmp_path / "nobody"))
    monkeypatch.delenv("APPIMAGE", raising=False)


@pytest.fixture
def copy(tmp_path, monkeypatch):
    """A copy of the app in a folder of its own, with a space in its name."""
    home = tmp_path / "Workroom Agent"
    (home / "bin").mkdir(parents=True)
    for name in ("workroom", "workroom.cmd"):
        shutil.copy2(ROOT / "bin" / name, home / "bin" / name)
        (home / "bin" / name).chmod(0o755)
    monkeypatch.setattr(command, "ROOT", home)
    return home


# Windows ----------------------------------------------------------------------------------------------
@pytest.fixture
def registry(monkeypatch):
    """The user's PATH, kept here and never in the registry."""
    kept = {"value": "", "kind": 2, "written": 0, "system": r"C:\Windows\system32;C:\Windows"}

    def write(value, kind):
        kept.update(value=value, kind=kind, written=kept["written"] + 1)
    monkeypatch.setattr(command, "read_path", lambda: (kept["value"], kept["kind"]))
    monkeypatch.setattr(command, "write_path", write)
    monkeypatch.setattr(command, "system_path", lambda: kept["system"])
    return kept


@windows
@pytest.mark.parametrize("before, after", [
    ("", "{bin}"), (r"C:\Tools", r"C:\Tools;{bin}"), (r"C:\Tools;", r"C:\Tools;{bin}"), (r"%USERPROFILE%\bin;C:\a b", r"%USERPROFILE%\bin;C:\a b;{bin}"),
    (r'"C:\odd;name";C:\Tools', r'"C:\odd;name";C:\Tools;{bin}')])
def test_the_folder_goes_on_the_users_path_and_off_it_and_the_rest_stays_as_it_was(copy, registry, before, after):
    registry.update(value=before, kind=1)
    folder = str(copy / "bin")
    assert command.state() == {"can": True, "on": False, "other": "", "line": ""}
    assert command.add()["on"] and registry["value"] == after.format(bin=folder) and registry["kind"] == 1
    assert command.add()["on"] and registry["written"] == 1  # once is enough
    assert not command.remove()["on"] and registry["value"] == before.rstrip(";")
    assert not command.remove()["on"] and registry["written"] == 2


@windows
def test_a_folder_that_is_there_in_other_words_is_not_added_again(copy, registry, monkeypatch):
    monkeypatch.setenv("WHERE_IT_IS", str(copy))
    for value in (str(copy / "bin").upper() + "\\", f'"{copy}\\bin"', r"%WHERE_IT_IS%\bin", str(copy / "bin").replace("\\", "/")):
        registry["value"] = value
        assert command.add()["on"] and registry["written"] == 0


@windows
def test_another_program_by_the_name_that_is_found_first_is_told_of(copy, registry, tmp_path):
    (tmp_path / "npm").mkdir()
    (tmp_path / "npm" / "workroom.CMD").write_text("@echo other\n", encoding="ascii")
    registry["value"] = f"{tmp_path / 'npm'};{copy / 'bin'}"
    assert command.state() == {"can": True, "on": True, "other": str(tmp_path / "npm" / "workroom.cmd"), "line": ""}
    registry["value"] = f"{copy / 'bin'};{tmp_path / 'npm'}"
    assert command.state()["other"] == ""


@windows
def test_a_trial_never_writes_the_users_own_path(monkeypatch):
    monkeypatch.setenv("WORKROOM_TRIAL", "1")
    with pytest.raises(RuntimeError):  # and not the AssertionError of the closed registry above
        command.write_path("x", 1)


# macOS and Linux ----------------------------------------------------------------------------------------
@pytest.fixture
def home(tmp_path, monkeypatch):
    folder = tmp_path / "home"
    folder.mkdir()
    monkeypatch.setenv("HOME", str(folder))
    monkeypatch.setenv("SHELL", "/bin/bash")
    monkeypatch.setenv("PATH", f"/usr/bin:{folder}/.local/bin:/bin")
    return folder


@elsewhere
def test_a_link_goes_among_the_users_programs_and_away_again(copy, home):
    link = home / ".local" / "bin" / "workroom"
    assert command.state() == {"can": True, "on": False, "other": "", "line": ""}
    assert command.add() == {"can": True, "on": True, "other": "", "line": ""} and os.readlink(link) == str(copy / "bin" / "workroom")
    assert command.add()["on"]
    assert not command.remove()["on"] and not os.path.lexists(link)
    assert not command.remove()["on"]


@elsewhere
def test_a_link_to_an_earlier_copy_is_led_here_and_a_program_of_the_users_is_left_alone(copy, home):
    link = home / ".local" / "bin" / "workroom"
    link.parent.mkdir(parents=True)
    for earlier in ("/opt/old/WorkroomAgent/bin/workroom", "/home/me/WorkroomAgent-0.12.0-linux-x64.AppImage"):
        link.symlink_to(earlier)
        assert not command.state()["on"] and command.add()["on"] and os.readlink(link) == str(copy / "bin" / "workroom")
        link.unlink()
    link.write_text("#!/bin/sh\n", encoding="ascii")
    assert command.state()["other"] == str(link)
    with pytest.raises(command.Taken):
        command.add()
    assert not command.remove()["on"] and link.read_text(encoding="ascii") == "#!/bin/sh\n"


@elsewhere
def test_the_command_of_another_copy_stays_when_this_one_goes(copy, home, tmp_path, capsys):
    """uv tool install --force has given the name to its own copy since, and this one is taken away."""
    link, other = home / ".local" / "bin" / "workroom", tmp_path / "uv/tools/workroom/bin/workroom"
    link.parent.mkdir(parents=True)
    other.parent.mkdir(parents=True)
    other.write_text("#!/bin/sh\n", encoding="ascii")
    link.symlink_to(other)
    assert command.main(["remove"]) == 0 and os.readlink(link) == str(other) and f"another copy or program stays: {link}" in capsys.readouterr().out
    other.unlink()  # that one is gone too: the name leads nowhere, whosever it was
    assert command.main(["remove"]) == 0 and not os.path.lexists(link) and "is gone from your terminals" in capsys.readouterr().out


@elsewhere
@pytest.mark.parametrize("shell, line", [
    ("/bin/zsh", "echo 'export PATH=\"$HOME/.local/bin:$PATH\"' >> ~/.zshrc"), ("/usr/bin/fish", "fish_add_path ~/.local/bin"),
    ("/bin/dash", "echo 'export PATH=\"$HOME/.local/bin:$PATH\"' >> ~/.profile")])
def test_a_terminal_that_does_not_look_there_is_told_what_to_type(copy, home, monkeypatch, shell, line):
    monkeypatch.setenv("SHELL", shell)
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    assert command.add()["line"] == line


@elsewhere
def test_the_appimage_is_linked_to_itself(copy, home, tmp_path, monkeypatch):
    image = tmp_path / "WorkroomAgent-0.12.0-linux-x64.AppImage"
    image.write_bytes(b"")
    monkeypatch.setenv("APPIMAGE", str(image))
    assert command.add()["on"] and os.readlink(home / ".local" / "bin" / "workroom") == str(image)


def test_the_appimage_of_an_editor_around_the_terminal_is_not_ours(copy, tmp_path, monkeypatch):
    monkeypatch.setenv("APPIMAGE", str(tmp_path / "Editor.AppImage"))
    monkeypatch.setenv("APPDIR", str(tmp_path / ".mount_Editor"))
    assert command.program() == copy / "bin" / ("workroom.cmd" if os.name == "nt" else "workroom")


# Which program it is -------------------------------------------------------------------------------------
def test_a_build_has_it_beside_the_app_and_a_checkout_inside(copy, tmp_path, monkeypatch):
    name = "workroom.cmd" if os.name == "nt" else "workroom"
    assert command.program() == copy / "bin" / name
    monkeypatch.setattr(command, "bundle", lambda: {"kind": "portable"})
    assert command.program() is None and command.state()["can"] is False
    with pytest.raises(ValueError):
        command.add()
    (tmp_path / "bin").mkdir()
    for ending in (".cmd", ".exe") if os.name == "nt" else ("",):
        (tmp_path / "bin" / ("workroom" + ending)).write_bytes(b"")
        assert command.program() == tmp_path / "bin" / ("workroom" + ending)


def test_a_deb_has_its_command_and_its_place_in_the_menu_from_the_system(copy, tmp_path, monkeypatch):
    from sim_gui.services import updates
    from sim_gui.services.settings import Settings
    built = copy.parent / "bin" / ("workroom.exe" if os.name == "nt" else "workroom")
    built.parent.mkdir(exist_ok=True)
    built.write_text("")
    for kind, own in (("portable", built), ("deb", None)):
        monkeypatch.setattr(command, "bundle", lambda kind=kind: {"kind": kind})
        monkeypatch.setattr(updates, "bundle", lambda kind=kind: {"kind": kind})
        assert command.program() == own and bool(Settings(tmp_path / "data").public()["can_make_shortcut"]) is bool(own)


def test_a_mac_app_is_offered_no_shortcut_which_would_be_written_over_it(copy, tmp_path, monkeypatch):
    """The shortcut of a Mac is ~/Applications/Workroom Agent.app, and there the line has put the app itself for whoever is no administrator."""
    from sim_gui.services import updates
    from sim_gui.services.settings import Settings
    monkeypatch.setattr(updates, "bundle", lambda: {"kind": "dmg"})
    assert Settings(tmp_path / "data").public()["can_make_shortcut"] == ""


@pytest.mark.parametrize("place", ["private/var/folders/x/AppTranslocation/7F-2/d", "Volumes/Workroom Agent"])
def test_a_mac_app_that_was_not_moved_out_of_its_image_offers_no_command(copy, tmp_path, monkeypatch, place):
    resources = tmp_path / place / "Workroom Agent.app" / "Contents" / "Resources"
    monkeypatch.setattr(command, "ROOT", resources / "app")
    monkeypatch.setattr(command, "bundle", lambda: {"kind": "dmg"})
    (resources / "bin").mkdir(parents=True)
    for name in ("workroom", "workroom.cmd"):
        (resources / "bin" / name).write_bytes(b"")
    assert command.program() is None and command.state()["can"] is False


def test_the_setup_scripts_hear_it_in_words(copy, monkeypatch, capsys):
    now = {"can": True, "on": True, "other": "", "line": ""}
    monkeypatch.setattr(command, "add", lambda: dict(now))
    assert command.main(["add"]) == 0
    where, then = capsys.readouterr().out.splitlines()
    assert where == (f"{copy / 'bin'} is on your PATH now." if os.name == "nt" else f"{command.link()} leads to this copy of the app now.")
    assert then == "Open a new terminal and type workroom in any folder."
    now["line"] = "fish_add_path ~/.local/bin"
    assert command.main(["add"]) == 0 and capsys.readouterr().out.endswith("Type this once and open a new one:\n  fish_add_path ~/.local/bin\n")

    def taken():
        raise command.Taken("/home/me/.local/bin/workroom")
    monkeypatch.setattr(command, "add", taken)
    assert command.main(["add"]) == 1 and "Another program is called workroom: /home/me/.local/bin/workroom" in capsys.readouterr().err
    assert command.main([]) == 2


# What it starts --------------------------------------------------------------------------------------------
TELLS = "import json, os, sys\nprint(json.dumps([sys.argv[1:], os.getcwd(), sys.flags.ignore_environment, os.environ.get('PYTHONPATH')]))\nsys.exit(7)\n"


@pytest.fixture(params=["checkout", "build"])
def started(request, copy, tmp_path):
    """The program of bin/ with an environment of its own and a main.py that tells what it got."""
    build = request.param == "build"
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(copy / ".venv")], check=True, timeout=120)
    if build:  # its Python lies in runtime/python, and the app in app/
        if os.name == "nt":
            (copy / "runtime" / "python").mkdir(parents=True)
            shutil.copy2(copy / ".venv" / "Scripts" / "python.exe", copy / "runtime" / "python" / "python.exe")
            shutil.copy2(copy / ".venv" / "pyvenv.cfg", copy / "runtime" / "python" / "pyvenv.cfg")
            shutil.rmtree(copy / ".venv")
        else:
            (copy / "runtime").mkdir()
            (copy / ".venv").rename(copy / "runtime" / "python")
        (copy / "app").mkdir()
    (copy / "app" if build else copy).joinpath("main.py").write_text(TELLS, encoding="utf-8")
    project = tmp_path / "my project"
    project.mkdir()

    def start(program, *words):
        environment = {**os.environ, "PYTHONPATH": str(tmp_path / "theirs")}
        environment.pop("VIRTUAL_ENV", None)
        done = subprocess.run([str(program), *words], cwd=project, env=environment, capture_output=True, timeout=60)
        return done.returncode, done.stdout.decode("utf-8", "replace"), done.stderr.decode("utf-8", "replace"), project
    return start


@elsewhere
def test_it_starts_the_console_in_this_folder_with_the_words_as_they_are(copy, started, home, tmp_path):
    (tmp_path / "links").mkdir()
    (tmp_path / "links" / "workroom").symlink_to("../Workroom Agent/bin/workroom")
    command.add()
    for program in (copy / "bin" / "workroom", home / ".local" / "bin" / "workroom", tmp_path / "links" / "workroom"):
        code, said, wrong, project = started(program, *WORDS, "two\nlines")
        assert (code, wrong) == (7, "")
        assert json.loads(said) == [["--terminal", *WORDS, "two\nlines"], os.path.realpath(project), 1, str(tmp_path / "theirs")]


@windows
def test_it_starts_the_console_in_this_folder_on_windows(copy, started, tmp_path):
    plain = ["fix the tests", "100", "(c)", "--allow", "npm *", "a&b c", "Привет"]
    code, said, wrong, project = started(copy / "bin" / "workroom.cmd", *plain)
    assert (code, wrong) == (7, "")
    assert json.loads(said) == [["--terminal", *plain], str(project), 1, str(tmp_path / "theirs")]


def test_before_the_setup_it_says_what_to_run(copy, tmp_path):
    program = copy / "bin" / ("workroom.cmd" if os.name == "nt" else "workroom")
    environment = {name: value for name, value in os.environ.items() if name != "VIRTUAL_ENV"}
    done = subprocess.run([str(program)], cwd=tmp_path, env=environment, capture_output=True, text=True, timeout=30)
    assert done.returncode == 1 and done.stdout == "" and ("setup.bat" if os.name == "nt" else "setup.sh") in done.stderr and "--console" in done.stderr
