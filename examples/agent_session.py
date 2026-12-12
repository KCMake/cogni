"""A scripted agent session against the real Cogni MCP server.

Run it with a Python that has Cogni's dependencies, for example a virtual environment
where you ran `pip install .` (a pipx or uv tool install keeps them out of reach):

    python examples/agent_session.py

What happens, with no AI model and no network:

1. A temporary git repository gets two small Python files.
2. The real server (`python -m cogni mcp`) is started over stdio, the way a coding
   agent starts it, and a scripted "agent" talks to it with the MCP SDK client.
3. The agent saves two facts, each citing the code that proves it.
4. The code changes: one constant, and one permission check is deleted.
5. The agent asks for its memories again. The timeout memory is OUTDATED, with the
   reason. The admin memory is VERIFIED WITH A CAUTION: its cited line is unchanged, but
   a check before it is gone.
6. The agent fixes the outdated memory and asks once more.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

try:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
except ImportError:
    sys.exit(
        "This example needs Cogni's dependencies in the Python you run it with.\n"
        "From the repository's top folder:\n"
        "  python -m venv .venv && .venv/bin/pip install . && .venv/bin/python "
        "examples/agent_session.py"
    )

SRC = Path(__file__).resolve().parent.parent / "src"

CLIENT_BEFORE = """\
DEFAULT_TIMEOUT = 30


class Client:
    def get(self, url, timeout=DEFAULT_TIMEOUT):
        return send(url, timeout)
"""

CLIENT_AFTER = CLIENT_BEFORE.replace("DEFAULT_TIMEOUT = 30", "DEFAULT_TIMEOUT = 5")

USERS_BEFORE = """\
def delete_user(user):
    if not user.is_admin:
        raise PermissionError("admins only")
    db.delete(user.id)
"""

# Someone removes the permission check. The delete line itself is not touched.
USERS_AFTER = """\
def delete_user(user):
    db.delete(user.id)
"""


def git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=demo", "-c", "user.email=demo@example.com",
         "-c", "commit.gpgsign=false", *args],
        cwd=root, check=True, capture_output=True,
    )  # fmt: skip


def say(text: str = "") -> None:
    print(text, flush=True)


def show(text: str) -> None:
    say(textwrap.indent(text.rstrip(), "    | "))
    say()


async def agent(root: Path) -> None:
    env = {k: v for k, v in os.environ.items() if k != "COGNI_ROOT"}
    # Claude Code sets CLAUDE_PROJECT_DIR for the servers it starts; Cogni uses it to find
    # the repository, so the server works from any folder.
    env["CLAUDE_PROJECT_DIR"] = str(root)
    if SRC.is_dir():  # running from a checkout without installing it
        env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(SRC), env.get("PYTHONPATH")]))
    params = StdioServerParameters(command=sys.executable, args=["-m", "cogni", "mcp"], env=env)

    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        await session.initialize()

        async def call(tool: str, **arguments: object) -> str:
            shown = ", ".join(f"{k}={v!r}" for k, v in arguments.items())
            say(f"[agent] {tool}({shown})")
            result = await session.call_tool(tool, arguments)
            text = result.content[0].text  # type: ignore[union-attr]
            show(text)
            return text

        tools = sorted(tool.name for tool in (await session.list_tools()).tools)
        say(f"The server offers four tools: {', '.join(tools)}.\n")

        say("--- 1. The agent reads the code and saves two facts, each with a citation ---\n")
        saved = await call(
            "remember",
            text="Client.get gives up after 30 seconds",
            citations=["client.py::Client.get(timeout)"],
        )
        timeout_id = saved.split()[2].rstrip(".")  # "Saved memory <id>."
        await call(
            "remember",
            text="Only admins can delete a user",
            citations=["users.py:4"],
        )
        say("--- 2. Later (maybe another session) the agent recalls them. Nothing changed ---\n")
        await call("recall", query="timeout admins delete")

        say("--- 3. Meanwhile the code changes ---")
        say("    client.py: DEFAULT_TIMEOUT = 30 becomes 5")
        say("    users.py: the `if not user.is_admin` check is deleted\n")
        (root / "client.py").write_text(CLIENT_AFTER)
        (root / "users.py").write_text(USERS_AFTER)
        git(root, "commit", "-qam", "Shorter timeout, drop admin check")

        say("--- 4. The agent recalls again. Cogni re-checks each memory against the code ---\n")
        await call("recall", query="timeout admins delete")
        say("    The timeout memory is OUTDATED, and says what changed.")
        say("    The admin memory cites a line that is unchanged, so it is not outdated, but the")
        say("    check above that line is gone. Cogni says so, and the agent should re-read")
        say("    the function before relying on it.\n")

        say("--- 5. The agent corrects the outdated memory ---\n")
        await call(
            "update_memory",
            memory_id=timeout_id,
            text="Client.get gives up after 5 seconds",
            citations=["client.py::Client.get(timeout)"],
        )
        await call("recall", query="gives up after")


def main() -> int:
    if shutil.which("git") is None:
        say("This demo needs git on your PATH.")
        return 1
    with tempfile.TemporaryDirectory(prefix="cogni-agent-session-") as folder:
        root = Path(folder).resolve()
        (root / "client.py").write_text(CLIENT_BEFORE)
        (root / "users.py").write_text(USERS_BEFORE)
        git(root, "init", "-q")
        git(root, "add", ".")
        git(root, "commit", "-qm", "Initial code")
        say(f"Temporary repository: {root}\n")
        asyncio.run(asyncio.wait_for(agent(root), 60))
    say("Done. The folder above was temporary and has been deleted.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
