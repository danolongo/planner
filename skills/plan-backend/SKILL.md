---
name: plan-backend
description: Plan and build a backend rigorously. Challenges the user's requirements, proves candidate designs in Lean, ranks the proven ones on measured hardware against the user's own performance metric, then builds the winner against a sealed stress-test suite. Use when the user wants a backend designed or built with correctness and performance evidence.
argument-hint: "[what the backend should do]"
---

# Plan a backend

Work through the five phases in order. Each ends with something the user has
seen and agreed to; do not start a phase before the previous one is agreed.
Everything you produce goes under `plan/` in the user's project, and the
backend itself under `backend/`.

`PLANNER` below stands for `uv run --project "${CLAUDE_PLUGIN_ROOT}" python -m`.
The worked example to imitate throughout is `${CLAUDE_PLUGIN_ROOT}/examples/order-service`
with its model in `${CLAUDE_PLUGIN_ROOT}/lean`.

## 1. Grill

Before the first question, record the machine you are running on:

```sh
PLANNER planner.machine > plan/machines.toml
```

Interrogate the user until nothing below is vague. Ask one question at a time,
give your recommended answer with each, and challenge answers that are
convenient rather than true ("it never fails", "as fast as possible").

- **Operations**: each endpoint, its inputs, and what it promises.
- **Invariants**: what must never happen, in plain words, including under
  retries, concurrent requests and crashes.
- **Metric**: the user defines it; never assume it. An objective (`latency` or
  `throughput`), a percentile, and a numeric target.
- **Load and workload**: the request rate the metric must hold under, and the
  share of requests in each case that costs differently (first request against
  retry, hit against miss).
- **Machines**: where the backend will run. Show the user what was detected
  as `local` and ask whether that is the deployment target; it often is not.
  For each target add a named table to `plan/machines.toml` with the facts
  the user gives, in the names `local` uses where they apply: cores, memory,
  and whatever else limits it, such as a cap on concurrent requests, an
  instance count, a start-up delay, burst credits or a network disk. Ask
  where the stores run relative to the backend. Then ask whether measurements
  can be run on the target or on a machine like it; if they cannot, tell the
  user now that the plan will order the designs but not predict their figures.
- **Data**: how large it will be and how unevenly requests fall on it, such
  as the number of hot keys. These go in a `[data]` table of the requirements.
- **Stack**: language and stores.
- **What can be measured**: where the stores to measure against are and how to
  reach them, and which operations the user expects to dominate or to
  contend. Settle this now so that pricing does not
  have to come back with questions.

Write the result to `plan/suite/requirements.toml` in the example's format and
read it and `plan/machines.toml` back to the user for agreement.

## 2. Formalize

Create a Lean project in `plan/model/` that requires the core by path:

```toml
[[require]]
name = "planner"
path = "${CLAUDE_PLUGIN_ROOT}/lean"
```

Model the system as the example does: a state, one atomic operation per
handler step, an interleaving scheduler, the invariants as a decidable `Safe`,
and at least three candidate designs including the obvious naive one.

The model declares its own **units**: the operations its designs perform that
take time worth counting. Nothing in the core names a technology, so choose
units for this system, reading [units.md](units.md) for how to choose them and
for worked examples. Each handler step performs one unit, and each case of the
workload is the path of units a request takes.

Name the executable `model`. It must behave as the example's `Main.lean` does:

- with no argument it prints every design's verdict, counterexample and paths;
- with `predict` it reads the prices, the requirements and the target
  machine's facts, and prints the proven designs ranked for the user's
  metric, each with whether it meets the target;
- with `check` it reads observations and prints those that violate `Safe`.

A model assumes nothing about the machine or the data. Whatever a design
depends on, such as the number of cores or of hot keys, it reads with `need`
from the machine's facts or the requirements, as
`${CLAUDE_PLUGIN_ROOT}/examples/inventory/plan/model/Main.lean` does. What a
design chooses for itself, such as a pool's size, stays in the model, written
in terms of those facts. If a fact it needs was never asked for, ask the user
and add it to `plan/machines.toml`; do not guess it.

