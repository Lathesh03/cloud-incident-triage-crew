# Incident report: checkout-api cannot open new PostgreSQL connections

| | |
| --- | --- |
| Incident | INC-2026-1204-014 |
| Service | checkout-api |
| Environment | prod |
| Region | us-east-1 |
| Severity | SEV-2 |
| Opened | 2026-12-04T14:12:03Z |
| Mode | mock (scripted model, no provider call) |
| Model | mock/incident-triage |

> Commands in the remediation section are suggestions for a person. This program did not run them.

> This report is a draft for the person on call. It is not a paging decision and it does not change AWS.

## Log analysis

The log parser counted 11 lines, 8 errors, and 2 warnings, from 2026-12-04T14:02:11Z to 2026-12-04T14:12:01Z.

Timeline for checkout-api in us-east-1:

- 14:02:11 UTC. ECS recorded the deploy of checkout-api 2.14.3 with DB_POOL_SIZE=40 and desired count 6.
- 14:06:02 UTC. checkout-api warned that a worker already held 40 of 40 pool connections and waited 1.2s.
- 14:08:11 UTC through 14:09:18 UTC. The application and the RDS log both return `FATAL: remaining connection slots are reserved for non-replication superuser connections`. That text appears on 5 lines.
- 14:10:02 UTC. psycopg fails the same way.
- 14:10:44 UTC. The readiness check returns 503 because the database connection could not be taken.
- 14:11:12 UTC and 14:11:40 UTC. POST /v1/checkout returns 500, "could not obtain connection within 3.0s".
- 14:12:01 UTC. The load balancer records a 500 from a task.

No line in this excerpt says the instance rebooted, failed over, or ran out of memory.

## Likely causes

Likely causes, best supported first.

1. The 14:02 pool change filled `checkout-db`.
   Evidence: DB_POOL_SIZE moved from 10 to 40 across 6 tasks, which can open 240 client connections. The brief says max_connections is 200, and DatabaseConnections is 198 against an alarm at 180. CPU is 22% and freeable memory is still about 2.1 GiB. That reserved-slot error is on 5 lines. `checkout_app` is not a superuser, so those reserved slots are not usable by the service.
   Discard this if SHOW max_connections returns a value higher than 200, or if pg_stat_activity shows the sessions belong to a different database or a job that started before the deploy.

2. Tasks are stuck holding a full pool, so checkouts fail even though the database process is up.
   Evidence: the 14:06 warning has active=40 and max=40, then POST /v1/checkout fails with a 3 second pool wait, and the load balancer records 500. That is the application failing to borrow a connection, not a refused TCP connection to a stopped host.
   Discard this if the pool metrics show idle connections and the 500s have a different exception.

3. Less likely: an RDS crash or a failover.
   Evidence against it: no failover is recorded, write latency is 0.001 seconds, and the error text is a slot refusal rather than "the database system is starting up" or a connection timeout.
   A reboot of checkout-db would drop the current sessions and the same pool size would fill the limit again.

## Suggested remediation

These commands are suggestions only. They were not executed.

Run them one at a time, from a role that can read CloudWatch, RDS, and ECS. Do not pipe this report into a shell.

1. Confirm the connection count and the instance state before changing anything.

```bash
aws cloudwatch get-metric-statistics \
  --region us-east-1 \
  --namespace AWS/RDS \
  --metric-name DatabaseConnections \
  --dimensions Name=DBInstanceIdentifier,Value=checkout-db \
  --start-time 2026-12-04T13:40:00Z \
  --end-time 2026-12-04T14:30:00Z \
  --period 60 \
  --statistics Maximum
```

```bash
aws rds describe-db-instances \
  --region us-east-1 \
  --db-instance-identifier checkout-db \
  --query 'DBInstances[0].{Class:DBInstanceClass,Status:DBInstanceStatus,Endpoint:Endpoint.Address}'
```

2. See who holds the sessions. This needs a database login, not the AWS CLI. Read only.

