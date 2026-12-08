---
name: plan-backend
description: Plan and build a backend rigorously. Challenges the user's requirements, proves candidate designs in Lean, ranks the proven ones on measured hardware against the user's own performance metric, then builds the winner against a stress-test suite agreed beforehand. Use when a backend has something to get wrong under concurrency or faults, or a performance target that designs would differ on, and the user wants evidence for the design. Not for ordinary services: it costs several times what planning and building directly does.
argument-hint: "[what the backend should do]"
---

# Plan a backend

Work through the five phases in order. Each ends with something the user has
seen and agreed to; do not start a phase before the previous one is agreed.
Everything you produce goes under `plan/` in the user's project, and the
backend itself under `backend/`.

`PLANNER` below stands for
`UV_PROJECT_ENVIRONMENT="${CLAUDE_PLUGIN_DATA}/venv" uv run --project "${CLAUDE_PLUGIN_ROOT}" python -m`.
Nothing is written into the plugin's own directory, which is replaced when
the plugin updates.
The worked example to imitate throughout is [example.md](example.md): a
complete plan, file by file.

## Before starting

Check three things, and stop with what to do about it if one fails, because
nothing after the grill works without them:

- `uv --version` answers.
- `lean --version` answers with the version in
  `${CLAUDE_PLUGIN_ROOT}/lean/lean-toolchain`. The core is written for that
  version and no other.
- The two paths in `PLANNER` above are real paths. If either still reads as
  a `${...}` placeholder or is empty, the skill was not loaded from an
  installed plugin; do not run its commands.

The tools a plan measures with are not known yet. Check for them when the
units and the suite's tools are chosen, in phases 3 and 4, before relying on
them.

Then say what this will cost and whether it is worth it. The skill earns its
cost where a design can be wrong in a way tests would miss (an invariant
under retries, concurrency or faults) or where designs differ on a
performance target. If the user's system has neither, tell them so and offer
to plan and build it directly instead.

## 1. Grill

Before the first question, record the machine you are running on:

```sh
PLANNER planner.machine > plan/machines.toml
```

Interrogate the user until nothing below is vague. Ask one question at a time,
give your recommended answer with each, and challenge answers that are
convenient rather than true ("it never fails", "as fast as possible").

- **Operations**: each operation, over whatever protocol it arrives by, its
  inputs, and what it promises. Ask once, in the user's terms, whether there
  is anything a client could send that is well formed but should be refused,
  such as an order too large or an upload too big. Do not ask for the range
  of each field: you state those yourself in the contract, below.
- **Invariants**: what must never happen, in plain words, including under
  retries, concurrent requests and crashes. Where one names a time, such as a
  lease or how stale a read may be, it goes in a `[bounds]` table of the
  requirements.
- **Faults**: what the system must survive, one at a time: the process killed
  at any instant, the machine losing power so that what was written but not
  yet made durable is gone or half there, an answer lost after the work was
  done so that the client retries, a store that is not durable being emptied,
  a store restarting, a clock stepping. For each, either it must be survived or the user says it
  is out of scope; write both lists down.
- **What must eventually happen**: promises such as "a job is handed out
  again after its lease" or "a refused client is let through later". The
  model proves what never happens, not what eventually does, so these are
  recorded as promises the tests check and the proof does not cover.
- **Metric**: the user defines it; never assume it. An objective (`latency` or
  `throughput`), a percentile, and a numeric target.
- **Load and workload**: the request rate the metric must hold under, and the
  share of requests in each case that costs differently (first request against
  retry, hit against miss). A second load with its own target, such as a
  batch beside the daily traffic, is a named table under `[scenarios]`.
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
- **Stack**: the language, and the stores if it uses any.
- **What can be measured**: where the stores to measure against are and how to
  reach them, and which operations the user expects to dominate or to
  contend. Settle this now so that pricing does not
  have to come back with questions.

