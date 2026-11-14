"""Disk collector - volume usage and I/O."""

import logging
from typing import Any

from .base import BaseCollector

import psutil


class DiskMetric:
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


class DiskCollector(BaseCollector):
    """Collect disk volume usage and I/O."""

    METRIC_ID_USAGE = "disk.used_pct"
    METRIC_ID_BYTES = "disk.bytes"
    METRIC_ID_IO_READ = "disk.io_read"
    METRIC_ID_IO_WRITE = "disk.io_write"
    UNIT_PERCENT = "percent"
    UNIT_BYTES = "bytes"

    def collect(self) -> list[dict[str, Any]]:
        """Collect disk usage and I/O metrics. Never raises."""
        points = []

        try:
            disk_partitions = psutil.disk_partitions(all=False)
        except Exception as exc:
            self._log_error(exc, "disk.partitions")
            return points

        for partition in disk_partitions:
            try:
                usage = psutil.disk_usage(partition.mountpoint)

                # Percentage used
                used_pct = (usage.used / usage.total) * 100 if usage.total > 0 else 0
                points.append(self._build_metric(
                    self.METRIC_ID_USAGE,
                    round(used_pct, 2),
                    self.UNIT_PERCENT,
                    dimensions={"mountpoint": partition.mountpoint},
                ))

                # Total disk space (bytes, matching the V2 unit contract)
                points.append(self._build_metric(
                    self.METRIC_ID_BYTES,
                    float(usage.total),
                    self.UNIT_BYTES,
                    dimensions={"mountpoint": partition.mountpoint},
                ))
            except Exception as exc:
                self._log_error(exc, f"disk.usage.{partition.mountpoint}")

        # Disk I/O (cumulative since boot)
        try:
            io = psutil.disk_io_counters()
            if io is not None:
                points.append(self._build_metric(self.METRIC_ID_IO_READ, io.read_bytes, self.UNIT_BYTES))
                points.append(self._build_metric(self.METRIC_ID_IO_WRITE, io.write_bytes, self.UNIT_BYTES))
        except Exception as exc:
            self._log_error(exc, "disk.io")

        return points

    def collect_partitions(self) -> list[dict[str, Any]]:
        """Return disk partition inventory records for upsert to /api/v2/disk-partition."""
        partitions: list[dict[str, Any]] = []
        try:
            disk_partitions = psutil.disk_partitions(all=False)
        except Exception as exc:
            self._log_error(exc, "disk.partitions")
            return partitions

        for partition in disk_partitions:
            try:
                usage = psutil.disk_usage(partition.mountpoint)
                total = usage.total
                used = usage.used
                free = usage.free
                used_pct = round((used / total) * 100, 2) if total > 0 else 0.0
                partitions.append(
                    {
                        "device": partition.device,
                        "mountpoint": partition.mountpoint,
                        "fs_type": partition.fstype,
                        "total_bytes": int(total),
                        "free_bytes": int(free),
                        "used_bytes": int(used),
                        "used_pct": used_pct,
                        "read_only": False,
                    }
                )
            except Exception as exc:
                self._log_error(exc, f"disk.partition.{partition.mountpoint}")
        return partitions