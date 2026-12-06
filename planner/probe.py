"""Measure what one unit of each model cost takes on this machine.

Run it on the application host against the stores as deployed, so that every
figure includes the network between them. The timing is done by pgbench and
redis-benchmark with a single client, matching the uncontended costs the Lean
model reports. pgbench creates its own `pgbench_*` tables: use a scratch database.
"""

import argparse
import csv
import json
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

import cpuinfo
import psutil

READ = """\\set aid random(1, 100000 * :scale)
SELECT abalance FROM pgbench_accounts WHERE aid = :aid;
"""
WRITE = """\\set aid random(1, 100000 * :scale)
UPDATE pgbench_accounts SET abalance = abalance + 1 WHERE aid = :aid;
"""


def _read(path: str) -> str | None:
    try:
        return Path(path).read_text().strip()
    except OSError:
        return None


def fingerprint() -> dict:
    """What identifies this hardware, including the limits virtualisation puts on it."""
    cpu = cpuinfo.get_cpu_info()
    return {
        "cpu": cpu.get("brand_raw"),
        "logical_cores": psutil.cpu_count(),
        "physical_cores": psutil.cpu_count(logical=False),
        "memory_bytes": psutil.virtual_memory().total,
        "virtualized": "hypervisor" in cpu.get("flags", []),
        "vendor": _read("/sys/class/dmi/id/sys_vendor"),
        "instance_type": _read("/sys/class/dmi/id/product_name"),
        "cpu_limit": _read("/sys/fs/cgroup/cpu.max"),
        "memory_limit": _read("/sys/fs/cgroup/memory.max"),
    }


def _pgbench(postgres: str, script: str, seconds: int) -> dict:
    """Latency in seconds of a one-statement transaction."""
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(
            ["pgbench", "--no-vacuum", "--file=/dev/stdin", f"--time={seconds}",
             "--log", f"--log-prefix={tmp}/tx", postgres],
            input=script, text=True, check=True, capture_output=True,
        )
        latencies = [
            int(line.split()[2]) / 1e6
            for log in Path(tmp).iterdir()
            for line in log.read_text().splitlines()
        ]
    centiles = statistics.quantiles(latencies, n=100)
    return {"mean": statistics.fmean(latencies), "p50": centiles[49], "p99": centiles[98]}


def _redis(redis: str, requests: int) -> dict:
    """Latency in seconds of a cache `GET`."""
    out = subprocess.run(
        ["redis-benchmark", "-u", redis, "-t", "get", "-c", "1", "-n", str(requests), "--csv"],
        text=True, check=True, capture_output=True,
    ).stdout
    row = next(csv.DictReader(out.splitlines()))
    return {name: float(row[f"{column}_latency_ms"]) / 1e3
            for name, column in [("mean", "avg"), ("p50", "p50"), ("p99", "p99")]}


def calibrate(postgres: str, redis: str, scale: int, seconds: int) -> dict:
    subprocess.run(["pgbench", "--initialize", "--quiet", f"--scale={scale}", postgres],
                   check=True, capture_output=True)
    psutil.cpu_times_percent()  # start the window that the steal figure covers
    constants = {
        "dbReads": _pgbench(postgres, READ, seconds),
        "dbWrites": _pgbench(postgres, WRITE, seconds),
        "cacheOps": _redis(redis, requests=100_000),
    }
    return {
        "fingerprint": fingerprint(),
        # CPU time the hypervisor gave to other tenants while we measured.
        "steal_percent": getattr(psutil.cpu_times_percent(), "steal", 0.0),
        "constants": constants,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("postgres", help="URI of a scratch Postgres database")
    parser.add_argument("redis", help="URI of the Redis cache")
    parser.add_argument("--scale", type=int, default=10, help="table size, in units of 100k rows")
    parser.add_argument("--seconds", type=int, default=10, help="duration of each database run")
    json.dump(calibrate(**vars(parser.parse_args())), sys.stdout, indent=2)


if __name__ == "__main__":
    main()
