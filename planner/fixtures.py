"""Pytest fixtures every sealed suite gets: the backend under test, its database,
a load generator, the Lean oracle, and the user's requirements.

Reads `PLANNER_BUILD` (the backend source snapshot), `PLANNER_POSTGRES` (an
admin connection URI) and optionally `PLANNER_REDIS`.
"""

import base64
import itertools
import json
import os
import secrets
import socket
import subprocess
import time
import tomllib
from pathlib import Path

import httpx
import psycopg
import pytest
from psycopg.conninfo import make_conninfo

from planner.requirements import Requirements


class Backend:
    def __init__(self, command: list[str], build: Path, env: dict, health: str):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        self.url = f"http://127.0.0.1:{port}"
        self._start = lambda: subprocess.Popen(command, cwd=build, env=env | {"PORT": str(port)})
        self._health = self.url + health
        self.start()

    def start(self) -> None:
        self.process = self._start()
        for _ in range(100):
            try:
                if httpx.get(self._health).is_success:
                    return
            except httpx.TransportError:
                time.sleep(0.1)
        self.stop()
        raise RuntimeError("the backend did not become healthy within 10 seconds")

    def stop(self) -> None:
        self.process.kill()
        self.process.wait()

    def restart(self) -> None:
        """Crash the backend with SIGKILL and bring it back."""
        self.stop()
        self.start()


@pytest.fixture(scope="session")
def suite(pytestconfig) -> dict:
    return tomllib.loads((pytestconfig.rootpath / "suite.toml").read_text())


@pytest.fixture(scope="session")
def requirements(pytestconfig) -> Requirements:
    text = (pytestconfig.rootpath / "requirements.toml").read_text()
    return Requirements.model_validate(tomllib.loads(text))


@pytest.fixture(scope="session")
def database():
    """A connection to a fresh database that lives for this run only."""
    admin, name = os.environ["PLANNER_POSTGRES"], f"planner_{secrets.token_hex(4)}"
    with psycopg.connect(admin, autocommit=True) as server:
        server.execute(f"CREATE DATABASE {name}")
        with psycopg.connect(make_conninfo(admin, dbname=name), autocommit=True) as connection:
            yield connection
        server.execute(f"DROP DATABASE {name} WITH (FORCE)")


@pytest.fixture(scope="session")
def backend(suite, database):
    build = Path(os.environ["PLANNER_BUILD"])
    subprocess.run(suite["build"], cwd=build, check=True)
    env = os.environ | {
        "DATABASE_URL": make_conninfo(os.environ["PLANNER_POSTGRES"], dbname=database.info.dbname),
        "REDIS_URL": os.environ.get("PLANNER_REDIS", ""),
    }
    backend = Backend(suite["start"], build, env, suite["health"])
    yield backend
    backend.stop()


@pytest.fixture
def attack(backend, tmp_path):
    """Fire each `(method, path, body)` target once at a constant `rate` per second
    with vegeta, optionally calling `during` meanwhile. Returns the per-request
    results and vegeta's summary report. Redirects are answers, not followed.

    Pushed past what it can sustain, the generator falls behind and sends fewer
    requests than it was given, so compare with the results, never with a count."""
    attacks = itertools.count()

    def attack(targets, rate, during=None):
        n = next(attacks)
        targets_file, output = tmp_path / f"targets{n}", tmp_path / f"results{n}"
        targets_file.write_text("".join(
            json.dumps({"method": method, "url": backend.url + path,
                        "body": base64.b64encode(body).decode(),
                        "header": {"Content-Type": ["application/json"]}}) + "\n"
            for method, path, body in targets))
        vegeta = subprocess.Popen(
            ["vegeta", "attack", "-format=json", f"-targets={targets_file}", f"-output={output}",
             f"-rate={rate}", f"-duration={len(targets) / rate}s", "-redirects=-1"])
        if during:
            during()
        vegeta.wait()

        def vegeta_json(*command):
            return subprocess.run(["vegeta", *command, str(output)],
                                  check=True, capture_output=True, text=True).stdout

        results = [json.loads(line) for line in vegeta_json("encode", "-to=json").splitlines()]
        report = json.loads(vegeta_json("report", "-type=json"))
        # vegeta's clock can end a run a request or two early: send those now.
        if 0 < (missing := len(targets) - len(results)) <= 5:
            results += attack(targets[-missing:], rate=missing)[0]
        return results, report

    return attack


@pytest.fixture(scope="session")
def redis():
    """Run a command against the Redis the backend was given, such as `redis("FLUSHDB")`
    to play an operator emptying it."""
    address = os.environ["PLANNER_REDIS"]

    def redis(*command: str) -> str:
        return subprocess.run(["redis-cli", "-u", address, *command],
                              check=True, capture_output=True, text=True).stdout

    return redis


@pytest.fixture(scope="session")
def oracle(suite, pytestconfig):
    """Hand observations to the Lean model; returns the ones that violate its invariant."""

    def oracle(observations: list[dict]) -> list:
        return json.loads(subprocess.run(
            suite["oracle"], cwd=pytestconfig.rootpath, input=json.dumps(observations),
            check=True, capture_output=True, text=True).stdout)

    return oracle
