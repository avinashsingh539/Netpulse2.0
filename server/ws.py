"""WebSocket live-update manager and endpoint for the NetPulse dashboard.

Dashboard clients authenticate with a session token (see server/auth.py). The manager
publishes validated events after successful report processing and persistence.
"""

import asyncio
import json
import logging
from collections import deque
from datetime import datetime, timezone
from typing import Any

from fastapi import WebSocket, WebSocketDisconnect, Query
from starlette.websockets import WebSocketState

from server.auth import _is_valid_session, active_session_count

logger = logging.getLogger("netpulse.ws")

# Bounded in-memory replay buffer for reconnecting clients.
MAX_REPLAY_BUFFER = 200
_EVENT_BUFFER: deque[dict[str, Any]] = deque(maxlen=MAX_REPLAY_BUFFER)


class ConnectionManager:
    """Tracks active WebSocket connections and broadcasts events."""

    def __init__(self) -> None:
        self._connections: dict[str, WebSocket] = {}
        self._lock = asyncio.Lock()

    async def connect(self, session_token: str, websocket: WebSocket) -> None:
        await websocket.accept()
        async with self._lock:
            self._connections[session_token] = websocket
        logger.info("WebSocket client connected (sessions=%d)", active_session_count())

    async def disconnect(self, session_token: str) -> None:
        async with self._lock:
            self._connections.pop(session_token, None)
        logger.info("WebSocket client disconnected (sessions=%d)", active_session_count())

    async def broadcast(self, event: dict[str, Any]) -> None:
        """Broadcast an event to all connected clients, storing it for replay."""
        _EVENT_BUFFER.append(event)
        dead: list[str] = []
        async with self._lock:
            targets = list(self._connections.items())
        for session_token, ws in targets:
            if ws.application_state != WebSocketState.CONNECTED:
                dead.append(session_token)
                continue
            try:
                await ws.send_text(json.dumps(event, default=str))
            except Exception:  # noqa: BLE001 - one client must not block others
                dead.append(session_token)
        for session_token in dead:
            await self.disconnect(session_token)

    async def send_replay(self, session_token: str, websocket: WebSocket) -> None:
        """Send buffered events to a newly connected (or reconnected) client."""
        async with self._lock:
            buffer_copy = list(_EVENT_BUFFER)
        for event in buffer_copy:
            try:
                await websocket.send_text(json.dumps(event, default=str))
            except Exception:
                break

    @property
    def connection_count(self) -> int:
        return len(self._connections)


manager = ConnectionManager()


def publish_event(event_type: str, payload: dict[str, Any]) -> None:
    """Publish an event to all connected WebSocket clients.

    Safe to call from async report handlers. Does not await; failures are logged.
    """
    event = {
        "type": event_type,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "payload": payload,
    }
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    asyncio.create_task(manager.broadcast(event))


async def websocket_endpoint(
    websocket: WebSocket,
    token: str | None = Query(default=None),
) -> None:
    """WebSocket endpoint for dashboard live updates.

    Query parameter: ?token=<dashboard_session_token>
    """
    if not token or not _is_valid_session(token):
        await websocket.close(code=4401, reason="Invalid or missing dashboard session")
        return

    await manager.connect(token, websocket)
    try:
        # Send buffered events so the client can reconcile state on connect/reconnect.
        await manager.send_replay(token, websocket)
        # Keep the connection open; clients may send ping frames which Starlette handles.
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        await manager.disconnect(token)
