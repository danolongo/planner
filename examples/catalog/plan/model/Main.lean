import Planner.Core
import Lean.Data.Json
import Catalog

open Lean Catalog

deriving instance ToJson for Planner.Cost, Design, Op, Action

/-- What the stress test saw for one product once its requests had finished:
the last price it was acknowledged to have, and the price a read then returned. -/
structure Observation where
  key : String
  price : Nat
  read : Nat
  deriving FromJson

/-- Every design's verdict and costs, as JSON for the ranking step. -/
def report : IO Unit :=
  let designs := [Design.noCache, .cacheAside, .lease, .leaseFlush]
  let actions := [Action.step 1 (.put 1), .step 0 .get, .crash]
  IO.println <| toJson <| designs.map fun d => Json.mkObj [
    ("design", toJson d),
    ("proved", decide (d ∈ verified)),
    ("counterexample", toJson <| (system d).refute actions (decide <| Safe ·) 6),
    ("costs", Json.mkObj [
      ("hit", toJson (hitCost d)), ("miss", toJson (missCost d)), ("update", toJson (updateCost d))])]

/-- Read observations as one line of JSON; print the keys that violate `Safe`. -/
def check : IO Unit := do
  let line ← (← IO.getStdin).getLine
  let observations : Array Observation ← IO.ofExcept (Json.parse line >>= fromJson?)
  IO.println <| toJson <| observations.filterMap fun o =>
    if Safe { db := o.price, cached := some o.read } then none else some o.key

def main : List String → IO Unit
  | ["check"] => check
  | _ => report
