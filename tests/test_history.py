"""Order history, usual orders, and the tools that use them."""

from datetime import datetime

import pytest

from cafe_agent import tools
from cafe_agent.context import build_context, preset_weather
from cafe_agent.history import OrderHistory, seed_demo_guests, usual_order


@pytest.fixture
def store(tmp_path):
    return OrderHistory(str(tmp_path / "h.db"))


def order(items, period="lunch"):
    return {"items": items, "period": period}


def test_usual_needs_repeat_orders():
    assert usual_order([order({"Fries": 1})], "lunch") is None
    usual = usual_order(
        [order({"Veggie Wrap": 1, "Iced Tea": 1}), order({"Veggie Wrap": 1}), order({"Veggie Wrap": 2, "Cola": 1})],
        "lunch",
    )
    # Veggie Wrap is in 3 of 3 orders; Iced Tea and Cola only once each
    assert usual["items"] == {"Veggie Wrap": 1}
    assert usual["times"] == 3 and usual["out_of"] == 3


def test_seeded_demo_guests(store):
    seed_demo_guests(store, today=datetime(2026, 12, 19, 9, 0))
    seed_demo_guests(store)  # adding twice changes nothing
    assert len(store.orders("demo-priya")) == 12
    assert store.profile("demo-priya") == {"name": "Priya", "taste": "spicy"}
    priya = store.insights("demo-priya", "morning")
    assert priya["usual"]["items"] == {"Flat White": 1, "Butter Croissant": 1}
    lunch = store.insights("demo-priya", "lunch")["usual"]["items"]
    assert lunch == {"Spicy Chicken Burger": 1, "Peri-Peri Fries": 1, "Mango Lassi": 1}
    assert store.insights("demo-sam", "lunch")["usual"]["items"] == {"Tomato Basil Soup": 1, "Side Salad": 1}
    assert store.insights("demo-sam", "afternoon")["usual"] is None


def test_profile_keeps_existing_values(store):
    store.save_profile("u", "Ana", "spicy")
    store.save_profile("u", "", "")
    assert store.profile("u") == {"name": "Ana", "taste": "spicy"}


@pytest.fixture
def lunch_ctx(ctx):
    ctx.user_id = "history-guest"
    ctx.state["context"] = build_context(datetime(2026, 12, 19, 12, 30), preset_weather("rainy"))
    return ctx


def place(ctx, *items):
    for item in items:
        tools.add_item(item, 1, ctx)
    tools.review_order(ctx)
    return tools.place_order(ctx)


def fresh(ctx):
    for key, value in tools.DEFAULT_STATE.items():
        if key != "context":
            ctx.state[key] = value.copy() if isinstance(value, (dict, list)) else value
    return ctx


def test_placing_orders_builds_a_usual(lunch_ctx):
    ctx = lunch_ctx
    assert tools.get_guest_context(ctx)["returning"] is False
    assert tools.order_usual(ctx)["status"] == "no_usual"
    assert tools.reorder_last(ctx)["status"] == "none"

    place(ctx, "Veggie Wrap", "Iced Tea")
    place(fresh(ctx), "Veggie Wrap", "Fresh Lemonade")

    info = tools.get_guest_context(fresh(ctx))
    assert info["returning"] and info["visits"] == 2
    assert info["usual_now"]["items"] == {"Veggie Wrap": 1}
    assert info["weather"] == "9°C and rainy" and info["period"] == "lunch"

    past = tools.get_past_orders(5, ctx)
    assert past["orders"][0]["items"] == {"Veggie Wrap": 1, "Fresh Lemonade": 1}
    assert past["orders"][0]["period"] == "lunch" and past["orders"][0]["weather"] == "9°C and rainy"

    assert tools.order_usual(ctx)["items"] == {"Veggie Wrap": 1}
    assert tools.reorder_last(ctx)["items"] == {"Veggie Wrap": 1, "Fresh Lemonade": 1}
    assert ctx.state["cart"] == {"Veggie Wrap": 2, "Fresh Lemonade": 1}


def test_no_usual_at_this_time_mentions_other_times(lunch_ctx):
    ctx = lunch_ctx
    ctx.user_id = "morning-person"
    ctx.state["context"] = build_context(datetime(2026, 12, 19, 8, 30), preset_weather("cold"))
    place(ctx, "Cappuccino")
    place(fresh(ctx), "Cappuccino")
    ctx.state["context"] = build_context(datetime(2026, 12, 19, 19, 0), preset_weather("cold"))
    result = tools.order_usual(fresh(ctx))
    assert result["status"] == "no_usual"
    assert result["usual_at_other_times"] == {"morning": {"Cappuccino": 1}}


def test_recommend_uses_habits_and_weather(lunch_ctx):
    ctx = lunch_ctx
    ctx.user_id = "soup-lover"
    place(ctx, "Tomato Basil Soup")
    place(fresh(ctx), "Tomato Basil Soup", "Side Salad")
    picks = tools.recommend("", fresh(ctx))["suggestions"]
    assert picks[0]["item"] == "Tomato Basil Soup"
    assert "usual lunch order" in picks[0]["reason"]
