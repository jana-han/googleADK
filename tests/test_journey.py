"""The table-service journey: QR code -> welcome -> mood -> personalised
suggestions -> order -> upgrade offer -> confirm -> kitchen."""

import asyncio
import time
import uuid

import pytest
from fastapi.testclient import TestClient
from google.adk.runners import InMemoryRunner
from google.genai import types

from cafe_agent import agent as cafe
from cafe_agent.kitchen import Kitchen
from cafe_agent.menu import find_upgrade, normalize_mood, price_of, split_line, upgrades_for
from cafe_agent.offline_model import Turn, offered_upgrade, parse_actions
from cafe_agent.recommender import recommend_items
from cafe_agent.tools import (
    add_item,
    order_status,
    place_order,
    remove_item,
    review_order,
    set_mood,
    upgrade_item,
)
from tests.test_agent_flow import LUNCH_MILD
from web.app import app

# ---------------------------------------------------------------- the menu


def test_upgraded_lines_have_their_own_name_and_price():
    assert split_line("Flat White (Large)") == ("Flat White", "Large")
    assert split_line("Fries") == ("Fries", "")
    assert split_line("Fries (Gold plated)") == ("Fries (Gold plated)", "")  # not a real upgrade
    assert price_of("Flat White (Large)") == 3.80
    assert price_of("Spicy Chicken Burger (Meal)") == 13.50


def test_upgrades_are_found_from_what_the_guest_says():
    assert find_upgrade("Spicy Chicken Burger", "yes, make it a meal")["name"] == "Meal"
    assert find_upgrade("Flat White", "go large")["name"] == "Large"
    assert find_upgrade("Cola", "extra shot") is None
    assert [u["name"] for u in upgrades_for("Flat White")] == ["Large", "Extra shot"]


def test_moods_from_free_text():
    assert normalize_mood("I'm starving") == "hungry"
    assert normalize_mood("I fancy a treat") == "treat"
    assert normalize_mood("so tired today") == "energy"
    assert normalize_mood("comfort") == "comfort"
    assert normalize_mood("hello") == ""


# ---------------------------------------------------------------- recommendations


def test_mood_leads_the_suggestions():
    picks = recommend_items({}, context=LUNCH_MILD, mood="light")
    assert all(p["reason"] == "light, as you wanted" for p in picks)
    treat = [p["item"] for p in recommend_items({}, context=LUNCH_MILD, mood="treat")]
    assert "Chocolate Brownie" in treat


def test_a_meal_already_has_fries_and_a_drink():
    picks = recommend_items({"Spicy Chicken Burger (Meal)": 1}, context=LUNCH_MILD)
    cats = {p["item"] for p in picks}
    assert cats and cats <= {"Chocolate Brownie", "Lemon Cheesecake"}


def test_upgraded_usuals_still_count_as_usual():
    habits = {"usual": {"period": "lunch", "items": {"Flat White (Large)": 1}, "times": 3, "out_of": 4,
                        "counts": {"Flat White (Large)": 3}}}
    picks = {p["item"]: p["reason"] for p in recommend_items({}, context=LUNCH_MILD, habits=habits)}
    assert "usual" in picks["Flat White"]


# ---------------------------------------------------------------- tools


def test_set_mood(ctx):
    assert set_mood("really hungry", ctx)["mood"] == "hungry"
    assert ctx.state["mood"] == "hungry"


def test_add_offers_upgrades_and_upgrade_changes_the_line(ctx):
    added = add_item("spicy chicken burger", 1, ctx)
    assert [u["name"] for u in added["upgrades"]] == ["Meal", "Extra cheese"]
    up = upgrade_item("Spicy Chicken Burger", "Meal", ctx)
    assert up["status"] == "upgraded" and up["extra"] == 4.00
    assert ctx.state["cart"] == {"Spicy Chicken Burger (Meal)": 1}
    assert ctx.state["cart_total"] == 13.50
    assert upgrade_item("Spicy Chicken Burger", "Meal", ctx)["status"] == "already_upgraded"
    assert upgrade_item("Spicy Chicken Burger", "gold leaf", ctx)["status"] == "no_such_upgrade"
    assert upgrade_item("Cola", "Large", ctx)["status"] == "not_in_order"
    # an upgraded line is added as is, and offers nothing more
    assert "upgrades" not in add_item("Flat White (Large)", 1, ctx)
    # "remove the burger" finds the upgraded line
    assert remove_item("burger", 0, ctx)["item"] == "Spicy Chicken Burger (Meal)"


