"""V2 FastAPI application for NetPulse 2.0.

Versioned API at /api/v2 with canonical data contracts.
Uses netpulse2.db with WAL mode and foreign keys.
"""

import asyncio
import ipaddress
import json
import logging
import os
import secrets
import time
from pydantic import BaseModel, Field

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

from fastapi import (
    Body,
    Depends,
    FastAPI,
    Header,
    HTTPException,
    Path as PathParam,
    Query,
    status,
)
from fastapi.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from . import jea_execution

logger = logging.getLogger(__name__)

# Rate limiting for sensitive endpoints
_rate_limit_store: dict[str, list[float]] = {}
RATE_LIMIT_WINDOW = 60  # seconds
RATE_LIMIT_MAX_REQUESTS = 10  # per window


def rate_limit(client_ip: str, max_requests: int = RATE_LIMIT_MAX_REQUESTS, window: int = RATE_LIMIT_WINDOW) -> bool:
    now = time.time()
    timestamps = _rate_limit_store.get(client_ip, [])
    timestamps = [t for t in timestamps if now - t < window]
    if len(timestamps) >= max_requests:
        return False
    timestamps.append(now)
    _rate_limit_store[client_ip] = timestamps
    return True


def get_client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"

from server.auth import (
    authenticate_dashboard,
    require_dashboard_token,
    active_session_count,
    SESSION_TTL_SECONDS,
    validate_device_credential,
    generate_device_credential,
    generate_enrollment_token,
)
from server.db_v2 import initialize as init_v2_db, SCHEMA_VERSION
from server.schemas_v2 import (
    Alert,
    AlertBase,
    Diagnostic,
    FleetSummary,
    Host,
    HostCreate,
    HostUpdate,
    Incident,
    LogEvent,
    MetricListResponse,
    MetricPoint,
    MetricPointResponse,
    Probe,
    ProcessSnapshot,
    Subnet,
    SubnetCreate,
    TimestampMixin,
    VALID_METRIC_IDS, COUNTER_METRIC_IDS,
    VALID_STATUSES,
)
from server.alert_engine import (
    AlertEngine, seed_default_rules, append_event, record_host_event,
    open_event_based_alert,
)
from server.subnet_discovery import ipv4_associations

PROJECT_ROOT = Path(__file__).resolve().parents[1]
# Retention policy (days)
RETENTION_RAW_METRICS_DAYS = 30
RETENTION_1M_AGGREGATES_DAYS = 90
RETENTION_1H_AGGREGATES_DAYS = 365
RETENTION_PROCESS_SNAPSHOTS_DAYS = 7
RETENTION_INGEST_BATCHES_DAYS = 7

# Aggregation functions per metric type
def get_agg_function(metric_id: str) -> str:
    if metric_id in COUNTER_METRIC_IDS:
        return 'MAX'
    return 'AVG'

def effective_host_status(last_seen: int | None, now_ms: int | None = None) -> str:
    """Derive online/stale/offline from the latest persisted heartbeat timestamp.

    A missing timestamp remains unknown. A host is online within the configured
    heartbeat timeout, stale for up to three times that window, and offline
    beyond that. This is a reporting classification, not proof of physical link
    state.
    """
    if last_seen is None:
        return "unknown"
    current = now_ms if now_ms is not None else int(time.time() * 1000)
    age_ms = max(0, current - int(last_seen))
    timeout_ms = HEARTBEAT_TIMEOUT_SECONDS * 1000
    if age_ms <= timeout_ms:
        return "online"
    if age_ms <= timeout_ms * 3:
        return "stale"
    return "offline"


def resolve_db_path() -> str:
    """Resolve the active V2 database path at startup and per request.

    Reading the environment at request time keeps TestClient and embedded
    callers isolated when they configure a temporary DB after importing app.
    """
    configured = os.getenv("NETPULSE_DB_V2_PATH")
    path = Path(configured).expanduser() if configured else PROJECT_ROOT / "netpulse2.db"
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return str(path.resolve())


DB_PATH = resolve_db_path()  # Backwards-compatible import for tooling.

AGENT_TOKEN = os.getenv("NETPULSE_AGENT_TOKEN", "")
HEARTBEAT_TIMEOUT_SECONDS = max(15, int(os.getenv("NETPULSE_HEARTBEAT_TIMEOUT_SECONDS", "45")))


def _server_now_ms() -> int:
    return int(time.time() * 1000)


async def _get_remote_host_state(db: Any, host_id: str) -> dict[str, Any]:
    cursor = await db.execute("SELECT hostname, status, last_seen FROM hosts WHERE host_id=?", (host_id,))
    host_row = await cursor.fetchone()
    if host_row is None:
        raise HTTPException(status_code=404, detail="Host not found")

    cursor = await db.execute(
        "SELECT management_state, remote_management_enabled, execution_identity, elevation_state, service_name, service_account, configured_by, configured_at, updated_at, last_seen FROM remote_endpoint_config WHERE host_id=?",
        (host_id,),
    )
    config_row = await cursor.fetchone()

    if config_row is None:
        config = {
            "management_state": "monitoring_only",
            "remote_management_enabled": 0,
            "execution_identity": "unknown",
            "elevation_state": "unknown",
            "service_name": None,
            "service_account": None,
            "configured_by": None,
            "configured_at": None,
            "updated_at": None,
            "last_seen": host_row[2],
        }
    else:
        config = dict(config_row)

    return {
        "host_id": host_id,
        "hostname": host_row[0],
        "agent_status": host_row[1],
        "last_seen": host_row[2],
        "management_state": config["management_state"],
        "remote_management_enabled": bool(config["remote_management_enabled"]),
        "execution_identity": config["execution_identity"] or "unknown",
        "elevation_state": config["elevation_state"] or "unknown",
        "service_name": config["service_name"],
        "service_account": config["service_account"],
        "configured_by": config["configured_by"],
        "configured_at": config["configured_at"],
        "updated_at": config["updated_at"],
    }


async def _append_remote_audit(
    db: Any,
    *,
    actor: str,
    host_id: str,
    hostname: str | None,
    agent_id: str | None,
    action_type: str,
    action_parameters: dict[str, Any],
    reason: str | None = None,
    job_id: str | None = None,
    execution_identity: str | None = None,
    result: str | None = None,
    error_detail: str | None = None,
) -> None:
    import json
    now_ms = _server_now_ms()
    await db.execute(
        "INSERT INTO remote_admin_audit(actor, host_id, hostname, agent_id, action_type, action_parameters, reason, job_id, execution_identity, result, error_detail, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            actor,
            host_id,
            hostname,
            agent_id,
            action_type,
            json.dumps(action_parameters, separators=(",", ":"), sort_keys=True),
            reason,
            job_id,
            execution_identity,
            result,
            error_detail,
            now_ms,
        ),
    )
    await db.commit()


@asynccontextmanager
async def lifespan(app: FastAPI):
    active_db_path = resolve_db_path()
    await init_v2_db(active_db_path)
    app.state.db_path = active_db_path
    print(f"NetPulse V2 database: {active_db_path}", flush=True)
    print(f"Schema version: {SCHEMA_VERSION}", flush=True)

    # Seed default alert rules (idempotent — no-ops if already present).
    import aiosqlite as _aiosqlite
    async with _aiosqlite.connect(active_db_path) as _db:
        _db.row_factory = _aiosqlite.Row
        await seed_default_rules(_db)

    # Start the alert evaluation engine.
    _engine = AlertEngine(active_db_path)
    app.state.alert_engine = _engine
    _engine.start()

    try:
        yield
    finally:
        await _engine.stop()


app = FastAPI(
    title="NetPulse 2.0 API",
    description="Infrastructure observability platform - V2 API",
    version="2.0.0",
    lifespan=lifespan,
)

# CORS: allow requests from any origin when the dashboard is served over a LAN.
# Vite proxies all /api calls server-side, so the browser's Origin is the Vite
# host, not localhost.  Restricting origins to fixed localhost addresses breaks
# LAN access (e.g. http://10.61.1.63:5173/).  We use allow_origins=["*"] so
# that any network-local Vite instance can reach the API.  This is safe for a
# private LAN monitoring tool — do not deploy behind a public internet gateway
# without replacing this with an explicit origin allowlist.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-Agent-Token", "X-Dashboard-Token"],
)


# ---------------------------------------------------------------------------
# Dependency
# ---------------------------------------------------------------------------

async def get_db():
    import aiosqlite
    db_path = resolve_db_path()
    async with aiosqlite.connect(db_path) as db:
        db.row_factory = aiosqlite.Row
        yield db


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------

@app.get("/api/v2/health")
async def health() -> dict[str, Any]:
    return {"status": "ok", "service": "netpulse-v2-api", "version": "2.0.0"}


# ---------------------------------------------------------------------------
# Fleet summary
# ---------------------------------------------------------------------------

@app.get("/api/v2/fleet/summary", response_model=FleetSummary)
async def fleet_summary(db=Depends(get_db)) -> FleetSummary:
    cursor = await db.execute("SELECT last_seen FROM hosts")
    statuses = [effective_host_status(row["last_seen"]) for row in await cursor.fetchall()]
    total = len(statuses)
    online = statuses.count("online")
    stale = statuses.count("stale")
    offline = statuses.count("offline")
    unknown = statuses.count("unknown")

    cursor = await db.execute("SELECT COUNT(*) FROM alerts")
    total_alerts = (await cursor.fetchone())[0]

    cursor = await db.execute("SELECT COUNT(*) FROM alerts WHERE status='active'")
    active_alerts = (await cursor.fetchone())[0]

    return FleetSummary(
        total_hosts=total,
        online_hosts=online,
        stale_hosts=stale,
        offline_hosts=offline,
        unknown_hosts=unknown,
        total_alerts=total_alerts,
        active_alerts=active_alerts,
    )


# ---------------------------------------------------------------------------
# Subnets
# ---------------------------------------------------------------------------

def _subnet_row_to_dict(row: Any) -> dict:
    """Convert a subnets row (with possible None new columns) to a Subnet-compatible dict."""
    keys = [
        "id", "name", "cidr", "description", "discovery_source", "gateway",
        "discovered_at", "last_discovered_at", "created_at", "updated_at",
    ]
    d = dict(zip(keys, row)) if not hasattr(row, "keys") else dict(row)
    # Ensure required Subnet fields exist (for pre-migration rows)
    d.setdefault("discovery_source", "manual")
    d.setdefault("gateway", None)
    d.setdefault("discovered_at", None)
    d.setdefault("last_discovered_at", None)
    return d


async def _subnet_health_summary(
    db: Any,
    subnet_id: str,
    interfaces: list[dict[str, Any]],
) -> dict[str, Any]:
    now_ms = int(time.time() * 1000)
    window_from = now_ms - 60 * 60 * 1000
    interface_ips: dict[tuple[str, str], set[str]] = {}
    host_cursor = await db.execute(
        "SELECT host_id FROM hosts WHERE subnet_id=? UNION "
        "SELECT host_id FROM subnet_interfaces WHERE subnet_id=?",
        (subnet_id, subnet_id),
    )
    host_ids = {row["host_id"] for row in await host_cursor.fetchall()}
    for interface in interfaces:
        host_id = interface["host_id"]
        interface_name = interface["interface_name"]
        host_ids.add(host_id)
        interface_ips.setdefault((host_id, interface_name), set()).add(interface["ip_address"])

    interface_metrics: dict[tuple[str, str, str], dict[str, Any]] = {}
    host_metrics: dict[tuple[str, str], dict[str, Any]] = {}
    gateway_targets: set[str] = set()
    metric_ids = (
        "net.interface_up", "probe.gateway", "probe.latency",
        "probe.jitter", "probe.loss", "probe.dns", "internet.check",
    )
    metric_placeholders = ",".join("?" for _ in metric_ids)
    cursor = await db.execute(
        "SELECT host_id, metric_id, value, dimensions, timestamp FROM metrics "
        f"WHERE metric_id IN ({metric_placeholders}) AND timestamp>=? AND timestamp<=? "
        "AND host_id IN (SELECT host_id FROM subnet_interfaces WHERE subnet_id=? "
        "UNION SELECT host_id FROM hosts WHERE subnet_id=?) "
        "ORDER BY timestamp DESC, id DESC",
        (*metric_ids, window_from, now_ms, subnet_id, subnet_id),
    )
    import json
    measured_times: list[int] = []
    for row in await cursor.fetchall():
        try:
            dimensions = json.loads(row["dimensions"] or "{}")
        except (TypeError, json.JSONDecodeError):
            dimensions = {}
        if not isinstance(dimensions, dict):
            dimensions = {}
        measurement = {
            "value": row["value"],
            "timestamp": row["timestamp"],
            "dimensions": dimensions,
        }
        metric_id = row["metric_id"]
        host_id = row["host_id"]
        if metric_id in {"probe.dns", "internet.check"}:
            host_metrics.setdefault((host_id, metric_id), measurement)
            measured_times.append(row["timestamp"])
            continue

        interface_name = dimensions.get("interface")
        if interface_name is None and dimensions.get("interface_ip"):
            matches = [
                name for (member_host, name), addresses in interface_ips.items()
                if member_host == host_id and dimensions["interface_ip"] in addresses
            ]
            interface_name = matches[0] if len(matches) == 1 else None
        if interface_name and (host_id, interface_name) in interface_ips:
            interface_metrics.setdefault((host_id, interface_name, metric_id), measurement)
            if metric_id == "probe.gateway" and dimensions.get("target"):
                gateway_targets.add(dimensions["target"])
            measured_times.append(row["timestamp"])

    link_counts = {"up": 0, "down": 0, "not measured": 0}
    gateway_counts = {"reply": 0, "no reply": 0, "not measured": 0}
    for host_id, interface_name in interface_ips:
        link = interface_metrics.get((host_id, interface_name, "net.interface_up"))
        if link is None:
            link_counts["not measured"] += 1
        elif link["value"] > 0:
            link_counts["up"] += 1
        else:
            link_counts["down"] += 1
        gateway = interface_metrics.get((host_id, interface_name, "probe.gateway"))
        if gateway is None:
            gateway_counts["not measured"] += 1
        elif gateway["value"] > 0:
            gateway_counts["reply"] += 1
        else:
            gateway_counts["no reply"] += 1

    dns_counts = {"resolved": 0, "failed": 0, "not measured": 0}
    internet_counts = {"connected": 0, "failed": 0, "not measured": 0}
    for host_id in host_ids:
        dns = host_metrics.get((host_id, "probe.dns"))
        if dns is None:
            dns_counts["not measured"] += 1
        elif dns["value"] > 0:
            dns_counts["resolved"] += 1
        else:
            dns_counts["failed"] += 1
        internet = host_metrics.get((host_id, "internet.check"))
        if internet is None:
            internet_counts["not measured"] += 1
        elif internet["value"] > 0:
            internet_counts["connected"] += 1
        else:
            internet_counts["failed"] += 1

    if not measured_times:
        return {
            "status": "unavailable",
            "measured_at": None,
            "detail": "Network health measurements have not been collected for this subnet in the last hour.",
            "known_gateways": sorted(gateway_targets),
        }
    return {
        "status": "measured",
        "measured_at": max(measured_times),
        "known_gateways": sorted(gateway_targets),
        "detail": (
            "Last hour evidence — interface link up/down/not measured: "
            f"{link_counts['up']}/{link_counts['down']}/{link_counts['not measured']}; "
            "gateway ICMP reply/no reply/not measured: "
            f"{gateway_counts['reply']}/{gateway_counts['no reply']}/{gateway_counts['not measured']}; "
            "DNS resolved/failed/not measured: "
            f"{dns_counts['resolved']}/{dns_counts['failed']}/{dns_counts['not measured']}; "
            "Internet TCP connected/failed/not measured: "
            f"{internet_counts['connected']}/{internet_counts['failed']}/{internet_counts['not measured']}."
        ),
    }


async def _subnet_inventory(db: Any, row: Any, *, include_hosts: bool) -> dict[str, Any]:
    subnet = _subnet_row_to_dict(row)
    hosts_cursor = await db.execute(
        "SELECT DISTINCT h.host_id, h.hostname, h.status, h.last_ip, h.last_seen, "
        "COALESCE((SELECT si.ip_address FROM subnet_interfaces si "
        "WHERE si.subnet_id=? AND si.host_id=h.host_id "
        "ORDER BY si.interface_name, si.ip_address LIMIT 1), h.last_ip) AS subnet_ip "
        "FROM hosts h WHERE h.subnet_id=? OR EXISTS ("
        "SELECT 1 FROM subnet_interfaces si WHERE si.subnet_id=? AND si.host_id=h.host_id) "
        "ORDER BY h.hostname",
        (subnet["id"], subnet["id"], subnet["id"]),
    )
    hosts = []
    for host_row in await hosts_cursor.fetchall():
        host = dict(host_row)
        host["status"] = effective_host_status(host["last_seen"])
        host["last_ip"] = host.pop("subnet_ip")
        hosts.append(host)

    statuses = [host["status"] for host in hosts]
    subnet["host_count"] = len(hosts)
    subnet["online_count"] = statuses.count("online")
    subnet["stale_count"] = statuses.count("stale")
    subnet["offline_count"] = statuses.count("offline")
    subnet["unknown_count"] = statuses.count("unknown")

    interfaces_cursor = await db.execute(
        "SELECT si.host_id, h.hostname, si.interface_name, i.interface_type, "
        "i.adapter_class, i.is_virtual, si.ip_address, si.discovered_at "
        "FROM subnet_interfaces si LEFT JOIN hosts h ON h.host_id=si.host_id "
        "LEFT JOIN interface_inventory i ON i.id=(SELECT latest.id FROM interface_inventory latest "
        "WHERE latest.host_id=si.host_id AND latest.interface_name=si.interface_name "
        "ORDER BY latest.updated_at DESC, latest.id DESC LIMIT 1) "
        "WHERE si.subnet_id=? ORDER BY si.host_id, si.interface_name, si.ip_address",
        (subnet["id"],),
    )
    subnet["interfaces"] = [dict(item) for item in await interfaces_cursor.fetchall()]
    subnet["health_summary"] = await _subnet_health_summary(
        db, subnet["id"], subnet["interfaces"],
    )
    known_gateways = set(subnet["health_summary"]["known_gateways"])
    if subnet["gateway"]:
        known_gateways.add(subnet["gateway"])
    subnet["known_gateways"] = sorted(known_gateways)
    if subnet["gateway"] is None and len(known_gateways) == 1:
        subnet["gateway"] = next(iter(known_gateways))
    if include_hosts:
        subnet["hosts"] = hosts
    return subnet


@app.get("/api/v2/subnets", response_model=list[dict])
async def list_subnets(db=Depends(get_db)) -> list[dict]:
    cursor = await db.execute(
        "SELECT id, name, cidr, description, discovery_source, gateway, discovered_at, last_discovered_at, "
        "created_at, updated_at FROM subnets ORDER BY name"
    )
    rows = await cursor.fetchall()
    return [await _subnet_inventory(db, row, include_hosts=True) for row in rows]


@app.get("/api/v2/subnets/{subnet_id}", response_model=dict)
async def get_subnet(
    subnet_id: str = PathParam(..., description="Subnet ID"),
    db=Depends(get_db),
) -> dict:
    cursor = await db.execute(
        "SELECT id, name, cidr, description, discovery_source, gateway, discovered_at, last_discovered_at, "
        "created_at, updated_at FROM subnets WHERE id=?",
        (subnet_id,),
    )
    row = await cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Subnet not found")
    return await _subnet_inventory(db, row, include_hosts=True)


