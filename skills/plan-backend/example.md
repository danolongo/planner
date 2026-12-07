# Worked example: an idempotent order service

A complete plan to imitate, file by file. It was built and measured; what the
measurements showed is in `${CLAUDE_PLUGIN_ROOT}/docs/examples/`. The listings
are copies of files that built and ran, but nothing checks them here, so
trust the Lean compiler over this page where they disagree.

The brief: `PUT /orders/{key}` must create exactly one order however often
it is retried, and the user wants the 99th-percentile latency under 20 ms at
500 requests a second.

## `plan/suite/requirements.toml`

```toml
# Agreed with the user during the grill phase.

[metric]
objective = "latency"
percentile = "p99"
target = 0.02  # seconds

# The load the metric must hold under.
[load]
rate = 500  # requests per second
seconds = 10

# Share of requests that are the first for their idempotency key, and retries.
[workload]
fresh = 0.9
duplicate = 0.1
```

A model that depends on the data reads it from a `[data]` table, for example
`hot_items = 4`. A time an invariant names goes in `[bounds]`, for example
`lease = 10`, and a second load with its own target in a table such as
`[scenarios.batch]` holding its own `metric`, `load` and `workload`.

## `plan/contract.md`

```markdown
# Order service: what was agreed

## Operations
- `PUT /orders/{key}` with `{"item": string}`.
  - A success answer carrying the order's `id`: every request for a key gets
    the same `id`, the first and each retry alike.
  - 400: the body is not an object with an `item`.
  - Accepted: `key` of 1 to 64 characters from `[A-Za-z0-9_-]`; `item` a
    string of 1 to 200 bytes. Anything else is a 400 and changes nothing.

## Invariants
1. A key has at most one order, however many requests carry it.
2. Every answer for a key shows the same order.
3. An order that was answered is stored.

## Faults
Must be survived: the server killed at any instant; an answer lost after the
order was stored, so that the client retries; Redis emptied.
Out of scope: Postgres restarting or losing data.
In the model: all three that must be survived.

## Promises the proof does not cover
None: every request is answered in one step.

## Decisions
- "What should a retry with a different body get?" The first order again.
  The user chose this over a refusal because their clients retry blindly.

## Measuring
The recipes read `POSTGRES` and `REDIS`.
```

## `plan/machines.toml`

```toml
[local]            # written by planner.machine
cores = 4
memory_bytes = 16868786176
cpu = "Intel(R) Xeon(R) Processor @ 2.10GHz"
virtualized = true

[production]       # agreed with the user
cores = 2
memory_bytes = 4294967296
```

## `plan/model/lakefile.toml`

The core is reached through a link made with
`ln -sfn "${CLAUDE_PLUGIN_ROOT}/lean" plan/model/.planner`.

```toml
name = "model"
defaultTargets = ["model"]

[[require]]
name = "planner"
path = ".planner"

[[lean_lib]]
name = "OrderService"

[[lean_exe]]
name = "model"
root = "Main"
```

## `plan/model/OrderService.lean`

The state, one atomic operation per handler step, the designs, the invariant,
the safety proof, and each workload case's path of units.

