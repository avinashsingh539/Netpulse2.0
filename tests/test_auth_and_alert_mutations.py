"""Regression tests for dashboard session authentication and alert mutations.

Covers:
- GET /api/v2/auth/verify responds 200 for valid session, 401 for invalid.
- POST /api/v2/auth/login issues a session token.
- Alert acknowledge/silence/resolve return 2xx with a valid session.
- Alert mutations return 401 without a session.
- Expired/invalid session tokens are rejected.
"""

import asyncio
import os
import time
import tempfile
import secrets as _secrets
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

# ---------------------------------------------------------------------------
# Module-level isolation: each module gets its own db and dashboard token.
# We pick a unique token so the full pytest suite can run this alongside
# test_v2_ingestion.py without env var collisions.
# ---------------------------------------------------------------------------
_DB_PATH = str(Path(tempfile.mkdtemp()) / "test_auth_alerts.db")
_DASHBOARD_TOKEN = "s3cr3t-dashboard-token-auth-regression"
_AGENT_TOKEN = "agent-only-token-auth-regression"


@pytest.fixture(scope="module", autouse=True)
def _setup_env_and_db():
    """Set env vars and initialise an isolated DB for this test module."""
    # Save and override env vars for the duration of this module's tests.
    _orig = {k: os.environ.get(k) for k in (
        "NETPULSE_DB_V2_PATH",
        "NETPULSE_ENROLLMENT_TOKEN_SECRET",
        "NETPULSE_DASHBOARD_TOKEN",
        "NETPULSE_AGENT_TOKEN",
    )}

    os.environ["NETPULSE_DB_V2_PATH"] = _DB_PATH
    os.environ["NETPULSE_ENROLLMENT_TOKEN_SECRET"] = "test-secret-auth-regression"
    os.environ["NETPULSE_DASHBOARD_TOKEN"] = _DASHBOARD_TOKEN
    os.environ["NETPULSE_AGENT_TOKEN"] = _AGENT_TOKEN

    # Also patch server.auth.DASHBOARD_TOKEN directly so the compare_digest
    # call uses the new value even though the module was already imported.
    import server.auth as _auth
    _orig_at = _auth.DASHBOARD_TOKEN
    _auth.DASHBOARD_TOKEN = _DASHBOARD_TOKEN

    from server.db_v2 import initialize as init_v2_db
    asyncio.run(init_v2_db(_DB_PATH))

    yield

    # Restore original env vars.
    _auth.DASHBOARD_TOKEN = _orig_at
    for k, v in _orig.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    try:
        Path(_DB_PATH).unlink(missing_ok=True)
    except (OSError, PermissionError):
        pass


@pytest.fixture(scope="module")
def app():
    from server.main_v2 import app as _app
    return _app


@pytest.fixture(scope="module")
def client(app):
    return TestClient(app)


@pytest.fixture(scope="module")
def session_token(client):
    """Obtain a valid dashboard session token."""
    res = client.post(
        "/api/v2/auth/login",
        json={"token": _DASHBOARD_TOKEN},
    )
    assert res.status_code == 200, f"Login failed: {res.text}"
    token = res.json()["session_token"]
    assert token
    return token


@pytest.fixture(scope="module")
def enrolled_host(client):
    """Return an enrolled host_id + credential for use in alert tests."""
    import aiosqlite
    import hashlib

    plain_token = _secrets.token_urlsafe(16)
    token_hash = hashlib.sha256(plain_token.encode()).hexdigest()

    async def _insert():
        db = await aiosqlite.connect(_DB_PATH)
        db.row_factory = aiosqlite.Row
        now = int(time.time())
        host_id = "auth-test-host-01"
        await db.execute(
            "INSERT OR IGNORE INTO hosts(host_id, subnet_id, hostname, status, last_seen, last_ip, first_seen, created_at, updated_at) "
            "VALUES (?, NULL, ?, 'unknown', NULL, NULL, ?, ?, ?)",
            (host_id, host_id, now * 1000, now * 1000, now * 1000),
        )
        tok_id = f"tok-{_secrets.token_hex(4)}"
        await db.execute(
            "INSERT OR IGNORE INTO enrollment_tokens (id, token_hash, host_id, created_at, expires_at, max_uses, use_count)"
            " VALUES (?, ?, ?, ?, ?, 1, 0)",
            (tok_id, token_hash, host_id, now, now + 86400),
        )
        await db.commit()
        await db.close()

    asyncio.run(_insert())

    host_id = "auth-test-host-01"
    res = client.post("/api/v2/enroll", json={
        "host_id": host_id,
        "hostname": "auth-test-host",
        "enrollment_token": plain_token,
    })
    assert res.status_code == 200, f"Enroll failed: {res.text}"
    credential = res.json()["credential"]
    return host_id, credential


