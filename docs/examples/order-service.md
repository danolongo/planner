# Example: an idempotent order service

The first example, written by hand as the reference the skill imitates. Its
plan is reproduced file by file in
[skills/plan-backend/example.md](../../skills/plan-backend/example.md); this
page records what was done and what was learned. The code itself has been
removed from the repository and is in its history.

## Brief

`PUT /orders/{key}` creates an order. The key is an idempotency key: however
often a request is retried, and whatever crashes in between, exactly one
order may exist for it.

| Requirement | Value |
|---|---|
| Invariant | at most one order per key, and one exists if any client was told so |
| Metric | 99th-percentile latency of 20 ms or less |
| Load | 500 requests a second for 10 seconds |
| Workload | 90% first requests, 10% retries |
| Stack | Go, Postgres, optionally Redis, all on one machine |

## Designs and verdicts

The model follows one key, since keys do not interact. Each handler step is
one atomic store operation and the scheduler may interleave any number of
requests; a request never scheduled again is a crashed one.

| Design | What it does | Verdict |
|---|---|---|
| `checkThenInsert` | `SELECT` by key, `INSERT` if absent | Refuted |
| `upsert` | `INSERT … ON CONFLICT DO NOTHING` on a unique key, read back on conflict | Proven |
| `cacheFirst` | `upsert` behind a read-through cache of completed keys | Proven |
| `cacheArbiter` | claim the key in the cache with `SETNX`, then `INSERT` | Refuted |

- **`checkThenInsert`** fails on the schedule `[0, 1, 0, 1]`: both requests
  read "absent", then both insert, leaving two orders.
- **`cacheArbiter`** fails on `[0, 1]`: the first request claims the key, the
  second sees the claim and answers "done" before any order exists. If the
  first then crashes, a client holds an acknowledgement for nothing.
- The two proven designs share one inductive invariant: the safety property
  strengthened with what each program position implies about the stores.

The proof also corrected the author. A claim that a request performs at most
three store operations was rejected by Lean: the cached design can take four.

## Units and paths

| Unit | What it is |
|---|---|
| `http` | accepting, decoding and answering one request |
| `pgRead` | `SELECT` of one row by unique key, in a table of a million rows |
| `pgCommit` | an `INSERT` that commits, disk sync included |
| `pgConflict` | an `INSERT` refused by the unique key |
| `redisGet`, `redisSet` | one cache command |

| Design | First request | Retry |
|---|---|---|
| `upsert` | `http, pgCommit` | `http, pgConflict, pgRead` |
| `cacheFirst` | `http, redisGet, pgCommit, redisSet` | `http, redisGet` |

Lean proves that a first request costs `cacheFirst` at least what it costs
`upsert` on any hardware, because one path contains the other. The cache can
only pay for itself on retries.

Rules chosen: `Workload.mean` at mean prices, and `Workload.worst` at
99th-percentile prices for the tail. The model uses no fact of the machine.

## Suite and backend

- **Functional test:** generated sequences of keys; a key always maps to the
  same order and distinct keys to distinct orders.
- **Race with a crash:** eight simultaneous requests for each of 2,000 keys
  at 4,000 a second, the backend killed two seconds in. The test then counts
  rows in the database directly and hands them to the Lean model's `check`.
- **Metric under load:** one second of warm-up, then the agreed mix at the
  agreed rate.
- **Backend:** `upsert` in 62 lines of Go with one Postgres driver.

## Results

| Check | Result |
|---|---|
| Reference backend | passed all three tests on three consecutive runs |
| Deliberately racy backend (`checkThenInsert`) | race test failed: 1,504 of 2,000 keys violated the invariant, the race Lean had found |
| Suite changed by one comment line | runner refused: "the suite no longer matches its seal" |
| Submission through the MCP server | listed the tool and returned a full result |

Predicted against measured, for `upsert` on the 4-core host:

| Stage of the plugin | Mean, predicted | Mean, measured | p99, predicted | p99, measured |
|---|---|---|---|---|
| Three fixed units, no request handling | 0.28 ms | 0.88 ms | 0.67 ms | 1.6 ms |
| Model-declared units with `http` | 0.58 ms | 0.88 ms | 1.25 ms | 1.6 ms |
| Four-round experiment | 0.56 ms (0.54–0.64) | 1.05 ms (0.88–1.29) | 1.21 ms (1.09–1.34) | 2.81 ms (2.15–3.91) |

The target of 20 ms was met with a wide margin throughout.

## Findings

- **Request handling was the largest unpriced cost.** Measuring it with a
  server that does everything except touch a store moved the predicted mean
  from a third of the measurement to two thirds.
- **The remaining gap is waiting, not work.** Prices come from one idle
  client; at 500 requests a second requests also wait for cores and for each
  other. The model has no resource for that. See
  [second-machine.md](second-machine.md).
- **The p99 figure is not a bound.** It was presented as one, and the
  four-round measurement exceeded it by 2.3 times.
- **The cache loses here** because retries are rare and Postgres is on the
  same machine. An earlier version of the ranking was tested with a
  retry-heavy mix, and the order flipped.
- **The load test must warm up.** Run straight after the crash test, it
  measured a p99 of 184 ms against 1.6 ms otherwise. The metric is therefore
  for steady state; recovery after a crash is not measured.
- **The load generator shaped the interface.** It records each request's URL
  but not its headers, so the key moved from an `Idempotency-Key` header into
  the path so that the test could match answers to keys.
- **The suite fixes part of the schema** (table `orders`, column
  `idempotency_key`), so the test can count rows without trusting the
  backend's own answers.
- **A hot row behaves as a one-server resource.** A single-client commit of
  0.29 ms predicts 3,450 commits a second on one row; eight clients on one
  row measured 3,556.
