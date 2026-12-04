"""Scripted section text for --mock.

These are not model outputs. They are written from the incident fields and
the log parser counts so a reviewer can run the crew with no API key and
still read a report that matches the sample. A live run replaces this
module with the four agents.
"""

from __future__ import annotations

from triage_crew.incident import Incident
from triage_crew.log_parser import LogStats, message_count

RDS_ID = "INC-2026-1204-014"
ALB_ID = "INC-2026-1204-021"
DISK_ID = "INC-2026-1204-033"

SUGGESTION_LINE = "These commands are suggestions only. They were not executed."


def build_sections(incident: Incident, stats: LogStats) -> dict[str, str]:
    writers = {
        RDS_ID: _rds,
        ALB_ID: _alb,
        DISK_ID: _disk,
    }
    writer = writers.get(incident.id, _generic)
    log_analysis, root_cause, remediation, update = writer(incident, stats)
    return {
        "log_analysis": log_analysis.strip(),
        "root_cause": root_cause.strip(),
        "remediation": remediation.strip(),
        "stakeholder_update": update.strip(),
    }


def _counts(stats: LogStats) -> str:
    return (
        f"The log parser counted {stats.line_count} lines, "
        f"{stats.error_count} errors, and {stats.warning_count} warnings, "
        f"from {stats.first_timestamp} to {stats.last_timestamp}."
    )


def _rds(incident: Incident, stats: LogStats) -> tuple[str, str, str, str]:
    fatal = message_count(
        stats,
        "remaining connection slots are reserved",
    )
    log_analysis = f"""
{_counts(stats)}

Timeline for {incident.service} in {incident.region}:

- 14:02:11 UTC. ECS recorded the deploy of checkout-api 2.14.3 with DB_POOL_SIZE=40 and desired count 6.
- 14:06:02 UTC. checkout-api warned that a worker already held 40 of 40 pool connections and waited 1.2s.
- 14:08:11 UTC through 14:09:18 UTC. The application and the RDS log both return `FATAL: remaining connection slots are reserved for non-replication superuser connections`. That text appears on {fatal} lines.
- 14:10:02 UTC. psycopg fails the same way.
- 14:10:44 UTC. The readiness check returns 503 because the database connection could not be taken.
- 14:11:12 UTC and 14:11:40 UTC. POST /v1/checkout returns 500, "could not obtain connection within 3.0s".
- 14:12:01 UTC. The load balancer records a 500 from a task.

No line in this excerpt says the instance rebooted, failed over, or ran out of memory.
"""
    root_cause = f"""
Likely causes, best supported first.

1. The 14:02 pool change filled `checkout-db`.
   Evidence: DB_POOL_SIZE moved from 10 to 40 across 6 tasks, which can open 240 client connections. The brief says max_connections is 200, and DatabaseConnections is 198 against an alarm at 180. CPU is 22% and freeable memory is still about 2.1 GiB. That reserved-slot error is on {fatal} lines. `checkout_app` is not a superuser, so those reserved slots are not usable by the service.
   Discard this if SHOW max_connections returns a value higher than 200, or if pg_stat_activity shows the sessions belong to a different database or a job that started before the deploy.

2. Tasks are stuck holding a full pool, so checkouts fail even though the database process is up.
   Evidence: the 14:06 warning has active=40 and max=40, then POST /v1/checkout fails with a 3 second pool wait, and the load balancer records 500. That is the application failing to borrow a connection, not a refused TCP connection to a stopped host.
   Discard this if the pool metrics show idle connections and the 500s have a different exception.

3. Less likely: an RDS crash or a failover.
   Evidence against it: no failover is recorded, write latency is 0.001 seconds, and the error text is a slot refusal rather than "the database system is starting up" or a connection timeout.
   A reboot of checkout-db would drop the current sessions and the same pool size would fill the limit again.
"""
    remediation = f"""
{SUGGESTION_LINE}

Run them one at a time, from a role that can read CloudWatch, RDS, and ECS. Do not pipe this report into a shell.

1. Confirm the connection count and the instance state before changing anything.

```bash
aws cloudwatch get-metric-statistics \\
  --region us-east-1 \\
  --namespace AWS/RDS \\
  --metric-name DatabaseConnections \\
  --dimensions Name=DBInstanceIdentifier,Value=checkout-db \\
  --start-time 2026-12-04T13:40:00Z \\
  --end-time 2026-12-04T14:30:00Z \\
  --period 60 \\
  --statistics Maximum
```

```bash
aws rds describe-db-instances \\
  --region us-east-1 \\
  --db-instance-identifier checkout-db \\
  --query 'DBInstances[0].{{Class:DBInstanceClass,Status:DBInstanceStatus,Endpoint:Endpoint.Address}}'
```

2. See who holds the sessions. This needs a database login, not the AWS CLI. Read only.

```bash
# suggestion only, from a host that can reach checkout-db, as a role allowed to inspect sessions
psql "host=checkout-db.abc123.us-east-1.rds.amazonaws.com dbname=checkout user=checkout_admin sslmode=require" \\
  -c "SELECT usename, state, count(*) FROM pg_stat_activity GROUP BY 1, 2 ORDER BY 3 DESC;" \\
  -c "SHOW max_connections;"
```

3. Roll the pool change back. Preferred fix: redeploy the previous task definition (checkout-api:57, image 2.14.2) or ship 2.14.3 again with DB_POOL_SIZE=10. Do not reboot the RDS instance as the first step. CPU and memory do not say it is sick, and a reboot does not change the pool size.

```bash
aws ecs update-service \\
  --region us-east-1 \\
  --cluster checkout \\
  --service checkout-api \\
  --task-definition checkout-api:57 \\
  --force-new-deployment
```

4. After the new tasks are healthy, confirm DatabaseConnections is back under the alarm (180) and that POST /v1/checkout is not returning 500. A later change can add RDS Proxy or raise max_connections. That is not the step that stops this page.
"""
    update = f"""
Checkout is failing for some customers because the database is refusing new connections. The database itself is up. We have not lost orders that already completed.

A release at 14:02 UTC raised how many connections each copy of checkout opens. Together those copies used up the database's connection limit. Customers can see checkout errors until we put the previous connection setting back. This is incident {incident.id}.

We are rolling that release's connection setting back. We are not restarting the database. The next update will be in 15 minutes, or sooner if checkout starts succeeding again.
"""
    return log_analysis, root_cause, remediation, update


