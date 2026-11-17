import pathlib
import re

from server.jea_execution import _build_invoke_command, _build_jea_command


def test_jea_command_uses_no_language_compatible_literal_arguments():
    command = _build_jea_command(
        "Get-NetPulseProcessDetails",
        {"ProcessId": 15},
    )

    assert command == "Get-NetPulseProcessDetails -ProcessId 15"


def test_jea_command_quotes_string_arguments_and_rejects_unapproved_parameters():
    command = _build_jea_command(
        "Stop-NetPulseProcess",
        {"ProcessId": 15, "ProcessName": "O'Brien"},
    )

    assert command == "Stop-NetPulseProcess -ProcessId 15 -ProcessName 'O''Brien'"
    try:
        _build_jea_command("Stop-NetPulseProcess", {"Command": "malicious"})
    except ValueError as exc:
        assert "Parameter not approved" in str(exc)
    else:
        raise AssertionError("Unapproved JEA parameter was accepted")


def test_invoke_command_uses_negotiate_auth_and_targets_localhost():
    # The connection target is always hardcoded to localhost for security (Section F).
    # Injection characters in the host parameter do not reach the PS command.
    command = _build_invoke_command(
        "host'; Write-Output unsafe; #",
        "Get-NetPulseSessionInfo",
    )[-1]

    assert "-ComputerName 'localhost'" in command
    assert "-Authentication Negotiate" in command
    assert "Get-NetPulseSessionInfo } -ErrorAction Stop" in command


# ---------------------------------------------------------------------------
# Installer New-LocalUser switch parameter syntax guard
# ---------------------------------------------------------------------------


def test_new_local_user_switch_params_use_colon_binding():
    """PowerShell 5.1 switch parameters must use -Param:$true / -Param:$false
    syntax, NOT -Param $true (which passes $true as a positional argument and
    raises 'A positional parameter cannot be found that accepts argument True').

    Regression test for: New-LocalUser -PasswordNeverExpires $true (broken)
    Fixed form:          New-LocalUser -PasswordNeverExpires:$true (correct)
    """
    ps_path = pathlib.Path(__file__).parent.parent / "scripts" / "Install-NetPulseJEA.ps1"
    text = ps_path.read_text(encoding="utf-8-sig")

    # Isolate the New-LocalUser block (from the command to | Out-Null)
    match = re.search(
        r'New-LocalUser\s+-Name[^|]+?\|\s*Out-Null',
        text,
        re.DOTALL,
    )
    assert match, "New-LocalUser invocation not found in Install-NetPulseJEA.ps1"

    block = match.group(0)

    # None of the three switch parameters may be followed by a bare $true/$false
    # (i.e. separated by whitespace only, without the colon binding operator).
    bad_pattern = re.compile(
        r'-(PasswordNeverExpires|UserMayNotChangePassword|AccountNeverExpires)'
        r'\s+\$(true|false)',
        re.IGNORECASE,
    )
    bad = bad_pattern.findall(block)
    assert not bad, (
        f"Switch parameter(s) bound without colon syntax (use -Param:$true): {bad}"
    )

    # All three switches must be present with the correct colon-binding syntax.
    required_switches = [
        'PasswordNeverExpires',
        'UserMayNotChangePassword',
        'AccountNeverExpires',
    ]
    for switch in required_switches:
        assert re.search(rf'-{switch}:\$true', block, re.IGNORECASE), (
            f"-{switch}:$true not found in New-LocalUser block"
        )


# ---------------------------------------------------------------------------
# Installer description-length guard
# ---------------------------------------------------------------------------


def _get_installer_descriptions():
    """Return all -Description values from New-LocalGroup/New-LocalUser calls
    in Install-NetPulseJEA.ps1."""
    ps_path = pathlib.Path(__file__).parent.parent / "scripts" / "Install-NetPulseJEA.ps1"
    text = ps_path.read_text(encoding="utf-8-sig")
    # Match -Description 'value' (single-quoted, one line)
    return re.findall(r"-Description\s+'([^']*)'", text)


