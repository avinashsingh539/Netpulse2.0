"""Backend alert engine tests: Issue 1.5 corrections.

Tests cover:
1.  Missing rule-host-offline is inserted into an existing database.
2.  Default rule seeding is idempotent.
3.  Existing custom rule settings are preserved.
4.  Alert Rules API returns rule-host-offline.
5.  Agent heartbeat is fresh -> no offline alert.
6.  Agent heartbeat expires -> one critical offline alert.
7.  Multiple evaluator runs -> no duplicate alerts.
8.  Alert acknowledgement preserves the active outage.
9.  Agent recovery resolves the existing alert.
10. Telemetry missing and host offline are independent conditions.
"""

from __future__ import annotations

import asyncio
import os
import sys
import time

import aiosqlite
import pytest
import pytest_asyncio

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from server.db_v2 import initialize as init_db
from server.alert_engine import (
    AlertEngine,
    DEFAULT_RULES,
    HEARTBEAT_TIMEOUT_SECONDS,
    seed_default_rules,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def db_path(tmp_path):
    return str(tmp_path / "test_fix_alerts.db")


@pytest_asyncio.fixture
async def db(db_path):
    await init_db(db_path)
    async with aiosqlite.connect(db_path) as conn:
        conn.row_factory = aiosqlite.Row
        await conn.execute("PRAGMA journal_mode=WAL")
        await conn.execute("PRAGMA foreign_keys=ON")
        yield conn


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

async def _run_engine_once(db_path: str) -> None:
    engine = AlertEngine(db_path)
    await engine._evaluate_all()


async def _insert_host(conn, host_id="h-001", hostname="testhost",
                       last_seen=None, first_seen=None, status="online"):
    now_ms = int(time.time() * 1000)
    fs = first_seen if first_seen is not None else now_ms - 300_000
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


async def _get_active_alerts(conn, rule_id=None, host_id=None):
    wheres = ["status IN ('active','acknowledged')"]
    params: list = []
    if rule_id:
        wheres.append("rule_id=?")
        params.append(rule_id)
    if host_id:
        wheres.append("host_id=?")
        params.append(host_id)
    q = "SELECT * FROM alerts WHERE " + " AND ".join(wheres)
    cur = await conn.execute(q, params)
    return [dict(r) for r in await cur.fetchall()]


# ---------------------------------------------------------------------------
# 1. Missing rule-host-offline inserted into existing database
# ---------------------------------------------------------------------------

class TestMissingRuleInsertion:

    @pytest.mark.asyncio
    async def test_missing_rule_host_offline_is_inserted(self, db, db_path):
        """seed_default_rules inserts rule-host-offline when it is absent."""
        # Verify it's absent initially (fresh DB has no rules until seeded).
        cur = await db.execute(
            "SELECT id FROM alert_rules WHERE id='rule-host-offline'"
        )
        assert await cur.fetchone() is None, "Should be absent before seeding"

        await seed_default_rules(db)

        cur = await db.execute(
            "SELECT id, name, operator, severity, enabled, category "
            "FROM alert_rules WHERE id='rule-host-offline'"
        )
        row = await cur.fetchone()
        assert row is not None, "rule-host-offline must be present after seeding"
        assert row["operator"] == "heartbeat_missed"
        assert row["severity"] == "critical"
        assert row["enabled"] == 1
        assert row["category"] == "availability"

    @pytest.mark.asyncio
    async def test_missing_rule_inserted_into_existing_db_with_other_rules(self, db, db_path):
        """Pre-existing rules are preserved when new rules are added."""
        now_ms = int(time.time() * 1000)
        # Simulate a database that already has the original 9 metric rules but
        # NOT the new Phase 1.5 rules (the scenario that failed in production).
        for rule_id in [
            "rule-cpu-warning", "rule-cpu-critical",
            "rule-mem-warning", "rule-mem-critical",
            "rule-disk-warning", "rule-disk-critical",
            "rule-probe-latency", "rule-probe-loss", "rule-telemetry-missing",
        ]:
            await db.execute(
                "INSERT OR IGNORE INTO alert_rules "
                "(id, name, description, category, metric_id, operator, threshold, "
                "warn_threshold, duration_seconds, eval_window_seconds, severity, "
                "enabled, scope, scope_value, grace_period_seconds, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (rule_id, f"Test {rule_id}", None, "resource", "cpu.total", "gt",
                 80.0, None, 0, 300, "warning", 1, "all", None, 120, now_ms, now_ms),
            )
        await db.commit()

        # Now seed — the host-offline rule should be inserted without
        # touching the existing rules.
        await seed_default_rules(db)

        # Host-offline must now exist.
        cur = await db.execute(
            "SELECT id FROM alert_rules WHERE id='rule-host-offline'"
        )
        assert await cur.fetchone() is not None

        # Existing rules must be untouched.
        cur = await db.execute(
            "SELECT COUNT(*) FROM alert_rules WHERE id='rule-cpu-warning'"
        )
        assert (await cur.fetchone())[0] == 1