@pytest.fixture(scope="module")
def alert_id(enrolled_host):
    """Seed an active alert in the isolated DB and return its ID."""
    import aiosqlite

    host_id, _ = enrolled_host
    aid = f"alert-{_secrets.token_hex(8)}"
    now_ms = int(time.time() * 1000)

    async def _seed():
        db = await aiosqlite.connect(_DB_PATH)
        await db.execute(
            "INSERT INTO alerts (id, host_id, rule_id, severity, code, title, description, "
            "status, value, threshold, created_at, fired_at, resolved_at, acknowledged_at, "
            "acknowledged_by, silenced_until, last_evaluated_at) "
            "VALUES (?, ?, NULL, 'WARNING', 'TEST.ALERT', 'Test alert', NULL, "
            "'active', 90.0, 80.0, ?, ?, NULL, NULL, NULL, NULL, ?)",
            (aid, host_id, now_ms, now_ms, now_ms),
        )
        await db.commit()
        await db.close()

    asyncio.run(_seed())
    return aid


# ===========================================================================
# Tests — login / verify
# ===========================================================================


class TestLogin:
    def test_login_valid_token_returns_session(self, client):
        import server.auth as _auth
        # Ensure the module-level token matches what we set in the fixture.
        old = _auth.DASHBOARD_TOKEN
        _auth.DASHBOARD_TOKEN = _DASHBOARD_TOKEN
        try:
            res = client.post("/api/v2/auth/login", json={"token": _DASHBOARD_TOKEN})
            assert res.status_code == 200
            data = res.json()
            assert "session_token" in data
            assert len(data["session_token"]) > 10
        finally:
            _auth.DASHBOARD_TOKEN = old

    def test_login_wrong_token_returns_401(self, client):
        res = client.post("/api/v2/auth/login", json={"token": "wrong-token"})
        assert res.status_code == 401

    def test_login_missing_token_returns_400(self, client):
        res = client.post("/api/v2/auth/login", json={})
        assert res.status_code == 400

    def test_login_empty_token_returns_401(self, client):
        res = client.post("/api/v2/auth/login", json={"token": ""})
        assert res.status_code in (400, 401)


class TestVerify:
    def test_verify_valid_session_returns_200(self, client, session_token):
        res = client.get(
            "/api/v2/auth/verify",
            headers={"X-Dashboard-Token": session_token},
        )
        assert res.status_code == 200
        assert res.json()["valid"] is True

    def test_verify_missing_token_returns_401(self, client):
        res = client.get("/api/v2/auth/verify")
        assert res.status_code == 401

    def test_verify_invalid_token_returns_401(self, client):
        res = client.get(
            "/api/v2/auth/verify",
            headers={"X-Dashboard-Token": "not-a-real-session-token"},
        )
        assert res.status_code == 401

    def test_verify_agent_token_rejected(self, client):
        """The raw agent token must not pass as a dashboard session."""
        res = client.get(
            "/api/v2/auth/verify",
            headers={"X-Dashboard-Token": _AGENT_TOKEN},
        )
        assert res.status_code == 401


# ===========================================================================
# Tests — alert mutations
# ===========================================================================


class TestAlertMutationsUnauthorized:
    """Alert mutations must return 401 without a valid session."""

    def test_acknowledge_no_session_returns_401(self, client, alert_id):
        res = client.post(f"/api/v2/alerts/{alert_id}/acknowledge", json={"actor": "operator"})
        assert res.status_code == 401

    def test_silence_no_session_returns_401(self, client, alert_id):
        res = client.post(
            f"/api/v2/alerts/{alert_id}/silence",
            json={"duration_seconds": 3600, "actor": "operator"},
        )
        assert res.status_code == 401

    def test_resolve_no_session_returns_401(self, client, alert_id):
        res = client.post(f"/api/v2/alerts/{alert_id}/resolve", json={"actor": "operator"})
        assert res.status_code == 401


