"""NetPulse JEA Local Consent Application.

Displays the interactive remote-administration consent prompt to the
Lab Administrator on a Windows endpoint.  Runs as a normal user process
(interactive session) and uses genuine Windows UAC elevation to launch
the JEA provisioning script when the administrator approves.

This module is intentionally additive and does not touch existing
monitoring/telemetry code.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import tkinter as tk
import ctypes
from ctypes import wintypes
from tkinter import messagebox, ttk
from pathlib import Path

try:  # pragma: no cover - package context
    from . import config
except ImportError:  # pragma: no cover - standalone context
    import config  # type: ignore

logger = logging.getLogger("netpulse.jea_consent")

APP_TITLE = "NetPulse — Remote Administration Setup"
PROMPT_TEXT = (
    "NetPulse can monitor this computer without administrator privileges.\n\n"
    "Enabling remote administration allows the authorized Lab Administrator "
    "to access approved Windows management operations through the NetPulse "
    "dashboard using Microsoft PowerShell Just Enough Administration (JEA).\n\n"
    "Only explicitly approved commands will be available; unrestricted "
    "PowerShell is not exposed."
)

BTN_ENABLE = "Enable Remote Administration"
BTN_MONITOR_ONLY = "Continue in Monitoring-Only Mode"


def _consent_dir() -> Path:
    return Path(config.JEA_CONSENT_STATE_DIR)


def _state_file(name: str) -> Path:
    return _consent_dir() / name


def consent_already_recorded() -> str | None:
    d = _consent_dir()
    if not d.exists():
        return None
    if (_state_file(config.JEA_CONSENT_ENABLED_FILE)).exists():
        return "enabled"
    if (_state_file(config.JEA_CONSENT_DECLINED_FILE)).exists():
        return "declined"
    if (_state_file(config.JEA_CONSENT_FAILED_FILE)).exists():
        return "failed"
    return None


def _record_choice(choice: str) -> None:
    d = _consent_dir()
    d.mkdir(parents=True, exist_ok=True)
    for name in (
        config.JEA_CONSENT_ENABLED_FILE,
        config.JEA_CONSENT_DECLINED_FILE,
        config.JEA_CONSENT_FAILED_FILE,
    ):
        p = _state_file(name)
        if p.exists():
            try:
                p.unlink()
            except OSError:
                pass
    _state_file(choice).touch()


def report_jea_state_to_backend(
    session_token: str,
    agent_id: str,
    server_url: str,
    management_state: str,
    remote_enabled: bool,
    reason: str,
) -> bool:
    import urllib.request
    import urllib.error

    url = (
        f"{server_url.rstrip('/')}"
        f"/api/v2/hosts/{agent_id}/remote/configure"
    )
    body = json.dumps(
        {
            "host_id": agent_id,
            "management_state": management_state,
            "remote_management_enabled": remote_enabled,
            "execution_identity": "LocalSystem",
            "elevation_state": "elevated" if remote_enabled else "none",
            "service_name": "WinRM" if remote_enabled else None,
            "service_account": "LocalSystem",
            "configured_by": "netpulse_consent_app",
            "reason": reason,
        }
    ).encode("utf-8")

    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "Content-Type": "application/json",
            "X-Dashboard-Token": session_token,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status == 200
    except Exception as exc:  # pragma: no cover - network dependent
        logger.warning("Failed to report JEA state to backend: %s", exc)
        return False


def _run_powershell_as_admin(script_path: str, args: list[str]) -> int:
    ps_cmd = [
        "powershell.exe",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        script_path,
        *args,
    ]
    if os.name != "nt":
        logger.warning("JEA provisioning requires Windows; continuing in Monitoring-Only mode.")
        return -1

    class ShellExecuteInfo(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("fMask", wintypes.ULONG),
            ("hwnd", ctypes.c_void_p),
            ("lpVerb", wintypes.LPCWSTR),
            ("lpFile", wintypes.LPCWSTR),
            ("lpParameters", wintypes.LPCWSTR),
            ("lpDirectory", wintypes.LPCWSTR),
            ("nShow", ctypes.c_int),
            ("hInstApp", ctypes.c_void_p),
            ("lpIDList", ctypes.c_void_p),
            ("lpClass", wintypes.LPCWSTR),
            ("hkeyClass", ctypes.c_void_p),
            ("dwHotKey", wintypes.DWORD),
            ("hIconOrMonitor", ctypes.c_void_p),
            ("hProcess", wintypes.HANDLE),
        ]

    info = ShellExecuteInfo()
    info.cbSize = ctypes.sizeof(info)
    info.fMask = 0x00000040  # SEE_MASK_NOCLOSEPROCESS
    info.lpVerb = "runas"
    info.lpFile = ps_cmd[0]
    info.lpParameters = subprocess.list2cmdline(ps_cmd[1:])
    info.nShow = 1  # SW_SHOWNORMAL

    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    shell_execute = shell32.ShellExecuteExW
    shell_execute.argtypes = [ctypes.POINTER(ShellExecuteInfo)]
    shell_execute.restype = wintypes.BOOL
    if not shell_execute(ctypes.byref(info)):
        error = ctypes.get_last_error()
        if error == 1223:  # ERROR_CANCELLED
            logger.info("User cancelled the JEA UAC prompt; monitoring remains enabled.")
        else:
            logger.error("Unable to launch elevated JEA provisioning: %s", ctypes.WinError(error))
        return -1

    if not info.hProcess:
        logger.error("JEA provisioning was launched without a process handle.")
        return -1

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    wait_for_single_object = kernel32.WaitForSingleObject
    wait_for_single_object.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    wait_for_single_object.restype = wintypes.DWORD
    get_exit_code = kernel32.GetExitCodeProcess
    get_exit_code.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    get_exit_code.restype = wintypes.BOOL
    close_handle = kernel32.CloseHandle
    close_handle.argtypes = [wintypes.HANDLE]
    close_handle.restype = wintypes.BOOL

    try:
        wait_result = wait_for_single_object(info.hProcess, 0xFFFFFFFF)
        if wait_result != 0:
            logger.error("Waiting for JEA provisioning failed: %s", ctypes.WinError(ctypes.get_last_error()))
            return -1

        exit_code = wintypes.DWORD()
        if not get_exit_code(info.hProcess, ctypes.byref(exit_code)):
            logger.error("Unable to verify JEA provisioning result: %s", ctypes.WinError(ctypes.get_last_error()))
            return -1
        return exit_code.value
    finally:
        close_handle(info.hProcess)


class JEAConsentDialog(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(APP_TITLE)
        self.resizable(False, False)
        self._choice: str | None = None
        self.geometry("560x420")

        container = ttk.Frame(self, padding=24)
        container.pack(fill=tk.BOTH, expand=True)

        ttk.Label(
            container,
            text="NETPULSE — REMOTE ADMINISTRATION SETUP",
            font=("Segoe UI", 13, "bold"),
        ).pack(anchor=tk.W, pady=(0, 12))

        ttk.Label(
            container,
            text=PROMPT_TEXT,
            wraplength=500,
            justify=tk.LEFT,
        ).pack(anchor=tk.W, pady=(0, 20))

        btn_frame = ttk.Frame(container)
        btn_frame.pack(anchor=tk.E, pady=(10, 0))

        ttk.Button(
            btn_frame,
            text=BTN_MONITOR_ONLY,
            command=self._on_monitor_only,
        ).pack(side=tk.RIGHT, padx=(8, 0))

        ttk.Button(
            btn_frame,
            text=BTN_ENABLE,
            command=self._on_enable,
            style="Accent.TButton",
        ).pack(side=tk.RIGHT)

        self.protocol("WM_DELETE_WINDOW", self._on_monitor_only)

    def _on_monitor_only(self) -> None:
        self._choice = "declined"
        _record_choice("declined")
        self.destroy()

    def _on_enable(self) -> None:
        self._choice = "enable_requested"
        self._launch_provisioning()

    def _launch_provisioning(self) -> None:
        script_path = config.JEA_INSTALL_SCRIPT
        if not os.path.exists(script_path):
            messagebox.showerror(
                "Provisioning script not found",
                f"The JEA provisioning script was not found:\n{script_path}",
            )
            self._choice = "failed"
            _record_choice("failed")
            self.destroy()
            return

        args = [
            "-BackendUrl",
            getattr(config, "SERVER_URL", "http://127.0.0.1:8000"),
            "-AgentId",
            getattr(config, "AGENT_ID", "agent-local-01"),
            "-EndpointName",
            config.JEA_ENDPOINT_NAME,
            "-WinRmPort",
            str(config.JEA_WINRM_PORT),
            "-OperatorUsername",
            getattr(config, "JEA_OPERATOR_USERNAME", "NetPulseJEAOperator"),
            "-OperatorGroupName",
            getattr(config, "JEA_OPERATOR_GROUP", "NetPulseJEAUsers"),
        ]

        self.withdraw()
        exit_code = _run_powershell_as_admin(script_path, args)

        if exit_code == 0:
            self._choice = "enabled"
            _record_choice("enabled")
            messagebox.showinfo(
                "Remote Administration Enabled",
                "NetPulse JEA remote administration has been enabled on this computer.\n"
                "The Lab Administrator can now connect through the dashboard.",
            )
        elif exit_code == -1:
            self._choice = "failed"
            _record_choice("failed")
            messagebox.showwarning(
                "Remote Administration Not Enabled",
                "User Account Control elevation was cancelled or failed.\n"
                "This computer remains in Monitoring-Only mode.",
            )
        else:
            self._choice = "failed"
            _record_choice("failed")
            messagebox.showerror(
                "Provisioning Failed",
                f"The JEA provisioning script exited with code {exit_code}.\n"
                "This computer remains in Monitoring-Only mode.",
            )

        self.destroy()

    def run(self) -> str | None:
        self.mainloop()
        return self._choice


def main() -> None:
    logging.basicConfig(level=logging.INFO)

    existing = consent_already_recorded()
    if existing:
        logger.info("JEA consent already recorded: %s", existing)
        return

    app = JEAConsentDialog()
    choice = app.run()
    logger.info("JEA consent choice: %s", choice)


if __name__ == "__main__":
    main()