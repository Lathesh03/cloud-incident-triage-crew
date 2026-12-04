"""Live LiteLLM-backed model, and the offline stand-in used by --mock."""

from __future__ import annotations

import json
import os
from typing import Any

from crewai.llms.base_llm import BaseLLM
from pydantic import Field, PrivateAttr

from triage_crew.incident import Incident
from triage_crew.log_parser import LogStats, format_digest
from triage_crew.mock_sections import build_sections

DEFAULT_MODEL = "openai/gpt-4o-mini"

# Provider prefix on a LiteLLM model string -> the env var this demo expects.
_KEY_ENV = {
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "google": "GEMINI_API_KEY",
    "groq": "GROQ_API_KEY",
    "mistral": "MISTRAL_API_KEY",
    "bedrock": "AWS_ACCESS_KEY_ID",
}

# Local servers. No key is required for the CLI's preflight.
_NO_KEY = {"ollama", "ollama_chat", "hosted_vllm"}


def selected_model(override: str | None = None) -> str:
    return override or os.getenv("MODEL") or DEFAULT_MODEL


def missing_api_key(model: str) -> str | None:
    """Return the env var a live run still needs, or None if this model can be tried."""
    prefix = model.split("/", 1)[0] if "/" in model else "openai"
    if prefix in _NO_KEY:
        return None
    env_name = _KEY_ENV.get(prefix)
    if env_name is None:
        return None
    if os.getenv(env_name):
        return None
    return env_name


def build_live_llm(model: str):
    """Construct CrewAI's LLM. Imported lazily so --mock never builds it."""
    from crewai import LLM

    kwargs: dict[str, Any] = {
        "temperature": float(os.getenv("MODEL_TEMPERATURE", "0.2")),
    }
    base_url = os.getenv("OPENAI_API_BASE") or os.getenv("OPENAI_BASE_URL")
    if base_url:
        kwargs["base_url"] = base_url
    prefix = model.split("/", 1)[0] if "/" in model else "openai"
    if prefix == "openai" and os.getenv("OPENAI_API_KEY"):
        kwargs["api_key"] = os.getenv("OPENAI_API_KEY")
    return LLM(model=model, **kwargs)


class ScriptedLLM(BaseLLM):
    """Returns prepared section text and, once, a log_parser tool call.

    CrewAI still runs Agents, Tasks, and Crew. This class only replaces the
    provider call. supports_function_calling is false, so the log analyst's
    tool call goes through CrewAI's text tool format, which does not need a
    second model to parse the arguments.
    """

    sections: dict[str, str] = Field(default_factory=dict)
    logs_text: str = ""
    context_window_size: int | None = 200_000
    _calls: dict[str, int] = PrivateAttr(default_factory=dict)

    def supports_function_calling(self) -> bool:
        return False

    def get_input_tokens_count(
        self,
        messages: str | list[Any],
        tools: list[dict[str, Any]] | None = None,
        response_model: type[Any] | None = None,
    ) -> int:
        if isinstance(messages, str):
            return max(1, len(messages) // 4)
        total = 0
        for message in messages:
            content = message.get("content", "") if isinstance(message, dict) else str(message)
            total += len(content)
        return max(1, total // 4)

    def call(
        self,
        messages: str | list[Any],
        tools: list[dict[str, Any]] | None = None,
        callbacks: list[Any] | None = None,
        available_functions: dict[str, Any] | None = None,
        from_task: Any | None = None,
        from_agent: Any | None = None,
        response_model: type[Any] | None = None,
    ) -> str:
        task_name = getattr(from_task, "name", None) or _task_name_from_messages(messages)
        seen = self._calls.get(task_name, 0)
        self._calls[task_name] = seen + 1

        # First turn of the log analyst: exercise the real tool inside the crew.
        if task_name == "log_analysis" and seen == 0 and self.logs_text:
            payload = json.dumps({"logs": self.logs_text})
            return (
                "Thought: I will count the lines with log_parser before writing the timeline.\n"
                "Action: log_parser\n"
                f"Action Input: {payload}"
            )

        body = self.sections.get(task_name)
        if not body:
            body = (
                "No scripted section was prepared for this step. "
                "The incident brief is the source of truth."
            )
        return f"Final Answer:\n{body}"


def scripted_llm(incident: Incident, stats: LogStats) -> ScriptedLLM:
    return ScriptedLLM(
        model="mock/incident-triage",
        sections=build_sections(incident, stats),
        logs_text=incident.logs_json(),
    )


def _task_name_from_messages(messages: str | list[Any]) -> str:
    text = messages if isinstance(messages, str) else "\n".join(
        str(message.get("content", "")) if isinstance(message, dict) else str(message)
        for message in messages
    )
    # The task descriptions carry "Task key: <name>". The latest one is the
    # task currently being answered when context from earlier tasks is included.
    name = ""
    marker = "Task key:"
    for line in text.splitlines():
        if marker in line:
            name = line.split(marker, 1)[1].strip().strip(".")
    return name or "unknown"


def digest_for(stats: LogStats) -> str:
    return format_digest(stats)
