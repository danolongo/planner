import Lean.Data.Json
import OrderService

open Lean OrderService

deriving instance ToJson for Planner.Cost, Design

/-- What the stress test saw for one idempotency key. -/
structure Observation where
  key : String
  orders : Nat
  acked : Bool
  deriving FromJson

/-- Every design's verdict and costs, as JSON for the ranking step. -/
def report : IO Unit :=
  let designs := [Design.checkThenInsert, .upsert, .cacheFirst, .cacheArbiter]
  IO.println <| toJson <| designs.map fun d => Json.mkObj [
    ("design", toJson d),
    ("proved", decide (d ∈ verified)),
    ("counterexample", toJson <| (system d).refute [0, 1] (decide <| Safe ·) 6),
    ("costs", Json.mkObj [
      ("fresh", toJson (freshCost d)), ("duplicate", toJson (duplicateCost d))])]

/-- Read observations as one line of JSON; print the keys that violate `Safe`. -/
def check : IO Unit := do
  let line ← (← IO.getStdin).getLine
  let observations : Array Observation ← IO.ofExcept (Json.parse line >>= fromJson?)
  IO.println <| toJson <| observations.filterMap fun o =>
    if Safe { orders := o.orders, acked := o.acked } then none else some o.key

def main : List String → IO Unit
  | ["check"] => check
  | _ => report
