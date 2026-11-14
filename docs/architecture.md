# NetPulse Architecture Notes

## Request flow

1. Agent reads local interface information and operating-system counters.
2. Agent runs gateway probe and DNS lookup.
3. Agent sends a timestamped JSON report with an authentication token.
4. FastAPI validates the schema and token.
5. Server updates device last-seen information and inserts the raw report into SQLite.
6. Rule engine generates evidence-based diagnostic recommendations.
7. Server records diagnostic events with a five-minute duplicate-suppression window per device/rule.
8. Dashboard/API clients query device records, latest reports, and events.

## Failure semantics

A missing heartbeat means no report arrived within the expected period. It does not establish the root cause. A failed ICMP probe can result from filtering as well as reachability problems. Diagnosis should combine independent observations and present uncertainty explicitly.

## Scale planning

At 200 agents and one report every five seconds, the nominal arrival rate is 40 reports/second. FastAPI's asynchronous endpoints help handle concurrent network requests, but actual capacity depends on request size, database write contention, diagnostic work, hardware, and polling frequency. Benchmark before claiming support for a target fleet. For larger deployments, evaluate PostgreSQL, batching, background processing, and rate limits.

## Retention

The prototype deletes raw reports older than seven days on an hourly cleanup loop and after report ingestion. Events are kept separately. If longer-term trend analysis is required, implement hourly/daily aggregates before deleting old raw rows.
