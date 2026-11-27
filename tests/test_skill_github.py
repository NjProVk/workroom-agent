"""GitHub installs fetch only the skill folders: a sparse git clone, or the API without git."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import shutil
import subprocess
import threading

import pytest

from sim_gui.services import skills


def test_links_name_the_repository_ref_and_folder():
    assert skills.parse_github("https://github.com/owner/repo") == ("owner", "repo", "", "")
    assert skills.parse_github("https://github.com/owner/repo.git") == ("owner", "repo", "", "")
    assert skills.parse_github("https://github.com/o/r/tree/main/skills/foo/") == ("o", "r", "main", "skills/foo")
    assert skills.parse_github("https://github.com/o/r/blob/dev/skills/foo/SKILL.md") == ("o", "r", "dev", "skills/foo")
    with pytest.raises(ValueError):
        skills.parse_github("https://example.com/o/r")


def test_skill_folders_are_found_from_file_paths():
    paths = ["README.md", "skills/a/SKILL.md", "skills/a/ref.md", "skills/b/SKILL.md", "big/data.bin", "SKILL.md"]
    assert skills.skill_folders(paths) == ["", "skills/a", "skills/b"]
    assert skills.skill_folders(paths, "skills") == ["skills/a", "skills/b"]
    assert skills.skill_folders(paths, "skills/a") == ["skills/a"]


def git(*arguments, cwd):
    subprocess.run(["git", *arguments], cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def repository(tmp_path):
    if not shutil.which("git"):
        pytest.skip("git is not installed")
    origin = tmp_path / "origin"
    for name in ("alpha", "beta"):
        folder = origin / "skills" / name
        folder.mkdir(parents=True)
        (folder / "SKILL.md").write_text(f"---\nname: {name}\ndescription: Skill {name}.\n---\nbody\n", encoding="utf-8")
    (origin / "big").mkdir()
    (origin / "big" / "data.bin").write_bytes(b"x" * 300_000)
    git("init", "-q", "-b", "main", cwd=origin)
    git("config", "uploadpack.allowFilter", "true", cwd=origin)
    git("-c", "user.name=t", "-c", "user.email=t@example.com", "add", ".", cwd=origin)
    git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-m", "skills", cwd=origin)
    return origin


def test_sparse_clone_checks_out_only_the_skill_folders(tmp_path, repository):
    work = tmp_path / "work"
    work.mkdir()
    root = skills.sparse_clone(shutil.which("git"), repository.as_uri(), "main", "", work)
    assert (root / "skills" / "alpha" / "SKILL.md").is_file() and (root / "skills" / "beta" / "SKILL.md").is_file()
    assert not (root / "big" / "data.bin").exists()
    one = tmp_path / "one"
    one.mkdir()
    single = skills.sparse_clone(shutil.which("git"), repository.as_uri(), "", "skills/beta", one)
    assert single.name == "beta" and not (single.parent / "alpha").exists()
    target = tmp_path / "installed"
    assert skills.install_from(single, target)["installed"] == ["beta"]
    with pytest.raises(ValueError, match="No SKILL.md"):
        skills.sparse_clone(shutil.which("git"), repository.as_uri(), "", "big", tmp_path / "none")


def test_without_git_only_the_skill_files_are_downloaded(tmp_path, monkeypatch):
    files = {"skills/alpha/SKILL.md": "---\nname: alpha\ndescription: Skill alpha.\n---\n",
             "skills/alpha/scripts/run.py": "print(1)\n", "big/data.bin": "x" * 1000, "README.md": "readme"}
    fetched = []

    class GitHub(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            fetched.append(self.path)
            if self.path == "/repos/o/r":
                body = {"default_branch": "main"}
            elif self.path.startswith("/repos/o/r/git/trees/main"):
                body = {"tree": [{"path": path, "type": "blob", "size": len(text)} for path, text in files.items()],
                        "truncated": False}
            elif self.path.startswith("/o/r/main/"):
                text = files.get(self.path[len("/o/r/main/"):])
                self.send_response(200 if text is not None else 404)
                self.end_headers()
                self.wfile.write((text or "").encode())
                return
            else:
                self.send_response(404)
                self.end_headers()
                return
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps(body).encode())

    server = ThreadingHTTPServer(("127.0.0.1", 0), GitHub)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    monkeypatch.setattr(skills, "GITHUB_API", base)
    monkeypatch.setattr(skills, "GITHUB_RAW", base)
    monkeypatch.setattr(skills.shutil, "which", lambda name: None)
    try:
        report = skills.install_github("https://github.com/o/r", tmp_path / "installed")
    finally:
        server.shutdown()
    assert report["installed"] == ["alpha"] and report["method"] == "api"
    assert (tmp_path / "installed" / "alpha" / "scripts" / "run.py").read_text(encoding="utf-8") == "print(1)\n"
    assert not any("big" in path or "README" in path for path in fetched)


def test_my_own_folder_is_a_target_and_an_extra_source(tmp_path, monkeypatch):
    monkeypatch.setattr(skills, "user_dir", lambda: tmp_path / "home")
    engine, data, mine = tmp_path / "engine", tmp_path / "data", tmp_path / "my-skills"
    with pytest.raises(ValueError, match="Choose the folder"):
        skills.target_dir(engine, data, "custom", "")
    assert skills.target_dir(engine, data, "custom", str(mine)) == mine
    source = tmp_path / "src" / "mine"
    source.mkdir(parents=True)
    (source / "SKILL.md").write_text("---\nname: mine\ndescription: Mine.\n---\n", encoding="utf-8")
    skills.install_from(source.parent, mine)
    rows = skills.list_skills(engine, data, "custom", str(mine))
    assert [(row["name"], row["source"]) for row in rows] == [("mine", "custom")]
    assert skills.extra_dir(data, "custom", str(mine)) == mine and skills.extra_dir(data, "user") is None
    assert Path(skills.extra_dir(data, "test")) == data / "skills-test"
