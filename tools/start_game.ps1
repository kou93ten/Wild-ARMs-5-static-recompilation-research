param(
    [ValidateSet('Exact', 'GS')][string]$Renderer = 'Exact',
    [ValidateSet('Title', 'Latest', 'Report')][string]$StartMode = 'Latest',
    [ValidateSet('Archive', 'Matching', 'Persistent', 'Source')][string]$CardMode = 'Archive',
    [string]$ReportPath = '',
    [string]$SourceCard = '',
    [ValidateSet('4:3', '16:10', '16:9', '21:9')][string]$Aspect = '16:9',
    [ValidateSet('Windowed', 'Borderless', 'Fullscreen')][string]$DisplayMode = 'Borderless',
    [ValidateRange(0, 16384)][int]$WindowWidth = 2560,
    [ValidateRange(0, 16384)][int]$WindowHeight = 1440,
    [string]$GSScale = 'Auto',
    [ValidateSet(0, 2, 3)][int]$SceneGridScale = 0,
    [switch]$DryRun
)

$ErrorActionPreference = 'Stop'
if (($WindowWidth -eq 0) -ne ($WindowHeight -eq 0)) {
    throw 'Set both window dimensions, or set both to zero.'
}
if ($WindowWidth -and ($WindowWidth -lt 320 -or $WindowHeight -lt 240)) {
    throw 'Window size must be at least 320x240.'
}
if ($StartMode -eq 'Report' -and -not $ReportPath) { throw 'Report mode requires -ReportPath.' }
if ($StartMode -ne 'Report' -and $ReportPath) { throw '-ReportPath requires Report mode.' }
if ($CardMode -eq 'Source' -and -not $SourceCard) { throw 'Source card mode requires -SourceCard.' }
if ($CardMode -ne 'Source' -and $SourceCard) { throw '-SourceCard requires Source card mode.' }
if ($CardMode -eq 'Source' -and $StartMode -ne 'Title') {
    throw 'Source card mode starts at the title; a saved state has its own matching card.'
}
if ($Renderer -eq 'GS' -and $SceneGridScale) {
    throw 'SceneGridScale only applies to the exact renderer.'
}

$scale = 0
if ($GSScale -ne 'Auto') {
    if (-not [int]::TryParse($GSScale, [ref]$scale) -or $scale -lt 1 -or $scale -gt 6) {
        throw 'GSScale must be Auto or an integer from 1 to 6.'
    }
}

$player = Join-Path $PSScriptRoot 'play_native_debug.ps1'
$options = @{
    Aspect = $Aspect
    DisplayMode = $DisplayMode
    WindowWidth = $WindowWidth
    WindowHeight = $WindowHeight
}
switch ($StartMode) {
    'Latest' { $options.LoadLatest = $true }
    'Report' { $options.LoadReport = $ReportPath }
}
switch ($CardMode) {
    'Archive' { $options.SaveArchive = $true }
    'Persistent' { $options.PersistentCard = $true }
    'Source' { $options.SourceCard = $SourceCard }
}
if ($GSScale -eq 'Auto') { $options.AutoRenderScale = $true }
else { $options.RenderScale = $scale }
if ($DryRun) { $options.DryRun = $true }

$oldScene = [Environment]::GetEnvironmentVariable('PS2_SCENE_GEOMETRY', 'Process')
$oldGrid = [Environment]::GetEnvironmentVariable('PS2_SCENE_GRID_SCALE', 'Process')
$oldPortraitCache = [Environment]::GetEnvironmentVariable('PS2_PORTRAIT_CACHE', 'Process')
$localPortraitCache = Join-Path (Split-Path -Parent $PSScriptRoot) 'work\portraits\cache\portraits.bin'
try {
    $env:PS2_SCENE_GEOMETRY = if ($Renderer -eq 'Exact') { '1' } else { '0' }
    $env:PS2_SCENE_GRID_SCALE = if ($Renderer -eq 'Exact') { [string]$SceneGridScale } else { '0' }
    if (-not $oldPortraitCache -and (Test-Path -LiteralPath $localPortraitCache -PathType Leaf)) {
        $env:PS2_PORTRAIT_CACHE = $localPortraitCache
    }
    Write-Output "Renderer: $Renderer; start: $StartMode; card: $CardMode"
    if ($env:PS2_PORTRAIT_CACHE) { Write-Output "Portrait cache: $env:PS2_PORTRAIT_CACHE" }
    & $player @options
    if (-not $DryRun) { exit $LASTEXITCODE }
} finally {
    [Environment]::SetEnvironmentVariable('PS2_SCENE_GEOMETRY', $oldScene, 'Process')
    [Environment]::SetEnvironmentVariable('PS2_SCENE_GRID_SCALE', $oldGrid, 'Process')
    [Environment]::SetEnvironmentVariable('PS2_PORTRAIT_CACHE', $oldPortraitCache, 'Process')
}
