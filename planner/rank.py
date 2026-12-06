"""Rank the designs a Lean model proved safe by their predicted cost on measured hardware.

The prediction for a design is the workload-weighted count of each operation
times what the probe measured for it. Summing percentiles overestimates the
percentile of the sum, which is fine for ordering designs; the stress test
measures the real figure.
"""

import argparse
import json
import sys
import tomllib
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, PositiveFloat, PositiveInt


class Metric(BaseModel):
    """What the user asked the backend to be best at."""

    objective: Literal["latency", "throughput"]
    percentile: Literal["mean", "p50", "p99"] = "mean"
    # Seconds for latency, requests per second for throughput.
    target: PositiveFloat | None = None

    def met_by(self, measured: dict[str, float]) -> bool:
        if self.target is None:
            return True
        if self.objective == "throughput":
            return measured["throughput"] >= self.target
        return measured[self.percentile] <= self.target


class Load(BaseModel):
    """The load the stress test applies while measuring the metric."""

    rate: PositiveInt
    seconds: PositiveInt


class Requirements(BaseModel):
    metric: Metric
    load: Load | None = None
    # Share of requests in each case the model prices, e.g. fresh and duplicate.
    workload: dict[str, PositiveFloat]


def predict(design: dict, constants: dict, requirements: Requirements) -> float:
    """Predicted seconds per request for the latency objective, requests per second
    per connection for throughput."""
    percentile = requirements.metric.percentile
    total = sum(requirements.workload.values())
    seconds = sum(
        share / total * count * constants[unit][percentile]
        for case, share in requirements.workload.items()
        for unit, count in design["costs"][case].items()
    )
    return seconds if requirements.metric.objective == "latency" else 1 / seconds


def rank(designs: list[dict], constants: dict, requirements: Requirements) -> list[dict]:
    """Proven designs, best first. Refuted designs are never ranked."""
    scored = [
        {"design": d["design"], "predicted": predict(d, constants, requirements)}
        for d in designs if d["proved"]
    ]
    return sorted(scored, key=lambda s: s["predicted"],
                  reverse=requirements.metric.objective == "throughput")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("designs", type=Path, help="JSON written by the Lean model")
    parser.add_argument("calibration", type=Path, help="JSON written by planner.probe")
    parser.add_argument("requirements", type=Path, help="TOML agreed with the user")
    args = parser.parse_args()
    requirements = Requirements.model_validate(tomllib.loads(args.requirements.read_text()))
    constants = json.loads(args.calibration.read_text())["constants"]
    json.dump(rank(json.loads(args.designs.read_text()), constants, requirements),
              sys.stdout, indent=2)


if __name__ == "__main__":
    main()
