"""Minimal dashboard authentication for browser clients."""

import os
import secrets
import time
from typing import Optional

_SESSIONS: dict[str, dict[str, float]] = {}

DASHBOARD_TOKEN = os.getenv("NETPULSE_DASHBOARD_TOKEN", "")
SESSION_TTL_SECONDS = int(os.getenv("NETPULSE_DASHBOARD_SESSION_TTL_SECONDS", "3600"))


def require_dashboard_token(x_dashboard_token: str | None = None) -> None:
    if not x_dashboard_token or not _is_valid_session(x_dashboard_token):
        from fastapi import HTTPException
        raise HTTPException(status_code=401, detail="Invalid or missing dashboard session")


def authenticate_dashboard(provided_token: str) -> str | None:
    # Read the current environment as well as the import-time default so that
    # dotenv loaders and embedded deployments can configure secrets safely.
    server_secret = (
        os.getenv("NETPULSE_DASHBOARD_TOKEN")
        or DASHBOARD_TOKEN
        or os.getenv("NETPULSE_AGENT_TOKEN", "")
    )
    if not server_secret:
        return None
    if not secrets.compare_digest(provided_token, server_secret):
        return None
    session_token = secrets.token_urlsafe(32)
    _SESSIONS[session_token] = {"created_at": time.time(), "ttl": SESSION_TTL_SECONDS}
    _purge_expired()
    return session_token


def _is_valid_session(session_token: str) -> bool:
    session = _SESSIONS.get(session_token)
    if not session:
        return False
    if time.time() - session["created_at"] > session["ttl"]:
        _SESSIONS.pop(session_token, None)
        return False
    return True


def _purge_expired() -> None:
    now = time.time()
    expired = [key for key, value in _SESSIONS.items() if now - value["created_at"] > value["ttl"]]
    for key in expired:
        _SESSIONS.pop(key, None)


def active_session_count() -> int:
    _purge_expired()
    return len(_SESSIONS)


async def generate_device_credential(host_id: str, db=None) -> str:
    import aiosqlite, hashlib
    from pathlib import Path
    credential = secrets.token_urlsafe(32)
    credential_hash = hashlib.sha256(credential.encode()).hexdigest()
    now_ms = int(time.time() * 1000)
    _owns_connection = db is None
    if _owns_connection:
        db = await aiosqlite.connect(str(Path(__file__).resolve().parent.parent / "netpulse2.db"))
    try:
        # Re-enrollment rotates credentials: revoke prior active credentials
        # before issuing the new high-entropy device token.
        await db.execute(
            "UPDATE device_credentials SET revoked=1, revoked_at=?, updated_at=? "
            "WHERE host_id=? AND revoked=0",
            (now_ms, now_ms, host_id),
        )
        await db.execute(
            "INSERT INTO device_credentials(host_id, credential_hash, created_at, updated_at, revoked, revoked_at) "
            "VALUES (?, ?, ?, ?, 0, NULL)",
            (host_id, credential_hash, now_ms, now_ms),
        )
        await db.commit()
        return credential
    finally:
        if _owns_connection:
            await db.close()


async def validate_device_credential(host_id: str, credential: str, db=None) -> bool:
    import aiosqlite, hashlib
    from pathlib import Path
    credential_hash = hashlib.sha256(credential.encode()).hexdigest()
    _owns_connection = db is None
    if _owns_connection:
        db = await aiosqlite.connect(str(Path(__file__).resolve().parent.parent / "netpulse2.db"))
    try:
        cursor = await db.execute(
            "SELECT revoked FROM device_credentials WHERE host_id=? AND credential_hash=?",
            (host_id, credential_hash),
        )
        row = await cursor.fetchone()
        if row is None:
            return False
        return row[0] == 0
    finally:
        if _owns_connection:
            await db.close()


async def revoke_device_credential(host_id: str, db=None) -> bool:
    import aiosqlite
    from pathlib import Path
    _owns_connection = db is None
    if _owns_connection:
        db = await aiosqlite.connect(str(Path(__file__).resolve().parent.parent / "netpulse2.db"))
    try:
        now_ms = int(time.time() * 1000)
        cursor = await db.execute(
            "UPDATE device_credentials SET revoked=1, revoked_at=? WHERE host_id=? AND revoked=0",
            (now_ms, host_id),
        )
        await db.commit()
        return cursor.rowcount > 0
    finally:
        if _owns_connection:
            await db.close()


# Agent enrollment
import hashlib


def _get_enrollment_token_secret() -> str:
    return os.getenv("NETPULSE_ENROLLMENT_TOKEN_SECRET", "")


def generate_enrollment_token(host_id: str, max_uses: int = 1, ttl_hours: int = 24) -> tuple:
    if not _get_enrollment_token_secret():
        raise ValueError("NETPULSE_ENROLLMENT_TOKEN_SECRET must be set")
    plain_token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(plain_token.encode()).hexdigest()
    expires_at = int(time.time()) + (ttl_hours * 3600)
    return plain_token, token_hash


async def validate_enrollment_token(token: str, host_id: str = None, db=None) -> dict | None:
    """Atomically consume one allowed use of an enrollment token."""
    if not _get_enrollment_token_secret():
        return None
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    import aiosqlite
    from pathlib import Path
    _owns_connection = db is None
    if _owns_connection:
        db = await aiosqlite.connect(str(Path(__file__).resolve().parent.parent / "netpulse2.db"))
    try:
        # Serialize validation and consumption so concurrent requests cannot
        # both redeem the final use of a one-time token.
        await db.execute("BEGIN IMMEDIATE")
        cursor = await db.execute(
            "SELECT * FROM enrollment_tokens WHERE token_hash=? AND used_at IS NULL "
            "AND expires_at>? AND use_count<max_uses",
            (token_hash, int(time.time())),
        )
        row = await cursor.fetchone()
        if row is None or (host_id and row[2] != host_id):
            await db.rollback()
            return None

        now = int(time.time())
        cursor = await db.execute(
            "UPDATE enrollment_tokens SET use_count=use_count+1, "
            "used_at=CASE WHEN use_count+1>=max_uses THEN ? ELSE NULL END "
            "WHERE id=? AND used_at IS NULL AND use_count<max_uses AND expires_at>?",
            (now, row[0], now),
        )
        if cursor.rowcount != 1:
            await db.rollback()
            return None
        await db.commit()

        use_count = int(row[7]) + 1
        max_uses = int(row[6])
        used_at = now if use_count >= max_uses else None
        return {
            "id": row[0], "token_hash": row[1], "host_id": row[2],
            "created_at": row[3], "expires_at": row[4], "used_at": used_at,
            "max_uses": max_uses, "use_count": use_count, "is_valid": True,
        }
    finally:
        if _owns_connection:
            await db.close()
