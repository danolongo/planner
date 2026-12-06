# Experiment: predicting for a second machine

Run on 2026-12-06. Question: when the deployment target is not the machine the
plan was made on, how well do the plan's rankings and figures hold?

## Summary

- **The order of the designs never changed.** Across 60 rankings (three
  backends, three machines, four rounds, own and borrowed prices) the same
  design came first every time. In these three examples that order is also
  proven in Lean to hold on any hardware, so the experiment confirms the
  proofs but cannot show what happens when an order really depends on the
  machine.
- **Capacity predictions were good**: within 5–15% of the measured limit on
  all three machines, and they scaled correctly with the core count.
- **Latency predictions were poor**: the mean was 1.4–2.3 times too low
  everywhere, and the "p99 bound" was exceeded on every machine, by up to 3
  times on one core.
- **Borrowing prices from another machine worked for 2 cores and failed for
  1 core.** On one core the stores' prices fell to between an eighth and a
  half of their 4-core values, so "same CPU, fewer cores" does not mean "same
  prices".
- **One measurement is not enough.** The same backend on the same machine
  gave a p99 between 2.0 and 6.4 ms from one run to the next.

## Method

Three machines, all on one 4-core virtual host (Intel Xeon 2.1 GHz, 16 GB):

| Machine | Cores | How |
|---|---|---|
| `local` | 4 | the host as it is |
| `small` | 2 | every process pinned to CPUs 0–1 |
| `tiny` | 1 | every process pinned to CPU 0 |

"Every process" is Postgres, Redis, the probe's clients, the backend and the
load generator: each machine runs everything, as `local` does. The facts
were detected by `planner.machine` under the same pinning, with `taskset`.

Each of four rounds, on each machine, for each backend:

1. price the model's units with `planner.probe`;
2. flush the cache and run the backend's stress suite, which measures latency
   at the agreed rate.

Afterwards each price file was ranked for its own
machine (`absolute: true`), and each `local` price file was ranked for `small`
and `tiny` (`absolute: false`): what a user gets who cannot measure on the
target.

The inventory backend's metric is throughput, and its suite only applies
1,200 requests a second, so its capacity was found separately by raising the
applied rate until the backend fell behind.

The scripts and raw output were removed from the repository with the rest of
the example code and are in its history at `docs/second-machine/`. Every
figure the analysis printed is on this page.

### What the simulation does not cover

- The three machines share one CPU model, one disk and one memory size. A
  real target differs in all of these.
- Pinning removes cores; it does not throttle them. A machine with a CPU
  quota or burst credits behaves differently.
- The load generator runs on the machine under test and takes part of it.

## Results

Figures are the median of four rounds, with the range in brackets.

### Prices

Mean price of each unit, in microseconds, for the order service. The other
two backends show the same pattern; their tables are in the appendix.

| Unit | `local` | `small` | `tiny` | `tiny` / `local` |
|---|---|---|---|---|
| Request handling | 303 (299–310) | 271 (255–286) | 189 (174–208) | 0.63 |
| Postgres read | 79 (78–80) | 82 (76–84) | 34 (34–36) | 0.44 |
| Postgres commit | 259 (246–356) | 289 (276–306) | 234 (210–301) | 0.90 |
| Postgres conflict | 90 (84–96) | 95 (88–98) | 46 (46–48) | 0.52 |
| Redis GET | 37 (36–37) | 38 (37–38) | 6 (5–6) | 0.16 |
| Redis SET | 38 (38–39) | 38 (36–39) | 6 (5–6) | 0.14 |

- `small` is within 15% of `local` on every unit, mostly within the noise.
- On `tiny` every unit is cheaper, the Redis commands six to eight times so.
  The likely cause, not verified here: with client and server on different
  cores, most of a 38 µs round trip is waking the other core, and on one core
  that wait disappears. The commit is the exception because the disk sync
  dominates it.
- The commit is the noisiest price (246–356 µs on `local`). The 99th
  percentile prices vary by up to a factor of two between rounds.
- Steal stayed at or below 0.3% throughout.

### Order of the designs

| Backend | Order, every round, every machine, own and borrowed prices | Proven in Lean |
|---|---|---|
| Order service | `upsert`, then `cacheFirst` | yes, for the first request |
| Inventory | `conditionalUpdate`, then `soldOutFlag` | yes |
| Catalog (by p99 bound) | `noCache`, then `leaseFlush` | yes |

The narrowest margin was inventory on `tiny`: 2,620 against 2,611 requests a
second, 0.3% apart, and still in the same order in all four rounds. That is
the containment proof at work, not luck: one design does everything the other
does and more.

