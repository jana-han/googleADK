"""Unit tests for the tools, called directly with a fake ToolContext."""

from cafe_agent import tools
from cafe_agent.menu import find_items, resolve_item


def test_resolve_item_handles_case_and_aliases():
    assert resolve_item("spicy chicken burger") == "Spicy Chicken Burger"
    assert resolve_item("coke") == "Cola"
    assert resolve_item("peri peri fries") == "Peri-Peri Fries"
    assert resolve_item("Mystery Dish") is None


def test_find_items_prefers_the_longest_match():
    found = [item for _, item in find_items("two peri-peri fries and some fries")]
    assert found == ["Peri-Peri Fries", "Fries"]


def test_add_item_tracks_quantity_and_total(ctx):
    tools.add_item("fries", 2, ctx)
    result = tools.add_item("Cola", 1, ctx)
    assert ctx.state["cart"] == {"Fries": 2, "Cola": 1}
    assert ctx.state["cart_total"] == 8.50
    assert result["status"] == "added" and result["cart_total"] == 8.50


def test_add_item_rejects_unknown_items(ctx):
    assert tools.add_item("Mystery Dish", 1, ctx)["status"] == "not_found"
    assert ctx.state["cart"] == {}


def test_unknown_items_get_close_matches(ctx):
    result = tools.describe_item("burger", ctx)
    assert result["status"] == "not_found"
    assert result["did_you_mean"] == ["Spicy Chicken Burger", "Classic Beef Burger"]
    assert "did_you_mean" not in tools.add_item("sushi", 1, ctx)


def test_add_item_caps_quantity(ctx):
    tools.add_item("Fries", 50, ctx)
    assert ctx.state["cart"]["Fries"] == tools.MAX_QUANTITY


def test_remove_item_some_or_all(ctx):
    tools.add_item("Fries", 3, ctx)
    assert tools.remove_item("fries", 1, ctx)["quantity"] == 2
    assert tools.remove_item("Fries", 0, ctx)["quantity"] == 0
    assert ctx.state["cart"] == {} and ctx.state["cart_total"] == 0
    assert tools.remove_item("Fries", 1, ctx)["status"] == "not_in_order"


def test_describe_item_records_views_once(ctx):
    tools.describe_item("halloumi wrap", ctx)
    tools.describe_item("Jalapeño Halloumi Wrap", ctx)
    assert ctx.state["viewed"] == ["Jalapeño Halloumi Wrap"]


def test_save_profile_normalizes_taste(ctx):
    tools.save_profile("priya", "I love spicy food", ctx)
    assert ctx.state["name"] == "Priya" and ctx.state["taste"] == "spicy"
    tools.save_profile("", "", ctx)  # empty values keep what is there
    assert ctx.state["name"] == "Priya"


def test_show_menu_filters_by_category():
    assert list(tools.show_menu("drinks")["menu"]) == ["drinks"]
    assert len(tools.show_menu("")["menu"]) == 4


def test_checkout_needs_review_then_places(ctx):
    assert tools.place_order(ctx)["status"] == "empty"
    tools.add_item("Veggie Wrap", 1, ctx)
    assert tools.place_order(ctx)["status"] == "needs_review"
    review = tools.review_order(ctx)
    assert review["status"] == "ready" and review["total"] == 8.00
    placed = tools.place_order(ctx)
    assert placed["status"] == "placed" and placed["order_id"].startswith("CC-")
    # a placed order is locked
    assert tools.add_item("Fries", 1, ctx)["status"] == "order_closed"
    assert tools.place_order(ctx)["status"] == "order_closed"


def test_changing_the_order_after_review_requires_a_new_review(ctx):
    tools.add_item("Veggie Wrap", 1, ctx)
    tools.review_order(ctx)
    tools.add_item("Fries", 1, ctx)
    assert ctx.state["order_status"] == "open"
    assert tools.place_order(ctx)["status"] == "needs_review"
