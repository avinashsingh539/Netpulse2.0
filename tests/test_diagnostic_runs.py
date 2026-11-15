import asyncio
import json
import sqlite3
import time

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def diagnostic_api(tmp_path, monkeypatch):
    database_path = tmp_path / "diagnostics.db"
    monkeypatch.setenv("NETPULSE_DB_V2_PATH", str(database_path))
    monkeypatch.setenv("NETPULSE_DASHBOARD_TOKEN", "diagnostic-test-dashboard-token")
    monkeypatch.setenv("NETPULSE_ENROLLMENT_TOKEN_SECRET", "diagnostic-test-enrollment-secret")

    from server.db_v2 import initialize
    from server.main_v2 import app, _rate_limit_store

    asyncio.run(initialize(str(database_path)))
    _rate_limit_store.clear()
    with TestClient(app) as client:
        login = client.post(
            "/api/v2/auth/login",
            json={"token": "diagnostic-test-dashboard-token"},
        )
        assert login.status_code == 200
        dashboard_headers = {"X-Dashboard-Token": login.json()["session_token"]}
        host_id = "diagnostic-test-host"
        token = client.post(
            "/api/v2/enroll/token",
            json={"host_id": host_id, "max_uses": 1, "ttl_hours": 1},
            headers=dashboard_headers,
        )
        assert token.status_code == 201
        enrolled = client.post(
            "/api/v2/enroll",
            json={
                "host_id": host_id,
                "hostname": "diagnostic-test-host",
                "enrollment_token": token.json()["enrollment_token"],
            },
        )
        assert enrolled.status_code == 200
        yield {
            "client": client,
            "dashboard_headers": dashboard_headers,
            "agent_headers": {"X-Agent-Token": enrolled.json()["credential"]},
            "host_id": host_id,
            "database_path": database_path,
        }


def _ingest_probe_points(api, values):
    timestamp = int(time.time() * 1000)
    points = [
        {
            "metric_id": "probe.gateway",
            "value": values["gateway"],
            "unit": "boolean",
            "timestamp": timestamp,
            "dimensions": {"target": "192.0.2.1", "interface_ip": "192.0.2.10"},
        },
        {
            "metric_id": "probe.dns",
            "value": values["dns"],
            "unit": "boolean",
            "timestamp": timestamp,
            "dimensions": {
                "target": "example.com",
                **({"failure_type": "temporary_failure"} if not values["dns"] else {}),
            },
        },
        {
            "metric_id": "probe.latency",
            "value": 12.5,
            "unit": "milliseconds",
            "timestamp": timestamp,
            "dimensions": {"target": "192.0.2.1"},
        },
        {
            "metric_id": "probe.jitter",
            "value": 2.5,
            "unit": "milliseconds",
            "timestamp": timestamp,
            "dimensions": {"target": "192.0.2.1"},
        },
        {
            "metric_id": "probe.loss",
            "value": 0.0,
            "unit": "percent",
            "timestamp": timestamp,
            "dimensions": {"target": "192.0.2.1"},
        },
        {
            "metric_id": "internet.check",
            "value": 1,
            "unit": "boolean",
            "timestamp": timestamp,
            "dimensions": {"target": "198.51.100.10:443"},
        },
    ]
    response = api["client"].post(
        "/api/v2/metrics",
        json={"host_id": api["host_id"], "points": points},
        headers=api["agent_headers"],
    )
    assert response.status_code == 202


def _run_and_wait(api, category, operator="diagnostic-test-operator"):
    client = api["client"]
    headers = api["dashboard_headers"]
    response = client.post(
        "/api/v2/diagnostic-runs",
        json={"host_id": api["host_id"], "category": category, "operator": operator},
        headers=headers,
    )
    assert response.status_code == 202
    created = response.json()
    assert created["id"] == created["run_id"]

    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        detail = client.get(f"/api/v2/diagnostic-runs/{created['id']}", headers=headers)
        assert detail.status_code == 200
        run = detail.json()
        if run["status"] in ("completed", "failed"):
            return run
        time.sleep(0.02)
    pytest.fail("Diagnostic run did not complete within five seconds")


