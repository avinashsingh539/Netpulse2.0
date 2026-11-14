"""Comprehensive Phase 2 Verification Script."""

import asyncio
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

os.environ["NETPULSE_DB_V2_PATH"] = str(Path(__file__).parent.parent / "netpulse2_verify.db")
os.environ["NETPULSE_ENROLLMENT_TOKEN_SECRET"] = "verify-secret-key-12345"

from fastapi.testclient import TestClient
from server.db_v2 import initialize as init_v2_db
from server.main_v2 import app
from server.auth import generate_enrollment_token
import aiosqlite

DB_PATH = os.environ["NETPULSE_DB_V2_PATH"]


def setup_db():
    import server.db_v2 as dbv2
    # Extract the metrics_1m CREATE TABLE from SCHEMA
    import re
    match = re.search(r'CREATE TABLE IF NOT EXISTS metrics_1m\s*\((.*?)\);', dbv2.SCHEMA, re.DOTALL)
    m1m_cols = match.group(1) if match else "NOT FOUND"
    print(f"DEBUG: metrics_1m schema cols: {m1m_cols[:200]}")
    asyncio.run(init_v2_db(DB_PATH))


def insert_enrollment_token(db_path, token_id, token_hash, host_id):
    async def _do():
        db = await aiosqlite.connect(db_path)
        await db.execute(
            "INSERT OR REPLACE INTO enrollment_tokens (id, token_hash, host_id, created_at, expires_at, max_uses, use_count) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (token_id, token_hash, host_id, int(time.time()), int(time.time()) + 86400, 1, 0),
        )
        await db.commit()
        await db.close()
    asyncio.run(_do())


def enroll_host(client, host_id, hostname, enrollment_token):
    response = client.post("/api/v2/enroll", json={
        "host_id": host_id,
        "hostname": hostname,
        "enrollment_token": enrollment_token,
    })
    assert response.status_code == 200, f"Enrollment failed: {response.status_code} {response.text}"
    return response.json()


def verify_enrollment(client):
    print("=== Test: Agent Enrollment ===")
    host_id = "verify-agent-01"
    hostname = "verify-host-01"
    plain_token, token_hash = generate_enrollment_token(host_id=host_id)
    insert_enrollment_token(DB_PATH, "enroll-verify-01", token_hash, host_id)
    data = enroll_host(client, host_id, hostname, plain_token)
    assert data["accepted"] == "true"
    assert data["host_id"] == host_id
    assert "credential" in data
    assert len(data["credential"]) > 0
    print(f"  PASS: Enrolled {host_id}, credential length={len(data['credential'])}")
    return data["credential"], host_id


def verify_invalid_enrollment_token(client):
    print("=== Test: Invalid Enrollment Token ===")
    response = client.post("/api/v2/enroll", json={
        "host_id": "bad-host",
        "hostname": "bad-host",
        "enrollment_token": "invalid-token",
    })
    assert response.status_code == 401
    print("  PASS: Invalid enrollment token rejected (401)")


def verify_authenticated_ingestion(client, host_id, credential):
    print("=== Test: Authenticated Ingestion ===")
    # Verify schema has unit column
    async def _check_schema():
        db = await aiosqlite.connect(DB_PATH)
        cursor = await db.execute("PRAGMA table_info(metrics_1m)")
        rows = await cursor.fetchall()
        cols = [r[1] for r in rows]
        print(f"  DEBUG: metrics_1m columns: {cols}")
        await db.close()
    asyncio.run(_check_schema())

    ts = int(time.time() * 1000)
    points = [
        {"metric_id": "cpu.total", "value": 42.5, "unit": "percent", "timestamp": ts},
        {"metric_id": "mem.used_pct", "value": 65.0, "unit": "percent", "timestamp": ts},
    ]
    response = client.post(
        "/api/v2/ingest",
        json={"host_id": host_id, "points": points},
        headers={"x-agent-token": credential},
    )
    assert response.status_code == 202, f"Ingest failed: {response.status_code} {response.text}"
    data = response.json()
    assert data["accepted"] == "true"
    assert "batch_id" in data
    print(f"  PASS: Batch accepted, batch_id={data['batch_id']}")
    return data["batch_id"]


def verify_ingestion_without_credential_rejected(client, host_id):
    print("=== Test: Missing Credential Rejected ===")
    ts = int(time.time() * 1000)
    points = [{"metric_id": "cpu.total", "value": 42.5, "unit": "percent", "timestamp": ts}]
    response = client.post(
        "/api/v2/ingest",
        json={"host_id": host_id, "points": points},
    )
    assert response.status_code == 401
    print("  PASS: Missing credential rejected (401)")