```lean
import Planner.Core
import Planner.Metric

/-!
The idempotent write path of an order service: `POST /orders` carrying an
idempotency key must create exactly one order however often it is retried.

The model follows a single key, since keys do not interact. Every handler step
is one atomic operation against a store, and the scheduler may interleave any
number of requests for that key. A request that is never scheduled again is a
crashed one, so crash faults and client retries are both already covered.
-/
namespace OrderService
open Planner

inductive Design
  /-- `SELECT` by key, then `INSERT` if absent. -/
  | checkThenInsert
  /-- `INSERT … ON CONFLICT DO NOTHING` on a unique key; read back on conflict. -/
  | upsert
  /-- `upsert` behind a read-through cache of completed keys. -/
  | cacheFirst
  /-- Claim the key in the cache with `SETNX`, then `INSERT`. -/
  | cacheArbiter
  deriving DecidableEq, Repr

/-- The operations worth pricing. Each is measured on the target hardware by
the recipe of the same name in `plan/units.toml`. -/
inductive Op
  /-- Accepting, routing and answering one HTTP request. -/
  | http
  /-- `SELECT` of one row by a unique key. -/
  | pgRead
  /-- A statement that commits a row, disk sync included. -/
  | pgCommit
  /-- An `INSERT` refused by the unique key, which commits nothing. -/
  | pgConflict
  | redisGet
  | redisSet
  deriving DecidableEq, Repr

def Op.all : List Op := [.http, .pgRead, .pgCommit, .pgConflict, .redisGet, .redisSet]

/-- Where a request handler is in its design's sequence of operations. -/
inductive Pc
  | start | absent | conflict | miss | claimed | stored | done
  deriving DecidableEq, Repr

structure State where
  /-- Order rows that exist for the key. -/
  orders : Nat := 0
  cached : Bool := false
  /-- Some client has been told its order was placed. -/
  acked : Bool := false
  pc : Nat → Pc := fun _ => .start

/-- One atomic store operation of a handler: where it goes next, which
operation it performed, and its effect on the stores. -/
def handler : Design → Pc → State → Option (Pc × Op × State)
  | .checkThenInsert, .start, s =>
    some (if s.orders = 0 then .absent else .done, .pgRead, s)
  | .checkThenInsert, .absent, s =>
    some (.done, .pgCommit, { s with orders := s.orders + 1 })
  | .upsert, .start, s =>
    some (if s.orders = 0 then (.done, .pgCommit, { s with orders := 1 })
      else (.conflict, .pgConflict, s))
  | .upsert, .conflict, s => some (.done, .pgRead, s)
  | .cacheFirst, .start, s =>
    some (if s.cached then .done else .miss, .redisGet, s)
  | .cacheFirst, .miss, s =>
    some (if s.orders = 0 then (.stored, .pgCommit, { s with orders := 1 })
      else (.conflict, .pgConflict, s))
  | .cacheFirst, .conflict, s => some (.stored, .pgRead, s)
  | .cacheFirst, .stored, s => some (.done, .redisSet, { s with cached := true })
  | .cacheArbiter, .start, s =>
    some (if s.cached then .done else .claimed, .redisSet, { s with cached := true })
  | .cacheArbiter, .claimed, s =>
    some (.done, .pgCommit, { s with orders := s.orders + 1 })
  | _, _, _ => none

/-- Action `i` lets request `i` perform its next operation. -/
def system (d : Design) : System State Nat where
  init := {}
  step s i := (handler d (s.pc i) s).map fun (pc, _, s') =>
    { s' with pc := fun j => if j = i then pc else s.pc j, acked := s.acked || pc == .done }

/-- At most one order exists, and it exists if any client was told so. -/
def Safe (s : State) : Prop := s.orders ≤ 1 ∧ (s.acked → s.orders = 1)

instance : DecidablePred Safe := fun _ => inferInstanceAs (Decidable (_ ∧ _))

/-! ## Correctness -/

/-- The designs proven safe below. -/
def verified : List Design := [.upsert, .cacheFirst]

/-- `Safe`, strengthened until every step preserves it. -/
private def Inv (s : State) : Prop :=
  s.orders ≤ 1 ∧ (s.acked → s.orders = 1) ∧ (s.cached → s.orders = 1) ∧
    ∀ i, s.pc i = .conflict ∨ s.pc i = .stored ∨ s.pc i = .done → s.orders = 1

theorem safe {d : Design} (hd : d ∈ verified) :
    ∀ s, (system d).Reachable s → Safe s := by
  suffices ∀ s, (system d).Reachable s → Inv s from fun s h => ⟨(this s h).1, (this s h).2.1⟩
  apply System.invariant
  · simp [Inv, system]
  · intro s i s' ⟨h1, h2, h3, h4⟩ hstep
    have h4i := h4 i
    simp only [verified, List.mem_cons, List.not_mem_nil, or_false] at hd
    by_cases ho : s.orders = 0 <;> by_cases hc : s.cached = true <;>
      rcases hd with rfl | rfl <;> cases hpc : s.pc i <;>
      simp [system, handler, hpc, ho, hc] at hstep h4i <;> subst hstep <;>
      refine ⟨?_, ?_, ?_, fun j => ?_⟩ <;> (try by_cases hj : j = i) <;> simp_all <;> omega

/-! ## Cost -/

/-- An upper bound on the operations a request still has ahead of it. -/
def Pc.remaining : Pc → Nat
  | .start => 4 | .miss => 3 | .conflict => 2 | .absent | .claimed | .stored => 1 | .done => 0

/-- Under any interleaving a request performs at most four operations. -/
theorem handler_progress {d pc s pc' c s'} (h : handler d pc s = some (pc', c, s')) :
    pc'.remaining < pc.remaining := by
  by_cases ho : s.orders = 0 <;> by_cases hc : s.cached = true <;>
    cases d <;> cases pc <;> simp [handler, ho, hc] at h <;>
    obtain ⟨rfl, -, -⟩ := h <;> simp [Pc.remaining]

/-- The store operations of one request served with no other in flight. -/
def serve (d : Design) (s : State) : Nat → Path Op × State
  | 0 => ([], s)
  | fuel + 1 =>
    match handler d (s.pc 0) s with
    | none => ([], s)
    | some (pc, op, s') =>
      let (rest, final) := serve d { s' with pc := fun _ => pc } fuel
      (op :: rest, final)

/-- The first request for a key. -/
def freshPath (d : Design) : Path Op := .http :: (serve d {} 4).1

/-- A retry once the first request has completed. -/
def duplicatePath (d : Design) : Path Op :=
  .http :: (serve d { (serve d {} 4).2 with pc := fun _ => .start } 4).1

/-- On any hardware, a first request costs the cached design at least what it
costs the plain one: the cache can only pay for itself on retries. -/
theorem fresh_upsert_le_cacheFirst (price : Prices Op) :
    (freshPath .upsert).time price ≤ (freshPath .cacheFirst).time price :=
  Path.time_le_of_sublist price (by decide)

end OrderService
```

