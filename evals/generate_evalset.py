"""Generates evals/order_assistant.evalset.json with ADK's own eval classes.

Run from the repository root after changing the cases:

    python evals/generate_evalset.py

Each case is a short conversation. `tool_uses` lists the tool calls that matter
for that turn (the metric allows extra calls in between, in order), and
`final_session_state` is what the tools must have written to session state.
State is checked for the keys listed, so it tests the side effects of the
tools and not the wording of the model's replies.
"""

from pathlib import Path
from typing import Any

from google.adk.evaluation.eval_case import EvalCase, IntermediateData, Invocation, SessionInput
from google.adk.evaluation.eval_set import EvalSet
from google.genai import types

APP_NAME = "order_assistant_agent"
OUTPUT = Path(__file__).parent / "order_assistant.evalset.json"


def turn(invocation_id: str, user_text: str, *tool_calls: tuple[str, dict[str, Any]]) -> Invocation:
    return Invocation(
        invocation_id=invocation_id,
        user_content=types.Content(role="user", parts=[types.Part(text=user_text)]),
        intermediate_data=IntermediateData(
            tool_uses=[types.FunctionCall(name=name, args=args) for name, args in tool_calls]
        ),
    )


def case(eval_id: str, turns: list[Invocation], final_state: dict[str, Any]) -> EvalCase:
    return EvalCase(
        eval_id=eval_id,
        conversation=turns,
        session_input=SessionInput(app_name=APP_NAME, user_id="eval_user", state={}),
        final_session_state=final_state,
    )


CASES = [
    case(
        "profile_with_taste",
        [
            turn(
                "t1",
                "Hi, I'm Priya and I like spicy food.",
                ("save_profile", {"name": "Priya", "taste": "spicy"}),
            )
        ],
        {"name": "Priya", "taste": "spicy"},
    ),
    case(
        "order_with_quantity",
        [
            turn("t1", "Hi, I'm Sam. No taste preference.", ("save_profile", {"name": "Sam"})),
            turn(
                "t2",
                "Add two Veggie Wraps please.",
                ("add_item", {"item": "Veggie Wrap", "quantity": 2}),
            ),
        ],
        {"cart": {"Veggie Wrap": 2}, "total": "16.00"},
    ),
    case(
        "suggestions_use_order_and_taste",
        [
            turn(
                "t1",
                "Hi, I'm Lee. I like spicy food.",
                ("save_profile", {"name": "Lee", "taste": "spicy"}),
            ),
            turn(
                "t2", "Add a Spicy Chicken Burger.", ("add_item", {"item": "Spicy Chicken Burger"})
            ),
            turn("t3", "What goes well with it?", ("recommend", {})),
        ],
        {
            "cart": {"Spicy Chicken Burger": 1},
            "suggested": ["Cola", "Fries", "Hot Wings"],
        },
    ),
    case(
        "change_order_after_summary",
        [
            turn("t1", "Hi, I'm Kim.", ("save_profile", {"name": "Kim"})),
            turn("t2", "Add one Fries.", ("add_item", {"item": "Fries"})),
            turn("t3", "That's all. Please summarise my order."),
            turn(
                "t4",
                "Actually, add a Cola too.",
                ("transfer_to_agent", {"agent_name": "catalog_agent"}),
                ("add_item", {"item": "Cola"}),
            ),
        ],
        {"cart": {"Fries": 1, "Cola": 1}, "total": "5.50"},
    ),
]


def main() -> None:
    eval_set = EvalSet(
        eval_set_id="order_assistant",
        name="Order assistant",
        description="Tool use and session state for the four-agent order assistant.",
        eval_cases=CASES,
    )
    OUTPUT.write_text(eval_set.model_dump_json(indent=2, exclude_none=True, by_alias=True) + "\n")
    print(f"Wrote {len(CASES)} cases to {OUTPUT}")


if __name__ == "__main__":
    main()
