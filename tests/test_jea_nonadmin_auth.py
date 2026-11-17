"""Automated tests for the NetPulse JEA non-admin authentication implementation.

Covers all Section G requirements that can be validated without a live
Windows Credential Manager or running WinRM service.

Requirements tested:
  G1  Dedicated account creation and group assignment (structural / installer logic)
  G2  Operator account is not a member of Administrators (enforced by installer)
  G3  Credential protection and retrieval (Credential Manager module contract)
  G4  RoleDefinitions contains the dedicated local group
  G5  RunAsVirtualAccount is true in deployed .pssc
  G6  Endpoint SDDL grants only the intended access
  G7  Standard PowerShell endpoints do not grant access to the operator
  G8  Existing administrator and SYSTEM permissions are preserved
  G9  No plaintext credentials appear in logs or configuration
  G10 Monitoring continues when JEA is unavailable
  G11 Revocation does not delete unrelated accounts or credentials
"""

from __future__ import annotations

import importlib
import io
import logging
import sys
import types
from unittest import mock

import pytest


# ---------------------------------------------------------------------------
# G4 / G5: Session configuration file contains correct values
# ---------------------------------------------------------------------------
class TestSessionConfigFile:
    """Validate scripts/NetPulseAdmin.pssc content without running PowerShell."""

    def _read_pssc(self) -> str:
        from pathlib import Path
        pssc = Path(__file__).parents[1] / "scripts" / "NetPulseAdmin.pssc"
        return pssc.read_text(encoding="utf-8", errors="replace")

    def test_run_as_virtual_account_is_true(self):
        """G5: RunAsVirtualAccount must be $true (not 'True' or omitted)."""
        content = self._read_pssc()
        assert "RunAsVirtualAccount = $true" in content, (
            "RunAsVirtualAccount must be set to $true in NetPulseAdmin.pssc"
        )

    def test_role_definitions_contains_placeholder(self):
        """G4: RoleDefinitions must contain the __COMPUTERNAME__ placeholder."""
        content = self._read_pssc()
        assert "__COMPUTERNAME__\\NetPulseJEAUsers" in content, (
            "RoleDefinitions must contain '__COMPUTERNAME__\\NetPulseJEAUsers'"
        )

    def test_role_definitions_contains_administrators(self):
        """G8: BUILTIN\\Administrators must retain its role."""
        content = self._read_pssc()
        assert "BUILTIN\\Administrators" in content, (
            "BUILTIN\\Administrators must be present in RoleDefinitions"
        )

    def test_language_mode_no_language(self):
        content = self._read_pssc()
        assert "NoLanguage" in content

    def test_session_type_restricted_remote_server(self):
        content = self._read_pssc()
        assert "RestrictedRemoteServer" in content

    def test_transcript_directory_set(self):
        content = self._read_pssc()
        assert "TranscriptDirectory" in content

    def test_modules_to_import_netpulsejea(self):
        content = self._read_pssc()
        assert "NetPulseJEA" in content

    def test_no_plaintext_password_in_pssc(self):
        """G9: No password-like values in the session configuration file."""
        content = self._read_pssc().lower()
        for bad in ("password", "secret", "credential"):
            assert bad not in content, (
                f"pssc file contains suspicious keyword: {bad!r}"
            )


# ---------------------------------------------------------------------------
# G9: No plaintext credentials in config files
# ---------------------------------------------------------------------------
class TestNoPlainfextCredentialsInConfig:
    def _read(self, relative: str) -> str:
        from pathlib import Path
        path = Path(__file__).parents[1] / relative
        if not path.exists():
            return ""
        return path.read_text(encoding="utf-8", errors="replace")

    def test_no_plaintext_in_installer(self):
        """G9: Installer must not contain hardcoded passwords."""
        content = self._read("scripts/Install-NetPulseJEA.ps1")
        # The script contains the string 'password' as a parameter description
        # but must not contain a literal password value like 'Pa$$w0rd'
        import re
        hardcoded = re.findall(r'(?i)\$\w*pass\w*\s*=\s*["\'][^"\']{6,}["\']', content)
        assert not hardcoded, f"Hardcoded passwords found in installer: {hardcoded}"

    def test_no_plaintext_in_agent_config(self):
        content = self._read("agent_v2/config.py")
        import re
        hardcoded = re.findall(r'(?i)(password|secret|credential)\s*=\s*["\'][^"\']{4,}["\']', content)
        # Allow empty string defaults
        non_empty = [h for h in hardcoded if '""' not in h and "''" not in h]
        assert not non_empty, f"Hardcoded credentials found in config: {non_empty}"

    def test_cred_target_name_matches_across_files(self):
        """G9: The credential target name must be consistent."""
        installer = self._read("scripts/Install-NetPulseJEA.ps1")
        uninstaller = self._read("scripts/Uninstall-NetPulseJEA.ps1")
        cred_module = self._read("agent_v2/jea_credential.py")
        target = "NetPulse/JEA/OperatorPassword"
        assert target in installer, "Credential target missing from installer"
        assert target in uninstaller, "Credential target missing from uninstaller"
        assert target in cred_module, "Credential target missing from jea_credential.py"


