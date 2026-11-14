"""Agent-side tests for Windows Event Log collector.

Tests cover:
- System log event classification (all approved providers).
- Application log event classification.
- Bugcheck event parsing (Kernel-Power 41, WER-SystemErrorReporting 1001).
- EventLog 6008 parsing.
- User32 1074 planned restart — no alert.
- Application Error 1000 parsing.
- .NET Runtime 1026 parsing.
- WHEA event parsing.
- Bugcheck code normalisation (decimal to hex).
- Known stop code names.
- Unknown stop codes preserved without false names.
- Fingerprint deduplication.
- Non-Windows platform graceful skip.
"""

from __future__ import annotations

import os
import sys
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from agent_v2.collectors.windows_events import (
    WindowsEventCollector,
    classify_system_event,
    classify_application_event,
    classify_whea_event,
    normalize_bugcheck_code,
    lookup_bugcheck_name,
    _make_fingerprint,
    IS_WINDOWS,
)


# ---------------------------------------------------------------------------
# Windows bugcheck normalisation tests
# ---------------------------------------------------------------------------

class TestBugcheckNormalisation:
    def test_decimal_239_is_EF(self):
        """Decimal 239 must normalize to 0x000000EF."""
        code, hex_str = normalize_bugcheck_code(239)
        assert code == 0x000000EF
        assert hex_str == "0x000000EF"

    def test_hex_string_EF(self):
        code, hex_str = normalize_bugcheck_code("0x000000EF")
        assert code == 0x000000EF
        assert hex_str == "0x000000EF"

    def test_decimal_59_is_3B(self):
        code, _ = normalize_bugcheck_code(59)
        assert code == 0x0000003B

    def test_decimal_10_is_0A(self):
        code, _ = normalize_bugcheck_code(10)
        assert code == 0x0000000A

    def test_decimal_80_is_50(self):
        code, _ = normalize_bugcheck_code(80)
        assert code == 0x00000050

    def test_decimal_292_is_124(self):
        code, _ = normalize_bugcheck_code(292)
        assert code == 0x00000124

    def test_decimal_123_is_7B(self):
        code, _ = normalize_bugcheck_code(123)
        assert code == 0x0000007B

    def test_zero_code(self):
        code, hex_str = normalize_bugcheck_code(0)
        assert code == 0

    def test_none_code(self):
        code, hex_str = normalize_bugcheck_code(None)
        assert code is None
        assert hex_str == "unknown"

    def test_invalid_string(self):
        code, hex_str = normalize_bugcheck_code("not_a_number")
        assert code is None
        assert hex_str == "unknown"


class TestBugcheckNames:
    def test_all_six_known_codes(self):
        expected = [
            (0x000000EF, "CRITICAL_PROCESS_DIED"),
            (0x0000003B, "SYSTEM_SERVICE_EXCEPTION"),
            (0x0000000A, "IRQL_NOT_LESS_OR_EQUAL"),
            (0x00000050, "PAGE_FAULT_IN_NONPAGED_AREA"),
            (0x00000124, "WHEA_UNCORRECTABLE_ERROR"),
            (0x0000007B, "INACCESSIBLE_BOOT_DEVICE"),
        ]
        for code, name in expected:
            assert lookup_bugcheck_name(code) == name

    def test_unknown_code_returns_unknown(self):
        assert lookup_bugcheck_name(0xDEADBEEF) == "unknown"

    def test_none_returns_unknown(self):
        assert lookup_bugcheck_name(None) == "unknown"


# ---------------------------------------------------------------------------
# System event classification
# ---------------------------------------------------------------------------

def _make_event(provider, event_id, level=4, message="", record_id=1, time="2024-01-01T10:00:00", props=""):
    return {
        "ProviderName": provider,
        "Id": event_id,
        "Level": level,
        "Message": message,
        "RecordId": record_id,
        "TimeCreated": time,
        "Properties": props,
        "Channel": "System",
    }


