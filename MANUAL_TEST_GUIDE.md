# NetPulse 2.0 — Manual Local Verification

Use a temporary database for a fresh demo. Do not delete or replace an existing V2/V1 database to run this guide.

## 1. Start the backend

In Terminal 1 (project root):

```powershell
.\.venv\Scripts\Activate.ps1
$env:NETPULSE_DB_V2_PATH = (Join-Path (Get-Location) "netpulse2_demo.db")
$env:NETPULSE_ENROLLMENT_TOKEN_SECRET = "<LONG_RANDOM_SECRET>"
$env:NETPULSE_DASHBOARD_TOKEN = "<LONG_RANDOM_DASHBOARD_TOKEN>"
python -m uvicorn server.main_v2:app --host 0.0.0.0 --port 8000
```

Confirm the startup output shows the exact `netpulse2_demo.db` path and a schema version. Check `http://127.0.0.1:8000/api/v2/health`.

## 2. Start the dashboard

In Terminal 2:

```powershell
cd dashboard
npm ci
npm run dev
```

Open `http://localhost:5173`.

Sign in with the `NETPULSE_DASHBOARD_TOKEN` configured in Terminal 1.

## 3. Issue a token and start the agent

In Terminal 3, issue an enrollment token using `SERVER_SETUP_WINDOWS.md`, then:

```powershell
cd "<PROJECT_ROOT>"
.\.venv\Scripts\Activate.ps1
$env:NETPULSE_AGENT_ID = "agent-local-01"
$env:NETPULSE_SERVER_URL = "http://127.0.0.1:8000"
$env:NETPULSE_ENROLLMENT_MODE = "token"
$env:NETPULSE_ENROLLMENT_TOKEN = "<ONE_TIME_TOKEN>"
$env:NETPULSE_CPU_INTERVAL = "3"
$env:NETPULSE_MEMORY_INTERVAL = "3"
$env:NETPULSE_NETWORK_INTERVAL = "3"
$env:NETPULSE_PROBE_INTERVAL = "8"
$env:NETPULSE_DISK_INTERVAL = "10"
$env:NETPULSE_PROCESS_INTERVAL = "10"
python -m agent_v2.main
```

## 4. Verify API responses

In Terminal 4:

```powershell
$hostId = "agent-local-01"
Invoke-RestMethod "http://127.0.0.1:8000/api/v2/hosts" | ConvertTo-Json -Depth 8
Invoke-RestMethod "http://127.0.0.1:8000/api/v2/hosts/$hostId/metrics?metric_id=cpu.total" | ConvertTo-Json -Depth 8
Invoke-RestMethod "http://127.0.0.1:8000/api/v2/hosts/$hostId/metrics?metric_id=mem.used_pct" | ConvertTo-Json -Depth 8
Invoke-RestMethod "http://127.0.0.1:8000/api/v2/hosts/$hostId/metrics?metric_id=disk.used_pct" | ConvertTo-Json -Depth 8
Invoke-RestMethod "http://127.0.0.1:8000/api/v2/hosts/$hostId/processes" | ConvertTo-Json -Depth 8
Invoke-RestMethod "http://127.0.0.1:8000/api/v2/hosts/$hostId/interfaces" | ConvertTo-Json -Depth 8
```

Expected: host appears in the list; metric responses contain non-empty `points`; process endpoint returns the latest process snapshot after its configured interval; interfaces appears after inventory collection.

## 5. Verify SQLite schema (read-only)

```powershell
python -c "import sqlite3; c=sqlite3.connect('netpulse2_demo.db'); print(c.execute('PRAGMA table_info(process_snapshots)').fetchall()); print('process rows:', c.execute('SELECT COUNT(*) FROM process_snapshots').fetchone()[0]); print('metric rows:', c.execute('SELECT COUNT(*) FROM metrics').fetchone()[0]); c.close()"
```

The `process_snapshots` table must contain `threads`, `start_time`, and `cmdline`. Existing rows must remain after an upgrade migration.

## 6. Verify dashboard

- Overview shows the enrolled host and persisted KPI values.
- Hosts page lists the host and current heartbeat state.
- Host detail displays available CPU/memory/disk/network/latency series, latest processes, and interface inventory. The `Disk (max)` KPI should match the highest latest `disk.used_pct` value across mounted partitions; it may be empty until the first disk collection arrives.
- Network health displays the latest persisted network/probe metric samples.
- Settings opens with the persisted timezone (`Asia/Kolkata` by default); confirm timestamps are displayed in IST. Changing a supported setting and saving should persist it across a refresh.
- Alerts/events show evaluator-generated or event-based records, or a truthful empty state when no rule has fired.
- Remote Management remains monitoring-only unless Windows JEA was separately provisioned and enabled. JEA is experimental and not covered by this baseline verification guide.
- Diagnostics may be empty because the agent currently writes probe metric points; it does not automatically populate every diagnostics/probe-history table.

## 7. Disconnect/recovery check

Press `Ctrl+C` in the agent terminal. Wait longer than the configured heartbeat timeout and refresh the host list. Start the agent again; it should reuse the saved credential and the server should receive new metrics/heartbeats. Host state is based on backend heartbeat processing; do not infer a physical network fault from a stale status alone.

## Test commands

```powershell
python -m compileall -q server agent_v2
python -m pytest tests -q
cd dashboard
npm ci
npm run build
npm test
```
