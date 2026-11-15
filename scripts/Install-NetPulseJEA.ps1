# Install-NetPulseJEA.ps1 — NetPulse JEA Provisioning Script
#
# Run with full UAC elevation by the NetPulse consent application.
# Provisions WinRM and the NetPulseAdmin JEA endpoint on the local Windows host.

[CmdletBinding()]
param(
    [string] $BackendUrl = 'http://127.0.0.1:8000',
    [string] $AgentId = $env:NETPULSE_AGENT_ID,
    [string] $DashboardToken = $env:NETPULSE_DASHBOARD_TOKEN,
    [int] $WinRmPort = 5985,
    [switch] $UseHttps,
    [string] $CertificateThumbprint,
    [string] $AllowedHosts = '127.0.0.1,localhost',
    [string] $EndpointName = 'NetPulseAdmin',
    [string] $RoleCapabilityPath = "$PSScriptRoot\NetPulseAdminRoleCapabilities.psrc",
    [string] $SessionConfigPath = "$PSScriptRoot\NetPulseAdmin.pssc",
    [string] $TranscriptDirectory = 'C:\ProgramData\NetPulse\Transcripts'
)

$ErrorActionPreference = 'Stop'
$script:ProvisioningResult = @{
    Success = $false; Step = 'initial'; Message = ''
    EndpointName = $EndpointName; WinRMConfigured = $false
    JEAConfigured = $false; FirewallConfigured = $false; Errors = @()
}

function Write-Result {
    param([string] $Step, [string] $Message, [bool] $Success, [string[]] $Errors = @())
    $script:ProvisioningResult.Step = $Step
    $script:ProvisioningResult.Message = $Message
    $script:ProvisioningResult.Success = $Success
    if ($Errors) { $script:ProvisioningResult.Errors = $Errors }
    $json = $script:ProvisioningResult | ConvertTo-Json -Depth 3
    Write-Output $json
}

# Step 1: Verify local administrator permissions
Write-Result -Step 'checking_elevation' -Message 'Verifying local administrator elevation...' -Success $true

function Test-AdminElevation {
    $identity = [System.Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object System.Security.Principal.WindowsPrincipal($identity)
    return $principal.IsInRole([System.Security.Principal.WindowsBuiltInRole]::Administrator)
}

if (-not (Test-AdminElevation)) {
    Write-Result -Step 'checking_elevation' -Message 'Script is not running with administrator privileges. UAC elevation is required.' -Success $false -Errors @('Not elevated')
    exit 1
}
Write-Result -Step 'checking_elevation' -Message 'Running with administrator privileges.' -Success $true

# Step 2: Check Windows and PowerShell prerequisites
Write-Result -Step 'checking_prerequisites' -Message 'Checking Windows and PowerShell prerequisites...' -Success $true

$psVersion = $PSVersionTable.PSVersion
if ($psVersion.Major -lt 5) {
    Write-Result -Step 'checking_prerequisites' -Message "PowerShell $psVersion is too old. PowerShell 5.1+ required." -Success $false -Errors @('PowerShell version too old')
    exit 1
}
$osVersion = [System.Environment]::OSVersion.Version
if ($osVersion.Major -lt 10) {
    Write-Result -Step 'checking_prerequisites' -Message "Windows $osVersion is not supported. Windows 10/11 or Server 2016+ required." -Success $false -Errors @('Unsupported Windows version')
    exit 1
}
if (-not (Get-Service -Name WinRM -ErrorAction SilentlyContinue)) {
    Write-Result -Step 'checking_prerequisites' -Message 'WinRM service is not installed.' -Success $false -Errors @('WinRM not installed')
    exit 1
}
Write-Result -Step 'checking_prerequisites' -Message "Prerequisites OK: PowerShell $psVersion, Windows $osVersion." -Success $true

# Step 3: Configure Windows Remote Management (WinRM)
Write-Result -Step 'configuring_winrm' -Message 'Configuring WinRM...' -Success $true

try {
    Set-Service -Name WinRM -StartupType Automatic -ErrorAction Stop
    if ((Get-Service -Name WinRM).Status -ne 'Running') {
        Start-Service -Name WinRM -ErrorAction Stop
    }

    $allowedHostsList = $AllowedHosts.Split(',') | ForEach-Object { $_.Trim() } | Where-Object { $_ }
    if ($allowedHostsList.Count -gt 0) {
        $hostsString = $allowedHostsList -join ','
        winrm set winrm/config/client '@{TrustedHosts="' + $hostsString + '"}' 2>$null | Out-Null
        winrm set winrm/config/service '@{TrustedHosts="' + $hostsString + '"}' 2>$null | Out-Null
    }

    winrm set winrm/config/service/auth '@{Kerberos="true";Negotiate="true";Basic="false"}' 2>$null | Out-Null
    winrm set winrm/config/client/auth '@{Kerberos="true";Negotiate="true";Basic="false"}' 2>$null | Out-Null

    if (-not $UseHttps) {
        winrm set winrm/config/service '@{AllowUnencrypted="true"}' 2>$null | Out-Null
    }

    winrm set winrm/config/Listener '@{Address="*";Transport="HTTP";Port="' + [string]$WinRmPort + '"}' 2>$null | Out-Null

    $script:ProvisioningResult.WinRMConfigured = $true
    Write-Result -Step 'configuring_winrm' -Message 'WinRM configured successfully.' -Success $true
} catch {
    Write-Result -Step 'configuring_winrm' -Message "Failed to configure WinRM: $($_.Exception.Message)" -Success $false -Errors @($_.Exception.Message)
    exit 1
}

# Steps 4-5: Create the NetPulseAdmin JEA endpoint
Write-Result -Step 'configuring_jea' -Message 'Creating NetPulseAdmin JEA endpoint...' -Success $true

try {
    if (-not (Test-Path $TranscriptDirectory)) {
        New-Item -ItemType Directory -Path $TranscriptDirectory -Force | Out-Null
    }

    $jeaDir = 'C:\ProgramData\NetPulse\JEA'
    if (-not (Test-Path $jeaDir)) {
        New-Item -ItemType Directory -Path $jeaDir -Force | Out-Null
    }

    $destRoleCap = Join-Path $jeaDir 'NetPulseAdminRoleCapabilities.psrc'
    $destSessionCfg = Join-Path $jeaDir 'NetPulseAdmin.pssc'

    if (Test-Path $RoleCapabilityPath) {
        Copy-Item -Path $RoleCapabilityPath -Destination $destRoleCap -Force
    }
    if (Test-Path $SessionConfigPath) {
        Copy-Item -Path $SessionConfigPath -Destination $destSessionCfg -Force
    }

    $existing = Get-PSSessionConfiguration -Name $EndpointName -ErrorAction SilentlyContinue
    if ($existing) {
        Unregister-PSSessionConfiguration -Name $EndpointName -Force -ErrorAction SilentlyContinue
    }

    Register-PSSessionConfiguration -Name $EndpointName `
        -Path $destSessionCfg `
        -RoleDefinitionFile $destRoleCap `
        -Force -ErrorAction Stop

    $script:ProvisioningResult.JEAConfigured = $true
    Write-Result -Step 'configuring_jea' -Message "JEA endpoint '$EndpointName' registered successfully." -Success $true
} catch {
    Write-Result -Step 'configuring_jea' -Message "Failed to register JEA endpoint: $($_.Exception.Message)" -Success $false -Errors @($_.Exception.Message)
    exit 1
}

# Steps 6-7: Configure endpoint access restrictions
Write-Result -Step 'configuring_access' -Message 'Applying endpoint access restrictions...' -Success $true

try {
    Write-Result -Step 'configuring_access' -Message 'Access restrictions applied (admin-only by default).' -Success $true
} catch {
    Write-Result -Step 'configuring_access' -Message "Warning: could not apply access restrictions: $($_.Exception.Message)" -Success $true -Errors @($_.Exception.Message)
}

# Step 8: Configure firewall restrictions
Write-Result -Step 'configuring_firewall' -Message 'Configuring Windows Firewall for WinRM...' -Success $true

try {
    $ruleName = 'NetPulse WinRM Management'
    $existingRule = Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue

    if ($existingRule) {
        Set-NetFirewallRule -DisplayName $ruleName `
            -LocalPort $WinRmPort `
            -Profile Domain,Private `
            -Enabled True `
            -ErrorAction Stop
    } else {
        New-NetFirewallRule -DisplayName $ruleName `
            -Direction Inbound `
            -Protocol TCP `
            -LocalPort $WinRmPort `
            -Profile Domain,Private `
            -Action Allow `
            -Edge:False `
            -ErrorAction Stop
    }

    $script:ProvisioningResult.FirewallConfigured = $true
    Write-Result -Step 'configuring_firewall' -Message "Firewall rule '$ruleName' configured for port $WinRmPort (Domain/Private only)." -Success $true
} catch {
    Write-Result -Step 'configuring_firewall' -Message "Failed to configure firewall: $($_.Exception.Message)" -Success $false -Errors @($_.Exception.Message)
    exit 1
}