class TestSystemEventClassification:
    def test_kernel_power_41_with_bugcheck(self):
        """Kernel-Power 41 with BugcheckCode > 0 → confirmed bugcheck."""
        # Properties[1] = BugcheckCode (decimal 239 = 0xEF = CRITICAL_PROCESS_DIED)
        ev = _make_event(
            "Microsoft-Windows-Kernel-Power", 41,
            props="1|239|0|0|0|0",
        )
        result = classify_system_event(ev)
        assert result is not None
        assert result["alert_type"] == "bugcheck"
        assert result["rule_id"] == "rule-win-bugcheck"
        assert result["severity"] == "critical"
        assert result["stop_code_hex"] == "0x000000EF"
        assert result["stop_code_name"] == "CRITICAL_PROCESS_DIED"
        assert result["confidence"] == "confirmed_bugcheck"

    def test_kernel_power_41_zero_bugcheck(self):
        """Kernel-Power 41 with BugcheckCode 0 → dirty/unexpected shutdown, not BSOD."""
        ev = _make_event(
            "Microsoft-Windows-Kernel-Power", 41,
            props="1|0|0|0|0|0",
        )
        result = classify_system_event(ev)
        assert result is not None
        assert result["alert_type"] == "unexpected_shutdown"
        assert result["rule_id"] == "rule-win-unexpected-shutdown"
        assert result["severity"] == "warning"
        assert result["stop_code_hex"] is None
        assert result["confidence"] == "dirty_shutdown_no_bugcheck"

    def test_kernel_power_41_missing_props(self):
        """Kernel-Power 41 with no properties → unexpected shutdown."""
        ev = _make_event("Microsoft-Windows-Kernel-Power", 41)
        result = classify_system_event(ev)
        assert result is not None
        assert result["alert_type"] == "unexpected_shutdown"

    def test_eventlog_6008_unexpected_shutdown(self):
        """EventLog 6008 → unexpected shutdown alert."""
        ev = _make_event("EventLog", 6008)
        result = classify_system_event(ev)
        assert result is not None
        assert result["alert_type"] == "unexpected_shutdown"
        assert result["rule_id"] == "rule-win-unexpected-shutdown"
        assert result["confidence"] == "eventlog_6008_unexpected_shutdown"

    def test_wer_system_error_1001_with_stopcode(self):
        """WER-SystemErrorReporting 1001 with stop code in message → bugcheck."""
        ev = _make_event(
            "WER-SystemErrorReporting", 1001,
            message="A dump was saved in: C:\\Windows\\MEMORY.DMP  stop code: 0x000000EF  Parameters: 0x0, 0x0, 0x0, 0x0",
        )
        result = classify_system_event(ev)
        assert result is not None
        assert result["alert_type"] == "bugcheck"
        assert result["rule_id"] == "rule-win-bugcheck"
        assert result["stop_code_hex"] == "0x000000EF"
        assert result["stop_code_name"] == "CRITICAL_PROCESS_DIED"

    def test_wer_system_error_1001_no_stopcode(self):
        """WER-SystemErrorReporting 1001 without stop code → bugcheck with unknown code."""
        ev = _make_event(
            "WER-SystemErrorReporting", 1001,
            message="A system error dump was saved.",
        )
        result = classify_system_event(ev)
        assert result is not None
        assert result["alert_type"] == "bugcheck"
        assert result["stop_code_hex"] == "unknown"

    def test_user32_1074_planned_restart_no_alert(self):
        """User32 1074 (planned restart) → no alert."""
        ev = _make_event("User32", 1074)
        result = classify_system_event(ev)
        assert result is None, "Planned restarts must not generate alerts"

    def test_kernel_general_12_no_alert(self):
        """Kernel-General 12 (OS boot) → informational, no alert."""
        ev = _make_event("Microsoft-Windows-Kernel-General", 12)
        result = classify_system_event(ev)
        assert result is None

    def test_kernel_general_13_no_alert(self):
        """Kernel-General 13 (OS shutdown) → informational, no alert."""
        ev = _make_event("Microsoft-Windows-Kernel-General", 13)
        result = classify_system_event(ev)
        assert result is None

    def test_eventlog_6005_no_alert(self):
        ev = _make_event("EventLog", 6005)
        result = classify_system_event(ev)
        assert result is None

    def test_eventlog_6006_no_alert(self):
        ev = _make_event("EventLog", 6006)
        result = classify_system_event(ev)
        assert result is None

    def test_unknown_provider_event_id_returns_none(self):
        """An unrecognised provider+event_id combination returns None."""
        ev = _make_event("SomeRandomProvider", 9999)
        result = classify_system_event(ev)
        assert result is None


# ---------------------------------------------------------------------------
# Application event classification
# ---------------------------------------------------------------------------

