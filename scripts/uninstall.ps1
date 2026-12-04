$ErrorActionPreference = 'Stop'
if (Get-Process HWAC,HWAutoClick -ErrorAction SilentlyContinue) { throw 'Exit HWAC from its tray menu first.' }
$run = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
$shell = New-Object -ComObject WScript.Shell
$programs = [Environment]::GetFolderPath([Environment+SpecialFolder]::Programs)
$desktop = [Environment]::GetFolderPath([Environment+SpecialFolder]::DesktopDirectory)
$startup = Get-ItemPropertyValue $run -Name HWAutoClick -ErrorAction SilentlyContinue
foreach ($name in @('HWAC', 'HWAutoClick')) {
    $exe = Join-Path $PSScriptRoot "$name.exe"
    if ($startup -eq ('"{0}" --startup' -f $exe)) {
        Remove-ItemProperty $run -Name HWAutoClick -ErrorAction SilentlyContinue
    }
    foreach ($folder in @($programs, $desktop) | Where-Object { $_ }) {
        $path = Join-Path $folder "$name.lnk"
        if ((Test-Path -LiteralPath $path) -and ($shell.CreateShortcut($path).TargetPath -eq $exe)) {
            Remove-Item -LiteralPath $path
        }
    }
}
Write-Host "Startup and application shortcuts removed. You may delete this application folder: $PSScriptRoot"
Write-Host 'Settings remain in %APPDATA%\HWAutoClick. The board retains firmware.'
