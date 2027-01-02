"""Corner Café as an MCP server, so any MCP client can order from the waiter.

Two tools drive the same four ADK agents as the web app:

    start_visit(guest="", table="")   -> the waiter's welcome and a visit_id
    say(visit_id, message)             -> the waiter's reply and the order so far

Orders go to the same kitchen as the web app's (`/kitchen` shows them, under
their table or "Counter"), as long as both use the same CAFE_DB_PATH.

    python mcp_server.py                      # stdio, for a local client
    python mcp_server.py --http               # http://127.0.0.1:8001/mcp

Connect Claude Code (from this folder):

    claude mcp add corner-cafe -- python mcp_server.py
    claude mcp add --transport http corner-cafe http://127.0.0.1:8001/mcp

Why a visit_id rather than ADK's `to_mcp_server`: that keeps one conversation
per MCP connection, but clients of the current MCP protocol send each call on
a fresh connection, so the order would be forgotten after every message.

Visits are kept in memory, so they end when the server stops. Never print to
stdout here: with stdio, stdout is the MCP channel.
"""

from __future__ import annotations

import argparse
import inspect
import logging
import os
import re
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / "cafe_agent" / ".env")

from google.adk.runners import Runner  # noqa: E402
from google.adk.sessions import InMemorySessionService  # noqa: E402
from google.genai import types  # noqa: E402

try:  # MCP Python SDK 2.x
    from mcp.server.mcpserver import MCPServer
    from mcp.server.mcpserver.exceptions import ToolError
except ImportError:  # 1.x
    from mcp.server.fastmcp import FastMCP as MCPServer
    from mcp.server.fastmcp.exceptions import ToolError

from cafe_agent.agent import root_agent  # noqa: E402
from cafe_agent.context import current_context  # noqa: E402
from cafe_agent.history import get_store, seed_demo_guests  # noqa: E402
from cafe_agent.tools import initial_state  # noqa: E402

APP_NAME = "corner_cafe"
GUEST = r"^[A-Za-z0-9_-]{1,64}$"
TABLE = r"^[A-Za-z0-9-]{1,8}$"
MAX_MESSAGE = 500

INSTRUCTIONS = """Corner Café's waiter: four Google ADK agents that greet the guest, ask their
mood, recommend dishes, offer upgrades with prices, and send the order to the kitchen.
Call start_visit once, then pass everything the guest says to say() with the visit_id,
word for word, and show them the waiter's reply. The order is only placed after the
guest says "confirm"."""

session_service = InMemorySessionService()
runner = Runner(app_name=APP_NAME, agent=root_agent, session_service=session_service)
visits: dict[str, str] = {}  # visit_id (the ADK session id) -> user id
seed_demo_guests(get_store())

server = MCPServer(name="corner_cafe", instructions=INSTRUCTIONS)


def _order(state: dict) -> dict:
    return {
        "items": dict(state.get("cart") or {}),
        "total": state.get("cart_total", 0.0),
        "status": state.get("order_status", "open"),
        "order_id": state.get("order_id", ""),
        "table": state.get("table", ""),
    }


async def _turn(visit_id: str, message: str) -> dict:
    user_id = visits[visit_id]
    replies: list[str] = []
    async for event in runner.run_async(
        user_id=user_id,
        session_id=visit_id,
        new_message=types.Content(role="user", parts=[types.Part(text=message)]),
        # Keep the time of day and weather current, as the web app does.
        state_delta={"context": current_context()},
    ):
        for part in (event.content.parts if event.content else None) or []:
            if part.text and not part.thought and event.author != "user":
                replies.append(part.text.strip())
    session = await session_service.get_session(
        app_name=APP_NAME, user_id=user_id, session_id=visit_id
    )
    return {"visit_id": visit_id, "reply": "\n\n".join(replies), "order": _order(session.state)}


@server.tool()
async def start_visit(guest: str = "", table: str = "") -> dict:
    """Start a visit to Corner Café and get the waiter's welcome.

    Args:
        guest: Who is ordering, as a short id (letters, digits, - and _). The same id
            next time brings back their name, usual order and past orders. Try
            "demo-priya" or "demo-sam", who already have history. Leave empty for a
            new guest.
        table: The table number, if they are seated. Leave empty for the counter.

    Returns the visit_id to pass to say(), the waiter's reply and the order.
    """
    if guest and not re.fullmatch(GUEST, guest):
        raise ToolError("guest: use up to 64 letters, digits, - or _")
    if table and not re.fullmatch(TABLE, table):
        raise ToolError("table: use up to 8 letters, digits or -")
    user_id = guest or "mcp-guest"
    session = await session_service.create_session(
        app_name=APP_NAME, user_id=user_id, state=initial_state(user_id, table=table)
    )
    visits[session.id] = user_id
    return await _turn(session.id, "Hi!")


@server.tool()
async def say(visit_id: str, message: str) -> dict:
    """Say something to the waiter during a visit started with start_visit.

    Args:
        visit_id: From start_visit.
        message: What the guest says, e.g. "something spicy", "add the burger",
            "make it a meal", "no thanks, that's all", "confirm", "where's my order?".

    Returns the waiter's reply and the order so far (items, total, status, order id).
    """
    if visit_id not in visits:
        raise ToolError("Unknown visit_id. Call start_visit to begin a new visit.")
    message = message.strip()
    if not message:
        raise ToolError("message is empty")
    return await _turn(visit_id, message[:MAX_MESSAGE])


def main() -> None:
    parser = argparse.ArgumentParser(description="Corner Café MCP server")
    parser.add_argument("--http", action="store_true", help="serve streamable HTTP instead of stdio")
    parser.add_argument("--host", default=os.environ.get("MCP_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8001")))
    args = parser.parse_args()

    logging.basicConfig(level=logging.WARNING)  # to stderr, which stdio leaves free
    if not args.http:
        server.run(transport="stdio")
        return
    if "host" in inspect.signature(server.run_streamable_http_async).parameters:  # 2.x
        server.run(transport="streamable-http", host=args.host, port=args.port)
    else:  # 1.x reads them from settings
        server.settings.host, server.settings.port = args.host, args.port
        server.run(transport="streamable-http")


if __name__ == "__main__":
    main()