class TestApplicationEventClassification:
    def test_app_error_1000(self):
        """Application Error 1000 → app_crash alert."""
        ev = {
            "ProviderName": "Application Error",
            "Id": 1000,
            "Level": 2,
            "Message": "Faulting application name: myapp.exe",
            "RecordId": 5001,
            "TimeCreated": "2024-01-15T14:30:00",
            "Properties": "myapp.exe|1.0.0.0|12345678|ntdll.dll|10.0.1234.0|12345678|0xc0000005|0x00001234|1234|01DA12345678|C:\\app\\myapp.exe|C:\\Windows\\System32\\ntdll.dll",
            "Channel": "Application",
        }
        result = classify_application_event(ev)
        assert result is not None
        assert result["alert_type"] == "app_crash"
        assert result["rule_id"] == "rule-app-crash"
        assert result["severity"] == "warning"
        assert result["app_name"] == "myapp.exe"
        assert result["exception_code"] == "0xc0000005"

    def test_wer_app_1001_appcrash_event_name(self):
        """WER 1001 with APPCRASH event name in Properties[2] → app crash alert."""
        # Properties layout for a genuine APPCRASH WER 1001:
        # [0]=bucket_id, [1]=..., [2]=event_name (APPCRASH), [3..]=other fields
        ev = {
            "ProviderName": "Windows Error Reporting",
            "Id": 1001,
            "Level": 4,
            "Message": "Fault bucket , type 5 Event Name: APPCRASH",
            "RecordId": 5002,
            "TimeCreated": "2024-01-15T14:31:00",
            "Properties": "12345|0|APPCRASH|myapp.exe|1.0.0.0|abc|ntdll.dll|0xc0000005|0001",
            "Channel": "Application",
        }
        result = classify_application_event(ev)
        assert result is not None
        assert result["alert_type"] == "app_crash_report"
        assert result["provider"] == "Windows Error Reporting"
        assert result.get("wer_event_name") == "APPCRASH"

    def test_wer_app_1001_clr20r3_event_name(self):
        """WER 1001 with CLR20r3 event name → app crash alert (.NET Watson)."""
        ev = {
            "ProviderName": "Windows Error Reporting",
            "Id": 1001,
            "Level": 4,
            "Message": "CLR20r3 managed exception report",
            "RecordId": 5003,
            "TimeCreated": "2024-01-15T14:32:00",
            "Properties": "98765|0|CLR20r3|myapp.exe|1.2.3.4|abc|mscorlib.dll|e0434352|0001",
            "Channel": "Application",
        }
        result = classify_application_event(ev)
        assert result is not None
        assert result["alert_type"] == "app_crash_report"
        assert result.get("wer_event_name") == "CLR20r3"

    def test_wer_app_1001_store_failure_not_crash(self):
        """WER 1001 with StoreAgentInstallFailure1 event name → NOT an app crash.

        This is the real pattern observed on Windows 11: Windows Store/Update
        failures emit Event ID 1001 from 'Windows Error Reporting' with event
        names like 'StoreAgentInstallFailure1'.  These must NOT be classified
        as application crashes.
        """
        ev = {
            "ProviderName": "Windows Error Reporting",
            "Id": 1001,
            "Level": 4,
            "Message": "Windows Store install failure report",
            "RecordId": 5010,
            "TimeCreated": "2024-01-15T14:40:00",
            "Properties": "0|0|StoreAgentInstallFailure1|...",
            "Channel": "Application",
        }
        result = classify_application_event(ev)
        assert result is None, (
            "StoreAgentInstallFailure1 is a Windows Store failure, not an app crash. "
            "classify_application_event must return None for non-allowlisted event names."
        )

    def test_wer_app_1001_no_event_name_not_crash(self):
        """WER 1001 with empty Properties (no event name) → NOT an app crash."""
        ev = {
            "ProviderName": "Windows Error Reporting",
            "Id": 1001,
            "Level": 4,
            "Message": "Windows Error Reporting report",
            "RecordId": 5011,
            "TimeCreated": "2024-01-15T14:41:00",
            "Properties": "",
            "Channel": "Application",
        }
        result = classify_application_event(ev)
        assert result is None, (
            "WER 1001 without a recognised event name must not create an app crash alert."
        )

    def test_wer_system_error_1001_different_provider(self):
        """WER-SystemErrorReporting 1001 (System log provider) is NOT an app crash."""
        # This provider is classified by classify_system_event, not application.
        ev = {
            "ProviderName": "WER-SystemErrorReporting",
            "Id": 1001,
            "Level": 2,
            "Message": "System error report",
            "RecordId": 5003,
            "TimeCreated": "2024-01-15T14:32:00",
            "Properties": "",
            "Channel": "Application",
        }
        # classify_application_event should not match this provider
        result = classify_application_event(ev)
        # It won't match App Error 1000 or WER 1001 because provider is different
        assert result is None, (
            "WER-SystemErrorReporting in the Application log should not create an app crash "
            "via classify_application_event — it goes through classify_system_event"
        )

    def test_dotnet_runtime_1026(self):
        """NET Runtime Event 1026 → .NET exception alert."""
        ev = {
            "ProviderName": ".NET Runtime",
            "Id": 1026,
            "Level": 2,
            "Message": "Application has thrown an unhandled exception",
            "RecordId": 5004,
            "TimeCreated": "2024-01-15T14:33:00",
            "Properties": "",
            "Channel": "Application",
        }
        result = classify_application_event(ev)
        assert result is not None
        assert result["alert_type"] == "dotnet_exception"

    def test_unknown_app_event_returns_none(self):
        """An unrecognised application event returns None."""
        ev = {
            "ProviderName": "SomeApp",
            "Id": 9999,
            "Level": 4,
            "Message": "Some informational event",
            "RecordId": 9999,
            "TimeCreated": "2024-01-15T14:34:00",
            "Properties": "",
            "Channel": "Application",
        }
        result = classify_application_event(ev)
        assert result is None


