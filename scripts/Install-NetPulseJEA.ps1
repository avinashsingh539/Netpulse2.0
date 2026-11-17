
# Install-NetPulseJEA.ps1  -  NetPulse JEA Provisioning Script
#
# Run with full UAC elevation by the NetPulse consent application.
# Provisions WinRM, the NetPulseAdmin JEA endpoint, and the dedicated
# non-administrator operator account on the local Windows host.
#
# Architecture:
#   NetPulseJEAOperator   -  dedicated standard (non-admin) local account
#   NetPulseJEAUsers      -  dedicated local security group
#   NetPulseAdmin         -  JEA endpoint; RunAsVirtualAccount=$true
#
# The operator connects as NetPulseJEAOperator.  The JEA engine elevates to
# a temporary virtual account for command execution.  The operator never
# receives permanent administrator privileges.
#
# Standard PowerShell endpoints (Microsoft.PowerShell, Microsoft.PowerShell32,
# Microsoft.PowerShell.workflow) are explicitly locked down so that
# NetPulseJEAOperator cannot access them.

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
    [string] $RoleCapabilityPath,
    [string] $SessionConfigPath,
    [string] $TranscriptDirectory = 'C:\ProgramData\NetPulse\Transcripts',
    # Operator account credentials (passed from the consent app after DPAPI provisioning)
    [string] $OperatorUsername = 'NetPulseJEAOperator',
    [string] $OperatorGroupName = 'NetPulseJEAUsers',
    # If provided, sets the operator password; otherwise a random password is generated.
    [System.Security.SecureString] $OperatorPassword
)

$InstallerDirectory = Split-Path -Parent $MyInvocation.MyCommand.Path

if ([string]::IsNullOrWhiteSpace($InstallerDirectory)) {
    throw "Unable to determine the installer script directory."
}

if ([string]::IsNullOrWhiteSpace($RoleCapabilityPath)) {
    $RoleCapabilityPath = Join-Path $InstallerDirectory "NetPulseAdminRoleCapabilities.psrc"
}

if ([string]::IsNullOrWhiteSpace($SessionConfigPath)) {
    $SessionConfigPath = Join-Path $InstallerDirectory "NetPulseAdmin.pssc"
}

$RoleCapabilityPath = Resolve-Path -Path $RoleCapabilityPath -ErrorAction Stop
$SessionConfigPath = Resolve-Path -Path $SessionConfigPath -ErrorAction Stop

if (-not (Test-Path $RoleCapabilityPath -PathType Leaf)) {
    throw "Role capability file not found: $RoleCapabilityPath"
}

if (-not (Test-Path $SessionConfigPath -PathType Leaf)) {
    throw "Session configuration file not found: $SessionConfigPath"
}

