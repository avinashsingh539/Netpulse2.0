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


def test_invoke_command_uses_current_credentials_and_quotes_target():
    command = _build_invoke_command(
        "host'; Write-Output unsafe; #",
        "Get-NetPulseSessionInfo",
    )[-1]

    assert "-ComputerName 'host''; Write-Output unsafe; #'" in command
    assert "-Authentication Negotiate" in command
    assert "-Credential" not in command
    assert "Get-NetPulseSessionInfo } -ErrorAction Stop" in command
