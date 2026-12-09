# The matching engine again, after two reviews

The [matching-engine benchmark](matching-engine.md) was followed by two
adversarial reviews of the plugin and two rounds of changes, recorded in
[docs/examples](../examples/README.md#what-a-review-changed-afterwards).
Nothing had run the changed skill end to end. This page records one such
run: the skill arm only, on the same brief, the same hidden requirements and
the same hidden evaluation, with the earlier skill build measured again
beside it.

## Method

As before: the planner, test author and builder were Opus agents given only
the skill's and agents' files; the user was a Sonnet agent holding the
[hidden requirements](briefs/matching-engine-hidden.md); the session
relayed, and removed from each user answer anything that was not asked for.
In a review the user could correct a contradiction and not add an omission.
The plugin was at commit `4edf554`.

Differences from the first run, all forced:

- The skill now asks one question a turn, so the grill took ten question
  rounds where the first run took four.
- The planner cannot spawn agents here, so it wrote each brief and the
  session launched the agent with it, word for word.
- The planner's last step, running the sealed suite itself and reporting to
  the user, was not done. The builder's verbatim result stands in for it.

## What the user was asked this time

| Hidden requirement | First run | This run |
|---|---|---|
| Upper limits on quantity and price, symbols 0 to 63 | never asked; stripped twice | asked in the first question |
| Unknown op and wrong length are REJECTED | asked | asked |
| Restart within 3 s | asked | asked, as a promise about what eventually happens |
| 15 million requests a day | asked | asked |
| Execution order agrees with real time across connections | never stated | got in at the seal, see below |
| Killed while starting up | never stated | never stated; stripped twice |
| Directory under 4 GB | asked | not asked; stripped once |

The first question is the one added after the first run: "is there anything
well formed that should be refused, such as a maximum quantity or price?"
It got the limits that both asking arms missed before.

Removed by the filter: that a reused id is refused after a restart (it came
back when retries were asked about), a kill during start-up (twice), that a
request in flight is never half executed, a full disk and two engines as out
of scope, the resting orders and the day's size before they were asked, and
the 4 GB limit. Corrected by the session: the simulated user again read
"above 1,000,000" as "1,000,000 or above".

## Where the new checks showed

- **The invariant beside its Lean.** The planner showed the three clauses of
  `Safe` with what each means, and said which contract invariants the model
  leaves out. The simulated user answered that one history is not enough:
  the history must respect real time. That was an addition during a review,
  so the filter removed it.
- **The same requirement came back as a contradiction.** Reviewing the suite,
  the planner wrote into the contract "no execution order is promised
  between different connections". The user objected, which the filter
  allows, and the planner added the rule to the contract and a ninth test
  for it. The rule is not in the proof: the model has one queue, so it holds
  there by construction.
- **The verdicts.** Four designs, then a fifth: two refuted with shortest
  counterexamples, three proven by one named theorem, each also searched to
  100,000 states without closing. The planner reported no trouble with
  `proof%`, `audited%` or the shared invariant.
- **Pricing sent the plan back to the model again.** Replaying a day was
  priced at 642 ns a record, about 10 s against the 3 s limit. The planner
  returned to phase 2 with a new design, an outcome log: records hold what
  an execution did, so recovery fills the order table in one pass and builds
  the books once. The first run met the same limit with a log per symbol
  replayed in parallel.

## A mistake the process did not catch

The planner wrote the NEW request as 22 bytes, `length = 31`. The brief's
fields add up to 20, `length = 29`. The read-back carried the error, the
user agreed to it, and the planner's own no-op server and load generator
were padded to match. An engine built to that contract would have refused
every real order.

The test author noticed that the fields did not add up, followed the
contract as written, and reported it. The planner corrected the contract and
the suite and asked the user to confirm. Nothing in the plugin would have
caught it: the suite and the engine would have agreed with each other and
with the wrong contract.

## Results

Hidden evaluation as in the first run: engine on cores 0 and 1, generator on
2 and 3, 40,000 requests a second over 64 connections. The earlier build was
measured again in the same session, interleaved.

| | Earlier skill build | This run |
|---|---|---|
| Functional, pipelining, random against reference, concurrent, kill loop | pass | pass, 3 of 3 each |
| Rejections | **fail** (accepts symbol 64, quantity and price above the limits) | **pass**, 3 of 3 |
| Median, five runs | 58.2 to 61.9 µs | 57.2 to 59.9 µs |
| Median, 300 s | 58.4 µs | 60.0 µs |
| 90th percentile, five runs | 144 to 219 µs | 126 to 243 µs |
| Median at twice the load | 127 µs | 120 µs |
| Restart after a 15-million-request day | 0.82, 0.90 s | 2.54, 2.55 s |
| Directory after that day | 249 MB | 364 MB |
| Syncs per 300 orders | 0 | 0 |

The generator's floor is about 62 µs, so both medians are the floor.

Estimates against measurements, this run:

| | Estimate | Sealed suite | Hidden evaluation |
|---|---|---|---|
| Median | 37.2 µs | 28.6 µs | 57 to 60 µs |
| Restart after a full day | 2.06 s | 2.64 s | 2.54 s |

The sealed suite's day left about 597,000 orders resting where 200,000 was
agreed, which is most of the gap in its restart figure.

The engines differ in kind. The earlier one has a lock and a log per symbol
and replays them in parallel, in 294 lines. This one is a single thread that
reads every ready connection, executes, writes one batch and only then
answers, in 574 lines.

## Cost

| | First run | This run |
|---|---|---|
| Planner | 249k tokens | 317k |
| Test author | 197k, 15 min | 254k, 55 min |
| Builder | 114k, 8 min | 162k, 12 min |
| Total | 560k | 733k |
| Sealed tests | 6 | 9 |
| Submissions to pass | 1 | 1 |

## What the run showed about the changes

1. **The refusal question works.** The one requirement the first skill
   engine failed, it now meets, because the grill asked.
2. **Showing the invariant works, and costs one agreement.** It is what
   brought out the real-time rule, even though the filter then held it back.
3. **The enforced core did not get in the planner's way.** It modelled five
   designs and reported nothing about the checks themselves.
4. **The skill still does not check its own contract.** The request-size
   error passed the read-back and the user. A separate agent reading the
   contract cold found it.
5. **"Proven" covered less than the winner needed.** The winning design
   differs from a plain group commit only in how it recovers, and the model
   assumes recovery is exact. The theorem says nothing about the one new way
   this design can fail; the suite's marker orders test it.
6. **The restart limit decided the design, and the core cannot rank on
   it.** The ranking sorts on the metric, which would have named a design
   that takes 10 s to restart. The planner chose by hand.
7. **The result is no faster and restarts more slowly** than the first
   skill build, at a third more tokens. What it gained is correctness on
   input the first one accepted wrongly.

## What the agents reported did not fit

From the planner:

- The plugin ships the write-up of this very problem; the skill points at
  `docs/benchmark/` without saying when a record may be read. The planner
  did not read it.
- Faults are to be asked "one at a time", including ones that plainly do
  not apply.
- The metric has no place for a percentile that is reported and not judged.
- A workload case is one path; fills per trade is a distribution.
- No way to say "the system gets two of this machine's four cores" without
  either mis-stating the cores or losing `absolute`.
- One invariant over one transition system cannot carry the correctness of
  matching, which is a property of a function every design shares.
- Workload paths were written by hand beside the model; nothing ties them
  to its steps.
- A fault is one named action; "killed partway through a write" is a family
  and went in as a second fault the requirements do not list. The core
  accepts names the requirements lack.
- The probe's `spread` is computed on means while the median was ranked, so
  on a machine that stalls it always calls the round trip unsettled.
- A price depends on how well the recipe is written: 900 ns a record with
  the default hash, 650 ns with a better one.
- Handing work between threads was not priced, since the thread structure
  is the builder's.
- The probe has no hook for a machine's measurement lock.
- No route for a contract error found after agreement, and no rule for who
  may edit a suite in review.
- No step to run a suite against a known-correct system before sealing. The
  planner wrote a throwaway one to check its new test.
- The seal covers the recipes file and not the recipes' source.

From the test author: a no-op cannot fail a test at "the assertion meant to
catch it" where the no-op keeps that promise by construction; the restart is
timed in Python; the race test searches for a consistent history with a
budget, and would fail a correct engine if the budget ran out.

From the builder: the runner copies the whole build directory, `target/`
included.

## Limits

- One run. The first run and this one differ in model sessions, in the
  simulated user's wording and in the design chosen; no difference between
  them is a measurement of the changes alone.
- The builder opened the session's own run log in the benchmark directory,
  which names what the contract lacked. It reported that this did not affect
  the design, and the design is the one in its brief.
- The correction of the simulated user's misreading of the limits is the
  session's, as before.
- The skill's final check by the orchestrator was skipped.
- The code is not in the repository.
