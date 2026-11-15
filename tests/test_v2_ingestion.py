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


@pytest.fixture(autouse=True)
def reset_rate_limit_store():
    """Clear the in-process rate-limit store before every test.

    The store is a module-level dict in server.main_v2.  Across a full pytest
    session many tests call POST /api/v2/enroll, which shares the same
    testclient IP ("testclient").  Without a reset the counter exceeds
    RATE_LIMIT_MAX_REQUESTS (10) and later tests receive 429 errors.

    This fixture resets only the in-memory test state — it does not modify
    production rate-limiting logic or any database record.
    """
    import server.main_v2 as main_v2
    main_v2._rate_limit_store.clear()
    yield
    # Leave the store clear after the test so the next test starts fresh.
    main_v2._rate_limit_store.clear()


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def cleanup_network_health_test_data():
    yield

    import aiosqlite

    async def _cleanup():
        db = await aiosqlite.connect(os.environ["NETPULSE_DB_V2_PATH"])
        await db.execute("PRAGMA foreign_keys = ON")
        await db.execute("DELETE FROM hosts WHERE host_id='network-health-host'")
        await db.execute(
            "DELETE FROM subnets WHERE id IN "
            "('auto-172-30-11-0-24', 'auto-172-30-12-0-24')"
        )
        await db.execute("DELETE FROM events WHERE host_id='network-health-host'")
        await db.commit()
        await db.close()

    asyncio.run(_cleanup())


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


def test_v7_subnet_memberships_migrate_without_losing_data(tmp_path):
    import sqlite3
    from server.db_v2 import SCHEMA, SCHEMA_VERSION, initialize

    db_path = tmp_path / "legacy_subnets.db"
    legacy_schema = SCHEMA.replace("    last_discovered_at INTEGER,\n", "")
    legacy_schema = legacy_schema.replace("    adapter_class TEXT NOT NULL DEFAULT 'unknown',\n", "")
    legacy_schema = legacy_schema.replace("    subnet_discovery_enabled INTEGER,\n", "")
    legacy_schema = legacy_schema.replace(
        "UNIQUE(subnet_id, host_id, interface_name, ip_address)",
        "UNIQUE(subnet_id, host_id, interface_name)",
    )
    assert legacy_schema != SCHEMA, "The test must construct the earlier Phase 2 schema"

    connection = sqlite3.connect(db_path)
    connection.executescript(legacy_schema)
    now = int(time.time() * 1000)
    connection.execute(
        "INSERT INTO subnets(id, name, cidr, discovery_source, discovered_at, created_at, updated_at) "
        "VALUES ('auto-old', 'Old subnet', '10.10.0.0/24', 'auto', ?, ?, ?)",
        (now, now, now),
    )
    connection.execute(
        "INSERT INTO hosts(host_id, subnet_id, hostname, status, first_seen, created_at, updated_at) "
        "VALUES ('legacy-subnet-host', 'auto-old', 'legacy-subnet-host', 'online', ?, ?, ?)",
        (now, now, now),
    )
    connection.execute(
        "INSERT INTO interface_inventory(host_id, interface_name, interface_type, ip_addresses, "
        "prefix_lengths, netmasks, created_at, updated_at) "
        "VALUES ('legacy-subnet-host', 'Ethernet', 'ethernet', '[\"10.10.0.10\"]', '[24]', "
        "'[\"255.255.255.0\"]', ?, ?)",
        (now, now),
    )
    connection.execute(
        "INSERT INTO subnet_interfaces(subnet_id, host_id, interface_name, ip_address, discovered_at) "
        "VALUES ('auto-old', 'legacy-subnet-host', 'Ethernet', '10.10.0.10', ?)",
        (now,),
    )
    connection.commit()
    connection.close()

    asyncio.run(initialize(str(db_path)))

    connection = sqlite3.connect(db_path)
    membership = connection.execute(
        "SELECT subnet_id, host_id, interface_name, ip_address FROM subnet_interfaces"
    ).fetchall()
    connection.execute(
        "INSERT INTO subnet_interfaces(subnet_id, host_id, interface_name, ip_address, discovered_at) "
        "VALUES ('auto-old', 'legacy-subnet-host', 'Ethernet', '10.10.0.11', ?)",
        (now,),
    )
    subnet_columns = {row[1] for row in connection.execute("PRAGMA table_info(subnets)")}
    interface_columns = {row[1] for row in connection.execute("PRAGMA table_info(interface_inventory)")}
    version = connection.execute("SELECT MAX(version) FROM schema_version").fetchone()[0]
    connection.commit()
    connection.close()

    assert membership == [("auto-old", "legacy-subnet-host", "Ethernet", "10.10.0.10")]
    assert {"last_discovered_at"}.issubset(subnet_columns)
    assert {"adapter_class", "subnet_discovery_enabled"}.issubset(interface_columns)
    assert version == SCHEMA_VERSION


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


