"""Load the incident JSON the crew reads."""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError


class IncidentLoadError(Exception):
    """The incident file is missing, unreadable, or the wrong shape."""


class LogLine(BaseModel):
    model_config = ConfigDict(extra="forbid")

    timestamp: str
    source: str
    level: str
    message: str


class Metric(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    value: float
    unit: str
    timestamp: str
    threshold: float | None = None
    note: str | None = None


class Alert(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    source: str
    summary: str


class Incident(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    title: str
    service: str
    environment: str
    region: str
    severity: str
    opened_at: str
    alert: Alert
    metrics: list[Metric] = Field(default_factory=list)
    logs: list[LogLine]
    recent_change: str | None = None
    notes: str | None = None

    def to_brief(self) -> str:
        """Plain-text brief for task prompts. No curly braces, so YAML interpolation stays intact."""
        lines = [
            f"Incident {self.id}",
            f"Title: {self.title}",
            f"Service: {self.service}",
            f"Environment: {self.environment}",
            f"Region: {self.region}",
            f"Severity: {self.severity}",
            f"Opened: {self.opened_at}",
            f"Alert: {self.alert.name} ({self.alert.source})",
            f"Summary: {self.alert.summary}",
            f"Recent change: {self.recent_change or 'none recorded'}",
            f"Notes: {self.notes or 'none'}",
            "Metrics:",
        ]
        if not self.metrics:
            lines.append("- none")
        for metric in self.metrics:
            threshold = (
                f", alarm threshold {metric.threshold:g}"
                if metric.threshold is not None
                else ""
            )
            note = f", note: {metric.note}" if metric.note else ""
            lines.append(
                f"- {metric.name} = {metric.value:g} {metric.unit} "
                f"at {metric.timestamp}{threshold}{note}"
            )
        lines.append("Logs:")
        lines.extend(f"- {line}" for line in self.log_lines())
        return "\n".join(lines)

    def log_lines(self) -> list[str]:
        return [
            f"{entry.timestamp} {entry.level} {entry.source} {entry.message}"
            for entry in self.logs
        ]

    def logs_json(self) -> str:
        return json.dumps([entry.model_dump() for entry in self.logs])


def load_incident(path: Path) -> Incident:
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise IncidentLoadError(f"Could not read {path}: {exc}") from exc
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise IncidentLoadError(f"{path} is not valid JSON: {exc}") from exc
    try:
        return Incident.model_validate(payload)
    except ValidationError as exc:
        raise IncidentLoadError(f"{path} does not match the incident schema:\n{exc}") from exc
