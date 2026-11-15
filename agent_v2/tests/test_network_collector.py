from __future__ import annotations

import socket
from types import SimpleNamespace

import psutil

from agent_v2.collectors.network import NetworkCollector


def _address(address: str, netmask: str | None) -> SimpleNamespace:
    return SimpleNamespace(
        family=socket.AF_INET,
        address=address,
        netmask=netmask,
        broadcast=None,
    )


def test_collect_interfaces_preserves_real_prefixes_and_adapter_classification(monkeypatch):
    collector = NetworkCollector("test-host")
    monkeypatch.setattr(collector, "_windows_adapter_metadata", lambda: {
        "Ethernet 2": ("VirtualBox Host-Only Ethernet Adapter", False),
        "Wi-Fi": ("Realtek 8822CE Wireless LAN PCI-E NIC", True),
    })
    monkeypatch.setattr(psutil, "net_if_addrs", lambda: {
        "Ethernet 2": [_address("192.168.56.1", "255.255.255.0")],
        "Wi-Fi": [_address("10.61.1.63", "255.255.255.0")],
        "Bluetooth Network Connection": [_address("169.254.4.20", "255.255.0.0")],
        "Loopback Pseudo-Interface 1": [_address("127.0.0.1", "255.0.0.0")],
    })
    monkeypatch.setattr(psutil, "net_io_counters", lambda pernic=True: {})

    interfaces = {
        interface["interface_name"]: interface
        for interface in collector.collect_interfaces()
    }

    assert interfaces["Wi-Fi"]["prefix_lengths"] == [24]
    assert interfaces["Wi-Fi"]["netmasks"] == ["255.255.255.0"]
    assert interfaces["Wi-Fi"]["adapter_class"] == "physical"
    assert interfaces["Ethernet 2"]["adapter_class"] == "virtual"
    assert interfaces["Ethernet 2"]["is_virtual"] is True
    assert interfaces["Bluetooth Network Connection"]["ip_addresses"] == ["169.254.4.20"]
    assert interfaces["Loopback Pseudo-Interface 1"]["ip_addresses"] == ["127.0.0.1"]


def test_adapter_classification_only_marks_supported_evidence():
    assert NetworkCollector._classify_interface(
        "vpn0", "WireGuard Tunnel"
    ) == ("vpn", "vpn", True)
    assert NetworkCollector._classify_interface("Ethernet 2") == (
        "ethernet", "unknown", False
    )


def test_collect_reports_real_link_status_for_virtual_and_physical_interfaces(monkeypatch):
    collector = NetworkCollector("test-host")
    monkeypatch.setattr(collector, "_windows_adapter_metadata", lambda: {})
    monkeypatch.setattr(psutil, "net_io_counters", lambda pernic=True: {})
    monkeypatch.setattr(psutil, "net_if_addrs", lambda: {})
    monkeypatch.setattr(psutil, "net_if_stats", lambda: {
        "Wi-Fi": SimpleNamespace(isup=True),
        "VirtualBox Host-Only": SimpleNamespace(isup=False),
    })

    points = collector.collect()
    status_by_interface = {
        point["dimensions"]["interface"]: point["value"]
        for point in points
        if point["metric_id"] == "net.interface_up"
    }

    assert status_by_interface == {"Wi-Fi": 1, "VirtualBox Host-Only": 0}
