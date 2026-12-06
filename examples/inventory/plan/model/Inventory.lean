import Planner.Core
import Planner.Metric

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

/-- The operations worth pricing. Each is measured on the target hardware by
the recipe of the same name in `../units.toml`. -/
inductive Op
  /-- Accepting, routing and answering one HTTP request. -/
  | http
  /-- `SELECT` of one item's stock. -/
  | pgRead
  /-- An `UPDATE` of one item's stock that commits, disk sync included. The
  unconditional updates of the two naive designs are priced as this too. -/
  | pgCommit
  /-- An `UPDATE … WHERE stock >= q` that matches no row and commits nothing. -/
  | pgRefused
  /-- `GET` of the sold-out flag. -/
  | redisGet
  /-- `SET` of the sold-out flag. -/
  | redisSet
  /-- The script that checks and decrements the counter; it costs the same
  whether or not it finds stock. -/
  | redisScript
  deriving DecidableEq, Repr

def Op.all : List Op :=
  [.http, .pgRead, .pgCommit, .pgRefused, .redisGet, .redisSet, .redisScript]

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

/-- `UPDATE … WHERE stock >= q`: on success the handler goes to `next`. -/
def reserve (q : Nat) (next : Int → Pc) (s : State) : Pc × Op × State :=
  if q ≤ s.stock then
    (next (s.stock - q), .pgCommit, { s with stock := s.stock - q, acked := s.acked + q })
  else (.done, .pgRefused, s)

/-- One atomic store operation of a handler reserving `q` units: where it goes
next, which operation it performed, and its effect on the stores. -/
def handler : Design → Nat → Pc → State → Option (Pc × Op × State)
  | .checkThenDecrement, q, .start, s | .readThenWrite, q, .start, s =>
    some (if q ≤ s.stock then .saw s.stock else .done, .pgRead, s)
  | .checkThenDecrement, q, .saw _, s =>
    some (.done, .pgCommit, { s with stock := s.stock - q, acked := s.acked + q })
  | .readThenWrite, q, .saw stock, s =>
    some (.done, .pgCommit, { s with stock := stock - q, acked := s.acked + q })
  | .conditionalUpdate, q, .start, s => some (reserve q (fun _ => .done) s)
  | .soldOutFlag, _, .start, s =>
    some (if s.flagged then .done else .unflagged, .redisGet, s)
  | .soldOutFlag, q, .unflagged, s =>
    some (reserve q (fun left => if left = 0 then .drained else .done) s)
  | .soldOutFlag, _, .drained, s => some (.done, .redisSet, { s with flagged := true })
  | .writeBehind, q, .start, s =>
    some (if q ≤ s.counter then
        (.replied, .redisScript, { s with counter := s.counter - q, acked := s.acked + q })
      else (.done, .redisScript, s))
  | .writeBehind, q, .replied, s => some (.done, .pgCommit, { s with stock := s.stock - q })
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

/-- The store operations of one request for one unit, served with no other in
flight. -/
def serve (d : Design) (s : State) : Nat → Path Op × State
  | 0 => ([], s)
  | fuel + 1 =>
    match handler d 1 (s.pc 0) s with
    | none => ([], s)
    | some (pc, op, s') =>
      let (rest, final) := serve d { s' with pc := fun _ => pc } fuel
      (op :: rest, final)

/-- A request that finds enough stock and leaves some behind. -/
def availablePath (d : Design) : Path Op := .http :: (serve d { stock := 2, counter := 2 } 3).1

/-- A request for an item whose last unit an earlier request took. -/
def soldOutPath (d : Design) : Path Op :=
  .http :: (serve d { (serve d { stock := 1, counter := 1 } 3).2 with pc := fun _ => .start } 3).1

/-- On any hardware, a request that finds stock costs the flagged design at
least what it costs the plain one: the flag can only pay for itself on
sold-out items. -/
theorem available_conditionalUpdate_le_soldOutFlag (price : Prices Op) :
    (availablePath .conditionalUpdate).time price ≤ (availablePath .soldOutFlag).time price :=
  Path.time_le_of_sublist price (by decide)

end Inventory
