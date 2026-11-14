"""V2 FastAPI application for NetPulse 2.0.

Versioned API at /api/v2 with canonical data contracts.
Uses netpulse2.db with WAL mode and foreign keys.
"""

import asyncio
import os
import secrets
import time
from pydantic import BaseModel

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import (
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

@app.get("/api/v2/subnets", response_model=list[Subnet])
async def list_subnets(db=Depends(get_db)) -> list[Subnet]:
    cursor = await db.execute("SELECT id, name, cidr, description, created_at, updated_at FROM subnets ORDER BY name")
    rows = await cursor.fetchall()
    return [Subnet(**dict(row)) for row in rows]


@app.get("/api/v2/subnets/{subnet_id}", response_model=Subnet)
async def get_subnet(
    subnet_id: str = PathParam(..., description="Subnet ID"),
    db=Depends(get_db),
) -> Subnet:
    cursor = await db.execute(
        "SELECT id, name, cidr, description, created_at, updated_at FROM subnets WHERE id=?",
        (subnet_id,),
    )
    row = await cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Subnet not found")
    return Subnet(**dict(row))


@app.post("/api/v2/subnets", response_model=Subnet, status_code=status.HTTP_201_CREATED)
async def create_subnet(
    subnet: SubnetCreate,
    db=Depends(get_db),
) -> Subnet:
    now_ms = int(time.time() * 1000)
    try:
        await db.execute(
            "INSERT INTO subnets(id, name, cidr, description, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (subnet.id, subnet.name, subnet.cidr, subnet.description, now_ms, now_ms),
        )
        await db.commit()
    except Exception:
        raise HTTPException(status_code=409, detail="Subnet already exists or invalid CIDR")
    cursor = await db.execute(
        "SELECT id, name, cidr, description, created_at, updated_at FROM subnets WHERE id=?",
        (subnet.id,),
    )
    row = await cursor.fetchone()
    return Subnet(**dict(row))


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
    mac_address: str | None = None
    ip_addresses: list[str] | None = None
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


@app.post("/api/v2/interface", status_code=status.HTTP_201_CREATED)
async def upsert_interface(
    interface: InterfaceCreate,
    x_agent_token: str | None = Header(default=None),
    db=Depends(get_db),
) -> dict[str, Any]:
    """Upsert a network interface without creating a new row each poll."""
    if not x_agent_token:
        raise HTTPException(status_code=401, detail="agent authentication required")

    credential_ok = await validate_device_credential(interface.host_id, x_agent_token, db)
    if not credential_ok:
        raise HTTPException(status_code=401, detail="invalid device credential")

    import json
    import ipaddress
    ip_addresses = interface.ip_addresses or []
    ip_addresses_json = json.dumps(ip_addresses)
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
            "mtu=?, is_virtual=?, updated_at=? WHERE id=?",
            (interface.interface_type, interface.mac_address, ip_addresses_json,
             interface.mtu, 1 if interface.is_virtual else 0, now_ms, existing[0]),
        )
    else:
        await db.execute(
            "INSERT INTO interface_inventory "
            "(host_id, interface_name, interface_type, mac_address, ip_addresses, mtu, is_virtual, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (interface.host_id, interface.interface_name, interface.interface_type,
             interface.mac_address, ip_addresses_json, interface.mtu,
             1 if interface.is_virtual else 0, now_ms, now_ms),
        )

    # Keep a useful host-level IP for fleet/host tables. Ignore loopback,
    # link-local, unspecified, and virtual-adapter addresses.
    if not interface.is_virtual:
        preferred_ip = None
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
) -> dict[str, Any]:
    """Receive a keep-alive heartbeat from an enrolled agent.

    Updates ``last_seen`` to the current server receipt time so that the
    host status calculation remains accurate even when no metric batches are
    in-flight.  Requires a valid per-device credential.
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


