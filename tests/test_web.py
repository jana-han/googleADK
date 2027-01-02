"""Tests for the web interface: API, demo concierge, live backend and static files."""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.scripted import Scripts, call, say
from webapp.backends import DemoBackend, LiveBackend, ModelError
from webapp.demo import DemoConcierge
from webapp.server import STATIC_DIR, ConversationStore, create_app

SESSION = "session-0001"


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(create_app(DemoBackend())) as test_client:
        yield test_client


def chat(client: TestClient, message: str, session: str = SESSION) -> dict[str, Any]:
    response = client.post("/api/chat", json={"session_id": session, "message": message})
    assert response.status_code == 200, response.text
    data: dict[str, Any] = response.json()
    return data


# ---- API ----


def test_a_new_session_is_empty_and_lists_the_menu(client: TestClient) -> None:
    data = client.get("/api/state", params={"session_id": SESSION}).json()

    assert data["mode"] == "demo"
    assert data["messages"] == []
    assert data["order"]["items"] == []
    assert data["order"]["total"] == "0.00"
    assert [item["name"] for item in data["menu"]][:2] == ["Spicy Chicken Burger", "Hot Wings"]


def test_an_order_flows_through_to_the_order_card(client: TestClient) -> None:
    chat(client, "Hi, I'm Priya. I like spicy food.")
    data = chat(client, "Add two Veggie Wraps and a cola")

    order = data["order"]
    assert order["name"] == "Priya"
    assert order["taste"] == "spicy"
    assert order["item_count"] == 3
    assert order["total"] == "18.50"
    assert {i["name"]: i["quantity"] for i in order["items"]} == {"Veggie Wrap": 2, "Cola": 1}
    veggie = next(i for i in order["items"] if i["name"] == "Veggie Wrap")
    assert veggie["unit_price"] == "8.00"
    assert veggie["line_total"] == "16.00"

    roles = [m["role"] for m in data["messages"]]
    assert roles == ["user", "assistant", "user", "assistant"]


def test_suggestions_appear_after_asking_and_clear_once_added(client: TestClient) -> None:
    chat(client, "Add two Veggie Wraps")
    data = chat(client, "What goes well with them?")
    assert [s["name"] for s in data["order"]["suggested"]] == ["Iced Tea"]

    data = chat(client, "Add one Iced Tea")
    assert data["order"]["suggested"] == []


def test_removing_an_item_updates_the_total(client: TestClient) -> None:
    chat(client, "Add 2 fries")
    data = chat(client, "remove 1 fries")
    assert data["order"]["total"] == "3.00"


def test_sessions_do_not_share_orders(client: TestClient) -> None:
    chat(client, "Add a cola", session="session-aaaa")
    other = client.get("/api/state", params={"session_id": "session-bbbb"}).json()
    assert other["order"]["items"] == []


def test_reset_forgets_the_order_and_the_messages(client: TestClient) -> None:
    chat(client, "Add a cola")
    data = client.post("/api/reset", json={"session_id": SESSION}).json()
    assert data["messages"] == []
    assert data["order"]["items"] == []


@pytest.mark.parametrize("bad_id", ["short", "has spaces in it", "../../etc/passwd", "a" * 65])
def test_a_bad_session_id_is_refused(client: TestClient, bad_id: str) -> None:
    assert client.post("/api/chat", json={"session_id": bad_id, "message": "hi"}).status_code == 422
    assert client.get("/api/state", params={"session_id": bad_id}).status_code == 422


@pytest.mark.parametrize("message", ["", "x" * 501])
def test_an_empty_or_oversized_message_is_refused(client: TestClient, message: str) -> None:
    response = client.post("/api/chat", json={"session_id": SESSION, "message": message})
    assert response.status_code == 422


def test_a_blank_message_is_refused(client: TestClient) -> None:
    response = client.post("/api/chat", json={"session_id": SESSION, "message": "   "})
    assert response.status_code == 422


def test_a_model_failure_returns_a_plain_message_without_details() -> None:
    class Failing(DemoBackend):
        async def send(self, session_id: str, text: str) -> list[tuple[str, str]]:
            raise ModelError("secret detail: key AIza-not-real")

    with TestClient(create_app(Failing())) as test_client:
        response = test_client.post("/api/chat", json={"session_id": SESSION, "message": "hi"})

    assert response.status_code == 502
    assert "API key" in response.json()["detail"]
    assert "AIza" not in response.text
    # The failed turn must not be kept in the transcript.
    state = test_client.get("/api/state", params={"session_id": SESSION}).json()
    assert state["messages"] == []


def test_the_oldest_conversations_are_evicted_past_the_limit() -> None:
    store = ConversationStore(limit=2)
    store.touch("one")
    store.touch("two")
    _, evicted = store.touch("three")

    assert evicted == ["one"]
    assert store.get("one") is None
    assert store.get("three") is not None


