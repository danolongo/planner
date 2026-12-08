# Planner

A Claude Code plugin that plans and builds backends: it grills the user for
requirements, models candidate designs in Lean (invariants proven of the model, cost
estimates), ranks them against a user-defined performance metric grounded in
measured prices, then builds the winner against a stress-test suite agreed
beforehand. The proof is about the model; the suite and the builder following
the contract are what tie the code to it.

## Implementation rules (strict)

Forward these rules verbatim to every subagent that writes code.

- **Write each language the way that language is meant to be written.** Follow
  its paradigms and idioms; do not port habits from another language.
- **A lot of code is a red flag.** Prefer the smallest straightforward solution.
  If something is growing, stop and look for a simpler design.
- **Use existing, well-maintained tools and libraries** before writing our own.
- **Simple, straightforward, fast, reliable** — in that order of how to resolve
  a doubt.
- **Commit progressively.** One small commit per working step, pushed as you go,
  not one large commit at the end.

## Stack

- Plugin glue, runner, probes, tests: Python.
- Specs, invariants, cost model: Lean 4.
- Python orchestrates native measurement tools; it never sits in the
  measurement path itself.
- A plan names its machines: `local`, detected, and the deployment targets,
  agreed with the user. Prices belong to the machine they were measured on.
  A model reads the facts it depends on and assumes none.
- The plugin's code names no technology. Units are declared by each model,
  measured by recipes in the plan, and combined by the rules in
  `lean/Planner/Metric.lean`. Technology knowledge belongs in
  `skills/plan-backend/units.md` and in a plan's own files.

## Commands

- `lake -d lean build` checks the core's proofs.
- `uv run pytest` runs the Python tests.
- The repository holds no example code. `skills/plan-backend/example.md` is
  the worked example the skill imitates, and `docs/examples/` records the
  backends built with it and what they showed. Keep both current when the
  core changes: `tests/test_example.py` builds the model listings in
  `example.md` against the core and checks the verdicts it claims.
- Cloud sessions cannot reach `release.lean-lang.org`, so `elan` cannot install
  Lean there. Unpack the release archive from the `leanprover/lean4` GitHub
  releases instead and put its `bin` on the `PATH`.
