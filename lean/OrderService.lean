import Planner.Core
import Planner.Metric

/-!
The idempotent write path of an order service: `POST /orders` carrying an
idempotency key must create exactly one order however often it is retried.

The model follows a single key, since keys do not interact. Every handler step
is one atomic operation against a store, and the scheduler may interleave any
number of requests for that key. A request that is never scheduled again is a
crashed one, so crash faults and client retries are both already covered.
-/
namespace OrderService
open Planner

inductive Design
  /-- `SELECT` by key, then `INSERT` if absent. -/
  | checkThenInsert
  /-- `INSERT … ON CONFLICT DO NOTHING` on a unique key; read back on conflict. -/
  | upsert
  /-- `upsert` behind a read-through cache of completed keys. -/
  | cacheFirst
  /-- Claim the key in the cache with `SETNX`, then `INSERT`. -/
  | cacheArbiter
  deriving DecidableEq, Repr

/-- The operations worth pricing. Each is measured on the target hardware by
the recipe of the same name in `examples/order-service/units.toml`. -/
inductive Op
  /-- Accepting, routing and answering one HTTP request. -/
  | http
  /-- `SELECT` of one row by a unique key. -/
  | pgRead
  /-- A statement that commits a row, disk sync included. -/
  | pgCommit
  /-- An `INSERT` refused by the unique key, which commits nothing. -/
  | pgConflict
  | redisGet
  | redisSet
  deriving DecidableEq, Repr

def Op.all : List Op := [.http, .pgRead, .pgCommit, .pgConflict, .redisGet, .redisSet]

/-- Where a request handler is in its design's sequence of operations. -/
inductive Pc
  | start | absent | conflict | miss | claimed | stored | done
  deriving DecidableEq, Repr

structure State where
  /-- Order rows that exist for the key. -/
  orders : Nat := 0
  cached : Bool := false
  /-- Some client has been told its order was placed. -/
  acked : Bool := false
  pc : Nat → Pc := fun _ => .start

/-- One atomic store operation of a handler: where it goes next, which
operation it performed, and its effect on the stores. -/
def handler : Design → Pc → State → Option (Pc × Op × State)
  | .checkThenInsert, .start, s =>
    some (if s.orders = 0 then .absent else .done, .pgRead, s)
  | .checkThenInsert, .absent, s =>
    some (.done, .pgCommit, { s with orders := s.orders + 1 })
  | .upsert, .start, s =>
    some (if s.orders = 0 then (.done, .pgCommit, { s with orders := 1 })
      else (.conflict, .pgConflict, s))
  | .upsert, .conflict, s => some (.done, .pgRead, s)
  | .cacheFirst, .start, s =>
    some (if s.cached then .done else .miss, .redisGet, s)
  | .cacheFirst, .miss, s =>
    some (if s.orders = 0 then (.stored, .pgCommit, { s with orders := 1 })
      else (.conflict, .pgConflict, s))
  | .cacheFirst, .conflict, s => some (.stored, .pgRead, s)
  | .cacheFirst, .stored, s => some (.done, .redisSet, { s with cached := true })
  | .cacheArbiter, .start, s =>
    some (if s.cached then .done else .claimed, .redisSet, { s with cached := true })
  | .cacheArbiter, .claimed, s =>
    some (.done, .pgCommit, { s with orders := s.orders + 1 })
  | _, _, _ => none

/-- Action `i` lets request `i` perform its next operation. -/
def system (d : Design) : System State Nat where
  init := {}
  step s i := (handler d (s.pc i) s).map fun (pc, _, s') =>
    { s' with pc := fun j => if j = i then pc else s.pc j, acked := s.acked || pc == .done }

/-- At most one order exists, and it exists if any client was told so. -/
def Safe (s : State) : Prop := s.orders ≤ 1 ∧ (s.acked → s.orders = 1)

instance : DecidablePred Safe := fun _ => inferInstanceAs (Decidable (_ ∧ _))

/-! ## Correctness -/

/-- The designs proven safe below. -/
def verified : List Design := [.upsert, .cacheFirst]

/-- `Safe`, strengthened until every step preserves it. -/
private def Inv (s : State) : Prop :=
  s.orders ≤ 1 ∧ (s.acked → s.orders = 1) ∧ (s.cached → s.orders = 1) ∧
    ∀ i, s.pc i = .conflict ∨ s.pc i = .stored ∨ s.pc i = .done → s.orders = 1

theorem safe {d : Design} (hd : d ∈ verified) :
    ∀ s, (system d).Reachable s → Safe s := by
  suffices ∀ s, (system d).Reachable s → Inv s from fun s h => ⟨(this s h).1, (this s h).2.1⟩
  apply System.invariant
  · simp [Inv, system]
  · intro s i s' ⟨h1, h2, h3, h4⟩ hstep
    have h4i := h4 i
    simp only [verified, List.mem_cons, List.not_mem_nil, or_false] at hd
    by_cases ho : s.orders = 0 <;> by_cases hc : s.cached = true <;>
      rcases hd with rfl | rfl <;> cases hpc : s.pc i <;>
      simp [system, handler, hpc, ho, hc] at hstep h4i <;> subst hstep <;>
      refine ⟨?_, ?_, ?_, fun j => ?_⟩ <;> (try by_cases hj : j = i) <;> simp_all <;> omega

/-! ## Cost -/

/-- An upper bound on the operations a request still has ahead of it. -/
def Pc.remaining : Pc → Nat
  | .start => 4 | .miss => 3 | .conflict => 2 | .absent | .claimed | .stored => 1 | .done => 0

/-- Under any interleaving a request performs at most four operations. -/
theorem handler_progress {d pc s pc' c s'} (h : handler d pc s = some (pc', c, s')) :
    pc'.remaining < pc.remaining := by
  by_cases ho : s.orders = 0 <;> by_cases hc : s.cached = true <;>
    cases d <;> cases pc <;> simp [handler, ho, hc] at h <;>
    obtain ⟨rfl, -, -⟩ := h <;> simp [Pc.remaining]

/-- The store operations of one request served with no other in flight. -/
def serve (d : Design) (s : State) : Nat → Path Op × State
  | 0 => ([], s)
  | fuel + 1 =>
    match handler d (s.pc 0) s with
    | none => ([], s)
    | some (pc, op, s') =>
      let (rest, final) := serve d { s' with pc := fun _ => pc } fuel
      (op :: rest, final)

/-- The first request for a key. -/
def freshPath (d : Design) : Path Op := .http :: (serve d {} 4).1

/-- A retry once the first request has completed. -/
def duplicatePath (d : Design) : Path Op :=
  .http :: (serve d { (serve d {} 4).2 with pc := fun _ => .start } 4).1

/-- On any hardware, a first request costs the cached design at least what it
costs the plain one: the cache can only pay for itself on retries. -/
theorem fresh_upsert_le_cacheFirst (price : Prices Op) :
    (freshPath .upsert).time price ≤ (freshPath .cacheFirst).time price :=
  Path.time_le_of_sublist price (by decide)

end OrderService