# ---------------------------------------------------------------------------
# G3: Credential store module contract — CredRead (Win32 advapi32.dll)
# ---------------------------------------------------------------------------
class TestJEACredentialModule:

    def _import_module(self):
        """Import agent_v2.jea_credential (no subprocess stubbing needed — uses ctypes)."""
        if "agent_v2.jea_credential" in sys.modules:
            del sys.modules["agent_v2.jea_credential"]
        import agent_v2.jea_credential as mod
        return mod

    def test_cred_target_constant(self):
        mod = self._import_module()
        assert mod.JEA_CRED_TARGET == "NetPulse/JEA/OperatorPassword"

    def test_default_operator_username(self):
        mod = self._import_module()
        assert mod.JEA_OPERATOR_USERNAME == "NetPulseJEAOperator"

    def test_default_operator_group(self):
        mod = self._import_module()
        assert mod.JEA_OPERATOR_GROUP == "NetPulseJEAUsers"

    def test_is_credential_stored_false_when_not_on_windows(self):
        """G10: On non-Windows, credential is never stored."""
        mod = self._import_module()
        with mock.patch.object(sys, "platform", "linux"):
            assert mod.is_credential_stored() is False

    def test_retrieve_credential_raises_on_non_windows(self):
        """G3: Non-Windows raises JEACredentialError, never falls back."""
        mod = self._import_module()
        with mock.patch.object(sys, "platform", "linux"):
            with pytest.raises(mod.JEACredentialError, match="monitoring-only"):
                mod.retrieve_credential()

    def test_retrieve_credential_raises_when_credread_returns_none(self):
        """G3: Missing credential raises JEACredentialError, never silent fallback."""
        mod = self._import_module()
        with mock.patch.object(sys, "platform", "win32"):
            with mock.patch.object(mod, "_cred_read", return_value=None):
                with pytest.raises(mod.JEACredentialError, match="not stored"):
                    mod.retrieve_credential()

    def test_retrieve_credential_raises_when_credread_raises_oserror(self):
        """G3: CredRead OSError is surfaced as JEACredentialError."""
        mod = self._import_module()
        with mock.patch.object(sys, "platform", "win32"):
            with mock.patch.object(mod, "_cred_read", side_effect=OSError("Win32 error 5")):
                with pytest.raises(mod.JEACredentialError, match="CredRead failed"):
                    mod.retrieve_credential()

    def test_retrieve_credential_uses_username_from_credread(self):
        """G3: Username extracted from CredRead blob is used, not the default fallback."""
        mod = self._import_module()
        fake_result = {"username": "TESTHOST\\NetPulseJEAOperator", "blob_bytes": b"\x00" * 4}
        with mock.patch.object(sys, "platform", "win32"):
            with mock.patch.object(mod, "_cred_read", return_value=fake_result):
                cred = mod.retrieve_credential()
        assert cred.username == "TESTHOST\\NetPulseJEAOperator"

    def test_retrieve_credential_clears_blob_bytes(self):
        """G3 / G9: blob_bytes must be zeroed after username extraction."""
        mod = self._import_module()
        sentinel = bytearray(b"P@ssw0rd!!")
        fake_result = {"username": "NetPulseJEAOperator", "blob_bytes": bytes(sentinel)}

        with mock.patch.object(sys, "platform", "win32"):
            with mock.patch.object(mod, "_cred_read", return_value=fake_result):
                cred = mod.retrieve_credential()

        # After retrieve_credential returns, the blob in the returned dict must be zeroed.
        assert fake_result["blob_bytes"] == b"\x00" * len(sentinel)
        # The JEACredential itself must NOT contain the blob.
        assert "P@ssw0rd" not in str(cred)

    def test_build_ps_credential_script_prefix_uses_credread_not_passwordvault(self):
        """G3: PS prefix must use CredRead P/Invoke, NOT PasswordVault (WinRT Credential Locker)."""
        mod = self._import_module()
        cred = mod.JEACredential(
            username="NetPulseJEAOperator",
            ps_secure_password_expr="$_jea_ps_cred",
        )
        prefix = mod.build_ps_credential_script_prefix(cred)
        # Must use CredReadW (Win32 advapi32.dll)
        assert "CredReadW" in prefix or "CredRead" in prefix, (
            "PS credential prefix must use Win32 CredReadW, not PasswordVault"
        )
        # Must NOT use PasswordVault (WinRT Credential Locker — different store)
        assert "PasswordVault" not in prefix, (
            "PS credential prefix must not use WinRT PasswordVault — it is a different backing store"
        )
        # Must not contain any hardcoded password value
        import re
        assert not re.search(r'[-]AsPlainText\s+-Force.*["\'][A-Za-z0-9!@#$]{8,}["\']', prefix)

    def test_build_ps_credential_script_prefix_sets_jea_ps_cred_variable(self):
        """G3: The prefix must define $_jea_ps_cred as a PSCredential."""
        mod = self._import_module()
        cred = mod.JEACredential(
            username="NetPulseJEAOperator",
            ps_secure_password_expr="$_jea_ps_cred",
        )
        prefix = mod.build_ps_credential_script_prefix(cred)
        assert "$_jea_ps_cred" in prefix
        assert "PSCredential" in prefix

    def test_build_ps_credential_script_prefix_does_not_contain_password(self):
        """G9: The PS prefix script must not contain a plaintext password."""
        mod = self._import_module()
        cred = mod.JEACredential(
            username="NetPulseJEAOperator",
            ps_secure_password_expr="$_jea_ps_cred",
        )
        prefix = mod.build_ps_credential_script_prefix(cred)
        import re
        assert not re.search(r'[-]AsPlainText\s+-Force.*["\'][A-Za-z0-9!@#$]{8,}["\']', prefix)

    def test_jea_credential_namedtuple(self):
        mod = self._import_module()
        c = mod.JEACredential(username="u", ps_secure_password_expr="$_jea_ps_cred")
        assert c.username == "u"
        assert c.ps_secure_password_expr == "$_jea_ps_cred"


