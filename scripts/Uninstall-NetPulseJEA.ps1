
# Uninstall-NetPulseJEA.ps1 — Remove NetPulse JEA Endpoint
#
# Run as Administrator to unregister the NetPulseAdmin JEA endpoint,
# remove the dedicated operator account and group, delete the stored
# credential from Windows Credential Manager, and report Monitoring-Only
# status to the backend.
#
# This script removes ONLY resources created by NetPulse provisioning:
#   - JEA endpoint: NetPulseAdmin
#   - Local group: NetPulseJEAUsers
#   - Local user: NetPulseJEAOperator
#   - Credential Manager entry: NetPulse/JEA/OperatorPassword
#   - Files: C:\ProgramData\NetPulse\JEA\, NetPulseJEA module
#   - Firewall rule: NetPulse WinRM Management
#
# It does NOT:
#   - Remove BUILTIN\Administrators or any other account
#   - Remove any other credential from Credential Manager
#   - Delete C:\ProgramData\NetPulse\Transcripts (evidence preservation)
#   - Modify the WinRM service, listeners, or standard endpoint SDDLs
#     unless they were modified to protect from the operator
#
# Usage (run as Administrator):
#   .\Uninstall-NetPulseJEA.ps1 -BackendUrl http://127.0.0.1:8000 -AgentId <id> -DashboardToken <token>

[CmdletBinding()]
param(
    [string] $BackendUrl = 'http://127.0.0.1:8000',
    [string] $AgentId = $env:NETPULSE_AGENT_ID,
    [string] $DashboardToken = $env:NETPULSE_DASHBOARD_TOKEN,
    [string] $EndpointName = 'NetPulseAdmin',
    [string] $OperatorUsername = 'NetPulseJEAOperator',
    [string] $OperatorGroupName = 'NetPulseJEAUsers'
)

$CRED_TARGET = 'NetPulse/JEA/OperatorPassword'
$ErrorActionPreference = 'Stop'
$script:RemovalResult = @{
    Success = $false; Step = 'initial'; Message = ''
    EndpointName = $EndpointName; Errors = @()
    OperatorUsername = $OperatorUsername
    OperatorGroupName = $OperatorGroupName
}

function Write-Result {
    param([string] $Step, [string] $Message, [bool] $Success, [string[]] $Errors = @())
    $script:RemovalResult.Step = $Step
    $script:RemovalResult.Message = $Message
    $script:RemovalResult.Success = $Success
    if ($Errors) { $script:RemovalResult.Errors = $Errors }
    $json = $script:RemovalResult | ConvertTo-Json -Depth 3
    Write-Output $json
}

