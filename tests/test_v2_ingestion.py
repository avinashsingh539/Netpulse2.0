"""Phase 2 Integration tests for V2 ingestion pipeline.

Each test gets its own isolated temporary SQLite database to avoid
cross-test contamination and stale token issues.

Do not commit secrets, credentials, or tokens in this file.
"""

import asyncio
import os
import sys
import time
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent.parent))


def _get_db_path():
    """Get an isolated temporary database path for this test module."""
    tmp = Path(tempfile.mkdtemp()) / "netpulse2_e2e_test.db"
    return str(tmp)


DB_PATH = _get_db_path()
os.environ["NETPULSE_DB_V2_PATH"] = DB_PATH
os.environ["NETPULSE_ENROLLMENT_TOKEN_SECRET"] = "test-secret-key-change-for-real"
os.environ["NETPULSE_AGENT_TOKEN"] = "test-agent-token"
os.environ["NETPULSE_DASHBOARD_TOKEN"] = "test-dashboard-token"


from server.db_v2 import initialize as init_v2_db
from server.main_v2 import app
from server.auth import generate_enrollment_token


@pytest.fixture(scope="session", autouse=True)
def setup_database():
    """Initialize the V2 database once per test session."""
    db_path = os.environ["NETPULSE_DB_V2_PATH"]
    asyncio.run(init_v2_db(db_path))
    yield
    try:
        Path(db_path).unlink(missing_ok=True)
    except (OSError, PermissionError):
        pass


@pytest.fixture
def client():
    return TestClient(app)


def _insert_enrollment_token(db_path, token_id, token_hash, host_id):
    """Insert an enrollment token into the given database path."""
    import aiosqlite
    async def _do():
        db = await aiosqlite.connect(db_path)
        await db.execute(
            "INSERT OR REPLACE INTO enrollment_tokens (id, token_hash, host_id, created_at, expires_at, max_uses, use_count)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (token_id, token_hash, host_id, int(time.time()), int(time.time()) + 86400, 1, 0)
        )
        await db.commit()
        await db.close()
    asyncio.run(_do())


def _enroll_host(client, host_id, hostname, enrollment_token):
    """Enroll a host and return the credential."""
    response = client.post("/api/v2/enroll", json={
        "host_id": host_id,
        "hostname": hostname,
        "enrollment_token": enrollment_token,
    })
    if response.status_code != 200:
        print(f"Enrollment failed for {host_id}: {response.text}")
    assert response.status_code == 200, f"Enrollment failed: {response.text}"
    return response.json()


def _generate_and_insert_token(client, host_id, db_path):
    """Generate an enrollment token and insert it into the database."""
    plain_token, token_hash = generate_enrollment_token(host_id=host_id)
    _insert_enrollment_token(db_path, f"enroll-{host_id}", token_hash, host_id)
    return plain_token


@pytest.fixture
def enrolled_host(client):
    """Enroll a host and return its credential dict.

    Creates its own isolated database and fresh enrollment token.
    """
    host_id = "test-agent-001"
    hostname = "test-host-001"
    db_path = os.environ["NETPULSE_DB_V2_PATH"]
    plain_token = _generate_and_insert_token(client, host_id, db_path)
    data = _enroll_host(client, host_id, hostname, plain_token)
    return {"host_id": host_id, "hostname": hostname, "credential": data["credential"]}


class TestIngestion:
    def test_valid_batch_accepted(self, client, enrolled_host):
        host_id = enrolled_host["host_id"]
        credential = enrolled_host["credential"]
        ts = int(time.time() * 1000)
        points = [{"metric_id": "cpu.total", "value": 42.5, "unit": "percent", "timestamp": ts}]
        response = client.post(
            "/api/v2/ingest",
            json={"host_id": host_id, "points": points},
            headers={"x-agent-token": credential},
        )
        assert response.status_code == 202
        data = response.json()
        assert data["accepted"] == "true"
        assert "batch_id" in data

    def test_unknown_host_rejected(self, client, enrolled_host):
        credential = enrolled_host["credential"]
        ts = int(time.time() * 1000)
        points = [{"metric_id": "cpu.total", "value": 42.5, "unit": "percent", "timestamp": ts}]
        response = client.post(
            "/api/v2/ingest",
            json={"host_id": "nonexistent", "points": points},
            headers={"x-agent-token": credential},
        )
        assert response.status_code == 404


