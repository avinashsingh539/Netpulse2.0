"""Network collector - physical adapters, IP addresses, RX/TX throughput."""

import logging
import socket
import time
from typing import Any

from .base import BaseCollector

import psutil


class NetworkMetric:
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


class NetworkCollector(BaseCollector):
    """Collect network interface stats, IP addresses, RX/TX throughput."""

    METRIC_ID_RX = "net.rx"
    METRIC_ID_TX = "net.tx"
    UNIT_BYTES_PER_SEC = "bytes_per_second"

    def __init__(self, agent_id: str = "pc-dev-01", logger: logging.Logger = None) -> None:
        super().__init__(agent_id, logger)
        # Interface -> (bytes_sent, bytes_recv, monotonic_sample_time).
        self._last_bytes: dict[str, tuple[int, int, float]] = {}

    def collect(self) -> list[dict[str, Any]]:
        """Collect per-interface RX/TX rates using cumulative counter deltas."""
        points: list[dict[str, Any]] = []
        now = time.monotonic()
        try:
            io_counters = psutil.net_io_counters(pernic=True) or {}
            addrs = psutil.net_if_addrs()
            link_family = getattr(psutil, "AF_LINK", getattr(socket, "AF_LINK", None))
            supported_families = {socket.AF_INET, socket.AF_INET6}
            if link_family is not None:
                supported_families.add(link_family)
            for name, stats in io_counters.items():
                if self._is_virtual_interface(name):
                    continue
                addresses = addrs.get(name, [])
                if addresses and not any(
                    getattr(addr, "family", None) in supported_families
                    for addr in addresses
                ):
                    continue

                tx = int(getattr(stats, "bytes_sent", 0) or 0)
                rx = int(getattr(stats, "bytes_recv", 0) or 0)
                previous = self._last_bytes.get(name)
                self._last_bytes[name] = (tx, rx, now)
                if previous is None:
                    continue  # First observation establishes the baseline.

                old_tx, old_rx, old_time = previous
                elapsed = now - old_time
                if elapsed <= 0:
                    continue
                tx_delta = max(0, tx - old_tx)  # Handle counter reset/reboot.
                rx_delta = max(0, rx - old_rx)
                points.append(self._build_metric(
                    self.METRIC_ID_RX, round(rx_delta / elapsed, 2),
                    self.UNIT_BYTES_PER_SEC, dimensions={"interface": name},
                ))
                points.append(self._build_metric(
                    self.METRIC_ID_TX, round(tx_delta / elapsed, 2),
                    self.UNIT_BYTES_PER_SEC, dimensions={"interface": name},
                ))
        except Exception as exc:
            self._log_error(exc, "network.collect")
        return points

    def collect_interfaces(self) -> list[dict[str, Any]]:
        """Return network interface inventory records for upsert to /api/v2/interface."""
        interfaces_out: list[dict[str, Any]] = []
        try:
            addrs = psutil.net_if_addrs()
            stats = psutil.net_io_counters(pernic=True) or {}
        except Exception as exc:
            self._log_error(exc, "network.interfaces")
            return interfaces_out

        for name, addr_list in addrs.items():
            try:
                if self._is_virtual_interface(name):
                    continue
                ip_addresses: list[str] = []
                mac_address: str | None = None
                interface_type = "unknown"
                for addr in addr_list:
                    if not addr.family:
                        continue
                    if addr.family == socket.AF_INET:
                        ip_addresses.append(addr.address)
                    elif addr.family == getattr(psutil, "AF_LINK", getattr(socket, "AF_LINK", object())):
                        mac_address = addr.address
                name_lower = name.lower()
                if "wi-fi" in name_lower or "wlan" in name_lower or "wireless" in name_lower:
                    interface_type = "wifi"
                elif "ethernet" in name_lower or "eth" in name_lower:
                    interface_type = "ethernet"
                elif "loopback" in name_lower or name_lower == "lo":
                    interface_type = "loopback"
                stat = stats.get(name)
                mtu = None
                # psutil net_io_counters does not expose MTU; omit when unavailable.
                interfaces_out.append(
                    {
                        "interface_name": name,
                        "interface_type": interface_type,
                        "mac_address": mac_address,
                        "ip_addresses": ip_addresses,
                        "mtu": mtu,
                        "is_virtual": self._is_virtual_interface(name),
                    }
                )
            except Exception as exc:
                self._log_error(exc, f"network.interface.{name}")
        return interfaces_out

    def _is_virtual_interface(self, name: str) -> bool:
        """Heuristic to identify virtual network adapters."""
        virtual_keywords = (
            "vmnet", "vboxnet", "vmware", "virtual", "loopback", "lo",
            "dummy", "tun", "tap", "wireguard", "pptp", "l2tp",
        )
        name_lower = name.lower()
        for keyword in virtual_keywords:
            if keyword in name_lower:
                return True
        return False
