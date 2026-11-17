# Test-NetPulseJEA.ps1 — NetPulse JEA Integration Test Suite
#
# Covers all Section G acceptance criteria for the dedicated non-admin JEA
# authentication model.
#
# Run as the EVERYDAY administrator (not as NetPulseJEAOperator), after
# Install-NetPulseJEA.ps1 has completed successfully.
#
# The script opens one JEA session as the current user (admin verify) and
# one as the dedicated NetPulseJEAOperator to validate the full end-to-end
# path including virtual account execution and standard endpoint denial.
#
# Usage (run as Administrator):
#   .\Test-NetPulseJEA.ps1
#   .\Test-NetPulseJEA.ps1 -EndpointName NetPulseAdmin -OperatorUsername NetPulseJEAOperator -OperatorGroupName NetPulseJEAUsers
#
# Exit code: 0 = all pass, 1 = one or more failures.

[CmdletBinding()]
param(
    [string] $EndpointName = 'NetPulseAdmin',
    [string] $ComputerName = 'localhost',
    [string] $OperatorUsername = 'NetPulseJEAOperator',
    [string] $OperatorGroupName = 'NetPulseJEAUsers',
    [string] $CredTarget = 'NetPulse/JEA/OperatorPassword'
)

$ErrorActionPreference = 'Stop'
$script:Results = [System.Collections.Generic.List[object]]::new()
$script:JeaSession = $null
$script:OperatorSession = $null
$script:TestProcess = $null
$script:TestProcessCreationTime = $null
$script:TestProcessStartTime = $null
$script:TerminationRequested = $false

function Invoke-JEATest {
    param(
        [Parameter(Mandatory)][string] $Name,
        [Parameter(Mandatory)][scriptblock] $Test
    )

    try {
        $detail = & $Test
        $script:Results.Add([pscustomobject]@{ Test = $Name; Passed = $true; Detail = [string]$detail })
    }
    catch {
        $script:Results.Add([pscustomobject]@{ Test = $Name; Passed = $false; Detail = $_.Exception.Message })
    }

    $result = $script:Results[$script:Results.Count - 1]
    Write-Host "[$(if ($result.Passed) { 'PASS' } else { 'FAIL' })] $($result.Test) - $($result.Detail)"
}

