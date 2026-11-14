"""Probe collector for gateway reachability, DNS, internet and latency."""

import os
import re
import socket
import subprocess
import time
from typing import Any

from .base import BaseCollector


class ProbeMetric:
    """Compatibility value object for integrations importing probe metrics."""

    def __init__(self, metric_id: str, value: float | None, unit: str, timestamp: int, host_id: str) -> None:
        self.metric_id = metric_id
        self.value = value
        self.unit = unit
        self.timestamp = timestamp
        self.host_id = host_id

    def dict(self) -> dict[str, Any]:
        return {
            "metric_id": self.metric_id, "value": self.value, "unit": self.unit,
            "timestamp": self.timestamp, "host_id": self.host_id,
        }


class ProbeCollector(BaseCollector):
    METRIC_ID_GATEWAY = "probe.gateway"
    METRIC_ID_DNS = "probe.dns"
    METRIC_ID_LATENCY = "probe.latency"
    METRIC_ID_LOSS = "probe.loss"
    METRIC_ID_INTERNET = "internet.check"

    UNIT_BOOL = "boolean"
    UNIT_PERCENT = "percent"
    UNIT_MILLISECONDS = "milliseconds"

    def collect(self) -> list[dict[str, Any]]:
        """Collect lightweight connectivity signals without raising to scheduler."""
        timestamp = int(time.time() * 1000)
        gateway = os.getenv("NETPULSE_PROBE_GATEWAY") or self._get_default_gateway()
        target = gateway or "1.1.1.1"
        points: list[dict[str, Any]] = []

        latency = self._ping(target, timeout=2)
        points.append(self._build_metric(
            self.METRIC_ID_GATEWAY, int(latency is not None) if gateway else None, self.UNIT_BOOL,
            timestamp=timestamp,
            dimensions={"target": target},
        ))
        points.append(self._build_metric(
            self.METRIC_ID_DNS, int(self._resolve("example.com")), self.UNIT_BOOL,
            timestamp=timestamp, dimensions={"target": "example.com"},
        ))
        points.append(self._build_metric(
            self.METRIC_ID_LATENCY,
            round(latency * 1000, 2) if latency is not None else None,
            self.UNIT_MILLISECONDS, timestamp=timestamp, dimensions={"target": target},
        ))
        success_ratio = self._ping_success_ratio(target, count=4, timeout=2)
        points.append(self._build_metric(
            self.METRIC_ID_LOSS,
            round((1 - success_ratio) * 100, 2) if success_ratio is not None else None,
            self.UNIT_PERCENT, timestamp=timestamp, dimensions={"target": target},
        ))
        external_host = os.getenv("NETPULSE_EXTERNAL_HOST", "1.1.1.1")
        external_port = int(os.getenv("NETPULSE_EXTERNAL_PORT", "443"))
        points.append(self._build_metric(
            self.METRIC_ID_INTERNET,
            int(self._check_internet(external_host, port=external_port, timeout=3)), self.UNIT_BOOL,
            timestamp=timestamp, dimensions={"target": f"{external_host}:{external_port}"},
        ))
        return points

    @staticmethod
    def _get_default_gateway() -> str | None:
        """Discover default gateway instead of relying on a machine-specific IP."""
        try:
            if os.name == "nt":
                result = subprocess.run(
                    ["route", "print", "-4"], capture_output=True, text=True,
                    timeout=3, check=False,
                )
                for line in result.stdout.splitlines():
                    fields = line.split()
                    if len(fields) >= 4 and fields[:2] == ["0.0.0.0", "0.0.0.0"]:
                        if fields[2] != "0.0.0.0":
                            return fields[2]
            else:
                result = subprocess.run(
                    ["ip", "route", "show", "default"], capture_output=True,
                    text=True, timeout=3, check=False,
                )
                match = re.search(r"\bdefault via ([0-9.]+)", result.stdout)
                if match:
                    return match.group(1)
        except (OSError, subprocess.SubprocessError):
            return None
        return None

    @staticmethod
    def _ping(target: str, timeout: int = 2) -> float | None:
        """Return round-trip latency in seconds; None means no ping response."""
        try:
            if os.name == "nt":
                command = ["ping", "-n", "1", "-w", str(timeout * 1000), target]
            else:
                command = ["ping", "-c", "1", "-W", str(timeout), target]
            result = subprocess.run(
                command, capture_output=True, text=True,
                timeout=timeout + 1, check=False,
            )
            if result.returncode != 0:
                return None
            match = re.search(r"time[=<]\s*([0-9]+(?:\.[0-9]+)?)\s*ms", result.stdout, re.IGNORECASE)
            if match:
                return float(match.group(1)) / 1000
            if re.search(r"time<1\s*ms", result.stdout, re.IGNORECASE):
                return 0.0005
        except (OSError, subprocess.SubprocessError):
            return None
        return None

    @staticmethod
    def _ping_success_ratio(target: str, count: int = 4, timeout: int = 2) -> float | None:
        """Return successful replies / sent pings in the range 0..1."""
        try:
            if os.name == "nt":
                command = ["ping", "-n", str(count), "-w", str(timeout * 1000), target]
            else:
                command = ["ping", "-c", str(count), "-W", str(timeout), target]
            result = subprocess.run(
                command, capture_output=True, text=True,
                timeout=(timeout + 1) * count, check=False,
            )
            output = result.stdout + result.stderr
            if os.name == "nt":
                match = re.search(r"Received\s*=\s*(\d+)", output, re.IGNORECASE)
            else:
                match = re.search(r"(\d+)\s+received", output, re.IGNORECASE)
            if match:
                return min(1.0, int(match.group(1)) / count)
            return 1.0 if result.returncode == 0 else 0.0
        except (OSError, subprocess.SubprocessError):
            return None

    @staticmethod
    def _resolve(hostname: str) -> bool:
        try:
            socket.getaddrinfo(hostname, None, type=socket.SOCK_STREAM)
            return True
        except OSError:
            return False

    @staticmethod
    def _check_internet(host: str = "1.1.1.1", port: int = 443, timeout: int = 3) -> bool:
        """Check TCP reachability of a configurable external endpoint (default TCP/443)."""
        try:
            with socket.create_connection((host, port), timeout=timeout):
                return True
        except OSError:
            return False