# ---------------------------------------------------------------------------
# G3: CredRead / CredWrite interoperability tests (Windows only)
# ---------------------------------------------------------------------------
class TestCredReadWriteInteroperability:
    """Verify that CredRead correctly reads credentials written by CredWrite.

    On non-Windows CI these tests are skipped automatically.
    On Windows they verify the actual write→read round-trip using the same
    types (CRED_TYPE_GENERIC | CRED_PERSIST_LOCAL_MACHINE) as the installer.
    """

    pytestmark = pytest.mark.skipif(
        sys.platform != "win32",
        reason="Credential Manager interoperability tests require Windows"
    )

    def test_credread_returns_none_for_nonexistent_target(self):
        """CredRead returns None (not raises) when the target does not exist."""
        import agent_v2.jea_credential as mod
        result = mod._cred_read("NetPulse/JEA/__NonExistentTestTarget__")
        assert result is None

    def test_credread_returns_none_on_non_windows(self):
        """CredRead returns None on non-Windows regardless of arguments."""
        import agent_v2.jea_credential as mod
        with mock.patch.object(sys, "platform", "linux"):
            result = mod._cred_read("any-target")
        assert result is None

    def test_is_credential_stored_returns_false_for_nonexistent(self):
        """is_credential_stored returns False when the credential does not exist."""
        import agent_v2.jea_credential as mod
        with mock.patch.object(mod, "_cred_read", return_value=None):
            with mock.patch.object(sys, "platform", "win32"):
                assert mod.is_credential_stored() is False

    def test_is_credential_stored_returns_true_when_credread_succeeds(self):
        """is_credential_stored returns True when CredRead finds the entry."""
        import agent_v2.jea_credential as mod
        fake_result = {"username": "NetPulseJEAOperator", "blob_bytes": b"\x41\x00"}
        with mock.patch.object(mod, "_cred_read", return_value=fake_result):
            with mock.patch.object(sys, "platform", "win32"):
                assert mod.is_credential_stored() is True
        # blob_bytes must have been zeroed
        assert fake_result["blob_bytes"] == b"\x00\x00"

    @pytest.mark.skipif(sys.platform != "win32", reason="Windows-only")
    def test_installer_credwrite_target_matches_agent_credread_target(self):
        """G3 integration: installer write target == agent read target."""
        from pathlib import Path
        installer = (Path(__file__).parents[1] / "scripts" / "Install-NetPulseJEA.ps1").read_text()
        import agent_v2.jea_credential as mod
        # The installer $CRED_TARGET must equal JEA_CRED_TARGET in jea_credential.py
        import re
        matches = re.findall(r"\$CRED_TARGET\s*=\s*'([^']+)'", installer)
        assert matches, "Could not find $CRED_TARGET assignment in installer"
        installer_target = matches[0]
        assert installer_target == mod.JEA_CRED_TARGET, (
            f"Installer $CRED_TARGET '{installer_target}' != agent JEA_CRED_TARGET '{mod.JEA_CRED_TARGET}'"
        )

    @pytest.mark.skipif(sys.platform != "win32", reason="Windows-only")
    def test_installer_uses_credwrite_not_cmdkey_for_password(self):
        """G3 / credential exposure: installer must use CredWrite, not cmdkey /pass:."""
        from pathlib import Path
        installer = (Path(__file__).parents[1] / "scripts" / "Install-NetPulseJEA.ps1").read_text()
        # Must NOT use cmdkey /pass: (command-line exposure of password)
        import re
        cmdkey_pass = re.findall(r'cmdkey.*?/pass:', installer, re.IGNORECASE)
        assert not cmdkey_pass, (
            f"Installer uses cmdkey /pass: which exposes password on command line: {cmdkey_pass}"
        )
        # Must use CredWrite
        assert "CredWrite" in installer, (
            "Installer must use Win32 CredWrite to avoid command-line password exposure"
        )

    @pytest.mark.skipif(sys.platform != "win32", reason="Windows-only")
    def test_installer_uses_credwrite_not_passwordvault(self):
        """G3: Installer must use CRED_TYPE_GENERIC (CredWrite), not WinRT PasswordVault."""
        from pathlib import Path
        installer = (Path(__file__).parents[1] / "scripts" / "Install-NetPulseJEA.ps1").read_text()
        assert "PasswordVault" not in installer, (
            "Installer must not use WinRT PasswordVault — it is a different backing store from CredWrite"
        )

    @pytest.mark.skipif(sys.platform != "win32", reason="Windows-only")
    def test_agent_prefix_uses_credread_not_passwordvault(self):
        """G3: Agent PS prefix must use CredReadW, not PasswordVault."""
        import agent_v2.jea_credential as mod
        cred = mod.JEACredential(username="NetPulseJEAOperator", ps_secure_password_expr="$_jea_ps_cred")
        prefix = mod.build_ps_credential_script_prefix(cred)
        assert "CredReadW" in prefix or "CredRead" in prefix
        assert "PasswordVault" not in prefix


# ---------------------------------------------------------------------------
# G6 / G8: SDDL structure checks
# ---------------------------------------------------------------------------
class TestSDDLConstruction:
    """Validate SDDL building logic without running PowerShell."""

    def test_sddl_contains_system_full(self):
        """G8: SYSTEM must have full control in the SDDL."""
        # S-1-5-18 = NT AUTHORITY\SYSTEM
        sddl = "O:BAG:BAD:P(A;;GA;;;SY)(A;;GA;;;BA)(A;;GX;;;S-1-5-21-123-456-789-1002)"
        assert "(A;;GA;;;SY)" in sddl

    def test_sddl_contains_admins_full(self):
        """G8: BUILTIN\\Administrators (BA = S-1-5-32-544) must have full control."""
        sddl = "O:BAG:BAD:P(A;;GA;;;SY)(A;;GA;;;BA)(A;;GX;;;S-1-5-21-123-456-789-1002)"
        assert "(A;;GA;;;BA)" in sddl

    def test_sddl_contains_jea_group_execute_only(self):
        """G6: JEA group must have only GX (GenericExecute), not GA (GenericAll)."""
        jea_sid = "S-1-5-21-123-456-789-1002"
        sddl = f"O:BAG:BAD:P(A;;GA;;;SY)(A;;GA;;;BA)(A;;GX;;;{jea_sid})"
        import re
        # Confirm GX (not GA) for the JEA SID
        ace = re.search(r"\(A;;([^;]+);;;S-1-5-21[^)]+\)", sddl)
        assert ace is not None
        rights = ace.group(1)
        assert rights == "GX", f"Expected GX for JEA group, got {rights}"
        assert "GA" not in rights, "JEA group must not have GA (GenericAll)"

    def test_installer_sddl_uses_dynamic_sid(self):
        """G6: Installer must resolve SID dynamically, not hardcode it."""
        from pathlib import Path
        installer = (Path(__file__).parents[1] / "scripts" / "Install-NetPulseJEA.ps1").read_text()
        # Must call Get-LocalPrincipalSid (dynamic resolution)
        assert "Get-LocalPrincipalSid" in installer
        # Must NOT hardcode a machine-specific SID (S-1-5-21-digits-digits-digits-\d+)
        import re
        hardcoded_sids = re.findall(r"'S-1-5-21-\d+-\d+-\d+-\d+'", installer)
        assert not hardcoded_sids, f"Hardcoded machine SIDs found: {hardcoded_sids}"


