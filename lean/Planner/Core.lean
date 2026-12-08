import Lean.Elab.SyntheticMVars
import Lean.Util.CollectAxioms
import Std.Data.HashSet

/-!
The core every backend model is written against: a transition system, the
invariant proof rule, a search for counterexamples whose reach the core fixes,
and the verdict on a design.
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

/-- One design as the core judges it. -/
structure Model (σ α : Type) where
  system : System σ α
  /-- The actions the search tries in a state: request steps, background work,
  the passing of time. -/
  moves : σ → List α
  /-- Each fault the design must survive, by the name the requirements give it,
  as the action that makes it happen. The search tries these in every state. -/
  faults : List (String × α)
  /-- The invariant. -/
  ok : σ → Bool
  /-- Some request has completed, in the model's own terms. -/
  done : σ → Bool

namespace Model
variable {σ α : Type} (m : Model σ α)

/-- The design is safe: `ok` holds in every reachable state, whatever the
actions. -/
def Safe : Prop := ∀ s, m.system.Reachable s → m.ok s = true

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

/-- Breadth first from the initial state, trying `moves` and every fault in
each state, until a state violates `ok`, every reachable state was explored, or
`budget` states were. -/
def search [BEq σ] [Hashable σ] : Search α := Id.run do
  let mut seen : Std.HashSet σ := {m.system.init}
  let mut queue := #[(m.system.init, ([] : List α))]
  let mut progressed := false
  let mut explored := 0
  while h : explored < queue.size ∧ explored < budget do
    let (s, trace) := queue[explored]
    explored := explored + 1
    if !m.ok s then
      return { explored, closed := false, progressed, counterexample := trace.reverse }
    progressed := progressed || m.done s
    for a in m.moves s ++ m.faults.map (·.2) do
      if let some s' := m.system.step s a then
        unless seen.contains s' do
          seen := seen.insert s'
          queue := queue.push (s', a :: trace)
  return { explored, closed := explored == queue.size, progressed, counterexample := none }

end Model

/-- A proof of `p` that the core checked to rest on no `sorry` and no axiom
beyond Lean's own three. Only `proof%` makes one. -/
structure Proof (p : Prop) : Type where
  private mk ::
  holds : p

open Lean Elab Term Meta in
/-- `proof% h` hands over the theorem `h` as a `Proof`, and fails the build if
`h` depends on `sorry` or on any axiom beyond `propext`, `Classical.choice` and
`Quot.sound`. -/
elab "proof% " h:term : term <= expected => do
  let some p := (← whnfR (← instantiateMVars expected)).app1? ``Proof
    | throwError "proof% makes a `Proof`, but {expected} is expected"
  let e ← instantiateMVars (← elabTermEnsuringType h p <* synthesizeSyntheticMVarsNoPostponing)
  let axioms ← e.getUsedConstants.toList.flatMapM fun c => return (← collectAxioms c).toList
  let unsound := axioms.eraseDups.filter (![``propext, ``Classical.choice, ``Quot.sound].contains ·)
  unless unsound.isEmpty do
    throwError "{h} depends on {unsound}: a design is proven only by a proof that does not"
  return mkApp2 (mkConst ``Proof.mk) p e

/-- What is known about a design. Only a checked proof of `Safe` makes it
proven, and a search that finds nothing settles nothing. -/
inductive Verdict {σ α : Type} (m : Model σ α) where
  | refuted (trace : List α)
  /-- No explored state completes a request: the design is safe because
  nothing happens. -/
  | vacuous (explored : Nat) (closed : Bool)
  | proven (proof : Proof m.Safe)
  /-- No theorem covers the design, and the search found no violation. -/
  | unsettled (explored : Nat) (closed : Bool)

/-- The verdict on a design, given its safety proof if there is one. A
violation outranks the proof, and doing nothing outranks being safe. -/
def Model.verdict {σ α : Type} [BEq σ] [Hashable σ] (m : Model σ α) (proof : Option (Proof m.Safe)) :
    Verdict m :=
  let found := m.search
  match found.counterexample, found.progressed, proof with
  | some trace, _, _ => .refuted trace
  | none, false, _ => .vacuous found.explored found.closed
  | none, true, some proof => .proven proof
  | none, true, none => .unsettled found.explored found.closed

end Planner
