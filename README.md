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
| `examples/order-service/` | Requirements for the example |

## Running the example

Needs Lean 4.36, `uv`, `pgbench`, `redis-benchmark`, and a scratch Postgres and Redis.

```sh
lake -d lean exe order-service > designs.json
uv run python -m planner.probe postgresql://user:pass@host/scratch redis://host:6379 > calibration.json
uv run python -m planner.rank designs.json calibration.json examples/order-service/requirements.toml
uv run pytest
```
