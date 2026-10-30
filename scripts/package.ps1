param([string]$Dotnet = 'dotnet')
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
& $Dotnet build HWAutoClick.sln -c Release
if ($LASTEXITCODE -ne 0) { throw 'Build failed.' }
& $Dotnet run --project tests/HWAutoClick.Tests -c Release --no-build
if ($LASTEXITCODE -ne 0) { throw 'Tests failed.' }
$out = Join-Path (Get-Location) 'artifacts/release/HWAutoClick'
if (Test-Path $out) { Remove-Item $out -Recurse -Force }
New-Item $out -ItemType Directory -Force | Out-Null
& $Dotnet publish src/HWAutoClick.Windows -c Release -r win-x64 --self-contained true '-p:PublishSingleFile=true' '-p:IncludeNativeLibrariesForSelfExtract=true' '-p:PublishTrimmed=false' -o $out
if ($LASTEXITCODE -ne 0) { throw 'Publish failed.' }
Copy-Item README.md, CHANGELOG.md, LICENSE, THIRD-PARTY-NOTICES.md $out -Force
Copy-Item docs, firmware, samples -Destination $out -Recurse -Force
Copy-Item scripts/install.ps1, scripts/uninstall.ps1 $out -Force
if ((Test-Path artifacts/firmware/HWAutoClick.hex) -and (Test-Path artifacts/firmware-dependencies)) {
    Copy-Item artifacts/firmware/HWAutoClick.hex, artifacts/firmware/HWAutoClick.elf $out -Force
    Copy-Item artifacts/firmware-dependencies $out -Recurse -Force
} else { Write-Host 'Firmware source included; binary omitted unless matching firmware-dependencies are provided. See scripts/package.py.' }
Get-ChildItem $out -Filter '*.pdb' | Remove-Item
$zip = Join-Path (Get-Location) 'artifacts/HWAutoClick-win-x64.zip'
Compress-Archive -Path "$out/*" -DestinationPath $zip -Force
Get-FileHash $zip -Algorithm SHA256
