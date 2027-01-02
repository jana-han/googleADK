"""Turns session state into the JSON the interface draws.

The interface never reads raw state. It gets this view, so the state keys can
change without touching the front end.
"""

from collections.abc import Mapping
from typing import Any

from order_assistant_agent import state as keys
from order_assistant_agent.catalog import ITEMS, MENU, format_price
from order_assistant_agent.config import CURRENCY


def menu_view() -> list[dict[str, str]]:
    """The menu, as the interface lists it."""
    return [{"name": i.name, "price": format_price(i.price_cents)} for i in ITEMS]


def order_view(state: Mapping[str, Any]) -> dict[str, Any]:
    """Builds the order card from session state."""
    cart: Mapping[str, int] = state.get(keys.CART, {})
    items = [
        {
            "name": name,
            "quantity": quantity,
            "unit_price": format_price(MENU[name].price_cents),
            "line_total": format_price(MENU[name].price_cents * quantity),
        }
        for name, quantity in cart.items()
        if name in MENU
    ]
    suggested = [
        {"name": name, "price": format_price(MENU[name].price_cents)}
        for name in state.get(keys.SUGGESTED, [])
        if name in MENU
    ]
    return {
        "name": state.get(keys.NAME),
        "taste": state.get(keys.TASTE),
        "items": items,
        "item_count": sum(item["quantity"] for item in items),
        "total": state.get(keys.TOTAL, "0.00"),
        "suggested": suggested,
        "currency": CURRENCY,
    }
