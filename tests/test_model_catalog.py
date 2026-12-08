"""Settings -> Model servers: an engine's program and models found on this computer
(sim_gui/services/model_catalog.py), only by reading and by Strata's commands that change nothing."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from sim_gui.services import model_catalog


def touch(path: Path, size: int = 10) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as handle:
        handle.truncate(size)
    return path


def test_a_program_is_found_where_its_installer_puts_it_when_the_system_does_not_know_it(tmp_path, monkeypatch):
    monkeypatch.setattr(model_catalog, "WINDOWS", True)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setattr(model_catalog.shutil, "which", lambda name: None)
    control = tmp_path / "local" / "Strata" / "components" / "control"
    older, newer = touch(control / "0.1.75.0" / "bin" / "strata.cmd"), touch(control / "0.1.75.2" / "bin" / "strata.cmd")
    found = model_catalog.find_programs("strata", "strata")
    # "strata" is not on PATH: the profile's command would not run; the installs are offered, newest first.
    assert found["program"] == "strata" and found["resolved"] == ""
    assert found["found"][:2] == [str(newer), str(older)]
    # A path that is there is the program itself; a name on PATH is found there.
    assert model_catalog.find_programs("strata", str(older))["resolved"] == str(older)
    monkeypatch.setattr(model_catalog.shutil, "which", lambda name: str(newer) if name == "strata" else None)
    assert model_catalog.find_programs("strata", "")["resolved"] == os.path.realpath(str(newer))
    # Only a program named strata is asked anything, whatever the page sends.
    other = str(touch(tmp_path / "other" / "calc.exe"))
    assert Path(model_catalog.strata_program(other)).stem == "strata"
    assert model_catalog.strata_program(str(older)) == str(older)
    monkeypatch.setattr(model_catalog.shutil, "which", lambda name: None)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "empty"))
    with pytest.raises(ValueError):
        model_catalog.strata_program(other)


def test_strata_is_asked_through_the_python_beside_its_launcher(tmp_path, monkeypatch):
    monkeypatch.setattr(model_catalog, "WINDOWS", True)
    root = tmp_path / "control"
    launcher = touch(root / "bin" / "strata.cmd")
    assert model_catalog.strata_argv(str(launcher)) == [str(launcher)]  # no Python beside it: the launcher itself
    python, script = touch(root / "python" / "python.exe"), touch(root / "strata.py")
    # A path with % or ^ in it reaches Strata as it is, not through cmd.exe.
    assert model_catalog.strata_argv(str(launcher)) == [str(python), str(script)]


def test_model_files_are_listed_one_row_a_model_with_the_vision_part_beside_it(tmp_path, monkeypatch):
    monkeypatch.setattr(model_catalog, "SMALL", 100)
    models = tmp_path / "models"
    plain = touch(models / "Qwen3-VL-8B-GGUF" / "Qwen3-VL-8B-Q4_K_M.gguf", 500)
    vision = touch(models / "Qwen3-VL-8B-GGUF" / "mmproj-Qwen3-VL-8B-F16.gguf", 300)
    first = touch(models / "Big-GGUF" / "Big-UD-Q6_K_XL-00001-of-00002.gguf", 400)
    touch(models / "Big-GGUF" / "Big-UD-Q6_K_XL-00002-of-00002.gguf", 600)
    touch(models / "prepared" / "trunk.gguf", 900)  # what Strata prepared from a model: not one to start
    touch(models / "vocab" / "ggml-vocab.gguf", 50)  # a vocabulary, not a model
    hub = tmp_path / "hub"
    cached = touch(hub / "models--unsloth--Gemma-GGUF" / "snapshots" / "abc123" / "gemma-Q8_0.gguf", 700)
    rows = model_catalog.gguf_files([models, hub, models])
    by = {row["label"]: row for row in rows}
    assert set(by) == {"Qwen3-VL-8B-Q4_K_M", "Big-UD-Q6_K_XL", "gemma-Q8_0"}
    assert by["Qwen3-VL-8B-Q4_K_M"]["value"] == str(plain) and by["Qwen3-VL-8B-Q4_K_M"]["vision"] == str(vision)
    # A split model: its first part, with the size of all its parts.
    assert by["Big-UD-Q6_K_XL"]["value"] == str(first) and by["Big-UD-Q6_K_XL"]["size"] == 1000 and by["Big-UD-Q6_K_XL"]["vision"] == ""
    # Hugging Face's cache says which repository a file came from.
    assert by["gemma-Q8_0"]["value"] == str(cached) and by["gemma-Q8_0"]["where"] == "unsloth/Gemma-GGUF"
    # The folders a profile uses are looked in with their neighbours.
    roots = model_catalog.model_roots([str(plain)])
    assert roots[:2] == [models, plain.parent]


def test_ollama_models_are_read_from_its_manifests(tmp_path, monkeypatch):
    monkeypatch.setenv("OLLAMA_MODELS", str(tmp_path / "ollama"))
    manifests = tmp_path / "ollama" / "manifests"

    def manifest(path, layers):
        target = manifests / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps({"schemaVersion": 2, "config": {"size": 300}, "layers": layers}), encoding="utf-8")
    manifest("registry.ollama.ai/library/qwen3-vl/8b", [{"mediaType": "application/vnd.ollama.image.model", "size": 5 * 2 ** 30},
                                                        {"mediaType": "application/vnd.ollama.image.projector", "size": 2 ** 29}])
    manifest("registry.ollama.ai/library/glm-5.2/cloud", [])
    manifest("hf.co/unsloth/Qwen3-GGUF/Q4_K_M", [{"mediaType": "application/vnd.ollama.image.model", "size": 2 ** 30}])
    rows = model_catalog.ollama_models()
    assert [row["value"] for row in rows] == ["hf.co/unsloth/Qwen3-GGUF:Q4_K_M", "qwen3-vl:8b", "glm-5.2:cloud"]
    assert rows[1]["sees"] and rows[1]["size"] == 5 * 2 ** 30 and not rows[1]["cloud"]
    assert rows[2]["cloud"] and rows[2]["size"] == 0  # run on Ollama's own servers: nothing here


def test_vllm_models_are_the_ones_in_hugging_faces_cache(tmp_path, monkeypatch):
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path / "hub"))
    monkeypatch.delenv("HF_HOME", raising=False)
    monkeypatch.setattr(model_catalog, "HOME", tmp_path / "home")  # not this computer's own cache
    touch(tmp_path / "hub" / "models--Qwen--Qwen3-8B" / "snapshots" / "a1" / "config.json")
    touch(tmp_path / "hub" / "models--someone--Only-GGUF" / "snapshots" / "b2" / "model.gguf")
    assert [row["value"] for row in model_catalog.hub_models()] == ["Qwen/Qwen3-8B"]


class FakeStrata:
    """Strata's commands, answered as its own JSON: what each one was asked is kept."""

    def __init__(self, answers):
        self.answers, self.asked = answers, []

    def __call__(self, argv, timeout=90):
        words = [str(word) for word in argv[1:]]
        self.asked.append(words)
        for key, answer in self.answers:
            if all(part in words for part in key) and not any(part in words for part in answer.get("_without", ())):
                return {k: v for k, v in answer.items() if k != "_without"}
        return {"ok": False, "error": {"code": 5, "message": "These files cannot be used as they are"}}


