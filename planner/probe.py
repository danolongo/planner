"""Price a model's units on this machine.

Every unit comes with a recipe: a shell command that measures one operation on
the machine it runs on. Prices do not carry over to another machine. The
probe runs the recipes it is given and knows nothing about what they measure.
A recipe prints either latency samples separated by whitespace, or a JSON
object with `mean`, `p50`, `p99` and any other percentile it measures, such as
`p99.9`, in the time unit it declares. The timing itself is done by the
recipe's tools.

One run of a recipe is one sample of a noisy machine, so each recipe runs
several times: the price is the median run, and `spread` says how far apart
the runs' means were.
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
    """A recipe's output as nanoseconds. Percentiles of samples are interpolated
    between the samples, so they never leave the range observed."""
    if output.lstrip().startswith("{"):
        summary = json.loads(output)
    else:
        samples = [float(sample) for sample in output.split()]
        centiles = statistics.quantiles(samples, n=100, method="inclusive")
        summary = {"mean": statistics.fmean(samples), "p50": centiles[49], "p99": centiles[98]}
    return {name: round(figure * NANOSECONDS[unit]) for name, figure in summary.items()}


def _measure(name: str, unit: dict, cwd: Path) -> dict[str, int]:
    output = _shell(unit["run"], cwd)
    if not output.strip():
        raise ValueError(f"the recipe for {name!r} printed nothing")
    summary = summarise(output, unit["unit"])
    if missing := [figure for figure in ("mean", "p50", "p99") if figure not in summary]:
        raise ValueError(f"the recipe for {name!r} gave no {', '.join(missing)}")
    return summary


def repeated(runs: list[dict[str, int]]) -> dict:
    """The median of several runs of one recipe, and the ratio of the slowest
    run's mean to the fastest's."""
    means = [run["mean"] for run in runs]
    return {name: round(statistics.median(run[name] for run in runs)) for name in runs[0]} | {
        "spread": round(max(means) / max(min(means), 1), 2)}


def price(recipes: Path, machine: str = "local", runs: int = 3) -> dict:
    """Run every recipe in the file `runs` times, after its optional top-level
    `setup` command.

    The prices hold only for `machine`, the plan's name for where this runs."""
    units = tomllib.loads(recipes.read_text())
    if setup := units.pop("setup", None):
        _shell(setup, recipes.parent)
    psutil.cpu_times_percent()  # start the window that the steal figure covers
    prices = {name: repeated([_measure(name, unit, recipes.parent) for _ in range(runs)])
              for name, unit in units.items()}
    return {
        "machine": machine,
        "fingerprint": fingerprint(),
        # CPU time the hypervisor gave to other tenants while we measured;
        # None where the platform does not report it.
        "steal_percent": getattr(psutil.cpu_times_percent(), "steal", None),
        "prices": prices,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("recipes", type=Path, help="TOML file with one recipe per unit")
    parser.add_argument("--machine", default="local", help="the plan's name for this machine")
    parser.add_argument("--runs", type=int, default=3, help="times to run each recipe")
    args = parser.parse_args()
    json.dump(price(args.recipes, args.machine, args.runs), sys.stdout, indent=2)


if __name__ == "__main__":
    main()
