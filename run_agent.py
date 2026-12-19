"""Talk to the café agents from the terminal, without the web page.

    python run_agent.py                       # scripted demo conversation
    python run_agent.py "Hi, I'm Sam" "Show me the drinks"
    python run_agent.py -i                    # interactive

Uses Gemini when GOOGLE_API_KEY is set in cafe_agent/.env, otherwise the
offline demo model.
"""

import asyncio
import sys
from pathlib import Path

from dotenv import load_dotenv
from google.adk.runners import InMemoryRunner
from google.genai import types

load_dotenv(Path(__file__).parent / "cafe_agent" / ".env")

from cafe_agent.agent import model_mode, root_agent  # noqa: E402

APP_NAME = "corner_cafe"
USER_ID = "terminal_user"
DEMO = [
    "Hi, I'm Priya and I like spicy food. What do you have?",
    "Tell me about the Spicy Chicken Burger, then add it",
    "What goes with it?",
    "Add the Peri-Peri Fries",
    "Checkout",
    "Confirm",
]


async def main(messages: list[str] | None) -> None:
    runner = InMemoryRunner(agent=root_agent, app_name=APP_NAME)
    session = await runner.session_service.create_session(app_name=APP_NAME, user_id=USER_ID)
    print(f"Model: {model_mode()}")

    async def turn(text: str) -> None:
        msg = types.Content(role="user", parts=[types.Part(text=text)])
        async for event in runner.run_async(user_id=USER_ID, session_id=session.id, new_message=msg):
            for part in (event.content.parts if event.content else None) or []:
                if part.function_call:
                    fc = part.function_call
                    print(f"  · {event.author} → {fc.name}({dict(fc.args or {})})")
                elif part.text and not part.thought:
                    print(f"[{event.author}] {part.text}")

    if messages is None:
        while True:
            try:
                text = input("\nYou: ").strip()
            except (EOFError, KeyboardInterrupt):
                break
            if text:
                await turn(text)
    else:
        for text in messages:
            print(f"\nYou: {text}")
            await turn(text)

    final = await runner.session_service.get_session(
        app_name=APP_NAME, user_id=USER_ID, session_id=session.id
    )
    print("\nSession state:", dict(final.state))


if __name__ == "__main__":
    args = sys.argv[1:]
    asyncio.run(main(None if args == ["-i"] else (args or DEMO)))
