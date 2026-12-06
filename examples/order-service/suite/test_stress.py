import random
import time

BODY = b'{"item": "book"}'


def put(key):
    return ("PUT", f"/orders/{key}", BODY)


def test_races_and_a_crash_never_break_the_invariant(backend, attack, database, oracle):
    """Eight simultaneous requests per key, with the backend killed mid-run."""
    keys = [f"race-{i // 8}" for i in range(16_000)]

    def crash():
        time.sleep(2)
        backend.restart()

    results, _ = attack([put(key) for key in keys], rate=4000, during=crash)
    acked = {r["url"].rsplit("/", 1)[1] for r in results if 200 <= r["code"] < 300}
    rows = dict(database.execute(
        "SELECT idempotency_key, count(*) FROM orders"
        " WHERE idempotency_key LIKE 'race-%' GROUP BY 1"))
    assert acked, "no request succeeded"
    assert oracle([{"key": key, "orders": rows.get(key, 0), "acked": key in acked}
                   for key in set(keys)]) == []


def test_meets_the_metric_under_the_agreed_load(backend, attack, requirements, record_property):
    rng = random.Random(0)
    total = sum(requirements.workload.values())
    keys = []
    for i in range(requirements.load.rate * requirements.load.seconds):
        retry = keys and rng.random() < requirements.workload["duplicate"] / total
        keys.append(rng.choice(keys) if retry else f"load-{i}")

    # Warm up first: the metric is for steady state, not a backend that has just started.
    attack([put(f"warm-{i}") for i in range(requirements.load.rate)], rate=requirements.load.rate)
    _, report = attack([put(key) for key in keys], rate=requirements.load.rate)
    measured = {
        "mean": report["latencies"]["mean"] / 1e9,
        "p50": report["latencies"]["50th"] / 1e9,
        "p99": report["latencies"]["99th"] / 1e9,
        "throughput": report["throughput"],
    }
    for name, value in measured.items():
        record_property(name, value)
    assert report["success"] == 1, report["errors"]
    assert requirements.metric.met_by(measured), measured
