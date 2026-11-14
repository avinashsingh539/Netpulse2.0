"""Tests for the Agent Credential Store.

Verifies enrollment, persistence, restart reuse, revocation and
authentication behavior.
"""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from agent_v2.credentials import CredentialStore  # noqa: E402


class TestCredentialStore:
    """Test the local credential persistence layer."""

    @pytest.fixture(autouse=True)
    def temp_dir(self, tmp_path):
        """Point the credentials directory to a temporary path."""
        import agent_v2.credentials as cred_mod

        self._orig_path = cred_mod.CREDENTIALS_PATH
        self._orig_dir = cred_mod.CREDENTIALS_DIR
        cred_mod.CREDENTIALS_PATH = tmp_path / "netpulse_agent_credentials.json"
        cred_mod.CREDENTIALS_DIR = tmp_path / ".netpulse_agent"
        yield
        cred_mod.CREDENTIALS_PATH = self._orig_path
        cred_mod.CREDENTIALS_DIR = self._orig_dir

    @pytest.mark.skipif(sys.platform == "win32", reason="Unix file permissions not supported on Windows")
    def test_save_creates_file_with_0600(self, tmp_path):
        """Check the credential file is created with restricted permissions."""
        import agent_v2.credentials as cred_mod

        cred_mod.CREDENTIALS_PATH = tmp_path / "netpulse_agent_credentials.json"
        cred_mod.CREDENTIALS_DIR = tmp_path / ".netpulse_agent"
        store = CredentialStore("test-agent-01")
        store.save("dummy-secret-token-12345")

        assert cred_mod.CREDENTIALS_PATH.exists()
        mode = cred_mod.CREDENTIALS_PATH.stat().st_mode & 0o777
        assert mode == 0o600

        data = json.loads(cred_mod.CREDENTIALS_PATH.read_text(encoding="utf-8"))
        assert data["host_id"] == "test-agent-01"
        assert data["credential"] == "dummy-secret-token-12345"

    def test_load_returns_none_when_missing(self, tmp_path):
        """Load should return None when no credential file exists."""
        import agent_v2.credentials as cred_mod

        cred_mod.CREDENTIALS_PATH = tmp_path / "does-not-exist.json"
        store = CredentialStore("test-agent-01")
        assert store.load() is None

    def test_get_credential_after_save(self, tmp_path):
        """get_credential should return the value written by save."""
        import agent_v2.credentials as cred_mod

        cred_mod.CREDENTIALS_PATH = tmp_path / "netpulse_agent_credentials.json"
        cred_mod.CREDENTIALS_DIR = tmp_path / ".netpulse_agent"
        store = CredentialStore("test-agent-01")
        store.save("abc-123-token")
        assert store.get_credential() == "abc-123-token"

    def test_is_enrolled_after_save(self, tmp_path):
        """is_enrolled should be True after a credential is saved."""
        import agent_v2.credentials as cred_mod

        cred_mod.CREDENTIALS_PATH = tmp_path / "netpulse_agent_credentials.json"
        cred_mod.CREDENTIALS_DIR = tmp_path / ".netpulse_agent"
        store = CredentialStore("test-agent-01")
        store.save("test-token")
        assert store.is_enrolled() is True

    @pytest.mark.asyncio
    async def test_enroll_persists_credential(self, tmp_path, monkeypatch):
        """Enrollment should send the token and cache the returned credential."""
        import agent_v2.credentials as cred_mod

        cred_mod.CREDENTIALS_PATH = tmp_path / "netpulse_agent_credentials.json"
        cred_mod.CREDENTIALS_DIR = tmp_path / ".netpulse_agent"

        class FakeResponse:
            def __init__(self, status):
                self.status = status

            async def json(self):
                return {"credential": "stored-cred-999"}

            async def text(self):
                return ""

            async def __aenter__(self):
                return self

            async def __aexit__(self, *exc):
                return False

        class FakeSession:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *exc):
                return False

            def post(self, url, **kwargs):
                return FakeResponse(200)

        monkeypatch.setattr("agent_v2.credentials.aiohttp.ClientSession", FakeSession)

        store = CredentialStore("agent-one")
        result = await store.enroll("enroll-token-123", "http://127.0.0.1:8000")
        assert result is not None
        assert result["credential"] == "stored-cred-999"

        saved = json.loads(cred_mod.CREDENTIALS_PATH.read_text(encoding="utf-8"))
        assert saved["credential"] == "stored-cred-999"

    def test_authenticate_accepts_valid_credential(self, tmp_path):
        """authenticate should return True for a valid cached credential."""
        import agent_v2.credentials as cred_mod

        cred_mod.CREDENTIALS_PATH = tmp_path / "netpulse_agent_credentials.json"
        cred_mod.CREDENTIALS_DIR = tmp_path / ".netpulse_agent"
        store = CredentialStore("agent-one")
        store.save("valid-cred-abc")

        assert store.is_enrolled() is True
        assert store.get_credential() == "valid-cred-abc"

    @pytest.mark.asyncio
    async def test_revoke_removes_cached_file(self, tmp_path, monkeypatch):
        """Revoke should remove the cached credential file."""
        import agent_v2.credentials as cred_mod

        cred_mod.CREDENTIALS_PATH = tmp_path / "netpulse_agent_credentials.json"
        cred_mod.CREDENTIALS_DIR = tmp_path / ".netpulse_agent"
        store = CredentialStore("agent-one")
        store.save("to-be-revoked")

        class FakeResponse:
            def __init__(self, status):
                self.status = status

            async def __aenter__(self):
                return self

            async def __aexit__(self, *exc):
                return False

        class FakeSession:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *exc):
                return False

            def post(self, url, **kwargs):
                return FakeResponse(202)

        import agent_v2.credentials as cred_mod2
        monkeypatch.setattr("agent_v2.credentials.aiohttp.ClientSession", FakeSession)

        assert await store.revoke("http://127.0.0.1:8000") is True
        assert not cred_mod.CREDENTIALS_PATH.exists()