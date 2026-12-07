import pytest

from planner.runner import _tests, run, seal


def test_seal_follows_content_and_ignores_hidden_directories_and_caches(tmp_path):
    (tmp_path / "test_a.py").write_text("assert True")
    sealed = seal(tmp_path)
    for left_behind in (".cache", "__pycache__"):
        (tmp_path / left_behind).mkdir()
        (tmp_path / left_behind / "junk").write_text("x")
    assert seal(tmp_path) == sealed
    (tmp_path / "test_a.py").write_text("assert False")
    assert seal(tmp_path) != sealed


def test_a_changed_suite_is_refused(tmp_path):
    with pytest.raises(PermissionError):
        run("not the seal", tmp_path, tmp_path)


def test_only_the_files_a_suite_hides_keep_their_failures_to_themselves(tmp_path):
    junit = tmp_path / "junit.xml"
    junit.write_text(
        '<testsuite>'
        '<testcase classname="test_open" name="a"><failure message="short">the trace</failure></testcase>'
        '<testcase classname="faults.test_kill" name="b"><failure message="short">the trace</failure></testcase>'
        '</testsuite>')
    open_, hidden = _tests(junit, ["faults/test_kill.py"])
    assert (open_["detail"], hidden["detail"]) == ("the trace", "short")
