"""The user's requirements as the sealed test suites read them."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, PositiveFloat, PositiveInt


class Metric(BaseModel):
    """What the user asked the system to be best at."""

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
    """The load the stress test applies while measuring the metric. A plan adds
    whatever else shapes its load, such as `connections`."""

    model_config = ConfigDict(extra="allow")
    rate: PositiveInt
    seconds: PositiveInt


class Scenario(BaseModel):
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
