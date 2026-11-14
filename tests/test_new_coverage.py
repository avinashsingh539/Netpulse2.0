import os
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from agent.collector import calculate_traffic_rate, compute_packet_loss
from server import main


def test_packet_loss_all_success():
    s, r, pct = compute_packet_loss(5, 5)
    assert (s, r, pct) == (5, 5, 0.0)


def test_packet_loss_partial():
    s, r, pct = compute_packet_loss(5, 4)
    assert (s, r, pct) == (5, 4, 20.0)


def test_packet_loss_all_fail():
    s, r, pct = compute_packet_loss(5, 0)
    assert (s, r, pct) == (5, 0, 100.0)


def test_packet_loss_zero_sent():
    s, r, pct = compute_packet_loss(0, 0)
    assert pct is None


def test_packet_loss_unavailable():
    s, r, pct = compute_packet_loss(None, None)
    assert pct is None


def test_traffic_rate_valid():
    assert calculate_traffic_rate(100, 0, 10.0) == 10.0


def test_traffic_rate_zero_elapsed():
    assert calculate_traffic_rate(100, 0, 0) is None


def test_traffic_rate_missing_baseline():
    assert calculate_traffic_rate(100, None, 10.0) is None


def test_traffic_rate_counter_decrease():
    assert calculate_traffic_rate(50, 100, 10.0) is None


def test_traffic_rate_missing_counters():
    assert calculate_traffic_rate(None, None, 10.0) is None


def test_api_health(monkeypatch):
    monkeypatch.setattr(main, "AGENT_TOKEN", "test-token-that-is-long-enough")
    with TestClient(main.app) as c:
        r = c.get("/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"


def test_api_auth_flow(tmp_path, monkeypatch):
    db = str(tmp_path / "t.db")
    monkeypatch.setattr(main, "DB_PATH", db)
    monkeypatch.setattr(main, "AGENT_TOKEN", "test-token-that-is-long-enough")
    with TestClient(main.app) as c:
        r = c.post("/api/v1/reports", json={})
        assert r.status_code == 401
        r = c.post("/api/v1/reports", json={}, headers={"x-agent-token": "wrong"})
        assert r.status_code == 401


def test_db_persistence(tmp_path, monkeypatch):
    db = str(tmp_path / "p.db")
    monkeypatch.setattr(main, "DB_PATH", db)
    monkeypatch.setattr(main, "AGENT_TOKEN", "test-token-that-is-long-enough")
    report = {
        "agent_id": "PC-PERSIST-01",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "network": {"interface_status": "up"},
        "metrics": {"gateway_reachable": True, "dns_resolved": True},
        "interfaces": [],
        "connectivity": {},
    }
    with TestClient(main.app) as c:
        r = c.post("/api/v1/reports", json=report, headers={"x-agent-token": "test-token-that-is-long-enough"})
        assert r.status_code == 202
        r = c.get("/api/v1/devices/PC-PERSIST-01/latest")
        assert r.status_code == 200


def test_heartbeat_fresh(tmp_path, monkeypatch):
    db = str(tmp_path / "h.db")
    monkeypatch.setattr(main, "DB_PATH", db)
    monkeypatch.setattr(main, "AGENT_TOKEN", "test-token-that-is-long-enough")
    report = {
        "agent_id": "PC-HB-01",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "network": {"interface_status": "up"},
        "metrics": {},
        "interfaces": [],
        "connectivity": {},
    }
    with TestClient(main.app) as c:
        c.post("/api/v1/reports", json=report, headers={"x-agent-token": "test-token-that-is-long-enough"})
        r = c.get("/api/v1/devices")
        assert r.status_code == 200
        dev = r.json()[0]
        assert dev["agent_status"] == "online"
def test_internet_simulation_normal():
    import os
    os.environ.pop("NETPULSE_SIMULATE_INTERNET_FAILURE", None)
    from agent.collector import collect_report
    rep = collect_report("PC-DEV-01", "example.com")
    assert rep["connectivity"]["internet_status"] != "unavailable (simulated)"
    assert rep["connectivity"].get("simulated_failure") is False


def test_internet_simulation_failure_with_wifi_up(monkeypatch):
    import agent.collector as collector
    monkeypatch.setenv("NETPULSE_SIMULATE_INTERNET_FAILURE", "1")
    # Make this a deterministic contract test; the test runner may not have a
    # physical adapter named "Wi-Fi" (for example, Linux CI/container runners).
    monkeypatch.setattr(collector.platform, "system", lambda: "Windows")
    monkeypatch.setattr(collector, "_windows_interfaces", lambda: [{
        "name": "Wi-Fi", "description": "Test wireless adapter", "type": "wifi",
        "category": "physical", "link_status": "up", "ip_address": "192.0.2.10",
        "gateway": "192.0.2.1", "dns_servers": ["192.0.2.1"],
        "is_virtual": False, "monitoring_intent": "not_applicable",
    }])
    rep = collector.collect_report("PC-DEV-01", "example.com")
    assert rep["connectivity"]["internet_status"] == "unavailable"
    assert rep["connectivity"].get("simulated_failure") is True
    # Wi-Fi must remain reported as up and must not be shown as a link-down incident.
    wifi = [i for i in rep["interfaces"] if i.get("name") == "Wi-Fi"]
    assert wifi, "Wi-Fi interface should be present"
    assert wifi[0].get("link_status") == "up"
    assert wifi[0].get("is_virtual") is False
    assert rep["network"]["interface_name"] == "Wi-Fi"

import time
from datetime import datetime, timedelta, timezone

def test_heartbeat_stale_after_delay(tmp_path, monkeypatch):
    db = str(tmp_path / "hs.db")
    monkeypatch.setattr(main, "DB_PATH", db)
    monkeypatch.setattr(main, "AGENT_TOKEN", "test-token-that-is-long-enough")
    monkeypatch.setattr(main, "HEARTBEAT_TIMEOUT_SECONDS", 1)
    report = {
        "agent_id": "PC-HB-02",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "network": {"interface_status": "up"},
        "metrics": {},
        "interfaces": [],
        "connectivity": {},
    }
    with TestClient(main.app) as c:
        c.post("/api/v1/reports", json=report, headers={"x-agent-token": "test-token-that-is-long-enough"})
        time.sleep(2)
        r = c.get("/api/v1/devices")
        assert r.status_code == 200
        dev = r.json()[0]
        assert dev["agent_status"] == "stale"

