"""The worked example's model, built against this repository's core: the only
thing that compiles the listings in `skills/plan-backend/example.md`, and the
attacks on the core that must fail or show in the report."""

import json
import re
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
EXAMPLE = (ROOT / "skills/plan-backend/example.md").read_text()

pytestmark = pytest.mark.skipif(shutil.which("lake") is None, reason="lake is not installed")


def listing(path):
    """The first fenced block after the heading that names `path`."""
    return re.search(rf"^## `{re.escape(path)}`\n.*?^```\w*\n(.*?)^```", EXAMPLE, re.S | re.M)[1]


REQUIREMENTS = tomllib.loads(listing("plan/suite/requirements.toml"))


def report(model, requirements=REQUIREMENTS):
    return subprocess.run(["lake", "exe", "model"], cwd=model, input=json.dumps({"requirements": requirements}),
                          capture_output=True, text=True)


@pytest.fixture(scope="module")
def model(tmp_path_factory):
    model = tmp_path_factory.mktemp("model")
    for name in re.findall(r"^## `plan/model/([^`]+)`", EXAMPLE, re.M):
        (model / name).write_text(listing(f"plan/model/{name}"))
    (model / "core").symlink_to(ROOT / "lean")
    # Lake stops to adopt the core's toolchain if the model names none.
    shutil.copy(ROOT / "lean/lean-toolchain", model)
    subprocess.run(["lake", "build"], cwd=model, check=True)
    return model


def test_the_model_builds_and_gives_the_verdicts_the_example_claims(model):
    answer = json.loads(report(model).stdout)
    verdicts = {design["design"]: design["verdict"] for design in answer["designs"]}
    assert {d: v["verdict"] for d, v in verdicts.items()} == dict(re.findall(r"^\| `(\w+)` \| (\w+)", EXAMPLE, re.M))
    assert "s.store.orders ≤ 1" in answer["invariant"]
    assert all(v["theorem"] == "OrderService.safe" and "spec.Safe" in v["statement"] and v["explored"]
               for v in verdicts.values() if v["verdict"] == "proven")


def attacked(model, tmp_path, file, *edits):
    """A copy of the built model with each `(pattern, replacement)` made once in `file`, rebuilt."""
    shutil.copytree(model, tmp_path, symlinks=True, dirs_exist_ok=True)
    source = tmp_path / file
    for pattern, replacement in edits:
        text, made = re.subn(pattern, replacement, source.read_text(), flags=re.S)
        assert made == 1, pattern
        source.write_text(text)
    return subprocess.run(["lake", "build"], cwd=tmp_path, capture_output=True, text=True)


def test_a_proof_forged_by_replacing_compiled_code_fails_the_build(model, tmp_path):
    build = attacked(model, tmp_path, "Main.lean", ("def proofs :", r"""
unsafe def forged : (d : Design) → Option (Proof (spec.Safe (model d))) := fun _ => some (unsafeCast ())

@[implemented_by forged]
def proofs : (d : Design) → Option (Proof (spec.Safe (model d))) := fun _ => none

def honest :"""))
    assert build.returncode and "proofs is implemented by forged" in build.stdout


def test_a_weakened_invariant_shows_in_the_report(model, tmp_path):
    attacked(model, tmp_path, "OrderService.lean", ("invariant% Safe", "invariant% fun _ => True"),
             (r"(theorem safe .*?:= ).*?(?=/-! ## Cost)", r"\1fun _ _ => rfl\n\n"))
    answer = json.loads(report(tmp_path).stdout)
    assert answer["invariant"] == "fun x => True"
    assert "checkThenInsert" not in [d["design"] for d in answer["designs"] if d["verdict"]["verdict"] == "refuted"]


def test_a_fault_that_does_nothing_fails_the_report(model, tmp_path):
    attacked(model, tmp_path, "OrderService.lean", (r'\("cache emptied", \.flushCache\)',
             '("cache emptied", .flushCache), ("power loss", .advance 99)'))
    answer = report(tmp_path, REQUIREMENTS | {"faults": [*REQUIREMENTS["faults"], "power loss"]})
    assert answer.returncode and "[power loss] change no explored state" in answer.stderr
