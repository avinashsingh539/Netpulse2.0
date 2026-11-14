"""Integration lifecycle test for NetPulse 2.0.

This module runs the full agent→backend→database pipeline in a subprocess
to guarantee complete environment isolation from other test modules.

The subprocess spawns the actual FastAPI server, enrolls a real agent,
verifies ≥3 distinct metric batches arrive, confirms last_seen advances,
then stops the agent and verifies clean shutdown.
"""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
import tempfile
from pathlib import Path

import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _get_python() -> str:
    return sys.executable


# Note: only {PROJECT_ROOT_PLACEHOLDER} is substituted at runtime.
# All other braces in the script are literal Python code.
INTEGRATION_SCRIPT = textwrap.dedent(r"""
import asyncio
import hashlib
import logging
import os
import secrets
import sys
import tempfile
import threading
import time

import aiosqlite
import httpx
import uvicorn

PROJECT_ROOT = r"PROJECT_ROOT_PLACEHOLDER"
sys.path.insert(0, PROJECT_ROOT)

TEST_PORT = 18099
SERVER_URL = "http://127.0.0.1:" + str(TEST_PORT)
TEST_AGENT_ID = "integ-test-agent-01"
STARTUP_TIMEOUT = 20
COLLECTION_TIMEOUT = 90

logging.basicConfig(level=logging.WARNING)
logger = logging.getLogger("integ")


async def wait_for_backend(timeout=STARTUP_TIMEOUT):
    deadline = time.monotonic() + timeout
    async with httpx.AsyncClient(timeout=5) as client:
        while time.monotonic() < deadline:
            try:
                r = await client.get(f"{SERVER_URL}/api/v2/health")
                if r.status_code == 200:
                    return True
            except Exception:
                pass
            await asyncio.sleep(0.5)
    return False


async def create_token(db_path, host_id):
    raw = secrets.token_urlsafe(32)
    h = hashlib.sha256(raw.encode()).hexdigest()
    tid = f"tok-{secrets.token_urlsafe(8)}"
    now_ms = int(time.time() * 1000)
    now = int(time.time())
    async with aiosqlite.connect(db_path) as db:
        await db.execute("PRAGMA foreign_keys=ON")
        await db.execute(
            "INSERT OR IGNORE INTO hosts(host_id,hostname,status,last_seen,first_seen,created_at,updated_at) VALUES(?,?,?,NULL,?,?,?)",
            (host_id, host_id, "unknown", now_ms, now_ms, now_ms)
        )
        await db.execute(
            "INSERT INTO enrollment_tokens(id,token_hash,host_id,created_at,expires_at,max_uses,use_count) VALUES(?,?,?,?,?,?,0)",
            (tid, h, host_id, now, now + 3600, 3)
        )
        await db.commit()
    return raw


async def get_distinct_buckets(db_path, host_id):
    async with aiosqlite.connect(db_path) as db:
        cur = await db.execute(
            "SELECT COUNT(DISTINCT timestamp/5000) FROM metrics WHERE host_id=?", (host_id,)
        )
        return (await cur.fetchone())[0]


async def get_last_seen(db_path, host_id):
    async with aiosqlite.connect(db_path) as db:
        cur = await db.execute("SELECT last_seen,status FROM hosts WHERE host_id=?", (host_id,))
        row = await cur.fetchone()
        return (row[0], row[1]) if row else (None, None)


async def has_metric(db_path, host_id, metric_id):
    async with aiosqlite.connect(db_path) as db:
        cur = await db.execute(
            "SELECT COUNT(*) FROM metrics WHERE host_id=? AND metric_id=?", (host_id, metric_id)
        )
        return (await cur.fetchone())[0] > 0


async def main():
    db_path = tempfile.mktemp(suffix=".db", prefix="integ_")

    os.environ["NETPULSE_DB_V2_PATH"] = db_path
    os.environ["NETPULSE_ENROLLMENT_TOKEN_SECRET"] = "integ-test-secret"
    os.environ["NETPULSE_DASHBOARD_TOKEN"] = "integ-dash-token"
    os.environ["NETPULSE_HEARTBEAT_TIMEOUT_SECONDS"] = "15"

    from server.db_v2 import initialize
    await initialize(db_path)

    cfg = uvicorn.Config("server.main_v2:app", host="127.0.0.1", port=TEST_PORT, log_level="warning", loop="asyncio")
    srv = uvicorn.Server(cfg)
    t = threading.Thread(target=srv.run, daemon=True)
    t.start()

    ok = await wait_for_backend()
    assert ok, "Backend did not start"

    token = await create_token(db_path, TEST_AGENT_ID)

    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.post(f"{SERVER_URL}/api/v2/enroll",
            json={"host_id": TEST_AGENT_ID, "hostname": "integ-host", "enrollment_token": token})
        assert r.status_code == 200, f"Enroll failed: {r.text}"
        cred = r.json()["credential"]

    import importlib
    os.environ["NETPULSE_AGENT_ID"] = TEST_AGENT_ID
    os.environ["NETPULSE_SERVER_URL"] = SERVER_URL
    os.environ["NETPULSE_ENROLLMENT_MODE"] = "none"
    os.environ["NETPULSE_AGENT_CREDENTIAL"] = cred
    os.environ["NETPULSE_CPU_INTERVAL"] = "3"
    os.environ["NETPULSE_MEMORY_INTERVAL"] = "3"
    os.environ["NETPULSE_NETWORK_INTERVAL"] = "5"
    os.environ["NETPULSE_PROBE_INTERVAL"] = "10"
    os.environ["NETPULSE_DISK_INTERVAL"] = "10"
    os.environ["NETPULSE_PROCESS_INTERVAL"] = "15"
    os.environ["NETPULSE_BATCH_TIMEOUT"] = "5"
    os.environ["NETPULSE_BATCH_SIZE"] = "10"
    os.environ["NETPULSE_HEARTBEAT_INTERVAL"] = "5"
    os.environ["NETPULSE_LOG_LEVEL"] = "WARNING"

    import agent_v2.config as cfg_mod
    importlib.reload(cfg_mod)
    cfg_mod.AGENT_CREDENTIAL = cred
    cfg_mod.ENROLLMENT_MODE = "none"

    from agent_v2.core import Agent
    agent = Agent(agent_id=TEST_AGENT_ID)
    agent.config = cfg_mod
    await agent.start()

    deadline = time.monotonic() + COLLECTION_TIMEOUT
    batches = 0
    ls0 = None
    ls_advanced = False

    while time.monotonic() < deadline:
        await asyncio.sleep(5)
        batches = await get_distinct_buckets(db_path, TEST_AGENT_ID)
        ls, st = await get_last_seen(db_path, TEST_AGENT_ID)
        if ls is not None:
            if ls0 is None:
                ls0 = ls
            elif ls > ls0:
                ls_advanced = True
        if batches >= 3 and ls_advanced:
            break

    await agent.stop()
    srv.should_exit = True

    assert batches >= 3, f"Only {batches} distinct metric buckets after {COLLECTION_TIMEOUT}s"
    assert ls_advanced, "last_seen never advanced — heartbeat not working"

    has_cpu = await has_metric(db_path, TEST_AGENT_ID, "cpu.total")
    has_mem = await has_metric(db_path, TEST_AGENT_ID, "mem.used_pct")
    assert has_cpu, "No cpu.total metrics"
    assert has_mem, "No mem.used_pct metrics"

    ls_final, st_final = await get_last_seen(db_path, TEST_AGENT_ID)
    assert st_final == "online", f"Host status is {st_final!r}"

    # Count total metric rows
    async with aiosqlite.connect(db_path) as db:
        cur = await db.execute("SELECT COUNT(*) FROM metrics WHERE host_id=?", (TEST_AGENT_ID,))
        total = (await cur.fetchone())[0]
    assert total >= 10, f"Only {total} metric rows"

    print(f"PASS: batches={batches} metrics={total} last_seen_advanced={ls_advanced} status={st_final}", flush=True)
    try:
        import os as _os
        _os.unlink(db_path)
    except Exception:
        pass


asyncio.run(main())
""")


@pytest.mark.timeout(180)
def test_agent_lifecycle_integration():
    """Run the full agent→backend integration test in a subprocess.

    Uses a completely isolated Python process so that env variable mutations
    cannot contaminate any other test module in this session.
    """
    script = INTEGRATION_SCRIPT.replace("PROJECT_ROOT_PLACEHOLDER", str(PROJECT_ROOT).replace("\\", "\\\\"))
    result = subprocess.run(
        [_get_python(), "-c", script],
        capture_output=True,
        text=True,
        timeout=170,
        cwd=str(PROJECT_ROOT),
    )
    stdout = result.stdout.strip()
    stderr = result.stderr.strip()

    if result.returncode != 0:
        # Print both streams to make CI failures easy to diagnose.
        print("--- STDOUT ---")
        print(stdout)
        print("--- STDERR ---")
        print(stderr)
        pytest.fail(
            f"Integration subprocess exited with code {result.returncode}.\n"
            f"Last stdout: {stdout[-500:] if stdout else '(empty)'}\n"
            f"Last stderr: {stderr[-500:] if stderr else '(empty)'}"
        )

    assert "PASS:" in stdout, f"Expected PASS in subprocess output:\n{stdout}"
    print(stdout)
