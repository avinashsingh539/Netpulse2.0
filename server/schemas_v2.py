"""V2 API schemas for NetPulse 2.0.

Canonical data contracts shared between backend and frontend.
All timestamps are UTC epoch milliseconds (integer).
"""

from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

# ---------------------------------------------------------------------------
# Canonical metric identifiers and units
# ---------------------------------------------------------------------------

METRIC_CPU_TOTAL = "cpu.total"
METRIC_MEM_USED_PCT = "mem.used_pct"
METRIC_DISK_USED_PCT = "disk.used_pct"
METRIC_NET_RX = "net.rx"
METRIC_NET_TX = "net.tx"
METRIC_NET_INTERFACE_UP = "net.interface_up"
METRIC_PROBE_LATENCY = "probe.latency"
METRIC_PROBE_LOSS = "probe.loss"
METRIC_PROBE_JITTER = "probe.jitter"

# Extended metric ID constants
METRIC_MEM_TOTAL = "mem.total"
METRIC_MEM_SWAP_USED = "mem.swap.used"
METRIC_DISK_BYTES = "disk.bytes"
METRIC_DISK_IO_READ = "disk.io_read"
METRIC_DISK_IO_WRITE = "disk.io_write"
METRIC_PROBE_GATEWAY = "probe.gateway"
METRIC_PROBE_DNS = "probe.dns"
METRIC_INTERNET_CHECK = "internet.check"
METRIC_CPU_CORE = "cpu.core"
METRIC_NETWORK_IP = "network.ip"

VALID_METRIC_IDS = {
    METRIC_CPU_TOTAL: "percent",
    METRIC_MEM_USED_PCT: "percent",
    METRIC_DISK_USED_PCT: "percent",
    METRIC_NET_RX: "bytes_per_second",
    METRIC_NET_TX: "bytes_per_second",
    METRIC_NET_INTERFACE_UP: "boolean",
    METRIC_PROBE_LATENCY: "milliseconds",
    METRIC_PROBE_LOSS: "percent",
    METRIC_PROBE_JITTER: "milliseconds",
    METRIC_MEM_TOTAL: "bytes",
    METRIC_MEM_SWAP_USED: "percent",
    METRIC_DISK_BYTES: "bytes",
    METRIC_DISK_IO_READ: "bytes",
    METRIC_DISK_IO_WRITE: "bytes",
    METRIC_PROBE_GATEWAY: "boolean",
    METRIC_PROBE_DNS: "boolean",
    METRIC_INTERNET_CHECK: "boolean",
    METRIC_CPU_CORE: "percent",
    METRIC_NETWORK_IP: "string",
}

AGENT_EMITTED_METRIC_IDS = set(VALID_METRIC_IDS.keys())
DASHBOARD_METRIC_IDS = {
    "cpu.total", "mem.used_pct", "disk.used_pct", "net.rx", "net.tx",
    "probe.latency", "probe.loss", "probe.jitter", "mem.total",
    "mem.swap.used", "disk.bytes", "disk.io_read", "disk.io_write",
    "net.interface_up", "probe.gateway", "probe.dns", "internet.check",
}
COUNTER_METRIC_IDS = {"disk.io_read", "disk.io_write"}
MetricType = Literal["gauge", "counter", "informational"]

class MetricRegistryEntry(BaseModel):
    display_name: str
    unit: str
    metric_type: MetricType
    aggregations: list[str]
    allowed_dimensions: list[str]
    emitted_by_agent: bool
    available_to_dashboard: bool

