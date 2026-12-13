param([string]$Destination = "$env:LOCALAPPDATA\Programs\HWAutoClick")
$ErrorActionPreference = 'Stop'
if (-not (Test-Path (Join-Path $PSScriptRoot 'HWAC.exe'))) { throw 'Run install.ps1 beside HWAC.exe in the extracted Windows package.' }
$Destination = [IO.Path]::GetFullPath($Destination).TrimEnd('\')
$exe = Join-Path $Destination 'HWAC.exe'
$legacyExe = Join-Path $Destination 'HWAutoClick.exe'
if (Get-Process HWAC,HWAutoClick -ErrorAction SilentlyContinue) { throw 'Exit HWAC from its tray menu before installing or upgrading.' }
if ($Destination -eq [IO.Path]::GetFullPath($PSScriptRoot).TrimEnd('\')) { throw 'Choose a destination outside the extracted package.' }
New-Item $Destination -ItemType Directory -Force | Out-Null
Copy-Item "$PSScriptRoot/*" $Destination -Recurse -Force
$shell = New-Object -ComObject WScript.Shell
$programs = [Environment]::GetFolderPath([Environment+SpecialFolder]::Programs)
$desktop = [Environment]::GetFolderPath([Environment+SpecialFolder]::DesktopDirectory)
foreach ($folder in @($programs, $desktop) | Where-Object { $_ }) {
    $legacy = Join-Path $folder 'HWAutoClick.lnk'
    $migrate = (Test-Path -LiteralPath $legacy) -and ($shell.CreateShortcut($legacy).TargetPath -eq $legacyExe)
    if ($folder -ne $programs -and -not $migrate) { continue }
    $link = $shell.CreateShortcut((Join-Path $folder 'HWAC.lnk'))
    $link.TargetPath = $exe
    $link.WorkingDirectory = $Destination
    $link.IconLocation = "$exe,0"
    $link.Save()
    if ($migrate) { Remove-Item -LiteralPath $legacy }
}
$run = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
$startup = Get-ItemPropertyValue $run -Name HWAutoClick -ErrorAction SilentlyContinue
if ($startup -eq ('"{0}" --startup' -f $legacyExe)) {
    Set-ItemProperty $run -Name HWAutoClick -Value ('"{0}" --startup' -f $exe)
}
Write-Host "Installed to $Destination. Open HWAC from the Start menu. Startup remains opt-in in Settings."