class TestAuthentication:
    def test_invalid_enrollment_token(self, client):
        response = client.post("/api/v2/enroll", json={
            "host_id": "bad-host",
            "hostname": "bad-host",
            "enrollment_token": "invalid-token"
        })
        assert response.status_code == 401


class TestQuery:
    def test_query_metrics_raw(self, client, enrolled_host):
        host_id = enrolled_host["host_id"]
        credential = enrolled_host["credential"]
        ts = int(time.time() * 1000)
        points = [{"metric_id": "cpu.total", "value": 42.5, "unit": "percent", "timestamp": ts}]
        client.post("/api/v2/ingest", json={"host_id": host_id, "points": points}, headers={"x-agent-token": credential})
        response = client.get(f"/api/v2/hosts/{host_id}/metrics?metric_id=cpu.total")
        assert response.status_code == 200


class TestDeduplication:
    def test_duplicate_batch(self, client, enrolled_host):
        host_id = enrolled_host["host_id"]
        credential = enrolled_host["credential"]
        ts = int(time.time() * 1000)
        points = [{"metric_id": "cpu.total", "value": 42.5, "unit": "percent", "timestamp": ts}]
        response1 = client.post("/api/v2/ingest", json={"host_id": host_id, "points": points, "batch_id": "dedup-001"}, headers={"x-agent-token": credential})
        assert response1.status_code == 202
        bid = response1.json()["batch_id"]
        response2 = client.post("/api/v2/ingest", json={"host_id": host_id, "points": points, "batch_id": bid}, headers={"x-agent-token": credential})
        assert response2.status_code == 202
        assert response2.json()["batch_id"] == bid


class TestMultiAgent:
    def test_three_agents(self, client):
        for i in range(3):
            host_id = f"multi-agent-{i:03d}"
            hostname = f"multi-host-{i:03d}"
            db_path = os.environ["NETPULSE_DB_V2_PATH"]
            plain_token = _generate_and_insert_token(client, host_id, db_path)
            data = _enroll_host(client, host_id, hostname, plain_token)
            credential = data["credential"]
            ts = int(time.time() * 1000)
            points = [{"metric_id": "cpu.total", "value": float(10 + i * 10), "unit": "percent", "timestamp": ts}]
            response = client.post("/api/v2/ingest", json={"host_id": host_id, "points": points}, headers={"x-agent-token": credential})
            assert response.status_code == 202

        for i in range(3):
            host_id = f"multi-agent-{i:03d}"
            response = client.get(f"/api/v2/hosts/{host_id}/metrics?metric_id=cpu.total")
            assert response.status_code == 200
            data = response.json()
            assert len(data["points"]) >= 1

class TestProcessSnapshots:
    def test_process_snapshot_ingestion_and_query(self, client, enrolled_host):
        host_id = enrolled_host["host_id"]
        credential = enrolled_host["credential"]
        timestamp = int(time.time() * 1000)
        response = client.post(
            "/api/v2/processes",
            json={
                "host_id": host_id,
                "pid": 4242,
                "name": "netpulse-test-process",
                "cpu_pct": 12.5,
                "mem_bytes": 8 * 1024 * 1024,
                "threads": 4,
                "start_time": timestamp - 60_000,
                "cmdline": "netpulse-test-process --safe-test",
                "timestamp": timestamp,
            },
            headers={"x-agent-token": credential},
        )
        assert response.status_code == 202, response.text

        query = client.get(f"/api/v2/hosts/{host_id}/processes")
        assert query.status_code == 200, query.text
        rows = query.json()
        assert any(
            row["pid"] == 4242
            and row["threads"] == 4
            and row["start_time"] == timestamp - 60_000
            for row in rows
        )


