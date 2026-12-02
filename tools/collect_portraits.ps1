param(
    [Parameter(Mandatory)][string]$State,
    [Parameter(Mandatory)][string]$Card,
    [Parameter(Mandatory)][long]$Frame,
    [Parameter(Mandatory)][string]$Name,
    [string]$RunnerPath = ''
)

$ErrorActionPreference = 'Stop'
if ($Name -notmatch '^[a-z0-9][a-z0-9-]*$') { throw 'Name must use lowercase letters, digits, and hyphens.' }
$project = Split-Path -Parent $PSScriptRoot
$inventory = Join-Path $project "work\portraits\inventory\$Name"
New-Item -ItemType Directory -Force $inventory | Out-Null
$oldTrace = [Environment]::GetEnvironmentVariable('PS2_TRACE_DRAWS', 'Process')
$oldDump = [Environment]::GetEnvironmentVariable('PS2_DUMP_PORTRAITS_DIR', 'Process')
try {
    $env:PS2_TRACE_DRAWS = '{0},6' -f ($Frame + 1)
    $env:PS2_DUMP_PORTRAITS_DIR = $inventory
    $capture = @{
        State = $State; CardSource = $Card; Frame = $Frame + 7
        Width = 3840; Height = 2160; Mode = 'borderless'
        SceneProbe = $true; PairReference = $true
        OutputDirectory = 'work/portraits/inventory-run'
    }
    if ($RunnerPath) { $capture.RunnerPath = $RunnerPath }
    & (Join-Path $PSScriptRoot 'capture_native_present.ps1') @capture
} finally {
    [Environment]::SetEnvironmentVariable('PS2_TRACE_DRAWS', $oldTrace, 'Process')
    [Environment]::SetEnvironmentVariable('PS2_DUMP_PORTRAITS_DIR', $oldDump, 'Process')
}
$found = @(Get-ChildItem -LiteralPath $inventory -Filter '*_tex.pgm')
Write-Output "Found $($found.Count) portrait draws in $Name"
if ($found.Count) { python (Join-Path $PSScriptRoot 'refresh_portrait_cache.py') }
