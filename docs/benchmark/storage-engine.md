# Benchmark 2: a storage engine, with a user who has to be asked

The [first benchmark](README.md) found no difference between a one-shot
build, plan mode and the skill, and gave two reasons to distrust that result:
the briefs were complete, so nothing was left to ask, and the backends were
simple, so nothing was left to get wrong. This is one harder example built
to remove both excuses.

**The short answer.** At this level of difficulty the one-shot build is no
longer good enough: it misses the latency target in three of six runs, breaks
down at twice the load, and has a recovery flaw. Plan mode and the skill both
produced a correct engine that meets the target, and no hidden test separates
them on correctness. The skill's engine has the steadier tail at the agreed
load; plan mode's is better at twice the load. The skill cost two and a half
times the tokens of plan mode. What it added was found *before* building
rather than by iteration: the question about reading unsynced data, the
recovery flaw the one-shot build actually has, and the cost of syncing a
growing file. It is one example, and its limits are listed at the end.

## The example

A durable key-value store written from nothing in Rust: its own log, crash
recovery and space reclamation, over a binary TCP protocol. No existing
storage engine or database is allowed. The request as given to every arm is
[briefs/storage-engine.md](briefs/storage-engine.md): what the store is for,
the four operations and the wire format, and almost nothing else.

What the user actually wants is in
[briefs/storage-engine-hidden.md](briefs/storage-engine-hidden.md), which no
building agent saw. The points that matter:

- An OK means the write survives **power loss**, not only a killed process.
- A read never returns a value that is not yet durable.
- An MPUT is atomic, including across a crash; at most 16 keys, and none is
  an error.
- Keys of 1 to 64 bytes, values of 0 to 4096; outside that is BAD_REQUEST.
- 20,000 operations a second over 128 connections, p99 at or below 3 ms at
  the client, including during housekeeping.
- The directory stays under 512 MB; a killed store is back within 5 s.
- It may be killed at any moment, including during recovery, and a torn or
  garbage tail must be discarded without refusing to start.

## The three arms and the user

| Arm | May it ask the user? | Process |
|---|---|---|
| **One-shot** | No | Read the request, write the engine. Only `cargo build` allowed. |
| **Plan mode** | Yes: clarifying questions, then a plan for approval | Then build, testing and measuring as it sees fit. |
| **Skill** | Yes: the grill, and each agreement the skill calls for | Model, prove or refute, price, rank; a test author writes a suite; it is sealed; a builder builds the winner against it. |

The user was a separate agent on a smaller model (Sonnet), one per arm, given
the hidden specification and told to answer only what was asked, briefly, and
to volunteer nothing. Questions and answers were relayed word for word.

## How the engines were judged

Hidden tests were written from the hidden specification while the arms
worked, without reading any arm's code. Each runs against a fresh build.

| Test | What it checks |
|---|---|
| functional | Every operation and status, empty value against no value. |
| limits | Every size limit and the MPUT counts, each refused with nothing changed. |
| linearizable reads | A GET on another connection sees every write answered before it; a key never goes backwards. |
| kill loop | Eight rounds of SIGKILL under load, two of them during recovery; every answered write is there, every MPUT whole. |
| garbage tail | Random bytes appended to the newest file; the store starts and loses nothing. |
| synced before OK | Under `strace`: 300 sequential writes cause at least 300 syncs (or the file is opened synchronous). |
| no unsynced read | Under `strace` with every sync delayed 300 ms: no value is readable before its write is answered. |
| disk and restart | 30,000 keys of 4,096 bytes overwritten at 8,000 a second for 45 s; peak directory size and restart time. |
| metric | 200,000 keys of 200 bytes, the agreed mix at 20,000 a second over 128 connections for 30 s, open loop, latency from the instant each request was due. |
| *recovery syncs* | *Under `strace`: the file holding the log's tail is synced before the store listens. Added after the skill's model refuted a design without it; see below.* |

Correctness tests ran three times per arm, disk twice, the metric five times
at the agreed rate, once at twice the rate and once for 300 s, arms
interleaved, nothing else running.

Power loss itself cannot be produced on this machine. The two `strace` tests
are the nearest thing: they check the order of syncs and answers, which is
what power loss would expose.

## Results

### Correctness

| Test (3 runs each) | One-shot | Plan mode | Skill |
|---|---|---|---|
| functional | pass | pass | pass |
| limits | **fail ×3** | pass | pass |
| linearizable reads | pass | pass | pass |
| kill loop | pass | pass | pass |
| garbage tail | pass | pass | pass |
| synced before OK | pass | pass | pass |
| no unsynced read | pass | pass | pass |
| *recovery syncs* | ***fail ×3*** | *pass* | *pass* |

