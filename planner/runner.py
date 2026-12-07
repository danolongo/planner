"""Run a sealed test suite against a submitted backend.

A suite is sealed by hashing it. The hash goes to the user, the runner refuses
to run a suite that no longer matches it, and every result carries it, so a
result can always be tied to the tests the user agreed to.
"""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path
from xml.etree import ElementTree

from planner.machine import fingerprint


def seal(*paths: Path) -> str:
    """Hash of every file under `paths`, skipping hidden directories such as build
    output and the caches an interpreter leaves behind."""
    digest = hashlib.sha256()
    for root in paths:
        for file in sorted(p for p in root.rglob("*") if p.is_file()):
            relative = file.relative_to(root)
            if not any(part.startswith(".") or part == "__pycache__" for part in relative.parts):
                digest.update(str(relative).encode() + b"\0" + file.read_bytes())
    return digest.hexdigest()


def _tests(junit: Path, hidden: list[str]):
    """Verdicts from a junit report. `hidden` names the suite's files whose tests
    the builder must not be able to read back from a failure."""
    modules = tuple(name.removesuffix(".py").replace("/", ".") for name in hidden)
    for case in ElementTree.parse(junit).iter("testcase"):
        problem = next((child for child in case if child.tag in ("failure", "error")), None)
        secret = (case.get("classname") + ".").startswith(tuple(module + "." for module in modules))
        yield {
            "test": f"{case.get('classname')}::{case.get('name')}",
            "passed": problem is None,
            # Hidden scenarios stay hidden from the builder: it gets the verdict, not the trace.
            "detail": None if problem is None else problem.get("message") if secret else problem.text,
            "measured": {p.get("name"): float(p.get("value")) for p in case.iter("property")},
        }


def run(sealed: str, suite: Path, build: Path, *also_sealed: Path) -> dict:
    """Test a snapshot of the source in `build` against the sealed `suite`."""
    if seal(suite, *also_sealed) != sealed:
        raise PermissionError("the suite no longer matches its seal")
    with tempfile.TemporaryDirectory() as tmp:
        snapshot = shutil.copytree(build, Path(tmp, "build"))
        junit = Path(tmp, "junit.xml")
        contract = tomllib.loads((suite / "suite.toml").read_text())
        # A suite names the packages its own fixtures import; the plugin ships none of them.
        packages = [arg for package in contract.get("requires", []) for arg in ("--with", package)]
        subprocess.run(
            ["uv", "run", "--project", str(Path(__file__).parents[1]), *packages, "python", "-m", "pytest", str(suite.resolve()), f"--rootdir={suite.resolve()}",
             "-p", "planner.fixtures", "-p", "no:cacheprovider", f"--junitxml={junit}"],
            cwd=tmp, capture_output=True,
            env=os.environ | {"PLANNER_BUILD": str(snapshot), "PYTHONDONTWRITEBYTECODE": "1"},
        )
        tests = list(_tests(junit, contract["hidden"]))
    return {
        "sealed": sealed,
        "fingerprint": fingerprint(),
        "passed": bool(tests) and all(test["passed"] for test in tests),
        "tests": tests,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    sealing = commands.add_parser("seal", help="print the seal of a suite")
    sealing.add_argument("paths", type=Path, nargs="+", help="the suite, then anything sealed with it")
    running = commands.add_parser("run", help="test a backend against a sealed suite")
    running.add_argument("sealed", help="the seal the suite must match")
    running.add_argument("build", type=Path, help="backend source directory")
    running.add_argument("paths", type=Path, nargs="+", help="the suite, then anything sealed with it")
    args = parser.parse_args()
    if args.command == "seal":
        print(seal(*args.paths))
    else:
        json.dump(run(args.sealed, args.paths[0], args.build, *args.paths[1:]), sys.stdout, indent=2)


if __name__ == "__main__":
    main()