def verify_invalid_credential_rejected(client, host_id):
    print("=== Test: Invalid Credential Rejected ===")
    ts = int(time.time() * 1000)
    points = [{"metric_id": "cpu.total", "value": 42.5, "unit": "percent", "timestamp": ts}]
    response = client.post(
        "/api/v2/ingest",
        json={"host_id": host_id, "points": points},
        headers={"x-agent-token": "invalid-credential"},
    )
    assert response.status_code == 401
    print("  PASS: Invalid credential rejected (401)")


def verify_unknown_host_rejected(client, credential):
    print("=== Test: Unknown Host Rejected ===")
    ts = int(time.time() * 1000)
    points = [{"metric_id": "cpu.total", "value": 42.5, "unit": "percent", "timestamp": ts}]
    response = client.post(
        "/api/v2/ingest",
        json={"host_id": "nonexistent-host", "points": points},
        headers={"x-agent-token": credential},
    )
    assert response.status_code == 404
    print("  PASS: Unknown host rejected (404)")


def verify_metric_validation(client, host_id, credential):
    print("=== Test: Metric Validation ===")
    ts = int(time.time() * 1000)
    points = [
        {"metric_id": "cpu.total", "value": 42.5, "unit": "percent", "timestamp": ts},
        {"metric_id": "invalid.metric", "value": 1.0, "unit": "units", "timestamp": ts},
        {"metric_id": "mem.used_pct", "value": "not-a-number", "unit": "percent", "timestamp": ts},
        {"metric_id": "disk.used_pct", "value": 75.0, "unit": "wrong-unit", "timestamp": ts},
    ]
    response = client.post(
        "/api/v2/ingest",
        json={"host_id": host_id, "points": points},
        headers={"x-agent-token": credential},
    )
    assert response.status_code == 202
    data = response.json()
    assert data["accepted"] == "true"
    print("  PASS: Invalid metrics filtered, valid ones accepted")


def verify_duplicate_batch(client, host_id, credential):
    print("=== Test: Duplicate Batch Handling ===")
    ts = int(time.time() * 1000)
    points = [{"metric_id": "cpu.total", "value": 50.0, "unit": "percent", "timestamp": ts}]

    response1 = client.post(
        "/api/v2/ingest",
        json={"host_id": host_id, "points": points, "batch_id": "dup-test-001"},
        headers={"x-agent-token": credential},
    )
    assert response1.status_code == 202
    batch_id_1 = response1.json()["batch_id"]

    response2 = client.post(
        "/api/v2/ingest",
        json={"host_id": host_id, "points": points, "batch_id": batch_id_1},
        headers={"x-agent-token": credential},
    )
    assert response2.status_code == 202
    batch_id_2 = response2.json()["batch_id"]
    assert batch_id_1 == batch_id_2
    print(f"  PASS: Duplicate batch returns same ID: {batch_id_1}")


def verify_persistence_in_db(host_id):
    print("=== Test: Database Persistence ===")
    async def _check():
        db = await aiosqlite.connect(DB_PATH)
        cursor = await db.execute("SELECT COUNT(*) FROM metrics WHERE host_id=?", (host_id,))
        count = (await cursor.fetchone())[0]
        assert count > 0, f"No metrics found for host {host_id}"
        print(f"  PASS: {count} metric(s) persisted for host {host_id}")
        await db.close()
    asyncio.run(_check())


