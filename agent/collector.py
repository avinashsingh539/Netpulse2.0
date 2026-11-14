"""Cross-platform network inventory and evidence-based measurements for NetPulse."""
import json
import os
import platform
import re
import socket
import subprocess
import time
from datetime import datetime, timezone
from typing import Any

import psutil

PING_TIME_RE = re.compile(r"time[=<]\s*(\d+(?:\.\d+)?)\s*ms", re.IGNORECASE)
PING_SENT_RE = re.compile(r"(?:sent\s*=\s*(\d+)|(\d+)\s+packets transmitted)", re.I)
PING_RECV_RE = re.compile(r"(?:received\s*=\s*(\d+)|(\d+)\s+(?:packets )?received)", re.I)
_PREVIOUS_COUNTERS: dict[str, tuple[float, int, int]] = {}


def calculate_traffic_rate(current: int | None, previous: int | None, elapsed: float | None) -> float | None:
    """Return bytes/sec between two counter observations, or None when invalid."""
    if current is None or previous is None or elapsed is None:
        return None
    if elapsed <= 0:
        return None
    delta = current - previous
    if delta < 0:
        return None
    return round(delta / elapsed, 2)


def compute_packet_loss(sent: int | None, received: int | None) -> tuple[int | None, int | None, float | None]:
    """Return (sent, received, loss_pct) with defensive handling."""
    if sent is None or received is None or sent <= 0:
        return sent, received, None
    received = min(received, sent)
    lost = sent - received
    pct = round(lost * 100.0 / sent, 2)
    return sent, received, pct

def _ping(target: str | None, count: int = 4) -> tuple[bool | None, float | None, float | None, int | None, int | None]:
    """Return reachability, mean RTT, loss %, packets sent and packets received."""
    if not target:
        return None, None, None, None, None
    command = (["ping", "-n", str(count), "-w", "1000", target]
               if platform.system().lower() == "windows"
               else ["ping", "-c", str(count), "-W", "1", target])
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=count * 2 + 3, errors="replace")
        output = result.stdout + "\n" + result.stderr
    except (OSError, subprocess.SubprocessError):
        return None, None, None, None, None
    times = [float(value) for value in PING_TIME_RE.findall(output)]
    # Count actual replies, not rounded ping summary percentages. A successful reply is
    # the portable evidence available across Windows/Linux locales.
    received = min(count, len(times))
    sent = count
    loss = round((sent - received) * 100.0 / sent, 2)
    return received > 0, (sum(times) / received if received else None), loss, sent, received


def _dns_check(name: str) -> bool:
    try:
        socket.getaddrinfo(name, None, type=socket.SOCK_STREAM)
        return True
    except (socket.gaierror, OSError):
        return False


def _dns_check_using_server(name: str, dns_server: str) -> bool | None:
    if not name or not dns_server:
        return None
    try:
        result = subprocess.run(["nslookup", name, dns_server], capture_output=True, text=True, timeout=4, errors="replace")
        output = (result.stdout + "\n" + result.stderr).lower()
        if any(marker in output for marker in ("timed out", "timeout", "no response from server", "server failed", "non-existent domain", "can't find")):
            return False
        return result.returncode == 0 and ("address:" in output or "addresses:" in output)
    except (OSError, subprocess.SubprocessError):
        return None


def _classify(alias: str, description: str, os_type: str = "") -> tuple[str, str, bool]:
    text = f"{alias} {description} {os_type}".lower()
    special_markers = ("kernel debug", "debug network", "wan miniport", "teredo", "isatap",
                       "6to4", "tunnel", "pppoe", "ikev2", "iphttps", "network monitor",
                       "ras async", "loopback", "npcap", "pseudo-interface")
    virtual_markers = ("virtualbox", "vmware", "hyper-v", "virtual", "wi-fi direct",
                       "wifi direct", "bluetooth", "container", "wsl", "tap-windows", "wireguard")
    if any(x in text for x in special_markers):
        return "special", "system", False
    if any(x in text for x in virtual_markers):
        return "virtual", "virtual", True
    if any(x in text for x in ("wi-fi", "wifi", "wireless", "802.11")):
        return "wifi", "physical", False
    if "ethernet" in text or any(x in text for x in ("gbe", "gigabit", "2.5g", "10/100", "network connection")):
        return "ethernet", "physical", False
    return "other", "unknown", False