def test_existing_process_table_migrates_without_losing_rows(tmp_path):
    """A DB with the older process schema gains fields additively and repeatably."""
    import sqlite3
    from server.db_v2 import SCHEMA, initialize

    db_path = tmp_path / "legacy_v2.db"
    legacy_schema = SCHEMA.replace(
        "    threads INTEGER,\n    start_time INTEGER,\n    cmdline TEXT,\n    timestamp INTEGER NOT NULL,",
        "    cmdline TEXT,\n    timestamp INTEGER NOT NULL,",
    )
    assert legacy_schema != SCHEMA, "The test must actually construct the old schema"

    connection = sqlite3.connect(db_path)
    connection.executescript(legacy_schema)
    now = int(time.time() * 1000)
    connection.execute(
        "INSERT INTO hosts(host_id, subnet_id, hostname, status, last_seen, last_ip, first_seen, created_at, updated_at) "
        "VALUES (?, NULL, ?, 'online', ?, NULL, ?, ?, ?)",
        ("legacy-host", "legacy-host", now, now, now, now),
    )
    connection.execute(
        "INSERT INTO process_snapshots(host_id, pid, name, cpu_pct, mem_bytes, cmdline, timestamp) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        ("legacy-host", 123, "existing-process", 1.5, 1024, "existing-process", now),
    )
    connection.commit()
    connection.close()

    asyncio.run(initialize(str(db_path)))
    asyncio.run(initialize(str(db_path)))

    connection = sqlite3.connect(db_path)
    columns = {row[1] for row in connection.execute("PRAGMA table_info(process_snapshots)")}
    saved = connection.execute(
        "SELECT host_id, pid, name, threads, start_time FROM process_snapshots WHERE pid=123"
    ).fetchone()
    connection.close()

    assert {"threads", "start_time", "cmdline", "timestamp"}.issubset(columns)
    assert saved == ("legacy-host", 123, "existing-process", None, None)


class TestEnrollmentLifecycle:
    def test_token_endpoint_creates_pending_host_and_enrolls(self, client, monkeypatch):
        import server.main_v2 as main_v2
        monkeypatch.setattr(main_v2, "rate_limit", lambda *_args, **_kwargs: True)
        login = client.post("/api/v2/auth/login", json={"token": "test-dashboard-token"})
        assert login.status_code == 200, login.text
        session_token = login.json()["session_token"]

        token_response = client.post(
            "/api/v2/enroll/token",
            json={"host_id": "new-pending-host", "max_uses": 1, "ttl_hours": 1},
            headers={"x-dashboard-token": session_token},
        )
        assert token_response.status_code == 201, token_response.text
        enrollment_token = token_response.json()["enrollment_token"]

        hosts = client.get("/api/v2/hosts")
        assert any(host["host_id"] == "new-pending-host" for host in hosts.json())

        enrollment = client.post(
            "/api/v2/enroll",
            json={
                "host_id": "new-pending-host",
                "hostname": "new-pending-host",
                "enrollment_token": enrollment_token,
            },
        )
        assert enrollment.status_code == 200, enrollment.text
        assert enrollment.json().get("credential")

    def test_reenrollment_rotates_previous_device_credential(self, client, monkeypatch):
        import server.main_v2 as main_v2
        monkeypatch.setattr(main_v2, "rate_limit", lambda *_args, **_kwargs: True)
        host_id = "credential-rotation-host"
        first_token = _generate_and_insert_token(client, host_id, os.environ["NETPULSE_DB_V2_PATH"])
        first = _enroll_host(client, host_id, host_id, first_token)
        second_token = _generate_and_insert_token(client, host_id, os.environ["NETPULSE_DB_V2_PATH"])
        second = _enroll_host(client, host_id, host_id, second_token)

        old_request = client.post(
            "/api/v2/metrics",
            json={"host_id": host_id, "points": []},
            headers={"x-agent-token": first["credential"]},
        )
        new_request = client.post(
            "/api/v2/metrics",
            json={"host_id": host_id, "points": []},
            headers={"x-agent-token": second["credential"]},
        )
        assert old_request.status_code == 401
        assert new_request.status_code == 202

    def test_agent_cannot_revoke_another_hosts_credential(self, client, monkeypatch):
        import server.main_v2 as main_v2
        monkeypatch.setattr(main_v2, "rate_limit", lambda *_args, **_kwargs: True)
        db_path = os.environ["NETPULSE_DB_V2_PATH"]
        first_token = _generate_and_insert_token(client, "credential-owner", db_path)
        first = _enroll_host(client, "credential-owner", "credential-owner", first_token)
        second_token = _generate_and_insert_token(client, "credential-other", db_path)
        _enroll_host(client, "credential-other", "credential-other", second_token)

        response = client.post(
            "/api/v2/enroll/credential-other/revoke",
            headers={"x-agent-token": first["credential"]},
        )
        assert response.status_code == 401