# ---------------------------------------------------------------------------
# WHEA event classification
# ---------------------------------------------------------------------------

class TestWheaClassification:
    """WHEA classification uses event ID as the primary discriminator, not Level alone.

    Validated ID→severity mapping (Microsoft-Windows-WHEA-Logger):
      1  = WHEA_MACHINE_CHECK_EXCEPTION     (fatal machine-check exception → critical)
      17 = WHEA_CORRECTED_ERROR             (corrected PCIe hardware error → warning)
      18 = WHEA_UNCORRECTED_ERROR           (fatal/uncorrected machine-check → critical)
      19 = WHEA_CORRECTED_ERROR             (corrected platform memory error → warning)
      32 = WHEA_PROCESS_CORRECTED_ERROR_THRESHOLD (corrected-error rate threshold → critical)
      Other IDs: fall back to Level (1/2 → critical, 3+ → warning; confidence=whea_unknown_*)

    Correction note (Phase 1.5):
      IDs 17 and 18 were previously swapped.  Real-world event log data shows:
        ID 17 message: "A corrected hardware error has occurred." (PCIe; corrected)
        ID 18 message: "A fatal hardware error has occurred."     (machine check; fatal)
      This was corrected based on Microsoft Community references and must NOT regress.
    """

    # ------------------------------------------------------------------
    # ID 1 — fatal machine-check exception
    # ------------------------------------------------------------------

    def test_id_1_machine_check_exception_is_critical(self):
        """WHEA ID 1 (fatal machine-check exception) → critical regardless of Level.

        Real-world event XML:
          Provider Name="Microsoft-Windows-WHEA-Logger"
          EventID=1  Level=2 (Error)
          Message: "A fatal hardware error has occurred."
          ErrorSource: Machine Check Exception
        """
        ev = {
            "ProviderName": "Microsoft-Windows-WHEA-Logger",
            "Id": 1,
            "Level": 2,
            "Message": (
                "A fatal hardware error has occurred.\r\n"
                "Component: AMD Northbridge\r\n"
                "Error Source: Machine Check Exception\r\n"
                "Error Type: Cache Hierarchy Error\r\n"
                "Processor APIC ID: 0"
            ),
            "RecordId": 100,
            "TimeCreated": "2024-01-15T14:00:00",
            "Properties": "",
        }
        result = classify_whea_event(ev)
        assert result is not None
        assert result["severity"] == "critical"
        assert result["rule_id"] == "rule-whea-fatal"
        assert result["confidence"] == "whea_fatal_or_uncorrected"

    def test_id_1_is_critical_even_with_warning_level(self):
        """WHEA ID 1 must be critical even if Level field reports warning (Level=3).

        Event ID is the primary discriminator; Level is not authoritative here.
        """
        ev = {
            "ProviderName": "Microsoft-Windows-WHEA-Logger",
            "Id": 1,
            "Level": 3,  # Level says Warning, but ID 1 = fatal machine-check
            "Message": "A fatal hardware error has occurred.",
            "RecordId": 101,
            "TimeCreated": "2024-01-15T14:00:01",
            "Properties": "",
        }
        result = classify_whea_event(ev)
        assert result is not None
        assert result["severity"] == "critical", (
            "WHEA ID 1 is a fatal machine-check exception — event ID takes priority over Level."
        )
        assert result["confidence"] == "whea_fatal_or_uncorrected"

    # ------------------------------------------------------------------
    # ID 17 — corrected PCIe hardware error  (previously mis-classified as fatal)
    # ------------------------------------------------------------------

    def test_id_17_corrected_pcie_error_is_warning(self):
        """WHEA ID 17 → warning (corrected PCIe hardware error).

        Real-world event XML (Microsoft Community ref):
          Provider Name="Microsoft-Windows-WHEA-Logger"
          EventID=17  Level=3 (Warning)
          Message: "A corrected hardware error has occurred."
          Component: PCI Express Root Port
          Error Source: PCI Express (AER)
          Error Type: Corrected

        REGRESSION TEST: this was previously mis-classified as critical.
        The corrected mapping must hold even if the Level field reports a low value.
        """
        ev = {
            "ProviderName": "Microsoft-Windows-WHEA-Logger",
            "Id": 17,
            "Level": 3,  # Warning — consistent with corrected PCIe AER error
            "Message": (
                "A corrected hardware error has occurred.\r\n"
                "Component: PCI Express Root Port\r\n"
                "Error Source: PCI Express (AER)\r\n"
                "Error Type: Corrected"
            ),
            "RecordId": 200,
            "TimeCreated": "2024-01-15T14:01:00",
            "Properties": "",
        }
        result = classify_whea_event(ev)
        assert result is not None
        assert result["severity"] == "warning", (
            "WHEA ID 17 is a corrected PCIe hardware error — must be warning, not critical. "
            "Previous implementation incorrectly classified this as fatal."
        )
        assert result["rule_id"] == "rule-whea-corrected"
        assert result["confidence"] == "whea_corrected"

    def test_id_17_corrected_even_with_level_2_error(self):
        """WHEA ID 17 must remain warning even if Level=2 (Error).

        Level alone must not override the event ID classification.
        A corrected PCIe error must never become a fatal alert.
        """
        ev = {
            "ProviderName": "Microsoft-Windows-WHEA-Logger",
            "Id": 17,
            "Level": 2,  # Level says Error — event ID still wins
            "Message": "A corrected hardware error has occurred.",
            "RecordId": 201,
            "TimeCreated": "2024-01-15T14:01:30",
            "Properties": "",
        }
        result = classify_whea_event(ev)
        assert result is not None
        assert result["severity"] == "warning", (
            "WHEA ID 17 is corrected; Level=2 must not escalate it to critical."
        )
        assert result["confidence"] == "whea_corrected"

    # ------------------------------------------------------------------
    # ID 18 — fatal/uncorrected machine-check hardware error
    #         (previously mis-classified as corrected)
    # ------------------------------------------------------------------

    def test_id_18_fatal_machine_check_is_critical(self):
        """WHEA ID 18 → critical (fatal/uncorrected machine-check hardware error).

        Real-world event XML (Microsoft Community ref):
          Provider Name="Microsoft-Windows-WHEA-Logger"
          EventID=18  Level=2 (Error) or Level=1 (Critical)
          Message: "A fatal hardware error has occurred."
          Error Source: Machine Check Exception

        REGRESSION TEST: this was previously mis-classified as warning.
        """
        ev = {
            "ProviderName": "Microsoft-Windows-WHEA-Logger",
            "Id": 18,
            "Level": 2,
            "Message": (
                "A fatal hardware error has occurred.\r\n"
                "Component: Processor Core\r\n"
                "Error Source: Machine Check Exception\r\n"
                "Error Type: Bus/Interconnect Error"
            ),
            "RecordId": 300,
            "TimeCreated": "2024-01-15T14:02:00",
            "Properties": "",
        }
        result = classify_whea_event(ev)
        assert result is not None
        assert result["severity"] == "critical", (
            "WHEA ID 18 is a fatal/uncorrected machine-check hardware error — must be critical. "
            "Previous implementation incorrectly classified this as warning."
        )
        assert result["rule_id"] == "rule-whea-fatal"
        assert result["confidence"] == "whea_fatal_or_uncorrected"

    def test_id_18_is_critical_regardless_of_level(self):
        """WHEA ID 18 must be critical even if Level=3 (Warning).

        Event ID is the primary discriminator.  A fatal machine-check error
        must never be downgraded to warning based on the Level field alone.
        """
        ev = {
            "ProviderName": "Microsoft-Windows-WHEA-Logger",
            "Id": 18,
            "Level": 3,  # Level says Warning — event ID still wins
            "Message": "A fatal hardware error has occurred.",
            "RecordId": 301,
            "TimeCreated": "2024-01-15T14:02:30",
            "Properties": "",
        }
        result = classify_whea_event(ev)
        assert result is not None
        assert result["severity"] == "critical", (
            "WHEA ID 18 is fatal; Level=3 must not downgrade it to warning."
        )
        assert result["confidence"] == "whea_fatal_or_uncorrected"

    # ------------------------------------------------------------------
    # ID 19 — corrected platform memory hardware error
    # ------------------------------------------------------------------

    def test_id_19_corrected_platform_memory_is_warning(self):
        """WHEA ID 19 (corrected platform memory hardware error) → warning.

        Real-world event XML:
          Provider Name="Microsoft-Windows-WHEA-Logger"
          EventID=19  Level=3 (Warning)
          Message: "A corrected hardware error has occurred."
          Error Source: Platform Memory (ECC)
        """
        ev = {
            "ProviderName": "Microsoft-Windows-WHEA-Logger",
            "Id": 19,
            "Level": 3,
            "Message": (
                "A corrected hardware error has occurred.\r\n"
                "Component: Platform Memory\r\n"
                "Error Source: Platform Memory\r\n"
                "Error Type: Corrected (ECC)"
            ),
            "RecordId": 400,
            "TimeCreated": "2024-01-15T14:03:00",
            "Properties": "",
        }
        result = classify_whea_event(ev)
        assert result is not None
        assert result["severity"] == "warning"
        assert result["rule_id"] == "rule-whea-corrected"
        assert result["confidence"] == "whea_corrected"

    def test_id_19_corrected_even_with_level_1_critical(self):
        """WHEA ID 19 must remain warning even if Level=1 (Critical).

        A corrected memory ECC error must never become a fatal alert.
        """
        ev = {
            "ProviderName": "Microsoft-Windows-WHEA-Logger",
            "Id": 19,
            "Level": 1,  # Level says Critical — event ID still wins
            "Message": "A corrected hardware error has occurred.",
            "RecordId": 401,
            "TimeCreated": "2024-01-15T14:03:30",
            "Properties": "",
        }
        result = classify_whea_event(ev)
        assert result is not None
        assert result["severity"] == "warning", (
            "WHEA ID 19 is corrected; Level=1 must not escalate it to critical."
        )
        assert result["confidence"] == "whea_corrected"

    # ------------------------------------------------------------------
    # ID 32 — corrected-error rate threshold exceeded (escalation)
    # ------------------------------------------------------------------

    def test_id_32_corrected_threshold_exceeded_is_critical(self):
        """WHEA ID 32 (corrected-error threshold exceeded) → critical (escalation).

        Real-world event XML:
          Provider Name="Microsoft-Windows-WHEA-Logger"
          EventID=32  Level=3 (Warning) or Level=2 (Error)
          Message: "Windows has exceeded the threshold for corrected hardware errors
                    on <component>. It is recommended to check the system hardware."

        ID 32 is WHEA_PROCESS_CORRECTED_ERROR_THRESHOLD: when corrected errors
        accumulate faster than the threshold allows, Windows escalates the hardware
        component status.  Even though individual errors are corrected, the rate
        indicates hardware degradation → critical escalation is appropriate.
        """
        ev = {
            "ProviderName": "Microsoft-Windows-WHEA-Logger",
            "Id": 32,
            "Level": 3,
            "Message": (
                "Windows has exceeded the threshold for corrected hardware errors "
                "on the PCI Express device in slot 1. "
                "It is recommended to check the system hardware."
            ),
            "RecordId": 500,
            "TimeCreated": "2024-01-15T14:04:00",
            "Properties": "",
        }
        result = classify_whea_event(ev)
        assert result is not None
        assert result["severity"] == "critical"
        assert result["rule_id"] == "rule-whea-fatal"
        assert result["confidence"] == "whea_corrected_threshold_exceeded"

    def test_id_32_escalation_confidence_label(self):
        """ID 32 confidence label must be 'whea_corrected_threshold_exceeded', not 'whea_fatal_or_uncorrected'.

        This distinguishes a hardware degradation escalation from an outright
        fatal/uncorrected hardware error, which is important for alert triage.
        """
        ev = {
            "ProviderName": "Microsoft-Windows-WHEA-Logger",
            "Id": 32,
            "Level": 2,
            "Message": "Corrected error threshold exceeded.",
            "RecordId": 501,
            "TimeCreated": "2024-01-15T14:04:30",
            "Properties": "",
        }
        result = classify_whea_event(ev)
        assert result is not None
        assert result["confidence"] == "whea_corrected_threshold_exceeded", (
            "ID 32 is a corrected-error escalation — confidence label must distinguish "
            "it from an outright fatal hardware error."
        )

    # ------------------------------------------------------------------
    # Unknown / unrecognised event IDs — Level-based fallback
    # ------------------------------------------------------------------

    def test_unknown_whea_id_level_1_critical(self):
        """Unknown WHEA event ID, Level=1 (Critical) → critical via Level fallback."""
        ev = {
            "ProviderName": "Microsoft-Windows-WHEA-Logger",
            "Id": 999,
            "Level": 1,
            "Message": "Unknown WHEA hardware error.",
            "RecordId": 600,
            "TimeCreated": "2024-01-15T14:05:00",
            "Properties": "",
        }
        result = classify_whea_event(ev)
        assert result is not None
        assert result["severity"] == "critical"
        assert result["confidence"] == "whea_unknown_level_critical"

    def test_unknown_whea_id_level_2_critical(self):
        """Unknown WHEA event ID, Level=2 (Error) → critical via Level fallback."""
        ev = {
            "ProviderName": "Microsoft-Windows-WHEA-Logger",
            "Id": 50,
            "Level": 2,
            "Message": "Unknown WHEA error-level event.",
            "RecordId": 601,
            "TimeCreated": "2024-01-15T14:05:30",
            "Properties": "",
        }
        result = classify_whea_event(ev)
        assert result is not None
        assert result["severity"] == "critical"
        assert result["confidence"] == "whea_unknown_level_critical"

    def test_unknown_whea_id_level_3_warning(self):
        """Unknown WHEA event ID, Level=3 (Warning) → warning via Level fallback."""
        ev = {
            "ProviderName": "Microsoft-Windows-WHEA-Logger",
            "Id": 999,
            "Level": 3,
            "Message": "Unknown WHEA warning-level event.",
            "RecordId": 602,
            "TimeCreated": "2024-01-15T14:06:00",
            "Properties": "",
        }
        result = classify_whea_event(ev)
        assert result is not None
        assert result["severity"] == "warning"
        assert result["confidence"] == "whea_unknown_level_warning"

    def test_unknown_whea_id_level_4_warning(self):
        """Unknown WHEA event ID, Level=4 (Information) → warning via Level fallback."""
        ev = {
            "ProviderName": "Microsoft-Windows-WHEA-Logger",
            "Id": 100,
            "Level": 4,
            "Message": "Unknown WHEA informational event.",
            "RecordId": 603,
            "TimeCreated": "2024-01-15T14:06:30",
            "Properties": "",
        }
        result = classify_whea_event(ev)
        assert result is not None
        assert result["severity"] == "warning"
        assert result["confidence"] == "whea_unknown_level_warning"

    # ------------------------------------------------------------------
    # Missing or ambiguous EventData
    # ------------------------------------------------------------------

    def test_missing_message_field_does_not_crash(self):
        """Events with no Message field must still produce a result without error."""
        ev = {
            "ProviderName": "Microsoft-Windows-WHEA-Logger",
            "Id": 18,
            "Level": 2,
            "RecordId": 700,
            "TimeCreated": "2024-01-15T14:07:00",
            # No "Message" key
        }
        result = classify_whea_event(ev)
        assert result is not None
        assert result["severity"] == "critical"
        assert result["message_excerpt"] == ""

    def test_null_message_field_does_not_crash(self):
        """Events with Message=None must still produce a result without error."""
        ev = {
            "ProviderName": "Microsoft-Windows-WHEA-Logger",
            "Id": 17,
            "Level": 3,
            "Message": None,
            "RecordId": 701,
            "TimeCreated": "2024-01-15T14:07:30",
        }
        result = classify_whea_event(ev)
        assert result is not None
        assert result["severity"] == "warning"
        assert result["message_excerpt"] == ""

    def test_missing_level_field_defaults_gracefully(self):
        """Events with no Level field must default without crashing (defaults to 4)."""
        ev = {
            "ProviderName": "Microsoft-Windows-WHEA-Logger",
            "Id": 999,  # unknown ID triggers Level fallback
            "RecordId": 702,
            "TimeCreated": "2024-01-15T14:08:00",
            # No "Level" key — defaults to 4 (warning path)
        }
        result = classify_whea_event(ev)
        assert result is not None
        assert result["severity"] == "warning"

    def test_missing_id_field_defaults_to_zero_unknown(self):
        """Events with no Id field default to ID 0, which is unknown → Level fallback."""
        ev = {
            "ProviderName": "Microsoft-Windows-WHEA-Logger",
            "Level": 2,
            "Message": "WHEA event without event ID.",
            "RecordId": 703,
            "TimeCreated": "2024-01-15T14:08:30",
            # No "Id" key
        }
        result = classify_whea_event(ev)
        assert result is not None
        # ID 0 is not in any known frozenset → Level=2 → critical
        assert result["severity"] == "critical"
        assert result["confidence"] == "whea_unknown_level_critical"

    # ------------------------------------------------------------------
    # Conflicting Level vs event payload — event ID must win
    # ------------------------------------------------------------------

    def test_corrected_id_17_not_escalated_by_critical_level(self):
        """Corrected PCIe error (ID 17) must not be escalated to critical by Level=1."""
        ev = {
            "ProviderName": "Microsoft-Windows-WHEA-Logger",
            "Id": 17,
            "Level": 1,  # Level=1 (Critical) — but event ID says corrected
            "Message": "A corrected hardware error has occurred.",
            "RecordId": 800,
            "TimeCreated": "2024-01-15T14:09:00",
            "Properties": "",
        }
        result = classify_whea_event(ev)
        assert result["severity"] == "warning", (
            "Corrected PCIe error (ID 17) must remain warning regardless of Level."
        )

    def test_fatal_id_18_not_downgraded_by_warning_level(self):
        """Fatal machine-check error (ID 18) must not be downgraded to warning by Level=3."""
        ev = {
            "ProviderName": "Microsoft-Windows-WHEA-Logger",
            "Id": 18,
            "Level": 3,  # Level=3 (Warning) — but event ID says fatal
            "Message": "A fatal hardware error has occurred.",
            "RecordId": 801,
            "TimeCreated": "2024-01-15T14:09:30",
            "Properties": "",
        }
        result = classify_whea_event(ev)
        assert result["severity"] == "critical", (
            "Fatal machine-check error (ID 18) must remain critical regardless of Level."
        )

    # ------------------------------------------------------------------
    # Provider filter
    # ------------------------------------------------------------------

    def test_non_whea_provider_returns_none(self):
        """An event from a non-WHEA provider returns None."""
        ev = {
            "ProviderName": "Microsoft-Windows-Kernel-Power",
            "Id": 41,
            "Level": 2,
            "Message": "Power event",
            "RecordId": 1,
            "TimeCreated": "2024-01-15T14:02:00",
            "Properties": "",
        }
        result = classify_whea_event(ev)
        assert result is None

    def test_partial_whea_provider_name_accepted(self):
        """Provider names containing 'WHEA' (case-sensitive substring) are accepted."""
        ev = {
            "ProviderName": "WHEA-Logger",
            "Id": 18,
            "Level": 2,
            "Message": "A fatal hardware error has occurred.",
            "RecordId": 900,
            "TimeCreated": "2024-01-15T14:10:00",
            "Properties": "",
        }
        result = classify_whea_event(ev)
        assert result is not None
        assert result["severity"] == "critical"


