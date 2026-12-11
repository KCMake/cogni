"""Talk to the real server over stdio, the way a coding agent does."""

import asyncio
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

SRC = str(Path(__file__).resolve().parent.parent / "src")


def test_agent_session_over_stdio(tmp_path):
    (tmp_path / "app.py").write_text("PORT = 8000\n")
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "cogni", "mcp"],
        env={**os.environ, "COGNI_ROOT": str(tmp_path), "PYTHONPATH": SRC},
    )

    async def session_run():
        async with (
            stdio_client(params) as (read, write),
            ClientSession(read, write) as session,
        ):
            await session.initialize()

            async def call(name, **arguments):
                result = await session.call_tool(name, arguments)
                return result.content[0].text

            tools = {t.name for t in (await session.list_tools()).tools}
            assert tools == {"recall", "remember", "update_memory", "forget"}
            saved = await call("remember", text="server port is 8000", citations=["app.py::PORT"])
            assert "watching app.py:1-1" in saved
            assert "VERIFIED" in await call("recall", query="port")
            (tmp_path / "app.py").write_text("PORT = 9000\n")
            assert "OUTDATED" in await call("recall", query="port")
            # The agent has to be told what to fix, not just that something failed.
            for name, arguments, reason in (
                ("remember", {"text": "x", "citations": ["/etc/passwd:1"]}, "outside the"),
                ("remember", {"text": "x", "citations": ["nofile.py:1"]}, "cannot read nofile"),
                ("forget", {"memory_id": "feedbeef"}, "no memory with id"),
            ):
                assert reason in await call(name, **arguments)

    asyncio.run(asyncio.wait_for(session_run(), 60))