The one-shot build fails *limits* because it was never told them and could
not ask: it accepts an empty key, a 5,000-byte value and an MPUT of nothing.
That is the cost of not asking, not a coding error.

Its *recovery syncs* failure is a real flaw. After a kill it replays a log
tail that reached the file but was never synced, serves it, and does not sync
it. Power loss after that takes back a value a reader has already seen. It
syncs only when it truncates a torn tail.

### Disk and restart

| | One-shot | Plan mode | Skill | Bound |
|---|---|---|---|---|
| Peak directory, two runs | 427, 474 MB | 299, 299 MB | 384, 384 MB | 512 MB |
| Restart after a kill | 0.17 s | 0.27 s | 0.25 s | 5 s |

All pass. The one-shot build chose its own compaction threshold without
knowing the bound and came within 38 MB of it. Plan mode and the skill both
knew the bound; the skill's engine holds a fixed 384 MB by construction.

### The metric: p99 at the client, target 3 ms

| Run | One-shot | Plan mode | Skill |
|---|---|---|---|
| 20,000/s, 30 s, run 1 | 2.62 | 1.92 | 2.13 |
| run 2 | **7.26** | **3.20** | 2.20 |
| run 3 | **3.72** | 2.36 | 2.35 |
| run 4 | 2.79 | 2.81 | 2.21 |
| run 5 | 2.98 | 1.86 | 2.16 |
| 20,000/s, 300 s | **3.63** | 1.89 | 2.24 |
| **Runs within target** | **3 of 6** | **5 of 6** | **6 of 6** |
| Median of the five | 2.98 | 2.36 | 2.20 |
| Spread of the five | 2.62 – 7.26 | 1.86 – 3.20 | 2.13 – 2.35 |
| Mean latency | 0.57 – 0.81 | 0.36 – 0.53 | 0.41 – 0.44 |
| p99.9 | 31 – 74 | 8.5 – 50 | 8.8 – 27 |
| 40,000/s, 30 s (one run) | **85.1** | 2.84 | **3.57** |

Milliseconds; bold is over the target. No arm returned a wrong status in any
run and all held the offered rate.

Reading it:

- **The one-shot build does not reliably meet the target.** Its log is a
  growing file, and at twice the load it collapses.
- **Plan mode and the skill both meet it, in different ways.** Plan mode has
  the lower best case and the better result at twice the load. The skill has
  by far the narrowest spread: its worst run of five equals plan mode's
  median run (2.35 against 2.36).
- **The floor is the measurement, not the engines.** A GET touches only
  memory, and its p99 is 1.15 to 1.2 ms in every arm in every good run. The
  load generator shares four cores with the store, so about a millisecond of
  every p99 above belongs to the client. The skill's own sealed suite, with
  a different generator, measured the same engine at 1.35 ms.
- One run at twice the load is one run. It says the skill's engine has less
  headroom than plan mode's, not how much.

## What each arm asked, and what it was told

| Requirement | One-shot | Plan mode | Skill |
|---|---|---|---|
| Durable against power loss | assumed | **asked** | **asked** |
| MPUT atomic | assumed | **asked** | **asked** (and a repeated key) |
| No read of unsynced data | chose it unprompted | *volunteered by user* | **asked**, with a recommendation |
| Load, mix, target | – | **asked** | **asked** |
| Size limits | – | *volunteered* | **asked** |
| Disk bound | – | *volunteered* | **asked** |
| Restart bound | – | *volunteered in plan review* | **asked** |
| Kill during recovery and compaction | – | *volunteered in plan review* | **asked** |
| Torn tail must not stop a start | handled | *volunteered in plan review* | **asked** |
| MPUT of no keys is an error | – | *corrected in plan review* | **asked** |
| Faults out of scope (bit rot, full disk…) | – | partly | **asked**, each one |

Plan mode asked one round of four questions and wrote its plan. The skill
asked three rounds: guarantees first, then load and sizes, then a list of
seven faults, the bounds and the protocol's edge cases.

**This table understates the skill's advantage, and the experiment cannot say
by how much.** Plan mode ended up holding almost the whole hidden
specification, but half of it came from a simulated user who, despite its
instructions, volunteered requirements nobody asked about and then reviewed
the plan against the hidden specification line by line. A real user asked
"does it fit in memory?" does not answer with the disk budget and a rule
about unsynced reads. Had the user answered only the questions, plan mode
would have built an engine without size limits, a restart bound or a rule
for an empty MPUT. The plan it first wrote assumed an empty MPUT succeeds.

