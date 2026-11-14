from server.diagnostics import diagnose


def base_report(gateway=True, dns=True, latency=10.0, loss=0.0, interface="up"):
    return {
        "network": {"interface_status": interface},
        "metrics": {
            "gateway_reachable": gateway,
            "dns_resolved": dns,
            "latency_ms": latency,
            "packet_loss_pct": loss,
        },
    }


def test_gateway_and_dns_failure_suggests_local_network_checks():
    result = diagnose(base_report(gateway=False, dns=False))
    assert "GATEWAY_AND_DNS_FAILED" in {item["code"] for item in result}


def test_dns_failure_with_gateway_reachable_suggests_dns_checks():
    result = diagnose(base_report(gateway=True, dns=False))
    assert "DNS_LOOKUP_FAILED" in {item["code"] for item in result}


def test_high_latency_uses_configured_threshold():
    result = diagnose(base_report(latency=650.0), latency_threshold_ms=500.0)
    assert "HIGH_LATENCY" in {item["code"] for item in result}


def test_normal_report_has_no_diagnostic_alerts():
    assert diagnose(base_report()) == []


def test_ethernet_issue_and_working_wifi_recommends_lab_assistant_checks():
    report = {
        "network": {}, "metrics": {},
        "interfaces": [
            {"name": "Ethernet", "type": "ethernet", "link_status": "up", "is_virtual": False,
             "gateway": "10.0.0.1", "gateway_reachable": False, "dns_resolved": False},
            {"name": "Wi-Fi", "type": "wifi", "link_status": "up", "is_virtual": False,
             "gateway": "10.0.0.1", "gateway_reachable": True, "dns_resolved": True},
        ],
    }
    result = diagnose(report)
    codes = {item["code"] for item in result}
    assert "ETHERNET_ISSUE_WIFI_AVAILABLE" in codes
    assert "ETHERNET_GATEWAY_UNREACHABLE" in codes


def test_virtualbox_adapter_does_not_trigger_physical_ethernet_alert():
    report = {
        "network": {}, "metrics": {},
        "interfaces": [
            {"name": "Ethernet 2", "type": "virtual", "is_virtual": True,
             "link_status": "up", "gateway": None, "gateway_reachable": None},
        ],
    }
    assert diagnose(report) == []



def test_kernel_debug_adapter_never_triggers_ethernet_alert():
    report = {
        "network": {}, "metrics": {},
        "interfaces": [{
            "name": "Ethernet (Kernel Debugger)",
            "description": "Microsoft Kernel Debug Network Adapter",
            "type": "special", "category": "system", "is_virtual": False,
            "link_status": "down", "monitoring_intent": "not_applicable",
        }]
    }
    assert diagnose(report) == []


def test_unused_physical_ethernet_down_is_not_an_incident():
    report = {
        "network": {}, "metrics": {},
        "interfaces": [{
            "name": "Ethernet", "type": "ethernet", "category": "physical",
            "is_virtual": False, "link_status": "down", "monitoring_intent": "unused",
        }, {
            "name": "Wi-Fi", "type": "wifi", "category": "physical",
            "is_virtual": False, "link_status": "up", "gateway": "10.0.0.1",
            "gateway_reachable": True, "dns_resolved": True,
        }]
    }
    assert diagnose(report) == []


def test_expected_ethernet_down_and_working_wifi_is_reported():
    report = {
        "network": {}, "metrics": {},
        "interfaces": [{
            "name": "Ethernet", "type": "ethernet", "category": "physical",
            "is_virtual": False, "link_status": "down", "monitoring_intent": "expected",
        }, {
            "name": "Wi-Fi", "type": "wifi", "category": "physical",
            "is_virtual": False, "link_status": "up", "gateway": "10.0.0.1",
            "gateway_reachable": True, "dns_resolved": True,
        }]
    }
    codes = {item["code"] for item in diagnose(report)}
    assert "ETHERNET_LINK_DOWN" in codes
    assert "ETHERNET_ISSUE_WIFI_AVAILABLE" in codes


def test_system_and_virtual_adapters_do_not_trigger_physical_alerts():
    report = {
        "network": {}, "metrics": {},
        "interfaces": [
            {"name": "WAN Miniport (IKEv2)", "type": "special", "category": "system",
             "link_status": "down", "is_virtual": False},
            {"name": "Ethernet 2", "type": "virtual", "category": "virtual",
             "link_status": "up", "is_virtual": True, "dns_resolved": False},
        ]
    }
    assert diagnose(report) == []
