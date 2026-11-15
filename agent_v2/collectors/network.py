"""Network collector - physical adapters, IP addresses, RX/TX throughput."""

import logging
import os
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
            link_stats = psutil.net_if_stats()
            adapter_metadata = self._windows_adapter_metadata()
            link_family = getattr(psutil, "AF_LINK", getattr(socket, "AF_LINK", None))
            supported_families = {socket.AF_INET, socket.AF_INET6}
            if link_family is not None:
                supported_families.add(link_family)
            for name in set(io_counters) | set(link_stats):
                link = link_stats.get(name)
                if link is not None:
                    points.append(self._build_metric(
                        "net.interface_up",
                        int(bool(getattr(link, "isup", False))),
                        "boolean",
                        dimensions={"interface": name},
                    ))

                stats = io_counters.get(name)
                if stats is None:
                    continue
                description, physical_hint = adapter_metadata.get(name, ("", False))
                _, _, is_virtual = self._classify_interface(name, description, physical_hint)
                if is_virtual:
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
        """Return network interface inventory records for upsert to /api/v2/interface.

        Phase 2: also returns prefix_lengths and netmasks so the server can
        calculate accurate subnet CIDRs from the actual network configuration.
        """
        interfaces_out: list[dict[str, Any]] = []
        try:
            addrs = psutil.net_if_addrs()
            stats = psutil.net_io_counters(pernic=True) or {}
        except Exception as exc:
            self._log_error(exc, "network.interfaces")
            return interfaces_out

        adapter_metadata = self._windows_adapter_metadata()
        for name, addr_list in addrs.items():
            try:
                description, physical_hint = adapter_metadata.get(name, ("", False))
                interface_type, adapter_class, is_virtual = self._classify_interface(
                    name, description, physical_hint
                )
                ip_addresses: list[str] = []
                prefix_lengths: list[int | None] = []
                netmasks: list[str | None] = []
                mac_address: str | None = None
                for addr in addr_list:
                    if not addr.family:
                        continue
                    if addr.family == socket.AF_INET:
                        ip_addresses.append(addr.address)
                        # psutil saddr for AF_INET has .netmask attribute
                        nm = getattr(addr, "netmask", None)
                        netmasks.append(nm)
                        if nm:
                            try:
                                import ipaddress
                                prefix_lengths.append(
                                    ipaddress.IPv4Network(
                                        f"0.0.0.0/{nm}", strict=False
                                    ).prefixlen
                                )
                            except ValueError:
                                prefix_lengths.append(None)
                        else:
                            prefix_lengths.append(None)
                    elif addr.family == getattr(psutil, "AF_LINK", getattr(socket, "AF_LINK", object())):
                        mac_address = addr.address
                # psutil net_io_counters does not expose MTU; omit when unavailable.
                interfaces_out.append(
                    {
                        "interface_name": name,
                        "interface_type": interface_type,
                        "adapter_class": adapter_class,
                        "mac_address": mac_address,
                        "ip_addresses": ip_addresses,
                        "prefix_lengths": prefix_lengths,
                        "netmasks": netmasks,
                        "mtu": None,
                        "is_virtual": is_virtual,
                    }
                )
            except Exception as exc:
                self._log_error(exc, f"network.interface.{name}")
        return interfaces_out

    @staticmethod
    def _classify_interface(
        name: str,
        description: str = "",
        physical_hint: bool = False,
    ) -> tuple[str, str, bool]:
        """Classify adapters only when the name or OS description is evidence."""
        label = f"{name} {description}".lower()
        if "loopback" in label or name.lower() == "lo":
            return "loopback", "loopback", True
        if any(term in label for term in (
            "vpn", "wireguard", "wintun", "openvpn", "tailscale",
            "zerotier", "tap-windows", "anyconnect", "globalprotect",
        )):
            return "vpn", "vpn", True
        if any(term in label for term in (
            "vmnet", "vbox", "virtualbox", "vmware", "virtual",
            "hyper-v", "hyperv", "vEthernet".lower(), "dummy",
        )):
            return "virtual", "virtual", True
        if "bluetooth" in label:
            return "bluetooth", "virtual", True
        if any(term in label for term in ("wi-fi", "wifi", "wlan", "wireless")):
            return "wifi", "physical" if physical_hint else "unknown", False
        if "ethernet" in label or name.lower().startswith("eth"):
            return "ethernet", "physical" if physical_hint else "unknown", False
        return "unknown", "physical" if physical_hint else "unknown", False

    def _windows_adapter_metadata(self) -> dict[str, tuple[str, bool]]:
        """Read adapter descriptions from the Windows network-adapter registry."""
        if os.name != "nt":
            return {}
        try:
            import winreg
        except ImportError:
            return {}

        network_class = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e972-e325-11ce-bfc1-08002be10318}"
        network_connections = r"SYSTEM\CurrentControlSet\Control\Network\{4d36e972-e325-11ce-bfc1-08002be10318}"
        details_by_guid: dict[str, tuple[str, bool]] = {}
        names_by_guid: dict[str, str] = {}
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, network_class) as root:
                index = 0
                while True:
                    try:
                        key_name = winreg.EnumKey(root, index)
                    except OSError:
                        break
                    index += 1
                    try:
                        with winreg.OpenKey(root, key_name) as adapter_key:
                            guid, _ = winreg.QueryValueEx(adapter_key, "NetCfgInstanceId")
                            description, _ = winreg.QueryValueEx(adapter_key, "DriverDesc")
                            try:
                                component_id, _ = winreg.QueryValueEx(adapter_key, "ComponentId")
                            except OSError:
                                component_id = ""
                        component_id = str(component_id).lower()
                        physical_hint = component_id.startswith(("pci", "usb"))
                        details_by_guid[str(guid).strip("{}").lower()] = (
                            str(description), physical_hint
                        )
                    except OSError:
                        continue

            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, network_connections) as root:
                index = 0
                while True:
                    try:
                        key_name = winreg.EnumKey(root, index)
                    except OSError:
                        break
                    index += 1
                    try:
                        with winreg.OpenKey(root, key_name + r"\Connection") as connection_key:
                            name, _ = winreg.QueryValueEx(connection_key, "Name")
                        names_by_guid[key_name.strip("{}").lower()] = str(name)
                    except OSError:
                        continue
        except OSError as exc:
            self.logger.debug("Unable to read Windows adapter metadata: %s", exc)

        return {
            name: details_by_guid[guid]
            for guid, name in names_by_guid.items()
            if guid in details_by_guid
        }
