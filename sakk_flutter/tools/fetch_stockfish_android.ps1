# Stockfish Android (arm64) bináris letöltése az assets/stockfish mappába.
# Forrás: a hivatalos Stockfish GitHub release legújabb Android arm64
# buildje (stockfish-android-arm64-universal.tar.gz).
# Futtatás a projekt gyökeréből:
#   powershell -ExecutionPolicy Bypass -File tools\fetch_stockfish_android.ps1

$ErrorActionPreference = 'Stop'
$destDir = Join-Path $PSScriptRoot '..\assets\stockfish'
$dest = Join-Path $destDir 'stockfish'
New-Item -ItemType Directory -Force $destDir | Out-Null

$url = 'https://github.com/official-stockfish/Stockfish/releases/latest/download/stockfish-android-arm64-universal.tar.gz'
$tmp = Join-Path $env:TEMP 'stockfish-android-arm64.tar.gz'
$extractDir = Join-Path $env:TEMP ('sf-' + [IO.Path]::GetRandomFileName())
New-Item -ItemType Directory -Force $extractDir | Out-Null

Write-Host "Letöltés: $url"
Invoke-WebRequest -Uri $url -OutFile $tmp -UseBasicParsing
Write-Host 'Kicsomagolás...'
tar -xzf $tmp -C $extractDir

$found = Get-ChildItem $extractDir -Recurse -File |
    Where-Object { $_.Name -like 'stockfish-android*' } |
    Select-Object -First 1
if (-not $found) {
    throw 'A csomagban nem található stockfish-android bináris.'
}
Copy-Item $found.FullName $dest -Force
Write-Host "OK: Stockfish bináris ide másolva: $dest"
Write-Host 'Ezután: flutter build apk --release'
