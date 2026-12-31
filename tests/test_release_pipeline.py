"""The way to a release: one version, a changelog section for it, the release text, and a release
workflow that builds nothing until every test has passed."""
from __future__ import annotations

import datetime
import importlib.util
import json
import re
import shutil
import tomllib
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
    assert 'dynamic = ["version", "dependencies"]' in (ROOT / "pyproject.toml").read_text(encoding="utf-8")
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


def test_each_name_on_pypi_has_a_command_of_that_name():
    """uvx workroom-cli runs the command that is called as its package is, and said that there is none."""
    spec = importlib.util.spec_from_file_location("build_bundle", ROOT / "packaging" / "build_bundle.py")
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    commands = {name: tomllib.loads(build.project(name, "1.2.3", []))["project"]["scripts"] for name in ("workroom", *build.ALIASES)}
    assert all(name in own and {"workroom", "workroom-agent"} <= set(own) for name, own in commands.items())
    assert commands["workroom-cli"]["workroom-cli"] == commands["workroom"]["workroom"] and commands["workroom-app"]["workroom-app"] == commands["workroom"]["workroom-agent"]
    assert set(commands["workroom"]) == {"workroom", "workroom-agent"}


def test_the_release_text_names_a_file_for_every_system():
    release = tool()
    version = release.current()
    text = release.notes("v" + version)
    for suffix in ("windows-x64-setup.exe", "windows-x64-portable.zip", "macos-arm64.dmg", "macos-x64.dmg",
                   "linux-x64.deb", "linux-x64.AppImage", "linux-x64.tar.xz", "source.zip"):
        assert f"WorkroomAgent-{version}-{suffix}" in text
    assert release.section(version).splitlines()[0] in text and "SHA256SUMS.txt" in text and "Run anyway" in text


def test_links_of_the_release_text_lead_to_the_files_of_that_version(tmp_path):
    """A link such as docs/LOCKS.en.md works in CHANGELOG.md and leads nowhere on the page of a release."""
    (tmp_path / "CHANGELOG.md").write_text("## [1.2.3] - 2026-12-25\n\n- Locks ([docs/LOCKS.en.md](docs/LOCKS.en.md)), "
                                           "[the site](https://example.com/a), [below](#download), `a](b)` in code.\n", encoding="utf-8")
    release = tool()
    text = release.notes("v1.2.3", tmp_path)
    assert f"[docs/LOCKS.en.md](https://github.com/{release.REPOSITORY}/blob/v1.2.3/docs/LOCKS.en.md)" in text
    assert "[the site](https://example.com/a), [below](#download), `a](b)` in code." in text
    current = release.notes("v" + release.current())
    assert not re.findall(r"\]\((?!https://|#)[^)\s]+\)", current)


def test_a_sentence_of_the_release_text_is_one_line(tmp_path):
    """GitHub breaks a line of a release where the file does: CHANGELOG.md's wrapped sentences came out in pieces."""
    (tmp_path / "CHANGELOG.md").write_text("## [1.2.3] - 2026-12-25\n\nIt reaches\nfurther:\n\n### Added\n\n- One thing that\n  goes on\n  and on.\n- Two:\n  - a list\n    in it\n  - of its own\n\n"
                                           "```bash\nfirst\n  second\n```\n", encoding="utf-8")
    text = tool().notes("v1.2.3", tmp_path)
    assert text.startswith("It reaches further:\n\n## Download\n")
    assert "\n### Added\n\n- One thing that goes on and on.\n- Two:\n  - a list in it\n  - of its own\n\n```bash\nfirst\n  second\n```\n" in text
    code, before = False, ""
    for line in tool().notes("v" + tool().current()).splitlines():
        if line.startswith("```"):
            code = not code
        elif not code and line and before and not before.startswith("```"):
            assert line.lstrip().startswith(("- ", "|", "#")), (before, line)
        before = line


