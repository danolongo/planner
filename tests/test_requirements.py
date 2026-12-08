import pytest
from pydantic import ValidationError

from planner.requirements import Metric, Requirements


def test_a_plan_can_hold_bounds_and_further_scenarios():
    requirements = Requirements.model_validate({
        "metric": {"objective": "latency", "percentile": "p99", "target": 0.01},
        "workload": {"claim": 1},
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
