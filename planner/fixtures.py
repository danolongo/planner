"""Pytest fixtures every sealed suite gets: its own `suite.toml`, the user's
requirements and the built snapshot of what was submitted.

How to start the system, load it and break it belongs to the suite, in its own
`conftest.py`: those depend on what was planned, and nothing here does.
"""

import os
import subprocess
import tomllib
from pathlib import Path

import pytest

from planner.requirements import Requirements


@pytest.fixture(scope="session")
def suite(pytestconfig) -> dict:
    return tomllib.loads((pytestconfig.rootpath / "suite.toml").read_text())


@pytest.fixture(scope="session")
def requirements(pytestconfig) -> Requirements:
    text = (pytestconfig.rootpath / "requirements.toml").read_text()
    return Requirements.model_validate(tomllib.loads(text))


@pytest.fixture(scope="session")
def build(suite) -> Path:
    """The submitted source, built with the suite's `build` command."""
    source = Path(os.environ["PLANNER_BUILD"])
    subprocess.run(suite["build"], cwd=source, check=True)
    return source