def test_the_files_come_before_a_long_list_of_changes(tmp_path):
    """A version with a few words of its own first: those, the files, and then every change. Without them the changes lead."""
    log = tmp_path / "CHANGELOG.md"
    log.write_text("## [1.2.3] - 2026-12-25\n\nIn short: more.\n\n### Added\n\n- One\n\n## [1.2.2] - 2026-12-01\n\n### Fixed\n\n- Two\n", encoding="utf-8")
    text = tool().notes("v1.2.3", tmp_path)
    places = [text.index(part) for part in ("In short: more.", "## Download", "## First start", "## Check the files", "## All the changes", "### Added", "**Full changes:**")]
    assert places == sorted(places)
    small = tool().notes("v1.2.2", tmp_path)
    assert small.startswith("### Fixed\n\n- Two\n\n## Download") and "All the changes" not in small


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
    # ... and nothing becomes a draft that one of the ways to install it could not install.
    assert jobs["install"]["needs"] == "build" and jobs["install"]["uses"] == "./.github/workflows/install.yml" and jobs["install"]["with"] == {"run": "${{ github.run_id }}"}
    assert jobs["release"]["needs"] == ["build", "install"] and all(f"needs.{name}.result == 'success'" in jobs["release"]["if"] for name in ("build", "install"))
    # The builds can be tried without the tests, by hand alone, and by hand a tag may be chosen as well: a pushed one has every test before it, and
    # nothing else makes a release.
    assert "!inputs.builds_only" in jobs["tests"]["if"] and "github.event_name == 'workflow_dispatch'" in jobs["build"]["if"]
    assert "github.event_name == 'push' && startsWith(github.ref, 'refs/tags/v')" in jobs["release"]["if"]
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