# ---------------------------------------------------------------------------
# Fingerprint deduplication
# ---------------------------------------------------------------------------

class TestFingerprint:
    def test_same_inputs_same_fingerprint(self):
        fp1 = _make_fingerprint("h-001", "System", "EventLog", 6008)
        fp2 = _make_fingerprint("h-001", "System", "EventLog", 6008)
        assert fp1 == fp2

    def test_different_host_different_fingerprint(self):
        fp1 = _make_fingerprint("h-001", "System", "EventLog", 6008)
        fp2 = _make_fingerprint("h-002", "System", "EventLog", 6008)
        assert fp1 != fp2

    def test_different_record_id_different_fingerprint(self):
        fp1 = _make_fingerprint("h-001", "System", "EventLog", 6008)
        fp2 = _make_fingerprint("h-001", "System", "EventLog", 6009)
        assert fp1 != fp2

    def test_different_channel_different_fingerprint(self):
        fp1 = _make_fingerprint("h-001", "System", "EventLog", 1001)
        fp2 = _make_fingerprint("h-001", "Application", "EventLog", 1001)
        assert fp1 != fp2

    def test_different_provider_different_fingerprint(self):
        """WER-SystemErrorReporting vs Windows Error Reporting must have different fingerprints."""
        fp1 = _make_fingerprint("h-001", "System", "WER-SystemErrorReporting", 1001)
        fp2 = _make_fingerprint("h-001", "Application", "Windows Error Reporting", 1001)
        assert fp1 != fp2

    def test_fingerprint_is_32_chars(self):
        fp = _make_fingerprint("h-001", "System", "EventLog", 6008)
        assert len(fp) == 32