Running the model with no argument printed:

| Design | Verdict | First request | Retry |
|---|---|---|---|
| `checkThenInsert` | refuted by `[0, 1, 0, 1]`: both requests read "absent", both insert | | |
| `upsert` | proven | `http, pgCommit` | `http, pgConflict, pgRead` |
| `cacheFirst` | proven | `http, redisGet, pgCommit, redisSet` | `http, redisGet` |
| `cacheArbiter` | refuted by `[0, 1]`: a retry is acknowledged before the order exists | | |

## `plan/model/Main.lean`

The executable: the report, `predict` and `check`.

```lean
import Planner.Interface
import OrderService

open Lean Planner OrderService

deriving instance ToJson for Op, Design

/-- What the stress test saw for one idempotency key. -/
structure Observation where
  key : String
  orders : Nat
  acked : Bool
  deriving FromJson

/-- Every design's verdict, and the path each case of the workload takes. -/
def report : IO Unit :=
  let designs := [Design.checkThenInsert, .upsert, .cacheFirst, .cacheArbiter]
  IO.println <| toJson <| designs.map fun d => Json.mkObj [
    ("design", toJson d),
    ("verdict", toJson <| (system d).verdict (decide (d ∈ verified)) [0, 1] (decide <| Safe ·) 6),
    ("paths", Json.mkObj [
      ("fresh", toJson (freshPath d)), ("duplicate", toJson (duplicatePath d))])]

/-- Rank the proven designs for the user's metric, a latency percentile under
a workload of first requests and retries. Requests are sequential store
operations with no shared hot row, so two rules apply: the workload mean, and
for the tail the slowest case at 99th-percentile prices. Reads one line of
JSON holding the probe's `prices` and the user's `requirements`. -/
def predict : IO Unit := do
  let input ← IO.ofExcept (Json.parse (← (← IO.getStdin).getLine))
  let rows ← IO.ofExcept do
    let prices ← input.getObjVal? "prices"
    let mean ← Prices.ofJson Op.all "mean" prices
    let p99 ← Prices.ofJson Op.all "p99" prices
    let target ← need input ["requirements", "metric", "target"] 1e9
    let fresh ← need input ["requirements", "workload", "fresh"] 1000
    let duplicate ← need input ["requirements", "workload", "duplicate"] 1000
    pure <| verified.map fun d =>
      let workload : Workload Op := [(fresh, freshPath d), (duplicate, duplicatePath d)]
      (workload.worst p99, workload.mean mean, target, d)
  IO.println <| toJson <| (rows.mergeSort (·.1 ≤ ·.1)).map fun (tail, mean, target, d) =>
    Json.mkObj [("design", toJson d), ("meanNs", mean), ("p99BoundNs", tail),
      ("targetNs", target), ("meetsTarget", decide (tail ≤ target))]

/-- Read observations as one line of JSON; print the keys that violate `Safe`. -/
def check : IO Unit := do
  let line ← (← IO.getStdin).getLine
  let observations : Array Observation ← IO.ofExcept (Json.parse line >>= fromJson?)
  IO.println <| toJson <| observations.filterMap fun o =>
    if Safe { orders := o.orders, acked := o.acked } then none else some o.key

def main : List String → IO Unit
  | ["predict"] => predict
  | ["check"] => check
  | _ => report
```

