"""The way to a release: one version, a changelog section for it, the release text, and a release
workflow that builds nothing until every test has passed."""
from __future__ import annotations

import datetime
import importlib.util
import json
import re
import shutil
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def tool():
    spec = importlib.util.spec_from_file_location("release_tool", ROOT / "scripts" / "release.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_version_lives_in_one_place():
    from sim_gui.bridge import VERSION
    from sim_gui.version import VERSION as SOURCE
    assert VERSION == SOURCE == tool().current()
    assert 'dynamic = ["version"]' in (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert '"CFBundleShortVersionString": VERSION' in (ROOT / "sim_gui/services/shortcut.py").read_text(encoding="utf-8")


def test_the_current_version_can_be_released():
    release = tool()
    assert release.check("v" + release.current()) == []
    assert release.section(release.current())


def test_a_wrong_tag_is_refused_and_says_why():
    release = tool()
    problems = release.check("v9.9.9")
    assert any("sim_gui/version.py" in line for line in problems)
    assert any("CHANGELOG.md has no section" in line for line in problems)
    assert any("is not v<major>" in line for line in release.check("latest"))


def test_the_release_text_names_a_file_for_every_system():
    release = tool()
    version = release.current()
    text = release.notes("v" + version)
    for suffix in ("windows-x64-setup.exe", "windows-x64-portable.zip", "macos-arm64.dmg", "macos-x64.dmg",
                   "linux-x64.AppImage", "linux-x64.tar.gz", "source.zip"):
        assert f"WorkroomAgent-{version}-{suffix}" in text
    assert release.section(version).splitlines()[0] in text and "SHA256SUMS.txt" in text and "Run anyway" in text


def test_a_bump_moves_unreleased_changes_under_the_new_version(tmp_path):
    release = tool()
    (tmp_path / "sim_gui").mkdir()
    shutil.copy(ROOT / "sim_gui" / "version.py", tmp_path / "sim_gui" / "version.py")
    shutil.copy(ROOT / "CHANGELOG.md", tmp_path / "CHANGELOG.md")
    old = release.current(tmp_path)
    release.bump("9.0.0", tmp_path, today=datetime.date(2030, 1, 2))
    text = (tmp_path / "CHANGELOG.md").read_text(encoding="utf-8")
    assert release.current(tmp_path) == "9.0.0"
    assert "## [Unreleased]\n\n## [9.0.0] - 2030-01-02" in text
    assert f"compare/v{old}...v9.0.0" in text and "compare/v9.0.0...HEAD" in text


def test_nothing_is_built_until_every_test_passed():
    flow = yaml.safe_load((ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8"))
    jobs = flow["jobs"]
    assert jobs["tests"]["uses"] == "./.github/workflows/tests.yml" and jobs["tests"]["needs"] == "version"
    assert jobs["build"]["needs"] == "tests" and "needs.tests.result == 'success'" in jobs["build"]["if"]
    assert jobs["release"]["needs"] == "build"
    steps = " ".join(str(step.get("run", "")) for step in jobs["release"]["steps"])
    assert "release.py notes" in steps and "--draft" in steps and "SHA256SUMS.txt" in steps
    tests = yaml.safe_load((ROOT / ".github/workflows/tests.yml").read_text(encoding="utf-8"))
    # PyYAML reads the key "on" as True.
    assert "workflow_call" in tests[True] and {"checks", "engine", "app"} <= set(tests["jobs"])
    # Documentation alone runs nothing on a push or a pull request, nor does a push that only moves
    # the version (its tag's release tests everything); a release (workflow_call) has no such filter,
    # and code next to documentation still runs everything.
    documentation = ["**/*.md", "docs/**", ".github/ISSUE_TEMPLATE/**", "LICENSE", "NOTICE"]
    assert tests[True]["pull_request"]["paths-ignore"] == documentation
    assert tests[True]["push"]["paths-ignore"] == documentation + ["sim_gui/version.py"]
    assert not tests[True]["workflow_call"]
    # macOS may be left out of an ordinary push (GitHub is often short of macOS runners), never out
    # of a release tag or a run started by hand; and no job is ever let off failing.
    systems = tests["jobs"]["engine"]["strategy"]["matrix"]["os"]
    assert "fromJSON((github.ref_type == 'tag' || github.event_name == 'workflow_dispatch') && '[" in systems
    released, pushed = (json.loads(found) for found in re.findall(r"'(\[[^']*\])'", systems))
    assert released == ["ubuntu-latest", "windows-latest", "macos-15-intel"]
    assert pushed == ["ubuntu-latest", "windows-latest"]
    assert all("continue-on-error" not in job for job in tests["jobs"].values())