@app.post("/api/v2/subnets", response_model=dict, status_code=status.HTTP_201_CREATED)
async def create_subnet(
    subnet: SubnetCreate,
    x_dashboard_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> dict:
    require_dashboard_token(x_dashboard_token)
    import ipaddress
    import sqlite3

    try:
        network = ipaddress.ip_network(subnet.cidr, strict=False)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Subnet CIDR is invalid") from exc
    if not isinstance(network, ipaddress.IPv4Network):
        raise HTTPException(status_code=422, detail="Only IPv4 subnet CIDRs are supported")
    now_ms = int(time.time() * 1000)
    try:
        await db.execute(
            "INSERT INTO subnets(id, name, cidr, description, discovery_source, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, 'manual', ?, ?)",
            (subnet.id, subnet.name, str(network), subnet.description, now_ms, now_ms),
        )
    except sqlite3.IntegrityError as exc:
        raise HTTPException(status_code=409, detail="Subnet ID or CIDR already exists") from exc
    await append_event(
        db,
        event_type="subnet.created",
        summary=f"Subnet {network} configured",
        source="dashboard",
        actor="dashboard",
        detail={"subnet_id": subnet.id, "cidr": str(network)},
        timestamp=now_ms,
    )
    await db.commit()
    cursor = await db.execute(
        "SELECT id, name, cidr, description, discovery_source, gateway, discovered_at, last_discovered_at, "
        "created_at, updated_at FROM subnets WHERE id=?",
        (subnet.id,),
    )
    row = await cursor.fetchone()
    d = _subnet_row_to_dict(row)
    d["host_count"] = 0
    d["online_count"] = 0
    d["stale_count"] = 0
    d["offline_count"] = 0
    d["interfaces"] = []
    return d


# ---------------------------------------------------------------------------
# Hosts
# ---------------------------------------------------------------------------

@app.get("/api/v2/hosts", response_model=list[Host])
async def list_hosts(db=Depends(get_db)) -> list[Host]:
    cursor = await db.execute(
        "SELECT host_id, subnet_id, hostname, status, last_seen, last_ip, "
        "first_seen, created_at, updated_at FROM hosts ORDER BY hostname"
    )
    rows = await cursor.fetchall()
    result = []
    for row in rows:
        item = dict(row)
        item["status"] = effective_host_status(item.get("last_seen"))
        result.append(Host(**item))
    return result


@app.get("/api/v2/hosts/{host_id}", response_model=Host)
async def get_host(
    host_id: str = PathParam(..., description="Host ID"),
    db=Depends(get_db),
) -> Host:
    cursor = await db.execute(
        "SELECT host_id, subnet_id, hostname, status, last_seen, last_ip, "
        "first_seen, created_at, updated_at FROM hosts WHERE host_id=?",
        (host_id,),
    )
    row = await cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Host not found")
    item = dict(row)
    item["status"] = effective_host_status(item.get("last_seen"))
    return Host(**item)


@app.post("/api/v2/hosts", response_model=Host, status_code=status.HTTP_201_CREATED)
async def create_host(
    host: HostCreate,
    db=Depends(get_db),
) -> Host:
    now_ms = int(time.time() * 1000)
    try:
        await db.execute(
            "INSERT INTO hosts(host_id, subnet_id, hostname, status, last_seen, last_ip, "
            "first_seen, created_at, updated_at) "
            "VALUES (?, ?, ?, 'unknown', NULL, NULL, ?, ?, ?)",
            (host.host_id, host.subnet_id, host.hostname, now_ms, now_ms, now_ms),
        )
        await db.commit()
    except Exception:
        raise HTTPException(status_code=409, detail="Host already exists")
    cursor = await db.execute(
        "SELECT host_id, subnet_id, hostname, status, last_seen, last_ip, "
        "first_seen, created_at, updated_at FROM hosts WHERE host_id=?",
        (host.host_id,),
    )
    row = await cursor.fetchone()
    return Host(**dict(row))


@app.patch("/api/v2/hosts/{host_id}", response_model=Host)
async def update_host(
    host_update: HostUpdate,
    host_id: str = PathParam(..., description="Host ID"),
    db=Depends(get_db),
) -> Host:
    cursor = await db.execute("SELECT host_id FROM hosts WHERE host_id=?", (host_id,))
    if await cursor.fetchone() is None:
        raise HTTPException(status_code=404, detail="Host not found")

    updates = []
    params = []
    if host_update.subnet_id is not None:
        updates.append("subnet_id=?")
        params.append(host_update.subnet_id)
    if host_update.hostname is not None:
        updates.append("hostname=?")
        params.append(host_update.hostname)
    if host_update.status is not None:
        updates.append("status=?")
        params.append(host_update.status)
    if host_update.last_seen is not None:
        updates.append("last_seen=?")
        params.append(host_update.last_seen)
    if host_update.last_ip is not None:
        updates.append("last_ip=?")
        params.append(host_update.last_ip)

    if updates:
        updates.append("updated_at=?")
        params.append(int(time.time() * 1000))
        params.append(host_id)
        await db.execute(
            f"UPDATE hosts SET {', '.join(updates)} WHERE host_id=?",
            params,
        )
        await db.commit()

    cursor = await db.execute(
        "SELECT host_id, subnet_id, hostname, status, last_seen, last_ip, "
        "first_seen, created_at, updated_at FROM hosts WHERE host_id=?",
        (host_id,),
    )
    row = await cursor.fetchone()
    return Host(**dict(row))
# ---------------------------------------------------------------------------
# Enrollment
# ---------------------------------------------------------------------------

@app.post("/api/v2/enroll")
async def enroll_agent(
    request: Request,
    payload: dict[str, Any],
    db=Depends(get_db),
) -> dict[str, Any]:
    """Enroll an agent device and receive a credential."""
    # Rate limiting
    client_ip = get_client_ip(request)
    if not rate_limit(client_ip):
        raise HTTPException(status_code=429, detail="Too many enrollment requests")
    
    from server.auth import validate_enrollment_token, generate_device_credential

    host_id = payload.get("host_id")
    hostname = payload.get("hostname")
    enrollment_token = payload.get("enrollment_token")

    if not host_id:
        raise HTTPException(status_code=400, detail="host_id is required")
    if not enrollment_token:
        raise HTTPException(status_code=400, detail="enrollment_token is required")

    # Validate enrollment token
    token_valid = await validate_enrollment_token(enrollment_token, host_id, db)
    if not token_valid or not token_valid.get("is_valid"):
        raise HTTPException(status_code=401, detail="Invalid or expired enrollment token")

    # Create or update host
    now_ms = int(time.time() * 1000)
    cursor = await db.execute("SELECT host_id FROM hosts WHERE host_id=?", (host_id,))
    existing = await cursor.fetchone()

    is_new_host = existing is None
    if existing:
        await db.execute(
            "UPDATE hosts SET hostname=?, updated_at=?, status='online' WHERE host_id=?",
            (hostname or host_id, now_ms, host_id),
        )
    else:
        await db.execute(
            "INSERT INTO hosts(host_id, subnet_id, hostname, status, last_seen, first_seen, created_at, updated_at) "
            "VALUES (?, NULL, ?, 'online', ?, ?, ?, ?)",
            (host_id, hostname or host_id, now_ms, now_ms, now_ms, now_ms),
        )
    await db.commit()

    # Record enrollment event.
    hn = hostname or host_id
    await record_host_event(
        db,
        event_type="host.enrolled",
        host_id=host_id,
        hostname=hn,
        severity="info",
        detail={"is_new_host": is_new_host},
        timestamp=now_ms,
    )
    if is_new_host:
        await record_host_event(
            db,
            event_type="host.first_seen",
            host_id=host_id,
            hostname=hn,
            severity="info",
            timestamp=now_ms,
        )
    await db.commit()

    # Generate device credential
    credential = await generate_device_credential(host_id, db)

    return {
        "accepted": "true",
        "host_id": host_id,
        "credential": credential,
        "message": "Enrollment successful. Store the credential securely.",
    }


@app.get("/api/v2/enroll/{host_id}/credential")
async def get_device_credential(
    host_id: str,
    x_agent_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> dict[str, Any]:
    """Retrieve device credential for an enrolled agent (requires valid credential)."""
    from server.auth import validate_device_credential

    if not x_agent_token or not await validate_device_credential(host_id, x_agent_token, db):
        raise HTTPException(status_code=401, detail="Invalid or missing device credential")

    cursor = await db.execute(
        "SELECT credential_hash FROM device_credentials WHERE host_id=? AND revoked=0",
        (host_id,),
    )
    row = await cursor.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="No active credential found")

    return {
        "host_id": host_id,
        "credential_configured": True,
    }


@app.post("/api/v2/enroll/{host_id}/revoke")
async def revoke_device(
    host_id: str,
    x_agent_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> dict[str, Any]:
    """Revoke a device credential."""
    from server.auth import revoke_device_credential

    if not x_agent_token or not await validate_device_credential(host_id, x_agent_token, db):
        raise HTTPException(status_code=401, detail="Invalid or missing device credential")

    revoked = await revoke_device_credential(host_id, db)
    if not revoked:
        raise HTTPException(status_code=404, detail="No active credential to revoke")

    return {"accepted": "true", "host_id": host_id, "revoked": True}


# ---------------------------------------------------------------------------
# Dashboard session
# ---------------------------------------------------------------------------

@app.post("/api/v2/auth/login")
async def dashboard_login(payload: dict[str, Any]) -> dict[str, Any]:
    """Create a dashboard session from the shared dashboard/agent token.

    Body: {"token": "<NETPULSE_DASHBOARD_TOKEN or NETPULSE_AGENT_TOKEN>"}
    Returns a session token to use as the X-Dashboard-Token header.
    """
    from server.auth import authenticate_dashboard

    provided = payload.get("token")
    if not provided:
        raise HTTPException(status_code=400, detail="token is required")

    session_token = authenticate_dashboard(provided)
    if not session_token:
        raise HTTPException(status_code=401, detail="Invalid dashboard token")

    return {"accepted": "true", "session_token": session_token}


@app.get("/api/v2/auth/verify")
async def dashboard_verify(
    x_dashboard_token: str | None = Header(default=None),
) -> dict[str, Any]:
    """Verify that the caller holds a valid dashboard session.

    Returns 200 {"valid": true} for a live session, 401 for missing/expired.
    Used by the LoginGate to confirm a restored localStorage token is still
    accepted by the current server process.
    """
    require_dashboard_token(x_dashboard_token)
    return {"valid": True}


# ---------------------------------------------------------------------------
# Remote endpoint management (scaffolded, dashboard-authenticated)
# ---------------------------------------------------------------------------

@app.get("/api/v2/hosts/{host_id}/remote")
async def get_remote_host_state(
    host_id: str,
    x_dashboard_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> dict[str, Any]:
    """Return the explicit remote management state for an enrolled host."""
    require_dashboard_token(x_dashboard_token)
    return await _get_remote_host_state(db, host_id)


@app.post("/api/v2/hosts/{host_id}/remote/configure")
async def configure_remote_host_state(
    host_id: str,
    payload: dict[str, Any],
    x_dashboard_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> dict[str, Any]:
    """Store the endpoint's explicit remote-management configuration."""
    require_dashboard_token(x_dashboard_token)
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="payload must be an object")

    cursor = await db.execute("SELECT hostname FROM hosts WHERE host_id=?", (host_id,))
    host_row = await cursor.fetchone()
    if host_row is None:
        raise HTTPException(status_code=404, detail="Host not found")

    management_state = str(payload.get("management_state", "monitoring_only"))
    allowed_states = {"monitoring_only", "remote_management_enabled", "remote_management_unavailable", "agent_offline"}
    if management_state not in allowed_states:
        raise HTTPException(status_code=400, detail="management_state is invalid")

    remote_enabled = bool(payload.get("remote_management_enabled", False))
    execution_identity = str(payload.get("execution_identity", "unknown"))
    elevation_state = str(payload.get("elevation_state", "unknown"))
    service_name = payload.get("service_name")
    service_account = payload.get("service_account")
    configured_by = payload.get("configured_by") or "lab_administrator"
    now_ms = _server_now_ms()

    await db.execute(
        "INSERT INTO remote_endpoint_config(host_id, management_state, remote_management_enabled, execution_identity, elevation_state, service_name, service_account, configured_by, configured_at, updated_at, last_seen) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(host_id) DO UPDATE SET management_state=excluded.management_state, remote_management_enabled=excluded.remote_management_enabled, execution_identity=excluded.execution_identity, elevation_state=excluded.elevation_state, service_name=excluded.service_name, service_account=excluded.service_account, configured_by=excluded.configured_by, configured_at=COALESCE(remote_endpoint_config.configured_at, excluded.configured_at), updated_at=excluded.updated_at, last_seen=excluded.last_seen",
        (
            host_id,
            management_state,
            int(remote_enabled),
            execution_identity,
            elevation_state,
            service_name,
            service_account,
            configured_by,
            now_ms,
            now_ms,
            now_ms,
        ),
    )
    await db.commit()
    await _append_remote_audit(
        db,
        actor="lab_administrator",
        host_id=host_id,
        hostname=host_row[0],
        agent_id=host_id,
        action_type="endpoint_configured",
        action_parameters={
            "management_state": management_state,
            "remote_management_enabled": remote_enabled,
            "execution_identity": execution_identity,
            "elevation_state": elevation_state,
            "service_name": service_name,
            "service_account": service_account,
        },
        result="saved",
        reason=payload.get("reason"),
    )
    return await _get_remote_host_state(db, host_id)


@app.post("/api/v2/remote/jobs")
async def create_remote_job(
    payload: dict[str, Any],
    x_dashboard_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> dict[str, Any]:
    """Create a remote administrative job for an enrolled host."""
    require_dashboard_token(x_dashboard_token)
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="payload must be an object")

    host_id = payload.get("host_id")
    action_type = str(payload.get("action_type") or "").strip()
    if not host_id or not action_type:
        raise HTTPException(status_code=400, detail="host_id and action_type are required")

    cursor = await db.execute("SELECT hostname, status FROM hosts WHERE host_id=?", (host_id,))
    host_row = await cursor.fetchone()
    if host_row is None:
        raise HTTPException(status_code=404, detail="Host not found")

    allowed_action_types = {"powershell","process_terminate","service_start","service_stop","service_restart","shutdown","restart","terminal_session"}
    if action_type not in allowed_action_types:
        raise HTTPException(status_code=400, detail=f"Unsupported action_type: {action_type}")

    request_correlation_id = str(payload.get("request_correlation_id") or f"job-{secrets.token_urlsafe(8)}")
    job_id = str(payload.get("job_id") or f"rjob-{secrets.token_urlsafe(12)}")
    now_ms = _server_now_ms()
    expires_at = int(payload.get("expires_at") or (now_ms + 60000))
    job_exists = await (await db.execute("SELECT 1 FROM remote_action_jobs WHERE job_id=?", (job_id,))).fetchone()
    if job_exists is not None:
        return {"job_id": job_id, "status": "pending", "duplicate": True}

    await db.execute(
        "INSERT INTO remote_action_jobs(job_id, host_id, action_type, status, request_correlation_id, reason, payload, result, created_at, updated_at, expires_at, actor) VALUES (?, ?, ?, 'pending', ?, ?, ?, ?, ?, ?, ?, 'lab_administrator')",
        (
            job_id,
            host_id,
            action_type,
            request_correlation_id,
            payload.get("reason"),
            json.dumps(payload.get("payload") or payload, sort_keys=True),
            json.dumps({"accepted": True}, sort_keys=True),
            now_ms,
            now_ms,
            expires_at,
        ),
    )
    await _append_remote_audit(
        db,
        actor="lab_administrator",
        host_id=host_id,
        hostname=host_row[0],
        agent_id=host_id,
        action_type=f"{action_type}_requested",
        action_parameters={
            "request_correlation_id": request_correlation_id,
            "action_type": action_type,
            "expires_at": expires_at,
            **({"reason": payload.get("reason")} if payload.get("reason") else {}),
        },
        job_id=job_id,
        reason=payload.get("reason"),
        result="accepted",
    )
    await db.commit()
    return {
        "job_id": job_id,
        "host_id": host_id,
        "action_type": action_type,
        "status": "pending",
        "request_correlation_id": request_correlation_id,
        "expires_at": expires_at,
        "accepted": True,
    }


@app.get("/api/v2/remote/jobs")
async def list_remote_jobs(
    host_id: str | None = Query(default=None),
    x_dashboard_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> dict[str, Any]:
    """List remote action jobs for the dashboard administrator."""
    require_dashboard_token(x_dashboard_token)
    if host_id:
        cursor = await db.execute(
            "SELECT job_id, host_id, action_type, status, request_correlation_id, reason, payload, result, error_detail, created_at, updated_at, delivered_at, completed_at, expires_at, actor FROM remote_action_jobs WHERE host_id=? ORDER BY created_at DESC LIMIT 200",
            (host_id,),
        )
    else:
        cursor = await db.execute(
            "SELECT job_id, host_id, action_type, status, request_correlation_id, reason, payload, result, error_detail, created_at, updated_at, delivered_at, completed_at, expires_at, actor FROM remote_action_jobs ORDER BY created_at DESC LIMIT 200"
        )
    rows = []
    for row in await cursor.fetchall():
        rows.append({
            "job_id": row[0],
            "host_id": row[1],
            "action_type": row[2],
            "status": row[3],
            "request_correlation_id": row[4],
            "reason": row[5],
            "payload": json.loads(row[6] or "{}") if row[6] else {},
            "result": row[7],
            "error_detail": row[8],
            "created_at": row[9],
            "updated_at": row[10],
            "delivered_at": row[11],
            "completed_at": row[12],
            "expires_at": row[13],
            "actor": row[14],
        })
    return {"jobs": rows, "count": len(rows)}


@app.get("/api/v2/remote/jobs/{job_id}")
async def get_remote_job(
    job_id: str,
    x_dashboard_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> dict[str, Any]:
    """Fetch a single remote action job."""
    require_dashboard_token(x_dashboard_token)
    cursor = await db.execute(
        "SELECT job_id, host_id, action_type, status, request_correlation_id, reason, payload, result, error_detail, created_at, updated_at, delivered_at, completed_at, expires_at, actor FROM remote_action_jobs WHERE job_id=?",
        (job_id,),
    )
    row = await cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Remote job not found")
    return {
        "job_id": row[0],
        "host_id": row[1],
        "action_type": row[2],
        "status": row[3],
        "request_correlation_id": row[4],
        "reason": row[5],
        "payload": json.loads(row[6] or "{}") if row[6] else {},
        "result": row[7],
        "error_detail": row[8],
        "created_at": row[9],
        "updated_at": row[10],
        "delivered_at": row[11],
        "completed_at": row[12],
        "expires_at": row[13],
        "actor": row[14],
    }


@app.post("/api/v2/remote/terminal-sessions")
async def create_remote_terminal_session(
    payload: dict[str, Any],
    x_dashboard_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> dict[str, Any]:
    """Create a tracked remote terminal session for a remotely managed host."""
    require_dashboard_token(x_dashboard_token)
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="payload must be an object")

    host_id = payload.get("host_id")
    session_id = str(payload.get("session_id") or f"term-{secrets.token_urlsafe(12)}")
    if not host_id:
        raise HTTPException(status_code=400, detail="host_id is required")

    cursor = await db.execute("SELECT hostname FROM hosts WHERE host_id=?", (host_id,))
    host_row = await cursor.fetchone()
    if host_row is None:
        raise HTTPException(status_code=404, detail="Host not found")

    now_ms = _server_now_ms()
    expires_at = int(payload.get("expires_at") or (now_ms + 1800000))
    metadata = payload.get("metadata") or {}
    execution_identity = str(payload.get("execution_identity") or "unknown")
    elevation_state = str(payload.get("elevation_state") or "unknown")

    await db.execute(
        "INSERT INTO remote_terminal_sessions(session_id, host_id, status, execution_identity, elevation_state, created_by, created_at, updated_at, expires_at, last_activity, terminal_type, metadata) VALUES (?, ?, 'active', ?, ?, 'lab_administrator', ?, ?, ?, ?, ?, ?)",
        (
            session_id,
            host_id,
            execution_identity,
            elevation_state,
            now_ms,
            now_ms,
            expires_at,
            now_ms,
            str(payload.get("terminal_type") or "powershell"),
            json.dumps(metadata, sort_keys=True),
        ),
    )
    await _append_remote_audit(
        db,
        actor="lab_administrator",
        host_id=host_id,
        hostname=host_row[0],
        agent_id=host_id,
        action_type="terminal_session_opened",
        action_parameters={
            "session_id": session_id,
            "terminal_type": payload.get("terminal_type") or "powershell",
            "execution_identity": execution_identity,
            "elevation_state": elevation_state,
            "expires_at": expires_at,
        },
        result="created",
    )
    await db.commit()
    return {
        "session_id": session_id,
        "host_id": host_id,
        "status": "active",
        "execution_identity": execution_identity,
        "elevation_state": elevation_state,
        "created_at": now_ms,
        "expires_at": expires_at,
    }


@app.get("/api/v2/remote/terminal-sessions")
async def list_remote_terminal_sessions(
    host_id: str | None = Query(default=None),
    x_dashboard_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> dict[str, Any]:
    """List tracked terminal sessions."""
    require_dashboard_token(x_dashboard_token)
    if host_id:
        cursor = await db.execute(
            "SELECT session_id, host_id, status, execution_identity, elevation_state, created_by, created_at, updated_at, expires_at, last_activity, terminal_type, metadata FROM remote_terminal_sessions WHERE host_id=? ORDER BY created_at DESC LIMIT 200",
            (host_id,),
        )
    else:
        cursor = await db.execute(
            "SELECT session_id, host_id, status, execution_identity, elevation_state, created_by, created_at, updated_at, expires_at, last_activity, terminal_type, metadata FROM remote_terminal_sessions ORDER BY created_at DESC LIMIT 200"
        )
    rows = []
    for row in await cursor.fetchall():
        rows.append({
            "session_id": row[0],
            "host_id": row[1],
            "status": row[2],
            "execution_identity": row[3],
            "elevation_state": row[4],
            "created_by": row[5],
            "created_at": row[6],
            "updated_at": row[7],
            "expires_at": row[8],
            "last_activity": row[9],
            "terminal_type": row[10],
            "metadata": json.loads(row[11] or "{}") if row[11] else {},
        })
    return {"sessions": rows, "count": len(rows)}


@app.get("/api/v2/remote/history")
async def list_remote_history(
    host_id: str | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=500),
    x_dashboard_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> dict[str, Any]:
    """Return remote management audit history for the dashboard."""
    require_dashboard_token(x_dashboard_token)
    if host_id:
        cursor = await db.execute(
            "SELECT id, actor, host_id, hostname, agent_id, action_type, action_parameters, reason, job_id, execution_identity, result, error_detail, created_at FROM remote_admin_audit WHERE host_id=? ORDER BY created_at DESC LIMIT ?",
            (host_id, limit),
        )
    else:
        cursor = await db.execute(
            "SELECT id, actor, host_id, hostname, agent_id, action_type, action_parameters, reason, job_id, execution_identity, result, error_detail, created_at FROM remote_admin_audit ORDER BY created_at DESC LIMIT ?",
            (limit,),
        )
    rows = []
    for row in await cursor.fetchall():
        rows.append({
            "id": row[0],
            "actor": row[1],
            "host_id": row[2],
            "hostname": row[3],
            "agent_id": row[4],
            "action_type": row[5],
            "action_parameters": json.loads(row[6] or "{}") if row[6] else {},
            "reason": row[7],
            "job_id": row[8],
            "execution_identity": row[9],
            "result": row[10],
            "error_detail": row[11],
            "created_at": row[12],
        })
    return {"events": rows, "count": len(rows)}


# ---------------------------------------------------------------------------
# JEA remote execution endpoints (dashboard-authenticated)
# ---------------------------------------------------------------------------

@app.post("/api/v2/remote/execute")
async def remote_execute(
    payload: dict[str, Any],
    x_dashboard_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> dict[str, Any]:
    """Execute an approved NetPulse JEA function on a remote Windows host.

    Connects to the target's NetPulseAdmin JEA endpoint via PowerShell
    Remoting (WinRM) using Kerberos/Negotiate authentication.  Only functions
    listed in the JEA role capability are allowed.
    """
    require_dashboard_token(x_dashboard_token)

    if not jea_execution.is_jea_available():
        raise HTTPException(
            status_code=503,
            detail="PowerShell remoting is not available on this backend",
        )

    host_id = payload.get("host_id")
    function_name = payload.get("function")
    params = payload.get("params") or {}
    reason = payload.get("reason")
    job_id = payload.get("job_id")

    if not host_id or not function_name:
        raise HTTPException(
            status_code=400, detail="host_id and function are required"
        )

    if function_name not in jea_execution.APPROVED_JEA_FUNCTIONS:
        raise HTTPException(
            status_code=400, detail=f"Function not approved for JEA: {function_name}"
        )

    cursor = await db.execute(
        "SELECT hostname FROM hosts WHERE host_id=?", (host_id,)
    )
    host_row = await cursor.fetchone()
    if host_row is None:
        raise HTTPException(status_code=404, detail="Host not found")
    hostname = host_row[0] or host_id

    cursor = await db.execute(
        "SELECT remote_management_enabled FROM remote_endpoint_config WHERE host_id=?",
        (host_id,),
    )
    cfg = await cursor.fetchone()
    if cfg is None or not bool(cfg[0]):
        raise HTTPException(
            status_code=403,
            detail="Remote management is not enabled for this host",
        )

    result = await jea_execution.run_jea_command(hostname, function_name, params)

    now_ms = int(time.time() * 1000)
    await _append_remote_audit(
        db,
        actor="lab_administrator",
        host_id=host_id,
        hostname=hostname,
        agent_id=host_id,
        action_type=f"jea_{function_name}",
        action_parameters={"function": function_name, "params": params},
        reason=reason,
        job_id=job_id,
        execution_identity="LocalSystem",
        result="success" if result["success"] else "failed",
        error_detail=result.get("error"),
    )
    await db.commit()

    return {
        "host_id": host_id,
        "hostname": hostname,
        "function": function_name,
        "success": result["success"],
        "output": result.get("output"),
        "error": result.get("error"),
        "exit_code": result.get("exit_code"),
    }

@app.post("/api/v2/remote/sessions")
async def create_remote_session(
    payload: dict[str, Any],
    x_dashboard_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> dict[str, Any]:
    """Create a persistent JEA remoting session to a remote Windows host."""
    require_dashboard_token(x_dashboard_token)

    if not jea_execution.is_jea_available():
        raise HTTPException(
            status_code=503,
            detail="PowerShell remoting is not available on this backend",
        )

    host_id = payload.get("host_id")
    ttl_seconds = int(payload.get("ttl_seconds", 3600))
    reason = payload.get("reason")

    if not host_id:
        raise HTTPException(status_code=400, detail="host_id is required")

    cursor = await db.execute("SELECT hostname FROM hosts WHERE host_id=?", (host_id,))
    host_row = await cursor.fetchone()
    if host_row is None:
        raise HTTPException(status_code=404, detail="Host not found")
    hostname = host_row[0] or host_id

    cursor = await db.execute(
        "SELECT remote_management_enabled FROM remote_endpoint_config WHERE host_id=?", (host_id,)
    )
    cfg = await cursor.fetchone()
    if cfg is None or not bool(cfg[0]):
        raise HTTPException(
            status_code=403, detail="Remote management is not enabled for this host"
        )

    result = await jea_execution.create_jea_session(hostname, ttl_seconds)

    if not result["success"]:
        await _append_remote_audit(
            db,
            actor="lab_administrator",
            host_id=host_id,
            hostname=hostname,
            agent_id=host_id,
            action_type="jea_session_create",
            action_parameters={"host_id": host_id, "ttl_seconds": ttl_seconds},
            reason=reason,
            result="failed",
            error_detail=result.get("error"),
        )
        await db.commit()
        raise HTTPException(
            status_code=502, detail="Failed to create JEA session: " + str(result.get("error"))
        )

    session_id = result["session_id"]

    # Record the session in the remote_terminal_sessions table.
    now_ms = int(time.time() * 1000)
    await db.execute(
        """INSERT INTO remote_terminal_sessions
           (session_id, host_id, status, execution_identity, elevation_state,
            created_by, created_at, updated_at, expires_at, last_activity,
            terminal_type, metadata)
           VALUES (?, ?, 'active', ?, 'elevated', 'lab_administrator', ?, ?, ?, ?, 'powershell', ?)""",
        (
            session_id,
            host_id,
            result["execution_identity"],
            now_ms,
            now_ms,
            result["expires_at"],
            now_ms,
            json.dumps(result.get("metadata", {})),
        ),
    )
    await db.commit()

    await _append_remote_audit(
        db,
        actor="lab_administrator",
        host_id=host_id,
        hostname=hostname,
        agent_id=host_id,
        action_type="jea_session_create",
        action_parameters={"session_id": session_id, "ttl_seconds": ttl_seconds},
        reason=reason,
        job_id=session_id,
        execution_identity=result["execution_identity"],
        result="success",
    )
    await db.commit()

    return {
        "session_id": session_id,
        "host_id": host_id,
        "hostname": hostname,
        "status": "active",
        "execution_identity": result["execution_identity"],
        "endpoint_name": jea_execution.JEA_ENDPOINT_NAME,
        "expires_at": result["expires_at"],
    }

@app.post("/api/v2/remote/sessions/{session_id}/execute")
async def execute_in_session(
    session_id: str,
    payload: dict[str, Any],
    x_dashboard_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> dict[str, Any]:
    """Execute an approved JEA function within an existing persistent session."""
    require_dashboard_token(x_dashboard_token)

    if not jea_execution.is_jea_available():
        raise HTTPException(
            status_code=503,
            detail="PowerShell remoting is not available on this backend",
        )

    function_name = payload.get("function")
    params = payload.get("params") or {}
    reason = payload.get("reason")

    if not function_name:
        raise HTTPException(status_code=400, detail="function is required")

    result = await jea_execution.run_in_jea_session(session_id, function_name, params)

    if not result["success"]:
        session = jea_execution.get_jea_session(session_id)
        host_id = session["host_id"] if session else "unknown"
        hostname = host_id
        await _append_remote_audit(
            db,
            actor="lab_administrator",
            host_id=host_id,
            hostname=hostname,
            agent_id=host_id,
            action_type=f"jea_{function_name}",
            action_parameters={"session_id": session_id, "function": function_name, "params": params},
            reason=reason,
            job_id=session_id,
            execution_identity="LocalSystem",
            result="failed",
            error_detail=result.get("error"),
        )
        await db.commit()
        raise HTTPException(
            status_code=502,
            detail=f"JEA execution failed: {result.get('error')}",
        )

    session = jea_execution.get_jea_session(session_id)
    host_id = session["host_id"] if session else "unknown"
    hostname = host_id

    await _append_remote_audit(
        db,
        actor="lab_administrator",
        host_id=host_id,
        hostname=hostname,
        agent_id=host_id,
        action_type=f"jea_{function_name}",
        action_parameters={"session_id": session_id, "function": function_name, "params": params},
        reason=reason,
        job_id=session_id,
        execution_identity="LocalSystem",
        result="success",
    )
    await db.commit()

    return {
        "session_id": session_id,
        "function": function_name,
        "success": True,
        "output": result.get("output"),
        "error": result.get("error"),
        "exit_code": result.get("exit_code"),
    }


@app.delete("/api/v2/remote/sessions/{session_id}")
async def close_remote_session(
    session_id: str,
    x_dashboard_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> dict[str, Any]:
    """Close a persistent JEA remoting session."""
    require_dashboard_token(x_dashboard_token)

    session = jea_execution.get_jea_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    host_id = session["host_id"]
    hostname = host_id

    result = await jea_execution.close_jea_session(session_id)

    await db.execute(
        "UPDATE remote_terminal_sessions SET status='closed', updated_at=? WHERE session_id=?",
        (int(time.time() * 1000), session_id),
    )
    await db.commit()

    await _append_remote_audit(
        db,
        actor="lab_administrator",
        host_id=host_id,
        hostname=hostname,
        agent_id=host_id,
        action_type="jea_session_close",
        action_parameters={"session_id": session_id},
        job_id=session_id,
        execution_identity="LocalSystem",
        result="success",
    )
    await db.commit()

    return {"session_id": session_id, "status": "closed"}


@app.get("/api/v2/remote/sessions")
async def list_remote_sessions_endpoint(
    host_id: str | None = Query(default=None),
    x_dashboard_token: str | None = Header(default=None),
) -> dict[str, Any]:
    """List active JEA remoting sessions."""
    require_dashboard_token(x_dashboard_token)

    sessions = jea_execution.list_jea_sessions(host_id)
    return {"sessions": sessions, "count": len(sessions)}


# ---------------------------------------------------------------------------
# Enrollment token issuance (admin)
# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# Enrollment token issuance (admin)
# ---------------------------------------------------------------------------

@app.post("/api/v2/enroll/token", status_code=status.HTTP_201_CREATED)
async def create_enrollment_token(
    request: Request,
    payload: dict[str, Any],
    x_dashboard_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> dict[str, Any]:
    """Issue a one-time enrollment token for a host (admin/dashboard).

    Requires a valid dashboard session and NETPULSE_ENROLLMENT_TOKEN_SECRET.
    Returns the plaintext token to be delivered to the target agent out of band.
    """
    require_dashboard_token(x_dashboard_token)

    if not os.getenv("NETPULSE_ENROLLMENT_TOKEN_SECRET"):
        raise HTTPException(status_code=500, detail="Enrollment not configured")

    host_id = payload.get("host_id")
    if not isinstance(host_id, str) or not host_id or len(host_id) > 128:
        raise HTTPException(status_code=400, detail="host_id must be a non-empty string of at most 128 characters")
    import re
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", host_id):
        raise HTTPException(status_code=400, detail="host_id contains unsupported characters")

    # Enrollment token rows reference hosts. Create a pending/unknown host now
    # so a never-before-seen agent can be enrolled without a manual DB insert.
    now_ms = int(time.time() * 1000)
    cursor = await db.execute("SELECT host_id FROM hosts WHERE host_id=?", (host_id,))
    if await cursor.fetchone() is None:
        await db.execute(
            "INSERT INTO hosts(host_id, subnet_id, hostname, status, last_seen, last_ip, first_seen, created_at, updated_at) "
            "VALUES (?, NULL, ?, 'unknown', NULL, NULL, ?, ?, ?)",
            (host_id, host_id, now_ms, now_ms, now_ms),
        )
        await db.commit()

    max_uses = int(payload.get("max_uses", 1))
    ttl_hours = int(payload.get("ttl_hours", 24))

    plain_token, token_hash = generate_enrollment_token(
        host_id=host_id, max_uses=max_uses, ttl_hours=ttl_hours
    )

    now = int(time.time())
    token_id = f"enroll-{secrets.token_urlsafe(8)}"

    await db.execute(
        "INSERT OR REPLACE INTO enrollment_tokens "
        "(id, token_hash, host_id, created_at, expires_at, max_uses, use_count) "
        "VALUES (?, ?, ?, ?, ?, ?, 0)",
        (token_id, token_hash, host_id, now, now + ttl_hours * 3600, max_uses),
    )
    await db.commit()

    return {
        "accepted": "true",
        "host_id": host_id,
        "enrollment_token": plain_token,
        "expires_in_seconds": ttl_hours * 3600,
    }


@app.get("/api/v2/hosts/{host_id}/metrics", response_model=MetricListResponse)
async def get_host_metrics(
    host_id: str = PathParam(..., description="Host ID"),
    metric_id: str | None = Query(default=None, description="Filter by metric ID"),
    from_ts: int | None = Query(default=None, alias="from", description="Start timestamp (UTC epoch ms)"),
    to_ts: int | None = Query(default=None, alias="to", description="End timestamp (UTC epoch ms)"),
    step: str | None = Query(default=None, description="Resolution: raw, 1m, or 1h"),
    limit: int = Query(default=100, ge=1, le=10000),
    db=Depends(get_db),
) -> MetricListResponse:
    cursor = await db.execute("SELECT host_id FROM hosts WHERE host_id=?", (host_id,))
    if await cursor.fetchone() is None:
        raise HTTPException(status_code=404, detail="Host not found")

    # Validate metric_id if provided
    if metric_id and metric_id not in VALID_METRIC_IDS:
        raise HTTPException(status_code=400, detail=f"Invalid metric_id: {metric_id}")

    # Validate time range
    if from_ts is not None and to_ts is not None and from_ts > to_ts:
        raise HTTPException(status_code=400, detail="from must be <= to")

    # Determine source table and query
    table = "metrics"
    select_cols = "id, host_id, metric_id, value, unit, dimensions, timestamp"
    timestamp_column = "timestamp"

    if step == "1m":
        table = "metrics_1m"
        timestamp_column = "bucket_start"
        select_cols = "id, host_id, metric_id, avg_value as value, unit, dimensions, bucket_start as timestamp"
    elif step == "1h":
        table = "metrics_1h"
        timestamp_column = "bucket_start"
        select_cols = "id, host_id, metric_id, avg_value as value, unit, dimensions, bucket_start as timestamp"

    # Build WHERE clause
    where_clauses = ["host_id=?"]
    params = [host_id]

    if metric_id:
        where_clauses.append("metric_id=?")
        params.append(metric_id)

    if from_ts is not None:
        where_clauses.append(f"{timestamp_column}>=?")
        params.append(from_ts)

    if to_ts is not None:
        where_clauses.append(f"{timestamp_column}<=?")
        params.append(to_ts)

    where_sql = " AND ".join(where_clauses)
    # Select the most recent N samples, then return them oldest-to-newest for charts.
    query = f"SELECT {select_cols} FROM {table} WHERE {where_sql} ORDER BY {timestamp_column} DESC LIMIT ?"
    params.append(limit)

    cursor = await db.execute(query, tuple(params))
    rows = list(reversed(await cursor.fetchall()))
    points = []
    for row in rows:
        d = dict(row)
        # Parse dimensions JSON string into dict
        if isinstance(d.get("dimensions"), str):
            try:
                import json
                d["dimensions"] = json.loads(d["dimensions"])
            except Exception:
                d["dimensions"] = {}
        points.append(MetricPointResponse(**d))

    return MetricListResponse(host_id=host_id, metric_id=metric_id or "", points=points)


@app.get("/api/v2/network-health")
async def get_network_health(
    host_id: str | None = Query(default=None),
    interface_name: str | None = Query(default=None, min_length=1, max_length=256),
    subnet_id: str | None = Query(default=None),
    from_ts: int | None = Query(default=None, alias="from"),
    to_ts: int | None = Query(default=None, alias="to"),
    limit: int = Query(default=5000, ge=1, le=50000),
    x_dashboard_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> dict[str, Any]:
    """Return real interface inventory and the latest measurements in a time window."""
    require_dashboard_token(x_dashboard_token)
    now_ms = int(time.time() * 1000)
    window_from = from_ts if from_ts is not None else now_ms - 60 * 60 * 1000
    window_to = to_ts if to_ts is not None else now_ms
    if window_from > window_to:
        raise HTTPException(status_code=400, detail="from must be <= to")

    if subnet_id:
        subnet_cursor = await db.execute("SELECT id FROM subnets WHERE id=?", (subnet_id,))
        if await subnet_cursor.fetchone() is None:
            raise HTTPException(status_code=404, detail="Subnet not found")

    host_sql = "SELECT host_id, hostname, status FROM hosts"
    host_params: tuple[Any, ...] = ()
    if host_id:
        host_sql += " WHERE host_id=?"
        host_params = (host_id,)
    host_sql += " ORDER BY hostname, host_id"
    host_cursor = await db.execute(host_sql, host_params)
    host_rows = await host_cursor.fetchall()
    if host_id and not host_rows:
        raise HTTPException(status_code=404, detail="Host not found")
    host_map = {row["host_id"]: dict(row) for row in host_rows}
    host_ids = list(host_map)

    interfaces: list[dict[str, Any]] = []
    if host_ids:
        host_placeholders = ",".join("?" for _ in host_ids)
        interface_where = [
            f"i.host_id IN ({host_placeholders})",
            "i.id=(SELECT latest.id FROM interface_inventory latest "
            "WHERE latest.host_id=i.host_id AND latest.interface_name=i.interface_name "
            "ORDER BY latest.updated_at DESC, latest.id DESC LIMIT 1)",
        ]
        interface_params: list[Any] = list(host_ids)
        if interface_name:
            interface_where.append("i.interface_name=?")
            interface_params.append(interface_name)
        if subnet_id:
            interface_where.append(
                "EXISTS (SELECT 1 FROM subnet_interfaces si WHERE si.host_id=i.host_id "
                "AND si.interface_name=i.interface_name AND si.subnet_id=?)"
            )
            interface_params.append(subnet_id)
        interface_cursor = await db.execute(
            "SELECT i.host_id, h.hostname, h.status AS host_status, i.interface_name, "
            "i.interface_type, i.adapter_class, i.ip_addresses, i.prefix_lengths, "
            "i.netmasks, i.updated_at FROM interface_inventory i "
            "JOIN hosts h ON h.host_id=i.host_id WHERE "
            + " AND ".join(interface_where)
            + " ORDER BY h.hostname, i.interface_name",
            tuple(interface_params),
        )
        interface_rows = await interface_cursor.fetchall()

        interface_host_ids = {row["host_id"] for row in interface_rows}
        if subnet_id or interface_name:
            host_ids_for_probes = sorted(interface_host_ids)
        else:
            host_ids_for_probes = host_ids

        memberships_by_interface: dict[tuple[str, str, str], list[dict[str, str]]] = {}
        if interface_host_ids:
            membership_placeholders = ",".join("?" for _ in interface_host_ids)
            membership_params: list[Any] = sorted(interface_host_ids)
            membership_sql = (
                "SELECT si.host_id, si.interface_name, si.ip_address, s.id AS subnet_id, "
                "s.cidr, s.name FROM subnet_interfaces si JOIN subnets s ON s.id=si.subnet_id "
                f"WHERE si.host_id IN ({membership_placeholders})"
            )
            if subnet_id:
                membership_sql += " AND s.id=?"
                membership_params.append(subnet_id)
            membership_cursor = await db.execute(membership_sql, tuple(membership_params))
            for membership in await membership_cursor.fetchall():
                key = (
                    membership["host_id"],
                    membership["interface_name"],
                    membership["ip_address"],
                )
                memberships_by_interface.setdefault(key, []).append({
                    "subnet_id": membership["subnet_id"],
                    "cidr": membership["cidr"],
                    "name": membership["name"],
                })

        import json
        interface_index: dict[tuple[str, str], dict[str, Any]] = {}
        for row in interface_rows:
            try:
                ip_addresses = json.loads(row["ip_addresses"] or "[]")
                prefixes = json.loads(row["prefix_lengths"] or "[]")
                netmasks = json.loads(row["netmasks"] or "[]")
            except (TypeError, json.JSONDecodeError):
                ip_addresses, prefixes, netmasks = [], [], []
            associations: list[dict[str, Any]] = []
            for evidence in ipv4_associations(ip_addresses, prefixes, netmasks):
                memberships = memberships_by_interface.get((
                    row["host_id"], row["interface_name"], evidence["ip_address"],
                ), [])
                if memberships:
                    associations.extend({**evidence, **membership} for membership in memberships)
                else:
                    associations.append(evidence)
            item = {
                "host_id": row["host_id"],
                "hostname": row["hostname"],
                "host_status": row["host_status"],
                "interface_name": row["interface_name"],
                "interface_type": row["interface_type"],
                "adapter_class": row["adapter_class"],
                "ip_addresses": ip_addresses,
                "associations": associations,
                "updated_at": row["updated_at"],
                "measurements": {},
            }
            interfaces.append(item)
            interface_index[(row["host_id"], row["interface_name"])] = item
    else:
        host_ids_for_probes = []
        interface_index = {}

    host_probes = {
        host_id_value: {
            "host_id": host_id_value,
            "hostname": host_map[host_id_value]["hostname"],
            "measurements": {},
        }
        for host_id_value in host_ids_for_probes
    }

    measurement_ids = (
        "net.interface_up", "net.rx", "net.tx", "probe.gateway",
        "probe.latency", "probe.jitter", "probe.loss", "probe.dns", "internet.check",
    )
    if host_ids_for_probes:
        host_placeholders = ",".join("?" for _ in host_ids_for_probes)
        metric_placeholders = ",".join("?" for _ in measurement_ids)
        metric_cursor = await db.execute(
            "SELECT id, host_id, metric_id, value, unit, dimensions, timestamp FROM metrics "
            f"WHERE host_id IN ({host_placeholders}) AND metric_id IN ({metric_placeholders}) "
            "AND timestamp>=? AND timestamp<=? ORDER BY timestamp DESC, id DESC LIMIT ?",
            (*host_ids_for_probes, *measurement_ids, window_from, window_to, limit),
        )
        for metric in await metric_cursor.fetchall():
            try:
                dimensions = json.loads(metric["dimensions"] or "{}")
            except (TypeError, json.JSONDecodeError):
                dimensions = {}
            measurement = {
                "value": metric["value"],
                "unit": metric["unit"],
                "timestamp": metric["timestamp"],
                "dimensions": dimensions,
            }
            interface_key = dimensions.get("interface")
            interface_ip = dimensions.get("interface_ip")
            candidate = interface_index.get((metric["host_id"], interface_key)) if interface_key else None
            if candidate is None and interface_ip:
                candidate = next(
                    (
                        item for item in interfaces
                        if item["host_id"] == metric["host_id"]
                        and interface_ip in item["ip_addresses"]
                    ),
                    None,
                )
            target = (
                candidate["measurements"]
                if candidate is not None
                else host_probes[metric["host_id"]]["measurements"]
            )
            target.setdefault(metric["metric_id"], measurement)

    return {
        "window_from": window_from,
        "window_to": window_to,
        "interfaces": interfaces,
        "host_probes": list(host_probes.values()),
    }


# ---------------------------------------------------------------------------
# Canonical Metrics Ingestion (/api/v2/metrics)
# ---------------------------------------------------------------------------

@app.post("/api/v2/metrics", status_code=status.HTTP_202_ACCEPTED)
async def ingest_metrics(
    payload: dict[str, Any],
    x_agent_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> dict[str, Any]:
    """Canonical metric ingestion endpoint."""
    host_id = payload.get("host_id")
    points = payload.get("points", [])
    batch_id = payload.get("batch_id")

    if not host_id:
        raise HTTPException(status_code=400, detail="host_id is required")

    if not isinstance(points, list):
        raise HTTPException(status_code=400, detail="points must be a list")

    if len(points) > 1000:
        raise HTTPException(status_code=400, detail="batch size exceeds 1000 points limit")

    cursor = await db.execute("SELECT host_id FROM hosts WHERE host_id=?", (host_id,))
    if await cursor.fetchone() is None:
        raise HTTPException(status_code=404, detail="Host not found")

    if not x_agent_token:
        raise HTTPException(status_code=401, detail="agent authentication required")
    credential_ok = await validate_device_credential(host_id, x_agent_token, db)
    if not credential_ok:
        raise HTTPException(status_code=401, detail="invalid device credential")

    if batch_id:
        existing = await db.execute(
            "SELECT id, status FROM ingest_batches WHERE id=? AND host_id=?",
            (batch_id, host_id),
        )
        row = await existing.fetchone()
        if row:
            return {
                "accepted": "true",
                "batch_id": row[0],
                "host_id": host_id,
                "status": row[1],
            }

    now_ms = int(time.time() * 1000)
    valid_points = []
    for point in points:
        metric_id = point.get("metric_id")
        if not metric_id or metric_id not in VALID_METRIC_IDS:
            raise HTTPException(status_code=400, detail=f"Invalid metric_id: {metric_id}")
        unit = point.get("unit")
        expected_unit = VALID_METRIC_IDS[metric_id]
        if unit != expected_unit:
            raise HTTPException(status_code=400, detail=f"Unit mismatch for {metric_id}")
        value = point.get("value")
        if value is None:
            raise HTTPException(status_code=400, detail=f"Missing value for {metric_id}")
        try:
            value = float(value)
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail=f"Invalid value for {metric_id}")
        timestamp = point.get("timestamp")
        if timestamp is None:
            raise HTTPException(status_code=400, detail=f"Missing timestamp for {metric_id}")
        try:
            timestamp = int(timestamp)
            if timestamp < 0:
                raise ValueError
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail=f"Invalid timestamp for {metric_id}")
        dimensions = point.get("dimensions", {})
        if not isinstance(dimensions, dict):
            raise HTTPException(status_code=400, detail=f"Invalid dimensions for {metric_id}")
        import json
        dimensions_json = json.dumps(dimensions, sort_keys=True)
        valid_points.append((host_id, metric_id, value, unit, dimensions_json, timestamp))

    await db.execute("BEGIN IMMEDIATE")
    # Allocate the exact ID before insert. Looking up the newest batch by
    # received_at is racy when two batches for one host arrive concurrently.
    batch_id_final = batch_id or secrets.token_urlsafe(16)
    await db.execute(
        "INSERT INTO ingest_batches(id, host_id, received_at, record_count, status) "
        "VALUES (?, ?, ?, ?, 'pending')",
        (batch_id_final, host_id, now_ms, len(valid_points)),
    )

    for hp, mid, val, uni, dims_json, ts in valid_points:
        await db.execute(
            "INSERT INTO metrics(host_id, metric_id, value, unit, dimensions, timestamp) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (hp, mid, val, uni, dims_json, ts),
        )

    await db.execute("UPDATE ingest_batches SET status='processed' WHERE id=?", (batch_id_final,))
    await db.commit()

    if valid_points:
        minute_buckets = set()
        hour_buckets = set()
        for hp, mid, val, uni, dims_json, ts in valid_points:
            minute_buckets.add((ts // 60000) * 60000)
            hour_buckets.add((ts // 3600000) * 3600000)

        for bucket in minute_buckets:
            cursor = await db.execute(
                "SELECT metric_id, unit, dimensions, AVG(value), MIN(value), MAX(value), COUNT(*) "
                "FROM metrics WHERE host_id=? AND timestamp>=? AND timestamp<? "
                "GROUP BY metric_id, unit, dimensions",
                (host_id, bucket, bucket + 60000),
            )
            rows = await cursor.fetchall()
            for row in rows:
                agg_func = get_agg_function(row[0])
                agg_value = row[5] if agg_func == "MAX" else row[3]
                await db.execute(
                    "INSERT OR REPLACE INTO metrics_1m(host_id, metric_id, unit, dimensions, bucket_start, avg_value, min_value, max_value, count, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (host_id, row[0], row[1], row[2], bucket, agg_value, row[4], row[5], row[6], now_ms),
                )

        for bucket in hour_buckets:
            cursor = await db.execute(
                "SELECT metric_id, unit, dimensions, AVG(value), MIN(value), MAX(value), COUNT(*) "
                "FROM metrics WHERE host_id=? AND timestamp>=? AND timestamp<? "
                "GROUP BY metric_id, unit, dimensions",
                (host_id, bucket, bucket + 3600000),
            )
            rows = await cursor.fetchall()
            for row in rows:
                agg_func = get_agg_function(row[0])
                agg_value = row[5] if agg_func == "MAX" else row[3]
                await db.execute(
                    "INSERT OR REPLACE INTO metrics_1h(host_id, metric_id, unit, dimensions, bucket_start, avg_value, min_value, max_value, count, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (host_id, row[0], row[1], row[2], bucket, agg_value, row[4], row[5], row[6], now_ms),
                )
        await db.commit()

    latest_ts = max((p[5] for p in valid_points), default=0)
    if latest_ts:
        await db.execute(
            "UPDATE hosts SET last_seen=?, updated_at=? WHERE host_id=?",
            (latest_ts, now_ms, host_id),
        )
        await db.commit()

    return {"accepted": "true", "batch_id": batch_id_final, "host_id": host_id}


# ---------------------------------------------------------------------------
# ProcessSnapshots
# ---------------------------------------------------------------------------

class ProcessSnapshotCreate(BaseModel):
    host_id: str
    pid: int
    name: str
    cpu_pct: float | None = None
    mem_bytes: int | None = None
    threads: int | None = None
    start_time: int | None = None
    cmdline: str | None = None
    timestamp: int | None = None


@app.post("/api/v2/processes", status_code=status.HTTP_202_ACCEPTED)
async def ingest_process_snapshot(
    snapshot: ProcessSnapshotCreate,
    x_agent_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> dict[str, Any]:
    """Ingest a single process snapshot for a host."""
    if not x_agent_token:
        raise HTTPException(status_code=401, detail="agent authentication required")

    credential_ok = await validate_device_credential(snapshot.host_id, x_agent_token, db)
    if not credential_ok:
        raise HTTPException(status_code=401, detail="invalid device credential")

    now_ms = int(time.time() * 1000)
    if snapshot.timestamp is None:
        snapshot.timestamp = now_ms

    await db.execute(
        """INSERT INTO process_snapshots
        (host_id, pid, name, cpu_pct, mem_bytes, threads, start_time, cmdline, timestamp)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (snapshot.host_id, snapshot.pid, snapshot.name, snapshot.cpu_pct,
         snapshot.mem_bytes, snapshot.threads, snapshot.start_time, snapshot.cmdline,
         snapshot.timestamp),
    )
    await db.commit()

    return {"accepted": "true", "host_id": snapshot.host_id, "pid": snapshot.pid, "timestamp": snapshot.timestamp}


@app.get("/api/v2/hosts/{host_id}/processes", response_model=list[ProcessSnapshot])
async def get_host_processes(
    host_id: str,
    limit: int = Query(default=50, ge=1, le=500),
    x_agent_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> list[ProcessSnapshot]:
    """Get process snapshots for a host, sorted by CPU then memory."""
    cursor = await db.execute(
        "SELECT id, host_id, pid, name, cpu_pct, mem_bytes, threads, start_time, cmdline, timestamp "
        "FROM process_snapshots WHERE host_id=? AND timestamp=("
        "SELECT MAX(timestamp) FROM process_snapshots WHERE host_id=?) "
        "ORDER BY cpu_pct DESC, mem_bytes DESC LIMIT ?",
        (host_id, host_id, limit),
    )
    rows = await cursor.fetchall()
    return [ProcessSnapshot(**dict(row)) for row in rows]


# ---------------------------------------------------------------------------
# Operational read APIs used by the V2 dashboard
# ---------------------------------------------------------------------------

@app.get("/api/v2/incidents")
async def list_incidents(
    limit: int = Query(default=100, ge=1, le=500),
    db=Depends(get_db),
) -> list[dict[str, Any]]:
    cursor = await db.execute(
        "SELECT id, host_id, title, severity, status, created_at, resolved_at, "
        "closed_at, acknowledged_at, acknowledged_by FROM incidents "
        "ORDER BY created_at DESC LIMIT ?",
        (limit,),
    )
    return [dict(row) for row in await cursor.fetchall()]


@app.get("/api/v2/hosts/{host_id}/diagnostics")
async def list_host_diagnostics(
    host_id: str,
    limit: int = Query(default=100, ge=1, le=500),
    db=Depends(get_db),
) -> list[dict[str, Any]]:
    cursor = await db.execute(
        "SELECT id, host_id, check_name, result, severity, message, timestamp "
        "FROM diagnostics WHERE host_id=? ORDER BY timestamp DESC LIMIT ?",
        (host_id, limit),
    )
    return [dict(row) for row in await cursor.fetchall()]


@app.get("/api/v2/hosts/{host_id}/probes")
async def list_host_probes(
    host_id: str,
    limit: int = Query(default=100, ge=1, le=500),
    db=Depends(get_db),
) -> list[dict[str, Any]]:
    cursor = await db.execute(
        "SELECT id, host_id, probe_type, target, latency_ms, packet_loss_pct, "
        "jitter_ms, success, timestamp FROM probe_results "
        "WHERE host_id=? ORDER BY timestamp DESC LIMIT ?",
        (host_id, limit),
    )
    rows = await cursor.fetchall()
    return [{**dict(row), "success": bool(row["success"])} for row in rows]


@app.get("/api/v2/hosts/{host_id}/logs")
async def list_host_logs(
    host_id: str,
    limit: int = Query(default=100, ge=1, le=500),
    db=Depends(get_db),
) -> list[dict[str, Any]]:
    cursor = await db.execute(
        "SELECT id, host_id, level, message, source, timestamp FROM log_events "
        "WHERE host_id=? ORDER BY timestamp DESC LIMIT ?",
        (host_id, limit),
    )
    return [dict(row) for row in await cursor.fetchall()]


# ---------------------------------------------------------------------------
# Host Inventory
# ---------------------------------------------------------------------------

class InterfaceCreate(BaseModel):
    host_id: str
    interface_name: str
    interface_type: str
    adapter_class: str = "unknown"
    mac_address: str | None = None
    ip_addresses: list[str] | None = None
    # Phase 2: prefix lengths and netmasks for CIDR calculation
    prefix_lengths: list[int | None] | None = None
    netmasks: list[str | None] | None = None
    mtu: int | None = None
    is_virtual: bool = False


class DiskPartitionCreate(BaseModel):
    host_id: str
    device: str
    mountpoint: str
    fs_type: str
    total_bytes: int
    free_bytes: int
    used_bytes: int
    used_pct: float
    read_only: bool = False


async def _sync_interface_subnets(
    db: Any,
    *,
    host_id: str,
    interface_name: str,
    ip_addresses: list[str],
    prefix_lengths: list[int | None],
    netmasks: list[str | None],
    now_ms: int,
    actor: str,
) -> dict[str, Any]:
    """Reconcile memberships from the latest interface evidence, without guessing."""
    cursor = await db.execute(
        "SELECT is_virtual, subnet_discovery_enabled FROM interface_inventory "
        "WHERE host_id=? AND interface_name=? ORDER BY updated_at DESC, id DESC LIMIT 1",
        (host_id, interface_name),
    )
    adapter = await cursor.fetchone()
    if adapter is None:
        return {"new_cidrs": [], "associations": []}

    virtual = bool(adapter["is_virtual"])
    override = adapter["subnet_discovery_enabled"]
    enabled = bool(override) if override is not None else not virtual
    evidence = ipv4_associations(ip_addresses, prefix_lengths, netmasks)
    eligible = [item for item in evidence if item["status"] == "eligible"]

    old_cursor = await db.execute(
        "SELECT si.id, si.subnet_id, si.ip_address, s.cidr FROM subnet_interfaces si "
        "JOIN subnets s ON s.id=si.subnet_id "
        "WHERE si.host_id=? AND si.interface_name=? ORDER BY s.cidr, si.ip_address",
        (host_id, interface_name),
    )
    previous_rows = await old_cursor.fetchall()
    previous = {(row["ip_address"], row["cidr"]) for row in previous_rows}

    new_cidrs: set[str] = set()
    desired: set[tuple[str, str, str]] = set()
    if enabled:
        processed: set[tuple[str, str]] = set()
        for association in eligible:
            cidr = association["cidr"]
            address = association["ip_address"]
            if (address, cidr) in processed:
                continue
            processed.add((address, cidr))

            manual_cursor = await db.execute(
                "SELECT si.subnet_id, s.cidr FROM subnet_interfaces si "
                "JOIN subnets s ON s.id=si.subnet_id "
                "WHERE si.host_id=? AND si.interface_name=? AND si.ip_address=? "
                "AND s.discovery_source='manual'",
                (host_id, interface_name, address),
            )
            manual_memberships = await manual_cursor.fetchall()
            retained_manual = False
            for membership in manual_memberships:
                try:
                    manual_network = ipaddress.ip_network(membership["cidr"], strict=False)
                    if ipaddress.ip_address(address) not in manual_network:
                        continue
                except ValueError:
                    continue
                desired.add((membership["subnet_id"], address, membership["cidr"]))
                await db.execute(
                    "UPDATE subnets SET last_discovered_at=?, updated_at=? WHERE id=?",
                    (now_ms, now_ms, membership["subnet_id"]),
                )
                retained_manual = True
            if retained_manual:
                continue

            subnet_id = f"auto-{cidr.replace('/', '-').replace('.', '-')}"
            existing_cursor = await db.execute(
                "SELECT id, discovery_source FROM subnets WHERE cidr=?", (cidr,)
            )
            subnet = await existing_cursor.fetchone()
            if subnet is None:
                await db.execute(
                    "INSERT INTO subnets(id, name, cidr, description, discovery_source, "
                    "discovered_at, last_discovered_at, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, 'auto', ?, ?, ?, ?)",
                    (
                        subnet_id, f"Auto {cidr}", cidr,
                        f"Auto-discovered from {host_id}/{interface_name}",
                        now_ms, now_ms, now_ms, now_ms,
                    ),
                )
                actual_id = subnet_id
                new_cidrs.add(cidr)
                await append_event(
                    db,
                    event_type="subnet.discovered",
                    summary=f"Subnet {cidr} discovered from {interface_name}",
                    host_id=host_id,
                    source=actor,
                    actor=actor,
                    detail={"cidr": cidr, "interface_name": interface_name},
                    timestamp=now_ms,
                )
            else:
                actual_id = subnet["id"]
                await db.execute(
                    "UPDATE subnets SET discovered_at=COALESCE(discovered_at, ?), "
                    "last_discovered_at=?, updated_at=? WHERE id=?",
                    (now_ms, now_ms, now_ms, actual_id),
                )
            await db.execute(
                "INSERT INTO subnet_interfaces "
                "(subnet_id, host_id, interface_name, ip_address, discovered_at) "
                "VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(subnet_id, host_id, interface_name, ip_address) "
                "DO UPDATE SET discovered_at=excluded.discovered_at",
                (actual_id, host_id, interface_name, address, now_ms),
            )
            desired.add((actual_id, address, cidr))

    for row in previous_rows:
        if (row["subnet_id"], row["ip_address"], row["cidr"]) not in desired:
            await db.execute("DELETE FROM subnet_interfaces WHERE id=?", (row["id"],))

    current_cursor = await db.execute(
        "SELECT si.ip_address, s.cidr FROM subnet_interfaces si "
        "JOIN subnets s ON s.id=si.subnet_id "
        "WHERE si.host_id=? AND si.interface_name=? ORDER BY s.cidr, si.ip_address",
        (host_id, interface_name),
    )
    current_rows = await current_cursor.fetchall()
    current = {(row["ip_address"], row["cidr"]) for row in current_rows}
    if previous != current:
        await append_event(
            db,
            event_type="subnet.membership.changed",
            summary=f"Subnet membership changed for {interface_name}",
            host_id=host_id,
            source=actor,
            actor=actor,
            detail={
                "interface_name": interface_name,
                "previous": [{"ip_address": ip, "cidr": cidr} for ip, cidr in sorted(previous)],
                "current": [{"ip_address": ip, "cidr": cidr} for ip, cidr in sorted(current)],
            },
            timestamp=now_ms,
        )

    host_cursor = await db.execute(
        "SELECT subnet_id FROM hosts WHERE host_id=?", (host_id,)
    )
    host = await host_cursor.fetchone()
    if host is not None:
        current_subnet_id = host["subnet_id"]
        current_source = None
        if current_subnet_id:
            source_cursor = await db.execute(
                "SELECT discovery_source FROM subnets WHERE id=?", (current_subnet_id,)
            )
            source_row = await source_cursor.fetchone()
            current_source = source_row["discovery_source"] if source_row else None
        if current_subnet_id is None or current_source == "auto" or current_source is None:
            replacement = await db.execute(
                "SELECT si.subnet_id FROM subnet_interfaces si "
                "JOIN subnets s ON s.id=si.subnet_id WHERE si.host_id=? "
                "ORDER BY s.cidr, si.interface_name, si.ip_address LIMIT 1",
                (host_id,),
            )
            row = await replacement.fetchone()
            next_subnet_id = row["subnet_id"] if row else None
            if next_subnet_id != current_subnet_id:
                await db.execute(
                    "UPDATE hosts SET subnet_id=?, updated_at=? WHERE host_id=?",
                    (next_subnet_id, now_ms, host_id),
                )

    return {
        "new_cidrs": sorted(new_cidrs),
        "associations": evidence,
        "membership_count": len(current),
    }


@app.post("/api/v2/interface", status_code=status.HTTP_201_CREATED)
async def upsert_interface(
    interface: InterfaceCreate,
    x_agent_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> dict[str, Any]:
    """Upsert a network interface. Phase 2: also stores prefix/netmask data
    and triggers automatic subnet discovery from real interface addresses."""
    if not x_agent_token:
        raise HTTPException(status_code=401, detail="agent authentication required")

    credential_ok = await validate_device_credential(interface.host_id, x_agent_token, db)
    if not credential_ok:
        raise HTTPException(status_code=401, detail="invalid device credential")

    import json
    import ipaddress
    ip_addresses = interface.ip_addresses or []
    ip_addresses_json = json.dumps(ip_addresses)
    prefix_lengths_json = json.dumps(interface.prefix_lengths or [None] * len(ip_addresses))
    netmasks_json = json.dumps(interface.netmasks or [None] * len(ip_addresses))
    now_ms = int(time.time() * 1000)

    cursor = await db.execute(
        "SELECT id FROM interface_inventory WHERE host_id=? AND interface_name=? "
        "ORDER BY updated_at DESC, id DESC LIMIT 1",
        (interface.host_id, interface.interface_name),
    )
    existing = await cursor.fetchone()
    if existing:
        await db.execute(
            "UPDATE interface_inventory SET interface_type=?, mac_address=?, ip_addresses=?, "
            "prefix_lengths=?, netmasks=?, adapter_class=?, mtu=?, is_virtual=?, updated_at=? WHERE id=?",
            (interface.interface_type, interface.mac_address, ip_addresses_json,
             prefix_lengths_json, netmasks_json,
             interface.adapter_class, interface.mtu,
             1 if interface.is_virtual else 0, now_ms, existing[0]),
        )
    else:
        await db.execute(
            "INSERT INTO interface_inventory "
            "(host_id, interface_name, interface_type, mac_address, ip_addresses, "
            "prefix_lengths, netmasks, adapter_class, mtu, is_virtual, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (interface.host_id, interface.interface_name, interface.interface_type,
             interface.mac_address, ip_addresses_json,
             prefix_lengths_json, netmasks_json,
             interface.adapter_class, interface.mtu,
             1 if interface.is_virtual else 0, now_ms, now_ms),
        )

    # Keep a useful host-level IP for fleet/host tables. Ignore loopback,
    # link-local, unspecified, and virtual-adapter addresses.
    preferred_ip = None
    if not interface.is_virtual:
        for candidate in ip_addresses:
            try:
                parsed = ipaddress.ip_address(candidate)
                if not (parsed.is_loopback or parsed.is_link_local or parsed.is_unspecified or parsed.is_multicast):
                    preferred_ip = str(parsed)
                    break
            except ValueError:
                continue
        if preferred_ip:
            await db.execute(
                "UPDATE hosts SET last_ip=?, updated_at=? WHERE host_id=?",
                (preferred_ip, now_ms, interface.host_id),
            )

    await _sync_interface_subnets(
        db,
        host_id=interface.host_id,
        interface_name=interface.interface_name,
        ip_addresses=ip_addresses,
        prefix_lengths=interface.prefix_lengths or [],
        netmasks=interface.netmasks or [],
        now_ms=now_ms,
        actor="agent",
    )
    await db.commit()
    return {"accepted": "true", "host_id": interface.host_id, "interface": interface.interface_name}


@app.get("/api/v2/hosts/{host_id}/interfaces", response_model=list[dict])
async def get_host_interfaces(
    host_id: str,
    x_agent_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> list[dict]:
    cursor = await db.execute(
        "SELECT host_id, interface_name, interface_type, mac_address, ip_addresses, mtu, is_virtual, updated_at "
        "FROM interface_inventory current WHERE host_id=? AND id=("
        "SELECT id FROM interface_inventory latest WHERE latest.host_id=current.host_id "
        "AND latest.interface_name=current.interface_name ORDER BY updated_at DESC, id DESC LIMIT 1) "
        "ORDER BY interface_name",
        (host_id,),
    )
    rows = await cursor.fetchall()
    import json
    result = []
    for row in rows:
        try:
            ip_addresses = json.loads(row[4]) if row[4] else []
        except (TypeError, json.JSONDecodeError):
            ip_addresses = [value for value in (row[4] or "").split(",") if value]
        result.append({
            "host_id": row[0], "interface_name": row[1], "interface_type": row[2],
            "mac_address": row[3], "ip_addresses": ip_addresses,
            "mtu": row[5], "is_virtual": bool(row[6]), "updated_at": row[7],
        })
    return result


@app.post("/api/v2/disk-partition", status_code=status.HTTP_201_CREATED)
async def upsert_disk_partition(
    partition: DiskPartitionCreate,
    x_agent_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> dict[str, Any]:
    """Upsert a partition by device and mountpoint, avoiding poll duplicates."""
    if not x_agent_token:
        raise HTTPException(status_code=401, detail="agent authentication required")

    credential_ok = await validate_device_credential(partition.host_id, x_agent_token, db)
    if not credential_ok:
        raise HTTPException(status_code=401, detail="invalid device credential")

    now_ms = int(time.time() * 1000)
    cursor = await db.execute(
        "SELECT id FROM disk_partitions WHERE host_id=? AND device=? AND mountpoint=? "
        "ORDER BY updated_at DESC, id DESC LIMIT 1",
        (partition.host_id, partition.device, partition.mountpoint),
    )
    existing = await cursor.fetchone()
    values = (
        partition.fs_type, partition.total_bytes, partition.free_bytes,
        partition.used_bytes, partition.used_pct, 1 if partition.read_only else 0,
        now_ms,
    )
    if existing:
        await db.execute(
            "UPDATE disk_partitions SET fs_type=?, total_bytes=?, free_bytes=?, used_bytes=?, "
            "used_pct=?, read_only=?, updated_at=? WHERE id=?",
            (*values, existing[0]),
        )
    else:
        await db.execute(
            "INSERT INTO disk_partitions "
            "(host_id, device, mountpoint, fs_type, total_bytes, free_bytes, used_bytes, used_pct, read_only, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (partition.host_id, partition.device, partition.mountpoint, partition.fs_type,
             partition.total_bytes, partition.free_bytes, partition.used_bytes,
             partition.used_pct, 1 if partition.read_only else 0, now_ms, now_ms),
        )
    await db.commit()
    return {"accepted": "true", "host_id": partition.host_id, "mountpoint": partition.mountpoint}


@app.get("/api/v2/hosts/{host_id}/partitions", response_model=list[dict])
async def get_host_partitions(
    host_id: str,
    db=Depends(get_db),
) -> list[dict[str, Any]]:
    """Return the latest stored record for each host partition."""
    cursor = await db.execute(
        "SELECT current.id, current.host_id, current.device, current.mountpoint, current.fs_type, "
        "current.total_bytes, current.free_bytes, current.used_bytes, current.used_pct, "
        "current.read_only, current.updated_at FROM disk_partitions current "
        "WHERE current.host_id=? AND current.id=(SELECT latest.id FROM disk_partitions latest "
        "WHERE latest.host_id=current.host_id AND latest.device=current.device "
        "AND latest.mountpoint=current.mountpoint ORDER BY latest.updated_at DESC, latest.id DESC LIMIT 1) "
        "ORDER BY current.mountpoint",
        (host_id,),
    )
    return [{**dict(row), "read_only": bool(row["read_only"])} for row in await cursor.fetchall()]

@app.post("/api/v2/ingest", status_code=status.HTTP_202_ACCEPTED)
async def ingest(
    payload: dict[str, Any],
    x_agent_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> dict[str, Any]:
    """Legacy ingestion endpoint. Delegates to /api/v2/metrics."""
    return await ingest_metrics(payload, x_agent_token, db)


# ---------------------------------------------------------------------------
# Heartbeat
# ---------------------------------------------------------------------------

@app.post("/api/v2/heartbeat/{host_id}", status_code=status.HTTP_200_OK)
async def heartbeat(
    host_id: str = PathParam(..., description="Host ID"),
    x_agent_token: str | None = Header(default=None),
    db=Depends(get_db),
    request: Request = None,
) -> dict[str, Any]:
    """Receive a keep-alive heartbeat from an enrolled agent.

    Updates ``last_seen`` to the current server receipt time so that the
    host status calculation remains accurate even when no metric batches are
    in-flight.  Requires a valid per-device credential.

    The agent may optionally include JEA remote-administration state in the
    request body (``jea_state`` object) so the dashboard can display genuine
    provisioning state without requiring a dashboard token on the endpoint.
    """
    if not x_agent_token:
        raise HTTPException(status_code=401, detail="agent authentication required")

    credential_ok = await validate_device_credential(host_id, x_agent_token, db)
    if not credential_ok:
        raise HTTPException(status_code=401, detail="invalid device credential")

    cursor = await db.execute(
        "SELECT host_id, hostname FROM hosts WHERE host_id=?", (host_id,)
    )
    host_row = await cursor.fetchone()
    if host_row is None:
        raise HTTPException(status_code=404, detail="Host not found")

    now_ms = int(time.time() * 1000)
    await db.execute(
        "UPDATE hosts SET last_seen=?, updated_at=? WHERE host_id=?",
        (now_ms, now_ms, host_id),
    )

    # Optionally record/report JEA remote-administration state from the agent.
    jea_state = None
    try:
        body = await request.json()
        jea_state = body.get("jea_state") if isinstance(body, dict) else None
    except Exception:
        jea_state = None

    if jea_state and isinstance(jea_state, dict):
        await _upsert_remote_endpoint_config_from_agent(
            db, host_id, host_row[1], jea_state, now_ms
        )

    await db.commit()

    # Record heartbeat event (kept at debug-level detail — high frequency).
    hostname = host_row[1] if host_row else host_id
    await record_host_event(
        db,
        event_type="agent.heartbeat",
        host_id=host_id,
        hostname=hostname,
        severity="info",
        detail={"last_seen": now_ms},
        timestamp=now_ms,
    )
    await db.commit()

    return {
        "accepted": "true",
        "host_id": host_id,
        "last_seen": now_ms,
        "status": effective_host_status(now_ms, now_ms),
    }


async def _upsert_remote_endpoint_config_from_agent(
    db: Any,
    host_id: str,
    hostname: str | None,
    jea_state: dict[str, Any],
    now_ms: int,
) -> None:
    """Upsert remote_endpoint_config from agent-reported JEA state.

    Only fields the agent is allowed to report are written.  This is additive
    and does not override values explicitly set by the dashboard configure
    endpoint unless the agent reports a more recent state.
    """
    management_state = str(jea_state.get("management_state", "monitoring_only"))
    allowed_states = {
        "monitoring_only",
        "remote_management_enabled",
        "remote_management_unavailable",
        "agent_offline",
    }
    if management_state not in allowed_states:
        management_state = "monitoring_only"

    remote_enabled = bool(jea_state.get("remote_management_enabled", False))
    execution_identity = str(jea_state.get("execution_identity", "unknown"))
    elevation_state = str(jea_state.get("elevation_state", "unknown"))
    service_name = jea_state.get("service_name")
    service_account = jea_state.get("service_account")
    configured_by = jea_state.get("configured_by") or "netpulse_agent"

    # Check if a config row already exists.
    cursor = await db.execute(
        "SELECT host_id FROM remote_endpoint_config WHERE host_id=?",
        (host_id,),
    )
    exists = await cursor.fetchone()

    if exists:
        await db.execute(
            """UPDATE remote_endpoint_config
               SET management_state=?, remote_management_enabled=?,
                   execution_identity=?, elevation_state=?,
                   service_name=?, service_account=?,
                   configured_by=?, updated_at=?, last_seen=?
               WHERE host_id=?""",
            (
                management_state,
                int(remote_enabled),
                execution_identity,
                elevation_state,
                service_name,
                service_account,
                configured_by,
                now_ms,
                now_ms,
                host_id,
            ),
        )
    else:
        await db.execute(
            """INSERT INTO remote_endpoint_config
               (host_id, management_state, remote_management_enabled,
                execution_identity, elevation_state, service_name,
                service_account, configured_by, configured_at, updated_at, last_seen)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                host_id,
                management_state,
                int(remote_enabled),
                execution_identity,
                elevation_state,
                service_name,
                service_account,
                configured_by,
                now_ms,
                now_ms,
                now_ms,
            ),
        )




# ===========================================================================
# Alert Rules API
# ===========================================================================

class AlertRuleCreate(BaseModel):
    name: str
    description: str | None = None
    category: str = "resource"
    metric_id: str | None = None
    operator: str = "gt"
    threshold: float = 0.0
    warn_threshold: float | None = None
    duration_seconds: int = 0
    eval_window_seconds: int = 300
    severity: str = "warning"
    enabled: bool = True
    scope: str = "all"
    scope_value: str | None = None
    grace_period_seconds: int = 120


class AlertRuleUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    threshold: float | None = None
    warn_threshold: float | None = None
    duration_seconds: int | None = None
    eval_window_seconds: int | None = None
    severity: str | None = None
    enabled: bool | None = None
    scope: str | None = None
    scope_value: str | None = None
    grace_period_seconds: int | None = None


@app.get("/api/v2/alert-rules")
async def list_alert_rules(db=Depends(get_db)) -> list[dict[str, Any]]:
    """List all alert rules."""
    cursor = await db.execute(
        "SELECT id, name, description, category, metric_id, operator, threshold, "
        "warn_threshold, duration_seconds, eval_window_seconds, severity, enabled, "
        "scope, scope_value, grace_period_seconds, created_at, updated_at "
        "FROM alert_rules ORDER BY category, name"
    )
    return [dict(row) for row in await cursor.fetchall()]


@app.get("/api/v2/alert-rules/{rule_id}")
async def get_alert_rule(rule_id: str, db=Depends(get_db)) -> dict[str, Any]:
    cursor = await db.execute(
        "SELECT id, name, description, category, metric_id, operator, threshold, "
        "warn_threshold, duration_seconds, eval_window_seconds, severity, enabled, "
        "scope, scope_value, grace_period_seconds, created_at, updated_at "
        "FROM alert_rules WHERE id=?", (rule_id,)
    )
    row = await cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Rule not found")
    return dict(row)


@app.post("/api/v2/alert-rules", status_code=status.HTTP_201_CREATED)
async def create_alert_rule(
    rule: AlertRuleCreate,
    x_dashboard_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> dict[str, Any]:
    require_dashboard_token(x_dashboard_token)
    now_ms = int(time.time() * 1000)
    rule_id = f"rule-{secrets.token_urlsafe(8)}"
    await db.execute(
        "INSERT INTO alert_rules(id, name, description, category, metric_id, "
        "operator, threshold, warn_threshold, duration_seconds, eval_window_seconds, "
        "severity, enabled, scope, scope_value, grace_period_seconds, created_at, updated_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (rule_id, rule.name, rule.description, rule.category, rule.metric_id,
         rule.operator, rule.threshold, rule.warn_threshold,
         rule.duration_seconds, rule.eval_window_seconds,
         rule.severity, 1 if rule.enabled else 0,
         rule.scope, rule.scope_value, rule.grace_period_seconds, now_ms, now_ms),
    )
    await db.commit()
    cursor = await db.execute("SELECT * FROM alert_rules WHERE id=?", (rule_id,))
    row = await cursor.fetchone()
    return dict(row)


@app.patch("/api/v2/alert-rules/{rule_id}")
async def update_alert_rule(
    rule_id: str,
    update: AlertRuleUpdate,
    x_dashboard_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> dict[str, Any]:
    require_dashboard_token(x_dashboard_token)
    cursor = await db.execute("SELECT id FROM alert_rules WHERE id=?", (rule_id,))
    if await cursor.fetchone() is None:
        raise HTTPException(status_code=404, detail="Rule not found")
    now_ms = int(time.time() * 1000)
    fields = []
    params: list[Any] = []
    for field, value in update.model_dump(exclude_none=True).items():
        if field == "enabled":
            fields.append("enabled=?")
            params.append(1 if value else 0)
        else:
            fields.append(f"{field}=?")
            params.append(value)
    if fields:
        fields.append("updated_at=?")
        params.append(now_ms)
        params.append(rule_id)
        await db.execute(f"UPDATE alert_rules SET {', '.join(fields)} WHERE id=?", params)
        await db.commit()
    cursor = await db.execute("SELECT * FROM alert_rules WHERE id=?", (rule_id,))
    return dict(await cursor.fetchone())


@app.delete("/api/v2/alert-rules/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_alert_rule(
    rule_id: str,
    x_dashboard_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> None:
    require_dashboard_token(x_dashboard_token)
    cursor = await db.execute("SELECT id FROM alert_rules WHERE id=?", (rule_id,))
    if await cursor.fetchone() is None:
        raise HTTPException(status_code=404, detail="Rule not found")
    await db.execute("DELETE FROM alert_rules WHERE id=?", (rule_id,))
    await db.commit()


# ===========================================================================
# Alert Management API (extended)
# ===========================================================================

@app.get("/api/v2/alerts")
async def list_alerts(
    status_filter: str | None = Query(default=None, alias="status"),
    severity: str | None = Query(default=None),
    host_id: str | None = Query(default=None),
    rule_id: str | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    db=Depends(get_db),
) -> list[dict[str, Any]]:
    """List alerts with optional filters."""
    allowed_statuses = {"active", "resolved", "acknowledged"}
    if status_filter and status_filter != "all" and status_filter not in allowed_statuses:
        raise HTTPException(status_code=400, detail="Invalid alert status")

    wheres: list[str] = []
    params: list[Any] = []

    if status_filter and status_filter != "all":
        wheres.append("a.status=?")
        params.append(status_filter)
    if severity:
        wheres.append("a.severity=?")
        params.append(severity)
    if host_id:
        wheres.append("a.host_id=?")
        params.append(host_id)
    if rule_id:
        wheres.append("a.rule_id=?")
        params.append(rule_id)

    where_sql = (" WHERE " + " AND ".join(wheres)) if wheres else ""
    sql = (
        "SELECT a.id, a.host_id, a.rule_id, a.severity, a.code, a.title, "
        "a.description, a.status, a.value, a.threshold, a.created_at, "
        "a.fired_at, a.resolved_at, a.acknowledged_at, a.acknowledged_by, "
        "a.silenced_until, a.last_evaluated_at, "
        "h.hostname "
        "FROM alerts a LEFT JOIN hosts h ON a.host_id=h.host_id"
        + where_sql
        + " ORDER BY a.created_at DESC LIMIT ? OFFSET ?"
    )
    params.extend([limit, offset])
    cursor = await db.execute(sql, tuple(params))
    return [dict(row) for row in await cursor.fetchall()]


@app.get("/api/v2/alerts/summary")
async def alert_summary(db=Depends(get_db)) -> dict[str, Any]:
    """Return counts of alerts by status and severity."""
    cursor = await db.execute(
        "SELECT status, severity, COUNT(*) as cnt FROM alerts GROUP BY status, severity"
    )
    rows = await cursor.fetchall()
    result: dict[str, Any] = {
        "active": 0, "acknowledged": 0, "resolved": 0,
        "critical": 0, "warning": 0, "info": 0,
        "by_status": {}, "by_severity": {},
    }
    for row in rows:
        st, sev, cnt = row[0], row[1], row[2]
        result["by_status"][st] = result["by_status"].get(st, 0) + cnt
        result["by_severity"][sev] = result["by_severity"].get(sev, 0) + cnt
        if st in ("active", "acknowledged"):
            result[st] = result.get(st, 0) + cnt
        if sev in ("critical", "warning", "info"):
            result[sev] = result.get(sev, 0) + cnt
    return result


@app.get("/api/v2/alerts/{alert_id}")
async def get_alert(alert_id: str, db=Depends(get_db)) -> dict[str, Any]:
    """Get a single alert with full detail."""
    cursor = await db.execute(
        "SELECT a.id, a.host_id, a.rule_id, a.severity, a.code, a.title, "
        "a.description, a.status, a.value, a.threshold, a.created_at, "
        "a.fired_at, a.resolved_at, a.acknowledged_at, a.acknowledged_by, "
        "a.silenced_until, a.last_evaluated_at, "
        "h.hostname, h.last_seen, h.last_ip "
        "FROM alerts a LEFT JOIN hosts h ON a.host_id=h.host_id "
        "WHERE a.id=?", (alert_id,)
    )
    row = await cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Alert not found")
    result = dict(row)

    # Include recent metric samples for the alert's rule.
    if result.get("rule_id"):
        rule_cursor = await db.execute(
            "SELECT metric_id, threshold, eval_window_seconds FROM alert_rules WHERE id=?",
            (result["rule_id"],)
        )
        rule_row = await rule_cursor.fetchone()
        if rule_row and rule_row[0]:
            metric_id = rule_row[0]
            window_ms = int(rule_row[2] or 300) * 1000 * 2
            since_ms = int(time.time() * 1000) - window_ms
            m_cursor = await db.execute(
                "SELECT value, timestamp FROM metrics "
                "WHERE host_id=? AND metric_id=? AND timestamp>=? "
                "ORDER BY timestamp DESC LIMIT 60",
                (result["host_id"], metric_id, since_ms)
            )
            result["metric_samples"] = [
                {"value": r[0], "timestamp": r[1]} for r in await m_cursor.fetchall()
            ]
            result["metric_id"] = metric_id

    # Include related events.
    ev_cursor = await db.execute(
        "SELECT id, event_type, severity, summary, timestamp "
        "FROM events WHERE alert_id=? ORDER BY timestamp DESC LIMIT 20",
        (alert_id,)
    )
    result["related_events"] = [dict(r) for r in await ev_cursor.fetchall()]

    return result


@app.post("/api/v2/alerts/{alert_id}/acknowledge")
async def acknowledge_alert(
    alert_id: str,
    payload: dict[str, Any],
    x_dashboard_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> dict[str, Any]:
    """Acknowledge an active alert."""
    require_dashboard_token(x_dashboard_token)
    cursor = await db.execute(
        "SELECT id, host_id, rule_id, status FROM alerts WHERE id=?", (alert_id,)
    )
    row = await cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Alert not found")
    if row[2] == "resolved":
        raise HTTPException(status_code=409, detail="Alert is already resolved")

    actor = payload.get("actor", "operator")
    now_ms = int(time.time() * 1000)
    await db.execute(
        "UPDATE alerts SET status='acknowledged', acknowledged_at=?, acknowledged_by=? "
        "WHERE id=?",
        (now_ms, actor, alert_id),
    )
    # Fetch hostname for event
    h_cursor = await db.execute(
        "SELECT hostname FROM hosts WHERE host_id=?", (row[1],)
    )
    h_row = await h_cursor.fetchone()
    hostname = h_row[0] if h_row else row[1]

    await append_event(
        db,
        event_type="alert.acknowledged",
        host_id=row[1],
        alert_id=alert_id,
        severity="info",
        summary=f"Alert acknowledged by {actor} on {hostname}",
        detail={"actor": actor},
        correlation_id=alert_id,
        actor=actor,
    )
    await db.commit()
    cursor = await db.execute("SELECT * FROM alerts WHERE id=?", (alert_id,))
    return dict(await cursor.fetchone())


@app.post("/api/v2/alerts/{alert_id}/silence")
async def silence_alert(
    alert_id: str,
    payload: dict[str, Any],
    x_dashboard_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> dict[str, Any]:
    """Silence notifications for an alert for a specified duration."""
    require_dashboard_token(x_dashboard_token)
    cursor = await db.execute(
        "SELECT id, host_id, status FROM alerts WHERE id=?", (alert_id,)
    )
    row = await cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Alert not found")

    duration_seconds = int(payload.get("duration_seconds", 3600))
    actor = payload.get("actor", "operator")
    now_ms = int(time.time() * 1000)
    silenced_until = now_ms + duration_seconds * 1000

    await db.execute(
        "UPDATE alerts SET silenced_until=? WHERE id=?",
        (silenced_until, alert_id),
    )
    h_cursor = await db.execute(
        "SELECT hostname FROM hosts WHERE host_id=?", (row[1],)
    )
    h_row = await h_cursor.fetchone()
    hostname = h_row[0] if h_row else row[1]

    await append_event(
        db,
        event_type="alert.silenced",
        host_id=row[1],
        alert_id=alert_id,
        severity="info",
        summary=f"Alert silenced for {duration_seconds}s by {actor} on {hostname}",
        detail={"duration_seconds": duration_seconds, "actor": actor,
                "silenced_until": silenced_until},
        correlation_id=alert_id,
        actor=actor,
    )
    await db.commit()
    cursor = await db.execute("SELECT * FROM alerts WHERE id=?", (alert_id,))
    return dict(await cursor.fetchone())


@app.post("/api/v2/alerts/{alert_id}/resolve")
async def resolve_alert(
    alert_id: str,
    payload: dict[str, Any],
    x_dashboard_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> dict[str, Any]:
    """Manually resolve an alert."""
    require_dashboard_token(x_dashboard_token)
    cursor = await db.execute(
        "SELECT id, host_id, rule_id, status FROM alerts WHERE id=?", (alert_id,)
    )
    row = await cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Alert not found")
    if row[3] == "resolved":
        raise HTTPException(status_code=409, detail="Already resolved")

    actor = payload.get("actor", "operator")
    now_ms = int(time.time() * 1000)
    await db.execute(
        "UPDATE alerts SET status='resolved', resolved_at=? WHERE id=?",
        (now_ms, alert_id),
    )
    h_cursor = await db.execute(
        "SELECT hostname FROM hosts WHERE host_id=?", (row[1],)
    )
    h_row = await h_cursor.fetchone()
    hostname = h_row[0] if h_row else row[1]

    await append_event(
        db,
        event_type="alert.resolved",
        host_id=row[1],
        alert_id=alert_id,
        severity="info",
        summary=f"Alert manually resolved by {actor} on {hostname}",
        detail={"actor": actor},
        correlation_id=alert_id,
        actor=actor,
    )
    await db.commit()
    cursor = await db.execute("SELECT * FROM alerts WHERE id=?", (alert_id,))
    return dict(await cursor.fetchone())


# ===========================================================================
# Event History API
# ===========================================================================

@app.get("/api/v2/events")
async def list_events(
    host_id: str | None = Query(default=None),
    event_type: str | None = Query(default=None),
    severity: str | None = Query(default=None),
    from_ts: int | None = Query(default=None, alias="from"),
    to_ts: int | None = Query(default=None, alias="to"),
    search: str | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    db=Depends(get_db),
) -> list[dict[str, Any]]:
    """Query the operational event log."""
    wheres: list[str] = []
    params: list[Any] = []

    if host_id:
        wheres.append("host_id=?")
        params.append(host_id)
    if event_type:
        wheres.append("event_type=?")
        params.append(event_type)
    if severity:
        wheres.append("severity=?")
        params.append(severity)
    if from_ts is not None:
        wheres.append("timestamp>=?")
        params.append(from_ts)
    if to_ts is not None:
        wheres.append("timestamp<=?")
        params.append(to_ts)
    if search:
        wheres.append("summary LIKE ?")
        params.append(f"%{search}%")

    where_sql = (" WHERE " + " AND ".join(wheres)) if wheres else ""
    sql = (
        "SELECT id, event_type, host_id, alert_id, severity, source, "
        "summary, detail, correlation_id, actor, timestamp "
        "FROM events" + where_sql
        + " ORDER BY timestamp DESC LIMIT ? OFFSET ?"
    )
    params.extend([limit, offset])
    cursor = await db.execute(sql, tuple(params))
    rows = []
    for row in await cursor.fetchall():
        d = dict(row)
        # Parse detail JSON if present
        if d.get("detail"):
            try:
                import json as _json
                d["detail"] = _json.loads(d["detail"])
            except Exception:
                pass
        rows.append(d)
    return rows


@app.get("/api/v2/events/count")
async def count_events(
    host_id: str | None = Query(default=None),
    event_type: str | None = Query(default=None),
    severity: str | None = Query(default=None),
    from_ts: int | None = Query(default=None, alias="from"),
    to_ts: int | None = Query(default=None, alias="to"),
    db=Depends(get_db),
) -> dict[str, int]:
    wheres: list[str] = []
    params: list[Any] = []
    if host_id:
        wheres.append("host_id=?")
        params.append(host_id)
    if event_type:
        wheres.append("event_type=?")
        params.append(event_type)
    if severity:
        wheres.append("severity=?")
        params.append(severity)
    if from_ts is not None:
        wheres.append("timestamp>=?")
        params.append(from_ts)
    if to_ts is not None:
        wheres.append("timestamp<=?")
        params.append(to_ts)
    where_sql = (" WHERE " + " AND ".join(wheres)) if wheres else ""
    cursor = await db.execute("SELECT COUNT(*) FROM events" + where_sql, tuple(params))
    row = await cursor.fetchone()
    return {"count": row[0] if row else 0}



# ===========================================================================
# Windows Event Ingest API
# ===========================================================================

class WindowsEventRecord(BaseModel):
    """A single Windows Event Log record uploaded by an agent."""
    channel: str                        # e.g. 'System', 'Application'
    provider: str
    event_id: int
    event_record_id: int
    level: int | None = None
    level_display: str | None = None
    event_time_ms: int                  # UTC epoch ms of original Windows event
    message: str | None = None
    raw_data: dict | None = None        # arbitrary event properties


class WindowsEventBatch(BaseModel):
    """Batch of Windows Event records uploaded by an agent."""
    host_id: str
    events: list[WindowsEventRecord]
    disk_health: list[dict] | None = None   # from Get-PhysicalDisk


@app.post("/api/v2/windows-events", status_code=status.HTTP_202_ACCEPTED)
async def ingest_windows_events(
    payload: WindowsEventBatch,
    x_agent_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> dict[str, Any]:
    """Accept a batch of Windows Event Log records from an enrolled agent.

    Security:
    - Requires a valid per-device agent credential.
    - The dashboard never queries remote Windows event logs directly.
    - Only enrolled agents may upload events for their own host_id.
    - Events are classified server-side before alert creation.
    - No arbitrary PowerShell from this endpoint — agents run fixed local queries.

    Deduplication:
    - Each event is identified by fingerprint = sha256(host_id:channel:provider:record_id).
    - Duplicate uploads (after agent restart / reconnect) are silently dropped.
    - Windows crash alerts persist after host recovery — they must be manually resolved.
    """
    if not x_agent_token:
        raise HTTPException(status_code=401, detail="agent authentication required")
    credential_ok = await validate_device_credential(payload.host_id, x_agent_token, db)
    if not credential_ok:
        raise HTTPException(status_code=401, detail="invalid device credential")

    cursor = await db.execute(
        "SELECT host_id, hostname FROM hosts WHERE host_id=?", (payload.host_id,)
    )
    host_row = await cursor.fetchone()
    if host_row is None:
        raise HTTPException(status_code=404, detail="Host not found")

    host_id = host_row[0]
    hostname = host_row[1]
    now_ms = int(time.time() * 1000)

    inserted = 0
    duplicate = 0
    alerts_created: list[str] = []

    import hashlib, json as _json

    for ev in payload.events:
        # Build a stable fingerprint for deduplication.
        fp_raw = f"{host_id}:{ev.channel}:{ev.provider}:{ev.event_record_id}"
        fingerprint = hashlib.sha256(fp_raw.encode()).hexdigest()[:32]

        # Check for existing record with this fingerprint.
        cursor = await db.execute(
            "SELECT id FROM windows_events WHERE fingerprint=?", (fingerprint,)
        )
        if await cursor.fetchone():
            duplicate += 1
            continue

        raw_data_json = _json.dumps(ev.raw_data) if ev.raw_data else None

        await db.execute(
            "INSERT INTO windows_events"
            "(host_id, fingerprint, channel, provider, event_id, event_record_id, "
            "level, level_display, event_time, detected_at, message, raw_data) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                host_id, fingerprint, ev.channel, ev.provider, ev.event_id,
                ev.event_record_id, ev.level, ev.level_display,
                ev.event_time_ms, now_ms,
                (ev.message or "")[:4000],
                raw_data_json,
            ),
        )
        inserted += 1

        # Classify and create alerts for Windows OS crash events.
        alert_id = await _process_windows_event_for_alerts(
            db, host_id, hostname, ev, fingerprint, now_ms
        )
        if alert_id:
            alerts_created.append(alert_id)
            # Update windows_events row with the linked alert_id.
            await db.execute(
                "UPDATE windows_events SET alert_id=? WHERE fingerprint=?",
                (alert_id, fingerprint),
            )

    # Process disk health reports if included.
    disk_alerts: list[str] = []
    if payload.disk_health:
        disk_alerts = await _process_disk_health(
            db, host_id, hostname, payload.disk_health, now_ms
        )
        alerts_created.extend(disk_alerts)

    await db.commit()

    logger.info(
        "windows_events_ingest host=%s inserted=%d duplicate=%d alerts=%d",
        host_id, inserted, duplicate, len(alerts_created),
    )

    return {
        "accepted": True,
        "host_id": host_id,
        "inserted": inserted,
        "duplicate": duplicate,
        "alerts_created": alerts_created,
    }


async def _process_windows_event_for_alerts(
    db,
    host_id: str,
    hostname: str,
    ev,
    fingerprint: str,
    now_ms: int,
) -> str | None:
    """Create an alert for a classified Windows event if warranted.

    Returns alert_id or None.
    """
    provider = ev.provider
    event_id = ev.event_id
    message = (ev.message or "")[:2000]

    # Map provider+event_id to classification.
    # Uses the same logic as the agent-side classify_* functions.
    alert_type = None
    rule_id = None
    severity = None
    evidence: dict = {
        "type": "windows_event",
        "channel": ev.channel,
        "provider": provider,
        "event_id": event_id,
        "event_record_id": ev.event_record_id,
        "event_time_ms": ev.event_time_ms,
        "detected_at_ms": now_ms,
        "fingerprint": fingerprint,
    }

    # --- Bugcheck events ---
    if provider == "Microsoft-Windows-Kernel-Power" and event_id == 41:
        import re
        props = (ev.raw_data or {}).get("Properties", "")
        props_list = str(props).split("|") if props else []
        bugcheck_raw = props_list[1] if len(props_list) > 1 else None
        if bugcheck_raw is None:
            # Try to find in message
            m = re.search(r"BugcheckCode[:\s]+(\d+)", message)
            bugcheck_raw = m.group(1) if m else None

        from server.alert_engine import _fmt_epoch_ms
        from agent_v2.collectors.windows_events import normalize_bugcheck_code, lookup_bugcheck_name
        code, code_hex = normalize_bugcheck_code(bugcheck_raw)
        code_name = lookup_bugcheck_name(code)

        if code and code != 0:
            rule_id = "rule-win-bugcheck"
            severity = "critical"
            evidence.update({
                "stop_code_raw": str(bugcheck_raw),
                "stop_code_hex": code_hex,
                "stop_code_name": code_name,
                "confidence": "confirmed_bugcheck_kernel_power_41",
            })
            title = f"Windows system crash — {code_name}"
            description = (
                f"Kernel-Power Event 41 on {hostname}: stop code {code_hex} ({code_name}). "
                f"Original event time: {_fmt_epoch_ms(ev.event_time_ms)}. "
                f"Detected at: {_fmt_epoch_ms(now_ms)}."
            )
        else:
            rule_id = "rule-win-unexpected-shutdown"
            severity = "warning"
            evidence["confidence"] = "dirty_shutdown_no_bugcheck"
            title = "Unexpected Windows shutdown (Kernel-Power 41)"
            description = (
                f"Kernel-Power Event 41 on {hostname}: unexpected shutdown, no confirmed bugcheck. "
                f"Original event time: {_fmt_epoch_ms(ev.event_time_ms)}."
            )

    elif provider == "EventLog" and event_id == 6008:
        from server.alert_engine import _fmt_epoch_ms
        rule_id = "rule-win-unexpected-shutdown"
        severity = "warning"
        evidence["confidence"] = "eventlog_6008"
        title = "Unexpected Windows shutdown (EventLog 6008)"
        description = (
            f"EventLog 6008 on {hostname}: previous shutdown was unexpected. "
            f"Original event time: {_fmt_epoch_ms(ev.event_time_ms)}."
        )

    elif provider == "WER-SystemErrorReporting" and event_id == 1001:
        import re
        from server.alert_engine import _fmt_epoch_ms
        from agent_v2.collectors.windows_events import normalize_bugcheck_code, lookup_bugcheck_name
        bc_match = re.search(
            r"(?:BugcheckCode|stop code)[:\s]+0x([0-9A-Fa-f]+)",
            message, re.IGNORECASE,
        )
        if bc_match:
            code, code_hex = normalize_bugcheck_code("0x" + bc_match.group(1))
        else:
            code, code_hex = None, "unknown"
        code_name = lookup_bugcheck_name(code)
        rule_id = "rule-win-bugcheck"
        severity = "critical"
        evidence.update({
            "stop_code_raw": bc_match.group(0) if bc_match else None,
            "stop_code_hex": code_hex,
            "stop_code_name": code_name,
            "confidence": "wer_system_error_1001",
        })
        title = f"Windows system crash — {code_name}"
        description = (
            f"WER-SystemErrorReporting Event 1001 on {hostname}: "
            f"stop code {code_hex} ({code_name}). "
            f"Original event time: {_fmt_epoch_ms(ev.event_time_ms)}."
        )

    elif provider == "Application Error" and event_id == 1000:
        from server.alert_engine import _fmt_epoch_ms
        props = (ev.raw_data or {}).get("Properties", "")
        props_list = str(props).split("|") if props else []
        app_name = props_list[0] if props_list else "unknown"
        exc_code = props_list[6] if len(props_list) > 6 else "unknown"
        rule_id = "rule-app-crash"
        severity = "warning"
        evidence.update({
            "app_name": app_name,
            "exception_code": exc_code,
        })
        title = f"Application crash — {app_name}"
        description = (
            f"Application Error Event 1000 on {hostname}: {app_name} crashed "
            f"with exception {exc_code}. "
            f"Original event time: {_fmt_epoch_ms(ev.event_time_ms)}."
        )

    elif "WHEA" in provider:
        from server.alert_engine import _fmt_epoch_ms
        level = ev.level or 4
        severity = "critical" if level <= 2 else "warning"
        rule_id = "rule-whea-fatal" if severity == "critical" else "rule-whea-corrected"
        confidence = "whea_fatal" if severity == "critical" else "whea_corrected"
        evidence["confidence"] = confidence
        title = f"WHEA hardware error ({confidence})"
        description = (
            f"WHEA-Logger Event {event_id} on {hostname} (level={level}). "
            f"Original event time: {_fmt_epoch_ms(ev.event_time_ms)}."
        )

    if rule_id is None:
        return None

    return await open_event_based_alert(
        db,
        host_id=host_id,
        hostname=hostname,
        rule_id=rule_id,
        title=title,
        description=description,
        severity=severity,
        evidence=evidence,
        fingerprint=fingerprint,
        now_ms=now_ms,
    )


async def _process_disk_health(
    db,
    host_id: str,
    hostname: str,
    disks: list[dict],
    now_ms: int,
) -> list[str]:
    """Create storage health alerts from disk health data.

    Only creates alerts when HealthStatus is Warning or Unhealthy,
    or when uncorrected read/write errors are present.  Does NOT create
    fake health alerts when reliability data is unavailable.
    """
    from server.alert_engine import _fmt_epoch_ms
    import hashlib, json as _json

    alert_ids: list[str] = []

    for disk in disks:
        health = (disk.get("HealthStatus") or "Healthy").lower()
        device_id = disk.get("DeviceId") or disk.get("FriendlyName") or "unknown"
        model = disk.get("Model") or disk.get("FriendlyName") or "unknown"
        reliability_supported = bool(disk.get("ReliabilitySupported"))

        uncorrected_read = disk.get("ReadErrorsUncorrected") or 0
        uncorrected_write = disk.get("WriteErrorsUncorrected") or 0

        if health in ("warning", "unhealthy") or (
            reliability_supported and (uncorrected_read or uncorrected_write)
        ):
            if health == "unhealthy" or uncorrected_read or uncorrected_write:
                rule_id = "rule-disk-health-critical"
                severity = "critical"
            else:
                rule_id = "rule-disk-health-warning"
                severity = "warning"

            fp_raw = f"{host_id}:disk:{device_id}:{health}"
            fingerprint = hashlib.sha256(fp_raw.encode()).hexdigest()[:32]

            evidence = {
                "type": "disk_health",
                "device_id": device_id,
                "model": model,
                "health_status": disk.get("HealthStatus"),
                "operational_status": disk.get("OperationalStatus"),
                "reliability_supported": reliability_supported,
                "uncorrected_read_errors": uncorrected_read,
                "uncorrected_write_errors": uncorrected_write,
                "wear": disk.get("Wear"),
                "power_on_hours": disk.get("PowerOnHours"),
                "temperature": disk.get("Temperature"),
                "detected_at_ms": now_ms,
            }

            title = f"Disk health {health} — {model}"
            description = (
                f"Physical disk '{model}' (DeviceId: {device_id}) on {hostname} "
                f"reports HealthStatus={disk.get('HealthStatus')}. "
                f"Reliability supported: {reliability_supported}. "
                f"Uncorrected read errors: {uncorrected_read}, "
                f"write errors: {uncorrected_write}. "
                f"Detected: {_fmt_epoch_ms(now_ms)}."
            )

            alert_id = await open_event_based_alert(
                db,
                host_id=host_id,
                hostname=hostname,
                rule_id=rule_id,
                title=title,
                description=description,
                severity=severity,
                evidence=evidence,
                fingerprint=fingerprint,
                now_ms=now_ms,
            )
            if alert_id:
                alert_ids.append(alert_id)

    return alert_ids


@app.get("/api/v2/windows-events")
async def list_windows_events(
    host_id: str | None = Query(default=None),
    channel: str | None = Query(default=None),
    provider: str | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    x_dashboard_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> list[dict[str, Any]]:
    """List ingested Windows Event Log records."""
    require_dashboard_token(x_dashboard_token)
    wheres: list[str] = []
    params: list[Any] = []
    if host_id:
        wheres.append("w.host_id=?")
        params.append(host_id)
    if channel:
        wheres.append("w.channel=?")
        params.append(channel)
    if provider:
        wheres.append("w.provider=?")
        params.append(provider)
    where_sql = (" WHERE " + " AND ".join(wheres)) if wheres else ""
    sql = (
        "SELECT w.id, w.host_id, w.channel, w.provider, w.event_id, "
        "w.event_record_id, w.level, w.level_display, w.event_time, "
        "w.detected_at, w.message, w.alert_id, h.hostname "
        "FROM windows_events w LEFT JOIN hosts h ON w.host_id=h.host_id"
        + where_sql
        + " ORDER BY w.event_time DESC LIMIT ? OFFSET ?"
    )
    params.extend([limit, offset])
    cursor = await db.execute(sql, tuple(params))
    return [dict(row) for row in await cursor.fetchall()]


# ---------------------------------------------------------------------------
# Windows Event collector checkpoint endpoints (durable checkpoint persistence)
# ---------------------------------------------------------------------------

class WindowsEventCheckpoint(BaseModel):
    """Checkpoint payload from an agent after a successful scan."""
    host_id: str
    channel: str          # e.g. "System", "Application", "WHEA"
    last_scan_at: int     # UTC epoch ms of the completed scan
    last_event_time: int | None = None   # UTC epoch ms of newest event in scan
    last_record_id: int | None = None    # newest Windows EventRecordID seen


@app.post("/api/v2/windows-events/checkpoint", status_code=status.HTTP_200_OK)
async def save_windows_event_checkpoint(
    payload: WindowsEventCheckpoint,
    x_agent_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> dict[str, Any]:
    """Persist a per-channel Windows Event collector checkpoint for the agent.

    Called by the agent after each successful collection cycle so that
    after a restart the agent resumes from the last processed position
    instead of re-scanning from the 24-hour default lookback.
    """
    if not x_agent_token:
        raise HTTPException(status_code=401, detail="agent authentication required")
    credential_ok = await validate_device_credential(payload.host_id, x_agent_token, db)
    if not credential_ok:
        raise HTTPException(status_code=401, detail="invalid device credential")

    collector_name = f"windows_events:{payload.channel}"
    now_ms = int(time.time() * 1000)

    await db.execute(
        """
        INSERT INTO agent_collector_state
            (host_id, collector_name, last_record_id, last_event_time, last_scan_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(host_id, collector_name) DO UPDATE SET
            last_record_id = excluded.last_record_id,
            last_event_time = excluded.last_event_time,
            last_scan_at = excluded.last_scan_at,
            scan_error = NULL
        """,
        (
            payload.host_id,
            collector_name,
            payload.last_record_id,
            payload.last_event_time,
            payload.last_scan_at,
        ),
    )
    await db.commit()
    logger.debug(
        "checkpoint_saved host=%s channel=%s last_scan_at=%d",
        payload.host_id, payload.channel, payload.last_scan_at,
    )
    return {"saved": True, "host_id": payload.host_id, "channel": payload.channel}


@app.get("/api/v2/windows-events/checkpoint")
async def get_windows_event_checkpoints(
    host_id: str = Query(...),
    x_agent_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> list[dict[str, Any]]:
    """Return persisted checkpoint state for all Windows Event channels on a host.

    Called by the agent on startup to resume from the last known position.
    """
    if not x_agent_token:
        raise HTTPException(status_code=401, detail="agent authentication required")
    credential_ok = await validate_device_credential(host_id, x_agent_token, db)
    if not credential_ok:
        raise HTTPException(status_code=401, detail="invalid device credential")

    cursor = await db.execute(
        "SELECT collector_name, last_record_id, last_event_time, last_scan_at "
        "FROM agent_collector_state "
        "WHERE host_id=? AND collector_name LIKE 'windows_events:%'",
        (host_id,),
    )
    rows = await cursor.fetchall()
    return [
        {
            "channel": row["collector_name"].replace("windows_events:", "", 1),
            "last_record_id": row["last_record_id"],
            "last_event_time": row["last_event_time"],
            "last_scan_at": row["last_scan_at"],
        }
        for row in rows
    ]




# =============================================================================
# Phase 2 API Endpoints
# =============================================================================

# ---------------------------------------------------------------------------
# Subnet discovery trigger and manual subnet update
# ---------------------------------------------------------------------------

@app.post("/api/v2/subnets/discover", status_code=status.HTTP_200_OK)
async def trigger_subnet_discovery(
    x_dashboard_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> dict[str, Any]:
    """Trigger subnet auto-discovery from existing interface inventory.

    Re-processes all stored interface records and upserts subnet records
    where prefix information is available. Safe to call multiple times.
    """
    require_dashboard_token(x_dashboard_token)
    import json

    now_ms = int(time.time() * 1000)
    discovered: set[str] = set()
    processed_interfaces = 0
    processed_memberships = 0

    cursor = await db.execute(
        "SELECT current.host_id, current.interface_name, current.ip_addresses, "
        "current.prefix_lengths, current.netmasks FROM interface_inventory current "
        "WHERE current.id=(SELECT latest.id FROM interface_inventory latest "
        "WHERE latest.host_id=current.host_id AND latest.interface_name=current.interface_name "
        "ORDER BY latest.updated_at DESC, latest.id DESC LIMIT 1) "
        "ORDER BY current.host_id, current.interface_name"
    )
    rows = await cursor.fetchall()

    for row in rows:
        ip_addresses = json.loads(row["ip_addresses"] or "[]")
        prefix_lengths = json.loads(row["prefix_lengths"] or "[]")
        netmasks = json.loads(row["netmasks"] or "[]")
        result = await _sync_interface_subnets(
            db,
            host_id=row["host_id"],
            interface_name=row["interface_name"],
            ip_addresses=ip_addresses,
            prefix_lengths=prefix_lengths,
            netmasks=netmasks,
            now_ms=now_ms,
            actor="dashboard",
        )
        discovered.update(result["new_cidrs"])
        processed_interfaces += 1
        processed_memberships += result["membership_count"]

    await db.commit()
    return {
        "discovered": len(discovered),
        "updated": processed_memberships,
        "new_cidrs": sorted(discovered),
        "interfaces_processed": processed_interfaces,
    }


@app.get("/api/v2/subnet-interfaces", response_model=list[dict])
async def list_subnet_interfaces(
    x_dashboard_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> list[dict[str, Any]]:
    require_dashboard_token(x_dashboard_token)
    import json

    cursor = await db.execute(
        "SELECT i.host_id, h.hostname, i.interface_name, i.interface_type, "
        "i.adapter_class, i.is_virtual, i.ip_addresses, i.prefix_lengths, i.netmasks, "
        "i.subnet_discovery_enabled, i.updated_at FROM interface_inventory i "
        "LEFT JOIN hosts h ON h.host_id=i.host_id WHERE i.id=("
        "SELECT latest.id FROM interface_inventory latest "
        "WHERE latest.host_id=i.host_id AND latest.interface_name=i.interface_name "
        "ORDER BY latest.updated_at DESC, latest.id DESC LIMIT 1) "
        "ORDER BY h.hostname, i.interface_name"
    )
    rows = await cursor.fetchall()
    membership_cursor = await db.execute(
        "SELECT si.host_id, si.interface_name, si.ip_address, s.id AS subnet_id, s.cidr, s.name "
        "FROM subnet_interfaces si JOIN subnets s ON s.id=si.subnet_id"
    )
    memberships = {
        (row["host_id"], row["interface_name"], row["ip_address"]): {
            "subnet_id": row["subnet_id"],
            "cidr": row["cidr"],
            "name": row["name"],
        }
        for row in await membership_cursor.fetchall()
    }

    interfaces = []
    for row in rows:
        ip_addresses = json.loads(row["ip_addresses"] or "[]")
        prefixes = json.loads(row["prefix_lengths"] or "[]")
        netmasks = json.loads(row["netmasks"] or "[]")
        is_virtual = bool(row["is_virtual"])
        override = row["subnet_discovery_enabled"]
        enabled = bool(override) if override is not None else not is_virtual
        associations = ipv4_associations(ip_addresses, prefixes, netmasks)
        for association in associations:
            membership = memberships.get((
                row["host_id"], row["interface_name"], association["ip_address"],
            ))
            if membership:
                association.update(membership)
                association["status"] = "associated"
            elif association["status"] == "eligible":
                association["status"] = "unknown" if enabled else "excluded"
        interfaces.append({
            "host_id": row["host_id"],
            "hostname": row["hostname"],
            "interface_name": row["interface_name"],
            "interface_type": row["interface_type"],
            "adapter_class": row["adapter_class"],
            "is_virtual": is_virtual,
            "subnet_discovery_enabled": enabled,
            "ip_addresses": ip_addresses,
            "associations": associations,
            "updated_at": row["updated_at"],
        })
    return interfaces


class InterfaceSubnetPolicy(BaseModel):
    host_id: str
    interface_name: str
    enabled: bool


@app.patch("/api/v2/interfaces/subnet-discovery", status_code=status.HTTP_200_OK)
async def update_interface_subnet_policy(
    policy: InterfaceSubnetPolicy,
    x_dashboard_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> dict[str, Any]:
    require_dashboard_token(x_dashboard_token)
    import json

    cursor = await db.execute(
        "SELECT id, ip_addresses, prefix_lengths, netmasks FROM interface_inventory "
        "WHERE host_id=? AND interface_name=? ORDER BY updated_at DESC, id DESC LIMIT 1",
        (policy.host_id, policy.interface_name),
    )
    row = await cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Network interface not found")
    now_ms = int(time.time() * 1000)
    await db.execute(
        "UPDATE interface_inventory SET subnet_discovery_enabled=?, updated_at=? WHERE id=?",
        (1 if policy.enabled else 0, now_ms, row["id"]),
    )
    result = await _sync_interface_subnets(
        db,
        host_id=policy.host_id,
        interface_name=policy.interface_name,
        ip_addresses=json.loads(row["ip_addresses"] or "[]"),
        prefix_lengths=json.loads(row["prefix_lengths"] or "[]"),
        netmasks=json.loads(row["netmasks"] or "[]"),
        now_ms=now_ms,
        actor="dashboard",
    )
    await append_event(
        db,
        event_type="subnet.interface_policy.updated",
        summary=f"Subnet discovery {'enabled' if policy.enabled else 'disabled'} for {policy.interface_name}",
        host_id=policy.host_id,
        source="dashboard",
        actor="dashboard",
        detail={"interface_name": policy.interface_name, "enabled": policy.enabled},
        timestamp=now_ms,
    )
    await db.commit()
    return {
        "host_id": policy.host_id,
        "interface_name": policy.interface_name,
        "subnet_discovery_enabled": policy.enabled,
        "associations": result["associations"],
        "new_cidrs": result["new_cidrs"],
    }


@app.patch("/api/v2/subnets/{subnet_id}", status_code=status.HTTP_200_OK)
async def update_subnet(
    subnet_id: str = PathParam(...),
    payload: dict[str, Any] = Body(...),
    x_dashboard_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> dict[str, Any]:
    """Update a subnet's display name, CIDR, description, or known gateway."""
    require_dashboard_token(x_dashboard_token)
    import ipaddress

    now_ms = int(time.time() * 1000)
    allowed = {"name", "cidr", "description", "gateway"}
    if not payload or set(payload) - allowed:
        raise HTTPException(status_code=400, detail="Provide valid subnet fields to update")
    exists = await db.execute("SELECT id FROM subnets WHERE id=?", (subnet_id,))
    if await exists.fetchone() is None:
        raise HTTPException(status_code=404, detail="Subnet not found")
    updates = dict(payload)
    if not updates:
        raise HTTPException(status_code=400, detail="No valid fields to update")
    if "name" in updates and (not isinstance(updates["name"], str) or not updates["name"].strip()):
        raise HTTPException(status_code=422, detail="Subnet name must not be empty")
    if "cidr" in updates:
        try:
            network = ipaddress.ip_network(updates["cidr"], strict=False)
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=422, detail="Subnet CIDR is invalid") from exc
        if not isinstance(network, ipaddress.IPv4Network):
            raise HTTPException(status_code=422, detail="Only IPv4 subnet CIDRs are supported")
        membership_cursor = await db.execute(
            "SELECT ip_address FROM subnet_interfaces WHERE subnet_id=?", (subnet_id,)
        )
        for membership in await membership_cursor.fetchall():
            if ipaddress.ip_address(membership["ip_address"]) not in network:
                raise HTTPException(
                    status_code=409,
                    detail="Corrected CIDR must contain every currently associated interface address",
                )
        duplicate = await db.execute(
            "SELECT id FROM subnets WHERE cidr=? AND id<>?",
            (str(network), subnet_id),
        )
        if await duplicate.fetchone():
            raise HTTPException(status_code=409, detail="Another subnet already uses this CIDR")
        updates["cidr"] = str(network)
        updates["discovery_source"] = "manual"
    set_clause = ", ".join(f"{k}=?" for k in updates)
    vals = list(updates.values()) + [now_ms, subnet_id]
    await db.execute(
        f"UPDATE subnets SET {set_clause}, updated_at=? WHERE id=?", vals
    )
    await append_event(
        db,
        event_type="subnet.updated",
        summary=f"Subnet {subnet_id} configuration updated",
        source="dashboard",
        actor="dashboard",
        detail={"subnet_id": subnet_id, "changes": updates},
        timestamp=now_ms,
    )
    await db.commit()
    cursor = await db.execute(
        "SELECT id, name, cidr, description, discovery_source, gateway, discovered_at, last_discovered_at, "
        "created_at, updated_at FROM subnets WHERE id=?",
        (subnet_id,),
    )
    row = await cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Subnet not found")
    return _subnet_row_to_dict(row)


# ---------------------------------------------------------------------------
# Phase 2: Diagnostics engine
# ---------------------------------------------------------------------------

class DiagnosticRunRequest(BaseModel):
    host_id: str
    category: Literal["network", "resource", "windows", "full"] = "full"
    operator: str | None = None


@app.post("/api/v2/diagnostic-runs", status_code=status.HTTP_202_ACCEPTED)
async def create_diagnostic_run(
    req: DiagnosticRunRequest,
    x_dashboard_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> dict[str, Any]:
    """Start a new diagnostic run for a host. Returns run_id; checks execute asynchronously."""
    require_dashboard_token(x_dashboard_token)
    import uuid
    import json

    run_id = str(uuid.uuid4())
    now_ms = int(time.time() * 1000)

    # Verify host exists
    hrow = await db.execute("SELECT host_id, hostname FROM hosts WHERE host_id=?", (req.host_id,))
    host = await hrow.fetchone()
    if host is None:
        raise HTTPException(status_code=404, detail="Host not found")

    await db.execute(
        "INSERT INTO diagnostic_runs(id, host_id, category, status, started_at, operator) "
        "VALUES (?, ?, ?, 'pending', ?, ?)",
        (run_id, req.host_id, req.category, now_ms, req.operator),
    )

    await append_event(
        db,
        event_type="diagnostic.run.started",
        host_id=req.host_id,
        summary=f"Diagnostic run started: {req.category}",
        detail={"run_id": run_id, "category": req.category},
        actor=req.operator,
    )
    await db.commit()

    asyncio.create_task(
        _execute_diagnostic_run(run_id, req.host_id, req.category, req.operator)
    )

    return {"id": run_id, "run_id": run_id, "host_id": req.host_id, "category": req.category,
            "status": "pending", "started_at": now_ms}


@app.get("/api/v2/diagnostic-runs")
async def list_diagnostic_runs(
    host_id: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    x_dashboard_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> list[dict[str, Any]]:
    """List diagnostic runs, optionally filtered by host."""
    require_dashboard_token(x_dashboard_token)
    if host_id:
        cursor = await db.execute(
            "SELECT r.*, h.hostname FROM diagnostic_runs r "
            "LEFT JOIN hosts h ON r.host_id=h.host_id "
            "WHERE r.host_id=? ORDER BY r.started_at DESC LIMIT ?",
            (host_id, limit)
        )
    else:
        cursor = await db.execute(
            "SELECT r.*, h.hostname FROM diagnostic_runs r "
            "LEFT JOIN hosts h ON r.host_id=h.host_id "
            "ORDER BY r.started_at DESC LIMIT ?",
            (limit,)
        )
    return [dict(row) for row in await cursor.fetchall()]


@app.get("/api/v2/diagnostic-runs/{run_id}")
async def get_diagnostic_run(
    run_id: str = PathParam(...),
    x_dashboard_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> dict[str, Any]:
    """Get a diagnostic run with all its check results."""
    require_dashboard_token(x_dashboard_token)
    rrow = await db.execute(
        "SELECT r.*, h.hostname FROM diagnostic_runs r "
        "LEFT JOIN hosts h ON r.host_id=h.host_id WHERE r.id=?",
        (run_id,)
    )
    run = await rrow.fetchone()
    if run is None:
        raise HTTPException(status_code=404, detail="Diagnostic run not found")
    import json
    result = dict(run)
    res_cursor = await db.execute(
        "SELECT * FROM diagnostic_results WHERE run_id=? ORDER BY id",
        (run_id,)
    )
    results = []
    for r in await res_cursor.fetchall():
        rd = dict(r)
        if rd.get("evidence"):
            try:
                rd["evidence"] = json.loads(rd["evidence"])
            except (json.JSONDecodeError, TypeError):
                pass
        results.append(rd)
    result["results"] = results
    return result


@app.get("/api/v2/diagnostic-runs/{run_id}/results")
async def get_diagnostic_run_results(
    run_id: str = PathParam(...),
    x_dashboard_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> list[dict[str, Any]]:
    """Get individual check results for a diagnostic run."""
    require_dashboard_token(x_dashboard_token)
    import json
    cursor = await db.execute(
        "SELECT * FROM diagnostic_results WHERE run_id=? ORDER BY id",
        (run_id,)
    )
    results = []
    for r in await cursor.fetchall():
        rd = dict(r)
        if rd.get("evidence"):
            try:
                rd["evidence"] = json.loads(rd["evidence"])
            except (json.JSONDecodeError, TypeError):
                pass
        results.append(rd)
    return results


async def _execute_diagnostic_run(
    run_id: str,
    host_id: str,
    category: str,
    operator: str | None,
) -> None:
    """Background task: execute all checks for a diagnostic run and persist results."""
    import json
    import aiosqlite
    from server.db_v2 import initialize as _init_db

    # Re-open the database (background tasks can't reuse the request-scoped connection)
    db_path = resolve_db_path()
    async with aiosqlite.connect(db_path) as bg_db:
        bg_db.row_factory = aiosqlite.Row
        await bg_db.execute("PRAGMA journal_mode=WAL")
        await bg_db.execute("PRAGMA foreign_keys=ON")

        try:
            await bg_db.execute(
                "UPDATE diagnostic_runs SET status='running' WHERE id=?", (run_id,)
            )
            await bg_db.commit()

            checks = _get_checks_for_category(category)
            now_ms = int(time.time() * 1000)

            # Insert all checks in 'pending' state
            for chk in checks:
                await bg_db.execute(
                    "INSERT INTO diagnostic_results"
                    "(run_id, host_id, check_id, check_type, check_name, status, started_at) "
                    "VALUES (?, ?, ?, ?, ?, 'pending', ?)",
                    (run_id, host_id, chk["check_id"], chk["check_type"], chk["name"], now_ms)
                )
            await bg_db.commit()

            # Execute each check
            for chk in checks:
                chk_start = int(time.time() * 1000)
                try:
                    result = await _run_single_check(chk, host_id, bg_db)
                    chk_end = int(time.time() * 1000)
                    await bg_db.execute(
                        "UPDATE diagnostic_results SET status=?, started_at=?, completed_at=?, "
                        "duration_ms=?, result_value=?, result_unit=?, evidence=?, "
                        "explanation=?, recommendation=?, error_detail=? "
                        "WHERE run_id=? AND check_id=?",
                        (
                            result["status"],
                            chk_start, chk_end,
                            chk_end - chk_start,
                            result.get("value"),
                            result.get("unit"),
                            json.dumps(result.get("evidence")) if result.get("evidence") else None,
                            result.get("explanation"),
                            result.get("recommendation"),
                            result.get("error"),
                            run_id, chk["check_id"],
                        )
                    )
                    await bg_db.commit()
                except Exception as exc:
                    import logging
                    logging.getLogger(__name__).exception(
                        "diagnostic_check_failed run=%s check=%s", run_id, chk["check_id"]
                    )
                    chk_end = int(time.time() * 1000)
                    await bg_db.execute(
                        "UPDATE diagnostic_results SET status='unavailable', "
                        "started_at=?, completed_at=?, duration_ms=?, error_detail=? "
                        "WHERE run_id=? AND check_id=?",
                        (chk_start, chk_end, chk_end - chk_start, str(exc), run_id, chk["check_id"])
                    )
                    await bg_db.commit()

            # Mark run completed
            done_ms = int(time.time() * 1000)
            await bg_db.execute(
                "UPDATE diagnostic_runs SET status='completed', completed_at=? WHERE id=?",
                (done_ms, run_id)
            )
            await bg_db.commit()

            # Emit completion event
            # Count failures
            fc = await bg_db.execute(
                "SELECT COUNT(*) FROM diagnostic_results WHERE run_id=? AND status='failure'",
                (run_id,)
            )
            fail_count = (await fc.fetchone())[0]
            failed_checks_cursor = await bg_db.execute(
                "SELECT check_id FROM diagnostic_results WHERE run_id=? AND status='failure' "
                "ORDER BY check_id",
                (run_id,),
            )
            failed_checks = [row["check_id"] for row in await failed_checks_cursor.fetchall()]
            if failed_checks:
                await append_event(
                    bg_db,
                    event_type="diagnostic.failure",
                    host_id=host_id,
                    severity="warning",
                    summary=f"Diagnostic run found {fail_count} failing check(s)",
                    detail={"run_id": run_id, "failed_checks": failed_checks},
                    actor=operator,
                )
            await append_event(
                bg_db,
                event_type="diagnostic.run.completed",
                host_id=host_id,
                summary=f"Diagnostic run completed ({fail_count} failures)",
                detail={"run_id": run_id, "failures": fail_count},
                actor=operator,
            )
            await bg_db.commit()

        except Exception as exc:
            import logging
            logging.getLogger(__name__).exception("diagnostic_run_failed run=%s", run_id)
            done_ms = int(time.time() * 1000)
            await bg_db.execute(
                "UPDATE diagnostic_runs SET status='failed', completed_at=? WHERE id=?",
                (done_ms, run_id)
            )
            await append_event(
                bg_db,
                event_type="diagnostic.run.failed",
                host_id=host_id,
                severity="error",
                summary="Diagnostic run could not complete",
                detail={"run_id": run_id, "error": str(exc)},
                actor=operator,
            )
            await bg_db.commit()


def _get_checks_for_category(category: str) -> list[dict]:
    """Return the check catalog for the requested category."""
    network_checks = [
        {"check_id": "net.interface_status", "check_type": "network", "name": "Interface status"},
        {"check_id": "net.ip_config", "check_type": "network", "name": "IP configuration"},
        {"check_id": "net.gateway_reach", "check_type": "network", "name": "Default gateway reachability"},
        {"check_id": "net.dns_config", "check_type": "network", "name": "DNS configuration"},
        {"check_id": "net.dns_resolution", "check_type": "network", "name": "DNS resolution"},
        {"check_id": "net.packet_loss", "check_type": "network", "name": "Packet loss"},
        {"check_id": "net.latency_jitter", "check_type": "network", "name": "Latency and jitter"},
        {"check_id": "net.route_info", "check_type": "network", "name": "Route information"},
        {"check_id": "net.internet", "check_type": "network", "name": "Internet connectivity"},
        {"check_id": "net.port_connectivity", "check_type": "network", "name": "Configured port connectivity"},
    ]
    resource_checks = [
        {"check_id": "resource.cpu_pressure", "check_type": "resource", "name": "CPU pressure"},
        {"check_id": "resource.mem_pressure", "check_type": "resource", "name": "Memory pressure"},
        {"check_id": "resource.disk_capacity", "check_type": "resource", "name": "Disk capacity"},
        {"check_id": "resource.disk_free", "check_type": "resource", "name": "Disk free space"},
        {"check_id": "resource.top_cpu_procs", "check_type": "resource", "name": "Top CPU processes"},
        {"check_id": "resource.top_mem_procs", "check_type": "resource", "name": "Top memory processes"},
        {"check_id": "resource.process_state", "check_type": "resource", "name": "Recent process state"},
    ]
    windows_checks = [
        {"check_id": "win.system_errors", "check_type": "windows", "name": "System event log errors"},
        {"check_id": "win.app_errors", "check_type": "windows", "name": "Application event log errors"},
        {"check_id": "win.service_status", "check_type": "windows", "name": "Selected service status"},
        {"check_id": "win.system_config", "check_type": "windows", "name": "System configuration"},
    ]
    if category == "network":
        return network_checks
    elif category == "resource":
        return resource_checks
    elif category == "windows":
        return windows_checks
    else:  # full
        return network_checks + resource_checks + windows_checks


async def _run_single_check(chk: dict, host_id: str, db: Any) -> dict:
    """Execute one diagnostic check against stored telemetry. Never fabricates results.

    All results come from data already in the database (last measured values).
    Returns a dict with keys: status, value, unit, evidence, explanation, recommendation, error.
    """
    import json
    check_id = chk["check_id"]
    now_ms = int(time.time() * 1000)
    # Look back 10 minutes for recent telemetry
    lookback_ms = now_ms - 10 * 60 * 1000

    # ── Network checks ────────────────────────────────────────────────────────
    if check_id == "net.interface_status":
        cursor = await db.execute(
            "SELECT interface_name, interface_type, adapter_class, ip_addresses, is_virtual, updated_at "
            "FROM interface_inventory WHERE host_id=? "
            "ORDER BY updated_at DESC",
            (host_id,)
        )
        rows = await cursor.fetchall()
        # De-duplicate: keep most recent per interface name
        seen = {}
        for r in rows:
            name = r["interface_name"]
            if name not in seen:
                seen[name] = dict(r)
        ifaces = list(seen.values())
        if not ifaces:
            return {"status": "unavailable", "explanation": "No interface data received from agent yet.",
                    "recommendation": "Ensure the agent is running and sending interface inventory."}
        metric_cursor = await db.execute(
            "SELECT value, dimensions, timestamp FROM metrics "
            "WHERE host_id=? AND metric_id='net.interface_up' AND timestamp>=? "
            "ORDER BY timestamp DESC LIMIT 1000",
            (host_id, lookback_ms),
        )
        link_states: dict[str, dict[str, Any]] = {}
        for row in await metric_cursor.fetchall():
            try:
                dimensions = json.loads(row["dimensions"] or "{}")
            except (TypeError, json.JSONDecodeError):
                dimensions = {}
            interface_name = dimensions.get("interface")
            if interface_name and interface_name not in link_states:
                link_states[interface_name] = {
                    "status": "up" if row["value"] == 1 else "down",
                    "timestamp": row["timestamp"],
                }

        evidence = []
        for iface in ifaces:
            try:
                ips = json.loads(iface["ip_addresses"] or "[]")
            except Exception:
                ips = []
            link_state = link_states.get(iface["interface_name"])
            evidence.append({
                "interface": iface["interface_name"],
                "type": iface["interface_type"],
                "adapter_class": iface["adapter_class"],
                "ip_addresses": ips,
                "is_virtual": bool(iface["is_virtual"]),
                "last_updated": iface["updated_at"],
                "link_status": link_state["status"] if link_state else "unknown",
                "link_measured_at": link_state["timestamp"] if link_state else None,
            })
        phys = [
            e for e in evidence
            if not e["is_virtual"] and e["type"] not in ("loopback", "special")
            and e["adapter_class"] not in ("system", "loopback")
        ]
        measured = [e for e in phys if e["link_status"] != "unknown"]
        status_v = (
            "unavailable" if not measured
            else "warning" if any(e["link_status"] == "down" for e in measured)
            else "pass"
        )
        return {
            "status": status_v,
            "evidence": evidence,
            "explanation": (
                f"Found {len(ifaces)} interface(s), {len(phys)} physical; "
                f"{len(measured)} physical link state(s) measured."
            ),
            "recommendation": (
                None if status_v == "pass"
                else "Check whether a down physical interface is expected; link status alone does not establish a connectivity failure."
                if status_v == "warning"
                else "No recent physical link-state measurements are available. Ensure the agent is collecting interface metrics."
            ),
        }

    elif check_id == "net.ip_config":
        cursor = await db.execute(
            "SELECT interface_name, ip_addresses, prefix_lengths, netmasks, is_virtual, updated_at "
            "FROM interface_inventory WHERE host_id=? ORDER BY updated_at DESC",
            (host_id,)
        )
        rows = await cursor.fetchall()
        seen = {}
        for r in rows:
            if r["interface_name"] not in seen:
                seen[r["interface_name"]] = dict(r)
        evidence = []
        misconfigured = []
        for name, iface in seen.items():
            try:
                ips = json.loads(iface["ip_addresses"] or "[]")
                prefixes = json.loads(iface["prefix_lengths"] or "[]")
                netmasks = json.loads(iface["netmasks"] or "[]")
            except Exception:
                ips, prefixes, netmasks = [], [], []
            for idx, ip in enumerate(ips):
                pl = prefixes[idx] if idx < len(prefixes) else None
                netmask = netmasks[idx] if idx < len(netmasks) else None
                evidence.append({
                    "interface": name,
                    "ip": ip,
                    "prefix_len": pl,
                    "netmask": netmask,
                    "updated_at": iface["updated_at"],
                })
                if pl is None:
                    misconfigured.append(ip)
        if not evidence:
            return {"status": "unavailable", "explanation": "No IP configuration data available."}
        status_v = "warning" if misconfigured else "pass"
        return {
            "status": status_v,
            "evidence": evidence,
            "explanation": f"{len(evidence)} address(es) found. "
                           + (f"{len(misconfigured)} missing prefix length." if misconfigured else "All have prefix lengths."),
            "recommendation": "Ensure agent sends netmask data with interface inventory." if misconfigured else None,
        }

    elif check_id == "net.gateway_reach":
        cursor = await db.execute(
            "SELECT value, dimensions, timestamp FROM metrics WHERE host_id=? AND metric_id='probe.gateway' "
            "AND timestamp >= ? ORDER BY timestamp DESC LIMIT 10",
            (host_id, lookback_ms)
        )
        rows = await cursor.fetchall()
        if not rows:
            return {"status": "unavailable", "explanation": "No gateway probe data in last 10 minutes.",
                    "recommendation": "Ensure agent probe collector is running."}
        values = [r["value"] for r in rows]
        latest = values[0]
        status_v = "pass" if latest == 1.0 else "failure"
        try:
            dimensions = json.loads(rows[0]["dimensions"] or "{}")
        except (TypeError, json.JSONDecodeError):
            dimensions = {}
        return {
            "status": status_v,
            "value": latest,
            "unit": "boolean",
            "evidence": {
                "target": dimensions.get("target"),
                "interface_ip": dimensions.get("interface_ip"),
                "method": "agent ICMP echo probe",
                "samples": [
                    {"value": r["value"], "timestamp": r["timestamp"]}
                    for r in rows
                ],
            },
            "explanation": f"Latest gateway probe: {'reachable' if latest == 1.0 else 'unreachable'}. "
                           f"{sum(1 for v in values if v == 1.0)}/{len(values)} probes succeeded.",
            "recommendation": None if status_v == "pass" else
                "The agent received no ICMP reply from the reported gateway target. Verify IP/subnet and gateway configuration; check ICMP policy and repeat the probe before concluding the gateway is unavailable.",
            "error": None if status_v == "pass" else "no_icmp_reply",
        }

    elif check_id == "net.dns_config":
        return {
            "status": "unavailable",
            "explanation": "The agent reports DNS resolution outcomes but does not currently report configured resolver addresses.",
            "recommendation": "Inspect the host's configured DNS servers directly; DNS resolution results are shown in the separate DNS resolution check.",
        }

    elif check_id == "net.dns_resolution":
        cursor = await db.execute(
            "SELECT value, dimensions, timestamp FROM metrics WHERE host_id=? AND metric_id='probe.dns' "
            "AND timestamp >= ? ORDER BY timestamp DESC LIMIT 10",
            (host_id, lookback_ms)
        )
        rows = await cursor.fetchall()
        if not rows:
            return {"status": "unavailable", "explanation": "No DNS resolution data available."}
        values = [r["value"] for r in rows]
        success_rate = sum(values) / len(values) * 100
        status_v = "pass" if success_rate >= 80 else ("warning" if success_rate >= 50 else "failure")
        try:
            latest_dimensions = json.loads(rows[0]["dimensions"] or "{}")
        except (TypeError, json.JSONDecodeError):
            latest_dimensions = {}
        latest_failed = rows[0]["value"] == 0
        failure_type = latest_dimensions.get("failure_type")
        samples = []
        for row in rows:
            try:
                row_dimensions = json.loads(row["dimensions"] or "{}")
            except (TypeError, json.JSONDecodeError):
                row_dimensions = {}
            samples.append({
                "resolved": row["value"] == 1,
                "timestamp": row["timestamp"],
                "failure_type": row_dimensions.get("failure_type"),
            })
        return {
            "status": status_v,
            "value": round(success_rate, 1),
            "unit": "percent",
            "evidence": {
                "query_name": latest_dimensions.get("target", "example.com"),
                "resolver_address": None,
                "resolver_address_status": "not_reported_by_agent",
                "latest_failure_type": failure_type if latest_failed else None,
                "latest_resolved_addresses": latest_dimensions.get("resolved_addresses"),
                "success_rate_pct": round(success_rate, 1),
                "sample_count": len(values),
                "samples": samples,
            },
            "explanation": (
                f"The system resolver {'failed to resolve' if latest_failed else 'resolved'} "
                f"{latest_dimensions.get('target', 'example.com')} in the latest probe; "
                f"success rate {success_rate:.0f}% over {len(values)} probe(s)."
            ),
            "recommendation": None if status_v == "pass" else
                "Inspect the configured DNS resolver and its network reachability, then repeat the same query. This lookup failure alone does not establish DNS as the root cause.",
            "error": (
                failure_type or "agent_did_not_report_failure_type"
                if latest_failed else None
            ),
        }

    elif check_id == "net.packet_loss":
        cursor = await db.execute(
            "SELECT value, timestamp FROM metrics WHERE host_id=? AND metric_id='probe.loss' "
            "AND timestamp >= ? ORDER BY timestamp DESC LIMIT 10",
            (host_id, lookback_ms)
        )
        rows = await cursor.fetchall()
        if not rows:
            return {"status": "unavailable", "explanation": "No packet loss data in last 10 minutes."}
        latest = rows[0]["value"]
        avg_loss = sum(r["value"] for r in rows) / len(rows)
        status_v = "pass" if avg_loss < 1.0 else ("warning" if avg_loss < 5.0 else "failure")
        return {
            "status": status_v,
            "value": round(avg_loss, 2),
            "unit": "percent",
            "evidence": {"latest_pct": latest, "avg_pct": round(avg_loss, 2),
                         "samples": [{"value": r["value"], "timestamp": r["timestamp"]} for r in rows]},
            "explanation": f"Average packet loss: {avg_loss:.1f}% (latest: {latest:.1f}%).",
            "recommendation": None if status_v == "pass" else
                "Packet loss detected. Repeat measurements, check link quality, congestion, and ICMP filtering.",
        }

    elif check_id == "net.latency_jitter":
        cursor = await db.execute(
            "SELECT value, timestamp FROM metrics WHERE host_id=? AND metric_id='probe.latency' "
            "AND timestamp >= ? ORDER BY timestamp DESC LIMIT 10",
            (host_id, lookback_ms)
        )
        rows = await cursor.fetchall()
        if not rows:
            return {"status": "unavailable", "explanation": "No latency data in last 10 minutes."}
        values = [r["value"] for r in rows if r["value"] is not None]
        if not values:
            return {"status": "unavailable", "explanation": "Latency values are null."}
        avg_lat = sum(values) / len(values)
        jitter_cursor = await db.execute(
            "SELECT value, timestamp FROM metrics WHERE host_id=? AND metric_id='probe.jitter' "
            "AND timestamp >= ? ORDER BY timestamp DESC LIMIT 1",
            (host_id, lookback_ms),
        )
        jitter_row = await jitter_cursor.fetchone()
        jitter = jitter_row["value"] if jitter_row else None
        status_v = "pass" if avg_lat < 100 else ("warning" if avg_lat < 500 else "failure")
        return {
            "status": status_v,
            "value": round(avg_lat, 2),
            "unit": "milliseconds",
            "evidence": {"avg_ms": round(avg_lat, 2), "max_ms": max(values),
                         "min_ms": min(values),
                         "jitter_ms": round(jitter, 2) if jitter is not None else None,
                         "jitter_timestamp": jitter_row["timestamp"] if jitter_row else None,
                         "jitter_method": "mean absolute RTT change between consecutive replies",
                         "sample_count": len(values)},
            "explanation": (
                f"Average latency: {avg_lat:.1f} ms; "
                f"jitter: {jitter:.1f} ms." if jitter is not None
                else f"Average latency: {avg_lat:.1f} ms; jitter not measured."
            ),
            "recommendation": None if status_v == "pass" else
                "High latency observed. Check network path, congestion, and gateway configuration.",
        }

    elif check_id == "net.route_info":
        route_cursor = await db.execute(
            "SELECT value, dimensions, timestamp FROM metrics "
            "WHERE host_id=? AND metric_id='probe.gateway' "
            "AND timestamp >= ? ORDER BY timestamp DESC LIMIT 1",
            (host_id, lookback_ms)
        )
        route = await route_cursor.fetchone()
        if route is None:
            return {
                "status": "unavailable",
                "explanation": "No recent agent default-route probe is available.",
                "recommendation": "Ensure the agent route and gateway probe is collecting current measurements.",
            }
        try:
            dimensions = json.loads(route["dimensions"] or "{}")
        except (TypeError, json.JSONDecodeError):
            dimensions = {}
        gateway = dimensions.get("target")
        interface_ip = dimensions.get("interface_ip")
        if not gateway:
            return {
                "status": "unavailable",
                "evidence": {"interface_ip": interface_ip, "timestamp": route["timestamp"]},
                "explanation": "The agent did not report a default-route gateway target.",
                "recommendation": "Verify that the host has an IPv4 default route and that agent route collection is supported.",
            }
        return {
            "status": "pass",
            "evidence": {
                "default_gateway": gateway,
                "egress_interface_ip": interface_ip,
                "gateway_probe_reachable": route["value"] == 1,
                "timestamp": route["timestamp"],
                "source": "agent default-route discovery",
            },
            "explanation": (
                f"Agent reported default gateway {gateway}"
                + (f" through interface address {interface_ip}." if interface_ip else ".")
            ),
            "recommendation": None,
        }

    elif check_id == "net.internet":
        cursor = await db.execute(
            "SELECT value, dimensions, timestamp FROM metrics WHERE host_id=? AND metric_id='internet.check' "
            "AND timestamp >= ? ORDER BY timestamp DESC LIMIT 5",
            (host_id, lookback_ms)
        )
        rows = await cursor.fetchall()
        if not rows:
            return {"status": "unavailable", "explanation": "No internet connectivity probe in last 10 minutes."}
        latest = rows[0]["value"]
        status_v = "pass" if latest == 1.0 else "failure"
        try:
            dimensions = json.loads(rows[0]["dimensions"] or "{}")
        except (TypeError, json.JSONDecodeError):
            dimensions = {}
        return {
            "status": status_v,
            "value": latest,
            "unit": "boolean",
            "evidence": {
                "target": dimensions.get("target"),
                "method": "agent TCP connection",
                "samples": [
                    {"value": r["value"], "timestamp": r["timestamp"]}
                    for r in rows
                ],
            },
            "explanation": f"Internet connectivity: {'available' if latest == 1.0 else 'unavailable'}.",
            "recommendation": None if status_v == "pass" else
                "The agent could not establish a TCP connection to the configured endpoint. Check route, DNS if the target is a hostname, and egress policy; this result does not isolate a root cause.",
            "error": None if status_v == "pass" else "tcp_connection_failed",
        }

    elif check_id == "net.port_connectivity":
        return {
            "status": "unavailable",
            "explanation": "No approved port targets are configured for this host.",
            "recommendation": "Configure administrator-approved targets before enabling port-connectivity checks.",
        }

    # ── Resource checks ───────────────────────────────────────────────────────
    elif check_id == "resource.cpu_pressure":
        cursor = await db.execute(
            "SELECT value, timestamp FROM metrics WHERE host_id=? AND metric_id='cpu.total' "
            "AND timestamp >= ? ORDER BY timestamp DESC LIMIT 20",
            (host_id, lookback_ms)
        )
        rows = await cursor.fetchall()
        if not rows:
            return {"status": "unavailable", "explanation": "No CPU data in last 10 minutes."}
        values = [r["value"] for r in rows]
        avg_cpu = sum(values) / len(values)
        max_cpu = max(values)
        status_v = "pass" if avg_cpu < 80 else ("warning" if avg_cpu < 95 else "failure")
        return {
            "status": status_v,
            "value": round(avg_cpu, 1),
            "unit": "percent",
            "evidence": {"avg_pct": round(avg_cpu, 1), "max_pct": round(max_cpu, 1),
                         "sample_count": len(values)},
            "explanation": f"CPU utilization: avg {avg_cpu:.1f}%, max {max_cpu:.1f}% over {len(values)} samples.",
            "recommendation": None if status_v == "pass" else
                "High CPU utilization. Check top CPU processes for runaway workloads.",
        }

    elif check_id == "resource.mem_pressure":
        cursor = await db.execute(
            "SELECT value, timestamp FROM metrics WHERE host_id=? AND metric_id='mem.used_pct' "
            "AND timestamp >= ? ORDER BY timestamp DESC LIMIT 10",
            (host_id, lookback_ms)
        )
        rows = await cursor.fetchall()
        if not rows:
            return {"status": "unavailable", "explanation": "No memory data in last 10 minutes."}
        values = [r["value"] for r in rows]
        avg_mem = sum(values) / len(values)
        status_v = "pass" if avg_mem < 80 else ("warning" if avg_mem < 95 else "failure")
        return {
            "status": status_v,
            "value": round(avg_mem, 1),
            "unit": "percent",
            "evidence": {"avg_pct": round(avg_mem, 1), "max_pct": round(max(values), 1)},
            "explanation": f"Memory utilization: avg {avg_mem:.1f}%.",
            "recommendation": None if status_v == "pass" else
                "High memory utilization. Review top memory processes and consider increasing RAM or reducing workload.",
        }

    elif check_id == "resource.process_state":
        latest_cursor = await db.execute(
            "SELECT MAX(timestamp) FROM process_snapshots "
            "WHERE host_id=? AND timestamp >= ?",
            (host_id, lookback_ms),
        )
        latest_row = await latest_cursor.fetchone()
        sampled_at = latest_row[0] if latest_row else None
        if sampled_at is None:
            return {
                "status": "unavailable",
                "explanation": "No process snapshots were received in the last 10 minutes.",
                "recommendation": "Ensure the agent process collector is running.",
            }
        process_cursor = await db.execute(
            "SELECT name, pid, cpu_pct, mem_bytes, timestamp FROM process_snapshots "
            "WHERE host_id=? AND timestamp=? ORDER BY cpu_pct DESC, mem_bytes DESC",
            (host_id, sampled_at),
        )
        process_rows = await process_cursor.fetchall()
        processes = [
            {
                "name": row["name"],
                "pid": row["pid"],
                "cpu_pct": row["cpu_pct"],
                "memory_bytes": row["mem_bytes"],
            }
            for row in process_rows
        ]
        return {
            "status": "pass" if processes else "unavailable",
            "evidence": {"sampled_at": sampled_at, "processes": processes},
            "explanation": (
                f"{len(processes)} process(es) were present in the latest agent snapshot. "
                "Presence at collection time does not establish current process state."
            ),
            "recommendation": None if processes else "Ensure the agent process collector is running.",
        }

    elif check_id in ("resource.disk_capacity", "resource.disk_free"):
        cursor = await db.execute(
            "SELECT device, mountpoint, used_pct, free_bytes, total_bytes, updated_at "
            "FROM disk_partitions WHERE host_id=? ORDER BY updated_at DESC",
            (host_id,)
        )
        rows = await cursor.fetchall()
        # De-duplicate by mountpoint
        seen = {}
        for r in rows:
            if r["mountpoint"] not in seen:
                seen[r["mountpoint"]] = dict(r)
        partitions = list(seen.values())
        if not partitions:
            return {"status": "unavailable", "explanation": "No disk partition data available."}
        critical = [p for p in partitions if p["used_pct"] > 90]
        warnings = [p for p in partitions if 80 < p["used_pct"] <= 90]
        status_v = "failure" if critical else ("warning" if warnings else "pass")
        return {
            "status": status_v,
            "evidence": [{"mountpoint": p["mountpoint"], "used_pct": p["used_pct"],
                           "free_gb": round(p["free_bytes"] / (1024**3), 2),
                           "total_gb": round(p["total_bytes"] / (1024**3), 2)} for p in partitions],
            "explanation": f"{len(partitions)} partition(s). "
                           + (f"{len(critical)} above 90%, {len(warnings)} above 80%."
                              if critical or warnings else "All partitions have adequate space."),
            "recommendation": None if status_v == "pass" else
                "Low disk space detected. Clean up temporary files or expand storage.",
        }

    elif check_id == "resource.top_cpu_procs":
        cursor = await db.execute(
            "SELECT name, pid, cpu_pct, mem_bytes, timestamp FROM process_snapshots "
            "WHERE host_id=? AND timestamp >= ? ORDER BY cpu_pct DESC LIMIT 10",
            (host_id, lookback_ms)
        )
        rows = await cursor.fetchall()
        if not rows:
            return {"status": "unavailable", "explanation": "No process data in last 10 minutes."}
        procs = [{"name": r["name"], "pid": r["pid"], "cpu_pct": r["cpu_pct"]} for r in rows]
        return {
            "status": "pass",
            "evidence": {"top_processes": procs},
            "explanation": f"Top {len(procs)} process(es) by CPU. "
                           f"Highest: {procs[0]['name']} ({procs[0]['cpu_pct']}%)." if procs else "No processes.",
            "recommendation": None,
        }

    elif check_id == "resource.top_mem_procs":
        cursor = await db.execute(
            "SELECT name, pid, cpu_pct, mem_bytes, timestamp FROM process_snapshots "
            "WHERE host_id=? AND timestamp >= ? ORDER BY mem_bytes DESC LIMIT 10",
            (host_id, lookback_ms)
        )
        rows = await cursor.fetchall()
        if not rows:
            return {"status": "unavailable", "explanation": "No process data in last 10 minutes."}
        procs = [{"name": r["name"], "pid": r["pid"],
                  "mem_mb": round((r["mem_bytes"] or 0) / (1024**2), 1)} for r in rows]
        return {
            "status": "pass",
            "evidence": {"top_processes": procs},
            "explanation": f"Top {len(procs)} process(es) by memory.",
            "recommendation": None,
        }

    # ── Windows checks ────────────────────────────────────────────────────────
    elif check_id in ("win.system_errors", "win.app_errors"):
        channel = "System" if check_id == "win.system_errors" else "Application"
        state_cursor = await db.execute(
            "SELECT last_scan_at, scan_error FROM agent_collector_state "
            "WHERE host_id=? AND collector_name=?",
            (host_id, f"windows_events:{channel}"),
        )
        scan_state = await state_cursor.fetchone()
        if not scan_state or scan_state["last_scan_at"] is None:
            return {
                "status": "unavailable",
                "explanation": f"No successful {channel} event-log scan has been reported by the agent.",
                "recommendation": "Verify that the Windows event collector is supported and running on the agent.",
            }
        if scan_state["scan_error"]:
            return {
                "status": "unavailable",
                "evidence": {"channel": channel, "last_scan_at": scan_state["last_scan_at"]},
                "explanation": f"The latest {channel} event-log scan reported an error.",
                "recommendation": "Review the agent event collector error and Windows event-log access.",
                "error": scan_state["scan_error"],
            }
        if scan_state["last_scan_at"] < now_ms - 10 * 60 * 1000:
            return {
                "status": "unavailable",
                "evidence": {"channel": channel, "last_scan_at": scan_state["last_scan_at"]},
                "explanation": f"The latest {channel} event-log scan is older than 10 minutes.",
                "recommendation": "Ensure the agent is online and the event collector is scheduled.",
            }
        cursor = await db.execute(
            "SELECT event_id, provider, level_display, message, event_time "
            "FROM windows_events WHERE host_id=? AND channel=? AND level <= 2 "
            "AND event_time>=? ORDER BY event_time DESC LIMIT 20",
            (host_id, channel, now_ms - 24 * 60 * 60 * 1000),
        )
        rows = await cursor.fetchall()
        if not rows:
            return {
                "status": "pass",
                "evidence": {
                    "channel": channel,
                    "event_count": 0,
                    "scanned_at": scan_state["last_scan_at"],
                    "lookback_hours": 24,
                },
                "explanation": f"No critical/error events were found in the last 24 hours of the {channel} log.",
                "recommendation": None,
            }
        events = [
            {
                "event_id": row["event_id"],
                "provider": row["provider"],
                "level": row["level_display"],
                "message": (row["message"] or "")[:200],
                "event_time": row["event_time"],
            }
            for row in rows
        ]
        return {
            "status": "warning",
            "evidence": {
                "channel": channel,
                "event_count": len(events),
                "scanned_at": scan_state["last_scan_at"],
                "lookback_hours": 24,
                "events": events[:10],
            },
            "explanation": f"Found {len(events)} critical/error event(s) in the last 24 hours of the {channel} log.",
            "recommendation": (
                "Review System event log for hardware or driver errors."
                if channel == "System"
                else "Review Application event log for application crashes or errors."
            ),
        }

    elif check_id == "win.service_status":
        return {
            "status": "unavailable",
            "explanation": "No selected-service status snapshots are currently collected for this host.",
            "recommendation": "Configure the services to monitor and enable read-only service-state collection.",
        }

    elif check_id == "win.system_config":
        return {
            "status": "unavailable",
            "explanation": "No system-configuration policy is configured for comparison.",
            "recommendation": "Define the expected system configuration before evaluating compliance.",
        }

    # Fallback
    return {"status": "unavailable", "explanation": f"Unknown check ID: {check_id}"}


# ---------------------------------------------------------------------------
# Phase 2: Settings API
# ---------------------------------------------------------------------------

# Default settings catalog
DEFAULT_SETTINGS: list[dict] = [
    # General
    {"key": "general.app_name", "category": "general", "value": '"NetPulse"'},
    {"key": "general.default_theme", "category": "general", "value": '"dark"'},
    {"key": "general.timezone", "category": "general", "value": '"Asia/Kolkata"'},
    {"key": "general.date_format", "category": "general", "value": '"YYYY-MM-DD HH:mm:ss"'},
    # Monitoring
    {"key": "monitoring.heartbeat_interval", "category": "monitoring", "value": "30"},
    {"key": "monitoring.offline_threshold", "category": "monitoring", "value": "120"},
    {"key": "monitoring.stale_threshold", "category": "monitoring", "value": "60"},
    {"key": "monitoring.metric_interval", "category": "monitoring", "value": "5"},
    {"key": "monitoring.process_interval", "category": "monitoring", "value": "60"},
    {"key": "monitoring.probe_interval", "category": "monitoring", "value": "10"},
    {"key": "monitoring.retention_raw_days", "category": "monitoring", "value": "30"},
    {"key": "monitoring.retention_1m_days", "category": "monitoring", "value": "90"},
    {"key": "monitoring.retention_1h_days", "category": "monitoring", "value": "365"},
    # Alerting
    {"key": "alerting.default_enabled", "category": "alerting", "value": "true"},
    {"key": "alerting.eval_window_seconds", "category": "alerting", "value": "300"},
    {"key": "alerting.grace_period_seconds", "category": "alerting", "value": "120"},
    {"key": "alerting.cpu_warn_threshold", "category": "alerting", "value": "80"},
    {"key": "alerting.cpu_critical_threshold", "category": "alerting", "value": "95"},
    {"key": "alerting.mem_warn_threshold", "category": "alerting", "value": "80"},
    {"key": "alerting.mem_critical_threshold", "category": "alerting", "value": "95"},
    {"key": "alerting.disk_warn_threshold", "category": "alerting", "value": "80"},
    {"key": "alerting.disk_critical_threshold", "category": "alerting", "value": "90"},
    {"key": "alerting.silence_default_minutes", "category": "alerting", "value": "60"},
    # Notification preferences
    {"key": "notifications.in_app_enabled", "category": "notifications", "value": "true"},
    {"key": "notifications.email_enabled", "category": "notifications", "value": "false"},
    {"key": "notifications.webhook_enabled", "category": "notifications", "value": "false"},
]


async def _ensure_default_settings(db: Any) -> None:
    """Seed default settings if they don't exist."""
    now_ms = int(time.time() * 1000)
    for s in DEFAULT_SETTINGS:
        await db.execute(
            "INSERT OR IGNORE INTO settings(key, category, value, updated_at) VALUES (?, ?, ?, ?)",
            (s["key"], s["category"], s["value"], now_ms)
        )


@app.get("/api/v2/settings")
async def get_settings(
    category: str | None = Query(default=None),
    x_dashboard_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> dict[str, Any]:
    """Get all settings, optionally filtered by category."""
    require_dashboard_token(x_dashboard_token)
    import json
    await _ensure_default_settings(db)
    await db.commit()
    if category:
        cursor = await db.execute(
            "SELECT key, category, value, updated_at, updated_by FROM settings WHERE category=? ORDER BY key",
            (category,)
        )
    else:
        cursor = await db.execute(
            "SELECT key, category, value, updated_at, updated_by FROM settings ORDER BY category, key"
        )
    rows = await cursor.fetchall()
    result: dict[str, Any] = {}
    for row in rows:
        cat = row["category"]
        if cat not in result:
            result[cat] = {}
        try:
            result[cat][row["key"].split(".", 1)[-1]] = {
                "value": json.loads(row["value"]),
                "raw_key": row["key"],
                "updated_at": row["updated_at"],
                "updated_by": row["updated_by"],
            }
        except (json.JSONDecodeError, TypeError):
            result[cat][row["key"].split(".", 1)[-1]] = {
                "value": row["value"],
                "raw_key": row["key"],
                "updated_at": row["updated_at"],
                "updated_by": row["updated_by"],
            }
    return result


@app.patch("/api/v2/settings")
async def update_settings(
    updates: dict[str, Any],
    x_dashboard_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> dict[str, Any]:
    """Update one or more settings. Payload: {key: value, ...}."""
    require_dashboard_token(x_dashboard_token)
    import json
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    allowed_date_formats = {
        "YYYY-MM-DD HH:mm:ss",
        "MM/DD/YYYY HH:mm:ss",
        "DD/MM/YYYY HH:mm:ss",
        "locale",
    }
    for key, value in updates.items():
        if any(secret in key.lower() for secret in ("secret", "password", "token", "credential", "api_key")):
            raise HTTPException(
                status_code=422,
                detail="Secrets must be stored in a notification channel, not application settings",
            )
        if key == "general.app_name" and (
            not isinstance(value, str) or not value.strip() or len(value) > 64
        ):
            raise HTTPException(status_code=422, detail="Application name must be 1-64 characters")
        if key == "general.default_theme" and value not in ("dark", "light"):
            raise HTTPException(status_code=422, detail="Default theme must be dark or light")
        if key == "general.timezone" and value != "local":
            try:
                ZoneInfo(str(value))
            except (ZoneInfoNotFoundError, ValueError, TypeError):
                raise HTTPException(status_code=422, detail="Timezone must be a valid IANA timezone or 'local'")
        if key == "general.date_format" and value not in allowed_date_formats:
            raise HTTPException(status_code=422, detail="Unsupported date format")
        if key == "alerting.silence_default_minutes":
            try:
                minutes = int(value)
            except (TypeError, ValueError):
                raise HTTPException(status_code=422, detail="Alert silence must be an integer number of minutes")
            if not 1 <= minutes <= 10080:
                raise HTTPException(status_code=422, detail="Alert silence must be between 1 and 10080 minutes")
        if key in {
            "monitoring.heartbeat_interval",
            "monitoring.metric_interval",
            "monitoring.process_interval",
            "monitoring.probe_interval",
            "monitoring.stale_threshold",
            "monitoring.offline_threshold",
            "monitoring.retention_raw_days",
            "monitoring.retention_1m_days",
            "monitoring.retention_1h_days",
            "alerting.eval_window_seconds",
            "alerting.grace_period_seconds",
        }:
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise HTTPException(status_code=422, detail=f"{key} must be a positive integer")
        if key in {
            "alerting.cpu_warn_threshold",
            "alerting.cpu_critical_threshold",
            "alerting.mem_warn_threshold",
            "alerting.mem_critical_threshold",
            "alerting.disk_warn_threshold",
            "alerting.disk_critical_threshold",
        }:
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 100:
                raise HTTPException(status_code=422, detail=f"{key} must be between 0 and 100")
        if key in {
            "alerting.default_enabled",
            "notifications.in_app_enabled",
            "notifications.email_enabled",
            "notifications.webhook_enabled",
        } and not isinstance(value, bool):
            raise HTTPException(status_code=422, detail=f"{key} must be a boolean")

    now_ms = int(time.time() * 1000)
    # Determine operator from token
    operator = "operator"
    updated = []
    for key, value in updates.items():
        value_json = json.dumps(value)
        # Determine category from key prefix
        cat = key.split(".", 1)[0] if "." in key else "general"
        await db.execute(
            "INSERT INTO settings(key, category, value, updated_at, updated_by) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at, "
            "updated_by=excluded.updated_by",
            (key, cat, value_json, now_ms, operator)
        )
        updated.append(key)
    if updated:
        await append_event(
            db,
            event_type="settings.updated",
            host_id=None,
            source="dashboard",
            summary=f"Settings updated: {', '.join(updated[:5])}",
            detail={"keys": updated},
            actor=operator,
        )
    await db.commit()
    return {"updated": updated, "count": len(updated)}


@app.get("/api/v2/settings/security")
async def get_security_settings(
    x_dashboard_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> dict[str, Any]:
    """Return effective authentication and authorization capabilities without secrets."""
    require_dashboard_token(x_dashboard_token)
    cursor = await db.execute("SELECT role, COUNT(*) AS count FROM users GROUP BY role ORDER BY role")
    role_counts = {row["role"]: row["count"] for row in await cursor.fetchall()}
    return {
        "authentication_mode": "shared dashboard token with expiring server-side sessions",
        "active_sessions": active_session_count(),
        "session_ttl_seconds": SESSION_TTL_SECONDS,
        "stored_operator_roles": role_counts,
        "role_based_authorization_enforced": False,
        "remote_actions_enabled": False,
    }


@app.get("/api/v2/settings/database")
async def get_database_info(
    x_dashboard_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> dict[str, Any]:
    """Return database diagnostic information (safe, read-only)."""
    require_dashboard_token(x_dashboard_token)
    import os
    db_path = resolve_db_path()
    try:
        db_size = os.path.getsize(db_path) if db_path != ":memory:" else 0
    except OSError:
        db_size = -1
    # Schema version
    sv_cursor = await db.execute("SELECT MAX(version) FROM schema_version")
    sv_row = await sv_cursor.fetchone()
    schema_ver = sv_row[0] if sv_row else None
    health_cursor = await db.execute("PRAGMA quick_check")
    health_row = await health_cursor.fetchone()
    health_detail = str(health_row[0]) if health_row else "no result"
    journal_cursor = await db.execute("PRAGMA journal_mode")
    journal_row = await journal_cursor.fetchone()
    wal_mode = bool(journal_row and str(journal_row[0]).lower() == "wal")
    # Table row counts
    tables = ["hosts", "metrics", "alerts", "subnets", "diagnostic_runs",
              "diagnostic_results", "settings", "notification_channels"]
    table_counts = {}
    for tbl in tables:
        try:
            tc = await db.execute(f"SELECT COUNT(*) FROM {tbl}")
            table_counts[tbl] = (await tc.fetchone())[0]
        except Exception:
            table_counts[tbl] = -1
    return {
        "db_path": str(db_path) if db_path != ":memory:" else ":memory:",
        "db_size_bytes": db_size,
        "schema_version": schema_ver,
        "table_counts": table_counts,
        "wal_mode": wal_mode,
        "health_status": "healthy" if health_detail.lower() == "ok" else "failure",
        "health_details": health_detail,
        "backup_status": "not_configured",
    }


# ---------------------------------------------------------------------------
# Phase 2: Notification channels
# ---------------------------------------------------------------------------

@app.get("/api/v2/notification-channels")
async def list_notification_channels(
    x_dashboard_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> list[dict[str, Any]]:
    """List notification channels. Secrets are masked in the response."""
    require_dashboard_token(x_dashboard_token)
    import json
    cursor = await db.execute(
        "SELECT id, channel_type, name, enabled, config, last_test_at, "
        "last_test_result, last_test_error, created_at, updated_at "
        "FROM notification_channels ORDER BY name"
    )
    rows = await cursor.fetchall()
    result = []
    for row in rows:
        d = dict(row)
        cfg = json.loads(d.get("config") or "{}")
        d["config"] = _mask_notification_config(cfg)
        result.append(d)
    return result


class NotificationChannelCreate(BaseModel):
    channel_type: Literal["email", "webhook", "in_app"]
    name: str
    enabled: bool = True
    config: dict[str, Any] = Field(default_factory=dict)


class NotificationChannelUpdate(BaseModel):
    name: str | None = None
    enabled: bool | None = None
    config: dict[str, Any] | None = None


def _mask_notification_config(config: dict[str, Any]) -> dict[str, Any]:
    masked = {}
    for key, value in config.items():
        lowered_key = key.lower()
        if lowered_key == "url" or any(
            secret in lowered_key for secret in ("secret", "password", "token", "key", "auth", "username")
        ):
            masked[key] = "***configured***" if value else None
        else:
            masked[key] = value
    return masked


@app.post("/api/v2/notification-channels", status_code=status.HTTP_201_CREATED)
async def create_notification_channel(
    payload: NotificationChannelCreate,
    x_dashboard_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> dict[str, Any]:
    """Create a notification channel. Secrets stored server-side only."""
    require_dashboard_token(x_dashboard_token)
    import json
    import uuid
    channel_id = str(uuid.uuid4())
    now_ms = int(time.time() * 1000)
    await db.execute(
        "INSERT INTO notification_channels(id, channel_type, name, enabled, config, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (channel_id, payload.channel_type, payload.name,
         1 if payload.enabled else 0,
         json.dumps(payload.config), now_ms, now_ms),
    )
    await append_event(
        db,
        event_type="settings.updated",
        host_id=None,
        source="dashboard",
        summary=f"Notification channel created: {payload.name}",
        detail={"channel_id": channel_id, "channel_type": payload.channel_type},
        actor="operator",
    )
    await db.commit()
    return {"id": channel_id, "channel_type": payload.channel_type,
            "name": payload.name, "enabled": payload.enabled,
            "config": _mask_notification_config(payload.config),
            "created_at": now_ms}


@app.patch("/api/v2/notification-channels/{channel_id}")
async def update_notification_channel(
    payload: NotificationChannelUpdate,
    channel_id: str = PathParam(...),
    x_dashboard_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> dict[str, Any]:
    """Update a channel without exposing or requiring unchanged secret values."""
    require_dashboard_token(x_dashboard_token)
    import json

    cursor = await db.execute(
        "SELECT id, channel_type, name, enabled, config, created_at FROM notification_channels WHERE id=?",
        (channel_id,),
    )
    row = await cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Notification channel not found")

    config = json.loads(row["config"] or "{}")
    if payload.config is not None:
        config.update(payload.config)
    name = payload.name if payload.name is not None else row["name"]
    enabled = payload.enabled if payload.enabled is not None else bool(row["enabled"])
    now_ms = int(time.time() * 1000)
    await db.execute(
        "UPDATE notification_channels SET name=?, enabled=?, config=?, updated_at=? WHERE id=?",
        (name, 1 if enabled else 0, json.dumps(config), now_ms, channel_id),
    )
    await append_event(
        db,
        event_type="settings.updated",
        host_id=None,
        source="dashboard",
        summary=f"Notification channel updated: {name}",
        detail={"channel_id": channel_id, "channel_type": row["channel_type"]},
        actor="operator",
    )
    await db.commit()
    return {
        "id": channel_id,
        "channel_type": row["channel_type"],
        "name": name,
        "enabled": enabled,
        "config": _mask_notification_config(config),
        "created_at": row["created_at"],
        "updated_at": now_ms,
    }


def _send_test_email(config: dict[str, Any]) -> None:
    import smtplib
    from email.message import EmailMessage

    smtp_host = str(config.get("smtp_host", "")).strip()
    sender = str(config.get("from_email", "")).strip()
    recipient = str(config.get("to_email", "")).strip()
    if not smtp_host or not sender or not recipient:
        raise ValueError("SMTP host, sender, and recipient must be configured")

    port = int(config.get("smtp_port", 587))
    message = EmailMessage()
    message["Subject"] = "NetPulse test notification"
    message["From"] = sender
    message["To"] = recipient
    message.set_content("This is a test notification from NetPulse.")

    with smtplib.SMTP(smtp_host, port, timeout=5) as smtp:
        if config.get("use_tls", True):
            smtp.starttls()
        username = str(config.get("username", "")).strip()
        password = config.get("password")
        if username:
            if not password:
                raise ValueError("SMTP password is required when a username is configured")
            smtp.login(username, str(password))
        smtp.send_message(message)


@app.post("/api/v2/notification-channels/{channel_id}/test")
async def test_notification_channel(
    channel_id: str = PathParam(...),
    x_dashboard_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> dict[str, Any]:
    """Deliver a test notification and persist the actual delivery outcome."""
    require_dashboard_token(x_dashboard_token)
    import json
    import smtplib
    from urllib.parse import urlparse

    cursor = await db.execute(
        "SELECT id, channel_type, name, enabled, config FROM notification_channels WHERE id=?",
        (channel_id,)
    )
    row = await cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Notification channel not found")

    channel_type = row["channel_type"]
    cfg = json.loads(row["config"] or "{}")

    now_ms = int(time.time() * 1000)
    result = "failure"
    error = None

    if not row["enabled"]:
        error = "Notification channel is disabled"
    elif channel_type == "webhook":
        url = cfg.get("url")
        if not url:
            error = "No webhook URL configured"
        else:
            parsed_url = urlparse(str(url))
            if parsed_url.scheme not in ("http", "https") or not parsed_url.netloc:
                error = "Webhook URL must be an absolute HTTP or HTTPS URL"
            else:
                import aiohttp
                payload_data = {
                    "event": "test",
                    "source": "netpulse",
                    "message": "NetPulse test notification",
                    "timestamp": now_ms,
                }
                headers = {}
                if cfg.get("token"):
                    headers["Authorization"] = f"Bearer {cfg['token']}"
                try:
                    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=5)) as session:
                        async with session.post(str(url), json=payload_data, headers=headers) as resp:
                            if resp.status < 300:
                                result = "success"
                            else:
                                error = f"HTTP {resp.status}"
                except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
                    error = f"Webhook delivery failed: {type(exc).__name__}"
    elif channel_type == "in_app":
        result = "success"
    elif channel_type == "email":
        try:
            await asyncio.to_thread(_send_test_email, cfg)
            result = "success"
        except (OSError, smtplib.SMTPException, ValueError) as exc:
            if isinstance(exc, ValueError) and str(exc).startswith("SMTP "):
                error = str(exc)
            else:
                error = f"SMTP delivery failed: {type(exc).__name__}"
    else:
        error = f"Unsupported notification channel type: {channel_type}"

    await db.execute(
        "UPDATE notification_channels SET last_test_at=?, last_test_result=?, last_test_error=?, updated_at=? WHERE id=?",
        (now_ms, result, error, now_ms, channel_id),
    )
    await append_event(
        db,
        event_type="notification.delivery.success" if result == "success" else "notification.delivery.failure",
        severity="info" if result == "success" else "warning",
        source="dashboard",
        summary=f"Test notification {result} for {row['name']}",
        detail={"channel_id": channel_id, "channel_type": channel_type, "error": error},
        actor="operator",
    )
    await db.commit()
    return {
        "channel_id": channel_id,
        "channel_type": channel_type,
        "result": result,
        "error": error,
        "tested_at": now_ms,
    }


# ---------------------------------------------------------------------------
# Phase 2: Runbooks API (read-only catalog)
# ---------------------------------------------------------------------------

RUNBOOKS: list[dict] = [
    {
        "id": "rb-internet-unavailable",
        "title": "Internet Unavailable",
        "description": "Host cannot reach the internet.",
        "symptoms": ["Internet connectivity probe failing", "Users unable to browse", "External service timeouts"],
        "required_checks": ["net.gateway_reach", "net.dns_resolution", "net.internet"],
        "steps": [
            "1. Run net.gateway_reach — verify default gateway is reachable.",
            "2. If gateway fails: check IP config, subnet mask, VLAN, switch port.",
            "3. If gateway OK: run net.dns_resolution — verify DNS resolves external names.",
            "4. If DNS fails: check DNS server config and resolver connectivity.",
            "5. If DNS OK: run net.internet — verify TCP/443 to 1.1.1.1 succeeds.",
            "6. If internet fails despite gateway+DNS: check firewall/proxy rules for outbound traffic.",
        ],
        "expected_outputs": [
            "Gateway probe target, interface IP, result, and sample timestamps from the agent.",
            "DNS query name, resolution outcome, failure type, and resolver-address reporting status.",
            "Configured TCP probe endpoint, connection outcome, and measurement timestamp.",
        ],
        "decision_rules": [
            "gateway_fail → Fix local network first",
            "gateway_ok + dns_fail → DNS misconfiguration",
            "gateway_ok + dns_ok + internet_fail → Firewall/proxy blocking",
        ],
        "remediation": "Correct IP/gateway/DNS config or adjust firewall rules. Do not automatically change network configuration.",
        "warnings": ["Do not disable firewall rules without change approval."],
    },
    {
        "id": "rb-dns-failure",
        "title": "DNS Failure",
        "description": "DNS resolution is failing or unreliable.",
        "symptoms": ["net.dns_resolution warning or failure", "Name resolution errors in applications"],
        "required_checks": ["net.gateway_reach", "net.dns_config", "net.dns_resolution"],
        "steps": [
            "1. Confirm gateway is reachable (net.gateway_reach).",
            "2. Check DNS server address in network config.",
            "3. Test specific DNS query from agent host.",
            "4. Verify DNS server is not blocked by firewall.",
            "5. Check alternative DNS server if primary is unavailable.",
        ],
        "expected_outputs": [
            "Gateway probe result and the interface used for the probe.",
            "DNS query name, resolution success or failure type, resolved addresses, and sample time.",
            "Resolver addresses only when the agent reports them; otherwise the configuration check is unavailable.",
        ],
        "decision_rules": [
            "gateway_fail → Resolve gateway issue first",
            "gateway_ok + dns_config_missing → Set DNS server",
            "gateway_ok + dns_ok_config + dns_fail → DNS server unreachable",
        ],
        "remediation": "Set correct DNS server in network adapter configuration.",
        "warnings": ["Changing DNS may affect other services. Test before applying broadly."],
    },
    {
        "id": "rb-high-cpu",
        "title": "High CPU Usage",
        "description": "CPU utilization is consistently high.",
        "symptoms": ["resource.cpu_pressure warning or failure", "System sluggishness"],
        "required_checks": ["resource.cpu_pressure", "resource.top_cpu_procs"],
        "steps": [
            "1. Run resource.cpu_pressure — check average and max CPU.",
            "2. Run resource.top_cpu_procs — identify highest CPU consumers.",
            "3. Determine if high CPU is expected (batch job, antivirus scan, etc.).",
            "4. If unexpected: identify the process and investigate root cause.",
        ],
        "expected_outputs": [
            "Measured host CPU samples and the time window used for the pressure assessment.",
            "Process names, PIDs, and CPU values from the latest available agent process snapshot.",
            "An unavailable result when required measurements or process snapshots are missing.",
        ],
        "decision_rules": [
            "cpu > 80% average → Warning, investigate",
            "cpu > 95% average → Critical, immediate action",
            "single process > 50% → Investigate that process",
        ],
        "remediation": "Contact application owner for runaway processes. Do not terminate processes remotely in Phase 2.",
        "warnings": ["Do not use Phase 2 to terminate processes. Remote actions are Phase 3."],
    },
    {
        "id": "rb-high-memory",
        "title": "High Memory Utilization",
        "description": "Memory utilization is consistently high.",
        "symptoms": ["resource.mem_pressure warning or failure", "Paging/swapping activity"],
        "required_checks": ["resource.mem_pressure", "resource.top_mem_procs"],
        "steps": [
            "1. Run resource.mem_pressure — check average memory utilization.",
            "2. Run resource.top_mem_procs — identify top memory consumers.",
            "3. Check if swap is in use (mem.swap.used metric).",
            "4. Determine if memory usage is expected or growing (leak pattern).",
        ],
        "expected_outputs": [
            "Measured host memory utilization samples and their collection timestamps.",
            "Process names, PIDs, and memory values from the latest available agent process snapshot.",
            "Swap usage only when the agent has reported that metric.",
        ],
        "decision_rules": [
            "mem > 80% → Warning",
            "mem > 95% → Critical",
            "swap > 0 → Active paging, performance impact expected",
        ],
        "remediation": "Engage application owner. Consider increasing RAM or reducing concurrent workload.",
        "warnings": ["Do not terminate processes remotely in Phase 2."],
    },
    {
        "id": "rb-low-disk",
        "title": "Low Disk Space",
        "description": "One or more disk partitions are running low on free space.",
        "symptoms": ["resource.disk_capacity warning or failure", "Application errors writing files"],
        "required_checks": ["resource.disk_capacity", "resource.disk_free"],
        "steps": [
            "1. Run resource.disk_capacity — identify which partitions are affected.",
            "2. Check free bytes per partition.",
            "3. Identify large files or directories consuming space.",
            "4. Determine if log rotation is configured.",
            "5. Clean up temp files or extend volume.",
        ],
        "expected_outputs": [
            "Partition or mountpoint, capacity, free bytes, and utilization reported by the host agent.",
            "A distinct result for each reported volume; missing partition evidence is not treated as healthy.",
        ],
        "decision_rules": [
            "used > 80% → Warning, monitor",
            "used > 90% → Critical, action required",
            "free < 1 GB → Critical",
        ],
        "remediation": "Delete unnecessary files, configure log rotation, or extend disk volume.",
        "warnings": ["Do not automatically delete files in Phase 2. Manual cleanup required."],
    },
    {
        "id": "rb-host-not-responding",
        "title": "Host Not Responding",
        "description": "Host has gone offline or is not sending heartbeats.",
        "symptoms": ["Host status = offline", "No recent metrics", "Heartbeat timeout alert"],
        "required_checks": ["net.interface_status", "net.gateway_reach"],
        "steps": [
            "1. Check host status in fleet view.",
            "2. Verify last seen timestamp.",
            "3. Check for heartbeat_missed alerts.",
            "4. Try to ping host from monitoring server.",
            "5. Check physical power and network cable.",
            "6. Check agent service status on host.",
        ],
        "expected_outputs": [
            "Last heartbeat time, current host status, and any matching heartbeat alert.",
            "Current network checks only when the agent has submitted sufficiently recent probe samples.",
            "An explicit unavailable result when a host is offline and cannot provide current measurements.",
        ],
        "decision_rules": [
            "last_seen < 5 min → Stale, monitor",
            "last_seen > 5 min → Offline, investigate",
            "no heartbeat ever → Enrollment issue",
        ],
        "remediation": "After confirming power and network access, have an authorized administrator inspect the host and agent service locally.",
        "warnings": ["Do not assume host is failed until physical checks are complete.", "When heartbeats are missing, current remote network checks may be unavailable; this runbook does not restart services remotely."],
    },
    {
        "id": "rb-packet-loss",
        "title": "Network Packet Loss",
        "description": "Probe packet loss is elevated.",
        "symptoms": ["net.packet_loss warning or failure", "Application timeouts", "Degraded performance"],
        "required_checks": ["net.packet_loss", "net.latency_jitter", "net.gateway_reach"],
        "steps": [
            "1. Run net.packet_loss — confirm loss percentage.",
            "2. Run net.latency_jitter — check for correlated latency spikes.",
            "3. Repeat probes to distinguish transient from persistent loss.",
            "4. Check physical cable, switch port, Wi-Fi signal.",
            "5. Compare with other hosts on same segment.",
        ],
        "expected_outputs": [
            "Sent and lost probe counts with the measured packet-loss percentage.",
            "Latency and jitter values with sample timestamps for the same host.",
            "An unavailable result when recent agent probe samples are absent.",
        ],
        "decision_rules": [
            "loss < 1% → Normal",
            "loss 1-5% → Warning, investigate",
            "loss > 5% → Critical, link degraded",
        ],
        "remediation": "Replace cable, check switch port error counters, improve Wi-Fi signal, or investigate congestion.",
        "warnings": ["Single probe failures may be ICMP filtering, not actual packet loss."],
    },
]


@app.get("/api/v2/runbooks")
async def list_runbooks(
    x_dashboard_token: str | None = Header(default=None),
) -> list[dict[str, Any]]:
    """Return the runbook catalog."""
    require_dashboard_token(x_dashboard_token)
    return RUNBOOKS


@app.get("/api/v2/runbooks/{runbook_id}")
async def get_runbook(
    runbook_id: str = PathParam(...),
    x_dashboard_token: str | None = Header(default=None),
) -> dict[str, Any]:
    """Return a specific runbook by ID."""
    require_dashboard_token(x_dashboard_token)
    for rb in RUNBOOKS:
        if rb["id"] == runbook_id:
            return rb
    raise HTTPException(status_code=404, detail="Runbook not found")


# ---------------------------------------------------------------------------
# Phase 2: Agent management API
# ---------------------------------------------------------------------------

@app.get("/api/v2/agents")
async def list_agents(
    x_dashboard_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> list[dict[str, Any]]:
    """Return registered agents with their last seen and capability info."""
    require_dashboard_token(x_dashboard_token)
    cursor = await db.execute(
        "SELECT h.host_id, h.hostname, h.status, h.last_seen, h.last_ip, "
        "h.first_seen, h.created_at, "
        "i.os_name, i.os_version, i.os_arch, i.cpu_model, i.cpu_cores, i.total_mem_bytes "
        "FROM hosts h LEFT JOIN host_inventory i ON h.host_id=i.host_id "
        "ORDER BY h.last_seen DESC NULLS LAST"
    )
    rows = await cursor.fetchall()
    result = []
    for row in rows:
        d = dict(row)
        # Count how many collectors seem active based on recent metric variety
        now_ms = int(time.time() * 1000)
        since = now_ms - 5 * 60 * 1000  # 5 minutes
        mc = await db.execute(
            "SELECT COUNT(DISTINCT metric_id) FROM metrics WHERE host_id=? AND timestamp >= ?",
            (row["host_id"], since)
        )
        mc_row = await mc.fetchone()
        d["active_metric_types"] = mc_row[0] if mc_row else 0
        capabilities_cursor = await db.execute(
            "SELECT DISTINCT metric_id FROM metrics WHERE host_id=? AND timestamp>=? ORDER BY metric_id",
            (row["host_id"], since),
        )
        d["observed_metric_types"] = [
            capability["metric_id"] for capability in await capabilities_cursor.fetchall()
        ]
        d["agent_version"] = None
        d["configuration_status"] = "per-agent policy sync is not reported"
        result.append(d)
    return result