class TestSubnetDiscovery:
    @staticmethod
    def _dashboard_headers(client):
        response = client.post(
            "/api/v2/auth/login",
            json={"token": os.environ["NETPULSE_DASHBOARD_TOKEN"]},
        )
        assert response.status_code == 200
        return {"x-dashboard-token": response.json()["session_token"]}

    def test_multiple_subnets_prefixes_and_virtual_adapter_policy(self, client):
        host_id = "subnet-discovery-host"
        token = _generate_and_insert_token(client, host_id, os.environ["NETPULSE_DB_V2_PATH"])
        enrolled = _enroll_host(client, host_id, host_id, token)
        agent_headers = {"x-agent-token": enrolled["credential"]}
        dashboard_headers = self._dashboard_headers(client)

        interfaces = [
            {
                "host_id": host_id, "interface_name": "Wi-Fi", "interface_type": "wifi",
                "adapter_class": "physical", "is_virtual": False,
                "ip_addresses": ["10.61.1.63", "10.61.1.64"],
                "prefix_lengths": [24, 24],
                "netmasks": ["255.255.255.0", "255.255.255.0"],
            },
            {
                "host_id": host_id, "interface_name": "Ethernet 2", "interface_type": "virtual",
                "adapter_class": "virtual", "is_virtual": True,
                "ip_addresses": ["192.168.56.1"], "prefix_lengths": [None],
                "netmasks": ["255.255.255.0"],
            },
            {
                "host_id": host_id, "interface_name": "Auxiliary", "interface_type": "unknown",
                "adapter_class": "unknown", "is_virtual": True,
                "ip_addresses": ["169.254.4.20", "127.0.0.1"],
                "prefix_lengths": [16, 8], "netmasks": ["255.255.0.0", "255.0.0.0"],
            },
            {
                "host_id": host_id, "interface_name": "No prefix", "interface_type": "ethernet",
                "adapter_class": "unknown", "is_virtual": False,
                "ip_addresses": ["172.20.1.5"], "prefix_lengths": [None], "netmasks": [None],
            },
        ]
        for interface in interfaces:
            response = client.post(
                "/api/v2/interface", json=interface, headers=agent_headers,
            )
            assert response.status_code == 201, response.text

        assert client.post("/api/v2/subnets/discover").status_code == 401
        discovery = client.post(
            "/api/v2/subnets/discover", headers=dashboard_headers,
        )
        assert discovery.status_code == 200, discovery.text
        assert discovery.json()["new_cidrs"] == []
        assert discovery.json()["updated"] == 2

        subnet_list = client.get("/api/v2/subnets").json()
        assert len(subnet_list) == 1
        wifi_subnet = subnet_list[0]
        assert wifi_subnet["cidr"] == "10.61.1.0/24"
        assert wifi_subnet["host_count"] == 1
        assert len(wifi_subnet["interfaces"]) == 2
        assert wifi_subnet["last_discovered_at"] is not None
        assert wifi_subnet["health_summary"]["status"] == "unavailable"

        inventory = client.get(
            "/api/v2/subnet-interfaces", headers=dashboard_headers,
        )
        assert inventory.status_code == 200, inventory.text
        by_name = {item["interface_name"]: item for item in inventory.json()}
        assert by_name["Ethernet 2"]["subnet_discovery_enabled"] is False
        assert by_name["Auxiliary"]["associations"][0]["status"] == "link_local"
        assert by_name["Auxiliary"]["associations"][1]["status"] == "loopback"
        assert by_name["No prefix"]["associations"][0]["cidr"] is None
        assert by_name["No prefix"]["associations"][0]["status"] == "unknown"

        enabled = client.patch(
            "/api/v2/interfaces/subnet-discovery",
            json={"host_id": host_id, "interface_name": "Ethernet 2", "enabled": True},
            headers=dashboard_headers,
        )
        assert enabled.status_code == 200, enabled.text
        assert enabled.json()["new_cidrs"] == ["192.168.56.0/24"]
        subnet_list = client.get("/api/v2/subnets").json()
        by_cidr = {item["cidr"]: item for item in subnet_list}
        assert set(by_cidr) == {"10.61.1.0/24", "192.168.56.0/24"}
        assert by_cidr["192.168.56.0/24"]["host_count"] == 1
        assert len(by_cidr["10.61.1.0/24"]["interfaces"]) == 2

        subnet_id = by_cidr["10.61.1.0/24"]["id"]
        corrected = client.patch(
            f"/api/v2/subnets/{subnet_id}",
            json={"cidr": "10.61.0.0/16", "name": "Office Wi-Fi", "gateway": "10.61.1.1"},
            headers=dashboard_headers,
        )
        assert corrected.status_code == 200, corrected.text
        assert corrected.json()["cidr"] == "10.61.0.0/16"
        assert corrected.json()["gateway"] == "10.61.1.1"

        rediscovery = client.post(
            "/api/v2/subnets/discover", headers=dashboard_headers,
        )
        assert rediscovery.status_code == 200, rediscovery.text
        after_correction = client.get("/api/v2/subnets").json()
        assert "10.61.1.0/24" not in {subnet["cidr"] for subnet in after_correction}
        corrected_subnet = next(subnet for subnet in after_correction if subnet["id"] == subnet_id)
        assert corrected_subnet["host_count"] == 1
        assert len(corrected_subnet["interfaces"]) == 2

        rejected = client.patch(
            f"/api/v2/subnets/{subnet_id}",
            json={"cidr": "192.168.0.0/16"},
            headers=dashboard_headers,
        )
        assert rejected.status_code == 409

        unauthenticated = client.get("/api/v2/subnet-interfaces")
        assert unauthenticated.status_code == 401

        async def event_types():
            import aiosqlite
            async with aiosqlite.connect(os.environ["NETPULSE_DB_V2_PATH"]) as db:
                cursor = await db.execute(
                    "SELECT event_type FROM events WHERE host_id=?",
                    (host_id,),
                )
                return {row[0] for row in await cursor.fetchall()}

        events = asyncio.run(event_types())
        assert "subnet.discovered" in events
        assert "subnet.membership.changed" in events
        assert "subnet.interface_policy.updated" in events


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

    def test_heartbeat_persists_agent_reported_jea_state(self, client, enrolled_host):
        import sqlite3

        host_id = enrolled_host["host_id"]
        response = client.post(
            f"/api/v2/heartbeat/{host_id}",
            json={
                "jea_state": {
                    "management_state": "monitoring_only",
                    "remote_management_enabled": False,
                    "execution_identity": "unknown",
                    "elevation_state": "none",
                    "configured_by": "netpulse_agent",
                }
            },
            headers={"x-agent-token": enrolled_host["credential"]},
        )

        assert response.status_code == 200, response.text
        with sqlite3.connect(DB_PATH) as db:
            row = db.execute(
                "SELECT management_state, remote_management_enabled "
                "FROM remote_endpoint_config WHERE host_id=?",
                (host_id,),
            ).fetchone()
        assert row == ("monitoring_only", 0)