def _windows_interfaces() -> list[dict[str, Any]]:
    import tempfile

    script = (
        "$ErrorActionPreference = 'SilentlyContinue'; "
        "Get-NetAdapter -IncludeHidden | ForEach-Object { "
        "$a=$_; $c=Get-NetIPConfiguration -InterfaceIndex $a.ifIndex; "
        "[PSCustomObject]@{ "
        "InterfaceAlias=$a.Name; InterfaceDescription=$a.InterfaceDescription; "
        "LinkStatus=[string]$a.Status; HardwareInterface=$a.HardwareInterface; "
        "PhysicalMediaType=[string]$a.PhysicalMediaType; InterfaceIndex=$a.ifIndex; "
        "MacAddress=$a.MacAddress; "
        "IPv4Address=@($c.IPv4Address | ForEach-Object {$_.IPAddress}); "
        "Gateway=@($c.IPv4DefaultGateway | ForEach-Object {$_.NextHop}); "
        "DNS=@($c.DnsServer.ServerAddresses) "
        "} } | ConvertTo-Json -Depth 5 -Compress"
    )

    fd, path = tempfile.mkstemp(suffix=".ps1", prefix="netpulse_if_")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(script)
        result = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", path],
            capture_output=True,
            text=True,
            timeout=30,
            errors="replace",
        )
        if result.returncode != 0 or not result.stdout.strip():
            return []
        raw = json.loads(result.stdout)
        rows = raw if isinstance(raw, list) else [raw]
        interfaces = []
        expected = os.getenv("NETPULSE_EXPECT_ETHERNET", "auto").strip().lower()
        for row in rows:
            alias = str(row.get("InterfaceAlias") or "Unknown")
            description = str(row.get("InterfaceDescription") or "")
            ip_list = row.get("IPv4Address") or []
            gateways = row.get("Gateway") or []
            dns_servers = row.get("DNS") or []
            if isinstance(ip_list, str): ip_list = [ip_list]
            if isinstance(gateways, str): gateways = [gateways]
            if isinstance(dns_servers, str): dns_servers = [dns_servers]
            ipv4 = next((str(ip) for ip in ip_list if ip and not str(ip).startswith("169.254.")), None)
            raw_status = str(row.get("LinkStatus") or "Unknown").lower()
            status = "up" if raw_status == "up" else "down" if raw_status in {"disconnected", "down", "disabled", "not present", "lowerlayerdown"} else "unknown"
            kind, category, is_virtual = _classify(alias, description, str(row.get("PhysicalMediaType") or ""))
            gateway = next((str(g) for g in gateways if g), None)
            # Intent is deliberately not guessed from link-down alone. Admin can mark
            # Ethernet required/unused; auto only regards a configured adapter as in-use.
            if kind != "ethernet":
                intent = "not_applicable"
            elif expected in {"true", "required", "yes"}:
                intent = "expected"
            elif expected in {"false", "unused", "no"}:
                intent = "unused"
            else:
                intent = "expected" if (ipv4 or gateway) and status == "up" else "unknown"
            interfaces.append({
                "name": alias,
                "description": description,
                "type": kind,
                "category": category,
                "link_status": status,
                "ip_address": ipv4,
                "gateway": gateway,
                "dns_servers": [str(x) for x in dns_servers if x],
                "is_virtual": is_virtual,
                "monitoring_intent": intent,
                "mac_address": str(row.get("MacAddress") or "") or None,
                "hardware_interface": row.get("HardwareInterface"),
                "interface_index": row.get("InterfaceIndex"),
            })
        return interfaces
    finally:
        try:
            os.unlink(path)
        except (OSError, TypeError):
            pass


def _fallback_interfaces() -> list[dict[str, Any]]:
    stats, addrs = psutil.net_if_stats(), psutil.net_if_addrs()
    rows = []
    for name, entries in addrs.items():
        if name.lower() in {"lo", "loopback"} or name.lower().startswith("lo"):
            continue
        ipv4 = next((a.address for a in entries if a.family == socket.AF_INET and not a.address.startswith(("127.", "169.254."))), None)
        status = "up" if stats.get(name) and stats[name].isup else "down"
        kind, category, virtual = _classify(name, "")
        mac = next((a.address for a in entries if getattr(psutil, "AF_LINK", object()) == a.family), None)
        rows.append({"name": name, "description": "", "type": kind, "category": category,
                     "link_status": status, "ip_address": ipv4, "gateway": None, "dns_servers": [],
                     "is_virtual": virtual, "monitoring_intent": "unknown", "mac_address": mac})
    return rows


