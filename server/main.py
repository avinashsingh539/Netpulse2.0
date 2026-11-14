import asyncio
import json
import os
import secrets
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from pydantic import BaseModel

import aiosqlite
from fastapi import (
    Depends,
    FastAPI,
    Header,
    HTTPException,
    Query,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from server.auth import authenticate_dashboard, require_dashboard_token, active_session_count
from server.db import initialize
from server.diagnostics import diagnose
from server.schemas import AgentReport
from server.ws import manager, publish_event, websocket_endpoint

# Keep the database path stable regardless of the shell's current directory.
# NETPULSE_DB_PATH may be absolute or relative to the project root.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
_configured_db_path = os.getenv("NETPULSE_DB_PATH")
if _configured_db_path:
    _db_path = Path(_configured_db_path).expanduser()
    if not _db_path.is_absolute():
        _db_path = PROJECT_ROOT / _db_path
else:
    _db_path = PROJECT_ROOT / "netpulse.db"
DB_PATH = str(_db_path.resolve())
AGENT_TOKEN = os.getenv("NETPULSE_AGENT_TOKEN", "")
RETENTION_DAYS = int(os.getenv("NETPULSE_RAW_RETENTION_DAYS", "7"))
LATENCY_THRESHOLD_MS = float(os.getenv("NETPULSE_LATENCY_THRESHOLD_MS", "500"))
HEARTBEAT_TIMEOUT_SECONDS = max(15, int(os.getenv("NETPULSE_HEARTBEAT_TIMEOUT_SECONDS", "45")))

# Track per-device status so we emit exactly one persistent DEVICE_STALE alert per
# online->stale transition and resolve it when the device comes back online.
# _DEVICE_STATUSES caches the current status for each agent to avoid duplicate
# alerts on every scan cycle.
# _DEVICE_STALE_ALERTS tracks whether an active DEVICE_STALE alert already exists
# for each agent, to avoid duplicate alerts.
_DEVICE_STATUSES: dict[str, str] = {}
_DEVICE_STALE_ALERTS: dict[str, bool] = {}


async def cleanup_loop() -> None:
    """Delete expired raw metric reports; diagnostic events use a separate policy."""
    while True:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=RETENTION_DAYS)).isoformat()
        async with aiosqlite.connect(DB_PATH) as db:
            await db.execute("DELETE FROM metrics WHERE timestamp < ?", (cutoff,))
            await db.commit()
        await asyncio.sleep(60 * 60)  # check hourly


async def init_device_statuses() -> None:
    """Initialize the _DEVICE_STATUSES cache from the database on startup.
    This ensures that devices that were already stale before the backend started
    do not generate spurious alerts on first scan.
    """
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute("SELECT agent_id, last_seen FROM devices")
        rows = await cursor.fetchall()

    now = datetime.now(timezone.utc)
    for row in rows:
        agent_id = row["agent_id"]
        try:
            last_seen = row["last_seen"]
            last_dt = datetime.fromisoformat(last_seen)
            if last_dt.tzinfo is None:
                last_dt = last_dt.replace(tzinfo=timezone.utc)
            age = (now - last_dt).total_seconds()
            current = "online" if age <= HEARTBEAT_TIMEOUT_SECONDS else "stale"
        except (TypeError, ValueError):
            continue
        _DEVICE_STATUSES[agent_id] = current