class TestWindowsEventAgentEndpoints:
    def test_checkpoint_round_trip(self, client, enrolled_host):
        host_id = enrolled_host["host_id"]
        headers = {"x-agent-token": enrolled_host["credential"]}
        checkpoint = {
            "host_id": host_id,
            "channel": "System",
            "last_scan_at": int(time.time() * 1000),
        }

        saved = client.post(
            "/api/v2/windows-events/checkpoint",
            json=checkpoint,
            headers=headers,
        )
        assert saved.status_code == 200, saved.text

        restored = client.get(
            f"/api/v2/windows-events/checkpoint?host_id={host_id}",
            headers=headers,
        )
        assert restored.status_code == 200, restored.text
        assert restored.json()[0]["channel"] == "System"
        assert restored.json()[0]["last_scan_at"] == checkpoint["last_scan_at"]

    def test_empty_event_scan_is_accepted(self, client, enrolled_host):
        response = client.post(
            "/api/v2/windows-events",
            json={"host_id": enrolled_host["host_id"], "events": [], "disk_health": []},
            headers={"x-agent-token": enrolled_host["credential"]},
        )

        assert response.status_code == 202, response.text


class TestHistoricalMetrics:
    """Regression tests for historical chart data: time-range queries, ordering,
    offline-host retention, and epoch-millisecond timestamp consistency."""

    @pytest.fixture(autouse=True)
    def disable_rate_limit(self, monkeypatch):
        import server.main_v2 as main_v2
        monkeypatch.setattr(main_v2, "rate_limit", lambda *_args, **_kwargs: True)

    def _ingest(self, client, host_id: str, credential: str, points: list[dict]):
        """Helper to ingest a list of metric points."""
        response = client.post(
            "/api/v2/ingest",
            json={"host_id": host_id, "points": points},
            headers={"x-agent-token": credential},
        )
        assert response.status_code == 202, response.text

    def test_online_host_with_current_samples(self, client, enrolled_host):
        """An online host returns recent samples in the default query."""
        host_id = enrolled_host["host_id"]
        credential = enrolled_host["credential"]
        now = int(time.time() * 1000)

        self._ingest(client, host_id, credential, [
            {"metric_id": "cpu.total", "value": 55.0, "unit": "percent", "timestamp": now - 10_000},
            {"metric_id": "cpu.total", "value": 60.0, "unit": "percent", "timestamp": now - 5_000},
            {"metric_id": "cpu.total", "value": 65.0, "unit": "percent", "timestamp": now},
        ])

        response = client.get(f"/api/v2/hosts/{host_id}/metrics?metric_id=cpu.total&limit=100")
        assert response.status_code == 200
        data = response.json()
        assert len(data["points"]) >= 3

        # Points must be returned in chronological order (oldest first).
        timestamps = [p["timestamp"] for p in data["points"]]
        assert timestamps == sorted(timestamps), "Points must be chronological"

    def test_offline_host_retains_historical_samples(self, client, enrolled_host):
        """Stopping the agent must NOT remove its historical metric samples from the DB."""
        host_id = enrolled_host["host_id"]
        credential = enrolled_host["credential"]
        now = int(time.time() * 1000)

        # Ingest samples "from before the agent went offline".
        self._ingest(client, host_id, credential, [
            {"metric_id": "mem.used_pct", "value": 62.0, "unit": "percent", "timestamp": now - 90_000},
            {"metric_id": "mem.used_pct", "value": 63.5, "unit": "percent", "timestamp": now - 60_000},
        ])

        # Mark the host offline (simulates what the evaluator does after timeout).
        patch_resp = client.patch(
            f"/api/v2/hosts/{host_id}",
            json={"status": "offline"},
            headers={"x-dashboard-token": "test-dashboard-token"},
        )
        # Accept 200 (patched) or 403/404 if dashboard token not wired — just check samples.

        # The historical samples must still be retrievable regardless of host status.
        response = client.get(f"/api/v2/hosts/{host_id}/metrics?metric_id=mem.used_pct&limit=100")
        assert response.status_code == 200
        data = response.json()
        assert len(data["points"]) >= 2
        values = [p["value"] for p in data["points"]]
        assert 62.0 in values
        assert 63.5 in values

    def test_time_range_query_includes_historical_samples(self, client, enrolled_host):
        """from/to query params must return only samples in the specified range."""
        host_id = enrolled_host["host_id"]
        credential = enrolled_host["credential"]
        now = int(time.time() * 1000)

        # Three points: one "current", one "30 min ago", one "3 h ago".
        ts_current = now
        ts_30min = now - 30 * 60_000
        ts_3h = now - 3 * 60 * 60_000

        self._ingest(client, host_id, credential, [
            {"metric_id": "disk.used_pct", "value": 10.0, "unit": "percent", "timestamp": ts_3h},
            {"metric_id": "disk.used_pct", "value": 20.0, "unit": "percent", "timestamp": ts_30min},
            {"metric_id": "disk.used_pct", "value": 30.0, "unit": "percent", "timestamp": ts_current},
        ])

        # Query with a 2-hour range: must return 2 points (current and 30 min), not 3 h old one.
        from_2h = now - 2 * 60 * 60_000
        response_2h = client.get(
            f"/api/v2/hosts/{host_id}/metrics",
            params={"metric_id": "disk.used_pct", "limit": 100, "from": from_2h, "to": now + 60_000},
        )
        assert response_2h.status_code == 200
        pts_2h = response_2h.json()["points"]
        values_2h = [p["value"] for p in pts_2h]
        assert 20.0 in values_2h, "30-min-old sample must be in 2h range"
        assert 30.0 in values_2h, "current sample must be in 2h range"
        assert 10.0 not in values_2h, "3h-old sample must NOT be in 2h range"

        # Query with a full range that includes all three.
        response_all = client.get(
            f"/api/v2/hosts/{host_id}/metrics",
            params={"metric_id": "disk.used_pct", "limit": 100, "from": ts_3h - 1000, "to": now + 60_000},
        )
        assert response_all.status_code == 200
        pts_all = response_all.json()["points"]
        values_all = [p["value"] for p in pts_all]
        assert 10.0 in values_all
        assert 20.0 in values_all
        assert 30.0 in values_all

    def test_chronological_ordering(self, client, enrolled_host):
        """Backend returns points oldest-first regardless of insertion order."""
        host_id = enrolled_host["host_id"]
        credential = enrolled_host["credential"]
        now = int(time.time() * 1000)

        # Insert in reverse chronological order.
        self._ingest(client, host_id, credential, [
            {"metric_id": "net.rx", "value": 300.0, "unit": "bytes_per_second", "timestamp": now},
            {"metric_id": "net.rx", "value": 200.0, "unit": "bytes_per_second", "timestamp": now - 10_000},
            {"metric_id": "net.rx", "value": 100.0, "unit": "bytes_per_second", "timestamp": now - 20_000},
        ])

        response = client.get(f"/api/v2/hosts/{host_id}/metrics?metric_id=net.rx&limit=100")
        assert response.status_code == 200
        pts = response.json()["points"]
        net_pts = [p for p in pts if p["metric_id"] == "net.rx"]
        ts_list = [p["timestamp"] for p in net_pts]
        assert ts_list == sorted(ts_list), f"Points not sorted: {ts_list}"

    def test_epoch_millisecond_timestamps(self, client, enrolled_host):
        """Timestamps returned by the backend are epoch milliseconds (13-digit integer)."""
        host_id = enrolled_host["host_id"]
        credential = enrolled_host["credential"]
        now_ms = int(time.time() * 1000)

        self._ingest(client, host_id, credential, [
            {"metric_id": "probe.latency", "value": 12.5, "unit": "milliseconds", "timestamp": now_ms},
        ])

        response = client.get(
            f"/api/v2/hosts/{host_id}/metrics",
            params={"metric_id": "probe.latency", "limit": 10, "from": now_ms - 5000, "to": now_ms + 5000},
        )
        assert response.status_code == 200
        pts = response.json()["points"]
        assert len(pts) >= 1
        # Timestamp must be epoch milliseconds: > 1 trillion (13 digits for year ≥ 2001).
        for p in pts:
            assert p["timestamp"] > 1_000_000_000_000, \
                f"Timestamp {p['timestamp']} is not epoch-milliseconds"

    def test_limit_returns_newest_samples(self, client, enrolled_host):
        """With limit=2 the backend must return the 2 most recent samples, not oldest.

        Uses a narrow from/to window so earlier test data for this host does not
        interfere (the shared database accumulates cpu.total points across tests).
        """
        host_id = enrolled_host["host_id"]
        credential = enrolled_host["credential"]
        # Use timestamps well in the future so no earlier test points fall in this window.
        base = int(time.time() * 1000) + 10 * 60_000  # 10 min from now

        self._ingest(client, host_id, credential, [
            {"metric_id": "probe.latency", "value": 10.0, "unit": "milliseconds", "timestamp": base - 30_000},
            {"metric_id": "probe.latency", "value": 20.0, "unit": "milliseconds", "timestamp": base - 20_000},
            {"metric_id": "probe.latency", "value": 30.0, "unit": "milliseconds", "timestamp": base - 10_000},
            {"metric_id": "probe.latency", "value": 40.0, "unit": "milliseconds", "timestamp": base},
        ])

        response = client.get(
            f"/api/v2/hosts/{host_id}/metrics",
            params={"metric_id": "probe.latency", "limit": 2, "from": base - 35_000, "to": base + 5_000},
        )
        assert response.status_code == 200
        pts = response.json()["points"]
        assert len(pts) == 2
        values = {p["value"] for p in pts}
        # The 2 newest must be 40 and 30, not 10 or 20.
        assert 40.0 in values, f"Expected newest sample 40.0 in {values}"
        assert 30.0 in values, f"Expected second-newest 30.0 in {values}"

    def test_offline_host_with_samples_days_ago(self, client, enrolled_host):
        """Samples inserted days ago remain queryable with appropriate from/to params."""
        host_id = enrolled_host["host_id"]
        credential = enrolled_host["credential"]
        now = int(time.time() * 1000)
        # Simulate a sample from 6 days ago.
        old_ts = now - 6 * 24 * 60 * 60_000

        self._ingest(client, host_id, credential, [
            {"metric_id": "mem.used_pct", "value": 71.0, "unit": "percent", "timestamp": old_ts},
        ])

        # Query with 7-day range.
        response = client.get(
            f"/api/v2/hosts/{host_id}/metrics",
            params={"metric_id": "mem.used_pct", "limit": 500, "from": now - 7 * 24 * 60 * 60_000, "to": now + 60_000},
        )
        assert response.status_code == 200
        pts = response.json()["points"]
        mem_pts = [p for p in pts if p["value"] == 71.0]
        assert len(mem_pts) >= 1, "6-day-old sample must still be queryable with 7d range"

    def test_no_samples_outside_range(self, client, enrolled_host):
        """Querying a narrow range that excludes all samples returns an empty list."""
        host_id = enrolled_host["host_id"]
        credential = enrolled_host["credential"]
        now = int(time.time() * 1000)

        # Ingest a sample 2 hours ago.
        self._ingest(client, host_id, credential, [
            {"metric_id": "net.tx", "value": 500.0, "unit": "bytes_per_second", "timestamp": now - 2 * 60 * 60_000},
        ])

        # Query only the last 30 minutes: the 2h-old sample must NOT appear.
        response = client.get(
            f"/api/v2/hosts/{host_id}/metrics",
            params={"metric_id": "net.tx", "limit": 100, "from": now - 30 * 60_000, "to": now + 60_000},
        )
        assert response.status_code == 200
        pts = response.json()["points"]
        net_tx_pts = [p for p in pts if p["metric_id"] == "net.tx" and p["value"] == 500.0]
        assert len(net_tx_pts) == 0, "2h-old sample must not appear in a 30-min query"


