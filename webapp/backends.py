"""What answers the chat: the real agents through ADK, or the offline demo.

Both keep one conversation per session id and expose the same three calls, so
the server does not care which one it talks to.
"""

import asyncio
import logging
from typing import Any, Protocol

from google.adk.agents.base_agent import BaseAgent
from google.adk.runners import InMemoryRunner
from google.genai import types

from webapp.demo import DemoConcierge

logger = logging.getLogger(__name__)

APP_NAME = "order_assistant_web"

# Plain names for the agents, shown under a reply when the speaker changes.
AGENT_LABELS = {
    "order_assistant": "Concierge",
    "catalog_agent": "Menu",
    "recommender_agent": "Suggestions",
    "order_summary_agent": "Summary",
}


class Backend(Protocol):
    mode: str

    async def send(self, session_id: str, text: str) -> list[tuple[str, str]]:
        """Returns (agent label, text) replies for one user message."""

    async def state(self, session_id: str) -> dict[str, Any]:
        """Returns the session's state, empty when the session is new."""

    async def reset(self, session_id: str) -> None:
        """Forgets the session."""


class DemoBackend:
    mode = "demo"

    def __init__(self) -> None:
        self._sessions: dict[str, DemoConcierge] = {}

    async def send(self, session_id: str, text: str) -> list[tuple[str, str]]:
        concierge = self._sessions.setdefault(session_id, DemoConcierge())
        return concierge.respond(text)

    async def state(self, session_id: str) -> dict[str, Any]:
        concierge = self._sessions.get(session_id)
        return dict(concierge.state) if concierge else {}

    async def reset(self, session_id: str) -> None:
        self._sessions.pop(session_id, None)


class ModelError(Exception):
    """The model call failed. The cause is logged, not shown to the user."""


class LiveBackend:
    mode = "live"

    def __init__(self, agent: BaseAgent | None = None) -> None:
        if agent is None:
            from order_assistant_agent.agent import root_agent

            agent = root_agent
        self._runner = InMemoryRunner(agent=agent, app_name=APP_NAME)
        self._known: set[str] = set()
        self._locks: dict[str, asyncio.Lock] = {}

    async def _ensure_session(self, session_id: str) -> None:
        if session_id not in self._known:
            await self._runner.session_service.create_session(
                app_name=APP_NAME, user_id=session_id, session_id=session_id
            )
            self._known.add(session_id)

    async def send(self, session_id: str, text: str) -> list[tuple[str, str]]:
        # One message at a time per session, so a double tap cannot interleave turns.
        lock = self._locks.setdefault(session_id, asyncio.Lock())
        async with lock:
            await self._ensure_session(session_id)
            message = types.Content(role="user", parts=[types.Part(text=text)])
            replies: list[tuple[str, str]] = []
            try:
                async for event in self._runner.run_async(
                    user_id=session_id, session_id=session_id, new_message=message
                ):
                    if not (event.content and event.content.parts) or event.partial:
                        continue
                    said = "".join(
                        part.text or "" for part in event.content.parts if not part.thought
                    )
                    if said.strip():
                        label = AGENT_LABELS.get(event.author, "Concierge")
                        replies.append((label, said.strip()))
            except Exception as error:
                logger.exception("Model call failed for session %s", session_id[:8])
                raise ModelError from error
            return replies

    async def state(self, session_id: str) -> dict[str, Any]:
        if session_id not in self._known:
            return {}
        session = await self._runner.session_service.get_session(
            app_name=APP_NAME, user_id=session_id, session_id=session_id
        )
        return dict(session.state) if session else {}

    async def reset(self, session_id: str) -> None:
        if session_id in self._known:
            await self._runner.session_service.delete_session(
                app_name=APP_NAME, user_id=session_id, session_id=session_id
            )
            self._known.discard(session_id)
        self._locks.pop(session_id, None)
