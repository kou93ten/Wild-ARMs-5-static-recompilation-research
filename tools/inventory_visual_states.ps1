param(
    [string]$OutputDirectory = 'work/visual-validation/state-inventory'
)

$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
$project = Split-Path -Parent $PSScriptRoot
$source = Join-Path $project 'work/native-play'
$output = if ([System.IO.Path]::IsPathRooted($OutputDirectory)) { $OutputDirectory } else { Join-Path $project $OutputDirectory }
New-Item -ItemType Directory -Force -Path $output | Out-Null
$reports = @(Get-ChildItem -LiteralPath $source -Recurse -Filter 'report.state' -File |
    Where-Object { (Split-Path -Leaf (Split-Path -Parent $_.DirectoryName)) -eq 'reports' } |
    Sort-Object LastWriteTime)
$columns = 5
$cellWidth = 320
$cellHeight = 208
$rows = [Math]::Max(1, [int][Math]::Ceiling($reports.Count / $columns))
$contact = [System.Drawing.Bitmap]::new($columns * $cellWidth, $rows * $cellHeight)
$graphics = [System.Drawing.Graphics]::FromImage($contact)
$graphics.Clear([System.Drawing.Color]::FromArgb(28, 28, 28))
$graphics.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
$font = [System.Drawing.Font]::new('Arial', 12, [System.Drawing.FontStyle]::Bold)
$brush = [System.Drawing.SolidBrush]::new([System.Drawing.Color]::White)
$items = @()
function Read-FieldLocation([string]$path) {
    $stream = [System.IO.File]::OpenRead($path)
    $reader = [System.IO.BinaryReader]::new($stream)
    try {
        if ([System.Text.Encoding]::ASCII.GetString($reader.ReadBytes(8)) -ne 'PS2STATE' -or
            $reader.ReadUInt32() -ne 9) { return $null }
        # PS2STATE v9: 20-byte file header, then 1456 bytes before EE RAM.
        $ram = 1476
        $stream.Position = $ram + 0x43c180
        $place = $reader.ReadUInt32()
        $room = $reader.ReadUInt32()
        $stream.Position = $ram + 0x44bec0
        return @{ place_id = $place; room_id = $room;
                  player_xyz = @($reader.ReadSingle(), $reader.ReadSingle(), $reader.ReadSingle()) }
    } finally {
        $reader.Dispose()
        $stream.Dispose()
    }
}
try {
    for ($index = 0; $index -lt $reports.Count; $index++) {
        $state = $reports[$index]
        $folder = $state.DirectoryName
        $card = Join-Path $folder 'report.state.ps2'
        $picture = Join-Path $folder 'picture.png'
        $frame = if ($folder -match '_f(\d+)$') { [long]$Matches[1] } else { $null }
        $location = Read-FieldLocation $state.FullName
        $entry = [ordered]@{
            index = $index
            frame = $frame
            state = $state.FullName
            state_sha256 = (Get-FileHash -LiteralPath $state.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
            card = if (Test-Path -LiteralPath $card -PathType Leaf) { $card } else { $null }
            card_sha256 = if (Test-Path -LiteralPath $card -PathType Leaf) { (Get-FileHash -LiteralPath $card -Algorithm SHA256).Hash.ToLowerInvariant() } else { $null }
            picture = if (Test-Path -LiteralPath $picture -PathType Leaf) { $picture } else { $null }
            place_id = if ($location) { $location.place_id } else { $null }
            room_id = if ($location) { $location.room_id } else { $null }
            player_xyz = if ($location) { $location.player_xyz } else { $null }
        }
        $items += $entry
        $x = ($index % $columns) * $cellWidth
        $y = [int][Math]::Floor($index / $columns) * $cellHeight
        if ($entry.picture) {
            $image = [System.Drawing.Image]::FromFile($picture)
            try {
                $scale = [Math]::Min(($cellWidth - 8) / $image.Width, 176 / $image.Height)
                $drawWidth = [int][Math]::Round($image.Width * $scale)
                $drawHeight = [int][Math]::Round($image.Height * $scale)
                $graphics.DrawImage($image, $x + [int](($cellWidth - $drawWidth) / 2), $y, $drawWidth, $drawHeight)
            } finally { $image.Dispose() }
        }
        $graphics.DrawString(('{0:D2}  f{1}  p{2}/r{3}' -f $index, $frame, $entry.place_id, $entry.room_id),
            $font, $brush, $x + 6, $y + 178)
    }
    $contactPath = Join-Path $output 'contact.png'
    $contact.Save($contactPath, [System.Drawing.Imaging.ImageFormat]::Png)
    $jsonPath = Join-Path $output 'inventory.json'
    $items | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $jsonPath -Encoding utf8
    Write-Output "States: $($items.Count)"
    Write-Output "Contact sheet: $contactPath"
    Write-Output "Inventory: $jsonPath"
} finally {
    $brush.Dispose()
    $font.Dispose()
    $graphics.Dispose()
    $contact.Dispose()
}
