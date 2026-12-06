"""Ask a Lean model to rank its proven designs on measured hardware.

All the reasoning is in the model. This only hands it one line of JSON holding
the prices the probe measured and the requirements agreed with the user, and
prints the model's answer.
"""

import argparse
import json
import subprocess
import tomllib
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("requirements", type=Path, help="TOML agreed with the user")
    parser.add_argument("calibration", type=Path, help="JSON written by planner.probe")
    parser.add_argument("model", nargs=argparse.REMAINDER, help="command that runs the model's executable")
    args = parser.parse_args()
    question = {
        "prices": json.loads(args.calibration.read_text())["prices"],
        "requirements": tomllib.loads(args.requirements.read_text()),
    }
    subprocess.run([*args.model, "predict"], input=json.dumps(question), text=True, check=True)


if __name__ == "__main__":
    main()
