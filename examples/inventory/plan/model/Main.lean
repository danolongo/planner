import Lean.Data.Json
import Inventory

open Lean Inventory

deriving instance ToJson for Planner.Cost, Design

/-- What the stress test saw for one item. -/
structure Observation where
  sku : String
  /-- The stock `PUT` set before the load. -/
  initial : Nat
  /-- The stock in Postgres after it. -/
  stock : Int
  /-- Units in the reservations answered 200. -/
  acked : Nat
  deriving FromJson

/-- Every design's verdict and costs, as JSON for the ranking step. -/
def report : IO Unit :=
  let designs := [Design.checkThenDecrement, .readThenWrite, .conditionalUpdate, .soldOutFlag,
    .writeBehind]
  IO.println <| toJson <| designs.map fun d => Json.mkObj [
    ("design", toJson d),
    ("proved", decide (d ∈ verified)),
    ("counterexample", toJson <| (system d 1 fun _ => 1).refute [0, 1] (decide <| Safe 1 ·) 6),
    ("costs", Json.mkObj [
      ("available", toJson (availableCost d)), ("soldOut", toJson (soldOutCost d))])]

/-- Read observations as one line of JSON; print the items that violate `Safe`. -/
def check : IO Unit := do
  let line ← (← IO.getStdin).getLine
  let observations : Array Observation ← IO.ofExcept (Json.parse line >>= fromJson?)
  IO.println <| toJson <| observations.filterMap fun o =>
    if Safe o.initial { stock := o.stock, counter := o.stock, acked := o.acked } then none
    else some o.sku

def main : List String → IO Unit
  | ["check"] => check
  | _ => report