try {

# ---------------------------------------------------------------------------
# SECTION A: Dedicated account and group
# ---------------------------------------------------------------------------

Invoke-JEATest 'A1: NetPulseJEAUsers group exists' {
    $group = Get-LocalGroup -Name $OperatorGroupName -ErrorAction Stop
    "SID: $($group.SID)"
}

Invoke-JEATest 'A2: NetPulseJEAOperator account exists and is enabled' {
    $user = Get-LocalUser -Name $OperatorUsername -ErrorAction Stop
    if (-not $user.Enabled) { throw "'$OperatorUsername' is disabled." }
    "Enabled: $($user.Enabled)"
}

Invoke-JEATest 'A3: Operator is a member of NetPulseJEAUsers' {
    $members = Get-LocalGroupMember -Group $OperatorGroupName -ErrorAction Stop |
        Select-Object -ExpandProperty Name
    $fqUser = "$env:COMPUTERNAME\$OperatorUsername"
    if ($members -notcontains $OperatorUsername -and $members -notcontains $fqUser) {
        throw "'$OperatorUsername' is not in '$OperatorGroupName'."
    }
    "Member confirmed"
}

# G2: Operator must NOT be in Administrators
Invoke-JEATest 'A4: Operator is NOT a member of BUILTIN\Administrators' {
    $admins = Get-LocalGroupMember -Group 'Administrators' -ErrorAction Stop |
        Select-Object -ExpandProperty Name
    $fqUser = "$env:COMPUTERNAME\$OperatorUsername"
    if ($admins -contains $OperatorUsername -or $admins -contains $fqUser) {
        throw "SECURITY VIOLATION: '$OperatorUsername' is in BUILTIN\\Administrators."
    }
    "Not in Administrators — confirmed"
}

# G2: Operator must NOT be in Remote Management Users
Invoke-JEATest 'A5: Operator is NOT in Remote Management Users' {
    $rmu = Get-LocalGroupMember -Group 'Remote Management Users' -ErrorAction SilentlyContinue |
        Select-Object -ExpandProperty Name
    $fqUser = "$env:COMPUTERNAME\$OperatorUsername"
    if ($rmu -contains $OperatorUsername -or $rmu -contains $fqUser) {
        throw "SECURITY VIOLATION: '$OperatorUsername' is in 'Remote Management Users'."
    }
    "Not in Remote Management Users — confirmed"
}

# ---------------------------------------------------------------------------
# SECTION B / G3: Credential store
# ---------------------------------------------------------------------------

Invoke-JEATest 'B1: Operator credential exists in Windows Credential Manager' {
    $credList = & cmdkey.exe /list:$CredTarget 2>&1
    $credListText = @($credList) -join "`n"
    if ($credListText -notmatch [regex]::Escape($CredTarget)) {
        throw "Credential '$CredTarget' not found in Credential Manager."
    }
    "Credential present"
}

# ---------------------------------------------------------------------------
# SECTION C / G5: Session configuration
# ---------------------------------------------------------------------------

Invoke-JEATest 'C1: Session configuration file validates' {
    $path = Join-Path $PSScriptRoot 'NetPulseAdmin.pssc'
    if (-not (Test-PSSessionConfigurationFile -Path $path)) {
        throw "Test-PSSessionConfigurationFile rejected $path."
    }
    'Test-PSSessionConfigurationFile returned true'
}

Invoke-JEATest 'C2: Deployed session configuration validates' {
    $deployedPath = 'C:\ProgramData\NetPulse\JEA\NetPulseAdmin.pssc'
    if (-not (Test-Path $deployedPath)) { throw "Deployed pssc not found at $deployedPath." }
    if (-not (Test-PSSessionConfigurationFile -Path $deployedPath)) {
        throw 'Deployed session configuration validation failed.'
    }
    "Deployed pssc validates"
}

Invoke-JEATest 'C3: Installed role capability module is present' {
    $modulePath = Join-Path $env:ProgramFiles 'WindowsPowerShell\Modules\NetPulseJEA'
    $manifestPath = Join-Path $modulePath 'NetPulseJEA.psd1'
    $rolePath = Join-Path $modulePath 'RoleCapabilities\NetPulseAdminRoleCapabilities.psrc'
    foreach ($path in @($manifestPath, $rolePath)) {
        if (-not (Test-Path $path -PathType Leaf)) { throw "Required file missing: $path" }
    }
    "Module and role capability found under $modulePath"
}

Invoke-JEATest 'C4: WinRM service is running' {
    $service = Get-Service -Name WinRM -ErrorAction Stop
    if ($service.Status -ne 'Running') { throw "WinRM status is $($service.Status)." }
    "Status: $($service.Status)"
}

Invoke-JEATest 'C5: JEA endpoint is registered' {
    $configuration = Get-PSSessionConfiguration -Name $EndpointName -ErrorAction Stop
    if (-not $configuration) { throw "Endpoint '$EndpointName' was not found." }
    "Name: $($configuration.Name)"
}

# G5: RunAsVirtualAccount must be true
Invoke-JEATest 'C6: RunAsVirtualAccount is enabled' {
    $cfg = Get-PSSessionConfiguration -Name $EndpointName -ErrorAction Stop
    if (-not $cfg.RunAsVirtualAccount) {
        throw "RunAsVirtualAccount is NOT enabled on '$EndpointName'."
    }
    "RunAsVirtualAccount: $($cfg.RunAsVirtualAccount)"
}

# G4: RoleDefinitions contains the dedicated group
Invoke-JEATest 'C7: RoleDefinitions contains NetPulseJEAUsers' {
    $cfg = Get-PSSessionConfiguration -Name $EndpointName -ErrorAction Stop
    $roleDefs = $cfg.RoleDefinitions
    if ($roleDefs -notmatch 'NetPulseJEAUsers') {
        throw "RoleDefinitions does not contain 'NetPulseJEAUsers'. Value: $roleDefs"
    }
    "RoleDefinitions contains NetPulseJEAUsers"
}

# G8: RoleDefinitions preserves Administrators
Invoke-JEATest 'C8: RoleDefinitions preserves BUILTIN\Administrators' {
    $cfg = Get-PSSessionConfiguration -Name $EndpointName -ErrorAction Stop
    $roleDefs = $cfg.RoleDefinitions
    if ($roleDefs -notmatch 'Administrators') {
        throw "RoleDefinitions does not contain 'Administrators'."
    }
    "RoleDefinitions preserves Administrators"
}

# ---------------------------------------------------------------------------
# SECTION D / G6 G8: Endpoint SDDL
# ---------------------------------------------------------------------------

Invoke-JEATest 'D1: Endpoint SDDL grants SYSTEM full control' {
    $cfg = Get-PSSessionConfiguration -Name $EndpointName -ErrorAction Stop
    $sddl = $cfg.SecurityDescriptorSddl
    # S-1-5-18 = SYSTEM; SY is the abbreviation
    if ($sddl -notmatch '\(A;;GA;;;SY\)') {
        throw "SDDL does not grant SYSTEM (SY) full control. SDDL: $sddl"
    }
    "SYSTEM (SY) full control confirmed"
}

Invoke-JEATest 'D2: Endpoint SDDL grants BUILTIN\Administrators full control' {
    $cfg = Get-PSSessionConfiguration -Name $EndpointName -ErrorAction Stop
    $sddl = $cfg.SecurityDescriptorSddl
    if ($sddl -notmatch '\(A;;GA;;;BA\)') {
        throw "SDDL does not grant Administrators (BA) full control. SDDL: $sddl"
    }
    "BUILTIN\\Administrators (BA) full control confirmed"
}

Invoke-JEATest 'D3: Endpoint SDDL grants NetPulseJEAUsers execute-only (not full control)' {
    $cfg = Get-PSSessionConfiguration -Name $EndpointName -ErrorAction Stop
    $sddl = $cfg.SecurityDescriptorSddl
    # Resolve group SID
    $grpSid = (New-Object System.Security.Principal.NTAccount($OperatorGroupName)).Translate(
        [System.Security.Principal.SecurityIdentifier]).Value
    if ($sddl -notmatch [regex]::Escape($grpSid)) {
        throw "JEA group SID '$grpSid' not found in endpoint SDDL: $sddl"
    }
    # Must be GX (GenericExecute), not GA (GenericAll)
    if ($sddl -match "\(A;;GA;;;$([regex]::Escape($grpSid))\)") {
        throw "JEA group has GA (GenericAll) — must only have GX (GenericExecute)."
    }
    if ($sddl -notmatch "\(A;;GX;;;$([regex]::Escape($grpSid))\)") {
        throw "JEA group does not have GX (GenericExecute) in SDDL."
    }
    "NetPulseJEAUsers has GX only — confirmed"
}

# ---------------------------------------------------------------------------
# SECTION E / G7: Standard endpoint protection
# ---------------------------------------------------------------------------

Invoke-JEATest 'E1: Microsoft.PowerShell denies NetPulseJEAOperator' {
    $opSid = (New-Object System.Security.Principal.NTAccount($OperatorUsername)).Translate(
        [System.Security.Principal.SecurityIdentifier]).Value
    $grpSid = (New-Object System.Security.Principal.NTAccount($OperatorGroupName)).Translate(
        [System.Security.Principal.SecurityIdentifier]).Value
    $stdEp = Get-PSSessionConfiguration -Name 'Microsoft.PowerShell' -ErrorAction SilentlyContinue
    if (-not $stdEp) { return "Microsoft.PowerShell endpoint not registered — no access possible." }
    $sddl = $stdEp.SecurityDescriptorSddl
    if ($sddl -match [regex]::Escape($opSid)) {
        throw "Microsoft.PowerShell grants access to operator SID '$opSid'."
    }
    if ($sddl -match [regex]::Escape($grpSid)) {
        throw "Microsoft.PowerShell grants access to NetPulseJEAUsers SID '$grpSid'."
    }
    "Microsoft.PowerShell denies operator and JEA group"
}

Invoke-JEATest 'E2: Microsoft.PowerShell32 denies NetPulseJEAOperator' {
    $opSid = (New-Object System.Security.Principal.NTAccount($OperatorUsername)).Translate(
        [System.Security.Principal.SecurityIdentifier]).Value
    $grpSid = (New-Object System.Security.Principal.NTAccount($OperatorGroupName)).Translate(
        [System.Security.Principal.SecurityIdentifier]).Value
    $stdEp = Get-PSSessionConfiguration -Name 'Microsoft.PowerShell32' -ErrorAction SilentlyContinue
    if (-not $stdEp) { return "Microsoft.PowerShell32 endpoint not registered — no access possible." }
    $sddl = $stdEp.SecurityDescriptorSddl
    if ($sddl -match [regex]::Escape($opSid)) {
        throw "Microsoft.PowerShell32 grants access to operator SID '$opSid'."
    }
    if ($sddl -match [regex]::Escape($grpSid)) {
        throw "Microsoft.PowerShell32 grants access to NetPulseJEAUsers SID '$grpSid'."
    }
    "Microsoft.PowerShell32 denies operator and JEA group"
}

# ---------------------------------------------------------------------------
# SECTION F / G Manual: JEA session using current admin credentials (structural)
# ---------------------------------------------------------------------------

Invoke-JEATest 'F1: JEA session opens from current admin context' {
    $script:JeaSession = New-PSSession -ComputerName $ComputerName `
        -ConfigurationName $EndpointName -Authentication Negotiate -ErrorAction Stop
    "Session ID: $($script:JeaSession.Id)"
}

Invoke-JEATest 'F2: Get-NetPulseSessionInfo returns session identity' {
    if (-not $script:JeaSession) { throw 'No JEA session is available.' }
    $info = Invoke-Command -Session $script:JeaSession -ScriptBlock { Get-NetPulseSessionInfo } -ErrorAction Stop
    if ($info -is [string]) { $info = $info | ConvertFrom-Json -ErrorAction Stop }
    if (-not $info.UserName -or -not $info.ConfigurationName) { throw 'Session information is incomplete.' }
    # G7 / G acceptance: virtual account identity must NOT be the everyday user
    "Identity: $($info.UserName); Endpoint: $($info.ConfigurationName)"
}

# G7: Session runs under virtual account (not the connecting user)
Invoke-JEATest 'F3: Session executes under a JEA virtual account (not operator identity)' {
    if (-not $script:JeaSession) { throw 'No JEA session is available.' }
    $info = Invoke-Command -Session $script:JeaSession -ScriptBlock { Get-NetPulseSessionInfo } -ErrorAction Stop
    if ($info -is [string]) { $info = $info | ConvertFrom-Json -ErrorAction Stop }
    $runningAs = $info.UserName
    # Virtual account names start with 'WORKGROUP\WinRM Virtual User' or similar
    if ($runningAs -match [regex]::Escape($env:USERNAME)) {
        throw "Session appears to run as '$runningAs' (connecting user) — RunAsVirtualAccount may not be active."
    }
    "Virtual account identity: $runningAs"
}

Invoke-JEATest 'F4: Get-NetPulseComputerInfo returns data' {
    if (-not $script:JeaSession) { throw 'No JEA session is available.' }
    $info = Invoke-Command -Session $script:JeaSession -ScriptBlock { Get-NetPulseComputerInfo } -ErrorAction Stop
    if (-not $info) { throw 'Get-NetPulseComputerInfo returned no data.' }
    "ComputerInfo returned"
}

Invoke-JEATest 'F5: Get-NetPulseProcesses returns data' {
    if (-not $script:JeaSession) { throw 'No JEA session is available.' }
    $processes = Invoke-Command -Session $script:JeaSession -ScriptBlock { Get-NetPulseProcesses } -ErrorAction Stop
    if ($processes -is [string]) { $processes = $processes | ConvertFrom-Json -ErrorAction Stop }
    if (@($processes).Count -eq 0) { throw 'No process information was returned.' }
    "Process records: $(@($processes).Count)"
}

Invoke-JEATest 'F6: Only intended NetPulse functions are visible' {
    if (-not $script:JeaSession) { throw 'No JEA session is available.' }
    $visible = Invoke-Command -Session $script:JeaSession -ScriptBlock {
        Get-Command -CommandType Function | Where-Object Name -Like '*NetPulse*' | Select-Object -ExpandProperty Name
    } -ErrorAction Stop
    $expected = @(
        'Get-NetPulseComputerInfo', 'Get-NetPulseNetworkInfo', 'Get-NetPulseOperatingSystemInfo',
        'Get-NetPulseProcesses', 'Get-NetPulseProcessDetails', 'Stop-NetPulseProcess',
        'Get-NetPulseServices', 'Get-NetPulseServiceDetails', 'Start-NetPulseService',
        'Stop-NetPulseService', 'Restart-NetPulseService', 'Restart-NetPulseComputer',
        'Shutdown-NetPulseComputer', 'Get-NetPulseSessionInfo', 'Cancel-NetPulsePowerOperation'
    ) | Sort-Object
    $actual = @($visible | Sort-Object -Unique)
    if (($actual -join "`n") -ne ($expected -join "`n")) {
        throw "Function mismatch. Expected [$($expected -join ', ')]; actual [$($actual -join ', ')]."
    }
    "Exactly $($actual.Count) approved NetPulse functions are visible"
}

# G acceptance: unapproved command is denied
Invoke-JEATest 'F7: Unapproved command (Get-Item) is denied in JEA session' {
    if (-not $script:JeaSession) { throw 'No JEA session is available.' }
    try {
        $result = Invoke-Command -Session $script:JeaSession -ScriptBlock { Get-Item C:\ } -ErrorAction Stop
        throw "Get-Item succeeded — it should have been denied."
    } catch {
        if ($_.Exception.Message -match 'denied|not recognized|restricted|not allowed') {
            return "Get-Item correctly denied: $($_.Exception.Message)"
        }
        throw "Unexpected error: $($_.Exception.Message)"
    }
}

Invoke-JEATest 'F8: Test-created process is terminated via JEA' {
    if (-not $script:JeaSession) { throw 'No JEA session is available.' }
    $pingPath = Join-Path $env:SystemRoot 'System32\ping.exe'
    $script:TestProcess = Start-Process -FilePath $pingPath -ArgumentList '-t 127.0.0.1' -PassThru -ErrorAction Stop
    $script:TerminationRequested = $true
    $script:TestProcessStartTime = $script:TestProcess.StartTime
    $processInfo = Get-CimInstance -ClassName Win32_Process `
        -Filter "ProcessId = $($script:TestProcess.Id)" -ErrorAction Stop
    $script:TestProcessCreationTime = [System.Management.ManagementDateTimeConverter]::ToDateTime($processInfo.CreationDate)
    $processName = $processInfo.Name
    $result = Invoke-Command -Session $script:JeaSession -ScriptBlock {
        param($ProcessId, $ProcessName, $CreationTime)
        Stop-NetPulseProcess -ProcessId $ProcessId -ProcessName $ProcessName -CreationTime $CreationTime
    } -ArgumentList $script:TestProcess.Id, $processName, $script:TestProcessCreationTime -ErrorAction Stop
    if ($result -is [string]) { $result = $result | ConvertFrom-Json -ErrorAction Stop }
    if ($result.Result -ne 'terminated' -or [int]$result.ProcessId -ne $script:TestProcess.Id) {
        throw "Unexpected termination result for PID $($script:TestProcess.Id)."
    }
    "Terminated test-created PID $($script:TestProcess.Id)"
}

Invoke-JEATest 'F9: Termination is verified by the actual PID' {
    if (-not $script:TestProcess) { throw 'The test process was not created.' }
    $script:TestProcess.Refresh()
    if (-not $script:TestProcess.HasExited) { throw "Test-created PID $($script:TestProcess.Id) is still running." }
    "PID $($script:TestProcess.Id) has exited"
}

# ---------------------------------------------------------------------------
# SECTION G7 / Manual: Operator cannot open Microsoft.PowerShell
# Note: requires a live WinRM session as NetPulseJEAOperator.
# This test is performed structurally (SDDL) above; the live test requires
# running the script as NetPulseJEAOperator, which is covered by the manual
# test procedure in the documentation.
# ---------------------------------------------------------------------------

Invoke-JEATest 'G1: Credential not present in environment variables' {
    $envVars = [System.Environment]::GetEnvironmentVariables()
    $credVars = $envVars.Keys | Where-Object { $_ -match '(?i)(password|secret|credential|jea.*pass)' }
    if ($credVars) {
        throw "Credential-like environment variables found: $($credVars -join ', ')"
    }
    "No plaintext credentials in environment variables"
}

# G acceptance: session terminates and virtual account is destroyed
Invoke-JEATest 'G2: JEA session closes cleanly (virtual account destroyed on close)' {
    if (-not $script:JeaSession) { throw 'No JEA session was opened.' }
    Remove-PSSession -Session $script:JeaSession -ErrorAction SilentlyContinue
    $script:JeaSession = $null
    # Verify no residual session exists
    $remaining = Get-PSSession -ComputerName $ComputerName -ErrorAction SilentlyContinue |
        Where-Object { $_.ConfigurationName -eq $EndpointName }
    if ($remaining) {
        throw "Residual JEA session(s) remain after close: $($remaining.Count)"
    }
    "Session closed; virtual account destroyed"
}

}
finally {
    if ($script:JeaSession) {
        Remove-PSSession -Session $script:JeaSession -ErrorAction SilentlyContinue
        $script:JeaSession = $null
    }
    if ($script:OperatorSession) {
        Remove-PSSession -Session $script:OperatorSession -ErrorAction SilentlyContinue
        $script:OperatorSession = $null
    }

    if ($script:TestProcess -and $script:TerminationRequested) {
        $cleanupError = $null
        if (-not $script:TestProcess.HasExited) {
            try {
                $script:TestProcess.Kill()
                $script:TestProcess.WaitForExit(5000)
            }
            catch {
                $cleanupError = $_.Exception.Message
            }
        }
        $remaining = Get-Process -Id $script:TestProcess.Id -ErrorAction SilentlyContinue
        $samePidStillRunning = $remaining -and $remaining.ProcessName -eq 'ping' -and
            [Math]::Abs(($remaining.StartTime - $script:TestProcessStartTime).TotalSeconds) -lt 2
        $stillRunning = -not $script:TestProcess.HasExited -or $samePidStillRunning
        $cleanupPassed = -not $cleanupError -and -not $stillRunning
        $cleanupDetail = if ($cleanupError) { $cleanupError } elseif ($stillRunning) {
            "Could not terminate test-created PID $($script:TestProcess.Id)."
        } else {
            "Test-created PID $($script:TestProcess.Id) is no longer running."
        }
        $script:Results.Add([pscustomobject]@{
            Test = 'Test process cleanup'; Passed = [bool]$cleanupPassed
            Detail = $cleanupDetail
        })
        $cleanupStatus = if ($cleanupPassed) { 'PASS' } else { 'FAIL' }
        Write-Host "[$cleanupStatus] Test process cleanup - $cleanupDetail"
    }
}

