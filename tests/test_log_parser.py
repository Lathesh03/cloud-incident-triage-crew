from triage_crew.log_parser import format_digest, message_count, parse_logs
from triage_crew.tools.log_parser_tool import TOOL_RUNS, LogParserTool


def test_counts_repeated_errors_and_timeline():
    logs = """
2026-12-04T14:08:11Z ERROR checkout-api FATAL: remaining connection slots are reserved
2026-12-04T14:08:40Z ERROR checkout-api FATAL: remaining connection slots are reserved
2026-12-04T14:06:02Z WARN checkout-api pool waited
2026-12-04T14:02:11Z INFO ecs deployed
not a log line
""".strip()
    stats = parse_logs(logs)
    assert stats.line_count == 4
    assert stats.error_count == 2
    assert stats.warning_count == 1
    assert stats.unparsed == 1
    assert stats.first_timestamp == "2026-12-04T14:02:11Z"
    assert stats.last_timestamp == "2026-12-04T14:08:40Z"
    assert message_count(stats, "remaining connection slots") == 2
    assert stats.error_timeline[0][0] == "2026-12-04T14:06:02Z"
    digest = format_digest(stats)
    assert "errors: 2" in digest
    assert "2x FATAL: remaining connection slots are reserved" in digest


def test_json_array_and_empty():
    stats = parse_logs(
        '[{"timestamp":"2026-12-04T09:47:03Z","level":"ERROR","source":"billing-api",'
        '"message":"java.lang.OutOfMemoryError: Java heap space"}]'
    )
    assert stats.error_count == 1
    assert stats.by_source["billing-api"] == 1
    empty = parse_logs("")
    assert empty.line_count == 0
    assert "No log lines" in format_digest(empty)


def test_tool_returns_the_same_digest_and_does_not_cache():
    payload = (
        '[{"timestamp":"2026-12-04T16:10:14Z","level":"ERROR","source":"journal-shipper",'
        '"message":"no space left on device"}]'
    )
    before = len(TOOL_RUNS)
    tool = LogParserTool()
    first = tool.run(logs=payload)
    second = tool.run(logs=payload)
    assert first == second
    assert "errors: 1" in first
    assert len(TOOL_RUNS) == before + 2
