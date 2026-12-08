import time
from pathlib import Path

import pytest

from planner.runner import _tests, run, seal


def test_seal_follows_content_and_ignores_hidden_directories_and_caches(tmp_path):
    (tmp_path / "test_a.py").write_text("assert True")
    sealed = seal(tmp_path)
    for left_behind in (".cache", "__pycache__"):
        (tmp_path / left_behind).mkdir()
        (tmp_path / left_behind / "junk").write_text("x")
    assert seal(tmp_path) == sealed
    (tmp_path / ".helper.py").write_text("x")
    assert seal(tmp_path) != sealed
    sealed = seal(tmp_path)
    (tmp_path / "test_a.py").write_text("assert False")
    assert seal(tmp_path) != sealed


def test_files_are_sealed_beside_the_suite(tmp_path):
    (tmp_path / "suite").mkdir()
    contract = tmp_path / "contract.md"
    contract.write_text("agreed")
    sealed = seal(tmp_path / "suite", contract)
    contract.write_text("changed")
    assert seal(tmp_path / "suite", contract) != sealed
    with pytest.raises(FileNotFoundError):
        seal(tmp_path / "missing")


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
    assert (open_["detail"], hidden["detail"]) == ("the trace", None)
    assert next(_tests(junit, ["test_open.py"], show_hidden=True))["detail"] == "the trace"


def _suite(tmp_path, contract: str, tests: str):
    suite = tmp_path / "suite"
    suite.mkdir()
    (suite / "suite.toml").write_text(contract)
    (suite / "test_it.py").write_text(tests)
    return seal(suite), suite


def test_only_a_test_that_ran_and_passed_passes(tmp_path):
    sealed, suite = _suite(tmp_path, 'hidden = ["test_it.py"]\ntimeout = 120\n', '''import pytest

def test_ran(record_property):
    record_property("p99", 0.1)
    record_property("note", "warm")

def test_skipped():
    pytest.skip("no store")

@pytest.mark.xfail
def test_xfail():
    assert False

@pytest.mark.xfail
def test_xpass():
    pass
''')
    result = run(sealed, suite, tmp_path, show_hidden=True)
    assert not result["passed"] and "error" not in result
    verdicts = {test["test"].split("::")[1]: test for test in result["tests"]}
    assert [name for name, test in verdicts.items() if test["passed"]] == ["test_ran"]
    assert verdicts["test_ran"]["measured"] == {"p99": 0.1}
    assert "no store" in verdicts["test_skipped"]["detail"]
    assert all(verdicts[name]["detail"] for name in ("test_xfail", "test_xpass"))


def test_a_suite_that_never_runs_is_reported(tmp_path):
    sealed, suite = _suite(tmp_path, 'hidden = []\ntimeout = 120\nrequires = ["./no-such-package"]\n', "")
    result = run(sealed, suite, tmp_path)
    assert (result["passed"], result["tests"]) == (False, [])
    assert "no-such-package" in result["error"]


def test_a_hung_suite_is_stopped_with_everything_it_started(tmp_path):
    pid = tmp_path / "child.pid"
    sealed, suite = _suite(tmp_path, 'hidden = []\ntimeout = 5\n', f"""import subprocess, time
from pathlib import Path

def test_hangs():
    Path({str(pid)!r}).write_text(str(subprocess.Popen(["sleep", "600"]).pid))
    time.sleep(600)
""")
    result = run(sealed, suite, tmp_path)
    assert (result["passed"], result["error"]) == (False, "the suite ran longer than its timeout of 5 s and was stopped")
    status = Path(f"/proc/{pid.read_text()}/status")
    for _ in range(50):  # until init has reaped it
        if not status.exists() or "State:\tZ" in status.read_text():
            break
        time.sleep(0.1)
    assert not status.exists() or "State:\tZ" in status.read_text()
