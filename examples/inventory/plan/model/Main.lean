import Planner.Interface
import Inventory

open Lean Planner Inventory

deriving instance ToJson for Op, Design

/-- What the stress test saw for one item. -/
structure Observation where
  sku : String
  /-- The stock `PUT` set before the load. -/
  initial : Nat
  /-- The stock in Postgres after it. -/
  stock : Int
  /-- Units in the reservations answered 200. -/
  acked : Nat
  deriving FromJson

/-- Every design's verdict, and the path each case of the workload takes. -/
def report : IO Unit :=
  let designs := [Design.checkThenDecrement, .readThenWrite, .conditionalUpdate, .soldOutFlag,
    .writeBehind]
  IO.println <| toJson <| designs.map fun d => Json.mkObj [
    ("design", toJson d),
    ("proved", decide (d ∈ verified)),
    ("counterexample", toJson <| (system d 1 fun _ => 1).refute [0, 1] (decide <| Safe 1 ·) 6),
    ("paths", Json.mkObj [
      ("available", toJson (availablePath d)), ("soldOut", toJson (soldOutPath d))])]

/-- What requests queue for when the backend shares a machine of `cores`
cores with both stores, and traffic falls on `hotItems` items.

- `hotRows`: a committing `UPDATE` holds its item's row lock until the commit
  is durable. Traffic is taken to fall equally on the hot items, which
  together serve as that many one-at-a-time locks.
- `connections`: every Postgres statement holds one of the pool's connections
  for as long as it runs. The designs size the pool at four per core.
- `redis`: Redis executes commands on a single thread.
- `cores`: every unit is charged to the cores for its whole duration. -/
def resources (cores hotItems : Nat) : List (Resource Op) := [
  { name := "hotRows", servers := hotItems, uses := (· == .pgCommit) },
  { name := "connections", servers := 4 * cores,
    uses := ([.pgRead, .pgCommit, .pgRefused].contains ·) },
  { name := "redis", servers := 1, uses := ([.redisGet, .redisSet, .redisScript].contains ·) },
  { name := "cores", servers := cores, uses := fun _ => true }]

/-- Rank the proven designs for the user's metric: the rate of reserves, some
finding stock and some a sold-out item, sustained under a higher applied rate.
A rate is sustained when no resource is asked to be busy more than all of the
time, so the rule is `Resource.capacity` for each of `resources`, at mean
prices; the smallest is the design's capacity, and the target is met when
every resource passes `Resource.sustains` at it. Both hold for any arrival
pattern, which suits a load generator that is not random. The latency rules
do not apply: nothing was asked about latency.

The prediction is an upper bound on demand and so a lower bound on capacity
for `cores` and `redis`: a price is the time a single client waits, which
includes the round trip and, for a commit, a disk sync during which no core
is busy. It leaves out:

- the write-ahead log, which commits on different rows share: Postgres
  flushes several commits in one sync, and no rule here models batching;
- load that falls unequally on the hot items, where the busiest row saturates
  before all of them together do;
- the request that takes an item's last unit and sets the flag, too rare to
  be a case of the workload;
- what happens above capacity: `sustainedPerSecond` assumes the excess
  waits or is shed without slowing the rest.

Reads one line of JSON holding the probe's `prices`, the user's
`requirements` and the target `machine`, of which it needs the `cores`. -/
def predict : IO Unit := do
  let input ← IO.ofExcept (Json.parse (← (← IO.getStdin).getLine))
  let rows ← IO.ofExcept do
    let price ← input.getObjVal? "prices" >>= Prices.ofJson Op.all "mean"
    let target ← need input ["requirements", "metric", "target"]
    let applied ← need input ["requirements", "load", "rate"]
    let available ← need input ["requirements", "workload", "available"] 1000
    let soldOut ← need input ["requirements", "workload", "soldOut"] 1000
    let resources :=
      resources (← need input ["machine", "cores"]) (← need input ["requirements", "data", "hot_items"])
    pure <| verified.map fun d =>
      let workload : Workload Op := [(available, availablePath d), (soldOut, soldOutPath d)]
      let capacities := resources.filterMap fun r => (r.name, ·) <$> r.capacity price workload
      let capacity := (capacities.map (·.2)).min?.getD 0
      (capacity, Json.mkObj [("design", toJson d),
        ("resourcesPerSecond", Json.mkObj (capacities.map fun (name, rate) => (name, toJson rate))),
        ("capacityPerSecond", toJson capacity),
        ("sustainedPerSecond", toJson (min applied capacity)),
        ("targetPerSecond", toJson target),
        ("meetsTarget", resources.all (·.sustains price workload target))])
  IO.println <| toJson <| (rows.mergeSort (·.1 ≥ ·.1)).map (·.2)

/-- Read observations as one line of JSON; print the items that violate `Safe`. -/
def check : IO Unit := do
  let line ← (← IO.getStdin).getLine
  let observations : Array Observation ← IO.ofExcept (Json.parse line >>= fromJson?)
  IO.println <| toJson <| observations.filterMap fun o =>
    if Safe o.initial { stock := o.stock, counter := o.stock, acked := o.acked } then none
    else some o.sku

def main : List String → IO Unit
  | ["predict"] => predict
  | ["check"] => check
  | _ => report
