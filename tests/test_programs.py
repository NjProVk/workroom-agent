"""The programs of Settings -> Bug bounty as they are kept (sim_gui/services/programs.py): in a file of
their own, checked line by line, tied to folders; one that cannot be read lets nothing through."""
from __future__ import annotations

import json

import pytest

from sim_gui.services.programs import HELPERS, Programs, RuleProblem


@pytest.fixture
def place(tmp_path):
    for name in ("shop", "shop/api", "other"):
        (tmp_path / name).mkdir(parents=True, exist_ok=True)
    return tmp_path


def entry(place, **more):
    return {"name": "Example", "platform": "hackerone", "folders": [str(place / "shop")], "targets": ["*.example.com"], **more}


def test_a_program_is_kept_in_a_file_of_its_own_and_comes_back(place):
    programs = Programs(place / "data")
    saved = programs.save(entry(place, link="https://hackerone.com/example", headers=[{"name": "X-Bug-Bounty", "value": "me"}],
                                exclusions=[{"rule": "admin.example.com", "note": "the owners' own"}], rate=0.5, forbidden="No load tests."))
    assert (place / "data" / "programs" / "programs.json").is_file() and not (place / "data" / "settings.json").exists()
    again = Programs(place / "data")
    assert again.problem == "" and again.rows == [saved]
    assert saved["targets"] == [{"rule": "*.example.com", "note": ""}]
    assert saved["exclusions"] == [{"rule": "admin.example.com", "note": "the owners' own"}]
    assert (saved["rate"], saved["burst"], saved["parallel"], saved["automation"], saved["enabled"], saved["confirmed"]) == (
        0.5, 10, 4, "unknown", False, "")
    changed = again.save({**saved, "name": "Example Inc."})
    assert changed["id"] == saved["id"] and [row["name"] for row in Programs(place / "data").rows] == ["Example Inc."]
    again.remove(saved["id"])
    assert Programs(place / "data").rows == []


def test_half_a_sign_in_its_words_does_not_stop_the_file(place):
    programs = Programs(place / "data")
    saved = programs.save(entry(place, name="Shop \ud83d", forbidden="\ud83d\ude00", exclusions=[{"rule": "admin.example.com", "note": "x\udcff"}]))
    assert saved["name"] == "Shop \ufffd" and saved["forbidden"] == "\U0001f600" and saved["exclusions"][0]["note"] == "x\ufffd" and Programs(place / "data").rows == [saved]


def test_a_new_program_comes_with_the_ready_helpers_and_keeps_what_the_user_made_of_them(place):
    programs = Programs(place / "data")
    saved = programs.save(entry(place))
    ready = {row["rule"] for row in saved["helpers"]}
    assert ready < {row["rule"] for row in HELPERS} and len(ready) > 30 and "pypi.org" in ready
    # Where to sign in and the public name servers are ready too, for the user to add.
    assert "accounts.google.com" in {row["rule"] for row in HELPERS} - ready
    assert programs.save({**saved, "helpers": []})["helpers"] == []


@pytest.mark.parametrize("change, problem", [
    ({"name": " "}, "programNoName"), ({"folders": []}, "programNoFolder"), ({"folders": ["relative"]}, "programNoFolder"),
    ({"platform": "nowhere"}, "programBadField"), ({"link": "javascript:alert(1)"}, "programBadLink"), ({"rate": 0}, "programBadNumber"),
    ({"rate": "fast"}, "programBadNumber"), ({"burst": 0}, "programBadNumber"), ({"parallel": 5000}, "programBadNumber"),
    ({"headers": [{"name": "X Bad", "value": "1"}]}, "programBadHeader"), ({"headers": [{"name": "X-A", "value": "1\r\nX-B: 2"}]}, "programBadHeader"),
    ({"headers": [{"name": "Host", "value": "evil.test"}]}, "programBadHeader"), ({"user_agent": "a\0b"}, "programBadHeader"),
    ({"automation": "maybe"}, "programBadField"), ({"machines": ["web 1"]}, "programBadMachine"), ({"machines": "all"}, "programBadMachine"),
    ({"machines": ["label:web"]}, "programBadMachine"), ({"machines": [{"id": "m 1", "name": "x"}]}, "programBadMachine"),
])
def test_what_makes_no_sense_is_refused_with_a_reason(place, change, problem):
    with pytest.raises(ValueError, match=f"^{problem}$"):
        Programs(place / "data").save(entry(place, **change))


def test_the_machines_a_program_is_worked_from_are_kept_by_id_and_name(place):
    programs = Programs(place / "data")
    assert programs.save(entry(place))["machines"] == []
    saved = programs.save(entry(place, id=programs.rows[0]["id"], machines=[{"id": "m-0a1b2c3d", "name": "kali-vps", "online": True}, "vps-2", "VPS-2"]))
    assert saved["machines"] == [{"id": "m-0a1b2c3d", "name": "kali-vps"}, {"id": "", "name": "vps-2"}]
    assert Programs(place / "data").rows[0]["machines"] == saved["machines"]


