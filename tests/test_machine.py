import subprocess
import sys
import tomllib

from planner.machine import fingerprint


def test_this_machine_prints_as_a_table_of_facts():
    table = subprocess.run([sys.executable, "-m", "planner.machine", "laptop"],
                           check=True, capture_output=True, text=True).stdout
    assert tomllib.loads(table) == {"laptop": fingerprint()}
    assert fingerprint()["cores"] > 0
