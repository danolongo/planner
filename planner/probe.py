"""Price a model's units on this machine.

Every unit comes with a recipe: a shell command that measures one operation on
the machine it runs on. Prices do not carry over to another machine. The probe runs the recipes it is given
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

import psutil

from planner.machine import fingerprint

NANOSECONDS = {"s": 1e9, "ms": 1e6, "us": 1e3, "ns": 1}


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


def price(recipes: Path, machine: str = "local") -> dict:
    """Run every recipe in the file, after its optional top-level `setup` command.

    The prices hold only for `machine`, the plan's name for where this runs."""
    units = tomllib.loads(recipes.read_text())
    if setup := units.pop("setup", None):
        _shell(setup, recipes.parent)
    psutil.cpu_times_percent()  # start the window that the steal figure covers
    prices = {name: summarise(_shell(unit["run"], recipes.parent), unit["unit"])
              for name, unit in units.items()}
    return {
        "machine": machine,
        "fingerprint": fingerprint(),
        # CPU time the hypervisor gave to other tenants while we measured.
        "steal_percent": getattr(psutil.cpu_times_percent(), "steal", 0.0),
        "prices": prices,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("recipes", type=Path, help="TOML file with one recipe per unit")
    parser.add_argument("--machine", default="local", help="the plan's name for this machine")
    args = parser.parse_args()
    json.dump(price(args.recipes, args.machine), sys.stdout, indent=2)


if __name__ == "__main__":
    main()
