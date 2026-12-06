/-!
The core every backend model is written against: a transition system, the
invariant proof rule, and a bounded search for counterexamples.
-/
namespace Planner

/-- An initial state and a partial step function; `none` means the action is
not enabled. -/
structure System (σ α : Type) where
  init : σ
  step : σ → α → Option σ

namespace System
variable {σ α : Type} (sys : System σ α)

/-- Replay a trace of actions from the initial state. -/
def run (trace : List α) : Option σ := trace.foldlM sys.step sys.init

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

/-- A trace of at most `depth` actions from `s` to a state violating `ok`. -/
def violation (actions : List α) (ok : σ → Bool) (s : σ) : Nat → Option (List α)
  | 0 => if ok s then none else some []
  | depth + 1 =>
    if ok s then
      actions.findSome? fun a => do
        let s' ← sys.step s a
        (a :: ·) <$> violation actions ok s' depth
    else some []

/-- The shortest trace of at most `depth` actions that violates `ok`. -/
def refute (actions : List α) (ok : σ → Bool) (depth : Nat) : Option (List α) :=
  (List.range (depth + 1)).findSome? (sys.violation actions ok sys.init)

end System
end Planner
