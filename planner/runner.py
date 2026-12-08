"""Run a sealed test suite against a submitted backend.

The seal is a checksum of the suite and of the files sealed with it. It makes
a changed suite visible, not impossible: anyone who can edit the suite can seal
it again. The user keeps the seal of the suite they agreed to, the runner
refuses a suite that no longer matches the seal it is given, and every result
carries that seal, so the user can check that a result came from their tests.
"""

import argparse
import contextlib
import hashlib
import json
import math
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path
from xml.etree import ElementTree

from planner.machine import fingerprint


def _files(root: Path):
    """The files a seal covers under `root`, a file or a directory, skipping
    hidden directories such as build output and the caches an interpreter
    leaves behind."""
    if root.is_file():
        yield Path(root.name), root
        return
    if not root.is_dir():
        raise FileNotFoundError(root)
    for file in sorted(root.rglob("*")):
        relative = file.relative_to(root)
        skipped = any(part.startswith(".") or part == "__pycache__" for part in relative.parts[:-1])
        if file.is_file() and not skipped:
            yield relative, file


def seal(*paths: Path) -> str:
    """Checksum of every file under `paths`."""
    digest = hashlib.sha256()
    for root in paths:
        for relative, file in _files(root):
            digest.update(str(relative).encode() + b"\0" + file.read_bytes())
    return digest.hexdigest()


def _number(text: str | None) -> float | None:
    try:
        number = float(text)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _why(problem: ElementTree.Element) -> str:
    if problem.tag == "skipped":  # a skip, or an expected failure
        return f"did not pass: {problem.get('type')}: {problem.get('message')}"
    return problem.text or problem.get("message")


def _tests(junit: Path, hidden: list[str], show_hidden: bool = False):
    """Verdicts from a junit report. A test passed only if it ran and passed:
    skipped, xfail and xpass do not count. `hidden` names the suite's files whose
    tests the builder must not be able to read back from a failure."""
    modules = tuple(name.removesuffix(".py").replace("/", ".") for name in hidden)
    for case in ElementTree.parse(junit).iter("testcase"):
        problem = next((child for child in case if child.tag in ("failure", "error", "skipped")), None)
        secret = (case.get("classname") + ".").startswith(tuple(module + "." for module in modules))
        properties = {p.get("name"): _number(p.get("value")) for p in case.iter("property")}
        yield {
            "test": f"{case.get('classname')}::{case.get('name')}",
            "passed": problem is None,
            # Hidden scenarios stay hidden from the builder: it gets the verdict and nothing else.
            "detail": None if problem is None or (secret and not show_hidden) else _why(problem),
            # Only numbers are measurements; anything else a test records is left out.
            "measured": {name: value for name, value in properties.items() if value is not None},
        }


def run(sealed: str, suite: Path, build: Path, *also_sealed: Path, show_hidden: bool = False) -> dict:
    """Test a snapshot of the source in `build` against the sealed `suite`.
    `show_hidden` also reports why hidden tests failed, for whoever is not the builder."""
    if seal(suite, *also_sealed) != sealed:
        raise PermissionError("the suite or a file sealed with it has changed since the seal was taken")
    with tempfile.TemporaryDirectory() as tmp:
        snapshot = shutil.copytree(build, Path(tmp, "build"))
        junit = Path(tmp, "junit.xml")
        contract = tomllib.loads((suite / "suite.toml").read_text())
        # A suite names the packages its own fixtures import; the plugin ships none of them.
        timeout = contract["timeout"]  # seconds; a hung backend must not hang the run
        packages = [arg for package in contract.get("requires", []) for arg in ("--with", package)]
        log = Path(tmp, "pytest.log")
        with log.open("w") as out:  # a file, not a pipe that a surviving child could hold open
            pytest = subprocess.Popen(
                ["uv", "run", "--project", str(Path(__file__).parents[1]), *packages, "python", "-m", "pytest", str(suite.resolve()), f"--rootdir={suite.resolve()}",
                 "-p", "planner.fixtures", "-p", "no:cacheprovider",
                 # An unexpected pass fails, so that the report tells it from a pass.
                 "-o", "xfail_strict=true", f"--junitxml={junit}"],
                cwd=tmp, stdout=out, stderr=subprocess.STDOUT, start_new_session=True,
                env=os.environ | {"PLANNER_BUILD": str(snapshot), "PYTHONDONTWRITEBYTECODE": "1"},
            )
            timed_out = False
            try:
                pytest.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                timed_out = True
            finally:  # whatever the suite started goes with it, on time or not
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(pytest.pid, signal.SIGKILL)
                pytest.wait()
        tests = list(_tests(junit, contract["hidden"], show_hidden)) if junit.exists() else []
        output = log.read_text()
    result = {
        "sealed": sealed,
        "fingerprint": fingerprint(),
        "passed": bool(tests) and all(test["passed"] for test in tests),
        "tests": tests,
    }
    if timed_out:
        result |= {"passed": False, "error": f"the suite ran longer than its timeout of {timeout} s and was stopped"}
    elif not tests:  # pytest never got as far as running a test: say what stopped it
        result["error"] = "\n".join(output.splitlines()[-40:])
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    sealing = commands.add_parser("seal", help="print the checksum of a suite")
    sealing.add_argument("paths", type=Path, nargs="+", help="the suite, then files and directories sealed with it")
    running = commands.add_parser("run", help="test a backend against a sealed suite")
    running.add_argument("sealed", help="the seal the suite must match")
    running.add_argument("build", type=Path, help="backend source directory")
    running.add_argument("paths", type=Path, nargs="+", help="the suite, then files and directories sealed with it")
    running.add_argument("--show-hidden", action="store_true", help="also say why hidden tests failed")
    args = parser.parse_args()
    if args.command == "seal":
        print(seal(*args.paths))
    else:
        json.dump(run(args.sealed, args.paths[0], args.build, *args.paths[1:],
                      show_hidden=args.show_hidden), sys.stdout, indent=2)


if __name__ == "__main__":
    main()
