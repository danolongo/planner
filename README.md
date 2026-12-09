# Planner

A Claude Code plugin that plans and builds backends. It questions the user
until the requirements are precise, models candidate designs in Lean, discards
the ones it can refute, proves the models of the rest safe, and ranks the survivors against
the user's own performance metric using costs measured on the target hardware.
The winner is then built against a stress-test suite agreed beforehand.

What is proven is the model, against an invariant the user has read and
agreed says what they meant. Nothing but the suite and the builder following
the contract ties the built code to that model.

It is worth its cost where a design can be wrong in a way tests would miss,
such as an invariant under retries, concurrency or faults, or where designs
differ on a performance target. For an ordinary service it costs several
times what planning and building directly does and gives the same result;
[docs/benchmark](docs/benchmark/README.md) has the measurements.

## Using it

```
/plugin install planner --marketplace danolongo/planner
/planner:plan-backend an order service that never double-charges
```

The skill needs Lean 4.36 and `uv` on the machine, plus whatever the plan at
hand measures with and against: for the worked example, `vegeta`, `pgbench`
and a scratch Postgres.
To try it from a checkout, start Claude Code with `claude --plugin-dir .`.

## What is in the repo

| Path | Role |
|---|---|
| `skills/plan-backend/SKILL.md` | The skill: grill, formalize, price and rank, freeze the tests, build |
| `skills/plan-backend/units.md` | Catalogue of worked measurement recipes the agent chooses from and adapts |
| `skills/plan-backend/example.md` | One complete plan, file by file, for the agent to imitate |
| `agents/` | The test author, who writes the suite, and the builder, who is told not to change it and whose change would show |
| `lean/Planner/Core.lean` | Transition systems, the invariant rule, a search the core bounds, and verdicts: a design is proven only by a theorem whose axioms the build checks |
| `lean/Planner/Metric.lean` | Rules that combine unit prices into predictions, each with its assumption |
| `lean/Planner/Interface.lean` | How a model reads prices, requirements and machine facts |
| `planner/machine.py` | Detects the local machine as a table of facts; deployment targets are added beside it |
| `planner/probe.py` | Runs a plan's measurement recipes and records the machine they ran on; knows no technology |
| `planner/rank.py` | Hands prices, requirements and the target machine's facts to the Lean model, which does the ranking, and says whether the prices were measured on that machine by comparing its recorded facts |
| `planner/runner.py` | Runs a suite against a submitted backend. The seal is a checksum of the suite and what was agreed with it: it makes a change visible, it does not prevent one |
| `planner/fixtures.py` | What every suite gets: its requirements and the built snapshot. Starting, loading and breaking the system is the suite's own |
| `docs/examples/` | The backends planned and measured while developing the skill, and what they showed |
| `docs/benchmark/` | Five backends, then a storage engine and a matching engine, built one-shot, with a plan, and with the skill, and how they compared; and the matching engine again after the reviews |

The repository holds the skill and the tools it calls, and no example code.
The backends built with it, their designs, results and findings are written
up in [docs/examples](docs/examples/README.md) and
[docs/benchmark](docs/benchmark/README.md).

## Checking a change

```sh
lake -d lean build   # the core's proofs
uv run pytest        # the tools, and the worked example's model built against the core
```
