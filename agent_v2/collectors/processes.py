"""Process collector - PID, process name, CPU, memory, threads."""

import logging
import time
from typing import Any

import psutil

from .base import BaseCollector


class ProcessMetric:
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


class ProcessCollector(BaseCollector):
    """Collect snapshot of top N processes by CPU usage."""

    # Process metrics are collected as snapshots, not individual time-series points

    UNIT_PERCENT = "percent"
    UNIT_BYTES = "bytes"
    UNIT_COUNT = "count"
    UNIT_STRING = "string"

    def __init__(self, agent_id: str = "pc-dev-01", logger: logging.Logger = None) -> None:
        super().__init__(agent_id, logger)
        self.top_n = 10

    def set_top_n(self, n: int) -> None:
        self.top_n = n

    def collect(self) -> list[dict[str, Any]]:
        """Collect snapshot of top processes. Never raises."""
        snapshots = []
        timestamp = int(time.time() * 1000)

        try:
            processes = []
            for proc in psutil.process_iter(["pid", "name", "cpu_percent", "memory_info", "num_threads", "create_time"]):
                try:
                    processes.append(proc.info)
                except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                    continue

            # Sort by CPU percent and take top N
            processes.sort(key=lambda p: (p.get("cpu_percent") or 0), reverse=True)
            top = processes[:self.top_n]

            for proc in top:
                pid = proc.get("pid")
                name = proc.get("name") or "unknown"
                cpu_pct = proc.get("cpu_percent") or 0
                mem_bytes = proc.get("memory_info")
                mem_value = mem_bytes.rss if mem_bytes else 0
                threads = proc.get("num_threads") or 0
                start_time = proc.get("create_time") or 0

                snapshots.append({
                    "host_id": self.agent_id,
                    "pid": pid,
                    "name": name,
                    "cpu_pct": round(cpu_pct, 2),
                    "mem_bytes": mem_value,
                    "threads": threads,
                    "start_time": int(start_time * 1000),
                    "timestamp": timestamp,
                })
        except Exception as exc:
            self._log_error(exc, "process.collect")

        return snapshots