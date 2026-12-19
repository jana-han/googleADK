"""Web server for the Corner Café demo.

    uvicorn web.app:app --reload        then open http://localhost:8000

Endpoints:
    GET  /                  the demo page
    GET  /api/info          which model is running, and the agent tree
    GET  /api/menu          the menu, for the menu panel
    GET  /api/guests        demo guests with order history
    GET  /api/context       the time of day and weather a turn would use
    GET  /api/history       a guest's past orders and usual orders
    POST /api/session       start a session -> {session_id, state}
    POST /api/chat          send a message; replies with a stream of
                            Server-Sent Events, one per thing that happens
                            (handoff, tool call, tool result, message, state)
    GET  /api/orders/{id}   one order's progress in the kitchen
    GET  /api/kitchen       the kitchen's tickets
    POST /api/kitchen/{id}  move a ticket on: preparing, ready, served
    GET  /kitchen           the kitchen screen
    GET  /tables            QR codes for each table: scan one to order
    GET  /qr/{table}.svg    one table's QR code
"""

import json
import os
import re
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from typing import AsyncIterator

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / "cafe_agent" / ".env")

from fastapi import FastAPI, HTTPException, Request  # noqa: E402
from fastapi.responses import FileResponse, Response, StreamingResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from google.adk.runners import Runner  # noqa: E402
from google.adk.sessions import InMemorySessionService  # noqa: E402
from google.genai import types  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

from cafe_agent import agent as cafe  # noqa: E402
from cafe_agent.context import (  # noqa: E402
    WEATHER_PRESETS,
    build_context,
    fetch_live_weather,
    preset_weather,
)
from cafe_agent.history import DEMO_GUESTS, get_store, seed_demo_guests  # noqa: E402
from cafe_agent.kitchen import STATUSES, get_kitchen  # noqa: E402
from cafe_agent.menu import CATEGORIES, CURRENCY, ITEM_MOODS, MENU, MOODS, UPGRADES  # noqa: E402
from cafe_agent.tools import DEFAULT_STATE  # noqa: E402

APP_NAME = "corner_cafe"
MAX_MESSAGE_CHARS = 500
STATIC = Path(__file__).resolve().parent / "static"

session_service = InMemorySessionService()
runner = Runner(app_name=APP_NAME, agent=cafe.root_agent, session_service=session_service)

app = FastAPI(title="Corner Café · Google ADK multi-agent demo")
app.mount("/static", StaticFiles(directory=STATIC), name="static")
seed_demo_guests(get_store())

USER_ID = r"^[A-Za-z0-9_-]{1,64}$"
TIME = r"^([01]\d|2[0-3]):[0-5]\d$"
TABLE = r"^[A-Za-z0-9-]{1,8}$"
TABLES = [str(n) for n in range(1, 9)]


class ContextChoice(BaseModel):
    """What the page asks for. Empty fields mean: the real time, live weather."""

    time: str | None = Field(default=None, pattern=TIME)  # "12:30" to simulate a time
    weather: str | None = Field(default=None, max_length=16)  # "live" or a preset name
    tz: str | None = Field(default=None, max_length=64)  # the browser's time zone


class NewSession(ContextChoice):
    user_id: str = Field(default="guest", pattern=USER_ID)
    table: str | None = Field(default=None, pattern=TABLE)  # from the QR code


class ChatRequest(ContextChoice):
    session_id: str
    message: str = Field(min_length=1, max_length=MAX_MESSAGE_CHARS)
    user_id: str = Field(default="guest", pattern=USER_ID)


def context_for(choice: ContextChoice) -> dict:
    try:
        tz = ZoneInfo(choice.tz) if choice.tz else None
    except Exception:
        tz = None
    now = datetime.now(tz)
    if choice.time:
        hour, minute = map(int, choice.time.split(":"))
        now = now.replace(hour=hour, minute=minute)
    weather = preset_weather(choice.weather or "") or fetch_live_weather()
    return build_context(now, weather)


