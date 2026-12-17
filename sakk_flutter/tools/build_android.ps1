# Chess Assistant – Android APK build script.
# Futtatás a projekt gyökeréből (D:\sakk_flutter):
#   powershell -ExecutionPolicy Bypass -File tools\build_android.ps1
$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')

if (-not $env:JAVA_HOME) {
    $jdk = Get-ChildItem 'C:\dev\jdk17-extract' -Directory -ErrorAction SilentlyContinue |
        Where-Object { Test-Path (Join-Path $_.FullName 'bin\java.exe') } |
        Select-Object -First 1
    if ($jdk) { $env:JAVA_HOME = $jdk.FullName }
}
if (Test-Path 'C:\dev\flutter\bin\flutter.bat') {
    $env:PATH = 'C:\dev\flutter\bin;' + $env:PATH
}
if ((-not $env:ANDROID_HOME) -and (Test-Path 'C:\dev\android-sdk')) {
    $env:ANDROID_HOME = 'C:\dev\android-sdk'
}

Write-Host '== flutter doctor =='
flutter doctor -v

if (-not (Test-Path 'android')) {
    Write-Host '== Platformmappák generálása (flutter create) =='
    flutter create . --project-name chess_assistant --platforms android,ios
}

if (-not (Test-Path 'assets\stockfish\stockfish')) {
    Write-Host '== Stockfish bináris letöltése (kihagyható) =='
    powershell -ExecutionPolicy Bypass -File tools\fetch_stockfish_android.ps1
}

Write-Host '== flutter pub get =='
flutter pub get

Write-Host '== flutter analyze =='
flutter analyze

Write-Host '== flutter build apk --release =='
flutter build apk --release

$apk = Get-ChildItem 'build\app\outputs\flutter-apk\*.apk' -ErrorAction SilentlyContinue | Select-Object -First 1
if ($apk) {
    Write-Host ''
    Write-Host "KESZ APK: $($apk.FullName)"
} else {
    Write-Host 'APK nem talalhato a build mappaban - nezd meg a fenti hibaüzenetet.'
}
