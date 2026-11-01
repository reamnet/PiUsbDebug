#!/usr/bin/env python3
"""Download/check pinned official Windows AVRDUDE and corresponding source. Never accesses a board."""
import argparse
import hashlib
import pathlib
import shutil
import subprocess
import tarfile
import zipfile

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--output', type=pathlib.Path, required=True)
p.add_argument('--cache', type=pathlib.Path, required=True)
a = p.parse_args()
a.cache.mkdir(parents=True, exist_ok=True)
a.output.mkdir(parents=True, exist_ok=True)
assets = [
    ('avrdude-v8.3-windows-x64.zip', 'https://github.com/avrdudes/avrdude/releases/download/v8.3/avrdude-v8.3-windows-x64.zip', '8630c7d8bb9682a1685aaa9ad42550ae1131c9d13528f0d20975368ba615e9b0'),
    ('avrdude-8.3-source.tar.gz', 'https://codeload.github.com/avrdudes/avrdude/tar.gz/refs/tags/v8.3', '6c6fe3606f2ef331e502fb9c1d418ba09eb9705e811efbe18259025a9787ee3d'),
]
for name, url, expected in assets:
    file = a.cache/name
    if not file.exists():
        partial = file.with_suffix(file.suffix+'.part')
        subprocess.run(['curl', '--fail', '--silent', '--show-error', '--location', '--retry', '2', url, '-o', str(partial)], check=True)
        partial.replace(file)
    actual = hashlib.file_digest(file.open('rb'), 'sha256').hexdigest()
    if actual != expected:
        raise RuntimeError(f'Integrity check failed for {name}; expected {expected}, got {actual}')
    print(f'Verified {name}: {actual}')
with zipfile.ZipFile(a.cache/assets[0][0]) as archive:
    for name in ('avrdude.exe', 'avrdude.conf'):
        (a.output/name).write_bytes(archive.read(name))
with tarfile.open(a.cache/assets[1][0]) as archive:
    license_file = archive.extractfile('avrdude-8.3/COPYING')
    if license_file is None:
        raise RuntimeError('AVRDUDE license missing')
    (a.output/'COPYING.avrdude').write_bytes(license_file.read())
shutil.copy2(a.cache/assets[1][0], a.output/assets[1][0])
(a.output/'README.txt').write_text('AVRDUDE 8.3, official Windows x64 build (GPL-2.0-or-later).\n'
    'Upstream: https://github.com/avrdudes/avrdude/releases/tag/v8.3\n'
    'Windows binary SHA-256: '+assets[0][2]+'\n'
    'Matching source tag archive: avrdude-8.3-source.tar.gz (includes build instructions).\n'
    'Source SHA-256: '+assets[1][2]+'\n'
    'Binary archive checksum is the GitHub release asset SHA-256; source hash pins the fetched official tag archive.\n')
print(f'Prepared offline Windows programmer: {a.output}')
