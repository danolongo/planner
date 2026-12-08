# Unit catalogue

A unit is one kind of operation a design performs that takes time worth
counting. The model declares the units, every one listed in its `Units`
instance; `plan/units.toml` gives each a recipe that measures it on the
machine the probe runs on, which should be the deployment target whenever
that can be reached. This catalogue is a set of worked recipes to choose from and adapt. It is not a list of what is
allowed: a system built on anything else gets recipes written the same way.

## Choosing units

- **Start from the paths, not from this list.** Write down what a request does,
  step by step, and make a unit of each step that could matter.
- **Price what the design does, as it does it.** The statement it will run,
  against a table the size it will have, from the host it will run on. A
  nearby operation is a guess; say so if you use one.
- **Split a unit when its cost depends on the outcome.** A write that commits
  and one that is refused are different units.
- **Include the work around the stores.** Request handling, serialisation,
  hashing and calls to other services are units too, and are often the largest.
- **Include what the machine does to a request.** Where instances start on
  demand, starting one is a unit, and the share of requests that pay it is a
  case of the workload. Where the platform caps concurrent requests, that cap
  is a fact of the machine and the number of servers of a resource.
- **One client per recipe** unless the unit is about contention. Waiting is
  the business of the rules in `Planner.Metric`, not of the prices.
- If nothing here fits and you cannot see how to measure a unit, ask the user.

## Elapsed and busy

A unit's price is the time it takes. That is what a request waits, and what
the paths add up. It is not always the time the unit keeps something busy: a
network round trip takes twenty microseconds and occupies a core for seven;
handing work to another thread takes as long as the wake-up and costs both
threads some of it.

Where the two differ, make them two units: the step a path performs, priced
by elapsed time, and what it keeps busy, priced by the time the resource is
held (processor time for the cores, time under the lock for a lock). No
handler step performs the second; a resource is charged with it. Charging
the cores with elapsed time predicts a saturation that never happens.

## The recipe contract

```toml
setup = "…"            # optional, runs once before every recipe

[unitName]             # must equal the unit's name in the Lean model
measures = "…"         # one line: what exactly is being timed
unit = "us"            # s, ms, us or ns
run = '''…'''          # shell; prints samples, or {"mean": …, "p50": …, "p99": …}
```

Recipes run with `bash -euo pipefail` in the directory of `units.toml`. The
timing must be done by the tool in the recipe, never by wrapping it in `time`.

## Recipes

Each was run as written on a 4-core virtual machine with local stores.

### Request handling

What a request costs before it touches a store. Build a server in the chosen
language and framework that parses and answers as the real one will but does
nothing else, and load it at the agreed rate. Relevant to every HTTP backend;
on fast stores it is the largest unit. Misses TLS and anything in front of
the backend.

```sh
go build -o "${TMPDIR:-/tmp}/noop" units/noop/main.go
PORT=18080 "${TMPDIR:-/tmp}/noop" & trap "kill $!" EXIT
sleep 1
echo '{"method": "PUT", "url": "http://127.0.0.1:18080/orders/k", "body": "e30="}' |
  vegeta attack -format=json -rate=500 -duration=5s | vegeta report -type=json |
  jq '{mean: .latencies.mean, p50: .latencies["50th"], p99: .latencies["99th"]}'
```

### A database statement (Postgres)

One transaction of exactly the statement the design runs. Use a `setup` that
creates the table at its expected size, since index depth and cache fit
change the answer. Write a separate recipe per outcome: a read, a write that
commits (which includes the disk sync), a write that is refused.

```sh
log=$(mktemp -d)
pgbench "$POSTGRES" --no-vacuum --time=5 --log --log-prefix="$log/tx" --file=/dev/stdin >/dev/null <<'SQL'
\set key random(1, 1000000)
SELECT id FROM probe_orders WHERE key = :key::text;
SQL
awk '{print $3}' "$log"/tx.*       # microseconds
```

### A lock everyone wants

When requests pile onto one row, the row lock is a resource with one server,
and its price is the plain single-client commit above: model it with
`Planner.Resource` and `servers := 1` per hot row. On the test machine a
commit took 0.29 ms, predicting 3,450 a second for one row; eight clients
hammering one row with the recipe below managed 3,556. Use this recipe to
check such a prediction, not as a price.

```sh
pgbench "$POSTGRES" --no-vacuum --client=8 --jobs=4 --time=5 --file=/dev/stdin <<'SQL'
UPDATE probe_orders SET key = key WHERE id = 1;
SQL
```

### A cache command (Redis)

Any single command, or a script exactly as the design will call it. Price a
script as its own unit: it is not a `GET`.

```sh
redis-benchmark -u "$REDIS" -c 1 -n 100000 --csv \
    EVAL "if redis.call('GET', KEYS[1]) == ARGV[1] then return redis.call('SET', KEYS[1], ARGV[2]) end return false" 1 k a b |
  tail -n 1 | tr -d '"' |
  awk -F, '{printf "{\"mean\": %s, \"p50\": %s, \"p99\": %s}", $(NF-5), $(NF-3), $(NF-1)}'   # milliseconds
```

### A disk sync

For a design that writes its own files or log. Run it on the volume the
backend will use: a network disk and a local one differ by an order of
magnitude, and a burstable volume slows once its credits are spent.

```sh
fio --name=sync --directory="$DATA_DIR" --rw=write --bs=8k --size=16m --fdatasync=1 --output-format=json |
  jq '.jobs[0].sync.lat_ns | {mean: .mean, p50: .percentile["50.000000"], p99: .percentile["99.000000"]}'   # nanoseconds
```

### A network round trip

For a call to another host when you cannot run the real call. Already inside
any recipe that talks to a remote store, so do not count it twice.

```sh
ping -c 100 -i 0.2 "$PEER" | sed -n 's/.*time=\([0-9.]*\) ms/\1/p'   # milliseconds
```

### Work on the CPU

Hashing, signing, compressing, rendering: benchmark the real function in the
language of the backend. On shared or burstable cores, read the machine's
`cores` and the probe's steal figure before trusting it.

```sh
go test -bench=Hash -count=10 ./units/hash | awk '/ns\/op/ {print $3}'   # nanoseconds
```
