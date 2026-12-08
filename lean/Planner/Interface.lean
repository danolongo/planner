import Lean.Data.Json
import Planner.Core
import Planner.Metric

/-! Reading what a model is handed: the probe's prices, the user's
requirements and the facts of the machine to predict for. -/
namespace Planner
open Lean

instance {σ α : Type} {m : Model σ α} [ToJson α] : ToJson (Verdict m) where
  toJson
    | .refuted trace => Json.mkObj [("verdict", "refuted"), ("counterexample", toJson trace)]
    | .vacuous explored closed =>
      Json.mkObj [("verdict", "vacuous"), ("explored", explored), ("closed", closed)]
    | .proven _ => Json.mkObj [("verdict", "proven")]
    | .unsettled explored closed =>
      Json.mkObj [("verdict", "unsettled"), ("explored", explored), ("closed", closed)]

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

/-- Fails naming each fault the requirements agree on that the model does not
declare: a fault missing from the model is one nothing was proven about. -/
def Model.declares {σ α : Type} (m : Model σ α) (input : Json) : Except String Unit := do
  let agreed ← (input.getObjVal? "requirements" >>= (·.getObjValAs? (List String) "faults")).mapError
    fun _ => "the model needs requirements.faults, which it was not given"
  match agreed.filter (!(m.faults.map (·.1)).contains ·) with
  | [] => pure ()
  | missing => throw s!"the model has no action for the agreed faults {missing}"

/-- The probe's price of every unit at one statistic, such as `"mean"` or
`"p99"`. Fails if the probe did not price one of them. -/
def Prices.ofJson {υ : Type} [ToJson υ] [BEq υ] [Units υ] (statistic : String) (probe : Json) :
    Except String (Prices υ) := do
  let table ← Units.all.mapM fun unit => do
    let name ← (toJson unit).getStr?
    let price ← (probe.getObjVal? name >>= (·.getObjValAs? Nat statistic)).mapError
      fun _ => s!"the probe gave no {statistic} price for {name}"
    pure (unit, price)
  if h : ∀ unit ∈ (Units.all : List υ), (table.lookup unit).isSome then
    pure fun unit => (table.lookup unit).get (h unit (Units.complete unit))
  else throw "a unit is not equal to itself"

end Planner
