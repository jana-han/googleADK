"""Tools the agents call.

The docstring and type hints are what the model reads, so keep them accurate.
Every tool returns a dict with a "status" the model can act on. Tools that
change the order go through _write_cart so the total is always computed in
code.
"""

import logging
from typing import Any

from google.adk.tools.tool_context import ToolContext

from . import state as keys
from .catalog import ITEMS, MENU, PAIRS, find_item, format_price

logger = logging.getLogger(__name__)

MAX_QUANTITY = 10  # per call
MAX_UNITS = 20  # in the whole order
MAX_SUGGESTIONS = 3

# Scores used by recommend(). Co-purchase is the strongest signal.
SCORE_PAIRED = 3
SCORE_VIEWED = 2
SCORE_TASTE = 1


def _not_found(item: str) -> dict[str, Any]:
    return {"status": "not_found", "item": item, "menu": [i.name for i in ITEMS]}


def _read_cart(tool_context: ToolContext) -> dict[str, int]:
    return dict(tool_context.state.get(keys.CART, {}))


def _write_cart(tool_context: ToolContext, cart: dict[str, int]) -> None:
    """Saves the cart and recomputes everything derived from it."""
    tool_context.state[keys.CART] = cart
    total_cents = sum(MENU[name].price_cents * qty for name, qty in cart.items())
    tool_context.state[keys.TOTAL] = format_price(total_cents)
    suggested = tool_context.state.get(keys.SUGGESTED)
    if suggested is not None:
        tool_context.state[keys.SUGGESTED] = [n for n in suggested if n not in cart]


def _valid_quantity(quantity: int) -> bool:
    return isinstance(quantity, int) and 1 <= quantity <= MAX_QUANTITY


def show_menu() -> dict[str, Any]:
    """Returns every item that can be ordered, with its price and tags.

    Returns:
        A dict with a status and a list of items. Each item has a name, a
        price and tags such as "spicy" or "vegetarian".
    """
    return {
        "status": "success",
        "items": [
            {"name": i.name, "price": format_price(i.price_cents), "tags": sorted(i.tags)}
            for i in ITEMS
        ],
    }


def save_profile(name: str, tool_context: ToolContext, taste: str | None = None) -> dict[str, Any]:
    """Saves the user's name and an optional taste preference.

    Args:
        name: The user's name.
        taste: An optional taste preference such as "spicy" or "vegetarian".

    Returns:
        A dict with a status.
    """
    name = name.strip()
    if not name:
        return {"status": "invalid", "message": "A name is required."}
    tool_context.state[keys.NAME] = name
    if taste and taste.strip():
        tool_context.state[keys.TASTE] = taste.strip().lower()
    return {"status": "saved"}


def record_view(item: str, tool_context: ToolContext) -> dict[str, Any]:
    """Records that the user looked at an item. Used to improve suggestions.

    Args:
        item: The item name from the menu. Case does not matter.

    Returns:
        A dict with a status and the canonical item name.
    """
    found = find_item(item)
    if found is None:
        return _not_found(item)
    viewed = list(tool_context.state.get(keys.VIEWED, []))
    if found.name not in viewed:
        viewed.append(found.name)
        tool_context.state[keys.VIEWED] = viewed
    return {"status": "recorded", "item": found.name}


def add_item(item: str, tool_context: ToolContext, quantity: int = 1) -> dict[str, Any]:
    """Adds an item to the user's order and updates the total.

    Args:
        item: The item name from the menu. Case does not matter.
        quantity: How many to add, from 1 to 10. Defaults to 1.

    Returns:
        A dict with a status, the cart and the total.
    """
    found = find_item(item)
    if found is None:
        return _not_found(item)
    if not _valid_quantity(quantity):
        return {"status": "invalid_quantity", "max_per_call": MAX_QUANTITY}
    cart = _read_cart(tool_context)
    if sum(cart.values()) + quantity > MAX_UNITS:
        return {"status": "cart_full", "max_units": MAX_UNITS}
    cart[found.name] = cart.get(found.name, 0) + quantity
    _write_cart(tool_context, cart)
    return {
        "status": "added",
        "item": found.name,
        "cart": cart,
        "total": tool_context.state[keys.TOTAL],
    }


def remove_item(item: str, tool_context: ToolContext, quantity: int = 1) -> dict[str, Any]:
    """Removes an item from the user's order and updates the total.

    Args:
        item: The item name from the menu. Case does not matter.
        quantity: How many to remove, from 1 to 10. Defaults to 1.

    Returns:
        A dict with a status, the cart and the total.
    """
    found = find_item(item)
    if found is None:
        return _not_found(item)
    if not _valid_quantity(quantity):
        return {"status": "invalid_quantity", "max_per_call": MAX_QUANTITY}
    cart = _read_cart(tool_context)
    if found.name not in cart:
        return {"status": "not_in_cart", "item": found.name}
    remaining = cart[found.name] - quantity
    if remaining > 0:
        cart[found.name] = remaining
    else:
        del cart[found.name]
    _write_cart(tool_context, cart)
    return {
        "status": "removed",
        "item": found.name,
        "cart": cart,
        "total": tool_context.state[keys.TOTAL],
    }


def recommend(tool_context: ToolContext) -> dict[str, Any]:
    """Suggests add-ons from what the user ordered, looked at and likes.

    Returns:
        A dict with a status and up to three suggestions. Each suggestion has
        an item name and a short reason. Status is "empty_cart" when nothing
        has been ordered yet.
    """
    cart = _read_cart(tool_context)
    if not cart:
        return {"status": "empty_cart", "suggestions": []}

    taste = tool_context.state.get(keys.TASTE)
    viewed: list[str] = tool_context.state.get(keys.VIEWED, [])
    scores: dict[str, int] = {}
    reasons: dict[str, str] = {}

    def bump(name: str, points: int, reason: str) -> None:
        scores[name] = scores.get(name, 0) + points
        reasons.setdefault(name, reason)

    for ordered in cart:
        for other in PAIRS.get(ordered, ()):
            if other not in cart:
                bump(other, SCORE_PAIRED, f"goes with {ordered}")
    for name in viewed:
        if name not in cart:
            bump(name, SCORE_VIEWED, "you looked at it")
    if taste:
        for item in ITEMS:
            if item.name not in cart and taste in item.tags:
                bump(item.name, SCORE_TASTE, f"matches your {taste} preference")

    ranked = sorted(scores, key=lambda n: (-scores[n], n))[:MAX_SUGGESTIONS]
    tool_context.state[keys.SUGGESTED] = ranked
    return {
        "status": "ok",
        "suggestions": [{"item": n, "reason": reasons[n]} for n in ranked],
    }