# ---------------------------------------------------------------------------
# Verify elevation
# ---------------------------------------------------------------------------
$identity = [System.Security.Principal.WindowsIdentity]::GetCurrent()
$principal = New-Object System.Security.Principal.WindowsPrincipal($identity)
if (-not $principal.IsInRole([System.Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Result -Step 'checking_elevation' -Message 'Administrator privileges required.' -Success $false -Errors @('Not elevated')
    exit 1
}
Write-Result -Step 'checking_elevation' -Message 'Running with administrator privileges.' -Success $true

# ---------------------------------------------------------------------------
# Unregister JEA endpoint
# ---------------------------------------------------------------------------
Write-Result -Step 'unregistering_jea' -Message "Unregistering JEA endpoint '$EndpointName'..." -Success $true
try {
    $existing = Get-PSSessionConfiguration -Name $EndpointName -ErrorAction SilentlyContinue
    if ($existing) {
        Unregister-PSSessionConfiguration -Name $EndpointName -Force -ErrorAction Stop
        Write-Result -Step 'unregistering_jea' -Message "JEA endpoint '$EndpointName' unregistered." -Success $true
    } else {
        Write-Result -Step 'unregistering_jea' -Message "JEA endpoint '$EndpointName' was not registered." -Success $true
    }
} catch {
    Write-Result -Step 'unregistering_jea' -Message "Failed to unregister JEA endpoint: $($_.Exception.Message)" -Success $false -Errors @($_.Exception.Message)
    exit 1
}

# ---------------------------------------------------------------------------
# Remove operator account and group
# Performed in this order: remove member from group, remove user, remove group.
# Never removes accounts other than the dedicated operator account.
# ---------------------------------------------------------------------------
Write-Result -Step 'removing_operator' -Message "Removing dedicated operator '$OperatorUsername' and group '$OperatorGroupName'..." -Success $true
try {
    # Remove operator from group if still a member
    $existingGroup = Get-LocalGroup -Name $OperatorGroupName -ErrorAction SilentlyContinue
    if ($existingGroup) {
        $groupMembers = Get-LocalGroupMember -Group $OperatorGroupName -ErrorAction SilentlyContinue |
            Select-Object -ExpandProperty Name
        $fqUser = "$env:COMPUTERNAME\$OperatorUsername"
        if ($groupMembers -contains $fqUser -or $groupMembers -contains $OperatorUsername) {
            Remove-LocalGroupMember -Group $OperatorGroupName -Member $OperatorUsername -ErrorAction Stop
        }
    }

    # Remove operator account
    $existingUser = Get-LocalUser -Name $OperatorUsername -ErrorAction SilentlyContinue
    if ($existingUser) {
        # Safety: confirm this is the NetPulse account before removal
        if ($existingUser.Description -notmatch 'NetPulse') {
            throw "Local user '$OperatorUsername' exists but its description does not identify it as a NetPulse account. Refusing automatic removal to avoid deleting an unrelated account. Remove it manually if intended."
        }
        Remove-LocalUser -Name $OperatorUsername -ErrorAction Stop
        Write-Verbose "Removed local user '$OperatorUsername'."
    }

    # Remove dedicated group
    if ($existingGroup) {
        # Safety: confirm the group has no non-NetPulse members before removal
        $remainingMembers = Get-LocalGroupMember -Group $OperatorGroupName -ErrorAction SilentlyContinue |
            Select-Object -ExpandProperty Name
        if ($remainingMembers -and $remainingMembers.Count -gt 0) {
            throw "Group '$OperatorGroupName' still has members: $($remainingMembers -join ', '). Remove them first."
        }
        Remove-LocalGroup -Name $OperatorGroupName -ErrorAction Stop
        Write-Verbose "Removed local group '$OperatorGroupName'."
    }

    Write-Result -Step 'removing_operator' `
        -Message "Operator account and group removed (or were not present)." `
        -Success $true
} catch {
    Write-Result -Step 'removing_operator' -Message "Failed to remove operator account/group: $($_.Exception.Message)" -Success $false -Errors @($_.Exception.Message)
    exit 1
}

# ---------------------------------------------------------------------------
# Remove credential from Windows Credential Manager
# Removes ONLY the NetPulse/JEA/OperatorPassword entry.
# ---------------------------------------------------------------------------
Write-Result -Step 'removing_credential' -Message "Removing Windows Credential Manager entry '$CRED_TARGET'..." -Success $true
try {
    $credList = & cmdkey.exe /list:$CRED_TARGET 2>&1
    $credList = @($credList) -join "`n"
    if ($credList -match [regex]::Escape($CRED_TARGET)) {
        $deleteResult = & cmdkey.exe /delete:$CRED_TARGET 2>&1
        $deleteExit = $LASTEXITCODE
        if ($deleteExit -ne 0) {
            throw "cmdkey /delete failed (exit $deleteExit): $(@($deleteResult) -join ' ')"
        }
        Write-Result -Step 'removing_credential' -Message "Credential '$CRED_TARGET' removed from Credential Manager." -Success $true
    } else {
        Write-Result -Step 'removing_credential' -Message "Credential '$CRED_TARGET' was not present in Credential Manager." -Success $true
    }
} catch {
    # Credential removal failure is non-fatal; log and continue
    Write-Warning "Could not remove credential '$CRED_TARGET': $($_.Exception.Message)"
    Write-Result -Step 'removing_credential' -Message "Warning: could not remove credential: $($_.Exception.Message)" -Success $true -Errors @($_.Exception.Message)
}

# ---------------------------------------------------------------------------
# Remove JEA files and module
# ---------------------------------------------------------------------------
try {
    $jeaDir = 'C:\ProgramData\NetPulse\JEA'
    if (Test-Path $jeaDir) {
        Remove-Item -Path $jeaDir -Recurse -Force -ErrorAction Stop
    }

    $moduleDir = Join-Path $env:ProgramFiles 'WindowsPowerShell\Modules\NetPulseJEA'
    if (Test-Path $moduleDir) {
        Remove-Item -Path $moduleDir -Recurse -Force -ErrorAction Stop
    }

    Get-NetFirewallRule -DisplayName 'NetPulse WinRM Management' -ErrorAction SilentlyContinue |
        Remove-NetFirewallRule -ErrorAction Stop

    Write-Result -Step 'cleanup_files' `
        -Message 'JEA configuration, role-capability module, and NetPulse firewall rule removed. WinRM service/listeners and transcripts were retained.' `
        -Success $true
} catch {
    Write-Result -Step 'cleanup_files' -Message "Failed to clean up JEA files or firewall rule: $($_.Exception.Message)" -Success $false -Errors @($_.Exception.Message)
    exit 1
}

# ---------------------------------------------------------------------------
# Report Monitoring Only to backend
# ---------------------------------------------------------------------------
if ($BackendUrl -and $DashboardToken) {
    try {
        $reportBody = @{
            host_id = $AgentId
            management_state = 'monitoring_only'
            remote_management_enabled = $false
            execution_identity = 'unknown'
            elevation_state = 'none'
            service_name = $null
            service_account = $null
            configured_by = 'netpulse_provisioning'
            reason = 'JEA removed by local administrator'
        } | ConvertTo-Json -Depth 3

        Invoke-RestMethod -Method Post `
            -Uri "$BackendUrl/api/v2/hosts/$AgentId/remote/configure" `
            -ContentType 'application/json' `
            -Headers @{ 'X-Dashboard-Token' = $DashboardToken } `
            -Body $reportBody `
            -TimeoutSec 15 `
            -ErrorAction SilentlyContinue
    } catch {
        Write-Warning "Could not report removal status to backend: $($_.Exception.Message)"
    }
}

$script:RemovalResult.Success = $true
Write-Result -Step 'complete' -Message 'NetPulse JEA removed. Endpoint is in Monitoring-Only mode.' -Success $true
exit 0
