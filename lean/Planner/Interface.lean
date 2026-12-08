import Lean.Data.Json
import Planner.Core
import Planner.Metric

/-! Reading what a model is handed: the probe's prices, the user's
requirements and the facts of the machine to predict for. -/
namespace Planner
open Lean

instance {σ α : Type} {spec : Spec σ α} {m : Model σ α} [ToJson α] : ToJson (Verdict spec m) where
  toJson
    | .refuted trace => Json.mkObj [("verdict", "refuted"), ("counterexample", toJson trace)]
    | .vacuous explored closed =>
      Json.mkObj [("verdict", "vacuous"), ("explored", explored), ("closed", closed)]
    | .proven proof explored closed =>
      Json.mkObj [("verdict", "proven"), ("theorem", proof.name), ("statement", proof.statement),
        ("explored", explored), ("closed", closed)]
    | .unsettled explored closed =>
      Json.mkObj [("verdict", "unsettled"), ("explored", explored), ("closed", closed)]

/-- A JSON number times `factor`, if that is exactly a natural: seconds to
nanoseconds, shares to weights. Nothing is rounded: a value that is negative,
or not whole after the factor, is an error saying so. -/
def scaled (factor : Nat) (json : Json) : Except String Nat := do
  let ⟨mantissa, exponent⟩ ← json.getNum?.mapError fun _ => s!"{json} is not a number"
  let value := mantissa * factor
  if mantissa < 0 then throw s!"{json} is negative"
  unless value % 10 ^ exponent == 0 do
    throw s!"{json} × {factor} is not a whole number, and would be rounded"
  pure (value / 10 ^ exponent).toNat

/-- The number at `path` in what the model was handed, times `factor`: a
requirement such as `["requirements", "metric", "target"]`, or a fact a design
depends on such as `["machine", "cores"]`. A model never assumes a value it
was not handed: the error names what is missing, so that the user can be asked,
or what is wrong with the value it was given. -/
def need (input : Json) (path : List String) (factor : Nat := 1) : Except String Nat :=
  let name := ".".intercalate path
  match path.foldlM (·.getObjVal? ·) input with
  | .error _ => throw s!"the model needs {name}, which it was not given"
  | .ok json => (scaled factor json).mapError (s!"the model needs {name} exactly: " ++ ·)

/-- Fails naming each fault the requirements agree on that the model does not
declare: a fault missing from the model is one nothing was proven about. -/
def Spec.declares {σ α : Type} (spec : Spec σ α) (input : Json) : Except String Unit := do
  let agreed ← (input.getObjVal? "requirements" >>= (·.getObjValAs? (List String) "faults")).mapError
    fun _ => "the model needs requirements.faults, which it was not given"
  match agreed.filter (!(spec.faults.map (·.1)).contains ·) with
  | [] => pure ()
  | missing => throw s!"the model has no action for the agreed faults {missing}"

/-- The report on the designs: the invariant and the faults they share, and
each design's verdict beside `extra d`, such as its paths. Fails naming each
agreed fault the model does not declare, and each declared fault that changed
no explored state of any design: a fault that does nothing tests nothing. -/
def Spec.report {σ α δ : Type} [BEq σ] [Hashable σ] [ToJson α] [ToJson δ] (spec : Spec σ α)
    (designs : List δ) (model : δ → Model σ α) (proofs : (d : δ) → Option (Proof (spec.Safe (model d))))
    (extra : δ → List (String × Json)) (input : Json) : Except String Json := do
  spec.declares input
  let found := designs.map fun d => (d, spec.search (model d))
  match spec.faults.filter fun (name, _) => !found.any (·.2.acted.contains name) with
  | [] => pure ()
  | idle => throw s!"the faults {idle.map (·.1)} change no explored state of any design"
  pure <| Json.mkObj [
    ("invariant", spec.ok.definition),
    ("faults", Json.mkObj (spec.faults.map fun (name, a) => (name, toJson a))),
    ("designs", toJson <| found.map fun (d, search) => Json.mkObj <|
      [("design", toJson d), ("verdict", toJson (Verdict.of search (proofs d)))] ++ extra d)]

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
