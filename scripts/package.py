#!/usr/bin/env python3
"""Cross-platform release builder. Never flashes firmware. Requires .NET 10; optional AVR paths build and bundle matching firmware sources."""
import argparse
import hashlib
import json
import pathlib
import shutil
import subprocess
import sys
import zipfile

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--dotnet', default='dotnet')
p.add_argument('--avr-tool-bin', type=pathlib.Path)
p.add_argument('--avr-core', type=pathlib.Path)
p.add_argument('--variant', type=pathlib.Path)
p.add_argument('--mouse', type=pathlib.Path, help='Optional Arduino Mouse 1.0.1 reference sources and notices')
p.add_argument('--programmer', type=pathlib.Path, help='Verified AVRDUDE directory from prepare-programmer.py')
a = p.parse_args()
root = pathlib.Path(__file__).resolve().parents[1]
def run(*args): subprocess.run([str(x) for x in args], cwd=root, check=True)
run(a.dotnet, 'build', 'HWAutoClick.sln', '-c', 'Release')
run(a.dotnet, 'run', '--project', 'tests/HWAutoClick.Tests', '-c', 'Release', '--no-build')
if shutil.which('g++') and sys.platform != 'win32': run('bash', 'scripts/test-firmware.sh')
paths = [a.avr_tool_bin, a.avr_core, a.variant]
if any(paths) and not all(paths): p.error('Supply all three AVR paths to include firmware binaries and matching sources')
if all(paths):
    run(sys.executable, 'scripts/build-firmware-local.py', '--tool-bin', a.avr_tool_bin, '--core', a.avr_core, '--variant', a.variant)
out = root/'artifacts/release/HWAutoClick'
if out.exists(): shutil.rmtree(out)
run(a.dotnet, 'publish', 'src/HWAutoClick.Windows', '-c', 'Release', '-r', 'win-x64', '--self-contained', 'true', '-p:PublishSingleFile=true', '-p:IncludeNativeLibrariesForSelfExtract=true', '-p:PublishTrimmed=false', '-o', out)
for file in ('README.md', 'CHANGELOG.md', 'LICENSE', 'THIRD-PARTY-NOTICES.md'):
    shutil.copy2(root/file, out/file)
for directory in ('docs', 'firmware', 'samples'):
    shutil.copytree(root/directory, out/directory)
for script in ('install.ps1', 'uninstall.ps1'):
    shutil.copy2(root/'scripts'/script, out/script)
for pdb in out.glob('*.pdb'): pdb.unlink()
if all(paths):
    for ext in ('hex', 'elf'): shutil.copy2(root/f'artifacts/firmware/HWAutoClick.{ext}', out/f'HWAutoClick.{ext}')
    deps = out/'firmware-dependencies'
    for name, path in [('ArduinoCore-avr-1.8.6', a.avr_core), ('promicro-variant', a.variant)]:
        shutil.copytree(path, deps/name, ignore=shutil.ignore_patterns('.git'))
    if a.mouse:
        shutil.copytree(a.mouse, deps/'Mouse-1.0.1', ignore=shutil.ignore_patterns('.git'))
    shutil.copy2(root/'scripts/build-firmware-local.py', out/'build-firmware-local.py')
    # The script normally locates the repository above scripts/. Keep that directory layout for relinking.
    (out/'scripts').mkdir(exist_ok=True)
    shutil.copy2(root/'scripts/build-firmware-local.py', out/'scripts/build-firmware-local.py')
    (out/'build-firmware-local.py').unlink()
if a.programmer:
    if not all(paths): p.error('Programmer packaging requires matching firmware binaries and sources (all three AVR paths)')
    for name in ('avrdude.exe', 'avrdude.conf', 'COPYING.avrdude', 'avrdude-8.3-source.tar.gz'):
        if not (a.programmer/name).is_file(): p.error(f'Missing programmer dependency: {name}')
    shutil.copytree(a.programmer, out/'programmer')
    manifest = {'firmwareVersion': '1.6.1', 'firmwareSha256': hashlib.file_digest((out/'HWAutoClick.hex').open('rb'), 'sha256').hexdigest(),
        'toolHashes': {name: hashlib.file_digest((out/'programmer'/name).open('rb'), 'sha256').hexdigest() for name in ('avrdude.exe', 'avrdude.conf')}}
    (out/'programmer/manifest.json').write_text(json.dumps(manifest, indent=2)+'\n')
# PublishSingleFile may embed runtime notices. Also ship the installed runtime pack's standalone notices.
nuget = pathlib.Path(__import__('os').environ.get('NUGET_PACKAGES', str(pathlib.Path.home()/'.nuget/packages')))
for component in ('microsoft.netcore.app.runtime.win-x64', 'microsoft.windowsdesktop.app.runtime.win-x64'):
    packs = sorted((nuget/component).glob('*')) if (nuget/component).exists() else []
    if packs:
        for name in ('LICENSE.TXT', 'THIRD-PARTY-NOTICES.TXT'):
            file = packs[-1]/name
            if file.exists():
                dest = out/'runtime-notices'/component; dest.mkdir(parents=True, exist_ok=True); shutil.copy2(file, dest/name)
archive = root/'artifacts/HWAC-win-x64.zip'
with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as z:
    for f in sorted(out.rglob('*')):
        if f.is_file(): z.write(f, f.relative_to(out))
digest = hashlib.file_digest(archive.open('rb'), 'sha256').hexdigest()
(root/'artifacts/HWAC-win-x64.zip.sha256').write_text(f'{digest}  {archive.name}\n')
print(f'Packaged {archive} ({archive.stat().st_size:,} bytes)\nSHA256 {digest}')