def _external_check(host: str, port: int = 443, timeout: float = 2.0) -> str:
    """TCP reachability check, intentionally separate from gateway and DNS health."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return "working"
    except (OSError, socket.timeout):
        return "unavailable"


def collect_report(agent_id: str, dns_test_name: str = "example.com") -> dict[str, Any]:
    now_mono = time.monotonic()
    counters = psutil.net_io_counters(pernic=True)
    interfaces = _windows_interfaces() if platform.system().lower() == "windows" else []
    if not interfaces:
        interfaces = _fallback_interfaces()
    for interface in interfaces:
        name = interface["name"]
        count = counters.get(name)
        sent = int(count.bytes_sent) if count else None
        received = int(count.bytes_recv) if count else None
        previous = _PREVIOUS_COUNTERS.get(name)
        tx_rate = rx_rate = None
        if previous and sent is not None and received is not None:
            elapsed = now_mono - previous[0]
            ds, dr = sent - previous[1], received - previous[2]
            if elapsed > 0 and ds >= 0 and dr >= 0:
                tx_rate, rx_rate = round(ds / elapsed, 2), round(dr / elapsed, 2)
        if sent is not None and received is not None:
            _PREVIOUS_COUNTERS[name] = (now_mono, sent, received)
        interface.update({"bytes_sent": sent, "bytes_received": received,
                          "bytes_sent_per_sec": tx_rate, "bytes_received_per_sec": rx_rate})
        active = interface["link_status"] == "up" and not interface.get("is_virtual") and interface.get("type") in {"ethernet", "wifi"}
        gateway = interface.get("gateway") if active else None
        reachable, latency, loss, sent_count, recv_count = _ping(gateway) if gateway else (None, None, None, None, None)
        interface.update({"gateway_reachable": reachable, "latency_ms": latency, "packet_loss_pct": loss,
                          "probe_packets_sent": sent_count, "probe_packets_received": recv_count,
                          "dns_resolved": _dns_check_using_server(dns_test_name, interface["dns_servers"][0])
                          if active and interface.get("dns_servers") else None})
    candidates = [i for i in interfaces if i.get("category") == "physical" and i.get("type") in {"ethernet", "wifi"}
                  and i.get("link_status") == "up" and i.get("ip_address") and not i.get("is_virtual")]
    primary = next((i for i in candidates if i.get("gateway")), None)
    if primary is None and len(candidates) == 1:
        primary = candidates[0]

    system_dns_ok = _dns_check(dns_test_name)
    simulated = False
    external_host = os.getenv("NETPULSE_EXTERNAL_HOST", "1.1.1.1")
    if os.getenv("NETPULSE_SIMULATE_INTERNET_FAILURE", "").lower() in {"1", "true", "yes"}:
        internet_status = "unavailable"
        simulated = True
    else:
        internet_status = _external_check(external_host)







    return {
        "agent_id": agent_id, "timestamp": datetime.now(timezone.utc).isoformat(), "interfaces": interfaces,
        "connectivity": {"dns_test_name": dns_test_name, "system_dns_resolved": system_dns_ok,
                         "primary_interface": primary.get("name") if primary else None,
                         "external_target": f"{external_host}:443", "internet_status": internet_status,
                         "simulated_failure": simulated},
        "network": {"ip_address": primary.get("ip_address") if primary else None,
                    "mac_address": primary.get("mac_address") if primary else None,
                    "gateway": primary.get("gateway") if primary else None,
                    "dns_server": (primary.get("dns_servers") or [None])[0] if primary else None,
                    "interface_name": primary.get("name") if primary else None,
                    "interface_status": primary.get("link_status", "unknown") if primary else "unknown"},
        "metrics": {"gateway_reachable": primary.get("gateway_reachable") if primary else None,
                    "dns_resolved": system_dns_ok, "latency_ms": primary.get("latency_ms") if primary else None,
                    "packet_loss_pct": primary.get("packet_loss_pct") if primary else None,
                    "probe_packets_sent": primary.get("probe_packets_sent") if primary else None,
                    "probe_packets_received": primary.get("probe_packets_received") if primary else None,
                    "bytes_sent": primary.get("bytes_sent") if primary else None,
                    "bytes_received": primary.get("bytes_received") if primary else None,
                    "bytes_sent_per_sec": primary.get("bytes_sent_per_sec") if primary else None,
                    "bytes_received_per_sec": primary.get("bytes_received_per_sec") if primary else None,
                    "probe_target": primary.get("gateway") if primary else None, "dns_test_name": dns_test_name},
    }