The catalog's two metrics disagree on every machine: the p99 bound prefers
`noCache`, the mean at the agreed rate prefers `leaseFlush` (0.31 against
0.35 ms on `local`, 0.23 against 0.26 ms on `tiny`).

### Latency: predicted against measured

Order service, design `upsert`, at 500 requests a second:

| Machine | Mean, predicted | Mean, measured | p99 bound | p99, measured |
|---|---|---|---|---|
| `local` | 0.56 (0.54–0.64) | 1.05 (0.88–1.29) | 1.21 (1.09–1.34) | 2.81 (2.15–3.91) |
| `small` | 0.55 (0.52–0.58) | 1.09 (0.92–1.29) | 1.26 (1.11–1.45) | 2.87 (1.98–6.40) |
| `small`, `local` prices | 0.56 | | 1.21 | |
| `tiny` | 0.41 (0.37–0.49) | 0.93 (0.91–1.01) | 1.00 (0.94–1.85) | 3.09 (2.75–3.87) |
| `tiny`, `local` prices | 0.56 | | 1.21 | |

Catalog, design `leaseFlush`, at 2,000 requests a second:

| Machine | Mean at rate, predicted | Mean, measured | p99 bound | p99, measured |
|---|---|---|---|---|
| `local` | 0.31 (0.30–0.33) | 0.43 (0.38–0.43) | 1.26 (1.20–1.37) | 1.43 (1.13–1.53) |
| `small` | 0.27 (0.25–0.28) | 0.43 (0.42–0.43) | 1.57 (1.24–1.98) | 1.75 (1.58–2.57) |
| `small`, `local` prices | 0.31 | | 1.26 | |
| `tiny` | 0.23 (0.22–0.25) | 0.46 (0.44–0.49) | 1.61 (1.24–1.77) | 3.19 (2.74–4.95) |
| `tiny`, `local` prices | 0.31 | | 1.26 | |

All in milliseconds.

- The predicted mean is too low on every machine: by 1.9–2.3 times for the
  order service and 1.4–2.0 times for the catalog.
- The p99 "bound" does not bound. Measured p99 exceeded it on every machine
  for both backends, from 1.1 times (catalog, `local`) to 3.1 times (order
  service, `tiny`).
- Fewer cores made the tail worse and left the mean about where it was. The
  predictions went the other way: with `tiny`'s own, cheaper prices the model
  predicted a faster backend.
- Neither model uses a fact of the machine. Both only add up prices, so the
  core count cannot affect their answer, and waiting for a core is exactly
  what the measurements show growing.

The inventory backend at 1,200 requests a second shows the same tail growth,
with no latency prediction to compare: p99 of 2.3 ms on `local`, 3.1 ms on
`small` and 7.6 ms on `tiny`.

### Capacity: predicted against measured

Inventory, design `conditionalUpdate`. "Held" means the backend completed the
applied rate with a mean latency under 50 ms.

| Machine | Predicted, own prices | Predicted, `local` prices | Highest rate held | First rate not held |
|---|---|---|---|---|
| `local` | 8,348 (7,775–9,117) | | 7,000 | 8,000 (completed 7,500–7,900, mean 140 ms) |
| `small` | 4,304 (4,225–4,612) | 4,174 | 5,000 | 5,500 |
| `tiny` | 2,620 (2,563–2,674) | 2,086 | 2,500, and 3,000 in two runs of three | 3,500 |

- The model named the cores as the limit on every machine, and the measured
  limit moved with the core count as predicted.
- With own prices the prediction was 5–10% above the measured limit on
  `local` and about 15% below it on `small` and `tiny`. The model describes
  its figure as a lower bound; that held on two machines of three.
- With `local` prices the prediction for `small` was nearly the same as with
  its own (3% apart). For `tiny` it was 20% lower than with its own prices
  and 30% below the measured limit: safe, but only by accident of direction.
- Per core, the measured limit rose as cores were removed: about 1,900 a
  second per core on `local`, 2,500 on `small`, 3,000 on `tiny`.

### Above capacity

The model reports the sustained rate as the smaller of the applied rate and
the capacity. That is wrong once the applied rate passes capacity: the
backend does not level off, it collapses. At 10,000 applied on `local` it
completed 3,200–4,200 a second with a mean latency of 3 seconds; at 6,000 on
`small`, 2,700–3,400.

## What the experiment says about the plugin

1. **Report prices from another machine as an ordering only.** This is what
   `absolute: false` already does, and the `tiny` results justify it: the
   borrowed figures were 20–35% off the machine's own.
