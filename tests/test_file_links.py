"""A file name in an answer is a link only when the project has the file."""
from sim_gui.services import workspace


def test_only_files_of_the_project_count(tmp_path):
    project = tmp_path / "shop"
    (project / "src").mkdir(parents=True)
    (project / "src" / "search.py").write_text("x", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("x", encoding="utf-8")
    found = workspace.existing(str(project), ["src/search.py", "Begun.png", "../secret.txt", "src",
                                              str(project / "src" / "search.py"), "\\\\host\\share\\file.txt"])
    assert found == {"src/search.py": True, "Begun.png": False, "../secret.txt": False, "src": False,
                     str(project / "src" / "search.py"): True, "\\\\host\\share\\file.txt": False}