# ---------------------------------------------------------------------------
# 2. Idempotency
# ---------------------------------------------------------------------------

class TestSeedIdempotency:

    @pytest.mark.asyncio
    async def test_seed_twice_no_duplicates(self, db, db_path):
        """Running seed_default_rules twice produces exactly one of each rule."""
        await seed_default_rules(db)
        await seed_default_rules(db)

        cur = await db.execute(
            "SELECT COUNT(*) FROM alert_rules WHERE id='rule-host-offline'"
        )
        assert (await cur.fetchone())[0] == 1

    @pytest.mark.asyncio
    async def test_seed_ten_times_no_duplicates(self, db, db_path):
        """Repeated seeding never produces duplicate rules."""
        for _ in range(10):
            await seed_default_rules(db)

        cur = await db.execute("SELECT COUNT(*) FROM alert_rules")
        total = (await cur.fetchone())[0]
        assert total == len(DEFAULT_RULES), (
            f"Expected {len(DEFAULT_RULES)} rules, got {total}"
        )


# ---------------------------------------------------------------------------
# 3. Existing custom rule settings preserved
# ---------------------------------------------------------------------------

class TestExistingRulePreservation:

    @pytest.mark.asyncio
    async def test_custom_threshold_preserved(self, db, db_path):
        """User-configured threshold is not overwritten by seed."""
        await seed_default_rules(db)

        # Simulate user modifying CPU warning threshold.
        await db.execute(
            "UPDATE alert_rules SET threshold=75.0 WHERE id='rule-cpu-warning'"
        )
        await db.commit()

        # Re-seed should not reset the custom threshold.
        await seed_default_rules(db)

        cur = await db.execute(
            "SELECT threshold FROM alert_rules WHERE id='rule-cpu-warning'"
        )
        row = await cur.fetchone()
        assert row["threshold"] == 75.0, "Custom threshold must not be overwritten"

    @pytest.mark.asyncio
    async def test_user_disable_preserved(self, db, db_path):
        """User disabling a rule is preserved after re-seed."""
        await seed_default_rules(db)

        await db.execute(
            "UPDATE alert_rules SET enabled=0 WHERE id='rule-disk-warning'"
        )
        await db.commit()

        await seed_default_rules(db)

        cur = await db.execute(
            "SELECT enabled FROM alert_rules WHERE id='rule-disk-warning'"
        )
        row = await cur.fetchone()
        assert row["enabled"] == 0, "User-disabled rule must stay disabled"

    @pytest.mark.asyncio
    async def test_old_name_migrated_to_new_name(self, db, db_path):
        """Old rule name is updated to the canonical seed name."""
        now_ms = int(time.time() * 1000)
        # Insert the old "Agent offline" name.
        await db.execute(
            "INSERT OR IGNORE INTO alert_rules "
            "(id, name, description, category, metric_id, operator, threshold, "
            "warn_threshold, duration_seconds, eval_window_seconds, severity, "
            "enabled, scope, scope_value, grace_period_seconds, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                "rule-host-offline", "Agent offline", "Old description",
                "availability", None, "heartbeat_missed",
                0, None, 0, 135, "critical", 1, "all", None, 120, now_ms, now_ms,
            ),
        )
        await db.commit()

        await seed_default_rules(db)

        cur = await db.execute(
            "SELECT name FROM alert_rules WHERE id='rule-host-offline'"
        )
        row = await cur.fetchone()
        assert row["name"] == "Agent heartbeat lost \u2014 host unreachable"


