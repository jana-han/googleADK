"""Offline checks on the eval set, so it cannot drift away from the code.

These tests do not call a model. They check that the eval set is valid, that it
only names tools and state keys that exist, and that replaying its expected
tool calls through the real tools produces the session state it expects. The
eval set itself is run against Gemini with `adk eval` (see the README).
"""

import inspect
from pathlib import Path
from typing import Any

from google.adk.evaluation.eval_config import EvalConfig
from google.adk.evaluation.eval_metrics import ToolTrajectoryCriterion
from google.adk.evaluation.eval_set import EvalSet

from order_assistant_agent import state as keys
from order_assistant_agent.agent import (
    CATALOG_INSTRUCTION,
    RECOMMENDER_INSTRUCTION,
    ROOT_INSTRUCTION,
    SUMMARY_INSTRUCTION,
    root_agent,
)
from tests.test_tools import ctx, state_of

EVALS = Path(__file__).parent.parent / "evals"
STATE_KEYS = {v for k, v in vars(keys).items() if k.isupper()}


def load_evalset() -> EvalSet:
    return EvalSet.model_validate_json((EVALS / "order_assistant.evalset.json").read_text())


def tool_functions() -> dict[str, Any]:
    agents: list[Any] = [root_agent, *root_agent.sub_agents]
    return {t.__name__: t for a in agents for t in getattr(a, "tools", [])}


def test_evalset_has_unique_cases() -> None:
    ids = [c.eval_id for c in load_evalset().eval_cases]
    assert len(ids) == len(set(ids)) >= 4


def test_evalset_only_names_real_tools_and_arguments() -> None:
    tools = tool_functions()
    for case in load_evalset().eval_cases:
        for invocation in case.conversation or []:
            for use in invocation.intermediate_data.tool_uses:  # type: ignore[union-attr]
                if use.name == "transfer_to_agent":
                    assert (use.args or {})["agent_name"] in {a.name for a in root_agent.sub_agents}
                    continue
                assert use.name in tools, f"{case.eval_id}: unknown tool {use.name}"
                accepted = set(inspect.signature(tools[use.name or ""]).parameters)
                assert set(use.args or {}) <= accepted, f"{case.eval_id}: bad args for {use.name}"


def test_evalset_expected_state_uses_real_keys() -> None:
    for case in load_evalset().eval_cases:
        assert set(case.final_session_state or {}) <= STATE_KEYS, case.eval_id


def test_replaying_expected_tool_calls_produces_the_expected_state() -> None:
    tools = tool_functions()
    for case in load_evalset().eval_cases:
        context = ctx()
        for invocation in case.conversation or []:
            for use in invocation.intermediate_data.tool_uses:  # type: ignore[union-attr]
                if use.name == "transfer_to_agent":
                    continue
                tools[use.name or ""](**(use.args or {}), tool_context=context)
        expected = case.final_session_state or {}
        actual = state_of(context)
        assert {k: actual.get(k) for k in expected} == expected, case.eval_id


def test_eval_config_asks_for_in_order_tool_matching() -> None:
    config = EvalConfig.model_validate_json((EVALS / "test_config.json").read_text())
    criterion = ToolTrajectoryCriterion.model_validate(
        config.criteria["tool_trajectory_avg_score"].model_dump()  # type: ignore[union-attr]
    )
    assert criterion.threshold == 1.0
    assert criterion.match_type == ToolTrajectoryCriterion.MatchType.IN_ORDER


def test_instructions_name_the_agents_to_hand_off_to() -> None:
    """A scripted model ignores prompts, so this only guards the wording. The
    `change_order_after_summary` eval checks real behaviour."""
    assert "catalog_agent" in SUMMARY_INSTRUCTION
    assert "order_summary_agent" in CATALOG_INSTRUCTION
    assert "recommender_agent" in CATALOG_INSTRUCTION
    assert "catalog_agent" in RECOMMENDER_INSTRUCTION
    for name in ("catalog_agent", "recommender_agent", "order_summary_agent"):
        assert name in ROOT_INSTRUCTION
