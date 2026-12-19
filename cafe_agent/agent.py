"""Corner Café: a multi-agent waiter built with Google ADK.

The guest scans the QR code on their table (or opens a link) and is served
the way a good waiter would:

    1. welcome and greeting (time of day, weather, name, table)
    2. "How are you feeling today?" (mood)
    3. personalised suggestions: mood, past orders, taste, time and weather
    4. the guest orders; the waiter offers an upgrade with its price
    5. the order is read back, confirmed and placed
    6. the order goes to the kitchen, which prepares it (see kitchen.py)

    cafe_host (root)          get_guest_context, save_profile, set_mood,
    │                         get_past_orders
    ├── menu_agent            show_menu, describe_item, add_item, upgrade_item,
    │                         remove_item, order_usual, reorder_last
    ├── recommender_agent     recommend (mood, time, weather and history aware)
    └── checkout_agent        review_order, place_order (sends it to the
                              kitchen and saves it to history), order_status

All four share one session state. ADK looks for the variable `root_agent`.
"""

import os

from google.adk.agents import LlmAgent

from .tools import (
    add_item,
    describe_item,
    get_guest_context,
    get_past_orders,
    order_status,
    order_usual,
    reorder_last,
    init_state,
    place_order,
    recommend,
    remove_item,
    review_order,
    save_profile,
    set_mood,
    show_menu,
    upgrade_item,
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
    "You are a waiter at Corner Café: friendly, attentive, never pushy. Be "
    "warm and brief: two or three short sentences, "
    "or a short list. Prices are in US dollars. Only mention items that a tool "
    "returned; never invent items, prices or discounts. If the guest asks for "
    "something another specialist handles, transfer to that agent straight away "
    "without asking. Specialists: menu_agent (menu, item questions, adding and "
    "removing items, upgrades, the guest's usual, same as last time), "
    "recommender_agent (what to have, what goes well, suggestions for their "
    "mood), checkout_agent (reviewing and placing the order, and where the "
    "order is in the kitchen).\n"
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
        "- When add_item returns upgrades, offer the first one like a waiter, "
        "with its price: \"Would you like to make it a meal with fries and a cola "
        "for $4.00 more?\" Offer one upgrade per item, only ones the tool "
        "returned, and never push twice. If they accept, call upgrade_item.\n"
        "- For \"the usual\" call order_usual; for \"same as last time\" call "
        "reorder_last. If there is no usual at this time of day, say so and "
        "mention what they usually have at other times.\n"
        "- After changing the order, say what changed and the new total. "
        "Unless you are offering an upgrade, ask if they would like anything "
        "else or are ready to order.\n"
        "Current order: {cart?}  Total: {cart_total?}"
    ),
    tools=[show_menu, describe_item, add_item, upgrade_item, remove_item, order_usual, reorder_last],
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
        "You make personalised suggestions. Always call recommend (pass the "
        "item if the guest asked what goes with a specific one, otherwise an "
        "empty string), then present each suggestion with its price and its "
        "reason in a few words (the reasons already cover their mood, the "
        "weather, the time of day and their past orders). Never suggest anything "
        "recommend did not return, and never add anything yourself: you only "
        "recommend. If the guest picks one, transfer to menu_agent to add it.\n"
        "Guest taste preference: {taste?}  Mood today: {mood?}"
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
        "3. Only when they clearly confirm, call place_order. Tell them it has "
        "gone to the kitchen, with the order id and the wait time.\n"
        "When they ask where their order is, call order_status and tell them "
        "what the kitchen is doing (received, preparing, ready or served).\n"
        "If the order is empty, say so and transfer to menu_agent.\n\n"
        "Guest: {name?}\n"
        "Order status: {order_status?}"
    ),
    tools=[review_order, place_order, order_status],
)

root_agent = LlmAgent(
    name="cafe_host",
    model=_model("cafe_host"),
    description="Front of house for Corner Café: greets guests and routes requests.",
    instruction=(
        f"{SHARED_RULES}\n\n"
        "You are the host who welcomes the guest to their table.\n"
        "- On the guest's first message, call get_guest_context. Greet them for "
        "the time of day, mention their table if there is one and the weather "
        "in a few words. Welcome a returning guest back by name and you may "
        "mention their usual order at this time of day. Then ask how they are "
        "feeling today, offering a few moods: something light, really hungry, "
        "comfort food, a treat, something spicy, healthy, or a pick-me-up. If "
        "they are new, also ask their name.\n"
        "- When they share a name or taste, call save_profile.\n"
        "- When they say how they feel or what they are in the mood for, call "
        "set_mood, then transfer to recommender_agent for personalised "
        "suggestions.\n"
        "- When they ask what they ordered before, call get_past_orders.\n"
        "- For anything else, transfer to the right specialist. Never add items "
        "or suggest items yourself.\n"
        "Guest name so far: {name?}  Mood today: {mood?}"
    ),
    tools=[get_guest_context, save_profile, set_mood, get_past_orders],
    sub_agents=[menu_agent, recommender_agent, checkout_agent],
    before_agent_callback=init_state,
)