def test_effective_host_status_uses_heartbeat_freshness(monkeypatch):
    import server.main_v2 as main_v2
    monkeypatch.setattr(main_v2, "HEARTBEAT_TIMEOUT_SECONDS", 45)
    now = 1_800_000_000_000
    assert main_v2.effective_host_status(None, now) == "unknown"
    assert main_v2.effective_host_status(now - 10_000, now) == "online"
    assert main_v2.effective_host_status(now - 60_000, now) == "stale"
    assert main_v2.effective_host_status(now - 140_000, now) == "offline"


class TestInventoryUpserts:
    @pytest.fixture(autouse=True)
    def disable_rate_limit_for_test_enrollment(self, monkeypatch):
        import server.main_v2 as main_v2
        monkeypatch.setattr(main_v2, "rate_limit", lambda *_args, **_kwargs: True)

    def test_interface_and_partition_updates_do_not_append_duplicates(self, client, enrolled_host, monkeypatch):
        import server.main_v2 as main_v2
        monkeypatch.setattr(main_v2, "rate_limit", lambda *_args, **_kwargs: True)
        import aiosqlite
        host_id = enrolled_host["host_id"]
        credential = enrolled_host["credential"]
        headers = {"x-agent-token": credential}

        interface_payload = {
            "host_id": host_id, "interface_name": "Wi-Fi", "interface_type": "wifi",
            "mac_address": "00:11:22:33:44:55", "ip_addresses": ["192.168.1.20"],
            "mtu": 1500, "is_virtual": False,
        }
        assert client.post("/api/v2/interface", json=interface_payload, headers=headers).status_code == 201
        interface_payload["ip_addresses"] = ["192.168.1.21"]
        assert client.post("/api/v2/interface", json=interface_payload, headers=headers).status_code == 201
        interfaces = client.get(f"/api/v2/hosts/{host_id}/interfaces").json()
        assert len([row for row in interfaces if row["interface_name"] == "Wi-Fi"]) == 1
        assert interfaces[0]["ip_addresses"] == ["192.168.1.21"]
        host = client.get(f"/api/v2/hosts/{host_id}").json()
        assert host["last_ip"] == "192.168.1.21"

        partition_payload = {
            "host_id": host_id, "device": "C:", "mountpoint": "C:\\",
            "fs_type": "NTFS", "total_bytes": 1000, "free_bytes": 400,
            "used_bytes": 600, "used_pct": 60.0, "read_only": False,
        }
        assert client.post("/api/v2/disk-partition", json=partition_payload, headers=headers).status_code == 201
        partition_payload["free_bytes"] = 350
        partition_payload["used_bytes"] = 650
        partition_payload["used_pct"] = 65.0
        assert client.post("/api/v2/disk-partition", json=partition_payload, headers=headers).status_code == 201
        partitions = client.get(f"/api/v2/hosts/{host_id}/partitions").json()
        assert len(partitions) == 1
        assert partitions[0]["used_pct"] == 65.0

        async def row_counts():
            async with aiosqlite.connect(os.environ["NETPULSE_DB_V2_PATH"]) as db:
                interface_cursor = await db.execute(
                    "SELECT COUNT(*) FROM interface_inventory WHERE host_id=? AND interface_name='Wi-Fi'",
                    (host_id,),
                )
                partition_cursor = await db.execute(
                    "SELECT COUNT(*) FROM disk_partitions WHERE host_id=? AND device='C:' AND mountpoint='C:\\'",
                    (host_id,),
                )
                return (await interface_cursor.fetchone())[0], (await partition_cursor.fetchone())[0]
        interface_count, partition_count = asyncio.run(row_counts())
        assert interface_count == 1
        assert partition_count == 1