# ---------------------------------------------------------------------------
# 4. Alert Rules API returns rule-host-offline (via DB query)
# ---------------------------------------------------------------------------

class TestAlertRulesQuery:

    @pytest.mark.asyncio
    async def test_alert_rules_query_includes_host_offline(self, db, db_path):
        """The query used by the /api/v2/alert-rules endpoint returns rule-host-offline."""
        await seed_default_rules(db)

        cur = await db.execute(
            "SELECT id, name, category, operator, severity, enabled "
            "FROM alert_rules ORDER BY id"
        )
        rules = {row["id"]: dict(row) for row in await cur.fetchall()}

        assert "rule-host-offline" in rules, (
            "rule-host-offline must be returned by the alert rules query"
        )
        rule = rules["rule-host-offline"]
        assert rule["operator"] == "heartbeat_missed"
        assert rule["severity"] == "critical"
        assert rule["category"] == "availability"
        assert rule["enabled"] == 1


# ---------------------------------------------------------------------------
# 5-6. Heartbeat fresh -> no alert; expired -> alert fires
# ---------------------------------------------------------------------------

class TestHeartbeatAlertBehaviour:

    @pytest.mark.asyncio
    async def test_fresh_heartbeat_no_offline_alert(self, db, db_path):
        """Host with a recent heartbeat must not trigger an offline alert."""
        await seed_default_rules(db)
        now_ms = int(time.time() * 1000)
        await _insert_host(db, last_seen=now_ms, first_seen=now_ms - 400_000)

        await _run_engine_once(db_path)

        alerts = await _get_active_alerts(db, rule_id="rule-host-offline")
        assert len(alerts) == 0

    @pytest.mark.asyncio
    async def test_expired_heartbeat_fires_one_critical_alert(self, db, db_path):
        """Host that missed heartbeat fires exactly one critical offline alert."""
        await seed_default_rules(db)
        stale_ms = int(time.time() * 1000) - (HEARTBEAT_TIMEOUT_SECONDS + 60) * 1000
        await _insert_host(db, last_seen=stale_ms, first_seen=stale_ms - 400_000)

        await _run_engine_once(db_path)

        alerts = await _get_active_alerts(db, rule_id="rule-host-offline")
        assert len(alerts) == 1
        assert alerts[0]["severity"] == "critical"
        assert alerts[0]["status"] == "active"


# ---------------------------------------------------------------------------
# 7. No duplicate alerts on multiple evaluator runs
# ---------------------------------------------------------------------------

class TestNoDuplicateAlerts:

    @pytest.mark.asyncio
    async def test_multiple_cycles_single_alert(self, db, db_path):
        """Five evaluation cycles on a stale host produce exactly one alert record."""
        await seed_default_rules(db)
        stale_ms = int(time.time() * 1000) - (HEARTBEAT_TIMEOUT_SECONDS + 120) * 1000
        await _insert_host(db, last_seen=stale_ms, first_seen=stale_ms - 400_000)

        for _ in range(5):
            await _run_engine_once(db_path)

        cur = await db.execute(
            "SELECT COUNT(*) FROM alerts WHERE rule_id='rule-host-offline'"
        )
        count = (await cur.fetchone())[0]
        assert count == 1, f"Expected 1 alert, got {count}"


# ---------------------------------------------------------------------------
# 8. Acknowledgement preserves the active outage
# ---------------------------------------------------------------------------