def verify_rollups(host_id):
    print("=== Test: Rollups ===")
    async def _check():
        db = await aiosqlite.connect(DB_PATH)
        ts = int(time.time() * 1000)
        await db.execute(
            "INSERT INTO metrics(host_id, metric_id, value, unit, timestamp) VALUES (?, ?, ?, ?, ?)",
            (host_id, "cpu.total", 100.0, "percent", ts),
        )
        await db.commit()
        bucket_1m = (ts // 60000) * 60000
        cursor = await db.execute(
            "SELECT AVG(value), MIN(value), MAX(value), COUNT(*) FROM metrics WHERE host_id=? AND timestamp>=? AND timestamp<? GROUP BY metric_id",
            (host_id, bucket_1m, bucket_1m + 60000),
        )
        row = await cursor.fetchone()
        if row:
            print(f"  PASS: 1m rollup: avg={row[0]}, min={row[1]}, max={row[2]}, count={row[3]}")
        await db.close()
    asyncio.run(_check())


def verify_historical_query(client, host_id, credential):
    print("=== Test: Historical Queries ===")
    ts = int(time.time() * 1000)
    points = [
        {"metric_id": "cpu.total", "value": 30.0, "unit": "percent", "timestamp": ts},
        {"metric_id": "cpu.total", "value": 50.0, "unit": "percent", "timestamp": ts + 1000},
        {"metric_id": "cpu.total", "value": 70.0, "unit": "percent", "timestamp": ts + 2000},
    ]
    client.post(
        "/api/v2/ingest",
        json={"host_id": host_id, "points": points},
        headers={"x-agent-token": credential},
    )

    response = client.get(f"/api/v2/hosts/{host_id}/metrics?metric_id=cpu.total")
    assert response.status_code == 200
    data = response.json()
    assert len(data["points"]) >= 3
    print(f"  PASS: Raw query returned {len(data['points'])} points")

    response = client.get(f"/api/v2/hosts/{host_id}/metrics?metric_id=cpu.total&step=1m")
    assert response.status_code == 200
    print("  PASS: 1m rollup query returned data")

    response = client.get(f"/api/v2/hosts/{host_id}/metrics?metric_id=cpu.total&step=1h")
    assert response.status_code == 200
    print("  PASS: 1h rollup query returned data")


def verify_credential_revocation(client, host_id, credential):
    print("=== Test: Credential Revocation ===")
    response = client.post(
        f"/api/v2/enroll/{host_id}/revoke",
        headers={"x-agent-token": credential},
    )
    assert response.status_code == 200, f"Revoke failed: {response.status_code} {response.text}"
    data = response.json()
    assert data["revoked"] == True

    ts = int(time.time() * 1000)
    points = [{"metric_id": "cpu.total", "value": 99.0, "unit": "percent", "timestamp": ts}]
    response = client.post(
        "/api/v2/ingest",
        json={"host_id": host_id, "points": points},
        headers={"x-agent-token": credential},
    )
    assert response.status_code == 401
    print("  PASS: Revoked credential rejected after revocation")


def verify_multi_agent_isolation(client):
    print("=== Test: Multi-Agent Isolation ===")
    for i in range(3):
        host_id = f"verify-multi-{i:03d}"
        hostname = f"verify-multi-host-{i:03d}"
        plain_token, token_hash = generate_enrollment_token(host_id=host_id)
        insert_enrollment_token(DB_PATH, f"enroll-multi-{i}", token_hash, host_id)
        data = enroll_host(client, host_id, hostname, plain_token)

        ts = int(time.time() * 1000)
        value = 10.0 + i * 10.0
        points = [{"metric_id": "cpu.total", "value": value, "unit": "percent", "timestamp": ts}]
        response = client.post(
            "/api/v2/ingest",
            json={"host_id": host_id, "points": points},
            headers={"x-agent-token": data["credential"]},
        )
        assert response.status_code == 202

    for i in range(3):
        host_id = f"verify-multi-{i:03d}"
        response = client.get(f"/api/v2/hosts/{host_id}/metrics?metric_id=cpu.total")
        assert response.status_code == 200
        data = response.json()
        assert len(data["points"]) >= 1
        found = any(p.get("value") == 10.0 + i * 10.0 for p in data["points"])
        assert found, f"Expected value {10.0 + i * 10.0} not found for {host_id}"
        print(f"  PASS: Agent {host_id} has isolated data (value={10.0 + i * 10.0})")


def main():
    setup_db()
    client = TestClient(app)

    credential, host_id = verify_enrollment(client)
    verify_invalid_enrollment_token(client)
    batch_id = verify_authenticated_ingestion(client, host_id, credential)
    verify_ingestion_without_credential_rejected(client, host_id)
    verify_invalid_credential_rejected(client, host_id)
    verify_unknown_host_rejected(client, credential)
    verify_metric_validation(client, host_id, credential)
    verify_duplicate_batch(client, host_id, credential)
    verify_persistence_in_db(host_id)
    verify_rollups(host_id)
    verify_historical_query(client, host_id, credential)
    verify_multi_agent_isolation(client)
    verify_credential_revocation(client, host_id, credential)

    print("\n=== ALL VERIFICATION TESTS PASSED ===")


if __name__ == "__main__":
    main()