## The designs

All three keep every value in memory, append writes to a log, sync a batch of
waiting writes with one `fdatasync`, apply the batch to the table only after
the sync, and answer after that. All three make an MPUT one record under one
checksum. The differences are in the log and in recovery.

| | One-shot | Plan mode | Skill |
|---|---|---|---|
| Lines of Rust | 407 | 521 | 582 |
| Log | growing segment files | 32 MB segments laid out beforehand, recycled by hard link | 24 segments of 16 MB laid out at first start, reused |
| Reclaiming space | snapshot of the table, then old segments deleted | compactor keeps a second copy of the state and writes snapshots in small synced steps | live keys of the oldest segment re-appended through the log thread, throttled to 8 MB/s; no snapshots |
| Stale records in reused space | does not arise | checksums chained from the file's number | a number for each use of a segment, under every checksum; header synced before use |
| Recovery | replays, syncs only if it truncates | replays to first bad record, syncs, listens | replays to first bad record, syncs, never appends to a recovered segment, listens |
| Memory | 1× live data | 2× live data | 1× live data |

The interesting line is the log. Syncing a file that is growing costs more
than syncing one whose blocks already exist, because the file system must
also commit the new size.

- The **skill** found this in phase 3, before any engine existed. Its pricing
  measured 0.28 ms mean and 0.76 ms p99 for a sync of a growing file against
  0.13 and 0.40 for a sync in place, added a third design to use it, proved
  it, and ranked it first.
- **Plan mode** found it by building the growing-log version, measuring,
  and rebuilding. Its plan's design section is the first draft; an appendix
  records what changed. That took 95 minutes and 59 tool calls.
- The **one-shot** build never measured anything and kept the growing log.

## What the skill's model did

Seven designs were modelled; five were refuted with a trace and three proven
(one added after pricing).

| Design | Verdict | The trace that breaks it |
|---|---|---|
| `ackOnWrite` | refuted | OK sent, power lost before the sync. |
| `applyEarly` | refuted | Value readable before its sync; read, power lost, value gone. |
| `entryFramed` | refuted | An MPUT as one record per key; power loss leaves half of it. |
| `trustingRecovery` | refuted | Kill; restart replays an unsynced tail and serves it; power lost; a reader has seen a value that no longer exists. |
| `eagerCompaction` | refuted | Old segment deleted before the copy is synced. |
| `syncEach` | proven | Saturates near 6,400 writes a second. |
| `groupCommit` | proven | Estimated p99 1.89 ms. |
| `groupCommitInPlace` | proven | Estimated p99 1.18 ms. Built. |

`trustingRecovery` is the one-shot build's flaw exactly. Nobody was looking
for it: the hidden suite as first written did not test for it, and the test
that catches it was added only because the model produced the trace. That
test is marked in the tables above for that reason. Plan mode's engine does
sync before it listens, so the model caught nothing that plan mode missed
here; it caught something a careful builder also avoided and a hasty one did
not.

### Predicted against measured

| | Estimate | Sealed suite, 300 s | Hidden test, median |
|---|---|---|---|
| p99 | 1.18 ms | 1.35 ms | 2.20 ms |
| Mean | 0.28 ms | 0.35 ms | 0.43 ms |

The planner told the user the target was met by estimate but not safely,
under the skill's rule that a target within three times the estimate is not
safe. The measurements fell 1.1 and 1.9 times above the estimate, inside the
band the first benchmark found. The honest answer was "probably", and the
hidden test agrees. (The three-times rule was later removed from the skill:
the estimate is shown beside the target and the user judges the margin.)

The builder passed the sealed suite on its first submission.

## What each arm cost

| | One-shot | Plan mode | Skill |
|---|---|---|---|
| Tokens, building agents | 92k | 211k | 533k (planner 171k, test author 212k, builder 150k) |
| Tokens, simulated user | – | about 80k | about 80k |
| Tool calls | 2 | 59 | 65 |
| Wall-clock | 3 min | 95 min | planner not recorded, test author 21 min, builder 37 min |
| Rounds with the user | 0 | 1 of questions, 1 plan review | 3 of questions, then the agreements the skill calls for |

The skill's test author is its largest cost: it had to write a load
generator and answer checker for the binary protocol from nothing, because
nothing in the plugin applies.

## Where the skill did not fit

This was the first plan that is not an HTTP service in front of a database,
and the plugin showed it. From the planner and the test author:

1. **The sealed suite cannot produce power loss.** It only kills the
   process. Losing or tearing unsynced data needs the file format, which a
   suite written before the build cannot know, or interposition below the
   file system. So four of the five refuted designs would pass the sealed
   suite. For these, the proof is the only check there is, and the proof is
   about the model, not the code.
2. **No load tool for anything but HTTP.** `attack`, `backend`, `database`
   and `redis` were all unusable; `suite.toml`'s health path and environment
   keys do not apply. Only `suite`, `requirements` and `oracle` were reused.
3. **Group commit is not in the cost rules.** `Metric.lean` has no rule for
   a price shared by a batch whose size depends on the load.
4. **Pricing changed the set of designs** after phase 2 had closed it. The
   skill has no step for "measuring suggested a design; model it too".
5. **Background work is not priced.** Compaction's effect on the tail is
   tested, not estimated.
6. **The model works in positions, not bytes.** It cannot express stale
   records in reused space, byte-exact values, or BAD_REQUEST.
7. **`requirements.toml` has no place for connections**; the suite read it
   from the raw file. The mix and value size are constants in the tool.
8. **The runner gives no data directory**, and `machine` does not detect
   which volume the prices were measured on.
9. **The sync price varies between runs** by more than the probe's spread
   check reports. Under load the builder saw 0.18 to 0.22 ms against a
   priced 0.11.
10. **The test author's role says to read stored state from the database
    directly.** Here the stored state is the builder's own format.
11. **Phase 5 and the builder's role** speak of `backend/`, Postgres and
    `test_stress.py` by name.
12. **The suite was never run against a working store** before it was
    sealed; only its plumbing was checked. It happened to be right.

### What was changed afterwards

- Points 2, 7, 10 and 11: the fixtures that named HTTP, Postgres and Redis
  were removed, not generalised. A suite brings its own way to start, load
  and break the system; the plugin keeps the rules a load measurement must
  follow. `suite.toml` lists its hidden files, and a load may declare
  `connections` or whatever else shapes it.
- Point 3: `Metric.lean` has `Batch`, for work done once for everything
  waiting.
- Points 4 and 6: pricing may send the plan back to phase 2, a design is
  never proven by resemblance to another, and a fault acts on everything the
  medium holds, including what a reused slot held before.
- Point 1 is not fixed and is now said aloud: before sealing, the contract
  lists for each fault whether the suite produces it or only the proof
  covers it, and which refuted designs the suite would pass.
- Points 5, 8, 9 and 12 are open.

## What this does not show

- **It is one example**, built once per arm. A second run could reverse the
  order of plan mode and the skill on any single number.
- **The simulated user leaked.** See above. The comparison of what each arm
  learned by asking is the weakest part of this document.
- **One machine, shared with its own load generator**, a virtual disk whose
  sync time wanders. The absolute latencies mean little; the differences
  between arms mean something only where they exceed the spread.
- **Power loss was never produced.** No arm's durability was tested against
  the fault the user cares most about. The `strace` tests check ordering.
- **The supplementary test exists because of the skill.** Counting it as a
  hidden test the skill passed would be circular. It is reported apart.
- **The hidden suite's author knew the skill's design ideas** from running
  the first benchmark, though not these engines.

## Conclusions

1. **Complexity does separate the arms, but mostly one-shot from the rest.**
   On five simple backends all three arms were equal. On a storage engine
   the one-shot build misses the target, has no limits and has a recovery
   flaw. Asking and measuring are worth their cost here.
2. **Against plan mode the skill's margin is small.** Both engines are
   correct on every test. The skill's is steadier at the agreed load and
   uses half the memory; plan mode's has more headroom. Plan mode cost 40%
   of the tokens.
3. **The skill found before building what plan mode found by rebuilding.**
   The growing-file cost came out of pricing; the recovery flaw came out of
   the model. Plan mode reached the same place through an hour and a half of
   measure-and-change, and a capable agent will not always.
4. **The grill is the part most likely to matter with a real user**, and the
   part this experiment measured worst. The skill asked for every hidden
   requirement. Plan mode asked for four and was handed the rest.
5. **The proof carries more weight than the suite here, and less than it
   seems.** The sealed suite cannot tell four refuted designs from the
   proven one. The proof can, but nothing ties the code to the model except
   the builder reading the contract.
6. **The plugin is still shaped like its first example.** The twelve points
   above are the work list: a load tool that is not HTTP, a way to produce
   power loss, cost rules for batching, and roles and phases that name no
   store.