async def scan_devices() -> None:
    """Scan device last-seen times and publish status transitions.

    A device is stale once no report has arrived within HEARTBEAT_TIMEOUT_SECONDS.
    Status changes are cached so each transition emits exactly one persistent
    DEVICE_STALE alert. Before inserting a new alert, we check whether an
    active DEVICE_STALE alert already exists for the agent to avoid duplicates.
    """
    previous_states: dict[str, str] = {}
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute("SELECT agent_id, last_seen FROM devices")
        rows = await cursor.fetchall()

    now = datetime.now(timezone.utc)
    for row in rows:
        agent_id = row["agent_id"]
        try:
            last_seen = row["last_seen"]
            last_dt = datetime.fromisoformat(last_seen)
            if last_dt.tzinfo is None:
                last_dt = last_dt.replace(tzinfo=timezone.utc)
            age = (now - last_dt).total_seconds()
            current = "online" if age <= HEARTBEAT_TIMEOUT_SECONDS else "stale"
        except (TypeError, ValueError):
            continue

        previous = _DEVICE_STATUSES.get(agent_id)
        if current == previous:
            # Also update the per-scan tracking to avoid duplicate alerts
            previous_states[agent_id] = previous
            continue

        # Track this transition for this scan cycle
        previous_states[agent_id] = current
        _DEVICE_STATUSES[agent_id] = current

        # Check whether an active DEVICE_STALE alert already exists for this agent
        async with aiosqlite.connect(DB_PATH) as sdb:
            sdb.row_factory = aiosqlite.Row
            csr = await sdb.execute(
                "SELECT id FROM events WHERE agent_id=? AND code='DEVICE_STALE' AND status='active'",
                (agent_id,),
            )
            existing = await csr.fetchone()

            if current == "stale" and not existing:
                # Insert a new DEVICE_STALE alert only if one doesn't already exist
                await db.execute(
                    "INSERT INTO events(agent_id, timestamp, severity, code, title, recommendation, status, resolved_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, 'active', NULL)",
                    (agent_id, now.isoformat(), "warning", "DEVICE_STALE",
                     "Device stopped reporting",
                     "No recent report received. This does not prove the computer is powered off.",),
                )
                await db.commit()
                publish_event("device_status", {"agent_id": agent_id, "status": "stale", "at": now.isoformat()})
            elif previous == "stale":
                await db.execute(
                    "UPDATE events SET status='resolved', resolved_at=? WHERE agent_id=? AND code='DEVICE_STALE' AND status='active'",
                    (now.isoformat(), agent_id),
                )
                await db.commit()
                publish_event("device_status", {"agent_id": agent_id, "status": "online", "at": now.isoformat()})


async def staleness_scanner() -> None:
    """Periodically re-scan devices and publish status transitions.

    A stopped agent is noticed here even though it never sends a final report.
    The scan interval is kept short relative to the heartbeat timeout so stale
    devices are noticed quickly but not on every polling cycle.
    """
    # Populate the cache so we do not emit spurious alerts for devices that were
    # already stale before this process started.
    await scan_devices()
    while True:
        await scan_devices()
        await asyncio.sleep(max(5.0, HEARTBEAT_TIMEOUT_SECONDS / 2.0))


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not AGENT_TOKEN or len(AGENT_TOKEN) < 16:
        raise RuntimeError("Set NETPULSE_AGENT_TOKEN to a secret of at least 16 characters before starting the server.")
    await initialize(DB_PATH)
    print(f"NetPulse database: {DB_PATH}", flush=True)
    # Initialize the device status cache from the database so that devices that
    # were already stale before the backend started do not generate spurious alerts.
    await init_device_statuses()
    cleanup = asyncio.create_task(cleanup_loop())
    scanner = asyncio.create_task(staleness_scanner())
    app.state.cleanup_task = cleanup
    app.state.scanner_task = scanner
    try:
        yield
    finally:
        scanner.cancel()
        cleanup.cancel()
        try:
            await scanner
        except asyncio.CancelledError:
            pass
        try:
            await cleanup
        except asyncio.CancelledError:
            pass


app = FastAPI(
    title="NetPulse API",
    description="Central API for NetPulse network health agents.",
    version="0.1.0",
    lifespan=lifespan,
)

# Configure CORS for the dashboard. In production, restrict allow_origins to the
# actual dashboard origin rather than allowing all origins.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


async def require_agent_token(x_agent_token: str | None = Header(default=None)) -> None:
    if not x_agent_token or not secrets.compare_digest(x_agent_token, AGENT_TOKEN):
        raise HTTPException(status_code=401, detail="Invalid or missing agent token")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "netpulse-api"}


