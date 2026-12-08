/-!
Rules for turning what a design does into a prediction of how it performs.

A model declares its own units: whatever operations its designs perform that
take time worth counting. The probe prices each unit on the target hardware,
and the rules here combine those prices. Each rule states the assumption it
rests on; a model uses the rules whose assumptions fit its system and metric.

The rules are definitions, not theorems. Nothing here proves how fast a
system is: a figure they give is an estimate that is as good as its
assumptions and its prices, and the measurement is what checks it. The two
theorems below are about the arithmetic of paths only: a path's time is the
sum of its parts', and a path that performs a subset of another's units is no
slower, at any prices.

All times are in nanoseconds.
-/
namespace Planner
variable {υ : Type}

/-- A model's units, every one of them listed, so that none goes unpriced. -/
class Units (υ : Type) where
  all : List υ
  complete : ∀ u, u ∈ all

/-- What one of each unit costs on the target hardware. -/
abbrev Prices (υ : Type) := υ → Nat

/-- The units one request performs, in order. -/
abbrev Path (υ : Type) := List υ

/-- Time to perform a path's units one after another. With mean prices this is
the mean, if the units' means add up as the path does. With 99th-percentile
prices it is an estimate: of `n` units, at most `n` in a hundred requests have
some unit slower than its 99th percentile, an argument this file does not
prove. -/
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

/-- Each case of a workload: its share of requests and the path they take.
The shares add up to more than nothing. -/
structure Workload (υ : Type) where
  cases : List (Nat × Path υ)
  shares : 0 < (cases.map (·.1)).sum

namespace Workload

/-- The workload of these cases; fails if their shares add up to nothing. -/
def of (cases : List (Nat × Path υ)) : Except String (Workload υ) :=
  if h : 0 < (cases.map (·.1)).sum then pure ⟨cases, h⟩
  else throw "the shares of the workload add up to nothing"

/-- Time per request averaged over the workload. Exact for mean prices; says
nothing about a percentile, which the rare slow case decides. -/
def mean (price : Prices υ) (w : Workload υ) : Nat :=
  (w.cases.map fun (share, path) => share * path.time price).sum / (w.cases.map (·.1)).sum

/-- Time of the slowest case. Assumes no percentile of the workload exceeds
the same percentile of its slowest case, so that with percentile prices this
estimates the tail of the work itself. Waiting for a resource, contention
between requests and stalls of the machine come on top. It is an estimate at
whatever percentile the prices are, to be checked against the measurement. -/
def worst (price : Prices υ) (w : Workload υ) : Nat :=
  (w.cases.map (·.2.time price)).foldr max 0

/-- The workload as seen by one resource: only the units that occupy it. -/
def on (uses : υ → Bool) (w : Workload υ) : Workload υ :=
  ⟨w.cases.map fun (share, path) => (share, path.filter uses), by simpa [Function.comp_def] using w.shares⟩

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

/-- Whether the resource keeps up with `rate` requests per second: it must
have some of its time to spare, since one busy all of the time builds a queue
that never drains. A condition every arrival pattern needs, which assumes
only that `demand` is the mean time a request occupies the resource; it says
nothing about how long requests wait. -/
def sustains (r : Resource υ) (price : Prices υ) (w : Workload υ) (rate : Nat) : Bool :=
  rate * r.demand price w < r.servers * 1000000000

/-- The highest rate the resource sustains; `none` if no request uses it. -/
def capacity (r : Resource υ) (price : Prices υ) (w : Workload υ) : Option Nat :=
  match r.demand price w with
  | 0 => none
  | demand => some ((r.servers * 1000000000 - 1) / demand)

/-- Mean time in the resource at `rate`, waiting included; `none` once it is
saturated. Assumes requests arrive independently at random, and applies the
single-server queueing formula at the resource's utilisation: exact for one
server whose service times are exponentially distributed, and under that
assumption pessimistic for several. Service times that vary less wait less
than this, ones that vary more wait longer. -/
def queued (r : Resource υ) (price : Prices υ) (w : Workload υ) (rate : Nat) : Option Nat :=
  let demand := r.demand price w
  let busy := rate * demand
  let room := r.servers * 1000000000
  if busy < room then some (demand * room / (room - busy)) else none

end Resource

/-- A server that takes everything waiting as one batch: a log that syncs once
for all pending writes, a flusher, a pipeline. A batch costs `once`, plus
`each` for every request in it. -/
structure Batch (υ : Type) where
  name : String
  once : Path υ
  each : Path υ

namespace Batch

/-- Requests per batch at `rate` requests per second, in the steady state where
one batch follows another without pause: those that arrive during a batch form
the next, so `size = rate × (once + size × each)`. Never less than one. `none`
when the per-request work alone outruns the server, which no batching cures. -/
def size (b : Batch υ) (price : Prices υ) (rate : Nat) : Option Nat :=
  let each := rate * b.each.time price
  if each < 1000000000 then
    let room := 1000000000 - each
    some (max 1 ((rate * b.once.time price + room - 1) / room))
  else none

/-- Time to serve one batch at `rate`. -/
def service (b : Batch υ) (price : Prices υ) (rate : Nat) : Option Nat :=
  (b.size price rate).map fun size => b.once.time price + size * b.each.time price

/-- Mean time of a request through the batch server: on average half of the
batch in flight when it arrives, then its own. Assumes arrivals spread evenly
in time; pessimistic at low rates, where the server is often idle and a
request waits for no one. -/
def mean (b : Batch υ) (price : Prices υ) (rate : Nat) : Option Nat :=
  (b.service price rate).map (· * 3 / 2)

/-- The slowest a request passes when no batch is slower than `service`: it
just misses one batch and waits for all of it, then for its own. With
percentile prices this estimates the tail, on the same terms as
`Workload.worst`. -/
def worst (b : Batch υ) (price : Prices υ) (rate : Nat) : Option Nat :=
  (b.service price rate).map (· * 2)

end Batch
end Planner
