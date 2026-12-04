import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "samples" / "rds_connection_storm.json"


def _env() -> dict[str, str]:
    env = os.environ.copy()
    env["CREWAI_DISABLE_TELEMETRY"] = "true"
    env["OTEL_SDK_DISABLED"] = "true"
    env.pop("OPENAI_API_KEY", None)
    env.pop("ANTHROPIC_API_KEY", None)
    return env


def test_list_samples():
    result = subprocess.run(
        [sys.executable, "-m", "triage_crew", "--list"],
        cwd=ROOT,
        env=_env(),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "INC-2026-1204-014" in result.stdout
    assert "rds_connection_storm.json" in result.stdout


def test_mock_cli_writes_a_report(tmp_path: Path):
    output = tmp_path / "report.md"
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "triage_crew",
            "--incident",
            str(SAMPLE),
            "--mock",
            "--output",
            str(output),
        ],
        cwd=ROOT,
        env=_env(),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert output.is_file()
    text = output.read_text(encoding="utf-8")
    assert "INC-2026-1204-014" in text
    assert "This program did not run them." in text
    assert text == result.stdout


def test_live_without_a_key_exits_before_the_crew():
    result = subprocess.run(
        [sys.executable, "-m", "triage_crew", "--incident", str(SAMPLE)],
        cwd=ROOT,
        env=_env(),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 2
    assert "OPENAI_API_KEY" in result.stderr
    assert "--mock" in result.stderr
