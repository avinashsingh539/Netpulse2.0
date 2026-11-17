"""Agent configuration management.

Loads all settings from environment variables with documented defaults.
Correctly configured via environment variables by the deployment system.
never hardcoded secrets.
"""

import os
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]

# Canonical metric identifiers and units (matching V2 schema)
VALID_METRIC_IDS = {
    "cpu.total": "percent",
    "mem.used_pct": "percent",
    "disk.used_pct": "percent",
    "net.rx": "bytes_per_second",
    "net.tx": "bytes_per_second",
    "net.interface_up": "boolean",
    "probe.latency": "milliseconds",
    "probe.loss": "percent",
    "probe.jitter": "milliseconds",
    "mem.total": "bytes",
    "mem.swap.used": "percent",
    "disk.bytes": "bytes",
    "disk.io_read": "bytes",
    "disk.io_write": "bytes",
    "probe.gateway": "boolean",
    "probe.dns": "boolean",
    "internet.check": "boolean",
    "cpu.core": "percent",
    # network.ip (string) is inventory data, sent via /api/v2/interface, not metrics.
}

# Core agent settings
AGENT_ID = os.getenv("NETPULSE_AGENT_ID", "agent-local-01")
SERVER_URL = os.getenv("NETPULSE_SERVER_URL", "http://127.0.0.1:8000")
AGENT_TOKEN = os.getenv("NETPULSE_AGENT_TOKEN", "")
ENROLLMENT_MODE = os.getenv("NETPULSE_ENROLLMENT_MODE", "none")
AGENT_CREDENTIAL = os.getenv("NETPULSE_AGENT_CREDENTIAL", "")

# Collection intervals (seconds)
HEARTBEAT_INTERVAL = int(os.getenv("NETPULSE_HEARTBEAT_INTERVAL", "5"))
CPU_INTERVAL = int(os.getenv("NETPULSE_CPU_INTERVAL", "5"))
MEMORY_INTERVAL = int(os.getenv("NETPULSE_MEMORY_INTERVAL", "5"))
NETWORK_INTERVAL = int(os.getenv("NETPULSE_NETWORK_INTERVAL", "5"))
PROBE_INTERVAL = int(os.getenv("NETPULSE_PROBE_INTERVAL", "10"))
DISK_INTERVAL = int(os.getenv("NETPULSE_DISK_INTERVAL", "30"))
PROCESS_INTERVAL = int(os.getenv("NETPULSE_PROCESS_INTERVAL", "60"))
SCHEDULER_INTERVAL = int(os.getenv("NETPULSE_SCHEDULER_INTERVAL", "2"))

# Buffer and queue settings
MAX_QUEUE_SIZE = int(os.getenv("NETPULSE_QUEUE_SIZE", "1000"))
BATCH_SIZE = int(os.getenv("NETPULSE_BATCH_SIZE", "50"))
BATCH_TIMEOUT = int(os.getenv("NETPULSE_BATCH_TIMEOUT", "60"))
MAX_RETRIES = int(os.getenv("NETPULSE_MAX_RETRIES", "3"))
RETRY_BASE_DELAY = int(os.getenv("NETPULSE_RETRY_BASE_DELAY", "1"))
RETRY_MAX_DELAY = int(os.getenv("NETPULSE_RETRY_MAX_DELAY", "30"))

# Logging
LOG_LEVEL = os.getenv("NETPULSE_LOG_LEVEL", "INFO").upper()

# Privacy filters - do NOT collect these
PRIVACY_WORDS = (
    "password",
    "passwd",
    "secret",
    "key",
    "token",
    "auth",
    "cmdline",
    "command",
    "window title",
    "clipboard",
)

# Buffer policy: fail_ok = never drop data on write failure
# (store-and-forward; data is retained locally until accepted)
BUFFER_POLICY = os.getenv("NETPULSE_BUFFER_POLICY", "fail_ok").lower()

# Batch policy
BATCH_SIZE = int(os.getenv("NETPULSE_BATCH_SIZE", "100"))
BATCH_TIMEOUT = int(os.getenv("NETPULSE_BATCH_TIMEOUT", "30"))

# ---------------------------------------------------------------------------
# JEA / Remote Administration configuration (additive)
# ---------------------------------------------------------------------------

# Path to the JEA provisioning script (PowerShell).
JEA_INSTALL_SCRIPT = os.getenv(
    "NETPULSE_JEA_INSTALL_SCRIPT",
    str(PROJECT_ROOT / "scripts" / "Install-NetPulseJEA.ps1"),
)
# Path to the JEA removal script (PowerShell).
JEA_UNINSTALL_SCRIPT = os.getenv(
    "NETPULSE_JEA_UNINSTALL_SCRIPT",
    str(PROJECT_ROOT / "scripts" / "Uninstall-NetPulseJEA.ps1"),
)
# JEA endpoint name.
JEA_ENDPOINT_NAME = os.getenv("NETPULSE_JEA_ENDPOINT_NAME", "NetPulseAdmin")
# WinRM port used by the JEA endpoint.
JEA_WINRM_PORT = int(os.getenv("NETPULSE_JEA_WINRM_PORT", "5985"))
# Whether consent has been recorded (persisted locally by the consent app).
# Stored as a file marker; the agent reads it to report state.
JEA_CONSENT_STATE_DIR = os.getenv(
    "NETPULSE_JEA_CONSENT_STATE_DIR",
    str(Path(os.getenv("LOCALAPPDATA", str(Path.home()))) / "NetPulse" / "jea"),
)
# Consent state file names.
JEA_CONSENT_ENABLED_FILE = "jea_enabled"
JEA_CONSENT_DECLINED_FILE = "jea_declined"
JEA_CONSENT_FAILED_FILE = "jea_failed"

# ---------------------------------------------------------------------------
# JEA dedicated operator identity (must match installer defaults)
# ---------------------------------------------------------------------------
# Dedicated non-admin local account used by the agent to authenticate to JEA.
JEA_OPERATOR_USERNAME = os.getenv("NETPULSE_JEA_OPERATOR_USERNAME", "NetPulseJEAOperator")
# Dedicated local security group whose members may connect to NetPulseAdmin.
JEA_OPERATOR_GROUP = os.getenv("NETPULSE_JEA_OPERATOR_GROUP", "NetPulseJEAUsers")
# Windows Credential Manager target name for the JEA operator password.
JEA_CRED_TARGET = os.getenv("NETPULSE_JEA_CRED_TARGET", "NetPulse/JEA/OperatorPassword")

# Whether the agent is on Windows (detected at runtime).
IS_WINDOWS = os.name == "nt"