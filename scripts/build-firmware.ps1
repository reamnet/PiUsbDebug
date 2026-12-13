param([string]$Cli = 'arduino-cli')
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
& $Cli compile --fqbn 'SparkFun:avr:promicro:cpu=16MHzatmega32U4' --warnings all --output-dir artifacts/firmware firmware/HWAutoClick
if ($LASTEXITCODE -ne 0) { throw 'Firmware compilation failed.' }
Write-Host 'Built firmware only; no device was flashed.'
