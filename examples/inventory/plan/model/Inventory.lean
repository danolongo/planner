import Planner.Core

/-!
The reserve path of an inventory service: `POST /items/{sku}/reserve` takes
units out of an item's stock, and must neither oversell it nor promise units
it did not deduct.

The model follows a single item after `PUT` has set its stock, since items do
not interact. The stock of record is the Postgres row; Redis is not durable.
Every handler step is one atomic operation against a store, and the scheduler
may interleave any number of requests for the item. A request that is never
scheduled again is one the backend crashed under.
-/
namespace Inventory
open Planner

inductive Design
  /-- `SELECT stock`, then `UPDATE … SET stock = stock - q` if it was enough. -/
  | checkThenDecrement
  /-- Load the row, subtract in the handler, `UPDATE … SET stock = <result>`. -/
  | readThenWrite
  /-- `UPDATE … SET stock = stock - q WHERE stock >= q RETURNING stock`. -/
  | conditionalUpdate
  /-- `conditionalUpdate` behind a Redis flag, set by the request that takes the last unit. -/
  | soldOutFlag
  /-- Check-and-decrement a Redis counter atomically, reply, write Postgres afterwards. -/
  | writeBehind
  deriving DecidableEq, Repr

/-- Where a request handler is in its design's sequence of operations. -/
inductive Pc
  | start | saw (stock : Int) | unflagged | drained | replied | done
  deriving DecidableEq, Repr

structure State where
  /-- The item's stock in Postgres. -/
  stock : Int
  /-- The item's stock in Redis, for the design that keeps one. -/
  counter : Int
  flagged : Bool := false
  /-- Units that clients have been told they hold. -/
  acked : Nat := 0
  pc : Nat → Pc := fun _ => .start

/-- `UPDATE … WHERE stock >= q`: on success the handler goes to `next`. A
refused update commits nothing, so it is priced as a read. -/
def reserve (q : Nat) (next : Int → Pc) (s : State) : Pc × Cost × State :=
  if q ≤ s.stock then
    (next (s.stock - q), { dbWrites := 1 }, { s with stock := s.stock - q, acked := s.acked + q })
  else (.done, { dbReads := 1 }, s)

/-- One atomic store operation of a handler reserving `q` units: where it goes
next, what the operation costs, and its effect on the stores. -/
def handler : Design → Nat → Pc → State → Option (Pc × Cost × State)
  | .checkThenDecrement, q, .start, s | .readThenWrite, q, .start, s =>
    some (if q ≤ s.stock then .saw s.stock else .done, { dbReads := 1 }, s)
  | .checkThenDecrement, q, .saw _, s =>
    some (.done, { dbWrites := 1 }, { s with stock := s.stock - q, acked := s.acked + q })
  | .readThenWrite, q, .saw stock, s =>
    some (.done, { dbWrites := 1 }, { s with stock := stock - q, acked := s.acked + q })
  | .conditionalUpdate, q, .start, s => some (reserve q (fun _ => .done) s)
  | .soldOutFlag, _, .start, s =>
    some (if s.flagged then .done else .unflagged, { cacheOps := 1 }, s)
  | .soldOutFlag, q, .unflagged, s =>
    some (reserve q (fun left => if left = 0 then .drained else .done) s)
  | .soldOutFlag, _, .drained, s => some (.done, { cacheOps := 1 }, { s with flagged := true })
  | .writeBehind, q, .start, s =>
    some (if q ≤ s.counter then
        (.replied, { cacheOps := 1 }, { s with counter := s.counter - q, acked := s.acked + q })
      else (.done, { cacheOps := 1 }, s))
  | .writeBehind, q, .replied, s => some (.done, { dbWrites := 1 }, { s with stock := s.stock - q })
  | _, _, _, _ => none

/-- An item stocked with `stock` units; action `i` lets request `i`, which
reserves `quantity i` units, perform its next operation. -/
def system (d : Design) (stock : Nat) (quantity : Nat → Nat) : System State Nat where
  init := { stock, counter := stock }
  step s i := (handler d (quantity i) (s.pc i) s).map fun (pc, _, s') =>
    { s' with pc := fun j => if j = i then pc else s.pc j }

/-- Stock is never negative, and every unit a client was promised has been
deducted from it. -/
def Safe (initial : Nat) (s : State) : Prop := 0 ≤ s.stock ∧ s.stock + s.acked ≤ initial

instance {initial} : DecidablePred (Safe initial) := fun _ => inferInstanceAs (Decidable (_ ∧ _))

/-! ## Correctness -/

/-- The designs proven safe below. -/
def verified : List Design := [.conditionalUpdate, .soldOutFlag]

theorem safe {d stock quantity} (hd : d ∈ verified) :
    ∀ s, (system d stock quantity).Reachable s → Safe stock s := by
  apply System.invariant
  · simp [Safe, system]
  · intro s i s' ⟨h0, h1⟩ hstep
    simp only [verified, List.mem_cons, List.not_mem_nil, or_false] at hd
    rcases hd with rfl | rfl <;> cases hpc : s.pc i <;>
      simp [system, handler, reserve, hpc] at hstep <;> subst hstep <;>
      (try split) <;> constructor <;> simp <;> omega

/-! ## Cost -/

/-- An upper bound on the operations a request still has ahead of it. -/
def Pc.remaining : Pc → Nat
  | .start => 3 | .unflagged => 2 | .saw _ | .drained | .replied => 1 | .done => 0

/-- Under any interleaving a request performs at most three operations. -/
theorem handler_progress {d q pc s pc' c s'} (h : handler d q pc s = some (pc', c, s')) :
    pc'.remaining < pc.remaining := by
  cases d <;> cases pc <;> simp [handler, reserve] at h <;>
    (try split at h) <;> obtain ⟨rfl, -, -⟩ := h <;> (try split) <;> simp [Pc.remaining]

/-- Total cost of serving one request for one unit with no other in flight. -/
def serve (d : Design) (s : State) : Nat → Cost × State
  | 0 => ({}, s)
  | fuel + 1 =>
    match handler d 1 (s.pc 0) s with
    | none => ({}, s)
    | some (pc, c, s') =>
      let (rest, final) := serve d { s' with pc := fun _ => pc } fuel
      (c + rest, final)

/-- Cost of a request that finds enough stock. -/
def availableCost (d : Design) : Cost := (serve d { stock := 2, counter := 2 } 3).1

/-- Cost of a request for an item whose last unit an earlier request took. -/
def soldOutCost (d : Design) : Cost :=
  (serve d { (serve d { stock := 1, counter := 1 } 3).2 with pc := fun _ => .start } 3).1

end Inventory
