# Cloud Incident Triage Crew

A small [CrewAI](https://docs.crewai.com) crew that turns one incident — an alert, a few metrics, and a log excerpt — into a Markdown report an on-call engineer can hand to the next person and to a non-technical stakeholder.

I built it as a portfolio piece for CrewAI's Forward Deployed Engineer role. That work is customer-facing: workshops, agent workflows for a client's actual systems, and troubleshooting when the workflow misbehaves. My background is cloud and systems engineering: AWS Solutions Architect Associate, Python, Bash, Linux, Terraform, Docker, and production support (on-call, PostgreSQL and MySQL). I also teach cloud engineering. The crew is the same sequence I would walk a room through on a whiteboard, with the counting done by a tool instead of by the model.

## What it does

You give it one incident file. Four agents run in order:

1. **Log analyst.** Finds the errors and puts them on a timeline. It has a custom `log_parser` tool that counts lines, levels, and repeated messages.
2. **Root cause investigator.** Ranks likely causes and cites a log line, a metric, or the recent change for each one. It also says what would make that cause wrong.
3. **Remediation planner.** Writes the next checks as AWS CLI or Bash. Every command is a suggestion. The program never runs them.
4. **Customer communicator.** Writes a status update in plain English, with impact, what is known, what happens next, and when the next update is due.

The application then assembles those four sections into one Markdown report. A fixed line at the top states that nothing was executed and that the report does not change AWS. That line is added by code, not left to the model.

This is the handoff an on-call rotation already owes people: what broke, why we think so, what to try, and what to tell the people waiting. The crew does not page anyone, open a ticket, or touch an account. It drafts the note the person on call still has to check.

## Architecture

```mermaid
flowchart TD
  incident["Incident JSON<br/>alert, metrics, logs"] --> parser["log_parser tool<br/>counts and timeline"]
  incident --> crew["IncidentTriageCrew<br/>Process.sequential"]
  parser --> crew
  crew --> analyst["1. Log analyst"]
  analyst --> cause["2. Root cause investigator"]
  cause --> plan["3. Remediation planner"]
  plan --> comms["4. Customer communicator"]
  comms --> report["Markdown incident report"]
  parser --> report
```

Agent roles and task prompts live in YAML, loaded by a `@CrewBase` class. That is the classic layout from `crewai create crew --classic` (`config/agents.yaml`, `config/tasks.yaml`, and decorators on `crew.py`). Current `crewai create crew` scaffolds JSONC instead (`crew.jsonc` and `agents/*.jsonc`). Both are supported in CrewAI 1.15. This project stays on the YAML form so the prompts are easy to edit in a workshop without a code change.

The model is a LiteLLM model string, `openai/gpt-4o-mini` unless `MODEL` is set. `--mock` swaps in a `ScriptedLLM` that never calls a provider. The log analyst's first turn still issues a real `log_parser` tool call through CrewAI's text tool path, so the tool runs inside the crew.

## Quickstart

Python 3.10 or newer.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

python -m triage_crew --list
python -m triage_crew --incident samples/rds_connection_storm.json --mock
```

The report is printed and written to `output/<incident-id>.md`. `--output` chooses another path. `--verbose` prints CrewAI's step logs.

A checked-in report for the RDS sample is already in [`examples/rds_connection_storm.md`](examples/rds_connection_storm.md). You can read it without running anything.

### Live model

```bash
cp .env.example .env
# edit .env: set OPENAI_API_KEY, and MODEL if you do not want openai/gpt-4o-mini
python -m triage_crew --incident samples/rds_connection_storm.json
```

`MODEL` is a LiteLLM model string. `openai/gpt-4o-mini` is the default and reads `OPENAI_API_KEY`. Other prefixes use that provider's usual variable (`ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `GROQ_API_KEY`, and so on). `ollama/...` and `hosted_vllm/...` skip the key check. `OPENAI_API_BASE` is passed through when set, for an OpenAI-compatible endpoint.

If you run without `--mock` and the expected key is missing, the CLI exits before it builds a crew and tells you to use `--mock` or set the key. Do not commit `.env`.

CrewAI telemetry is turned off when this package is imported, unless `CREWAI_DISABLE_TELEMETRY` is already set. A review run stays local.

## Sample incidents

| File | What it is |
| --- | --- |
| `samples/rds_connection_storm.json` | PostgreSQL on RDS refuses new connections after a pool-size change. CPU and memory are fine. |
| `samples/alb_5xx_spike.json` | Target 5xx behind an ALB after a deploy. Tasks run out of Java heap; healthy hosts drop. |
| `samples/ec2_disk_full.json` | An EC2 root volume hits 100% from logs. Inodes and the status check are fine. |

The incidents are fictional. Account `123456789012` and host names such as `checkout-db.abc123...` are placeholders in the same shape as real AWS identifiers.

