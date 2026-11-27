"""The Linux updater: decision table, placeholders, permissions, backups and rollback, window."""
from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import time

import pytest

ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # dataclasses look their module up while the class is built
    spec.loader.exec_module(module)
    return module


updater = load("agentsim_updater", ROOT / "packaging" / "linux" / "updater.py")
build = load("agentsim_build_release", ROOT / "packaging" / "build_release.py")

SERVERS_V1 = {"mcpServers": {"hasher": {"command": "{PYTHON}", "args": ["{AGENT_SIM}/mcp_tools/hasher/server.py"]}}}
SERVERS_V2 = {"mcpServers": {**SERVERS_V1["mcpServers"],
                             "pdf": {"command": "{PYTHON}", "args": ["{AGENT_SIM}/mcp_tools/pdf/server.py"]}}}


def servers(data):
    return (json.dumps(data, indent=2) + "\n").encode()


def version_files(version, **changes):
    files = {
        "agent_sim_gui/main.py": b"print('agent sim')\n",
        "agent_sim_gui/pyproject.toml": f'[project]\nname = "agent-sim-desktop"\nversion = "{version}"\n'.encode(),
        "agent_sim_gui/requirements.txt": b"PySide6\n",
        "agent_sim/core/stream.py": b"stream v1\n",
        "agent_sim/core/same.py": b"same in both\n",
        "agent_sim/config.ini": b"[agent_sim]\napi_key =\nmodel = a\n",
        "agent_sim/custom.py": b"untouched upstream\n",
        "agent_sim/gone.py": b"only in v1\n",
        "agent_sim/gone_edited.py": b"only in v1, edited by you\n",
        "agent_sim/deleted.py": b"you delete this\n",
        "agent_sim/already.py": b"already v1\n",
        "agent_sim/mcp_servers.json": servers(SERVERS_V1),
        "install.sh": b"#!/usr/bin/env bash\necho v1\n",
    }
    files.update(changes)
    return {rel: data for rel, data in files.items() if data is not None}


V2_CHANGES = {
    "agent_sim/core/stream.py": b"stream v2\n",
    "agent_sim/config.ini": b"[agent_sim]\napi_key =\nmodel = b\n",
    "agent_sim/gone.py": None,
    "agent_sim/gone_edited.py": None,
    "agent_sim/deleted.py": b"you delete this, v2\n",
    "agent_sim/already.py": b"already v2\n",
    "agent_sim/new.py": b"new in v2\n",
    "agent_sim/new_clash.py": b"new in v2, you have your own\n",
    "agent_sim/new_same.py": b"new in v2, you have the same\n",
    "agent_sim/mcp_servers.json": servers(SERVERS_V2),
    "install.sh": b"#!/usr/bin/env bash\necho v2\n",
    "data-import/settings.json": b"{}\n",
    "agent_sim/__pycache__/stream.cpython-312.pyc": b"cache",
    "agent_sim_gui/.venv/bin/activate": b"never shipped\n",
}


def make_archive(path, files, manifest=True, version="1.0.0"):
    """A small AgentSim-*.tar.gz: written by the real Archive class, or by plain tarfile (old format)."""
    if manifest:
        archive = build.Archive(path)
        for rel, data in files.items():
            archive.add_bytes(rel, data, executable=rel.endswith(".sh"))
        archive.add_manifest(version, path.name)
        archive.close()
        return path
    with tarfile.open(path, "w:gz") as tar:
        for rel, data in files.items():
            info = tarfile.TarInfo(f"AgentSim/{rel}")
            info.size, info.mode = len(data), 0o755 if rel.endswith(".sh") else 0o644
            tar.addfile(info, io.BytesIO(data))
    return path


def quote(value):
    return json.dumps(value)[1:-1]


def install(archive, root):
    """Unpack like tar and fill in paths like install.sh does."""
    root.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive) as tar:
        for member in tar:
            rel = member.name.split("/", 1)[1]
            target = root / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(tar.extractfile(member).read())
            os.chmod(target, 0o755 if member.mode & 0o111 else 0o644)
    path = root / "agent_sim" / "mcp_servers.json"
    text = path.read_bytes().decode("utf-8").replace("{AGENT_SIM}", quote(str(root / "agent_sim"))).replace(
        "{PYTHON}", quote(str(root / "agent_sim_gui" / ".venv" / "bin" / "python")))
    path.write_bytes(text.encode("utf-8"))
    venv = root / "agent_sim_gui" / ".venv" / "bin"
    venv.mkdir(parents=True, exist_ok=True)
    (venv / "python").write_bytes(b"#!/bin/sh\n")
    return root


