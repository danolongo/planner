from planner.rank import Requirements, rank

CONSTANTS = {
    "db": {"mean": 1e-3, "p99": 4e-3},
    "cache": {"mean": 1e-4, "p99": 2e-4},
}
DESIGNS = [
    {"design": "unsafe", "proved": False, "costs": {"hit": {"cache": 1}}},
    {"design": "direct", "proved": True, "costs": {"hit": {"db": 1}, "miss": {"db": 1}}},
    {"design": "cached", "proved": True, "costs": {"hit": {"cache": 1}, "miss": {"db": 1, "cache": 2}}},
]


def requirements(objective, hit):
    return Requirements(metric={"objective": objective}, workload={"hit": hit, "miss": 1 - hit})


def test_refuted_designs_are_never_ranked():
    assert "unsafe" not in [r["design"] for r in rank(DESIGNS, CONSTANTS, requirements("latency", 0.5))]


def test_workload_mix_decides_the_winner():
    assert rank(DESIGNS, CONSTANTS, requirements("latency", 0.9))[0]["design"] == "cached"
    assert rank(DESIGNS, CONSTANTS, requirements("latency", 0.01))[0]["design"] == "direct"


def test_throughput_ranks_highest_first():
    best, worst = rank(DESIGNS, CONSTANTS, requirements("throughput", 0.9))
    assert best["predicted"] > worst["predicted"]