2. **The order is only as trustworthy as its proof.** Where containment is
   proven, a 0.3% margin held in every round. Where it is not, margins inside
   the price noise (about 10% on means) should be reported as a tie.
3. **The capacity rules work; the latency rules do not yet.** The latency
   models need the cores as a resource requests wait for, which needs prices
   in CPU time, and a percentile rule that accounts for waiting. Until then
   the skill should call the p99 figure an estimate without waiting, not a
   bound.
4. **A unit's price depends on where its client runs.** A single idle client
   on another core measures mostly the wake-up between cores. The catalogue
   should say to price a unit with the placement and concurrency the target
   will have.
5. **Probe more than once.** The skill should take several probes and rank on
   the median, and show the spread beside each figure.
6. **Drop the sustained-rate figure above capacity**, or replace it with a
   plain "does not hold".
7. **Add an example whose winner depends on the machine**, such as a cache in
   front of a store on another host. Without one, this experiment cannot test
   whether an unproven order survives a change of machine.

## Faults found while running it

- `planner.machine` reported 4 cores for a process pinned to 2. Fixed: it now
  counts the cores the process may use.
- CPU and memory limits are read from the current control-group layout only.
  This host uses the older layout, where a limit would go undetected. Not
  fixed.
- Running the suite straight after an overloaded run can fail a load the
  machine otherwise holds: `small` completed 500 a second at 2,000 applied
  right after `local`'s 10,000 run, and 2,000 a second when repeated; `tiny`
  did the same once at 2,000 and once at 3,000. The capacity table uses runs
  separated by a 20 second pause where they exist. The runner should let the
  stores settle between runs.

## Appendix: capacity runs

Early runs were back to back; later ones had a 20 second pause before each.
Where a rate has several runs they are listed in the order they were made.

| Machine | Applied | Completed per second | Mean latency |
|---|---|---|---|
| `local` | 2,000 / 4,000 / 6,000 / 7,000 | all of it | 0.8 / 1.2 / 3.4 / 5.8 ms |
| `local` | 8,000 (two runs) | 7,909 / 7,538 | 133 / 141 ms |
| `local` | 9,000 | 6,638 | 0.8 s |
| `local` | 10,000 (two runs) | 4,177 / 3,180 | 2.9 / 3.6 s |
| `small` | 2,000 / 3,000 / 4,000 / 4,500 | all of it | 1.3 / 1.5 / 3.6 / 5.2 ms |
| `small` | 5,000 (two runs) | 4,917 / 4,995 | 44 / 17 ms |
| `small` | 5,500 | 4,697 | 1.1 s |
| `small` | 6,000 (two runs) | 3,444 / 2,683 | 2.3 / 1.4 s |
| `tiny` | 1,500 / 1,750 | all of it | 1.2 / 2.9 ms |
| `tiny` | 2,000 (four runs) | 320 / 2,000 / 2,000 / 1,999 | 9.1 s / 1.9 / 1.4 / 2.2 ms |
| `tiny` | 2,250 (two runs) | all of it | 3.2 / 5.1 ms |
| `tiny` | 2,500 (three runs) | 218 / 2,496 / 2,500 | 5.9 s / 7.5 / 7.8 ms |
| `tiny` | 3,000 (four runs) | 224 / 2,990 / 2,941 / 516 | 17.7 s / 24 / 156 ms / 6.6 s |
| `tiny` | 3,500 / 4,000 | 778 / 66–172 | 4.6 s / 21–25 s |

## Appendix: unit prices

Microseconds, median of four rounds with the range in brackets: the mean
price on each machine, its ratio to `local`, and the 99th-percentile price.

Order service:

| Unit | `local` | `small` | `tiny` | `small` / `local` | `tiny` / `local` | p99 `local` | p99 `small` | p99 `tiny` |
|---|---|---|---|---|---|---|---|---|
| Request handling | 303 (299–310) | 271 (255–286) | 189 (174–208) | 0.89 | 0.63 | 515 (498–554) | 494 (446–531) | 444 (392–590) |
| Postgres read | 79 (78–80) | 82 (76–84) | 34 (34–36) | 1.04 | 0.44 | 136 (136–150) | 153 (123–275) | 83 (80–86) |
| Postgres commit | 259 (246–356) | 289 (276–306) | 234 (210–301) | 1.12 | 0.90 | 655 (590–834) | 689 (653–820) | 576 (509–1259) |
| Postgres conflict | 90 (84–96) | 95 (88–98) | 46 (46–48) | 1.06 | 0.52 | 511 (433–590) | 611 (539–643) | 443 (407–512) |
| Redis GET | 37 (36–37) | 38 (37–38) | 6 (5–6) | 1.01 | 0.16 | 71 (63–71) | 67 (63–79) | 23 (23–31) |
| Redis SET | 38 (38–39) | 38 (36–39) | 6 (5–6) | 0.99 | 0.14 | 71 (71–71) | 67 (63–71) | 23 (23–23) |

