"""Price a model's units on this machine.

Every unit comes with a recipe: a shell command that measures one operation on
the hardware the backend will run on. The probe runs the recipes it is given
and knows nothing about what they measure. A recipe prints either latency
samples separated by whitespace, or a JSON object with `mean`, `p50` and `p99`,
in the time unit it declares. The timing itself is done by the recipe's tools.
"""

import argparse
import json
import statistics
import subprocess
import sys
import tomllib
from pathlib import Path

import cpuinfo
import psutil

NANOSECONDS = {"s": 1e9, "ms": 1e6, "us": 1e3, "ns": 1}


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


def _shell(command: str, cwd: Path) -> str:
    return subprocess.run(["bash", "-euo", "pipefail", "-c", command], cwd=cwd, check=True,
                          stdout=subprocess.PIPE, text=True).stdout


def summarise(output: str, unit: str) -> dict[str, int]:
    """A recipe's output as nanoseconds: its mean, median and 99th percentile."""
    try:
        summary = json.loads(output)
    except ValueError:
        samples = [float(sample) for sample in output.split()]
        centiles = statistics.quantiles(samples, n=100)
        summary = {"mean": statistics.fmean(samples), "p50": centiles[49], "p99": centiles[98]}
    return {name: round(summary[name] * NANOSECONDS[unit]) for name in ("mean", "p50", "p99")}


def price(recipes: Path) -> dict:
    """Run every recipe in the file, after its optional top-level `setup` command."""
    units = tomllib.loads(recipes.read_text())
    if setup := units.pop("setup", None):
        _shell(setup, recipes.parent)
    psutil.cpu_times_percent()  # start the window that the steal figure covers
    prices = {name: summarise(_shell(unit["run"], recipes.parent), unit["unit"])
              for name, unit in units.items()}
    return {
        "fingerprint": fingerprint(),
        # CPU time the hypervisor gave to other tenants while we measured.
        "steal_percent": getattr(psutil.cpu_times_percent(), "steal", 0.0),
        "prices": prices,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("recipes", type=Path, help="TOML file with one recipe per unit")
    json.dump(price(parser.parse_args().recipes), sys.stdout, indent=2)


if __name__ == "__main__":
    main()