def test_placed_orders_go_to_the_kitchen(ctx):
    ctx.state["table"] = "7"
    ctx.state["name"] = "Ana"
    add_item("Cappuccino", 2, ctx)
    review_order(ctx)
    placed = place_order(ctx)
    assert placed["sent_to_kitchen"] and placed["table"] == "7"
    status = order_status(ctx)
    assert status["kitchen_status"] in ("received", "preparing", "ready")
    assert status["table"] == "7"


def test_order_status_before_ordering(ctx):
    assert order_status(ctx)["status"] == "no_order"


# ---------------------------------------------------------------- the kitchen


def test_kitchen_tickets_move_on_by_hand_and_by_time(tmp_path, monkeypatch):
    kitchen = Kitchen(str(tmp_path / "k.db"))
    t = kitchen.send("CC-1", "u", "Ana", "3", {"Fries": 1}, 3.0, 10)
    assert t["status"] == "received" and t["table"] == "3"
    later = time.time() + 6
    monkeypatch.setattr(time, "time", lambda: later)
    assert kitchen.ticket("CC-1")["status"] == "preparing"
    monkeypatch.setattr(time, "time", lambda: later + 60)
    assert kitchen.ticket("CC-1")["status"] == "ready"
    kitchen.set_status("CC-1", "served")
    assert kitchen.ticket("CC-1")["status"] == "served"
    monkeypatch.setenv("CAFE_KITCHEN_AUTO", "off")
    kitchen.send("CC-2", "u", "", "", {"Cola": 1}, 2.5, 10)
    assert kitchen.ticket("CC-2")["status"] == "received"
    with pytest.raises(ValueError):
        kitchen.set_status("CC-2", "burnt")


# ---------------------------------------------------------------- the offline waiter


def actions(message, last_agent_text="", history=None, first=False):
    turn = Turn(message=message, last_agent_text=last_agent_text, history_text=history or [], first_message=first)
    return [(a.tool, a.args) for a in parse_actions(turn)]


GREETING = "Good afternoon! How are you feeling today: something light, really hungry, ...?"
OFFER = (
    "Great choice! Added 1 × Spicy Chicken Burger.\nYour total is $9.50.\n"
    "Would you like to make it a meal with fries and a cola for $4.00 more?\n"
    "Or I can add extra cheese for $1.00."
)


def test_a_mood_gets_saved_then_suggestions():
    assert actions("I'm feeling really hungry", GREETING) == [
        ("set_mood", {"mood": "hungry"}), ("recommend", {"item": ""})
    ]
    assert actions("Something light, please") == [("set_mood", {"mood": "light"}), ("recommend", {"item": ""})]
    # a mood with an order: no suggestions needed
    assert actions("I'm starving, I'll have the classic beef burger") == [
        ("set_mood", {"mood": "hungry"}), ("add_item", {"item": "Classic Beef Burger", "quantity": 1})
    ]
    # not moods
    assert actions("I'm tired", first=True)[0] == ("get_guest_context", {})
    assert ("save_profile", {"name": "Tired", "taste": ""}) not in actions("I'm tired")
    assert actions("show me the desserts") == [("show_menu", {"category": "desserts"})]
    assert actions("I like spicy food") == [("save_profile", {"name": "", "taste": "spicy"})]


def test_answers_to_an_upgrade_offer():
    assert offered_upgrade(OFFER) == ("Spicy Chicken Burger", ["Meal", "Extra cheese"])
    assert actions("Yes please", OFFER) == [("upgrade_item", {"item": "Spicy Chicken Burger", "upgrade": "Meal"})]
    assert actions("extra cheese instead", OFFER) == [
        ("upgrade_item", {"item": "Spicy Chicken Burger", "upgrade": "Extra cheese"})
    ]
    assert actions("No thanks", OFFER) == []
    assert actions("no thanks, that's all", OFFER) == [("review_order", {})]
    # ordering something else is not an answer to the offer
    assert actions("and a large cola", OFFER) == [("add_item", {"item": "Cola (Large)", "quantity": 1})]
    # a size belongs to the item it is said with
    assert actions("Add two peri-peri fries and a large cola") == [
        ("add_item", {"item": "Peri-Peri Fries", "quantity": 2}),
        ("add_item", {"item": "Cola (Large)", "quantity": 1}),
    ]
    assert actions("a large cola and peri-peri fries") == [
        ("add_item", {"item": "Cola (Large)", "quantity": 1}),
        ("add_item", {"item": "Peri-Peri Fries", "quantity": 1}),
    ]
    assert actions("Upgrade the Flat White: Extra shot") == [
        ("upgrade_item", {"item": "Flat White", "upgrade": "Extra shot"})
    ]
    assert actions("Something warm?") == [("recommend", {"item": ""})]  # not "Warm with jam"


