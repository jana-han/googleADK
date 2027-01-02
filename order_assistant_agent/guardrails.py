"""Guardrails that run in code, before a tool executes.

A prompt can ask the model to behave, but it cannot enforce anything. This
callback is the enforcement point for tool arguments. Business rules, such as
the cart size limit, live in the tools themselves.
"""

import logging
from typing import Any

from google.adk.tools.base_tool import BaseTool
from google.adk.tools.tool_context import ToolContext

logger = logging.getLogger(__name__)

MAX_TEXT_LENGTH = 80


def _reject(tool_name: str, arg: str, reason: str) -> dict[str, Any]:
    logger.warning("tool_call_rejected tool=%s arg=%s reason=%s", tool_name, arg, reason)
    return {
        "status": "rejected",
        "message": f"Argument '{arg}' was rejected: {reason}.",
    }


def enforce_input_hygiene(
    tool: BaseTool, args: dict[str, Any], tool_context: ToolContext
) -> dict[str, Any] | None:
    """Rejects oversized or control-character arguments and logs every call.

    Returning a dict skips the tool and gives the dict to the model as the
    tool result. Returning None lets the call go ahead. Only argument names
    are logged, never values, because values can hold personal data.
    """
    for arg, value in args.items():
        if not isinstance(value, str):
            continue
        if len(value) > MAX_TEXT_LENGTH:
            return _reject(tool.name, arg, f"longer than {MAX_TEXT_LENGTH} characters")
        if any(ord(char) < 32 for char in value):
            return _reject(tool.name, arg, "contains control characters")
    logger.info(
        "tool_call agent=%s tool=%s args=%s", tool_context.agent_name, tool.name, sorted(args)
    )
    return None