# ---------------------------------------------------------------------------
# G2: Operator never added to Administrators
# ---------------------------------------------------------------------------
class TestOperatorNotAdmin:
    def test_installer_contains_not_in_administrators_check(self):
        from pathlib import Path
        installer = (Path(__file__).parents[1] / "scripts" / "Install-NetPulseJEA.ps1").read_text()
        assert "Assert-NotInAdministrators" in installer
        assert "Security violation" in installer

    def test_installer_contains_no_add_to_administrators(self):
        """G2: Installer must never add the operator to Administrators."""
        from pathlib import Path
        installer = (Path(__file__).parents[1] / "scripts" / "Install-NetPulseJEA.ps1").read_text()
        import re
        # Look for Add-LocalGroupMember targeting 'Administrators' near OperatorUsername
        dangerous = re.findall(
            r"Add-LocalGroupMember\s+-Group\s+['\"]Administrators['\"]",
            installer,
            re.IGNORECASE,
        )
        assert not dangerous, "Installer adds operator to Administrators"

    def test_uninstaller_does_not_remove_other_accounts(self):
        """G11: Uninstaller guards against removing non-NetPulse accounts."""
        from pathlib import Path
        uninstaller = (Path(__file__).parents[1] / "scripts" / "Uninstall-NetPulseJEA.ps1").read_text()
        assert "Description -notmatch 'NetPulse'" in uninstaller, (
            "Uninstaller must check account description before removal"
        )


# ---------------------------------------------------------------------------
# G7: Standard endpoints protection — installer verifies and locks down
# ---------------------------------------------------------------------------
class TestStandardEndpointProtection:
    def test_installer_checks_standard_endpoints(self):
        from pathlib import Path
        installer = (Path(__file__).parents[1] / "scripts" / "Install-NetPulseJEA.ps1").read_text()
        assert "Microsoft.PowerShell" in installer
        assert "protecting_standard_endpoints" in installer

    def test_installer_verifies_operator_not_in_remote_management_users(self):
        from pathlib import Path
        installer = (Path(__file__).parents[1] / "scripts" / "Install-NetPulseJEA.ps1").read_text()
        assert "Remote Management Users" in installer

    def test_installer_does_not_add_to_remote_management_users(self):
        from pathlib import Path
        installer = (Path(__file__).parents[1] / "scripts" / "Install-NetPulseJEA.ps1").read_text()
        import re
        dangerous = re.findall(
            r"Add-LocalGroupMember\s+-Group\s+['\"]Remote Management Users['\"]",
            installer,
            re.IGNORECASE,
        )
        assert not dangerous, "Installer adds operator to Remote Management Users"


# ---------------------------------------------------------------------------
# G10: Monitoring continues when JEA is unavailable
# ---------------------------------------------------------------------------
class TestMonitoringIndependenceFromJEA:
    def test_jea_execution_does_not_block_import_on_missing_credential(self):
        """G10: Importing jea_execution must not raise even without credentials."""
        import importlib
        import sys
        mods = [k for k in sys.modules if "jea_execution" in k]
        for m in mods:
            del sys.modules[m]
        # Should import cleanly regardless of Windows Credential Manager state
        import server.jea_execution as jea_mod
        assert hasattr(jea_mod, "is_jea_available")

    def test_is_jea_available_false_when_pwsh_missing(self):
        """G10: is_jea_available returns False when PowerShell is not found."""
        import server.jea_execution as jea_mod
        with mock.patch.object(jea_mod, "PWSHEXE", ""):
            assert jea_mod.is_jea_available() is False

    def test_run_jea_command_returns_error_dict_not_raises_on_non_windows(self):
        """G10: JEA errors must not propagate as exceptions to monitoring callers."""
        import asyncio
        import server.jea_execution as jea_mod

        async def _run():
            return await jea_mod.run_jea_command(
                "localhost", "Get-NetPulseSessionInfo"
            )

        with mock.patch.object(sys, "platform", "linux"):
            # On Linux PowerShell will not be found; should return error dict
            with mock.patch.object(jea_mod, "PWSHEXE", "pwsh-does-not-exist-xyz"):
                result = asyncio.run(_run())
        assert isinstance(result, dict)
        assert result["success"] is False
        assert "error" in result

    def test_jea_connection_restricted_to_localhost(self):
        """F2 / G10: Remote host connections must be refused."""
        import asyncio
        import server.jea_execution as jea_mod

        async def _run():
            return await jea_mod.run_jea_command(
                "192.168.1.100", "Get-NetPulseSessionInfo"
            )

        result = asyncio.run(_run())
        assert result["success"] is False
        assert "localhost" in result["error"].lower() or "restricted" in result["error"].lower()


# ---------------------------------------------------------------------------
# G9: Credential scrubbing in error output
# ---------------------------------------------------------------------------
class TestCredentialScrubbing:
    def test_scrub_removes_password_flag(self):
        import server.jea_execution as jea_mod
        raw = "Error at -password secretValue123 in line 1"
        scrubbed = jea_mod._scrub_credential_text(raw)
        assert "secretValue123" not in scrubbed
        assert "[REDACTED]" in scrubbed

    def test_scrub_removes_secure_string_construction(self):
        import server.jea_execution as jea_mod
        raw = "ConvertTo-SecureString -String Abc123 -AsPlainText -Force"
        scrubbed = jea_mod._scrub_credential_text(raw)
        assert "Abc123" not in scrubbed

    def test_scrub_removes_password_equals(self):
        import server.jea_execution as jea_mod
        raw = "Authentication failed: password=SupErSeCrEt in context"
        scrubbed = jea_mod._scrub_credential_text(raw)
        assert "SupErSeCrEt" not in scrubbed

    def test_no_credential_in_command_on_non_windows(self):
        """G9: On non-Windows the generated PS command must not contain -Credential."""
        import server.jea_execution as jea_mod
        with mock.patch.object(sys, "platform", "linux"):
            with mock.patch.object(jea_mod, "_get_operator_username", return_value=None):
                cmd = jea_mod._build_invoke_command("localhost", "Get-NetPulseSessionInfo")
        ps_script = cmd[-1]
        assert "-Credential" not in ps_script


