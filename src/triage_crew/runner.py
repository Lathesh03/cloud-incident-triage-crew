"""Run the crew on one incident file and write the report."""

from __future__ import annotations

from pathlib import Path

from crewai.crews.crew_output import CrewOutput

from triage_crew.crew import IncidentTriageCrew
from triage_crew.incident import Incident
from triage_crew.llm import build_live_llm, digest_for, scripted_llm
from triage_crew.log_parser import parse_logs
from triage_crew.report import clean_task_output, render_report


def run_triage(
    incident: Incident,
    *,
    mock: bool,
    model: str,
    verbose: bool = False,
) -> str:
    stats = parse_logs(incident.logs_json())
    digest = digest_for(stats)
    llm = scripted_llm(incident, stats) if mock else build_live_llm(model)
    crew = IncidentTriageCrew(llm=llm, verbose=verbose).crew()
    result = crew.kickoff(
        inputs={
            "incident_brief": incident.to_brief(),
            "log_digest": digest,
        }
    )
    sections = _sections_from_result(result)
    mode = "mock" if mock else "live"
    model_name = getattr(llm, "model", model)
    return render_report(
        incident,
        sections,
        digest,
        mode=mode,
        model=str(model_name),
    )


def write_report(report: str, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(report, encoding="utf-8")
    return path


def _sections_from_result(result: CrewOutput) -> dict[str, str]:
    sections: dict[str, str] = {}
    for task_output in getattr(result, "tasks_output", []) or []:
        name = getattr(task_output, "name", None)
        if not name:
            continue
        sections[name] = clean_task_output(getattr(task_output, "raw", "") or "")
    return sections
