# Example: inventory reservation

The second example, and the first produced by fresh agents working only from
the skill's instructions and a written user brief. The code has been removed
from the repository and is in its history.

## Brief

`PUT /items/{sku}` sets an item's stock. `POST /items/{sku}/reserve` takes a
quantity out of it and must answer 409 when the stock does not cover it.

| Requirement | Value |
|---|---|
| Invariant | stock is never negative, and every unit a client was promised has been deducted |
| Metric | throughput of at least 1,000 requests a second, sustained |
| Load | 1,200 requests a second for 10 seconds |
| Workload | 80% of reserves find stock, 20% hit a sold-out item |
| Data | reserves fall on 4 hot items |
| Stack | Go, Postgres as the stock of record, optionally Redis, one machine |

## Designs and verdicts

| Design | What it does | Verdict |
|---|---|---|
| `checkThenDecrement` | `SELECT stock`, then `UPDATE … SET stock = stock - q` if it was enough | Refuted |
| `readThenWrite` | load the row, subtract in the handler, write the result back | Refuted |
| `conditionalUpdate` | `UPDATE … SET stock = stock - q WHERE stock >= q RETURNING stock` | Proven |
| `soldOutFlag` | `conditionalUpdate` behind a Redis flag set by the request that takes the last unit | Proven |
| `writeBehind` | check and decrement a Redis counter atomically, reply, write Postgres afterwards | Refuted |

- **`checkThenDecrement`** fails on `[0, 1, 0, 1]`: two requests both see
  enough stock, both decrement, and the stock goes negative.
- **`readThenWrite`** fails on the same schedule as a lost update: the second
  write overwrites the first, so two clients hold units and only one was
  deducted.
- **`writeBehind`** fails after a single step, `[0]`: the client is promised
  a unit from the Redis counter before Postgres has deducted it. A crash at
  that point leaves a promise the stock of record does not show.

The agent found the lost update and the negative stock unprompted. The core
library was reused unchanged.

## Units and paths

Seven units, split by outcome: `http`, `pgRead`, `pgCommit` (a conditional
update that commits, priced against 4 hot items), `pgRefused` (the same
update matching no row), `redisGet`, `redisSet`, and `redisScript`.

| Design | Reserve that finds stock | Reserve of a sold-out item |
|---|---|---|
| `conditionalUpdate` | `http, pgCommit` | `http, pgRefused` |
| `soldOutFlag` | `http, redisGet, pgCommit` | `http, redisGet` |

Lean proves that a reserve that finds stock costs `soldOutFlag` at least what
it costs `conditionalUpdate` on any hardware. The flag can only pay for
itself on sold-out items.

## Rules chosen

The metric is a rate, so the model computes `Resource.capacity` for every
resource requests queue for; the smallest is the design's capacity.

| Resource | Servers | Occupied by |
|---|---|---|
| `hotRows` | the number of hot items, from the requirements | a committing update, which holds its row's lock |
| `connections` | four per core, the design's own choice | every Postgres statement |
| `redis` | 1 | every Redis command |
| `cores` | the machine's cores | every unit, for its whole duration |

The model states what it leaves out: commits on different rows sharing one
disk sync, load that falls unequally on the hot items, the rare request that
takes the last unit, and behaviour above capacity.

## Suite and backend

- **Functional test:** a reservation is granted exactly when the stock
  covers it.
- **Race with a crash:** sixteen simultaneous reservations for each of 1,000
  items, asking for more than three times its stock of 7, at 4,000 a second,
  with the backend killed mid-run. Quantities of 1 to 3 make some requests
  meet a stock that is positive but too small.
- **Metric under load:** warm-up, then the agreed mix across 4 hot items and
  one sold-out item.
- **Backend:** `conditionalUpdate` in 141 lines of Go, with a pool of four
  connections per core. The builder agent passed the sealed suite on its
  first submission.

## Results

| Check | Result |
|---|---|
| Built backend | passed, about 1,200 requests a second, p99 about 2 ms |
| Deliberately broken backend (`readThenWrite`) | race test failed on 993 of 1,000 items |

Predicted against measured:

| Stage of the plugin | Prediction | Measurement |
|---|---|---|
| Three fixed units | 4,022 "per connection", not comparable with the target | 1,200/s held |
| Model-declared units and resources | 8,592/s, limited by `cores`; `soldOutFlag` 8,153/s | ceiling not tested |
| Capacity ramp on three machines | 8,348 / 4,304 / 2,620 per second on 4 / 2 / 1 cores | about 7,500 / 5,000 / 3,000 |

The other resources were far from limiting on 4 cores: `hotRows` 21,786 a
second, `redis` 26,315, `connections` 81,429.

## Findings

- **The capacity rule works.** Its prediction was within 5–15% of the
  measured limit on all three machines and moved with the core count as
  predicted. Details are in [second-machine.md](second-machine.md).
- **It works partly by luck of units.** Prices are the time one client
  waits, which includes round trips and a disk sync during which no core is
  busy. Charging that to the cores overstates CPU demand, yet the measured
  limit on 4 cores was slightly below the prediction, so something else,
  probably the load generator sharing the machine, takes the difference.
- **Throughput needs its own counting.** The load generator's throughput
  figure counts only 2xx answers, and a 409 for a sold-out item is a correct
  answer. The test author noticed and counted correct answers itself;
  otherwise a correct backend would have failed its target.
- **The first ranking gave an unusable figure.** Before the rework, the
  ranking printed a per-connection rate that could not be compared with the
  user's target at all. This is what led to resources and capacity rules.
- **Assumed facts were everywhere.** Core count, pool size and the number of
  hot items were constants in the model until machine facts and a `[data]`
  table were passed to it.
- **Above capacity the backend collapses.** The model's "sustained rate" was
  the smaller of the applied rate and the capacity; at 10,000 applied on 4
  cores the backend completed 3,200–4,200 a second.
- **Contract details were invented.** Table names, the health path and error
  codes were never agreed with the user, so the test author made them up.
- **The builder could not see the target.** The runner reports measurements
  without the threshold, so the builder could not tell its margin.
