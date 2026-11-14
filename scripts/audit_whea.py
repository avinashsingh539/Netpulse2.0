"""Investigate WHEA event structure and IDs."""
import json
import sys
sys.path.insert(0, '.')
from agent_v2.collectors.windows_events import _run_powershell

# Check for WHEA events (last 7 days to increase chance of finding some)
script = r"""
$ErrorActionPreference = 'SilentlyContinue'
$results = @()
$filter = @{
    LogName = 'System'
    ProviderName = 'Microsoft-Windows-WHEA-Logger'
    StartTime = (Get-Date).AddDays(-7)
}
try {
    $events = Get-WinEvent -FilterHashtable $filter -MaxEvents 20 -ErrorAction SilentlyContinue
    foreach ($e in $events) {
        $results += [PSCustomObject]@{
            RecordId = $e.RecordId
            Id = $e.Id
            TimeCreated = $e.TimeCreated.ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ss')
            Level = $e.Level
            LevelDisplayName = $e.LevelDisplayName
            Message = ($e.Message -replace '[\r\n]+',' ')[0..500] -join ''
        }
    }
} catch {}
if ($results.Count -eq 0) { Write-Output '[]' } else { $results | ConvertTo-Json -Depth 3 -Compress }
"""

stdout, err = _run_powershell(script)
print("Error:", err)
if stdout:
    data = json.loads(stdout) if stdout else []
    if isinstance(data, dict): data = [data]
    print(f"WHEA events (last 7 days): {len(data)}")
    for ev in data:
        print(f"  RecordId={ev.get('RecordId')} Id={ev.get('Id')} "
              f"Level={ev.get('Level')} ({ev.get('LevelDisplayName')}) "
              f"Time={ev.get('TimeCreated')}")
        print(f"  Message: {ev.get('Message','')[:150]}")
else:
    print("No stdout returned")

# Also check actual documented WHEA event IDs
print("\nActual documented WHEA event IDs:")
print("  18 = WHEA_CORRECTED_ERROR (corrected machine check)")
print("  19 = WHEA_CORRECTED_ERROR (corrected platform memory)")
print("  1  = WHEA_MACHINE_CHECK_EXCEPTION (fatal/uncorrected)")
print("  17 = WHEA_NMI_HARDWARE_FAILURE (fatal)")
print("  16 = WHEA_GENERIC_ERROR (may be corrected or fatal)")
print("  32 = WHEA_PROCESS_CORRECTED_ERROR_THRESHOLD (recurrence escalation)")
print("NOTE: Windows Level alone is insufficient - event ID must be used.")
