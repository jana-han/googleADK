"""Tools the agents call. Each one reads or writes the shared session state.

The model reads each docstring and type hint to decide when and how to call a
tool, so keep them clear. Every tool returns a dict with a "status".

State keys (all set to safe defaults by init_state, so no agent ever sees a
missing key):

    name, taste        the guest's profile
    mood               how the guest feels today ("light", "hungry", ...)
    table              the table the guest scanned the QR code at, if any
    cart               {line: quantity}; a line is an item, or an upgraded
                       item such as "Flat White (Large)"
    cart_total         float
    viewed             items the guest asked about, oldest first
    suggested          items the recommender offered
    order_status       "open" -> "reviewing" -> "placed" (then the kitchen
                       takes over: see kitchen.py)
    order_id           set once the order is placed
    context            time of day, weekday and weather (see context.py),
                       refreshed by the server before every turn

Past orders and profiles live outside the session, in history.py, keyed by
the ADK user id, so they carry over from one visit to the next.
"""

import random
import string
from datetime import datetime

from google.adk.agents.callback_context import CallbackContext
from google.adk.tools import ToolContext

from .context import current_context
from .history import get_store
from .kitchen import get_kitchen
from .menu import (
    CATEGORIES,
    CURRENCY,
    MENU,
    MOODS,
    base_item,
    find_upgrade,
    is_line,
    line_name,
    normalize_mood,
    normalize_taste,
    price_of,
    resolve_item,
    similar_items,
    split_line,
    upgrades_for,
)
from .recommender import recommend_items

MAX_QUANTITY = 10

DEFAULT_STATE = {
    "name": "",
    "taste": "",
    "mood": "",
    "table": "",
    "cart": {},
    "cart_total": 0.0,
    "viewed": [],
    "suggested": [],
    "order_status": "open",
    "order_id": "",
    "context": {},
}


def initial_state(user_id: str, context: dict | None = None, table: str | None = None) -> dict:
    """State for a new visit: defaults, the guest's saved profile, the context and table."""
    state = {k: (v.copy() if isinstance(v, (dict, list)) else v) for k, v in DEFAULT_STATE.items()}
    state.update({k: v for k, v in get_store().profile(user_id).items() if v})
    state["context"] = context or current_context()
    state["table"] = table or ""
    return state


def init_state(callback_context: CallbackContext) -> None:
    """before_agent_callback: fills in any missing state key with a default."""
    state = callback_context.state
    for key, value in DEFAULT_STATE.items():
        if key not in state:
            state[key] = value.copy() if isinstance(value, (dict, list)) else value
    # The web server sets these itself; `adk web` and the CLI rely on this.
    if not state.get("context"):
        state["context"] = current_context()
    if not state.get("name"):
        profile = get_store().profile(callback_context.user_id)
        if profile["name"]:
            state["name"] = profile["name"]
            state["taste"] = state.get("taste") or profile["taste"]
    return None


def _period(state) -> str:
    return (state.get("context") or {}).get("period", "")


def _habits(tool_context: ToolContext) -> dict:
    return get_store().insights(tool_context.user_id, _period(tool_context.state))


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
    get_store().save_profile(tool_context.user_id, state.get("name", ""), state.get("taste", ""))
    return {
        "status": "saved",
        "name": state.get("name", ""),
        "new_name": bool(name.strip()),
        "taste": state.get("taste", ""),
    }


def set_mood(mood: str, tool_context: ToolContext) -> dict:
    """Saves how the guest is feeling today, so suggestions can suit it.

    Args:
        mood: The guest's mood in their words or one of: light, hungry,
            comfort, treat, spicy, healthy, energy.

    Returns:
        A dict with a status and the saved mood.
    """
    key = normalize_mood(mood) or mood.strip().lower()[:40]
    tool_context.state["mood"] = key
    return {"status": "saved", "mood": key, "label": MOODS[key]["label"] if key in MOODS else mood}


# ---------------------------------------------------------------------------
# Menu
# ---------------------------------------------------------------------------