class TestAlertMutationsAuthorized:
    """Alert mutations must succeed with a valid session."""

    def test_read_alert_no_auth_required(self, client, alert_id):
        res = client.get(f"/api/v2/alerts/{alert_id}")
        assert res.status_code == 200
        assert res.json()["status"] == "active"

    def test_acknowledge_with_session_returns_200(self, client, session_token, alert_id):
        res = client.post(
            f"/api/v2/alerts/{alert_id}/acknowledge",
            json={"actor": "test-operator"},
            headers={"X-Dashboard-Token": session_token},
        )
        assert res.status_code == 200, res.text
        data = res.json()
        assert data["status"] == "acknowledged"
        assert data["acknowledged_by"] == "test-operator"
        assert data["acknowledged_at"] is not None

    def test_acknowledged_state_persists(self, client, alert_id):
        res = client.get(f"/api/v2/alerts/{alert_id}")
        assert res.status_code == 200
        assert res.json()["status"] == "acknowledged"

    def test_silence_with_session_returns_200(self, client, session_token, alert_id):
        res = client.post(
            f"/api/v2/alerts/{alert_id}/silence",
            json={"duration_seconds": 3600, "actor": "test-operator"},
            headers={"X-Dashboard-Token": session_token},
        )
        assert res.status_code == 200, res.text
        data = res.json()
        assert data["silenced_until"] is not None
        # Silencing must NOT resolve the alert.
        assert data["status"] != "resolved"

    def test_resolve_with_session_returns_200(self, client, session_token, alert_id):
        res = client.post(
            f"/api/v2/alerts/{alert_id}/resolve",
            json={"actor": "test-operator"},
            headers={"X-Dashboard-Token": session_token},
        )
        assert res.status_code == 200, res.text
        data = res.json()
        assert data["status"] == "resolved"
        assert data["resolved_at"] is not None

    def test_resolve_idempotency_returns_409(self, client, session_token, alert_id):
        """Resolving an already-resolved alert returns 409 Conflict."""
        res = client.post(
            f"/api/v2/alerts/{alert_id}/resolve",
            json={"actor": "test-operator"},
            headers={"X-Dashboard-Token": session_token},
        )
        assert res.status_code == 409

    def test_events_recorded_for_operations(self, client, alert_id):
        res = client.get("/api/v2/events", params={"limit": 50})
        assert res.status_code == 200
        events = res.json()
        event_types = {e["event_type"] for e in events if e.get("alert_id") == alert_id}
        assert "alert.acknowledged" in event_types, f"event_types: {event_types}"
        assert "alert.silenced" in event_types, f"event_types: {event_types}"
        assert "alert.resolved" in event_types, f"event_types: {event_types}"


# ===========================================================================
# Tests — session expiry edge cases
# ===========================================================================


class TestSessionExpiry:
    def test_expired_session_rejected(self, client):
        """An in-memory session that has expired must return 401."""
        import server.auth as auth_module

        expired_token = f"expired-{_secrets.token_hex(8)}"
        auth_module._SESSIONS[expired_token] = {
            "created_at": time.time() - 7200,  # 2 hours ago
            "ttl": 3600,  # 1-hour TTL → already expired
        }
        res = client.get(
            "/api/v2/auth/verify",
            headers={"X-Dashboard-Token": expired_token},
        )
        assert res.status_code == 401

    def test_fresh_session_accepted(self, client):
        """A just-created session must be accepted."""
        import server.auth as auth_module

        fresh_token = f"fresh-{_secrets.token_hex(8)}"
        auth_module._SESSIONS[fresh_token] = {
            "created_at": time.time(),
            "ttl": 3600,
        }
        res = client.get(
            "/api/v2/auth/verify",
            headers={"X-Dashboard-Token": fresh_token},
        )
        assert res.status_code == 200