def test_the_release_takes_only_the_builds_files_from_pinned_tools():
    flow = yaml.safe_load((ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8"))
    jobs = flow["jobs"]
    uploads = [step for step in jobs["build"]["steps"] if str(step.get("uses", "")).startswith("actions/upload-artifact")]
    download = next(step for step in jobs["release"]["steps"] if str(step.get("uses", "")).startswith("actions/download-artifact"))
    # Only the builds' files go into dist/ and the release (not screenshots a failed try kept). The packages for PyPI stay with the run.
    assert [(step["with"]["name"], step["with"]["path"]) for step in uploads] == [("files-${{ matrix.os }}", "dist/WorkroomAgent-*"), ("package", "dist/pypi")]
    assert download["with"]["pattern"] == "files-*"
    # The files are out of reach before the tools for PyPI come, which bring some thirty packages that no lock names.
    steps = jobs["build"]["steps"]
    assert steps.index(uploads[0]) < next(number for number, step in enumerate(steps) if "twine" in str(step.get("run")))
    # appimagetool and its runtime come pinned from build_bundle.py, not from a "continuous" download.
    text = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
    assert "continuous" not in text and "curl " not in text


def test_workflows_keep_no_token_on_disk_and_pin_every_action():
    for workflow in ("release.yml", "tests.yml", "install.yml", "image.yml"):
        text = (ROOT / ".github/workflows" / workflow).read_text(encoding="utf-8")
        flow = yaml.safe_load(text)
        for name, job in flow["jobs"].items():
            for step in job.get("steps", []):
                uses = str(step.get("uses", ""))
                if uses.startswith("actions/checkout"):
                    assert step["with"]["persist-credentials"] is False, (workflow, name)
                if uses and not uses.startswith("./"):
                    # A tag can be moved; a commit cannot. Its version stands beside it, and
                    # Dependabot moves both.
                    assert re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", uses), (workflow, name, uses)
                    assert re.search(re.escape(uses) + r" # v\d+\.\d+\.\d+$", text, re.M), (workflow, uses)


def test_the_image_is_public_only_after_the_release_is():
    flow = yaml.safe_load((ROOT / ".github/workflows/image.yml").read_text(encoding="utf-8"))
    assert flow[True] == {"release": {"types": ["published"]}}  # PyYAML reads the key "on" as True
    assert flow["permissions"] == {"contents": "read"}
    together = str(flow["jobs"]["together"]["steps"])
    assert "$PRE" in together and "$IMAGE:latest" in together


def test_the_image_is_tried_before_it_goes_out_by_a_job_that_runs_nothing_else():
    flow = yaml.safe_load((ROOT / ".github/workflows/image.yml").read_text(encoding="utf-8"))
    said = {name: " ".join(str(step.get("run", "")) + str(step.get("uses", "")) for step in job["steps"]) for name, job in flow["jobs"].items()}
    # Both kinds of it are tried as the release's run has tried its own, and only then may anything be pushed.
    assert "smoke.py --installed --no-screen" in said["build"] and "try_container.sh" in said["build"] and "docker push" not in said["build"]
    assert "permissions" not in flow["jobs"]["build"] and flow["jobs"]["push"]["needs"] == "build" and flow["jobs"]["together"]["needs"] == "push"
    assert flow["jobs"]["push"]["strategy"] == flow["jobs"]["build"]["strategy"]
    # Whoever may write to the registry runs no code of a package from PyPI, nor any that such code may have left behind in the repository.
    for name in ("push", "together"):
        assert flow["jobs"][name]["permissions"] == {"packages": "write"} and "GH_TOKEN" in str(flow["jobs"][name]["steps"])
        assert not re.search(r"python|pip|docker build |docker run|checkout", said[name]), name


def test_the_ways_to_install_are_looked_at_and_not_only_started():
    flow = yaml.safe_load((ROOT / ".github/workflows/install.yml").read_text(encoding="utf-8"))
    jobs = {name: {step.get("name"): str(step.get("run", "")) for step in job["steps"]} for name, job in flow["jobs"].items()}
    terminal = jobs["line-windows"]["A new terminal knows the command, and the first start compiles nothing"]
    assert re.search(r"workroom chats\n\s*if \(\$LASTEXITCODE\)", terminal)  # PowerShell goes on after a program that has failed
    # The browser of the build machine speaks to others than the app.
    assert "-iTCP@127.0.0.1" in jobs["line-mac"]["Opened, and not touched while it is open"]
    # A Debian as it is has wget and no curl.
    assert any("wget" in one["first"] and "curl" not in one["first"] for one in flow["jobs"]["line-linux"]["strategy"]["matrix"]["include"])


def test_every_released_file_gets_build_provenance():
    jobs = yaml.safe_load((ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8"))["jobs"]
    release = jobs["release"]
    assert release["permissions"]["id-token"] == "write" and release["permissions"]["attestations"] == "write"
    attest = next(step for step in release["steps"] if str(step.get("uses", "")).startswith("actions/attest@"))
    assert attest["with"]["subject-path"].split() == ["dist/WorkroomAgent-*", "dist/install.*"]
    # The build jobs themselves get no token that could sign anything.
    assert "permissions" not in jobs["build"]
    # The release's text says how to check it.
    assert "gh attestation verify WorkroomAgent-0.7.0-windows-x64-setup.exe --repo " in tool().notes("v0.7.0")


def test_dependabot_watches_the_actions_and_the_python_packages():
    config = yaml.safe_load((ROOT / ".github/dependabot.yml").read_text(encoding="utf-8"))
    ecosystems = {row["package-ecosystem"]: row for row in config["updates"]}
    assert set(ecosystems) == {"github-actions", "pip"}
    assert set(ecosystems["pip"]["directories"]) == {"/", "/agent_sim", "/mcp-servers/network"}
    # A range's lower end is the oldest version that works, not the newest one out.
    assert ecosystems["pip"]["versioning-strategy"] == "increase-if-necessary"


def test_tests_install_what_the_builds_ship():
    # psutil comes from requirements.txt in CI as in setup and the builds, not on the side.
    steps = yaml.safe_load((ROOT / ".github/workflows/tests.yml").read_text(encoding="utf-8"))["jobs"]["app"]["steps"]
    packages = next(step["run"] for step in steps if step.get("name") == "Packages")
    assert "-r requirements.txt" in packages and "psutil" not in packages
    assert re.search(r"(?m)^psutil\b", (ROOT / "requirements.txt").read_text(encoding="utf-8"))


def test_every_file_of_the_apps_tests_is_in_one_part():
    app = yaml.safe_load((ROOT / ".github/workflows/tests.yml").read_text(encoding="utf-8"))["jobs"]["app"]
    parts = app["strategy"]["matrix"]["part"]
    run = next(step for step in app["steps"] if step.get("name") == "App tests")
    chosen = re.search(r"\$\(ls tests/test_\*\.py \| awk 'NR % (\d+) == \$\{\{ matrix\.part \}\} % (\d+)'\)", run["run"])
    assert parts == list(range(1, len(parts) + 1)) and {int(number) for number in chosen.groups()} == {len(parts)}
    assert run["shell"] == "bash"  # on Windows as well
    # What a part leaves behind when it fails has a name of its own: a second one of the same name is refused.
    kept = next(step for step in app["steps"] if "upload-artifact" in str(step.get("uses")))
    assert "${{ matrix.os }}" in kept["with"]["name"] and "${{ matrix.part }}" in kept["with"]["name"]


def test_every_push_is_checked_for_mistakes_that_break_at_run_time():
    steps = yaml.safe_load((ROOT / ".github/workflows/tests.yml").read_text(encoding="utf-8"))["jobs"]["checks"]["steps"]
    lint = next(step["run"] for step in steps if "ruff" in str(step.get("run", "")))
    assert re.search(r"ruff==\d+\.\d+\.\d+", lint) and "ruff check" in lint
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["ruff"]
    # An undefined name or a local one read before it is set (F82), and the like: no style rules.
    assert {"E9", "F63", "F7", "F82"} == set(config["lint"]["select"])
    # The engine's private folders are never read.
    assert {"agent_sim/skills", "agent_sim/mcp_tools"} <= set(config["extend-exclude"])