Write the numbers to `plan/suite/requirements.toml` in the example's format,
and everything else to `plan/contract.md`: each operation with its inputs and
every answer it can give, what is accepted for every input and what an input
outside that gets, the invariants, the faults in and out of scope, the
promises about what eventually happens, and each decision the user made with
the question that led to it. Read both and `plan/machines.toml` back to the
user for agreement. Later phases and both agents work from these files, so a
point that is not in them was not agreed.

The contract is never silent about an input. For each one, state what is
accepted, from what you were told (64 symbols means 0 to 63) and otherwise
from what its representation can hold, and say which it was. A user who was
never asked will still see "any quantity up to four billion is accepted" in
the read-back and say that it is wrong; they cannot correct a line that is
not there.

If the user cannot be asked, do not fill the gaps silently: write each open
point in `plan/contract.md` as an assumption with the answer you chose and
what would change if it were wrong.

## 2. Formalize

Create a Lean project in `plan/model/` with its own copy of the core, so that
the plan keeps the core it was proven against when the plugin updates:

```sh
PLANNER planner.rank copy plan/model
```

```toml
[[require]]
name = "planner"
path = "core"
```

Model the system as the example does: a state, one atomic operation per
handler step, an interleaving scheduler, the invariants as a decidable `Safe`,
and as candidates the obvious design and each design that genuinely differs
from it, each a `Planner.Model`. What every design is judged by is one
`Planner.Spec`: the invariant, given as `invariant% Safe`, the faults, and
when a request has completed. A design cannot have an invariant of its own.

The model declares its own **units**: the operations its designs perform that
take time worth counting. Nothing in the core names a technology, so choose
units for this system, reading [units.md](units.md) for how to choose them and
for worked examples. Each handler step performs one unit, and each case of the
workload is the path of units a request takes.

Name the executable `model`. Like the example's `Main.lean`, it reads one
line of JSON: with no argument the requirements, printing the core's
`Spec.report`; with `predict` also the prices and the target machine's
facts, printing the proven designs ranked for the user's metric. Its `main`
is wrapped in `audited%`.

A model assumes nothing about the machine or the data. Whatever a design
depends on, such as the number of cores or of hot keys, it reads with `need`
from the machine's facts or the requirements, as the second model in
[example.md](example.md) does. `need` rounds nothing: a value that is
negative or not whole after its factor is an error, so choose a factor that
keeps the value whole, such as nanoseconds for seconds. What a
design chooses for itself, such as a pool's size, stays in the model, written
in terms of those facts. If a fact it needs was never asked for, ask the user
and add it to `plan/machines.toml`; do not guess it.

**Faults, time and background work are actions.** The scheduler interleaves
handler steps; add to it everything else that can happen between two steps:

- every fault the user said must be survived, as an action in the spec's
  `faults` under the name the requirements give it: a crash loses whatever
  lives only in the process, an emptied store loses what it held, a lost
  answer leaves the work done and enables the client's retry. A fault acts on everything the medium holds, not only on
  what the design last put there: where a design reuses space, a slot or a
  name, what was there before is still there after the fault, and the state
  must carry it;
- every piece of background work, such as a flusher or a refresher, as steps
  of its own that interleave with requests;
- the passing of a time bound, as an action that may fire whenever the
  design does not prevent it. A lease "expires" as an action; a design is
  safe only if it is safe whenever that action fires. Where a design is safe
  only if something happens in time (a refresher runs at least every half
  second), that is a timing assumption: state it in `plan/contract.md`, and
  the suite must test it.

The core proves safety only. For each promise about what eventually happens,
say in `plan/contract.md` that it is not proven and how the suite checks it.

What the core enforces:

- A design is proven only through `proof% h`, where `h` proves
  `spec.Safe (model d)`; the build fails if `h` rests on `sorry` or an axiom
  beyond Lean's own three.
- `audited%` fails the build if any declaration of the model is `unsafe`,
  has its compiled code replaced (`implemented_by`, `extern`), or rests on
  `sorry` or another axiom. So the model cannot use `unsafe` code at all.
