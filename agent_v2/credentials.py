"""Agent credential persistence and device enrollment.

Responsibilities:
- Enroll with the backend using a one-time enrollment token.
- Store the device credential for reuse across restarts.
- Handle revoked or invalid credentials safely.
- Never log or print the credential value.
"""

import hashlib
import json
import logging
import os
import secrets
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import aiohttp

from .config import ENROLLMENT_MODE, PROJECT_ROOT

CREDENTIALS_FILENAME = "netpulse_agent_credentials.json"
CREDENTIALS_DIR = PROJECT_ROOT / ".netpulse_agent"
CREDENTIALS_PATH = CREDENTIALS_DIR / CREDENTIALS_FILENAME


class CredentialStore:
    """Persist and reuse agent device credentials.

    On first registration the agent calls the backend with its enrollment token,
    receives a device credential, and stores it in a per-user credential file with
    0600 permissions. On subsequent restarts the stored credential is reused
    automatically.
    """


    # ------------------------------------------------------------------
    # Enrollment
    # ------------------------------------------------------------------

    async def enroll(self, enrollment_token: str, server_url: str) -> dict | None:
        """Exchange an enrollment token for a device credential.

        Args:
            enrollment_token: One-time token issued from the backend.
            server_url: Base URL of the V2 backend.

        Returns:
            Dict with credential on success, None on failure.
        """
        url = f"{server_url.rstrip('/')}/api/v2/enroll"
        payload = {
            "host_id": self.agent_id,
            "hostname": self.agent_id,
            "enrollment_token": enrollment_token,
        }
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(url, json=payload) as response:
                    if response.status != 200:
                        text = await response.text()
                        self.logger.warning("Enrollment failed %s: %s", response.status, text)
                        return None
                    data = await response.json()
                    credential = data.get("credential")
                    if not credential:
                        self.logger.error("No credential returned from enrollment")
                        return None
                    self.save(credential)
                    self.logger.info("Agent enrolled: %s", self.agent_id)
                    return data
        except aiohttp.ClientError as exc:
            self.logger.error("Enrollment request failed: %s", exc)
            return None
        except Exception as exc:  # pragma: no cover - defensive
            self.logger.error("Unexpected enrollment error: %s", exc)
            return None

    async def authenticate(self, token: str, server_url: str) -> bool:
        """Validate a device credential against the backend.

        Returns True if the credential is valid and not revoked.
        """
        url = f"{server_url.rstrip('/')}/api/v2/ingest"
        payload = {"host_id": self.agent_id, "points": []}
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(url, json=payload, headers={"x-agent-token": token}) as response:
                    return response.status == 202
        except aiohttp.ClientError:
            return False

    async def revoke(self, server_url: str) -> bool:
        """Revoke the locally cached device credential."""
        if self._cache is None:
            self.load()
        if not self._cache or "credential" not in self._cache:
            self.logger.warning("No credential to revoke")
            return False
        credential = self._cache["credential"]
        url = f"{server_url.rstrip('/')}/api/v2/enroll/{self.agent_id}/revoke"
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    url,
                    headers={"x-agent-token": credential},
                ) as response:
                    if response.status in (200, 202):
                        self._cache = None
                        self._credentials_path.unlink(missing_ok=True)
                        self.logger.info("Credential revoked for %s", self.agent_id)
                        return True
                    text = await response.text()
                    self.logger.warning("Revoke failed %s: %s", response.status, text)
                    return False
        except aiohttp.ClientError as exc:
            self.logger.error("Revoke request failed: %s", exc)
            return False
    def __init__(self, agent_id: str = None, logger: logging.Logger = None):
        self.logger = logger or logging.getLogger("agent_v2.credentials")
        self.agent_id = agent_id or os.getenv("NETPULSE_AGENT_ID", "agent-local-01")
        self._cache: dict[str, Any] | None = None
        # Per-agent credential location. Defaults to the module-level path so
        # callers (tests, main.py) can override it before construction to keep
        # each agent's credential in its own file (no cross-agent overwrite).
        self._credentials_path = CREDENTIALS_PATH
        self._credentials_dir = CREDENTIALS_DIR

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def load(self) -> dict[str, Any] | None:
        """Load the cached credential from disk. Returns None if absent."""
        if self._cache is not None:
            return self._cache
        if not self._credentials_path.exists():
            return None
        try:
            raw = self._credentials_path.read_text(encoding="utf-8")
            self._cache = json.loads(raw)
            return self._cache
        except (json.JSONDecodeError, OSError) as exc:
            self.logger.warning(
                "Unable to read credential file %s: %s", self._credentials_path, exc
            )
            return None

    def save(self, credential: str) -> None:
        """Persist a credential only after restricting file access.

        Windows uses a current-user-only DACL (pywin32, or icacls fallback).
        Unix-like systems use mode 0600. If protection cannot be applied, the
        credential file is removed and startup fails closed.
        """
        payload = {
            "host_id": self.agent_id,
            "credential": credential,
            "saved_at": int(__import__("time").time() * 1000),
        }
        self._credentials_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        temporary_path = self._credentials_path.with_suffix(self._credentials_path.suffix + ".tmp")
        try:
            temporary_path.write_text(json.dumps(payload), encoding="utf-8")
            self._secure_file(temporary_path)
            os.replace(temporary_path, self._credentials_path)
            # Verify that the final path retains the restricted permissions.
            self._secure_file(self._credentials_path)
            self._cache = payload
        except Exception as exc:
            for candidate in (temporary_path, self._credentials_path):
                try:
                    candidate.unlink(missing_ok=True)
                except OSError:
                    pass
            self._cache = None
            raise OSError(
                f"Unable to securely store the agent credential at {self._credentials_path}"
            ) from exc

    @staticmethod
    def _secure_file(path: Path) -> None:
        """Apply restrictive OS permissions; never substitute hidden-file flags."""
        if sys.platform == "win32":
            try:
                import win32con
                import win32security
                import win32api

                username = win32api.GetUserNameEx(win32api.NameSamCompatible)
                sid = win32security.LookupAccountName(None, username)[0]
                dacl = win32security.ACL()
                dacl.AddAccessAllowedAce(
                    win32security.ACL_REVISION,
                    sid,
                    win32con.FILE_ALL_ACCESS | win32con.DELETE,
                )
                security = win32security.GetFileSecurity(
                    str(path), win32security.DACL_SECURITY_INFORMATION
                )
                security.SetSecurityDescriptorDacl(1, dacl, 0)
                win32security.SetFileSecurity(
                    str(path), win32security.DACL_SECURITY_INFORMATION, security
                )
                return
            except ImportError:
                # Standard Windows installations have icacls even without pywin32.
                username = os.environ.get("USERNAME")
                domain = os.environ.get("USERDOMAIN")
                if not username:
                    raise OSError("Cannot determine the current Windows user for credential ACL")
                principal = f"{domain}\\{username}" if domain else username
                result = subprocess.run(
                    ["icacls", str(path), "/inheritance:r", "/grant:r", f"{principal}:(F)"],
                    capture_output=True,
                    text=True,
                    timeout=10,
                    check=False,
                )
                if result.returncode != 0:
                    raise OSError(f"icacls failed to restrict credential permissions: {result.stderr.strip()}")
                return
            except Exception as exc:
                if isinstance(exc, OSError):
                    raise
                raise OSError("Unable to apply a restrictive Windows credential ACL") from exc

        os.chmod(path, 0o600)
        mode = path.stat().st_mode & 0o777
        if mode != 0o600:
            raise OSError(f"Credential file permissions are too broad: {oct(mode)}")

    def get_credential(self) -> str | None:
        """Return a previously stored credential."""
        if self._cache is None:
            self.load()
        return self._cache.get("credential") if self._cache else None

    def is_enrolled(self) -> bool:
        """Check whether a credential is already cached."""
        return self.get_credential() is not None