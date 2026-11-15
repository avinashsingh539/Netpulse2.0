# Experimental Windows JEA Status

Windows Just Enough Administration (JEA) is an optional remote-management feature. It is separate from normal monitoring and telemetry collection; hosts remain monitoring-only unless an administrator explicitly provisions and enables remote management.

## Release status

**JEA is experimental and is not part of the verified staging setup. Do not provision it or enable remote actions until the release gates below are met.**

The current provisioning script changes local WinRM/JEA configuration and firewall state. Its default configuration uses HTTP WinRM on port `5985` and enables unencrypted traffic, so it is not appropriate for an untrusted network. The uninstall script removes the NetPulse endpoint and JEA files but does not restore all prior WinRM service, listener, firewall, or TrustedHosts settings.

The local test script currently has incorrect control flow: its test steps are inside the result-recording function rather than being run as top-level test steps. It passes a PowerShell syntax parse, but that does not mean the tests execute. Do not treat it as verification.

## Release gates

Before describing JEA as supported or using it outside isolated development:

1. Complete a security review of provisioning, remote execution, consent, authentication, and audit behavior.
2. Replace the unencrypted default transport with a validated, appropriately secured WinRM configuration.
3. Repair the test runner and execute the full test on a disposable Windows machine.
4. Verify the resulting WinRM service, listeners, firewall rules, and rollback procedure against a recorded baseline.

The standard NetPulse monitoring setup and its verification do not require JEA. Use the root [README](../README.md), [server setup guide](../SERVER_SETUP_WINDOWS.md), and [agent setup guide](../AGENT_SETUP_WINDOWS.md) for the supported staging workflow.
