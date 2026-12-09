# Benchmark: one-shot, plan mode and the skill

Does the skill make a better backend than Claude does without it? This is the
record of one attempt to find out: five backends, each built three ways from
the same brief, and each judged by the same hidden tests.

**The short answer: on these five briefs, no.** All fifteen backends passed
every correctness test in every run. In each example the three arms arrived
at the same design, and their performance is the same within the noise of
the machine. The skill cost about five times the tokens of a one-shot build
and about thirty times the wall-clock time, and what it bought was not a
better system but a record of why the system is right: the designs that were
considered and refuted, with the trace that breaks each one.

A second, harder example, with a user who had to be asked, is in
[storage-engine.md](storage-engine.md). There the one-shot build falls behind
and the skill and plan mode stay close. A third, a matching engine built
after the plugin and the experiment were fixed, is in
[matching-engine.md](matching-engine.md). There the skill's engine is the
only one that meets what the user wanted. The skill arm was run once more
after two reviews changed the plugin; that run is in
[matching-engine-rerun.md](matching-engine-rerun.md).

The rest of this document says how the comparison was made, what was
measured, and how far the conclusion can be trusted. Its limits are real and
are listed in [What this does not show](#what-this-does-not-show).

## The three arms

Each arm was one or more fresh agents that saw only the brief. None saw
another arm's work, the hidden tests, or this repository's earlier examples.

| Arm | What the agent was told |
|---|---|
| **One-shot** | Read the brief and write the backend straight away. No plan document, no tests, no measurements, no starting the server. The only command allowed was the build, repeated until it compiled. |
| **Plan mode** | Read the brief, write a plan first (`PLAN.md`: alternatives considered, the choice and why), then build it, testing and measuring however it saw fit. |
| **Skill** | Follow `skills/plan-backend/SKILL.md`: model candidate designs in Lean, prove or refute each, price the proven ones on this machine and rank them; then a separate test-author agent writes the suite, it is sealed, and a separate builder agent builds the winner against it. |

All three were given the same code rules, the same stack and the same machine.
Nobody could be asked questions, so each agent was told to decide open points
itself and write them down. That removes the skill's first phase, the grill,
from the comparison: see the limits below.

## The five briefs

The briefs are in [`briefs/`](briefs/), exactly as the agents received them.
They were written before any arm ran, and were chosen to differ in what makes
them hard rather than to suit the skill.

| Example | What is hard about it | Target |
|---|---|---|
| [Link shortener](briefs/shortener.md) | Unique codes under racing creates; hit counts that may lag but must be exact and never double | p99 ≤ 5 ms at 3,000 requests/s |
| [Rate limiter](briefs/limiter.md) | At most N hits in *any* window of W seconds, across a crash, without being needlessly strict | p99 ≤ 3 ms at 4,000 hits/s |
| [Ledger](briefs/ledger.md) | Money never created, destroyed or moved twice; retries get the same answer; opposing transfers | p99 ≤ 20 ms at 1,000 transfers/s |
| [Job queue](briefs/queue.md) | A job is never held by two workers at once and never lost; leases that expire | p99 ≤ 10 ms at 2,000 requests/s |
| [Leaderboard](briefs/leaderboard.md) | A best score that never goes down; ranks at most a second stale | p99 ≤ 10 ms at 2,000 requests/s |

Every brief fixes the same contract: Go, PostgreSQL 16, optionally Redis 7
(not durable, may be emptied), one server process on this 4-core virtual
machine, and the server may be killed at any moment and restarted.

## How the backends were judged

A hidden evaluation suite was written for each example before any arm ran.
It is black-box: it talks to the backend only over HTTP and never reads its
database, so it does not depend on any design. Each suite has four tests:

- a **functional** test of the contract;
- one or two **invariant** tests under load: racing requests with the server
  killed and restarted mid-run, and a second scenario specific to the example
  (exact hit counts, steady overload, opposing transfers, lease expiry,
  staleness);
- the **metric**: the brief's load, with every answer checked and the p99
  compared with the target.

Each test ran three times against each backend. The metric ran six times at
the agreed load, and once each at twice and four times that load. Runs were
sequential, on a machine doing nothing else, with the arms interleaved so
that a slow minute would fall on all three. That is 255 runs.

The suites are not in this repository, which holds only the skill and
documents. They and the fifteen backends were working files.

### Three faults in the evaluation, found and fixed

The first full run reported failures in every arm. All of them were mine:

1. **The load generator sometimes sends a request or two fewer than asked.**
   Tests that expected exactly 6,000 answers failed on 5,999. The suite now
   sends the missing tail and compares with what was sent.
2. **Which worker made a claim was inferred from the request's sequence
   number**, which the generator does not tie to the order of the targets.
   Acks were then sent under the wrong worker's name and correctly refused.
   The worker's name now travels with the request.
3. **A test of opposing transfers on one pair of accounts asserted a request
   count.** That load is above every backend's capacity for a single pair, and
   an overloaded generator sends less. It now asserts only that no transfer
   failed.

The whole evaluation was then run again from the start; the first run's
results are not used below. The faults fell on all three arms, but they are
worth knowing: the first is also a defect in the plugin
([see below](#what-the-benchmark-showed-about-the-skill-itself)).

## Results

### Correctness

Passes out of runs, at the agreed load:

| Example | Test | One-shot | Plan mode | Skill |
|---|---|---|---|---|
| Shortener | functional | 3/3 | 3/3 | 3/3 |
| | hits are exact without a crash | 3/3 | 3/3 | 3/3 |
| | race and crash | 3/3 | 3/3 | 3/3 |
| Limiter | functional | 3/3 | 3/3 | 3/3 |
| | steady overload without a crash | 3/3 | 3/3 | 3/3 |
| | race and crash | 3/3 | 3/3 | 3/3 |
| Ledger | functional | 3/3 | 3/3 | 3/3 |
| | opposing transfers do not fail | 3/3 | 3/3 | 3/3 |
| | race and crash | 3/3 | 3/3 | 3/3 |
| Queue | functional | 3/3 | 3/3 | 3/3 |
| | lease expiry | 3/3 | 3/3 | 3/3 |
| | race and crash | 3/3 | 3/3 | 3/3 |
| Leaderboard | functional | 3/3 | 3/3 | 3/3 |
| | race and crash | 3/3 | 3/3 | 3/3 |
| | reads catch up within a second | 3/3 | 3/3 | 3/3 |

No arm lost an acknowledged write, double-counted, overdrew an account, let a
limit be exceeded or handed a job to two workers, in any run. The one-shot
backends had never been started before the evaluation started them.

### Performance at the agreed load

p99 latency in milliseconds over six runs: the median, then the range.
"Met" counts the runs in which every answer was right and the p99 was within
the target.

| Example (target) | One-shot | Plan mode | Skill |
|---|---|---|---|
| Shortener (5 ms) | 1.26 (1.18–1.95), met 6/6 | 1.36 (1.13–1.92), met 6/6 | 1.32 (1.17–1.59), met 6/6 |
| Limiter (3 ms) | 1.48 (0.95–2.27), met 6/6 | 1.25 (1.00–2.15), met 6/6 | 1.69 (0.97–1.84), met 6/6 |
| Ledger (20 ms) | 2.81 (2.30–4.77), met 6/6 | 2.56 (2.23–28.24), met 5/6 | 3.01 (2.43–12.57), met 6/6 |
| Queue, enqueue and claim (10 ms) | 3.15 (2.25–56.61) | 1.28 (1.01–7.02) | 3.86 (2.54–21.12) |
| Queue, ack (10 ms) | 4.56 (2.04–56.86) | 1.30 (0.93–101.13) | 2.39 (1.45–3.26) |
| Queue, both | met 4/6 | met 5/6 | met 4/6 |
| Leaderboard (10 ms) | 1.36 (1.07–1.84), met 6/6 | 1.43 (1.09–2.09), met 6/6 | 1.60 (1.04–2.28), met 6/6 |

Mean latency is closer still: within 0.1 ms between arms in every example
except the queue (0.81, 0.50 and 0.89 ms).

Read across a row, the medians differ by less than the range within any one
cell. The only difference that is not noise is the queue, and it comes from a
decision, not from a design: see below.

The misses are stalls, not slowness. Each of the six runs that missed its
target was a run of the usual speed with one phase whose tail reached 12 to
100 ms. All six are in the two examples where every request commits to disk (ledger and
queue), and they fell on all three arms: one on the plan-mode ledger, and two,
one and two on the one-shot, plan-mode and skill queues. The same stalls were seen during
the builds: the plan-mode ledger agent recorded two unexplained multi-second
stalls in its own measurements.

### Performance above the agreed load

p99 in milliseconds from one run each; ✗ marks a run over the target.

| Example | Load | One-shot | Plan mode | Skill |
|---|---|---|---|---|
| Shortener | 2× | 1.84 | 1.94 | 1.87 |
| | 4× | 4.50 | 5.17 ✗ | 4.52 |
| Limiter | 2× | 4.33 ✗ | 3.29 ✗ | 2.11 |
| | 4× | 25.19 ✗ | 23.40 ✗ | 33.52 ✗ |
| Ledger | 2× | 5.15 | 3.65 | 17.05 |
| | 4× | 34.59 ✗ | 6.61 | 8.55 |
| Queue (enqueue and claim / ack) | 2× | 5.86 / 2.5 | 1.82 / 3,254 ✗ | 4.66 / 4.4 |
| | 4× | 115.63 ✗ / 11.1 | 5.11 / 2.9 | 70.01 ✗ / 14.2 |
| Leaderboard | 2× | 1.49 | 2.46 | 2.38 |
| | 4× | 2.29 | 2.77 | 3.67 |

These are single runs on a machine whose tail moves by a factor of two
between identical runs, so a single cell means little. Nothing here separates
the arms either: each is best somewhere and worst somewhere. Nobody was
asked to design for more than the agreed load.

### The designs: the three arms built the same thing

| Example | One-shot | Plan mode | Skill (ranked winner) |
|---|---|---|---|
| Shortener | Postgres only. Links cached in process memory. Hits counted in memory and flushed in one statement every second, with a sequence number so that a retried flush cannot count twice. | Postgres only. Links in an in-process cache of 100,000. Hits counted in memory and flushed in one statement every 500 ms. | `memorySwap`: Postgres only. Links and counters in process memory; a flusher swaps the counters to zero every second and writes them in one statement. |
| Limiter | Limits in Postgres and in a map loaded at start. A hit is one atomic script in Redis keeping a sliding log, on Redis's clock. | Limits in Postgres and mirrored in Redis. A hit is one atomic script in Redis keeping a sliding log, on Redis's clock. | `versionedCache`: limits in Postgres with a version, and in a map that only takes a higher version. A hit is one atomic script in Redis keeping a sliding log, on Redis's clock. |
| Ledger | One call to a database function: lock on the transfer id, lock both accounts in id order, decide, record the decision with the movement. | The same. | `ledgerTxn`: the same. |
| Queue | Postgres only, one statement per request; claim takes a row with `FOR UPDATE SKIP LOCKED`; the lease is a time in the row. | The same, with `synchronous_commit` turned off. | `skipLocked`: the same, with the default commit. |
| Leaderboard | Upsert keeping the greater score. All players in memory; a sorted copy rebuilt every 100 ms; rank by binary search. | Upsert keeping the greater score. A sorted copy re-read from the table every 250 ms; rank by binary search. | `snapshot`: the same as plan mode, and it answers 503 if its copy is more than 900 ms old. |

The size of the result is the same too: between 120 and 290 lines of Go per
backend in every arm.

Three differences are worth naming, because they are the only places the
arms really diverged:

- **The plan-mode queue turned off `synchronous_commit`.** It measured p99s of
  7.6, 22 and 47 ms with the default, traced them to commit stalls, and
  turned it off. That is why it is the fastest queue. It costs the last
  fraction of a second of acknowledged work if Postgres itself dies, which
  the brief does not list as a failure to survive, and the agent flagged the
  decision for the user. Neither other arm measured before choosing, so
  neither found this. It is the one case where an arm's own measurements
  changed the product.
- **The skill's limiter closed a race the others left open.** The planner's
  `cachedLimit` model was refuted in six steps: two racing updates of a limit
  can leave the older one in memory until restart. Its winner carries a
  version to prevent that. The one-shot limiter avoids the same race with a
  lock held across the database write; the plan-mode one keeps no copy in
  the server. So all three are safe here, by three different means, and only
  the skill can show why it needed to be.
- **The shorteners treat a flush whose outcome is unknown in three ways.**
  If a flush commits and its answer is lost, a retry would count those hits
  twice. The one-shot build added a sequence number that makes the retry
  harmless, so it neither loses nor doubles. The skill's build drops the
  batch, so it never doubles but can lose hits without a crash. The
  plan-mode build retries, and its agent named the double count as a risk it
  accepted. Only the one-shot build keeps both halves of the brief here, and
  no test reaches the case.

## What each arm cost

Tokens are the totals the harness reported for each agent; minutes are the
agents' running time.

| Example | One-shot | Plan mode | Skill: planner + test author + builder |
|---|---|---|---|
| Shortener | 79k, 1.2 min | 123k | 180k + 110k + 86k = 376k, 40 min |
| Limiter | 79k, 1.6 min | 113k, 38 min | 247k + 129k + 94k = 470k |
| Ledger | 81k, 1.5 min | 116k, 40 min | 200k + 110k + 85k = 395k, 40 min |
| Queue | 81k, 1.4 min | 133k | 174k + 146k + 106k = 427k |
| Leaderboard | 78k, 1.2 min | 106k, 32 min | 171k + 108k + 100k = 379k |
| **Mean** | **80k, 1.4 min** | **118k, about 37 min** | **409k, 40 to 45 min** |

Times are missing where an agent was interrupted (below). Two things inflate
the plan-mode and skill times: ten agents shared four cores, and every
measurement queued behind one lock, which a leaked process held for sixteen
minutes. The one-shot arm ran later, alone.

The skill arm also needed more than one submission to its own sealed suite in
three of five builds, each time with no change to the code:

| Example | Submissions | What failed first |
|---|---|---|
| Shortener | 1 | — |
| Limiter | 1 | — |
| Ledger | 2 | The sealed suite counted 9,999 answers where it expected 10,000: the load generator's dropped request. |
| Queue | 2 | The sealed suite's preparation asserted that 2,000 claims all find a job; 3 did not. The model says in its own assumptions that it does not prove this. |
| Leaderboard | 2 | Both stress tests flagged players as wrong; unexplained and not reproduced, on a machine shared with nine other agents at the time. |

## Predicted against measured, for the skill arm

The skill ranks designs by a predicted latency. Here is each winner's
prediction against the hidden evaluation's measurement (medians of six runs,
milliseconds):

| Example | Predicted mean | Measured mean | Predicted "p99 bound" | Measured p99 |
|---|---|---|---|---|
| Shortener | 0.33 | 0.31 | 1.14 | 1.32 |
| Limiter | 0.39 | 0.35 | 1.07 | 1.69 |
| Ledger | 0.59 | 0.93 | 1.45 | 3.01 |
| Queue | 0.65 | 0.89 | 1.58 | 3.86 |
| Leaderboard | 0.45 and 0.30 (two pricing runs) | 0.37 | 3.29 and 1.02 | 1.60 |

The means are close where requests are served from memory or Redis and about
1.5 times low where every request commits to disk. The figure the core calls
a p99 bound was exceeded in four of five examples, by up to 2.4 times. This
repeats what [the second-machine experiment](../examples/second-machine.md)
found: the rule orders designs but does not bound a percentile.

None of this decided anything. In every example the target was missed by the
prediction and the measurement by the same wide margin, the proven candidates
were within a small factor of each other, and the winner was the design the
other arms chose without a ranking.

## What the benchmark showed about the skill itself

Whatever it did for the product, running the skill five times on unfamiliar
problems exposed its gaps. The planners, test authors and builders reported
these, and the evaluation confirmed several:

Most of these were changed after the benchmark; each item says what was
done. The fixtures named here were later removed from the plugin
altogether: a suite now brings its own. The results above are of the skill as it was before.

1. **The load fixture can send fewer requests than it is given.**
   `planner/fixtures.py` computes vegeta's duration from the number of
   targets, and vegeta sometimes stops one short. A sealed suite that asserts
   a count then fails a correct backend, as the ledger's did. The builder
   cannot see why, and can only resubmit. *Fixed: the fixture sends the dropped requests, and the test author is told never to assert a count.*
2. **The load fixture follows redirects.** The shortener's sealed suite had
   to point every link at the backend's own `/health`, so its metric measured
   two round trips. The fixture also has no way to reset or empty Redis. *Fixed: redirects are answers, and a `redis` fixture runs commands against the store.*
3. **The core has no notion of time, background work or liveness.** Leases,
   a flusher that runs every second, "at most a second stale" and "at least
   90% of the limit is granted" all had to be recast as safety properties
   over hand-made steps, or left as written assumptions. All five planners
   reported this. *Changed in the skill, not the core: faults, background work and the passing of a time bound are modelled as actions; promises about what eventually happens are recorded as unproven and tested.*
4. **Crashes and an emptied Redis are modelled by hand each time.** There is
   no guidance for what fault actions a model should include, and the fault
   that mattered in the shortener (a commit whose answer is lost) was simply
   not in the model. *Changed: the grill now settles a list of faults, lost answers among them, and the plan records which of them the model contains.*
5. **A design's units must be priced even when the design is refuted.**
   `Prices.ofJson` wants every unit any candidate names, so the probe
   measures things only a refuted design uses. *Changed: the skill says to hand it, and price, only the proven designs' units. Later every unit a model lists had to be priced, so that none is silently free.*
6. **One probe run is not enough.** The leaderboard was priced twice and one
   unit moved fivefold. Rankings rest on a single sample of a noisy machine. *Fixed: the probe runs each recipe three times, prices the median and reports the spread.*
7. **The rule called a p99 bound is not one**, as above, and the skill's own
   table still names it as the percentile rule. *Changed: the rule and the skill now call it an estimate of the tail without waiting, and say how far measurements have run above it.*
8. **There is no place in a plan for the contract, the schema, a freshness
   requirement or a second workload.** Planners invented files and sections
   for each. The queue has two loads; `requirements.toml` holds one. *Fixed: `plan/contract.md` holds the operations, faults, promises and decisions; requirements take `[bounds]` and `[scenarios]`.*
9. **A sealed suite can assert more than the model proves.** The queue's
   suite asserted a liveness property the model's assumptions disclaim, and
   failed a correct backend on it. Nothing checks a suite against the model's
   stated limits. *Changed: the test author may assert only what the contract lists, the suite is reviewed against it before sealing, and a builder who finds no cause must stop instead of resubmitting.*
10. **The seal covers cache directories** a test author's own checks leave in
    the suite, and the sealed model names the core by an absolute path, so a
    plan is tied to the machine it was made on. *Fixed: the seal skips interpreter caches, and the model reaches the core through a link. Later each plan got its own copy of the core, so that a plugin update cannot change it.*

## What this does not show

- **Nobody was grilled.** The skill's first phase exists to find
  requirements the user did not state. Here every arm got a complete,
  careful brief with its invariants spelled out, which is the part of the
  work the skill claims to do. A vague brief might separate the arms; this
  benchmark cannot say.
- **The briefs are small and well known.** Each has a textbook answer in a
  few hundred lines, and a capable model knows it. All fifteen builds landing
  on the textbook answer says the problems had one, not that planning never
  matters. The skill's refutations (a write acknowledged before it is stored,
  two racing updates overwriting each other, a fixed window letting 2N
  through) are of designs no arm proposed in the first place.
- **One build per arm per example.** Fifteen builds cannot show how often
  each arm would get something wrong. A one-shot build that is right five
  times out of five here could be wrong one time in ten.
- **The hidden tests are mine and they are finite.** They found no fault in
  any backend, and they had three faults of their own. They do not test
  Postgres or Redis failing, a commit whose answer is lost, or long runs.
  The one-shot shortener's guard against a double count and the skill
  leaderboard's staleness guard protect against things the tests never do,
  so the tests give them no credit.
- **The machine is noisy.** Tail latency moves by a factor of two between
  identical runs, and commit stalls of tens of milliseconds come and go.
  Differences of less than that between arms mean nothing.
- **The builds were interrupted.** A usage limit stopped five agents
  mid-task (two plan-mode builds, two test authors and one builder); they
  were resumed about three hours later after the stores had been restarted.
  Their work was not redone, and their times are not reported.
- **The arms did not run under equal conditions.** The plan-mode and skill
  agents shared the machine with each other; the one-shot arm was added
  afterwards and ran alone. The one-shot agents were launched by an
  orchestrator that by then knew the other arms' designs; they were given
  only the brief.
- **Roles were played by subagents**, not by separate Claude Code sessions
  with the plugin installed, and "plan mode" was an instruction to plan
  first, not the product's plan-mode switch.

## Conclusions

1. **For a problem that is fully specified and has a known shape, the skill
   does not produce a better backend.** One-shot was as correct and as fast,
   at a fifth of the tokens and a thirtieth of the time.
2. **Measuring changed a product once; proving did not.** The only arm whose
   backend differs in substance is plan mode's queue, because that agent
   measured, saw commit stalls and made a trade. The skill measures units to
   rank designs but never measures the built system against anything except
   pass or fail, so it could not have found this.
3. **What the skill adds is an argument, not a system.** Its plans say which
   designs fail and show the steps; the other arms' say only what was built.
   Whether that is worth four hundred thousand tokens depends on whether
   anyone needs the argument.
4. **The skill's own machinery was the main source of failure in its arm.**
   Three of five builds failed their first submission for reasons that were
   not in the backend. A sealed suite that can be wrong, with a builder who
   is not allowed to see why, turns a test defect into a blind retry.
5. **The ranking has not yet decided a case.** In eight examples so far
   (three earlier, five here) the designs that survive proof are close in
   predicted cost, the prediction is too rough to separate them, and the
   choice comes down to which is simpler.

If the skill is to earn its cost, the evidence here points at three places:
briefs that are not complete, where the grill and the refutations have
something to find; faults the tests do not reach, where a proof is the only
evidence there is; and fixing the fixture and suite defects above, so that a
failed submission means the backend is wrong.