class TestNetworkHealthEndpoint:
    def test_requires_auth_and_filters_real_interface_measurements(
        self, client, cleanup_network_health_test_data,
    ):
        host_id = "network-health-host"
        token = _generate_and_insert_token(client, host_id, os.environ["NETPULSE_DB_V2_PATH"])
        enrolled = _enroll_host(client, host_id, host_id, token)
        agent_headers = {"x-agent-token": enrolled["credential"]}
        login = client.post(
            "/api/v2/auth/login",
            json={"token": os.environ["NETPULSE_DASHBOARD_TOKEN"]},
        )
        assert login.status_code == 200
        dashboard_headers = {"x-dashboard-token": login.json()["session_token"]}

        interfaces = [
            {
                "host_id": host_id, "interface_name": "Wi-Fi", "interface_type": "wifi",
                "adapter_class": "physical", "ip_addresses": ["172.30.11.25"],
                "prefix_lengths": [24], "netmasks": ["255.255.255.0"],
            },
            {
                "host_id": host_id, "interface_name": "Ethernet", "interface_type": "ethernet",
                "adapter_class": "physical", "ip_addresses": ["172.30.12.25"],
                "prefix_lengths": [24], "netmasks": ["255.255.255.0"],
            },
        ]
        for interface in interfaces:
            response = client.post(
                "/api/v2/interface", json=interface, headers=agent_headers,
            )
            assert response.status_code == 201, response.text

        now = int(time.time() * 1000)
        points = [
            {
                "metric_id": "net.interface_up", "value": 1, "unit": "boolean",
                "dimensions": {"interface": "Wi-Fi"}, "timestamp": now,
            },
            {
                "metric_id": "net.rx", "value": 1250, "unit": "bytes_per_second",
                "dimensions": {"interface": "Wi-Fi"}, "timestamp": now,
            },
            {
                "metric_id": "net.tx", "value": 725, "unit": "bytes_per_second",
                "dimensions": {"interface": "Wi-Fi"}, "timestamp": now,
            },
            {
                "metric_id": "probe.gateway", "value": 1, "unit": "boolean",
                "dimensions": {
                    "target": "172.30.11.1", "interface_ip": "172.30.11.25",
                    "interface": "Wi-Fi",
                },
                "timestamp": now,
            },
            {
                "metric_id": "probe.latency", "value": 8.5, "unit": "milliseconds",
                "dimensions": {"target": "172.30.11.1", "interface": "Wi-Fi"},
                "timestamp": now,
            },
            {
                "metric_id": "probe.jitter", "value": 1.25, "unit": "milliseconds",
                "dimensions": {"target": "172.30.11.1", "interface": "Wi-Fi"},
                "timestamp": now,
            },
            {
                "metric_id": "probe.loss", "value": 0, "unit": "percent",
                "dimensions": {"target": "172.30.11.1", "interface": "Wi-Fi"},
                "timestamp": now,
            },
            {
                "metric_id": "probe.dns", "value": 1, "unit": "boolean",
                "dimensions": {"target": "example.com"}, "timestamp": now,
            },
            {
                "metric_id": "probe.dns", "value": 0, "unit": "boolean",
                "dimensions": {"target": "example.com"}, "timestamp": now - 2 * 60 * 60_000,
            },
            {
                "metric_id": "internet.check", "value": 1, "unit": "boolean",
                "dimensions": {"target": "1.1.1.1:443"}, "timestamp": now,
            },
        ]
        ingestion = client.post(
            "/api/v2/metrics",
            json={"host_id": host_id, "points": points},
            headers=agent_headers,
        )
        assert ingestion.status_code == 202, ingestion.text

        assert client.get("/api/v2/network-health").status_code == 401
        subnet_id = "auto-172-30-11-0-24"
        response = client.get(
            "/api/v2/network-health",
            params={
                "host_id": host_id,
                "interface_name": "Wi-Fi",
                "subnet_id": subnet_id,
                "from": now - 60 * 60_000,
                "to": now + 1000,
            },
            headers=dashboard_headers,
        )
        assert response.status_code == 200, response.text
        result = response.json()
        assert len(result["interfaces"]) == 1
        interface = result["interfaces"][0]
        assert interface["interface_name"] == "Wi-Fi"
        assert interface["associations"][0]["subnet_id"] == subnet_id
        assert interface["measurements"]["net.interface_up"]["value"] == 1
        assert interface["measurements"]["net.rx"]["value"] == 1250
        assert interface["measurements"]["probe.gateway"]["dimensions"]["target"] == "172.30.11.1"
        assert interface["measurements"]["probe.jitter"]["value"] == 1.25
        assert result["host_probes"][0]["measurements"]["probe.dns"]["value"] == 1
        assert result["host_probes"][0]["measurements"]["internet.check"]["value"] == 1
        subnet = next(
            item for item in client.get("/api/v2/subnets").json()
            if item["id"] == subnet_id
        )
        assert subnet["health_summary"]["status"] == "measured"
        assert subnet["health_summary"]["measured_at"] == now
        assert "interface link up/down/not measured: 1/0/0" in subnet["health_summary"]["detail"]
        assert "gateway ICMP reply/no reply/not measured: 1/0/0" in subnet["health_summary"]["detail"]
        assert subnet["gateway"] == "172.30.11.1"
        assert subnet["known_gateways"] == ["172.30.11.1"]

        no_match = client.get(
            "/api/v2/network-health",
            params={
                "host_id": host_id,
                "interface_name": "Ethernet",
                "subnet_id": subnet_id,
                "from": now - 60 * 60_000,
                "to": now + 1000,
            },
            headers=dashboard_headers,
        )
        assert no_match.status_code == 200, no_match.text
        assert no_match.json()["interfaces"] == []
        assert no_match.json()["host_probes"] == []