def test_network_run_persists_failed_dns_gateway_evidence_and_events(diagnostic_api):
    api = diagnostic_api
    _ingest_probe_points(api, {"gateway": 0, "dns": 0})

    run = _run_and_wait(api, "network")
    results = {result["check_id"]: result for result in run["results"]}

    assert run["status"] == "completed"
    assert results["net.gateway_reach"]["status"] == "failure"
    assert results["net.gateway_reach"]["evidence"]["target"] == "192.0.2.1"
    assert results["net.gateway_reach"]["evidence"]["interface_ip"] == "192.0.2.10"
    assert results["net.dns_resolution"]["status"] == "failure"
    dns_evidence = results["net.dns_resolution"]["evidence"]
    assert dns_evidence["query_name"] == "example.com"
    assert dns_evidence["latest_failure_type"] == "temporary_failure"
    assert dns_evidence["resolver_address_status"] == "not_reported_by_agent"
    assert results["net.dns_resolution"]["error_detail"] == "temporary_failure"
    assert results["net.port_connectivity"]["status"] == "unavailable"

    history = api["client"].get(
        "/api/v2/diagnostic-runs",
        params={"host_id": api["host_id"]},
        headers=api["dashboard_headers"],
    )
    assert history.status_code == 200
    assert history.json()[0]["id"] == run["id"]

    with sqlite3.connect(api["database_path"]) as db:
        events = db.execute(
            "SELECT event_type, actor FROM events WHERE host_id=? AND event_type LIKE 'diagnostic.%'",
            (api["host_id"],),
        ).fetchall()
    assert ("diagnostic.run.started", "diagnostic-test-operator") in events
    assert ("diagnostic.failure", "diagnostic-test-operator") in events
    assert ("diagnostic.run.completed", "diagnostic-test-operator") in events


def test_healthy_network_measurements_pass_and_missing_windows_scans_are_unavailable(diagnostic_api):
    api = diagnostic_api
    _ingest_probe_points(api, {"gateway": 1, "dns": 1})

    network_run = _run_and_wait(api, "network")
    network_results = {result["check_id"]: result for result in network_run["results"]}
    assert network_results["net.gateway_reach"]["status"] == "pass"
    assert network_results["net.dns_resolution"]["status"] == "pass"
    assert network_results["net.latency_jitter"]["evidence"]["jitter_ms"] == 2.5

    windows_run = _run_and_wait(api, "windows")
    windows_results = {result["check_id"]: result for result in windows_run["results"]}
    assert windows_results["win.system_errors"]["status"] == "unavailable"
    assert windows_results["win.app_errors"]["status"] == "unavailable"
    assert windows_results["win.service_status"]["status"] == "unavailable"
    assert windows_results["win.system_config"]["status"] == "unavailable"
    assert all(result["status"] != "pass" for result in windows_results.values())


def test_runbook_catalog_has_complete_read_only_guidance(diagnostic_api):
    api = diagnostic_api
    response = api["client"].get("/api/v2/runbooks", headers=api["dashboard_headers"])

    assert response.status_code == 200
    runbooks = response.json()
    assert len(runbooks) == 7
    assert {
        "rb-internet-unavailable",
        "rb-dns-failure",
        "rb-high-cpu",
        "rb-high-memory",
        "rb-low-disk",
        "rb-host-not-responding",
        "rb-packet-loss",
    } == {runbook["id"] for runbook in runbooks}
    for runbook in runbooks:
        assert runbook["symptoms"]
        assert runbook["required_checks"]
        assert runbook["steps"]
        assert runbook["expected_outputs"]
        assert runbook["decision_rules"]
        assert runbook["remediation"]
        assert runbook["warnings"]
    assert "does not restart services remotely" in next(
        runbook["warnings"][1]
        for runbook in runbooks
        if runbook["id"] == "rb-host-not-responding"
    )
    assert api["client"].get("/api/v2/runbooks").status_code == 401


