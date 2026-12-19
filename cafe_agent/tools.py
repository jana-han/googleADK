"""Tools the agents call. Each one reads or writes the shared session state.

The model reads each docstring and type hint to decide when and how to call a
tool, so keep them clear. Every tool returns a dict with a "status".

State keys (all set to safe defaults by init_state, so no agent ever sees a
missing key):

    name, taste        the guest's profile
    cart               {item: quantity}
    cart_total         float
    viewed             items the guest asked about, oldest first
    suggested          items the recommender offered
    order_status       "open" -> "reviewing" -> "placed"
    order_id           set once the order is placed
"""

import random
import string

from google.adk.agents.callback_context import CallbackContext
from google.adk.tools import ToolContext

from .menu import CATEGORIES, CURRENCY, MENU, normalize_taste, price_of, resolve_item, similar_items
from .recommender import recommend_items

MAX_QUANTITY = 10

DEFAULT_STATE = {
    "name": "",
    "taste": "",
    "cart": {},
    "cart_total": 0.0,
    "viewed": [],
    "suggested": [],
    "order_status": "open",
    "order_id": "",
}


def init_state(callback_context: CallbackContext) -> None:
    """before_agent_callback: fills in any missing state key with a default."""
    state = callback_context.state
    for key, value in DEFAULT_STATE.items():
        if key not in state:
            state[key] = value.copy() if isinstance(value, (dict, list)) else value
    return None


def _cart_lines(cart: dict) -> list[dict]:
    return [
        {
            "item": item,
            "quantity": qty,
            "unit_price": price_of(item),
            "line_total": round(price_of(item) * qty, 2),
        }
        for item, qty in cart.items()
    ]


def _save_cart(state, cart: dict) -> float:
    # Always assign a new object: ADK tracks state changes by assignment.
    state["cart"] = dict(cart)
    total = round(sum(price_of(i) * q for i, q in cart.items()), 2)
    state["cart_total"] = total
    if state.get("order_status") == "reviewing":
        state["order_status"] = "open"  # the order changed, so review again
    return total


def _unknown(item: str) -> dict:
    similar = similar_items(item)
    result = {"status": "not_found", "item": item}
    if similar:
        result["did_you_mean"] = similar
        result["message"] = "Not an exact match. Ask the guest which of did_you_mean they meant."
    else:
        result["message"] = f"'{item}' is not on the menu. Call show_menu to see what is."
    return result


def _closed() -> dict:
    return {"status": "order_closed", "message": "This order has already been placed."}


# ---------------------------------------------------------------------------
# Host
# ---------------------------------------------------------------------------


def save_profile(name: str, taste: str, tool_context: ToolContext) -> dict:
    """Saves the guest's name and taste preference.

    Args:
        name: The guest's first name. Pass an empty string if they did not say.
        taste: A taste preference in the guest's words, such as "spicy" or
            "vegetarian". Pass an empty string if they did not say.

    Returns:
        A dict with a status and the saved profile.
    """
    state = tool_context.state
    if name.strip():
        state["name"] = name.strip().title()
    if taste.strip():
        state["taste"] = normalize_taste(taste) or taste.strip().lower()
    return {
        "status": "saved",
        "name": state.get("name", ""),
        "new_name": bool(name.strip()),
        "taste": state.get("taste", ""),
    }


# ---------------------------------------------------------------------------
# Menu
# ---------------------------------------------------------------------------


def show_menu(category: str) -> dict:
    """Lists items that can be ordered, with prices, grouped by category.

    Args:
        category: One of "mains", "sides", "drinks", "desserts", or an empty
            string for the whole menu.

    Returns:
        A dict with a status and a mapping of category to items.
    """
    wanted = category.strip().lower()
    cats = [wanted] if wanted in CATEGORIES else CATEGORIES
    menu = {
        cat: [
            {"item": name, "price": info["price"], "tags": info["tags"]}
            for name, info in MENU.items()
            if info["category"] == cat
        ]
        for cat in cats
    }
    return {"status": "success", "currency": CURRENCY, "menu": menu}


def describe_item(item: str, tool_context: ToolContext) -> dict:
    """Describes one menu item and records that the guest looked at it.

    Call this whenever the guest asks about an item, even if they then order it.

    Args:
        item: The item name. Close matches such as "chicken burger" also work.

    Returns:
        A dict with a status and the item's details.
    """
    name = resolve_item(item)
    if name is None:
        return _unknown(item)
    viewed = tool_context.state.get("viewed", [])
    if name not in viewed:
        tool_context.state["viewed"] = viewed + [name]
    info = MENU[name]
    return {
        "status": "success",
        "item": name,
        "price": info["price"],
        "category": info["category"],
        "tags": info["tags"],
        "description": info["description"],
    }


