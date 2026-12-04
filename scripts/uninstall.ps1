$ErrorActionPreference = 'Stop'
if (Get-Process HWAutoClick -ErrorAction SilentlyContinue) { throw 'Exit HWAutoClick from its tray menu first.' }
Remove-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run' -Name HWAutoClick -ErrorAction SilentlyContinue
Remove-Item "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\HWAutoClick.lnk" -ErrorAction SilentlyContinue
$desktop = [Environment]::GetFolderPath([Environment+SpecialFolder]::DesktopDirectory)
if ($desktop) {
    $desktopLink = Join-Path $desktop 'HWAutoClick.lnk'
    if (Test-Path -LiteralPath $desktopLink) {
        $shell = New-Object -ComObject WScript.Shell
        $target = $shell.CreateShortcut($desktopLink).TargetPath
        if ($target -eq (Join-Path $PSScriptRoot 'HWAutoClick.exe')) {
            Remove-Item -LiteralPath $desktopLink
        }
    }
}
Write-Host "Startup and application shortcuts removed. You may delete this application folder: $PSScriptRoot"
Write-Host 'Settings remain in %APPDATA%\HWAutoClick. The board retains firmware; upload another sketch to remove it.'
