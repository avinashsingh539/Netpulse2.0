import os, sys, json, urllib.request, urllib.error

def main():
    base = os.getenv("NETPULSE_SERVER_URL", "").rstrip("/")
    token = os.getenv("NETPULSE_AGENT_TOKEN", "")
    agent_id = os.getenv("NETPULSE_TEST_AGENT_ID", "NETPULSE-TEST-CLIENT")
    if not base or not token:
        print("FAIL: set NETPULSE_SERVER_URL and NETPULSE_AGENT_TOKEN")
        return 1
    def req(path, method="GET", data=None):
        url = base + path
        r = urllib.request.Request(url, data=data, method=method, headers={"Content-Type":"application/json","X-Agent-Token":token} if data is not None else {"X-Agent-Token":token})
        with urllib.request.urlopen(r, timeout=10) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    ok=True
    try:
        st, body = req("/health")
        print("health:", st, body.get("status"))
        assert st==200 and body.get("status")=="ok"
    except Exception as e:
        print("FAIL health:", e); ok=False
    # submit report
    from datetime import datetime, timezone
    report = {"agent_id":agent_id,"timestamp":datetime.now(timezone.utc).isoformat(),"network":{"interface_status":"up"},"metrics":{"gateway_reachable":True,"dns_resolved":True},"interfaces":[],"connectivity":{"internet_status":"working"}}
    try:
        st, body = req("/api/v1/reports", "POST", json.dumps(report).encode())
        print("report:", st)
        assert st in (200,202)
    except Exception as e:
        print("FAIL report:", e); ok=False
    for path in ["/api/v1/devices","/api/v1/heartbeat",f"/api/v1/devices/{agent_id}/latest","/api/v1/alerts"]:
        try:
            st, body = req(path)
            print(path, ":", st, "OK")
        except Exception as e:
            print("FAIL", path, ":", e); ok=False
    return 0 if ok else 1

if __name__=="__main__":
    sys.exit(main())
