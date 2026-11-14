"""Windows Event Log collector for NetPulse 2.0.

Runs only on Windows.  Reads actual Windows Event Log records using
subprocess calls to Get-WinEvent via PowerShell with fixed, reviewed
filter parameters.

Design principles:
- Uses incremental checkpoints (last EventRecordID per channel/provider).
- Never re-reads the entire log on every cycle.
- Returns structured event dicts suitable for upload to /api/v2/windows-events.
- Fails gracefully on non-Windows platforms or access-denied channels.
- Never constructs shell commands from user-supplied values.
- Respects Windows access control — reports access-denied as unsupported.
- Does NOT create fake events on non-Windows systems.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import platform
import subprocess
import sys
import time
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger("agent_v2.collector.windows_events")

# ---------------------------------------------------------------------------
# Platform guard
# ---------------------------------------------------------------------------

IS_WINDOWS = platform.system() == "Windows"

# ---------------------------------------------------------------------------
# Windows bugcheck stop code map (decimal / hex normalisation)
# ---------------------------------------------------------------------------

BUGCHECK_CODES: dict[int, str] = {
    0x000000EF: "CRITICAL_PROCESS_DIED",
    0x0000003B: "SYSTEM_SERVICE_EXCEPTION",
    0x0000000A: "IRQL_NOT_LESS_OR_EQUAL",
    0x00000050: "PAGE_FAULT_IN_NONPAGED_AREA",
    0x00000124: "WHEA_UNCORRECTABLE_ERROR",
    0x0000007B: "INACCESSIBLE_BOOT_DEVICE",
}


def normalize_bugcheck_code(raw: Any) -> tuple[int | None, str]:
    """Return (normalized_int, hex_string) from a decimal or hex bugcheck code.

    Windows Kernel-Power Event ID 41 delivers BugcheckCode as a decimal
    integer inside the event XML properties.  This function normalises both
    decimal and hexadecimal string representations.

    Returns (None, 'unknown') if the value cannot be parsed.
    """
    if raw is None:
        return None, "unknown"
    try:
        if isinstance(raw, int):
            code = raw
        elif isinstance(raw, str):
            raw = raw.strip()
            if raw.lower().startswith("0x"):
                code = int(raw, 16)
            else:
                code = int(raw, 10)
        else:
            return None, "unknown"
        return code, f"0x{code:08X}"
    except (ValueError, TypeError):
        return None, "unknown"


def lookup_bugcheck_name(code: int | None) -> str:
    """Return the Windows stop-code name for a normalised code, or 'unknown'."""
    if code is None:
        return "unknown"
    return BUGCHECK_CODES.get(code, "unknown")


# ---------------------------------------------------------------------------
# PowerShell runner — fixed queries only
# ---------------------------------------------------------------------------

_PWSH_TIMEOUT = 30  # seconds


def _run_powershell(script: str) -> tuple[str | None, str | None]:
    """Run a PowerShell script and return (stdout, error_message).

    Security: only fixed, reviewed scripts are accepted as the script
    argument.  Never call this with user-supplied text.
    """
    if not IS_WINDOWS:
        return None, "not_windows"

    try:
        result = subprocess.run(
            [
                "powershell.exe",
                "-NonInteractive",
                "-NoProfile",
                "-ExecutionPolicy", "Bypass",
                "-Command", script,
            ],
            capture_output=True,
            text=True,
            timeout=_PWSH_TIMEOUT,
        )
        stdout = result.stdout.strip() if result.stdout else ""
        stderr = result.stderr.strip() if result.stderr else ""
        if result.returncode != 0 and not stdout:
            return None, stderr or f"exit_code={result.returncode}"
        return stdout or None, None
    except subprocess.TimeoutExpired:
        return None, "timeout"
    except FileNotFoundError:
        return None, "powershell_not_found"
    except Exception as exc:
        return None, str(exc)


# ---------------------------------------------------------------------------
# Event parsing helpers
# ---------------------------------------------------------------------------

def _win_event_time_to_ms(time_created: str) -> int | None:
    """Parse a PowerShell /Format:List TimeCreated value to epoch milliseconds."""
    # Expect ISO-like: "12/25/2024 10:30:00 AM" or ISO 8601
    for fmt in (
        "%m/%d/%Y %I:%M:%S %p",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%dT%H:%M:%S.%f",
        "%Y-%m-%d %H:%M:%S",
    ):
        try:
            dt = datetime.strptime(time_created.strip(), fmt)
            # Treat as UTC (Get-WinEvent returns local time by default; for
            # a college lab environment all machines share one timezone)
            dt = dt.replace(tzinfo=timezone.utc)
            return int(dt.timestamp() * 1000)
        except ValueError:
            continue
    return None


def _make_fingerprint(host_id: str, channel: str, provider: str, record_id: int) -> str:
    """Create a stable deduplication fingerprint for a Windows event."""
    raw = f"{host_id}:{channel}:{provider}:{record_id}"
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


# ---------------------------------------------------------------------------
# Fixed PowerShell query scripts
# ---------------------------------------------------------------------------

def _build_system_events_query(since_record_id: int | None, since_time_ms: int | None) -> str:
    """Build a fixed PowerShell script to query System log events of interest.

    Uses -FilterHashtable to push filtering down to the Windows event subsystem.
    StartTime is derived from the checkpoint or a 24-hour default lookback.
    """
    # Determine StartTime
    from datetime import timedelta
    if since_time_ms is not None:
        start_dt = datetime.fromtimestamp(since_time_ms / 1000, tz=timezone.utc)
    else:
        # Default initial scan: last 24 hours
        start_dt = datetime.now(tz=timezone.utc) - timedelta(hours=24)

    start_str = start_dt.strftime("%Y-%m-%dT%H:%M:%S")

    # We use a compound query approach: query the System channel for a fixed
    # list of event IDs from approved providers. The script outputs JSON.
    script = f"""
