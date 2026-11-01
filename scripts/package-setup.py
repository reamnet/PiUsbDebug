#!/usr/bin/env python3
"""Build a self-contained setup EXE with the app, programmer, and firmware embedded. Never flashes hardware."""
import argparse
import hashlib
import pathlib
import shutil
import subprocess
import zipfile

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--dotnet', default='dotnet')
p.add_argument('--package', type=pathlib.Path, required=True, help='Previously built programmer-enabled Windows release ZIP')
a = p.parse_args()
root = pathlib.Path(__file__).resolve().parents[1]
package = a.package.resolve()
with zipfile.ZipFile(package) as archive:
    if archive.testzip() is not None:
        raise RuntimeError('Release ZIP integrity failed')
    for name in ('HWAutoClick.exe', 'HWAutoClick.hex', 'programmer/avrdude.exe', 'programmer/avrdude.conf', 'programmer/manifest.json'):
        archive.getinfo(name)
    payload = root/'artifacts/HWAutoClick-setup-payload.zip'
    with zipfile.ZipFile(payload, 'w', zipfile.ZIP_DEFLATED) as destination:
        for entry in archive.infolist():
            if entry.filename != 'HWAutoClick.exe':
                destination.writestr(entry, archive.read(entry))
out = root/'artifacts/setup'
subprocess.run([a.dotnet, 'publish', str(root/'src/HWAutoClick.Windows'), '-c', 'Release', '-r', 'win-x64',
    '--self-contained', 'true', '-p:PublishSingleFile=true', '-p:IncludeNativeLibrariesForSelfExtract=true',
    '-p:PublishTrimmed=false', '-p:EnableCompressionInSingleFile=true', f'-p:InstallerPayload={payload}', '-o', str(out)], cwd=root, check=True)
destination = root/'artifacts/HWAutoClick-Setup.exe'
shutil.copy2(out/'HWAutoClick.exe', destination)
digest = hashlib.file_digest(destination.open('rb'), 'sha256').hexdigest()
pathlib.Path(str(destination)+'.sha256').write_text(f'{digest}  {destination.name}\n')
print(f'All-in-one setup: {destination} ({destination.stat().st_size:,} bytes)\nSHA256 {digest}')
