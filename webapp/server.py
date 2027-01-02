"""The web server: a chat endpoint, the order state, and the static interface.

Run it with `python -m webapp`. With a Gemini key it talks to the real agents.
Without one it starts in demo mode, which uses the same tools and a scripted
concierge instead of a model.
"""

import logging
import os
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Annotated, Any

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StringConstraints

from order_assistant_agent.config import has_credentials
from webapp.backends import Backend, DemoBackend, LiveBackend, ModelError
from webapp.viewmodel import menu_view, order_view

logger = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).parent / "static"
MAX_SESSIONS = 200
MAX_MESSAGE_CHARS = 500
SESSION_ID_PATTERN = r"^[A-Za-z0-9_-]{8,64}$"
SESSION_ID = Annotated[str, StringConstraints(pattern=SESSION_ID_PATTERN)]

SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data:; object-src 'none'; "
        "base-uri 'none'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


class ChatRequest(BaseModel):
    session_id: SESSION_ID
    message: str = Field(min_length=1, max_length=MAX_MESSAGE_CHARS)


class ResetRequest(BaseModel):
    session_id: SESSION_ID


class Conversation:
    """What the interface shows for one session: the messages so far."""

    def __init__(self) -> None:
        self.messages: list[dict[str, str | None]] = []


class ConversationStore:
    """Keeps the most recent conversations and drops the oldest beyond the cap."""

    def __init__(self, limit: int) -> None:
        self._limit = limit
        self._items: OrderedDict[str, Conversation] = OrderedDict()

    def get(self, session_id: str) -> Conversation | None:
        return self._items.get(session_id)

    def touch(self, session_id: str) -> tuple[Conversation, list[str]]:
        """Returns the conversation and the ids evicted to make room."""
        conversation = self._items.setdefault(session_id, Conversation())
        self._items.move_to_end(session_id)
        evicted: list[str] = []
        while len(self._items) > self._limit:
            old_id, _ = self._items.popitem(last=False)
            evicted.append(old_id)
        return conversation, evicted

    def remove(self, session_id: str) -> None:
        self._items.pop(session_id, None)


def default_backend(force_demo: bool | None = None) -> Backend:
    """Live when credentials exist, demo otherwise. ORDER_ASSISTANT_DEMO=1 forces demo."""
    wants_demo = force_demo
    if wants_demo is None:
        wants_demo = os.getenv("ORDER_ASSISTANT_DEMO", "").lower() in {"1", "true", "yes"}
    if wants_demo or not has_credentials():
        return DemoBackend()
    return LiveBackend()


def create_app(backend: Backend | None = None) -> FastAPI:
    backend = backend or default_backend()
    store = ConversationStore(MAX_SESSIONS)
    app = FastAPI(title="Order assistant", docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def add_security_headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        for name, value in SECURITY_HEADERS.items():
            response.headers[name] = value
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    async def snapshot(session_id: str) -> dict[str, Any]:
        conversation = store.get(session_id)
        state = await backend.state(session_id)
        return {
            "mode": backend.mode,
            "messages": conversation.messages if conversation else [],
            "order": order_view(state),
            "menu": menu_view(),
        }

    @app.get("/api/state")
    async def get_state(
        session_id: Annotated[str, Query(pattern=SESSION_ID_PATTERN)],
    ) -> dict[str, Any]:
        return await snapshot(session_id)

    @app.post("/api/chat")
    async def chat(request: ChatRequest) -> dict[str, Any]:
        text = request.message.strip()
        if not text:
            raise HTTPException(status_code=422, detail="Type a message first.")
        conversation, evicted = store.touch(request.session_id)
        for old_id in evicted:
            await backend.reset(old_id)

        try:
            replies = await backend.send(request.session_id, text)
        except ModelError as error:
            raise HTTPException(
                status_code=502,
                detail="The assistant couldn't reach the model. Check your API key and try again.",
            ) from error

        conversation.messages.append({"role": "user", "text": text, "agent": None})
        for agent, said in replies:
            conversation.messages.append({"role": "assistant", "text": said, "agent": agent})
        return await snapshot(request.session_id)

    @app.post("/api/reset")
    async def reset(request: ResetRequest) -> dict[str, Any]:
        store.remove(request.session_id)
        await backend.reset(request.session_id)
        return await snapshot(request.session_id)

    @app.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    return app