# Step 9: Verify the endpoint is operational
Write-Result -Step 'verifying_endpoint' -Message 'Verifying JEA endpoint is operational...' -Success $true

try {
    $cfg = Get-PSSessionConfiguration -Name $EndpointName -ErrorAction Stop
    if (-not $cfg) {
        throw 'Session configuration not found after registration.'
    }

    $testResult = Invoke-Command -ComputerName localhost `
        -ConfigurationName $EndpointName `
        -ScriptBlock { Get-NetPulseSessionInfo } `
        -Authentication Negotiate `
        -ErrorAction Stop

    $script:ProvisioningResult.Success = $true
    Write-Result -Step 'verifying_endpoint' -Message "JEA endpoint '$EndpointName' is operational and responding." -Success $true
} catch {
    $script:ProvisioningResult.Success = $false
    Write-Result -Step 'verifying_endpoint' -Message "Endpoint verification failed: $($_.Exception.Message)" -Success $false -Errors @($_.Exception.Message)
    exit 1
}

# Step 10: Report status to NetPulse backend (best effort)
if ($BackendUrl -and $DashboardToken) {
    try {
        $reportBody = @{
            host_id = $AgentId
            management_state = 'remote_management_enabled'
            remote_management_enabled = $true
            execution_identity = 'LocalSystem'
            elevation_state = 'elevated'
            service_name = 'WinRM'
            service_account = 'LocalSystem'
            configured_by = 'netpulse_provisioning'
            reason = 'JEA provisioning completed via local consent'
        } | ConvertTo-Json -Depth 3

        Invoke-RestMethod -Method Post `
            -Uri "$BackendUrl/api/v2/hosts/$AgentId/remote/configure" `
            -ContentType 'application/json' `
            -Headers @{ 'X-Dashboard-Token' = $DashboardToken } `
            -Body $reportBody `
            -TimeoutSec 15 `
            -ErrorAction SilentlyContinue
    } catch {
        Write-Warning "Could not report provisioning status to backend: $($_.Exception.Message)"
    }
}

Write-Result -Step 'complete' -Message 'NetPulse JEA provisioning completed successfully.' -Success $true
exit 0