def test_status_and_upgraded_lines():
    assert actions("Where's my order?") == [("order_status", {})]
    assert actions("Remove one Spicy Chicken Burger (Meal)") == [
        ("remove_item", {"item": "Spicy Chicken Burger (Meal)", "quantity": 1})
    ]
    assert actions("Add one Flat White (Large)") == [("add_item", {"item": "Flat White (Large)", "quantity": 1})]
    assert actions("yes", "Anything else, or are you ready to order?") == [("review_order", {})]


async def _visit(messages, table="5"):
    user = "guest-" + uuid.uuid4().hex[:8]
    runner = InMemoryRunner(agent=cafe.root_agent, app_name="journey")
    session = await runner.session_service.create_session(
        app_name="journey", user_id=user, state={"context": LUNCH_MILD, "table": table}
    )
    replies = []
    for text in messages:
        msg = types.Content(role="user", parts=[types.Part(text=text)])
        async for event in runner.run_async(user_id=user, session_id=session.id, new_message=msg):
            for part in (event.content.parts if event.content else None) or []:
                if part.text:
                    replies.append((event.author, part.text))
    session = await runner.session_service.get_session(app_name="journey", user_id=user, session_id=session.id)
    return dict(session.state), replies


def test_the_whole_visit_like_a_waiter():
    state, replies = asyncio.run(_visit([
        "Hi!",
        "I'm Maya",
        "I'm in the mood for something spicy",
        "I'll have the spicy chicken burger",
        "Yes please",
        "That's all",
        "Confirm",
        "Where's my order?",
    ]))
    text = "\n".join(t for _, t in replies)
    assert "table 5" in text and "How are you feeling today" in text
    assert "Here's what I'd pick for you" in text
    assert "make it a meal with fries and a cola for $4.00 more" in text
    assert state["mood"] == "spicy" and state["name"] == "Maya"
    assert state["cart"] == {"Spicy Chicken Burger (Meal)": 1} and state["cart_total"] == 13.50
    assert state["order_status"] == "placed"
    assert "gone to the kitchen" in text and "table 5" in replies[-2][1]
    assert replies[-1][0] == "checkout_agent" and state["order_id"] in replies[-1][1]


# ---------------------------------------------------------------- the web app


def test_qr_codes_tables_and_kitchen_api():
    client = TestClient(app)
    tables = client.get("/api/tables").json()["tables"]
    assert tables[0]["url"].endswith("/?table=1")
    svg = client.get("/qr/1.svg")
    assert svg.status_code == 200 and svg.headers["content-type"].startswith("image/svg+xml")
    assert client.get("/qr/bad!table.svg").status_code in (404, 422)
    for page in ("/kitchen", "/tables"):
        assert client.get(page).status_code == 200

    state = client.post("/api/session", json={"table": "6", "user_id": "kitchen-test"}).json()
    assert state["state"]["table"] == "6"
    assert client.post("/api/session", json={"table": "<script>"}).status_code == 422

    menu = client.get("/api/menu").json()
    burger = next(i for i in menu["categories"]["mains"] if i["item"] == "Spicy Chicken Burger")
    assert burger["upgrades"][0]["name"] == "Meal" and "hungry" in burger["moods"]
    assert "hungry" in menu["moods"]

    assert client.get("/api/orders/CC-0000").status_code == 404
    assert client.post("/api/kitchen/CC-0000", json={"status": "ready"}).status_code == 404
    assert client.post("/api/kitchen/CC-0000", json={"status": "burnt"}).status_code == 422
    assert "tickets" in client.get("/api/kitchen").json()