# ---- Static files and headers ----


def test_the_page_is_served_with_security_headers(client: TestClient) -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert "Order assistant" in response.text
    policy = response.headers["content-security-policy"]
    assert "default-src 'self'" in policy
    assert "frame-ancestors 'none'" in policy
    assert response.headers["x-content-type-options"] == "nosniff"


def test_api_responses_are_not_cached(client: TestClient) -> None:
    response = client.get("/api/state", params={"session_id": SESSION})
    assert response.headers["cache-control"] == "no-store"


def test_static_assets_are_served(client: TestClient) -> None:
    assert client.get("/static/app.css").status_code == 200
    assert client.get("/static/app.js").status_code == 200


def test_the_script_never_writes_server_text_as_html() -> None:
    source = (STATIC_DIR / "app.js").read_text()
    for unsafe in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval("):
        assert unsafe not in source


def test_the_page_uses_no_inline_scripts_or_styles() -> None:
    """The content security policy blocks them, so the page must not need them."""
    html = (STATIC_DIR / "index.html").read_text()
    assert "<script>" not in html
    assert "<style" not in html
    assert ' style="' not in html
    assert "onclick=" not in html


def test_the_order_card_fields_the_script_reads_exist_in_the_view() -> None:
    """Catches a rename on one side only."""
    from webapp.viewmodel import order_view

    view = order_view({})
    source = Path(STATIC_DIR / "app.js").read_text()
    for field in view:
        assert f"order.{field}" in source or f"snapshot.order.{field}" in source, field


# ---- Demo concierge ----


def test_the_demo_does_not_mistake_a_mood_for_a_name() -> None:
    demo = DemoConcierge()
    demo.respond("I'm Hungry")
    assert "name" not in demo.state


def test_the_demo_reads_numbers_as_digits_or_words() -> None:
    for text, expected in [("add 3 cola", 3), ("add three cola", 3), ("add a cola", 1)]:
        demo = DemoConcierge()
        demo.respond(text)
        assert demo.state["cart"] == {"Cola": expected}, text


def test_the_demo_refuses_an_order_that_is_too_large() -> None:
    demo = DemoConcierge()
    replies = demo.respond("add 30 fries")
    assert "up to 10" in replies[0][1]
    assert "cart" not in demo.state


def test_the_demo_says_so_when_removing_something_not_ordered() -> None:
    demo = DemoConcierge()
    demo.respond("add a cola")
    replies = demo.respond("remove the fries")
    assert "isn't in your order" in replies[0][1]


def test_the_demo_explains_itself_when_it_does_not_understand() -> None:
    assert "menu" in DemoConcierge().respond("what is the weather")[0][1].lower()


# ---- Live backend, with scripted models in place of Gemini ----


def test_the_live_backend_runs_the_real_agents_and_reports_their_state() -> None:
    scripts = Scripts(
        root=[
            call("save_profile", name="Priya"),
            call("transfer_to_agent", agent_name="catalog_agent"),
        ],
        catalog=[call("add_item", item="veggie wrap", quantity=2), say("Added two wraps.")],
    )
    with TestClient(create_app(LiveBackend(agent=scripts.root))) as test_client:
        data = chat(test_client, "Hi, I'm Priya. Two veggie wraps please.")

    assert data["mode"] == "live"
    assert data["order"]["name"] == "Priya"
    assert data["order"]["total"] == "16.00"
    assistant = [m for m in data["messages"] if m["role"] == "assistant"]
    assert assistant == [{"role": "assistant", "text": "Added two wraps.", "agent": "Menu"}]
    assert scripts.unused_steps() == {}


def test_the_live_backend_turns_a_model_exception_into_a_model_error() -> None:
    scripts = Scripts(root=[])  # the scripted model raises when it is called with no script
    with TestClient(create_app(LiveBackend(agent=scripts.root))) as test_client:
        response = test_client.post("/api/chat", json={"session_id": SESSION, "message": "hi"})

    assert response.status_code == 502
    assert "scripted model" not in response.text


def test_the_live_backend_keeps_sessions_apart_and_can_reset() -> None:
    scripts = Scripts(
        root=[call("transfer_to_agent", agent_name="catalog_agent")],
        catalog=[call("add_item", item="cola"), say("Done.")],
    )
    with TestClient(create_app(LiveBackend(agent=scripts.root))) as test_client:
        chat(test_client, "add a cola", session="session-aaaa")
        other = test_client.get("/api/state", params={"session_id": "session-bbbb"}).json()
        assert other["order"]["items"] == []

        before = test_client.get("/api/state", params={"session_id": "session-aaaa"}).json()
        assert before["order"]["total"] == "2.50"

        cleared = test_client.post("/api/reset", json={"session_id": "session-aaaa"}).json()
        assert cleared["order"]["items"] == []
    assert scripts.unused_steps() == {}
