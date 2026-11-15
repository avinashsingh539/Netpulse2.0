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
        detected_gateway, interface_name, interface_ip = self._get_default_route()
        gateway = os.getenv("NETPULSE_PROBE_GATEWAY") or detected_gateway
        target = gateway or "1.1.1.1"
        points: list[dict[str, Any]] = []

        latency_ms, loss_pct, jitter_ms = self._ping_measurements(target)
        dimensions = {"target": target}
        if interface_name:
            dimensions["interface"] = interface_name
        if interface_ip:
            dimensions["interface_ip"] = interface_ip
        points.append(self._build_metric(
            self.METRIC_ID_GATEWAY,
            int(latency_ms is not None) if gateway else None,
            self.UNIT_BOOL,
            timestamp=timestamp,
            dimensions=dimensions,
        ))
        dns_resolved, resolved_addresses, dns_failure_type = self._resolve_details("example.com")
        dns_dimensions = {"target": "example.com"}
        if resolved_addresses:
            dns_dimensions["resolved_addresses"] = ",".join(resolved_addresses)
        if dns_failure_type:
            dns_dimensions["failure_type"] = dns_failure_type
        points.append(self._build_metric(
            self.METRIC_ID_DNS, int(dns_resolved), self.UNIT_BOOL,
            timestamp=timestamp, dimensions=dns_dimensions,
        ))
        points.append(self._build_metric(
            self.METRIC_ID_LATENCY, latency_ms, self.UNIT_MILLISECONDS,
            timestamp=timestamp, dimensions=dimensions,
        ))
        points.append(self._build_metric(
            self.METRIC_ID_LOSS, loss_pct, self.UNIT_PERCENT,
            timestamp=timestamp, dimensions=dimensions,
        ))
        points.append(self._build_metric(
            "probe.jitter", jitter_ms, self.UNIT_MILLISECONDS,
            timestamp=timestamp, dimensions=dimensions,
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
    def _get_default_route() -> tuple[str | None, str | None, str | None]:
        """Return the default gateway and its interface identity when available."""
        try:
            if os.name == "nt":
                result = subprocess.run(
                    ["route", "print", "-4"], capture_output=True, text=True,
                    timeout=3, check=False,
                )
                routes: list[tuple[int, str, str]] = []
                for line in result.stdout.splitlines():
                    fields = line.split()
                    if len(fields) >= 4 and fields[:2] == ["0.0.0.0", "0.0.0.0"]:
                        if fields[2] != "0.0.0.0":
                            try:
                                metric = int(fields[4]) if len(fields) > 4 else 0
                            except ValueError:
                                metric = 0
                            routes.append((metric, fields[2], fields[3]))
                if routes:
                    _, gateway, interface_ip = min(routes)
                    return gateway, None, interface_ip
            else:
                result = subprocess.run(
                    ["ip", "route", "show", "default"], capture_output=True,
                    text=True, timeout=3, check=False,
                )
                match = re.search(
                    r"\bdefault via ([0-9.]+)(?:\s+dev\s+(\S+))?",
                    result.stdout,
                )
                if match:
                    return match.group(1), match.group(2), None
        except (OSError, subprocess.SubprocessError):
            pass
        return None, None, None

    @staticmethod
    def _get_default_gateway() -> str | None:
        """Compatibility helper for callers that only need the gateway address."""
        return ProbeCollector._get_default_route()[0]

    @staticmethod
    def _ping_measurements(
        target: str, count: int = 4, timeout: int = 1,
    ) -> tuple[float | None, float | None, float | None]:
        """Return mean RTT, packet loss, and mean absolute RTT variation."""
        try:
            if os.name == "nt":
                command = ["ping", "-n", str(count), "-w", str(timeout * 1000), target]
            else:
                command = ["ping", "-c", str(count), "-W", str(timeout), target]
            result = subprocess.run(
                command, capture_output=True, text=True,
                timeout=(timeout + 1) * count, check=False,
            )
        except (OSError, subprocess.SubprocessError):
            return None, None, None

        output = result.stdout + result.stderr
        samples = [
            float(value) / (2 if comparator == "<" else 1)
            for comparator, value in re.findall(
                r"\btime\s*([=<])\s*(\d+(?:\.\d+)?)\s*ms",
                output,
                re.IGNORECASE,
            )
        ]
        latency_ms = round(sum(samples) / len(samples), 2) if samples else None
        jitter_ms = None
        if len(samples) > 1:
            jitter_ms = round(
                sum(abs(current - previous) for previous, current in zip(samples, samples[1:]))
                / (len(samples) - 1),
                2,
            )

        counts = None
        if os.name == "nt":
            match = re.search(
                r"Sent\s*=\s*(\d+).*?Received\s*=\s*(\d+)",
                output,
                re.IGNORECASE | re.DOTALL,
            )
            if match:
                counts = (int(match.group(1)), int(match.group(2)))
        else:
            match = re.search(
                r"(\d+)\s+packets transmitted,\s*(\d+)\s+(?:packets\s+)?received",
                output,
                re.IGNORECASE,
            )
            if match:
                counts = (int(match.group(1)), int(match.group(2)))
        if counts and counts[0] > 0:
            loss_pct = round((1 - counts[1] / counts[0]) * 100, 2)
        elif result.returncode == 0:
            loss_pct = 0.0
        else:
            loss_pct = None
        return latency_ms, loss_pct, jitter_ms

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
        return ProbeCollector._resolve_details(hostname)[0]

    @staticmethod
    def _resolve_details(hostname: str) -> tuple[bool, list[str], str | None]:
        try:
            results = socket.getaddrinfo(hostname, None, type=socket.SOCK_STREAM)
            addresses = sorted({result[4][0] for result in results if result[4]})
            return True, addresses, None
        except socket.gaierror as exc:
            failure_types = {}
            for code_name, failure_type in (
                ("EAI_AGAIN", "temporary_failure"),
                ("EAI_NONAME", "name_not_found"),
                ("EAI_FAIL", "resolver_failure"),
            ):
                code = getattr(socket, code_name, None)
                if code is not None:
                    failure_types[code] = failure_type
            return False, [], failure_types.get(exc.errno, "name_resolution_error")
        except OSError as exc:
            return False, [], type(exc).__name__

    @staticmethod
    def _check_internet(host: str = "1.1.1.1", port: int = 443, timeout: int = 3) -> bool:
        """Check TCP reachability of a configurable external endpoint (default TCP/443)."""
        try:
            with socket.create_connection((host, port), timeout=timeout):
                return True
        except OSError:
            return False