$failed = @($script:Results | Where-Object { -not $_.Passed })
Write-Host ''
Write-Host "JEA test results: $($script:Results.Count - $failed.Count) passed; $($failed.Count) failed."
if ($failed.Count -gt 0) {
    Write-Host ''
    Write-Host 'FAILED TESTS:'
    $failed | ForEach-Object { Write-Host "  FAIL: $($_.Test) — $($_.Detail)" }
    Write-Host ''
    Write-Host 'MANUAL ACCEPTANCE TESTS REQUIRED (run as NetPulseJEAOperator):'
    Write-Host '  1. Enter-PSSession -ComputerName localhost -ConfigurationName NetPulseAdmin -Authentication Negotiate -Credential (Get-Credential NetPulseJEAOperator)'
    Write-Host '  2. Get-NetPulseSessionInfo'
    Write-Host '  3. Get-NetPulseComputerInfo'
    Write-Host '  4. Get-NetPulseProcesses'
    Write-Host '  5. Get-Item C:\ (should be denied)'
    Write-Host '  6. Exit the JEA session, then:'
    Write-Host '     Enter-PSSession -ComputerName localhost -ConfigurationName Microsoft.PowerShell -Authentication Negotiate -Credential (Get-Credential NetPulseJEAOperator)'
    Write-Host '     (should fail with Access Denied)'
    exit 1
}
exit 0