@app.post("/api/v1/reports", dependencies=[Depends(require_agent_token)], status_code=202)
async def receive_report(report: AgentReport) -> dict[str, Any]:
    payload = report.model_dump(mode="json")
    timestamp = report.timestamp.astimezone(timezone.utc).isoformat()
    now = datetime.now(timezone.utc).isoformat()
    diagnostics = diagnose(payload, LATENCY_THRESHOLD_MS)
    network = payload["network"]

    async with aiosqlite.connect(DB_PATH) as db:
        # Insert the report and update device last_seen. The stale-device
        # lifecycle is handled by the staleness_scanner task, which watches the
        # devices table and emits one persistent DEVICE_STALE alert per transition.
        await db.execute(
            "INSERT INTO devices(agent_id, last_seen, last_ip, last_interface_status) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(agent_id) DO UPDATE SET last_seen=excluded.last_seen, last_ip=excluded.last_ip, last_interface_status=excluded.last_interface_status",
            (report.agent_id, now, network.get("ip_address"), network.get("interface_status")),
        )
        await db.execute(
            "INSERT INTO metrics(agent_id, timestamp, report_json) VALUES (?, ?, ?)",
            (report.agent_id, timestamp, json.dumps(payload)),
        )
        # Alert lifecycle: resolve active alerts no longer present in this fresh
        # diagnostic snapshot, then create only alerts that do not already have an
        # active incident. Historical events remain available for audit.
        current_codes = {item["code"] for item in diagnostics}
        cursor = await db.execute(
            "SELECT id, code FROM events WHERE agent_id=? AND status='active'",
            (report.agent_id,),
        )
        active_events = await cursor.fetchall()
        for event_id, event_code in active_events:
            if event_code not in current_codes:
                await db.execute(
                    "UPDATE events SET status='resolved', resolved_at=? WHERE id=? AND status='active'",
                    (now, event_id),
                )

        for item in diagnostics:
            cursor = await db.execute(
                "SELECT 1 FROM events WHERE agent_id=? AND code=? AND status='active' LIMIT 1",
                (report.agent_id, item["code"]),
            )
            already_active = await cursor.fetchone()
            if not already_active:
                await db.execute(
                    "INSERT INTO events(agent_id, timestamp, severity, code, title, recommendation, status, resolved_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, 'active', NULL)",
                    (report.agent_id, now, item["severity"], item["code"], item["title"], item["recommendation"]),
                )



        # Raw metrics retention is enforced here as a safety net as well as by the hourly cleanup task.
        cutoff = (datetime.now(timezone.utc) - timedelta(days=RETENTION_DAYS)).isoformat()
        await db.execute("DELETE FROM metrics WHERE timestamp < ?", (cutoff,))
        await db.commit()

    # Publish validated events to live dashboard clients after persistence.
    try:
        publish_event(
            "metric_update",
            {
                "agent_id": report.agent_id,
                "timestamp": timestamp,
                "interfaces": payload.get("interfaces", []),
                "connectivity": payload.get("connectivity", {}),
                "metrics": payload.get("metrics", {}),
                "diagnostics": diagnostics,
            },
        )
    except Exception:  # noqa: BLE001 - publishing must not fail the report
        pass

    return {"accepted": True, "agent_id": report.agent_id, "diagnostics": diagnostics}


@app.get("/api/v1/devices")
async def list_devices() -> list[dict[str, Any]]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute("SELECT agent_id, last_seen, last_ip, last_interface_status FROM devices ORDER BY agent_id")
        rows = await cursor.fetchall()
    now = datetime.now(timezone.utc)
    devices = []
    for row in rows:
        item = dict(row)
        try:
            last_seen = datetime.fromisoformat(item["last_seen"])
            if last_seen.tzinfo is None:
                last_seen = last_seen.replace(tzinfo=timezone.utc)
            age = max(0.0, (now - last_seen).total_seconds())
        except (TypeError, ValueError):
            age = None
        item["seconds_since_last_report"] = round(age, 1) if age is not None else None
        item["agent_status"] = "online" if age is not None and age <= HEARTBEAT_TIMEOUT_SECONDS else "stale"
        item["status_explanation"] = ("Recent agent report received." if item["agent_status"] == "online"
                                       else "No recent report received. This does not prove the computer is powered off or disconnected.")
        devices.append(item)
    return devices


