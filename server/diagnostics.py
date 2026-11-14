from typing import Any


def diagnose(report: dict[str, Any], latency_threshold_ms: float = 500.0) -> list[dict[str, str]]:
    """Emit evidence-based alerts; never infer a physical fault from system adapters."""
    network = report.get("network", {}) or {}
    metrics = report.get("metrics", {}) or {}
    interfaces = report.get("interfaces", []) or []
    alerts: list[dict[str, str]] = []
    physical = [
        i for i in interfaces
        if i.get("category", "physical" if not i.get("is_virtual") else "virtual") == "physical"
        and not i.get("is_virtual") and i.get("type") in {"ethernet", "wifi"}
    ]
    ethernet = [i for i in physical if i.get("type") == "ethernet" and i.get("monitoring_intent", "unknown") != "unused"]
    wifi = [i for i in physical if i.get("type") == "wifi"]
    ethernet_bad = any(
        (i.get("monitoring_intent") == "expected" and i.get("link_status") == "down")
        or (i.get("link_status") == "up" and i.get("gateway") and i.get("gateway_reachable") is False)
        for i in ethernet
    )
    wifi_good = any(i.get("link_status") == "up" and i.get("gateway_reachable") is True
                    and i.get("dns_resolved") is not False for i in wifi)
    if ethernet_bad and wifi_good:
        alerts.append({
            "severity": "warning", "code": "ETHERNET_ISSUE_WIFI_AVAILABLE",
            "title": "Expected Ethernet connection has a problem; Wi-Fi checks succeeded",
            "recommendation": "Verify whether Ethernet is required for this lab PC. If required, inspect cable/link LEDs, switch port, VLAN, and IP/gateway configuration. Wi-Fi is an alternative only if college policy permits it.",
        })
    for interface in physical:
        name, kind = interface.get("name", "Unknown interface"), interface.get("type", "network")
        intent = interface.get("monitoring_intent", "unknown")
        # A disconnected Ethernet adapter with unknown intent is not automatically an incident.
        if interface.get("link_status") == "down":
            if kind == "ethernet" and intent != "expected":
                continue
            if kind == "wifi" and intent == "unknown":
                continue
            alerts.append({"severity": "warning", "code": f"{kind.upper()}_LINK_DOWN",
                           "title": f"{kind.title()} interface link is down: {name}",
                           "recommendation": "Confirm this interface is expected to be active. If expected, inspect adapter state and physical/link configuration; a down unused adapter is informational, not an incident."})
        elif interface.get("link_status") == "up" and interface.get("gateway") and interface.get("gateway_reachable") is False:
            alerts.append({"severity": "high", "code": f"{kind.upper()}_GATEWAY_UNREACHABLE",
                           "title": f"{kind.title()} gateway probe did not receive a reply: {name}",
                           "recommendation": "Check IP/subnet, gateway, VLAN/SSID, and firewall/ICMP policy. Review probe counts and repeat the test; ping failure alone does not prove the gateway is down."})
        latency = interface.get("latency_ms")
        if isinstance(latency, (int, float)) and latency > latency_threshold_ms:
            alerts.append({"severity": "warning", "code": f"{kind.upper()}_HIGH_LATENCY",
                           "title": f"High measured latency on {name}: {latency:g} ms",
                           "recommendation": "Repeat measurements and compare with other lab computers and approved targets before attributing delay to congestion."})
        loss = interface.get("packet_loss_pct")
        sent = interface.get("probe_packets_sent")
        received = interface.get("probe_packets_received")
        if isinstance(loss, (int, float)) and loss > 0 and (not isinstance(sent, int) or sent > 0):
            sample = f" ({received}/{sent} replies)" if isinstance(sent, int) and isinstance(received, int) else ""
            alerts.append({"severity": "warning", "code": f"{kind.upper()}_PACKET_LOSS",
                           "title": f"Probe packet loss on {name}: {loss:g}%{sample}",
                           "recommendation": "Repeat over a longer sample and compare other computers; check link quality, congestion, and ICMP filtering."})
    if not interfaces:
        gateway, dns = metrics.get("gateway_reachable"), metrics.get("dns_resolved")
        latency, loss = metrics.get("latency_ms"), metrics.get("packet_loss_pct")
        if gateway is False and dns is False:
            alerts.append({"severity": "high", "code": "GATEWAY_AND_DNS_FAILED", "title": "Gateway and DNS checks failed",
                           "recommendation": "Check interface state, IP/subnet, gateway, and DNS separately; a failed ping alone does not prove the gateway is down."})
        elif gateway is True and dns is False:
            alerts.append({"severity": "high", "code": "DNS_LOOKUP_FAILED", "title": "DNS lookup failed while gateway is reachable",
                           "recommendation": "Check DNS server configuration, resolver settings, and test name."})
        elif gateway is False:
            alerts.append({"severity": "high", "code": "GATEWAY_PROBE_FAILED", "title": "Gateway probe did not receive a response",
                           "recommendation": "Check IP configuration and firewall/ICMP policy; repeat the probe before concluding the gateway is down."})
        if isinstance(latency, (int, float)) and latency > latency_threshold_ms:
            alerts.append({"severity": "warning", "code": "HIGH_LATENCY", "title": f"Measured latency exceeds {latency_threshold_ms:g} ms",
                           "recommendation": "Repeat the measurement and compare approved targets."})
        if isinstance(loss, (int, float)) and loss > 0:
            alerts.append({"severity": "warning", "code": "PACKET_LOSS_OBSERVED", "title": f"Probe packet loss measured at {loss:g}%",
                           "recommendation": "Repeat the probe and check link quality, congestion, and ICMP filtering."})
        if gateway is None and dns is None:
            alerts.append({"severity": "info", "code": "INSUFFICIENT_CONNECTIVITY_DATA", "title": "Connectivity status is inconclusive",
                           "recommendation": "Verify that the agent has collected gateway and DNS measurements."})
    connectivity = report.get("connectivity", {}) or {}
    if connectivity.get("internet_status") == "unavailable" and connectivity.get("simulated_failure") is True:

        alerts.append({
            "severity": "high",
            "code": "INTERNET_UNAVAILABLE",
            "title": "Internet connectivity unavailable (simulated)",
            "recommendation": "Review the configured external endpoint and firewall rules. Simulated results must not be treated as a physical link failure.",
        })

    return alerts
