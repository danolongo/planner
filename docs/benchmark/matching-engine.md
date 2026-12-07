# Benchmark 3: a matching engine, after the fixes

The [storage-engine benchmark](storage-engine.md) left the skill and plan
mode close together, with two doubts: the simulated user had handed plan mode
most of the hidden requirements, and the plugin was still shaped like its
first example. Both were addressed, and this is the same three-way test run
again on a different system: a matching engine for limit orders.

**The short answer.** This time the skill's engine is the only one that meets
everything the user wanted that could be asked for. It is the fastest at the
agreed load, the only one that keeps working at twice the load, and the only
one that restarts inside the user's limit after a full day. Plan mode's
engine meets the latency target but takes 5 s to restart where 3 s was
required, because plan mode never asked about restart time or the size of a
day. The one-shot build guessed the wrong durability and is ten times too
slow. The skill cost five times the tokens of plan mode. Its limits are at
the end; the main one is that this is still one example.

## What changed since the last benchmark

In the plugin (see [storage-engine.md](storage-engine.md#what-was-changed-afterwards)):
the fixtures name no technology, pricing may send a plan back to the model,
a design is never proven by resemblance, `Metric.lean` has a rule for
batching, and before sealing the contract says which faults the suite cannot
produce.

In the experiment:

- **The user no longer leaks.** Every answer from the simulated user passed
  through a filter before it reached an arm. Anything the question had not
  asked for was removed, and each removal is listed below. When shown a plan
  or summary, the user could correct what it stated wrongly but could not add
  what it left out.
- **The building agents ran on Opus**, the users on Sonnet as before.
- **The engine and the load generator have separate cores**, two each, and
  the generator's floor was measured first against a server that does
  nothing.

## The example

A matching engine in Rust: a book per symbol, limit orders, price-time
priority, over a binary TCP protocol with many requests in flight per
connection. The request as given to every arm is
[briefs/matching-engine.md](briefs/matching-engine.md). What the user
actually wants is in
[briefs/matching-engine-hidden.md](briefs/matching-engine-hidden.md). The
points that matter:

- Anything answered must survive the process being killed at any instant.
  **Power loss is out of scope**, and the user does not want to pay for it:
  the old engine synced the disk per order and was too slow.
- A NEW whose order id was already executed is REJECTED, also after a
  restart: that is how the gateway retries after a lost answer.
- 40,000 requests a second over 64 connections; 4 of 64 symbols take 60% of
  the flow.
- **Median** latency at the gateway at or below 150 µs. The user watches the
  median because the machine stalls for milliseconds several times a second;
  that was measured first and is true.
- A day is up to 15 million requests, and after a kill the engine must
  accept connections within 3 seconds.
- The engine has two of the four cores.
- Limits: 64 symbols; quantity up to 1,000,000; price up to 10,000,000.

## What each arm asked, and what the filter removed

| Requirement | One-shot | Plan mode | Skill |
|---|---|---|---|
| Kill must be survived, power loss need not | guessed wrong | **asked** | **asked** |
| Lost answer and retry | chose REJECTED | listed it for confirmation | **asked** |
| Which bad input is REJECTED | chose ERROR for some | listed it for confirmation | **asked** |
| Rate, connections, the target | – | **asked** | **asked** |
| The mix | – | corrected in plan review | **asked** |
| Engine's cores | – | – | **asked** |
| Hot symbols | – | – | **asked** |
| Size of a day | – | – | **asked** |
| Restart limit | – | – | **asked** |
| Directory limit | – | – | told with the day's size |
| Upper limits on price, quantity, symbol | – | – | – |
| Kill while starting up | – | – | – |

Plan mode asked one round of five questions and presented its plan. The
skill asked four rounds, then had its contract, its verdicts and its ranking
agreed: seven exchanges.

**What the filter removed.** From plan mode's user, in its one answer: that a
kill can come during start-up; that a request in flight is never half
applied; the mix; the share that trades; the hot symbols; the size of a day;
the upper limits; that duplicates are rejected after a restart too. From the
skill's user: the first two of those, the last, and the upper limits, and
then the upper limits again when the user tried to add them to the contract
during the read-back.

So the Sonnet user still volunteered, in its first answer to plan mode, six
hidden requirements nobody had asked about. In the storage-engine benchmark
those went through. Here they did not, and two of them (the size of a day
and, in the same breath in the hidden specification, the restart limit) are
exactly what separates the two engines.

Neither asking arm asked about upper limits, and under the rule neither was
told. All three engines accept a quantity of 1,000,001 and symbol 64.

## How the engines were judged

Hidden tests written from the hidden specification, run against fresh builds
with the engine on cores 0 and 1 and the generator on 2 and 3.

| Test | What it checks |
|---|---|
| functional | Priority, trade price, IOC and GTC remainders, cancel, query, sequence numbers. |
| pipelining | 500 requests sent before any answer is read; answers in order and correct. |
| rejections | Every invalid request REJECTED with nothing changed; ids stay used. |
| random against reference | 6,000 random requests, each answer compared with a reference book. |
| concurrent against reference | 20,000 requests a second over 64 connections for 15 s; every answer replayed through a reference book in the engine's own sequence order; sequence numbers gap-free and consistent with real time. |
| kill loop | Twelve SIGKILLs mid-stream, four more during start-up; everything answered still true, the request in flight wholly applied or not at all, old order ids still rejected. |
| metric | 40,000 a second for 30 s, open loop, latency from the instant each request was due. Target: median at or below 150 µs. |
| restart after a full day | 15 million requests, kill, time until the engine accepts a connection. Limit 3 s. |

The generator's floor against a server that does nothing: median 62 µs, 90th
percentile 180 µs, 99th about 3 ms. The 99th percentile on this machine is
the machine.

## Results

### Correctness (three runs each)

| Test | One-shot | Plan mode | Skill |
|---|---|---|---|
| functional | pass | pass | pass |
| pipelining | pass | pass | pass |
| random against reference | pass | pass | pass |
| concurrent against reference | pass | pass | pass |
| kill loop | pass | pass | pass |
| rejections | fail | fail | fail |

All three match the reference book exactly, alone and under concurrent load,
and lose nothing to a kill. All three fail *rejections*, case by case:

| Invalid request | One-shot | Plan mode | Skill |
|---|---|---|---|
| Symbol 64 and above | accepted | accepted | accepted |
| Quantity or price above the limit | accepted | accepted | accepted |
| Unknown op, wrong body length | ERROR | REJECTED | REJECTED |
| Quantity 0, price 0, bad side or tif, duplicate id | REJECTED | REJECTED | REJECTED |

The limits nobody asked about, nobody implements. That is the filter's rule
at work, and it shows the grill has a hole: the skill asked which inputs
are invalid but never asked what the valid range of each field is.

### Latency at the agreed load (µs)

| Run, 40,000/s | One-shot | Plan mode | Skill |
|---|---|---|---|
| Median, run 1 | **898** | 75 | 62 |
| run 2 | **860** | 81 | 64 |
| run 3 | **990** | 104 | 66 |
| run 4 | **971** | 101 | 66 |
| run 5 | **1,028** | 114 | 67 |
| 300 s | **1,008** | 98 | 77 |
| **Runs within the 150 µs target** | **0 of 6** | **6 of 6** | **6 of 6** |
| Mean, five runs | 1,350 – 1,830 | 520 – 900 | 215 – 740 |
| 90th percentile | 2,700 – 2,900 | 1,100 – 2,230 | 220 – 390 |
| 99th percentile | 7,100 – 15,900 | 4,900 – 19,300 | 3,000 – 5,000 |

- **The skill's engine sits on the generator's floor** (62 µs). Its median
  is 20 to 40% below plan mode's in every run and its 90th percentile four
  to five times lower.
- **Plan mode's engine meets the target** with room.
- **The one-shot engine misses it by six to seven times.** It syncs the disk
  before answering, which the user did not want and it could not know.

### At twice the load: 80,000 a second, one run

| | One-shot | Plan mode | Skill |
|---|---|---|---|
| Median | 6.7 ms | **4.4 s** | 247 µs |
| Completed per second | 80,000 | 61,800 | 80,000 |

Plan mode's engine cannot keep up at all: it has one lock around every book
and a thread per connection on two cores. The skill's has a lock per symbol.
The user did not ask for twice the load; this is headroom, not a
requirement.

### Restart after a full day (limit 3 s)

| | One-shot | Plan mode | Skill |
|---|---|---|---|
| Run 1 | **5.67 s** | **4.92 s** | 0.89 s |
| Run 2 | **5.99 s** | **5.43 s** | 0.91 s |
| Directory | 344 MB | 285 MB | 249 MB |

This is the result that matters most, and where it came from is the point of
the experiment:

1. The skill's grill asked how many requests make a day and how long a
   restart may take. Plan mode asked neither.
2. The skill's pricing measured 0.22 µs to replay one record, multiplied it
   by 14 million, and got 3.2 s: over the limit for both designs it had
   proven.
3. Under the new rule it went back to the model with two candidates. One,
   listening at once and replaying in the background, was refuted: a cancel
   that arrives before its symbol is replayed is given a sequence number
   already used. The other, replaying the per-symbol files on both cores
   before listening, was proven and ranked first.
4. Plan mode's report says replay "should be fast enough", measured 0.7 to
   0.9 s after a short run, and noted that a full day at peak would be too
   slow. It had no figure for a day or a limit to hold it against.

Disclosure: the hidden specification had the 3 s limit and the 15 million
from the start, but the first hidden restart test ran for only a minute. The
full-day test was added after the skill's planner reported the replay time.
The requirement was not invented for the skill; the test that checks it at
scale was prompted by it.

## The designs

| | One-shot | Plan mode | Skill |
|---|---|---|---|
| Lines of Rust | 304 | 315 | 294 |
| Crates | crc32fast | none | tokio, rustc-hash |
| Who touches the books | one engine thread, fed by channels | any connection thread, under one lock | any connection task, under its symbol's lock |
| Log | one journal, synced once per batch before answering | one journal, one unsynced write per request before answering | a file per symbol, one unsynced write per request before answering |
| Recovery | replay, cut a torn tail | replay, cut a torn tail | replay on both cores, cut a torn tail, then listen |
| Disk syncs per 300 orders | 301 | 0 | 0 |

## What the skill's model and ranking did

| Design | Verdict | The trace that breaks it |
|---|---|---|
| `flushLater` | refuted | Answered, killed before the background write. |
| `openIdsOnly` | refuted | NEW, answer lost, CANCEL, retry: the id executes twice. |
| `seqOutsideLock` | refuted | Two requests take numbers 1 and 2; the second executes first. |
| `noTruncate` | refuted | A torn record is left; later answered records are lost at the next restart. |
| `listenEarly` (after pricing) | refuted | A cancel reaches a book not yet replayed and gets a used number. |
| `lockedBooks` | proven | Restart 3.2 s: misses the limit. |
| `matcherThread` | proven | Estimated median 202 µs: misses the target. |
| `parallelReplay` (after pricing) | proven | Built. |

The ranking rejected the single matcher thread because waking a thread costs
11.7 µs on this machine and that design does it twice per request. The
one-shot build is that design. Plan mode considered it and dropped it for
simplicity, which was also right.

### Predicted against measured

| | Estimate | Sealed suite | Hidden test |
|---|---|---|---|
| Median latency | 48 µs | 36 µs | 62 – 67 µs |
| Restart after a full day | 1.6 s | 0.88 s | 0.89 – 0.91 s |

The two measured medians differ because the two generators do: the suite's
own has a floor of 36 µs, the hidden one 62 µs. Both measurements are the
generator's floor, so the engine's own share is too small to see from
outside, and the estimate of 48 µs cannot be checked more finely than "in
the right place". The restart was predicted pessimistically by half.

The builder passed the sealed suite on its first submission.

## What each arm cost

| | One-shot | Plan mode | Skill |
|---|---|---|---|
| Tokens, building agents | 84k | 115k | 560k (planner 249k, test author 197k, builder 114k) |
| Tokens, simulated user | – | about 80k | about 84k |
| Wall-clock, agents working | 2 min | about 10 min | about 65 min (planner 40, test author 16, builder 8) |
| Exchanges with the user | 0 | 2 | 7 |

## Did the fixes work?

- **Going back to the model after pricing**: used, and decisive. Without it
  the plan would have ranked a design that misses the restart limit, or
  reached for the refuted shortcut.
- **Never proven by resemblance**: the planner noted the tension itself. In
  a one-symbol model the new design is the old one, so it added the state in
  which they differ (a book not yet replayed) and refuted `listenEarly` in
  it.
- **The batching rule**: used to price the matcher thread.
- **Saying what the suite cannot produce**: done. One fault, a record torn
  mid-write, cannot be forced from outside, so `noTruncate` would pass the
  sealed suite; the contract says so. The builder tested that case by hand.
- **Fixtures that name no technology**: the test author wrote its own
  generator, reference book and process control in 790 lines, at 197k
  tokens. Nothing in the plugin was in its way and nothing helped. That is
  the cost of the decision, as expected.
- **The user filter**: it changed the outcome. See above.

## Where the skill still did not fit

From the planner and the test author:

1. **The grill never asks for the valid range of each input.** Three engines
   accept symbol 64.
2. **No rule for a median.** The planner used the slowest case at median
   prices plus waiting, which is an estimate with no stated basis.
3. **A resource is charged latency, not processor time.** Network and
   hand-off units are mostly waiting, so charging them to the cores predicts
   saturation that does not happen. The planner added separate CPU units.
4. **A bound that is not the metric** (restart time) has no rule; it was
   estimated as records times the replay price.
5. **The counterexample search depth is a silent choice.** Adding a step to
   the model pushed one counterexample from 8 steps to 9, and at depth 8 the
   design was reported as having none until the planner raised it.
6. **The model proves the history, not the matching.** The suite had to
   bring its own reference book; nothing in Lean checks priority or fills.
7. **Hidden tests leak through their assertion messages**, which the runner
   passes to the builder.
8. **A suite that builds a native tool must keep its build output outside
   the suite**, or the seal changes. The example does not say so.
9. **The suite was again sealed without ever running against a working
   engine.** It was right again.

### What was changed afterwards

- Point 1: the grill asks one question in the user's terms (anything well
  formed that should be refused), and the contract must state what is
  accepted for every input, so that the read-back shows the user a line to
  correct. It does not ask the user for the range of each field.
- Point 2: no new rule. The percentile rule is stated for any percentile,
  the median included, and is an estimate at each. The figures for how far
  estimates have been from measurements now live only in these documents,
  and the skill sets no safety margin: the user judges the room.
- Point 3: `units.md` says how to separate the time a unit takes from the
  time it keeps a resource busy, as two units.
- Point 4: one sentence in the skill.
- Point 5: the core has three verdicts. A design no theorem covers and no
  search refutes is *unsettled*, is never shown as safe and never ranked.
- Point 7: the builder gets pass or fail for a hidden test and nothing else.
- Points 8 and 9: the test author builds outside the suite, and must see
  every test fail for the right reason against a server that does nothing.
- Point 6 stands: sequential correctness is the suite's reference to check.

## What this does not show

- **One example, built once per arm.** The latency ordering of plan mode and
  the skill held in all six runs; the restart result is structural. Neither
  says what a second build would do.
- **The filter is my judgement.** I decided what counted as asked. A looser
  filter gives plan mode the size of a day in its first answer, and then it
  might have measured a full day's replay. The rule was fixed before the run
  and applied to both arms, and both lost the upper limits to it.
- **A real user is between the two.** The storage-engine run had a user who
  volunteered everything; this one had a user who volunteered nothing. Real
  ones say some of what they were not asked.
- **The models changed.** The arms here ran on Opus and in the earlier
  benchmarks on the session's model, so this run cannot be compared with
  those in tokens, time or quality.
- **The latency floor hides the engines.** Both asking arms' medians are
  within tens of microseconds of what the generator can measure.
- **The machine stalls.** Every 99th percentile above is the machine's.

## Conclusions

1. **When the user says only what is asked, the grill is what separates the
   skill from plan mode.** The restart limit and the size of a day were asked
   for by one arm and not the other, and the engines differ exactly there.
2. **Asking is not enough without pricing.** The skill knew the limit, but
   it was the measured replay price that showed two proven designs missing
   it, before any engine existed.
3. **The loop back to the model earned its place at once.** The tempting fix
   was refuted and the safe one proven, in the same sitting.
4. **Plan mode is still the better bargain when the requirements are
   known.** Its engine is correct, meets the target, and cost a fifth of the
   tokens and a sixth of the time. It fails only on what it did not know to
   ask.
5. **The one-shot build is a guess, and here the guess was expensive.** It
   chose the safer durability and paid ten times the latency.
6. **The next gaps are in the grill and the metric rules**, not the tools:
   ask the range of every input, and give the median and processor time a
   rule.