def personalize(root):
    """What a person does after installing."""
    (root / "agent_sim" / "config.ini").write_bytes(b"[agent_sim]\napi_key = mine\nmodel = a\n")
    (root / "agent_sim" / "custom.py").write_bytes(b"my own version\n")
    (root / "agent_sim" / "gone_edited.py").write_bytes(b"edited by me\n")
    (root / "agent_sim" / "new_clash.py").write_bytes(b"my file with the same name\n")
    (root / "agent_sim" / "new_same.py").write_bytes(b"new in v2, you have the same\n")
    (root / "agent_sim" / "already.py").write_bytes(b"already v2\n")
    (root / "agent_sim" / "deleted.py").unlink()
    (root / "agent_sim" / "my_notes.txt").write_bytes(b"not part of any archive\n")


def tree(root):
    """Every file under root except backups, as bytes."""
    found = {}
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        if path.is_file() and not rel.startswith(updater.BACKUPS + "/"):
            found[rel] = path.read_bytes()
    return found


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    v1 = make_archive(tmp_path / "AgentSim-1.0.0-linux-20261101.tar.gz", version_files("1.0.0"), version="1.0.0")
    v2 = make_archive(tmp_path / "AgentSim-2.0.0-linux-20261111.tar.gz", version_files("2.0.0", **V2_CHANGES), version="2.0.0")
    root = install(v1, tmp_path / "AgentSim")
    personalize(root)
    return root, v1, v2


EXPECTED = {
    "agent_sim/core/stream.py": "update",
    "agent_sim/core/same.py": "same",
    "agent_sim/config.ini": "conflict",
    "agent_sim/custom.py": "custom",
    "agent_sim/gone.py": "remove",
    "agent_sim/gone_edited.py": "conflict",
    "agent_sim/new.py": "add",
    "agent_sim/new_clash.py": "conflict",
    "agent_sim/new_same.py": "same",
    "agent_sim/deleted.py": "deleted",
    "agent_sim/already.py": "same",
    "agent_sim/mcp_servers.json": "update",
    "install.sh": "update",
    "agent_sim_gui/pyproject.toml": "update",
    "agent_sim_gui/main.py": "same",
    "agent_sim_gui/requirements.txt": "same",
}


def kinds(plan):
    return {item.path: item.kind for item in plan.items}


def test_decision_table(setup):
    root, v1, v2 = setup
    plan = updater.make_plan(root, updater.read_archive(v1), updater.read_archive(v2))
    assert kinds(plan) == EXPECTED  # nothing from .venv, data-import, __pycache__ or my_notes.txt
    assert plan.newer and not plan.warnings
    groups = {name: [item.path for item in plan.group(name)] for name, _ in updater.GROUPS}
    assert set(groups["modified"]) == {"agent_sim/config.ini", "agent_sim/custom.py", "agent_sim/gone_edited.py",
                                       "agent_sim/new_clash.py"}
    assert groups["deleted"] == ["agent_sim/deleted.py"] and groups["remove"] == ["agent_sim/gone.py"]


