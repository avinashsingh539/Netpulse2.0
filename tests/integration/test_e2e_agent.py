import os, sys, time, json, subprocess, signal
from pathlib import Path

import pytest

# E2E tests require a running backend on port 8000. Skip by default;
# run manually with: NETPULSE_RUN_E2E_TESTS=1 pytest tests/integration/test_e2e_agent.py
pytestmark = pytest.mark.skipif(
    os.environ.get("NETPULSE_RUN_E2E_TESTS") != "1",
    reason="E2E test requires a running backend on port 8000",
)


def http_post(path, payload, headers=None):
    import urllib.request, urllib.error
    data = json.dumps(payload).encode() if payload is not None else None
    h = {"Content-Type": "application/json"}
    if headers:
        h.update(headers)
    req = urllib.request.Request(BASE + path, data=data, headers=h, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def http_get(path, headers=None):
    import urllib.request, urllib.error
    h = {}
    if headers:
        h.update(headers)
    req = urllib.request.Request(BASE + path, headers=h, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def main() -> None:
    # Use an isolated e2e database (never the user's V1 DB)
    os.environ["NETPULSE_DB_V2_PATH"] = str(Path("netpulse2_agent_e2e.db").resolve())
    os.environ["NETPULSE_ENROLLMENT_TOKEN_SECRET"] = "agent-e2e-secret"
    os.environ["NETPULSE_DASHBOARD_TOKEN"] = "agent-e2e-dashboard-token"
    os.environ["NETPULSE_SERVER_URL"] = "http://127.0.0.1:8000"

    global BASE
    BASE = "http://127.0.0.1:8000"

    DB_PATH = Path("netpulse2_agent_e2e.db")
    for ext in ("", "-wal", "-shm"):
        p = Path(str(DB_PATH) + ext)
        if p.exists():
            p.unlink()

    # Start backend server
    env = dict(os.environ)
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "server.main_v2:app", "--port", "8000"],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    print("Started server PID", server.pid)

    # Wait for health
    health_ok = False
    for _ in range(30):
        try:
            st, body = http_get("/health", None)
            if st == 200 and body.get("status") == "ok":
                health_ok = True
                break
        except Exception:
            pass
        time.sleep(0.5)
    assert health_ok, "server did not become healthy"
    print("Server healthy")

    # Login -> session
    st, body = http_post("/api/v2/auth/login", {"token": "agent-e2e-dashboard-token"})
    assert st == 200, (st, body)
    session = body["session_token"]
    print("login ok")

    # Create enrollment token for host-1
    st, body = http_post(
        "/api/v2/enroll/token",
        {"host_id": "agent-host-1"},
        {"X-Dashboard-Token": session},
    )
    assert st == 201, (st, body)
    enroll_token = body["enrollment_token"]
    print("enrollment token issued")

    # Enroll host-1
    st, body = http_post(
        "/api/v2/enroll",
        {
            "host_id": "agent-host-1",
            "hostname": "agent-host-1",
            "enrollment_token": enroll_token,
        },
    )
    assert st == 200, (st, body)
    credential = body["credential"]
    print("enrolled agent-host-1, credential:", credential[:12])

    # Run the real agent for ~12 seconds
    agent_env = dict(os.environ)
    agent_env["NETPULSE_AGENT_ID"] = "agent-host-1"
    agent_env["NETPULSE_ENROLLMENT_MODE"] = "token"
    agent_env["NETPULSE_ENROLLMENT_TOKEN"] = enroll_token
    agent_env["NETPULSE_CPU_INTERVAL"] = "1"
    agent_env["NETPULSE_MEMORY_INTERVAL"] = "1"
    agent_env["NETPULSE_NETWORK_INTERVAL"] = "1"
    agent_env["NETPULSE_PROBE_INTERVAL"] = "2"
    agent_env["NETPULSE_DISK_INTERVAL"] = "5"
    agent_env["NETPULSE_PROCESS_INTERVAL"] = "10"

    agent = subprocess.Popen(
        [sys.executable, "-m", "agent_v2"],
        env=agent_env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    print("Started agent PID", agent.pid)
    time.sleep(12)
    agent.terminate()
    try:
        agent.wait(timeout=5)
    except subprocess.TimeoutExpired:
        agent.kill()
    print("Agent stopped")

    # Verify metrics persisted for agent-host-1
    st, body = http_get(
        "/api/v2/hosts/agent-host-1/metrics?metric_id=cpu.total",
        {"x-agent-token": credential},
    )
    assert st == 200, (st, body)
    points = body["points"]
    print("cpu.total points persisted:", len(points))
    assert len(points) >= 1, "no cpu.total points persisted"

    st, body = http_get(
        "/api/v2/hosts/agent-host-1/interfaces", {"x-agent-token": credential}
    )
    print("interfaces status:", st, "count:", len(body) if st == 200 else body)

    st, body = http_get(
        "/api/v2/hosts/agent-host-1/processes", {"x-agent-token": credential}
    )
    print("processes status:", st, "count:", len(body) if st == 200 else body)

    server.terminate()
    try:
        server.wait(timeout=5)
    except subprocess.TimeoutExpired:
        server.kill()
    print("REAL AGENT E2E OK")


if __name__ == "__main__":
    main()
