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
    [switch] $EnableRemote,
    [string] $RemoteAddress,
    [string] $EndpointName = 'NetPulseAdmin',
    [string] $RoleCapabilityPath = "$PSScriptRoot\NetPulseAdminRoleCapabilities.psrc",
    [string] $SessionConfigPath = "$PSScriptRoot\NetPulseAdmin.pssc",
    [string] $TranscriptDirectory = 'C:\ProgramData\NetPulse\Transcripts'
)

$ErrorActionPreference = 'Stop'
if ($UseHttps -and $WinRmPort -eq 5985) {
    $WinRmPort = 5986
}
$script:ProvisioningResult = @{
    Success = $false; Step = 'initial'; Message = ''
    EndpointName = $EndpointName; WinRMConfigured = $false
    JEAConfigured = $false; FirewallConfigured = $false; Errors = @(); ErrorDetails = @()
}

function Write-Result {
    param(
        [string] $Step,
        [string] $Message,
        [bool] $Success,
        [string[]] $Errors = @(),
        [object[]] $ErrorDetails
    )
    $script:ProvisioningResult.Step = $Step
    $script:ProvisioningResult.Message = $Message
    $script:ProvisioningResult.Success = (
        $Step -eq 'complete' -and $Success -and
        $script:ProvisioningResult.WinRMConfigured -and
        $script:ProvisioningResult.JEAConfigured
    )
    if ($PSBoundParameters.ContainsKey('Errors')) { $script:ProvisioningResult.Errors = @($Errors) }
    if ($PSBoundParameters.ContainsKey('ErrorDetails')) {
        $script:ProvisioningResult.ErrorDetails = @($ErrorDetails)
    }
    $json = $script:ProvisioningResult | ConvertTo-Json -Depth 3
    Write-Output $json
}

function Get-InstallerErrorDetails {
    param(
        [Parameter(Mandatory)] $ErrorRecord,
        [string] $Command
    )

    $innerExceptions = [System.Collections.Generic.List[object]]::new()
    $exception = $ErrorRecord.Exception.InnerException
    while ($exception) {
        $innerExceptions.Add([pscustomobject]@{
            Type = $exception.GetType().FullName
            Message = $exception.Message
            HResult = '0x{0:X8}' -f $exception.HResult
        })
        $exception = $exception.InnerException
    }

    $errorText = @(
        $ErrorRecord.Exception.Message
        $ErrorRecord.ErrorDetails.Message
        $script:NativeWinRmOutput
    ) -join "`n"
    $hresult = '0x{0:X8}' -f $ErrorRecord.Exception.HResult
    $nativeWinRmErrorCode = $null
    if ($errorText -match '(?i)\b(0x[0-9a-f]{8})\b') {
        $nativeWinRmErrorCode = $Matches[1].ToUpperInvariant()
    } elseif ($hresult -match '^0x8033') {
        $nativeWinRmErrorCode = $hresult
    }

    return [pscustomobject]@{
        Command = $Command
        ExceptionType = $ErrorRecord.Exception.GetType().FullName
        ExceptionMessage = $ErrorRecord.Exception.Message
        Exception = $ErrorRecord.Exception.ToString()
        FullyQualifiedErrorId = $ErrorRecord.FullyQualifiedErrorId
        HResult = $hresult
        InnerException = @($innerExceptions)
        NativeWinRMErrorCode = $nativeWinRmErrorCode
        NativeExitCode = $script:NativeWinRmExitCode
        NativeOutput = $script:NativeWinRmOutput
    }
}

