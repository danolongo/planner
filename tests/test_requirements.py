import pytest
from pydantic import ValidationError

from planner.requirements import Metric, Requirements


def test_a_plan_can_hold_bounds_and_further_scenarios():
    requirements = Requirements.model_validate({
        "metric": {"objective": "latency", "percentile": "p99", "target": 0.01},
        "workload": {"claim": 1},
        "faults": [],
        "bounds": {"lease": 10},
        "scenarios": {"acks": {"metric": {"objective": "latency", "target": 0.005},
                               "load": {"rate": 2000, "seconds": 10, "connections": 64}, "workload": {"ack": 1}}},
    })
    assert requirements.bounds["lease"] == 10
    assert not requirements.scenarios["acks"].metric.met_by({"mean": 0.006})
    assert requirements.scenarios["acks"].load.connections == 64


def test_any_percentile_is_read_from_the_measurement_by_name():
    metric = Metric(objective="latency", percentile="p99.9", target=0.01)
    assert metric.met_by({"p99": 0.02, "p99.9": 0.009})
    assert not metric.met_by({"p99": 0.009, "p99.9": 0.02})
    with pytest.raises(ValidationError):
        Metric(objective="latency", percentile="99th")


def test_a_missing_measurement_does_not_meet_a_target():
    assert not Metric(objective="latency", target=0.01).met_by({})
    assert not Metric(objective="throughput", target=100).met_by({})
    assert Metric(objective="throughput").met_by({})


def test_a_plan_names_the_faults_it_survives():
    requirements = Requirements.model_validate({
        "metric": {"objective": "latency"}, "workload": {"claim": 1}, "faults": ["crash"]})
    assert requirements.faults == ["crash"]


PLAN = {"metric": {"objective": "latency"}, "workload": {"claim": 1}, "faults": []}


@pytest.mark.parametrize("typo", [
    {"fautls": ["crash"]},
    {"bound": {"lease": 10}},
    {"metric": {"objective": "latency", "taget": 0.01}},
    {"scenarios": {"batch": {"metric": {"objective": "latency"}, "workload": {"a": 1}, "lod": {}}}},
])
def test_a_misspelt_key_is_refused(typo):
    with pytest.raises(ValidationError):
        Requirements.model_validate(PLAN | typo)


def test_faults_must_be_written_even_when_none_are_agreed():
    with pytest.raises(ValidationError, match="faults"):
        Requirements.model_validate({key: value for key, value in PLAN.items() if key != "faults"})
    assert Requirements.model_validate(PLAN).faults == []
