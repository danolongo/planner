# Planner

A Claude Code plugin (in progress) that plans and builds backends. It questions
the user until the requirements are precise, models candidate designs in Lean,
discards the ones it can refute, proves the rest safe, and ranks the survivors
against the user's own performance metric using costs measured on the target
hardware. The winner is then built against a sealed stress-test suite.

## What exists so far

| Path | Role |
|---|---|
| `lean/Planner/Core.lean` | Transition systems, the invariant rule, bounded counterexample search, cost units |
| `lean/OrderService.lean` | Example model: four designs of an idempotent order write path |
| `planner/probe.py` | Measures each cost unit on this machine and fingerprints the hardware |
| `planner/rank.py` | Ranks the proven designs for a given metric and workload |
| `planner/runner.py` | Seals a test suite and runs it against a submitted backend |
| `planner/fixtures.py` | What every sealed suite gets: the backend, its database, load generation, the Lean oracle |
| `planner/server.py` | MCP server through which the builder submits a backend |
| `examples/order-service/suite/` | The sealed suite: requirements, functional tests, stress tests |
| `examples/order-service/backend/` | A reference Go backend built to the winning design |

## Running the example

Needs Lean 4.36, `uv`, Go, `vegeta`, `pgbench`, `redis-benchmark`, and a scratch Postgres and Redis.

```sh
# Plan: verdicts and costs from Lean, priced on this machine, ranked for the user's metric.
lake -d lean exe order-service > designs.json
uv run python -m planner.probe postgresql://user:pass@host/scratch redis://host:6379 > calibration.json
uv run python -m planner.rank designs.json calibration.json examples/order-service/suite/requirements.toml

# Test: seal the suite together with the Lean model, then run a backend against it.
export PLANNER_POSTGRES=postgresql://user:pass@host/postgres
seal=$(uv run python -m planner.runner seal examples/order-service/suite lean)
uv run python -m planner.runner run $seal examples/order-service/backend examples/order-service/suite lean

uv run pytest
```

In local mode the seal makes tampering evident, not impossible: the builder
shares the machine. Run the MCP server on a separate host for a hard boundary.