def test_update_keeps_your_files_and_rollback_restores_everything(setup):
    root, v1, v2 = setup
    before = tree(root)
    plan = updater.make_plan(root, updater.read_archive(v1), updater.read_archive(v2))
    result = updater.apply(plan, log=lambda line: None)

    assert (root / "agent_sim/core/stream.py").read_bytes() == b"stream v2\n"
    assert (root / "agent_sim/new.py").read_bytes() == b"new in v2\n"
    assert (root / "install.sh").read_bytes() == b"#!/usr/bin/env bash\necho v2\n"
    assert not (root / "agent_sim/gone.py").exists()
    for rel in ("agent_sim/config.ini", "agent_sim/custom.py", "agent_sim/gone_edited.py", "agent_sim/new_clash.py",
                "agent_sim/my_notes.txt", "agent_sim_gui/.venv/bin/python"):
        assert (root / rel).read_bytes() == before[rel], rel
    assert not (root / "agent_sim/deleted.py").exists()
    assert not (root / "data-import").exists() and not (root / "agent_sim/__pycache__").exists()
    assert not (root / "agent_sim_gui/.venv/bin/activate").exists()

    servers_now = json.loads((root / "agent_sim/mcp_servers.json").read_text(encoding="utf-8"))
    engine = str(root / "agent_sim")
    assert servers_now["mcpServers"]["pdf"]["args"] == [engine + "/mcp_tools/pdf/server.py"]
    assert servers_now["mcpServers"]["pdf"]["command"] == str(root / "agent_sim_gui" / ".venv" / "bin" / "python")

    snapshot = json.loads((root / updater.SNAPSHOT).read_text(encoding="utf-8"))
    assert snapshot["version"] == "2.0.0" and snapshot["source"] == "update"
    assert snapshot["files"]["agent_sim/new.py"]["sha256"] == hashlib.sha256(b"new in v2\n").hexdigest()
    manifest = json.loads((root / updater.MANIFEST).read_text(encoding="utf-8"))
    assert manifest["version"] == "2.0.0" and manifest["files"] == snapshot["files"]

    journal = json.loads((result.backup / "journal.json").read_text(encoding="utf-8"))
    assert journal["status"] == "done" and journal["to"]["version"] == "2.0.0"
    assert set(journal["removed"]) == {"agent_sim/gone.py"}
    assert {"agent_sim/new.py", updater.SNAPSHOT} <= set(journal["added"])
    assert {"agent_sim/core/stream.py", "agent_sim/mcp_servers.json", "install.sh"} <= set(journal["replaced"])
    assert (result.backup / "agent_sim/gone.py").read_bytes() == b"only in v1\n"
    assert set(result.kept) == {"agent_sim/config.ini", "agent_sim/custom.py", "agent_sim/gone_edited.py",
                                "agent_sim/new_clash.py"}
    assert result.deps == []

    # A second check finds nothing left to do.
    again = updater.make_plan(root, updater.resolve_base(root), updater.read_archive(v2))
    assert not again.group("update") and not again.group("add") and not again.group("remove")

    updater.rollback(root, log=lambda line: None)
    assert tree(root) == before
    assert json.loads((result.backup / "journal.json").read_text(encoding="utf-8"))["status"] == "rolled_back"
    assert updater.last_update(root) is None


def test_options_overwrite_save_new_and_restore(setup):
    root, v1, v2 = setup
    before = tree(root)
    plan = updater.make_plan(root, updater.read_archive(v1), updater.read_archive(v2))
    options = updater.Options({"agent_sim/config.ini", "agent_sim/gone_edited.py"}, save_new=True, restore_deleted=True)
    result = updater.apply(plan, options, log=lambda line: None)
    assert (root / "agent_sim/config.ini").read_bytes() == b"[agent_sim]\napi_key =\nmodel = b\n"
    assert (result.backup / "agent_sim/config.ini").read_bytes() == before["agent_sim/config.ini"]
    assert not (root / "agent_sim/gone_edited.py").exists()
    assert (root / "agent_sim/new_clash.py.new").read_bytes() == b"new in v2, you have your own\n"
    assert (root / "agent_sim/new_clash.py").read_bytes() == before["agent_sim/new_clash.py"]
    assert not (root / "agent_sim/config.ini.new").exists()  # overwritten instead
    assert not (root / "agent_sim/custom.py.new").exists()  # unchanged upstream: nothing new to offer
    assert (root / "agent_sim/deleted.py").read_bytes() == b"you delete this, v2\n"
    updater.rollback(root, log=lambda line: None)
    assert tree(root) == before


def test_template_filled_in_by_install_counts_as_unchanged(setup):
    root, v1, _ = setup
    plan = updater.make_plan(root, updater.read_archive(v1), updater.read_archive(v1))
    assert kinds(plan)["agent_sim/mcp_servers.json"] == "same"
    assert not plan.newer and "не новее" in plan.warnings[0]
    servers_path = root / "agent_sim/mcp_servers.json"
    data = json.loads(servers_path.read_text(encoding="utf-8"))
    data["mcpServers"]["mine"] = {"command": "node", "args": ["server.js"]}
    servers_path.write_text(json.dumps(data), encoding="utf-8")
    assert kinds(updater.make_plan(root, updater.read_archive(v1), updater.read_archive(v1)))[
        "agent_sim/mcp_servers.json"] == "custom"


