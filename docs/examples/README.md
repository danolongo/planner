# Examples and findings

Three backends were planned, built and measured while developing the skill,
and one experiment re-ran all three on simulated smaller machines. Their code
has been removed from the repository; these pages are the record. The code is
in the history under `examples/`, `lean/OrderService.lean` and
`docs/second-machine/`.

| Page | What it covers |
|---|---|
| [order-service.md](order-service.md) | Idempotent order creation; the hand-written reference |
| [inventory.md](inventory.md) | Stock reservation, a throughput metric; planned and built by agents |
| [catalog.md](catalog.md) | A read-heavy cached catalog with crashes; planned and built by agents |
| [second-machine.md](second-machine.md) | All three, priced and measured on 4, 2 and 1 cores |

The order service's plan is also kept, file by file, as the skill's worked
example in [skills/plan-backend/example.md](../../skills/plan-backend/example.md).

## How the examples were made

- The order service was written by hand alongside the plugin.
- Inventory and catalog were made by fresh agents, each given only the
  skill's and agents' instruction files and a written brief standing in for
  the user. A separate session running the skill could not be launched in
  the development environment, so **nobody was actually grilled**: the grill
  phase has never been exercised against a person.
- Every backend ran on one 4-core virtual machine together with Postgres,
  Redis and the load generator.

## The three side by side

| | Order service | Inventory | Catalog |
|---|---|---|---|
| Invariant | one order per key | never oversell, never lose a deduction | never stuck serving an old price |
| Designs modelled | 4 | 5 | 4 |
| Refuted / proven | 2 / 2 | 3 / 2 | 2 / 2 |
| Shortest counterexample | 2 steps | 1 step | 5 steps, one a crash |
| Needed beyond the core | nothing | nothing | a crash action and a "nothing in flight" condition |
| Units declared | 6 | 7, split by outcome | 8, one per distinct command |
| Metric | p99 ≤ 20 ms at 500/s | ≥ 1,000/s sustained | p99 ≤ 5 ms at 2,000/s |
| Rules used | workload mean, slowest case | capacity of four resources | slowest case, queueing at two stores |
| Machine facts used | none | cores | none |
| Hardware-independent proof | plain path within cached path, first request | plain path within flagged path, stocked item | uncached paths within cached paths, miss and update |
| Winner | insert on a unique key | one conditional `UPDATE` | lease-protected cache, flushed on start |
| Did a cache win? | no | no | on the mean yes, on the p99 rule no |
| Backend, lines of Go | 62 | 141 | 190 |
| Submissions to pass the sealed suite | hand-written | 1 | 1 |
| Target met when measured | yes | yes | yes |

## Findings

### Proofs

- **Lean found the classic bug in every naive design**, each with a shortest
  schedule that reads as a story: the double insert, the lost update, the
  stale cache fill. The agents found theirs unprompted.
- **Proofs cover what stress tests only sometimes hit.** With the start-up
  flush removed, the catalog backend is a design Lean refutes; the stress
  suite passed it in three runs of five.
- **The core transferred.** Two models reused it unchanged. The third added
  crashes inside its own model.
- **Containment proofs give orderings that survive any hardware.** In 60
  rankings over three machines the order never changed, down to a margin of
  0.3%. Every one of those orders was a proven containment.
- **Lean corrected its authors**: a claimed bound of three operations per
  request was rejected because one design takes four.

### Predictions

How the predictions for the built design compared with measurement on the
4-core host, at each stage of the plugin:

| Backend | Figure | Three fixed units | Model-declared units and rules | Four-round experiment | Measured |
|---|---|---|---|---|---|
| Order service | mean, ms | 0.28 | 0.58 | 0.56 | 0.88–1.05 |
| Order service | p99, ms | 0.67 | 1.25 | 1.21 | 1.6–2.8 |
| Catalog | mean, ms | 0.05 | 0.30 | 0.31 | 0.40–0.43 |
| Catalog | p99, ms | 0.1 | 1.27 | 1.26 | 1.2–1.4 |
| Inventory | capacity per second | not comparable | 8,592 | 8,348 | about 7,500 |

- **Capacity predictions are good**: within 5–15% of the measured limit on
  4, 2 and 1 cores.
- **Latency predictions are low**: the mean by 1.4–2.3 times on every
  machine. Prices come from one idle client, and the latency models have no
  resource for requests waiting on cores.
- **The "p99 bound" is not a bound.** Measurement exceeded it on every
  machine, by up to 3 times on one core.
- **Letting each model declare its units fixed the largest error.** Request
  handling was unpriced under the three fixed units and is the largest
  single cost in two of the three backends.
- **The rule decides the winner as much as the prices do.** The catalog's
  cache wins on the mean and can never win on the slowest-case rule.

### Machines

- **Prices do not carry across machines in general.** They carried from 4
  cores to 2 (within 15%) and not to 1, where store round trips fell to
  between an eighth and a half.
- **A unit's price depends on where its client runs.** The likely reason for
  the one-core result is that a lone client on another core mostly measures
  the wake-up between cores. This was not verified.
- **Only one model used a machine fact.** The two latency models add up
  prices and cannot respond to the core count at all, while measured tails
  grew as cores were removed.
- **One measurement is not enough.** The same backend on the same machine
  gave a p99 between 2.0 and 6.4 ms from run to run, and the commit price
  varied by 40%.

### Stress testing

- **The suites catch real bugs**: 1,504 of 2,000 keys for the racy order
  service, 993 of 1,000 items for the lost-update inventory, and the naive
  cache-aside catalog.