### Reading facts of the machine and the data

The order service's rules need none. A model whose resources depend on them
takes them as arguments and reads them in `predict`, as this throughput model
of an inventory service did:

```lean
/-- What requests queue for when the backend shares a machine of `cores`
cores with both stores, and traffic falls on `hotItems` items.

- `hotRows`: a committing `UPDATE` holds its item's row lock until the commit
  is durable. Traffic is taken to fall equally on the hot items, which
  together serve as that many one-at-a-time locks.
- `connections`: every Postgres statement holds one of the pool's connections
  for as long as it runs. The designs size the pool at four per core.
- `redis`: Redis executes commands on a single thread.
- `cores`: every unit is charged to the cores for its whole duration. -/
def resources (cores hotItems : Nat) : List (Resource Op) := [
  { name := "hotRows", servers := hotItems, uses := (· == .pgCommit) },
  { name := "connections", servers := 4 * cores,
    uses := ([.pgRead, .pgCommit, .pgRefused].contains ·) },
  { name := "redis", servers := 1, uses := ([.redisGet, .redisSet, .redisScript].contains ·) },
  { name := "cores", servers := cores, uses := fun _ => true }]

def predict : IO Unit := do
  let input ← IO.ofExcept (Json.parse (← (← IO.getStdin).getLine))
  let rows ← IO.ofExcept do
    let price ← input.getObjVal? "prices" >>= Prices.ofJson Op.all "mean"
    let target ← need input ["requirements", "metric", "target"]
    let applied ← need input ["requirements", "load", "rate"]
    let available ← need input ["requirements", "workload", "available"] 1000
    let soldOut ← need input ["requirements", "workload", "soldOut"] 1000
    let resources :=
      resources (← need input ["machine", "cores"]) (← need input ["requirements", "data", "hot_items"])
    pure <| verified.map fun d =>
      let workload : Workload Op := [(available, availablePath d), (soldOut, soldOutPath d)]
      let capacities := resources.filterMap fun r => (r.name, ·) <$> r.capacity price workload
      let capacity := (capacities.map (·.2)).min?.getD 0
      (capacity, Json.mkObj [("design", toJson d),
        ("resourcesPerSecond", Json.mkObj (capacities.map fun (name, rate) => (name, toJson rate))),
        ("capacityPerSecond", toJson capacity),
        ("sustainedPerSecond", toJson (min applied capacity)),
        ("targetPerSecond", toJson target),
        ("meetsTarget", resources.all (·.sustains price workload target))])
  IO.println <| toJson <| (rows.mergeSort (·.1 ≥ ·.1)).map (·.2)
```

## `plan/units.toml`

One recipe per unit, named as in the model. The remaining units follow the
same two patterns; [units.md](units.md) has more.

```toml
# How to price each unit of the order-service model on the machine the backend
# will run on. Needs $POSTGRES (URI of a scratch database) and $REDIS (URI).
# Every recipe uses one client, matching the model's uncontended paths.

setup = '''
psql "$POSTGRES" --quiet <<'SQL'
DROP TABLE IF EXISTS probe_orders;
CREATE TABLE probe_orders (id bigserial PRIMARY KEY, key text NOT NULL UNIQUE);
INSERT INTO probe_orders (key) SELECT generate_series(1, 1000000)::text;
SQL
'''

[http]
measures = "accepting, decoding and answering a request, at the agreed 500 requests per second"
unit = "ns"
run = '''
go build -o "${TMPDIR:-/tmp}/noop" units/noop/main.go
PORT=18080 "${TMPDIR:-/tmp}/noop" & trap "kill $!" EXIT
sleep 1
echo '{"method": "PUT", "url": "http://127.0.0.1:18080/orders/k", "body": "e30="}' |
  vegeta attack -format=json -rate=500 -duration=5s | vegeta report -type=json |
  jq '{mean: .latencies.mean, p50: .latencies["50th"], p99: .latencies["99th"]}'
'''

[pgRead]
measures = "SELECT of one row by its unique key, in a table of a million rows"
unit = "us"
run = '''
log=$(mktemp -d)
pgbench "$POSTGRES" --no-vacuum --time=5 --log --log-prefix="$log/tx" --file=/dev/stdin >/dev/null <<'SQL'
\set key random(1, 1000000)
SELECT id FROM probe_orders WHERE key = :key::text;
SQL
awk '{print $3}' "$log"/tx.*
'''
```