Rules:

- `lake build` must pass with no `sorry` and no added axioms.
- A design is proven only if it is in the list the safety theorem covers.
- Never weaken an invariant to get a proof through. If you cannot prove a
  design, report it as unproven.
- Where one design's path is contained in another's, prove it with
  `Path.time_le_of_sublist`: that ranking holds on any hardware.

Save the output as `plan/designs.json`, then explain it to the user in plain
language: each invariant, each refuted design told as the story of its
counterexample, and what was proven about the rest. Do not lead with Lean
code; say where it is for anyone who wants to read it.

## 3. Price and rank

**Choose the rules.** `${CLAUDE_PLUGIN_ROOT}/lean/Planner/Metric.lean` holds the
rules that turn prices into predictions, each stating the assumption it rests
on. In `predict`, use the ones whose assumptions fit this system and this
metric, and say in its doc comment why they apply:

| The metric is about | Rule |
|---|---|
| Mean latency | `Workload.mean` with mean prices |
| A latency percentile | `Workload.worst` with percentile prices |
| Whether a rate can be sustained | `Resource.sustains` for every resource requests queue for |
| The highest sustainable rate | the smallest `Resource.capacity` |
| Latency at a given rate, when a resource runs hot | add `Resource.queued` for that resource |

A resource is anything with a fixed number of servers: a connection pool, the
cores, a lock on a hot row. If the system has behaviour none of the rules
covers, tell the user what the prediction leaves out rather than stretching a
rule to fit.

**Price the units.** Write `plan/units.toml` with one recipe per unit, adapted
from [units.md](units.md). Prices hold only for the machine they are measured
on, so run the probe on the target if the user said that is possible, naming
the machine, and otherwise here:

```sh
PLANNER planner.probe --machine local plan/units.toml > plan/prices/local.json
```

Point out steal above a few percent, which makes the figures less stable.

**Rank for the target.** Name the machine to predict for and the prices to use:

```sh
PLANNER planner.rank --machine production plan/suite/requirements.toml plan/machines.toml plan/prices/local.json lake -d plan/model exe model
```

Read `absolute` in the answer before anything else:

- `true`: the prices were measured on that machine, and the figures are
  predictions for it.
- `false`: the prices come from another machine. The order of the designs is
  the best available evidence, and anything proven with
  `Path.time_le_of_sublist` holds regardless, but the figures are not
  predictions. Say so, and do not scale prices by the ratio of two machines'
  specifications to make them look like predictions.

When the target is not `local`, rank for `local` as well. That prediction is
the one the build phase can check, and how well it holds says how far to
trust the model on the target.

Show the ranking against the target and name the winner; if the top two are
within a tenth of each other, say so and let the user choose.

## 4. Freeze the tests

Spawn the `planner:test-author` agent to write the suite in `plan/suite/`. Give
it the requirements, the operations, the invariants and the model's `check`
contract. It must not be given, and must not write, any backend code.

Review the suite with the user, then seal it together with the model:

```sh
PLANNER planner.runner seal plan/suite plan/model
```

Give the seal to the user and tell them it is their record of the tests they
agreed to. From here on nothing under `plan/` changes.

## 5. Build

Spawn the `planner:builder` agent with the winning design, the operations, the
contract in `plan/suite/suite.toml`, the seal, and this command, which needs
`PLANNER_POSTGRES` set to an admin connection URI:

```sh
PLANNER planner.runner run SEAL backend plan/suite plan/model
```

When the builder reports success, run that command yourself. Check that the
seal in the result is the one the user holds, then report to the user: every
test's verdict, the measured metric beside the prediction for the machine it
ran on and the target, and that machine's fingerprint. A measurement on
another machine than the deployment target is a rehearsal, not a result; say
which it was.

Be plain about the limit of local mode: the builder shares this machine, so the
seal makes tampering evident rather than impossible.
