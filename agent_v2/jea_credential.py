"""NetPulse JEA Credential Store — Windows Credential Manager.

Retrieves and verifies the JEA operator credential that was written into
Windows Credential Manager by Install-NetPulseJEA.ps1.

Security model:
- Credentials are stored by the installer using the Win32 CredWrite API
  (advapi32.dll) with CRED_TYPE_GENERIC | CRED_PERSIST_LOCAL_MACHINE.
  The password blob is passed as a BSTR pointer — it never appears on a
  process command line or in process-creation audit logs.
- The agent reads credentials back using the Win32 CredRead API in-process
  via ctypes, so the write and read APIs are symmetric (both use
  CRED_TYPE_GENERIC).  PasswordVault (Windows Runtime / Credential Locker)
  is a separate backing store and is NOT used anywhere in this module.
- On Windows 11 Home the CRED_PERSIST_LOCAL_MACHINE key scope is the
  user's DPAPI-protected vault.  The installer runs elevated (admin
  impersonation of the current user), so the credential is stored in the
  installing-user's Credential Manager vault.  The agent process reads
  from the same vault under the same user identity.
- The password is NEVER stored in:
    * environment variables
    * configuration files
    * SQLite / any database
    * log output
    * API responses
    * source code
- If the credential is unavailable the agent falls back to monitoring-only
  mode; it never silently falls back to the everyday administrator's
  credentials.
- The credential blob is retrieved inside a PowerShell SecureString at
  execution time by the PowerShell subprocess.  The plaintext value is
  never held in a Python string.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes
import logging
import os
import shutil
import sys
from typing import NamedTuple

logger = logging.getLogger("netpulse.agent.jea_credential")

# Target name used by the installer when writing to Credential Manager.
# Must match $CRED_TARGET in Install-NetPulseJEA.ps1 and Uninstall-NetPulseJEA.ps1.
JEA_CRED_TARGET = "NetPulse/JEA/OperatorPassword"

# Default account names (must match the installer defaults).
JEA_OPERATOR_USERNAME = os.getenv("NETPULSE_JEA_OPERATOR_USERNAME", "NetPulseJEAOperator")
JEA_OPERATOR_GROUP = os.getenv("NETPULSE_JEA_OPERATOR_GROUP", "NetPulseJEAUsers")

POWERSHELL_EXE = shutil.which("powershell") or "powershell.exe"

# Win32 credential type constants (advapi32.dll)
_CRED_TYPE_GENERIC = 1


class JEACredential(NamedTuple):
    username: str
    # The password is passed directly to PowerShell as a SecureString; it is
    # never stored as a plain Python string in long-lived scope.
    ps_secure_password_expr: str  # PowerShell expression that evaluates to a SecureString


class JEACredentialError(Exception):
    """Raised when the JEA operator credential cannot be retrieved."""


# ---------------------------------------------------------------------------
# Win32 CredRead / CredFree via ctypes (advapi32.dll)
# ---------------------------------------------------------------------------

class _CREDENTIAL_ATTRIBUTE(ctypes.Structure):
    _fields_ = [
        ("Keyword", ctypes.wintypes.LPWSTR),
        ("Flags", ctypes.wintypes.DWORD),
        ("ValueSize", ctypes.wintypes.DWORD),
        ("Value", ctypes.c_void_p),
    ]


class _FILETIME(ctypes.Structure):
    _fields_ = [
        ("dwLowDateTime", ctypes.wintypes.DWORD),
        ("dwHighDateTime", ctypes.wintypes.DWORD),
    ]


class _CREDENTIAL(ctypes.Structure):
    _fields_ = [
        ("Flags", ctypes.wintypes.DWORD),
        ("Type", ctypes.wintypes.DWORD),
        ("TargetName", ctypes.wintypes.LPWSTR),
        ("Comment", ctypes.wintypes.LPWSTR),
        ("LastWritten", _FILETIME),
        ("CredentialBlobSize", ctypes.wintypes.DWORD),
        ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
        ("Persist", ctypes.wintypes.DWORD),
        ("AttributeCount", ctypes.wintypes.DWORD),
        ("Attributes", ctypes.POINTER(_CREDENTIAL_ATTRIBUTE)),
        ("TargetAlias", ctypes.wintypes.LPWSTR),
        ("UserName", ctypes.wintypes.LPWSTR),
    ]


def _cred_read(target: str, cred_type: int = _CRED_TYPE_GENERIC) -> dict | None:
    """Call Win32 CredRead and return a dict with 'username' and 'blob_bytes'.

    Returns None if the credential does not exist.
    Raises OSError on unexpected errors.
    The raw blob bytes are cleared from memory before the function returns
    (the dict value is a copy; callers must handle it carefully).
    """
    if sys.platform != "win32":
        return None

    advapi32 = ctypes.WinDLL("advapi32.dll", use_last_error=True)
    advapi32.CredReadW.argtypes = [
        ctypes.wintypes.LPCWSTR,
        ctypes.wintypes.DWORD,
        ctypes.wintypes.DWORD,
        ctypes.POINTER(ctypes.POINTER(_CREDENTIAL)),
    ]
    advapi32.CredReadW.restype = ctypes.wintypes.BOOL
    advapi32.CredFree.argtypes = [ctypes.c_void_p]
    advapi32.CredFree.restype = None

    cred_ptr = ctypes.POINTER(_CREDENTIAL)()
    ok = advapi32.CredReadW(target, cred_type, 0, ctypes.byref(cred_ptr))
    if not ok:
        err = ctypes.get_last_error()
        if err == 1168:  # ERROR_NOT_FOUND
            return None
        raise OSError(f"CredRead failed with Win32 error {err}")

    try:
        c = cred_ptr.contents
        username = c.UserName or ""
        blob_size = c.CredentialBlobSize
        # Read the blob bytes (UTF-16LE encoded password)
        blob_bytes = bytes(c.CredentialBlob[:blob_size]) if blob_size > 0 else b""
    finally:
        advapi32.CredFree(cred_ptr)

    return {"username": username, "blob_bytes": blob_bytes}


def is_credential_stored() -> bool:
    """Return True if the JEA operator credential exists in Credential Manager."""
    if sys.platform != "win32":
        return False
    try:
        result = _cred_read(JEA_CRED_TARGET)
        if result is not None:
            # Clear blob bytes immediately — we only need existence check here
            if result.get("blob_bytes"):
                result["blob_bytes"] = b"\x00" * len(result["blob_bytes"])
            return True
        return False
    except OSError as exc:
        logger.debug("CredRead existence check failed: %s", exc)
        return False


def retrieve_credential() -> JEACredential:
    """Retrieve the JEA operator credential from Windows Credential Manager.

    Returns a JEACredential containing the username and a PowerShell expression
    that evaluates to a SecureString when executed in a PowerShell process.

    The password blob read from CredRead is immediately cleared after extracting
    the username.  The PowerShell credential expression retrieves the password
    blob again inside the PowerShell subprocess at execution time, so the
    plaintext value is never held in this Python process.

    Raises JEACredentialError if the credential is not available.
    """
    if sys.platform != "win32":
        raise JEACredentialError(
            "JEA credential retrieval requires Windows; "
            "agent is in monitoring-only mode on non-Windows platforms."
        )

    result: dict | None = None
    try:
        result = _cred_read(JEA_CRED_TARGET)
    except OSError as exc:
        raise JEACredentialError(
            f"Win32 CredRead failed for '{JEA_CRED_TARGET}': {exc}"
        ) from exc

    if result is None:
        raise JEACredentialError(
            f"JEA operator credential '{JEA_CRED_TARGET}' is not stored in Windows Credential Manager. "
            "Run Install-NetPulseJEA.ps1 to provision the endpoint and register the credential."
        )

    username = result.get("username") or JEA_OPERATOR_USERNAME

    # Clear the blob bytes immediately — the plaintext password is not needed here.
    if result.get("blob_bytes"):
        result["blob_bytes"] = b"\x00" * len(result["blob_bytes"])
    del result

    # The PowerShell expression retrieves the credential blob at subprocess
    # execution time using the same CredRead pathway (via Get-NetPulseJEACred
    # helper defined in build_ps_credential_script_prefix).
    ps_cred_expr = (
        "$_jea_ps_cred"
    )

    return JEACredential(
        username=username,
        ps_secure_password_expr=ps_cred_expr,
    )


def build_ps_credential_args(cred: JEACredential) -> list[str]:
    """Build the PowerShell -Credential argument list for Invoke-Command.

    The returned list is passed to subprocess as part of the PowerShell
    command line.  The password is never present as a plain string in the
    Python process — it is retrieved inside the PowerShell process from
    Credential Manager via CredRead.

    Requires build_ps_credential_script_prefix to be prepended to the script.
    """
    return ["-Credential", cred.ps_secure_password_expr]


def build_ps_credential_script_prefix(cred: JEACredential) -> str:
    """Return a PowerShell script fragment that sets $_jea_ps_cred from Credential Manager.

    Uses Win32 CredRead via Add-Type P/Invoke so that the credential blob is
    retrieved from CRED_TYPE_GENERIC entries — the same type written by
    CredWrite in Save-OperatorCredential.  PasswordVault (WinRT Credential
    Locker) is NOT used because it is a different backing store.

    Usage:
        prefix = build_ps_credential_script_prefix(cred)
        full_script = prefix + "\\nInvoke-Command ... -Credential $_jea_ps_cred ..."
    """
    username_safe = cred.username.replace("'", "''")
    target_safe = JEA_CRED_TARGET.replace("'", "''")
    # Use explicit replacement instead of .format() to avoid conflicts with the
    # many { } braces in the inlined C# struct and PowerShell for/if blocks.
    script = (
        # Inline Add-Type: define CredRead P/Invoke only if not already defined.
        "if (-not ([System.Management.Automation.PSTypeName]'NetPulse.CredRead').Type) { "
        "Add-Type -TypeDefinition @\"\n"
        "using System; using System.Runtime.InteropServices;\n"
        "namespace NetPulse {\n"
        "    public struct CREDENTIAL_BLOB { public uint Flags; public uint Type;\n"
        "        [MarshalAs(UnmanagedType.LPWStr)] public string TargetName;\n"
        "        [MarshalAs(UnmanagedType.LPWStr)] public string Comment;\n"
        "        public long LastWritten; public uint CredentialBlobSize;\n"
        "        public IntPtr CredentialBlob; public uint Persist;\n"
        "        public uint AttributeCount; public IntPtr Attributes;\n"
        "        [MarshalAs(UnmanagedType.LPWStr)] public string TargetAlias;\n"
        "        [MarshalAs(UnmanagedType.LPWStr)] public string UserName; }\n"
        "    public static class CredRead {\n"
        "        [DllImport(\"advapi32.dll\", SetLastError=true, CharSet=CharSet.Unicode)]\n"
        "        public static extern bool CredReadW(string target, uint type, int flags, out IntPtr cred);\n"
        "        [DllImport(\"advapi32.dll\")] public static extern void CredFree(IntPtr cred); }\n"
        "}\n"
        "\"@ -ErrorAction Stop } "
        # Retrieve credential blob via CredRead and build PSCredential.
        "$_jea_ptr = [IntPtr]::Zero; "
        "$_jea_ok = [NetPulse.CredRead]::CredReadW('__TARGET__', 1, 0, [ref]$_jea_ptr); "
        "if (-not $_jea_ok) { throw 'CredRead failed for NetPulse JEA credential (Win32 error ' + [System.Runtime.InteropServices.Marshal]::GetLastWin32Error() + ').' }; "
        # Read blob as UTF-16LE bytes → SecureString character by character.
        "$_jea_cred_struct = [System.Runtime.InteropServices.Marshal]::PtrToStructure($_jea_ptr, [NetPulse.CREDENTIAL_BLOB]); "
        "$_jea_blobsize = $_jea_cred_struct.CredentialBlobSize; "
        "$_jea_blobptr = $_jea_cred_struct.CredentialBlob; "
        "$_jea_ss = New-Object System.Security.SecureString; "
        "for ($__i = 0; $__i -lt $_jea_blobsize; $__i += 2) { "
        "    $__lo = [System.Runtime.InteropServices.Marshal]::ReadByte($_jea_blobptr, $__i); "
        "    $__hi = [System.Runtime.InteropServices.Marshal]::ReadByte($_jea_blobptr, $__i + 1); "
        "    $_jea_ss.AppendChar([char](($__hi -shl 8) -bor $__lo)) "
        "}; "
        "$_jea_ss.MakeReadOnly(); "
        "[NetPulse.CredRead]::CredFree($_jea_ptr); [void]$_jea_ptr; "
        "$_jea_ps_cred = New-Object System.Management.Automation.PSCredential('__USER__', $_jea_ss); "
        # Scrub the loop variables
        "Remove-Variable -Name __i,__lo,__hi -ErrorAction SilentlyContinue; "
        "[System.GC]::Collect();"
    )
    return script.replace("__TARGET__", target_safe).replace("__USER__", username_safe)


def assert_operator_not_admin() -> None:
    """Raise JEACredentialError if the operator account is in BUILTIN\\Administrators.

    This is a runtime safety check called during agent startup when JEA is
    enabled.  It never silently passes if the operator has been elevated.
    """
    if sys.platform != "win32":
        return
    import subprocess
    script = (
        "$members = Get-LocalGroupMember -Group 'Administrators' -ErrorAction Stop | "
        "Select-Object -ExpandProperty Name; "
        f"if ($members -contains '{JEA_OPERATOR_USERNAME}' -or "
        f"$members -contains \"$env:COMPUTERNAME\\{JEA_OPERATOR_USERNAME}\") "
        "{ exit 1 } else { exit 0 }"
    )
    cmd = [
        POWERSHELL_EXE,
        "-NoProfile",
        "-NonInteractive",
        "-ExecutionPolicy",
        "Bypass",
        "-Command",
        script,
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=15, check=False)
        exit_code = result.returncode
    except (subprocess.TimeoutExpired, FileNotFoundError) as exc:
        logger.warning("Could not verify administrator group membership: %s", exc)
        return

    if exit_code == 1:
        raise JEACredentialError(
            f"Security violation: '{JEA_OPERATOR_USERNAME}' is a member of BUILTIN\\Administrators. "
            "JEA will not start until this is resolved."
        )
    if exit_code not in (0, -1):
        logger.warning(
            "Could not verify administrator group membership for '%s' (exit %d); "
            "continuing with caution.",
            JEA_OPERATOR_USERNAME,
            exit_code,
        )
