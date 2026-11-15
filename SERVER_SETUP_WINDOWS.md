# NetPulse 2.0 — Backend and Dashboard Setup (Windows)

## 1. Install backend dependencies

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

## 2. Start V2 backend

Run from the project root in **Terminal 1**:

```powershell
.\.venv\Scripts\Activate.ps1
$env:NETPULSE_DB_V2_PATH = (Join-Path (Get-Location) "netpulse2.db")
$env:NETPULSE_ENROLLMENT_TOKEN_SECRET = "<LONG_RANDOM_PRIVATE_SECRET>"
$env:NETPULSE_DASHBOARD_TOKEN = "<LONG_RANDOM_DASHBOARD_TOKEN>"

python -m uvicorn server.main_v2:app --host 0.0.0.0 --port 8000
```

Keep the secret values stable across backend restarts. The server prints the active database path and schema version on startup. Health check: `http://127.0.0.1:8000/api/v2/health`.

## 3. Start dashboard

In **Terminal 2**:

```powershell
cd dashboard
npm ci
npm run dev
```

Open `http://localhost:5173`. For access from another computer on the LAN, open `http://<SERVER_LAN_IP>:5173`.

Sign in with the same `NETPULSE_DASHBOARD_TOKEN` set in Terminal 1.

## 4. Allow LAN traffic (optional, run PowerShell as Administrator)

```powershell
New-NetFirewallRule -DisplayName "NetPulse V2 Backend" -Direction Inbound -Protocol TCP -LocalPort 8000 -Action Allow
New-NetFirewallRule -DisplayName "NetPulse V2 Dashboard Dev" -Direction Inbound -Protocol TCP -LocalPort 5173 -Action Allow
```

Only allow this on a trusted/private network. Remove the rules after a demo if no longer needed.

## 5. Find server LAN IPv4 address

```powershell
Get-NetIPAddress -AddressFamily IPv4 |
  Where-Object { $_.IPAddress -notlike "169.254*" -and $_.IPAddress -ne "127.0.0.1" } |
  Select-Object InterfaceAlias, IPAddress
```

## 6. Issue an enrollment token

Use the same dashboard token configured in Terminal 1:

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
  -Body (@{ host_id = "agent-laptop-02"; max_uses = 1; ttl_hours = 24 } | ConvertTo-Json)

$enrollment.enrollment_token
```

Transfer the one-time token to the intended agent host over a trusted channel. Do not place tokens in source control or screenshots.

## Core V2 endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v2/health` | Backend health |
| POST | `/api/v2/auth/login` | Exchange dashboard token for session token |
| POST | `/api/v2/enroll/token` | Issue single-use enrollment token |
| POST | `/api/v2/enroll` | Agent enrollment |
| POST | `/api/v2/metrics` | Authenticated metric batch ingestion |
| POST | `/api/v2/processes` | Authenticated process snapshot ingestion |
| GET | `/api/v2/fleet/summary` | Fleet KPIs |
| GET | `/api/v2/hosts` | Host inventory |
| GET | `/api/v2/hosts/{host_id}/metrics` | Host metric query |
| GET | `/api/v2/hosts/{host_id}/processes` | Latest process snapshot |
| GET | `/api/v2/hosts/{host_id}/interfaces` | Host interface inventory |
| GET | `/api/v2/alerts` | Persisted alerts |
| GET | `/api/v2/incidents` | Persisted incidents |

## Database safety

- V2 defaults to `netpulse2.db` under the project root.
- If preserving an existing database, set `NETPULSE_DB_V2_PATH` to its full path before startup.
- Stop the backend before making a manual SQLite file copy.
- The schema migration adds missing columns and does not drop/recreate `process_snapshots`.
- Git ignores local databases and agent credentials; keep separate backups of any existing data.

## Security boundary

This is a trusted-LAN staging/demo setup. Dashboard login does not protect every API: read endpoints are not covered by a full user/session authorization layer. The Vite dev server is not a production web server. Do not expose ports 8000/5173 to the public internet. Use HTTPS/TLS, access control, firewall restrictions, hardened secret management, and a production frontend deployment before wider use.

The Settings page persists supported server settings. Its default display timezone is `Asia/Kolkata` (IST); timestamps remain stored as UTC instants and are converted only for display.

Optional Windows JEA remote administration is disabled unless explicitly provisioned. The installer requires local administrator privileges and modifies WinRM/JEA configuration; its default WinRM transport enables unencrypted HTTP. Review [docs/JEA_Local_Test_Guide.md](./docs/JEA_Local_Test_Guide.md) before using it, and do not enable it on an untrusted network.

## Host status interpretation

The API derives host status from `last_seen` rather than relying on the one-time enrollment status: online within `NETPULSE_HEARTBEAT_TIMEOUT_SECONDS`, stale until 3× that interval, offline after 3×, and unknown if the host has never sent a metric heartbeat. This is telemetry freshness, not a direct physical link-state guarantee.