function Assert-WinRmPolicyCompatible {
    $constraints = @(
        @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WinRM\Service'; Name = 'AllowUnencryptedTraffic'; Expected = 0 },
        @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WinRM\Service\Auth'; Name = 'Basic'; Expected = 0 },
        @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WinRM\Service\Auth'; Name = 'Kerberos'; Expected = 1 },
        @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WinRM\Service\Auth'; Name = 'Negotiate'; Expected = 1 },
        @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WinRM\Client\Auth'; Name = 'Basic'; Expected = 0 },
        @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WinRM\Client\Auth'; Name = 'Kerberos'; Expected = 1 },
        @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WinRM\Client\Auth'; Name = 'Negotiate'; Expected = 1 }
    )

    foreach ($constraint in $constraints) {
        $script:CurrentCommand = "Test-Path '$($constraint.Path)'"
        if (-not (Test-Path $constraint.Path)) { continue }
        $script:CurrentCommand = "Get-ItemProperty -Path '$($constraint.Path)'"
        $policy = Get-ItemProperty -Path $constraint.Path -ErrorAction Stop
        $setting = $policy.PSObject.Properties[$constraint.Name]
        if ($setting -and [int]$setting.Value -ne $constraint.Expected) {
            throw "Group Policy at '$($constraint.Path)' enforces $($constraint.Name)=$($setting.Value), conflicting with the required value $($constraint.Expected)."
        }
    }
}

function Test-WinRmPortFilter {
    param([object[]] $LocalPorts, [int] $Port)
    foreach ($value in $LocalPorts) {
        $text = [string]$value
        if ($text -eq [string]$Port) { return $true }
        if ($text -match '^(\d+)-(\d+)$' -and $Port -ge [int]$Matches[1] -and $Port -le [int]$Matches[2]) {
            return $true
        }
    }
    return $false
}

