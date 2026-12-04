"""Command line for the Cloud Incident Triage Crew."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from triage_crew.incident import IncidentLoadError, load_incident
from triage_crew.llm import DEFAULT_MODEL, missing_api_key, selected_model
from triage_crew.runner import run_triage, write_report


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)

    if args.list:
        return _list_samples(Path(args.samples))

    if args.incident is None:
        parser.error("--incident is required unless you pass --list")

    try:
        incident = load_incident(args.incident)
    except IncidentLoadError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    model = selected_model(args.model)
    if not args.mock:
        missing = missing_api_key(model)
        if missing:
            print(
                f"No API key is set for {model} (expected {missing}).\n"
                "Run with --mock to write a report offline, or copy .env.example "
                "to .env and set the key. The key is not committed.",
                file=sys.stderr,
            )
            return 2

    output = args.output or Path("output") / f"{_safe_name(incident.id)}.md"
    try:
        report = run_triage(
            incident,
            mock=args.mock,
            model=model,
            verbose=args.verbose,
        )
    except Exception as exc:  # crew failures should stay readable on a demo CLI
        print(f"Triage failed: {exc}", file=sys.stderr)
        return 1

    write_report(report, output)
    sys.stdout.write(report)
    if not report.endswith("\n"):
        sys.stdout.write("\n")
    print(f"Wrote {output}", file=sys.stderr)
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="triage_crew",
        description=(
            "Draft an on-call incident report with a four-agent CrewAI crew. "
            "Pass --mock to run with no API key."
        ),
    )
    parser.add_argument(
        "--incident",
        type=Path,
        help="Path to an incident JSON file, for example samples/rds_connection_storm.json.",
    )
    parser.add_argument(
        "--mock",
        action="store_true",
        help="Use the offline scripted model. No API key and no call to a model provider.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="Where to write the Markdown report. Default: output/<incident-id>.md",
    )
    parser.add_argument(
        "--model",
        help=f"LiteLLM model string for a live run. Default: {DEFAULT_MODEL} or $MODEL.",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Print CrewAI step logs.",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="List incident files in the samples directory and exit.",
    )
    parser.add_argument(
        "--samples",
        default="samples",
        help="Directory used by --list. Default: ./samples",
    )
    return parser


def _list_samples(directory: Path) -> int:
    if not directory.is_dir():
        print(
            f"No sample directory at {directory}. Run this from the repository root.",
            file=sys.stderr,
        )
        return 1
    paths = sorted(directory.glob("*.json"))
    if not paths:
        print(f"No JSON files in {directory}.", file=sys.stderr)
        return 1
    failed = False
    for path in paths:
        try:
            incident = load_incident(path)
        except IncidentLoadError as exc:
            failed = True
            print(f"{path}  INVALID  {exc}", file=sys.stderr)
            continue
        print(f"{path}  {incident.id}  {incident.title}")
    return 1 if failed else 0


def _safe_name(incident_id: str) -> str:
    cleaned = "".join(char if char.isalnum() or char in "._-" else "_" for char in incident_id)
    return cleaned or "incident"