def _alb(incident: Incident, stats: LogStats) -> tuple[str, str, str, str]:
    oom = message_count(stats, "OutOfMemoryError")
    log_analysis = f"""
{_counts(stats)}

Timeline for {incident.service}:

- 09:40 UTC. ECS deployed billing-api 4.8.1. The heap flag was left at -Xmx512m. The release notes mention a new invoice PDF path.
- 09:46 UTC. A warning says the heap is at 498 of 512 MB and GC is thrashing.
- 09:47 UTC onward. `java.lang.OutOfMemoryError: Java heap space` at PdfRenderer.render. The parser counted that OutOfMemoryError text on {oom} lines.
- 09:49 UTC. Two task IPs fail the target health check, one with connection reset and one with a deadline.
- 09:50 UTC. The load balancer returns 502 for GET /v1/invoices/8841.
- 09:51 UTC. ECS stops a task in us-east-1a because the health check failed.

HealthyHostCount in the brief is 1 of 4. Target 5xx in five minutes is 640, against an alarm at 50. Load balancer 5xx in the same window is 40, so most of the errors are coming from the targets, not from the load balancer failing to route.
"""
    root_cause = """
Likely causes, best supported first.

1. billing-api 4.8.1 exhausts the 512 MB heap in the new PDF render path.
   Evidence: the deploy is at 09:40, the heap warning is 498/512 at 09:46, and the stack is PdfRenderer.render. That matches the release note. CPU at 91% fits a process stuck in GC, not a quiet crash.
   Discard this if a heap dump shows the retained objects are unrelated to PDF rendering, or if 4.8.0 on the same heap size OOMs the same way.

2. Too few healthy targets, so the one target left is timing out and the load balancer returns 502.
   Evidence: HealthyHostCount is 1, two health-check failures are in the log, and ELB 5xx (40) is much smaller than target 5xx (640). This is a consequence of the OOMs, not a separate load balancer fault.
   Discard this if target health is actually 4 of 4 and the 502s are generated by a fixed response rule.

3. Less likely: the load balancer or the network path is the origin.
   Evidence against it: target 5xx dominates ELB 5xx, and the application log has a Java heap error before the health checks fail.
"""
    remediation = f"""
{SUGGESTION_LINE}

Do not raise the heap as the first change. Roll back the release that introduced the PDF path, then decide if the heap was too small.

1. Confirm target health and the 5xx split.

```bash
aws elbv2 describe-target-health \\
  --region us-east-1 \\
  --target-group-arn arn:aws:elasticloadbalancing:us-east-1:123456789012:targetgroup/billing-api-tg/0123456789abcdef
```

```bash
aws cloudwatch get-metric-statistics \\
  --region us-east-1 \\
  --namespace AWS/ApplicationELB \\
  --metric-name HTTPCode_Target_5XX_Count \\
  --dimensions Name=LoadBalancer,Value=app/billing/0123456789abcdef \\
  --start-time 2026-12-04T09:30:00Z \\
  --end-time 2026-12-04T10:10:00Z \\
  --period 60 \\
  --statistics Sum
```

2. Roll the ECS service back to billing-api 4.8.0 (the task definition from before 09:40). Wait until HealthyHostCount is 4 before calling the incident recovered.

```bash
aws ecs update-service \\
  --region us-east-1 \\
  --cluster billing \\
  --service billing-api \\
  --task-definition billing-api:4-8-0 \\
  --force-new-deployment
```

3. If 4.8.0 is healthy and a later attempt at 4.8.1 is required, capture a heap dump from a non-production reproduce first. Do not delete the service or deregister healthy targets by hand. The health checks are already removing the bad ones.
"""
    update = f"""
Invoice pages are failing for some customers. About one of the four copies of the billing service is still answering, and the others have run out of memory after this morning's release ({incident.id}).

We are putting the previous version back. We are not changing the load balancer. People who already downloaded an invoice are not affected. The next update will be in 15 minutes, once we can see the healthy copies return.
"""
    return log_analysis, root_cause, remediation, update