METRIC_REGISTRY: dict[str, MetricRegistryEntry] = {
    METRIC_CPU_TOTAL: MetricRegistryEntry(
        display_name="CPU Total",
        unit="percent",
        metric_type="gauge",
        aggregations=["avg", "max", "p95"],
        allowed_dimensions=[],
        emitted_by_agent=True,
        available_to_dashboard=True,
    ),
    METRIC_MEM_USED_PCT: MetricRegistryEntry(
        display_name="Memory Used %",
        unit="percent",
        metric_type="gauge",
        aggregations=["avg", "max"],
        allowed_dimensions=[],
        emitted_by_agent=True,
        available_to_dashboard=True,
    ),
    METRIC_DISK_USED_PCT: MetricRegistryEntry(
        display_name="Disk Used %",
        unit="percent",
        metric_type="gauge",
        aggregations=["avg", "max"],
        allowed_dimensions=["mountpoint"],
        emitted_by_agent=True,
        available_to_dashboard=True,
    ),
    METRIC_NET_RX: MetricRegistryEntry(
        display_name="Network RX",
        unit="bytes_per_second",
        metric_type="gauge",
        aggregations=["avg", "max", "sum"],
        allowed_dimensions=["interface"],
        emitted_by_agent=True,
        available_to_dashboard=True,
    ),
    METRIC_NET_TX: MetricRegistryEntry(
        display_name="Network TX",
        unit="bytes_per_second",
        metric_type="gauge",
        aggregations=["avg", "max", "sum"],
        allowed_dimensions=["interface"],
        emitted_by_agent=True,
        available_to_dashboard=True,
    ),
    METRIC_NET_INTERFACE_UP: MetricRegistryEntry(
        display_name="Network Interface Status",
        unit="boolean",
        metric_type="informational",
        aggregations=["avg"],
        allowed_dimensions=["interface"],
        emitted_by_agent=True,
        available_to_dashboard=True,
    ),
    METRIC_PROBE_LATENCY: MetricRegistryEntry(
        display_name="Probe Latency",
        unit="milliseconds",
        metric_type="gauge",
        aggregations=["avg", "max", "p95"],
        allowed_dimensions=["target", "interface", "interface_ip"],
        emitted_by_agent=True,
        available_to_dashboard=True,
    ),
    METRIC_PROBE_LOSS: MetricRegistryEntry(
        display_name="Probe Packet Loss",
        unit="percent",
        metric_type="gauge",
        aggregations=["avg", "max"],
        allowed_dimensions=["target", "interface", "interface_ip"],
        emitted_by_agent=True,
        available_to_dashboard=True,
    ),
    METRIC_PROBE_JITTER: MetricRegistryEntry(
        display_name="Probe Jitter",
        unit="milliseconds",
        metric_type="gauge",
        aggregations=["avg", "max", "p95"],
        allowed_dimensions=["target", "interface", "interface_ip"],
        emitted_by_agent=True,
        available_to_dashboard=True,
    ),
    METRIC_MEM_TOTAL: MetricRegistryEntry(
        display_name="Memory Total",
        unit="bytes",
        metric_type="gauge",
        aggregations=["avg", "max"],
        allowed_dimensions=[],
        emitted_by_agent=True,
        available_to_dashboard=True,
    ),
    METRIC_MEM_SWAP_USED: MetricRegistryEntry(
        display_name="Swap Used %",
        unit="percent",
        metric_type="gauge",
        aggregations=["avg", "max"],
        allowed_dimensions=[],
        emitted_by_agent=True,
        available_to_dashboard=True,
    ),
    METRIC_DISK_BYTES: MetricRegistryEntry(
        display_name="Disk Total Bytes",
        unit="bytes",
        metric_type="gauge",
        aggregations=["avg", "max"],
        allowed_dimensions=["mountpoint"],
        emitted_by_agent=True,
        available_to_dashboard=True,
    ),
    METRIC_DISK_IO_READ: MetricRegistryEntry(
        display_name="Disk IO Read",
        unit="bytes",
        metric_type="counter",
        aggregations=["sum", "max"],
        allowed_dimensions=["device"],
        emitted_by_agent=True,
        available_to_dashboard=True,
    ),
    METRIC_DISK_IO_WRITE: MetricRegistryEntry(
        display_name="Disk IO Write",
        unit="bytes",
        metric_type="counter",
        aggregations=["sum", "max"],
        allowed_dimensions=["device"],
        emitted_by_agent=True,
        available_to_dashboard=True,
    ),
    METRIC_PROBE_GATEWAY: MetricRegistryEntry(
        display_name="Gateway Reachable",
        unit="boolean",
        metric_type="informational",
        aggregations=["avg"],
        allowed_dimensions=["target", "interface", "interface_ip"],
        emitted_by_agent=True,
        available_to_dashboard=True,
    ),
    METRIC_PROBE_DNS: MetricRegistryEntry(
        display_name="DNS Resolution",
        unit="boolean",
        metric_type="informational",
        aggregations=["avg"],
        allowed_dimensions=["target"],
        emitted_by_agent=True,
        available_to_dashboard=True,
    ),
    METRIC_INTERNET_CHECK: MetricRegistryEntry(
        display_name="Internet Connectivity",
        unit="boolean",
        metric_type="informational",
        aggregations=["avg"],
        allowed_dimensions=["target"],
        emitted_by_agent=True,
        available_to_dashboard=True,
    ),
    METRIC_CPU_CORE: MetricRegistryEntry(
        display_name="CPU Core",
        unit="percent",
        metric_type="gauge",
        aggregations=["avg", "max"],
        allowed_dimensions=["core"],
        emitted_by_agent=True,
        available_to_dashboard=False,
    ),
    METRIC_NETWORK_IP: MetricRegistryEntry(
        display_name="Network Interface IP",
        unit="string",
        metric_type="informational",
        aggregations=[],
        allowed_dimensions=["interface"],
        emitted_by_agent=True,
        available_to_dashboard=False,
    ),
}


