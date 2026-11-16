# Experimental Windows JEA Status

Windows Just Enough Administration (JEA) is an optional remote-management feature. It is separate from normal monitoring and telemetry collection; hosts remain monitoring-only unless an administrator explicitly provisions and enables remote management.

## Release status

**JEA remains experimental and has not been validated on the Windows installation target. Do not install it as part of this correction pass.**

The installer defaults to HTTP WinRM on loopback only, keeps `AllowUnencrypted=false`, disables Basic authentication, enables Negotiate/Kerberos, and creates no inbound firewall rule. WinRM HTTP with Negotiate/Kerberos protects messages with authentication-based encryption; HTTP is not TLS. Remote mode is an explicit opt-in, requires an explicit firewall remote-address scope, and supports domain Kerberos over HTTP or HTTPS with a server-authentication certificate. HTTPS clients retain normal certificate-chain and hostname validation.

If provisioning returns WinRM error `0x80338169`, `winrm helpmsg 0x80338169` identifies a Public network profile blocking WinRM firewall-exception configuration. Do not run `winrm quickconfig`, change the network profile, or add a Public-profile rule to work around it. The installer reports the failing command, exception metadata, and native error details; local-only provisioning does not need an inbound firewall exception.

The installed role capability is under `C:\Program Files\WindowsPowerShell\Modules\NetPulseJEA\RoleCapabilities\NetPulseAdminRoleCapabilities.psrc`. The endpoint role and connection ACL are restricted to `BUILTIN\Administrators`. The test script records each sequential result, returns a nonzero exit code for failures, and cleans up only its own test-created process and session.

## Release gates

Before describing JEA as ready or supported:

1. Run `Test-PSSessionConfigurationFile` on the target Windows PowerShell installation and verify module/role-capability resolution.
2. Execute `scripts\Test-NetPulseJEA.ps1` on a disposable Windows target and review every PASS/FAIL.
3. Verify effective WinRM listeners, auth settings, message encryption, firewall profiles/scopes, endpoint ACLs, module ACLs, and transcript ACLs on that target.
4. Review rollback behavior against a recorded pre-installation baseline; uninstall intentionally retains the general WinRM service and listener.

The standard NetPulse monitoring setup and its verification do not require JEA. Use the root [README](../README.md), [server setup guide](../SERVER_SETUP_WINDOWS.md), and [agent setup guide](../AGENT_SETUP_WINDOWS.md) for the supported staging workflow.