def _disk(incident: Incident, stats: LogStats) -> tuple[str, str, str, str]:
    nospace = message_count(stats, "no space left on device") + message_count(
        stats, "No space left on device"
    )
    log_analysis = f"""
{_counts(stats)}

Timeline for {incident.service} on i-0ab12cd34ef567890 in {incident.region}:

- No deploy is recorded today. Debug logging on the shipper was left on after yesterday 18:00 UTC.
- 16:10 UTC. journal-shipper cannot write /var/log/shipper/shipper.log: no space left on device.
- 16:12 UTC. journald reports the same failure.
- 16:14 UTC. Docker cannot append a container json log under /var/lib/docker/containers.
- 16:18 UTC. The shipper health check returns 500 because it cannot write its spool.
- 16:20 UTC. sshd accepts a session but cannot write shell history.
- 16:22 UTC. The CloudWatch agent fails to publish a log batch for the same reason.

A no-space error is on {nospace} lines. disk_used_percent is 100 against an alarm at 95. Inodes are at 41%, so this is bytes, not an inode exhaustion. The instance status check is passing and CPU is 12%.
"""
    root_cause = """
Likely causes, best supported first.

1. The root volume is full of logs, mostly the shipper debug log and container json logs under /var.
   Evidence: three different writers (the shipper, journald, and Docker) fail with "no space left on device" within four minutes. disk_used_percent is 100. There is no deploy today, and debug logging was left on yesterday.
   Discard this if `df -h` shows free space and the errors are from a bind mount that is a different filesystem.

2. Not an inode problem and not a failed EBS volume.
   Evidence: inodes are at 41%, and the instance status check is passing. A failed volume usually fails the status check or returns I/O errors, not a clean "no space" from several userspace writers.
   Discard this if `dmesg` shows I/O errors or the volume status in EC2 is impaired.

3. Less likely: the shipper process itself leaked and filled a tmpfs.
   Evidence against it: the Docker json log path is on disk, and the metric is disk_used_percent rather than memory. Still worth a `df -h` so a tmpfs is not missed.
"""
    remediation = f"""
{SUGGESTION_LINE}

Free space by truncating logs. Do not delete /var/lib/docker while containers are running, and do not run rm -rf on /var.

1. Open a shell on the instance and see which filesystem is full. Read only.

```bash
aws ssm start-session --region us-west-2 --target i-0ab12cd34ef567890
```

```bash
df -h
df -i
sudo du -xh /var | sort -h | tail -n 20
```

2. If /var/log/shipper/shipper.log is the large file, truncate it instead of removing it, so the process that has the file open keeps writing to the same inode.

```bash
sudo truncate -s 0 /var/log/shipper/shipper.log
sudo journalctl --vacuum-size=200M
```

3. Turn the shipper's debug logging off after the disk has free space, and confirm disk_used_percent falls below 95. Add rotation for the shipper log and a Docker log size limit as the follow-up. Do not resize the volume until you know the growth rate with debug off. Resizing a full volume without stopping the log growth only postpones the page.
"""
    update = f"""
Log shipping from one production host has stopped because that host's disk is full ({incident.id}). The host is still up. This is not a customer checkout or billing outage by itself. Downstream log search will have a gap from about 16:10 UTC until the disk has free space.

We are clearing old log files on that host and turning off a debug setting that was left on yesterday. We are not replacing the server. The next update will be in 20 minutes.
"""
    return log_analysis, root_cause, remediation, update


