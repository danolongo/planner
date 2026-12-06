import Lean.Data.Json
import OrderService

open Lean OrderService

deriving instance ToJson for Planner.Cost, Design

/-- Report every design's verdict and costs as JSON for the ranking step. -/
def main : IO Unit :=
  let designs := [Design.checkThenInsert, .upsert, .cacheFirst, .cacheArbiter]
  IO.println <| toJson <| designs.map fun d => Json.mkObj [
    ("design", toJson d),
    ("proved", decide (d ∈ verified)),
    ("counterexample", toJson <| (system d).refute [0, 1] (decide <| Safe ·) 6),
    ("costs", Json.mkObj [
      ("fresh", toJson (freshCost d)), ("duplicate", toJson (duplicateCost d))])]
