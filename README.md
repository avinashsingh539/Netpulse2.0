# NetPulse 2.0

NetPulse 2.0 is a local-first infrastructure and network observability application. A central FastAPI service receives authenticated measurements from lightweight Windows/Linux agents, stores telemetry in SQLite, and exposes live fleet, host, process, and network data to a React dashboard.

> **Status: staging/demo ready for a controlled private network; not production hardened.** See the security and deployment limitations below before exposing the service beyond a trusted lab.

Start with [SERVER_SETUP_WINDOWS.md](./SERVER_SETUP_WINDOWS.md) and [AGENT_SETUP_WINDOWS.md](./AGENT_SETUP_WINDOWS.md). Optional Windows JEA setup is documented in [docs/JEA_Local_Test_Guide.md](./docs/JEA_Local_Test_Guide.md).

> **Active V2 entry points:** `server.main_v2:app` and `python -m agent_v2.main`. The older V1 modules (`server.main` and `agent`) remain in the repository for reference/compatibility; do not mix V1 and V2 environment variables or databases during a V2 run.

## Architecture

```text
Monitoring agents (one per host)
  ├─ CPU / per-core CPU
  ├─ Memory / disk / network throughput
  ├─ Gateway / DNS / external reachability probes
  ├─ Process snapshots and interface inventory
  └─ Authenticated batches + local retry buffer
                │ HTTP /api/v2/*
                ▼
FastAPI V2 service
  ├─ Dashboard login and one-time agent enrollment
  ├─ Per-agent credential validation
  ├─ Metric/process/inventory ingestion
  ├─ Fleet, host, alert, incident and diagnostics read APIs
  └─ Additive SQLite schema migrations
                │
                ▼
SQLite V2 database (WAL)
                │ same-origin /api proxy
                ▼
React + TypeScript + Vite dashboard
  ├─ Fleet overview and host inventory
  ├─ Host detail, metric charts and process snapshot
  ├─ Live monitoring and network health
  ├─ Alerts, event history and diagnostics
  ├─ Persisted settings and timezone-aware display
  ├─ Experimental Windows JEA remote administration
  └─ Dark/light appearance
```

## Requirements

- Windows 10/11 or Linux
- Python 3.11 or newer
- Node.js 20.19+, 22.12+, or 24+ and npm
- Network access between agents and the server for multi-host monitoring

## 1. Install dependencies (Windows PowerShell)

From the extracted project root:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

cd dashboard
npm ci
cd ..
```

If PowerShell blocks activation for the current session, use:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

## 2. Start the backend (Terminal 1)

Set strong, private secrets. Do not reuse the example values below for a shared network:

```powershell
cd "<PATH_TO_NETPULSE_PROJECT>"
.\.venv\Scripts\Activate.ps1

$env:NETPULSE_DB_V2_PATH = (Join-Path (Get-Location) "netpulse2.db")
$env:NETPULSE_ENROLLMENT_TOKEN_SECRET = (python -c "import secrets; print(secrets.token_urlsafe(48))")
$env:NETPULSE_DASHBOARD_TOKEN = (python -c "import secrets; print(secrets.token_urlsafe(32))")

python -m uvicorn server.main_v2:app --host 0.0.0.0 --port 8000
```

**Keep the values printed/generated in this PowerShell session available**: the dashboard login step needs the same `NETPULSE_DASHBOARD_TOKEN`. For convenience, you may set your own long random values instead of generating them each time. They must remain the same across backend restarts if you want existing tokens/agent credentials to continue working.

On startup, the server prints the exact V2 database path and schema version. Open:

- API health: `http://127.0.0.1:8000/api/v2/health`
- API docs: `http://127.0.0.1:8000/docs`

SQLite schema migrations are additive and run at server startup. The application does not drop/recreate tables as part of this migration path.

## 3. Start the dashboard (Terminal 2)

```powershell
cd "<PATH_TO_NETPULSE_PROJECT>\dashboard"
npm run dev
```

Open `http://localhost:5173` and sign in with the `NETPULSE_DASHBOARD_TOKEN` configured for the backend. The Vite server proxies `/api` calls to the backend at `http://127.0.0.1:8000`.

For another computer on the LAN, open `http://<SERVER_LAN_IP>:5173` from that computer. The Vite development server is for local development/demo use, not a hardened public deployment server.

## 4. Create a one-time agent enrollment token

Use **Terminal 3** (or another PowerShell window). Set `$dashboardToken` to the exact value used for `NETPULSE_DASHBOARD_TOKEN` in Terminal 1:

```powershell
$dashboardToken = "<THE_SAME_NETPULSE_DASHBOARD_TOKEN>"

$login = Invoke-RestMethod `
  -Uri "http://127.0.0.1:8000/api/v2/auth/login" `
  -Method POST `
  -ContentType "application/json" `
  -Body (@{ token = $dashboardToken } | ConvertTo-Json)

$enrollment = Invoke-RestMethod `
  -Uri "http://127.0.0.1:8000/api/v2/enroll/token" `
  -Method POST `
  -Headers @{ "x-dashboard-token" = $login.session_token } `
  -ContentType "application/json" `
  -Body (@{ host_id = "agent-local-01"; max_uses = 1; ttl_hours = 24 } | ConvertTo-Json)

$enrollment
```

Copy the returned `enrollment_token` into the next step. It is single-use by default and expires after the configured TTL.

## 5. Start the agent (Terminal 3)

For an agent on the same laptop:

```powershell
cd "<PATH_TO_NETPULSE_PROJECT>"
.\.venv\Scripts\Activate.ps1

$env:NETPULSE_AGENT_ID = "agent-local-01"
$env:NETPULSE_SERVER_URL = "http://127.0.0.1:8000"
$env:NETPULSE_ENROLLMENT_MODE = "token"
$env:NETPULSE_ENROLLMENT_TOKEN = "<ENROLLMENT_TOKEN_FROM_STEP_4>"

python -m agent_v2.main
```

For a second laptop, change `NETPULSE_AGENT_ID` to a unique ID and set `NETPULSE_SERVER_URL` to the server laptop's LAN address, for example `http://192.168.1.50:8000`. The server must be listening on `0.0.0.0:8000` and Windows Firewall must allow inbound TCP port 8000. Use a separate enrollment token for each new host.

The agent stores its device credential under `.netpulse_agent/` with restrictive local file permissions/ACLs. On subsequent launches, the saved credential is validated and reused; a new enrollment token is only needed for first enrollment or re-enrollment after a credential is revoked/invalidated.

## 6. Verify live data

After the agent starts, wait for at least one collection cycle (process and disk intervals are longer than CPU/memory intervals). In another PowerShell window:

```powershell
Invoke-RestMethod "http://127.0.0.1:8000/api/v2/hosts" | ConvertTo-Json -Depth 8
Invoke-RestMethod "http://127.0.0.1:8000/api/v2/hosts/agent-local-01/metrics?metric_id=cpu.total" | ConvertTo-Json -Depth 8
Invoke-RestMethod "http://127.0.0.1:8000/api/v2/hosts/agent-local-01/processes" | ConvertTo-Json -Depth 8
```

Replace `agent-local-01` with the host ID used in the agent terminal. Confirm the metric `points` array and process response contain data. A successful `202 Accepted` batch acknowledgement alone does not prove that every dashboard query is returning data.

## Dashboard sections

- **Overview:** fleet counts, host status, most recent persisted alerts.
- **Hosts:** searchable/filterable enrolled host inventory.
- **Host detail:** time-series for CPU, memory, disk, network and latency; a **Disk (max)** KPI showing the highest latest utilization across mounted partitions; latest process snapshot; network interfaces.
- **Subnets:** subnet inventory and associated hosts.
- **Live monitoring:** auto-refreshing metric charts for a selected host.
- **Network health:** latest throughput, latency, loss, gateway and DNS metric samples.
- **Alerts / Events:** persisted alert and incident records.
- **Diagnostics:** persisted diagnostic records; empty state is expected until a producer/rule writes diagnostic rows.
- **Settings:** edits and persists supported server settings, including the display timezone (default `Asia/Kolkata`, IST), monitoring and alert settings, notification channels, agent management, and security/data information.
- **Remote Management:** experimental Windows JEA status and approved remote actions. Hosts remain monitoring-only until JEA is explicitly provisioned and enabled; this feature is not release-verified.

Database timestamps remain UTC epoch milliseconds; the configured IANA timezone controls display formatting. Do not add a +05:30 offset to stored timestamps.

## Configuration reference

