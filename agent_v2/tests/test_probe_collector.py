from types import SimpleNamespace

from agent_v2.collectors import probes
from agent_v2.collectors.probes import ProbeCollector


def test_ping_measurements_calculate_latency_loss_and_jitter(monkeypatch):
    output = (
        "Reply time=1ms\nReply time=2ms\nReply time=4ms\nReply time=3ms\n"
        "Packets: Sent = 4, Received = 3, Lost = 1 (25% loss)"
    )
    monkeypatch.setattr(
        probes.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(returncode=0, stdout=output, stderr=""),
    )

    assert ProbeCollector._ping_measurements("192.0.2.1") == (2.5, 25.0, 1.33)


def test_default_route_returns_gateway_and_interface_identity(monkeypatch):
    output = (
        "Network Destination Netmask Gateway Interface Metric\n"
        "0.0.0.0 0.0.0.0 10.61.1.1 10.61.1.63 35\n"
        "0.0.0.0 0.0.0.0 192.168.56.1 192.168.56.1 50\n"
    )
    monkeypatch.setattr(probes.os, "name", "nt")
    monkeypatch.setattr(
        probes.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(returncode=0, stdout=output, stderr=""),
    )

    assert ProbeCollector._get_default_route() == ("10.61.1.1", None, "10.61.1.63")


def test_collect_emits_probe_target_method_and_jitter(monkeypatch):
    collector = ProbeCollector("test-host")
    monkeypatch.setattr(
        collector, "_get_default_route",
        lambda: ("10.61.1.1", None, "10.61.1.63"),
    )
    monkeypatch.setattr(collector, "_ping_measurements", lambda target: (2.5, 0.0, 1.0))
    monkeypatch.setattr(collector, "_resolve_details", lambda hostname: (True, ["203.0.113.1"], None))
    monkeypatch.setattr(collector, "_check_internet", lambda *args, **kwargs: True)

    points = {point["metric_id"]: point for point in collector.collect()}

    assert points["probe.gateway"]["value"] == 1
    assert points["probe.gateway"]["dimensions"]["target"] == "10.61.1.1"
    assert points["probe.gateway"]["dimensions"]["interface_ip"] == "10.61.1.63"
    assert points["probe.latency"]["value"] == 2.5
    assert points["probe.jitter"]["value"] == 1.0
    assert points["probe.dns"]["value"] == 1
    assert points["probe.dns"]["dimensions"]["resolved_addresses"] == "203.0.113.1"
    assert points["internet.check"]["value"] == 1


def test_failed_dns_probe_preserves_query_and_failure_type(monkeypatch):
    collector = ProbeCollector("test-host")
    monkeypatch.setattr(collector, "_get_default_route", lambda: (None, None, None))
    monkeypatch.setattr(collector, "_ping_measurements", lambda target: (None, None, None))
    monkeypatch.setattr(
        collector, "_resolve_details",
        lambda hostname: (False, [], "temporary_failure"),
    )
    monkeypatch.setattr(collector, "_check_internet", lambda *args, **kwargs: False)

    dns = next(point for point in collector.collect() if point["metric_id"] == "probe.dns")

    assert dns["value"] == 0
    assert dns["dimensions"] == {
        "target": "example.com",
        "failure_type": "temporary_failure",
    }
