"""Regression tests: every agent HTTP endpoint carries the same x-agent-token.

Verifies that:
- Interface inventory upload uses x-agent-token.
- Disk partition upload uses x-agent-token.
- Process snapshot upload uses x-agent-token.
- Metric batch upload uses x-agent-token.
- Heartbeat upload uses x-agent-token.
- _auth_headers reads from CredentialStore (not only env-var config).
- enrollment_mode=none still loads and sends the stored credential.
- Missing credential produces a clear warning (no silent 401 retry).
- 401 from the server is not retried.

These tests use a mock HTTP server via aiohttp.web + asyncio — no production
rate-limiting or database is touched.
"""

import asyncio
import json
import os
import sys
import tempfile
import time
import types
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

# ---------------------------------------------------------------------------
# Path setup — make agent_v2 importable from the workspace root.
# ---------------------------------------------------------------------------
sys.path.insert(0, str(Path(__file__).parent.parent))

from agent_v2.credentials import CredentialStore
import agent_v2.config as agent_config


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

FAKE_CREDENTIAL = "test-cred-abc123"
FAKE_AGENT_ID = "test-agent-auth-01"


def _make_config(**overrides) -> types.SimpleNamespace:
    """Return a minimal config namespace suitable for Agent / Ingestor."""
    cfg = types.SimpleNamespace(
        AGENT_ID=FAKE_AGENT_ID,
        SERVER_URL="http://localhost:9999",
        AGENT_CREDENTIAL=overrides.pop("AGENT_CREDENTIAL", FAKE_CREDENTIAL),
        ENROLLMENT_MODE=overrides.pop("ENROLLMENT_MODE", "none"),
        MAX_RETRIES=1,
        RETRY_BASE_DELAY=0,
        RETRY_MAX_DELAY=0,
        HEARTBEAT_INTERVAL=5,
        CPU_INTERVAL=5,
        MEMORY_INTERVAL=5,
        NETWORK_INTERVAL=5,
        PROBE_INTERVAL=10,
        DISK_INTERVAL=30,
        PROCESS_INTERVAL=60,
        SCHEDULER_INTERVAL=2,
        MAX_QUEUE_SIZE=100,
        BATCH_SIZE=50,
        BATCH_TIMEOUT=30,
        BUFFER_POLICY="fail_ok",
        LOG_LEVEL="INFO",
    )
    for k, v in overrides.items():
        setattr(cfg, k, v)
    return cfg


def _make_credential_store(credential: str | None, tmp_path: Path) -> CredentialStore:
    """Create a CredentialStore backed by a temp directory, optionally pre-populated."""
    store = CredentialStore(FAKE_AGENT_ID)
    store._credentials_dir = tmp_path
    store._credentials_path = tmp_path / "netpulse_agent_credentials.json"
    store._cache = None
    if credential is not None:
        # Write the credential directly so we don't invoke OS permission logic.
        store._credentials_path.write_text(
            json.dumps(
                {
                    "host_id": FAKE_AGENT_ID,
                    "credential": credential,
                    "saved_at": int(time.time() * 1000),
                }
            ),
            encoding="utf-8",
        )
    return store


# ---------------------------------------------------------------------------
# Tests: Agent._auth_headers
# ---------------------------------------------------------------------------


class TestAuthHeaders:
    """Agent._auth_headers must always return the correct token."""

    def _make_agent(self, credential: str | None, tmp_path: Path) -> Any:
        """Return a minimal Agent-like object without starting the event loop."""
        from agent_v2.core import Agent

        cfg = _make_config(AGENT_CREDENTIAL=credential or "")
        store = _make_credential_store(credential, tmp_path)
        agent = object.__new__(Agent)
        agent.config = cfg
        agent.credential_store = store
        agent.logger = MagicMock()
        return agent

    def test_returns_stored_credential(self, tmp_path):
        agent = self._make_agent(FAKE_CREDENTIAL, tmp_path)
        headers = agent._auth_headers()
        assert headers["x-agent-token"] == FAKE_CREDENTIAL

    def test_falls_back_to_config_when_store_empty(self, tmp_path):
        """If the store has no file, _auth_headers falls back to config.AGENT_CREDENTIAL."""
        agent = self._make_agent(None, tmp_path)
        agent.config.AGENT_CREDENTIAL = "config-fallback-cred"
        headers = agent._auth_headers()
        assert headers["x-agent-token"] == "config-fallback-cred"

    def test_emits_warning_when_no_credential(self, tmp_path):
        agent = self._make_agent(None, tmp_path)
        agent.config.AGENT_CREDENTIAL = ""
        agent._auth_headers()
        agent.logger.warning.assert_called_once()
        message = agent.logger.warning.call_args[0][0]
        assert "no credential" in message.lower() or "credential" in message.lower()

    def test_prefers_store_over_config(self, tmp_path):
        """CredentialStore value takes priority over config.AGENT_CREDENTIAL."""
        agent = self._make_agent(FAKE_CREDENTIAL, tmp_path)
        agent.config.AGENT_CREDENTIAL = "stale-config-cred"
        headers = agent._auth_headers()
        assert headers["x-agent-token"] == FAKE_CREDENTIAL

    def test_content_type_always_set(self, tmp_path):
        agent = self._make_agent(FAKE_CREDENTIAL, tmp_path)
        headers = agent._auth_headers()
        assert headers.get("Content-Type") == "application/json"