# Valid metric identifiers and units
VALID_METRIC_IDS = {
    METRIC_CPU_TOTAL: "percent",
    METRIC_MEM_USED_PCT: "percent",
    METRIC_DISK_USED_PCT: "percent",
    METRIC_NET_RX: "bytes_per_second",
    METRIC_NET_TX: "bytes_per_second",
    METRIC_NET_INTERFACE_UP: "boolean",
    METRIC_PROBE_LATENCY: "milliseconds",
    METRIC_PROBE_LOSS: "percent",
    METRIC_PROBE_JITTER: "milliseconds",
    METRIC_MEM_TOTAL: "bytes",
    METRIC_MEM_SWAP_USED: "percent",
    METRIC_DISK_BYTES: "bytes",
    METRIC_DISK_IO_READ: "bytes",
    METRIC_DISK_IO_WRITE: "bytes",
    METRIC_PROBE_GATEWAY: "boolean",
    METRIC_PROBE_DNS: "boolean",
    METRIC_INTERNET_CHECK: "boolean",
    METRIC_CPU_CORE: "percent",
    METRIC_NETWORK_IP: "string",
}


# Valid statuses
VALID_STATUSES = ("online", "stale", "offline", "unknown")

# ---------------------------------------------------------------------------
# Base types
# ---------------------------------------------------------------------------

class TimestampMixin(BaseModel):
    """Mixin for models with UTC epoch millisecond timestamps."""
    timestamp: int = Field(..., description="UTC epoch milliseconds")


# ---------------------------------------------------------------------------
# Host
# ---------------------------------------------------------------------------

class HostBase(BaseModel):
    host_id: str = Field(..., min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_.-]+$")
    subnet_id: str | None = None
    hostname: str = Field(..., min_length=1, max_length=256)
    status: Literal["online", "stale", "offline", "unknown"] = "unknown"
    last_seen: int | None = None
    last_ip: str | None = None


class Host(HostBase):
    first_seen: int
    created_at: int
    updated_at: int


class HostCreate(BaseModel):
    host_id: str = Field(..., min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_.-]+$")
    subnet_id: str | None = None
    hostname: str = Field(..., min_length=1, max_length=256)


class HostUpdate(BaseModel):
    subnet_id: str | None = None
    hostname: str | None = None
    status: Literal["online", "stale", "offline", "unknown"] | None = None
    last_seen: int | None = None
    last_ip: str | None = None


# ---------------------------------------------------------------------------
# Subnet
# ---------------------------------------------------------------------------

class SubnetBase(BaseModel):
    id: str = Field(..., min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_.-]+$")
    name: str = Field(..., min_length=1, max_length=256)
    cidr: str = Field(..., description="CIDR notation, e.g. 10.0.0.0/24")
    description: str | None = None


class Subnet(SubnetBase):
    created_at: int
    updated_at: int


class SubnetCreate(BaseModel):
    id: str = Field(..., min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_.-]+$")
    name: str = Field(..., min_length=1, max_length=256)
    cidr: str
    description: str | None = None


# ---------------------------------------------------------------------------
# MetricPoint
# ---------------------------------------------------------------------------

class MetricPoint(BaseModel):
    model_config = ConfigDict(extra="forbid")
    host_id: str = Field(..., min_length=1, max_length=128)
    metric_id: str = Field(..., description="One of: cpu.total, mem.used_pct, disk.used_pct, net.rx, net.tx, net.interface_up, probe.latency, probe.loss, probe.jitter, mem.total, mem.swap.used, disk.bytes, disk.io_read, disk.io_write, probe.gateway, probe.dns, internet.check, cpu.core, network.ip")
    value: float = Field(..., description="Measured value")
    unit: str = Field(..., description="Unit of measurement (percent, milliseconds, bytes_per_second)")
    dimensions: dict = Field(default_factory=dict, description="Metric dimensions (e.g. interface, core, mountpoint)")
    timestamp: int = Field(..., description="UTC epoch milliseconds")


class MetricPointResponse(BaseModel):
    id: int
    host_id: str
    metric_id: str
    value: float
    unit: str
    dimensions: dict = Field(default_factory=dict)
    timestamp: int


# ---------------------------------------------------------------------------
# Probe
# ---------------------------------------------------------------------------

class ProbeBase(BaseModel):
    host_id: str
    probe_type: str = Field(..., description="icmp, dns, http, tcp, etc.")
    target: str = Field(..., description="Probe target host or IP")
    latency_ms: float | None = None
    packet_loss_pct: float | None = None
    jitter_ms: float | None = None
    success: bool = False


class Probe(ProbeBase, TimestampMixin):
    id: int