@app.get("/api/v1/heartbeat")
async def heartbeat_summary() -> dict[str, Any]:
    """Report agent freshness separately from computer/network reachability."""
    devices = await list_devices()
    return {
        "stale_after_seconds": HEARTBEAT_TIMEOUT_SECONDS,
        "online_agents": sum(1 for d in devices if d["agent_status"] == "online"),
        "stale_agents": sum(1 for d in devices if d["agent_status"] == "stale"),
        "devices": devices,
        "interpretation": "Stale means no recent agent report arrived; it does not prove the PC is offline."
    }


@app.get("/api/v1/devices/{agent_id}/latest")
async def latest_report(agent_id: str) -> dict[str, Any]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            "SELECT timestamp, report_json FROM metrics WHERE agent_id=? ORDER BY timestamp DESC, id DESC LIMIT 1",
            (agent_id,),
        )
        row = await cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="No report found for this agent")
    report = json.loads(row["report_json"])
    return {"timestamp": row["timestamp"], "report": report, "diagnostics": diagnose(report, LATENCY_THRESHOLD_MS)}


@app.get("/api/v1/alerts")
async def list_alerts(
    limit: int = Query(default=100, ge=1, le=500),
    status: str = Query(default="all", pattern="^(all|active|resolved)$"),
) -> list[dict[str, Any]]:
    """List incidents with lifecycle state; filter with status=active or resolved."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        if status == "all":
            cursor = await db.execute(
                "SELECT id, agent_id, timestamp, severity, code, title, recommendation, status, resolved_at "
                "FROM events ORDER BY timestamp DESC LIMIT ?",
                (limit,),
            )
        else:
            cursor = await db.execute(
                "SELECT id, agent_id, timestamp, severity, code, title, recommendation, status, resolved_at "
                "FROM events WHERE status=? ORDER BY timestamp DESC LIMIT ?",
                (status, limit),
            )
        rows = await cursor.fetchall()
    return [dict(row) for row in rows]


class DashboardLogin(BaseModel):
    token: str


@app.post("/api/v1/auth/login")
async def dashboard_login(login: DashboardLogin) -> dict[str, str]:
    """Authenticate a dashboard operator and issue a short-lived session token.

    The operator presents the same server-side secret used by agents. The server
    issues an opaque session token that the browser stores in memory only.
    """
    session_token = authenticate_dashboard(login.token)
    if not session_token:
        raise HTTPException(status_code=401, detail="Invalid dashboard credentials")
    return {"session_token": session_token}


@app.get("/api/v1/auth/verify")
async def dashboard_verify(x_dashboard_token: str | None = Header(default=None)) -> dict[str, Any]:
    """Verify a dashboard session token."""
    require_dashboard_token(x_dashboard_token)
    return {"valid": True, "active_sessions": active_session_count()}


@app.websocket("/api/v1/ws")
async def ws_endpoint(websocket: WebSocket, token: str | None = Query(default=None)):
    """WebSocket endpoint for authenticated dashboard live updates."""
    await websocket_endpoint(websocket, token)


@app.get("/api/v1/metrics/{agent_id}")
async def metrics_history(
    agent_id: str,
    limit: int = Query(default=100, ge=1, le=1000),
) -> list[dict[str, Any]]:
    """Return historical metric reports for a device, newest first.

    Supports time-series charts for latency, packet loss, throughput, and
    connectivity measurements.
    """
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            "SELECT timestamp, report_json FROM metrics WHERE agent_id=? "
            "ORDER BY timestamp DESC, id DESC LIMIT ?",
            (agent_id, limit),
        )
        rows = await cursor.fetchall()
    return [
        {"timestamp": row["timestamp"], "report": json.loads(row["report_json"])}
        for row in rows
    ]
