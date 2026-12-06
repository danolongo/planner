import json
import random
import time
from collections import Counter

import httpx


def reserve(sku, quantity=1):
    return ("POST", f"/items/{sku}/reserve", json.dumps({"quantity": quantity}).encode())


def sku_of(result):
    return result["url"].split("/")[-2]


def test_races_and_a_crash_never_break_the_invariant(backend, attack, database, oracle):
    """Sixteen simultaneous reservations per item, asking for more than three times
    its stock, with the backend killed mid-run."""
    initial = 7  # not a multiple of every quantity: some requests meet 0 < stock < quantity
    quantity = {f"race-{n}": 1 + n % 3 for n in range(1000)}
    with httpx.Client(base_url=backend.url) as client:
        for sku in quantity:
            client.put(f"/items/{sku}", json={"stock": initial}).raise_for_status()

    def crash():
        time.sleep(2)
        backend.restart()

    results, _ = attack([reserve(sku, q) for sku, q in quantity.items() for _ in range(16)],
                        rate=4000, during=crash)
    granted = Counter(sku_of(r) for r in results if r["code"] == 200)
    stock = dict(database.execute("SELECT sku, stock FROM items WHERE sku LIKE 'race-%'"))
    assert granted, "no reservation succeeded"
    assert oracle([{"sku": sku, "initial": initial, "stock": stock[sku], "acked": granted[sku] * q}
                   for sku, q in quantity.items()]) == []


def test_meets_the_metric_under_the_agreed_load(backend, attack, requirements, record_property):
    rate = requirements.load.rate
    skus = {"available": [f"hot-{i}" for i in range(4)], "soldOut": ["gone"]}
    cases = random.Random(0).choices(list(requirements.workload), requirements.workload.values(),
                                     k=rate * (requirements.load.seconds + 1))
    rng = random.Random(1)
    targets = [reserve(rng.choice(skus[case])) for case in cases]

    for sku in skus["available"]:
        httpx.put(f"{backend.url}/items/{sku}", json={"stock": len(targets)}).raise_for_status()
    # A sold-out item is one whose last unit a reservation took, as the model prices it.
    httpx.put(f"{backend.url}/items/gone", json={"stock": 1}).raise_for_status()
    httpx.post(f"{backend.url}/items/gone/reserve", json={"quantity": 1}).raise_for_status()

    # Warm up first: the metric is for steady state, not a backend that has just started.
    attack(targets[:rate], rate=rate)
    results, report = attack(targets[rate:], rate=rate)
    # Vegeta's own throughput ignores 409s, which are the right answer for a sold-out item.
    right = sum(r["code"] == (409 if sku_of(r) == "gone" else 200) for r in results)
    measured = {
        "mean": report["latencies"]["mean"] / 1e9,
        "p50": report["latencies"]["50th"] / 1e9,
        "p99": report["latencies"]["99th"] / 1e9,
        "throughput": right / ((report["duration"] + report["wait"]) / 1e9),
    }
    for name, value in measured.items():
        record_property(name, value)
    assert right == len(results), report["status_codes"]
    assert requirements.metric.met_by(measured), measured