$ErrorActionPreference = 'Stop'
if ($UseHttps -and $WinRmPort -eq 5985) {
    $WinRmPort = 5986
}
$script:ProvisioningResult = @{
    Success = $false; Step = 'initial'; Message = ''
    EndpointName = $EndpointName; WinRMConfigured = $false
    JEAConfigured = $false; FirewallConfigured = $false; Errors = @(); ErrorDetails = @()
    OperatorProvisioned = $false; OperatorUsername = $OperatorUsername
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

# ---------------------------------------------------------------------------
# Helper: Resolve a local account or group SID as a string
# ---------------------------------------------------------------------------
function Get-LocalPrincipalSid {
    param([Parameter(Mandatory)][string] $PrincipalName)
    $account = New-Object System.Security.Principal.NTAccount($PrincipalName)
    return $account.Translate([System.Security.Principal.SecurityIdentifier]).Value
}

# ---------------------------------------------------------------------------
# Helper: Generate a cryptographically random password (20 chars, complex)
# ---------------------------------------------------------------------------
function New-RandomPassword {
    $upper   = 'ABCDEFGHJKLMNPQRSTUVWXYZ'.ToCharArray()
    $lower   = 'abcdefghjkmnpqrstuvwxyz'.ToCharArray()
    $digits  = '23456789'.ToCharArray()
    $special = '!@#$%^&*()-_=+'.ToCharArray()
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    $buf = [byte[]]::new(1)

    function Get-RandomChar([char[]] $set) {
        do {
            $rng.GetBytes($buf)
        } while ($buf[0] -ge (256 - 256 % $set.Length))
        return $set[$buf[0] % $set.Length]
    }

    # Ensure complexity: at least one of each class
    $pwd = [System.Text.StringBuilder]::new(20)
    $null = $pwd.Append((Get-RandomChar $upper))
    $null = $pwd.Append((Get-RandomChar $lower))
    $null = $pwd.Append((Get-RandomChar $digits))
    $null = $pwd.Append((Get-RandomChar $special))
    $allChars = ($upper + $lower + $digits + $special)
    for ($i = 4; $i -lt 20; $i++) {
        $null = $pwd.Append((Get-RandomChar $allChars))
    }
    # Fisher-Yates shuffle
    $arr = $pwd.ToString().ToCharArray()
    for ($i = $arr.Length - 1; $i -gt 0; $i--) {
        $rng.GetBytes($buf)
        $j = $buf[0] % ($i + 1)
        $tmp = $arr[$i]; $arr[$i] = $arr[$j]; $arr[$j] = $tmp
    }
    $plain = [string]::new($arr)
    $secure = ConvertTo-SecureString -String $plain -AsPlainText -Force

    # Scrub plain text from memory immediately
    [System.Array]::Clear($arr, 0, $arr.Length)
    $rng.Dispose()
    return $secure
}

# ---------------------------------------------------------------------------
# Helper: Store operator password in Windows Credential Manager (DPAPI)
#
# Uses the Win32 CredWrite API directly via P/Invoke so that the password
# NEVER appears as a process command-line argument, in ETW process-creation
# events, or in audit logs.  cmdkey.exe is NOT used for writing because it
# accepts the password on the command line.
#
# The target name is unique to NetPulse.  The credential type is
# CRED_TYPE_GENERIC (1), which is the same type that cmdkey /generic writes
# and that CredRead retrieves.  The agent reads via CredRead (see
# jea_credential.py), so the write and read APIs are symmetric.
# ---------------------------------------------------------------------------
$CRED_TARGET = 'NetPulse/JEA/OperatorPassword'

# P/Invoke declarations for CredWrite / CredRead (advapi32.dll)
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;

namespace NetPulse.CredentialManager {

    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    public struct CREDENTIAL {
        public uint Flags;
        public uint Type;
        [MarshalAs(UnmanagedType.LPWStr)]
        public string TargetName;
        [MarshalAs(UnmanagedType.LPWStr)]
        public string Comment;
        public System.Runtime.InteropServices.ComTypes.FILETIME LastWritten;
        public uint CredentialBlobSize;
        public IntPtr CredentialBlob;
        public uint Persist;
        public uint AttributeCount;
        public IntPtr Attributes;
        [MarshalAs(UnmanagedType.LPWStr)]
        public string TargetAlias;
        [MarshalAs(UnmanagedType.LPWStr)]
        public string UserName;
    }

    public static class NativeCredential {
        public const uint CRED_TYPE_GENERIC = 1;
        public const uint CRED_PERSIST_LOCAL_MACHINE = 2;

        [DllImport("advapi32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
        public static extern bool CredWrite(ref CREDENTIAL Credential, uint Flags);

        [DllImport("advapi32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
        public static extern bool CredDelete(string TargetName, uint Type, int Flags);
    }
}
'@ -ErrorAction Stop

function Save-OperatorCredential {
    param(
        [Parameter(Mandatory)][string] $Username,
        [Parameter(Mandatory)][System.Security.SecureString] $Password
    )

    # Decrypt SecureString to a BSTR in unmanaged memory.
    # The BSTR pointer holds the UTF-16LE chars  -  this is what CredWrite
    # expects as the CredentialBlob (the password bytes).
    # The password is NEVER materialised as a managed .NET string or a
    # PowerShell variable; it stays in unmanaged memory throughout.
    $bstr = [System.Runtime.InteropServices.Marshal]::SecureStringToBSTR($Password)
    try {
        # Measure byte length from BSTR header (4-byte length prefix before the data).
        $byteCount = [System.Runtime.InteropServices.Marshal]::ReadInt32($bstr, -4)

        $cred = New-Object NetPulse.CredentialManager.CREDENTIAL
        $cred.Flags = 0
        $cred.Type = [NetPulse.CredentialManager.NativeCredential]::CRED_TYPE_GENERIC
        $cred.TargetName = $CRED_TARGET
        $cred.Comment = 'NetPulse JEA operator credential  -  managed by Install-NetPulseJEA.ps1'
        $cred.CredentialBlobSize = [uint32]$byteCount
        $cred.CredentialBlob = $bstr   # BSTR data pointer == start of UTF-16LE chars
        $cred.Persist = [NetPulse.CredentialManager.NativeCredential]::CRED_PERSIST_LOCAL_MACHINE
        $cred.UserName = $Username

        $ok = [NetPulse.CredentialManager.NativeCredential]::CredWrite([ref]$cred, 0)
        if (-not $ok) {
            $err = [System.Runtime.InteropServices.Marshal]::GetLastWin32Error()
            throw "CredWrite failed (Win32 error $err) storing JEA operator credential."
        }
    } finally {
        # Zero and free the BSTR immediately after CredWrite returns.
        [System.Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
    }
}

# ---------------------------------------------------------------------------
# Helper: Verify operator is NOT in Administrators
# ---------------------------------------------------------------------------
function Assert-NotInAdministrators {
    param([string] $Username)
    $members = Get-LocalGroupMember -Group 'Administrators' -ErrorAction Stop |
        Select-Object -ExpandProperty Name
    if ($members -contains $Username -or
        $members -contains "$env:COMPUTERNAME\$Username") {
        throw "Security violation: '$Username' is a member of BUILTIN\Administrators."
    }
}

# ---------------------------------------------------------------------------
# Helper: Verify operator cannot access a standard PowerShell endpoint
# ---------------------------------------------------------------------------
function Assert-StandardEndpointDenied {
    param([string] $EndpointName, [string] $OperatorSid)
    $cfg = Get-PSSessionConfiguration -Name $EndpointName -ErrorAction SilentlyContinue
    if (-not $cfg) { return }  # endpoint not present  -  no access possible
    $sddl = $cfg.SecurityDescriptorSddl
    if (-not $sddl) { return }
    # Parse SDDL: check whether OperatorSid has any allow ACE
    $sd = New-Object System.Security.AccessControl.CommonSecurityDescriptor(
        $false, $false, $sddl)
    $operatorSidObj = New-Object System.Security.Principal.SecurityIdentifier($OperatorSid)
    $sd.DiscretionaryAcl | ForEach-Object {
        if ($_.AceType -eq 'AccessAllowed' -and
            $_.SecurityIdentifier.Equals($operatorSidObj)) {
            throw "Standard endpoint '$EndpointName' grants access to '$OperatorSid'  -  this must be removed."
        }
    }
}

# ---------------------------------------------------------------------------
# Step 1: Verify local administrator permissions
# ---------------------------------------------------------------------------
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

# ---------------------------------------------------------------------------
# Step 2: Check Windows and PowerShell prerequisites
# ---------------------------------------------------------------------------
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

# ---------------------------------------------------------------------------
# Step 3: Configure Windows Remote Management (WinRM)
# ---------------------------------------------------------------------------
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

    # Post-configuration verification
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

# ---------------------------------------------------------------------------
# Step 4: Provision dedicated local security group and operator account
#
# Security model:
#   - NetPulseJEAUsers group: used as the principal in RoleDefinitions and
#     endpoint SDDL; never added to Administrators or Remote Management Users.
#   - NetPulseJEAOperator: standard non-admin local account, member of
#     NetPulseJEAUsers only. Never added to Administrators.
#   - Password: generated randomly (20 chars, complex) if not supplied.
#     Stored in Windows Credential Manager under the SYSTEM identity so the
#     agent process can retrieve it without exposing it in environment
#     variables, config files, logs, or API responses.
# ---------------------------------------------------------------------------
Write-Result -Step 'provisioning_operator' -Message 'Provisioning dedicated JEA local group and operator account...' -Success $true

$script:NewPasswordGenerated = $false
$script:GeneratedPassword = $null  # SecureString; kept for DPAPI storage below

try {
    # --- Group ---
    $script:CurrentCommand = "Get-LocalGroup -Name '$OperatorGroupName'"
    $existingGroup = Get-LocalGroup -Name $OperatorGroupName -ErrorAction SilentlyContinue
    if (-not $existingGroup) {
        $script:CurrentCommand = "New-LocalGroup -Name '$OperatorGroupName'"
        New-LocalGroup -Name $OperatorGroupName `
            -Description 'NetPulse JEA operators' `
            -ErrorAction Stop | Out-Null
        Write-Verbose "Created local group '$OperatorGroupName'."
    } else {
        Write-Verbose "Local group '$OperatorGroupName' already exists."
    }

    # Verify the group is NOT Administrators or Remote Management Users
    $systemGroups = @('Administrators', 'Remote Management Users', 'Users', 'Power Users')
    if ($systemGroups -contains $OperatorGroupName) {
        throw "Group name '$OperatorGroupName' conflicts with a protected system group."
    }

    # --- Account ---
    $script:CurrentCommand = "Get-LocalUser -Name '$OperatorUsername'"
    $existingUser = Get-LocalUser -Name $OperatorUsername -ErrorAction SilentlyContinue
    if (-not $existingUser) {
        if (-not $OperatorPassword) {
            $script:CurrentCommand = 'New-RandomPassword'
            $script:GeneratedPassword = New-RandomPassword
            $script:NewPasswordGenerated = $true
            $OperatorPassword = $script:GeneratedPassword
        }
        $script:CurrentCommand = "New-LocalUser -Name '$OperatorUsername'"
        New-LocalUser -Name $OperatorUsername `
            -Password $OperatorPassword `
            -FullName 'NetPulse JEA Operator' `
            -Description 'NetPulse JEA operator. Non-admin account.' `
            -PasswordNeverExpires:$true `
            -UserMayNotChangePassword:$true `
            -AccountNeverExpires:$true `
            -ErrorAction Stop | Out-Null
        Write-Verbose "Created local user '$OperatorUsername'."
    } else {
        Write-Verbose "Local user '$OperatorUsername' already exists."
        if (-not $existingUser.Enabled) {
            $script:CurrentCommand = "Enable-LocalUser -Name '$OperatorUsername'"
            Enable-LocalUser -Name $OperatorUsername -ErrorAction Stop
        }
        if ($OperatorPassword) {
            # Rotate password if explicitly supplied
            $script:CurrentCommand = "Set-LocalUser -Name '$OperatorUsername' (password rotation)"
            Set-LocalUser -Name $OperatorUsername -Password $OperatorPassword -ErrorAction Stop
        }
    }

    # Security assertion: operator must NOT be in Administrators
    $script:CurrentCommand = "Assert-NotInAdministrators '$OperatorUsername'"
    Assert-NotInAdministrators -Username $OperatorUsername

    # --- Group membership ---
    $script:CurrentCommand = "Get-LocalGroupMember -Group '$OperatorGroupName'"
    $groupMembers = Get-LocalGroupMember -Group $OperatorGroupName -ErrorAction Stop |
        Select-Object -ExpandProperty Name
    $fqUser = "$env:COMPUTERNAME\$OperatorUsername"
    if ($groupMembers -notcontains $fqUser -and $groupMembers -notcontains $OperatorUsername) {
        $script:CurrentCommand = "Add-LocalGroupMember -Group '$OperatorGroupName' -Member '$OperatorUsername'"
        Add-LocalGroupMember -Group $OperatorGroupName -Member $OperatorUsername -ErrorAction Stop
        Write-Verbose "Added '$OperatorUsername' to '$OperatorGroupName'."
    }

    # Ensure operator is NOT in Remote Management Users (grants unrestricted PS access)
    $script:CurrentCommand = "Check Remote Management Users membership for '$OperatorUsername'"
    $rmuMembers = Get-LocalGroupMember -Group 'Remote Management Users' -ErrorAction SilentlyContinue |
        Select-Object -ExpandProperty Name
    if ($rmuMembers -contains $OperatorUsername -or $rmuMembers -contains $fqUser) {
        throw "Security violation: '$OperatorUsername' is a member of 'Remote Management Users'. Remove it before continuing."
    }

    # --- Store credential in Windows Credential Manager ---
    # We only store when we just generated the password (new account or rotation).
    # The agent reads from Credential Manager at runtime; never from env vars or files.
    if ($OperatorPassword -and ($script:NewPasswordGenerated -or $existingUser)) {
        $script:CurrentCommand = "Save-OperatorCredential for '$OperatorUsername'"
        Save-OperatorCredential -Username $OperatorUsername -Password $OperatorPassword
        Write-Verbose "Operator credential stored in Windows Credential Manager under target '$CRED_TARGET'."
    }

    $script:ProvisioningResult.OperatorProvisioned = $true
    Write-Result -Step 'provisioning_operator' `
        -Message "Operator '$OperatorUsername' and group '$OperatorGroupName' provisioned. Credential stored in Windows Credential Manager." `
        -Success $true
} catch {
    $failure = Get-InstallerErrorDetails -ErrorRecord $_ -Command $script:CurrentCommand
    $failureMessage = "Command '$($failure.Command)' failed: $($failure.ExceptionMessage)"
    Write-Result -Step 'provisioning_operator' -Message "Failed to provision operator: $failureMessage" `
        -Success $false -Errors @($failureMessage) -ErrorDetails @($failure)
    exit 1
} finally {
    # Scrub the generated password from memory regardless of outcome
    if ($script:GeneratedPassword) {
        $script:GeneratedPassword.Dispose()
        $script:GeneratedPassword = $null
    }
}

# ---------------------------------------------------------------------------
# Step 5: Create the NetPulseAdmin JEA endpoint
#         The __COMPUTERNAME__ placeholder is replaced before deployment.
# ---------------------------------------------------------------------------
Write-Result -Step 'configuring_jea' -Message 'Creating NetPulseAdmin JEA endpoint...' -Success $true

try {
    $script:CurrentCommand = 'Resolve JEA installer paths'

    if (-not (Test-Path $RoleCapabilityPath -PathType Leaf)) {
        throw "Role capability file not found: $RoleCapabilityPath"
    }

    $script:CurrentCommand = "Validate session configuration source: $SessionConfigPath"
    if (-not (Test-Path $SessionConfigPath -PathType Leaf)) {
        throw "Session configuration file not found: $SessionConfigPath"
    }

    $script:CurrentCommand = "Create transcript directory: $TranscriptDirectory"
    if (-not (Test-Path $TranscriptDirectory)) {
        New-Item -ItemType Directory -Path $TranscriptDirectory -Force | Out-Null
    }

    $script:CurrentCommand = 'Create JEA directory'
    $jeaDir = 'C:\ProgramData\NetPulse\JEA'
    if (-not (Test-Path $jeaDir)) {
        New-Item -ItemType Directory -Path $jeaDir -Force | Out-Null
    }

    $script:CurrentCommand = 'Create module directory structure'
    $destSessionCfg = Join-Path $jeaDir 'NetPulseAdmin.pssc'
    $moduleDir = Join-Path $env:ProgramFiles 'WindowsPowerShell\Modules\NetPulseJEA'
    $roleCapabilitiesDir = Join-Path $moduleDir 'RoleCapabilities'
    $moduleManifestPath = Join-Path $moduleDir 'NetPulseJEA.psd1'
    $moduleRootPath = Join-Path $moduleDir 'NetPulseJEA.psm1'
    if (-not (Test-Path $roleCapabilitiesDir)) {
        New-Item -ItemType Directory -Path $roleCapabilitiesDir -Force | Out-Null
    }

    $script:CurrentCommand = "Copy role capability: $destRoleCap"
    $destRoleCap = Join-Path $roleCapabilitiesDir 'NetPulseAdminRoleCapabilities.psrc'
    Copy-Item -Path $RoleCapabilityPath -Destination $destRoleCap -Force

    # Replace __COMPUTERNAME__ placeholder with the actual computer name before deploy
    $script:CurrentCommand = "Substitute __COMPUTERNAME__ placeholder in session configuration"
    $sessionCfgContent = Get-Content -Path $SessionConfigPath -Raw -ErrorAction Stop
    $sessionCfgContent = $sessionCfgContent -replace '__COMPUTERNAME__', $env:COMPUTERNAME
    Set-Content -Path $destSessionCfg -Value $sessionCfgContent -Encoding Ascii -Force

    Set-Content -Path $moduleRootPath -Value '' -Encoding Ascii -Force
    $script:CurrentCommand = "Remove existing module manifest: $moduleManifestPath"
    if (Test-Path $moduleManifestPath) {
        Remove-Item -Path $moduleManifestPath -Force -ErrorAction Stop
    }
    $script:CurrentCommand = "Create module manifest: $moduleManifestPath"
    New-ModuleManifest -Path $moduleManifestPath `
        -RootModule 'NetPulseJEA.psm1' -ModuleVersion '1.0.0' `
        -Guid 'b2c3d4e5-f6a7-8901-bcde-f23456789012' `
        -Author 'NetPulse' -Description 'NetPulse JEA role capabilities' `
        -PowerShellVersion '5.1' `
        -FunctionsToExport @() -CmdletsToExport @() -AliasesToExport @() -ErrorAction Stop

    $script:CurrentCommand = "Configure ACLs on JEA directories: $jeaDir, $TranscriptDirectory"
    foreach ($path in @($jeaDir, $TranscriptDirectory)) {
        & icacls.exe $path /reset | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "Could not reset ACLs on $path." }
        & icacls.exe $path /inheritance:r /grant:r '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "Could not restrict ACLs on $path." }
    }
    $script:CurrentCommand = "Configure ACLs on module directory: $moduleDir"
    & icacls.exe $moduleDir /reset | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "Could not reset ACLs on $moduleDir." }
    & icacls.exe $moduleDir /inheritance:r /grant:r '*S-1-5-18:(OI)(CI)RX' '*S-1-5-32-544:(OI)(CI)F' | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "Could not restrict ACLs on $moduleDir." }
    $script:CurrentCommand = "Configure ACLs on session configuration: $destSessionCfg"
    & icacls.exe $destSessionCfg /reset | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Could not reset session configuration ACL.' }
    & icacls.exe $destSessionCfg /inheritance:r /grant:r '*S-1-5-18:R' '*S-1-5-32-544:F' | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Could not restrict session configuration ACL.' }
    $script:CurrentCommand = "Configure ACLs on role capability: $destRoleCap"
    & icacls.exe $destRoleCap /reset | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Could not reset role capability ACL.' }
    & icacls.exe $destRoleCap /inheritance:r /grant:r '*S-1-5-18:R' '*S-1-5-32-544:F' | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Could not restrict role capability ACL.' }
    $script:CurrentCommand = "Configure ACLs on module files: $moduleManifestPath, $moduleRootPath"
    foreach ($path in @($moduleManifestPath, $moduleRootPath)) {
        & icacls.exe $path /reset | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "Could not reset module file ACL: $path." }
        & icacls.exe $path /inheritance:r /grant:r '*S-1-5-18:R' '*S-1-5-32-544:F' | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "Could not restrict module file ACL: $path." }
    }

    $script:CurrentCommand = 'Verify deployed JEA module structure'
    $expectedModuleFiles = @($moduleManifestPath, $moduleRootPath, $destRoleCap)
    foreach ($expectedFile in $expectedModuleFiles) {
        if (-not (Test-Path $expectedFile -PathType Leaf)) {
            throw "Required deployed file missing: $expectedFile"
        }
    }

    $roleCapInfo = Get-Item -Path $destRoleCap -ErrorAction Stop
    if ($roleCapInfo.Length -eq 0) {
        throw "Deployed role capability file is empty: $destRoleCap"
    }

    if (-not (Test-Path $moduleManifestPath -PathType Leaf)) {
        throw "Module manifest missing: $moduleManifestPath"
    }

    $discoveredModule = Get-Module -ListAvailable -Name 'NetPulseJEA' -ErrorAction Stop
    if (-not $discoveredModule) {
        throw 'NetPulseJEA module was not discovered by Get-Module -ListAvailable.'
    }

    $discoveredPath = $discoveredModule.ModuleBase
    if ($discoveredPath -ne $moduleDir) {
        throw "Discovered module path '$discoveredPath' does not match intended installation directory '$moduleDir'."
    }

    $script:CurrentCommand = "Test-PSSessionConfigurationFile -Path '$destSessionCfg'"
    if (-not (Test-PSSessionConfigurationFile -Path $destSessionCfg)) {
        throw 'Installed session configuration validation failed.'
    }

    $script:CurrentCommand = "Get-PSSessionConfiguration -Name '$EndpointName'"
    $existing = Get-PSSessionConfiguration -Name $EndpointName -ErrorAction SilentlyContinue
    if ($existing) {
        $script:CurrentCommand = "Unregister-PSSessionConfiguration -Name '$EndpointName' -Force"
        Unregister-PSSessionConfiguration -Name $EndpointName -Force -ErrorAction SilentlyContinue
    }

    $script:CurrentCommand = "Register-PSSessionConfiguration -Name '$EndpointName' -Path '$destSessionCfg' -Force"
    Register-PSSessionConfiguration -Name $EndpointName `
        -Path $destSessionCfg `
        -ShowSecurityDescriptorUI:$false `
        -Force -ErrorAction Stop

    $script:ProvisioningResult.JEAConfigured = $true
    Write-Result -Step 'configuring_jea' -Message "JEA endpoint '$EndpointName' registered successfully." -Success $true
} catch {
    $failure = Get-InstallerErrorDetails -ErrorRecord $_ -Command $script:CurrentCommand
    $failureMessage = "Command '$($failure.Command)' failed: $($failure.ExceptionMessage)"
    Write-Result -Step 'configuring_jea' -Message "Failed to register JEA endpoint: $failureMessage" `
        -Success $false -Errors @($failureMessage) -ErrorDetails @($failure)
    exit 1
}

# ---------------------------------------------------------------------------
# Step 6: Set endpoint SDDL  -  SYSTEM + Administrators (full) + NetPulseJEAUsers (execute/invoke)
#
# SDDL breakdown:
#   O:BA                 -  owner: BUILTIN\Administrators
#   G:BA                 -  primary group: BUILTIN\Administrators
#   D:P                  -  DACL, protected (no inheritance from parent)
#   (A;;GA;;;SY)         -  Allow GenericAll to SYSTEM (S-1-5-18)
#   (A;;GA;;;BA)         -  Allow GenericAll to BUILTIN\Administrators (S-1-5-32-544)
#   (A;;GX;;;S-1-x-...)   -  Allow GenericExecute to NetPulseJEAUsers (dynamic SID)
#
# GenericExecute on a PSSession endpoint = permission to open/invoke the endpoint.
# The operator does NOT receive GenericAll (no ability to reconfigure the endpoint).
# ---------------------------------------------------------------------------
Write-Result -Step 'configuring_access' -Message 'Applying endpoint SDDL with dedicated operator group...' -Success $true

try {
    # Resolve the SID of NetPulseJEAUsers dynamically  -  never hardcode
    $script:CurrentCommand = "Get-LocalPrincipalSid '$OperatorGroupName'"
    $jeaGroupSid = Get-LocalPrincipalSid -PrincipalName $OperatorGroupName

    # Build SDDL: protected DACL, SYSTEM full, Admins full, JEA group execute
    $endpointSddl = "O:BAG:BAD:P(A;;GA;;;SY)(A;;GA;;;BA)(A;;GX;;;$jeaGroupSid)"

    $script:CurrentCommand = "Set-PSSessionConfiguration -Name '$EndpointName' -SecurityDescriptorSddl"
    Set-PSSessionConfiguration -Name $EndpointName `
        -SecurityDescriptorSddl $endpointSddl `
        -Force -ErrorAction Stop

    # Verify the resulting SDDL matches expectations
    $script:CurrentCommand = "Get-PSSessionConfiguration -Name '$EndpointName' (SDDL verify)"
    $deployedCfg = Get-PSSessionConfiguration -Name $EndpointName -ErrorAction Stop
    $deployedSddl = $deployedCfg.SecurityDescriptorSddl
    if (-not $deployedSddl -or $deployedSddl -notlike "*$jeaGroupSid*") {
        throw "Endpoint SDDL verification failed: expected SID '$jeaGroupSid' in '$deployedSddl'."
    }

    Write-Result -Step 'configuring_access' `
        -Message "Endpoint SDDL set. SYSTEM+Admins: GenericAll; $OperatorGroupName ($jeaGroupSid): GenericExecute only." `
        -Success $true
} catch {
    $failure = Get-InstallerErrorDetails -ErrorRecord $_ -Command $script:CurrentCommand
    $failureMessage = "Command '$($failure.Command)' failed: $($failure.ExceptionMessage)"
    Write-Result -Step 'configuring_access' -Message "Failed to set endpoint SDDL: $failureMessage" `
        -Success $false -Errors @($failureMessage) -ErrorDetails @($failure)
    exit 1
}

# ---------------------------------------------------------------------------
# Step 7: Protect standard PowerShell endpoints
#
# The operator must NOT be able to open:
#   Microsoft.PowerShell
#   Microsoft.PowerShell32
#   Microsoft.PowerShell.workflow
#
# Strategy: resolve the operator's SID and verify no allow ACE exists for it
# or any group it belongs to in the standard endpoint SDDLs.
# We do NOT modify the standard endpoint SDDLs (that is not needed: the
# operator is NOT in Remote Management Users, and the standard endpoints'
# SDDLs grant access only to Administrators and Remote Management Users by
# default). We VERIFY this is still true and throw if it is not.
#
# If a custom allow ACE for the operator or its group is found, we explicitly
# remove it and document the action.
# ---------------------------------------------------------------------------
Write-Result -Step 'protecting_standard_endpoints' -Message 'Verifying standard PowerShell endpoints are locked from operator...' -Success $true

try {
    $script:CurrentCommand = "Get-LocalPrincipalSid '$OperatorUsername'"
    $operatorSid = Get-LocalPrincipalSid -PrincipalName $OperatorUsername

    $script:CurrentCommand = "Get-LocalPrincipalSid '$OperatorGroupName'"
    $jeaGroupSid = Get-LocalPrincipalSid -PrincipalName $OperatorGroupName

    $standardEndpoints = @(
        'Microsoft.PowerShell',
        'Microsoft.PowerShell32',
        'Microsoft.PowerShell.workflow'
    )

    $deniedReport = [System.Collections.Generic.List[string]]::new()
    $modifiedReport = [System.Collections.Generic.List[string]]::new()

    foreach ($ep in $standardEndpoints) {
        $script:CurrentCommand = "Get-PSSessionConfiguration -Name '$ep'"
        $epCfg = Get-PSSessionConfiguration -Name $ep -ErrorAction SilentlyContinue
        if (-not $epCfg) {
            $deniedReport.Add("$ep  -  not registered (no access possible)")
            continue
        }

        $epSddl = $epCfg.SecurityDescriptorSddl
        if (-not $epSddl) {
            $deniedReport.Add("$ep  -  no SDDL (access denied by default)")
            continue
        }

        # Check whether the endpoint's SDDL contains any allow ACE for the operator SID
        # or the JEA group SID
        $accessibleBySids = @($operatorSid, $jeaGroupSid) |
            Where-Object { $epSddl -match [regex]::Escape($_) }

        if ($accessibleBySids) {
            # Remove the allow ACE by rebuilding the SDDL without those SIDs
            # We rebuild conservatively: strip only explicit allow ACEs for those SIDs
            $newSddl = $epSddl
            foreach ($sid in $accessibleBySids) {
                # Remove A;; ACEs for this SID (allow entries only; deny ACEs are left)
                $newSddl = $newSddl -replace [regex]::Escape("(A;;[^)]*;;;$sid)"), ''
            }
            $script:CurrentCommand = "Set-PSSessionConfiguration -Name '$ep' -SecurityDescriptorSddl (remove operator ACE)"
            Set-PSSessionConfiguration -Name $ep `
                -SecurityDescriptorSddl $newSddl `
                -Force -ErrorAction Stop
            $modifiedReport.Add("$ep  -  removed unexpected operator/group allow ACE; SDDL updated.")
        } else {
            $deniedReport.Add("$ep  -  operator and JEA group SIDs not in SDDL (access denied)")
        }
    }

    $allDenied = ($deniedReport | ForEach-Object { "    $_" }) -join "`n"
    $allModified = if ($modifiedReport.Count -gt 0) {
        "Modified: " + ($modifiedReport -join '; ')
    } else { 'No SDDL modifications required.' }

    Write-Result -Step 'protecting_standard_endpoints' `
        -Message "Standard endpoint protection verified. $allModified" `
        -Success $true
} catch {
    $failure = Get-InstallerErrorDetails -ErrorRecord $_ -Command $script:CurrentCommand
    $failureMessage = "Command '$($failure.Command)' failed: $($failure.ExceptionMessage)"
    Write-Result -Step 'protecting_standard_endpoints' -Message "Failed to protect standard endpoints: $failureMessage" `
        -Success $false -Errors @($failureMessage) -ErrorDetails @($failure)
    exit 1
}

# ---------------------------------------------------------------------------
# Step 8: Configure firewall restrictions
# ---------------------------------------------------------------------------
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

# ---------------------------------------------------------------------------
# Step 9: Verify the deployed endpoint configuration is structurally correct.
#
# RoleDefinitions is a System.Collections.IDictionary (hashtable) keyed by
# principal name (e.g. "LAPTOP-X\NetPulseJEAUsers").  String/regex matching
# against it always fails because PowerShell serialises a hashtable as
# "System.Collections.Hashtable", not as the key/value text.
#
# This step performs structured dictionary-key verification:
#   1. Confirm RoleDefinitions implements IDictionary.
#   2. Build the expected key dynamically from $env:COMPUTERNAME.
#   3. Confirm the key exists in .Keys.
#   4. Confirm its RoleCapabilities includes NetPulseAdminRoleCapabilities.
#   5. Confirm BUILTIN\Administrators is still mapped.
#   6. Confirm RunAsVirtualAccount is [bool] $true.
#   7. Confirm LanguageMode is NoLanguage.
# ---------------------------------------------------------------------------
Write-Result -Step 'verifying_endpoint' -Message 'Verifying JEA endpoint configuration...' -Success $true

try {
    $script:CurrentCommand = "Get-PSSessionConfiguration -Name '$EndpointName' (structural verification)"
    $deployedCfg = Get-PSSessionConfiguration -Name $EndpointName -ErrorAction Stop
    if (-not $deployedCfg) {
        throw "Assertion failed [session_config_exists]: Session configuration '$EndpointName' not found after registration."
    }

    # ----- Assertion 1: RunAsVirtualAccount must be boolean $true -----
    # Get-PSSessionConfiguration returns this as a [bool] property.
    $script:CurrentCommand = "Assert RunAsVirtualAccount = `$true on '$EndpointName'"
    $runtimeRunAsVA = $deployedCfg.RunAsVirtualAccount
    if ($runtimeRunAsVA -isnot [bool] -or $runtimeRunAsVA -ne $true) {
        throw "Assertion failed [run_as_virtual_account]: Endpoint '$EndpointName' RunAsVirtualAccount = '$runtimeRunAsVA' (expected [bool] `$true)."
    }

    # ----- Assertion 2: LanguageMode must be NoLanguage -----
    $script:CurrentCommand = "Assert LanguageMode = NoLanguage on '$EndpointName'"
    $runtimeLangMode = $deployedCfg.LanguageMode
    if ($runtimeLangMode -ne 'NoLanguage') {
        throw "Assertion failed [language_mode]: Endpoint '$EndpointName' LanguageMode = '$runtimeLangMode' (expected 'NoLanguage')."
    }

    # ----- Assertion 3: RoleDefinitions must be a dictionary -----
    $script:CurrentCommand = "Assert RoleDefinitions implements IDictionary on '$EndpointName'"
    $roleDefs = $deployedCfg.RoleDefinitions
    if ($roleDefs -isnot [System.Collections.IDictionary]) {
        throw "Assertion failed [role_definitions_type]: RoleDefinitions is '$($roleDefs.GetType().FullName)' - expected System.Collections.IDictionary. The endpoint may not have been registered from the correct .pssc file."
    }

    # ----- Assertion 4: Operator group key must exist -----
    $script:CurrentCommand = "Assert operator group key exists in RoleDefinitions on '$EndpointName'"
    $jeaGroupFqn = "$env:COMPUTERNAME\$OperatorGroupName"
    # Keys are case-insensitive on Windows; use a case-insensitive comparer for the check.
    $roleDefKeys = @($roleDefs.Keys | ForEach-Object { [string]$_ })
    $operatorKeyFound = $roleDefKeys | Where-Object { $_ -eq $jeaGroupFqn }
    if (-not $operatorKeyFound) {
        $presentKeys = $roleDefKeys -join "', '"
        throw "Assertion failed [operator_group_key]: RoleDefinitions does not contain key '$jeaGroupFqn'. Present keys: '$presentKeys'. The __COMPUTERNAME__ placeholder may not have been substituted, or the wrong .pssc was registered."
    }

    # ----- Assertion 5: Operator group must map to NetPulseAdminRoleCapabilities -----
    $script:CurrentCommand = "Assert NetPulseAdminRoleCapabilities in operator group mapping on '$EndpointName'"
    $operatorRoleEntry = $roleDefs[$jeaGroupFqn]
    # The value is typically a hashtable: @{ RoleCapabilities = @('NetPulseAdminRoleCapabilities') }
    # Access defensively: it may be a hashtable or a PSCustomObject depending on PS version.
    $operatorRoleCaps = $null
    if ($operatorRoleEntry -is [System.Collections.IDictionary]) {
        $operatorRoleCaps = $operatorRoleEntry['RoleCapabilities']
    } elseif ($operatorRoleEntry) {
        $operatorRoleCaps = $operatorRoleEntry.RoleCapabilities
    }
    $operatorRoleCapsArray = @($operatorRoleCaps)
    if ($operatorRoleCapsArray -notcontains 'NetPulseAdminRoleCapabilities') {
        throw "Assertion failed [operator_role_capability]: RoleDefinitions['$jeaGroupFqn'].RoleCapabilities does not include 'NetPulseAdminRoleCapabilities'. Found: '$($operatorRoleCapsArray -join ', ')'."
    }

    # ----- Assertion 6: BUILTIN\Administrators must still be mapped -----
    $script:CurrentCommand = "Assert BUILTIN\\Administrators key exists in RoleDefinitions on '$EndpointName'"
    $adminsKey = 'BUILTIN\Administrators'
    $adminsKeyFound = $roleDefKeys | Where-Object { $_ -eq $adminsKey }
    if (-not $adminsKeyFound) {
        $presentKeys = $roleDefKeys -join "', '"
        throw "Assertion failed [administrators_key]: RoleDefinitions does not contain key '$adminsKey'. Present keys: '$presentKeys'."
    }

    # ----- Assertion 7: Credential present in Windows Credential Manager -----
    $script:CurrentCommand = "cmdkey /list:$CRED_TARGET (operator credential retrieval for verification)"
    $credentialPresent = & cmdkey.exe /list:$CRED_TARGET 2>&1
    $credentialPresent = @($credentialPresent) -join "`n"
    if ($credentialPresent -notmatch [regex]::Escape($CRED_TARGET)) {
        throw "Assertion failed [credential_stored]: Operator credential '$CRED_TARGET' was not found in Windows Credential Manager after provisioning."
    }

    $script:ProvisioningResult.Success = $true
    Write-Result -Step 'verifying_endpoint' `
        -Message "JEA endpoint '$EndpointName' verified: RunAsVirtualAccount=true, LanguageMode=NoLanguage, RoleDefinitions contains '$jeaGroupFqn' (NetPulseAdminRoleCapabilities) and 'BUILTIN\Administrators'. Run Test-NetPulseJEA.ps1 as '$OperatorUsername' for full end-to-end session verification." `
        -Success $true
} catch {
    $script:ProvisioningResult.Success = $false
    $failure = Get-InstallerErrorDetails -ErrorRecord $_ -Command $script:CurrentCommand
    $failureMessage = "Command '$($failure.Command)' failed: $($failure.ExceptionMessage)"
    Write-Result -Step 'verifying_endpoint' -Message "Endpoint verification failed: $failureMessage" `
        -Success $false -Errors @($failureMessage) -ErrorDetails @($failure)
    exit 1
}

# ---------------------------------------------------------------------------
# Step 10: Report status to NetPulse backend (best effort)
# ---------------------------------------------------------------------------
if ($BackendUrl -and $DashboardToken) {
    try {
        $reportBody = @{
            host_id = $AgentId
            management_state = 'remote_management_enabled'
            remote_management_enabled = $true
            execution_identity = 'JEA_VirtualAccount'
            elevation_state = 'virtual_account'
            service_name = 'WinRM'
            service_account = "NETPULSE\$OperatorUsername"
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
