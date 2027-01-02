"""Unit tests for the tools and the catalog. No ADK runner involved."""

from typing import Any, cast

from google.adk.tools.tool_context import ToolContext

from order_assistant_agent import state as keys
from order_assistant_agent import tools
from order_assistant_agent.catalog import find_item, format_price


class FakeContext:
    def __init__(self, **state: Any) -> None:
        self.state: dict[str, Any] = dict(state)


def ctx(**state: Any) -> ToolContext:
    return cast(ToolContext, FakeContext(**state))


def state_of(context: ToolContext) -> dict[str, Any]:
    return cast(FakeContext, context).state


def test_find_item_ignores_case_and_spacing() -> None:
    item = find_item("  spicy   CHICKEN burger ")
    assert item is not None
    assert item.name == "Spicy Chicken Burger"
    assert find_item("pizza") is None


def test_format_price() -> None:
    assert format_price(950) == "9.50"
    assert format_price(300) == "3.00"
    assert format_price(5) == "0.05"


def test_save_profile_normalises_and_skips_blank_taste() -> None:
    c = ctx()
    assert tools.save_profile(" Priya ", c, taste="  Spicy ")["status"] == "saved"
    assert state_of(c) == {keys.NAME: "Priya", keys.TASTE: "spicy"}

    c2 = ctx()
    tools.save_profile("Sam", c2, taste="   ")
    assert keys.TASTE not in state_of(c2)
    assert tools.save_profile("  ", c2)["status"] == "invalid"


def test_add_item_merges_quantities_and_computes_total() -> None:
    c = ctx()
    tools.add_item("fries", c, quantity=2)
    result = tools.add_item("FRIES", c)
    assert result["status"] == "added"
    assert state_of(c)[keys.CART] == {"Fries": 3}
    assert state_of(c)[keys.TOTAL] == "9.00"


def test_add_item_rejects_unknown_item_and_bad_quantity() -> None:
    c = ctx()
    assert tools.add_item("pizza", c)["status"] == "not_found"
    assert "Fries" in tools.add_item("pizza", c)["menu"]
    for bad in (0, -1, tools.MAX_QUANTITY + 1):
        assert tools.add_item("Fries", c, quantity=bad)["status"] == "invalid_quantity"
    assert keys.CART not in state_of(c)


def test_add_item_enforces_order_size_limit() -> None:
    c = ctx(**{keys.CART: {"Fries": tools.MAX_UNITS}})
    assert tools.add_item("Cola", c)["status"] == "cart_full"
    assert state_of(c)[keys.CART] == {"Fries": tools.MAX_UNITS}


def test_remove_item_decrements_then_deletes() -> None:
    c = ctx()
    tools.add_item("Cola", c, quantity=2)
    assert tools.remove_item("cola", c)["status"] == "removed"
    assert state_of(c)[keys.CART] == {"Cola": 1}
    assert state_of(c)[keys.TOTAL] == "2.50"
    tools.remove_item("Cola", c, quantity=5)
    assert state_of(c)[keys.CART] == {}
    assert state_of(c)[keys.TOTAL] == "0.00"
    assert tools.remove_item("Cola", c)["status"] == "not_in_cart"


def test_record_view_dedupes_and_keeps_order() -> None:
    c = ctx()
    for name in ("fries", "Cola", "FRIES"):
        tools.record_view(name, c)
    assert state_of(c)[keys.VIEWED] == ["Fries", "Cola"]
    assert tools.record_view("pizza", c)["status"] == "not_found"


def test_recommend_needs_an_order() -> None:
    c = ctx(**{keys.TASTE: "spicy", keys.VIEWED: ["Cola"]})
    assert tools.recommend(c) == {"status": "empty_cart", "suggestions": []}


def test_recommend_uses_the_cart_views_and_taste() -> None:
    c = ctx(
        **{
            keys.CART: {"Veggie Wrap": 1},
            keys.VIEWED: ["Hot Wings"],
            keys.TASTE: "spicy",
        }
    )
    result = tools.recommend(c)
    reasons = {s["item"]: s["reason"] for s in result["suggestions"]}
    # Scores: Iced Tea 3 (paired), Hot Wings 2 + 1 (viewed, spicy), Burger 1 (spicy).
    # Ties break alphabetically.
    assert list(reasons) == ["Hot Wings", "Iced Tea", "Spicy Chicken Burger"]
    assert reasons["Hot Wings"] == "you looked at it"
    assert reasons["Iced Tea"] == "goes with Veggie Wrap"
    assert reasons["Spicy Chicken Burger"] == "matches your spicy preference"


def test_recommend_never_suggests_items_already_in_the_cart() -> None:
    c = ctx(**{keys.CART: {"Spicy Chicken Burger": 1, "Fries": 1}})
    names = [s["item"] for s in tools.recommend(c)["suggestions"]]
    assert "Fries" not in names
    assert names == ["Cola"]


def test_recommend_stops_at_three() -> None:
    c = ctx(
        **{
            keys.CART: {"Veggie Wrap": 1},
            keys.VIEWED: ["Hot Wings", "Fries", "Cola", "Spicy Chicken Burger"],
        }
    )
    assert len(tools.recommend(c)["suggestions"]) == tools.MAX_SUGGESTIONS


def test_adding_a_suggested_item_removes_it_from_suggested() -> None:
    c = ctx(**{keys.CART: {"Spicy Chicken Burger": 1}})
    tools.recommend(c)
    assert state_of(c)[keys.SUGGESTED] == ["Cola", "Fries"]
    tools.add_item("Fries", c)
    assert state_of(c)[keys.SUGGESTED] == ["Cola"]
