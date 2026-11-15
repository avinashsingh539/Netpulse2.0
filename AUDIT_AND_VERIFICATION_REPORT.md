# NetPulse 2.0 — Audit and Verification Report

> **Historical snapshot:** This report records an earlier audit of an uploaded ZIP in an isolated working copy. Its test results and point-in-time limitations are not claims about the current worktree. Subsequent work added persisted settings and IST display, fixed the per-partition Disk (max) KPI, and updated the dashboard; use the current [README](./README.md) and setup guides as the source of truth.

## Scope

This report covers the uploaded `Netpulse-netpulse-v2.zip` source, audited and modified in a separate working copy. The original uploaded archive was not modified. No active user database was included in the uploaded archive or used for the end-to-end test; the verification run used a disposable temporary SQLite database.

## Main fixes

### Backend and database

- Added an additive, idempotent V2 database migration for legacy `process_snapshots` tables. It adds missing `threads`, `start_time`, and `cmdline` fields without dropping the table or existing rows.
- Aligned process ingestion and process-query code with the persisted schema.
- Added/maintained V2 read APIs for alerts, incidents, diagnostics, probes, logs, interfaces, partitions, hosts, and metrics.
- Corrected metric queries to return the most recent requested samples in chronological order.
- Corrected aggregate/rollup column mapping and cumulative disk I/O aggregation.
- Improved enrollment by creating a pending host record before issuing its FK-constrained enrollment token, consuming enrollment tokens atomically, and rotating the prior host credential on re-enrollment.
- Corrected interface and disk-partition inventory handling to update existing records rather than creating duplicates on every poll.
- Derived host freshness from its last heartbeat: online within the configured timeout, stale up to three times the timeout, offline after that, and unknown when no heartbeat exists.

### Agent and collectors

- Fixed package-relative configuration import and the async enrollment startup flow.
- Improved Windows signal handling and orderly shutdown/drain behavior.
- Made saved credential persistence fail closed when restrictive permissions cannot be established.
- Fixed per-core CPU collection to use per-core CPU percentages.
- Fixed network throughput delta calculation and network-interface dimensions.
- Replaced the unsupported `psutil.ping` call with supported OS ping/socket probes and gateway discovery rather than a hard-coded gateway.
- Added the missing `aiohttp` runtime dependency to `requirements.txt`.
- Kept the default agent entry point as `python -m agent_v2.main`.

### Dashboard

- Replaced placeholder/V1 page wiring with the real V2 page routes.
- Added the missing TanStack Query provider.
- Configured Vite to bind for LAN demos and proxy same-origin `/api` requests to the FastAPI server.
- Connected fleet, host, metrics, process, interface, partition, network, alerts, events, and diagnostics views to the V2 API.
- Added explicit loading, empty, and error states rather than substituting mock telemetry when the backend is unavailable.
- Added host detail views for per-core CPU, processes, interfaces, and disk partitions.
- Removed 128 stale compiled `.js`/`.d.ts` copies that could take precedence over edited TypeScript/TSX modules during Vite resolution.

### Documentation and packaging

- Rewrote the README and Windows server/agent/manual test guides for the V2 entry points and local/LAN setup.
- Corrected `.env.example` to identify it as a reference template rather than claiming the backend/agent automatically load the root `.env` file.
- Documented the operational boundaries observed in that historical snapshot: no automated retention-deletion worker, diagnostics/probe-result tables may remain empty, settings were informational at the time, and the dev server/read APIs were for a trusted demo network.

## Verification results

| Check | Result | Notes |
|---|---|---|
| Python unit/integration test suite | **45 passed** | Executed with a temporary `aiosqlite` compatibility shim because the package was not installed in the isolated audit runtime and package download was unavailable. The project requirements include the real `aiosqlite` dependency. |
| Python bytecode compilation | **Passed** | `python -m compileall -q server agent_v2` |
| TypeScript/TSX syntax parsing | **64 files parsed; 0 syntax errors** | Parse-only check with globally installed TypeScript 5.8.3; not a full typecheck. |
| Legacy SQLite migration reproduction | **Passed** | Old `process_snapshots` table migrated twice; required columns appeared and existing row was retained. |
| Live local HTTP/agent integration | **Passed with environment caveat** | Disposable DB; backend + real V2 agent process; enrollment, metrics POSTs, process POSTs, host query, CPU/memory metrics query and process query succeeded. |
| Persisted telemetry in disposable DB | **Verified** | 15 metric rows, 10 process rows, 1 interface inventory row, 3 ingest batches. Process table has `threads` and `start_time`. |
| Agent shutdown | **Passed** | Scheduler stopped, ingestor session closed, and agent exited cleanly. |
| npm install / Vite production build | **Not verified** | npm registry DNS/network access failed (`EAI_AGAIN`); a complete dependency install could not be obtained in the audit environment. |
| Browser UI runtime | **Not verified** | No complete frontend install/build was possible, so no claim of browser acceptance is made. |
| Windows-specific ACL behavior | **Not verified on Windows** | Credential code is designed to use restrictive Windows ACLs and fail closed, but target-machine behavior still needs confirmation. |
| Physical second-laptop LAN test | **Not performed** | Requires the user's Windows machines and LAN. |
| Retention cleanup and alert-rule automation | **Not implemented/verified** | Durations/constants or display pages do not imply a running cleanup/evaluation service. |

### Live integration details

The live test used a temporary DB under the system temp directory, not a user's existing database. It observed:

- Dashboard login: HTTP 200.
- Enrollment token issuance: HTTP 201.
- An intentionally stale saved credential was rejected with HTTP 401, after which token re-enrollment succeeded with HTTP 200.
- Process snapshot submissions: HTTP 202.
- Metric batch submissions: HTTP 202.
- Interface inventory submission: HTTP 201.
- Host list, CPU metric, memory metric, and process query: HTTP 200 with non-empty responses.

The first `401` was part of the stale-credential recovery path in the disposable test. The subsequent re-enrollment and telemetry submissions succeeded.

## Important limitations before wider deployment

1. Run `npm ci`, `npm run build`, and `npm test` from `dashboard/` on the target machine with internet/package access. A syntax parse alone cannot guarantee TypeScript type correctness or runtime rendering.
2. Verify the Windows credential ACL path on the target Windows laptop.
3. Run the documented two-laptop test and check Windows Firewall/network profile behavior.
4. Add and test an automated alert-rule evaluator before depending on alert pages for incident detection.
5. Implement and test scheduled retention cleanup and database maintenance before long-running production use.
6. Add TLS, dashboard read authorization/roles, deployment hardening, and secrets management before exposing the service beyond a trusted lab network.
7. Probe metric points are stored as metrics; `probe_results`/`diagnostics` records may remain empty until corresponding producers are added.

## Data safety

- This package intentionally excludes SQLite databases, WAL/SHM files, local agent credentials, `.env` secrets, virtual environments, `node_modules`, generated EXEs, build output, caches, and runtime logs.
- The migration path is additive and does not drop/recreate `process_snapshots`.
- Keep independent backups of any existing V1/V2 database before pointing the updated server at it.
