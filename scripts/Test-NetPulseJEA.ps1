# Test-NetPulseJEA.ps1 — Local Single-PC JEA Integration Test
#
# Verifies the NetPulseAdmin JEA endpoint on the local Windows machine using
# a localhost PowerShell remoting session.  This test runs entirely on one PC
# and does not require a second computer.
#
# Test 1: Verify WinRM is running.
# Test 2: Verify NetPulseAdmin is registered.
# Test 3: Open a JEA session to localhost.
# Test 4: Display the actual hostname and execution identity.
# Test 5: List available NetPulse functions.
# Test 6: Retrieve actual process information (Get-NetPulseProcesses).
# Test 7: Create a harmless temporary Notepad process and terminate it
#         using the actual Stop-NetPulseProcess function.
# Test 8: Verify the temporary Notepad process exited.
# Test 9: Close the JEA session.
# Test 10: Report each test as PASS or FAIL.

[CmdletBinding()]
param(
    [string] $EndpointName = 'NetPulseAdmin',
    [string] $ComputerName = 'localhost',
    [int] $TimeoutSeconds = 30,
    [switch] $NoTerminate,  # Set to skip process termination (safe mode)
    [switch] $NoShutdown,   # Set to skip shutdown/restart tests
    [string] $Credentials = $env:NETPULSE_JEA_TEST_CREDENTIALS  # Optional for elevated connections
)

$ErrorActionPreference = 'Stop'
$Script:Results = @()