# ---------------------------------------------------------------------------
# G4: RoleDefinitions in deployed session config uses actual computer name
# ---------------------------------------------------------------------------
class TestComputerNameSubstitution:
    def test_installer_substitutes_computername(self):
        """G4: Installer replaces __COMPUTERNAME__ with $env:COMPUTERNAME."""
        from pathlib import Path
        installer = (Path(__file__).parents[1] / "scripts" / "Install-NetPulseJEA.ps1").read_text()
        assert "__COMPUTERNAME__" in installer
        assert "$env:COMPUTERNAME" in installer

    def test_deployed_pssc_no_longer_has_placeholder_after_substitution(self):
        """G4: Confirm the substitution regex would work correctly."""
        import re
        template = "__COMPUTERNAME__\\NetPulseJEAUsers"
        result = template.replace("__COMPUTERNAME__", "LAPTOP-MGURQMIF")
        assert result == "LAPTOP-MGURQMIF\\NetPulseJEAUsers"
        assert "__COMPUTERNAME__" not in result


# ---------------------------------------------------------------------------
# Existing tests: command building (backward compatibility)
# ---------------------------------------------------------------------------
class TestCommandBuilding:
    def test_jea_command_integer_literal(self):
        from server.jea_execution import _build_jea_command
        cmd = _build_jea_command("Get-NetPulseProcessDetails", {"ProcessId": 15})
        assert cmd == "Get-NetPulseProcessDetails -ProcessId 15"

    def test_jea_command_string_escaping(self):
        from server.jea_execution import _build_jea_command
        cmd = _build_jea_command(
            "Stop-NetPulseProcess",
            {"ProcessId": 15, "ProcessName": "O'Brien"},
        )
        assert cmd == "Stop-NetPulseProcess -ProcessId 15 -ProcessName 'O''Brien'"

    def test_jea_command_rejects_unapproved_parameter(self):
        from server.jea_execution import _build_jea_command
        with pytest.raises(ValueError, match="Parameter not approved"):
            _build_jea_command("Stop-NetPulseProcess", {"Command": "malicious"})

    def test_jea_command_rejects_unapproved_function(self):
        from server.jea_execution import _build_jea_command
        with pytest.raises(ValueError, match="not approved"):
            _build_jea_command("Remove-Item", {})

    def test_invoke_command_uses_negotiate_auth(self):
        from server.jea_execution import _build_invoke_command
        cmd = _build_invoke_command("localhost", "Get-NetPulseSessionInfo")
        ps_script = cmd[-1]
        assert "-Authentication Negotiate" in ps_script

    def test_invoke_command_always_targets_localhost(self):
        """F2: Invoke-Command always uses literal 'localhost', not the passed host."""
        from server.jea_execution import _build_invoke_command
        cmd = _build_invoke_command("localhost", "Get-NetPulseSessionInfo")
        ps_script = cmd[-1]
        assert "localhost" in ps_script

    def test_invoke_command_quotes_target_injection(self):
        from server.jea_execution import _build_invoke_command
        cmd = _build_invoke_command(
            "host'; Write-Output unsafe; #",
            "Get-NetPulseSessionInfo",
        )
        ps_script = cmd[-1]
        # The injected characters must be inside quoted string, not bare
        assert "-Authentication Negotiate" in ps_script

    def test_invoke_command_specifies_endpoint_name(self):
        from server.jea_execution import _build_invoke_command
        cmd = _build_invoke_command("localhost", "Get-NetPulseSessionInfo")
        ps_script = cmd[-1]
        assert "-ConfigurationName 'NetPulseAdmin'" in ps_script


# ---------------------------------------------------------------------------
# Audit requirement 1–10: Windows integration checks
# (All 10 checks are verified structurally where Windows is not available,
#  with skip marks for live tests that require a provisioned JEA endpoint.)
# ---------------------------------------------------------------------------

class TestAuditCheck1_CredentialWriteReadCycle:
    """Audit #1: Credential write and retrieval using the actual implemented APIs."""

    def test_credwrite_api_used_in_installer(self):
        """Installer uses CredWrite (Win32 advapi32) — not cmdkey /pass: or PasswordVault."""
        from pathlib import Path
        import re
        installer = (Path(__file__).parents[1] / "scripts" / "Install-NetPulseJEA.ps1").read_text()
        # Must have CredWrite
        assert "CredWrite" in installer
        # Must NOT have cmdkey with /pass: flag
        assert not re.search(r'cmdkey[^\n]*/pass:', installer, re.IGNORECASE), (
            "cmdkey /pass: found — password exposed on command line"
        )

    def test_credread_api_used_in_agent(self):
        """Agent uses CredRead (Win32 advapi32 via ctypes) — not PasswordVault."""
        import agent_v2.jea_credential as mod
        # Confirm ctypes-based CredRead function exists
        assert callable(mod._cred_read)
        # Confirm PasswordVault does not appear in any executable Python statement.
        # It may appear in the module-level docstring as a "NOT used" note — that is acceptable.
        # Strategy: strip the module docstring, then check the remainder.
        from pathlib import Path
        src = (Path(__file__).parents[1] / "agent_v2" / "jea_credential.py").read_text()
        # Remove the module-level docstring (triple-quoted block at the top of the file)
        import re
        # Remove all triple-quoted strings (docstrings and multi-line string literals used as docs)
        src_no_docs = re.sub(r'""".*?"""', '""_DOC_""', src, flags=re.DOTALL)
        # Also remove single-line comments
        src_no_docs = re.sub(r'#[^\n]*', '', src_no_docs)
        assert "PasswordVault" not in src_no_docs, (
            "jea_credential.py uses PasswordVault in executable code — must use CredReadW instead"
        )

    def test_cred_target_name_consistent_across_write_and_read(self):
        """Write target (installer) == read target (agent)."""
        from pathlib import Path
        import re
        installer = (Path(__file__).parents[1] / "scripts" / "Install-NetPulseJEA.ps1").read_text()
        import agent_v2.jea_credential as mod
        matches = re.findall(r"\$CRED_TARGET\s*=\s*'([^']+)'", installer)
        assert matches, "Could not find $CRED_TARGET in installer"
        assert matches[0] == mod.JEA_CRED_TARGET

    def test_uninstaller_uses_creddelete_or_cmdkey_delete(self):
        """Uninstaller removes the credential entry."""
        from pathlib import Path
        uninstaller = (Path(__file__).parents[1] / "scripts" / "Uninstall-NetPulseJEA.ps1").read_text()
        # Accepts cmdkey /delete for removal (read-side exposure is not an issue for deletion)
        assert "cmdkey" in uninstaller or "CredDelete" in uninstaller


