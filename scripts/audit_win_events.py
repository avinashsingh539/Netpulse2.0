"""Live Windows Event audit script for Phase 1.5 acceptance testing.

Run from the project root: python scripts/audit_win_events.py
"""
import json
import sys
import time
sys.path.insert(0, '.')

from agent_v2.collectors.windows_events import (
    _run_powershell,
    _build_system_events_query,
    _build_application_events_query,
    _PHYSICAL_DISK_QUERY,
    IS_WINDOWS,
    classify_system_event,
    classify_application_event,
    classify_whea_event,
    normalize_bugcheck_code,
    lookup_bugcheck_name,
)

SEP = "=" * 70

def run():
    print(SEP)
    print("NetPulse 2.0 — Windows Event Audit")
    print(f"Platform: {'Windows' if IS_WINDOWS else 'Non-Windows'}")
    print(SEP)

    if not IS_WINDOWS:
        print("Not running on Windows — collector returns supported=False.")
        return

    # --- System Events ---
    print("\n[1] SYSTEM LOG QUERY (last 24h, IDs: 41, 6005, 6006, 6008, 1001, 1074, 12, 13)")
    script = _build_system_events_query(None, None)
    stdout, err = _run_powershell(script)
    if err:
        print(f"  ERROR: {err}")
    else:
        raw = json.loads(stdout) if stdout else []
        if isinstance(raw, dict):
            raw = [raw]
        print(f"  Raw records returned: {len(raw)}")
        classified = []
        for ev in raw:
            provider = (ev.get("ProviderName") or "").strip()
            if "WHEA" in provider:
                r = classify_whea_event(ev)
            else:
                r = classify_system_event(ev)
            if r:
                classified.append(r)
            print(f"  RecordId={ev.get('RecordId'):>8}  Id={str(ev.get('Id')):>5}  "
                  f"Provider={provider[:45]:<45}  "
                  f"Level={ev.get('Level')}  Time={ev.get('TimeCreated')}")
            if r:
                print(f"              -> CLASSIFIED: alert_type={r.get('alert_type')} "
                      f"rule={r.get('rule_id')} confidence={r.get('confidence')}")
                if r.get('stop_code_hex'):
                    print(f"                 stop_code={r.get('stop_code_hex')} "
                          f"name={r.get('stop_code_name')}")
            else:
                print(f"              -> (informational / not alertable)")
        print(f"\n  Classified (alertable): {len(classified)}")

    # --- Application Events ---
    print(f"\n[2] APPLICATION LOG QUERY (last 24h, IDs: 1000, 1001, 1026)")
    script = _build_application_events_query(None)
    stdout, err = _run_powershell(script)
    if err:
        print(f"  ERROR: {err}")
    else:
        raw = json.loads(stdout) if stdout else []
        if isinstance(raw, dict):
            raw = [raw]
        print(f"  Raw records returned: {len(raw)}")
        classified_app = []
        for ev in raw:
            r = classify_application_event(ev)
            if r:
                classified_app.append(r)
            provider = (ev.get("ProviderName") or "").strip()
            print(f"  RecordId={ev.get('RecordId'):>8}  Id={str(ev.get('Id')):>5}  "
                  f"Provider={provider[:45]:<45}  Time={ev.get('TimeCreated')}")
            if r:
                print(f"              -> CLASSIFIED: {r.get('alert_type')} "
                      f"app={r.get('app_name')} exc={r.get('exception_code')}")
        print(f"\n  Classified (alertable): {len(classified_app)}")

    # --- Physical Disk Health ---
    print(f"\n[3] PHYSICAL DISK HEALTH (Get-PhysicalDisk + Get-StorageReliabilityCounter)")
    stdout, err = _run_powershell(_PHYSICAL_DISK_QUERY)
    if err:
        print(f"  ERROR: {err}")
    else:
        disks = json.loads(stdout) if stdout else []
        if isinstance(disks, dict):
            disks = [disks]
        if not disks:
            print("  No disks returned (or no output from PowerShell)")
        for d in disks:
            print(f"  Disk: {d.get('FriendlyName')} / {d.get('Model')}")
            print(f"    DeviceId={d.get('DeviceId')} SerialNumber={d.get('SerialNumber')}")
            print(f"    HealthStatus={d.get('HealthStatus')} OperationalStatus={d.get('OperationalStatus')}")
            print(f"    MediaType={d.get('MediaType')} Size={d.get('Size')}")
            rel_ok = d.get('ReliabilitySupported')
            print(f"    ReliabilitySupported={rel_ok}")
            if rel_ok:
                print(f"    Temperature={d.get('Temperature')} / Max={d.get('TemperatureMax')}")
                print(f"    Wear={d.get('Wear')} PowerOnHours={d.get('PowerOnHours')}")
                print(f"    ReadErrors: Corrected={d.get('ReadErrorsCorrected')} Uncorrected={d.get('ReadErrorsUncorrected')}")
                print(f"    WriteErrors: Corrected={d.get('WriteErrorsCorrected')} Uncorrected={d.get('WriteErrorsUncorrected')}")
            else:
                print(f"    ReliabilityCounters: NOT SUPPORTED by this hardware/driver")

    # --- Checkpoint status ---
    print(f"\n[4] CHECKPOINT STATUS")
    print("  Checkpoints are currently in-memory only (lost on agent restart).")
    print("  Durable checkpoint persistence via /api/v2/windows-events/checkpoint")
    print("  endpoint is PENDING IMPLEMENTATION (see audit findings).")

    print(f"\n{SEP}")
    print("Audit complete.")
    print(SEP)


if __name__ == "__main__":
    run()