$ErrorActionPreference = 'SilentlyContinue'
$results = @()
$filterSystem = @{{
    LogName = 'System'
    Id = 41, 6005, 6006, 6008, 1001, 1074, 12, 13
    StartTime = [datetime]::Parse('{start_str}')
}}
try {{
    $events = Get-WinEvent -FilterHashtable $filterSystem -MaxEvents 500 -ErrorAction SilentlyContinue
    foreach ($e in $events) {{
        $results += [PSCustomObject]@{{
            RecordId = $e.RecordId
            TimeCreated = $e.TimeCreated.ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ss')
            Id = $e.Id
            ProviderName = $e.ProviderName
            LevelDisplayName = $e.LevelDisplayName
            Level = $e.Level
            Message = ($e.Message -replace '\\r\\n', ' ' -replace '\\n', ' ')[0..2000] -join ''
            Channel = 'System'
            Properties = ($e.Properties | ForEach-Object {{ $_.Value }}) -join '|'
        }}
    }}
}} catch {{}}
$results | ConvertTo-Json -Depth 3 -Compress
"""
    return script.strip()


def _build_application_events_query(since_time_ms: int | None) -> str:
    """Build a fixed query for Application log events (crashes, .NET errors)."""
    if since_time_ms is not None:
        start_dt = datetime.fromtimestamp(since_time_ms / 1000, tz=timezone.utc)
    else:
        from datetime import timedelta
        start_dt = datetime.now(tz=timezone.utc) - timedelta(hours=24)

    start_str = start_dt.strftime("%Y-%m-%dT%H:%M:%S")

    script = f"""
$ErrorActionPreference = 'SilentlyContinue'
$results = @()
$filterApp = @{{
    LogName = 'Application'
    Id = 1000, 1001, 1026
    StartTime = [datetime]::Parse('{start_str}')
}}
try {{
    $events = Get-WinEvent -FilterHashtable $filterApp -MaxEvents 200 -ErrorAction SilentlyContinue
    foreach ($e in $events) {{
        $results += [PSCustomObject]@{{
            RecordId = $e.RecordId
            TimeCreated = $e.TimeCreated.ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ss')
            Id = $e.Id
            ProviderName = $e.ProviderName
            LevelDisplayName = $e.LevelDisplayName
            Level = $e.Level
            Message = ($e.Message -replace '\\r\\n', ' ' -replace '\\n', ' ')[0..2000] -join ''
            Channel = 'Application'
            Properties = ($e.Properties | ForEach-Object {{ $_.Value }}) -join '|'
        }}
    }}
}} catch {{}}
$results | ConvertTo-Json -Depth 3 -Compress
"""
    return script.strip()


def _build_whea_events_query(since_time_ms: int | None) -> str:
    """Build a fixed query for WHEA hardware error events."""
    if since_time_ms is not None:
        start_dt = datetime.fromtimestamp(since_time_ms / 1000, tz=timezone.utc)
    else:
        from datetime import timedelta
        start_dt = datetime.now(tz=timezone.utc) - timedelta(hours=24)

    start_str = start_dt.strftime("%Y-%m-%dT%H:%M:%S")

    script = f"""