| Variable | Purpose |
|---|---|
| `NETPULSE_DB_V2_PATH` | SQLite V2 database path; defaults to `netpulse2.db` under project root |
| `NETPULSE_ENROLLMENT_TOKEN_SECRET` | Required server-side gate for enrollment-token issuance and validation; keep it private |
| `NETPULSE_DASHBOARD_TOKEN` | Secret used to log in and issue enrollment tokens |
| `NETPULSE_DASHBOARD_SESSION_TTL_SECONDS` | Dashboard session lifetime in seconds (default `3600`) |
| `NETPULSE_AGENT_TOKEN` | Optional fallback shared agent token; normal V2 enrollment uses per-device credentials |
| `NETPULSE_AGENT_ID` | Unique ID for the current agent host |
| `NETPULSE_SERVER_URL` | V2 backend base URL for the agent |
| `NETPULSE_ENROLLMENT_MODE` | `token` to enroll/re-enroll; `none` disables enrollment handling and is not the recommended secured setup |
| `NETPULSE_ENROLLMENT_TOKEN` | One-time token for the current agent |
| `NETPULSE_CPU_INTERVAL`, `NETPULSE_MEMORY_INTERVAL`, `NETPULSE_NETWORK_INTERVAL` | Collector intervals in seconds |
| `NETPULSE_PROBE_INTERVAL`, `NETPULSE_DISK_INTERVAL`, `NETPULSE_PROCESS_INTERVAL` | Probe/disk/process collection intervals in seconds |
| `NETPULSE_HEARTBEAT_TIMEOUT_SECONDS` | Server heartbeat freshness timeout (default `45`; minimum `15`) |
| `NETPULSE_EXTERNAL_HOST`, `NETPULSE_EXTERNAL_PORT` | TCP reachability target for the internet check (default `1.1.1.1:443`) |
| `NETPULSE_BATCH_SIZE`, `NETPULSE_BATCH_TIMEOUT`, `NETPULSE_QUEUE_SIZE` | Ingestion buffer behavior |
| `NETPULSE_LOG_LEVEL` | Agent log level (`DEBUG`, `INFO`, `WARNING`, `ERROR`) |

`.env.example` is a reference template, not an automatically loaded root configuration file. The FastAPI server and agent read process environment variables. Vite loads its own `.env*` files from the `dashboard/` directory; for the documented PowerShell workflow, the dashboard uses same-origin `/api` requests and needs no `VITE_API_BASE` override. Never put real secrets in the example file or commit a local `.env` file.

## Data safety and backups

- The repository does not track local databases or device credentials.
- Stop the backend before manually copying a SQLite database file.
- To keep an existing V2 database, point `NETPULSE_DB_V2_PATH` at that exact file; do not point it at a new empty path if you expect its data.
- Before schema upgrades on an important database, make a separate backup copy while the backend is stopped. Never delete the V1 database or V1 backup as part of V2 startup.
- `.netpulse_agent/`, local `.env*` files (except the committed `.env.example` template), SQLite databases and journal files, virtual environments, `node_modules`, and generated build output are excluded from Git by default.

## Testing

From project root:

```powershell
.\.venv\Scripts\Activate.ps1
python -m compileall -q server agent_v2
python -m pytest tests -q
```

Frontend:

```powershell
cd dashboard
npm ci
npm run build
npm test
```

## Known limitations / honest verification boundary

- The source includes both V1 and V2 modules; use the V2 entry points documented above.
- The diagnostics and probe-history endpoints read persisted `diagnostics` / `probe_results` tables. The current agent primarily emits canonical probe metric points; those tables may remain empty unless an additional diagnostics/probe-result producer is enabled. The Network Health page reads the persisted metric points instead.
- A background alert engine evaluates seeded/configured rules and records alert/event transitions. Review the enabled rules, thresholds, and grace periods for your environment; this is not a substitute for a production incident-management service.
- Retention policy durations are documented in the V2 source as constants, but a scheduled retention-deletion worker is not enabled in this build. Plan and test database retention/compaction before long-running production use.
- Host freshness is derived when fleet/host data is read: `online` inside the heartbeat timeout, `stale` up to three times that timeout, and `offline` after that; a host without a heartbeat is `unknown`. This is telemetry freshness, not proof that the physical network link is down.
- The Vite development server and read APIs are intended for a trusted local/demo network only. Dashboard login does not currently enforce a full user/session authorization layer on every read API. Do not expose ports 8000/5173 directly to the public internet.
- Optional Windows JEA remote management is experimental and has not been validated for release. Its installer changes WinRM/JEA settings and enables unencrypted HTTP by default; the included local test runner's control flow is currently incorrect. Do not run these scripts or enable remote actions until the implementation has been security-reviewed, repaired, and tested in an isolated environment.
- The browser dashboard depends on the V2 API and real agent data; it does not substitute mock data when the backend is unavailable.
- HTTPS/TLS, multi-user dashboard authorization/roles, production service management, central secrets management, and a hardened deployment are outside this local prototype.
- A real second-computer LAN test and Windows-specific credential ACL behavior must be verified on the target Windows machines before wider deployment.