def test_placeholders_round_trip_with_odd_paths(tmp_path):
    root = tmp_path / "Агент Sim's \"folder\""
    filled = updater.fill(servers(SERVERS_V2), root)
    assert b"{AGENT_SIM}" not in filled and b"{PYTHON}" not in filled
    assert json.loads(filled)["mcpServers"]["pdf"]["args"] == [str(root / "agent_sim") + "/mcp_tools/pdf/server.py"]
    assert updater.unfill(filled, root) == servers(SERVERS_V2)
    assert updater.fill(b"no markers\r\n", root) == b"no markers\r\n"


def test_old_archive_without_manifest(setup, tmp_path):
    root, v1, v2 = setup
    old = make_archive(tmp_path / "AgentSim-1.0.0-linux-20261101-old.tar.gz", version_files("1.0.0"), manifest=False)
    source = updater.read_archive(old)
    assert source.manifest is None and source.version == "1.0.0" and source.built == "2026-11-01"
    assert source.files["install.sh"].executable and not source.files["agent_sim/core/stream.py"].executable
    assert {rel: entry.sha256 for rel, entry in source.files.items()} == {
        rel: entry.sha256 for rel, entry in updater.read_archive(v1).files.items()}
    assert kinds(updater.make_plan(root, source, updater.read_archive(v2))) == EXPECTED
    new_old_format = make_archive(tmp_path / "AgentSim-2.0.0-linux-20261111-old.tar.gz",
                                  version_files("2.0.0", **V2_CHANGES), manifest=False)
    assert kinds(updater.make_plan(root, source, updater.read_archive(new_old_format))) == EXPECTED


def test_snapshot_stands_in_for_the_old_archive(setup):
    root, v1, v2 = setup
    with pytest.raises(updater.UpdateError, match="снимка установки"):
        updater.resolve_base(root)
    target = updater.write_snapshot(root, log=lambda line: None)
    snapshot = json.loads(target.read_text(encoding="utf-8"))
    assert snapshot["source"] == "manifest" and snapshot["archive"] == v1.name
    first = target.read_bytes()
    updater.write_snapshot(root, log=lambda line: None)
    assert target.read_bytes() == first  # a rerun of install.sh keeps it
    base = updater.resolve_base(root)
    assert base.kind == "snapshot" and "снимок установки" in base.label()
    assert kinds(updater.make_plan(root, base, updater.read_archive(v2))) == EXPECTED
    # The explicit old archive still wins, with a warning when it does not match the snapshot.
    other = make_archive(root.parent / "AgentSim-0.9.0-linux-20261020.tar.gz",
                         version_files("0.9.0", **{"agent_sim/core/same.py": b"older\n"}), version="0.9.0")
    plan = updater.make_plan(root, updater.read_archive(other), updater.read_archive(v2))
    assert any("не совпадает со снимком" in warning for warning in plan.warnings)


def test_snapshot_from_disk_holds_placeholders(tmp_path):
    old = make_archive(tmp_path / "AgentSim-1.0.0-linux-20261101.tar.gz", version_files("1.0.0"), manifest=False)
    root = install(old, tmp_path / "AgentSim")
    (root / ".update-backups" / "x").mkdir(parents=True)
    (root / ".update-backups" / "x" / "junk.txt").write_bytes(b"ignored")
    updater.write_snapshot(root, log=lambda line: None)
    snapshot = updater.read_snapshot(root)
    assert snapshot.manifest["source"] == "disk" and snapshot.version == "1.0.0"
    expected = {rel: entry.sha256 for rel, entry in updater.read_archive(old).files.items()}
    assert {rel: entry.sha256 for rel, entry in snapshot.files.items()} == expected


