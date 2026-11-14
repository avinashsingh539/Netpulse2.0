"""Alert evaluation engine for NetPulse 2.0.

Runs as a background asyncio task inside the FastAPI lifespan.  It evaluates
alert rules against the most-recent metric samples and host heartbeat state,
creates/updates/resolves alert instances, and appends events to the operational
event log.

Design principles:
- One active alert instance per (rule_id, host_id) pair at any time.
- Repeated evaluation cycles update the existing instance; they never create
  duplicates.
- Status transitions:  pending → active → resolved  (or acknowledged/silenced).
- Acknowledgement and silence do not mask a still-failing condition.
- The event log is append-only; old records are never modified.
- Exceptions inside a single rule evaluation are caught and logged; they never
  stop the evaluator loop.
- All timestamps are UTC epoch milliseconds.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import secrets
import time
from typing import Any

import aiosqlite

logger = logging.getLogger("netpulse.alert_engine")

# ---------------------------------------------------------------------------
# Default rule definitions
# ---------------------------------------------------------------------------

HEARTBEAT_TIMEOUT_SECONDS = max(
    15, int(os.getenv("NETPULSE_HEARTBEAT_TIMEOUT_SECONDS", "45"))
)
ENROLLMENT_GRACE_SECONDS = int(os.getenv("NETPULSE_ALERT_GRACE_SECONDS", "120"))

DEFAULT_RULES: list[dict[str, Any]] = [
    {
        "id": "rule-host-offline",
        "name": "Agent offline",
        "description": (
            "Fires when a host has not sent a heartbeat within the configured "
            "heartbeat timeout window."
        ),
        "category": "availability",
        "metric_id": None,
        "operator": "heartbeat_missed",
        "threshold": 0,
        "warn_threshold": None,
        "duration_seconds": 0,
        "eval_window_seconds": HEARTBEAT_TIMEOUT_SECONDS * 3,
        "severity": "critical",
        "enabled": 1,
        "scope": "all",
        "scope_value": None,
        "grace_period_seconds": ENROLLMENT_GRACE_SECONDS,
    },
    {
        "id": "rule-cpu-warning",
        "name": "CPU utilization warning",
        "description": "CPU usage sustained above 80% for 2 minutes.",
        "category": "resource",
        "metric_id": "cpu.total",
        "operator": "gt",
        "threshold": 80.0,
        "warn_threshold": None,
        "duration_seconds": 120,
        "eval_window_seconds": 300,
        "severity": "warning",
        "enabled": 1,
        "scope": "all",
        "scope_value": None,
        "grace_period_seconds": ENROLLMENT_GRACE_SECONDS,
    },
    {
        "id": "rule-cpu-critical",
        "name": "CPU utilization critical",
        "description": "CPU usage sustained above 90% for 2 minutes.",
        "category": "resource",
        "metric_id": "cpu.total",
        "operator": "gt",
        "threshold": 90.0,
        "warn_threshold": None,
        "duration_seconds": 120,
        "eval_window_seconds": 300,
        "severity": "critical",
        "enabled": 1,
        "scope": "all",
        "scope_value": None,
        "grace_period_seconds": ENROLLMENT_GRACE_SECONDS,
    },
    {
        "id": "rule-mem-warning",
        "name": "Memory utilization warning",
        "description": "Memory usage above 85% for 3 minutes.",
        "category": "resource",
        "metric_id": "mem.used_pct",
        "operator": "gt",
        "threshold": 85.0,
        "warn_threshold": None,
        "duration_seconds": 180,
        "eval_window_seconds": 300,
        "severity": "warning",
        "enabled": 1,
        "scope": "all",
        "scope_value": None,
        "grace_period_seconds": ENROLLMENT_GRACE_SECONDS,
    },
    {
        "id": "rule-mem-critical",
        "name": "Memory utilization critical",
        "description": "Memory usage above 95% for 2 minutes.",
        "category": "resource",
        "metric_id": "mem.used_pct",
        "operator": "gt",
        "threshold": 95.0,
        "warn_threshold": None,
        "duration_seconds": 120,
        "eval_window_seconds": 300,
        "severity": "critical",
        "enabled": 1,
        "scope": "all",
        "scope_value": None,
        "grace_period_seconds": ENROLLMENT_GRACE_SECONDS,
    },
    {
        "id": "rule-disk-warning",
        "name": "Disk utilization warning",
        "description": "Disk usage above 80%.",
        "category": "resource",
        "metric_id": "disk.used_pct",
        "operator": "gt",
        "threshold": 80.0,
        "warn_threshold": None,
        "duration_seconds": 0,
        "eval_window_seconds": 600,
        "severity": "warning",
        "enabled": 1,
        "scope": "all",
        "scope_value": None,
        "grace_period_seconds": ENROLLMENT_GRACE_SECONDS,
    },
    {
        "id": "rule-disk-critical",
        "name": "Disk utilization critical",
        "description": "Disk usage above 90%.",
        "category": "resource",
        "metric_id": "disk.used_pct",
        "operator": "gt",
        "threshold": 90.0,
        "warn_threshold": None,
        "duration_seconds": 0,
        "eval_window_seconds": 600,
        "severity": "critical",
        "enabled": 1,
        "scope": "all",
        "scope_value": None,
        "grace_period_seconds": ENROLLMENT_GRACE_SECONDS,
    },
    {
        "id": "rule-probe-latency",
        "name": "Probe latency high",
        "description": "Network probe latency above 500ms sustained for 5 minutes.",
        "category": "network",
        "metric_id": "probe.latency",
        "operator": "gt",
        "threshold": 500.0,
        "warn_threshold": None,
        "duration_seconds": 300,
        "eval_window_seconds": 600,
        "severity": "warning",
        "enabled": 1,
        "scope": "all",
        "scope_value": None,
        "grace_period_seconds": ENROLLMENT_GRACE_SECONDS,
    },
    {
        "id": "rule-probe-loss",
        "name": "Packet loss detected",
        "description": "Network probe packet loss above 10%.",
        "category": "network",
        "metric_id": "probe.loss",
        "operator": "gt",
        "threshold": 10.0,
        "warn_threshold": None,
        "duration_seconds": 60,
        "eval_window_seconds": 300,
        "severity": "warning",
        "enabled": 1,
        "scope": "all",
        "scope_value": None,
        "grace_period_seconds": ENROLLMENT_GRACE_SECONDS,
    },
    {
        "id": "rule-telemetry-missing",
        "name": "Telemetry missing",
        "description": (
            "No CPU or memory metrics received from this host within 5 minutes "
            "while the host is not explicitly offline."
        ),
        "category": "availability",
        "metric_id": "cpu.total",
        "operator": "missing",
        "threshold": 300.0,
        "warn_threshold": None,
        "duration_seconds": 0,
        "eval_window_seconds": 300,
        "severity": "warning",
        "enabled": 1,
        "scope": "all",
        "scope_value": None,
        "grace_period_seconds": ENROLLMENT_GRACE_SECONDS,
    },
]


# ---------------------------------------------------------------------------
# Event helpers
# ---------------------------------------------------------------------------

async def append_event(
    db: aiosqlite.Connection,
    *,
    event_type: str,
    summary: str,
    host_id: str | None = None,
    alert_id: str | None = None,
    severity: str = "info",
    source: str = "system",
    detail: dict | None = None,
    correlation_id: str | None = None,
    actor: str | None = None,
    timestamp: int | None = None,
) -> int:
    """Insert a single event record and return its rowid."""
    now_ms = timestamp if timestamp is not None else int(time.time() * 1000)
    detail_json = json.dumps(detail) if detail else None
    cursor = await db.execute(
        "INSERT INTO events(event_type, host_id, alert_id, severity, source, "
        "summary, detail, correlation_id, actor, timestamp) "
        "VALUES (?,?,?,?,?,?,?,?,?,?)",
        (event_type, host_id, alert_id, severity, source,
         summary, detail_json, correlation_id, actor, now_ms),
    )
    return cursor.lastrowid


# ---------------------------------------------------------------------------
# Rule seed helpers
# ---------------------------------------------------------------------------

async def seed_default_rules(db: aiosqlite.Connection) -> None:
    """Insert default rules if they don't yet exist. Never overwrites."""
    now_ms = int(time.time() * 1000)
    for rule in DEFAULT_RULES:
        await db.execute(
            "INSERT OR IGNORE INTO alert_rules "
            "(id, name, description, category, metric_id, operator, threshold, "
            "warn_threshold, duration_seconds, eval_window_seconds, severity, "
            "enabled, scope, scope_value, grace_period_seconds, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                rule["id"], rule["name"], rule.get("description"),
                rule["category"], rule.get("metric_id"), rule["operator"],
                rule["threshold"], rule.get("warn_threshold"),
                rule["duration_seconds"], rule["eval_window_seconds"],
                rule["severity"], rule["enabled"],
                rule["scope"], rule.get("scope_value"),
                rule["grace_period_seconds"], now_ms, now_ms,
            ),
        )
    await db.commit()


