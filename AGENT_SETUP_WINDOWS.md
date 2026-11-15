# NetPulse 2.0 — Agent Setup (Windows)

## Prerequisites

- Python 3.11+ and the project's `.venv`
- Dependencies installed with `python -m pip install -r requirements.txt`
- V2 backend reachable from this computer
- A unique host ID and a one-time enrollment token issued by the backend

## First launch / enrollment

Open PowerShell in the project root:

```powershell
.\.venv\Scripts\Activate.ps1
$env:NETPULSE_AGENT_ID = "agent-laptop-02"
$env:NETPULSE_SERVER_URL = "http://192.168.1.50:8000"
$env:NETPULSE_ENROLLMENT_MODE = "token"
$env:NETPULSE_ENROLLMENT_TOKEN = "<ONE_TIME_ENROLLMENT_TOKEN>"
$env:NETPULSE_LOG_LEVEL = "INFO"

python -m agent_v2.main
```

For a same-laptop test, set the server URL to `http://127.0.0.1:8000`. Replace the ID/token and URL with the values for the actual deployment. The correct module entry point is `python -m agent_v2.main`.
The documented HTTP URLs are for local or trusted private-network demos only; do not send enrollment tokens or agent credentials over an untrusted network.

## Subsequent launches

Once enrollment succeeds, the agent stores a per-host credential in `.netpulse_agent/`. On subsequent launches, set the same `NETPULSE_AGENT_ID` and `NETPULSE_SERVER_URL`, then run:

```powershell
python -m agent_v2.main
```

No new enrollment token is required while the saved credential remains valid. If a credential has been revoked or the file is missing, issue a new one-time enrollment token and set `NETPULSE_ENROLLMENT_TOKEN` again.

## Useful collection settings

Set these before starting the agent to tune the demo. Values are seconds:

```powershell
$env:NETPULSE_CPU_INTERVAL = "5"
$env:NETPULSE_MEMORY_INTERVAL = "5"
$env:NETPULSE_NETWORK_INTERVAL = "5"
$env:NETPULSE_PROBE_INTERVAL = "10"
$env:NETPULSE_DISK_INTERVAL = "30"
$env:NETPULSE_PROCESS_INTERVAL = "15"
$env:NETPULSE_BATCH_SIZE = "50"
$env:NETPULSE_BATCH_TIMEOUT = "5"
```

## Expected behavior

- The agent authenticates before starting collectors when enrollment mode is `token`.
- It reuses a valid saved credential and attempts token-based re-enrollment if the saved credential is rejected and a new enrollment token is provided.
- Metric batches and process snapshots are sent to separate V2 endpoints.
- If the server is temporarily unavailable, the ingestor/buffer retries according to configured retry settings.
- Agent IDs must be unique across simultaneously monitored machines.
- Do not copy a credential file from one machine/agent ID to another.
- Host timestamps are stored as UTC instants; dashboard displays use the configured timezone (default `Asia/Kolkata` / IST).

## Stop

Press `Ctrl+C` in the agent terminal and allow the graceful shutdown messages to complete.