def test_a_bad_line_is_named(place):
    with pytest.raises(RuleProblem) as caught:
        Programs(place / "data").save(entry(place, targets=["example.com", "*example.com"]))
    assert (str(caught.value), caught.value.where, caught.value.line, caught.value.text) == ("programRuleStar", "targets", 1, "*example.com")
    with pytest.raises(RuleProblem, match="programRuleWide"):
        Programs(place / "data").save(entry(place, targets=["*.cloudfront.net"]))
    assert Programs(place / "data").save(entry(place, helpers=["*.cloudfront.net"]))["helpers"][0]["rule"] == "*.cloudfront.net"


def test_a_program_goes_on_only_with_targets_and_the_users_word_that_they_may_be_tested(place):
    programs = Programs(place / "data")
    empty = programs.save(entry(place, targets=[]))
    with pytest.raises(ValueError, match="programNoTargets"):
        programs.switch(empty["id"], True, confirmed=True)
    saved = programs.save({**empty, "targets": ["example.com"]})
    with pytest.raises(ValueError, match="programConfirm"):
        programs.switch(saved["id"], True)
    on = programs.switch(saved["id"], True, confirmed=True)
    assert on["enabled"] and on["confirmed"]
    with pytest.raises(ValueError, match="programNoTargets"):
        programs.save({**on, "targets": []})
    programs.switch(saved["id"], False)
    assert programs.switch(saved["id"], True)["confirmed"] == on["confirmed"]  # asked once
    # The page cannot write the word itself, nor switch a program on by saving it.
    sly = programs.save(entry(place, folders=[str(place / "other")], enabled=True, confirmed="2026-01-01T00:00:00+00:00"))
    assert not sly["enabled"] and sly["confirmed"] == ""


def test_a_folder_has_one_program_and_the_nearest_one_holds(place):
    programs = Programs(place / "data")
    outer = programs.save(entry(place))
    with pytest.raises(ValueError, match="programFolderTaken"):
        programs.save(entry(place, name="Second"))
    inner = programs.save(entry(place, name="API", folders=[str(place / "shop" / "api")]))
    assert programs.of(place / "shop")["id"] == outer["id"]
    assert programs.of(place / "shop" / "src" / "deep")["id"] == outer["id"]
    assert programs.of(place / "shop" / "api" / "v1")["id"] == inner["id"]
    assert programs.of(place / "other") is None and programs.of(place) is None and programs.of("") is None
    assert programs.of(str(place / "shopping")) is None  # a longer name is another folder


def test_a_git_worktree_of_the_folder_is_the_folder(place):
    """A chat on a branch of its own works in another folder: the program goes with it."""
    import shutil
    import subprocess
    if not shutil.which("git"):
        pytest.skip("git is missing")

    def git(*args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=place / "shop", check=True, capture_output=True)
    git("init", "-q")
    git("commit", "-q", "--allow-empty", "-m", "first")
    git("worktree", "add", "-q", str(place / "branch"), "-b", "work")
    programs = Programs(place / "data")
    saved = programs.save(entry(place))
    inner = programs.save(entry(place, name="API", folders=[str(place / "shop" / "api")]))
    assert programs.of(place / "branch")["id"] == saved["id"]
    assert programs.of(place / "branch" / "src")["id"] == saved["id"]
    assert programs.of(place / "branch" / "api")["id"] == inner["id"]


@pytest.mark.parametrize("text", ["{ not json", "[]", '{"programs": 5}', '{"programs": [5]}', '{"programs": [{"id": "x"}]}', ""])
def test_a_file_that_cannot_be_read_is_said_and_never_written_over(place, text):
    programs = Programs(place / "data")
    programs.save(entry(place))
    saved = programs.save({**programs.rows[0], "name": "Second name"})
    programs.path.write_text(text, encoding="utf-8")
    broken = Programs(place / "data")
    assert broken.problem and broken.rows == []
    with pytest.raises(ValueError, match="programsUnreadable"):
        broken.save(entry(place))
    assert programs.path.read_text(encoding="utf-8") == text
    # The copy from before the last change can be taken back; the broken file is kept beside it.
    assert [row["name"] for row in broken.restore()] == ["Example"] and broken.problem == ""
    assert broken.path.with_suffix(".json.damaged").read_text(encoding="utf-8") == text
    assert saved["id"] == Programs(place / "data").rows[0]["id"]


def test_a_program_with_a_line_that_cannot_be_read_lets_nothing_through(place):
    programs = Programs(place / "data")
    on = programs.switch(programs.save(entry(place))["id"], True, confirmed=True)
    other = programs.save(entry(place, name="Other", folders=[str(place / "other")]))
    data = json.loads(programs.path.read_text(encoding="utf-8"))
    data["programs"][0]["exclusions"] = [{"rule": "admin.*"}]
    programs.path.write_text(json.dumps(data), encoding="utf-8")
    again = Programs(place / "data")
    assert again.problem == "" and again.of(place / "shop")["id"] == on["id"]
    assert "admin.*" in again.trouble(on["id"]) and again.trouble(other["id"]) == ""
    assert again.scope(on["id"]) is None and again.scope(other["id"]) is not None