def test_strata_names_its_models_by_family_and_build(tmp_path, monkeypatch):
    own = tmp_path / "MODELS" / "Qwen4-35B-A3B-GGUF" / "UD-Q6_K_XL"
    prepared = tmp_path / "MODELS" / "models" / "qwen4-35b-a3b" / "prepared" / "UD-Q6_K_XL"

    def plan(gb):
        return {"ok": True, "plan": {"model": {"family": "qwen4-35b-a3b", "model": "UD-Q6_K_XL", "title": "Qwen Qwen4-35B-A3B UD-Q6_K_XL"},
                                     "download": {"gb": gb, "text": "Nothing to download" if not gb else "About 0.9 GB to download"}}}
    fake = FakeStrata([
        (("models", "list"), {"ok": True, "models": [
            {"id": "qwen4-35b-a3b-ud-q6_k_xl", "name": "qwen4-35b-a3b-ud-q6_k_xl", "component_status": "present"},
            {"id": "swift-iq3_s", "name": "swift-1.5-iq3_s", "component_status": "missing_or_invalid"}]}),
        (("models", "inspect"), {"ok": True, "components": {"components": [
            {"name": "native", "path": str(prepared / "trunk40-UD-Q6_K_XL.gguf")},
            {"name": "ple-gguf", "path": str(own / "Qwen4-35B-A3B-UD-Q6_K_XL-00002-of-00002.gguf")}]}}),
        (("scan",), {"ok": True, "use": {"family": "qwen4-35b-a3b", "model": "UD-Q6_K_XL"}}),
        (("launch", "--plan", "--family"), {**plan(0), "_without": ("--model-path",)}),
        (("launch", "--plan", "--model-path", "--family"), plan(0.9)),
    ])
    monkeypatch.setattr(model_catalog, "run_json", fake)
    # Only the models with every file there.
    assert model_catalog.strata_models("strata") == [{"value": "qwen4-35b-a3b-ud-q6_k_xl", "label": "qwen4-35b-a3b-ud-q6_k_xl"}]
    # A model Strata set up: the folder of its own files is scanned (not the one Strata prepared), and
    # as Strata finds it by its name alone, the profile needs no folder.
    picked = model_catalog.strata_pick("strata", "qwen4-35b-a3b-ud-q6_k_xl")
    assert picked["ok"] and (picked["family"], picked["build"], picked["folder"]) == ("qwen4-35b-a3b", "UD-Q6_K_XL", "")
    assert ["scan", str(own), "--output", "json"] in fake.asked and not any(str(prepared) in " ".join(words) for words in fake.asked if words[0] == "scan")
    # Model files Strata's plan does not take as they are: its scan names them, a plan checks the name.
    touch(own / "Qwen4-35B-A3B-UD-Q6_K_XL-00001-of-00002.gguf")
    resolved = model_catalog.strata_resolve("strata", str(own))
    assert resolved["ok"] and resolved["build"] == "UD-Q6_K_XL" and resolved["download_gb"] == 0.9
    # Every command asked is one that changes nothing.
    assert all(words[0] in {"models", "scan", "launch"} and (words[0] != "launch" or "--plan" in words) for words in fake.asked)
    # Files that are not there, or that Strata does not know: said so.
    assert model_catalog.strata_resolve("strata", str(tmp_path / "nothing"))["ok"] is False
    monkeypatch.setattr(model_catalog, "run_json", FakeStrata([]))
    unknown = model_catalog.strata_resolve("strata", str(own))
    assert unknown == {"ok": False, "error": "These files cannot be used as they are"}


def test_one_answer_for_the_page_and_an_engine_that_fails_says_why(tmp_path, monkeypatch):
    monkeypatch.setattr(model_catalog, "SMALL", 1)
    monkeypatch.setattr(model_catalog, "model_roots", lambda folders: [tmp_path])
    touch(tmp_path / "a-Q4.gguf", 10)
    answer = model_catalog.catalog("llamacpp", "", [], fresh=True)
    assert answer["engine"] == "llamacpp" and [row["label"] for row in answer["models"]] == ["a-Q4"] and answer["error"] == ""

    def broken():
        raise OSError("the folder cannot be read")
    monkeypatch.setattr(model_catalog, "ollama_models", broken)
    failed = model_catalog.catalog("ollama", "", [], fresh=True)
    assert failed["models"] == [] and "cannot be read" in failed["error"]
