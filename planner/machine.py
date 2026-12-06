"""Describe this machine as the facts a model can ask for.

A plan keeps its machines in one TOML file, a table of facts for each: this
one, detected here, and the deployment targets, agreed with the user. Run at
the start of a plan, this prints the table for the machine it runs on.
"""

import argparse
import json
import os
from pathlib import Path

import cpuinfo
import psutil


def _read(path: str) -> str | None:
    try:
        return Path(path).read_text().strip()
    except OSError:
        return None


def _limit(path: str) -> float | None:
    """A control-group limit, as a count or as a quota over its period."""
    quota, *period = (_read(path) or "max").split()
    return None if quota == "max" else int(quota) / int(*period or [1])


def fingerprint() -> dict:
    """This hardware as a program sees it, after the limits virtualisation puts on it."""
    cpu = cpuinfo.get_cpu_info()
    facts = {
        "cores": min(os.process_cpu_count(), _limit("/sys/fs/cgroup/cpu.max") or float("inf")),
        "memory_bytes": int(min(psutil.virtual_memory().total,
                                _limit("/sys/fs/cgroup/memory.max") or float("inf"))),
        "cpu": cpu.get("brand_raw"),
        "virtualized": "hypervisor" in cpu.get("flags", []),
        "vendor": _read("/sys/class/dmi/id/sys_vendor"),
        "instance_type": _read("/sys/class/dmi/id/product_name"),
    }
    return {name: fact for name, fact in facts.items() if fact is not None}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("name", nargs="?", default="local", help="what the plan calls this machine")
    print(f"[{parser.parse_args().name}]")
    for name, fact in fingerprint().items():
        print(f"{name} = {json.dumps(fact)}")  # a JSON scalar is also a TOML one


if __name__ == "__main__":
    main()
