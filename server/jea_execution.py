"""NetPulse JEA remote execution backend.

Connects to NetPulseAdmin JEA endpoints on Windows targets using PowerShell
Remoting (WinRM).  Only the approved NetPulse JEA functions are invokable.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import shutil
import uuid
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger("netpulse.server.jea_execution")

JEA_ENDPOINT_NAME = os.getenv("NETPULSE_JEA_ENDPOINT_NAME", "NetPulseAdmin")
JEA_AUTHENTICATION = os.getenv("NETPULSE_JEA_AUTHENTICATION", "Negotiate")
JEA_USE_SSL = os.getenv("NETPULSE_JEA_USE_SSL", "").strip().lower() in {"1", "true", "yes"}
PWSHEXE = shutil.which("pwsh") or shutil.which("powershell") or "pwsh"

if JEA_AUTHENTICATION not in {"Negotiate", "Kerberos"}:
    raise ValueError("NETPULSE_JEA_AUTHENTICATION must be Negotiate or Kerberos")

APPROVED_JEA_FUNCTIONS = frozenset(
    {
        "Get-NetPulseComputerInfo",
        "Get-NetPulseNetworkInfo",
        "Get-NetPulseOperatingSystemInfo",
        "Get-NetPulseProcesses",
        "Get-NetPulseProcessDetails",
        "Stop-NetPulseProcess",
        "Get-NetPulseServices",
        "Get-NetPulseServiceDetails",
        "Start-NetPulseService",
        "Stop-NetPulseService",
        "Restart-NetPulseService",
        "Restart-NetPulseComputer",
        "Shutdown-NetPulseComputer",
        "Get-NetPulseSessionInfo",
        "Cancel-NetPulsePowerOperation",
    }
)

APPROVED_JEA_PARAMETERS = {
    "Get-NetPulseProcessDetails": frozenset({"ProcessId"}),
    "Stop-NetPulseProcess": frozenset({"ProcessId", "ProcessName", "CreationTime"}),
    "Get-NetPulseServiceDetails": frozenset({"ServiceName"}),
    "Start-NetPulseService": frozenset({"ServiceName"}),
    "Stop-NetPulseService": frozenset({"ServiceName"}),
    "Restart-NetPulseService": frozenset({"ServiceName"}),
    "Restart-NetPulseComputer": frozenset({"Force"}),
    "Shutdown-NetPulseComputer": frozenset({"Force"}),
}

CRITICAL_PROCESSES = frozenset(
    {
        "System", "Idle", "smss.exe", "csrss.exe", "wininit.exe",
        "services.exe", "lsass.exe", "winlogon.exe", "dwm.exe",
        "explorer.exe", "spoolsv.exe",
    }
)

PROTECTED_SERVICES = frozenset(
    {
        "NetPulseManagement", "NetPulseAgent", "WinMgmt", "EventSystem",
        "Schedule", "Lsm", "PlugPlay", "PolicyAgent", "ProtectedStorage",
        "SamSs", "sppsvc", "TrustInstaller", "BITS", "wuauserv",
        "CryptSvc", "Dnscache", "lmhosts", "RemoteRegistry",
        "WinHttpAutoProxySvc",
    }
)

_active_sessions: dict[str, dict[str, Any]] = {}


def _new_session_id() -> str:
    return f"jea-{uuid.uuid4().hex}"


def _powershell_literal(value: Any) -> str:
    if value is None:
        return "$null"
    if isinstance(value, bool):
        return "$true" if value else "$false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("Non-finite numbers are not valid JEA parameters")
        return repr(value)
    if isinstance(value, str):
        return "'" + value.replace("'", "''") + "'"
    raise ValueError(f"Unsupported JEA parameter type: {type(value).__name__}")


def _build_jea_command(function_name: str, params: dict[str, Any] | None) -> str:
    if function_name not in APPROVED_JEA_FUNCTIONS:
        raise ValueError(f"Function not approved for JEA execution: {function_name}")
    arguments = []
    allowed_parameters = APPROVED_JEA_PARAMETERS.get(function_name, frozenset())
    for name, value in (params or {}).items():
        if not isinstance(name, str) or name not in allowed_parameters:
            raise ValueError(f"Parameter not approved for {function_name}: {name}")
        arguments.append(f"-{name} {_powershell_literal(value)}")
    return " ".join([function_name, *arguments])


def _build_invoke_command(
    target_host: str,
    function_name: str,
    params: dict[str, Any] | None = None,
) -> list[str]:
    script = _build_jea_command(function_name, params)
    target = target_host.replace("'", "''")
    endpoint = JEA_ENDPOINT_NAME.replace("'", "''")
    use_ssl = " -UseSSL" if JEA_USE_SSL else ""
    cmd = [
        PWSHEXE,
        "-NoProfile",
        "-Command",
        (
            f"Invoke-Command -ComputerName '{target}' "
            f"-ConfigurationName '{endpoint}' "
            f"-Authentication {JEA_AUTHENTICATION}{use_ssl} -ScriptBlock {{ "
            + script
            + " } -ErrorAction Stop"
        ),
    ]
    return cmd


async def run_jea_command(
    target_host: str,
    function_name: str,
    params: dict[str, Any] | None = None,
    timeout_seconds: int = 60,
) -> dict[str, Any]:
    if function_name not in APPROVED_JEA_FUNCTIONS:
        return {
            "success": False,
            "output": None,
            "error": f"Function not approved for JEA: {function_name}",
            "exit_code": -1,
        }

    try:
        cmd = _build_invoke_command(target_host, function_name, params)
    except ValueError as exc:
        return {
            "success": False,
            "output": None,
            "error": str(exc),
            "exit_code": -1,
        }

    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout, stderr = await asyncio.wait_for(
                proc.communicate(), timeout=timeout_seconds
            )
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            return {
                "success": False,
                "output": None,
                "error": f"JEA command timed out after {timeout_seconds}s",
                "exit_code": -1,
            }

        stdout_text = stdout.decode("utf-8", errors="replace") if stdout else ""
        stderr_text = stderr.decode("utf-8", errors="replace") if stderr else ""

        if proc.returncode == 0:
            parsed: Any = None
            if stdout_text.strip():
                try:
                    parsed = json.loads(stdout_text)
                except json.JSONDecodeError:
                    parsed = {"raw": stdout_text}
            return {
                "success": True,
                "output": parsed,
                "error": None,
                "exit_code": proc.returncode,
                "raw_stdout": stdout_text,
            }
        else:
            return {
                "success": False,
                "output": None,
                "error": stderr_text or stdout_text or f"Exit code {proc.returncode}",
                "exit_code": proc.returncode,
                "raw_stdout": stdout_text,
            }
    except FileNotFoundError:
        return {
            "success": False,
            "output": None,
            "error": "PowerShell (pwsh) not found on backend host",
            "exit_code": -1,
        }
    except Exception as exc:
        logger.exception("JEA command execution failed")
        return {
            "success": False,
            "output": None,
            "error": str(exc),
            "exit_code": -1,
        }


async def create_jea_session(
    target_host: str,
    ttl_seconds: int = 3600,
) -> dict[str, Any]:
    session_id = _new_session_id()
    now = datetime.now(timezone.utc)

    result = await run_jea_command(
        target_host, "Get-NetPulseSessionInfo", timeout_seconds=30
    )

    if not result["success"]:
        return {
            "success": False,
            "error": result["error"],
            "exit_code": result["exit_code"],
        }

    _active_sessions[session_id] = {
        "session_id": session_id,
        "host_id": target_host,
        "status": "active",
        "created_at": int(now.timestamp() * 1000),
        "updated_at": int(now.timestamp() * 1000),
        "expires_at": int((now.timestamp() + ttl_seconds) * 1000),
        "last_activity": int(now.timestamp() * 1000),
        "execution_identity": (
            result.get("output", {}).get("UserName", "unknown")
            if isinstance(result.get("output"), dict)
            else "unknown"
        ),
        "endpoint_name": JEA_ENDPOINT_NAME,
        "terminal_type": "powershell",
        "metadata": {"jea_endpoint": JEA_ENDPOINT_NAME},
    }

    return {
        "success": True,
        "session_id": session_id,
        "host_id": target_host,
        "status": "active",
        "execution_identity": _active_sessions[session_id]["execution_identity"],
        "endpoint_name": JEA_ENDPOINT_NAME,
        "expires_at": _active_sessions[session_id]["expires_at"],
    }


async def run_in_jea_session(
    session_id: str,
    function_name: str,
    params: dict[str, Any] | None = None,
    timeout_seconds: int = 60,
) -> dict[str, Any]:
    session = _active_sessions.get(session_id)
    if not session:
        return {
            "success": False,
            "error": "Session not found",
            "exit_code": -1,
        }

    now = int(datetime.now(timezone.utc).timestamp() * 1000)
    if now > session["expires_at"]:
        session["status"] = "expired"
        return {
            "success": False,
            "error": "Session expired",
            "exit_code": -1,
        }

    if session["status"] != "active":
        return {
            "success": False,
            "error": f"Session status is {session['status']}",
            "exit_code": -1,
        }

    if function_name not in APPROVED_JEA_FUNCTIONS:
        return {
            "success": False,
            "error": f"Function not approved for JEA: {function_name}",
            "exit_code": -1,
        }

    if function_name == "Stop-NetPulseProcess":
        pid = params.get("ProcessId") if params else None
        name = params.get("ProcessName") if params else None
        if pid in (0, 4):
            return {
                "success": False,
                "error": f"Refusing to terminate critical system process PID {pid}.",
                "exit_code": -1,
            }
        if name and name.lower() in {p.lower() for p in CRITICAL_PROCESSES}:
            return {
                "success": False,
                "error": f"Refusing to terminate protected process '{name}'.",
                "exit_code": -1,
            }

    if function_name in (
        "Start-NetPulseService",
        "Stop-NetPulseService",
        "Restart-NetPulseService",
    ):
        svc = params.get("ServiceName") if params else None
        if svc and svc in PROTECTED_SERVICES:
            return {
                "success": False,
                "error": f"Refusing to manage protected service '{svc}'.",
                "exit_code": -1,
            }

    host = session["host_id"]
    result = await run_jea_command(host, function_name, params, timeout_seconds)

    session["updated_at"] = now
    session["last_activity"] = now

    return result


async def close_jea_session(session_id: str) -> dict[str, Any]:
    session = _active_sessions.get(session_id)
    if not session:
        return {"success": False, "error": "Session not found"}

    session["status"] = "closed"
    session["updated_at"] = int(datetime.now(timezone.utc).timestamp() * 1000)
    return {"success": True, "session_id": session_id, "status": "closed"}


def list_jea_sessions(host_id: str | None = None) -> list[dict[str, Any]]:
    sessions = []
    for s in _active_sessions.values():
        if host_id and s["host_id"] != host_id:
            continue
        sessions.append(
            {
                "session_id": s["session_id"],
                "host_id": s["host_id"],
                "status": s["status"],
                "execution_identity": s["execution_identity"],
                "elevation_state": "elevated",
                "created_at": s["created_at"],
                "updated_at": s["updated_at"],
                "expires_at": s["expires_at"],
                "last_activity": s["last_activity"],
                "terminal_type": s["terminal_type"],
                "metadata": s["metadata"],
            }
        )
    return sessions


def get_jea_session(session_id: str) -> dict[str, Any] | None:
    s = _active_sessions.get(session_id)
    if not s:
        return None
    return {
        "session_id": s["session_id"],
        "host_id": s["host_id"],
        "status": s["status"],
        "execution_identity": s["execution_identity"],
        "elevation_state": "elevated",
        "created_at": s["created_at"],
        "updated_at": s["updated_at"],
        "expires_at": s["expires_at"],
        "last_activity": s["last_activity"],
        "terminal_type": s["terminal_type"],
        "metadata": s["metadata"],
    }


def is_jea_available() -> bool:
    return bool(PWSHEXE and os.path.exists(PWSHEXE))