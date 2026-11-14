"""HTTP ingestor with retries and store-and-forward.

Publishes batches to the V2 backend API. Uses exponential backoff and
stores data locally if the server is unavailable.
"""

import asyncio
import json
import logging
import time
from typing import Any

import aiohttp

from .config import VALID_METRIC_IDS


class Ingestor:
    """Sends batches to the backend API with retry and backoff."""

    def __init__(
        self,
        server_url: str,
        max_retries: int = 3,
        base_delay: int = 1,
        max_delay: int = 30,
        logger: logging.Logger = None,
        config: Any = None,
    ) -> None:
        self.server_url = server_url.rstrip("/")
        self.max_retries = max_retries
        self.base_delay = base_delay
        self.max_delay = max_delay
        self.logger = logger or logging.getLogger("agent_v2.ingestor")
        self.config = config or type("Config", (), {})()
        self.session: aiohttp.ClientSession | None = None
        self._stop = False
        self._task = None
        self._last_batch_id: str | None = None
        # Quarantine storage for malformed points
        self.quarantine: list[dict[str, Any]] = []

    def validate_point(self, point: dict[str, Any]) -> tuple[bool, str]:
        # Validate single point
        if not isinstance(point, dict):
            return False, 'not a dict'
        metric_id = point.get('metric_id')
        if not metric_id or metric_id not in VALID_METRIC_IDS:
            return False, f'invalid metric_id: {metric_id}'
        unit = point.get('unit')
        if unit not in ('percent', 'milliseconds', 'bytes_per_second', 'bytes', 'boolean', 'string', 'count'):
            return False, f'invalid unit: {unit}'
        value = point.get('value')
        if value is None or not isinstance(value, (int, float)):
            return False, f'invalid value: {value}'
        timestamp = point.get('timestamp')
        if timestamp is None or not isinstance(timestamp, (int, float)) or int(timestamp) < 0:
            return False, f'invalid timestamp: {timestamp}'
        if 'dimensions' in point and not isinstance(point['dimensions'], dict):
            return False, 'invalid dimensions: ' + str(point.get('dimensions'))
        return True, 'ok'

    def quarantine_point(self, point: dict[str, Any], reason: str) -> None:
        # Add point to quarantine
        self.quarantine.append({'point': point, 'reason': reason})
        self.logger.warning('Quarantined point: metric_id=%s reason=%s', point.get('metric_id', 'unknown'), reason)

    async def start(self) -> None:
        """Start an HTTP session for publishing."""
        self.session = aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=10),
            connector=aiohttp.TCPConnector(limit=1),
        )
        self.logger.info("Ingestor session opened to %s", self.server_url)

    async def stop(self) -> None:
        """Close the HTTP session."""
        self._stop = True
        if self.session and not self.session.closed:
            await self.session.close()
            self.logger.info("Ingestor session closed.")

    def payload(self, points: list[dict[str, Any]]) -> dict[str, Any]:
        """Build the payload matching the V2 ingest contract."""
        return {
            "host_id": self.config.AGENT_ID,
            "points": points,
        }

    def auth_headers(self) -> dict[str, str]:
        """Build HTTP headers including device credential for authentication.

        Sends x-agent-token whenever a credential is available, regardless of
        enrollment mode (the mode only controls re-enrollment, not auth).
        Never logs credential values.
        """
        headers = {"Content-Type": "application/json"}
        agent_credential = getattr(self.config, "AGENT_CREDENTIAL", None)
        if agent_credential:
            headers["x-agent-token"] = agent_credential
        return headers

    async def publish(self, batch: list[dict[str, Any]]) -> dict[str, Any] | None:
        """Publish a batch to the backend. Returns (accepted, batch_id) or None on failure."""
        if self._stop:
            return None

        if not batch:
            return None

        payload = batch if isinstance(batch, dict) and 'points' in batch else self.payload(batch)
        requirements = self.requirements(payload)
        if requirements is None:
            self.logger.warning("Payload rejected by requirements check")
            return None

        point_count = len(payload.get("points", []))
        self.logger.info(
            "publish_attempt host=%s points=%d",
            payload.get("host_id", "?"),
            point_count,
        )

        for attempt in range(self.max_retries):
            if self._stop:
                break

            try:
                if self.session is None or self.session.closed:
                    await self.start()

                headers = self.auth_headers()
                async with self.session.post(
                    f"{self.server_url}/api/v2/metrics",
                    json=payload,
                    headers=headers,
                ) as response:
                    if response.status == 202:
                        data = await response.json()
                        self._last_batch_id = data.get("batch_id")
                        self.logger.info(
                            "batch_accepted id=%s points=%d http_status=%d retry=%d",
                            data.get("batch_id"),
                            point_count,
                            response.status,
                            attempt,
                        )
                        return data.get("batch_id"), True
                    elif response.status == 401:
                        body = await response.text()
                        self.logger.error(
                            "publish_auth_failure http_status=%d retry=%d",
                            response.status,
                            attempt,
                        )
                        # Auth failures are not transient — don't retry.
                        return None
                    else:
                        body = await response.text()
                        self.logger.warning(
                            "publish_rejected http_status=%d retry=%d body=%s",
                            response.status,
                            attempt,
                            body[:200],
                        )

            except asyncio.TimeoutError:
                self.logger.warning(
                    "publish_timeout retry=%d/%d",
                    attempt + 1,
                    self.max_retries,
                )
            except aiohttp.ClientError as exc:
                self.logger.warning(
                    "publish_client_error retry=%d/%d error=%s",
                    attempt + 1,
                    self.max_retries,
                    exc,
                )
            except Exception as exc:
                self.logger.error("publish_unexpected_error error=%s", exc)

            if attempt < self.max_retries - 1:
                delay = min(self.base_delay * (2 ** attempt), self.max_delay)
                self.logger.info(
                    "publish_retry_backoff delay=%.1fs attempt=%d/%d",
                    delay,
                    attempt + 1,
                    self.max_retries,
                )
                await asyncio.sleep(delay)

        self.logger.error(
            "publish_failed_all_retries points=%d max_retries=%d",
            point_count,
            self.max_retries,
        )
        return None

    def requirements(self, payload: dict[str, Any]) -> bool:
        """Validate payload against V2 contract. Returns True if valid."""
        host_id = payload.get("host_id")
        if not host_id or not isinstance(host_id, str):
            self.logger.warning("Missing or invalid host_id in payload")
            return False

        if "points" not in payload:
            self.logger.warning("Missing 'points' key in payload")
            return False

        points = payload["points"]
        if not isinstance(points, list):
            self.logger.warning("Missing or invalid points array")
            return False

        for point in points:
            metric_id = point.get("metric_id")
            if not metric_id or metric_id not in VALID_METRIC_IDS:
                self.logger.warning("Invalid metric_id: %s", metric_id)
                return False
            if point.get("value") is None or point.get("unit") is None or point.get("timestamp") is None:
                self.logger.warning("Incomplete point: %s", point)
                return False

        self.logger.debug("Payload validated: %d points", len(points))
        return True