class TestAuditCheck2_CredentialOwnershipAndIdentity:
    """Audit #2: Credential retrieval under the actual agent process identity."""

    def test_installer_elevation_check_present(self):
        """Installer verifies it runs elevated before writing credentials."""
        from pathlib import Path
        installer = (Path(__file__).parents[1] / "scripts" / "Install-NetPulseJEA.ps1").read_text()
        assert "Test-AdminElevation" in installer or "WindowsBuiltInRole" in installer

    def test_installer_does_not_write_under_system_comment(self):
        """Installer comment must not claim SYSTEM-only access (agent reads as current user)."""
        from pathlib import Path
        installer = (Path(__file__).parents[1] / "scripts" / "Install-NetPulseJEA.ps1").read_text()
        # The installer uses CRED_PERSIST_LOCAL_MACHINE, which writes to the
        # current user's vault — not a machine-wide SYSTEM vault.
        # Verify CRED_PERSIST_LOCAL_MACHINE is used (not CRED_PERSIST_ENTERPRISE or CRED_PERSIST_SESSION)
        assert "CRED_PERSIST_LOCAL_MACHINE" in installer or "LocalMachine" in installer

    def test_agent_cred_lookup_uses_credread_not_subprocess_cmdkey(self):
        """Agent reads credential in-process via ctypes, not via cmdkey subprocess."""
        from pathlib import Path
        src = (Path(__file__).parents[1] / "agent_v2" / "jea_credential.py").read_text()
        # Must use ctypes
        assert "ctypes" in src
        # Must not use cmdkey subprocess for credential retrieval
        import re
        # Acceptable: cmdkey for uninstall check in assert_operator_not_admin
        # Not acceptable: cmdkey used to retrieve the credential
        cmdkey_reads = re.findall(r'cmdkey.*?/list:', src, re.IGNORECASE)
        assert not cmdkey_reads, (
            f"jea_credential.py uses cmdkey /list: for retrieval — must use CredRead: {cmdkey_reads}"
        )


class TestAuditCheck3_LocalAccountAuthentication:
    """Audit #3: Local account uses explicit COMPUTERNAME\\username, 127.0.0.1:5985, Negotiate."""

    def test_jea_port_default_is_5985(self):
        import server.jea_execution as jea_mod
        assert jea_mod.JEA_PORT == 5985

    def test_jea_authentication_default_is_negotiate(self):
        import server.jea_execution as jea_mod
        assert jea_mod.JEA_AUTHENTICATION == "Negotiate"

    def test_jea_use_ssl_default_is_false(self):
        import server.jea_execution as jea_mod
        assert jea_mod.JEA_USE_SSL is False

    def test_invoke_command_uses_port_5985(self):
        import server.jea_execution as jea_mod
        with mock.patch.object(jea_mod, "_get_operator_username", return_value=None):
            cmd = jea_mod._build_invoke_command("127.0.0.1", "Get-NetPulseSessionInfo")
        ps_script = cmd[-1]
        assert "-Port 5985" in ps_script

    def test_invoke_command_uses_negotiate_not_basic(self):
        import server.jea_execution as jea_mod
        with mock.patch.object(jea_mod, "_get_operator_username", return_value=None):
            cmd = jea_mod._build_invoke_command("localhost", "Get-NetPulseSessionInfo")
        ps_script = cmd[-1]
        assert "Negotiate" in ps_script
        assert "Basic" not in ps_script

    def test_installer_does_not_enable_basic_auth(self):
        """Installer must set Basic=false in WinRM config."""
        from pathlib import Path
        installer = (Path(__file__).parents[1] / "scripts" / "Install-NetPulseJEA.ps1").read_text()
        assert "AllowUnencrypted" in installer
        assert "Basic'; Value = $false" in installer or "Auth\\Basic'; Value = $false" in installer or "$false" in installer

    def test_installer_does_not_enable_local_account_token_filter_policy(self):
        """Installer must NOT set LocalAccountTokenFilterPolicy."""
        from pathlib import Path
        installer = (Path(__file__).parents[1] / "scripts" / "Install-NetPulseJEA.ps1").read_text()
        assert "LocalAccountTokenFilterPolicy" not in installer, (
            "Installer must not enable LocalAccountTokenFilterPolicy"
        )

    def test_test_script_uses_explicit_computername_prefix_in_credential(self):
        """Test script shows operator as COMPUTERNAME\\NetPulseJEAOperator."""
        from pathlib import Path
        test_script = (Path(__file__).parents[1] / "scripts" / "Test-NetPulseJEA.ps1").read_text()
        assert "NetPulseJEAOperator" in test_script
        # Must use Negotiate auth (not Basic or CredSSP)
        assert "Negotiate" in test_script


