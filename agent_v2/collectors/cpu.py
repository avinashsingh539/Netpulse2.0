"""CPU collector - total CPU and per-core usage."""

import logging
from typing import Any

from .base import BaseCollector

import psutil


class CPUMetric:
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


class CPUCollector(BaseCollector):
    """Collect total and per-core CPU usage."""

    METRIC_ID_TOTAL = "cpu.total"
    METRIC_ID_CORE = "cpu.core"
    UNIT_PERCENT = "percent"

    def __init__(self, agent_id: str = "pc-dev-01", logger: logging.Logger = None) -> None:
        super().__init__(agent_id, logger)
        self._cpu_count: int | None = None

    def collect(self) -> list[dict[str, Any]]:
        """Collect CPU usage metrics. Never raises."""
        points = []

        try:
            if psutil.cpu_count() is not None:
                self._cpu_count = psutil.cpu_count()
        except Exception as exc:
            self._log_error(exc, "cpu.cpu_count")

        try:
            # Total CPU usage
            total_percent = psutil.cpu_percent(interval=0.1)
            points.append(self._build_metric(self.METRIC_ID_TOTAL, round(total_percent, 2), self.UNIT_PERCENT))
        except Exception as exc:
            self._log_error(exc, "cpu.percent")

        # psutil.cpu_percent(percpu=True) returns one utilization value per
        # logical CPU. cpu_times_percent() returns time categories, not cores.
        try:
            per_core = psutil.cpu_percent(interval=0.1, percpu=True)
            for core_index, utilization in enumerate(per_core):
                points.append(self._build_metric(
                    self.METRIC_ID_CORE,
                    round(utilization, 2),
                    self.UNIT_PERCENT,
                    dimensions={"core": str(core_index)},
                ))
        except Exception as exc:
            self._log_error(exc, "cpu.per_core")

        return points