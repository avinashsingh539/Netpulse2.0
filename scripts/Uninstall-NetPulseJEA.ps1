# Uninstall-NetPulseJEA.ps1 — Remove NetPulse JEA Endpoint
#
# Run as Administrator to unregister the NetPulseAdmin JEA endpoint,
# remove WinRM listener restrictions, and report Monitoring-Only status.
#
# Usage (run as Administrator):
#   .\Uninstall-NetPulseJEA.ps1 -BackendUrl http://127.0.0.1:8000 -AgentId <agent-id> -DashboardToken <token>

[CmdletBinding()]
param(
    [string] $BackendUrl = 'http://127.0.0.1:8000',
    [string] $AgentId = $env:NETPULSE_AGENT_ID,
    [string] $DashboardToken = $env:NETPULSE_DASHBOARD_TOKEN,
    [string] $EndpointName = 'NetPulseAdmin'
)

$ErrorActionPreference = 'Stop'
$script:RemovalResult = @{
    Success = $false; Step = 'initial'; Message = ''
    EndpointName = $EndpointName; Errors = @()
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

# Verify elevation
$identity = [System.Security.Principal.WindowsIdentity]::GetCurrent()
$principal = New-Object System.Security.Principal.WindowsPrincipal($identity)
if (-not $principal.IsInRole([System.Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Result -Step 'checking_elevation' -Message 'Administrator privileges required.' -Success $false -Errors @('Not elevated')
    exit 1
}
Write-Result -Step 'checking_elevation' -Message 'Running with administrator privileges.' -Success $true

# Unregister JEA endpoint
Write-Result -Step 'unregistering_jea' -Message "Unregistering JEA endpoint '$EndpointName'..." -Success $true
try {
    $existing = Get-PSSessionConfiguration -Name $EndpointName -ErrorAction SilentlyContinue
    if ($existing) {
        Unregister-PSSessionConfiguration -Name $EndpointName -Force -ErrorAction Stop
    }
    Write-Result -Step 'unregistering_jea' -Message "JEA endpoint '$EndpointName' unregistered." -Success $true
} catch {
    Write-Result -Step 'unregistering_jea' -Message "Failed to unregister JEA endpoint: $($_.Exception.Message)" -Success $false -Errors @($_.Exception.Message)
    exit 1
}

# Remove JEA files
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
    Write-Result -Step 'cleanup_files' -Message 'JEA configuration, role-capability module, and NetPulse firewall rule removed. WinRM service/listeners and transcripts were retained.' -Success $true
} catch {
    Write-Result -Step 'cleanup_files' -Message "Failed to clean up JEA files or firewall rule: $($_.Exception.Message)" -Success $false -Errors @($_.Exception.Message)
    exit 1
}

# Report Monitoring Only to backend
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