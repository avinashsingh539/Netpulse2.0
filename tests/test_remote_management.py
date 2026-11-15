import asyncio

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def remote_management_api(tmp_path, monkeypatch):
    database_path = tmp_path / "remote_management.db"
    monkeypatch.setenv("NETPULSE_DB_V2_PATH", str(database_path))
    monkeypatch.setenv("NETPULSE_DASHBOARD_TOKEN", "remote-management-dashboard-token")
    monkeypatch.setenv("NETPULSE_ENROLLMENT_TOKEN_SECRET", "remote-management-enrollment-secret")

    from server.db_v2 import initialize
    from server.main_v2 import app

    asyncio.run(initialize(str(database_path)))
    with TestClient(app) as client:
        login = client.post("/api/v2/auth/login", json={"token": "remote-management-dashboard-token"})
        assert login.status_code == 200
        session = login.json()["session_token"]
        headers = {"X-Dashboard-Token": session}
        host_id = "remote-managed-host"
        token = client.post(
            "/api/v2/enroll/token",
            json={"host_id": host_id, "max_uses": 1, "ttl_hours": 1},
            headers=headers,
        )
        assert token.status_code == 201
        enrolled = client.post(
            "/api/v2/enroll",
            json={"host_id": host_id, "hostname": "remote-managed-host", "enrollment_token": token.json()["enrollment_token"]},
        )
        assert enrolled.status_code == 200
        yield {"client": client, "headers": headers, "host_id": host_id}


def test_remote_endpoint_config_and_jobs(remote_management_api):
    client = remote_management_api["client"]
    headers = remote_management_api["headers"]
    host_id = remote_management_api["host_id"]

    config = client.post(
        f"/api/v2/hosts/{host_id}/remote/configure",
        json={
            "management_state": "remote_management_enabled",
            "remote_management_enabled": True,
            "execution_identity": "NT AUTHORITY\\SYSTEM",
            "elevation_state": "elevated",
            "service_name": "NetPulseManagement",
            "service_account": "LocalSystem",
        },
        headers=headers,
    )
    assert config.status_code == 200, config.text
    body = config.json()
    assert body["remote_management_enabled"] is True
    assert body["management_state"] == "remote_management_enabled"

    job = client.post(
        "/api/v2/remote/jobs",
        json={
            "host_id": host_id,
            "action_type": "shutdown",
            "reason": "scheduled maintenance",
            "expires_at": 9999999999999,
        },
        headers=headers,
    )
    assert job.status_code == 200, job.text
    assert job.json()["accepted"] is True

    history = client.get("/api/v2/remote/history", params={"host_id": host_id, "limit": 20}, headers=headers)
    assert history.status_code == 200, history.text
    assert history.json()["count"] >= 2


def test_remote_jobs_require_dashboard_token(remote_management_api):
    client = remote_management_api["client"]
    response = client.post(
        "/api/v2/remote/jobs",
        json={"host_id": remote_management_api["host_id"], "action_type": "restart"},
    )
    assert response.status_code == 401
