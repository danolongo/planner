import Lean.Elab.SyntheticMVars
import Lean.Util.CollectAxioms
import Lean.Util.Path
import Lean.Compiler.ImplementedByAttr
import Lean.Compiler.ExternAttr
import Std.Data.HashSet

/-!
The core every backend model is written against: a transition system, the
invariant proof rule, a search for counterexamples whose reach the core fixes,
and the verdict on a design.

What a report says rests on three elaborators. `invariant%` records the
invariant together with its definition as Lean prints it, `proof%` records a
theorem together with its name and statement, and `audited%`, around the
model's `main`, rejects the code that could forge either.
-/
namespace Planner

/-- An initial state and a partial step function; `none` means the action is
not enabled. -/
structure System (σ α : Type) where
  init : σ
  step : σ → α → Option σ

namespace System
variable {σ α : Type} (sys : System σ α)

inductive Reachable : σ → Prop
  | init : Reachable sys.init
  | step {s a s'} : Reachable s → sys.step s a = some s' → Reachable s'

/-- A property that holds initially and is preserved by every step holds in
every reachable state. -/
theorem invariant (inv : σ → Prop) (init : inv sys.init)
    (step : ∀ s a s', inv s → sys.step s a = some s' → inv s') :
    ∀ s, sys.Reachable s → inv s := by
  intro s h
  induction h with
  | init => exact init
  | step _ hs ih => exact step _ _ _ ih hs

end System

open Lean Elab Term Meta

/-- The axioms of `c` beyond Lean's own three, `sorryAx` among them. -/
def unsound {m : Type → Type} [Monad m] [MonadEnv m] (c : Name) : m (List Name) := do
  return (← collectAxioms c).toList.filter (![``propext, ``Classical.choice, ``Quot.sound].contains ·)

/-- The invariant every design is judged by, and its definition as Lean prints
it, for a person to check against the contract. Only `invariant%` makes one. -/
structure Invariant (σ : Type) where
  private mk ::
  holds : σ → Bool
  definition : String

/-- `invariant% p` is the invariant that the decidable `p : σ → Prop` holds.
Where `p` is a definition, such as `Safe`, its definition is what the report
shows. -/
elab "invariant% " p:term : term <= expected => do
  let some σ := (← whnfR (← instantiateMVars expected)).app1? ``Invariant
    | throwError "invariant% makes an `Invariant`, but {expected} is expected"
  let p ← instantiateMVars (← elabTermEnsuringType p (← mkArrow σ (mkSort 0)) <* synthesizeSyntheticMVarsNoPostponing)
  let holds ← withLocalDeclD `s σ fun s => do mkLambdaFVars #[s] (← mkDecide (p.beta #[s]))
  let definition ← match p.constName?.bind (← getEnv).find? with
    | some (.defnInfo d) => pure s!"{d.name} : {← ppExpr d.type} :=\n  {← ppExpr d.value}"
    | _ => pure (toString (← ppExpr p))
  return mkApp3 (mkConst ``Invariant.mk) σ holds (toExpr definition)

/-- What every design is judged by, given once for all of them. -/
structure Spec (σ α : Type) where
  /-- Each fault the design must survive, by the name the requirements give it,
  as the action that makes it happen. The search tries these in every state. -/
  faults : List (String × α)
  ok : Invariant σ
  /-- Some request has completed, in the model's own terms. -/
  done : σ → Bool

/-- One design: its transitions, and the actions the search tries in a state:
request steps, background work, the passing of time. -/
structure Model (σ α : Type) where
  system : System σ α
  moves : σ → List α

namespace Spec
variable {σ α : Type} (spec : Spec σ α)

/-- The design is safe: the invariant holds in every reachable state, whatever
the actions. -/
def Safe (m : Model σ α) : Prop := ∀ s, m.system.Reachable s → spec.ok.holds s = true

/-- How many states the search explores at most. -/
def budget : Nat := 100000

/-- What the search saw. -/
structure Search (α : Type) where
  explored : Nat
  /-- Every reachable state was explored. -/
  closed : Bool
  /-- A reachable state satisfies `done`. -/
  progressed : Bool
  /-- A shortest trace to a state violating `ok`. -/
  counterexample : Option (List α)
  /-- The faults that changed some explored state. -/
  acted : List String

/-- Breadth first from the initial state, trying the design's moves and every
fault in each state, until a state violates `ok`, every reachable state was
explored, or `budget` states were. -/
def search [BEq σ] [Hashable σ] (m : Model σ α) : Search α := Id.run do
  let mut seen : Std.HashSet σ := {m.system.init}
  let mut queue := #[(m.system.init, ([] : List α))]
  let mut progressed := false
  let mut explored := 0
  let mut acted : List String := []
  while h : explored < queue.size ∧ explored < budget do
    let (s, trace) := queue[explored]
    explored := explored + 1
    if !spec.ok.holds s then
      return { explored, closed := false, progressed, counterexample := trace.reverse, acted }
    progressed := progressed || spec.done s
    for (fault, a) in (m.moves s).map (none, ·) ++ spec.faults.map fun (name, a) => (some name, a) do
      if let some s' := m.system.step s a then
        if let some name := fault then
          if s' != s then acted := acted.insert name
        unless seen.contains s' do
          seen := seen.insert s'
          queue := queue.push (s', a :: trace)
  return { explored, closed := explored == queue.size, progressed, counterexample := none, acted }

end Spec

/-- A proof of `p`, the theorem it came from and that theorem's statement as
Lean prints it. The core checked it to rest on no `sorry` and no axiom beyond
Lean's own three. Only `proof%` makes one. -/
structure Proof (p : Prop) : Type where
  private mk ::
  name : String
  statement : String
  holds : p

/-- `proof% h` hands over the theorem `h` as a `Proof`, and fails the build if
`h` depends on `sorry` or on any axiom beyond `propext`, `Classical.choice` and
`Quot.sound`. -/
elab "proof% " h:term : term <= expected => do
  let some p := (← whnfR (← instantiateMVars expected)).app1? ``Proof
    | throwError "proof% makes a `Proof`, but {expected} is expected"
  let e ← instantiateMVars (← elabTermEnsuringType h p <* synthesizeSyntheticMVarsNoPostponing)
  let axioms ← e.getUsedConstants.toList.flatMapM unsound
  unless axioms.isEmpty do
    throwError "{h} depends on {axioms.eraseDups}: a design is proven only by a proof that does not"
  let (name, statement) ← match e.getAppFn with
    | .const c us => pure (toString c, ← ppExpr (← inferType (.const c us)))
    | _ => pure (toString h, ← ppExpr p)
  return mkApp4 (mkConst ``Proof.mk) p (toExpr name) (toExpr (toString statement)) e

/-- `audited% e` is `e`, and fails the build if a declaration in the model's
own modules (every module not from Lean's toolchain, and the current one up to
this point) is `unsafe`, has its compiled code replaced by `implemented_by` or
`extern`, or rests on `sorry` or an axiom beyond Lean's own three. Such code
could hand the report a `Proof` or an `Invariant` that `proof%` or
`invariant%` never made. The compiler's own `ctorIdx` implementations are
exempt. Wrap the model's `main` in it, so that it sees everything `main`
uses. -/
elab "audited% " e:term : term <= expected => do
  let e ← elabTermEnsuringType e expected
  let env ← getEnv
  let lib := toString (← getLibDir (← getBuildDir))
  let mut own := env.constants.map₂.toList.map (·.1)
  for mod in env.header.moduleNames, data in env.header.moduleData do
    unless (toString (← findOLean mod)).startsWith lib do
      own := own ++ data.constNames.toList
  let generated : Name → Bool
    | .str (.str i "ctorIdx") "_impl" | .str i "ctorIdx" => isInductiveCore env i
    | _ => false
  let found ← own.filterMapM fun c => do
    if generated c then return none
    let some info := env.find? c | return none
    let axioms ← unsound c
    return if info.isUnsafe then some m!"{c} is unsafe"
      else if let some impl := Compiler.getImplementedBy? env c then some m!"{c} is implemented by {impl}"
      else if isExtern env c then some m!"{c} is extern"
      else if !axioms.isEmpty then some m!"{c} depends on {axioms}"
      else none
  unless found.isEmpty do
    throwError "a model's code may not replace what the core checked:{indentD (.joinSep found "\n")}"
  return e

/-- What is known about a design. Only a checked proof of `Safe` makes it
proven, and a search that finds nothing settles nothing. -/
inductive Verdict {σ α : Type} (spec : Spec σ α) (m : Model σ α) where
  | refuted (trace : List α)
  /-- No explored state completes a request: the design is safe because
  nothing happens. -/
  | vacuous (explored : Nat) (closed : Bool)
  /-- The theorem, and how far the search model checked the design besides. -/
  | proven (proof : Proof (spec.Safe m)) (explored : Nat) (closed : Bool)
  /-- No theorem covers the design, and the search found no violation. -/
  | unsettled (explored : Nat) (closed : Bool)

/-- The verdict on a design from what the search saw, given its safety proof
if there is one. A violation outranks the proof, and doing nothing outranks
being safe. -/
def Verdict.of {σ α : Type} {spec : Spec σ α} {m : Model σ α} (found : Spec.Search α)
    (proof : Option (Proof (spec.Safe m))) : Verdict spec m :=
  match found.counterexample, found.progressed, proof with
  | some trace, _, _ => .refuted trace
  | none, false, _ => .vacuous found.explored found.closed
  | none, true, some proof => .proven proof found.explored found.closed
  | none, true, none => .unsettled found.explored found.closed

/-- The verdict on a design, given its safety proof if there is one. -/
def Spec.verdict {σ α : Type} [BEq σ] [Hashable σ] (spec : Spec σ α) (m : Model σ α)
    (proof : Option (Proof (spec.Safe m))) : Verdict spec m :=
  .of (spec.search m) proof

end Planner
