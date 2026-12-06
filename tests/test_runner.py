import pytest

from planner.runner import run, seal


def test_seal_follows_content_and_ignores_hidden_directories(tmp_path):
    (tmp_path / "test_a.py").write_text("assert True")
    sealed = seal(tmp_path)
    (tmp_path / ".cache").mkdir()
    (tmp_path / ".cache" / "junk").write_text("x")
    assert seal(tmp_path) == sealed
    (tmp_path / "test_a.py").write_text("assert False")
    assert seal(tmp_path) != sealed


def test_a_changed_suite_is_refused(tmp_path):
    with pytest.raises(PermissionError):
        run("not the seal", tmp_path, tmp_path)
