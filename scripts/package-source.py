#!/usr/bin/env python3
"""Create a source-only ZIP, excluding build outputs, checkout metadata, and downloadable binaries."""
import hashlib
import pathlib
import zipfile

root = pathlib.Path(__file__).resolve().parents[1]
out = root / 'artifacts/HWAutoClick-source.zip'
out.parent.mkdir(exist_ok=True)
excluded = {'.git', 'artifacts', 'downloads', 'bin', 'obj', '.vs', '__pycache__'}
with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as archive:
    for file in sorted(root.rglob('*')):
        relative = file.relative_to(root)
        if file.is_file() and not any(part in excluded for part in relative.parts):
            archive.write(file, relative)
with zipfile.ZipFile(out) as archive:
    if archive.testzip() is not None:
        raise RuntimeError('Source ZIP integrity check failed')
digest = hashlib.file_digest(out.open('rb'), 'sha256').hexdigest()
pathlib.Path(str(out) + '.sha256').write_text(f'{digest}  {out.name}\n')
print(f'{out}\nSHA256 {digest}')
