"""Run the order assistant from Python, without the web UI.

Usage:
    python run_agent.py                      # a short scripted conversation
    python run_agent.py "Hi, I'm Priya." "Add two Veggie Wraps."
    python run_agent.py --verbose            # also log tool calls and token usage

Needs GOOGLE_API_KEY in order_assistant_agent/.env (see .env.example), or
GOOGLE_GENAI_USE_VERTEXAI=TRUE with Google Cloud credentials.
"""

import argparse
import asyncio
import logging
import os
import sys
from typing import Any

from google.adk.runners import InMemoryRunner
from google.genai import types

from order_assistant_agent.agent import root_agent

APP_NAME = "order_assistant_agent"
USER_ID = "demo_user"

DEFAULT_MESSAGES = [
    "Hi, I'm Priya. I like spicy food. What do you have?",
    "Tell me about the Spicy Chicken Burger, then add two of them.",
    "What goes well with them?",
    "That's all. Please summarise my order.",
]


def has_credentials() -> bool:
    uses_vertex = os.getenv("GOOGLE_GENAI_USE_VERTEXAI", "").upper() in {"1", "TRUE"}
    return uses_vertex or bool(os.getenv("GOOGLE_API_KEY"))


async def chat(messages: list[str]) -> dict[str, Any]:
    """Sends each message in turn, prints the replies and returns the session state."""
    runner = InMemoryRunner(agent=root_agent, app_name=APP_NAME)
    session = await runner.session_service.create_session(app_name=APP_NAME, user_id=USER_ID)

    for text in messages:
        print(f"\nUser: {text}")
        message = types.Content(role="user", parts=[types.Part(text=text)])
        async for event in runner.run_async(
            user_id=USER_ID, session_id=session.id, new_message=message
        ):
            if event.content and event.content.parts:
                for part in event.content.parts:
                    if part.text:
                        print(f"[{event.author}] {part.text}")

    final = await runner.session_service.get_session(
        app_name=APP_NAME, user_id=USER_ID, session_id=session.id
    )
    if final is None:
        raise RuntimeError("The session disappeared before it could be read.")
    return dict(final.state)


def main() -> int:
    parser = argparse.ArgumentParser(description="Chat with the order assistant.")
    parser.add_argument("messages", nargs="*", help="User messages, sent one per turn.")
    parser.add_argument("-v", "--verbose", action="store_true", help="Log tool calls and usage.")
    args = parser.parse_args()

    if not has_credentials():
        print(
            "No credentials found. Copy order_assistant_agent/.env.example to "
            "order_assistant_agent/.env and add your GOOGLE_API_KEY.",
            file=sys.stderr,
        )
        return 2

    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )
    state = asyncio.run(chat(args.messages or DEFAULT_MESSAGES))
    print("\nSession state:", state)
    return 0


if __name__ == "__main__":
    sys.exit(main())