function Test-WinRmFirewallRule {
    param([Parameter(Mandatory)] $Rule, [int] $Port)
    $script:CurrentCommand = 'Get-NetFirewallPortFilter (WinRM rule scan)'
    $portFilter = $Rule | Get-NetFirewallPortFilter -ErrorAction Stop
    $ports = @($portFilter.LocalPort)
    if (Test-WinRmPortFilter -LocalPorts $ports -Port $Port) { return $true }

    $namedWinRmRule = "$($Rule.DisplayName) $($Rule.DisplayGroup)" -match 'WinRM|Windows Remote Management'
    if ($namedWinRmRule -and $ports -contains 'Any') { return $true }
    if ($ports -contains 'Any') {
        $script:CurrentCommand = 'Get-NetFirewallServiceFilter (WinRM rule scan)'
        $serviceFilter = $Rule | Get-NetFirewallServiceFilter -ErrorAction Stop
        return $serviceFilter.Service -match 'WinRM'
    }
    return $false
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

$script:CurrentCommand = $null
$script:NativeWinRmExitCode = $null
$script:NativeWinRmOutput = $null

try {
    if ($EnableRemote -and [string]::IsNullOrWhiteSpace($RemoteAddress)) {
        throw 'Remote access requires -RemoteAddress to scope the firewall rule.'
    }
    if ($EnableRemote -and $RemoteAddress -match '(^|,)\s*(Any|\*|LocalSubnet)\s*(,|$)') {
        throw '-RemoteAddress must contain explicit IP addresses or CIDR ranges, not Any, wildcard, or LocalSubnet.'
    }
    if ($UseHttps -and [string]::IsNullOrWhiteSpace($CertificateThumbprint)) {
        throw '-UseHttps requires a local-machine certificate thumbprint.'
    }

    $script:CurrentCommand = "Get-CimInstance Win32_Service -Filter `"Name='WinRM'`""
    $winrmService = Get-CimInstance Win32_Service -Filter "Name='WinRM'" -ErrorAction Stop
    if ($winrmService.StartMode -eq 'Disabled') {
        throw 'WinRM is disabled. The installer will not override a disabled service; have an administrator review the local policy and service configuration.'
    }

    $script:CurrentCommand = 'Assert-WinRmPolicyCompatible'
    Assert-WinRmPolicyCompatible

    $script:CurrentCommand = 'Get-NetFirewallRule -Direction Inbound -Enabled True -Action Allow'
    $enabledWinRmRules = Get-NetFirewallRule -Direction Inbound -Enabled True -Action Allow -ErrorAction Stop |
        Where-Object { Test-WinRmFirewallRule -Rule $_ -Port $WinRmPort }
    $enabledWinRmRules = @($enabledWinRmRules | Where-Object { $_.DisplayName -ne 'NetPulse WinRM Management' })
    if ($EnableRemote) {
        $blockingRules = $enabledWinRmRules | Where-Object { $_.Profile -contains 'Public' -or $_.Profile -contains 'Any' }
    } else {
        $blockingRules = $enabledWinRmRules
    }
    if ($blockingRules) {
        $names = ($blockingRules | Select-Object -ExpandProperty DisplayName) -join ', '
        throw "Enabled inbound WinRM firewall rules exist ($names); restrict or disable them before provisioning."
    }

    $script:CurrentCommand = 'Set-Service -Name WinRM -StartupType Automatic'
    Set-Service -Name WinRM -StartupType Automatic -ErrorAction Stop
    $script:CurrentCommand = 'Get-Service -Name WinRM'
    if ((Get-Service -Name WinRM -ErrorAction Stop).Status -ne 'Running') {
        $script:CurrentCommand = 'Start-Service -Name WinRM'
        Start-Service -Name WinRM -ErrorAction Stop
    }

    $script:CurrentCommand = 'Get-Item WSMan:\localhost\Service'
    $null = Get-Item WSMan:\localhost\Service -ErrorAction Stop
    $transport = if ($UseHttps) { 'HTTPS' } else { 'HTTP' }
    $script:CurrentCommand = 'Get-WSManInstance -ResourceURI winrm/config/Listener -Enumerate'
    $allListeners = @(Get-WSManInstance -ResourceURI winrm/config/Listener -Enumerate -ErrorAction Stop)
    if (-not $EnableRemote) {
        $nonLoopbackListeners = @($allListeners | Where-Object {
            $_.Address -notin @('IP:127.0.0.1', 'IP:::1')
        })
        if ($nonLoopbackListeners) {
            $addresses = ($nonLoopbackListeners | ForEach-Object { "$($_.Address)/$($_.Transport):$($_.Port)" }) -join ', '
            throw "Existing non-loopback WinRM listener(s) found ($addresses); refusing to alter unrelated listeners or continue with broad exposure."
        }
    }

    $targetListener = @($allListeners | Where-Object {
        $_.Transport -eq $transport -and [int]$_.Port -eq $WinRmPort
    })
    if ($targetListener.Count -gt 0) {
        $script:CurrentCommand = "Test-WSMan -ComputerName localhost -Port $WinRmPort -UseSSL:$UseHttps"
        $null = Test-WSMan -ComputerName localhost -Port $WinRmPort -UseSSL:$UseHttps -ErrorAction Stop
    }

    $verificationHost = 'localhost'
    if ($EnableRemote) {
        if ($UseHttps) {
            $certificate = Get-ChildItem "Cert:\LocalMachine\My\$CertificateThumbprint" -ErrorAction Stop
            if (-not $certificate.HasPrivateKey -or $certificate.NotAfter -le (Get-Date) -or
                $certificate.EnhancedKeyUsageList.ObjectId.Value -notcontains '1.3.6.1.5.5.7.3.1') {
                throw 'The HTTPS certificate must be valid, have a private key, and include Server Authentication.'
            }
            $verificationHost = $certificate.GetNameInfo([System.Security.Cryptography.X509Certificates.X509NameType]::DnsName, $false)
            $listenerAddress = '*'
            $listenerArgs = "Address=`"$listenerAddress`"+Transport=`"$transport`""
            $listenerValue = "Hostname=`"$verificationHost`";CertificateThumbprint=`"$CertificateThumbprint`";Port=`"$WinRmPort`""
        } else {
            $computer = Get-CimInstance Win32_ComputerSystem -ErrorAction Stop
            if (-not $computer.PartOfDomain) {
                throw 'Remote HTTP access is allowed only for a domain-joined host using Kerberos.'
            }
            $listenerArgs = "Address=`"*`"+Transport=`"$transport`""
            $listenerValue = "Port=`"$WinRmPort`""
        }
    } else {
        $listenerArgs = "Address=`"IP:127.0.0.1`"+Transport=`"$transport`""
        if ($UseHttps) {
            $certificate = Get-ChildItem "Cert:\LocalMachine\My\$CertificateThumbprint" -ErrorAction Stop
            if (-not $certificate.HasPrivateKey -or $certificate.NotAfter -le (Get-Date) -or
                $certificate.EnhancedKeyUsageList.ObjectId.Value -notcontains '1.3.6.1.5.5.7.3.1') {
                throw 'The HTTPS certificate must be valid, have a private key, and include Server Authentication.'
            }
            $certificateName = $certificate.GetNameInfo([System.Security.Cryptography.X509Certificates.X509NameType]::DnsName, $false)
            if ($certificateName -ne 'localhost') {
                throw 'Loopback HTTPS requires a trusted server certificate whose DNS name is localhost.'
            }
            $listenerValue = "Hostname=`"localhost`";CertificateThumbprint=`"$CertificateThumbprint`";Port=`"$WinRmPort`""
        } else {
            $listenerValue = "Port=`"$WinRmPort`""
        }
    }

    $desiredAddress = if ($EnableRemote) { '*' } else { 'IP:127.0.0.1' }
    $listener = @($allListeners | Where-Object {
        $_.Transport -eq $transport -and [int]$_.Port -eq $WinRmPort -and
        ($EnableRemote -or $_.Address -eq $desiredAddress)
    })
    if ($listener) {
        $nonLoopbackListener = $listener | Where-Object { $_.Address -ne $desiredAddress }
        if (-not $EnableRemote -and $nonLoopbackListener) {
            throw 'An existing non-loopback WinRM listener is present; refusing to leave broad exposure enabled.'
        }
    }

    $settings = @(
        @{ Path = 'WSMan:\localhost\Service\Auth\Kerberos'; Value = $true },
        @{ Path = 'WSMan:\localhost\Service\Auth\Negotiate'; Value = $true },
        @{ Path = 'WSMan:\localhost\Service\Auth\Basic'; Value = $false },
        @{ Path = 'WSMan:\localhost\Client\Auth\Kerberos'; Value = $true },
        @{ Path = 'WSMan:\localhost\Client\Auth\Negotiate'; Value = $true },
        @{ Path = 'WSMan:\localhost\Client\Auth\Basic'; Value = $false },
        @{ Path = 'WSMan:\localhost\Service\AllowUnencrypted'; Value = $false }
    )
    foreach ($setting in $settings) {
        $script:CurrentCommand = "Get-Item -Path '$($setting.Path)'"
        $currentSetting = Get-Item -Path $setting.Path -ErrorAction Stop
        if ([string]$currentSetting.Value -ne [string]$setting.Value) {
            $script:CurrentCommand = "Set-Item -Path '$($setting.Path)' -Value $($setting.Value)"
            Set-Item -Path $setting.Path -Value $setting.Value -ErrorAction Stop | Out-Null
        }
    }

    # Post-configuration verification: confirm all effective settings match desired values
    $script:CurrentCommand = 'Verify WinRM effective settings via WSMan provider'
    foreach ($setting in $settings) {
        $script:CurrentCommand = "Get-Item -Path '$($setting.Path)'"
        $verified = Get-Item -Path $setting.Path -ErrorAction Stop
        if ([string]$verified.Value -ne [string]$setting.Value) {
            throw "WinRM setting '$($setting.Path)' verification failed: expected $($setting.Value), found $($verified.Value)."
        }
    }

    if (-not $listener) {
        $script:CurrentCommand = 'winrm create "winrm/config/Listener?' + $listenerArgs + '" "@{' + $listenerValue + '}"'
        $createResult = & winrm create "winrm/config/Listener?$listenerArgs" "@{$listenerValue}" 2>&1
        $script:NativeWinRmOutput = @($createResult) -join "`n"
        $script:NativeWinRmExitCode = $LASTEXITCODE
        if ($LASTEXITCODE -ne 0) {
            $nativeCode = $null
            if ($script:NativeWinRmOutput -match '(?i)\b(0x[0-9a-f]{8})\b') {
                $nativeCode = $Matches[1]
            }
            throw "Could not create the $transport WinRM listener (native exit code $LASTEXITCODE; WinRM code $nativeCode): $script:NativeWinRmOutput"
        }
    }

    $script:ProvisioningResult.WinRMConfigured = $true
    Write-Result -Step 'configuring_winrm' -Message "WinRM configured: $transport/$WinRmPort, loopback-only unless remote access was explicitly enabled; AllowUnencrypted=false, Basic=false, Negotiate/Kerberos=true." -Success $true
} catch {
    $failure = Get-InstallerErrorDetails -ErrorRecord $_ -Command $script:CurrentCommand
    $failureMessage = "Command '$($failure.Command)' failed: $($failure.ExceptionMessage)"
    Write-Result -Step 'configuring_winrm' -Message "Failed to configure WinRM: $failureMessage" `
        -Success $false -Errors @($failureMessage) -ErrorDetails @($failure)
    exit 1
}

# Steps 4-5: Create the NetPulseAdmin JEA endpoint
Write-Result -Step 'configuring_jea' -Message 'Creating NetPulseAdmin JEA endpoint...' -Success $true

try {
    if (-not (Test-Path $RoleCapabilityPath -PathType Leaf)) {
        throw "Role capability file not found: $RoleCapabilityPath"
    }
    if (-not (Test-Path $SessionConfigPath -PathType Leaf)) {
        throw "Session configuration file not found: $SessionConfigPath"
    }
    if (-not (Test-PSSessionConfigurationFile -Path $SessionConfigPath)) {
        throw "Session configuration validation failed: $SessionConfigPath"
    }

    if (-not (Test-Path $TranscriptDirectory)) {
        New-Item -ItemType Directory -Path $TranscriptDirectory -Force | Out-Null
    }

    $jeaDir = 'C:\ProgramData\NetPulse\JEA'
    if (-not (Test-Path $jeaDir)) {
        New-Item -ItemType Directory -Path $jeaDir -Force | Out-Null
    }

    $destSessionCfg = Join-Path $jeaDir 'NetPulseAdmin.pssc'
    $moduleDir = Join-Path $env:ProgramFiles 'WindowsPowerShell\Modules\NetPulseJEA'
    $roleCapabilitiesDir = Join-Path $moduleDir 'RoleCapabilities'
    $moduleManifestPath = Join-Path $moduleDir 'NetPulseJEA.psd1'
    $moduleRootPath = Join-Path $moduleDir 'NetPulseJEA.psm1'
    if (-not (Test-Path $roleCapabilitiesDir)) {
        New-Item -ItemType Directory -Path $roleCapabilitiesDir -Force | Out-Null
    }

    $destRoleCap = Join-Path $roleCapabilitiesDir 'NetPulseAdminRoleCapabilities.psrc'
    Copy-Item -Path $RoleCapabilityPath -Destination $destRoleCap -Force
    Copy-Item -Path $SessionConfigPath -Destination $destSessionCfg -Force
    Set-Content -Path $moduleRootPath -Value '' -Encoding Ascii -Force
    if (Test-Path $moduleManifestPath) {
        Remove-Item -Path $moduleManifestPath -Force -ErrorAction Stop
    }
    New-ModuleManifest -Path $moduleManifestPath `
        -RootModule 'NetPulseJEA.psm1' -ModuleVersion '1.0.0' `
        -Guid 'b2c3d4e5-f6a7-8901-bcde-f23456789012' `
        -Author 'NetPulse' -Description 'NetPulse JEA role capabilities' `
        -PowerShellVersion '5.1' `
        -FunctionsToExport @() -CmdletsToExport @() -AliasesToExport @() -ErrorAction Stop

    foreach ($path in @($jeaDir, $TranscriptDirectory)) {
        & icacls.exe $path /reset | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "Could not reset ACLs on $path." }
        & icacls.exe $path /inheritance:r /grant:r '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "Could not restrict ACLs on $path." }
    }
    & icacls.exe $moduleDir /reset | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "Could not reset ACLs on $moduleDir." }
    & icacls.exe $moduleDir /inheritance:r /grant:r '*S-1-5-18:(OI)(CI)RX' '*S-1-5-32-544:(OI)(CI)F' | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "Could not restrict ACLs on $moduleDir." }
    & icacls.exe $destSessionCfg /reset | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Could not reset session configuration ACL.' }
    & icacls.exe $destSessionCfg /inheritance:r /grant:r '*S-1-5-18:R' '*S-1-5-32-544:F' | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Could not restrict session configuration ACL.' }
    & icacls.exe $destRoleCap /reset | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Could not reset role capability ACL.' }
    & icacls.exe $destRoleCap /inheritance:r /grant:r '*S-1-5-18:R' '*S-1-5-32-544:F' | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Could not restrict role capability ACL.' }
    foreach ($path in @($moduleManifestPath, $moduleRootPath)) {
        & icacls.exe $path /reset | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "Could not reset module file ACL: $path." }
        & icacls.exe $path /inheritance:r /grant:r '*S-1-5-18:R' '*S-1-5-32-544:F' | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "Could not restrict module file ACL: $path." }
    }
    if (-not (Test-PSSessionConfigurationFile -Path $destSessionCfg)) {
        throw 'Installed session configuration validation failed.'
    }

    $existing = Get-PSSessionConfiguration -Name $EndpointName -ErrorAction SilentlyContinue
    if ($existing) {
        Unregister-PSSessionConfiguration -Name $EndpointName -Force -ErrorAction SilentlyContinue
    }

    $script:CurrentCommand = "Register-PSSessionConfiguration -Name '$EndpointName' -Path '$destSessionCfg' -Force"
    Register-PSSessionConfiguration -Name $EndpointName `
        -Path $destSessionCfg `
        -ShowSecurityDescriptorUI:$false `
        -Force -ErrorAction Stop
    $script:CurrentCommand = "Set-PSSessionConfiguration -Name '$EndpointName' -SecurityDescriptorSddl <admin-only>"
    Set-PSSessionConfiguration -Name $EndpointName `
        -SecurityDescriptorSddl 'O:BAG:BAD:P(A;;GA;;;SY)(A;;GA;;;BA)' -Force -ErrorAction Stop

    $script:ProvisioningResult.JEAConfigured = $true
    Write-Result -Step 'configuring_jea' -Message "JEA endpoint '$EndpointName' registered successfully." -Success $true
} catch {
    $failure = Get-InstallerErrorDetails -ErrorRecord $_ -Command $script:CurrentCommand
    $failureMessage = "Command '$($failure.Command)' failed: $($failure.ExceptionMessage)"
    Write-Result -Step 'configuring_jea' -Message "Failed to register JEA endpoint: $failureMessage" `
        -Success $false -Errors @($failureMessage) -ErrorDetails @($failure)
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
    $script:CurrentCommand = 'Get-NetFirewallRule -Direction Inbound -Enabled True -Action Allow (Public-profile scan)'
    $publicWinRmRules = Get-NetFirewallRule -Direction Inbound -Enabled True -Action Allow -ErrorAction Stop |
        Where-Object { $_.Profile -contains 'Public' -or $_.Profile -contains 'Any' } |
        Where-Object {
            $script:CurrentCommand = 'Get-NetFirewallPortFilter (Public-profile WinRM scan)'
            $portFilter = $_ | Get-NetFirewallPortFilter -ErrorAction Stop
            $ports = @($portFilter.LocalPort)
            $namedWinRmRule = "$($_.DisplayName) $($_.DisplayGroup)" -match 'WinRM|Windows Remote Management'
            if (Test-WinRmPortFilter -LocalPorts $ports -Port $WinRmPort) { return $true }
            if ($namedWinRmRule -and $ports -contains 'Any') { return $true }
            if ($ports -contains 'Any') {
                $script:CurrentCommand = 'Get-NetFirewallServiceFilter (Public-profile WinRM scan)'
                $serviceFilter = $_ | Get-NetFirewallServiceFilter -ErrorAction Stop
                return $serviceFilter.Service -match 'WinRM'
            }
            return $false
        }
    if ($publicWinRmRules) {
        $names = ($publicWinRmRules | Select-Object -ExpandProperty DisplayName) -join ', '
        throw "Enabled Public-profile inbound WinRM firewall rules exist ($names); disable/restrict them before installing."
    }

    if ($EnableRemote) {
        $ruleName = 'NetPulse WinRM Management'
        $script:CurrentCommand = "Remove-NetFirewallRule -DisplayName '$ruleName'"
        Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue |
            Remove-NetFirewallRule -ErrorAction Stop
        $script:CurrentCommand = "New-NetFirewallRule -DisplayName '$ruleName' -RemoteAddress '$RemoteAddress'"
        New-NetFirewallRule -DisplayName $ruleName `
            -Direction Inbound `
            -Protocol TCP `
            -LocalPort $WinRmPort `
            -RemoteAddress $RemoteAddress `
            -Profile Domain,Private `
            -Action Allow `
            -Edge:False `
            -ErrorAction Stop
        $script:ProvisioningResult.FirewallConfigured = $true
        $firewallMessage = "Firewall rule '$ruleName' scoped to $RemoteAddress on Domain/Private profiles."
    } else {
        $script:CurrentCommand = "Remove-NetFirewallRule -DisplayName 'NetPulse WinRM Management'"
        Get-NetFirewallRule -DisplayName 'NetPulse WinRM Management' -ErrorAction SilentlyContinue |
            Remove-NetFirewallRule -ErrorAction Stop
        $script:ProvisioningResult.FirewallConfigured = $false
        $firewallMessage = 'No inbound firewall rule created; localhost-only remoting is used.'
    }

    Write-Result -Step 'configuring_firewall' -Message $firewallMessage -Success $true
} catch {
    $failure = Get-InstallerErrorDetails -ErrorRecord $_ -Command $script:CurrentCommand
    $failureMessage = "Command '$($failure.Command)' failed: $($failure.ExceptionMessage)"
    Write-Result -Step 'configuring_firewall' -Message "Failed to configure firewall: $failureMessage" `
        -Success $false -Errors @($failureMessage) -ErrorDetails @($failure)
    exit 1
}

