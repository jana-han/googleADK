"""The web API, driven through FastAPI's test client."""

import json

import pytest
from fastapi.testclient import TestClient

from web.app import app


@pytest.fixture
def client():
    return TestClient(app)


def chat(client, session_id, message):
    res = client.post("/api/chat", json={"session_id": session_id, "message": message})
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/event-stream")
    return [json.loads(line[6:]) for line in res.text.splitlines() if line.startswith("data: ")]


def test_info_and_menu(client):
    info = client.get("/api/info").json()
    assert info["mode"] == "offline"
    assert info["agents"]["name"] == "cafe_host"
    assert [a["name"] for a in info["agents"]["sub_agents"]] == [
        "menu_agent", "recommender_agent", "checkout_agent"
    ]
    menu = client.get("/api/menu").json()
    assert set(menu["categories"]) == {"breakfast", "mains", "sides", "drinks", "desserts"}
    assert "aliases" not in menu["categories"]["mains"][0]


def test_session_starts_with_full_default_state(client):
    state = client.post("/api/session", json={}).json()["state"]
    assert state["cart"] == {} and state["order_status"] == "open"


def test_chat_streams_handoffs_tools_and_state(client):
    sid = client.post("/api/session", json={}).json()["session_id"]
    events = chat(client, sid, "I'm Priya, add two fries")
    types = [e["type"] for e in events]

    assert types[0] == "turn_start" and types[-1] == "done"
    assert {"type": "transfer", "from": "cafe_host", "to": "menu_agent"} == {
        k: v for k, v in events[types.index("transfer")].items() if k != "ms"
    }
    calls = [(e["agent"], e["name"]) for e in events if e["type"] == "tool_call"]
    assert calls == [
        ("cafe_host", "get_guest_context"),
        ("cafe_host", "save_profile"),
        ("menu_agent", "add_item"),
    ]
    state_events = [e for e in events if e["type"] == "state"]
    assert ["cart", "cart_total"] in [e["changed"] for e in state_events]
    assert events[-1]["state"]["cart"] == {"Fries": 2}
    assert any(e["type"] == "message" and e["agent"] == "menu_agent" for e in events)


def test_state_carries_across_turns(client):
    sid = client.post("/api/session", json={}).json()["session_id"]
    chat(client, sid, "add a veggie wrap")
    chat(client, sid, "checkout")
    done = chat(client, sid, "confirm")[-1]
    assert done["state"]["order_status"] == "placed"


def test_unknown_session_and_bad_input(client):
    events = chat(client, "nope", "hello")
    assert [e["type"] for e in events] == ["error"]
    assert client.post("/api/chat", json={"session_id": "x", "message": ""}).status_code == 422
    too_long = "a" * 501
    assert client.post("/api/chat", json={"session_id": "x", "message": too_long}).status_code == 422