- The core searches each design breadth first, trying its `moves` and every
  fault in each state, within a budget it fixes. The verdict is the first
  that applies: refuted, with a shortest counterexample; vacuous, if no
  explored state is `done`, so nothing ever completes; proven; unsettled.
  Every verdict but refuted carries the states explored and whether the space
  closed; proven also the theorem's name and statement. Only proven designs
  are ranked; an unsettled one is unfinished.
- The report fails naming each agreed fault missing from the spec's
  `faults`, and each fault that changes no explored state of any design.

What it cannot enforce is that `Safe` says what the contract's invariants
say, or that a fault's action does what its name says. That is why the report
shows both, and why the user checks them below.

Never weaken an invariant to get a proof through; report the design as
unsettled. Model each design with what sets it apart: if two designs differ
in nothing the model can see, it is missing the state where they differ,
which is where the new one can fail. Where one design's path is contained in
another's, prove it with `Path.time_le_of_sublist`: that ranking holds on any
hardware.

Run the report with the requirements:

```sh
PLANNER planner.rank report plan/model plan/suite/requirements.toml > plan/designs.json
```

Then go through `plan/designs.json` with the user. Show each invariant in
plain words next to its Lean definition from the report's `invariant`, and
each fault next to the action the report gives it, and get the user's
agreement that the Lean says the same thing as the words. That agreement is
what "proven" rests on: a theorem proves the Lean, not the contract. Then
tell each refuted design as the story of its counterexample, and for each
proven one name the theorem and its statement from the report, and how many
states the search explored besides.

## 3. Price and rank

**Choose the rules.** `${CLAUDE_PLUGIN_ROOT}/lean/Planner/Metric.lean` holds the
rules that turn prices into predictions, each stating the assumption it rests
on. They are definitions, not theorems: nothing proves a figure they give,
which is an estimate as good as the assumptions and the prices. In
`predict`, use the ones whose assumptions fit this system and this metric,
and say in its doc comment why they apply:

| The metric is about | Rule |
|---|---|
| Mean latency | `Workload.mean` with mean prices |
| A latency percentile, the median included | `Workload.worst` with prices at that percentile: an estimate of the work itself, without waiting |
| Whether a rate can be sustained | `Resource.sustains` for every resource requests queue for |
| The highest sustainable rate | the smallest `Resource.capacity` |
| Latency at a given rate, when a resource runs hot | add `Resource.queued` for that resource |
| Work done once for everything waiting, such as one sync for many writes | `Batch.mean` or `Batch.worst` at the rate of the requests that share it |

A resource is anything with a fixed number of servers: a connection pool, the
cores, a lock on a hot row. Charge a resource with the time a unit keeps it
busy, which is not always the time the unit takes: see "Elapsed and busy" in
[units.md](units.md).

A limit that is not the metric, such as how long a restart or a migration
may take, is estimated the same way: the number of things to do, times the
unit's price, over however many do it at once. If the system has behaviour none of the rules
covers, tell the user what the prediction leaves out rather than stretching a
rule to fit.

A percentile figure is an estimate, not a bound, at every percentile. It
leaves out waiting, contention between requests and stalls of the machine.
Call it an estimate when you report it, show the target beside it, and let
the user judge the margin: how much room is enough is theirs to decide for
this system. `predict` never decides on it whether a design meets the target.
`Resource.sustains` may decide whether a rate is kept up with, since every
arrival pattern needs a resource to have time to spare, but only under its
own assumption, and it says nothing of how long requests wait.
The build phase measures it; `docs/benchmark/` records how far earlier
estimates were from their measurements.

`Prices.ofJson` fails on any unit of the model's `Units` the probe did not
price, so every unit needs a recipe.

**Price the units.** Write `plan/units.toml` with one recipe per unit, adapted
from [units.md](units.md). Prices hold only for the machine they are measured
on, so run the probe on the target if the user said that is possible, naming
the machine, and otherwise here:

```sh
PLANNER planner.probe --machine local plan/units.toml > plan/prices/local.json
```

A recipe reaches the stores through whatever environment variables it names;
set them for the probe and record their names, not their values, in
`plan/contract.md`. The probe runs each recipe three times and prices the
median. Point out any unit whose `spread` is above 1.5 and steal above a few
percent: both mean the machine was not quiet, and a ranking that depends on
such a unit is not settled. Measure again rather than rank on it.

**If measuring suggests a design, go back.** Prices often show something no
one modelled: a unit that costs several times what was expected, or a
cheaper way to do the same work. A design that comes out of that is a new
design. Return to phase 2 with it: model what sets it apart, prove or refute
it, add it to `plan/designs.json`, tell the user its story, and only then
price and rank it with the others. Nothing is ranked that was not modelled.

**Rank for the target.** Name the machine to predict for and the prices to use:

```sh
PLANNER planner.rank rank --machine production plan/model plan/suite/requirements.toml plan/machines.toml plan/prices/local.json
```

Report and rank refuse to run if `plan/model/core` no longer matches the
plugin's core.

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
it `plan/contract.md`, the requirements, and
`plan/units.toml` with its recipes, whose tools for starting and loading
this kind of system it may reuse. It must not be given, and must not write,
any backend code.

The plugin gives a suite only what names no technology: its requirements,
and the built snapshot. How to start the system, load it, kill it
and look at what it stored is the suite's own, written for this plan.

Review the suite yourself before the user sees it, against
`plan/contract.md`: every assertion must follow from an invariant the model
proves, an answer the contract defines, or a promise listed there as tested.
A suite that asserts more than was agreed fails a correct backend, and the
builder cannot see why.

Then write in `plan/contract.md`, for every agreed fault, which of two things
holds: the suite produces it, or it cannot be produced here and only the
proof covers it. A fault such as power loss usually cannot be produced by a
suite written before the code. For those, list the refuted designs the
suite would nevertheless pass, and say plainly that nothing but the builder
following the contract ties the code to the proof. The user must hear this
before sealing, not after.

Review the suite and that list with the user and seal the suite together
with the model and what was agreed:

```sh
PLANNER planner.runner seal plan/suite plan/model plan/contract.md plan/machines.toml plan/units.toml
```

Give the seal to the user. It is a checksum: it does not stop anyone changing
these files, it makes a change visible, because the runner refuses a suite
that no longer matches it and every result carries it. From here on nothing
that was sealed changes without the user.

## 5. Build

Spawn the `planner:builder` agent with the winning design, `plan/contract.md`,
the contract in `plan/suite/suite.toml`, the seal, and this command. The
suite reaches stores and scratch space through the environment variables
`plan/contract.md` names; set them, and keep its temporary directory
(`TMPDIR`) on the storage the prices were measured on:

```sh
PLANNER planner.runner run SEAL backend plan/suite plan/model plan/contract.md plan/machines.toml plan/units.toml
```

A test that was skipped or expected to fail counts as failed, and a suite
that could not run, or ran past the `timeout` in its `suite.toml`, reports
why in `error`.

If a stress test fails for a reason the builder cannot find in the backend,
run the command yourself with `--show-hidden` after `run`, which shows what
the builder is not shown, and read the failure: the suite or its environment
may be wrong. A wrong suite is not
repaired by resubmitting. Tell the user, correct it with them, and seal it
again.

When the builder reports success, run that command yourself. Check that the
seal in the result is the one the user holds, then report to the user: every
test's verdict, the measured metric beside the prediction for the machine it
ran on and the target, and that machine's fingerprint. A measurement on
another machine than the deployment target is a rehearsal, not a result; say
which it was.

Be plain about the limit of local mode: the builder shares this machine, so the
seal makes tampering evident rather than impossible.