def test_settings_are_validated_persisted_and_emitted_as_events(diagnostic_api):
    api = diagnostic_api
    client = api["client"]
    headers = api["dashboard_headers"]

    defaults = client.get("/api/v2/settings", headers=headers)
    assert defaults.status_code == 200
    assert defaults.json()["general"]["default_theme"]["value"] == "dark"
    assert defaults.json()["general"]["timezone"]["value"] == "Asia/Kolkata"
    assert defaults.json()["alerting"]["silence_default_minutes"]["value"] == 60
    assert defaults.json()["notifications"]["in_app_enabled"]["value"] is True

    updated = client.patch(
        "/api/v2/settings",
        json={
            "general.app_name": "Operations Console",
            "general.default_theme": "light",
            "general.timezone": "America/Los_Angeles",
            "alerting.silence_default_minutes": 30,
        },
        headers=headers,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["count"] == 4
    assert client.patch(
        "/api/v2/settings",
        json={"general.default_theme": "sepia"},
        headers=headers,
    ).status_code == 422
    assert client.patch(
        "/api/v2/settings",
        json={"general.timezone": "Not/A_Real_Zone"},
        headers=headers,
    ).status_code == 422
    assert client.patch(
        "/api/v2/settings",
        json={"monitoring.heartbeat_interval": -5},
        headers=headers,
    ).status_code == 422
    assert client.patch(
        "/api/v2/settings",
        json={"notifications.webhook_token": "must-not-be-returned"},
        headers=headers,
    ).status_code == 422

    from server.db_v2 import initialize

    asyncio.run(initialize(str(api["database_path"])))
    persisted = client.get("/api/v2/settings", headers=headers).json()
    assert persisted["general"]["app_name"]["value"] == "Operations Console"
    assert persisted["general"]["default_theme"]["value"] == "light"
    assert persisted["alerting"]["silence_default_minutes"]["value"] == 30

    with sqlite3.connect(api["database_path"]) as db:
        events = db.execute(
            "SELECT event_type, actor FROM events WHERE event_type='settings.updated'"
        ).fetchall()
    assert events == [("settings.updated", "operator")]


def test_settings_security_and_database_diagnostics_are_truthful(diagnostic_api):
    api = diagnostic_api
    client = api["client"]
    headers = api["dashboard_headers"]

    assert client.get("/api/v2/settings/security").status_code == 401
    security = client.get("/api/v2/settings/security", headers=headers)
    assert security.status_code == 200
    assert security.json()["role_based_authorization_enforced"] is False
    assert security.json()["remote_actions_enabled"] is False
    assert security.json()["session_ttl_seconds"] > 0

    database = client.get("/api/v2/settings/database", headers=headers)
    assert database.status_code == 200
    assert database.json()["health_status"] == "healthy"
    assert database.json()["health_details"] == "ok"
    assert database.json()["backup_status"] == "not_configured"
    assert database.json()["wal_mode"] is True


def test_notification_channels_mask_secrets_and_record_actual_delivery_outcomes(diagnostic_api):
    api = diagnostic_api
    client = api["client"]
    headers = api["dashboard_headers"]

    channel = client.post(
        "/api/v2/notification-channels",
        json={
            "channel_type": "webhook",
            "name": "Webhook test",
            "config": {"url": "file:///sensitive-path", "token": "private-token"},
        },
        headers=headers,
    )
    assert channel.status_code == 201
    channel_id = channel.json()["id"]
    assert channel.json()["config"]["token"] == "***configured***"
    assert channel.json()["config"]["url"] == "***configured***"
    assert "private-token" not in channel.text

    updated = client.patch(
        f"/api/v2/notification-channels/{channel_id}",
        json={"enabled": True},
        headers=headers,
    )
    assert updated.status_code == 200
    assert updated.json()["config"]["token"] == "***configured***"

    failed_delivery = client.post(
        f"/api/v2/notification-channels/{channel_id}/test",
        headers=headers,
    )
    assert failed_delivery.status_code == 200
    assert failed_delivery.json()["result"] == "failure"
    assert "HTTP or HTTPS" in failed_delivery.json()["error"]

    in_app = client.post(
        "/api/v2/notification-channels",
        json={"channel_type": "in_app", "name": "In-app test"},
        headers=headers,
    )
    delivered = client.post(
        f"/api/v2/notification-channels/{in_app.json()['id']}/test",
        headers=headers,
    )
    assert delivered.status_code == 200
    assert delivered.json()["result"] == "success"

    email = client.post(
        "/api/v2/notification-channels",
        json={"channel_type": "email", "name": "Incomplete email", "config": {"smtp_host": "mail.invalid"}},
        headers=headers,
    )
    email_result = client.post(
        f"/api/v2/notification-channels/{email.json()['id']}/test",
        headers=headers,
    )
    assert email_result.status_code == 200
    assert email_result.json()["result"] == "failure"
    assert "host, sender, and recipient" in email_result.json()["error"]

    with sqlite3.connect(api["database_path"]) as db:
        stored_secret = db.execute(
            "SELECT config FROM notification_channels WHERE id=?", (channel_id,)
        ).fetchone()[0]
        delivery_events = db.execute(
            "SELECT event_type FROM events WHERE event_type LIKE 'notification.delivery.%' ORDER BY id"
        ).fetchall()
    assert "private-token" in stored_secret
    assert [event[0] for event in delivery_events] == [
        "notification.delivery.failure",
        "notification.delivery.success",
        "notification.delivery.failure",
    ]


def test_webhook_test_performs_an_http_delivery(diagnostic_api):
    from http.server import BaseHTTPRequestHandler, HTTPServer
    import threading

    received = {}

    class Receiver(BaseHTTPRequestHandler):
        def do_POST(self):
            size = int(self.headers.get("Content-Length", "0"))
            received["body"] = json.loads(self.rfile.read(size))
            received["authorization"] = self.headers.get("Authorization")
            self.send_response(204)
            self.end_headers()

        def log_message(self, format, *args):
            return

    server = HTTPServer(("127.0.0.1", 0), Receiver)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        api = diagnostic_api
        channel = api["client"].post(
            "/api/v2/notification-channels",
            json={
                "channel_type": "webhook",
                "name": "Local delivery receiver",
                "config": {
                    "url": f"http://127.0.0.1:{server.server_port}/test",
                    "token": "local-test-token",
                },
            },
            headers=api["dashboard_headers"],
        )
        response = api["client"].post(
            f"/api/v2/notification-channels/{channel.json()['id']}/test",
            headers=api["dashboard_headers"],
        )
        assert response.status_code == 200
        assert response.json()["result"] == "success"
        assert received["body"]["event"] == "test"
        assert received["authorization"] == "Bearer local-test-token"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