# ---------------------------------------------------------------------------
# Tests: Ingestor.auth_headers
# ---------------------------------------------------------------------------


class TestIngestorAuthHeaders:
    """Ingestor.auth_headers must include the agent token from config."""

    def test_includes_agent_token(self):
        from agent_v2.ingestor import Ingestor

        cfg = _make_config()
        ingestor = Ingestor(
            server_url="http://localhost:9999",
            config=cfg,
        )
        headers = ingestor.auth_headers()
        assert headers["x-agent-token"] == FAKE_CREDENTIAL

    def test_empty_string_when_no_credential(self):
        from agent_v2.ingestor import Ingestor

        cfg = _make_config(AGENT_CREDENTIAL="")
        ingestor = Ingestor(server_url="http://localhost:9999", config=cfg)
        headers = ingestor.auth_headers()
        # Header must exist (always present), just empty.
        assert "x-agent-token" in headers
        assert headers["x-agent-token"] == ""

    def test_content_type_always_set(self):
        from agent_v2.ingestor import Ingestor

        cfg = _make_config()
        ingestor = Ingestor(server_url="http://localhost:9999", config=cfg)
        assert ingestor.auth_headers()["Content-Type"] == "application/json"


# ---------------------------------------------------------------------------
# Tests: _post_json sends the token on every endpoint
# ---------------------------------------------------------------------------


class _MockResponse:
    """Minimal async context-manager that mimics aiohttp.ClientResponse."""

    def __init__(self, status: int, body: str = "{}"):
        self.status = status
        self._body = body

    async def text(self) -> str:
        return self._body

    async def json(self) -> dict:
        return json.loads(self._body)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        pass


def _mock_session(status: int, body: str = "{}") -> MagicMock:
    """Return a mock aiohttp.ClientSession whose .post() returns _MockResponse."""
    session = MagicMock()
    session.closed = False
    session.post = MagicMock(return_value=_MockResponse(status, body))
    return session


def _captured_header(session_mock: MagicMock) -> str | None:
    """Extract the x-agent-token from the recorded .post() call."""
    call_kwargs = session_mock.post.call_args
    if call_kwargs is None:
        return None
    headers = call_kwargs.kwargs.get("headers") or (
        call_kwargs.args[1] if len(call_kwargs.args) > 1 else None
    )
    if headers is None:
        return None
    return headers.get("x-agent-token")


def _make_agent_with_mock_session(
    credential: str, tmp_path: Path, status: int = 201, session_body: str = "{}"
) -> Any:
    """Build an Agent with a mocked HTTP session and CredentialStore."""
    from agent_v2.core import Agent

    cfg = _make_config(AGENT_CREDENTIAL=credential)
    store = _make_credential_store(credential, tmp_path)
    agent = object.__new__(Agent)
    agent.config = cfg
    agent.credential_store = store
    agent.logger = MagicMock()
    agent._stopped = False
    agent._http_session = _mock_session(status, session_body)
    return agent