```bash
# suggestion only, from a host that can reach checkout-db, as a role allowed to inspect sessions
psql "host=checkout-db.abc123.us-east-1.rds.amazonaws.com dbname=checkout user=checkout_admin sslmode=require" \
  -c "SELECT usename, state, count(*) FROM pg_stat_activity GROUP BY 1, 2 ORDER BY 3 DESC;" \
  -c "SHOW max_connections;"
```

3. Roll the pool change back. Preferred fix: redeploy the previous task definition (checkout-api:57, image 2.14.2) or ship 2.14.3 again with DB_POOL_SIZE=10. Do not reboot the RDS instance as the first step. CPU and memory do not say it is sick, and a reboot does not change the pool size.

```bash
aws ecs update-service \
  --region us-east-1 \
  --cluster checkout \
  --service checkout-api \
  --task-definition checkout-api:57 \
  --force-new-deployment
```

4. After the new tasks are healthy, confirm DatabaseConnections is back under the alarm (180) and that POST /v1/checkout is not returning 500. A later change can add RDS Proxy or raise max_connections. That is not the step that stops this page.

## Stakeholder update

Checkout is failing for some customers because the database is refusing new connections. The database itself is up. We have not lost orders that already completed.

A release at 14:02 UTC raised how many connections each copy of checkout opens. Together those copies used up the database's connection limit. Customers can see checkout errors until we put the previous connection setting back. This is incident INC-2026-1204-014.

We are rolling that release's connection setting back. We are not restarting the database. The next update will be in 15 minutes, or sooner if checkout starts succeeding again.

## Appendix: log_parser output

This digest was produced by the log_parser tool in this process, before the crew started. The log analyst can call the same tool again.

```text
lines: 11
errors: 8
warnings: 2
unparsed: 0
first: 2026-12-04T14:02:11Z
last: 2026-12-04T14:12:01Z
by_level: ERROR=8, INFO=1, WARN=2
by_source: checkout-api=8, alb=1, ecs=1, rds-log=1
top_messages:
- 3x sqlalchemy.exc.OperationalError: FATAL: remaining connection slots are reserved for non-replication superuser connections
- 1x Deployed checkout-api:2.14.3 task definition checkout-api:58 DB_POOL_SIZE=40 desired count 6
- 1x FATAL: remaining connection slots are reserved for non-replication superuser connections
- 1x healthcheck /ready returned 503 after 2.0s: database
- 1x pool checkout_app waited 1.2s for a connection (active=40, max=40) host=10.0.4.21
timeline:
- 2026-12-04T14:06:02Z WARN checkout-api pool checkout_app waited 1.2s for a connection (active=40, max=40) host=10.0.4.21
- 2026-12-04T14:08:11Z ERROR checkout-api sqlalchemy.exc.OperationalError: FATAL: remaining connection slots are reserved for non-replication superuser connections
- 2026-12-04T14:08:40Z ERROR checkout-api sqlalchemy.exc.OperationalError: FATAL: remaining connection slots are reserved for non-replication superuser connections
- 2026-12-04T14:09:05Z ERROR checkout-api sqlalchemy.exc.OperationalError: FATAL: remaining connection slots are reserved for non-replication superuser connections
- 2026-12-04T14:09:18Z ERROR rds-log FATAL: remaining connection slots are reserved for non-replication superuser connections
- 2026-12-04T14:10:02Z ERROR checkout-api psycopg.OperationalError: connection failed: FATAL: remaining connection slots are reserved for non-replication superuser connections
- 2026-12-04T14:10:44Z WARN checkout-api healthcheck /ready returned 503 after 2.0s: database
- 2026-12-04T14:11:12Z ERROR checkout-api request_id=9f2c POST /v1/checkout 500: could not obtain connection within 3.0s
- 2026-12-04T14:11:40Z ERROR checkout-api request_id=a11b POST /v1/checkout 500: could not obtain connection within 3.0s
- 2026-12-04T14:12:01Z ERROR alb target 10.0.4.21:8080 response 500 for POST /v1/checkout
```

---
Generated by the Cloud Incident Triage Crew in mock mode.
The model string was `mock/incident-triage`.
Log counts come from the log_parser tool.
