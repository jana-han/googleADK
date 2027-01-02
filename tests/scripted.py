"""A scripted stand-in for Gemini, so tests need no API key.

ScriptedLlm returns the next prepared part each time its agent calls the model.
Everything else in a test run is real ADK: the runner, agent transfer, tool
execution, session state and {placeholder} injection.
"""

from typing import Any

from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_response import LlmResponse
from google.adk.runners import InMemoryRunner
from google.genai import types
from pydantic import Field

from order_assistant_agent.agent import build_root_agent


class ScriptedLlm(BaseLlm):
    model: str = "scripted"
    script: list[Any] = Field(default_factory=list)
    instructions: list[str] = Field(default_factory=list)

    async def generate_content_async(self, llm_request, stream=False):
        self.instructions.append(str(llm_request.config.system_instruction))
        if not self.script:
            raise AssertionError("The scripted model was called more often than scripted.")
        part = self.script.pop(0)
        yield LlmResponse(content=types.Content(role="model", parts=[part]))


def call(tool: str, /, **args: Any) -> types.Part:
    return types.Part.from_function_call(name=tool, args=args)


def say(text: str) -> types.Part:
    return types.Part(text=text)


class Scripts:
    """One ScriptedLlm per role, plus a root agent wired to them."""

    def __init__(self, **steps: list[Any]) -> None:
        self.models = {
            role: ScriptedLlm(script=list(steps.get(role, [])))
            for role in ("root", "catalog", "recommender", "summary")
        }
        self.root = build_root_agent(self.models)

    def unused_steps(self) -> dict[str, list[Any]]:
        return {role: m.script for role, m in self.models.items() if m.script}


async def converse(root: Any, messages: list[str]) -> tuple[dict[str, Any], list[tuple[str, str]]]:
    """Sends each message in turn. Returns the final state and (author, text) replies."""
    runner = InMemoryRunner(agent=root, app_name="test_app")
    session = await runner.session_service.create_session(app_name="test_app", user_id="u1")
    replies: list[tuple[str, str]] = []
    for text in messages:
        message = types.Content(role="user", parts=[types.Part(text=text)])
        async for event in runner.run_async(
            user_id="u1", session_id=session.id, new_message=message
        ):
            if event.content and event.content.parts:
                replies.extend((event.author, p.text) for p in event.content.parts if p.text)
    final = await runner.session_service.get_session(
        app_name="test_app", user_id="u1", session_id=session.id
    )
    assert final is not None
    return dict(final.state), replies
