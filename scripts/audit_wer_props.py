"""Investigate WER 1001 event properties in detail."""
import json
import sys
sys.path.insert(0, '.')
from agent_v2.collectors.windows_events import _run_powershell

# Get raw properties of WER 1001 events with full XML
script = r"""
$ErrorActionPreference = 'SilentlyContinue'
$results = @()
$filter = @{LogName='Application'; Id=1001; StartTime=(Get-Date).AddDays(-1)}
$events = Get-WinEvent -FilterHashtable $filter -MaxEvents 3 -ErrorAction SilentlyContinue
foreach ($e in $events) {
    $props = $e.Properties | ForEach-Object { [string]$_.Value }
    $results += [PSCustomObject]@{
        RecordId = $e.RecordId
        Id = $e.Id
        ProviderName = $e.ProviderName
        TimeCreated = $e.TimeCreated.ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ss')
        Level = $e.Level
        LevelDisplayName = $e.LevelDisplayName
        MessageShort = ($e.Message -replace '[\r\n]+',' ')[0..300] -join ''
        PropCount = $props.Count
        Props = $props
    }
}
$results | ConvertTo-Json -Depth 5 -Compress
"""

stdout, err = _run_powershell(script)
if err:
    print("Error:", err)
else:
    data = json.loads(stdout) if stdout else []
    if isinstance(data, dict):
        data = [data]
    for ev in data:
        print(f"RecordId={ev.get('RecordId')} Provider={ev.get('ProviderName')} Time={ev.get('TimeCreated')}")
        print(f"  PropCount={ev.get('PropCount')}")
        props = ev.get('Props', [])
        for i, p in enumerate(props):
            print(f"  Props[{i}] = {str(p)[:100]}")
        print(f"  Message: {ev.get('MessageShort','')[:200]}")
        print()
