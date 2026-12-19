"""Corner Café: a multi-agent ordering assistant built with Google ADK.

    cafe_host (root)          get_guest_context, save_profile, get_past_orders
    ├── menu_agent            show_menu, describe_item, add_item, remove_item,
    │                         order_usual, reorder_last
    ├── recommender_agent     recommend (time, weather and history aware)
    └── checkout_agent        review_order, place_order (saves to history)

All four share one session state. ADK looks for the variable `root_agent`.
"""

import os

from google.adk.agents import LlmAgent

from .tools import (
    add_item,
    describe_item,
    get_guest_context,
    get_past_orders,
    order_usual,
    reorder_last,
    init_state,
    place_order,
    recommend,
    remove_item,
    review_order,
    save_profile,
    show_menu,
)

GEMINI_MODEL = os.getenv("CAFE_GEMINI_MODEL", "gemini-2.5-flash")


def has_gemini_credentials() -> bool:
    if os.getenv("GOOGLE_GENAI_USE_VERTEXAI", "").lower() in ("1", "true"):
        return True
    key = os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY") or ""
    return bool(key) and key != "your-key-here"


def model_mode() -> str:
    """'gemini' or 'offline'. CAFE_MODEL_MODE forces one; otherwise Gemini is
    used whenever credentials are present."""
    forced = os.getenv("CAFE_MODEL_MODE", "").lower()
    if forced in ("gemini", "offline"):
        return forced
    return "gemini" if has_gemini_credentials() else "offline"


def _model(agent_name: str):
    if model_mode() == "gemini":
        return GEMINI_MODEL
    from .offline_model import OfflineCafeModel

    return OfflineCafeModel(agent_name=agent_name)


SHARED_RULES = (
    "You work at Corner Café. Be warm and brief: two or three short sentences, "
    "or a short list. Prices are in US dollars. Only mention items that a tool "
    "returned; never invent items, prices or discounts. If the guest asks for "
    "something another specialist handles, transfer to that agent straight away "
    "without asking. Specialists: menu_agent (menu, item questions, adding and "
    "removing items, the guest's usual, same as last time), recommender_agent "
    "(what goes well, what to have, suggestions), checkout_agent (reviewing and "
    "placing the order).\n"
    "Right now: {context?}"
)

menu_agent = LlmAgent(
    name="menu_agent",
    model=_model("menu_agent"),
    description=(
        "Shows the menu, answers questions about items, and adds items to or "
        "removes items from the order."
    ),
    instruction=(
        f"{SHARED_RULES}\n\n"
        "You handle the menu and the order lines.\n"
        "- To list items call show_menu (category may be empty).\n"
        "- When the guest asks about an item call describe_item.\n"
        "- When they choose items call add_item once per item, with the "
        "quantity they said (default 1). To take something off call remove_item.\n"
        "- For \"the usual\" call order_usual; for \"same as last time\" call "
        "reorder_last. If there is no usual at this time of day, say so and "
        "mention what they usually have at other times.\n"
        "- After changing the order, say what changed and the new total, then "
        "offer suggestions or checkout.\n"
        "Current order: {cart?}  Total: {cart_total?}"
    ),
    tools=[show_menu, describe_item, add_item, remove_item, order_usual, reorder_last],
)

recommender_agent = LlmAgent(
    name="recommender_agent",
    model=_model("recommender_agent"),
    description=(
        "Suggests what to have, based on the time of day, the weather, the "
        "guest's usual orders and what is already in the order."
    ),
    instruction=(
        f"{SHARED_RULES}\n\n"
        "You make suggestions. Always call recommend (pass the item if the guest "
        "asked what goes with a specific one, otherwise an empty string), then present each "
        "suggestion with its price and its reason in a few words (the reasons "
        "already cover the weather, the time of day and the guest's habits). Never suggest "
        "anything recommend did not return. If the guest wants one, transfer to "
        "menu_agent to add it.\n"
        "Guest taste preference: {taste?}"
    ),
    tools=[recommend],
)

# The checkout agent reads the profile and order straight from state through
# {placeholders}. The `?` makes each one optional, so the agent still runs if a
# key is missing.
checkout_agent = LlmAgent(
    name="checkout_agent",
    model=_model("checkout_agent"),
    description="Reviews the order with the guest and places it once they confirm.",
    instruction=(
        f"{SHARED_RULES}\n\n"
        "You close the order.\n"
        "1. Call review_order and read the order back as a short list with the total.\n"
        "2. Ask the guest to confirm.\n"
        "3. Only when they clearly confirm, call place_order and give them the "
        "order id and the wait time.\n"
        "If the order is empty, say so and transfer to menu_agent.\n\n"
        "Guest: {name?}\n"
        "Order status: {order_status?}"
    ),
    tools=[review_order, place_order],
)

root_agent = LlmAgent(
    name="cafe_host",
    model=_model("cafe_host"),
    description="Front of house for Corner Café: greets guests and routes requests.",
    instruction=(
        f"{SHARED_RULES}\n\n"
        "You are the host.\n"
        "- On the guest's first message, call get_guest_context. Greet them for "
        "the time of day and mention the weather in a few words. If they are "
        "returning, welcome them back by name, and if they have a usual order "
        "at this time of day, name it and ask if they want it. If they are new, "
        "ask for their name and any taste preference (for example spicy or "
        "vegetarian).\n"
        "- When they share a name or taste, call save_profile.\n"
        "- When they ask what they ordered before, call get_past_orders.\n"
        "- For anything else, transfer to the right specialist. Never add items "
        "or suggest items yourself.\n"
        "Guest name so far: {name?}"
    ),
    tools=[get_guest_context, save_profile, get_past_orders],
    sub_agents=[menu_agent, recommender_agent, checkout_agent],
    before_agent_callback=init_state,
)
