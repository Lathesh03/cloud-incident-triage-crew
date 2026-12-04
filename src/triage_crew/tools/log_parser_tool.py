"""CrewAI tool: count errors and list timestamps from a log excerpt."""

from __future__ import annotations

from typing import Any

from crewai.tools import BaseTool
from pydantic import BaseModel, Field

from triage_crew.log_parser import format_digest, parse_logs

# Tests read this. It is not a cache: the tool refuses to cache, because a
# second incident in the same process must not reuse the first parse.
TOOL_RUNS: list[str] = []


def _do_not_cache(_args: Any = None, _result: Any = None) -> bool:
    return False


class LogParserInput(BaseModel):
    """Input schema for log_parser."""

    logs: str = Field(
        ...,
        description=(
            "Incident logs as a JSON array of objects with timestamp, level, "
            "source, and message, or as lines of 'timestamp LEVEL source message'."
        ),
    )


class LogParserTool(BaseTool):
    name: str = "log_parser"
    description: str = (
        "Parse incident logs that were passed in as text. Returns error and "
        "warning counts, the repeated messages, and a timestamped timeline. "
        "It does not call AWS and it does not read files. Pass the log text."
    )
    args_schema: type[BaseModel] = LogParserInput
    cache_function: Any = _do_not_cache

    def _run(self, logs: str) -> str:
        TOOL_RUNS.append(logs[:80])
        return format_digest(parse_logs(logs))