def test_executable_bit_and_modes(setup, monkeypatch):
    root, v1, v2 = setup
    modes = {}
    original = updater.write_atomic

    def recording(target, chunks, mode, expected=None):
        modes[Path(target).relative_to(root).as_posix()] = mode
        return original(target, chunks, mode, expected)

    monkeypatch.setattr(updater, "write_atomic", recording)
    plan = updater.make_plan(root, updater.read_archive(v1), updater.read_archive(v2))
    assert plan.new.files["install.sh"].executable
    updater.apply(plan, log=lambda line: None)
    assert modes["install.sh"] == 0o755
    assert modes["agent_sim/new.py"] == 0o644
    if os.name == "posix":
        assert (root / "install.sh").stat().st_mode & 0o777 == 0o755
        assert (root / "agent_sim/new.py").stat().st_mode & 0o777 == 0o644


def test_failure_halfway_puts_everything_back(setup, monkeypatch):
    root, v1, v2 = setup
    before = tree(root)
    plan = updater.make_plan(root, updater.read_archive(v1), updater.read_archive(v2))
    original, calls = updater.Journal.write, []

    def flaky(self, rel, handle, entry, template):
        calls.append(rel)
        if len(calls) == 3:
            raise OSError("disk full")
        return original(self, rel, handle, entry, template)

    monkeypatch.setattr(updater.Journal, "write", flaky)
    with pytest.raises(OSError, match="disk full"):
        updater.apply(plan, log=lambda line: None)
    assert tree(root) == before
    folder = updater.backups(root)[0]
    assert json.loads((folder / "journal.json").read_text(encoding="utf-8"))["status"] == "rolled_back"
    assert updater.last_update(root) is None


def test_interrupted_update_can_be_undone_from_the_log(setup, monkeypatch):
    root, v1, v2 = setup
    before = tree(root)
    plan = updater.make_plan(root, updater.read_archive(v1), updater.read_archive(v2))
    monkeypatch.setattr(updater, "undo", lambda *args, **kwargs: None)  # as if the process was killed

    def killed(self, status, error=None):
        raise KeyboardInterrupt

    monkeypatch.setattr(updater.Journal, "finish", killed)
    with pytest.raises(KeyboardInterrupt):
        updater.apply(plan, log=lambda line: None)
    monkeypatch.undo()
    folder, data = updater.last_update(root)
    assert data["status"] == "in_progress" and "agent_sim/new.py" in data["added"]
    updater.rollback(root, log=lambda line: None)
    assert tree(root) == before


def test_rollback_keeps_edits_made_after_the_update(setup):
    root, v1, v2 = setup
    plan = updater.make_plan(root, updater.read_archive(v1), updater.read_archive(v2))
    updater.apply(plan, log=lambda line: None)
    (root / "agent_sim/core/stream.py").write_bytes(b"stream v2 plus my fix\n")
    (root / "agent_sim/new.py").write_bytes(b"new in v2 plus my fix\n")
    result = updater.rollback(root, log=lambda line: None)
    assert (root / "agent_sim/core/stream.py").read_bytes() == b"stream v1\n"
    assert not (root / "agent_sim/new.py").exists()
    kept = result.backup / updater.KEPT_COPIES
    assert (kept / "agent_sim/core/stream.py").read_bytes() == b"stream v2 plus my fix\n"
    assert (kept / "agent_sim/new.py").read_bytes() == b"new in v2 plus my fix\n"
    assert set(result.saved) == {"agent_sim/core/stream.py", "agent_sim/new.py"}


def test_file_edited_after_the_check_is_left_alone(setup):
    root, v1, v2 = setup
    plan = updater.make_plan(root, updater.read_archive(v1), updater.read_archive(v2))
    (root / "agent_sim/core/stream.py").write_bytes(b"edited between check and update\n")
    (root / "agent_sim/new.py").write_bytes(b"created between check and update\n")
    result = updater.apply(plan, log=lambda line: None)
    assert (root / "agent_sim/core/stream.py").read_bytes() == b"edited between check and update\n"
    assert (root / "agent_sim/new.py").read_bytes() == b"created between check and update\n"
    assert set(result.skipped) == {"agent_sim/core/stream.py", "agent_sim/new.py"}


def test_only_three_backups_are_kept(setup, tmp_path):
    root, v1, v2 = setup
    for stamp in ("20260101-000000", "20260102-000000", "20260103-000000", "20260104-000000"):
        (root / updater.BACKUPS / stamp).mkdir(parents=True)
    (root / updater.BACKUPS / "my-own-folder").mkdir()
    updater.apply(updater.make_plan(root, updater.read_archive(v1), updater.read_archive(v2)), log=lambda line: None)
    names = sorted(path.name for path in (root / updater.BACKUPS).iterdir())
    assert len(names) == 4 and "my-own-folder" in names and "20260104-000000" in names
    assert "20260101-000000" not in names and "20260102-000000" not in names


