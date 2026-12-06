import json
import random
import secrets
import time

import httpx

# Redis outlives the run's database, so product ids must not repeat between runs.
RUN = secrets.token_hex(4)


def get(key):
    return ("GET", f"/products/{key}", b"")


def put(key, price):
    return ("PUT", f"/products/{key}", json.dumps({"price": price}).encode())


def test_races_and_crashes_never_leave_a_stale_price(backend, attack, database, oracle):
    """Per product, updates and reads in turn a quarter of a millisecond apart, so
    that reads fetch a price an update is replacing, with the backend killed
    three times mid-run."""
    keys = [f"{RUN}-race-{i // 8}" for i in range(16_000)]
    targets = [get(key) if i % 2 else put(key, i + 1) for i, key in enumerate(keys)]

    def crash():
        for _ in range(3):
            time.sleep(1)
            backend.restart()

    results, _ = attack(targets, rate=4000, during=crash)
    acked = {r["url"].rsplit("/", 1)[1] for r in results
             if r["method"] == "PUT" and 200 <= r["code"] < 300}
    stored = dict(database.execute(
        "SELECT id, price FROM products WHERE id LIKE %s", [f"{RUN}-race-%"]))
    assert acked, "no update succeeded"
    assert acked <= stored.keys(), "an acknowledged update is not in the database"
    with httpx.Client(base_url=backend.url) as client:
        observations = [
            {"key": key, "price": price, "read": client.get(f"/products/{key}").json()["price"]}
            for key, price in stored.items()]
    assert oracle(observations) == []


def test_meets_the_metric_under_the_agreed_load(backend, attack, database, requirements,
                                                record_property):
    rate, workload = requirements.load.rate, requirements.workload
    requests = rate * requirements.load.seconds
    total = sum(workload.values())
    # Products the backend has never seen cannot be cached: each is read once, a
    # miss. Updates go to products nobody reads, so they turn no hit into a miss.
    hot = [f"{RUN}-hot-{i}" for i in range(100)]
    cold = [f"{RUN}-cold-{i}" for i in range(round(requests * workload["miss"] / total))]
    updated = [f"{RUN}-updated-{i}" for i in range(round(requests * workload["update"] / total))]
    database.execute("INSERT INTO products (id, price) SELECT unnest(%s::text[]), 1",
                     [hot + cold + updated])
    rng = random.Random(0)
    hits = rng.choices(hot, k=requests - len(cold) - len(updated))
    targets = [get(key) for key in hits + cold] + [put(key, 2) for key in updated]
    rng.shuffle(targets)

    # Warm up first: the metric is for steady state, with the hot prices cached.
    attack([get(hot[i % len(hot)]) for i in range(rate)], rate=rate)
    _, report = attack(targets, rate=rate)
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
