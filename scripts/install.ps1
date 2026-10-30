param([string]$Destination = "$env:LOCALAPPDATA\Programs\HWAutoClick")
$ErrorActionPreference = 'Stop'
if (-not (Test-Path (Join-Path $PSScriptRoot 'HWAutoClick.exe'))) { throw 'Run install.ps1 from the extracted Windows release package, beside HWAutoClick.exe.' }
$exe = Join-Path $Destination 'HWAutoClick.exe'
if (Get-Process HWAutoClick -ErrorAction SilentlyContinue) { throw 'Exit HWAutoClick from its tray menu before installing or upgrading.' }
if ([IO.Path]::GetFullPath($Destination).TrimEnd('\') -eq [IO.Path]::GetFullPath($PSScriptRoot).TrimEnd('\')) { throw 'Choose a destination outside the extracted package.' }
New-Item $Destination -ItemType Directory -Force | Out-Null
Copy-Item "$PSScriptRoot/*" $Destination -Recurse -Force
$shell = New-Object -ComObject WScript.Shell
$link = $shell.CreateShortcut("$env:APPDATA\Microsoft\Windows\Start Menu\Programs\HWAutoClick.lnk")
$link.TargetPath = $exe
$link.WorkingDirectory = $Destination
$link.Save()
Write-Host "Installed to $Destination. Open HWAutoClick from the Start menu. Startup remains opt-in in Settings."
