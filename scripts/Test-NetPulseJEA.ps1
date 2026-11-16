# Local single-computer integration tests for the NetPulseAdmin JEA endpoint.

[CmdletBinding()]
param(
    [string] $EndpointName = 'NetPulseAdmin',
    [string] $ComputerName = 'localhost'
)

$ErrorActionPreference = 'Stop'
$script:Results = [System.Collections.Generic.List[object]]::new()
$script:JeaSession = $null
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
Invoke-JEATest 'Session configuration file validates' {
    $path = Join-Path $PSScriptRoot 'NetPulseAdmin.pssc'
    if (-not (Test-PSSessionConfigurationFile -Path $path)) {
        throw "Test-PSSessionConfigurationFile rejected $path."
    }
    'Test-PSSessionConfigurationFile returned true'
}

Invoke-JEATest 'Installed role capability module is present' {
    $modulePath = Join-Path $env:ProgramFiles 'WindowsPowerShell\Modules\NetPulseJEA'
    $manifestPath = Join-Path $modulePath 'NetPulseJEA.psd1'
    $rolePath = Join-Path $modulePath 'RoleCapabilities\NetPulseAdminRoleCapabilities.psrc'
    foreach ($path in @($manifestPath, $rolePath)) {
        if (-not (Test-Path $path -PathType Leaf)) { throw "Required installed file missing: $path" }
    }
    "Module and role capability found under $modulePath"
}

Invoke-JEATest 'WinRM service is running' {
    $service = Get-Service -Name WinRM -ErrorAction Stop
    if ($service.Status -ne 'Running') { throw "WinRM status is $($service.Status)." }
    "Status: $($service.Status)"
}

Invoke-JEATest 'JEA endpoint is registered' {
    $configuration = Get-PSSessionConfiguration -Name $EndpointName -ErrorAction Stop
    if (-not $configuration) { throw "Endpoint '$EndpointName' was not found." }
    "Name: $($configuration.Name)"
}

Invoke-JEATest 'JEA session opens to localhost' {
    $script:JeaSession = New-PSSession -ComputerName $ComputerName `
        -ConfigurationName $EndpointName -Authentication Negotiate -ErrorAction Stop
    "Session ID: $($script:JeaSession.Id)"
}

Invoke-JEATest 'Session identity and host are returned' {
    if (-not $script:JeaSession) { throw 'No JEA session is available.' }
    $info = Invoke-Command -Session $script:JeaSession -ScriptBlock { Get-NetPulseSessionInfo } -ErrorAction Stop
    if ($info -is [string]) { $info = $info | ConvertFrom-Json -ErrorAction Stop }
    if (-not $info.UserName -or -not $info.ConfigurationName) { throw 'Session information is incomplete.' }
    "Identity: $($info.UserName); Endpoint: $($info.ConfigurationName)"
}

Invoke-JEATest 'Only intended NetPulse functions are visible' {
    if (-not $script:JeaSession) { throw 'No JEA session is available.' }
    $visible = Invoke-Command -Session $script:JeaSession -ScriptBlock {
        Get-Command -CommandType Function | Where-Object Name -Like 'Get-NetPulse*' | Select-Object -ExpandProperty Name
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
        throw "Visible NetPulse function mismatch. Expected [$($expected -join ', ')]; actual [$($actual -join ', ')]."
    }
    "Exactly $($actual.Count) approved NetPulse functions are visible"
}

Invoke-JEATest 'Process information is returned' {
    if (-not $script:JeaSession) { throw 'No JEA session is available.' }
    $processes = Invoke-Command -Session $script:JeaSession -ScriptBlock { Get-NetPulseProcesses } -ErrorAction Stop
    if ($processes -is [string]) { $processes = $processes | ConvertFrom-Json -ErrorAction Stop }
    if (@($processes).Count -eq 0) { throw 'No process information was returned.' }
    "Process records: $(@($processes).Count)"
}

Invoke-JEATest 'Test-created process is terminated' {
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

Invoke-JEATest 'Termination is verified by the actual PID' {
    if (-not $script:TestProcess) { throw 'The test process was not created.' }
    $script:TestProcess.Refresh()
    if (-not $script:TestProcess.HasExited) { throw "Test-created PID $($script:TestProcess.Id) is still running." }
    "PID $($script:TestProcess.Id) has exited"
}

}
finally {
    if ($script:JeaSession) {
        Remove-PSSession -Session $script:JeaSession -ErrorAction SilentlyContinue
        $script:JeaSession = $null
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
    exit 1
}
exit 0
