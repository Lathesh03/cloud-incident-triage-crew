from triage_crew.incident import load_incident
from triage_crew.report import NOT_EXECUTED, render_report

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_report_always_says_commands_were_not_run():
    incident = load_incident(ROOT / "samples" / "rds_connection_storm.json")
    sections = {
        "log_analysis": "timeline",
        "root_cause": "cause",
        "remediation": "```bash\naws rds describe-db-instances\n```",
        "stakeholder_update": "Checkout is failing.",
    }
    report = render_report(
        incident,
        sections,
        "lines: 1\nerrors: 1",
        mode="mock",
        model="mock/incident-triage",
    )
    assert incident.id in report
    assert NOT_EXECUTED in report
    assert "## Suggested remediation" in report
    assert "## Stakeholder update" in report
    assert "aws rds describe-db-instances" in report
    assert "does not change AWS" in report
