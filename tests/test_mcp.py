"""The café's MCP server: a whole visit through an MCP client, in process and over stdio."""

import asyncio
import json
import os
import sys
from pathlib import Path

import pytest

mcp = pytest.importorskip("mcp", reason="the MCP SDK is not installed (pip install 'google-adk[mcp]')")
if not hasattr(mcp, "Client"):
    pytest.skip("these tests use the MCP SDK 2.x client", allow_module_level=True)

from mcp import Client, StdioServerParameters  # noqa: E402

from cafe_agent.kitchen import get_kitchen  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent

VISIT = [
    ("I'm in the mood for something spicy", "open"),
    ("Add the spicy chicken burger", "open"),
    ("Yes please", "open"),  # to the meal offer
    ("No thanks, that's all", "reviewing"),
    ("confirm", "placed"),
]


def _data(result) -> dict:
    assert not result.is_error, result.content
    return json.loads(result.content[0].text)


async def _visit(client, guest: str = "mcp-test-guest", table: str = "6") -> list[dict]:
    tools = {t.name for t in (await client.list_tools()).tools}
    assert tools == {"start_visit", "say"}

    start = _data(await client.call_tool("start_visit", {"guest": guest, "table": table}))
    steps = [start]
    for message, status in VISIT:
        step = _data(await client.call_tool("say", {"visit_id": start["visit_id"], "message": message}))
        assert step["order"]["status"] == status, (message, step)
        steps.append(step)
    return steps


def test_a_whole_visit_over_mcp():
    from mcp_server import server

    async def run():
        async with Client(server) as client:
            steps = await _visit(client)
            again = _data(await client.call_tool("start_visit", {"guest": "mcp-test-guest"}))
            bad = await client.call_tool("say", {"visit_id": "nope", "message": "hi"})
            bad_table = await client.call_tool("start_visit", {"table": "<script>"})
            return steps, again, bad, bad_table

    steps, again, bad, bad_table = asyncio.run(run())
    welcome, mood, added, upgraded, review, placed = steps

    assert "table 6" in welcome["reply"] and "how are you feeling today" in welcome["reply"].lower()
    assert "Spicy Chicken Burger" in mood["reply"]
    assert "make it a meal" in added["reply"] and "$4.00" in added["reply"]
    assert upgraded["order"]["items"] == {"Spicy Chicken Burger (Meal)": 1}
    assert upgraded["order"]["total"] == 13.5
    assert "confirm" in review["reply"]

    order_id = placed["order"]["order_id"]
    assert "kitchen" in placed["reply"] and order_id
    ticket = get_kitchen().ticket(order_id)
    assert ticket["table"] == "6" and ticket["items"] == {"Spicy Chicken Burger (Meal)": 1}

    # the same guest id brings back their history on the next visit
    assert again["visit_id"] != welcome["visit_id"] and again["order"]["items"] == {}
    assert "Spicy Chicken Burger (Meal)" in again["reply"]

    assert bad.is_error and "start_visit" in bad.content[0].text
    assert bad_table.is_error


def test_stdio_server_runs_as_a_subprocess(tmp_path):
    """What `claude mcp add corner-cafe -- python mcp_server.py` starts."""
    params = StdioServerParameters(
        command=sys.executable,
        args=[str(ROOT / "mcp_server.py")],
        cwd=str(tmp_path),  # the client may start it from anywhere
        env={
            "PATH": os.environ.get("PATH", ""),
            "CAFE_MODEL_MODE": "offline",
            "CAFE_WEATHER": "off",
            "CAFE_DB_PATH": str(tmp_path / "orders.db"),
        },
    )

    async def run():
        async with Client(params) as client:
            return await _visit(client, guest="", table="")

    steps = asyncio.run(run())
    assert "May I have your name?" in steps[0]["reply"]  # a new guest
    assert steps[-1]["order"]["table"] == ""