`units/noop/main.go` is a server that does everything the backend does for a
request except touch a store, so that timing it prices `http` alone:

```go
// A server that does everything the order service does for a request except
// touch a store, so that timing it prices the `http` unit alone.
package main

import (
	"encoding/json"
	"log"
	"net/http"
	"os"
)

func main() {
	http.HandleFunc("PUT /orders/{key}", func(w http.ResponseWriter, r *http.Request) {
		var body json.RawMessage
		if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
			http.Error(w, err.Error(), http.StatusBadRequest)
			return
		}
		json.NewEncoder(w).Encode(map[string]int64{"id": 1})
	})
	log.Fatal(http.ListenAndServe(":"+os.Getenv("PORT"), nil))
}
```

## `plan/suite/suite.toml`

```toml
# How a submitted backend is built and started. It must listen on $PORT,
# answer GET /health once it is ready, use the Postgres database at
# $DATABASE_URL and the Redis at $REDIS_URL, and keep its orders in a table
# `orders` with a column `idempotency_key`.
build = ["go", "build", "-o", "server", "."]
start = ["./server"]

# Checks observations against the invariant proven in the Lean model.
oracle = ["lake", "-d", "../model", "exe", "model", "check"]

# The builder gets the verdict of these, never their text or their traces.
hidden = ["test_stress.py"]

# What `conftest.py` and the tests import beyond pytest and Hypothesis.
requires = ["httpx", "psycopg[binary]"]
```

## `plan/suite/conftest.py`

The plugin gives a suite `suite`, `requirements`, `build` and `oracle`.
Everything that knows this is an HTTP service in front of Postgres is here.
It needs `$POSTGRES` and `$REDIS`, the URIs the recipes also use.

```python
import base64
import itertools
import json
import os
import secrets
import socket
import subprocess
import time

import httpx
import psycopg
import pytest
from psycopg.conninfo import make_conninfo


@pytest.fixture(scope="session")
def database():
    """A connection to a fresh database that lives for this run only."""
    admin, name = os.environ["POSTGRES"], f"planner_{secrets.token_hex(4)}"
    with psycopg.connect(admin, autocommit=True) as server:
        server.execute(f"CREATE DATABASE {name}")
        with psycopg.connect(make_conninfo(admin, dbname=name), autocommit=True) as connection:
            yield connection
        server.execute(f"DROP DATABASE {name} WITH (FORCE)")


class Backend:
    def __init__(self, command, build, database_url):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        self.url = f"http://127.0.0.1:{port}"
        env = os.environ | {"PORT": str(port), "DATABASE_URL": database_url,
                            "REDIS_URL": os.environ["REDIS"]}
        self._start = lambda: subprocess.Popen(command, cwd=build, env=env)
        self.start()

    def start(self):
        self.process = self._start()
        for _ in range(100):
            try:
                if httpx.get(self.url + "/health").is_success:
                    return
            except httpx.TransportError:
                time.sleep(0.1)
        raise RuntimeError("the backend did not become healthy within 10 seconds")

    def restart(self):
        """Crash the backend with SIGKILL and bring it back."""
        self.process.kill()
        self.process.wait()
        self.start()


@pytest.fixture(scope="session")
def backend(suite, build, database):
    url = make_conninfo(os.environ["POSTGRES"], dbname=database.info.dbname)
    backend = Backend(suite["start"], build, url)
    yield backend
    backend.process.kill()


@pytest.fixture
def attack(backend, tmp_path):
    """Send each `(method, path, body)` once at a constant `rate` per second with
    vegeta, which is open-loop, optionally calling `during` meanwhile. Returns
    the per-request results and vegeta's report. Pushed past what it can
    sustain vegeta sends fewer requests than it was given, so compare with the
    results, never with a count."""
    runs = itertools.count()

    def attack(targets, rate, during=None):
        targets_file, output = (tmp_path / f"{kind}{next(runs)}" for kind in ("targets", "results"))
        targets_file.write_text("".join(
            json.dumps({"method": method, "url": backend.url + path,
                        "body": base64.b64encode(body).decode(),
                        "header": {"Content-Type": ["application/json"]}}) + "\n"
            for method, path, body in targets))
        vegeta = subprocess.Popen(
            ["vegeta", "attack", "-format=json", f"-targets={targets_file}", f"-output={output}",
             f"-rate={rate}", f"-duration={len(targets) / rate}s", "-redirects=-1"])
        if during:
            during()
        vegeta.wait()

        def read(*command):
            return subprocess.run(["vegeta", *command, str(output)],
                                  check=True, capture_output=True, text=True).stdout

        results = [json.loads(line) for line in read("encode", "-to=json").splitlines()]
        return results, json.loads(read("report", "-type=json"))

    return attack
```

