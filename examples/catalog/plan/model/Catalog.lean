import Planner.Core
import Planner.Metric

/-!
A product catalog whose prices are read far more often than they change:
`GET /products/{id}` returns the price and `PUT /products/{id}` sets it. The
service must never get stuck serving an old price.

The model follows a single product, since products do not interact. Every
handler step is one atomic operation against a store, and the scheduler may
interleave any number of requests. A crash of the backend abandons every
request in flight at once.
-/
namespace Catalog
open Planner

inductive Design
  /-- Every read is a `SELECT`. -/
  | noCache
  /-- Read the cache and fill it from the database on a miss; a write is an
  `UPDATE`, then a `DEL` of the cached price. -/
  | cacheAside
  /-- `cacheAside`, but a miss on an empty slot leaves a lease there, and the
  fill only succeeds while that lease is still in place. -/
  | lease
  /-- `lease`, with the cache flushed before the backend serves after a start. -/
  | leaseFlush
  deriving DecidableEq, Repr

inductive Op
  | get
  | put (price : Nat)
  deriving DecidableEq, Repr

/-- The operations worth pricing. Each is measured on the target hardware by
the recipe of the same name in `../units.toml`. -/
inductive Work
  /-- Accepting, routing and answering one HTTP request. -/
  | http
  /-- `SELECT` of one price by product id. -/
  | pgRead
  /-- `INSERT … ON CONFLICT DO UPDATE` that commits, disk sync included. -/
  | pgUpsert
  | redisGet
  | redisSet
  /-- `SET NX GET`: read the slot and leave a lease if it is empty. -/
  | redisClaim
  /-- The script that swaps the caller's lease for the price. -/
  | redisFill
  | redisDel
  deriving DecidableEq, Repr

def Work.all : List Work :=
  [.http, .pgRead, .pgUpsert, .redisGet, .redisSet, .redisClaim, .redisFill, .redisDel]

/-- Where a request handler is in its design's sequence of operations. -/
inductive Pc
  | start | miss | fetched (price : Nat) | committed | done
  deriving DecidableEq, Repr

structure State where
  /-- The price in the database. -/
  db : Nat := 0
  cached : Option Nat := none
  /-- The request allowed to fill the empty cache slot. -/
  lease : Option Nat := none
  pc : Nat → Pc := fun _ => .start
  /-- Every request that has taken a step has an id below this. -/
  seen : Nat := 0

/-- One atomic store operation of request `i`: where it goes next, which
operation it performed, and its effect on the stores. -/
def handler (i : Nat) : Design → Op → Pc → State → Option (Pc × Work × State)
  | .noCache, .get, .start, s => some (.done, .pgRead, s)
  | .noCache, .put p, .start, s => some (.done, .pgUpsert, { s with db := p })
  | .noCache, _, _, _ => none
  | d, .get, .start, s =>
    some (if s.cached = none then .miss else .done, if d = .cacheAside then .redisGet else .redisClaim,
      if d ≠ .cacheAside ∧ s.cached = none ∧ s.lease = none then { s with lease := some i } else s)
  | _, .get, .miss, s => some (.fetched s.db, .pgRead, s)
  | d, .get, .fetched v, s =>
    some (.done, if d = .cacheAside then .redisSet else .redisFill,
      if d = .cacheAside ∨ s.lease = some i then { s with cached := some v, lease := none } else s)
  | _, .put p, .start, s => some (.committed, .pgUpsert, { s with db := p })
  | _, .put _, .committed, s => some (.done, .redisDel, { s with cached := none, lease := none })
  | _, _, _, _ => none

inductive Action
  /-- Request `i` performs its next operation. -/
  | step (i : Nat) (op : Op)
  | crash
  deriving Repr

