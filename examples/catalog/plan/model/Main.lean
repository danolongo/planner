import Planner.Interface
import Catalog

open Lean Planner Catalog

deriving instance ToJson for Work, Design, Op, Action

/-- What the stress test saw for one product once its requests had finished:
the last price it was acknowledged to have, and the price a read then returned. -/
structure Observation where
  key : String
  price : Nat
  read : Nat
  deriving FromJson

/-- Every design's verdict, and the path each case of the workload takes. -/
def report : IO Unit :=
  let designs := [Design.noCache, .cacheAside, .lease, .leaseFlush]
  let actions := [Action.step 1 (.put 1), .step 0 .get, .crash]
  IO.println <| toJson <| designs.map fun d => Json.mkObj [
    ("design", toJson d),
    ("proved", decide (d ∈ verified)),
    ("counterexample", toJson <| (system d).refute actions (decide <| Safe ·) 6),
    ("paths", Json.mkObj [
      ("hit", toJson (hitPath d)), ("miss", toJson (missPath d)), ("update", toJson (updatePath d))])]

/-- Rank the proven designs for the user's metric: 99th-percentile latency at
a given rate, under a workload of hits, misses and updates.

- `Workload.worst` at 99th-percentile prices bounds the tail. It fits because
  a request is a short sequence of store operations and no product is hot, so
  no request waits on another's row. By the rule's own counting the sum of
  `n` such prices bounds the `100 - n`th percentile of a case: across this
  workload that is about the 98th, the nearest the probe's statistics allow.
- `Resource.queued` adds what the rate costs. Requests arrive independently
  and share the two `stores`; a design that saturates one cannot hold the rate
  at all, and otherwise the mean latency includes the mean wait for each.

Left out: the tail of the waiting time, which only the mean accounts for; the
cores, which the backend and both stores share; reads that find another
request's lease in the slot; and how the hit share itself depends on the
design. Reads one line of JSON holding the probe's `prices` and the user's
`requirements`. -/
def predict : IO Unit := do
  let input ← IO.ofExcept (Json.parse (← (← IO.getStdin).getLine))
  let rows ← IO.ofExcept do
    let prices ← input.getObjVal? "prices"
    let requirements ← input.getObjVal? "requirements"
    let mean ← Prices.ofJson Work.all "mean" prices
    let p99 ← Prices.ofJson Work.all "p99" prices
    let agreed table name factor :=
      requirements.getObjVal? table >>= (·.getObjVal? name) >>= scaled factor
    let target ← agreed "metric" "target" 1e9
    let rate ← agreed "load" "rate" 1
    let (hit, miss, update) :=
      (← agreed "workload" "hit" 1000, ← agreed "workload" "miss" 1000, ← agreed "workload" "update" 1000)
    pure <| verified.map fun d =>
      let workload : Workload Work := [(hit, hitPath d), (miss, missPath d), (update, updatePath d)]
      let waits := stores.mapM fun store =>
        (store.queued mean workload rate).map (· - store.demand mean workload)
      (workload.worst p99, waits.map (workload.mean mean + ·.sum), target, d)
  IO.println <| toJson <| (rows.mergeSort (·.1 ≤ ·.1)).map fun (tail, mean, target, d) =>
    Json.mkObj [("design", toJson d), ("p99BoundNs", tail), ("meanAtRateNs", toJson mean),
      ("targetNs", target), ("meetsTarget", decide (tail ≤ target) && mean.isSome)]

/-- Read observations as one line of JSON; print the keys that violate `Safe`. -/
def check : IO Unit := do
  let line ← (← IO.getStdin).getLine
  let observations : Array Observation ← IO.ofExcept (Json.parse line >>= fromJson?)
  IO.println <| toJson <| observations.filterMap fun o =>
    if Safe { db := o.price, cached := some o.read } then none else some o.key

def main : List String → IO Unit
  | ["predict"] => predict
  | ["check"] => check
  | _ => report
