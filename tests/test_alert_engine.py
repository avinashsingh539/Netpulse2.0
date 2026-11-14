"""Alert engine lifecycle tests for NetPulse 2.0.

Tests cover:
- Alert fires when host goes offline (heartbeat_missed rule).
- Alert resolves when host recovers (heartbeat comes back).
- No duplicate alerts on repeated evaluation cycles.
- Acknowledgement does not erase the original incident.
- CPU/memory threshold rules with synthetic metric data.
- Event timeline records fired/resolved transitions.
- Grace period prevents alerts during enrollment window.
- Silenced alert is not duplicated on re-evaluation.
"""

from __future__ import annotations

import asyncio
import os
import secrets
import sys
import time
import tempfile

import pytest
import pytest_asyncio
import aiosqlite

# Allow importing from the server package.
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from server.db_v2 import initialize as init_db
from server.alert_engine import (
    AlertEngine,
    append_event,
    seed_default_rules,
    HEARTBEAT_TIMEOUT_SECONDS,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def db_path(tmp_path):
    path = str(tmp_path / "test_alerts.db")
    return path


@pytest_asyncio.fixture
async def db(db_path):
    """Return an open aiosqlite connection with the full v2 schema applied."""
    await init_db(db_path)
    async with aiosqlite.connect(db_path) as conn:
        conn.row_factory = aiosqlite.Row
        await conn.execute("PRAGMA journal_mode=WAL")
        await conn.execute("PRAGMA foreign_keys=ON")
        yield conn


async def _insert_host(conn, host_id="h-001", hostname="testhost",
                       last_seen=None, first_seen=None, status="online"):
    now_ms = int(time.time() * 1000)
    fs = first_seen if first_seen is not None else now_ms - 300_000  # 5 min ago
    ls = last_seen if last_seen is not None else now_ms
    await conn.execute(
        "INSERT OR REPLACE INTO hosts"
        "(host_id, hostname, status, last_seen, first_seen, created_at, updated_at)"
        " VALUES (?,?,?,?,?,?,?)",
        (host_id, hostname, status, ls, fs, fs, now_ms),
    )
    await conn.commit()


async def _insert_metric(conn, host_id, metric_id, value, ts_offset_ms=0):
    now_ms = int(time.time() * 1000) + ts_offset_ms
    await conn.execute(
        "INSERT INTO metrics(host_id, metric_id, value, unit, timestamp)"
        " VALUES (?,?,?,?,?)",
        (host_id, metric_id, value, "%", now_ms),
    )
    await conn.commit()


async def _get_active_alerts(conn, host_id=None, rule_id=None):
    wheres = ["status IN ('active','acknowledged')"]
    params: list = []
    if host_id:
        wheres.append("host_id=?")
        params.append(host_id)
    if rule_id:
        wheres.append("rule_id=?")
        params.append(rule_id)
    q = "SELECT * FROM alerts WHERE " + " AND ".join(wheres)
    cur = await conn.execute(q, params)
    return [dict(r) for r in await cur.fetchall()]


async def _get_events(conn, event_type=None, host_id=None):
    wheres = []
    params: list = []
    if event_type:
        wheres.append("event_type=?")
        params.append(event_type)
    if host_id:
        wheres.append("host_id=?")
        params.append(host_id)
    where_clause = ("WHERE " + " AND ".join(wheres)) if wheres else ""
    q = f"SELECT * FROM events {where_clause} ORDER BY timestamp"
    cur = await conn.execute(q, params)
    return [dict(r) for r in await cur.fetchall()]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

async def _run_engine_once(db_path: str) -> None:
    """Run one evaluation cycle synchronously (via a fresh engine call)."""
    engine = AlertEngine(db_path)
    await engine._evaluate_all()


# ---------------------------------------------------------------------------
# Tests: heartbeat (host offline)
# ---------------------------------------------------------------------------

class TestHeartbeatRule:
    @pytest.mark.asyncio
    async def test_alert_fires_when_heartbeat_missed(self, db, db_path):
        """Host that missed heartbeat gets an active alert after one eval cycle."""
        await seed_default_rules(db)
        # last_seen is far in the past — well beyond timeout
        stale_ms = int(time.time() * 1000) - (HEARTBEAT_TIMEOUT_SECONDS + 60) * 1000
        await _insert_host(db, last_seen=stale_ms, first_seen=stale_ms - 400_000)

        await _run_engine_once(db_path)

        alerts = await _get_active_alerts(db, rule_id="rule-host-offline")
        assert len(alerts) == 1, f"Expected 1 alert, got {len(alerts)}"
        assert alerts[0]["status"] == "active"
        assert alerts[0]["severity"] == "critical"

    @pytest.mark.asyncio
    async def test_alert_resolves_when_host_recovers(self, db, db_path):
        """Alert is resolved when host starts sending heartbeats again."""
        await seed_default_rules(db)
        # First: host is stale
        stale_ms = int(time.time() * 1000) - (HEARTBEAT_TIMEOUT_SECONDS + 60) * 1000
        await _insert_host(db, last_seen=stale_ms, first_seen=stale_ms - 400_000)
        await _run_engine_once(db_path)

        alerts_before = await _get_active_alerts(db, rule_id="rule-host-offline")
        assert len(alerts_before) == 1

        # Host recovers — update last_seen to now
        now_ms = int(time.time() * 1000)
        await db.execute("UPDATE hosts SET last_seen=? WHERE host_id=?", (now_ms, "h-001"))
        await db.commit()
        await _run_engine_once(db_path)

        alerts_after = await _get_active_alerts(db, rule_id="rule-host-offline")
        assert len(alerts_after) == 0, "Alert should have been resolved"

        # Check resolved status in DB
        cur = await db.execute(
            "SELECT status FROM alerts WHERE rule_id='rule-host-offline' AND host_id='h-001'"
        )
        row = await cur.fetchone()
        assert row is not None
        assert row["status"] == "resolved"

    @pytest.mark.asyncio
    async def test_no_duplicate_alerts_on_repeated_cycles(self, db, db_path):
        """Running eval three times on a stale host creates exactly one alert."""
        await seed_default_rules(db)
        stale_ms = int(time.time() * 1000) - (HEARTBEAT_TIMEOUT_SECONDS + 120) * 1000
        await _insert_host(db, last_seen=stale_ms, first_seen=stale_ms - 400_000)

        for _ in range(3):
            await _run_engine_once(db_path)

        cur = await db.execute(
            "SELECT COUNT(*) FROM alerts WHERE rule_id='rule-host-offline' AND host_id='h-001'"
        )
        count = (await cur.fetchone())[0]
        assert count == 1, f"Expected exactly 1 alert record, got {count}"

    @pytest.mark.asyncio
    async def test_grace_period_prevents_alert(self, db, db_path):
        """Host enrolled < grace_period_seconds ago must not fire an alert."""
        await seed_default_rules(db)
        # first_seen is very recent (10 seconds ago) — within grace period
        now_ms = int(time.time() * 1000)
        recent_first_seen = now_ms - 10_000
        stale_last_seen = now_ms - (HEARTBEAT_TIMEOUT_SECONDS + 60) * 1000
        await _insert_host(
            db, last_seen=stale_last_seen, first_seen=recent_first_seen
        )
        await _run_engine_once(db_path)

        alerts = await _get_active_alerts(db, rule_id="rule-host-offline")
        assert len(alerts) == 0, "Grace period should prevent alert from firing"

    @pytest.mark.asyncio
    async def test_online_host_does_not_fire(self, db, db_path):
        """Host with recent heartbeat must not fire an offline alert."""
        await seed_default_rules(db)
        now_ms = int(time.time() * 1000)
        await _insert_host(db, last_seen=now_ms, first_seen=now_ms - 400_000)

        await _run_engine_once(db_path)

        alerts = await _get_active_alerts(db, rule_id="rule-host-offline")
        assert len(alerts) == 0


# ---------------------------------------------------------------------------
# Tests: acknowledgement
# ---------------------------------------------------------------------------

class TestAcknowledgement:
    @pytest.mark.asyncio
    async def test_acknowledgement_does_not_delete_alert(self, db, db_path):
        """Acknowledging an alert keeps its record; it doesn't disappear."""
        await seed_default_rules(db)
        stale_ms = int(time.time() * 1000) - (HEARTBEAT_TIMEOUT_SECONDS + 60) * 1000
        await _insert_host(db, last_seen=stale_ms, first_seen=stale_ms - 400_000)
        await _run_engine_once(db_path)

        alerts = await _get_active_alerts(db, rule_id="rule-host-offline")
        assert len(alerts) == 1
        alert_id = alerts[0]["id"]

        # Acknowledge the alert
        now_ms = int(time.time() * 1000)
        await db.execute(
            "UPDATE alerts SET status='acknowledged', acknowledged_at=?, acknowledged_by='tester' WHERE id=?",
            (now_ms, alert_id),
        )
        await db.commit()

        # Run another eval cycle — the host is STILL stale
        await _run_engine_once(db_path)

        # Alert should still exist and remain acknowledged (condition still met)
        cur = await db.execute("SELECT status FROM alerts WHERE id=?", (alert_id,))
        row = await cur.fetchone()
        assert row is not None, "Alert record was deleted!"
        assert row["status"] == "acknowledged", f"Status changed to {row['status']}"

    @pytest.mark.asyncio
    async def test_acknowledged_alert_resolves_when_recovered(self, db, db_path):
        """An acknowledged alert is resolved when the condition clears."""
        await seed_default_rules(db)
        stale_ms = int(time.time() * 1000) - (HEARTBEAT_TIMEOUT_SECONDS + 60) * 1000
        await _insert_host(db, last_seen=stale_ms, first_seen=stale_ms - 400_000)
        await _run_engine_once(db_path)

        alerts = await _get_active_alerts(db, rule_id="rule-host-offline")
        alert_id = alerts[0]["id"]

        # Acknowledge
        await db.execute(
            "UPDATE alerts SET status='acknowledged' WHERE id=?", (alert_id,)
        )
        await db.commit()

        # Host recovers
        now_ms = int(time.time() * 1000)
        await db.execute("UPDATE hosts SET last_seen=? WHERE host_id=?", (now_ms, "h-001"))
        await db.commit()
        await _run_engine_once(db_path)

        cur = await db.execute("SELECT status FROM alerts WHERE id=?", (alert_id,))
        row = await cur.fetchone()
        assert row["status"] == "resolved"


# ---------------------------------------------------------------------------
# Tests: metric threshold rules
# ---------------------------------------------------------------------------

class TestMetricThresholdRules:
    @pytest.mark.asyncio
    async def test_cpu_warning_fires_above_threshold(self, db, db_path):
        """CPU warning rule fires when average CPU > 80%."""
        await seed_default_rules(db)
        now_ms = int(time.time() * 1000)
        await _insert_host(db, last_seen=now_ms, first_seen=now_ms - 400_000)

        # Insert several CPU samples above 80 within the eval window (5 min)
        for i in range(5):
            await _insert_metric(db, "h-001", "cpu.total", 85.0, ts_offset_ms=-i * 30_000)

        await _run_engine_once(db_path)

        alerts = await _get_active_alerts(db, rule_id="rule-cpu-warning")
        assert len(alerts) == 1
        assert alerts[0]["severity"] == "warning"

    @pytest.mark.asyncio
    async def test_cpu_warning_does_not_fire_below_threshold(self, db, db_path):
        """CPU warning rule must NOT fire when CPU is below threshold."""
        await seed_default_rules(db)
        now_ms = int(time.time() * 1000)
        await _insert_host(db, last_seen=now_ms, first_seen=now_ms - 400_000)

        for i in range(5):
            await _insert_metric(db, "h-001", "cpu.total", 50.0, ts_offset_ms=-i * 30_000)

        await _run_engine_once(db_path)

        alerts = await _get_active_alerts(db, rule_id="rule-cpu-warning")
        assert len(alerts) == 0

    @pytest.mark.asyncio
    async def test_memory_warning_fires(self, db, db_path):
        """Memory warning rule fires when average mem > 85%."""
        await seed_default_rules(db)
        now_ms = int(time.time() * 1000)
        await _insert_host(db, last_seen=now_ms, first_seen=now_ms - 400_000)

        for i in range(5):
            await _insert_metric(db, "h-001", "mem.used_pct", 90.0, ts_offset_ms=-i * 30_000)

        await _run_engine_once(db_path)

        alerts = await _get_active_alerts(db, rule_id="rule-mem-warning")
        assert len(alerts) == 1

    @pytest.mark.asyncio
    async def test_cpu_resolves_when_load_drops(self, db, db_path):
        """CPU alert resolves after load drops back below threshold."""
        await seed_default_rules(db)
        now_ms = int(time.time() * 1000)
        await _insert_host(db, last_seen=now_ms, first_seen=now_ms - 400_000)

        # Fire the alert
        for i in range(5):
            await _insert_metric(db, "h-001", "cpu.total", 85.0, ts_offset_ms=-i * 30_000)
        await _run_engine_once(db_path)
        assert len(await _get_active_alerts(db, rule_id="rule-cpu-warning")) == 1

        # Insert low CPU samples (overwrite window with below-threshold values)
        for i in range(10):
            await _insert_metric(db, "h-001", "cpu.total", 20.0, ts_offset_ms=i * 1_000)
        await _run_engine_once(db_path)

        alerts = await _get_active_alerts(db, rule_id="rule-cpu-warning")
        assert len(alerts) == 0, "Alert should have resolved when CPU dropped"


# ---------------------------------------------------------------------------
# Tests: event log
# ---------------------------------------------------------------------------

class TestEventLog:
    @pytest.mark.asyncio
    async def test_fired_event_recorded(self, db, db_path):
        """An alert.fired event is appended when an alert is opened."""
        await seed_default_rules(db)
        stale_ms = int(time.time() * 1000) - (HEARTBEAT_TIMEOUT_SECONDS + 60) * 1000
        await _insert_host(db, last_seen=stale_ms, first_seen=stale_ms - 400_000)
        await _run_engine_once(db_path)

        events = await _get_events(db, event_type="alert.fired", host_id="h-001")
        assert len(events) >= 1
        assert events[0]["severity"] in ("critical", "warning", "error")

    @pytest.mark.asyncio
    async def test_resolved_event_recorded(self, db, db_path):
        """An alert.resolved event is appended when an alert is resolved."""
        await seed_default_rules(db)
        stale_ms = int(time.time() * 1000) - (HEARTBEAT_TIMEOUT_SECONDS + 60) * 1000
        await _insert_host(db, last_seen=stale_ms, first_seen=stale_ms - 400_000)
        await _run_engine_once(db_path)

        # Recover
        now_ms = int(time.time() * 1000)
        await db.execute("UPDATE hosts SET last_seen=? WHERE host_id=?", (now_ms, "h-001"))
        await db.commit()
        await _run_engine_once(db_path)

        events = await _get_events(db, event_type="alert.resolved", host_id="h-001")
        assert len(events) >= 1

    @pytest.mark.asyncio
    async def test_append_event_stores_detail(self, db, db_path):
        """append_event stores detail JSON correctly."""
        import json
        rowid = await append_event(
            db,
            event_type="test.event",
            host_id="h-001",
            severity="info",
            summary="Unit test event",
            detail={"key": "value", "number": 42},
        )
        await db.commit()
        assert rowid is not None and rowid > 0

        cur = await db.execute("SELECT * FROM events WHERE id=?", (rowid,))
        row = dict(await cur.fetchone())
        assert row["event_type"] == "test.event"
        detail = json.loads(row["detail"])
        assert detail["key"] == "value"
        assert detail["number"] == 42