def add_item(item: str, quantity: int, tool_context: ToolContext) -> dict:
    """Adds an item to the guest's order.

    Args:
        item: The item name. Close matches such as "chicken burger" also work.
        quantity: How many to add, usually 1.

    Returns:
        A dict with a status, the item, its new quantity and the order total.
    """
    state = tool_context.state
    if state.get("order_status") == "placed":
        return _closed()
    name = resolve_item(item)
    if name is None:
        return _unknown(item)
    quantity = max(1, min(int(quantity or 1), MAX_QUANTITY))
    cart = dict(state.get("cart", {}))
    cart[name] = min(cart.get(name, 0) + quantity, MAX_QUANTITY)
    total = _save_cart(state, cart)
    return {
        "status": "added",
        "item": name,
        "added": quantity,
        "quantity": cart[name],
        "cart_total": total,
    }


def remove_item(item: str, quantity: int, tool_context: ToolContext) -> dict:
    """Removes an item from the guest's order.

    Args:
        item: The item name. Close matches such as "fries" also work.
        quantity: How many to remove. Pass 0 to remove all of that item.

    Returns:
        A dict with a status, the item, what is left of it and the order total.
    """
    state = tool_context.state
    if state.get("order_status") == "placed":
        return _closed()
    name = resolve_item(item)
    cart = dict(state.get("cart", {}))
    if name is None or name not in cart:
        return {"status": "not_in_order", "item": name or item}
    quantity = int(quantity or 0)
    left = 0 if quantity <= 0 else max(cart[name] - quantity, 0)
    if left:
        cart[name] = left
    else:
        del cart[name]
    total = _save_cart(state, cart)
    return {"status": "removed", "item": name, "quantity": left, "cart_total": total}


# ---------------------------------------------------------------------------
# Recommender
# ---------------------------------------------------------------------------


def recommend(item: str, tool_context: ToolContext) -> dict:
    """Suggests up to three items to add, based on the order, the guest's taste
    preference and what they looked at. Each suggestion comes with a reason.

    Args:
        item: An item the guest asked about, as in "what goes with the fries?".
            Pass an empty string to base suggestions on the order alone.

    Returns:
        A dict with a status and a list of suggestions (item, price, reason).
    """
    state = tool_context.state
    suggestions = recommend_items(
        cart=state.get("cart", {}),
        taste=state.get("taste", ""),
        viewed=state.get("viewed", []),
        focus=resolve_item(item) if item else None,
    )
    state["suggested"] = [s["item"] for s in suggestions]
    return {"status": "ok", "suggestions": suggestions}


# ---------------------------------------------------------------------------
# Checkout
# ---------------------------------------------------------------------------


def review_order(tool_context: ToolContext) -> dict:
    """Returns the full order with line totals, ready to read back to the guest
    before they confirm.

    Returns:
        A dict with a status, the order lines and the total.
    """
    state = tool_context.state
    if state.get("order_status") == "placed":
        return {**_closed(), "order_id": state.get("order_id", "")}
    cart = state.get("cart", {})
    if not cart:
        return {"status": "empty", "message": "The order is empty."}
    state["order_status"] = "reviewing"
    return {
        "status": "ready",
        "name": state.get("name", ""),
        "lines": _cart_lines(cart),
        "total": state.get("cart_total", 0.0),
    }


def place_order(tool_context: ToolContext) -> dict:
    """Places the order. Only call this after review_order and after the guest
    has clearly confirmed.

    Returns:
        A dict with a status, the order id and the total.
    """
    state = tool_context.state
    if state.get("order_status") == "placed":
        return {**_closed(), "order_id": state.get("order_id", "")}
    if not state.get("cart"):
        return {"status": "empty", "message": "The order is empty."}
    if state.get("order_status") != "reviewing":
        return {
            "status": "needs_review",
            "message": "Call review_order and get the guest's confirmation first.",
        }
    order_id = "CC-" + "".join(random.choices(string.digits, k=4))
    state["order_status"] = "placed"
    state["order_id"] = order_id
    return {
        "status": "placed",
        "order_id": order_id,
        "total": state.get("cart_total", 0.0),
        "ready_in_minutes": 10 + 2 * sum(state["cart"].values()),
    }
