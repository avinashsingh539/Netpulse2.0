"""Base class for all collectors.

Each collector must implement collect() and return a list of (metric_id, value, unit)
tuples. The base class handles logging and error isolation.
"""

import logging
from datetime import datetime, timezone
from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class Metric(Protocol):
    """Metric point protocol."""

    metric_id: str
    value: float | None
    unit: str
    timestamp: int
    host_id: str


class BaseCollector:
    """Base class for all collectors.

    Attributes:
        agent_id: Agent identifier
        logger: Logger for this collector
        host_alias: Short hostname alias
    """

    def __init__(self, agent_id: str = "pc-dev-01", logger: logging.Logger = None) -> None:
        self.agent_id = agent_id
        self.logger = logger or logging.getLogger(f"agent_v2.collector.{self.__class__.__name__}")

    def collect(self) -> list[dict[str, Any]]:
        """Collect data and return a list of metric points.

        Each point is a dict with: metric_id, value, unit, timestamp, host_id.
        Override this method in concrete collectors.
        """
        raise NotImplementedError("Subclasses must implement collect()")

    def _build_metric(
        self,
        metric_id: str,
        value: float | None,
        unit: str,
        timestamp: int | None = None,
        host_id: str | None = None,
        dimensions: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """Build a metric point dict."""
        if timestamp is None:
            timestamp = int(datetime.now(timezone.utc).timestamp() * 1000)
        if host_id is None:
            host_id = self.agent_id

        dims = dict(dimensions or {})
        return {
            "metric_id": metric_id,
            "value": value,
            "unit": unit,
            "timestamp": timestamp,
            "host_id": host_id,
            "dimensions": dims,
        }

    def _is_valid_value(self, value: Any) -> bool:
        """Check if a value is usable for a metric point."""
        if value is None:
            return False
        if isinstance(value, (int, float)):
            return True
        return False

    def _log_error(self, exc: Exception, context: str = "") -> None:
        self.logger.error("Collector error: %s", exc, exc_info=True)