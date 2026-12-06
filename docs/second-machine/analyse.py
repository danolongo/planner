"""Tabulate the second-machine experiment: prices, predictions, measurements."""
import json, statistics, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]; DATA = ROOT / "docs/second-machine/data"
PLANS = {
    "order-service": ("examples/order-service/suite/requirements.toml", ["lake", "-d", "lean", "exe", "order-service"]),
    "inventory": ("examples/inventory/plan/suite/requirements.toml", ["lake", "-d", "examples/inventory/plan/model", "exe", "inventory"]),
    "catalog": ("examples/catalog/plan/suite/requirements.toml", ["lake", "-d", "examples/catalog/plan/model", "exe", "catalog"]),
}
MACHINES = ["local", "small", "tiny"]; ROUNDS = [1, 2, 3, 4]

def rank(example, machine, prices):
    req, model = PLANS[example]
    out = subprocess.run([sys.executable, "-m", "planner.rank", "--machine", machine, req,
                          "docs/second-machine/machines.toml", str(prices), *model],
                         cwd=ROOT, capture_output=True, text=True, check=True).stdout
    (DATA / example / f"rank-{machine}-from-{prices.stem.removeprefix('prices-')}.json").write_text(out)
    return json.loads(out)["ranking"]

def span(xs, scale=1.0, digits=2):
    xs = [x * scale for x in xs if x is not None]
    if not xs: return "saturated"
    return f"{statistics.median(xs):.{digits}f} ({min(xs):.{digits}f}–{max(xs):.{digits}f})"

for example in PLANS:
    print(f"\n## {example}\n")
    prices = {m: [json.loads((DATA / example / f"prices-{m}-{r}.json").read_text()) for r in ROUNDS] for m in MACHINES}
    print("### unit mean prices, µs: median (min–max) over rounds; ratio to local\n")
    print("| unit | " + " | ".join(MACHINES) + " | small/local | tiny/local |\n|---|---|---|---|---|---|")
    for unit in prices["local"][0]["prices"]:
        med = {m: statistics.median(p["prices"][unit]["mean"] for p in prices[m]) for m in MACHINES}
        print(f"| {unit} | " + " | ".join(span([p["prices"][unit]["mean"] for p in prices[m]], 1e-3, 0) for m in MACHINES)
              + f" | {med['small']/med['local']:.2f} | {med['tiny']/med['local']:.2f} |")
    print("\n### unit p99 prices, µs\n")
    print("| unit | " + " | ".join(MACHINES) + " |\n|---|---|---|---|")
    for unit in prices["local"][0]["prices"]:
        print(f"| {unit} | " + " | ".join(span([p["prices"][unit]["p99"] for p in prices[m]], 1e-3, 0) for m in MACHINES) + " |")
    print("\nsteal %:", {m: [p["steal_percent"] for p in prices[m]] for m in MACHINES})

    print("\n### predictions and measurements\n")
    for m in MACHINES:
        own = [rank(example, m, DATA / example / f"prices-{m}-{r}.json") for r in ROUNDS]
        borrowed = [rank(example, m, DATA / example / f"prices-local-{r}.json") for r in ROUNDS] if m != "local" else None
        measured = [json.loads((DATA / example / f"measured-{m}-{r}.json").read_text()) for r in ROUNDS]
        print(f"**{m}**")
        for label, ranks in (("own prices", own), ("local prices", borrowed)):
            if not ranks: continue
            print(f"- {label}: order per round: " + "; ".join(" > ".join(d["design"] for d in rk) for rk in ranks))
            for design in sorted({d["design"] for d in ranks[0]}):
                rows = [next(d for d in rk if d["design"] == design) for rk in ranks]
                figs = []
                for key in rows[0]:
                    if key.endswith("Ns") and not key.startswith("target"):
                        figs.append(f"{key} ms {span([row[key] for row in rows], 1e-6)}")
                    if key == "capacityPerSecond":
                        figs.append(f"capacity/s {span([row[key] for row in rows], 1, 0)}")
                        limit = [min(row['resourcesPerSecond'], key=row['resourcesPerSecond'].get) for row in rows]
                        figs.append(f"limit {sorted(set(limit))}")
                figs.append(f"meets {[row['meetsTarget'] for row in rows]}")
                print(f"  - {design}: " + ", ".join(figs))
        print(f"- measured: suite passed {[t['passed'] for t in measured]}")
        metric = [next((t for t in run["tests"] if t["measured"]), None) for run in measured]
        for key in ("mean", "p50", "p99"):
            print(f"  - {key} ms {span([t['measured'][key] for t in metric if t], 1e3)}")
        print(f"  - throughput/s {span([t['measured']['throughput'] for t in metric if t], 1, 0)}")
        for run in measured:
            for t in run["tests"]:
                if not t["passed"]: print(f"  - FAILED {t['test'].split('::')[-1]}: {str(t['detail'])[:200]}")
        print()
