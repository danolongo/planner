"""Run a plan's Lean model: its report on the designs, or its ranking of the
proven ones for one of the plan's machines.

All the reasoning is in the model. This copies the plugin's core into the
model's directory, refuses a model whose copy no longer matches it, and hands
the model one line of JSON: the requirements agreed with the user and, to
rank, the prices the probe measured and the facts of the machine to predict
for. A ranking also says whether the prices were measured on that machine.
"""

import argparse
import json
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

from planner.requirements import Requirements
from planner.runner import seal

CORE = Path(__file__).parents[1] / "lean"
# What a plan's copy must keep as the plugin has it: the proof check and the search budget.
CHECKED = ("Planner", "Planner.lean")


def copy(model: Path) -> None:
    """Copy the core into `model/core`, and its toolchain into `model` for Lake to adopt."""
    shutil.rmtree(model / "core" / "Planner", ignore_errors=True)
    shutil.copytree(CORE, model / "core", ignore=shutil.ignore_patterns(".*"), dirs_exist_ok=True)
    shutil.copy(CORE / "lean-toolchain", model)


def ask(model: Path, question: dict, *args: str) -> str:
    """The model's answer to `question`, if its core is still the plugin's."""
    if seal(*(model / "core" / name for name in CHECKED)) != seal(*(CORE / name for name in CHECKED)):
        raise PermissionError("the plan's core differs from the plugin's: copy it again and rebuild, "
                              "or it was edited")
    answer = subprocess.run(["lake", "-d", str(model), "exe", "model", *args], input=json.dumps(question),
                            text=True, stdout=subprocess.PIPE)
    if answer.returncode:
        sys.exit(answer.returncode)  # the model has said why on stderr
    return answer.stdout


def measured_on(priced: dict, name: str, facts: dict) -> bool:
    """Whether the prices were measured on the machine `name` with these facts,
    as far as can be checked: the probe ran under that name, and every fact the
    machine's table states that the probe also saw is alike. A machine described
    by hand states only a few facts; one that shares none with the probe's
    cannot be checked, so it does not match."""
    seen = priced.get("fingerprint", {})
    shared = seen.keys() & facts.keys()
    return priced["machine"] == name and bool(shared) and all(seen[f] == facts[f] for f in shared)


def rank(model: Path, requirements: dict, machines: Path, prices: Path, machine: str) -> dict:
    priced = json.loads(prices.read_text())
    facts = tomllib.loads(machines.read_text())[machine]
    question = {"prices": priced["prices"], "requirements": requirements, "machine": facts}
    return {
        "machine": machine,
        "priced_on": priced["machine"],
        # Prices from another machine still order the designs; their figures are not predictions.
        "absolute": measured_on(priced, machine, facts),
        "ranking": json.loads(ask(model, question, "predict")),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("copy", help="copy the plugin's core into a model's directory").add_argument(
        "model", type=Path, help="the model's Lake project")
    report = commands.add_parser("report", help="print the model's report on its designs")
    ranking = commands.add_parser("rank", help="rank the proven designs for one machine")
    for command in (report, ranking):
        command.add_argument("model", type=Path, help="the model's Lake project")
        command.add_argument("requirements", type=Path, help="TOML agreed with the user")
    ranking.add_argument("machines", type=Path, help="TOML with a table of facts per machine")
    ranking.add_argument("prices", type=Path, help="JSON written by planner.probe")
    ranking.add_argument("--machine", default="local", help="the machine to predict for")
    args = parser.parse_args()
    if args.command == "copy":
        return copy(args.model)
    requirements = tomllib.loads(args.requirements.read_text())
    Requirements.model_validate(requirements)
    if args.command == "report":
        sys.stdout.write(ask(args.model, {"requirements": requirements}))
    else:
        json.dump(rank(args.model, requirements, args.machines, args.prices, args.machine), sys.stdout, indent=2)


if __name__ == "__main__":
    main()