def test_dependencies_are_offered_when_requirements_change(setup, tmp_path):
    root, v1, _ = setup
    v3 = make_archive(tmp_path / "AgentSim-3.0.0-linux-20261112.tar.gz",
                      version_files("3.0.0", **{"agent_sim_gui/requirements.txt": b"PySide6\nrich\n",
                                                "agent_sim/mcp_tools/browser_tools/NewEngineBrowser/src/x.py": b"x\n"}),
                      version="3.0.0")
    result = updater.apply(updater.make_plan(root, updater.read_archive(v1), updater.read_archive(v3)), log=lambda line: None)
    assert result.deps == ["agent_sim/mcp_tools/browser_tools/NewEngineBrowser/src/x.py", "agent_sim_gui/requirements.txt"]
    assert updater.deps_command(root)[-1].endswith("requirements-engine.txt")  # this install.sh has no --deps-only
    (root / "install.sh").write_bytes(b"#!/usr/bin/env bash\n# --deps-only\n")
    assert updater.deps_command(root) == ["bash", str(root / "install.sh"), "--deps-only"]


def test_archives_are_checked(tmp_path):
    other = make_archive(tmp_path / "Other.tar.gz", {"agent_sim/core/stream.py": b"x"}, manifest=False)
    with pytest.raises(updater.UpdateError, match="не архив Workroom Agent"):
        updater.read_archive(other)
    with pytest.raises(updater.UpdateError, match="не найден"):
        updater.read_archive(tmp_path / "missing.tar.gz")
    (tmp_path / "broken.tar.gz").write_bytes(b"not a tar at all")
    with pytest.raises(updater.UpdateError, match="Не читается"):
        updater.read_archive(tmp_path / "broken.tar.gz")
    good = version_files("1.0.0")
    archive = build.Archive(tmp_path / "AgentSim-1.0.0-linux-20261101.tar.gz")
    for rel, data in good.items():
        archive.add_bytes(rel, data)
    archive.manifest["agent_sim/core/stream.py"]["sha256"] = "0" * 64
    archive.add_manifest("1.0.0", "x")
    archive.close()
    with pytest.raises(updater.UpdateError, match="повреждён"):
        updater.read_archive(tmp_path / "AgentSim-1.0.0-linux-20261101.tar.gz")


def test_member_paths_and_ignored_paths():
    assert updater.member_path("AgentSim/agent_sim/x.py") == "agent_sim/x.py"
    assert updater.member_path("./AgentSim/./a//b") == "a/b"
    for unsafe in ("AgentSim/../etc/passwd", "/AgentSim/x", "Other/x", "AgentSim", "AgentSim/a/../../b"):
        assert updater.member_path(unsafe) is None, unsafe
    for ignored in ("agent_sim_gui/.venv/bin/python", ".agentsim/installed.json", ".update-backups/1/x",
                    "data-import/settings.json", "agent_sim/__pycache__/a.pyc", "MANIFEST.json"):
        assert not updater.managed(ignored), ignored
    assert updater.managed("agent_sim/core/stream.py") and updater.managed("install.sh")


def test_cli_update_and_rollback(setup, capsys):
    root, v1, v2 = setup
    before = tree(root)
    code = updater.main(["--cli", "--root", str(root), "--old", str(v1), "--new", str(v2), "--yes", "--no-deps",
                         "--overwrite", "agent_sim/custom.py", "--overwrite", "agent_sim/core/same.py"])
    out = capsys.readouterr().out
    assert code == 0, out
    assert "Будут обновлены: 4" in out and "Изменены тобой — не трогаю: 4" in out and "Готово" in out
    assert "agent_sim/core/same.py: это не изменённый тобой файл" in out
    assert (root / "agent_sim/custom.py").read_bytes() == b"untouched upstream\n"
    assert (root / "agent_sim/config.ini").read_bytes() == before["agent_sim/config.ini"]
    assert updater.main(["--cli", "--root", str(root), "--rollback", "--yes"]) == 0
    assert tree(root) == before
    assert updater.main(["--cli", "--root", str(root), "--rollback", "--yes"]) == 1  # nothing left to undo


