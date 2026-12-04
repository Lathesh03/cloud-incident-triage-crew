import json
from pathlib import Path

import pytest

from triage_crew.incident import IncidentLoadError, load_incident
from triage_crew.log_parser import parse_logs
from triage_crew.mock_sections import build_sections

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "samples"


def test_three_samples_load():
    paths = sorted(SAMPLES.glob("*.json"))
    assert [path.name for path in paths] == [
        "alb_5xx_spike.json",
        "ec2_disk_full.json",
        "rds_connection_storm.json",
    ]
    incidents = [load_incident(path) for path in paths]
    assert {item.id for item in incidents} == {
        "INC-2026-1204-014",
        "INC-2026-1204-021",
        "INC-2026-1204-033",
    }
    brief = incidents[-1].to_brief()
    assert "checkout-api" in brief
    assert "{" not in brief


def test_unknown_incident_gets_a_scripted_fallback():
    incident = load_incident(SAMPLES / "ec2_disk_full.json").model_copy(
        update={"id": "INC-CUSTOM-1"}
    )
    sections = build_sections(incident, parse_logs(incident.logs_json()))
    assert set(sections) == {
        "log_analysis",
        "root_cause",
        "remediation",
        "stakeholder_update",
    }
    assert "fixed reading" in sections["root_cause"]
    assert "suggestions only" in sections["remediation"]
    assert "INC-CUSTOM-1" in sections["log_analysis"]
    assert "disk_used_percent" in sections["log_analysis"]


def test_bad_shape_names_the_file(tmp_path: Path):
    path = tmp_path / "bad.json"
    path.write_text(json.dumps({"id": "x"}), encoding="utf-8")
    with pytest.raises(IncidentLoadError, match="bad.json"):
        load_incident(path)