- **Random crash timing is the weak point.** A bug that needs a crash inside
  a sub-millisecond window is caught by chance. The suite should be able to
  kill the backend at a named point between two store operations.
- **The seal works as designed**: a one-line change to a test made the
  runner refuse. In local mode it makes tampering evident, not impossible,
  and "do not read the stress tests" is an instruction to the builder, not a
  barrier.
- **Runs disturb each other.** A load test straight after a crash test, or
  after an overloaded run, measures the aftermath. A warm-up fixed the
  first; the runner still needs to let the stores settle and to start each
  run with an empty cache.
- **Above capacity a backend collapses** to a fraction of its limit under
  open-loop load; it does not level off.

### The skill and the agents

- **A fresh agent can write a new model from one worked example.** Both
  agent-written models built with no `sorry` on a core they had not seen
  before.
- **Both builders passed the sealed suite on the first submission**, building
  from the design's argument, without seeing the stress scenarios.
- **Details nobody agreed were invented**: table names, health paths, error
  codes, data sizes, the cache hit share. The grill has to settle them.
- **Paths baked into a sealed model break the seal elsewhere.** The skill
  tells the model to depend on the core by absolute path, and the seal then
  covers a machine-specific file.
- **The builder cannot see the target**, only the measurements.

## Open gaps

In the rules:

1. A percentile rule that respects workload shares and includes waiting.
2. The cores as a resource in latency models, with prices in CPU time and
   not the time a client waits.
3. Rules for batched resources such as grouped disk commits, and for load
   that falls unequally on hot keys.
4. An honest answer above capacity: "does not hold", not a rate.

In the skill:

5. Probe several times, rank on the median, show the spread, and call
   margins inside the noise a tie.
6. Price each unit with the client placement and concurrency the target
   will have.
7. Run the grill against a real user.
8. An example whose winner depends on the machine, such as a cache in front
   of a store on another host. None of the three can show an order changing.

In the stress side, deferred by decision:

9. ~~Fixtures and suites that name no technology.~~ Done after the
   storage-engine benchmark: the fixtures give a suite its requirements, the
   built snapshot, and nothing else. The oracle was removed later: it
   checked counts and replayed nothing.
10. Crashes injected at named points, a clean cache per run, and a settle
    time between runs.
11. Network faults, and a runner on a separate machine so that the seal is
    a barrier and not only evidence.

Elsewhere:

12. CPU and memory limits are detected only on the current control-group
    layout.
13. No example has been priced or measured on a genuinely different
    machine; the second machine was simulated by pinning cores.

## What a review changed afterwards

After the matching-engine benchmark a fresh agent reviewed the plugin as a
user who would have to rely on it. Its main finding was that the plugin's
claims were instructions, not checks. What changed:

- **Proven needs the proof.** A verdict of proven takes the safety theorem,
  and the build fails if the theorem rests on `sorry` or an extra axiom.
  Before, a design was proven because its name was in a list.
- **The core bounds the search**, not the modeller, and reports how many
  states it explored and whether the space closed.
- **A fourth verdict, vacuous**, for a design in which no request can
  complete.
- **Agreed faults are checked against the model** by name.
- **Pricing mistakes are errors:** a unit without a price, shares that add up
  to nothing, a resource at exactly full use.
- **The percentile estimate no longer decides** whether a target is met.
- **The Lean oracle is gone.** It checked counts and replayed no history.
  Nothing now ties the built code to the model but the suite and the builder
  following the contract; a history replayed against the model would, and
  is not built.
- **The seal is called a checksum**, and covers the contract, the machines
  and the recipes as well as the suite and the model with its copy of the
  core.
- **The runner fails a skipped test**, reports a suite that could not run,
  and can show the orchestrator a hidden failure.
- **Prices are called absolute** only when the machine's recorded facts
  match, not its label.
- **The worked example's model is built in a test**, and now has an action
  for every agreed fault and all three invariants in what it proves.
- **The skill says when not to use it**, checks for its tools before the
  grill, and writes nothing into the plugin's own directory.

A second review of the result got past two of those checks and found more.
What changed again:

- **A verdict can be audited.** The report prints the invariant as Lean has
  it, each fault beside its action, and for a proven design the theorem's
  name and statement and how many states were also searched. The skill shows
  the user each invariant in plain words beside its Lean and asks whether
  they say the same thing. Proving the wrong property cannot be prevented,
  only made visible, and that agreement is what "proven" rests on.
- **All designs share one invariant** by construction.
- **A forged proof fails the build.** The model's `main` is wrapped in a check
  that rejects unsafe code, replaced implementations, `sorry` and extra
  axioms anywhere in the model.
- **A fault must act:** one that changes no explored state of any design is
  an error.
- **The plan's copy of the core is compared with the plugin's** before every
  report and ranking.
- **Requirements reject unknown keys** and must state their faults.
- **Numbers are not rounded silently** on their way into a model.
- **The runner has a timeout**, and kills what the suite started.
- **A target described by hand can match its prices**, on the facts it states.
- **The metric rules are called what they are:** definitions with stated
  assumptions, whose figures are estimates.
- **The worked example's suite** now produces every agreed fault, tests the
  refusals, and observes only what its contract names.

Still open after both reviews: a model's `main` is not forced to use the
check or the core's report; the suite's hidden files and the seal rest on
the builder doing as it is told. This version has since been run end to end
once, on the matching engine:
[matching-engine-rerun.md](../benchmark/matching-engine-rerun.md).

Not changed: the length of the grill, which has still not been run with a
person, and the pages above, which describe the plugin as it was when each
example was built.