# ---------------------------------------------------------------------------
# Core evaluator
# ---------------------------------------------------------------------------

class AlertEngine:
    """Background alert evaluation loop.

    Instantiated once inside the FastAPI lifespan and started via
    ``start()``.  ``stop()`` cancels the asyncio task cleanly.
    """

    EVAL_INTERVAL_SECONDS = int(os.getenv("NETPULSE_ALERT_EVAL_INTERVAL", "15"))

    def __init__(self, db_path: str) -> None:
        self._db_path = db_path
        self._task: asyncio.Task | None = None
        self._stop_event = asyncio.Event()

    def start(self) -> None:
        self._stop_event.clear()
        self._task = asyncio.create_task(self._run(), name="alert-engine")
        logger.info(
            "alert_engine_start eval_interval=%ds db=%s",
            self.EVAL_INTERVAL_SECONDS, self._db_path,
        )

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        logger.info("alert_engine_stop")

    async def _run(self) -> None:
        while not self._stop_event.is_set():
            try:
                await self._evaluate_all()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.error("alert_engine_cycle_error error=%s", exc, exc_info=True)
            try:
                await asyncio.wait_for(
                    asyncio.shield(self._stop_event.wait()),
                    timeout=self.EVAL_INTERVAL_SECONDS,
                )
                break  # stop event was set
            except asyncio.TimeoutError:
                pass  # normal: continue next cycle

    async def _evaluate_all(self) -> None:
        async with aiosqlite.connect(self._db_path) as db:
            db.row_factory = aiosqlite.Row
            await db.execute("PRAGMA journal_mode=WAL")
            await db.execute("PRAGMA foreign_keys=ON")

            # Fetch enabled rules
            cursor = await db.execute(
                "SELECT id, name, description, category, metric_id, operator, "
                "threshold, warn_threshold, duration_seconds, eval_window_seconds, "
                "severity, scope, scope_value, grace_period_seconds "
                "FROM alert_rules WHERE enabled=1"
            )
            rules = [dict(row) for row in await cursor.fetchall()]

            # Fetch all hosts (we evaluate against all by default)
            cursor = await db.execute(
                "SELECT host_id, hostname, last_seen, first_seen, status FROM hosts"
            )
            hosts = [dict(row) for row in await cursor.fetchall()]

            now_ms = int(time.time() * 1000)

            for rule in rules:
                for host in hosts:
                    # Skip hosts still in the enrollment grace period.
                    first_seen = host.get("first_seen") or now_ms
                    grace_ms = rule["grace_period_seconds"] * 1000
                    if now_ms - first_seen < grace_ms:
                        continue

                    try:
                        await self._evaluate_rule_host(db, rule, host, now_ms)
                    except Exception as exc:
                        logger.warning(
                            "eval_error rule=%s host=%s error=%s",
                            rule["id"], host["host_id"], exc,
                        )

            await db.commit()

    # ------------------------------------------------------------------
    # Per-rule per-host evaluation
    # ------------------------------------------------------------------

    async def _evaluate_rule_host(
        self,
        db: aiosqlite.Connection,
        rule: dict,
        host: dict,
        now_ms: int,
    ) -> None:
        host_id = host["host_id"]
        rule_id = rule["id"]
        operator = rule["operator"]

        condition_met, current_value = await self._check_condition(
            db, rule, host, now_ms
        )

        # Fetch the existing active/acknowledged alert for this rule+host, if any.
        cursor = await db.execute(
            "SELECT id, status, created_at, fired_at, silenced_until, description "
            "FROM alerts WHERE rule_id=? AND host_id=? "
            "AND status IN ('active', 'acknowledged') LIMIT 1",
            (rule_id, host_id),
        )
        existing = await cursor.fetchone()
        existing = dict(existing) if existing else None

        if condition_met:
            if existing is None:
                await self._open_alert(db, rule, host, current_value, now_ms)
            else:
                # Update last_evaluated_at and current value on existing alert.
                await db.execute(
                    "UPDATE alerts SET last_evaluated_at=?, value=? WHERE id=?",
                    (now_ms, current_value, existing["id"]),
                )
        else:
            if existing is not None:
                await self._resolve_alert(db, existing, rule, host, current_value, now_ms)

    async def _check_condition(
        self,
        db: aiosqlite.Connection,
        rule: dict,
        host: dict,
        now_ms: int,
    ) -> tuple[bool, float | None]:
        """Return (condition_met, current_value)."""
        operator = rule["operator"]
        threshold = rule["threshold"]
        window_ms = int(rule["eval_window_seconds"] * 1000)
        since_ms = now_ms - window_ms

        if operator == "heartbeat_missed":
            return await self._check_heartbeat(host, now_ms, threshold)

        if operator == "missing":
            # Condition: no samples for metric_id in the eval window.
            metric_id = rule["metric_id"]
            cursor = await db.execute(
                "SELECT COUNT(*) FROM metrics WHERE host_id=? AND metric_id=? AND timestamp>=?",
                (host["host_id"], metric_id, since_ms),
            )
            count = (await cursor.fetchone())[0]
            return count == 0, None

        # Metric threshold operators: gt, gte, lt, lte, eq
        metric_id = rule["metric_id"]
        if not metric_id:
            return False, None

        cursor = await db.execute(
            "SELECT AVG(value) FROM metrics "
            "WHERE host_id=? AND metric_id=? AND timestamp>=?",
            (host["host_id"], metric_id, since_ms),
        )
        row = await cursor.fetchone()
        avg_value = row[0] if row and row[0] is not None else None
        if avg_value is None:
            return False, None

        duration_ms = int(rule["duration_seconds"] * 1000)
        if duration_ms > 0:
            # Must have breached threshold throughout the entire duration window.
            dur_since = now_ms - duration_ms
            cursor = await db.execute(
                "SELECT COUNT(*), SUM(CASE WHEN value > ? THEN 1 ELSE 0 END) "
                "FROM metrics WHERE host_id=? AND metric_id=? AND timestamp>=?",
                (threshold, host["host_id"], metric_id, dur_since),
            )
            row = await cursor.fetchone()
            total = row[0] if row else 0
            if total == 0:
                return False, avg_value
            over_threshold = row[1] if row and row[1] else 0
            # Require ≥80% of samples in duration window to exceed threshold.
            if (over_threshold / total) < 0.8:
                return False, avg_value

        met = self._compare(avg_value, operator, threshold)
        return met, round(avg_value, 2)

    @staticmethod
    def _compare(value: float, operator: str, threshold: float) -> bool:
        if operator == "gt":
            return value > threshold
        if operator == "gte":
            return value >= threshold
        if operator == "lt":
            return value < threshold
        if operator == "lte":
            return value <= threshold
        if operator == "eq":
            return abs(value - threshold) < 1e-9
        return False

    @staticmethod
    async def _check_heartbeat(
        host: dict, now_ms: int, threshold: float
    ) -> tuple[bool, float | None]:
        last_seen = host.get("last_seen")
        if last_seen is None:
            # Host was enrolled but never seen — treat as missed after grace.
            return True, None
        timeout_ms = HEARTBEAT_TIMEOUT_SECONDS * 1000
        age_ms = now_ms - int(last_seen)
        missed = age_ms > timeout_ms
        return missed, round(age_ms / 1000, 1)

    # ------------------------------------------------------------------
    # Alert lifecycle transitions
    # ------------------------------------------------------------------

    async def _open_alert(
        self,
        db: aiosqlite.Connection,
        rule: dict,
        host: dict,
        current_value: float | None,
        now_ms: int,
    ) -> None:
        alert_id = f"alert-{secrets.token_urlsafe(10)}"
        host_id = host["host_id"]
        hostname = host.get("hostname", host_id)
        severity = rule["severity"]
        threshold = rule["threshold"]

        # Build human-readable description
        metric_id = rule.get("metric_id") or "heartbeat"
        if rule["operator"] == "heartbeat_missed":
            description = (
                f"{hostname} has not sent a heartbeat for "
                f"{current_value or '?'}s (timeout={HEARTBEAT_TIMEOUT_SECONDS}s)."
            )
        elif rule["operator"] == "missing":
            description = (
                f"No {metric_id} samples received from {hostname} "
                f"in the last {rule['eval_window_seconds']}s."
            )
        else:
            unit = "%" if "pct" in metric_id or metric_id in ("cpu.total",) else ""
            description = (
                f"{metric_id} is {current_value}{unit} on {hostname} "
                f"(threshold: {threshold}{unit})."
            )

        await db.execute(
            "INSERT INTO alerts(id, host_id, rule_id, severity, code, title, "
            "description, status, value, threshold, created_at, fired_at, "
            "last_evaluated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                alert_id, host_id, rule["id"], severity,
                rule["id"],           # code = rule id
                rule["name"],
                description,
                "active",
                current_value,
                threshold,
                now_ms, now_ms, now_ms,
            ),
        )

        event_detail = {
            "rule_id": rule["id"],
            "metric_id": metric_id,
            "value": current_value,
            "threshold": threshold,
            "operator": rule["operator"],
        }
        await append_event(
            db,
            event_type="alert.fired",
            host_id=host_id,
            alert_id=alert_id,
            severity=severity,
            summary=f"Alert fired: {rule['name']} on {hostname}",
            detail=event_detail,
            correlation_id=alert_id,
            timestamp=now_ms,
        )
        logger.info(
            "alert_fired alert_id=%s rule=%s host=%s severity=%s value=%s",
            alert_id, rule["id"], host_id, severity, current_value,
        )

    async def _resolve_alert(
        self,
        db: aiosqlite.Connection,
        existing: dict,
        rule: dict,
        host: dict,
        current_value: float | None,
        now_ms: int,
    ) -> None:
        alert_id = existing["id"]
        host_id = host["host_id"]
        hostname = host.get("hostname", host_id)

        await db.execute(
            "UPDATE alerts SET status='resolved', resolved_at=?, "
            "value=?, last_evaluated_at=? WHERE id=?",
            (now_ms, current_value, now_ms, alert_id),
        )

        await append_event(
            db,
            event_type="alert.resolved",
            host_id=host_id,
            alert_id=alert_id,
            severity="info",
            summary=f"Alert resolved: {rule['name']} on {hostname}",
            detail={
                "rule_id": rule["id"],
                "value": current_value,
                "threshold": rule["threshold"],
                "duration_ms": now_ms - existing.get("created_at", now_ms),
            },
            correlation_id=alert_id,
            timestamp=now_ms,
        )
        logger.info(
            "alert_resolved alert_id=%s rule=%s host=%s",
            alert_id, rule["id"], host_id,
        )


# ---------------------------------------------------------------------------
# Public convenience: record lifecycle events (called from main_v2.py)
# ---------------------------------------------------------------------------

async def record_host_event(
    db: aiosqlite.Connection,
    *,
    event_type: str,
    host_id: str,
    hostname: str,
    severity: str = "info",
    detail: dict | None = None,
    timestamp: int | None = None,
) -> None:
    """Record a host lifecycle event in the events log."""
    _summaries = {
        "host.enrolled": f"Host {hostname} enrolled",
        "host.online": f"Host {hostname} came online",
        "host.stale": f"Host {hostname} became stale",
        "host.offline": f"Host {hostname} went offline",
        "host.recovered": f"Host {hostname} recovered",
        "host.first_seen": f"Host {hostname} seen for the first time",
        "agent.heartbeat": f"Heartbeat received from {hostname}",
        "metrics.batch": f"Metrics batch received from {hostname}",
    }
    summary = _summaries.get(event_type, f"{event_type} for {hostname}")
    await append_event(
        db,
        event_type=event_type,
        host_id=host_id,
        severity=severity,
        summary=summary,
        detail=detail,
        timestamp=timestamp,
    )