## `plan/suite/test_functional.py`

```python
import httpx
from hypothesis import given, settings
from hypothesis import strategies as st


@settings(max_examples=25, deadline=None)
@given(keys=st.lists(st.sampled_from("abcdef"), min_size=1, max_size=20))
def test_a_key_always_maps_to_its_own_order(backend, keys):
    ids = {}
    for key in keys:
        response = httpx.put(f"{backend.url}/orders/{key}", json={"item": "book"})
        assert response.is_success
        assert ids.setdefault(key, response.json()["id"]) == response.json()["id"]
    assert len(set(ids.values())) == len(ids)
```

## `plan/suite/test_stress.py`

```python
import random
import time

BODY = b'{"item": "book"}'


def put(key):
    return ("PUT", f"/orders/{key}", BODY)


def test_races_and_a_crash_never_break_the_invariant(backend, attack, database, oracle):
    """Eight simultaneous requests per key, with the backend killed mid-run."""
    keys = [f"race-{i // 8}" for i in range(16_000)]

    def crash():
        time.sleep(2)
        backend.restart()

    results, _ = attack([put(key) for key in keys], rate=4000, during=crash)
    acked = {r["url"].rsplit("/", 1)[1] for r in results if 200 <= r["code"] < 300}
    rows = dict(database.execute(
        "SELECT idempotency_key, count(*) FROM orders"
        " WHERE idempotency_key LIKE 'race-%' GROUP BY 1"))
    assert acked, "no request succeeded"
    assert oracle([{"key": key, "orders": rows.get(key, 0), "acked": key in acked}
                   for key in set(keys)]) == []


def test_meets_the_metric_under_the_agreed_load(backend, attack, requirements, record_property):
    rng = random.Random(0)
    total = sum(requirements.workload.values())
    keys = []
    for i in range(requirements.load.rate * requirements.load.seconds):
        retry = keys and rng.random() < requirements.workload["duplicate"] / total
        keys.append(rng.choice(keys) if retry else f"load-{i}")

    # Warm up first: the metric is for steady state, not a backend that has just started.
    attack([put(f"warm-{i}") for i in range(requirements.load.rate)], rate=requirements.load.rate)
    _, report = attack([put(key) for key in keys], rate=requirements.load.rate)
    measured = {
        "mean": report["latencies"]["mean"] / 1e9,
        "p50": report["latencies"]["50th"] / 1e9,
        "p99": report["latencies"]["99th"] / 1e9,
        "throughput": report["throughput"],
    }
    for name, value in measured.items():
        record_property(name, value)
    assert report["success"] == 1, report["errors"]
    assert requirements.metric.met_by(measured), measured
```

Things other suites needed that this one does not:

- A system that is not an HTTP service has no ready load tool. One suite, for
  a storage engine over a binary protocol, wrote its generator as a small
  native program in `plan/suite/load/`, built by a fixture, with the answer
  checking inside it; and measured it first against the plan's `noop` server
  to learn its floor.
- Whatever a suite builds, such as its load tool, is built into a temporary
  directory and never into the suite, or the seal would change.
- A load that is more than a rate and a duration declares the rest in
  `[load]`, as `connections = 128`, and the suite reads it from
  `requirements.load`.
- Where the right answer to a request is a refusal, such as a 409 for a
  sold-out item, count correct answers yourself; the load generator's own
  throughput figure counts only 2xx.
- A cache outlives the run's database. Put a per-run random prefix on every
  key so that one run cannot read another's entries.