def show_menu(category: str) -> dict:
    """Lists items that can be ordered, with prices, grouped by category.

    Args:
        category: One of "breakfast", "mains", "sides", "drinks", "desserts",
            or an empty string for the whole menu.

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
    line = item.strip() if split_line(item.strip())[1] else None
    name = line or resolve_item(item)
    if name is None:
        return _unknown(item)
    quantity = max(1, min(int(quantity or 1), MAX_QUANTITY))
    cart = dict(state.get("cart", {}))
    cart[name] = min(cart.get(name, 0) + quantity, MAX_QUANTITY)
    total = _save_cart(state, cart)
    result = {
        "status": "added",
        "item": name,
        "added": quantity,
        "quantity": cart[name],
        "cart_total": total,
    }
    if not split_line(name)[1] and upgrades_for(name):
        # A waiter offers the first of these, with its price.
        result["upgrades"] = upgrades_for(name)
    return result


def upgrade_item(item: str, upgrade: str, tool_context: ToolContext) -> dict:
    """Upgrades an item already in the order, such as a large coffee or making
    a burger a meal. Only call it when the guest accepts an upgrade.

    Args:
        item: The item in the order, such as "Flat White".
        upgrade: The upgrade's name from add_item's upgrades, such as "Large"
            or "Meal".

    Returns:
        A dict with a status, the upgraded line, the extra cost and the total.
    """
    state = tool_context.state
    if state.get("order_status") == "placed":
        return _closed()
    base = resolve_item(item)
    cart = dict(state.get("cart", {}))
    lines = [k for k in cart if base and base_item(k) == base]
    if not lines:
        return {"status": "not_in_order", "item": base or item}
    chosen = find_upgrade(base, upgrade)
    if chosen is None:
        return {"status": "no_such_upgrade", "item": base, "upgrades": upgrades_for(base)}
    line = next((k for k in lines if not split_line(k)[1]), lines[-1])
    new = line_name(base, chosen["name"])
    if line == new:
        return {"status": "already_upgraded", "item": new, "cart_total": state.get("cart_total", 0.0)}
    qty = cart.pop(line)
    cart[new] = min(cart.get(new, 0) + qty, MAX_QUANTITY)
    total = _save_cart(state, cart)
    return {
        "status": "upgraded",
        "item": new,
        "upgrade": chosen["name"],
        "pitch": chosen["pitch"],
        "quantity": qty,
        "extra": round((price_of(new) - price_of(line)) * qty, 2),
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
    cart = dict(state.get("cart", {}))
    name = item.strip() if item.strip() in cart else resolve_item(item)
    if name is not None and name not in cart:
        # "remove the chicken burger" when the order has "Spicy Chicken Burger (Meal)"
        name = next((k for k in reversed(list(cart)) if base_item(k) == name), name)
    if name is None:
        # "remove the burger" when only one line in the order is a burger
        matches = [k for k in cart if item.strip().lower() in k.lower()]
        name = matches[0] if len(matches) == 1 else None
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
    """Suggests up to three items to add. It weighs the guest's usual order at
    this time of day, what suits the time and the weather, the current order,
    their taste preference and what they looked at. Each suggestion comes with
    a reason.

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
        context=state.get("context") or {},
        habits=_habits(tool_context),
        mood=state.get("mood", ""),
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
    ctx = state.get("context") or current_context()
    get_store().add_order(
        user_id=tool_context.user_id,
        order_id=order_id,
        items=dict(state["cart"]),
        total=state.get("cart_total", 0.0),
        placed_at=ctx["local_time"],
        period=ctx["period"],
        weekday=ctx["weekday"],
        weather=(ctx.get("weather") or {}).get("summary", ""),
    )
    ready_in = 8 + 2 * sum(state["cart"].values())
    ticket = get_kitchen().send(
        order_id=order_id,
        user_id=tool_context.user_id,
        guest=state.get("name", ""),
        table=state.get("table", ""),
        items=dict(state["cart"]),
        total=state.get("cart_total", 0.0),
        ready_in=ready_in,
    )
    return {
        "status": "placed",
        "order_id": order_id,
        "total": state.get("cart_total", 0.0),
        "table": state.get("table", ""),
        "sent_to_kitchen": True,
        "kitchen_status": ticket["status"],
        "ready_in_minutes": ready_in,
    }


