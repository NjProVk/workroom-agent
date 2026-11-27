import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tarfile

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("build_release", ROOT / "packaging" / "build_release.py")
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)


def test_windows_paths_become_placeholders():
    engine = Path(r"F:\work\agent_sim")
    text = json.dumps({"mcpServers": {
        "hasher": {"command": "python", "args": [r"F:\work\agent_sim\mcp_tools\hasher\server.py"]},
        "browser": {"command": r"F:\work\agent_sim\mcp_tools\b\.venv\Scripts\python.exe", "args": [r"f:\work\agent_sim\mcp_tools\b\server.py"]},
        "decompiler": {"command": r"F:\work\agent_sim\mcp_tools\d\Decompiler.exe", "args": []},
        "kali": {"command": "docker", "args": ["exec", "-i", "kali"]},
    }})
    portable, windows_only = build.portable_servers(text, engine)
    servers = json.loads(portable)["mcpServers"]
    assert servers["hasher"] == {"command": "{PYTHON}", "args": ["{AGENT_SIM}/mcp_tools/hasher/server.py"]}
    assert servers["browser"]["command"] == "{PYTHON}" and servers["browser"]["args"] == ["{AGENT_SIM}/mcp_tools/b/server.py"]
    assert servers["decompiler"]["command"] == "{AGENT_SIM}/mcp_tools/d/Decompiler.exe"
    assert servers["kali"] == {"command": "docker", "args": ["exec", "-i", "kali"]}
    assert windows_only == ["decompiler"]


def test_keys_are_blanked_but_token_limits_stay():
    config = "[agent_sim]\napi_key = sk-live\nopenrouter_api_key=abc\nmodel_context_tokens = 200000\nembed_model = nomic\n"
    cleaned = build.SECRET_KEY.sub(r"\1", config)
    assert "sk-live" not in cleaned and "abc" not in cleaned
    assert "model_context_tokens = 200000" in cleaned and "embed_model = nomic" in cleaned


def test_linux_scripts_use_unix_line_endings():
    for script in (ROOT / "packaging" / "linux").glob("*.sh"):
        assert b"\r\n" not in script.read_bytes(), script.name


def members(path):
    """name -> (bytes, mode) for every regular file, in archive order."""
    with tarfile.open(path) as tar:
        return {member.name: (tar.extractfile(member).read(), member.mode) for member in tar if member.isfile()}


def check_manifest(found):
    names = list(found)
    assert names[-1] == "AgentSim/MANIFEST.json"
    manifest = json.loads(found["AgentSim/MANIFEST.json"][0])
    listed = manifest["files"]
    assert "MANIFEST.json" not in listed
    assert set(listed) == {name.removeprefix("AgentSim/") for name in names[:-1]}
    for name, (data, mode) in found.items():
        rel = name.removeprefix("AgentSim/")
        if rel != "MANIFEST.json":
            assert listed[rel] == {"sha256": hashlib.sha256(data).hexdigest(), "size": len(data),
                                   **({"x": True} if mode & 0o111 else {})}, rel
    return manifest


def test_manifest_hashes_the_bytes_that_were_packed(tmp_path):
    script = tmp_path / "run.sh"
    script.write_bytes(b"#!/bin/sh\r\necho hi\r\n")
    plain = tmp_path / "data.bin"
    plain.write_bytes(bytes(range(256)) * 9000)  # bigger than one copy buffer
    archive = build.Archive(tmp_path / "out.tar.gz")
    archive.add_file("run.sh", script)
    archive.add_file("agent_sim/data.bin", plain)
    archive.add_bytes("agent_sim/config.ini", "[a]\r\napi_key =\r\n")
    archive.add_manifest("1.2.3", "out.tar.gz")
    archive.close()
    found = members(tmp_path / "out.tar.gz")
    manifest = check_manifest(found)
    assert manifest["version"] == "1.2.3" and manifest["archive"] == "out.tar.gz" and manifest["built"]
    assert manifest["files"]["run.sh"] == {"sha256": hashlib.sha256(b"#!/bin/sh\necho hi\n").hexdigest(), "size": 18, "x": True}
    assert manifest["files"]["agent_sim/config.ini"]["sha256"] == hashlib.sha256(b"[a]\napi_key =\n").hexdigest()


def test_release_archive_has_manifest_and_updater(tmp_path):
    engine = tmp_path / "agent_sim"
    (engine / "core").mkdir(parents=True)
    (engine / "core" / "stream.py").write_text("print('engine')\n", encoding="utf-8")
    (engine / "config.ini").write_text("[agent_sim]\napi_key = sk-secret\nmodel = x\n", encoding="utf-8")
    (engine / "mcp_servers.json").write_text(json.dumps({"mcpServers": {"hasher": {
        "command": "python", "args": [str(engine / "mcp_tools" / "hasher" / "server.py")]}}}), encoding="utf-8")
    output = tmp_path / "dist"
    run = subprocess.run([sys.executable, str(ROOT / "packaging" / "build_release.py"), "--engine", str(engine),
                          "--output", str(output)], capture_output=True, text=True, timeout=300)
    assert run.returncode == 0, run.stdout + run.stderr
    [archive] = output.glob("AgentSim-*-linux-*.tar.gz")
    found = members(archive)
    manifest = check_manifest(found)
    assert manifest["archive"] == archive.name
    for script in ("install.sh", "start.sh", "update.sh", "uninstall.sh"):
        data, mode = found[f"AgentSim/{script}"]
        assert mode & 0o777 == 0o755 and b"\r\n" not in data, script
    assert "AgentSim/agent_sim_gui/packaging/linux/updater.py" in found
    servers = found["AgentSim/agent_sim/mcp_servers.json"][0].decode()
    assert "{AGENT_SIM}/mcp_tools/hasher/server.py" in servers and "{PYTHON}" in servers
    assert b"sk-secret" not in found["AgentSim/agent_sim/config.ini"][0]