Inventory:

| Unit | `local` | `small` | `tiny` | `small` / `local` | `tiny` / `local` | p99 `local` | p99 `small` | p99 `tiny` |
|---|---|---|---|---|---|---|---|---|
| Request handling | 269 (252–285) | 241 (229–244) | 214 (206–222) | 0.90 | 0.80 | 495 (455–579) | 532 (487–577) | 658 (593–756) |
| Postgres read | 59 (58–62) | 61 (58–63) | 20 (19–21) | 1.02 | 0.34 | 98 (97–108) | 110 (100–144) | 50 (46–52) |
| Postgres commit | 250 (218–271) | 261 (241–278) | 204 (196–212) | 1.04 | 0.82 | 618 (550–721) | 706 (619–782) | 564 (505–643) |
| Postgres refused update | 61 (59–62) | 62 (59–63) | 21 (20–23) | 1.02 | 0.35 | 106 (99–126) | 104 (96–117) | 52 (46–66) |
| Redis GET | 38 (37–39) | 38 (37–39) | 5 (5–6) | 1.00 | 0.13 | 71 (71–79) | 75 (71–79) | 23 (23–23) |
| Redis SET | 38 (37–38) | 39 (38–39) | 6 (5–6) | 1.03 | 0.14 | 71 (71–71) | 71 (71–71) | 23 (23–23) |
| Redis script | 42 (40–43) | 42 (42–43) | 13 (13–13) | 1.00 | 0.31 | 79 (71–87) | 79 (79–87) | 31 (31–39) |

Catalog:

| Unit | `local` | `small` | `tiny` | `small` / `local` | `tiny` / `local` | p99 `local` | p99 `small` | p99 `tiny` |
|---|---|---|---|---|---|---|---|---|
| Request handling | 248 (238–270) | 212 (190–221) | 217 (200–235) | 0.86 | 0.88 | 529 (518–588) | 593 (515–1073) | 769 (709–1221) |
| Postgres read | 80 (75–81) | 78 (75–85) | 33 (32–34) | 0.98 | 0.41 | 144 (125–150) | 138 (122–159) | 75 (69–88) |
| Postgres upsert | 288 (249–322) | 327 (270–415) | 230 (211–267) | 1.14 | 0.80 | 670 (546–766) | 779 (659–1096) | 597 (490–1005) |
| Redis GET | 38 (36–38) | 37 (34–38) | 5 (5–6) | 0.99 | 0.13 | 67 (63–71) | 67 (63–71) | 23 (23–23) |
| Redis SET | 38 (37–39) | 38 (38–38) | 5 (5–5) | 1.00 | 0.13 | 71 (71–71) | 71 (71–71) | 23 (23–31) |
| Redis claim (`SET NX GET`) | 39 (37–39) | 38 (37–38) | 5 (5–6) | 0.96 | 0.13 | 71 (63–79) | 71 (63–71) | 23 (23–23) |
| Redis fill script | 42 (40–43) | 42 (40–42) | 13 (12–13) | 0.99 | 0.31 | 83 (71–87) | 79 (79–79) | 31 (31–31) |
| Redis DEL | 38 (35–39) | 38 (36–39) | 5 (5–5) | 1.00 | 0.13 | 71 (63–71) | 71 (63–71) | 23 (15–23) |

## Appendix: predictions for the design that was not built

Median of four rounds, own prices.

| Backend | Design | Figure | `local` | `small` | `tiny` |
|---|---|---|---|---|---|
| Order service | `cacheFirst` | mean, ms | 0.61 | 0.60 | 0.41 |
| Order service | `cacheFirst` | p99 bound, ms | 1.34 | 1.32 | 1.05 |
| Inventory | `soldOutFlag` | capacity per second | 7,912 | 4,076 | 2,611 |
| Catalog | `noCache` | mean at rate, ms | 0.35 | 0.32 | 0.26 |
| Catalog | `noCache` | p99 bound, ms | 1.19 | 1.50 | 1.59 |

Every stress suite passed in all twelve rounds on all three machines, and
every design met its target in every ranking.
