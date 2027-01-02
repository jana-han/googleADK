"""Per-agent token usage, logged after every model call.

Use these logs to see which agent costs the most and to choose cheaper models
for the simple roles (see config.py).
"""

import logging

from google.adk.agents.context import Context
from google.adk.models.llm_response import LlmResponse

logger = logging.getLogger(__name__)


def log_model_usage(callback_context: Context, llm_response: LlmResponse) -> LlmResponse | None:
    """Logs prompt, output and total tokens for the agent that just ran."""
    usage = llm_response.usage_metadata
    if usage is not None:
        logger.info(
            "model_usage agent=%s prompt_tokens=%s output_tokens=%s total_tokens=%s",
            callback_context.agent_name,
            usage.prompt_token_count,
            usage.candidates_token_count,
            usage.total_token_count,
        )
    return None
