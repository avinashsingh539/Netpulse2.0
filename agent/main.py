import json
import os
import time
import urllib.error
import urllib.request

from agent.collector import collect_report


def send_report(server_url: str, token: str, report: dict) -> None:
    url = server_url.rstrip("/") + "/api/v1/reports"
    data = json.dumps(report).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json", "X-Agent-Token": token},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=8) as response:
        response.read()


def main() -> None:
    server_url = os.getenv("NETPULSE_SERVER_URL", "http://127.0.0.1:8000")
    token = os.getenv("NETPULSE_AGENT_TOKEN", "")
    agent_id = os.getenv("NETPULSE_AGENT_ID", "PC-DEV-01")
    interval = max(5, int(os.getenv("NETPULSE_INTERVAL_SECONDS", "10")))
    dns_test_name = os.getenv("NETPULSE_DNS_TEST_NAME", "example.com")
    if len(token) < 16:
        raise SystemExit("Set NETPULSE_AGENT_TOKEN to the same secret (at least 16 characters) used by the server.")

    print(f"NetPulse Agent '{agent_id}' reporting to {server_url} every {interval}s. Press Ctrl+C to stop.")
    while True:
        started = time.monotonic()
        try:
            report = collect_report(agent_id, dns_test_name)
            send_report(server_url, token, report)
            physical = [i for i in report.get("interfaces", []) if i.get("type") in {"ethernet", "wifi"}]
            summary = "; ".join(
                f"{i['name']}({i['type']}): link={i['link_status']}, gateway={i.get('gateway_reachable')}, dns={i.get('dns_resolved')}"
                for i in physical
            ) or "No physical Ethernet/Wi-Fi interfaces detected"
            print(f"Report sent | {summary}")
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            print(f"Could not send/collect report: {exc}")
        elapsed = time.monotonic() - started
        time.sleep(max(0, interval - elapsed))


if __name__ == "__main__":
    main()