def _initial_state(user_id: str, context: dict, table: str | None = None) -> dict:
    state = {k: (v.copy() if isinstance(v, (dict, list)) else v) for k, v in DEFAULT_STATE.items()}
    state.update({k: v for k, v in get_store().profile(user_id).items() if v})
    state["context"] = context
    state["table"] = table or ""
    return state


def _agent_tree(agent) -> dict:
    return {
        "name": agent.name,
        "description": agent.description,
        "tools": [getattr(t, "__name__", str(t)) for t in agent.tools],
        "sub_agents": [_agent_tree(a) for a in agent.sub_agents],
    }


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


@app.get("/api/info")
async def info() -> dict:
    mode = cafe.model_mode()
    return {
        "mode": mode,
        "model": cafe.GEMINI_MODEL if mode == "gemini" else "offline demo model (rule-based)",
        "agents": _agent_tree(cafe.root_agent),
    }


@app.get("/api/menu")
async def menu() -> dict:
    return {
        "currency": CURRENCY,
        "categories": {
            cat: [
                {
                    "item": name,
                    **{k: v for k, v in data.items() if k != "aliases"},
                    "moods": ITEM_MOODS.get(name, []),
                    "upgrades": [
                        {k: u[k] for k in ("name", "price", "pitch")} for u in UPGRADES.get(name, [])
                    ],
                }
                for name, data in MENU.items()
                if data["category"] == cat
            ]
            for cat in CATEGORIES
        },
        "moods": {k: {"label": m["label"], "emoji": m["emoji"]} for k, m in MOODS.items()},
    }


@app.get("/api/guests")
async def guests() -> dict:
    return {
        "guests": [
            {"user_id": uid, "name": g["name"], "about": g["about"]} for uid, g in DEMO_GUESTS.items()
        ],
        "weather_presets": {k: v["label"] for k, v in WEATHER_PRESETS.items()},
    }


@app.get("/api/context")
async def context(time: str | None = None, weather: str | None = None, tz: str | None = None) -> dict:
    return context_for(ContextChoice(time=time, weather=weather, tz=tz))


@app.get("/api/history")
async def history(user_id: str, period: str = "") -> dict:
    if not re.fullmatch(USER_ID, user_id):
        raise HTTPException(status_code=422, detail="Bad user_id")
    store = get_store()
    return {
        "profile": store.profile(user_id),
        "orders": store.orders(user_id, limit=10),
        "insights": store.insights(user_id, period),
    }


@app.post("/api/session")
async def new_session(body: NewSession | None = None) -> dict:
    body = body or NewSession()
    session = await session_service.create_session(
        app_name=APP_NAME,
        user_id=body.user_id,
        state=_initial_state(body.user_id, context_for(body), body.table),
    )
    return {"session_id": session.id, "state": session.state}


def _sse(payload: dict) -> str:
    return f"data: {json.dumps(payload, default=str)}\n\n"


def event_payloads(event, state: dict) -> list[dict]:
    """Turns one ADK event into the small messages the page understands."""
    out: list[dict] = []
    author = event.author
    for part in (event.content.parts if event.content else None) or []:
        if part.thought:
            continue
        if part.function_call:
            fc = part.function_call
            args = dict(fc.args or {})
            if fc.name == "transfer_to_agent":
                out.append({"type": "transfer", "from": author, "to": args.get("agent_name")})
            else:
                out.append({"type": "tool_call", "agent": author, "name": fc.name, "args": args})
        elif part.function_response:
            fr = part.function_response
            if fr.name != "transfer_to_agent":
                out.append(
                    {
                        "type": "tool_result",
                        "agent": author,
                        "name": fr.name,
                        "response": dict(fr.response or {}),
                    }
                )
        elif part.text and author != "user":
            out.append({"type": "message", "agent": author, "text": part.text})

    delta = dict(event.actions.state_delta or {}) if event.actions else {}
    if delta:
        state.update(delta)
        out.append({"type": "state", "changed": sorted(delta), "state": dict(state)})
    return out