# ---------------------------------------------------------------------------
# Helper: record a test result
# ---------------------------------------------------------------------------
function Write-TestResult {
    param([string]$TestName, [bool]$Passed, [string]$Detail)
    $result = [PSCustomObject]@{
        Test = $TestName
        Passed = $Passed
        Detail = $Detail
    }
# ---------------------------------------------------------------------------
# Step 3: Verify NetPulseAdmin is registered
# ---------------------------------------------------------------------------
Write-Host "Test 3: NetPulseAdmin session configuration is registered"
try {
    $cfg = Get-PSSessionConfiguration -Name $EndpointName -ErrorAction Stop
    if (-not $cfg) {
        throw "Session configuration '$EndpointName' not found."
    }
    Write-TestResult -TestName "NetPulseAdmin registered" -Passed $true -Detail "Name: $($cfg.Name), Version: $($cfg.Version)"
}
catch {
    Write-TestResult -TestName "NetPulseAdmin registered" -Passed $false -Detail $_.Exception.Message
    exit 1
}

# ---------------------------------------------------------------------------
# Step 4: Open a JEA session to localhost
# ---------------------------------------------------------------------------
Write-Host "Test 4: Opening JEA session to localhost"
$jeaSession = $null
try {
    $jeaSession = New-PSSession -ComputerName $ComputerName -ConfigurationName $EndpointName -Authentication Negotiate -ErrorAction Stop
    $sessionInfo = Invoke-Command -Session $jeaSession -ScriptBlock {
        @{
            HostName = $env:COMPUTERNAME
            UserName = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
        }
    }
    Write-TestResult -TestName "JEA session opened to localhost" -Passed $true -Detail "Host: $($sessionInfo.HostName), User: $($sessionInfo.UserName)"
}
catch {
    Write-TestResult -TestName "JEA session opened to localhost" -Passed $false -Detail $_.Exception.Message
    exit 1
}

# ---------------------------------------------------------------------------
# Step 5: Display the actual hostname and execution identity
# ---------------------------------------------------------------------------
Write-Host "Test 5: Display hostname and execution identity"
try {
    $info = Invoke-Command -Session $jeaSession -ScriptBlock {
        Get-NetPulseSessionInfo
    }
    Write-Host "  Hostname: $($info.HostName)"
    Write-Host "  UserName: $($info.UserName)"
    Write-TestResult -TestName "Hostname and execution identity displayed" -Passed $true -Detail "Host: $($info.HostName), User: $($info.UserName)"
}
catch {
# ---------------------------------------------------------------------------
# Step 7: Retrieve actual process information (Get-NetPulseProcesses)
# ---------------------------------------------------------------------------
Write-Host "Test 7: Retrieve actual process information (Get-NetPulseProcesses)"
try {
    $procs = Invoke-Command -Session $jeaSession -ScriptBlock {
        Get-NetPulseProcesses
    }
    if ($procs -is [System.Collections.IEnumerable] -and $procs.Count -gt 0) {
        Write-Host "  Process count: $($procs.Count)"
        $first = $procs | Select-Object -First 1
        Write-Host "  Sample: PID=$($first.ProcessId), Name=$($first.Name), ParentPID=$($first.ParentProcessId)"
        Write-TestResult -TestName "Get-NetPulseProcesses returns data" -Passed $true -Detail "Count: $($procs.Count)"
    }
    else {
        Write-TestResult -TestName "Get-NetPulseProcesses returns data" -Passed $false -Detail "No processes returned."
    }
}
catch {
    Write-TestResult -TestName "Get-NetPulseProcesses returns data" -Passed $false -Detail $_.Exception.Message
}
    Write-TestResult -TestName "Hostname and execution identity displayed" -Passed $false -Detail $_.Exception.Message
}
    $Script:Results += $result
    Write-Host "  [$($Passed ? 'PASS' : 'FAIL')] $TestName"
    if ($Detail) { Write-Host "        $Detail" }
}
# ---------------------------------------------------------------------------
# Step 8: Create a harmless temporary Notepad process and terminate it
# ---------------------------------------------------------------------------
Write-Host "Test 8: Create and terminate a temporary Notepad process"
$notepadProc = $null
if ($NoTerminate) {
    Write-Host "  Skipped (--NoTerminate passed)."
    Write-TestResult -TestName "Notepad terminate test" -Passed $false -Detail "Skipped via --NoTerminate"
}
else {
    try {
        # Step 8a: Start a harmless Notepad process
        $notepadProc = Start-Process -FilePath "notepad.exe" -PassThru -ErrorAction Stop
        Write-Host "  Notepad launched with PID: $($notepadProc.Id)"

        # Step 8b: Wait briefly for the process to be fully created
        Start-Sleep -Milliseconds 300

        # Step 8c: Re-fetch process info to get accurate CreationTime
        $procInfo = Get-Process -Id $notepadProc.Id -ErrorAction Stop
        $creationTime = $procInfo.CreationTime

        Write-Host "  Process info: PID=$($procInfo.Id), Name=$($procInfo.Name), CreationTime=$creationTime"

        # Step 8d: Terminate using the actual Stop-NetPulseProcess JEA function
        $result = Invoke-Command -Session $jeaSession -ScriptBlock {
            param($Pid, $ProcName, $CreateTime)
            Stop-NetPulseProcess -ProcessId $Pid -ProcessName $ProcName -CreationTime $CreateTime
        } -ArgumentList $notepadProc.Id, $notepadProc.Name, $creationTime -ErrorAction Stop

        Write-Host "  Stop-NetPulseProcess result: $($result.Result)"

        # Step 8e: Verify the process has exited
        Start-Sleep -Milliseconds 500
        $exited = $notepadProc.HasExited
        if ($exited) {
            Write-TestResult -TestName "Notepad process terminated" -Passed $true -Detail "PID $($notepadProc.Id), HasExited=$exited"
        }
        else {
            Write-TestResult -TestName "Notepad process terminated" -Passed $false -Detail "Process still running. PID=$($notepadProc.Id)"
        }
    }
    catch {
        Write-TestResult -TestName "Notepad terminate test" -Passed $false -Detail $_.Exception.Message
    }
    finally {
        # Clean up any remaining Notepad process (safe fallback)
        if ($notepadProc -and -not $notepadProc.HasExited) {
            try {
                Stop-Process -Id $notepadProc.Id -Force -ErrorAction SilentlyContinue
            }
            catch {
                # Ignore cleanup errors
            }
        }
    }
}

# Step 9: Close the JEA session
Write-Host "Test 9: Close JEA session"
try {
    if ($jeaSession) {
        Invoke-Command -Session $jeaSession -ScriptBlock { } -ErrorAction SilentlyContinue
        $jeaSession | Remove-PSSession -ErrorAction SilentlyContinue
        Write-TestResult -TestName "JEA session closed" -Passed $true -Detail "Session removed"
    }
}
catch {
    Write-TestResult -TestName "JEA session closed" -Passed $false -Detail $_.Exception.Message
}

# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------
Write-Host ""
Write-Host "========================================"
Write-Host "Test summary"
Write-Host "========================================"
$passed = ($Script:Results | Where-Object { $_.Passed }) | Measure-Object | Measure-Object -Sum
$total = $Script:Results.Count
Write-Host "Passed: $passed/$total"
Write-Host ""

$allPassed = ($Script:Results | Where-Object { -not $_.Passed }) -eq $null
if ($allPassed) {
    Write-Host "All tests passed."
    exit 0
}
else {
    Write-Host "Some tests FAILED."
    $Script:Results | Where-Object { -not $_.Passed } | ForEach-Object {
        Write-Host "  [FAIL] $($_.Test) - $($_.Detail)"
    }
    exit 1
}