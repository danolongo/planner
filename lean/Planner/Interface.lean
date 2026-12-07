import Lean.Data.Json
import Planner.Core
import Planner.Metric

/-! Reading what a model is handed: the probe's prices, the user's
requirements and the facts of the machine to predict for. -/
namespace Planner
open Lean

instance {α : Type} [ToJson α] : ToJson (System.Verdict α) where
  toJson
    | .proven => Json.mkObj [("verdict", "proven")]
    | .refuted trace => Json.mkObj [("verdict", "refuted"), ("counterexample", toJson trace)]
    | .unsettled searched => Json.mkObj [("verdict", "unsettled"), ("searched", searched)]

/-- A JSON number scaled to a natural: seconds to nanoseconds, shares to weights. -/
def scaled (factor : Float) (json : Json) : Except String Nat :=
  json.getNum?.map fun n => (n.toFloat * factor).round.toUInt64.toNat

/-- The number at `path` in what the model was handed, scaled to a natural: a
requirement such as `["requirements", "metric", "target"]`, or a fact a design
depends on such as `["machine", "cores"]`. A model never assumes a value it
was not handed: the error names what is missing, so that the user can be asked. -/
def need (input : Json) (path : List String) (factor : Float := 1) : Except String Nat :=
  (path.foldlM (·.getObjVal? ·) input >>= scaled factor).mapError fun _ =>
    s!"the model needs {".".intercalate path}, which it was not given"

/-- The probe's prices for a model's `units` at one statistic, such as `"mean"`
or `"p99"`. Fails if the probe did not measure one of them. -/
def Prices.ofJson {υ : Type} [ToJson υ] [BEq υ] (units : List υ) (statistic : String)
    (probe : Json) : Except String (Prices υ) := do
  let table ← units.mapM fun unit => do
    let price ← probe.getObjVal? (← (toJson unit).getStr?) >>= (·.getObjValAs? Nat statistic)
    pure (unit, price)
  pure fun unit => (table.lookup unit).getD 0

end Planner
