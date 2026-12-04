"""The package must not shell out. Remediation commands are text."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "triage_crew"

FORBIDDEN = ("subprocess", "os.system", "shell=True", "os.popen")


def test_package_does_not_shell_out():
    offenders: list[str] = []
    for path in SRC.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        for token in FORBIDDEN:
            if token in text:
                offenders.append(f"{path.relative_to(ROOT)} contains {token}")
    assert offenders == []
