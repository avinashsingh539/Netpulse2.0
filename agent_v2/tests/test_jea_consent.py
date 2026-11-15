import ctypes
from ctypes import wintypes

from agent_v2 import jea_consent


class FakeFunction:
    def __init__(self, callback):
        self.callback = callback
        self.argtypes = None
        self.restype = None

    def __call__(self, *args):
        return self.callback(*args)


def test_elevated_launcher_waits_for_and_verifies_provisioning(monkeypatch):
    calls = []

    def shell_execute(info_pointer):
        info = info_pointer._obj
        assert info.lpVerb == "runas"
        assert info.lpFile == "powershell.exe"
        assert "C:\\Program Files\\NetPulse\\Install.ps1" in info.lpParameters
        info.hProcess = 1234
        return 1

    def wait_for_single_object(handle, timeout):
        calls.append(("wait", handle, timeout))
        return 0

    def get_exit_code(handle, exit_code_pointer):
        ctypes.cast(exit_code_pointer, ctypes.POINTER(wintypes.DWORD)).contents.value = 0
        return 1

    def close_handle(handle):
        calls.append(("close", handle))
        return 1

    shell32 = type(
        "Shell32",
        (),
        {"ShellExecuteExW": FakeFunction(shell_execute)},
    )()
    kernel32 = type(
        "Kernel32",
        (),
        {
            "WaitForSingleObject": FakeFunction(wait_for_single_object),
            "GetExitCodeProcess": FakeFunction(get_exit_code),
            "CloseHandle": FakeFunction(close_handle),
        },
    )()

    monkeypatch.setattr(jea_consent.os, "name", "nt")
    monkeypatch.setattr(
        jea_consent.ctypes,
        "WinDLL",
        lambda name, **kwargs: shell32 if name == "shell32" else kernel32,
    )

    result = jea_consent._run_powershell_as_admin(
        "C:\\Program Files\\NetPulse\\Install.ps1",
        ["-AgentId", "agent-local-01"],
    )

    assert result == 0
    assert calls == [("wait", 1234, 0xFFFFFFFF), ("close", 1234)]


def test_uac_cancellation_returns_failure(monkeypatch):
    def shell_execute(_info_pointer):
        return 0

    shell32 = type(
        "Shell32",
        (),
        {"ShellExecuteExW": FakeFunction(shell_execute)},
    )()
    monkeypatch.setattr(jea_consent.os, "name", "nt")
    monkeypatch.setattr(
        jea_consent.ctypes,
        "WinDLL",
        lambda _name, **_kwargs: shell32,
    )
    monkeypatch.setattr(jea_consent.ctypes, "get_last_error", lambda: 1223)

    assert jea_consent._run_powershell_as_admin("install.ps1", []) == -1