class TestPostJsonTokenAttachment:
    """_post_json must attach x-agent-token for every inventory path."""

    def _run(self, coro):
        return asyncio.get_event_loop().run_until_complete(coro)

    def test_interface_upload_carries_token(self, tmp_path):
        agent = _make_agent_with_mock_session(FAKE_CREDENTIAL, tmp_path, status=201)
        payload = {
            "host_id": FAKE_AGENT_ID,
            "interface_name": "eth0",
            "interface_type": "ethernet",
            "mac_address": "00:11:22:33:44:55",
            "ip_addresses": ["10.0.0.1"],
            "mtu": 1500,
            "is_virtual": False,
        }
        result = self._run(agent._post_json("/api/v2/interface", payload))
        assert result is True
        assert _captured_header(agent._http_session) == FAKE_CREDENTIAL

    def test_disk_partition_upload_carries_token(self, tmp_path):
        agent = _make_agent_with_mock_session(FAKE_CREDENTIAL, tmp_path, status=201)
        payload = {
            "host_id": FAKE_AGENT_ID,
            "device": "sda1",
            "mountpoint": "/",
            "fs_type": "ext4",
            "total_bytes": 100_000_000,
            "free_bytes": 50_000_000,
            "used_bytes": 50_000_000,
            "used_pct": 50.0,
            "read_only": False,
        }
        result = self._run(agent._post_json("/api/v2/disk-partition", payload))
        assert result is True
        assert _captured_header(agent._http_session) == FAKE_CREDENTIAL

    def test_process_snapshot_upload_carries_token(self, tmp_path):
        agent = _make_agent_with_mock_session(FAKE_CREDENTIAL, tmp_path, status=202)
        payload = {
            "host_id": FAKE_AGENT_ID,
            "pid": 1234,
            "name": "python",
            "cpu_pct": 1.0,
            "mem_bytes": 10_000,
            "threads": 2,
            "start_time": int(time.time() * 1000),
            "timestamp": int(time.time() * 1000),
        }
        result = self._run(agent._post_json("/api/v2/processes", payload))
        assert result is True
        assert _captured_header(agent._http_session) == FAKE_CREDENTIAL

    def test_heartbeat_upload_carries_token(self, tmp_path):
        agent = _make_agent_with_mock_session(
            FAKE_CREDENTIAL, tmp_path, status=200, session_body='{"last_seen":1}'
        )
        # Build the same URL the heartbeat loop uses.
        result = self._run(
            agent._post_json(f"/api/v2/heartbeat/{FAKE_AGENT_ID}", {})
        )
        assert result is True
        assert _captured_header(agent._http_session) == FAKE_CREDENTIAL

    def test_metric_batch_upload_via_ingestor(self):
        """Ingestor.publish must include x-agent-token in the metrics request."""
        from agent_v2.ingestor import Ingestor

        cfg = _make_config()
        ingestor = Ingestor(server_url="http://localhost:9999", config=cfg)
        ingestor.session = _mock_session(
            202,
            json.dumps({"batch_id": "b-001", "accepted": "true"}),
        )

        ts = int(time.time() * 1000)
        batch = [
            {
                "metric_id": "cpu.total",
                "value": 50.0,
                "unit": "percent",
                "timestamp": ts,
                "host_id": FAKE_AGENT_ID,
            }
        ]
        asyncio.get_event_loop().run_until_complete(ingestor.publish(batch))
        token = _captured_header(ingestor.session)
        assert token == FAKE_CREDENTIAL


# ---------------------------------------------------------------------------
# Tests: enrollment_mode=none loads stored credential
# ---------------------------------------------------------------------------


