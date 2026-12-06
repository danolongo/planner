import Lean.Data.Json
import Planner.Metric

/-! Reading what the probe and the user's requirements hand to a model. -/
namespace Planner
open Lean

/-- A JSON number scaled to a natural: seconds to nanoseconds, shares to weights. -/
def scaled (factor : Float) (json : Json) : Except String Nat :=
  json.getNum?.map fun n => (n.toFloat * factor).round.toUInt64.toNat

/-- The probe's prices for a model's `units` at one statistic, such as `"mean"`
or `"p99"`. Fails if the probe did not measure one of them. -/
def Prices.ofJson {υ : Type} [ToJson υ] [BEq υ] (units : List υ) (statistic : String)
    (probe : Json) : Except String (Prices υ) := do
  let table ← units.mapM fun unit => do
    let price ← probe.getObjVal? (← (toJson unit).getStr?) >>= (·.getObjValAs? Nat statistic)
    pure (unit, price)
  pure fun unit => (table.lookup unit).getD 0

end Planner
