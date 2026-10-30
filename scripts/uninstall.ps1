$ErrorActionPreference = 'Stop'
if (Get-Process HWAutoClick -ErrorAction SilentlyContinue) { throw 'Exit HWAutoClick from its tray menu first.' }
Remove-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run' -Name HWAutoClick -ErrorAction SilentlyContinue
Remove-Item "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\HWAutoClick.lnk" -ErrorAction SilentlyContinue
Write-Host "Startup and Start menu entry removed. You may delete this application folder: $PSScriptRoot"
Write-Host 'Settings remain in %APPDATA%\HWAutoClick. The board retains firmware; upload another sketch to remove it.'