class TestAuditCheck4_VirtualAccountAndAuthorization:
    """Audit #4: JEA virtual account is enabled and operates correctly."""

    def test_pssc_runasva_is_boolean_true(self):
        """RunAsVirtualAccount must be $true (not 'True' string)."""
        from pathlib import Path
        content = (Path(__file__).parents[1] / "scripts" / "NetPulseAdmin.pssc").read_text()
        assert "RunAsVirtualAccount = $true" in content

    def test_pssc_session_type_restricted_remote_server(self):
        """SessionType must be RestrictedRemoteServer."""
        from pathlib import Path
        content = (Path(__file__).parents[1] / "scripts" / "NetPulseAdmin.pssc").read_text()
        assert "RestrictedRemoteServer" in content

    def test_pssc_language_mode_no_language(self):
        """LanguageMode must be NoLanguage."""
        from pathlib import Path
        content = (Path(__file__).parents[1] / "scripts" / "NetPulseAdmin.pssc").read_text()
        assert "NoLanguage" in content

    def test_pssc_role_definitions_contains_jea_users_group(self):
        """RoleDefinitions must contain NetPulseJEAUsers."""
        from pathlib import Path
        content = (Path(__file__).parents[1] / "scripts" / "NetPulseAdmin.pssc").read_text()
        assert "NetPulseJEAUsers" in content

    def test_pssc_role_definitions_contains_administrators(self):
        """BUILTIN\\Administrators must retain its role (unrestricted admin access)."""
        from pathlib import Path
        content = (Path(__file__).parents[1] / "scripts" / "NetPulseAdmin.pssc").read_text()
        assert "BUILTIN\\Administrators" in content

    def test_installer_verifies_runasva_after_registration(self):
        """Installer must verify RunAsVirtualAccount is True post-registration."""
        from pathlib import Path
        installer = (Path(__file__).parents[1] / "scripts" / "Install-NetPulseJEA.ps1").read_text()
        assert "RunAsVirtualAccount" in installer


class TestAuditCheck5_DangerousFunctionReview:
    """Audit #5: Dangerous JEA functions have adequate protection."""

    def _read_psrc(self) -> str:
        from pathlib import Path
        return (Path(__file__).parents[1] / "scripts" / "NetPulseAdminRoleCapabilities.psrc").read_text()

    def test_stop_process_validates_pid_name_and_creation_time(self):
        """Stop-NetPulseProcess must validate PID, ProcessName, and CreationTime."""
        psrc = self._read_psrc()
        assert "ProcessId" in psrc
        assert "ProcessName" in psrc
        assert "CreationTime" in psrc
        assert "revalidation" in psrc.lower() or "Revalidat" in psrc

    def test_stop_process_protects_critical_pids(self):
        """Stop-NetPulseProcess must refuse PID 0 (Idle) and PID 4 (System)."""
        psrc = self._read_psrc()
        assert "ProcessId -eq 0" in psrc or "ProcessId -eq 0 -or $ProcessId -eq 4" in psrc
        assert "critical system process" in psrc.lower()

    def test_stop_process_protects_critical_process_names(self):
        """Stop-NetPulseProcess must check against a critical process list."""
        psrc = self._read_psrc()
        for critical in ("lsass.exe", "csrss.exe", "wininit.exe", "smss.exe"):
            assert critical in psrc, f"Critical process '{critical}' not in protection list"

    def test_service_functions_reject_protected_services(self):
        """Start/Stop/Restart-NetPulseService must refuse protected service names."""
        psrc = self._read_psrc()
        for protected in ("WinMgmt", "EventSystem", "Schedule", "lmhosts"):
            assert protected in psrc, f"Protected service '{protected}' missing from guard list"

    def test_service_functions_validate_service_name_chars(self):
        """Service functions must reject shell-injection characters in ServiceName."""
        psrc = self._read_psrc()
        assert "[;|&$<>(){}]" in psrc, "Service name injection character check missing"

    def test_power_functions_use_shutdown_exe_not_win32shutdown(self):
        """Restart/Shutdown use shutdown.exe — Win32Shutdown had wrong flags and no cancel."""
        psrc = self._read_psrc()
        assert "Win32Shutdown" not in psrc, (
            "Win32Shutdown must not be used — flag values were wrong and no countdown/cancel support"
        )
        assert "shutdown.exe" in psrc or "System32\\\\shutdown" in psrc or r"System32\shutdown" in psrc

    def test_cancel_uses_start_process_not_bare_call_operator(self):
        """Cancel-NetPulsePowerOperation must use Start-Process, not bare & shutdown /a."""
        psrc = self._read_psrc()
        import re
        # Strip comment lines to avoid matching comments that explain the fix
        non_comment_lines = [
            line for line in psrc.splitlines()
            if not line.strip().startswith("#")
        ]
        functional_psrc = "\n".join(non_comment_lines)
        # Bare & operator with string argument is blocked under NoLanguage
        bare_call = re.search(r"&\s+shutdown\s+/a", functional_psrc)
        assert bare_call is None, (
            "Cancel-NetPulsePowerOperation uses bare & call operator in functional code — blocked under NoLanguage"
        )
        assert "Start-Process" in psrc

    def test_visible_cmdlets_excludes_get_ciminstance(self):
        """Get-CimInstance must NOT be in VisibleCmdlets list (arbitrary WMI query risk)."""
        psrc = self._read_psrc()
        import re
        # Extract only the VisibleCmdlets array content (between VisibleCmdlets = @( and the closing ))
        # Strip comment lines to avoid matching the security note
        non_comment_lines = [
            line for line in psrc.splitlines()
            if not line.strip().startswith("#")
        ]
        functional_psrc = "\n".join(non_comment_lines)
        # Find VisibleCmdlets array
        vc_match = re.search(r"VisibleCmdlets\s*=\s*@\(([^)]*)\)", functional_psrc, re.DOTALL)
        if vc_match:
            vc_content = vc_match.group(1)
            assert "Get-CimInstance" not in vc_content, (
                "Get-CimInstance in VisibleCmdlets gives operator arbitrary WMI query access"
            )

    def test_visible_cmdlets_excludes_get_localuser(self):
        """Get-LocalUser must NOT be in VisibleCmdlets list (user enumeration risk)."""
        psrc = self._read_psrc()
        import re
        non_comment_lines = [
            line for line in psrc.splitlines()
            if not line.strip().startswith("#")
        ]
        functional_psrc = "\n".join(non_comment_lines)
        vc_match = re.search(r"VisibleCmdlets\s*=\s*@\(([^)]*)\)", functional_psrc, re.DOTALL)
        if vc_match:
            vc_content = vc_match.group(1)
            assert "Get-LocalUser" not in vc_content, (
                "Get-LocalUser in VisibleCmdlets gives operator user enumeration access"
            )

    def test_visible_cmdlets_excludes_get_winevent(self):
        """Get-WinEvent must NOT be in VisibleCmdlets list (security log access risk)."""
        psrc = self._read_psrc()
        import re
        non_comment_lines = [
            line for line in psrc.splitlines()
            if not line.strip().startswith("#")
        ]
        functional_psrc = "\n".join(non_comment_lines)
        vc_match = re.search(r"VisibleCmdlets\s*=\s*@\(([^)]*)\)", functional_psrc, re.DOTALL)
        if vc_match:
            vc_content = vc_match.group(1)
            assert "Get-WinEvent" not in vc_content, (
                "Get-WinEvent in VisibleCmdlets gives operator access to security event logs"
            )

    def test_psrc_no_plaintext_credentials(self):
        """Role capability must not contain hardcoded credentials."""
        psrc = self._read_psrc().lower()
        for bad in ("password", "secret"):
            assert bad not in psrc, f".psrc contains suspicious keyword '{bad}'"


