"""Count errors and build a timeline from incident logs.

The function is deterministic. The CrewAI tool is a thin wrapper around it,
so a test can check the counts without starting a crew.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

ERROR_LEVELS = {"ERROR", "FATAL", "CRITICAL", "SEVERE"}
WARNING_LEVELS = {"WARN", "WARNING"}
KNOWN_LEVELS = ERROR_LEVELS | WARNING_LEVELS | {"INFO", "DEBUG", "TRACE"}

_LINE = re.compile(
    r"^(?P<timestamp>\S+)\s+(?P<level>[A-Za-z]+)\s+(?P<rest>.*)$"
)


@dataclass
class LogStats:
    line_count: int = 0
    error_count: int = 0
    warning_count: int = 0
    unparsed: int = 0
    first_timestamp: str | None = None
    last_timestamp: str | None = None
    by_level: dict[str, int] = field(default_factory=dict)
    by_source: dict[str, int] = field(default_factory=dict)
    top_messages: list[tuple[str, int]] = field(default_factory=list)
    message_counts: dict[str, int] = field(default_factory=dict)
    error_timeline: list[tuple[str, str, str, str]] = field(default_factory=list)


def parse_logs(logs: str | list[dict] | list[object]) -> LogStats:
    """Parse JSON log objects or 'timestamp LEVEL source message' lines."""
    records = _coerce_records(logs)
    stats = LogStats()
    message_counts: dict[str, int] = {}

    for record in records:
        if record is None:
            stats.unparsed += 1
            continue
        timestamp, level, source, message = record
        stats.line_count += 1
        normalized = level.upper()
        stats.by_level[normalized] = stats.by_level.get(normalized, 0) + 1
        stats.by_source[source] = stats.by_source.get(source, 0) + 1
        if stats.first_timestamp is None or timestamp < stats.first_timestamp:
            stats.first_timestamp = timestamp
        if stats.last_timestamp is None or timestamp > stats.last_timestamp:
            stats.last_timestamp = timestamp
        if normalized in ERROR_LEVELS:
            stats.error_count += 1
        elif normalized in WARNING_LEVELS:
            stats.warning_count += 1
        key = " ".join(message.split())
        message_counts[key] = message_counts.get(key, 0) + 1
        if normalized in ERROR_LEVELS or normalized in WARNING_LEVELS:
            stats.error_timeline.append((timestamp, normalized, source, key))

    stats.message_counts = message_counts
    stats.top_messages = sorted(
        message_counts.items(),
        key=lambda item: (-item[1], item[0]),
    )[:5]
    stats.error_timeline.sort(key=lambda item: item[0])
    return stats


def format_digest(stats: LogStats) -> str:
    if stats.line_count == 0:
        return (
            f"lines: 0\nerrors: 0\nwarnings: 0\nunparsed: {stats.unparsed}\n"
            "No log lines to parse."
        )
    levels = ", ".join(f"{name}={count}" for name, count in sorted(stats.by_level.items()))
    sources = ", ".join(
        f"{name}={count}"
        for name, count in sorted(stats.by_source.items(), key=lambda item: (-item[1], item[0]))
    )
    top = "\n".join(f"- {count}x {message}" for message, count in stats.top_messages) or "- (none)"
    shown = stats.error_timeline[:12]
    timeline = "\n".join(
        f"- {timestamp} {level} {source} {message}"
        for timestamp, level, source, message in shown
    ) or "- (none)"
    if len(stats.error_timeline) > len(shown):
        timeline += f"\n- ... {len(stats.error_timeline) - len(shown)} more error or warning lines"
    return "\n".join(
        [
            f"lines: {stats.line_count}",
            f"errors: {stats.error_count}",
            f"warnings: {stats.warning_count}",
            f"unparsed: {stats.unparsed}",
            f"first: {stats.first_timestamp}",
            f"last: {stats.last_timestamp}",
            f"by_level: {levels}",
            f"by_source: {sources}",
            "top_messages:",
            top,
            "timeline:",
            timeline,
        ]
    )


def message_count(stats: LogStats, needle: str) -> int:
    """Count lines whose message contains needle. Case-sensitive, across every line."""
    return sum(count for message, count in stats.message_counts.items() if needle in message)


def _coerce_records(logs: str | list[dict] | list[object]) -> list[tuple[str, str, str, str] | None]:
    if isinstance(logs, str):
        text = logs.strip()
        if not text:
            return []
        if text[0] in "[{":
            try:
                parsed = json.loads(text)
            except json.JSONDecodeError:
                parsed = None
            if isinstance(parsed, dict):
                return [_record_from_mapping(parsed)]
            if isinstance(parsed, list):
                return [_record_from_item(item) for item in parsed]
        return [_record_from_line(line) for line in text.splitlines() if line.strip()]
    if isinstance(logs, list):
        return [_record_from_item(item) for item in logs]
    return [None]


def _record_from_item(item: object) -> tuple[str, str, str, str] | None:
    if isinstance(item, dict):
        return _record_from_mapping(item)
    if isinstance(item, str):
        return _record_from_line(item)
    timestamp = getattr(item, "timestamp", None)
    level = getattr(item, "level", None)
    source = getattr(item, "source", None)
    message = getattr(item, "message", None)
    if all(isinstance(value, str) for value in (timestamp, level, source, message)):
        return (timestamp, level, source, message)  # type: ignore[return-value]
    return None


def _record_from_mapping(item: dict) -> tuple[str, str, str, str] | None:
    try:
        timestamp = str(item["timestamp"])
        level = str(item["level"])
        source = str(item.get("source") or "unknown")
        message = str(item["message"])
    except KeyError:
        return None
    return timestamp, level, source, message


def _record_from_line(line: str) -> tuple[str, str, str, str] | None:
    match = _LINE.match(line.strip())
    if not match:
        return None
    level = match.group("level")
    if level.upper() not in KNOWN_LEVELS:
        return None
    rest = match.group("rest").strip()
    source, separator, message = rest.partition(" ")
    if not separator:
        return match.group("timestamp"), level, "unknown", source
    return match.group("timestamp"), level, source, message