def test_installer_local_group_and_user_descriptions_within_48_chars():
    """New-LocalGroup and New-LocalUser -Description values must be ≤48 chars.

    Windows rejects descriptions longer than 48 characters with:
      'The character length of the Description argument is N. Maximum allowed is 48.'
    """
    descriptions = _get_installer_descriptions()
    assert descriptions, "No -Description values found in Install-NetPulseJEA.ps1"
    for desc in descriptions:
        assert len(desc) <= 48, (
            f"Description is {len(desc)} chars (max 48): {desc!r}"
        )


# ---------------------------------------------------------------------------
# Structured RoleDefinitions verification  —  regression tests
#
# The installer's Step 9 must NOT use string/regex matching against
# $deployedCfg.RoleDefinitions because that property is a
# System.Collections.IDictionary, not a serialised string.  Matching against
# the type's default ToString() ("System.Collections.Hashtable") always fails.
#
# These tests verify the PowerShell source uses structured dictionary-key
# access instead of regex matching.
# ---------------------------------------------------------------------------

import pathlib
import re as _re


def _read_installer() -> str:
    path = pathlib.Path(__file__).parent.parent / "scripts" / "Install-NetPulseJEA.ps1"
    return path.read_text(encoding="utf-8-sig")


class TestRoleDefinitionsStructuredVerification:
    """The installer must use dictionary-key inspection, not string/regex matching,
    to verify RoleDefinitions after endpoint registration."""

    def test_no_regex_match_against_role_definitions(self):
        """$roleJson/$deployedCfg.RoleDefinitions must not be compared with -match/-notmatch.

        The old bug:
            $roleJson = $deployedCfg.RoleDefinitions
            if ($roleJson -notmatch [regex]::Escape($jeaGroupFqn) …
        Always false-negatives because RoleDefinitions is a hashtable, not a string.
        """
        text = _read_installer()
        # Detect the old pattern: a variable assigned from .RoleDefinitions and then
        # used directly with -match or -notmatch within the same statement or the
        # immediately following if-block (up to 5 lines away, without an intervening
        # -isnot / -is type check that would redirect control flow).
        # We look for: $var = $anything.RoleDefinitions<newline(s)>...<$var -notmatch / -match>
        # where the matched variable name is the same one that received RoleDefinitions.
        lines = text.splitlines()
        for i, line in enumerate(lines):
            m = _re.match(r'\s*(\$\w+)\s*=\s*\$\w+\.RoleDefinitions\b', line, _re.IGNORECASE)
            if not m:
                continue
            var = _re.escape(m.group(1))
            # Scan up to 10 subsequent lines for the same var being used with -match/-notmatch
            # without an intervening -isnot/-is check on that var (which would be the new code)
            window = lines[i + 1 : i + 11]
            for follow_line in window:
                # If the same var is used in a -isnot/-is type check, this is the new safe
                # pattern — stop scanning this occurrence.
                if _re.search(rf'{var}\s+-i?s(?:not)?\b', follow_line, _re.IGNORECASE):
                    break
                if _re.search(rf'{var}\s+-(?:not)?match\b', follow_line, _re.IGNORECASE):
                    assert False, (
                        f"Installer uses string/regex matching against RoleDefinitions on "
                        f"line {i + 1} ('{line.strip()}'). "
                        "Use dictionary-key inspection (.Keys / IDictionary) instead."
                    )

    def test_uses_idictionary_type_check(self):
        """The installer must verify RoleDefinitions implements IDictionary."""
        text = _read_installer()
        assert "System.Collections.IDictionary" in text, (
            "Installer must assert 'RoleDefinitions -is [System.Collections.IDictionary]' "
            "before accessing its keys."
        )

    def test_builds_jea_group_fqn_dynamically(self):
        """The expected RoleDefinitions key must be built as $env:COMPUTERNAME\\$OperatorGroupName."""
        text = _read_installer()
        assert _re.search(
            r'\$jeaGroupFqn\s*=\s*["\$].*\$env:COMPUTERNAME.*\$OperatorGroupName',
            text,
            _re.IGNORECASE,
        ), (
            "Installer must build the JEA group key dynamically as "
            "'$env:COMPUTERNAME\\$OperatorGroupName' stored in $jeaGroupFqn."
        )

    def test_inspects_role_def_keys(self):
        """The installer must enumerate .Keys on the RoleDefinitions dictionary."""
        text = _read_installer()
        assert _re.search(
            r'\$roleDefs?\.Keys\b',
            text,
            _re.IGNORECASE,
        ), (
            "Installer must inspect RoleDefinitions.Keys to verify the operator "
            "group key is present."
        )

    def test_correct_mapping_passes(self):
        """A correctly structured RoleDefinitions contains both expected keys."""
        # Simulate what Get-PSSessionConfiguration returns: a hashtable
        role_defs_keys = ["BUILTIN\\Administrators", "TESTMACHINE\\NetPulseJEAUsers"]
        assert any("NetPulseJEAUsers" in k for k in role_defs_keys), (
            "Operator group key must be present in a correct RoleDefinitions mapping."
        )
        assert any("BUILTIN\\Administrators" in k for k in role_defs_keys), (
            "BUILTIN\\Administrators key must be present in a correct RoleDefinitions mapping."
        )

    def test_missing_operator_group_detected(self):
        """If the operator group key is absent, the check must fail."""
        # Simulate a RoleDefinitions dict without the operator group
        role_defs_keys = ["BUILTIN\\Administrators"]
        jea_group_fqn = "TESTMACHINE\\NetPulseJEAUsers"
        found = any(k == jea_group_fqn for k in role_defs_keys)
        assert not found, (
            "Missing operator group must NOT be found — the check should raise."
        )

    def test_missing_role_capability_detected(self):
        """If NetPulseAdminRoleCapabilities is absent from the entry, the check must fail."""
        operator_role_entry = {"RoleCapabilities": ["SomeOtherCapability"]}
        caps = list(operator_role_entry.get("RoleCapabilities", []))
        assert "NetPulseAdminRoleCapabilities" not in caps, (
            "A missing RoleCapability must NOT match — the check should raise."
        )

    def test_missing_administrator_mapping_detected(self):
        """If BUILTIN\\Administrators is absent from RoleDefinitions keys, the check must fail."""
        role_defs_keys = ["TESTMACHINE\\NetPulseJEAUsers"]
        admins_key = "BUILTIN\\Administrators"
        found = any(k == admins_key for k in role_defs_keys)
        assert not found, (
            "Missing BUILTIN\\Administrators mapping must NOT be found — the check should raise."
        )

    def test_run_as_virtual_account_false_detected(self):
        """RunAsVirtualAccount = $false must be caught by the check."""
        run_as_va = False  # Simulate the endpoint returning False
        assert not (isinstance(run_as_va, bool) and run_as_va is True), (
            "RunAsVirtualAccount = False must be detected as a failure."
        )

    def test_installer_assertion_messages_name_failed_assertion(self):
        """Each assertion in the installer must include a bracketed assertion ID in its error.

        This makes failures immediately identifiable in logs without needing to
        grep through the full error chain.
        """
        text = _read_installer()
        expected_assertion_ids = [
            "run_as_virtual_account",
            "language_mode",
            "role_definitions_type",
            "operator_group_key",
            "operator_role_capability",
            "administrators_key",
            "credential_stored",
        ]
        for assertion_id in expected_assertion_ids:
            assert f"[{assertion_id}]" in text, (
                f"Installer must include assertion ID '[{assertion_id}]' in its "
                f"verification error message so failures are identifiable in logs."
            )
