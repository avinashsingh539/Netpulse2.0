"""Memory collector - RAM and swap usage."""

import logging
from typing import Any

from .base import BaseCollector

import psutil


class MemoryMetric:
    """Dataclass-like metric representation."""

    def __init__(self, metric_id: str, value: float | None, unit: str, timestamp: int, host_id: str) -> None:
        self.metric_id = metric_id
        self.value = value
        self.unit = unit
        self.timestamp = timestamp
        self.host_id = host_id

    def dict(self) -> dict[str, Any]:
        return {
            "metric_id": self.metric_id,
            "value": self.value,
            "unit": self.unit,
            "timestamp": self.timestamp,
            "host_id": self.host_id,
        }


class MemoryCollector(BaseCollector):
    """Collect RAM and swap usage."""

    METRIC_ID_RAM_USED = "mem.used_pct"
    METRIC_ID_RAM_TOTAL = "mem.total"
    METRIC_ID_SWAP_USED = "mem.swap.used"
    UNIT_PERCENT = "percent"
    UNIT_BYTES = "bytes"

    def collect(self) -> list[dict[str, Any]]:
        """Collect memory metrics. Never raises."""
        points = []

        try:
            vm = psutil.virtual_memory()
            remaining = vm
        except Exception as exc:
            self._log_error(exc, "memory.virtual")
            return points

        try:
            # RAM usage percentage
            used_pct = (remaining.used / remaining.total) * 100 if remaining.total > 0 else 0
            points.append(self._build_metric(self.METRIC_ID_RAM_USED, round(used_pct, 2), self.UNIT_PERCENT))
        except Exception as exc:
            self._log_error(exc, "memory.ram.percent")

        try:
            # Total RAM (bytes, matching the V2 unit contract)
            points.append(self._build_metric(self.METRIC_ID_RAM_TOTAL, float(remaining.total), self.UNIT_BYTES))
        except Exception as exc:
            self._log_error(exc, "memory.ram.total")

        # Swap (optional - graceful if unavailable)
        try:
            swap = psutil.swap_memory()
            swap_used_pct = (swap.used / swap.total) * 100 if swap.total > 0 else 0
            points.append(self._build_metric(self.METRIC_ID_SWAP_USED, round(swap_used_pct, 2), self.UNIT_PERCENT))
        except Exception as exc:
            self._log_error(exc, "memory.swap.percent")

        return points