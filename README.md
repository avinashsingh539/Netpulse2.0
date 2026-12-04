# NetPulse 2.0

**Remote Network & System Monitoring Platform**

> Lightweight agent-based telemetry · FastAPI backend · React dashboard · Windows/Linux

[![Python](https://img.shields.io/badge/Python-3.11+-blue?logo=python&logoColor=white)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![React](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)](https://react.dev)
[![TypeScript](https://img.shields.io/badge/TypeScript-7-3178C6?logo=typescript&logoColor=white)](https://typescriptlang.org)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](./LICENSE)
[![Status: Demo Ready](https://img.shields.io/badge/Status-Demo%20Ready-green)](./README.md)

---

## Overview

NetPulse 2.0 is a **local-first infrastructure observability platform**. A Python agent runs on each monitored host, collects OS-level and network metrics at configurable intervals, batches them locally, and pushes them to a central FastAPI server over HTTP. A React + TypeScript dashboard displays live and historical data across all enrolled hosts from a single browser window.

The platform targets **college lab networks and small private networks** where there is currently no visibility into resource usage, connectivity health, or connectivity faults — and where issues are discovered reactively, one machine at a time.

> **Status:** Staging/demo ready for a controlled private network. See [Known Limitations](#known-limitations) before exposing beyond a trusted lab.

---

## Problem Statement

In a college lab or small office environment:

- Every machine is a **black box** — no visibility into CPU spikes, disk exhaustion, or dropped network.
- Issues are **discovered reactively**, minutes or hours after the event. No log. No trend. No root cause.
- Manual inspection requires **physical or RDP access** to each node individually.
- There is **no single pane** to compare resource usage across all machines simultaneously.

NetPulse solves this by deploying a lightweight background agent on each host that pushes standardised metrics to a central server every 3–10 seconds.

---

## Key Features

| Feature | Detail |
|---|---|
| **Multi-host fleet monitoring** | One dashboard for all enrolled hosts |
| **CPU / memory / disk / network charts** | Per-host time-series with ECharts |
| **Per-core CPU heatmap** | Individual core utilisation grid |
| **Network probes** | Gateway latency, packet loss, jitter, DNS, internet check |
| **Process snapshots** | Top consumers — privacy filtered (no cmdline, no credentials) |
| **Network interface inventory** | Type, MAC, IP, subnet CIDR auto-discovery |
| **Alert rules engine** | Configurable metric thresholds with severity and grace periods |
| **Windows Event Log ingestion** | System, Application, WHEA channels |
| **Offline store-and-forward** | Local ring buffer; no data loss on transient server unavailability |
| **Diagnostic engine** | Evidence-based checks with actionable ranked recommendations |
| **Configurable settings** | Timezone, thresholds, retention, notification channels |
| **Experimental JEA** | Windows-only constrained remote administration (opt-in) |

---

## Architecture

```
┌─────────────────────────────────────────────────────────┐
│          MONITORED HOSTS (Windows / Linux)               │
│                                                          │
│  Agent v2  (Python 3.11)                                 │
│  ┌──────────┬──────────┬──────────┬────────────────┐    │
│  │  cpu.py  │memory.py │ disk.py  │  network.py    │    │
│  │probes.py │process.py│win_events│  scheduler     │    │
│  └──────────┴──────────┴──────────┴────────────────┘    │
│         │  Ring Buffer (async, store-and-forward)        │
│         │  Ingestor → HTTP POST /api/v2/*                │
└─────────┼───────────────────────────────────────────────┘
          │  HTTP  (per-device credential token)
          ▼
┌─────────────────────────────────────────────────────────┐
│          FASTAPI BACKEND  (server/main_v2.py)            │
│                                                          │
│  Auth & Enrollment  │  Metric Ingestion                  │
│  Alert Engine       │  Diagnostic Runs                   │
│  Fleet / Host APIs  │  Remote Management (JEA)           │
│  Settings           │  Subnet Discovery                  │
│                                                          │
│  SQLite V2 (WAL mode)  —  additive schema migrations     │
└─────────┬───────────────────────────────────────────────┘
          │  Same-origin /api proxy (Vite dev) or direct HTTP
          ▼
┌─────────────────────────────────────────────────────────┐
│          REACT DASHBOARD  (dashboard/src)                │
│                                                          │
│  React 19 + TypeScript + Vite + TanStack Query          │
│  ECharts · Tailwind CSS · Radix UI · Zustand            │
│                                                          │
│  Fleet Overview │ Device Detail │ Live Monitoring        │
│  Network Health │ Alerts │ Diagnostics │ Settings        │
└─────────────────────────────────────────────────────────┘
```

---

## Project Screenshots

![NetPulse Dashboard](images/dashboard.png)
*Main application dashboard — fleet overview with host status, alerts summary, and resource counters.*

![Hosts](images/hosts.png)
*Overall Hosts overview — cpu monitoring, Network, and CPU per core components and their top Processes running.*

![Live Monitoring](images/monitoring.png)
*Live system and network monitoring — CPU, memory, RX/TX throughput, latency, and packet loss.*

![Alerts](images/alerts.png)
*Alerts interface and results — realtime, timeouts,critical alerts.*

![Network Health](images/network.png)
*Agent running and connected to the backend - Network realtime health and status.*

---

## Technology Stack

<details>
<summary><strong>Backend (Python)</strong></summary>

| Package | Version | Purpose |
|---|---|---|
| Python | 3.11+ | Agent and server runtime |
| FastAPI | 0.115 | ASGI REST framework |
| Uvicorn | 0.30+ | ASGI server |
| aiosqlite | 0.20+ | Async SQLite driver |
| Pydantic v2 | 2.8+ | Schema validation |
| psutil | 6.0+ | OS metric collection |
| aiohttp | 3.10+ | Async HTTP client (agent) |
| httpx | 0.27+ | HTTP client for tests |
| pytest | 8.0+ | Test runner |
| tzdata | 2024.1+ | IANA timezone database |

</details>

<details>
<summary><strong>Agent (Python — same venv)</strong></summary>

- `psutil` — CPU, memory, disk, network counters
- `subprocess` — ping measurements (gateway/latency/loss)
- `socket` — DNS resolution, TCP internet check
- `winreg` — Windows adapter metadata (Windows only)
- `asyncio` — scheduler and concurrent collection

</details>

<details>
<summary><strong>Frontend (Node.js)</strong></summary>

| Package | Version | Purpose |
|---|---|---|
| React | 19 | UI framework |
| TypeScript | ~7 | Type safety |
| Vite | 8 | Build tool and dev server |
| Tailwind CSS | 4 | Utility-first styling |
| TanStack Query | 5 | Server state management |
| TanStack Table | 8 | Data tables |
| ECharts | 5 | Metric charts |
| Recharts | 3 | Additional chart types |
| Radix UI | — | Accessible UI primitives |
| Framer Motion | 14 | Animations |
| Zustand | 5 | Client state |
| date-fns | 4 | Date formatting |
| Vitest | 4 | Unit test runner |
| Playwright | 1.65 | E2E tests |

</details>

---

## How NetPulse Works

1. **Enrollment** — Admin generates a one-time enrollment token from the dashboard. Each agent uses it once to obtain a per-device HMAC credential stored locally with restricted file permissions.
2. **Collection** — The agent runs collectors on staggered intervals (CPU 5s, probes 10s, disk 30s, processes 60s). Each collector returns typed metric points.
3. **Buffering** — Points enqueue in an async ring buffer (max 1,000). If the server is unreachable, data is retained locally (store-and-forward).
4. **Ingestion** — The ingestor flushes batches to `POST /api/v2/metrics` every 30s or when 100 points accumulate, whichever comes first.
5. **Storage** — The backend validates the credential, stores raw points in SQLite, and updates the host's `last_seen` timestamp.
6. **Alerting** — The alert engine evaluates configured rules (threshold, duration, severity) against recent metric data.
7. **Display** — The dashboard polls the read APIs via TanStack Query and renders charts, KPI tiles, and status pills.

---

## Agent Architecture

```
agent_v2/
├── main.py          Entry point; JEA consent, credential setup, Agent.run()
├── core.py          Agent class; async lifecycle, task management, heartbeat
├── config.py        All settings from environment variables with defaults
├── scheduler.py     Asyncio-based task scheduler
├── buffer.py        Async ring buffer (store-and-forward)
├── ingestor.py      HTTP batch poster with retry/backoff
├── credentials.py   CredentialStore; enrollment and per-device auth
├── jea_consent.py   Windows JEA consent dialog (GUI)
├── jea_credential.py JEA operator credential retrieval
└── collectors/
    ├── base.py          BaseCollector; error isolation
    ├── cpu.py           psutil.cpu_percent — total and per-core
    ├── memory.py        psutil.virtual_memory, swap_memory
    ├── disk.py          psutil.disk_partitions, disk_usage, disk_io_counters
    ├── network.py       psutil.net_io_counters delta rates, net_if_stats
    ├── probes.py        ping (subprocess), DNS (socket), TCP internet check
    ├── processes.py     psutil.process_iter — privacy filtered
    └── windows_events.py WinRM Get-WinEvent with checkpoint tracking
```

---

## Metrics Collected

| Metric ID | Unit | Description |
|---|---|---|
| `cpu.total` | percent | Overall CPU utilisation |
| `cpu.core` | percent | Per-logical-core utilisation |
| `mem.used_pct` | percent | RAM used percentage |
| `mem.total` | bytes | Total installed RAM |
| `mem.swap.used` | percent | Swap space used percentage |
| `disk.used_pct` | percent | Volume used % (per mountpoint) |
| `disk.bytes` | bytes | Total volume size (per mountpoint) |
| `disk.io_read` | bytes | Cumulative disk reads since boot |
| `disk.io_write` | bytes | Cumulative disk writes since boot |
| `net.rx` | bytes_per_second | Receive throughput (per interface) |
| `net.tx` | bytes_per_second | Transmit throughput (per interface) |
| `net.interface_up` | boolean | Network interface link state |
| `probe.gateway` | boolean | Default gateway reachable |
| `probe.latency` | milliseconds | Mean RTT to default gateway |
| `probe.loss` | percent | Packet loss % (4 pings) |
| `probe.jitter` | milliseconds | Mean absolute RTT variation |
| `probe.dns` | boolean | DNS resolution of `example.com` |
| `internet.check` | boolean | TCP reachability to `1.1.1.1:443` |

Every point carries: `metric_id`, `value`, `unit`, `timestamp` (UTC epoch ms), `host_id`, and optional `dimensions` (e.g. `{interface: "Ethernet 2"}`).

---

## Dashboard

| Page | What it shows |
|---|---|
| **Overview** | Fleet counters, host status pills, most recent alerts |
| **Devices** | Searchable/filterable enrolled host inventory |
| **Device Detail** | CPU / memory / disk / network charts, per-core heatmap, process snapshot, interface list |
| **Fleet Overview** | Aggregate resource health across all hosts |
| **Subnets** | Auto-discovered subnet CIDRs and host assignments |
| **Live Monitoring** | Auto-refreshing metric charts for a selected host |
| **Network Health** | Latest probe samples: latency, loss, gateway, DNS, internet |
| **Alerts / Events** | Persisted alert records with acknowledge / silence / resolve actions |
| **Troubleshooting** | Diagnostic run results with severity-ranked recommendations |
| **Settings** | Timezone, monitoring thresholds, alert rules, notification channels, security info |
| **Remote Management** | Experimental JEA status and approved remote action triggers |

---

## Diagnostics

The diagnostic engine (`server/diagnostics.py`) applies structured evidence-based checks to collected data and returns ranked, actionable findings — not raw numbers.

**Categories:**

- `network` — Gateway probe, DNS resolution, interface link states, latency, packet loss
- `resource` — Sustained high CPU, memory pressure, disk high utilisation
- `windows` — WHEA hardware errors, disk health, critical Event Log entries
- `full` — All categories combined

**How to trigger a diagnostic run:**

```powershell
# POST via PowerShell (dashboard session required)
Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v2/diagnostic-runs" `
  -Method POST -ContentType "application/json" `
  -Headers @{ "x-dashboard-token" = $sessionToken } `
  -Body (@{ host_id = "agent-local-01"; category = "full" } | ConvertTo-Json)
```

**Findings include:** `severity` (info/warning/high), `code`, `title`, and a `recommendation` with specific troubleshooting steps.

---

## Settings

| Setting | Purpose |
|---|---|
| `display_timezone` | IANA timezone for all dashboard timestamps (default: `Asia/Kolkata`) |
| `dashboard_refresh_interval` | API poll interval in seconds |
| `alert_evaluation_interval` | How often alert rules are re-evaluated |
| `default_heartbeat_timeout` | Host freshness window override |
| `retention_raw_metrics_days` | Raw point retention (default: 30) |
| `retention_1m_aggregates_days` | 1-minute aggregate retention (default: 90) |
| `retention_1h_aggregates_days` | 1-hour aggregate retention (default: 365) |

Settings are persisted in SQLite and applied across dashboard sessions. Timezone only affects display formatting — stored timestamps remain UTC epoch milliseconds.

---

## Monitoring-Only Mode (Default)

All enrolled hosts operate in monitoring-only mode by default. This means:

**Permitted:** CPU, memory, disk, network metrics · gateway/DNS/internet probes · process snapshots (privacy filtered) · Windows Event Log · interface inventory · alerts · diagnostics

**Deliberately prevented without JEA:** remote code execution · process termination · service control · system restart/shutdown · cmdline/environment collection · screen/clipboard access

---

## Remote Management & JEA

> ⚠️ **Experimental — not release-validated.** Do not enable in production without a security review.

JEA (Just Enough Administration) is a Windows PowerShell Remoting feature that creates a constrained endpoint. Only explicitly approved NetPulse functions are callable — no arbitrary shell, no full admin privilege.

**Approved operations:** `Get-NetPulseComputerInfo`, `Get-NetPulseNetworkInfo`, `Get-NetPulseProcesses`, `Stop-NetPulseProcess`, `Get-NetPulseServices`, `Start/Stop/Restart-NetPulseService`, `Restart/Shutdown-NetPulseComputer`

**Security model:** Dedicated non-admin local account (`NetPulseJEAOperator`) · password in Windows Credential Manager only · Negotiate authentication · approved-function allow-list · critical-process protection list · full audit log

Setup guide: [`docs/JEA_Local_Test_Guide.md`](./docs/JEA_Local_Test_Guide.md)

---

## Installation Requirements

- Windows 10/11 or Linux
- **Python 3.11 or newer**
- **Node.js 20.19+, 22.12+, or 24+** and npm
- Network access between agents and the server for multi-host monitoring

---

## Backend Setup

```powershell
# 1. Create virtual environment
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

# 2. Set secrets (generate new values each session, or persist fixed values)
$env:NETPULSE_DB_V2_PATH = (Join-Path (Get-Location) "netpulse2.db")
$env:NETPULSE_ENROLLMENT_TOKEN_SECRET = (python -c "import secrets; print(secrets.token_urlsafe(48))")
$env:NETPULSE_DASHBOARD_TOKEN = (python -c "import secrets; print(secrets.token_urlsafe(32))")

# 3. Start the server
python -m uvicorn server.main_v2:app --host 0.0.0.0 --port 8000
```

Verify: `http://127.0.0.1:8000/api/v2/health`  
API docs: `http://127.0.0.1:8000/docs`

> **Keep the generated token values** — the same `NETPULSE_DASHBOARD_TOKEN` is used for dashboard login and agent enrollment. They must match across backend restarts.

---

## Agent Setup

**Step 1 — Generate an enrollment token** (requires a running backend):

```powershell
$dashboardToken = "<YOUR_NETPULSE_DASHBOARD_TOKEN>"

$login = Invoke-RestMethod `
  -Uri "http://127.0.0.1:8000/api/v2/auth/login" `
  -Method POST -ContentType "application/json" `
  -Body (@{ token = $dashboardToken } | ConvertTo-Json)

$enrollment = Invoke-RestMethod `
  -Uri "http://127.0.0.1:8000/api/v2/enroll/token" `
  -Method POST `
  -Headers @{ "x-dashboard-token" = $login.session_token } `
  -ContentType "application/json" `
  -Body (@{ host_id = "agent-local-01"; max_uses = 1; ttl_hours = 24 } | ConvertTo-Json)

$enrollment.enrollment_token   # Copy this value
```

**Step 2 — Start the agent:**

```powershell
.\.venv\Scripts\Activate.ps1

$env:NETPULSE_AGENT_ID = "agent-local-01"
$env:NETPULSE_SERVER_URL = "http://127.0.0.1:8000"
$env:NETPULSE_ENROLLMENT_MODE = "token"
$env:NETPULSE_ENROLLMENT_TOKEN = "<ENROLLMENT_TOKEN_FROM_STEP_1>"

python -m agent_v2.main
```

For a **second laptop**, change `NETPULSE_AGENT_ID` to a unique ID and `NETPULSE_SERVER_URL` to the server's LAN IP. Use a separate enrollment token per host.

After enrollment, the agent stores its credential in `.netpulse_agent/` with restricted ACLs. Subsequent launches reuse it without re-enrollment.

---

## Frontend Setup

```powershell
cd dashboard
npm ci
npm run dev
```

Open `http://localhost:5173` and sign in with the value of `NETPULSE_DASHBOARD_TOKEN`.

For LAN access from another machine: `http://<SERVER_LAN_IP>:5173`

---

## Environment Variables

<details>
<summary><strong>Backend variables</strong></summary>

| Variable | Purpose | Default |
|---|---|---|
| `NETPULSE_DB_V2_PATH` | SQLite V2 database path | `netpulse2.db` |
| `NETPULSE_ENROLLMENT_TOKEN_SECRET` | Gate for enrollment-token issuance | *(required)* |
| `NETPULSE_DASHBOARD_TOKEN` | Dashboard login secret | *(required)* |
| `NETPULSE_DASHBOARD_SESSION_TTL_SECONDS` | Session lifetime | `3600` |
| `NETPULSE_AGENT_TOKEN` | Optional legacy shared agent token | — |
| `NETPULSE_HEARTBEAT_TIMEOUT_SECONDS` | Host freshness window | `45` |

</details>

<details>
<summary><strong>Agent variables</strong></summary>

| Variable | Purpose | Default |
|---|---|---|
| `NETPULSE_AGENT_ID` | Unique host identifier | `agent-local-01` |
| `NETPULSE_SERVER_URL` | Backend base URL | `http://127.0.0.1:8000` |
| `NETPULSE_ENROLLMENT_MODE` | `token` to enroll; `none` to skip | `none` |
| `NETPULSE_ENROLLMENT_TOKEN` | One-time enrollment token | — |
| `NETPULSE_CPU_INTERVAL` | CPU collection interval (s) | `5` |
| `NETPULSE_MEMORY_INTERVAL` | Memory collection interval (s) | `5` |
| `NETPULSE_NETWORK_INTERVAL` | Network collection interval (s) | `5` |
| `NETPULSE_PROBE_INTERVAL` | Probe collection interval (s) | `10` |
| `NETPULSE_DISK_INTERVAL` | Disk collection interval (s) | `30` |
| `NETPULSE_PROCESS_INTERVAL` | Process snapshot interval (s) | `60` |
| `NETPULSE_EXTERNAL_HOST` | TCP internet check target | `1.1.1.1` |
| `NETPULSE_EXTERNAL_PORT` | TCP internet check port | `443` |
| `NETPULSE_BATCH_SIZE` | Points per ingestion batch | `100` |
| `NETPULSE_BATCH_TIMEOUT` | Batch flush timeout (s) | `30` |
| `NETPULSE_QUEUE_SIZE` | Ring buffer capacity | `1000` |
| `NETPULSE_LOG_LEVEL` | Agent log level | `INFO` |

</details>

See [`.env.example`](./.env.example) for a complete reference template.

---

## API Overview

| Group | Key Endpoints |
|---|---|
| Health | `GET /api/v2/health` |
| Auth | `POST /api/v2/auth/login` · `GET /api/v2/auth/verify` |
| Enrollment | `POST /api/v2/enroll/token` · `POST /api/v2/enroll` |
| Fleet | `GET /api/v2/fleet/summary` · `GET /api/v2/hosts` |
| Host Detail | `GET /api/v2/hosts/{id}` · `GET /api/v2/hosts/{id}/metrics` |
| Metric Ingestion | `POST /api/v2/metrics` · `POST /api/v2/processes` |
| Inventory | `POST /api/v2/interface` · `POST /api/v2/disk-partition` |
| Heartbeat | `POST /api/v2/heartbeat/{host_id}` |
| Alerts | `GET/POST /api/v2/alert-rules` · `GET /api/v2/alerts` |
| Alert Actions | `POST /api/v2/alerts/{id}/acknowledge\|silence\|resolve` |
| Diagnostics | `POST/GET /api/v2/diagnostic-runs` |
| Events | `GET /api/v2/events` · `GET /api/v2/windows-events` |
| Settings | `GET/PATCH /api/v2/settings` |
| Subnets | `GET/POST /api/v2/subnets` · `POST /api/v2/subnets/discover` |
| Remote (JEA) | `POST /api/v2/remote/jobs` · `POST /api/v2/remote/sessions` |

Full interactive docs: `http://127.0.0.1:8000/docs` (OpenAPI / Swagger UI)

---

## Testing

**Backend and agent tests:**

```powershell
.\.venv\Scripts\Activate.ps1
python -m compileall -q server agent_v2
python -m pytest tests -q
python -m pytest agent_v2/tests -q
```

**Frontend unit tests:**

```powershell
cd dashboard
npm ci
npm test
```

**Frontend build check:**

```powershell
cd dashboard
npm run build
```

**E2E tests (Playwright — requires running backend):**

```powershell
cd dashboard
npx playwright test
```

---

## Security Considerations

**What is implemented:**
- Per-device HMAC credential (not a shared secret)
- Single-use enrollment tokens with 24h TTL
- Dashboard session tokens with 1h TTL
- Rate limiting on enrollment endpoint (10 req/60s)
- Privacy filter on process data (no cmdline, no credentials)
- Agent credential stored with restricted file ACLs
- JEA operator password in Windows Credential Manager only
- Approved-function allow-list on all JEA calls
- Full remote action audit log

**Known limitations (see [Known Limitations](#known-limitations)):**
- HTTP only — no TLS
- Vite dev server not production-hardened
- No multi-user RBAC on dashboard read APIs
- JEA implementation experimental and not release-validated

---

## Known Limitations

- **HTTP only:** No TLS/HTTPS. Suitable for a trusted LAN only. Do not expose ports 8000 or 5173 to the public internet.
- **Single dashboard user:** No multi-user RBAC. Any holder of the dashboard token can access all APIs.
- **SQLite:** No network-level access control, no concurrent write scaling. Adequate for a single-node lab deployment.
- **Retention deletion worker not running:** Raw metrics and aggregates accumulate indefinitely. The retention constants in `server/main_v2.py` define policy but the scheduled worker that enforces it is not enabled in this build.
- **JEA is experimental:** The JEA installer modifies WinRM settings and enables unencrypted HTTP by default. It has not been release-validated. Do not enable it without an isolated test environment and security review.
- **V1 modules remain:** `server/main.py` and `agent/` are retained for reference. Use only the V2 entry points (`server.main_v2:app` and `python -m agent_v2.main`) for new deployments.
- **Diagnostics table:** The `diagnostics` table is populated only when a diagnostic run is explicitly triggered via the API, not automatically.
- **Multi-host LAN test:** Firewall rules (allow inbound TCP 8000) must be verified on the actual Windows target machines before multi-host deployment.

---

## Future Enhancements

> The following are planned and **not currently implemented**.

- TLS / HTTPS end-to-end
- PostgreSQL backend for larger fleets
- Background retention-deletion worker
- Anomaly detection (baseline + deviation)
- Production deployment via systemd / Windows Service
- Multi-user RBAC (roles, teams)
- SNMP polling for network devices
- Webhook / Slack / PagerDuty notifications
- Grafana / Prometheus metric export
- Linux agent packaged as `.deb` / `.rpm`
- Windows agent packaged as MSI installer
- Cross-platform remote management (SSH for Linux)

---

## Project Structure

```
NetPulse_2_0/
├── agent_v2/                   # Python monitoring agent (V2)
│   ├── collectors/             # Individual metric collectors
│   ├── tests/                  # Agent unit tests
│   └── main.py / core.py / ... # Agent lifecycle and config
├── server/                     # FastAPI backend (V2)
│   ├── main_v2.py              # All V2 API endpoints (3,900+ lines)
│   ├── auth.py                 # Authentication helpers
│   ├── db_v2.py                # Database schema migrations
│   ├── diagnostics.py          # Diagnostic engine logic
│   ├── jea_execution.py        # JEA remote execution backend
│   ├── alert_engine.py         # Alert rule evaluation
│   └── schemas_v2.py           # Pydantic schemas
├── dashboard/                  # React + TypeScript frontend
│   ├── src/
│   │   ├── pages/              # Route-level page components
│   │   ├── charts/             # ECharts / Recharts wrappers
│   │   ├── components/         # Shared UI components
│   │   ├── data/               # API hooks, formatters, transforms
│   │   └── app/                # Store and routing
│   └── e2e/                    # Playwright E2E tests
├── tests/                      # Backend integration tests
├── scripts/                    # JEA installer PowerShell scripts
├── docs/
│   ├── architecture.md         # Architecture notes
│   ├── protocol.md             # Agent-server protocol spec
│   └── JEA_Local_Test_Guide.md # JEA setup guide
├── images/                     # Screenshot assets for README
│   ├── dashboard.png
│   ├── architecture.png
│   ├── monitoring.png
│   ├── diagnostics.png
│   └── agent.png
├── requirements.txt            # Python dependencies
├── .env.example                # Environment variable reference template
├── .gitignore
├── LICENSE                     # MIT License
├── CONTRIBUTING.md
└── README.md
```

---

## Credits

**Author:** Avinash Singh  
**License:** [MIT](./LICENSE)  
**Version:** 2.0.0-alpha  

> Entry points: `python -m uvicorn server.main_v2:app` (backend) · `python -m agent_v2.main` (agent) · `npm run dev` (dashboard)
