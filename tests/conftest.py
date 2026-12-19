"""Shared test setup. Every test runs on the offline model: no API key needed."""

import os
import sys
from pathlib import Path

import tempfile

os.environ["CAFE_MODEL_MODE"] = "offline"
os.environ["CAFE_WEATHER"] = "off"  # never call the weather API from tests
os.environ["CAFE_DB_PATH"] = os.path.join(tempfile.mkdtemp(prefix="cafe-test-"), "orders.db")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402


class FakeToolContext:
    """Just enough of ADK's ToolContext for calling tools directly."""

    user_id = "test-user"

    def __init__(self, **state):
        from cafe_agent.tools import DEFAULT_STATE

        self.state = {k: (v.copy() if isinstance(v, (dict, list)) else v) for k, v in DEFAULT_STATE.items()}
        self.state.update(state)


@pytest.fixture
def ctx():
    return FakeToolContext()