$ErrorActionPreference = 'SilentlyContinue'
$results = @()
$filterWhea = @{{
    LogName = 'System'
    ProviderName = 'Microsoft-Windows-WHEA-Logger'
    StartTime = [datetime]::Parse('{start_str}')
}}
try {{
    $events = Get-WinEvent -FilterHashtable $filterWhea -MaxEvents 100 -ErrorAction SilentlyContinue
    foreach ($e in $events) {{
        $results += [PSCustomObject]@{{
            RecordId = $e.RecordId
            TimeCreated = $e.TimeCreated.ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ss')
            Id = $e.Id
            ProviderName = $e.ProviderName
            LevelDisplayName = $e.LevelDisplayName
            Level = $e.Level
            Message = ($e.Message -replace '\\r\\n', ' ' -replace '\\n', ' ')[0..2000] -join ''
            Channel = 'System'
            Properties = ($e.Properties | ForEach-Object {{ $_.Value }}) -join '|'
        }}
    }}
}} catch {{}}
$results | ConvertTo-Json -Depth 3 -Compress
"""
    return script.strip()


_PHYSICAL_DISK_QUERY = r"""
$ErrorActionPreference = 'SilentlyContinue'
$results = @()
try {
    $disks = Get-PhysicalDisk -ErrorAction SilentlyContinue
    foreach ($d in $disks) {
        $rel = $null
        try { $rel = $d | Get-StorageReliabilityCounter -ErrorAction SilentlyContinue } catch {}
        $results += [PSCustomObject]@{
            DeviceId       = $d.DeviceId
            FriendlyName   = $d.FriendlyName
            Model          = $d.Model
            SerialNumber   = $d.SerialNumber
            HealthStatus   = $d.HealthStatus
            OperationalStatus = $d.OperationalStatus
            MediaType      = $d.MediaType
            Size           = $d.Size
            Temperature          = if ($rel) { $rel.Temperature } else { $null }
            TemperatureMax       = if ($rel) { $rel.TemperatureMax } else { $null }
            Wear                 = if ($rel) { $rel.Wear } else { $null }
            PowerOnHours         = if ($rel) { $rel.PowerOnHours } else { $null }
            ReadErrorsCorrected  = if ($rel) { $rel.ReadErrorsCorrected } else { $null }
            ReadErrorsUncorrected = if ($rel) { $rel.ReadErrorsUncorrected } else { $null }
            WriteErrorsCorrected = if ($rel) { $rel.WriteErrorsCorrected } else { $null }
            WriteErrorsUncorrected = if ($rel) { $rel.WriteErrorsUncorrected } else { $null }
            ReliabilitySupported = if ($rel) { $true } else { $false }
        }
    }
} catch {}
$results | ConvertTo-Json -Depth 3 -Compress
"""


# ---------------------------------------------------------------------------
# Event classifier
# ---------------------------------------------------------------------------

def classify_system_event(event: dict) -> dict | None:
    """Classify a raw System log event into a structured alert payload.

    Returns a dict with 'alert_type', 'severity', 'rule_id', and evidence,
    or None if the event does not map to a known alert condition.

    Uses provider + event_id as the discriminator, NOT event_id alone.
    """
    provider = (event.get("ProviderName") or "").strip()
    event_id = int(event.get("Id") or 0)
    level = int(event.get("Level") or 4)
    message = (event.get("Message") or "")[:2000]
    record_id = event.get("RecordId")
    time_str = event.get("TimeCreated", "")
    properties_raw = event.get("Properties") or ""
    props = properties_raw.split("|") if properties_raw else []

    result_base = {
        "channel": "System",
        "provider": provider,
        "event_id": event_id,
        "event_record_id": record_id,
        "event_time_str": time_str,
        "level": level,
        "message_excerpt": message[:500],
    }

    # Kernel-Power 41 — dirty shutdown / possible bugcheck
    if provider == "Microsoft-Windows-Kernel-Power" and event_id == 41:
        bugcheck_raw = props[1] if len(props) > 1 else None
        bugcheck_code, bugcheck_hex = normalize_bugcheck_code(bugcheck_raw)
        bugcheck_name = lookup_bugcheck_name(bugcheck_code)

        if bugcheck_code and bugcheck_code != 0:
            # Actual bugcheck confirmed
            return {
                **result_base,
                "alert_type": "bugcheck",
                "rule_id": "rule-win-bugcheck",
                "severity": "critical",
                "confidence": "confirmed_bugcheck",
                "stop_code_raw": str(bugcheck_raw),
                "stop_code_hex": bugcheck_hex,
                "stop_code_name": bugcheck_name,
                "stop_code_params": props[2:6] if len(props) >= 6 else props[2:],
            }
        else:
            # Kernel-Power 41 without bugcheck code = dirty/unexpected shutdown
            return {
                **result_base,
                "alert_type": "unexpected_shutdown",
                "rule_id": "rule-win-unexpected-shutdown",
                "severity": "warning",
                "confidence": "dirty_shutdown_no_bugcheck",
                "stop_code_raw": None,
                "stop_code_hex": None,
                "stop_code_name": "unknown",
            }

    # EventLog 6008 — previous shutdown unexpected
    if provider == "EventLog" and event_id == 6008:
        return {
            **result_base,
            "alert_type": "unexpected_shutdown",
            "rule_id": "rule-win-unexpected-shutdown",
            "severity": "warning",
            "confidence": "eventlog_6008_unexpected_shutdown",
        }

    # WER-SystemErrorReporting 1001 — Windows bugcheck report
    # IMPORTANT: distinguish from Application log Event ID 1001 (Windows Error
    # Reporting for user apps) by provider name.
    if provider == "WER-SystemErrorReporting" and event_id == 1001:
        # Extract bugcheck code from message (format varies by Windows version)
        import re
        bc_match = re.search(r"(?:BugcheckCode|stop code)[:\s]+0x([0-9A-Fa-f]+)", message, re.IGNORECASE)
        if bc_match:
            bugcheck_code, bugcheck_hex = normalize_bugcheck_code("0x" + bc_match.group(1))
        else:
            bugcheck_code, bugcheck_hex = None, "unknown"
        bugcheck_name = lookup_bugcheck_name(bugcheck_code)
        return {
            **result_base,
            "alert_type": "bugcheck",
            "rule_id": "rule-win-bugcheck",
            "severity": "critical",
            "confidence": "wer_bugcheck_report",
            "stop_code_raw": bc_match.group(0) if bc_match else None,
            "stop_code_hex": bugcheck_hex,
            "stop_code_name": bugcheck_name,
        }

    # User32 1074 — planned shutdown/restart (informational, no alert)
    if provider == "User32" and event_id == 1074:
        return None  # planned, do not alert

    # Kernel-General 12 / 13 — OS start/stop (informational)
    if provider == "Microsoft-Windows-Kernel-General" and event_id in (12, 13):
        return None  # informational lifecycle, no alert

    # EventLog 6005/6006 — event log started/stopped (informational)
    if provider == "EventLog" and event_id in (6005, 6006):
        return None

    return None


def classify_application_event(event: dict) -> dict | None:
    """Classify an Application log event into a structured alert payload."""
    provider = (event.get("ProviderName") or "").strip()
    event_id = int(event.get("Id") or 0)
    message = (event.get("Message") or "")[:2000]
    record_id = event.get("RecordId")
    time_str = event.get("TimeCreated", "")
    properties_raw = event.get("Properties") or ""
    props = properties_raw.split("|") if properties_raw else []

    result_base = {
        "channel": "Application",
        "provider": provider,
        "event_id": event_id,
        "event_record_id": record_id,
        "event_time_str": time_str,
        "message_excerpt": message[:500],
    }

    # Application Error 1000 — faulting application crash
    if provider == "Application Error" and event_id == 1000:
        # Property order for Event ID 1000:
        # 0: app name, 1: app version, 2: app timestamp, 3: faulting module,
        # 4: module version, 5: module timestamp, 6: exception code,
        # 7: fault offset, 8: process id, 9: start time, 10: app path, 11: module path
        return {
            **result_base,
            "alert_type": "app_crash",
            "rule_id": "rule-app-crash",
            "severity": "warning",
            "app_name": props[0] if len(props) > 0 else "unknown",
            "app_version": props[1] if len(props) > 1 else "unknown",
            "faulting_module": props[3] if len(props) > 3 else "unknown",
            "module_version": props[4] if len(props) > 4 else "unknown",
            "exception_code": props[6] if len(props) > 6 else "unknown",
            "process_id": props[8] if len(props) > 8 else "unknown",
        }

    # WER 1001 in Application log — user-mode app crash report.
    # NOTE: provider is "Windows Error Reporting", NOT "WER-SystemErrorReporting".
    #
    # IMPORTANT: Windows Store / Windows Update installer failures also emit
    # Event ID 1001 from "Windows Error Reporting" with an event name such as
    # "StoreAgentInstallFailure1" in Properties[2].  These are NOT application
    # crashes.  Only treat WER 1001 as an app crash when the event name
    # (Properties[2]) is from the confirmed crash-report allowlist.
    #
    # Confirmed crash event names:
    #   APPCRASH       — classic user-mode application crash
    #   BEX / BEX64    — buffer overflow exception
    #   CLR20r3        — managed (.NET) crash via Watson
    #   APPCRASH64     — 64-bit variant
    _WER_CRASH_EVENT_NAMES = frozenset({
        "APPCRASH", "APPCRASH64", "BEX", "BEX64", "CLR20r3",
    })
    if provider == "Windows Error Reporting" and event_id == 1001:
        event_name = props[2].strip() if len(props) > 2 else ""
        if event_name not in _WER_CRASH_EVENT_NAMES:
            # Not a genuine application crash — Windows Store/Update/other WER report.
            return None
        return {
            **result_base,
            "alert_type": "app_crash_report",
            "rule_id": "rule-app-crash",
            "severity": "warning",
            "app_name": props[0] if props else "unknown",
            "wer_event_name": event_name,
            "exception_code": props[6] if len(props) > 6 else "unknown",
        }

    # .NET Runtime 1026 — managed code exception
    if event_id == 1026 and "Runtime" in provider:
        return {
            **result_base,
            "alert_type": "dotnet_exception",
            "rule_id": "rule-app-crash",
            "severity": "warning",
        }

    return None


# ---------------------------------------------------------------------------
# WHEA event ID → severity mapping
# Source: https://learn.microsoft.com/en-us/windows-hardware/drivers/whea/whea-hardware-error-events
# Validated against real-world Microsoft Community reports:
#   https://learn.microsoft.com/en-us/answers/questions/3276313/whea-logger-event-17
#   https://learn.microsoft.com/en-us/answers/questions/5792975/
#   https://learn.microsoft.com/en-us/answers/questions/897519/
# ---------------------------------------------------------------------------
# Fatal / uncorrected events (severity → critical):
#   1  = WHEA_MACHINE_CHECK_EXCEPTION  (fatal machine-check exception)
#   18 = WHEA_UNCORRECTED_ERROR        (fatal / uncorrected machine-check hardware error)
# Corrected events (severity → warning):
#   17 = WHEA_CORRECTED_ERROR          (corrected PCIe hardware error)
#   19 = WHEA_CORRECTED_ERROR          (corrected platform memory hardware error)
# Corrected-error recurrence escalation (severity → critical):
#   32 = WHEA_PROCESS_CORRECTED_ERROR_THRESHOLD (corrected-error rate exceeded threshold;
#        hardware degradation escalation — classify as critical)
# Generic / ambiguous IDs — use Windows Level as supporting evidence:
#   16 = WHEA_GENERIC_ERROR  (may be corrected or uncorrected — Level is used as fallback)
# All other IDs: use Windows Level as fallback.
#
# NOTE: IDs 17 and 18 are commonly confused.
#   ID 17 — observed as "corrected PCI Express hardware error" in real event logs.
#   ID 18 — observed as "fatal hardware error has occurred" in real event logs.
# Level alone must NOT be used as the sole discriminator for these two IDs.

_WHEA_FATAL_IDS = frozenset({1, 18})
_WHEA_CORRECTED_IDS = frozenset({17, 19})
_WHEA_ESCALATION_IDS = frozenset({32})


def classify_whea_event(event: dict) -> dict | None:
    """Classify a WHEA hardware error event.

    Uses event ID as the primary discriminator (not Windows Level alone),
    because Level alone does not reliably distinguish corrected from fatal
    WHEA events across all Windows versions and hardware configurations.
    Level is used only as a fallback for unrecognised IDs.

    Validated ID→severity mapping (Microsoft-Windows-WHEA-Logger):
      ID  1 → critical  (fatal machine-check exception)
      ID 17 → warning   (corrected PCIe hardware error)
      ID 18 → critical  (fatal/uncorrected machine-check hardware error)
      ID 19 → warning   (corrected platform memory hardware error)
      ID 32 → critical  (corrected-error threshold exceeded; escalation)
      others → Level-based fallback (Level ≤ 2 → critical, else → warning)
    """
    provider = (event.get("ProviderName") or "").strip()
    if "WHEA" not in provider:
        return None

    event_id = int(event.get("Id") or 0)
    level = int(event.get("Level") or 4)

    if event_id in _WHEA_FATAL_IDS:
        severity = "critical"
        confidence = "whea_fatal_or_uncorrected"
    elif event_id in _WHEA_CORRECTED_IDS:
        severity = "warning"
        confidence = "whea_corrected"
    elif event_id in _WHEA_ESCALATION_IDS:
        # Corrected-error recurrence threshold crossed — hardware is degrading.
        # Escalate to critical: this is not a one-off corrected error.
        severity = "critical"
        confidence = "whea_corrected_threshold_exceeded"
    else:
        # Unrecognised WHEA event ID: fall back to Windows Level.
        # Level 1 (Critical) or Level 2 (Error) → critical.
        # Level 3 (Warning) or higher → warning.
        # Mark as unknown so callers can distinguish from positively identified events.
        if level <= 2:
            severity = "critical"
            confidence = "whea_unknown_level_critical"
        else:
            severity = "warning"
            confidence = "whea_unknown_level_warning"

    rule_id = "rule-whea-fatal" if severity == "critical" else "rule-whea-corrected"

    return {
        "channel": "System",
        "provider": provider,
        "event_id": event_id,
        "event_record_id": event.get("RecordId"),
        "event_time_str": event.get("TimeCreated", ""),
        "level": level,
        "message_excerpt": (event.get("Message") or "")[:500],
        "alert_type": "whea_hardware_error",
        "rule_id": rule_id,
        "severity": severity,
        "confidence": confidence,
    }


# ---------------------------------------------------------------------------
# Main collector class
# ---------------------------------------------------------------------------

class WindowsEventCollector:
    """Collect Windows Event Log entries relevant to OS health, crashes, and hardware.

    Designed to be registered with the agent scheduler. Maintains per-channel
    checkpoints to avoid re-reading events. On non-Windows platforms, all
    methods return empty results and report 'unsupported'.
    """

    COLLECTION_INTERVAL = int(os.getenv("NETPULSE_WIN_EVENTS_INTERVAL", "60"))
    INITIAL_LOOKBACK_HOURS = int(os.getenv("NETPULSE_WIN_EVENTS_LOOKBACK_HOURS", "24"))

    def __init__(self, agent_id: str, logger_: logging.Logger | None = None) -> None:
        self.agent_id = agent_id
        self.logger = logger_ or logging.getLogger("agent_v2.collector.windows_events")

        # In-memory checkpoints: {channel_key: last_scan_time_ms}
        # Durable checkpoints are persisted to the backend via the
        # /api/v2/windows-events/checkpoint endpoint on each successful scan.
        self._checkpoints: dict[str, int | None] = {
            "System": None,
            "Application": None,
            "WHEA": None,
        }
        self._last_scan_at: dict[str, int] = {}
        self._supported = IS_WINDOWS

    def is_supported(self) -> bool:
        return self._supported

    def set_checkpoint(self, channel: str, scan_time_ms: int) -> None:
        """Update the in-memory checkpoint for a channel."""
        self._checkpoints[channel] = scan_time_ms
        self._last_scan_at[channel] = scan_time_ms

    def get_last_scan_at(self) -> dict[str, int | None]:
        return dict(self._last_scan_at)

    def collect_system_events(self) -> dict:
        """Collect System log events (crashes, shutdowns, kernel events).

        Returns:
            {
                "events": [ <classified event dicts> ],
                "raw_count": int,
                "error": str | None,
                "supported": bool,
                "scan_time_ms": int,
            }
        """
        scan_time_ms = int(time.time() * 1000)

        if not IS_WINDOWS:
            return {
                "events": [], "raw_count": 0,
                "error": "not_windows", "supported": False,
                "scan_time_ms": scan_time_ms,
            }

        since_ms = self._checkpoints.get("System")
        script = _build_system_events_query(None, since_ms)
        stdout, error = _run_powershell(script)

        if error:
            self.logger.warning("win_events_system_error error=%s", error)
            return {
                "events": [], "raw_count": 0,
                "error": error, "supported": True,
                "scan_time_ms": scan_time_ms,
            }

        raw_events = self._parse_json_output(stdout, "System")
        classified = []
        for ev in raw_events:
            provider = (ev.get("ProviderName") or "").strip()
            if provider == "Microsoft-Windows-WHEA-Logger":
                result = classify_whea_event(ev)
            else:
                result = classify_system_event(ev)
            if result is not None:
                result["_raw_record_id"] = ev.get("RecordId")
                result["_raw_time"] = ev.get("TimeCreated")
                classified.append(result)

        self.set_checkpoint("System", scan_time_ms)
        self.logger.info(
            "win_events_system scanned=%d classified=%d since=%s",
            len(raw_events), len(classified),
            "initial" if since_ms is None else "checkpoint",
        )
        return {
            "events": classified,
            "raw_count": len(raw_events),
            "error": None,
            "supported": True,
            "scan_time_ms": scan_time_ms,
        }

    def collect_application_events(self) -> dict:
        """Collect Application log events (app crashes, .NET exceptions)."""
        scan_time_ms = int(time.time() * 1000)

        if not IS_WINDOWS:
            return {
                "events": [], "raw_count": 0,
                "error": "not_windows", "supported": False,
                "scan_time_ms": scan_time_ms,
            }

        since_ms = self._checkpoints.get("Application")
        script = _build_application_events_query(since_ms)
        stdout, error = _run_powershell(script)

        if error:
            self.logger.warning("win_events_application_error error=%s", error)
            return {
                "events": [], "raw_count": 0,
                "error": error, "supported": True,
                "scan_time_ms": scan_time_ms,
            }

        raw_events = self._parse_json_output(stdout, "Application")
        classified = []
        for ev in raw_events:
            result = classify_application_event(ev)
            if result is not None:
                result["_raw_record_id"] = ev.get("RecordId")
                result["_raw_time"] = ev.get("TimeCreated")
                classified.append(result)

        self.set_checkpoint("Application", scan_time_ms)
        self.logger.info(
            "win_events_application scanned=%d classified=%d",
            len(raw_events), len(classified),
        )
        return {
            "events": classified,
            "raw_count": len(raw_events),
            "error": None,
            "supported": True,
            "scan_time_ms": scan_time_ms,
        }

    def collect_physical_disk_health(self) -> dict:
        """Collect physical disk health from Get-PhysicalDisk + Get-StorageReliabilityCounter.

        Returns actual values when supported; reports capability as
        unsupported/unavailable when the driver or hardware does not expose
        reliability counters.
        """
        scan_time_ms = int(time.time() * 1000)

        if not IS_WINDOWS:
            return {
                "disks": [],
                "error": "not_windows",
                "supported": False,
                "scan_time_ms": scan_time_ms,
            }

        stdout, error = _run_powershell(_PHYSICAL_DISK_QUERY)
        if error:
            self.logger.warning("win_disk_health_error error=%s", error)
            return {
                "disks": [],
                "error": error,
                "supported": True,
                "scan_time_ms": scan_time_ms,
            }

        disks = self._parse_json_output(stdout, "disk_health")
        # Ensure list form
        if isinstance(disks, dict):
            disks = [disks]

        # Annotate each disk with alert eligibility
        for disk in disks:
            health = (disk.get("HealthStatus") or "").lower()
            disk["_alert_eligible"] = health in ("warning", "unhealthy")
            disk["_alert_severity"] = (
                "critical" if health == "unhealthy" else
                "warning" if health == "warning" else "none"
            )

        self.logger.info(
            "win_disk_health disks=%d", len(disks)
        )
        return {
            "disks": disks,
            "error": None,
            "supported": True,
            "scan_time_ms": scan_time_ms,
        }

    def _parse_json_output(self, stdout: str | None, context: str) -> list:
        """Parse PowerShell ConvertTo-Json output into a list of dicts."""
        if not stdout:
            return []
        try:
            data = json.loads(stdout)
            if isinstance(data, dict):
                return [data]
            if isinstance(data, list):
                return data
        except json.JSONDecodeError as exc:
            self.logger.warning(
                "win_events_json_parse_error context=%s error=%s", context, exc
            )
        return []

    def build_event_fingerprint(self, host_id: str, channel: str, provider: str, record_id: Any) -> str:
        """Return a stable fingerprint for a Windows event record."""
        return _make_fingerprint(host_id, channel, str(provider), int(record_id or 0))
