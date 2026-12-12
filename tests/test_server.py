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


def serve(tmp_path, scenario):
    """Run `scenario(call)` against a real server; `call` returns (is_error, text)."""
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
                failed = getattr(result, "is_error", None)  # SDK 2.x; 1.x says isError
                if failed is None:
                    failed = result.isError
                return bool(failed), result.content[0].text

            return await scenario(call)

    return asyncio.run(asyncio.wait_for(session_run(), 60))


def memory_id(text):
    return text.split()[2].rstrip(".")  # "Saved memory 1a2b3c4d."


def test_recall_tool(tmp_path):
    (tmp_path / "app.py").write_text("PORT = 8000\nHOST = 'x'\n")

    async def scenario(call):
        assert await call("recall") == (False, "No matching memories.")
        await call("remember", text="server port is 8000", citations=["app.py:1"])
        await call("remember", text="the host is local", citations=["app.py:2"])
        failed, text = await call("recall", query="port")
        assert not failed and "server port is 8000" in text and "host is local" not in text
        assert "[" in text and "VERIFIED" in text
        assert (await call("recall", query="zebra"))[1] == "No matching memories."
        _, newest = await call("recall", limit=1)  # empty query: the newest, one only
        assert newest.count("VERIFIED") == 1 and "host is local" in newest
        _, clamped = await call("recall", limit=-5)  # nonsense limits are tolerated
        assert clamped.count("VERIFIED") == 1

    serve(tmp_path, scenario)


def test_recall_tool_reports_unreadable_files(tmp_path):
    folder = tmp_path / ".cogni" / "memories"
    folder.mkdir(parents=True)
    (folder / "deadbeef.json").write_text("<<<<<<< HEAD\n")

    async def scenario(call):
        failed, text = await call("recall")
        assert not failed and "cannot read .cogni/memories/deadbeef.json" in text

    serve(tmp_path, scenario)


def test_remember_tool(tmp_path):
    (tmp_path / "app.py").write_text("PORT = 8000\n")

    async def scenario(call):
        failed, text = await call("remember", text="uncited fact")
        assert not failed and "No code was cited" in text
        failed, text = await call("remember", text="port", citations=["app.py::PORT"])
        assert not failed and "watching app.py:1-1" in text
        assert (await call("remember", text="port", citations=["app.py::PORT"]))[1] == text
        for arguments, reason in (
            ({"text": "x", "citations": ["app.py:9-3"]}, "range is backwards"),
            ({"text": "x", "citations": ["nope.py:1"]}, "cannot read nope.py: no such file"),
            ({"text": "   "}, "needs some text"),
            ({"text": "x" * 3000}, "under 2000 characters"),
            ({"text": "the key is " + "AKIA" + "ABCDEFGHIJKLMNOP"}, "AWS access key"),
        ):
            failed, message = await call("remember", **arguments)
            assert failed and reason in message, (arguments, message)

    serve(tmp_path, scenario)


def test_update_memory_tool(tmp_path):
    (tmp_path / "app.py").write_text("PORT = 8000\nHOST = 'x'\n")

    async def scenario(call):
        _, saved = await call("remember", text="port is 8000", citations=["app.py:1"])
        found = memory_id(saved)
        failed, text = await call("update_memory", memory_id=found, text="the port is 8000")
        assert not failed and f"Saved memory {found}." in text and "app.py:1-1" in text
        failed, text = await call(
            "update_memory", memory_id=found, text="the host", citations=["app.py:2"]
        )
        assert not failed and "app.py:2-2" in text
        assert "the host" in (await call("recall"))[1]
        for arguments, reason in (
            ({"memory_id": "feedbeef", "text": "x"}, "no memory with id 'feedbeef'"),
            ({"memory_id": found, "text": ""}, "needs some text"),
            ({"memory_id": found, "text": "x", "citations": ["app.py:7"]}, "has 2 lines"),
            ({"memory_id": "../x", "text": "x"}, "no memory with id"),
        ):
            failed, message = await call("update_memory", **arguments)
            assert failed and reason in message, (arguments, message)

    serve(tmp_path, scenario)


def test_forget_tool(tmp_path):
    async def scenario(call):
        _, saved = await call("remember", text="a passing thought")
        found = memory_id(saved)
        assert await call("forget", memory_id=found) == (False, f"Deleted {found}.")
        assert (await call("recall"))[1] == "No matching memories."
        failed, message = await call("forget", memory_id=found)  # already gone
        assert failed and f"no memory with id {found!r}" in message

    serve(tmp_path, scenario)