class TestEnrollmentModeNone:
    """When ENROLLMENT_MODE=none the stored credential must still be loaded."""

    def test_stored_credential_loaded_when_mode_is_none(self, tmp_path, monkeypatch):
        """_prepare_credentials must set config.AGENT_CREDENTIAL from disk even
        when ENROLLMENT_MODE is 'none'."""
        import agent_v2.credentials as cred_module
        import agent_v2 as pkg

        # Point the credentials path to the temp dir.
        monkeypatch.setattr(
            cred_module,
            "CREDENTIALS_PATH",
            tmp_path / f"{FAKE_AGENT_ID}_netpulse_agent_credentials.json",
        )
        monkeypatch.setattr(cred_module, "CREDENTIALS_DIR", tmp_path)

        # Pre-write the credential file so the store finds it.
        cred_path = tmp_path / f"{FAKE_AGENT_ID}_netpulse_agent_credentials.json"
        cred_path.write_text(
            json.dumps(
                {
                    "host_id": FAKE_AGENT_ID,
                    "credential": FAKE_CREDENTIAL,
                    "saved_at": int(time.time() * 1000),
                }
            ),
            encoding="utf-8",
        )

        import agent_v2.config as cfg_module
        monkeypatch.setattr(cfg_module, "AGENT_ID", FAKE_AGENT_ID)
        monkeypatch.setattr(cfg_module, "ENROLLMENT_MODE", "none")
        monkeypatch.setattr(cfg_module, "AGENT_CREDENTIAL", "")
        monkeypatch.setattr(cfg_module, "SERVER_URL", "http://localhost:9999")

        from agent_v2.main import _prepare_credentials

        asyncio.get_event_loop().run_until_complete(_prepare_credentials())

        assert cfg_module.AGENT_CREDENTIAL == FAKE_CREDENTIAL

    def test_no_credential_file_logs_warning(self, tmp_path, monkeypatch, caplog):
        """When enrollment_mode=none and no credential file exists, a warning is logged."""
        import agent_v2.credentials as cred_module
        import agent_v2.config as cfg_module
        import logging

        monkeypatch.setattr(
            cred_module,
            "CREDENTIALS_PATH",
            tmp_path / f"{FAKE_AGENT_ID}_netpulse_agent_credentials.json",
        )
        monkeypatch.setattr(cred_module, "CREDENTIALS_DIR", tmp_path)
        monkeypatch.setattr(cfg_module, "AGENT_ID", FAKE_AGENT_ID)
        monkeypatch.setattr(cfg_module, "ENROLLMENT_MODE", "none")
        monkeypatch.setattr(cfg_module, "AGENT_CREDENTIAL", "")
        monkeypatch.setattr(cfg_module, "SERVER_URL", "http://localhost:9999")

        from agent_v2.main import _prepare_credentials

        with caplog.at_level(logging.WARNING):
            asyncio.get_event_loop().run_until_complete(_prepare_credentials())

        assert cfg_module.AGENT_CREDENTIAL == ""
        assert any("401" in r.message or "credential" in r.message.lower() for r in caplog.records)


# ---------------------------------------------------------------------------
# Tests: 401 handling
# ---------------------------------------------------------------------------


class TestAuthFailureHandling:
    """A 401 from the server must not be retried and must log a clear error."""

    def test_post_json_does_not_retry_on_401(self, tmp_path):
        agent = _make_agent_with_mock_session(
            FAKE_CREDENTIAL,
            tmp_path,
            status=401,
            session_body='{"detail":"agent authentication required"}',
        )
        result = asyncio.get_event_loop().run_until_complete(
            agent._post_json("/api/v2/interface", {"host_id": FAKE_AGENT_ID}, max_attempts=3)
        )
        assert result is False
        # Must be called exactly once — no retries.
        assert agent._http_session.post.call_count == 1

    def test_post_json_logs_clear_error_on_401(self, tmp_path):
        agent = _make_agent_with_mock_session(
            FAKE_CREDENTIAL,
            tmp_path,
            status=401,
            session_body='{"detail":"agent authentication required"}',
        )
        asyncio.get_event_loop().run_until_complete(
            agent._post_json("/api/v2/interface", {"host_id": FAKE_AGENT_ID})
        )
        # An error-level log must have been emitted containing the word "auth".
        error_calls = [str(c) for c in agent.logger.error.call_args_list]
        assert any("auth" in m.lower() or "credential" in m.lower() for m in error_calls)


# ---------------------------------------------------------------------------
# Tests: missing credential handling
# ---------------------------------------------------------------------------


class TestMissingCredential:
    """When no credential is available, _auth_headers emits a warning."""

    def test_missing_credential_warning(self, tmp_path):
        from agent_v2.core import Agent

        cfg = _make_config(AGENT_CREDENTIAL="")
        store = _make_credential_store(None, tmp_path)
        agent = object.__new__(Agent)
        agent.config = cfg
        agent.credential_store = store
        agent.logger = MagicMock()

        agent._auth_headers()

        agent.logger.warning.assert_called_once()

    def test_missing_credential_header_is_empty_string(self, tmp_path):
        """Even with no credential the header is included (empty), not omitted."""
        from agent_v2.core import Agent

        cfg = _make_config(AGENT_CREDENTIAL="")
        store = _make_credential_store(None, tmp_path)
        agent = object.__new__(Agent)
        agent.config = cfg
        agent.credential_store = store
        agent.logger = MagicMock()

        headers = agent._auth_headers()
        assert "x-agent-token" in headers
        assert headers["x-agent-token"] == ""
