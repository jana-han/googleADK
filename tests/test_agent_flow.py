"""End-to-end runs through the real ADK runner.

ScriptedLlm replaces the model with a fixed list of replies, so these tests
pin down the plumbing: agent transfer, tool execution, shared state and
{placeholder} injection. Everything except the model is real ADK.
"""

import asyncio
from datetime import datetime
from typing import Any

import pytest
from google.adk.models import BaseLlm, LlmResponse
from google.adk.runners import InMemoryRunner
from google.genai import types

from cafe_agent import agent as cafe
from cafe_agent.context import build_context, preset_weather

LUNCH_MILD = build_context(datetime(2026, 12, 19, 12, 30), preset_weather("mild"))

AGENTS = [cafe.root_agent, cafe.menu_agent, cafe.recommender_agent, cafe.checkout_agent]


class ScriptedLlm(BaseLlm):
    """Returns the next scripted part each time its agent calls the model."""

    model: str = "scripted"
    script: list[Any] = []
    instructions: list[str] = []

    async def generate_content_async(self, llm_request, stream=False):
        self.instructions.append(str(llm_request.config.system_instruction))
        yield LlmResponse(content=types.Content(role="model", parts=[self.script.pop(0)]))


def call(tool: str, /, **args) -> types.Part:
    return types.Part.from_function_call(name=tool, args=args)


def say(text: str) -> types.Part:
    return types.Part(text=text)


@pytest.fixture(autouse=True)
def restore_models():
    originals = [(a, a.model) for a in AGENTS]
    yield
    for agent, model in originals:
        agent.model = model


async def run(
    messages: list[str], user_id: str = "u1", context: dict = LUNCH_MILD
) -> tuple[dict, list[tuple[str, str]]]:
    """Runs a conversation at a fixed time and weather, so results don't
    depend on when the tests run."""
    runner = InMemoryRunner(agent=cafe.root_agent, app_name="test_app")
    session = await runner.session_service.create_session(
        app_name="test_app", user_id=user_id, state={"context": context}
    )
    replies = []
    for text in messages:
        msg = types.Content(role="user", parts=[types.Part(text=text)])
        async for event in runner.run_async(user_id=user_id, session_id=session.id, new_message=msg):
            for part in (event.content.parts if event.content else None) or []:
                if part.text:
                    replies.append((event.author, part.text))
    session = await runner.session_service.get_session(
        app_name="test_app", user_id=user_id, session_id=session.id
    )
    return dict(session.state), replies


def test_scripted_flow_through_all_four_agents():
    host = ScriptedLlm(script=[
        call("save_profile", name="Priya", taste="spicy"),
        call("transfer_to_agent", agent_name="menu_agent"),
    ])
    menu = ScriptedLlm(script=[
        call("describe_item", item="Spicy Chicken Burger"),
        call("add_item", item="Spicy Chicken Burger", quantity=1),
        call("transfer_to_agent", agent_name="recommender_agent"),
    ])
    rec = ScriptedLlm(script=[
        call("recommend", item=""),
        call("transfer_to_agent", agent_name="checkout_agent"),
    ])
    checkout = ScriptedLlm(script=[call("review_order"), say("Shall I place it?")])
    cafe.root_agent.model, cafe.menu_agent.model = host, menu
    cafe.recommender_agent.model, cafe.checkout_agent.model = rec, checkout

    state, replies = asyncio.run(run(["Hi, I'm Priya. A spicy burger please."], user_id="u-scripted"))

    assert state["name"] == "Priya" and state["taste"] == "spicy"
    assert state["viewed"] == ["Spicy Chicken Burger"]
    assert state["cart"] == {"Spicy Chicken Burger": 1}
    assert state["cart_total"] == 9.50
    assert state["suggested"][:2] == ["Peri-Peri Fries", "Mango Lassi"]
    assert state["order_status"] == "reviewing"
    assert replies[-1] == ("checkout_agent", "Shall I place it?")

    # {placeholders} in the instructions were filled from shared state
    assert "Guest: Priya" in checkout.instructions[0]
    assert "Guest taste preference: spicy" in rec.instructions[0]
    assert all(not m.script for m in (host, menu, rec, checkout))


def test_checkout_before_anything_else_does_not_crash():
    """Regression: required {placeholders} used to raise KeyError on an empty state."""
    cafe.root_agent.model = ScriptedLlm(script=[call("transfer_to_agent", agent_name="checkout_agent")])
    checkout = ScriptedLlm(script=[call("review_order"), say("Your order is empty.")])
    cafe.checkout_agent.model = checkout

    state, replies = asyncio.run(run(["Checkout"], user_id="u-empty"))

    assert replies[-1] == ("checkout_agent", "Your order is empty.")
    assert state["cart"] == {} and state["order_status"] == "open"
    assert "Guest: \n" in checkout.instructions[0]


def test_offline_model_takes_a_whole_order():
    state, replies = asyncio.run(run([
        "Hi, I'm Priya and I like spicy food. What do you have?",
        "Tell me about the halloumi wrap, then add it",
        "Add two peri peri fries and a cola",
        "What goes with it?",
        "remove the cola",
        "checkout",
        "confirm",
    ]))
    authors = [a for a, _ in replies]
    assert {"cafe_host", "menu_agent", "recommender_agent", "checkout_agent"} <= set(authors)
    assert state["name"] == "Priya" and state["taste"] == "spicy"
    assert state["cart"] == {"Jalapeño Halloumi Wrap": 1, "Peri-Peri Fries": 2}
    assert state["cart_total"] == 15.75
    assert state["viewed"] == ["Jalapeño Halloumi Wrap"]
    assert "Mango Lassi" in state["suggested"]
    assert state["order_status"] == "placed" and state["order_id"].startswith("CC-")
    assert replies[-1][0] == "checkout_agent" and state["order_id"] in replies[-1][1]
