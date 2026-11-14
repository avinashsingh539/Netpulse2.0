import os
from datetime import datetime, timezone

from fastapi.testclient import TestClient

from server import main


def _report(status: str, gateway_reachable: bool, dns_resolved: bool):
    return {
        "agent_id": "PC-TEST-01",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "network": {
            "ip_address": "10.0.0.2",
            "mac_address": None,
            "gateway": "10.0.0.1",
            "dns_server": "10.0.0.1",
            "interface_name": "Wi-Fi",
            "interface_status": status,
        },
        "metrics": {
            "gateway_reachable": gateway_reachable,
            "dns_resolved": dns_resolved,
            "latency_ms": 10 if gateway_reachable else None,
            "packet_loss_pct": 0 if gateway_reachable else 100,
            "probe_packets_sent": 4,
            "probe_packets_received": 4 if gateway_reachable else 0,
        },
        "interfaces": [{
            "name": "Wi-Fi",
            "description": "Test Wi-Fi adapter",
            "type": "wifi",
            "link_status": status,
            "ip_address": "10.0.0.2",
            "gateway": "10.0.0.1",
            "dns_servers": ["10.0.0.1"],
            "is_virtual": False,
            "category": "physical",
            "monitoring_intent": "expected",
            "gateway_reachable": gateway_reachable,
            "dns_resolved": dns_resolved,
            "latency_ms": 10 if gateway_reachable else None,
            "packet_loss_pct": 0 if gateway_reachable else 100,
            "probe_packets_sent": 4,
            "probe_packets_received": 4 if gateway_reachable else 0,
        }],
        "connectivity": {
            "dns_test_name": "example.com",
            "system_dns_resolved": dns_resolved,
            "primary_interface": "Wi-Fi",
            "external_target": "1.1.1.1:443",
            "internet_status": "working" if gateway_reachable and dns_resolved else "unavailable",
        },
    }


def test_alert_resolves_after_recovery_and_history_is_preserved(tmp_path, monkeypatch):
    db_path = str(tmp_path / "alerts.db")
    monkeypatch.setattr(main, "DB_PATH", db_path)
    monkeypatch.setattr(main, "AGENT_TOKEN", "test-token-that-is-long-enough")
    monkeypatch.setattr(main, "HEARTBEAT_TIMEOUT_SECONDS", 45)

    with TestClient(main.app) as client:
        headers = {"x-agent-token": "test-token-that-is-long-enough"}
        failed = _report("down", False, False)
        response = client.post("/api/v1/reports", json=failed, headers=headers)
        assert response.status_code == 202

        active = client.get("/api/v1/alerts?status=active").json()
        assert active
        assert all(event["status"] == "active" for event in active)

        recovered = _report("up", True, True)
        response = client.post("/api/v1/reports", json=recovered, headers=headers)
        assert response.status_code == 202

        active_after = client.get("/api/v1/alerts?status=active").json()
        resolved = client.get("/api/v1/alerts?status=resolved").json()
        all_events = client.get("/api/v1/alerts?status=all").json()

        assert active_after == []
        assert resolved
        assert all(event["status"] == "resolved" for event in resolved)
        assert all(event["resolved_at"] for event in resolved)
        assert len(all_events) == len(resolved)
