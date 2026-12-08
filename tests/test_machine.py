import json
import subprocess
import sys
import tomllib

from planner.machine import fingerprint
from planner.rank import measured_on


def test_this_machine_prints_as_a_table_of_facts():
    table = subprocess.run([sys.executable, "-m", "planner.machine", "laptop"],
                           check=True, capture_output=True, text=True).stdout
    assert tomllib.loads(table) == {"laptop": fingerprint()}
    assert fingerprint()["cores"] > 0


def test_the_model_is_asked_about_the_named_machine(tmp_path):
    (tmp_path / "requirements.toml").write_text("[metric]\ntarget = 1\n")
    (tmp_path / "machines.toml").write_text("[local]\ncores = 8\n[production]\ncores = 2\n")
    (tmp_path / "prices.json").write_text('{"machine": "local", "prices": {"read": {"mean": 7}}}')
    # A model that answers `predict` with the question it was asked.
    model = [sys.executable, "-c", "import sys; print(sys.stdin.read())"]
    answer = json.loads(subprocess.run(
        [sys.executable, "-m", "planner.rank", "--machine", "production", tmp_path / "requirements.toml",
         tmp_path / "machines.toml", tmp_path / "prices.json", *model],
        check=True, capture_output=True, text=True).stdout)
    assert answer == {
        "machine": "production", "priced_on": "local", "absolute": False,
        "ranking": {"prices": {"read": {"mean": 7}}, "requirements": {"metric": {"target": 1}},
                    "machine": {"cores": 2}}}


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
