"""V2 SQLite database schema for NetPulse 2.0.

Uses WAL mode, foreign keys, and consistent field names across all tables.
Timestamps are stored as UTC epoch milliseconds (integer).
"""
# Schema version history
# v5: initial Phase 1.5 release
# v6: alert_rules.metric_id made nullable (required for heartbeat/event-based rules)
# v7: Phase 2 — subnet_interfaces, diagnostic_runs, diagnostic_results,
#     settings, notification_channels; interface_inventory gains prefix_len/netmask;
#     subnets gains discovery_source/gateway/discovered_at columns
# v8: retain per-IP subnet membership, last discovery time, and adapter discovery policy
# v9: add remote endpoint configuration, jobs, terminal sessions, and remote audit tables

import aiosqlite
import time
from pathlib import Path

SCHEMA_VERSION = 9

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

-- Schema version tracking
CREATE TABLE IF NOT EXISTS schema_version (
    version INTEGER PRIMARY KEY,
    applied_at INTEGER NOT NULL
);

-- Users (dashboard operators)
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'viewer',
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL
);

-- Sessions (dashboard authentication)
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL,
    created_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL,
    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_sessions_user_id ON sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_sessions_expires_at ON sessions(expires_at);

-- Enrollment tokens (agent registration)
CREATE TABLE IF NOT EXISTS enrollment_tokens (
    id TEXT PRIMARY KEY,
    token_hash TEXT NOT NULL UNIQUE,
    host_id TEXT,
    created_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL,
    used_at INTEGER,
    max_uses INTEGER NOT NULL DEFAULT 1,
    use_count INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY(host_id) REFERENCES hosts(host_id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS idx_enrollment_tokens_hash ON enrollment_tokens(token_hash);
CREATE INDEX IF NOT EXISTS idx_enrollment_tokens_expires_at ON enrollment_tokens(expires_at);

-- Subnets (network segmentation)
CREATE TABLE IF NOT EXISTS subnets (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    cidr TEXT NOT NULL UNIQUE,
    description TEXT,
    discovery_source TEXT NOT NULL DEFAULT 'manual',  -- 'manual' | 'auto'
    gateway TEXT,                                       -- default gateway for this subnet
    discovered_at INTEGER,                              -- epoch ms when first auto-discovered
    last_discovered_at INTEGER,                         -- epoch ms of most recent discovery
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL
);

-- Hosts (monitored devices)
CREATE TABLE IF NOT EXISTS hosts (
    host_id TEXT PRIMARY KEY,
    subnet_id TEXT,
    hostname TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'unknown'
        CHECK(status IN ('online', 'stale', 'offline', 'unknown')),
    last_seen INTEGER,
    last_ip TEXT,
    first_seen INTEGER NOT NULL,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    FOREIGN KEY(subnet_id) REFERENCES subnets(id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS idx_hosts_subnet_id ON hosts(subnet_id);
CREATE INDEX IF NOT EXISTS idx_hosts_status ON hosts(status);
CREATE INDEX IF NOT EXISTS idx_hosts_last_seen ON hosts(last_seen);

-- Host inventory (hardware/OS details)
CREATE TABLE IF NOT EXISTS host_inventory (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    host_id TEXT NOT NULL,
    os_name TEXT,
    os_version TEXT,
    os_arch TEXT,
    cpu_model TEXT,
    cpu_cores INTEGER,
    total_mem_bytes INTEGER,
    total_disk_bytes INTEGER,
    mac_address TEXT,
    updated_at INTEGER NOT NULL,
    FOREIGN KEY(host_id) REFERENCES hosts(host_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_host_inventory_host_id ON host_inventory(host_id);

-- Metrics (raw metric points, UTC epoch ms)
CREATE TABLE IF NOT EXISTS metrics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    host_id TEXT NOT NULL,
    metric_id TEXT NOT NULL,
    value REAL NOT NULL,
    unit TEXT NOT NULL,
    timestamp INTEGER NOT NULL,
    FOREIGN KEY(host_id) REFERENCES hosts(host_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_metrics_host_metric_ts ON metrics(host_id, metric_id, timestamp);
CREATE INDEX IF NOT EXISTS idx_metrics_timestamp ON metrics(timestamp);

-- Metrics 1-minute rollups
CREATE TABLE IF NOT EXISTS metrics_1m (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    host_id TEXT NOT NULL,
    metric_id TEXT NOT NULL,
    unit TEXT NOT NULL DEFAULT '',
    dimensions TEXT NOT NULL DEFAULT '{}',
    bucket_start INTEGER NOT NULL,
    avg_value REAL NOT NULL,
    min_value REAL NOT NULL,
    max_value REAL NOT NULL,
    count INTEGER NOT NULL,
    created_at INTEGER NOT NULL,
    FOREIGN KEY(host_id) REFERENCES hosts(host_id) ON DELETE CASCADE,
    UNIQUE(host_id, metric_id, dimensions, bucket_start)
);
CREATE INDEX IF NOT EXISTS idx_metrics_1m_host_metric_bucket ON metrics_1m(host_id, metric_id, bucket_start);
CREATE INDEX IF NOT EXISTS idx_metrics_1m_bucket_start ON metrics_1m(bucket_start);

-- Metrics 1-hour rollups
CREATE TABLE IF NOT EXISTS metrics_1h (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    host_id TEXT NOT NULL,
    metric_id TEXT NOT NULL,
    unit TEXT NOT NULL DEFAULT '',
    dimensions TEXT NOT NULL DEFAULT '{}',
    bucket_start INTEGER NOT NULL,
    avg_value REAL NOT NULL,
    min_value REAL NOT NULL,
    max_value REAL NOT NULL,
    count INTEGER NOT NULL,
    created_at INTEGER NOT NULL,
    FOREIGN KEY(host_id) REFERENCES hosts(host_id) ON DELETE CASCADE,
    UNIQUE(host_id, metric_id, dimensions, bucket_start)
);
CREATE INDEX IF NOT EXISTS idx_metrics_1h_host_metric_bucket ON metrics_1h(host_id, metric_id, bucket_start);
CREATE INDEX IF NOT EXISTS idx_metrics_1h_bucket_start ON metrics_1h(bucket_start);

-- Probe results (network probes)
CREATE TABLE IF NOT EXISTS probe_results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    host_id TEXT NOT NULL,
    probe_type TEXT NOT NULL,
    target TEXT NOT NULL,
    latency_ms REAL,
    packet_loss_pct REAL,
    jitter_ms REAL,
    success INTEGER NOT NULL DEFAULT 0,
    timestamp INTEGER NOT NULL,
    FOREIGN KEY(host_id) REFERENCES hosts(host_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_probe_results_host_ts ON probe_results(host_id, timestamp);
CREATE INDEX IF NOT EXISTS idx_probe_results_type_ts ON probe_results(probe_type, timestamp);

-- Process snapshots
CREATE TABLE IF NOT EXISTS process_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    host_id TEXT NOT NULL,
    pid INTEGER NOT NULL,
    name TEXT NOT NULL,
    cpu_pct REAL,
    mem_bytes INTEGER,
    threads INTEGER,
    start_time INTEGER,
    cmdline TEXT,
    timestamp INTEGER NOT NULL,
    FOREIGN KEY(host_id) REFERENCES hosts(host_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_process_snapshots_host_ts ON process_snapshots(host_id, timestamp);

-- Network interface inventory
CREATE TABLE IF NOT EXISTS interface_inventory (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    host_id TEXT NOT NULL,
    interface_name TEXT NOT NULL,
    interface_type TEXT NOT NULL,
    mac_address TEXT,
    ip_addresses TEXT NOT NULL DEFAULT '[]',
    -- Phase 2: prefix lengths and netmasks for subnet CIDR calculation
    prefix_lengths TEXT NOT NULL DEFAULT '[]',   -- JSON list of ints, one per ip_addresses entry
    netmasks TEXT NOT NULL DEFAULT '[]',          -- JSON list of dotted-decimal, one per entry
    adapter_class TEXT NOT NULL DEFAULT 'unknown',
    subnet_discovery_enabled INTEGER,
    mtu INTEGER,
    is_virtual INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    FOREIGN KEY(host_id) REFERENCES hosts(host_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_interface_inventory_host_name ON interface_inventory(host_id, interface_name);

-- Subnet <-> interface membership (many-to-many, auto-discovered)
CREATE TABLE IF NOT EXISTS subnet_interfaces (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    subnet_id TEXT NOT NULL,
    host_id TEXT NOT NULL,
    interface_name TEXT NOT NULL,
    ip_address TEXT NOT NULL,
    discovered_at INTEGER NOT NULL,
    FOREIGN KEY(subnet_id) REFERENCES subnets(id) ON DELETE CASCADE,
    FOREIGN KEY(host_id) REFERENCES hosts(host_id) ON DELETE CASCADE,
    UNIQUE(subnet_id, host_id, interface_name, ip_address)
);
CREATE INDEX IF NOT EXISTS idx_subnet_interfaces_subnet ON subnet_interfaces(subnet_id);
CREATE INDEX IF NOT EXISTS idx_subnet_interfaces_host ON subnet_interfaces(host_id);

-- Disk partition inventory
CREATE TABLE IF NOT EXISTS disk_partitions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    host_id TEXT NOT NULL,
    device TEXT NOT NULL,
    mountpoint TEXT NOT NULL,
    fs_type TEXT NOT NULL,
    total_bytes INTEGER NOT NULL,
    free_bytes INTEGER NOT NULL,
    used_bytes INTEGER NOT NULL,
    used_pct REAL NOT NULL,
    read_only INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    FOREIGN KEY(host_id) REFERENCES hosts(host_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_disk_partitions_host_mount ON disk_partitions(host_id, mountpoint);

-- Log events
CREATE TABLE IF NOT EXISTS log_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    host_id TEXT NOT NULL,
    level TEXT NOT NULL,
    message TEXT NOT NULL,
    source TEXT,
    timestamp INTEGER NOT NULL,
    FOREIGN KEY(host_id) REFERENCES hosts(host_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_log_events_host_ts ON log_events(host_id, timestamp);
CREATE INDEX IF NOT EXISTS idx_log_events_level_ts ON log_events(level, timestamp);

-- Alert rules (extended: full rule config, evaluation window, duration, etc.)
CREATE TABLE IF NOT EXISTS alert_rules (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT,
    category TEXT NOT NULL DEFAULT 'resource',
    metric_id TEXT,
    operator TEXT NOT NULL DEFAULT 'gt',
    threshold REAL NOT NULL DEFAULT 0,
    warn_threshold REAL,
    duration_seconds INTEGER NOT NULL DEFAULT 0,
    eval_window_seconds INTEGER NOT NULL DEFAULT 300,
    severity TEXT NOT NULL DEFAULT 'warning',
    enabled INTEGER NOT NULL DEFAULT 1,
    scope TEXT NOT NULL DEFAULT 'all',
    scope_value TEXT,
    grace_period_seconds INTEGER NOT NULL DEFAULT 120,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_alert_rules_enabled ON alert_rules(enabled);

-- Alerts (active alert instances - one per rule+host)
CREATE TABLE IF NOT EXISTS alerts (
    id TEXT PRIMARY KEY,
    host_id TEXT NOT NULL,
    rule_id TEXT,
    severity TEXT NOT NULL,
    code TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT,
    status TEXT NOT NULL DEFAULT 'active'
        CHECK(status IN ('active', 'resolved', 'acknowledged')),
    value REAL,
    threshold REAL,
    evidence TEXT,                -- JSON: structured evidence for Windows/hardware alerts
    created_at INTEGER NOT NULL,
    fired_at INTEGER,
    resolved_at INTEGER,
    acknowledged_at INTEGER,
    acknowledged_by TEXT,
    silenced_until INTEGER,
    last_evaluated_at INTEGER,
    FOREIGN KEY(host_id) REFERENCES hosts(host_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_alerts_host_id ON alerts(host_id);
CREATE INDEX IF NOT EXISTS idx_alerts_rule_id ON alerts(rule_id);
CREATE INDEX IF NOT EXISTS idx_alerts_status ON alerts(status);
CREATE INDEX IF NOT EXISTS idx_alerts_severity ON alerts(severity);
CREATE INDEX IF NOT EXISTS idx_alerts_created_at ON alerts(created_at);

-- Event log (append-only operational timeline)
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_type TEXT NOT NULL,
    host_id TEXT,
    alert_id TEXT,
    severity TEXT NOT NULL DEFAULT 'info',
    source TEXT NOT NULL DEFAULT 'system',
    summary TEXT NOT NULL,
    detail TEXT,
    correlation_id TEXT,
    actor TEXT,
    timestamp INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_timestamp ON events(timestamp);
CREATE INDEX IF NOT EXISTS idx_events_host_id ON events(host_id);
CREATE INDEX IF NOT EXISTS idx_events_event_type ON events(event_type);
CREATE INDEX IF NOT EXISTS idx_events_severity ON events(severity);
CREATE INDEX IF NOT EXISTS idx_events_alert_id ON events(alert_id);

-- Incidents
CREATE TABLE IF NOT EXISTS incidents (
    id TEXT PRIMARY KEY,
    host_id TEXT NOT NULL,
    title TEXT NOT NULL,
    severity TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open'
        CHECK(status IN ('open', 'acknowledged', 'resolved', 'closed')),
    created_at INTEGER NOT NULL,
    resolved_at INTEGER,
    closed_at INTEGER,
    acknowledged_at INTEGER,
    acknowledged_by TEXT,
    FOREIGN KEY(host_id) REFERENCES hosts(host_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_incidents_host_id ON incidents(host_id);
CREATE INDEX IF NOT EXISTS idx_incidents_status ON incidents(status);
CREATE INDEX IF NOT EXISTS idx_incidents_created_at ON incidents(created_at);

-- Incident events (timeline)
CREATE TABLE IF NOT EXISTS incident_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    incident_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    detail TEXT,
    created_at INTEGER NOT NULL,
    FOREIGN KEY(incident_id) REFERENCES incidents(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_incident_events_incident_id ON incident_events(incident_id);
CREATE INDEX IF NOT EXISTS idx_incident_events_created_at ON incident_events(created_at);

-- Windows OS events (uploaded by agent after recovery/discovery)
CREATE TABLE IF NOT EXISTS windows_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    host_id TEXT NOT NULL,
    fingerprint TEXT NOT NULL UNIQUE,   -- host_id+channel+provider+record_id
    channel TEXT NOT NULL,              -- e.g. System, Application
    provider TEXT NOT NULL,
    event_id INTEGER NOT NULL,
    event_record_id INTEGER NOT NULL,
    level INTEGER,                      -- Windows event level (1=Critical,2=Error,3=Warning,4=Info)
    level_display TEXT,
    event_time INTEGER NOT NULL,        -- UTC epoch ms of original Windows event
    detected_at INTEGER NOT NULL,       -- UTC epoch ms when agent uploaded
    message TEXT,
    raw_data TEXT,                      -- JSON: full event data/properties
    alert_id TEXT,                      -- linked alert if one was created
    FOREIGN KEY(host_id) REFERENCES hosts(host_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_windows_events_host_time ON windows_events(host_id, event_time);
CREATE INDEX IF NOT EXISTS idx_windows_events_fingerprint ON windows_events(fingerprint);
CREATE INDEX IF NOT EXISTS idx_windows_events_provider ON windows_events(provider, event_id);

-- Agent event collector state (checkpoints for incremental scanning)
CREATE TABLE IF NOT EXISTS agent_collector_state (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    host_id TEXT NOT NULL,
    collector_name TEXT NOT NULL,       -- e.g. 'windows_events:System'
    last_record_id INTEGER,             -- last processed EventRecordID
    last_event_time INTEGER,            -- UTC epoch ms of last processed event
    last_scan_at INTEGER,               -- UTC epoch ms of last successful scan
    scan_error TEXT,                    -- last scan error if any
    UNIQUE(host_id, collector_name),
    FOREIGN KEY(host_id) REFERENCES hosts(host_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_agent_collector_state_host ON agent_collector_state(host_id);

-- Diagnostics (legacy single-check records — preserved for backwards compat)
CREATE TABLE IF NOT EXISTS diagnostics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    host_id TEXT NOT NULL,
    check_name TEXT NOT NULL,
    result TEXT NOT NULL,
    severity TEXT NOT NULL,
    message TEXT,
    timestamp INTEGER NOT NULL,
    FOREIGN KEY(host_id) REFERENCES hosts(host_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_diagnostics_host_ts ON diagnostics(host_id, timestamp);

-- Phase 2: Diagnostic runs (one per "run diagnostics" action)
CREATE TABLE IF NOT EXISTS diagnostic_runs (
    id TEXT PRIMARY KEY,                              -- uuid
    host_id TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'full',            -- 'network'|'resource'|'windows'|'full'
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK(status IN ('pending','running','completed','failed')),
    started_at INTEGER NOT NULL,
    completed_at INTEGER,
    operator TEXT,                                    -- who triggered it
    FOREIGN KEY(host_id) REFERENCES hosts(host_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_diagnostic_runs_host ON diagnostic_runs(host_id, started_at);

-- Phase 2: Individual check results within a run
CREATE TABLE IF NOT EXISTS diagnostic_results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    host_id TEXT NOT NULL,
    check_id TEXT NOT NULL,          -- e.g. 'net.gateway_reach', 'resource.cpu_pressure'
    check_type TEXT NOT NULL,        -- 'network'|'resource'|'windows'
    check_name TEXT NOT NULL,        -- human-readable label
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK(status IN ('pending','running','pass','warning','failure','unavailable')),
    started_at INTEGER,
    completed_at INTEGER,
    duration_ms INTEGER,
    result_value REAL,               -- numeric result if applicable
    result_unit TEXT,                -- unit string
    evidence TEXT,                   -- JSON: raw output / measured values
    explanation TEXT,                -- human-readable explanation
    recommendation TEXT,             -- remediation suggestion
    error_detail TEXT,               -- error message if status=failure/unavailable
    FOREIGN KEY(run_id) REFERENCES diagnostic_runs(id) ON DELETE CASCADE,
    FOREIGN KEY(host_id) REFERENCES hosts(host_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_diagnostic_results_run ON diagnostic_results(run_id);
CREATE INDEX IF NOT EXISTS idx_diagnostic_results_host ON diagnostic_results(host_id, completed_at);

-- Phase 2: Settings store (key/value with category)
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    category TEXT NOT NULL DEFAULT 'general',
    value TEXT NOT NULL,              -- JSON-encoded value
    updated_at INTEGER NOT NULL,
    updated_by TEXT
);
CREATE INDEX IF NOT EXISTS idx_settings_category ON settings(category);

-- Phase 2: Notification channels configuration
CREATE TABLE IF NOT EXISTS notification_channels (
    id TEXT PRIMARY KEY,
    channel_type TEXT NOT NULL,       -- 'email'|'webhook'|'in_app'
    name TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1,
    config TEXT NOT NULL DEFAULT '{}', -- JSON (secrets masked in GET responses)
    last_test_at INTEGER,
    last_test_result TEXT,            -- 'success'|'failure'|null
    last_test_error TEXT,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL
);

-- Ingest batches
CREATE TABLE IF NOT EXISTS ingest_batches (
    id TEXT PRIMARY KEY,
    host_id TEXT NOT NULL,
    received_at INTEGER NOT NULL,
    record_count INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK(status IN ('pending', 'processed', 'failed')),
    error_message TEXT,
    FOREIGN KEY(host_id) REFERENCES hosts(host_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_ingest_batches_host_id ON ingest_batches(host_id);
CREATE INDEX IF NOT EXISTS idx_ingest_batches_status ON ingest_batches(status);

-- Remote endpoint management configuration.
CREATE TABLE IF NOT EXISTS remote_endpoint_config (
    host_id TEXT PRIMARY KEY,
    management_state TEXT NOT NULL DEFAULT 'monitoring_only'
        CHECK(management_state IN ('monitoring_only', 'remote_management_enabled', 'remote_management_unavailable', 'agent_offline')),
    remote_management_enabled INTEGER NOT NULL DEFAULT 0,
    execution_identity TEXT NOT NULL DEFAULT 'unknown',
    elevation_state TEXT NOT NULL DEFAULT 'unknown',
    service_name TEXT,
    service_account TEXT,
    configured_by TEXT,
    configured_at INTEGER,
    updated_at INTEGER NOT NULL,
    last_seen INTEGER,
    FOREIGN KEY(host_id) REFERENCES hosts(host_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_remote_endpoint_config_state ON remote_endpoint_config(management_state);
CREATE INDEX IF NOT EXISTS idx_remote_endpoint_config_enabled ON remote_endpoint_config(remote_management_enabled);

-- Remote action jobs (dashboard -> agent -> Windows operation -> result)
CREATE TABLE IF NOT EXISTS remote_action_jobs (
    job_id TEXT PRIMARY KEY,
    host_id TEXT NOT NULL,
    action_type TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK(status IN ('pending', 'delivered', 'running', 'completed', 'failed', 'cancelled', 'expired')),
    request_correlation_id TEXT,
    reason TEXT,
    payload TEXT NOT NULL DEFAULT '{}',
    result TEXT,
    error_detail TEXT,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    delivered_at INTEGER,
    completed_at INTEGER,
    expires_at INTEGER,
    actor TEXT NOT NULL DEFAULT 'lab_administrator',
    FOREIGN KEY(host_id) REFERENCES hosts(host_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_remote_action_jobs_host_id ON remote_action_jobs(host_id);
CREATE INDEX IF NOT EXISTS idx_remote_action_jobs_status ON remote_action_jobs(status);
CREATE INDEX IF NOT EXISTS idx_remote_action_jobs_created_at ON remote_action_jobs(created_at);
CREATE INDEX IF NOT EXISTS idx_remote_action_jobs_expires_at ON remote_action_jobs(expires_at);

-- Remote terminal sessions.
CREATE TABLE IF NOT EXISTS remote_terminal_sessions (
    session_id TEXT PRIMARY KEY,
    host_id TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active'
        CHECK(status IN ('active', 'closed', 'expired', 'terminated')),
    execution_identity TEXT NOT NULL DEFAULT 'unknown',
    elevation_state TEXT NOT NULL DEFAULT 'unknown',
    created_by TEXT NOT NULL DEFAULT 'lab_administrator',
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    expires_at INTEGER,
    last_activity INTEGER,
    terminal_type TEXT NOT NULL DEFAULT 'powershell',
    metadata TEXT NOT NULL DEFAULT '{}',
    FOREIGN KEY(host_id) REFERENCES hosts(host_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_remote_terminal_sessions_host_id ON remote_terminal_sessions(host_id);
CREATE INDEX IF NOT EXISTS idx_remote_terminal_sessions_status ON remote_terminal_sessions(status);
CREATE INDEX IF NOT EXISTS idx_remote_terminal_sessions_expires_at ON remote_terminal_sessions(expires_at);

-- Remote management audit log.
CREATE TABLE IF NOT EXISTS remote_admin_audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor TEXT NOT NULL,
    host_id TEXT NOT NULL,
    hostname TEXT,
    agent_id TEXT,
    action_type TEXT NOT NULL,
    action_parameters TEXT NOT NULL DEFAULT '{}',
    reason TEXT,
    job_id TEXT,
    execution_identity TEXT,
    result TEXT,
    error_detail TEXT,
    created_at INTEGER NOT NULL,
    FOREIGN KEY(host_id) REFERENCES hosts(host_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_remote_admin_audit_host_id ON remote_admin_audit(host_id);
CREATE INDEX IF NOT EXISTS idx_remote_admin_audit_created_at ON remote_admin_audit(created_at);

-- Device credentials (agent authentication)
CREATE TABLE IF NOT EXISTS device_credentials (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    host_id TEXT NOT NULL,
    credential_hash TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    revoked INTEGER NOT NULL DEFAULT 0,
    revoked_at INTEGER,
    FOREIGN KEY(host_id) REFERENCES hosts(host_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_device_credentials_host_id ON device_credentials(host_id);
CREATE INDEX IF NOT EXISTS idx_device_credentials_hash ON device_credentials(credential_hash);

-- Audit log
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    action TEXT NOT NULL,
    target_type TEXT,
    target_id TEXT,
    detail TEXT,
    created_at INTEGER NOT NULL,
    ip_address TEXT,
    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_log_user_id ON audit_log(user_id);
CREATE INDEX IF NOT EXISTS idx_audit_log_created_at ON audit_log(created_at);
"""


async def initialize(db_path: str) -> None:
    """Create or safely migrate the V2 database.

    Migrations are additive and idempotent. Existing rows are preserved; this
    function never drops or recreates user tables.
    """
    if db_path != ":memory:":
        Path(db_path).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)

    async with aiosqlite.connect(db_path) as db:
        await db.execute("PRAGMA journal_mode=WAL")
        await db.execute("PRAGMA foreign_keys=ON")
        await db.executescript(SCHEMA)

        # Additive migrations for databases created by earlier NetPulse 2.0
        # builds. SQLite cannot add NOT NULL columns without a constant default
        # when rows already exist, so new compatibility fields are nullable.
        migrations = {
            "metrics": {
                "dimensions": "TEXT NOT NULL DEFAULT '{}'",
            },
            "metrics_1m": {
                "unit": "TEXT NOT NULL DEFAULT ''",
                "dimensions": "TEXT NOT NULL DEFAULT '{}'",
            },
            "metrics_1h": {
                "unit": "TEXT NOT NULL DEFAULT ''",
                "dimensions": "TEXT NOT NULL DEFAULT '{}'",
            },
            "process_snapshots": {
                "threads": "INTEGER",
                "start_time": "INTEGER",
                "cmdline": "TEXT",
            },
            "alert_rules": {
                "description": "TEXT",
                "category": "TEXT NOT NULL DEFAULT 'resource'",
                "warn_threshold": "REAL",
                "duration_seconds": "INTEGER NOT NULL DEFAULT 0",
                "eval_window_seconds": "INTEGER NOT NULL DEFAULT 300",
                "scope": "TEXT NOT NULL DEFAULT 'all'",
                "scope_value": "TEXT",
                "grace_period_seconds": "INTEGER NOT NULL DEFAULT 120",
            },
            "alerts": {
                "value": "REAL",
                "threshold": "REAL",
                "evidence": "TEXT",
                "fired_at": "INTEGER",
                "silenced_until": "INTEGER",
                "last_evaluated_at": "INTEGER",
            },
        }
        for table_name, columns in migrations.items():
            cursor = await db.execute(f"PRAGMA table_info({table_name})")
            existing = {row[1] for row in await cursor.fetchall()}
            for column_name, column_sql in columns.items():
                if column_name not in existing:
                    await db.execute(
                        f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_sql}"
                    )

        # Migration: make alert_rules.metric_id nullable.
        # The original schema defined metric_id TEXT NOT NULL, which blocks
        # inserting heartbeat_missed and event_based rules (metric_id is NULL).
        # SQLite cannot ALTER COLUMN, so we use the table-rebuild pattern,
        # guarded by checking the notnull flag in PRAGMA table_info.
        cursor = await db.execute("PRAGMA table_info(alert_rules)")
        col_info = {row[1]: row for row in await cursor.fetchall()}
        metric_id_col = col_info.get("metric_id")
        if metric_id_col is not None and metric_id_col[3] == 1:  # notnull == 1
            # Rename existing table, recreate with nullable metric_id, copy data.
            await db.execute("PRAGMA foreign_keys=OFF")
            await db.execute(
                "ALTER TABLE alert_rules RENAME TO alert_rules_old_v5"
            )
            await db.execute(
                """
                CREATE TABLE alert_rules (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    description TEXT,
                    category TEXT NOT NULL DEFAULT 'resource',
                    metric_id TEXT,
                    operator TEXT NOT NULL DEFAULT 'gt',
                    threshold REAL NOT NULL DEFAULT 0,
                    warn_threshold REAL,
                    duration_seconds INTEGER NOT NULL DEFAULT 0,
                    eval_window_seconds INTEGER NOT NULL DEFAULT 300,
                    severity TEXT NOT NULL DEFAULT 'warning',
                    enabled INTEGER NOT NULL DEFAULT 1,
                    scope TEXT NOT NULL DEFAULT 'all',
                    scope_value TEXT,
                    grace_period_seconds INTEGER NOT NULL DEFAULT 120,
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL
                )
                """
            )
            await db.execute(
                """
                INSERT INTO alert_rules
                    (id, name, description, category, metric_id, operator, threshold,
                     warn_threshold, duration_seconds, eval_window_seconds, severity,
                     enabled, scope, scope_value, grace_period_seconds,
                     created_at, updated_at)
                SELECT  id, name, description, category, metric_id, operator, threshold,
                        warn_threshold, duration_seconds, eval_window_seconds, severity,
                        enabled, scope, scope_value, grace_period_seconds,
                        created_at, updated_at
                FROM alert_rules_old_v5
                """
            )
            await db.execute("DROP TABLE alert_rules_old_v5")
            await db.execute("PRAGMA foreign_keys=ON")
            # Recreate indexes after table rebuild.
            await db.execute(
                "CREATE INDEX IF NOT EXISTS idx_alert_rules_enabled ON alert_rules(enabled)"
            )
            await db.execute(
                "CREATE INDEX IF NOT EXISTS idx_alert_rules_category ON alert_rules(category)"
            )

        # Post-migration indexes (must run AFTER additive columns are added so
        # that the column they reference actually exists in older databases).
        post_migration_indexes = [
            "CREATE INDEX IF NOT EXISTS idx_alert_rules_category ON alert_rules(category)",
            "CREATE INDEX IF NOT EXISTS idx_alerts_rule_id ON alerts(rule_id)",
            "CREATE INDEX IF NOT EXISTS idx_alerts_severity ON alerts(severity)",
            # Partial index: only valid after SQLite 3.8.9; safe on modern builds.
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_alerts_active_unique "
            "ON alerts(rule_id, host_id) WHERE status IN ('active', 'acknowledged')",
        ]
        for index_sql in post_migration_indexes:
            try:
                await db.execute(index_sql)
            except Exception:
                pass  # Index already exists or partial-index not supported

        # Phase 2 additive column migrations
        phase2_col_migrations = {
            "subnets": {
                "discovery_source": "TEXT NOT NULL DEFAULT 'manual'",
                "gateway": "TEXT",
                "discovered_at": "INTEGER",
                "last_discovered_at": "INTEGER",
            },
            "interface_inventory": {
                "prefix_lengths": "TEXT NOT NULL DEFAULT '[]'",
                "netmasks": "TEXT NOT NULL DEFAULT '[]'",
                "adapter_class": "TEXT NOT NULL DEFAULT 'unknown'",
                "subnet_discovery_enabled": "INTEGER",
            },
        }
        for table_name, columns in phase2_col_migrations.items():
            cursor = await db.execute(f"PRAGMA table_info({table_name})")
            existing = {row[1] for row in await cursor.fetchall()}
            for column_name, column_sql in columns.items():
                if column_name not in existing:
                    await db.execute(
                        f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_sql}"
                    )

        await db.execute(
            "UPDATE subnets SET last_discovered_at=discovered_at "
            "WHERE last_discovered_at IS NULL AND discovery_source='auto'"
        )

        # Create Phase 2 tables if they don't exist yet (idempotent)
        phase2_tables = [
            """CREATE TABLE IF NOT EXISTS subnet_interfaces (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                subnet_id TEXT NOT NULL,
                host_id TEXT NOT NULL,
                interface_name TEXT NOT NULL,
                ip_address TEXT NOT NULL,
                discovered_at INTEGER NOT NULL,
                FOREIGN KEY(subnet_id) REFERENCES subnets(id) ON DELETE CASCADE,
                FOREIGN KEY(host_id) REFERENCES hosts(host_id) ON DELETE CASCADE,
                UNIQUE(subnet_id, host_id, interface_name, ip_address)
            )""",
            "CREATE INDEX IF NOT EXISTS idx_subnet_interfaces_subnet ON subnet_interfaces(subnet_id)",
            "CREATE INDEX IF NOT EXISTS idx_subnet_interfaces_host ON subnet_interfaces(host_id)",
            """CREATE TABLE IF NOT EXISTS diagnostic_runs (
                id TEXT PRIMARY KEY,
                host_id TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT 'full',
                status TEXT NOT NULL DEFAULT 'pending',
                started_at INTEGER NOT NULL,
                completed_at INTEGER,
                operator TEXT,
                FOREIGN KEY(host_id) REFERENCES hosts(host_id) ON DELETE CASCADE
            )""",
            "CREATE INDEX IF NOT EXISTS idx_diagnostic_runs_host ON diagnostic_runs(host_id, started_at)",
            """CREATE TABLE IF NOT EXISTS diagnostic_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id TEXT NOT NULL,
                host_id TEXT NOT NULL,
                check_id TEXT NOT NULL,
                check_type TEXT NOT NULL,
                check_name TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                started_at INTEGER,
                completed_at INTEGER,
                duration_ms INTEGER,
                result_value REAL,
                result_unit TEXT,
                evidence TEXT,
                explanation TEXT,
                recommendation TEXT,
                error_detail TEXT,
                FOREIGN KEY(run_id) REFERENCES diagnostic_runs(id) ON DELETE CASCADE,
                FOREIGN KEY(host_id) REFERENCES hosts(host_id) ON DELETE CASCADE
            )""",
            "CREATE INDEX IF NOT EXISTS idx_diagnostic_results_run ON diagnostic_results(run_id)",
            "CREATE INDEX IF NOT EXISTS idx_diagnostic_results_host ON diagnostic_results(host_id, completed_at)",
            """CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                category TEXT NOT NULL DEFAULT 'general',
                value TEXT NOT NULL,
                updated_at INTEGER NOT NULL,
                updated_by TEXT
            )""",
            "CREATE INDEX IF NOT EXISTS idx_settings_category ON settings(category)",
            """CREATE TABLE IF NOT EXISTS notification_channels (
                id TEXT PRIMARY KEY,
                channel_type TEXT NOT NULL,
                name TEXT NOT NULL,
                enabled INTEGER NOT NULL DEFAULT 1,
                config TEXT NOT NULL DEFAULT '{}',
                last_test_at INTEGER,
                last_test_result TEXT,
                last_test_error TEXT,
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL
            )""",
            """CREATE TABLE IF NOT EXISTS remote_endpoint_config (
                host_id TEXT PRIMARY KEY,
                management_state TEXT NOT NULL DEFAULT 'monitoring_only'
                    CHECK(management_state IN ('monitoring_only', 'remote_management_enabled', 'remote_management_unavailable', 'agent_offline')),
                remote_management_enabled INTEGER NOT NULL DEFAULT 0,
                execution_identity TEXT NOT NULL DEFAULT 'unknown',
                elevation_state TEXT NOT NULL DEFAULT 'unknown',
                service_name TEXT,
                service_account TEXT,
                configured_by TEXT,
                configured_at INTEGER,
                updated_at INTEGER NOT NULL,
                last_seen INTEGER,
                FOREIGN KEY(host_id) REFERENCES hosts(host_id) ON DELETE CASCADE
            )""",
            "CREATE INDEX IF NOT EXISTS idx_remote_endpoint_config_state ON remote_endpoint_config(management_state)",
            "CREATE INDEX IF NOT EXISTS idx_remote_endpoint_config_enabled ON remote_endpoint_config(remote_management_enabled)",
            """CREATE TABLE IF NOT EXISTS remote_action_jobs (
                job_id TEXT PRIMARY KEY,
                host_id TEXT NOT NULL,
                action_type TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending'
                    CHECK(status IN ('pending', 'delivered', 'running', 'completed', 'failed', 'cancelled', 'expired')),
                request_correlation_id TEXT,
                reason TEXT,
                payload TEXT NOT NULL DEFAULT '{}',
                result TEXT,
                error_detail TEXT,
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL,
                delivered_at INTEGER,
                completed_at INTEGER,
                expires_at INTEGER,
                actor TEXT NOT NULL DEFAULT 'lab_administrator',
                FOREIGN KEY(host_id) REFERENCES hosts(host_id) ON DELETE CASCADE
            )""",
            "CREATE INDEX IF NOT EXISTS idx_remote_action_jobs_host_id ON remote_action_jobs(host_id)",
            "CREATE INDEX IF NOT EXISTS idx_remote_action_jobs_status ON remote_action_jobs(status)",
            "CREATE INDEX IF NOT EXISTS idx_remote_action_jobs_created_at ON remote_action_jobs(created_at)",
            "CREATE INDEX IF NOT EXISTS idx_remote_action_jobs_expires_at ON remote_action_jobs(expires_at)",
            """CREATE TABLE IF NOT EXISTS remote_terminal_sessions (
                session_id TEXT PRIMARY KEY,
                host_id TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active'
                    CHECK(status IN ('active', 'closed', 'expired', 'terminated')),
                execution_identity TEXT NOT NULL DEFAULT 'unknown',
                elevation_state TEXT NOT NULL DEFAULT 'unknown',
                created_by TEXT NOT NULL DEFAULT 'lab_administrator',
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL,
                expires_at INTEGER,
                last_activity INTEGER,
                terminal_type TEXT NOT NULL DEFAULT 'powershell',
                metadata TEXT NOT NULL DEFAULT '{}',
                FOREIGN KEY(host_id) REFERENCES hosts(host_id) ON DELETE CASCADE
            )""",
            "CREATE INDEX IF NOT EXISTS idx_remote_terminal_sessions_host_id ON remote_terminal_sessions(host_id)",
            "CREATE INDEX IF NOT EXISTS idx_remote_terminal_sessions_status ON remote_terminal_sessions(status)",
            "CREATE INDEX IF NOT EXISTS idx_remote_terminal_sessions_expires_at ON remote_terminal_sessions(expires_at)",
            """CREATE TABLE IF NOT EXISTS remote_admin_audit (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                actor TEXT NOT NULL,
                host_id TEXT NOT NULL,
                hostname TEXT,
                agent_id TEXT,
                action_type TEXT NOT NULL,
                action_parameters TEXT NOT NULL DEFAULT '{}',
                reason TEXT,
                job_id TEXT,
                execution_identity TEXT,
                result TEXT,
                error_detail TEXT,
                created_at INTEGER NOT NULL,
                FOREIGN KEY(host_id) REFERENCES hosts(host_id) ON DELETE CASCADE
            )""",
            "CREATE INDEX IF NOT EXISTS idx_remote_admin_audit_host_id ON remote_admin_audit(host_id)",
            "CREATE INDEX IF NOT EXISTS idx_remote_admin_audit_created_at ON remote_admin_audit(created_at)",
        ]
        for sql in phase2_tables:
            try:
                await db.execute(sql)
            except Exception:
                pass  # Table already exists or index already exists

        # Earlier Phase 2 builds keyed memberships only by interface, losing
        # additional addresses on that same interface/subnet. Rebuild additively
        # while preserving every existing membership row and its primary key.
        cursor = await db.execute("PRAGMA index_list(subnet_interfaces)")
        unique_indexes = [row[1] for row in await cursor.fetchall() if row[2]]
        membership_unique_columns: set[str] = set()
        for index_name in unique_indexes:
            cursor = await db.execute(f'PRAGMA index_info("{index_name}")')
            columns = {row[2] for row in await cursor.fetchall()}
            if {"subnet_id", "host_id", "interface_name"}.issubset(columns):
                membership_unique_columns = columns
                break
        required_membership_key = {
            "subnet_id", "host_id", "interface_name", "ip_address",
        }
        if membership_unique_columns != required_membership_key:
            await db.execute(
                """CREATE TABLE subnet_interfaces_v8 (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    subnet_id TEXT NOT NULL,
                    host_id TEXT NOT NULL,
                    interface_name TEXT NOT NULL,
                    ip_address TEXT NOT NULL,
                    discovered_at INTEGER NOT NULL,
                    FOREIGN KEY(subnet_id) REFERENCES subnets(id) ON DELETE CASCADE,
                    FOREIGN KEY(host_id) REFERENCES hosts(host_id) ON DELETE CASCADE,
                    UNIQUE(subnet_id, host_id, interface_name, ip_address)
                )"""
            )
            await db.execute(
                """INSERT OR IGNORE INTO subnet_interfaces_v8
                   (id, subnet_id, host_id, interface_name, ip_address, discovered_at)
                   SELECT id, subnet_id, host_id, interface_name, ip_address, discovered_at
                   FROM subnet_interfaces"""
            )
            await db.execute("DROP TABLE subnet_interfaces")
            await db.execute("ALTER TABLE subnet_interfaces_v8 RENAME TO subnet_interfaces")
        await db.execute(
            "CREATE INDEX IF NOT EXISTS idx_subnet_interfaces_subnet ON subnet_interfaces(subnet_id)"
        )
        await db.execute(
            "CREATE INDEX IF NOT EXISTS idx_subnet_interfaces_host ON subnet_interfaces(host_id)"
        )

        # Keep schema versions as an append-only history. Re-running startup
        # does not duplicate a version record.
        now_ms = int(time.time() * 1000)
        await db.execute(
            "INSERT OR IGNORE INTO schema_version(version, applied_at) VALUES (?, ?)",
            (SCHEMA_VERSION, now_ms),
        )
        await db.commit()
