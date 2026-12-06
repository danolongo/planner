"""MCP server through which the builder submits a backend to the sealed suite.

Usage: python -m planner.server SEAL SUITE [ALSO_SEALED...]
"""

import sys
from pathlib import Path

from mcp.server.mcpserver import MCPServer

from planner.runner import run

server = MCPServer("planner-runner")
SEALED, *PATHS = sys.argv[1:]


@server.tool()
def submit(build: str) -> dict:
    """Test the backend source in the directory `build` against the sealed suite.

    Returns each test's verdict, the measurements taken under load, the seal of
    the suite that was run, and the hardware it ran on.
    """
    suite, *also_sealed = map(Path, PATHS)
    return run(SEALED, suite, Path(build), *also_sealed)


if __name__ == "__main__":
    server.run()