# ---------------------------------------------------------------------------
# Platform guard
# ---------------------------------------------------------------------------

class TestPlatformGuard:
    def test_non_windows_collector_not_supported(self):
        """On non-Windows, collector.is_supported() returns False."""
        import platform
        if platform.system() == "Windows":
            pytest.skip("Test only valid on non-Windows")
        collector = WindowsEventCollector("test-host")
        assert not collector.is_supported()

    def test_non_windows_collect_system_returns_unsupported(self):
        """On non-Windows, collect_system_events returns supported=False."""
        import platform
        if platform.system() == "Windows":
            pytest.skip("Test only valid on non-Windows")
        collector = WindowsEventCollector("test-host")
        result = collector.collect_system_events()
        assert result["supported"] is False
        assert result["error"] == "not_windows"
        assert result["events"] == []

    def test_non_windows_collect_app_returns_unsupported(self):
        import platform
        if platform.system() == "Windows":
            pytest.skip("Test only valid on non-Windows")
        collector = WindowsEventCollector("test-host")
        result = collector.collect_application_events()
        assert result["supported"] is False

    def test_non_windows_disk_health_returns_unsupported(self):
        import platform
        if platform.system() == "Windows":
            pytest.skip("Test only valid on non-Windows")
        collector = WindowsEventCollector("test-host")
        result = collector.collect_physical_disk_health()
        assert result["supported"] is False
        assert result["disks"] == []
