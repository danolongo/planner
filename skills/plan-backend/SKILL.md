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
- **Hardware**: the instance type and where the stores run relative to the
  backend. Ask even for cloud deployments: shared cores, burst credits and
  network disks change the answer.
- **Stack**: language and stores.

Write the result to `plan/suite/requirements.toml` in the example's format and
read it back to the user for agreement.

## 2. Formalize

Create a Lean project in `plan/model/` that requires the core by path:

```toml
[[require]]
name = "planner"
path = "${CLAUDE_PLUGIN_ROOT}/lean"
```

Model the system as the example does: a state, one atomic store operation per
handler step, an interleaving scheduler, the invariants as a decidable `Safe`,
and at least three candidate designs including the obvious naive one. Costs use
the units of `Planner.Cost`; if a design needs a unit that is not there, stop
and tell the user, because nothing measures it yet.

The executable must behave as the example's `Main.lean` does: with no argument
it prints every design's verdict, counterexample and per-case costs; with
`check` it reads observations and prints those that violate `Safe`.

Rules:

- `lake build` must pass with no `sorry` and no added axioms.
- A design is proven only if it is in the list the safety theorem covers.
- Never weaken an invariant to get a proof through. If you cannot prove a
  design, report it as unproven.

Save the output as `plan/designs.json`, then explain it to the user in plain
language: each invariant, each refuted design told as the story of its
counterexample, and what was proven about the rest. Do not lead with Lean
code; say where it is for anyone who wants to read it.

## 3. Price and rank

Measure the cost units on the hardware the backend will run on, against a
scratch Postgres and Redis whose addresses the user gives you:

```sh
PLANNER planner.probe POSTGRES_URI REDIS_URI > plan/calibration.json
PLANNER planner.rank plan/designs.json plan/calibration.json plan/suite/requirements.toml
```

Read the fingerprint before the ranking. If it is not the hardware the user
named, say the ranking only holds for this machine. Point out a CPU limit,
a memory limit, or steal above a few percent, since each makes the figures
less stable. Show the ranking with its predicted figures and name the winner;
if the top two are within a tenth of each other, say so and let the user choose.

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
test's verdict, the measured metric beside the prediction and the target, and
the hardware fingerprint it was measured on. A measurement on other hardware
than the target is a rehearsal, not a result; say which it was.

Be plain about the limit of local mode: the builder shares this machine, so the
seal makes tampering evident rather than impossible.
