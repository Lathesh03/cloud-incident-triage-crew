"""Run the real CrewAI crew with the scripted model. No provider is called."""

from pathlib import Path

from triage_crew.incident import load_incident
from triage_crew.report import NOT_EXECUTED
from triage_crew.runner import run_triage
from triage_crew.tools.log_parser_tool import TOOL_RUNS

ROOT = Path(__file__).resolve().parents[1]


def test_mock_crew_writes_the_four_sections_and_calls_the_parser():
    before = len(TOOL_RUNS)
    incident = load_incident(ROOT / "samples" / "rds_connection_storm.json")
    report = run_triage(incident, mock=True, model="openai/gpt-4o-mini", verbose=False)

    assert incident.id in report
    assert "mock/incident-triage" in report
    assert NOT_EXECUTED in report
    assert "These commands are suggestions only. They were not executed." in report
    assert "checkout-db" in report
    assert "DatabaseConnections" in report
    assert "## Log analysis" in report
    assert "## Likely causes" in report
    assert "## Suggested remediation" in report
    assert "## Stakeholder update" in report
    assert "remaining connection slots" in report
    assert "does not change AWS" in report
    # The log analyst's first scripted turn calls log_parser inside the crew.
    assert len(TOOL_RUNS) > before
    example = (ROOT / "examples" / "rds_connection_storm.md").read_text(encoding="utf-8")
    assert report == example


def test_each_sample_mentions_its_own_service():
    expected = {
        "alb_5xx_spike.json": "billing-api",
        "ec2_disk_full.json": "journal-shipper",
    }
    for name, service in expected.items():
        incident = load_incident(ROOT / "samples" / name)
        report = run_triage(incident, mock=True, model="mock", verbose=False)
        assert service in report
        assert incident.id in report
        assert NOT_EXECUTED in report
        assert "```bash" in report
