# Example: a cached product catalog

The third example, produced by fresh agents from the skill's instructions and
a written user brief. It is the one where a cache is the natural design and
where a crash matters to correctness. The code has been removed from the
repository and is in its history.

## Brief

`GET /products/{id}` returns a price and `PUT /products/{id}` sets it. Prices
are read far more often than they change.

| Requirement | Value |
|---|---|
| Invariant | once no request is in flight, a read returns the last price acknowledged |
| Metric | 99th-percentile latency of 5 ms or less |
| Load | 2,000 requests a second for 10 seconds |
| Workload | 88% cached reads, 10% uncached reads, 2% updates |
| Stack | Go, Postgres, Redis, one machine |

The hit share was an assumption: the brief said "most" reads find the price
cached.

## Designs and verdicts

| Design | What it does | Verdict |
|---|---|---|
| `noCache` | every read is a `SELECT` | Proven |
| `cacheAside` | read the cache, fill it from the database on a miss; a write updates the database, then deletes the cached price | Refuted |
| `lease` | as `cacheAside`, but a miss leaves a lease in the empty slot and the fill only succeeds while that lease is in place | Refuted |
| `leaseFlush` | `lease`, with the cache flushed before the backend serves after a start | Proven |

- **`cacheAside`** fails in five steps: a read misses and fetches the old
  price; an update commits and deletes the cached entry; the read then
  stores the old price. Nothing is in flight and the cache is stale until
  the next update.
- **`lease`** closes that race and fails on another: a read takes the lease
  and fetches the old price; an update commits but has not yet deleted; the
  read fills the slot under its still-valid lease; the backend crashes
  before the update's delete. The stale price survives the restart.
- **`leaseFlush`** is proven: flushing on start removes whatever a crash
  left behind.

This model needed two things the earlier ones did not, both added in the
model without touching the core: an explicit crash action that abandons every
request at once, and a "nothing in flight" condition on the invariant. The
proof uses a strengthened invariant: a stale price, cached or about to be,
means some writer has yet to delete it.

## Units and paths

Eight units, one per distinct command: `http`, `pgRead`, `pgUpsert`,
`redisGet`, `redisSet`, `redisClaim` (`SET NX GET`: read the slot and leave a
lease if empty), `redisFill` (the script that swaps the caller's lease for
the price) and `redisDel`.

| Design | Cached read | Uncached read | Update |
|---|---|---|---|
| `noCache` | `http, pgRead` | `http, pgRead` | `http, pgUpsert` |
| `leaseFlush` | `http, redisClaim` | `http, redisClaim, pgRead, redisFill` | `http, pgUpsert, redisDel` |

Lean proves that an uncached read and an update cost `leaseFlush` at least
what they cost `noCache` on any hardware. The cache can only pay for itself
on hits.

## Rules chosen

- `Workload.worst` at 99th-percentile prices for the tail.
- `Resource.queued` for what the rate adds: Redis and Postgres each as a
  one-server resource, which is exact for Redis and pessimistic for
  Postgres. The mean at the agreed rate is the workload mean plus the mean
  wait at each store.

Left out, as the model states: the tail of the waiting time, the cores, reads
that find another request's lease, and how the hit share depends on the
design. The model uses no fact of the machine.

## Suite and backend

- **Functional test:** a read returns the last price set, checked twice so
  that the second answer comes from the cache.
- **Race with crashes:** per product, updates and reads alternate a quarter
  of a millisecond apart at 4,000 a second, with the backend killed three
  times. Afterwards every acknowledged update must be in the database, and
  a read of each product goes to the Lean model's `check` with the stored
  price.
- **Metric under load:** warm-up to cache 100 hot products, then hits on
  those, misses on products never read, and updates to products nobody
  reads.
- **Backend:** `leaseFlush` in 190 lines of Go. The builder agent passed the
  sealed suite on its first submission.

## Results

| Check | Result |
|---|---|
| Built backend | passed, p99 of 1.2 ms against the 5 ms target |
| Naive `cacheAside` backend | race test failed |
| Built backend with the start-up flush removed (the refuted `lease`) | passed three runs of five, failed two |

Predicted against measured, for `leaseFlush` on the 4-core host:

| Stage of the plugin | Mean, predicted | Mean, measured | p99, predicted | p99, measured |
|---|---|---|---|---|
| Three fixed units | 0.05 ms | 0.40 ms | 0.1 ms | 1.2 ms |
| Model-declared units, queueing | 0.30 ms | 0.40 ms | 1.27 ms | 1.2 ms |
| Four-round experiment | 0.31 ms (0.30–0.33) | 0.43 ms (0.38–0.43) | 1.26 ms (1.20–1.37) | 1.43 ms (1.13–1.53) |

Which design ranks first depends on the rule:

| Rule | First | Second |
|---|---|---|
| Mean, three fixed units | `leaseFlush`, by 27% | `noCache` |
| p99 bound (`Workload.worst`) | `noCache`, 1.19 ms | `leaseFlush`, 1.26 ms |
| Mean at the agreed rate | `leaseFlush`, 0.31 ms | `noCache`, 0.35 ms |

## Findings

- **The stress test missed a refuted design three times in five.** The
  `lease` bug needs a crash inside a window of well under a millisecond.
  This is the clearest case for the proofs: they rule out what the stress
  test only sometimes hits.
- **The tail rule cannot let a cache win.** `Workload.worst` takes the
  slowest case regardless of its share, and here that is the 2% of requests
  that update. Since updates and misses cost the cached design at least as
  much on any hardware, Lean in effect proves the uncached design always
  ranks first on this rule. A percentile rule that respects shares is the
  most important missing rule.
- **The first "p99" was an average.** Before the rework the ranking averaged
  per-case p99s by workload share, giving 0.1 ms, dominated by hits. The
  real tail is the miss and update paths.
- **Request handling dominates a cache hit.** A hit is one Redis command of
  about 40 µs behind about 250 µs of request handling. Before `http` was a
  unit, the predicted mean was eight times too low.
- **The cache outlives the test database.** Redis is shared across runs
  while each run gets a fresh database. The test author prefixed every key
  with a random run id; the runner should give each run a clean cache.
- **The built backend flushes the whole Redis database on start.** That is
  what the proven design says, and it would be destructive on a cache shared
  with other services. The design should be stated as flushing its own keys.
- **The hit share was assumed, and it decides the mean ranking.** The grill
  should have pinned it down.
