"""Model configuration.

Each agent role can use its own model, so you can spend less on the simple
roles. Set ORDER_ASSISTANT_MODEL to change all of them, or
ORDER_ASSISTANT_<ROLE>_MODEL (ROOT, CATALOG, RECOMMENDER, SUMMARY) for one.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

# Load the agent's own .env so the values below are visible at import time,
# whichever entry point (adk web, adk eval, run_agent.py) imported the package.
# Variables already set in the environment win.
load_dotenv(Path(__file__).parent / ".env")

DEFAULT_MODEL = "gemini-2.5-flash"
CURRENCY = os.getenv("ORDER_ASSISTANT_CURRENCY", "$")  # symbol shown before prices in the web UI
ROLES = ("root", "catalog", "recommender", "summary")


def model_for(role: str) -> str:
    """Returns the model name for an agent role."""
    if role not in ROLES:
        raise ValueError(f"Unknown role {role!r}. Expected one of {ROLES}.")
    return (
        os.getenv(f"ORDER_ASSISTANT_{role.upper()}_MODEL")
        or os.getenv("ORDER_ASSISTANT_MODEL")
        or DEFAULT_MODEL
    )


def has_credentials() -> bool:
    """True when a Gemini API key or Vertex AI is configured."""
    uses_vertex = os.getenv("GOOGLE_GENAI_USE_VERTEXAI", "").upper() in {"1", "TRUE"}
    return uses_vertex or bool(os.getenv("GOOGLE_API_KEY"))