def test_cli_without_confirmation_changes_nothing(setup, monkeypatch, capsys):
    root, v1, v2 = setup
    before = tree(root)
    monkeypatch.setattr("builtins.input", lambda prompt: "n")
    assert updater.main(["--cli", "--root", str(root), "--old", str(v1), "--new", str(v2)]) == 2
    assert tree(root) == before and not (root / updater.BACKUPS).exists()


def spin(app, predicate, timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return
        time.sleep(0.01)
    raise AssertionError("the window did not finish in time")


def test_window_checks_updates_and_rolls_back(tmp_path):
    """The window runs in its own process: Qt objects other tests leave in a shared QApplication can abort
    the event loop it pumps, and a QCoreApplication made by an earlier test cannot host widgets."""
    pytest.importorskip("PySide6.QtWidgets")
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"}
    run = subprocess.run([sys.executable, __file__, "--window-scenario", str(tmp_path)], capture_output=True,
                         encoding="utf-8", errors="replace", env=env, timeout=180)
    assert run.returncode == 0 and "window scenario passed" in run.stdout, run.stdout + run.stderr


def window_scenario(base):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    os.environ["XDG_DATA_HOME"] = str(base / "xdg")
    app = QApplication([])
    v1 = make_archive(base / "AgentSim-1.0.0-linux-20261101.tar.gz", version_files("1.0.0"), version="1.0.0")
    v2 = make_archive(base / "AgentSim-2.0.0-linux-20261111.tar.gz", version_files("2.0.0", **V2_CHANGES), version="2.0.0")
    root = install(v1, base / "AgentSim")
    personalize(root)
    before = tree(root)
    done = lambda: window.thread is None and not window.busy()  # noqa: E731 - the finished signal has been handled
    updater.write_snapshot(root, log=lambda line: None)
    window = updater.create_window(root, None, v2)
    warnings, questions = [], []
    window.warn = warnings.append
    window.ask = lambda text: questions.append(text) or True
    assert "снимок установки" in window.old_hint.text() and "1.0.0" in window.old_hint.text()
    assert not window.update_button.isEnabled() and not window.rollback_button.isEnabled()

    window.check()
    spin(app, done)
    assert not warnings, warnings
    titles = [window.tree.topLevelItem(index).text(0) for index in range(window.tree.topLevelItemCount())]
    assert titles == ["Будут обновлены (4)", "Новые файлы (1)", "Удалены в новой версии (1)",
                      "Изменены тобой — не трогаю (4)", "Удалены тобой (1)", "Без изменений (5)"]
    assert not window.tree.topLevelItem(5).isExpanded() and window.tree.topLevelItem(0).isExpanded()
    assert set(window.conflicts) == {"agent_sim/config.ini", "agent_sim/custom.py", "agent_sim/gone_edited.py",
                                     "agent_sim/new_clash.py"}
    assert window.update_button.isEnabled()

    window.conflicts["agent_sim/config.ini"].setCheckState(2, Qt.CheckState.Checked)
    window.restore.setChecked(True)
    window.start_update()
    spin(app, done)
    assert not warnings, warnings
    assert any("Перезаписать изменённые тобой файлы (1)" in question for question in questions)
    assert (root / "agent_sim/config.ini").read_bytes() == b"[agent_sim]\napi_key =\nmodel = b\n"
    assert (root / "agent_sim/deleted.py").exists()
    assert (root / "agent_sim/custom.py").read_bytes() == before["agent_sim/custom.py"]
    assert "Готово" in window.summary.text() and not window.update_button.isEnabled()
    assert window.rollback_button.isEnabled() and "2.0.0" in window.old_hint.text()

    window.start_rollback()
    spin(app, done)
    assert not warnings, warnings
    assert tree(root) == {**before, updater.SNAPSHOT: tree(root)[updater.SNAPSHOT]}
    assert json.loads((root / updater.SNAPSHOT).read_text(encoding="utf-8"))["version"] == "1.0.0"
    assert "Откат готов" in window.summary.text() and not window.rollback_button.isEnabled()
    window.close()
    print("window scenario passed")


if __name__ == "__main__" and sys.argv[1:2] == ["--window-scenario"]:
    window_scenario(Path(sys.argv[2]))