async def run_turn(
    session_id: str, user_id: str, message: str, context: dict
) -> AsyncIterator[str]:
    session = await session_service.get_session(
        app_name=APP_NAME, user_id=user_id, session_id=session_id
    )
    if session is None:
        yield _sse({"type": "error", "message": "Session not found. Start a new one."})
        return
    state = dict(session.state)
    started = time.perf_counter()
    state["context"] = context
    yield _sse({"type": "turn_start", "message": message, "context": context})
    content = types.Content(role="user", parts=[types.Part(text=message)])
    try:
        # Refresh the time of day and weather in state before the agents run.
        async for event in runner.run_async(
            user_id=user_id,
            session_id=session_id,
            new_message=content,
            state_delta={"context": context},
        ):
            for payload in event_payloads(event, state):
                payload["ms"] = round((time.perf_counter() - started) * 1000)
                yield _sse(payload)
    except Exception as exc:  # surface model errors (quota, auth) in the UI
        yield _sse({"type": "error", "message": f"{type(exc).__name__}: {exc}"})
    session = await session_service.get_session(
        app_name=APP_NAME, user_id=user_id, session_id=session_id
    )
    yield _sse(
        {
            "type": "done",
            "ms": round((time.perf_counter() - started) * 1000),
            "state": dict(session.state) if session else state,
        }
    )


@app.post("/api/chat")
async def chat(body: ChatRequest) -> StreamingResponse:
    if not body.message.strip():
        raise HTTPException(status_code=400, detail="Empty message")
    return StreamingResponse(
        run_turn(body.session_id, body.user_id, body.message.strip(), context_for(body)),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/api/orders/{order_id}")
async def order(order_id: str) -> dict:
    ticket = get_kitchen().ticket(order_id)
    if ticket is None:
        raise HTTPException(status_code=404, detail="No such order")
    return {k: v for k, v in ticket.items() if k != "user_id"}


@app.get("/api/kitchen")
async def kitchen_tickets() -> dict:
    return {
        "statuses": STATUSES,
        "tickets": [{k: v for k, v in t.items() if k != "user_id"} for t in get_kitchen().tickets()],
    }


class TicketUpdate(BaseModel):
    status: str = Field(pattern="^(" + "|".join(STATUSES) + ")$")


@app.post("/api/kitchen/{order_id}")
async def move_ticket(order_id: str, body: TicketUpdate) -> dict:
    ticket = get_kitchen().set_status(order_id, body.status)
    if ticket is None:
        raise HTTPException(status_code=404, detail="No such order")
    return {k: v for k, v in ticket.items() if k != "user_id"}


@app.get("/kitchen")
async def kitchen_page() -> FileResponse:
    return FileResponse(STATIC / "kitchen.html")


@app.get("/tables")
async def tables_page() -> FileResponse:
    return FileResponse(STATIC / "tables.html")


@app.get("/api/tables")
async def tables(request: Request) -> dict:
    base = str(request.base_url).rstrip("/")
    return {"tables": [{"table": t, "url": f"{base}/?table={t}", "qr": f"/qr/{t}.svg"} for t in TABLES]}


@app.get("/qr/{table}.svg")
async def table_qr(table: str, request: Request) -> Response:
    if not re.fullmatch(TABLE, table):
        raise HTTPException(status_code=422, detail="Bad table")
    import qrcode
    import qrcode.image.svg

    url = f"{str(request.base_url).rstrip('/')}/?table={table}"
    img = qrcode.make(url, image_factory=qrcode.image.svg.SvgPathImage, box_size=10, border=2)
    return Response(img.to_string(encoding="unicode"), media_type="image/svg+xml")


@app.get("/healthz")
async def healthz() -> dict:
    return {"ok": True}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PORT", "8000")))
