import os, time
from pathlib import Path
os.environ["NETPULSE_DB_V2_PATH"] = str(Path("netpulse2_e2e.db").resolve())
os.environ["NETPULSE_ENROLLMENT_TOKEN_SECRET"] = "e2e-secret"
os.environ["NETPULSE_DASHBOARD_TOKEN"] = "e2e-dashboard-token"
from fastapi.testclient import TestClient
from server.main_v2 import app
with TestClient(app) as client:
    r = client.post("/api/v2/auth/login", json={"token": "e2e-dashboard-token"})
    assert r.status_code == 200, r.text
    session = r.json()["session_token"]
    print("login ok, session:", session[:12])
    r = client.post("/api/v2/enroll/token", json={"host_id": "e2e-host-1"}, headers={"X-Dashboard-Token": session})
    assert r.status_code == 201, r.text
    enroll_token = r.json()["enrollment_token"]
    print("enrollment token issued:", enroll_token[:12])
    r = client.post("/api/v2/enroll", json={"host_id": "e2e-host-1", "hostname": "host1", "enrollment_token": enroll_token})
    assert r.status_code == 200, r.text
    credential = r.json()["credential"]
    print("enrolled, credential:", credential[:12])
    ts = int(time.time()*1000)
    r = client.post("/api/v2/metrics", json={"host_id":"e2e-host-1","points":[{"metric_id":"cpu.total","value":42.5,"unit":"percent","timestamp":ts},{"metric_id":"mem.used_pct","value":65.0,"unit":"percent","timestamp":ts}]}, headers={"x-agent-token": credential})
    assert r.status_code == 202, r.text
    print("metrics ingest ok:", r.json())
    r = client.get(f"/api/v2/hosts/e2e-host-1/metrics?metric_id=cpu.total")
    assert r.status_code == 200, r.text
    data = r.json()
    assert len(data["points"]) >= 1, data
    print("query ok, points:", len(data["points"]))
    print("E2E FLOW OK")
