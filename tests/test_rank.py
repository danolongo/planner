import json
import os
import subprocess
import sys

import pytest

from planner.rank import CORE, copy, measured_on


@pytest.fixture
def model(tmp_path, monkeypatch):
    """A model directory with the core copied in, and a `lake` that answers
    with its arguments and the question it was asked."""
    (tmp_path / "bin").mkdir()
    lake = tmp_path / "bin" / "lake"
    lake.write_text(f"#!{sys.executable}\nimport json, sys\n"
                    "print(json.dumps({'args': sys.argv[1:], 'question': json.load(sys.stdin)}))\n")
    lake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{lake.parent}{os.pathsep}{os.environ['PATH']}")
    (tmp_path / "requirements.toml").write_text(
        'faults = []\n[metric]\nobjective = "latency"\n[workload]\nclaim = 1\n')
    (tmp_path / "machines.toml").write_text("[local]\ncores = 8\n[production]\ncores = 2\n")
    (tmp_path / "prices.json").write_text('{"machine": "local", "prices": {"read": {"mean": 7}}}')
    copy(tmp_path / "model")
    return tmp_path


def planner(model, *args):
    return subprocess.run([sys.executable, "-m", "planner.rank", *args], cwd=model,
                          capture_output=True, text=True)


def test_the_core_is_copied_with_its_toolchain(model):
    assert (model / "model/core/Planner/Core.lean").read_text() == (CORE / "Planner/Core.lean").read_text()
    assert (model / "model/lean-toolchain").read_text() == (CORE / "lean-toolchain").read_text()
    assert not (model / "model/core/.lake").exists()


def test_the_report_is_asked_with_the_requirements(model):
    answer = json.loads(planner(model, "report", "model", "requirements.toml").stdout)
    assert answer == {"args": ["-d", "model", "exe", "model"], "question": {"requirements": {
        "faults": [], "metric": {"objective": "latency"}, "workload": {"claim": 1}}}}


def test_the_model_is_asked_about_the_named_machine(model):
    answer = json.loads(planner(model, "rank", "--machine", "production", "model", "requirements.toml",
                                "machines.toml", "prices.json").stdout)
    assert (answer["machine"], answer["priced_on"], answer["absolute"]) == ("production", "local", False)
    assert answer["ranking"]["args"][-1] == "predict"
    assert answer["ranking"]["question"]["machine"] == {"cores": 2}
    assert answer["ranking"]["question"]["prices"] == {"read": {"mean": 7}}


def test_an_edited_core_is_refused_until_copied_again(model):
    core = model / "model/core/Planner/Core.lean"
    core.write_text(core.read_text() + "\n-- a larger search budget\n")
    refused = planner(model, "report", "model", "requirements.toml")
    assert refused.returncode and "the plan's core differs from the plugin's" in refused.stderr
    (model / "model/core/Planner/Extra.lean").write_text("")
    copy(model / "model")
    assert not (model / "model/core/Planner/Extra.lean").exists()
    assert planner(model, "report", "model", "requirements.toml").returncode == 0


def test_requirements_are_checked_before_the_model_is_asked(model):
    (model / "requirements.toml").write_text('[metric]\nobjective = "latency"\n[workload]\nclaim = 1\n')
    assert "faults" in planner(model, "report", "model", "requirements.toml").stderr


def test_prices_are_absolute_only_on_the_machine_they_were_measured_on():
    priced = {"machine": "local", "fingerprint": {"cores": 8, "cpu": "X"}}
    assert measured_on(priced, "local", {"cores": 8, "cpu": "X", "burst_credits": 0})
    assert not measured_on(priced, "local", {"cores": 4, "cpu": "X"})
    assert not measured_on(priced, "production", {"cores": 8, "cpu": "X"})
    assert not measured_on({"machine": "local"}, "local", {"cores": 8})


def test_a_target_described_by_hand_matches_on_the_facts_it_states():
    priced = {"machine": "production", "fingerprint": {"cores": 2.0, "memory_bytes": 4096, "cpu": "X"}}
    assert measured_on(priced, "production", {"cores": 2, "memory_bytes": 4096, "price_per_hour": 1})
    assert not measured_on(priced, "production", {"cores": 4, "memory_bytes": 4096})
    assert not measured_on(priced, "production", {"price_per_hour": 1})