## Sample output

From the RDS report, the cause the crew ranks first:

> The 14:02 pool change filled `checkout-db`. DB_POOL_SIZE moved from 10 to 40 across 6 tasks, which can open 240 client connections. max_connections is 200, and DatabaseConnections is 198 against an alarm at 180. CPU is 22%. The reserved-slot error is on 5 lines.

The status update that follows is the part a stakeholder can forward:

> Checkout is failing for some customers because the database is refusing new connections. The database itself is up. We have not lost orders that already completed. We are rolling that release's connection setting back. We are not restarting the database. The next update will be in 15 minutes.

The remediation section contains `aws cloudwatch`, `aws rds`, a read-only `psql`, and an `aws ecs update-service` rollback. Each block is labeled as a suggestion that was not executed. The full file is [`examples/rds_connection_storm.md`](examples/rds_connection_storm.md).

## Adapting it for a client

This is the workshop version.

1. Take three incidents from the client's last month. Redact them into the same JSON shape as `samples/`. Keep the alert text, the metric values, the recent change, and twenty to forty log lines.
2. Run `--mock` in the room first. People can argue with the report shape before anyone spends API money. The argument that matters is which commands their change policy allows. Mark those in the remediation prompt.
3. If their log lines are not `timestamp LEVEL source message` or the JSON objects in the samples, extend `parse_logs` in `src/triage_crew/log_parser.py`. Do not ask the model to count. Counts that drift by one are how a workshop loses the room.
4. Edit `config/agents.yaml` and `config/tasks.yaml` for their nouns: their cluster names, who is allowed to reboot RDS, what "resolved" means. The Python crew does not need to change for a prompt edit.
5. Run one redacted incident live. Diff it against the ticket's real timeline. The misses are the next prompt edit. Keep the mock path so the next session still runs if the key or the network is awkward.
6. Leave write access off. A later iteration can add a read-only tool (CloudWatch Logs Insights, `describe-db-instances`) next to `log_parser`. Execution stays with a person until the client asks for it in writing, and even then it belongs in a separate step with a human approval, not inside this crew.

The teaching point I would open with: the model writes the narrative, the tool owns the counts, and the program owns the safety line. If a section is wrong, you can point at which of those three produced it.

## What is real and what is mocked

| Piece | Real in `--mock` | Real in a live run |
| --- | --- | --- |
| CrewAI `Agent`, `Task`, `Crew`, sequential process, YAML config | Yes | Yes |
| `log_parser` tool call from the log analyst | Yes | Yes, if the model chooses to call it |
| Log counts and the appendix digest | Computed by the tool | Computed by the tool |
| The four section texts | Written in `mock_sections.py` from the incident and those counts. The three samples have hand-written analysis. Any other incident id gets a shorter fallback that quotes the top error and the hottest metric, and says so. | Written by the model from the YAML prompts |
| AWS CLI and Bash in the report | Text only | Text only |
| Provider HTTP call | No | Yes |

`--mock` is a stand-in so a reviewer and CI can run the crew with no key. The scripted text returns the section prepared for that task. It leaves the previous agent's prose unused. The crew still passes that context along, which is what a live model would see.

## Limits

- One incident at a time. No correlation across a fleet, no paging, no ticket updates.
- The report can be wrong and still sound finished. It is a draft for the person on call.
- Commands stay in the report as text. The RDS `psql` host and the ECS task-definition revisions in the samples are illustrative. A client workshop replaces them with the real names after someone confirms them.
- The log parser is line-oriented. A multi-line Java stack trace counts as separate lines unless you join them before parsing.
- Mock mode will not notice a mistake in the sample that the hand-written paragraphs also repeat. The counts will change if you edit the logs. The judgment in the three sample narratives will not, until you edit `mock_sections.py` or run live.
- Live quality depends on the model and on the prompt. This repo does not score live runs.
- No authentication, no database, no AWS credentials. There is nothing to deploy.

## Tests

```bash
pytest
```

CI is [`.github/workflows/ci.yml`](.github/workflows/ci.yml). It installs the package and runs pytest on Python 3.12. The tests use mock mode only. They check the parser counts, that the package does not shell out, that a missing API key exits before a crew starts, that all three samples produce a report, and that `examples/rds_connection_storm.md` matches a fresh mock run.

## Layout

```
src/triage_crew/
  crew.py                 @CrewBase crew
  config/agents.yaml
  config/tasks.yaml
  tools/log_parser_tool.py
  log_parser.py           counting logic, no CrewAI types
  llm.py                  live LLM and ScriptedLLM
  mock_sections.py        offline section text
  cli.py                  python -m triage_crew
samples/                  three incidents
examples/                 one report from --mock
tests/
```

Developed against CrewAI 1.15.