def _generic(incident: Incident, stats: LogStats) -> tuple[str, str, str, str]:
    top = stats.top_messages[0] if stats.top_messages else ("(no message)", 0)
    hottest = _hottest_metric(incident)
    if hottest is None:
        metric_line = "No metrics were attached."
    else:
        threshold = (
            f" against a threshold of {hottest.threshold:g}"
            if hottest.threshold is not None
            else ""
        )
        metric_line = (
            f"The metric closest to its threshold is {hottest.name} "
            f"at {hottest.value:g} {hottest.unit}{threshold}, recorded at {hottest.timestamp}."
        )
    change = incident.recent_change or "No recent change was recorded, so do not assume a deploy."
    log_analysis = f"""
{_counts(stats)}

This section is the offline reading of {incident.id} ({incident.title}). The most repeated line was "{top[0]}" ({top[1]} times). {metric_line}

The alert was: {incident.alert.summary}
"""
    root_cause = f"""
Likely causes from the parser and the brief. This ranking is a fixed reading of those fields, not a model judgment.

1. The repeated error is the thing to explain first.
   Evidence: "{top[0]}" occurred {top[1]} times between {stats.first_timestamp} and {stats.last_timestamp}.
   Discard this if that line is a side effect of an earlier error that the excerpt does not include.

2. The hottest metric.
   Evidence: {metric_line}
   Discard this if the alarm window does not overlap the log timestamps.

3. The recent change.
   Evidence: {change}
   Discard this if the change finished well before the first error and a counter-example is in the notes: {incident.notes or "none"}.
"""
    remediation = f"""
{SUGGESTION_LINE}

Offline mode does not invent service-specific commands for an incident it has no script for. Before any restart:

1. Confirm the blast radius for {incident.service} in {incident.environment}, {incident.region}.
2. Re-read the top error and {hottest.name if hottest else "the alert"} with the person who owns the service.
3. If a deploy is in the recent change, roll that deploy back only after the owner agrees. Do not reboot as the first step when the logs show a full limit, a full disk, or a bad release.

Recent change on the brief: {change}
"""
    update = f"""
{incident.service} is having a problem in {incident.environment}: {incident.alert.summary}

We know the errors started around {stats.first_timestamp or incident.opened_at}. We do not have a confirmed fix in this offline draft ({incident.id}). A person is checking the repeated error before any restart. The next update will be in 15 minutes.
"""
    return log_analysis, root_cause, remediation, update


def _hottest_metric(incident: Incident):
    ranked = [metric for metric in incident.metrics if metric.threshold not in (None, 0)]
    if not ranked:
        return incident.metrics[0] if incident.metrics else None
    return max(ranked, key=lambda metric: metric.value / metric.threshold)  # type: ignore[operator]