# ---------------------------------------------------------------------------
# ProcessSnapshot
# ---------------------------------------------------------------------------

class ProcessSnapshotBase(BaseModel):
    host_id: str
    pid: int
    name: str
    cpu_pct: float | None = None
    mem_bytes: int | None = None
    threads: int | None = None
    start_time: int | None = None
    cmdline: str | None = None


class ProcessSnapshot(ProcessSnapshotBase, TimestampMixin):
    id: int


# ---------------------------------------------------------------------------
# LogEvent
# ---------------------------------------------------------------------------

class LogEventBase(BaseModel):
    host_id: str
    level: str = Field(..., description="debug, info, warn, error, fatal")
    message: str
    source: str | None = None


class LogEvent(LogEventBase, TimestampMixin):
    id: int


# ---------------------------------------------------------------------------
# Alert
# ---------------------------------------------------------------------------

class AlertBase(BaseModel):
    host_id: str
    rule_id: str | None = None
    severity: str = Field(..., description="info, warning, high, critical")
    code: str
    title: str
    description: str | None = None
    status: Literal["active", "resolved", "acknowledged"] = "active"


class Alert(AlertBase, TimestampMixin):
    id: str
    resolved_at: int | None = None
    acknowledged_at: int | None = None
    acknowledged_by: str | None = None


# ---------------------------------------------------------------------------
# Incident
# ---------------------------------------------------------------------------

class IncidentBase(BaseModel):
    host_id: str
    title: str
    severity: str = Field(..., description="info, warning, high, critical")
    status: Literal["open", "acknowledged", "resolved", "closed"] = "open"


class Incident(IncidentBase, TimestampMixin):
    id: str
    resolved_at: int | None = None
    closed_at: int | None = None
    acknowledged_at: int | None = None
    acknowledged_by: str | None = None


# ---------------------------------------------------------------------------
# Diagnostic
# ---------------------------------------------------------------------------

class DiagnosticBase(BaseModel):
    host_id: str
    check_name: str
    result: str = Field(..., description="pass, fail, warn")
    severity: str = Field(..., description="info, warning, high, critical")
    message: str | None = None


class Diagnostic(DiagnosticBase, TimestampMixin):
    id: int


# ---------------------------------------------------------------------------
# Remote management models
# ---------------------------------------------------------------------------

class RemoteEndpointConfig(BaseModel):
    host_id: str
    management_state: Literal["monitoring_only", "remote_management_enabled", "remote_management_unavailable", "agent_offline"] = "monitoring_only"
    remote_management_enabled: bool = False
    execution_identity: str = "unknown"
    elevation_state: str = "unknown"
    service_name: str | None = None
    service_account: str | None = None
    configured_by: str | None = None
    configured_at: int | None = None
    updated_at: int | None = None
    last_seen: int | None = None


class RemoteActionJob(BaseModel):
    job_id: str
    host_id: str
    action_type: str
    status: Literal["pending", "delivered", "running", "completed", "failed", "cancelled", "expired"] = "pending"
    request_correlation_id: str | None = None
    reason: str | None = None
    payload: dict = Field(default_factory=dict)
    result: str | None = None
    error_detail: str | None = None
    created_at: int
    updated_at: int
    delivered_at: int | None = None
    completed_at: int | None = None
    expires_at: int | None = None
    actor: str = "lab_administrator"


class RemoteTerminalSession(BaseModel):
    session_id: str
    host_id: str
    status: Literal["active", "closed", "expired", "terminated"] = "active"
    execution_identity: str = "unknown"
    elevation_state: str = "unknown"
    created_by: str = "lab_administrator"
    created_at: int
    updated_at: int
    expires_at: int | None = None
    last_activity: int | None = None
    terminal_type: str = "powershell"
    metadata: dict = Field(default_factory=dict)


class RemoteAuditEvent(BaseModel):
    id: int | None = None
    actor: str
    host_id: str
    hostname: str | None = None
    agent_id: str | None = None
    action_type: str
    action_parameters: dict = Field(default_factory=dict)
    reason: str | None = None
    job_id: str | None = None
    execution_identity: str | None = None
    result: str | None = None
    error_detail: str | None = None
    created_at: int


# ---------------------------------------------------------------------------
# API response wrappers
# ---------------------------------------------------------------------------

class ApiResponse(BaseModel):
    ok: bool = True
    data: dict | list | None = None
    error: str | None = None


class FleetSummary(BaseModel):
    total_hosts: int
    online_hosts: int
    stale_hosts: int
    offline_hosts: int
    unknown_hosts: int
    total_alerts: int
    active_alerts: int


class MetricListResponse(BaseModel):
    host_id: str
    metric_id: str
    points: list[MetricPointResponse]