# Step 9: Verify the endpoint is operational
Write-Result -Step 'verifying_endpoint' -Message 'Verifying JEA endpoint is operational...' -Success $true

try {
    $cfg = Get-PSSessionConfiguration -Name $EndpointName -ErrorAction Stop
    if (-not $cfg) {
        throw 'Session configuration not found after registration.'
    }

    $script:CurrentCommand = "New-PSSession -ComputerName $verificationHost -Port $WinRmPort -UseSSL:$UseHttps -ConfigurationName $EndpointName -Authentication Negotiate"
    $verificationSession = New-PSSession -ComputerName $verificationHost `
        -Port $WinRmPort `
        -UseSSL:$UseHttps `
        -ConfigurationName $EndpointName `
        -Authentication Negotiate `
        -ErrorAction Stop
    try {
        $script:CurrentCommand = 'Invoke-Command -Session $verificationSession -ScriptBlock { Get-NetPulseSessionInfo }'
        $testResult = Invoke-Command -Session $verificationSession `
            -ScriptBlock { Get-NetPulseSessionInfo } -ErrorAction Stop
        if (-not $testResult) { throw 'The localhost JEA session returned no session information.' }
    } finally {
        Remove-PSSession -Session $verificationSession -ErrorAction SilentlyContinue
    }

    $script:ProvisioningResult.Success = $true
    Write-Result -Step 'verifying_endpoint' -Message "JEA endpoint '$EndpointName' is operational and responding." -Success $true
} catch {
    $script:ProvisioningResult.Success = $false
    $failure = Get-InstallerErrorDetails -ErrorRecord $_ -Command $script:CurrentCommand
    $failureMessage = "Command '$($failure.Command)' failed: $($failure.ExceptionMessage)"
    Write-Result -Step 'verifying_endpoint' -Message "Endpoint verification failed: $failureMessage" `
        -Success $false -Errors @($failureMessage) -ErrorDetails @($failure)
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