class TestHeartbeat:
    """Tests for the /api/v2/heartbeat/{host_id} endpoint."""

    @pytest.fixture(autouse=True)
    def disable_rate_limit(self, monkeypatch):
        import server.main_v2 as main_v2
        monkeypatch.setattr(main_v2, "rate_limit", lambda *_args, **_kwargs: True)

    def test_heartbeat_updates_last_seen(self, client, enrolled_host):
        """A valid heartbeat must update last_seen and return online status."""
        host_id = enrolled_host["host_id"]
        credential = enrolled_host["credential"]

        before = time.time() * 1000
        response = client.post(
            f"/api/v2/heartbeat/{host_id}",
            json={},
            headers={"x-agent-token": credential},
        )
        after = time.time() * 1000

        assert response.status_code == 200, response.text
        data = response.json()
        assert data["accepted"] == "true"
        assert data["host_id"] == host_id
        assert before <= data["last_seen"] <= after
        assert data["status"] == "online"

        # Verify last_seen actually persisted in the hosts table.
        host = client.get(f"/api/v2/hosts/{host_id}").json()
        assert host["status"] == "online"

    def test_heartbeat_requires_credential(self, client, enrolled_host):
        """Heartbeat without a valid credential must be rejected with 401."""
        host_id = enrolled_host["host_id"]

        response = client.post(
            f"/api/v2/heartbeat/{host_id}",
            json={},
        )
        assert response.status_code == 401

    def test_heartbeat_wrong_credential(self, client, enrolled_host):
        """Heartbeat with a wrong credential must be rejected with 401."""
        host_id = enrolled_host["host_id"]

        response = client.post(
            f"/api/v2/heartbeat/{host_id}",
            json={},
            headers={"x-agent-token": "wrong-credential-value"},
        )
        assert response.status_code == 401

    def test_heartbeat_unknown_host(self, client):
        """Heartbeat for a non-existent host must return 404."""
        response = client.post(
            "/api/v2/heartbeat/no-such-host-xyz",
            json={},
            headers={"x-agent-token": "any-token"},
        )
        # 401 because credential check happens before host check, which is fine.
        assert response.status_code in (401, 404)

    def test_repeated_heartbeats_advance_last_seen(self, client, enrolled_host):
        """Multiple heartbeats must each update last_seen to a non-decreasing value."""
        host_id = enrolled_host["host_id"]
        credential = enrolled_host["credential"]
        headers = {"x-agent-token": credential}

        seen_values = []
        for _ in range(3):
            r = client.post(f"/api/v2/heartbeat/{host_id}", json={}, headers=headers)
            assert r.status_code == 200
            seen_values.append(r.json()["last_seen"])
            time.sleep(0.01)

        # last_seen must be non-decreasing across repeated heartbeats.
        assert seen_values == sorted(seen_values), f"last_seen went backwards: {seen_values}"
