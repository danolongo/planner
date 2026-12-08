# Worked example: an idempotent order service

A complete plan to imitate, file by file. It was built and measured; what the
measurements showed is in the plugin's `docs/examples/`.
`tests/test_example.py` builds the listings under `plan/model/` against the
core, runs the report and checks it against the verdicts shown here.

The brief: `PUT /orders/{key}` must create exactly one order however often
it is retried, and the user wants the 99th-percentile latency under 20 ms at
500 requests a second.

## `plan/suite/requirements.toml`

```toml
# Agreed with the user during the grill phase.

# The faults the system must survive, by the names the model gives their actions.
faults = ["crash", "lost answer", "cache emptied"]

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
In the model: all three, as the actions `crash`, `lost answer` and
`cache emptied`.

## What the suite produces
All three faults: it kills the server mid-run, empties Redis mid-run, and
retries every key once after both, as a client does whose answer was lost.

## What the suite observes
Besides the answers, the Postgres table `orders`, with a row per order:
`idempotency_key` (text) and `id`, the `id` the answers show.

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

`PLANNER planner.rank copy plan/model` copies the core into
`plan/model/core`, as the skill's phase 2 says.

```toml
name = "model"
defaultTargets = ["model"]

[[require]]
name = "planner"
path = "core"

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
The idempotent write path of an order service: `PUT /orders/{key}` must
create exactly one order however often it is retried.

The model follows a single key, since keys do not interact. Requests for it
arrive at any time, the first and retries alike, and every handler step is one
atomic operation against a store; the scheduler interleaves the steps of every
request in flight. The faults the contract agrees on are actions of their own.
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
  /-- Claim the key in the cache with `SET … NX GET`, then `INSERT`. -/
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

instance : Units Op where
  all := [.http, .pgRead, .pgCommit, .pgConflict, .redisGet, .redisSet]
  complete u := by cases u <;> decide

/-- Where a request handler is in its design's sequence of operations. -/
inductive Pc
  | start | absent | conflict | miss | claimed | stored | done
  deriving DecidableEq, Hashable, Repr

/-- A request in flight, and the id of the order it will answer with once it
knows it. -/
structure Request where
  pc : Pc := .start
  id : Nat := 0
  deriving DecidableEq, Hashable

/-- What the stores hold for the key. -/
structure Store where
  /-- Order rows for the key, whose ids are `1` to `orders`, oldest first. -/
  orders : Nat := 0
  /-- The order id the cache holds for the key. -/
  cached : Option Nat := none
  deriving DecidableEq, Hashable

structure State where
  store : Store := {}
  inFlight : List Request := []
  /-- The ids answers have shown. -/
  shown : List Nat := []
  deriving DecidableEq, Hashable

/-- One atomic store operation of a handler: the request after it, the
operation it performed, and the stores after it. A read by key finds the
oldest row, id `1`; a commit adds the row `orders + 1`. -/
def handler : Design → Request → Store → Option (Request × Op × Store)
  | .checkThenInsert, ⟨.start, _⟩, s =>
    some (if s.orders = 0 then ⟨.absent, 0⟩ else ⟨.done, 1⟩, .pgRead, s)
  | .checkThenInsert, ⟨.absent, _⟩, s =>
    some (⟨.done, s.orders + 1⟩, .pgCommit, { s with orders := s.orders + 1 })
  | .upsert, ⟨.start, _⟩, s =>
    some (if s.orders = 0 then (⟨.done, 1⟩, .pgCommit, { s with orders := 1 })
      else (⟨.conflict, 0⟩, .pgConflict, s))
  | .upsert, ⟨.conflict, _⟩, s => some (⟨.done, 1⟩, .pgRead, s)
  | .cacheFirst, ⟨.start, _⟩, s =>
    some ((s.cached.map (⟨.done, ·⟩)).getD ⟨.miss, 0⟩, .redisGet, s)
  | .cacheFirst, ⟨.miss, _⟩, s =>
    some (if s.orders = 0 then (⟨.stored, 1⟩, .pgCommit, { s with orders := 1 })
      else (⟨.conflict, 0⟩, .pgConflict, s))
  | .cacheFirst, ⟨.conflict, _⟩, s => some (⟨.stored, 1⟩, .pgRead, s)
  | .cacheFirst, ⟨.stored, id⟩, s => some (⟨.done, id⟩, .redisSet, { s with cached := id })
  | .cacheArbiter, ⟨.start, _⟩, s =>
    some <| match s.cached with
      | some id => (⟨.done, id⟩, .redisSet, s)
      | none => (⟨.claimed, s.orders + 1⟩, .redisSet, { s with cached := some (s.orders + 1) })
  | .cacheArbiter, ⟨.claimed, id⟩, s =>
    some (⟨.done, id⟩, .pgCommit, { s with orders := s.orders + 1 })
  | _, _, _ => none

