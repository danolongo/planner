# Planner

A Claude Code plugin that plans and builds backends. It questions the user
until the requirements are precise, models candidate designs in Lean, discards
the ones it can refute, proves the rest safe, and ranks the survivors against
the user's own performance metric using costs measured on the target hardware.
The winner is then built against a sealed stress-test suite.

## Using it

```
/plugin install planner --marketplace danolongo/planner
/planner:plan-backend an order service that never double-charges
```

The skill needs Lean 4.36, `uv`, `vegeta`, `pgbench` and `redis-benchmark` on
the machine, plus a scratch Postgres and Redis to measure and test against.
To try it from a checkout, start Claude Code with `claude --plugin-dir .`.

## What is in the repo

| Path | Role |
|---|---|
| `skills/plan-backend/` | The skill: grill, formalize, price and rank, freeze the tests, build |
| `agents/` | The test author, who writes the sealed suite, and the builder, who cannot change it |
| `skills/plan-backend/units.md` | Catalogue of worked measurement recipes the agent chooses from and adapts |
| `lean/Planner/Core.lean` | Transition systems, the invariant rule, bounded counterexample search |
| `lean/Planner/Metric.lean` | Rules that combine unit prices into predictions, each with its assumption |
| `lean/OrderService.lean` | Example model: four designs of an idempotent order write path, with its own units |
| `planner/machine.py` | Detects the local machine as a table of facts; deployment targets are added beside it |
| `planner/probe.py` | Runs a plan's measurement recipes and records the machine they ran on; knows no technology |
| `planner/rank.py` | Hands prices, requirements and the target machine's facts to the Lean model, which does the ranking |
| `examples/order-service/units.toml` | The example's recipes: what each of its units costs on this machine |
| `planner/runner.py` | Seals a test suite and runs it against a submitted backend |
| `planner/fixtures.py` | What every sealed suite gets: the backend, its database, load generation, the Lean oracle |
| `planner/server.py` | MCP server through which the builder submits a backend |
| `examples/order-service/suite/` | The sealed suite: requirements, functional tests, stress tests |
| `examples/order-service/backend/` | A reference Go backend built to the winning design |

## Running the example by hand

Needs Lean 4.36, `uv`, Go, `vegeta`, `jq`, `pgbench`, `redis-benchmark`, and a scratch Postgres and Redis.

```sh
# Plan: verdicts and paths from Lean, units priced on this machine, ranked by the model.
lake -d lean exe order-service > designs.json
export POSTGRES=postgresql://user:pass@host/scratch REDIS=redis://host:6379
uv run python -m planner.machine > machines.toml
uv run python -m planner.probe examples/order-service/units.toml > prices.json
uv run python -m planner.rank examples/order-service/suite/requirements.toml machines.toml prices.json lake -d lean exe order-service

# Test: seal the suite together with the Lean model, then run a backend against it.
export PLANNER_POSTGRES=postgresql://user:pass@host/postgres
seal=$(uv run python -m planner.runner seal examples/order-service/suite lean)
uv run python -m planner.runner run $seal examples/order-service/backend examples/order-service/suite lean

uv run pytest
```

In local mode the seal makes tampering evident, not impossible: the builder
shares the machine. Run the MCP server on a separate host for a hard boundary.