def system (d : Design) : System State Action where
  init := {}
  step
    | s, .step i op => (handler i d op (s.pc i) s).map fun (pc, _, s') =>
      { s' with pc := fun j => if j = i then pc else s.pc j, seen := max s.seen (i + 1) }
    | s, .crash => some (if d = .leaseFlush then { db := s.db } else { s with pc := fun _ => .start, seen := 0 })

/-- No request is in flight. -/
abbrev Quiet (s : State) : Prop := ∀ i, i < s.seen → s.pc i = .start ∨ s.pc i = .done

/-- Once no request is in flight, a read cannot return anything but the price
in the database, which is the last update acknowledged. -/
def Safe (s : State) : Prop := Quiet s → s.cached = none ∨ s.cached = some s.db

instance : DecidablePred Safe := fun _ => inferInstanceAs (Decidable (_ → _))

/-! ## Correctness -/

/-- The designs proven safe below. -/
def verified : List Design := [.noCache, .leaseFlush]

/-- `Safe`, strengthened until every step preserves it: a stale price, cached
or about to be, means some writer has yet to delete it. -/
private def Inv (d : Design) (s : State) : Prop :=
  (∀ i, s.seen ≤ i → s.pc i = .start) ∧ (d = .noCache → s.cached = none ∧ s.lease = none) ∧
    ((∃ j, s.pc j = .committed) ∨
      (s.cached = none ∨ s.cached = some s.db) ∧ ∀ i v, s.pc i = .fetched v → s.lease = some i → v = s.db)

theorem safe {d : Design} (hd : d ∈ verified) :
    ∀ s, (system d).Reachable s → Safe s := by
  suffices ∀ s, (system d).Reachable s → Inv d s by
    intro s h quiet
    obtain ⟨seen, -, ⟨j, hj⟩ | ⟨fresh, -⟩⟩ := this s h
    · have := quiet j; have := seen j; grind
    · exact fresh
  apply System.invariant
  · simp [Inv, system]
  · intro s a s' ⟨seen, plain, fresh⟩ hstep
    simp only [verified, List.mem_cons, List.not_mem_nil, or_false] at hd
    rcases hd with rfl | rfl <;> cases a with
    | crash => simp [system] at hstep; subst hstep; simp_all [Inv]
    | step i op =>
      cases op <;> cases hpc : s.pc i <;>
        simp [system, handler, hpc] at hstep <;> subst hstep <;> grind [Inv]

/-! ## Cost -/

/-- The operations a request still has ahead of it, at most. -/
def Pc.remaining : Pc → Nat
  | .start => 3 | .miss => 2 | .fetched _ | .committed => 1 | .done => 0

/-- Under any interleaving a request performs at most three operations. -/
theorem handler_progress {i d op pc s pc' c s'} (h : handler i d op pc s = some (pc', c, s')) :
    pc'.remaining < pc.remaining := by
  cases d <;> cases op <;> cases pc <;> simp [handler] at h <;>
    obtain ⟨rfl, -, -⟩ := h <;> (try split) <;> simp [Pc.remaining]

/-- The store operations of one request served with no other in flight. -/
def serve (d : Design) (op : Op) (s : State) : Nat → Path Work × State
  | 0 => ([], s)
  | fuel + 1 =>
    match handler 0 d op (s.pc 0) s with
    | none => ([], s)
    | some (pc, work, s') =>
      let (rest, final) := serve d op { s' with pc := fun _ => pc } fuel
      (work :: rest, final)

/-- A read that does not find the price in the cache. -/
def missPath (d : Design) : Path Work := .http :: (serve d .get {} 3).1

/-- A read once an earlier one has completed. -/
def hitPath (d : Design) : Path Work :=
  .http :: (serve d .get { (serve d .get {} 3).2 with pc := fun _ => .start } 3).1

/-- A price update. -/
def updatePath (d : Design) : Path Work := .http :: (serve d (.put 1) {} 3).1

/-- On any hardware, a miss and an update cost the leased cache at least what
they cost no cache at all: the cache can only pay for itself on hits. -/
theorem noCache_le_leaseFlush (price : Prices Work) :
    (missPath .noCache).time price ≤ (missPath .leaseFlush).time price ∧
      (updatePath .noCache).time price ≤ (updatePath .leaseFlush).time price :=
  ⟨Path.time_le_of_sublist price (by decide), Path.time_le_of_sublist price (by decide)⟩

/-- What requests queue for: each store, counted as serving one operation at a
time. Redis does run its commands on one thread. Postgres serves as many as
it has connections and cores, so one is pessimistic for it. -/
def stores : List (Resource Work) := [
  { name := "redis", servers := 1,
    uses := (· matches .redisGet | .redisSet | .redisClaim | .redisFill | .redisDel) },
  { name := "postgres", servers := 1, uses := (· matches .pgRead | .pgUpsert) }]

end Catalog