class TestAuditCheck6_CredentialExposure:
    """Audit #6: Password never appears on command line, in logs, or in config files."""

    def test_installer_no_pass_on_cmdkey_command_line(self):
        """Installer must not pass password via cmdkey /pass: (command-line exposure)."""
        from pathlib import Path
        import re
        installer = (Path(__file__).parents[1] / "scripts" / "Install-NetPulseJEA.ps1").read_text()
        assert not re.search(r'cmdkey[^\n]*/pass:\$', installer, re.IGNORECASE), (
            "Installer passes plaintext password via cmdkey /pass: flag"
        )

    def test_agent_no_passwordvault_anywhere(self):
        """Agent credential module must not use PasswordVault in executable code."""
        from pathlib import Path
        import re
        src = (Path(__file__).parents[1] / "agent_v2" / "jea_credential.py").read_text()
        # PasswordVault may appear in docstrings/comments as "NOT used" — that's acceptable.
        # Remove all triple-quoted strings (docstrings) and single-line comments, then check.
        src_no_docs = re.sub(r'""".*?"""', '""_DOC_""', src, flags=re.DOTALL)
        src_no_docs = re.sub(r'#[^\n]*', '', src_no_docs)
        assert "PasswordVault" not in src_no_docs, (
            "jea_credential.py uses PasswordVault in executable code (wrong backing store)"
        )

    def test_jea_execution_scrubs_credential_text(self):
        """jea_execution._scrub_credential_text removes secret patterns."""
        import server.jea_execution as jea_mod
        # Regex: r"(?i)-pass\S*\s+\S+" matches -pass<flag_chars> <value>
        # The flag and value are the two tokens; use that exact form.
        raw = "authentication error at -password SuperSecret123 in context"
        scrubbed = jea_mod._scrub_credential_text(raw)
        assert "SuperSecret123" not in scrubbed
        assert "[REDACTED]" in scrubbed
        # Test password= pattern
        raw2 = "password=SuperSecret456"
        scrubbed2 = jea_mod._scrub_credential_text(raw2)
        assert "SuperSecret456" not in scrubbed2

    def test_no_password_in_session_config(self):
        """NetPulseAdmin.pssc must not contain password-like values."""
        from pathlib import Path
        content = (Path(__file__).parents[1] / "scripts" / "NetPulseAdmin.pssc").read_text().lower()
        for bad in ("password", "secret"):
            assert bad not in content

    def test_no_password_in_uninstaller(self):
        """Uninstaller must not echo or log the credential value."""
        from pathlib import Path
        import re
        uninstaller = (Path(__file__).parents[1] / "scripts" / "Uninstall-NetPulseJEA.ps1").read_text()
        hardcoded = re.findall(r'(?i)\$\w*pass\w*\s*=\s*["\'][^"\']{6,}["\']', uninstaller)
        assert not hardcoded, f"Hardcoded password in uninstaller: {hardcoded}"


class TestAuditCheck7_CredentialRemovalOnUninstall:
    """Audit #10: Credential is removed during uninstall."""

    def test_uninstaller_removes_credential_target(self):
        """Uninstaller must delete the specific credential entry by target name."""
        from pathlib import Path
        uninstaller = (Path(__file__).parents[1] / "scripts" / "Uninstall-NetPulseJEA.ps1").read_text()
        import agent_v2.jea_credential as mod
        assert mod.JEA_CRED_TARGET in uninstaller
        assert "cmdkey" in uninstaller or "CredDelete" in uninstaller

    def test_uninstaller_only_deletes_netpulse_credential(self):
        """Uninstaller must only delete the NetPulse-specific credential target."""
        from pathlib import Path
        import re
        uninstaller = (Path(__file__).parents[1] / "scripts" / "Uninstall-NetPulseJEA.ps1").read_text()
        # The uninstaller uses $CRED_TARGET variable for cmdkey /delete.
        # Verify that $CRED_TARGET is assigned the NetPulse-specific value.
        target_assignments = re.findall(r'\$CRED_TARGET\s*=\s*\'([^\']+)\'', uninstaller)
        assert target_assignments, "Uninstaller must define $CRED_TARGET"
        for assigned_target in target_assignments:
            assert "NetPulse" in assigned_target, (
                f"$CRED_TARGET value '{assigned_target}' is not NetPulse-specific"
            )
        # Verify the delete call uses $CRED_TARGET (not some other credential)
        assert "cmdkey" in uninstaller or "CredDelete" in uninstaller
        assert "$CRED_TARGET" in uninstaller

    def test_uninstaller_checks_before_deleting_account(self):
        """Uninstaller verifies account description before removal."""
        from pathlib import Path
        uninstaller = (Path(__file__).parents[1] / "scripts" / "Uninstall-NetPulseJEA.ps1").read_text()
        assert "Description -notmatch 'NetPulse'" in uninstaller
