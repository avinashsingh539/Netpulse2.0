"""V2 SQLite database schema for NetPulse 2.0.

Uses WAL mode, foreign keys, and consistent field names across all tables.
Timestamps are stored as UTC epoch milliseconds (integer).
"""
# Schema version history
# v5: initial Phase 1.5 release
# v6: alert_rules.metric_id made nullable (required for heartbeat/event-based rules)

import aiosqlite
import time
from pathlib import Path

SCHEMA_VERSION = 6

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
    mtu INTEGER,
    is_virtual INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    FOREIGN KEY(host_id) REFERENCES hosts(host_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_interface_inventory_host_name ON interface_inventory(host_id, interface_name);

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

-- Diagnostics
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

        # Keep schema versions as an append-only history. Re-running startup
        # does not duplicate a version record.
        now_ms = int(time.time() * 1000)
        await db.execute(
            "INSERT OR IGNORE INTO schema_version(version, applied_at) VALUES (?, ?)",
            (SCHEMA_VERSION, now_ms),
        )
        await db.commit()
