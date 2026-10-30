# Downloads

These archives are uploaded directly to the repository. They are not GitHub Release assets.

| Download | Contents |
|---|---|
| [Windows x64 package](HWAutoClick-win-x64.zip?raw=true) | Self-contained EXE, firmware 1.1.0 source/HEX/ELF, corresponding firmware dependency sources, setup guides, sample settings, install/uninstall scripts |
| [Source-only archive](HWAutoClick-source.zip?raw=true) | Application/firmware source, tests, documentation, and build scripts; excludes binaries and build caches |
| [Windows SHA-256](HWAutoClick-win-x64.zip.sha256) | Checksum for the Windows package |
| [Source SHA-256](HWAutoClick-source.zip.sha256) | Checksum for the source archive |

Extract the entire Windows ZIP before launching `HWAutoClick.exe`. See the [user guide](../docs/user-guide.md) and [firmware upload guide](../docs/firmware-setup.md). The Pro Micro requires a deliberate firmware upload once; no board is flashed automatically. The app is unsigned.

Build validation: 50 host checks and 39 firmware simulations passed; Windows cross-build and actual AVR compile passed. Physical board and Windows UI/USB acceptance tests remain unrun. No claim of zero latency or universal application compatibility is made.

Verify a downloaded ZIP in PowerShell:

```powershell
Get-FileHash .\HWAutoClick-win-x64.zip -Algorithm SHA256
Get-Content .\HWAutoClick-win-x64.zip.sha256
```

Compare the hash strings. To rebuild archives, use `scripts/package.py` or `scripts/package.ps1` and `python scripts/package-source.py`; documented dependency paths and requirements are in the [validation report](../docs/validation.md). Copy rebuilt ZIPs and their matching checksum files into this directory when deliberately updating the downloadable build. Generated `artifacts/`, `bin/`, and `obj/` remain ignored.
