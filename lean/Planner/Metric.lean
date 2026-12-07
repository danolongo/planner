/-!
Rules for turning what a design does into a prediction of how it performs.

A model declares its own units: whatever operations its designs perform that
take time worth counting. The probe prices each unit on the target hardware,
and the rules here combine those prices. Each rule states the assumption it
rests on; a model uses the rules whose assumptions fit its system and metric.

All times are in nanoseconds.
-/
namespace Planner
variable {υ : Type}

/-- What one of each unit costs on the target hardware. -/
abbrev Prices (υ : Type) := υ → Nat

/-- The units one request performs, in order. -/
abbrev Path (υ : Type) := List υ

/-- Time to perform a path's units one after another. With mean prices this is
exactly the mean. With 99th-percentile prices it bounds a lower percentile:
of `n` units, at most `n` in a hundred requests have some unit slower than its
99th percentile. -/
def Path.time (price : Prices υ) (path : Path υ) : Nat := (path.map price).sum

theorem Path.time_append (price : Prices υ) (a b : Path υ) :
    Path.time price (a ++ b) = Path.time price a + Path.time price b := by
  simp [Path.time]

/-- A path that performs a subset of another's units is no slower on any
hardware: a ranking that needs no measurement. -/
theorem Path.time_le_of_sublist (price : Prices υ) {a b : Path υ} (h : a.Sublist b) :
    Path.time price a ≤ Path.time price b := by
  induction h with
  | slnil => simp
  | cons _ _ ih => simp only [Path.time, List.map_cons, List.sum_cons] at *; omega
  | cons_cons _ _ ih => simp only [Path.time, List.map_cons, List.sum_cons] at *; omega

/-- Each case of a workload: its share of requests and the path they take. -/
abbrev Workload (υ : Type) := List (Nat × Path υ)

namespace Workload

/-- Time per request averaged over the workload. Exact for mean prices; says
nothing about a percentile, which the rare slow case decides. -/
def mean (price : Prices υ) (w : Workload υ) : Nat :=
  (w.map fun (share, path) => share * path.time price).sum / (w.map (·.1)).sum

/-- Time of the slowest case. No percentile of the workload exceeds the same
percentile of its slowest case, so with percentile prices this bounds the tail
of the work itself. It is not a bound on what a client sees: waiting for a
resource, contention between requests and stalls of the machine come on top,
and measured tails have been 1.2 to 2.4 times above it. -/
def worst (price : Prices υ) (w : Workload υ) : Nat :=
  (w.map (·.2.time price)).foldr max 0

/-- The workload as seen by one resource: only the units that occupy it. -/
def on (uses : υ → Bool) (w : Workload υ) : Workload υ :=
  w.map fun (share, path) => (share, path.filter uses)

end Workload

/-- Something requests queue for: a connection pool, the CPUs, a row lock. -/
structure Resource (υ : Type) where
  name : String
  /-- How many requests it serves at once. -/
  servers : Nat
  /-- Whether a unit occupies it. -/
  uses : υ → Bool

namespace Resource

/-- Time an average request occupies the resource. -/
def demand (r : Resource υ) (price : Prices υ) (w : Workload υ) : Nat :=
  (w.on r.uses).mean price

/-- Whether the resource keeps up with `rate` requests per second: it cannot
be busy more than all of the time. Holds for any arrival pattern. -/
def sustains (r : Resource υ) (price : Prices υ) (w : Workload υ) (rate : Nat) : Bool :=
  rate * r.demand price w ≤ r.servers * 1000000000

/-- The highest rate the resource sustains; `none` if no request uses it. -/
def capacity (r : Resource υ) (price : Prices υ) (w : Workload υ) : Option Nat :=
  match r.demand price w with
  | 0 => none
  | demand => some (r.servers * 1000000000 / demand)

/-- Mean time in the resource at `rate`, waiting included; `none` once it is
saturated. Assumes requests arrive independently at random, and applies the
single-server queueing formula at the resource's utilisation: exact for one
server, pessimistic for several. -/
def queued (r : Resource υ) (price : Prices υ) (w : Workload υ) (rate : Nat) : Option Nat :=
  let demand := r.demand price w
  let busy := rate * demand
  let room := r.servers * 1000000000
  if busy < room then some (demand * room / (room - busy)) else none

end Resource
end Planner