class TestAcknowledgementPreservesOutage:

    @pytest.mark.asyncio
    async def test_acknowledged_alert_survives_re_evaluation(self, db, db_path):
        """Acknowledging an alert does not remove it; condition is still met."""
        await seed_default_rules(db)
        stale_ms = int(time.time() * 1000) - (HEARTBEAT_TIMEOUT_SECONDS + 60) * 1000
        await _insert_host(db, last_seen=stale_ms, first_seen=stale_ms - 400_000)
        await _run_engine_once(db_path)

        alerts = await _get_active_alerts(db, rule_id="rule-host-offline")
        assert len(alerts) == 1
        alert_id = alerts[0]["id"]

        now_ms = int(time.time() * 1000)
        await db.execute(
            "UPDATE alerts SET status='acknowledged', acknowledged_at=? WHERE id=?",
            (now_ms, alert_id),
        )
        await db.commit()

        # Re-evaluate — host is still offline.
        await _run_engine_once(db_path)

        cur = await db.execute("SELECT status FROM alerts WHERE id=?", (alert_id,))
        row = await cur.fetchone()
        assert row is not None
        assert row["status"] == "acknowledged", (
            f"Acknowledged alert status must not change to {row['status']}"
        )


# ---------------------------------------------------------------------------
# 9. Agent recovery resolves the existing alert
# ---------------------------------------------------------------------------

class TestRecoveryResolvesAlert:

    @pytest.mark.asyncio
    async def test_recovery_resolves_offline_alert(self, db, db_path):
        """Host recovery automatically resolves the offline alert."""
        await seed_default_rules(db)
        stale_ms = int(time.time() * 1000) - (HEARTBEAT_TIMEOUT_SECONDS + 60) * 1000
        await _insert_host(db, last_seen=stale_ms, first_seen=stale_ms - 400_000)
        await _run_engine_once(db_path)

        alerts = await _get_active_alerts(db, rule_id="rule-host-offline")
        assert len(alerts) == 1

        # Host recovers.
        now_ms = int(time.time() * 1000)
        await db.execute(
            "UPDATE hosts SET last_seen=? WHERE host_id=?", (now_ms, "h-001")
        )
        await db.commit()
        await _run_engine_once(db_path)

        alerts_after = await _get_active_alerts(db, rule_id="rule-host-offline")
        assert len(alerts_after) == 0, "Alert must be resolved after recovery"

        cur = await db.execute(
            "SELECT status FROM alerts WHERE rule_id='rule-host-offline'"
        )
        row = await cur.fetchone()
        assert row["status"] == "resolved"


# ---------------------------------------------------------------------------
# 10. Telemetry missing and host offline are independent
# ---------------------------------------------------------------------------

class TestIndependentConditions:

    @pytest.mark.asyncio
    async def test_telemetry_missing_and_offline_fire_independently(self, db, db_path):
        """Offline and telemetry-missing alerts are separate and coexist."""
        await seed_default_rules(db)
        stale_ms = int(time.time() * 1000) - (HEARTBEAT_TIMEOUT_SECONDS + 60) * 1000
        await _insert_host(db, last_seen=stale_ms, first_seen=stale_ms - 400_000)

        await _run_engine_once(db_path)

        offline_alerts = await _get_active_alerts(db, rule_id="rule-host-offline")
        missing_alerts = await _get_active_alerts(db, rule_id="rule-telemetry-missing")

        assert len(offline_alerts) == 1, "Offline alert must fire"
        assert len(missing_alerts) == 1, "Telemetry-missing alert must also fire"

        # Confirm they are separate alert instances.
        assert offline_alerts[0]["id"] != missing_alerts[0]["id"]
        assert offline_alerts[0]["severity"] == "critical"
        assert missing_alerts[0]["severity"] == "warning"

    @pytest.mark.asyncio
    async def test_online_host_with_missing_metrics_fires_only_telemetry_rule(
        self, db, db_path
    ):
        """Online host (recent heartbeat) with no metrics fires only telemetry-missing."""
        await seed_default_rules(db)
        now_ms = int(time.time() * 1000)
        # Host is online (recent heartbeat) but has no metrics.
        await _insert_host(db, last_seen=now_ms, first_seen=now_ms - 400_000)

        await _run_engine_once(db_path)

        offline_alerts = await _get_active_alerts(db, rule_id="rule-host-offline")
        missing_alerts = await _get_active_alerts(db, rule_id="rule-telemetry-missing")

        assert len(offline_alerts) == 0, (
            "Online host must not fire offline alert"
        )
        assert len(missing_alerts) == 1, (
            "Online host with no metrics must fire telemetry-missing"
        )