def order_status(tool_context: ToolContext) -> dict:
    """Checks on the guest's placed order in the kitchen: received,
    preparing, ready or served. Use it for "where is my order?".

    Returns:
        A dict with a status and the kitchen's progress on the order.
    """
    order_id = tool_context.state.get("order_id", "")
    ticket = get_kitchen().ticket(order_id) if order_id else None
    if not ticket:
        return {"status": "no_order", "message": "This guest has not placed an order yet."}
    return {
        "status": "ok",
        "order_id": order_id,
        "kitchen_status": ticket["status"],
        "ready_in_minutes": ticket["ready_in_minutes"],
        "minutes_waited": ticket["age_seconds"] // 60,
        "table": ticket["table"],
    }


# ---------------------------------------------------------------------------
# Context and history
# ---------------------------------------------------------------------------


def get_guest_context(tool_context: ToolContext) -> dict:
    """Returns the time of day, the weather and what we know about this guest:
    whether they have visited before, their usual order at this time of day
    and their last order. Call it at the start of a conversation to greet the
    guest, and whenever you need their habits.

    Returns:
        A dict with a status, the context, and the guest's history insights.
    """
    state = tool_context.state
    ctx = state.get("context") or current_context()
    habits = _habits(tool_context)
    return {
        "status": "ok",
        "name": state.get("name", ""),
        "table": state.get("table", ""),
        "mood": state.get("mood", ""),
        "returning": habits["visits"] > 0,
        "visits": habits["visits"],
        "time": ctx["time"],
        "weekday": ctx["weekday"],
        "period": ctx["period"],
        "greeting": ctx["greeting"],
        "weather": (ctx.get("weather") or {}).get("summary", ""),
        "weather_feel": (ctx.get("weather") or {}).get("feel", ""),
        "weather_wet": (ctx.get("weather") or {}).get("wet", False),
        "usual_now": habits["usual"],
        "last_order": habits["last_order"],
        "favourites": habits["favourites"],
    }


def get_past_orders(limit: int, tool_context: ToolContext) -> dict:
    """Lists the guest's past orders, newest first, with when they were placed.

    Args:
        limit: How many orders to return, usually 5.

    Returns:
        A dict with a status and a list of orders (items, total, day, time of day).
    """
    limit = max(1, min(int(limit or 5), 20))
    orders = get_store().orders(tool_context.user_id, limit=limit)
    if not orders:
        return {"status": "none", "message": "No past orders for this guest."}
    return {
        "status": "ok",
        "orders": [
            {
                "items": o["items"],
                "total": o["total"],
                "date": o["placed_at"][:10],
                "day": datetime.strptime(o["placed_at"][:10], "%Y-%m-%d").strftime("%a %d %b"),
                "weekday": o["weekday"],
                "period": o["period"],
                "weather": o["weather"],
            }
            for o in orders
        ],
    }


def _add_items(state, items: dict) -> dict:
    cart = dict(state.get("cart", {}))
    for name, qty in items.items():
        if is_line(name):
            cart[name] = min(cart.get(name, 0) + int(qty), MAX_QUANTITY)
    total = _save_cart(state, cart)
    return {"status": "added", "items": items, "cart_total": total}


def order_usual(tool_context: ToolContext) -> dict:
    """Adds the guest's usual order for this time of day (for example their
    usual morning coffee) to the order. Use it when they ask for "the usual".

    Returns:
        A dict with a status, the items added and the order total, or
        status "no_usual" if they have no usual at this time of day yet.
    """
    state = tool_context.state
    if state.get("order_status") == "placed":
        return _closed()
    habits = _habits(tool_context)
    usual = habits["usual"]
    if not usual:
        other = {p: u for p, u in habits["usual_by_period"].items() if u}
        return {
            "status": "no_usual",
            "period": _period(state),
            "usual_at_other_times": {p: u["items"] for p, u in other.items()},
        }
    return {**_add_items(state, usual["items"]), "period": usual["period"]}


def reorder_last(tool_context: ToolContext) -> dict:
    """Adds everything from the guest's most recent past order to this order.
    Use it for "same as last time".

    Returns:
        A dict with a status, the items added and the order total.
    """
    state = tool_context.state
    if state.get("order_status") == "placed":
        return _closed()
    last = get_store().orders(tool_context.user_id, limit=1)
    if not last:
        return {"status": "none", "message": "No past orders for this guest."}
    return {**_add_items(state, last[0]["items"]), "from": last[0]["placed_at"][:10]}
