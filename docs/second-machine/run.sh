#!/usr/bin/env bash
# One round of the second-machine experiment: on a machine made of the given
# CPUs, price every example's units, then run its sealed suite against its
# backend. Stores, probe clients, backend and load generator all share the CPUs.
#
#   run.sh MACHINE CPUS ROUND      e.g.  run.sh small 0,1 2
#
# Needs POSTGRES, REDIS, PLANNER_POSTGRES and PLANNER_REDIS, as the README says.
set -euo pipefail
machine=$1 cpus=$2 round=$3
cd "$(dirname "$0")/../.."
data=docs/second-machine/data
planner() { taskset -c "$cpus" uv run python -m "$@"; }

for pid in $(pgrep -x postgres) $(pgrep -x redis-server); do taskset -a -cp "$cpus" "$pid" >/dev/null; done

# example, its plan directory, its model directory
while read -r example plan model; do
  mkdir -p "$data/$example"
  planner planner.probe --machine "$machine" "$plan/units.toml" > "$data/$example/prices-$machine-$round.json"
  redis-cli -u "$REDIS" flushall >/dev/null
  seal=$(planner planner.runner seal "$plan/suite" "$model")
  planner planner.runner run "$seal" "examples/$example/backend" "$plan/suite" "$model" \
    > "$data/$example/measured-$machine-$round.json"
done <<'PLANS'
order-service examples/order-service lean
inventory examples/inventory/plan examples/inventory/plan/model
catalog examples/catalog/plan examples/catalog/plan/model
PLANS
