"""Ask a Lean model to rank its proven designs for one of the plan's machines.

All the reasoning is in the model. This only hands it one line of JSON holding
the prices the probe measured, the requirements agreed with the user and the
facts of the machine to predict for, and says whether the prices were measured
on that machine.
"""

import argparse
import json
import subprocess
import sys
import tomllib
from pathlib import Path


def measured_on(priced: dict, name: str, facts: dict) -> bool:
    """Whether the prices were measured on the machine `name` with these facts,
    as far as can be checked: the probe ran under that name, and every fact of
    the hardware it saw is recorded alike for the machine. `planner.machine`
    records all of them for a detected machine; a machine described by hand
    rarely matches."""
    seen = priced.get("fingerprint", {})
    return priced["machine"] == name and bool(seen) and seen.items() <= facts.items()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--machine", default="local", help="the machine to predict for")
    parser.add_argument("requirements", type=Path, help="TOML agreed with the user")
    parser.add_argument("machines", type=Path, help="TOML with a table of facts per machine")
    parser.add_argument("prices", type=Path, help="JSON written by planner.probe")
    parser.add_argument("model", nargs=argparse.REMAINDER, help="command that runs the model's executable")
    args = parser.parse_args()
    priced = json.loads(args.prices.read_text())
    facts = tomllib.loads(args.machines.read_text())[args.machine]
    question = {
        "prices": priced["prices"],
        "requirements": tomllib.loads(args.requirements.read_text()),
        "machine": facts,
    }
    answer = subprocess.run([*args.model, "predict"], input=json.dumps(question), text=True,
                            check=True, stdout=subprocess.PIPE).stdout
    json.dump({
        "machine": args.machine,
        "priced_on": priced["machine"],
        # Prices from another machine still order the designs; their figures are not predictions.
        "absolute": measured_on(priced, args.machine, facts),
        "ranking": json.loads(answer),
    }, sys.stdout, indent=2)


if __name__ == "__main__":
    main()
