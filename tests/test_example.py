"""The worked example's model, built against this repository's core: the only
thing that compiles the listings in `skills/plan-backend/example.md`."""

import json
import re
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
EXAMPLE = (ROOT / "skills/plan-backend/example.md").read_text()


def listing(path):
    """The first fenced block after the heading that names `path`."""
    return re.search(rf"^## `{re.escape(path)}`\n.*?^```\w*\n(.*?)^```", EXAMPLE, re.S | re.M)[1]


@pytest.mark.skipif(shutil.which("lake") is None, reason="lake is not installed")
def test_the_model_builds_and_gives_the_verdicts_the_example_claims(tmp_path):
    for name in re.findall(r"^## `plan/model/([^`]+)`", EXAMPLE, re.M):
        (tmp_path / name).write_text(listing(f"plan/model/{name}"))
    (tmp_path / ".planner").symlink_to(ROOT / "lean")
    # Lake stops to adopt the core's toolchain if the model names none.
    shutil.copy(ROOT / "lean/lean-toolchain", tmp_path)
    subprocess.run(["lake", "build"], cwd=tmp_path, check=True)
    question = {"requirements": tomllib.loads(listing("plan/suite/requirements.toml"))}
    report = subprocess.run(["lake", "exe", "model"], cwd=tmp_path, input=json.dumps(question),
                            check=True, capture_output=True, text=True).stdout
    verdicts = {design["design"]: design["verdict"]["verdict"] for design in json.loads(report)}
    assert verdicts == dict(re.findall(r"^\| `(\w+)` \| (\w+)", EXAMPLE, re.M))
