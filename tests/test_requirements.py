from planner.requirements import Requirements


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