inductive Action
  /-- A request for the key arrives: the first, or a client's retry. -/
  | arrive
  /-- Request `i` in flight performs its next operation, or answers if it is done. -/
  | advance (i : Nat)
  /-- The server is killed: every request in flight is gone. -/
  | crash
  /-- The answers of the requests that are done are lost, and their clients retry. -/
  | loseAnswers
  /-- The cache is emptied. -/
  | flushCache
  deriving Repr

def system (d : Design) : System State Action where
  init := {}
  step s
    | .arrive => some { s with inFlight := s.inFlight ++ [{}] }
    | .advance i => s.inFlight[i]?.bind fun r =>
      if r.pc = .done then
        some { s with inFlight := s.inFlight.eraseIdx i, shown := s.shown.insert r.id }
      else (handler d r s.store).map fun (r', _, store) =>
        { s with store, inFlight := s.inFlight.set i r' }
    | .crash => some { s with inFlight := [] }
    | .loseAnswers =>
      some { s with inFlight := s.inFlight.map fun r => if r.pc = .done then {} else r }
    | .flushCache => some { s with store.cached := none }

/-- The contract's invariants: a key has at most one order, every answer shows
the same order, and an order that was answered is stored. -/
def Safe (s : State) : Prop :=
  s.store.orders ≤ 1 ∧ (∀ x ∈ s.shown, ∀ y ∈ s.shown, x = y) ∧
    ∀ x ∈ s.shown, 0 < x ∧ x ≤ s.store.orders

instance : DecidablePred Safe := fun _ => inferInstanceAs (Decidable (_ ∧ _))

/-- What every design is judged by: the invariant, the faults the contract
puts in the model by the names in the requirements, and when a request has
completed. -/
def spec : Spec State Action where
  faults := [("crash", .crash), ("lost answer", .loseAnswers), ("cache emptied", .flushCache)]
  ok := invariant% Safe
  done s := !s.shown.isEmpty

def model (d : Design) : Model State Action where
  system := system d
  moves s := .arrive :: (List.range s.inFlight.length).map .advance

/-! ## Correctness -/

/-- What a request's progress implies about the stores. -/
private def Good (orders : Nat) (r : Request) : Prop :=
  (r.pc = .conflict → orders = 1) ∧ (r.pc = .stored ∨ r.pc = .done → r.id = 1 ∧ orders = 1)

private theorem Good.mono {o o' : Nat} {r : Request} (h : Good o r) (le : o ≤ o') (le' : o' ≤ 1) :
    Good o' r :=
  ⟨fun hc => by have := h.1 hc; omega, fun hs => ⟨(h.2 hs).1, by have := (h.2 hs).2; omega⟩⟩

/-- `Safe`, strengthened until every step preserves it. -/
private def Inv (s : State) : Prop :=
  s.store.orders ≤ 1 ∧ (∀ x ∈ s.store.cached, x = 1 ∧ s.store.orders = 1) ∧
    (∀ x ∈ s.shown, x = 1 ∧ s.store.orders = 1) ∧ ∀ r ∈ s.inFlight, Good s.store.orders r

private theorem handler_inv {d : Design} {r r' : Request} {s s' : Store} {op : Op}
    (hd : d = .upsert ∨ d = .cacheFirst) (h : handler d r s = some (r', op, s'))
    (h1 : s.orders ≤ 1) (h2 : ∀ x ∈ s.cached, x = 1 ∧ s.orders = 1) (h3 : Good s.orders r) :
    s.orders ≤ s'.orders ∧ s'.orders ≤ 1 ∧ (∀ x ∈ s'.cached, x = 1 ∧ s'.orders = 1) ∧
      Good s'.orders r' := by
  obtain ⟨pc, id⟩ := r
  obtain ⟨orders, cached⟩ := s
  rcases hd with rfl | rfl <;> cases pc <;> cases cached <;> by_cases ho : orders = 0 <;>
    simp_all [handler, Good] <;> obtain ⟨rfl, -, rfl⟩ := h <;> simp_all <;> omega

theorem safe {d : Design} (hd : d = .upsert ∨ d = .cacheFirst) : spec.Safe (model d) := by
  suffices ∀ s, (system d).Reachable s → Inv s by
    intro s hs
    obtain ⟨h1, -, h3, -⟩ := this s hs
    exact decide_eq_true ⟨h1, fun x hx y hy => by rw [(h3 x hx).1, (h3 y hy).1],
      fun x hx => by have := h3 x hx; omega⟩
  refine (system d).invariant Inv (by simp [Inv, system]) ?_
  intro s a s' ⟨h1, h2, h3, h4⟩ hstep
  cases a with
  | arrive =>
    simp only [system, Option.some.injEq] at hstep; subst hstep
    refine ⟨h1, h2, h3, fun r hr => ?_⟩
    simp only [List.mem_append, List.mem_singleton] at hr
    rcases hr with hr | rfl
    · exact h4 r hr
    · simp [Good]
  | advance i =>
    obtain ⟨r, hr, hstep⟩ := Option.bind_eq_some_iff.mp hstep
    have hg := h4 r (List.mem_of_getElem? hr)
    split at hstep
    · simp only [Option.some.injEq] at hstep; subst hstep
      refine ⟨h1, h2, fun x hx => ?_, fun q hq => h4 q (List.mem_of_mem_eraseIdx hq)⟩
      rcases List.mem_insert_iff.mp hx with rfl | hx
      · exact hg.2 (.inr ‹_›)
      · exact h3 x hx
    · obtain ⟨⟨r', op, store⟩, hh, rfl⟩ := Option.map_eq_some_iff.mp hstep
      obtain ⟨le, h1', h2', hg'⟩ := handler_inv hd hh h1 h2 hg
      refine ⟨h1', h2', fun x hx => ⟨(h3 x hx).1, by have := (h3 x hx).2; dsimp only; omega⟩, fun q hq => ?_⟩
      rcases List.mem_or_eq_of_mem_set hq with hq | rfl
      · exact (h4 q hq).mono le h1'
      · exact hg'
  | crash =>
    simp only [system, Option.some.injEq] at hstep; subst hstep
    exact ⟨h1, h2, h3, by simp⟩
  | loseAnswers =>
    simp only [system, Option.some.injEq] at hstep; subst hstep
    refine ⟨h1, h2, h3, fun r hr => ?_⟩
    simp only [List.mem_map] at hr
    obtain ⟨r, hr, rfl⟩ := hr
    split
    · simp [Good]
    · exact h4 r hr
  | flushCache =>
    simp only [system, Option.some.injEq] at hstep; subst hstep
    exact ⟨h1, by simp, h3, h4⟩

/-! ## Cost -/

/-- An upper bound on the operations a request still has ahead of it. -/
def Pc.remaining : Pc → Nat
  | .start => 4 | .miss => 3 | .conflict => 2 | .absent | .claimed | .stored => 1 | .done => 0

/-- Under any interleaving a request performs at most four operations. -/
theorem handler_progress {d : Design} {r r' : Request} {s s' : Store} {op : Op}
    (h : handler d r s = some (r', op, s')) : r'.pc.remaining < r.pc.remaining := by
  obtain ⟨pc, id⟩ := r
  by_cases ho : s.orders = 0 <;> cases hc : s.cached <;>
    cases d <;> cases pc <;> simp [handler, ho, hc] at h <;>
    obtain ⟨rfl, -, -⟩ := h <;> simp [Pc.remaining]

/-- The operations of one request served with no other in flight, and the
stores it leaves behind. -/
def serve (d : Design) (r : Request) (s : Store) : Nat → Path Op × Store
  | 0 => ([], s)
  | fuel + 1 =>
    match handler d r s with
    | none => ([], s)
    | some (r', op, s') =>
      let (rest, final) := serve d r' s' fuel
      (op :: rest, final)

/-- The first request for a key. -/
def freshPath (d : Design) : Path Op := .http :: (serve d {} {} 4).1

/-- A retry once the first request has completed. -/
def duplicatePath (d : Design) : Path Op := .http :: (serve d {} (serve d {} {} 4).2 4).1

/-- On any hardware, a first request costs the cached design at least what it
costs the plain one: the cache can only pay for itself on retries. -/
theorem fresh_upsert_le_cacheFirst (price : Prices Op) :
    (freshPath .upsert).time price ≤ (freshPath .cacheFirst).time price :=
  Path.time_le_of_sublist price (by decide)

end OrderService
```

Running the model with the requirements printed:

| Design | Verdict | First request | Retry |
|---|---|---|---|
| `checkThenInsert` | refuted by two arrivals, then steps of requests `0, 1, 0, 1`: both read "absent", both insert | | |
| `upsert` | proven | `http, pgCommit` | `http, pgConflict, pgRead` |
| `cacheFirst` | proven | `http, redisGet, pgCommit, redisSet` | `http, redisGet` |
| `cacheArbiter` | refuted by two arrivals, then steps of requests `0, 1, 1`: the second finds the first's claim and answers with an order that is not stored | | |

The report also carries what a person needs to check each verdict. Above the
designs, the invariant they all share, as Lean prints its definition, and the
action of each fault; beside a proven design, the theorem and its statement:

```json
{"invariant": "OrderService.Safe : State → Prop :=\n  fun s =>\n  s.store.orders ≤ 1 ∧ …",
 "faults": {"crash": "crash", "lost answer": "loseAnswers", "cache emptied": "flushCache"},
 "designs": [{"design": "upsert",
   "verdict": {"verdict": "proven", "theorem": "OrderService.safe",
     "statement": "∀ {d : Design}, d = Design.upsert ∨ d = Design.cacheFirst → spec.Safe (model d)",
     "explored": 100000, "closed": false}, …}, …]}
```

The search explored its budget of states for the two proven designs without
closing: requests can keep arriving, so the space has no end. That is why the
verdict rests on the theorem, not on the search, and the theorem on `Safe`
saying what the contract's invariants say, which the user agreed to with the
definition in front of them.

## `plan/model/Main.lean`

The executable: the report and `predict`. It reads one line of JSON on
standard input: `{"requirements": …}` for the report, the question
`planner.rank` asks for `predict`.

```lean
import Planner.Interface
import OrderService

open Lean Planner OrderService

deriving instance ToJson for Op, Design, Action

def designs : List Design := [.checkThenInsert, .upsert, .cacheFirst, .cacheArbiter]

/-- The safety proof of each design that has one. -/
def proofs : (d : Design) → Option (Proof (spec.Safe (model d)))
  | .upsert => some (proof% safe (.inl rfl))
  | .cacheFirst => some (proof% safe (.inr rfl))
  | _ => none

/-- One line of JSON holding the user's `requirements`, and for `predict` the
probe's `prices`. -/
def input : IO Json := do IO.ofExcept (Json.parse (← (← IO.getStdin).getLine))

/-- The core's report on every design, with the path each case of the
workload takes. -/
def report : IO Unit := do
  IO.println (← IO.ofExcept (spec.report designs model proofs (extra := fun d =>
    [("paths", Json.mkObj [("fresh", toJson (freshPath d)), ("duplicate", toJson (duplicatePath d))])])
    (← input)))

/-- Rank the proven designs for the user's metric, a latency percentile under
a workload of first requests and retries. Requests are sequential store
operations with no shared hot row, so two rules apply: the workload mean, and
for the tail an estimate, the slowest case at 99th-percentile prices, shown
beside the target for the measurement to check. -/
def predict : IO Unit := do
  let input ← input
  let proven := designs.filter fun d => spec.verdict (model d) (proofs d) matches .proven ..
  let (target, rows) ← IO.ofExcept do
    let prices ← input.getObjVal? "prices"
    let mean ← Prices.ofJson "mean" prices
    let p99 ← Prices.ofJson "p99" prices
    let fresh ← need input ["requirements", "workload", "fresh"] 1000
    let duplicate ← need input ["requirements", "workload", "duplicate"] 1000
    let rows ← proven.mapM fun d => do
      let workload ← Workload.of [(fresh, freshPath d), (duplicate, duplicatePath d)]
      pure (workload.worst p99, workload.mean mean, d)
    pure ((← need input ["requirements", "metric", "target"] 1000000000), rows)
  IO.println <| toJson <| (rows.mergeSort (·.1 ≤ ·.1)).map fun (tail, mean, d) =>
    Json.mkObj [("design", toJson d), ("meanNs", mean), ("p99EstimateNs", tail),
      ("targetNs", target)]

/-- `audited%` fails the build if any code of the model could forge what the
report says. -/
def main : List String → IO Unit := audited% fun
  | ["predict"] => predict
  | _ => report
```

### Reading facts of the machine and the data

The order service's rules need none. A model whose resources depend on them
takes them as arguments and reads them in `predict`, as this throughput model
of an inventory service did. Its metric is a rate, so `sustains` decides
whether a design meets the target:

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
  let input ← input
  let proven := designs.filter fun d => spec.verdict (model d) (proofs d) matches .proven ..
  let rows ← IO.ofExcept do
    let price ← input.getObjVal? "prices" >>= Prices.ofJson "mean"
    let target ← need input ["requirements", "metric", "target"]
    let applied ← need input ["requirements", "load", "rate"]
    let available ← need input ["requirements", "workload", "available"] 1000
    let soldOut ← need input ["requirements", "workload", "soldOut"] 1000
    let resources :=
      resources (← need input ["machine", "cores"]) (← need input ["requirements", "data", "hot_items"])
    proven.mapM fun d => do
      let workload ← Workload.of [(available, availablePath d), (soldOut, soldOutPath d)]
      let capacities := resources.filterMap fun r => (r.name, ·) <$> r.capacity price workload
      let capacity := (capacities.map (·.2)).min?.getD 0
      pure (capacity, Json.mkObj [("design", toJson d),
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
# `orders` with columns `idempotency_key` and `id`, the id its answers show,
# as plan/contract.md says the suite observes.
build = ["go", "build", "-o", "server", "."]
start = ["./server"]
timeout = 600  # seconds for the whole suite

# The builder gets the verdict of these, never their text or their traces.
hidden = ["test_stress.py"]

# What `conftest.py` and the tests import beyond pytest.
requires = ["hypothesis", "httpx", "psycopg[binary]", "redis"]
```

## `plan/suite/conftest.py`

The plugin gives a suite `suite`, `requirements` and `build`.
Everything that knows this is an HTTP service in front of Postgres and Redis
is here.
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
import redis
from psycopg.conninfo import make_conninfo


@pytest.fixture(scope="session")
def prefix():
    """A prefix for this run's keys: the cache outlives the run's database."""
    return secrets.token_hex(4)


@pytest.fixture(scope="session")
def empty_cache():
    """Produces the fault `cache emptied`: everything in the Redis is gone."""
    with redis.Redis.from_url(os.environ["REDIS"]) as cache:
        yield cache.flushdb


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

ALPHABET = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-"
# Keys are sent after a prefix of nine characters, so that they stay within 64.
KEY = st.text(ALPHABET, min_size=1, max_size=55)
ITEM = st.text(st.characters(exclude_categories=["Cc", "Cs"]), min_size=1).filter(
    lambda item: len(item.encode()) <= 200)
NOT_AN_ORDER = st.one_of(
    st.none(), st.integers(), st.text(), st.lists(st.integers()), st.fixed_dictionaries({}),
    st.fixed_dictionaries({"item": st.one_of(st.none(), st.integers(), st.just(""), st.text(min_size=201))}))
NOT_A_KEY = st.one_of(st.text(ALPHABET, min_size=56, max_size=70), st.text("!$*,;@", min_size=1, max_size=8))


@settings(max_examples=25, deadline=None)
@given(key=KEY, items=st.lists(ITEM, min_size=1, max_size=5))
def test_every_request_for_a_key_gets_the_first_order_whatever_its_body(backend, prefix, key, items):
    ids = set()
    for item in items:
        response = httpx.put(f"{backend.url}/orders/{prefix}-{key}", json={"item": item})
        assert response.is_success
        ids.add(response.json()["id"])
    assert len(ids) == 1


@settings(max_examples=50, deadline=None)
@given(case=st.one_of(st.tuples(KEY, NOT_AN_ORDER), st.tuples(NOT_A_KEY, ITEM.map(lambda item: {"item": item}))))
def test_anything_not_accepted_is_a_400_and_stores_nothing(backend, database, prefix, case):
    key, body = f"{prefix}_{case[0]}", case[1]
    assert httpx.put(f"{backend.url}/orders/{key}", json=body).status_code == 400
    assert not database.execute("SELECT 1 FROM orders WHERE idempotency_key = %s", (key,)).fetchone()
```

## `plan/suite/test_stress.py`

```python
import base64
import json
import random
import time

BODY = b'{"item": "book"}'


def put(key):
    return ("PUT", f"/orders/{key}", BODY)


def test_races_and_every_fault_never_break_the_invariants(backend, attack, database, empty_cache, prefix):
    """Eight simultaneous requests per key, with Redis emptied and the backend
    killed mid-run, then every key retried once, as a client does whose answer
    was lost."""
    keys = [f"{prefix}-race-{i // 8}" for i in range(16_000)]

    def faults():
        time.sleep(1)
        empty_cache()
        time.sleep(1)
        backend.restart()

    results, _ = attack([put(key) for key in keys], rate=4000, during=faults)
    retried, _ = attack([put(key) for key in dict.fromkeys(keys)], rate=1000)
    shown = {}
    for r in results + retried:
        if 200 <= r["code"] < 300:
            key = r["url"].rsplit("/", 1)[1]
            shown.setdefault(key, set()).add(json.loads(base64.b64decode(r["body"]))["id"])
    stored = {}
    for key, order in database.execute(
            "SELECT idempotency_key, id FROM orders WHERE idempotency_key LIKE %s", (f"{prefix}-race-%",)):
        stored.setdefault(key, set()).add(order)
    assert shown, "no request succeeded"
    assert all(len(orders) == 1 for orders in stored.values()), "a key has two orders"
    assert all(len(ids) == 1 for ids in shown.values()), "answers for a key show different orders"
    assert all(ids <= stored.get(key, set()) for key, ids in shown.items()), "an answered order is not stored"


def test_meets_the_metric_under_the_agreed_load(backend, attack, requirements, prefix, record_property):
    rng = random.Random(0)
    total = sum(requirements.workload.values())
    keys = []
    for i in range(requirements.load.rate * requirements.load.seconds):
        retry = keys and rng.random() < requirements.workload["duplicate"] / total
        keys.append(rng.choice(keys) if retry else f"{prefix}-load-{i}")

    # Warm up first: the metric is for steady state, not a backend that has just started.
    attack([put(f"{prefix}-warm-{i}") for i in range(requirements.load.rate)], rate=requirements.load.rate)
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
- A cache outlives the run's database, which is why every key here carries
  the run's `prefix`: one run cannot read another's entries.
