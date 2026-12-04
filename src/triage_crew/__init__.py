"""Cloud Incident Triage Crew.

Importing this package turns CrewAI telemetry off unless the variable is
already set, so a local review run does not phone home.
"""

import os

os.environ.setdefault("CREWAI_DISABLE_TELEMETRY", "true")
os.environ.setdefault("OTEL_SDK_DISABLED", "true")

__version__ = "0.1.0"
