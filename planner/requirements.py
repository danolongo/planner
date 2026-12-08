"""The user's requirements as the sealed test suites read them."""

import json
import sys
import tomllib
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, PositiveFloat, PositiveInt


class Strict(BaseModel):
    """A table whose keys are all known, so that a misspelt one is an error."""

    model_config = ConfigDict(extra="forbid")


class Metric(Strict):
    """What the user asked the system to be best at."""

    objective: Literal["latency", "throughput"]
    # `mean`, or a percentile such as `p50`, `p99` or `p99.9`.
    percentile: Annotated[str, Field(pattern=r"^(mean|p\d{1,2}(\.\d+)?)$")] = "mean"
    # Seconds for latency, requests per second for throughput.
    target: PositiveFloat | None = None

    def met_by(self, measured: dict[str, float]) -> bool:
        """Whether the measurement meets the target; one that lacks the figure does not."""
        if self.target is None:
            return True
        if self.objective == "throughput":
            return measured.get("throughput", 0) >= self.target
        return measured.get(self.percentile, float("inf")) <= self.target


class Load(BaseModel):
    """The load the stress test applies while measuring the metric. A plan adds
    whatever else shapes its load, such as `connections`."""

    model_config = ConfigDict(extra="allow")
    rate: PositiveInt
    seconds: PositiveInt


class Scenario(Strict):
    """One load the system must hold its metric under."""

    metric: Metric
    load: Load | None = None
    # Share of requests in each case the model prices, e.g. fresh and duplicate.
    workload: dict[str, PositiveFloat]


class Requirements(Scenario):
    # Sizes and skew the model's resources depend on, e.g. rows and hot keys.
    data: dict[str, PositiveFloat] = {}
    # Time limits the invariants name, in seconds, e.g. a lease or how stale a read may be.
    bounds: dict[str, PositiveFloat] = {}
    # Further loads with their own metric, by name, e.g. a nightly batch beside the daily traffic.
    scenarios: dict[str, Scenario] = {}
    # The faults the plan agreed to survive, by name; the model must contain each.
    # Required, so that leaving it out cannot skip the check; `[]` agrees on none.
    faults: list[str]


def main() -> None:
    """Print a requirements file as the JSON a model's report reads, after checking it."""
    text = Path(sys.argv[1]).read_text()
    Requirements.model_validate(tomllib.loads(text))
    json.dump({"requirements": tomllib.loads(text)}, sys.stdout)


if __name__ == "__main__":
    main()
