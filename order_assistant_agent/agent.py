"""Order assistant built with Google ADK.

Four agents share one session state:

    order_assistant (root)
    ├── catalog_agent          show_menu, record_view, add_item, remove_item
    ├── recommender_agent      recommend
    └── order_summary_agent    no tools; reads state through {placeholders}

ADK looks for the module-level `root_agent` at the bottom of this file. Use
build_root_agent() when you need a fresh tree, for example in tests, because an
agent can only have one parent.
"""

from collections.abc import Mapping

from google.adk.agents import LlmAgent
from google.adk.models.base_llm import BaseLlm

from .config import model_for
from .guardrails import enforce_input_hygiene
from .observability import log_model_usage
from .tools import add_item, recommend, record_view, remove_item, save_profile, show_menu

ModelSpec = str | BaseLlm

ROOT_INSTRUCTION = (
    "You are the front door for an ordering assistant. Greet the user, ask for their "
    "name and an optional taste preference such as spicy or vegetarian, then call "
    "save_profile. After that, hand off: catalog_agent for the menu and for adding or "
    "removing items, recommender_agent for suggestions, order_summary_agent when the "
    "user is finished. Never suggest items yourself."
)

CATALOG_INSTRUCTION = (
    "You manage the menu and the order. Call show_menu before describing items and only "
    "use item names it returned. When the user asks about an item, call record_view. "
    "When they choose an item, call add_item. When they drop one, call remove_item. "
    "Quantity defaults to 1. If a tool returns not_found, offer the menu names it "
    "returned. If the user asks for suggestions, hand off to recommender_agent. If they "
    "are finished, hand off to order_summary_agent."
)

RECOMMENDER_INSTRUCTION = (
    "Call recommend and present each suggestion with its reason. Do not invent items "
    "or reasons. If the status is empty_cart, hand off to catalog_agent so the user can "
    "add something first. If the user wants a suggested item, hand off to catalog_agent "
    "to add it. If they are finished, hand off to order_summary_agent."
)

# {name?}, {taste?} and so on are optional placeholders. Without the question mark,
# a key that is not in session state yet raises a KeyError and the agent fails.
SUMMARY_INSTRUCTION = (
    "Write a short order summary for the customer using only these values.\n"
    "Name: {name?}\n"
    "Taste preference: {taste?}\n"
    "Items (name: quantity): {cart?}\n"
    "Total: {total?}\n"
    "Suggested but not added: {suggested?}\n"
    "Do not calculate or change the total. If the order is empty, say so. "
    "If the user wants to change the order, hand off to catalog_agent."
)


def build_catalog_agent(model: ModelSpec | None = None) -> LlmAgent:
    return LlmAgent(
        name="catalog_agent",
        model=model or model_for("catalog"),
        description=(
            "Shows the menu, records items the user looks at, and adds or removes "
            "items in the order."
        ),
        instruction=CATALOG_INSTRUCTION,
        tools=[show_menu, record_view, add_item, remove_item],
        before_tool_callback=enforce_input_hygiene,
        after_model_callback=log_model_usage,
    )


def build_recommender_agent(model: ModelSpec | None = None) -> LlmAgent:
    return LlmAgent(
        name="recommender_agent",
        model=model or model_for("recommender"),
        description="Suggests add-ons once the user has at least one item in the order.",
        instruction=RECOMMENDER_INSTRUCTION,
        tools=[recommend],
        before_tool_callback=enforce_input_hygiene,
        after_model_callback=log_model_usage,
    )


def build_order_summary_agent(model: ModelSpec | None = None) -> LlmAgent:
    # No tools on purpose: it can read the order but cannot change it.
    return LlmAgent(
        name="order_summary_agent",
        model=model or model_for("summary"),
        description="Writes the final order summary once the user is done choosing.",
        instruction=SUMMARY_INSTRUCTION,
        after_model_callback=log_model_usage,
    )


def build_root_agent(models: Mapping[str, ModelSpec] | None = None) -> LlmAgent:
    """Builds the full agent tree.

    Args:
        models: Optional model per role ("root", "catalog", "recommender",
            "summary"). A role that is missing uses the configured default.
    """
    chosen = models or {}
    return LlmAgent(
        name="order_assistant",
        model=chosen.get("root") or model_for("root"),
        description="Front door for an ordering assistant.",
        instruction=ROOT_INSTRUCTION,
        tools=[save_profile],
        sub_agents=[
            build_catalog_agent(chosen.get("catalog")),
            build_recommender_agent(chosen.get("recommender")),
            build_order_summary_agent(chosen.get("summary")),
        ],
        before_tool_callback=enforce_input_hygiene,
        after_model_callback=log_model_usage,
    )


root_agent = build_root_agent()
