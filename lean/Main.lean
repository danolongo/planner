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
    ("proved", decide (d ∈ verified)),
    ("counterexample", toJson <| (system d).refute [0, 1] (decide <| Safe ·) 6),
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
    let requirements ← input.getObjVal? "requirements"
    let mean ← Prices.ofJson Op.all "mean" prices
    let p99 ← Prices.ofJson Op.all "p99" prices
    let share name := requirements.getObjVal? "workload" >>= (·.getObjVal? name) >>= scaled 1000
    let target ← requirements.getObjVal? "metric" >>= (·.getObjVal? "target") >>= scaled 1e9
    let (fresh, duplicate) := (← share "fresh", ← share "duplicate")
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
